"""웹 콘솔 가독성 8번(팀 기록 목록 머리 · 새 기록, 2026-12-01 design studio) 데모 콘솔 실측 시험.

규칙표(rules.md) C-TRB-1~4 의 「확인 방법」 칸마다 시험 하나. 데모 콘솔을 헤드리스 브라우저로 열어 실제 DOM 을 잰다.
브라우저가 없으면 '검사 못 함' 으로 건너뛴다(CI 에서는 실패). 모양 · 틀은 Cozy Office 밝게 · 어둡게, 1440 · 1024 · 390 폭에서 본다.
"""
from __future__ import annotations

import os
import socket
import time

import pytest

MODES = ("light", "dark")
WIDTHS = (1440, 1024, 390)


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
        msg = "검사 못 함: 헤드리스 브라우저가 없어 팀 기록 가독성 실측을 건너뜀(통과 아님)"
        if _ci():
            pytest.fail(msg)
        pytest.skip(msg)
    port = _free_port()
    url, stop = start_demo(port, tmp_path_factory.mktemp("demo_readability_d"))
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


def _open(demo, path, *, width=1440, height=1000, mode="light"):
    br = demo["br"]
    br.set_viewport(width, height)
    br.evaluate("localStorage.setItem('bh-theme','post');" f"localStorage.setItem('bh-mode','{mode}');"
                "localStorage.setItem('bh-side','0');localStorage.removeItem('bh-trouble-draft');")
    br.goto(demo["base"] + path)
    for _ in range(40):
        if br.evaluate("!!document.querySelector('.tb-page h1')"):
            break
        time.sleep(0.15)
    time.sleep(0.6)


def _js(br, script):
    return br.evaluate("(function(){" + script + "})()")


RECT = "function r(e){if(!e)return null;var b=e.getBoundingClientRect();return {l:Math.round(b.left),r:Math.round(b.right),t:Math.round(b.top),b:Math.round(b.bottom),w:Math.round(b.width),h:Math.round(b.height)};}"


# ---------------------------------------------------------------- C-TRB-1
@pytest.mark.parametrize("mode", MODES)
def test_C_TRB_1_list_head_and_new_title_copy(demo, mode):
    br = demo["br"]
    _open(demo, "/troubles", mode=mode)
    head = _js(br, """
      var p=document.querySelector('.tb-page > .ptitle');
      return {eb:p.querySelectorAll('.eb').length, h1:p.querySelector('h1').textContent, line:p.querySelector('.line').textContent,
        stats:[].map.call(document.querySelectorAll('.tb-page .strip > div > .eb'),function(e){return e.textContent;}),
        h1s:document.querySelectorAll('main h1, .main h1').length};
    """)
    assert head["eb"] == 0, "눈썹 글이 남아 있음"
    assert head["h1"] == "문제 해결 기록"
    assert head["line"] == "프로젝트 1곳 · 기록 8건"  # 데모 데이터: 읽은 프로젝트 1곳, 기록 8건
    assert head["stats"] == ["이번 달 기록", "안 풀림", "해결됨", "자주 막히는 단계"]
    assert head["h1s"] == 1

    _open(demo, "/troubles/new", mode=mode)
    new = _js(br, "var p=document.querySelector('.tb-page > .ptitle');return {eb:p.querySelectorAll('.eb').length,h1:p.querySelector('h1').textContent};")
    assert new == {"eb": 0, "h1": "새 기록"}


# ---------------------------------------------------------------- C-TRB-2
@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("width", WIDTHS)
def test_C_TRB_2_write_and_preview_cards_share_one_frame(demo, mode, width):
    br = demo["br"]
    _open(demo, "/troubles/new", width=width, mode=mode)
    got = _js(br, RECT + """
      function probe(w){var i=document.createElement('i');i.style.cssText='display:block;border-top:'+w+' solid';document.body.appendChild(i);var v=getComputedStyle(i).borderTopWidth;i.remove();return v;}
      function frame(c){var s=getComputedStyle(c), hd=c.querySelector('.tb-chead'), hs=getComputedStyle(hd), nm=getComputedStyle(hd.querySelector('h2')),
        bd=getComputedStyle(c.querySelector('.tb-cbody'));
        return {bw:s.borderTopWidth, bs:s.borderTopStyle, rad:s.borderTopLeftRadius, hh:Math.round(hd.getBoundingClientRect().height), hbw:hs.borderBottomWidth,
          hname:nm.fontSize+'/'+nm.fontWeight, pad:bd.paddingTop+' '+bd.paddingRight+' '+bd.paddingBottom+' '+bd.paddingLeft};}
      var w=document.querySelector('.tb-card.tb-write'), p=document.querySelector('.tb-card.tb-preview');
      var form=[].map.call(w.querySelectorAll('.tb-frow .tb-fname'),function(e){return e.textContent;});
      var pv=[].map.call(p.querySelectorAll('.tb-pvrow dt'),function(e){return e.textContent;});
      return {w:frame(w), p:frame(p), wr:r(w), pr:r(p), form:form, pv:pv, names:[w.querySelector('h2').textContent,p.querySelector('h2').textContent],
        doc:document.documentElement.scrollWidth, vw:window.innerWidth, line:probe('var(--line-w)')};
    """)
    # 선 1.5px 는 헤드리스 dpr1 에서 1px 로 그려 계산값도 1px 다. --line-w(1.5px) 로 그린 선과 같은 값인지 보고, 소스 값은 아래 소스 시험이 본다
    line = got["line"]
    want = {"bw": line, "bs": "solid", "rad": "14px", "hh": 48, "hbw": line, "hname": "14px/600", "pad": "20px 24px 20px 24px"}
    assert got["w"] == want and got["p"] == want
    assert got["names"] == ["작성", "미리보기"]
    assert got["pv"] == got["form"] == ["프로젝트", "관련 PR", "단계", "제목", "증상", "원인", "상태", "해결 방법"]
    assert got["doc"] <= got["vw"], "가로 넘침"
    if width >= 1024:  # 나란히: 미리보기 280px 오른쪽, 윗선 같은 높이
        assert got["pr"]["w"] == 280 and got["pr"]["l"] > got["wr"]["r"]
        assert got["pr"]["t"] == got["wr"]["t"]
    else:  # 좁은 폭: 작성 카드 아래로 쌓고, 같은 폭
        assert got["pr"]["t"] > got["wr"]["b"] and got["pr"]["l"] == got["wr"]["l"] and got["pr"]["w"] == got["wr"]["w"]


def test_C_TRB_2_preview_follows_form_values(demo):
    br = demo["br"]
    _open(demo, "/troubles/new")
    _js(br, """var t=document.querySelector('.tb-write input[aria-label="제목"]'); t.value='배포 막힘'; t.dispatchEvent(new Event('input',{bubbles:true}));""")
    time.sleep(0.3)
    got = _js(br, "var o={};[].forEach.call(document.querySelectorAll('.tb-preview .tb-pvrow'),function(r){o[r.querySelector('dt').textContent]=r.querySelector('dd').textContent;});return o;")
    assert got["제목"] == "[기록] 배포 막힘" and got["관련 PR"] == "없음" and got["단계"] == "개발" and got["상태"] == "아직 안 풀림"


# ---------------------------------------------------------------- C-TRB-3
@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("width", WIDTHS)
def test_C_TRB_3_form_rows_label_column_and_one_input_start(demo, mode, width):
    br = demo["br"]
    _open(demo, "/troubles/new", width=width, mode=mode)
    got = _js(br, RECT + """
      var rows=[].slice.call(document.querySelectorAll('.tb-write .tb-frow'));
      return rows.map(function(row,i){var s=getComputedStyle(row), lab=row.querySelector('.tb-flabel'), val=row.querySelector('.tb-fval'),
          hint=row.querySelector('.tb-fhint'), hs=hint&&getComputedStyle(hint), first=val.firstElementChild;
        return {lab:r(lab), val:r(val), first:r(first), name:r(row.querySelector('.tb-fname')), hint:hint?{r:r(hint),font:hs.fontSize+'/'+hs.fontWeight,color:hs.color}:null,
          bt:s.borderTopWidth, pt:s.paddingTop, pb:s.paddingBottom, muted:getComputedStyle(document.documentElement).getPropertyValue('--c-text-muted').trim()};});
    """)
    assert len(got) == 8
    starts = {row["val"]["l"] for row in got}
    assert len(starts) == 1, f"입력칸 시작선이 여럿: {starts}"
    for i, row in enumerate(got):
        assert row["pt"] == "12px" and row["pb"] == "12px"
        assert row["bt"] == ("0px" if i == 0 else "1px")
        if width >= 1024:
            assert row["lab"]["w"] == 120 and row["val"]["l"] > row["lab"]["r"]
        if row["hint"]:
            assert row["hint"]["font"] == "12px/400" and row["hint"]["r"]["t"] >= row["name"]["b"]
            assert row["hint"]["r"]["l"] == row["name"]["l"]
    hints = [row for row in got if row["hint"]]
    assert len(hints) == 3  # 증상 · 원인 · 해결 방법


def test_C_TRB_3_hint_color_is_muted_token(demo):
    br = demo["br"]
    _open(demo, "/troubles/new")
    got = _js(br, """var h=document.querySelector('.tb-write .tb-fhint'), p=document.createElement('i'); p.style.color='var(--c-text-muted)'; document.body.appendChild(p);
      var want=getComputedStyle(p).color; p.remove(); return [getComputedStyle(h).color, want];""")
    assert got[0] == got[1]


# ---------------------------------------------------------------- C-TRB-4
@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("width", WIDTHS)
def test_C_TRB_4_button_row_inside_write_card_with_notice_above(demo, mode, width):
    br = demo["br"]
    _open(demo, "/troubles/new", width=width, mode=mode)
    got = _js(br, RECT + """
      var w=document.querySelector('.tb-card.tb-write'), foot=w.querySelector(':scope > .tb-cfoot'), why=foot.querySelector('.tb-why'),
        btns=[].slice.call(foot.querySelectorAll('button')), p=document.querySelector('.tb-card.tb-preview'), pfoot=p.querySelector(':scope > .tb-cfoot'),
        body=w.querySelector(':scope > .tb-cbody'), cs=getComputedStyle(body);
      return {last:w.lastElementChild===foot, bt:getComputedStyle(foot).borderTopWidth, why:why.textContent, whyR:r(why),
        btns:btns.map(function(b){return {t:b.textContent, r:r(b)};}), card:r(w), foot:r(foot), body:{r:r(body), pr:parseFloat(cs.paddingRight)},
        plast:p.lastElementChild===pfoot, pnote:pfoot.textContent, pnoteR:r(pfoot.querySelector('.tb-pvnote')), pcard:r(p)};
    """)
    assert got["last"] and got["bt"] == "1px"
    assert [b["t"] for b in got["btns"]] == ["취소하기", "임시 저장하기", "GitHub 에 올리기"]
    for b in got["btns"]:
        assert got["card"]["l"] < b["r"]["l"] and b["r"]["r"] < got["card"]["r"] and got["foot"]["t"] <= b["r"]["t"] and b["r"]["b"] <= got["card"]["b"]
        assert b["r"]["h"] == 32
    assert got["btns"][-1]["r"]["r"] == got["body"]["r"]["r"] - round(got["body"]["pr"])  # 버튼은 오른쪽 끝(내용 오른쪽 끝선)
    assert got["why"].startswith("아직 못 올려요.") and got["whyR"]["b"] <= min(b["r"]["t"] for b in got["btns"])
    assert got["whyR"]["h"] <= 18 or width < 1024  # 넓은 폭에서는 한 줄(12/1.5 = 18px)
    assert got["plast"] and "올리면" in got["pnote"] and got["pnote"].endswith("볼 수 있어요.")
    assert got["pnoteR"]["b"] <= got["pcard"]["b"]


def test_C_TRB_2_frame_source_uses_line_w_tokens():
    """헤드리스 dpr1 은 1.5px 를 1px 로 그려 실측으로 1.5 를 가를 수 없다. 틀 선 두께는 소스에서 --line-w(1.5px) 인지 본다."""
    from pathlib import Path
    css = (Path(__file__).resolve().parents[2] / "plugins/harness/console/static/cozy-base.css").read_text(encoding="utf-8")
    card = next(ln for ln in css.splitlines() if ln.startswith(':root[data-theme="post"] .tb-two .tb-card {'))
    head = next(ln for ln in css.splitlines() if ln.startswith(':root[data-theme="post"] .tb-two .tb-chead {'))
    assert "border: var(--line-w) solid" in card and "border-radius: var(--r-lg)" in card
    assert "border-bottom: var(--line-w) solid" in head and "min-height: var(--s-12)" in head


# ---------------------------------------------------------------- 입력칸 초점(2026-12-01 사용자 결정 「입력칸만 남색 테두리」)
@pytest.mark.parametrize("mode", MODES)
def test_input_focus_is_navy_border_without_outer_ring(demo, mode):
    """팀 기록 새 기록 칸과 세션 입력칸: 초점이면 바깥 outline 없이 테두리(겹친 칸은 바깥 상자) 색 = --c-primary-line, 두께 그대로. 버튼은 바깥 고리 그대로."""
    br = demo["br"]
    br.call("Emulation.setFocusEmulationEnabled", enabled=True)  # 헤드리스 창은 포커스가 없어 :focus 가 안 걸린다
    probe = ("function want(){var i=document.createElement('i');i.style.cssText='position:absolute;border:1px solid var(--c-primary-line)';document.body.appendChild(i);"
             "var c=getComputedStyle(i).borderTopColor;i.remove();return c;}")
    check = probe + """
      function look(el, box){var b0=getComputedStyle(box).borderTopWidth, c0=getComputedStyle(box).borderTopColor, h0=box.getBoundingClientRect().height; el.focus();
        var s=getComputedStyle(el), bs=getComputedStyle(box); var o={os:s.outlineStyle, bos:bs.outlineStyle, bc:bs.borderTopColor, c0:c0, want:want(),
          bw:bs.borderTopWidth, b0:b0, dh:Math.round(box.getBoundingClientRect().height-h0), active:document.activeElement===el}; el.blur(); return o;}
    """
    _open(demo, "/troubles/new", mode=mode)
    got = _js(br, check + """
      var out=[].map.call(document.querySelectorAll('.tb-write input.tb-fld, .tb-write textarea.tb-fld'),function(e){return look(e,e);});
      var b=document.querySelector('.tb-write .tb-cfoot button'); b.focus(); var bo=getComputedStyle(b).outlineStyle; b.blur();
      return {fields:out, btn:bo};
    """)
    assert len(got["fields"]) == 5  # 관련 PR · 제목 · 증상 · 원인 · 해결 방법
    for f in got["fields"]:
        assert f["active"] and f["os"] == "none" and f["bc"] == f["want"] and f["bc"] != f["c0"], f
        assert f["bw"] == f["b0"] and f["dh"] == 0, f
    assert got["btn"] == "solid"  # 버튼은 R-STATE-2 바깥 고리 그대로

    _open(demo, "/s/d4", mode=mode)  # 데모에서 입력칸이 열려 있는 세션(d1~d3 은 잠김)
    ses = _js(br, check + """
      var el=[].filter.call(document.querySelectorAll('[data-ui="field-box"] textarea:not([disabled]), [data-ui="field-box"] input:not([disabled])'),function(e){
        var b=e.getBoundingClientRect(); return b.width>40&&b.height>8&&getComputedStyle(e).visibility!=='hidden';})[0];
      if(!el) return null; return look(el, el.closest('[data-ui="field-box"]'));
    """)
    assert ses, "세션 화면에 입력칸이 없음"
    assert ses["active"] and ses["os"] == "none" and ses["bos"] == "none" and ses["bc"] == ses["want"] and ses["bc"] != ses["c0"], ses
    assert ses["bw"] == ses["b0"] and ses["dh"] == 0, ses
