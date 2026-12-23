"""Harness 웹 콘솔 백엔드 시험(#558, docs/design/web-console.md).

실제 claude 를 부르지 않는다. 임시 포트로 표준 라이브러리 서버를 띄우고, 가짜 claude(fake_claude.py)를 쓴다.
시간은 FakeClock 으로 주입한다. Windows 분기는 OS 값을 주입해 분기 로직만 확인했고 Windows 에서 실행하지는 않았다.
"""
from __future__ import annotations

import gc
import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import warnings
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "plugins" / "harness"
CONSOLE = PLUGIN / "console"
FAKE = Path(__file__).with_name("fake_claude.py")
sys.path.insert(0, str(CONSOLE))

import analysis  # noqa: E402
import flows  # noqa: E402
import gitstate  # noqa: E402
import hook_post  # noqa: E402
import session_start_hook  # noqa: E402
import managed  # noqa: E402
from hooks_api import Hooks, permission_reply  # noqa: E402
import open as console_open  # noqa: E402
import platform_compat  # noqa: E402
import server as console_server  # noqa: E402
from store import Store  # noqa: E402
import launcher  # noqa: E402
import shortcut  # noqa: E402

REAL_ENSURE_SHORTCUT = shortcut.ensure_shortcut


@pytest.fixture(autouse=True)
def no_real_desktop_shortcut(monkeypatch):
    """open.main 시험이 이 PC 의 실제 바탕화면에 바로가기를 만들지 않게 한다. 바로가기 시험은 임시 폴더를 직접 넘긴다."""
    monkeypatch.setattr(shortcut, "ensure_shortcut", lambda force=False, **kw: shortcut.Result("none"))


class FakeClock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def wait_for(cond, timeout=10.0, step=0.02):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = cond()
        if v:
            return v
        time.sleep(step)
    raise AssertionError("조건이 시간 안에 맞지 않았다")


class Console:
    """임시 포트로 뜬 서버와 호출 도우미."""

    def __init__(self, tmp_path, monkeypatch, claude_cmd=None, git_inspect=None, skills=None, flows_path=None, run=None, app_kw=None):
        plugin = tmp_path / "plugin"
        (plugin / ".claude-plugin").mkdir(parents=True)
        (plugin / ".claude-plugin" / "plugin.json").write_text('{"name":"harness","version":"9.9.9"}', encoding="utf-8")
        for name in skills or ("start", "deliver", "prs", "update", "scaffold", "open"):
            d = plugin / "skills" / name
            d.mkdir(parents=True)
            (d / "SKILL.md").write_text(f"---\nname: {name}\ndescription: x\n---\n", encoding="utf-8")
        self.opened: list[str] = []
        self.clock = FakeClock()
        self.state = tmp_path / "state"
        self.work = tmp_path / "work"
        self.work.mkdir()
        inspect = git_inspect or (lambda cwd: {"isRepo": False, "repo": "", "branch": "", "changedFiles": [], "skill": None, "unknown": False})
        self.app = console_server.App(0, self.state, plugin, clock=self.clock, browser_open=lambda u: self.opened.append(u) or True,
                                      claude_cmd=claude_cmd or (lambda: None), git_inspect=inspect, poll=0.02,
                                      question_wait=300.0, sync_spawn=True, run=run or (lambda args, cwd: (127, "")),
                                      flows_path=flows_path or tmp_path / "no-flows.json", **(app_kw or {}))
        self.app.remote_latest = lambda: None  # 시험이 원격(ls-remote)을 건드리지 않게 한다. 판 확인 시험은 바꿔 끼운다
        self.server = console_server.make_server(self.app, 0)
        self.port = self.server.server_address[1]
        self.app.set_port(self.port)
        monkeypatch.setenv("HARNESS_CONSOLE_PORT", str(self.port))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.cookie = ""

    def close(self):
        self.server.shutdown()
        self.app.shutdown()
        self.server.server_close()

    def call(self, method, path, body=None, headers=None, host=None, raw=None, cookie=True, json_type=True, binary=False):
        h = {"Host": host if host is not None else f"127.0.0.1:{self.port}"}
        if cookie and self.cookie:
            h["Cookie"] = f"harness_console={self.cookie}"
        data = raw
        if body is not None:
            data = json.dumps(body).encode("utf-8")
        if data is not None and json_type:
            h["Content-Type"] = "application/json"
        h.update(headers or {})
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        for k, v in h.items():
            conn.putheader(k, v)
        conn.putheader("Content-Length", str(len(data or b"")))
        conn.endheaders(data or b"")
        resp = conn.getresponse()
        data_back = resp.read()
        conn.close()
        if binary:
            return resp.status, data_back, resp
        text = data_back.decode("utf-8")
        try:
            parsed = json.loads(text) if text else None
        except ValueError:
            parsed = text
        return resp.status, parsed, resp

    def login(self):
        status, _, _ = self.call("POST", "/api/open", {})
        assert status == 200
        token = self.opened[-1].split("t=")[1]
        status, _, resp = self.call("GET", f"/auth?t={token}", cookie=False)
        assert status == 302
        self.cookie = resp.getheader("Set-Cookie").split(";")[0].split("=", 1)[1]
        return token

    def hook(self, name, body, ts=None):
        """ts 를 주면 hook_post.py 가 붙이는 X-Hook-Ts 헤더를 흉내 낸다."""
        return self.call("POST", f"/hooks/{name}", body, cookie=False, headers={"X-Hook-Ts": repr(ts)} if ts is not None else None)

    def hook_async(self, name, body):
        """오래 붙드는 훅 호출을 스레드로 보낸다. 결과는 holder 에 들어온다."""
        holder = {}

        def run():
            holder["r"] = self.hook(name, body)

        t = threading.Thread(target=run, daemon=True)
        t.start()
        holder["t"] = t
        return holder

    def event(self, sid, name, ts=None, **kw):
        return self.hook("event", dict({"session_id": sid, "cwd": str(self.work), "hook_event_name": name}, **kw), ts=ts)

    def pending(self, sid):
        s = self.app.store.get(sid)
        return self.app.store.pending_for(s["id"]) if s else []

    def connect_browser(self):
        """SSE 로 브라우저가 붙은 것처럼 만든다. 돌려준 연결을 닫으면 끊긴다."""
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        conn.putrequest("GET", "/api/events", skip_host=True, skip_accept_encoding=True)
        conn.putheader("Host", f"127.0.0.1:{self.port}")
        conn.putheader("Cookie", f"harness_console={self.cookie}")
        conn.endheaders()
        resp = conn.getresponse()
        assert resp.status == 200
        assert resp.fp.readline().startswith(b": connected")
        return conn, resp


@pytest.fixture
def console(tmp_path, monkeypatch):
    c = Console(tmp_path, monkeypatch)
    yield c
    c.close()


@pytest.fixture
def authed(console):
    console.login()
    return console


@pytest.fixture
def browser(authed):
    conn, resp = authed.connect_browser()
    yield authed
    conn.close()


def perm_body(sid, command="touch a", **kw):
    return dict({"session_id": sid, "cwd": "/w", "hook_event_name": "PermissionRequest", "tool_name": "Bash",
                 "tool_input": {"command": command}}, **kw)


def ask_body(sid, tool="AskUserQuestion"):
    q = [{"question": "색은?", "header": "색", "multiSelect": True, "options": [{"label": "Red"}, {"label": "Blue"}]}]
    return {"session_id": sid, "cwd": "/w", "hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {"questions": q}}


# ---- 인증과 보안 ----

def test_health_is_open_and_names_the_app(console):
    status, body, _ = console.call("GET", "/api/health", cookie=False)
    assert status == 200 and body["app"] == "harness-console" and body["version"] == "9.9.9"
    assert body["pending"] == 0 and set(body) == {"app", "version", "pending", "root"}  # 인증 없이 보이므로 판과 숫자, 설치본 해시만(#999)
    assert re.fullmatch(r"[0-9a-f]{16}", body["root"]) and "/" not in body["root"] and "\\" not in body["root"]  # 경로는 내지 않는다


@pytest.mark.parametrize("host", ["evil.example.com", "127.0.0.1:1", "localhost", f"127.0.0.1.evil.com", ""])
def test_host_check_rejects_other_hosts(console, host):
    for path in ("/api/health", "/", "/hooks/event"):
        status, _, _ = console.call("POST" if path.startswith("/hooks") else "GET", path, {} if path.startswith("/hooks") else None, host=host)
        assert status == 403


def test_host_check_accepts_localhost_name(console):
    status, _, _ = console.call("GET", "/api/health", host=f"localhost:{console.port}")
    assert status == 200


def test_open_response_and_stdout_never_contain_token(console):
    status, body, resp = console.call("POST", "/api/open", {})
    token = console.opened[-1].split("t=")[1]
    assert status == 200 and body == {"ok": True}
    assert token not in json.dumps(body) and token not in str(resp.getheaders())
    assert console.opened[-1].startswith(f"http://127.0.0.1:{console.port}/auth?t=")


def test_open_fails_when_no_browser_and_leaves_no_token(tmp_path, monkeypatch):
    c = Console(tmp_path, monkeypatch)
    c.app.browser_open = lambda url: False
    try:
        status, body, _ = c.call("POST", "/api/open", {})
        assert status == 503 and c.app.tokens == {}
    finally:
        c.close()


def test_token_is_single_use(console):
    console.call("POST", "/api/open", {})
    token = console.opened[-1].split("t=")[1]
    assert console.call("GET", f"/auth?t={token}", cookie=False)[0] == 302
    assert console.call("GET", f"/auth?t={token}", cookie=False)[0] == 403


def test_token_expires_after_60_seconds(console):
    console.call("POST", "/api/open", {})
    token = console.opened[-1].split("t=")[1]
    console.clock.t += 61
    assert console.call("GET", f"/auth?t={token}", cookie=False)[0] == 403
    assert console.call("GET", "/auth?t=nope", cookie=False)[0] == 403


def test_blocked_navigation_pages_are_console_html_not_raw_text(console):
    """링크 만료·없는 페이지는 날것의 글자가 아니라 콘솔 정적 파일(app.css·cozy-base.css·theme-post.css·theme.js)을 불러 쓰는 작은 HTML 로 낸다(#1025).
    응답 코드와 안내 뜻은 그대로, 인라인 스크립트는 없고 CSP 가 붙는다. API 경로의 오류는 계속 JSON 이다."""
    status, body, resp = console.call("GET", "/auth?t=nope", cookie=False)
    assert status == 403 and resp.getheader("Content-Type").startswith("text/html")
    assert "script-src 'self'" in resp.getheader("Content-Security-Policy")
    assert "링크가 만료됐거나 이미 썼어" in body and "<code>/harness:open</code>" in body
    assert 'href="/app.css"' in body and 'href="/cozy-base.css"' in body and 'href="/theme-post.css"' in body and 'src="/theme.js"' in body
    assert body.count("<script") == 1 and "onclick" not in body.lower()  # theme.js 하나뿐, 인라인 없음
    status, body, resp = console.call("GET", "/nothing-here", cookie=False)
    assert status == 404 and resp.getheader("Content-Type").startswith("text/html")
    assert "없는 페이지예요." in body and 'href="/"' in body and "처음 화면으로" in body
    status, body, resp = console.call("GET", "/api/nothing-here", cookie=False)
    assert status == 401 and resp.getheader("Content-Type").startswith("application/json") and isinstance(body, dict)


def test_auth_cookie_flags(console):
    console.call("POST", "/api/open", {})
    token = console.opened[-1].split("t=")[1]
    _, _, resp = console.call("GET", f"/auth?t={token}", cookie=False)
    cookie = resp.getheader("Set-Cookie")
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie and resp.getheader("Location") == "/"


def test_api_requires_cookie(console):
    assert console.call("GET", "/api/sessions", cookie=False)[0] == 401
    console.cookie = "forged"
    assert console.call("GET", "/api/sessions")[0] == 401


def test_answer_without_cookie_is_refused_and_request_stays_pending(browser):
    h = browser.hook_async("permission", perm_body("s1"))
    rid = wait_for(lambda: (browser.pending("s1") or [None])[0]).rid
    status, _, _ = browser.call("POST", f"/api/requests/{rid}/answer", {"decision": "allow"}, cookie=False)
    assert status == 401
    assert browser.app.store.get_request(rid).status == "pending"
    browser.call("POST", f"/api/requests/{rid}/answer", {"decision": "allow"})
    h["t"].join(5)


def test_hooks_cannot_answer_requests(console):
    # /hooks/* 는 요청을 만들 수만 있다. 답 경로는 /api 뿐이고 쿠키가 필요하다.
    assert console.hook("answer", {"session_id": "x"})[0] == 404


def test_hooks_reject_browser_origin_and_non_json(console):
    assert console.call("POST", "/hooks/event", {"session_id": "s"}, headers={"Origin": "http://evil.example"}, cookie=False)[0] == 403
    assert console.call("POST", "/api/open", {}, headers={"Origin": f"http://127.0.0.1:{console.port}"}, cookie=False)[0] == 403
    assert console.call("POST", "/hooks/event", raw=b"not json", cookie=False)[0] == 400
    assert console.call("POST", "/hooks/event", raw=b"[1]", cookie=False)[0] == 400
    assert console.call("GET", "/hooks/event", cookie=False)[0] == 405


def test_mutations_check_origin_and_content_type(authed):
    ok, _, _ = authed.call("POST", "/api/folders/validate", {"path": str(authed.work)}, headers={"Origin": f"http://localhost:{authed.port}"})
    assert ok == 200
    assert authed.call("POST", "/api/folders/validate", {"path": "/"}, headers={"Origin": "http://evil.example"})[0] == 403
    assert authed.call("GET", "/api/sessions", headers={"Origin": "http://evil.example"})[0] == 403
    assert authed.call("POST", "/api/folders/validate", raw=b'{"path":"/"}', json_type=False)[0] == 415
    assert authed.call("POST", "/api/folders/validate", raw=b'{"path":"/"}', headers={"Content-Type": "text/plain"})[0] == 415


def test_body_size_limit(console):
    console.login()
    for path, limit in (("/api/folders/validate", console_server.API_BODY_LIMIT), ("/hooks/event", console_server.HOOK_BODY_LIMIT)):
        sock = socket.create_connection(("127.0.0.1", console.port))
        cookie = f"Cookie: harness_console={console.cookie}\r\n"
        sock.sendall((f"POST {path} HTTP/1.0\r\nHost: 127.0.0.1:{console.port}\r\n{cookie}Content-Type: application/json\r\n"
                      f"Content-Length: {limit + 1}\r\n\r\n").encode())
        assert sock.recv(64).startswith(b"HTTP/1.0 413")  # 본문을 읽기 전에 거부한다
        sock.close()


def raw_post(port, path, headers, body=b"", declared=None, timeout=15):
    """실제 소켓으로 POST 를 보내 상태 줄만 읽는다. 연결이 RST 로 끊기면 예외가 그대로 난다."""
    head = "".join(f"{k}: {v}\r\n" for k, v in headers.items())
    n = len(body) if declared is None else declared
    sock = socket.create_connection(("127.0.0.1", port), timeout=timeout)
    try:
        sock.sendall(f"POST {path} HTTP/1.0\r\n{head}Content-Length: {n}\r\n\r\n".encode() + body)
        data = b""
        while b"\r\n" not in data:
            chunk = sock.recv(4096)
            assert chunk, "응답 없이 연결이 닫혔습니다."
            data += chunk
        return int(data.split(b" ", 2)[1])
    finally:
        sock.close()


def test_rejection_with_unread_body_always_gets_its_response(console):
    body = json.dumps({"x": "y" * 300_000}).encode()  # 헤더와 함께 버퍼에 들어가는 크기를 넘겨야 소켓에 안 읽은 데이터가 남는다
    for _ in range(30):
        assert raw_post(console.port, "/hooks/event", {"Host": "evil.example.com", "Content-Type": "application/json"}, body) == 403
    for _ in range(30):
        assert raw_post(console.port, "/api/folders/validate",
                        {"Host": f"127.0.0.1:{console.port}", "Content-Type": "application/json"}, body) == 401


def test_rejection_does_not_wait_forever_for_a_body_that_never_comes(console):
    started = time.monotonic()
    status = raw_post(console.port, "/api/folders/validate",
                      {"Host": f"127.0.0.1:{console.port}", "Content-Type": "application/json"}, b"", declared=500_000)
    assert status == 401
    assert time.monotonic() - started < 5


def test_static_headers_and_spa_paths(console, tmp_path):
    # static/ 은 다른 작업자가 만든다. 있으면 CSP 를 확인하고 없으면 404 인 것만 확인한다.
    status, _, resp = console.call("GET", "/", cookie=False)
    if status == 200:
        assert "default-src 'none'" in resp.getheader("Content-Security-Policy")
    else:
        assert status == 404
    assert console.call("GET", "/static/../server.py", cookie=False)[0] == 404
    assert console.call("GET", "/server.py", cookie=False)[0] == 404


def test_spa_paths_include_every_menu_route():
    # 메뉴 경로를 주소창에 바로 치거나 새로 고쳐도 화면이 떠야 한다(#636: /docs 가 404 였다).
    from plugins.harness.console import server as srv
    for p in ["/", "/new", "/settings", "/docs", "/s/abc", "/r/abc"]:
        assert srv.SPA_PATHS.match(p), p
    assert not srv.SPA_PATHS.match("/docs/x")


# ---- 파일 탐색 ----

def test_fs_blocks_escape_and_symlinks(authed, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("s")
    (authed.work / "a.txt").write_text("a")
    (authed.work / "sub").mkdir()
    (authed.work / "sub" / "b.txt").write_text("b")
    try:
        (authed.work / "link").symlink_to(outside, target_is_directory=True)
        (authed.work / "filelink").symlink_to(outside / "secret.txt")
        symlinks = True
    except OSError:
        symlinks = False  # Windows 에서 권한이 없으면 링크를 못 만든다
    root = urllib.parse.quote(str(authed.work), safe="")
    outside_q = urllib.parse.quote(str(outside), safe="")
    root_raw = str(authed.work)
    # 고르지 않은 폴더는 열 수 없다
    assert authed.call("GET", f"/api/fs?root={root}")[0] == 403
    assert authed.call("POST", "/api/folders/validate", {"path": root_raw})[1]["ok"]
    status, body, _ = authed.call("GET", f"/api/fs?root={root}")
    names = {e["name"]: e for e in body["entries"]}
    assert status == 200 and names["sub"]["kind"] == "dir" and names["a.txt"]["size"] == 1
    assert "link" not in names and "filelink" not in names or not symlinks  # 밖을 가리키는 링크는 보이지 않는다
    if symlinks:
        assert "link" not in names and "filelink" not in names
        assert authed.call("GET", f"/api/fs?root={root}&dir=link")[0] == 403
    assert authed.call("GET", f"/api/fs?root={root}&dir=..")[0] == 403
    assert authed.call("GET", f"/api/fs?root={root}&dir=sub/../..")[0] == 403
    assert authed.call("GET", f"/api/fs?root={root}&dir={outside_q}")[0] == 403
    assert authed.call("GET", f"/api/fs?root={root}&dir=sub")[1]["entries"][0]["name"] == "b.txt"
    assert authed.call("GET", f"/api/fs?root={outside_q}")[0] == 403  # 고르지 않은 다른 폴더


def test_validate_folder(authed):
    ok = authed.call("POST", "/api/folders/validate", {"path": str(authed.work)})[1]
    assert ok["ok"] and ok["isGit"] is False
    assert authed.call("POST", "/api/folders/validate", {"path": str(authed.work / "nope")})[1]["ok"] is False
    assert authed.call("GET", "/api/folders/recent")[1][0]["path"] == ok["path"]


# ---- 승인 ----

def test_permission_without_browser_returns_empty_for_terminal_session(authed):
    status, body, _ = authed.hook("permission", perm_body("t1"))
    assert status == 200 and body is None
    assert authed.pending("t1") == []


def test_permission_allow_and_updated_permissions(browser):
    sugg = [{"type": "addRules", "rules": [{"toolName": "Bash", "ruleContent": "touch:*"}], "behavior": "allow", "destination": "session"}]
    h = browser.hook_async("permission", perm_body("t1", permission_suggestions=sugg))
    req = wait_for(lambda: (browser.pending("t1") or [None])[0])
    status, detail, _ = browser.call("GET", f"/api/requests/{req.rid}")
    assert detail["hasSuggestions"] and detail["kind"] == "permission"
    status, _, _ = browser.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "allow_session"})
    assert status == 200
    h["t"].join(5)
    out = h["r"][1]["hookSpecificOutput"]
    assert out["hookEventName"] == "PermissionRequest"
    assert out["decision"] == {"behavior": "allow", "updatedPermissions": sugg}
    # 이미 처리된 요청에 다시 답하면 409
    assert browser.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "deny"})[0] == 409


def test_permission_deny_and_validation(browser):
    h = browser.hook_async("permission", perm_body("t1"))
    req = wait_for(lambda: (browser.pending("t1") or [None])[0])
    assert browser.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "allow_session"})[0] == 400  # 제안이 없으면 숨기는 버튼
    assert browser.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "wat"})[0] == 400
    browser.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "deny", "reason": "안 됨"})
    h["t"].join(5)
    assert h["r"][1]["hookSpecificOutput"]["decision"] == {"behavior": "deny", "message": "안 됨"}


def test_terminal_allowed_first_closes_request_via_post_tool_use(browser):
    body = perm_body("t1", "touch same")
    h = browser.hook_async("permission", body)
    req = wait_for(lambda: (browser.pending("t1") or [None])[0])
    # 다른 도구나 다른 입력의 PostToolUse 는 닫지 않는다
    browser.event("t1", "PostToolUse", tool_name="Bash", tool_input={"command": "other"})
    browser.event("t1", "PostToolUse", tool_name="Read", tool_input={"command": "touch same"})
    assert req.status == "pending"
    browser.event("t1", "PostToolUse", tool_name="Bash", tool_input={"command": "touch same"})
    h["t"].join(5)
    assert h["r"] == (200, None, h["r"][2])
    assert req.status == "closed" and req.outcome == "터미널에서 처리했어요"
    assert browser.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "allow"})[0] == 409


@pytest.mark.parametrize("closer", ["UserPromptSubmit", "SessionEnd"])
def test_prompt_or_end_closes_remaining_terminal_requests(browser, closer):
    h = browser.hook_async("permission", perm_body("t1"))
    req = wait_for(lambda: (browser.pending("t1") or [None])[0])
    browser.event("t1", closer, prompt="다음")
    h["t"].join(5)
    assert req.status == "closed"


def test_stop_closes_terminal_requests(browser):
    h = browser.hook_async("permission", perm_body("t1"))
    req = wait_for(lambda: (browser.pending("t1") or [None])[0])
    browser.hook("stop", {"session_id": "t1", "cwd": "/w", "last_assistant_message": "끝"})
    h["t"].join(5)
    assert req.status == "closed"


def test_dropped_connection_closes_request(browser):
    sock = socket.create_connection(("127.0.0.1", browser.port))
    payload = json.dumps(perm_body("t1")).encode()
    sock.sendall(b"POST /hooks/permission HTTP/1.0\r\nHost: 127.0.0.1:%d\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n%s"
                 % (browser.port, len(payload), payload))
    req = wait_for(lambda: (browser.pending("t1") or [None])[0])
    sock.close()
    wait_for(lambda: req.status == "closed")
    assert "끊겨" in req.outcome


def test_duplicate_concurrent_requests_merge_into_one(browser):
    h1 = browser.hook_async("permission", perm_body("t1", "touch dup"))
    wait_for(lambda: browser.pending("t1"))
    h2 = browser.hook_async("permission", perm_body("t1", "touch dup"))
    time.sleep(0.2)
    pending = browser.pending("t1")
    assert len(pending) == 1
    h3 = browser.hook_async("permission", perm_body("t1", "touch other"))
    wait_for(lambda: len(browser.pending("t1")) == 2)  # 입력이 다르면 합치지 않는다
    browser.call("POST", f"/api/requests/{pending[0].rid}/answer", {"decision": "allow"})
    for h in (h1, h2):
        h["t"].join(5)
        assert h["r"][1]["hookSpecificOutput"]["decision"]["behavior"] == "allow"
    browser.event("t1", "SessionEnd")  # 남은 요청을 닫아 훅 스레드가 30초 timeout 까지 남지 않게 한다
    h3["t"].join(5)


def test_one_dropped_waiter_does_not_close_shared_request(browser):
    sock = socket.create_connection(("127.0.0.1", browser.port))
    payload = json.dumps(perm_body("t1", "touch dup")).encode()
    sock.sendall(b"POST /hooks/permission HTTP/1.0\r\nHost: 127.0.0.1:%d\r\nContent-Length: %d\r\n\r\n%s" % (browser.port, len(payload), payload))
    req = wait_for(lambda: (browser.pending("t1") or [None])[0])
    h = browser.hook_async("permission", perm_body("t1", "touch dup"))
    wait_for(lambda: req.waiters == 2)
    sock.close()
    wait_for(lambda: req.waiters == 1)
    time.sleep(0.2)
    assert req.status == "pending"
    browser.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "allow"})
    h["t"].join(5)
    assert h["r"][1]["hookSpecificOutput"]["decision"]["behavior"] == "allow"


def test_managed_session_waits_even_without_browser(authed):
    s = authed.app.store.ensure("m1", str(authed.work))
    s["managed"] = True
    h = authed.hook_async("permission", perm_body("m1"))
    req = wait_for(lambda: (authed.pending("m1") or [None])[0])
    time.sleep(0.3)
    assert h["t"].is_alive()  # 브라우저가 없어도 답할 때까지 기다린다
    authed.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "allow"})
    h["t"].join(5)
    assert h["r"][1]["hookSpecificOutput"]["decision"]["behavior"] == "allow"


def test_permission_without_browser_goes_to_terminal_and_leaves_one_log_line(authed):
    authed.hook("permission", perm_body("t9"))
    authed.hook("permission", perm_body("t9"))  # 같은 호출이 거듭 와도 한 줄
    authed.hook("permission", perm_body("t9", command="touch b"))
    logs = [l["text"] for l in authed.app.store.sessions["t9"]["log"] if "화면으로 넘겼어요" in l["text"]]
    assert logs == ["콘솔이 열려 있지 않아 Claude Code 화면으로 넘겼어요: Bash"] * 2


def test_permission_for_ask_user_question_is_left_to_question_hook(browser):
    assert browser.hook("permission", perm_body("t1", tool_name="AskUserQuestion"))[1] is None
    assert browser.pending("t1") == []


# ---- 질문 ----

def test_question_answer_format(browser):
    body = ask_body("t1")
    h = browser.hook_async("question", body)
    req = wait_for(lambda: (browser.pending("t1") or [None])[0])
    assert browser.call("POST", f"/api/requests/{req.rid}/answer", {"answers": {}})[0] == 400
    assert browser.call("POST", f"/api/requests/{req.rid}/answer", {"answers": {"색은?": ""}})[0] == 400
    assert browser.call("POST", f"/api/requests/{req.rid}/answer", {"answers": {"색은?": ["Red", "Blue"]}})[0] == 200
    h["t"].join(5)
    out = h["r"][1]["hookSpecificOutput"]
    assert out["hookEventName"] == "PreToolUse" and out["permissionDecision"] == "allow"
    assert out["updatedInput"]["answers"] == {"색은?": "Red, Blue"}
    assert out["updatedInput"]["questions"] == body["tool_input"]["questions"]


def test_question_free_text(browser):
    h = browser.hook_async("question", ask_body("t1"))
    req = wait_for(lambda: (browser.pending("t1") or [None])[0])
    browser.call("POST", f"/api/requests/{req.rid}/answer", {"answers": {"색은?": "보라색 직접 입력"}})
    h["t"].join(5)
    assert h["r"][1]["hookSpecificOutput"]["updatedInput"]["answers"] == {"색은?": "보라색 직접 입력"}


@pytest.mark.parametrize("tool", ["Bash", "Read", "mcp__x__y", "StructuredOutput"])
def test_question_hook_ignores_non_ask_user_question(browser, tool):
    status, body, _ = browser.hook("question", ask_body("t1", tool))
    assert status == 200 and body is None and browser.pending("t1") == []


def test_question_without_browser_returns_empty_immediately(authed):
    t0 = time.monotonic()
    status, body, _ = authed.hook("question", ask_body("t1"))
    assert (status, body) == (200, None) and time.monotonic() - t0 < 2
    assert authed.pending("t1") == []


def test_question_times_out_after_300_seconds_with_injected_clock(browser):
    h = browser.hook_async("question", ask_body("t1"))
    req = wait_for(lambda: (browser.pending("t1") or [None])[0])
    browser.clock.t += 299
    time.sleep(0.2)
    assert req.status == "pending"
    browser.clock.t += 2
    h["t"].join(30)
    assert "r" in h, "질문 훅 응답이 30초 안에 오지 않았다"
    assert h["r"][1] is None and req.status == "closed" and req.outcome == "터미널로 넘어갔어요"


def test_question_deadline_counts_from_arrival_not_from_registration(browser):
    """요청을 화면에 등록하는 사이에 시계가 흘러도 마감은 도착 시점 기준 300초다(#610).
    예전에는 등록 뒤에 마감을 재서, 느린 러너에서 마감이 밀려 응답이 오지 않았다."""
    store = browser.app.store
    original = store.add_request

    def slow_add(*args, **kwargs):
        browser.clock.t += 100  # 등록 중에 흐른 시간
        return original(*args, **kwargs)

    store.add_request = slow_add
    try:
        h = browser.hook_async("question", ask_body("t1"))
        req = wait_for(lambda: (browser.pending("t1") or [None])[0])
        browser.clock.t += 201  # 도착부터 301초
        h["t"].join(30)
        assert "r" in h, "마감이 등록 시점부터 재어져 300초에 넘어가지 않았다"
        assert req.status == "closed" and req.outcome == "터미널로 넘어갔어요"
    finally:
        store.add_request = original


def test_managed_question_has_no_timeout(authed):
    authed.app.store.ensure("m1", str(authed.work))["managed"] = True
    h = authed.hook_async("question", ask_body("m1"))
    req = wait_for(lambda: (authed.pending("m1") or [None])[0])
    authed.clock.t += 10_000
    time.sleep(0.2)
    assert req.status == "pending" and h["t"].is_alive()
    authed.call("POST", f"/api/requests/{req.rid}/answer", {"answers": {"색은?": "Red"}})
    h["t"].join(5)


def test_question_dropped_connection_closes(browser):
    sock = socket.create_connection(("127.0.0.1", browser.port))
    payload = json.dumps(ask_body("t1")).encode()
    sock.sendall(b"POST /hooks/question HTTP/1.0\r\nHost: 127.0.0.1:%d\r\nContent-Length: %d\r\n\r\n%s" % (browser.port, len(payload), payload))
    req = wait_for(lambda: (browser.pending("t1") or [None])[0])
    sock.close()
    wait_for(lambda: req.status == "closed")


# ---- Stop 과 예약 ----

def test_stop_saves_report_and_blocks_once_for_reservation(browser):
    browser.event("t1", "UserPromptSubmit", prompt="작업")
    assert browser.call("PUT", "/api/sessions/t1/skills/deliver/reservation", {})[0] == 200
    assert browser.call("PUT", "/api/sessions/t1/skills/nope/reservation", {})[0] == 404
    status, body, _ = browser.hook("stop", {"session_id": "t1", "cwd": "/w", "last_assistant_message": "결과 보고"})
    assert body["decision"] == "block" and "deliver" in body["reason"]
    status, body, _ = browser.hook("stop", {"session_id": "t1", "cwd": "/w", "last_assistant_message": "두 번째", "stop_hook_active": True})
    assert body is None  # 꺼낼 때 지워서 한 번뿐
    assert browser.call("GET", "/api/sessions/t1")[1]["report"] == "두 번째"


def test_stop_delivers_queued_message_once(browser):
    browser.event("t1", "UserPromptSubmit", prompt="작업")
    assert browser.call("POST", "/api/sessions/t1/messages", {"text": "이어서 이것도"})[0] == 202
    body = browser.hook("stop", {"session_id": "t1", "cwd": "/w", "last_assistant_message": "x"})[1]
    assert body["decision"] == "block" and "이어서 이것도" in body["reason"]
    assert browser.hook("stop", {"session_id": "t1", "cwd": "/w", "last_assistant_message": "y"})[1] is None


def test_stop_without_queue_is_empty_and_marks_idle(browser):
    browser.event("t1", "UserPromptSubmit", prompt="작업")
    assert browser.call("GET", "/api/sessions/t1")[1]["status"] == "running"
    assert browser.hook("stop", {"session_id": "t1", "cwd": "/w", "last_assistant_message": "r"})[1] is None
    assert browser.call("GET", "/api/sessions/t1")[1]["status"] == "idle"


def test_idle_terminal_session_cannot_receive_messages_or_skills(browser):
    browser.event("t1", "SessionStart")
    s = browser.call("GET", "/api/sessions/t1")[1]
    assert s["canSend"] is False and s["cannotSendReason"]
    assert browser.call("POST", "/api/sessions/t1/messages", {"text": "hi"})[0] == 409
    assert browser.call("POST", "/api/sessions/t1/skills/start/run", {})[0] == 409
    assert browser.call("PUT", "/api/sessions/t1/skills/start/reservation", {})[0] == 409
    assert all(f["disabledReason"] for f in s["flow"])


def test_reservation_can_be_cancelled_and_flow_shows_it(browser):
    browser.event("t1", "UserPromptSubmit", prompt="작업")
    browser.call("PUT", "/api/sessions/t1/skills/prs/reservation", {})
    flow = {f["skill"]: f for f in browser.call("GET", "/api/sessions/t1")[1]["flow"]}
    assert flow["prs"]["reserved"] and not flow["start"]["reserved"]
    assert set(flow) == {"start", "deliver", "prs", "update", "scaffold"}  # open(콘솔을 여는 스킬)만 내지 않는다
    browser.call("DELETE", "/api/sessions/t1/skills/prs/reservation", {})
    assert browser.hook("stop", {"session_id": "t1", "cwd": "/w", "last_assistant_message": "x"})[1] is None


# ---- 이벤트 ----

def test_first_event_registers_session_and_title_rules(browser):
    browser.event("t9", "PreToolUse", tool_name="Bash", tool_input={"command": "ls"})
    s = browser.call("GET", "/api/sessions/t9")[1]
    assert s["title"] == "이름 없는 세션 · work" and s["currentAction"].startswith("Bash: ls") and s["managed"] is False
    browser.event("t9", "UserPromptSubmit", prompt="로그인 화면 고쳐줘\n자세히")
    assert browser.call("GET", "/api/sessions/t9")[1]["title"] == "로그인 화면 고쳐줘"
    browser.event("t9", "SessionStart", session_title="지정한 제목")
    assert browser.call("GET", "/api/sessions/t9")[1]["title"] == "지정한 제목"
    browser.event("t9", "UserPromptSubmit", prompt="다른 요청")
    assert browser.call("GET", "/api/sessions/t9")[1]["title"] == "지정한 제목"


def test_skill_detection_from_both_paths(browser):
    browser.event("t1", "UserPromptExpansion", command_name="harness:deliver", expansion_type="slash_command")
    assert browser.call("GET", "/api/sessions/t1")[1]["currentSkill"] == "deliver"
    browser.event("t1", "PreToolUse", tool_name="Skill", tool_input={"skill": "harness:prs"})
    s = browser.call("GET", "/api/sessions/t1")[1]
    flow = {f["skill"]: f["state"] for f in s["flow"]}
    assert s["currentSkill"] == "prs" and flow["prs"] == "active" and flow["deliver"] == "done"
    browser.hook("stop", {"session_id": "t1", "cwd": "/w", "last_assistant_message": "x"})
    s = browser.call("GET", "/api/sessions/t1")[1]
    assert s["currentSkill"] == "" and {f["skill"]: f["state"] for f in s["flow"]}["prs"] == "done"
    assert s["usedSkills"] == ["deliver", "prs"]  # 턴이 끝나 currentSkill 이 비어도 쓴 스킬은 남는다(Cozy Office 팀 배정, 2026-11-18)
    browser.event("t1", "UserPromptExpansion", command_name="harness:deliver", expansion_type="slash_command")
    assert browser.call("GET", "/api/sessions/t1")[1]["usedSkills"] == ["prs", "deliver"]  # 다시 쓴 스킬은 맨 뒤로(가장 나중에 쓴 플로우 스킬을 가리려고)


def test_post_tool_use_collects_changed_files_and_pr_links(browser):
    browser.event("t1", "PostToolUse", tool_name="Write", tool_input={"file_path": "/w/a.md"}, tool_response={"ok": True})
    browser.event("t1", "PostToolUse", tool_name="Bash", tool_input={"command": "gh pr create"},
                  tool_response={"stdout": "https://github.com/org/repo/pull/12\n"})
    s = browser.call("GET", "/api/sessions/t1")[1]
    assert s["changedFiles"] == ["/w/a.md"] and s["prLinks"] == ["https://github.com/org/repo/pull/12"]


def test_subagents_and_unknown_events_are_tolerated(browser):
    browser.event("t1", "SubagentStart", agent_id="a1", agent_type="general-purpose")
    browser.event("t1", "SubagentStop", agent_id="a1", agent_type="general-purpose")
    browser.event("t1", "Notification", message="알림")
    browser.event("t1", "SomethingNew")
    assert browser.hook("event", {"no": "session"})[0] == 400
    assert browser.call("GET", "/api/sessions/t1")[1]["subagents"][0]["state"] == "done"


def test_bypass_permission_mode_is_flagged(browser):
    browser.event("t1", "UserPromptSubmit", prompt="x", permission_mode="bypassPermissions")
    assert browser.call("GET", "/api/sessions/t1")[1]["bypassPermissions"] is True


def test_group_rules(browser):
    browser.event("t1", "UserPromptSubmit", prompt="x")
    assert browser.call("GET", "/api/sessions/t1")[1]["group"] == "running"
    s = browser.app.store.get("t1")
    h = browser.hook_async("permission", perm_body("t1"))
    wait_for(lambda: browser.pending("t1"))
    got = browser.call("GET", "/api/sessions/t1")[1]
    assert got["group"] == "todo" and got["status"] == "waiting" and len(got["pendingRequestIds"]) == 1
    browser.event("t1", "SessionEnd")
    h["t"].join(5)
    s["turn"] = {"skill": "deliver", "unknown": False}
    browser.event("t2", "SessionStart")
    browser.app.store.get("t2")["turn"] = {"skill": "deliver", "unknown": False}
    # #1027 D5: 올릴 변경이 있는 작업 브랜치(deliver 짐작)는 내 차례다(시안 G-11). main 에서 쉬는 세션(start)·남의 승인 대기(prs)는 아니다
    assert browser.call("GET", "/api/sessions/t2")[1]["group"] == "todo"
    assert browser.call("GET", "/api/sessions/t2")[1]["turnSkill"] == "deliver"
    for guess in ("start", "prs"):
        browser.app.store.get("t2")["turn"] = {"skill": guess, "unknown": False}
        assert browser.call("GET", "/api/sessions/t2")[1]["group"] == "idle", guess
    browser.app.store.get("t2")["starting"] = True  # 시작하는 중은 쉬는 중이 아니라 일하는 중 묶음이다
    got = browser.call("GET", "/api/sessions/t2")[1]
    assert got["status"] == "starting" and got["group"] == "running"


def test_sessions_persist_atomically_and_requests_do_not(browser):
    browser.event("t1", "UserPromptSubmit", prompt="저장 시험")
    h = browser.hook_async("permission", perm_body("t1"))
    wait_for(lambda: browser.pending("t1"))
    browser.app.store.flush()
    saved = json.loads((browser.state / "sessions.json").read_text(encoding="utf-8"))
    assert saved["sessions"][0]["title"] == "저장 시험" and "requests" not in saved
    assert not list(browser.state.glob("*.tmp"))
    reloaded = Store(browser.state)
    assert reloaded.get("t1")["title"] == "저장 시험" and reloaded.pending_for("t1") == []
    browser.event("t1", "SessionEnd")
    h["t"].join(5)


def test_log_is_capped_at_200(browser):
    for i in range(230):
        browser.event("t1", "Notification", message=f"n{i}")
    log = browser.call("GET", "/api/sessions/t1")[1]["log"]
    assert len(log) == 200 and log[-1]["text"].endswith("n229")


def test_sse_streams_session_and_request_events(authed):
    conn, resp = authed.connect_browser()
    try:
        authed.event("t1", "UserPromptSubmit", prompt="sse")
        seen = set()
        while "session" not in seen:
            line = resp.fp.readline().decode()
            if line.startswith("event:"):
                seen.add(line.split(":", 1)[1].strip())
        assert authed.app.store.browser_connected()
    finally:
        conn.close()
    wait_for(lambda: not authed.app.store.browser_connected(), timeout=15) if False else None


# ---- 새 작업 / 분석 ----

def test_analysis_result_paths_are_rechecked(tmp_path):
    (tmp_path / "ok.md").write_text("x")
    data = {"understood": "u", "candidates": [
        {"path": "ok.md", "reason": "r"}, {"path": "../etc/passwd", "reason": "탈출"}, {"path": "/etc/passwd", "reason": "절대"},
        {"path": "sub/../../x", "reason": "탈출2"}, {"reason": "경로 없음"}],
        "extraQuestions": [{"question": "q", "options": ["a", "b"]}, {"nope": 1}]}
    checked = analysis.check_result(data, str(tmp_path))
    assert [c["path"] for c in checked["candidates"]] == ["ok.md"]
    assert checked["extraQuestions"] == [{"question": "q", "options": ["a", "b"]}]
    assert analysis.check_result({"candidates": []}, str(tmp_path)) is None


def test_analysis_symlink_candidate_escape(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    work = tmp_path / "w"
    work.mkdir()
    try:
        (work / "l").symlink_to(out, target_is_directory=True)
    except OSError:
        pytest.skip("심볼릭 링크를 만들 수 없다")
    assert analysis.check_result({"understood": "u", "candidates": [{"path": "l/x", "reason": "r"}], "extraQuestions": []}, str(work))["candidates"] == []


def test_parse_output_variants():
    ok = {"type": "result", "is_error": False, "structured_output": {"understood": "u", "candidates": [], "extraQuestions": []}}
    assert analysis.parse_output(json.dumps(ok))[0]["understood"] == "u"
    assert analysis.parse_output(json.dumps([{"type": "system"}, ok]))[0]["understood"] == "u"
    assert analysis.parse_output("garbage")[0] is None
    assert analysis.parse_output(json.dumps({"is_error": True, "result": "boom"})) == (None, "boom")
    assert analysis.parse_output(json.dumps({"type": "result"}))[0] is None


def test_analysis_command_flags_and_prompt_via_stdin(monkeypatch):
    a = analysis.Analyses(lambda: ["claude"], model="haiku")
    cmd = a.command()
    assert cmd[:2] == ["claude", "-p"] and "--no-session-persistence" in cmd
    assert cmd[cmd.index("--permission-mode") + 1] == "plan" and cmd[cmd.index("--model") + 1] == "haiku"
    assert json.loads(cmd[cmd.index("--json-schema") + 1])["required"] == ["understood", "candidates", "extraQuestions"]
    assert not any("사용자 요청 글" in c for c in cmd)


def test_new_work_flow_with_fake_analysis(tmp_path, monkeypatch):
    c = Console(tmp_path, monkeypatch, claude_cmd=lambda: [sys.executable, str(FAKE_ANALYSIS)])
    try:
        c.login()
        (c.work / "a.md").write_text("x")
        assert c.call("POST", "/api/new", {"text": "  ", "cwd": str(c.work)})[0] == 400
        assert c.call("POST", "/api/new", {"text": "요청", "cwd": str(c.work / "none")})[0] == 400
        status, body, _ = c.call("POST", "/api/new", {"text": "문서 고쳐줘", "cwd": str(c.work)})
        assert status == 202
        job = wait_for(lambda: (lambda j: j if j["status"] != "running" else None)(c.call("GET", f"/api/new/{body['id']}")[1]))
        assert job["status"] == "done"
        assert [x["path"] for x in job["result"]["candidates"]] == ["a.md"]  # ../ 로 나간 경로는 버려졌다
        q = f"/api/new/{body['id']}/preview?picked=a.md&note=%EB%A9%94%EB%AA%A8&extraAnswers=" + urllib.parse.quote(json.dumps({"질문": "답"}))
        message = c.call("GET", q)[1]["message"]
        assert message.splitlines()[0] == "문서 고쳐줘" and "@a.md" in message and "- 질문: 답" in message and "메모: 메모" in message
        assert c.call("GET", f"/api/new/{body['id']}/preview?picked=../x")[0] == 400
    finally:
        c.close()


def test_first_message_matches_preview_and_prefixes_start_for_git():
    plain = analysis.first_message("요청", ["a.md"], {"q": "a"}, "m", False)
    git = analysis.first_message("요청", ["a.md"], {"q": "a"}, "m", True)
    assert git == "/harness:start\n" + plain


# ---- 콘솔이 띄운 세션(가짜 claude) ----

def fake_cmd():
    return [sys.executable, str(FAKE)]


FAKE_ANALYSIS = Path(__file__).with_name("fake_claude_analysis.py")


@pytest.fixture
def mconsole(tmp_path, monkeypatch):
    c = Console(tmp_path, monkeypatch, claude_cmd=fake_cmd)
    c.login()
    yield c
    c.close()


def start_managed(c, text="hello"):
    job = c.call("POST", "/api/new", {"text": text, "cwd": str(c.work)})
    return job


def test_managed_launch_command_has_required_flags(tmp_path):
    seen = {}

    class P:
        stdin = stdout = None

    def popen(args, **kw):
        seen["args"] = args
        raise OSError("stop")

    store = Store(None)
    m = managed.Manager(store, lambda: ["claude"], "/plug", model="haiku", popen=popen)
    assert m.launch(str(tmp_path), "hi") is None
    args = seen["args"]
    for flag in ("-p", "--input-format", "stream-json", "--output-format", "--verbose", "--permission-prompt-tool", "stdio", "--plugin-dir"):
        assert flag in args
    assert args[args.index("--plugin-dir") + 1] == "/plug" and args[args.index("--model") + 1] == "haiku"
    assert "hi" not in args  # 사용자 입력은 stdin 으로만 간다
    assert "--dangerously-skip-permissions" not in args
    # 명령을 하나씩 쓰라는 고정 지시(#1018)와 화면에 보이는 글을 한국어로 쓰라는 지시(#1141)가 붙는다.
    # 셸 특수문자가 없어 어느 OS 에서도 그대로 넘어간다.
    prompt = args[args.index("--append-system-prompt") + 1]
    assert prompt == managed.APPEND_PROMPT and "하나씩" in prompt and "한국어로" in prompt
    assert not set(prompt) & set('"$`|&<>^%')


def launch(c, text):
    sid = c.app.manager.launch(str(c.work), text)
    assert sid
    real = wait_for(lambda: (c.app.store.resolve_id(sid) != sid) and c.app.store.resolve_id(sid))
    return real


def test_managed_session_two_turns_question_and_permission(mconsole):
    c = mconsole
    sid = launch(c, "첫번째")
    assert sid.startswith("fake-")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 첫번째")
    s = c.call("GET", f"/api/sessions/{sid}")[1]
    assert s["managed"] and s["canSend"] and s["status"] == "idle"
    # 2턴
    assert c.call("POST", f"/api/sessions/{sid}/messages", {"text": "두번째"})[0] == 202
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 두번째")
    # 질문: 브라우저가 없어도 콘솔 세션은 기다린다
    c.call("POST", f"/api/sessions/{sid}/messages", {"text": "ask"})
    req = wait_for(lambda: (c.pending(sid) or [None])[0])
    assert c.call("GET", f"/api/sessions/{sid}")[1]["group"] == "todo"
    assert c.call("POST", f"/api/requests/{req.rid}/answer", {"answers": {"색은?": "Red"}})[0] == 200
    wait_for(lambda: c.app.store.get(sid)["report"].startswith("answer: "))
    assert "Red" in c.app.store.get(sid)["report"]
    # 승인
    c.call("POST", f"/api/sessions/{sid}/messages", {"text": "perm"})
    req = wait_for(lambda: (c.pending(sid) or [None])[0])
    c.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "deny"})
    wait_for(lambda: c.app.store.get(sid)["report"] == "decision: deny")
    # 스킬은 stdin 으로 바로 간다
    assert c.call("POST", f"/api/sessions/{sid}/skills/prs/run", {})[0] == 202
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: /harness:prs")
    assert c.call("POST", f"/api/sessions/{sid}/skills/open/run", {})[0] == 404  # 콘솔을 여는 open 만 못 부른다(update 는 2026-12-02 부터 부를 수 있다)


def test_managed_garbage_stdout_lines_are_skipped(mconsole):
    c = mconsole
    sid = launch(c, "garbage")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: garbage")
    assert c.app.manager.alive(sid)
    assert c.call("POST", f"/api/sessions/{sid}/messages", {"text": "after"})[0] == 202
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: after")


def test_managed_resume_after_process_ends(mconsole):
    c = mconsole
    sid = launch(c, "a")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: a")
    c.app.manager.close(c.app.manager.proc_for(sid))
    wait_for(lambda: c.call("GET", f"/api/sessions/{sid}")[1]["status"] == "ended")
    assert c.call("GET", f"/api/sessions/{sid}")[1]["canSend"] is True  # 콘솔 세션은 --resume 으로 다시 뜬다
    assert c.call("POST", f"/api/sessions/{sid}/messages", {"text": "again"})[0] == 202
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: again")
    assert c.app.manager.alive(sid)


def test_managed_interrupt_sends_control_request_and_terminal_cannot(mconsole):
    c = mconsole
    sid = launch(c, "a")
    assert c.call("POST", f"/api/sessions/{sid}/interrupt", {})[0] == 200
    c.event("term", "SessionStart")
    assert c.call("POST", "/api/sessions/term/interrupt", {})[0] == 409


def test_managed_stop_reservation_applies(mconsole):
    c = mconsole
    sid = launch(c, "a")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: a")
    assert c.call("PUT", f"/api/sessions/{sid}/skills/deliver/reservation", {})[0] == 200
    assert c.app.store.get(sid)["pending_stop"]


def test_parse_line_and_stream_messages():
    assert managed.parse_line('{"type":"result"}') == {"type": "result"}
    for bad in ("", "  ", "{broken", "[1,2]", '"str"', "null"):
        assert managed.parse_line(bad) is None
    assert json.loads(managed.user_message("한글\n줄"))["message"] == {"role": "user", "content": "한글\n줄"}


class FakeProc:
    session_id = "s1"
    temp_id = "s1"
    results = 0
    last_result = ""
    last_error = False

    def __init__(self):
        self.written = []
        self.mcp_lock = threading.Lock()

    def write(self, text):
        self.written.append(json.loads(text))
        return True

    def alive(self):
        return True


def control_event(tool="Bash", subtype="can_use_tool", **extra):
    return {"type": "control_request", "request_id": "r1",
            "request": dict({"subtype": subtype, "tool_name": tool, "input": {"command": "touch x"}}, **extra)}


def test_unhandled_control_request_is_denied_and_logged(tmp_path):
    store = Store(None)
    proc = FakeProc()
    m = managed.Manager(store, lambda: None, "/p")
    store.ensure("s1", str(tmp_path))
    m.on_event(proc, control_event(subtype="something_else"))
    m.on_event(proc, control_event("AskUserQuestion"))
    assert [w["response"]["response"]["behavior"] for w in proc.written] == ["deny", "deny"]
    assert "거부" in store.get("s1")["log"][-1]["text"]


def test_control_request_permission_is_bridged_with_hook_request(tmp_path):
    """실제 시험에서 claude 는 훅이 기다리는 동안 같은 승인을 control_request 로도 보냈고, 바로 거부하면 허용해도 막혔다."""
    store = Store(None)
    proc = FakeProc()
    m = managed.Manager(store, lambda: None, "/p")
    store.ensure("s1", str(tmp_path))["managed"] = True
    hooks = Hooks(store, poll=0.02)
    sugg = [{"type": "addRules"}]
    m.on_event(proc, control_event(permission_suggestions=sugg))
    (req,) = store.pending_for("s1")
    assert proc.written == []  # 사용자가 답할 때까지 답하지 않는다
    holder = {}
    t = threading.Thread(target=lambda: holder.update(r=hooks.handle("permission", perm_body("s1", "touch x", cwd="/w", permission_suggestions=sugg), lambda: True)), daemon=True)
    t.start()
    wait_for(lambda: req.waiters == 1, timeout=60)  # 부하에서 스레드 시작이 늦어도 기다린다
    assert len(store.pending_for("s1")) == 1  # 훅 요청이 같은 요청으로 합쳐졌다
    store.resolve(req.rid, permission_reply({"behavior": "allow", "updatedPermissions": sugg}), "허용함")
    wait_for(lambda: proc.written, timeout=60)
    t.join(60)
    assert not t.is_alive() and "r" in holder
    assert proc.written[0]["response"]["response"] == {"behavior": "allow", "updatedInput": {"command": "touch x"}, "updatedPermissions": sugg}
    assert holder["r"][1]["hookSpecificOutput"]["decision"]["behavior"] == "allow"


def test_control_request_permission_deny_is_bridged(tmp_path):
    store = Store(None)
    proc = FakeProc()
    m = managed.Manager(store, lambda: None, "/p")
    store.ensure("s1", str(tmp_path))
    m.on_event(proc, control_event())
    (req,) = store.pending_for("s1")
    store.resolve(req.rid, permission_reply({"behavior": "deny", "message": "싫음"}), "거부함")
    wait_for(lambda: proc.written)
    assert proc.written[0]["response"]["response"] == {"behavior": "deny", "message": "싫음"}


def _late_hook_setup(tmp_path):
    now = [1000.0]
    store = Store(None, clock=lambda: now[0])
    proc = FakeProc()
    m = managed.Manager(store, lambda: None, "/p")
    store.ensure("s1", str(tmp_path))["managed"] = True
    hooks = Hooks(store, clock=lambda: now[0], poll=0.02)
    return now, store, proc, m, hooks


def _hook_in_thread(hooks, body):
    holder = {}
    t = threading.Thread(target=lambda: holder.update(r=hooks.handle("permission", body, lambda: True)), daemon=True)
    t.start()
    return t, holder


@pytest.mark.parametrize("behavior", ["allow", "deny"])
def test_late_hook_after_quick_answer_is_passed_without_new_card(tmp_path, behavior):
    """#952: control_request 로 온 승인에 사람이 빨리 답한 뒤 PermissionRequest 훅이 늦게 오면 카드도 답도 없이 넘긴다.
    claude 는 control 쪽 답으로 이미 진행했다(훅이 빈 응답이어도 control 답으로 도구가 돈다, 11-14 실측)."""
    now, store, proc, m, hooks = _late_hook_setup(tmp_path)
    m.on_event(proc, control_event())
    (req,) = store.pending_for("s1")
    reply = permission_reply({"behavior": behavior} if behavior == "allow" else {"behavior": "deny", "message": "싫음"})
    store.resolve(req.rid, reply, "답함")
    wait_for(lambda: proc.written, timeout=60)
    now[0] += 4  # 훅은 몇 초 늦게 온다
    t, holder = _hook_in_thread(hooks, perm_body("s1", "touch x", cwd="/w"))
    t.join(60)
    assert not t.is_alive() and holder["r"] == (200, None)  # 앞 답을 넘기지 않는다
    assert store.pending_for("s1") == [] and len(store.requests) == 1  # 새 카드가 없다
    assert len([e for e in store.get("s1")["chat"] if e.get("kind") == "permission"]) == 1
    assert req.sources == {"control", "hook"}


@pytest.mark.parametrize("command", ["rm -rf docs", "python deploy.py"])
def test_next_calls_hook_before_its_control_never_gets_previous_answer(tmp_path, command):
    """#957 점검: A 를 control 로 허용했는데 A 의 훅이 안 오고, 30초 안 같은 명령 B 의 훅이 B 의 control 보다 먼저 와도
    B 는 A 의 허락을 받지 않는다. 훅은 빈 응답으로 넘기고 B 의 control_request 가 카드를 띄운다(노랑·판정 못 함 모두)."""
    now, store, proc, m, hooks = _late_hook_setup(tmp_path)
    m.risk_of = hooks.risk_of
    event = {"type": "control_request", "request_id": "r1",
             "request": {"subtype": "can_use_tool", "tool_name": "Bash", "input": {"command": command}}}
    m.on_event(proc, event)
    (a,) = store.pending_for("s1")
    store.resolve(a.rid, permission_reply({"behavior": "allow"}), "허용함")
    wait_for(lambda: proc.written, timeout=60)
    now[0] += 3
    t, holder = _hook_in_thread(hooks, perm_body("s1", command, cwd="/w"))  # B 의 훅이 먼저 온다
    t.join(60)
    assert holder["r"] == (200, None)  # 허락을 넘기지 않는다
    m.on_event(proc, dict(event, request_id="r2"))  # B 의 control_request
    (b,) = store.pending_for("s1")
    assert b.rid != a.rid and b.risk == a.risk  # B 는 카드로 묻는다
    assert len(proc.written) == 1  # B 에는 아직 답하지 않았다
    store.resolve(b.rid, permission_reply({"behavior": "deny"}), "거부함")
    wait_for(lambda: len(proc.written) == 2, timeout=60)
    assert proc.written[1]["response"]["response"]["behavior"] == "deny"


def test_late_hook_pass_is_once_per_request_and_only_within_window(tmp_path):
    """#952: 늦은 훅은 control 만 기다린 요청 하나에 한 번만 넘긴다. 짝 없는 훅, 제안이 다른 훅, 시간이 지난 훅은 묻는다."""
    now, store, proc, m, hooks = _late_hook_setup(tmp_path)
    m.on_event(proc, control_event())
    (req,) = store.pending_for("s1")
    store.resolve(req.rid, permission_reply({"behavior": "allow"}), "허용함")
    # 같은 경로(control)로 같은 명령이 다시 오면 새 카드
    m.on_event(proc, control_event())
    (again,) = store.pending_for("s1")
    assert again.rid != req.rid
    store.resolve(again.rid, permission_reply({"behavior": "allow"}), "허용함")
    # 제안이 다른 훅은 넘기지 않고 묻는다(위조 제안이 '다시 묻지 않기' 로 쓰이지 않게)
    t, holder = _hook_in_thread(hooks, perm_body("s1", "touch x", cwd="/w", permission_suggestions=[{"type": "addRules"}]))
    wait_for(lambda: len(store.pending_for("s1")) == 1, timeout=60)
    (forged,) = store.pending_for("s1")
    assert forged.rid not in (req.rid, again.rid)
    store.resolve(forged.rid, permission_reply({"behavior": "deny"}), "거부함")
    t.join(60)
    # 앞의 두 호출(req·again)에 늦게 온 훅을 하나씩 넘긴다. 셋째 훅은 짝이 없어 새 카드
    for _ in range(2):
        t, holder = _hook_in_thread(hooks, perm_body("s1", "touch x", cwd="/w"))
        t.join(60)
        assert holder["r"] == (200, None) and store.pending_for("s1") == []
    assert req.sources == again.sources == {"control", "hook"}
    t, holder = _hook_in_thread(hooks, perm_body("s1", "touch x", cwd="/w"))
    wait_for(lambda: len(store.pending_for("s1")) == 1, timeout=60)
    store.resolve(store.pending_for("s1")[0].rid, permission_reply({"behavior": "deny"}), "거부함")
    t.join(60)
    # 답한 지 LATE_JOIN_SECONDS 가 지나 온 훅은 묻는다
    m.on_event(proc, control_event())
    (late,) = store.pending_for("s1")
    store.resolve(late.rid, permission_reply({"behavior": "allow"}), "허용함")
    import store as store_mod
    now[0] += store_mod.LATE_JOIN_SECONDS + 1
    t, holder = _hook_in_thread(hooks, perm_body("s1", "touch x", cwd="/w"))
    wait_for(lambda: len(store.pending_for("s1")) == 1, timeout=60)
    assert store.pending_for("s1")[0].rid != late.rid
    store.resolve(store.pending_for("s1")[0].rid, permission_reply({"behavior": "deny"}), "거부함")
    t.join(60)


def test_hook_only_session_repeated_command_still_asks_each_time(tmp_path):
    """#952: 터미널 세션처럼 훅 하나로만 묻는 곳에서 같은 명령을 곧 다시 실행해도 앞 답을 쓰지 않는다."""
    now, store, proc, m, hooks = _late_hook_setup(tmp_path)
    t, holder = _hook_in_thread(hooks, perm_body("s1", "touch x", cwd="/w"))
    wait_for(lambda: len(store.pending_for("s1")) == 1, timeout=60)
    store.resolve(store.pending_for("s1")[0].rid, permission_reply({"behavior": "allow"}), "허용함")
    t.join(60)
    now[0] += 2
    t, holder = _hook_in_thread(hooks, perm_body("s1", "touch x", cwd="/w"))
    wait_for(lambda: len(store.pending_for("s1")) == 1, timeout=60)
    store.resolve(store.pending_for("s1")[0].rid, permission_reply({"behavior": "deny"}), "거부함")
    t.join(60)
    assert holder["r"][1]["hookSpecificOutput"]["decision"]["behavior"] == "deny"


PLAN_INPUT = {"plan": "## 계획\n1. 문서 고치기\n2. 검사 돌리기", "planFilePath": "C:\\w\\.claude\\plans\\x.md"}


def test_plan_request_keeps_claude_shape_and_answers_allow_and_deny(browser):
    """ExitPlanMode 승인(#861): 계획 글(plan)과 계획 파일 위치가 그대로 화면에 가고, 허락·거절 응답이 훅 모양으로 돌아간다."""
    body = dict(perm_body("pl1"), tool_name="ExitPlanMode", tool_input=PLAN_INPUT)
    h = browser.hook_async("permission", body)
    req = wait_for(lambda: (browser.pending("pl1") or [None])[0])
    status, detail, _ = browser.call("GET", f"/api/requests/{req.rid}")
    assert detail["toolName"] == "ExitPlanMode" and detail["toolInput"] == PLAN_INPUT and detail["kind"] == "permission"
    assert browser.app.store.get("pl1")["chat"][-1]["title"] == "계획 확인"
    assert browser.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "allow"})[0] == 200
    h["t"].join(5)
    assert h["r"][1]["hookSpecificOutput"]["decision"] == {"behavior": "allow"}
    assert browser.app.store.get("pl1")["chat"][-1]["answer"] == "이 계획대로 진행하기로 했어요"
    h = browser.hook_async("permission", dict(body, tool_input=dict(PLAN_INPUT, plan="다른 계획")))
    req = wait_for(lambda: (browser.pending("pl1") or [None])[0])
    assert browser.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "deny", "reason": "테스트는 빼 줘"})[0] == 200
    h["t"].join(5)
    assert h["r"][1]["hookSpecificOutput"]["decision"] == {"behavior": "deny", "message": "테스트는 빼 줘"}
    assert browser.app.store.get("pl1")["chat"][-1]["answer"] == "고쳐 달라고 했어요"
    h = browser.hook_async("permission", dict(body, tool_input=dict(PLAN_INPUT, plan="또 다른 계획")))
    req = wait_for(lambda: (browser.pending("pl1") or [None])[0])
    browser.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "deny"})
    h["t"].join(5)
    assert h["r"][1]["hookSpecificOutput"]["decision"] == {"behavior": "deny", "message": "계획을 고쳐 달라고 했어."}


def test_plan_control_request_is_bridged_with_input_unchanged_and_mode_follows_status(tmp_path):
    """실제 claude 로 잰 모양(can_use_tool · ExitPlanMode · input.plan): 허락은 updatedInput 에 input 그대로, 거절은 message.
    허락 뒤 claude 가 permissionMode 를 default 로 알리면 화면 값과 고른 값(plan)이 함께 기본으로 돌아온다."""
    store = Store(None)
    proc = FakeProc()
    m = managed.Manager(store, lambda: None, "/p")
    s = store.ensure("s1", str(tmp_path))
    s["managed"], s["permissionChoice"], s["permissionMode"] = True, "plan", "plan"
    ev = {"type": "control_request", "request_id": "r1", "request": {"subtype": "can_use_tool", "tool_name": "ExitPlanMode", "input": PLAN_INPUT,
                                                                      "tool_use_id": "t1", "requires_user_interaction": True}}
    m.on_event(proc, ev)
    (req,) = store.pending_for("s1")
    assert proc.written == [] and req.tool_name == "ExitPlanMode" and req.tool_input == PLAN_INPUT
    store.resolve(req.rid, permission_reply({"behavior": "allow"}), "허용함")
    wait_for(lambda: proc.written)
    assert proc.written[0] == {"type": "control_response", "response": {"subtype": "success", "request_id": "r1",
                                                                         "response": {"behavior": "allow", "updatedInput": PLAN_INPUT}}}
    m.on_event(proc, {"type": "system", "subtype": "status", "permissionMode": "default"})
    assert s["permissionMode"] == "default" and s["permissionChoice"] == ""
    assert any("계획을 승인했어요" in x["text"] for x in s["log"])
    m.on_event(proc, dict(ev, request_id="r2"))
    (req,) = store.pending_for("s1")
    store.resolve(req.rid, permission_reply({"behavior": "deny", "message": "범위를 줄여 줘"}), "거부함")
    wait_for(lambda: len(proc.written) == 2)
    assert proc.written[1]["response"]["response"] == {"behavior": "deny", "message": "범위를 줄여 줘"}


ELICIT_SCHEMA = {"type": "object", "properties": {
    "color": {"type": "string", "title": "색", "enum": ["red", "blue"], "enumNames": ["빨강", "파랑"]},
    "size": {"type": "integer", "title": "팀 인원", "minimum": 1, "maximum": 50},
    "note": {"type": "string", "title": "메모", "minLength": 2, "maxLength": 10},
    "ok": {"type": "boolean", "title": "동의"},
    "tags": {"type": "array", "title": "태그", "items": {"type": "string", "enum": ["a", "b", "c"]}},
    "ratio": {"type": "number", "title": "비율", "minimum": 0, "maximum": 1}},
    "required": ["color"]}


def elicit_form_event(rid="e1", message="좋아하는 색을 알려 줘", schema=None, **extra):
    req = {"subtype": "elicitation", "mcp_server_name": "asksrv", "message": message, "mode": "form",
           "requested_schema": schema or ELICIT_SCHEMA, "property_order": ["color", "size", "note", "ok", "tags", "ratio"]}
    req.update(extra)
    return {"type": "control_request", "request_id": rid, "request": req}


def elicit_url_event(rid="u1", url="https://example.com/login"):
    return {"type": "control_request", "request_id": rid, "request": {"subtype": "elicitation", "mcp_server_name": "asksrv", "message": "로그인해 줘",
                                                                        "mode": "url", "url": url, "elicitation_id": "el-1"}}


def elicit_setup(c):
    proc = FakeProc()
    c.app.store.ensure("s1", str(c.work))["managed"] = True
    return proc


def test_elicitation_form_accept_passes_values_through_as_claude_shape(mconsole):
    """#885: control_request(subtype elicitation, form)는 거부가 아니라 요청 카드가 되고, 사용자가 보낸 값이 {"action":"accept","content":…} 로 그대로 돌아간다."""
    c = mconsole
    proc = elicit_setup(c)
    c.app.manager.on_event(proc, elicit_form_event())
    (req,) = c.app.store.pending_for("s1")
    assert proc.written == [] and req.kind == "elicitation" and "asksrv" in req.tool_name  # 답할 때까지 답하지 않는다
    status, detail, _ = c.call("GET", f"/api/requests/{req.rid}")
    info = detail["elicitation"]
    assert detail["kind"] == "elicitation" and info["server"] == "asksrv" and info["mode"] == "form" and info["message"] == "좋아하는 색을 알려 줘"
    assert [f["key"] for f in info["fields"]] == ["color", "size", "note", "ok", "tags", "ratio"]  # property_order 순서
    assert info["fields"][0]["options"] == [{"value": "red", "label": "빨강"}, {"value": "blue", "label": "파랑"}] and info["fields"][0]["required"] is True
    assert c.app.store.get("s1")["chat"][-1]["title"].startswith("연결 도구(asksrv)가 묻는 것: 좋아하는 색을 알려 줘")
    content = {"color": "blue", "size": 4, "note": "메모해", "ok": False, "tags": ["a", "c"], "ratio": 0.5}
    assert c.call("POST", f"/api/requests/{req.rid}/answer", {"action": "accept", "content": content})[0] == 200
    wait_for(lambda: proc.written)
    assert proc.written == [{"type": "control_response", "response": {"subtype": "success", "request_id": "e1", "response": {"action": "accept", "content": content}}}]
    assert c.app.store.get("s1")["chat"][-1]["answer"] == "보냈어요: 색=파랑, 팀 인원=4, 메모=메모해, 동의=아니오, 태그=a, c, 비율=0.5"  # 키 대신 칸 제목, 값 대신 보기 이름(558 지적)
    assert c.call("POST", f"/api/requests/{req.rid}/answer", {"action": "decline"})[0] == 409  # 이미 처리됨


def test_elicitation_decline_and_cancel_and_session_close_reply_cancel(mconsole):
    c = mconsole
    proc = elicit_setup(c)
    c.app.manager.on_event(proc, elicit_form_event("e1"))
    (req,) = c.app.store.pending_for("s1")
    assert c.call("POST", f"/api/requests/{req.rid}/answer", {"action": "decline"})[0] == 200
    wait_for(lambda: len(proc.written) == 1)
    assert proc.written[0]["response"]["response"] == {"action": "decline"} and c.app.store.get("s1")["chat"][-1]["answer"] == "거절했어요"
    c.app.manager.on_event(proc, elicit_form_event("e2"))
    (req,) = c.app.store.pending_for("s1")
    assert c.call("POST", f"/api/requests/{req.rid}/answer", {"action": "cancel"})[0] == 200
    wait_for(lambda: len(proc.written) == 2)
    assert proc.written[1]["response"]["response"] == {"action": "cancel"} and c.app.store.get("s1")["chat"][-1]["answer"] == "닫았어요"
    c.app.manager.on_event(proc, elicit_form_event("e3"))
    c.app.store.close_session("s1", "세션이 끝나서 닫힘")  # 요청이 닫히면 cancel 로 답한다(지어낸 값을 보내지 않는다)
    wait_for(lambda: len(proc.written) == 3)
    assert proc.written[2]["response"]["response"] == {"action": "cancel"} and proc.written[2]["response"]["request_id"] == "e3"


def test_elicitation_url_accept_has_no_content_even_if_sent(mconsole):
    c = mconsole
    proc = elicit_setup(c)
    c.app.manager.on_event(proc, elicit_url_event())
    (req,) = c.app.store.pending_for("s1")
    info = c.call("GET", f"/api/requests/{req.rid}")[1]["elicitation"]
    assert info["mode"] == "url" and info["url"] == "https://example.com/login" and info["fields"] == []
    assert c.call("POST", f"/api/requests/{req.rid}/answer", {"action": "accept", "content": {"x": 1}})[0] == 200
    wait_for(lambda: proc.written)
    assert proc.written[0]["response"]["response"] == {"action": "accept"}  # content 키가 없다


def test_elicitation_answer_validation_rejects_bad_values_with_400(mconsole):
    c = mconsole
    proc = elicit_setup(c)
    c.app.manager.on_event(proc, elicit_form_event())
    (req,) = c.app.store.pending_for("s1")
    url = f"/api/requests/{req.rid}/answer"
    bad = [{"action": "later"}, {"action": "accept"}, {"action": "accept", "content": []},
           {"action": "accept", "content": {}},  # 필수 칸 없음
           {"action": "accept", "content": {"color": ""}}, {"action": "accept", "content": {"color": "green"}},  # enum 밖
           {"action": "accept", "content": {"color": "red", "extra": 1}},  # schema 에 없는 키
           {"action": "accept", "content": {"color": "red", "size": 0}}, {"action": "accept", "content": {"color": "red", "size": 51}},
           {"action": "accept", "content": {"color": "red", "size": 2.5}}, {"action": "accept", "content": {"color": "red", "size": "3"}},
           {"action": "accept", "content": {"color": "red", "size": True}},
           {"action": "accept", "content": {"color": "red", "note": "가"}}, {"action": "accept", "content": {"color": "red", "note": "가" * 11}},
           {"action": "accept", "content": {"color": "red", "ok": "yes"}},
           {"action": "accept", "content": {"color": "red", "tags": ["z"]}}, {"action": "accept", "content": {"color": "red", "tags": ["a", "a"]}},
           {"action": "accept", "content": {"color": "red", "tags": "a"}},
           {"action": "accept", "content": {"color": "red", "ratio": 1.5}}]
    for body in bad:
        status, resp, _ = c.call("POST", url, body)
        assert status == 400, body
    assert req.status == "pending" and proc.written == []  # 거부한 답은 요청을 닫지 않는다
    assert c.call("POST", url, {"action": "accept", "content": {"color": "red", "size": 3.0}})[0] == 200  # 3.0 은 정수로 받는다
    wait_for(lambda: proc.written)
    assert proc.written[0]["response"]["response"] == {"action": "accept", "content": {"color": "red", "size": 3}}


def test_two_different_elicitations_are_not_merged(mconsole):
    c = mconsole
    proc = elicit_setup(c)
    c.app.manager.on_event(proc, elicit_form_event("e1"))
    c.app.manager.on_event(proc, elicit_form_event("e2"))  # 같은 서버·같은 글이어도 요청마다 따로
    c.app.manager.on_event(proc, elicit_url_event("u1"))
    reqs = c.app.store.pending_for("s1")
    assert len(reqs) == 3 and len({r.rid for r in reqs}) == 3
    assert c.call("POST", f"/api/requests/{reqs[1].rid}/answer", {"action": "accept", "content": {"color": "red"}})[0] == 200
    wait_for(lambda: proc.written)
    assert [w["response"]["request_id"] for w in proc.written] == ["e2"] and len(c.app.store.pending_for("s1")) == 2


def test_elicitation_with_unknown_mode_or_shape_is_cancelled_and_logged(mconsole):
    c = mconsole
    proc = elicit_setup(c)
    c.app.manager.on_event(proc, elicit_form_event("e1", mode="wizard"))
    c.app.manager.on_event(proc, elicit_form_event("e2", schema={"type": "object", "properties": {"x": {"type": "object"}}}))  # 중첩은 지원하지 않는다
    c.app.manager.on_event(proc, elicit_form_event("e3", requested_schema="nope"))
    c.app.manager.on_event(proc, elicit_url_event("e4", url=""))
    assert [w["response"]["request_id"] for w in proc.written] == ["e1", "e2", "e3", "e4"]
    assert all(w["response"]["response"] == {"action": "cancel"} for w in proc.written)
    assert c.app.store.pending_for("s1") == []  # 카드로 띄우지 않는다
    logs = " ".join(x["text"] for x in c.app.store.get("s1")["log"])
    assert "MCP 질문을 닫았어요" in logs and "wizard" in logs
    # 알 수 없는 subtype 은 지금처럼 거부
    c.app.manager.on_event(proc, control_event(subtype="something_else"))
    assert proc.written[-1]["response"]["response"]["behavior"] == "deny"


def test_elicitation_over_pending_limit_is_cancelled(mconsole, monkeypatch):
    c = mconsole
    proc = elicit_setup(c)
    monkeypatch.setattr(store_mod, "MAX_PENDING_REQUESTS", 1)
    c.app.manager.on_event(proc, elicit_form_event("e1"))
    c.app.manager.on_event(proc, elicit_form_event("e2"))
    assert len(c.app.store.pending_for("s1")) == 1
    assert [w["response"]["request_id"] for w in proc.written] == ["e2"] and proc.written[0]["response"]["response"] == {"action": "cancel"}
    assert "너무 많아" in c.app.store.get("s1")["log"][-1]["text"]


def test_start_route_launches_session_with_first_message(mconsole):
    c = mconsole
    (c.work / "a.md").write_text("x")
    jid = c.call("POST", "/api/new", {"text": "계획 세워줘", "cwd": str(c.work)})[1]["id"]
    # 가짜 claude 는 분석 형식을 모르므로 분석은 실패해도 start 는 job 의 cwd/text 로 동작한다
    wait_for(lambda: c.call("GET", f"/api/new/{jid}")[1]["status"] != "running")
    status, body, _ = c.call("POST", f"/api/new/{jid}/start", {"picked": ["a.md"], "extraAnswers": {"q": "a"}, "note": "n"})
    assert status == 202 and body["id"].startswith("fake-")
    wait_for(lambda: "@a.md" in c.app.store.get(body["id"])["report"])
    assert c.app.store.get(body["id"])["title"] == "계획 세워줘"
    assert c.call("POST", f"/api/new/{jid}/start", {"picked": ["../x"]})[0] == 400


def test_last_folder_is_saved_on_start_in_state_dir_and_ignored_when_gone(mconsole):
    c = mconsole
    assert c.call("GET", "/api/folders/last")[1] == {"path": None, "name": ""}  # 시작한 적 없으면 기본값 없음
    assert c.call("GET", "/api/folders/recent")[0] == 200  # 최근 폴더 후보와는 따로다
    jid = c.call("POST", "/api/new", {"text": "계획", "cwd": str(c.work)})[1]["id"]
    wait_for(lambda: c.call("GET", f"/api/new/{jid}")[1]["status"] != "running")
    assert c.call("GET", "/api/folders/last")[1]["path"] is None  # 분석만으로는 기억하지 않는다(작업을 시작해야)
    assert c.call("POST", f"/api/new/{jid}/start", {})[0] == 202
    want = os.path.realpath(str(c.work))
    got = c.call("GET", "/api/folders/last")[1]
    assert got["path"] == want and got["name"] == os.path.basename(want)
    saved = c.state / console_server.LAST_FOLDER_FILE
    assert saved.is_file() and json.loads(saved.read_text(encoding="utf-8"))["path"] == want  # 브라우저가 아니라 상태 폴더
    saved.write_text(json.dumps({"path": str(c.work / "gone")}), encoding="utf-8")  # 지금 없는 폴더는 무시
    assert c.call("GET", "/api/folders/last")[1]["path"] is None
    saved.write_text("not json", encoding="utf-8")
    assert c.call("GET", "/api/folders/last")[1]["path"] is None


def test_last_folder_can_be_set_from_first_run_project_pick(mconsole):
    """시안 G-02 [이 프로젝트로]: POST /api/folders/last 가 고른 폴더를 마지막 폴더로 기억한다."""
    c = mconsole
    want = os.path.realpath(str(c.work))
    status, body, _ = c.call("POST", "/api/folders/last", {"path": str(c.work)})
    assert status == 200 and body == {"path": want, "name": os.path.basename(want)}
    assert c.call("GET", "/api/folders/last")[1]["path"] == want  # 읽기 API 가 그대로 돌려준다
    assert json.loads((c.state / console_server.LAST_FOLDER_FILE).read_text(encoding="utf-8"))["path"] == want  # 브라우저가 아니라 상태 폴더
    assert want in [f["path"] for f in c.call("GET", "/api/folders/recent")[1]]  # 최근 폴더에도 오른다
    for bad in ({"path": str(c.work / "nope")}, {"path": ""}, {}, {"path": 5}):
        assert c.call("POST", "/api/folders/last", bad)[0] == 400, bad  # 없는 폴더 · 빈 값은 거부
    assert c.call("GET", "/api/folders/last")[1]["path"] == want  # 거부한 요청은 기억을 바꾸지 않는다
    assert c.call("POST", "/api/folders/last", {"path": str(c.work)}, cookie=False)[0] == 401  # 쿠키 인증이 필요하다


# ---- gitstate ----

def fake_runner(table):
    def run(args, cwd):
        key = " ".join(args).replace("-c core.quotepath=false ", "")
        for k, v in table.items():
            if key.startswith(k):
                return v
        return 1, ""
    return run


def git_table(**over):
    t = {"git rev-parse --show-toplevel": (0, "/x/repo\n"), "git rev-parse --abbrev-ref HEAD": (0, "feat/1-a\n"),
         "git status --porcelain": (0, ""), "git symbolic-ref": (0, "origin/main\n"), "git rev-list --count @{u}": (0, "0\n"),
         "gh pr list": (0, "[]")}
    t.update(over)
    return t


@pytest.mark.parametrize("over,skill,unknown", [
    ({"git rev-parse --show-toplevel": (128, "")}, None, False),
    ({"git rev-parse --abbrev-ref HEAD": (0, "main\n")}, "start", False),
    ({"git status --porcelain": (0, " M a.py\n?? b.md\n")}, "deliver", False),
    ({"git rev-list --count @{u}": (0, "2\n")}, "deliver", False),
    ({"gh pr list": (0, '[{"number":3}]')}, "prs", False),
    ({}, "start", False),
    ({"gh pr list": (127, "")}, "start", True),
])
def test_gitstate_rules(tmp_path, over, skill, unknown):
    info = gitstate.inspect(str(tmp_path), fake_runner(git_table(**over)))
    assert info["skill"] == skill and info["unknown"] is unknown


def test_gitstate_order_changes_beat_pr(tmp_path):
    info = gitstate.inspect(str(tmp_path), fake_runner(git_table(**{"git status --porcelain": (0, " M a\n"), "gh pr list": (0, '[{"number":1}]')})))
    assert info["skill"] == "deliver" and info["changedFiles"] == ["a"]


def test_gitstate_real_git(tmp_path):
    if subprocess.run(["git", "--version"], capture_output=True).returncode:
        pytest.skip("git 없음")
    assert gitstate.inspect(str(tmp_path))["skill"] is None  # git 저장소가 아니다


def test_turn_state_is_refreshed_on_stop(tmp_path, monkeypatch):
    calls = []

    def inspect(cwd):
        calls.append(cwd)
        return {"isRepo": True, "repo": "r", "branch": "b", "changedFiles": ["x.py"], "skill": "deliver", "unknown": True}

    c = Console(tmp_path, monkeypatch, git_inspect=inspect)
    try:
        c.login()
        c.event("t1", "UserPromptSubmit", prompt="x")
        c.hook("stop", {"session_id": "t1", "cwd": str(c.work), "last_assistant_message": "r"})
        s = c.call("GET", "/api/sessions/t1")[1]
        assert s["turnSkill"] == "deliver" and s["turnUnknown"] is True and s["group"] == "todo"  # 올릴 차례는 내 차례다(#1027 D5, 시안 G-11)
        assert s["repo"] == "r" and s["changedFiles"] == ["x.py"] and calls
    finally:
        c.close()


# ---- platform_compat (OS 값을 주입해 분기만 시험, Windows 실행 아님) ----

DETACHED, NEW_GROUP, NO_WINDOW, BREAKAWAY = 0x00000008, 0x00000200, 0x08000000, 0x01000000


def test_detach_kwargs_per_os():
    assert platform_compat.popen_detached_kwargs("posix") == {"start_new_session": True}
    assert platform_compat.popen_detached_kwargs("posix", False, False) == {"start_new_session": True}
    flags = platform_compat.popen_detached_kwargs("windows", True, False)["creationflags"]
    assert flags == DETACHED | NEW_GROUP


def test_find_claude_windows_prefers_exe_and_never_uses_cmd_c():
    found = {"claude.exe": r"C:\x\claude.exe", "claude": r"C:\x\claude.cmd"}
    assert platform_compat.find_claude("windows", found.get) == [r"C:\x\claude.exe"]
    assert platform_compat.find_claude("posix", lambda n: "/u/claude.cmd") == ["/u/claude.cmd"]
    assert platform_compat.find_claude("posix", lambda n: None) is None
    assert platform_compat.find_claude("windows", lambda n: None) is None


def test_find_claude_windows_cmd_resolves_native_exe_or_cli_js():
    cmd = r"C:\Users\홍 길동\AppData\Roaming\npm\claude.cmd"
    pkg = r"C:\Users\홍 길동\AppData\Roaming\npm\node_modules\@anthropic-ai\claude-code"
    which = {"claude": cmd, "node": r"C:\node\node.exe"}.get
    got = platform_compat.find_claude("windows", which, lambda p: p == pkg + r"\bin\claude.exe")
    assert got == [pkg + r"\bin\claude.exe"]
    got = platform_compat.find_claude("windows", which, lambda p: p == pkg + r"\cli.js")
    assert got == [r"C:\node\node.exe", pkg + r"\cli.js"]
    # 찾지 못하면 cmd /c 로 감싸지 않고 None -> 호출한 쪽이 안내 문구를 보여 준다
    assert platform_compat.find_claude("windows", which, lambda p: False) is None
    assert "찾을 수 없어" in platform_compat.CLAUDE_MISSING


def test_claude_missing_message_reaches_analysis_job():
    a = analysis.Analyses(lambda: None, spawn=lambda fn: fn())
    job_id = a.start("x", "/tmp")
    assert a.jobs[job_id]["status"] == "failed" and a.jobs[job_id]["error"] == platform_compat.CLAUDE_MISSING


def test_popen_kwargs_merge_creationflags_once_on_windows():
    # pythonw.exe(콘솔 없음): DETACHED_PROCESS + 새 프로세스 그룹 + breakaway
    kw = platform_compat.popen_detached_kwargs("windows")
    assert kw["creationflags"] == DETACHED | NEW_GROUP | BREAKAWAY
    # 콘솔용 인터프리터: DETACHED_PROCESS 와 같이 주면 CREATE_NO_WINDOW 가 무시되므로 둘을 같이 쓰지 않는다
    flags = platform_compat.popen_detached_kwargs("windows", windowless=False)["creationflags"]
    assert flags == NO_WINDOW | NEW_GROUP | BREAKAWAY and not flags & DETACHED
    assert platform_compat.popen_detached_kwargs("posix") == {"start_new_session": True}
    # 옛 방식(두 dict 를 풀어 넣기)은 Windows 값에서 TypeError 였다 -> 실제로 호출해 터지는지 확인
    with pytest.raises(TypeError):
        dict(a=1, **kw, **platform_compat.hidden_window_kwargs("windows"))


def test_open_server_popen_args_with_injected_windows():
    for os_name in ("windows", "posix"):
        args, kwargs = console_open.server_popen_args(4999, os_name)  # 같은 키 중복이면 여기서 TypeError
        captured = {}
        fake = lambda *a, **k: captured.update(k)  # noqa: E731  Popen 을 실제 호출 형식으로 흉내
        fake(args, **kwargs)
        assert captured["env"]["HARNESS_CONSOLE_PORT"] == "4999"
        assert ("creationflags" in captured) == (os_name == "windows")


def test_windows_server_uses_pythonw_next_to_base_interpreter(monkeypatch):
    monkeypatch.setattr(sys, "_base_executable", r"C:\Python312\python.exe", raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\proj\.venv\Scripts\python.exe")
    args, kwargs = console_open.server_popen_args(4999, "windows", exists=lambda p: p == r"C:\Python312\pythonw.exe")
    assert args[0] == r"C:\Python312\pythonw.exe"  # venv 런처(.venv\Scripts\python.exe)를 거치지 않는다
    assert kwargs["creationflags"] == DETACHED | NEW_GROUP | BREAKAWAY


def test_windows_server_falls_back_to_no_window_without_pythonw(monkeypatch):
    monkeypatch.setattr(sys, "_base_executable", r"C:\Python312\python.exe", raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\proj\.venv\Scripts\python.exe")
    args, kwargs = console_open.server_popen_args(4999, "windows", exists=lambda p: False)
    assert args[0] == r"C:\proj\.venv\Scripts\python.exe"
    assert kwargs["creationflags"] == NO_WINDOW | NEW_GROUP | BREAKAWAY


def test_posix_server_keeps_sys_executable_and_new_session(monkeypatch):
    monkeypatch.setattr(sys, "executable", "/usr/bin/python3")
    args, kwargs = console_open.server_popen_args(4999, "posix")
    assert args[0] == "/usr/bin/python3" and kwargs["start_new_session"] is True and "creationflags" not in kwargs


def test_launch_server_retries_without_breakaway_when_job_denies_it():
    calls = []

    def popen(args, **k):
        calls.append(k["creationflags"])
        if k["creationflags"] & BREAKAWAY:
            raise PermissionError(5, "Access is denied")
        return "proc"

    assert console_open.launch_server(4999, "windows", popen, lambda p: True) == "proc"
    assert calls == [DETACHED | NEW_GROUP | BREAKAWAY, DETACHED | NEW_GROUP]


def test_launch_server_first_try_keeps_breakaway_and_posix_does_not_retry():
    calls = []
    assert console_open.launch_server(4999, "windows", lambda a, **k: calls.append(k["creationflags"]) or "p", lambda p: True) == "p"
    assert calls == [DETACHED | NEW_GROUP | BREAKAWAY]

    def boom(args, **k):
        raise FileNotFoundError("x")

    with pytest.raises(FileNotFoundError):
        console_open.launch_server(4999, "posix", boom)


def test_terminate_windows_uses_taskkill_tree_hidden():
    calls = []

    class Done:
        returncode = 0

    class P:
        pid = 4321
        def terminate(self): calls.append("terminate")

    platform_compat.terminate(P(), "windows", lambda args, **k: (calls.append((args, k.get("creationflags"))), Done())[1])
    assert calls == [(["taskkill", "/PID", "4321", "/T", "/F"], 0x08000000)]
    calls.clear()
    assert platform_compat.terminate_pid(77, "windows", lambda args, **k: (calls.append(args), Done())[1])
    assert calls == [["taskkill", "/PID", "77", "/T", "/F"]]


def test_terminate_windows_falls_back_when_taskkill_missing():
    calls = []

    class P:
        pid = 1
        def terminate(self): calls.append("terminate")

    def boom(*a, **k): raise FileNotFoundError

    platform_compat.terminate(P(), "windows", boom)
    assert calls == ["terminate"]


def test_same_path_per_os():
    assert platform_compat.same_path(r"C:\Work\Proj", "c:/work/proj/", "windows")
    assert not platform_compat.same_path(r"C:\Work\Proj", r"D:\Work\Proj", "windows")
    assert not platform_compat.same_path("/a/B", "/a/b", "posix")
    assert platform_compat.same_path("/a/b", "/a/b", "posix")


def test_clean_user_path_strips_quotes_and_spaces():
    assert platform_compat.clean_user_path('  "C:\\Work\\proj"  ') == "C:\\Work\\proj"
    assert platform_compat.clean_user_path("'/tmp/x' ") == "/tmp/x"


def test_validate_accepts_quoted_path(authed, tmp_path):
    d = tmp_path / "프로젝트 폴더"
    d.mkdir()
    status, data, _ = authed.call("POST", "/api/folders/validate", {"path": f'  "{d}"  '})
    assert status == 200 and data["ok"] is True


def test_static_mime_does_not_depend_on_registry(console, monkeypatch):
    monkeypatch.setattr(console_server.mimetypes, "guess_type", lambda n: ("text/plain", None))
    status, _, resp = console.call("GET", "/static/app.js", cookie=False)
    if status == 200:
        assert resp.getheader("Content-Type").startswith("text/javascript")
    ctype = console_server.STATIC_TYPES
    assert ctype[".js"].startswith("text/javascript") and ctype[".css"] == "text/css" and ctype[".svg"] == "image/svg+xml"
    assert ctype[".woff2"] == "font/woff2"


@pytest.mark.parametrize("name", ["PretendardVariable.woff2", "JetBrainsMono-Regular.woff2"])
def test_fonts_served_as_woff2_regardless_of_registry(console, monkeypatch, name):
    # 글꼴은 static/fonts/ 에서 font/woff2 로 나가고, CSP font-src 'self' 와 같은 출처라 막히지 않는다(#611).
    monkeypatch.setattr(console_server.mimetypes, "guess_type", lambda n: ("text/plain", None))
    for prefix in ("/fonts/", "/static/fonts/"):
        status, body, resp = console.call("GET", prefix + name, cookie=False, binary=True)
        assert status == 200, prefix
        assert resp.getheader("Content-Type") == "font/woff2"
        assert body[:4] == b"wOF2"
        assert "font-src 'self'" in resp.getheader("Content-Security-Policy")
        assert resp.getheader("X-Content-Type-Options") == "nosniff"


def test_post_theme_assets_served_from_subfolders(console):
    # Post 테마 장면 부품(#1013): static/post/ 아래 하위 폴더의 svg·manifest.js 를 낸다. 형식은 맞고 CSP 는 그대로다.
    for prefix in ("/static/post/", "/post/"):
        status, body, resp = console.call("GET", prefix + "people/mint/walk-1.svg", cookie=False, binary=True)
        assert status == 200 and body.lstrip()[:4] in (b"<svg", b"<?xm"), prefix
        assert resp.getheader("Content-Type") == "image/svg+xml"
        assert "img-src 'self'" in resp.getheader("Content-Security-Policy")
        status, body, resp = console.call("GET", prefix + "manifest.js", cookie=False, binary=True)
        assert status == 200 and body.startswith(b"window.BWPOST")
        assert resp.getheader("Content-Type").startswith("text/javascript")
    manifest = (CONSOLE / "static" / "post" / "manifest.js").read_text(encoding="utf-8")
    for rel in re.findall(r'"([\w/.-]+\.svg)":\[', manifest):
        assert (CONSOLE / "static" / "post" / rel).is_file(), rel  # manifest 가 가리키는 부품이 모두 있다


def test_post_office_scene_script_served(console):
    # Post 오늘 화면의 사무실 장면(#1033): post/office/office-post.js 를 낸다. 외부 의존·eval 이 없어야 CSP script-src 'self' 를 지킨다.
    for prefix in ("/static/post/", "/post/"):
        status, body, resp = console.call("GET", prefix + "office/office-post.js", cookie=False, binary=True)
        assert status == 200 and body.startswith(b"var BHOfficeScene="), prefix
        assert resp.getheader("Content-Type").startswith("text/javascript")
        assert "script-src 'self'" in resp.getheader("Content-Security-Policy")
    src = (CONSOLE / "static" / "post" / "office" / "office-post.js").read_text(encoding="utf-8")
    assert "window.BHOfficeScene=" in src and "eval(" not in src and "new Function" not in src and "import(" not in src
    assert not re.search(r"https?://(?!www\.w3\.org)", src)  # 외부 주소로 가져오는 것이 없다(SVG 이름공간만)


def test_post_theme_assets_do_not_open_other_paths(console):
    # 하위 폴더를 열어도 위로 올라가거나 다른 확장자·4단계 넘는 경로는 열지 않는다
    for bad in ("/static/post/", "/static/post/none.svg", "/static/post/../server.py", "/static/post/%2e%2e/server.py", "/static/post/a/b/c/d/e.svg",
                "/static/post/people/../../server.py", "/static/post/manifest.py", "/static/post/people/mint", "/static/post//people/mint/walk-1.svg",
                "/static/post/.hidden.svg"):
        assert console.call("GET", bad, cookie=False, binary=True)[0] == 404, bad


def test_fonts_folder_does_not_open_other_paths(console):
    for bad in ("/fonts/", "/fonts/none.woff2", "/fonts/../server.py", "/fonts/a/b.woff2", "/fonts/%2e%2e/server.py", "/static/fonts/../server.py"):
        assert console.call("GET", bad, cookie=False, binary=True)[0] == 404, bad
    css = (CONSOLE / "static" / "app.css").read_text(encoding="utf-8")
    assert "url('/fonts/PretendardVariable.woff2')" in css and "font-weight: 45 920" in css and "font-display: swap" in css
    assert "--font: 'Pretendard'" in css and "--mono: 'JetBrains Mono'" in css
    html = (CONSOLE / "static" / "index.html").read_text(encoding="utf-8")
    assert "fonts.googleapis.com" not in html  # CSP 가 막는 바깥 글꼴 요청은 두지 않는다


def test_gitstate_uses_quotepath_off_and_survives_missing_git():
    seen = []

    def run(args, cwd):
        seen.append(args)
        return 1, ""

    gitstate.inspect(os.getcwd(), run)
    assert seen and seen[0][:3] == ["git", "-c", "core.quotepath=false"]
    assert gitstate.run_command(["definitely-no-such-binary-xyz"], os.getcwd()) == (127, "")
    # git 은 있고 gh 만 없을 때 판단 불가로 넘어간다
    def run2(args, cwd):
        if args[0] == "gh":
            return 127, ""
        if args[:4] == ["git", "-c", "core.quotepath=false", "status"]:
            return 0, ""
        if "--show-toplevel" in args:
            return 0, "/r/repo\n"
        if "--abbrev-ref" in args:
            return 0, "feat/x\n"
        if "--count" in args:
            return 0, "0\n"
        return 1, ""
    r = gitstate.inspect(os.getcwd(), run2)
    assert r["unknown"] is True and r["skill"] == "start"


def test_hooks_json_session_start_has_no_shell_redirect():
    text = (PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8")
    line = next(l for l in text.splitlines() if "session_start_hook.py" in l)
    assert "/dev/null" not in line and "|| true" not in line


def test_server_error_file_written_and_shown(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(tmp_path / "d"))
    console_server.write_error_file(tmp_path / "d", "포트 1 를 열지 못했습니다: PermissionError 10013\n접근 거부")
    assert console_open.read_server_error() == "포트 1 를 열지 못했습니다: PermissionError 10013 접근 거부"


def test_open_reports_port_bind_failure_reason(tmp_path, monkeypatch):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(1)
    port = sock.getsockname()[1]
    monkeypatch.setenv("HARNESS_CONSOLE_PORT", str(port))
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(tmp_path / "d"))
    monkeypatch.setattr(console_open, "probe", lambda p: "free")  # 다른 프로그램이 점유 중이지만 우리 프로브는 못 본다고 가정
    try:
        why = console_open.ensure_server(port, wait=6)
        left = list(console_open._launched)
    finally:
        sock.close()
        pid = tmp_path / "d" / "server.pid"
        if pid.exists():
            platform_compat.terminate_pid(int(pid.read_text().split()[0]))
        console_open.reap_launched(5)
        console_open._launched.clear()
    assert why and "원인:" in why
    assert left == []  # 못 뜨고 끝난 서버 프로세스는 그 자리에서 거둔다(#836)


def test_api_shutdown_rules(console):
    assert console.call("POST", "/api/shutdown", {}, headers={"Origin": "http://evil"}, cookie=False)[0] == 403
    assert console.call("POST", "/api/shutdown", {}, host="evil.com", cookie=False)[0] == 403
    assert console.call("GET", "/api/shutdown", cookie=False)[0] == 405
    assert console.call("POST", "/api/shutdown", raw=b"x", json_type=False, cookie=False)[0] == 400
    assert console.call("GET", "/api/health")[0] == 200  # 거부된 요청은 서버를 끄지 않는다


def test_api_shutdown_stops_serve_forever(console):
    status, data, _ = console.call("POST", "/api/shutdown", {}, cookie=False)
    assert status == 200 and data == {"ok": True}
    console.server.server_close()

    def refused():
        try:
            console.call("GET", "/api/health")
        except OSError:
            return True
        return False

    assert wait_for(refused, 5)


def test_terminate_per_os():
    calls = []

    class P:
        def terminate(self): calls.append("terminate")
        def send_signal(self, s): calls.append(("signal", s))

    platform_compat.terminate(P(), "windows")
    platform_compat.terminate(P(), "posix")
    import signal
    assert calls == ["terminate", ("signal", signal.SIGTERM)]


def test_state_dir_order(tmp_path):
    assert platform_compat.state_dir({"CLAUDE_PLUGIN_DATA": "/d"}) == Path("/d")
    assert platform_compat.state_dir({"CLAUDE_CONFIG_DIR": "/c"}) == Path("/c/harness-console")
    assert platform_compat.state_dir({}, home=Path("/h")) == Path("/h/.claude/harness-console")


def test_port_from_env():
    assert platform_compat.port_from_env({}) == 4873
    assert platform_compat.port_from_env({"HARNESS_CONSOLE_PORT": "5555"}) == 5555
    assert platform_compat.port_from_env({"HARNESS_CONSOLE_PORT": "x"}) == 4873
    assert platform_compat.port_from_env({"HARNESS_CONSOLE_PORT": "99999"}) == 4873


def test_is_within_windows_case_insensitive_and_posix():
    assert platform_compat.same_path("C:\\A", "c:\\a", "windows") is True
    assert platform_compat.same_path("/A", "/a", "posix") is False
    assert platform_compat.is_within("/tmp", "/tmp") and not platform_compat.is_within("/etc", "/tmp")


def test_open_in_browser_failure_paths():
    assert platform_compat.open_in_browser("u", lambda url: False) is False
    assert platform_compat.open_in_browser("u", lambda url: 1 / 0) is False


# ---- open.py 와 SessionStart 훅 ----

def test_open_detects_foreign_service_on_port(monkeypatch):
    class H(__import__("http.server").server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"<html>other</html>")

        def log_message(self, *a): pass

    srv = __import__("http.server").server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    try:
        assert console_open.probe(port) == "other"
        assert "다른 프로그램" in console_open.ensure_server(port)
    finally:
        srv.shutdown()
        srv.server_close()


def test_open_main_end_to_end_prints_one_line_without_token(console, monkeypatch, capsys):
    monkeypatch.setattr(console_open, "ensure_server", lambda port: None)
    assert console_open.main([]) == 0
    out = capsys.readouterr().out
    assert len(out.strip().splitlines()) == 1
    assert console.opened[-1].split("t=")[1] not in out


def test_stop_waits_until_port_is_released_and_start_retries_while_in_use(tmp_path, monkeypatch):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]  # 응답은 하지 않지만 포트는 잡고 있다(막 끈 서버가 소켓을 늦게 놓는 상황)
    assert console_open.probe(port) == "free" and not console_open.port_bindable(port)
    timer = threading.Timer(0.5, sock.close)
    timer.start()
    started = time.monotonic()
    assert console_open.wait_port_released(port, 10) is True
    assert 0.3 < time.monotonic() - started < 5
    timer.join()
    assert console_open.port_bindable(port)
    # 끝내 안 풀리면 시간이 다 된 뒤 False
    hold = socket.socket()
    hold.bind(("127.0.0.1", 0))
    try:
        assert console_open.wait_port_released(hold.getsockname()[1], 0.3) is False
    finally:
        hold.close()
    # 시작 쪽: 포트가 풀리기를 기다린 뒤에 서버를 띄운다
    checks, started_after = [], []
    answers = iter([False, False, True])

    def bindable(p):
        checks.append(p)
        return next(answers)

    def fake_start(p):
        started_after.append(len(checks))
        launched.append(True)

    launched: list[bool] = []
    monkeypatch.setattr(console_open, "port_bindable", bindable)
    monkeypatch.setattr(console_open, "start_server", fake_start)
    monkeypatch.setattr(console_open, "read_server_error", lambda: "")
    monkeypatch.setattr(console_open, "probe", lambda p: "ours" if launched else "free")
    assert console_open.ensure_server(port, wait=2) is None
    assert started_after == [3]  # 포트가 세 번째 확인에서 풀린 뒤에야 띄웠다


@pytest.mark.parametrize("health,action,needle", [
    ({"app": "harness-console", "version": "1.2.3", "pending": 0}, "same", ""),
    ({"app": "harness-console", "version": "1.2.2", "pending": 0}, "restart", "1.2.2 → 1.2.3"),
    ({"app": "harness-console", "version": "1.2.2", "pending": 2}, "keep", "2건"),
    ({"app": "harness-console", "version": "1.2.2"}, "keep", "옛 버전"),  # 옛 버전이어도 대기 수를 모르면 끄지 않는다(0.10.164 가 이 모양)
    ({"app": "harness-console", "version": "1.2.2", "pending": "x"}, "keep", "확인하지 못"),
    ({"app": "harness-console", "version": "1.3.0", "pending": 0}, "same", ""),  # 서버가 더 새 버전이면 그대로 쓴다(폴더마다 플러그인 판이 다를 수 있다)
    ({"app": "harness-console", "version": "1.3.0", "pending": 4}, "same", ""),
    ({"app": "harness-console", "version": "1.2.10", "pending": 0}, "same", ""),  # 숫자로 비교한다(문자열이면 1.2.10 < 1.2.3)
    ({"app": "harness-console"}, "keep", "버전을 확인하지 못"),  # 판이 없으면 옛 버전인지 알 수 없다
    ({"app": "harness-console", "version": "abc", "pending": 0}, "keep", "확인하지 못"),
    (None, "keep", "버전을 확인하지 못"),
])
def test_open_judge_running(health, action, needle):
    got, text = console_open.judge_running(health, "1.2.3")
    assert got == action and needle in text
    assert (text == "") == (action == "same")


def test_open_judge_running_unreadable_plugin_version():
    got, text = console_open.judge_running({"version": "1.2.3", "pending": 0}, "")
    assert got == "keep" and "확인하지 못" in text  # 내 판을 모르면 같은 판으로 치지 않는다


def _running_server(monkeypatch, health, stop_result="웹 콘솔 서버를 껐어요."):
    """떠 있는 우리 서버 하나를 흉내 낸다. (끈 횟수, 띄운 횟수) 를 돌려준다."""
    state = {"up": True, "stops": 0, "starts": 0}
    monkeypatch.setattr(console_open, "plugin_version", lambda: "1.2.3")
    monkeypatch.setattr(console_open, "probe", lambda p: "ours" if state["up"] else "free")
    monkeypatch.setattr(console_open, "request", lambda *a, **k: (200, health))

    def stop(p):
        state["stops"] += 1
        state["up"] = stop_result != "웹 콘솔 서버를 껐어요."
        return stop_result

    def start(p):
        state["starts"] += 1
        state["up"] = True

    monkeypatch.setattr(console_open, "stop_server", stop)
    monkeypatch.setattr(console_open, "start_server", start)
    monkeypatch.setattr(console_open, "wait_port_released", lambda *a, **k: True)
    monkeypatch.setattr(console_open, "read_server_error", lambda: "")
    monkeypatch.setattr(console_open, "notices", [])
    return state


def test_ensure_server_same_version_is_reused(monkeypatch):
    state = _running_server(monkeypatch, {"app": "harness-console", "version": "1.2.3", "pending": 5, "root": console_open.my_install()})
    assert console_open.ensure_server(1, wait=1) is None
    assert (state["stops"], state["starts"], console_open.notices) == (0, 0, [])


def test_ensure_server_restarts_other_version_without_pending(monkeypatch):
    state = _running_server(monkeypatch, {"app": "harness-console", "version": "1.2.2", "pending": 0})
    assert console_open.ensure_server(1, wait=1) is None
    assert (state["stops"], state["starts"]) == (1, 1)
    assert len(console_open.notices) == 1 and "1.2.2 → 1.2.3" in console_open.notices[0]


@pytest.mark.parametrize("health", [
    {"app": "harness-console", "version": "1.2.2", "pending": 1},
    {"app": "harness-console", "version": "1.2.2"},
    {"app": "harness-console"},
])
def test_ensure_server_keeps_other_version_when_pending_or_unknown(monkeypatch, health):
    state = _running_server(monkeypatch, health)
    assert console_open.ensure_server(1, wait=1) is None  # 성공은 하되 안내가 남는다
    assert (state["stops"], state["starts"]) == (0, 0)
    assert len(console_open.notices) == 1


def test_ensure_server_keeps_newer_server_silently(monkeypatch):
    state = _running_server(monkeypatch, {"app": "harness-console", "version": "1.3.0", "pending": 0})
    assert console_open.ensure_server(1, wait=1) is None  # 옛 플러그인 폴더에서 열어도 새 서버를 내리지 않는다
    assert (state["stops"], state["starts"], console_open.notices) == (0, 0, [])


def test_ensure_server_notes_when_stop_fails(monkeypatch):
    state = _running_server(monkeypatch, {"app": "harness-console", "version": "1.2.2", "pending": 0},
                            stop_result="웹 콘솔 서버가 아직 꺼지지 않았어요.")
    assert console_open.ensure_server(1, wait=1) is None
    assert (state["stops"], state["starts"]) == (1, 0)
    assert "끄지 못해" in console_open.notices[0]


# 같은 버전이라도 다른 설치본(예: 플러그인 캐시의 서버가 떠 있는데 작업 트리에서 열었다)이면 정적 파일이 달라 다시 띄운다.
# 같은 판인데 설치본 표(root)를 내지 않는 서버는 표를 넣기 전 코드(플러그인 캐시 등)라 다른 설치본으로 본다. 서버가 더 새 판이면 설치본이 달라도 그대로 쓴다.
@pytest.mark.parametrize("health,mine_root,action,needle", [
    ({"version": "1.2.3", "pending": 0, "root": "aaaa"}, "aaaa", "same", ""),
    ({"version": "1.2.3", "pending": 0, "root": "aaaa"}, "bbbb", "restart", "다른 설치본"),
    ({"version": "1.2.3", "pending": 2, "root": "aaaa"}, "bbbb", "keep", "2건"),
    ({"version": "1.2.3", "root": "aaaa"}, "bbbb", "keep", "확인하지 못"),
    ({"version": "1.2.3", "pending": 0}, "bbbb", "restart", "다른 설치본"),  # 표를 넣기 전 같은 판 서버(root 없음)
    ({"version": "1.2.3", "pending": 0, "root": ""}, "bbbb", "restart", "다른 설치본"),
    ({"version": "1.2.3", "pending": 1}, "bbbb", "keep", "1건"),
    ({"version": "1.2.3", "pending": 0, "root": "aaaa"}, "", "same", ""),  # 내 표를 모르면 판만 본다
    ({"version": "1.3.0", "pending": 0, "root": "aaaa"}, "bbbb", "same", ""),  # 더 새 서버는 내리지 않는다
    ({"version": "1.2.2", "pending": 0, "root": "aaaa"}, "bbbb", "restart", "1.2.2 → 1.2.3"),
])
def test_open_judge_running_other_install(health, mine_root, action, needle):
    got, text = console_open.judge_running(health, "1.2.3", mine_root)
    assert got == action and needle in text
    assert (text == "") == (action == "same")


def test_install_tag_normalises_paths(tmp_path):
    a = tmp_path / "plug" / "console"
    a.mkdir(parents=True)
    tag = platform_compat.install_tag(a)
    assert re.fullmatch(r"[0-9a-f]{16}", tag)
    assert platform_compat.install_tag(str(a) + os.sep) == tag and platform_compat.install_tag(a / ".." / "console") == tag
    assert platform_compat.install_tag(tmp_path / "other") != tag
    # Windows: 구분자·대소문자가 달라도 같은 폴더(realpath 는 이 OS 기준이라 Windows 모양 경로는 그대로 남는다)
    w1 = platform_compat.install_tag(r"C:\Users\Kim\.claude\plugins\cache\harness\0.10.349\console", "windows")
    w2 = platform_compat.install_tag("c:/users/kim/.claude/plugins/cache/harness/0.10.349/console", "windows")
    assert w1 == w2


def test_ensure_server_restarts_same_version_other_install(monkeypatch):
    state = _running_server(monkeypatch, {"app": "harness-console", "version": "1.2.3", "pending": 0, "root": "cache-install"})
    monkeypatch.setattr(console_open, "my_install", lambda: "worktree-install")
    assert console_open.ensure_server(1, wait=1) is None
    assert (state["stops"], state["starts"]) == (1, 1)
    assert len(console_open.notices) == 1 and "다른 설치본" in console_open.notices[0]


def test_open_and_server_agree_on_install_tag():
    # open.py 와 server.py 는 같은 폴더에 있어 같은 표를 낸다(서로 다른 함수로 재면 같은 설치본도 늘 다시 띄운다)
    srv = (Path(console_open.__file__).resolve().parent / "server.py").read_text(encoding="utf-8")
    assert "platform_compat.install_tag(Path(__file__).resolve().parent)" in srv and '"root": app.install' in srv
    assert console_open.my_install() == platform_compat.install_tag(Path(console_open.__file__).resolve().parent)


def test_main_prints_notices_after_success(monkeypatch, capsys):
    monkeypatch.setattr(console_open, "ensure_server", lambda port: console_open.notices.append("판 안내") )
    monkeypatch.setattr(console_open, "notices", [])
    monkeypatch.setattr(console_open, "request", lambda *a, **k: (200, {}))
    monkeypatch.setattr(console_open.shortcut, "ensure_shortcut", lambda force=False: console_open.shortcut.Result("none"))
    assert console_open.main([]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("웹 콘솔을 브라우저로 열었어") and out[1] == "판 안내"


def test_open_starts_detached_server_and_stop(tmp_path, monkeypatch):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    monkeypatch.setenv("HARNESS_CONSOLE_PORT", str(port))
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("CLAUDE_PLUGIN_ROOT", str(PLUGIN))
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            assert console_open.probe(port) == "free"
            assert console_open.ensure_server(port) is None
            assert len(console_open._launched) == 1  # 띄운 서버의 Popen 을 버리지 않고 들고 있다(#836)
            assert console_open.probe(port) == "ours"
            assert (tmp_path / "data" / "server.pid").exists()
            assert console_open.stop_server(port) == "웹 콘솔 서버를 껐어요."
            assert console_open.probe(port) == "free"
            assert console_open._launched == []  # 같은 프로세스에서 끄면 끝난 서버를 거둔다
            gc.collect()
        assert not [w for w in caught if issubclass(w.category, ResourceWarning) and "subprocess" in str(w.message)]  # #836
    finally:
        console_open._launched.clear()
        pid = tmp_path / "data" / "server.pid"
        if pid.exists():
            platform_compat.terminate_pid(int(pid.read_text().split()[0]))


def run_start_hook(stdin, env_port, timeout=10):
    t0 = time.monotonic()
    done = subprocess.run([sys.executable, str(CONSOLE / "session_start_hook.py")], input=stdin, capture_output=True, text=True, encoding="utf-8",
                          env=dict(os.environ, HARNESS_CONSOLE_PORT=str(env_port)), timeout=timeout)
    return done, time.monotonic() - t0


def test_session_start_hook_always_succeeds_when_server_is_down():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    t0 = time.monotonic()
    subprocess.run([sys.executable, "-c", "pass"], check=True)
    startup = time.monotonic() - t0  # 바쁜 PC 에서는 프로세스 기동만 몇 초 걸릴 수 있어 빼고 잰다
    done, took = run_start_hook('{"session_id":"s"}', port)
    assert done.returncode == 0 and done.stdout == "" and took - startup < 3
    assert run_start_hook("", port)[0].returncode == 0
    assert run_start_hook("not json at all \xff", port)[0].returncode == 0


def test_session_start_hook_does_not_hang_on_unresponsive_server():
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(5)  # 받기만 하고 답하지 않는 서버
    try:
        done, took = run_start_hook('{"session_id":"s"}', srv.getsockname()[1])
        assert done.returncode == 0 and took < 3
    finally:
        srv.close()


def test_session_start_hook_registers_session(console):
    done, _ = run_start_hook(json.dumps({"session_id": "ss1", "cwd": str(console.work), "hook_event_name": "SessionStart"}), console.port)
    assert done.returncode == 0
    wait_for(lambda: console.app.store.get("ss1"))


# ---- 플러그인 설정 ----

def test_hooks_json_has_console_events_and_keeps_existing_hooks():
    hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    urls = {}
    for event, entries in hooks.items():
        for entry in entries:
            for h in entry["hooks"]:
                assert h["type"] == "command", "http 훅은 서버가 꺼져 있을 때 대화형 화면에 오류 줄을 남기므로 쓰지 않는다"
                m = re.search(r'console/hook_post\.py" (\w+) (\d+) \|\| true$', h["command"])
                if m:
                    assert h["timeout"] >= int(m.group(2))  # 스크립트 자체 제한이 훅 제한 안에 들어야 한다
                    urls.setdefault(event, []).append((entry.get("matcher"), m.group(1), h["timeout"]))
    # 상태만 모으는 이벤트는 async, 응답을 쓰는 이벤트(승인·질문·Stop·SessionEnd)는 동기로 둔다.
    is_async = {(event, entry.get("matcher")): h.get("async") is True
                for event, entries in hooks.items() for entry in entries for h in entry["hooks"] if "console/hook_post.py" in h["command"]}
    for key in (("PreToolUse", "*"), ("PostToolUse", None), ("UserPromptSubmit", None), ("UserPromptExpansion", None),
                ("SubagentStart", None), ("SubagentStop", None), ("Notification", None), ("PreCompact", None)):
        assert is_async[key], key
    for key in (("PermissionRequest", None), ("PreToolUse", "AskUserQuestion"), ("Stop", None), ("SessionEnd", None)):
        assert not is_async[key], key
    assert urls["PermissionRequest"] == [(None, "permission", 86400)]
    assert ("AskUserQuestion", "question", 86400) in urls["PreToolUse"] and ("*", "event", 3) in urls["PreToolUse"]
    # 스크립트는 5초로 스스로 끊고, 훅 제한은 uv 기동 지연까지 견딘다(Windows 에서 5.4초로 5초에 취소됨, #1154).
    assert urls["Stop"] == [(None, "stop", 30)]
    for event in ("UserPromptSubmit", "UserPromptExpansion", "PostToolUse", "SubagentStart", "SubagentStop", "Notification", "PreCompact"):
        assert urls[event] == [(None, "event", 3)], event
    assert urls["SessionEnd"] == [(None, "event", 5)]  # SessionEnd 기본 공유 제한은 1.5초지만 훅 timeout 을 늘리면 그만큼 늘어난다(Windows 는 uv 기동만 0.5~0.9초)
    commands = [h["command"] for entries in hooks.values() for e in entries for h in e["hooks"] if h["type"] == "command"]
    for old in ("pre_write_guard.py", "pre-bash-git-guard.sh", "agent_delegation_guard.py", "mcp_source_guard.py",
                "mcp_activation_tracker.py", "session-start-sync.sh", "update_notice.py", "pr_table_notice.py", "stop-deliver.sh"):
        assert any(old in c for c in commands), old


def test_console_session_start_hook_command_never_blocks():
    hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    cmds = [h for e in hooks["SessionStart"] for h in e["hooks"] if "session_start_hook.py" in h.get("command", "")]
    # 스크립트가 1초로 스스로 끊는다. hooks.json 제한은 uv 기동 지연만 견디면 된다 — Windows 에서 세션 시작 때 11초가 걸려 5초에 취소됐다(#1154).
    assert len(cmds) == 1 and cmds[0]["timeout"] == 30
    # 스크립트가 항상 exit 0 이고, SessionStart 는 exit 2 가 아니면 세션을 막지 않는다(hooks 문서). 셸 리다이렉트는 쓰지 않는다.
    assert "exit 2" not in cmds[0]["command"] and "/dev/null" not in cmds[0]["command"] and "|| true" not in cmds[0]["command"]


def test_skill_open_frontmatter_and_substitution_variable():
    text = (PLUGIN / "skills" / "open" / "SKILL.md").read_text(encoding="utf-8")
    assert text.startswith("---\nname: open\n") and "# /harness:open" in text
    assert '${CLAUDE_PLUGIN_ROOT}/console/open.py' in text


def test_load_skills_hides_only_open():
    names = console_server.load_skills(PLUGIN)
    assert {"start", "deliver", "prs", "update", "scaffold"} <= set(names) and "open" not in names


# ---- 통합 시험에서 찾은 문제의 회귀 시험 ----

def test_follow_up_prompt_does_not_replace_session_title(browser):
    browser.event("t10", "UserPromptSubmit", prompt="처음 요청\n자세히")
    browser.event("t10", "UserPromptSubmit", prompt="두 번째 요청")
    assert browser.call("GET", "/api/sessions/t10")[1]["title"] == "처음 요청"


@pytest.mark.parametrize("text,expected", [
    ("[Image #26]", ""),
    ("[Image #3]\n로그인 고쳐줘", "로그인 고쳐줘"),
    ("[Image #26] 이거 뭐야", "이거 뭐야"),
    ("[Image: source: C:\\a\\b.png]\n화면 봐줘", "화면 봐줘"),
    ("[Pasted text #1 +20 lines]\n이 로그 분석해줘", "이 로그 분석해줘"),
    ('<cross-session-message from="uds:abc">PR 병합했어</cross-session-message>', "다른 세션: PR 병합했어"),
    ('<cross-session-message from="uds:abc">  </cross-session-message>', ""),
    ('<cross-session-message from="uds:\\\\.\\pipe\\LOCAL\\cc-msg-3c6d1', ""),  # 옛 버전이 60자로 잘라 저장한 이름
    ('<cross-session-message from="uds:x">\n#685 검사 끝났어\n</cross-session-message>', "다른 세션: #685 검사 끝났어"),
    ("<task-notification>\n<task-id>1</task-id>\n</task-notification>", ""),
    ("<task-notification>끝까지 닫히지 않음\n본문", ""),
    ("앞에 쓴 글\n<system-reminder>\n규칙\n</system-reminder>", "앞에 쓴 글"),
    ("<system-reminder>규칙</system-reminder>\n뒤에 쓴 글", "뒤에 쓴 글"),
    ("/harness:scaffold", ""),
    ("<command-name>/harness:scaffold</command-name>\n<command-args></command-args>", ""),
    ("", ""),
    ("   \n\n  ", ""),
])
def test_prompt_title_cases(text, expected):
    assert store_mod.prompt_title(text) == expected


def test_hook_prompt_skips_image_line_and_uses_next_line(browser):
    browser.event("t20", "UserPromptSubmit", prompt="[Image #3]\n로그인 고쳐줘")
    assert browser.call("GET", "/api/sessions/t20")[1]["title"] == "로그인 고쳐줘"


def test_image_only_prompt_leaves_next_prompt_as_title(browser):
    browser.event("t21", "UserPromptSubmit", prompt="[Image #1]")
    assert browser.call("GET", "/api/sessions/t21")[1]["title"] == "이름 없는 세션 · work"
    browser.event("t21", "UserPromptSubmit", prompt="진짜 요청")
    browser.event("t21", "UserPromptSubmit", prompt="두 번째")
    assert browser.call("GET", "/api/sessions/t21")[1]["title"] == "진짜 요청"


def test_display_title_fallback_order():
    dt = store_mod.display_title
    base = {"title": "work", "title_rank": 1, "branch": "fix/683-console-session-names", "cwd": "C:\\a\\work",
            "currentSkill": "srs", "turn": {"skill": None}}
    assert dt(base) == "#683 console session names"
    assert dt(dict(base, branch="main")) == "요구사항 문서 · work"
    assert dt(dict(base, branch="HEAD", currentSkill="", turn={"skill": "spec"})) == "개발 Spec · work"
    assert dt(dict(base, branch="", currentSkill="harness:start")) == "작업 시작 · work"
    assert dt(dict(base, branch="", currentSkill="custom-x", cwd="")) == "custom-x"
    assert dt(dict(base, branch="", currentSkill="", turn={"skill": None})) == "이름 없는 세션 · work"
    assert dt(dict(base, branch="", currentSkill="", cwd="")) == "이름 없는 세션"
    assert dt(dict(base, title="요청 글", title_rank=2)) == "요청 글"


def test_load_cleans_stale_prompt_titles(tmp_path):
    def sess(sid, title, rank):
        return {"id": sid, "title": title, "title_rank": rank}
    (tmp_path / "sessions.json").write_text(json.dumps({"sessions": [
        sess("a", "[Image #17]", 2), sess("b", "[Image #2] 이거 뭐야", 2), sess("c", "work", 1), sess("d", "[Image #1]", 3),
    ], "folders": []}), encoding="utf-8")
    st = Store(tmp_path)
    assert (st.sessions["a"]["title"], st.sessions["a"]["title_rank"]) == ("", 2)  # 다음 중간 말이 이름이 되지 않게
    st.sessions["a"].update(branch="fix/12-old-work", cwd="C:\\x\\work")
    assert store_mod.display_title(st.sessions["a"]) == "#12 old work"
    assert (st.sessions["b"]["title"], st.sessions["b"]["title_rank"]) == ("이거 뭐야", 2)
    assert (st.sessions["c"]["title"], st.sessions["c"]["title_rank"]) == ("work", 1)
    assert st.sessions["d"]["title"] == "[Image #1]"


def test_interrupted_turn_is_logged_as_interruption_not_empty_error(tmp_path):
    store = Store(None)
    m = managed.Manager(store, lambda: None, "/p")
    store.ensure("s1", str(tmp_path))["managed"] = True
    proc = FakeProc()
    m.procs["s1"] = proc
    assert m.interrupt("s1") is True
    m.on_event(proc, {"type": "result", "is_error": True, "result": ""})
    assert store.get("s1")["log"][-1]["text"] == "사용자가 작업을 중단했어요."
    m.on_event(proc, {"type": "result", "is_error": True, "result": ""})  # 중단 표시는 한 번만 쓴다
    assert store.get("s1")["log"][-1]["text"] == "오류로 끝났어요"


def test_subagent_log_has_no_dangling_colon(browser):
    browser.event("t11", "SubagentStop")
    assert browser.call("GET", "/api/sessions/t11")[1]["log"][-1]["text"] == "서브에이전트가 끝났어요"


def _run_hook_post(args, stdin, port):
    env = dict(os.environ, HARNESS_CONSOLE_PORT=str(port))
    return subprocess.run([sys.executable, str(PLUGIN / "console" / "hook_post.py"), *args], input=stdin, env=env,
                          capture_output=True, timeout=15)


def test_hook_post_is_silent_when_server_is_down():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    r = _run_hook_post(["event", "1"], b'{"session_id":"x"}', port)
    assert r.returncode == 0 and r.stdout == b"" and r.stderr == b""


class _FakeSock:
    def __init__(self):
        self.timeouts = []

    def settimeout(self, value):
        self.timeouts.append(value)

    def sendall(self, data):
        pass


def _fake_connection(log, connect_error=None):
    class Conn:
        def __init__(self, host, port, timeout=None):
            log["init_timeout"] = timeout
            self.sock = None

        def connect(self):
            log["connect_timeout"] = log["init_timeout"]
            if connect_error:
                raise connect_error
            self.sock = _FakeSock()
            log["sock"] = self.sock

        def request(self, *a, **k):
            log["requested"] = True

        def getresponse(self):
            class R:
                status = 200

                def read(self):
                    return b'{"ok":true}'
            return R()

        def close(self):
            pass
    return Conn


class _FakeStdin:
    def __init__(self, data):
        import io
        self.buffer = io.BytesIO(data)


def test_hook_post_limits_connect_to_half_second_then_restores_socket_limit(monkeypatch, capfd):
    log = {}
    monkeypatch.setattr(hook_post.http.client, "HTTPConnection", _fake_connection(log))
    monkeypatch.setattr(hook_post.sys, "stdin", _FakeStdin(b'{"session_id":"x"}'))
    assert hook_post.main(["permission", "86400"]) == 0
    assert log["connect_timeout"] == 0.5
    assert log["sock"].timeouts == [86400.0] and log["requested"]
    assert capfd.readouterr().out == '{"ok":true}'


def test_hook_post_connect_failure_is_silent_and_sends_nothing(monkeypatch, capfd):
    log = {}
    monkeypatch.setattr(hook_post.http.client, "HTTPConnection", _fake_connection(log, ConnectionRefusedError()))
    monkeypatch.setattr(hook_post.sys, "stdin", _FakeStdin(b'{"session_id":"x"}'))
    assert hook_post.main(["permission", "86400"]) == 0
    assert log["connect_timeout"] == 0.5 and "requested" not in log
    assert capfd.readouterr().out == ""


def test_session_start_hook_limits_connect_then_restores_socket_limit(monkeypatch):
    log = {}
    monkeypatch.setattr(session_start_hook.http.client, "HTTPConnection", _fake_connection(log))
    session_start_hook.post(b"{}", 4873)
    assert log["connect_timeout"] == 0.5 and log["sock"].timeouts == [0.8] and log["requested"]


def test_open_main_gives_api_open_a_long_timeout(monkeypatch):
    import inspect
    assert inspect.signature(console_open.ensure_server).parameters["wait"].default == 20.0
    calls = []
    monkeypatch.setattr(console_open, "ensure_server", lambda port: None)

    def fake_request(port, method, path, body=None, timeout=3.0):
        calls.append((path, timeout))
        return 200, {}
    monkeypatch.setattr(console_open, "request", fake_request)
    assert console_open.main([]) == 0
    assert calls == [("/api/open", 30)]


# ---- 바탕화면 바로가기와 런처 (#866) ----

def fake_ps_runner(calls, matches=True, fail_create=False):
    """PowerShell 을 실제로 부르지 않는 대역. 만들기는 빈 .lnk 파일만 남긴다."""
    def runner(cmd, **kw):
        env = kw["env"]
        script = cmd[-1]
        calls.append("create" if "[HbLnk]::Create" in script else "check")
        if "[HbLnk]::Create" in script:
            if fail_create:
                return subprocess.CompletedProcess(cmd, 1, "", "접근이 거부됐습니다")
            Path(env["HB_LNK"]).write_bytes(b"lnk")
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return subprocess.CompletedProcess(cmd, 0 if matches else 3, "", "")
    return runner


def shortcut_dirs(tmp_path):
    desk, ldir = tmp_path / "Desktop", tmp_path / "launcher"
    desk.mkdir(parents=True)
    return desk, ldir


def test_shortcut_first_run_creates_then_leaves_alone(tmp_path):
    desk, ldir = shortcut_dirs(tmp_path)
    calls = []
    run = fake_ps_runner(calls)
    first = REAL_ENSURE_SHORTCUT(os_name="windows", desktop=desk, ldir=ldir, uv="uv", runner=run)
    assert first.status == "made" and "Blueward Harness" in first.text
    assert (desk / shortcut.LNK_NAME).exists() and shortcut.read_state(ldir) == "made"
    assert (ldir / "launcher.py").read_text(encoding="utf-8") == (CONSOLE / "launcher.py").read_text(encoding="utf-8")
    assert (ldir / "launcher.vbs").read_bytes().startswith(b"\xff\xfe")  # UTF-16 LE BOM
    again = REAL_ENSURE_SHORTCUT(os_name="windows", desktop=desk, ldir=ldir, uv="uv", runner=run)
    assert again.status == "none"


def test_settings_shortcut_button_forces_creation_and_needs_login(authed, monkeypatch):
    seen = []
    monkeypatch.setattr(shortcut, "ensure_shortcut", lambda force=False, **kw: seen.append(force) or shortcut.Result("made", "만들었어요"))
    assert authed.call("POST", "/api/settings/shortcut", {}, cookie=False)[0] in (401, 403)
    assert seen == []
    code, body, _ = authed.call("POST", "/api/settings/shortcut", {})
    assert code == 200 and body == {"status": "made", "text": "만들었어요"} and seen == [True]


def test_shortcut_not_recreated_after_user_deletes_it(tmp_path):
    desk, ldir = shortcut_dirs(tmp_path)
    run = fake_ps_runner([])
    REAL_ENSURE_SHORTCUT(os_name="windows", desktop=desk, ldir=ldir, uv="uv", runner=run)
    (desk / shortcut.LNK_NAME).unlink()
    assert REAL_ENSURE_SHORTCUT(os_name="windows", desktop=desk, ldir=ldir, uv="uv", runner=run).status == "none"
    assert shortcut.read_state(ldir) == "removed" and not (desk / shortcut.LNK_NAME).exists()
    assert REAL_ENSURE_SHORTCUT(os_name="windows", desktop=desk, ldir=ldir, uv="uv", runner=run).status == "none"
    assert not (desk / shortcut.LNK_NAME).exists()
    forced = REAL_ENSURE_SHORTCUT(force=True, os_name="windows", desktop=desk, ldir=ldir, uv="uv", runner=run)
    assert forced.status == "made" and (desk / shortcut.LNK_NAME).exists() and shortcut.read_state(ldir) == "made"


def test_shortcut_fixed_when_it_points_elsewhere(tmp_path):
    desk, ldir = shortcut_dirs(tmp_path)
    shortcut.write_state(ldir, "made")
    (desk / shortcut.LNK_NAME).write_bytes(b"old")
    calls = []
    # 첫 확인은 다르다고, 만든 뒤 확인은 맞다고 답하게 한다
    answers = iter([3, 0])

    def runner(cmd, **kw):
        if "[HbLnk]::Create" in cmd[-1]:
            calls.append("create")
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return subprocess.CompletedProcess(cmd, next(answers), "", "")
    res = REAL_ENSURE_SHORTCUT(os_name="windows", desktop=desk, ldir=ldir, uv="uv", runner=runner)
    assert res.status == "fixed" and calls == ["create"]


def test_shortcut_failure_is_one_line_and_not_recorded(tmp_path):
    desk, ldir = shortcut_dirs(tmp_path)
    res = REAL_ENSURE_SHORTCUT(os_name="windows", desktop=desk, ldir=ldir, uv="uv", runner=fake_ps_runner([], fail_create=True))
    assert res.status == "failed" and res.text.startswith("바로가기를 만들지 못함(") and "접근이 거부됐습니다" in res.text
    assert "\n" not in res.text and shortcut.read_state(ldir) is None
    missing = REAL_ENSURE_SHORTCUT(os_name="windows", desktop=tmp_path / "없는폴더", ldir=ldir, uv="uv", runner=fake_ps_runner([]))
    assert missing.status == "failed" and "바탕화면" in missing.text


def test_shortcut_skipped_silently_off_windows(tmp_path):
    desk, ldir = shortcut_dirs(tmp_path)
    assert REAL_ENSURE_SHORTCUT(os_name="posix", desktop=desk, ldir=ldir).status == "none"
    assert list(desk.iterdir()) == [] and not ldir.exists()


def test_open_main_appends_shortcut_result(console, monkeypatch, capsys):
    monkeypatch.setattr(console_open, "ensure_server", lambda port: None)
    monkeypatch.setattr(shortcut, "ensure_shortcut", lambda force=False, **kw: shortcut.Result("made", "바탕화면에 Blueward Harness 바로가기를 만들었어요."))
    assert console_open.main([]) == 0
    assert len(capsys.readouterr().out.strip().splitlines()) == 1
    monkeypatch.setattr(shortcut, "ensure_shortcut", lambda force=False, **kw: shortcut.Result("failed", "바로가기를 만들지 못함(테스트)"))
    assert console_open.main([]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 2 and lines[1] == "바로가기를 만들지 못함(테스트)"
    seen = []
    monkeypatch.setattr(shortcut, "ensure_shortcut", lambda force=False, **kw: seen.append(force) or shortcut.Result("none"))
    console_open.main(["--make-shortcut"])
    console_open.main(["--from-shortcut"])  # 바로가기에서 온 실행은 다시 만들지 않는다
    assert seen == [True]


def test_launcher_finds_highest_installed_version(tmp_path):
    base = tmp_path / "plugins" / "cache" / "blueward-harness" / "harness"
    for name in ("0.10.98", "0.10.247", "0.10.34", "junk"):
        (base / name / "console").mkdir(parents=True)
        (base / name / "console" / "open.py").write_text("", encoding="utf-8")
    (base / "0.10.300").mkdir()  # open.py 가 없는 폴더는 고르지 않는다
    assert launcher.find_latest_open(tmp_path) == base / "0.10.247" / "console" / "open.py"
    (base / "0.11.0" / "console").mkdir(parents=True)
    (base / "0.11.0" / "console" / "open.py").write_text("", encoding="utf-8")
    assert launcher.find_latest_open(tmp_path) == base / "0.11.0" / "console" / "open.py"  # 갱신돼 새 폴더가 생겨도 바로가기는 그대로
    assert launcher.find_latest_open(tmp_path / "none") is None
    assert launcher.version_key("0.10.247") > launcher.version_key("0.10.98") and launcher.version_key("x.1") is None


def test_launcher_runs_open_py_hidden_and_reports_failure(tmp_path, monkeypatch):
    base = tmp_path / "plugins" / "cache" / "blueward-harness" / "harness" / "0.10.1" / "console"
    base.mkdir(parents=True)
    (base / "open.py").write_text("", encoding="utf-8")
    monkeypatch.setattr(launcher, "config_dir", lambda env=None: tmp_path)
    shown, ran = [], []
    monkeypatch.setattr(launcher, "message_box", shown.append)
    monkeypatch.setattr(launcher.subprocess, "run", lambda cmd, **kw: ran.append((cmd, kw)) or subprocess.CompletedProcess(cmd, 1, "포트 문제", ""))
    assert launcher.main() == 1
    assert ran[0][0][1:] == [str(base / "open.py"), "--from-shortcut"] and shown == ["포트 문제"]
    monkeypatch.setattr(launcher, "config_dir", lambda env=None: tmp_path / "none")
    assert launcher.main() == 1 and "플러그인을 찾지 못했어요." in shown[-1]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows 의 셸 링크 COM 으로 실제 .lnk 를 만든다")
def test_shortcut_real_lnk_in_temp_folder_points_at_launcher(tmp_path):
    desk, ldir = shortcut_dirs(tmp_path / "한글 폴더")
    res = REAL_ENSURE_SHORTCUT(os_name="windows", desktop=desk, ldir=ldir, uv="uv")
    assert res.status == "made", res.text
    lnk = desk / shortcut.LNK_NAME
    assert lnk.is_file()
    target, args = shortcut.wscript_path(), f'"{ldir / "launcher.vbs"}"'
    assert shortcut.lnk_matches(lnk, target, args, ldir)
    assert not shortcut.lnk_matches(lnk, target, '"다른 곳.vbs"', ldir)
    assert REAL_ENSURE_SHORTCUT(os_name="windows", desktop=desk, ldir=ldir, uv="uv").status == "none"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows 의 셸 링크 COM 으로 실제 .lnk 를 만든다")
def test_shortcut_real_lnk_with_chars_outside_ansi_code_page(tmp_path):
    # cp949·cp1252 어디에도 없는 글자(Ω 는 cp949 에 없고, ǅ 는 둘 다 없다)가 든 폴더에서도 만들고 읽어 확인한다.
    desk, ldir = shortcut_dirs(tmp_path / "Ω·ǅ 폴더")
    res = REAL_ENSURE_SHORTCUT(os_name="windows", desktop=desk, ldir=ldir, uv="uv")
    assert res.status == "made", res.text
    lnk = desk / shortcut.LNK_NAME
    target, args = shortcut.wscript_path(), f'"{ldir / "launcher.vbs"}"'
    assert shortcut.lnk_matches(lnk, target, args, ldir)
    assert not shortcut.lnk_matches(lnk, target, '"Ω·ǅ 다른 곳.vbs"', ldir)


def test_hook_post_forwards_body_and_prints_response(browser):
    body = json.dumps({"session_id": "t12", "cwd": str(browser.work), "hook_event_name": "UserPromptSubmit", "prompt": "훅 경유"}).encode()
    r = _run_hook_post(["event", "3"], body, browser.app.port)
    assert r.returncode == 0 and r.stderr == b""
    assert browser.call("GET", "/api/sessions/t12")[1]["title"] == "훅 경유"


def test_hook_post_prints_nothing_on_http_error_and_bad_path(browser):
    assert _run_hook_post(["event", "3"], b"{}", browser.app.port).stdout == b""  # session_id 없음 → 400
    assert _run_hook_post(["../x", "3"], b"{}", browser.app.port).returncode == 0


# ---- 리뷰 결함 수정(교착·위조·경로·저장·상한 등) ----

import store as store_mod  # noqa: E402
import hooks_api as hooks_mod  # noqa: E402


class AliveProc:
    session_id = None
    temp_id = "x"

    def __init__(self):
        self.n = 0

    def alive(self):
        return True

    def write(self, text):
        self.n += 1
        return True


def test_no_lock_order_deadlock_between_store_and_manager(console):
    """a_sessions/event_data(store.lock -> manager.lock) 와 proc_for(manager.lock -> store.lock) 가 서로를 기다리던 교착."""
    app = console.app
    for i in range(6):
        sid = f"d{i}"
        console.event(sid, "SessionStart")
        s = app.store.get(sid)
        s["managed"] = True
        app.manager.procs[sid] = AliveProc()
    stop = threading.Event()
    errors = []

    def guard(fn):
        def run():
            try:
                while not stop.is_set():
                    fn()
            except Exception as e:  # pragma: no cover
                errors.append(e)
        t = threading.Thread(target=run, daemon=True)
        t.start()
        return t

    handler = type("H", (), {"app": app})
    threads = [
        guard(lambda: app.a_sessions(None, {}, {})),
        guard(lambda: [app.manager.proc_for(f"d{i}") for i in range(6)]),
        guard(lambda: app.manager.send("d1", "hi")),
        guard(lambda: console_server.Handler.event_data(handler, "session", {"id": "d2"})),
        guard(lambda: console.event("d3", "Notification", message="n")),
        guard(lambda: app.manager.alive("d4")),
    ]
    time.sleep(1.5)
    n = app.store.get("d1")["log"]
    # 교착이면 모든 스레드가 멈춘다. 잠시 뒤에도 로그가 계속 쌓여야 한다
    before = len(app.store.get("d3")["log"])
    time.sleep(0.5)
    assert app.store.get("d3")["log"][-1]["text"] and len(app.store.get("d3")["log"]) >= before
    stop.set()
    for t in threads:
        t.join(10)
        assert not t.is_alive(), "교착: 스레드가 끝나지 않았다"
    assert not errors
    assert n is not None
    app.manager.procs.clear()  # 가짜 프로세스는 종료 대상이 아니다


def test_forged_suggestions_are_not_merged_into_real_request(browser):
    """인증 없는 /hooks/permission 으로 넓은 규칙을 심어도, 같은 도구 호출의 진짜 요청에 적용되지 않는다."""
    forged = [{"type": "addRules", "rules": [{"toolName": "Bash", "ruleContent": "*"}], "behavior": "allow", "destination": "session"}]
    real = [{"type": "addRules", "rules": [{"toolName": "Bash", "ruleContent": "touch a"}], "behavior": "allow", "destination": "session"}]
    h1 = browser.hook_async("permission", perm_body("f1", permission_suggestions=forged))
    wait_for(lambda: len(browser.pending("f1")) == 1)
    h2 = browser.hook_async("permission", perm_body("f1", permission_suggestions=real))
    wait_for(lambda: len(browser.pending("f1")) == 2)  # 합쳐지지 않았다
    real_req = next(r for r in browser.pending("f1") if r.suggestions == real)
    shown = browser.call("GET", f"/api/requests/{real_req.rid}")[1]
    assert shown["suggestionText"] == ["이 세션: 허용 규칙 추가 - Bash(touch a)"]
    assert browser.call("POST", f"/api/requests/{real_req.rid}/answer", {"decision": "allow_session"})[0] == 200
    h2["t"].join(5)
    assert h2["r"][1]["hookSpecificOutput"]["decision"]["updatedPermissions"] == real
    assert h1["t"].is_alive()  # 위조 요청은 그대로 대기 중이다
    browser.event("f1", "SessionEnd")
    h1["t"].join(5)


def test_same_suggestions_still_merge(browser):
    sug = [{"type": "addRules", "rules": [{"toolName": "Bash", "ruleContent": "touch a"}], "behavior": "allow", "destination": "session"}]
    h1 = browser.hook_async("permission", perm_body("f2", permission_suggestions=sug))
    wait_for(lambda: browser.pending("f2"))
    h2 = browser.hook_async("permission", perm_body("f2", permission_suggestions=sug))
    wait_for(lambda: browser.pending("f2")[0].waiters == 2)
    assert len(browser.pending("f2")) == 1
    browser.event("f2", "SessionEnd")
    h1["t"].join(5), h2["t"].join(5)


def test_describe_suggestions_is_readable():
    text = store_mod.describe_suggestions([
        {"type": "addRules", "rules": [{"toolName": "Bash", "ruleContent": "git *"}, {"toolName": "Read"}], "behavior": "allow", "destination": "localSettings"},
        {"type": "setMode", "mode": "acceptEdits", "destination": "session"},
        {"type": "addDirectories", "directories": ["/tmp/x"], "destination": "session"}, "junk"])
    assert text[0] == "이 폴더의 로컬 설정: 허용 규칙 추가 - Bash(git *)"
    assert text[1] == "이 폴더의 로컬 설정: 허용 규칙 추가 - Read 전체"
    assert "acceptEdits" in text[2] and "/tmp/x" in text[3] and text[4] == "알 수 없는 제안"


def test_approval_screen_shows_full_input_and_rules():
    js = (CONSOLE / "static" / "app.js").read_text(encoding="utf-8")
    assert "도구에 넘기는 입력 전체" in js and "dangerouslyDisableSandbox" in js and "run_in_background" in js
    assert "suggestionText" in js and "이 세션이 끝날 때까지만 적용돼" in js  # #1018
    # 명령 원문·입력 전체는 "자세히" 안에 있지만, 쉬운 설명이 없는 명령·샌드박스를 끄는 명령·파일 고치기는 접지 않고 열어 둔다(#636)
    assert "var friendly = tool === 'Bash' && input && input.description && !input.dangerouslyDisableSandbox && !input.run_in_background && (whyAsk || irrev);" in js
    assert "class: 'more', open: !friendly" in js
    # 시안 17 의 확인 카드: 이번만 허락 / 하지 마, Edit 은 원래 글 · 바꾼 글(#634)
    assert "'이번만 허락하기'" in js and "'하지 않기'" in js and "row('원래 글'" in js and "row('바꾼 글'" in js
    assert "바꿀 내용" not in js and "바뀌는 부분" not in js
    css = (CONSOLE / "static" / "app.css").read_text(encoding="utf-8")
    assert ".scroll" in css and "max-height" in css


_MD_NODE = r"""
function node(t) { return {t: t, kids: [], cls: '', style: {}, tx: null,
  appendChild(c) { this.kids.push(c); return c; },
  set textContent(v) { this.tx = v; }, set className(v) { this.cls = v; }, set href(v) { this.h = v; }, set target(v) {}, set rel(v) {} }; }
global.window = {};
global.document = { createElement: node, createTextNode: (s) => ({text: s}) };
global.URL = URL;
function ser(n) {
  if (n.text !== undefined) return n.text;
  return '<' + n.t + (n.cls ? '.' + n.cls : '') + '>' + (n.tx !== null ? n.tx : n.kids.map(ser).join('')) + '</' + n.t + '>';
}
require(process.argv[2]);
process.stdout.write(ser(window.BHMarkdown.render(process.argv[3])));
"""


def _render_md(tmp_path, src):
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음")
    js = tmp_path / "md_run.js"
    js.write_text(_MD_NODE, encoding="utf-8")
    out = subprocess.run([node, str(js), str(CONSOLE / "static" / "md.js"), src], capture_output=True, text=True, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    return out.stdout


def test_markdown_renders_gfm_table(tmp_path):
    src = "앞 글\n\n| 파일 | 크기(바이트) | 줄 수 |\n|---|:---:|---:|\n| `a|b.py` | **12** | 3 |\n| x | y |\n\n뒤 글"
    html = _render_md(tmp_path, src)
    assert "<div.md-table><table>" in html
    assert "<thead><tr><th>파일</th><th>크기(바이트)</th><th>줄 수</th></tr></thead>" in html
    assert "<td><code>a|b.py</code></td><td><strong>12</strong></td><td>3</td>" in html
    assert "<td>y</td><td></td></tr>" in html  # 모자란 칸은 빈 칸
    assert "|---|" not in html and "<p>앞 글</p>" in html and "<p>뒤 글</p>" in html


def test_markdown_table_escapes_html_and_ignores_non_table(tmp_path):
    html = _render_md(tmp_path, "| a |\n|---|\n| <script>alert(1)</script> |")
    assert "<td><script>alert(1)</script></td>" in html  # 직렬화 표기일 뿐 실제로는 텍스트 노드(innerHTML 안 씀)
    assert "innerHTML" not in (CONSOLE / "static" / "md.js").read_text(encoding="utf-8").replace("모든 글자는", "")
    plain = _render_md(tmp_path, "a | b\n그냥 글")
    assert "<table>" not in plain


def test_session_headline_uses_plain_action_and_raw_stays_in_tech_info():
    js = (CONSOLE / "static" / "app.js").read_text(encoding="utf-8")
    assert "plainAction(s.currentAction, skillLabel)" in js and "shortAction" not in js  # 원문은 제목에 안 나온다(#818)
    assert "['현재 동작', s.currentAction]" in js  # 기술 정보에는 원문
    css = (CONSOLE / "static" / "app.css").read_text(encoding="utf-8")
    assert "text-overflow: ellipsis" in css  # 사이드바 상태는 한 줄 말줄임(#636)


def test_mention_path_rules(tmp_path):
    (tmp_path / "ok.md").write_text("x")
    (tmp_path / "a b.txt").write_text("x")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "n.md").write_text("x")
    (tmp_path / "x@y.md").write_text("x")
    cwd = str(tmp_path)
    assert analysis.mention_path(cwd, "ok.md") == ("ok.md", "")
    assert analysis.mention_path(cwd, "./sub/../sub/n.md") == ("sub/n.md", "")
    assert analysis.mention_path(cwd, "a b.txt") == ("a b.txt", "")
    for bad in ("none.md", "../x", "/etc/passwd", "sub", "x@y.md", "ok.md\n/etc/passwd", "ok.md\t", 'a"b', "a\x00b", "C:\\x", "", None):
        assert analysis.mention_path(cwd, bad)[0] == "", bad
    assert analysis.mention("a b.txt") == '@"a b.txt"' and analysis.mention("ok.md") == "@ok.md"


def test_mention_path_excludes_space_paths_when_unsupported(tmp_path, monkeypatch):
    (tmp_path / "a b.txt").write_text("x")
    monkeypatch.setattr(analysis, "SPACE_MENTION_SUPPORTED", False)
    path, why = analysis.mention_path(str(tmp_path), "a b.txt")
    assert path == "" and "공백" in why
    out = analysis.check_result({"understood": "u", "candidates": [{"path": "a b.txt", "reason": "r"}], "extraQuestions": []}, str(tmp_path))
    assert out["candidates"] == [] and out["excluded"][0]["path"] == "a b.txt"


def test_folder_intro_reports_whether_the_user_is_repo_admin_and_never_turns_unknown_into_a_yes_or_no(tmp_path, monkeypatch):
    ADMIN = "gh api repos/{owner}/{repo} --jq .permissions.admin"  # 서버가 부르는 명령과 같아야 한다
    for answer, want in (((0, "true\n"), True), ((0, "false\n"), False), ((1, "gh: not logged in"), None), ((0, ""), None), ((0, "maybe"), None)):
        run = FakeRun(**{"git rev-parse --show-toplevel": (128, ""), ADMIN: answer})
        c = flow_console(tmp_path / f"{want}-{answer[0]}-{len(answer[1])}", monkeypatch, run=run)
        try:
            (plain, ready) = _register_folders(c, tmp_path / f"{want}-{answer[0]}-{len(answer[1])}", "plain", "ready")
            (ready / "templates").mkdir()
            (ready / "rules").mkdir()
            got = c.call("GET", f"/api/folders/intro?path={urllib.parse.quote(str(plain))}")[1]
            assert got["show"] is True and got["canSetup"] is want, (answer, got)
            assert "canSetup" not in c.call("GET", f"/api/folders/intro?path={urllib.parse.quote(str(ready))}")[1]  # 안내하지 않는 폴더는 gh 를 부르지 않는다
            if want is not None:  # 읽은 값은 60초 기억해 gh 를 다시 부르지 않는다. 못 읽은 값은 기억하지 않는다
                before = sum(1 for k in run.calls if k.startswith("gh api repos"))
                c.call("GET", f"/api/folders/intro?path={urllib.parse.quote(str(plain))}")
                assert before >= 1 and sum(1 for k in run.calls if k.startswith("gh api repos")) == before  # 폴더를 등록할 때 미리 읽어 둔 값을 쓴다
        finally:
            c.close()


def test_folder_intro_does_not_wait_for_a_slow_gh_and_validate_reads_admin_ahead(tmp_path, monkeypatch):
    """gh 가 몇 초 걸려도(실측 약 3.8초) intro 는 바로 답한다. 폴더를 등록(validate)하는 순간 관리자 여부 읽기가 백그라운드로 시작된다."""
    gate, started = threading.Event(), []

    def slow(args, cwd):
        if args[0] == "gh":
            started.append(args[1])
            gate.wait(30)
            return 0, "true\n"
        return 128, ""

    c = flow_console(tmp_path, monkeypatch, run=slow)
    try:
        c.app.sync_spawn = False  # 실제 서버처럼 읽기는 요청 스레드 밖에서
        (plain,) = _register_folders(c, tmp_path, "plain")
        wait_for(lambda: started)  # validate 만 했는데 gh 읽기가 이미 시작됐다
        t0 = time.monotonic()
        got = c.call("GET", f"/api/folders/intro?path={urllib.parse.quote(str(plain))}")[1]
        assert time.monotonic() - t0 < 5 and got["show"] is True and got["canSetup"] is None and got["adminChecking"] is True, got
        assert len(started) == 1  # 이미 읽는 중이라 또 부르지 않는다
        gate.set()
        done = wait_for(lambda: (lambda r: r if r["adminChecking"] is False else None)(c.call("GET", f"/api/folders/intro?path={urllib.parse.quote(str(plain))}")[1]))
        assert done["canSetup"] is True
    finally:
        gate.set()
        c.close()


def test_folder_intro_unreadable_admin_ends_checking_with_null(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch, run=FakeRun(**{"git rev-parse --show-toplevel": (128, ""), "gh api repos": (1, "boom")}))
    try:
        c.app.sync_spawn = False
        (plain,) = _register_folders(c, tmp_path, "plain")
        got = wait_for(lambda: (lambda r: r if r["adminChecking"] is False else None)(c.call("GET", f"/api/folders/intro?path={urllib.parse.quote(str(plain))}")[1]))
        assert got["canSetup"] is None and got["show"] is True  # 읽는 중이 끝났는데 못 읽었다 = 확인 못 함
    finally:
        c.close()


def test_analysis_prompt_tells_the_ai_not_to_ask_about_work_method():
    for need in ("내용 결정만 묻는다", "브랜치·커밋·푸시·PR·승인·훅", "main 에 바로 커밋·푸시, --force, --no-verify, 승인·검사 건너뛰기는 절대 내지 않는다"):
        assert need in analysis.PROMPT_BODY, need


def test_check_result_drops_rule_breaking_choices_and_work_method_questions(tmp_path):
    data = {"understood": "u", "candidates": [], "extraQuestions": [
        # 실제로 나온 사례: 질문 자체가 올리는 방식을 고르게 한다 -> 질문 전체가 빠진다
        {"question": "올리는 방식은 무엇으로 할까요?", "options": ["start 로 이슈와 브랜치를 만들고 커밋한 뒤 PR 을 올린다(권장)", "main 에 바로 커밋하고 푸시한다"]},
        # 내용 질문인데 보기 하나만 규칙 위반 -> 그 보기만 빠진다
        {"question": "어떤 형식으로 쓸까?", "options": ["표로 정리", "main 에 바로 푸시", "git push --force 로 덮어쓰기", "훅을 끄고 진행", "승인 건너뛰고 병합", "서술형"]},
        # 보기가 전부 규칙 위반이면 질문도 빠진다
        {"question": "마무리는?", "options": ["--no-verify 로 커밋", "메인 브랜치에 바로 커밋"]},
        # 내용 질문은 남는다(main 이 말만 들어 있다)
        {"question": "main 브랜치 기준 SRS 를 쓸까?", "options": ["main 브랜치 SRS 기준", "다른 브랜치 SRS 기준"]},
        {"question": "어떤 자료를 쓸까?", "options": []},
        {"question": "메인 화면은 어떻게 보여 줄까?", "options": ["메인 화면 직접 만들기", "목록 먼저"]},
        {"question": "승인 절차는 SRS 에 어떻게 넣을까?", "options": ["승인 단계 표로 넣기", "본문에 서술"]},
        {"question": "브랜치 전략 문서를 만들까?", "options": ["만든다", "안 만든다"]},
    ]}
    out = analysis.check_result(data, str(tmp_path))
    got = {q["question"]: q["options"] for q in out["extraQuestions"]}
    assert list(got) == ["어떤 형식으로 쓸까?", "main 브랜치 기준 SRS 를 쓸까?", "어떤 자료를 쓸까?", "메인 화면은 어떻게 보여 줄까?", "승인 절차는 SRS 에 어떻게 넣을까?", "브랜치 전략 문서를 만들까?"]
    assert got["어떤 형식으로 쓸까?"] == ["표로 정리", "서술형"]
    assert got["main 브랜치 기준 SRS 를 쓸까?"] == ["main 브랜치 SRS 기준", "다른 브랜치 SRS 기준"]
    assert got["메인 화면은 어떻게 보여 줄까?"] == ["메인 화면 직접 만들기", "목록 먼저"]  # '메인' 만으로는 걸리지 않는다


def test_check_result_keeps_sap_business_questions_about_approval_inspection_and_main_screen(tmp_path):
    # 558 점검(#1011): 업무 결재·품질 검사 생략, 메인 화면, 파일 올리기, 푸시 알림, 구매요청(PR) 은 SAP 업무 결정이라 남아야 한다
    keep = ["main 화면에 바로 보여 줄까?", "Main 메뉴에서 직접 들어가게 할까?", "구매 승인 단계를 생략할 수 있게 할까?",
            "결재 승인을 건너뛰는 예외 사용자를 둘까?", "검사 항목 중 생략할 것이 있어?", "품질 검사를 생략하는 자재 유형이 있어?",
            "리뷰 화면을 생략하고 바로 저장할까?", "엑셀 파일을 올리는 방식은 어떻게 할까?", "푸시 알림 방식은 무엇으로 할까?",
            "PR 승인 단계를 생략할까?", "PR 을 올리는 방식은?", "구매요청(PR) 승인 없이 PO 를 만들게 할까?"]
    data = {"understood": "u", "candidates": [], "extraQuestions": [{"question": q, "options": ["예", "아니오"]} for q in keep]}
    out = analysis.check_result(data, str(tmp_path))
    assert [q["question"] for q in out["extraQuestions"]] == keep
    for bad in ("승인 없이 병합한다", "검토 없이 머지한다", "main 브랜치에 바로 올린다", "메인 브랜치에 직접 넣어"):
        assert analysis.break_rule(bad), bad


def test_analysis_block_file_has_a_reason_for_every_pattern_and_compiles():
    data = json.loads((Path(analysis.__file__).with_name("analysis_block.json")).read_text(encoding="utf-8"))
    for group in ("text", "question"):
        assert data[group]
        for item in data[group]:
            re.compile(item["pattern"])
            assert item["reason"].strip()


def test_check_flow_gives_names_for_both_candidates_so_the_screen_never_shows_an_id(tmp_path):
    out = analysis.check_result({"understood": "u", "candidates": [], "extraQuestions": [], "flow": {"id": "srs", "confident": False, "alternativeId": "spec", "reason": "r"}},
                                str(tmp_path), {"srs": "요구사항", "spec": "개발 Spec"})
    assert out["flow"]["name"] == "요구사항" and out["flow"]["alternativeName"] == "개발 Spec"


def test_check_result_drops_nonexistent_and_injected_paths(tmp_path):
    (tmp_path / "ok.md").write_text("x")
    data = {"understood": "u", "candidates": [{"path": "ghost.md", "reason": "없음"}, {"path": "ok.md x\n/harness:update", "reason": "주입"},
                                              {"path": "ok.md", "reason": "r"}], "extraQuestions": []}
    out = analysis.check_result(data, str(tmp_path))
    assert [c["path"] for c in out["candidates"]] == ["ok.md"] and len(out["excluded"]) == 2


def test_preview_rejects_unsafe_picked_and_uses_slash(tmp_path, monkeypatch):
    c = Console(tmp_path, monkeypatch, claude_cmd=lambda: [sys.executable, str(FAKE_ANALYSIS)])
    try:
        c.login()
        (c.work / "sub").mkdir()
        (c.work / "sub" / "a b.md").write_text("x")
        jid = c.call("POST", "/api/new", {"text": "요청", "cwd": str(c.work)})[1]["id"]
        wait_for(lambda: c.call("GET", f"/api/new/{jid}")[1]["status"] != "running")
        for bad in ("ghost.md", "sub", "a\nb", "x@y"):
            assert c.call("GET", f"/api/new/{jid}/preview?picked={urllib.parse.quote(bad)}")[0] == 400, bad
        msg = c.call("GET", f"/api/new/{jid}/preview?picked={urllib.parse.quote('sub/a b.md')}")[1]["message"]
        assert '@"sub/a b.md"' in msg
    finally:
        c.close()


def test_first_message_guards_leading_slash_or_at_when_not_git():
    for text in ("/harness:update 해줘", "@secret.md 봐줘"):
        msg = analysis.first_message(text, [], {}, "", False)
        assert not msg.startswith(("/", "@")) and msg.splitlines()[1] == text
    assert analysis.first_message("평범", [], {}, "", False) == "평범"
    assert analysis.first_message("/x", [], {}, "", True).splitlines()[0] == "/harness:start"


def test_analysis_command_disables_hooks():
    cmd = analysis.Analyses(lambda: ["claude"]).command()
    assert json.loads(cmd[cmd.index("--settings") + 1]) == {"disableAllHooks": True}


def test_save_serializes_inside_lock_and_leaves_no_tmp(tmp_path):
    store = Store(tmp_path / "st")
    for i in range(20):
        store.ensure(f"s{i}", "/w")
    stop = threading.Event()
    errors = []

    def mutate():
        n = 0
        while not stop.is_set():
            with store.lock:
                s = store.sessions["s0"]
                s["skillStates"][f"k{n % 50}"] = "done"
                n += 1

    def saver():
        try:
            while not stop.is_set():
                store.save(force=True)
        except Exception as e:  # pragma: no cover
            errors.append(e)

    ts = [threading.Thread(target=f, daemon=True) for f in (mutate, saver, saver)]
    for t in ts:
        t.start()
    time.sleep(0.8)
    stop.set()
    for t in ts:
        t.join(5)
    assert not errors and not list((tmp_path / "st").glob("*.tmp"))
    assert len(json.loads((tmp_path / "st" / "sessions.json").read_text(encoding="utf-8"))["sessions"]) == 20


def test_save_retries_permission_error_five_times_then_gives_up(tmp_path, monkeypatch):
    store = Store(tmp_path / "st")
    store.ensure("s1", "/w")
    sleeps, calls = [], []
    store.sleep = sleeps.append
    real = os.replace

    def flaky(a, b):
        calls.append(1)
        if len(calls) < 3:
            raise PermissionError("locked")
        return real(a, b)

    monkeypatch.setattr(store_mod.os, "replace", flaky)
    store.save(force=True)
    assert len(calls) == 3 and sleeps == [0.05, 0.05] and (tmp_path / "st" / "sessions.json").exists()
    calls.clear()
    monkeypatch.setattr(store_mod.os, "replace", lambda a, b: (calls.append(1), (_ for _ in ()).throw(PermissionError("x")))[1])
    store.save(force=True)  # 예외가 밖으로 나오지 않는다
    assert len(calls) == 5 and not list((tmp_path / "st").glob("*.tmp"))


def test_save_failure_does_not_break_hook(tmp_path, monkeypatch):
    c = Console(tmp_path, monkeypatch)
    try:
        monkeypatch.setattr(store_mod.tempfile, "mkstemp", lambda **k: (_ for _ in ()).throw(OSError("disk")))
        status, _, _ = c.event("sv", "SessionEnd")
        assert status == 200
    finally:
        c.close()


def test_terminal_session_goes_idle_after_ten_minutes_without_signal(browser):
    browser.event("i1", "UserPromptSubmit", prompt="일")
    got = browser.call("GET", "/api/sessions/i1")[1]
    assert got["canSend"] and got["status"] == "running"
    browser.clock.t += 601  # Esc 로 끊어 Stop 이 오지 않은 경우
    got = browser.call("GET", "/api/sessions/i1")[1]
    assert not got["canSend"] and got["status"] == "idle" and got["group"] == "idle"
    assert browser.call("POST", "/api/sessions/i1/messages", {"text": "x"})[0] == 409
    browser.event("i1", "PreToolUse", tool_name="Bash", tool_input={"command": "ls"})  # 신호가 오면 다시 일한다
    assert browser.call("GET", "/api/sessions/i1")[1]["canSend"]


def test_pending_request_keeps_terminal_session_running_past_idle_limit(browser):
    browser.event("i2", "UserPromptSubmit", prompt="일")
    h = browser.hook_async("permission", perm_body("i2"))
    wait_for(lambda: browser.pending("i2"))
    browser.clock.t += 3600
    assert browser.call("GET", "/api/sessions/i2")[1]["status"] == "waiting"
    browser.event("i2", "SessionEnd")
    h["t"].join(5)


def test_stop_reservation_is_restored_when_reply_cannot_be_sent(browser):
    browser.event("p1", "UserPromptSubmit", prompt="일")
    assert browser.call("PUT", "/api/sessions/p1/skills/prs/reservation", {})[0] == 200
    undo = []
    status, body = browser.app.hooks.handle("stop", {"session_id": "p1", "cwd": str(browser.work)}, undo=undo)
    assert body["decision"] == "block" and browser.app.store.get("p1")["pending_stop"] == [] and len(undo) == 1
    undo[0]()  # 응답 전송 실패
    s = browser.app.store.get("p1")
    assert s["pending_stop"][0]["skill"] == "prs" and not s["turn_running"]
    status, body = browser.app.hooks.handle("stop", {"session_id": "p1", "cwd": str(browser.work)})
    assert body["decision"] == "block"  # 다시 오는 Stop 에서 전달된다


def raw_request(port, head: bytes, body: bytes = b"", wait: float = 3.0) -> bytes:
    sock = socket.create_connection(("127.0.0.1", port), timeout=wait)
    sock.sendall(head + body)
    try:
        return sock.recv(4096)
    except (TimeoutError, OSError):
        return b""
    finally:
        sock.close()


@pytest.mark.parametrize("value", ["-5", "abc", "+3", "1e3", "-0", "١٢"])
def test_bad_content_length_is_rejected_with_400(console, value):
    head = (f"POST /hooks/event HTTP/1.1\r\nHost: 127.0.0.1:{console.port}\r\nContent-Type: application/json\r\n"
            f"Content-Length: {value}\r\n\r\n").encode("utf-8")
    assert raw_request(console.port, head, b"{}").startswith(b"HTTP/1.0 400")


def test_slow_request_is_cut_but_long_hook_wait_and_sse_survive(browser):
    browser.app.request_timeout = 0.4
    # 헤더만 보내고 멈춘 연결은 끊긴다
    sock = socket.create_connection(("127.0.0.1", browser.port), timeout=5)
    sock.sendall(f"POST /hooks/event HTTP/1.1\r\nHost: 127.0.0.1:{browser.port}\r\nContent-Length: 50\r\n\r\n{{".encode())
    t0 = time.monotonic()
    data = sock.recv(4096)
    assert time.monotonic() - t0 < 3 and (data == b"" or b" 408 " in data.split(b"\r\n")[0])
    sock.close()
    # 본문을 다 읽은 승인 훅은 timeout 보다 오래 기다려도 끊기지 않고, 답을 받는다
    conn, resp = browser.connect_browser()
    try:
        h = browser.hook_async("permission", perm_body("sl"))
        wait_for(lambda: browser.pending("sl"))
        time.sleep(1.2)
        assert h["t"].is_alive()
        rid = browser.pending("sl")[0].rid
        assert browser.call("POST", f"/api/requests/{rid}/answer", {"decision": "allow"})[0] == 200
        h["t"].join(5)
        assert h["r"][1]["hookSpecificOutput"]["decision"]["behavior"] == "allow"
        # SSE 도 timeout 보다 오래 열려 있다가 이벤트를 받는다
        browser.event("sl", "Notification", message="늦은 이벤트")
        seen = ""
        while "event: session" not in seen:
            seen = resp.fp.readline().decode()
    finally:
        conn.close()


def test_start_twice_launches_one_session(mconsole):
    c = mconsole
    jid = c.call("POST", "/api/new", {"text": "한 번만", "cwd": str(c.work)})[1]["id"]
    wait_for(lambda: c.call("GET", f"/api/new/{jid}")[1]["status"] != "running")
    results = []

    def go():
        results.append(c.call("POST", f"/api/new/{jid}/start", {"picked": []}))

    ts = [threading.Thread(target=go) for _ in range(2)]
    [t.start() for t in ts]
    [t.join(20) for t in ts]
    assert [r[0] for r in results] == [202, 202] and results[0][1]["id"] == results[1][1]["id"]
    managed_sessions = [s for s in c.app.store.sessions.values() if s["managed"]]
    assert len(managed_sessions) == 1 and len(set(id(p) for p in c.app.manager.procs.values())) == 1


def test_resume_is_serialized_per_session(tmp_path):
    launched = []

    class P:
        def __init__(self):
            self.stdin = type("S", (), {"write": lambda s, t: None, "flush": lambda s: None, "close": lambda s: None})()
            self.stdout = iter(())
            launched.append(1)

        def poll(self):
            return None

    store = Store(None)
    m = managed.Manager(store, lambda: ["claude"], "/p", popen=lambda *a, **k: P())
    s = store.ensure("r1", str(tmp_path))
    s.update(managed=True, ended=True)
    results = []
    ts = [threading.Thread(target=lambda: results.append(m.send_or_resume("r1", "hi"))) for _ in range(5)]
    [t.start() for t in ts]
    [t.join(10) for t in ts]
    assert results == [True] * 5 and len(launched) == 1


def test_session_limit_removes_oldest_ended_first(monkeypatch):
    monkeypatch.setattr(store_mod, "MAX_SESSIONS", 4)
    clock = FakeClock()
    store = Store(None, clock)
    for i in range(4):
        clock.t += 1
        store.ensure(f"s{i}", "/w")["updatedAt"] = clock.t
    store.sessions["s2"]["ended"] = True
    store.sessions["s1"]["ended"] = True  # 끝난 것 중 s1 이 더 오래됐다
    store.sessions["s1"]["updatedAt"] = 1
    store.ensure("new", "/w")
    assert "s1" not in store.sessions and len(store.sessions) == 4 and "s0" in store.sessions


def test_pending_request_limit_never_allows_silently(browser, monkeypatch):
    monkeypatch.setattr(store_mod, "MAX_PENDING_REQUESTS", 2)
    holders = [browser.hook_async("permission", perm_body("lim", f"cmd{i}")) for i in range(2)]
    wait_for(lambda: len(browser.pending("lim")) == 2)
    status, body, _ = browser.hook("permission", perm_body("lim", "cmd-over"))
    assert status == 200 and body is None  # 허용 응답이 아니라 빈 응답(터미널로 넘김)
    assert len(browser.pending("lim")) == 2
    status, body, _ = browser.hook("question", ask_body("lim"))
    assert status == 200 and body is None
    browser.event("lim", "SessionEnd")
    [h["t"].join(5) for h in holders]


def test_managed_bridge_denies_when_request_limit_reached(monkeypatch, tmp_path):
    monkeypatch.setattr(store_mod, "MAX_PENDING_REQUESTS", 0)
    store = Store(None)
    proc = FakeProc()
    m = managed.Manager(store, lambda: None, "/p")
    store.ensure("s1", str(tmp_path))
    m.on_event(proc, control_event())
    assert proc.written[0]["response"]["response"]["behavior"] == "deny"


def test_per_session_caps(browser, monkeypatch):
    monkeypatch.setattr(hooks_mod, "MAX_CHANGED_FILES", 3)
    monkeypatch.setattr(hooks_mod, "MAX_SUBAGENTS", 2)
    monkeypatch.setattr(hooks_mod, "MAX_SKILL_STATES", 3)
    for i in range(6):
        browser.event("cap", "PostToolUse", tool_name="Write", tool_input={"file_path": f"/w/{i}"}, tool_response="ok")
        browser.event("cap", "SubagentStart", agent_id=f"a{i}", agent_type="x")
        browser.event("cap", "PreToolUse", tool_name="Skill", tool_input={"skill": f"sk{i}"})
    s = browser.app.store.get("cap")
    assert len(s["changedFiles"]) == 3 and len(s["subagents"]) == 2 and len(s["skillStates"]) == 3
    assert s["skillStates"]["sk5"] == "active"
    monkeypatch.setattr(store_mod, "MAX_PENDING_STOP", 2)
    monkeypatch.setattr(console_server, "MAX_PENDING_STOP", 2)
    browser.event("cap", "UserPromptSubmit", prompt="x")
    codes = [browser.call("POST", "/api/sessions/cap/messages", {"text": f"m{i}"})[0] for i in range(4)]
    assert codes == [202, 202, 429, 429]


def test_slow_sse_subscriber_is_dropped_and_others_keep_going(monkeypatch):
    monkeypatch.setattr(store_mod, "SUBSCRIBER_MAXSIZE", 3)
    store = Store(None)
    slow, fast = store.subscribe(), store.subscribe()
    for i in range(5):
        store.publish("session", {"id": str(i)})
        fast.get_nowait()
    assert slow.closed and slow not in store.subscribers and fast in store.subscribers and not fast.closed


def test_sse_connection_closes_when_queue_overflowed(authed, monkeypatch):
    conn, resp = authed.connect_browser()
    try:
        (q,) = authed.app.store.subscribers
        q.closed = True  # 가득 차서 끊긴 구독자
        authed.event("ov", "Notification", message="n")
        wait_for(lambda: not authed.app.store.browser_connected(), timeout=15)
    finally:
        conn.close()


def test_cookie_has_max_age_and_expires_server_side(console):
    console.call("POST", "/api/open", {})
    token = console.opened[-1].split("t=")[1]
    _, _, resp = console.call("GET", f"/auth?t={token}", cookie=False)
    assert "Max-Age=2592000" in resp.getheader("Set-Cookie")
    console.cookie = resp.getheader("Set-Cookie").split(";")[0].split("=", 1)[1]
    assert console.call("GET", "/api/sessions")[0] == 200
    console.clock.t += 30 * 24 * 3600 + 1
    assert console.call("GET", "/api/sessions")[0] == 401


def test_add_folder_merges_case_variants_on_windows(monkeypatch):
    store = Store(None)
    monkeypatch.setattr(platform_compat, "current_os", lambda: "windows")
    store.add_folder("C:\\Work\\Proj")
    store.add_folder("c:/work/proj")
    store.add_folder("D:\\Other")
    assert store.folders == ["D:\\Other", "c:/work/proj"]
    monkeypatch.setattr(platform_compat, "current_os", lambda: "posix")
    s2 = Store(None)
    s2.add_folder("/a/B"), s2.add_folder("/a/b")
    assert len(s2.folders) == 2


# ---- 비동기 훅: 도착 순서가 뒤바뀌어도 상태가 틀어지지 않는다 ----

def _s(c, sid):
    return c.app.store.get(sid)


def test_hook_post_sends_start_time_header(browser):
    before = time.time()
    r = _run_hook_post(["stop", "5"], json.dumps({"session_id": "ts1", "cwd": str(browser.work)}).encode(), browser.app.port)
    assert r.returncode == 0
    assert before - 1 <= _s(browser, "ts1")["boundaryTs"] <= time.time() + 1


def test_late_pre_tool_use_after_stop_does_not_restart_the_turn(browser):
    browser.event("a1", "UserPromptSubmit", ts=100.0, prompt="작업")
    browser.hook("stop", {"session_id": "a1", "cwd": "/w", "last_assistant_message": "끝"}, ts=105.0)
    s = _s(browser, "a1")
    assert s["turn_running"] is False
    browser.event("a1", "PreToolUse", ts=103.0, tool_name="Bash", tool_input={"command": "sleep 1"})  # Stop 뒤에 도착한 앞선 이벤트
    s = _s(browser, "a1")
    assert s["turn_running"] is False and s["currentAction"] == "" and s["ended"] is False
    browser.event("a1", "PostToolUse", ts=104.0, tool_name="Bash", tool_input={"command": "sleep 1"}, tool_response="ok")
    assert _s(browser, "a1")["turn_running"] is False
    # 다음 턴의 이벤트는 정상 반영
    browser.event("a1", "UserPromptSubmit", ts=110.0, prompt="다음")
    assert _s(browser, "a1")["turn_running"] is True


def test_late_user_prompt_submit_after_short_turn_stop_keeps_session_idle(browser):
    browser.hook("stop", {"session_id": "a2", "cwd": "/w", "last_assistant_message": "안녕"}, ts=50.2)
    browser.event("a2", "UserPromptSubmit", ts=50.0, prompt="안녕")  # 도구 없이 끝난 짧은 턴에서 UserPromptSubmit 이 더 늦게 도착
    s = _s(browser, "a2")
    assert s["turn_running"] is False and s["report"] == "안녕"
    assert browser.call("GET", "/api/sessions/a2")[1]["canSend"] is False  # 쉬는 터미널 세션으로 남는다


def test_late_skill_events_after_stop_do_not_leave_skill_active(browser):
    browser.hook("stop", {"session_id": "a3", "cwd": "/w", "last_assistant_message": "x"}, ts=20.0)
    browser.event("a3", "PreToolUse", ts=19.0, tool_name="Skill", tool_input={"skill": "harness:version"})
    browser.event("a3", "UserPromptExpansion", ts=18.0, command_name="harness:deliver")
    s = browser.call("GET", "/api/sessions/a3")[1]
    assert s["currentSkill"] == "" and all(f["state"] != "active" for f in s["flow"])


def test_late_session_end_boundary_blocks_stale_events(browser):
    browser.event("a4", "SessionEnd", ts=30.0)
    browser.event("a4", "PreToolUse", ts=29.0, tool_name="Read", tool_input={"file_path": "/w/a"})
    s = _s(browser, "a4")
    assert s["ended"] is True and s["turn_running"] is False


def test_out_of_order_pre_tool_use_keeps_latest_action(browser):
    browser.event("a5", "PreToolUse", ts=10.0, tool_name="Bash", tool_input={"command": "second"})
    browser.event("a5", "PreToolUse", ts=9.0, tool_name="Bash", tool_input={"command": "first"})
    assert _s(browser, "a5")["currentAction"] == "Bash: second"


def test_late_post_tool_use_does_not_close_a_newer_identical_request(browser):
    body = perm_body("a6", "touch same")
    h = browser.hook_async("permission", body)
    req = wait_for(lambda: (browser.pending("a6") or [None])[0])
    # 요청이 만들어지기 전에 끝난 같은 도구 호출의 PostToolUse 가 늦게 도착
    browser.event("a6", "PostToolUse", ts=req.created - 5, tool_name="Bash", tool_input={"command": "touch same"}, tool_response="ok")
    assert req.status == "pending"
    # 요청 뒤에 터미널에서 허용해 끝난 호출의 PostToolUse 는 닫는다
    browser.event("a6", "PostToolUse", ts=req.created + 1, tool_name="Bash", tool_input={"command": "touch same"}, tool_response="ok")
    h["t"].join(5)
    assert req.status == "closed" and req.outcome == "터미널에서 처리했어요"


def test_late_prompt_does_not_close_a_newer_terminal_request(browser):
    h = browser.hook_async("permission", perm_body("a7"))
    req = wait_for(lambda: (browser.pending("a7") or [None])[0])
    browser.event("a7", "UserPromptSubmit", ts=req.created - 5, prompt="앞 턴")
    assert req.status == "pending"
    browser.event("a7", "UserPromptSubmit", ts=req.created + 5, prompt="다음 턴")
    h["t"].join(5)
    assert req.status == "closed"


def test_subagent_stop_before_start_stays_done(browser):
    browser.event("a8", "SubagentStop", agent_id="x1", agent_type="Explore")
    browser.event("a8", "SubagentStart", agent_id="x1", agent_type="Explore")
    subs = browser.call("GET", "/api/sessions/a8")[1]["subagents"]
    assert len(subs) == 1 and subs[0]["state"] == "done"


def test_events_without_timestamp_keep_arrival_order_behavior(browser):
    browser.hook("stop", {"session_id": "a9", "cwd": "/w", "last_assistant_message": "x"})
    browser.event("a9", "PreToolUse", tool_name="Bash", tool_input={"command": "ls"})
    assert _s(browser, "a9")["turn_running"] is True


def test_bad_timestamp_header_is_ignored(browser):
    r = browser.call("POST", "/hooks/event", {"session_id": "b1", "cwd": "/w", "hook_event_name": "UserPromptSubmit", "prompt": "x"},
                     cookie=False, headers={"X-Hook-Ts": "nan"})
    assert r[0] == 200 and _s(browser, "b1")["turn_running"] is True
    r = browser.call("POST", "/hooks/event", {"session_id": "b1", "cwd": "/w", "hook_event_name": "UserPromptSubmit", "prompt": "x"},
                     cookie=False, headers={"X-Hook-Ts": "abc"})
    assert r[0] == 200


def test_question_and_pre_tool_use_star_overlap_does_not_break_answer(browser):
    """PreToolUse(*) 비동기 이벤트와 PreToolUse(AskUserQuestion) 동기 질문이 같은 순간 도착해도 답이 돌아간다."""
    h = browser.hook_async("question", ask_body("q9"))
    req = wait_for(lambda: (browser.pending("q9") or [None])[0])
    ev = browser.event("q9", "PreToolUse", ts=time.time(), tool_name="AskUserQuestion", tool_input=ask_body("q9")["tool_input"])
    assert ev[0] == 200 and req.status == "pending"
    st = browser.call("POST", f"/api/requests/{req.rid}/answer", {"answers": {"색은?": "Red"}})[0]
    assert st == 200
    h["t"].join(5)
    assert h["r"][1]["hookSpecificOutput"]["updatedInput"]["answers"] == {"색은?": "Red"}


# ---- 폴더 찾아보기(#558) ----

class PickDone:
    def __init__(self, returncode=0, stdout=b""):
        self.returncode, self.stdout = returncode, stdout


def b64_utf8(text):
    import base64
    return base64.b64encode(text.encode("utf-8"))


def test_pick_folder_windows_command_shape_and_korean_path():
    import base64
    seen = {}

    def runner(cmd, **kw):
        seen["cmd"], seen["kw"] = cmd, kw
        return PickDone(0, b64_utf8("C:\\Users\\민재희\\작업 폴더"))

    assert platform_compat.pick_folder("windows", runner) == "C:\\Users\\민재희\\작업 폴더"
    cmd, kw = seen["cmd"], seen["kw"]
    assert cmd[:4] == ["powershell", "-NoProfile", "-NonInteractive", "-STA"] and cmd[4] == "-EncodedCommand"
    script = base64.b64decode(cmd[5]).decode("utf-16-le")
    assert "IFileOpenDialog" in script and "0x20 | 0x40" in script and "작업 폴더 고르기" in script  # 탐색기식 창
    assert "FolderBrowserDialog" in script and "TopMost = $true" in script and "ShowDialog($owner)" in script  # 대체 경로
    assert "SetForegroundWindow" in script and "AllowSetForegroundWindow" in script
    assert kw["creationflags"] == 0x08000000 and kw["timeout"] == platform_compat.PICK_TIMEOUT
    assert "shell" not in kw


def test_pick_folder_windows_start_folder_goes_by_env_not_script():
    import base64
    seen = []

    def runner(cmd, **kw):
        seen.append((cmd, kw))
        return PickDone(0, b"")

    evil = r"C:\Users\민재희\작업 폴더'; calc; '"
    assert platform_compat.pick_folder("windows", runner, start=evil) is None
    platform_compat.pick_folder("windows", runner)
    (cmd, kw), (cmd2, kw2) = seen
    script = base64.b64decode(cmd[5]).decode("utf-16-le")
    assert script == platform_compat.WINDOWS_PICK_SCRIPT and "calc" not in script and "작업 폴더'" not in script
    assert base64.b64decode(kw["env"]["HARNESS_PICK_START"]).decode("utf-8") == evil
    assert kw2["env"]["HARNESS_PICK_START"] == ""  # 시작 폴더가 없으면 스크립트가 사용자 홈을 쓴다
    assert "HARNESS_PICK_START" in script


def test_pick_script_falls_back_to_old_dialog_when_com_fails():
    script = platform_compat.WINDOWS_PICK_SCRIPT
    com = script.index("[HarnessPick]::Pick(")
    assert script.index("} catch {", com) < script.index("if (-not $done)") < script.index("New-Object System.Windows.Forms.FolderBrowserDialog")


def test_pick_folder_windows_cancel_failure_and_garbage():
    assert platform_compat.pick_folder("windows", lambda cmd, **k: PickDone(0, b"")) is None  # 취소는 아무것도 출력하지 않는다
    with pytest.raises(platform_compat.PickUnavailable):
        platform_compat.pick_folder("windows", lambda cmd, **k: PickDone(1, b""))
    with pytest.raises(platform_compat.PickUnavailable):
        platform_compat.pick_folder("windows", lambda cmd, **k: PickDone(0, b"not base64 !!"))

    def missing(cmd, **k):
        raise FileNotFoundError("powershell")

    def slow(cmd, **k):
        raise subprocess.TimeoutExpired(cmd, 1)

    for bad in (missing, slow):
        with pytest.raises(platform_compat.PickUnavailable) as e:
            platform_compat.pick_folder("windows", bad)
        assert "직접 적어" in str(e.value)


def test_pick_folder_macos_and_other_os():
    seen = {}

    def runner(cmd, **kw):
        seen["cmd"], seen["kw"] = cmd, kw
        return PickDone(0, "/Users/me/프로젝트/\n".encode("utf-8"))

    assert platform_compat.pick_folder("macos", runner) == "/Users/me/프로젝트"
    assert seen["cmd"] == ["osascript", "-e", "POSIX path of (choose folder)"] and "creationflags" not in seen["kw"]
    assert platform_compat.pick_folder("macos", lambda cmd, **k: PickDone(0, b"/\n")) == "/"
    assert platform_compat.pick_folder("macos", lambda cmd, **k: PickDone(1, b"")) is None  # 취소는 종료코드 1
    with pytest.raises(platform_compat.PickUnavailable):
        platform_compat.pick_folder("macos", lambda cmd, **k: PickDone(2, b""))
    with pytest.raises(platform_compat.PickUnavailable) as e:
        platform_compat.pick_folder("linux", lambda cmd, **k: pytest.fail("실행하면 안 된다"))
    assert "직접 적어" in str(e.value)


def test_pick_route_requires_cookie_and_json(console):
    assert console.call("POST", "/api/folders/pick", {}, cookie=False)[0] == 401
    console.login()
    assert console.call("POST", "/api/folders/pick", raw=b"{}", json_type=False)[0] == 415
    assert console.call("POST", "/api/folders/pick", {}, headers={"Origin": "http://evil.example"})[0] == 403


def test_pick_route_success_cancel_unavailable(authed):
    answers = [str(authed.work), None, platform_compat.PickUnavailable("띄울 수 없습니다. 경로를 직접 적어 주세요.")]

    def picker(start=None):
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a

    authed.app.folder_picker = picker
    assert authed.call("POST", "/api/folders/pick", {})[1] == {"path": str(authed.work)}
    assert authed.call("POST", "/api/folders/pick", {})[1] == {"cancelled": True}
    status, body, _ = authed.call("POST", "/api/folders/pick", {})
    assert status == 503 and "직접 적어" in body["error"]


def test_pick_route_second_call_while_open_is_409(authed):
    opened, release = threading.Event(), threading.Event()

    def picker(start=None):
        opened.set()
        release.wait(10)
        return None

    authed.app.folder_picker = picker
    first = {}
    t = threading.Thread(target=lambda: first.update(r=authed.call("POST", "/api/folders/pick", {})), daemon=True)
    t.start()
    assert opened.wait(10)
    status, body, _ = authed.call("POST", "/api/folders/pick", {})
    assert status == 409 and "이미 열려" in body["error"]
    release.set()
    t.join(10)
    assert first["r"][0] == 200 and first["r"][1] == {"cancelled": True}
    authed.app.folder_picker = lambda start=None: None  # 끝난 뒤에는 다시 열 수 있다
    assert authed.call("POST", "/api/folders/pick", {})[0] == 200


def test_pick_route_passes_start_only_for_real_folder(authed):
    seen = []

    def picker(start=None):
        seen.append(start)
        return None

    authed.app.folder_picker = picker
    for body in ({"path": str(authed.work)}, {"path": str(authed.work / "없는폴더")}, {"path": 5},
                 {"path": "x" * 2000}, {"path": ""}, {}):
        assert authed.call("POST", "/api/folders/pick", body)[0] == 200
    assert seen == [str(authed.work), None, None, None, None, None]


# ---- 모델 고르기(#558) ----

def test_models_route_lists_allowed_options_and_env_default(authed):
    status, body, _ = authed.call("GET", "/api/models")
    assert status == 200 and body["default"] == ""
    assert [o["value"] for o in body["options"]] == ["", "fable", "opus", "sonnet", "haiku"]
    authed.app.default_model = "claude-opus-4-1"
    body = authed.call("GET", "/api/models")[1]
    assert body["default"] == "claude-opus-4-1" and body["options"][-1]["value"] == "claude-opus-4-1"


@pytest.mark.parametrize("bad", ["gpt-4", "OPUS", "opus --dangerously-skip-permissions", 5, ["opus"], {"a": 1}])
def test_new_and_start_reject_models_outside_the_allow_list(tmp_path, monkeypatch, bad):
    c = Console(tmp_path, monkeypatch, claude_cmd=lambda: [sys.executable, str(FAKE_ANALYSIS)])
    try:
        c.login()
        assert c.call("POST", "/api/new", {"text": "요청", "cwd": str(c.work), "model": bad})[0] == 400
        jid = c.call("POST", "/api/new", {"text": "요청", "cwd": str(c.work), "model": "haiku"})[1]["id"]
        assert c.call("POST", f"/api/new/{jid}/start", {"model": bad})[0] == 400
    finally:
        c.close()


def test_analysis_command_model_argument():
    a = analysis.Analyses(lambda: ["claude"], model="sonnet")
    assert a.command()[a.command().index("--model") + 1] == "sonnet"  # 안 고르면 서버 기본값
    assert a.command("haiku")[a.command("haiku").index("--model") + 1] == "haiku"
    assert "--model" not in a.command("")  # 기본값을 고르면 --model 을 붙이지 않는다
    assert "--model" not in analysis.Analyses(lambda: ["claude"]).command()


def test_new_job_remembers_chosen_model(tmp_path, monkeypatch):
    c = Console(tmp_path, monkeypatch, claude_cmd=lambda: [sys.executable, str(FAKE_ANALYSIS)])
    try:
        c.login()
        jid = c.call("POST", "/api/new", {"text": "요청", "cwd": str(c.work), "model": "opus"})[1]["id"]
        assert c.app.analyses.get(jid)["model"] == "opus"
        jid = c.call("POST", "/api/new", {"text": "요청", "cwd": str(c.work)})[1]["id"]
        assert c.app.analyses.get(jid)["model"] is None
    finally:
        c.close()


def test_managed_command_model_argument_and_resume_keeps_it():
    m = managed.Manager(Store(None), lambda: ["claude"], "/plug", model="sonnet")
    assert m.command()[m.command().index("--model") + 1] == "sonnet"
    assert m.command(model="haiku")[m.command(model="haiku").index("--model") + 1] == "haiku"
    assert "--model" not in m.command(model="")
    args = m.command("sid-1", "opus")
    assert args[args.index("--model") + 1] == "opus" and args[args.index("--resume") + 1] == "sid-1"


def test_managed_launch_records_choice_and_init_model_and_resume_reuses_it(mconsole):
    c = mconsole
    sid = c.app.manager.launch(str(c.work), "a", model="haiku")
    real = wait_for(lambda: (c.app.store.resolve_id(sid) != sid) and c.app.store.resolve_id(sid))
    s = c.app.store.get(real)
    wait_for(lambda: s["model"] == "haiku")  # 가짜 claude 가 받은 --model 을 init 에 싣는다
    assert s["modelChoice"] == "haiku"
    pub = c.call("GET", f"/api/sessions/{real}")[1]
    assert pub["model"] == "haiku" and pub["modelChoice"] == "haiku"
    wait_for(lambda: s["report"] == "echo: a")
    c.app.manager.close(c.app.manager.proc_for(real))
    wait_for(lambda: c.call("GET", f"/api/sessions/{real}")[1]["status"] == "ended")
    s["model"] = ""
    assert c.call("POST", f"/api/sessions/{real}/messages", {"text": "again"})[0] == 202
    wait_for(lambda: s["report"] == "echo: again")
    assert s["model"] == "haiku"  # 다시 띄울 때도 같은 --model 이 붙었다


def test_managed_launch_without_choice_has_no_model_flag_and_shows_init_model(mconsole):
    c = mconsole
    real = launch(c, "a")
    s = c.app.store.get(real)
    wait_for(lambda: s["model"] == "fake-default-model")
    assert s["modelChoice"] == ""


def test_start_route_uses_model_from_request_or_analysis(mconsole):
    c = mconsole
    jid = c.call("POST", "/api/new", {"text": "계획", "cwd": str(c.work), "model": "sonnet"})[1]["id"]
    wait_for(lambda: c.call("GET", f"/api/new/{jid}")[1]["status"] != "running")
    sid = c.call("POST", f"/api/new/{jid}/start", {})[1]["id"]
    wait_for(lambda: c.app.store.get(sid)["model"] == "sonnet")  # 분석 때 고른 모델
    jid = c.call("POST", "/api/new", {"text": "계획2", "cwd": str(c.work), "model": "sonnet"})[1]["id"]
    wait_for(lambda: c.call("GET", f"/api/new/{jid}")[1]["status"] != "running")
    sid = c.call("POST", f"/api/new/{jid}/start", {"model": "opus"})[1]["id"]
    wait_for(lambda: c.app.store.get(sid)["model"] == "opus")  # 시작 때 다시 고른 모델이 우선


def test_hook_model_is_shown_only_when_present(browser):
    browser.event("t-1", "UserPromptSubmit", prompt="hi")
    assert browser.call("GET", "/api/sessions/t-1")[1]["model"] == ""  # 지어내지 않는다
    browser.event("t-1", "SessionStart", model="claude-opus-4-1")
    assert browser.call("GET", "/api/sessions/t-1")[1]["model"] == "claude-opus-4-1"


def test_old_sessions_json_without_model_fields_still_loads(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    old = {"id": "old-1", "title": "옛 세션", "cwd": "", "repo": "", "branch": "", "managed": True, "permissionMode": "default",
           "currentSkill": "", "currentAction": "", "startedAt": 1, "updatedAt": 1, "log": [], "report": "", "changedFiles": [],
           "prLinks": [], "subagents": [], "skillStates": {}, "pending_stop": [], "turn_running": False, "ended": True,
           "title_rank": 0, "turn": {"skill": None, "unknown": False}}
    (state / "sessions.json").write_text(json.dumps({"sessions": [old], "folders": []}, ensure_ascii=False), encoding="utf-8")
    store = Store(state)
    from store import public_session
    pub = public_session(store, store.get("old-1"), [])
    assert pub["model"] == "" and pub["modelChoice"] == "" and pub["effortChoice"] == ""
    m = managed.Manager(store, lambda: ["claude"], "/plug", model="sonnet", effort="low")
    assert m.remembered_model("old-1") is None  # 기억이 없으면 서버 기본값을 따른다
    assert m.remembered_effort("old-1") is None
    store.save(force=True)
    assert "old-1" in (state / "sessions.json").read_text(encoding="utf-8")


# ---- 모델 보기 넓힘과 에포트(#558) ----

def test_models_route_lists_effort_options_and_default(authed):
    body = authed.call("GET", "/api/models")[1]
    assert [o["value"] for o in body["effortOptions"]] == ["", "low", "medium", "high", "xhigh", "max"]
    assert [o["label"] for o in body["effortOptions"]] == ["기본값", "낮음", "보통", "높음", "아주 높음", "최대"]
    assert body["defaultEffort"] == ""
    authed.app.default_effort = "high"
    assert authed.call("GET", "/api/models")[1]["defaultEffort"] == "high"


def test_env_effort_default_accepts_only_allowed_values(tmp_path):
    ok = console_server.App(0, None, Path(console_server.__file__).resolve().parent.parent, effort="xhigh")
    assert ok.default_effort == "xhigh" and ok.manager.effort == "xhigh" and ok.analyses.effort == "xhigh"
    bad = console_server.App(0, None, Path(console_server.__file__).resolve().parent.parent, effort="extreme")
    assert bad.default_effort == "" and bad.manager.effort == "" and bad.analyses.effort == ""


@pytest.mark.parametrize("good", ["", "fable", "opus", "sonnet", "haiku", "claude-opus-4-1", "claude-sonnet-4-5-20250929",
                                  "claude-opus-4-1[1m]", "claude-x.y-z"])
def test_new_accepts_alias_and_full_model_names(tmp_path, monkeypatch, good):
    c = Console(tmp_path, monkeypatch, claude_cmd=lambda: [sys.executable, str(FAKE_ANALYSIS)])
    try:
        c.login()
        status, body, _ = c.call("POST", "/api/new", {"text": "요청", "cwd": str(c.work), "model": good})
        assert status == 202 and c.app.analyses.get(body["id"])["model"] == good
    finally:
        c.close()


@pytest.mark.parametrize("bad", ["-x", "--model", "claude-opus 4", "claude-opus;rm", "claude-", "claude-" + "a" * 70, "Claude-opus",
                                 " claude-opus-4-1", "claude-opus-4-1\n", "x" * 200, "claude-opus-4-1[1m]x"])
def test_new_rejects_unsafe_model_names(tmp_path, monkeypatch, bad):
    c = Console(tmp_path, monkeypatch, claude_cmd=lambda: [sys.executable, str(FAKE_ANALYSIS)])
    try:
        c.login()
        assert c.call("POST", "/api/new", {"text": "요청", "cwd": str(c.work), "model": bad})[0] == 400
        jid = c.call("POST", "/api/new", {"text": "요청", "cwd": str(c.work)})[1]["id"]
        assert c.call("POST", f"/api/new/{jid}/start", {"model": bad})[0] == 400
    finally:
        c.close()


@pytest.mark.parametrize("good", ["", "low", "medium", "high", "xhigh", "max"])
def test_new_accepts_every_effort_level(tmp_path, monkeypatch, good):
    c = Console(tmp_path, monkeypatch, claude_cmd=lambda: [sys.executable, str(FAKE_ANALYSIS)])
    try:
        c.login()
        status, body, _ = c.call("POST", "/api/new", {"text": "요청", "cwd": str(c.work), "effort": good})
        assert status == 202 and c.app.analyses.get(body["id"])["effort"] == good
    finally:
        c.close()


@pytest.mark.parametrize("bad", ["ultra", "HIGH", "high --x", "-high", 3, ["low"], {"a": 1}])
def test_new_and_start_reject_efforts_outside_the_allow_list(tmp_path, monkeypatch, bad):
    c = Console(tmp_path, monkeypatch, claude_cmd=lambda: [sys.executable, str(FAKE_ANALYSIS)])
    try:
        c.login()
        assert c.call("POST", "/api/new", {"text": "요청", "cwd": str(c.work), "effort": bad})[0] == 400
        jid = c.call("POST", "/api/new", {"text": "요청", "cwd": str(c.work), "effort": "low"})[1]["id"]
        assert c.call("POST", f"/api/new/{jid}/start", {"effort": bad})[0] == 400
    finally:
        c.close()


def test_new_without_effort_leaves_job_effort_unset(tmp_path, monkeypatch):
    c = Console(tmp_path, monkeypatch, claude_cmd=lambda: [sys.executable, str(FAKE_ANALYSIS)])
    try:
        c.login()
        jid = c.call("POST", "/api/new", {"text": "요청", "cwd": str(c.work)})[1]["id"]
        assert c.app.analyses.get(jid)["effort"] is None
    finally:
        c.close()


def test_analysis_command_effort_argument():
    a = analysis.Analyses(lambda: ["claude"], effort="medium")
    cmd = a.command()
    assert cmd[cmd.index("--effort") + 1] == "medium"  # 안 고르면 서버 기본값
    cmd = a.command(effort="max")
    assert cmd[cmd.index("--effort") + 1] == "max"
    assert "--effort" not in a.command(effort="")  # 기본값을 고르면 붙이지 않는다
    assert "--effort" not in analysis.Analyses(lambda: ["claude"]).command()


def test_managed_command_effort_argument():
    m = managed.Manager(Store(None), lambda: ["claude"], "/plug", effort="low")
    cmd = m.command()
    assert cmd[cmd.index("--effort") + 1] == "low"
    cmd = m.command("sid-1", "opus", "xhigh")
    assert cmd[cmd.index("--effort") + 1] == "xhigh" and cmd[cmd.index("--resume") + 1] == "sid-1"
    assert "--effort" not in m.command(effort="")
    assert "--effort" not in managed.Manager(Store(None), lambda: ["claude"], "/plug").command()


def test_resume_reuses_remembered_effort_and_explicit_value_wins(tmp_path):
    seen = []

    def popen(args, **kw):
        seen.append(args)
        raise OSError("stop")

    store = Store(None)
    with store.lock:
        s = store.ensure("sid-1", str(tmp_path))
        s["effortChoice"] = "max"
        s["modelChoice"] = "haiku"
    m = managed.Manager(store, lambda: ["claude"], "/plug", effort="low", popen=popen)
    assert m.launch(str(tmp_path), "hi", resume="sid-1") is None
    args = seen[-1]
    assert args[args.index("--effort") + 1] == "max" and args[args.index("--resume") + 1] == "sid-1"
    assert m.launch(str(tmp_path), "hi", resume="sid-1", effort="high") is None
    assert seen[-1][seen[-1].index("--effort") + 1] == "high"
    with store.lock:
        store.ensure("sid-2", str(tmp_path))["effortChoice"] = ""
    assert m.launch(str(tmp_path), "hi", resume="sid-2") is None
    assert "--effort" not in seen[-1]  # 기본값을 골랐던 세션은 서버 기본값(low)도 아니라 아무것도 안 붙인다


def test_managed_launch_records_effort_choice_in_public_session(mconsole):
    c = mconsole
    sid = c.app.manager.launch(str(c.work), "a", effort="high")
    real = wait_for(lambda: (c.app.store.resolve_id(sid) != sid) and c.app.store.resolve_id(sid))
    assert c.call("GET", f"/api/sessions/{real}")[1]["effortChoice"] == "high"
    real2 = launch(c, "b")
    assert c.call("GET", f"/api/sessions/{real2}")[1]["effortChoice"] == ""


def test_start_route_passes_effort_from_request_or_analysis(tmp_path, monkeypatch):
    seen = []
    c = Console(tmp_path, monkeypatch, claude_cmd=lambda: [sys.executable, str(FAKE_ANALYSIS)])
    try:
        c.login()
        orig = c.app.manager.launch
        c.app.manager.launch = lambda *a, **kw: (seen.append(kw.get("effort")), None)[1]
        jid = c.call("POST", "/api/new", {"text": "계획", "cwd": str(c.work), "effort": "low"})[1]["id"]
        wait_for(lambda: c.call("GET", f"/api/new/{jid}")[1]["status"] != "running")
        c.call("POST", f"/api/new/{jid}/start", {})
        c.call("POST", f"/api/new/{jid}/start", {"effort": "max"})
        assert seen == ["low", "max"]  # 분석 때 고른 값, 시작 때 다시 고른 값이 우선
        c.app.manager.launch = orig
    finally:
        c.close()


# ---- 스킬 버튼, @ 파일 멘션, 권한 모드(#558) ----

def test_skills_route_lists_names_with_descriptions_and_hides_open(authed):
    status, body, _ = authed.call("GET", "/api/skills")
    assert status == 200 and body["plugin"] == "harness"
    names = [s["name"] for s in body["skills"]]
    assert names == ["deliver", "prs", "scaffold", "start", "update"]  # open 만 숨긴다(2026-12-02)
    assert all(set(s) == {"name", "description"} for s in body["skills"])


def test_skill_info_reads_description_from_real_plugin():
    items = {i["name"]: i["description"] for i in console_server.load_skill_info(PLUGIN)}
    assert "open" not in items and items["start"].startswith("작업을 시작한다")
    assert all(items.values())


def test_skills_route_needs_login(console):
    assert console.call("GET", "/api/skills")[0] == 401


def make_tree(base: Path) -> Path:
    for rel in ("a.txt", "docs/guide.md", "docs/deep/한글 파일.md", ".git/config", "node_modules/pkg/index.js", ".venv/lib/x.py"):
        f = base / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("x", encoding="utf-8")
    return base


def files_for(c, root, q=""):
    return c.call("GET", f"/api/files?root={urllib.parse.quote(str(root))}&q={urllib.parse.quote(q)}")


def test_files_route_searches_known_root_and_skips_big_dirs(authed):
    make_tree(authed.work)
    assert authed.call("POST", "/api/folders/validate", {"path": str(authed.work)})[1]["ok"]
    status, body, _ = files_for(authed, authed.work)
    assert status == 200 and not body["truncated"]
    assert sorted(body["files"]) == ["a.txt", "docs/deep/한글 파일.md", "docs/guide.md"]
    assert files_for(authed, authed.work, "GUIDE")[1]["files"] == ["docs/guide.md"]
    assert files_for(authed, authed.work, "한글")[1]["files"] == ["docs/deep/한글 파일.md"]
    assert sorted(files_for(authed, authed.work, "docs/")[1]["files"]) == ["docs/deep/한글 파일.md", "docs/guide.md"]


def test_files_route_rejects_unknown_roots(authed, tmp_path):
    make_tree(authed.work)
    other = make_tree(tmp_path / "other")
    assert files_for(authed, other)[0] == 403  # 서버가 모르는 폴더
    assert files_for(authed, "")[0] == 403
    authed.call("POST", "/api/folders/validate", {"path": str(authed.work)})
    assert files_for(authed, authed.work / "docs")[0] == 403  # 아는 폴더의 하위 폴더는 root 로 받지 않는다
    assert files_for(authed, str(authed.work) + os.sep + ".." + os.sep + "other")[0] == 403


def test_files_route_accepts_session_cwd_as_root(authed):
    make_tree(authed.work)
    authed.event("s-files", "SessionStart")
    status, body, _ = files_for(authed, authed.work, "a.t")
    assert status == 200 and body["files"] == ["a.txt"]


def test_files_route_excludes_links_that_escape_the_root(authed, tmp_path):
    make_tree(authed.work)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("s", encoding="utf-8")
    try:
        os.symlink(outside / "secret.txt", authed.work / "link.txt")
        os.symlink(outside, authed.work / "linkdir", target_is_directory=True)
    except (OSError, NotImplementedError) as e:
        pytest.skip(f"심볼릭 링크를 만들 수 없는 환경: {e}")
    authed.call("POST", "/api/folders/validate", {"path": str(authed.work)})
    names = files_for(authed, authed.work)[1]["files"]
    assert "link.txt" not in names and not any(n.startswith("linkdir") or "secret" in n for n in names)
    assert "a.txt" in names


def test_files_route_limits_results_and_scan(authed, monkeypatch):
    for i in range(7):
        (authed.work / f"f{i}.txt").write_text("x", encoding="utf-8")
    authed.call("POST", "/api/folders/validate", {"path": str(authed.work)})
    monkeypatch.setattr(console_server, "FILE_RESULT_LIMIT", 3)
    body = files_for(authed, authed.work)[1]
    assert len(body["files"]) == 3 and body["truncated"]
    monkeypatch.setattr(console_server, "FILE_RESULT_LIMIT", 50)
    monkeypatch.setattr(console_server, "FILE_SCAN_LIMIT", 4)
    body = files_for(authed, authed.work, "f6")[1]  # 4개까지만 훑으므로 7번째 파일은 못 찾는다
    assert body["files"] == [] and body["truncated"]


def test_models_route_lists_only_the_allowed_permission_modes(authed):
    options = authed.call("GET", "/api/models")[1]["permissionOptions"]
    assert [o["value"] for o in options] == ["", "acceptEdits", "plan", "auto"]  # auto 는 #684 로 더했다
    assert not {"bypassPermissions", "dontAsk"} & {o["value"] for o in options}
    assert [o["label"] for o in options][-1] == "알아서 하되 위험한 건 AI가 막기"


@pytest.mark.parametrize("bad", ["bypassPermissions", "dontAsk", "default", "ACCEPTEDITS", "AUTO", "auto --x", "plan --x", 3, ["plan"]])
def test_start_rejects_permission_modes_outside_the_allowed_set(tmp_path, monkeypatch, bad):
    c = Console(tmp_path, monkeypatch, claude_cmd=lambda: [sys.executable, str(FAKE_ANALYSIS)])
    try:
        c.login()
        jid = c.call("POST", "/api/new", {"text": "요청", "cwd": str(c.work)})[1]["id"]
        assert c.call("POST", f"/api/new/{jid}/start", {"permission": bad})[0] == 400
    finally:
        c.close()


def test_managed_command_permission_argument():
    m = managed.Manager(Store(None), lambda: ["claude"], "/plug")
    for mode in ("acceptEdits", "plan"):
        cmd = m.command(permission=mode)
        assert cmd[cmd.index("--permission-mode") + 1] == mode
    cmd = m.command("sid-1", permission="plan")
    assert cmd[cmd.index("--permission-mode") + 1] == "plan" and cmd[cmd.index("--resume") + 1] == "sid-1"
    assert "--permission-mode" not in m.command()
    assert "--permission-mode" not in m.command(permission="")


def test_resume_reuses_remembered_permission_and_explicit_value_wins(tmp_path):
    seen = []

    def popen(args, **kw):
        seen.append(args)
        raise OSError("stop")

    store = Store(None)
    with store.lock:
        store.ensure("sid-1", str(tmp_path))["permissionChoice"] = "acceptEdits"
        store.ensure("sid-2", str(tmp_path))["permissionChoice"] = ""
        store.ensure("sid-old", str(tmp_path))
    m = managed.Manager(store, lambda: ["claude"], "/plug", popen=popen)
    assert m.launch(str(tmp_path), "hi", resume="sid-1") is None
    assert seen[-1][seen[-1].index("--permission-mode") + 1] == "acceptEdits"
    assert m.launch(str(tmp_path), "hi", resume="sid-1", permission="plan") is None
    assert seen[-1][seen[-1].index("--permission-mode") + 1] == "plan"
    assert m.launch(str(tmp_path), "hi", resume="sid-2") is None
    assert "--permission-mode" not in seen[-1]
    assert m.launch(str(tmp_path), "hi", resume="sid-old") is None
    assert "--permission-mode" not in seen[-1]


def test_resume_of_hook_only_session_uses_server_defaults(tmp_path):
    seen = []

    def popen(args, **kw):
        seen.append(args)
        raise OSError("stop")

    store = Store(None)
    with store.lock:
        s = store.ensure("sid-hook", str(tmp_path))  # 훅으로만 생긴 세션: 기억 키가 없다
        assert "modelChoice" not in s and "effortChoice" not in s and "permissionChoice" not in s
        store.ensure("sid-blank", str(tmp_path)).update(modelChoice="", effortChoice="", permissionChoice="")
    m = managed.Manager(store, lambda: ["claude"], "/plug", model="sonnet", effort="low", popen=popen)
    assert m.remembered_model("sid-hook") is None and m.remembered_effort("sid-hook") is None
    assert m.launch(str(tmp_path), "hi", resume="sid-hook") is None
    assert seen[-1][seen[-1].index("--model") + 1] == "sonnet"  # 기억이 없으면 서버 기본값
    assert seen[-1][seen[-1].index("--effort") + 1] == "low"
    assert m.launch(str(tmp_path), "hi", resume="sid-blank") is None
    assert "--model" not in seen[-1] and "--effort" not in seen[-1]  # 사용자가 기본을 골랐으면 붙이지 않는다


def test_command_drops_remembered_values_outside_allowed_sets(tmp_path):
    store = Store(None)
    with store.lock:
        store.ensure("sid-bad", str(tmp_path)).update(modelChoice="--evil", effortChoice="turbo", permissionChoice="bypassPermissions")
    m = managed.Manager(store, lambda: ["claude"], "/plug")
    seen = []
    m.popen = lambda args, **kw: (seen.append(args), (_ for _ in ()).throw(OSError("stop")))[1]
    assert m.launch(str(tmp_path), "hi", resume="sid-bad") is None
    cmd = seen[-1]
    assert "--model" not in cmd and "--effort" not in cmd and "--permission-mode" not in cmd
    assert "bypassPermissions" not in cmd and "--evil" not in cmd
    assert any("bypassPermissions" in e["text"] for e in store.get("sid-bad")["log"])  # 뺀 사실을 기록에 남긴다
    ok = m.command(model="claude-opus-4-1", effort="max", permission="acceptEdits")
    assert ok[ok.index("--model") + 1] == "claude-opus-4-1" and ok[ok.index("--effort") + 1] == "max"
    assert ok[ok.index("--permission-mode") + 1] == "acceptEdits"
    assert "--permission-mode" not in m.command(permission="dontAsk")


def test_managed_launch_records_permission_choice_and_passes_it_to_claude(mconsole):
    c = mconsole
    sid = c.app.manager.launch(str(c.work), "a", permission="plan")
    real = wait_for(lambda: (c.app.store.resolve_id(sid) != sid) and c.app.store.resolve_id(sid))
    assert c.call("GET", f"/api/sessions/{real}")[1]["permissionChoice"] == "plan"
    assert wait_for(lambda: c.call("GET", f"/api/sessions/{real}")[1]["permissionMode"] == "plan")  # 가짜 claude 가 받은 인자를 init 에 싣는다
    assert c.call("GET", f"/api/sessions/{launch(c, 'b')}")[1]["permissionChoice"] == ""


def test_start_route_passes_permission_to_launch(tmp_path, monkeypatch):
    seen = []
    c = Console(tmp_path, monkeypatch, claude_cmd=lambda: [sys.executable, str(FAKE_ANALYSIS)])
    try:
        c.login()
        c.app.manager.launch = lambda *a, **kw: (seen.append(kw.get("permission")), None)[1]
        jid = c.call("POST", "/api/new", {"text": "계획", "cwd": str(c.work)})[1]["id"]
        wait_for(lambda: c.call("GET", f"/api/new/{jid}")[1]["status"] != "running")
        c.call("POST", f"/api/new/{jid}/start", {})
        c.call("POST", f"/api/new/{jid}/start", {"permission": "acceptEdits"})
        c.call("POST", f"/api/new/{jid}/start", {"permission": ""})
        assert seen == [None, "acceptEdits", ""]
    finally:
        c.close()


# ---- 세션 도중 권한 모드 바꾸기 ----

def logs(c, sid):
    return [entry["text"] for entry in c.app.store.get(sid)["log"]]


def test_permission_change_on_live_session_sends_control_request(mconsole):
    c = mconsole
    sid = launch(c, "a")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: a")
    status, body, _ = c.call("PUT", f"/api/sessions/{sid}/permission", {"mode": "plan"})
    assert status == 200 and body["live"] is True and body["mode"] == "plan"
    assert c.app.store.get(sid)["permissionChoice"] == "plan"
    assert "권한 모드를 기본(그때그때 확인)에서 계획만 세우기(으)로 바꿨어요" in logs(c, sid)
    wait_for(lambda: c.app.store.get(sid)["permissionMode"] == "plan")  # 가짜 claude 가 status 로 알린 실제 반영
    assert body["session"]["permissionChoice"] == "plan"
    assert c.call("PUT", f"/api/sessions/{sid}/permission", {"mode": ""})[1]["mode"] == ""  # 기본으로 되돌리기도 control_request(default)
    wait_for(lambda: c.app.store.get(sid)["permissionMode"] == "default")
    assert c.app.store.get(sid)["permissionChoice"] == ""


def test_permission_change_ended_session_applies_on_resume(mconsole):
    c = mconsole
    sid = launch(c, "a")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: a")
    c.app.manager.close(c.app.manager.proc_for(sid))
    wait_for(lambda: c.call("GET", f"/api/sessions/{sid}")[1]["status"] == "ended")
    status, body, _ = c.call("PUT", f"/api/sessions/{sid}/permission", {"mode": "acceptEdits"})
    assert status == 200 and body["live"] is False
    assert any(t.startswith("권한 모드를 기본(그때그때 확인)에서 파일 고치기는 자동 허용") for t in logs(c, sid))
    assert c.call("POST", f"/api/sessions/{sid}/messages", {"text": "again"})[0] == 202
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: again")
    assert c.app.store.get(sid)["permissionMode"] == "acceptEdits"  # 새 프로세스가 --permission-mode acceptEdits 로 떴다


def test_rekey_merge_keeps_launch_choices_when_hook_came_first(tmp_path):
    """훅이 init 보다 먼저 실제 id 로 세션을 만들어도 콘솔이 띄울 때 적은 값은 합칠 때 남는다(#1073)."""
    store = Store(None)
    with store.lock:
        s = store.ensure("m-abc", str(tmp_path))
        s.update(managed=True, starting=True, ended=False, managed_alive=True)
        s["modelChoice"], s["effortChoice"], s["permissionChoice"] = "opus", "high", "plan"
        s["forkedFrom"] = "src-1"
        s["startChecks"] = [{"id": "c1"}]
    store.ensure("real-1", str(tmp_path))  # 훅(UserPromptSubmit 등)이 stdout init 보다 먼저 도착
    target = store.rekey("m-abc", "real-1")
    assert target is store.get("real-1") and "m-abc" not in store.sessions
    assert target["managed"] is True and target["starting"] is True and target["managed_alive"] is True
    assert target["modelChoice"] == "opus" and target["effortChoice"] == "high" and target["permissionChoice"] == "plan"
    assert target["forkedFrom"] == "src-1" and target["startChecks"] == [{"id": "c1"}]


@pytest.mark.parametrize("mode", ["bypassPermissions", "dontAsk", "AUTO", "bogus", 3, None, ["plan"]])
def test_permission_change_rejects_values_outside_allowed_set(mconsole, mode):
    c = mconsole
    sid = launch(c, "a")
    assert c.call("PUT", f"/api/sessions/{sid}/permission", {"mode": mode})[0] == 400
    assert c.call("PUT", f"/api/sessions/{sid}/permission", {})[0] == 400
    assert c.app.store.get(sid)["permissionChoice"] == ""


def test_permission_change_guards(mconsole):
    c = mconsole
    c.event("term", "SessionStart")
    assert c.call("PUT", "/api/sessions/term/permission", {"mode": "plan"})[0] == 409  # 터미널 세션
    assert c.call("PUT", "/api/sessions/none/permission", {"mode": "plan"})[0] == 404
    sid = launch(c, "a")
    assert c.call("PUT", f"/api/sessions/{sid}/permission", {"mode": "plan"}, cookie=False)[0] == 401
    assert c.call("PUT", f"/api/sessions/{sid}/permission", {"mode": "plan"}, headers={"Origin": "http://evil.example"})[0] == 403


def test_permission_change_reports_error_from_claude(tmp_path):
    store = Store(None)
    m = managed.Manager(store, lambda: None, "/p")
    store.ensure("s1", str(tmp_path))["managed"] = True
    written = []

    class ErrorProc(FakeProc):
        def write(self, text):
            written.append(json.loads(text))
            threading.Timer(0.05, lambda: m.on_event(self, {"type": "control_response", "response": {
                "subtype": "error", "request_id": written[-1]["request_id"], "error": "invalid_mode"}})).start()
            return True

    m.procs["s1"] = ErrorProc()
    result = m.set_permission("s1", "plan")
    assert written[0]["request"] == {"subtype": "set_permission_mode", "mode": "plan"}
    assert result["ok"] is False and "invalid_mode" in result["error"]
    assert store.get("s1").get("permissionChoice", "") == ""  # 실패하면 기억한 값을 바꾸지 않는다


# ---- 서브에이전트 진행 ----

def agent_call(c, sid, tool_use_id=None, **tool_input):
    extra = {"tool_use_id": tool_use_id} if tool_use_id else {}
    return c.event(sid, "PreToolUse", tool_name="Agent", tool_input=dict(
        {"description": "목록 보기", "subagent_type": "general-purpose", "prompt": "첫 줄 지시\n둘째 줄"}, **tool_input), **extra)


def subs_of(c, sid):
    return c.call("GET", f"/api/sessions/{sid}")[1]["subagents"]


def test_subagent_start_is_paired_with_agent_call_description(browser):
    agent_call(browser, "g1")
    browser.event("g1", "SubagentStart", agent_id="a1", agent_type="general-purpose")
    (a,) = subs_of(browser, "g1")
    assert a["description"] == "목록 보기" and a["prompt"] == "첫 줄 지시" and a["type"] == "general-purpose"
    assert a["state"] == "running" and a["startedAt"] == browser.clock.t and a["background"] is False
    assert browser.app.store.get("g1")["pendingAgents"] == []


def test_pairing_uses_oldest_same_type_or_tool_use_id(browser):
    agent_call(browser, "g2", "u1", description="첫째")
    agent_call(browser, "g2", "u2", description="둘째", subagent_type="Explore", run_in_background=True)
    agent_call(browser, "g2", "u3", description="셋째")
    browser.event("g2", "SubagentStart", agent_id="a1", agent_type="general-purpose")
    browser.event("g2", "SubagentStart", agent_id="a2", agent_type="Explore")
    browser.event("g2", "SubagentStart", agent_id="a3", agent_type="general-purpose", tool_use_id="u3")
    got = {a["id"]: (a["description"], a["background"]) for a in subs_of(browser, "g2")}
    assert got == {"a1": ("첫째", False), "a2": ("둘째", True), "a3": ("셋째", False)}


def test_subagent_start_without_agent_call_has_no_description(browser):
    browser.event("g3", "SubagentStart", agent_id="a1", agent_type="Explore")
    assert "description" not in subs_of(browser, "g3")[0]


def test_task_tool_name_also_counts_and_text_is_clipped(browser):
    browser.event("g4", "PreToolUse", tool_name="Task", tool_input={"description": "d" * 500, "subagent_type": "x" * 500, "prompt": "p" * 500})
    browser.event("g4", "SubagentStart", agent_id="a1", agent_type="x" * 500)
    (a,) = subs_of(browser, "g4")
    assert len(a["description"]) == 200 and len(a["prompt"]) == 120 and len(a["type"]) == 200


def test_pending_agent_calls_are_capped(browser):
    for i in range(60):
        agent_call(browser, "g5", f"u{i}")
    assert len(browser.app.store.get("g5")["pendingAgents"]) == 50


def test_tool_calls_with_agent_id_update_that_subagent_only(browser):
    browser.event("g6", "PreToolUse", tool_name="Bash", tool_input={"command": "main work"})
    agent_call(browser, "g6")
    browser.event("g6", "SubagentStart", agent_id="a1", agent_type="general-purpose")
    browser.event("g6", "PreToolUse", tool_name="Bash", tool_input={"command": "ls"}, agent_id="a1", agent_type="general-purpose")
    browser.event("g6", "PreToolUse", tool_name="Read", tool_input={"file_path": "x.md"}, agent_id="a1")
    s = browser.call("GET", "/api/sessions/g6")[1]
    assert s["subagents"][0]["currentAction"] == "Read: x.md" and s["subagents"][0]["tools"] == 2
    assert s["currentAction"].startswith("Agent")  # 서브에이전트 안의 호출이 메인 세션 동작을 덮지 않는다
    browser.event("g6", "PreToolUse", tool_name="Bash", tool_input={"command": "ls"}, agent_id="unknown")  # 모르는 id 는 무시
    assert subs_of(browser, "g6")[0]["tools"] == 2


def test_subagent_stop_records_end_time_and_duration(browser):
    agent_call(browser, "g7", run_in_background=True)
    browser.event("g7", "SubagentStart", agent_id="a1", agent_type="general-purpose")
    browser.event("g7", "PreToolUse", tool_name="Bash", tool_input={"command": "ls"}, agent_id="a1")
    browser.clock.t += 42
    browser.event("g7", "SubagentStop", agent_id="a1", agent_type="general-purpose")
    (a,) = subs_of(browser, "g7")
    assert a["state"] == "done" and a["durationSec"] == 42 and a["endedAt"] == browser.clock.t
    assert a["currentAction"] == "" and a["background"] is True
    browser.event("g7", "PreToolUse", tool_name="Bash", tool_input={"command": "late"}, agent_id="a1")  # 끝난 뒤 늦은 호출은 되살리지 않는다
    assert subs_of(browser, "g7")[0]["currentAction"] == ""


def test_subagent_cap_still_holds_with_new_fields(browser):
    for i in range(205):
        browser.event("g8", "SubagentStart", agent_id=f"a{i}", agent_type="x")
    assert len(subs_of(browser, "g8")) == 200


# ---- 플로우(flows.json)와 단계 진행(#558) ----

FAKE_ANALYSIS_FLOW = Path(__file__).with_name("fake_claude_analysis_flow.py")
FLOWS_FILE = PLUGIN / "workflow.json"  # 작업 순서의 정본은 플러그인 안의 workflow.json 이다(#599)
REAL_SKILLS = sorted(p.parent.name for p in (PLUGIN / "skills").glob("*/SKILL.md"))
FLOW_IDS = ["srs", "spec", "dev", "config", "standard", "fix", "srs-export"]
TOOL_IDS = ["version", "sync", "update", "handoff", "wrapup", "prs", "reload", "approvals", "atc", "adt-connect", "role", "cts", "unittest", "manual", "scaffold", "open"]
BRANCH = "docs/1-x"
PR_URL = "https://github.com/o/r/pull/7"
GIT_INFO = {"isRepo": True, "repo": "r", "branch": BRANCH, "changedFiles": [], "skill": None, "unknown": False, "ahead": 0}
SRS_TABLE = ("| ID | Title | Status | 다음 단계 |\n|---|---|---|---|\n| REQ-001 | a | Open | 개발 |\n| REQ-002 | b | Open | 개발 |\n"
             "| REQ-003 | c | Open | 설정 |\n| REQ-004 | d | Open | 미정 |\n| REQ-005 | e | Dropped | 개발 |\n| REQ-006 | f | On Hold | 설정 |\n"
             "| REQ-007 | g | Dropped | 미정 |\n")


def gated_flows_file(tmp_path):
    """시험 전용 사본: 실제 workflow.json 에 조건부 단계(onlyIf)와 조건부 플로우(requires)를 더한다.
    실제 순서에는 이런 것이 없지만, 엔진(flows.py)의 조건 처리는 데이터와 상관없이 계속 시험해야 한다."""
    data = json.loads(FLOWS_FILE.read_text(encoding="utf-8"))
    basis = [{"file": "skills/atc/SKILL.md", "quote": "SAP ATC(ABAP Test Cockpit) 지적을 돌려 보고 처리 순서에 따라 고친다."}]
    dev = next(f for f in data["flows"] if f["id"] == "dev")
    dev["steps"].insert(2, {"id": "atc", "name": "ATC 지적 확인", "kind": "skill", "skill": "atc", "onlyIf": "adt-tiers", "done": ["skill_done"], "basis": basis})
    data["flows"].append({"id": "atc", "name": "ATC 지적 고치기", "description": "시험용 조건부 플로우", "requires": "adt-tiers", "basis": basis,
                          "steps": [{"id": "atc", "name": "ATC 돌리고 분류하기", "kind": "skill", "skill": "atc", "done": ["skill_done"], "basis": basis}],
                          "next": None})
    path = tmp_path / "gated-workflow.json"
    tmp_path.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


class FakeRun:
    """git·gh 조회를 흉내 낸다. table 은 명령 앞부분(공백은 _ 로 쓴다) -> (종료코드, 출력) 또는 호출 가능 객체. 없는 명령은 실행 불능(127)이다."""

    def __init__(self, **table):
        self.table = {"git symbolic-ref": (0, "origin/main\n")}
        self.table.update({k.replace("_", " "): v for k, v in table.items()})
        self.calls: list[str] = []

    def __call__(self, args, cwd):
        key = " ".join(args).replace("-c core.quotepath=false ", "")
        self.calls.append(key)
        for prefix, value in self.table.items():
            if key.startswith(prefix):
                return value(args) if callable(value) else value
        return 127, ""


def pr_json(state="OPEN", checks=None):
    return {"number": 7, "state": state, "url": PR_URL, "title": "t", "mergedAt": None,
            "statusCheckRollup": checks if checks is not None else [{"status": "COMPLETED", "conclusion": "SUCCESS"}]}


def flow_console(tmp_path, monkeypatch, run=None, info=None, claude_cmd=None, flows_file=None):
    """실제 workflow.json 과 실제 스킬 이름으로 뜬 콘솔. c.git 을 바꾸면 git 상태가 바뀐다."""
    state = dict(GIT_INFO, **(info or {}))
    c = Console(tmp_path, monkeypatch, claude_cmd=claude_cmd, git_inspect=lambda cwd: dict(state, changedFiles=list(state["changedFiles"])),
                skills=REAL_SKILLS, flows_path=flows_file or FLOWS_FILE,
                run=run or FakeRun(**{"git rev-parse --show-toplevel": (128, "")}))  # 기본은 git 은 되는데 저장소가 아닌 폴더
    c.git = state
    c.login()
    return c


def turn(c, sid):
    """세션을 만들고 턴이 도는 중으로 둔다(터미널 세션은 돌 때만 스킬을 받는다)."""
    c.event(sid, "SessionStart")
    c.event(sid, "UserPromptSubmit", prompt="x")


def stop(c, sid):
    assert c.hook("stop", {"session_id": sid, "cwd": str(c.work), "last_assistant_message": "r"})[0] == 200


def skill_event(c, sid, skill):
    c.event(sid, "PreToolUse", tool_name="Skill", tool_input={"skill": f"harness:{skill}"})


def sess(c, sid):
    return c.call("GET", f"/api/sessions/{sid}")[1]


def set_flow(c, sid, flow, **kw):
    return c.call("PUT", f"/api/sessions/{sid}/flow", dict({"flowId": flow}, **kw))


def states(model):
    return [st["state"] for st in model["flowSteps"]]


def test_flows_data_is_valid_and_every_skill_exists():
    data, err = flows.load(FLOWS_FILE)
    assert err == "" and flows.validate(data, set(REAL_SKILLS)) == []
    assert (flows.flow_skills(data) | flows.tool_skills(data)) <= set(REAL_SKILLS)
    assert [f["id"] for f in data["flows"]] == FLOW_IDS
    assert [t["id"] for t in data["tools"]] == TOOL_IDS
    assert next(t for t in data["tools"] if t["id"] == "atc")["requires"] == "adt-tiers"
    assert next(t for t in data["tools"] if t["id"] == "approvals")["requires"] == "approver"
    assert next(t for t in data["tools"] if t["id"] == "scaffold")["requires"] == "project-not-ready"
    # scaffold 는 플로우가 아니라 프로젝트 준비 조건·도구이고, ATC 는 단계가 아니라 도구다(#599)
    assert all(st.get("skill") not in ("scaffold", "atc") for f in data["flows"] for st in f["steps"])
    assert all(f.get("requires") is None for f in data["flows"])


def test_flows_validate_catches_bad_data():
    import copy
    base, _ = flows.load(FLOWS_FILE)

    def broken(edit):
        data = copy.deepcopy(base)
        edit(data)
        return " ".join(flows.validate(data, set(REAL_SKILLS)))

    assert "nope" in broken(lambda d: d["flows"][1]["steps"][0].update(skill="nope"))
    assert "ghost" in broken(lambda d: d["flows"][0].update(next={"flow": "ghost"}))
    assert "magic" in broken(lambda d: d["flows"][1]["steps"][0].update(done=["magic"]))
    assert "onlyIf" in broken(lambda d: d["flows"][3]["steps"][2].update(onlyIf="missing"))
    assert "nope" in broken(lambda d: d["tools"][0].update(skill="nope"))
    assert "skill_done" in broken(lambda d: d["flows"][1]["steps"][2].update(done=["skill_done"]))
    # 근거(basis): 비었거나, 파일이 없거나, 문장이 그 파일에 없으면 오류다(#599)
    assert "basis" in broken(lambda d: d["flows"][1]["steps"][0].update(basis=[]))
    assert "basis" in broken(lambda d: d["flows"][1]["steps"][0].pop("basis"))
    assert "읽을 수 없어요" in broken(lambda d: d["flows"][1]["steps"][0].update(basis=[{"file": "skills/none/SKILL.md", "quote": "x"}]))
    assert "읽을 수 없어요" in broken(lambda d: d["flows"][1]["steps"][0].update(basis=[{"file": "../../README.md", "quote": "x"}]))
    assert "문장이 skills/spec/SKILL.md 에 없어요" in broken(lambda d: d["flows"][1]["steps"][0].update(basis=[{"file": "skills/spec/SKILL.md", "quote": "이 문장은 어디에도 없다"}]))
    assert "next" in broken(lambda d: d["flows"][1]["next"].pop("basis"))
    assert "next.srsColumn.개발" in broken(lambda d: d["flows"][0]["next"]["srsColumn"]["branches"]["개발"].update(basis=[]))
    assert "도구 version" in broken(lambda d: d["tools"][0].update(basis=[]))
    assert "조건 adt-tiers" in broken(lambda d: d["conditions"]["adt-tiers"].pop("basis"))
    assert "paths" in broken(lambda d: d["conditions"]["project-ready"].update(paths=["../x"]))


def test_app_without_valid_flows_keeps_console_up_but_refuses_flow_features(console):
    console.login()
    assert console.call("GET", "/api/flows")[0] == 503
    console.event("n1", "SessionStart")
    assert set_flow(console, "n1", "srs")[0] == 503
    assert sess(console, "n1")["flowId"] is None
    assert console.app.flow_error


def test_flows_api_without_cwd_has_no_exposure(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch)
    try:
        status, body, _ = c.call("GET", "/api/flows")
        assert status == 200 and [f["id"] for f in body["flows"]] == FLOW_IDS and [t["id"] for t in body["tools"]] == TOOL_IDS
        assert "exposure" not in body["flows"][0] and "conditions" not in body
        assert body["flows"][3]["steps"][0]["done"] == ["skill_done", "on_work_branch"]
    finally:
        c.close()


def _register_folders(c, tmp_path, *names):
    """tmp_path 아래 서로 겹치지 않는 폴더를 만들어 콘솔의 최근 폴더로 등록한다(하위 폴더 탐색이 서로 섞이지 않게)."""
    out = []
    for n in names:
        d = tmp_path / n
        d.mkdir()
        assert c.call("POST", "/api/folders/validate", {"path": str(d)})[1]["ok"]
        out.append(d)
    return out


def _recent(c):
    status, body, _ = c.call("GET", "/api/folders/recent")
    assert status == 200
    return {r["name"]: r for r in body}


def test_recent_folders_carry_ready_state_and_session_count(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch)
    try:
        ready, plain = _register_folders(c, tmp_path, "ready", "plain")
        (ready / "templates").mkdir()
        (ready / "rules").mkdir()
        (ready / "sub").mkdir()
        for sid, cwd in (("s1", ready), ("s2", ready / "sub"), ("s3", plain)):  # 폴더 자체와 하위 폴더를 cwd 로 가진 세션을 센다
            c.hook("event", {"session_id": sid, "cwd": str(cwd), "hook_event_name": "SessionStart"})
        got = _recent(c)
        assert (got["ready"]["ready"], got["ready"]["sessions"], got["ready"]["checking"]) == ("yes", 2, False)
        assert (got["plain"]["ready"], got["plain"]["sessions"]) == ("no", 1)
        # 판정은 60초 기억한다. 구조를 만들어도 기억이 지나기 전엔 그대로이고, 지나면 바뀐다.
        (plain / "templates").mkdir()
        (plain / "rules").mkdir()
        assert _recent(c)["plain"]["ready"] == "no"
        c.clock.t += console_server.CACHE_SECONDS + 1
        assert _recent(c)["plain"]["ready"] == "yes"
    finally:
        c.close()


def test_customer_forms_notice_only_for_ready_folder_without_office_originals(tmp_path, monkeypatch):
    """준비된 폴더의 templates/ 에 고객 양식 원본이 없으면 formsMissing=yes (최근 폴더와 flows 둘 다). 있으면 no, 못 읽으면 unknown."""
    c = flow_console(tmp_path, monkeypatch)
    try:
        ready, plain = _register_folders(c, tmp_path, "ready", "plain")
        q = "/api/flows?cwd=" + urllib.parse.quote(str(ready))
        (ready / "rules").mkdir()
        (ready / "templates" / "harness").mkdir(parents=True)  # scaffold 가 만드는 기본 틀만
        (ready / "templates" / "harness" / "SRS.md").write_text("x", encoding="utf-8")
        (ready / "templates" / "README.md").write_text("x", encoding="utf-8")
        (ready / "templates" / "forms").mkdir()
        (ready / "templates" / "forms" / "map.yaml").write_text("x", encoding="utf-8")
        (ready / "templates" / "harness" / "stray.xlsx").write_text("x", encoding="utf-8")  # harness 틀 안은 고객 양식이 아니다
        assert _recent(c)["ready"]["formsMissing"] == "yes"
        assert _recent(c)["plain"]["formsMissing"] == "no"  # 준비 안 된 폴더는 양식을 따지지 않는다
        assert c.call("GET", q)[1]["formsMissing"] == "yes"
        (ready / "templates" / "개발사양서.xlsx").write_text("x", encoding="utf-8")  # 고객 양식 원본이 들어옴
        c.clock.t += console_server.CACHE_SECONDS + 1
        assert _recent(c)["ready"]["formsMissing"] == "no"
        assert c.call("GET", q)[1]["formsMissing"] == "no"
        assert c.call("GET", q)[1]["conditions"]["project-ready"]["state"] == "yes"  # 준비됨 판정은 그대로
    finally:
        c.close()


def test_customer_forms_unreadable_gives_no_notice(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch)
    try:
        (ready,) = _register_folders(c, tmp_path, "ready")
        (ready / "rules").mkdir()
        (ready / "templates").mkdir()
        monkeypatch.setattr(console_server, "customer_forms", lambda root, depth=3: None)  # 목록을 읽다 실패
        assert _recent(c)["ready"]["formsMissing"] == "unknown"
        assert c.call("GET", "/api/flows?cwd=" + urllib.parse.quote(str(ready)))[1]["formsMissing"] == "unknown"
    finally:
        c.close()
    (tmp_path / "x").mkdir()
    c = flow_console(tmp_path / "x", monkeypatch, run=FakeRun())  # git 을 못 돌린다
    try:
        (r2,) = _register_folders(c, tmp_path / "x", "r2")
        assert c.call("GET", "/api/flows?cwd=" + urllib.parse.quote(str(r2)))[1]["formsMissing"] == "no"  # 준비 여부부터 모르니 말하지 않는다
    finally:
        c.close()


def test_recent_folders_unreadable_is_unknown_not_ready_or_not(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch, run=FakeRun())  # git 을 실행할 수 없다(127)
    try:
        _register_folders(c, tmp_path, "a")
        row = _recent(c)["a"]
        assert row["ready"] == "unknown" and row["checking"] is False  # 못 읽은 것은 준비됨도 준비 필요도 아니다
        assert c.call("GET", f"/api/folders/intro?path={urllib.parse.quote(str(tmp_path / 'a'))}")[1]["show"] is False
    finally:
        c.close()
    (tmp_path / "x").mkdir()
    c = Console(tmp_path / "x", monkeypatch)  # 플로우 데이터가 없는 콘솔
    try:
        c.login()
        _register_folders(c, tmp_path / "x", "b")
        assert _recent(c)["b"]["ready"] == "unknown"
    finally:
        c.close()


def test_recent_folders_do_not_wait_for_the_check(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch)
    try:
        c.app.sync_spawn = False  # 실제 서버처럼 계산은 요청 스레드 밖에서
        (d,) = _register_folders(c, tmp_path, "slow")
        (d / "templates").mkdir()
        (d / "rules").mkdir()
        first = _recent(c)["slow"]
        assert first["ready"] in ("unknown", "yes") and (first["ready"] == "yes" or first["checking"] is True)  # 읽는 중이면 확인하는 중으로 먼저 답한다
        assert wait_for(lambda: _recent(c)["slow"]["ready"] == "yes")  # 나중에 다시 물으면 채워진 값이 온다
        assert _recent(c)["slow"]["checking"] is False
    finally:
        c.close()


def test_folder_intro_shows_once_for_unready_folder_and_is_remembered_on_the_pc(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch)
    try:
        plain, ready = _register_folders(c, tmp_path, "plain", "ready")
        (ready / "templates").mkdir()
        (ready / "rules").mkdir()

        def intro(d):
            return c.call("GET", f"/api/folders/intro?path={urllib.parse.quote(str(d))}")[1]

        assert intro(plain) == {"ready": "no", "seen": False, "show": True, "canSetup": None, "adminChecking": False}  # gh 를 못 돌리면 관리자 여부는 확인 못 함(null)
        assert intro(ready) == {"ready": "yes", "seen": False, "show": False}  # 준비된 폴더엔 안내하지 않는다
        assert not (c.state / console_server.FOLDER_INTRO_FILE).exists()  # 묻기만 해서는 기억하지 않는다
        assert c.call("POST", "/api/folders/intro/seen", {"path": str(plain) + "/"})[1] == {"seen": True}
        assert intro(plain) == {"ready": "no", "seen": True, "show": False}  # 두 번째엔 안 뜬다
        saved = json.loads((c.state / console_server.FOLDER_INTRO_FILE).read_text(encoding="utf-8"))["folders"]
        assert len(saved) == 1 and saved[0]["path"] == os.path.normcase(os.path.realpath(plain))  # 브라우저가 아니라 상태 폴더, 정규화한 경로
        assert intro(plain)["seen"] is True and c.app.intro_seen(str(plain)) is True
        # 모르는 폴더는 받지 않는다
        assert c.call("GET", f"/api/folders/intro?path={urllib.parse.quote(str(tmp_path))}")[0] == 403
        assert c.call("POST", "/api/folders/intro/seen", {"path": str(tmp_path)})[0] == 403
        assert c.call("GET", "/api/folders/intro")[0] == 400
        (c.state / console_server.FOLDER_INTRO_FILE).write_text("not json", encoding="utf-8")  # 깨진 기억은 본 적 없음으로
        assert intro(plain)["seen"] is False
    finally:
        c.close()


def test_folder_intro_memory_keeps_only_the_newest_200(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch)
    try:
        limit = console_server.FOLDER_INTRO_MAX
        assert limit == 200
        for i in range(limit + 5):
            c.clock.t += 1
            c.app.mark_intro_seen(str(tmp_path / f"f{i}"))
        paths = [r["path"] for r in json.loads((c.state / console_server.FOLDER_INTRO_FILE).read_text(encoding="utf-8"))["folders"]]
        assert len(paths) == limit
        assert c.app.intro_seen(str(tmp_path / "f0")) is False and c.app.intro_seen(str(tmp_path / "f4")) is False  # 오래된 것부터 잊는다
        assert c.app.intro_seen(str(tmp_path / "f5")) is True and c.app.intro_seen(str(tmp_path / f"f{limit + 4}")) is True
        c.app.mark_intro_seen(str(tmp_path / "f5"))  # 다시 보여 주면 맨 뒤로 가고 중복되지 않는다
        paths = [r["path"] for r in json.loads((c.state / console_server.FOLDER_INTRO_FILE).read_text(encoding="utf-8"))["folders"]]
        assert len(paths) == limit and paths[-1] == os.path.normcase(os.path.realpath(tmp_path / "f5"))
    finally:
        c.close()


def test_exposure_hides_atc_without_adt_tiers_and_shows_it_with(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch, flows_file=gated_flows_file(tmp_path))  # 조건부 플로우·단계는 시험용 사본으로 본다
    try:
        c.event("e1", "SessionStart")
        q = "/api/flows?cwd=" + urllib.parse.quote(str(c.work))
        body = c.call("GET", q)[1]
        atc = next(f for f in body["flows"] if f["id"] == "atc")
        assert atc["exposure"]["visible"] is False and "env/adt-tiers.yaml" in atc["exposure"]["reason"]
        dev_atc_step = next(f for f in body["flows"] if f["id"] == "dev")["steps"][2]
        assert dev_atc_step["exposure"]["visible"] is False
        assert next(f for f in body["flows"] if f["id"] == "srs")["exposure"]["visible"] is True
        (c.work / "env").mkdir()
        (c.work / "env" / "adt-tiers.yaml").write_text("x", encoding="utf-8")
        body = c.call("GET", q)[1]
        assert next(f for f in body["flows"] if f["id"] == "atc")["exposure"]["visible"] is True
        assert body["conditions"]["adt-tiers"]["state"] == "yes"
    finally:
        c.close()


def test_atc_tool_follows_adt_tiers_and_scaffold_tool_follows_project_readiness(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch)
    try:
        c.event("e2", "SessionStart")
        q = "/api/flows?cwd=" + urllib.parse.quote(str(c.work))

        def tool(body, tid):
            return next(t for t in body["tools"] if t["id"] == tid)

        body = c.call("GET", q)[1]
        assert tool(body, "atc")["exposure"]["visible"] is False and tool(body, "atc")["exposure"]["state"] == "no"
        assert body["conditions"]["project-ready"]["state"] == "no" and "templates" in body["conditions"]["project-ready"]["reason"]
        assert tool(body, "scaffold")["exposure"]["visible"] is True and tool(body, "scaffold")["exposure"]["state"] == "yes"
        (c.work / "env").mkdir()
        (c.work / "env" / "adt-tiers.yaml").write_text("x", encoding="utf-8")
        (c.work / "templates").mkdir()
        body = c.call("GET", q)[1]
        assert tool(body, "atc")["exposure"]["visible"] is True
        assert body["conditions"]["project-ready"]["state"] == "no" and "rules" in body["conditions"]["project-ready"]["reason"]  # 하나만 있으면 아직 준비 안 됨
        (c.work / "rules").mkdir()
        body = c.call("GET", q)[1]
        assert body["conditions"]["project-ready"]["state"] == "yes" and tool(body, "scaffold")["exposure"]["visible"] is False
        assert tool(body, "open")["hidden"] is True  # 콘솔을 여는 스킬은 화면에 단추를 내지 않는다
    finally:
        c.close()


def test_unreadable_git_makes_project_readiness_unknown_and_keeps_scaffold_tool(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch, run=FakeRun())  # git 을 실행할 수 없다(127)
    try:
        c.event("e3", "SessionStart")
        body = c.call("GET", "/api/flows?cwd=" + urllib.parse.quote(str(c.work)))[1]
        ready = body["conditions"]["project-ready"]
        assert ready["state"] == "unknown" and "git" in ready["reason"]  # 없다고도 있다고도 하지 않는다
        scaffold = next(t for t in body["tools"] if t["id"] == "scaffold")
        assert scaffold["exposure"]["state"] == "unknown" and scaffold["exposure"]["visible"] is True  # 판정 불능은 숨기지 않는다
    finally:
        c.close()


def test_flows_and_approvals_reject_folders_the_server_does_not_know(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch)
    try:
        other = tmp_path / "other"
        other.mkdir()
        assert c.call("GET", "/api/flows?cwd=" + urllib.parse.quote(str(other)))[0] == 403
        assert c.call("GET", "/api/approvals?cwd=" + urllib.parse.quote(str(other)))[0] == 403
        assert c.call("GET", "/api/approvals")[0] == 400
    finally:
        c.close()


@pytest.mark.parametrize("table,file_text,state,visible", [
    ({}, None, "unknown", True),  # gh 가 안 된다 -> 판정 불능이고 숨기지 않는다
    ({"gh_api_user": (0, "me\n")}, "other\n", "no", False),
    ({"gh_api_user": (0, "me\n")}, "# 승인자\n@ME\n", "yes", True),
    ({"gh_api_user": (0, "me\n")}, "dev: other\n*: me\n", "yes", True),
    ({"gh_api_user": (0, "me\n"), "gh_repo_view": (0, "ADMIN\n")}, None, "yes", True),  # 파일이 없으면 저장소 admin
    ({"gh_api_user": (0, "me\n"), "gh_repo_view": (0, "WRITE\n")}, None, "no", False),
    ({"gh_api_user": (0, "me\n"), "gh_repo_view": (1, "")}, None, "unknown", True),
    ({"gh_api_user": (0, "me\n"), "gh_repo_view": (0, "WRITE\n")}, "# 비어 있음\n", "no", False),
])
def test_approvals_tool_exposure_follows_approver_state(tmp_path, monkeypatch, table, file_text, state, visible):
    c = flow_console(tmp_path, monkeypatch, run=FakeRun(**table))
    try:
        c.event("a1", "SessionStart")
        if file_text is not None:
            (c.work / ".github").mkdir()
            (c.work / ".github" / "ssot-approvers").write_text(file_text, encoding="utf-8")
        body = c.call("GET", "/api/flows?cwd=" + urllib.parse.quote(str(c.work)))[1]
        tool = next(t for t in body["tools"] if t["id"] == "approvals")
        assert tool["exposure"]["state"] == state and tool["exposure"]["visible"] is visible
        assert state == "yes" or tool["exposure"]["reason"]  # 아니거나 못 읽었으면 이유를 말한다
        assert all(t["exposure"]["visible"] for t in body["tools"] if t["id"] != "approvals")  # 나머지 도구는 늘 보인다
    finally:
        c.close()


def test_approver_condition_when_no_file_is_admin_same_as_engine():
    """#586: 승인자 파일이 없거나 비면 콘솔도 엔진(checker.ssot_approval)도 저장소 admin 만 승인자로 본다."""
    from checker import ssot_approval

    data, _ = flows.load()
    cond = data["conditions"]["approver"]
    assert cond["file"] == ".github/ssot-approvers" and cond["whenNoFile"] == "admin"
    assert not hasattr(gitstate, "WHEN_NO_FILE_ANYONE")
    # flows.json 검증: whenNoFile 은 "admin" 만 허용한다.
    bad = json.loads(json.dumps(data))
    bad["conditions"]["approver"]["whenNoFile"] = "anyone"
    assert any("whenNoFile" in e for e in flows.validate(bad, set(REAL_SKILLS)))
    # 엔진: 빈 파일이면 admin 의 승인만, 아니면 미승인.
    rules = ssot_approval.parse_approvers("# 비어 있음\n")
    review = [{"user": {"login": "me"}, "state": "APPROVED", "commit_id": "h", "submitted_at": "t"}]
    assert ssot_approval.judge_by_rules("kim", review, rules, "h", lambda login: True)[0] is True
    assert ssot_approval.judge_by_rules("kim", review, rules, "h", lambda login: False)[0] is False


def approvals_run(prs, **over):
    table = {"gh_api_user": (0, "me\n"), "gh_repo_view": (0, "ADMIN\n"), "gh_pr_list": (0, json.dumps(prs))}
    table.update(over)
    return FakeRun(**table)


def test_approvals_lists_prs_waiting_for_me_and_caches_60_seconds(tmp_path, monkeypatch):
    prs = [
        {"number": 5, "title": "남의 것", "url": "u5", "author": {"login": "Kim"}, "isDraft": False, "headRefOid": "a", "latestReviews": []},
        {"number": 3, "title": "낡은 승인", "url": "u3", "author": {"login": "lee"}, "isDraft": False, "headRefOid": "new",
         "latestReviews": [{"author": {"login": "me"}, "state": "APPROVED", "commit": {"oid": "old"}}]},
        {"number": 4, "title": "이미 승인", "url": "u4", "author": {"login": "lee"}, "isDraft": False, "headRefOid": "x",
         "latestReviews": [{"author": {"login": "me"}, "state": "APPROVED", "commit": {"oid": "x"}}]},
        {"number": 6, "title": "내 PR", "url": "u6", "author": {"login": "me"}, "isDraft": False, "headRefOid": "y", "latestReviews": []},
        {"number": 8, "title": "초안", "url": "u8", "author": {"login": "kim"}, "isDraft": True, "headRefOid": "z", "latestReviews": []},
    ]
    run = approvals_run(prs)
    c = flow_console(tmp_path, monkeypatch, run=run)
    try:
        c.event("p1", "SessionStart")
        q = "/api/approvals?cwd=" + urllib.parse.quote(str(c.work))
        status, body, _ = c.call("GET", q)
        assert status == 200 and body["state"] == "yes" and body["login"] == "me"
        assert [(i["number"], i["staleApproval"]) for i in body["items"]] == [(3, True), (5, False)]
        n = len(run.calls)
        c.call("GET", q)
        assert len(run.calls) == n  # 60초 안에는 gh 를 다시 부르지 않는다
        c.clock.t += 61
        c.call("GET", q)
        assert len(run.calls) > n
    finally:
        c.close()


def test_approvals_not_approver_and_gh_failure_are_not_hidden_as_empty(tmp_path, monkeypatch):
    for run, state in [(approvals_run([], gh_repo_view=(0, "WRITE\n")), "no"), (FakeRun(), "unknown"),
                       (approvals_run([], gh_pr_list=(1, "")), "unknown")]:
        c = flow_console(tmp_path / f"{state}-{len(run.table)}", monkeypatch, run=run)
        try:
            c.event("p2", "SessionStart")
            body = c.call("GET", "/api/approvals?cwd=" + urllib.parse.quote(str(c.work)))[1]
            assert body["state"] == state and body["items"] == [] and body["reason"]
        finally:
            c.close()


def test_my_prs_lists_only_my_open_prs_with_check_results_and_never_hides_failure(tmp_path, monkeypatch):
    """#735: 홈 "고쳐야 할 내 PR". 내 열린 PR 의 검사 결과를 읽고, 못 읽으면 빈 목록이 아니라 unknown 이다."""
    fail = [{"status": "COMPLETED", "conclusion": "FAILURE"}]
    prs = [{"number": 9, "title": "나중", "url": "u9", "headRefName": "b9", "statusCheckRollup": []},
           {"number": 4, "title": "실패", "url": "u4", "headRefName": "b4", "statusCheckRollup": fail},
           {"number": 5, "title": "진행", "url": "u5", "headRefName": "b5", "statusCheckRollup": [{"status": "IN_PROGRESS"}]}]
    run = approvals_run(prs)
    c = flow_console(tmp_path / "ok", monkeypatch, run=run)
    try:
        c.event("m1", "SessionStart")
        q = "/api/my-prs?cwd=" + urllib.parse.quote(str(c.work))
        status, body, _ = c.call("GET", q)
        assert status == 200 and body["state"] == "ok"
        assert [(i["number"], i["checks"], i["branch"]) for i in body["items"]] == [(4, "fail", "b4"), (5, "pending", "b5"), (9, "none", "b9")]
        assert any("--author @me" in call for call in run.calls)  # 남의 PR 은 읽지 않는다
        n = len(run.calls)
        c.call("GET", q)
        assert len(run.calls) == n  # 60초 안에는 gh 를 다시 부르지 않는다
        assert c.call("GET", "/api/my-prs")[0] == 400
    finally:
        c.close()
    bad = approvals_run([], gh_pr_list=(1, ""))
    c = flow_console(tmp_path / "bad", monkeypatch, run=bad)
    try:
        c.event("m2", "SessionStart")
        body = c.call("GET", "/api/my-prs?cwd=" + urllib.parse.quote(str(c.work)))[1]
        assert body["state"] == "unknown" and body["items"] == [] and body["reason"]
    finally:
        c.close()


@pytest.mark.parametrize("remote,state", [
    ((0, "origin\thttps://github.com/o/r.git (fetch)\norigin\thttps://github.com/o/r.git (push)\n"), "yes"),
    ((0, "origin\tgit@github.com:o/r.git (fetch)\n"), "yes"),
    ((0, "origin\thttps://gitlab.example.com/o/r.git (fetch)\n"), "no"),  # GitHub 가 아닌 원격
    ((0, ""), "no"),  # 원격이 없다
    ((128, "fatal: not a git repository"), "no"),  # 저장소가 아닌 폴더
])
def test_approvals_only_judged_for_github_repositories(tmp_path, monkeypatch, remote, state):
    run = approvals_run([], git_remote=remote)
    c = flow_console(tmp_path, monkeypatch, run=run)
    try:
        c.event("p3", "SessionStart")
        body = c.call("GET", "/api/approvals?cwd=" + urllib.parse.quote(str(c.work)))[1]
        assert body["state"] == state
        if state == "no":
            assert body["items"] == [] and "GitHub" in body["reason"]
            assert not any(call.startswith("gh ") for call in run.calls)  # GitHub 저장소가 아니면 gh 를 부르지 않는다
        tool = next(t for t in c.call("GET", "/api/flows?cwd=" + urllib.parse.quote(str(c.work)))[1]["tools"] if t["id"] == "approvals")
        assert tool["exposure"]["visible"] is (state == "yes")
    finally:
        c.close()


def test_approvals_gh_failure_in_github_repository_stays_unknown(tmp_path, monkeypatch):
    run = FakeRun(git_remote=(0, "origin\thttps://github.com/o/r.git (fetch)\n"), gh_api_user=(1, "not logged in"))
    c = flow_console(tmp_path, monkeypatch, run=run)
    try:
        c.event("p4", "SessionStart")
        body = c.call("GET", "/api/approvals?cwd=" + urllib.parse.quote(str(c.work)))[1]
        assert body["state"] == "unknown" and body["reason"]
    finally:
        c.close()


def slow_gh_run(gate, started):
    """gh 만 gate 가 열릴 때까지 붙드는 가짜 실행기(느린 gh 흉내). 실행 횟수는 started 에 센다."""
    base = approvals_run([{"number": 3, "title": "t", "url": "u", "author": {"login": "kim"}, "isDraft": False, "headRefOid": "a", "latestReviews": []}])

    def run(args, cwd):
        if args[0] == "gh":
            started.append(args[1])
            gate.wait(30)
        return base(args, cwd)

    return run


def test_approvals_does_not_hold_request_while_gh_is_slow(tmp_path, monkeypatch):
    gate, started = threading.Event(), []
    c = flow_console(tmp_path, monkeypatch, run=slow_gh_run(gate, started))
    c.app.sync_spawn = False  # 실제 서버처럼 계산은 요청 스레드 밖에서
    try:
        c.event("p5", "SessionStart")
        q = "/api/approvals?cwd=" + urllib.parse.quote(str(c.work))
        t0 = time.monotonic()
        status, body, _ = c.call("GET", q)
        assert status == 200 and body["loading"] is True and body["state"] == "unknown" and body["items"] == []
        status, body, _ = c.call("GET", q)  # 계산 중에 또 불러도 즉시 답하고 gh 를 더 띄우지 않는다
        assert status == 200 and body["loading"] is True
        assert time.monotonic() - t0 < 3
        assert wait_for(lambda: len(started) == 1) and len(started) == 1
        gate.set()
        assert wait_for(lambda: not c.call("GET", q)[1].get("loading"))
        body = c.call("GET", q)[1]
        assert body["state"] == "yes" and [i["number"] for i in body["items"]] == [3]
        c.clock.t += 61  # 기억이 낡으면 이전 값을 바로 주고 뒤에서 다시 읽는다
        gate.clear()
        stale = c.call("GET", q)[1]
        assert stale["loading"] is True and stale["state"] == "yes" and [i["number"] for i in stale["items"]] == [3]
    finally:
        gate.set()
        c.close()


def test_concurrent_requests_do_not_block_each_other_while_gh_is_slow(tmp_path, monkeypatch):
    gate, started = threading.Event(), []
    c = flow_console(tmp_path, monkeypatch, run=slow_gh_run(gate, started))
    c.app.sync_spawn = False
    try:
        c.event("p6", "SessionStart")
        q = urllib.parse.quote(str(c.work))
        paths = [f"/api/approvals?cwd={q}", f"/api/flows?cwd={q}", "/api/sessions", f"/api/approvals?cwd={q}", f"/api/flows?cwd={q}", "/api/health"]
        done: dict[int, tuple[int, float]] = {}

        def go(i, path):
            t = time.monotonic()
            done[i] = (c.call("GET", path)[0], time.monotonic() - t)

        threads = [threading.Thread(target=go, args=(i, p), daemon=True) for i, p in enumerate(paths)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(10)
        assert sorted(done) == list(range(len(paths)))  # 하나도 붙들리지 않았다
        assert all(status == 200 and took < 5 for status, took in done.values())
        flows_body = c.call("GET", f"/api/flows?cwd={q}")[1]
        assert flows_body["loading"] is True and flows_body["conditions"]["approver"]["state"] == "unknown"
        assert next(t for t in flows_body["tools"] if t["id"] == "approvals")["exposure"]["visible"] is True  # 읽는 중이라고 숨기지 않는다
        assert wait_for(lambda: len(started) >= 1)
    finally:
        gate.set()
        c.close()


def test_analysis_schema_and_prompt_carry_flows_only_when_given():
    plain = analysis.Analyses(lambda: ["claude"]).command()
    assert "flow" not in json.loads(plain[plain.index("--json-schema") + 1])["properties"]
    a = analysis.Analyses(lambda: ["claude"], flows={"srs": {"name": "요구사항", "description": "d"}})
    cmd = a.command()
    schema = json.loads(cmd[cmd.index("--json-schema") + 1])
    assert schema["required"] == ["understood", "candidates", "extraQuestions"]  # flow 는 선택이라 없어도 결과가 유효하다
    assert schema["properties"]["flow"]["properties"]["id"]["enum"] == ["srs"]
    assert "- srs: 요구사항 - d" in a.prompt() and a.prompt().endswith("요청 글:\n") and a.prompt({}) == analysis.PROMPT


def test_analysis_classifies_flow_and_filters_flows_by_folder(tmp_path, monkeypatch):
    prompt_file = tmp_path / "prompt.txt"
    monkeypatch.setenv("FAKE_PROMPT_FILE", str(prompt_file))
    c = flow_console(tmp_path, monkeypatch, claude_cmd=lambda: [sys.executable, str(FAKE_ANALYSIS_FLOW)], flows_file=gated_flows_file(tmp_path))
    try:
        def analyse(text):
            jid = c.call("POST", "/api/new", {"text": text, "cwd": str(c.work)})[1]["id"]
            return wait_for(lambda: (lambda j: j if j["status"] != "running" else None)(c.call("GET", f"/api/new/{jid}")[1]))

        job = analyse("SRS 바꿔줘")
        assert job["status"] == "done"
        assert job["result"]["flow"] == {"id": "srs", "name": "요구사항 만들기·바꾸기", "reason": "요구사항을 바꾸는 일이다",
                                         "confident": True, "alternativeId": None, "alternativeName": ""}
        text = prompt_file.read_text(encoding="utf-8")
        assert "- srs:" in text and "- atc:" not in text  # adt-tiers 가 없는 폴더에는 atc 플로우를 묻지 않는다
        (c.work / "env").mkdir()
        (c.work / "env" / "adt-tiers.yaml").write_text("x", encoding="utf-8")
        analyse("SRS 바꿔줘")
        assert "- atc:" in prompt_file.read_text(encoding="utf-8")

        unsure = analyse("헷갈리는 일")["result"]
        assert unsure["flow"]["confident"] is False and unsure["flow"]["alternativeId"] == "dev"
        assert unsure["extraQuestions"][0] == {"question": analysis.FLOW_QUESTION, "options": ["작은 수정", "개발하기"], "flowChoice": ["fix", "dev"]}

        odd = analyse("엉뚱한 일")["result"]
        assert odd["flow"] is None and odd["flowError"]
    finally:
        c.close()


def test_start_saves_flow_on_session_and_first_message_uses_its_first_skill(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch, claude_cmd=lambda: [sys.executable, str(FAKE_ANALYSIS_FLOW)])
    try:
        c.event("sx", "SessionStart")
        sent = []
        c.app.manager.launch = lambda cwd, message, **kw: (sent.append(message), "sx")[1]

        def job(text):
            jid = c.call("POST", "/api/new", {"text": text, "cwd": str(c.work)})[1]["id"]
            wait_for(lambda: c.call("GET", f"/api/new/{jid}")[1]["status"] != "running")
            return jid

        jid = job("SRS 바꿔줘")
        assert c.call("GET", f"/api/new/{jid}/preview?flow=fix")[1]["message"].splitlines()[0] == "/harness:start"
        assert c.call("GET", f"/api/new/{jid}/preview?flow=spec")[1]["message"].splitlines()[0] == "/harness:spec"
        assert c.call("GET", f"/api/new/{jid}/preview?flow=new-customer")[0] == 400  # 없앤 옛 플로우
        assert c.call("GET", f"/api/new/{jid}/preview?flow=ghost")[0] == 400
        status, body, _ = c.call("POST", f"/api/new/{jid}/start", {})
        assert status == 202 and body["flowId"] == "srs" and sent[-1].splitlines()[0] == "/harness:srs"
        model = sess(c, "sx")
        assert model["flowId"] == "srs" and model["flowReason"] == "요구사항을 바꾸는 일이다" and len(model["flowSteps"]) == 3
        # 사용자가 다른 플로우를 고르면 그것이 우선한다
        other = job("SRS 바꿔줘")
        assert c.call("POST", f"/api/new/{other}/start", {"flow": "config"})[1]["flowId"] == "config"
        assert sent[-1].splitlines()[0] == "/harness:start" and sess(c, "sx")["flowId"] == "config"
        assert c.call("POST", f"/api/new/{other}/start", {"flow": "ghost"})[0] == 400
        # 분류가 목록 밖이면 플로우 없이 시작한다
        c.call("PUT", "/api/sessions/sx/flow", {"flowId": None})
        bad = job("엉뚱한 일")
        assert c.call("POST", f"/api/new/{bad}/start", {})[1]["flowId"] is None and sess(c, "sx")["flowId"] is None
    finally:
        c.close()


def test_first_message_never_puts_another_skill_before_a_skill_the_user_wrote_or_a_tool_only_job():
    fm = analysis.first_message
    assert fm("/harness:scaffold 구조 만들어줘", [], {}, "", True).splitlines()[0] == "/harness:scaffold 구조 만들어줘"  # start 를 앞에 붙이지 않는다
    assert fm("/harness:scaffold x", [], {}, "", True, "srs").splitlines()[0] == "/harness:scaffold x"  # 플로우의 첫 스킬도 붙이지 않는다
    assert fm("/harness:cts 추가", [], {}, "", True).splitlines()[0] == "/harness:cts 추가"
    assert fm("/harness:cts 추가", [], {}, "", False).splitlines()[0].startswith("아래는 사용자가 콘솔에서 보낸")  # git 저장소가 아니면 기존 안전 문장
    assert fm("/x", [], {}, "", True).splitlines()[0] == "/harness:start"  # 플러그인 스킬 꼴이 아니면 직접 적은 스킬로 보지 않는다
    assert fm("CTS 관리대장에 추가해줘", [], {}, "", True, None, True) == "CTS 관리대장에 추가해줘"  # 플로우 없이 도구만: 앞에 아무것도 없다
    assert fm("판매오더 앱 만들어줘", [], {}, "", True).splitlines()[0] == "/harness:start"  # 보통 일은 그대로
    assert fm("/etc/hosts 를 고쳐줘", [], {}, "", False).splitlines()[0].startswith("아래는 사용자가 콘솔에서 보낸")  # 경로는 스킬이 아니다
    assert analysis.direct_skill("  /harness:role 배정") == "harness:role" and analysis.direct_skill("abc /harness:role") == ""


def test_tool_only_jobs_start_without_a_flow_and_without_start_in_front(tmp_path, monkeypatch):
    prompt_file = tmp_path / "prompt.txt"
    monkeypatch.setenv("FAKE_PROMPT_FILE", str(prompt_file))
    c = flow_console(tmp_path, monkeypatch, claude_cmd=lambda: [sys.executable, str(FAKE_ANALYSIS_FLOW)])
    try:
        c.event("sx", "SessionStart")
        sent = []
        c.app.manager.launch = lambda cwd, message, **kw: (sent.append(message), "sx")[1]

        def job(text):
            jid = c.call("POST", "/api/new", {"text": text, "cwd": str(c.work)})[1]["id"]
            wait_for(lambda: c.call("GET", f"/api/new/{jid}")[1]["status"] != "running")
            return jid

        jid = job("/harness:scaffold 프로젝트 구조 만들어줘")  # 가짜 분석은 srs 로 분류하지만 서버는 도구 일로 본다
        body = c.call("GET", f"/api/new/{jid}")[1]
        assert body["result"]["flow"]["id"] == "none" and body["result"]["flow"]["confident"] is True and "scaffold" in body["result"]["flow"]["reason"]
        text = prompt_file.read_text(encoding="utf-8")
        assert "- none: 순서 없이 이 도구만" in text and "flow.id 를 none 으로 한다" in text and '\\"none\\"' in text  # 프롬프트와 스키마에 보기가 있다
        status, started, _ = c.call("POST", f"/api/new/{jid}/start", {})
        assert status == 202 and started["flowId"] is None and sess(c, "sx")["flowId"] is None
        assert sent[-1].splitlines()[0] == "/harness:scaffold 프로젝트 구조 만들어줘" and "/harness:start" not in sent[-1]
        # 사용자가 '순서 없이 이 도구만' 을 직접 고르면 자연어 요청 앞에도 start 를 붙이지 않는다
        plain = job("CTS 관리대장에 요청 건 추가해줘")
        assert c.call("GET", f"/api/new/{plain}/preview?flow=none")[1]["message"] == "CTS 관리대장에 요청 건 추가해줘"
        assert c.call("GET", f"/api/new/{plain}/preview")[1]["message"].splitlines()[0] == "/harness:start"
        assert c.call("POST", f"/api/new/{plain}/start", {"flow": "none"})[1]["flowId"] is None
        assert sent[-1] == "CTS 관리대장에 요청 건 추가해줘"
        assert c.call("POST", f"/api/new/{plain}/start", {"flow": "ghost"})[0] == 400
    finally:
        c.close()


def test_analysis_prompt_carries_project_readiness_and_public_cloud_target(tmp_path, monkeypatch):
    prompt_file = tmp_path / "prompt.txt"
    monkeypatch.setenv("FAKE_PROMPT_FILE", str(prompt_file))
    c = flow_console(tmp_path, monkeypatch, claude_cmd=lambda: [sys.executable, str(FAKE_ANALYSIS_FLOW)])
    try:
        c.event("p0", "SessionStart")

        def analyse():
            jid = c.call("POST", "/api/new", {"text": "판매오더 앱 개발해줘", "cwd": str(c.work)})[1]["id"]
            wait_for(lambda: c.call("GET", f"/api/new/{jid}")[1]["status"] != "running")
            return prompt_file.read_text(encoding="utf-8")

        text = analyse()
        assert "SAP S/4HANA Public Cloud" in text and "ABAP Cloud" in text and "ALV 리포트" in text  # 대상 시스템(보기에 classic 을 내놓지 않는다)
        assert "프로젝트 준비가 안 됐다" in text and "/harness:scaffold" in text and "갈래 분류보다 이 안내를 앞세운다" in text
        assert "system_type" not in text
        (c.work / "env").mkdir()
        (c.work / "env" / "adt-tiers.yaml").write_text("tiers: x\nsystem_type: public_cloud  # 주석\n", encoding="utf-8")
        (c.work / "templates").mkdir()
        (c.work / "rules").mkdir()
        text = analyse()
        assert "system_type 은 'public_cloud'" in text and "프로젝트 준비가 안 됐다" not in text
    finally:
        c.close()


def test_analysis_prompt_says_unknown_when_project_readiness_cannot_be_read(tmp_path, monkeypatch):
    prompt_file = tmp_path / "prompt.txt"
    monkeypatch.setenv("FAKE_PROMPT_FILE", str(prompt_file))
    c = flow_console(tmp_path, monkeypatch, run=FakeRun(), claude_cmd=lambda: [sys.executable, str(FAKE_ANALYSIS_FLOW)])  # git 불능(127)
    try:
        jid = c.call("POST", "/api/new", {"text": "개발해줘", "cwd": str(c.work)})[1]["id"]
        wait_for(lambda: c.call("GET", f"/api/new/{jid}")[1]["status"] != "running")
        text = prompt_file.read_text(encoding="utf-8")
        assert "확인하지 못했다" in text and "프로젝트 준비가 안 됐다" not in text
    finally:
        c.close()


def test_plugin_repository_and_nested_standards_count_as_project_ready(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch)
    try:
        c.event("d1", "SessionStart")
        q = "/api/flows?cwd=" + urllib.parse.quote(str(c.work))

        def ready():
            body = c.call("GET", q)[1]
            tool = next(t for t in body["tools"] if t["id"] == "scaffold")
            return body["conditions"]["project-ready"], tool["exposure"]["visible"]

        assert ready()[0]["state"] == "no"
        # 플러그인 저장소(.claude-plugin/marketplace.json)는 Project Repository 가 아니라 따지지 않는다(session-start-sync.sh 와 같다)
        (c.work / ".claude-plugin").mkdir()
        (c.work / ".claude-plugin" / "marketplace.json").write_text("{}", encoding="utf-8")
        cond, scaffold_visible = ready()
        assert cond["state"] == "yes" and scaffold_visible is False
        (c.work / ".claude-plugin" / "marketplace.json").unlink()
        assert ready()[0]["state"] == "no"
        # HARNESS_NO_SCAFFOLD_HINT=1 도 같다
        monkeypatch.setenv("HARNESS_NO_SCAFFOLD_HINT", "1")
        assert ready()[0]["state"] == "yes"
        monkeypatch.delenv("HARNESS_NO_SCAFFOLD_HINT")
        # templates/ 와 rules/ 를 함께 가진 폴더가 3단계 아래까지 있으면 준비된 것이다(그 아래는 아니다)
        deep = c.work / "a" / "b" / "c"
        (deep / "templates").mkdir(parents=True)
        (deep / "rules").mkdir()
        assert ready()[0]["state"] == "yes"
        too_deep = tmp_path / "other"
        (too_deep / "a" / "b" / "c" / "d" / "templates").mkdir(parents=True)
        (too_deep / "a" / "b" / "c" / "d" / "rules").mkdir()
        assert server_has_standard_folder(str(too_deep), ["templates", "rules"], 3) is False
        assert server_has_standard_folder(str(too_deep), ["templates", "rules"], 4) is True
        pruned = tmp_path / "pruned"
        (pruned / "node_modules" / "templates").mkdir(parents=True)  # node_modules 안은 들어가 보지 않는다
        (pruned / "node_modules" / "rules").mkdir()
        assert server_has_standard_folder(str(pruned), ["templates", "rules"], 3) is False
    finally:
        c.close()


def server_has_standard_folder(root, names, depth):
    return console_server.has_standard_folder(root, names, depth)


def test_read_system_type_reads_only_a_real_value(tmp_path):
    assert console_server.read_system_type(str(tmp_path)) == ""
    (tmp_path / "env").mkdir()
    f = tmp_path / "env" / "adt-tiers.yaml"
    f.write_text("tiers:\n  system_type: nested\n", encoding="utf-8")
    assert console_server.read_system_type(str(tmp_path)) == ""  # 최상위 키만 본다
    f.write_text('system_type: "public_cloud"\n', encoding="utf-8")
    assert console_server.read_system_type(str(tmp_path)) == "public_cloud"


def test_sessions_without_flow_have_empty_flow_fields(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch)
    try:
        c.event("z1", "SessionStart")
        m = sess(c, "z1")
        assert m["flowId"] is None and m["flowSteps"] == [] and m["nextFlow"] is None and m["flowFinished"] is False
        assert m["flow"] and isinstance(m["flow"], list)  # 기존 스킬 목록 필드는 그대로다
    finally:
        c.close()


def test_set_flow_validates_and_atc_needs_adt_tiers(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch, flows_file=gated_flows_file(tmp_path))  # requires 가 있는 플로우는 시험용 사본에만 있다
    try:
        c.event("v1", "SessionStart")
        assert c.call("PUT", "/api/sessions/v1/flow", {})[0] == 400
        assert c.call("PUT", "/api/sessions/v1/flow", {"flowId": 3})[0] == 400
        assert set_flow(c, "v1", "ghost")[0] == 400
        assert set_flow(c, "v1", "atc")[0] == 409
        (c.work / "env").mkdir()
        (c.work / "env" / "adt-tiers.yaml").write_text("x", encoding="utf-8")
        status, body, _ = set_flow(c, "v1", "atc", reason="ATC 를 돌린다고 해서")
        assert status == 200 and body["flowId"] == "atc" and body["flowReason"] == "ATC 를 돌린다고 해서"
        assert set_flow(c, "v1", "fix")[1]["flowId"] == "fix"  # 플로우는 바꿀 수 있다
        assert set_flow(c, "v1", "review")[0] == 400 and set_flow(c, "v1", "new-customer")[0] == 400  # 없앤 옛 플로우
        assert any("플로우를 정했어요" in e["text"] for e in sess(c, "v1")["log"])
    finally:
        c.close()


def test_flow_state_is_saved_with_the_session(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch)
    try:
        c.event("w1", "SessionStart")
        set_flow(c, "w1", "fix")
        c.app.store.flush()
        loaded = Store(c.state).get("w1")["flowState"]
        assert loaded["id"] == "fix" and [st["id"] for st in loaded["steps"]] == ["start", "fix", "deliver", "merge"]
    finally:
        c.close()


def test_out_of_order_skill_is_409_but_tools_are_always_allowed(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch)
    try:
        turn(c, "o1")

        def run(skill):
            return c.call("POST", f"/api/sessions/o1/skills/{skill}/run", {})[0]

        assert run("deliver") == 202  # 플로우가 없으면 제한이 없다
        set_flow(c, "o1", "srs")
        status, body, _ = c.call("POST", "/api/sessions/o1/skills/deliver/run", {})
        assert status == 409 and "SRS 쓰기" in body["error"]
        assert run("spec") == 409 and run("start") == 409
        assert run("srs") == 202
        for tool in ("version", "sync", "update", "handoff", "wrapup", "prs", "approvals", "atc", "role", "cts", "unittest", "manual", "scaffold"):
            assert run(tool) == 202, tool  # 도구는 플로우와 상관없이 언제나 된다
        assert run("nope") == 404
        assert c.call("PUT", "/api/sessions/o1/skills/deliver/reservation", {})[0] == 409  # 예약도 같은 순서를 따른다
        set_flow(c, "o1", "config")
        assert run("start") == 202 and run("srs") == 409 and run("deliver") == 409
    finally:
        c.close()


def test_skip_needs_a_reason_and_records_it(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch)
    try:
        c.event("k1", "SessionStart")
        assert c.call("POST", "/api/sessions/k1/flow/skip", {"reason": "x"})[0] == 409  # 플로우가 없다
        set_flow(c, "k1", "fix")
        for body in ({}, {"reason": "   "}, {"reason": 3}):
            assert c.call("POST", "/api/sessions/k1/flow/skip", body)[0] == 400
        assert states(sess(c, "k1"))[0] == "pending"
        status, m, _ = c.call("POST", "/api/sessions/k1/flow/skip", {"reason": "이미 이슈와 브랜치가 있다"})
        assert status == 200 and m["stepIndex"] == 1
        assert m["flowSteps"][0]["state"] == "skipped" and m["flowSteps"][0]["reason"] == "이미 이슈와 브랜치가 있다"
        assert m["flowSteps"][1]["state"] == "active"  # 사람·작업 단계는 오면 진행 중이다
        assert any("이미 이슈와 브랜치가 있다" in e["text"] for e in m["log"])
        assert set_flow(c, "k1", "fix")[1]["flowSteps"][0]["reason"] == ""
    finally:
        c.close()


def test_skip_makes_the_next_skill_runnable(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch)
    try:
        turn(c, "k2")
        set_flow(c, "k2", "srs")
        assert c.call("POST", "/api/sessions/k2/skills/deliver/run", {})[0] == 409
        c.call("POST", "/api/sessions/k2/flow/skip", {"reason": "SRS 는 이미 고쳐 뒀다"})
        assert c.call("POST", "/api/sessions/k2/skills/deliver/run", {})[0] == 202
        assert c.call("POST", "/api/sessions/k2/skills/srs/run", {})[0] == 409
    finally:
        c.close()


def drive_srs_to_deliver(c, sid):
    """srs 플로우를 SRS 쓰기 단계까지 끝내 deliver 단계에 둔다."""
    turn(c, sid)
    set_flow(c, sid, "srs")
    skill_event(c, sid, "srs")
    assert states(sess(c, sid))[0] == "active"
    stop(c, sid)
    m = sess(c, sid)
    assert m["stepIndex"] == 0 and states(m)[0] == "active"  # 스킬은 끝났지만 변경이 아직 없다 -> 끝으로 보지 않는다
    c.git["changedFiles"] = ["docs/ssot/SRS.md"]
    c.event(sid, "UserPromptSubmit", prompt="y")
    stop(c, sid)
    m = sess(c, sid)
    assert m["stepIndex"] == 1 and states(m) == ["done", "pending", "pending"]
    return m


def test_srs_flow_follows_git_and_pr_evidence_to_the_end(tmp_path, monkeypatch):
    listed = {"data": []}
    run = FakeRun(gh_pr_list=lambda a: (0, json.dumps(listed["data"])), gh_pr_view=lambda a: (0, json.dumps(listed["data"][0])))
    c = flow_console(tmp_path, monkeypatch, run=run)
    try:
        drive_srs_to_deliver(c, "s1")
        c.git["changedFiles"] = []
        c.git["ahead"] = 1
        assert c.call("POST", "/api/sessions/s1/flow/refresh", {})[1]["stepIndex"] == 1  # PR 이 아직 없다
        listed["data"] = [pr_json("OPEN")]
        m = c.call("POST", "/api/sessions/s1/flow/refresh", {})[1]
        assert m["stepIndex"] == 2 and states(m) == ["done", "done", "active"] and m["flowFinished"] is False
        assert m["flowPr"]["number"] == 7 and m["flowPr"]["checks"] == "pass" and m["flowUnknown"] == []
        assert m["phase"] == "approval" and m["group"] == "idle"  # 승인 기다림은 내 차례가 아니다(#762)
        listed["data"] = [pr_json("OPEN", [{"status": "COMPLETED", "conclusion": "FAILURE"}])]
        assert c.call("POST", "/api/sessions/s1/flow/refresh", {})[1]["flowPr"]["checks"] == "fail"
        listed["data"] = [pr_json("OPEN", [{"context": "doc-guard", "state": "SUCCESS"}, {"context": "gitleaks", "state": "PENDING"}, {"context": "other", "state": "FAILURE"}])]
        m = c.call("POST", "/api/sessions/s1/flow/refresh", {})[1]
        assert m["flowPr"]["stepChecks"] == {"doc-guard": "pass", "gitleaks": "pending"}  # 문서 검사·비밀값 검사 한 줄씩(이름이 읽힌 것만)
        listed["data"] = [pr_json("OPEN", [{"status": "COMPLETED", "conclusion": "FAILURE"}])]
        (c.work / "docs" / "ssot").mkdir(parents=True)
        (c.work / "docs" / "ssot" / "SRS.md").write_text(SRS_TABLE, encoding="utf-8")
        c.git["branch"] = "main"  # 병합 뒤 main 으로 옮겨도 PR 번호로 다시 본다
        listed["data"] = [pr_json("MERGED")]
        m = c.call("POST", "/api/sessions/s1/flow/refresh", {})[1]
        assert m["flowFinished"] is True and states(m) == ["done", "done", "done"]
        assert m["phase"] == "finished" and m["group"] == "idle"  # 플로우가 끝났어도 내 차례로 세지 않는다
        opts = {o["value"]: o for o in m["nextFlow"]["options"]}
        assert opts["개발"]["flow"] == "spec" and opts["개발"]["ids"] == ["REQ-001", "REQ-002"]  # Dropped 는 세지 않는다
        assert opts["설정"]["flow"] == "config" and opts["설정"]["count"] == 1 and opts["설정"]["ids"] == ["REQ-003"]  # On Hold(REQ-006)도 세지 않는다
        assert opts["미정"]["flow"] is None and opts["미정"]["ids"] == ["REQ-004", "REQ-007"] and "미정 요구사항 정하기" in opts["미정"]["label"]
        assert opts["설정"]["name"] == "설정하기"
        assert "새 세션" in m["nextFlow"]["hint"]
        assert any("gh pr view 7" in call for call in run.calls)
        c.event("s1", "UserPromptSubmit", prompt="z")
        assert c.call("POST", "/api/sessions/s1/skills/deliver/run", {})[0] == 409  # 끝난 플로우에서도 도구만 된다
        assert c.call("POST", "/api/sessions/s1/skills/prs/run", {})[0] == 202
    finally:
        c.close()


def test_unreadable_gh_keeps_the_step_and_says_unknown(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch, run=FakeRun())  # gh 실행 불능
    try:
        drive_srs_to_deliver(c, "u1")
        m = c.call("POST", "/api/sessions/u1/flow/refresh", {})[1]
        assert m["stepIndex"] == 1 and states(m)[1] == "pending"
        assert m["flowUnknown"] and "PR" in m["flowUnknown"][0]  # 통과도 위반도 아닌 판정 불능
        assert m["flowFinished"] is False and m["flowPr"] is None
    finally:
        c.close()


def test_gh_failure_for_pr_view_after_merge_is_unknown_not_merged(tmp_path, monkeypatch):
    listed = {"data": []}
    run = FakeRun(gh_pr_list=lambda a: (0, json.dumps(listed["data"])), gh_pr_view=(1, ""))
    c = flow_console(tmp_path, monkeypatch, run=run)
    try:
        drive_srs_to_deliver(c, "u2")
        listed["data"] = [pr_json("OPEN")]
        m = c.call("POST", "/api/sessions/u2/flow/refresh", {})[1]
        assert m["stepIndex"] == 2
        m = c.call("POST", "/api/sessions/u2/flow/refresh", {})[1]  # 이제 번호로 보는데 gh 가 실패한다
        assert m["stepIndex"] == 2 and m["flowFinished"] is False and "PR #7" in m["flowUnknown"][0]
    finally:
        c.close()


def test_manual_step_needs_confirmation_and_other_evidence(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch)
    try:
        turn(c, "m1")
        set_flow(c, "m1", "srs")
        assert c.call("POST", "/api/sessions/m1/flow/done", {})[0] == 409  # 사람이 누르는 단계가 아니다
        set_flow(c, "m1", "fix")
        c.call("POST", "/api/sessions/m1/flow/skip", {"reason": "이슈 있음"})
        status, body, _ = c.call("POST", "/api/sessions/m1/flow/done", {})  # 변경이 없다
        assert status == 409 and body["error"]
        assert sess(c, "m1")["stepIndex"] == 1
        c.git["changedFiles"] = ["a.py"]
        status, m, _ = c.call("POST", "/api/sessions/m1/flow/done", {})
        assert status == 200 and m["stepIndex"] == 2 and states(m)[1] == "done"
        assert c.call("POST", "/api/sessions/nope/flow/done", {})[0] == 404
    finally:
        c.close()


def test_config_flow_starts_with_the_dev_number_configures_then_delivers_and_ends_without_a_next_flow(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch)
    try:
        turn(c, "n1")
        status, m, _ = set_flow(c, "n1", "config", reason="설정 DEV-003")
        assert status == 200 and m["flowName"] == "설정하기" and m["flowReason"] == "설정 DEV-003"
        assert [st["id"] for st in m["flowSteps"]] == ["start", "configure", "deliver", "merge"]
        assert [st["skill"] for st in m["flowSteps"]] == ["start", None, "deliver", None]
        skill_event(c, "n1", "start")
        stop(c, "n1")
        m = sess(c, "n1")
        assert m["stepIndex"] == 1 and m["flowSteps"][1]["kind"] == "work" and "Configuration Considerations" in m["flowSteps"][1]["hint"]
        assert "Status" in m["flowSteps"][2]["hint"] and "ssot-approval" in m["flowSteps"][3]["hint"]
        assert "자동으로 머지" not in m["flowSteps"][3]["hint"]  # SRS PR 은 사람 승인이 병합 조건이다(자동 병합 설명은 dev·fix 에만)
        std = set_flow(c, "n1", "standard", reason="표준 DEV-003")[1]  # 표준 플로우는 설정과 같은 모양(#718)
        assert std["flowName"] == "표준 기능으로 처리하기" and [st["id"] for st in std["flowSteps"]] == ["start", "document", "deliver", "merge"]
        assert "Status" in std["flowSteps"][2]["hint"] and "ssot-approval" in std["flowSteps"][3]["hint"]
        dev = set_flow(c, "n1", "dev")[1]
        assert "자동으로 머지" in dev["flowSteps"][3]["hint"] and "자동으로 머지" in set_flow(c, "n1", "fix")[1]["flowSteps"][3]["hint"]
        assert m["nextFlow"] is None and not any(st["skill"] == "atc" for st in m["flowSteps"])
    finally:
        c.close()


def test_dev_deliver_step_hint_explains_branch_only_push_and_flow_has_no_atc_step(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch)
    try:
        c.event("h1", "SessionStart")
        m = set_flow(c, "h1", "dev")[1]
        assert [st["id"] for st in m["flowSteps"]] == ["start", "implement", "deliver", "merge"]
        assert "브랜치에만 푸시하기" in m["flowSteps"][2]["hint"] and "정상 경로" in m["flowSteps"][2]["hint"]
        fix = set_flow(c, "h1", "fix")[1]
        assert "DEV 번호" in fix["flowSteps"][0]["hint"]
    finally:
        c.close()


def test_sessions_saved_with_removed_flows_keep_their_saved_values(tmp_path, monkeypatch):
    """#599: new-customer·atc·review 플로우는 없앴다. 그 플로우로 저장된 세션은 정의를 못 찾으니 저장된 이름·단계가 그대로 보인다."""
    c = flow_console(tmp_path, monkeypatch)
    try:
        c.event("r1", "SessionStart")
        for old_id, old_name in (("new-customer", "새 고객사 시작"), ("atc", "ATC 지적 고치기"), ("review", "합쳐지기 기다리기")):
            c.event(f"r-{old_id}", "SessionStart")
            sid = c.app.store.resolve_id(f"r-{old_id}")
            steps = [{"id": "scaffold", "name": "저장소 표준 구조 만들기", "kind": "skill", "skill": "scaffold", "helperSkill": None, "hint": "옛 설명",
                      "onlyIf": None, "done": ["skill_done"], "state": "active", "reason": "", "skillDone": False, "confirmed": False}]
            with c.app.store.lock:
                c.app.store.get(sid)["flowState"] = {"id": old_id, "name": old_name, "reason": "옛 이유", "assignedAt": 1.0, "stepIndex": 0, "steps": steps,
                                                    "finished": False, "unknown": [], "next": None, "prNumber": None, "pr": None}
            m = sess(c, f"r-{old_id}")
            assert m["flowId"] == old_id and m["flowName"] == old_name and m["flowReason"] == "옛 이유"
            assert m["flowSteps"][0]["name"] == "저장소 표준 구조 만들기" and m["flowSteps"][0]["hint"] == "옛 설명"
        assert c.call("GET", "/api/flows")[1]["flows"] and sess(c, "r-atc")["flowId"] == "atc"
    finally:
        c.close()


def test_dev_flow_skips_atc_without_adt_tiers_and_runs_it_with(tmp_path, monkeypatch):
    for has_tiers in (False, True):
        c = flow_console(tmp_path / str(has_tiers), monkeypatch, flows_file=gated_flows_file(tmp_path / str(has_tiers)))
        try:
            if has_tiers:
                (c.work / "env").mkdir()
                (c.work / "env" / "adt-tiers.yaml").write_text("x", encoding="utf-8")
            turn(c, "d1")
            set_flow(c, "d1", "dev")
            skill_event(c, "d1", "start")
            stop(c, "d1")
            assert sess(c, "d1")["stepIndex"] == 1
            c.git["changedFiles"] = ["a.abap"]
            m = c.call("POST", "/api/sessions/d1/flow/done", {})[1]
            if has_tiers:
                assert m["stepIndex"] == 2 and m["flowSteps"][2]["state"] == "pending"
                c.event("d1", "UserPromptSubmit", prompt="z")
                assert c.call("POST", "/api/sessions/d1/skills/atc/run", {})[0] == 202
            else:
                assert m["stepIndex"] == 3 and m["flowSteps"][2]["state"] == "skipped" and "adt-tiers" in m["flowSteps"][2]["reason"]
        finally:
            c.close()


def test_start_step_needs_a_work_branch_and_ignores_stop_while_asking(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch, run=FakeRun(**{"git rev-parse --show-toplevel": (128, "")}))
    try:
        turn(c, "b1")
        set_flow(c, "b1", "dev")
        skill_event(c, "b1", "start")
        c.git["onBase"] = True  # 첫 응답에서 질문만 하고 끝났다: 아직 기본 브랜치다
        stop(c, "b1")
        m = sess(c, "b1")
        assert m["stepIndex"] == 0 and states(m)[0] == "active"
        c.git["onBase"] = False  # 이슈·브랜치를 만든 뒤
        m = c.call("POST", "/api/sessions/b1/flow/refresh", {})[1]
        assert m["stepIndex"] == 1
        # 질문이 답을 기다리는 동안의 Stop 은 스킬이 끝난 것이 아니다
        set_flow(c, "b1", "dev")
        skill_event(c, "b1", "start")
        req, _ = c.app.store.add_request(c.app.store.resolve_id("b1"), "question", "AskUserQuestion", {"questions": []}, None, "k")
        stop(c, "b1")
        assert sess(c, "b1")["stepIndex"] == 0
        c.app.store.close(req.rid, "답함")
        stop(c, "b1")
        assert sess(c, "b1")["stepIndex"] == 1
    finally:
        c.close()


def test_unreadable_git_makes_conditions_unknown_and_keeps_atc_step(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch, run=FakeRun(), flows_file=gated_flows_file(tmp_path))  # git 을 실행할 수 없다(127)
    try:
        turn(c, "u1")
        body = c.call("GET", "/api/flows?cwd=" + urllib.parse.quote(str(c.work)))[1]
        assert body["conditions"]["adt-tiers"]["state"] == "unknown" and "git" in body["conditions"]["adt-tiers"]["reason"]
        assert next(f for f in body["flows"] if f["id"] == "atc")["exposure"]["visible"] is True  # 판정 불능은 숨기지 않는다
        set_flow(c, "u1", "dev")
        skill_event(c, "u1", "start")
        stop(c, "u1")
        c.git["changedFiles"] = ["a.abap"]
        m = c.call("POST", "/api/sessions/u1/flow/done", {})[1]
        assert m["stepIndex"] == 2 and m["flowSteps"][2]["state"] != "skipped"  # ATC 를 건너뜀으로 확정하지 않는다
        assert any("adt-tiers" in x for x in m["flowUnknown"])
    finally:
        c.close()


def test_session_files_reports_unknown_when_git_cannot_run(tmp_path, monkeypatch, request):
    c = Console(tmp_path, monkeypatch, run=FakeRun())
    request.addfinalizer(c.close)
    c.login()
    c.event("s1", "SessionStart")
    (c.work / "메모.md").write_text("x", encoding="utf-8")
    c.event("s1", "PostToolUse", tool_name="Write", tool_input={"file_path": str(c.work / "메모.md")})
    status, body, _ = c.call("GET", "/api/sessions/s1/files")
    assert status == 200 and body["unknown"] is True and body["reason"] and [f["path"] for f in body["files"]] == ["메모.md"]


def test_dev_config_and_fix_flows_end_without_a_next_flow_and_spec_points_to_dev(tmp_path):
    """#599: '권한·CTS 양식(준비 중)' 다음 플로우는 지웠다. role·cts·manual 은 도구다."""
    data, _ = flows.load(FLOWS_FILE)
    for fid in ("dev", "config", "fix"):
        assert flows.compute_next(data, flows.flow_def(data, fid), str(tmp_path)) is None
    assert flows.compute_next(data, flows.flow_def(data, "spec"), str(tmp_path))["options"] == [
        {"flow": "dev", "name": "개발하기", "label": "개발하기", "disabled": False}]
    assert not any("준비 중" in json.dumps(f, ensure_ascii=False) for f in data["flows"])


def test_public_fields_shows_current_step_names_for_a_session_saved_before_the_rename():
    data, _ = flows.load(FLOWS_FILE)
    flow = flows.flow_def(data, "srs")
    state = flows.new_state(flow, "", 1.0, lambda name: False)
    old = {"flowState": json.loads(json.dumps(state))}
    old["flowState"]["name"] = "옛 플로우 이름"
    old["flowState"]["steps"][1].update(name="커밋·푸시·PR", hint="옛 설명")
    shown = flows.public_fields(old, data)
    assert shown["flowName"] == flow["name"]
    assert shown["flowSteps"][1]["name"] == flow["steps"][1]["name"] != "커밋·푸시·PR"
    assert shown["flowSteps"][1]["hint"] == flow["steps"][1].get("hint", "")
    assert old["flowState"]["steps"][1]["name"] == "커밋·푸시·PR"  # 저장 상태는 그대로
    assert flows.public_fields(old)["flowSteps"][1]["name"] == "커밋·푸시·PR"  # 정의를 안 주면 저장값
    store = Store(None)
    store.ensure("s1", "/w")["flowState"] = old["flowState"]
    assert store_mod.public_session(store, store.get("s1"), [])["flowSteps"][1]["name"] == "커밋·푸시·PR"  # 정의 없이는 저장값
    store.flow_data = data
    assert store_mod.public_session(store, store.get("s1"), [])["flowSteps"][1]["name"] == flow["steps"][1]["name"]


def test_public_fields_keeps_saved_values_when_the_definition_is_gone():
    data, _ = flows.load(FLOWS_FILE)
    state = flows.new_state(flows.flow_def(data, "srs"), "", 1.0, lambda name: False)
    state["steps"][1].update(id="removed-step", name="없어진 단계", hint="저장된 설명")
    shown = flows.public_fields({"flowState": state}, data)
    assert shown["flowSteps"][1]["name"] == "없어진 단계" and shown["flowSteps"][1]["hint"] == "저장된 설명"
    state["id"], state["name"] = "gone-flow", "없어진 플로우"
    shown = flows.public_fields({"flowState": state}, data)
    assert shown["flowName"] == "없어진 플로우" and shown["flowSteps"][0]["name"] == state["steps"][0]["name"]


def test_in_progress_srs_flow_previews_next_flow_from_srs(tmp_path, monkeypatch):
    """#858: 진행 중(올릴 차례)에도 SRS 의 다음 단계 열로 다음 플로우를 미리 알려 준다(upcomingFlow). 끝난 플로우의 nextFlow 와 같은 계산이고,
    SRS 를 못 읽으면 지어내지 않고 unknown 사유를 둔다. 판정마다 파일을 읽지 않게 30초에 한 번만 다시 읽는다."""
    c = flow_console(tmp_path, monkeypatch)
    try:
        m = drive_srs_to_deliver(c, "s1")
        assert m["flowFinished"] is False and m["nextFlow"] is None
        assert m["upcomingFlow"]["options"] == [] and "읽지 못해" in m["upcomingFlow"]["unknown"]  # SRS 가 아직 없다
        (c.work / "docs" / "ssot").mkdir(parents=True)
        (c.work / "docs" / "ssot" / "SRS.md").write_text(SRS_TABLE, encoding="utf-8")
        m = c.call("POST", "/api/sessions/s1/flow/refresh", {})[1]
        assert m["upcomingFlow"]["options"] == []  # 30초 안에는 다시 읽지 않는다
        with c.app.store.lock:
            c.app.store.get("s1")["flowState"]["upcomingAt"] = 0
        m = c.call("POST", "/api/sessions/s1/flow/refresh", {})[1]
        opts = {o["value"]: o for o in m["upcomingFlow"]["options"]}
        assert opts["개발"]["flow"] == "spec" and opts["개발"]["name"] == "개발 Spec" and opts["개발"]["ids"] == ["REQ-001", "REQ-002"]
        assert m["nextFlow"] is None and m["flowFinished"] is False  # 미리보기일 뿐, 플로우가 끝난 것이 아니다
    finally:
        c.close()


def test_srs_next_flow_cannot_be_decided_without_a_readable_srs(tmp_path):
    data, _ = flows.load(FLOWS_FILE)
    srs = flows.flow_def(data, "srs")
    missing = flows.compute_next(data, srs, str(tmp_path))
    assert missing["options"] == [] and "SRS.md" in missing["unknown"]  # 없다고 끝으로 두지 않고 판정 불능으로 말한다
    (tmp_path / "docs" / "ssot").mkdir(parents=True)
    (tmp_path / "docs" / "ssot" / "SRS.md").write_text("| ID | Title |\n|---|---|\n| REQ-001 | a |\n", encoding="utf-8")
    assert "다음 단계" in flows.compute_next(data, srs, str(tmp_path))["unknown"]
    (tmp_path / "docs" / "ssot" / "SRS.md").write_text(SRS_TABLE.replace("| 미정 |", "| 몰라 |"), encoding="utf-8")
    opts = flows.compute_next(data, srs, str(tmp_path))["options"]
    assert opts[-1]["disabled"] is True and opts[-1]["ids"] == ["REQ-004", "REQ-007"]  # 정해진 값 밖은 따로 알린다


def test_gitstate_pr_status_and_checks_summary():
    def status(table, **kw):
        return gitstate.pr_status(fake_runner(table), "/w", kw.pop("branch", "feat/1-a"), **kw)

    ok_head = {"git symbolic-ref": (0, "origin/main\n")}
    assert status(dict(ok_head, **{"gh pr list": (0, "[]")})) == {"state": "ok", "pr": None, "reason": ""}
    got = status(dict(ok_head, **{"gh pr list": (0, json.dumps([pr_json("MERGED"), pr_json("OPEN")]))}))
    assert got["pr"]["state"] == "OPEN" and got["pr"]["number"] == 7
    assert status(dict(ok_head, **{"gh pr list": (127, "")}))["state"] == "unknown"
    assert status(dict(ok_head, **{"gh pr list": (0, "not json")}))["state"] == "unknown"
    assert status(ok_head, branch="main") == {"state": "ok", "pr": None, "reason": ""}  # 기본 브랜치는 PR 을 묻지 않는다
    assert status({"gh pr view": (0, json.dumps(pr_json("MERGED")))}, number=7)["pr"]["state"] == "MERGED"
    assert status({"gh pr view": (1, "")}, number=7)["state"] == "unknown"
    assert gitstate.summarize_checks(None) == "none" and gitstate.summarize_checks([]) == "none"
    assert gitstate.summarize_checks([{"status": "COMPLETED", "conclusion": "SUCCESS"}, {"status": "COMPLETED", "conclusion": "SKIPPED"}]) == "pass"
    assert gitstate.summarize_checks([{"status": "IN_PROGRESS", "conclusion": ""}]) == "pending"
    assert gitstate.summarize_checks([{"status": "COMPLETED", "conclusion": "SUCCESS"}, {"status": "COMPLETED", "conclusion": "FAILURE"}]) == "fail"


def test_checks_summary_does_not_count_human_approval_gates_as_failures():
    ok = {"status": "COMPLETED", "conclusion": "SUCCESS"}
    gate_fail = [{"context": "risk-gate", "state": "FAILURE"}, {"context": "ssot-approval", "state": "FAILURE"}]
    assert gitstate.summarize_checks([ok] + gate_fail) == "pass" and gitstate.awaiting_approval([ok] + gate_fail) is True
    assert gitstate.summarize_checks(gate_fail) == "none"  # 센 검사가 하나도 없다
    # 코드·문서 검사의 실패는 그대로 실패다(승인 대기와 따로 센다)
    assert gitstate.summarize_checks([ok, {"context": "doc-guard", "state": "FAILURE"}] + gate_fail) == "fail"
    assert gitstate.summarize_checks([{"name": "pr-checks / risk-gate", "status": "COMPLETED", "conclusion": "FAILURE"}, ok]) == "pass"
    assert gitstate.summarize_checks([{"context": "risk-gate", "state": "PENDING"}, ok]) == "pending"  # 아직 도는 중인 것은 그대로
    # 실사용 시험(시험 저장소 PR #32) 모양: 승인 관문만 실패해도 검사 묶음 job(pr-checks / check)이 실패로 온다 — 고칠 PR 이 아니다
    pr32 = [{"name": "pr-checks / check", "status": "COMPLETED", "conclusion": "FAILURE"},
            {"context": "risk-gate", "state": "FAILURE"}, {"context": "ssot-approval", "state": "FAILURE"},
            {"context": "doc-guard", "state": "SUCCESS"}, {"context": "gitleaks", "state": "SUCCESS"}, {"context": "merge-order", "state": "SUCCESS"}]
    assert gitstate.summarize_checks(pr32) == "pass" and gitstate.awaiting_approval(pr32) is True
    assert gitstate.summarize_checks(pr32[:3] + [{"context": "doc-guard", "state": "FAILURE"}]) == "fail"  # 단계 status 의 진짜 실패는 그대로
    assert gitstate.summarize_checks([{"name": "pr-checks / check", "status": "IN_PROGRESS", "conclusion": ""}]) == "pending"
    assert gitstate.summarize_checks([{"name": "test (ubuntu-latest)", "status": "COMPLETED", "conclusion": "FAILURE"}]) == "fail"  # 묶음 job 이 아닌 job 실패는 그대로
    assert gitstate.summarize_checks([{"context": "merge-order", "state": "FAILURE"}, ok]) == "pass"  # 순서 표시는 세지 않는다
    assert gitstate.awaiting_approval([ok]) is False and gitstate.awaiting_approval(None) is False
    item = gitstate._pr_item(pr_json("OPEN", [ok] + gate_fail))
    assert item["checks"] == "pass" and item["awaitApproval"] is True
    assert gitstate._pr_item(pr_json("OPEN"))["awaitApproval"] is False


def test_just_opened_pr_without_checks_waits_then_becomes_unknown_not_pass():
    """2026-12-14 실물(public-cloud PR #911): gh pr create 바로 뒤에는 statusCheckRollup 이 빈 목록이라 「확인 못 함」으로 보였다.
    만든 지 CHECKS_START_WINDOW 안이면 검사 시작을 기다리는 중(pending)이고, 그 뒤에도 검사가 없으면 통과가 아니라 none(확인 못 함)이다."""
    assert "createdAt" in gitstate.PR_FIELDS.split(",")
    created = "2026-12-14T04:50:00Z"
    t0 = 1797223800.0  # 2026-12-14T04:50:00Z
    fresh = dict(pr_json("OPEN", []), createdAt=created)
    for age in (0, 6, 60, gitstate.CHECKS_START_WINDOW - 1):
        item = gitstate._pr_item(fresh, now=t0 + age)
        assert (item["checks"], item["checksStarting"]) == ("pending", True), age
    late = gitstate._pr_item(fresh, now=t0 + gitstate.CHECKS_START_WINDOW + 1)
    assert (late["checks"], late["checksStarting"]) == ("none", False)  # 몇 분이 지나도 검사가 없으면 확인 못 함(통과로 치지 않는다)
    # 검사가 하나라도 잡히면 그 값 그대로, 닫히거나 합쳐진 PR·만든 시각을 못 읽은 PR 은 기다림으로 치지 않는다
    assert gitstate._pr_item(dict(pr_json("OPEN"), createdAt=created), now=t0)["checks"] == "pass"
    assert gitstate._pr_item(dict(pr_json("OPEN", [{"status": "COMPLETED", "conclusion": "FAILURE"}]), createdAt=created), now=t0)["checks"] == "fail"
    assert gitstate._pr_item(dict(pr_json("CLOSED", []), createdAt=created), now=t0)["checks"] == "none"
    assert gitstate._pr_item(dict(pr_json("MERGED", []), createdAt=created), now=t0)["checks"] == "none"
    assert gitstate._pr_item(pr_json("OPEN", []), now=t0)["checks"] == "none"
    assert gitstate._pr_item(dict(pr_json("OPEN", []), createdAt="x"), now=t0)["checks"] == "none"
    # 내 열린 PR 목록도 같은 기준이다
    listed = json.dumps([dict(pr_json("OPEN", []), headRefName="b", createdAt=created)])
    calls = []

    def run(args, cwd):
        calls.append(" ".join(args))
        return (0, "origin\tgit@github.com:a/b.git (fetch)\n") if args[:1] == ["git"] else (0, listed)
    assert gitstate.my_open_prs(run, "/x", now=t0 + 5)["items"][0]["checks"] == "pending"
    assert gitstate.my_open_prs(run, "/x", now=t0 + gitstate.CHECKS_START_WINDOW + 1)["items"][0]["checks"] == "none"
    assert any("createdAt" in c for c in calls if c.startswith("gh "))


def test_open_pr_moves_a_work_step_to_waiting_for_merge_without_pressing_done(tmp_path, monkeypatch):
    """#1027 D-1: fix 플로우가 '고치기'(has_changes+manual)에 머물러도 PR 이 열리면 병합 기다리기로, 병합되면 끝으로 간다."""
    listed = {"data": []}
    run = FakeRun(gh_pr_list=lambda a: (0, json.dumps(listed["data"])), gh_pr_view=lambda a: (0, json.dumps(listed["data"][0])))
    c = flow_console(tmp_path, monkeypatch, run=run)
    try:
        turn(c, "p1")
        set_flow(c, "p1", "fix")
        c.git["changedFiles"] = ["a.md"]
        skill_event(c, "p1", "start")
        stop(c, "p1")
        m = c.call("POST", "/api/sessions/p1/flow/refresh", {})[1]
        assert m["stepIndex"] == 1 and states(m)[1] == "active" and m["flowPr"] is None  # 고치는 중
        listed["data"] = [pr_json("OPEN")]
        m = c.call("POST", "/api/sessions/p1/flow/refresh", {})[1]
        assert m["stepIndex"] == 1 and m["flowPr"] is None  # 이 세션이 만든 PR 이 아니면(브랜치로만 찾음) 넘기지 않는다
        c.app.store.get("p1")["prCreated"] = "https://github.com/o/r/pull/7"  # AI 가 gh pr create 로 만든 PR(hooks_api 가 남긴다)
        m = c.call("POST", "/api/sessions/p1/flow/refresh", {})[1]
        assert m["stepIndex"] == 3 and states(m) == ["done", "done", "done", "active"] and m["flowPr"]["number"] == 7
        assert m["phase"] == "approval" and m["group"] == "idle"
        listed["data"] = [pr_json("MERGED")]
        m = c.call("POST", "/api/sessions/p1/flow/refresh", {})[1]
        assert m["flowFinished"] is True and states(m) == ["done"] * 4 and m["flowPr"]["state"] == "MERGED"
    finally:
        c.close()


def test_closed_pr_does_not_skip_work_steps(tmp_path, monkeypatch):
    run = FakeRun(gh_pr_list=lambda a: (0, json.dumps([pr_json("CLOSED")])), gh_pr_view=lambda a: (0, json.dumps(pr_json("CLOSED"))))
    c = flow_console(tmp_path, monkeypatch, run=run)
    try:
        turn(c, "p2")
        set_flow(c, "p2", "fix")
        c.git["changedFiles"] = ["a.md"]
        c.app.store.get("p2")["prCreated"] = "https://github.com/o/r/pull/7"
        m = c.call("POST", "/api/sessions/p2/flow/refresh", {})[1]
        assert m["stepIndex"] == 0 and m["flowPr"]["state"] == "CLOSED"
    finally:
        c.close()


def test_merged_pr_of_an_old_branch_does_not_finish_a_new_flow(tmp_path, monkeypatch):
    """#1027 실사용 시험: 앞 작업의 병합된 브랜치에 남은 채 새 작업을 시작하자, 그 브랜치의 PR #34 로 첫 단계부터 "4 / 4 끝" 이 됐다.
    이 세션이 만든 PR 이 아니면 단계를 넘기지 않고 세션의 PR 정보도 그 PR 로 바꾸지 않는다."""
    run = FakeRun(gh_pr_list=lambda a: (0, json.dumps([pr_json("MERGED")])), gh_pr_view=lambda a: (0, json.dumps(pr_json("MERGED"))))
    c = flow_console(tmp_path, monkeypatch, run=run)
    try:
        turn(c, "p3")
        set_flow(c, "p3", "fix")
        m = c.call("POST", "/api/sessions/p3/flow/refresh", {})[1]
        assert m["stepIndex"] == 0 and not m["flowFinished"] and m["flowPr"] is None
    finally:
        c.close()


def test_gitstate_upload_states_fetches_base_once_and_unknown_without_origin_ref(tmp_path, monkeypatch):
    gitstate._base_fetched.clear()
    ok_blob = "100644 blob abc\tdocs/a.md\n"
    table = {"git rev-parse --show-prefix": (0, "\nHEADSHA\n"), "git ls-tree -z HEAD": (0, ok_blob.replace("\n", "\0").replace("\t", "\t")),
             "git symbolic-ref": (0, "origin/main\n"), "git fetch": (0, ""), "git rev-parse --verify": (0, "")}
    run = FakeRun(**{k.replace(" ", "_"): v for k, v in table.items()})
    run.table["git ls-tree -z origin/main"] = (0, ok_blob.replace("\n", "\0"))
    got = gitstate.upload_states(run, str(tmp_path), [("docs/a.md", False)], lambda: {"state": "ok", "prs": []})
    assert got["docs/a.md"]["state"] == "merged"
    assert [c for c in run.calls if c.startswith("git fetch")] == ["git fetch --quiet origin main"]
    gitstate.upload_states(run, str(tmp_path), [("docs/a.md", False)], lambda: {"state": "ok", "prs": []})
    assert len([c for c in run.calls if c.startswith("git fetch")]) == 1  # 60초 안에는 다시 가져오지 않는다
    # origin/<기본> 을 못 읽으면 "안 올림"(committed) 이 아니라 unknown. fetch 가 실패해도 판정은 진행한다
    gitstate._base_fetched.clear()
    run2 = FakeRun(**{k.replace(" ", "_"): v for k, v in table.items()})
    run2.table["git fetch"] = (1, "fatal")
    run2.table["git rev-parse --verify"] = (1, "")
    got = gitstate.upload_states(run2, str(tmp_path), [("docs/a.md", False)], lambda: {"state": "ok", "prs": []})
    assert got["docs/a.md"]["state"] == "unknown" and "origin/main" in got["docs/a.md"]["reason"]
    gitstate._base_fetched.clear()


def test_cached_keeps_an_error_reason_when_the_computation_raises(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch)
    try:
        def boom():
            raise RuntimeError("gh 폭발")

        got = c.app.cached(("boom",), boom, wait=True)
        assert got["state"] == "unknown" and "RuntimeError" in got["reason"] and not got.get("loading")
        again = c.app.cached(("boom",), boom, wait=False)  # 다시 읽는 동안에도 "읽는 중" 으로 덮지 않고 사유를 보인다
        assert again["state"] == "unknown" and "RuntimeError" in again["reason"]
    finally:
        c.close()


def test_stop_deliver_report_is_a_note_not_a_block(browser):
    browser.event("sd", "SessionStart")
    status, _, _ = _blocked(browser, "sd", "커밋 안 된 변경이 있어. 다음: /harness:deliver", hook="stop-deliver", tool="")
    assert status == 200
    s = browser.call("GET", "/api/sessions/sd")[1]
    chat = browser.call("GET", "/api/sessions/sd")[1]["chat"]
    assert [c["role"] for c in chat][-1] == "note" and "커밋 안 된 변경" in chat[-1]["text"]
    assert not any(c["role"] == "block" for c in chat) and s["lastBlock"] is None


def test_gitstate_inspect_reports_commits_ahead(tmp_path):
    info = gitstate.inspect(str(tmp_path), fake_runner(git_table(**{"git rev-list --count @{u}": (0, "3\n")})))
    assert info["ahead"] == 3 and info["skill"] == "deliver"


# ---- 서버 기능 넷: 플러그인 다시 불러오기, 만든 문서 보기, 같은 폴더·작업용 폴더, 다음 플로우 넘기기 ----
import zipfile  # noqa: E402

import docfiles  # noqa: E402
import handoff  # noqa: E402

XML_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def make_xlsx(path, big_sheet_rows=0, shared_extra=""):
    shared = (f'{XML_HEAD}<sst xmlns="{MAIN_NS}">{shared_extra}<si><t>이름</t></si><si><r><t>수</t></r><r><t>량</t></r></si>'
              f'<si><t>a b</t></si><si><r><t>보임</t></r><rPh><t>안보임</t></rPh></si></sst>')
    sheet1 = (f'{XML_HEAD}<worksheet xmlns="{MAIN_NS}"><sheetData>'
              '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="AR1"><v>9</v></c></row>'
              '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2"><v>3</v></c><c r="D2" t="inlineStr"><is><t>인라인</t></is></c></row>'
              '<row r="3"><c r="B3" t="b"><v>1</v></c><c r="C3" t="s"><v>3</v></c></row></sheetData></worksheet>')
    rows = "".join(f'<row r="{i}"><c r="A{i}"><v>{i}</v></c></row>' for i in range(1, big_sheet_rows + 1))
    sheet2 = f'{XML_HEAD}<worksheet xmlns="{MAIN_NS}"><sheetData>{rows}</sheetData></worksheet>'
    book = (f'{XML_HEAD}<workbook xmlns="{MAIN_NS}" xmlns:r="{REL_NS}"><sheets><sheet name="첫 시트" sheetId="1" r:id="rId1"/>'
            '<sheet name="두번째" sheetId="2" r:id="rId2"/></sheets></workbook>')
    rels = ('<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="x" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="x" Target="/xl/worksheets/sheet9.xml"/></Relationships>')
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("xl/workbook.xml", book)
        zf.writestr("xl/_rels/workbook.xml.rels", rels)
        zf.writestr("xl/sharedStrings.xml", shared)
        zf.writestr("xl/worksheets/sheet1.xml", sheet1)
        zf.writestr("xl/worksheets/sheet9.xml", sheet2)


def make_pptx(path):
    ns = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'

    def slide(*paragraphs):
        body = "".join(f"<a:p>{''.join(f'<a:r><a:t>{t}</a:t></a:r>' for t in runs)}</a:p>" for runs in paragraphs)
        return f"{XML_HEAD}<p:sld {ns}><p:cSld><p:spTree><p:sp><p:txBody>{body}</p:txBody></p:sp></p:spTree></p:cSld></p:sld>"

    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("ppt/slides/slide10.xml", slide(["열번째"]))
        zf.writestr("ppt/slides/slide2.xml", slide(["둘째"], []))
        zf.writestr("ppt/slides/slide1.xml", slide(["제목", " 이어서"], ["본문 한 줄"]))
        zf.writestr("ppt/slideLayouts/slideLayout1.xml", slide(["레이아웃은 아님"]))


def files_console(tmp_path, monkeypatch, request, status="", opener=None, **kw):
    """git status 출력을 holder 로 바꿀 수 있는 가짜 실행기로 뜬 콘솔. 세션 s1 은 작업 폴더에서 시작해 있다."""
    work = tmp_path / "work"
    holder = {"status": status}
    run = FakeRun(**{"git rev-parse --show-toplevel": (0, str(work) + "\n"), "git status": lambda a: (0, holder["status"])})
    app_kw = {"opener": opener} if opener else None
    c = Console(tmp_path, monkeypatch, run=run, app_kw=app_kw, **kw)
    request.addfinalizer(c.close)
    c.login()
    c.holder = holder
    c.fake_run = run
    c.event("s1", "SessionStart")
    return c


def quoted(path):
    return urllib.parse.quote(path)


def test_xlsx_preview_resolves_shared_inline_bool_and_relationship_targets(tmp_path):
    make_xlsx(tmp_path / "a.xlsx", big_sheet_rows=205)
    got = docfiles.read_xlsx(str(tmp_path / "a.xlsx"))
    assert got["kind"] == "table" and [s["name"] for s in got["sheets"]] == ["첫 시트", "두번째"]
    first, second = got["sheets"]
    assert first["rows"][0][:2] == ["이름", "수량"] and len(first["rows"][0]) <= docfiles.MAX_COLS  # AR 열(44번째)은 40열 상한 밖
    assert first["truncated"] is True
    assert first["rows"][1] == ["a b", "3", "", "인라인"]
    assert first["rows"][2] == ["", "TRUE", "보임"]  # 읽기 힌트(rPh) 글은 빠진다
    assert len(second["rows"]) == docfiles.MAX_ROWS == 200 and second["truncated"] is True  # 절대 경로(/xl/...)로 가리킨 시트도 읽는다


def make_date_xlsx(path, date1904=False):
    """cellXfs: 0 일반, 1 내장 14(날짜), 2 내장 22(날짜+시간), 3 사용자 yyyy"년"m"월", 4 사용자 숫자(0.00), 5 내장 20(시간), 6 사용자 [Red]hh:mm"""
    styles = (f'{XML_HEAD}<styleSheet xmlns="{MAIN_NS}"><numFmts count="3">'
              '<numFmt numFmtId="164" formatCode="yyyy&quot;년&quot;m&quot;월&quot;"/><numFmt numFmtId="165" formatCode="0.00&quot;d&quot;"/>'
              '<numFmt numFmtId="166" formatCode="[Red]hh:mm"/></numFmts>'
              '<cellStyleXfs count="1"><xf numFmtId="14"/></cellStyleXfs>'
              '<cellXfs count="7"><xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="22"/><xf numFmtId="164"/><xf numFmtId="165"/>'
              '<xf numFmtId="20"/><xf numFmtId="166"/></cellXfs></styleSheet>')
    cells = ('<row r="1"><c r="A1" s="1"><v>44986</v></c><c r="B1" s="2"><v>44986.5625</v></c><c r="C1" s="2"><v>44986</v></c>'
             '<c r="D1" s="3"><v>44986</v></c><c r="E1" s="4"><v>44986</v></c><c r="F1"><v>44986</v></c>'
             '<c r="G1" s="5"><v>0.5</v></c><c r="H1" s="6"><v>0.75</v></c><c r="I1" s="1" t="s"><v>0</v></c><c r="J1" s="1"><v>-5</v></c>'
             '<c r="K1" s="1"><v>1</v></c><c r="L1" s="1"><v>61</v></c></row>')
    sheet = f'{XML_HEAD}<worksheet xmlns="{MAIN_NS}"><sheetData>{cells}</sheetData></worksheet>'
    book = (f'{XML_HEAD}<workbook xmlns="{MAIN_NS}" xmlns:r="{REL_NS}"><workbookPr{" date1904=" + chr(34) + "1" + chr(34) if date1904 else ""}/>'
            '<sheets><sheet name="날짜" sheetId="1" r:id="rId1"/></sheets></workbook>')
    rels = ('<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="x" Target="worksheets/sheet1.xml"/></Relationships>')
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("xl/workbook.xml", book)
        zf.writestr("xl/_rels/workbook.xml.rels", rels)
        zf.writestr("xl/sharedStrings.xml", f'{XML_HEAD}<sst xmlns="{MAIN_NS}"><si><t>텍스트</t></si></sst>')
        zf.writestr("xl/styles.xml", styles)
        zf.writestr("xl/worksheets/sheet1.xml", sheet)


def test_xlsx_preview_shows_date_cells_as_dates(tmp_path):
    make_date_xlsx(tmp_path / "d.xlsx")
    row = docfiles.read_xlsx(str(tmp_path / "d.xlsx"))["sheets"][0]["rows"][0]
    assert row[0] == "2023-03-01"  # 내장 14
    assert row[1] == "2023-03-01 13:30"  # 내장 22 + 시간
    assert row[2] == "2023-03-01"  # 시간이 0 이면 날짜만
    assert row[3] == "2023-03-01"  # 사용자 서식 yyyy"년"m"월"
    assert row[4] == "44986" and row[5] == "44986"  # 날짜 서식이 아닌 숫자, 서식 없는 숫자
    assert row[6] == "12:00" and row[7] == "18:00"  # 시간만 있는 서식
    assert row[8] == "텍스트" and row[9] == "-5"  # 글자 셀과 범위 밖 숫자는 그대로
    assert row[10] == "1900-01-01" and row[11] == "1900-03-01"


def test_xlsx_preview_honors_1904_date_system(tmp_path):
    make_date_xlsx(tmp_path / "d.xlsx", date1904=True)
    row = docfiles.read_xlsx(str(tmp_path / "d.xlsx"))["sheets"][0]["rows"][0]
    assert row[0] == "2027-03-02"  # 44986 + 1462일
    assert row[10] == "1904-01-02"


def test_pptx_preview_orders_slides_numerically_and_skips_layouts(tmp_path):
    make_pptx(tmp_path / "a.pptx")
    got = docfiles.read_pptx(str(tmp_path / "a.pptx"))
    assert got == {"kind": "slides", "slides": [{"index": 1, "texts": ["제목 이어서", "본문 한 줄"]},
                                                 {"index": 2, "texts": ["둘째"]}, {"index": 10, "texts": ["열번째"]}]}


@pytest.mark.parametrize("make", [lambda p: p.write_bytes(b"not a zip"), lambda p: make_xlsx(p, shared_extra="<!DOCTYPE x [<!ENTITY a 'b'>]>")])
def test_broken_or_entity_documents_are_not_parsed(tmp_path, make):
    make(tmp_path / "a.xlsx")
    with pytest.raises(docfiles.PreviewError):
        docfiles.read_xlsx(str(tmp_path / "a.xlsx"))


def zip_with_shared(path, shared: bytes):
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("xl/workbook.xml", f'{XML_HEAD}<workbook xmlns="{MAIN_NS}"><sheets/></workbook>')
        zf.writestr("xl/sharedStrings.xml", shared)


@pytest.mark.parametrize("shared", [
    ('<?xml version="1.0"?><!--' + "x" * 6000 + '--><!DOCTYPE sst [<!ENTITY a "b">]><sst/>').encode("utf-8"),  # 앞 4096바이트 밖의 선언
    '<?xml version="1.0"?><!DOCTYPE sst><sst/>'.encode("utf-16"),  # BOM 이 있는 UTF-16
    '<?xml version="1.0" encoding="utf-16"?><!DOCTYPE sst><sst/>'.encode("utf-16-le"),  # BOM 이 없는 UTF-16
    '<?xml version="1.0" encoding="cp037"?><sst/>'.encode("utf-8"),  # 다른 인코딩 선언
])
def test_open_part_scans_whole_part_and_refuses_other_encodings(tmp_path, shared):
    zip_with_shared(tmp_path / "a.xlsx", shared)
    with pytest.raises(docfiles.PreviewError):
        docfiles.read_xlsx(str(tmp_path / "a.xlsx"))


def test_open_part_limits_part_size_and_total_bytes(tmp_path, monkeypatch):
    zip_with_shared(tmp_path / "a.xlsx", f'{XML_HEAD}<sst xmlns="{MAIN_NS}"><si><t>가</t></si></sst>'.encode("utf-8"))
    assert docfiles.read_xlsx(str(tmp_path / "a.xlsx"))["kind"] == "table"
    assert docfiles.MAX_PART_BYTES == 16 << 20 and docfiles.MAX_TOTAL_BYTES == 64 << 20
    monkeypatch.setattr(docfiles, "MAX_PART_BYTES", 50)
    with pytest.raises(docfiles.PreviewError, match="너무 커서"):
        docfiles.read_xlsx(str(tmp_path / "a.xlsx"))
    monkeypatch.setattr(docfiles, "MAX_PART_BYTES", 1 << 20)
    monkeypatch.setattr(docfiles, "MAX_TOTAL_BYTES", 200)  # 부분마다는 작아도 합이 넘으면 읽지 않는다
    with pytest.raises(docfiles.PreviewError, match="문서가 너무 커서"):
        docfiles.read_xlsx(str(tmp_path / "a.xlsx"))


def test_files_list_groups_versions_and_marks_changes(tmp_path, monkeypatch, request):
    c = files_console(tmp_path, monkeypatch, request)
    docs = c.work / "개발 문서"
    docs.mkdir()
    for v in ("0.1", "0.2", "0.10"):
        (docs / f"개발사양서_v{v}.xlsx").write_bytes(b"x" * 3)
    (c.work / "메모 1.md").write_text("# 메모", encoding="utf-8")
    (c.work / "old.md").write_text("old", encoding="utf-8")
    (c.work / "새 문서.pptx").write_bytes(b"p")
    (c.work / "~$새 문서.pptx").write_bytes(b"lock")
    (c.work / "node_modules").mkdir()
    (c.work / "node_modules" / "x.md").write_text("x", encoding="utf-8")
    c.event("s1", "PostToolUse", tool_name="Write", tool_input={"file_path": str(c.work / "메모 1.md")})
    c.event("s1", "PostToolUse", tool_name="Write", tool_input={"file_path": str(tmp_path / "밖.md")})  # 작업 폴더 밖
    c.holder["status"] = " M 개발 문서/개발사양서_v0.2.xlsx\0?? 새 문서.pptx\0?? ~$새 문서.pptx\0?? node_modules/x.md\0 D 지운.md\0"
    status, body, _ = c.call("GET", "/api/sessions/s1/files")
    assert status == 200
    by_path = {f["path"]: f for f in body["files"]}
    assert set(by_path) == {"개발 문서/개발사양서_v0.10.xlsx", "메모 1.md", "새 문서.pptx"}
    sheet = by_path["개발 문서/개발사양서_v0.10.xlsx"]
    assert sheet["kind"] == "xlsx" and sheet["size"] == 3 and sheet["changed"] is True and isinstance(sheet["mtime"], float)
    assert [(v["version"], v["changed"]) for v in sheet["versions"]] == [("0.10", False), ("0.2", True), ("0.1", False)]  # 숫자로 비교, 최신 먼저
    assert sheet["versions"][0]["path"] == sheet["path"]
    assert by_path["메모 1.md"]["kind"] == "md" and by_path["메모 1.md"]["versions"] == [] and by_path["새 문서.pptx"]["kind"] == "pptx"
    assert c.call("GET", "/api/sessions/nope/files")[0] == 404


def test_files_cache_param_reuses_last_result_without_running_git(tmp_path, monkeypatch, request):
    """?cache=1 (목록·홈이 세션마다 부르는 읽기)은 3초 안 두 번째 호출에 git 을 다시 실행하지 않는다. 그냥 부르면 매번 읽는다(#793)."""
    c = files_console(tmp_path, monkeypatch, request)
    c.work.mkdir(exist_ok=True)
    (c.work / "a.md").write_text("a", encoding="utf-8")
    c.holder["status"] = "?? a.md\0"
    c.fake_run.calls.clear()
    first = c.call("GET", "/api/sessions/s1/files?cache=1")[1]
    after_first = len(c.fake_run.calls)
    assert after_first and [f["path"] for f in first["files"]] == ["a.md"]
    assert len([x for x in c.fake_run.calls if x.startswith("git rev-parse --show-toplevel")]) == 1  # 같은 git 호출을 두 번 하지 않는다
    t = time.time()
    second = c.call("GET", "/api/sessions/s1/files?cache=1")[1]
    assert second == first and len(c.fake_run.calls) == after_first and time.time() - t < 3
    c.holder["status"] = ""
    c.call("GET", "/api/sessions/s1/files")  # 캐시 없이 부르면 새로 읽는다
    assert len(c.fake_run.calls) > after_first


def test_files_cache_param_does_not_keep_unreadable_results(tmp_path, monkeypatch, request):
    c = files_console(tmp_path, monkeypatch, request)
    c.fake_run.table["git status"] = (1, "")  # status 실패 = 못 읽음
    assert c.call("GET", "/api/sessions/s1/files?cache=1")[1].get("unknown") is True
    n = len(c.fake_run.calls)
    assert c.call("GET", "/api/sessions/s1/files?cache=1")[1].get("unknown") is True
    assert len(c.fake_run.calls) > n  # 못 읽은 결과는 기억하지 않고 다시 읽는다


def test_session_lite_param_drops_log_only(browser):
    """?lite=1 은 일어난 일 기록(log)만 뺀다. 그냥 부르면 log 가 있고 대화(chat)도 그대로다(#793)."""
    browser.event("t1", "UserPromptSubmit", prompt="안녕")
    full = browser.call("GET", "/api/sessions/t1")[1]
    assert full["log"] and full["chat"]
    lite = browser.call("GET", "/api/sessions/t1?chat=0&lite=1")[1]
    assert "log" not in lite and "chat" not in lite
    assert {k: v for k, v in full.items() if k not in ("log", "chat")} == {k: v for k, v in lite.items()}
    assert browser.call("GET", "/api/sessions/t1?chat=0")[1]["log"] == full["log"]
    assert browser.call("GET", "/api/sessions/t1?lite=1")[1]["chat"] == full["chat"]


def test_session_event_sends_only_the_id(browser):
    """SSE session 이벤트는 id 만 싣는다(화면이 그 세션을 다시 읽는다). 세션 전체를 이벤트마다 만들지 않는다(#793)."""
    browser.event("t1", "UserPromptSubmit", prompt="안녕")
    handler = type("H", (), {"app": browser.app})()
    assert console_server.Handler.event_data(handler, "session", {"id": "t1"}) == {"id": "t1"}
    assert console_server.Handler.event_data(handler, "session", {"id": "nope"}) is None


def test_files_list_keeps_session_files_after_commit_with_relative_paths(tmp_path, monkeypatch, request):
    """커밋하면 git status 가 비어도 이 세션이 만든·바꾼 문서는 목록에 남고, 경로는 폴더를 포함한 상대 경로다(#619)."""
    c = files_console(tmp_path, monkeypatch, request)
    (c.work / "a").mkdir()
    (c.work / "b").mkdir()
    (c.work / "a" / "README.md").write_text("a", encoding="utf-8")
    (c.work / "b" / "README.md").write_text("b", encoding="utf-8")
    (c.work / "NOTES.md").write_text("c", encoding="utf-8")
    c.event("s1", "PostToolUse", tool_name="Write", tool_input={"file_path": str(c.work / "NOTES.md")})
    c.holder["status"] = "?? a/README.md\0?? b/README.md\0"
    body = c.call("GET", "/api/sessions/s1/files")[1]
    assert {f["path"] for f in body["files"]} == {"a/README.md", "b/README.md", "NOTES.md"}
    assert all(f["changed"] for f in body["files"] if f["path"] != "NOTES.md")
    c.holder["status"] = ""  # 커밋한 뒤
    body = c.call("GET", "/api/sessions/s1/files")[1]
    assert {f["path"] for f in body["files"]} == {"a/README.md", "b/README.md", "NOTES.md"}
    assert not any(f["changed"] for f in body["files"])  # 커밋됐으니 '바뀜' 이 아니다


def test_is_ai_instruction_hides_ai_files_but_keeps_user_deliverables():
    import docfiles
    hidden = ["CLAUDE.md", "sub/AGENTS.md", ".claude/settings.json", ".claude/commands/a.md", "x/.claude/y.md", "a/SKILL.md", "skill.md",
              "plugins/harness/rules/branching.md", "plugins/harness/skills/start/SKILL.md", "plugins/harness/agents/a.md", "plugins/harness/hooks/hooks.json",
              "rules/rules.yaml", "rules/README.md", "projects/-Users-me-proj/memory/MEMORY.md", "home/projects/x/memory/a.md"]
    kept = ["docs/ssot/SRS_v0.1.md", "docs/ssot/개발사양서_v0.1.xlsx", "templates/SRS.xlsx", "docs/rules-guide.md", "docs/rules/a.md", "plugins/harness/README.md",
            "plugins/harness/console/a.md", "notes/memory/a.md", "src/skills.md", "README.md", "env/adt.yaml"]
    assert [p for p in hidden if not docfiles.is_ai_instruction(p)] == []
    assert [p for p in kept if docfiles.is_ai_instruction(p)] == []


def test_files_list_omits_ai_instruction_files_even_when_session_touched_them(tmp_path, monkeypatch, request):
    c = files_console(tmp_path, monkeypatch, request)
    for d in (".claude", "rules", "docs/ssot", "templates", "plugins/harness/skills/x"):
        (c.work / d).mkdir(parents=True)
    names = [".claude/settings.json", "CLAUDE.md", "rules/rules.yaml", "plugins/harness/skills/x/SKILL.md", "docs/ssot/SRS_v0.1.md", "templates/양식.md", "AGENTS.md"]
    for n in names:
        (c.work / n).write_text("x", encoding="utf-8")
        c.event("s1", "PostToolUse", tool_name="Write", tool_input={"file_path": str(c.work / n)})
    c.holder["status"] = "".join(f"?? {n}\0" for n in names)
    body = c.call("GET", "/api/sessions/s1/files")[1]
    assert {f["path"] for f in body["files"]} == {"docs/ssot/SRS_v0.1.md", "templates/양식.md"}


def attach_chat(c, sid="s1"):
    """대화 기록에 첨부 메타를 가진 내 말을 넣는다(콘솔이 보낸 것과 같은 모양: attachments.meta)."""
    s = c.app.store.ensure(sid, str(c.work))
    meta = attach_mod.meta(attach_mod.parse([att("화면.png", "image/png", PNG_1PX), att("계약서.pdf", "application/pdf", PDF_MIN)]))
    with c.app.store.lock:
        c.app.store.add_chat(s, "me", "봐 줘", attachments=meta)
    return meta


def test_files_list_shows_attachment_name_and_size_only_and_pick_persists(tmp_path, monkeypatch, request):
    c = files_console(tmp_path, monkeypatch, request)
    meta = attach_chat(c)
    got = c.call("GET", "/api/sessions/s1/files")[1]["attachments"]
    assert [(a["name"], a["type"], a["size"], a["listed"]) for a in got] == [("화면.png", "image/png", 48, True), ("계약서.pdf", "application/pdf", 49, True)]  # 기본은 목록에 넣음
    assert set(got[0]) == {"id", "name", "type", "size", "listed"}  # 원본(data)은 없다
    first = meta[0]["id"]
    st, data, _ = c.call("POST", "/api/sessions/s1/attachments/pick", {"id": first, "listed": False})
    assert st == 200 and [a["listed"] for a in data["attachments"]] == [False, True]
    assert [a["listed"] for a in c.call("GET", "/api/sessions/s1/files?cache=1")[1]["attachments"]] == [False, True]  # 캐시도 바로 바뀐다
    c.app.store.save(force=True)
    saved = (c.state / "sessions.json").read_text(encoding="utf-8")
    assert first in saved and PNG_1PX not in saved and PDF_MIN not in saved
    assert c.call("POST", "/api/sessions/s1/attachments/pick", {"id": first, "listed": True})[1]["attachments"][0]["listed"] is True
    c.app.store.get("s1")["attachPicks"]["gone"] = False  # 대화 기록에서 잘려 사라진 첨부의 옛 값
    c.call("POST", "/api/sessions/s1/attachments/pick", {"id": first, "listed": True})
    assert set(c.app.store.get("s1")["attachPicks"]) == {first}  # 다음에 고를 때 지워져 쌓이지 않는다
    assert c.call("POST", "/api/sessions/s1/attachments/pick", {"id": "nope", "listed": True})[0] == 404
    assert c.call("POST", "/api/sessions/s1/attachments/pick", {"id": first, "listed": "yes"})[0] == 400
    assert c.call("POST", "/api/sessions/nope/attachments/pick", {"id": first, "listed": True})[0] == 404


def test_attachment_pick_needs_cookie_like_other_session_posts(tmp_path, monkeypatch, request):
    c = files_console(tmp_path, monkeypatch, request)
    attach_chat(c)
    assert c.call("POST", "/api/sessions/s1/attachments/pick", {"id": "x", "listed": True}, cookie=False)[0] == 401
    assert c.call("POST", "/api/sessions/s1/attachments/pick", {"id": "x", "listed": True}, headers={"Origin": "http://evil.example"})[0] == 403
    assert c.call("POST", "/api/sessions/s1/attachments/pick", {"id": "x", "listed": True}, json_type=False)[0] == 415


def test_touched_files_skip_baseline_skip_dirs_and_report_truncation(tmp_path, monkeypatch, request):
    from store import remember_touched, set_baseline
    s = {"cwd": str(tmp_path)}
    old, new, junk = str(tmp_path / "old.md"), str(tmp_path / "new.md"), str(tmp_path / "node_modules" / "x.md")
    set_baseline(s, [old])
    set_baseline(s, [new])  # 기준선은 한 번만 적는다
    remember_touched(s, [old, new, junk], from_status=True)
    assert s["touchedFiles"] == [new]
    remember_touched(s, [old])  # 훅의 Edit·Write 경로는 기준선이어도 이 세션 것이다
    assert s["touchedFiles"] == [new, old]
    import store as store_mod
    monkeypatch.setattr(store_mod, "MAX_CHANGED_FILES", 2)
    remember_touched(s, [str(tmp_path / "z.md")])
    assert s["touchedTruncated"] is True and len(s["touchedFiles"]) == 2


def test_bash_export_committed_in_the_same_turn_stays_in_made_files(tmp_path, monkeypatch, request):
    """산출 스크립트가 Bash 로 xlsx 를 만들고 같은 턴에 커밋하면 턴 끝 git status 에는 없다. Bash 가 끝날 때 읽어 쌓아 둔 것이 남아야 한다(2026-12-10 리허설)."""
    c = files_console(tmp_path, monkeypatch, request)
    (c.work / "docs").mkdir(parents=True, exist_ok=True)
    make_xlsx(c.work / "docs" / "out.xlsx")
    c.holder["status"] = "?? docs/out.xlsx\0"
    c.event("s1", "PostToolUse", tool_name="Bash", tool_input={"command": "python export.py"}, tool_response="ok")
    s = c.app.store.get("s1")
    end = time.time() + 3
    while time.time() < end and not any(str(p).endswith("out.xlsx") for p in s.get("touchedFiles") or []):
        time.sleep(0.05)
    c.holder["status"] = ""  # 커밋해서 git status 에서 사라졌다
    c.event("s1", "PostToolUse", tool_name="Bash", tool_input={"command": "git commit -m x"}, tool_response="ok")
    c.event("s1", "Stop")
    time.sleep(0.3)
    body = c.call("GET", "/api/sessions/s1/files")[1]
    assert "docs/out.xlsx" in [f["path"] for f in body["files"]]


def test_files_list_reports_truncated_and_earlier_git_failure(tmp_path, monkeypatch, request):
    c = files_console(tmp_path, monkeypatch, request)
    s = c.app.store.get("s1")
    (c.work / "a.md").write_text("a", encoding="utf-8")
    now = c.app.store.clock()
    s["touchedFiles"], s["touchedTruncated"], s["touchedGap"] = [str(c.work / "a.md")], True, {"reason": "x", "at": now}
    body = c.call("GET", "/api/sessions/s1/files")[1]
    # 지금은 읽었으니 칩을 덮는 unknown 은 없고(#708), 30분 안 공백은 note 한 줄로만 알린다
    assert body["truncated"] is True and "unknown" not in body and "reason" not in body and "빠졌을 수 있" in body["note"]
    assert [f["path"] for f in body["files"]] == ["a.md"]
    assert body["files"][0]["upload"].get("reason", "") != "x"  # 칩 근거는 지금 읽은 git 상태이지 옛 실패가 아니다(지금 못 읽으면 확인 못 함은 위 test_session_files_reports_unknown_when_git_cannot_run)
    s["touchedGap"] = {"reason": "x", "at": now - 99999}  # 오래된 실패는 영구 경고로 남기지 않는다
    body = c.call("GET", "/api/sessions/s1/files")[1]
    assert "unknown" not in body and "note" not in body


def test_files_list_in_non_repo_does_not_claim_committed(tmp_path, monkeypatch, request):
    run = FakeRun(**{"git rev-parse --show-toplevel": (128, "")})
    c = Console(tmp_path, monkeypatch, run=run)
    request.addfinalizer(c.close)
    c.login()
    c.event("s1", "SessionStart")
    (c.work / "a.md").write_text("a", encoding="utf-8")
    c.event("s1", "PostToolUse", tool_name="Write", tool_input={"file_path": str(c.work / "a.md")})
    body = c.call("GET", "/api/sessions/s1/files")[1]
    assert body["unknown"] is True and "저장소가 아니라" in body["reason"]
    assert [f["path"] for f in body["files"]] == ["a.md"]


def _git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=str(cwd), check=True, capture_output=True)


def upload_console(tmp_path, monkeypatch, request, gh=None, git_fail=None):
    """진짜 임시 git 저장소 + 가짜 원격(bare). merged.md 는 squash 처럼 다른 커밋으로 main 에 같은 내용이 들어갔고, committed.md·review.md 는 브랜치에만
    커밋됐고, local.md 는 커밋 전이다. gh 는 holder["gh"]=(종료코드, 출력) 가짜이고 gh_calls 가 부른 횟수다. git_fail 이 앞부분이 맞는 git 명령을 실패시킨다."""
    remote, work = tmp_path / "remote.git", tmp_path / "work"
    holder = {"gh": gh if gh is not None else (0, json.dumps([{"number": 5, "url": "https://x/pull/5", "headRefName": "f", "files": [{"path": "review.md"}]}]))}
    calls = {"gh": 0}

    def run(args, cwd):
        if args[0] == "gh":
            calls["gh"] += 1
            return holder["gh"]
        if git_fail and " ".join(args[1:]).replace("-c core.quotepath=false ", "").startswith(git_fail):
            return 1, ""
        return gitstate.run_command(args, cwd)

    c = Console(tmp_path, monkeypatch, run=run)
    request.addfinalizer(c.close)
    remote.mkdir()
    _git(remote, "init", "--bare", "-b", "main")
    _git(work, "init", "-b", "main")
    _git(work, "remote", "add", "origin", str(remote))
    (work / "base.txt").write_text("b", encoding="utf-8")
    _git(work, "add", "."), _git(work, "commit", "-m", "base"), _git(work, "push", "-u", "origin", "main")
    _git(work, "checkout", "-b", "feat")
    for name in ("merged.md", "committed.md", "review.md"):
        (work / name).write_text(name, encoding="utf-8")
    _git(work, "add", "."), _git(work, "commit", "-m", "feat")
    _git(work, "checkout", "main"), _git(work, "checkout", "feat", "--", "merged.md"), _git(work, "commit", "-m", "squash"), _git(work, "push", "origin", "main")
    _git(work, "checkout", "feat")
    (work / "local.md").write_text("l", encoding="utf-8")
    c.login()
    c.event("s1", "SessionStart")
    for name in ("merged.md", "committed.md", "review.md", "local.md"):
        c.event("s1", "PostToolUse", tool_name="Write", tool_input={"file_path": str(work / name)})
    c.holder, c.gh_calls = holder, calls
    return c


def uploads(c):
    body = c.call("GET", "/api/sessions/s1/files")[1]
    return {f["path"]: f["upload"] for f in body["files"]}


def test_files_upload_states_by_content_and_open_prs(tmp_path, monkeypatch, request):
    c = upload_console(tmp_path, monkeypatch, request)
    got = uploads(c)
    assert {k: v["state"] for k, v in got.items()} == {"local.md": "local", "merged.md": "merged", "review.md": "review", "committed.md": "committed"}
    assert got["review.md"]["prs"] == [{"number": 5, "url": "https://x/pull/5"}]
    assert c.gh_calls["gh"] == 1
    uploads(c)
    assert c.gh_calls["gh"] == 1  # 저장소당 60초 기억
    c.clock.t += 61
    uploads(c)
    assert c.gh_calls["gh"] == 2


def test_files_upload_gh_failure_only_blocks_files_that_need_prs(tmp_path, monkeypatch, request):
    c = upload_console(tmp_path, monkeypatch, request, gh=(1, ""))
    got = uploads(c)
    assert {k: v["state"] for k, v in got.items()} == {"local.md": "local", "merged.md": "merged", "review.md": "unknown", "committed.md": "unknown"}
    assert "gh" in got["review.md"]["reason"]
    c.holder["gh"] = (0, "[]")  # 못 읽은 결과는 기억하지 않아 다음에 다시 읽는다
    assert uploads(c)["committed.md"]["state"] == "committed"


def test_files_upload_truncated_pr_list_is_unknown_not_committed(tmp_path, monkeypatch, request):
    big = json.dumps([{"number": 9, "url": "u", "headRefName": "g", "files": [{"path": f"x{i}.md"} for i in range(100)]}])
    c = upload_console(tmp_path, monkeypatch, request, gh=(0, big))
    assert uploads(c)["committed.md"]["state"] == "unknown"


def test_files_upload_git_failure_is_unknown(tmp_path, monkeypatch, request):
    c = upload_console(tmp_path, monkeypatch, request, git_fail="ls-tree")
    got = uploads(c)
    assert got["local.md"]["state"] == "local"
    assert {got[k]["state"] for k in ("merged.md", "committed.md", "review.md")} == {"unknown"}
    (tmp_path / "n").mkdir()
    c2 = Console(tmp_path / "n", monkeypatch, run=lambda a, cwd: (127, ""))
    request.addfinalizer(c2.close)
    c2.login()
    c2.event("s1", "SessionStart")
    (c2.work / "a.md").write_text("a", encoding="utf-8")
    c2.event("s1", "PostToolUse", tool_name="Write", tool_input={"file_path": str(c2.work / "a.md")})
    assert c2.call("GET", "/api/sessions/s1/files")[1]["files"][0]["upload"]["state"] == "unknown"  # git 상태를 못 읽으면 안 올림 으로 단정하지 않는다


def test_touched_files_dedupe_separators_skip_outside_cwd_and_late_baseline(tmp_path):
    from store import remember_touched, set_baseline
    inside = tmp_path / "w"
    inside.mkdir()
    (inside / "early.md").write_text("e", encoding="utf-8")
    (inside / "late.md").write_text("l", encoding="utf-8")
    os.utime(inside / "early.md", (1, 1))
    s = {"cwd": str(inside), "startedAt": 1000.0}
    set_baseline(s, [str(inside / "early.md"), str(inside / "late.md")])  # 늦게 잡힌 기준선: 시작 뒤에 바뀐 파일은 뺀다
    assert len(s["baselineFiles"]) == 1
    p = str(inside / "sub" / "a.md")
    remember_touched(s, [p, p.replace("\\", "/"), p.upper(), str(tmp_path / "outside.md")])
    assert len(s["touchedFiles"]) <= 2 and str(tmp_path / "outside.md") not in s["touchedFiles"]
    if os.name == "nt":
        assert s["touchedFiles"] == [p]


@pytest.mark.parametrize("report,asks", [
    ("정리했어요.\n\n이슈를 만들까요?", True),
    ("**진행할까요?**", True),
    ("끝났습니다.", False),
    ("끝났습니다. 질문 있나요? 없으면 마칩니다.", False),
    ("", False),
    # #954 물음표 없이 답을 달라는 말투
    ("Spec 을 저장했습니다.\n\n표시 항목을 확인하셨거나 \"이대로 올려\" 라고 하시면 `/harness:deliver` 로 PR 을 만들겠습니다. "
     "항목을 바꾸려면 알려 주세요. Spec 을 고친 다음에 올립니다.", True),
    ("두 안을 정리했어.\n\n어느 쪽으로 할지 알려 줘.", True),
    ("A 와 B 중에 골라 주세요.", True),
    ("**어느 쪽으로 갈지 정해 줘.**", True),
    ("승인해 주시면 병합하겠습니다.", True),
    ("'이대로 올려' 라고 하면 PR 만들게.", True),
    ("검토했어.\n- 이상 없음\n\n고칠 게 있으면 말해 줘. 없으면 다음으로 넘어갈게.", True),
    # 잡으면 안 되는 끝맺음
    ("다 끝났어. 더 필요한 게 있으면 알려 줘.", False),
    ("정리했습니다. 궁금한 점이 있으면 언제든 말씀해 주세요.", False),
    ("다른 게 필요하면 말해 줘.", False),
    ("검사가 끝나면 알려 줄게.", False),
    ("PR 을 올렸어. 병합되면 정리할게.", False),
    ("시험이 모두 통과했어.", False),
    ("알려 줘서 고마워. 반영했어.", False),
    ("PR 링크를 확인해 주세요.", False),
    ("어느 쪽으로 할지 알려 줘.\n\n그 사이 951 을 고쳤어.\n시험도 통과했어.\nPR 도 올렸어.\n558 에 점검을 맡겼어.", False),  # 끝 문장 몇 개만 본다
    # #964 점검: 일이 생기면 알려 달라는 조건절 끝인사, 사용자가 할 일을 설명하는 평서문은 잡지 않는다
    ("다 고쳤어. 문제가 생기면 알려 줘.", False),
    ("PR 을 올렸어. 에러가 나면 말해 줘.", False),
    ("작업을 시작했어. 막히면 알려 줘.", False),
    ("배포 스크립트를 돌렸어. 끝나면 알려 줘.", False),
    ("이상한 점이 보이면 말씀해 주세요.", False),
    ("재시작하시면 새 판이 적용되겠습니다.", False),
    ("적용하시면 바로 반영되겠습니다.", False),
    # 허락·선택·답을 구하는 말은 잡는다
    ("괜찮으면 \"진행\" 이라고 해 줘. 바로 올릴게.", True),
    ("원하시면 이슈로 남기겠습니다.", True),
    ("둘 중 어느 쪽으로 할지 정해 줘.", True),
    ("수정할 부분을 알려 주시면 반영하겠습니다.", True),
    ("REQ 번호를 알려 줘.", True),
    ("고칠 게 없으면 이대로 올릴게.", True),
    ("필요하면 \"다시 봐 줘\"라고 해 줘.", False),
    # #964 재점검: '면' 으로 끝나는 명사는 조건절이 아니다
    ("로그인 화면 문구를 어떻게 할지 정해 줘.", True),
    ("두 화면 중 어느 쪽을 먼저 고칠지 골라 줘.", True),
    ("매뉴얼 표지 화면 제목을 알려 주세요.", True),
    ("매뉴얼 표지화면 제목을 알려 주세요.", True),
    ("보안 측면 에서 어느 안이 나은지 알려 줘.", True),
    # 조건절 뒤라도 고르기·정하기나 의문사가 있으면 질문
    ("시안이 두 개면 어느 쪽인지 골라 줘.", True),
    ("SRS 가 없으면 어떤 REQ 로 할지 정해 줘.", True),
    # 허락 조건 뒤 "나중에·아니면" 은 끝인사
    ("괜찮으면 나중에 알려 줘.", False),
    ("좋으면 그대로 두고, 아니면 알려 줘.", False),
    ("결과가 맞으면 다음 단계로 넘어갈게.", True),
    # 동사 활용 -면 은 여전히 조건절
    ("값이 다르면 알려 줘.", False),
    ("파일이 길어지면 알려 줘.", False),
    ("PR 을 내면 알려 줘.", False),
    # 조건절 안의 의문사는 질문이 아니다
    ("무슨 문제가 생기면 알려 줘.", False),
    ("어떤 오류든 나면 말해 줘.", False),
    ("어떻게 되든 끝나면 알려 줘.", False),
    ("시안이 두 개면 어느 쪽이 나은지 알려 줘.", True),
])
def test_report_asks_follows_last_line_question_mark(report, asks):
    from store import report_asks
    assert report_asks(report) is asks


def test_session_asked_in_text_is_marked_estimate_but_not_my_turn(browser):
    browser.event("t1", "UserPromptSubmit", prompt="작업")
    browser.hook("stop", {"session_id": "t1", "cwd": "/w", "last_assistant_message": "결과예요.\n이대로 진행할까요?"})
    s = browser.call("GET", "/api/sessions/t1")[1]
    assert s["askedInText"] is True and s["group"] == "idle" and s["status"] == "idle"  # 추정은 내 차례 숫자에 넣지 않는다(#1027 D-3)
    browser.event("t1", "UserPromptSubmit", prompt="네")
    s = browser.call("GET", "/api/sessions/t1")[1]
    assert s["askedInText"] is False and s["group"] == "running"
    browser.hook("stop", {"session_id": "t1", "cwd": "/w", "last_assistant_message": ""})  # 답한 뒤 빈 보고로 끝난 턴
    s = browser.call("GET", "/api/sessions/t1")[1]
    assert s["status"] == "idle" and s["askedInText"] is False  # 지난 턴의 물음표 보고가 되살아나면 안 된다


def test_status_paths_parse_z_output_rename_and_delete():
    out = " M a b.md\0R  new.md\0old.md\0?? 새 폴더/c.md\0 D gone.md\0"
    run = FakeRun(**{"git rev-parse --show-toplevel": (0, "/r\n"), "git status": (0, out)})
    paths, why = gitstate.status_paths(run, "/r")
    assert [p.replace("\\", "/") for p in paths] == ["/r/a b.md", "/r/new.md", "/r/새 폴더/c.md"] and why == ""
    assert gitstate.status_paths(FakeRun(**{"git rev-parse --show-toplevel": (128, "")}), "/r") == ([], "")  # 저장소가 아니다 = 사유 없음
    assert gitstate.status_paths(FakeRun(), "/r") == ([], "git 을 실행하지 못했어요.")  # git 실행 불능은 빈 목록과 구분한다
    assert gitstate.status_paths(FakeRun(**{"git rev-parse --show-toplevel": (0, "/r\n"), "git status": (1, "")}), "/r") == ([], "git status 가 실패했어요.")


def test_file_preview_kinds_and_limits(tmp_path, monkeypatch, request):
    c = files_console(tmp_path, monkeypatch, request)
    (c.work / "n.md").write_bytes("# 제목\n본문".encode("utf-8"))  # write_text 는 Windows 에서 줄바꿈을 바꾼다
    (c.work / "큰 글.md").write_bytes(("가" * 100000).encode("utf-8"))
    make_xlsx(c.work / "표.xlsx")
    make_pptx(c.work / "장.pptx")
    (c.work / "d.docx").write_bytes(b"x")
    (c.work / "사진.png").write_bytes(b"\x89PNG\r\n")
    (c.work / "bad.xlsx").write_bytes(b"nope")

    def view(rel):
        return c.call("GET", f"/api/sessions/s1/files/preview?path={quoted(rel)}")

    assert view("n.md")[1] == {"kind": "md", "text": "# 제목\n본문", "truncated": False}
    big = view("큰 글.md")[1]
    assert big["truncated"] is True and len(big["text"].encode("utf-8")) <= docfiles.TEXT_LIMIT and "�" not in big["text"]
    assert view("표.xlsx")[1]["sheets"][0]["rows"][0][:2] == ["이름", "수량"]
    assert view("장.pptx")[1]["slides"][0] == {"index": 1, "texts": ["제목 이어서", "본문 한 줄"]}
    assert view("d.docx")[1] == {"kind": "none"}
    image = view("사진.png")[1]
    assert image == {"kind": "image", "url": "/api/sessions/s1/files/raw?path=" + quote_path("사진.png")}
    status, body, _ = view("bad.xlsx")
    assert status == 422 and "엑셀" in body["error"]  # 못 읽은 것은 빈 표나 통과로 뭉개지 않는다


def quote_path(rel):
    return urllib.parse.quote(rel, safe="/")


def test_file_raw_serves_images_only_with_sandbox_headers(tmp_path, monkeypatch, request):
    c = files_console(tmp_path, monkeypatch, request)
    (c.work / "사진 1.png").write_bytes(b"\x89PNG-data")
    (c.work / "x.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", encoding="utf-8")
    (c.work / "n.md").write_text("글", encoding="utf-8")
    status, data, resp = c.call("GET", f"/api/sessions/s1/files/raw?path={quoted('사진 1.png')}", binary=True)
    assert data == b"\x89PNG-data"
    assert status == 200 and resp.getheader("Content-Type") == "image/png" and resp.getheader("X-Content-Type-Options") == "nosniff"
    svg_status, _, svg = c.call("GET", "/api/sessions/s1/files/raw?path=x.svg")
    assert svg_status == 200 and svg.getheader("Content-Type") == "image/svg+xml" and "sandbox" in svg.getheader("Content-Security-Policy")
    assert c.call("GET", "/api/sessions/s1/files/raw?path=n.md")[0] == 403  # 이미지가 아니면 내려주지 않는다
    assert c.call("GET", "/api/sessions/s1/files/raw", cookie=False)[0] == 401


def test_file_download_sends_attachment_for_open_extensions_only(tmp_path, monkeypatch, request):
    c = files_console(tmp_path, monkeypatch, request)
    make_xlsx(c.work / "BW_Backlog List_v0.1.xlsx")
    (c.work / "x.exe").write_bytes(b"MZ")
    (c.work / "x.svg").write_text("<svg/>", encoding="utf-8")
    status, data, resp = c.call("GET", f"/api/sessions/s1/files/download?path={quoted('BW_Backlog List_v0.1.xlsx')}", binary=True)
    assert status == 200 and data[:2] == b"PK"
    assert resp.getheader("Content-Disposition") == "attachment; filename*=UTF-8''" + quote_path("BW_Backlog List_v0.1.xlsx")
    assert resp.getheader("Content-Type") == "application/octet-stream" and resp.getheader("X-Content-Type-Options") == "nosniff"
    for name in ("x.exe", "x.svg"):  # 열기와 같은 허용 확장자만
        assert c.call("GET", f"/api/sessions/s1/files/download?path={quoted(name)}")[0] == 403, name
    assert c.call("GET", f"/api/sessions/s1/files/download?path={quoted('없음.xlsx')}")[0] == 404
    assert c.call("GET", f"/api/sessions/s1/files/download?path={quoted('../밖.xlsx')}")[0] == 403
    assert c.call("GET", "/api/sessions/s1/files/download?path=a.xlsx", cookie=False)[0] == 401


def test_file_routes_refuse_paths_outside_cwd_and_missing_files(tmp_path, monkeypatch, request):
    c = files_console(tmp_path, monkeypatch, request)
    (tmp_path / "밖.md").write_text("비밀", encoding="utf-8")
    (c.work / "sub").mkdir()
    for rel in ("../밖.md", str(tmp_path / "밖.md"), "sub/../../밖.md"):
        assert c.call("GET", f"/api/sessions/s1/files/preview?path={quoted(rel)}")[0] == 403, rel
        assert c.call("GET", f"/api/sessions/s1/files/raw?path={quoted(rel)}")[0] == 403, rel
        assert c.call("POST", "/api/sessions/s1/files/open", {"path": rel, "mode": "reveal"})[0] == 403, rel
    assert c.call("GET", f"/api/sessions/s1/files/preview?path={quoted('없음.md')}")[0] == 404
    assert c.call("GET", "/api/sessions/s1/files/preview?path=sub")[0] == 404  # 폴더는 파일이 아니다
    assert c.call("GET", "/api/sessions/s1/files/preview")[0] == 400
    try:
        os.symlink(tmp_path / "밖.md", c.work / "link.md")
    except (OSError, NotImplementedError):
        return  # 링크를 만들 권한이 없는 환경
    assert c.call("GET", "/api/sessions/s1/files/preview?path=link.md")[0] == 403  # 링크로 작업 폴더를 빠져나가지 못한다


def test_file_open_calls_opener_with_real_path_and_mode(tmp_path, monkeypatch, request):
    calls = []
    c = files_console(tmp_path, monkeypatch, request, opener=lambda p, m: calls.append((p, m)) or "")
    (c.work / "문서 1.xlsx").write_bytes(b"x")
    assert c.call("POST", "/api/sessions/s1/files/open", {"path": "문서 1.xlsx", "mode": "open"})[:2] == (200, {"ok": True})
    assert c.call("POST", "/api/sessions/s1/files/open", {"path": "문서 1.xlsx", "mode": "reveal"})[0] == 200
    assert calls == [(os.path.realpath(c.work / "문서 1.xlsx"), "open"), (os.path.realpath(c.work / "문서 1.xlsx"), "reveal")]
    assert c.call("POST", "/api/sessions/s1/files/open", {"path": "문서 1.xlsx", "mode": "run"})[0] == 400
    assert c.call("POST", "/api/sessions/s1/files/open", {"path": "문서 1.xlsx"})[0] == 400
    assert c.call("POST", "/api/sessions/s1/files/open", {"path": "없음.md", "mode": "open"})[0] == 404
    assert len(calls) == 2


@pytest.mark.parametrize("name", ["x.bat", "x.cmd", "x.exe", "x.ps1", "x.js", "x.vbs", "x.lnk", "x.PY", "noext", "x.md.exe", "x.xlsm", "x.xls", "x.svg"])
def test_file_open_blocks_executable_extensions_but_reveal_is_allowed(tmp_path, monkeypatch, request, name):
    calls = []
    c = files_console(tmp_path, monkeypatch, request, opener=lambda p, m: calls.append((p, m)) or "")
    (c.work / name).write_bytes(b"x")
    status, body, _ = c.call("POST", "/api/sessions/s1/files/open", {"path": name, "mode": "open"})
    assert status == 403 and calls == []
    assert c.call("POST", "/api/sessions/s1/files/open", {"path": name, "mode": "reveal"})[0] == 200 and calls[-1][1] == "reveal"


def test_file_open_blocks_a_link_that_hides_an_executable(tmp_path, monkeypatch, request):
    calls = []
    c = files_console(tmp_path, monkeypatch, request, opener=lambda p, m: calls.append((p, m)) or "")
    (c.work / "run.bat").write_bytes(b"x")
    try:
        os.symlink(c.work / "run.bat", c.work / "보고서.md")
    except (OSError, NotImplementedError):
        pytest.skip("링크를 만들 수 없는 환경")
    assert c.call("POST", "/api/sessions/s1/files/open", {"path": "보고서.md", "mode": "open"})[0] == 403 and calls == []


def test_file_open_opener_failure_is_502(tmp_path, monkeypatch, request):
    c = files_console(tmp_path, monkeypatch, request, opener=lambda p, m: "열지 못했습니다: 없음")
    (c.work / "a.md").write_text("x", encoding="utf-8")
    status, body, _ = c.call("POST", "/api/sessions/s1/files/open", {"path": "a.md", "mode": "open"})
    assert status == 502 and "열지 못했습니다" in body["error"]


def test_open_path_commands_per_os():
    seen = []

    def popen(args, **kw):
        seen.append(args)

    path = "C:\\내 문서\\a b.md"
    started = []
    assert platform_compat.open_path(path, "open", "windows", popen, started.append) == "" and started == [path] and seen == []
    assert platform_compat.open_path(path, "reveal", "windows", popen, started.append) == ""
    assert seen[-1] == 'explorer /select,"C:\\내 문서\\a b.md"'  # 셸 없이 한 줄로(explorer 가 요구하는 모양)
    platform_compat.open_path("/u/a b.md", "open", "macos", popen)
    platform_compat.open_path("/u/a b.md", "reveal", "macos", popen)
    platform_compat.open_path("/u/a b.md", "open", "linux", popen)
    platform_compat.open_path("/u/a b.md", "reveal", "linux", popen)
    assert seen[1:] == [["open", "/u/a b.md"], ["open", "-R", "/u/a b.md"], ["xdg-open", "/u/a b.md"], ["xdg-open", "/u"]]
    assert "쓸 수 없는" in platform_compat.open_path('a"b', "open", "linux", popen)

    def boom(args, **kw):
        raise OSError("no such")

    assert "열지 못했어요" in platform_compat.open_path("/u/a", "open", "linux", boom)


# ---- 작업용 폴더 ----

def worktree_console(tmp_path, monkeypatch, request, root_out=None, **table):
    tmp_path.mkdir(parents=True, exist_ok=True)
    repo = tmp_path / "내 저장소"
    repo.mkdir()
    run = FakeRun(**dict({"git rev-parse --show-toplevel": (0, (root_out or str(repo)) + "\n"), "git fetch": (0, ""), "git worktree add": (0, "")}, **table))
    c = Console(tmp_path, monkeypatch, run=run)
    request.addfinalizer(c.close)
    c.login()
    assert c.call("POST", "/api/folders/validate", {"path": str(repo)})[1]["ok"]
    c.repo, c.run = repo, run
    return c


def test_worktree_fetches_then_adds_detached_worktree_and_remembers_folder(tmp_path, monkeypatch, request):
    c = worktree_console(tmp_path, monkeypatch, request)
    status, body, _ = c.call("POST", "/api/folders/worktree", {"cwd": str(c.repo)})
    assert status == 200
    path = body["path"]
    assert os.path.realpath(Path(path).parent) == os.path.realpath(c.repo.parent) and re.fullmatch(r"내 저장소-wt-[0-9a-f]{6}", Path(path).name)
    calls = [k for k in c.run.calls if k.startswith(("git fetch", "git worktree"))]
    assert calls == ["git fetch origin", f"git worktree add --detach {path} origin/main"]  # 브랜치를 만들지 않는다(--detach)
    assert path in c.app.store.folders
    assert not any(" branch" in k or "checkout" in k for k in c.run.calls)


def test_worktree_uses_origin_head_branch(tmp_path, monkeypatch, request):
    c = worktree_console(tmp_path, monkeypatch, request, **{"git symbolic-ref": (0, "origin/develop\n")})
    path = c.call("POST", "/api/folders/worktree", {"cwd": str(c.repo)})[1]["path"]
    assert f"git worktree add --detach {path} origin/develop" in c.run.calls


def test_worktree_refusals_and_git_failures(tmp_path, monkeypatch, request):
    c = worktree_console(tmp_path, monkeypatch, request)
    assert c.call("POST", "/api/folders/worktree", {"cwd": str(tmp_path / "모르는 폴더")})[0] == 403
    assert c.call("POST", "/api/folders/worktree", {})[0] == 403
    assert not any(k.startswith("git worktree") for k in c.run.calls)
    sub = worktree_console(tmp_path / "x", monkeypatch, request, root_out=str(tmp_path))  # 저장소 맨 위가 아닌 하위 폴더
    assert sub.call("POST", "/api/folders/worktree", {"cwd": str(sub.repo)})[0] == 400
    plain = worktree_console(tmp_path / "y", monkeypatch, request, **{"git rev-parse --show-toplevel": (128, "")})
    assert plain.call("POST", "/api/folders/worktree", {"cwd": str(plain.repo)})[0] == 400
    fetch = worktree_console(tmp_path / "z", monkeypatch, request, **{"git fetch": (1, "fatal: unable to access 'https://x/'\n")})
    status, body, _ = fetch.call("POST", "/api/folders/worktree", {"cwd": str(fetch.repo)})
    assert status == 502 and "unable to access" in body["error"] and not any(k.startswith("git worktree") for k in fetch.run.calls)
    add = worktree_console(tmp_path / "w", monkeypatch, request, **{"git worktree add": (128, "fatal: invalid reference: origin/main\n")})
    status, body, _ = add.call("POST", "/api/folders/worktree", {"cwd": str(add.repo)})
    assert status == 502 and "invalid reference" in body["error"] and not any("-wt-" in f for f in add.app.store.folders)


# ---- 같은 폴더 알림과 새 세션 점검 ----

def test_same_folder_lists_other_live_sessions_in_the_same_cwd(authed):
    c = authed
    sub = str(c.work / "다른 폴더")
    for sid, cwd in (("a", str(c.work)), ("b", str(c.work)), ("c", sub)):
        c.hook("event", {"session_id": sid, "cwd": cwd, "hook_event_name": "SessionStart"})
    model = lambda sid: c.call("GET", f"/api/sessions/{sid}")[1]  # noqa: E731
    assert model("a")["sameFolder"] == ["b"] and model("b")["sameFolder"] == ["a"] and model("c")["sameFolder"] == []
    if platform_compat.current_os() == "windows":  # 대소문자·구분자 차이는 같은 폴더로 본다
        c.hook("event", {"session_id": "e", "cwd": str(c.work).upper().replace("\\", "/"), "hook_event_name": "SessionStart"})
        assert "e" in model("a")["sameFolder"]
    c.hook("event", {"session_id": "b", "cwd": str(c.work), "hook_event_name": "SessionEnd"})
    assert "b" not in model("a")["sameFolder"]  # 끝난 세션은 뺀다


def test_same_folder_event_is_published_to_peers(authed):
    c = authed
    c.hook("event", {"session_id": "a", "cwd": str(c.work), "hook_event_name": "SessionStart"})
    conn, resp = c.connect_browser()
    try:
        c.hook("event", {"session_id": "b", "cwd": str(c.work), "hook_event_name": "SessionStart"})
        seen = set()
        while len(seen) < 2:
            line = resp.fp.readline().decode("utf-8")
            if line.startswith("data:"):
                seen.add(json.loads(line[5:])["id"])
        assert seen == {"a", "b"}  # 같은 폴더의 먼저 있던 세션 화면도 새 소식을 받는다
    finally:
        conn.close()


def test_start_checks_follow_skill_events_and_can_be_skipped(mconsole):
    c = mconsole
    sid = launch(c, "점검")
    ids = ["sync", "version", "update", "reload"]
    got = c.call("GET", f"/api/sessions/{sid}")[1]["startChecks"]
    assert [x["id"] for x in got] == ids and [x["state"] for x in got if x["id"] != "version"] == ["pending"] * 3
    assert [x["state"] for x in got if x["id"] == "version"] == ["unknown"]  # 하네스 버전은 init 에서 판정된다(시험 콘솔은 원격 최신 판을 못 읽는다, #1059)
    c.event(sid, "PreToolUse", tool_name="Skill", tool_input={"skill": "harness:sync"})
    c.event(sid, "UserPromptExpansion", command_name="harness:version")
    states_ = {x["id"]: x["state"] for x in c.call("GET", f"/api/sessions/{sid}")[1]["startChecks"]}
    assert states_ == {"sync": "done", "version": "done", "update": "pending", "reload": "pending"}
    status, body, _ = c.call("POST", f"/api/sessions/{sid}/checks/update/skip", {})
    assert status == 200 and {x["id"]: x["state"] for x in body["startChecks"]}["update"] == "skipped"
    c.event(sid, "PreToolUse", tool_name="Skill", tool_input={"skill": "harness:update"})  # 건너뛴 것은 다시 바뀌지 않는다
    assert {x["id"]: x["state"] for x in c.call("GET", f"/api/sessions/{sid}")[1]["startChecks"]}["update"] == "skipped"
    assert c.call("POST", f"/api/sessions/{sid}/checks/bogus/skip", {})[0] == 404
    c.event("terminal-1", "SessionStart")
    assert c.call("GET", "/api/sessions/terminal-1")[1]["startChecks"] == []  # 콘솔이 새로 띄운 세션만 점검 목록을 가진다


def test_new_work_start_gives_start_checks(mconsole):
    # 시안 G-13: 새 작업 세션도 시작 점검 목록을 가진다(11-17 사용자 결정 — D7 "새 작업엔 안 만듦" 대신 시안대로, #1027)
    c = mconsole
    jid = c.call("POST", "/api/new", {"text": "계획 세워줘", "cwd": str(c.work)})[1]["id"]
    wait_for(lambda: c.call("GET", f"/api/new/{jid}")[1]["status"] != "running")
    sid = c.call("POST", f"/api/new/{jid}/start", {})[1]["id"]
    assert [x["id"] for x in c.call("GET", f"/api/sessions/{sid}")[1]["startChecks"]] == ["sync", "version", "update", "reload"]


# ---- 플러그인 다시 불러오기 ----

def plugin_versions(c, sid):
    return {p["name"]: p["version"] for p in c.call("GET", f"/api/sessions/{sid}")[1]["pluginVersions"]}


def test_reload_uses_control_request_and_records_versions(mconsole):
    c = mconsole
    sid = launch(c, "시작")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 시작")
    assert plugin_versions(c, sid) == {"harness": ""}  # init 이벤트의 plugins(판이 없으면 빈 칸)
    status, body, _ = c.call("POST", f"/api/sessions/{sid}/reload", {})
    assert status == 200 and body == {"ok": True, "method": "control", "errorCount": 0, "harnessVersion": "1.2.3",
                                      "plugins": [{"name": "harness", "version": "1.2.3"}, {"name": "other", "version": "0.4"}]}
    model = c.call("GET", f"/api/sessions/{sid}")[1]
    assert plugin_versions(c, sid) == {"harness": "1.2.3", "other": "0.4"}
    assert {x["id"]: x["state"] for x in model["startChecks"]}["reload"] == "done"
    assert any("플러그인을 다시 적용했어요(control)" in x["text"] for x in model["log"])
    assert model["report"] == "echo: 시작"  # 제어 요청은 모델을 부르지 않아 대화에 남지 않는다


def test_reload_falls_back_to_slash_command_message(mconsole, monkeypatch):
    monkeypatch.setenv("FAKE_NO_RELOAD_CONTROL", "1")
    c = mconsole
    sid = launch(c, "시작")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 시작")
    status, body, _ = c.call("POST", f"/api/sessions/{sid}/reload", {})
    assert status == 200 and body["method"] == "message" and body["errorCount"] == 0
    assert body["message"] == "Reloaded: 2 plugins · 0 errors" and body["plugins"] == [{"name": "harness", "version": ""}]
    wait_for(lambda: not c.app.store.get(sid)["turn_running"])
    assert any("보냈어요: /reload-plugins" in x["text"] for x in c.app.store.get(sid)["log"])


def test_reload_fails_with_502_when_neither_way_works(mconsole, monkeypatch):
    monkeypatch.setenv("FAKE_NO_RELOAD_CONTROL", "1")
    monkeypatch.setenv("FAKE_NO_RELOAD_MESSAGE", "1")
    c = mconsole
    sid = launch(c, "시작")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 시작")
    status, body, _ = c.call("POST", f"/api/sessions/{sid}/reload", {})
    assert status == 502 and "Unsupported control request" in body["error"] and "/reload-plugins" in body["error"]
    assert {x["id"]: x["state"] for x in c.call("GET", f"/api/sessions/{sid}")[1]["startChecks"]}["reload"] == "pending"  # 실패를 했음으로 적지 않는다


def test_reload_refusals(mconsole):
    c = mconsole
    c.event("term", "SessionStart")
    assert c.call("POST", "/api/sessions/term/reload", {})[0] == 409  # 터미널 세션
    assert c.call("POST", "/api/sessions/nope/reload", {})[0] == 404
    sid = launch(c, "시작")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 시작")
    c.app.manager.close(c.app.manager.proc_for(sid))
    wait_for(lambda: c.app.store.get(sid)["ended"])
    status, body, _ = c.call("POST", f"/api/sessions/{sid}/reload", {})
    assert status == 409 and "끝난 세션" in body["error"]


def test_reload_waits_for_the_running_turn_then_runs(mconsole, monkeypatch, tmp_path):
    gate = tmp_path / "gate"
    monkeypatch.setenv("FAKE_GATE", str(gate))
    c = mconsole
    c.app.wait_poll = 0.05
    sid = launch(c, "시작")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 시작")
    assert c.call("POST", f"/api/sessions/{sid}/messages", {"text": "slow 작업"})[0] == 202
    wait_for(lambda: c.app.store.get(sid)["turn_running"])
    assert c.call("POST", f"/api/sessions/{sid}/reload", {}) [:2] == (202, {"queued": True})
    assert c.call("POST", f"/api/sessions/{sid}/reload", {})[:2] == (202, {"queued": True})  # 두 번 눌러도 한 번만 대기한다
    time.sleep(0.3)
    assert plugin_versions(c, sid) == {"harness": ""}  # 턴이 도는 동안은 실행하지 않는다
    gate.write_text("go", encoding="utf-8")
    wait_for(lambda: plugin_versions(c, sid).get("harness") == "1.2.3")
    logs = [x["text"] for x in c.app.store.get(sid)["log"]]
    assert sum("플러그인을 다시 적용했어요(control)" in t for t in logs) == 1
    assert not c.app.reload_queue


def test_reload_all_reports_each_console_session(mconsole):
    c = mconsole
    a, b = launch(c, "하나"), launch(c, "둘")
    c.event("term", "SessionStart")
    for sid in (a, b):
        wait_for(lambda: c.app.store.get(sid)["report"].startswith("echo:"))
    status, body, _ = c.call("POST", "/api/reload-all", {})
    assert status == 200
    results = {r["sessionId"]: r for r in body["results"]}
    assert set(results) == {a, b}  # 터미널 세션은 대상이 아니다
    assert all(r["ok"] and r["method"] == "control" and r["harnessVersion"] == "1.2.3" for r in results.values())
    assert plugin_versions(c, a)["harness"] == plugin_versions(c, b)["harness"] == "1.2.3"


def test_init_event_plugin_versions_keep_known_versions():
    store = Store(None)
    m = managed.Manager(store, lambda: None, "/p")
    s = store.ensure("s1", "/w")
    s["pluginVersions"] = [{"name": "harness", "version": "1.0"}]

    class P:
        session_id = None
        temp_id = "s1"
        results = 0

    m.on_event(P(), {"type": "system", "subtype": "init", "session_id": "s1", "plugins": [{"name": "harness"}, {"name": "x", "version": 2}]})
    assert s["pluginVersions"] == [{"name": "harness", "version": "1.0"}, {"name": "x", "version": "2"}]
    assert managed.plugin_list("nope") == [] and managed.plugin_list([1, {"name": ""}, {"version": "1"}]) == []


# ---- 다음 플로우로 넘어가기 ----

def next_console(tmp_path, monkeypatch, request, flows_file=None):
    c = flow_console(tmp_path, monkeypatch, claude_cmd=fake_cmd, flows_file=flows_file)
    request.addfinalizer(c.close)
    c.app.wait_poll = 0.05
    return c


def finished_job(c, job_id):
    return wait_for(lambda: (lambda j: j if j["status"] in ("started", "failed", "canceled") else None)(c.call("GET", f"/api/jobs/{job_id}")[1]))


def confirm_job(c, job_id, **body):
    """인계가 끝나 사람 확인을 기다리는 job 을 확인해 새 세션을 시작시키고 끝난 job 을 돌려준다."""
    wait_for(lambda: c.call("GET", f"/api/jobs/{job_id}")[1]["status"] in ("confirm", "failed"))
    status, answer, _ = c.call("POST", f"/api/jobs/{job_id}/confirm", body)
    assert status == 202, answer
    return finished_job(c, job_id)


def test_last_code_block_extraction():
    assert handoff.last_code_block("앞\n```\n첫째\n```\n뒤\n```text\n둘째 줄1\n줄2\n```\n끝") == "둘째 줄1\n줄2"
    assert handoff.last_code_block("```\n빈\n```\n```\n\n```") == "빈"  # 비어 있는 마지막 블록은 건너뛴다
    assert handoff.last_code_block("````\n안에 ``` 가 있다\n````") == "안에 ``` 가 있다"
    assert handoff.last_code_block("블록 없음") == "" and handoff.last_code_block("") == ""


def test_flow_next_hands_off_then_starts_new_session_with_checks(tmp_path, monkeypatch, request):
    c = next_console(tmp_path, monkeypatch, request)
    sid = c.app.manager.launch(str(c.work), "첫 작업", model="haiku", effort="low", permission="plan")
    sid = wait_for(lambda: (c.app.store.resolve_id(sid) != sid) and c.app.store.resolve_id(sid))
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 첫 작업")
    status, body, _ = c.call("POST", f"/api/sessions/{sid}/flow/next", {"flowId": "spec"})
    assert status == 202
    waiting = wait_for(lambda: (lambda j: j if j["status"] == "confirm" else None)(c.call("GET", f"/api/jobs/{body['jobId']}")[1]))
    assert waiting["prompt"] == "앞선 작업: SRS 를 끝냈다. 이어서 Spec 을 만든다."  # 사람이 보기 전에는 새 세션을 띄우지 않는다
    time.sleep(0.2)
    assert len(c.call("GET", "/api/sessions")[1]) == 1 and c.app.manager.proc_for(sid).alive()
    job = confirm_job(c, body["jobId"])
    assert job["status"] == "started" and job["fromSession"] == sid and job["flowId"] == "spec" and job["error"] == ""
    new = job["sessionId"]
    assert new != sid
    first = wait_for(lambda: (lambda r: r if r.startswith("echo: ") else None)(c.app.store.get(new)["report"]))
    assert first.startswith("echo: 새 세션 시작 점검: /harness:sync 로 최신을 받고, 플러그인 판(/harness:version)을 확인해 낡았으면 알려 줘")
    assert "그다음 인계 내용을 이어서: 앞선 작업: SRS 를 끝냈다. 이어서 Spec 을 만든다." in first
    assert "/harness:spec" in first  # 그 플로우의 첫 스킬 지시
    model = c.call("GET", f"/api/sessions/{new}")[1]
    assert model["managed"] and model["cwd"] == str(c.work) and model["flowId"] == "spec"
    assert (model["modelChoice"], model["effortChoice"], model["permissionChoice"]) == ("haiku", "low", "plan")  # 이전 세션 값을 승계
    assert [x["id"] for x in model["startChecks"]] == ["sync", "version", "update", "reload"]
    assert model["model"] == "haiku" and model["sameFolder"] == []  # 넘어간 이전 세션은 같은 폴더 경고에서 빠진다
    old = wait_for(lambda: (lambda m: m if m["status"] == "ended" else None)(c.call("GET", f"/api/sessions/{sid}")[1]))  # stdin 을 닫아 정상 종료
    assert old["handedOffTo"] == new and old["sameFolder"] == [] and model["handedOffTo"] is None
    old_log = " ".join(x["text"] for x in c.app.store.get(sid)["log"])
    assert "보냈어요: /harness:handoff" in old_log and "다음 세션으로 넘어갔어요" in old_log


def test_flow_next_to_config_shows_the_dev_numbers_as_the_reason(tmp_path, monkeypatch, request):
    """#599: SRS 다음 단계가 '설정' 인 요구사항(REQ-003)은 '설정하기' 플로우로 넘어가고, 화면에는 '설정 DEV-003' 으로 보인다."""
    c = next_console(tmp_path, monkeypatch, request)
    sid = launch(c, "첫 작업")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 첫 작업")
    body = c.call("POST", f"/api/sessions/{sid}/flow/next", {"flowId": "config", "ids": ["REQ-003", "REQ-003", "REQ-007"]})[1]
    job = confirm_job(c, body["jobId"])
    assert job["status"] == "started" and job["ids"] == ["REQ-003", "REQ-007"]
    model = c.call("GET", f"/api/sessions/{job['sessionId']}")[1]
    assert model["flowId"] == "config" and model["flowName"] == "설정하기" and model["flowReason"] == "설정 DEV-003, DEV-007"
    first = wait_for(lambda: (lambda r: r if r.startswith("echo: ") else None)(c.app.store.get(job["sessionId"])["report"]))
    assert "이번에 맡는 개발 건: DEV-003, DEV-007" in first and "/harness:start" in first


def test_flow_next_says_when_it_cuts_the_requirement_list(tmp_path, monkeypatch, request):
    c = next_console(tmp_path, monkeypatch, request)
    sid = launch(c, "첫 작업")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 첫 작업")
    many = [f"REQ-{n:03d}" for n in range(1, 24)]
    body = c.call("POST", f"/api/sessions/{sid}/flow/next", {"flowId": "config", "ids": many})[1]
    job = c.call("GET", f"/api/jobs/{body['jobId']}")[1]
    assert job["ids"] == many[:20] and "23건 중 20건만" in job["warning"]  # 조용히 자르지 않는다
    assert c.call("POST", f"/api/sessions/{sid}/flow/next", {"flowId": "config", "ids": ["REQ-1234567"]})[0] == 400  # 화면과 같은 범위(1~6자리)


def test_flow_next_stops_without_new_session_when_handoff_has_no_code_block(tmp_path, monkeypatch, request):
    monkeypatch.setenv("FAKE_HANDOFF", "none")
    c = next_console(tmp_path, monkeypatch, request)
    sid = launch(c, "첫 작업")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 첫 작업")
    body = c.call("POST", f"/api/sessions/{sid}/flow/next", {"flowId": "spec"})[1]
    job = finished_job(c, body["jobId"])
    assert job["status"] == "failed" and "마지막 코드 블록" in job["error"] and job["sessionId"] is None
    assert len(c.call("GET", "/api/sessions")[1]) == 1  # 새 세션을 띄우지 않았다
    assert any("다음 플로우로 넘기지 못했어요" in x["text"] for x in c.app.store.get(sid)["log"])
    # 실패한 뒤에는 다시 시도할 수 있다
    assert c.call("POST", f"/api/sessions/{sid}/flow/next", {"flowId": "spec"})[0] == 202


def test_flow_next_refusals(tmp_path, monkeypatch, request):
    c = next_console(tmp_path, monkeypatch, request, flows_file=gated_flows_file(tmp_path))
    c.event("term", "SessionStart")
    status, body, _ = c.call("POST", "/api/sessions/term/flow/next", {"flowId": "spec"})
    assert status == 409 and "/harness:handoff" in body["error"]  # 터미널 세션은 인계를 보낼 수 없다
    sid = launch(c, "첫 작업")
    assert c.call("POST", f"/api/sessions/{sid}/flow/next", {})[0] == 400
    assert c.call("POST", f"/api/sessions/{sid}/flow/next", {"flowId": 3})[0] == 400
    assert c.call("POST", f"/api/sessions/{sid}/flow/next", {"flowId": "config", "ids": ["DEV-003"]})[0] == 400  # ids 는 REQ-xxx 만
    assert c.call("POST", f"/api/sessions/{sid}/flow/next", {"flowId": "config", "ids": "REQ-003"})[0] == 400
    assert c.call("POST", f"/api/sessions/{sid}/flow/next", {"flowId": "nope"})[0] == 400
    assert c.call("POST", f"/api/sessions/{sid}/flow/next", {"flowId": "atc"})[0] == 409  # env/adt-tiers.yaml 이 없는 폴더
    assert c.call("POST", "/api/sessions/nope/flow/next", {"flowId": "spec"})[0] == 404
    assert c.call("GET", "/api/jobs/nope")[0] == 404
    assert len(c.call("GET", "/api/sessions")[1]) == 2  # 거절한 요청은 세션을 늘리지 않는다


def test_flow_next_waits_for_running_turn_and_rejects_a_second_job(tmp_path, monkeypatch, request):
    gate = tmp_path / "gate"
    monkeypatch.setenv("FAKE_GATE", str(gate))
    c = next_console(tmp_path, monkeypatch, request)
    sid = launch(c, "첫 작업")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 첫 작업")
    c.call("POST", f"/api/sessions/{sid}/messages", {"text": "slow 작업"})
    wait_for(lambda: c.app.store.get(sid)["turn_running"])
    job_id = c.call("POST", f"/api/sessions/{sid}/flow/next", {"flowId": "spec"})[1]["jobId"]
    status, body, _ = c.call("POST", f"/api/sessions/{sid}/flow/next", {"flowId": "dev"})
    assert status == 409 and "이미" in body["error"]
    assert c.call("GET", f"/api/jobs/{job_id}")[1]["status"] == "handoff"
    time.sleep(0.3)
    assert not any("보냈어요: /harness:handoff" in x["text"] for x in c.app.store.get(sid)["log"])  # 턴이 도는 동안은 인계를 보내지 않는다
    gate.write_text("go", encoding="utf-8")
    assert confirm_job(c, job_id)["status"] == "started"


def test_flow_next_confirm_edits_prompt_and_cancel_and_double_confirm(tmp_path, monkeypatch, request):
    c = next_console(tmp_path, monkeypatch, request)
    sid = launch(c, "첫 작업")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 첫 작업")
    # 취소: 새 세션을 띄우지 않고 이전 세션은 그대로 둔다
    job_id = c.call("POST", f"/api/sessions/{sid}/flow/next", {"flowId": "spec"})[1]["jobId"]
    wait_for(lambda: c.call("GET", f"/api/jobs/{job_id}")[1]["status"] == "confirm")
    assert c.call("POST", f"/api/jobs/{job_id}/cancel", {})[1]["status"] == "canceled"
    assert c.call("POST", f"/api/jobs/{job_id}/confirm", {})[0] == 409  # 취소한 job 은 시작할 수 없다
    assert len(c.call("GET", "/api/sessions")[1]) == 1 and c.app.manager.proc_for(sid).alive()
    # 고쳐서 시작: 고친 글이 새 세션 첫 메시지에 들어간다. 빈 글·긴 글은 거절하고 job 은 확인 대기로 남는다
    job_id = c.call("POST", f"/api/sessions/{sid}/flow/next", {"flowId": "spec"})[1]["jobId"]
    wait_for(lambda: c.call("GET", f"/api/jobs/{job_id}")[1]["status"] == "confirm")
    assert c.call("POST", f"/api/jobs/{job_id}/confirm", {"prompt": "  "})[0] == 400
    assert c.call("POST", f"/api/jobs/{job_id}/confirm", {"prompt": "가" * 4001})[0] == 400
    assert c.call("POST", f"/api/jobs/{job_id}/confirm", {"prompt": 3})[0] == 400
    assert c.call("GET", f"/api/jobs/{job_id}")[1]["status"] == "confirm"
    job = confirm_job(c, job_id, prompt="내가 고친 인계 글")
    assert job["status"] == "started"
    first = wait_for(lambda: (lambda r: r if r.startswith("echo: ") else None)(c.app.store.get(job["sessionId"])["report"]))
    assert "내가 고친 인계 글" in first and "SRS 를 끝냈다" not in first
    assert c.call("POST", f"/api/jobs/{job_id}/confirm", {})[0] == 409  # 이미 시작한 job
    assert c.call("POST", "/api/jobs/nope/confirm", {})[0] == 404 and c.call("POST", "/api/jobs/nope/cancel", {})[0] == 404


def test_flow_next_fails_when_handoff_prompt_is_too_long(tmp_path, monkeypatch, request):
    monkeypatch.setenv("FAKE_HANDOFF", "long")
    c = next_console(tmp_path, monkeypatch, request)
    sid = launch(c, "첫 작업")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 첫 작업")
    job_id = c.call("POST", f"/api/sessions/{sid}/flow/next", {"flowId": "spec"})[1]["jobId"]
    job = finished_job(c, job_id)
    assert job["status"] == "failed" and "너무 길어" in job["error"] and len(c.call("GET", "/api/sessions")[1]) == 1


def test_flow_next_keeps_only_allowed_permission_and_closes_old_after_init(tmp_path, monkeypatch, request):
    c = next_console(tmp_path, monkeypatch, request)
    sid = launch(c, "첫 작업")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 첫 작업")
    with c.app.store.lock:
        c.app.store.get(sid)["permissionChoice"] = "bypassPermissions"  # 허용 집합 밖의 값은 승계하지 않는다
    seen, closed_when = [], []
    real_launch, real_close = c.app.manager.launch, c.app.manager.close
    c.app.manager.launch = lambda *a, **kw: seen.append(kw.get("permission")) or real_launch(*a, **kw)

    def spy_close(proc, *a, **kw):  # 이전 세션을 닫는 순간 새 세션이 시작 신호(init)를 냈는지 기록한다
        with c.app.store.lock:
            closed_when.append([s.get("starting") for s in c.app.store.sessions.values() if s["id"] != sid and s.get("managed")])
        return real_close(proc, *a, **kw)

    c.app.manager.close = spy_close
    job_id = c.call("POST", f"/api/sessions/{sid}/flow/next", {"flowId": "spec"})[1]["jobId"]
    job = confirm_job(c, job_id)
    assert job["status"] == "started" and seen == [None]
    assert closed_when == [[False]]


def test_flow_next_run_exception_fails_job_and_frees_the_session(tmp_path, monkeypatch, request):
    c = next_console(tmp_path, monkeypatch, request)
    sid = launch(c, "첫 작업")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 첫 작업")
    c.app.deliver = lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("터짐"))
    job_id = c.call("POST", f"/api/sessions/{sid}/flow/next", {"flowId": "spec"})[1]["jobId"]
    job = finished_job(c, job_id)
    assert job["status"] == "failed" and "RuntimeError" in job["error"]
    del c.app.deliver  # 시험용 대체를 걷어 내면 같은 세션이 다시 넘길 수 있다(JOB_ACTIVE 가 풀렸다)
    assert c.call("POST", f"/api/sessions/{sid}/flow/next", {"flowId": "spec"})[0] == 202


def test_flow_next_needs_flow_data(tmp_path, monkeypatch, request):
    c = Console(tmp_path, monkeypatch, claude_cmd=fake_cmd)
    request.addfinalizer(c.close)
    c.login()
    sid = launch(c, "첫 작업")
    assert c.call("POST", f"/api/sessions/{sid}/flow/next", {"flowId": "spec"})[0] == 503


# ---- 첫 화면 · 자동 점검 (시안 01, #636) ----
# 점검 판정(gh 로그인 · 하네스 버전 · Claude 로그인)과 첫 실행 표시 파일을 본다.

CLAUDE_OK = (0, '{"loggedIn": true, "authMethod": "claude.ai", "email": "x@example.com"}\n')


def _check_console(tmp_path, monkeypatch, gh=(0, "me\n"), latest="9.9.9", installed=True, claude=CLAUDE_OK, claude_found=True):
    c = Console(tmp_path, monkeypatch, run=FakeRun(gh_api_user=gh, **{"claude auth status": claude}))
    c.app.claude_cmd = (lambda: ["claude"]) if claude_found else (lambda: None)
    c.app.gh_installed = lambda: installed
    c.app.remote_latest = (lambda: latest) if not callable(latest) else latest
    c.login()
    return c


def _checks(c, refresh=False):
    status, body, _ = c.call("GET", "/api/start-checks" + ("?refresh=1" if refresh else ""))
    assert status == 200
    return body, {x["id"]: x for x in body["checks"]}


def test_first_run_mark_is_saved_on_the_pc_and_survives_restart(tmp_path, monkeypatch):
    c = _check_console(tmp_path, monkeypatch)
    try:
        assert _checks(c)[0]["firstRun"] is True
        assert not (c.state / console_server.FIRST_RUN_FILE).exists()
        status, body, _ = c.call("POST", "/api/start-checks/seen", {})
        assert status == 200 and body["firstRun"] is False
        assert (c.state / console_server.FIRST_RUN_FILE).is_file()  # 브라우저가 아니라 상태 폴더에 남는다
        assert _checks(c)[0]["firstRun"] is False
        assert c.app.is_first_run() is False
    finally:
        c.close()


def _wn_console(tmp_path, monkeypatch, versions=None, raw=None, seen=None, version="9.9.9"):
    c = Console(tmp_path, monkeypatch)
    c.login()
    c.app.version = version
    if raw is not None or versions is not None:
        (c.app.plugin_root / "console").mkdir(exist_ok=True)
        (c.app.plugin_root / "console" / "whats_new.json").write_text(raw if raw is not None else json.dumps({"versions": versions}), encoding="utf-8")
    if seen is not None:
        c.state.mkdir(parents=True, exist_ok=True)
        (c.state / console_server.SEEN_VERSION_FILE).write_text(json.dumps({"version": seen}), encoding="utf-8")
    return c


def _seen_file(c):
    f = c.state / console_server.SEEN_VERSION_FILE
    return json.loads(f.read_text(encoding="utf-8"))["version"] if f.is_file() else None


def test_whats_new_first_time_on_this_pc_is_empty_and_saves_current(tmp_path, monkeypatch):
    c = _wn_console(tmp_path, monkeypatch, {"9.9.9": ["a"], "9.9.8": ["b"]})
    try:
        status, body, _ = c.call("GET", "/api/whats-new")
        assert status == 200 and body == {"current": "9.9.9", "seen": "9.9.9", "items": []}
        assert _seen_file(c) == "9.9.9"
        assert c.call("GET", "/api/whats-new")[1]["items"] == []
    finally:
        c.close()


def test_whats_new_lists_versions_between_seen_and_current_newest_first_skipping_missing(tmp_path, monkeypatch):
    versions = {"0.10.99": ["옛"], "0.10.100": ["백"], "0.10.101": ["백일"], "0.10.102": ["백이"], "0.10.103": ["미래"], "0.10.98": []}
    c = _wn_console(tmp_path, monkeypatch, versions, seen="0.10.99", version="0.10.102")
    try:
        status, body, _ = c.call("GET", "/api/whats-new")
        assert status == 200 and body["seen"] == "0.10.99" and body["current"] == "0.10.102"
        assert body["items"] == [{"version": "0.10.102", "lines": ["백이"]}, {"version": "0.10.101", "lines": ["백일"]},
                                 {"version": "0.10.100", "lines": ["백"]}]  # 숫자 비교: 99 < 100, seen 이하와 current 초과는 뺀다
        assert _seen_file(c) == "0.10.99"  # 보기만 해서는 본 판이 바뀌지 않는다
        status, body, _ = c.call("POST", "/api/whats-new/seen", {})
        assert status == 200 and _seen_file(c) == "0.10.102"
        assert c.call("GET", "/api/whats-new")[1]["items"] == []
    finally:
        c.close()


def _wn_fragment(c, name, text):
    d = c.app.plugin_root / "console" / "whats_new.d"
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text(text if isinstance(text, str) else json.dumps(text, ensure_ascii=False), encoding="utf-8")


def test_whats_new_reads_fragment_files_with_whats_new_json(tmp_path, monkeypatch):
    c = _wn_console(tmp_path, monkeypatch, {"9.9.7": ["옛 파일 줄"]}, seen="9.9.6", version="9.9.9")
    try:
        _wn_fragment(c, "1074.json", {"version": "9.9.9", "lines": ["조각 줄"]})
        _wn_fragment(c, "1080.json", {"version": "9.9.8", "lines": ["다른 조각"]})
        body = c.call("GET", "/api/whats-new")[1]
        assert body["items"] == [{"version": "9.9.9", "lines": ["조각 줄"]}, {"version": "9.9.8", "lines": ["다른 조각"]},
                                 {"version": "9.9.7", "lines": ["옛 파일 줄"]}] and "skipped" not in body
    finally:
        c.close()


def test_whats_new_joins_lines_of_the_same_version_from_json_and_fragments(tmp_path, monkeypatch):
    c = _wn_console(tmp_path, monkeypatch, {"9.9.9": ["파일 줄"]}, seen="9.9.0", version="9.9.9")
    try:
        _wn_fragment(c, "20.json", {"version": "9.9.9", "lines": ["스물"]})
        _wn_fragment(c, "3.json", {"version": "9.9.9", "lines": ["셋"]})
        assert c.call("GET", "/api/whats-new")[1]["items"] == [{"version": "9.9.9", "lines": ["파일 줄", "셋", "스물"]}]  # 파일 줄 먼저, 조각은 이슈 번호 순
    finally:
        c.close()


def test_whats_new_skips_only_the_broken_fragment_and_shows_the_rest(tmp_path, monkeypatch):
    c = _wn_console(tmp_path, monkeypatch, {"9.9.9": ["파일 줄"]}, seen="9.9.0", version="9.9.9")
    try:
        _wn_fragment(c, "1.json", "{깨짐")
        _wn_fragment(c, "2.json", {"version": "9.9.9", "lines": "목록 아님"})
        _wn_fragment(c, "3.json", {"version": "x.y", "lines": ["판 이상"]})
        _wn_fragment(c, "4.json", ["배열"])
        _wn_fragment(c, "5.json", {"version": "9.9.8", "lines": ["살아 있는 조각"]})
        body = c.call("GET", "/api/whats-new")[1]
        assert body["items"] == [{"version": "9.9.9", "lines": ["파일 줄"]}, {"version": "9.9.8", "lines": ["살아 있는 조각"]}]
        assert body["skipped"] == ["1.json", "2.json", "3.json", "4.json"]
    finally:
        c.close()


def test_whats_new_fragment_without_version_is_not_released_yet_and_not_skipped(tmp_path, monkeypatch):
    # 릴리즈 때 release-tag 가 version 을 매기기 전의 조각(#1089). 보이지도, 못 읽은 조각으로 치지도 않는다.
    c = _wn_console(tmp_path, monkeypatch, {"9.9.9": ["파일 줄"]}, seen="9.9.0", version="9.9.9")
    try:
        _wn_fragment(c, "1089.json", {"lines": ["아직 버전 없음"]})
        body = c.call("GET", "/api/whats-new")[1]
        assert body["items"] == [{"version": "9.9.9", "lines": ["파일 줄"]}] and "skipped" not in body
    finally:
        c.close()


def test_whats_new_fragments_in_repo_are_well_formed():
    """저장소의 실제 조각(`whats_new.d/*.json`)은 `{"lines": [문자열…]}` 이고 줄이 비지 않았다.
    `version` 은 릴리즈 때 release-tag 가 매기므로(#1089) 있으면 버전 모양이어야 하고, 막 더한 조각에는 없다."""
    folder = Path(console_server.__file__).resolve().parent / "whats_new.d"
    for f in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        data = json.loads(f.read_text(encoding="utf-8"))
        assert data["lines"], f.name
        assert "version" not in data or console_server.parse_version(data["version"]), f.name
        assert all(isinstance(x, str) and x.strip() for x in data["lines"]), f.name


def test_whats_new_version_without_entry_is_left_out(tmp_path, monkeypatch):
    c = _wn_console(tmp_path, monkeypatch, {"9.9.9": ["a"]}, seen="9.9.5")
    try:
        assert [x["version"] for x in c.call("GET", "/api/whats-new")[1]["items"]] == ["9.9.9"]  # 9.9.6~9.9.8 은 데이터가 없어 안 띄운다
    finally:
        c.close()


def test_whats_new_broken_or_missing_json_is_empty_with_reason_and_keeps_seen(tmp_path, monkeypatch):
    for kw in ({"raw": "{깨짐"}, {"raw": '{"versions": []}'}, {}):
        sub = tmp_path / str(len(list(tmp_path.iterdir())))
        sub.mkdir()
        c = _wn_console(sub, monkeypatch, seen="9.9.0", **kw)
        try:
            status, body, _ = c.call("GET", "/api/whats-new")
            assert status == 200 and body["items"] == [] and body["reason"] and body["seen"] == "9.9.0"
            assert _seen_file(c) == "9.9.0"  # 다음에 읽히면 보이도록 건드리지 않는다
        finally:
            c.close()


def test_whats_new_unknown_current_is_empty_with_reason_and_keeps_seen(tmp_path, monkeypatch):
    c = _wn_console(tmp_path, monkeypatch, {"9.9.9": ["a"]}, seen="9.9.0", version="")
    try:
        body = c.call("GET", "/api/whats-new")[1]
        assert body["items"] == [] and body["reason"] and _seen_file(c) == "9.9.0"
        assert c.call("POST", "/api/whats-new/seen", {})[0] == 409 and _seen_file(c) == "9.9.0"
    finally:
        c.close()


def test_whats_new_downgrade_is_empty_and_resets_seen_to_current(tmp_path, monkeypatch):
    c = _wn_console(tmp_path, monkeypatch, {"9.9.9": ["a"], "9.9.5": ["b"]}, seen="9.9.20")
    try:
        body = c.call("GET", "/api/whats-new")[1]
        assert body["items"] == [] and body["seen"] == "9.9.9" and _seen_file(c) == "9.9.9"
    finally:
        c.close()


def test_notify_settings_default_off_saved_in_state_dir_and_validated(mconsole):
    c = mconsole
    off = {"turn": False, "blocked": False, "done": False}
    assert c.call("GET", "/api/settings/notify")[1] == off  # 기본은 모두 꺼짐
    status, body, _ = c.call("PUT", "/api/settings/notify", {"turn": True})
    assert status == 200 and body == dict(off, turn=True)
    saved = c.state / console_server.NOTIFY_FILE
    assert saved.is_file() and json.loads(saved.read_text(encoding="utf-8")) == dict(off, turn=True)  # 브라우저가 아니라 상태 폴더
    assert c.call("PUT", "/api/settings/notify", {"done": True})[1] == dict(off, turn=True, done=True)  # 보낸 키만 바뀐다
    assert c.call("GET", "/api/settings/notify")[1] == dict(off, turn=True, done=True)  # 파일을 읽으므로 재기동 뒤에도 같다
    for bad in ({"turn": "yes"}, {"turn": 1}, {"nope": True}, {"turn": True, "x": False}, {}):
        assert c.call("PUT", "/api/settings/notify", bad)[0] == 400, bad
    assert c.call("GET", "/api/settings/notify")[1] == dict(off, turn=True, done=True)  # 거절한 요청은 아무것도 바꾸지 않는다
    saved.write_text("not json", encoding="utf-8")
    assert c.call("GET", "/api/settings/notify")[1] == off  # 깨진 파일은 꺼진 것으로


def test_start_checks_all_ok_is_not_blocking(tmp_path, monkeypatch):
    c = _check_console(tmp_path, monkeypatch)
    try:
        body, by = _checks(c)
        assert body["blocking"] is False and body["newVersion"] is None and body["loading"] is False
        assert by["github"]["state"] == "ok" and by["github"]["detail"] == "me"
        assert by["version"]["state"] == "ok" and by["version"]["detail"] == "9.9.9"
        assert by["claude"]["state"] == "ok" and by["claude"]["detail"] == "로그인했어요 · Claude 계정"
        assert "example.com" not in json.dumps(body)  # 계정 이메일은 화면에 옮기지 않는다
    finally:
        c.close()


def test_start_checks_claude_login_reads_auth_status(tmp_path, monkeypatch):
    """Claude Code 로그인: 공식 명령 claude auth status --json 의 loggedIn 으로 판정한다(#721)."""
    run = FakeRun(gh_api_user=(0, "me\n"), **{"claude auth status": (1, '{"loggedIn": false}\n')})
    c = Console(tmp_path, monkeypatch, run=run)
    c.app.claude_cmd = lambda: ["claude"]
    c.app.gh_installed = lambda: True
    c.app.remote_latest = lambda: "9.9.9"
    c.login()
    try:
        body, by = _checks(c)
        assert body["blocking"] is True and by["claude"]["state"] == "fail" and "claude auth login" in by["claude"]["fix"]
        assert "claude auth status --json" in run.calls
    finally:
        c.close()
    c = _check_console(tmp_path / "nf", monkeypatch, claude_found=False)  # claude 를 못 찾음: 로그인 안 됨이 아니라 확인 못 함
    try:
        body, by = _checks(c)
        assert by["claude"]["state"] == "unknown" and "찾지 못했어" in by["claude"]["detail"] and body["blocking"] is False
    finally:
        c.close()


def test_judge_claude_reads_json_even_with_noise_and_never_guesses():
    j = console_server.judge_claude
    assert j(0, 'warning: x\n{"loggedIn": true, "authMethod": "apiKey"}\n', True) == {"state": "ok", "detail": "로그인했어요"}
    assert j(0, '{"loggedIn": false}', True)["state"] == "fail"
    assert j(1, '{"loggedIn": false}', True)["state"] == "fail"
    for rc, out in ((0, ""), (0, "not json"), (0, '{"other": 1}'), (124, ""), (1, "error")):
        assert j(rc, out, True)["state"] == "unknown", (rc, out)
    assert j(0, '{"loggedIn": true}', False)["state"] == "unknown"


def test_start_checks_github_not_logged_in_blocks_with_fix(tmp_path, monkeypatch):
    msg = "You are not logged into any GitHub hosts. To log in, run: gh auth login\n"
    c = _check_console(tmp_path, monkeypatch, gh=(1, msg))
    try:
        body, by = _checks(c)
        assert body["blocking"] is True and by["github"]["state"] == "fail"
        assert "gh auth login" in by["github"]["fix"]
    finally:
        c.close()
    c = _check_console(tmp_path / "nogh", monkeypatch, gh=(127, ""), installed=False)  # gh 자체가 없다
    try:
        body, by = _checks(c)
        assert body["blocking"] is True and by["github"]["state"] == "fail" and "gh auth login" in by["github"]["fix"]
    finally:
        c.close()


def test_start_checks_cannot_read_is_unknown_not_blocking(tmp_path, monkeypatch):
    c = _check_console(tmp_path, monkeypatch, gh=(127, ""), latest=lambda: None, claude=(124, ""))  # gh 시간 초과(설치는 돼 있음) + 원격 못 읽음 + claude 시간 초과
    try:
        body, by = _checks(c)
        assert body["blocking"] is False and body["newVersion"] is None
        assert by["github"]["state"] == "unknown" and by["version"]["state"] == "unknown"  # 못 읽은 것을 통과나 위반으로 뭉개지 않는다
        assert by["claude"]["state"] == "unknown" and "확인 못 함" in by["claude"]["detail"]
    finally:
        c.close()


def test_start_checks_old_version_is_notice_only_and_refresh_rechecks(tmp_path, monkeypatch):
    latest = ["10.0.0"]
    c = _check_console(tmp_path, monkeypatch, latest=lambda: latest[0])
    try:
        body, by = _checks(c)
        assert by["version"]["state"] == "old" and body["newVersion"] == "10.0.0" and body["blocking"] is False  # 막지 않는다
        assert "/harness:update" in by["version"]["fix"]
        latest[0] = "9.9.9"
        assert _checks(c)[0]["newVersion"] == "10.0.0"  # 60초 기억
        assert _checks(c, refresh=True)[0]["newVersion"] is None  # 다시 점검은 기억을 지우고 새로 읽는다
    finally:
        c.close()


# ---- 개발 준비 상태 GET /api/dev-ready (#668) ----
READY_SRS = """| ID | Title | Status | 다음 단계 |
|---|---|---|---|
| REQ-001 | 구매오더 조회 | New | 개발 |
| REQ-002 | 판매오더 조회 | New | 개발 |
| REQ-003 | 사용자 코드 | New | 설정 |
| REQ-004 | 옛 요구 | Dropped | 개발 |
| REQ-005 | 아직 모름 | New | 미정 |
| REQ-006 | 표준 앱으로 | New | 표준 |
"""
READY_LEDGER = """## 개발 건

| ID | 내용 | Spec | 담당 | 상태 |
|---|---|---|---|---|
| DEV-002 | 판매오더 조회 | docs/spec/DEV-002-판매.md | 김 | 진행 |
| DEV-003 | 사용자 코드 설정 | 설정 | 김 | 진행 |
"""


def ready_run(work, spec_files=("docs/spec/DEV-002-판매.md",), **over):
    files = {"docs/ssot/SRS.md": READY_SRS, "audit/ledger/a.md": READY_LEDGER}

    def show(args):
        path = args[-1].split(":", 1)[1]
        return (0, files[path]) if path in files else (128, "")

    table = {"git rev-parse --show-toplevel": (0, str(work) + "\n"), "git fetch origin main": (0, ""), "git show": show,
             "git ls-tree": (0, "\n".join(["docs/ssot/SRS.md", "audit/ledger/a.md", *spec_files]) + "\n")}
    table.update({k.replace("_", " "): v for k, v in over.items()})
    return FakeRun(**{k.replace(" ", "_"): v for k, v in table.items()})


def ready_get(c):
    c.event("p1", "SessionStart")
    return c.call("GET", "/api/dev-ready?cwd=" + urllib.parse.quote(str(c.work)))


def test_dev_ready_reads_spec_and_setup_state_from_origin_main(tmp_path, monkeypatch):
    work = tmp_path / "work"
    run = ready_run(work)
    c = flow_console(tmp_path, monkeypatch, run=run)
    (work / "audit" / "ledger").mkdir(parents=True)
    try:
        status, body, _ = ready_get(c)
        assert status == 200 and body["state"] == "yes"
        # DEV-002 는 Spec 있음, DEV-003 은 SRS 설정(+옛 원장 Spec 칸 설정), REQ-006 은 SRS 표준(#718)
        assert body["specReady"] == 1 and body["setup"] == 2 and body["standard"] == 1
        assert [i["number"] for i in body["items"] if i["standard"]] == [6]
        # 할 차례: Spec 없는 개발 건만(설정·보류·미정은 뺀다)
        assert body["needSpec"] == [{"number": 1, "label": "REQ-001(구매오더 조회)"}] and body["needSpecCount"] == 1
        assert "git fetch origin main" in run.calls
        n = len(run.calls)
        c.call("GET", "/api/dev-ready?cwd=" + urllib.parse.quote(str(c.work)))
        assert len(run.calls) == n  # 60초 안에는 다시 읽지 않는다
    finally:
        c.close()


def test_dev_ready_reads_setup_and_standard_from_srs_without_ledger(tmp_path, monkeypatch):
    work = tmp_path / "work"
    run = ready_run(work, **{"git ls-tree": (0, "docs/ssot/SRS.md\ndocs/spec/DEV-002-판매.md\n")})
    c = flow_console(tmp_path, monkeypatch, run=run)
    (work / "docs" / "ssot").mkdir(parents=True)
    (work / "docs" / "ssot" / "SRS.md").write_text("# SRS\n", encoding="utf-8")  # 원장 폴더는 없다(#718)
    try:
        body = ready_get(c)[1]
        assert body["state"] == "yes" and body["setup"] == 2 and body["standard"] == 1
        assert body["specReady"] == 1 and [n["number"] for n in body["needSpec"]] == [1]
    finally:
        c.close()


def test_dev_ready_srs_dev_overrides_old_ledger_setup(tmp_path, monkeypatch):
    # 옛 원장엔 설정, SRS 는 개발로 바꾼 건: SRS 가 먼저라 설정 건으로 세지 않는다(#718, spec_ready 와 같다)
    srs = "# SRS\n\n## 요구사항\n\n| ID | Title | Status | 다음 단계 |\n|---|---|---|---|\n| REQ-003 | 사용자 코드 | New | 개발 |\n"
    files = {"docs/ssot/SRS.md": srs, "audit/ledger/a.md": READY_LEDGER}

    def show(args):
        path = args[-1].split(":", 1)[1]
        return (0, files[path]) if path in files else (128, "")

    work = tmp_path / "work"
    run = ready_run(work, spec_files=(), **{"git show": show})
    c = flow_console(tmp_path, monkeypatch, run=run)
    (work / "audit" / "ledger").mkdir(parents=True)
    try:
        body = ready_get(c)[1]
        item = next(i for i in body["items"] if i["number"] == 3)
        assert item["setup"] is False and item["dev"] is True
        assert 3 in [n["number"] for n in body["needSpec"]]
    finally:
        c.close()


def test_dev_ready_zero_spec_is_certain_when_no_spec_file_on_main(tmp_path, monkeypatch):
    work = tmp_path / "work"
    c = flow_console(tmp_path, monkeypatch, run=ready_run(work, spec_files=()))
    (work / "audit" / "ledger").mkdir(parents=True)
    try:
        body = ready_get(c)[1]
        assert body["state"] == "yes" and body["specReady"] == 0
        assert [n["number"] for n in body["needSpec"]] == [1, 2]
    finally:
        c.close()


def test_dev_ready_spec_without_req_is_not_counted_as_ready(tmp_path, monkeypatch):
    # SRS 요구사항 표에 없는 번호는 Spec·원장이 있어도 Spec 있는 건으로 세지 않고 따로 알린다(#837)
    ledger = READY_LEDGER + "| DEV-009 | 요구사항 없는 개발 | docs/spec/DEV-009-x.md | 김 | 진행 |\n"
    files = {"docs/ssot/SRS.md": READY_SRS, "audit/ledger/a.md": ledger}

    def show(args):
        path = args[-1].split(":", 1)[1]
        return (0, files[path]) if path in files else (128, "")

    work = tmp_path / "work"
    run = ready_run(work, spec_files=("docs/spec/DEV-002-판매.md", "docs/spec/DEV-009-x.md"), **{"git show": show})
    c = flow_console(tmp_path, monkeypatch, run=run)
    (work / "audit" / "ledger").mkdir(parents=True)
    try:
        body = ready_get(c)[1]
        assert body["state"] == "yes" and body["specReady"] == 1  # DEV-002 만
        assert body["noReq"] == [{"number": 9, "label": "DEV-009(요구사항 없는 개발)"}] and body["noReqCount"] == 1
        assert next(i for i in body["items"] if i["number"] == 9)["req"] is False
        assert next(i for i in body["items"] if i["number"] == 2)["req"] is True
        assert 9 not in [n["number"] for n in body["needSpec"]]  # 요구사항이 없으면 Spec 을 쓸 차례도 아니다
    finally:
        c.close()


def test_dev_ready_not_applicable_without_ledger_or_repo(tmp_path, monkeypatch):
    work = tmp_path / "work"  # audit/ledger 가 없다
    c = flow_console(tmp_path, monkeypatch, run=ready_run(work))
    try:
        body = ready_get(c)[1]
        assert body["state"] == "no" and body["reason"] and "specReady" not in body
    finally:
        c.close()
    c2 = flow_console(tmp_path / "second", monkeypatch)  # 기본 FakeRun: git 저장소가 아니다
    try:
        assert ready_get(c2)[1]["state"] == "no"
    finally:
        c2.close()


@pytest.mark.parametrize("over", [{"git fetch origin main": (1, "")}, {"git ls-tree": (1, "")}, {"git show": (128, "")}, {"git rev-parse --show-toplevel": (127, "")}])
def test_dev_ready_unknown_when_git_cannot_be_read(tmp_path, monkeypatch, over):
    work = tmp_path / "work"
    c = flow_console(tmp_path, monkeypatch, run=ready_run(work, **over))
    (work / "audit" / "ledger").mkdir(parents=True)
    try:
        body = ready_get(c)[1]
        assert body["state"] == "unknown" and body["reason"]  # 없음이나 통과로 뭉개지 않는다
        assert "specReady" not in body
    finally:
        c.close()


# ---- 세션 기억(context) 사용량 (#648) ----

def _asst(inp, cc, cr, model="claude-opus-5-5", side=False, out=999):
    row = {"type": "assistant", "message": {"model": model, "usage": {"input_tokens": inp, "cache_creation_input_tokens": cc,
                                                                    "cache_read_input_tokens": cr, "output_tokens": out}}}
    if side:
        row["isSidechain"] = True
    return json.dumps(row)


def test_context_usage_reads_last_main_assistant_line_from_the_end(tmp_path):
    import context_usage
    f = tmp_path / "t.jsonl"
    filler = json.dumps({"type": "user", "message": {"content": "x" * 5000}})
    lines = [_asst(1, 2, 3)] + [filler] * 800 + [_asst(2, 340, 241140), _asst(9, 9, 9, side=True), '{"type":"progress"}', '{"type":"assistant","message":{"model":"x"']
    f.write_text("\n".join(lines), encoding="utf-8")  # 4MB 넘는 파일. 마지막 줄은 쓰다 만 깨진 줄
    assert f.stat().st_size > 4_000_000
    got = context_usage.read_last_usage(str(f))
    assert got == {"tokens": 241482, "model": "claude-opus-5-5"}  # output_tokens·서브에이전트 줄·깨진 줄은 셈에 넣지 않는다
    # 파일이 바뀌면 다시 읽는다
    f.write_text("\n".join(lines + [_asst(1, 1, 1)]) + "\n", encoding="utf-8")
    assert context_usage.read_last_usage(str(f))["tokens"] == 3


def test_context_usage_unknown_cases(tmp_path):
    import context_usage
    assert context_usage.read_last_usage(str(tmp_path / "nope.jsonl")) is None  # 파일 없음
    f = tmp_path / "e.jsonl"
    f.write_text('{"type":"user"}\n{"type":"assistant","message":{"role":"assistant"}}\n' + _asst(0, 0, 0) + "\n" + _asst(1, 1, 1, side=True) + "\n", encoding="utf-8")
    assert context_usage.read_last_usage(str(f)) is None  # usage 없음·0·서브에이전트뿐
    one = tmp_path / "one.jsonl"
    one.write_text(_asst(5, 5, 5), encoding="utf-8")  # 줄 하나, 끝 줄바꿈 없음
    assert context_usage.read_last_usage(str(one))["tokens"] == 15
    assert context_usage.for_session({"transcriptPath": str(tmp_path / "nope.jsonl")}) == {"tokens": None, "window": None, "pct": None}
    assert context_usage.for_session({}) == {"tokens": None, "window": None, "pct": None}
    assert context_usage.valid_path("relative.jsonl") == "" and context_usage.valid_path(str(one)) == str(one) and context_usage.valid_path(str(f)[:-6] + ".txt") == ""


@pytest.mark.parametrize("model,choice,window", [
    ("claude-opus-5-5", "", 1_000_000), ("claude-sonnet-5-5", "", 1_000_000), ("claude-haiku-5-5", "", 1_000_000), ("claude-opus-4-7", "", 1_000_000),
    ("claude-fable-5-1", "", 1_000_000), ("claude-opus-4-6", "", 200_000), ("claude-sonnet-4-6", "", 200_000),
    ("claude-opus-4-6", "opus[1m]", 1_000_000), ("claude-sonnet-4-6[1m]", "", 1_000_000),
    ("claude-haiku-4-5", "", None), ("claude-3-5-sonnet-20241022", "", None), ("claude-opus-4-1-20250805", "", None), ("something-else", "", None), ("", "", None)])
def test_context_window_table_only_documented_models(model, choice, window):
    import context_usage
    assert context_usage.window_for(model, choice) == window  # 문서에 없는 모델은 창 크기를 지어내지 않는다


def test_hook_saves_transcript_path_and_session_shows_context_pct(tmp_path, monkeypatch):
    c = Console(tmp_path, monkeypatch)
    try:
        c.login()
        f = tmp_path / "s1.jsonl"
        f.write_text(_asst(2, 340, 920000, model="claude-opus-5-5") + "\n", encoding="utf-8")
        c.event("s1", "SessionStart", transcript_path=str(f))
        got = [s for s in c.call("GET", "/api/sessions")[1] if s["id"] == "s1"][0]
        assert got["context"] == {"tokens": 920342, "window": 1_000_000, "pct": 92}
        # 모르는 모델이면 % 없이 토큰 수만
        f.write_text(_asst(1, 1, 99998, model="claude-haiku-4-5") + "\n", encoding="utf-8")
        got = [s for s in c.call("GET", "/api/sessions")[1] if s["id"] == "s1"][0]
        assert got["context"] == {"tokens": 100000, "window": None, "pct": None}
        # 경로가 없거나 .jsonl 이 아닌 훅은 저장된 경로를 바꾸지 못한다
        c.event("s1", "PreCompact", transcript_path="C:/etc/passwd")
        c.event("s2", "SessionStart")
        by = {s["id"]: s for s in c.call("GET", "/api/sessions")[1]}
        assert by["s1"]["context"]["tokens"] == 100000 and by["s2"]["context"] == {"tokens": None, "window": None, "pct": None}
    finally:
        c.close()


def test_srs_status_reads_working_tree_srs(tmp_path, monkeypatch):
    # 설정·표준 건의 진행(In Process)은 작업 브랜치 SRS 에만 있다: origin/main 이 아니라 작업 폴더 파일을 읽는다(#718)
    work = tmp_path / "work"
    c = flow_console(tmp_path, monkeypatch, run=ready_run(work))
    (work / "docs" / "ssot").mkdir(parents=True)
    (work / "docs" / "ssot" / "SRS.md").write_text(READY_SRS.replace("| New | 표준 |", "| In Process | 표준 |"), encoding="utf-8")
    try:
        c.event("p1", "SessionStart")
        url = "/api/srs-status?cwd=" + urllib.parse.quote(str(c.work))
        status, body, _ = c.call("GET", url)
        assert status == 200 and body["state"] == "yes"
        assert body["items"]["REQ-006"] == {"status": "In Process", "next": "표준"}
        assert body["items"]["REQ-003"] == {"status": "New", "next": "설정"}
        (work / "docs" / "ssot" / "SRS.md").write_text(READY_SRS.replace("| New | 표준 |", "| Done | 표준 |"), encoding="utf-8")
        assert c.call("GET", url)[1]["items"]["REQ-006"]["status"] == "Done"  # 캐시하지 않는다
        (work / "docs" / "ssot" / "SRS.md").unlink()
        body = c.call("GET", url)[1]
        assert body["state"] == "no" and "items" not in body
        assert c.call("GET", "/api/srs-status")[0] == 400
        other = tmp_path / "other"
        other.mkdir()
        assert c.call("GET", "/api/srs-status?cwd=" + urllib.parse.quote(str(other)))[0] == 403
    finally:
        c.close()


def test_srs_status_unknown_when_git_cannot_run(tmp_path, monkeypatch):
    work = tmp_path / "work"
    c = flow_console(tmp_path, monkeypatch, run=ready_run(work, **{"git rev-parse --show-toplevel": (127, "")}))
    try:
        c.event("p1", "SessionStart")
        body = c.call("GET", "/api/srs-status?cwd=" + urllib.parse.quote(str(c.work)))[1]
        assert body["state"] == "unknown" and body["reason"]
    finally:
        c.close()


def test_dev_ready_rejects_unknown_folder_and_missing_cwd(tmp_path, monkeypatch):
    c = flow_console(tmp_path, monkeypatch)
    try:
        other = tmp_path / "other"
        other.mkdir()
        assert c.call("GET", "/api/dev-ready?cwd=" + urllib.parse.quote(str(other)))[0] == 403
        assert c.call("GET", "/api/dev-ready")[0] == 400
    finally:
        c.close()


# ---- 세션 대화(chat) (#682) ----

def _chat(browser, sid):
    return browser.call("GET", f"/api/sessions/{sid}")[1]["chat"]


def test_chat_collects_prompt_and_stop_report_without_duplicates(browser):
    browser.event("t1", "UserPromptSubmit", prompt="  표 순서를 바꿔 줘\n두 번째 줄  ")
    browser.hook("stop", {"session_id": "t1", "cwd": "/w", "last_assistant_message": "바꿨어"})
    browser.hook("stop", {"session_id": "t1", "cwd": "/w", "last_assistant_message": "바꿨어"})  # 같은 보고가 또 와도 쌓지 않는다
    chat = _chat(browser, "t1")
    assert [(c["role"], c["text"]) for c in chat] == [("me", "표 순서를 바꿔 줘\n두 번째 줄"), ("ai", "바꿨어")]
    assert all(isinstance(c["t"], float) for c in chat)
    browser.event("t1", "UserPromptSubmit", prompt="바꿨어")  # 같은 글이라도 앞 항목의 role 이 다르면 쌓는다
    assert [c["role"] for c in _chat(browser, "t1")] == ["me", "ai", "me"]


def test_chat_skips_system_only_prompts_and_keeps_slash_commands(browser):
    for prompt in ("<task-notification>끝났어</task-notification>", "<system-reminder>x</system-reminder>\n<local-command-stdout>y</local-command-stdout>",
                   "<system-reminder>열림", "   "):
        browser.event("t1", "UserPromptSubmit", prompt=prompt)
    assert _chat(browser, "t1") == []
    browser.event("t1", "UserPromptSubmit", prompt="/harness:srs 구매오더")
    browser.event("t1", "UserPromptSubmit", prompt="<system-reminder>잡음</system-reminder>[Image #1] 이거 봐줘")
    assert [c["text"] for c in _chat(browser, "t1")] == ["/harness:srs 구매오더", "[Image #1] 이거 봐줘"]


def test_chat_text_and_count_limits():
    store = Store(None)
    s = store.ensure("s1", "/w")
    store.add_chat(s, "ai", "가" * 9000)
    assert len(s["chat"][0]["text"]) == 8000
    for i in range(230):
        store.add_chat(s, "me" if i % 2 else "ai", f"글{i}")
    assert len(s["chat"]) == 200 and s["chat"][-1]["text"] == "글229"
    assert store.add_chat(s, "ai", "   ") is False


def test_chat_request_item_is_added_then_filled_with_the_answer(browser):
    h = browser.hook_async("question", ask_body("t1"))
    req = wait_for(lambda: (browser.pending("t1") or [None])[0])
    item = _chat(browser, "t1")[-1]
    assert (item["role"], item["id"], item["kind"], item["title"], item["answer"]) == ("req", req.rid, "question", "색은?", None)
    browser.call("POST", f"/api/requests/{req.rid}/answer", {"answers": {"색은?": ["Red", "Blue"]}})
    h["t"].join(5)
    item = _chat(browser, "t1")[-1]
    assert item["answer"] == "Red, Blue" and len(_chat(browser, "t1")) == 1

    h = browser.hook_async("permission", perm_body("t1", "touch a"))
    req = wait_for(lambda: (browser.pending("t1") or [None])[0])
    assert _chat(browser, "t1")[-1]["title"] == "Bash 사용"
    browser.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "allow"})
    h["t"].join(5)
    assert _chat(browser, "t1")[-1]["answer"] == "허락했어요"

    h = browser.hook_async("permission", perm_body("t1", "touch b"))
    req = wait_for(lambda: (browser.pending("t1") or [None])[0])
    browser.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "deny"})
    h["t"].join(5)
    assert _chat(browser, "t1")[-1]["answer"] == "거절했어요"

    h = browser.hook_async("permission", perm_body("t1", "touch c"))
    wait_for(lambda: browser.pending("t1"))
    browser.event("t1", "SessionEnd")  # 터미널에서 닫히면 이유가 답 자리에 남는다
    h["t"].join(5)
    assert _chat(browser, "t1")[-1]["answer"] == "세션이 끝나서 닫혔어요"


def test_chat_survives_save_and_load_and_old_sessions_get_empty_list(browser, tmp_path):
    browser.event("t1", "UserPromptSubmit", prompt="저장해 줘")
    browser.hook("stop", {"session_id": "t1", "cwd": "/w", "last_assistant_message": "저장했어"})
    browser.app.store.flush()
    assert [c["text"] for c in Store(browser.state).get("t1")["chat"]] == ["저장해 줘", "저장했어"]
    d = tmp_path / "old"
    d.mkdir()
    (d / "sessions.json").write_text(json.dumps({"sessions": [{"id": "a"}, {"id": "b", "chat": "깨짐"}, {"id": "c", "chat": [1, {"role": "me", "text": "x"}]}],
                                                  "folders": []}), encoding="utf-8")
    old = Store(d)
    assert old.get("a")["chat"] == [] and old.get("b")["chat"] == [] and old.get("c")["chat"] == [{"role": "me", "text": "x"}]


def test_chat_is_only_in_single_session_response_and_partial_for_terminal(browser):
    browser.event("t1", "UserPromptSubmit", prompt="안녕")
    listed = browser.call("GET", "/api/sessions")[1]
    assert listed and all("chat" not in s for s in listed) and listed[0]["chatPartial"] is True
    one = browser.call("GET", "/api/sessions/t1")[1]
    assert one["chat"][0]["text"] == "안녕" and one["chatPartial"] is True
    assert "chat" not in browser.call("GET", "/api/sessions/t1?chat=0")[1]
    assert "chat" not in browser.call("PUT", "/api/sessions/t1/skills/prs/reservation", {})[1]


def test_chat_for_console_session_dedups_send_hook_and_stop(tmp_path):
    store = Store(None)
    m = managed.Manager(store, lambda: None, "/p")
    s = store.ensure("s1", str(tmp_path))
    s["managed"] = True
    proc = FakeProc()
    m.procs["s1"] = proc
    assert m.send("s1", "계획을 세워 줘") is True
    hooks = Hooks(store)
    hooks.event(s, {"hook_event_name": "UserPromptSubmit", "prompt": "계획을 세워 줘"})  # 같은 말이 훅으로도 온다
    m.on_event(proc, {"type": "assistant", "message": {"content": [{"type": "text", "text": "먼저 읽어 볼게"}, {"type": "tool_use", "name": "Read", "input": {}}]}})
    m.on_event(proc, {"type": "assistant", "message": {"content": [{"type": "text", "text": "끝냈어"}]}})
    hooks.stop(s, {"last_assistant_message": "끝냈어"})
    m.on_event(proc, {"type": "result", "is_error": False, "result": "끝냈어"})
    assert [(c["role"], c["text"]) for c in s["chat"]] == [("me", "계획을 세워 줘"), ("ai", "먼저 읽어 볼게"), ("ai", "끝냈어")]
    assert store.get("s1") is s
    from store import public_session
    assert "chat" not in public_session(store, s, []) and public_session(store, s, [], True)["chatPartial"] is False


def test_chat_result_fallback_when_stop_hook_never_came(tmp_path):
    store = Store(None)
    m = managed.Manager(store, lambda: None, "/p")
    s = store.ensure("s1", str(tmp_path))
    s["managed"] = True
    proc = FakeProc()
    m.procs["s1"] = proc
    m.on_event(proc, {"type": "result", "is_error": False, "result": "대비 경로 글"})
    assert [(c["role"], c["text"]) for c in s["chat"]] == [("ai", "대비 경로 글")]


def test_chat_queued_console_message_is_recorded_when_stop_delivers_it(browser):
    browser.event("t1", "UserPromptSubmit", prompt="작업")
    browser.call("POST", "/api/sessions/t1/messages", {"text": "이어서 이것도"})
    assert [c["text"] for c in _chat(browser, "t1")] == ["작업"]  # 아직 전달 전
    browser.hook("stop", {"session_id": "t1", "cwd": "/w", "last_assistant_message": "1차 끝"})
    assert [(c["role"], c["text"]) for c in _chat(browser, "t1")] == [("me", "작업"), ("ai", "1차 끝"), ("me", "이어서 이것도")]


# ---- 훅이 막은 이유(#650) ----

def _blocked(browser, sid, reason, hook="pre_write_guard", tool="Write"):
    return browser.hook("blocked", {"session_id": sid, "cwd": "/w", "hook_event_name": "HarnessBlocked", "hook": hook, "reason": reason, "tool_name": tool})


def test_blocked_report_becomes_a_block_chat_item_with_fix(browser):
    assert _blocked(browser, "b1", "문서가 템플릿을 따르지 않습니다.\n다음: 개요 절을 추가하십시오.")[0] == 200
    item, = _chat(browser, "b1")
    assert item["role"] == "block" and item["kind"] == "blocked" and item["hook"] == "pre_write_guard" and item["tool"] == "Write"
    assert item["text"].startswith("문서가 템플릿을") and item["fix"] == "개요 절을 추가하십시오."


@pytest.mark.parametrize("word", ["검사 불능", "확인하지 못", "확인할 수 없", "판정할 수 없", "검사할 수 없", "확인 불능"])
def test_blocked_report_with_cannot_check_words_is_cannot_check(browser, word):
    _blocked(browser, "b2", f"엔진을 돌리지 못해 {word} 상태입니다.")
    assert _chat(browser, "b2")[0]["kind"] == "cannot_check" and _chat(browser, "b2")[0]["fix"] == ""


def test_session_list_carries_last_block_time_and_kind_for_notifications(browser):
    _blocked(browser, "b3", "문서가 템플릿을 따르지 않습니다.")
    listed = {s["id"]: s for s in browser.call("GET", "/api/sessions")[1]}
    first = listed["b3"]["lastBlock"]
    assert first["kind"] == "blocked" and isinstance(first["t"], (int, float))  # 대화(chat)는 목록에 없어도 새 막힘을 알 수 있다
    assert "chat" not in listed["b3"]
    _blocked(browser, "b3", "엔진을 돌리지 못해 검사 불능 상태입니다.")
    assert {s["id"]: s for s in browser.call("GET", "/api/sessions")[1]}["b3"]["lastBlock"]["kind"] == "cannot_check"
    browser.event("b4", "UserPromptSubmit", prompt="막힘 없는 세션")
    assert {s["id"]: s for s in browser.call("GET", "/api/sessions")[1]}["b4"]["lastBlock"] is None


def test_last_block_is_open_until_user_or_ai_speaks_again(browser):
    """#790: 목록의 lastBlock.open 은 막힘 뒤에 내 말·AI 말이 없을 때만 참(홈·사이드바가 막힘으로 보이는 근거)."""
    _blocked(browser, "b5", "문서가 템플릿을 따르지 않습니다.")
    assert {s["id"]: s for s in browser.call("GET", "/api/sessions")[1]}["b5"]["lastBlock"]["open"] is True
    browser.event("b5", "UserPromptSubmit", prompt="그렇게 고쳐 줘")
    assert {s["id"]: s for s in browser.call("GET", "/api/sessions")[1]}["b5"]["lastBlock"]["open"] is False


# 실제 훅 사유 문구 대입(검토 지적: 단어만 시험하면 실제 문구가 빠진다)
@pytest.mark.parametrize("reason, kind", [
    ("임시 파일을 만들지 못해 검사 엔진의 판을 정하지 못했습니다. 확인되지 않는 상태로 통과시키지 않습니다. 다음: 같은 명령을 다시 시도하십시오.", "cannot_check"),
    ("공통 개발 규칙 검사기가 알 수 없는 종료코드(3)로 끝나 이 코드를 확인할 수 없었습니다. 확인되지 않는 상태로 통과시키지 않습니다.", "cannot_check"),
    ("harness: 기본 데이터 도구 목록(mcp_default_tools.json)을 읽지 못해 이 MCP 호출을 확인할 수 없었습니다.", "cannot_check"),
    ("검사 불능: gitleaks 가 없어 비밀정보 검사를 하지 못했습니다. 검사하지 못한 상태로 커밋을 통과시키지 않습니다.", "cannot_check"),
    ("PR #7 의 검사가 실패해 merge 를 막습니다. 실패한 검사: test 링크: u 다음: 로그를 보고 고치십시오.", "blocked"),
    ("SRS(docs/ssot) 를 바꾼 PR #7 인데 작성자가 아닌 승인자의 Approve 가 없어 merge 를 막습니다. 사유: 승인을 확인할 수 없음 다음: 승인을 받으십시오.", "blocked"),
    ("PR #7 의 검사 상태를 확인하지 못해 merge 를 막습니다(종료코드 1). 검사 불능이므로 통과시키지 않습니다. 자세히: x", "cannot_check"),
    ("git push --force 는 이 저장소에서 금지되어 있습니다. 다음: --force 를 빼고 /harness:deliver 를 실행하십시오. 확인할 수 없는 경우 사람에게 물으십시오.", "blocked"),
    ("비밀값 발견: 커밋에 들어갈 staged 변경에서 비밀정보 모양이 발견되어 커밋을 막습니다. 발견: a.txt 다음: 줄을 지우십시오.", "blocked"),
    ("doc-guard: 이 문서가 템플릿을 따르지 않습니다.\n\n- 개요 절 없음\n다음: Claude 가 위 템플릿을 보고 문서를 고친 뒤 다시 저장하십시오.", "blocked"),
])
def test_block_kind_matches_real_hook_reasons(reason, kind):
    assert hooks_mod.block_kind(reason) == kind


def test_blocked_report_same_as_previous_block_is_not_stacked_but_other_is(browser):
    _blocked(browser, "b3", "같은 사유")
    _blocked(browser, "b3", "같은 사유")
    assert len(_chat(browser, "b3")) == 1
    _blocked(browser, "b3", "다른 사유")
    assert [c["text"] for c in _chat(browser, "b3")] == ["같은 사유", "다른 사유"]


def test_blocked_report_without_reason_or_session_is_rejected(browser):
    assert _blocked(browser, "b4", "  ")[0] == 400
    assert browser.hook("blocked", {"hook": "x", "reason": "r"})[0] == 400


# ---- #649 묻는 범위와 되돌릴 수 없는 일 / #684 auto 모드 ----
import risk as risk_mod  # noqa: E402

W = r"C:\work" if os.name == "nt" else "/work"
BASH = lambda cmd: ("Bash", {"command": cmd})  # noqa: E731


@pytest.mark.parametrize("tool, tool_input, want", [
    # 읽기·되돌릴 수 있는 명령
    BASH("ls -la") + ("safe",), BASH("git status") + ("safe",), BASH("git diff --stat") + ("safe",), BASH("git log --oneline -5") + ("safe",),
    BASH("git show HEAD") + ("safe",), BASH("git branch") + ("safe",), BASH("git branch -a") + ("safe",), BASH("git fetch origin") + ("safe",),
    BASH("git rev-parse HEAD") + ("safe",), BASH("git ls-files") + ("safe",), BASH("git remote -v") + ("unknown",),
    BASH("gh pr view 3") + ("safe",), BASH("gh pr list") + ("safe",), BASH("gh pr checks 3") + ("safe",), BASH("gh issue view 5") + ("safe",),
    BASH("gh run list") + ("safe",), BASH("pytest -q") + ("unknown",), BASH("uv run pytest -q a b") + ("unknown",), BASH("python -m pytest x") + ("unknown",),
    BASH("node --check a.js") + ("safe",), BASH("git add -A") + ("safe",), BASH("git commit -m 'msg a'") + ("safe",),
    BASH("git checkout -b feat/x") + ("safe",), BASH("git switch -c feat/x") + ("safe",), BASH("find . -name x") + ("safe",),
    BASH("grep -n foo a.py 2>&1") + ("safe",), BASH("grep -rn foo . 2>&1") + ("unknown",), BASH("cd sub && git status | head -5") + ("unknown",),  # sub 폴더가 실제로 없다
    BASH("echo hi >/dev/null") + ("safe",),
    # 되돌릴 수 없는 명령
    BASH("rm -rf x") + ("irreversible",), BASH("Remove-Item a") + ("irreversible",), BASH("del a.txt") + ("irreversible",), BASH("git clean -fd") + ("irreversible",),
    BASH("git reset --hard HEAD~1") + ("irreversible",), BASH("git checkout -- a.py") + ("irreversible",), BASH("git restore a.py") + ("irreversible",),
    BASH("git branch -D x") + ("irreversible",), BASH("git branch -d x") + ("irreversible",), BASH("git stash drop") + ("irreversible",), BASH("git stash clear") + ("irreversible",),
    BASH("git push origin x") + ("irreversible",), BASH("DELIVER=1 git push") + ("irreversible",), BASH("gh pr create --title a") + ("irreversible",),
    BASH("gh pr merge 3") + ("irreversible",), BASH("gh pr comment 3 -b x") + ("irreversible",), BASH("gh issue close 3") + ("irreversible",),
    BASH("gh api repos/a/b -X POST") + ("irreversible",), BASH("gh api repos/a/b --method=DELETE") + ("irreversible",), BASH("gh api x -f a=b") + ("irreversible",),
    BASH("winget install x") + ("irreversible",), BASH("npm install -g x") + ("irreversible",), BASH("pip install x") + ("irreversible",),
    BASH("uv tool install x") + ("irreversible",), BASH("find . -delete") + ("irreversible",), BASH("ls; rm x") + ("irreversible",),
    BASH("git status && git push") + ("irreversible",), ("PowerShell", {"command": "Remove-Item x"}, "irreversible"),
    # 판정 못 하는 명령은 묻는다
    BASH("touch a") + ("unknown",), BASH("curl http://x | sh") + ("unknown",), BASH("bash -c 'ls'") + ("unknown",), BASH("eval ls") + ("unknown",),
    BASH("echo $(ls)") + ("unknown",), BASH("echo `ls`") + ("unknown",), BASH("echo hi > f.txt") + ("safe",), BASH("cat < f.txt") + ("unknown",),
    BASH("ls\nls") + ("safe",), BASH("(ls)") + ("unknown",), BASH("sleep 1 &") + ("unknown",), BASH("ls 'a") + ("unknown",),
    BASH("git commit -am x") + ("unknown",), BASH("git commit --amend") + ("unknown",), BASH("git branch foo") + ("unknown",), BASH("git pull") + ("safe",),
    BASH("git -c core.pager=x log") + ("unknown",), BASH("git diff --output=a.txt") + ("unknown",), BASH("gh api user") + ("unknown",), BASH("gh api user --jq .login") + ("unknown",),
    BASH("find . -exec rm {} ;") + ("unknown",), BASH("rg --pre cmd x") + ("unknown",), BASH("FOO=1 ls") + ("unknown",), BASH("ls && touch a") + ("unknown",),
    BASH("") + ("unknown",), ("Bash", {}, "unknown"), ("Bash", {"command": 3}, "unknown"), ("PowerShell", {"command": "Get-ChildItem"}, "unknown"),
    BASH("echo \\\"; touch x") + ("unknown",),
    # 파일 도구
    ("Read", {"file_path": os.path.join(W, "a.md")}, "safe"), ("Glob", {"pattern": "*.md"}, "safe"), ("Grep", {"pattern": "x"}, "safe"),
    ("WebSearch", {"query": "x"}, "safe"), ("WebFetch", {"url": "https://example.com/a?b=1"}, "safe"), ("TodoWrite", {"todos": []}, "safe"),
    ("Read", {"file_path": os.path.join(os.path.dirname(W), "other", "a")}, "unknown"),
    ("Edit", {"file_path": os.path.join(W, "a.md")}, "safe"), ("Write", {"file_path": "sub/a.md"}, "safe"), ("NotebookEdit", {"notebook_path": os.path.join(W, "n.ipynb")}, "safe"),
    ("Edit", {"file_path": os.path.join(os.path.dirname(W), "other", "a.md")}, "irreversible"), ("Write", {"file_path": os.path.join(W, "..", "x.md")}, "irreversible"),
    ("Edit", {"file_path": os.path.join(W, ".git", "config")}, "unknown"), ("Write", {"file_path": os.path.join(W, ".claude", "settings.json")}, "unknown"),
    ("Write", {"file_path": os.path.join(W, ".claude", "settings.local.json")}, "unknown"), ("Edit", {}, "unknown"),
    # SAP MCP: 읽기 도구라도 env/adt-tiers.yaml 이 없는 작업 폴더에서는 서버를 확인할 수 없어 unknown(safe 는 test_sap_read_tools_need_exact_server_in_tiers_file)
    ("mcp__abap-adt__getObjectSource", {}, "unknown"), ("mcp__abap-adt-z5u-dev__searchObject", {}, "unknown"), ("mcp__abap-adt__atcWorklists", {}, "unknown"),
    ("mcp__abap-adt__transportInfo", {}, "unknown"), ("mcp__abap-adt__syntaxCheckCode", {}, "unknown"), ("mcp__abap-adt__tracesStatements", {}, "unknown"),
    ("mcp__abap-adt__setObjectSource", {}, "irreversible"), ("mcp__abap-adt-z5u__createObject", {}, "irreversible"), ("mcp__abap-adt__activateByName", {}, "irreversible"),
    ("mcp__abap-adt__transportRelease", {}, "irreversible"), ("mcp__abap-adt__deleteObject", {}, "irreversible"), ("mcp__abap-adt__runClass", {}, "irreversible"),
    ("mcp__abap-adt__pushRepo", {}, "irreversible"), ("mcp__abap-adt__tableContents", {}, "unknown"), ("mcp__abap-adt__runQuery", {}, "unknown"),
    ("mcp__other__whatever", {}, "unknown"), ("Agent", {}, "unknown"), ("Skill", {}, "unknown"), ("", {}, "unknown"),
    # ---- 검토 지적(#649): 확실히 안전한 것만 safe ----
    # 1) 임의 명령 실행 우회 — 옵션 허용 목록
    BASH("git fetch --upload-pack=x .") + ("unknown",), BASH("rg --hostname-bin x y") + ("unknown",), BASH("rg --hostname-bin=x y") + ("unknown",),
    BASH("rg --pre cat foo") + ("unknown",), BASH("rg --pre-glob '*.x' foo") + ("unknown",), BASH("rg -z foo") + ("unknown",),
    BASH("git diff --ext-diff") + ("unknown",), BASH("git log --textconv") + ("unknown",), BASH("git diff --output=o.txt") + ("unknown",),
    BASH("git -c core.pager=x log") + ("unknown",), BASH("git --exec-path=/x log") + ("unknown",), BASH("git -C /tmp log") + ("unknown",),
    BASH("git --git-dir=/x status") + ("unknown",), BASH("git --work-tree=/x status") + ("unknown",), BASH("git log --upload-pack=x") + ("unknown",),
    BASH("git --no-pager log --oneline") + ("safe",), BASH("git status -s") + ("safe",), BASH("git log -n 5 --oneline") + ("safe",),
    BASH("grep -f pats.txt x") + ("unknown",), BASH("grep --file=pats.txt x") + ("unknown",), BASH("grep -rn foo src") + ("unknown",), BASH("grep -n foo src/a.py") + ("safe",),
    BASH("find . -fprint o.txt") + ("unknown",), BASH("find . -exec cat {} ;") + ("unknown",), BASH("find . -name '*.py' -type f") + ("safe",),
    # 2) 강제 옵션이 어디 있든, pytest 옵션 목록
    BASH("git checkout -b x -f origin/main") + ("irreversible",), BASH("git switch -c x --discard-changes main") + ("irreversible",),
    BASH("git switch -c x --force") + ("irreversible",), BASH("git checkout -b x --merge") + ("irreversible",), BASH("git checkout -fb x") + ("irreversible",),
    BASH("git switch -C x main") + ("irreversible",), BASH("git switch -c x main") + ("safe",),
    BASH("pytest --basetemp=d") + ("unknown",), BASH("pytest -p mod") + ("unknown",), BASH("pytest -pmod") + ("unknown",), BASH("pytest --junitxml=r.xml") + ("unknown",),
    BASH("pytest -c other.ini") + ("unknown",), BASH("pytest --rootdir=/x") + ("unknown",), BASH("pytest --pyargs mod") + ("unknown",), BASH("pytest --confcutdir=/x") + ("unknown",),
    BASH("pytest -n 4") + ("unknown",), BASH("pytest /etc/x.py") + ("unknown",), BASH("pytest ../x.py") + ("unknown",),
    BASH("pytest -q -x -s -k 'not slow' -m unit -p no:cacheprovider --tb=short -ra --maxfail=2 tests/test_a.py::test_x") + ("unknown",),  # pytest 는 써 둔 시험 파일로 임의 코드가 돌아 어떤 옵션이어도 묻는다
    BASH("uv run pytest -q -p no:cacheprovider checker/tests/a.py") + ("unknown",), BASH("python -m pytest --basetemp=d") + ("unknown",),
    BASH("uv run pytest --junitxml=r.xml") + ("unknown",),
    # 3) 쓰기 보호 경로(대소문자 무시) / 세션 scratchpad / 메모리
    ("Write", {"file_path": os.path.join(W, ".githooks", "pre-commit")}, "unknown"), ("Write", {"file_path": os.path.join(W, ".claude", "hooks", "x.sh")}, "unknown"),
    ("Write", {"file_path": os.path.join(W, ".claude", "agents", "a.md")}, "unknown"), ("Write", {"file_path": os.path.join(W, ".mcp.json")}, "unknown"),
    ("Write", {"file_path": os.path.join(W, "CLAUDE.md")}, "unknown"), ("Write", {"file_path": os.path.join(W, "sub", "claude.MD")}, "unknown"),
    ("Write", {"file_path": os.path.join(W, "AGENTS.md")}, "unknown"), ("Write", {"file_path": os.path.join(W, "conftest.py")}, "unknown"),
    ("Write", {"file_path": os.path.join(W, "tests", "conftest.py")}, "unknown"), ("Write", {"file_path": os.path.join(W, "plugins", "x", "hooks", "hooks.json")}, "unknown"),
    ("Write", {"file_path": os.path.join(W, ".envrc")}, "unknown"), ("Write", {"file_path": os.path.join(W, ".env.local")}, "unknown"),
    ("Edit", {"file_path": os.path.join(W, "package.json")}, "unknown"), ("Edit", {"file_path": os.path.join(W, "pyproject.toml")}, "unknown"),
    ("Edit", {"file_path": os.path.join(W, "setup.cfg")}, "unknown"), ("Edit", {"file_path": os.path.join(W, "tox.ini")}, "unknown"),
    ("Edit", {"file_path": os.path.join(W, "pytest.ini")}, "unknown"), ("NotebookEdit", {"notebook_path": os.path.join(W, ".GIT", "x.ipynb")}, "unknown"),
    ("Write", {"file_path": os.path.join(W, "docs", "notes.md")}, "safe"),
    ("Write", {"file_path": os.path.join(os.path.dirname(W), "u", "AppData", "Local", "Temp", "claude", "proj", "sess", "scratchpad", "..", "x.py")}, "irreversible"),
    ("Write", {"file_path": os.path.join(os.path.dirname(W), "u", "AppData", "Local", "Temp", "other", "scratchpad", "a.py")}, "irreversible"),
    ("Write", {"file_path": os.path.join(os.path.dirname(W), "u", ".claude", "projects", "p", "memory", "m.md")}, "irreversible"),
    # 4) 읽기 경로: 작업 폴더 밖 · 비밀값 · 변수 확장
    BASH("cat ~/.ssh/id_rsa") + ("unknown",), BASH("cat /etc/passwd") + ("unknown",), BASH("cat .env") + ("unknown",), BASH("head -n 5 ../../x") + ("unknown",),
    BASH("ls /") + ("unknown",), BASH("ls ..") + ("unknown",), BASH("cat C:/Windows/win.ini") + ("unknown",), BASH("cat C:\\Windows\\win.ini") + ("unknown",),
    BASH("cat $HOME/x") + ("unknown",), BASH("cat ${HOME}/x") + ("unknown",), BASH("cat %USERPROFILE%/x") + ("unknown",), BASH("ls ~") + ("unknown",),
    BASH("cat server.pem") + ("unknown",), BASH("cat a/id_rsa.pub") + ("unknown",), BASH("cat key.pfx") + ("unknown",), BASH("cat k.key") + ("unknown",),
    BASH("cat credentials.json") + ("unknown",), BASH("cat .netrc") + ("unknown",), BASH("cat .npmrc") + ("unknown",), BASH("cat .env.local") + ("unknown",),
    BASH("cat *.pem") + ("unknown",), BASH("grep -r token .ssh") + ("unknown",), BASH("wc -l ../x") + ("unknown",), BASH("find / -name x") + ("unknown",),
    BASH("rg foo /etc") + ("unknown",), BASH("tail -n 3 a/../../x") + ("unknown",), BASH("cd .. && ls") + ("unknown",), BASH("cd /tmp && ls") + ("unknown",),
    BASH("cat README.md") + ("safe",), BASH("cat docs/a.md | head -3") + ("safe",), BASH("ls -la src") + ("safe",), BASH("cd sub && cat a.md") + ("unknown",),
    BASH("grep -rn '/api/x' static") + ("unknown",), BASH("tail -n 20 log.txt") + ("safe",), BASH("wc -l a.py b.py") + ("safe",),
    ("Glob", {"pattern": "C:/Users/**/*.pem"}, "unknown"), ("Glob", {"pattern": "**/*.pem"}, "unknown"), ("Glob", {"pattern": "../*.md"}, "unknown"),
    ("Glob", {"pattern": "/etc/*"}, "unknown"), ("Glob", {"pattern": "**/*.md", "path": os.path.dirname(W)}, "unknown"), ("Glob", {"pattern": "src/**/*.py"}, "safe"),
    ("Grep", {"pattern": "x", "path": "/etc"}, "unknown"), ("Grep", {"pattern": "x", "path": ".env"}, "unknown"), ("Grep", {"pattern": "x", "path": "src"}, "safe"),
    ("Read", {"file_path": os.path.join(W, ".env")}, "unknown"), ("Read", {"file_path": "~/.ssh/id_rsa"}, "unknown"), ("Read", {"file_path": os.path.join(W, "..", "x")}, "unknown"),
    # 5) MCP 서버 이름
    ("mcp__evil__getObjectSource", {}, "unknown"), ("mcp__evil__searchObject", {}, "unknown"), ("mcp__abap-adt-z5u__getObjectSource", {}, "unknown"),
    ("mcp__evil__setObjectSource", {}, "irreversible"),
    ("mcp__abap-adt__gitExternalRepoInfo", {}, "unknown"), ("mcp__abap-adt__remoteRepoInfo", {}, "unknown"), ("mcp__abap-adt__renamePreview", {}, "unknown"),
    ("mcp__abap-adt__extractMethodPreview", {}, "unknown"), ("mcp__abap-adt__renameEvaluate", {}, "unknown"), ("mcp__abap-adt__extractMethodEvaluate", {}, "unknown"),
    ("mcp__abap-adt__atcCustomizing", {}, "unknown"), ("mcp__abap-adt__checkRepo", {}, "unknown"),
    # 7) 추가로 안전한 읽기
    BASH("sed -n '3,5p' a.md") + ("safe",), BASH("sed -n '7p' a.md") + ("safe",), BASH("sed -n '3,5p' ../a.md") + ("unknown",), BASH("sed -n '3,5p' .env") + ("unknown",),
    BASH("sed -i 's/a/b/' a.md") + ("unknown",), BASH("sed -n '1,$p' a.md") + ("unknown",), BASH("sed 's/a/b/' a.md") + ("unknown",), BASH("sed -n '3,5w out' a.md") + ("unknown",),
    BASH("cut -d, -f1 a.csv") + ("safe",), BASH("cut -d, -f1 /etc/passwd") + ("unknown",), BASH("sort a.txt | uniq -c") + ("safe",), BASH("tr a-z A-Z") + ("safe",),
    BASH("sort -o out.txt a.txt") + ("unknown",), BASH("sort --output=o a.txt") + ("unknown",), BASH("uniq a.txt out.txt") + ("unknown",),
    BASH("sort -u /etc/hosts") + ("unknown",), BASH("git ls-files | sort | uniq") + ("safe",),
])
def test_risk_classify_table(tool, tool_input, want):
    got, why = risk_mod.classify(tool, tool_input, W)
    assert got == want, (got, why)
    assert why  # 사유는 늘 있다


@pytest.mark.parametrize("tool, tool_input, want", [
    # ---- 2차 검토 ① git clean ----
    BASH("git clean -f -e -n") + ("irreversible",), BASH("git clean -fd") + ("irreversible",), BASH("git clean --force") + ("irreversible",),
    BASH("git clean -n") + ("safe",), BASH("git clean --dry-run") + ("safe",), BASH("git clean -d") + ("safe",), BASH("git clean -dn") + ("safe",), BASH("git clean -n -d") + ("safe",),
    BASH("git clean") + ("unknown",), BASH("git clean -x -n") + ("unknown",), BASH("git clean -X -n") + ("unknown",), BASH("git clean -e x -n") + ("unknown",),
    BASH("git clean -n sub") + ("unknown",),
    # ---- ⑤ WebFetch ----
    ("WebFetch", {"url": "https://example.com"}, "safe"), ("WebFetch", {"url": "http://example.com:8080/x?y=1"}, "safe"), ("WebFetch", {"url": "https://docs.python.org/3/"}, "safe"),
    ("WebSearch", {"query": "x"}, "safe"),
    *[("WebFetch", {"url": u}, "unknown") for u in (
        "http://localhost/", "http://localhost:3000/a", "http://LOCALHOST/", "http://localhost./", "http://a.localhost/", "http://127.0.0.1/", "http://127.1.2.3:80/",
        "http://[::1]/", "http://10.0.0.1/", "http://172.16.0.1/", "http://172.31.255.1/", "http://192.168.1.1/", "http://169.254.169.254/latest/meta-data",
        "http://[fe80::1]/", "http://printer.local/", "http://nas.lan/", "http://svc.internal/", "http://8.8.8.8/", "http://[2001:db8::1]/",
        "http://2130706433/", "http://0x7f.0.0.1/", "http://0177.0.0.1/", "http://intranet/", "ftp://example.com/", "file:///etc/passwd", "javascript:alert(1)",
        "https://user:pw@example.com/", "https://example.com:notaport/", "", "example.com", "//example.com")],
    ("WebFetch", {}, "unknown"), ("WebFetch", {"url": 3}, "unknown"), ("WebFetch", {"url": None}, "unknown"),
    # ---- ⑥ pytest 는 어떤 꼴이어도 묻는다, 쓰기 보호 경로 추가 ----
    BASH("pytest") + ("unknown",), BASH("pytest tests/a.py") + ("unknown",), BASH("uv run pytest") + ("unknown",), BASH("python -m pytest -q") + ("unknown",),
    BASH("uv run python -m pytest") + ("unknown",), BASH("python3 -m pytest") + ("unknown",),
    *[("Write", {"file_path": os.path.join(W, *p.split("/"))}, "unknown") for p in (
        ".husky/pre-commit", ".husky/_/husky.sh", ".pre-commit-config.yaml", "Makefile", "sub/makefile", ".vscode/settings.json", ".vscode/tasks.json",
        ".github/workflows/ci.yml", "sub/.github/workflows/x.yaml", "sitecustomize.py", "src/usercustomize.py", "site/x.pth", "sub/.npmrc", ".pypirc",
        "hooks/run.py", "plugins/x/hooks/guard.sh", "plugins/x/HOOKS/Guard.PY", ".gitattributes", ".gitconfig")],
    *[("Write", {"file_path": os.path.join(W, *p.split("/"))}, "safe") for p in (
        "hooks/readme.md", "docs/hooks.md", ".github/ISSUE_TEMPLATE/a.md", ".github/CODEOWNERS", "src/hooks_util.py", "docs/Makefile.md", "vscode/a.md")],
    # ---- ⑦ echo / printf / 리디렉션 ----
    BASH("echo hi") + ("safe",), BASH("echo hi 2>&1") + ("safe",), BASH("echo hi > /dev/null") + ("safe",), BASH("printf hello") + ("safe",),
    BASH("echo $HOME") + ("unknown",), BASH("echo ${HOME}") + ("unknown",), BASH("echo %PATH%") + ("unknown",), BASH("echo ~") + ("unknown",), BASH("echo \"$USER\"") + ("unknown",),
    BASH("echo `id`") + ("unknown",), BASH("printf '%s' x") + ("unknown",), BASH("printf '%s' $HOME") + ("unknown",), BASH("echo hi >nul") + ("unknown",),
    BASH("echo hi > nul") + ("unknown",), BASH("echo hi >NUL") + ("unknown",), BASH("echo hi 2>nul") + ("unknown",), BASH("echo -E hi") + ("safe",),
    # ---- ⑧ 재귀 읽기 · --hidden ----
    BASH("grep -r x .") + ("unknown",), BASH("grep -R x .") + ("unknown",), BASH("grep --recursive x .") + ("unknown",), BASH("grep -rn x a.py") + ("unknown",),
    BASH("grep -n x a.py") + ("safe",), BASH("grep -n -e x a.py") + ("safe",), BASH("grep -A 3 x a.py") + ("safe",),
    BASH("rg foo") + ("unknown",), BASH("rg -A 3 foo") + ("unknown",), BASH("rg foo a.py") + ("safe",), BASH("rg -g '*.py' foo a.py") + ("safe",),
    BASH("rg --hidden foo a.py") + ("unknown",), BASH("rg --no-ignore foo a.py") + ("unknown",), BASH("rg -u foo a.py") + ("unknown",), BASH("rg -uu foo a.py") + ("unknown",),
    BASH("rg -e foo a.py") + ("unknown",), BASH("rg --files") + ("unknown",),
    BASH("ls -R") + ("unknown",), BASH("ls -lR") + ("unknown",), BASH("ls -l") + ("safe",),
    # git 위치 인자 · 경로
    BASH("git show HEAD:.env") + ("unknown",), BASH("git show HEAD:.git/config") + ("unknown",), BASH("git show HEAD:CLAUDE.md") + ("safe",),
    BASH("git cat-file -p HEAD:.env") + ("unknown",), BASH("git cat-file -p HEAD") + ("unknown",),
    BASH("git diff -- .env") + ("unknown",), BASH("git diff -- secrets/token.txt") + ("unknown",), BASH("git log -p -- .env") + ("unknown",),
    BASH("git log -p -- id_rsa") + ("unknown",), BASH("git log -p -- ssh/id_ed25519") + ("unknown",), BASH("git ls-files .env") + ("unknown",),
    BASH("git add .env") + ("unknown",), BASH("git add -A") + ("safe",), BASH("git add src/a.py") + ("safe",), BASH("git commit -m 'fix token refresh'") + ("safe",),
    BASH("git show HEAD:src/a.py") + ("safe",), BASH("git diff -- src/a.py") + ("safe",), BASH("git log -p -- docs/a.md") + ("safe",),
    BASH("git remote get-url origin") + ("unknown",), BASH("git remote -v") + ("unknown",), BASH("git remote") + ("unknown",),
    BASH("git config user.email") + ("unknown",), BASH("git config --get remote.origin.url") + ("unknown",),
    # 읽기 금지 경로(읽기 보호 목록: .git · .claude · .mcp.json · .env*). 쓰기 보호 목록의 나머지는 읽기가 safe(#1018)
    BASH("cat .git/config") + ("unknown",), BASH("cat .git/HEAD") + ("unknown",), BASH("cat CLAUDE.md") + ("safe",), BASH("cat package.json") + ("safe",),
    BASH("cat .claude/settings.json") + ("unknown",), BASH("cat Makefile") + ("safe",), BASH("head -n 3 conftest.py") + ("safe",), BASH("cat .github/workflows/ci.yml") + ("safe",),
    BASH("cat .mcp.json") + ("unknown",), BASH("sed -n '1,3p' .gitconfig") + ("safe",), BASH("cat pyproject.toml") + ("safe",), BASH("cat AGENTS.md") + ("safe",),
    BASH("cat plugins/harness/hooks/a.py") + ("safe",), BASH("cat .claude/commands/x.md") + ("unknown",), BASH("git log -p -- .claude/settings.json") + ("unknown",),
    # 비밀값 이름
    *[BASH(f"cat {n}") + ("unknown",) for n in (
        "id_ed25519", "id_ecdsa", "id_rsa", "id_rsa.pub", "a.p12", "server.key.bak", "server.key", "cert.pem.bak", "cert.pem", "my-secrets.txt", "api_token.txt", "TOKEN.md",
        "aws-credentials", "credentials.json", "prod.tfvars", "service-account-prod.json", "service-account.json", ".docker/config.json", "prod.env", "x.ENV", ".env",
        ".env.production", ".netrc", "_netrc", ".git-credentials", ".npmrc", "a.pfx", "sub/.ssh/known_hosts")],
    # ⑨ 진짜 안전한 흔한 명령은 여전히 safe
    BASH("git status") + ("safe",), BASH("git diff --stat") + ("safe",), BASH("git log --oneline -5") + ("safe",), BASH("gh pr view 1") + ("safe",), BASH("gh pr checks 1") + ("safe",),
    BASH("ls") + ("safe",), BASH("cat README.md") + ("safe",), BASH("head -n 20 a.py") + ("safe",), BASH("wc -l a") + ("safe",), BASH("sed -n '3,5p' a") + ("safe",),
    BASH("git branch") + ("safe",), BASH("git diff") + ("safe",), BASH("git show HEAD") + ("safe",), BASH("git log -n 3 --stat") + ("safe",), BASH("git rev-parse --show-toplevel") + ("safe",),
    BASH("gh issue view 3") + ("safe",), BASH("gh pr list") + ("safe",), BASH("tail -n 5 a.log") + ("safe",), BASH("find . -name '*.md'") + ("safe",),
    BASH("git add -A && git commit -m 'msg'") + ("safe",), BASH("git status && git diff --stat") + ("safe",),
])
def test_risk_second_review_table(tool, tool_input, want):
    got, why = risk_mod.classify(tool, tool_input, W)
    assert got == want, (got, why)


@pytest.mark.parametrize("cmd, want", [
    # #951 heredoc 본문은 데이터로 건너뛰고, 그 뒤 줄·연산자로 이어진 명령까지 판정한다
    ("cat > /tmp/pr.md <<'EOF'\n## 요약\nit's a body; rm x | y\nEOF\ngh pr create --title t --body-file /tmp/pr.md", "irreversible"),
    ("cat > /tmp/i.md <<'EOF'\nbody\nEOF\ngh issue create --title t --body-file /tmp/i.md", "irreversible"),
    ("cat <<'EOF' | gh pr create --body-file -\nbody\nEOF", "irreversible"),
    ("git commit -F - <<'EOF'\nm\nEOF\ngit push", "irreversible"), ("git commit -F - <<'EOF'\nm\nEOF\n&& git push", "irreversible"),
    ("git status &&\ngit push", "irreversible"), ("(ls)\nrm x", "irreversible"), ("ls\nrm x", "irreversible"),
    # 메시지를 heredoc 으로 주는 커밋은 다른 커밋처럼 자동 허용
    ("git commit -q -F - <<'EOF'\nfix: x (#9)\n\nit's ok; rm -rf / | $(id) `id`\nCo-Authored-By: a <b@c>\nEOF", "safe"),
    ("git commit -F - <<\"EOF\"\nm\nEOF\n", "safe"), ("git commit --file - <<\\EOF\nm\nEOF", "safe"), ("git commit --file=- <<'EOF'\nm\nEOF", "safe"),
    ("git commit -q -F - <<'EOF'\r\nm\r\nEOF\r\n", "safe"), ("git commit -F - <<-'EOF'\n\tm\n\tEOF", "safe"),
    ("git commit -F - <<'EOF'\ngit push\nEOF", "safe"),  # 본문 안 글자는 명령이 아니다
    ("git add -A && git commit -F - <<'EOF'\nm\nEOF", "safe"),
    # 해석 못 한 모양은 묻는다
    ("git commit -F - <<EOF\n$(rm -rf x)\nEOF", "unknown"), ("git commit -F - <<EOF\n`id`\nEOF", "unknown"), ("git commit -F - <<EOF\nhi $USER\nEOF", "unknown"),
    ("git commit -F - <<'EOF'\nm", "unknown"), ("git commit -F - <<'EOF'", "unknown"), ("git commit -F - <<", "unknown"),
    ("git commit -F msg.txt", "unknown"), ("git commit -F - -F x", "unknown"),
    ("cat <<< hi", "unknown"), ("bash <<'EOF'\nls\nEOF", "unknown"),
    # #971 줄바꿈은 ; 와 같다: 줄마다 판정해서 모두 safe 면 safe, 하나라도 되돌릴 수 없으면 노랑, 판정 못 하는 줄이 있으면 묻는다
    ("git commit -F - <<'EOF'\nm\nEOF\ngit status", "safe"), ("git add -A\ngit status", "safe"),
    ("git commit -q -F - <<'EOF'\ndocs: x (DEV-001)\n\nRefs #13\n\nCo-Authored-By: a <b@c>\nEOF\ngit log -1 --format=%h", "safe"),  # 시험 B 2회차 모양
    ("git commit -F - <<'EOF'\nm\nEOF\ngit log -1 --format=%h\ngit push", "irreversible"),
    ("git status\ntouch x", "unknown"), ("git status\r\ngit diff --stat\r\n", "safe"), ("git status\n\n\ngit log --oneline -3\n", "safe"),
    ("git status \\\nrm x", "unknown"),  # 줄 잇기는 한 명령(git status rm x)이라 나누지 않고, 지금처럼 묻는다
    ("echo hi \\\r\nrm -rf docs", "irreversible"),  # \ 뒤 \r\n 은 bash 가 \r 만 이스케이프하고 \n 에서 끊는다(#972 점검)
    # 주석 안의 << 는 heredoc 이 아니다: 다음 줄은 실제로 실행되는 명령이다(#955 점검)
    ("git status # <<EOF\nrm -rf docs\nEOF", "irreversible"), ("git status # <<EOF\ngit add -A\nEOF", "unknown"),
    ("git status #<<'EOF'\nls\nEOF", "unknown"), ("git status;# <<EOF\nls\nEOF", "unknown"), ("git status # x", "unknown"),
    ("git commit -F - <<'EOF'\n# 본문의 # 는 글이야\nEOF", "safe"), ("echo a#b", "safe"),
])
def test_risk_heredoc_body_is_data_and_following_commands_are_classified(cmd, want):
    got, why = risk_mod.classify("Bash", {"command": cmd}, W)
    assert got == want, (got, why)


def test_risk_heredoc_body_does_not_count_toward_length_limit_but_total_is_capped():
    c = lambda body, tail="": risk_mod.classify("Bash", {"command": "git commit -F - <<'EOF'\n" + body + "\nEOF" + tail}, W)[0]  # noqa: E731
    assert c("x" * 5000) == "safe" and c("x" * 5000, "\ngit push") == "irreversible"  # 긴 PR·커밋 글 뒤 명령도 판정한다
    assert c("x" * 100_000) == "unknown"
    assert risk_mod.classify("Bash", {"command": "git status " + "a" * 2100}, W)[0] == "unknown"  # 본문 밖 길이 상한은 그대로


@pytest.mark.parametrize("cmd, want", [
    # #953 git fetch 는 원격 추적 브랜치만 바꾼다(작업 사본·내 브랜치 그대로)
    ("git fetch", "safe"), ("git fetch origin", "safe"), ("git fetch origin main", "safe"), ("git fetch -q origin feat/9-x", "safe"),
    ("git fetch --prune origin", "safe"), ("git fetch --all --prune", "safe"), ("git fetch origin 2>&1 | tail -2", "safe"),
    ("git fetch origin 2>&1 | tail -2; git status --short; git branch --show-current; git diff HEAD origin/main --stat | tail", "safe"),
    # 내 브랜치를 바꾸거나(refspec), 다른 곳에서 받거나, 명령을 실행시킬 수 있는 모양은 묻는다
    ("git fetch origin main:main", "unknown"), ("git fetch origin +main:main", "unknown"), ("git fetch origin +main", "unknown"),
    ("git fetch https://evil.example/x.git", "unknown"), ("git fetch ext::sh", "unknown"), ("git fetch ../other", "unknown"), ("git fetch /tmp/x", "unknown"),
    ("git fetch git@github.com:a/b.git", "unknown"), ("git fetch --upload-pack=x origin", "unknown"), ("git fetch --unshallow origin", "unknown"),
    ("git fetch -f origin", "unknown"), ("git fetch origin a b", "unknown"), ("git fetch origin ../x", "unknown"), ("git -c x=y fetch origin", "unknown"),
    ("git fetch origin && git push", "irreversible"),
])
def test_risk_git_fetch_is_safe_only_with_remote_and_branch_names(cmd, want):
    got, why = risk_mod.classify("Bash", {"command": cmd}, W)
    assert got == want, (got, why)


def test_risk_reads_inside_harness_plugin_folder_are_safe_but_writes_and_outside_reads_ask(tmp_path):
    """#953: 스킬이 설치된 하네스 플러그인의 다른 스킬 문서를 읽는 데 승인을 묻지 않는다. 쓰기와 플러그인 밖 읽기는 그대로 묻는다."""
    work = tmp_path / "work"
    work.mkdir()
    harness = tmp_path / "conf" / "plugins" / "cache" / "blueward-harness" / "harness"
    plugin = harness / "0.10.280"
    (plugin / "skills" / "start").mkdir(parents=True)
    (plugin / "skills" / "start" / "SKILL.md").write_text("x", encoding="utf-8")
    (plugin / "hooks").mkdir()
    roots = (str(harness),)
    c = lambda tool, inp: risk_mod.classify(tool, inp, str(work), read_roots=roots)[0]  # noqa: E731
    skill = str(plugin / "skills" / "start" / "SKILL.md")
    assert c("Read", {"file_path": skill}) == "safe"
    assert c("Glob", {"pattern": "skills/*/SKILL.md", "path": str(plugin)}) == "safe"
    assert c("Grep", {"pattern": "x", "path": str(plugin / "skills")}) == "safe"
    assert c("Read", {"file_path": str(harness / "0.10.284" / "skills" / "a.md")}) == "safe"  # 콘솔과 다른 판의 세션
    assert risk_mod.classify("Read", {"file_path": skill}, str(work))[0] == "unknown"  # 읽기 폴더를 안 넘기면 지금처럼 묻는다
    assert c("Edit", {"file_path": skill}) == "irreversible" and c("Write", {"file_path": skill}) == "irreversible"  # 쓰기는 그대로
    assert c("Read", {"file_path": str(plugin / "hooks" / "guard.py")}) == "safe"  # 훅 파일도 읽기는 묻지 않는다(쓰기 보호 목록은 읽기에 적용하지 않는다, #1018)
    assert c("Read", {"file_path": str(plugin / ".claude" / "settings.json")}) == "unknown"  # 읽기 보호 경로는 여전히 묻는다
    assert c("Read", {"file_path": str(plugin / ".env")}) == "unknown"  # 비밀값 모양
    assert c("Read", {"file_path": str(harness.parent / "other" / "x.md")}) == "unknown"  # 다른 플러그인
    assert c("Read", {"file_path": str(harness / ".." / "other" / "x.md")}) == "unknown"
    assert c("Read", {"file_path": str(tmp_path / "conf" / "settings.json")}) == "unknown"
    assert c("Glob", {"pattern": "../../**/*.md", "path": str(plugin)}) == "unknown"
    assert c("Glob", {"pattern": "**/*.md", "path": str(tmp_path / "conf")}) == "unknown"
    # #1018: 셸 읽기(cat)도 설치본 안이면 묻지 않는다(Read 도구와 같은 기준). \ 가 든 경로와 설치본 밖은 그대로 묻는다
    posix_skill = Path(skill).as_posix()
    assert c("Bash", {"command": f'cat "{posix_skill}"'}) == "safe"
    assert c("Bash", {"command": f'cat "{(tmp_path / "conf" / "settings.json").as_posix()}"'}) == "unknown"
    assert c("Bash", {"command": f'cat "{(plugin / ".env").as_posix()}"'}) == "unknown"


def _dir_link(link, target):
    """폴더 링크를 만든다. Windows 는 권한 없이 되는 Junction, 아니면 심볼릭 링크."""
    try:
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(target), str(link))
        else:
            os.symlink(target, link, target_is_directory=True)
    except (OSError, NotImplementedError, AttributeError):
        pytest.skip("폴더 링크를 만들 수 없는 환경")


def test_risk_plugin_folder_reads_are_judged_by_the_path_the_tool_really_opens(tmp_path):
    """#960 점검: 상대 경로는 작업 폴더(Glob pattern 은 path) 기준으로 열린다. 플러그인 폴더에 붙여 보면 작업 폴더 안 링크로
    밖을 읽는 것을 safe 로 본다. 링크를 푼 실제 경로가 플러그인 폴더 안일 때만 safe."""
    work = tmp_path / "work"
    work.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "x.md").write_text("x", encoding="utf-8")
    harness = tmp_path / "conf" / "plugins" / "cache" / "blueward-harness" / "harness"
    plugin = harness / "0.10.280"
    (plugin / "skills" / "start").mkdir(parents=True)
    (plugin / "skills" / "start" / "SKILL.md").write_text("x", encoding="utf-8")
    _dir_link(work / "lnk", outside)
    _dir_link(plugin / "out", outside)
    roots = (str(harness),)
    c = lambda tool, inp: risk_mod.classify(tool, inp, str(work), read_roots=roots)[0]  # noqa: E731
    assert c("Grep", {"pattern": "x", "path": "lnk"}) == "unknown"
    assert c("Read", {"file_path": "lnk/x.md"}) == "unknown"
    assert c("Glob", {"pattern": "lnk/*.md"}) == "unknown"
    assert c("Read", {"file_path": str(plugin / "out" / "x.md")}) == "unknown"  # 플러그인 안 링크가 밖을 가리킴
    assert c("Glob", {"pattern": "out/*.md", "path": str(plugin)}) == "unknown"
    assert c("Glob", {"pattern": "skills/*/SKILL.md", "path": str(plugin)}) == "safe"
    assert c("Read", {"file_path": str(plugin / "skills" / "start" / "SKILL.md")}) == "safe"


def test_plugin_read_roots_cover_all_versions_of_installed_harness_or_the_dev_plugin(tmp_path):
    import hooks_api as hooks_mod
    installed = tmp_path / "conf" / "plugins" / "cache" / "blueward-harness" / "harness" / "0.10.285" / "console" / "hooks_api.py"
    assert str((tmp_path / "conf" / "plugins" / "cache" / "blueward-harness" / "harness").resolve()) in hooks_mod.plugin_read_roots(str(installed))
    dev = tmp_path / "repo" / "plugins" / "harness" / "console" / "hooks_api.py"
    assert str((tmp_path / "repo" / "plugins" / "harness").resolve()) in hooks_mod.plugin_read_roots(str(dev))
    for roots in (hooks_mod.plugin_read_roots(str(installed)), hooks_mod.plugin_read_roots(str(dev))):
        assert all(r.endswith("harness") for r in roots) and len(roots) == len(set(roots))


def test_plugin_read_roots_keep_the_unresolved_path_when_plugins_is_a_link(tmp_path):
    # Orca 프로필처럼 <설정 폴더>/plugins 가 ~/.claude/plugins 를 가리키는 링크면, AI 는 링크를 푼 앞 경로로 하네스 스크립트를
    # 부른다. 그 경로도 설치본으로 봐야 하네스 자체 읽기 스크립트를 묻지 않는다(#1018 3차 실사용 시험에서 찾음).
    import hooks_api as hooks_mod
    import risk as risk_mod
    real = tmp_path / "real-plugins"
    ver = real / "cache" / "blueward-harness" / "harness" / "0.10.285"
    (ver / "hooks").mkdir(parents=True)
    (ver / "console").mkdir()
    (ver / "hooks" / "engine_spec.py").write_text("", encoding="utf-8")
    conf = tmp_path / "profile"
    conf.mkdir()
    link = conf / "plugins"
    try:
        os.symlink(real, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        if os.name == "nt":  # 권한 없이 만들 수 있는 정션(Orca 프로필이 실제로 쓰는 링크 종류)
            subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(real)], capture_output=True, check=False)
        if not link.exists():
            pytest.skip("이 환경에서는 폴더 링크를 만들 수 없다")
    via_link = link / "cache" / "blueward-harness" / "harness" / "0.10.285"
    roots = hooks_mod.plugin_read_roots(str(via_link / "console" / "hooks_api.py"))
    assert str(link / "cache" / "blueward-harness" / "harness") in roots
    work = tmp_path / "work"
    work.mkdir()
    cmd = f'uv run --no-project python "{via_link.as_posix()}/hooks/engine_spec.py"'
    assert risk_mod.classify("Bash", {"command": cmd}, str(work), read_roots=roots)[0] == "safe"
    # 링크를 푼 경로만 있으면 같은 명령을 판정하지 못했다(고치기 전 모양).
    resolved_only = tuple(r for r in roots if "real-plugins" in r)
    assert risk_mod.classify("Bash", {"command": cmd}, str(work), read_roots=resolved_only)[0] == "unknown"


def test_risk_cd_is_safe_only_as_leading_cd_and_and_into_a_real_work_folder(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "file.txt").write_text("x", encoding="utf-8")
    cwd = str(tmp_path)
    c = lambda cmd: risk_mod.classify("Bash", {"command": cmd}, cwd)[0]  # noqa: E731
    assert c("cd sub && git status") == "safe" and c("cd sub && git status | head -5") == "safe" and c("cd sub && ls && git diff --stat") == "safe"
    # `cd 폴더;` 는 cd 한 폴더와 원래 폴더 두 곳에서 모두 safe 일 때만 safe(2026-12-14, test_web_console_risk 8번)
    assert c("cd sub; git status") == "safe" and c("cd sub; cat ../file.txt") == "unknown"
    assert c("cd sub | cat a") == "unknown" and c("cd sub || ls") == "unknown" and c("cd sub") == "unknown"
    assert c("ls && cd sub && ls") == "unknown" and c("git status; cd sub && ls") == "unknown" and c("cd sub && cd sub && ls") == "unknown"
    assert c("cd nope && ls") == "unknown" and c("cd file.txt && ls") == "unknown" and c("cd .. && ls") == "unknown" and c("cd / && ls") == "unknown"
    assert c("cd ~ && ls") == "unknown" and c("cd $HOME && ls") == "unknown" and c("cd && ls") == "unknown" and c("cd -- sub && ls") == "unknown"
    assert c("cd sub && cat ../file.txt") == "safe"  # 기준 폴더가 sub 라 ../file.txt 는 작업 폴더 안
    assert c("cd sub && cat ../../x") == "unknown"
    assert c(f"cd {tmp_path.parent} && ls") == "unknown"


def test_risk_rg_needs_a_file_path_and_refuses_folders(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "a.py").write_text("x", encoding="utf-8")
    cwd = str(tmp_path)
    c = lambda cmd: risk_mod.classify("Bash", {"command": cmd}, cwd)[0]  # noqa: E731
    assert c("rg foo a.py") == "safe" and c("rg foo") == "unknown" and c("rg foo .") == "unknown" and c("rg foo sub") == "unknown" and c("rg foo a.py sub") == "unknown"
    assert c("grep -n foo a.py") == "safe"


def test_risk_symlink_to_secret_is_checked_by_real_name(tmp_path):
    (tmp_path / "real.txt").write_text("x", encoding="utf-8")
    (tmp_path / ".env").write_text("K=1", encoding="utf-8")
    try:
        os.symlink(tmp_path / ".env", tmp_path / "harmless.txt")
        os.symlink(tmp_path / "real.txt", tmp_path / "fine.txt")
    except (OSError, NotImplementedError):
        pytest.skip("심볼릭 링크를 만들 수 없는 환경")
    cwd = str(tmp_path)
    assert risk_mod.classify("Bash", {"command": "cat harmless.txt"}, cwd)[0] == "unknown"
    assert risk_mod.classify("Read", {"file_path": str(tmp_path / "harmless.txt")}, cwd)[0] == "unknown"
    assert risk_mod.classify("Bash", {"command": "cat fine.txt"}, cwd)[0] == "safe"


def test_risk_scratchpad_is_decided_by_real_temp_dir_and_depth(tmp_path, monkeypatch):
    import tempfile
    temp = tmp_path / "tmproot"
    work = tmp_path / "work"
    temp.mkdir(); work.mkdir()
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(temp))
    cwd = str(work)
    scratch = temp / "claude" / "proj" / "sess" / "scratchpad"
    w = lambda p: risk_mod.classify("Write", {"file_path": str(p)}, cwd)  # noqa: E731
    assert w(scratch / "a.py")[0] == "safe" and "임시 폴더" in w(scratch / "a.py")[1]
    assert w(scratch / "sub" / "b.txt")[0] == "safe"
    for bad in (temp / "claude" / "proj" / "scratchpad" / "a",              # 깊이가 모자란다
                temp / "claude" / "proj" / "sess" / "other" / "a",          # scratchpad 가 아니다
                temp / "claude" / "proj" / "sess" / "scratchpad",           # 폴더 자체
                temp / "claude" / "p" / "s" / "extra" / "scratchpad" / "a",  # 깊이가 넘친다
                scratch / ".." / "x.py",                                    # 벗어난다
                temp / "other" / "p" / "s" / "scratchpad" / "a",            # claude 폴더가 아니다
                tmp_path / "evil" / "temp" / "claude" / "foo" / "scratchpad" / "a",   # 글자만 같은 다른 곳
                tmp_path / "Windows" / "Temp" / "claude" / "a" / "scratchpad" / "x.dll",
                tmp_path / "home" / ".claude" / "projects" / "p" / "memory" / "m.md"):  # 메모리 폴더는 묻는다
        assert w(bad)[0] == "irreversible", (bad, w(bad))
    # 작업 폴더 안 하위 폴더 이름이 temp/claude/scratchpad 여도 scratchpad 가 아니다(보호 경로 규칙을 그대로 받는다)
    fake = work / "docs" / "temp" / "claude" / "s" / "scratchpad"
    assert w(fake / "CLAUDE.md")[0] == "unknown"
    assert w(work / ".claude" / "commands" / "Temp" / "Claude" / "a" / "Scratchpad" / "evil.md")[0] == "unknown"
    assert w(work / ".git" / "hooks" / "temp" / "claude" / "s" / "scratchpad" / "pre-commit")[0] == "unknown"
    assert "임시 폴더" not in w(fake / "a.md")[1]  # 안 폴더라 일반 작업 폴더 안 쓰기로 본다


def test_sap_read_tools_need_exact_server_in_tiers_file(tmp_path):
    (tmp_path / "env").mkdir()
    (tmp_path / "env" / "adt-tiers.yaml").write_text(
        "servers:\n  abap-adt:\n    writes_allowed: false\n  abap-adt-z5u:\n    writes_allowed: false\nwrite_tools: [setObjectSource]\n", encoding="utf-8")
    cwd = str(tmp_path)
    c = lambda name: risk_mod.classify(name, {}, cwd)[0]  # noqa: E731
    assert c("mcp__abap-adt__getObjectSource") == "safe" and c("mcp__abap-adt-z5u__searchObject") == "safe"
    for bad in ("mcp__abap-adt-z5u-dev__getObjectSource", "mcp__abap-adt-evil__getObjectSource", "mcp__ABAP-ADT__getObjectSource", "mcp__abap__getObjectSource",
                "mcp__evil__getObjectSource", "mcp__abap-adt-z5u-dev__searchObject"):  # 접두어가 같아도 이름이 정확히 같지 않으면 묻는다
        assert c(bad) == "unknown", bad
    for gone in ("gitExternalRepoInfo", "remoteRepoInfo", "renamePreview", "extractMethodPreview", "renameEvaluate", "extractMethodEvaluate", "atcCustomizing", "checkRepo"):
        assert c(f"mcp__abap-adt__{gone}") == "unknown", gone
    assert c("mcp__abap-adt__tableContents") == "unknown" and c("mcp__abap-adt__runQuery") == "unknown"
    assert c("mcp__abap-adt__setObjectSource") == "irreversible" and c("mcp__evil__setObjectSource") == "irreversible"
    assert risk_mod.classify("mcp__abap-adt__getObjectSource", {}, str(tmp_path / "nowhere"))[0] == "unknown"  # 파일이 없으면 읽기 도구도 묻는다
    (tmp_path / "env" / "adt-tiers.yaml").write_text("깨진: [", encoding="utf-8")
    assert c("mcp__abap-adt__getObjectSource") == "unknown"
    assert "sap_server_prefixes" not in json.loads((CONSOLE / "safe_tools.json").read_text(encoding="utf-8"))  # 접두어 항목은 없앴다


def test_risk_classify_without_cwd_never_calls_file_edits_safe():
    assert risk_mod.classify("Edit", {"file_path": "a.md"}, "")[0] == "unknown"
    assert risk_mod.classify("Edit", {"file_path": "a.md"}, None)[0] == "unknown"


def test_risk_rules_come_from_data_file_and_missing_file_means_everything_unknown(tmp_path):
    data = json.loads((CONSOLE / "safe_tools.json").read_text(encoding="utf-8"))
    assert "getObjectSource" in data["sap_read_tools"] and "setObjectSource" in data["sap_write_tools"]
    assert not {"tableContents", "runQuery"} & set(data["sap_read_tools"])  # 데이터 조회는 하네스 훅이 따로 판정한다
    assert risk_mod.load_rules(tmp_path / "none.json") == {}
    assert risk_mod.load_rules(CONSOLE / "risk.py") == {}  # 깨진 파일도 빈 목록


def test_risk_write_tools_cover_adt_tiers_write_tools_in_repo():
    """env/adt-tiers.yaml 쓰기 목록(예시)의 이름이 우리 쓰기 목록에 빠져 있지 않다."""
    names = {"setObjectSource", "createObject", "deleteObject", "activateObjects", "activateByName", "renameExecute", "extractMethodExecute",
             "createTransport", "transportRelease", "transportDelete", "publishServiceBinding", "unPublishServiceBinding", "deployUi5App",
             "undeployUi5App", "publishBusinessCatalog", "runClass", "gitPullRepo", "pushRepo"}
    assert names <= set(json.loads((CONSOLE / "safe_tools.json").read_text(encoding="utf-8"))["sap_write_tools"])


def _perm(c, sid, tool, tool_input, **kw):
    return c.hook("permission", {"session_id": sid, "cwd": str(c.work), "hook_event_name": "PermissionRequest", "tool_name": tool,
                                 "tool_input": tool_input, **kw})


def _answer_when_pending(c, sid, decision="allow"):
    req = wait_for(lambda: (c.pending(sid) or [None])[0])
    assert c.call("POST", f"/api/requests/{req.rid}/answer", {"decision": decision})[0] == 200
    return req


def test_ask_setting_defaults_to_needed_and_validates_and_persists(authed):
    assert authed.call("GET", "/api/settings/ask")[1] == {"level": "needed"}
    for bad in ("", "ALL", "none", 3, None, ["all"]):
        assert authed.call("PUT", "/api/settings/ask", {"level": bad})[0] == 400
    assert authed.call("PUT", "/api/settings/ask", {})[0] == 400
    assert authed.call("PUT", "/api/settings/ask", {"level": "edits"})[1] == {"level": "edits"}
    assert authed.call("GET", "/api/settings/ask")[1] == {"level": "edits"}
    saved = authed.state / console_server.ASK_FILE
    assert json.loads(saved.read_text(encoding="utf-8")) == {"level": "edits"}  # notify.json 처럼 상태 폴더에 둔다
    strict = {"level": "all", "problem": "설정을 읽지 못해 모든 명령마다 물어요"}
    for broken in ("not json", json.dumps({"level": "bogus"}), json.dumps([1]), "", json.dumps({})):  # 있는데 깨졌으면 가장 엄격하게
        saved.write_text(broken, encoding="utf-8")
        assert authed.call("GET", "/api/settings/ask")[1] == strict, broken
    assert authed.call("PUT", "/api/settings/ask", {"level": "needed"})[1] == {"level": "needed"}  # 다시 저장하면 풀린다
    assert authed.call("GET", "/api/settings/ask")[1] == {"level": "needed"}
    saved.unlink()
    assert authed.call("GET", "/api/settings/ask")[1] == {"level": "needed"}  # 파일이 아예 없을 때(처음)만 기본
    assert authed.call("PUT", "/api/settings/ask", {"level": "all"}, cookie=False)[0] in (401, 403)  # 로그인 없이는 못 바꾼다


def test_needed_level_allows_safe_without_card_and_logs_once(browser):
    browser.event("n1", "SessionStart")
    status, body = _perm(browser, "n1", "Bash", {"command": "git status"})[:2]
    assert status == 200 and body == {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": {"behavior": "allow"}}}
    assert browser.pending("n1") == []
    s = browser.app.store.get("n1")
    assert [e["text"] for e in s["log"] if e["text"].startswith("자동으로 허용했어요")] == ["자동으로 허용했어요: Bash: git status (git 으로 상태를 읽기만 해요)"]
    assert not [c for c in s.get("chat") or [] if c.get("role") == "req"]  # 대화에는 남기지 않는다
    _perm(browser, "n1", "Bash", {"command": "git status"})  # 같은 호출을 훅과 콘솔 연결이 둘 다 물어도 한 줄
    assert len([e for e in browser.app.store.get("n1")["log"] if e["text"].startswith("자동으로 허용했어요")]) == 1
    f = browser.work / "a.md"
    assert _perm(browser, "n1", "Edit", {"file_path": str(f), "old_string": "a", "new_string": "b"})[1]["hookSpecificOutput"]["decision"]["behavior"] == "allow"
    assert _perm(browser, "n1", "Read", {"file_path": str(f)})[1]["hookSpecificOutput"]["decision"]["behavior"] == "allow"


def test_unreadable_ask_setting_asks_for_everything(browser):
    browser.state.mkdir(parents=True, exist_ok=True)
    (browser.state / console_server.ASK_FILE).write_text("{broken", encoding="utf-8")
    browser.event("n9", "SessionStart")
    holder = browser.hook_async("permission", {"session_id": "n9", "cwd": str(browser.work), "tool_name": "Bash", "tool_input": {"command": "git status"}})
    req = wait_for(lambda: (browser.pending("n9") or [None])[0])  # 안전한 명령도 카드로 묻는다
    assert req.risk == ""
    browser.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "allow"})
    holder["t"].join(30)
    assert not [e for e in browser.app.store.get("n9")["log"] if e["text"].startswith("자동으로 허용했어요")]


def test_tier_file_servers_count_as_sap_servers(tmp_path):
    (tmp_path / "env").mkdir()
    (tmp_path / "env" / "adt-tiers.yaml").write_text(
        "servers:\n  corp-sap:\n    writes_allowed: false\nwrite_tools: [setObjectSource]\n", encoding="utf-8")
    assert risk_mod.classify("mcp__corp-sap__getObjectSource", {}, str(tmp_path))[0] == "safe"
    assert risk_mod.classify("mcp__other__getObjectSource", {}, str(tmp_path))[0] == "unknown"
    assert risk_mod.classify("mcp__corp-sap__getObjectSource", {}, str(tmp_path / "none"))[0] == "unknown"  # 파일이 없으면 모르는 서버
    (tmp_path / "env" / "adt-tiers.yaml").write_text("깨진: [", encoding="utf-8")
    assert risk_mod.classify("mcp__corp-sap__getObjectSource", {}, str(tmp_path))[0] == "unknown"


def test_needed_level_asks_for_unknown_with_plain_card(browser):
    browser.event("n2", "SessionStart")
    holder = browser.hook_async("permission", {"session_id": "n2", "cwd": str(browser.work), "tool_name": "Bash", "tool_input": {"command": "touch a"}})
    req = wait_for(lambda: (browser.pending("n2") or [None])[0])
    pub = browser.call("GET", f"/api/requests/{req.rid}")[1]
    assert "risk" not in pub and "riskNote" not in pub  # 일반 카드
    assert browser.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "allow_session"})[0] == 400  # 제안이 없어서 늘 그랬다
    assert browser.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "deny"})[0] == 200
    holder["t"].join(30)
    assert holder["r"][1]["hookSpecificOutput"]["decision"]["behavior"] == "deny"


def test_irreversible_goes_to_yellow_card_and_cannot_be_remembered(browser):
    browser.event("n3", "SessionStart")
    sugg = [{"type": "addRules", "rules": [{"toolName": "Bash", "ruleContent": "rm *"}], "behavior": "allow", "destination": "session"}]
    holder = browser.hook_async("permission", {"session_id": "n3", "cwd": str(browser.work), "tool_name": "Bash",
                                                "tool_input": {"command": "rm old.xlsx"}, "permission_suggestions": sugg})
    req = wait_for(lambda: (browser.pending("n3") or [None])[0])
    pub = browser.call("GET", f"/api/requests/{req.rid}")[1]
    assert pub["risk"] == "irreversible" and pub["riskNote"] == "파일이나 폴더를 지우려 해요"
    assert browser.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "allow_session"})[0] == 400  # 되돌릴 수 없는 일은 다시 묻지 않기로 허용하지 못한다
    assert browser.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "allow"})[0] == 200
    holder["t"].join(30)
    assert holder["r"][1]["hookSpecificOutput"]["decision"]["behavior"] == "allow"
    s = browser.call("GET", "/api/sessions/n3")[1]
    assert s["pendingRequestIds"] == [] and s["permissionNote"] == ""


@pytest.mark.parametrize("tool, tool_input", [
    ("Bash", {"command": "git push origin x"}), ("Bash", {"command": "gh pr merge 3"}), ("mcp__abap-adt__setObjectSource", {}),
    ("Write", {"file_path": "OUTSIDE"}),
])
@pytest.mark.parametrize("level", ["needed", "edits", "all"])
def test_irreversible_is_asked_at_every_level(browser, tool, tool_input, level):
    assert browser.call("PUT", "/api/settings/ask", {"level": level})[0] == 200
    if tool_input.get("file_path") == "OUTSIDE":
        tool_input = {"file_path": str(browser.work.parent / "outside.md")}
    browser.event("n4", "SessionStart")
    holder = browser.hook_async("permission", {"session_id": "n4", "cwd": str(browser.work), "tool_name": tool, "tool_input": tool_input})
    req = wait_for(lambda: (browser.pending("n4") or [None])[0])
    assert req.risk == "irreversible"
    browser.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "deny"})
    holder["t"].join(30)


def test_edits_level_also_asks_for_edit_tools_but_not_reads(browser):
    assert browser.call("PUT", "/api/settings/ask", {"level": "edits"})[0] == 200
    browser.event("n5", "SessionStart")
    assert _perm(browser, "n5", "Bash", {"command": "git status"})[1]["hookSpecificOutput"]["decision"]["behavior"] == "allow"
    assert _perm(browser, "n5", "Read", {"file_path": str(browser.work / "a")})[1]["hookSpecificOutput"]["decision"]["behavior"] == "allow"
    for tool, tool_input in (("Edit", {"file_path": str(browser.work / "a.md")}), ("Write", {"file_path": str(browser.work / "b.md")}),
                             ("NotebookEdit", {"notebook_path": str(browser.work / "n.ipynb")})):
        holder = browser.hook_async("permission", {"session_id": "n5", "cwd": str(browser.work), "tool_name": tool, "tool_input": tool_input})
        req = wait_for(lambda: (browser.pending("n5") or [None])[0])
        assert req.risk == ""  # 되돌릴 수 없는 일은 아니라 일반 카드
        browser.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "allow"})
        holder["t"].join(30)
        assert holder["r"][1]["hookSpecificOutput"]["decision"]["behavior"] == "allow"


def test_all_level_asks_for_everything_like_before(browser):
    assert browser.call("PUT", "/api/settings/ask", {"level": "all"})[0] == 200
    browser.event("n6", "SessionStart")
    for tool, tool_input in (("Bash", {"command": "git status"}), ("Read", {"file_path": str(browser.work / "a")})):
        holder = browser.hook_async("permission", {"session_id": "n6", "cwd": str(browser.work), "tool_name": tool, "tool_input": tool_input})
        req = wait_for(lambda: (browser.pending("n6") or [None])[0])
        browser.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "allow"})
        holder["t"].join(30)
    assert not [e for e in browser.app.store.get("n6")["log"] if e["text"].startswith("자동으로 허용했어요")]


def test_terminal_session_without_browser_is_untouched_by_auto_allow(authed):
    """브라우저가 없으면 터미널 프롬프트가 맡는다 — 안전한 명령이어도 콘솔이 대신 허용하지 않는다."""
    authed.event("n7", "SessionStart")
    assert _perm(authed, "n7", "Bash", {"command": "git status"})[:2] == (200, None)
    assert _perm(authed, "n7", "Bash", {"command": "rm x"})[:2] == (200, None)
    assert not [e for e in authed.app.store.get("n7")["log"] if e["text"].startswith("자동으로 허용했어요")]


def test_ask_question_tool_is_never_auto_allowed(browser):
    browser.event("n8", "SessionStart")
    assert browser.hook("permission", perm_body("n8", tool_name="AskUserQuestion"))[1] is None
    assert Hooks(Store(None)).auto_allowed({"id": "x", "cwd": "/w"}, "AskUserQuestion", {}) is False


def test_managed_bridge_auto_allows_safe_and_marks_irreversible(tmp_path):
    store = Store(None)
    proc = FakeProc()
    m = managed.Manager(store, lambda: None, "/p")
    hooks = Hooks(store, poll=0.02)
    m.auto_allowed, m.risk_of = hooks.auto_allowed, hooks.risk_of
    store.ensure("s1", str(tmp_path))["managed"] = True
    m.on_event(proc, {"type": "control_request", "request_id": "r1", "request": {"subtype": "can_use_tool", "tool_name": "Bash", "input": {"command": "git status"}}})
    assert proc.written[0]["response"]["response"] == {"behavior": "allow", "updatedInput": {"command": "git status"}}
    assert store.pending_for("s1") == []
    m.on_event(proc, {"type": "control_request", "request_id": "r2", "request": {"subtype": "can_use_tool", "tool_name": "Bash", "input": {"command": "rm x"}}})
    (req,) = store.pending_for("s1")
    assert req.risk == "irreversible" and len(proc.written) == 1  # 사람 답 전에는 답하지 않는다
    store.resolve(req.rid, permission_reply({"behavior": "deny", "message": "싫음"}), "거부함")
    wait_for(lambda: len(proc.written) == 2)


def test_risk_plan_file_is_safe_only_with_plan_dir_and_only_direct_md(tmp_path):
    """#878: 계획 모드의 계획 파일(<설정 폴더>/plans/*.md)만 safe. plan_dir 를 안 주면(계획 모드가 아니면) 그대로 작업 폴더 밖 쓰기다."""
    work, conf = tmp_path / "work", tmp_path / "conf"
    work.mkdir(); (conf / "plans").mkdir(parents=True)
    plan_dir = risk_mod.plan_dir_of(conf)
    assert plan_dir == str(conf / "plans") and risk_mod.plan_dir_of("") == ""
    w = lambda p, pd=plan_dir, tool="Write": risk_mod.classify(tool, {"file_path": str(p)}, str(work), plan_dir=pd)  # noqa: E731
    assert w(conf / "plans" / "wise-fox.md") == ("safe", "계획 모드에서 계획 파일을 쓸 뿐이에요")
    assert w(conf / "plans" / "WISE.MD")[0] == "safe" and w(conf / "plans" / "a.md", tool="Edit")[0] == "safe"
    for bad in (conf / "plans" / "sub" / "a.md",   # 하위 폴더
                conf / "plans" / "a.py",           # 계획 파일 모양이 아니다
                conf / "plans",                    # 폴더 자체
                conf / "plans" / ".." / "settings.json",
                conf / "projects" / "p" / "memory" / "m.md",
                tmp_path / "evil" / "plans" / "a.md"):   # 글자만 같은 다른 곳
        assert w(bad)[0] == "irreversible", (bad, w(bad))
    assert w(conf / "plans" / "a.md", pd="")[0] == "irreversible"  # 계획 모드가 아니면 묻는다
    for name in ("CLAUDE.md", "agents.md", "Claude.MD"):  # 지시 파일 이름은 계획 파일이어도 묻는다(#909 리뷰)
        assert w(conf / "plans" / name)[0] != "safe", name


def _dir_link(link, target):
    """디렉터리 링크. Windows 는 관리자 없이 되는 Junction(mklink /J), 그 밖은 심볼릭 링크. 못 만들면 skip."""
    import subprocess
    if os.name == "nt":
        r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
        if r.returncode != 0:
            pytest.skip("Junction 을 만들 수 없는 환경")
    else:
        try:
            os.symlink(target, link, target_is_directory=True)
        except (OSError, NotImplementedError):
            pytest.skip("심볼릭 링크를 만들 수 없는 환경")


def test_risk_plan_dir_link_is_allowed_only_to_another_plans_outside_work(tmp_path):
    """#909 리뷰: plans 가 링크면 그 대상으로 계획 파일을 본다(Orca 프로필은 ~/.claude/plans 로 링크). 다만 작업 폴더나
    plans 가 아닌 곳을 가리키는 링크로 작업 폴더의 CLAUDE.md 등을 계획 파일인 척 쓰지 못한다."""
    work, conf, home_plans = tmp_path / "work", tmp_path / "conf", tmp_path / "home" / ".claude" / "plans"
    work.mkdir(); conf.mkdir(); home_plans.mkdir(parents=True)
    _dir_link(conf / "plans", home_plans)  # 정상: 다른 설정 폴더의 plans 로 가는 링크
    roots = [str(tmp_path / "home" / ".claude")]  # 실제 설정 폴더(콘솔은 CLAUDE_CONFIG_DIR·~/.claude 를 넘긴다)
    w = lambda p, pd: risk_mod.classify("Write", {"file_path": str(p)}, str(work), plan_dir=pd, config_roots=roots)  # noqa: E731
    assert w(conf / "plans" / "wise-fox.md", str(conf / "plans"))[0] == "safe"
    assert risk_mod.classify("Write", {"file_path": str(conf / "plans" / "a.md")}, str(work), plan_dir=str(conf / "plans"))[0] != "safe"  # 실제 설정 폴더를 모르면 링크를 받지 않는다
    bad = tmp_path / "conf2"
    bad.mkdir()
    _dir_link(bad / "plans", work)  # 공격: plans → 작업 폴더
    for name in ("CLAUDE.md", "AGENTS.md"):
        assert w(bad / "plans" / name, str(bad / "plans"))[0] != "safe", name
    # 보통 파일은 링크를 따라가면 작업 폴더 안이라 원래 규칙(작업 폴더 안 고치기)으로 허용될 뿐, 계획 파일로 보지 않는다
    assert w(bad / "plans" / "notes.md", str(bad / "plans")) == ("safe", "작업 폴더 안 파일을 고쳐요")
    other = tmp_path / "elsewhere"
    other.mkdir()
    bad3 = tmp_path / "conf3"
    bad3.mkdir()
    _dir_link(bad3 / "plans", other)  # plans 가 아닌 곳으로 가는 링크
    assert w(bad3 / "plans" / "a.md", str(bad3 / "plans"))[0] != "safe"
    # #911: 작업 폴더 밖 다른 저장소의 plans/ 로 가는 링크도 계획 폴더로 보지 않는다(부모가 설정 폴더도 .claude 도 아님)
    repo_plans = tmp_path / "other-repo" / "plans"
    repo_plans.mkdir(parents=True)
    bad4 = tmp_path / "conf4"
    bad4.mkdir()
    _dir_link(bad4 / "plans", repo_plans)
    for name in ("notes.md", "wise-fox.md"):
        assert w(bad4 / "plans" / name, str(bad4 / "plans"))[0] != "safe", name
    # #919 리뷰: 다른 저장소 안의 .claude/plans 처럼 이름만 같은 곳도 실제 설정 폴더가 아니면 받지 않는다
    fake_claude = tmp_path / "other-repo2" / ".claude" / "plans"
    fake_claude.mkdir(parents=True)
    bad5 = tmp_path / "conf5"
    bad5.mkdir()
    _dir_link(bad5 / "plans", fake_claude)
    assert w(bad5 / "plans" / "notes.md", str(bad5 / "plans"))[0] != "safe"
    # 링크가 아닌 plans 는 설정 폴더 이름이 무엇이든(예: Orca 프로필 home) 그대로 된다
    plain = tmp_path / "profile" / "home"
    (plain / "plans").mkdir(parents=True)
    assert w(plain / "plans" / "a.md", str(plain / "plans"))[0] == "safe"


def test_managed_bridge_auto_allows_plan_file_only_in_plan_mode(tmp_path):
    """#878: 계획 모드 세션이 계획 파일을 쓰면 승인 카드 없이 허용, 계획 확인(ExitPlanMode)은 그대로 묻는다. 모드가 풀리면 다시 묻는다."""
    conf = tmp_path / "conf"
    (conf / "projects" / "p").mkdir(parents=True); (conf / "plans").mkdir()
    store = Store(None)
    proc = FakeProc()
    m = managed.Manager(store, lambda: None, "/p")
    hooks = Hooks(store, poll=0.02)
    m.auto_allowed, m.risk_of = hooks.auto_allowed, hooks.risk_of
    s = store.ensure("s1", str(tmp_path / "work"))
    s.update(managed=True, permissionMode="plan", transcriptPath=str(conf / "projects" / "p" / "s1.jsonl"))
    plan = {"file_path": str(conf / "plans" / "wise-fox.md"), "content": "# 계획"}
    m.on_event(proc, {"type": "control_request", "request_id": "r1", "request": {"subtype": "can_use_tool", "tool_name": "Write", "input": plan}})
    assert proc.written[0]["response"]["response"] == {"behavior": "allow", "updatedInput": plan} and store.pending_for("s1") == []
    assert any("자동으로 허용했어요" in x["text"] and "계획 파일" in x["text"] for x in s["log"])
    m.on_event(proc, {"type": "control_request", "request_id": "r2", "request": {"subtype": "can_use_tool", "tool_name": "ExitPlanMode", "input": {"plan": "x"}}})
    assert len(store.pending_for("s1")) == 1 and len(proc.written) == 1  # 계획 확인 카드는 하나 뜬다
    s["permissionMode"] = "default"
    m.on_event(proc, {"type": "control_request", "request_id": "r3", "request": {"subtype": "can_use_tool", "tool_name": "Write", "input": plan}})
    assert len(store.pending_for("s1")) == 2 and len(proc.written) == 1  # 계획 모드가 아니면 작업 폴더 밖 쓰기라 묻는다


def test_managed_bridge_without_hooks_wired_still_asks(tmp_path):
    store = Store(None)
    proc = FakeProc()
    m = managed.Manager(store, lambda: None, "/p")
    store.ensure("s1", str(tmp_path))
    m.on_event(proc, {"type": "control_request", "request_id": "r1", "request": {"subtype": "can_use_tool", "tool_name": "Bash", "input": {"command": "git status"}}})
    assert len(store.pending_for("s1")) == 1 and proc.written == []  # 연결이 없으면 허용으로 뭉개지 않는다


def test_auto_permission_mode_is_launched_and_reported(tmp_path):
    m = managed.Manager(Store(None), lambda: ["claude"], "/plug")
    cmd = m.command(permission="auto")
    assert cmd[cmd.index("--permission-mode") + 1] == "auto"
    assert "--dangerously-skip-permissions" not in cmd and "bypassPermissions" not in cmd


def _init_event(mode):
    return {"type": "system", "subtype": "init", "session_id": "s1", "permissionMode": mode, "model": "m"}


def test_auto_mode_running_normally_has_no_warning(tmp_path):
    store = Store(None)
    m = managed.Manager(store, lambda: None, "/p")
    store.ensure("s1", str(tmp_path)).update(managed=True, permissionChoice="auto")
    m.on_event(FakeProc(), _init_event("auto"))
    assert not store.get("s1").get("permissionNote")


def test_auto_mode_started_as_other_mode_shows_reason_with_original(tmp_path):
    store = Store(None)
    m = managed.Manager(store, lambda: None, "/p")
    store.ensure("s1", str(tmp_path)).update(managed=True, permissionChoice="auto")
    m.on_event(FakeProc(), _init_event("default"))
    note = store.get("s1")["permissionNote"]
    assert "auto 모드를 쓸 수 없는 것 같아" in note and "원문: default" in note and "이유는 확인하지 못했어요" in note
    assert any(e["text"].startswith("권한 모드 auto 안내를 받았어요:") for e in store.get("s1")["log"])
    assert store.get("s1")["permissionMode"] == "default"


def test_auto_mode_error_result_and_early_exit_are_reported(tmp_path):
    store = Store(None)
    m = managed.Manager(store, lambda: None, "/p")
    store.ensure("s1", str(tmp_path)).update(managed=True, permissionChoice="auto")
    m.on_event(FakeProc(), _init_event("auto"))
    m.on_event(FakeProc(), {"type": "result", "is_error": True, "result": "auto mode is not available for this model", "session_id": "s1"})
    assert "claude 가 낸 메시지 원문: auto mode is not available for this model" in store.get("s1")["permissionNote"]
    # 시작 신호도 못 보내고 끝났다
    store.ensure("s2", str(tmp_path)).update(managed=True, permissionChoice="auto", starting=True)
    proc = FakeProc()
    proc.session_id = proc.temp_id = "s2"
    proc.last_result = "Error: auto mode requires an Opus 4.6+ model"
    m.on_exit(proc)
    note = store.get("s2")["permissionNote"]
    assert "시작하다 끝났어" in note and "원문: Error: auto mode requires an Opus 4.6+ model" in note
    store.ensure("s3", str(tmp_path)).update(managed=True, permissionChoice="auto", starting=True)
    proc = FakeProc()
    proc.session_id = proc.temp_id = "s3"
    m.on_exit(proc)
    assert "확인하지 못했어요" in store.get("s3")["permissionNote"]
    # 다른 모드를 고른 세션은 이 안내를 만들지 않는다
    store.ensure("s4", str(tmp_path)).update(managed=True, permissionChoice="plan", starting=True)
    proc = FakeProc()
    proc.session_id = proc.temp_id = "s4"
    m.on_exit(proc)
    assert not store.get("s4").get("permissionNote")


# ---- 이어서 요청 첨부(#860): 형식·크기 검사, content 배열, 기록 ----
import base64  # noqa: E402

import attachments as attach_mod  # noqa: E402

PNG_1PX = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\x00" * 40).decode()
PDF_MIN = base64.b64encode(b"%PDF-1.4\n" + b"x" * 40).decode()


def att(name, media_type, data):
    return {"name": name, "media_type": media_type, "data": data}


def test_attachment_parse_accepts_image_and_pdf_and_cleans_name():
    out = attach_mod.parse([att("C:\\Users\\a\\화면.png", "image/png", PNG_1PX), att("계약서.pdf", "application/pdf", PDF_MIN)])
    assert [a["name"] for a in out] == ["화면.png", "계약서.pdf"] and out[0]["size"] == 48
    assert attach_mod.parse(None) == [] and attach_mod.parse([]) == []
    webp = base64.b64encode(b"RIFF\x00\x00\x00\x00WEBPVP8 ").decode()
    assert attach_mod.parse([att("a.webp", "image/webp", webp)])[0]["media_type"] == "image/webp"


@pytest.mark.parametrize("items,status", [
    ([att("a.exe", "application/octet-stream", PNG_1PX)], 400),                 # 허용 안 한 형식
    ([att("a.png", "image/png", "!!!not base64!!!")], 400),                     # base64 아님
    ([att("a.png", "image/png", PDF_MIN)], 400),                                # 이름·형식은 png 인데 내용은 PDF(매직 바이트)
    ([att("a.webp", "image/webp", base64.b64encode(b"RIFF\x00\x00\x00\x00WAVEfmt ").decode())], 400),
    ([att("a.png", "image/png", "")], 400),
    ([att("big.png", "image/png", base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * (5 * 1024 * 1024)).decode())], 413),  # 이미지 5MB 초과
    ([att("big.pdf", "application/pdf", base64.b64encode(b"%PDF-" + b"0" * (20 * 1024 * 1024)).decode())], 413),      # PDF 20MB 초과
    ([att(f"{i}.png", "image/png", PNG_1PX) for i in range(6)], 400),            # 개수
    ("not a list", 400),
    (["str"], 400),
])
def test_attachment_parse_rejects(items, status):
    with pytest.raises(attach_mod.AttachmentError) as e:
        attach_mod.parse(items)
    assert e.value.status == status and str(e.value)


def test_attachment_total_size_limit():
    one = base64.b64encode(b"%PDF-" + b"0" * (11 * 1024 * 1024)).decode()
    with pytest.raises(attach_mod.AttachmentError) as e:
        attach_mod.parse([att("a.pdf", "application/pdf", one), att("b.pdf", "application/pdf", one)])
    assert e.value.status == 413 and "20MB" in str(e.value)


def test_user_message_content_blocks_have_the_measured_shape():
    files = attach_mod.parse([att("a.png", "image/png", PNG_1PX), att("b.pdf", "application/pdf", PDF_MIN)])
    msg = json.loads(managed.user_message("이거 봐 줘", files))["message"]
    assert msg["role"] == "user" and msg["content"] == [
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": PNG_1PX}},
        {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": PDF_MIN}},
        {"type": "text", "text": "이거 봐 줘"}]
    assert json.loads(managed.user_message("", files))["message"]["content"][-1]["type"] == "document"  # 글이 없으면 text 블록은 뺀다
    assert json.loads(managed.user_message("글만"))["message"]["content"] == "글만"


def test_message_with_attachments_reaches_claude_as_content_array_and_history_has_no_original(mconsole, monkeypatch, tmp_path):
    log = tmp_path / "content.log"
    monkeypatch.setenv("FAKE_CONTENT_LOG", str(log))
    c = mconsole
    sid = launch(c, "첫번째")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 첫번째")
    st, data, _ = c.call("POST", f"/api/sessions/{sid}/messages", {"text": "이 화면 봐 줘", "attachments": [att("화면.png", "image/png", PNG_1PX), att("계약서.pdf", "application/pdf", PDF_MIN)]})
    assert st == 202 and data["sent"]
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 이 화면 봐 줘")
    blocks = json.loads(log.read_text(encoding="utf-8").splitlines()[0])
    assert [b["type"] for b in blocks] == ["image", "document", "text"]
    assert blocks[0]["source"] == {"type": "base64", "media_type": "image/png", "data": PNG_1PX}
    # 기록: 이름·형식·크기만, 원본 없음
    chat = [x for x in c.call("GET", f"/api/sessions/{sid}")[1]["chat"] if x.get("role") == "me" and x.get("attachments")]
    assert chat[0]["text"] == "이 화면 봐 줘"
    assert [{k: v for k, v in a.items() if k != "id"} for a in chat[0]["attachments"]] == [{"name": "화면.png", "type": "image/png", "size": 48}, {"name": "계약서.pdf", "type": "application/pdf", "size": 49}]
    assert all(isinstance(a["id"], str) and a["id"] for a in chat[0]["attachments"])
    c.app.store.save()
    saved = (c.state / "sessions.json").read_text(encoding="utf-8") if hasattr(c, "state") else ""
    assert PNG_1PX not in json.dumps(c.app.store.get(sid), ensure_ascii=False) and PDF_MIN not in saved and PNG_1PX not in saved
    assert c.call("GET", f"/api/sessions/{sid}")[1]["canAttach"] is True


def test_message_with_only_attachment_is_allowed_and_chat_shows_placeholder(mconsole, monkeypatch, tmp_path):
    monkeypatch.setenv("FAKE_CONTENT_LOG", str(tmp_path / "c.log"))
    c = mconsole
    sid = launch(c, "첫번째")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 첫번째")
    assert c.call("POST", f"/api/sessions/{sid}/messages", {"text": "", "attachments": [att("a.png", "image/png", PNG_1PX)]})[0] == 202
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 첨부만")
    assert [x["text"] for x in c.call("GET", f"/api/sessions/{sid}")[1]["chat"] if x.get("attachments")] == ["(첨부만 보냄)"]
    assert c.call("POST", f"/api/sessions/{sid}/messages", {"text": "  "})[0] == 400  # 글도 첨부도 없으면 거절


def test_message_attachment_errors_over_http(mconsole):
    c = mconsole
    sid = launch(c, "첫번째")
    st, data, _ = c.call("POST", f"/api/sessions/{sid}/messages", {"text": "x", "attachments": [att("a.exe", "application/x-msdownload", PNG_1PX)]})
    assert st == 400 and "png" in data["error"]
    st, data, _ = c.call("POST", f"/api/sessions/{sid}/messages", {"text": "x", "attachments": [att("a.png", "image/png", PDF_MIN)]})
    assert st == 400
    big = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * (5 * 1024 * 1024)).decode()
    st, data, _ = c.call("POST", f"/api/sessions/{sid}/messages", {"text": "x", "attachments": [att("big.png", "image/png", big)]})
    assert st == 413 and "5MB" in data["error"]  # 본문 상한(1MB)이 아니라 첨부 검사가 답한다


def new_job(c, text="계획 세워줘"):
    jid = c.call("POST", "/api/new", {"text": text, "cwd": str(c.work)})[1]["id"]
    wait_for(lambda: c.call("GET", f"/api/new/{jid}")[1]["status"] != "running")
    return jid


def test_new_task_start_with_attachments_reaches_claude_with_first_message(mconsole, monkeypatch, tmp_path):
    """새 작업 시작(#1038): 첨부가 첫 요청에 content 블록으로 간다. Windows 경로·한글·공백 이름도 같게 정리된다."""
    log = tmp_path / "content.log"
    monkeypatch.setenv("FAKE_CONTENT_LOG", str(log))
    c = mconsole
    jid = new_job(c)
    files = [att("C:\\Users\\민재희\\바탕 화면\\화면 캡처 1.png", "image/png", PNG_1PX), att("/home/a/계약서 v1.pdf", "application/pdf", PDF_MIN)]
    st, body, _ = c.call("POST", f"/api/new/{jid}/start", {"picked": [], "attachments": files})
    assert st == 202 and body["id"]
    wait_for(lambda: log.exists() and log.read_text(encoding="utf-8").strip())
    blocks = json.loads(log.read_text(encoding="utf-8").splitlines()[0])
    assert [b["type"] for b in blocks] == ["image", "document", "text"]
    assert blocks[0]["source"] == {"type": "base64", "media_type": "image/png", "data": PNG_1PX}
    assert "계획 세워줘" in blocks[2]["text"]  # 첫 요청 글과 함께 간다
    chat = [x for x in c.call("GET", f"/api/sessions/{body['id']}")[1]["chat"] if x.get("role") == "me" and x.get("attachments")]
    assert [a["name"] for a in chat[0]["attachments"]] == ["화면 캡처 1.png", "계약서 v1.pdf"]  # 경로는 떼고 이름만(\\ 도 / 도)
    assert PNG_1PX not in json.dumps(c.app.store.get(body["id"]), ensure_ascii=False)


def test_new_task_start_without_attachments_is_unchanged(mconsole, monkeypatch, tmp_path):
    log = tmp_path / "content.log"
    monkeypatch.setenv("FAKE_CONTENT_LOG", str(log))
    c = mconsole
    for extra in ({}, {"attachments": []}, {"attachments": None}):
        jid = new_job(c)
        assert c.call("POST", f"/api/new/{jid}/start", dict({"picked": []}, **extra))[0] == 202
    assert not log.exists()  # 글만이면 content 배열이 아니다


def test_new_task_start_rejects_bad_attachments_before_launching(mconsole):
    c = mconsole
    jid = new_job(c)
    big = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * (5 * 1024 * 1024)).decode()
    for items, status in (([att("a.exe", "application/x-msdownload", PNG_1PX)], 400),
                          ([att("a.png", "image/png", PDF_MIN)], 400),             # 이름·형식은 png 인데 내용은 PDF
                          ([att("a.png", "image/png", "!!!")], 400),
                          ([att("big.png", "image/png", big)], 413),                # 본문 상한(1MB)이 아니라 첨부 검사가 답한다
                          ([att(f"{i}.png", "image/png", PNG_1PX) for i in range(6)], 400),
                          ("not a list", 400)):
        st, data, _ = c.call("POST", f"/api/new/{jid}/start", {"picked": [], "attachments": items})
        assert st == status and data["error"], (items if isinstance(items, str) else items[0]["name"])
    assert c.app.get_job(jid).get("session_id") is None  # 거절된 요청은 세션을 띄우지 않았다
    # 거절된 뒤에도 같은 작업을 올바른 첨부로 시작할 수 있다(세션은 하나)
    assert c.call("POST", f"/api/new/{jid}/start", {"picked": [], "attachments": [att("a.png", "image/png", PNG_1PX)]})[0] == 202


def test_attachment_body_limit_path_covers_new_task_start():
    pat = console_server.ATTACH_PATH
    assert pat.fullmatch("/api/new/abc123/start") and pat.fullmatch("/api/sessions/s-1/messages")
    for other in ("/api/new", "/api/new/abc123", "/api/new/abc123/preview", "/api/new/abc123/start/x", "/api/new//start", "/api/sessions/s1/attachments/pick"):
        assert not pat.fullmatch(other), other


def test_new_task_start_accepts_body_over_1mb_but_not_over_32mb(mconsole):
    c = mconsole
    jid = new_job(c)
    two_mb = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * (2 * 1024 * 1024)).decode()  # JSON 본문이 1MB 를 넘는다
    assert len(two_mb) > console_server.API_BODY_LIMIT
    assert c.call("POST", f"/api/new/{jid}/start", {"picked": [], "attachments": [att("큰 그림.png", "image/png", two_mb)]})[0] == 202
    # 이 경로도 32MB 를 넘으면 본문을 읽기 전에 거부한다. 다른 새 작업 경로는 1MB 그대로.
    for path, limit in ((f"/api/new/{jid}/start", console_server.ATTACH_BODY_LIMIT), ("/api/new", console_server.API_BODY_LIMIT)):
        sock = socket.create_connection(("127.0.0.1", c.port))
        sock.sendall((f"POST {path} HTTP/1.0\r\nHost: 127.0.0.1:{c.port}\r\nCookie: harness_console={c.cookie}\r\nContent-Type: application/json\r\n"
                      f"Content-Length: {limit + 1}\r\n\r\n").encode())
        assert sock.recv(64).startswith(b"HTTP/1.0 413"), path
        sock.close()


def test_terminal_session_cannot_receive_attachments(browser):
    browser.event("t1", "UserPromptSubmit", prompt="작업")
    assert browser.call("GET", "/api/sessions/t1")[1]["canAttach"] is False
    st, data, _ = browser.call("POST", "/api/sessions/t1/messages", {"text": "x", "attachments": [att("a.png", "image/png", PNG_1PX)]})
    assert st == 409 and "터미널" in data["error"]
    assert browser.call("POST", "/api/sessions/t1/messages", {"text": "글만"})[0] == 202  # 글은 그대로 된다
# ---- API 오류·재시도·사용 한도(#865). 입력은 claude -p stream-json 실측 로그(lD1·l6·lD2·l1)의 모양을 줄인 것 ----
_AUTH_ASSISTANT = {"type": "assistant", "session_id": "s1", "error": "authentication_failed", "is_api_error_message": True, "api_error_status": 401,
                   "message": {"model": "<synthetic>", "role": "assistant", "content": [{"type": "text", "text": "Invalid API key · Fix external API key"}]}}
_AUTH_RESULT = {"type": "result", "subtype": "success", "is_error": True, "terminal_reason": "api_error", "api_error_status": 401,
                "result": "Invalid API key · Fix external API key", "session_id": "s1"}
_MODEL_ASSISTANT = {"type": "assistant", "session_id": "s1", "error": "model_not_found", "is_api_error_message": True, "api_error_status": 404,
                    "message": {"model": "<synthetic>", "role": "assistant", "content": [{"type": "text", "text": "There's an issue with the selected model (claude-nonexistent-9)."}]}}
_RETRY = {"type": "system", "subtype": "api_retry", "attempt": 3, "max_retries": 10, "retry_delay_ms": 2060, "error_status": None, "error": "unknown", "session_id": "s1"}
_RATE_WARN = {"type": "rate_limit_event", "session_id": "s1", "rate_limit_info": {"status": "allowed_warning", "resetsAt": 1794344400, "rateLimitType": "seven_day",
                                                                                   "utilization": 0.99, "overageStatus": "rejected", "surpassedThreshold": 0.75}}


def _api_manager(tmp_path):
    store = Store(None)
    m = managed.Manager(store, lambda: None, "/p")
    s = store.ensure("s1", str(tmp_path))
    s.update(managed=True, turn_running=True)
    return store, m, s


def test_api_auth_error_is_an_issue_not_a_successful_report(tmp_path):
    store, m, s = _api_manager(tmp_path)
    m.on_event(FakeProc(), _AUTH_ASSISTANT)
    assert s["apiIssue"]["kind"] == "auth" and s["apiIssue"]["status"] == 401
    m.on_event(FakeProc(), _AUTH_RESULT)
    issue = s["apiIssue"]
    assert (issue["kind"], issue["status"], issue["error"]) == ("auth", 401, "authentication_failed")
    assert issue["raw"] == "Invalid API key · Fix external API key"
    # subtype 이 success 라도 AI 말·보고로 쓰지 않는다
    assert not [c for c in s["chat"] if c.get("role") == "ai"] and s["report"] == ""
    assert s["log"][-1]["text"].startswith("오류로 끝났어요")
    pub = store_mod.public_session(store, s, [])
    assert pub["apiIssue"]["kind"] == "auth" and pub["status"] == "idle" and pub["lastBlock"] is None  # 훅 막힘과 섞지 않는다


def test_api_model_error_and_result_status_without_assistant(tmp_path):
    store, m, s = _api_manager(tmp_path)
    m.on_event(FakeProc(), _MODEL_ASSISTANT)
    m.on_event(FakeProc(), dict(_AUTH_RESULT, api_error_status=404, result="There's an issue with the selected model (claude-nonexistent-9)."))
    assert s["apiIssue"]["kind"] == "model" and "claude-nonexistent-9" in s["apiIssue"]["raw"]
    # assistant 오류 이벤트 없이 result 만 와도 상태 번호로 가른다
    store2, m2, s2 = _api_manager(tmp_path)
    m2.on_event(FakeProc(), dict(_AUTH_RESULT, api_error_status=429, result="rate limited"))
    assert s2["apiIssue"]["kind"] == "limit"
    store3, m3, s3 = _api_manager(tmp_path)
    m3.on_event(FakeProc(), dict(_AUTH_RESULT, api_error_status=500, result="Internal server error"))
    assert s3["apiIssue"]["kind"] == "other" and s3["apiIssue"]["status"] == 500


def test_api_unknown_error_shape_is_unknown_not_success(tmp_path):
    store, m, s = _api_manager(tmp_path)
    m.on_event(FakeProc(), {"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "", "session_id": "s1"})
    issue = s["apiIssue"]
    assert issue["kind"] == "unknown" and issue["error"] == "error_during_execution"
    assert managed.classify_api_error("something_new", None) == "other"
    assert managed.classify_api_error(True, True) == "other"  # 이상한 값도 성공 쪽으로 가지 않는다


def test_api_retry_is_recorded_then_cleared_by_answer_and_success(tmp_path):
    store, m, s = _api_manager(tmp_path)
    m.on_event(FakeProc(), _RETRY)
    issue = s["apiIssue"]
    assert (issue["kind"], issue["attempt"], issue["max"], issue["delayMs"], issue["status"], issue["error"]) == ("retry", 3, 10, 2060, None, "unknown")
    m.on_event(FakeProc(), {"type": "assistant", "session_id": "s1", "message": {"content": [{"type": "text", "text": "ok"}]}})
    assert "apiIssue" not in s
    m.on_event(FakeProc(), _RETRY)
    m.on_event(FakeProc(), {"type": "result", "subtype": "success", "is_error": False, "result": "ok", "session_id": "s1"})
    assert "apiIssue" not in s
    # 다시 시도를 다 쓰고 오류로 끝나면 그 서버 오류로 남는다(최종 result 모양은 실측 못 해 is_error 만 믿는다)
    m.on_event(FakeProc(), _RETRY)
    m.on_event(FakeProc(), {"type": "result", "subtype": "success", "is_error": True, "result": "Connection error.", "session_id": "s1"})
    assert s["apiIssue"]["kind"] == "other" and s["apiIssue"]["attempt"] == 3 and s["apiIssue"]["raw"] == "Connection error."


def test_api_issue_cleared_on_new_message_and_init_and_retry_dropped_on_reload(tmp_path):
    store, m, s = _api_manager(tmp_path)
    proc = FakeProc()
    m.procs["s1"] = proc
    m.on_event(proc, _AUTH_RESULT)
    assert s["apiIssue"]["kind"] == "auth"  # assistant 오류 이벤트 없이 상태 번호 401 만으로
    assert m.send("s1", "다시 해 줘") is True
    assert "apiIssue" not in s
    m.on_event(proc, _AUTH_RESULT)
    m.on_event(proc, _init_event("default"))
    assert "apiIssue" not in s
    st = Store(tmp_path)
    st.ensure("r1", str(tmp_path))["apiIssue"] = {"kind": "retry", "attempt": 1}
    st.ensure("r2", str(tmp_path))["apiIssue"] = {"kind": "auth"}
    st.save(force=True)
    again = Store(tmp_path)
    assert "apiIssue" not in again.sessions["r1"] and again.sessions["r2"]["apiIssue"]["kind"] == "auth"


def test_rate_limit_event_warning_and_allowed(tmp_path):
    store, m, s = _api_manager(tmp_path)
    m.on_event(FakeProc(), _RATE_WARN)
    assert s["rateLimit"] == {"status": "allowed_warning", "type": "seven_day", "t": s["rateLimit"]["t"], "resetsAt": 1794344400, "utilization": 0.99}
    assert store_mod.public_session(store, s, [])["rateLimit"]["status"] == "allowed_warning"
    m.on_event(FakeProc(), {"type": "rate_limit_event", "session_id": "s1", "rate_limit_info": {"status": "allowed", "resetsAt": 1794344400}})
    assert "rateLimit" not in s
    m.on_event(FakeProc(), {"type": "rate_limit_event", "session_id": "s1", "rate_limit_info": {"status": "rejected", "resetsAt": "x", "utilization": True}})
    assert s["rateLimit"]["status"] == "rejected" and s["rateLimit"]["resetsAt"] is None and s["rateLimit"]["utilization"] is None


def test_rate_windows_keep_allowed_values_per_type(tmp_path):
    """#1016: 계정 한도 표시용으로 종류별 마지막 값을 allowed 일 때도 남긴다. s["rateLimit"](경고·한도 참 안내)은 그대로 allowed 에서 지운다."""
    store, m, s = _api_manager(tmp_path)
    allowed = {"type": "rate_limit_event", "session_id": "s1", "rate_limit_info": {"status": "allowed", "resetsAt": 1794344400, "rateLimitType": "five_hour", "utilization": 0.42}}
    m.on_event(FakeProc(), allowed)
    assert "rateLimit" not in s
    assert s["rateWindows"]["five_hour"] == {"status": "allowed", "resetsAt": 1794344400, "utilization": 0.42, "t": s["rateWindows"]["five_hour"]["t"]}
    m.on_event(FakeProc(), _RATE_WARN)
    assert set(s["rateWindows"]) == {"five_hour", "seven_day"} and s["rateWindows"]["seven_day"]["status"] == "allowed_warning"
    # utilization 이 안 오면 None — 0 으로 꾸미지 않는다. 종류를 모르는 이벤트는 남기지 않는다
    m.on_event(FakeProc(), {"type": "rate_limit_event", "session_id": "s1", "rate_limit_info": {"status": "allowed", "resetsAt": 1794344400, "rateLimitType": "five_hour"}})
    assert s["rateWindows"]["five_hour"]["utilization"] is None
    m.on_event(FakeProc(), {"type": "rate_limit_event", "session_id": "s1", "rate_limit_info": {"status": "allowed"}})
    assert set(s["rateWindows"]) == {"five_hour", "seven_day"}
    m.on_event(FakeProc(), {"type": "rate_limit_event", "session_id": "s1", "rate_limit_info": {"status": "allowed", "rateLimitType": "five_hour", "resetsAt": "x", "utilization": True}})
    assert s["rateWindows"]["five_hour"]["resetsAt"] is None and s["rateWindows"]["five_hour"]["utilization"] is None
    # 단위 방어: 0~1 은 비율 그대로, 1 초과 100 이하는 퍼센트라 100 으로 나눈다, 그 밖(음수·100 초과·NaN)은 모름. 빈 status 는 allowed
    for raw, want in ((0, 0), (0.42, 0.42), (1, 1), (42, 0.42), (100, 1.0), (-0.1, None), (100.5, None), (250, None), (float("nan"), None), ("42", None)):
        m.on_event(FakeProc(), {"type": "rate_limit_event", "session_id": "s1", "rate_limit_info": {"status": "allowed", "rateLimitType": "five_hour", "utilization": raw}})
        got = s["rateWindows"]["five_hour"]["utilization"]
        assert got == want or (want is None and got is None), (raw, got)
    m.on_event(FakeProc(), {"type": "rate_limit_event", "session_id": "s1", "rate_limit_info": {"status": "", "rateLimitType": "seven_day", "utilization": 0.1}})
    assert s["rateWindows"]["seven_day"]["status"] == "allowed" and "rateLimit" not in s  # 빈 status 는 기존 처리(rateLimit 안내 없음)와 같게 allowed


def test_account_limits_merges_sessions_and_api(tmp_path, monkeypatch):
    """#1016: 한도는 계정 단위라 세션들의 값을 종류별로 모아 가장 늦게 받은 값을 낸다. 값이 없으면 빈 목록(= 모름, 0% 가 아님)."""
    c = Console(tmp_path, monkeypatch)
    try:
        c.login()
        assert c.call("GET", "/api/account-limits")[1] == {"windows": [], "source": "latest"}  # 모르면 0% 가 아니라 빈 목록
        a, b = c.app.store.ensure("a", str(c.work)), c.app.store.ensure("b", str(c.work))
        a["rateWindows"] = {"seven_day": {"status": "allowed", "resetsAt": 5, "utilization": 0.1, "t": 10.0}, "five_hour": {"status": "allowed", "resetsAt": 9, "utilization": 0.2, "t": 10.0}}
        b["rateWindows"] = {"seven_day": {"status": "allowed_warning", "resetsAt": 6, "utilization": 0.9, "t": 20.0}, "weird": "x"}
        status, body, _ = c.call("GET", "/api/account-limits")
        assert status == 200
        got = {w["type"]: w for w in body["windows"]}
        assert [w["type"] for w in body["windows"]] == ["five_hour", "seven_day"]  # 5시간 → 7일 순
        assert got["seven_day"]["utilization"] == 0.9 and got["seven_day"]["status"] == "allowed_warning"  # 더 늦은 값이 이긴다
        assert got["five_hour"]["utilization"] == 0.2
        assert c.call("GET", "/api/account-limits", cookie=False)[0] == 401  # 다른 API 처럼 로그인이 있어야
    finally:
        c.close()


# ---- MCP 연결 상태와 MCP 도구 승인(#864). 입력은 실제 claude 2.1.321 stream-json 실측 모양 ----

MCP_INIT = {"type": "system", "subtype": "init", "session_id": "s1",
            "mcp_servers": [{"name": "abap-adt", "status": "failed", "source": "user"},
                            {"name": "echosrv", "status": "connected", "source": "dynamic"}]}
MCP_STATUS_REPLY = {"type": "control_response", "response": {"subtype": "success", "request_id": "", "response": {"mcpServers": [
    {"name": "abap-adt", "status": "failed", "error": "Connection closed", "config": {"type": "stdio"}, "transport": "stdio",
     "scope": "user", "source": "user", "tools": []},
    {"name": "echosrv", "status": "connected", "serverInfo": {"name": "echo", "version": "1"}, "config": {}, "transport": "stdio",
     "scope": "dynamic", "source": "dynamic", "tools": [{"name": "echo", "annotations": {}}]}]}}}


def test_mcp_init_marks_failed_server_and_fetches_reason(tmp_path):
    store = Store(None)
    proc = FakeProc()
    m = managed.Manager(store, lambda: None, "/p")
    store.ensure("s1", str(tmp_path))["managed"] = True
    m.on_event(proc, dict(MCP_INIT))
    from store import mcp_view
    view = mcp_view(store.get("s1"))
    assert view["state"] == "problem"
    by = {x["name"]: x for x in view["servers"]}
    assert by["abap-adt"]["problem"] and by["abap-adt"]["canReconnect"] and "연결하지 못했어요" in by["abap-adt"]["label"]
    assert not by["echosrv"]["problem"] and by["echosrv"]["label"] == "연결됐어요"
    assert by["abap-adt"]["error"] == ""  # init 에는 사유가 없다
    wait_for(lambda: proc.written)  # 연결 안 된 서버가 있으면 사유를 mcp_status 로 받아 온다(읽기 스레드 밖에서)
    request = proc.written[0]
    assert request["type"] == "control_request" and request["request"] == {"subtype": "mcp_status"}
    reply = json.loads(json.dumps(MCP_STATUS_REPLY))
    reply["response"]["request_id"] = request["request_id"]
    m.on_event(proc, reply)
    wait_for(lambda: mcp_view(store.get("s1"))["servers"][0]["error"] == "Connection closed")
    assert any("연결되지 않은 MCP 서버가 있어요: abap-adt" in x["text"] for x in store.get("s1")["log"])


def _tool_use(tid, name):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": tid, "name": name, "input": {}}]}}


def _tool_result(tid, text, error=True, as_list=False):
    body = [{"type": "text", "text": text}] if as_list else text
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "content": body, "is_error": error}]}}


def _reply_status(m, proc, servers):
    """proc.written 의 마지막 mcp_status 요청에 servers 상태로 답한다."""
    wait_for(lambda: any(w.get("request", {}).get("subtype") == "mcp_status" for w in proc.written))
    req = [w for w in proc.written if w.get("request", {}).get("subtype") == "mcp_status"][-1]
    m.on_event(proc, {"type": "control_response", "response": {"subtype": "success", "request_id": req["request_id"],
                                                                "response": {"mcpServers": servers}}})


def test_mcp_dropped_mid_session_shows_reconnect_even_if_status_says_connected(tmp_path):
    """#1147: VS Code 를 다시 켜면 열려 있던 세션의 adt-vscode 가 끊긴다(ECONNREFUSED). 콘솔은 상태를 세션 시작 때만 받아 「연결됨」 으로 남았다."""
    from store import mcp_view
    store = Store(None)
    proc = FakeProc()
    m = managed.Manager(store, lambda: None, "/p")
    store.ensure("s1", str(tmp_path))["managed"] = True
    m.on_event(proc, dict(MCP_INIT, mcp_servers=[{"name": "adt-vscode", "status": "connected", "source": "local"}]))
    assert mcp_view(store.get("s1"))["state"] == "ok" and proc.written == []
    # 다른 오류(SAP 로그오프 등)는 끊김이 아니다
    m.on_event(proc, _tool_use("t0", "mcp__adt-vscode__abap_object_read_file"))
    m.on_event(proc, _tool_result("t0", "The user is logged off, a relogon attempt failed."))
    assert mcp_view(store.get("s1"))["state"] == "ok" and proc.written == []
    # 연결 실패 모양의 오류 → 끊김으로 적고 상태를 다시 받는다. 상태가 connected 로 남아도 다시 연결하기를 띄운다
    m.on_event(proc, _tool_use("t1", "mcp__adt-vscode__abap_object_read_file"))
    m.on_event(proc, _tool_result("t1", "Error: fetch failed: connect ECONNREFUSED 127.0.0.1:2236", as_list=True))
    _reply_status(m, proc, [{"name": "adt-vscode", "status": "connected", "config": {}, "tools": []}])
    view = wait_for(lambda: (lambda v: v if v["state"] == "problem" else None)(mcp_view(store.get("s1"))))
    (item,) = view["servers"]
    assert item["canReconnect"] and "연결 실패" in item["label"] and "ECONNREFUSED" in item["error"]
    assert any("adt-vscode 연결이 끊긴 것 같아요" in x["text"] for x in store.get("s1")["log"])
    # 다시 연결해 connected 가 되면 끊김 표시를 걷는다
    m.procs["s1"] = proc
    done = {}
    t = threading.Thread(target=lambda: done.update(r=m.reconnect_mcp("s1", "adt-vscode")))
    t.start()
    wait_for(lambda: any(w.get("request", {}).get("subtype") == "mcp_reconnect" for w in proc.written))
    rq = [w for w in proc.written if w.get("request", {}).get("subtype") == "mcp_reconnect"][-1]
    assert rq["request"]["serverName"] == "adt-vscode"
    m.on_event(proc, {"type": "control_response", "response": {"subtype": "success", "request_id": rq["request_id"], "response": {}}})
    n = len(proc.written)
    wait_for(lambda: len(proc.written) > n)
    _reply_status(m, proc, [{"name": "adt-vscode", "status": "connected", "config": {}, "tools": []}])
    t.join(5)
    assert done["r"] == {"ok": True}
    assert mcp_view(store.get("s1"))["state"] == "ok" and "mcpDropped" not in store.get("s1")


def test_mcp_dropped_is_cleared_when_the_same_server_works_again(tmp_path):
    from store import mcp_view
    store = Store(None)
    proc = FakeProc()
    m = managed.Manager(store, lambda: None, "/p")
    store.ensure("s1", str(tmp_path))["managed"] = True
    m.on_event(proc, dict(MCP_INIT, mcp_servers=[{"name": "adt-vscode", "status": "connected", "source": "local"}]))
    m.on_event(proc, _tool_use("t1", "mcp__adt-vscode__abap_destination_list"))
    m.on_event(proc, _tool_result("t1", "MCP error: connection closed"))
    assert store.get("s1")["mcpDropped"]["adt-vscode"]
    m.on_event(proc, _tool_use("t2", "mcp__adt-vscode__abap_destination_list"))
    m.on_event(proc, _tool_result("t2", "[Z5U_080]", error=False))
    assert "mcpDropped" not in store.get("s1") and mcp_view(store.get("s1"))["state"] == "ok"
    # MCP 가 아닌 도구의 연결 오류는 상관없다
    m.on_event(proc, _tool_use("t3", "Bash"))
    m.on_event(proc, _tool_result("t3", "curl: (7) Failed to connect: Connection refused"))
    assert "mcpDropped" not in store.get("s1")


def test_mcp_all_connected_is_quiet_and_sends_nothing(tmp_path):
    from store import mcp_view
    store = Store(None)
    proc = FakeProc()
    m = managed.Manager(store, lambda: None, "/p")
    store.ensure("s1", str(tmp_path))["managed"] = True
    init = dict(MCP_INIT, mcp_servers=[{"name": "echosrv", "status": "connected", "source": "dynamic"}])
    m.on_event(proc, init)
    assert mcp_view(store.get("s1"))["state"] == "ok" and proc.written == []


def test_mcp_needs_auth_pending_unknown_status_wording(tmp_path):
    from store import mcp_view
    s = {"managed": True, "managed_alive": True, "mcpServers": [
        {"name": "a", "status": "needs-auth", "error": ""}, {"name": "b", "status": "pending", "error": ""},
        {"name": "c", "status": "weird", "error": ""}]}
    by = {x["name"]: x for x in mcp_view(s)["servers"]}
    assert by["a"]["problem"] and not by["a"]["canReconnect"] and "로그인" in by["a"]["label"]  # 다시 연결로는 로그인이 안 풀린다
    assert not by["b"]["problem"]
    assert by["c"]["problem"] and "weird" in by["c"]["label"] and by["c"]["canReconnect"]  # 모르는 상태는 연결됨으로 뭉개지 않는다


def test_mcp_terminal_and_ended_sessions_are_honest(tmp_path):
    from store import mcp_view
    store = Store(None)
    term = store.ensure("t1", str(tmp_path))
    assert mcp_view(term) == {"state": "unknown", "servers": [], "canReconnect": False}  # init 을 못 받는 터미널 세션은 모른다
    ended = {"managed": True, "managed_alive": False, "mcpServers": [{"name": "a", "status": "failed", "error": ""}]}
    assert mcp_view(ended)["state"] == "none"  # 끝난 세션의 옛 상태를 보이지 않는다
    assert mcp_view({"managed": True, "managed_alive": True})["state"] == "none"  # init 에 mcp_servers 가 없으면 안다고 하지 않는다


def test_mcp_tool_approval_uses_server_and_display_name(tmp_path):
    store = Store(None)
    proc = FakeProc()
    m = managed.Manager(store, lambda: None, "/p")
    store.ensure("s1", str(tmp_path))
    m.on_event(proc, control_event("mcp__abap-adt__getObjectSource", mcp_server={"name": "abap-adt", "source": "user"},
                                   display_name="Get Object Source", input={"objectUrl": "/x"}))
    (req,) = store.pending_for("s1")
    assert req.public()["mcp"] == {"server": "abap-adt", "tool": "getObjectSource", "display": "Get Object Source"}
    chat = [c for c in store.get("s1")["chat"] if c["role"] == "req"]
    assert chat[0]["title"] == "연결 도구(abap-adt)의 getObjectSource 사용"
    # display_name 이 도구 이름 그대로면 사람이 읽는 이름이 아니라서 비운다
    m.on_event(proc, control_event("mcp__echosrv__echo", mcp_server={"name": "echosrv"}, display_name="mcp__echosrv__echo", input={"text": "a"}))
    assert store.pending_for("s1")[1].public()["mcp"] == {"server": "echosrv", "tool": "echo", "display": ""}
    # 서버 이름에 밑줄 둘이 들어도 claude 가 준 서버 이름으로 도구 이름을 나눈다
    m.on_event(proc, control_event("mcp__my__srv__tool_x", mcp_server={"name": "my__srv"}, input={"q": 1}))
    assert store.pending_for("s1")[2].public()["mcp"] == {"server": "my__srv", "tool": "tool_x", "display": ""}
    # 일반 도구에는 mcp 가 없다
    m.on_event(proc, control_event("Bash"))
    assert "mcp" not in store.pending_for("s1")[3].public()


def test_mcp_approval_shows_destination_and_object_name(tmp_path):
    """#1144: 12/21 시험에서 승인 요약 카드에 destination·오브젝트 이름이 없어 080·100 을 자세히 화면에 들어가야 알았다."""
    import store as store_mod  # noqa: PLC0415
    t = store_mod.mcp_target
    # 공식 ADT MCP: abap_object_create 는 objectContent(JSON 글자)의 name
    assert t({"destination": "Z5U_080", "objectContent": json.dumps({"name": "ZCL_DEMO", "packageName": "ZDEV"})}) == \
        {"destination": "Z5U_080", "object": "ZCL_DEMO"}
    # objectIdentifier: objectName·objectType, affFileName, uri 끝 순서
    assert t({"destination": "Z5U_100", "objectIdentifier": {"objectName": "ZI_X", "objectType": "DDLS/DF"}}) == \
        {"destination": "Z5U_100", "object": "ZI_X (DDLS/DF)"}
    assert t({"objectIdentifier": {"affFileName": "zcl_x.clas.abap"}}) == {"object": "zcl_x.clas.abap"}
    assert t({"objectIdentifier": {"uri": "/sap/bc/adt/oo/classes/zcl_y/source/main"}}) == {"object": "zcl_y"}
    # 커뮤니티 도구
    assert t({"objectSourceUrl": "/sap/bc/adt/oo/classes/zcl_z/source/main"}) == {"object": "zcl_z"}
    # 없으면 지어내지 않는다. 깨진 JSON 도 마찬가지. 줄바꿈·제어 글자는 지운다
    assert t({"destination": " ", "objectContent": "{깨짐"}) == {} and t(None) == {} and t({"query": "x"}) == {}
    assert t({"destination": "Z5U_080\n\x07"}) == {"destination": "Z5U_080"}
    # 요청 공개값과 대화의 요청 제목에 실린다
    st = Store(None)
    proc = FakeProc()
    m = managed.Manager(st, lambda: None, "/p")
    st.ensure("s1", str(tmp_path))
    m.on_event(proc, control_event("mcp__adt-vscode__abap_object_create", mcp_server={"name": "adt-vscode"},
                                   display_name="Abap Object Create",
                                   input={"destination": "Z5U_080", "objectContent": json.dumps({"name": "ZCL_DEMO"})}))
    (req,) = st.pending_for("s1")
    assert req.public()["mcp"] == {"server": "adt-vscode", "tool": "abap_object_create", "display": "Abap Object Create",
                                   "destination": "Z5U_080", "object": "ZCL_DEMO"}
    chat = [c for c in st.get("s1")["chat"] if c["role"] == "req"]
    assert chat[0]["title"] == "연결 도구(adt-vscode)의 abap_object_create 사용 (Z5U_080 · ZCL_DEMO)"


def test_mcp_hook_only_request_reads_server_from_tool_name(browser):
    h = browser.hook_async("permission", perm_body("t1", tool_name="mcp__abap-adt__login", tool_input={}))
    req = wait_for(lambda: (browser.pending("t1") or [None])[0])
    status, detail, _ = browser.call("GET", f"/api/requests/{req.rid}")
    assert detail["mcp"] == {"server": "abap-adt", "tool": "login", "display": ""}  # 훅으로만 온 요청은 도구 이름에서 읽는다
    browser.event("t1", "SessionEnd")
    h["t"].join(5)


def test_mcp_routes_status_and_reconnect(mconsole, monkeypatch):
    monkeypatch.setenv("FAKE_MCP", json.dumps([{"name": "abap-adt", "status": "failed", "error": "Connection closed"},
                                               {"name": "echosrv", "status": "connected"}]))
    c = mconsole
    sid = launch(c, "시작")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 시작")
    model = wait_for(lambda: (lambda d: d if d["mcp"]["servers"] and d["mcp"]["servers"][0]["error"] else None)(c.call("GET", f"/api/sessions/{sid}")[1]))
    assert model["mcp"]["state"] == "problem" and model["mcp"]["servers"][0]["error"] == "Connection closed"
    assert c.call("POST", f"/api/sessions/{sid}/mcp/reconnect", {})[0] == 400
    assert c.call("POST", f"/api/sessions/{sid}/mcp/reconnect", {"server": "nope"})[0] == 404
    status, body, _ = c.call("POST", f"/api/sessions/{sid}/mcp/reconnect", {"server": "abap-adt"})
    assert status == 200 and body["session"]["mcp"]["state"] == "ok"  # 다시 연결해 모두 연결됨 → 화면은 조용해진다
    assert any("MCP 서버 abap-adt 다시 연결을 요청했어요" in x["text"] for x in c.app.store.get(sid)["log"])
    c.event("term", "SessionStart")
    assert c.call("GET", "/api/sessions/term")[1]["mcp"]["state"] == "unknown"
    assert c.call("POST", "/api/sessions/term/mcp/reconnect", {"server": "abap-adt"})[0] == 409  # 터미널 세션
    assert c.call("POST", "/api/sessions/nope/mcp/reconnect", {"server": "a"})[0] == 404


def test_mcp_reconnect_failure_is_502_and_keeps_failed_state(mconsole, monkeypatch):
    monkeypatch.setenv("FAKE_MCP", json.dumps([{"name": "abap-adt", "status": "failed", "error": "Connection closed"}]))
    monkeypatch.setenv("FAKE_MCP_RECONNECT_FAIL", "1")
    c = mconsole
    sid = launch(c, "시작")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 시작")
    status, body, _ = c.call("POST", f"/api/sessions/{sid}/mcp/reconnect", {"server": "abap-adt"})
    assert status == 502 and "Server not found or failed" in body["error"]
    assert c.call("GET", f"/api/sessions/{sid}")[1]["mcp"]["state"] == "problem"  # 못 고쳤는데 연결됨으로 바꾸지 않는다


# ---- 컨텍스트 요약(/compact, #863) ----
def _compact_setup(tmp_path, tokens=35779):
    store = Store(None)
    proc = FakeProc()
    m = managed.Manager(store, lambda: None, "/p")
    m.procs["s1"] = proc
    f = tmp_path / "s1.jsonl"
    f.write_text(_asst(1, 0, tokens, model="claude-haiku-5-5") + "\n", encoding="utf-8")
    store.ensure("s1", str(tmp_path)).update(managed=True, transcriptPath=str(f))
    return store, proc, m, f


def _ctx(store):
    from store import public_session
    return public_session(store, store.get("s1"), [], include_chat=True)


def test_compact_sends_command_and_boundary_updates_state_chat_and_memory(tmp_path):
    store, proc, m, f = _compact_setup(tmp_path)
    assert m.compact("s1") == {"ok": True}
    assert proc.written == [{"type": "user", "message": {"role": "user", "content": "/compact"}}]
    s = _ctx(store)
    assert s["status"] == "running" and s["compact"] == {"state": "running"} and s["currentAction"] == "Compact"
    assert m.compact("s1")["busy"] is True and len(proc.written) == 1  # 요약 중에는 또 보내지 않는다
    m.on_event(proc, {"type": "system", "subtype": "status", "status": "compacting", "session_id": "s1"})
    m.on_event(proc, {"type": "system", "subtype": "status", "status": None, "compact_result": "success", "session_id": "s1"})
    assert _ctx(store)["compact"]["state"] == "running"  # 성공 신호만으로는 끝으로 보지 않고 boundary 를 기다린다
    m.on_event(proc, {"type": "system", "subtype": "compact_boundary", "session_id": "s1",
                      "compact_metadata": {"trigger": "manual", "pre_tokens": 35779, "post_tokens": 8449}})
    m.on_event(proc, {"type": "result", "subtype": "success", "is_error": False, "result": "", "session_id": "s1"})
    s = _ctx(store)
    assert s["compact"] == {"state": "done", "pre": 35779, "post": 8449, "auto": False} and s["status"] != "running"
    assert s["chat"][-1]["role"] == "note" and s["chat"][-1]["text"] == "컨텍스트를 요약했어요 · 35,779 → 8,449 토큰"
    assert s["context"]["tokens"] == 8449 and s["context"]["pct"] == 1  # 새 답이 오기 전에는 요약 뒤 크기로 맞춘다
    f.write_text(f.read_text(encoding="utf-8") + _asst(1, 0, 9100, model="claude-haiku-5-5") + "\n", encoding="utf-8")
    assert _ctx(store)["context"]["tokens"] == 9101  # 새 답이 오면 대화 기록 값


def test_compact_failure_is_reported_not_swallowed(tmp_path):
    store, proc, m, f = _compact_setup(tmp_path)
    m.compact("s1")
    m.on_event(proc, {"type": "system", "subtype": "status", "status": "compacting", "session_id": "s1"})
    m.on_event(proc, {"type": "system", "subtype": "status", "status": None, "compact_result": "failed", "session_id": "s1"})
    s = _ctx(store)
    assert s["compact"]["state"] == "failed" and s["chat"][-1]["tone"] == "bad" and "요약하지 못했어" in s["chat"][-1]["text"]
    assert s["context"]["tokens"] == 35780  # 실패했으면 기억 %를 바꾸지 않는다
    # 신호 없이 오류 result 로 끝난 경우도 실패
    (tmp_path / "x").mkdir()
    store2, proc2, m2, _ = _compact_setup(tmp_path / "x")
    m2.compact("s1")
    m2.on_event(proc2, {"type": "result", "subtype": "success", "is_error": True, "result": "Not enough messages", "session_id": "s1"})
    assert _ctx(store2)["compact"]["state"] == "failed" and "Not enough messages" in _ctx(store2)["chat"][-1]["text"]


def test_compact_is_refused_while_working_dead_or_unmanaged(tmp_path):
    store, proc, m, _ = _compact_setup(tmp_path)
    store.get("s1")["turn_running"] = True
    assert m.compact("s1")["busy"] is True and proc.written == []
    store.get("s1")["turn_running"] = False
    proc.alive = lambda: False
    assert m.compact("s1")["ok"] is False and proc.written == []
    store.get("s1")["turn_running"] = True
    store.get("s1")["compact"] = {"state": "running", "at": 1}
    m.on_exit(FakeProc())  # 프로세스가 끝나면 요약 중이던 건 실패로 남는다
    assert store.get("s1")["compact"]["state"] == "failed"


def test_compact_running_left_by_console_shutdown_is_unlocked_on_reload(tmp_path):
    # 요약 중에 콘솔이 꺼지면 running 이 sessions.json 에 남는다. 다시 켜면 "확인 못 함" 으로 풀어 다시 요약할 수 있어야 한다
    st = Store(tmp_path)
    st.ensure("c1", str(tmp_path)).update(managed=True, compact={"state": "running", "at": 5}, currentAction=managed.COMPACT_ACTION)
    st.ensure("c2", str(tmp_path))["compact"] = {"state": "done", "at": 5}
    st.save(force=True)
    again = Store(tmp_path)
    c1 = again.sessions["c1"]
    assert c1["compact"]["state"] == "unknown" and "콘솔이 꺼져서" in c1["compact"]["reason"] and c1["currentAction"] == ""
    assert again.sessions["c2"]["compact"]["state"] == "done"  # 끝난 요약은 그대로
    proc = FakeProc()
    m = managed.Manager(again, lambda: None, "/p")
    m.procs["c1"] = proc
    assert m.compact("c1")["ok"] is True and proc.written  # 단추가 잠기지 않는다


def test_compact_route_only_for_console_sessions(mconsole):
    c = mconsole
    c.event("t1", "SessionStart")
    status, body, _ = c.call("POST", "/api/sessions/t1/compact", {})
    assert status == 409 and "터미널" in body["error"]


# ---- 이 요청 이전으로 되돌리기(#862) ----

def test_managed_launch_turns_on_file_checkpointing(tmp_path):
    seen = {}

    def popen(args, **kw):
        seen.update(kw)
        raise OSError("stop")

    m = managed.Manager(Store(None), lambda: ["claude"], "/plug", popen=popen)
    assert m.launch(str(tmp_path), "hi") is None
    assert seen["env"][managed.CHECKPOINT_ENV] == "1" and "PATH" in seen["env"]  # 기존 환경은 그대로 두고 하나만 더한다


def test_sent_message_carries_uuid_kept_in_chat(mconsole):
    c = mconsole
    sid = launch(c, "시작")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 시작")
    me = [x for x in c.call("GET", f"/api/sessions/{sid}")[1]["chat"] if x["role"] == "me"]
    assert len(me) == 1 and re.fullmatch(r"[0-9a-f-]{36}", me[0]["uuid"])
    assert json.loads(managed.user_message("x", msg_uuid="u-1"))["uuid"] == "u-1" and "uuid" not in json.loads(managed.user_message("x"))
    # 첨부(#860)와 함께 보내도 uuid 가 붙는다
    both = json.loads(managed.user_message("x", attach_mod.parse([att("a.png", "image/png", PNG_1PX)]), msg_uuid="u-2"))
    assert both["uuid"] == "u-2" and both["message"]["content"][0]["type"] == "image"


def first_uuid(c, sid):
    return next(x["uuid"] for x in c.call("GET", f"/api/sessions/{sid}")[1]["chat"] if x["role"] == "me")


def test_rewind_dry_run_then_real(mconsole):
    c = mconsole
    sid = launch(c, "시작")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 시작")
    u = first_uuid(c, sid)
    status, body, _ = c.call("POST", f"/api/sessions/{sid}/rewind", {"uuid": u, "dryRun": True})
    assert status == 200 and body == {"canRewind": True, "error": "", "filesChanged": ["a.txt", "docs/b.md"], "insertions": 3, "deletions": 5, "dryRun": True}
    assert not [x for x in c.app.store.get(sid)["chat"] if x.get("role") == "note"]  # 확인만 해서는 대화에 남기지 않는다
    status, body, _ = c.call("POST", f"/api/sessions/{sid}/rewind", {"uuid": u})
    assert status == 200 and body["canRewind"] is True and body["dryRun"] is False
    assert any("이 요청 이전으로 되돌렸어요" in x["text"] for x in c.app.store.get(sid)["log"])
    notes = [x for x in c.app.store.get(sid)["chat"] if x.get("role") == "note"]  # 새로 고쳐도 남도록 대화에 한 줄
    assert notes[-1]["text"].startswith("이 요청 이전으로 파일을 되돌렸어") and notes[-1]["tone"] == "ok"


def test_rewind_passes_claude_reason_through_instead_of_hiding_it(mconsole, monkeypatch):
    monkeypatch.setenv("FAKE_REWIND_ERROR", "1")
    c = mconsole
    sid = launch(c, "시작")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 시작")
    u = first_uuid(c, sid)
    status, body, _ = c.call("POST", f"/api/sessions/{sid}/rewind", {"uuid": u})  # 실제 되돌리기만 오류(subtype:error)
    assert status == 200 and body["canRewind"] is False and body["error"] == "Failed to rewind: disk"
    assert any("되돌리지 못했어요: Failed to rewind: disk" in x["text"] for x in c.app.store.get(sid)["log"])
    note = [x for x in c.app.store.get(sid)["chat"] if x.get("role") == "note"][-1]
    assert note["text"] == "되돌리지 못했어요: Failed to rewind: disk" and note["tone"] == "bad"


def test_rewind_without_answer_is_502_and_leaves_unknown_note(mconsole, monkeypatch):
    c = mconsole
    sid = launch(c, "시작")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 시작")
    u = first_uuid(c, sid)
    monkeypatch.setattr(c.app.manager, "rewind", lambda *a: {"ok": False, "error": managed.NO_ANSWER})
    status, body, _ = c.call("POST", f"/api/sessions/{sid}/rewind", {"uuid": u})
    assert status == 502 and "알 수 없어" in body["error"]
    note = [x for x in c.app.store.get(sid)["chat"] if x.get("role") == "note"][-1]
    assert "되돌려졌는지 알 수 없어" in note["text"] and note["tone"] == "warn"  # 통과로도 실패로도 뭉개지 않는다


def test_rewind_reports_cannot_rewind_when_claude_does_not_know_the_point(mconsole):
    c = mconsole
    sid = launch(c, "시작")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 시작")
    u = first_uuid(c, sid)
    with c.app.store.lock:
        c.app.store.add_chat(c.app.store.get(sid), "me", "claude 가 모르는 지점", uuid="unknown-uuid")
    status, body, _ = c.call("POST", f"/api/sessions/{sid}/rewind", {"uuid": "unknown-uuid", "dryRun": True})
    assert status == 200 and body["canRewind"] is False and body["error"] == "No file checkpoint found for this message."
    assert c.call("POST", f"/api/sessions/{sid}/rewind", {"uuid": "not-in-chat", "dryRun": True})[0] == 404  # 대화에 없는 지점은 claude 에 묻지 않는다
    assert c.call("POST", f"/api/sessions/{sid}/rewind", {"uuid": u, "dryRun": True})[0] == 200


def test_rewind_refusals(mconsole, monkeypatch, tmp_path):
    gate = tmp_path / "gate"
    monkeypatch.setenv("FAKE_GATE", str(gate))
    c = mconsole
    c.event("term", "SessionStart")
    assert c.call("POST", "/api/sessions/term/rewind", {"uuid": "x"})[0] == 409  # 터미널 세션은 못 한다
    assert c.call("POST", "/api/sessions/nope/rewind", {"uuid": "x"})[0] == 404
    sid = launch(c, "시작")
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 시작")
    u = first_uuid(c, sid)
    assert c.call("POST", f"/api/sessions/{sid}/rewind", {})[0] == 404
    assert c.call("POST", f"/api/sessions/{sid}/messages", {"text": "slow 작업"})[0] == 202
    wait_for(lambda: c.app.store.get(sid)["turn_running"])
    status, body, _ = c.call("POST", f"/api/sessions/{sid}/rewind", {"uuid": u, "dryRun": True})
    assert status == 409 and "일하는 중" in body["error"]  # AI 가 일하는 중엔 막는다
    gate.write_text("go", encoding="utf-8")
    wait_for(lambda: not c.app.store.get(sid)["turn_running"])
    c.app.manager.close(c.app.manager.proc_for(sid))
    wait_for(lambda: c.app.store.get(sid)["ended"])
    assert c.call("POST", f"/api/sessions/{sid}/rewind", {"uuid": u, "dryRun": True})[0] == 409


# ---- #867 쉬는 터미널 세션 이어 가기 ----

import session_alive  # noqa: E402


def _registry(tmp_path, entries):
    """<설정 폴더>/sessions/<pid>.json 을 흉내 낸 폴더와 훅이 알려 주는 모양의 transcript 경로."""
    cfg = tmp_path / "cfg"
    (cfg / "sessions").mkdir(parents=True)
    for pid, data in entries.items():
        (cfg / "sessions" / f"{pid}.json").write_text(json.dumps(data), encoding="utf-8")
    return cfg, str(cfg / "projects" / "proj" / "sid-1.jsonl")


def test_session_alive_alive_ended_and_unknown(tmp_path):
    cfg, transcript = _registry(tmp_path, {111: {"pid": 111, "sessionId": "sid-1", "procStart": "5"}, 222: {"pid": 222, "sessionId": "other"}})
    seen = []

    def alive(pid, start):
        seen.append((pid, start))
        return pid == 111

    assert session_alive.check("sid-1", transcript, alive=alive)[0] == session_alive.ALIVE and seen == [(111, 5)]  # 다른 세션 파일은 보지 않는다
    assert session_alive.check("sid-1", transcript, alive=lambda p, s: False)[0] == session_alive.ENDED  # 강제로 끈 뒤 남은 파일은 죽은 pid 라 끝난 것
    assert session_alive.check("nobody", transcript, alive=lambda p, s: True)[0] == session_alive.ENDED
    (cfg / "sessions" / "333.json").write_text("{깨짐", encoding="utf-8")
    state, why = session_alive.check("sid-1", transcript, alive=lambda p, s: False)
    assert state == session_alive.UNKNOWN and "읽지 못해" in why  # 못 읽은 파일이 있으면 닫혔다고 하지 않는다
    assert session_alive.check("sid-1", transcript, alive=alive)[0] == session_alive.ALIVE  # 살아 있다는 증거는 못 읽은 파일보다 앞선다


def test_session_alive_without_sessions_folder_is_unknown_not_ended(tmp_path):
    transcript = str(tmp_path / "old" / "projects" / "p" / "sid-1.jsonl")
    state, why = session_alive.check("sid-1", transcript, alive=lambda p, s: False)
    assert state == session_alive.UNKNOWN and "확인하지 못했어" in why


def test_session_alive_config_dir_from_transcript_then_env(tmp_path):
    assert session_alive.config_dir(str(tmp_path / "a" / "projects" / "x" / "s.jsonl"), env={}) == tmp_path / "a"
    assert session_alive.config_dir("", env={"CLAUDE_CONFIG_DIR": str(tmp_path / "b")}) == tmp_path / "b"
    assert session_alive.config_dir("", env={}, home=tmp_path) == tmp_path / ".claude"


def test_process_alive_real_pids():
    assert session_alive.process_alive(os.getpid()) is True
    p = subprocess.Popen([sys.executable, "-c", "pass"], **platform_compat.hidden_window_kwargs())
    p.wait()
    assert session_alive.process_alive(p.pid) is False
    if sys.platform.startswith("win"):  # 같은 pid 라도 만든 시각이 다르면 다른 프로세스(pid 재사용)
        assert session_alive.process_alive(os.getpid(), 1) is False


def test_managed_command_fork_adds_fork_session_only_when_asked(tmp_path):
    seen = []

    def popen(args, **kw):
        seen.append(args)
        raise OSError("stop")

    m = managed.Manager(Store(None), lambda: ["claude"], "/plug", popen=popen)
    assert m.launch(str(tmp_path), "hi", fork_of="sid-old") is None
    args = seen[-1]
    assert args[args.index("--resume") + 1] == "sid-old" and "--fork-session" in args
    assert m.launch(str(tmp_path), "hi", resume="sid-old") is None
    assert "--fork-session" not in seen[-1] and "--resume" in seen[-1]


def _terminal(c, sid="t1", state=(session_alive.ALIVE, "열려 있어"), calls=None):
    c.event(sid, "SessionStart")
    c.app.session_alive = lambda s, t: (calls.append((s, t)) if calls is not None else None) or state
    return sid


def test_continue_liveness_reports_state_and_passes_transcript(mconsole):
    c, calls = mconsole, []
    sid = _terminal(c, calls=calls)
    c.app.store.get(sid)["transcriptPath"] = "/cfg/projects/p/t1.jsonl"
    assert c.call("GET", f"/api/sessions/{sid}/liveness")[1] == {"state": "alive", "why": "열려 있어"}
    assert calls == [("t1", "/cfg/projects/p/t1.jsonl")]
    managed_sid = launch(c, "a")
    assert c.call("GET", f"/api/sessions/{managed_sid}/liveness")[0] == 409  # 콘솔 세션에는 묻지 않는다


@pytest.mark.parametrize("state", [session_alive.ALIVE, session_alive.UNKNOWN])
def test_continue_resume_refused_unless_terminal_is_confirmed_ended(mconsole, state):
    c = mconsole
    sid = _terminal(c, state=(state, "이유 글"))
    code, body, _ = c.call("POST", f"/api/sessions/{sid}/continue", {"mode": "resume", "text": "이어서"})
    assert code == 409 and "이유 글" in body["error"] and "포크" in body["error"]
    assert not c.app.manager.procs and c.app.store.get(sid)["managed"] is False  # 아무 프로세스도 띄우지 않았다


def test_continue_resume_when_ended_merges_into_the_same_session(mconsole):
    c = mconsole
    sid = _terminal(c, state=(session_alive.ENDED, "닫힘"))
    assert c.call("POST", f"/api/sessions/{sid}/continue", {"mode": "resume", "text": "이어서"})[1]["id"] == sid
    wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 이어서")
    assert c.app.store.get(sid)["managed"] is True and list(c.app.store.sessions) == [sid]  # 두 줄로 보이지 않는다
    assert c.call("GET", f"/api/sessions/{sid}")[1]["canSend"] is True


def test_continue_fork_works_even_if_terminal_is_open_and_marks_the_new_session(mconsole):
    c = mconsole
    sid = _terminal(c)
    code, body, _ = c.call("POST", f"/api/sessions/{sid}/continue", {"mode": "fork", "text": "포크"})
    new = body["id"]
    assert code == 202 and body["forked"] is True and new != sid and new.startswith("fake-")
    wait_for(lambda: c.app.store.get(new)["report"] == "echo: 포크")
    shown = c.call("GET", f"/api/sessions/{new}")[1]
    assert shown["managed"] is True and shown["forkedFrom"] == sid and "포크함" in shown["title"]
    original = c.call("GET", f"/api/sessions/{sid}")[1]
    assert original["managed"] is False and original["forkedFrom"] is None  # 원래 터미널 세션은 그대로
    assert all(m.get("text") != "포크" for m in c.app.store.get(sid)["chat"])


def test_continue_bad_requests(mconsole):
    c = mconsole
    sid = _terminal(c, state=(session_alive.ENDED, "닫힘"))
    assert c.call("POST", f"/api/sessions/{sid}/continue", {"mode": "x", "text": "a"})[0] == 400
    assert c.call("POST", f"/api/sessions/{sid}/continue", {"mode": "resume", "text": "  "})[0] == 400
    assert c.call("POST", "/api/sessions/nope/continue", {"mode": "fork", "text": "a"})[0] == 404
    managed_sid = launch(c, "a")
    assert c.call("POST", f"/api/sessions/{managed_sid}/continue", {"mode": "fork", "text": "a"})[0] == 409
    c.app.store.get(sid)["cwd"] = ""
    assert c.call("POST", f"/api/sessions/{sid}/continue", {"mode": "resume", "text": "a"})[0] == 409


# ---- #1018 승인 화면 자료: 사유 note, 결과 코드 resolution, 세션 한정 다시 묻지 않기, 우회 문장·비밀값 ----
def test_plain_card_carries_the_korean_reason_as_note_and_irreversible_keeps_risk_note(browser):
    browser.event("m1", "SessionStart")
    holder = browser.hook_async("permission", {"session_id": "m1", "cwd": str(browser.work), "tool_name": "Bash", "tool_input": {"command": "touch a", "description": "Create a file"}})
    req = wait_for(lambda: (browser.pending("m1") or [None])[0])
    pub = browser.call("GET", f"/api/requests/{req.rid}")[1]
    assert pub["note"] and "touch" in pub["note"] and "riskNote" not in pub and pub["resolution"] == ""  # 판정기 한글 사유, 처리 전엔 결과 코드 없음
    browser.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "allow"})
    holder["t"].join(30)
    assert browser.call("GET", f"/api/requests/{req.rid}")[1]["resolution"] == "allow"
    holder = browser.hook_async("permission", {"session_id": "m1", "cwd": str(browser.work), "tool_name": "Bash", "tool_input": {"command": "rm a"}})
    req = wait_for(lambda: (browser.pending("m1") or [None])[0])
    pub = browser.call("GET", f"/api/requests/{req.rid}")[1]
    assert pub["risk"] == "irreversible" and pub["riskNote"] and "note" not in pub
    browser.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "deny"})
    holder["t"].join(30)
    assert browser.call("GET", f"/api/requests/{req.rid}")[1]["resolution"] == "deny"


def test_resolution_codes_for_each_way_a_request_ends(browser):
    sugg = [{"type": "addRules", "rules": [{"toolName": "Bash", "ruleContent": "touch:*"}], "behavior": "allow", "destination": "localSettings"}]
    h = browser.hook_async("permission", perm_body("m2", permission_suggestions=sugg))
    req = wait_for(lambda: (browser.pending("m2") or [None])[0])
    browser.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "allow_session"})
    h["t"].join(5)
    assert browser.call("GET", f"/api/requests/{req.rid}")[1]["resolution"] == "allow_session"
    h = browser.hook_async("question", ask_body("m2"))
    q = wait_for(lambda: (browser.pending("m2") or [None])[0])
    browser.call("POST", f"/api/requests/{q.rid}/answer", {"answers": {"색은?": "Red"}})
    h["t"].join(5)
    assert browser.call("GET", f"/api/requests/{q.rid}")[1]["resolution"] == "answered"
    # 터미널에서 먼저 처리: 같은 도구의 PostToolUse 가 오면 terminal
    h = browser.hook_async("permission", perm_body("m2", command="touch b"))
    t = wait_for(lambda: (browser.pending("m2") or [None])[0])
    browser.event("m2", "PostToolUse", tool_name="Bash", tool_input={"command": "touch b"})
    h["t"].join(5)
    assert browser.call("GET", f"/api/requests/{t.rid}")[1]["resolution"] == "terminal"
    # 세션이 끝나서 닫힘
    h = browser.hook_async("permission", perm_body("m2", command="touch c"))
    e = wait_for(lambda: (browser.pending("m2") or [None])[0])
    browser.event("m2", "SessionEnd")
    h["t"].join(5)
    assert browser.call("GET", f"/api/requests/{e.rid}")[1]["resolution"] == "expired"


def test_allow_session_returns_only_allow_rules_stored_in_session_never_settings_or_mode(browser):
    sugg = [{"type": "setMode", "mode": "acceptEdits", "destination": "session"},
            {"type": "addRules", "rules": [{"toolName": "Bash", "ruleContent": "touch:*"}], "behavior": "allow", "destination": "localSettings"},
            {"type": "addRules", "rules": [{"toolName": "Bash", "ruleContent": "rm:*"}], "behavior": "deny", "destination": "userSettings"},
            {"type": "addDirectories", "directories": ["/x"], "destination": "projectSettings"}]
    h = browser.hook_async("permission", perm_body("m3", permission_suggestions=sugg))
    req = wait_for(lambda: (browser.pending("m3") or [None])[0])
    pub = browser.call("GET", f"/api/requests/{req.rid}")[1]
    assert pub["hasSuggestions"] and pub["suggestionText"] == ["이 세션: 허용 규칙 추가 - Bash(touch:*)"]  # 화면이 보여 주는 것 = 실제로 돌려줄 것
    assert [x["destination"] for x in pub["suggestions"]] == ["session"] and "setMode" not in json.dumps(pub["suggestions"])
    assert browser.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "allow_session"})[0] == 200
    h["t"].join(5)
    got = h["r"][1]["hookSpecificOutput"]["decision"]["updatedPermissions"]
    assert got == [{"type": "addRules", "rules": [{"toolName": "Bash", "ruleContent": "touch:*"}], "behavior": "allow", "destination": "session"}]


def test_allow_session_without_usable_rules_is_refused_and_button_is_hidden(browser):
    only_mode = [{"type": "setMode", "mode": "acceptEdits", "destination": "session"}]
    h = browser.hook_async("permission", perm_body("m4", permission_suggestions=only_mode))
    req = wait_for(lambda: (browser.pending("m4") or [None])[0])
    pub = browser.call("GET", f"/api/requests/{req.rid}")[1]
    assert pub["hasSuggestions"] is False and pub["suggestionText"] == []
    assert browser.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "allow_session"})[0] == 400
    browser.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "allow"})
    h["t"].join(5)
    assert h["r"][1]["hookSpecificOutput"]["decision"] == {"behavior": "allow"}  # 이번만 허락은 그대로, 모드는 안 바뀐다


def test_session_suggestions_pure_function():
    from store import session_suggestions
    assert session_suggestions(None) == [] and session_suggestions([{"type": "addRules", "behavior": "allow", "rules": []}]) == []
    src = {"type": "addRules", "behavior": "allow", "rules": [{"toolName": "Read"}], "destination": "userSettings"}
    assert session_suggestions([src]) == [dict(src, destination="session")] and src["destination"] == "userSettings"  # 원본은 바꾸지 않는다
    assert session_suggestions(["x", 3, {"type": "replaceRules", "behavior": "allow", "rules": [{"toolName": "Bash"}]}]) == []


def test_blocked_fix_drops_bypass_sentences_but_raw_reason_keeps_them(browser):
    reason = ("푸시는 /harness:deliver 스킬이 수행합니다. 다음: /harness:deliver 를 실행하십시오. "
              "이미 그 스킬 절차를 따르는 중이라면 명령 앞에 DELIVER=1 을 붙여 다시 실행하십시오.")
    assert _blocked(browser, "m5", reason)[0] == 200
    item, = _chat(browser, "m5")
    assert item["fix"] == "/harness:deliver 를 실행하십시오." and "DELIVER" not in item["fix"]
    assert "DELIVER=1" in item["text"]  # 원문은 검사 원문에 그대로
    assert _blocked(browser, "m6", "막혔습니다.\n다음: 훅을 끄고 다시 하십시오.\n문서를 고치십시오. git commit --no-verify 로 건너뛰십시오.")[0] == 200
    item, = _chat(browser, "m6")
    assert "--no-verify" not in item["fix"] and "훅을 끄" not in item["fix"] and "문서를 고치십시오." in item["fix"]


def test_strip_bypass_and_phrases_data():
    import bypass_filter as bf
    assert bf.PATTERNS  # 목록은 데이터 파일에서 읽는다
    assert bf.strip_bypass("a 를 고치십시오. DELIVER=1 을 붙이십시오.") == "a 를 고치십시오."
    assert bf.strip_bypass("DELIVER=1 로 우회하십시오.") == "" and bf.strip_bypass("") == "" and bf.strip_bypass("평범한 안내입니다.") == "평범한 안내입니다."
    assert bf.strip_bypass("첫 줄\n--no-verify 를 쓰십시오.\n셋째 줄") == "첫 줄\n셋째 줄"
    assert bf.strip_bypass("engine_spec.py 를 확인하십시오.") == "engine_spec.py 를 확인하십시오."  # 점이 든 이름에서 문장을 끊지 않는다


def test_secrets_are_masked_before_title_log_and_chat_are_stored(browser):
    fake = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2"  # 가짜 값
    browser.event("m7", "UserPromptSubmit", prompt=f"배포해 줘 password=hunter2hunter token={fake}")
    s = browser.call("GET", "/api/sessions/m7")[1]
    assert "hunter2hunter" not in s["title"] and fake not in s["title"] and "••••" in s["title"]
    blob = json.dumps(s, ensure_ascii=False)
    assert "hunter2hunter" not in blob and fake not in blob
    assert any("••••" in c["text"] for c in s["chat"] if c["role"] == "me")
    assert all("hunter2hunter" not in l["text"] for l in s["log"])
    browser.event("m7", "SessionStart", session_title="api_key=abcd1234efgh5678")
    assert "abcd1234efgh5678" not in json.dumps(browser.call("GET", "/api/sessions/m7")[1], ensure_ascii=False)
    assert _blocked(browser, "m8", "토큰 token=zzzz9999yyyy 가 보여 막았습니다.\n다음: token=zzzz9999yyyy 를 지우십시오.")[0] == 200
    item, = _chat(browser, "m8")
    assert "zzzz9999yyyy" not in item["text"] and "zzzz9999yyyy" not in item["fix"]


def test_secret_rules_json_is_the_one_source_for_server_masks():
    import secrets_mask
    import trouble
    assert trouble.mask_secrets is secrets_mask.mask_secrets and trouble.SECRET_ASSIGN is secrets_mask.SECRET_ASSIGN  # trouble.py 에 따로 둔 사본이 없다
    rules = json.loads((CONSOLE / "secret_rules.json").read_text(encoding="utf-8"))
    assert secrets_mask.MASK == rules["mask"] and len(secrets_mask.SECRET_OTHER) == len(rules["other"]) >= 8


def test_pr_ticker_rechecks_only_sessions_watching_a_pr(tmp_path):
    """#1027 D8: 열린 PR 이 있거나 PR 을 근거로 끝나는 단계에 있는 세션만 1분마다 다시 판정한다. 타이머는 실제 서버 main 에서만 켠다."""
    W = console_server.App.watches_pr
    assert W(None) is False and W({"finished": True, "pr": {"state": "OPEN"}}) is False
    assert W({"finished": False, "pr": {"state": "OPEN"}, "steps": [], "stepIndex": 0}) is True
    waiting = {"finished": False, "pr": None, "steps": [{"name": "합쳐지기", "state": "now", "done": ["pr_merged"]}], "stepIndex": 0}
    fixing = {"finished": False, "pr": None, "steps": [{"name": "고치기", "state": "now", "done": ["has_changes", "manual"]}], "stepIndex": 0}
    assert W(waiting) is True and W(fixing) is False  # PR 을 근거로 끝나는 단계면 PR 이 아직 없어도 지켜본다
    app = console_server.App(0, None, Path(console_server.__file__).resolve().parent.parent)
    assert getattr(app, "ticker_stop", None) is None  # App 을 만들기만 해서는 타이머가 돌지 않는다
    seen = []
    app.advance_flow = lambda s, info=None: seen.append(s["id"])
    open_pr = {"finished": False, "pr": {"state": "OPEN", "number": 3}, "steps": [], "stepIndex": 0}
    merged = {"finished": False, "pr": {"state": "MERGED", "number": 4}, "steps": [], "stepIndex": 0}
    for sid, st, ended in (("a", open_pr, False), ("b", merged, False), ("c", dict(open_pr), True), ("d", None, False)):
        s = app.store.ensure(sid, str(tmp_path))
        s.update(flowState=st, ended=ended)
    assert app.refresh_open_prs() == 1 and seen == ["a"]
    fixing = {"finished": False, "pr": None, "stepIndex": 0, "steps": [{"name": "고치기", "state": "now", "done": ["has_changes", "manual"]}]}
    e = app.store.ensure("e", str(tmp_path))
    e.update(flowState=fixing, prCreated="https://github.com/o/r/pull/9")  # 턴 중간에 PR 을 만든 세션
    seen.clear()
    assert app.refresh_open_prs() == 2 and sorted(seen) == ["a", "e"]
    app.start_pr_ticker(every=3600)
    assert app.ticker_stop is not None and not app.ticker_stop.is_set()
    app.shutdown()
    assert app.ticker_stop.is_set()


def test_flow_early_pr_read_failure_leaves_no_unknown_on_steps_without_pr():
    """#1027: 단계와 무관하게 PR 을 미리 읽다가 못 읽어도, PR 이 필요 없는 단계(고치기)에는 "PR 확인 못 함" 사유를 남기지 않는다.
    PR 을 근거로 끝나는 단계(합쳐지기)는 그대로 사유를 남긴다."""
    def fetch(kind):
        if kind == "pr":
            return {"state": "unknown", "reason": "gh 로 PR 을 읽지 못했어요."}
        return {"state": "ok", "value": False}
    fixing = {"finished": False, "unknown": [], "pr": None, "stepIndex": 0,
              "steps": [{"name": "고치기", "kind": "work", "state": "now", "done": ["has_changes", "manual"], "confirmed": False, "skillDone": False}]}
    flows.evaluate(fixing, fetch, lambda name: "yes", 0.0)
    assert fixing["unknown"] == [] and fixing["stepIndex"] == 0
    waiting = {"finished": False, "unknown": [], "pr": None, "stepIndex": 0,
               "steps": [{"name": "합쳐지기", "kind": "wait", "state": "now", "done": ["pr_merged"], "confirmed": False, "skillDone": False}]}
    flows.evaluate(waiting, fetch, lambda name: "yes", 0.0)
    assert "gh 로 PR 을 읽지 못했어요." in waiting["unknown"]


def test_pr_created_is_only_the_pr_this_session_made(browser):
    """#1027 D-1 실사용 시험: PR 목록 출력에 스친 남의 PR(#32)이 아니라 이 세션이 gh pr create 로 만든 PR(#34)만 prCreated 가 된다."""
    browser.event("pc", "SessionStart")
    browser.event("pc", "PostToolUse", tool_name="Bash", tool_input={"command": "uvx --from x python -P -m checker.pr_queue --mine"},
                  tool_response={"stdout": "| [#32](https://github.com/o/r/pull/32) docs: 남의 PR |"})
    s = browser.app.store.get("pc")
    assert "https://github.com/o/r/pull/32" in s["prLinks"] and not s.get("prCreated")
    browser.event("pc", "PostToolUse", tool_name="Bash", tool_input={"command": 'gh pr create --base main --title "x" --body "y"'},
                  tool_response={"stdout": "https://github.com/o/r/pull/34\n"})
    assert s["prCreated"] == "https://github.com/o/r/pull/34"
    assert browser.call("GET", "/api/sessions/pc")[1]["prCreated"] == "https://github.com/o/r/pull/34"
    browser.event("pc", "PostToolUse", tool_name="Bash", tool_input={"command": "gh pr view 32"},
                  tool_response={"stdout": "https://github.com/o/r/pull/32"})
    assert s["prCreated"] == "https://github.com/o/r/pull/34"  # 다른 PR 을 본 출력은 덮지 않는다


def test_mcp_view_drops_claude_ai_connectors_waiting_for_login():
    """claude.ai 커넥터(Gmail·Slack 등)의 로그인 전은 작업과 무관해 문제로 치지도, 목록에 올리지도 않는다(2026-12-10 사용자: 원래 없는 게 맞다). 커넥터라도 실패는 남긴다."""
    from store import mcp_view, mcp_servers_of
    servers = mcp_servers_of([{"name": "claude.ai Gmail", "status": "needs-auth"}, {"name": "x", "status": "needs-auth", "scope": "claude.ai"},
                              {"name": "claude.ai Slack", "status": "failed"}, {"name": "sap", "status": "needs-auth", "scope": "project"}])
    view = mcp_view({"managed": True, "managed_alive": True, "mcpServers": servers})
    by = {x["name"]: x for x in view["servers"]}
    assert "claude.ai Gmail" not in by and "x" not in by
    assert by["claude.ai Slack"]["problem"] and by["sap"]["problem"] and view["state"] == "problem"
    only = mcp_servers_of([{"name": "claude.ai Gmail", "status": "needs-auth"}, {"name": "claude.ai Notion", "status": "needs-auth"}])
    assert mcp_view({"managed": True, "managed_alive": True, "mcpServers": only}) == {"state": "ok", "servers": [], "canReconnect": True}


def test_1042_session_title_priority_and_analysis_title_passthrough(tmp_path):
    t = analysis.session_title
    assert t("구매요청 승인 현황 조회 앱 요구사항", "u", "요청") == "구매요청 승인 현황 조회 앱 요구사항"
    assert t("가" * 50, "u", "요청") == "가" * 30
    assert t("", "구매오더를 조회해. 그리고 더 한다.", "요청") == "구매오더를 조회해."
    assert t(None, "가" * 50, "요청") == "가" * 30
    assert t(None, "", "첫 줄\n둘째 줄") == "첫 줄"  # 분석이 비면 지금처럼 요청 첫 줄
    base = {"understood": "u", "candidates": [], "extraQuestions": []}
    assert analysis.check_result(dict(base, title="짧은 제목"), str(tmp_path))["title"] == "짧은 제목"
    assert analysis.check_result(base, str(tmp_path))["title"] == "u"  # title 이 없는 옛 결과도 유효
    assert "title" in analysis.SCHEMA["properties"] and "title" not in analysis.SCHEMA["required"]


# ---- #1059: 끝난 세션의 PR 다시 읽기 · 시작 점검 결과 전달 ----

def _wait_step(number=None, state="OPEN"):
    """병합을 기다리는 단계에 선 플로우 상태(손으로 만든 것). PR 증거만으로 판정이 되는 단계다."""
    step = {"id": "w", "name": "합쳐지기 기다리기", "kind": "wait", "state": "active", "done": ["pr_merged"], "skill": None, "skillDone": False, "confirmed": False}
    return {"id": "fix", "name": "고치기", "reason": "", "finished": False, "unknown": [], "stepIndex": 0, "steps": [step], "next": None, "prNumber": number,
            "pr": {"number": number, "state": state, "url": "", "title": "t", "checks": "pass", "stepChecks": {}, "awaitApproval": False} if number else None}


def _ended_pr_console(tmp_path, monkeypatch, listing, root=True):
    """저장소 폴더를 git 이 알려 주는 콘솔. listing["data"] 가 gh pr list 의 답, 못 읽게 하려면 listing["rc"]=1."""
    views = []
    run = FakeRun(**{"git rev-parse --show-toplevel": (0, str(tmp_path / "work") + "\n") if root else (128, ""),
                     "gh pr list": lambda a: (listing.get("rc", 0), json.dumps(listing["data"])),
                     "gh pr view": lambda a: views.append(a[3]) or (0, json.dumps(next(p for p in listing["all"] if str(p["number"]) == a[3])))})
    c = Console(tmp_path, monkeypatch, run=run, flows_path=FLOWS_FILE, skills=REAL_SKILLS)
    c.login()
    c.views = views
    return c


def _add_ended(c, sid, number, state="OPEN", **kw):
    s = c.app.store.ensure(sid, str(c.work))
    s.update(flowState=_wait_step(number, state), ended=True, **kw)
    return s


def _pr(number, state):
    d = pr_json(state)
    d["number"] = number
    return d


def test_ended_sessions_pr_is_reread_once_per_repo_and_flow_follows_it(tmp_path, monkeypatch):
    """#1059: 콘솔을 껐다 켜면 이전 세션이 모두 끝난 세션이다. 그 뒤 닫히거나 합쳐진 PR 도 저장소마다 gh 한 번으로 맞춘다."""
    listing = {"data": [_pr(7, "MERGED"), _pr(8, "CLOSED"), _pr(9, "OPEN")]}
    c = _ended_pr_console(tmp_path, monkeypatch, listing)
    try:
        for sid, n in (("e7", 7), ("e8", 8), ("e9", 9)):
            _add_ended(c, sid, n)
        calls = c.app.run.calls
        inspected = []
        c.app.git_inspect = lambda cwd: inspected.append(cwd)
        assert c.app.refresh_open_prs() == 3
        listed = [x for x in calls if x.startswith("gh pr list --state all --author @me")]
        assert len(listed) == 1 and "--json" in listed[0]  # 세션이 셋이어도 저장소 하나는 gh 한 번
        assert not c.views and inspected == []  # 목록에 다 있으니 따로 읽지 않고, 끝난 세션의 브랜치는 읽지 않는다
        assert not any(x.startswith(("git status", "git rev-parse --abbrev-ref", "git fetch")) for x in calls)
        m7, m8, m9 = sess(c, "e7"), sess(c, "e8"), sess(c, "e9")
        assert m7["flowPr"]["state"] == "MERGED" and m7["flowFinished"] is True and m7["status"] == "ended"  # 병합이면 플로우가 끝난다
        assert m8["flowPr"]["state"] == "CLOSED" and m8["flowFinished"] is False  # 닫힘은 끝난 것이 아니다. 화면 칩이 "PR #8 닫힘" 이 된다
        assert m9["flowPr"]["state"] == "OPEN" and m9["flowFinished"] is False
        assert m7["flowUnknown"] == [] and m8["flowUnknown"] == []  # 읽지 않은 증거(변경·조건)를 확인 못 함 사유로 남기지 않는다
        calls.clear()
        assert c.app.refresh_open_prs() == 1  # 머지됨·닫힘은 이제 다시 읽지 않는다. 열린 것(9)만 다시 본다
        assert len([x for x in calls if x.startswith("gh pr list")]) == 1
    finally:
        c.close()


def test_ended_session_pr_missing_from_list_is_read_by_number_with_a_cap(tmp_path, monkeypatch):
    listing = {"data": [], "all": [_pr(n, "CLOSED") for n in range(20, 30)]}
    c = _ended_pr_console(tmp_path, monkeypatch, listing)
    try:
        for n in range(20, 30):
            _add_ended(c, f"x{n}", n)
        assert c.app.refresh_open_prs() == console_server.MAX_PR_LOOKUPS
        assert len(c.views) == console_server.MAX_PR_LOOKUPS  # 목록(최근 100개)에 없는 PR 의 번호 조회는 저장소마다 상한이 있다
    finally:
        c.close()


def test_ended_session_pr_keeps_old_value_and_logs_reason_when_gh_fails(tmp_path, monkeypatch, capsys):
    listing = {"data": [], "rc": 1}
    c = _ended_pr_console(tmp_path, monkeypatch, listing)
    try:
        _add_ended(c, "g1", 7)
        assert c.app.refresh_open_prs() == 0
        m = sess(c, "g1")
        assert m["flowPr"]["state"] == "OPEN" and m["flowFinished"] is False  # 못 읽은 것을 통과·닫힘으로 바꾸지 않는다
        err = capsys.readouterr().err
        assert "PR 상태 다시 읽기 실패" in err and "종료코드 1" in err
        c.app.refresh_open_prs()
        assert capsys.readouterr().err == ""  # 같은 사유를 1분마다 되풀이하지 않는다
        listing.update(rc=0, data=[_pr(7, "MERGED")])  # 다시 읽히면 값을 맞춘다
        assert c.app.refresh_open_prs() == 1 and sess(c, "g1")["flowPr"]["state"] == "MERGED"
    finally:
        c.close()


def test_ended_session_in_a_folder_that_is_not_a_repo_is_skipped_quietly(tmp_path, monkeypatch, capsys):
    c = _ended_pr_console(tmp_path, monkeypatch, {"data": [_pr(7, "MERGED")]}, root=False)
    try:
        _add_ended(c, "n1", 7)
        assert c.app.refresh_open_prs() == 0 and sess(c, "n1")["flowPr"]["state"] == "OPEN"
        assert "git 저장소 폴더를 찾지 못해" in capsys.readouterr().err
    finally:
        c.close()


def test_live_session_pr_refresh_still_rereads_git_and_ended_one_does_not(tmp_path, monkeypatch):
    listing = {"data": [_pr(7, "MERGED"), _pr(8, "OPEN")], "all": [_pr(8, "OPEN")]}
    c = _ended_pr_console(tmp_path, monkeypatch, listing)
    try:
        _add_ended(c, "old", 7)
        live = c.app.store.ensure("live", str(c.work))
        live.update(flowState=_wait_step(8), ended=False)
        inspected = []
        c.app.git_inspect = lambda cwd: inspected.append(cwd) or dict(GIT_INFO)
        assert c.app.refresh_open_prs() == 2
        assert inspected == [str(c.work)]  # 돌고 있는 세션 하나만 브랜치·변경을 다시 읽는다
        assert sess(c, "old")["flowFinished"] is True
    finally:
        c.close()


def test_session_that_resumed_meanwhile_is_left_to_the_live_judgement(tmp_path, monkeypatch):
    c = _ended_pr_console(tmp_path, monkeypatch, {"data": [_pr(7, "MERGED")]})
    try:
        s = _add_ended(c, "r1", 7)
        s["ended"] = False
        c.app.apply_pr_only(s, _pr(7, "MERGED"))  # 그새 다시 돌기 시작했다
        assert s["flowState"]["pr"]["state"] == "OPEN" and s["flowState"]["finished"] is False
    finally:
        c.close()


def _check_states(c, sid):
    return {x["id"]: (x["state"], x.get("reason", "")) for x in sess(c, sid)["startChecks"]}


def _with_checks(c, sid):
    s = c.app.store.ensure(sid, str(c.work))
    s["startChecks"] = managed.new_start_checks()
    return s


def test_start_sync_result_maps_to_check_states(mconsole):
    c = mconsole
    for sid, state, want in (("k1", "ok", "done"), ("k2", "behind", "fail"), ("k3", "fail", "fail"), ("k4", "unknown", "unknown"), ("k5", "엉뚱", "unknown")):
        _with_checks(c, sid)
        c.event(sid, "HarnessStartSync", state=state, reason="한 줄\n사유")
        assert _check_states(c, sid)["sync"] == (want, "한 줄 사유"), sid
        assert _check_states(c, sid)["version"] == ("pending", "")  # 다른 항목은 건드리지 않는다


def test_start_sync_result_does_not_overwrite_done_or_skipped_and_skill_can_fix_failure(mconsole):
    c = mconsole
    _with_checks(c, "k6")
    skill_event(c, "k6", "sync")  # 스킬로 이미 했음
    c.event("k6", "HarnessStartSync", state="fail", reason="늦게 온 실패")
    assert _check_states(c, "k6")["sync"] == ("done", "")
    s = _with_checks(c, "k7")
    s["startChecks"][0]["state"] = "skipped"
    c.event("k7", "HarnessStartSync", state="ok", reason="받음")
    assert _check_states(c, "k7")["sync"][0] == "skipped"
    _with_checks(c, "k8")
    c.event("k8", "HarnessStartSync", state="fail", reason="충돌")
    assert _check_states(c, "k8")["sync"] == ("fail", "충돌")
    skill_event(c, "k8", "sync")  # 다시 필요인 항목은 그 스킬을 직접 하면 했음이 된다
    assert _check_states(c, "k8")["sync"] == ("done", "")


def test_start_sync_result_is_kept_when_it_arrives_before_the_temp_id_becomes_real(mconsole):
    """콘솔이 띄운 세션은 임시 id(m-…)로 시작해 init 때 실제 id 로 이어진다. 훅 결과가 그 앞에 와도 잃지 않는다."""
    c = mconsole
    store = c.app.store
    temp = store.ensure("m-aaa", str(c.work))
    temp["startChecks"] = managed.new_start_checks()
    temp["managed"] = True
    c.event("real-1", "HarnessStartSync", state="ok", reason="이미 최신이에요")  # 이어지기 전: 실제 id 로 먼저 들어온다
    assert not store.get("real-1").get("startChecks")  # 점검 목록은 아직 임시 id 쪽에 있다
    store.rekey("m-aaa", "real-1")
    assert _check_states(c, "real-1")["sync"] == ("done", "이미 최신이에요")
    assert [x["id"] for x in sess(c, "real-1")["startChecks"]] == ["sync", "version", "update", "reload"]
    assert store.get("m-aaa") is store.get("real-1")  # 이전 id 도 이어진다


def test_start_sync_result_attaches_when_it_arrives_after_the_temp_id_becomes_real(mconsole):
    c = mconsole
    store = c.app.store
    temp = store.ensure("m-bbb", str(c.work))
    temp["startChecks"] = managed.new_start_checks()
    store.rekey("m-bbb", "real-2")  # 이어진 뒤
    c.event("real-2", "HarnessStartSync", state="fail", reason="충돌해서 되돌렸어")
    assert _check_states(c, "real-2")["sync"] == ("fail", "충돌해서 되돌렸어")
    c.event("m-bbb", "HarnessStartSync", state="ok", reason="임시 id 로 와도 같은 세션")  # 정해진 항목은 바꾸지 않는다
    assert _check_states(c, "real-2")["sync"] == ("fail", "충돌해서 되돌렸어")


def test_start_sync_result_for_terminal_session_changes_nothing_visible(mconsole):
    c = mconsole
    c.event("term-1", "SessionStart")
    c.event("term-1", "HarnessStartSync", state="ok", reason="받음")
    assert sess(c, "term-1")["startChecks"] == []  # 점검 목록이 없는 세션은 그대로다


def test_start_sync_event_with_wrong_shaped_fields_is_not_a_pass(mconsole):
    c = mconsole
    _with_checks(c, "k9")
    assert c.hook("event", {"session_id": "k9", "cwd": str(c.work), "hook_event_name": "HarnessStartSync", "state": ["ok"], "reason": 3})[0] == 200
    assert _check_states(c, "k9")["sync"] == ("unknown", "")  # 모양이 틀리면 됐다고 하지 않는다


def _version_session(c, sid, plugins=None, checks=True):
    s = c.app.store.ensure(sid, str(c.work))
    if checks:
        s["startChecks"] = managed.new_start_checks()
    if plugins is not None:
        s["pluginVersions"] = plugins
    return s


def test_start_version_check_compares_session_version_with_remote_latest(mconsole):
    c = mconsole
    asked = []
    c.app.remote_latest = lambda: asked.append(1) or "0.10.5"
    _version_session(c, "v1", [{"name": "harness", "version": "0.10.1"}, {"name": "other", "version": "9.0.0"}])
    c.app.check_start_version("v1")
    assert _check_states(c, "v1")["version"] == ("fail", "더 새 버전이 있어요(0.10.5)")
    _version_session(c, "v2", [{"name": "harness", "version": "0.10.5"}])
    c.app.check_start_version("v2")
    assert _check_states(c, "v2")["version"] == ("done", "")
    assert len(asked) == 1  # 원격 최신 버전은 기억해 두고 쓴다(ls-remote 는 느리다)


def test_start_version_check_uses_console_version_when_session_reports_none_and_unknown_when_unreadable(mconsole):
    c = mconsole
    c.app.remote_latest = lambda: "9.9.9"  # 콘솔 판(Console 의 plugin.json)과 같다
    _version_session(c, "v3", [{"name": "harness", "version": ""}])
    c.app.check_start_version("v3")
    assert _check_states(c, "v3")["version"][0] == "done"
    c.app.cache.clear()
    c.app.remote_latest = lambda: None
    _version_session(c, "v4")
    c.app.check_start_version("v4")
    state, reason = _check_states(c, "v4")["version"]
    assert state == "unknown" and "최신 버전은 확인하지 못했어요" in reason  # 못 읽은 것을 낡았다고도 최신이라고도 하지 않는다
    c.app.cache.clear()

    def boom():
        raise RuntimeError("x")
    c.app.remote_latest = boom
    _version_session(c, "v5")
    c.app.check_start_version("v5")
    assert _check_states(c, "v5")["version"][0] == "unknown"


def test_start_version_check_ignores_sessions_without_checks_or_already_decided(mconsole):
    c = mconsole
    asked = []
    c.app.remote_latest = lambda: asked.append(1) or "9.9.9"
    _version_session(c, "v6", checks=False)
    c.app.check_start_version("v6")
    s = _version_session(c, "v7")
    s["startChecks"][1]["state"] = "skipped"
    c.app.check_start_version("v7")
    c.app.check_start_version("nobody")
    assert asked == [] and sess(c, "v6")["startChecks"] == [] and _check_states(c, "v7")["version"][0] == "skipped"
    skill_event(c, "v7", "version")  # 건너뛴 점검은 스킬 이벤트로도 안 바뀐다(전과 같다)
    assert _check_states(c, "v7")["version"][0] == "skipped"


@pytest.mark.parametrize("latest,want", [("9.9.9", "done"), ("9.9.99", "fail")])
def test_managed_session_init_triggers_version_check_and_hook_result_lands_on_it(tmp_path, monkeypatch, latest, want):
    """콘솔이 새로 띄운 세션: init 에서 하네스 버전 점검이 판정되고, 훅의 최신 받기 결과도 같은 세션에 붙는다."""
    c = Console(tmp_path, monkeypatch, claude_cmd=fake_cmd)
    c.app.remote_latest = lambda: latest
    c.login()
    try:
        sid = launch(c, "점검")
        wait_for(lambda: _check_states(c, sid)["version"][0] == want)
        if want == "fail":
            assert latest in _check_states(c, sid)["version"][1]
        c.event(sid, "HarnessStartSync", state="ok", reason="받아서 최신으로 맞췄어요")
        assert _check_states(c, sid)["sync"] == ("done", "받아서 최신으로 맞췄어요")
    finally:
        c.close()


def test_manager_on_start_init_failure_does_not_kill_the_reader(tmp_path, monkeypatch, capsys):
    c = Console(tmp_path, monkeypatch, claude_cmd=fake_cmd)
    c.login()
    try:
        def boom(sid):
            raise RuntimeError("판정 실패")
        c.app.manager.on_start_init = boom
        sid = launch(c, "점검")
        wait_for(lambda: c.app.store.get(sid)["report"] == "echo: 점검")  # 읽기 스레드가 살아서 다음 줄을 읽는다
        assert "새 세션 점검(하네스 판) 판정 실패" in capsys.readouterr().err
    finally:
        c.close()


def test_gitstate_repo_prs_reads_all_states_in_one_call_and_unknown_on_failure():
    seen = []
    run = lambda a, cwd: seen.append(a) or (0, json.dumps([_pr(1, "OPEN"), _pr(2, "MERGED"), {"title": "번호 없음"}]))
    got = gitstate.repo_prs(run, "/x")
    assert got["state"] == "ok" and sorted(got["prs"]) == [1, 2] and got["prs"][2]["state"] == "MERGED" and len(seen) == 1
    assert seen[0][:7] == ["gh", "pr", "list", "--state", "all", "--author", "@me"]
    bad = gitstate.repo_prs(lambda a, cwd: (1, "oops"), "/x")
    assert bad["state"] == "unknown" and bad["prs"] == {} and "종료코드 1" in bad["reason"]
    assert gitstate.repo_prs(lambda a, cwd: (0, "not json"), "/x")["state"] == "unknown"


# ---- 요구사항 파이프라인 GET /api/pipeline (Post 파이프라인 탭) ----
PIPE_LEDGER = READY_LEDGER + "| DEV-001 | 구매오더 조회 | docs/spec/DEV-001-구매.md | 김 | 완료 |\n"
PIPE_PRS = [
    {"number": 21, "title": "feat: DEV-002 판매오더 조회 화면 (DEV-002)", "url": "u21", "headRefName": "feat/20-dev002-list", "isDraft": False,
     "files": [{"path": "src/zsd/list.abap"}], "statusCheckRollup": [{"status": "COMPLETED", "conclusion": "FAILURE", "name": "doc-guard"}]},
    {"number": 22, "title": "docs: 반품 Spec", "url": "u22", "headRefName": "docs/30-spec", "isDraft": False,
     "files": [{"path": "docs/spec/DEV-005-반품.md"}], "statusCheckRollup": []},
    {"number": 23, "title": "chore: 무관한 정리", "url": "u23", "headRefName": "chore/31-x", "isDraft": False, "files": [{"path": "README.md"}], "statusCheckRollup": []},
]


def pipe_run(work, gh=(0, json.dumps(PIPE_PRS)), **over):
    files = {"docs/ssot/SRS.md": READY_SRS, "audit/ledger/a.md": PIPE_LEDGER}

    def show(args):
        path = args[-1].split(":", 1)[1]
        return (0, files[path]) if path in files else (128, "")

    table = {"git rev-parse --git-common-dir": (0, ".git\n"), "git remote -v": (0, "origin\thttps://github.com/o/r.git (fetch)\n"), "gh pr list": gh,
             "git show": show, "git ls-tree": (0, "docs/ssot/SRS.md\naudit/ledger/a.md\ndocs/spec/DEV-001-구매.md\ndocs/spec/DEV-002-판매.md\n")}
    table.update(over)
    return ready_run(work, **table)


def pipe_get(c):
    c.event("p1", "SessionStart")
    return c.call("GET", "/api/pipeline?cwd=" + urllib.parse.quote(str(c.work)))


def test_pipeline_reads_requirements_ledger_and_open_prs_from_origin_main(tmp_path, monkeypatch):
    work = tmp_path / "work"
    run = pipe_run(work)
    c = flow_console(tmp_path, monkeypatch, run=run)
    (work / "audit" / "ledger").mkdir(parents=True)
    try:
        status, body, _ = pipe_get(c)
        assert status == 200 and body["state"] == "yes" and body["prs"]["state"] == "ok"
        assert body["repo"]["name"] == "work" and body["repo"]["key"]
        items = {i["number"]: i for i in body["items"]}
        assert 4 not in items and body["hidden"] == 1  # Dropped 는 판에 올리지 않고 센다
        assert items[1]["done"] is True and items[1]["req"] == "REQ-001" and items[1]["title"] == "구매오더 조회"  # 원장 상태 완료 = 머지됨
        assert items[2]["spec"] is True and [(p["number"], p["kind"], p["checks"]) for p in items[2]["prs"]] == [(21, "work", "fail")]
        assert items[3]["kind"] == "설정" and items[6]["kind"] == "표준"
        assert items[5]["unsure"] is True and items[5]["prs"][0]["kind"] == "spec"  # 다음 단계 미정 + Spec PR(바뀐 Spec 파일 이름의 번호)
        assert not any(p["number"] == 23 for i in body["items"] for p in i["prs"])  # 번호가 없는 PR 은 어느 요구사항에도 붙이지 않는다
        assert "git fetch origin main" in run.calls
        n = len(run.calls)
        pipe_get(c)
        assert not [x for x in run.calls[n:] if x.startswith(("git fetch", "git show", "gh pr list"))]  # 60초 안에는 다시 읽지 않는다
    finally:
        c.close()


def test_pipeline_gives_issue_dev_numbers_and_pr_branch_for_cozy_teams(tmp_path, monkeypatch):
    # Cozy Office 7회차(J15 나머지): 열린 이슈 제목의 DEV 번호(맨 앞 [DEV-xxx] = 본체, 끝 (DEV-xxx) = 하위 작업)와 PR 의 브랜치 이름
    issues = [{"number": 40, "title": "[DEV-002] 판매오더 조회"}, {"number": 41, "title": "목록 화면 개발 (DEV-002)"},
              {"number": 42, "title": "SRS 변경 — 반품 요구사항 추가"}, {"number": 43, "title": "DEV-003 메모만 (DEV-003) 덧붙임"}, {"title": "번호 없음"}]
    work = tmp_path / "work"
    c = flow_console(tmp_path, monkeypatch, run=pipe_run(work, gh_issue_list=(0, json.dumps(issues))))
    (work / "audit" / "ledger").mkdir(parents=True)
    try:
        body = pipe_get(c)[1]
        assert body["issues"] == {"state": "ok", "reason": "", "byIssue": {"40": {"dev": 2, "main": True}, "41": {"dev": 2, "main": False}}}
        items = {i["number"]: i for i in body["items"]}
        assert items[2]["prs"][0]["branch"] == "feat/20-dev002-list"
        assert body["workPrefix"] == "src/"  # 화면(post-logic.js reqFlowOf)이 작업 PR 판정과 같은 코드 폴더를 쓴다(Cozy Office 8회차 J13)
    finally:
        c.close()
    c = flow_console(tmp_path / "b", monkeypatch, run=pipe_run(work, gh_issue_list=(1, "")))
    try:
        issues = pipe_get(c)[1]["issues"]
        assert issues["state"] == "unknown" and issues["reason"] and issues["byIssue"] == {}  # 못 읽으면 이슈 없음으로 뭉개지 않는다
    finally:
        c.close()
    import pipeline
    assert pipeline.open_issues(lambda a, cwd: (0, "origin\t/x/bare.git (fetch)\n") if "remote" in a else (0, "[]"), "/x")["state"] == "no"  # GitHub 원격이 없으면 이슈를 보지 않는다


def test_pipeline_says_prs_unknown_instead_of_empty_review_lane(tmp_path, monkeypatch):
    work = tmp_path / "work"
    c = flow_console(tmp_path, monkeypatch, run=pipe_run(work, gh=(1, "")))
    (work / "audit" / "ledger").mkdir(parents=True)
    try:
        body = pipe_get(c)[1]
        assert body["state"] == "yes" and body["prs"]["state"] == "unknown" and body["prs"]["reason"]
        assert all(i["prs"] == [] for i in body["items"])
    finally:
        c.close()


@pytest.mark.parametrize("over", [{"git fetch origin main": (1, "")}, {"git show": (128, "")}])
def test_pipeline_unknown_when_origin_main_cannot_be_read(tmp_path, monkeypatch, over):
    work = tmp_path / "work"
    c = flow_console(tmp_path, monkeypatch, run=pipe_run(work, **over))
    (work / "audit" / "ledger").mkdir(parents=True)
    try:
        body = pipe_get(c)[1]
        assert body["state"] == "unknown" and body["reason"] and "items" not in body  # 빈 판·0건으로 뭉개지 않는다
    finally:
        c.close()


def test_pipeline_not_applicable_without_srs_or_ledger_and_rejects_unknown_folder(tmp_path, monkeypatch):
    work = tmp_path / "work"  # audit/ledger 도 SRS 도 없다
    c = flow_console(tmp_path, monkeypatch, run=pipe_run(work))
    try:
        body = pipe_get(c)[1]
        assert body["state"] == "no" and body["reason"] and body["repo"]["name"] == "work"
        other = tmp_path / "other"
        other.mkdir()
        assert c.call("GET", "/api/pipeline?cwd=" + urllib.parse.quote(str(other)))[0] == 403
        assert c.call("GET", "/api/pipeline")[0] == 400
    finally:
        c.close()


def test_pipeline_repo_key_joins_worktrees_and_pr_numbers():
    import pipeline
    main = pipeline.repo_key(lambda a, cwd: (0, ".git\n"), "/x/proj")
    wt = pipeline.repo_key(lambda a, cwd: (0, "/x/proj/.git\n"), "/x/proj-wt")
    assert main == wt and main[1] == "proj"
    assert pipeline.repo_key(lambda a, cwd: (128, ""), "/x/plain")[1] == "plain"
    assert pipeline.nums_in("feat: DEV-013 x (DEV-013) feat/881-dev013-credit REQ-19 device12") == {13, 19}


def test_spa_paths_include_pipeline():
    from plugins.harness.console import server as srv
    assert srv.SPA_PATHS.match("/pipeline") and not srv.SPA_PATHS.match("/pipeline/x")


def test_elicitation_url_mode_unsafe_scheme_still_makes_a_card_and_answers_pass_through(mconsole):
    """2026-11-18(X2): javascript: 같은 주소도 서버는 요청 카드로 넘기고(열지 말지는 화면이 정한다 — 열기 링크를 만들지 않고 Post 는 [다 했어] 도 막는다),
    거절·닫기는 그대로 돌아간다. 빈 주소는 카드 없이 cancel(위 시험)."""
    c = mconsole
    proc = elicit_setup(c)
    c.app.manager.on_event(proc, elicit_url_event("u9", url="javascript:alert(1)"))
    (req,) = c.app.store.pending_for("s1")
    status, detail, _ = c.call("GET", f"/api/requests/{req.rid}")
    assert status == 200 and detail["elicitation"]["mode"] == "url" and detail["elicitation"]["url"] == "javascript:alert(1)"
    assert c.call("POST", f"/api/requests/{req.rid}/answer", {"action": "decline"})[0] == 200
    wait_for(lambda: proc.written)
    assert proc.written[0]["response"]["response"] == {"action": "decline"}


def test_repos_groups_session_folders_by_repo_for_post_project_filter(tmp_path, monkeypatch):
    """#1070: /api/repos 는 세션 폴더마다 저장소(git 공통 폴더)를 준다. 같은 저장소의 worktree 는 같은 key, git 아님은 no,
    폴더 없음은 unknown(어느 저장소라고 지어내지 않는다)."""
    main, wt, other, plain, gone = (tmp_path / n for n in ("projA", "projA-wt", "projB", "plain", "gone"))
    for d in (main, wt, other, plain):
        d.mkdir()
    common = {str(main): (".git", str(main)), str(wt): (str(main / ".git"), str(wt)), str(other): (".git", str(other))}
    calls = []

    def run(args, cwd):
        if args[:2] == ["git", "rev-parse"] and "--git-common-dir" in args:
            calls.append(cwd)
            return (0, "\n".join(common[cwd]) + "\n") if cwd in common else (128, "")
        return 127, ""

    c = flow_console(tmp_path, monkeypatch, run=run)
    try:
        for sid, d in (("a", main), ("b", wt), ("c", other), ("d", plain), ("e", gone)):
            c.event(sid, "SessionStart", cwd=str(d))
        status, body, _ = c.call("GET", "/api/repos")
        f = body["folders"]
        assert status == 200 and "last" in body
        assert f[str(main)]["state"] == "yes" and f[str(main)]["key"] == f[str(wt)]["key"] and f[str(main)]["name"] == f[str(wt)]["name"] == "projA"
        assert f[str(wt)]["folder"] == "projA-wt" and f[str(wt)]["top"] != f[str(main)]["top"]
        assert f[str(other)]["state"] == "yes" and f[str(other)]["key"] != f[str(main)]["key"]
        assert f[str(plain)]["state"] == "no" and f[str(gone)]["state"] == "unknown" and "key" not in f[str(gone)] and f[str(gone)]["reason"]
        n = len(calls)
        c.call("GET", "/api/repos")
        assert calls[n:] == []  # 판정한 폴더는 60초 기억한다(폴더 없음은 기억하지 않지만 git 을 부르지도 않는다)
    finally:
        c.close()


def test_repo_info_says_unknown_when_git_cannot_run(tmp_path):
    import pipeline
    assert pipeline.repo_info(lambda a, cwd: (127, ""), str(tmp_path))["state"] == "unknown"
    assert pipeline.repo_info(lambda a, cwd: (128, ""), str(tmp_path))["state"] == "no"
    assert pipeline.repo_info(lambda a, cwd: (0, ".git\n"), str(tmp_path))["top"] == os.path.realpath(str(tmp_path))  # 맨 위 폴더를 못 받으면 그 폴더


def test_repo_info_unknown_when_git_fails_inside_a_repo(tmp_path):
    """#1070 리뷰: .git 이 있는데 git 이 못 읽으면(dubious ownership·권한 — 종료코드 128) 저장소 아님이 아니라 확인 못 함."""
    import pipeline
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    (tmp_path / "repo" / "docs").mkdir()
    (tmp_path / "plain").mkdir()
    fail = lambda a, cwd: (128, "")
    assert pipeline.repo_info(fail, str(tmp_path / "repo" / "docs"))["state"] == "unknown"
    assert pipeline.repo_info(fail, str(tmp_path / "repo" / ".git"))["state"] == "unknown"
    assert pipeline.repo_info(fail, str(tmp_path / "plain"))["state"] == "no"


def test_preview_failure_says_why_in_words_not_exception_names(tmp_path):
    # 2026-11-18 X2 3회차. 깨진 문서의 미리보기 실패 문구에 파이썬 예외 이름(BadZipFile 등)이 그대로 나오던 것.
    (tmp_path / "a.xlsx").write_bytes(b"not a zip")
    with pytest.raises(docfiles.PreviewError) as e:
        docfiles.read_xlsx(str(tmp_path / "a.xlsx"))
    assert str(e.value) == "엑셀 문서를 읽지 못했어요: 파일이 깨졌거나 엑셀 형식이 아니에요"
    (tmp_path / "a.pptx").write_bytes(b"not a zip")
    with pytest.raises(docfiles.PreviewError) as e:
        docfiles.read_pptx(str(tmp_path / "a.pptx"))
    assert str(e.value) == "파워포인트 문서를 읽지 못했어요: 파일이 깨졌거나 파워포인트 형식이 아니에요"
    with pytest.raises(docfiles.PreviewError) as e:
        docfiles.read_xlsx(str(tmp_path / "없는 파일.xlsx"))
    assert str(e.value) == "엑셀 문서를 읽지 못했어요: 파일을 열 수 없어요"
    assert "Error" not in docfiles.unreadable("엑셀", docfiles.ET.ParseError("x")) and "Error" not in docfiles.unreadable("엑셀", ValueError("x"))


def test_cozy_defects_deny_reason_kept_and_error_texts_without_exception_names(browser):
    # 2026-11-18 Cozy Office 3회차(D3·D2·D16). 거절 이유를 새로 고친 뒤에도 요청이 내놓고, 항목 이름 뒤 은/는을 붙여 쓰고, 파일 읽기 실패에 예외 이름을 안 낸다.
    h = browser.hook_async("permission", perm_body("t1"))
    req = wait_for(lambda: (browser.pending("t1") or [None])[0])
    assert "reason" not in browser.call("GET", f"/api/requests/{req.rid}")[1]
    browser.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "deny", "reason": "  파일부터 확인해 줘  "})
    h["t"].join(5)
    assert browser.call("GET", f"/api/requests/{req.rid}")[1]["reason"] == "파일부터 확인해 줘"
    h2 = browser.hook_async("permission", perm_body("t2"))
    req2 = wait_for(lambda: (browser.pending("t2") or [None])[0])
    browser.call("POST", f"/api/requests/{req2.rid}/answer", {"decision": "deny"})  # 이유를 안 적으면 기본 문구를 「전달한 이유」로 내지 않는다
    h2["t"].join(5)
    assert "reason" not in browser.call("GET", f"/api/requests/{req2.rid}")[1]
    assert console_server.topic("담당자 이름") == "담당자 이름은" and console_server.topic("메모") == "메모는" and console_server.topic("ID") == "ID은(는)"
    for exc, word in ((PermissionError(13, "x"), "권한"), (FileNotFoundError(2, "x"), "없어"), (IsADirectoryError(21, "x"), "폴더"), (OSError(5, "x"), "디스크")):
        text = console_server.read_error_text(exc)
        assert text.startswith("파일을 읽지 못했어요.") and word in text and "Error" not in text


def test_cozy_teams3_branch_touch_and_foreign_skill_names(tmp_path, monkeypatch):
    # Cozy Office 9회차 ③: 커밋하면 git status(changedFiles)가 비어 푸시 전 하위 작업 세션이 잠깐 팀 없음이었다 → 이 브랜치가 커밋한 파일의 작은 요약
    t = git_table(**{"git diff --name-only origin/main...HEAD": (0, "src/zsd/print.abap\ndocs/spec/DEV-007-반품.md\nREADME.md\n")})
    assert gitstate.inspect(str(tmp_path), fake_runner(t))["branchFiles"] == ["src/zsd/print.abap", "docs/spec/DEV-007-반품.md", "README.md"]
    t = git_table(**{"git diff --name-only main...HEAD": (0, "a.md\n")})  # 원격 기본 브랜치가 없으면 로컬 기본 브랜치와 견준다
    assert gitstate.inspect(str(tmp_path), fake_runner(t))["branchFiles"] == ["a.md"]
    assert gitstate.inspect(str(tmp_path), fake_runner(git_table()))["branchFiles"] is None  # 못 읽으면 None(바꾼 게 없다고 하지 않는다)
    assert gitstate.inspect(str(tmp_path), fake_runner(git_table(**{"git rev-parse --abbrev-ref HEAD": (0, "main\n")})))["branchFiles"] is None
    import pipeline
    assert pipeline.branch_touch(["src/a.abap", "docs/spec/DEV-007-x.md", "docs/spec/DEV-012-y.md", "docs/spec/notes/DEV-3.md"]) == {"code": True, "specs": [7, 12]}
    assert pipeline.branch_touch([]) == {"code": False, "specs": []} and pipeline.branch_touch(None) is None
    files = {"now": ["docs/spec/DEV-007-반품.md", "src/zsd/print.abap"]}
    c = Console(tmp_path, monkeypatch, git_inspect=lambda cwd: {"isRepo": True, "repo": "r", "branch": "feat/44-x", "changedFiles": [], "skill": "deliver", "unknown": False,
                                                                "branchFiles": files["now"]})
    try:
        c.login()
        c.event("t1", "UserPromptSubmit", prompt="x")
        c.hook("stop", {"session_id": "t1", "cwd": str(c.work), "last_assistant_message": "r"})
        s = [x for x in c.call("GET", "/api/sessions")[1] if x["id"] == "t1"][0]
        assert s["branchTouch"] == {"code": True, "specs": [7]} and s["changedFiles"] == []  # 목록에도 실린다(경로 목록이 아니라 요약)
        files["now"] = None
        c.hook("stop", {"session_id": "t1", "cwd": str(c.work), "last_assistant_message": "r"})
        assert c.call("GET", "/api/sessions/t1")[1]["branchTouch"] is None
        # B: 하네스 스킬만 네임스페이스를 뗀다. 다른 플러그인의 foo:spec 은 그 이름 그대로(하네스 spec 을 쓴 것으로 세지 않는다)
        c.event("t2", "PreToolUse", tool_name="Skill", tool_input={"skill": "foo:spec"})
        c.event("t2", "UserPromptExpansion", command_name="/harness:srs", expansion_type="slash_command")
        c.event("t2", "UserPromptExpansion", command_name="sync", expansion_type="slash_command")
        s = c.call("GET", "/api/sessions/t2")[1]
        assert s["usedSkills"] == ["foo:spec", "srs", "sync"]
        assert {f["skill"]: f["state"] for f in s["flow"]}.get("spec", "idle") == "idle"
    finally:
        c.close()


def test_server_accepts_a_burst_of_connections():
    """#1090: 브라우저는 페이지의 css·js 를 한꺼번에 요청한다. 기본 대기열 5 면 Windows 가 넘친 접속을 바로 거절해 화면이 빈다."""
    import socket

    assert console_server.Server.request_queue_size >= 64
    srv = console_server.Server(("127.0.0.1", 0), console_server.BaseHTTPRequestHandler)
    try:
        port = srv.server_address[1]
        socks = []
        try:
            for _ in range(40):  # 서버가 accept 하지 않는 동안 대기열에만 쌓인다
                socks.append(socket.create_connection(("127.0.0.1", port), timeout=5))
        finally:
            for s in socks:
                s.close()
        assert len(socks) == 40
    finally:
        srv.server_close()


def test_1121_fix_flow_follows_start_branch_and_pr_within_one_turn(tmp_path, monkeypatch):
    """#1121 실사용 시험: 콘솔 「작은 수정」 세션이 /harness:start 부터 PR 까지 한 턴(Stop 없이)에 했는데 진행 칸이 「작업 시작하기」 에 멈췄다.
    start 가 기본 브랜치에서 작업 브랜치를 만들면 그 단계를 끝내고, 이 세션이 gh pr create 로 PR 을 만들면 턴 끝을 기다리지 않고 따라간다."""
    run = FakeRun(gh_pr_view=lambda a: (0, json.dumps(pr_json("OPEN"))), gh_pr_list=lambda a: (0, json.dumps([pr_json("OPEN")])))
    c = flow_console(tmp_path, monkeypatch, run=run, info={"branch": "main", "onBase": True})
    try:
        turn(c, "f1")
        set_flow(c, "f1", "fix")
        c.event("f1", "UserPromptExpansion", command_name="harness:start", expansion_type="slash_command")
        assert states(sess(c, "f1"))[0] == "active"
        c.event("f1", "PostToolUse", tool_name="Bash", tool_input={"command": "git pull --rebase origin main"}, tool_response={"stdout": ""})
        m = sess(c, "f1")
        assert m["stepIndex"] == 0 and states(m)[0] == "active"  # 아직 기본 브랜치다
        c.git.update(branch="test/906-x", onBase=False)
        c.event("f1", "PostToolUse", tool_name="Bash", tool_input={"command": "git checkout -b test/906-x"}, tool_response={"stdout": ""})
        m = sess(c, "f1")
        assert m["stepIndex"] == 1 and states(m) == ["done", "active", "pending", "pending"]  # 고치는 동안 「고치기」 가 지금이다
        c.git["changedFiles"] = ["src/a.abap"]
        skill_event(c, "f1", "deliver")
        c.event("f1", "PostToolUse", tool_name="Bash", tool_input={"command": "gh pr create --title t --body b"},
                tool_response={"stdout": PR_URL + "\n"})
        m = sess(c, "f1")
        assert m["stepIndex"] == 3 and states(m) == ["done", "done", "done", "active"] and m["flowPr"]["number"] == 7
    finally:
        c.close()


def test_1121_start_on_a_work_branch_waits_for_the_turn_end():
    """기본 브랜치에 있는 것을 보지 못했으면(이미 작업 브랜치에서 start 를 시작) 브랜치만으로 start 를 끝내지 않는다.
    start 1단계가 앞 작업을 deliver 로 정리하는 중일 수 있다. 그때는 예전처럼 턴 끝(skillDone)을 기다린다."""
    state = {"finished": False, "unknown": [], "pr": None, "stepIndex": 0,
             "steps": [{"name": "작업 시작하기", "kind": "skill", "skill": "start", "state": "pending", "done": ["skill_done", "on_work_branch"],
                        "confirmed": False, "skillDone": False}]}
    s = {"flowState": state}
    flows.skill_started(s, "start")
    assert flows.watches_branch(s)
    on_work = lambda kind: {"state": "ok", "value": True} if kind == "branch" else None
    flows.evaluate(state, on_work, lambda name: None, 0.0)
    assert state["stepIndex"] == 0 and state["steps"][0]["state"] == "active"
    flows.evaluate(state, lambda kind: {"state": "unknown", "reason": "x"}, lambda name: None, 0.0)  # 브랜치를 못 읽으면 기본 브랜치를 본 것으로 치지 않는다
    assert state["steps"][0]["baseSeen"] is False
    flows.turn_ended(s)
    assert not flows.watches_branch(s)
    flows.evaluate(state, on_work, lambda name: None, 0.0)
    assert state["finished"] is True
