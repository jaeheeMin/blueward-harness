"""#1102 시험: VS Code ADT MCP 연결 스킬(adt_connect.py), 세션 시작 확인 훅(adt_vscode_check.py), 웹 콘솔 위험 분류.

이 PC 의 실제 VS Code 설정·Claude 등록은 건드리지 않는다. 설정 파일·.claude.json·백업 폴더는 tmp_path 아래이고
(HARNESS_VSCODE_SETTINGS·HARNESS_CLAUDE_JSON·HARNESS_ADT_CONNECT_DIR), claude 명령은 가짜 스크립트(HARNESS_CLAUDE_CMD),
ADT MCP 서버는 이 시험이 띄우는 가짜 HTTP 서버(HARNESS_ADT_MCP_URL)다.
"""
from __future__ import annotations

import http.server
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "plugins" / "harness"
HOOKS = PLUGIN / "hooks"
SCRIPT = PLUGIN / "skills" / "adt-connect" / "adt_connect.py"
sys.path.insert(0, str(HOOKS))
sys.path.insert(0, str(PLUGIN / "console"))

import adt_vscode as av  # noqa: E402
import adt_vscode_check as check  # noqa: E402
import risk  # noqa: E402

TOKEN = "tok-SECRET-1234567890"
TOKEN2 = "tok-SECRET-abcdefghij"

TIERS = """system: Z5U
servers:
  abap-adt-z5u:
    client: "100"
    writes_allowed: false
  abap-adt-z5u-dev:
    client: "080"
    writes_allowed: true
    packages: [ZDEV*, ZTEST]
write_tools:
  - setObjectSource
  - abap_object_edit_file
"""

SETTINGS = """{
    // 내 글꼴 — 지우면 안 된다
    "editor.fontSize": 14, /* 블록 주석 */
    "adt.mcpServer.enabled": false,
    "files.exclude": {
        "**/.git": true, // 안쪽 주석
    },
}
"""


# --- JSONC ---------------------------------------------------------------------

def test_edit_keeps_comments_and_roundtrips_to_the_same_values():
    changes = {av.ENABLED_KEY: True, av.RESTRICT_KEY: {"destinations": "Z5U_080", "packages-objectChanges": "Z*"},
               av.EDIT_TOOL_KEY: True}
    edited = av.edit_jsonc(SETTINGS, changes)
    assert "// 내 글꼴 — 지우면 안 된다" in edited and "/* 블록 주석 */" in edited and "// 안쪽 주석" in edited
    data = av.parse_jsonc(edited).data
    assert data[av.ENABLED_KEY] is True and data[av.RESTRICT_KEY]["destinations"] == "Z5U_080"
    back = av.edit_jsonc(edited, {av.ENABLED_KEY: False, av.RESTRICT_KEY: av.REMOVE, av.EDIT_TOOL_KEY: av.REMOVE})
    assert av.parse_jsonc(back).data == av.parse_jsonc(SETTINGS).data
    assert back == SETTINGS  # 원래 있던 키는 값만, 없던 키는 통째로 사라져 글자까지 같다


@pytest.mark.parametrize("text", [
    '{"a": 1,}',
    '{\n  "a": 1\n}\n',
    "{}",
    "",
    '{\r\n    "a": 1\r\n}\r\n',
])
def test_add_and_remove_a_key_in_various_shapes(text):
    added = av.edit_jsonc(text, {"k": {"x": "y"}})
    assert av.parse_jsonc(added).data.get("k") == {"x": "y"}
    removed = av.edit_jsonc(added, {"k": av.REMOVE})
    assert "k" not in av.parse_jsonc(removed).data


@pytest.mark.parametrize("bad", [
    '{"a": 1 "b": 2}',          # 쉼표 없음
    '[1, 2]',                    # 최상위가 객체가 아님
    '{"a": 1, "a": 2}',          # 최상위 키가 겹침
    '{"a": nope}',               # 모르는 값
    '// 주석만\n',                # 주석만 있는 파일
])
def test_unsafe_files_are_refused_and_left_alone(tmp_path, bad):
    path = tmp_path / "settings.json"
    path.write_text(bad, encoding="utf-8")
    with pytest.raises(av.JsoncError):
        av.write_settings(path, {av.ENABLED_KEY: True})
    assert path.read_text(encoding="utf-8") == bad


def test_removing_a_last_key_with_a_comment_before_it_is_refused(tmp_path):
    text = '{\n  "a": 1, // a 설명\n  "b": 2\n}\n'
    path = tmp_path / "settings.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(av.JsoncError):
        av.write_settings(path, {"b": av.REMOVE})
    assert path.read_text(encoding="utf-8") == text


# --- 가짜 ADT MCP 서버 -----------------------------------------------------------

class FakeMcp:
    def __init__(self, token_ref, destinations="[Z5U_080]", search=None):
        self.token_ref = token_ref
        self.destinations = destinations
        # 로그온 확인 검색(#1112)의 답: None 이면 성공, 글자면 그 글자로 isError.
        self.search = search
        self.calls: list[str] = []
        fake = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                if self.headers.get("Authorization") != "Bearer " + fake.token_ref():
                    data = b'{"error":"Request to ADT MCP Server rejected: invalid bearer token."}'
                    self.send_response(400)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                if body.get("method") == "initialize":
                    data = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}}).encode()
                    self.send_response(200)
                    self.send_header("Mcp-Session-Id", "s1")
                    self.send_header("Content-Type", "application/json")
                elif body.get("method") == "tools/call":
                    name = body["params"]["name"]
                    fake.calls.append(name)
                    text, err = fake.destinations, False
                    if name == "abap_repository_search_object":
                        text, err = (fake.search, True) if fake.search else ('{"results": []}', False)
                    msg = {"jsonrpc": "2.0", "id": body["id"],
                           "result": {"content": [{"type": "text", "text": text}], "isError": err}}
                    data = ("event: message\ndata: " + json.dumps(msg) + "\n\n").encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                else:
                    data = b""
                    self.send_response(202)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://localhost:{self.server.server_address[1]}/mcp"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


FAKE_CLAUDE = r'''#!/usr/bin/env python3
import json, os, sys
path = os.environ["HARNESS_CLAUDE_JSON"]
log = os.environ["FAKE_CLAUDE_LOG"]
with open(log, "a", encoding="utf-8") as f:
    f.write(json.dumps(sys.argv[1:]) + "\n")
try:
    data = json.load(open(path, encoding="utf-8"))
except FileNotFoundError:
    data = {}
# 진짜 Claude Code 는 worktree 에서도 본 저장소 키에 남긴다(#1138) — 시험은 FAKE_CLAUDE_KEY 로 그 키를 준다
proj = data.setdefault("projects", {}).setdefault(os.environ.get("FAKE_CLAUDE_KEY") or os.getcwd(), {})
servers = proj.setdefault("mcpServers", {})
args = sys.argv[1:]
if args[:2] == ["mcp", "add"] and any(a in servers for a in args[2:]):
    print("MCP server adt-vscode already exists in local config", file=sys.stderr)
    sys.exit(1)
if args[:2] == ["mcp", "add"]:
    header = args[args.index("--header") + 1]
    name, url = [a for a in args[2:] if not a.startswith("-") and a not in ("local", "http", header)][:2]
    servers[name] = {"type": "http", "url": url, "headers": {"Authorization": header.split(": ", 1)[1]}}
    print(f"Added HTTP MCP server {name} with URL: {url} headers: {header}")
elif args[:2] == ["mcp", "remove"]:
    if args[2] not in servers:
        print("No MCP server found", file=sys.stderr)
        sys.exit(1)
    del servers[args[2]]
    print(f"Removed MCP server {args[2]}")
json.dump(data, open(path, "w", encoding="utf-8"))
'''


FAKE_CODE = r'''#!/usr/bin/env python3
import sys
if sys.argv[1:] == ["--list-extensions"]:
    print("ms-python.python")
    print("SAPSE.adt-vscode")
'''


@pytest.fixture
def env(tmp_path, monkeypatch):
    if os.name == "nt":
        pytest.skip("가짜 claude 스크립트가 shebang 으로 돈다")
    repo = tmp_path / "proj"
    (repo / ".git").mkdir(parents=True)
    (repo / "env").mkdir()
    (repo / "env" / "adt-tiers.yaml").write_text(TIERS, encoding="utf-8")
    settings = tmp_path / "vscode" / "settings.json"
    settings.parent.mkdir()
    settings.write_text(SETTINGS, encoding="utf-8")
    fake = tmp_path / "bin" / "claude"
    fake.parent.mkdir()
    fake.write_text(FAKE_CLAUDE, encoding="utf-8")
    fake.chmod(0o755)
    code = tmp_path / "bin" / "code"
    code.write_text(FAKE_CODE, encoding="utf-8")
    code.chmod(0o755)
    token = {"v": TOKEN}
    server = FakeMcp(lambda: token["v"])
    values = {
        "HARNESS_VSCODE_SETTINGS": str(settings),
        "HARNESS_CLAUDE_JSON": str(tmp_path / "claude.json"),
        "HARNESS_ADT_CONNECT_DIR": str(tmp_path / "backup"),
        "HARNESS_CLAUDE_CMD": str(fake),
        "HARNESS_VSCODE_CODE_CMD": str(code),
        "HARNESS_ADT_MCP_URL": server.url,
        "FAKE_CLAUDE_LOG": str(tmp_path / "claude.log"),
        "CLAUDE_PLUGIN_DATA": str(tmp_path / "plugin-data"),
    }
    for k, v in values.items():
        monkeypatch.setenv(k, v)
    yield {"repo": repo.resolve(), "settings": settings, "tmp": tmp_path, "token": token, "server": server, "env": values}
    server.close()


def _run(cmd, repo, wait="10"):
    proc = subprocess.run([sys.executable, str(SCRIPT), cmd, "--root", str(repo), "--wait", wait],
                          capture_output=True, text=True, encoding="utf-8", env=os.environ.copy(), timeout=60)
    return proc.returncode, json.loads(proc.stdout), proc.stdout + proc.stderr


def _extension(settings: Path, token_ref, stop):
    """확장 흉내: adt.mcpServer.enabled 가 true 가 되면 토큰을 쓴다."""
    while not stop.is_set():
        try:
            data = av.read_jsonc(settings)
            if data.get(av.ENABLED_KEY) is True and data.get(av.TOKEN_KEY) != token_ref["v"]:
                av.write_settings(settings, {av.TOKEN_KEY: token_ref["v"]})
        except av.JsoncError:
            pass
        time.sleep(0.1)


def _calls(tmp: Path) -> list:
    log = tmp / "claude.log"
    return [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


def test_connect_rerun_token_change_and_undo_roundtrip(env):
    repo, settings, tmp = env["repo"], env["settings"], env["tmp"]
    stop = threading.Event()
    ext = threading.Thread(target=_extension, args=(settings, env["token"], stop), daemon=True)
    ext.start()
    try:
        rc, out, raw = _run("connect", repo)
        assert rc == 0, raw
        assert out["status"] == "ok" and "Z5U_080" in out["message"]
        assert TOKEN not in raw
        data = av.read_jsonc(settings)
        assert data[av.ENABLED_KEY] is True and data[av.RESTRICT_ON_KEY] is True and data[av.EDIT_TOOL_KEY] is True
        # #1117: 읽기 전용 100 의 destination 도 넣고(읽기), 패키지는 쓰기 허용 080 에서만 정한다
        assert data[av.RESTRICT_KEY] == {"destinations": "Z5U_080,Z5U_080_*,Z5U_100,Z5U_100_*",
                                         "packages-objectChanges": "ZDEV*,ZTEST"}
        assert "// 내 글꼴 — 지우면 안 된다" in settings.read_text(encoding="utf-8")
        backup = (tmp / "backup" / "backup.json").read_text(encoding="utf-8")
        assert TOKEN not in backup
        assert json.loads(backup)["keys"][av.ENABLED_KEY] == {"exists": True, "value": False, "raw": "false"}
        readable, entry = av.registration(repo)
        assert readable and av.bearer_of(entry) == TOKEN
        adds = [c for c in _calls(tmp) if c[:2] == ["mcp", "add"]]
        assert len(adds) == 1 and "--scope" in adds[0] and "local" in adds[0]

        # 다시 실행: 바꿀 것도 다시 등록할 것도 없다
        before = settings.read_text(encoding="utf-8")
        rc, out, raw = _run("connect", repo)
        assert rc == 0 and TOKEN not in raw
        assert settings.read_text(encoding="utf-8") == before
        assert len([c for c in _calls(tmp) if c[:2] == ["mcp", "add"]]) == 1
        assert json.loads((tmp / "backup" / "backup.json").read_text(encoding="utf-8"))["keys"][av.ENABLED_KEY]["value"] is False

        # 토큰이 바뀌면 다시 등록한다
        env["token"]["v"] = TOKEN2
        for _ in range(50):
            if av.read_jsonc(settings).get(av.TOKEN_KEY) == TOKEN2:
                break
            time.sleep(0.1)
        rc, out, raw = _run("connect", repo)
        assert rc == 0, raw
        assert TOKEN not in raw and TOKEN2 not in raw
        assert av.bearer_of(av.registration(repo)[1]) == TOKEN2
    finally:
        stop.set()
        ext.join()

    rc, out, raw = _run("undo", repo)
    assert rc == 0, raw
    assert TOKEN2 not in raw
    assert av.registration(repo) == (True, None)
    data = av.read_jsonc(settings)
    original = av.parse_jsonc(SETTINGS).data
    for key in av.MANAGED_KEYS:
        assert data.get(key) == original.get(key) and (key in data) == (key in original)
    assert "// 내 글꼴 — 지우면 안 된다" in settings.read_text(encoding="utf-8")
    assert not (tmp / "backup" / "backup.json").exists()

    # 되돌린 뒤 다시 연결해도 된다
    stop2 = threading.Event()
    ext2 = threading.Thread(target=_extension, args=(settings, env["token"], stop2), daemon=True)
    ext2.start()
    try:
        rc, out, raw = _run("connect", repo)
        assert rc == 0, raw
    finally:
        stop2.set()
        ext2.join()


def test_connect_tells_to_log_on_when_no_destination(env):
    env["server"].destinations = "[]"
    av.write_settings(env["settings"], {av.ENABLED_KEY: True, av.TOKEN_KEY: TOKEN})
    rc, out, raw = _run("connect", env["repo"])
    assert rc == 1 and out["status"] == "action"
    assert "Log On to Destination" in out["message"] and "Z5U_080" in out["message"]
    assert TOKEN not in raw


def test_connect_refuses_jsonc_it_cannot_edit_and_leaves_it(env):
    bad = '{"editor.fontSize": 14 "x": 1}'
    env["settings"].write_text(bad, encoding="utf-8")
    rc, out, raw = _run("connect", env["repo"])
    assert rc == 2 and out["status"] == "cannot"
    assert "adt.mcpServer.enabled" in out["message"]  # 손으로 적을 값을 알려 준다
    assert env["settings"].read_text(encoding="utf-8") == bad
    assert _calls(env["tmp"]) == []


def test_connect_refuses_without_packages_or_writable_server(env):
    tiers = env["repo"] / "env" / "adt-tiers.yaml"
    tiers.write_text(TIERS.replace("    packages: [ZDEV*, ZTEST]\n", ""), encoding="utf-8")
    rc, out, _ = _run("connect", env["repo"])
    assert rc == 2 and "packages" in out["message"]
    tiers.write_text(TIERS.replace("writes_allowed: true", "writes_allowed: false"), encoding="utf-8")
    rc, out, _ = _run("connect", env["repo"])
    assert rc == 2 and "writes_allowed: true" in out["message"]
    assert env["settings"].read_text(encoding="utf-8") == SETTINGS


def test_undo_without_backup_only_removes_registration(env):
    rc, out, _ = _run("undo", env["repo"])
    assert rc == 0 and "백업이 없어요" in out["message"]
    assert env["settings"].read_text(encoding="utf-8") == SETTINGS


# --- 세션 시작 확인 ---------------------------------------------------------------

def _register(tmp: Path, repo: Path, token=TOKEN, url="http://localhost:2236/mcp"):
    path = tmp / "claude.json"
    path.write_text(json.dumps({"projects": {str(repo): {"mcpServers": {"adt-vscode": {
        "type": "http", "url": url, "headers": {"Authorization": "Bearer " + token}}}}}}), encoding="utf-8")


@pytest.fixture
def hook_env(tmp_path):
    repo = tmp_path / "proj"
    (repo / ".git").mkdir(parents=True)
    (repo / "env").mkdir()
    (repo / "env" / "adt-tiers.yaml").write_text(TIERS, encoding="utf-8")
    sub = repo / "src"
    sub.mkdir()
    env = {"HARNESS_CLAUDE_JSON": str(tmp_path / "claude.json"), "CLAUDE_PLUGIN_DATA": str(tmp_path / "data")}
    return repo.resolve(), sub.resolve(), env, tmp_path


def _hook(env, cwd, probe, session="s1", limit=3.0, monkeypatch=None, logon=lambda *a, **k: "on"):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    out = check.run({"cwd": str(cwd), "session_id": session}, env=env, prober=probe, limit=limit, logon_checker=logon)
    return json.loads(out) if out else None


@pytest.mark.parametrize("probe, needle", [
    (av.Probe("not_listening"), "VS Code 를 켜고"),
    (av.Probe("ok", ()), "로그온하세요"),
    (av.Probe("ok", ("Z5U_100",)), "로그온하세요"),
    (av.Probe("unauthorized", detail="HTTP 400"), "/harness:adt-connect"),
    (av.Probe("error", detail="응답에 결과가 없어요"), "확인하지 못했어요"),
])
def test_session_check_tells_the_user_once(hook_env, monkeypatch, probe, needle):
    repo, sub, env, tmp = hook_env
    _register(tmp, repo)
    out = _hook(env, sub, lambda *a, **k: probe, monkeypatch=monkeypatch)
    assert needle in out["systemMessage"]
    assert "Z5U_080" in out["systemMessage"] or probe.state in ("unauthorized", "error")
    assert out["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    assert TOKEN not in json.dumps(out, ensure_ascii=False)
    assert _hook(env, sub, lambda *a, **k: probe, monkeypatch=monkeypatch) is None  # 같은 세션은 한 번만
    assert _hook(env, sub, lambda *a, **k: probe, session="s2", monkeypatch=monkeypatch) is not None


def test_session_check_ok_is_silent_for_the_user_but_reminds_claude(hook_env, monkeypatch):
    repo, sub, env, tmp = hook_env
    _register(tmp, repo)
    out = _hook(env, sub, lambda *a, **k: av.Probe("ok", ("Z5U_080",)), monkeypatch=monkeypatch)
    assert "systemMessage" not in out
    assert "sap-handoff.md" in out["hookSpecificOutput"]["additionalContext"]


def test_session_check_timeout_is_not_ok(hook_env, monkeypatch):
    repo, sub, env, tmp = hook_env
    _register(tmp, repo)

    def slow(*a, **k):
        time.sleep(2)
        return av.Probe("ok", ("Z5U_080",))

    started = time.monotonic()
    out = _hook(env, sub, slow, limit=0.3, monkeypatch=monkeypatch)
    assert time.monotonic() - started < 1.5
    assert "확인하지 못했어요" in out["systemMessage"]


def test_session_check_is_quiet_without_registration_or_unreadable_config(hook_env, monkeypatch):
    repo, sub, env, tmp = hook_env
    boom = lambda *a, **k: pytest.fail("등록이 없으면 확인하지 않는다")  # noqa: E731
    assert _hook(env, sub, boom, monkeypatch=monkeypatch) is None
    (tmp / "claude.json").write_text("{깨짐", encoding="utf-8")
    assert _hook(env, sub, boom, monkeypatch=monkeypatch) is None
    _register(tmp, repo)
    assert _hook({**env, "HARNESS_NO_ADT_CHECK": "1"}, sub, boom, monkeypatch=monkeypatch) is None


def test_session_check_against_a_real_http_server(hook_env, monkeypatch):
    repo, sub, env, tmp = hook_env
    server = FakeMcp(lambda: TOKEN, destinations="[]")
    try:
        _register(tmp, repo, url=server.url)
        out = _hook(env, sub, av.probe, monkeypatch=monkeypatch, logon=av.logon_state)
        assert "로그온하세요" in out["systemMessage"]
        _register(tmp, repo, token="stale", url=server.url)
        out = _hook(env, sub, av.probe, session="s2", monkeypatch=monkeypatch)
        assert "/harness:adt-connect" in out["systemMessage"]
    finally:
        server.close()
    out = _hook(env, sub, av.probe, session="s3", monkeypatch=monkeypatch)  # 서버가 꺼졌다
    assert "VS Code 를 켜고" in out["systemMessage"]


def test_session_check_hook_is_registered_and_never_blocks():
    hooks = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))
    commands = [h["command"] for e in hooks["hooks"]["SessionStart"] for h in e["hooks"]]
    cmd = next(c for c in commands if "adt-check-deadline.sh" in c)
    assert cmd.endswith("|| exit 0")
    assert "adt_vscode_check.py" in (HOOKS / "adt-check-deadline.sh").read_text(encoding="utf-8")
    entry = next(h for e in hooks["hooks"]["SessionStart"] for h in e["hooks"] if h["command"] == cmd)
    deadline = int(cmd.split("adt-check-deadline.sh\"")[1].split()[0])
    assert deadline < entry["timeout"]  # 감싸개가 Claude Code 보다 먼저 끊어야 「확인하지 못했어요」 를 남길 수 있다(#1154)


def _bash() -> str | None:
    import shutil

    if os.name == "nt":
        for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")):
            cand = Path(base) / "Git" / "bin" / "bash.exe"
            if cand.is_file():
                return str(cand)
        found = shutil.which("bash")
        return found if found and "system32" not in found.lower() else None
    return shutil.which("bash")


def _deadline(tmp_path, cmd: str, limit: str, sap: bool, **env) -> str:
    bash = _bash()
    if bash is None:
        pytest.skip("bash 가 없다")
    repo = tmp_path / "repo"
    repo.mkdir(exist_ok=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    if sap:
        (repo / "env").mkdir(exist_ok=True)
        (repo / "env" / "adt-tiers.yaml").write_text("tiers: []\n", encoding="utf-8")
    done = subprocess.run(
        [bash, str(HOOKS / "adt-check-deadline.sh"), limit], input='{"session_id":"s1"}', capture_output=True, text=True,
        encoding="utf-8", cwd=repo, env={**os.environ, "HARNESS_ADT_CHECK_CMD": cmd, **env}, timeout=60,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout


def test_deadline_wrapper_passes_hook_output_through(tmp_path):
    out = _deadline(tmp_path, "cat >/dev/null; printf '%s' '{\"systemMessage\":\"hi\"}'", "10", sap=True)
    assert json.loads(out) == {"systemMessage": "hi"}


def test_deadline_wrapper_says_unchecked_when_the_hook_is_too_slow(tmp_path):
    # #1154: Windows 에서 uv 기동이 밀려 훅이 취소되면 아무 말도 안 남아 AI 가 080 로그온돼 있다고 오판했다.
    out = _deadline(tmp_path, "sleep 8; echo late", "1", sap=True)
    got = json.loads(out)
    assert "확인하지 못했어요" in got["systemMessage"] and "late" not in out
    ctx = got["hookSpecificOutput"]["additionalContext"]
    assert got["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    assert "로그온됐다고 가정하지 않는다" in ctx and "No ABAP project found" in ctx


def test_deadline_wrapper_is_silent_outside_sap_repos_and_when_disabled(tmp_path):
    assert _deadline(tmp_path, "sleep 8", "1", sap=False) == ""
    assert _deadline(tmp_path, "sleep 8", "1", sap=True, HARNESS_NO_ADT_CHECK="1") == ""


def test_no_abap_project_found_counts_as_logged_off():
    # #1154: 끊긴 뒤 읽기 도구는 이렇게 실패했다(2026-12-23 Windows 실측).
    assert av.looks_logged_off("No ABAP project found for destination: Z5U_080")
    assert "No ABAP project found" in check.CLAUDE_HINT


LOGGED_OFF = ('Execution of request "GET /sap/bc/adt/repository/informationsystem/search?operation=quickSearch" for destination '
              "Z5U_080 (system https://example.invalid) failed: The user is logged off, a relogon attempt failed or was not yet performed.")


DENIED = ("Destination access denied. The MCP tool cannot be invoked for destinationId 'Z5U_080'; it is not permitted by the "
          "current ADT MCP Server access restrictions preferences. Stop all actions and inform the user.")


def test_session_check_listed_but_logged_off_asks_to_log_on_again(hook_env, monkeypatch):
    # #1112: 로그온이 끊긴 뒤에도 abap_destination_list 는 Z5U_080 을 그대로 돌려준다(080 실측). 검색이 logged off 로 답하면 다시 로그온하라고 한다.
    repo, sub, env, tmp = hook_env
    _register(tmp, repo)
    asked = []

    def off(url, token, dest, **k):
        asked.append(dest)
        return "off"

    out = _hook(env, sub, lambda *a, **k: av.Probe("ok", ("Z5U_080", "Z5U_100")), monkeypatch=monkeypatch, logon=off)
    assert asked == ["Z5U_080"]  # 쓰기 허용 destination 만 묻는다
    assert "로그온이 끊겼어요" in out["systemMessage"] and "Z5U_080" in out["systemMessage"]
    assert "logged off" in out["hookSpecificOutput"]["additionalContext"]


def test_session_check_logon_unknown_is_not_ok(hook_env, monkeypatch):
    repo, sub, env, tmp = hook_env
    _register(tmp, repo)
    out = _hook(env, sub, lambda *a, **k: av.Probe("ok", ("Z5U_080",)), monkeypatch=monkeypatch,
                logon=lambda *a, **k: "unknown")
    assert "확인하지 못했어요" in out["systemMessage"]

    def slow(*a, **k):
        time.sleep(2)
        return "on"

    started = time.monotonic()
    out = _hook(env, sub, lambda *a, **k: av.Probe("ok", ("Z5U_080",)), session="s2", limit=0.3,
                monkeypatch=monkeypatch, logon=slow)
    assert time.monotonic() - started < 1.5
    assert "로그온 상태를 확인하지 못했어요" in out["systemMessage"]


def test_session_check_logon_against_a_real_http_server(hook_env, monkeypatch):
    repo, sub, env, tmp = hook_env
    server = FakeMcp(lambda: TOKEN, search=LOGGED_OFF)
    try:
        _register(tmp, repo, url=server.url)
        out = _hook(env, sub, av.probe, monkeypatch=monkeypatch, logon=av.logon_state)
        assert "로그온이 끊겼어요" in out["systemMessage"]
        assert server.calls == ["abap_destination_list", "abap_repository_search_object"]
        server.search = None
        out = _hook(env, sub, av.probe, session="s2", monkeypatch=monkeypatch, logon=av.logon_state)
        assert "systemMessage" not in out
        server.search = "Some other failure"
        out = _hook(env, sub, av.probe, session="s3", monkeypatch=monkeypatch, logon=av.logon_state)
        assert "확인하지 못했어요" in out["systemMessage"]  # logged off 가 아닌 실패는 끊김으로도 통과로도 치지 않는다
        assert TOKEN not in json.dumps(out, ensure_ascii=False)
    finally:
        server.close()


def test_logon_targets_pick_writable_destinations():
    assert check.logon_targets(("Z5U_100", "Z5U_080_USER_KO"), ["Z5U_080"]) == ["Z5U_080_USER_KO"]
    assert check.logon_targets(("A", "B", "C"), []) == ["A", "B"]
    assert check.logon_targets((), ["Z5U_080"]) == []
    assert av.looks_logged_off(LOGGED_OFF) and not av.looks_logged_off("Some other failure")
    assert av.looks_access_denied(DENIED) and not av.looks_logged_off(DENIED)


def test_session_check_access_denied_destination_asks_to_reconnect(hook_env, monkeypatch):
    repo, sub, env, tmp = hook_env
    server = FakeMcp(lambda: TOKEN, search=DENIED)
    try:
        _register(tmp, repo, url=server.url)
        out = _hook(env, sub, av.probe, monkeypatch=monkeypatch, logon=av.logon_state)
        assert "/harness:adt-connect" in out["systemMessage"] and "허용 destination 밖" in out["systemMessage"]
    finally:
        server.close()


def test_probe_parses_destination_lists():
    assert av.parse_destination_list("[Z5U_080]") == ("Z5U_080",)
    assert av.parse_destination_list("[]") == ()
    assert av.parse_destination_list('["Z5U_080", "Z5U_100"]') == ("Z5U_080", "Z5U_100")
    assert av.parse_destination_list("Logged on: Z5U") is None


# --- 웹 콘솔 위험 분류 ------------------------------------------------------------

@pytest.fixture
def tiers_dir(tmp_path):
    (tmp_path / "env").mkdir()
    (tmp_path / "env" / "adt-tiers.yaml").write_text(TIERS, encoding="utf-8")
    return str(tmp_path)


@pytest.mark.parametrize("tool, tool_input, want", [
    ("abap_object_edit_file", {"destination": "Z5U_080"}, "irreversible"),
    ("abap_object_create", {"destination": "Z5U_080"}, "irreversible"),
    ("abap_object_activate", {"destination": "Z5U_080"}, "irreversible"),
    ("abap_object_run_action", {"destination": "Z5U_080"}, "irreversible"),
    ("abap_transport_create_request", {"destination": "Z5U_080"}, "irreversible"),
    ("abap_atc_run_start", {"destination": "Z5U_080"}, "irreversible"),
    ("abap_object_read_file", {"destination": "Z5U_080"}, "safe"),
    ("abap_object_read_file", {"destination": "Z5U_080_USER_KO"}, "safe"),
    ("abap_object_read_file", {"destination": "Z5U_200"}, "unknown"),   # 파일에 없는 클라이언트
    ("abap_object_read_file", {"destination": "Z5U"}, "unknown"),       # 시스템 ID 만
    ("abap_destination_list", {}, "safe"),
    ("abap_feed_query", {"destination": "Z5U_080"}, "unknown"),         # 데이터 조회는 묻는다
    ("abap_explain_object", {"destination": "Z5U_080"}, "unknown"),
])
def test_console_classifies_official_tools(tiers_dir, tool, tool_input, want):
    level, reason = risk.classify(f"mcp__adt-vscode__{tool}", tool_input, tiers_dir)
    assert level == want, reason


def test_console_official_read_needs_the_tiers_file(tmp_path):
    level, _ = risk.classify("mcp__adt-vscode__abap_object_read_file", {"destination": "Z5U_080"}, str(tmp_path))
    assert level == "unknown"


def test_console_community_classification_is_unchanged(tiers_dir):
    assert risk.classify("mcp__abap-adt-z5u__getObjectSource", {}, tiers_dir)[0] == "safe"
    assert risk.classify("mcp__other__getObjectSource", {}, tiers_dir)[0] == "unknown"
    assert risk.classify("mcp__abap-adt-z5u-dev__setObjectSource", {}, tiers_dir)[0] == "irreversible"


def test_status_설정이_모자라도_맞게_로그온된_곳을_틀렸다고_하지_않는다(monkeypatch, tmp_path):
    """12/13 실측: packages 가 없는 adt-tiers.yaml 에서 Z5U_080 로그온을 「개발 클라이언트 가 없다」 고 잘못 알렸다."""
    import importlib.util as _u
    from checker.tests.test_plugin_layout import PLUGIN_ROOT as _R
    spec = _u.spec_from_file_location("adt_connect_t", _R / "skills" / "adt-connect" / "adt_connect.py")
    mod = _u.module_from_spec(spec); spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "project_root", lambda _a: tmp_path)
    monkeypatch.setattr(mod.av, "registration", lambda _r, env=None: (True, {"url": "http://x", "headers": {}}))
    monkeypatch.setattr(mod.av, "bearer_of", lambda _e: "t")
    def _stop(_root):
        raise mod.Stop("refused", "env/adt-tiers.yaml 의 abap-adt-z5u-dev 항목에 packages 가 없어요.")
    monkeypatch.setattr(mod, "wanted_settings", _stop)
    monkeypatch.setattr(mod.av, "probe", lambda *a, **k: mod.av.Probe("ok", ("Z5U_080",), ""))
    st, msg, _ = mod.status(None)
    assert "없어요" in msg and "packages" in msg
    assert "Z5U_080" in msg and "에 개발 클라이언트 가 없어요" not in msg
    assert st == "action"


def test_packages_가_없으면_naming_object_prefixes_로_허용_패키지를_정한다(tmp_path):
    """12/13 결정: 080 에 패키지가 많아 따로 적지 않고 개발 표준 접두어(Z·Y)로 정한다."""
    import importlib.util as _u
    from checker.tests.test_plugin_layout import PLUGIN_ROOT as _R
    spec = _u.spec_from_file_location("adt_connect_p", _R / "skills" / "adt-connect" / "adt_connect.py")
    mod = _u.module_from_spec(spec); spec.loader.exec_module(mod)
    (tmp_path / "env").mkdir()
    (tmp_path / "env" / "adt-tiers.yaml").write_text(
        "system: Z5U\nnaming:\n  object_prefixes: [Z, Y]\nservers:\n"
        "  read:\n    client: \"100\"\n    writes_allowed: false\n"
        "  dev:\n    client: \"080\"\n    writes_allowed: true\n"
        "write_tools:\n  - abap_object_create\n", encoding="utf-8")
    values, expected = mod.wanted_settings(tmp_path)
    flat = json.dumps(values, ensure_ascii=False)
    assert "Z*,Y*" in flat
    assert expected == "Z5U_080"  # 연결 확인이 로그온을 요구하는 곳은 쓰기 허용 항목뿐
    assert values[av.RESTRICT_KEY]["destinations"] == "Z5U_080,Z5U_080_*,Z5U_100,Z5U_100_*"



# --- 준비: VS Code·ABAP 확장 (#1105) ------------------------------------------------

def _load_connect(name="adt_connect_prereq"):
    import importlib.util as _u
    spec = _u.spec_from_file_location(name, SCRIPT)
    mod = _u.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeSystem:
    """code·winget·brew 를 흉내 낸다. 실제로 아무것도 깔지 않는다."""

    def __init__(self, platform="win32", code=False, extension=False, installer=True,
                 install_ok=True, ext_ok=True):
        self.platform, self.code, self.extension = platform, code, extension
        self.installer, self.install_ok, self.ext_ok = installer, install_ok, ext_ok
        self.calls: list[list[str]] = []

    def which(self, name):
        if name in ("winget", "brew") and self.installer:
            return f"/fake/{name}"
        return None

    def find_code(self, *a, **k):
        return "C:/VSCode/bin/code.cmd" if self.code else None

    def run(self, args, timeout):
        assert timeout and timeout > 0
        self.calls.append(list(args))
        if args[0] in ("/fake/winget", "/fake/brew"):
            if self.install_ok:
                self.code = True
                return 0, "Successfully installed"
            return 1, "Installer failed: policy"
        if args[1:] == ["--list-extensions"]:
            return 0, "ms-python.python\n" + ("SAPSE.adt-vscode\n" if self.extension else "")
        if args[1:] == ["--install-extension", "sapse.adt-vscode"]:
            if self.ext_ok:
                self.extension = True
                return 0, "Extension 'sapse.adt-vscode' was successfully installed."
            return 1, "Failed Installing Extensions: sapse.adt-vscode"
        raise AssertionError(args)


@pytest.fixture
def prereq(monkeypatch):
    mod = _load_connect()

    def make(**kw):
        fake = FakeSystem(**kw)
        monkeypatch.setattr(mod, "_platform", lambda: fake.platform)
        monkeypatch.setattr(mod, "find_code", fake.find_code)
        monkeypatch.setattr(mod, "run_cmd", fake.run)
        monkeypatch.setattr(mod.shutil, "which", fake.which)
        monkeypatch.setattr(mod.os.path, "isfile", lambda p: False)
        return mod, fake
    return make


def test_code_missing_asks_before_installing(prereq):
    mod, fake = prereq(platform="win32", code=False)
    steps = []
    with pytest.raises(mod.Stop) as exc:
        mod.ensure_prerequisites(steps, allow_install=False)
    assert exc.value.status == "action" and exc.value.next_step == "install-vscode"
    assert "설치할까요" in exc.value.message and "winget" in exc.value.message
    assert fake.calls == []  # 묻기 전엔 아무것도 돌리지 않는다


@pytest.mark.parametrize("platform, tool", [("win32", "winget"), ("darwin", "brew")])
def test_install_vscode_then_extension(prereq, platform, tool):
    mod, fake = prereq(platform=platform, code=False, extension=False)
    steps = []
    mod.ensure_prerequisites(steps, allow_install=True)
    install = fake.calls[0]
    assert install[0] == f"/fake/{tool}"
    if tool == "winget":
        assert install[1:] == ["install", "-e", "--id", "Microsoft.VisualStudioCode", "--scope", "user",
                               "--accept-package-agreements", "--accept-source-agreements", "--silent"]
    else:
        assert install[1:] == ["install", "--cask", "visual-studio-code"]
    assert ["C:/VSCode/bin/code.cmd", "--install-extension", "sapse.adt-vscode"] in fake.calls
    assert fake.calls[-1][1:] == ["--list-extensions"]  # 설치 뒤 다시 확인
    assert any("VS Code 를 설치했어요" in s for s in steps) and any("확장(sapse.adt-vscode)을 설치했어요" in s for s in steps)


def test_installer_missing_is_cannot_with_download_url(prereq):
    mod, fake = prereq(platform="win32", code=False, installer=False)
    with pytest.raises(mod.Stop) as exc:
        mod.ensure_prerequisites([], allow_install=True)
    assert exc.value.status == "cannot"
    assert "winget" in exc.value.message and "https://code.visualstudio.com/download" in exc.value.message
    assert fake.calls == []


def test_install_failure_never_claims_success(prereq):
    mod, fake = prereq(platform="win32", code=False, install_ok=False)
    steps = []
    with pytest.raises(mod.Stop) as exc:
        mod.ensure_prerequisites(steps, allow_install=True)
    assert exc.value.status == "cannot" and "설치하지 못했어요" in exc.value.message
    assert "https://code.visualstudio.com/download" in exc.value.message
    assert not any("설치했어요" in s for s in steps)


def test_linux_without_code_points_to_download(prereq):
    mod, fake = prereq(platform="linux", code=False)
    with pytest.raises(mod.Stop) as exc:
        mod.ensure_prerequisites([], allow_install=False)
    assert exc.value.status == "cannot" and "https://code.visualstudio.com/download" in exc.value.message


def test_extension_missing_is_installed_without_asking(prereq):
    mod, fake = prereq(code=True, extension=False)
    steps = []
    assert mod.ensure_prerequisites(steps, allow_install=False) is True  # 이번에 설치했다 → VS Code 재시작 안내(#1139)
    assert steps[0] == "VS Code: 이미 있어 건너뛰었어요"
    assert steps[-1] == "ABAP 확장(sapse.adt-vscode)을 설치했어요"


def test_extension_install_failure_is_cannot(prereq):
    mod, fake = prereq(code=True, extension=False, ext_ok=False)
    steps = []
    with pytest.raises(mod.Stop) as exc:
        mod.ensure_prerequisites(steps, allow_install=False)
    assert exc.value.status == "cannot" and "설치하지 못했어요" in exc.value.message
    assert "marketplace.visualstudio.com" in exc.value.message
    assert not any("확장(sapse.adt-vscode)을 설치했어요" in s for s in steps)


def test_everything_present_skips(prereq):
    mod, fake = prereq(code=True, extension=True)
    steps = []
    assert mod.ensure_prerequisites(steps, allow_install=False) is False
    assert steps == ["VS Code: 이미 있어 건너뛰었어요", "ABAP 확장(sapse.adt-vscode): 이미 있어 건너뛰었어요"]
    assert fake.calls == [["C:/VSCode/bin/code.cmd", "--list-extensions"]]


def test_find_code_on_windows_and_mac():
    mod = _load_connect("adt_connect_find")
    env = {"LOCALAPPDATA": r"C:\Users\u\AppData\Local"}
    user_cmd = os.path.join(env["LOCALAPPDATA"], "Programs", "Microsoft VS Code", "bin", "code.cmd")
    assert mod.find_code(env, "win32", which=lambda n: None, exists=lambda p: p == user_cmd) == user_cmd
    # Git Bash 의 확장자 없는 `code` 는 쓰지 않는다
    assert mod.find_code(env, "win32", which=lambda n: "/c/x/bin/code" if n == "code" else None,
                         exists=lambda p: False) is None
    assert mod.find_code(env, "win32", which=lambda n: r"C:\x\code.cmd" if n == "code.cmd" else None,
                         exists=lambda p: False) == r"C:\x\code.cmd"
    mac = "/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code"
    assert mod.find_code({}, "darwin", which=lambda n: None, exists=lambda p: p == mac) == mac


def test_run_cmd_times_out_and_reports(monkeypatch):
    mod = _load_connect("adt_connect_run")

    def boom(*a, **k):
        assert k["timeout"] == 5 and k["encoding"] == "utf-8" and k["errors"] == "replace"
        raise subprocess.TimeoutExpired(a[0], 5)
    monkeypatch.setattr(mod.subprocess, "run", boom)
    rc, out = mod.run_cmd(["code", "--list-extensions"], 5)
    assert rc != 0 and "5초" in out
    monkeypatch.setattr(mod.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError("x")))
    assert mod.run_cmd(["nope"], 5)[0] != 0


def test_connect_without_vscode_stops_before_touching_settings(env, tmp_path, monkeypatch):
    monkeypatch.setenv("HARNESS_VSCODE_CODE_CMD", str(tmp_path / "no-such-code"))
    rc, out, raw = _run("connect", env["repo"])
    if sys.platform.startswith("linux"):
        assert rc == 2 and out["status"] == "cannot"
    else:
        assert rc == 1 and out["status"] == "action" and out["next"] == "install-vscode"
    assert env["settings"].read_text(encoding="utf-8") == SETTINGS
    assert not (env["tmp"] / "backup" / "backup.json").exists()
    assert _calls(env["tmp"]) == []


# --- 원복 글자 같음 (#1105) ---------------------------------------------------------

SETTINGS_2SP = """{
  // 2칸 들여쓰기 파일
  "editor.tabSize": 2,
  "adt.mcpServer.enabled": false,
  "adt.mcpServer.accessRestrictions": {
    "destinations": "OLD_100",
    "packages-objectChanges": "$TMP"
  },
  /* 끝 */
  "files.autoSave": "afterDelay"
}
"""


def test_connect_then_undo_is_byte_identical(env):
    """12/13 실측: 원복 뒤 accessRestrictions 안쪽이 4칸 → 6칸으로 바뀌었다. 확장이 토큰을 쓰기 전 원복하면 글자까지 같다."""
    env["settings"].write_text(SETTINGS_2SP, encoding="utf-8")
    rc, out, raw = _run("connect", env["repo"], wait="0")
    assert rc == 1 and out["status"] == "action", raw
    connected = env["settings"].read_text(encoding="utf-8")
    assert '"destinations": "Z5U_080,Z5U_080_*,Z5U_100,Z5U_100_*"' in connected
    assert '\n    "destinations"' in connected  # 2칸 파일이면 안쪽도 2칸 더
    assert "ABAP: New Destination" in out["message"]
    rc, out, raw = _run("undo", env["repo"])
    assert rc == 0, raw
    assert env["settings"].read_bytes() == SETTINGS_2SP.encode("utf-8")


def test_undo_keeps_other_edits_and_restores_original_value_text(env):
    env["settings"].write_text(SETTINGS_2SP, encoding="utf-8")
    _run("connect", env["repo"], wait="0")
    av.write_settings(env["settings"], {av.TOKEN_KEY: TOKEN, "editor.tabSize": 4})  # 확장·사용자가 다른 데를 고침
    rc, out, raw = _run("undo", env["repo"])
    assert rc == 0, raw
    text = env["settings"].read_text(encoding="utf-8")
    assert ('  "adt.mcpServer.accessRestrictions": {\n    "destinations": "OLD_100",\n'
            '    "packages-objectChanges": "$TMP"\n  }') in text
    data = av.read_jsonc(env["settings"])
    assert data["editor.tabSize"] == 4 and data[av.TOKEN_KEY] == TOKEN
    assert av.RESTRICT_ON_KEY not in data and av.EDIT_TOOL_KEY not in data


def test_dump_follows_the_file_indent_unit():
    text = '{\n\t"a": 1\n}\n'
    out = av.edit_jsonc(text, {"k": {"x": 1}})
    assert '\t"k": {\n\t\t"x": 1\n\t}' in out


def test_connect_status_does_not_call_a_logged_off_destination_connected():
    """#1112: 목록에 Z5U_080 이 있어도 로그온이 끊겼으면 「연결됐어요」 라고 하지 않는다."""
    mod = _load_connect("adt_connect_logon")
    listed = av.Probe("ok", ("Z5U_080",))
    st, msg = mod.describe_probe(listed, "Z5U_080", {"Z5U_080": "off"})
    assert st == "action" and "로그온이 끊겼어요" in msg
    st, msg = mod.describe_probe(listed, "Z5U_080", {"Z5U_080": "denied"})
    assert st == "action" and "/harness:adt-connect" in msg
    st, msg = mod.describe_probe(listed, "Z5U_080", {"Z5U_080": "unknown"})
    assert st == "action" and "확인하지 못했어요" in msg
    assert mod.describe_probe(listed, "Z5U_080", {"Z5U_080": "on"})[0] == "ok"
    server = FakeMcp(lambda: TOKEN, search=LOGGED_OFF)
    try:
        assert mod.check_logon(server.url, TOKEN, listed, "Z5U_080") == {"Z5U_080": "off"}
        assert mod.check_logon(server.url, TOKEN, av.Probe("not_listening"), "Z5U_080") == {}
    finally:
        server.close()


# --- 100(커스터마이징) 읽기 전용 연결 (#1117) ---------------------------------------

def test_읽기_전용_항목_destination_은_넣고_패키지는_쓰기_허용_항목에서만_정한다(tmp_path):
    """12/13 결정(안 A): 모든 서버 항목의 destination 을 허용 목록에 넣는다. 읽기 전용 항목의 packages 는 쓰지 않는다."""
    mod = _load_connect("adt_connect_1117")
    (tmp_path / "env").mkdir()
    (tmp_path / "env" / "adt-tiers.yaml").write_text(
        "system: Z5U\nservers:\n"
        "  cust:\n    client: \"100\"\n    writes_allowed: false\n    packages: [ZREAD*]\n"
        "  dev:\n    client: \"080\"\n    writes_allowed: true\n    packages: [ZDEV*]\n"
        "  other:\n    client: \"200\"\n    writes_allowed: false\n    destinations: [Z5U_200_RO]\n"
        "write_tools:\n  - abap_object_create\n", encoding="utf-8")
    values, expected = mod.wanted_settings(tmp_path)
    restrict = values[av.RESTRICT_KEY]
    assert restrict["destinations"] == "Z5U_080,Z5U_080_*,Z5U_100,Z5U_100_*,Z5U_200_RO,Z5U_200_RO_*"
    assert restrict["packages-objectChanges"] == "ZDEV*"  # 읽기 전용 항목의 ZREAD* 는 들어가지 않는다
    assert expected == "Z5U_080"


def test_읽기_전용_항목만_있으면_여전히_멈춘다(tmp_path):
    mod = _load_connect("adt_connect_1117_ro")
    (tmp_path / "env").mkdir()
    (tmp_path / "env" / "adt-tiers.yaml").write_text(
        "system: Z5U\nservers:\n  cust:\n    client: \"100\"\n    writes_allowed: false\n"
        "write_tools:\n  - abap_object_create\n", encoding="utf-8")
    with pytest.raises(mod.Stop) as exc:
        mod.wanted_settings(tmp_path)
    assert "writes_allowed: true" in exc.value.message


def test_session_check_100_로그온은_조용하고_080_만_묻는다(hook_env, monkeypatch):
    """080+100 로그온: 알리지 않는다. 로그온 상태는 080 만 묻는다(100 은 묻지 않는다)."""
    repo, sub, env, tmp = hook_env
    _register(tmp, repo)
    asked = []

    def on(url, token, dest, **k):
        asked.append(dest)
        return "on"

    out = _hook(env, sub, lambda *a, **k: av.Probe("ok", ("Z5U_080", "Z5U_100")), monkeypatch=monkeypatch, logon=on)
    assert "systemMessage" not in out
    assert asked == ["Z5U_080"]


def test_session_check_100_이_없어도_080_이면_조용하다(hook_env, monkeypatch):
    """080 만 로그온: 100 은 쓰는 사람만 로그온하므로 없다고 알리지 않는다."""
    repo, sub, env, tmp = hook_env
    _register(tmp, repo)
    out = _hook(env, sub, lambda *a, **k: av.Probe("ok", ("Z5U_080",)), monkeypatch=monkeypatch)
    assert "systemMessage" not in out
    assert "Z5U_100" not in json.dumps(out, ensure_ascii=False)


def test_session_check_100_만_로그온이면_080_로그온을_요구한다(hook_env, monkeypatch):
    repo, sub, env, tmp = hook_env
    _register(tmp, repo)
    asked = []
    out = _hook(env, sub, lambda *a, **k: av.Probe("ok", ("Z5U_100",)), monkeypatch=monkeypatch,
                logon=lambda url, token, dest, **k: asked.append(dest) or "on")
    assert "Z5U_080" in out["systemMessage"] and "로그온하세요" in out["systemMessage"]
    assert asked == []  # 080 이 목록에 없으니 100 의 로그온 상태는 묻지 않는다


def test_connect_status_100_이_없거나_있어도_080_기준으로_판정한다():
    mod = _load_connect("adt_connect_1117_status")
    assert mod.describe_probe(av.Probe("ok", ("Z5U_080",)), "Z5U_080", {"Z5U_080": "on"})[0] == "ok"
    assert mod.describe_probe(av.Probe("ok", ("Z5U_080", "Z5U_100")), "Z5U_080", {"Z5U_080": "on"})[0] == "ok"
    st, msg = mod.describe_probe(av.Probe("ok", ("Z5U_100",)), "Z5U_080", {})
    assert st == "action" and "Z5U_080" in msg
    assert mod.describe_probe(av.Probe("ok", ()), "Z5U_080", {})[0] == "action"
    server = FakeMcp(lambda: TOKEN)
    try:
        # 로그온 확인은 쓰기 허용 destination(080)만 묻는다
        assert mod.check_logon(server.url, TOKEN, av.Probe("ok", ("Z5U_100", "Z5U_080")), "Z5U_080") == {"Z5U_080": "on"}
    finally:
        server.close()


@pytest.mark.parametrize("tool, tool_input", [
    ("abap_object_edit_file", {"objectIdentifier": {"affFileName": "zcl_x.clas.abap"}, "oldString": "a", "newString": "b"}),
    ("abap_object_create", {"objectType": "CLAS/OC", "objectName": "ZCL_X", "packageName": "ZDEV"}),
    ("abap_object_activate", {"objectIdentifiers": [{"objectName": "ZCL_X"}]}),
])
def test_허용_목록에_넣은_100_도_쓰기는_가드가_막는다(tmp_path, tool, tool_input):
    """#1117: 100 을 VS Code 허용 destination 에 넣어도 하네스 가드(mcp_source_guard.py)가 쓰기를 SAP 에 닿기 전에 막는다."""
    repo = tmp_path / "proj"
    (repo / ".git").mkdir(parents=True)
    (repo / "env").mkdir()
    (repo / "env" / "adt-tiers.yaml").write_text(
        TIERS.replace("  - abap_object_edit_file\n", "  - abap_object_edit_file\n  - abap_object_create\n  - abap_object_activate\n"),
        encoding="utf-8")
    mod = _load_connect("adt_connect_1117_guard")
    values, _ = mod.wanted_settings(repo)
    assert "Z5U_100" in values[av.RESTRICT_KEY]["destinations"].split(",")
    payload = {"hook_event_name": "PreToolUse", "tool_name": f"mcp__adt-vscode__{tool}",
               "tool_input": {"destination": "Z5U_100", **tool_input}, "cwd": str(repo)}
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(repo), "CLAUDE_PLUGIN_ROOT": str(PLUGIN)}
    proc = subprocess.run([sys.executable, str(HOOKS / "mcp_source_guard.py")], input=json.dumps(payload),
                          capture_output=True, text=True, encoding="utf-8", cwd=str(repo), env=env, timeout=60)
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny"
    assert "Z5U_100" in out["permissionDecisionReason"] and "writes_allowed: false" in out["permissionDecisionReason"]


# --- worktree 등록(#1138) --------------------------------------------------------

def _worktree(tmp: Path, name="wt", relative=True) -> tuple[Path, Path]:
    """git 이 만드는 것과 같은 모양의 worktree. (본 저장소, worktree) — 둘 다 resolve 한 경로."""
    main = tmp / "main"
    (main / ".git" / "worktrees" / name).mkdir(parents=True)
    wt = tmp / name
    (wt / "env").mkdir(parents=True)
    (wt / "env" / "adt-tiers.yaml").write_text(TIERS, encoding="utf-8")
    gitdir = main / ".git" / "worktrees" / name
    (wt / ".git").write_text(f"gitdir: {gitdir.as_posix()}\n", encoding="utf-8")
    (gitdir / "commondir").write_text("../..\n" if relative else str(main / ".git") + "\n", encoding="utf-8")
    (gitdir / "gitdir").write_text(str(wt / ".git") + "\n", encoding="utf-8")
    return main.resolve(), wt.resolve()


@pytest.mark.parametrize("relative", [True, False])
def test_main_checkout_follows_worktree_git_file(tmp_path, relative):
    main, wt = _worktree(tmp_path, relative=relative)
    assert av.main_checkout(wt) == main
    assert av.registration_keys(wt) == [main, wt]
    assert av.main_checkout(main) is None and av.registration_keys(main) == [main]


def test_main_checkout_with_a_relative_gitdir(tmp_path):
    main, wt = _worktree(tmp_path)
    (wt / ".git").write_text("gitdir: ../main/.git/worktrees/wt\n", encoding="utf-8")
    assert av.main_checkout(wt) == main


def test_real_git_worktree_is_followed(tmp_path):
    git = __import__("shutil").which("git")
    if not git:
        pytest.skip("git 이 없다")
    main = tmp_path / "real"
    main.mkdir()
    run = lambda *a, cwd=main: subprocess.run([git, *a], cwd=cwd, check=True, capture_output=True)  # noqa: E731
    run("init", "-q")
    run("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "init")
    run("worktree", "add", "-q", str(tmp_path / "real-wt"))
    assert av.main_checkout(tmp_path / "real-wt") == main.resolve()


@pytest.mark.parametrize("shape", ["submodule", "main-gone", "bare", "garbage"])
def test_not_a_followable_worktree_keeps_the_old_lookup(tmp_path, shape):
    main, wt = _worktree(tmp_path)
    gitdir = main / ".git" / "worktrees" / "wt"
    if shape == "submodule":  # .git/modules/<이름> 에는 commondir 가 없다
        (gitdir / "commondir").unlink()
    elif shape == "main-gone":
        __import__("shutil").rmtree(main)
    elif shape == "bare":
        (gitdir / "commondir").write_text(str(tmp_path / "bare.git"), encoding="utf-8")
        (tmp_path / "bare.git").mkdir()
    else:
        (wt / ".git").write_text("뭔가 다른 글", encoding="utf-8")
    assert av.main_checkout(wt) is None
    assert av.registration_keys(wt) == [wt]


def test_find_registration_prefers_the_main_checkout_key(tmp_path, monkeypatch):
    main, wt = _worktree(tmp_path)
    path = tmp_path / "claude.json"
    monkeypatch.setenv("HARNESS_CLAUDE_JSON", str(path))
    entry = lambda t: {"mcpServers": {"adt-vscode": {"type": "http", "url": "u", "headers": {"Authorization": "Bearer " + t}}}}  # noqa: E731
    # Claude Code 가 쓰는 모양(Windows 면 C:/… 슬래시)으로 키를 남긴다
    path.write_text(json.dumps({"projects": {main.as_posix(): entry(TOKEN), str(wt): entry(TOKEN2)}}), encoding="utf-8")
    readable, found, key = av.find_registration(wt)
    assert readable and av.bearer_of(found) == TOKEN and key == main
    # 예전 판이 worktree 키에만 남겼으면 그것을 찾는다
    path.write_text(json.dumps({"projects": {str(wt): entry(TOKEN2)}}), encoding="utf-8")
    readable, found, key = av.find_registration(wt)
    assert av.bearer_of(found) == TOKEN2 and key == wt
    # 아무 데도 없으면 Claude Code 가 새로 남길 곳(본 저장소)
    path.write_text(json.dumps({"projects": {}}), encoding="utf-8")
    assert av.find_registration(wt) == (True, None, main)


def test_session_check_in_a_worktree_finds_the_main_checkout_registration(tmp_path, monkeypatch):
    """12/14 실측: worktree 에서 080 로그온이 끊긴 채 세션이 열렸는데 훅이 등록을 못 찾아 말이 없었다."""
    main, wt = _worktree(tmp_path)
    sub = wt / "src"
    sub.mkdir()
    _register(tmp_path, main)
    env = {"HARNESS_CLAUDE_JSON": str(tmp_path / "claude.json"), "CLAUDE_PLUGIN_DATA": str(tmp_path / "data")}
    out = _hook(env, sub, lambda *a, **k: av.Probe("ok", ("Z5U_080",)), monkeypatch=monkeypatch,
                logon=lambda *a, **k: "off")
    assert "다시 로그온" in out["systemMessage"] and "Z5U_080" in out["systemMessage"]
    # 같은 등록을 mcp_source_guard 의 SAP 소스 읽기(#1110)도 쓴다 — 폴더는 worktree(그 env/adt-tiers.yaml 을 읽는다)
    monkeypatch.setenv("HARNESS_CLAUDE_JSON", env["HARNESS_CLAUDE_JSON"])
    folder, entry = av.registered_entry(sub)
    assert folder == wt and av.bearer_of(entry) == TOKEN


def test_connect_status_undo_in_a_worktree(env, monkeypatch):
    tmp, settings = env["tmp"], env["settings"]
    main, wt = _worktree(tmp)
    monkeypatch.setenv("FAKE_CLAUDE_KEY", str(main))
    stop = threading.Event()
    ext = threading.Thread(target=_extension, args=(settings, env["token"], stop), daemon=True)
    ext.start()
    try:
        rc, out, raw = _run("connect", wt)
        assert rc == 0, raw
        assert any("함께 써요" in s for s in out["steps"])
        assert av.bearer_of(av.registration(main)[1]) == TOKEN
        assert json.loads((tmp / "backup" / "backup.json").read_text(encoding="utf-8"))["projects"] == [str(main)]
        # 다시 실행해도 add 를 또 하지 않는다(예전에는 「already exists」 로 실패했다)
        rc, out, raw = _run("connect", wt)
        assert rc == 0, raw
        assert len([c for c in _calls(tmp) if c[:2] == ["mcp", "add"]]) == 1
        rc, out, raw = _run("status", wt)
        assert rc == 0 and "등록돼 있지 않아요" not in out["message"], raw
    finally:
        stop.set()
        ext.join()
    rc, out, raw = _run("undo", wt)
    assert rc == 0, raw
    assert any("함께 끊겼어요" in s for s in out["steps"])
    assert av.find_registration(wt)[1] is None
    assert not (tmp / "backup" / "backup.json").exists()


def test_add_already_exists_where_we_cannot_see_says_so(env, monkeypatch):
    tmp, settings = env["tmp"], env["settings"]
    main, wt = _worktree(tmp)
    hidden = tmp / "elsewhere"
    monkeypatch.setenv("FAKE_CLAUDE_KEY", str(hidden))
    (tmp / "claude.json").write_text(json.dumps({"projects": {str(hidden): {"mcpServers": {"adt-vscode": {
        "type": "http", "url": "u", "headers": {}}}}}}), encoding="utf-8")
    stop = threading.Event()
    ext = threading.Thread(target=_extension, args=(settings, env["token"], stop), daemon=True)
    ext.start()
    try:
        rc, out, raw = _run("connect", wt)
    finally:
        stop.set()
        ext.join()
    assert rc == 2 and out["status"] == "cannot", raw
    assert "등록 위치를 확인하지 못했어요" in out["message"] and "already exists" not in out["message"]


# --- VS Code 재시작 안내(#1139) -----------------------------------------------------

def test_session_check_tells_how_to_reconnect_after_turning_vscode_on(hook_env, monkeypatch):
    """세션을 열 때 VS Code 가 꺼져 있었으면, 켠 뒤에도 이 세션의 연결은 끊긴 채다 — 다시 연결하는 법을 함께 알린다."""
    repo, sub, env, tmp = hook_env
    _register(tmp, repo)
    out = _hook(env, sub, lambda *a, **k: av.Probe("not_listening"), monkeypatch=monkeypatch)
    assert "/mcp" in out["systemMessage"] and "다시 연결하기" in out["systemMessage"]


def test_session_check_reminds_claude_to_ask_for_reconnect_on_refused(hook_env, monkeypatch):
    """세션 도중 VS Code 를 다시 켜 끊긴 것은 시작 확인으로 못 잡는다 — 정상일 때도 Claude 에게 그때 할 말을 준다."""
    repo, sub, env, tmp = hook_env
    _register(tmp, repo)
    out = _hook(env, sub, lambda *a, **k: av.Probe("ok", ("Z5U_080",)), monkeypatch=monkeypatch)
    ctx = out["hookSpecificOutput"]["additionalContext"]
    assert "ECONNREFUSED" in ctx and "/mcp" in ctx and "다시 연결하기" in ctx and "sap-handoff.md" in ctx


def test_logged_off_mentions_restarting_vscode_after_first_install(hook_env, monkeypatch):
    """12/14 실측: 확장 설치 직후에는 화면에 로그온돼 보여도 PROJECT_NOT_LOGGED_ON — VS Code 를 껐다 켜야 풀렸다."""
    repo, sub, env, tmp = hook_env
    _register(tmp, repo)
    out = _hook(env, sub, lambda *a, **k: av.Probe("ok", ("Z5U_080",)), monkeypatch=monkeypatch, logon=lambda *a, **k: "off")
    assert "껐다 켠" in out["systemMessage"]
    mod = _load_connect("adt_connect_1139")
    st, msg = mod.describe_probe(av.Probe("ok", ("Z5U_080",)), "Z5U_080", {"Z5U_080": "off"})
    assert st == "action" and mod.NEW_EXTENSION in msg
    st, msg = mod.describe_probe(av.Probe("not_listening"), "Z5U_080")
    assert mod.NEW_EXTENSION in msg
