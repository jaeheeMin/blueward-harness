"""2026-12-01 새 작업 화면 · 고르기 칸 · 알림 말풍선 후속 지적(사용자) 실측 시험.

- 새 작업 입력 판: 힌트가 버튼 줄 위, 버튼 셋 같은 높이 40 · 오른쪽 끝 · 주 버튼 맨 오른쪽(C-SESS-6 · 7 적용)
- 진행 순서 카드 작업 폴더 줄: 「바꾸기」 는 보조 버튼, 아이콘 · 글 · 버튼 한 줄
- 종류 카드 줄 높이 같음, 맨 아래 도구 줄에 「도구」 이름
- 고르기 칸: 칸 이름(label)을 눌러도 숨은 native select 가 아니라 직접 그린 칸 버튼에 초점(모든 고르기 칸 공통)
- 알림 말풍선: 마우스를 올려도 밑줄 없음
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
        msg = "검사 못 함: 헤드리스 브라우저가 없어 새 작업 후속 실측을 건너뜀(통과 아님)"
        if _ci():
            pytest.fail(msg)
        pytest.skip(msg)
    port = _free_port()
    url, stop = start_demo(port, tmp_path_factory.mktemp("demo_newwork"))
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
            br.evaluate("localStorage.setItem('bh-theme','post')")
            yield {"br": br, "base": base}
        finally:
            br.__exit__(None, None, None)
    finally:
        stop()


def _open(demo, path, *, width=1440, height=1000, mode="light", side="0"):
    br = demo["br"]
    br.set_viewport(width, height)
    br.evaluate(f"localStorage.setItem('bh-theme','post');localStorage.setItem('bh-mode','{mode}');localStorage.setItem('bh-side','{side}');localStorage.removeItem('bh-list-w');")
    br.goto(demo["base"] + path)
    time.sleep(1.8)


def _js(br, script):
    return br.evaluate("(function(){" + script + "})()")


def _line_w(v):
    return v in (1.0, 1.5)  # 이 크롬은 1.5px 선을 계산값 1px 로 돌려주기도 한다(console_ui/rules.py 와 같은 기준)



def _rect():
    return "function r(e){var b=e.getBoundingClientRect();return {l:b.left,r:b.right,t:b.top,b:b.bottom,w:b.width,h:b.height};}"


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_new_compose_hint_above_buttons_and_one_size(demo, mode):
    br = demo["br"]
    _open(demo, "/new", mode=mode)
    m = _js(br, _rect() + """
      var box=document.querySelector('.po-launch'), foot=box.querySelector('.po-compfoot'), hint=foot.querySelector('.po-comphint'),
          grp=foot.querySelector('.po-compacts'), bs=[].slice.call(grp.querySelectorAll('button'));
      var cs=getComputedStyle(box), inner=r(box).r-parseFloat(cs.paddingRight)-parseFloat(cs.borderRightWidth);
      return {hint:r(hint), grp:r(grp), inner:inner, hs:bs.map(function(b){return Math.round(r(b).h);}), texts:bs.map(function(b){return b.textContent.trim();}),
        last:bs[bs.length-1].getAttribute('data-variant'), right:Math.max.apply(null,bs.map(function(b){return r(b).r;})),
        fs:getComputedStyle(hint).fontSize, old:!!box.querySelector('.refbox, .attach-btn, .po-compbar')};
    """)
    assert m["texts"] == ["작업 폴더에서 고르기", "첨부하기", "작업 시작하기"]
    assert set(m["hs"]) == {40}, m["hs"]
    assert m["last"] == "primary"
    assert abs(m["right"] - m["inner"]) <= 1, m
    assert m["hint"]["b"] <= m["grp"]["t"], "힌트는 버튼 줄 위"
    assert m["fs"] == "12px"
    assert not m["old"], "옛 점선 칸 · 첨부 sm 단추가 남음"


def test_new_folder_row_change_is_a_button_on_one_line(demo):
    br = demo["br"]
    _open(demo, "/new")
    m = _js(br, _rect() + """
      var row=document.querySelector('.po-flow .po-folder'), b=row.querySelector('#folder-toggle'), k=row.querySelector('.folder-bar > .k');
      return {cls:b.className, h:r(b).h, deco:getComputedStyle(b).textDecorationLine, bt:r(b), kt:r(k), row:r(row)};
    """)
    assert "textbtn" not in m["cls"]
    assert round(m["h"]) == 32
    assert m["deco"] == "none"
    assert abs((m["bt"]["t"] + m["bt"]["b"]) / 2 - (m["kt"]["t"] + m["kt"]["b"]) / 2) <= 1, "글과 버튼이 한 줄"
    assert abs(m["bt"]["r"] - m["row"]["r"]) <= 1, "버튼은 줄 오른쪽 끝"


def test_new_kind_rows_equal_height_and_tools_named(demo):
    br = demo["br"]
    _open(demo, "/new")
    m = _js(br, _rect() + """
      var hs=[].slice.call(document.querySelectorAll('.po-nleft .kinds > *')).map(function(e){return Math.round(r(e).h);});
      var t=document.querySelector('.po-ntools'), h2=t&&t.querySelector('h2');
      return {hs:hs, name:h2&&h2.textContent, fs:h2&&getComputedStyle(h2).fontSize, fw:h2&&getComputedStyle(h2).fontWeight, has:!!(t&&t.querySelector('.tools-list'))};
    """)
    assert len(set(m["hs"])) == 1, m["hs"]
    assert m["name"] == "도구" and m["fs"] == "14px" and m["fw"] == "600" and m["has"]


@pytest.mark.parametrize("sel", ["model", "effort", "permission"])
def test_combo_label_click_focuses_drawn_button_not_native_select(demo, sel):
    br = demo["br"]
    _open(demo, "/new")
    m = _js(br, """
      var d=document.querySelector('details.more'); d.open=true;
      var lab=document.querySelector('label[for=%s]'); var root=lab.parentNode.querySelector('[data-ui=combo]');
      root.querySelector('.ptop-combo-btn').click();               // 열었다가
      document.body.dispatchEvent(new MouseEvent('mousedown',{bubbles:true}));  // 다른 데를 누르면 닫히고
      lab.click();                                                 // 칸 이름을 눌러도
      var a=document.activeElement, s=document.getElementById('%s');
      s.focus();                                                   // 숨은 select 에 초점이 와도 넘긴다
      return {a:a.className, list:root.querySelector('.ptop-combo-list').hidden};
    """ % (sel, sel))
    time.sleep(0.2)
    m["b"] = _js(br, "return document.activeElement.className;")
    assert m["a"] == "ptop-combo-btn" and m["b"] == "ptop-combo-btn", m
    assert m["list"] is True


def test_notice_bubble_hover_has_no_underline(demo):
    br = demo["br"]
    _open(demo, "/")
    c = _js(br, "var e=document.querySelector('[data-ui=bubble-main]'); if(!e) return null; var b=e.getBoundingClientRect(); return [b.left+b.width/3, b.top+b.height/2];")
    assert c, "데모에 알림 말풍선이 없음"
    br.call("Input.dispatchMouseEvent", type="mouseMoved", x=c[0], y=c[1])
    time.sleep(0.3)
    m = _js(br, """
      var e=document.querySelector('[data-ui=bubble-main]');
      return {hover:e.matches(':hover'), deco:[e].concat([].slice.call(e.querySelectorAll('*'))).map(function(x){return getComputedStyle(x).textDecorationLine;})};
    """)
    assert m["hover"]
    assert set(m["deco"]) == {"none"}, m
