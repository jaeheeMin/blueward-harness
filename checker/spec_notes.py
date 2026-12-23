"""PR 이 바꾼 Spec 에서 사람이 확인할 곳을 알린다(#1128). 경고만 하고 위반은 없다.

doc-guard 규칙은 Spec 의 모양(절·표 머리·값)을 보지만, 모양이 맞아도 아직 덜 쓴 Spec 이 승인될 수 있다. 다음을 PR 코멘트에 싣는다.

- `undecided`: `## 상세 설계` 절에 `미정` 이 남은 줄(개수와 앞 몇 줄). 진행 중일 수 있어 막지 않는다.
- `objects_empty`: `## 사용 객체` 절은 있는데 표에 값이 있는 행이 하나도 없다(자리표시 줄만). 절이 없는 옛 Spec 은 보지 않는다.
- `dev_id_dev_number`: `## 양식 항목` 의 `개발 ID` 칸에 하네스 번호(`DEV-…`)를 적었다. 개발 ID 는 고객 양식의 번호(`PP-020` 같은
  모듈 약어-숫자)다. 개발사양서 파일명 규칙(`rules/dev-spec.yaml` 의 `[A-Z]+-\\d+`)은 `DEV-003` 도 통과시켜 규칙으로는 못 잡는다.
- `dev_id_duplicate`: 같은 `개발 ID` 를 Spec 둘 이상이 쓴다(이 PR 이 바꾼 Spec 이 낀 경우만). 산출 파일 이름이 겹친다.

대상은 번호 짝·객체 겹침과 같이 `docs/spec/DEV-*.md` 다. Spec 을 읽지 못하면 그 파일을 `cannot_check` 에 남기고 검사 불능이다.
"""
from __future__ import annotations

import re
from pathlib import Path

from checker.pairing import CANNOT_CHECK, PASS, SPEC_DIR
from checker.rules.md_table import _section_lines, plain_cell, read_section_table

DESIGN = "상세 설계"
OBJECTS = "사용 객체"
FORM = "양식 항목"
DEV_ID_ITEM = "개발 ID"
SHOWN_LINES = 5

_UNDECIDED = re.compile(r"미정(?![가-힣])")
_ROW = re.compile(r"^\s*\|(.*)\|\s*$")


def _undecided_lines(text: str) -> list[str]:
    lines = _section_lines(text, DESIGN) or []
    return [line.strip() for line in lines if _UNDECIDED.search(line) and not line.lstrip().startswith("#")]  # 「### 미정」 제목은 세지 않는다


def _objects_empty(text: str) -> bool:
    found, table = read_section_table(text, OBJECTS)
    if not found:
        return False
    return table is None or not any(any(plain_cell(c) for c in cells) for cells in table[1])


def _dev_ids(text: str) -> list[str]:
    """`## 양식 항목` 안 `| 개발 ID | 값 |` 행의 값들(빈 값·미정 제외)."""
    out: list[str] = []
    for line in _section_lines(text, FORM) or []:
        m = _ROW.match(line)
        if not m:
            continue
        cells = [c.strip() for c in m.group(1).split("|")]
        if len(cells) >= 2 and plain_cell(cells[0]) == DEV_ID_ITEM:
            value = plain_cell(cells[1])
            if value and value not in ("미정", "-"):
                out.append(value)
    return out


def check_spec_notes(root: Path, changed_specs: list[str]) -> dict | None:
    """바뀐 Spec 의 확인할 곳. 알릴 것이 없으면 None(리포트에 키를 만들지 않는다)."""
    root = Path(root)
    changed = {Path(c).as_posix().removeprefix("./") for c in changed_specs}
    spec_dir = root / SPEC_DIR
    if not changed or not spec_dir.is_dir():
        return None
    warnings: list[dict] = []
    cannot: list[dict] = []
    ids: dict[str, list[str]] = {}
    for path in sorted(spec_dir.glob("DEV-*.md")):
        rel = f"{SPEC_DIR}/{path.name}"
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            if rel in changed:
                cannot.append({"file": rel, "message": f"읽지 못했습니다: {exc}"})
            continue
        for value in dict.fromkeys(_dev_ids(text)):
            ids.setdefault(value, []).append(rel)
        if rel not in changed:
            continue
        undecided = _undecided_lines(text)
        if undecided:
            warnings.append({
                "kind": "undecided", "file": rel, "count": len(undecided), "lines": undecided[:SHOWN_LINES],
                "message": f"`## {DESIGN}` 에 `미정` 이 {len(undecided)}곳 남아 있습니다. 개발 전에 정할 것인지 승인자가 확인하십시오.",
            })
        if _objects_empty(text):
            warnings.append({
                "kind": "objects_empty", "file": rel,
                "message": f"`## {OBJECTS}` 표가 비어 있습니다. 개발이 만들고 고치고 읽는 객체를 적어야 객체 겹침도 볼 수 있습니다.",
            })
        for value in _dev_ids(text):
            if value.upper().startswith("DEV-"):
                warnings.append({
                    "kind": "dev_id_dev_number", "file": rel, "value": value,
                    "message": f"`{DEV_ID_ITEM}` 칸에 하네스 번호 `{value}` 를 적었습니다. 개발 ID 는 고객 양식 번호(예: `PP-020`)입니다.",
                })
    for value, files in sorted(ids.items()):
        if len(files) > 1 and set(files) & changed:
            warnings.append({
                "kind": "dev_id_duplicate", "file": next(f for f in files if f in changed), "value": value, "files": files,
                "message": f"`{DEV_ID_ITEM}` `{value}` 를 Spec {len(files)}개가 씁니다: {', '.join(f'`{f}`' for f in files)}. "
                           "산출 파일 이름이 겹치니 하나를 고치십시오.",
            })
    if not warnings and not cannot:
        return None
    return {"status": CANNOT_CHECK if cannot else PASS, "warnings": warnings, "cannot_check": cannot,
            **({"message": "Spec 을 읽지 못해 확인할 곳을 보지 못했습니다."} if cannot else {})}
