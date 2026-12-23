"""실측 판정: 측정값(measure.js 가 돌려준 dict)을 규칙 ID 별 함수로 판정한다. 브라우저는 여기서 안 쓴다(가짜 측정값으로 시험할 수 있다).

규칙 번호·수치는 plugins/harness/console/UI_RULES.md 와 같다. 판정 함수는 위반 목록을 돌려주고, 한 위반은 V(규칙, 선택자, 값, 설명)이다.
- 'one' 범위 규칙: 화면×테마×폭 하나의 측정값으로 판정한다.
- 'all' 범위 규칙: 같은 테마의 모든 화면(폭 1440)을 모아 판정한다(같은 뜻이 어디서나 같은 모양인가).
단추 변형은 data-ui="button"·data-variant·data-size 속성이 있으면 그것을, 없으면 class·실측 모양으로 가린다.
"""
from __future__ import annotations

import colorsys
import re
from collections import Counter, defaultdict
from typing import Callable, NamedTuple

from .kinds import kind_of
from .spec import BUTTON_HEIGHT_TOL, BUTTON_HEIGHTS, BUTTON_RADIUS

RULES: dict[str, str] = {
    "R-TOKEN-1": "계산된 색이 역할 토큰(--c-*) 값 집합 밖",
    "R-TOKEN-3": "같은 글자의 칩이 화면마다 다른 색",
    "R-SPACE-1": "계산된 여백이 4px 의 배수가 아님",
    "R-TYPE-1": "글자 크기·굵기·줄높이 조합이 정해진 일곱 스타일 밖",
    "R-TYPE-2": "화면 제목(h1)이 하나가 아니거나 제목 단계를 건너뜀, b·p 로 제목 흉내",
    "R-TYPE-3": "글 역할(제목 · 항목 이름 · 본문 · 힌트 · 라벨)과 글자 스타일 · 색이 역할 표와 다름, 문장 속 일부만 굵은 글",
    "R-SHAPE-1": "모서리가 토큰(6/10/14/pill) 밖, 그림자가 세 가지를 넘음",
    "R-LAYOUT-2": "테두리·그림자 표면이 세 겹을 넘음",
    "R-LAYOUT-3": "같은 컴포넌트 class 의 모서리·여백·그림자가 둘 이상",
    "R-LAYOUT-4": "가로 넘침·겹침·화면 폭만큼 늘어난 버튼·한 줄에 한 낱말·입력칸 안 버튼이 테두리를 덮음",
    "R-LAYOUT-5": "본문 폭이 세 값(1296/640/560) 밖(세션형 화면은 목록+본문 합이 1296 이 아님)이거나 본문이 480px 밑",
    "R-LAYOUT-6": "떠 있는 것(말풍선·메뉴·대화상자)이 화면 밖으로 나가거나 버튼을 가림",
    "R-LAYOUT-7": "카드 안 일반 글(칩·아이콘·버튼 안 글 제외) 시작 x 가 카드 안쪽 여백(16 · 20 · 24px)이 아니거나, 같은 줄 카드가 높이를 맞추려 늘어남",
    "R-BTN-1": "버튼 모양이 변형 넷×크기 둘(높이 40/32) 밖, 그룹 안 크기 차이, 그림자가 있으면 위반·모양(선 두께·모서리·그림자)이 하나가 아님",
    "R-BTN-2": "비활성 버튼이 활성과 모양이 다름(선·그림자가 있으면 위반), 색이 하나가 아님, opacity·cursor",
    "R-BTN-3": "버튼 그룹 오른쪽 끝이 영역 내용·위 카드 끝선과 다름, 간격 8px 이 아님, 위 내용과 16px 이 아님, 주요 버튼이 마지막 하나가 아님. 도구 줄(Toolbar)은 왼쪽 정렬 줄바꿈·간격 8·secondary sm 만",
    "R-BTN-4": "텍스트 옆 버튼 배치가 줄 오른쪽 끝·카드 아래 그룹이 아님, 같은 뜻 카드끼리 배치가 다름",
    "R-BTN-5": "밑줄 모양 button, 그룹 안에 버튼과 링크가 섞임",
    "R-BTN-6": "아이콘 버튼 크기·aria-label·title·아이콘 뜻이 표와 어긋남",
    "R-BTN-7": "카드 안 버튼이 카드 바닥에 붙지 않음",
    "R-CHIP-1": "칩 모양이 24px·좌우 8px·pill·12/600 이 아님(Badge 는 R-BADGE-1)",
    "R-BADGE-1": "Badge 모양이 상태 기호 원 18px·개수 pill 높이 16·12/600 이 아님, 같은 기호가 화면마다 다른 색",
    "R-STEPS-1": "단계 표 칸이 64 × 18+28 · 선 1.5 · 모서리 6 이 아님, 칸 배지가 둘 이상이거나 18×18 이 아님, 색 바탕 칸이 둘 이상이거나 일하는 중이 아님, 같은 단 시작선이 어긋남",
    "R-RING-1": "컨텍스트 링이 16×16 · 숫자 사이 4px · 12px · 문턱 색 · 이름 「기억 N%」 이 아님, 링이 있어야 할 화면에 없음, 「기억 N%」 글자가 남음",
    "R-WARN-1": "노랑 띠 바탕 · 선 · 글자 · 모서리가 경고 토큰이 아님, 경고 글자가 --c-warning-fg 가 아님",
    "R-STATE-1": "선택 컨트롤(Option·Segmented·Switch·Radio·RowButton)의 고른 모양이 하나가 아님·고른 것이 안 보임·상태가 aria 로 안 달림·크기(40/32) 미달",
    "R-STATE-2": "Tab 으로 닿는 요소에 포커스 고리가 없음",
    "R-FORM-1": "입력칸 규격(높이 40, 좌우 12, 모서리 10, 14px)이나 이름(label)이 어긋남. 한 줄 .comp 는 높이 48·왼쪽 16·오른쪽 8. 겹친 입력칸은 바깥 상자(field-box)로, 프로젝트 고르기(combo)는 헤더 32·화면 안 40·모서리 10·선과 바탕 있음으로 잼",
    "R-A11Y-1": "글자 대비 4.5:1(큰 글자 3:1)·경계 3:1·누름 크기 24px·div 에 손 모양 커서",
    "R-DIALOG-1": "대화상자 키보드 약속(제목 포커스·Tab 가둠·Esc·포커스 복귀)이나 제목(h2)이 어긋남",
    "R-DIALOG-2": "danger 버튼이 확인 대화상자 밖에 있음",
    "R-SAUCE-1": "Sauce 가 기준선(sauce_baseline.json)보다 나빠짐: 안 보이는 버튼(글자 대비 1.5 미만), 기준선에 없는 R-LAYOUT-4·6 위반",
}

# v5 규칙표(design-skills …/rules.md) 번호라 UI_RULES.md 동기화 대상이 아님
PARTS: dict[str, str] = {
    "V5-E1": "보이는 부품마다 종류(kinds.json)가 배정됨",
    "V5-R3": "단단한 그림자(번짐 0 · 어긋남 있음) 없음",
    "V5-R4": "번지는 그림자는 떠 있는 것(float)에만",
    "V5-R1R2": "선 있는 부품의 선 굵기 1.5px(계산값 1 · 1.5) · 선 색 --bd(고른 것은 --c-selected-line)",
    "V5-R14": "고르기 칸 바탕 --field, 보이는 기본 select 없음",
    "V5-R6R9a": "버튼 높이 40 · 32, 모서리 10, 같은 줄 버튼 같은 높이",
    "V5-R8": "헤더 아이콘 버튼은 종 · 톱니 한 쌍, 40×40, 사이 8px, 테마 버튼 없음",
    "V5-R9": "숫자 원은 부모 안쪽 경계에서 위 · 오른쪽 4px, 높이 16, 10/600, 모드별 색",
    "V5-R9a-tab": "탭 · 걸러 보기 높이 32 · 모서리 10, 선 1.5px --bd 는 바깥 상자에만 · 안쪽 탭은 선 없음(최종 검사 규칙 4)",
    "V3-select": "탭 아닌 고르기 버튼 선 1 · 1.5px(고른 것은 --c-selected-line) · 모서리 10",
    "V3-select-settings": "설정 화면 고르기 버튼(라디오 · 토글 줄 · 테마 카드 · 크기) 선 · 모서리(토글 줄은 main 모양이라 뺌)",
    "F-R7-select": "고른 선택지는 --c-selected-bg 바탕 + --c-selected-line 선(최종 검사 규칙 7, R-STATE-1)",
    "V3-text": "글자 버튼 · 이름표 · 알림 줄은 상자 없음",
    "V5-R5": "보조 버튼 올림은 선만 --text, 누름은 바탕 --surface",
    "V3-cardlink": "누르는 카드 올림 선은 남색",
    "V5-R10R12": "같은 줄 카드 높이 · 제목 크기 · 버튼 아래 선이 같음",
    "V5-R18": "링 표시(.ring) 없음",
    "F-R5": "한 칸에 세로로 놓인 라디오 카드는 모두 같은 폭(2026-11-28 studio 최종 검사 규칙 5)",
    "F-R10": "왼쪽 메뉴 칸 글자는 칸 안에 들어옴: scrollWidth ≤ clientWidth(2026-11-28 studio 최종 검사 규칙 10)",
}

BOX_GAP = 2  # 입력칸 안 버튼과 입력칸 테두리 사이 최소 틈(px): 틈 0 은 버튼이 테두리를 밀고 나온 것처럼 보인다
# 어느 폭에서도 재는 규칙(나머지는 폭 1440 에서만 재서 같은 위반이 세 번 나오지 않게 한다)
EVERY_WIDTH = {"R-LAYOUT-4", "R-LAYOUT-5", "R-LAYOUT-6", "R-LAYOUT-7", "R-BTN-3", "R-SAUCE-1", "R-STEPS-1", "R-RING-1", "R-WARN-1"}
# Sauce 에는 이 규칙만 적용한다(UI_RULES.md 적용 범위)
SAUCE_RULES = {"R-LAYOUT-4", "R-LAYOUT-6", "R-SAUCE-1"}

# Sauce 는 '기준선보다 늘지 않음'(UI_RULES.md R-SAUCE-1): 이 규칙들의 위반을 작업 전 코드의 측정값(sauce_baseline.json)과 견준다
BASELINE_RULES = {"R-LAYOUT-4", "R-LAYOUT-6", "R-SAUCE-1"}

# 한 아이콘 = 한 뜻(R-BTN-6). 라벨에 들어 있는 말 -> 써야 할 아이콘.
ICON_MEANINGS: dict[str, tuple[str, ...]] = {"bell": ("알림",), "menu": ("메뉴",), "close": ("닫기", "닫"), "back": ("뒤로",)}
ICON_PATHS: dict[str, str] = {}  # 아이콘 path d -> 이름. check.py 가 static/*.js 의 아이콘 표를 읽어 채운다.

TYPE_STYLES = [(22, 700, 1.3), (16, 700, 1.4), (16, 600, 1.4), (14, 600, 1.4), (14, 400, 1.6), (12, 400, 1.5), (12, 600, 1.3), (13, 400, 1.5)]  # v5 R11: 카드 제목은 16 / 600 / 1.4
BODY_WIDTHS = {"1296px", "640px", "560px"}


class V(NamedTuple):
    rule: str
    sel: str
    value: str
    desc: str


class Hit(NamedTuple):
    theme: str
    width: int
    screen: str
    rule: str
    sel: str
    value: str
    desc: str


# ---------------------------------------------------------------- Sauce 기준선 요소 키
def _tags(sel: str) -> str:
    """선택자에서 요소 태그만(class 가 늘고 줄어도 같은 요소로 본다). 'a X b'(겹침)는 둘 다, 'p > t.c1.c2' 는 마지막 요소."""
    out = []
    for part in (sel or "").split(" X "):
        last = part.split(" > ")[-1].strip()
        m = re.match(r"[A-Za-z][A-Za-z0-9]*", last)
        out.append(m.group(0).lower() if m else "?")
    return "+".join(out)


def elem_key(rule: str, sel: str, value: str, desc: str) -> str:
    """위반 하나를 가리키는 키: 요소 역할(태그) | 위반 종류 | 요소 글. class 이름·크기·좌표는 쓰지 않아 ui-btn 같은 class 가 붙어도 같은 키다."""
    quoted = re.findall(r"'([^']*)'", desc or "")
    texts = " / ".join(re.sub(r"\s+", " ", q).strip() for q in quoted)
    head = re.sub(r"\([^)]*\)", "", (desc or "").split("'")[0]).strip(" :")
    if rule == "R-LAYOUT-6":
        kind = "버튼을 가림" if "가림" in (value or "") else (value or "").strip()  # 가로 화면 밖 / 세로 화면 밖 / 버튼을 가림
    elif rule == "R-SAUCE-1":
        kind = "안 보이는 버튼 글자"
    else:
        kind = head
    return f"{_tags(sel)}|{kind}|{texts}"


# ---------------------------------------------------------------- 도우미
def _rgb(s: str):
    m = re.match(r"rgba?\(([^)]+)\)", s or "")
    if not m:
        return None
    p = [float(x) for x in re.split(r"[ ,/]+", m.group(1).strip()) if x]
    return (p + [1.0])[:4] if len(p) == 3 else p[:4]


def _is_red(s: str) -> bool:
    c = _rgb(s)
    if not c or c[3] < 0.5:
        return False
    h, l, sat = colorsys.rgb_to_hls(c[0] / 255, c[1] / 255, c[2] / 255)
    return sat > 0.35 and 0.05 < l < 0.9 and (h * 360 < 15 or h * 360 >= 345)


def _px(s, default=0.0) -> float:
    try:
        return float(str(s).replace("px", ""))
    except ValueError:
        return default


def _pads(pad: str) -> list[float]:
    p = [_px(x) for x in (pad or "").split()]
    # CSS 줄임 표기: 1값 = 넷 다, 2값 = 위아래 / 좌우, 3값 = 위 / 좌우 / 아래, 4값 = 위 오른쪽 아래 왼쪽
    if len(p) == 1:
        return p * 4
    if len(p) == 2:
        return [p[0], p[1], p[0], p[1]]
    if len(p) == 3:
        return [p[0], p[1], p[2], p[1]]
    return (p + [0, 0, 0, 0])[:4]


def _rows(m) -> list[dict]:
    return (m.get("buttons") or {}).get("rows") or []


SEL_UI = ("option", "segment", "switch", "radio", "row-button")


def _selctl(r) -> bool:
    """선택 컨트롤(data-ui=option·segmented·switch·radio·row-button 또는 그 안의 칸). 버튼 규칙이 아니라 R-STATE-1 로 본다."""
    return (r.get("selUi") or r.get("dataUi")) in SEL_UI or r.get("dataUi") == "segmented"


def _bubble(r) -> bool:
    """알림 말풍선(쪼갠 버튼)의 열기·닫기 부분(data-ui=bubble-main·bubble-close). 버튼 규칙(R-BTN-1·3·4·6)이 아니라 말풍선 규격으로 본다."""
    return (r.get("dataUi") or "") in ("bubble-main", "bubble-close")


def _is_tab_like(r) -> bool:
    return bool(re.search(r"tab|seg|kind|radio|swrow|(^|\s)row(\s|$)|nb-x|fold-btn", r.get("cls", "")))


def _kind(r):
    return kind_of(r.get("tag") or "", r.get("cls") or "", r.get("kpath") or "")


def _text_btn(r) -> bool:
    return _kind(r) == "text" and bool(r.get("noBox"))


def _combo(r) -> bool:
    return _kind(r) == "combo"


def _action(r, header_ok=True) -> bool:
    """모양·그룹 판정 대상인 동작 버튼(아이콘·카드형·분할 탭 제외)."""
    # v5 R14: 고르기 칸(콤보박스)은 버튼이 아니라 부품 종류 검사(kinds.json)의 combo 종류로 잰다
    # v3 종류 표 · v5 R9a: 글자 버튼(상자 없음)은 상자 버튼 규칙(R-BTN-1~4)에서 뺀다
    if _selctl(r) or _bubble(r) or r.get("iconOnly") or r.get("card") or r.get("pattern") == "segmented-fill" or _is_tab_like(r) or _combo(r) or _text_btn(r):
        return False
    return header_ok or r.get("region") not in ("header", "nav")


def variant(r) -> str:
    """data-variant 가 있으면 그것(비활성이어도 변형은 그대로). 없으면 class·실측 모양으로 짐작한다. 비활성은 색이 하나라 채움으로 읽지 않는다."""
    if r.get("variant"):
        return r["variant"]
    st = r["st"]
    if r.get("disabled"):
        return "primary" if r.get("classPrimary") else "secondary"
    if r.get("filled") and _is_red(st["bg"]):
        return "danger"
    if r.get("filled") or "gradient" in (st.get("bgimg") or ""):
        return "primary"
    return "secondary"


MAIN_VARIANTS = ("primary", "success", "danger")


def _shadow_geom(sh: str) -> str:
    """box-shadow 계산값에서 색을 떼고 모양만(그림자 색은 변형·비활성마다 다르다)."""
    return re.sub(r"rgba?\([^)]*\)", "", sh or "").strip() or "none"


def size_of(r) -> str:
    if r.get("dsize"):
        return r["dsize"]
    h = r["st"]["h"]
    md, sm = BUTTON_HEIGHTS
    return "md" if abs(h - md) < BUTTON_HEIGHT_TOL else "sm" if abs(h - sm) < BUTTON_HEIGHT_TOL else "?"


def _sel(r) -> str:
    return r["sel"]


def _groups(m, pred=_action) -> list[list[dict]]:
    g: dict = defaultdict(list)
    for r in _rows(m):
        if pred(r):
            g[r["group"]].append(r)
    return [sorted(v, key=lambda x: x["rect"][0]) for v in g.values()]


def _label(g) -> str:
    return " / ".join((x["text"] or x["label"] or "?")[:10] for x in g)


# ---------------------------------------------------------------- 버튼
def r_btn_1(m) -> list[V]:
    out = []
    for b in (m.get("extra") or {}).get("bubbles") or []:  # 알림 말풍선(쪼갠 버튼): 높이 40(버튼 md 와 같게), 열기·닫기 두 부분이 겹치지 않음, 닫기 쪽에 구분선
        bad = []
        if abs(b["h"] - BUTTON_HEIGHTS[0]) > BUTTON_HEIGHT_TOL:
            bad.append(f"말풍선 높이 {b['h']:g} ({BUTTON_HEIGHTS[0]})")
        if b.get("overlap", 0) > 0.5:
            bad.append(f"열기·닫기 두 부분이 {b['overlap']:g}px 겹침")
        if b.get("closeTop") is not None and abs(b["closeH"] - b["h"] + 2 * b["bw"]) > 1:
            bad.append(f"닫기 부분 높이 {b['closeH']:g} 가 말풍선 안쪽 높이와 다름")
        # v3 종류 표: 알림 줄 · 글자 버튼은 선 0. v5 R9a 글자 버튼(닫기)에 선이 있으면 위반
        if b.get("closeBorder", 0) > 0:
            bad.append(f"닫기 부분에 선 {b['closeBorder']}px (v3: 알림 줄 · 글자 버튼은 선 0)")
        if b.get("btnLike"):
            bad.append("열기·닫기 부분에 버튼(.ui-btn) 테두리·그림자가 따로 있음")
        for x in bad:
            out.append(V("R-BTN-1", b["sel"], x, f"알림 말풍선: {x}"))
    for r in _rows(m):
        if not _action(r) or r.get("linklike") and not r.get("variant"):
            continue
        st, v, sz = r["st"], variant(r), size_of(r)
        pl = _pads(st["pad"])
        fs, fw = _px(st["fs"]), int(st["fw"] or 400)
        bad = []
        if sz == "?":
            bad.append(f"높이 {st['h']} (40/32 밖)")
        else:
            want_pad, want_fs = (16, 14) if sz == "md" else (12, 13)  # v5 R6: sm 글자 13 (UI_RULES R-BTN-1 표 186줄)
            if abs(pl[3] - want_pad) > 0.6 or abs(pl[1] - want_pad) > 0.6:
                bad.append(f"좌우 여백 {pl[3]:g}/{pl[1]:g} ({sz} 은 {want_pad})")
            if fs != want_fs or fw != 600:
                bad.append(f"글자 {fs:g}/{fw} ({sz} 은 {want_fs}/600)")
        if _px(st["radius"]) != BUTTON_RADIUS:
            bad.append(f"모서리 {st['radius']} ({BUTTON_RADIUS})")
        # v5 R3: 단단한 그림자 0. 버튼에는 그림자가 없어야 한다(UI_RULES R-BTN-1 188줄)
        if st["shadow"] != "none":
            bad.append(f"그림자 있음 {st['shadow'][:40]} (v5 R3: 버튼 그림자 없음)")
        if v == "ghost":
            bad.append("ghost 변형은 없음(secondary 로)")
        for b in bad:
            out.append(V("R-BTN-1", _sel(r), b, f"버튼 '{(r['text'] or r['label'])[:14]}' 변형={v}: {b}"))
    for g in _groups(m, lambda r: _action(r) and not r.get("linklike")):
        if len(g) < 2:
            continue
        hs = [x["st"]["h"] for x in g]
        fs = [_px(x["st"]["fs"]) for x in g]
        rd = {x["st"]["radius"] for x in g}
        diff = []
        if max(hs) - min(hs) > 0.6:
            diff.append("높이 " + "/".join(f"{h:g}" for h in hs))
        if max(fs) != min(fs):
            diff.append("글자 " + "/".join(f"{h:g}" for h in fs))
        if len(rd) > 1:
            diff.append("모서리 " + "/".join(sorted(rd)))
        if diff:
            out.append(V("R-BTN-1", _sel(g[0]), "; ".join(diff), f"같은 그룹 안 크기 차이(0px 이어야 함): {_label(g)}"))
    return out


def r_btn_2(m) -> list[V]:
    """비활성 모양: 그림자·opacity·cursor 규칙은 이 측정값 하나로, 화면 사이 한 모양인지는 all 범위(x_btn_2)에서."""
    out = []
    for r in _rows(m):
        if not _action(r):
            continue
        d = _disabled_shape(r)
        if not d:
            continue
        bad = []
        st = r["st"]
        # v5 R3: 비활성도 그림자 없음(UI_RULES R-BTN-2 193줄)
        if d["shadow"] != "none":
            bad.append("비활성에 그림자 있음(v5 R3)")
        if r.get("stDis") and d["shadow"] != "none" and _shadow_geom(d["shadow"]) != _shadow_geom(st["shadow"]):
            bad.append("비활성 그림자 모양이 활성과 다름")
        if r.get("stDis") and (d["bw"] != st["bw"] or d.get("radius", st["radius"]) != st["radius"]):
            bad.append(f"비활성 선 두께·모서리가 활성과 다름({d['bw']} vs {st['bw']})")
        if d["op"] != "1":
            bad.append(f"opacity {d['op']} 로 비활성 표현")
        if d["cursor"] != "not-allowed":
            bad.append(f"cursor {d['cursor']} (not-allowed)")
        if d["bgimg"]:
            bad.append("비활성에 그라데이션")
        for b in bad:
            out.append(V("R-BTN-2", _sel(r), b, f"비활성 '{(r['text'] or r['label'])[:14]}': {b}"))
    return out


def _disabled_shape(r):
    if r.get("stDis"):
        return r["stDis"]
    if r.get("disabled"):
        s = r["st"]
        return {"bg": s["bg"], "bgimg": s["bgimg"], "bc": s["bc"], "bw": s["bw"], "radius": s["radius"], "color": s["color"], "op": s["op"], "shadow": s["shadow"], "cursor": s["cursor"], "td": s["td"]}
    return None


TOOLBAR_LEFT_BAD = ("flex-end", "end", "right", "center", "space-between", "space-around", "space-evenly")


def r_btn_3(m) -> list[V]:
    out = []
    for tb in (m.get("extra") or {}).get("toolbars") or []:
        bad = []
        if tb.get("inPanel"):
            # 2026-11-30 사용자 결정: 오른쪽 탭 패널 안은 같은 폭 2열 격자. 버튼이 칸을 채우고 높이 32
            if tb["display"] != "grid" or tb.get("cols") != 2:
                bad.append(f"패널 안 도구 줄이 같은 폭 2열 격자가 아님({tb['display']} {tb.get('cols')}열)")
            if tb["n"] > 1 and abs(tb["cg"] - 8) > 0.6:
                bad.append(f"가로 간격 {tb['cg']:g}px (8)")
            ws = [w for w in tb.get("widths") or [] if w > 0]
            if ws and max(ws) - min(ws) > 1.5:
                bad.append(f"버튼 폭이 같지 않음({min(ws):g}~{max(ws):g})")
            hs = [h for h in tb.get("heights") or [] if h > 0]
            if hs and any(abs(h - 32) > 0.6 for h in hs):
                bad.append(f"버튼 높이 {hs} (32)")
        else:
            if tb["display"] not in ("flex", "inline-flex") or tb["dir"] not in ("row", "row-reverse") or tb["wrap"] != "wrap":
                bad.append(f"줄바꿈 가로 줄이 아님({tb['display']} {tb['dir']} {tb['wrap']})")
            if tb["jc"] in TOOLBAR_LEFT_BAD or tb["leftOff"] > 1.5:
                bad.append(f"왼쪽 정렬이 아님({tb['jc']}, 왼쪽 끝에서 {tb['leftOff']:g}px)")
            if tb["n"] > 1 and abs(tb["cg"] - 8) > 0.6:
                bad.append(f"가로 간격 {tb['cg']:g}px (8)")
            if tb["multi"] and abs(tb["rg"] - 8) > 0.6:
                bad.append(f"세로 간격 {tb['rg']:g}px (8)")
        if bad:
            out.append(V("R-BTN-3", tb["sel"], "; ".join(bad), "도구 줄(Toolbar)"))
    for r in _rows(m):
        if r.get("inToolbar") and not _selctl(r):
            v, sz = variant(r), size_of(r)
            if v != "secondary" or sz != "sm":
                out.append(V("R-BTN-3", _sel(r), f"{v} {sz}", f"도구 줄 안 버튼은 secondary sm 만('{(r['text'] or r['label'])[:14]}')"))
    for g in _groups(m, lambda r: _action(r, header_ok=False) and not r.get("inToolbar")):
        if len(g) < 2:
            continue
        r0, rl = g[0], g[-1]
        bad = []
        if rl["align"] in ("spread", "fill-group", "fill") or any(x["stretched"] or x["grown"] for x in g):
            bad.append(f"양 끝으로 벌리거나 늘림({rl['align']})")
        else:
            if rl["rg"] > 2.5:
                bad.append(f"오른쪽 끝에서 {rl['rg']}px 떨어짐")
        if r0["gap"] is not None and abs(r0["gap"] - 8) > 1:
            bad.append(f"간격 {r0['gap']:g}px (8)")
        vs = [variant(x) for x in g]
        mains = [i for i, v in enumerate(vs) if v in MAIN_VARIANTS]
        if len(mains) > 1:
            bad.append("주요 버튼(primary·success·danger)이 둘 이상")
        elif mains and mains[0] != len(g) - 1:
            bad.append("주요 버튼이 맨 오른쪽이 아님")
        # 오른쪽 끝 = 영역 내용 오른쪽 끝(카드 안이면 카드 안쪽 끝, 카드 밖이면 바로 위 카드의 오른쪽 끝선)
        cr, pad = rl.get("cardRect"), rl.get("cardPad")
        if cr and pad and pad[2] >= 8 and abs(cr[2] - pad[2]) > 2.5:
            bad.append(f"오른쪽 끝이 카드 안쪽 끝과 {abs(cr[2] - pad[2]):g}px 다름")
        ab = rl.get("above")
        if (not cr or not pad or pad[2] < 8) and ab and rl.get("groupUi") == "button-group":
            gr = rl["rect"][0] + rl["rect"][2]
            # 위 이웃의 border-box 오른쪽 끝이나 안쪽 여백을 뺀 내용 끝 어느 쪽에든 맞으면 같은 영역 끝에 맞춘 것이다
            d = min(abs(ab["right"] - gr), abs(ab.get("rightIn", ab["right"]) - gr))
            if d > 2.5 and ab.get("w", 0) > 120:
                bad.append(f"오른쪽 끝이 위 내용 끝선과 {d:g}px 다름")
        if ab and rl.get("groupUi") == "button-group" and abs(ab["gap"] - 16) > 2:
            bad.append(f"위 내용과 간격 {ab['gap']:g}px (16)")
        if bad:
            out.append(V("R-BTN-3", _sel(r0), "; ".join(bad), f"버튼 그룹 '{_label(g)}'"))
    return out


_CHIPS = [("막힘", r"막혔어요|✕ 막힘"), ("확인 못 함", r"확인하지 못했어요"), ("승인 확인 필요", r"확인 필요|되돌릴 수 없"),
          ("승인 요청", r"승인 요청"), ("질문", r"^질문|질문 ·|이 앱은 얼마나|누가 언제"), ("답 기다림", r"답을 기다려요"), ("머지됨", r"합쳐졌어요|머지"), ("기록 제안", r"기록해 둘까")]


def _place(g) -> str | None:
    r0, rl = g[0], g[-1]
    cr0, crl, pad = r0.get("cardRect"), rl.get("cardRect"), r0.get("cardPad")
    if not cr0 or not crl or not pad:
        return None
    padL, padT, padR = pad
    title = cr0[1] <= padT + 60 and r0["pattern"] in ("row-end", "inline-after-text", "after-text-far")
    # 묶음을 감싼 칸(P)의 안쪽 여백도 카드 안쪽 여백으로 친다(대화 칸 맨 아래 묶음처럼 칸이 따로 여백을 가진 경우)
    left, right = cr0[0] <= padL + (r0.get("padL") or 0) + 4, crl[2] <= padR + (rl.get("padR") or 0) + 4
    h = "양끝" if left and right and len(g) > 1 else "왼쪽" if left else "오른쪽" if right else "가운데"
    return ("제목줄 " if title else "본문 아래 ") + h


def _meaning(g) -> list[str]:
    r0 = g[0]
    txt, c = r0.get("cardText", ""), r0.get("cardSel", "")
    keys = []
    for name, rx in _CHIPS:
        if re.search(rx, txt):
            keys.append("칩 " + name)
            break
    for token, name in (("nb-bubble", "알림 항목"), ("prcard", "PR 카드"), (".bad", "막힘·승인 카드"), (".ask", "제안·내 차례 카드"), (".call", "제안·내 차례 카드"),
                        (".nextstep", "다음 일 카드"), (".nextflow", "다음 일 카드"), (".contbox", "다음 일 카드"), (".banner", "배너")):
        if token in c:
            keys.append("카드 " + name)
            break
    return keys


OK_PLACES = {"제목줄 오른쪽", "본문 아래 오른쪽"}


def r_btn_4(m) -> list[V]:
    out = []
    for g in _groups(m, lambda r: _action(r, header_ok=False)):
        p = _place(g)
        r0 = g[0]
        if p is not None:
            if p not in OK_PLACES:
                out.append(V("R-BTN-4", _sel(r0), p, f"카드 안 버튼 '{_label(g)}' 배치 {p} (줄 오른쪽 끝 또는 카드 아래 오른쪽 그룹만)"))
        elif r0["pattern"] in ("inline-after-text", "after-text-far", "before-text", "before-text-group"):
            out.append(V("R-BTN-4", _sel(r0), r0["pattern"], f"글 옆 버튼 '{_label(g)}' 이 줄 오른쪽 끝이 아님({r0['pattern']})"))
    return out


def x_btn_4(ms) -> list[Hit]:
    """같은 뜻 카드끼리 같은 배치(화면을 가로질러). 같은 테마의 폭 1440 측정값을 모아 본다."""
    out = []
    by_theme = defaultdict(list)
    for theme, width, screen, m in ms:
        by_theme[theme].append((width, screen, m))
    for theme, items in by_theme.items():
        seen: dict = defaultdict(lambda: defaultdict(list))
        for width, screen, m in items:
            for g in _groups(m, lambda r: _action(r, header_ok=False)):
                p = _place(g)
                if p is None:
                    continue
                for key in _meaning(g):
                    seen[key][p].append((screen, width, g))
        for key, places in seen.items():
            if len(places) < 2:
                continue
            summary = " vs ".join(f"{p}({len(v)}곳: " + ", ".join(sorted({s for s, _, _ in v})[:4]) + ")" for p, v in sorted(places.items()))
            done = set()
            for p, v in places.items():
                for screen, width, g in v:
                    if (screen, p) in done:
                        continue
                    done.add((screen, p))
                    out.append(Hit(theme, width, screen, "R-BTN-4", _sel(g[0]), f"{key} · {p}", f"같은 뜻 '{key}' 카드인데 버튼 배치가 다름 '{_label(g)}': {summary}"))
    return out


def r_btn_5(m) -> list[V]:
    out = []
    by_group = defaultdict(list)
    for r in _rows(m):
        by_group[r["group"]].append(r)
    for gid, g in by_group.items():
        for r in g:
            if _selctl(r) or _bubble(r) or r.get("iconOnly") or r.get("region") in ("header", "nav") or r.get("pattern") == "segmented-fill":
                continue
            if r.get("linklike") and r["tag"] == "button":
                peers = [x for x in g if x is not r and not x.get("linklike") and not x.get("iconOnly")]
                if peers:
                    out.append(V("R-BTN-5", _sel(r), "밑줄 button 이 그룹에 섞임", f"'{r['text'][:12]}' 는 밑줄 모양 button 인데 같은 줄에 버튼 {', '.join(x['text'][:10] for x in peers)} 이 있음"))
                else:
                    out.append(V("R-BTN-5", _sel(r), "밑줄 모양 button", f"'{r['text'][:12]}' button 이 링크처럼 보임(덜 중요하면 secondary)"))
        links = {tuple(x.get("peerLinks") or ()) for x in g if x.get("peerLinks")}
        if links and any(not x.get("iconOnly") and not x.get("linklike") for x in g):
            out.append(V("R-BTN-5", _sel(g[0]), "그룹 안 링크", f"버튼 '{_label(g)}' 옆에 링크 {sorted({l for t in links for l in t})}"))
    return out


def _icon_name(r) -> str:
    if r.get("iconAttr"):
        return r["iconAttr"]
    d = (r.get("svgD") or "").split("#")[0].split("|")[0]
    return ICON_PATHS.get(d, "?" if d else "")


def r_btn_6(m) -> list[V]:
    out = []
    for r in _rows(m):
        if not r.get("iconOnly"):
            continue
        w, h = r["rect"][2], r["rect"][3]
        nm = (r.get("label") or r.get("title") or r.get("text") or "(라벨 없음)")[:16]
        if not (abs(w - h) <= 1 and (abs(w - 32) <= 1 or abs(w - 40) <= 1)):
            out.append(V("R-BTN-6", _sel(r), f"{w}x{h}", f"아이콘 버튼 '{nm}' 크기가 32/40 정사각이 아님"))
        if not r.get("label"):
            out.append(V("R-BTN-6", _sel(r), "aria-label 없음", f"아이콘 버튼 '{nm}'"))
        if not r.get("title"):
            out.append(V("R-BTN-6", _sel(r), "title 없음", f"아이콘 버튼 '{nm}'"))
        icon = _icon_name(r)
        text = (r.get("label") or "") + (r.get("title") or "")
        if icon in ICON_MEANINGS and not any(k in text for k in ICON_MEANINGS[icon]):
            out.append(V("R-BTN-6", _sel(r), f"아이콘 {icon}", f"'{nm}' 버튼이 {icon} 아이콘을 씀(아이콘 뜻 표: {icon} = {'/'.join(ICON_MEANINGS[icon])})"))
        for icon_want, words in ICON_MEANINGS.items():
            if icon and icon != "?" and icon != icon_want and any(k in text for k in words[:1]):
                out.append(V("R-BTN-6", _sel(r), f"아이콘 {icon}", f"'{nm}' 버튼이 {icon} 아이콘을 씀(아이콘 뜻 표: {words[0]} = {icon_want})"))
    return out


def r_dialog_2(m) -> list[V]:
    out = []
    for r in _rows(m):
        if _action(r) and variant(r) == "danger" and r.get("region") not in ("dialog", "confirm"):
            out.append(V("R-DIALOG-2", _sel(r), "danger 버튼이 대화상자 밖", f"'{r['text'][:14]}' danger 채움 버튼은 확인 단계(대화상자) 안에서만"))
    return out


# ---------------------------------------------------------------- 칩
def r_chip_1(m) -> list[V]:
    out = []
    for c in (m.get("visual") or {}).get("chip") or []:
        pad = _pads(c["padding"] if " " in c["padding"] else c["padding"] + " " + c["padding"] + " " + c["padding"] + " " + c["padding"]) if c["padding"] else [0, 0, 0, 0]
        radius = _px(c["radius"].split("/")[0].replace("px", ""))
        bad = []
        if abs(c["h"] - 24) > 0.6:
            bad.append(f"높이 {c['h']:g} (24)")
        if abs(pad[1] - 8) > 0.6 or abs(pad[3] - 8) > 0.6:
            bad.append(f"좌우 여백 {pad[3]:g}/{pad[1]:g} (8)")
        if radius * 2 < c["h"] - 1:
            bad.append(f"모서리 {c['radius']} (pill)")
        if c["fs"] != 12 or int(c["fw"] or 400) != 600:
            bad.append(f"글자 {c['fs']:g}/{c['fw']} (12/600)")
        for b in bad:
            out.append(V("R-CHIP-1", c["sel"], b, f"칩 '{c['sample'][:14]}'({c['how']}): {b}"))
    return out


def r_badge_1(m) -> list[V]:
    """Badge: 상태 기호는 원 18px 하나, 개수는 높이 16 pill, 글자는 label(12/600) 고정."""
    out = []
    for b in (m.get("visual") or {}).get("badge") or []:
        bad = []
        pill = b["radius"] * 2 >= b["h"] - 1
        if b["kind"] == "dot":
            if abs(b["w"] - b["h"]) > 0.6 or not (8 <= b["w"] <= 16):
                bad.append(f"점 배지는 8~16 중 하나의 원 {b['w']:g}x{b['h']:g}")
            elif not pill:
                bad.append(f"점 배지는 원 모서리 {b['radius']:g}")
            for x in bad:
                out.append(V("R-BADGE-1", b["sel"], x, f"Badge 점({b['kind']}): {x}"))
            continue
        if b["kind"] == "status":
            if abs(b["w"] - 18) > 0.6 or abs(b["h"] - 18) > 0.6:
                bad.append(f"상태 기호는 18x18 원 {b['w']:g}x{b['h']:g}")
            elif not pill:
                bad.append(f"상태 기호는 원 모서리 {b['radius']:g}")
        else:
            if abs(b["h"] - 16) > 0.6:
                bad.append(f"개수 배지 높이 {b['h']:g} (16)")
            if not pill:
                bad.append(f"개수 배지 모서리 {b['radius']:g} (pill)")
        if b.get("drawn"):
            pass  # 안에 도형(::before/::after)으로 기호를 그린 글자 없는 상태 기호: 글자 규칙은 보지 않는다
        elif b["fs"] != 12 or int(b["fw"] or 400) != 600:
            bad.append(f"글자 {b['fs']:g}/{b['fw']} (12/600 고정)")
        for x in bad:
            out.append(V("R-BADGE-1", b["sel"], x, f"Badge '{b['text']}'({b['kind']}): {x}"))
    return out


def x_badge_1(ms) -> list[Hit]:
    """같은 기호 = 같은 색(테마 안에서). 색이 다르면 기호도 달라야 한다."""
    out = []
    by_theme = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for theme, width, screen, m in ms:
        for b in (m.get("visual") or {}).get("badge") or []:
            if b["kind"] == "status" and b["text"]:
                by_theme[theme][b["text"]][(b["color"], b["bg"])].append((screen, width, b))
    for theme, syms in by_theme.items():
        for t, combos in syms.items():
            if len(combos) > 1:
                summary = " vs ".join(f"글자 {k[0]} 바탕 {k[1]} ({len(v)}곳: {', '.join(sorted({s for s, _, _ in v})[:3])})" for k, v in combos.items())
                for k, v in combos.items():
                    screen, width, b = v[0]
                    out.append(Hit(theme, width, screen, "R-BADGE-1", b["sel"], f"{k[0]}/{k[1]}", f"같은 기호 '{t}' 의 색이 다름(같은 기호 = 같은 색): {summary}"))
    return out


# ---------------------------------------------------------------- 단계 표·컨텍스트 링·노랑 띠(studio 디자인 3)
RING_SCREENS = {"G-11", "X-post-rich", "X-post-calm", "X-post-mem", "X-post-pipeline-ring"}  # X-pipeline 은 카드가 없는 화면이라 링 자리가 없다. 세션 점검 컨텍스트 탭(X-post-insp-ctx)은 링 대신 막대다(C-CTX-4, 2026-12-01)
# 문턱 class -> (찬 고리 토큰, 숫자 색 토큰, 숫자 굵기)
RING_LEVELS = {"": ("--c-primary-fill", "--c-text-muted", 400), "warn": ("--c-warning-line", "--c-warning-fg", 600), "hot": ("--c-danger-line", "--c-danger-fg", 600)}


def _tok(toks: dict, name: str):
    v = (toks or {}).get(name)
    return v.strip() if isinstance(v, str) and v.strip() else None


def _same_color(a: str, b: str) -> bool:
    """측정 색(fmtc: 소문자 #rrggbb, 반투명이면 /알파)과 토큰 값(대문자 #RRGGBB)을 견준다. 끝 1 알파는 무시한다."""
    def key(c):
        c = (c or "").strip().lower()
        if c.endswith("/1"):
            c = c[:-2]
        m = re.fullmatch(r"#([0-9a-f]{6})", c)
        if m:
            h = m.group(1)
            return ("rgb", int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
        v = _rgb(c)
        return ("rgb", round(v[0]), round(v[1]), round(v[2])) if v and v[3] >= 0.999 else ("raw", c)
    return key(a) == key(b)


def r_steps_1(m) -> list[V]:
    """단계 표는 한 모양(R-STEPS-1): 칸 64 × 18+28, 선 1.5 · 모서리 6, 칸 배지 ≤ 1(18×18), 색 바탕 칸 ≤ 1(일하는 중), 같은 단 시작선."""
    out: list[V] = []
    groups = defaultdict(list)
    for t in (m.get("visual") or {}).get("steps") or []:
        bad = []
        if abs(t["radius"] - 6) > 0.6:
            bad.append(f"모서리 {t['radius']:g} (6)")
        if t["borderW"] not in (1.0, 1.5):  # 이 크롬은 1.5px 선을 계산값 1px 로 돌려준다(parts_rules.py V5-R1R2 와 같은 기준)
            bad.append(f"바깥 선 {t['borderW']:g} (1.5)")
        for c in t.get("cells") or []:
            if abs(c["w"] - 64) > 0.6:
                bad.append(f"칸 폭 {c['w']:g} (64)")
            if abs(c["headH"] - 18) > 0.6:
                bad.append(f"머리 높이 {c['headH']:g} (18)")
            if abs(c["bodyH"] - 28) > 0.6:
                bad.append(f"몸 높이 {c['bodyH']:g} (28)")
            if c["badges"] > 1:
                bad.append(f"칸 배지 {c['badges']}개 (1 이하)")
            elif c["badges"] == 1 and (abs(c["bw"] - 18) > 0.6 or abs(c["bh"] - 18) > 0.6):
                bad.append(f"칸 배지 {c['bw']:g}x{c['bh']:g} (18x18)")
        table_bg = (t.get("tableBg") or "none").lower()
        colored = [c for c in t.get("cells") or [] if c["bg"] != "none" and c["bg"].lower() != table_bg]
        if len(colored) > 1:
            bad.append(f"색 바탕 칸 {len(colored)}개 (1 이하)")
        elif colored and not colored[0]["run"]:
            bad.append("색 바탕 칸의 아이콘은 일하는 중이어야 함")
        for x in bad:
            out.append(V("R-STEPS-1", t["sel"], x, f"단계 표 '{t['sel']}': {x}"))
        groups[t.get("colKey") or ""].append(t)
    for ts in groups.values():
        lefts = [x["left"] for x in ts]
        if len(ts) > 1 and max(lefts) - min(lefts) > 1:
            out.append(V("R-STEPS-1", ts[0]["sel"], f"시작선 차이 {max(lefts) - min(lefts):g}px", f"같은 단 단계 표 {len(ts)}개의 시작선이 어긋남(같은 단 줄은 시작선이 같아야 함)"))
    for r in (m.get("visual") or {}).get("mine") or []:
        bad = []
        try:
            col1 = float(str(r.get("col1") or "").removesuffix("px"))
        except ValueError:
            col1 = None
        if col1 is None or abs(col1 - 28) > 0.6:
            bad.append(f"아바타 열 {r.get('col1') or '?'} (28px)")
        if r.get("avKind") and abs(r["avW"] - 28) > 0.6:
            bad.append(f"아바타 폭 {r['avW']:g} (28)")
        if r.get("avKind") == "pic" and abs(r["avH"] - 34) > 0.6:
            bad.append(f"사람 그림 높이 {r['avH']:g} (34)")
        if r.get("t3"):
            if abs(r["t3H"] - 16) > 0.6:
                bad.append(f"셋째 줄 높이 {r['t3H']:g} (16)")
            if r.get("t3Over"):
                bad.append("셋째 줄이 넘침")
            if r.get("t3Chips"):
                bad.append(f"셋째 줄 칩 {r['t3Chips']}개 (PR 은 글자)")
        for x in bad:
            out.append(V("R-STEPS-1", r["sel"], x, f"세션 목록 줄 '{r['sel']}': {x}"))
    return out


MINE_PR_SCREENS = {"X-post-mine-pr"}


def x_steps_1(ms) -> list[Hit]:
    """「세션 목록」 PR 이 있는 화면에는 사람 그림과 PR 글자가 있는 줄이 재져야 한다(R-STEPS-1 판정이 빈 모집단으로 통과하지 않게)."""
    out = []
    for theme, width, screen, m in ms:
        if theme not in ("post-light", "post-dark") or screen not in MINE_PR_SCREENS:
            continue
        rows = (m.get("visual") or {}).get("mine") or []
        if not [r for r in rows if r.get("avKind") == "pic" and r.get("t3Pr")]:
            out.append(Hit(theme, width, screen, "R-STEPS-1", "ul.po-mine", f"잰 줄 {len(rows)}개", "사람 그림과 셋째 줄 PR 글자가 함께 있는 「세션 목록」 줄이 0개(아바타 · 셋째 줄 판정이 잰 것이 없음)"))
    return out


def r_ring_1(m) -> list[V]:
    """컨텍스트 사용량은 링 + 숫자(R-RING-1): 링 16×16, 사이 4px, 숫자 12px, 문턱 색, 이름 「기억 N%」."""
    out: list[V] = []
    vis = m.get("visual") or {}
    toks = vis.get("tokens") or {}

    def token(name, sel_):
        v = _tok(toks, name)
        if v is None:
            out.append(V("R-RING-1", sel_, name, f"{name} 토큰 값을 읽지 못해 색을 견주지 못함(검사 못 함)"))
        return v

    for g in vis.get("ring") or []:
        sel_ = g["sel"]
        cls = (g.get("cls") or "").split()
        level = "hot" if "hot" in cls else ("warn" if "warn" in cls else "")
        svg, num = g.get("svg"), g.get("num")
        bad = []
        # 0% 는 찬 고리를 그리지 않는다(theme-post.js ctx). 찬 고리가 없어도 되는 것은 숫자가 0% 일 때뿐이다
        no_arc = bool(svg) and not svg.get("arc") and bool(num) and num.get("text") == "0%"
        if svg:
            if abs(svg["w"] - 16) > 0.6 or abs(svg["h"] - 16) > 0.6:
                bad.append(f"링 {svg['w']:g}x{svg['h']:g} (16x16)")
            if svg.get("gap") is None or abs(svg["gap"] - 4) > 0.6:
                bad.append(f"링과 숫자 사이 {svg.get('gap')}px (4)")
            if not no_arc and abs(svg.get("sw", 0) - 2.5) > 0.1:
                bad.append(f"링 선 {svg.get('sw', 0):g} (2.5)")
            if not no_arc and svg.get("cap") != "round":
                bad.append(f"링 끝 {svg.get('cap') or '없음'} (round)")
            if num is None:
                bad.append("링 아래 숫자 없음")
        if num:
            if num["fs"] != 12:
                bad.append(f"숫자 {num['fs']:g}px (12)")
            if not re.match(r"^\d{1,3}%$", num["text"]):
                bad.append(f"숫자 '{num['text']}' (N%)")
            if g.get("aria") != "기억 " + num["text"]:
                bad.append(f"이름 '{g.get('aria') or '없음'}' (기억 {num['text']})")
            pct = int(num["text"][:-1]) if re.match(r"^\d{1,3}%$", num["text"]) else None
            want_level = "hot" if pct is not None and pct >= 90 else ("warn" if pct is not None and pct > 80 else "")
            if pct is not None and level != want_level:
                bad.append(f"문턱 class '{level or '없음'}' ({num['text']} -> {want_level or '없음'})")
            arc_tok, num_tok, num_fw = RING_LEVELS[level]
            checks = [("숫자 색", num["color"], num_tok)] if no_arc else [("찬 고리", (svg or {}).get("arc"), arc_tok), ("숫자 색", num["color"], num_tok)]
            for label, got, name in checks:
                want = token(name, sel_)
                if want is not None and not _same_color(got, want):
                    bad.append(f"{label} {got} ({name} {want})")
            if int(re.sub(r"\D", "", str(num["fw"])) or 400) != num_fw:
                bad.append(f"숫자 굵기 {num['fw']} ({num_fw})")
            if svg:
                want = token("--c-neutral-active", sel_)
                if want is not None and not _same_color(svg.get("track"), want):
                    bad.append(f"바탕 고리 {svg.get('track')} (--c-neutral-active {want})")
        elif not svg:
            if not re.match(r"^기억 (\d+만|<1만)$", (g.get("text") or "").strip()):
                bad.append(f"글자 '{g.get('text') or ''}' (기억 3만)")
        for x in bad:
            out.append(V("R-RING-1", sel_, x, f"컨텍스트 표시 '{sel_}': {x}"))
    for t in vis.get("ringText") or []:
        out.append(V("R-RING-1", t.get("sel") or "", f"'{t.get('text', '')[:20]}'", "「기억 N%」 글자가 남음(링 + 숫자로 보인다)"))
    return out


def x_ring_1(ms) -> list[Hit]:
    """컨텍스트 %를 아는 세션이 있는 화면에는 링이 있어야 한다(R-RING-1)."""
    out = []
    for theme, width, screen, m in ms:
        if theme not in ("post-light", "post-dark") or screen not in RING_SCREENS:
            continue
        if not [g for g in (m.get("visual") or {}).get("ring") or [] if g.get("svg")]:
            out.append(Hit(theme, width, screen, "R-RING-1", ".po-ctx", "링 0개", "링이 있어야 할 화면에 링 0개(컨텍스트 %를 아는 세션이 있는 화면)"))
    return out


def r_warn_1(m) -> list[V]:
    """경고는 한 노랑 계열(R-WARN-1): 띠 바탕·선·글자·모서리, 경고 글자 색."""
    out: list[V] = []
    vis = m.get("visual") or {}
    toks = vis.get("tokens") or {}

    def token(name, sel_):
        v = _tok(toks, name)
        if v is None:
            out.append(V("R-WARN-1", sel_, name, f"{name} 토큰 값을 읽지 못해 색을 견주지 못함(검사 못 함)"))
        return v

    for b in vis.get("warnBand") or []:
        bad = []
        for label, got, name in (("바탕", b["bg"], "--c-warning-soft"), ("선 색", b["line"], "--c-warning-line"), ("글자", b["color"], "--c-text")):
            want = token(name, b["sel"])
            if want is not None and not _same_color(got, want):
                bad.append(f"{label} {got} ({name} {want})")
        if b["lineW"] not in (1.0, 1.5):  # 계산값 1px 도 1.5px 선으로 받는다(r_steps_1 과 같음)
            bad.append(f"선 굵기 {b['lineW']:g} (1.5)")
        if abs(b["radius"] - 10) > 0.6:
            bad.append(f"모서리 {b['radius']:g} (10)")
        for x in bad:
            out.append(V("R-WARN-1", b["sel"], x, f"노랑 띠({b['kind']}): {x}"))
    for t in vis.get("warnText") or []:
        want = token("--c-warning-fg", t["sel"])
        if want is not None and not _same_color(t["color"], want):
            out.append(V("R-WARN-1", t["sel"], t["color"], f"경고 글자 '{t.get('text') or ''}' 색 {t['color']} (--c-warning-fg {want})"))
    return out


def x_token_3(ms) -> list[Hit]:
    out = []
    by_theme = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for theme, width, screen, m in ms:
        for c in (m.get("visual") or {}).get("chip") or []:
            t = re.sub(r"\s+", " ", c["sample"]).strip()
            if t:
                by_theme[theme][t][(c["color"], c["bg"])].append((screen, width, c))
    for theme, texts in by_theme.items():
        for t, combos in texts.items():
            if len(combos) > 1:
                summary = " vs ".join(f"글자 {k[0]} 바탕 {k[1]} ({len(v)}곳: {', '.join(sorted({s for s, _, _ in v})[:3])})" for k, v in combos.items())
                for k, v in combos.items():
                    screen, width, c = v[0]
                    out.append(Hit(theme, width, screen, "R-TOKEN-3", c["sel"], f"{k[0]}/{k[1]}", f"같은 글자 칩 '{t[:14]}' 의 색이 다름: {summary}"))
    return out


# ---------------------------------------------------------------- 토큰·여백·글자·모양
def norm_color(c: str) -> str:
    """색 문자열을 rgb()/rgba() 한 형식으로 맞춘다(color(srgb r g b / a) 로 계산된 값도 풀어서 토큰 집합과 같은 형식으로 견준다)."""
    m = re.match(r"color\(srgb\s+([^)]*)\)", c or "")
    if not m:
        return c
    parts = [x for x in re.split(r"[\s/]+", m.group(1).strip()) if x]
    try:
        v = [float(x) for x in parts]
    except ValueError:
        return c
    if len(v) < 3:
        return c
    rgb = [int(round(x * 255)) for x in v[:3]]
    a = v[3] if len(v) > 3 else 1.0
    return f"rgb({rgb[0]}, {rgb[1]}, {rgb[2]})" if a >= 0.9995 else f"rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, {round(a, 3):g})"


def r_token_1(m) -> list[V]:
    ex = m.get("extra") or {}
    toks = {norm_color(x) for x in (ex.get("tokenColors") or {}).values()}
    if not toks:
        return [V("R-TOKEN-1", ":root", "--c-* 토큰 없음", "역할 토큰이 정의돼 있지 않아 색이 토큰인지 가릴 수 없음(모든 색이 토큰 밖)")]
    out = []
    for c in ex.get("colors") or []:
        if norm_color(c["color"]) not in toks:
            out.append(V("R-TOKEN-1", c["sel"], norm_color(c["color"]), f"{c['kind']} 색이 토큰 값 집합 밖(예: '{c['sample'][:12]}', {c['n']}곳)"))
    return out


def r_space_1(m) -> list[V]:
    return [V("R-SPACE-1", s["sel"], f"{s['prop']} {s['value']}", f"여백이 4px 배수가 아님(예: '{s['sample'][:12]}', {s['n']}곳)") for s in (m.get("extra") or {}).get("spacing") or []]


def _lh_ratio(lh, fs):
    if lh == "normal" or not fs:
        return None
    return float(lh.replace("px", "")) / fs


def r_type_1(m) -> list[V]:
    out = []
    for t in (m.get("visual") or {}).get("type") or []:
        fs, fw = t["fs"], int(t["fw"] or 400)
        if not fs:
            continue  # 크기 0 글자(접어 둔 것)는 화면에 안 보인다
        ratio = _lh_ratio(t["lh"], fs)
        ok = any(fs == s and fw == w and ratio is not None and abs(ratio - l) <= 0.03 for s, w, l in TYPE_STYLES)
        if not ok and t["role"] == "배지" and fs == 12 and fw == 600:
            ok = True  # 기호·개수 배지는 줄높이를 원·pill 안에 맞춘다(R-BADGE-1: 글자 label 고정)
        # v5 R6: 단추 글자는 14/600(md) · 13/600(sm), 줄높이는 상자 높이에 맞춘다
        if not ok and t["role"] == "단추" and ((fs == 14 and fw == 600) or (fs == 13 and fw == 600)):
            ok = True
        if not ok:
            r = "normal" if ratio is None else f"{ratio:.2f}"
            out.append(V("R-TYPE-1", t["sel"], f"{fs:g}/{fw}/{r}", f"글자 스타일 표 밖({t['role']}, 예: '{t['sample'][:12]}', {t['n']}곳)"))
    return out


def r_type_2(m) -> list[V]:
    ex = m.get("extra") or {}
    hs = [h for h in ex.get("headings") or [] if not h["inDialog"]]
    out = []
    h1 = [h for h in hs if h["lvl"] == 1]
    if len(h1) != 1:
        out.append(V("R-TYPE-2", "h1", f"h1 {len(h1)}개", f"화면마다 h1 하나({[h['text'][:12] for h in h1]})"))
    prev = 0
    for h in hs:
        if prev and h["lvl"] > prev + 1:
            out.append(V("R-TYPE-2", h["sel"], f"h{prev} 다음 h{h['lvl']}", f"제목 단계를 건너뜀 '{h['text'][:14]}'"))
        prev = h["lvl"]
    for x in ex.get("mimic") or []:
        out.append(V("R-TYPE-2", x["sel"], f"{x['fs']:g}/{x['fw']}", f"제목처럼 보이는 b·p·div '{x['text']}' (제목 태그를 써야 함)"))
    return out


# R-TYPE-3 역할 표: 측정이 고른 역할 → 허용 스타일(크기, 굵기, 줄높이)
TYPE_ROLES = {
    "화면제목(h1)": [(22, 700, 1.3)],
    "제목(h2)": [(16, 600, 1.4), (16, 700, 1.4)],
    "라벨": [(12, 600, 1.3)],
    "보조": [(12, 400, 1.5), (12, 600, 1.3)],
    "본문": [(14, 400, 1.6), (14, 600, 1.4)],
}
TYPE_NUM = [(22, 700, 1.3), (16, 700, 1.4)]  # 숫자 칸의 숫자만 큰 글자를 쓴다
TYPE_SKIP = {"단추", "배지", "칩·배지", "코드", "내비·헤더", "입력"}  # 버튼 · 칩 · 배지 · 코드 · 헤더 · 입력칸 글은 각자 규칙(R-BTN-1 · R-CHIP-1 · R-BADGE-1 · R-FORM-1)이 정한다


def _style_in(t, styles) -> bool:
    ratio = _lh_ratio(t["lh"], t["fs"])
    return any(t["fs"] == s and int(t["fw"] or 400) == w and ratio is not None and abs(ratio - l) <= 0.03 for s, w, l in styles)


def r_type_3(m) -> list[V]:
    out = []
    for t in (m.get("visual") or {}).get("type") or []:
        if not t.get("fs"):
            continue
        role, fw, desc = t["role"], int(t["fw"] or 400), f"{t['fs']:g}/{t['fw']}"
        ex = f"'{t['sample'][:14]}'"
        if t.get("inl") and role not in TYPE_SKIP and not t.get("num"):
            out.append(V("R-TYPE-3", t["sel"], f"문장 속 {desc}", f"문장 일부만 굵게 쓰지 않는다 {ex}"))
            continue
        if role in TYPE_SKIP:
            continue
        styles = TYPE_ROLES.get(role) or ([(14, 600, 1.4)] if role.startswith("제목(") else None)
        if styles and not _style_in(t, styles) and not (role == "본문" and t.get("num") and _style_in(t, TYPE_NUM)):
            out.append(V("R-TYPE-3", t["sel"], f"{role} {desc}/{t['lh']}", f"역할 표의 {role} 스타일이 아님 {ex}"))
            continue
        if t.get("tone") == "muted" and t["fs"] > 12 and not t.get("empty"):
            out.append(V("R-TYPE-3", t["sel"], f"힌트색 {desc}", f"힌트색(--c-text-muted)은 힌트 12/400 · 라벨 12/600 에만 {ex}"))
    return out


def r_shape_1(m) -> list[V]:
    out = []
    for r in (m.get("extra") or {}).get("radii") or []:
        rad = r["radius"]
        if rad in (6, 10, 14) or rad >= 500 or rad * 2 >= min(r["w"], r["h"]) - 1:
            continue
        out.append(V("R-SHAPE-1", r["sel"], f"{rad:g}px", f"모서리가 토큰(6/10/14/pill) 밖(예: '{r['sample'][:12]}', {r['n']}곳)"))
    return out


_SHADOW_COLOR = re.compile(r"(?:rgba?|color|hsla?)\([^)]*\)|#[0-9a-fA-F]{3,8}\b")


def shadow_shape(v: str) -> str:
    """그림자의 모양(겹·오프셋·번짐·퍼짐)만. 색은 뺀다: 같은 --sh-btn 이 버튼 색마다 다른 문자열로 읽힌다."""
    return re.sub(r"\s+", " ", _SHADOW_COLOR.sub("", v)).strip()


def x_shape_1(ms) -> list[Hit]:
    out = []
    by_theme = defaultdict(Counter)
    ex_by = defaultdict(dict)
    for theme, width, screen, m in ms:
        for s in (m.get("extra") or {}).get("shadows") or []:
            k = shadow_shape(s["shadow"])
            by_theme[theme][k] += s["n"]
            ex_by[theme].setdefault(k, (screen, width, s["sel"], s["shadow"]))
    for theme, cnt in by_theme.items():
        ordered = [k for k, _ in cnt.most_common()]
        if len(ordered) > 3:
            for k in ordered[3:]:
                screen, width, sel, full = ex_by[theme][k]
                out.append(Hit(theme, width, screen, "R-SHAPE-1", sel, full[:60], f"그림자 모양이 {len(ordered)}가지(색 빼고 카드·팝업·버튼 셋뿐이어야 함), 이 모양은 {cnt[k]}곳"))
    return out


def r_layout_2(m) -> list[V]:
    d = (m.get("extra") or {}).get("surfDepth") or {}
    if d.get("max", 0) > 3:
        return [V("R-LAYOUT-2", d["sel"], f"{d['max']}겹", "테두리·그림자 표면이 세 겹을 넘음(페이지→패널→카드까지)")]
    return []


def x_layout_3(ms) -> list[Hit]:
    out = []
    by_theme = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for theme, width, screen, m in ms:
        for s in (m.get("visual") or {}).get("surf") or []:
            if s["kind"] != "surface" or "." not in s["sel"]:
                continue
            by_theme[theme][s["sel"]][(s["radius"], s["padding"], s["shadow"][:40])].append((screen, width))
    for theme, sels in by_theme.items():
        for sel, combos in sels.items():
            if len(combos) > 1:
                summary = " vs ".join(f"모서리 {k[0]} 여백 {k[1]} 그림자 {'y' if k[2] != 'none' else 'n'}({len(v)}곳)" for k, v in combos.items())
                for k, v in combos.items():
                    screen, width = v[0]
                    out.append(Hit(theme, width, screen, "R-LAYOUT-3", sel, f"{k[0]}/{k[1]}", f"같은 class 의 모양이 둘 이상: {summary}"))
    return out


# ---------------------------------------------------------------- 레이아웃
def r_layout_4(m) -> list[V]:
    L = m.get("layout") or {}
    ex = m.get("extra") or {}
    out = []
    if L.get("docScrollW", 0) > L.get("docClientW", 0) + 1:
        out.append(V("R-LAYOUT-4", "html", f"+{L['docScrollW'] - L['docClientW']}px", "문서 가로 스크롤(가로 넘침)"))
    mn = L.get("main")
    if mn and mn["scrollW"] > mn["clientW"] + 1:
        out.append(V("R-LAYOUT-4", "main.main", f"+{mn['scrollW'] - mn['clientW']}px", "본문 칸 가로 스크롤"))
    for o in L.get("overflow") or []:
        if o["type"] in ("spill", "clipped", "scroller"):
            kind = {"spill": "화면 밖으로 삐져나감", "clipped": "내용이 잘림", "scroller": "칸 안 가로 스크롤"}[o["type"]]
            out.append(V("R-LAYOUT-4", o["sel"], f"+{o['over']:g}px", f"{kind} '{o['text'][:14]}'"))
    for o in L.get("offscreen") or []:
        out.append(V("R-LAYOUT-4", o["sel"], f"+{o['over']:g}px", f"요소가 화면 밖(left {o['left']} right {o['right']}) '{o['text'][:14]}'"))
    for o in L.get("overlaps") or []:
        out.append(V("R-LAYOUT-4", o["a"] + " X " + o["b"], f"{o['w']}x{o['h']}", f"겹침 '{o['aText'][:12]}' / '{o['bText'][:12]}'"))
    for o in ex.get("boxKids") or []:
        over = max(o["over"].values())
        if over > -BOX_GAP:
            what = "를 덮음" if over > 0.5 else "에 붙음(틈 2px 미만)"
            out.append(V("R-LAYOUT-4", o["box"] + " > " + o["kid"], f"{over:+g}px", f"입력칸 안 버튼이 입력칸 테두리{what} '{o['text'][:14]}'"))
    for o in L.get("stretched") or []:
        if o["narrowText"]:
            out.append(V("R-LAYOUT-4", o["sel"], f"{o['width']:g}px", f"화면 폭만큼 늘어남 '{o['text'][:14]}'(글 {o['textW']:g}px)"))
    for o in ex.get("oneWord") or []:
        out.append(V("R-LAYOUT-4", o["sel"], f"{o['lines']}줄/{o['words']}낱말", f"한 줄에 한 낱말씩 떨어지는 글 '{o['text'][:16]}'(폭 {o['w']})"))
    return out


def r_layout_5(m) -> list[V]:
    """본문 폭은 세 값 중 하나. 세션형 화면은 세션 목록(280)과 본문이 나란히 서므로 '목록 + 본문 합'이 --w-wide(1296)다."""
    L = m.get("layout") or {}
    out = []
    pg, mn = L.get("page"), L.get("main")
    W = L.get("W", 0)
    side = L.get("sideRect")
    sess = bool(pg and side and side["right"] <= pg["left"] + 1 and not pg.get("isState"))  # 목록이 본문 왼쪽에 서 있으면 세션형(상태 상자는 목록 옆에 떠도 자기 폭 560 이 본문 폭)
    if pg and sess:
        total = pg["left"] + pg["width"] - side["left"]
        if W == 1440 and abs(total - 1296) > 1:
            out.append(V("R-LAYOUT-5", pg["sel"], f"{total:g}px", f"세션형 화면에서 세션 목록 + 본문 폭이 1296 이 아님(목록 {side['right'] - side['left']:g} + 간격 {pg['left'] - side['right']:g} + 본문 {pg['width']:g})"))
    elif pg:
        if pg["maxWidth"] not in BODY_WIDTHS:
            out.append(V("R-LAYOUT-5", pg["sel"], f"max-width {pg['maxWidth']}", "본문 최대 폭이 세 값(1296/640/560) 밖"))
        elif W == 1440 and f"{pg['width']:g}px" not in BODY_WIDTHS:
            out.append(V("R-LAYOUT-5", pg["sel"], f"{pg['width']:g}px", "1440 폭에서 본문 폭이 세 값 밖"))
    if mn and mn["width"] < 480:
        out.append(V("R-LAYOUT-5", "main.main", f"{mn['width']:g}px", f"본문이 480px 밑(폭 {W}, 레일 {L.get('rail', 0):g}·옆칸 {L.get('side', 0):g})"))
    return out


def r_layout_6(m) -> list[V]:
    out = []
    for f in (m.get("extra") or {}).get("floaters") or []:
        bad = []
        if f["left"] < 0 or f["right"] > f["W"] + 1:
            bad.append(f"가로 화면 밖(left {f['left']} right {f['right']} / 폭 {f['W']})")
        if not f.get("flow") and (f["top"] < 0 or f["bottom"] > f["H"] + 1):  # 흐름 안 블록은 화면을 스크롤해서 보니 세로 밖이 아니다
            bad.append(f"세로 화면 밖(top {f['top']} bottom {f['bottom']} / 높이 {f['H']})")
        if f["covers"]:
            bad.append("버튼을 가림 " + ", ".join(f["covers"]))
        for b in bad:
            out.append(V("R-LAYOUT-6", f["sel"], b.split("(")[0].strip(), f"떠 있는 '{f['text'][:14]}': {b}"))
    return out


def r_layout_7(m) -> list[V]:
    out = []
    for c in (m.get("layout") or {}).get("cards") or []:
        if c["textX"] is not None and not c["nested"]:
            off = c["textX"] - c["x"]
            # v4 2절: 카드 · 패널 안쪽 여백은 16 · 20 · 24px 중 하나(v5 가 v4 여백 절을 유효로 둠)
            if not any(p - 0.5 <= off <= p + 1.5 for p in (16, 20, 24)):
                out.append(V("R-LAYOUT-7", c["sel"], f"{off:g}px", f"카드 안 글 시작이 안쪽 여백 16 · 20 · 24px 중 하나가 아님('{c['text'][:12]}')"))
        if c["sibRow"] and c["ratio"] is not None and c["bottomBlank"] >= 40 and c["ratio"] < 0.75:
            out.append(V("R-LAYOUT-7", c["sel"], f"빈 {c['bottomBlank']:g}px", f"같은 줄 카드 높이를 맞추려 늘어남('{c['text'][:12]}')"))
    return out


# ---------------------------------------------------------------- 상태·폼·접근성

# ---------------------------------------------------------------- 선택 컨트롤
def _look_key(r, inner: bool = False) -> tuple:
    """고른 모양 = 바탕·글자·선. inner(스위치 트랙·라디오 점)는 '고른 것이 달라 보이는가' 를 볼 때만 보탠다."""
    lk = r.get("selLook") or {}
    return (lk.get("bg"), lk.get("color"), lk.get("bc")) + ((lk.get("inner"),) if inner else ())


def r_state_1(m) -> list[V]:
    """선택 컨트롤: 상태는 aria 로, 고른 것은 안 고른 것과 다르게 보이고, 크기는 버튼 규격(md 40 · sm 32)."""
    out = []
    ctl = [r for r in _rows(m) if r.get("selUi")]
    by_kind = defaultdict(list)
    for r in ctl:
        by_kind[r["selUi"]].append(r)
    for kind, rs in by_kind.items():
        for r in rs:
            if kind in ("segment", "switch", "radio") and not r.get("selected"):
                out.append(V("R-STATE-1", _sel(r), "aria 상태 없음", f"{kind} '{(r['text'] or r['label'])[:12]}' 에 aria-selected/checked 가 없음"))
            h = r["st"]["h"]
            if kind == "option":
                want = 32 if r.get("dsize") == "sm" else 40
                if h < want - 0.6:
                    out.append(V("R-STATE-1", _sel(r), f"높이 {h:g}", f"선택지 '{(r['text'] or r['label'])[:12]}' 높이 {h:g} < {want}"))
            elif kind == "segment" and h < 31.4:
                out.append(V("R-STATE-1", _sel(r), f"높이 {h:g}", f"세그먼트 '{(r['text'] or r['label'])[:12]}' 높이 {h:g} < 32"))
        on = [r for r in rs if r.get("selected") == "true" and not r.get("disabled")]
        off = [r for r in rs if r.get("selected") == "false" and not r.get("disabled")]
        looks = {_look_key(r) for r in on}
        if len(looks) > 1:
            out.append(V("R-STATE-1", _sel(on[0]), f"{len(looks)}가지", f"{kind} 의 고른 모양이 한 화면에서 {len(looks)}가지(하나여야 함)"))
        if on and off and {_look_key(r, True) for r in on} & {_look_key(r, True) for r in off}:
            out.append(V("R-STATE-1", _sel(on[0]), "같은 모양", f"{kind}: 고른 것이 안 고른 것과 같아 보임('{(on[0]['text'] or on[0]['label'])[:12]}')"))
    return out


def x_state_1(ms) -> list[Hit]:
    """화면이 달라도 컴포넌트마다 고른 모양(바탕·글자·선)은 테마 안에서 하나."""
    out = []
    by = defaultdict(lambda: defaultdict(list))
    for theme, width, screen, m in ms:
        for r in _rows(m):
            if r.get("selUi") and r.get("selected") == "true" and not r.get("disabled"):
                by[(theme, r["selUi"])][_look_key(r)].append((screen, width, r))
    for (theme, kind), looks in by.items():
        if len(looks) < 2:
            continue
        summary = " vs ".join(f"{k[0]}/{k[1]}/{k[2]}({len(v)}개)" for k, v in looks.items())
        for k, v in looks.items():
            screen, width, r = v[0]
            out.append(Hit(theme, width, screen, "R-STATE-1", _sel(r), f"{kind} {k[0]}", f"{kind} 의 고른 모양이 화면마다 다름: {summary}"))
    return out


def r_state_2(m) -> list[V]:
    out = []
    for st in m.get("tab") or []:
        cur = st.get("cur")
        if not cur:
            continue
        s, bl, pr = cur["snap"], st.get("blur"), cur.get("parentRing") or {}
        ring = s["os"] not in ("none", "hidden") and _px(s["ow"]) > 0
        shadow = bool(bl) and s["bs"] != bl["bs"]
        other = bool(bl) and (s["bg"] != bl["bg"] or s["bc"] != bl["bc"])
        parent = pr.get("os") not in (None, "none", "hidden") and _px(pr.get("ow", "0")) > 0 or pr.get("bs") not in (None, "none")
        if ring and _px(s["ow"]) < 2:
            out.append(V("R-STATE-2", cur["sel"], f"outline {s['ow']}", f"포커스 고리 두께 2px 미만 '{cur['text'][:12]}'"))
        # 입력칸 예외(2026-12-01 사용자 결정 「입력칸만 남색 테두리」): 겹친 입력칸의 안쪽 칸은 바깥 상자 테두리가 primary 선이 되는 것이 포커스 표시다
        box = bool(cur.get("boxNavy"))
        if not (ring or shadow or other or parent or box):
            out.append(V("R-STATE-2", cur["sel"], "고리 없음", f"Tab 으로 닿는데 포커스 표시가 없음 '{cur['text'][:12]}'"))
    return out


def r_form_1(m) -> list[V]:
    out = []
    for f in (m.get("extra") or {}).get("forms") or []:
        if f["type"] in ("checkbox", "radio", "range", "file", "color", "hidden"):
            continue
        bad = []
        if f.get("ui") == "combo":  # v5 R14 닫힌 고르기 칸: 헤더 32 · 화면 안 40, 모서리 10, 선·바탕 있음
            want_h = 32 if f.get("inHeader") else 40
            if abs(f["h"] - want_h) > 0.6:
                bad.append(f"combo 높이 {f['h']:g} ({want_h})")
            if f["radius"] != 10:
                bad.append(f"combo 모서리 {f['radius']:g} (10)")
            if f["bw"] <= 0:
                bad.append("combo 선 없음")
            if not f.get("bgAlpha"):
                bad.append("combo 바탕 투명")
            if not f["name"]:
                bad.append("이름(label·aria-label) 없음")
            for b in bad:
                out.append(V("R-FORM-1", f["sel"], b, f"combo: {b}"))
            continue
        is_comp = ".comp" in (f.get("sel") or "") and f["tag"] != "textarea"  # A3(2026-11-30): 한 줄 입력칸 .comp 만 높이 48 · 왼쪽 16 · 오른쪽 8
        want_h = 48 if is_comp else (80 if f["tag"] == "textarea" else 40)
        if f.get("ui") == "field-box" and f["tag"] == "textarea":
            want_h = 40  # 겹친 입력칸은 바깥 상자 높이 40 이상(안쪽 textarea 가 자란다)
        if (f["h"] < want_h - 0.6) if f["tag"] == "textarea" else abs(f["h"] - want_h) > 0.6:
            bad.append(f"높이 {f['h']:g} ({'최소 ' if f['tag'] == 'textarea' else ''}{want_h})")
        pr_ok = abs(f["padR"] - 12) <= 0.6 or (f["tag"] == "select" and f["padR"] > 12)  # select 는 오른쪽에 ▾ 자리가 더 필요하다(왼쪽은 12)
        if is_comp:
            if abs(f["padL"] - 16) > 0.6 or abs(f["padR"] - 8) > 0.6:
                bad.append(f"좌우 여백 {f['padL']:g}/{f['padR']:g} (16/8)")
        elif abs(f["padL"] - 12) > 0.6 or not pr_ok:
            bad.append(f"좌우 여백 {f['padL']:g}/{f['padR']:g} (12)")
        if f["radius"] != 10:
            bad.append(f"모서리 {f['radius']:g} (10)")
        if f["fs"] != 14:
            bad.append(f"글자 {f['fs']:g} (14)")
        if f["bw"] <= 0:
            bad.append("선 없음")
        if not f["name"]:
            bad.append("이름(label·aria-label) 없음" + (", placeholder 만 있음" if f["hasPlaceholder"] else ""))
        for b in bad:
            out.append(V("R-FORM-1", f["sel"], b, f"입력칸 {f['tag']}: {b}"))
    return out


def r_a11y_1(m) -> list[V]:
    out = []
    for c in (m.get("visual") or {}).get("cont") or []:
        if c["pass"] != "n" or "비활성" in c["note"]:
            continue
        if c["kind"] == "ui" and c["note"].startswith("경계·바탕 없음") and c["role"] == "단추":
            continue  # 글자만 있는 버튼(ghost)은 경계 규칙 밖(R-BTN-1: 선·바탕 없음)
        what = {"text": "글자 대비", "ui": "경계 대비", "placeholder": "placeholder 대비"}[c["kind"]]
        est = "(추정: " + c["note"] + ")" if "배경" in c["note"] else ""
        out.append(V("R-A11Y-1", c["sel"], f"{c['ratio']:g}:1", f"{what} {c['ratio']:g}:1 < {c['need']:g}:1 '{c['sample'][:12]}' {c['fg']} on {c['bg']}{est}"))
    for t in (m.get("extra") or {}).get("targets") or []:
        if not t["inline"]:
            out.append(V("R-A11Y-1", t["sel"], f"{t['w']:g}x{t['h']:g}", f"누르는 곳이 24x24 미만 '{t['text'][:12]}'"))
    for r in _rows(m):
        if r.get("iconOnly") and (r["rect"][2] < 32 or r["rect"][3] < 32):
            out.append(V("R-A11Y-1", _sel(r), f"{r['rect'][2]}x{r['rect'][3]}", "아이콘 버튼은 32px 이상"))
    for p in (m.get("extra") or {}).get("pointer") or []:
        out.append(V("R-A11Y-1", p["sel"], "cursor:pointer", f"버튼·링크가 아닌 요소에 손 모양 커서(div·span 에 클릭만 단 것으로 추정) '{p['text'][:12]}'"))
    return out


def r_dialog_1(m) -> list[V]:
    d = m.get("dialog")
    if not d:
        return []
    out = []
    checks = [("opened", "열리지 않음"), ("focusOnTitle", "열면 제목(h2)에 포커스가 가지 않음"), ("tabTrapped", "Tab 이 대화상자 밖으로 샘"), ("inertBehind", "뒤 화면이 inert 가 아님"),
              ("escCloses", "Esc 로 안 닫힘"), ("focusReturns", "닫은 뒤 연 버튼으로 포커스가 안 돌아옴"), ("hasH2", "제목이 h2 가 아님"), ("hasClose", "오른쪽 위 닫기 버튼 없음")]
    for key, msg in checks:
        if d.get(key) is False:
            out.append(V("R-DIALOG-1", d.get("sel", "dialog"), key, f"{msg} (열기 {d.get('opener', '')}, 지금 포커스 {d.get('active', '')})"))
    return out


def r_sauce_1(m) -> list[V]:
    out = []
    for c in (m.get("visual") or {}).get("cont") or []:
        if c["kind"] == "text" and c["role"] == "단추" and c["pass"] != "x" and c["ratio"] < 1.5 and "비활성" not in c["note"]:
            out.append(V("R-SAUCE-1", c["sel"], f"{c['ratio']:g}:1", f"안 보이는 버튼 글자 '{c['sample'][:12]}' {c['fg']} on {c['bg']}"))
    return out


def x_btn_2(ms) -> list[Hit]:
    """비활성 모양이 테마 안에서 하나인가(바탕·글자·선이 변형·화면마다 다르면 위반)."""
    out = []
    by_theme = defaultdict(lambda: defaultdict(list))
    for theme, width, screen, m in ms:
        for r in _rows(m):
            if _action(r):
                d = _disabled_shape(r)
                if d:
                    by_theme[theme][(d["bg"], d["color"], d["bc"])].append((screen, width, r))
    for theme, shapes in by_theme.items():
        if len(shapes) < 2:
            continue
        summary = " vs ".join(f"바탕 {k[0]} 글자 {k[1]} 선 {k[2]} ({len(v)}개: {', '.join(sorted({x[2]['text'][:8] for x in v})[:3])})" for k, v in shapes.items())
        for k, v in shapes.items():
            screen, width, r = v[0]
            out.append(Hit(theme, width, screen, "R-BTN-2", _sel(r), f"{k[0]}/{k[1]}", f"비활성 모양이 {len(shapes)}가지(하나여야 함): {summary}"))
    return out


def x_btn_1(ms) -> list[Hit]:
    """모양은 변형과 상관없이 하나: 선 두께·모서리·그림자 모양(색은 빼고)이 테마 안에서 하나."""
    out = []
    by_theme = defaultdict(lambda: defaultdict(list))
    for theme, width, screen, m in ms:
        for r in _rows(m):
            if _action(r) and not r.get("linklike") and not r.get("disabled") and variant(r) != "ghost":
                st = r["st"]
                by_theme[theme][(st["bw"], st["radius"], _shadow_geom(st["shadow"]))].append((screen, width, r))
    for theme, shapes in by_theme.items():
        if len(shapes) < 2:
            continue
        summary = " vs ".join(f"선 {k[0]} 모서리 {k[1]} 그림자 {k[2][:24]}({len(v)}개)" for k, v in shapes.items())
        for k, v in shapes.items():
            screen, width, r = v[0]
            out.append(Hit(theme, width, screen, "R-BTN-1", _sel(r), f"선 {k[0]} 그림자 {k[2][:20]}", f"버튼 모양(선 두께·모서리·그림자)이 하나가 아님: {summary}"))
    return out


def r_layout_3(m) -> list[V]:
    """세션 머리 순서 알약은 상태와 상관없이 한 모양(R-LAYOUT-3): display · 여백 · 높이가 하나, 글자는 알약 세로 가운데."""
    out: list[V] = []
    pills = (m.get("visual") or {}).get("pills") or []
    for key, name in (("display", "display"), ("padding", "여백")):
        vals = sorted({p[key] for p in pills})
        if len(vals) > 1:
            out.append(V("R-LAYOUT-3", ".stepbar.big li.step", " / ".join(vals), f"순서 알약 {name} 값이 {len(vals)}가지({', '.join(p['cls'] + '=' + p[key] for p in pills)})"))
    hs = sorted({round(p["h"]) for p in pills})
    if len(hs) > 1:
        out.append(V("R-LAYOUT-3", ".stepbar.big li.step", " / ".join(map(str, hs)), "순서 알약 높이가 여러 가지"))
    for p in pills:
        if abs(p["textOff"]) > 1:
            out.append(V("R-LAYOUT-3", p["sel"], f"{p['textOff']}px", f"알약 '{p['cls']}' 글자가 세로 가운데가 아님"))
    return out


def r_layout_7_icon(m) -> list[V]:
    """두 줄 파이프라인 카드의 상태 아이콘은 첫 줄(번호 줄)과 가운데가 맞는다(R-LAYOUT-7)."""
    return [V("R-LAYOUT-7", c["sel"], f"{c['off']}px", "파이프라인 카드 아이콘이 첫 줄과 세로 가운데가 안 맞음(두 줄 사이에 뜸)")
            for c in (m.get("visual") or {}).get("plIcon") or [] if not c["slim"] and abs(c["off"]) > 1]


def r_btn_7(m) -> list[V]:
    """홈 아래 칸 카드의 버튼은 카드 바닥에 붙는다(R-BTN-7): 카드 바닥 - 버튼 바닥 = 아래 안쪽 여백 + 선."""
    return [V("R-BTN-7", c["sel"], f"바닥까지 {c['gap']}px(여백 {c['padB']}px)", f"카드 버튼 '{c['btn']}' 이 카드 바닥에 붙지 않음")
            for c in (m.get("visual") or {}).get("footBtns") or [] if abs(c["gap"] - c["padB"]) > 1]


def r_btn_1_row(m) -> list[V]:
    """같은 줄 버튼은 같은 종류(R-BTN-1): 상자 있는 버튼 옆에 테두리 · 바탕 없는 글자 버튼을 두지 않는다."""
    return [V("R-BTN-1", r["sel"], " · ".join(r["texts"]), "같은 줄에 상자 버튼과 글자 버튼이 섞임")
            for r in (m.get("visual") or {}).get("btnRows") or []]


LEFT_RING_SCREENS = {"X-post-insp-ctx"}  # 컨텍스트 92% 세션을 연 화면(홈은 왼쪽 목록이 숨어 있다)


def x_ring_1_left(ms) -> list[Hit]:
    """왼쪽 세션 목록 줄의 기억 고리는 아바타(34×40)를 감싸는 46×52 둥근 네모다(R-RING-1, 2026-11-30 L3·L4).

    줄에는 숫자(.po-ctx)를 두지 않고, %를 아는 줄마다 고리가 정확히 하나여야 한다.
    %를 아는 줄의 아바타 칸 설명은 「기억 N% · …」 로 시작하고, 토큰만 아는 줄은 고리 없이 이름 「기억 12만」 과
    「창 크기를 몰라서」 설명을, 모르는 줄은 이름·설명이 없어야 한다. 문턱 색(80% 넘음 --c-warning-line,
    90% 이상 --c-danger-line)과 바탕(--track)을 토큰 값과 견준다.
    """
    out = []
    for theme, width, screen, m in ms:
        if theme not in ("post-light", "post-dark") or screen not in LEFT_RING_SCREENS:
            continue
        ll = (m.get("visual") or {}).get("leftList")
        if ll is None:
            if width >= 1024:  # 좁은 폭은 왼쪽 목록이 접힌 고리 줄이라 재지 않는다
                out.append(Hit(theme, width, screen, "R-RING-1", ".po-slist .nav-list", "목록 없음", "왼쪽 세션 목록이 보이지 않아 고리를 재지 못함(검사 못 함)"))
            continue
        toks = (m.get("visual") or {}).get("tokens") or {}
        track_tok = "--c-neutral-hover" if theme == "post-dark" else "--c-neutral-active"
        for it in ll.get("items") or []:
            bad = []
            aria = it.get("aria") or ""
            title = it.get("title") or ""
            pct_m = re.match(r"^(\d{1,3})%$", it.get("pct") or "")
            pct = int(pct_m.group(1)) if pct_m else None
            if ll.get("ctx") or it.get("ctx"):
                bad.append("줄 끝 숫자(.po-ctx)")
            if pct is None:
                tok_m = re.match(r"^기억 (\d+만|<1만)$", aria)
                if it.get("svg"):
                    bad.append(f"퍼센트를 모르는 줄({aria or '이름 없음'})에 고리")
                if tok_m:
                    if it.get("role") != "img":
                        bad.append(f"토큰만 아는 줄 role '{it.get('role') or '없음'}' (img)")
                    if "창 크기를 몰라서" not in title:
                        bad.append(f"토큰만 아는 줄 설명 '{title or '없음'}' (창 크기를 몰라서 …)")
                else:
                    if aria:
                        bad.append(f"퍼센트를 모르는 줄에 이름 '{aria}'")
                    if title:
                        bad.append(f"퍼센트를 모르는 줄에 설명 '{title}'")
                for x in bad:
                    out.append(Hit(theme, width, screen, "R-RING-1", ".po-avw", x, f"아바타 '{aria or '이름 없음'}': {x}"))
                continue
            svg = it.get("svg")
            if not svg:
                out.append(Hit(theme, width, screen, "R-RING-1", ".po-avw", f"{it.get('pct')} 줄 · 고리 0개", "퍼센트를 아는 왼쪽 목록 줄에 아바타 고리 0개"))
                continue
            if abs(svg["w"] - 46) > 0.6 or abs(svg["h"] - 52) > 0.6:
                bad.append(f"고리 {svg['w']:g}x{svg['h']:g} (46x52)")
            if abs(svg["sw"] - 3) > 0.1:
                bad.append(f"고리 선 {svg['sw']:g} (3)")
            if str(svg.get("rx")) != "13":
                bad.append(f"모서리 rx {svg.get('rx')} (13)")
            if str(svg.get("pathLen")) != "100":
                bad.append(f"pathLength {svg.get('pathLen')} (100)")
            if svg.get("cap") != "round":
                bad.append(f"고리 끝 {svg.get('cap') or '없음'} (round)")
            if pct > 0 and not (svg.get("dash") or "").startswith(f"{pct} "):
                bad.append(f"찬 만큼 {svg.get('dash')} ({pct} 100)")
            want_level = "hot" if pct >= 90 else ("warn" if pct > 80 else "")
            got_level = "hot" if "hot" in (it.get("cls") or "").split() else ("warn" if "warn" in (it.get("cls") or "").split() else "")
            if got_level != want_level:
                bad.append(f"문턱 class '{got_level or '없음'}' ({pct}% -> {want_level or '없음'})")
            if aria != "기억 " + it.get("pct", ""):
                bad.append(f"이름 '{aria or '없음'}' (기억 {it.get('pct')})")
            if not title.startswith("기억 " + it.get("pct", "") + " · "):
                bad.append(f"설명 '{title or '없음'}' (기억 {it.get('pct')} · 세션 이름)")
            if abs(it.get("avW", 0) - 34) > 0.6 or abs(it.get("avH", 0) - 40) > 0.6:
                bad.append(f"아바타 {it.get('avW', 0):g}x{it.get('avH', 0):g} (34x40)")
            arc_tok = RING_LEVELS[want_level][0]
            for label, got, name in (("바탕 고리", svg.get("track"), track_tok), ("찬 고리", svg.get("arc"), arc_tok)):
                want = _tok(toks, name)
                if want is not None and not _same_color(got, want):
                    bad.append(f"{label} {got} ({name} {want})")
            for x in bad:
                out.append(Hit(theme, width, screen, "R-RING-1", ".po-avw", x, f"아바타 고리 '{it.get('pct')}': {x}"))
    return out


# 규칙 ID -> (함수, 범위). 같은 규칙이 one 과 all 둘 다 가질 수 있다(R-BTN-4).
ONE: dict[str, list[Callable]] = defaultdict(list)
ALL: dict[str, list[Callable]] = defaultdict(list)
for _fn in (r_token_1, r_space_1, r_type_1, r_type_2, r_type_3, r_shape_1, r_layout_2, r_layout_4, r_layout_5, r_layout_6, r_layout_7, r_btn_1, r_btn_2, r_btn_3, r_btn_4, r_btn_5, r_btn_6,
            r_chip_1, r_badge_1, r_state_1, r_state_2, r_form_1, r_a11y_1, r_dialog_1, r_dialog_2, r_sauce_1,
            r_steps_1, r_ring_1, r_warn_1):
    ONE["R-" + _fn.__name__[2:].upper().replace("_", "-", 1).replace("_", "-")].append(_fn)
for _fn in (x_btn_1, x_btn_2, x_btn_4, x_state_1, x_token_3, x_badge_1, x_shape_1, x_layout_3, x_ring_1, x_steps_1):
    ALL["R-" + _fn.__name__[2:].upper().replace("_", "-", 1).replace("_", "-")].append(_fn)
ONE["R-LAYOUT-3"].append(r_layout_3)
ONE["R-LAYOUT-7"].append(r_layout_7_icon)
ONE["R-BTN-7"].append(r_btn_7)
ONE["R-BTN-1"].append(r_btn_1_row)
ALL["R-RING-1"].append(x_ring_1_left)

RULES.update(PARTS)
