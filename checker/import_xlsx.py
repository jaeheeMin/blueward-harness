"""고객이 산출물 엑셀에 채운 칸을 작업본(md)으로 되가져온다(#1123).

산출(`checker.export`)은 작업본 → 고객 양식 xlsx 한 방향이다. 고객이 엑셀에 채운 칸(처리일자·승인, 예정일·상태, Test 결과 등)은
다음 판을 산출할 때 작업본에 없어 빈칸으로 덮였다. 이 모듈은 **이전 판 xlsx** 에서 그 칸을 읽어 작업본 표에 적는다. 값이 작업본에
들어가므로 새 판을 산출하면 그 칸이 그대로 나오고, 작업본·산출물 대조(`checker.export_drift`, #1125)도 같다고 본다.

어느 칸을 가져오는지는 양식 지도(`templates/forms/<양식>.yaml`)의 표 키 `되가져오기` 가 정한다. 이 모듈에 양식 고유 이름은 없다.

    되가져오기:
      키: [Request NO]          행을 맞추는 열(이 표 `열` 의 이름). 둘 이상이면 모두 같아야 같은 행이다
      열: [처리일자, 승인]      고객이 채우는 열(이 표 `열` 의 이름). 엑셀의 이 칸 값을 작업본의 같은 열에 적는다

- 반복 견본 시트(`반복: true`, #830)의 표는 작업본 소절 `### <양식> · <견본> · <ID>` 마다 엑셀의 시트 `<ID>` 에서 읽는다.
- 작업본 표에 `열` 의 열이 없으면 표 끝에 그 열을 더한다. 키 열이 없으면 맞출 수 없어 검사 불능(`unchecked`)이다.
- 엑셀 칸이 비었는데 작업본에 값이 있으면 작업본 값을 둔다(`kept`). 엑셀이 지운 것인지 작업본을 나중에 고친 것인지 가리지 못한다.
- 키가 작업본에 없는 엑셀 행, 키가 빈 행, 키가 둘 이상인 행은 버리지 않고 `unmatched` 로 알린다. 작업본에 없는 반복 시트도 같다.
- 수식 칸은 가져오지 않고 `unmatched` 에 사유와 함께 싣는다.
- 지도가 가져오지 않는 칸 — 시트 `비우기` 범위와 `행_금지` 표(사람 정보, #1126) — 에 값이 있으면 **값은 싣지 않고** 칸·행 수만
  `not_carried` 로 알린다. 새 판에서 그 칸은 빈칸이 된다. `행_금지` 표는 `되가져오기` 를 둘 수 없다(지도 오류).

종료코드와 stdout(JSON 한 줄)
    0  `ok`       가져올 값을 모두 맞췄고 알릴 것이 없다. 작업본을 고쳤다(--check 면 쓰지 않고 `changes` 만).
    3  `warning`  작업본을 고쳤지만(--check 면 고칠 수 있지만) `unmatched`·`kept`·`not_carried`·`unchecked` 가 있다.
    2  `error`    지도·작업본·엑셀을 읽지 못함. 아무것도 쓰지 않는다. 검사 불능이지 통과도 위반도 아니다.
    지도에 `되가져오기` 표가 하나도 없으면 가져올 칸은 없지만 `not_carried`(새 판에서 빈칸이 될 고객 값)는 알려야 하므로 3 이고,
    `unchecked` 에 그 사유를 싣는다(Role 처럼 고객 칸이 사람 행뿐인 양식).

    python -P -m checker.import_xlsx --workbook <작업본 md> --form <양식> --from <이전 판 xlsx> --root <저장소> [--check]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import tempfile
from pathlib import Path

from checker import export
from checker.export import ExportError, norm

IMPORT_BACK = "되가져오기"
_KEYS = {"키", "열"}
EXIT_OK, EXIT_ERROR, EXIT_WARNING = 0, 2, 3


# ---------------------------------------------------------------- 지도

def map_problems(t: dict) -> list[str]:
    """표의 `되가져오기` 오류(지도 오류). `export.table_key_problems` 가 부른다."""
    spec = t.get(IMPORT_BACK)
    if spec is None:
        return []
    if not isinstance(spec, dict):
        return [f"`{IMPORT_BACK}` 는 {{키: [열 이름…], 열: [열 이름…]}} 사전이어야 한다"]
    out: list[str] = []
    stray = [str(k) for k in spec if k not in _KEYS]
    if stray:
        out.append(f"`{IMPORT_BACK}` 에 모르는 키가 있다: {', '.join(stray)}(쓸 수 있는 키: 키, 열)")
    cols = [norm(str(k)) for k in (t.get("열") or {})] if isinstance(t.get("열"), dict) else []
    got: dict[str, list[str]] = {}
    for key in ("키", "열"):
        v = spec.get(key)
        if not isinstance(v, list) or not v or not all(isinstance(x, str) and x.strip() for x in v):
            out.append(f"`{IMPORT_BACK}.{key}` 는 열 이름 목록이어야 한다")
            continue
        got[key] = [norm(x) for x in v]
        missing = [x for x in got[key] if x not in cols]
        if missing:
            out.append(f"`{IMPORT_BACK}.{key}` 의 {', '.join(missing)} 이 이 표의 `열` 에 없다(열: {', '.join(cols)})")
        if len(set(got[key])) != len(got[key]):
            out.append(f"`{IMPORT_BACK}.{key}` 에 같은 열이 두 번 있다")
    both = set(got.get("키", [])) & set(got.get("열", []))
    if both:
        out.append(f"`{IMPORT_BACK}` 의 {', '.join(sorted(both))} 이 키와 열에 함께 있다")
    if t.get(export.ROWS_FORBIDDEN):
        out.append(f"`{export.ROWS_FORBIDDEN}` 표는 `{IMPORT_BACK}` 를 둘 수 없다(작업본에 행을 쓰지 않는 표다)")
    if t.get("여러_줄") == "행":
        out.append(f"`여러_줄: 행` 표는 `{IMPORT_BACK}` 를 둘 수 없다(작업본 한 행이 엑셀 여러 행으로 나가 맞출 수 없다)")
    return out


def _back_spec(t: dict) -> tuple[list[str], list[str]] | None:
    spec = t.get(IMPORT_BACK)
    if not isinstance(spec, dict):
        return None
    return [norm(x) for x in spec["키"]], [norm(x) for x in spec["열"]]


# ---------------------------------------------------------------- 값 모양

def cell_text(value) -> str:
    """엑셀 칸 값 → 작업본에 적을 글자. 산출이 같은 칸으로 다시 쓰는 모양으로 맞춘다(날짜 `YYYY-MM-DD`, 정수는 소수점 없이)."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, dt.datetime):
        if value.time() == dt.time(0, 0):
            return value.date().isoformat()
        return value.strftime("%Y-%m-%d %H:%M") if value.second == 0 else value.isoformat(sep=" ")
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, dt.time):
        return value.strftime("%H:%M") if value.second == 0 else value.isoformat()
    if isinstance(value, float):
        if value == int(value) and abs(value) < 1e15:
            return str(int(value))
        return repr(value)
    return str(value).replace("\r\n", "\n").replace("\r", "\n").strip()


def _key_text(text: str) -> str:
    """키 비교용. 작업본 `12` 와 엑셀 숫자 12(`12.0`)를 같게 본다."""
    t = norm(text)
    return t.split(".")[0] if re.fullmatch(r"-?\d+\.0+", t) else t


def _md_cell(text: str) -> str:
    """작업본 표 칸에 넣을 모양(줄바꿈 → `<br>`, `|` → `\\|`)."""
    return text.replace("\n", "<br>").replace("|", "\\|")


def _md_plain(cell: str) -> str:
    """작업본 표 칸(`_split_row` 결과) → 엑셀과 비교할 글자."""
    return export._BR.sub("\n", export._clean(cell)).strip()


# ---------------------------------------------------------------- 엑셀 읽기

class _Book:
    """openpyxl 읽기 전용 통합 문서에서 필요한 시트만 한 번씩 읽는다."""

    def __init__(self, path: Path):
        import openpyxl

        try:
            self.wb = openpyxl.load_workbook(path, read_only=True, data_only=False)
        except Exception as e:  # zip·XML 이 깨졌거나 xlsx 가 아니다
            raise ExportError(f"이전 판 엑셀 {path} 를 읽지 못했다({type(e).__name__}: {e})") from None
        self.names = [norm(n) for n in self.wb.sheetnames]
        self._real = dict(zip(self.names, self.wb.sheetnames))
        self._cache: dict[str, dict[tuple[int, int], object]] = {}

    def has(self, sheet: str) -> bool:
        return norm(sheet) in self._real

    def cells(self, sheet: str) -> dict[tuple[int, int], object]:
        """{(행, 열 번호): 값} — 값이 있는 칸만."""
        key = norm(sheet)
        if key not in self._cache:
            out: dict[tuple[int, int], object] = {}
            for row in self.wb[self._real[key]].iter_rows():
                for c in row:
                    v = getattr(c, "value", None)
                    if v is None or (isinstance(v, str) and not v.strip()):
                        continue
                    out[(c.row, c.column)] = v
            self._cache[key] = out
        return self._cache[key]


def _is_formula(v) -> bool:
    return isinstance(v, str) and v.startswith("=") and len(v) > 1


# ---------------------------------------------------------------- 작업본 고치기

def _locate(lines: list[str], form: str, sheet: str, table: str) -> tuple[int, int] | None:
    """작업본 줄들에서 `### <form> · <sheet>` 안 `#### <table>` 의 표 줄 범위 [시작, 끝). 표가 없으면 None."""
    start = next((i for i, l in enumerate(lines) if re.match(r"^##\s+양식 항목\s*$", l)), None)
    if start is None:
        return None
    cur = None
    sub = None
    i = start + 1
    while i < len(lines):
        l = lines[i]
        if re.match(r"^##\s", l):
            break
        hm = re.match(r"^###\s+(.+?)\s*$", l)
        if hm:
            parts = hm.group(1).split("·")
            cur = (norm(parts[0]), norm("·".join(parts[1:]))) if len(parts) >= 2 else None
            sub = None
        elif re.match(r"^####\s+(.+?)\s*$", l):
            sub = norm(re.match(r"^####\s+(.+?)\s*$", l).group(1))
        elif cur == (form, sheet) and sub == table and l.lstrip().startswith("|"):
            j = i
            while j < len(lines) and lines[j].lstrip().startswith("|"):
                j += 1
            return i, j
        i += 1
    return None


def _raw_cells(line: str) -> list[str]:
    """표 줄 → 칸들. `export._split_row` 와 같이 나누되 `\\|` 를 풀지 않는다(다시 쓸 때 그대로 둔다)."""
    t = line.strip()
    t = t[1:] if t.startswith("|") else t
    t = t[:-1] if t.endswith("|") and not t.endswith("\\|") else t
    return [c.strip() for c in re.split(r"(?<!\\)\|", t)]


def _plain(raw: str) -> str:
    """작업본 표 칸(날 글자) → 엑셀과 비교할 글자."""
    return _md_plain(raw.replace("\\|", "|"))


def _render_row(cells: list[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def _append_cells(line: str, cells: list[str]) -> str:
    """표 줄 끝에 칸을 더한다. 나머지 글자는 건드리지 않는다(작업본 diff 를 바뀐 칸으로만 줄인다)."""
    t = line.rstrip()
    if not t.endswith("|") or t.endswith("\\|"):
        t += " |"
    if "| " not in t and " |" not in t:  # `|---|---|` 처럼 칸 사이 공백이 없는 줄은 같은 모양으로 붙인다
        return t + "".join(f"{c}|" for c in cells)
    return t + "".join(f" {c} |" for c in cells)


# ---------------------------------------------------------------- 계획

def _md_targets(fmap: dict, sections: dict) -> list[tuple[str, dict, str]]:
    """작업본 시트 이름 → (작업본 시트 이름, 지도 시트 항목, 엑셀 시트 이름)."""
    from checker import sheet_repeat

    map_sheets = {norm(s["이름"]): s for s in fmap["시트"]}
    out = []
    for key in sections:
        if key in map_sheets:
            out.append((key, map_sheets[key], key))
        else:
            got = sheet_repeat.resolve(map_sheets, key)
            if got is not None:
                out.append((key, got[0], got[1]))
    return out


def plan(form: str, fmap: dict, md_text: str, book: _Book) -> dict:
    """가져올 값과 알릴 것을 모은다. 작업본 텍스트를 고친 결과(`text`)도 함께 낸다."""
    sections = export.parse_spec(md_text).get(form)
    if sections is None:
        raise ExportError(f"작업본에 양식 {form!r} 소절(`### {form} · <시트>`)이 없다", form=form)
    lines = re.split(r"\r\n|\n|\r", md_text)
    newline = "\r\n" if "\r\n" in md_text else "\n"
    changes: list[dict] = []
    kept: list[dict] = []
    unmatched: list[dict] = []
    unchecked: list[dict] = []
    added_cols: list[dict] = []
    seen_sheets: set[str] = set()
    if not any(_back_spec(t) for s in fmap["시트"] for t in (s.get("표") or [])):
        unchecked.append({"sheet": "", "table": "", "reason": (
            f"양식 지도에 `{IMPORT_BACK}` 가 있는 표가 없어 가져온 칸이 없다 — 고객 칸을 작업본으로 가져오려면 Project Repository 담당자에게 "
            f"지도의 그 표에 `{IMPORT_BACK}: {{키: [...], 열: [...]}}` 를 더해 달라고 한다")})

    targets = _md_targets(fmap, sections)
    for md_sheet, smap, xl_sheet in targets:
        seen_sheets.add(norm(xl_sheet))
        for t in smap.get("표") or []:
            spec = _back_spec(t)
            if spec is None:
                continue
            keys, cols = spec
            tname = norm(t["이름"])
            letters = {norm(k): str(v) for k, v in (t.get("열") or {}).items()}
            if not book.has(xl_sheet):
                unchecked.append({"sheet": xl_sheet, "table": tname, "reason": f"이전 판 엑셀에 시트 {xl_sheet!r} 이 없다 — 이번 판에 새로 생긴 시트면 가져올 값이 없다"})
                continue
            cells = book.cells(xl_sheet)
            start = int(t["시작_행"])
            end = start + int(t["최대_행"]) - 1 if t.get("최대_행") is not None else max([r for r, _ in cells] + [start])
            # 엑셀 행 읽기
            xl_rows: dict[tuple[str, ...], list[tuple[int, dict[str, object]]]] = {}
            for rn in range(start, end + 1):
                kv = tuple(_key_text(cell_text(cells.get((rn, export.col2n(letters[k]))))) for k in keys)
                vals = {c: cells.get((rn, export.col2n(letters[c]))) for c in cols}
                if not all(kv):
                    if not any(v is not None for v in vals.values()):
                        continue
                    unmatched.append({"sheet": xl_sheet, "table": tname, "row": rn, "key": dict(zip(keys, kv)),
                                      "values": {c: cell_text(v) for c, v in vals.items() if v is not None},
                                      "reason": "키 칸이 비어 있어 작업본 행과 맞추지 못했다"})
                    continue
                xl_rows.setdefault(kv, []).append((rn, vals))
            # 작업본 표
            loc = _locate(lines, form, md_sheet, tname)
            if loc is None:
                for kv, hits in xl_rows.items():
                    for rn, vals in hits:
                        if not any(v is not None for v in vals.values()):
                            continue
                        unmatched.append({"sheet": xl_sheet, "table": tname, "row": rn, "key": dict(zip(keys, kv)),
                                          "values": {c: cell_text(v) for c, v in vals.items() if v is not None},
                                          "reason": f"작업본에 `#### {tname}` 표가 없다"})
                continue
            a, b = loc
            header = [norm(c) for c in _raw_cells(lines[a])]
            no_key = [k for k in keys if k not in header]
            if no_key:
                unchecked.append({"sheet": xl_sheet, "table": tname, "reason": f"작업본 표에 키 열 {', '.join(no_key)} 이 없어 행을 맞추지 못했다"})
                continue
            width = len(header)
            raw_rows = [_raw_cells(lines[j]) for j in range(a + 2, b)]
            rows = [(r + [""] * width)[:width] for r in raw_rows]
            new_cols = [c for c in cols if c not in header]
            if new_cols:
                header = header + new_cols
                rows = [r + [""] * len(new_cols) for r in rows]
            edited: set[int] = set()
            md_index: dict[tuple[str, ...], list[int]] = {}
            for i, r in enumerate(rows):
                kv = tuple(_key_text(_plain(r[header.index(k)])) for k in keys)
                if all(kv):
                    md_index.setdefault(kv, []).append(i)
            for kv, hits in xl_rows.items():
                key = dict(zip(keys, kv))
                where = md_index.get(kv, [])
                hits = [h for h in hits if any(v is not None for v in h[1].values())] if len(hits) > 1 or len(where) != 1 else hits
                if not hits:
                    continue  # 고객 칸이 빈 행은 맞추지 못해도 가져올 것이 없다
                if len(hits) > 1 or len(where) != 1:
                    why = (f"엑셀에 같은 키 행이 {len(hits)}개다({', '.join(str(h[0]) for h in hits)}행)" if len(hits) > 1
                           else "작업본에 같은 키 행이 둘 이상이다" if where else "작업본에 이 키의 행이 없다")
                    for rn, vals in hits:
                        unmatched.append({"sheet": xl_sheet, "table": tname, "row": rn, "key": key,
                                          "values": {c: cell_text(v) for c, v in vals.items() if v is not None}, "reason": why})
                    continue
                rn, vals = hits[0]
                i = where[0]
                for c in cols:
                    v = vals[c]
                    old = _plain(rows[i][header.index(c)])
                    if v is None:
                        if old:
                            kept.append({"sheet": xl_sheet, "table": tname, "row": rn, "key": key, "column": c, "value": old,
                                         "reason": "엑셀 칸이 비어 있어 작업본 값을 그대로 둔다"})
                        continue
                    if _is_formula(v):
                        unmatched.append({"sheet": xl_sheet, "table": tname, "row": rn, "key": key, "values": {c: v},
                                          "reason": "수식 칸이라 가져오지 않았다"})
                        continue
                    new = cell_text(v)
                    if new == old:
                        continue
                    changes.append({"sheet": xl_sheet, "table": tname, "row": rn, "key": key, "column": c, "old": old, "new": new})
                    rows[i][header.index(c)] = _md_cell(new)
                    edited.add(i)
            if edited:
                out = list(lines[a: b])
                if new_cols:
                    added_cols.append({"sheet": xl_sheet, "table": tname, "columns": new_cols})
                    out[0] = _append_cells(out[0], new_cols)
                    out[1] = _append_cells(out[1], ["---"] * len(new_cols))
                for i in range(len(rows)):
                    if i in edited or len(raw_rows[i]) != width:
                        out[i + 2] = _render_row(rows[i])  # 고친 줄(셀 수가 틀렸던 줄도 머리글에 맞춘다)
                    elif new_cols:
                        out[i + 2] = _append_cells(out[i + 2], [""] * len(new_cols))
                lines[a: b] = out

    # 작업본에 없는 반복 시트(지운 Test Case 등)에 고객 값이 남아 있으면 알린다
    repeats = [s for s in fmap["시트"] if s.get("반복") is True]
    fixed = {norm(s["이름"]) for s in fmap["시트"]} | {norm(x) for s in repeats for x in (s.get("빼기") or [])}
    for name in book.names:
        if name in seen_sheets or name in fixed or not repeats:
            continue
        for smap in repeats:
            for t in smap.get("표") or []:
                spec = _back_spec(t)
                if spec is None:
                    continue
                keys, cols = spec
                letters = {norm(k): str(v) for k, v in (t.get("열") or {}).items()}
                cells = book.cells(name)
                col_ns = {export.col2n(letters[c]) for c in cols}
                n = sum(1 for (r, c) in cells if c in col_ns and r >= int(t["시작_행"]))
                if n:
                    unmatched.append({"sheet": name, "table": norm(t["이름"]), "cells": n,
                                      "reason": f"작업본에 `### {form} · {norm(smap['이름'])} · {name}` 소절이 없어 고객 값 {n}칸을 가져오지 못했다"})

    not_carried = _not_carried(fmap, targets, book)
    text = newline.join(lines)
    return {"changes": changes, "kept": kept, "unmatched": unmatched, "unchecked": unchecked,
            "not_carried": not_carried, "added_columns": added_cols, "text": text, "changed": text != md_text}


def _not_carried(fmap: dict, targets: list[tuple[str, dict, str]], book: _Book) -> list[dict]:
    """지도가 가져오지 않는 칸(`비우기`, `행_금지` 표)에 값이 있는 곳. 값은 싣지 않는다(사람 정보일 수 있다)."""
    from checker import blank_template

    out: list[dict] = []
    pairs = [(xl, smap) for _, smap, xl in targets]
    for s in fmap["시트"]:  # 작업본에 소절이 없는 시트도 산출에서 비워진다(반복 견본은 복제본만 본다)
        if s.get("반복") is not True and norm(s["이름"]) not in {norm(x) for x, _ in pairs}:
            pairs.append((norm(s["이름"]), s))
    for xl, smap in pairs:
        if not book.has(xl):
            continue
        cells = None
        for rng in smap.get("비우기") or []:
            cells = cells if cells is not None else book.cells(xl)
            c1, r1, c2, r2 = blank_template.parse_range(rng)
            n = sum(1 for (r, c) in cells if r1 <= r <= r2 and c1 <= c <= c2)
            if n:
                out.append({"sheet": xl, "range": rng, "cells": n,
                            "reason": f"`비우기` 범위라 가져오지 않는다 — 새 판에서 {n}칸이 빈칸이 된다"})
        for t in smap.get("표") or []:
            if not t.get(export.ROWS_FORBIDDEN):
                continue
            cells = cells if cells is not None else book.cells(xl)
            col_ns = {export.col2n(str(v)) for v in (t.get("열") or {}).values()}
            start = int(t["시작_행"])
            last = start + int(t["최대_행"]) - 1 if t.get("최대_행") is not None else 10**7
            rows = {r for (r, c) in cells if c in col_ns and start <= r <= last}
            if rows:
                out.append({"sheet": xl, "table": norm(t["이름"]), "rows": len(rows),
                            "reason": f"`{export.ROWS_FORBIDDEN}` 표({t[export.ROWS_FORBIDDEN]})라 가져오지 않는다 — 새 판에서 {len(rows)}행이 빈칸이 된다"})
    return out


# ---------------------------------------------------------------- 진입점

def _write_atomic(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".import_xlsx_", suffix=".md")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def run(workbook: Path, form: str, src: Path, root: Path, check_only: bool) -> tuple[int, dict]:
    form = export.resolve_form(root, form)
    fmap, _ = export.load_map(root, form)
    if "시트" not in fmap:
        raise ExportError("pptx 양식은 되가져오기를 하지 않는다(xlsx 양식만)", form=form)
    if export.is_srs_map(fmap):
        raise ExportError("원본이 SRS 인 양식은 되가져오기를 하지 않는다(작업본 `## 양식 항목` 양식만)", form=form)
    md = export._inside(root, workbook.resolve(), "작업본", form)
    if src.suffix.lower() != ".xlsx":
        raise ExportError(f"--from {src} 은 .xlsx 가 아니다", form=form)
    if not src.is_file():
        raise ExportError(f"--from {src} 파일이 없다", form=form)
    try:
        with open(md, encoding="utf-8", newline="") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise ExportError(f"작업본 {workbook} 를 읽지 못했다: {e}", form=form) from None
    book = _Book(src)
    got = plan(form, fmap, text, book)
    if got["changed"] and not check_only:
        _write_atomic(md, got["text"])
    flagged = bool(got["unmatched"] or got["kept"] or got["not_carried"] or got["unchecked"])
    report = {
        "status": "warning" if flagged else "ok",
        "form": form,
        "workbook": md.relative_to(root.resolve()).as_posix(),
        "from": str(src),
        "written": bool(got["changed"] and not check_only),
        **{k: got[k] for k in ("changes", "added_columns", "kept", "unmatched", "unchecked", "not_carried")},
    }
    if check_only:
        report["next"] = "작업본을 고치지 않았다. `changes` 를 사람에게 보이고 확인받은 뒤 --check 없이 다시 돈다."
    elif got["changed"]:
        report["next"] = "작업본을 고쳤다. 새 판으로 산출하기 전에 바뀐 줄을 git diff 로 확인한다."
    else:
        report["next"] = "가져올 새 값이 없어 작업본을 고치지 않았다."
    return (EXIT_WARNING if flagged else EXIT_OK), report


def _error(reason: str, form: str = "", sheet: str = "", item: str = "") -> dict:
    return {
        "status": "error",
        "written": False,
        "problems": [{"form": form, "sheet": sheet, "item": item, "reason": reason}],
        "next": "다음: 읽지 못한 원인을 고친 뒤 다시 돈다. 작업본을 고치지 않았다 — 가져오기를 못 한 것이지 가져올 값이 없는 것이 아니다.",
    }


def main(argv: list[str] | None = None) -> int:
    export._force_utf8()
    parser = argparse.ArgumentParser(
        prog="python -m checker.import_xlsx",
        description="이전 판 산출물 xlsx 에서 고객이 채운 칸(지도 `되가져오기`)을 작업본(md)으로 가져온다(#1123)",
    )
    parser.add_argument("--workbook", type=Path, required=True, help="작업본 md")
    parser.add_argument("--form", required=True, help="양식 지도 이름(templates/forms/<이름>.yaml)")
    parser.add_argument("--from", dest="src", type=Path, required=True, help="고객이 채운 이전 판 산출물 xlsx")
    parser.add_argument("--root", type=Path, required=True, help="Project Repository 루트")
    parser.add_argument("--check", action="store_true", help="작업본을 고치지 않고 바뀔 값만 보인다")
    args = parser.parse_args(argv)
    try:
        root = args.root.resolve()
        if not root.is_dir():
            raise ExportError(f"--root {args.root} 가 폴더가 아니다")
        code, report = run(args.workbook, args.form, args.src, root, args.check)
    except ExportError as e:
        code, report = EXIT_ERROR, _error(e.reason, e.form, e.sheet, e.item)
    except Exception as e:  # 예상하지 못한 오류도 검사 불능(2)이다
        code, report = EXIT_ERROR, _error(f"예상하지 못한 오류({type(e).__name__}): {e}")
    sys.stdout.write(json.dumps(report, ensure_ascii=False) + "\n")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
