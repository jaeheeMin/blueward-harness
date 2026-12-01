"""#1093 콘솔 레이아웃 다듬기(L1~L6 · S1~S5 · A1~A3) 데모 콘솔 실측 시험.

규칙표(rules.md) 6절의 L·S·A 줄마다 시험 하나. 데모 콘솔(checker.tests.console_mockup.fake_console.demo)을
헤드리스 브라우저로 열어 실제 DOM 을 잰다. 브라우저가 없으면 '검사 못 함' 으로 건너뛴다(CI 에서는 실패).
"""
from __future__ import annotations

import json
import os
import re
import socket
import time

import pytest

POST_LIGHT = ("post", "light")
POST_DARK = ("post", "dark")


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
        msg = "검사 못 함: 헤드리스 브라우저가 없어 #1093 실측을 건너뜀(통과 아님)"
        if _ci():
            pytest.fail(msg)
        pytest.skip(msg)
    port = _free_port()
    url, stop = start_demo(port, tmp_path_factory.mktemp("demo1093"))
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


def _open(demo, path, *, width=1440, height=1000, mode="light", side="0", list_w=None):
    br = demo["br"]
    br.set_viewport(width, height)
    sets = ["localStorage.setItem('bh-theme','post')", f"localStorage.setItem('bh-mode','{mode}')", f"localStorage.setItem('bh-side','{side}')"]
    if list_w is None:
        sets.append("localStorage.removeItem('bh-list-w')")
    else:
        sets.append(f"localStorage.setItem('bh-list-w','{list_w}')")
    br.evaluate(";".join(sets) + ";")
    br.goto(demo["base"] + path)
    time.sleep(1.8)


def _js(br, script):
    return br.evaluate("(function(){" + script + "})()")


def _rect(e):
    return "function r(e){if(!e)return null;var b=e.getBoundingClientRect();return {l:Math.round(b.left),r:Math.round(b.right),t:Math.round(b.top),b:Math.round(b.bottom),w:Math.round(b.width),h:Math.round(b.height)};}"


# ---------------------------------------------------------------- L1
def test_L1_list_width_drag_keyboard_and_memory(demo):
    br = demo["br"]
    _open(demo, "/s/d2", width=1440, side="0")
    info = _js(br, _rect(None) + """
      var app=document.querySelector('#app'), sp=document.querySelector('.po-split'), side=document.querySelector('.side'), page=document.querySelector('.po-sess');
      var bar=sp&&sp.querySelector('i');
      return {cols:getComputedStyle(document.querySelector('.shell')).gridTemplateColumns, varW:app.style.getPropertyValue('--po-list-w'),
        role:sp&&sp.getAttribute('role'), ori:sp&&sp.getAttribute('aria-orientation'), tab:sp&&sp.getAttribute('tabindex'),
        now:sp&&sp.getAttribute('aria-valuenow'), min:sp&&sp.getAttribute('aria-valuemin'), max:sp&&sp.getAttribute('aria-valuemax'),
        split:r(sp), bar:r(bar), side:r(side), page:r(page)};
    """)
    assert info["role"] == "separator" and info["ori"] == "vertical" and info["tab"] == "0"
    assert (info["min"], info["max"], info["now"]) == ("280", "480", "280")
    assert info["split"]["w"] == 12 and info["bar"]["w"] == 4 and info["bar"]["h"] == 48
    assert info["side"]["w"] == 280 and info["page"]["l"] - info["side"]["r"] == 20  # 12 막대 + 8 본문 왼쪽 여백
    assert info["cols"].split()[0] == "280px" and info["cols"].split()[1] == "12px"

    br.evaluate("document.querySelector('.po-split').dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true,cancelable:true}))")
    kb = _js(br, _rect(None) + "var sp=document.querySelector('.po-split');return {now:sp.getAttribute('aria-valuenow'),w:document.querySelector('#app').style.getPropertyValue('--po-list-w'),side:r(document.querySelector('.side')).w,stored:localStorage.getItem('bh-list-w')};")
    assert kb["now"] == "296" and kb["side"] == 296 and kb["stored"] == "296"

    drag = _js(br, _rect(None) + """
      var sp=document.querySelector('.po-split'), b=sp.getBoundingClientRect();
      sp.dispatchEvent(new PointerEvent('pointerdown',{clientX:b.left+6,clientY:b.top+10,button:0,bubbles:true}));
      document.dispatchEvent(new PointerEvent('pointermove',{clientX:b.left+6+50,clientY:b.top+10,bubbles:true}));
      document.dispatchEvent(new PointerEvent('pointerup',{bubbles:true}));
      return {now:sp.getAttribute('aria-valuenow'),side:r(document.querySelector('.side')).w};
    """)
    assert drag["now"] == "346" and drag["side"] == 346

    br.evaluate("for(var i=0;i<20;i++)document.querySelector('.po-split').dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true,cancelable:true}))")
    assert _js(br, "return document.querySelector('.po-split').getAttribute('aria-valuenow');") == "480"
    br.evaluate("for(var i=0;i<30;i++)document.querySelector('.po-split').dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowLeft',bubbles:true,cancelable:true}))")
    assert _js(br, "return document.querySelector('.po-split').getAttribute('aria-valuenow');") == "280"

    # 새로 고침 뒤에도 기억한다
    br.evaluate("localStorage.setItem('bh-list-w','340')")
    br.goto(demo["base"] + "/s/d2")
    time.sleep(1.8)
    kept = _js(br, _rect(None) + "return {now:document.querySelector('.po-split').getAttribute('aria-valuenow'), side:r(document.querySelector('.side')).w, varW:document.querySelector('#app').style.getPropertyValue('--po-list-w')};")
    assert kept["now"] == "340" and kept["side"] == 340 and kept["varW"] == "340px"

    # 접힘(64px)에서는 막대를 숨긴다
    _open(demo, "/s/d2", width=1440, side="1")
    off = _js(br, _rect(None) + "var sp=document.querySelector('.po-split');return {disp:sp?getComputedStyle(sp).display:null, side:r(document.querySelector('.side')).w, collapsed:document.querySelector('#app').getAttribute('data-collapsed')};")
    assert off["collapsed"] == "true" and off["side"] == 64 and off["disp"] == "none"


# ---------------------------------------------------------------- L2
def test_L2_chip_max_width_removed_and_truncated_tooltip(demo):
    br = demo["br"]
    from pathlib import Path

    css = (Path(__file__).resolve().parents[2] / "plugins/harness/console/static/theme-post.css").read_text(encoding="utf-8")
    ptag = [ln for ln in css.splitlines() if " .po-ptag {" in ln][0]
    assert "max-width: 12em" not in ptag and "max-width" not in ptag

    _open(demo, "/s/d2", width=1440, side="0")
    base = _js(br, """
      var el=document.querySelector('.po-ptag');if(!el)return {none:true};
      return {maxw:getComputedStyle(el).maxWidth, text:el.textContent, title:el.getAttribute('title'), trunc:el.scrollWidth>el.clientWidth+1};
    """)
    assert not base.get("none"), "데모 세션 줄에 저장소 칩(.po-ptag)이 없어 툴팁을 재지 못함"
    assert base["maxw"] in ("none", "")

    # 잘리지 않은 칩에는 툴팁이 뜨지 않는다
    quiet = _js(br, """
      var el=document.querySelector('.po-ptag');el.style.flex='none';el.style.maxWidth='1000px';el.dispatchEvent(new MouseEvent('mouseenter',{bubbles:true}));
      return new Promise(function(res){setTimeout(function(){var t=document.querySelector('.po-tip');el.dispatchEvent(new MouseEvent('mouseleave',{bubbles:true}));res({has:!!t,trunc:el.scrollWidth>el.clientWidth+1});},380);});
    """)
    assert quiet["trunc"] is False and quiet["has"] is False
    # 잘린 칩은 300ms 뒤 전체 이름이 남색 카드 토큰 바탕·크림 글자로 뜬다
    tip = _js(br, """
      var el=document.querySelector('.po-ptag');el.style.maxWidth='40px';el.dispatchEvent(new MouseEvent('mouseenter',{bubbles:true}));
      return new Promise(function(res){setTimeout(function(){var t=document.querySelector('.po-tip');var s=t?getComputedStyle(t):null;
        res({has:!!t,text:t?t.textContent:null,title:el.getAttribute('title'),bg:s?s.backgroundColor:null,color:s?s.color:null,radius:s?s.borderTopLeftRadius:null,fs:s?parseFloat(s.fontSize):null,
             role:t?t.getAttribute('role'):null});},380);});
    """)
    assert tip["has"] and tip["text"] == tip["title"] and tip["role"] == "tooltip"
    assert tip["radius"] == "8px" and tip["fs"] == 12
    assert tip["bg"] == "rgb(36, 48, 74)"  # --c-primary-fill(남색 카드)
    assert tip["color"] == "rgb(255, 255, 255)"  # --card-ink(크림 글자)
    gone = _js(br, "var el=document.querySelector('.po-ptag');el.dispatchEvent(new MouseEvent('mouseleave',{bubbles:true}));return {has:!!document.querySelector('.po-tip')};")
    assert gone["has"] is False


# ---------------------------------------------------------------- L3·L4
def _left_ring(br):
    return _js(br, _rect(None) + """
      var rows=[].map.call(document.querySelectorAll('.po-slist .srow.po-si'),function(row){
        var w=row.querySelector('.po-avw'), s=w&&w.querySelector('svg.po-avring'), tr=s&&s.querySelector('.po-avring-tr'), ar=s&&s.querySelector('.po-avring-ar'), av=w&&w.querySelector(':scope > .po-av'), ctx=row.querySelector('.po-ctx');
        return {title:(row.querySelector('.n')||{}).textContent, cls:w?w.className:null, aria:w?w.getAttribute('aria-label'):null,
          wrapTitle:w?w.getAttribute('title'):null, role:w?w.getAttribute('role'):null, ctx:!!ctx,
          ring:s?{w:r(s).w,h:r(s).h,sw:parseFloat(getComputedStyle(tr).strokeWidth),rx:tr.getAttribute('rx'),cap:getComputedStyle(ar).strokeLinecap,pl:ar.getAttribute('pathLength'),dash:ar.getAttribute('stroke-dasharray'),track:getComputedStyle(tr).stroke,arc:getComputedStyle(ar).stroke}:null,
          av:av?r(av):null};
      });
      return {rows:rows, ctx:document.querySelectorAll('.po-slist .po-ctx').length};
    """)


def test_L3_L4_left_list_avatar_ring(demo):
    br = demo["br"]
    _open(demo, "/s/d2", width=1440, side="0", mode="light")
    out = _left_ring(br)
    assert out["ctx"] == 0  # 목록 줄에는 사용량 숫자가 없다(2026-11-30 사용자 결정)
    assert all(r["ctx"] is False for r in out["rows"])
    by_pct = {}
    for r in out["rows"]:
        m = re.fullmatch(r"기억 (\d{1,3})%", r["aria"] or "")
        if m:
            by_pct[int(m.group(1))] = r
    assert {31, 85, 93} <= set(by_pct), f"퍼센트를 아는 줄을 못 찾음: {sorted(by_pct)}"
    for pct, level, arc in ((31, "", "rgb(36, 48, 74)"), (85, "warn", "rgb(156, 114, 32)"), (93, "hot", "rgb(180, 81, 63)")):
        r = by_pct[pct]
        assert r["ring"], f"{pct}% 줄에 아바타 고리가 없음"
        assert r["ring"]["w"] == 46 and r["ring"]["h"] == 52 and r["ring"]["sw"] == 3 and r["ring"]["rx"] == "13"
        assert r["ring"]["cap"] == "round" and r["ring"]["pl"] == "100" and r["ring"]["dash"] == f"{pct} 100"
        assert r["ring"]["track"] == "rgb(221, 210, 190)"  # --c-neutral-active(--track)
        assert r["ring"]["arc"] == arc
        assert r["aria"] == f"기억 {pct}%"
        assert (r["wrapTitle"] or "").startswith(f"기억 {pct}% · ")  # 마우스를 올리면 사용량이 뜬다
        cls = (r["cls"] or "").split()
        if level:
            assert level in cls
        else:
            assert "warn" not in cls and "hot" not in cls
        assert r["av"]["w"] == 34 and r["av"]["h"] == 40
    # 토큰 수만 아는 줄: 고리 없이 이름 「기억 12만」, 설명에 「창 크기를 몰라서」. 완전히 모르는 줄은 이름·설명·고리 없음
    tokens = [r for r in out["rows"] if re.fullmatch(r"기억 (\d+만|<1만)", r["aria"] or "")]
    assert tokens, "토큰 수만 아는 줄을 못 찾음"
    for r in tokens:
        assert r["ring"] is None, r["aria"]
        assert r["role"] == "img" and "창 크기를 몰라서" in (r["wrapTitle"] or "")
    known = {id(r) for r in list(by_pct.values()) + tokens}
    for r in out["rows"]:
        if id(r) in known:
            continue
        assert not r["aria"] and not r["wrapTitle"] and r["ring"] is None, r["title"]

    # 어둡게: 바탕 고리는 --c-neutral-hover, 90% 이상 찬 고리는 --c-danger-line(어둡게)
    _open(demo, "/s/d2", width=1440, side="0", mode="dark")
    dark = _left_ring(br)
    d93 = [r for r in dark["rows"] if r["aria"] == "기억 93%"][0]
    assert d93["ring"]["track"] == "rgb(45, 54, 75)"  # --c-neutral-hover(어둡게 --track)
    assert d93["ring"]["arc"] == "rgb(196, 112, 95)"  # --c-danger-line(어둡게)


# ---------------------------------------------------------------- L6
def test_L6_wide_screen_body_sits_beside_list(demo):
    br = demo["br"]
    _open(demo, "/s/d2", width=2000, side="0")
    out = _js(br, _rect(None) + """
      var side=document.querySelector('.side'), page=document.querySelector('.po-sess'), sp=document.querySelector('.po-split'), main=document.querySelector('.main');
      return {gap:Math.round(page.getBoundingClientRect().left-side.getBoundingClientRect().right), split:r(sp).w,
        leftPad:parseFloat(getComputedStyle(main).paddingLeft), marginLeft:getComputedStyle(page).marginLeft,
        pageW:r(page).w, maxW:getComputedStyle(page).maxWidth, rightSpace:Math.round(innerWidth-page.getBoundingClientRect().right),
        sideW:r(side).w};
    """)
    assert out["split"] == 12 and out["leftPad"] == 8
    assert out["gap"] == out["split"] + out["leftPad"]  # 가운데 정렬 공백 없이 목록 옆에 붙는다
    assert out["marginLeft"] == "0px" and out["maxW"] == "1296px" and out["pageW"] == 1296
    assert out["rightSpace"] > 100  # 남는 공간은 오른쪽 끝
    # 1440 에서는 목록 + 본문이 정확히 1296
    _open(demo, "/s/d2", width=1440, side="0")
    total = _js(br, _rect(None) + "var s=document.querySelector('.side').getBoundingClientRect(),p=document.querySelector('.po-sess').getBoundingClientRect();return Math.round(p.left+p.width-s.left);")
    assert total == 1296


# ---------------------------------------------------------------- L5
def test_L5_ftabs_text_width_scroll_and_pinned_fold(demo):
    br = demo["br"]
    _open(demo, "/s/d2", width=1440, side="0")
    out = _js(br, _rect(None) + """
      var sc=document.querySelector('.po-ftabs-scroll'), box=document.querySelector('.po-ftabs'), fold=document.querySelector('.po-ftabs .fold-btn');
      var tabs=[].map.call(box.querySelectorAll('[role=tab]'),function(t){return {t:t.textContent,sel:t.getAttribute('aria-selected'),h:r(t).h,l:r(t).l,r:r(t).r};});
      return {box:r(box), sc:r(sc), over:sc.scrollWidth>sc.clientWidth+1, fade:sc.classList.contains('fade'), fold:r(fold), tabs:tabs,
        padL:parseFloat(getComputedStyle(box).paddingLeft), fs:parseFloat(getComputedStyle(box.querySelector('[role=tab]')).fontSize)};
    """)
    assert 40 <= out["box"]["h"] <= 44  # 32 + 위아래 4 + 테두리(1.5px 는 dpr1 에서 1px)
    assert all(t["h"] == 32 for t in out["tabs"])
    assert len({t["l"] for t in out["tabs"]}) == len(out["tabs"])  # 탭끼리 겹치지 않는다
    assert out["over"] and out["fade"]  # 280px 에서 넘치면 밀어 볼 수 있고 오른쪽 끝이 흐려진다
    assert out["fold"]["w"] == 32 and out["fold"]["h"] == 32
    assert out["fold"]["l"] >= out["sc"]["r"]  # 밀리는 칸 밖 오른쪽 끝
    assert out["sc"]["r"] <= out["fold"]["l"] + 1
    widths = [t["r"] - t["l"] for t in out["tabs"]]
    assert len(set(widths)) > 1  # 같은 폭 격자가 아니라 글자 폭 탭
    assert out["fs"] == 13


# ---------------------------------------------------------------- S1
def test_S1_legend_is_one_line_inside_board(demo):
    br = demo["br"]
    _open(demo, "/s/d2", width=2000, side="0")
    out = _js(br, _rect(None) + """
      var marks=document.querySelector('.po-marks'), talk=document.querySelector('.po-stream');
      var items=marks?[].map.call(marks.children,function(s){return {w:r(s).w,t:r(s).t,h:r(s).h};}):[];
      var icon=marks&&marks.querySelector('.po-st'), name=marks&&marks.querySelector('b');
      return {panel:document.querySelectorAll('.lt.legend').length, inStream:!!(marks&&talk&&talk.contains(marks)), h:marks?r(marks).h:null,
        tops:items.map(function(i){return i.t;}), items:items, gap:marks?getComputedStyle(marks).columnGap:null,
        icon:icon?r(icon).w:null, nameFs:name?parseFloat(getComputedStyle(name).fontSize):null, nameFw:name?getComputedStyle(name).fontWeight:null,
        colorMuted:marks?getComputedStyle(marks).color:null};
    """)
    assert out["panel"] == 0  # 전체 폭 .lt.legend 패널 없음
    assert out["inStream"]
    assert len(set(out["tops"])) == 1 and out["h"] <= 20  # 넓은 화면에서 한 줄
    assert len(out["items"]) == 3 and all(i["w"] > 0 for i in out["items"])
    assert out["gap"] == "16px" and out["icon"] == 16 and out["nameFs"] == 12 and out["nameFw"] == "600"


# ---------------------------------------------------------------- S2
def test_S2_gap_after_guide_line_without_marks(demo):
    br = demo["br"]
    _open(demo, "/s/d4", width=1440, side="0")  # 막힘 · 확인 못 함 카드가 없어 범례가 비는 세션
    out = _js(br, _rect(None) + """
      var p=document.querySelector('[data-chat-partial]'), lg=document.querySelector('.po-stream [data-r=legend]');
      var nx=p&&p.nextElementSibling; while(nx&&(getComputedStyle(nx).display==='none'))nx=nx.nextElementSibling;
      return {has:!!p, legendShown:lg?getComputedStyle(lg).display!=='none':null,
        gap:(p&&nx)?Math.round(nx.getBoundingClientRect().top-p.getBoundingClientRect().bottom):null};
    """)
    assert out["has"] and out["legendShown"] is False
    assert out["gap"] is not None and abs(out["gap"] - 16) <= 1, out


def test_S2_board_clump_gap_is_16(demo):
    br = demo["br"]
    _open(demo, "/s/d2", width=1440, side="0")
    out = _js(br, _rect(None) + """
      var clumps=[];
      function push(c){var s=getComputedStyle(c),b=c.getBoundingClientRect();if(s.display==='none'||b.height<=0)return;clumps.push(b);}
      function msgsKids(m){[].forEach.call(m.children,function(c){if(getComputedStyle(c).display==='contents'){[].forEach.call(c.children,push);}else push(c);});}
      [].forEach.call(document.querySelectorAll('.po-stream > *'),function(c){if(c.classList.contains('msgs'))msgsKids(c);else if(!c.classList.contains('po-sh'))push(c);});  // 머리와 첫 덩어리 사이 20 은 S6 이 잰다
      clumps.sort(function(a,b){return a.top-b.top;});
      var gaps=[];for(var i=1;i<clumps.length;i++){if(clumps[i].top>=clumps[i-1].bottom-0.5)gaps.push(Math.round(clumps[i].top-clumps[i-1].bottom));}
      var stream=document.querySelector('.po-stream'), msgs=document.querySelector('.po-stream .msgs');
      function pad(sel){var e=document.querySelector(sel);var s=e?getComputedStyle(e):null;return s?s.paddingTop+' '+s.paddingBottom:null;}
      return {streamGap:getComputedStyle(stream).gap, msgsGap:getComputedStyle(msgs).gap, gaps:gaps,
        streamPad:getComputedStyle(stream).padding, msgsPad:getComputedStyle(msgs).padding,
        actsPad:pad('.po-stream > .acts'), belowPad:pad('.po-stream > .po-below'),
        folderPad:pad('.po-stream .po-below > [data-r=folder]'), noticesPad:pad('.po-stream > [data-r=notices]'), n:clumps.length};
    """)
    assert out["streamGap"] == "16px" and out["msgsGap"] == "16px"
    assert out["streamPad"].startswith("20px 24px")  # 판 안쪽 여백 20px 24px 그대로
    assert out["msgsPad"] == "0px"  # 영역별로 따로 붙던 여백을 걷었다
    assert out["n"] >= 4
    for g in out["gaps"]:
        assert abs(g - 16) <= 1, out["gaps"]
    for k in ("folderPad", "noticesPad"):
        assert out[k] and out[k].split()[0] == "0px", (k, out[k])  # 영역별 위·아래 padding 을 걷었다
    assert out["belowPad"] == "16px 20px", out["belowPad"]  # 대화 아래 묶음(12-01 C-SESS-5): 구분선 아래 16, 판 아래 여백 20


# ---------------------------------------------------------------- S3
def test_S3_navy_card_skip_button_is_boxed(demo):
    br = demo["br"]
    _open(demo, "/s/d2", width=1440, side="0")
    out = _js(br, _rect(None) + """
      var card=document.querySelector('.nextstep.ask'), btn=card&&card.querySelector('.ui-btn'), grp=btn&&btn.parentElement;
      var s=btn?getComputedStyle(btn):null, cs=card?getComputedStyle(card):null, cr=card?card.getBoundingClientRect():null, br2=btn?btn.getBoundingClientRect():null;
      return {text:btn?btn.textContent:null, h:btn?r(btn).h:null, bw:btn?parseFloat(s.borderTopWidth):null, bg:btn?s.backgroundColor:null, color:btn?s.color:null, bc:btn?s.borderTopColor:null,
        rightGap:btn&&card?Math.round(cr.right-br2.right):null, padR:parseFloat(cs.paddingRight), padT:parseFloat(cs.paddingTop), skiplink:document.querySelectorAll('.ask .skiplink').length,
        variant:btn?btn.getAttribute('data-variant'):null, groupEnd:grp?getComputedStyle(grp).justifyContent:null};
    """)
    assert out["text"] and "그래도" in out["text"]
    assert out["h"] == 32 and 1 <= out["bw"] <= 1.6  # --line-w 1.5px(헤드리스 dpr1 은 1px 로 그린다)
    assert out["bg"] in ("rgba(0, 0, 0, 0)", "transparent")  # 투명 바탕
    assert out["color"] == "rgb(255, 252, 246)" and out["bc"] == "rgb(255, 252, 246)"  # 크림 선·글자
    assert out["padT"] == 16 and out["padR"] == 20  # 카드 안쪽 여백 16 20
    assert out["rightGap"] == 20  # 카드 안 오른쪽 끝 정렬
    assert out["skiplink"] == 0 and out["variant"] == "secondary"
    assert out["groupEnd"] in ("flex-end", "flow-end", "end")


# ---------------------------------------------------------------- S4·S5
def _tech(demo):
    br = demo["br"]
    br.evaluate("document.querySelector('[aria-controls=po-pan-4]').click()")
    time.sleep(0.4)
    return _js(br, _rect(None) + """
      var p=document.querySelector('#po-pan-4'), kv=p.querySelector('dl.kv'), tl=p.querySelector('.tools-list');
      var cols=kv?getComputedStyle(kv).gridTemplateColumns.split(' ').map(parseFloat):[];
      var dts=kv?[].map.call(kv.querySelectorAll('dt'),function(d){return {w:r(d).w,nowrap:getComputedStyle(d).whiteSpace};}):[];
      var dd=kv&&kv.querySelector('dd');
      var tools=tl?[].map.call(tl.querySelectorAll('.tool'),function(b){var s=getComputedStyle(b);return {l:r(b).l,w:r(b).w,h:r(b).h,jc:s.justifyContent,pl:parseFloat(s.paddingLeft),pr:parseFloat(s.paddingRight)};}):[];
      return {kv:kv?{display:getComputedStyle(kv).display,cols:cols,gap:getComputedStyle(kv).gap}:null,dts:dts,ddWrap:dd?getComputedStyle(dd).overflowWrap:null,
        tl:tl?{display:getComputedStyle(tl).display,cols:getComputedStyle(tl).gridTemplateColumns.split(' ').map(parseFloat),gap:getComputedStyle(tl).gap}:null,tools:tools,tlLeft:tl?r(tl).l:null};
    """)


def test_S4_tech_label_above_value_replaces_two_columns(demo):
    # 11-30 S4(라벨 칸 · 값 칸 2열)는 2026-12-01 C-SESS-4 로 뒤집혔다: 라벨 위 · 값 아래. 자세한 실측은 test_console_readability_c.py
    _open(demo, "/s/d2", width=1440, side="0")
    out = _tech(demo)
    assert out["kv"] is None  # 2열 dl.kv 는 기술 탭에 없다
    br = demo["br"]
    rows = _js(br, _rect(None) + """
      return [].map.call(document.querySelectorAll('#po-pan-4 .po-tkv > div'),function(d){return {dt:r(d.querySelector('dt')),dd:r(d.querySelector('dd'))};});
    """)
    assert rows and all(x["dd"]["t"] >= x["dt"]["b"] and x["dd"]["l"] == x["dt"]["l"] for x in rows), rows


def test_S5_tools_are_two_equal_columns(demo):
    _open(demo, "/s/d2", width=1440, side="0")
    out = _tech(demo)
    assert out["tl"] and out["tl"]["display"] == "grid"
    cols = out["tl"]["cols"]
    assert len(cols) == 2 and abs(cols[0] - cols[1]) <= 0.6 and out["tl"]["gap"] == "8px"
    assert len(out["tools"]) > 2
    assert abs(out["tools"][0]["w"] - out["tools"][1]["w"]) <= 1 and out["tools"][0]["w"] >= cols[0] - 1
    assert all(t["h"] == 32 and t["jc"] == "center" and t["pl"] == 8 and t["pr"] == 8 for t in out["tools"])
    assert len(out["tools"]) % 2 == 1  # 데모는 홀수(11) → 마지막은 왼쪽 칸
    assert out["tools"][-1]["l"] == out["tools"][0]["l"]  # 마지막(홀수 번째)은 왼쪽 칸


# ---------------------------------------------------------------- S6 대화 판 구분선
def _stream_divider(br):
    return _js(br, _rect(None) + """
      var st=document.querySelector('.po-stream'); if(!st)return {none:true};
      var sh=st.querySelector('.po-sh'), fb=st.querySelector(':scope > .po-below'), comp=fb&&[].filter.call(fb.children,function(c){return getComputedStyle(c).display!=='none'&&c.getBoundingClientRect().height>0;})[0];  // 12-01 C-SESS-5: 구분선은 대화 아래 묶음 위
      var nx=sh&&sh.nextElementSibling; while(nx&&getComputedStyle(nx).display==='none')nx=nx.nextElementSibling;
      return {st:r(st), sh:sh?r(sh):null, fb:fb?r(fb):null, comp:comp?r(comp):null,
        gapAfter:sh&&nx?Math.round(nx.getBoundingClientRect().top-sh.getBoundingClientRect().bottom):null,
        compBelow:comp?Math.round(comp.getBoundingClientRect().top-fb.getBoundingClientRect().top):null};
    """)


def test_S6_board_dividers_span_card_width(demo):
    br = demo["br"]
    for path in ("/s/d1", "/s/d4"):
        _open(demo, path, width=1440, side="0")
        out = _stream_divider(br)
        assert not out.get("none"), path
        assert abs(out["sh"]["l"] - out["st"]["l"]) <= 1 and abs(out["st"]["r"] - out["sh"]["r"]) <= 1, (path, out)  # 머리 구분선이 카드 폭 끝까지
        assert abs(out["fb"]["l"] - out["st"]["l"]) <= 1 and abs(out["st"]["r"] - out["fb"]["r"]) <= 1, (path, out)  # 묶음 위 구분선도 끝까지
        assert abs(out["gapAfter"] - 20) <= 1, (path, out)  # 머리 선 아래 첫 덩어리까지 20
        assert abs(out["compBelow"] - 16) <= 1, (path, out)  # 묶음 첫 상자는 구분선 아래 16(구분선 1px 포함 17)
    _open(demo, "/s/d4", width=760, side="0")
    narrow = _stream_divider(br)
    assert abs(narrow["sh"]["l"] - narrow["st"]["l"]) <= 1 and abs(narrow["st"]["r"] - narrow["sh"]["r"]) <= 1, narrow
    assert abs(narrow["fb"]["l"] - narrow["st"]["l"]) <= 1 and abs(narrow["st"]["r"] - narrow["fb"]["r"]) <= 1, narrow
    assert abs(narrow["gapAfter"] - 16) <= 1, narrow  # 좁은 화면 머리 선 아래 16


# ---------------------------------------------------------------- S7 오른쪽 탭 문서 줄
def test_S7_side_docs_row_matches_docs_page(demo):
    br = demo["br"]
    _open(demo, "/s/d1", width=1440, side="0")
    out = _js(br, _rect(None) + """
      var list=document.querySelector('.po-ipanel .sess-side .docs-list'); if(!list)return {none:true};
      var rows=[].filter.call(list.querySelectorAll('.drow'),function(x){return x.getAttribute('aria-pressed')==='true';});
      var row=rows[0]; if(!row)return {pressed:0};
      var s=getComputedStyle(row), ls=getComputedStyle(list);
      var b=row.querySelector('.dn b'), sm=row.querySelector('.dn small'), chip=row.querySelector('.chip2');
      return {pressed:rows.length, st:getComputedStyle(document.documentElement).getPropertyValue('--r-md').trim(),
        rad:s.borderTopLeftRadius, pad:s.padding, r:r(row), list:r(list), listPadL:parseFloat(ls.paddingLeft), listPadR:parseFloat(ls.paddingRight),
        b:b?r(b):null, sm:sm?r(sm):null, smOver:sm?sm.scrollWidth>sm.clientWidth+1:null, smWrap:sm?getComputedStyle(sm).overflowWrap:null,
        chip:chip?r(chip):null, color:s.color, smColor:sm?getComputedStyle(sm).color:null};
    """)
    assert not out.get("none") and out.get("pressed"), out
    assert out["rad"] == out["st"] == "10px"  # 모서리 = --r-md
    assert out["pad"] == "8px 12px"  # 산출물 화면 줄과 같은 안쪽 여백
    assert abs(out["r"]["l"] - (out["list"]["l"] + out["listPadL"])) <= 1, out
    assert abs(out["r"]["r"] - (out["list"]["r"] - out["listPadR"])) <= 1, out
    assert out["sm"] and out["b"] and out["sm"]["t"] >= out["b"]["b"] - 1, out  # 정보는 파일 이름 아래
    assert out["smOver"] is False or out["smWrap"] in ("anywhere", "break-word"), out  # 잘리지 않거나 줄바꿈 허용
    assert out["smColor"] == out["color"], out  # 고른 줄 남색 위에서도 읽힌다
    assert out["chip"] and abs(out["chip"]["r"] - (out["r"]["r"] - 12)) <= 1, out  # 칩은 줄 오른쪽 끝


# ---------------------------------------------------------------- A1·A2
def _docs(demo):
    br = demo["br"]
    return _js(br, _rect(None) + """
      var t=document.querySelector('.dsheet table.sheet');
      if(!t)return {none:true, text:document.querySelector('.main')?document.querySelector('.main').innerText.slice(0,200):''};
      var s=getComputedStyle(t), c=t.querySelector('td'), h=t.querySelector('th'), cs=getComputedStyle(c), hs=getComputedStyle(h);
      var lbl=document.querySelector('.dres > .eb'), ds=t.closest('.dsheet'), dask=document.querySelector('.dask');
      var root=getComputedStyle(document.documentElement);
      return {coll:s.borderCollapse, spacing:s.borderSpacing, bw:parseFloat(s.borderTopWidth), radius:s.borderTopLeftRadius, overflow:s.overflow,
        cellPad:cs.padding, cellFs:parseFloat(cs.fontSize), cellLh:parseFloat(cs.lineHeight),
        cellBorder:[parseFloat(cs.borderTopWidth),parseFloat(cs.borderBottomWidth),parseFloat(cs.borderLeftWidth),parseFloat(cs.borderRightWidth)],
        headBg:hs.backgroundColor, headFw:hs.fontWeight, headFs:parseFloat(hs.fontSize), panel:root.getPropertyValue('--c-panel').trim(),
        labelGap:lbl&&ds?Math.round(ds.getBoundingClientRect().top-lbl.getBoundingClientRect().bottom):null,
        inputGap:ds&&dask?Math.round(dask.getBoundingClientRect().top-ds.getBoundingClientRect().bottom):null};
    """)


def test_A1_A2_output_table_shape(demo):
    _open(demo, "/docs", width=1440, side="0")
    out = _docs(demo)
    assert not out.get("none"), f"산출물 화면에 미리보기 표가 없음: {out.get('text')}"
    assert out["coll"] == "separate" and out["spacing"] == "0px" and out["radius"] == "10px" and out["overflow"] == "hidden"
    assert 1 <= out["bw"] <= 1.6  # 바깥 1.5px --bd(헤드리스 dpr1 은 1px)
    assert out["cellPad"] == "10px 16px" and out["cellFs"] == 13 and abs(out["cellLh"] - 19.5) <= 0.6
    assert out["cellBorder"][0] == 0 and out["cellBorder"][2] == 0 and out["cellBorder"][3] == 0  # 세로선 없음
    assert out["cellBorder"][1] == 1  # 가로선 1px --bd2
    assert out["headBg"] == "rgb(239, 231, 216)" and out["headFw"] == "600" and out["headFs"] == 13  # 머리 줄 --surface 13/600
    assert out["labelGap"] == 8 and out["inputGap"] == 24


# ---------------------------------------------------------------- A3
def test_A3_one_line_input_is_48(demo):
    br = demo["br"]
    _open(demo, "/docs", width=1440, side="0")
    out = _js(br, _rect(None) + """
      var comp=document.querySelector('.dask .comp');if(!comp)return {none:true};
      var s=getComputedStyle(comp), b=comp.querySelector('button');
      return {h:r(comp).h, pl:parseFloat(s.paddingLeft), pr:parseFloat(s.paddingRight), btn:r(b).h,
        rightGap:Math.round(comp.getBoundingClientRect().right-b.getBoundingClientRect().right), textarea:false};
    """)
    assert not out.get("none")
    assert out["h"] == 48 and out["pl"] == 16 and out["pr"] == 8
    assert out["btn"] == 32 and out["rightGap"] in (8, 9, 10)  # 안 버튼 32px, 오른쪽 8px(테두리 1px 포함)
    # 여러 줄 입력칸(textarea)은 그대로
    _open(demo, "/new", width=1440, side="0")
    ta = _js(br, _rect(None) + """
      var comp=document.querySelector('.comp:has(textarea)');if(!comp)return {none:true, comps:[].map.call(document.querySelectorAll('.comp'),function(c){return c.className;})};
      return {h:r(comp).h, pl:parseFloat(getComputedStyle(comp).paddingLeft)};
    """)
    if not ta.get("none"):
        assert ta["h"] >= 40 and ta["pl"] == 12  # cozy 기본값 그대로(48·16 으로 키우지 않는다)


# ---------------------------------------------------------------- 판정 함수 단위 시험(브라우저 없이)
def test_left_ring_rule_flags_number_left_on_row():
    from checker.tests.console_ui import rules

    tok = {"--c-primary-fill": "#24304A", "--c-warning-line": "#9C7220", "--c-danger-line": "#B4513F", "--c-neutral-active": "#DDD2BE"}
    item = {"pct": "31%", "cls": "", "aria": "기억 31%", "title": "기억 31% · 세션", "role": "img", "ctx": False,
            "avW": 34, "avH": 40,
            "svg": {"w": 46, "h": 52, "rx": "13", "sw": 3, "pathLen": "100", "cap": "round", "dash": "31 100", "track": "#DDD2BE", "arc": "#24304A"}}
    m = {"visual": {"leftList": {"rows": 1, "rings": 1, "ctx": 1, "items": [item]}, "tokens": tok}}
    hits = rules.x_ring_1_left([("post-light", 1440, "X-post-insp-ctx", m)])
    assert hits and any(".po-ctx" in h.value for h in hits)


# ---------------------------------------------------------------- 검토 지적 반영(S1·L2·L1)
def test_S1_legend_follows_partial_line(demo):
    br = demo["br"]
    _open(demo, "/s/d1", width=1440, side="0")
    out = _js(br, """
      var partial=document.querySelector('[data-chat-partial]'), leg=document.querySelector('[data-r=legend]');
      return {partial:!!partial, leg:!!leg, marks:!!(leg&&leg.querySelector('.po-marks')),
        sameParent:!!(partial&&leg&&partial.parentNode===leg.parentNode),
        next:!!(partial&&leg&&partial.nextElementSibling===leg),
        legParent:leg&&leg.parentNode?leg.parentNode.className:null, partialParent:partial&&partial.parentNode?partial.parentNode.className:null};
    """)
    assert out["partial"] and out["leg"] and out["marks"], out
    assert out["sameParent"] and out["next"], out  # 범례가 첫 안내 줄 바로 다음 형제


def test_L2_chip_tooltip_shows_on_row_link_focus(demo):
    br = demo["br"]
    _open(demo, "/s/d2", width=1440, side="0")
    br.call("Emulation.setFocusEmulationEnabled", enabled=True)  # 헤드리스 탭은 창 초점이 없어 focus() 가 focusin 을 안 낸다
    out = _js(br, """
      var el=document.querySelector('.po-ptag'); if(!el) return {none:true};
      var row=el.closest('a'); if(!row) return {norow:true};
      el.style.maxWidth='40px';
      row.focus();
      var focused=document.activeElement===row;
      return new Promise(function(res){setTimeout(function(){
        var t=document.querySelector('.po-tip');
        var got={none:false,focused:focused,has:!!t,text:t?t.textContent:null,title:el.getAttribute('title')};
        row.blur();
        setTimeout(function(){got.gone=!document.querySelector('.po-tip');res(got);},80);
      },380);});
    """)
    assert not out.get("none") and not out.get("norow"), out
    assert out["focused"]  # 칩이 아니라 줄 링크가 초점을 받는다
    assert out["has"] and out["text"] == out["title"]  # 300ms 뒤 잘린 칩의 전체 이름
    assert out["gone"]  # 초점이 빠지면 사라진다


def test_L1_split_hidden_when_stacked(demo):
    br = demo["br"]
    _open(demo, "/s/d2", width=760, side="0")
    out = _js(br, _rect(None) + """
      var sp=document.querySelector('.po-split'), shell=document.querySelector('.shell');
      var disp=sp?getComputedStyle(sp).display:null;
      if(sp) sp.focus();
      return {disp:disp, r:sp?r(sp):null, focused:document.activeElement===sp, shellDisp:shell?getComputedStyle(shell).display:null};
    """)
    assert out["shellDisp"] == "block"  # 목록·본문이 쌓이는 폭
    assert out["disp"] == "none"
    assert out["r"] is None or (out["r"]["w"] == 0 and out["r"]["h"] == 0)
    assert out["focused"] is False  # 초점을 받지 않는다


def test_L1_list_width_clamped_on_1024(demo):
    br = demo["br"]
    _open(demo, "/s/d2", width=1024, side="0", list_w=480)
    out = _js(br, _rect(None) + """
      var sp=document.querySelector('.po-split');
      var sg=document.querySelector('.po-sgrid'), talk=sg&&sg.children[0];
      return {side:r(document.querySelector('.side')).w, now:sp.getAttribute('aria-valuenow'), max:sp.getAttribute('aria-valuemax'),
        min:sp.getAttribute('aria-valuemin'), varW:document.querySelector('#app').style.getPropertyValue('--po-list-w'),
        stored:localStorage.getItem('bh-list-w'), page:r(document.querySelector('.po-sess')).w, talk:talk?r(talk).w:null};
    """)
    assert out["side"] == 280  # 1024 에서는 목록을 넓혀도 대화 칸을 줄이지 않도록 최소 폭으로 묶는다
    assert (out["now"], out["max"], out["min"]) == ("280", "280", "280")
    assert out["varW"] == "280px" and out["stored"] == "480"  # 저장값은 그대로 두고 보이는 폭만 묶는다
    assert out["talk"] >= 210  # 20px 까지 짓눌리던 대화 칸이 목록 280 일 때의 폭(약 220)을 지킨다
    _open(demo, "/s/d2", width=1440, side="0", list_w=480)
    wide = _js(br, _rect(None) + "return {side:r(document.querySelector('.side')).w, talk:r(document.querySelector('.po-sgrid').children[0]).w};")
    assert wide["side"] == 480 and wide["talk"] >= 280  # 넓은 화면에서는 저장한 480 그대로, 대화 칸 280 이상


def test_L1_list_width_written_only_when_user_changes(demo):
    br = demo["br"]
    _open(demo, "/s/d2", width=1440, side="0")  # 저장값 없이 연다
    out = _js(br, _rect(None) + """
      var stored=localStorage.getItem('bh-list-w');
      var sp=document.querySelector('.po-split'), b=sp.getBoundingClientRect();
      sp.dispatchEvent(new PointerEvent('pointerdown',{clientX:b.left+6,clientY:b.top+10,button:0,bubbles:true}));
      document.dispatchEvent(new PointerEvent('pointercancel',{bubbles:true}));
      document.dispatchEvent(new PointerEvent('pointermove',{clientX:b.left+6+50,clientY:b.top+10,bubbles:true}));
      return {stored:stored, dragging:sp.getAttribute('data-dragging'), now:sp.getAttribute('aria-valuenow'), storedAfter:localStorage.getItem('bh-list-w')};
    """)
    assert out["stored"] is None  # 다시 그릴 때 저장소에 쓰지 않는다
    assert out["dragging"] is None and out["now"] == "280"  # pointercancel 뒤 pointermove 는 끌지 않는다
    assert out["storedAfter"] is None
