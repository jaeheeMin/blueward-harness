"""수집한 부품 기록에 규칙표 「검사 기준」 을 적용한다. 규칙 번호마다 위반 목록을 돌려준다."""
from __future__ import annotations

from collections import defaultdict

from . import shadow
from .kinds import kind_of as _kind_by_attrs
from .spec import BORDER, BUTTON_HEIGHT_TOL, BUTTON_HEIGHTS, BUTTON_RADIUS, BUTTON_RADIUS_TOL


def _hex_rgb(c: str) -> str:
    h = c.lstrip("#")
    return f"rgb({int(h[0:2], 16)}, {int(h[2:4], 16)}, {int(h[4:6], 16)})"


BD_RGB = {mode: _hex_rgb(c) for mode, c in BORDER.items()}
TEXT_RGB = {"light": "rgb(36, 48, 74)", "dark": "rgb(243, 238, 227)"}  # --text = --c-text
SURFACE_RGB = {"light": "rgb(239, 231, 216)", "dark": "rgb(27, 33, 48)"}  # --surface = --c-panel
FIELD_RGB = {"light": "rgb(255, 255, 255)", "dark": "rgb(27, 33, 48)"}  # --field = --c-field
# R9: 밝게 #24304A 바탕 + 흰(크림 #FFFCF6) 글자, 어둡게 #F3EEE3 바탕 + #161B27 글자
BADGE_RGB = {
    "light": {"bg": "rgb(36, 48, 74)", "fg": "rgb(255, 252, 246)"},
    "dark": {"bg": "rgb(243, 238, 227)", "fg": "rgb(22, 27, 39)"},
}
BUTTON_KINDS = {"primary", "second", "iconbtn", "combo", "cardbtn"}
RADIUS_KINDS = {"primary", "second", "iconbtn", "combo", "cardbtn"}
HEIGHT_EXEMPT = {"refbox", "radio", "swrow", "theme-card"}
BORDER_KINDS = {"card", "second", "iconbtn", "input", "combo", "cardlink", "state", "navy"}
# v3 종류 표 「누르는 카드: 카드 모양 + 올리면 남색 선」. --text 와 --pri 의 계산값이 같다.
NAVY_RGB = TEXT_RGB
# UI_RULES R-STATE-1 「선택지(옵션 · 칩 고르기): --c-selected-bg + --c-selected-line 선」.
# tokens.css:33 밝게 #24304A · :100 어둡게 #F3EEE3 — --text 와 계산값이 같다.
SELECTED_LINE_RGB = {"light": "rgb(36, 48, 74)", "dark": "rgb(243, 238, 227)"}
SELECTED_BG_RGB = {"light": "rgb(36, 48, 74)", "dark": "rgb(243, 238, 227)"}  # UI_RULES R-STATE-1 --c-selected-bg: tokens.css 밝게 #24304A · 어둡게 #F3EEE3
# 설정 화면(G-19)의 라디오 · 토글 줄 · 테마 카드는 main 모양을 두고 studio 질문으로 넘긴 부품이라 따로 거른다.
SETTINGS_SELECT = {"radio", "swrow", "theme-card", "scale"}
TAB_BRANCHES = ("높이", "선", "모서리")
CARD_HINTS = {"light", "tile2", "po-dc", "po-panel"}
TITLE_HINTS = {"eb", "sect-h", "po-dc-s", "t", "ttl", "title", "h", "hd"}
TOL = 1.0


def _tokens(rec: dict) -> set[str]:
    return set(rec["cls"].split())


def _line(screen, width, mode, state, rec, detail) -> str:
    return f"{screen} {width}px {mode} {state}: {rec['path']} — {detail}"


def _kind(rec: dict):
    return _kind_by_attrs(rec["tag"], rec["cls"], rec["path"])


def kind_of(rec: dict):
    """기록 하나의 종류(배정이 없으면 None). 수집기가 모집단을 세는 데도 쓴다."""
    return _kind(rec)


def _is_pseudo(rec: dict) -> bool:
    return rec["tag"].endswith("::before") or rec["tag"].endswith("::after")


def _alpha(color: str) -> float:
    c = (color or "").strip().lower()
    if c in ("", "transparent", "none"):
        return 0.0
    if c.startswith("rgba(") and c.endswith(")"):
        parts = c[5:-1].split(",")
        if len(parts) == 4:
            try:
                return float(parts[3])
            except ValueError:
                return 1.0
    return 1.0


def _tab_select(rec: dict) -> bool:
    """R9a 탭 · 걸러 보기 · 옆 탭(고르기 버튼): role=tab 이거나 segment · scale · po-tab · po-ftabs · seg 모양."""
    if _kind(rec) != "select":
        return False
    if rec["role"] == "tab":
        return True
    if _tokens(rec) & {"ui-segment", "scale"}:
        return True
    path = rec["path"]
    return any(tok in path for tok in ("po-tab", "po-ftabs", "seg"))


def _button_subject(rec: dict, kind: str | None) -> bool:
    if _is_pseudo(rec):
        return False
    if rec["role"] == "tab":
        return True
    if _tokens(rec) & HEIGHT_EXEMPT:
        return False
    if kind in BUTTON_KINDS:
        return True
    if kind == "select":
        toks = _tokens(rec)
        return bool(toks & {"qopt", "scale"}) or "seg" in rec["path"]
    return False


def tab_branch(line: str) -> str | None:
    """R9a 탭 위반 줄의 갈래(높이 · 선 · 모서리). 두 시험이 이 함수로 줄을 거른다."""
    head = line.rsplit(" — ", 1)[-1].split(" · ", 1)[0]
    return head if head in TAB_BRANCHES else None


def evaluate(screen: str, width: int, mode: str, states: dict[str, list[dict]]) -> dict[str, list[str]]:
    v: dict[str, list[str]] = defaultdict(list)
    base = states["base"]
    all_states = [(name, recs) for name, recs in states.items()]

    for state, recs in all_states:
        for rec in recs:
            k = _kind(rec)
            if k is None:
                v["V5-E1"].append(_line(screen, width, mode, state, rec,
                                      f"종류 없음(tag={rec['tag']}, class='{rec['cls']}')"))

    for state, recs in all_states:
        for rec in recs:
            sk = shadow.kinds(rec["shadow"])
            if "hard" in sk:
                v["V5-R3"].append(_line(screen, width, mode, state, rec, f"단단한 그림자 {rec['shadow']}"))
            if "soft" in sk:
                k = _kind(rec)
                if k is not None and k != "float":
                    v["V5-R4"].append(_line(screen, width, mode, state, rec, f"떠 있는 것 밖 번지는 그림자 {rec['shadow']}"))

    for rec in base:
        if _is_pseudo(rec):
            continue
        k = _kind(rec)
        if k not in BORDER_KINDS:
            continue
        bw = rec["bw"]
        wide = max(bw)
        # 카드 · 입력칸은 선이 있는 것만 잰다(바탕에 모서리만 있는 말풍선·안쪽 입력칸은 선 규칙 대상이 아니다).
        if k in {"card", "state", "navy", "cardlink", "input"} and wide == 0:
            continue
        if k in {"second", "iconbtn", "combo"} and wide == 0:
            v["V5-R1R2"].append(_line(screen, width, mode, "base", rec, "선 없음(1.5px --bd 여야 함)"))
            continue
        # 이 크롬은 1.5px 선을 계산값 1px 로 돌려준다(deviceScaleFactor 2 로 재도 1px). 그래서 1px 도 1.5px 규칙의 값으로 받는다.
        if wide not in (1.0, 1.5):
            v["V5-R1R2"].append(_line(screen, width, mode, "base", rec, f"선 굵기 {bw}"))
            continue
        # v3 종류 표 「상태 카드: 상태 색 1.5px 실선」 · 「남색 카드」 는 선 색이 --bd 가 아니다. 굵기만 잰다.
        if k in {"state", "navy"}:
            continue
        # 고른 기록은 R-STATE-1 의 --c-selected-line 선, 고르지 않은 기록은 --bd 선을 엄격히 본다.
        expect = SELECTED_LINE_RGB[mode] if rec.get("sel") else BD_RGB[mode]
        bad = [c for w, c in zip(bw, rec["bc"]) if w > 0 and c != expect]
        if bad:
            v["V5-R1R2"].append(_line(screen, width, mode, "base", rec, f"선 색 {bad[0]} (기대 {expect})"))

    # R14: 고르기 칸(콤보박스) 닫힌 칸의 바탕은 --field
    for rec in base:
        if _is_pseudo(rec) or _kind(rec) != "combo":
            continue
        expect_bg = FIELD_RGB[mode]
        if rec["bg"] != expect_bg:
            v["V5-R14"].append(_line(screen, width, mode, "base", rec, f"고르기 칸 바탕 {rec['bg']} (기대 {expect_bg})"))

    for rec in base:
        k = _kind(rec)
        if not _button_subject(rec, k):
            continue
        h, rad = rec["h"], rec["rad"]
        if min(abs(h - BUTTON_HEIGHTS[0]), abs(h - BUTTON_HEIGHTS[1])) >= BUTTON_HEIGHT_TOL:
            v["V5-R6R9a"].append(_line(screen, width, mode, "base", rec, f"버튼 높이 {h}px({BUTTON_HEIGHTS[0]}·{BUTTON_HEIGHTS[1]} 아님)"))
        if k in RADIUS_KINDS and abs(rad - BUTTON_RADIUS) > BUTTON_RADIUS_TOL:
            v["V5-R6R9a"].append(_line(screen, width, mode, "base", rec, f"버튼 모서리 {rad}px({BUTTON_RADIUS} 아님)"))

    # 같은 줄 버튼 높이(R6): 같은 부모 아래 세로 가운데가 2px 안에 모인 것끼리 한 줄로 본다.
    rows: dict[str, list[dict]] = defaultdict(list)
    for rec in base:
        k = _kind(rec)
        if _button_subject(rec, k):
            rows[rec["pid"]].append(rec)
    for pid, recs in rows.items():
        recs.sort(key=lambda r: r["y"] + r["h"] / 2)
        group: list[dict] = []
        for rec in recs:
            cy = rec["y"] + rec["h"] / 2
            if group and abs(cy - (group[0]["y"] + group[0]["h"] / 2)) > 2:
                _row_heights(v, screen, width, mode, group)
                group = []
            group.append(rec)
        _row_heights(v, screen, width, mode, group)

    # R8: 헤더 아이콘 버튼 한 쌍(종 · 톱니)
    head_icons = [r for r in base if r["head"] and _kind(r) == "iconbtn"]
    header_visible = any(r["head"] and r["tag"] == "header" for r in base)
    if header_visible:
        bells = [r for r in head_icons if "nb-btn" in _tokens(r)]
        gears = [r for r in head_icons if "ptop-gear" in _tokens(r)]
        others = [r for r in head_icons if r not in bells and r not in gears]
        if len(bells) != 1 or len(gears) != 1 or others:
            v["V5-R8"].append(f"{screen} {width}px {mode} base: 헤더 아이콘 버튼 — 종 {len(bells)} · 톱니 {len(gears)} · 그 밖 {len(others)}")
        for r in head_icons:
            if abs(r["w"] - 40) > TOL or abs(r["h"] - 40) > TOL:
                v["V5-R8"].append(_line(screen, width, mode, "base", r, f"아이콘 버튼 {r['w']}×{r['h']}(40×40 아님)"))
        if len(bells) == 1 and len(gears) == 1:
            b, g = bells[0], gears[0]
            # 좁은 폭에서 헤더가 줄을 바꾸면 두 단추가 같은 열에 세로로 선다: 그때는 세로 사이를 잰다.
            overlap_x = min(b["x"] + b["w"], g["x"] + g["w"]) - max(b["x"], g["x"])
            if overlap_x > 0:
                top, bottom = (b, g) if b["y"] <= g["y"] else (g, b)
                gap = bottom["y"] - (top["y"] + top["h"])
            else:
                left, right = (b, g) if b["x"] <= g["x"] else (g, b)
                gap = right["x"] - (left["x"] + left["w"])
            if abs(gap - 8) > TOL:
                v["V5-R8"].append(f"{screen} {width}px {mode} base: 종·톱니 사이 — {gap}px(8px 아님)")
        for r in base:
            if r["head"] and "ptop-theme" in _tokens(r):
                v["V5-R8"].append(_line(screen, width, mode, "base", r, "헤더에 테마 버튼이 남아 있음"))

    # R9: 숫자 원이 부모의 안쪽 경계(선 두께를 뺀 곳)에 4px 들여 앉고, 16px·10/600·모드별 색을 지킨다
    for rec in base:
        if _is_pseudo(rec) or _kind(rec) != "badge" or not rec["pr"]:
            continue
        px, py, pw, ph = rec["pr"]
        pbw = rec.get("pbw") or [0, 0, 0, 0]
        il, it = px + pbw[3], py + pbw[0]
        ir, ib = px + pw - pbw[1], py + ph - pbw[2]
        x, y, w, h = rec["x"], rec["y"], rec["w"], rec["h"]
        x2, y2 = x + w, y + h
        problems = []
        # 부모 선 위로 걸치거나 밖으로 나가면 안 된다(반올림 여유 0.5).
        if x < il - 0.5 or y < it - 0.5 or x2 > ir + 0.5 or y2 > ib + 0.5:
            problems.append(f"부모 안쪽 경계 벗어남 [{x},{y},{w},{h}] 안쪽 [{il},{it},{ir},{ib}]")
        top, right = y - it, ir - x2
        if abs(top - 4) > 1:
            problems.append(f"위 여백 {top}px(4 아님)")
        if abs(right - 4) > 1:
            problems.append(f"오른쪽 여백 {right}px(4 아님)")
        if abs(h - 16) > 0.5:
            problems.append(f"높이 {h}px(16 아님)")
        if w < 16 - 0.5:
            problems.append(f"폭 {w}px(최소 16 미만)")
        if abs(rec["fs"] - 10) > 0.1:
            problems.append(f"글자 {rec['fs']}px(10 아님)")
        if int(round(rec["fw"])) != 600:
            problems.append(f"글자 굵기 {rec['fw']}(600 아님)")
        expect = BADGE_RGB[mode]
        if rec["bg"] != expect["bg"]:
            problems.append(f"바탕 {rec['bg']} (기대 {expect['bg']})")
        if rec["color"] != expect["fg"]:
            problems.append(f"글자색 {rec['color']} (기대 {expect['fg']})")
        if problems:
            v["V5-R9"].append(_line(screen, width, mode, "base", rec, "숫자 원 — " + "; ".join(problems)))

    # R9a(2026-11-28 studio 최종 검사 규칙 4): 탭 · 걸러 보기는 높이 32 · 모서리 10, 선 1.5px --bd 는 바깥 상자(.po-ftabs · .ui-segmented)에만 두고 안쪽 탭은 선이 없다.
    for rec in base:
        if _is_pseudo(rec):
            continue
        tab = _tab_select(rec)
        outer = bool(_tokens(rec) & {"po-ftabs", "ui-segmented"})
        if not (tab or outer):
            continue
        if tab:
            if abs(rec["h"] - 32) > TOL:
                v["V5-R9a-tab"].append(_line(screen, width, mode, "base", rec, f"높이 · 탭 높이 {rec['h']}px(32 아님)"))
            if abs(rec["rad"] - 10) > 0.5:
                v["V5-R9a-tab"].append(_line(screen, width, mode, "base", rec, f"모서리 · 탭 모서리 {rec['rad']}px(10 아님)"))
        bw = rec["bw"]
        if outer:
            if max(bw) not in (1.0, 1.5):
                v["V5-R9a-tab"].append(_line(screen, width, mode, "base", rec, f"선 · 바깥 상자 선 {bw}(1.5px --bd 아님)"))
            else:
                expect = BD_RGB[mode]
                bad = [c for w, c in zip(bw, rec["bc"]) if w > 0 and c != expect]
                if bad:
                    v["V5-R9a-tab"].append(_line(screen, width, mode, "base", rec, f"선 · 바깥 상자 선 색 {bad[0]} (기대 {expect})"))
        elif max(bw) > 0:
            v["V5-R9a-tab"].append(_line(screen, width, mode, "base", rec, f"선 · 안쪽 탭에 선 {bw}(선은 바깥 상자에만)"))

    # v3 종류 표 「고르기 버튼: 베이지 선」 · v5 검사 기준 「10px 밖 버튼 모서리(R6 · R9a)」:
    # 탭 모양이 아닌 고르기 버튼도 선 1 · 1.5px, 모서리 10 이어야 한다.
    # 고른 기록의 선은 R-STATE-1 의 --c-selected-line, 고르지 않은 기록은 --bd 를 엄격히 본다.
    for rec in base:
        if _is_pseudo(rec) or _kind(rec) != "select" or _tab_select(rec):
            continue
        # 설정 토글 줄은 main 모양(상자 없는 줄)을 둔다(2026-11-28 사용자 확인).
        if "swrow" in _tokens(rec):
            continue
        settings = bool(_tokens(rec) & SETTINGS_SELECT)
        sel = bool(rec.get("sel"))
        problems = []
        bw = rec["bw"]
        wide = max(bw)
        if wide not in (1.0, 1.5):
            problems.append(f"선 굵기 {bw}(1.5px --bd 아님)")
        else:
            expect = SELECTED_LINE_RGB[mode] if sel else BD_RGB[mode]
            bad = [c for w, c in zip(bw, rec["bc"]) if w > 0 and c != expect]
            if bad:
                problems.append(f"선 색 {bad[0]} (기대 {expect})")
        if abs(rec["rad"] - 10) > 0.5:
            problems.append(f"모서리 {rec['rad']}px(10 아님)")
        if problems:
            if settings:
                v["V3-select-settings"].append(_line(screen, width, mode, "base", rec, "; ".join(problems)))
            else:
                v["V3-select"].append(_line(screen, width, mode, "base", rec, "; ".join(problems)))
        # 규칙 7(2026-11-28 studio 최종 검사): 고른 선택지는 --c-selected-bg 바탕 + --c-selected-line 선(R-STATE-1).
        if sel and not settings:
            r7 = []
            if rec["bg"] != SELECTED_BG_RGB[mode]:
                r7.append(f"고른 바탕 {rec['bg']} (기대 --c-selected-bg {SELECTED_BG_RGB[mode]})")
            if wide == 0:
                r7.append("선 없음(--c-selected-line 선이어야 함)")
            else:
                bad = [c for w, c in zip(bw, rec["bc"]) if w > 0 and c != SELECTED_LINE_RGB[mode]]
                if bad:
                    r7.append(f"고른 선 색 {bad[0]} (기대 --c-selected-line {SELECTED_LINE_RGB[mode]})")
            if r7:
                v["F-R7-select"].append(_line(screen, width, mode, "base", rec, "; ".join(r7)))

    # v3 글자 버튼 · 이름표 · 알림 줄: 상자 없음(글자 버튼은 바탕도 투명)
    for rec in base:
        if _is_pseudo(rec):
            continue
        k = _kind(rec)
        wide = max(rec["bw"])
        if k == "text" and (wide > 0 or _alpha(rec["bg"]) > 0):
            v["V3-text"].append(_line(screen, width, mode, "base", rec,
                                      f"글자 버튼인데 선 {rec['bw']} · 바탕 {rec['bg']}"))
        elif k in ("label", "notice") and wide > 0:
            v["V3-text"].append(_line(screen, width, mode, "base", rec, f"{k} 인데 선 {rec['bw']}"))

    # R5: 보조 버튼 올림은 선만 --text(바탕 · 그림자 그대로), 누름은 바탕 --surface. 비활성은 뺀다.
    # 같은 path 가 여럿일 수 있어(비활성·활성 쌍둥이) 요소 순번(seq)으로 기본 기록을 맞춘다.
    base_bg_seq = {r["seq"]: r["bg"] for r in base if r.get("seq") is not None and not _is_pseudo(r)}
    base_bg_path = {r["path"]: r["bg"] for r in base if not _is_pseudo(r)}
    for rec in states.get("hover", []):
        if _is_pseudo(rec) or rec["dis"] or _kind(rec) != "second":
            continue
        bad = [c for w, c in zip(rec["bw"], rec["bc"]) if w > 0 and c != TEXT_RGB[mode]]
        if bad:
            v["V5-R5"].append(_line(screen, width, mode, "hover", rec, f"올림 선 색 {bad[0]} (기대 {TEXT_RGB[mode]})"))
        seq = rec.get("seq")
        b0 = base_bg_seq.get(seq) if seq is not None else None
        if b0 is None:
            b0 = base_bg_path.get(rec["path"])
        if b0 is not None and rec["bg"] != b0:
            v["V5-R5"].append(_line(screen, width, mode, "hover", rec, f"올림 바탕 {rec['bg']} (기본 {b0})"))
        if rec["shadow"] != "none":
            v["V5-R5"].append(_line(screen, width, mode, "hover", rec, f"올림 그림자 {rec['shadow']}"))
    for rec in states.get("active", []):
        if _is_pseudo(rec) or rec["dis"] or _kind(rec) != "second":
            continue
        expect = SURFACE_RGB[mode]
        if rec["bg"] != expect:
            v["V5-R5"].append(_line(screen, width, mode, "active", rec, f"누름 바탕 {rec['bg']} (기대 {expect})"))

    # v3 종류 표 「누르는 카드: 카드 모양 + 올리면 남색 선」: 올림 선 색이 남색이다. 비활성은 뺀다.
    base_cardlink = {r["seq"] for r in base
                     if r.get("seq") is not None and not _is_pseudo(r) and _kind(r) == "cardlink"}
    for rec in states.get("hover", []):
        if _is_pseudo(rec) or rec["dis"] or _kind(rec) != "cardlink":
            continue
        seq = rec.get("seq")
        if seq is not None and seq not in base_cardlink:
            continue
        bw = rec["bw"]
        if max(bw) == 0:
            v["V3-cardlink"].append(_line(screen, width, mode, "hover", rec, "올림 선 없음(남색 선이어야 함)"))
            continue
        bad = [c for w, c in zip(bw, rec["bc"]) if w > 0 and c != NAVY_RGB[mode]]
        if bad:
            v["V3-cardlink"].append(_line(screen, width, mode, "hover", rec,
                                         f"올림 선 색 {bad[0]} (기대 남색 {NAVY_RGB[mode]})"))

    _card_rows(v, base, screen, width, mode)

    # R14: 화면에 보이는 기본 select
    for rec in base:
        if rec["tag"] == "select" and rec["w"] > 1 and rec["h"] > 1:
            v["V5-R14"].append(_line(screen, width, mode, "base", rec, f"보이는 select({rec['w']}×{rec['h']})"))

    # R18: 링 요소
    for state, recs in all_states:
        for rec in recs:
            if "ring" in _tokens(rec):
                v["V5-R18"].append(_line(screen, width, mode, state, rec, "링 표시(.ring)"))

    # F-R5: 한 칸에 세로로 놓인 라디오 카드는 모두 같은 폭. 가로로 놓인 세그먼트(role=radio)는 대상이 아니다.
    radios: dict[str, list[dict]] = defaultdict(list)
    for rec in base:
        if _is_pseudo(rec) or rec.get("role") != "radio":
            continue
        parent = rec["anc"][0] if rec.get("anc") else rec["pid"]
        radios[parent].append(rec)
    for recs in radios.values():
        if len(recs) < 2 or len({round(r["y"]) for r in recs}) < len(recs):
            continue
        ws = [r["w"] for r in recs]
        if max(ws) - min(ws) > TOL:
            v["F-R5"].append(_line(screen, width, mode, "base", recs[0],
                                  "라디오 카드 폭 " + " / ".join(f"{w:g}" for w in ws)))

    # F-R10: 왼쪽 메뉴 칸 글자는 칸 안에 들어온다(scrollWidth ≤ clientWidth).
    for rec in base:
        if _is_pseudo(rec) or not (_tokens(rec) & {"prail-item", "prail-new"}):
            continue
        sw, cw = rec.get("sw"), rec.get("cw")
        if sw is None or cw is None:
            continue
        if sw > cw:
            v["F-R10"].append(_line(screen, width, mode, "base", rec, f"글 넘침 scrollWidth {sw} > clientWidth {cw}"))

    return v


def _row_heights(v, screen, width, mode, group: list[dict]) -> None:
    if len(group) < 2:
        return
    hs = [r["h"] for r in group]
    if max(hs) - min(hs) > TOL:
        names = ", ".join(f"{r['cls'] or r['tag']}={r['h']}" for r in group)
        v["V5-R6R9a"].append(f"{screen} {width}px {mode} base: 같은 줄 버튼 높이 — {names}")


def _is_card(rec: dict) -> bool:
    if _is_pseudo(rec):
        return False
    return bool(_tokens(rec) & CARD_HINTS)


def _descendants(base: list[dict], card_path: str) -> list[dict]:
    return [r for r in base if card_path in r["anc"]]


def _card_rows(v, base: list[dict], screen: str, width: int, mode: str) -> None:
    """같은 줄 = 위 끝이 2px 안에 모인 카드들. 한 카드가 다른 카드를 품은 겹침은 같은 줄로 보지 않는다."""
    cards = [r for r in base if _is_card(r)]
    buckets: dict[int, list[dict]] = defaultdict(list)
    for r in cards:
        buckets[round(r["y"] / 2) * 2].append(r)
    for recs in buckets.values():
        row = [r for r in recs
               if not any(o is not r and (r["path"] in o["anc"] or o["path"] in r["anc"]) for o in recs)]
        row.sort(key=lambda r: r["x"])
        _card_row(v, base, screen, width, mode, row)


def _card_row(v, base, screen, width, mode, group: list[dict]) -> None:
    if len(group) < 2:
        return
    hs = [r["h"] for r in group]
    if max(hs) - min(hs) > TOL:
        names = ", ".join(f"{r['cls'] or r['tag']}={r['h']}" for r in group)
        v["V5-R10R12"].append(f"{screen} {width}px {mode} base: 같은 줄 카드 높이 — {names}")

    # R11: 같은 줄에서 같은 모양의 카드끼리 제목 글자 크기가 같다(다른 부품의 작은 이름표와 견주지 않는다).
    same: dict[str, list[tuple[dict, dict]]] = defaultdict(list)
    for card in group:
        if card.get("title"):
            same[card["cls"]].append((card, card["title"]))
    for group_cls, titles in same.items():
        fss = [round(t["fs"], 1) for _, t in titles]
        if len(fss) >= 2 and max(fss) - min(fss) > 0.5:
            names = ", ".join(f"{t['text'][:12]}={t['fs']}" for _, t in titles)
            v["V5-R10R12"].append(f"{screen} {width}px {mode} base: 같은 줄 카드 제목 크기({group_cls}) — {names}")

    # R12: 버튼이 있는 카드끼리 버튼 아래 선이 같다
    bottoms = []
    for card in group:
        btns = [d for d in _descendants(base, card["path"]) if not _is_pseudo(d) and _kind(d) in {"primary", "second"}]
        if btns:
            bottoms.append((card, max(b["y"] + b["h"] for b in btns)))
    ys = [round(y, 1) for _, y in bottoms]
    if len(ys) >= 2 and max(ys) - min(ys) > TOL:
        names = ", ".join(f"{c['cls'] or c['tag']}={y}" for c, y in bottoms)
        v["V5-R10R12"].append(f"{screen} {width}px {mode} base: 카드 버튼 아래 선 — {names}")
