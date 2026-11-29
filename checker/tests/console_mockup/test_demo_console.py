"""R21 데모 콘솔: 사람이 여는 명령이 띄우는 서버에 다섯 메뉴의 데이터가 실제로 있는지 시험한다.

데모 데이터는 demo.start_demo 가 만드는 것을 그대로 쓴다(시험용으로 따로 만들지 않는다).
"""
from __future__ import annotations

import socket
import time
import urllib.parse

from checker.tests.console_mockup.fake_console.demo import PROTECTED_PORTS, api_call, start_demo


def _free_port() -> int:
    while True:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        if port not in PROTECTED_PORTS:
            return port


def _login(port: int, url: str) -> str:
    """일회용 로그인 주소를 한 번 눌러 쿠키를 받는다(사람이 브라우저로 여는 것과 같은 길)."""
    status, _, resp = api_call(port, "GET", url.split(f"127.0.0.1:{port}", 1)[1])
    assert status == 302, f"로그인 주소가 쿠키를 주지 않았어요: {status}"
    return resp.getheader("Set-Cookie").split(";")[0].split("=", 1)[1]


def _pipeline_items(port: int, cookie: str, cwds: list[str], timeout: float = 60):
    end = time.time() + timeout
    while time.time() < end:
        for cwd in cwds:
            status, data, _ = api_call(port, "GET", "/api/pipeline?cwd=" + urllib.parse.quote(cwd), cookie=cookie)
            if status == 200 and isinstance(data, dict) and not data.get("loading") and data.get("state") == "yes" and data.get("items"):
                return data
        time.sleep(0.5)
    return None


def test_demo_console_has_data_in_all_five_menus(tmp_path):
    port = _free_port()
    url, stop = start_demo(port, tmp_path / "demo")
    try:
        assert url.startswith(f"http://127.0.0.1:{port}/auth?t="), url
        cookie = _login(port, url)

        status, sessions, _ = api_call(port, "GET", "/api/sessions", cookie=cookie)
        assert status == 200 and isinstance(sessions, list) and len(sessions) >= 5, sessions
        sid = sessions[0]["id"]

        for path in ("/", "/pipeline", "/docs", "/troubles", f"/s/{sid}"):
            status, body, _ = api_call(port, "GET", path)
            assert status == 200, f"{path} -> {status}"
            assert isinstance(body, str) and "id=\"root\"" in body, path  # SPA 껍데기(index.html)

        # 세션 줄에 섞여야 하는 컨텍스트: 31% · 85% · 93% · 토큰 수만 · 모름
        pct = {s["context"]["pct"] for s in sessions if (s.get("context") or {}).get("pct") is not None}
        assert {31, 85, 93} <= pct, pct
        assert any((s.get("context") or {}).get("tokens") and (s["context"]["pct"] is None) for s in sessions), "토큰 수만 아는 세션이 없다"
        assert any(not (s.get("context") or {}).get("tokens") for s in sessions), "기억을 모르는 세션이 없다"

        # 파이프라인: 세션 작업 폴더(같은 저장소 worktree 포함) 중 한 곳은 요구사항 항목이 있어야 한다
        cwds = list(dict.fromkeys(s["cwd"] for s in sessions if s.get("cwd")))
        data = _pipeline_items(port, cookie, cwds)
        assert data is not None, "파이프라인 데이터가 비었다"
        assert len(data["items"]) >= 1

        # 팀 기록: gh 흉내가 돌려준 기록이 목록에 있다
        status, trouble, _ = api_call(port, "GET", "/api/trouble", cookie=cookie)
        assert status == 200 and (trouble.get("matched") or 0) >= 1, trouble

        # 고쳐야 할 내 PR: 내가 올린 열린 PR 중 검사가 실패한 것이 하나 이상
        status, last, _ = api_call(port, "GET", "/api/folders/last", cookie=cookie)
        assert status == 200 and last.get("path")
        status, mine, _ = api_call(port, "GET", "/api/my-prs?cwd=" + urllib.parse.quote(last["path"]), cookie=cookie)
        assert status == 200 and mine.get("state") == "ok", mine
        assert any(p.get("checks") == "fail" for p in mine.get("items") or []), mine

        # 산출물: 고객 양식으로 뽑은 파일(xlsx)이 한 세션에 있다
        found = []
        for s in sessions:
            status, files, _ = api_call(port, "GET", f"/api/sessions/{s['id']}/files?cache=1", cookie=cookie)
            found += [f["path"] for f in (files or {}).get("files") or [] if str(f.get("path", "")).lower().endswith(".xlsx")]
        assert found, "산출물(xlsx)이 없다"
    finally:
        stop()
