"""웹 콘솔 UI 규칙 실측(UI_RULES.md '실측' 규칙, checker/tests/console_ui/).

- 판정 함수 단위 시험: 가짜 측정값을 넣어 통과·실패를 본다(브라우저 없이, 항상 돈다).
- 전체 실행: 헤드리스 브라우저가 있으면 모든 화면 × 테마 × 폭을 재서 위반 0 을 확인한다. 브라우저가 없으면 '검사 못 함' 으로 건너뛴다(통과 아님).
  지금은 규칙을 적용하는 중이라 위반이 있어도 xfail 이다(strict=False: 위반이 0 이 되면 XPASS 로 알려 준다).
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from checker.tests.console_ui import allow, rules
from checker.tests.console_ui.check import baseline_entries, judge

REPO = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------- 가짜 측정값
def _st(h=40, pad="0px 16px 0px 16px", fs="14px", fw="600", radius="10px", shadow="rgb(0, 0, 0) 0px 2px 0px 0px", bg="rgb(30, 60, 200)", op="1", cursor="pointer"):
    return {"h": h, "pad": pad, "bw": "2px", "bs": "solid", "bc": "rgb(0, 0, 0)", "radius": radius, "shadow": shadow, "bg": bg, "bgimg": "", "color": "rgb(255, 255, 255)",
            "fs": fs, "fw": fw, "td": "none", "op": op, "cursor": cursor}


def _btn(text="확인", group=0, x=0, w=80, st=None, **kw):
    r = {"text": text, "sel": f"div.acts>button.{text}", "cls": "b", "region": "main", "rect": [x, 0, w, (st or _st())["h"]], "group": group, "groupSize": 2, "gap": 8.0, "lg": 0, "rg": 0,
         "align": "right", "pattern": "row-end", "primary": "right", "stretched": False, "grown": False, "iconOnly": False, "card": False, "disabled": False, "filled": True,
         "st": st or _st(), "stDis": None, "linklike": False, "tag": "button", "label": "", "title": "", "inner": text, "svgD": "", "cardSel": "", "cardText": "", "cardPad": None,
         "cardRect": None, "peerLinks": []}
    r.update(kw)
    return r


def _m(rows=None, **sections):
    m = {"meta": {"theme": "post", "mode": "light", "W": 1440, "H": 1000}, "buttons": {"rows": rows or []}, "layout": {"W": 1440}, "visual": {}, "extra": {}}
    for k, v in sections.items():
        m[k].update(v) if isinstance(v, dict) and isinstance(m.get(k), dict) else m.__setitem__(k, v)
    return m


def _rules(vs):
    return {v.rule for v in vs}


# ---------------------------------------------------------------- 판정 단위 시험
def test_every_rule_id_has_a_judge_and_a_description():
    ids = set(rules.ONE) | set(rules.ALL)
    assert ids == set(rules.RULES)


def test_group_with_different_heights_fails_btn_1_and_equal_passes():
    bad = _m([_btn("a", x=0, st=_st(h=41)), _btn("b", x=88, st=_st(h=39))])
    assert any("크기 차이" in v.desc for v in rules.r_btn_1(bad))
    ok = _m([_btn("a", x=0), _btn("b", x=88)])
    assert rules.r_btn_1(ok) == []


def test_button_height_outside_40_32_fails_and_sm_passes():
    assert rules.r_btn_1(_m([_btn(st=_st(h=35.4))]))
    assert rules.r_btn_1(_m([_btn(st=_st(h=32, pad="0px 12px 0px 12px", fs="12px"))])) == []


def test_data_attributes_win_over_measured_shape():
    r = _btn(variant="success", dsize="md")
    assert rules.variant(r) == "success" and rules.size_of(r) == "md"


def test_button_without_shadow_or_ghost_fails_btn_1():
    assert any("그림자 없음" in v.value for v in rules.r_btn_1(_m([_btn(st=_st(shadow="none"))])))
    assert any("ghost" in v.value for v in rules.r_btn_1(_m([_btn(variant="ghost")])))


def test_button_shape_must_be_one_across_variants():
    a = _btn("a", st=_st(shadow="rgb(1, 1, 1) 0px 2px 0px 0px"))
    b = _btn("b", st=_st(shadow="rgb(9, 9, 9) 0px 2px 0px 0px"))  # 색만 다르면 같은 모양
    assert rules.x_btn_1([("post", 1440, "G-1", _m([a, b]))]) == []
    c = _btn("c", st=_st(shadow="rgb(9, 9, 9) 0px 4px 0px 0px"))
    assert rules.x_btn_1([("post", 1440, "G-1", _m([a, c]))])


def test_disabled_primary_does_not_count_as_a_second_filled_button():
    g = [_btn("다시 확인하기", x=0, variant="secondary", disabled=True), _btn("이어 가기", x=88, variant="primary", disabled=True)]
    assert rules.r_btn_3(_m(g)) == []


def test_disabled_keeps_the_shape_and_must_not_use_opacity():
    dis = {"bg": "rgb(1, 1, 1)", "bgimg": "", "bc": "rgb(1, 1, 1)", "bw": "2px", "radius": "10px", "color": "rgb(9, 9, 9)", "op": "0.5", "shadow": "none", "cursor": "pointer", "td": "none"}
    vs = rules.r_btn_2(_m([_btn(stDis=dis)]))
    assert len(vs) == 3  # 그림자 없음, opacity, cursor
    good = dict(dis, op="1", shadow="rgb(5, 5, 5) 0px 2px 0px 0px", cursor="not-allowed")
    assert rules.r_btn_2(_m([_btn(stDis=good)])) == []
    assert rules.r_btn_2(_m([_btn(stDis=dict(good, bw="0px"))]))  # 선 두께가 활성과 다르면 위반


def test_group_must_be_right_aligned_with_8px_gap_and_primary_last():
    assert rules.r_btn_3(_m([_btn("a", x=0, variant="secondary"), _btn("b", x=88, variant="primary", rg=0)])) == []
    g = [_btn("취소", x=0, variant="secondary", rg=300, gap=12.0), _btn("확인", x=92, variant="primary")]
    for r in g:
        r["gap"] = 12.0
        r["rg"] = 300
    vs = rules.r_btn_3(_m(g))
    assert vs and "간격 12" in vs[0].value and "오른쪽 끝에서 300" in vs[0].value
    # 주요 버튼이 마지막이 아니거나 둘이면 위반(success·danger 도 주요)
    assert "맨 오른쪽이 아님" in rules.r_btn_3(_m([_btn("a", x=0, variant="success"), _btn("b", x=88, variant="secondary")]))[0].value
    assert "둘 이상" in rules.r_btn_3(_m([_btn("a", x=0, variant="primary"), _btn("b", x=88, variant="danger")]))[0].value


def test_group_right_edge_must_match_card_inner_edge_or_the_card_above_and_gap_16():
    def grp(**kw):
        a, b = _btn("a", x=0, variant="secondary"), _btn("b", x=88, variant="primary")
        for r in (a, b):
            r.update(kw)
        return _m([a, b])
    card = dict(cardRect=[100, 50, 16, 10, 400, 200], cardPad=[16, 16, 16])
    assert rules.r_btn_3(grp(**card)) == []
    assert "카드 안쪽 끝과 8" in rules.r_btn_3(grp(cardRect=[100, 50, 24, 10, 400, 200], cardPad=[16, 16, 16]))[0].value
    above = {"gap": 16.0, "right": 168.0, "w": 600}
    assert rules.r_btn_3(grp(groupUi="button-group", above=above)) == []
    assert "위 내용 끝선과 24" in rules.r_btn_3(grp(groupUi="button-group", above=dict(above, right=192.0)))[0].value
    assert "간격 4" in rules.r_btn_3(grp(groupUi="button-group", above=dict(above, gap=4.0)))[0].value


def test_underlined_button_mixed_with_buttons_fails_btn_5():
    a = _btn("다른 작업 하러 가기", x=0)
    b = _btn("다시 확인", x=200, linklike=True)
    vs = rules.r_btn_5(_m([a, b]))
    assert len(vs) == 1 and "섞임" in vs[0].value


def test_icon_meaning_table_catches_bell_drawn_as_menu(monkeypatch):
    monkeypatch.setitem(rules.ICON_PATHS, "M4 7h16", "menu")
    r = _btn("알림", iconOnly=True, label="알림", title="알림", svgD="M4 7h16#0", rect=[0, 0, 40, 40])
    vs = rules.r_btn_6(_m([r]))
    assert vs and "menu" in vs[0].desc
    monkeypatch.setitem(rules.ICON_PATHS, "M6 16", "bell")
    ok = _btn("알림", iconOnly=True, label="알림", title="알림", svgD="M6 16#0", rect=[0, 0, 40, 40])
    assert rules.r_btn_6(_m([ok])) == []


def test_icon_button_needs_label_title_and_32_or_40_square():
    r = _btn("x", iconOnly=True, label="", title="", rect=[0, 0, 28, 28])
    got = {v.value for v in rules.r_btn_6(_m([r]))}
    assert {"28x28", "aria-label 없음", "title 없음"} <= got


def _place_btn(text, y, **kw):
    return _btn(text, cardSel="div.q.prcard", cardText="✕ 막혔어요 PR", cardPad=[16, 16, 16], cardRect=[kw.pop("left", 300), y, kw.pop("right", 16), 10, 600, 120],
                pattern=kw.pop("pattern", "row-end"), **kw)


def test_same_meaning_cards_with_different_button_place_fail_across_screens():
    a = _m([_place_btn("검사 탭에서 보기", 16, groupSize=1)])
    b = _m([_place_btn("직접 보기", 90, groupSize=1)])
    hits = rules.x_btn_4([("post-light", 1440, "G-10f", a), ("post-light", 1440, "G-16", b)])
    assert {h.screen for h in hits} == {"G-10f", "G-16"} and all("같은 뜻" in h.desc for h in hits)
    same = rules.x_btn_4([("post-light", 1440, "G-10f", a), ("post-light", 1440, "G-16", a)])
    assert same == []


def test_main_column_under_480_and_floater_offscreen_fail():
    m = _m(layout={"main": {"width": 324.0, "left": 0, "right": 0, "clientW": 324, "scrollW": 324}, "W": 768})
    assert any("480" in v.desc for v in rules.r_layout_5(m))
    f = {"sel": "div.nb-bubble", "text": "알림", "left": 600, "top": 50, "right": 900, "bottom": 140, "W": 768, "H": 1000, "dialog": False, "covers": []}
    assert rules.r_layout_6(_m(extra={"floaters": [f]}))
    assert rules.r_layout_6(_m(extra={"floaters": [dict(f, left=300, right=600)]})) == []


def _pg(width, left, sel="div > div.page.sess.po-sess", max_width="1296px", **kw):
    return dict({"sel": sel, "left": left, "width": width, "maxWidth": max_width, "isState": False}, **kw)


def test_layout5_session_screen_counts_list_plus_body_as_the_wide_width():
    side = {"left": 116, "right": 396}
    ok = _m(layout={"W": 1440, "page": _pg(996, 416), "sideRect": side, "main": {"width": 996}})
    assert rules.r_layout_5(ok) == []  # 280 + 20 + 996 = 1296
    bad = _m(layout={"W": 1440, "page": _pg(900, 416), "sideRect": side, "main": {"width": 900}})
    vs = rules.r_layout_5(bad)
    assert vs and "목록 + 본문" in vs[0].desc and vs[0].value == "1200px"
    # 목록 없는 화면은 본문 폭 자체가 세 값 중 하나여야 한다
    assert rules.r_layout_5(_m(layout={"W": 1440, "page": _pg(996, 416), "sideRect": None, "main": {"width": 996}}))
    assert rules.r_layout_5(_m(layout={"W": 1440, "page": _pg(1296, 116), "sideRect": None, "main": {"width": 1296}})) == []
    # 상태 상자는 목록 옆에 떠도 자기 폭(560)이 본문 폭이다
    box = _m(layout={"W": 1440, "page": _pg(560, 634, sel="div > div.state", max_width="560px", isState=True), "sideRect": side, "main": {"width": 996}})
    assert rules.r_layout_5(box) == []
    # 본문 480 밑은 어느 쪽이든 위반
    assert rules.r_layout_5(_m(layout={"W": 768, "page": _pg(400, 0), "sideRect": None, "main": {"width": 400}}))


def test_type_scale_accepts_the_seven_styles_and_rejects_half_pixels():
    t = {"sel": "p", "role": "본문", "fs": 14.0, "fw": "400", "lh": "22.4px", "ff": "x", "ls": "0", "half": "n", "sample": "a", "n": 1}
    assert rules.r_type_1(_m(visual={"type": [t]})) == []
    assert rules.r_type_1(_m(visual={"type": [dict(t, fs=13.5, lh="21.6px")]}))


def test_token_1_without_tokens_cannot_judge_and_with_tokens_flags_outside_colors():
    colors = [{"color": "rgb(1, 2, 3)", "kind": "bg", "sel": "div.x", "sample": "", "n": 2}]
    assert "토큰 없음" in rules.r_token_1(_m(extra={"colors": colors}))[0].value
    ex = {"colors": colors, "tokenColors": {"--c-primary-fill": "rgb(9, 9, 9)"}}
    assert rules.r_token_1(_m(extra=ex))[0].value == "rgb(1, 2, 3)"
    ex["tokenColors"]["--c-x"] = "rgb(1, 2, 3)"
    assert rules.r_token_1(_m(extra=ex)) == []


def test_allow_table_requires_a_reason_and_removes_only_matching_hits():
    assert allow.validate({("R-BTN-1", "G-01", "x"): " "})
    assert allow.validate({("R-BTN-1", "G-01", "x"): "이유"}) == []
    m = _m([_btn("a", x=0, st=_st(h=41)), _btn("b", x=88, st=_st(h=39))])
    key = "G-01|post-light|1440"
    hits, allowed = judge({key: m}, "R-BTN-1")
    assert hits and not allowed
    table = {("R-BTN-1", "G-01", h.sel): "시험용 이유" for h in hits}
    hits2, allowed2 = judge({key: m}, "R-BTN-1", table)
    assert not hits2 and len(allowed2) == len(hits)


def test_sauce_gets_only_breakage_rules():
    m = _m([_btn("a", x=0, st=_st(h=41)), _btn("b", x=88, st=_st(h=39))])
    hits, _ = judge({"G-01|sauce|1440": m})
    assert not any(h.rule == "R-BTN-1" for h in hits)


# ---------------------------------------------------------------- 선택 컨트롤(R-STATE-1)
def _sel_ctl(kind="option", selected="false", text="고르기", x=0, st=None, look=None, **kw):
    lk = {"bg": "rgb(255, 255, 255)", "color": "rgb(0, 0, 0)", "bc": "rgb(200, 200, 200)", "fw": "400", "inner": ""}
    lk.update(look or {})
    r = _btn(text, x=x, st=st or _st(h=40, fw="400"), selUi=kind, dataUi=kind, selected=selected, selLook=lk, **kw)
    r["group"] = 7
    return r


def test_selection_controls_are_not_button_rules():
    """data-ui 가 option·segment·switch·radio·row-button 인 것은 버튼 높이·그림자·그룹 규칙(R-BTN-1·3·4)에서 빠진다."""
    rows = [_sel_ctl(kind=k, st=_st(h=57, fs="13px", fw="400", radius="6px", shadow="none"), x=i * 100) for i, k in enumerate(rules.SEL_UI)]
    m = _m(rows)
    assert rules.r_btn_1(m) == [] and rules.r_btn_2(m) == [] and rules.r_btn_3(m) == [] and rules.r_btn_4(m) == [] and rules.r_btn_5(m) == []


def test_state_1_selected_look_is_one_and_must_differ_from_unselected():
    on = {"bg": "rgb(36, 48, 74)", "color": "rgb(255, 252, 246)", "bc": "rgb(36, 48, 74)"}
    ok = _m([_sel_ctl(selected="true", look=on), _sel_ctl(selected="true", look=on, x=100), _sel_ctl(selected="false", x=200)])
    assert rules.r_state_1(ok) == []
    two = _m([_sel_ctl(selected="true", look=on), _sel_ctl(selected="true", look={**on, "bg": "rgb(1, 2, 3)"}, x=100)])
    assert any("가지" in v.desc for v in rules.r_state_1(two))
    same = _m([_sel_ctl(selected="true"), _sel_ctl(selected="false", x=100)])
    assert any("같아 보임" in v.desc for v in rules.r_state_1(same))


def test_state_1_needs_aria_state_and_button_height():
    no_aria = _m([_sel_ctl(kind="switch", selected="")])
    assert any("aria" in v.desc for v in rules.r_state_1(no_aria))
    short = _m([_sel_ctl(st=_st(h=30, fw="400"))])
    assert any("높이" in v.desc for v in rules.r_state_1(short))
    sm = _m([_sel_ctl(st=_st(h=32, fw="400"), dsize="sm")])
    assert rules.r_state_1(sm) == []


def test_state_1_look_must_match_across_screens():
    a = {"bg": "rgb(36, 48, 74)", "color": "rgb(255, 252, 246)", "bc": "rgb(36, 48, 74)"}
    ms = [("post-light", 1440, "G-05", _m([_sel_ctl(selected="true", look=a)])), ("post-light", 1440, "G-06", _m([_sel_ctl(selected="true", look={**a, "bg": "rgb(9, 9, 9)"})]))]
    assert any(h.rule == "R-STATE-1" for h in rules.x_state_1(ms))
    assert rules.x_state_1(ms[:1]) == []


def _off(sel="div.nb-bubble.ui-card", text="알림 도착", over=40):
    return {"sel": sel, "text": text, "left": 700, "right": 740 + over, "over": over}


def _sauce(*offs):
    return _m(layout={"W": 768, "offscreen": list(offs)})


def test_sauce_baseline_key_ignores_added_classes_sizes_and_positions():
    a = rules.elem_key("R-LAYOUT-4", "div.nb-wrap > div.nb-bubble", "+40px", "요소가 화면 밖(left 700 right 780) '알림 도착'")
    b = rules.elem_key("R-LAYOUT-4", "div.nb-wrap.ui-x > div.nb-bubble.ui-card.ui-pop", "+52px", "요소가 화면 밖(left 650 right 792) '알림 도착'")
    assert a == b
    assert a != rules.elem_key("R-LAYOUT-4", "div.nb-wrap > button.x", "+40px", "요소가 화면 밖(left 700 right 780) '알림 도착'")  # 요소 역할이 다름
    assert a != rules.elem_key("R-LAYOUT-4", "div.nb-wrap > div.nb-bubble", "+40px", "요소가 화면 밖(left 700 right 780) '다른 글'")  # 글이 다름
    f = lambda v: rules.elem_key("R-LAYOUT-6", "div.nb-bubble", v, "떠 있는 '알림': x")  # noqa: E731
    assert f("가로 화면 밖") != f("세로 화면 밖")


def test_sauce_violation_in_baseline_is_not_a_failure_but_a_new_one_is():
    old = _sauce(_off())
    base = baseline_entries(judge({"G-01|sauce|768": old}, baseline={})[0])
    assert [(e["screen"], e["width"], e["rule"], e["n"]) for e in base] == [("G-01", 768, "R-LAYOUT-4", 1)]
    from collections import Counter
    bl = Counter({(e["screen"], e["width"], e["rule"], e["key"]): e["n"] for e in base})
    # 같은 위반(class 만 늘고 크기가 달라짐)은 기준선 안
    now = _sauce(_off(sel="div.nb-bubble.ui-card.ui-pop", over=52))
    got: list = []
    hits, _ = judge({"G-01|sauce|768": now}, baseline=bl, baselined=got)
    assert hits == [] and len(got) == 1
    # 새 요소, 같은 요소가 하나 더, 다른 화면·폭은 실패
    hits, _ = judge({"G-01|sauce|768": _sauce(_off(), _off(sel="button.go", text="보내기"))}, baseline=bl)
    assert [h.rule for h in hits] == ["R-LAYOUT-4"] and "보내기" in hits[0].desc
    hits, _ = judge({"G-01|sauce|768": _sauce(_off(), _off(sel="div.nb-bubble.b", over=10))}, baseline=bl)
    assert len(hits) == 1
    hits, _ = judge({"G-02|sauce|768": old}, baseline=bl)
    assert len(hits) == 1
    hits, _ = judge({"G-01|sauce|1024": old}, baseline=bl)
    assert len(hits) == 1


def test_sauce_baseline_tolerates_a_reworded_same_element_but_not_an_extra_one():
    from collections import Counter
    base = baseline_entries(judge({"G-12|sauce|768": _sauce(_off(text="합쳐졌어요 구매오더"))}, baseline={})[0])
    bl = Counter({(e["screen"], e["width"], e["rule"], e["key"]): e["n"] for e in base})
    # 문구만 바뀐 같은 요소(같은 화면·폭·규칙·태그·종류)는 기준선 안
    got: list = []
    hits, _ = judge({"G-12|sauce|768": _sauce(_off(text="머지됨 구매오더"))}, baseline=bl, baselined=got)
    assert hits == [] and len(got) == 1
    # 같은 태그·종류가 하나 더 생기면 그 하나는 새 위반
    hits, _ = judge({"G-12|sauce|768": _sauce(_off(text="머지됨 구매오더"), _off(sel="div.nb-bubble.b", text="다른 말풍선"))}, baseline=bl)
    assert len(hits) == 1
    # 글이 같은 요소가 먼저 짝을 얻는다(글만 다른 것이 기준선 자리를 가로채지 않는다)
    base2 = baseline_entries(judge({"G-12|sauce|768": _sauce(_off(sel="div.a", text="가"), _off(sel="div.b", text="나"))}, baseline={})[0])
    bl2 = Counter({(e["screen"], e["width"], e["rule"], e["key"]): e["n"] for e in base2})
    hits, _ = judge({"G-12|sauce|768": _sauce(_off(sel="div.a", text="다"), _off(sel="div.b", text="나"))}, baseline=bl2)
    assert hits == []  # '나' 는 정확히, '다' 는 남은 '가' 자리에
    hits, _ = judge({"G-12|sauce|768": _sauce(_off(sel="div.a", text="다"), _off(sel="div.b", text="나"), _off(sel="div.c", text="가"))}, baseline=bl2)
    assert len(hits) == 1


def test_baseline_does_not_apply_to_post_themes():
    hits, _ = judge({"G-01|post-light|1440": _sauce(_off())}, "R-LAYOUT-4", baseline={})
    assert [h.rule for h in hits] == ["R-LAYOUT-4"]
    from collections import Counter
    key = rules.elem_key("R-LAYOUT-4", "div.nb-bubble", "+40px", "요소가 화면 밖(left 700 right 780) '알림 도착'")
    hits, _ = judge({"G-01|post-light|1440": _sauce(_off())}, "R-LAYOUT-4", baseline=Counter({("G-01", 1440, "R-LAYOUT-4", key): 1}))
    assert len(hits) == 1


def test_committed_sauce_baseline_file_is_readable():
    from checker.tests.console_ui.check import BASELINE_FILE, load_baseline
    assert BASELINE_FILE.exists()
    assert sum(load_baseline().values()) > 0


# ---------------------------------------------------------------- 약속 속성(field-box·picker·badge·illust·toolbar) 판정
def test_token_1_resolves_color_srgb_form_before_comparing_with_the_token_set():
    ex = {"colors": [{"color": "color(srgb 0.0862745 0.105882 0.152941)", "kind": "bg", "sel": "header.top", "sample": "", "n": 1}], "tokenColors": {"--c-bg": "rgb(22, 27, 39)"}}
    assert rules.r_token_1(_m(extra=ex)) == []  # 형식만 다르고 토큰과 같은 값
    ex["colors"][0]["color"] = "color(srgb 0.0862745 0.105882 0.152941 / 0.9)"
    v = rules.r_token_1(_m(extra=ex))
    assert v and v[0].value == "rgba(22, 27, 39, 0.9)"  # 토큰에 없는 값이면 풀린 rgba 로 위반이 남는다(토큰 둘을 섞은 값은 앱이 고칠 일)
    assert rules.norm_color("rgb(1, 2, 3)") == "rgb(1, 2, 3)"


def _form(**kw):
    f = {"ui": "", "sel": "input.x", "tag": "input", "type": "text", "h": 40, "w": 200, "padL": 12, "padR": 12, "radius": 10, "fs": 14, "fw": 400, "bw": 1, "name": "label", "hasPlaceholder": False}
    f.update(kw)
    return f


def test_form_1_field_box_is_judged_on_the_box_and_textarea_box_needs_40_not_80():
    assert rules.r_form_1(_m(extra={"forms": [_form(ui="field-box", tag="textarea", h=40)]})) == []
    assert rules.r_form_1(_m(extra={"forms": [_form(tag="textarea", h=40)]}))  # 그냥 textarea 는 80
    bad = rules.r_form_1(_m(extra={"forms": [_form(ui="field-box", h=24, padL=2, padR=2, radius=0, bw=0)]}))
    assert {"높이 24 (40)", "선 없음"} <= {v.value for v in bad}


def test_form_1_picker_has_its_own_spec_no_border_16_700_height_32_and_4x_padding():
    ok = _form(ui="picker", sel="select.ptop-pick", tag="select", h=32.4, padL=8, padR=28, bw=0, fs=16, fw=700, radius=0)
    assert rules.r_form_1(_m(extra={"forms": [ok]})) == []
    assert any("선 없음" in v.value for v in rules.r_form_1(_m(extra={"forms": [dict(ok, bw=1)]})))
    assert any("16/700" in v.value for v in rules.r_form_1(_m(extra={"forms": [dict(ok, fs=14, fw=400)]})))
    assert any("32 이상" in v.value for v in rules.r_form_1(_m(extra={"forms": [dict(ok, h=30)]})))
    assert any("4 배수" in v.value for v in rules.r_form_1(_m(extra={"forms": [dict(ok, padL=6)]})))
    assert any("이름" in v.value for v in rules.r_form_1(_m(extra={"forms": [dict(ok, name="")]})))


def _badge(**kw):
    b = {"sel": "i.po-st", "text": "✓", "kind": "status", "w": 18, "h": 18, "radius": 999, "fs": 12, "fw": "600", "color": "#fff", "bg": "#0a0"}
    b.update(kw)
    return b


def test_badge_1_status_is_an_18px_circle_and_count_is_a_16px_pill_with_label_text():
    assert rules.r_badge_1(_m(visual={"badge": [_badge(), _badge(kind="count", text="3", w=20, h=16)]})) == []
    assert rules.r_badge_1(_m(visual={"badge": [_badge(w=20, h=20)]}))
    assert rules.r_badge_1(_m(visual={"badge": [_badge(radius=4)]}))
    assert rules.r_badge_1(_m(visual={"badge": [_badge(kind="count", text="3", h=18)]}))
    assert rules.r_badge_1(_m(visual={"badge": [_badge(fs=10)]}))


def test_badge_1_same_symbol_must_be_the_same_color_across_screens():
    a, b = _badge(), _badge(color="#f00", bg="#fee")
    hits = rules.x_badge_1([("post-light", 1440, "G-01", _m(visual={"badge": [a]})), ("post-light", 1440, "G-02", _m(visual={"badge": [b]}))])
    assert hits and all(h.rule == "R-BADGE-1" for h in hits)
    assert rules.x_badge_1([("post-light", 1440, "G-01", _m(visual={"badge": [a]})), ("post-light", 1440, "G-02", _m(visual={"badge": [dict(a)]}))]) == []
    other = _badge(text="✕", color="#f00", bg="#fee")  # 색이 다르면 기호도 다르다
    assert rules.x_badge_1([("post-light", 1440, "G-01", _m(visual={"badge": [a, other]}))]) == []


def test_type_1_badge_text_is_fixed_to_label_style_whatever_the_line_height():
    t = {"sel": "i.po-st", "role": "배지", "fs": 12.0, "fw": "600", "lh": "18px", "ff": "x", "ls": "0", "half": "n", "sample": "✓", "n": 1}
    assert rules.r_type_1(_m(visual={"type": [t]})) == []
    assert rules.r_type_1(_m(visual={"type": [dict(t, fs=11.0)]}))


def _tb(**kw):
    t = {"sel": "div.tools-list[data-ui=toolbar]", "display": "flex", "wrap": "wrap", "jc": "flex-start", "rg": 8, "cg": 8, "dir": "row", "n": 4, "leftOff": 0, "multi": True}
    t.update(kw)
    return t


def test_toolbar_is_judged_by_its_own_spec_and_leaves_the_right_edge_rule():
    tools = [_btn("가", x=0, inToolbar=True, variant="secondary", dsize="sm", st=_st(h=32)), _btn("나", x=0, inToolbar=True, variant="secondary", dsize="sm", st=_st(h=32), rg=300, align="left")]
    assert rules.r_btn_3(_m(tools, extra={"toolbars": [_tb()]})) == []  # 오른쪽 끝에서 떨어져 있어도 도구 줄은 R-BTN-3 그룹이 아니다
    for kw in ({"wrap": "nowrap"}, {"jc": "flex-end"}, {"leftOff": 12}, {"cg": 12}, {"rg": 4}):
        assert rules.r_btn_3(_m(tools, extra={"toolbars": [_tb(**kw)]})), kw
    big = [_btn("가", x=0, inToolbar=True, variant="primary", st=_st(h=40))]
    assert any("secondary sm" in v.desc for v in rules.r_btn_3(_m(big, extra={"toolbars": [_tb()]})))


# ---------------------------------------------------------------- measure.js 조각 시험(브라우저 필요, 없으면 건너뜀)
FRAGMENT = """<!doctype html><meta charset=utf-8><style>
body{margin:0;font:14px/1.6 sans-serif} main.main{display:block;padding:16px}
.q{border:1px solid #888;padding:16px;margin:8px 0;width:400px}
.chip{display:inline-block;padding:0 8px;margin-left:12px;border:1px solid #888}
.back{position:fixed;inset:0;background:rgba(0,0,0,.3)}
.dlg{position:fixed;left:100px;top:100px;width:300px;height:100px;background:#fff}
section.light{border:1px solid #444;padding:16px;margin:8px 0}
</style><main class=main><div class=page>
<div class=q id=c1><span class=chip data-ui=chip>막혔어요</span><p style="margin:0">본문 글</p></div>
<div class=q id=c2><p style="margin:0">본문 글</p></div>
<section class=light id=pan><div class=ask id=inner style="border:1px solid #888;padding:16px"><p>질문</p><button id=b1>보내기</button></div><button id=b2>패널 버튼</button></section>
<button id=under style="position:absolute;left:120px;top:120px;width:100px;height:30px">뒤 버튼</button>
</div></main>
<div class=back><div class=dlg role=dialog aria-modal=true><button id=inb style="position:absolute;left:10px;top:10px;width:100px;height:30px">안 버튼</button></div></div>"""


def _measure_fragment(html):
    import urllib.parse
    from checker.tests.console_mockup.cdp import Browser, find_browser
    exe = find_browser()
    if not exe:
        pytest.skip("검사 못 함: 헤드리스 브라우저가 없어 measure.js 조각 시험을 건너뜀(통과 아님)")
    js = (REPO / "checker/tests/console_ui/measure.js").read_text(encoding="utf-8")
    with Browser(exe) as br:
        br.set_viewport(1000, 800)
        br.goto("data:text/html;charset=utf-8," + urllib.parse.quote(html))
        return br.evaluate(js)


@pytest.fixture(scope="module")
def frag():
    return _measure_fragment(FRAGMENT)


def test_layout7_skips_text_inside_chips_when_finding_the_text_start(frag):
    off = {c["sel"].split("#")[-1].split(".")[0]: c["textX"] - c["x"] for c in frag["layout"]["cards"] if c["textX"] is not None}
    assert off["c1"] == off["c2"]  # 칩('막혔어요') 안 글이 아니라 본문 글로 잰다


def test_layout5_state_box_itself_is_the_body_not_its_glyph():
    m = _measure_fragment("""<!doctype html><meta charset=utf-8><style>main.main{display:block}.state{width:560px;margin:0 auto}.glyph{width:40px;height:40px}</style>
<main class=main><div><div class=state><div class=glyph>!</div><p>연결이 끊겼어요</p></div></div></main>""")
    pg = m["layout"]["page"]
    assert pg["sel"].endswith("div.state") and pg["isState"] and pg["width"] == 560


def test_layout4_does_not_count_overlap_between_dialog_and_screen_behind(frag):
    assert frag["layout"]["overlaps"] == []


def test_btn4_card_skips_panel_and_uses_nearest_card(frag):
    card = {r["text"]: r["cardSel"] for r in frag["buttons"]["rows"]}
    assert card["보내기"] == "div.ask"  # 패널 안 카드
    assert card["패널 버튼"] == ""  # 패널 전체를 카드로 치지 않는다


PROMISES = """<!doctype html><meta charset=utf-8><style>
body{margin:0;font:14px/1.6 sans-serif;background:#fff;color:#000} main.main{display:block;padding:16px}
.box{border:1px solid #888;border-radius:10px;padding:0 11px;height:38px;display:flex;align-items:center;width:300px}
.box input{border:0;outline:0;padding:0;background:transparent;font:14px sans-serif;width:100%}
.sr-only{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
.card{border:1px solid #888;padding:16px;margin:8px 0;width:420px}.wrap{padding:0;margin:8px 0;width:420px}
.eb{font-size:12px} .badge{display:inline-flex;width:18px;height:18px;border-radius:999px;background:#0a0;color:#fff;font:600 12px/18px sans-serif;justify-content:center}
.cnt{display:inline-block;height:16px;padding:0 4px;border-radius:999px;background:#00f;color:#fff;font:600 12px/16px sans-serif}
.dr{display:inline-block;position:relative;width:18px;height:18px;border-radius:999px;background:#0a0}.dr::after{content:"";position:absolute;left:5px;top:5px;width:8px;height:8px;border-radius:50%;background:#fff}
.tl{display:flex;flex-wrap:wrap;gap:8px}
</style><main class=main><div class=page>
<div class=box id=bx data-ui=field-box><input id=in data-ui=field-inner aria-label=검색></div>
<input class=sr-only type=checkbox id=sr aria-label=숨김><input class=sr-only id=sri aria-label=숨김2 value=x>
<div data-ui=illust id=il style="width:40px;height:40px;border-radius:5px;background:rgb(1,2,3);box-shadow:1px 1px 3px rgb(5,6,7)"><span style="display:block;width:10px;height:10px;border-radius:3px;background:rgb(9,8,7)"></span></div>
<span data-ui=illust><span id=ilt style="font:800 21px/1.6 sans-serif">그림글</span></span><span id=nt style="font:800 21px/1.6 sans-serif">밖글</span>
<i class=dr data-ui=badge id=b3></i> <i class=badge data-ui=badge id=b1>✓</i> <b class=cnt data-ui=badge id=b2>3</b>
<div class="card q" id=cd><span class=eb id=eb1>칸 이름</span><p style="margin:0">본문 글</p></div>
<div class=wrap><div class="card q" id=surfless style="border:0;padding:0;background:transparent;width:420px"><p style="margin:0">면 없는 칸</p></div></div>
<div class=tl data-ui=toolbar id=tl><button class="ui-btn tool" data-ui=button data-variant=secondary data-size=sm>가</button><button class="ui-btn tool" data-ui=button data-variant=secondary data-size=sm>나</button></div>
</div></main>"""


@pytest.fixture(scope="module")
def promised():
    return _measure_fragment(PROMISES)


def test_hidden_sr_only_inputs_are_not_measured_for_contrast(promised):
    assert not [c for c in promised["visual"]["cont"] if "sr-only" in c["sel"]]


def test_field_inner_is_skipped_and_field_box_is_measured_as_the_input(promised):
    forms = promised["extra"]["forms"]
    assert [f["ui"] for f in forms if f["sel"].startswith("input#in") or f["ui"] == "field-box"] == ["field-box"]
    box = [f for f in forms if f["ui"] == "field-box"][0]
    assert box["h"] == 40 and box["padL"] == 11 and box["radius"] == 10 and box["bw"] == 1 and box["name"]
    ui_rows = [c for c in promised["visual"]["cont"] if c["kind"] == "ui"]
    assert [c for c in ui_rows if "field-box" in c["sel"] or "div.box" in c["sel"]]  # 선 대비는 바깥 상자로 잰다
    assert not [c for c in ui_rows if c["sel"].startswith("input#in") or c["sel"].startswith("input")]


def test_illust_children_are_not_counted_for_colors_and_radii(promised):
    ex = promised["extra"]
    assert not [c for c in ex["colors"] if c["color"] in ("rgb(1, 2, 3)", "rgb(9, 8, 7)")]
    assert not [r for r in ex["radii"] if r["radius"] in (5, 3)]
    assert not [s for s in ex["shadows"] if "rgb(5, 6, 7)" in s["shadow"]]


def test_badge_is_listed_as_badge_not_as_chip(promised):
    bs = {b["text"]: b for b in promised["visual"]["badge"]}
    assert bs["✓"]["kind"] == "status" and bs["✓"]["w"] == 18 and bs["3"]["kind"] == "count" and bs["3"]["h"] == 16
    assert not [c for c in promised["visual"]["chip"] if c["sample"] in ("✓", "3")]


def test_layout7_skips_cards_without_own_surface_and_counts_plain_eyebrow_as_text(promised):
    cards = {c["text"]: c for c in promised["layout"]["cards"]}
    assert not [t for t in cards if "면 없는 칸" in t]  # 면이 없는 칸은 카드가 아니다
    c = [v for t, v in cards.items() if "칸 이름" in t][0]
    assert c["textX"] - c["x"] == 17  # 안쪽 여백·바탕이 없는 .eb 글이 정렬선(1 + 16)


def test_toolbar_is_measured_with_wrap_gap_and_left_offset(promised):
    tb = promised["extra"]["toolbars"][0]
    assert tb["wrap"] == "wrap" and tb["cg"] == 8 and tb["rg"] == 8 and tb["leftOff"] == 0 and tb["n"] == 2
    assert [r["inToolbar"] for r in promised["buttons"]["rows"]] == [True, True]


# ---------------------------------------------------------------- 전체 실행(브라우저 필요)
def _browser_or_skip():
    # 전체 실측은 10분 넘게 걸려 기본 시험에서 빼고, 화면을 고치는 PR 이 CONSOLE_UI_CHECK=1 로 직접 돌린다(console_mockup 과 같은 방식).
    if os.environ.get("CONSOLE_UI_CHECK") != "1":
        pytest.skip("선택 실행: CONSOLE_UI_CHECK=1 일 때만 전체 실측을 돈다(건너뜀은 통과가 아님)")
    from checker.tests.console_mockup.cdp import find_browser
    if not find_browser():
        pytest.skip("검사 못 함: 헤드리스 브라우저(Chrome·Edge·Chromium)가 없어 UI 실측을 건너뜀(통과 아님)")
    try:
        import openpyxl  # noqa: F401  (시험 콘솔이 xlsx 를 만든다)
    except ImportError:
        pytest.skip("검사 못 함: openpyxl 이 없어 시험 콘솔 상태를 못 만듦(통과 아님)")


@pytest.mark.xfail(strict=False, reason="UI 규칙 적용 중")
def test_console_ui_render_has_no_violations(tmp_path):
    _browser_or_skip()
    p = subprocess.run([sys.executable, "-m", "checker.tests.console_ui.check", "--json", str(tmp_path / "out.json")], cwd=str(REPO), capture_output=True, text=True, timeout=1800)
    assert p.returncode == 0, (p.stdout[-3000:] + p.stderr[-500:])


# ---------------------------------------------------------------- w5tool 오판 바로잡기
def _chip(**kw):
    c = {"sel": "span.tag", "how": "class", "sample": "통과", "padding": "0px 8px", "radius": "999px", "h": 24, "fs": 12, "fw": "600"}
    c.update(kw)
    return c


def test_chip_1_two_value_padding_reads_left_right_correctly():
    assert rules.r_chip_1(_m(visual={"chip": [_chip()]})) == []
    assert rules.r_chip_1(_m(visual={"chip": [_chip(padding="0px 12px")]}))
    assert rules._pads("0px 8px") == [0, 8, 0, 8] and rules._pads("1px 2px 3px") == [1, 2, 3, 2]


def test_btn_3_above_neighbor_uses_border_box_right():
    a, b = _btn("a", x=0, variant="secondary"), _btn("b", x=88, variant="primary")
    gr = 168.0
    for r in (a, b):
        r.update(groupUi="button-group", above={"gap": 16.0, "right": gr, "w": 600})
    assert rules.r_btn_3(_m([a, b])) == []


def test_dialog_2_danger_inside_irreversible_confirm_card_passes():
    r = _btn("이번만 지우기", variant="danger", region="confirm")
    assert rules.r_dialog_2(_m([r])) == []
    r2 = _btn("이번만 지우기", variant="danger", region="main")
    assert rules.r_dialog_2(_m([r2]))


def test_badge_1_dot_is_a_circle_of_8_to_16_without_text():
    ok = _badge(kind="dot", text="", w=12, h=12, fs=14, fw="400")
    assert rules.r_badge_1(_m(visual={"badge": [ok]})) == []
    assert rules.r_badge_1(_m(visual={"badge": [dict(ok, w=20, h=20)]}))
    assert rules.r_badge_1(_m(visual={"badge": [dict(ok, w=12, h=10)]}))
    assert rules.r_badge_1(_m(visual={"badge": [dict(ok, radius=2)]}))


def test_btn_3_group_aligned_to_neighbor_content_edge_also_passes():
    a, b = _btn("a", x=0, variant="secondary"), _btn("b", x=88, variant="primary")
    for r in (a, b):
        r.update(groupUi="button-group", above={"gap": 16.0, "right": 184.0, "rightIn": 168.0, "w": 600})
    assert rules.r_btn_3(_m([a, b])) == []


def test_badge_1_status_symbol_drawn_by_pseudo_element_is_not_a_dot():
    # 글자 없이 ::before 로 기호를 그리는 18px 원은 상태 기호다(measure.js 가 kind=status 로 보냄)
    assert rules.r_badge_1(_m(visual={"badge": [_badge(text="")]})) == []


def test_badge_1_drawn_status_symbol_ignores_text_style_but_keeps_18px_circle():
    d = _badge(text="", drawn=True, fs=14, fw="400")
    assert rules.r_badge_1(_m(visual={"badge": [d]})) == []
    assert rules.r_badge_1(_m(visual={"badge": [dict(d, w=12, h=12)]}))  # 도형 기호도 원은 18


def test_shape_1_shadow_counts_by_shape_not_color():
    def sh(c, y):
        return {"shadow": f"{c} 0px {y}px 0px 0px", "sel": "button", "n": 1}
    ms = [("post-light", 1440, "G-01", _m(extra={"shadows": [sh("rgb(1, 1, 1)", 2), sh("rgb(2, 2, 2)", 2), sh("rgb(3, 3, 3)", 2), sh("rgb(4, 4, 4)", 2)]}))]
    assert rules.x_shape_1(ms) == []
    ms = [("post-light", 1440, "G-01", _m(extra={"shadows": [sh("rgb(1, 1, 1)", y) for y in (1, 2, 3, 4)]}))]
    assert rules.x_shape_1(ms)


def test_real_dom_pseudo_drawn_badge_is_status_and_illust_text_is_not_typed(promised):
    drawn = [b for b in promised["visual"]["badge"] if b["sel"].startswith("i.dr")]
    assert drawn and drawn[0]["kind"] == "status" and drawn[0]["drawn"]
    assert rules.r_badge_1(_m(visual={"badge": drawn})) == []
    samples = [t["sample"] for t in promised["visual"]["type"]]
    assert "밖글" in samples and "그림글" not in samples
