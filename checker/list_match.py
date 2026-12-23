"""반복 견본 시트와 목록 표 대조, 근거 열 경고(#1127) — 지도 키 `목록_대조`·`근거_열`·`드롭다운_위반` 을 산출에서 푼다.

Test Case 마다 시트가 하나씩 있는 양식(단위테스트 List)은 목록 표 한 행과 견본 소절 하나가 짝이다. 짝이 틀리면 엑셀은 만들어지지만
목록에 있는 Test Case 의 시트가 없거나, 목록에 없는 시트가 생긴다. 산출 전에 대조해 어긋나면 거부한다.

지도(반복 시트 항목):
  목록_대조:
    시트: 단위테스트 List        목록 표가 있는 시트
    표: 단위테스트 List          목록 표 이름
    ID_열: Test Case ID          이 열 값마다 `### <양식> · <견본> · <ID>` 소절 하나가 있어야 하고 그 반대도 같다
    번호_열: [Task Variant No, Task No]   (선택) 이 열들 중 처음 비어 있지 않은 값이 ID 와 같아야 한다
    모듈_열: 모듈                (선택) 견본 소절의 표에 이 열이 있으면 행마다 값이 ID 의 첫 토큰(첫 `.` 앞)과 같아야 한다

지도(표 항목):
  근거_열: 근거       이 열(보통 `md_전용`)이 비었거나 `확인 필요` 가 들어간 행을 `type: basis-missing` 경고로 알린다(산출은 한다)

지도(최상위):
  드롭다운_위반: 거부   표 값이 템플릿 드롭다운 목록 밖이면(`type: dropdown`) 경고가 아니라 거부(종료코드 1)다. 없으면 예전처럼 경고(3).

대조할 열이 작업본 표에 없으면 검사 불능이라 ExportError(종료코드 2)다 — 통과로 넘기지 않는다.
"""
from __future__ import annotations

from checker.export import ExportError, _clean, _parse_table, norm

MATCH_KEYS = {"시트", "표", "ID_열", "번호_열", "모듈_열"}
UNCONFIRMED = "확인 필요"


def _str_list(v) -> bool:
    return isinstance(v, list) and bool(v) and all(isinstance(x, str) and x.strip() for x in v)


def map_problems(fmap: dict) -> list[tuple[str, str]]:
    """`목록_대조`·`근거_열`·`드롭다운_위반` 의 모양 오류 → [(종류, 사유)]."""
    out: list[tuple[str, str]] = []
    dd = fmap.get("드롭다운_위반")
    if dd is not None and dd not in ("거부", "경고"):
        out.append(("map", f"`드롭다운_위반` 은 `거부` 나 `경고` 여야 한다(지금 {dd!r})"))
    sheets = [s for s in fmap.get("시트") or [] if isinstance(s, dict)]
    by_name = {norm(str(s.get("이름"))): s for s in sheets}
    for s in sheets:
        sn = s.get("이름")
        for t in s.get("표") or []:
            if isinstance(t, dict) and t.get("근거_열") is not None and not (isinstance(t["근거_열"], str) and t["근거_열"].strip()):
                out.append(("map", f"시트 {sn!r} 표 {t.get('이름')!r} 의 `근거_열` 은 열 이름 문자열이어야 한다"))
        m = s.get("목록_대조")
        if m is None:
            continue
        if s.get("반복") is not True:
            out.append(("map", f"시트 {sn!r} 의 `목록_대조` 는 `반복: true` 인 시트 항목에만 쓴다"))
            continue
        if not isinstance(m, dict):
            out.append(("map", f"시트 {sn!r} 의 `목록_대조` 는 키-값 묶음이어야 한다"))
            continue
        stray = sorted(str(k) for k in m if k not in MATCH_KEYS)
        if stray:
            out.append(("map", f"시트 {sn!r} 의 `목록_대조` 에 모르는 키가 있다: {', '.join(stray)}(쓸 수 있는 키: {', '.join(sorted(MATCH_KEYS))})"))
        for k in ("시트", "표", "ID_열"):
            if not (isinstance(m.get(k), str) and m[k].strip()):
                out.append(("map", f"시트 {sn!r} 의 `목록_대조.{k}` 가 없다(문자열)"))
        if m.get("번호_열") is not None and not _str_list(m["번호_열"]):
            out.append(("map", f"시트 {sn!r} 의 `목록_대조.번호_열` 은 열 이름 목록이어야 한다"))
        if m.get("모듈_열") is not None and not (isinstance(m["모듈_열"], str) and m["모듈_열"].strip()):
            out.append(("map", f"시트 {sn!r} 의 `목록_대조.모듈_열` 은 열 이름 문자열이어야 한다"))
        target = by_name.get(norm(str(m.get("시트", ""))))
        if isinstance(m.get("시트"), str) and target is None:
            out.append(("map", f"시트 {sn!r} 의 `목록_대조.시트` {m['시트']!r} 가 지도에 없다"))
        elif target is not None and isinstance(m.get("표"), str):
            tabs = {norm(str(t.get("이름"))): t for t in target.get("표") or [] if isinstance(t, dict)}
            t = tabs.get(norm(m["표"]))
            if t is None:
                out.append(("map", f"시트 {sn!r} 의 `목록_대조.표` {m['표']!r} 가 시트 {m['시트']!r} 에 없다"))
            else:
                known = {norm(str(k)) for k in (t.get("열") or {})} | {norm(str(x)) for x in t.get("md_전용") or []}
                for c in [m.get("ID_열")] + list(m.get("번호_열") or []):
                    if isinstance(c, str) and norm(c) not in known:
                        out.append(("map", f"시트 {sn!r} 의 `목록_대조` 열 {c!r} 가 표 {m['표']!r} 의 열에 없다"))
    return out


def _rows(subs: dict, tname: str, where: str) -> tuple[list[str], list[dict[str, str]]]:
    """작업본 소절의 `#### <표>` → (머리글, 값이 하나라도 있는 행들 {머리글: 값})."""
    parsed = _parse_table(subs.get(tname) or [], where)
    if not parsed:
        return [], []
    header, rows, _ = parsed
    out = [{h: _clean(v) for h, v in zip(header, r)} for r in rows]
    return header, [r for r in out if any(r.values())]


def check(form: str, fmap: dict, sections: dict, problem, warn_basis) -> None:
    """산출 전에 목록 표와 견본 소절을 대조하고 근거 열을 본다. 어긋나면 `problem`, 근거가 없으면 `warn_basis`."""
    from checker import sheet_repeat  # sheet_repeat 가 export 를 불러 순환하므로 호출할 때 가져온다

    map_sheets = {norm(s["이름"]): s for s in fmap.get("시트") or []}
    _check_basis(form, map_sheets, sections, warn_basis, sheet_repeat)
    for rn, s in map_sheets.items():
        m = s.get("목록_대조")
        if s.get("반복") is not True or not isinstance(m, dict):
            continue
        lsheet, ltab, id_col = norm(m["시트"]), norm(m["표"]), norm(m["ID_열"])
        num_cols = [norm(c) for c in m.get("번호_열") or []]
        mod_col = norm(m["모듈_열"]) if m.get("모듈_열") else None
        _, lsubs = sections.get(lsheet, (None, {}))
        header, rows = _rows(lsubs, ltab, f"{form} · {lsheet} · {ltab}")
        if rows and id_col not in header:
            raise ExportError(
                f"목록 표 {ltab!r} 에 `{id_col}` 열이 없어 견본 시트와 짝을 대조하지 못했다(검사 불능 — 통과 아님)",
                form=form, sheet=lsheet, item=ltab,
            )
        listed: dict[str, int] = {}
        for i, r in enumerate(rows, 1):
            rid = r.get(id_col, "")
            where = f"{i}번째 행"
            if not rid:
                problem(lsheet, where, f"{ltab} 표 {where}의 {id_col} 가 비어 있어 견본 시트와 짝을 맞출 수 없다")
                continue
            if rid in listed:
                problem(lsheet, rid, f"{ltab} 표에 {id_col} {rid!r} 가 두 번 있다({listed[rid]}·{i}번째 행)")
                continue
            listed[rid] = i
            if num_cols:
                got = next(((c, r[c]) for c in num_cols if r.get(c)), None)
                if got is None:
                    problem(lsheet, rid, f"{ltab} 표 {where}({rid})의 {' · '.join(num_cols)} 가 모두 비어 있어 ID 와 맞출 번호가 없다")
                elif got[1] != rid:
                    problem(lsheet, rid, f"{id_col} {rid!r} 가 같은 행의 {got[0]} {got[1]!r} 와 다르다 — ID 는 그 행 계층의 마지막 번호와 같아야 한다")

        subsections: dict[str, str] = {}  # ID → 작업본 시트 이름(`견본 · ID`)
        for key in sections:
            if key in map_sheets:
                continue
            hit = sheet_repeat.resolve(map_sheets, key)
            if hit and norm(hit[0]["이름"]) == rn:
                subsections[hit[1]] = key
        for rid in listed:
            if rid not in subsections:
                problem(lsheet, rid, f"{ltab} 표의 {id_col} {rid!r} 에 맞는 `### {form} · {rn} · {rid}` 소절이 없다 — 행과 소절을 짝으로 더한다")
        for sid, key in subsections.items():
            if sid not in listed:
                problem(key, sid, f"소절 `### {form} · {rn} · {sid}` 에 맞는 {ltab} 표 행이 없다({id_col} 열에 {sid!r} 가 없다)")
            if not mod_col:
                continue
            token = sid.split(".", 1)[0]
            _, subs = sections[key]
            for t in s.get("표") or []:
                tname = norm(t["이름"])
                theader, trows = _rows(subs, tname, f"{form} · {key} · {tname}")
                if mod_col not in theader:
                    continue
                for i, r in enumerate(trows, 1):
                    v = r.get(mod_col, "")
                    if v and v != token:
                        problem(key, tname, f"{tname} 표 {i}번째 행의 {mod_col} {v!r} 가 ID {sid!r} 의 첫 토큰 {token!r} 과 다르다")


def _check_basis(form, map_sheets, sections, warn_basis, sheet_repeat) -> None:
    for key, (_, subs) in sections.items():
        smap = map_sheets.get(key)
        if smap is None:
            hit = sheet_repeat.resolve(map_sheets, key)
            if hit is None:
                continue
            smap = hit[0]
        for t in smap.get("표") or []:
            col = t.get("근거_열")
            if not col:
                continue
            col, tname = norm(col), norm(t["이름"])
            header, rows = _rows(subs, tname, f"{form} · {key} · {tname}")
            if rows and col not in header:
                warn_basis(key, tname, 0, col, "", f"{tname} 표에 {col} 열이 없다 — 열을 더해 행마다 출처를 적는다")
                continue
            for i, r in enumerate(rows, 1):
                v = r.get(col, "")
                if not v:
                    warn_basis(key, tname, i, col, v, f"{tname} 표 {i}번째 행의 {col} 가 비어 있다 — 출처(문서 이름·판·위치)를 적는다")
                elif UNCONFIRMED in v:
                    warn_basis(key, tname, i, col, v, f"{tname} 표 {i}번째 행의 {col} 에 `{UNCONFIRMED}` 가 남아 있다({v!r}) — 확인해 출처를 적거나 사람에게 넘긴다")
