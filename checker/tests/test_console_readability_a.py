"""웹 콘솔 가독성(2026-12-01 design studio) 1 · 2 · 5번 데모 콘솔 실측 시험.

규칙표(rules.md)의 C-LIST-4 · C-HEAD-4 · C-CTX-4 줄마다 시험 하나(「확인 방법」 칸). 데모 콘솔
(checker.tests.console_mockup.fake_console.demo)을 헤드리스 브라우저로 열어 실제 DOM 을 잰다.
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
        msg = "검사 못 함: 헤드리스 브라우저가 없어 가독성 1·2·5 실측을 건너뜀(통과 아님)"
        if _ci():
            pytest.fail(msg)
        pytest.skip(msg)
    port = _free_port()
    url, stop = start_demo(port, tmp_path_factory.mktemp("demo_read_a"))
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


# ---------------------------------------------------------------- C-LIST-4
@pytest.mark.parametrize("mode", ["light", "dark"])
def test_C_LIST_4_team_and_repo_chip_one_centered_line(demo, mode):
    """세 줄 시작 x 같음, 팀 글 · 칩 중심 차 ≤ 1px, 칩 높이 20(글자 12/400, 좌우 8, 선 1.5, 모서리 6), vertical-align 없음."""
    br = demo["br"]
    _open(demo, "/", mode=mode)
    rows = _js(br, """
      var out=[];
      document.querySelectorAll('ul.po-mine .po-rt').forEach(function(rt){
        var t1=rt.querySelector('.t1'), t2=rt.querySelector('.t2'), t3=rt.querySelector('.t3'), team=t2&&t2.querySelector('.t2n'), chip=t2&&t2.querySelector('.po-ptag');
        if(!chip) return;
        var c=function(e){var b=e.getBoundingClientRect();return {l:b.left,t:b.top,h:b.height,cy:b.top+b.height/2};};
        var s=getComputedStyle(chip), first3=t3&&t3.firstElementChild;
        out.push({t1:c(t1).l, team:c(team), chip:c(chip), t3:first3?c(first3).l:c(t3).l, t2disp:getComputedStyle(t2).display, t2ai:getComputedStyle(t2).alignItems,
          fs:parseFloat(s.fontSize), fw:s.fontWeight, pl:parseFloat(s.paddingLeft), pr:parseFloat(s.paddingRight), bw:parseFloat(s.borderTopWidth),
          rad:parseFloat(s.borderTopLeftRadius), va:s.verticalAlign, teamVa:getComputedStyle(team).verticalAlign});
      });
      return out;
    """)
    assert rows, "데모 홈 「세션 목록」 에 저장소 칩이 있는 줄이 없어 재지 못함"
    for r in rows:
        assert r["t2disp"] == "flex" and r["t2ai"] == "center", r
        assert abs(r["t1"] - r["team"]["l"]) <= 0.5 and abs(r["t1"] - r["t3"]) <= 0.5, f"세 줄 시작 x 다름: {r}"
        assert abs(r["team"]["cy"] - r["chip"]["cy"]) <= 1, f"팀 글 · 칩 중심 차 > 1px: {r}"
        assert abs(r["chip"]["h"] - 20) <= 0.5, f"칩 높이 {r['chip']['h']} (20)"
        assert r["fs"] == 12 and r["fw"] == "400", r
        assert r["pl"] == 8 and r["pr"] == 8 and _line_w(r["bw"]) and r["rad"] == 6, r
        assert r["va"] == "baseline" and r["teamVa"] == "baseline", "vertical-align 으로 위치를 고치지 않는다"


# ---------------------------------------------------------------- C-HEAD-4
@pytest.mark.parametrize("mode", ["light", "dark"])
def test_C_HEAD_4_bubble_parts_centered_and_spaced(demo, mode):
    """요소 중심 차 ≤ 1px, 「닫기」 글자 14px, 간격 8, 왼쪽 12, 닫기 좌우 12, 구분선 1.5 × 24, 내용만 말줄임."""
    br = demo["br"]
    _open(demo, "/", mode=mode)
    m = _js(br, """
      var b=document.querySelector('.top .nb-bubble:not([hidden])'); if(!b) return null;
      var main=b.querySelector('[data-ui=bubble-main]'), x=b.querySelector('[data-ui=bubble-close]');
      var parts=[main.querySelector('.nb-ic'), main.querySelector('.nb-kind'), main.querySelector('.nb-line'), main.querySelector('.nb-go')];
      var R=function(e){var r=e.getBoundingClientRect();return {l:r.left,r:r.right,w:r.width,h:r.height,cy:r.top+r.height/2};};
      var st=function(e){var s=getComputedStyle(e);return {fs:parseFloat(s.fontSize),fw:s.fontWeight,to:s.textOverflow};};
      var xs=getComputedStyle(x), xb=getComputedStyle(x,'::before'), xr=R(x);
      var rng=document.createRange(); rng.selectNodeContents(x); var xt=rng.getBoundingClientRect();
      return {parts:parts.map(function(e){return Object.assign(R(e),st(e));}), mainL:R(main).l, padL:parseFloat(getComputedStyle(main).paddingLeft),
        close:Object.assign(xr,st(x)), closeText:{cy:xt.top+xt.height/2}, closePL:parseFloat(xs.paddingLeft), closePR:parseFloat(xs.paddingRight),
        div:{w:parseFloat(xb.width), h:parseFloat(xb.height), content:xb.content, left:parseFloat(xb.left)}};
    """)
    assert m, "데모 홈 헤더에 알림 말풍선이 없어 재지 못함"
    ic, kind, line, go = m["parts"]
    assert ic["w"] == 20 and ic["h"] == 20, f"아이콘 원 {ic['w']}×{ic['h']} (20)"
    assert kind["fs"] == 14 and kind["fw"] == "600", kind
    assert line["fs"] == 14 and line["fw"] == "400", line
    assert go["w"] == 14, go
    assert m["close"]["fs"] == 14 and m["close"]["fw"] == "600", f"「닫기」 글자 {m['close']['fs']}/{m['close']['fw']} (14/600)"
    cys = [p["cy"] for p in m["parts"]] + [m["closeText"]["cy"]]
    assert max(cys) - min(cys) <= 1, f"요소 중심 차 > 1px: {cys}"
    gaps = [round(b["l"] - a["r"], 1) for a, b in zip(m["parts"], m["parts"][1:])]
    assert gaps == [8, 8, 8], f"요소 사이 간격 {gaps} (8)"
    assert m["padL"] == 12 and abs(ic["l"] - m["mainL"] - 12) <= 0.5, "왼쪽 여백 12"
    assert round(m["close"]["l"] - go["r"], 1) >= 8, "› 와 닫기 사이 8 이상"
    assert m["closePL"] == 12 and m["closePR"] == 12, "「닫기」 좌우 12"
    assert m["div"]["content"] not in ("none", "normal") and m["div"]["w"] == 1.5 and m["div"]["h"] == 24 and m["div"]["left"] == 0, f"구분선 {m['div']}"
    assert line["to"] == "ellipsis" and all(p["to"] != "ellipsis" for p in (kind, go, m["close"])), "내용만 말줄임"


# ---------------------------------------------------------------- C-CTX-4
@pytest.mark.parametrize("mode", ["light", "dark"])
def test_C_CTX_4_context_tab_shows_only_this_session_memory(demo, mode):
    """탭 안 「한도」 글자 0개, 숫자 · 토큰 각 1번, 제목 「이 세션의 기억」, 숫자 22/700 + 「사용」 14/400, 막대 6px 바탕 --track, 문턱 색(C-CTX-3)."""
    br = demo["br"]
    _open(demo, "/s/d2", mode=mode)
    br.evaluate("document.querySelector('#po-tab-2').click()")
    time.sleep(0.4)
    m = _js(br, """
      var p=document.querySelector('#po-pan-2'); if(!p||p.hidden) return null;
      var mem=p.querySelector('.po-mem'), b=mem&&mem.querySelector('.po-mem-big b'), u=mem&&mem.querySelector('.po-mem-big span'), bar=mem&&mem.querySelector('.po-mem-bar'), fill=bar&&bar.querySelector('i');
      var caps=mem?[].map.call(mem.querySelectorAll('.po-mem-cap'),function(e){var s=getComputedStyle(e);return {t:e.textContent,fs:parseFloat(s.fontSize),fw:s.fontWeight};}):[];
      var tok=function(n){var d=document.createElement('i');d.style.color='var('+n+')';p.appendChild(d);var c=getComputedStyle(d).color;d.remove();return c;};
      var cs=function(e,k){return getComputedStyle(e)[k];};
      return {text:p.innerText, title:(p.querySelector('h2.po-ih')||{}).textContent, cls:mem&&mem.className,
        num:b&&b.textContent, numFs:b&&parseFloat(cs(b,'fontSize')), numFw:b&&cs(b,'fontWeight'), numColor:b&&cs(b,'color'),
        unit:u&&u.textContent, unitFs:u&&parseFloat(cs(u,'fontSize')), unitFw:u&&cs(u,'fontWeight'),
        barH:bar&&bar.getBoundingClientRect().height, barBg:bar&&cs(bar,'backgroundColor'), fillBg:fill&&cs(fill,'backgroundColor'),
        caps:caps, rings:p.querySelectorAll('.po-ctx, .po-meter').length,
        track:tok('--track'), pri:tok('--c-primary-fill'), wl:tok('--c-warning-line'), wf:tok('--c-warning-fg'), dl:tok('--c-danger-line'), df:tok('--c-danger-fg'), text0:tok('--c-text')};
    """)
    assert m, "세션 점검 「컨텍스트」 탭을 열지 못함"
    assert m["title"] == "이 세션의 기억"
    assert "한도" not in m["text"], "계정 한도는 이 탭에 두지 않는다(헤더에만)"
    assert m["rings"] == 0, "링 · 한도 막대가 남음"
    assert m["num"] and m["num"].endswith("%") and m["text"].count(m["num"]) == 1, f"숫자 {m['num']} 1번"
    assert m["text"].count("토큰") == 1, "토큰 1번"
    assert m["numFs"] == 22 and m["numFw"] == "700" and m["unit"] == "사용" and m["unitFs"] == 14 and m["unitFw"] == "400"
    assert m["barH"] == 6 and m["barBg"] == m["track"], "막대 높이 6 · 바탕 --track"
    pct = int(m["num"][:-1])
    want_cls, fill, num = ("hot", m["dl"], m["df"]) if pct >= 90 else ("warn", m["wl"], m["wf"]) if pct > 80 else ("", m["pri"], m["text0"])
    assert (want_cls in m["cls"].split()) if want_cls else m["cls"] == "po-mem", m["cls"]
    assert m["fillBg"] == fill and m["numColor"] == num, "문턱 색(C-CTX-3)"
    assert len(m["caps"]) == 2 and m["caps"][0]["t"].endswith("토큰 (컨텍스트 창)") and " / " in m["caps"][0]["t"]
    assert all(c["fs"] == 12 and c["fw"] == "400" for c in m["caps"])
