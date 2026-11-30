"""웹 콘솔 UI 규칙 정적 검사(scripts/check_console_ui.py)의 시험.

규칙마다 어긴 조각과 지킨 조각으로 판정을 확인하고, UI_RULES.md 와 스크립트의 규칙 번호가 같은지 본다.
마지막 시험은 저장소 전체가 위반 0 이라는 것이다.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import check_console_ui as cu  # noqa: E402

STATIC = "plugins/harness/console/static/"
CSS = STATIC + "theme-post.css"
JS = STATIC + "app.js"
UIJS = STATIC + "ui.js"
UICSS = STATIC + "ui.css"
TOKENS = STATIC + "tokens.css"
PY = "plugins/harness/console/server.py"


def rules_of(res, rule, key="violations"):
    return [v for v in res[key] if v.rule == rule]


def check(name, text, **kw):
    return cu.check_sources({name: text}, **kw)


def hit(name, text, rule, **kw):
    return rules_of(check(name, text, **kw), rule)


def js_h(props_text="", tag="p"):
    return "h('%s', { %s });\n" % (tag, props_text)


# ---------------------------------------------------------------- 규칙 번호 동기화
def test_rule_sync_with_ui_rules_md():
    """R-META-2: UI_RULES.md 의 모든 ### R-… 가 정적 스크립트나 실측 목록에 대응된다."""
    md = (ROOT / cu.CONSOLE / "UI_RULES.md").read_text(encoding="utf-8")
    render_ids, _ = cu.load_render_rules(str(ROOT))
    assert [f"{v.file}:{v.line} {v.msg}" for v in cu.check_rule_sync(md, render_ids)] == []


def test_rule_sync_flags_missing_and_stale():
    md = "### R-ZZZ-1 가짜\n검사: 정적\n\n### R-TOKEN-1 색\n검사: 정적\n"
    out = cu.check_rule_sync(md, [], static_ids=["R-TOKEN-1", "R-OLD-1"])
    msgs = " ".join(v.msg for v in out)
    assert "R-ZZZ-1" in msgs and "R-OLD-1" in msgs
    assert {v.rule for v in out} == {"R-META-2"}


def test_rule_sync_render_list_counts():
    md = "### R-ZZZ-1 가짜\n검사: 실측\n"
    assert cu.check_rule_sync(md, ["R-ZZZ-1"], static_ids=[]) == []


def test_md_rules_reads_check_kinds():
    got = cu.md_rules("### R-A-1 x\n본문\n검사: 정적, 실측\n### R-B-1 y\n검사: 사람\n")
    assert got == {"R-A-1": {"정적", "실측"}, "R-B-1": {"사람"}}


# ---------------------------------------------------------------- R-TOKEN-1 / R-TOKEN-2
def test_token1_css():
    assert hit(CSS, ".a { color: #fff; }", "R-TOKEN-1")
    assert hit(CSS, ".a { background: rgba(0, 0, 0, .5); }", "R-TOKEN-1")
    assert hit(CSS, ".a { border: 1px solid red; }", "R-TOKEN-1")
    assert hit(CSS, ":root { --x: #123456; }", "R-TOKEN-1")  # 토큰 정의 블록이 아닌 파일
    assert not hit(CSS, ".a { color: var(--c-neutral-fg); background: transparent; border-color: currentColor; outline-color: inherit; }", "R-TOKEN-1")
    assert not hit(TOKENS, ":root { --c-primary-fill: #123456; }", "R-TOKEN-1")
    assert not hit(CSS, ".a { background: url(data:image/svg+xml;utf8,%3Csvg fill='%23fff'%3E); }", "R-TOKEN-1")


def test_token1_js():
    assert hit(JS, js_h("style: 'color:#ff0000'"), "R-TOKEN-1")
    assert hit(JS, "el.style.background = 'rgb(1, 2, 3)';\n", "R-TOKEN-1")
    assert not hit(JS, "var t = '#865 번 이슈'; var s = '&#9660;'; var q = document.querySelector('#nb');\n", "R-TOKEN-1")
    assert not hit(JS, "// color: #ff0000 은 주석\n", "R-TOKEN-1")


def test_token2_roles_share_value():
    # 상태 역할끼리 같은 값
    assert hit(TOKENS, ":root { --c-success-fill: #111111; --c-danger-fill: #111111; }", "R-TOKEN-2")
    # 상태 역할이 primary·secondary·neutral 의 -fill·-soft·-line 과 같은 값
    assert hit(TOKENS, ":root { --c-primary-fill: #111111; --c-warning-soft: #111111; }", "R-TOKEN-2")
    assert hit(TOKENS, ":root { --c-info-line: #222222; --c-neutral-fill: #222222; }", "R-TOKEN-2")
    # primary·secondary·neutral 끼리는 -fg·바탕을 나눠 써도 된다
    assert not hit(TOKENS, ":root { --c-primary-fg: #222222; --c-secondary-fg: #222222; --c-neutral-fill: #222222; --c-secondary-soft: #222222; }", "R-TOKEN-2")
    # -fg·-on 은 상태 역할이라도 비교하지 않는다
    assert not hit(TOKENS, ":root { --c-danger-fg: #333333; --c-primary-fg: #333333; --c-danger-on: #ffffff; --c-success-on: #ffffff; }", "R-TOKEN-2")
    # 같은 역할 안, 라이트·다크 따로
    assert not hit(TOKENS, ":root { --c-danger-fill: #111111; --c-danger-line: #111111; }", "R-TOKEN-2")
    assert not hit(TOKENS, ":root { --c-success-fill: #111111; } :root[data-mode=\"dark\"] { --c-danger-fill: #111111; }", "R-TOKEN-2")


# ---------------------------------------------------------------- R-SPACE-1 / TYPE / SHAPE
def test_space1():
    assert hit(CSS, ".a { padding: 7px; }", "R-SPACE-1")
    assert hit(CSS, ".a { margin: 0 6px; }", "R-SPACE-1")
    assert hit(CSS, ".a { top: calc(100% - 8px); }", "R-SPACE-1")
    assert hit(CSS, ".a { gap: .5em; }", "R-SPACE-1")
    assert not hit(CSS, ".a { margin: 0 auto; padding: var(--s-2) 50%; gap: calc(var(--s-2) * 2); inset: 0; left: calc(-1 * var(--s-2)); }", "R-SPACE-1")
    assert not hit(CSS, ".a { border: 1px solid var(--c-neutral-line); width: 33px; }", "R-SPACE-1")


def test_type1():
    assert hit(CSS, ".a { font-size: 13.5px; }", "R-TYPE-1")
    assert hit(CSS, ".a { font-weight: 600; }", "R-TYPE-1")
    assert hit(CSS, ".a { line-height: 1.5; }", "R-TYPE-1")
    assert hit(CSS, ".a { font: 14px/1.4 sans-serif; }", "R-TYPE-1")
    assert not hit(CSS, ".a { font-size: var(--t-body-size); font-weight: var(--t-body-weight); line-height: inherit; font: var(--t-body); }", "R-TYPE-1")
    assert not hit(CSS, "@font-face { font-family: X; font-weight: 400; }", "R-TYPE-1")


def test_shape1():
    assert hit(CSS, ".a { border-radius: 6px; }", "R-SHAPE-1")
    assert hit(CSS, ".a { border-top-left-radius: 50%; }", "R-SHAPE-1")
    assert hit(CSS, ".a { box-shadow: 0 1px 2px var(--c-neutral-line); }", "R-SHAPE-1")
    assert not hit(CSS, ".a { border-radius: var(--r-md) var(--r-md) 0 0; box-shadow: var(--sh-card), var(--sh-pop); }", "R-SHAPE-1")
    assert not hit(CSS, ".a { border-radius: 0; box-shadow: none; }", "R-SHAPE-1")


# ---------------------------------------------------------------- 레이아웃
def test_layout1_is_warning_by_default_and_error_when_strict():
    res = check(CSS, ".a { display: flex; }")
    assert not rules_of(res, "R-LAYOUT-1") and rules_of(res, "R-LAYOUT-1", "warnings")
    assert rules_of(check(CSS, ".a { display: grid; }", strict_layout=True), "R-LAYOUT-1")
    ok = check(UICSS, ".stack { display: flex; }")
    assert not rules_of(ok, "R-LAYOUT-1") and not rules_of(ok, "R-LAYOUT-1", "warnings")


def test_layout5_media():
    assert hit(CSS, "@media (max-width: 900px) { .a { color: var(--x); } }", "R-LAYOUT-5")
    assert hit(CSS, "@media (min-width: 40em) { .a { color: var(--x); } }", "R-LAYOUT-5")
    assert not hit(CSS, "@media (max-width: 1024px) { .a { color: var(--x); } } @media (min-width: 768px) and (prefers-reduced-motion: reduce) { .b { color: var(--x); } }", "R-LAYOUT-5")


# ---------------------------------------------------------------- 버튼
def test_btn1():
    assert hit(JS, js_h("text: '보내기'", "button"), "R-BTN-1")
    assert hit(JS, "var b = document.createElement('button');\n", "R-BTN-1")
    assert not hit(UIJS, js_h("text: '보내기'", "button"), "R-BTN-1")
    assert not hit(JS, "Button({ text: '보내기' });\n// h('button') 은 주석\n", "R-BTN-1")


def test_btn1_variant_names():
    for ok in ("primary", "secondary", "success", "danger"):
        assert not hit(JS, "UI.Button({ variant: '%s', text: '보내기' });\n" % ok, "R-BTN-1")
    assert hit(JS, "UI.Button({ variant: 'ghost', text: '보내기' });\n", "R-BTN-1")
    assert hit(JS, "Button({ variant: 'link', size: 'sm', text: '보내기' });\n", "R-BTN-1")
    # 삼항이면 두 값 모두 본다
    assert hit(JS, "Button({ variant: on ? 'primary' : 'ghost', text: '보내기' });\n", "R-BTN-1")
    assert not hit(JS, "Button({ variant: on ? 'primary' : 'secondary', text: '보내기' });\n", "R-BTN-1")
    # 삼항 조건 안의 비교 문자열은 변형이 아니다
    assert not hit(JS, "Button({ variant: r.risk === 'irreversible' ? 'danger' : 'success', text: '허락하기' });\n", "R-BTN-1")
    assert hit(JS, "Button({ variant: r.risk === 'irreversible' ? 'danger' : 'ghost', text: '허락하기' });\n", "R-BTN-1")
    # 변형 말고 다른 속성의 글은 상관없다
    assert not hit(JS, "Button({ variant: 'primary', legacy: 'ghost', text: '보내기' });\n", "R-BTN-1")


def test_btn2_opacity_for_disabled():
    assert hit(CSS, ".b:disabled { opacity: .5; }", "R-BTN-2")
    assert hit(CSS, ".b[aria-disabled=\"true\"] { opacity: 0.4; }", "R-BTN-2")
    assert not hit(CSS, ".b:not(:disabled) { opacity: .5; } .b:disabled { background: var(--c-disabled-bg); }", "R-BTN-2")


def test_btn2_state_rules_in_ui_css():
    full = ".btn {} .btn:hover {} .btn:active {} .btn:focus-visible {} .btn:disabled {}"
    assert not hit(UICSS, full, "R-BTN-2")
    got = hit(UICSS, ".btn {} .btn:hover {}", "R-BTN-2")
    assert any("focus-visible" in v.msg for v in got) and any("disabled" in v.msg for v in got)
    # ui.css 가 없으면 '검사 못 함'
    assert "R-BTN-2(상태 규칙 유무)" in check(CSS, ".a {}")["not_checked"]


def test_btn6_icon_pairs():
    ui = "export var ICON_MEANINGS = { bell: ['알림'], menu: ['메뉴'], close: ['닫기'] };\n"
    ok = "IconButton({ icon: 'bell', label: '알림' });\n"
    bad_pair = "IconButton({ icon: 'bell', label: '메뉴' });\n"
    bad_icon = "IconButton({ icon: 'star', label: '별' });\n"
    res = cu.check_sources({UIJS: ui, JS: ok})
    assert not rules_of(res, "R-BTN-6") and "R-BTN-6" not in res["not_checked"]
    assert rules_of(cu.check_sources({UIJS: ui, JS: bad_pair}), "R-BTN-6")
    assert rules_of(cu.check_sources({UIJS: ui, JS: bad_icon}), "R-BTN-6")


def test_btn6_not_checked_without_ui_js():
    res = check(JS, "IconButton({ icon: 'bell', label: '알림' });\n")
    assert "R-BTN-6" in res["not_checked"] and not rules_of(res, "R-BTN-6")
    assert cu.exit_code(dict(res, errors=[])) == 2  # 위반 0 이어도 검사 못 한 규칙이 있으면 통과가 아님


# ---------------------------------------------------------------- 상태·폼
def test_state1_css_class_and_duplicates():
    assert hit(CSS, ".tab.on { font-weight: var(--x); }", "R-STATE-1")
    assert hit(CSS, ".row.is-active .n { color: var(--x); }", "R-STATE-1")
    assert not hit(CSS, ".tab[aria-selected=\"true\"] { color: var(--x); } .tab.on[aria-pressed=\"true\"] { color: var(--x); }", "R-STATE-1")
    dup = ".x { color: var(--a); } .y { color: var(--a); } .x { color: var(--b); }"
    assert len(hit(CSS, dup, "R-STATE-1")) == 1
    assert not hit(CSS, ".x { color: var(--a); } .x { padding: 0; }", "R-STATE-1")
    assert not hit(CSS, ".x { color: var(--a); } @media (max-width: 768px) { .x { color: var(--b); } }", "R-STATE-1")


def test_state1_js_class():
    assert hit(JS, "el.classList.toggle('on', open);\n", "R-STATE-1")
    assert hit(JS, "h('button', { class: 'chip' + (sel ? ' on' : '') });\n", "R-STATE-1")
    assert hit(JS, "h('li', { class: 'row is-active' });\n", "R-STATE-1")
    assert not hit(JS, "if (state === 'on') {}\nh('button', { 'aria-pressed': String(sel), class: 'chip' });\n", "R-STATE-1")


def test_state2_outline():
    assert hit(CSS, ".a:focus { outline: none; }", "R-STATE-2")
    assert hit(CSS, ".a { outline: 0; }", "R-STATE-2")
    assert not hit(CSS, ".a:focus { outline: none; box-shadow: 0 0 0 2px var(--c-focus); }", "R-STATE-2")
    assert not hit(CSS, ".a:focus:not(:focus-visible) { outline: none; }", "R-STATE-2")
    assert not hit(CSS, ".a:focus-visible { outline: 2px solid var(--c-focus); outline-offset: 2px; }", "R-STATE-2")
    assert not hit(CSS, ".box:focus-within { box-shadow: var(--sh-pop); } .box input:focus { outline: none; }", "R-STATE-2")


def test_form1_input_name_and_placeholder_color():
    assert hit(JS, js_h("type: 'text', placeholder: '이름'", "input"), "R-FORM-1")
    assert hit(JS, js_h("rows: 3", "textarea"), "R-FORM-1")
    assert not hit(JS, js_h("type: 'text', 'aria-label': '이름'", "input"), "R-FORM-1")
    assert not hit(JS, "h('label', null, '이름', h('input', { type: 'text' }));\n", "R-FORM-1")
    assert not hit(JS, js_h("type: 'hidden'", "input"), "R-FORM-1")
    assert hit(CSS, "input::placeholder { color: var(--lmuted); }", "R-FORM-1")
    assert not hit(CSS, "input::placeholder { color: var(--c-neutral-fg-muted); }", "R-FORM-1")


def test_feedback1_direct_states():
    assert hit(JS, js_h("text: '아직 세션이 없어요.'"), "R-FEEDBACK-1")
    assert hit(JS, js_h("text: '불러오는 중이에요.'"), "R-FEEDBACK-1")
    assert hit(JS, js_h("text: '목록을 불러오지 못했어요.'"), "R-FEEDBACK-1")
    assert not hit(JS, "EmptyState({ text: '아직 세션이 없어요.' });\nstateBox('warn', '불러오지 못했어요');\nNotice({ text: '불러오는 중이에요.' });\n", "R-FEEDBACK-1")
    assert not hit(UIJS, js_h("text: '아직 세션이 없어요.'"), "R-FEEDBACK-1")


def test_feedback1_heading_is_not_empty_state():
    # 화면 제목(h1·h2)이 우연히 빈 상태 문구처럼 읽혀도 제목이다
    assert not hit(JS, "h('h1', { text: '아직 작업이 없어요' });\n", "R-FEEDBACK-1")
    assert not hit(JS, "h('h2', { class: 'x' }, '쓸 수 있는 도구가 없어요');\n", "R-FEEDBACK-1")
    # 제목이 아닌 요소는 그대로 걸린다
    assert hit(JS, "h('h3', { text: '아직 세션이 없어요.' });\n", "R-FEEDBACK-1")
    assert hit(JS, "h('div', {}, h('p', { text: '아직 세션이 없어요.' }));\n", "R-FEEDBACK-1")


def test_dialog1_aria_modal_outside_component():
    assert hit(JS, js_h("role: 'dialog', 'aria-modal': 'true'", "div"), "R-DIALOG-1")
    assert hit(JS, "dlg.showModal();\n", "R-DIALOG-1")
    assert not hit(UIJS, js_h("role: 'dialog', 'aria-modal': 'true'", "div"), "R-DIALOG-1")
    assert not hit(JS, "var d = el.closest('[role=\"dialog\"], [aria-modal=\"true\"]');\n", "R-DIALOG-1")


# ---------------------------------------------------------------- 문구
def test_copy1_tone():
    assert hit(JS, js_h("text: '저장했습니다.'"), "R-COPY-1")
    assert hit(JS, js_h("text: '요구사항이 지금 어디까지 왔나'"), "R-COPY-1") is not None
    assert hit(JS, js_h("title: '이 파일은 없어.'"), "R-COPY-1")
    assert not hit(JS, js_h("text: '저장했어요.'"), "R-COPY-1")
    assert not hit(JS, js_h("text: '저장'"), "R-COPY-1")


def test_copy1_exceptions_user_drafts_and_ai():
    assert not hit(JS, "sendFollow('다 고쳤어. 이어서 해 줘.');\n", "R-COPY-1")
    assert not hit(JS, js_h("placeholder: '예: 표의 항목 순서를 바꿔 줘'", "textarea"), "R-COPY-1")
    assert not hit(JS, "var KINDS = [['개발 Spec', '요구로 설계서', 'spec', '개발 Spec 을 만들고 싶어. ']];\n", "R-COPY-1")
    assert not hit(JS, "console.warn('목록을 불러오지 못했습니다', e);\n", "R-COPY-1")
    assert not hit(JS, "// 저장했습니다 주석\n", "R-COPY-1")
    assert hit(PY, 'raise_ = {"error": "저장했습니다."}\n', "R-COPY-1")
    assert not hit("plugins/harness/console/handoff.py", 'x = {"error": "알려 주십시오."}\n', "R-COPY-1")
    assert not hit(PY, 'additional = {"additionalContext": "이어서 하십시오."}\n', "R-COPY-1")


def test_copy2_button_text():
    assert hit(JS, js_h("text: '확인'", "button"), "R-COPY-2")
    assert hit(JS, js_h("text: '이 프로젝트로'", "button"), "R-COPY-2")
    assert hit(JS, js_h("text: '중단하기'", "button"), "R-COPY-2")
    assert hit(JS, js_h("text: busy ? '보내는 중' : '답'", "button"), "R-COPY-2")
    assert hit(JS, "h('button', { type: 'button' }, '다시 불러오기');\n", "R-COPY-2")
    assert not hit(JS, js_h("text: '다시 확인하기'", "button"), "R-COPY-2")
    assert not hit(JS, js_h("text: busy ? '보내는 중' : '보내기'", "button"), "R-COPY-2")
    assert not hit(JS, js_h("text: '새 세션에서 ' + name + ' 시작하기'", "button"), "R-COPY-2")
    assert not hit(JS, js_h("text: '✕'", "button"), "R-COPY-2")
    assert not hit(JS, js_h("text: '다시 확인하기 (3)'", "button"), "R-COPY-2")


def test_copy2_synonyms_in_any_text():
    assert hit(JS, js_h("text: '새로 고침이 필요해요.'"), "R-COPY-2")
    assert hit(JS, js_h("text: '더 보기'"), "R-COPY-2")
    assert not hit(JS, js_h("text: '자세히 보기'"), "R-COPY-2")
    assert not hit(JS, js_h("text: '나중에 다시 알려 줄게요.'"), "R-COPY-2")  # '나중에' 는 버튼 글에서만 막는다
    assert hit(JS, js_h("text: '이번 주에 1개 뽑았어요'"), "R-COPY-2")  # 고객 양식 파일로 만들기는 「내보내기」
    assert not hit(JS, js_h("text: '이번 주에 고객 양식으로 1개 내보냈어요'"), "R-COPY-2")


def test_copy3_terms():
    assert hit(JS, js_h("text: '새 판이 있어요.'"), "R-COPY-3")
    assert hit(JS, js_h("text: '이 단추를 눌러 주세요.'"), "R-COPY-3")
    assert hit(JS, js_h("text: '합쳐졌어요.'"), "R-COPY-3")
    assert hit(JS, js_h("text: '다음 갈래로 넘겨요.'"), "R-COPY-3")
    assert hit(JS, js_h("text: '대화가 두 갈래로 갈라져요.'"), "R-COPY-3")
    assert hit(JS, js_h("text: '기억을 요약하는 중이에요.'"), "R-COPY-3")
    assert not hit(JS, js_h("text: '기억 ' + m.pct + '%'"), "R-COPY-3")  # 사용량 표시의 화면 읽기용 이름 「기억 31%」 는 예외(2026-11-28 사용자 결정, v5 R18~R20)
    assert not hit(JS, js_h("text: '기억 ' + m.text"), "R-COPY-3")  # 사용량 표시 전부(2026-11-28 studio 최종 검사 규칙 12)
    assert not hit(JS, js_h("text: '기억 ' + t"), "R-COPY-3")
    assert hit(JS, js_h("text: '검토 요청을 열었어요.'"), "R-COPY-3")
    assert hit(JS, js_h("text: '보조 AI 가 일해요.'"), "R-COPY-3")
    assert hit(PY, 'x = {"error": "감싸개를 못 만들었어요."}\n', "R-COPY-3")
    assert not hit(JS, js_h("text: '새 버전이 있어요.'"), "R-COPY-3")
    assert not hit(JS, js_h("text: '대화 판 위에서 골라요.'"), "R-COPY-3")
    assert not hit(JS, js_h("text: '판정과 판단은 달라요.'"), "R-COPY-3")
    assert not hit(JS, js_h("text: '합쳐서 20MB 까지 올려요.'"), "R-COPY-3")


WF = "plugins/harness/workflow.json"


def wf_json(step):
    return json.dumps({"doc": "갈래 설명", "flows": [{"id": "a", "steps": [step]}]}, ensure_ascii=False, indent=2)


def test_copy3_workflow_json_screen_fields():
    for key, text in (("name", "승인받고 합쳐지기 기다리기"), ("short", "승인·합치기"), ("hint", "승인과 병합은 사람이 해요."),
                      ("easy", "단추를 눌러요"), ("plain", "새 판 확인하기")):
        assert hit(WF, wf_json({"id": "s", key: text}), "R-COPY-3"), key
    assert hit(WF, '{"evidence": {"pr_merged": "그 검토 요청이 합쳐졌다"}}', "R-COPY-3")
    assert not hit(WF, wf_json({"id": "s", "name": "승인받고 머지 기다리기", "short": "승인·머지"}), "R-COPY-3")


def test_copy2_workflow_json_screen_fields():
    assert hit(WF, wf_json({"id": "s", "name": "백로그 엑셀 뽑기", "short": "뽑기"}), "R-COPY-2")
    assert hit(WF, '{"tools": [{"id": "reload", "name": "하네스 다시 불러오기"}]}', "R-COPY-2")
    assert not hit(WF, wf_json({"id": "s", "name": "백로그 엑셀 내보내기", "short": "내보내기"}), "R-COPY-2")
    assert not hit(WF, wf_json({"id": "s", "name": "내보내기", "basis": [{"file": "x.md", "quote": "백로그를 뽑는다"}]}), "R-COPY-2")


def test_copy3_workflow_json_skips_quote_basis_doc():
    step = {"id": "s", "name": "머지 기다리기", "basis": [{"file": "rules/x.md", "quote": "Spec PR 은 설계가 정해지면 병합한다."}]}
    assert not hit(WF, wf_json(step), "R-COPY-3")


def test_copy3_workflow_json_broken_is_not_checked():
    res = check(WF, "{ 깨진 json")
    assert not rules_of(res, "R-COPY-3")
    assert any(WF in k for k in res["not_checked"])


def test_copy4_whose_turn():
    assert hit(JS, js_h("text: '내 차례예요.'"), "R-COPY-4")
    assert not hit(JS, js_h("text: '답을 기다려요.'"), "R-COPY-4")
    # #1093 사용자 결정: 오늘 화면 패널 이름 「내 차례」 와 그 이름을 그대로 쓴 승인된 문구는 예외
    assert not hit(JS, js_h("text: '내 차례'"), "R-COPY-4")
    assert not hit(JS, js_h("text: '내 차례가 있어요'"), "R-COPY-4")


def test_copy5_em_dash():
    assert hit(JS, js_h("text: '요약 — 끝났어요.'"), "R-COPY-5")
    assert hit(JS, js_h("text: '—'"), "R-COPY-5")
    assert not hit(JS, js_h("text: '요약 · 끝났어요.'"), "R-COPY-5")
    assert not hit(JS, "// 주석 — 괜찮아요\n", "R-COPY-5")
    assert hit("plugins/harness/console/static/index.html", "<p>안내 — 하나</p>", "R-COPY-5")


# ---------------------------------------------------------------- 예외 주석
def test_allow_needs_reason_and_is_listed():
    css = "/* ui-allow R-TOKEN-1: 장면 그림은 밝게 고정 */\n.a { color: #fff; }\n"
    res = check(CSS, css)
    assert not rules_of(res, "R-TOKEN-1") and not rules_of(res, "R-META-1")
    assert res["allows"] == [{"file": CSS, "line": 1, "rule": "R-TOKEN-1", "reason": "장면 그림은 밝게 고정", "applied": 1}]
    same_line = ".a { color: #fff; } /* ui-allow R-TOKEN-1: 이유 있음 */\n"
    assert not hit(CSS, same_line, "R-TOKEN-1")
    assert hit(CSS, "/* ui-allow R-TOKEN-1: */\n.a { color: #fff; }\n", "R-META-1")
    assert hit(CSS, "/* ui-allow R-TOKEN-1: */\n.a { color: #fff; }\n", "R-TOKEN-1")  # 이유 없는 예외는 막지도 못한다
    assert hit(CSS, ".a { color: #fff; } /* ui-allow R-TOKEN-1 */\n", "R-META-1")


def test_allow_scope_is_same_or_previous_line_and_same_rule():
    far = "/* ui-allow R-TOKEN-1: 이유 */\n\n.a { color: #fff; }\n"
    assert hit(CSS, far, "R-TOKEN-1")
    other = "/* ui-allow R-SPACE-1: 이유 */\n.a { color: #fff; }\n"
    assert hit(CSS, other, "R-TOKEN-1")
    js = "// ui-allow R-COPY-5: 빈 값 표시\nh('span', { text: '—' });\n"
    assert not hit(JS, js, "R-COPY-5")
    assert check(JS, js)["allows"][0]["applied"] == 1


def test_allow_in_python():
    py = '# ui-allow R-COPY-3: 상태 이름이라 바꿀 수 없음\nx = {"error": "단추 오류"}\n'
    assert not hit(PY, py, "R-COPY-3")


# ---------------------------------------------------------------- 명령줄
def make_tree(tmp_path, css="", js="", md=None):
    st = tmp_path / "plugins/harness/console/static"
    st.mkdir(parents=True)
    (st / "theme-post.css").write_text(css, encoding="utf-8")
    (st / "app.js").write_text(js, encoding="utf-8")
    (tmp_path / "plugins/harness/console/UI_RULES.md").write_text(
        md if md is not None else (ROOT / cu.CONSOLE / "UI_RULES.md").read_text(encoding="utf-8"), encoding="utf-8")
    return tmp_path


def test_cli_exit_codes_and_outputs(tmp_path, capsys):
    root = make_tree(tmp_path, css=".a { padding: 7px; color: #fff; }")
    code = cu.main(["--root", str(root)])
    out = capsys.readouterr().out
    assert code == 1
    assert "theme-post.css:1 R-SPACE-1" in out and "R-TOKEN-1" in out
    assert "검사 못 함" in out and "예외(ui-allow) 0건" in out

    code = cu.main(["--root", str(root), "--rule", "R-SPACE-1", "--summary"])
    out = capsys.readouterr().out
    assert code == 1 and "R-SPACE-1" in out and "theme-post.css:1" not in out

    code = cu.main(["--root", str(root), "--json", "--rule", "R-TOKEN-1"])
    data = json.loads(capsys.readouterr().out)
    assert code == 1 and set(data["summary"]) == {"R-TOKEN-1"} and data["exit"] == 1

    code = cu.main(["--root", str(root), "--files", "nothing-here.css", "--summary"])
    capsys.readouterr()
    assert code == 2  # 위반은 걸러졌지만 검사 못 한 규칙(ui.js 없음)이 남아 통과로 치지 않는다


def test_cli_cannot_read_is_exit_2(tmp_path, capsys):
    code = cu.main(["--root", str(tmp_path)])
    capsys.readouterr()
    assert code == 2


def test_cli_missing_rule_in_md_is_meta2(tmp_path, capsys):
    root = make_tree(tmp_path, md="### R-TOKEN-1 색\n검사: 정적\n")
    code = cu.main(["--root", str(root), "--rule", "R-META-2", "--json"])
    data = json.loads(capsys.readouterr().out)
    assert code == 1 and data["summary"].get("R-META-2", 0) >= 1


# ---------------------------------------------------------------- 저장소 전체
def test_repository_has_no_violations():
    res = cu.run(str(ROOT))
    assert res["errors"] == []
    assert [f"{v.file}:{v.line} {v.rule}" for v in res["violations"][:20]] == []
    assert dict(res["not_checked"]) == {}
