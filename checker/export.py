"""작업본(md)의 `## 양식 항목` 을 고객사 양식 xlsx 로 산출한다(#192).

`/harness:spec` 이 만든 작업본과 양식 지도(`templates/forms/<양식>.yaml`, 형식 정본은
`plugins/harness/skills/spec/form-map.md`)를 읽어 지도의 `템플릿` xlsx 복사본에 값을 채운다.

쓰기는 openpyxl 을 쓰지 않는다. load→save 는 도형·그림·인쇄 설정·calcChain 을 잃는다. 대신
zip 수준에서 바뀐 시트의 XML 만 고치고 나머지 항목은 같은 순서로 그대로 복사한다. XML 은
정규식·문자열로만 다룬다(`xml.etree` 는 이름공간 접두어를 바꾼다).

종료코드
    0  산출함.
    1  거부. 작업본이 덜 채워졌거나(필수 `미정`, `최대_행` 초과, 짝 행 수 불일치 …) 파일을
       쓸 수 없다(이미 있음, 금지 문자, 파일명 패턴). 아무 파일도 쓰지 않는다.
    2  읽지 못함. 작업본·지도·템플릿을 못 읽거나 작업본이 지도에 없는 것을 가리킨다.
       검사 불능이지 통과도 위반도 아니다.
    3  산출했으나 경고가 있다(#228). 표 값이 템플릿 드롭다운 목록 밖이다. 파일은 썼고 stdout 의
       `status` 는 `warning`, `warnings` 에서 `type: dropdown` 이 목록 밖 값이다(행·열·값·허용 값).
       허용 값을 읽지 못해 검사하지 못한 칸은 `type: dropdown-unchecked` 경고로 알리고 종료코드는 3 이다.
       날짜 서식 칸에 YYYY-MM-DD 가 아닌 값이 글자로 들어가면 `type: date-text` 경고(칸·값)를 내고 종료코드는 3 이다(#577).
       칸 이름이 날짜 자리가 아니면(예: 주요내용) 템플릿 서식 문제라 `cause: template` 으로 가른다(#1128).
       쓴 셀이 엑셀 행 높이 상한(409pt)을 넘어 잘릴 것으로 추정되면 `type: cell-too-tall` 경고(행·열·REQ·추정
       줄 수)를 내고 종료코드는 3 이다(내용이 잘려 보이는 건 산출물 품질 문제라 파일은 쓰되 고치라고 알린다).
       지도 표의 `근거_열` 이 비었거나 `확인 필요` 가 남은 행은 `type: basis-missing` 경고이고 종료코드는 3 이다(#1127).
       지도 최상위 `드롭다운_위반: 거부` 면 `type: dropdown` 은 경고가 아니라 거부(1)의 problems 로 간다(#1127).
       지도 반복 시트의 `목록_대조` 가 틀리면(목록 행·견본 소절 짝, ID 와 번호 열, 모듈) 거부(1)다(`checker.list_match`).

화면 그림(#335 C2, `checker.screen_draw`): 지도 시트의 `화면:` 영역에 작업본 `#### <화면> 그림` 을 셀·병합으로 그린다.
그림이 영역을 넘거나 영역 안에 값이 남아 있으면 거부(1), 지도에 없는 그림 이름·소절·표 머리와 병합 겹침은 읽지 못함(2).

화면 캡처(#348, `checker.screen_capture`): 지도 `화면:` 의 `캡처:` 영역에 작업본 `#### <화면> 캡처` 의 PNG 를 비율대로 넣고 번호별 설명을 설명 칸에 쓴다.
그림 파일이 없거나 옛 판이거나 너무 줄여야 하거나 설명 칸이 모자라면 거부(1). 그림 파트는 zip 조립 단계에서 붙인다.

원본이 SRS 인 지도(표에 `원본: SRS`)는 `## 양식 항목` 이 아니라 SRS.md 의 `## 요구사항` 표와
`### REQ-xxx` 상세 절을 읽는다(`--form <지도>` 와 `--spec <SRS.md>`). `--check` 는 파일을 쓰지 않고
같은 보고만 낸다. `--list-values` 는 지도 템플릿의 드롭다운 허용 값을 열별로 JSON 으로 낸다.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import io
import json
import os
import posixpath
import re
import subprocess
import sys
import unicodedata
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape, unescape

import yaml

from checker.xlsx_validation import ListReader
from checker.xlsx_validation import find as find_validation

EXIT_OK = 0
EXIT_REJECTED = 1
EXIT_ERROR = 2
EXIT_WARNING = 3

FORBIDDEN_NAME_CHARS = '\\/:*?"<>|'
UNDECIDED = "미정"
NOT_APPLICABLE = "해당 없음"

_BR = re.compile(r"<br\s*/?>", re.IGNORECASE)
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _is_iso_date(text: str) -> bool:
    if not _DATE.match(text):
        return False
    try:
        dt.date.fromisoformat(text)
    except ValueError:
        return False
    return True


# 머리글·항목 이름이 날짜 자리로 보이는지(#1128). 날짜 서식 칸인데 이름이 날짜가 아니면(예: 변경이력의 주요내용) 값이 아니라
# 템플릿 칸 서식이 어긋난 것이라, 작업본을 YYYY-MM-DD 로 고치라고 하면 틀린 안내가 된다.
_DATE_NAME = re.compile(r"일자|날짜|일시|기한|date|(?<!파)일(?![가-힣])", re.IGNORECASE)


def _date_like_name(name: str) -> bool:
    return bool(_DATE_NAME.search(name or ""))
_INT = re.compile(r"^(0|-?[1-9]\d{0,14})$")
_CTRL = re.compile("[" + chr(0) + "-" + chr(8) + chr(0xB) + chr(0xC) + chr(0xE) + "-" + chr(0x1F) + chr(0xFFFE) + chr(0xFFFF) + chr(0xD800) + "-" + chr(0xDFFF) + "]")  # XML 1.0 에 못 넣는 문자
MAX_CELL_CHARS = 32767
EXTRA_PREFIX = "@"  # 작업본에만 있는 열(`md_전용`·펼침 `표시.열`)의 행 키 접두어. 엑셀 열 문자(A~ZZZ)와 겹치지 않는다
SRS_NEXT_STEP_COL = "다음 단계"  # SRS 요구사항 표의 엔진 기본 md 전용 열(개발/설정/표준/미정). 다음 단계 값은 엑셀로 쓰지 않는다. 값 검사는 `checker/pairing.py` 의 `NEXT_STEPS` 가 한다(#567).


class ExportError(Exception):
    """읽지 못함(종료코드 2)."""

    too_long = False

    def __init__(self, reason: str, form: str = "", sheet: str = "", item: str = ""):
        super().__init__(reason)
        self.reason, self.form, self.sheet, self.item = reason, form, sheet, item


class SrsPartMissing(ExportError):
    """SRS 에 `## 요구사항` 절이나 그 표가 없다. 필수 절 검사(required_sections)가 따로 말하는 일이다."""


class CellTooLong(ExportError):
    """셀 하나에 못 담는 길이. 거부(종료코드 1)로 바꿔 알린다."""

    too_long = True


def norm(text: str) -> str:
    """form-map.md 의 정규화: 앞뒤 공백 제거, 줄바꿈·연속 공백은 공백 하나로, 한글은 NFC(macOS 의 NFD 로 쓴 이름도 같게)."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(text))).strip()


# ---------------------------------------------------------------- 열 문자

def col2n(col: str) -> int:
    n = 0
    for ch in col:
        n = n * 26 + ord(ch) - 64
    return n


def n2col(n: int) -> str:
    out = ""
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def split_ref(ref: str) -> tuple[str, int]:
    m = re.fullmatch(r"([A-Z]+)(\d+)", ref)
    if not m:
        raise ExportError(f"셀 위치 {ref!r} 의 모양이 틀렸다")
    return m.group(1), int(m.group(2))


# ---------------------------------------------------------------- 시트 XML

_ROW_RE = re.compile(r"<row\b([^>]*?)(?:/>|>(.*?)</row>)", re.S)
_CELL_RE = re.compile(r"<c\b([^>]*?)(?:/>|>(.*?)</c>)", re.S)
_ATTR_RE = re.compile(r'([\w:]+)="([^"]*)"')


_FORMULA_TAG = re.compile(r"<f[\s>/]")


def is_formula(inner: str) -> bool:
    """셀 본문에 수식 `<f>` 가 있는가(`<family>` 같은 다른 태그는 아니다)."""
    return _FORMULA_TAG.search(inner) is not None


@dataclass
class _Cell:
    ref: str
    attrs: list[tuple[str, str]]
    inner: str
    raw: str | None = None  # 손대지 않았으면 원문 그대로 낸다

    @property
    def col(self) -> int:
        return col2n(split_ref(self.ref)[0])

    @property
    def style(self) -> str | None:
        return dict(self.attrs).get("s")

    def has_content(self) -> bool:
        return any(tag in self.inner for tag in ("<v>", "<v ", "<is>", "<is ")) or is_formula(self.inner)

    def render(self) -> str:
        if self.raw is not None:
            return self.raw
        attrs = "".join(f' {k}="{v}"' for k, v in self.attrs)
        return f"<c{attrs}>{self.inner}</c>" if self.inner else f"<c{attrs}/>"


@dataclass
class _Row:
    num: int
    attrs: list[tuple[str, str]]  # r, spans 를 뺀 나머지
    cells: list[_Cell]
    raw: str | None = None

    def render(self) -> str:
        if self.raw is not None:
            return self.raw
        attrs = "".join(f' {k}="{v}"' for k, v in self.attrs)
        head = f'<row r="{self.num}"{attrs}'
        body = "".join(c.render() for c in self.cells)
        return f"{head}>{body}</row>" if body else f"{head}/>"


class SheetXml:
    """시트 XML 에서 셀 몇 개만 바꾸는 얇은 편집기."""

    def __init__(self, xml: str, date_styles: set[str], base1904: bool):
        self.date_styles = date_styles
        self.base = dt.date(1904, 1, 1) if base1904 else dt.date(1899, 12, 30)
        m = re.search(r"<sheetData\b[^>]*?(?:/>|>(.*?)</sheetData>)", xml, re.S)
        if not m:
            raise ExportError("시트 XML 에 sheetData 가 없다")
        self.pre, self.post = xml[: m.start()], xml[m.end():]
        self.rows: dict[int, _Row] = {}
        self.dirty = False
        self.filter_change: tuple[str, str] | None = None
        self._max_row = 0
        self._max_col = 0
        self._style_row = 0  # set_style 로 서식만 입힌 끝 행·열(dimension 만 넓힌다)
        self._style_col = 0
        self.written: set[str] = set()  # `set` 으로 쓴 셀(남은 견본 검사가 "이번 산출이 쓴 값" 을 가린다)
        for rm in _ROW_RE.finditer(m.group(1) or ""):
            attrs = dict(_ATTR_RE.findall(rm.group(1)))
            num = int(attrs["r"])
            keep = [(k, v) for k, v in _ATTR_RE.findall(rm.group(1)) if k not in ("r", "spans")]
            cells = []
            for cm in _CELL_RE.finditer(rm.group(2) or ""):
                ca = _ATTR_RE.findall(cm.group(1))
                cells.append(_Cell(dict(ca)["r"], ca, cm.group(2) or "", cm.group(0)))
            self.rows[num] = _Row(num, keep, cells, rm.group(0))

    # -- 조회
    def cell(self, ref: str) -> _Cell | None:
        col, row = split_ref(ref)
        r = self.rows.get(row)
        if not r:
            return None
        for c in r.cells:
            if c.ref == ref:
                return c
        return None

    def has_value(self, ref: str) -> bool:
        c = self.cell(ref)
        return bool(c and c.has_content())

    def rows_with_content(self, first: int, last: int) -> list[int]:
        return [n for n in sorted(self.rows) if first <= n <= last]

    # -- 편집
    def _row(self, num: int, clone_from: int | None = None) -> _Row:
        if num in self.rows:
            return self.rows[num]
        attrs: list[tuple[str, str]] = []
        if clone_from is not None and clone_from in self.rows:
            attrs = list(self.rows[clone_from].attrs)
        row = _Row(num, attrs, [], None)
        self.rows[num] = row
        return row

    def _touch(self, row: _Row, ref: str) -> None:
        row.raw = None
        self.dirty = True
        col, n = split_ref(ref)
        self._max_row = max(self._max_row, n)
        self._max_col = max(self._max_col, col2n(col))

    def _coerce(self, text: str, style: str | None, as_text: bool = False) -> tuple[str, str]:
        """(속성 t 값, 본문)을 낸다. 날짜·정수는 숫자로, 나머지는 inlineStr. `as_text` 면 늘 inlineStr."""
        if not as_text and _DATE.match(text) and style in self.date_styles:
            try:
                d = dt.date.fromisoformat(text)
            except ValueError:
                d = None
            if d:
                return "", f"<v>{(d - self.base).days}</v>"
        if not as_text and _INT.match(text):
            return "", f"<v>{text}</v>"
        safe = escape(text.replace("\r\n", "\n").replace("\r", "\n"))
        sp = ' xml:space="preserve"' if (safe != safe.strip() or "\n" in safe) else ""
        return "inlineStr", f"<is><t{sp}>{safe}</t></is>"

    def set(self, ref: str, text: str, style: str | None = None, clone_row: int | None = None, as_text: bool = False) -> int:
        """셀에 쓴다. XML 에 못 넣는 문자는 지우고 지운 개수를 돌려준다. `as_text` 면 숫자·날짜로 바꾸지 않고 문자열 셀로 쓴다."""
        cleaned = _CTRL.sub("", text)
        removed = len(text) - len(cleaned)
        text = cleaned
        if len(text) > MAX_CELL_CHARS:
            raise CellTooLong(f"{ref} 에 쓸 값이 {len(text)}자라 셀 한도 {MAX_CELL_CHARS}자를 넘는다")
        col, num = split_ref(ref)
        row = self._row(num, clone_row)
        cell = self.cell(ref)
        if cell is None:
            attrs = [("r", ref)]
            if style is not None:
                attrs.append(("s", style))
            cell = _Cell(ref, attrs, "")
            pos = len(row.cells)
            for i, c in enumerate(row.cells):
                if c.col > col2n(col):
                    pos = i
                    break
            row.cells.insert(pos, cell)
        elif is_formula(cell.inner):
            raise ExportError(
                f"{ref} 는 수식 셀이라 덮어쓸 수 없다. 지도에 `자동: true` 가 빠졌는지 확인한다"
            )
        elif style is not None:
            cell.attrs = [(k, v) for k, v in cell.attrs if k != "s"] + [("s", style)]
        t, body = self._coerce(text, cell.style, as_text)
        cell.attrs = [(k, v) for k, v in cell.attrs if k != "t"]
        if t:
            cell.attrs.append(("t", t))
        cell.inner = body
        cell.raw = None
        self.written.add(ref)
        self._touch(row, ref)
        return removed

    def valued_refs(self) -> list[str]:
        """값(또는 수식)이 있는 셀의 위치를 행·열 순서로 낸다."""
        return [c.ref for n in sorted(self.rows) for c in self.rows[n].cells if c.has_content()]

    def clear(self, ref: str) -> None:
        """값만 비운다. 내용이 없는 셀은 건드리지 않고, 수식 셀도 건드리지 않는다."""
        cell = self.cell(ref)
        if cell is None or not cell.has_content() or is_formula(cell.inner):
            return
        cell.attrs = [(k, v) for k, v in cell.attrs if k != "t"]
        cell.inner = ""
        cell.raw = None
        self._touch(self.rows[split_ref(ref)[1]], ref)

    def clear_range(self, first_ref: str, last_ref: str, keep: str | None = None) -> None:
        c1, r1 = split_ref(first_ref)
        c2, r2 = split_ref(last_ref)
        for n in self.rows_with_content(r1, r2):
            for c in list(self.rows[n].cells):
                if col2n(c1) <= c.col <= col2n(c2) and c.ref != keep:
                    self.clear(c.ref)

    def blank(self, ref: str, style: str | None, clone_row: int | None) -> None:
        """새 행의 빈 칸에 서식만 복제한다."""
        if style is None or self.cell(ref) is not None:
            return
        col, num = split_ref(ref)
        row = self._row(num, clone_row)
        pos = next((i for i, c in enumerate(row.cells) if c.col > col2n(col)), len(row.cells))
        row.cells.insert(pos, _Cell(ref, [("r", ref), ("s", style)], ""))
        self._touch(row, ref)

    def set_style(self, ref: str, style: str) -> None:
        """셀의 서식(s)만 바꾼다. 행·셀이 없으면 만든다. 값·자동 필터 범위는 건드리지 않고 dimension 만 넓힌다."""
        col, num = split_ref(ref)
        row = self._row(num)
        cell = self.cell(ref)
        if cell is None:
            cell = _Cell(ref, [("r", ref), ("s", style)], "")
            pos = next((i for i, c in enumerate(row.cells) if c.col > col2n(col)), len(row.cells))
            row.cells.insert(pos, cell)
        elif any(k == "s" for k, _ in cell.attrs):
            cell.attrs = [(k, style if k == "s" else v) for k, v in cell.attrs]
        else:
            cell.attrs = cell.attrs + [("s", style)]
        cell.raw = None
        row.raw = None
        self.dirty = True
        self._style_row = max(self._style_row, num)
        self._style_col = max(self._style_col, col2n(col))

    def style_of(self, ref: str) -> str | None:
        c = self.cell(ref)
        return c.style if c else None

    def reset_style(self, ref: str, default: str | None) -> None:
        """있는 셀의 서식(s)을 default(열 기본 서식, 없으면 None)로 되돌린다. 셀이 없으면 만들지 않는다."""
        c = self.cell(ref)
        if c is None or (c.style or "0") == (default or "0"):
            return
        c.attrs = [(k, v) for k, v in c.attrs if k != "s"] + ([("s", default)] if default else [])
        c.raw = None
        self.rows[split_ref(ref)[1]].raw = None
        self.dirty = True

    def row_format_attrs(self, num: int) -> list[tuple[str, str]]:
        """행의 서식 속성(s, customFormat). 높이·숨김은 뺀다."""
        row = self.rows.get(num)
        return [(k, v) for k, v in row.attrs if k in ("s", "customFormat")] if row else []

    def set_row_format(self, num: int, attrs: list[tuple[str, str]]) -> None:
        """행의 서식 속성(s, customFormat)을 attrs 로 바꾼다. 행이 없으면 만들지 않는다."""
        row = self.rows.get(num)
        if row is None:
            return
        if sorted(self.row_format_attrs(num)) == sorted(attrs):
            return
        row.attrs = [(k, v) for k, v in row.attrs if k not in ("s", "customFormat")] + attrs
        row.raw = None
        self.dirty = True

    def unhide(self, num: int) -> None:
        """쓰는 행에 숨김 속성이 있으면 지운다(양식에서 숨겨진 행에 쓰면 산출물에서 안 보인다)."""
        row = self.rows.get(num)
        if row and any(k == "hidden" and v in ("1", "true") for k, v in row.attrs):
            row.attrs = [(k, v) for k, v in row.attrs if k != "hidden"]
            row.raw = None
            self.dirty = True

    def autofit(self, num: int) -> None:
        """값을 쓴 행의 고정 줄 높이(ht·customHeight)를 지워 엑셀이 내용에 맞춰 높이를 잡게 한다."""
        row = self.rows.get(num)
        if row and any(k in ("ht", "customHeight") for k, _ in row.attrs):
            row.attrs = [(k, v) for k, v in row.attrs if k not in ("ht", "customHeight")]
            row.raw = None
            self.dirty = True

    def render(self) -> str:
        pre = self.pre
        post = self.post
        self.filter_change = None
        if self._max_row:
            # 자동 필터 범위는 쓴 행이 그 끝을 넘을 때만 늘린다(없으면 건드리지 않는다).
            def grow(m: re.Match) -> str:
                c1, r1, c2, r2 = m.group(2), int(m.group(3)), m.group(4), int(m.group(5))
                if self._max_row <= r2:
                    return m.group(0)
                self.filter_change = (f"{c1}{r1}:{c2}{r2}", f"{c1}{r1}:{c2}{self._max_row}")
                return f'{m.group(1)}{c1}{r1}:{c2}{self._max_row}"'
            post = re.sub(r'(<autoFilter\b[^>]*?\bref=")([A-Z]+)(\d+):([A-Z]+)(\d+)"', grow, post, count=1)
        if self._max_row or self._style_row:
            def fix(m: re.Match) -> str:
                a, b = m.group(1).split(":") if ":" in m.group(1) else (m.group(1), m.group(1))
                c1, r1 = split_ref(a)
                c2, r2 = split_ref(b)
                c2 = n2col(max(col2n(c2), self._max_col, self._style_col))
                r2 = max(r2, self._max_row, self._style_row)
                return f'<dimension ref="{c1}{r1}:{c2}{r2}"/>'
            pre = re.sub(r'<dimension ref="([^"]+)"\s*/>', fix, pre, count=1)
        body = "".join(self.rows[n].render() for n in sorted(self.rows))
        return f"{pre}<sheetData>{body}</sheetData>{post}"


# ---------------------------------------------------------------- 셀 높이 추정

MAX_ROW_HEIGHT_PT = 409.0  # 엑셀 행 높이 상한. 넘으면 셀 내용이 잘려 보인다.
_DEFAULT_COL_WIDTH = 8.43
_DEFAULT_FONT_PT = 11.0
# 엑셀 기본 행 높이는 11pt 글꼴에서 15pt 다. 글꼴 크기가 다르면 같은 비율(15/11)로 줄 높이를 잡는다.
# 실제 높이는 글꼴(맑은 고딕 등)에 따라 다르므로 어림값이다.
_LINE_PT_PER_FONT_PT = 15.0 / 11.0


def _char_cols(ch: str) -> int:
    """한 글자가 차지하는 칸 수. 한글·한자·전각은 2칸, 나머지는 1칸."""
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def _estimate_lines(text: str, chars_per_line: float) -> int:
    """칸 수 기준으로 접어 넣었을 때 줄 수. 명시한 줄바꿈은 새 줄이고, 글자 단위로 접는다(어림값)."""
    limit = max(1, int(chars_per_line))
    total = 0
    for para in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        used, lines = 0, 1
        for ch in para:
            w = _char_cols(ch)
            if used + w > limit:
                lines += 1
                used = 0
            used += w
        total += lines
    return total


class TallEstimator:
    """시트 XML 과 styles.xml 에서 열 너비·병합·글꼴 크기·줄바꿈 서식을 읽어 셀 높이를 어림한다.

    엑셀은 열 너비 단위가 기본 글꼴 숫자 한 글자 폭이다. 그래서 한 줄 칸 수 = 열 너비(기본 글꼴 11pt 기준,
    셀 글꼴이 더 크면 그 비율로 줄인다)이고, 한글 등 전각은 2칸으로 센다. 줄 바꿈 서식(wrapText)이 없는 셀은
    엑셀이 한 줄로 보여 주므로 높이 문제가 없다고 본다. 여러 행에 걸친 병합 셀은 한 행의 상한에 걸리지 않아 건너뛴다.
    """

    def __init__(self, sheet_xml: str, styles_xml: str | None):
        self.default_width = _DEFAULT_COL_WIDTH
        m = re.search(r"<sheetFormatPr\b[^>]*>", sheet_xml)
        if m:
            d = dict(_ATTR_RE.findall(m.group(0))).get("defaultColWidth")
            if d:
                try:
                    self.default_width = float(d)
                except ValueError:
                    pass
        self.widths: dict[int, float] = {}
        for m in re.finditer(r"<col\b[^>]*>", sheet_xml):
            a = dict(_ATTR_RE.findall(m.group(0)))
            try:
                lo, hi, w = int(a["min"]), int(a["max"]), float(a["width"])
            except (KeyError, ValueError):
                continue
            for c in range(lo, min(hi, lo + 2000) + 1):
                self.widths[c] = w
        self.merges: dict[str, tuple[int, int, int, int]] = {}
        for m in re.finditer(r"<mergeCell\b[^>]*>", sheet_xml):
            ref = dict(_ATTR_RE.findall(m.group(0))).get("ref", "")
            if ":" not in ref:
                continue
            a, b = ref.split(":")
            (c1, r1), (c2, r2) = split_ref(a), split_ref(b)
            self.merges[a] = (col2n(c1), r1, col2n(c2), r2)
        # styles.xml: 글꼴 크기, cellXfs(글꼴 번호, 줄바꿈 여부)
        self.fonts: list[float] = []
        self.xfs: list[tuple[int, bool]] = []
        if styles_xml:
            fm = re.search(r"<fonts\b[^>]*>(.*?)</fonts>", styles_xml, re.S)
            for f in re.finditer(r"<font\b[^>]*?(?:/>|>(.*?)</font>)", fm.group(1) if fm else "", re.S):
                sz = re.search(r'<sz\b[^>]*\bval="([\d.]+)"', f.group(1) or "")
                self.fonts.append(float(sz.group(1)) if sz else _DEFAULT_FONT_PT)
            cx = re.search(r"<cellXfs\b[^>]*>(.*?)</cellXfs>", styles_xml, re.S)
            for x in re.finditer(r"<xf\b([^>]*?)(?:/>|>(.*?)</xf>)", cx.group(1) if cx else "", re.S):
                a = dict(_ATTR_RE.findall(x.group(1)))
                al = re.search(r"<alignment\b[^>]*>", x.group(2) or "")
                wrap = bool(al and dict(_ATTR_RE.findall(al.group(0))).get("wrapText") in ("1", "true"))
                self.xfs.append((int(a.get("fontId", "0") or 0), wrap))
        self.base_pt = self.fonts[0] if self.fonts else _DEFAULT_FONT_PT

    def estimate(self, ref: str, text: str, style: str | None) -> tuple[int, float] | None:
        """(추정 줄 수, 추정 높이 pt). 높이 문제가 없다고 볼 셀이면 None."""
        font_id, wrap = 0, False
        if style is not None and style.isdigit() and int(style) < len(self.xfs):
            font_id, wrap = self.xfs[int(style)]
        if not wrap:
            return None
        col, row = split_ref(ref)
        c1 = c2 = col2n(col)
        if ref in self.merges:
            c1, r1, c2, r2 = self.merges[ref]
            if r2 > r1:
                return None
        width = sum(self.widths.get(c, self.default_width) for c in range(c1, c2 + 1))
        pt = self.fonts[font_id] if font_id < len(self.fonts) else self.base_pt
        lines = _estimate_lines(text, width * self.base_pt / pt)
        return lines, round(lines * pt * _LINE_PT_PER_FONT_PT, 1)


# ---------------------------------------------------------------- xlsx(zip) 읽기

def _sheet_paths(zf: zipfile.ZipFile) -> dict[str, str]:
    wb = zf.read("xl/workbook.xml").decode("utf-8")
    rels = zf.read("xl/_rels/workbook.xml.rels").decode("utf-8")
    targets: dict[str, str] = {}
    for m in re.finditer(r"<Relationship\b[^>]*>", rels):
        a = dict(_ATTR_RE.findall(m.group(0)))
        t = a.get("Target", "")
        targets[a.get("Id", "")] = t[1:] if t.startswith("/") else "xl/" + t
    out: dict[str, str] = {}
    for m in re.finditer(r"<sheet\b[^>]*>", wb):
        a = dict(_ATTR_RE.findall(m.group(0)))
        rid = a.get("r:id")
        if rid in targets:
            name = norm(unescape(a["name"], {"&quot;": '"', "&apos;": "'"}))  # 지도의 시트 이름과 같은 정규화(NFC)
            if name in out:
                raise ExportError(f"템플릿에 정규화하면 같은 이름이 되는 시트가 둘 이상 있다: {name!r}")
            out[name] = targets[rid]
    return out


_BUILTIN_DATE_IDS = set(range(14, 23)) | set(range(27, 37)) | set(range(45, 48)) | set(range(50, 59))


def _date_styles(zf: zipfile.ZipFile) -> set[str]:
    """날짜 서식인 셀 스타일(`s` 값) 집합. 날짜 서식이 아닌 칸에는 날짜를 숫자로 쓰지 않는다."""
    if "xl/styles.xml" not in zf.namelist():
        return set()
    xml = zf.read("xl/styles.xml").decode("utf-8")
    custom: set[int] = set()
    for m in re.finditer(r"<numFmt\b[^>]*>", xml):
        a = dict(_ATTR_RE.findall(m.group(0)))
        code = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", unescape(a.get("formatCode", "")))
        if re.search(r"[dmyhsDMYHS]", code) and "General" not in code:
            custom.add(int(a["numFmtId"]))
    cx = re.search(r"<cellXfs\b[^>]*>(.*?)</cellXfs>", xml, re.S)
    out: set[str] = set()
    if cx:
        for i, m in enumerate(re.finditer(r"<xf\b([^>]*?)(?:/>|>.*?</xf>)", cx.group(1), re.S)):
            nid = int(dict(_ATTR_RE.findall(m.group(1))).get("numFmtId", "0"))
            if nid in _BUILTIN_DATE_IDS or nid in custom:
                out.add(str(i))
    return out


def _extend_filter_database(workbook_xml: str, sheet: str, old_ref: str, new_ref: str) -> str:
    """자동 필터 범위를 늘렸으면 그 시트의 숨은 이름 `_xlnm._FilterDatabase` 의 범위도 같이 늘린다."""
    def absolute(ref: str) -> str:
        a, b = ref.split(":")
        return "$" + re.sub(r"(\d+)$", r"$\1", a) + ":$" + re.sub(r"(\d+)$", r"$\1", b)

    old_abs, new_abs = absolute(old_ref), absolute(new_ref)

    def fix(m: re.Match) -> str:
        sheet_part, _, rng = m.group(2).rpartition("!")
        name = unescape(sheet_part.strip("'").replace("''", "'"), {"&quot;": '"', "&apos;": "'"})
        if name == sheet and rng == old_abs:
            return f"{m.group(1)}{sheet_part}!{new_abs}{m.group(3)}"
        return m.group(0)

    return re.sub(
        r'(<definedName\b[^>]*name="_xlnm\._FilterDatabase"[^>]*>)([^<]*)(</definedName>)', fix, workbook_xml
    )


def _with_full_calc(workbook_xml: str) -> str:
    """수식이 있는 통합문서는 열 때 전체 재계산하게 한다(겉표지 파일명 수식 등)."""
    m = re.search(r"<calcPr\b[^>]*?/>", workbook_xml)
    if m:
        tag = m.group(0)
        if "fullCalcOnLoad" in tag:
            new = re.sub(r'fullCalcOnLoad="[^"]*"', 'fullCalcOnLoad="1"', tag)
        else:
            new = tag[:-2].rstrip() + ' fullCalcOnLoad="1"/>'
        return workbook_xml[: m.start()] + new + workbook_xml[m.end():]
    # 스키마 순서: ... sheets, functionGroups, externalReferences, definedNames, calcPr, oleSize ...
    ends = []
    for tag in ("definedNames", "externalReferences", "functionGroups", "sheets"):
        m2 = re.search(rf"</{tag}>|<{tag}\b[^>]*?/>", workbook_xml)
        if m2:
            ends.append(m2.end())
    if not ends:
        raise ExportError("workbook.xml 에 sheets 가 없다")
    p = max(ends)
    return workbook_xml[:p] + '<calcPr fullCalcOnLoad="1"/>' + workbook_xml[p:]


# ---------------------------------------------------------------- 작업본(md) 읽기

@dataclass
class Section:
    na: bool = False
    fields: dict[str, str] = field(default_factory=dict)
    tables: dict[str, tuple[list[str], list[list[str]]]] = field(default_factory=dict)
    texts: dict[str, str] = field(default_factory=dict)
    issues: list[tuple[str, str]] = field(default_factory=list)  # 작업본 형식 문제(거부)


def _split_row(line: str) -> list[str]:
    s = line.strip()
    s = s[1:] if s.startswith("|") else s
    s = s[:-1] if s.endswith("|") and not s.endswith("\\|") else s
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", s)]


def _is_sep(cells: list[str]) -> bool:
    return bool(cells) and all(re.fullmatch(r":?-+:?", c) for c in cells)


def _parse_table(
    lines: list[str], where: str
) -> tuple[list[str], list[list[str]], list[tuple[int, int]]] | None:
    """줄들에서 md 표 하나를 찾아 (머리글, 행들, 셀 수가 틀린 행들) 로 낸다.

    구분선은 머리글 바로 다음 줄만 구분선으로 본다. 표가 끊긴 뒤 같은 소절에서 표 행이 다시
    나오거나 머리글 다음 줄이 구분선이 아니면 작업본 형식 오류라 ExportError(읽지 못함)다.
    셀 수가 틀린 행은 (1부터 센 행 번호, 실제 셀 수) 로 따로 알리고 행은 머리글 길이에 맞춰 채운다.
    """
    i = 0
    while i < len(lines) and not lines[i].lstrip().startswith("|"):
        i += 1
    if i >= len(lines):
        return None
    header = [norm(c) for c in _split_row(lines[i])]
    if i + 1 >= len(lines) or not _is_sep(_split_row(lines[i + 1])):
        raise ExportError(f"{where}: 표 머리글 바로 다음 줄이 구분선(|---|)이 아니다")
    rows: list[list[str]] = []
    bad: list[tuple[int, int]] = []
    j = i + 2
    while j < len(lines) and lines[j].lstrip().startswith("|"):
        cells = _split_row(lines[j])
        if len(cells) != len(header):
            bad.append((len(rows) + 1, len(cells)))
        rows.append((cells + [""] * len(header))[: len(header)])
        j += 1
    if any(l.lstrip().startswith("|") for l in lines[j:]):
        raise ExportError(f"{where}: 표가 끊긴 뒤 다시 표 행이 나온다(소절 안에 표는 하나여야 한다)")
    return header, rows, bad


def _clean(value: str | None) -> str:
    v = (value or "").strip()
    return "" if v == UNDECIDED else v


def parse_spec(text: str) -> dict[str, dict[str, tuple[Section, dict[str, list[str]]]]]:
    """`## 양식 항목` → {양식: {시트: (Section, {#### 이름: 본문 줄들})}}. 본문은 지도로 해석한다."""
    lines = re.split(r"\r\n|\n|\r", text)  # splitlines 는 \x0b·\x1c 등에서도 줄을 나눈다
    start = next((i for i, l in enumerate(lines) if re.match(r"^##\s+양식 항목\s*$", l)), None)
    if start is None:
        raise ExportError("작업본에 `## 양식 항목` 절이 없다")
    end = next(
        (i for i in range(start + 1, len(lines)) if re.match(r"^##\s", lines[i])), len(lines)
    )
    forms: dict[str, dict[str, tuple[Section, dict[str, list[str]]]]] = {}
    cur: tuple[str, str] | None = None
    buf: list[str] = []

    def flush() -> None:
        if cur is None:
            return
        form, sheet = cur
        pre: list[str] = []
        subs: dict[str, list[str]] = {}
        name = None
        for l in buf:
            hm = re.match(r"^####\s+(.+?)\s*$", l)
            if hm:
                name = norm(hm.group(1))
                if name in subs:
                    raise ExportError(f"{form} · {sheet}: `#### {name}` 이 두 번 나온다", form=form, sheet=sheet, item=name)
                subs[name] = []
            elif name is None:
                pre.append(l)
            else:
                subs[name].append(l)
        sec = Section()
        parsed = _parse_table(pre, f"{form} · {sheet}")
        if parsed:
            if parsed[0] != ["항목", "값"]:
                raise ExportError(
                    f"{form} · {sheet}: 칸 표의 머리글이 `| 항목 | 값 |` 이 아니다({' | '.join(parsed[0])})",
                    form=form, sheet=sheet,
                )
            for n, cnt in parsed[2]:
                sec.issues.append(("칸 표", f"{n}번째 행의 셀 수({cnt})가 머리글(2)과 다르다"))
            for row in parsed[1]:
                if row[0].strip():
                    sec.fields[norm(row[0])] = row[1].strip()
        elif not subs and any(l.strip() == NOT_APPLICABLE for l in pre):
            sec.na = True
        elif not subs and not any(l.strip() and not l.startswith("양식 지도:") for l in pre):
            sec.na = True
        if sheet in forms.setdefault(form, {}):
            raise ExportError(f"`### {form} · {sheet}` 소절이 두 번 나온다", form=form, sheet=sheet)
        forms[form][sheet] = (sec, subs)

    for l in lines[start + 1: end]:
        hm = re.match(r"^###\s+(.+?)\s*$", l)
        if hm:
            flush()
            buf = []
            parts = hm.group(1).split("·")
            if len(parts) < 2:
                raise ExportError(f"소절 제목 {hm.group(1)!r} 이 `<양식> · <시트>` 모양이 아니다")
            cur = (norm(parts[0]), norm("·".join(parts[1:])))
        else:
            buf.append(l)
    flush()
    if not forms:
        raise ExportError("`## 양식 항목` 에 `### <양식> · <시트>` 소절이 없다")
    return forms


# ---------------------------------------------------------------- SRS(md) 읽기

_REQ_ID = re.compile(r"^REQ-(\d+)$")
_META_LINE = re.compile(r"^\s*(?:[-*]\s+)?(?:\*\*)?([^:：*|#]{1,30}?)(?:\*\*)?\s*[:：]\s*(?:\*\*)?(.*?)(?:\*\*)?\s*$")


@dataclass
class SrsDoc:
    header: list[str]  # 요구사항 표 머리글(정규화)
    rows: list[list[str]]
    bad: list[tuple[int, int]]  # 셀 수가 틀린 행 (행 번호, 셀 수)
    details: dict[str, dict[str, str]]  # REQ-xxx → {소제목(정규화): 본문}
    meta: dict[str, str]  # 문서 머리의 `이름: 값` 줄 (예: 버전)


def parse_srs(text: str) -> SrsDoc:
    """SRS.md → `## 요구사항` 표(1건 1줄)와 `### REQ-xxx` 상세 절의 `#### <열 이름>` 본문.

    문서 머리(첫 `##` 앞)의 `이름: 값` 줄은 meta 로 모은다(파일명의 버전 자리가 쓴다).
    """
    lines = re.split(r"\r\n|\n|\r", text)
    fenced: list[bool] = []  # 코드 펜스(```) 안의 줄은 제목·표로 보지 않는다
    inside = False
    for l in lines:
        if l.lstrip().startswith("```"):
            fenced.append(True)  # 펜스 줄 자신도 제목이 아니다
            inside = not inside
        else:
            fenced.append(inside)
    first_h2 = next((i for i, l in enumerate(lines) if re.match(r"^##\s", l) and not fenced[i]), len(lines))
    meta: dict[str, str] = {}
    for l in lines[:first_h2]:
        if l.lstrip().startswith("#"):
            continue
        m = _META_LINE.match(l)
        if m and m.group(2):
            meta.setdefault(norm(m.group(1)), m.group(2).strip())
    start = next((i for i, l in enumerate(lines) if re.match(r"^##\s+요구사항\s*$", l) and not fenced[i]), None)
    if start is None:
        raise SrsPartMissing("SRS 에 `## 요구사항` 절이 없다")
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"^##\s", lines[i]) and not fenced[i]), len(lines))
    body = lines[start + 1: end]
    body_fenced = fenced[start + 1: end]
    first_h3 = next((i for i, l in enumerate(body) if re.match(r"^###\s", l) and not body_fenced[i]), len(body))
    parsed = _parse_table(body[:first_h3], "SRS · 요구사항")
    if not parsed:
        raise SrsPartMissing("SRS 의 `## 요구사항` 절에 표가 없다")
    header, rows, bad = parsed

    details: dict[str, dict[str, str]] = {}
    cur: str | None = None
    field_name: str | None = None
    buf: list[str] = []

    def flush_field() -> None:
        nonlocal field_name, buf
        if cur is not None and field_name is not None:
            while buf and not buf[0].strip():
                buf.pop(0)
            while buf and not buf[-1].strip():
                buf.pop()
            details[cur][field_name] = "\n".join(x.rstrip() for x in buf)
        field_name, buf = None, []

    for k, l in enumerate(body[first_h3:], start=first_h3):
        in_fence = body_fenced[k]
        h3 = None if in_fence else re.match(r"^###\s+(.+?)\s*$", l)
        if h3:
            flush_field()
            m = re.match(r"^(REQ-\d+)\b", h3.group(1))
            cur = m.group(1) if m else None
            if cur is not None:
                if cur in details:
                    raise ExportError(f"SRS 에 `### {cur}` 상세 절이 두 번 나온다", item=cur)
                details[cur] = {}
            continue
        h4 = None if in_fence else re.match(r"^####\s+(.+?)\s*$", l)
        if h4 and cur is not None:
            flush_field()
            field_name = norm(h4.group(1))
            if field_name in details[cur]:
                raise ExportError(f"{cur} 상세 절에 `#### {field_name}` 이 두 번 나온다", item=cur)
            details[cur][field_name] = ""
            continue
        if field_name is not None:
            buf.append(l)
    flush_field()
    return SrsDoc(header, rows, bad, details, meta)


# ---------------------------------------------------------------- 지도

def _check_form_name(form: str) -> None:
    """양식 이름은 지도 파일 이름이 되므로 경로 구분자·상위 경로를 막는다."""
    if not form or any(c in form for c in "/\\:") or ".." in form:
        raise ExportError(f"양식 이름 {form!r} 이 올바르지 않다(경로 구분자나 `..` 를 쓸 수 없다)", form=form)


def _inside(root: Path, path: Path, what: str, form: str = "") -> Path:
    """resolve 한 경로가 root 안이 아니면 읽지 못함으로 거절한다(절대경로·`..` 탈출 모두)."""
    resolved = path.resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError:
        raise ExportError(f"{what} {path} 이 Project Repository({root}) 밖을 가리킨다", form=form) from None
    return resolved


def resolve_form(root: Path, form: str) -> str:
    """`--form` 값을 지도 이름(파일 이름 stem)으로 바꾼다. 이름 또는 지도 파일 경로를 받는다.

    경로는 --root 기준 상대 또는 절대이고 `.yaml`/`.yml` 확장자가 있어야 한다. 경로는 root 의
    `templates/forms/` 바로 아래의 실제 파일만 허용한다.
    """
    if not form:
        raise ExportError("--form 이 비어 있다")
    is_path = any(c in form for c in "/\\") or form.lower().endswith((".yaml", ".yml"))
    if not is_path:
        return form
    p = Path(form)
    if not p.is_absolute():
        # 구분자 없는 `Backlog.yaml` 은 templates/forms 아래 파일 이름으로 본다.
        p = root / (Path("templates") / "forms" / form if not any(c in form for c in "/\\") else p)
    resolved = p.resolve()
    forms_dir = (root / "templates" / "forms").resolve()
    if resolved.parent != forms_dir:
        raise ExportError(f"--form {form} 이 양식 지도 폴더({forms_dir}) 안의 파일이 아니다", form=form)
    if resolved.suffix.lower() not in (".yaml", ".yml") or not resolved.is_file():
        raise ExportError(f"--form {form} 에 해당하는 양식 지도 파일(.yaml)이 없다", form=form)
    name = resolved.stem
    if resolved.suffix != ".yaml":
        raise ExportError(f"양식 지도는 `.yaml` 확장자여야 한다: {resolved.name}", form=form)
    return name


def _in_origin_main(root: Path, rel: str, ref: str = "origin/main") -> tuple[bool | None, str]:
    """root 기준 상대 경로 rel 이 origin/main(또는 `ref`) 트리에 있는지. 판단 불능이면 (None, 사유). fetch 는 하지 않는다."""
    def git(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", "-c", "core.quotepath=false", "-C", str(root), *args],
            capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
    try:
        head = git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
        if head.returncode != 0:
            return None, f"git 저장소가 아니거나 {ref} 을 읽지 못했다(fetch 가 필요할 수 있다)"
        ls = git("ls-tree", "-r", "--name-only", ref, "--", rel)
    except FileNotFoundError:
        return None, "git 을 실행하지 못했다(git 이 없다)"
    except (OSError, subprocess.SubprocessError) as e:
        return None, f"git 실행이 실패했다: {e}"
    if ls.returncode != 0:
        return None, f"{ref} 트리를 읽지 못했다: {(ls.stderr or '').strip()}"
    return bool(ls.stdout.strip()), ""


def _origin_main_text(root: Path, rel: str, ref: str = "origin/main") -> tuple[str, str]:
    """origin/main(또는 `ref`)의 rel 파일 내용. ("first", "") 면 main 에 그 파일이 없는 첫 판, ("text", 내용), ("unreadable", 사유) 면 읽지 못해 비교 불능.
    fetch 는 하지 않는다(`_in_origin_main` 과 같은 git 호출)."""
    in_main, why = _in_origin_main(root, rel, ref)
    if in_main is None:
        return "unreadable", why
    if not in_main:
        return "first", ""
    try:
        shown = subprocess.run(
            ["git", "-c", "core.quotepath=false", "-C", str(root), "show", f"{ref}:{rel}"],
            capture_output=True, timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as e:
        return "unreadable", f"git show 가 실패했다: {e}"
    if shown.returncode != 0:
        return "unreadable", f"{ref} 의 {rel} 를 읽지 못했다: {shown.stderr.decode('utf-8', 'replace').strip()}"
    try:
        return "text", shown.stdout.decode("utf-8")
    except UnicodeDecodeError as e:
        return "unreadable", f"{ref} 의 {rel} 가 UTF-8 이 아니다: {e}"


def load_map(root: Path, form: str) -> tuple[dict, Path]:
    _check_form_name(form)
    path = _inside(root, root / "templates" / "forms" / f"{form}.yaml", "양식 지도", form)
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError, UnicodeDecodeError) as e:
        raise ExportError(f"양식 지도 {path} 를 읽지 못했다: {e}", form=form) from None
    pptx = isinstance(data, dict) and str(data.get("템플릿", "")).lower().endswith(".pptx")  # 템플릿 확장자로 분기(#561)
    if not isinstance(data, dict) or not data.get("템플릿") or not isinstance(data.get("쪽" if pptx else "시트"), list):
        raise ExportError(f"양식 지도 {path} 에 " + ("`템플릿`·`쪽` 이 없다" if pptx else "`템플릿`·`시트` 가 없다"), form=form)
    out = data.get("산출")
    if not isinstance(out, dict) or not out.get("폴더") or not out.get("파일명"):
        raise ExportError(f"양식 지도 {path} 에 `산출.폴더`·`산출.파일명` 이 없다", form=form)
    if pptx:
        from checker import export_pptx  # export_pptx 가 export 를 불러 순환하므로 호출할 때 가져온다

        export_pptx.validate_map(data, str(path), form)
        return data, path
    for s in data["시트"]:
        if not isinstance(s, dict) or "이름" not in s:
            raise ExportError(f"양식 지도 {path} 의 시트에 `이름` 이 없다", form=form)
    from checker import blank_template  # blank_template 이 export 를 불러 순환하므로 호출할 때 가져온다

    blank_template.check_map(data, str(path), form)  # `비우기`·`그림_지우기`·`유지`·서술 `열` (form_columns 와 같은 검증)
    return data, path


def _filename_pattern(fmap: dict, map_path: Path, root: Path, form: str) -> str | None:
    rel = fmap.get("검사_규칙")
    if not rel:
        return None
    rules_path = _inside(root, map_path.parent / str(rel), "검사 규칙", form)
    try:
        rules = yaml.safe_load(rules_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError, UnicodeDecodeError) as e:
        raise ExportError(f"검사 규칙 {rules_path} 를 읽지 못했다: {e}", form=form) from None
    for rule in (rules or {}).get("규칙", []) or []:
        if isinstance(rule, dict) and rule.get("종류") == "filename":
            pattern = rule.get("패턴") or rule.get("pattern")  # 엔진(checker/rules/filename.py)과 같다
            if pattern:
                try:
                    re.compile(str(pattern))
                except re.error as e:
                    raise ExportError(f"검사 규칙 {rules_path} 의 filename 패턴이 정규식이 아니다: {e}", form=form) from None
                return str(pattern)
    return None


def _cell_range(loc: str) -> tuple[str, str]:
    a, _, b = str(loc).partition(":")
    return a, (b or a)


def _drawing_count(raw: dict[str, bytes], sheet_path: str) -> int:
    """시트에 딸린 drawing 의 그림·도형 개수."""
    d, _, base = sheet_path.rpartition("/")
    rels = raw.get(f"{d}/_rels/{base}.rels")
    if not rels:
        return 0
    total = 0
    for m in re.finditer(r"<Relationship\b[^>]*>", rels.decode("utf-8", "replace")):
        a = dict(_ATTR_RE.findall(m.group(0)))
        if not a.get("Type", "").endswith("/drawing"):
            continue
        t = a.get("Target", "")
        target = posixpath.normpath(t[1:] if t.startswith("/") else posixpath.join(d, t))
        data = raw.get(target)
        if data:
            total += len(re.findall(rb"<(?:\w+:)?(?:sp|pic|graphicFrame|cxnSp)[\s>/]", data))
    return total


# ---------------------------------------------------------------- 산출 한 양식

def _read_template(root: Path, map_path: Path, fmap: dict, form: str):
    """지도의 템플릿 xlsx 를 읽는다. (zip 항목들, 항목별 바이트, 시트 경로, 날짜 서식, workbook.xml)."""
    tpl = _inside(root, map_path.parent / str(fmap["템플릿"]), "템플릿", form)
    try:
        with zipfile.ZipFile(tpl) as zf:
            infos = zf.infolist()
            raw = {i.filename: zf.read(i.filename) for i in infos}
            paths = _sheet_paths(zf)
            date_styles = _date_styles(zf)
        wb_xml = raw["xl/workbook.xml"].decode("utf-8")
    except (OSError, zipfile.BadZipFile, KeyError, UnicodeDecodeError) as e:
        raise ExportError(f"템플릿 {tpl} 를 읽지 못했다: {e}", form=form) from None
    return infos, raw, paths, date_styles, wb_xml


def is_srs_map(fmap: dict) -> bool:
    """표 하나라도 `원본: SRS` 면 SRS.md 의 요구사항 표를 원본으로 하는 지도다."""
    return any(
        isinstance(t, dict) and norm(str(t.get("원본", ""))).upper() == "SRS"
        for s in fmap.get("시트") or [] if isinstance(s, dict)
        for t in (s.get("표") or [])
    )


def build_form(
    form: str, spec_sections: dict, root: Path, srs: SrsDoc | None = None, replaced: list | None = None,
    spec_rel: str | None = None, meta: dict[str, str] | None = None, out_file: Path | None = None,
    compare_ref: str | None = None,
) -> tuple[list[tuple[Path, bytes]], list[dict], list[dict]]:
    """한 양식을 산출한다. (쓸 파일, 거부 사유들, 경고들) 을 낸다. 못 읽으면 ExportError.

    `srs` 가 있으면 지도의 `원본: SRS` 표를 SRS.md 요구사항 표·상세 절로 채운다(작업본 `## 양식 항목` 은 쓰지 않는다).
    `spec_rel` 은 작업본의 root 기준 상대 경로다. 화면 그림이 있으면 origin/main 의 같은 경로 작업본과 비교해 바뀐 곳을 표시한다(#347).
    `out_file` 은 미리보기 경로(`--out`, #974)다. 있으면 판 이름 계산·파일명 패턴·"main 에 있는 판" 거부를 하지 않고 이 경로에 쓴다(이미 있으면 덮는다).
    `compare_ref` 는 작업본·산출물 대조(`checker.export_drift`, #1125)용이다. 있으면 화면 그림의 지난 판을 origin/main 대신 이 git ref 에서 읽고,
    판 이름 경로는 계산하되 "이미 있다·main 에 있는 판" 거부를 하지 않는다(파일을 쓰지 않고 그 경로와 바이트만 돌려받는다).
    """
    fmap, map_path = load_map(root, form)
    if "쪽" in fmap and "시트" not in fmap:
        if out_file is not None:
            raise ExportError("--out(미리보기 경로)은 xlsx 양식에만 쓴다 — pptx 양식은 판 이름으로만 산출한다", form=form)
        return _build_pptx(form, fmap, map_path, spec_sections, root, replaced, meta, spec_rel, compare_ref is not None)
    if is_srs_map(fmap) != (srs is not None):
        raise ExportError(
            "이 지도는 원본이 SRS 다 — SRS.md 를 `--spec` 으로 주고 `--form` 으로 이 지도를 고른다"
            if is_srs_map(fmap) else "이 지도는 원본이 SRS 가 아니다 — 작업본의 `## 양식 항목` 으로 산출한다",
            form=form,
        )
    problems: list[dict] = []
    warnings: list[dict] = []

    def problem(sheet: str, item: str, reason: str) -> None:
        problems.append({"form": form, "sheet": sheet, "item": item, "reason": reason})

    def warn(sheet: str, item: str, reason: str) -> None:
        warnings.append({"form": form, "sheet": sheet, "item": item, "reason": reason})

    map_sheets = {norm(s["이름"]): s for s in fmap["시트"]}
    check_leftover = fmap.get("견본_검사") is True  # 남은 견본 검사(#335 B). 끈 양식은 예전 동작 그대로
    if srs is not None:
        for s in fmap["시트"]:
            if s.get("칸") or s.get("서술") or any(
                norm(str(t.get("원본", ""))).upper() != "SRS" for t in (s.get("표") or [])
            ):
                raise ExportError(
                    f"원본이 SRS 인 지도에는 시트 {s['이름']!r} 의 칸·서술·원본 없는 표를 둘 수 없다(`원본: SRS` 표만 쓴다)",
                    form=form, sheet=norm(s["이름"]),
                )
    from checker import sheet_repeat  # sheet_repeat 가 export 를 불러 순환하므로 호출할 때 가져온다

    for sheet in spec_sections:
        if sheet not in map_sheets and sheet_repeat.resolve(map_sheets, sheet) is None:
            raise ExportError(f"작업본의 시트 {sheet!r} 이 양식 지도에 없다", form=form, sheet=sheet)

    if srs is None:  # 목록 표와 반복 견본 소절의 짝·ID·모듈 대조, 근거 열(#1127, `checker.list_match`)
        from checker import list_match  # list_match 가 export 를 불러 순환하므로 호출할 때 가져온다

        def warn_basis(sheet: str, table: str, row: int, column: str, value: str, reason: str) -> None:
            warnings.append({"form": form, "sheet": sheet, "item": table, "type": "basis-missing",
                             "row": row, "column": column, "value": value, "reason": reason})

        list_match.check(form, fmap, spec_sections, problem, warn_basis)

    infos, raw, paths, date_styles, wb_xml = _read_template(root, map_path, fmap, form)
    if srs is None:  # 반복 견본 시트(`반복: true`)를 작업본 소절 수만큼 복제하고 견본·`빼기` 시트를 뺀다(#830)
        fmap, spec_sections, infos, raw, paths, wb_xml = sheet_repeat.expand(
            form, fmap, spec_sections, infos, raw, paths, wb_xml, problem, warn
        )
        map_sheets = {norm(s["이름"]): s for s in fmap["시트"]}
    base1904 = bool(re.search(r'date1904="(1|true)"', wb_xml))

    editors: dict[str, SheetXml] = {}
    md_values: dict[str, dict] = {}  # 파일명 자리가 쓸 작업본 값

    def editor(sheet: str) -> SheetXml:
        if sheet not in editors:
            if sheet not in paths:
                raise ExportError(f"템플릿에서 시트 {sheet!r} 의 XML 을 찾지 못했다", form=form, sheet=sheet)
            try:
                editors[sheet] = SheetXml(raw[paths[sheet]].decode("utf-8-sig"), date_styles, base1904)
            except KeyError:
                raise ExportError(f"템플릿에서 시트 {sheet!r} 의 XML 을 찾지 못했다", form=form, sheet=sheet) from None
        return editors[sheet]

    written: list[tuple[str, SheetXml, str, str, str, str, str]] = []  # 쓴 셀: 높이 추정용

    def make_put(sname: str, ed: SheetXml):
        def put(item: str, ref: str, text: str, label: str = "", header: str = "", **kw) -> None:
            try:
                removed = ed.set(ref, text, **kw)
            except CellTooLong as e:
                problem(sname, item, e.reason)
                return
            except ExportError as e:
                raise ExportError(e.reason, form=form, sheet=sname, item=item) from None
            if removed:
                warn(sname, item, f"{ref} 에 쓸 값에서 XML 에 넣을 수 없는 제어 문자 {removed}개를 지웠다")
            cell = ed.cell(ref)
            if (not kw.get("as_text") and text.strip() and cell is not None and cell.style in ed.date_styles
                    and not _is_iso_date(text.strip())):
                # 날짜 서식 칸에 날짜가 아닌 글자가 들어가면 엑셀에서 날짜로 셀 수 없다(#577). 막지는 않고 고치게 알린다.
                # 칸 이름이 날짜 자리가 아니면 템플릿 칸 서식 문제다(#1128) — 작업본 값을 날짜로 고치라고 하지 않는다.
                name = header or item
                if _date_like_name(name):
                    cause, why = "value", f"{ref} 는 날짜 서식 칸인데 값 {text!r} 가 YYYY-MM-DD 날짜가 아니라 글자로 들어갔다"
                else:
                    cause, why = "template", (
                        f"{ref}({name}) 는 글 칸인데 템플릿에서 날짜 서식이 걸려 있다 — 값 {text!r} 는 글자로 들어갔다(작업본 값 문제 아님)"
                    )
                warnings.append({
                    "form": form, "sheet": sname, "item": label or item, "type": "date-text", "cell": ref, "value": text,
                    "cause": cause, "reason": why,
                })
            written.append((sname, ed, item, ref, text, label, header))
        return put

    reader = ListReader(raw, paths, wb_xml)
    validations: dict[str, list] = {}
    unchecked_seen: set[tuple[str, str]] = set()

    def make_check(sname: str):
        """표에 쓴 값이 템플릿 드롭다운 목록 안인지 본다. (칸 검사, 행 검사) 를 돌려준다.

        warnings 의 type: dropdown(목록 밖 값) / dropdown-unchecked(허용 값을 읽지 못해 검사 못 함) /
        dropdown-empty(목록 범위가 실제로 비어 있어 검사할 값이 없음) / dropdown-missing(그 줄엔 드롭다운이 없음).
        """
        def unchecked(kind: str, header: str, formula: str, reason: str) -> None:
            if (sname, kind, formula) in unchecked_seen:
                return
            unchecked_seen.add((sname, kind, formula))
            warnings.append({"form": form, "sheet": sname, "item": header, "type": kind, "reason": reason})

        def load() -> bool:
            try:
                if sname not in validations:
                    validations[sname] = reader.validations(sname)
            except Exception as e:  # 유효성 XML 이 예상과 다르면 검사 불능으로 알린다
                validations[sname] = []
                unchecked("dropdown-unchecked", "", "", f"시트 {sname} 의 데이터 유효성을 읽지 못해 목록 검사를 못 했다({type(e).__name__}: {e})")
                return False
            return True

        def check(tname: str, label: str, header: str, ref: str, val: str) -> None:
            if not load():
                return
            col, row = split_ref(ref)
            v = find_validation(validations[sname], col2n(col), row)
            if v is None or not v.enforced:
                return  # 드롭다운이 없거나, 엑셀이 목록 밖 값을 받는 설정(오류 메시지 꺼짐·정보·경고 스타일)
            if v.allowed is None:
                unchecked("dropdown-unchecked", header, v.formula,
                          f"{header} 열의 드롭다운 목록({v.formula})을 읽지 못해 목록 검사를 못 했다: {v.why}")
                return
            if v.empty:
                unchecked("dropdown-empty", header, v.formula,
                          f"{header} 열의 드롭다운 목록({v.formula})에 값이 없어 검사할 허용 값이 없다")
                return
            if val.strip() in v.allowed:
                return
            shown = ", ".join(v.allowed[:30]) + (f" … (전체 {len(v.allowed)}개)" if len(v.allowed) > 30 else "")
            hint = ""
            same = [a for a in v.allowed if a.lower() == val.strip().lower()]
            if same:
                hint = f" 대소문자만 다르다({same[0]!r})."
            warnings.append({
                "form": form, "sheet": sname, "item": label, "type": "dropdown",
                "row": row, "column": header, "cell": ref, "value": val, "allowed": list(v.allowed),
                "reason": f"{label} 의 {header} 칸({ref}) 값 {val!r} 이 드롭다운 허용 값 밖이다.{hint} 허용 값: {shown}",
            })

        def row_check(tname: str, label: str, rn: int, letters: list[str]) -> None:
            """이 줄이 드롭다운 범위 밖이면(같은 열의 다른 줄엔 드롭다운이 있는데) 한 줄로 알린다."""
            if not load():
                return
            vs = validations[sname]
            missing = [
                c for c in letters
                if any(c1 <= col2n(c) <= c2 for v in vs for c1, _, c2, _ in v.ranges)
                and find_validation(vs, col2n(c), rn) is None
            ]
            if missing:
                warnings.append({
                    "form": form, "sheet": sname, "item": label, "type": "dropdown-missing", "row": rn,
                    "reason": f"{label}: {rn}행 — 이 줄엔 드롭다운이 없다(열 {', '.join(missing)}). 이 줄의 값은 목록 검사를 못 한다",
                })
        return check, row_check

    for sname, smap in map_sheets.items():
        if srs is not None:
            srs_tabs = [t for t in smap.get("표") or [] if norm(str(t.get("원본", ""))).upper() == "SRS"]
            if not srs_tabs:
                continue  # SRS 원본 지도는 SRS 표가 있는 시트만 건드린다(드롭다운 목록 시트 등은 그대로)
            ed = editor(sname)
            put = make_put(sname, ed)
            for t in srs_tabs:
                tname = norm(t["이름"])
                rows = _srs_table_rows(form, sname, tname, t, srs, problem)
                chk, rchk = make_check(sname)
                _write_table(form, sname, tname, t, {tname: t}, {}, ed, md_values, problem, [], put,
                             srs_rows=rows, check=chk, row_check=rchk)
            continue
        na = sname not in spec_sections or spec_sections[sname][0].na
        sec, subs = spec_sections.get(sname, (Section(na=True), {}))
        ed = editor(sname)
        put = make_put(sname, ed)
        fields = {norm(f["항목"]): f for f in smap.get("칸", []) or []}
        tables = {norm(t["이름"]): t for t in smap.get("표", []) or []}
        texts = {norm(n["이름"]): n for n in smap.get("서술", []) or []}

        for item, reason in sec.issues:
            problem(sname, item, reason)

        # 작업본이 가리키는 것이 지도에 있는지부터 본다(없으면 읽지 못함). 모두 모아 한 번에 알린다.
        off = spec_offenders(sec, subs, smap, spec_sections)
        if off:
            raise ExportError(
                f"작업본의 {sname} 시트에 양식 밖 항목이 있어 산출하지 않았다(엑셀에서 조용히 빠지는 일이 없게 멈춘다): "
                + "; ".join(f"{kind} {name!r}(허용: {', '.join(ok)})" for kind, name, ok in off)
                + f". {NEXT_FIX_MAP}",
                form=form, sheet=sname, item=off[0][1],
            )
        for tname, n, reason in forbidden_rows(subs, smap):
            problem(sname, tname, forbidden_rows_message(tname, n, reason))

        # 칸
        for name, f in fields.items():
            if f.get("자동"):
                continue
            val = _clean(sec.fields.get(name))
            if not val:
                if f.get("필수"):
                    problem(sname, name, "필수 칸이 미정이거나 비어 있다")
                else:
                    ed.clear(str(f["위치"]))  # 값이 없으면 견본을 비운다(빈 양식과 같은 모습: `fill_ranges`)
                continue
            text = _BR.sub("\n", val)
            if f.get("형식"):
                text = str(f["형식"]).replace("{값}", text)
            put(name, str(f["위치"]), text)

        # 표
        sheet_tops = [(split_ref(_cell_range(f["위치"])[0])[1], f["항목"]) for f in fields.values()]
        sheet_tops += [(split_ref(_cell_range(n["위치"])[0])[1], n["이름"]) for n in texts.values()]
        for tname, t in tables.items():
            chk, rchk = make_check(sname)
            _write_table(form, sname, tname, t, tables, subs, ed, md_values, problem, sheet_tops, put,
                         check=chk, row_check=rchk, sections=spec_sections)
            warnings += spec_check_warnings(form, sname, tname, t, subs, root)

        # 서술: 한 셀이면 줄바꿈 포함 한 셀, 범위면 줄마다 범위 첫 열의 한 행씩
        for name, n in texts.items():
            body = list(subs.get(name, []))
            lines = [x.rstrip() for l in body for x in _BR.split(l) if x.strip()]
            if lines in ([UNDECIDED], [NOT_APPLICABLE]):
                lines = []
            first, last = _cell_range(n["위치"])
            if not lines:
                if n.get("필수"):
                    problem(sname, name, "필수 서술이 미정이거나 비어 있다")
                ed.clear_range(first, last)
                continue
            c1, r1 = split_ref(first)
            _, r2 = split_ref(last)
            if n.get("열"):
                # 두 칸 구조(제목 칸 + 설명 칸): 줄마다 `제목 | 설명` 을 각 칸에 쓴다. 줄 안 `<br>` 는 셀 안 줄바꿈.
                tcol, dcol = n["열"]["제목"], n["열"]["설명"]
                pairs = []
                for l in body:
                    if not l.strip():
                        continue
                    title, _, desc = l.partition("|")
                    pairs.append((_BR.sub("\n", title.strip()), _BR.sub("\n", desc.strip())))
                if pairs in ([(UNDECIDED, "")], [(NOT_APPLICABLE, "")]):
                    pairs = []
                if not pairs:
                    if n.get("필수"):
                        problem(sname, name, "필수 서술이 미정이거나 비어 있다")
                    ed.clear_range(first, last)
                elif len(pairs) > r2 - r1 + 1:
                    problem(sname, name, f"서술이 {len(pairs)}줄이라 범위 {n['위치']}({r2 - r1 + 1}행)를 넘는다")
                else:
                    ed.clear_range(first, last)
                    for i, (title, desc) in enumerate(pairs):
                        if title:
                            put(name, f"{tcol}{r1 + i}", title)
                        if desc:
                            put(name, f"{dcol}{r1 + i}", desc)
                continue
            if first == last:
                ed.clear_range(first, last, keep=first)
                text = "\n".join(l.rstrip() for l in _BR.sub("\n", "\n".join(body)).splitlines()).strip()
                put(name, first, text)
            elif len(lines) > r2 - r1 + 1:
                problem(sname, name, f"서술이 {len(lines)}줄이라 범위 {n['위치']}({r2 - r1 + 1}행)를 넘는다")
            else:
                ed.clear_range(first, last)
                for i, line in enumerate(lines):
                    put(name, f"{c1}{r1 + i}", line)

        # 해당 없음·작업본에 없는 시트에 지도 밖 템플릿 샘플이 남으면 알린다(지우지 않는다).
        # `견본_검사: true` 인 양식은 아래 남은 견본 검사(모든 시트, 거부)가 이것을 대신한다.
        if na and not check_leftover:
            pics = _drawing_count(raw, paths[sname])
            left = ed.valued_refs()
            if pics or left:
                parts = []
                if pics:
                    parts.append(f"그림·도형 {pics}개")
                if left:
                    parts.append(f"값이 있는 셀 {len(left)}개: {', '.join(left[:5])}{' …' if len(left) > 5 else ''}")
                warn(sname, "", f"템플릿 샘플({', '.join(parts)})이 남아 있다 — 엑셀에서 확인해 지우십시오")

    # 지도 `비우기` 범위의 값을 지운다(템플릿이 이미 비어 있어도 안전망). 지도가 맡은 영역과는 겹치지 않는다(load_map 이 검사).
    from checker import blank_template

    cleared = blank_template.Cleared()
    for sname, smap in map_sheets.items():
        if smap.get("비우기"):
            blank_template.clear_ranges(editor(sname), smap["비우기"], cleared)

    # 화면 그림(#335 C2): 지도 `화면:` 영역에 작업본 `#### <화면> 그림` 을 그린다. `비우기` 뒤에 그려야 지워지지 않는다.
    styles_ed = None
    previous: dict[str, object] = {}  # 지난 판(origin/main)의 작업본. 화면을 그릴 때 처음 한 번만 읽는다(#347)

    def previous_forms() -> dict | None:
        """origin/main 의 같은 작업본을 읽은 {양식: {시트: (Section, 소절들)}}. 첫 판이면 None. 읽지 못하면 비교 불능이라 ExportError."""
        if "forms" not in previous:
            if spec_rel is None:
                raise ExportError("작업본이 저장소(--root) 밖에 있어 지난 판(origin/main)과 비교하지 못했다 — 저장소 안의 작업본으로 다시 산출한다(검사 불능, 통과 아님)", form=form)
            state, got = _origin_main_text(root, spec_rel, compare_ref or "origin/main")
            if state == "unreadable":
                raise ExportError(f"{spec_rel} 의 지난 판과 비교하지 못했다 — git fetch 뒤 다시 산출한다(검사 불능, 통과 아님): {got}", form=form)
            if state == "first":
                previous["forms"] = None
            elif not re.search(r"(?m)^##\s+양식 항목\s*$", got):
                previous["forms"] = {}  # 지난 판에 양식 항목 절이 없다 — 화면 그림 절도 없다
            else:
                try:
                    previous["forms"] = parse_spec(got)
                except ExportError as e:
                    raise ExportError(f"{spec_rel} 의 지난 판(origin/main)을 읽지 못해 비교하지 못했다(검사 불능, 통과 아님): {e.reason}", form=form) from None
        return previous["forms"]  # type: ignore[return-value]

    captured: list[tuple[str, object]] = []  # 넣을 화면 캡처 그림(시트 이름, screen_capture.Placement)
    if srs is None:
        from checker import screen_draw
        from checker.cell_style import StylesXml

        for sname, smap in map_sheets.items():
            subs_of = spec_sections[sname][1] if sname in spec_sections else {}  # 해당 없음·작업본에 시트 절이 없으면 비어 있다
            for item in screen_draw.items(smap):
                body = subs_of.get(screen_draw.md_name(item))
                if body is None:
                    # 위 `na`(시트 절이 없어도 해당 없음으로 침)와 달리 여기는 명시한 해당 없음만 의도된 생략으로 본다 — 시트 절 자체가 없으면 빠뜨렸을 수 있어 경고한다.
                    if sname in spec_sections and spec_sections[sname][0].na:
                        continue  # 시트를 해당 없음으로 둔 것은 의도된 생략이다(예: 객체 1건으로 바로 들어가는 앱이 아닐 때의 Initial Screen)
                    if item["캡처"] and screen_draw.capture_name(item) in subs_of:
                        continue  # 셀로 그리는 대신 캡처 그림을 쓴 화면이다(#348)
                    warn(sname, screen_draw.md_name(item), f"{item['이름']} 은 작업본에 `#### {screen_draw.md_name(item)}` 절이 없어 그리지 않았다(영역 {item['영역']} 은 템플릿 그대로)")
                    continue
                if styles_ed is None:
                    if "xl/styles.xml" not in raw:
                        raise ExportError("템플릿에 styles.xml 이 없어 화면 서식을 그릴 수 없다", form=form, sheet=sname)
                    try:
                        styles_ed = StylesXml(raw["xl/styles.xml"].decode("utf-8-sig"))
                    except ExportError as e:
                        raise ExportError(e.reason, form=form, sheet=sname) from None
                old_body = None  # 첫 판이거나 지난 판에 그림 절이 없으면 표시 없이 그린다
                old_forms = previous_forms()
                if old_forms is not None:
                    old_body = old_forms.get(form, {}).get(sname, (None, {}))[1].get(screen_draw.md_name(item))
                    if old_body is None:
                        warn(sname, screen_draw.md_name(item), f"{item['이름']} 은 지난 판(origin/main)에 그림 절이 없어 변경 표시를 하지 않았다")
                try:
                    drawn = screen_draw.draw(editor(sname), styles_ed, item, body, sname, problem, old_body, warn)
                except ExportError as e:
                    raise ExportError(e.reason, form=form, sheet=sname, item=e.item) from None
                if drawn == 0:  # 거부(None)가 아니라 그릴 항목이 없는 경우
                    warn(sname, screen_draw.md_name(item), f"{item['이름']} 의 그림 절이 비어 있어(소절이 없다) 그리지 않았다(영역 {item['영역']} 은 템플릿 그대로)")

        # 화면 캡처(#348): 지도 `화면:` 의 `캡처:` 영역에 작업본 `#### <화면> 캡처` 의 PNG 를 넣고 설명 칸을 채운다. 그림 파트는 맨 끝(zip 조립)에서 붙인다.
        from checker import screen_capture

        for sname, smap in map_sheets.items():
            subs_of = spec_sections[sname][1] if sname in spec_sections else {}
            for item in screen_draw.items(smap):
                if not item["캡처"]:
                    continue
                cname = screen_draw.capture_name(item)
                body = subs_of.get(cname)
                if body is None:
                    if sname in spec_sections and spec_sections[sname][0].na:
                        continue
                    warn(sname, cname, f"{item['이름']} 은 작업본에 `#### {cname}` 절이 없어 캡처를 넣지 않았다(영역 {item['캡처']['영역']} 은 템플릿 그대로)")
                    continue
                ed = editor(sname)
                rels_raw = raw.get(paths[sname].rpartition("/")[0] + "/_rels/" + paths[sname].rpartition("/")[2] + ".rels")
                existing = screen_capture.has_drawing(ed.pre + ed.post, rels_raw.decode("utf-8", "replace") if rels_raw else None)
                try:
                    placed = screen_capture.plan(
                        item, body, sname, ed, root, form, problem, make_put(sname, ed),
                        picture_drawn=screen_draw.md_name(item) in subs_of, existing_drawing=existing,
                    )
                except ExportError as e:
                    raise ExportError(e.reason, form=form, sheet=sname, item=e.item or cname) from None
                if placed is not None:
                    captured.append((sname, placed))

    # 남은 견본 검사(#335 B): 이번 산출이 쓰지 않은 템플릿 값·그림·메모가 지도 `유지` 밖에 있으면 거부한다. 쓰기가 다 끝난 뒤에 본다.
    if check_leftover:
        from checker import leftover

        lp, lw = leftover.check(form, fmap, raw, paths, wb_xml, editor)
        problems += lp
        warnings += lw

    # 여러 줄 값을 쓴 칸(#1152): 양식에서 줄바꿈이 꺼진 칸이면 줄바꿈만 켠 서식을 입힌다(나머지 서식은 그대로).
    # 안 켜면 엑셀이 한 줄로 보여 첫 줄 말고는 안 보이고, 아래 높이 어림도 그 칸을 건너뛴다.
    styles_xml = raw["xl/styles.xml"].decode("utf-8-sig") if "xl/styles.xml" in raw else None
    wrap_probe = TallEstimator("", styles_xml)
    for sname, ed, item, ref, text, label, header in written:
        if "\n" not in _CTRL.sub("", text).replace("\r", "\n").strip():
            continue
        style = ed.style_of(ref)
        if style is not None and style.isdigit() and int(style) < len(wrap_probe.xfs) and wrap_probe.xfs[int(style)][1]:
            continue  # 양식 서식에 이미 줄바꿈이 있다
        if styles_xml is None:
            warn(sname, label or item, f"{ref} 에 여러 줄 값을 썼는데 템플릿에 styles.xml 이 없어 줄바꿈 서식을 켜지 못했다 — 엑셀에서 첫 줄만 보일 수 있다")
            continue
        if styles_ed is None:
            from checker.cell_style import StylesXml

            styles_ed = StylesXml(styles_xml)
        try:
            ed.set_style(ref, str(styles_ed.derive(style, {"줄바꿈": True})))
        except ExportError as e:
            warn(sname, label or item, f"{ref} 에 여러 줄 값을 썼는데 줄바꿈 서식을 켜지 못했다({e.reason}) — 엑셀에서 첫 줄만 보일 수 있다")
    if styles_ed is not None and styles_ed.dirty:
        styles_xml = styles_ed.render()  # 위에서(또는 화면 서식이) 더한 xf 까지 보고 어림한다

    # 쓴 셀이 두 줄 이상이면 그 행의 고정 높이를 풀어 엑셀이 내용에 맞추게 하고(#1152 — 전에는 SRS 표만),
    # 엑셀 행 높이 상한을 넘어 잘릴지 어림한다(type: cell-too-tall).
    estimators: dict[str, TallEstimator] = {}
    for sname, ed, item, ref, text, label, header in written:
        est = estimators.get(sname)
        if est is None:
            est = estimators[sname] = TallEstimator(ed.pre + ed.post, styles_xml)
        got = est.estimate(ref, _CTRL.sub("", text), ed.style_of(ref))
        if got and text.strip():
            # 세로 병합 칸은 estimate 가 None 이라 여기 오지 않는다(엑셀이 자동 맞춤을 안 한다).
            num = split_ref(ref)[1]
            row_obj = ed.rows.get(num)
            fixed = None
            if row_obj is not None:
                a = dict(row_obj.attrs)
                try:
                    fixed = float(a["ht"]) if a.get("customHeight") in ("1", "true") and "ht" in a else None
                except ValueError:
                    fixed = None
            line_pt = got[1] / got[0]
            # 한 줄짜리 고정 행(두 줄 높이 미만)이면 어림과 상관없이 푼다: 어림은 글꼴 폭을 모르는 글자 수 셈이라 열 너비에 꽉 찬
            # 짧은 글을 한 줄로 잘못 본다(#1156, Excel 은 「PP AUTO1」 을 두 줄로 접었다). 풀면 Excel 이 열 때 내용에 맞춘다.
            # 그보다 넉넉한 고정 행은 양식이 일부러 잡은 높이라 어림이 넘칠 때만 푼다.
            if fixed is not None and (fixed < 2 * line_pt or got[1] > fixed):
                ed.autofit(num)
        if got and got[1] > MAX_ROW_HEIGHT_PT:
            col, row = split_ref(ref)
            shown = label or item
            warnings.append({
                "form": form, "sheet": sname, "item": shown, "type": "cell-too-tall",
                "row": row, "column": header or col, "cell": ref, "req": label,
                "est_lines": got[0], "est_height_pt": got[1], "limit_pt": MAX_ROW_HEIGHT_PT,
                "reason": (
                    f"{shown} 의 {header or col} 칸({ref})이 열 너비 기준으로 약 {got[0]}줄(약 {got[1]:g}pt)이라 "
                    f"엑셀 행 높이 상한 {MAX_ROW_HEIGHT_PT:g}pt 를 넘어 위아래가 잘릴 것으로 보인다(어림값). "
                    "요약만 남기고 세부 내용은 다른 열(Acceptance Criteria 등)로 나눈다"
                ),
            })

    if fmap.get("드롭다운_위반") == "거부":  # 목록 밖 값을 경고가 아니라 거부로 본다(#1127). 검사 불능(dropdown-unchecked)은 경고 그대로
        problems += [w for w in warnings if w.get("type") == "dropdown"]
        warnings = [w for w in warnings if w.get("type") != "dropdown"]

    # 파일명
    if srs is not None:
        head = srs.meta
    else:
        # 작업본 머리의 `버전: x.y` 줄(#576). 형식이 틀리면 없는 것으로 보아 빈 버전 파일명을 거부한다.
        head = dict(meta or {})
        if not re.fullmatch(r"[vV]?\d+\.\d+", head.get("버전", "")):
            head.pop("버전", None)
    out_name = out_file.name if out_file is not None else _file_name(form, fmap, map_sheets, spec_sections, md_values, problem, head)
    if captured and out_name and out_file is None:  # 캡처 그림 파일 이름의 판이 이 산출 판과 같아야 한다(옛 판 캡처를 조용히 넣지 않는다, #348)
        from checker import screen_capture

        want = screen_capture.file_version(out_name)
        for sname, p in captured:
            if want is None:
                problem(sname, p.label, f"산출 파일 이름 {out_name!r} 에서 판 번호(`_v0.1`)를 찾지 못해 캡처 {p.path} 의 판을 대조하지 못한다(검사 불능이라 넣지 않는다)")
            elif p.version != want:
                problem(sname, p.label, f"캡처 {p.path} 는 v{p.version} 판인데 이번 산출은 v{want} 다 — 캡처가 옛 판이다. 지금 화면을 다시 캡처해 파일 이름을 `_v{want}` 로 하고 경로를 고친다")
    if out_file is not None:
        bad = [c for c in FORBIDDEN_NAME_CHARS if c in out_name]
        if bad:
            problem("", "파일명", f"미리보기 파일 이름 {out_name!r} 에 쓸 수 없는 문자 {' '.join(bad)} 가 있다")
        out_path = None if bad else out_file
    else:
        out_path = _out_path(form, fmap, map_path, root, out_name, problem, replaced, compare_ref is not None) if out_name else None

    unique: list[dict] = []
    for p in problems:
        if p not in unique:
            unique.append(p)
    if unique or out_path is None:
        return [], unique, warnings

    # 쓸 바이트를 만든다. 바뀐 시트와 workbook.xml 말고는 그대로 복사한다.
    changed = {paths[s]: ed for s, ed in editors.items() if ed.dirty}
    has_formula = any(
        re.search(rb"<f[\s>/]", data) for name, data in raw.items() if name.startswith("xl/worksheets/sheet")
    )
    rendered = {path: ed.render() for path, ed in changed.items()}
    new_wb = wb_xml
    if has_formula:
        new_wb = _with_full_calc(new_wb)
    for s_name, ed in editors.items():
        if ed.dirty and ed.filter_change:
            new_wb = _extend_filter_database(new_wb, s_name, *ed.filter_change)
    extra: dict[str, bytes] = {}  # 지운 문자열의 공유 문자열 항목 비우기
    if cleared.sst_ids:
        view = dict(raw)
        for path, text in rendered.items():
            view[path] = (b"\xef\xbb\xbf" if raw[path].startswith(b"\xef\xbb\xbf") else b"") + text.encode("utf-8")
        sst_path, n_blank, _ = blank_template.blank_strings(view, cleared)
        if n_blank:
            extra[sst_path] = view[sst_path]
    if styles_ed is not None and styles_ed.dirty:  # 화면 서식이 덧붙인 styles.xml(시트들이 하나를 공유한다)
        bom = b"\xef\xbb\xbf" if raw["xl/styles.xml"].startswith(b"\xef\xbb\xbf") else b""
        extra["xl/styles.xml"] = bom + styles_ed.render().encode("utf-8")
    new_parts: dict[str, bytes] = {}  # 화면 캡처 그림이 더하는 새 파트(drawing·media·rels). 남은 견본 검사 뒤에 붙으므로 견본으로 오인되지 않는다(#348)
    if captured:
        from checker import screen_capture

        by_sheet: dict[str, list] = {}
        for sname, p in captured:
            by_sheet.setdefault(sname, []).append(p)
        try:
            cap_changed, new_parts = screen_capture.assemble(raw, paths, rendered, by_sheet)
        except ExportError as e:
            raise ExportError(e.reason, form=form) from None
        extra.update(cap_changed)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zo:
        for info in infos:
            data = raw[info.filename]
            if info.filename in changed:
                bom = b"\xef\xbb\xbf" if data.startswith(b"\xef\xbb\xbf") else b""
                data = bom + rendered[info.filename].encode("utf-8")
            elif info.filename in extra:
                data = extra[info.filename]
            elif info.filename == "xl/workbook.xml" and new_wb != wb_xml:
                data = new_wb.encode("utf-8")
            zo.writestr(copy.copy(info), data)
        for name, data in new_parts.items():
            zi = zipfile.ZipInfo(name, date_time=infos[0].date_time if infos else (1980, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zo.writestr(zi, data)
    return [(out_path, buf.getvalue())], [], warnings


def table_template_last(ed: SheetXml, t: dict) -> int:
    """표의 템플릿 데이터 영역 마지막 행. `최대_행` 이 있으면 그 범위 끝, 없으면 값이 이어지는 마지막 행(없으면 시작_행-1)."""
    start = int(t["시작_행"])
    if t.get("최대_행") is not None:
        return start + int(t["최대_행"]) - 1
    letters = [str(v) for v in (t.get("열") or {}).values()]
    last = start - 1
    while any(ed.has_value(f"{c}{last + 1}") for c in letters):
        last += 1
    return last


def _block_roles(rows: list[dict[str, str]], group_col: str, counts: list[int] | None = None) -> list[str]:
    """산출 행마다 묶음 안 위치(`서식_행` 키)를 낸다. `rows` 는 펼치기 전 md 행이고 `counts[k]` 는 md 행 k 가 펼쳐진 산출 행 수
    (기본 1)다. 묶음_열에 값이 있는 md 행에서 묶음이 시작하고, 첫 행에 값이 없으면 첫 행부터 첫 시작 전까지가 한 묶음이다.
    한 md 행에서 나온 줄은 늘 한 묶음이다. 한 행짜리는 `한_행`, 아니면 `첫`·`중간`…·`끝`."""
    if not rows:
        return []
    counts = counts or [1] * len(rows)
    bounds = sorted({i for i, r in enumerate(rows) if r.get(group_col)} | {0}) + [len(rows)]
    roles: list[str] = []
    for a, b in zip(bounds, bounds[1:]):
        n = sum(counts[a:b])
        roles += ["한_행"] if n == 1 else ["첫"] + ["중간"] * (n - 2) + ["끝"]
    return roles


def fill_ranges(ed: SheetXml, smap: dict) -> list[str]:
    """지도가 '채울 자리' 로 정한 곳 중 산출이 값 없이 두면 비우는 범위들.

    칸 `위치`(`자동` 칸은 산출이 건드리지 않으니 뺀다), 표 데이터 영역(머리글 행 제외, 열마다), 서술 `위치`(두 칸 `열` 이어도 범위 전체).
    산출의 비우기와 빈 양식(`checker.blank_template`)이 같이 쓴다 — 빈 양식 = 산출이 아무 값도 안 넣었을 때의 모습.
    """
    out: list[str] = []
    for f in smap.get("칸") or []:
        if isinstance(f, dict) and f.get("위치") and not f.get("자동"):
            out.append(str(f["위치"]))
    for t in smap.get("표") or []:
        if not isinstance(t, dict) or not isinstance(t.get("열"), dict) or t.get("시작_행") is None:
            continue
        start, last = int(t["시작_행"]), table_template_last(ed, t)
        from checker import expand  # expand 가 이 모듈을 불러 순환하므로 호출할 때 가져온다

        out += expand.fill_ranges(t, start, last)  # 표 오른쪽으로 펼치는 열(머리글 행·표시 영역)
        if last < start:
            continue
        for c in dict.fromkeys(str(v) for v in t["열"].values()):
            out.append(f"{c}{start}:{c}{last}")
    for n in smap.get("서술") or []:
        if isinstance(n, dict) and n.get("위치"):
            out.append(str(n["위치"]))
    return out


def _write_table(
    form, sname, tname, t, tables, subs, ed, md_values, problem, sheet_tops, put,
    srs_rows: tuple[list[dict[str, str]], list[str]] | None = None, check=None, row_check=None, sections=None,
) -> None:
    """표를 쓴다. `srs_rows` 가 있으면 (행들, 행 이름들)을 그대로 쓰고 작업본 표는 읽지 않는다."""
    cols = {norm(k): str(v) for k, v in (t.get("열") or {}).items()}
    start = int(t["시작_행"])
    max_rows = int(t["최대_행"]) if t.get("최대_행") is not None else None
    partner = norm(t["짝"]) if t.get("짝") else None
    if partner and partner not in tables:
        raise ExportError(f"표 {tname!r} 의 짝 {partner!r} 이 지도에 없다", form=form, sheet=sname, item=tname)

    labels: list[str] | None = None
    if srs_rows is not None:
        md_rows, labels = srs_rows
    else:
        md_rows = _md_table_rows(form, sname, tname, cols, subs, problem, extra=_extra_names(t))
        if partner is None:
            md_rows = [r for r in md_rows if any(v for v in r.values())]
        else:
            pr = _md_table_rows(form, sname, partner, {norm(k): v for k, v in (tables[partner].get("열") or {}).items()}, subs, extra=_extra_names(tables[partner]))
            if len(pr) != len(md_rows) and tname < partner:
                problem(sname, tname, f"짝 표 {partner!r} 와 행 수가 다르다({len(md_rows)}행 대 {len(pr)}행)")
    md_values.setdefault("tables", {})[tname] = [r for r in md_rows if any(v for v in r.values())]
    if t.get("필수") and not md_values["tables"][tname]:
        problem(sname, tname, "필수 표가 미정이거나 비어 있다")

    # 행 펼치기
    out_rows: list[dict[str, str]] = []
    out_labels: list[str] = []
    out_counts: list[int] = []  # md 행 하나가 펼쳐진 산출 행 수(묶음 경계는 펼치기 전 md 행 단위)
    split_rows = t.get("여러_줄") == "행"
    for k, r in enumerate(md_rows):
        label = labels[k] if labels else ""
        if split_rows:
            lines = {c: _BR.split(v) if v else [""] for c, v in r.items()}
            h = max(len(v) for v in lines.values()) if lines else 1
            for i in range(h):
                out_rows.append({c: (v[i].strip() if i < len(v) else "") for c, v in lines.items()})
                out_labels.append(label)
            out_counts.append(h)
        else:
            out_rows.append({c: _BR.sub("\n", v) for c, v in r.items()})
            out_labels.append(label)
            out_counts.append(1)
    header_of = {}
    for name, letter in cols.items():
        header_of.setdefault(letter, name)
    if max_rows is not None and len(out_rows) > max_rows:
        problem(sname, tname, f"행이 최대 {max_rows}행을 넘었다({len(out_rows)}행)")
        return

    # 템플릿의 데이터 영역
    letters = list(cols.values())
    tmpl_last = table_template_last(ed, t)

    last_row = start + len(out_rows) - 1
    if max_rows is None and last_row > tmpl_last:
        below = [n for top, n in sheet_tops if top > start]
        below += [
            f"표 {norm(o['이름'])}" for o in tables.values()
            if o is not t and int(o["시작_행"]) > start
        ]
        if below:
            problem(sname, tname, f"행이 템플릿 데이터 행보다 늘어나는데 아래에 다른 항목({below[0]})이 있어 행을 더할 수 없다")
            return

    clone = tmpl_last if tmpl_last >= start else None
    # 빈 양식(견본 값을 지운 템플릿)은 값이 없어 tmpl_last 가 시작_행-1 이다. 그래도 늘어난 행이 서식 없이 만들어지지
    # 않게 시작 행의 서식을 복제 원본으로 쓴다. 이미 있는 셀은 건드리지 않는다(템플릿에 남은 행 서식을 지키려고).
    blank_clone = clone is None and any(ed.style_of(f"{c}{start}") for c in letters)
    if blank_clone:
        clone = start

    # 지도 `서식_행`·`묶음_열`: 묶음마다 템플릿의 그 서식 행을 복제한다(견본이 이벤트마다 테두리로 상자를 친 모양).
    # 쓰다 보면 서식 행 자체가 바뀌므로 먼저 읽어 둔다.
    role_style: dict[str, dict[str, str]] = {}
    role_attrs: dict[str, list[tuple[str, str]]] = {}
    roles: list[str] = []
    style_last = tmpl_last
    if t.get("서식_행"):
        fmt_rows = {str(k): int(v) for k, v in t["서식_행"].items()}
        for role, fr in fmt_rows.items():
            role_style[role] = {}
            for c in dict.fromkeys(letters):
                s = ed.style_of(f"{c}{fr}")
                if not s:
                    raise ExportError(
                        f"표 {tname!r} 의 `서식_행` {role}({fr}행) 의 {c} 칸이 템플릿에 없거나 서식이 없어 서식을 복제할 수 없다",
                        form=form, sheet=sname, item=tname,
                    )
                role_style[role][c] = s
            role_attrs[role] = ed.row_format_attrs(fr)
        roles = _block_roles(md_rows, str(t["묶음_열"]), out_counts)
        style_last = max(tmpl_last, *fmt_rows.values())
    # 이름(열 머리글) → md 열 문자
    for i, row in enumerate(out_rows):
        rn = start + i
        new_row = max_rows is None and rn > tmpl_last
        fmt = role_style.get(roles[i]) if roles else None
        for c in letters:
            ref = f"{c}{rn}"
            val = row.get(c, "")
            if val:
                if fmt:
                    style = fmt[c]
                elif new_row and clone:
                    style = None if blank_clone and ed.cell(ref) else ed.style_of(f"{c}{clone}")
                else:
                    style = None
                put(tname, ref, val, label=out_labels[i], header=header_of.get(c, c),
                    style=style, clone_row=clone if new_row else None)
                if check:
                    check(tname, out_labels[i] or f"{rn}행", header_of.get(c, c), ref, val)
            elif not new_row:
                ed.clear(ref)
            elif clone:
                ed.blank(ref, ed.style_of(f"{c}{clone}"), clone)
            if fmt:
                ed.set_style(ref, fmt[c])  # 값이 빈 칸에도 같은 서식(상자 테두리)을 입힌다
        if fmt:
            ed.set_row_format(rn, role_attrs[roles[i]])
        ed.unhide(rn)
        if any(row.get(c) for c in letters):
            if srs_rows is not None:
                ed.autofit(rn)  # 여러 줄 칸이 템플릿의 고정 줄 높이에 잘리지 않게
            if row_check:
                row_check(tname, out_labels[i] or f"{rn}행", rn, [c for c in letters if row.get(c)])
    for rn in range(start + len(out_rows), style_last + 1):
        for c in letters:
            ed.clear(f"{c}{rn}")
    if role_style:
        # 템플릿 행보다 산출 행이 적으면 남는 템플릿 행의 서식(상자 테두리 등)을 열 기본 서식으로 되돌리고 행 서식(색·테두리)도
        # 지운다(`서식_지우기` 와 같은 결과; 높이·숨김은 그대로).
        from checker import blank_template

        for rn in range(start + len(out_rows), style_last + 1):
            ed.set_row_format(rn, [])
            for c in dict.fromkeys(letters):
                ed.reset_style(f"{c}{rn}", blank_template._col_style(ed.pre, col2n(c)))
    if t.get("펼침"):
        from checker import expand  # expand 가 이 모듈을 불러 순환하므로 호출할 때 가져온다

        mk = expand.mark_column(t)
        extras = [row.get(EXTRA_PREFIX + mk, "") for row in out_rows] if mk else []
        for i, row in enumerate(out_rows):  # 엑셀 열에 쓸 값이 없고 작업본 전용 열에만 값이 있는 행은 빈 행으로 나가므로 거부한다
            only = [k[len(EXTRA_PREFIX):] for k, v in row.items() if k.startswith(EXTRA_PREFIX) and v]
            if only and not any(row.get(c) for c in letters):
                problem(sname, tname, f"{i + 1}번째 행은 엑셀 열에 쓸 값이 없고 작업본 전용 열({', '.join(only)})에만 값이 있다 — 메뉴 정보를 채우거나 행을 지운다")
        expand.write(form, sname, tname, t, sections or {}, extras, start, max(tmpl_last, start + len(out_rows) - 1), ed, put, problem,
                     clone=clone, tmpl_last=tmpl_last)


def _md_table_rows(form, sname, tname, cols_by_name, subs, problem=None, extra=()) -> list[dict[str, str]]:
    """작업본의 `#### <표>` 표를 {열 문자: 값} 행들로 바꾼다. 열 이름이 지도에 없으면 읽지 못함.

    `extra` 는 작업본에만 있는 열 이름들(`md_전용`, 펼침 `표시.열`)이다. 엑셀 열이 아니라 `@이름` 키로 담는다."""
    body = subs.get(tname)
    if not body:
        return []
    parsed = _parse_table(body, f"{form} · {sname} · {tname}")
    if not parsed:
        return []
    header, rows, bad = parsed
    if problem:
        for n, cnt in bad:
            problem(sname, tname, f"{n}번째 행의 셀 수({cnt})가 머리글({len(header)})과 다르다")
    # cols_by_name: {정규화한 머리글: 열 문자}
    letters = []
    for h in header:
        if h in cols_by_name:
            letters.append(cols_by_name[h])
        elif h in extra:
            letters.append(EXTRA_PREFIX + h)
        else:
            raise ExportError(f"작업본 표 {tname!r} 의 열 {h!r} 이 양식 지도에 없다", form=form, sheet=sname, item=tname)
    return [{L: _clean(v) for L, v in zip(letters, r)} for r in rows]


def srs_table_names(t: dict) -> tuple[dict[str, str], set[str], str | None]:
    """SRS 원본 표 지도 → ({정규화한 열 이름: 열 문자}, md 전용 이름들(엔진 기본 포함), 번호 열 이름)."""
    cols = {norm(k): str(v) for k, v in (t.get("열") or {}).items()}
    md_only = {norm(x) for x in (t.get("md_전용") or [])} | {SRS_NEXT_STEP_COL}
    id_name = norm(t["번호_열"]) if t.get("번호_열") else None
    return cols, md_only, id_name


def srs_allowed(t: dict) -> tuple[list[str], list[str]]:
    """지도 표 하나에서 (SRS 요구사항 표에 쓸 수 있는 열, 상세 절 `####` 에 쓸 수 있는 소제목).

    표 열은 `ID` + 지도 `열` + md 전용(`md_전용`, 엔진 기본 `다음 단계`). 상세 절 소제목은 지도 `열`(번호 열 제외) +
    md 전용. 빠진 열은 허용이다(#243) — 여기는 *쓸 수 있는* 이름만 정한다. 검사(`checker.rules.form_columns`)와 산출이
    같은 목록을 쓰도록 한 곳에 둔다.
    """
    cols, md_only, id_name = srs_table_names(t)
    extra = sorted(md_only - set(cols), key=lambda x: (x == SRS_NEXT_STEP_COL, x))
    return ["ID"] + list(cols) + extra, [c for c in cols if c != id_name] + extra


def srs_offenders(
    srs: SrsDoc, header_ok: list[str], detail_ok: list[str]
) -> tuple[list[str], dict[str, list[str]]]:
    """SRS 의 (양식 밖 표 열들, {REQ: 양식 밖 상세 소제목들}). 이름은 parse_srs 가 이미 정규화했다."""
    bad_header = list(dict.fromkeys(h for h in srs.header if h not in header_ok))
    bad_detail = {}
    for rid, fields in srs.details.items():
        bad = [f for f in fields if f not in detail_ok]
        if bad:
            bad_detail[rid] = bad
    return bad_header, bad_detail


NEXT_FIX_MAP = "다음: 양식 지도에 있는 열 이름으로 고치거나, 지도에 정말 필요한 열이면 양식 지도(templates/forms/)를 먼저 고친다."


def _extra_names(t: dict) -> list[str]:
    from checker import expand  # expand 가 이 모듈을 불러 순환하므로 호출할 때 가져온다

    return expand.extra_names(t)


def spec_offenders(
    sec: Section, subs: dict, smap: dict, sections: dict | None = None
) -> list[tuple[str, str, list[str]]]:
    """작업본 한 시트의 양식 밖 항목 → [(분류, 이름, 허용 이름들)]. 분류: 칸 / 표·서술 / `표 <이름> 의 열` / `표 <이름> 의 <표시 열> 값`.

    `sections` 는 같은 양식의 {시트: (Section, 소절들)} 이다. 있으면 펼침 `표시` 열의 값이 원본 목록에 있는지도 본다.

    표 머리글이 깨졌으면 ExportError(읽지 못함)를 그대로 올린다.
    """
    fields = [norm(f["항목"]) for f in smap.get("칸", []) or []]
    tables = {norm(t["이름"]): t for t in smap.get("표", []) or []}
    texts = [norm(n["이름"]) for n in smap.get("서술", []) or []]
    from checker import screen_draw  # screen_draw 가 이 모듈을 불러 순환하므로 호출할 때 가져온다

    screen_items = screen_draw.items(smap)
    screens = {screen_draw.md_name(i): i for i in screen_items}  # `#### 화면 1 그림` (지도에 `화면:` 이 있을 때만)
    captures = {screen_draw.capture_name(i): i for i in screen_items if i["캡처"]}  # `#### 화면 1 캡처` (지도 `화면:` 항목에 `캡처:` 가 있을 때만, #348)
    allowed = list(tables) + texts + list(screens) + list(captures)
    out: list[tuple[str, str, list[str]]] = []
    out += [("칸", n, fields) for n in sec.fields if n not in fields]
    out += [("표·서술", n, allowed) for n in subs if n not in tables and n not in texts and n not in screens and n not in captures]
    for n, body in subs.items():
        if n in screens:
            out += screen_draw.offenders(screens[n], body)
        elif n in captures:
            out += screen_draw.capture_offenders(captures[n], body)
    for n, body in subs.items():
        if n not in tables or not body:
            continue
        parsed = _parse_table(body, n)
        if not parsed:
            continue
        ok = [norm(k) for k in (tables[n].get("열") or {})] + [x for x in _extra_names(tables[n]) if x not in tables[n].get("열", {})]
        out += [(f"표 {n} 의 열", h, ok) for h in dict.fromkeys(parsed[0]) if h not in ok]
        if sections is not None:
            from checker import expand

            bad = expand.unknown_marks(sections, tables[n], parsed[0], parsed[1])
            if bad:
                mk, values, allowed = bad
                out += [(f"표 {n} 의 {mk} 값", v, expand.shown(allowed)) for v in values]
    return out


ROWS_FORBIDDEN = "행_금지"  # 지도 표 키: 작업본에 행을 쓰면 안 되는 표(사람 정보 등). 값은 사유 글자(#1126)
SPEC_CHECK = "Spec_대조"  # 지도 표 키: 산출할 때 이 표의 카탈로그 열을 Spec 의 Launchpad 카탈로그와 대조한다(#1126)
_SPEC_CHECK_KEYS = {"열", "폴더"}


def table_key_problems(t: dict) -> list[str]:
    """표의 `행_금지`·`Spec_대조`·`되가져오기`(#1123) 오류(지도 오류)."""
    from checker import import_xlsx  # import_xlsx 가 export 를 불러 순환하므로 호출할 때 가져온다

    out: list[str] = import_xlsx.map_problems(t)
    rf = t.get(ROWS_FORBIDDEN)
    if rf is not None and not (isinstance(rf, str) and rf.strip()):
        out.append(f"`{ROWS_FORBIDDEN}` 은 행을 쓰면 안 되는 사유 글자여야 한다")
    sc = t.get(SPEC_CHECK)
    if sc is None:
        return out
    if not isinstance(sc, dict):
        return out + [f"`{SPEC_CHECK}` 는 {{열: <카탈로그 열>, 폴더: <Spec 폴더>}} 사전이어야 한다"]
    stray = [str(k) for k in sc if k not in _SPEC_CHECK_KEYS]
    if stray:
        out.append(f"`{SPEC_CHECK}` 에 모르는 키가 있다: {', '.join(stray)}(쓸 수 있는 키: 열, 폴더)")
    cols = [norm(str(k)) for k in (t.get("열") or {})] if isinstance(t.get("열"), dict) else []
    if not isinstance(sc.get("열"), str) or norm(sc["열"]) not in cols:
        out.append(f"`{SPEC_CHECK}.열` {sc.get('열')!r} 이 이 표의 `열` 에 없다(열: {', '.join(cols)})")
    folder = sc.get("폴더", "docs/spec")
    if not isinstance(folder, str) or not folder.strip() or Path(folder).is_absolute() or ".." in Path(folder).parts:
        out.append(f"`{SPEC_CHECK}.폴더` {folder!r} 는 저장소 안 상대 경로여야 한다")
    return out


def forbidden_rows(subs: dict, smap: dict) -> list[tuple[str, int, str]]:
    """`행_금지` 표에 값이 있는 행 → [(표 이름, 행 수, 사유)]. 머리글만 있는 표는 통과다.

    표가 아닌 글이 들어 있어도 한 행으로 센다(사람 정보를 글로 적어 피해 가지 않게). 표 구조 오류는 spec_offenders 가 먼저 알린다."""
    out: list[tuple[str, int, str]] = []
    for t in smap.get("표") or []:
        reason = t.get(ROWS_FORBIDDEN)
        if not isinstance(reason, str) or not reason.strip():
            continue
        name = norm(t["이름"])
        body = subs.get(name)
        if not body:
            continue
        try:
            parsed = _parse_table(body, name)
        except ExportError:
            parsed = None
        if parsed:
            n = sum(1 for r in parsed[1] if any(_clean(c) for c in r))
            n += sum(1 for l in body if l.strip() and not l.lstrip().startswith("|"))
        else:
            n = sum(1 for l in body if l.strip())
        if n:
            out.append((name, n, reason.strip()))
    return out


def forbidden_rows_message(tname: str, n: int, reason: str) -> str:
    return f"작업본에 행을 쓰지 않는 표에 값이 있는 줄이 {n}개 있다 — {reason}. 다음: 그 줄을 지우고 머리글만 남긴다(지도 `{ROWS_FORBIDDEN}`)."


def spec_check_warnings(form: str, sname: str, tname: str, t: dict, subs: dict, root: Path) -> list[dict]:
    """지도 `Spec_대조` 가 있는 표의 카탈로그를 Spec 의 Launchpad 카탈로그와 대조한 경고들(#1126).

    빠진 카탈로그는 `catalog-missing`, 대조하지 못한 Spec 은 `catalog-unchecked`(검사 불능 — 통과 아님)다. 배정하지 않기로 한
    카탈로그가 있을 수 있어 거부하지 않는다."""
    from checker import role_check  # role_check 가 이 모듈을 불러 순환하므로 호출할 때 가져온다

    sc = t.get(SPEC_CHECK)
    if not isinstance(sc, dict):
        return []
    have: set[str] = set()
    body = subs.get(tname)
    parsed = _parse_table(body, f"{form} · {sname} · {tname}") if body else None
    if parsed and norm(sc["열"]) in parsed[0]:
        i = parsed[0].index(norm(sc["열"]))
        have = {c for r in parsed[1] for c in role_check.catalogs_in(r[i])}
    folder = root / str(sc.get("폴더", "docs/spec"))
    base = {"form": form, "sheet": sname, "item": tname}
    if not folder.is_dir():
        return [dict(base, type="catalog-unchecked",
                     reason=f"Spec 폴더 {sc.get('폴더', 'docs/spec')} 가 없어 카탈로그를 대조하지 못했다 — 통과가 아니다")]
    rep = role_check.compare(have, sorted(folder.glob("DEV-*.md")))
    out = [dict(base, type="catalog-missing", spec=m["spec"], catalog=m["catalog"],
                reason=f"{m['spec']} 의 카탈로그 {m['catalog']}(타일 {m['tile']!r})이 {tname} 표에 없다 — 어느 Role 에도 배정되지 않는다")
           for m in rep["missing"]]
    out += [dict(base, type="catalog-unchecked", spec=u["spec"],
                 reason=(f"{u['spec']}: " if u["spec"] else "") + f"{u['reason']} — 대조하지 못했다(통과 아님)")
            for u in rep["unchecked"]]
    return out


def _srs_table_rows(form, sname, tname, t, srs: SrsDoc, problem) -> tuple[list[dict[str, str]], list[str]]:
    """SRS 요구사항 표 + 상세 절 → ({열 문자: 값} 행들, 행 이름(REQ-xxx)들).

    md 표 열은 지도 `열` 이름이거나 `ID`(→ `번호_열` 에 REQ 번호의 숫자) 거나 `다음 단계`(엔진 기본 md 전용)
    거나 지도 `md_전용` 에 적힌 열이다.
    상세 절 `#### <열 이름>` 은 지도 `열` 의 해당 칸 값이 된다. 그 밖의 이름은 읽지 못함(오타를 조용히 버리지 않는다).
    """
    cols, md_only, id_name = srs_table_names(t)
    if id_name and id_name not in cols:
        raise ExportError(f"표 {tname!r} 의 번호_열 {id_name!r} 이 지도 열에 없다", form=form, sheet=sname, item=tname)
    if "ID" not in srs.header:
        raise ExportError("SRS 요구사항 표에 `ID` 열이 없다", form=form, sheet=sname, item=tname)
    if len(set(srs.header)) != len(srs.header):
        raise ExportError("SRS 요구사항 표에 같은 이름의 열이 둘 이상 있다", form=form, sheet=sname, item=tname)
    header_ok, detail_ok = srs_allowed(t)
    bad_header, bad_detail = srs_offenders(srs, header_ok, detail_ok)
    if bad_header:
        raise ExportError(
            f"SRS 요구사항 표에 양식 밖 열이 있어 산출하지 않았다(엑셀에서 조용히 빠지는 일이 없게 멈춘다): {', '.join(map(repr, bad_header))}. "
            f"허용: {', '.join(header_ok)}. {NEXT_FIX_MAP}",
            form=form, sheet=sname, item=bad_header[0],
        )
    letters: list[str | None] = [None if h == "ID" or h in md_only else cols[h] for h in srs.header]
    for n, cnt in srs.bad:
        problem(sname, tname, f"요구사항 표 {n}번째 행의 셀 수({cnt})가 머리글({len(srs.header)})과 다르다")

    all_ids = {r[srs.header.index("ID")].strip() for r in srs.rows}
    for rid, fields in srs.details.items():
        if rid not in all_ids:
            raise ExportError(f"`### {rid}` 상세 절에 해당하는 요구사항 표 행이 없다", form=form, sheet=sname, item=rid)
    if bad_detail:
        found = "; ".join(f"{rid}: " + ", ".join(f"`#### {x}`" for x in bad) for rid, bad in bad_detail.items())
        raise ExportError(
            f"SRS 상세 절에 양식 밖 소제목이 있어 산출하지 않았다: {found}. 허용: {', '.join(detail_ok)}. {NEXT_FIX_MAP}",
            form=form, sheet=sname, item=next(iter(bad_detail)),
        )

    rows: list[dict[str, str]] = []
    labels: list[str] = []
    seen: set[str] = set()
    id_at = srs.header.index("ID")
    for r in srs.rows:
        rid = r[id_at].strip()
        m = _REQ_ID.match(rid)
        if not m:
            problem(sname, rid or "(빈 ID)", f"요구사항 표의 ID {rid!r} 가 `REQ-숫자` 모양이 아니다")
            continue
        if rid in seen:
            problem(sname, rid, "요구사항 표에 같은 ID 가 두 줄 이상 있다")
            continue
        seen.add(rid)
        row: dict[str, str] = {}
        if id_name:
            row[cols[id_name]] = str(int(m.group(1)))
        for letter, v in zip(letters, r):
            if letter:
                row[letter] = _clean(v)
        for fname, body in srs.details.get(rid, {}).items():
            body = _clean(body)
            if fname in md_only or not body:
                continue
            if row.get(cols[fname]):
                problem(sname, rid, f"{fname} 이 표 칸과 상세 절 양쪽에 적혀 있다 — 한쪽만 둔다")
            else:
                row[cols[fname]] = body
        rows.append(row)
        labels.append(rid)
    if not rows and not srs.bad:
        problem(sname, tname, "요구사항 표에 산출할 요구사항 줄이 없다")
    return rows, labels


def _file_name(form, fmap, map_sheets, spec_sections, md_values, problem, meta=None) -> str | None:
    out = fmap["산출"]
    slots = out.get("자리") or {}
    ok = True

    def value_of(name: str) -> str | None:
        spec = slots.get(name)
        if spec is None:
            # 같은 이름의 칸
            for sname, sm in map_sheets.items():
                for f in sm.get("칸", []) or []:
                    if norm(f["항목"]) == name:
                        return _field_value(spec_sections, sname, name)
            raise ExportError(f"파일명의 {{{name}}} 가 어디서 오는지 알 수 없다(`자리` 도 같은 이름의 칸도 없다)", form=form, item=name)
        if not isinstance(spec, dict):
            raise ExportError(f"`자리.{name}` 의 모양이 틀렸다", form=form, item=name)
        if "칸" in spec:
            want = norm(spec["칸"])
            for sname, sm in map_sheets.items():
                if any(norm(f["항목"]) == want for f in sm.get("칸", []) or []):
                    v = _field_value(spec_sections, sname, want)
                    break
            else:
                raise ExportError(f"`자리.{name}` 의 칸 {want!r} 이 지도에 없다", form=form, item=name)
        elif "메타" in spec:
            # SRS 문서 머리의 `이름: 값` 줄(예: `버전: 0.1`)
            key = norm(spec["메타"])
            v = (meta or {}).get(key, "")
            if key == "버전":
                v = re.sub(r"^[vV](?=\d)", "", v)
        elif "표" in spec:
            tname, col = norm(spec["표"]), norm(spec.get("열", ""))
            tmap = next((t for sm in map_sheets.values() for t in sm.get("표", []) or [] if norm(t["이름"]) == tname), None)
            if tmap is None:
                raise ExportError(f"`자리.{name}` 의 표 {tname!r} 이 지도에 없다", form=form, item=name)
            letter = {norm(k): str(x) for k, x in (tmap.get("열") or {}).items()}.get(col)
            if letter is None:
                raise ExportError(f"`자리.{name}` 의 열 {col!r} 이 표 {tname!r} 에 없다", form=form, item=name)
            vals = [r.get(letter, "") for r in md_values.get("tables", {}).get(tname, [])]
            vals = [x for x in vals if x]
            if not vals:
                v = ""
            else:
                v = vals[0] if spec.get("행") == "처음" else vals[-1]
        else:
            raise ExportError(f"`자리.{name}` 에 `칸`·`표`·`메타` 가 없다", form=form, item=name)
        if v and spec.get("떼기") and v.startswith(str(spec["떼기"])):
            v = v[len(str(spec["떼기"])):]
        return v.strip()

    def sub(m: re.Match) -> str:
        nonlocal ok
        name = norm(m.group(1))
        v = value_of(name)
        if not v:
            problem("", f"파일명 {{{name}}}", f"파일 이름에 들어갈 {name} 값이 없다(미정이거나 비어 있다)")
            ok = False
            return ""
        return v

    name = re.sub(r"\{([^{}]+)\}", sub, str(out["파일명"]))
    return name if ok else None


def _out_path(form, fmap, map_path, root, out_name, problem, replaced, allow_existing: bool = False) -> Path | None:
    """산출 파일의 최종 경로. 금지 문자·파일명 패턴·이미 있는 판(main 에 있으면 덮지 않음)이면 problem 을 내고 None.
    `allow_existing` 이면(대조용, #1125) 이미 있는 판도 거부하지 않고 그 경로를 돌려준다."""
    bad = [c for c in FORBIDDEN_NAME_CHARS if c in out_name]
    pattern = _filename_pattern(fmap, map_path, root, form)
    folder = _inside(root, root / str(fmap["산출"]["폴더"]), "산출.폴더", form)
    if bad:
        problem("", "파일명", f"파일 이름 {out_name!r} 에 쓸 수 없는 문자 {' '.join(bad)} 가 있다")
        return None
    if pattern and not re.search(pattern, out_name):
        problem("", "파일명", f"파일 이름 {out_name!r} 이 검사 규칙의 파일명 패턴 {pattern} 과 맞지 않는다")
        return None
    out_path = folder / out_name
    if out_path.exists() and not allow_existing:
        rel = out_path.relative_to(root.resolve()).as_posix()
        in_main, why = _in_origin_main(root, rel)
        if in_main is False:
            # 이 브랜치에서 만든 판(main 에 아직 없다) — 같은 버전으로 다시 산출한다.
            if replaced is not None:
                replaced.append({"file": rel, "reason": f"{rel} 는 origin/main 에 없는 판(이 브랜치에서 만든 판)이라 같은 버전으로 덮어쓴다"})
        elif in_main:
            problem("", "파일명", f"{rel} 가 이미 있고 main 에 이미 있는 판이다. 이전 판은 덮어쓰지 않는다 — 버전을 올려 새 판으로 산출한다")
            return None
        else:
            problem("", "파일명", f"{rel} 가 이미 있는데 main 에 있는 판인지 판단하지 못해 덮어쓰지 않는다(검사 불능, 통과 아님): {why}")
            return None
    return out_path


_WIN_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def _bad_folder_piece(v: str) -> str | None:
    """폴더 조각으로 쓸 수 없는 값이면 사유, 쓸 수 있으면 None. 자리 값 하나가 아니라 자리로 채운 조각 전체를 본다."""
    if not v or not v.strip():
        return "비어 있다"
    if any(ord(c) < 32 or ord(c) == 127 for c in v):
        return "제어 문자가 있다"
    bad = [c for c in FORBIDDEN_NAME_CHARS if c in v]
    if bad:
        return f"쓸 수 없는 문자 {' '.join(bad)} 가 있다"
    if set(v) <= {"."}:
        return "점만 있다(`.`·`..` 는 폴더 이름이 아니다)"
    if v.endswith((".", " ")):
        return "끝이 점이나 공백이다(Windows 가 떼어 내 다른 폴더가 된다)"
    if v.split(".")[0].strip().upper() in _WIN_RESERVED:
        return "Windows 예약어(CON·PRN·AUX·NUL·COM1-9·LPT1-9)다"
    return None


def _slot_folder(form, fmap, tpl, pages, sections, meta, spec_rel, problem) -> str | None:
    """`산출.폴더` 의 `{자리}` 를 채운다(#564). 쓸 수 없는 값이면 `산출.폴더 {자리}` 항목으로 사유를 내고 None.

    일반 규칙: 자리로 채운 폴더는 작업본이 있는 폴더와 대소문자까지 같아야 한다(산출물이 작업본 옆에 놓이고,
    `Production` 과 `production` 처럼 다른 폴더가 생기지 않게 한다). 지도에 양식 글자를 적지 않는다.
    """
    if "\\" in tpl:
        raise ExportError(f"양식 지도의 `산출.폴더` 템플릿 {tpl!r} 에 역슬래시가 있다 — 폴더 구분은 `/` 로 쓴다(값 탓이 아니라 지도 오류)", form=form, item="산출.폴더")

    def folder_problem(sheet, item, reason):
        problem(sheet, item.replace("파일명", "산출.폴더", 1), reason.replace("파일 이름", "산출 폴더", 1))

    folder = _file_name(form, {**fmap, "산출": {**fmap["산출"], "파일명": tpl}}, pages, sections, {}, folder_problem, meta)
    if folder is None:
        return None
    t_parts, f_parts = tpl.split("/"), folder.split("/")
    if len(t_parts) != len(f_parts):
        problem("", "산출.폴더", f"산출 폴더 {folder!r} 가 자리 값에 `/` 가 있어 경로 모양이 바뀌었다(값에 `/` 를 쓸 수 없다)")
        return None
    ok = True
    for tp, fp in zip(t_parts, f_parts):
        if "{" not in tp:
            continue
        why = _bad_folder_piece(fp)
        if why:
            names = " ".join(re.findall(r"\{[^{}]+\}", tp))
            problem("", f"산출.폴더 {names}", f"산출 폴더 조각 {fp!r} 을 쓸 수 없다: {why}")
            ok = False
    if not ok:
        return None
    if spec_rel is not None:
        here = Path(spec_rel).parent.as_posix()
        if folder != here:
            problem("", "산출.폴더", f"자리로 채운 산출 폴더 {folder!r} 가 작업본이 있는 폴더 {here!r} 와 대소문자까지 같지 않다 — 작업본을 그 폴더로 옮기거나 자리 값을 폴더 이름에 맞춘다")
            return None
    return folder


def _build_pptx(form, fmap, map_path, spec_sections, root, replaced, meta, spec_rel=None, allow_existing=False):
    """지도의 `템플릿` 이 pptx 인 양식을 산출한다(#561). 읽기·파일명·덮어쓰기 방지는 xlsx 와 같고 쓰기만 export_pptx 가 한다."""
    from checker import export_pptx

    problems: list[dict] = []

    def problem(sheet: str, item: str, reason: str) -> None:
        problems.append({"form": form, "sheet": sheet, "item": item, "reason": reason})

    sections = export_pptx.normalize_sections(fmap, spec_sections, form)
    pages = {norm(p["이름"]): p for p in fmap["쪽"]}
    out_name = _file_name(form, fmap, pages, sections, {}, problem, meta)
    out_map = fmap
    folder_tpl = str(fmap["산출"]["폴더"])
    if "{" in folder_tpl:
        folder = _slot_folder(form, fmap, folder_tpl, pages, sections, meta, spec_rel, problem)
        if folder is None:
            # 폴더를 못 정하면 쪽을 채우지 않는다(제어 문자 같은 값은 채우다 죽을 수 있고, 사유는 폴더 쪽이 먼저다).
            return [], [p for i, p in enumerate(problems) if p not in problems[:i]], []
        else:
            out_map = {**fmap, "산출": {**fmap["산출"], "폴더": folder}}
    tpl = _inside(root, map_path.parent / str(fmap["템플릿"]), "템플릿", form)
    data, rp, warnings = export_pptx.render(form, fmap, tpl, sections, root)
    problems += rp
    out_path = _out_path(form, out_map, map_path, root, out_name, problem, replaced, allow_existing) if out_name else None
    unique: list[dict] = []
    for p in problems:
        if p not in unique:
            unique.append(p)
    if unique or out_path is None or data is None:
        return [], unique, warnings
    return [(out_path, data)], [], warnings


def _head_meta(text: str) -> dict[str, str]:
    """문서 머리(첫 `##` 앞)의 `이름: 값` 줄. 원본이 작업본(md)인 pptx 지도의 파일명 `메타` 자리가 쓴다."""
    meta: dict[str, str] = {}
    for l in re.split(r"\r\n|\n|\r", text):
        if re.match(r"^##\s", l):
            break
        if l.lstrip().startswith("#"):
            continue
        m = _META_LINE.match(l)
        if m and m.group(2):
            meta.setdefault(norm(m.group(1)), m.group(2).strip())
    return meta


def _field_value(spec_sections, sname, name) -> str:
    sec = spec_sections.get(sname, (Section(), {}))[0]
    return _clean(sec.fields.get(name))


# ---------------------------------------------------------------- 진입점

def _shown_path(path: Path, root: Path) -> str:
    """보고에 싣는 경로. 저장소 안이면 root 기준 상대, 밖(미리보기 `--out`)이면 절대 경로."""
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def _commit(writes: list[tuple[Path, bytes]], root: Path, replace: frozenset[Path] = frozenset()) -> list[str]:
    """산출물을 원자적으로 쓴다.

    모두 같은 폴더의 임시 파일로 먼저 쓰고, 전부 성공하면 최종 이름으로 rename 한다. 최종 이름이
    그 사이 생겼거나 하나라도 실패하면 이번 실행이 만든 임시·최종 파일(과 새로 만든 폴더)을 모두
    지우고 ExportError 를 낸다.
    """
    temps: list[Path] = []
    finals: list[Path] = []
    backups: list[tuple[Path, Path]] = []
    made_dirs: list[Path] = []
    try:
        for i, (path, data) in enumerate(writes):
            missing = []
            d = path.parent
            while not d.exists():
                missing.append(d)
                d = d.parent
            path.parent.mkdir(parents=True, exist_ok=True)
            made_dirs += missing  # 깊은 폴더가 먼저 오도록 아래에서 뒤집어 지운다
            tmp = path.parent / f".{path.name}.{os.getpid()}.{i}.tmp"
            temps.append(tmp)
            with open(tmp, "xb") as fh:
                fh.write(data)
        for (path, _), tmp in zip(writes, temps):
            if path.exists():
                if path not in replace:
                    raise ExportError(f"{path} 가 이미 있다. 이전 판은 덮어쓰지 않는다")
                backup = path.parent / f".{path.name}.{os.getpid()}.bak"
                os.replace(path, backup)
                backups.append((path, backup))
            os.rename(tmp, path)
            finals.append(path)
    except BaseException as e:
        for f in temps + finals:
            try:
                f.unlink()
            except OSError:
                pass
        for path, backup in backups:
            try:
                os.replace(backup, path)
            except OSError:
                pass
        for d in sorted(set(made_dirs), key=lambda x: len(x.parts), reverse=True):
            try:
                d.rmdir()
            except OSError:
                pass
        if isinstance(e, ExportError):
            raise
        if isinstance(e, Exception):
            raise ExportError(f"산출물을 쓰지 못했다: {e}") from None
        raise
    for _, backup in backups:
        try:
            backup.unlink()
        except OSError:
            pass
    return [_shown_path(p, root) for p, _ in writes]


def _srs_map_names(root: Path) -> list[str]:
    """templates/forms 에서 `원본: SRS` 표가 있는 지도 이름들(읽지 못한 지도는 건너뛴다)."""
    out: list[str] = []
    folder = root / "templates" / "forms"
    if not folder.is_dir():
        return out
    for f in sorted(folder.glob("*.yaml")):
        try:
            data = yaml.safe_load(f.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("시트"), list) and is_srs_map(data):
                out.append(f.stem)
        except Exception:
            continue
    return out


def run(spec: Path, root: Path, only_form: str | None, check_only: bool = False, out: Path | None = None) -> tuple[int, dict]:
    try:
        text = spec.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise ExportError(f"작업본 {spec} 를 읽지 못했다: {e}") from None
    srs: SrsDoc | None = None
    if only_form is not None:
        only_form = resolve_form(root, only_form)
        _check_form_name(only_form)
        if is_srs_map(load_map(root, only_form)[0]):
            srs = parse_srs(text)
    if srs is not None:
        jobs: list[tuple[str, dict]] = [(only_form, {})]
    else:
        try:
            forms = parse_spec(text)
        except ExportError as e:
            maps = _srs_map_names(root)
            if only_form is None and maps and "`## 양식 항목` 절이 없다" in e.reason:
                raise ExportError(
                    f"SRS 원본은 --form <지도> 가 필요하다(이 저장소의 SRS 원본 지도: {', '.join(maps)})"
                ) from None
            raise
        for name in forms:
            _check_form_name(name)
        if only_form is not None:
            if only_form not in forms:
                raise ExportError(f"작업본에 양식 {only_form!r} 소절이 없다", form=only_form)
            forms = {only_form: forms[only_form]}
        jobs = list(forms.items())

    try:
        spec_rel: str | None = spec.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        spec_rel = None
    out_file: Path | None = None
    if out is not None:
        # 미리보기 경로(#974): 저장소 밖 한 파일에만 쓴다. 저장소 안이면 커밋돼 판 없는 산출물이 남으므로 거부한다.
        if len(jobs) != 1:
            raise ExportError("--out 은 양식 하나에만 쓴다 — --form 으로 양식을 하나 고른다")
        out_file = out.resolve()
        if out_file.suffix.lower() != ".xlsx":
            raise ExportError(f"--out {out} 은 .xlsx 파일 경로여야 한다")
        if out_file.is_dir():
            raise ExportError(f"--out {out} 이 폴더다 — 파일 경로를 준다")
        try:
            out_file.relative_to(root.resolve())
        except ValueError:
            pass
        else:
            raise ExportError(f"--out {out} 이 저장소 안이다 — 미리보기는 저장소 밖 경로(임시 폴더)에만 쓴다")
    writes: list[tuple[Path, bytes]] = []
    problems: list[dict] = []
    warnings: list[dict] = []
    replaced: list[dict] = []
    for form, sections in jobs:
        w, p, wa = build_form(form, sections, root, srs, replaced, spec_rel, _head_meta(text), out_file)
        writes += w
        problems += p
        warnings += wa
    if problems:
        return EXIT_REJECTED, {
            "status": "rejected",
            "files": [],
            "problems": problems,
            "warnings": warnings,
            "next": (
                "다음: 템플릿에 견본이 남아 있다(`type: leftover-sample`) — 빈 양식 만들기(`python -m checker.blank_template`)로 템플릿을 비우거나, "
                "견본이 아니라 고정 문구·안내문이면 양식 지도의 그 시트 `유지:` 범위에 넣는다. "
                if any(p.get("type") == "leftover-sample" for p in problems) else "다음: "
            ) + "아래 항목을 채우거나 고쳐 작업본을 갱신한 뒤 다시 산출한다. 아무 파일도 만들지 않았다.",
        }
    names = [p for p, _ in writes]
    if len(set(names)) != len(names):
        raise ExportError("서로 다른 양식이 같은 파일 이름을 산출한다")
    outside = any(w.get("type") == "dropdown" for w in warnings)
    unchecked = any(w.get("type") == "dropdown-unchecked" for w in warnings)
    tall = any(w.get("type") == "cell-too-tall" for w in warnings)
    review = any(w.get("type") == "leftover-review" for w in warnings)
    layout = any(w.get("type") == "layout-unchecked" for w in warnings)  # pptx: 글 넘침·겹침은 화면 없이 확인 못 한다(#561)
    date_text = any(w.get("type") == "date-text" and w.get("cause") != "template" for w in warnings)
    date_tmpl = any(w.get("type") == "date-text" and w.get("cause") == "template" for w in warnings)
    catalog = any(w.get("type") in ("catalog-missing", "catalog-unchecked") for w in warnings)
    basis = any(w.get("type") == "basis-missing" for w in warnings)  # 근거 열이 비었거나 `확인 필요`(#1127)
    est = any(w.get("type") in ("est-overflow", "toc-wrap", "toc-misaligned") for w in warnings)  # pptx 글 칸 넘침 추정(#1124)
    flagged = outside or unchecked or tall or review or layout or date_text or date_tmpl or catalog or basis or est
    note = _warning_note(outside, unchecked, tall, review, layout, date_text, date_tmpl, catalog, basis, est)
    only_layout = layout and not (outside or unchecked or tall or review or date_text or date_tmpl or catalog or basis or est)  # pptx: 고칠 것이 아니라 사람이 눈으로 볼 일만 남은 경우
    layout_next = (
        "산출은 됐다. 글 넘침·겹침·그림 위치는 화면 없이 확인하지 못했다(`type: layout-unchecked`, 검사 불능 — 통과 아님). "
        "PowerPoint 로 열어 쪽마다 사람이 확인한다."
    )
    # 이 브랜치에서 만든 판을 같은 버전으로 덮어쓰는 경우의 표시(덮어쓸 파일이 없으면 빈 dict)
    rp = {"replaced": True, "replaced_files": replaced} if replaced else {}
    rp_note = " 이 브랜치에서 만든 판(origin/main 에 없음)은 같은 버전으로 덮어썼다." if replaced else ""
    if check_only:
        # 미리보기(--out)는 저장소 밖이라 root 기준 상대 경로가 없다(#1128) — 그 경로를 그대로 싣는다.
        files = [p.as_posix() if out_file else p.relative_to(root).as_posix() for p in names]
        return (EXIT_WARNING if flagged else EXIT_OK), {
            "status": "warning" if flagged else "ok",
            "dry_run": True,
            **rp,
            "files": files,
            "problems": [],
            "warnings": warnings,
            "next": (
                "다음: 확인만 했고 파일은 만들지 않았다. "
                + ("--check 없이 다시 실행하면 산출한다. 산출한 뒤 사람이 눈으로 확인할 일이 남는다 — " + note if only_layout else
                   note + " 고친 뒤 다시 확인한다." if flagged else "문제가 없으면 --check 없이 다시 실행해 산출한다.")
            ),
        }
    written = _commit(writes, root, frozenset(root / r["file"] for r in replaced) | (frozenset({out_file}) if out_file else frozenset()))
    if flagged:
        return EXIT_WARNING, {
            "status": "warning",
            **rp,
            "files": written,
            "problems": [],
            "warnings": warnings,
            "next": (
                "다음: " + layout_next if only_layout else
                f"다음: 파일은 만들었지만 {note} " + (
                    "고쳐 다시 산출하면 같은 경로의 미리보기 파일을 덮어쓴다." if out_file else
                    "고쳐 다시 산출하면 방금 만든 파일은 이 브랜치에서 만든 판(origin/main 에 없음)이라 같은 버전으로 덮어쓴다"
                    "(main 에 이미 있는 판이면 덮지 않으니 버전을 올린다)."
                ) + rp_note
            ),
        }
    return EXIT_OK, {
        "status": "ok",
        **rp,
        "files": written,
        "problems": [],
        "warnings": warnings,
        "next": (
            "다음: 미리보기 파일을 만들었다(저장소 밖). 엑셀로 열어 본다. 고객에게 주는 판이 아니라 PR 에 올리지 않는다."
            if out_file else
            "다음:" + rp_note + " 엑셀로 한 번 열어 서식을 확인한다. 올리면 PR 에서 doc-guard(Actions)가 파일 이름과 구조를 검사한다."
        ),
    }


def _warning_note(outside: bool, unchecked: bool, tall: bool = False, review: bool = False, layout: bool = False,
                  date_text: bool = False, date_tmpl: bool = False, catalog: bool = False, basis: bool = False,
                  est: bool = False) -> str:
    parts = []
    if est:
        parts.append("pptx 글 칸이 상자를 넘치거나 목차 번호와 제목이 어긋날 것으로 추정된다(`type: est-overflow`·`toc-wrap`·`toc-misaligned`, 어림값) — "
                     "작업본 글을 줄이거나 나눈다.")
    if layout:
        parts.append("pptx 의 글 넘침·겹침·그림 위치를 화면 없이 확인하지 못했다(`type: layout-unchecked`, 검사 불능 — 통과 아님). "
                     "렌더 검사(`checker.pptx_render`)로 그려 재고 PowerPoint 로 열어 쪽마다 눈으로 확인한다.")
    if outside:
        parts.append("`type: dropdown` 경고의 값이 템플릿 드롭다운 목록 밖이다 — 허용 값 중에서 고른다.")
    if unchecked:
        parts.append("허용 값을 읽지 못해 검사하지 못한 열이 있다(`type: dropdown-unchecked`) — 통과가 아니니 그 열의 값을 사람이 확인한다.")
    if tall:
        parts.append("엑셀에서 잘릴 것으로 보이는 긴 셀이 있다(`type: cell-too-tall`, 어림값) — 요약만 남기고 세부는 다른 열로 나눈다.")
    if review:
        parts.append("머리글·바닥글이나 직접 적은 드롭다운 목록이 견본인지 엔진이 가르지 못했다(`type: leftover-review`) — 통과가 아니니 사람이 확인한다.")
    if date_text:
        parts.append("날짜 서식 칸에 날짜가 아닌 값이 글자로 들어갔다(`type: date-text`) — 작업본에서 YYYY-MM-DD 로 고친다.")
    if date_tmpl:
        parts.append("템플릿의 글 칸에 날짜 서식이 걸려 있어 값이 글자로 들어갔다(`type: date-text`, `cause: template`) — "
                     "작업본 값 문제가 아니라 양식 문제다. 엑셀에서 그대로 보이면 두어도 되고, 고치려면 템플릿의 그 칸 서식을 일반·텍스트로 바꾼다.")
    if catalog:
        parts.append("Spec 의 Launchpad 카탈로그가 작업본에 없거나(`type: catalog-missing`) 대조하지 못한 Spec 이 있다(`type: catalog-unchecked`, 검사 불능 — 통과 아님) — 배정할 Role 을 정하거나 Spec 을 고친다.")
    if basis:
        parts.append("근거 열이 비었거나 `확인 필요` 가 남은 행이 있다(`type: basis-missing`) — 출처를 확인해 적거나, 확인 못 한 채로 낼지 사람이 정한다.")
    return " ".join(parts)


def list_values(root: Path, form: str) -> dict:
    """지도 템플릿의 드롭다운 허용 값을 시트·열별로 낸다(스킬이 읽어 사용자에게 고르게 한다).

    열 이름은 지도 표의 `열` 이름이다. 지도에 없는 열의 유효성은 내지 않는다.
    """
    form = resolve_form(root, form)
    _check_form_name(form)
    fmap, map_path = load_map(root, form)
    if "쪽" in fmap and "시트" not in fmap:
        raise ExportError("pptx 지도에는 드롭다운 허용 값이 없다", form=form)
    infos, raw, paths, _, wb_xml = _read_template(root, map_path, fmap, form)
    reader = ListReader(raw, paths, wb_xml)
    sheets: list[dict] = []
    for s in fmap["시트"]:
        sname = norm(s["이름"])
        headers: dict[int, str] = {}
        for t in s.get("표") or []:
            for name, letter in (t.get("열") or {}).items():
                headers.setdefault(col2n(str(letter)), norm(name))
        if not headers or sname not in paths:
            continue
        columns: list[dict] = []
        try:
            validations = reader.validations(sname)
        except Exception as e:
            raise ExportError(f"시트 {sname!r} 의 데이터 유효성을 읽지 못했다: {e}", form=form, sheet=sname) from None
        for v in validations:
            for c in sorted({c for c1, _, c2, _ in v.ranges for c in range(c1, c2 + 1)} & set(headers)):
                cells = " ".join(
                    f"{n2col(c)}{r1}:{n2col(c)}{r2}" if r1 != r2 else f"{n2col(c)}{r1}"
                    for c1, r1, c2, r2 in v.ranges if c1 <= c <= c2
                )
                columns.append({
                    "column": headers[c],
                    "letter": n2col(c),
                    "cells": cells,
                    "allowed": v.allowed,
                    "enforced": v.enforced,
                    **({"unreadable": v.why} if v.allowed is None else {}),
                    **({"empty": v.why} if v.empty else {}),
                })
        columns.sort(key=lambda x: col2n(x["letter"]))
        sheets.append({"sheet": sname, "columns": columns})
    warns = [
        {"form": form, "sheet": sh["sheet"], "item": c["column"], "type": "dropdown-unchecked",
         "reason": f"{c['column']} 열의 허용 값을 읽지 못했다: {c['unreadable']}"}
        for sh in sheets for c in sh["columns"] if c["allowed"] is None
    ] + [
        {"form": form, "sheet": sh["sheet"], "item": c["column"], "type": "dropdown-empty",
         "reason": f"{c['column']} 열의 목록이 비어 있어 허용 값이 없다"}
        for sh in sheets for c in sh["columns"] if c.get("empty")
    ]
    # 다음 단계 대응표(#828)의 값 이름이 그 열의 드롭다운 허용 값 안인지 본다. 밖이면 지도 오류라 알린다.
    from checker import blank_template

    nsm = blank_template.next_step_map_of(fmap)
    if nsm is not None:
        ncol, nvals = nsm
        for sh in sheets:
            for c in sh["columns"]:
                if c["column"] == norm(ncol) and c["allowed"] is not None:
                    off = [k for k in nvals if k not in c["allowed"]]
                    if off:
                        warns.append({
                            "form": form, "sheet": sh["sheet"], "item": c["column"], "type": "next-step-map",
                            "reason": f"양식 지도 `다음_단계_대응` 의 값 {', '.join(off)} 이 {c['column']} 열 드롭다운 허용 값에 없다. "
                                      f"다음: 양식 지도(templates/forms/)의 이름을 허용 값({', '.join(c['allowed'])})에 맞춰 고친다.",
                        })
    unread = any(w["type"] == "dropdown-unchecked" for w in warns)
    return {
        "status": "warning" if (unread or any(w["type"] == "next-step-map" for w in warns)) else "ok",
        "form": form,
        "sheets": sheets,
        "problems": [],
        "warnings": warns,
        "next": (
            "다음: 드롭다운이 있는 열은 `allowed` 안의 값만 쓴다(`enforced: false` 인 열은 엑셀이 목록 밖 값도 받는다). "
            + ("허용 값을 읽지 못한 열(`allowed: null`)이 있다 — 그 열은 값을 사람이 확인한다." if unread else "목록 밖 값은 산출 때 경고된다.")
        ),
    }


def _force_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8")


def _error_report(reason: str, form: str = "", sheet: str = "", item: str = "") -> dict:
    return {
        "status": "error",
        "files": [],
        "problems": [{"form": form, "sheet": sheet, "item": item, "reason": reason}],
        "warnings": [],
        "next": "다음: 읽지 못한 원인을 고친 뒤 다시 시도한다. 산출하지 못했다 — 통과가 아니다.",
    }


def main(argv: list[str] | None = None) -> int:
    _force_utf8()
    parser = argparse.ArgumentParser(
        prog="python -m checker.export",
        description="작업본(md)의 `## 양식 항목` 이나 SRS.md 의 요구사항 표를 양식 xlsx 로 산출한다.",
    )
    parser.add_argument("--spec", type=Path, help="작업본 md(docs/spec/DEV-xxx-….md) 또는 원본이 SRS 인 지도면 docs/ssot/SRS.md")
    parser.add_argument("--root", type=Path, required=True, help="Project Repository 루트")
    parser.add_argument("--form", help="이 양식만 산출한다(생략하면 작업본의 모든 양식). 지도 이름 또는 지도 파일 경로(--root 기준 상대·절대). 원본이 SRS 인 지도는 필수")
    parser.add_argument("--check", action="store_true", help="파일을 쓰지 않고 같은 검사·보고만 한다")
    parser.add_argument("--out", type=Path, help="미리보기: 이 .xlsx 경로(저장소 밖)에 쓴다. 판 이름 계산과 'main 에 있는 판' 거부를 하지 않고, 있으면 덮는다. 양식 하나(--form)만")
    parser.add_argument("--list-values", action="store_true", help="--form 지도 템플릿의 드롭다운 허용 값을 열별 JSON 으로 낸다")
    args = parser.parse_args(argv)
    try:
        root = args.root.resolve()
        if not root.is_dir():
            raise ExportError(f"--root {args.root} 가 폴더가 아니다")
        if args.list_values:
            if not args.form:
                raise ExportError("--list-values 에는 --form <지도 이름> 이 필요하다")
            report = list_values(root, args.form)
            code = EXIT_WARNING if report["status"] == "warning" else EXIT_OK
        else:
            if args.spec is None:
                raise ExportError("--spec 이 필요하다(--list-values 가 아니면)")
            code, report = run(args.spec, root, args.form, args.check, args.out)
    except ExportError as e:
        code, report = EXIT_ERROR, _error_report(e.reason, e.form, e.sheet, e.item)
    except Exception as e:  # 예상하지 못한 오류도 검사 불능(2)이지 거부(1)가 아니다
        code, report = EXIT_ERROR, _error_report(f"예상하지 못한 오류({type(e).__name__}): {e}")
    sys.stdout.write(json.dumps(report, ensure_ascii=False) + "\n")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
