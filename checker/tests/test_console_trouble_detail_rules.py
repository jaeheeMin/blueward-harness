"""2026-12-02 사용자 지시(팀 기록 상세 규칙 적용): Cozy Office 팀 기록 한 건 화면(/troubles/<저장소>/<번호>) 실측 시험.

- 카드 이름(요약 · 이력 · 내 이야기 더하기 · 관련 PR · 비슷한 기록)은 h2 16/600 `--c-text`, 카드 글 시작선과 같고 아래 내용과 12(R-TYPE-3)
- 요약은 라벨(12/600 muted) 위 · 값(14/400) 아래 한 단(설정 화면 .po-kv), 항목 사이 12. 증상은 칸 폭 코드 블록(줄바꿈 그대로, 한글은 본문 글꼴)
- 이력은 [날짜 · 쓴 사람] [점] [글] 세 칸 격자: 칸마다 시작선 하나, 세 칸 첫 줄 세로 가운데 차 ≤ 1px
- 관련 PR 은 상자 없이 라벨 위 · 값 아래, 카드 밖으로 넘치는 것 없음, [PR 열기] 보조 sm 32 카드 오른쪽 끝(위 내용과 16, R-BTN-3)
- 내 이야기 더하기: 종류는 Segmented(라디오), 글 칸 ≥ 80, 힌트는 칸 바로 아래 8 · 같은 시작선(C-SESS-7), [올리기] 주 sm 32 오른쪽 끝 · 위 힌트와 16,
  비었을 때 비활성 색(R-BTN-2, opacity 금지), 글 칸 초점은 고리 없이 테두리 primary 선(R-STATE-2 예외)
- 머리 칩은 모두 24px, 긴 PR 제목은 칩 안 말줄임 + title
- 390 폭 넘침 없음, 엠대시 없음, Sauce 는 종전 구조
"""
from __future__ import annotations

import os
import socket
import time

import pytest

PATH = "/troubles/example/public-cloud/842"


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
        msg = "검사 못 함: 헤드리스 브라우저가 없어 팀 기록 상세 실측을 건너뜀(통과 아님)"
        if _ci():
            pytest.fail(msg)
        pytest.skip(msg)
    port = _free_port()
    url, stop = start_demo(port, tmp_path_factory.mktemp("demo_trouble_detail"))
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
            br.evaluate("localStorage.setItem('bh-theme','post')")
            br.__exit__(None, None, None)
    finally:
        stop()


def _open(demo, *, width=1440, height=2200, mode="light", theme="post"):
    br = demo["br"]
    br.set_viewport(width, height)
    br.evaluate(f"localStorage.setItem('bh-theme','{theme}');localStorage.setItem('bh-mode','{mode}');localStorage.setItem('bh-side','0');")
    br.goto(demo["base"] + PATH)
    for _ in range(40):
        if br.evaluate("!!document.querySelector('.tb-page .tb-split')"):
            break
        time.sleep(0.25)
    time.sleep(0.6)


def _js(br, script):
    return br.evaluate("(function(){" + script + "})()")


_HELP = """
function r(e){var b=e.getBoundingClientRect();return {l:b.left,r:b.right,t:b.top,b:b.bottom,w:b.width,h:b.height,cy:b.top+b.height/2};}
function tok(n){var d=document.createElement('i');d.style.color='var('+n+')';document.body.appendChild(d);var c=getComputedStyle(d).color;d.remove();return c;}
function bgTok(n){var d=document.createElement('i');d.style.background='var('+n+')';document.body.appendChild(d);var c=getComputedStyle(d).backgroundColor;d.remove();return c;}
function inner(e){var b=e.getBoundingClientRect(), cs=getComputedStyle(e);return {l:b.left+parseFloat(cs.borderLeftWidth)+parseFloat(cs.paddingLeft), r:b.right-parseFloat(cs.borderRightWidth)-parseFloat(cs.paddingRight)};}
function card(name){return [].slice.call(document.querySelectorAll('.tb-page .lt')).filter(function(c){var h=c.querySelector(':scope > h2.po-tb-h');return h&&h.textContent===name;})[0];}
function line1(e){var rg=document.createRange();rg.selectNodeContents(e);var rs=rg.getClientRects();return rs.length?rs[0]:e.getBoundingClientRect();}
"""


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_card_headings_are_h2_16_600(demo, mode):
    br = demo["br"]
    _open(demo, mode=mode)
    m = _js(br, _HELP + """
      var text=tok('--c-text');
      return {eb:document.querySelectorAll('.tb-page .lt > span.eb').length, hs:[].slice.call(document.querySelectorAll('.tb-page .lt > h2.po-tb-h')).map(function(h){
        var cs=getComputedStyle(h), c=h.parentNode, nx=h.nextElementSibling;
        return {t:h.textContent, fs:cs.fontSize, fw:cs.fontWeight, lh:cs.lineHeight, c:cs.color===text, dx:r(h).l-inner(c).l, gap:nx?r(nx).t-r(h).b:12};})};
    """)
    assert m["eb"] == 0, "카드 이름을 12px 눈썹 글로 두지 않는다"
    assert [x["t"] for x in m["hs"]] == ["요약", "이력", "내 이야기 더하기", "관련 PR", "비슷한 기록"], m
    for x in m["hs"]:
        assert (x["fs"], x["fw"]) == ("16px", "600") and abs(float(x["lh"][:-2]) - 22.4) < 0.5 and x["c"], x
        assert abs(x["dx"]) <= 0.5, "카드 글 시작선"
        assert abs(x["gap"] - 12) <= 0.5, x


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_summary_label_above_value_and_code_block(demo, mode):
    br = demo["br"]
    _open(demo, mode=mode)
    m = _js(br, _HELP + """
      var c=card('요약'), muted=tok('--c-text-muted'), text=tok('--c-text'), list=c.querySelector('.po-kvlist');
      var its=[].slice.call(list.querySelectorAll(':scope > .po-kv')).map(function(e){var k=e.querySelector('.po-kv-k'), v=k.nextElementSibling, ck=getComputedStyle(k), cv=getComputedStyle(v);
        return {k:k.textContent, kfs:ck.fontSize, kfw:ck.fontWeight, km:ck.color===muted, tag:v.tagName, vfs:cv.fontSize, vfw:cv.fontWeight, vt:cv.color===text, vm:cv.color===muted,
          kb:r(k).b, vt2:r(v).t, dx:r(v).l-r(k).l, t:r(e).t, b:r(e).b, vw:r(v).w};});
      var code=c.querySelector('pre.po-tb-code'), cc=getComputedStyle(code);
      return {old:c.querySelectorAll('.set, .tb-sym').length, lw:r(list).w, its:its, code:{ws:cc.whiteSpace, ls:cc.letterSpacing, ff:cc.fontFamily, fs:cc.fontSize, lines:code.textContent.split('\\n').length,
        bg:cc.backgroundColor===bgTok('--c-panel'), w:r(code).w}};
    """)
    assert m["old"] == 0, "이름 칸 · 값 칸 두 칸 줄(.set)을 쓰지 않는다"
    its = m["its"]
    assert [x["k"] for x in its] == ["증상", "원인", "해결 방법"], its
    for x in its:
        assert (x["kfs"], x["kfw"], x["km"]) == ("12px", "600", True), x
        assert x["kb"] <= x["vt2"] and abs(x["dx"]) <= 0.5, "라벨 위 · 값 아래, 시작선 하나"
    assert (its[1]["vfs"], its[1]["vfw"], its[1]["vt"]) == ("14px", "400", True), its[1]
    assert (its[2]["vfs"], its[2]["vm"]) == ("12px", True), "값이 없다는 안내는 힌트(12 muted)"
    for a, b in zip(its, its[1:]):
        assert abs((b["t"] - a["b"]) - 12) <= 0.5, "항목 사이 12"
    c = m["code"]
    assert its[0]["tag"] == "PRE" and c["ws"] == "pre-wrap" and c["lines"] == 2 and c["fs"] == "13px" and c["bg"], c
    assert c["ls"] in ("normal", "0px"), c
    assert c["ff"].startswith('"JetBrains Mono"') and "Pretendard" in c["ff"] and "monospace" not in c["ff"], "한글은 본문 글꼴로(고정폭 한글 대체 글꼴 금지)"
    assert abs(c["w"] - m["lw"]) <= 0.5, "코드 블록은 칸 폭"


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_history_grid_one_line(demo, mode):
    br = demo["br"]
    _open(demo, mode=mode)
    m = _js(br, _HELP + """
      var muted=tok('--c-text-muted'), text=tok('--c-text');
      return {old:card('이력').querySelectorAll('.tl').length, rows:[].slice.call(card('이력').querySelectorAll(':scope > .po-tl')).map(function(row){
        var d=row.querySelector('.po-tl-date'), w=row.querySelector('.po-tl-who'), dot=row.querySelector('.po-tl-dot'), body=row.querySelector('.po-tl-body'), first=body.firstElementChild,
          tx=row.querySelector('.po-tl-text'), cd=getComputedStyle(d), cw=getComputedStyle(w), ct=getComputedStyle(tx);
        var fc=first.querySelector('[data-ui="chip"]')||first;
        return {dl:r(d).l, dotl:r(dot).l, bl:r(body).l, dcy:line1(d).top+line1(d).height/2, dotcy:r(dot).cy, fcy:fc===tx?line1(tx).top+line1(tx).height/2:r(fc).cy,
          d:[cd.fontSize,cd.fontWeight,cd.color===text], w:[cw.fontSize,cw.fontWeight,cw.color===muted], t:[ct.fontSize,ct.fontWeight,ct.color===text], dot:[r(dot).w,r(dot).h]};})};
    """)
    rows = m["rows"]
    assert m["old"] == 0 and len(rows) == 4, m
    for key in ("dl", "dotl", "bl"):
        assert max(x[key] for x in rows) - min(x[key] for x in rows) <= 0.5, f"{key} 시작선 하나"
    for x in rows:
        assert x["d"] == ["12px", "600", True] and x["w"] == ["12px", "400", True] and x["t"] == ["14px", "400", True], x
        assert x["dot"] == [8, 8], x
        assert abs(x["dcy"] - x["dotcy"]) <= 1 and abs(x["fcy"] - x["dotcy"]) <= 1, f"세 칸 첫 줄 가운데 한 선: {x}"


def test_history_resolve_button_sm_right(demo):
    br = demo["br"]
    _open(demo)
    m = _js(br, _HELP + """
      var b=card('이력').querySelector('button.tb-small'), g=b.parentNode, body=g.parentNode, prev=g.previousElementSibling;
      return {h:r(b).h, v:b.getAttribute('data-variant'), s:b.getAttribute('data-size'), br:r(b).r, cr:r(body).r, gap:r(g).t-r(prev).b};
    """)
    assert round(m["h"]) == 32 and m["v"] == "primary" and m["s"] == "sm", m
    assert abs(m["br"] - m["cr"]) <= 0.5 and abs(m["gap"] - 16) <= 0.5, m


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_pr_card_no_boxes_no_overflow(demo, mode):
    br = demo["br"]
    _open(demo, mode=mode)
    m = _js(br, _HELP + """
      var c=card('관련 PR'), box=inner(c), muted=tok('--c-text-muted');
      var bad=[].slice.call(c.querySelectorAll('*')).filter(function(e){var b=r(e);return b.w>0 && (b.r>box.r+0.5 || b.l<box.l-0.5 || e.scrollWidth>e.clientWidth+1 && getComputedStyle(e).overflow!=='visible');}).map(function(e){return e.className||e.tagName;});
      var kv=[].slice.call(c.querySelectorAll('.po-kv')).map(function(e){var k=e.querySelector('.po-kv-k'), v=k.nextElementSibling;
        return {k:k.textContent, v:v.textContent, km:getComputedStyle(k).color===muted, kfs:getComputedStyle(k).fontSize, below:r(k).b<=r(v).t, dx:r(v).l-r(k).l,
          bw:getComputedStyle(e).borderTopWidth};});
      var name=c.querySelector('.po-tb-prname'), cn=getComputedStyle(name);
      var b=c.querySelector('a[data-ui="button"], .ui-btn'), g=b.parentNode, prev=g.previousElementSibling;
      return {rows:c.querySelectorAll('.tb-row').length, bad:bad, kv:kv, name:[cn.fontSize, cn.fontWeight], b:{t:b.textContent, h:r(b).h, v:b.getAttribute('data-variant'), s:b.getAttribute('data-size'),
        fs:getComputedStyle(b).fontSize, r:r(b).r, cr:box.r, gap:r(g).t-r(prev).b}};
    """)
    assert m["rows"] == 0 and not m["bad"], m
    assert m["name"] == ["14px", "600"], m
    assert [x["k"] for x in m["kv"]] == ["상태", "검사"], m
    for x in m["kv"]:
        assert x["km"] and x["kfs"] == "12px" and x["below"] and abs(x["dx"]) <= 0.5 and x["bw"] == "0px", x
    b = m["b"]
    assert b["t"] == "PR 열기" and round(b["h"]) == 32 and b["v"] == "secondary" and b["s"] == "sm" and b["fs"] == "13px", b
    assert abs(b["r"] - b["cr"]) <= 0.5 and abs(b["gap"] - 16) <= 0.5, b


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_compose_segmented_hint_and_submit(demo, mode):
    br = demo["br"]
    _open(demo, mode=mode)
    m = _js(br, _HELP + """
      var c=card('내 이야기 더하기'), box=inner(c), seg=c.querySelector('[data-ui="segmented"]'), ta=c.querySelector('textarea'), hint=c.querySelector('.po-tb-hint'),
        b=c.querySelector('[data-ui="button-group"] .ui-btn'), g=b.parentNode, cs=getComputedStyle(b), ch=getComputedStyle(hint);
      return {role:seg&&seg.getAttribute('role'), radios:seg?[].slice.call(seg.querySelectorAll('[role="radio"]')).map(function(x){return x.textContent+':'+x.getAttribute('aria-checked');}):[],
        qopt:c.querySelectorAll('.qopt').length, tah:r(ta).h, hgap:r(hint).t-r(ta).b, hdx:r(hint).l-r(ta).l, hint:[ch.fontSize, ch.fontWeight, ch.color===tok('--c-text-muted')],
        b:{t:b.textContent, h:r(b).h, v:b.getAttribute('data-variant'), s:b.getAttribute('data-size'), dis:b.disabled, bg:cs.backgroundColor===bgTok('--c-disabled-bg'), op:cs.opacity, r:r(b).r},
        cr:box.r, ggap:r(g).t-r(hint).b, last:c.lastElementChild===g};
    """)
    assert m["role"] == "radiogroup" and m["radios"] == ["시도해 봤어요:false", "해결 후보:true", "해결됐어요:false"] and m["qopt"] == 0, m
    assert m["tah"] >= 80, m
    assert abs(m["hgap"] - 8) <= 0.5 and abs(m["hdx"]) <= 0.5 and m["hint"] == ["12px", "400", True], m
    b = m["b"]
    assert b["t"] == "올리기" and round(b["h"]) == 32 and b["v"] == "primary" and b["s"] == "sm", b
    assert b["dis"] and b["bg"] and b["op"] == "1", "비었을 땐 비활성 색(opacity 아님)"
    assert m["last"] and abs(b["r"] - m["cr"]) <= 0.5 and abs(m["ggap"] - 16) <= 0.5, m
    # 글을 쓰면 켜지고 힌트가 바뀐다 · 글 칸 초점은 고리 없이 테두리 primary 선
    br.call("Emulation.setFocusEmulationEnabled", enabled=True)  # 헤드리스 창은 포커스가 없어 :focus 가 안 걸린다
    f = _js(br, _HELP + """
      var c=card('내 이야기 더하기'), ta=c.querySelector('textarea'), b=c.querySelector('[data-ui="button-group"] .ui-btn');
      ta.focus(); ta.value='공개 API 로 바꿔 봤어요'; ta.dispatchEvent(new Event('input', {bubbles:true}));
      var cs=getComputedStyle(ta), out={dis:b.disabled, hint:c.querySelector('.po-tb-hint').textContent, ol:cs.outlineStyle, bc:cs.borderTopColor===tok('--c-primary-line')};
      ta.value=''; ta.dispatchEvent(new Event('input', {bubbles:true})); ta.blur(); return out;
    """)
    assert f["dis"] is False and "적으면" not in f["hint"], f
    assert f["ol"] == "none" and f["bc"], f


def test_compose_kind_pick_keeps_text(demo):
    br = demo["br"]
    _open(demo)
    m = _js(br, _HELP + """
      var c=card('내 이야기 더하기'), ta=c.querySelector('textarea'); ta.value='남길 글'; ta.dispatchEvent(new Event('input', {bubbles:true}));
      [].filter.call(c.querySelectorAll('[role="radio"]'), function(x){return x.textContent==='시도해 봤어요';})[0].click();
      c=card('내 이야기 더하기');
      return {checked:c.querySelector('[role="radio"][aria-checked="true"]').textContent, text:c.querySelector('textarea').value, hint:c.querySelector('.po-tb-hint').textContent};
    """)
    assert m["checked"] == "시도해 봤어요" and m["text"] == "남길 글" and m["hint"].startswith("'시도해 봤어요'"), m


@pytest.mark.parametrize("width", [1440, 390])
def test_head_chips_one_size_and_pr_title_truncates(demo, width):
    br = demo["br"]
    _open(demo, width=width, height=3200)
    m = _js(br, _HELP + """
      var meta=document.querySelector('.tb-meta'), chips=[].slice.call(meta.querySelectorAll('[data-ui="chip"]')), pc=meta.querySelector('.po-tb-prchip'), tr=pc.querySelector('.po-tb-trunc');
      var full=tr.textContent, ok={title:pc.getAttribute('title'), text:full};
      tr.textContent=full+' 아주 긴 PR 제목이 붙어 칩이 머리 줄 폭을 넘을 만큼 길어진 경우를 흉내 내는 글이에요 아주 긴 PR 제목이 붙어 칩이 머리 줄 폭을 넘을 만큼';  // 긴 제목이면 칩 안에서 말줄임
      return {title:ok.title, text:ok.text, hs:chips.map(function(c){return Math.round(r(c).h);}), fs:chips.map(function(c){return getComputedStyle(c).fontSize;}),
        ell:getComputedStyle(tr).textOverflow, cut:tr.scrollWidth>tr.clientWidth+0.5, pr:r(pc).r, mr:r(meta).r};
    """)
    assert len(m["hs"]) == 3 and set(m["hs"]) == {24} and len(set(m["fs"])) == 1, m
    assert m["title"] == m["text"] and m["text"].startswith("PR #812 ") and m["ell"] == "ellipsis", m
    assert m["cut"] and m["pr"] <= m["mr"] + 0.5, "긴 PR 제목은 칩 안에서 말줄임, 머리 줄 밖으로 안 나감"


def test_narrow_no_overflow_and_no_em_dash(demo):
    br = demo["br"]
    _open(demo, width=390, height=4200)
    m = _js(br, _HELP + """
      var page=document.querySelector('.tb-page'), bad=[].slice.call(page.querySelectorAll('*')).filter(function(e){var b=r(e);return b.w>0 && (b.r>r(page).r+0.5 || b.l<r(page).l-0.5);}).map(function(e){return e.className||e.tagName;});
      var cards=[].slice.call(page.querySelectorAll('.tb-split .lt')).map(function(c){return [Math.round(r(c).l), Math.round(r(c).r)];});
      return {bad:bad, page:document.documentElement.scrollWidth<=innerWidth, dash:page.textContent.indexOf('\\u2014')>=0, cards:cards};
    """)
    assert not m["bad"] and m["page"], m
    assert len(set(map(tuple, m["cards"]))) == 1, f"좁은 폭에서 카드 끝선 하나: {m['cards']}"
    assert not m["dash"]


def test_sauce_keeps_old_structure(demo):
    br = demo["br"]
    _open(demo, theme="sauce")
    m = _js(br, "return {po:document.querySelectorAll('.po-tb-h, .po-kv, .po-tl, .po-tb-code').length, eb:document.querySelectorAll('.tb-page .lt > span.eb').length,"
                " rows:document.querySelectorAll('.tb-page .set.tb-set96').length, tl:document.querySelectorAll('.tb-page .tl').length, qopt:document.querySelectorAll('.tb-page .qopt').length};")
    assert m == {"po": 0, "eb": 5, "rows": 3, "tl": 4, "qopt": 3}, m
