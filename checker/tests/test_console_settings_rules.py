"""2026-12-01 사용자 지시(설정 페이지 규칙 적용): Cozy Office 설정 화면(/settings) 실측 시험.

- 칸 이름은 h2 16/600 `--c-text`, 이름 위 · 내용 아래 한 단(글 시작선 하나), 칸 사이 구분선 1px + 위아래 20, 이름과 내용 12
- 힌트는 12/400 muted, 설명하는 대상 바로 아래 8px · 대상 시작선(C-SESS-7). 버튼을 설명하는 힌트는 버튼 줄 위
- 칸 버튼은 보조 버튼 32px, 칸 오른쪽 끝, 위 내용과 16(R-BTN-3)
- 연결 상태 · 고급 값은 라벨(12/600 muted) 위 · 값(14/400) 아래, 항목 사이 12(C-SESS-4 꼴)
- 계정 한도 켜기 확인: 선 없는 옅은 바탕 묶음(R-LAYOUT-2), 안쪽 16 20, 버튼 32 · 주 버튼 맨 오른쪽 · 묶음 오른쪽 끝, 상태 줄은 스위치 바로 아래
- 390 폭에서 가로 넘침 없음, Sauce 는 종전 구조(왼쪽 이름 span.eb) 그대로
설정 화면에는 글 입력칸 · 고르기 칸이 없어 입력칸 초점 규칙(R-STATE-2 예외)은 이 화면 시험 대상이 아니다.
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
        msg = "검사 못 함: 헤드리스 브라우저가 없어 설정 화면 실측을 건너뜀(통과 아님)"
        if _ci():
            pytest.fail(msg)
        pytest.skip(msg)
    port = _free_port()
    url, stop = start_demo(port, tmp_path_factory.mktemp("demo_settings"))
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
            br.evaluate("localStorage.setItem('bh-theme','post')")
            br.__exit__(None, None, None)
    finally:
        stop()


def _open(demo, *, width=1440, height=2600, mode="light", theme="post"):
    br = demo["br"]
    br.set_viewport(width, height)
    br.evaluate(f"localStorage.setItem('bh-theme','{theme}');localStorage.setItem('bh-mode','{mode}');localStorage.setItem('bh-side','0');")
    br.goto(demo["base"] + "/settings")
    time.sleep(1.8)


def _js(br, script):
    return br.evaluate("(function(){" + script + "})()")


_HELP = """
function r(e){var b=e.getBoundingClientRect();return {l:b.left,r:b.right,t:b.top,b:b.bottom,w:b.width,h:b.height};}
function tok(n){var d=document.createElement('i');d.style.color='var('+n+')';document.body.appendChild(d);var c=getComputedStyle(d).color;d.remove();return c;}
function bgTok(n){var d=document.createElement('i');d.style.background='var('+n+')';document.body.appendChild(d);var c=getComputedStyle(d).backgroundColor;d.remove();return c;}
function sec(name){return [].slice.call(document.querySelectorAll('.setbox .po-set')).filter(function(s){return s.querySelector('.po-set-h').textContent===name;})[0];}
"""


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_settings_section_heading_and_one_column(demo, mode):
    br = demo["br"]
    _open(demo, mode=mode)
    m = _js(br, _HELP + """
      var ss=[].slice.call(document.querySelectorAll('.setbox > .set'));
      return {n:ss.length, post:ss.filter(function(s){return s.classList.contains('po-set');}).length, text:tok('--c-text'),
        hs:ss.map(function(s){var h=s.querySelector(':scope > h2.po-set-h'), c=s.querySelector(':scope > .sc'), cs=getComputedStyle(h), ss2=getComputedStyle(s);
          return {name:h.textContent, fs:cs.fontSize, fw:cs.fontWeight, lh:cs.lineHeight, color:cs.color, hl:r(h).l, cl:r(c).l, gap:r(c).t-r(h).b,
            pt:ss2.paddingTop, pb:ss2.paddingBottom, bt:ss2.borderTopWidth};})};
    """)
    assert m["n"] >= 9 and m["post"] == m["n"], m
    names = [x["name"] for x in m["hs"]]
    assert names[:2] == ["글자 크기", "테마"] and "연결 상태" in names and names[-1] == "고급"
    for i, x in enumerate(m["hs"]):
        assert (x["fs"], x["fw"]) == ("16px", "600"), x
        assert abs(float(x["lh"][:-2]) - 22.4) < 0.5, x
        assert x["color"] == m["text"], x
        assert abs(x["hl"] - x["cl"]) <= 0.5, "이름 · 내용 시작선 하나"
        assert abs(x["gap"] - 12) <= 0.5, x
        assert (x["pt"], x["pb"]) == ("20px", "20px"), x
        assert float(x["bt"][:-2]) == (0 if i == 0 else 1), x


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_settings_hint_right_below_target(demo, mode):
    br = demo["br"]
    _open(demo, mode=mode)
    m = _js(br, _HELP + """
      var muted=tok('--c-text-muted'), out=[];
      ['효과 강도','밝기','AI가 묻는 범위'].forEach(function(n){
        var c=sec(n).querySelector('.sc'), tgt=c.children[0], hint=c.querySelector(':scope > p.note-muted'), cs=getComputedStyle(hint);
        out.push({n:n, gap:r(hint).t-r(tgt).b, dx:r(hint).l-r(tgt).l, fs:cs.fontSize, fw:cs.fontWeight, c:cs.color===muted});
      });
      var sw=sec('계정 한도 표시').querySelector('[data-limits-switch]'), st=sec('계정 한도 표시').querySelector('[data-limits-state]');
      out.push({n:'한도 상태 줄', gap:r(st).t-r(sw).b, dx:r(st).l-r(sw).l, fs:getComputedStyle(st).fontSize, fw:getComputedStyle(st).fontWeight, c:getComputedStyle(st).color===muted});
      return out;
    """)
    for x in m:
        assert abs(x["gap"] - 8) <= 0.5 and abs(x["dx"]) <= 0.5, x
        assert (x["fs"], x["fw"]) == ("12px", "400") and x["c"], x


@pytest.mark.parametrize("attr,name", [("data-intro-again", "처음 화면"), ("data-shortcut-make", "바탕화면 바로가기")])
def test_settings_button_sm_secondary_right_hint_above(demo, attr, name):
    br = demo["br"]
    _open(demo)
    m = _js(br, _HELP + """
      var s=sec('%s'), c=s.querySelector('.sc'), b=s.querySelector('[%s]'), g=b.parentNode, hint=c.querySelector(':scope > p.note-muted');
      return {h:r(b).h, v:b.getAttribute('data-variant'), size:b.getAttribute('data-size'), br:r(b).r, cr:r(c).r, hb:r(hint).b, gt:r(g).t, fs:getComputedStyle(b).fontSize};
    """ % (name, attr))
    assert round(m["h"]) == 32 and m["v"] == "secondary" and m["size"] == "sm" and m["fs"] == "13px", m
    assert abs(m["br"] - m["cr"]) <= 0.5, "버튼은 칸 오른쪽 끝"
    assert m["hb"] <= m["gt"], "힌트는 버튼 줄 위"
    assert abs((m["gt"] - m["hb"]) - 16) <= 0.5, m


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_settings_connection_label_above_value(demo, mode):
    br = demo["br"]
    _open(demo, mode=mode)
    m = _js(br, _HELP + """
      var muted=tok('--c-text-muted'), text=tok('--c-text'), kv=[].slice.call(sec('연결 상태').querySelectorAll('.po-kv'));
      return {old:!!sec('연결 상태').querySelector('.srow2'), items:kv.map(function(e){var k=e.querySelector('.po-kv-k'), v=e.querySelector('.po-kv-v'), ck=getComputedStyle(k), cv=getComputedStyle(v);
        return {k:k.textContent, kfs:ck.fontSize, kfw:ck.fontWeight, km:ck.color===muted, vfs:cv.fontSize, vfw:cv.fontWeight, vt:cv.color===text, kb:r(k).b, vt2:r(v).t, dx:r(v).l-r(k).l, t:r(e).t, b:r(e).b};})};
    """)
    assert not m["old"]
    its = m["items"]
    assert [x["k"] for x in its] == ["GitHub", "하네스 버전", "프로젝트"]
    for x in its:
        assert (x["kfs"], x["kfw"], x["km"]) == ("12px", "600", True), x
        assert (x["vfs"], x["vfw"], x["vt"]) == ("14px", "400", True), x
        assert x["kb"] <= x["vt2"] and abs(x["dx"]) <= 0.5, "라벨 위 · 값 아래, 시작선 같음"
    for a, b in zip(its, its[1:]):
        assert abs((b["t"] - a["b"]) - 12) <= 0.5, "항목 사이 12"


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_settings_limits_confirm_box(demo, mode):
    br = demo["br"]
    _open(demo, mode=mode)
    _js(br, "var s=document.querySelector('[data-limits-switch]'); if(!s.disabled) s.click(); return 1;")
    time.sleep(0.3)
    m = _js(br, _HELP + """
      var box=document.querySelector('[data-limits-confirm]'); if(!box) return null;
      var cs=getComputedStyle(box), bs=[].slice.call(box.querySelectorAll('button')), g=bs[0].parentNode, prev=g.previousElementSibling;
      var inner=r(box).r-parseFloat(cs.paddingRight);
      return {bg:cs.backgroundColor===bgTok('--c-neutral-soft'), bw:cs.borderTopWidth, pad:[cs.paddingTop,cs.paddingRight,cs.paddingBottom,cs.paddingLeft], rad:cs.borderTopLeftRadius,
        hs:bs.map(function(b){return Math.round(r(b).h);}), texts:bs.map(function(b){return b.textContent;}), last:bs[bs.length-1].getAttribute('data-variant'),
        right:r(bs[bs.length-1]).r, inner:inner, gap:r(g).t-r(prev).b, lab:getComputedStyle(box.querySelector('.lcmd > span')).fontWeight,
        code:getComputedStyle(box.querySelector('.lcmd > code')).fontSize};
    """)
    if m is None:
        pytest.skip("검사 못 함: 이 PC 에서 한도 표시를 켤 수 없어(canEnable 아님) 확인 묶음이 안 뜸(통과 아님)")
    assert m["bg"] and m["bw"] == "0px" and m["pad"] == ["16px", "20px", "16px", "20px"] and m["rad"] == "10px", m
    assert m["texts"] == ["취소하기", "바꾸기"] and set(m["hs"]) == {32} and m["last"] == "primary", m
    assert abs(m["right"] - m["inner"]) <= 0.5, "버튼 그룹은 묶음 오른쪽 끝"
    assert abs(m["gap"] - 16) <= 0.5, m
    assert m["lab"] == "600" and m["code"] == "13px", m


def test_settings_narrow_no_overflow_and_no_em_dash(demo):
    br = demo["br"]
    _open(demo, width=390, height=4200)
    m = _js(br, _HELP + """
      var box=document.querySelector('.setbox'), bad=[].slice.call(box.querySelectorAll('*')).filter(function(e){var b=r(e);return b.w>0 && (b.r>r(box).r+0.5 || b.l<r(box).l-0.5);}).map(function(e){return e.className||e.tagName;});
      return {bad:bad, page:document.documentElement.scrollWidth<=innerWidth, dash:box.textContent.indexOf('\\u2014')>=0};
    """)
    assert not m["bad"] and m["page"], m
    assert not m["dash"]


def test_settings_sauce_keeps_old_structure(demo):
    br = demo["br"]
    _open(demo, theme="sauce")
    m = _js(br, "var s=document.querySelector('.setbox > .set'); return {po:document.querySelectorAll('.po-set, .po-kv').length, eb:!!(s&&s.querySelector(':scope > span.eb')), h2:document.querySelectorAll('.setbox h2').length, rows:document.querySelectorAll('.setbox .srow2').length};")
    assert m == {"po": 0, "eb": True, "h2": 0, "rows": 5}, m  # 연결 상태 셋 + 고급(접힘) 둘


def test_settings_shortcut_error_copy_is_haeyo():
    from pathlib import Path
    app = (Path(__file__).resolve().parents[2] / "plugins/harness/console/static/app.js").read_text(encoding="utf-8")
    assert "바로가기를 만들지 못했어요 · " in app and "바로가기를 만들지 못함(" not in app
