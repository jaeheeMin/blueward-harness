"""세션을 콘솔 목록에서 지우기(2026-12-01 사용자 결정, 세션 지우기 시안 C) 시험.

- 서버 API: DELETE /api/sessions/{id} · POST /api/sessions/{id}/restore · POST /api/sessions/remove
  일하는 중 · 답 기다림이면 409(이유 「멈춘 뒤 지울 수 있어요」), 되돌리면 같은 자리 · 같은 데이터, sessions.json 에 남는다.
  지운 세션에 훅 이벤트가 다시 오면 되살아난다(실제로 다시 움직인 세션).
- 데모 콘솔 실측(Cozy Office): 줄에 마우스를 올리면 오른쪽 위에 지우기 아이콘 버튼, 오른쪽 클릭 메뉴,
  지우면 아래 상태 알림 「되돌리기」 로 돌아옴, 「정리」 고르기 모드 + 확인 대화상자.
"""
from __future__ import annotations

import json
import os
import socket
import time

import pytest

from checker.tests.test_web_console import Console, perm_body, wait_for  # noqa: F401
from store import REMOVE_BLOCKED, Store  # noqa: E402  (test_web_console 이 console 폴더를 sys.path 에 넣는다)


# ---------------------------------------------------------------- 서버 API
@pytest.fixture
def con(tmp_path, monkeypatch):
    c = Console(tmp_path, monkeypatch)
    c.login()
    conn, _ = c.connect_browser()
    yield c
    conn.close()
    c.close()


def _ended(c, sid):
    c.event(sid, "SessionStart")
    c.event(sid, "UserPromptSubmit", prompt=f"{sid} 작업")
    c.hook("stop", {"session_id": sid, "cwd": str(c.work), "hook_event_name": "Stop", "last_assistant_message": "끝"})
    c.event(sid, "SessionEnd")


def _ids(c):
    return [s["id"] for s in c.call("GET", "/api/sessions")[1]]


def test_remove_then_restore_keeps_position_and_data(con):
    for sid in ("a", "b", "c"):
        _ended(con, sid)
    before = list(con.app.store.sessions)
    snap = json.dumps(con.app.store.get("b"), sort_keys=True, default=str)
    st, body, _ = con.call("DELETE", "/api/sessions/b", {})
    assert st == 200 and body["ok"] and body["id"] == "b" and body["title"]
    assert "b" not in _ids(con)
    assert con.call("GET", "/api/sessions/b")[0] == 404
    st, body, _ = con.call("POST", "/api/sessions/b/restore", {})
    assert st == 200 and body["id"] == "b"
    assert list(con.app.store.sessions) == before, "같은 자리로 돌아와야 함"
    assert json.dumps(con.app.store.get("b"), sort_keys=True, default=str) == snap, "데이터가 그대로여야 함"
    assert con.call("POST", "/api/sessions/b/restore", {})[0] == 200, "두 번 눌러도 그대로(한 벌만)"
    assert list(con.app.store.sessions) == before
    assert con.call("POST", "/api/sessions/zz/restore", {})[0] == 404


def test_remove_unknown_is_404(con):
    assert con.call("DELETE", "/api/sessions/nope", {})[0] == 404


def test_remove_running_session_is_409(con):
    con.event("r1", "UserPromptSubmit", prompt="일하는 중")
    st, body, _ = con.call("DELETE", "/api/sessions/r1", {})
    assert st == 409 and body["error"] == REMOVE_BLOCKED
    model = con.call("GET", "/api/sessions/r1")[1]
    assert model["removeBlockedReason"] == REMOVE_BLOCKED
    assert "r1" in _ids(con)


def test_remove_waiting_session_is_409(con):
    _ended(con, "w1")
    h = con.hook_async("permission", perm_body("w1"))
    req = wait_for(lambda: (con.pending("w1") or [None])[0])
    st, body, _ = con.call("DELETE", "/api/sessions/w1", {})
    assert st == 409 and body["error"] == REMOVE_BLOCKED
    con.call("POST", f"/api/requests/{req.rid}/answer", {"decision": "allow"})
    h["t"].join(5)


def test_idle_session_is_removable(con):
    _ended(con, "i1")
    assert con.call("GET", "/api/sessions/i1")[1]["removeBlockedReason"] == ""


def test_bulk_remove_splits_removed_and_blocked(con):
    _ended(con, "e1")
    _ended(con, "e2")
    con.event("r2", "UserPromptSubmit", prompt="도는 중")
    st, body, _ = con.call("POST", "/api/sessions/remove", {"ids": ["e1", "e2", "r2", "nope"]})
    assert st == 200
    assert body["removed"] == ["e1", "e2"]
    assert {b["id"]: b["reason"] for b in body["blocked"]} == {"r2": REMOVE_BLOCKED, "nope": "없는 세션이에요."}
    assert set(_ids(con)) == {"r2"}
    assert con.call("POST", "/api/sessions/remove", {"ids": []})[0] == 400


def test_removed_session_persists_and_restores_after_restart(tmp_path):
    clock = [1000.0]
    st = Store(tmp_path, clock=lambda: clock[0])
    for sid in ("x", "y"):
        st.ensure(sid, "/w")
        st.sessions[sid]["ended"] = True
    removed, why = st.remove("x")
    assert removed and not why
    st.flush()
    data = json.loads((tmp_path / "sessions.json").read_text(encoding="utf-8"))
    assert [s["id"] for s in data["sessions"]] == ["y"]
    assert [e["session"]["id"] for e in data["removed"]] == ["x"]
    st2 = Store(tmp_path, clock=lambda: clock[0] + 5)
    assert "x" not in st2.sessions
    assert st2.restore("x") is not None
    assert list(st2.sessions) == ["x", "y"]


def test_removed_session_expires_after_keep_window(tmp_path):
    from store import REMOVED_KEEP_SECONDS
    clock = [1000.0]
    st = Store(tmp_path, clock=lambda: clock[0])
    st.ensure("x", "/w")
    st.remove("x")
    st.flush()
    st2 = Store(tmp_path, clock=lambda: clock[0] + REMOVED_KEEP_SECONDS + 1)
    assert st2.restore("x") is None


def test_hook_event_brings_removed_session_back(con):
    _ended(con, "h1")
    chat_len = len(con.app.store.get("h1")["chat"])
    assert con.call("DELETE", "/api/sessions/h1", {})[0] == 200
    con.event("h1", "SessionStart")  # 지운 뒤 같은 세션이 다시 움직였다: 실제 활동이라 대화까지 그대로 돌아온다
    s = con.app.store.get("h1")
    assert s is not None and len(s["chat"]) >= chat_len and "h1" not in con.app.store.removed
    assert "h1" in _ids(con)


def test_remove_does_not_touch_files(con, tmp_path):
    """지우기는 콘솔 목록에서만 뺀다. 작업 폴더 · 대화 기록 파일은 그대로다."""
    tr = tmp_path / "transcript.jsonl"
    tr.write_text("{}\n", encoding="utf-8")
    (con.work / "keep.txt").write_text("x", encoding="utf-8")
    _ended(con, "f1")
    con.event("f1", "Notification", message="x", transcript_path=str(tr))
    assert con.call("DELETE", "/api/sessions/f1", {})[0] == 200
    assert tr.exists() and (con.work / "keep.txt").exists()


# ---------------------------------------------------------------- 데모 콘솔 실측
def _ci() -> bool:
    return os.environ.get("CI", "").lower() not in ("", "0", "false", "no")


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    from checker.tests.console_mockup.cdp import Browser, find_browser
    from checker.tests.console_mockup.fake_console.demo import api_call, start_demo

    exe = find_browser()
    if not exe:
        msg = "검사 못 함: 헤드리스 브라우저가 없어 세션 지우기 실측을 건너뜀(통과 아님)"
        if _ci():
            pytest.fail(msg)
        pytest.skip(msg)
    port = _free_port()
    url, stop = start_demo(port, tmp_path_factory.mktemp("demo_remove"))
    try:
        base = f"http://127.0.0.1:{port}"
        status, _, resp = api_call(port, "GET", url.split(base, 1)[1])
        assert status == 302
        cookie = resp.getheader("Set-Cookie").split(";")[0].split("=", 1)[1]
        # 끝난 세션 셋을 더한다(데모 데이터에는 끝난 세션이 없다). 보는 프로젝트(public-cloud) 폴더에 둬야 목록에 보인다
        work = api_call(port, "GET", "/api/sessions/d1?chat=0", cookie=cookie)[1]["cwd"]
        for sid, title in (("z1", "끝난 일 하나"), ("z2", "끝난 일 둘"), ("z3", "끝난 일 셋")):
            for name, extra in (("SessionStart", {}), ("UserPromptSubmit", {"prompt": title})):
                api_call(port, "POST", "/hooks/event", dict({"session_id": sid, "cwd": str(work), "hook_event_name": name}, **extra))
            api_call(port, "POST", "/hooks/stop", {"session_id": sid, "cwd": str(work), "hook_event_name": "Stop", "last_assistant_message": "끝"})
            api_call(port, "POST", "/hooks/event", {"session_id": sid, "cwd": str(work), "hook_event_name": "SessionEnd"})
        br = Browser(exe).__enter__()
        try:
            br.set_cookie("harness_console", cookie, base)
            br.set_viewport(1440, 900)
            br.goto(base + "/")
            br.evaluate("localStorage.setItem('bh-theme','post')")
            yield {"br": br, "base": base, "port": port, "cookie": cookie}
        finally:
            br.__exit__(None, None, None)
    finally:
        stop()


def _open(demo, path, *, mode="light"):
    br = demo["br"]
    br.set_viewport(1440, 1000)
    br.evaluate(f"localStorage.setItem('bh-theme','post');localStorage.setItem('bh-mode','{mode}');localStorage.setItem('bh-side','0');localStorage.removeItem('bh-list-w');")
    br.goto(demo["base"] + path)
    time.sleep(1.8)


def _js(br, script):
    return br.evaluate("(function(){" + script + "})()")


def _wait_js(br, script, timeout=6.0):
    end = time.time() + timeout
    while time.time() < end:
        v = _js(br, script)
        if v:
            return v
        time.sleep(0.1)
    return _js(br, script)


def _row_rect(br, sid):
    return _js(br, f"""var w=document.querySelector('.po-slist [data-sid="{sid}"]');if(!w)return null;
      var b=w.getBoundingClientRect();return {{l:b.left,r:b.right,t:b.top,b:b.bottom}};""")


def _restore_all(demo):
    from checker.tests.console_mockup.fake_console.demo import api_call
    for sid in ("z1", "z2", "z3"):
        api_call(demo["port"], "POST", f"/api/sessions/{sid}/restore", {}, cookie=demo["cookie"])


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_trash_button_shows_on_hover_at_row_top_right(demo, mode):
    br = demo["br"]
    _open(demo, "/s/z1", mode=mode)
    r = _wait_js(br, "return !!document.querySelector('.po-slist [data-sid=\"z1\"]')")
    assert r, "세션 목록에 z1 줄이 있어야 함"
    hidden = _js(br, "var b=document.querySelector('.po-slist [data-sid=\"z2\"] .po-srm');return b?getComputedStyle(b).visibility:'none';")
    assert hidden == "hidden", "올리기 전에는 안 보임"
    rect = _row_rect(br, "z2")
    br.call("Input.dispatchMouseEvent", type="mouseMoved", x=(rect["l"] + rect["r"]) / 2, y=(rect["t"] + rect["b"]) / 2)
    time.sleep(0.3)
    m = _js(br, """var w=document.querySelector('.po-slist [data-sid="z2"]'),b=w.querySelector('.po-srm'),a=w.querySelector('a.srow');
      var wr=a.getBoundingClientRect(),br=b.getBoundingClientRect(),cs=getComputedStyle(b);
      return {vis:cs.visibility,label:b.getAttribute('aria-label'),title:b.getAttribute('title'),w:br.width,h:br.height,
        dr:wr.right-br.right,dt:br.top-wr.top,ui:b.getAttribute('data-ui'),dis:b.disabled};""")
    assert m["vis"] == "visible"
    assert m["label"] == "목록에서 지우기" and m["title"] == "목록에서 지우기"
    assert m["ui"] == "icon-button" and round(m["w"]) == 32 and round(m["h"]) == 32
    assert 0 <= m["dr"] <= 12 and 0 <= m["dt"] <= 12, f"줄 오른쪽 위에 있어야 함: {m}"
    assert not m["dis"]
    br.call("Input.dispatchMouseEvent", type="mouseMoved", x=5, y=5)


def test_running_session_trash_is_disabled_with_reason(demo):
    br = demo["br"]
    _open(demo, "/s/z1")
    m = _wait_js(br, """var w=document.querySelector('.po-slist [data-remove-blocked]');if(!w)return null;
      var b=w.querySelector('.po-srm');return {dis:b.disabled,title:b.getAttribute('title')};""")
    assert m, "일하는 중인 데모 세션 줄이 있어야 함"
    assert m["dis"] is True and m["title"] == "멈춘 뒤 지울 수 있어요"


def test_context_menu_on_right_click(demo):
    br = demo["br"]
    _open(demo, "/s/z1")
    rect = _row_rect(br, "z3")
    x, y = (rect["l"] + rect["r"]) / 2, (rect["t"] + rect["b"]) / 2
    br.call("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y)
    br.call("Input.dispatchMouseEvent", type="mousePressed", x=x, y=y, button="right", clickCount=1)
    br.call("Input.dispatchMouseEvent", type="mouseReleased", x=x, y=y, button="right", clickCount=1)
    time.sleep(0.3)
    m = _js(br, """var m=document.querySelector('.po-smenu');if(!m||m.hidden)return null;
      var it=[].slice.call(m.querySelectorAll('[role="menuitem"]'));
      return {role:m.getAttribute('role'),texts:it.map(function(e){return e.textContent.trim();}),
        last:it[it.length-1].getAttribute('data-color-role'),focus:document.activeElement===it[0],cls:m.className};""")
    assert m, "오른쪽 클릭 메뉴가 떠야 함"
    assert m["role"] == "menu"
    assert m["texts"] == ["세션 열기", "목록에서 지우기"]
    assert m["last"] == "danger"
    assert "ptop-combo-list" in m["cls"], "고르기 칸 목록과 같은 모양"
    br.evaluate("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))")
    time.sleep(0.2)
    assert _js(br, "var m=document.querySelector('.po-smenu');return !m||m.hidden;")


def test_remove_shows_toast_and_undo_restores(demo):
    br = demo["br"]
    try:
        _open(demo, "/s/z1")
        before = _js(br, "return [].slice.call(document.querySelectorAll('.po-slist [data-sid]')).map(function(e){return e.getAttribute('data-sid');});")
        assert "z2" in before
        _js(br, "document.querySelector('.po-slist [data-sid=\"z2\"] .po-srm').click();")
        t = _wait_js(br, """var t=document.querySelector('.po-toast');if(!t||t.hidden)return null;
          var b=t.querySelector('button');return {text:t.textContent,btn:b&&b.textContent.trim(),role:t.getAttribute('role'),
          gone:!document.querySelector('.po-slist [data-sid="z2"]'),bottom:window.innerHeight-t.getBoundingClientRect().bottom};""")
        assert t, "지운 뒤 상태 알림이 떠야 함"
        assert t["gone"], "줄이 바로 빠져야 함"
        assert "을 지웠어요" in t["text"] and "끝난 일 둘" in t["text"]
        assert t["btn"] == "되돌리기"
        assert t["role"] == "status"
        assert 0 <= t["bottom"] <= 48, "화면 아래에 떠야 함"
        _js(br, "document.querySelector('.po-toast button').click();")
        after = _wait_js(br, """var l=[].slice.call(document.querySelectorAll('.po-slist [data-sid]')).map(function(e){return e.getAttribute('data-sid');});
          return l.indexOf('z2')>=0?l:null;""")
        assert after == before, "같은 자리로 돌아와야 함"
        # 지금 보는 세션을 지우면 홈으로 간다
        _js(br, "document.querySelector('.po-slist [data-sid=\"z1\"] .po-srm').click();")
        assert _wait_js(br, "return location.pathname==='/';"), "보던 세션을 지우면 홈으로"
    finally:
        _restore_all(demo)


def test_delete_key_on_focused_row_removes(demo):
    br = demo["br"]
    try:
        _open(demo, "/s/z1")
        _js(br, "document.querySelector('.po-slist [data-sid=\"z3\"] a.srow').focus();")
        br.call("Input.dispatchKeyEvent", type="rawKeyDown", key="Delete", code="Delete", windowsVirtualKeyCode=46)
        br.call("Input.dispatchKeyEvent", type="keyUp", key="Delete", code="Delete", windowsVirtualKeyCode=46)
        assert _wait_js(br, "return !document.querySelector('.po-slist [data-sid=\"z3\"]') && !!document.querySelector('.po-toast:not([hidden])');")
    finally:
        _restore_all(demo)


def test_tidy_mode_checkboxes_and_confirm_dialog(demo):
    br = demo["br"]
    try:
        _open(demo, "/s/z1")
        assert _js(br, "return !document.querySelector('.po-ftabs .po-tidy');"), "걸러보기 줄에는 정리 버튼이 없음"
        m = _js(br, """var b=document.querySelector('.po-slist .po-tidyfoot .po-tidy');if(!b)return null;
          var f=document.querySelector('.po-slist .nav-foot'),l=document.querySelector('.po-slist .nav-list');
          return {text:b.textContent.trim(),variant:b.getAttribute('data-variant'),h:b.getBoundingClientRect().height,
            aboveFoot:b.getBoundingClientRect().bottom<=f.getBoundingClientRect().top,belowList:b.getBoundingClientRect().top>=l.getBoundingClientRect().bottom};""")
        assert m and m["text"] == "끝난 세션 정리" and m["variant"] == "secondary" and round(m["h"]) == 32
        assert m["aboveFoot"] and m["belowList"], "목록 끝, 「+ 새 작업」 바로 위"
        rects = "return [].slice.call(document.querySelectorAll('.po-slist .po-srw > a.srow')).map(function(a){var r=a.getBoundingClientRect();return [a.parentNode.getAttribute('data-sid'),Math.round(r.left),Math.round(r.width)];});"
        before = _js(br, rects)
        _js(br, "document.querySelector('.po-slist .po-tidy').click();")
        s = _wait_js(br, """var c=[].slice.call(document.querySelectorAll('.po-slist .po-spick input[type=checkbox]'));if(!c.length)return null;
          return {ids:c.map(function(e){return e.closest('[data-sid]').getAttribute('data-sid');}),trash:document.querySelectorAll('.po-slist .po-srm').length};""")
        assert s, "정리 모드에 체크 칸이 생겨야 함"
        assert set(s["ids"]) == {"z1", "z2", "z3"}, "끝난 세션에만 체크 칸"
        assert s["trash"] == 0, "정리 모드에서는 휴지통을 숨김"
        assert _js(br, rects) == before, "정리 모드에서도 줄 배치가 그대로"
        c = _js(br, """var w=document.querySelector('.po-slist [data-sid="z2"]'),a=w.querySelector('a.srow'),i=w.querySelector('input');
          var ar=a.getBoundingClientRect(),ir=i.getBoundingClientRect(),cs=getComputedStyle(i);
          return {w:ir.width,h:ir.height,app:cs.appearance,cx:ar.right-(ir.left+ir.right)/2,cy:(ir.top+ir.bottom)/2-ar.top,bg:cs.backgroundColor};""")
        assert round(c["w"]) == 20 and round(c["h"]) == 20 and c["app"] == "none", c
        assert abs(c["cx"] - 20) <= 1 and abs(c["cy"] - 20) <= 1, f"휴지통 자리(오른쪽 위 32px 칸 가운데): {c}"
        _js(br, """['z2','z3'].forEach(function(id){document.querySelector('.po-slist [data-sid="'+id+'"] input[type=checkbox]').click();});""")
        k = _js(br, """var i=document.querySelector('.po-slist [data-sid="z2"] input'),cs=getComputedStyle(i),mk=i.nextElementSibling;
          return {checked:i.checked,bg:cs.backgroundColor,mark:getComputedStyle(mk).visibility};""")
        assert k["checked"] and k["mark"] == "visible" and k["bg"] != c["bg"]
        bar = _wait_js(br, """var b=document.querySelector('.po-tidybar');if(!b||b.textContent.indexOf('2개 골랐어요')<0)return null;
          var d=b.querySelector('[data-variant="danger"]'),f=document.querySelector('.po-slist .nav-foot');
          return {text:b.textContent,btn:d&&d.textContent.trim(),aboveFoot:b.getBoundingClientRect().bottom<=f.getBoundingClientRect().top};""")
        assert bar and "끝난 세션 2개 골랐어요" in bar["text"] and bar["btn"] == "2개 지우기" and bar["aboveFoot"]
        _js(br, "document.querySelector('.po-tidybar [data-variant=\"danger\"]').click();")
        d = _wait_js(br, """var d=document.querySelector('[role=dialog][aria-modal=true]');if(!d)return null;
          var bs=[].slice.call(d.querySelectorAll('.ui-btn-group button'));
          return {focus:document.activeElement===d.querySelector('h2'),
            close:!!d.querySelector('[data-ui=icon-button][aria-label="닫기"]'),
            btns:bs.map(function(b){return [b.textContent.trim(),b.getAttribute('data-variant')];})};""")
        assert d, "확인 대화상자가 떠야 함"
        assert d["focus"] and d["close"]
        assert d["btns"] == [["취소하기", "secondary"], ["지우기", "danger"]]
        _js(br, "var bs=document.querySelectorAll('[role=dialog] .ui-btn-group button');bs[bs.length-1].click();")
        left = _wait_js(br, """var l=[].slice.call(document.querySelectorAll('.po-slist [data-sid]')).map(function(e){return e.getAttribute('data-sid');});
          return (l.indexOf('z2')<0&&l.indexOf('z3')<0)?l:null;""")
        assert left and "z1" in left
        # 서버의 'removed' 이벤트(SSE)가 지우기 요청의 응답보다 먼저 와 목록만 먼저 바뀔 수 있다. 정리 모드는 응답을 받아야
        # 끝나므로 곧바로 한 번 보지 않고 끝날 때까지 기다린다(#1112 PR 의 Windows CI 에서 응답이 늦어 실패).
        assert _wait_js(br, "return (!document.querySelector('.po-tidybar') && !document.querySelector('.po-slist .po-spick')) || null;"), "지운 뒤 정리 모드가 끝남"
    finally:
        _restore_all(demo)


def test_tidy_button_hidden_without_ended_sessions(demo):
    br = demo["br"]
    _open(demo, "/s/z1")
    _js(br, "var t=document.querySelector('[data-pf=\"run\"]');t.click();")
    assert _wait_js(br, "return document.querySelector('[data-pf=\"run\"]').getAttribute('aria-selected')==='true';")
    time.sleep(0.3)
    assert _js(br, "return !document.querySelector('.po-slist .po-tidy');"), "거른 목록에 끝난 세션이 없으면 정리 버튼도 없음"
    _js(br, "document.querySelector('[data-pf=\"all\"]').click();")
