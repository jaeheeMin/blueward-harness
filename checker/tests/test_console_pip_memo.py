"""작은 창(Document PiP) 말풍선 회귀 시험(2026-12-02 사용자 지적: "다시는 어긋나면 안돼").

데모 콘솔(Cozy Office 오늘 화면)을 헤드리스 브라우저로 열고, 「작은 창 열기」 를 CDP 마우스 입력(사용자 제스처로 쳐 준다)으로
눌러 실제 PiP 창을 띄운 뒤 그 창 문서 안 말풍선을 잰다. 잘못됐던 모양: 머리 줄이 세 줄로 접히고 40px 버튼이 커서
말풍선이 창 아래로 넘치거나 도구 줄을 덮었다.
브라우저가 없으면 '검사 못 함' 으로 건너뛴다(CI 에서는 실패).
"""
from __future__ import annotations

import os
import socket
import time

import pytest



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
        msg = "검사 못 함: 헤드리스 브라우저가 없어 작은 창 말풍선 실측을 건너뜀(통과 아님)"
        if _ci():
            pytest.fail(msg)
        pytest.skip(msg)
    port = _free_port()
    url, stop = start_demo(port, tmp_path_factory.mktemp("demo_pip"))
    try:
        base = f"http://127.0.0.1:{port}"
        status, _, resp = api_call(port, "GET", url.split(base, 1)[1])
        assert status == 302
        cookie = resp.getheader("Set-Cookie").split(";")[0].split("=", 1)[1]
        br = Browser(exe).__enter__()
        try:
            br.set_cookie("harness_console", cookie, base)
            br.set_viewport(1440, 900)
            br.goto(base + "/")
            yield {"br": br, "base": base}
        finally:
            br.__exit__(None, None, None)
    finally:
        stop()


def _open_pip(demo, mode):
    br = demo["br"]
    br.evaluate("try{documentPictureInPicture.window&&documentPictureInPicture.window.close()}catch(e){}")
    br.evaluate(f"localStorage.setItem('bh-theme','post');localStorage.setItem('bh-mode','{mode}')")
    br.goto(demo["base"] + "/")
    time.sleep(3)
    r = br.evaluate("""(function(){var b=[].find.call(document.querySelectorAll('button'),function(b){return (b.getAttribute('aria-label')||b.title||b.textContent).indexOf('작은 창 열기')>=0;});
      if(!b) return null; b.scrollIntoView({block:'center'}); var x=b.getBoundingClientRect(); return {x:x.left+x.width/2,y:x.top+x.height/2};})()""")
    assert r, "「작은 창 열기」 버튼이 없음"
    for t in ("mousePressed", "mouseReleased"):
        br.call("Input.dispatchMouseEvent", type=t, x=r["x"], y=r["y"], button="left", clickCount=1)
    end = time.time() + 8
    while time.time() < end:
        if br.evaluate("!!(window.documentPictureInPicture&&documentPictureInPicture.window&&documentPictureInPicture.window.document.querySelector('.po-memo.is-pip:not([hidden])'))"):
            return
        time.sleep(0.2)
    msg = "검사 못 함: 작은 창이 열리지 않거나 말풍선이 뜨지 않음(통과 아님)"
    if br.evaluate("!(window.documentPictureInPicture&&documentPictureInPicture.window)") and not _ci():
        pytest.skip(msg)
    pytest.fail(msg)


MEASURE = """(function(){
  var w=documentPictureInPicture.window, d=w.document, m=d.querySelector('.po-memo.is-pip');
  var R=function(e){var r=e.getBoundingClientRect();return {l:r.left,t:r.top,r:r.right,b:r.bottom,w:r.width,h:r.height};};
  var vis=function(e){var s=w.getComputedStyle(e);return s.display!=='none'&&s.visibility!=='hidden'&&e.getBoundingClientRect().width>0;};
  var kind=m.querySelector('.po-memo-kind'), ks=kind&&w.getComputedStyle(kind);
  var acts=[].filter.call(m.querySelectorAll('.po-memo-acts [data-ui="button"]'),vis).map(R);
  var next=[].filter.call(m.querySelectorAll('.po-memo-next'),vis).length;
  var tools=[].filter.call(d.querySelectorAll('button'),function(b){return !m.contains(b)&&vis(b);}).map(R);
  return {win:{w:w.innerWidth,h:w.innerHeight}, memo:R(m), kindH:kind&&kind.getBoundingClientRect().height, kindLh:ks&&parseFloat(ks.lineHeight),
    kindTitle:kind&&kind.title, kindText:kind&&kind.textContent, acts:acts, next:next, tools:tools};
})()"""


def _overlap(a, b):
    return min(a["r"], b["r"]) - max(a["l"], b["l"]) > 0.5 and min(a["b"], b["b"]) - max(a["t"], b["t"]) > 0.5


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_pip_memo_fits_small_window(demo, mode):  # 창 크기는 브라우저가 정한 기본(헤드리스 525×228). resizeTo 는 제스처가 없어 막힌다
    br = demo["br"]
    _open_pip(demo, mode)
    time.sleep(0.8)
    m = br.evaluate(MEASURE)
    memo, win = m["memo"], m["win"]
    assert m["kindH"] <= m["kindLh"] + 1, f"머리 줄이 한 줄을 넘음({m['kindH']}px, 줄높이 {m['kindLh']}px): {m['kindText']}"
    assert m["kindTitle"] == m["kindText"], "잘린 머리 줄 전체를 title 로 보여야 함"
    assert m["next"] == 0, "작은 창에서는 「다음 일 보기」 대신 도구 줄 1/3 로 넘긴다"
    assert m["acts"], "말풍선 버튼이 없음"
    assert all(abs(a["h"] - 32) <= 0.5 for a in m["acts"]), f"작은 창 말풍선 버튼은 sm(32): {[a['h'] for a in m['acts']]}"
    assert memo["l"] >= 0 and memo["t"] >= 0 and memo["r"] <= win["w"] + 0.5 and memo["b"] <= win["h"] + 0.5, f"말풍선이 창 밖으로 나감: {memo} / {win}"
    hit = [t for t in m["tools"] if _overlap(memo, t)]
    assert not hit, f"말풍선이 창의 도구 버튼을 덮음: {hit}"


CLICK_PERSON = """(function(){
  var w=documentPictureInPicture.window, d=w.document, p=d.querySelector('svg [data-id]');
  if(!p) return null;
  var id=p.getAttribute('data-id'), r=p.getBoundingClientRect(), o={bubbles:true,cancelable:true,pointerId:7,button:0,isPrimary:true,clientX:r.left+r.width/2,clientY:r.top+r.height/2};
  p.dispatchEvent(new w.PointerEvent('pointerdown',o)); p.dispatchEvent(new w.PointerEvent('pointerup',o));
  return id;
})()"""


def test_pip_person_click_after_leaving_home_opens_session(demo):
    """홈을 떠나도 작은 창의 장면은 남는다. 그때 사람을 누르면 그 세션으로 간다(전에는 홈 메모가 사라져 아무 일도 없었다)."""
    br = demo["br"]
    _open_pip(demo, "light")
    time.sleep(0.5)
    br.evaluate("history.pushState(null,'','/docs');dispatchEvent(new PopStateEvent('popstate'))")
    time.sleep(0.8)
    assert br.evaluate("location.pathname") == "/docs"
    assert br.evaluate("!!(documentPictureInPicture.window&&!documentPictureInPicture.window.closed)"), "홈을 떠나도 작은 창은 남아야 함"
    pid = br.evaluate(CLICK_PERSON)
    assert pid, "작은 창 장면에 사람이 없음"
    end = time.time() + 4
    while time.time() < end and br.evaluate("location.pathname") == "/docs":
        time.sleep(0.2)
    assert br.evaluate("decodeURIComponent(location.pathname)") == "/s/" + pid


def test_pip_memo_follows_light_dark_switch(demo):
    """작은 창이 열린 채 밝게·어둡게를 바꾸면 그 창 문서의 data-mode 도 바뀐다(메모 색이 본 창을 따라간다)."""
    br = demo["br"]
    _open_pip(demo, "light")
    time.sleep(0.5)
    br.evaluate("BH.setMode('dark')")
    time.sleep(0.3)
    assert br.evaluate("documentPictureInPicture.window.document.documentElement.getAttribute('data-mode')") == "dark"
    br.evaluate("BH.setMode('light')")
    time.sleep(0.3)
    assert br.evaluate("documentPictureInPicture.window.document.documentElement.getAttribute('data-mode')") == "light"
