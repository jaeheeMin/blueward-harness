"""웹 콘솔 UI 규칙 실측(UI_RULES.md '실측' 규칙, checker/tests/console_ui/).

- 판정 함수 단위 시험: 가짜 측정값을 넣어 통과·실패를 본다(브라우저 없이, 항상 돈다).
- 전체 실행: 헤드리스 브라우저가 있으면 모든 화면 × 테마 × 폭을 재서 위반 0 을 확인한다. 브라우저가 없으면 '검사 못 함' 으로 건너뛴다(통과 아님).
- 부품 종류 검사: 데모 + G 화면을 브라우저로 띄워 부품 종류·선·그림자·버튼 크기·카드 줄을 잰다. 전체 실측은 선택 실행, 부품 종류 검사는 상시 실행.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import pytest

from checker.tests.console_ui import allow, parts, parts_rules, rules, spec
from checker.tests.console_ui.check import JS as CHECK_JS, _free_port, baseline_entries, judge, measure_script

REPO = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------- 가짜 측정값
def _st(h=40, pad="0px 16px 0px 16px", fs="14px", fw="600", radius="10px", shadow="none", bg="rgb(30, 60, 200)", op="1", cursor="pointer"):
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
    ids = set(rules.ONE) | set(rules.ALL) | set(rules.PARTS)
    assert ids == set(rules.RULES)


def test_parts_rule_keys_match_the_register():
    src = (REPO / "checker/tests/console_ui/parts_rules.py").read_text(encoding="utf-8")
    assert set(re.findall(r'v\["([^"]+)"\]', src)) == set(rules.PARTS)


def test_border_token_matches_spec_and_rule1():
    """tokens.css 의 --c-neutral-line 이 기준값(spec.BORDER)과 규칙 1 의 값(#97825c · 어둡게는 승인으로 밝힌 #6d7c9e)과 같다."""
    css = (REPO / "plugins/harness/console/static/tokens.css").read_text(encoding="utf-8")

    def block_value(header: str) -> str | None:
        body = css.split(header, 1)[1].split("}", 1)[0]
        m = re.search(r"--c-neutral-line\s*:\s*([^;]+);", body)
        return m.group(1).strip() if m else None

    light = block_value(':root[data-theme="post"] {')
    dark = block_value(':root[data-theme="post"][data-mode="dark"] {')
    assert light and dark, (light, dark)
    assert light.lower() == spec.BORDER["light"].lower() == "#97825c"
    assert dark.lower() == spec.BORDER["dark"].lower() == "#6d7c9e"


def test_group_with_different_heights_fails_btn_1_and_equal_passes():
    bad = _m([_btn("a", x=0, st=_st(h=41)), _btn("b", x=88, st=_st(h=39))])
    assert any("크기 차이" in v.desc for v in rules.r_btn_1(bad))
    ok = _m([_btn("a", x=0), _btn("b", x=88)])
    assert rules.r_btn_1(ok) == []


def test_button_height_outside_40_32_fails_and_sm_passes():
    assert rules.r_btn_1(_m([_btn(st=_st(h=35.4))]))
    assert rules.r_btn_1(_m([_btn(st=_st(h=32, pad="0px 12px 0px 12px", fs="13px"))])) == []


def test_data_attributes_win_over_measured_shape():
    r = _btn(variant="success", dsize="md")
    assert rules.variant(r) == "success" and rules.size_of(r) == "md"


def test_button_with_shadow_or_ghost_fails_btn_1():
    assert any("그림자 있음" in v.value for v in rules.r_btn_1(_m([_btn(st=_st(shadow="rgb(0, 0, 0) 0px 2px 0px 0px"))])))
    assert rules.r_btn_1(_m([_btn(st=_st(shadow="none"))])) == []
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
    assert len(vs) == 2  # opacity, cursor
    good = dict(dis, op="1", cursor="not-allowed")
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


# ---------------------------------------------------------------- 약속 속성(field-box·combo·badge·illust·toolbar) 판정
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


def test_form_1_one_line_comp_is_48_with_16_left_and_8_right():
    """A3(2026-11-30): 한 줄 입력칸 .comp 만 높이 48 · 왼쪽 16 · 오른쪽 8. 여러 줄(textarea) 입력칸은 그대로."""
    comp = _form(ui="field-box", sel="div.comp", h=48, padL=16, padR=8)
    assert rules.r_form_1(_m(extra={"forms": [comp]})) == []
    assert any("높이 40 (48)" in v.value for v in rules.r_form_1(_m(extra={"forms": [dict(comp, h=40)]})))
    assert any("16/8" in v.value for v in rules.r_form_1(_m(extra={"forms": [dict(comp, padL=12, padR=12)]})))
    assert rules.r_form_1(_m(extra={"forms": [_form(ui="field-box", sel="div.comp", tag="textarea", h=48)]})) == []  # textarea 는 12 여백 그대로


def test_form_1_combo_has_its_own_spec_height_32_header_40_body_radius_10_border_and_fill():
    ok = _form(ui="combo", sel="button.ptop-combo-btn", tag="button", type="", inHeader=True, h=32.4, radius=10, bw=1.5, bgAlpha=1, name="프로젝트")
    assert rules.r_form_1(_m(extra={"forms": [ok]})) == []
    assert rules.r_form_1(_m(extra={"forms": [dict(ok, inHeader=False, h=40)]})) == []
    assert any("combo 높이" in v.value for v in rules.r_form_1(_m(extra={"forms": [dict(ok, h=40)]})))
    assert any("모서리" in v.value for v in rules.r_form_1(_m(extra={"forms": [dict(ok, radius=4)]})))
    assert any("선 없음" in v.value for v in rules.r_form_1(_m(extra={"forms": [dict(ok, bw=0)]})))
    assert any("바탕 투명" in v.value for v in rules.r_form_1(_m(extra={"forms": [dict(ok, bgAlpha=0)]})))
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


def test_toolbar_in_right_panel_is_two_equal_columns():
    """S5(2026-11-30): 오른쪽 탭 패널 안 도구 줄은 같은 폭 2열 격자 · 버튼 높이 32 · 사이 8."""
    tools = [_btn("가", x=0, inToolbar=True, variant="secondary", dsize="sm", st=_st(h=32))]
    grid = _tb(display="grid", wrap="", jc="normal", dir="row", n=4, inPanel=True, cols=2, widths=[100, 100, 100, 100], heights=[32, 32, 32, 32])
    assert rules.r_btn_3(_m(tools, extra={"toolbars": [grid]})) == []
    for kw in ({"cols": 1}, {"widths": [100, 120, 100, 100]}, {"heights": [32, 40, 32, 32]}, {"cg": 12}):
        assert rules.r_btn_3(_m(tools, extra={"toolbars": [dict(grid, **kw)]})), kw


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
    js = CHECK_JS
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
.sv{display:inline-block;width:18px;height:18px;border-radius:999px;font:400 14px sans-serif}.sv svg{display:block}
</style><main class=main><div class=page>
<div class=box id=bx data-ui=field-box><input id=in data-ui=field-inner aria-label=검색></div>
<input class=sr-only type=checkbox id=sr aria-label=숨김><input class=sr-only id=sri aria-label=숨김2 value=x>
<div data-ui=illust id=il style="width:40px;height:40px;border-radius:5px;background:rgb(1,2,3);box-shadow:1px 1px 3px rgb(5,6,7)"><span style="display:block;width:10px;height:10px;border-radius:3px;background:rgb(9,8,7)"></span></div>
<span data-ui=illust><span id=ilt style="font:800 21px/1.6 sans-serif">그림글</span></span><span id=nt style="font:800 21px/1.6 sans-serif">밖글</span>
<i class=dr data-ui=badge id=b3></i> <i class=badge data-ui=badge id=b1>✓</i> <b class=cnt data-ui=badge id=b2>3</b> <i class=sv data-ui=badge id=b4><svg width=18 height=18 viewBox="0 0 18 18"><circle cx=9 cy=9 r=9 fill="#0a0"/></svg></i>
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


def test_badge_1_svg_drawn_status_icon_is_a_status_symbol_not_a_dot(promised):
    # studio 디자인 3 R25: 상태 아이콘은 18px 원 안의 svg 그림이다. 글자 · 가상 요소가 없어도 점(8~16)이 아니라 도형으로 그린 상태 기호로 잰다
    b = [x for x in promised["visual"]["badge"] if x["sel"] == "i.sv"][0]
    assert b["kind"] == "status" and b["drawn"] and b["w"] == 18 and b["h"] == 18
    assert rules.r_badge_1({"visual": {"badge": [b]}}) == []  # 글자 14/400 이어도 글자 규칙을 보지 않는다


def test_layout7_skips_cards_without_own_surface_and_counts_plain_eyebrow_as_text(promised):
    cards = {c["text"]: c for c in promised["layout"]["cards"]}
    assert not [t for t in cards if "면 없는 칸" in t]  # 면이 없는 칸은 카드가 아니다
    c = [v for t, v in cards.items() if "칸 이름" in t][0]
    assert c["textX"] - c["x"] == 17  # 안쪽 여백·바탕이 없는 .eb 글이 정렬선(1 + 16)


def test_toolbar_is_measured_with_wrap_gap_and_left_offset(promised):
    tb = promised["extra"]["toolbars"][0]
    assert tb["wrap"] == "wrap" and tb["cg"] == 8 and tb["rg"] == 8 and tb["leftOff"] == 0 and tb["n"] == 2
    assert [r["inToolbar"] for r in promised["buttons"]["rows"]] == [True, True]


# ---------------------------------------------------------------- v5 판정 뒤집기(양성 대조: 잡는 경우와 통과시키는 경우)
def _card(off, **kw):
    c = {"sel": "div.q", "text": "본문", "x": 100, "textX": 100 + off, "nested": False, "sibRow": False, "ratio": 1.0, "bottomBlank": 0}
    c.update(kw)
    return c


def test_v5_shadow_flip_on_active_and_disabled_buttons():
    shadow = "rgba(0, 0, 0, 0.12) 0px 2px 0px 0px"
    assert any("그림자 있음" in v.value for v in rules.r_btn_1(_m([_btn(st=_st(shadow=shadow))])))
    assert rules.r_btn_1(_m([_btn(st=_st(shadow="none"))])) == []
    dis = {"bg": "rgb(1, 1, 1)", "bgimg": "", "bc": "rgb(1, 1, 1)", "bw": "2px", "radius": "10px", "color": "rgb(9, 9, 9)", "op": "1", "shadow": shadow, "cursor": "not-allowed", "td": "none"}
    assert any("비활성에 그림자 있음" in v.value for v in rules.r_btn_2(_m([_btn(stDis=dis)])))
    assert rules.r_btn_2(_m([_btn(stDis=dict(dis, shadow="none"))])) == []


def test_v5_small_button_text_is_13_and_type_accepts_13_600():
    sm = dict(h=32, pad="0px 12px 0px 12px")
    assert rules.r_btn_1(_m([_btn(st=_st(fs="13px", **sm))])) == []
    assert any("13/600" in v.value for v in rules.r_btn_1(_m([_btn(st=_st(fs="12px", **sm))])))
    t = {"sel": "button.x", "role": "단추", "fs": 13.0, "fw": "600", "lh": "26px", "ff": "x", "ls": "0", "half": "n", "sample": "a", "n": 1}
    assert rules.r_type_1(_m(visual={"type": [t]})) == []
    assert rules.r_type_1(_m(visual={"type": [dict(t, fw="400")]}))


def test_v5_card_title_16_600_1_4_passes_but_1_6_fails():
    t = {"sel": "h2.t", "role": "제목(h2)", "fs": 16.0, "fw": "600", "lh": "22.4px", "ff": "x", "ls": "0", "half": "n", "sample": "제목", "n": 1}
    assert rules.r_type_1(_m(visual={"type": [t]})) == []
    assert rules.r_type_1(_m(visual={"type": [dict(t, lh="25.6px")]}))  # 1.6 은 위반(화면 쪽 작업자가 1.4 로 고친다)


def test_v4_card_inner_padding_16_20_24_pass_and_other_values_fail():
    for off in (16, 20, 21, 24):
        assert rules.r_layout_7(_m(layout={"cards": [_card(off)]})) == [], off
    assert rules.r_layout_7(_m(layout={"cards": [_card(22)]}))
    assert rules.r_layout_7(_m(layout={"cards": [_card(15)]}))


def _dis_shape(**kw):
    d = {"bg": "rgb(1, 1, 1)", "bgimg": "", "bc": "rgb(1, 1, 1)", "bw": "2px", "radius": "10px", "color": "rgb(9, 9, 9)", "op": "1", "shadow": "none", "cursor": "not-allowed", "td": "none"}
    d.update(kw)
    return d


def test_v5_combo_is_not_judged_as_a_box_button():
    bad = _st(h=57, fs="13px", radius="6px", shadow="rgb(0, 0, 0) 0px 2px 0px 0px")
    combo = _btn("고르기", cls="ptop-combo-btn", st=bad)
    assert rules.r_btn_1(_m([combo])) == [] and rules.r_btn_2(_m([combo])) == [] and rules.r_btn_3(_m([combo])) == [] and rules.r_btn_4(_m([combo])) == []
    assert rules.r_btn_1(_m([_btn("고르기", st=bad)]))  # combo 가 아니면 그대로 잰다
    a = _btn("a", cls="ptop-combo-btn", st=_st(shadow="rgb(1, 1, 1) 0px 2px 0px 0px"))
    b = _btn("b", cls="ptop-combo-btn", st=_st(shadow="rgb(9, 9, 9) 0px 4px 0px 0px"))
    assert rules.x_btn_1([("post", 1440, "G-1", _m([a])), ("post", 1440, "G-2", _m([b]))]) == []
    d1 = _dis_shape()
    assert rules.x_btn_2([("post", 1440, "G-1", _m([_btn("a", cls="ptop-combo-btn", stDis=d1)])), ("post", 1440, "G-2", _m([_btn("b", cls="ptop-combo-btn", stDis=dict(d1, bg="rgb(2, 2, 2)"))]))]) == []


def test_v5_text_button_is_not_judged_as_a_box_button():
    bad = _st(h=57, fs="13px", radius="6px", shadow="rgb(0, 0, 0) 0px 2px 0px 0px")
    assert rules.r_btn_1(_m([_btn("나중에", cls="textbtn", noBox=True, st=bad)])) == []
    assert rules.r_btn_1(_m([_btn("나중에", cls="textbtn", noBox=False, st=bad)]))  # 상자(바탕·선)가 남으면 그대로 잰다


def test_btn_rules_take_text_and_combo_from_kinds_json():
    bad = _st(h=57, fs="13px", radius="6px", shadow="rgb(0, 0, 0) 0px 2px 0px 0px")
    assert rules.r_btn_1(_m([_btn("a", cls="po-link", noBox=True, st=bad)])) == []
    assert rules.r_btn_1(_m([_btn("b", cls="ptop-combo-btn", st=bad)])) == []
    assert rules.r_btn_1(_m([_btn("c", cls="po-link", noBox=False, st=bad)]))


def test_measure_always_resets_scroll_in_the_same_evaluation():
    from checker.tests.console_ui import screens as S
    script = measure_script()
    assert script.startswith(S.SCROLL_TOP_JS)
    assert script.endswith(CHECK_JS)


def test_v3_notice_bubble_close_part_has_no_separator():
    def bub(**kw):
        b = {"sel": "div.nb-bubble", "h": 40, "bw": 1.5, "overlap": 0, "hasClose": True, "closeH": 37, "closeTop": 10, "closeBorder": 0, "btnLike": False}
        b.update(kw)
        return b
    assert rules.r_btn_1(_m(extra={"bubbles": [bub()]})) == []
    assert any("닫기 부분에 선" in v.value for v in rules.r_btn_1(_m(extra={"bubbles": [bub(closeBorder=1.5)]})))


V5_FRAGMENT = """<!doctype html><meta charset=utf-8><style>
body{margin:0;font:14px/1.6 sans-serif;background:#fff;color:#000} main.main{display:block;padding:16px}
.clip{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
.host{position:relative;width:120px;height:120px}
.pabs{position:absolute;width:10px;height:10px;background:#eee}
.sym{top:4px;right:4px;left:18px}
.odd{top:7px;right:9px;left:13px}
.nb-x{border:0;background:transparent;padding:0;height:20px}
.boxed{border:1px solid #333;background:#fff;padding:0 8px;height:20px}
</style><main class=main><div class=page>
<select class="clip hs" aria-hidden="true" tabindex="-1"><option>숨김값</option></select>
<select class="clip ns"><option>보임값</option></select>
<select class=big aria-hidden="true" style="width:120px;height:30px"><option>큰 값</option></select>
<div class=host><i class="pabs sym" id=sym></i><i class="pabs odd" id=odd></i></div>
<div data-ui=combo><button id=cb class=ptop-combo-btn>고르기</button></div>
<button id=tx class=nb-x>닫기</button>
<button id=bx class=boxed>상자</button>
</div></main>"""


@pytest.fixture(scope="module")
def v5frag():
    return _measure_fragment(V5_FRAGMENT)


def test_v5_hidden_value_source_select_is_skipped_but_a_large_or_visible_one_is_not(v5frag):
    forms = v5frag["extra"]["forms"]
    cont = v5frag["visual"]["cont"]
    assert not [f for f in forms if ".hs" in f["sel"]] and not [c for c in cont if ".hs" in c["sel"]]  # aria-hidden + 1px
    assert [f for f in forms if ".ns" in f["sel"]] and [c for c in cont if ".ns" in c["sel"]]  # 1px 이지만 aria-hidden 아님
    assert [f for f in forms if ".big" in f["sel"]] and [c for c in cont if ".big" in c["sel"]]  # aria-hidden 이지만 크다


def test_v5_combo_button_and_text_button_are_flagged(v5frag):
    rows = {r["text"]: r for r in v5frag["buttons"]["rows"]}
    assert rules._combo(rows["고르기"]) is True and rules._combo(rows["상자"]) is False
    assert rules._text_btn(rows["닫기"]) is True and rules._text_btn(rows["상자"]) is False


KPATH_FRAGMENT = """<!doctype html><meta charset=utf-8><style>
body{margin:0;font:14px/1.6 sans-serif} main.main{display:block;padding:16px} button{height:40px}
</style><main class=main><div class=page>
<button id=one>하나</button>
<button class="a b c d">넷</button>
<div class=row><button>형제1</button><button>형제2</button></div>
</div></main>"""


def test_kpath_is_one_function_for_both_checkers():
    import urllib.parse
    from checker.tests.console_mockup.cdp import Browser, find_browser
    exe = find_browser()
    if not exe:
        pytest.skip("검사 못 함: 헤드리스 브라우저가 없어 kpath 시험을 건너뜀(통과 아님)")
    with Browser(exe) as br:
        br.set_viewport(1000, 800)
        br.goto("data:text/html;charset=utf-8," + urllib.parse.quote(KPATH_FRAGMENT))
        rows = br.evaluate(CHECK_JS)["buttons"]["rows"]
        recs = br.evaluate(parts.COLLECT_JS)
    row_path = {r["text"]: r["kpath"] for r in rows}
    rec_path = {r["text"]: r["path"] for r in recs if r["tag"] == "button" and r.get("click")}
    for text in ("하나", "넷", "형제1", "형제2"):
        assert row_path[text] == rec_path[text]
    assert "function path(" not in parts.COLLECT_JS
    assert "function path(" not in CHECK_JS


def test_from_raw_without_kpath_is_unmeasurable(tmp_path):
    from checker.tests.console_ui import check
    old = tmp_path / "old"
    old.mkdir()
    (old / "worker0.json").write_text(json.dumps(
        {"measures": {"G-01|post-light|1440": _m([_btn("확인")])}, "unmeasured": {}}, ensure_ascii=False), encoding="utf-8")
    assert check.main(["--from-raw", str(old), "--json", str(tmp_path / "old.json")]) == 2
    new = tmp_path / "new"
    new.mkdir()
    (new / "worker0.json").write_text(json.dumps(
        {"measures": {"G-01|post-light|1440": _m([_btn("확인", kpath="main.main > div > button")])}, "unmeasured": {}},
        ensure_ascii=False), encoding="utf-8")
    assert check.main(["--from-raw", str(new), "--json", str(tmp_path / "new.json")]) != 2


def test_v5_position_symmetry_treats_the_calculated_side_as_no_assertion(v5frag):
    sp = v5frag["extra"]["spacing"]
    assert not [s for s in sp if ".sym" in s["sel"]]  # right 4 배수 → left 18 은 계산값
    assert [s for s in sp if ".odd" in s["sel"]]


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


@pytest.fixture(scope="module")
def full_check(tmp_path_factory):
    """전체 실측을 모듈 범위에서 한 번만 돌리고 --json 결과를 읽는다(두 시험이 같은 결과를 나눠 본다)."""
    _browser_or_skip()
    out = tmp_path_factory.mktemp("console-ui") / "out.json"
    p = subprocess.run([sys.executable, "-m", "checker.tests.console_ui.check", "--json", str(out)], cwd=str(REPO), capture_output=True, text=True, timeout=1800)
    if not out.exists():
        pytest.fail("검사기가 결과 파일을 쓰지 않았어요(검사 못 함, 통과 아님): " + p.stdout[-3000:] + p.stderr[-500:])
    d = json.loads(out.read_text(encoding="utf-8"))
    return {"proc": p, "hits": [rules.Hit(**h) for h in d.get("hits", [])], "unmeasured": d.get("unmeasured", {})}


def test_console_ui_render_has_no_violations(full_check):
    hits = list(full_check["hits"])
    by_rule = Counter(h.rule for h in hits)
    head = "\n".join(f"{h.theme} {h.width} {h.screen} {h.rule} {h.sel} {h.value} {h.desc}" for h in hits[:30])
    assert not hits and not full_check["unmeasured"], (
        f"규칙별 {dict(sorted(by_rule.items()))}\n앞 30줄:\n{head}\n측정 못 함 {len(full_check['unmeasured'])}건\n"
        + full_check["proc"].stdout[-3000:] + full_check["proc"].stderr[-500:])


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


# ---------------------------------------------------------------- R-STEPS-1 · R-RING-1 · R-WARN-1(studio 디자인 3)
TOKENS_LIGHT = {"--c-warning-soft": "#F5E8C4", "--c-warning-line": "#9C7220", "--c-warning-fg": "#7A5710", "--c-danger-line": "#B4513F",
                "--c-danger-fg": "#9A3A2C", "--c-primary-fill": "#24304A", "--c-primary-soft": "#E7EAF1", "--c-neutral-active": "#DDD2BE",
                "--c-text": "#24304A", "--c-text-muted": "#5B647D"}


def _step_cell(**kw):
    c = {"cls": "", "w": 64, "h": 46, "headH": 18, "bodyH": 28, "bg": "none", "badges": 0, "bw": 0, "bh": 0, "run": False}
    c.update(kw)
    return c


def _steps(**kw):
    t = {"sel": "span.po-kyul", "colKey": "120|section.po-panel", "left": 120, "radius": 6, "borderW": 1.5, "tableBg": "#fbf7ec",
         "cells": [_step_cell(cls="done", badges=1, bw=18, bh=18), _step_cell(cls="now", bg="#e7eaf1", badges=1, bw=18, bh=18, run=True), _step_cell()]}
    t.update(kw)
    return t


def test_steps_1_conforming_table_has_no_violation():
    assert rules.r_steps_1(_m(visual={"steps": [_steps()]})) == []


def test_steps_1_flags_each_shape_clause():
    cases = [{"radius": 4}, {"borderW": 2}, {"cells": [_step_cell(w=56)]}, {"cells": [_step_cell(headH=20)]},
             {"cells": [_step_cell(bodyH=24)]}, {"cells": [_step_cell(badges=2, bw=18, bh=18)]},
             {"cells": [_step_cell(badges=1, bw=16, bh=16)]},
             {"cells": [_step_cell(bg="#e7eaf1"), _step_cell(bg="#e7eaf1")]},
             {"cells": [_step_cell(bg="#e7eaf1")]}]  # 색 바탕인데 일하는 중 아이콘이 아님
    for kw in cases:
        vs = rules.r_steps_1(_m(visual={"steps": [_steps(**kw)]}))
        assert vs and all(v.rule == "R-STEPS-1" for v in vs), kw


def test_steps_1_same_column_rows_must_start_at_the_same_x():
    a = _steps()
    b = dict(_steps(), sel="span.po-kyul.b", left=126)
    assert rules.r_steps_1(_m(visual={"steps": [a, b]}))
    assert rules.r_steps_1(_m(visual={"steps": [a, dict(b, left=121)]})) == []
    assert rules.r_steps_1(_m(visual={"steps": [a, dict(b, colKey="120|section.po-panel2")]})) == []  # 단이 다르면 견주지 않는다


def _mine(**kw):
    r = {"sel": "a.po-ssa", "col1": "28px", "avKind": "pic", "avW": 28, "avH": 34, "t3": True, "t3H": 16, "t3Over": False, "t3Chips": 0, "t3Pr": 1}
    r.update(kw)
    return r


def test_steps_1_my_session_row_conforming_has_no_violation():
    assert rules.r_steps_1(_m(visual={"mine": [_mine(), _mine(avKind="letter", avH=28, t3Pr=0), _mine(t3=False, t3H=0)]})) == []


def test_steps_1_my_session_row_flags_avatar_and_third_line():
    # 고치기 전 콘솔 실측값(사람 그림 30×36 · 열 auto 30px · 셋째 줄 PR 칩 24px)
    cases = [{"col1": "30px"}, {"col1": "auto"}, {"avW": 30}, {"avH": 36}, {"avKind": "letter", "avW": 32, "avH": 32},
             {"t3H": 18}, {"t3H": 24}, {"t3Over": True}, {"t3Chips": 1}]
    for kw in cases:
        vs = rules.r_steps_1(_m(visual={"mine": [_mine(**kw)]}))
        assert vs and all(v.rule == "R-STEPS-1" for v in vs), kw


def test_steps_1_pr_row_must_be_measured_on_its_screen():
    def ms(rows, screen="X-post-mine-pr", theme="post-light"):
        return [(theme, 1440, screen, _m(visual={"mine": rows}))]
    assert rules.x_steps_1(ms([_mine()])) == []
    assert rules.x_steps_1(ms([]))  # 줄을 하나도 못 재면 빈 모집단으로 통과하지 않는다
    assert rules.x_steps_1(ms([_mine(t3Pr=0)]))  # PR 글자가 없으면(칩으로 남았거나 PR 이 안 붙음) 위반
    assert rules.x_steps_1(ms([_mine(avKind="letter")]))  # 사람 그림이 아닌 줄만 있으면 그림 크기를 잰 것이 없다
    assert rules.x_steps_1(ms([], screen="G-11")) == []
    assert rules.x_steps_1(ms([], theme="sauce-dark")) == []


def _ring(**kw):
    r = {"sel": "span.po-ctx", "cls": "", "aria": "기억 31%", "role": "img", "text": "31%",
         "svg": {"w": 16, "h": 16, "gap": 4, "arc": "#24304a", "track": "#ddd2be", "sw": 2.5, "cap": "round"},
         "num": {"text": "31%", "fs": 12, "fw": "400", "color": "#5b647d"}}
    r.update(kw)
    return r


def _ring_m(*rings, **kw):
    vis = {"ring": list(rings), "ringText": [], "tokens": dict(TOKENS_LIGHT)}
    vis.update(kw)
    return _m(visual=vis)


def test_ring_1_conforming_ring_has_no_violation():
    assert rules.r_ring_1(_ring_m(_ring())) == []
    warn = _ring(cls="warn", aria="기억 85%", text="85%", svg=dict(_ring()["svg"], arc="#9c7220"),
                 num={"text": "85%", "fs": 12, "fw": "600", "color": "#7a5710"})
    hot = _ring(cls="hot", aria="기억 92%", text="92%", svg=dict(_ring()["svg"], arc="#b4513f"),
                num={"text": "92%", "fs": 12, "fw": "600", "color": "#9a3a2c"})
    assert rules.r_ring_1(_ring_m(warn, hot)) == []
    assert rules.r_ring_1(_ring_m(_ring(svg=None, num=None, aria="기억 3만", text="기억 3만"))) == []


def test_ring_1_zero_percent_ring_has_no_arc_and_still_passes():
    # 0% 는 그리는 함수(theme-post.js ctx)가 찬 고리를 두지 않는다. 측정값은 arc '' · sw 0 · cap '' 이다
    zero = _ring(aria="기억 0%", text="0%", svg=dict(_ring()["svg"], arc="", sw=0, cap=""),
                 num={"text": "0%", "fs": 12, "fw": "400", "color": "#5b647d"})
    assert rules.r_ring_1(_ring_m(zero)) == []
    # 찬 고리가 없어도 되는 것은 0% 뿐이다. 바탕 고리 · 크기는 0% 에서도 본다
    assert rules.r_ring_1(_ring_m(_ring(svg=dict(_ring()["svg"], arc="", sw=0, cap=""))))
    assert rules.r_ring_1(_ring_m(dict(zero, svg=dict(zero["svg"], track="#f5e8c4"))))
    assert rules.r_ring_1(_ring_m(dict(zero, svg=dict(zero["svg"], w=14))))


def test_ring_1_flags_each_ring_clause():
    svg = _ring()["svg"]
    cases = [{"svg": dict(svg, w=14)}, {"svg": dict(svg, gap=2)}, {"svg": dict(svg, sw=2)}, {"svg": dict(svg, cap="butt")},
             {"svg": dict(svg, arc="#b4513f")}, {"svg": dict(svg, track="#f5e8c4")}, {"svg": None, "num": None, "text": "31%"},
             {"num": {"text": "31%", "fs": 11, "fw": "400", "color": "#5b647d"}},
             {"num": {"text": "31", "fs": 12, "fw": "400", "color": "#5b647d"}},
             {"aria": "기억"}, {"num": {"text": "31%", "fs": 12, "fw": "400", "color": "#7a5710"}},
             {"cls": "hot"}]
    for kw in cases:
        vs = rules.r_ring_1(_ring_m(_ring(**kw)))
        assert vs and all(v.rule == "R-RING-1" for v in vs), kw


def test_ring_1_warn_and_hot_numbers_take_their_threshold_colors():
    svg = _ring()["svg"]
    bad = _ring(cls="warn", aria="기억 85%", text="85%", svg=dict(svg, arc="#9c7220"), num={"text": "85%", "fs": 12, "fw": "400", "color": "#5b647d"})
    assert rules.r_ring_1(_ring_m(bad))  # warn 인데 숫자가 기본 색 · 400 이다
    bad2 = _ring(cls="warn", aria="기억 95%", text="95%", svg=dict(svg, arc="#9c7220"), num={"text": "95%", "fs": 12, "fw": "600", "color": "#7a5710"})
    assert rules.r_ring_1(_ring_m(bad2))  # 95% 는 hot 인데 warn 색이다


def test_ring_1_missing_token_is_a_violation_not_a_pass():
    vs = rules.r_ring_1(_ring_m(_ring(), tokens={}))
    assert vs and all(v.rule == "R-RING-1" for v in vs) and any("토큰" in v.desc for v in vs)


def test_ring_1_leftover_percent_text_is_a_violation():
    vs = rules.r_ring_1(_ring_m(_ring(), ringText=[{"sel": "span.mono", "text": "기억 81%"}]))
    assert [v for v in vs if "글자가 남음" in v.desc]


def test_x_ring_1_requires_a_ring_on_screens_that_know_context_usage():
    assert rules.x_ring_1([("post-light", 1440, "G-11", _ring_m(_ring()))]) == []
    hits = rules.x_ring_1([("post-light", 1440, "G-11", _ring_m())])
    assert hits and hits[0].rule == "R-RING-1" and "링 0개" in hits[0].desc
    assert rules.x_ring_1([("post-light", 1440, "G-01", _ring_m())]) == []  # 사용량을 아는 세션이 없는 화면은 견주지 않는다
    assert rules.x_ring_1([("sauce", 1440, "G-11", _ring_m())]) == []  # Sauce 는 종전 링을 쓴다
    only_tokens = _ring(svg=None, num=None, aria="기억 3만", text="기억 3만")
    hits2 = rules.x_ring_1([("post-dark", 1440, "X-post-mem", _ring_m(only_tokens))])
    assert hits2 and "링 0개" in hits2[0].desc


def _warn_band(**kw):
    b = {"sel": "div.banner.mem", "kind": "mem", "bg": "#f5e8c4", "line": "#9c7220", "lineW": 1.5, "color": "#24304a", "radius": 10}
    b.update(kw)
    return b


def _warn_m(bands=(), texts=(), tokens=None):
    return _m(visual={"warnBand": list(bands), "warnText": list(texts), "tokens": dict(TOKENS_LIGHT if tokens is None else tokens)})


def test_warn_1_conforming_bands_and_text_have_no_violation():
    assert rules.r_warn_1(_warn_m([_warn_band(), _warn_band(sel="div.folder-notice", kind="folder")],
                                  [{"sel": ".note-attn", "text": "PR 아직", "color": "#7a5710"}])) == []


def test_warn_1_flags_each_warning_band_clause():
    for kw in ({"bg": "#fffcf6"}, {"line": "#b4513f"}, {"lineW": 2}, {"color": "#5b647d"}, {"radius": 6}):
        vs = rules.r_warn_1(_warn_m([_warn_band(**kw)]))
        assert vs and all(v.rule == "R-WARN-1" for v in vs), kw


def test_warn_1_flags_warning_text_not_in_warning_color():
    vs = rules.r_warn_1(_warn_m([], [{"sel": ".note-attn", "text": "PR 아직", "color": "#9a3a2c"}]))
    assert vs and all(v.rule == "R-WARN-1" for v in vs)


def test_warn_1_missing_token_is_a_violation_not_a_pass():
    vs = rules.r_warn_1(_warn_m([_warn_band()], tokens={}))
    assert vs and any("토큰" in v.desc for v in vs)


# ---------------------------------------------------------------- 부품 종류 검사(상시 실행)
# E1~E4 규칙 강제 시험: 데모 데이터 화면 + 기존 시험 콘솔 24화면을 브라우저로 띄워 규칙표 「검사 기준」 을 건다.
# 이 시험은 선택 실행 스위치 뒤에 숨기지 않는다(기본으로 돈다). 브라우저가 없으면 CI 에서는 실패하고, 로컬에서는 '검사 불능' 으로 건너뛴다.
# 화면을 빼서 시간을 줄이지 않는다. 수집은 프로세스 5개(데모 1 + 기존 화면 4묶음)로 나눠 동시에 돈다.
RULES_MAP = json.loads((REPO / "checker/tests/console_ui/rules_map.json").read_text(encoding="utf-8"))


def _ci() -> bool:
    return os.environ.get("CI", "").lower() not in ("", "0", "false", "no")


def _parts_result(data: dict) -> dict:
    if data.get("unavailable"):
        msg = "검사 불능: " + data["unavailable"]
        if _ci():
            pytest.fail(msg)
        pytest.skip(msg)
    if data.get("error"):
        pytest.fail("화면 수집 실패: " + data["error"])
    return {"hits": [rules.Hit(**h) for h in data.get("hits", [])], "meta": data.get("meta") or {}}


def _run_parts_check(tmp_path_factory) -> dict:
    out = tmp_path_factory.mktemp("console-parts") / "out.json"
    try:
        # Windows 에서 자식의 한글 출력이 cp1252 로 깨지지 않게 UTF-8 로 맞춘다(#1090)
        p = subprocess.run([sys.executable, "-m", "checker.tests.console_ui.check", "--profile", "parts", "--json", str(out)],
                           cwd=str(REPO), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1200,
                           env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        if out.exists():
            return json.loads(out.read_text(encoding="utf-8"))
        return {"error": f"검사기가 결과 파일을 쓰지 않았다(종료 {p.returncode}): {p.stdout[-2000:]}{p.stderr[-2000:]}"}
    except subprocess.TimeoutExpired:
        return {"error": "부품 종류 검사가 1200초 안에 끝나지 않았다"}
    except Exception as e:  # noqa: BLE001 - 수집 실패를 통과로 뭉개지 않는다
        return {"error": f"{type(e).__name__}: {e}"}


def _run_parts_check_retry(tmp_path_factory) -> dict:
    """포트를 고른 뒤 띄우기 전 사이에 다른 xdist 작업자가 같은 포트를 잡으면(Windows 러너에서 WinError 10048, 12/13)
    수집이 통째로 실패한다. 포트 충돌일 때만 한 번 다시 돈다. 다른 실패는 그대로 실패로 둔다."""
    data = _run_parts_check(tmp_path_factory)
    err = str(data.get("error") or "")
    if "10048" in err or "Address already in use" in err or "EADDRINUSE" in err:
        data = _run_parts_check(tmp_path_factory)
    return data


@pytest.fixture(scope="session")
def parts_check(tmp_path_factory) -> dict:
    from checker.tests.console_mockup.cdp import find_browser

    if find_browser() is None:
        msg = "검사 불능: 헤드리스 브라우저(Chrome·Edge·Chromium)를 못 찾았다. CONSOLE_CHECK_BROWSER 로 알려 준다."
        if _ci():
            pytest.fail(msg)
        pytest.skip(msg)

    if not os.environ.get("PYTEST_XDIST_WORKER"):
        return _parts_result(_run_parts_check_retry(tmp_path_factory))

    shared = tmp_path_factory.getbasetemp().parent
    result_file = shared / "parts_check.json"
    lock_file = shared / "parts_check.lock"
    # xdist 작업자마다 브라우저 수집이 따로 돌면 부하가 겹친다
    try:
        os.close(os.open(str(lock_file), os.O_CREAT | os.O_EXCL | os.O_WRONLY))
    except FileExistsError:
        end = time.time() + 1500
        while time.time() < end and not result_file.exists():
            time.sleep(1)
        if not result_file.exists():
            pytest.fail("부품 종류 검사 수집 결과를 1500초 안에 받지 못했다")
        return _parts_result(json.loads(result_file.read_text(encoding="utf-8")))

    data = _run_parts_check_retry(tmp_path_factory)
    try:
        # 기다리는 작업자가 반쯤 쓰인 JSON 을 읽지 않게 임시 파일에 쓴 뒤 한 번에 옮긴다
        tmp_file = result_file.with_suffix(".tmp")
        tmp_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp_file, result_file)
    except OSError:
        pass
    return _parts_result(data)


def _assert_empty(parts_check: dict, rule: str) -> None:
    _assert_none([h.desc for h in parts_check["hits"] if h.rule == rule], rule, parts_check["meta"])


def _assert_none(lines: list[str], what: str, meta: dict) -> None:
    if lines:
        raise AssertionError(
            f"위반 {len(lines)}건({what})\n" + "\n".join(lines[:200])
            + f"\n\n수집: 화면 {meta['screens']} · 회차 {meta['renders']} · 요소 {meta['elements']} · 병렬 실행 {meta['wall_seconds']}s"
        )


def _tab_lines(parts_check: dict, *branches: str) -> list[str]:
    """R9a 탭 위반 중 갈래(높이 · 선 · 모서리)가 branches 에 드는 줄만."""
    return [h.desc for h in parts_check["hits"] if h.rule == "V5-R9a-tab" and parts_rules.tab_branch(h.desc) in branches]


def test_E1_every_part_has_kind(parts_check):
    _assert_empty(parts_check, "V5-E1")


def test_R3_no_hard_shadow(parts_check):
    _assert_empty(parts_check, "V5-R3")


def test_R4_soft_shadow_only_float(parts_check):
    _assert_empty(parts_check, "V5-R4")


def test_R1_R2_border(parts_check):
    _assert_empty(parts_check, "V5-R1R2")


def test_R6_R9a_button_height_radius(parts_check):
    _assert_empty(parts_check, "V5-R6R9a")


def test_R8_header_icon_pair(parts_check):
    _assert_empty(parts_check, "V5-R8")


def test_R9_badge_inside(parts_check):
    demo = parts_check["meta"]["kinds_by_target"].get("demo") or {}
    assert demo.get("badge", 0) >= 1, \
        f"데모 화면에서 숫자 원(badge) 기록을 하나도 못 모았다 — 0건이면 이 시험은 아무것도 못 잰다: {demo}"
    _assert_empty(parts_check, "V5-R9")


def test_R5_secondary_hover_active(parts_check):
    _assert_empty(parts_check, "V5-R5")


def test_v3_text_label_notice_no_box(parts_check):
    _assert_empty(parts_check, "V3-text")


def test_R9a_tabs_32(parts_check):
    _assert_none(_tab_lines(parts_check, "높이"), "탭 높이", parts_check["meta"])


def test_F_R5_radio_same_width(parts_check):
    _assert_empty(parts_check, "F-R5")


def test_F_R10_rail_text_fits(parts_check):
    _assert_empty(parts_check, "F-R10")


def test_R9a_tab_border_radius(parts_check):
    _assert_none(_tab_lines(parts_check, "선", "모서리"), "탭 선 · 모서리", parts_check["meta"])


def test_v3_cardlink_hover_navy(parts_check):
    _assert_empty(parts_check, "V3-cardlink")


def test_v3_select_button_border_radius(parts_check):
    _assert_empty(parts_check, "V3-select")


def test_v3_select_settings_border_radius(parts_check):
    _assert_empty(parts_check, "V3-select-settings")


def test_F_R7_selected_option_navy(parts_check):
    _assert_empty(parts_check, "F-R7-select")


def test_R10_R12_card_row(parts_check):
    _assert_empty(parts_check, "V5-R10R12")


def test_R14_no_native_select(parts_check):
    _assert_empty(parts_check, "V5-R14")


def test_R18_no_ring(parts_check):
    _assert_empty(parts_check, "V5-R18")


def _combo_expr(which: str) -> str:
    if which == "project":
        return "document.querySelector('.top .ptop-combo-btn')"
    return "document.querySelector('select#model').closest('.ptop-combo').querySelector('.ptop-combo-btn')"


def _combo_state(br, expr: str) -> dict:
    return br.evaluate(
        "(function(){var b=%s;if(!b)return null;var root=b.closest('.ptop-combo');"
        "var s=root.querySelector('select');var l=root.querySelector('.ptop-combo-t');var ul=root.querySelector('.ptop-combo-list');"
        "var act=b.getAttribute('aria-activedescendant');var li=act?document.getElementById(act):null;"
        "return JSON.stringify({open:!ul.hidden,expanded:b.getAttribute('aria-expanded'),active:li?li.textContent:null,"
        "value:s.value,label:l.textContent,selected:s.options[s.selectedIndex]?s.options[s.selectedIndex].text:null});})()" % expr)


def _key(br, expr: str, key: str) -> None:
    br.evaluate("(function(){var b=%s;if(b){b.dispatchEvent(new KeyboardEvent('keydown',{key:%s,bubbles:true,cancelable:true}));}})()"
                % (expr, json.dumps(key)))


def test_R17_combo_keyboard(tmp_path):
    """고르기 칸 키보드: 열림 · 위/아래 · Enter · Esc · 바깥 클릭. 데모 콘솔 저장소 고르기와 새 작업 모델 고르기 두 곳."""
    from checker.tests.console_mockup.cdp import Browser, find_browser
    from checker.tests.console_mockup.fake_console.demo import api_call, start_demo

    if find_browser() is None:
        msg = "검사 불능: 헤드리스 브라우저를 못 찾았다"
        if _ci():
            pytest.fail(msg)
        pytest.skip(msg)

    port = _free_port()
    url, stop = start_demo(port, tmp_path / "demo")
    try:
        base = f"http://127.0.0.1:{port}"
        status, _, resp = api_call(port, "GET", url.split(f"127.0.0.1:{port}", 1)[1])
        assert status == 302
        cookie = resp.getheader("Set-Cookie").split(";")[0].split("=", 1)[1]
        with Browser(find_browser()) as br:
            br.set_cookie("harness_console", cookie, base)
            br.set_viewport(1440, 900)
            # 화면이 비면 원인을 알 수 있게 페이지 스크립트 오류를 모은다
            br.call("Page.addScriptToEvaluateOnNewDocument", source="window.__bhErrors=[];addEventListener('error',function(e){__bhErrors.push(e.message?String(e.message).slice(0,200):'load fail: '+(e.target&&(e.target.src||e.target.href)))},true);"
                    "addEventListener('unhandledrejection',function(e){__bhErrors.push('reject: '+String(e.reason).slice(0,200))});")
            br.goto(base + "/")
            br.evaluate("localStorage.setItem('bh-theme','post');localStorage.setItem('bh-mode','light')")
            for which, path in (("project", "/"), ("model", "/new")):
                br.goto(base + path)
                expr = _combo_expr(which)
                # 느린 러너(Windows CI)에서는 2.5초 뒤에도 고르기 칸이 아직 안 그려져 있었다(#1090). 뜰 때까지 기다린다.
                end = time.time() + 90
                while time.time() < end and not br.evaluate("(function(){try{return !!(%s)}catch(e){return false}})()" % expr):
                    time.sleep(0.2)
                if not br.evaluate("(function(){try{return !!(%s)}catch(e){return false}})()" % expr):
                    page = br.evaluate("JSON.stringify({url:location.href,ready:document.readyState,html:document.documentElement.outerHTML.slice(0,1600),"
                                       "text:document.body?document.body.innerText.slice(0,400):null,errors:window.__bhErrors||[],"
                                       "res:performance.getEntriesByType('resource').map(function(r){return r.name.replace(location.origin,'')+' '+Math.round(r.duration)+'ms'})})")
                    t0 = time.time()
                    try:
                        api = api_call(port, "GET", "/api/sessions", cookie=cookie)[0]
                    except OSError as e:
                        api = repr(e)
                    pytest.fail(f"{path} 의 고르기 칸이 90초 안에 안 그려졌다. 화면: {page} · 서버 /api/sessions {api} {time.time() - t0:.1f}s")
                time.sleep(0.5)  # 첫 그리기 직후 이어지는 다시 그리기를 넘긴다
                br.evaluate("(function(){var b=%s;if(b)b.focus();})()" % expr)
                before = json.loads(_combo_state(br, expr))
                assert before, f"{which}: 고르기 칸이 없다"

                _key(br, expr, "ArrowDown")
                opened = json.loads(_combo_state(br, expr))
                assert opened["open"] and opened["expanded"] == "true", f"{which}: 아래 키로 열리지 않음 {opened}"

                _key(br, expr, "ArrowDown")
                down = json.loads(_combo_state(br, expr))
                assert down["active"] != opened["active"], f"{which}: 아래 키로 옮겨지지 않음"
                _key(br, expr, "ArrowUp")
                up = json.loads(_combo_state(br, expr))
                assert up["active"] == opened["active"], f"{which}: 위 키로 돌아오지 않음"

                _key(br, expr, "ArrowDown")
                target = json.loads(_combo_state(br, expr))["active"]
                _key(br, expr, "Enter")
                chosen = json.loads(_combo_state(br, expr))
                assert not chosen["open"], f"{which}: Enter 뒤에도 목록이 열려 있음"
                assert chosen["value"] != before["value"], f"{which}: 숨은 select 값이 안 바뀜 {before['value']} -> {chosen['value']}"
                assert chosen["label"] == target and chosen["selected"] == target, \
                    f"{which}: 화면 글자·select 글자가 고른 값이 아님 {target!r} / {chosen}"

                _key(br, expr, "ArrowDown")
                assert json.loads(_combo_state(br, expr))["open"], f"{which}: 다시 열리지 않음"
                _key(br, expr, "Escape")
                assert not json.loads(_combo_state(br, expr))["open"], f"{which}: Esc 로 닫히지 않음"

                _key(br, expr, "ArrowDown")
                assert json.loads(_combo_state(br, expr))["open"], f"{which}: 바깥 클릭 시험 전에 안 열림"
                br.evaluate("document.body.dispatchEvent(new MouseEvent('mousedown',{bubbles:true,cancelable:true}))")
                assert not json.loads(_combo_state(br, expr))["open"], f"{which}: 바깥 클릭으로 닫히지 않음"
    finally:
        stop()


def test_rules_map_covers_every_check_line(tmp_path):
    """규칙표 「검사 기준」 의 규칙 번호마다 시험 함수가 있는지 본다."""
    mapped = {rule for entry in RULES_MAP["check_criteria"] for rule in entry["rules"]}
    expected = {"E1", "R3", "R4", "R1", "R2", "R5", "R6", "R9a", "R8", "R9", "R10", "R11", "R12",
                "R14", "R15", "R16", "R17", "R18", "v3-text", "v3-cardlink", "v3-select"}
    missing = expected - mapped
    assert not missing, f"규칙표 검사 기준에 시험 함수가 없는 번호: {sorted(missing)}"
    module = sys.modules[__name__]
    for entry in RULES_MAP["check_criteria"]:
        assert callable(getattr(module, entry["test"], None)), f"시험 함수 없음: {entry['test']}"


# ---------------------------------------------------------------- 띄우기 · 상태 강제 재시도(양성 대조)
def test_settle_resets_inner_scroll_only_when_configured(monkeypatch):
    """화면 설정에 scroll_top 이 있을 때만 안쪽 스크롤 칸을 0 으로 되돌린다(G-23 높이 흔들림)."""
    from checker.tests.console_ui import screens

    class _Fake:
        def __init__(self):
            self.scripts = []
            self.answers = iter([True, False, True, None])  # main.main 있음 · '불러오는 중' 없음 · 그림 다 뜸 · scroll_top(값 안 씀)

        def evaluate(self, expr):
            self.scripts.append(expr)
            return next(self.answers)

    monkeypatch.setattr(screens.time, "sleep", lambda s: None)
    on = _Fake()
    screens.settle(on, {"scroll_top": True})
    assert screens.SCROLL_TOP_JS in on.scripts

    off = _Fake()
    screens.settle(off, {})
    assert screens.SCROLL_TOP_JS not in off.scripts


RERENDER_FRAGMENT = """<!doctype html><meta charset=utf-8><style>
main.main{display:block;padding:16px}
button.btn{background:rgb(255, 252, 246);border:0;width:160px;height:40px}
button.btn:active{background:rgb(239, 231, 216)}
</style><main class=main><button class=btn id=target>눌러</button></main>
<script>window.__rr=function(){var b=document.getElementById('target');b.parentNode.replaceChild(b.cloneNode(true),b)}</script>"""


def _need_browser(what: str) -> str:
    from checker.tests.console_mockup.cdp import find_browser

    exe = find_browser()
    if not exe:
        msg = f"검사 못 함: 헤드리스 브라우저가 없어 {what} 시험을 건너뜀(통과 아님)"
        if _ci():
            pytest.fail(msg)
        pytest.skip(msg)
    return exe


def _rerender_page():
    import urllib.parse
    from checker.tests.console_mockup.cdp import Browser

    br = Browser(_need_browser("상태 강제 재시도")).__enter__()
    br.set_viewport(1000, 800)
    br.goto("data:text/html;charset=utf-8," + urllib.parse.quote(RERENDER_FRAGMENT))
    return br


def test_collect_states_recollects_after_rerender(monkeypatch):
    """첫 노드 목록을 받은 직후 화면이 다시 그려져도, 다시 받아 강제해 누름 바탕을 제대로 잰다."""
    from checker.tests.console_ui import parts

    br = _rerender_page()
    try:
        orig = parts._node_ids
        done = []

        def wrapped(b):
            nodes = orig(b)
            if not done:
                done.append(1)
                b.evaluate("window.__rr()")  # 목록을 받은 뒤 다시 그린다(그 목록의 단추 노드는 사라진다)
            return nodes

        monkeypatch.setattr(parts, "_node_ids", wrapped)
        states, tries = parts.collect_states(br)
    finally:
        br.__exit__(None, None, None)

    btn = [r for r in states["active"] if r["tag"] == "button"]
    assert btn, "조각 페이지의 단추를 누름 기록에서 못 찾았다"
    assert btn[0]["bg"] == "rgb(239, 231, 216)"
    assert tries >= 2


TICK_FRAGMENT = RERENDER_FRAGMENT.replace("</script>", ";setInterval(window.__rr,200);window.__late=0;setTimeout(function(){window.__late=1},300);</script>")


def _tick_page(hold: bool):
    import urllib.parse
    from checker.tests.console_mockup.cdp import Browser
    from checker.tests.console_ui import parts

    br = Browser(_need_browser("정기 갱신 멈춤")).__enter__()
    if hold:
        parts.install_timer_hold(br)
    br.set_viewport(1000, 800)
    br.goto("data:text/html;charset=utf-8," + urllib.parse.quote(TICK_FRAGMENT))
    return br


def _slow_node_ids(monkeypatch):
    """느린 러너처럼 상태마다 노드 목록을 받는 데 0.5초 걸리게 한다(200ms 갱신을 반드시 맞는다)."""
    from checker.tests.console_ui import parts

    orig = parts._node_ids

    def slow(b):
        time.sleep(0.5)
        return orig(b)

    monkeypatch.setattr(parts, "_node_ids", slow)


def test_collect_states_holds_periodic_timers_while_collecting(monkeypatch):
    """정기 갱신(setInterval)이 수집보다 잦아도 수집하는 동안 멈춰 첫 시도에 잰다(#1090). setTimeout 은 멈추지 않는다."""
    from checker.tests.console_ui import parts

    br = _tick_page(hold=True)
    try:
        _slow_node_ids(monkeypatch)
        states, tries = parts.collect_states(br)
        late = br.evaluate("window.__late")
        ticking = br.evaluate("(function(){var n=0;new MutationObserver(function(){n++}).observe(document.body,{childList:true,subtree:true});return new Promise(function(r){setTimeout(function(){r(n)},700)})})()")
    finally:
        br.__exit__(None, None, None)
    assert tries == 1
    assert [r for r in states["active"] if r["tag"] == "button"][0]["bg"] == "rgb(239, 231, 216)"
    assert late == 1  # 수집 전에 건 setTimeout 은 제때 돌았다
    assert ticking > 0  # 풀린 뒤 정기 갱신이 다시 돈다


def test_collect_states_without_hold_cannot_measure_frequent_ticks(monkeypatch):
    """멈춤이 없으면(설치 전 문서) 같은 화면은 통과로 뭉개지 않고 검사 못 함이다. 위 시험이 멈춤 덕에 통과함을 보인다."""
    from checker.tests.console_ui import parts

    br = _tick_page(hold=False)
    try:
        _slow_node_ids(monkeypatch)
        with pytest.raises(RuntimeError, match="검사 못 함"):
            parts.collect_states(br, attempts=2)
    finally:
        br.__exit__(None, None, None)


def test_collect_states_does_not_hold_settimeout_rendering(monkeypatch):
    """아직 그려지는 중인 화면(setTimeout 으로 이어 그림)은 멈추지 않아 변경이 잡히고, 다 그려진 뒤의 값을 잰다(#1090)."""
    from checker.tests.console_ui import parts

    br = _tick_page(hold=True)
    try:
        # 정기 갱신(200ms)은 수집 중 멈춘다. 수집 도중 setTimeout 으로 한 번 다시 그리는 화면을 만든다
        br.evaluate("setTimeout(function(){document.getElementById('target').style.background='rgb(1, 2, 3)';window.__rr()},300)")
        _slow_node_ids(monkeypatch)
        states, tries = parts.collect_states(br)
    finally:
        br.__exit__(None, None, None)
    assert tries >= 2
    assert [r for r in states["base"] if r["tag"] == "button"][0]["bg"] == "rgb(1, 2, 3)"


def test_collect_states_reports_unmeasurable_when_always_rerendering(monkeypatch):
    """수집 중에 계속 다시 그려져 강제를 못 하면 통과로 뭉개지 않고 '검사 못 함' 으로 낸다."""
    from checker.tests.console_ui import parts

    br = _rerender_page()
    try:
        orig = parts._node_ids

        def wrapped(b):
            nodes = orig(b)
            b.evaluate("window.__rr()")
            return nodes

        monkeypatch.setattr(parts, "_node_ids", wrapped)
        with pytest.raises(RuntimeError, match="검사 못 함"):
            parts.collect_states(br)
    finally:
        br.__exit__(None, None, None)


# ---------- 단위 시험(브라우저 없이 parts_rules.evaluate 를 직접 부른다) ----------
def _rec(**over) -> dict:
    rec = {
        "tag": "button", "cls": "", "path": "button", "pid": "button", "anc": [], "text": "",
        "click": True, "dis": False, "sel": False, "scene": False, "head": False, "pseudo": False, "role": "",
        "x": 0.0, "y": 0.0, "w": 40.0, "h": 40.0, "pr": None, "pbw": None,
        "fs": 14.0, "fw": 600.0,
        "bw": [0.0, 0.0, 0.0, 0.0], "bs": ["none"] * 4, "bc": ["rgba(0, 0, 0, 0)"] * 4,
        "bg": "rgba(0, 0, 0, 0)", "color": "rgb(36, 48, 74)", "shadow": "none",
        "rad": 10.0, "rads": "10px", "clip": "", "content": "none", "title": None,
    }
    rec.update(over)
    return rec


def _eval(recs, hover=None, active=None, mode="light") -> dict:
    states = {"base": recs, "hover": hover or [], "active": active or [], "focus": []}
    return parts_rules.evaluate("T", 1440, mode, states)


def _parts_badge(**over) -> dict:
    base = {"tag": "i", "cls": "nb-dot", "path": "button.nb-btn > i.nb-dot",
            "pid": "button.nb-btn > i.nb-dot", "pr": [0.0, 0.0, 40.0, 40.0], "pbw": [1.0, 1.0, 1.0, 1.0],
            "x": 19.0, "y": 5.0, "w": 16.0, "h": 16.0, "fs": 10.0, "fw": 600.0,
            "bg": "rgb(36, 48, 74)", "color": "rgb(255, 252, 246)", "rad": 10.0}
    base.update(over)
    return _rec(**base)


def test_R9_badge_unit():
    ok = _eval([_parts_badge()])
    assert not ok.get("V5-R9"), ok.get("V5-R9")
    assert _eval([_parts_badge(x=0.0, y=0.0)]).get("V5-R9")        # 부모 선 위로 걸침
    assert _eval([_parts_badge(h=18.0)]).get("V5-R9")               # 높이 16 아님
    assert _eval([_parts_badge(color="rgb(0, 0, 0)")]).get("V5-R9")  # 글자색 틀림
    assert _eval([_parts_badge(y=9.0)]).get("V5-R9")                # 위 여백 4px 아님


def _combo(**over) -> dict:
    base = {"tag": "button", "cls": "ptop-combo-btn", "path": "button.ptop-combo-btn",
            "bw": [1.0] * 4, "bc": ["rgb(151, 130, 92)"] * 4, "bg": "rgb(255, 255, 255)"}
    base.update(over)
    return _rec(**base)


def test_combo_border_and_field_unit():
    ok = _eval([_combo()])
    assert not ok.get("V5-R1R2") and not ok.get("V5-R14"), (ok.get("V5-R1R2"), ok.get("V5-R14"))
    assert _eval([_combo(bw=[3.0] * 4)]).get("V5-R1R2")       # 선 굵기 1.5 아님
    assert _eval([_combo(bg="rgb(1, 2, 3)")]).get("V5-R14")   # 바탕 --field 아님


def test_v3_text_label_notice_unit():
    text_ok = _rec(tag="button", cls="textbtn", path="button.textbtn", bw=[0.0] * 4, bg="rgba(0, 0, 0, 0)")
    assert not _eval([text_ok]).get("V3-text")
    assert _eval([_rec(tag="button", cls="textbtn", path="button.textbtn", bw=[0.0] * 4,
                       bg="rgb(255, 255, 255)")]).get("V3-text")
    label_ok = _rec(tag="figcaption", cls="", path="figcaption", bw=[0.0] * 4, bg="rgb(255, 252, 246)")
    assert not _eval([label_ok]).get("V3-text")            # 이름표는 바탕 허용
    assert _eval([_rec(tag="figcaption", cls="", path="figcaption", bw=[1.0] * 4)]).get("V3-text")
    assert not _eval([_rec(tag="div", cls="nb-bubble", path="div.nb-bubble", bw=[0.0] * 4,
                           bg="rgb(36, 48, 74)")]).get("V3-text")
    assert _eval([_rec(tag="div", cls="nb-bubble", path="div.nb-bubble", bw=[2.0] * 4)]).get("V3-text")


def _second(**over) -> dict:
    base = {"tag": "button", "cls": "btn", "path": "button.btn", "bw": [1.0] * 4,
            "bc": ["rgb(151, 130, 92)"] * 4, "bg": "rgb(255, 252, 246)"}
    base.update(over)
    return _rec(**base)


def test_R5_secondary_hover_active_unit():
    ok = _eval([_second()], hover=[_second(bc=["rgb(36, 48, 74)"] * 4)],
               active=[_second(bg="rgb(239, 231, 216)")])
    assert not ok.get("V5-R5"), ok.get("V5-R5")
    assert _eval([_second()], hover=[_second()]).get("V5-R5")                       # 올림 선 색이 --text 아님
    assert _eval([_second()], active=[_second(bg="rgb(0, 0, 0)")]).get("V5-R5")     # 누름 바탕이 --surface 아님


def test_parts_button_height_uses_the_shared_tolerance():
    assert _eval([_second(h=39.3)]).get("V5-R6R9a")


def _tab(**over) -> dict:
    base = {"tag": "button", "cls": "ui-segment", "path": "button.ui-segment", "role": "tab",
            "h": 32.0, "rad": 10.0, "bw": [0.0] * 4, "bc": ["rgb(151, 130, 92)"] * 4}
    base.update(over)
    return _rec(**base)


def test_R9a_tab_unit():
    ok = _eval([_tab()])
    assert not ok.get("V5-R9a-tab"), ok.get("V5-R9a-tab")
    assert _eval([_tab(h=40.0)]).get("V5-R9a-tab")            # 높이 32 아님
    assert _eval([_tab(rad=4.0)]).get("V5-R9a-tab")           # 모서리 10 아님
    assert _eval([_tab(bw=[1.0] * 4)]).get("V5-R9a-tab")      # 안쪽 탭에 선


def test_R9a_tab_branch_unit():
    """높이 갈래와 선 · 모서리 갈래가 줄 머리말로 갈라지는지(두 시험이 이 갈래로 줄을 가른다)."""
    height = _eval([_tab(h=40.0)]).get("V5-R9a-tab") or []
    assert height and all(parts_rules.tab_branch(l) == "높이" for l in height), height
    radius = _eval([_tab(rad=4.0)]).get("V5-R9a-tab") or []
    assert radius and all(parts_rules.tab_branch(l) == "모서리" for l in radius), radius
    inner = _eval([_tab(bw=[1.0] * 4)]).get("V5-R9a-tab") or []
    assert inner and all(parts_rules.tab_branch(l) == "선" for l in inner), inner
    outer_ok = _eval([_tab(tag="div", cls="ui-segmented seg", path="div.ui-segmented.seg", role="",
                           bw=[1.5] * 4, bc=["rgb(151, 130, 92)"] * 4)])
    assert not outer_ok.get("V5-R9a-tab"), outer_ok.get("V5-R9a-tab")
    outer = _eval([_tab(tag="div", cls="ui-segmented seg", path="div.ui-segmented.seg", role="",
                        bw=[0.0] * 4)]).get("V5-R9a-tab") or []
    assert outer and all(parts_rules.tab_branch(l) == "선" for l in outer), outer
    assert not _eval([_tab()]).get("V5-R9a-tab")            # 32 · 모서리 10 · 안쪽 선 0 은 어느 갈래에도 안 걸린다


def test_F_R5_radio_same_width_unit():
    def radio(w, y):
        return _rec(tag="label", cls="radio", path="label.radio", role="radio", anc=["form.opts"], w=w, y=y)
    same = _eval([radio(200.0, 0), radio(200.0, 60), radio(200.0, 120)])
    assert not same.get("F-R5"), same.get("F-R5")
    assert _eval([radio(200.0, 0), radio(220.0, 60), radio(250.0, 120)]).get("F-R5")
    assert not _eval([radio(44.75, 0), radio(55.13, 0)]).get("F-R5")  # 한 줄에 가로로 놓인 세그먼트


def test_F_R10_rail_text_fits_unit():
    def rail(sw, cw=46):
        return _rec(tag="a", cls="prail-item", path="a.prail-item", sw=sw, cw=cw)
    assert not _eval([rail(46)]).get("F-R10")
    assert _eval([rail(49)]).get("F-R10")


def test_cardlink_state_assignment_unit():
    """kinds.json 배정: a.po-pl-req 는 누르는 카드, .turn · .blocked 는 상태 카드."""
    from checker.tests.console_ui.kinds import kind_of
    assert kind_of("a", "po-pl-req", "a.po-pl-req") == "cardlink"
    assert kind_of("a", "po-pl-req turn", "a.po-pl-req.turn") == "state"
    assert kind_of("a", "po-pl-req blocked", "a.po-pl-req.blocked") == "state"


def test_border_kind_color_branch_unit():
    """state · navy 는 굵기만 보고, cardlink 는 선 색(=--bd)도 본다."""
    state = _rec(tag="div", cls="bad", path="div.bad", bw=[1.0] * 4,
                 bc=["rgb(155, 34, 38)"] * 4)
    assert not _eval([state]).get("V5-R1R2")                                   # 상태 색은 --bd 가 아니다
    assert _eval([_rec(tag="div", cls="bad", path="div.bad", bw=[3.0] * 4)]).get("V5-R1R2")
    navy = _rec(tag="div", cls="ask", path="div.ask", bw=[1.5] * 4,
                bc=["rgb(255, 255, 255)"] * 4, bg="rgb(36, 48, 74)")
    assert not _eval([navy]).get("V5-R1R2")                                    # 남색 카드는 굵기만
    assert _eval([_rec(tag="div", cls="ask", path="div.ask", bw=[3.0] * 4)]).get("V5-R1R2")
    assert not _eval([_rec(tag="a", cls="po-pl-req", path="a.po-pl-req", bw=[1.0] * 4,
                           bc=["rgb(151, 130, 92)"] * 4)]).get("V5-R1R2")
    assert _eval([_rec(tag="a", cls="po-pl-req", path="a.po-pl-req", bw=[1.0] * 4,
                       bc=["rgb(128, 134, 154)"] * 4)]).get("V5-R1R2")         # 누르는 카드는 색을 본다


def _cardlink(**over) -> dict:
    base = {"tag": "a", "cls": "po-pl-req", "path": "a.po-pl-req", "rad": 10.0,
            "bw": [1.0] * 4, "bc": ["rgb(151, 130, 92)"] * 4, "bg": "rgb(255, 252, 246)"}
    base.update(over)
    return _rec(**base)


def test_v3_cardlink_hover_navy_unit():
    ok = _eval([_cardlink()], hover=[_cardlink(bc=["rgb(36, 48, 74)"] * 4)])
    assert not ok.get("V3-cardlink"), ok.get("V3-cardlink")
    assert _eval([_cardlink()], hover=[_cardlink(bc=["rgb(128, 134, 154)"] * 4)]).get("V3-cardlink")
    assert _eval([_cardlink()], hover=[_cardlink(bw=[0.0] * 4)]).get("V3-cardlink")
    disabled = _cardlink(dis=True, bc=["rgb(1, 2, 3)"] * 4)
    assert not _eval([_cardlink()], hover=[disabled]).get("V3-cardlink")   # 비활성은 뺀다


def test_v3_select_button_unit():
    opt = _rec(tag="button", cls="ui-option", path="button.ui-option", h=40.0, rad=10.0,
               bw=[1.0] * 4, bc=["rgb(151, 130, 92)"] * 4)
    assert not _eval([opt]).get("V3-select")
    assert _eval([_rec(tag="button", cls="ui-option", path="button.ui-option", rad=4.0,
                       bw=[1.0] * 4, bc=["rgb(151, 130, 92)"] * 4)]).get("V3-select")
    assert _eval([_rec(tag="button", cls="ui-option", path="button.ui-option", rad=10.0,
                       bw=[3.0] * 4, bc=["rgb(151, 130, 92)"] * 4)]).get("V3-select")
    settings = _eval([_rec(tag="button", cls="theme-card", path="button.theme-card", rad=14.0,
                           bw=[2.0] * 4, bc=["rgb(151, 130, 92)"] * 4)])
    assert settings.get("V3-select-settings") and not settings.get("V3-select")


def test_v3_select_settings_swrow_unit():
    """설정 토글 줄(swrow)은 상자 없는 줄이라 V3-select-settings 대상에서 뺀다."""
    swrow = _rec(tag="button", cls="ui-switch swrow", path="button.ui-switch.swrow",
                 bw=[0.0] * 4, rad=0.0)
    assert parts_rules.kind_of(swrow) == "select"
    assert not _eval([swrow]).get("V3-select-settings")  # parts_rules 의 swrow 건너뛰기를 빼면 선 0 · 모서리 0 으로 이 단언이 실패한다


def test_navrow_po_ssa_assignment_unit():
    """kinds.json 배정: 홈 「세션 목록」 줄 a.po-ssa 는 이동 줄(theme-post.css:1894-1895 — 선 0 · 모서리 0 · 바탕 투명, 올리면 --soft)."""
    from checker.tests.console_ui.kinds import kind_of
    assert kind_of("a", "po-ssa", "a.po-ssa") == "navrow"
    assert kind_of("a", "rec", "a.rec") == "cardlink"


def test_rec_and_memo_next_assignment_unit():
    """kinds.json 배정: .tb-page 안 기록 줄 a.rec 는 이동 줄, 메모 「다음」 단추(po-memo-next)는 보조 버튼, 그 밖 a.rec 는 누르는 카드."""
    from checker.tests.console_ui.kinds import kind_of
    assert kind_of("a", "rec", "div.tb-page > section.light.tb-light > div:nth-of-type(2) > a.rec") == "navrow"
    assert kind_of("a", "rec", "a.rec") == "cardlink"
    assert kind_of("button", "ui-btn po-link po-memo-next", "button.ui-btn.po-link.po-memo-next") == "second"
    assert kind_of("button", "po-link", "button.po-link") == "text"


def test_textbtn_option_assignment_unit():
    """kinds.json 배정: 글자 버튼(ui-option.textbtn)은 text, 그 밖의 ui-option 은 select."""
    from checker.tests.console_ui.kinds import kind_of
    assert kind_of("button", "ui-option textbtn qo", "button.ui-option.textbtn.qo") == "text"
    assert kind_of("button", "ui-option qopt", "button.ui-option.qopt") == "select"


def test_pickrow_input_mark_assignment_unit():
    """kinds.json 배정: label.pickrow 안 체크 상자는 고르기 버튼의 표시라 표식(mark)으로 보낸다."""
    from checker.tests.console_ui.kinds import kind_of
    assert kind_of("input", "", "label.srow2.pickrow > input") == "mark"


def test_selected_line_unit():
    """sel 기록은 --c-selected-line(남색) 선, 고르지 않은 기록은 --bd(베이지) 선을 엄격히 본다."""
    navy = ["rgb(36, 48, 74)"] * 4
    beige = ["rgb(151, 130, 92)"] * 4
    assert not _eval([_cardlink(sel=True, bc=navy)]).get("V5-R1R2")
    assert _eval([_cardlink(sel=True)]).get("V5-R1R2")          # sel 인데 --bd
    assert _eval([_cardlink(bc=navy)]).get("V5-R1R2")           # 고르지 않았는데 남색
    opt = dict(tag="button", cls="ui-option", path="button.ui-option", h=40.0, rad=10.0,
               bw=[1.0] * 4, bg="rgb(36, 48, 74)")
    assert not _eval([_rec(sel=True, bc=navy, **opt)]).get("V3-select")
    assert _eval([_rec(sel=True, bc=beige, **opt)]).get("V3-select")
    assert _eval([_rec(sel=False, bc=navy, **opt)]).get("V3-select")
    # 규칙 7(2026-11-28): 고른 선택지는 --c-selected-bg 바탕 + --c-selected-line 선.
    assert not _eval([_rec(sel=True, bc=navy, **opt)]).get("F-R7-select")
    assert _eval([_rec(sel=True, bc=beige, **opt)]).get("F-R7-select")             # 선 색이 --c-selected-line 아님
    assert _eval([_rec(sel=True, bc=navy, **dict(opt, bw=[0.0] * 4))]).get("F-R7-select")  # 선 없음
    assert _eval([_rec(sel=True, bc=navy, **dict(opt, bg="rgb(231, 234, 241)"))]).get("F-R7-select")  # --pri-soft 바탕


# ---------------------------------------------------------------- 규칙 15·R-LAYOUT-4 입력칸 안 버튼·combo 조각 시험(브라우저 필요)
SCROLL_OVERLAP = """<!doctype html><meta charset=utf-8><style>
body{margin:0;font:14px sans-serif} main.main{display:block}
.sc{height:100px;overflow-y:auto;width:300px;border:1px solid #000}
.sc button{display:block;height:30px;width:120px}
</style><main class=main><div class=page>
<div class=sc id=sc1><button>a</button><button>b</button><button>c</button><button>d</button><button>e</button><button id=f style="position:relative;top:-20px">f</button></div>
</div></main>"""


@pytest.fixture(scope="module")
def scroll_frag():
    return _measure_fragment(SCROLL_OVERLAP)


def test_layout4_catches_overlap_below_the_fold_in_the_same_scroll_pane(scroll_frag):
    """같은 세로 스크롤 칸 안에서 접힌 선 아래 두 버튼이 겹치면 그 짝을 below 로 잡는다(규칙 15: 칸의 세로 자르기를 뺀 상자로 견줌)."""
    pair = [o for o in scroll_frag["layout"]["overlaps"] if {o["aText"], o["bText"]} == {"e", "f"}]
    assert len(pair) == 1 and pair[0]["below"] is True


def test_layout4_interactive_below_sees_elements_past_the_scroll_fold(scroll_frag):
    """같은 조각에서 아래쪽(접힌 선 밖) 상호작용 요소 수를 세어, 측정이 스크롤 칸 아래까지 닿는지 근거를 남긴다."""
    assert scroll_frag["layout"]["interactiveBelow"] >= 1


CLIPPED_EDGE = """<!doctype html><meta charset=utf-8><style>
body{margin:0} main.main{display:block}
.sc{height:100px;overflow-y:auto;width:300px}
.sc button{display:block;height:30px;width:120px}
.out{position:absolute;left:0;top:120px;width:120px;height:30px}
</style><main class=main><div class=page>
<div class=sc id=sc><button>1</button><button>2</button><button>3</button><button>4</button><button id=in>5</button></div>
<button class=out id=out>밖</button>
</div></main>"""


def test_layout4_does_not_pair_a_clipped_inner_element_with_one_outside():
    """스크롤 칸 안(접힌 선 아래) 버튼과 칸 밖 버튼이 화면 좌표로만 겹치면 겹침이 아니다(옛 방식: 자른 상자로 견줌)."""
    m = _measure_fragment(CLIPPED_EDGE)
    assert not [o for o in m["layout"]["overlaps"] if {o["aText"], o["bText"]} == {"5", "밖"}]


NO_SCROLL_OVERLAP = """<!doctype html><meta charset=utf-8><style>
body{margin:0} main.main{display:block} button{position:absolute;width:100px;height:40px}
</style><main class=main><div class=page>
<button id=a style="left:10px;top:10px">가</button><button id=b style="left:50px;top:20px">나</button>
</div></main>"""


def test_layout4_overlap_without_a_scroll_ancestor_is_caught_and_below_is_false():
    m = _measure_fragment(NO_SCROLL_OVERLAP)
    pair = [o for o in m["layout"]["overlaps"] if {o["aText"], o["bText"]} == {"가", "나"}]
    assert len(pair) == 1 and pair[0]["below"] is False


BOX_KIDS = """<!doctype html><meta charset=utf-8><style>
body{margin:0} main.main{display:block;padding:16px}
.comp{display:flex;align-items:center;height:40px;padding:0 12px;border:1.5px solid #444;border-radius:10px;width:300px;margin:8px 0;box-sizing:border-box}
.k40{height:40px}.k32{height:32px}
</style><main class=main><div class=page>
<div class=comp data-ui=field-box id=b1><input data-ui=field-inner aria-label=x><button class=k40>보내기</button></div>
<div class=comp data-ui=field-box id=b2><input data-ui=field-inner aria-label=y><button class=k32>보내기</button></div>
</div></main>"""


def test_layout4_box_kid_overhang_distinguishes_a_40_from_a_centered_32_button():
    """입력칸(높이 40·선 1.5) 안 높이 40 버튼은 테두리를 덮고(over>0), 가운데 정렬한 32 버튼은 2px 넘게 띄운다(over<=-2)."""
    kids = {k["kid"]: k for k in _measure_fragment(BOX_KIDS)["extra"]["boxKids"]}
    assert max(kids["button.k40"]["over"].values()) > 0
    assert max(kids["button.k32"]["over"].values()) <= -2


def _boxkid(over):
    return {"box": "div.box", "kid": "button", "text": "보내기", "over": over}


def test_layout4_judges_box_kid_overhang_cover_touch_and_pass():
    """boxKids 판정: over 최댓값 +1 은 「를 덮음」, 0 은 「에 붙음」, -2 는 위반 없음."""
    cover = rules.r_layout_4(_m(extra={"boxKids": [_boxkid({"top": 1, "right": -5, "bottom": -5, "left": -5})]}))
    assert [v.value for v in cover if "를 덮음" in v.desc] == ["+1px"]
    touch = rules.r_layout_4(_m(extra={"boxKids": [_boxkid({"top": 0, "right": -5, "bottom": -5, "left": -5})]}))
    assert [v.value for v in touch if "에 붙음" in v.desc] == ["+0px"]
    assert not [v for v in rules.r_layout_4(_m(extra={"boxKids": [_boxkid({"top": -2, "right": -5, "bottom": -5, "left": -5})]})) if "입력칸 안 버튼" in v.desc]


COMBO_PLACES = """<!doctype html><meta charset=utf-8><style>
body{margin:0} main.main{display:block;padding:16px} header{display:block;padding:8px} button{height:32px;width:120px}
</style><header><div data-ui=combo><button class=ptop-combo-btn>헤더</button></div></header>
<main class=main><div class=page><div data-ui=combo><button class=ptop-combo-btn>본문</button></div></div></main>"""


def test_form_1_combo_in_header_and_body_are_collected_with_in_header():
    """헤더 안 닫힌 콤보 버튼과 본문 안 하나가 forms 에 ui=combo 로 모이고, 헤더 여부가 각각 참·거짓이다."""
    combos = [f for f in _measure_fragment(COMBO_PLACES)["extra"]["forms"] if f["ui"] == "combo"]
    assert len(combos) == 2  # 문서 순서: 헤더, 본문
    assert [f["inHeader"] for f in combos] == [True, False]


# 2026-11-29 사용자 지적 묶음: 순서 알약 · 파이프라인 아이콘 · 홈 아래 칸 버튼 · 같은 줄 버튼 종류 · 왼쪽 목록 링.
# 위반 값은 고치기 전 콘솔 실측값이다(G-16 막힌 알약 block · 글자 -6px, 알약 여백 두 벌, 아이콘 11.8px, 버튼 바닥까지 51.4px).
def _pill(**kw):
    p = {"sel": "li.step", "cls": "step done", "display": "flex", "padding": "8px 12px", "h": 36, "textOff": 0}
    p.update(kw)
    return p


def test_layout_3_step_pills_are_one_shape():
    assert rules.r_layout_3(_m(visual={"pills": [_pill(), _pill(cls="step now is-blocked"), _pill(cls="step next")]})) == []
    for bad in ({"display": "block", "textOff": -6}, {"padding": "4px 16px"}, {"h": 25.6}, {"textOff": -6}):
        vs = rules.r_layout_3(_m(visual={"pills": [_pill(), _pill(cls="step now blk", **bad)]}))
        assert vs and all(v.rule == "R-LAYOUT-3" for v in vs), bad


def test_layout_7_pipeline_icon_sits_on_the_first_line():
    assert rules.r_layout_7_icon(_m(visual={"plIcon": [{"sel": "a.po-pl-req", "slim": False, "off": 0.5}, {"sel": "a.po-pl-req.slim", "slim": True, "off": 9}]})) == []
    assert rules.r_layout_7_icon(_m(visual={"plIcon": [{"sel": "a.po-pl-req", "slim": False, "off": 11.8}]}))


def test_btn_7_card_buttons_sit_on_the_card_bottom():
    assert rules.r_btn_7(_m(visual={"footBtns": [{"sel": "div.fixpr", "btn": "AI 에게 고치라고 하기", "gap": 21.4, "padB": 21.5}]})) == []
    assert rules.r_btn_7(_m(visual={"footBtns": [{"sel": "div.fixpr", "btn": "AI 에게 고치라고 하기", "gap": 51.4, "padB": 21.5}]}))


def test_btn_1_one_row_does_not_mix_boxed_and_text_buttons():
    assert rules.r_btn_1_row(_m(visual={"btnRows": []})) == []
    vs = rules.r_btn_1_row(_m(visual={"btnRows": [{"sel": "div.acts", "texts": ["[글자]다시 확인하기", "[상자]다른 작업 하러 가기"]}]}))
    assert vs and vs[0].rule == "R-BTN-1"


def _ty(role="본문", fs=14, fw="400", lh="22.4px", tone="text", tag="span", **kw):
    r = {"sel": f"div.card>{tag}", "role": role, "fs": fs, "fw": fw, "lh": lh, "sample": "글", "tag": tag, "tone": tone, "inl": False, "empty": False, "num": False, "n": 1}
    r.update(kw)
    return r


def test_type_3_text_roles_follow_the_role_table():
    ok = [_ty(), _ty(fw="600", lh="19.6px"), _ty("보조", 12, "400", "18px", "muted"), _ty("라벨", 12, "600", "15.6px", "muted", tag="dt"),
          _ty("제목(h2)", 16, "600", "22.4px", tag="h2"), _ty("제목(h3)", 14, "600", "19.6px", tag="h3"), _ty("화면제목(h1)", 22, "700", "28.6px", tag="h1"),
          _ty(fs=22, fw="700", lh="28.6px", num=True, sample="3"), _ty(tone="muted", empty=True), _ty("단추", 13, "600", "20.8px", tag="button"),
          _ty(fw="600", lh="19.6px", tag="b"),  # 목록 줄의 항목 이름(문장 속 조각이 아님)
          _ty("보조", 12, "600", "15.6px", inl=True, num=True, sample="1")]  # 단계 번호처럼 숫자만인 앞머리
    assert rules.r_type_3(_m(visual={"type": ok})) == []
    bad = [_ty(fs=16, fw="700", lh="22.4px", tag="a"),  # 홈 「고쳐야 할 내 PR」 항목이 제목 크기
           _ty("라벨", 16, "600", "22.4px"),  # span.eb 카드 제목(제목 태그가 아님)
           _ty("라벨", 14, "400", "22.4px"),  # 머리글이 본문 크기
           _ty("라벨", 12, "400", "18px", tag="dt"),
           _ty("제목(h2)", 14, "600", "19.6px", tag="h2"), _ty("제목(h3)", 16, "700", "22.4px", tag="h3"),
           _ty("보조", 14, "400", "22.4px", "muted"),  # 힌트가 본문 크기
           _ty(tone="muted"),  # 옅은 본문(PR 칸 제목)
           _ty(fw="600", lh="19.6px", tag="b", inl=True),  # 팀 기록 「아직 안 풀린 문제 3건」 의 굵은 「3건」
           _ty(fs=22, fw="700", lh="28.6px", sample="0개")]  # 숫자뿐이 아닌 큰 글
    for b in bad:
        vs = rules.r_type_3(_m(visual={"type": [b]}))
        assert [v.rule for v in vs] == ["R-TYPE-3"], b


def test_type_3_still_judges_style_on_rows_without_color_fields():
    old = {"sel": "p", "role": "본문", "fs": 16, "fw": "700", "lh": "22.4px", "sample": "옛 원자료", "n": 1}  # 색 · 태그 필드가 없는 옛 원자료도 스타일은 판정한다
    assert [v.rule for v in rules.r_type_3(_m(visual={"type": [old]}))] == ["R-TYPE-3"]


def test_ring_1_left_session_list_avatar_ring():
    """L3·L4: 왼쪽 목록의 기억 고리는 아바타(34×40)를 감싸는 46×52 둥근 네모다."""
    TOK = {"--c-primary-fill": "#24304A", "--c-warning-line": "#9C7220", "--c-danger-line": "#B4513F",
           "--c-neutral-active": "#DDD2BE", "--c-neutral-hover": "#2D364B"}

    def item(pct, cls="", svg=True, arc="--c-primary-fill", dash=None, rx="13", w=46, h=52, sw=3, cap="round", pl="100", title=None, role="img", aria=None):
        s = None
        if svg:
            n = int(pct[:-1]) if re.match(r"^\d+%$", pct) else 0
            s = {"w": w, "h": h, "rx": rx, "sw": sw, "pathLen": pl, "cap": cap,
                 "dash": dash if dash is not None else (f"{n} 100" if n > 0 else None),
                 "track": TOK["--c-neutral-active"] if re.match(r"^\d+%$", pct) else "", "arc": TOK[arc]}
        return {"aria": aria if aria is not None else ("기억 " + pct if re.match(r"^\d+%$", pct) else ""),
                "title": title if title is not None else ("기억 " + pct + " · 세션" if re.match(r"^\d+%$", pct) else ""),
                "role": role, "cls": cls, "pct": pct, "ctx": False, "avW": 34, "avH": 40, "svg": s}

    def token(aria="기억 12만", title="창 크기를 몰라서 %는 확인 못 함 · 12만 토큰 사용", role="img"):
        return {"aria": aria, "title": title, "role": role, "cls": "", "pct": "", "ctx": False, "avW": 34, "avH": 40, "svg": None}

    def ms(items, theme="post-light", width=1440, screen="X-post-insp-ctx", ctx=0):
        ll = {"rows": len(items), "rings": sum(1 for i in items if i["svg"]), "ctx": ctx, "items": items}
        return [(theme, width, screen, _m(visual={"leftList": ll, "tokens": TOK}))]

    assert rules.x_ring_1_left(ms([item("31%")])) == []
    assert rules.x_ring_1_left(ms([item("85%", cls="warn", arc="--c-warning-line")])) == []
    assert rules.x_ring_1_left(ms([item("93%", cls="hot", arc="--c-danger-line")])) == []
    assert rules.x_ring_1_left(ms([item("0%")])) == []  # 0% 는 찬 고리 없이 바탕 고리만
    assert rules.x_ring_1_left(ms([item("93%", cls="", arc="--c-danger-line")]))  # 문턱 class 없음
    assert rules.x_ring_1_left(ms([item("93%", cls="hot", arc="--c-primary-fill")]))  # 찬 고리 색이 문턱 색 아님
    assert rules.x_ring_1_left(ms([item("31%", svg=False)]))  # 퍼센트를 아는 줄에 고리 없음
    assert rules.x_ring_1_left(ms([item("31%", w=16, h=16, sw=2.5, rx="7", pl=None)]))  # 옛 16px 고리
    assert rules.x_ring_1_left(ms([item("31%", dash="12 100")]))  # 찬 만큼이 퍼센트와 다름
    assert rules.x_ring_1_left(ms([item("31%", rx="13")], theme="post-dark"))  # 어둡게 바탕 고리는 --c-neutral-hover
    assert rules.x_ring_1_left(ms([item("31%", title="기억 31%")]))  # 설명이 「기억 N% · 」 로 시작하지 않음
    assert rules.x_ring_1_left(ms([item("31%")], ctx=1))  # 줄 끝 숫자(.po-ctx)가 남음
    # 토큰 수만 아는 줄은 고리 없이 이름 「기억 12만」 과 「창 크기를 몰라서」 설명, 모르는 줄은 이름·설명 없음
    assert rules.x_ring_1_left(ms([token()])) == []
    assert rules.x_ring_1_left(ms([token(title="기억 12만")]))  # 설명에 창 크기 문구 없음
    assert rules.x_ring_1_left(ms([token(role="")]))  # role img 아님
    assert rules.x_ring_1_left(ms([{"aria": "", "title": "", "role": "", "cls": "", "pct": "", "ctx": False, "avW": 34, "avH": 40, "svg": None}])) == []
    assert rules.x_ring_1_left(ms([{"aria": "기억 31%", "title": "기억 31% · 세션", "role": "img", "cls": "", "pct": "", "ctx": False, "avW": 34, "avH": 40, "svg": None}]))  # 이름만 있고 고리 없음
    assert rules.x_ring_1_left(ms([{"aria": "", "title": "기억 93% · 세션", "role": "", "cls": "", "pct": "", "ctx": False, "avW": 34, "avH": 40, "svg": None}]))  # 모르는 줄에 설명
    assert rules.x_ring_1_left([("post-light", 1440, "X-post-insp-ctx", _m(visual={"leftList": None}))])  # 넓은 화면에서 목록을 못 재면 통과하지 않는다
    assert rules.x_ring_1_left([("post-light", 768, "X-post-insp-ctx", _m(visual={"leftList": None}))]) == []
    assert rules.x_ring_1_left(ms([item("31%")], screen="G-11")) == []
