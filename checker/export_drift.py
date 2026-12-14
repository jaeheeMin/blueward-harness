"""PR 이 올린 산출물(고객 양식 xlsx·pptx)이 같은 PR 의 작업본으로 다시 만든 것과 같은지 본다(#1125).

SRS → Backlog 엑셀은 `checker.srs_export_check`(#976)가 본다. 이 모듈은 `## 양식 항목` 을 가진 작업본(md)에서 나오는 나머지 산출물 —
개발사양서·인터페이스 매핑 스펙(Spec), 사용자 매뉴얼 pptx, CTS 관리대장, 사용자권한관리(Role), 단위테스트 List — 을 본다.
작업본을 고친 뒤 산출을 다시 하지 않으면 PR 의 산출물이 옛 내용인 채로 doc-guard(파일 이름·구조)를 통과했다.

대상은 **이 PR 이 추가하거나 고친 산출물**이다. 지도(`templates/forms/*.yaml`, 원본이 SRS 가 아닌 것)의 `산출.폴더`·`산출.파일명` 모양에
맞는 경로를 산출물로 본다. 또 이미 있는 Spec(`docs/spec/DEV-*.md`, 양식 있음)을 고친 PR 은 그 Spec 의 새 판 산출물이 같은 PR 에 있어야 한다
(`check_spec_exports`, spec 스킬 "고치기" 2단계). 매뉴얼·CTS·Role·단위테스트 작업본만 고친 PR 은 대상이 아니다.

산출물마다:
1. 그 양식(`### <양식>`)을 가진 작업본을 찾아 산출 엔진(`checker.export.build_form`)으로 **메모리에서** 다시 만든다. 파일은 쓰지 않는다.
   다시 만든 경로가 산출물 경로와 같은 작업본이 그 산출물의 작업본이다.
2. 화면 그림의 변경 표시(#347)는 지난 판 작업본에 따라 달라진다. 산출물이 이 PR 에서 처음 생겼으면 base(`origin/main`)를,
   base 에 이미 있던 산출물이면 그 산출물이 처음 들어온 커밋의 부모를 지난 판으로 쓴다(산출하던 때와 같은 기준).
3. 비교한다. zip 항목이 바이트까지 같으면 같다. 아니면(엑셀·PowerPoint 로 열어 저장하면 압축·XML 모양이 달라진다) 내용으로 본다.
   - xlsx: 시트 이름 목록, 모든 시트의 값이 있는 칸(글자·수식 문자열), 그림 파일(xl/media) 수와 내용.
   - pptx: 쪽 수, 쪽 순서대로 쪽마다 도형 글자(표·묶음 안 포함), 그림 수와 내용. 글 넘침·위치 같은 배치는 비교하지 않는다
     (작업본에서 오지 않고, 산출이 이미 `layout-unchecked` 로 사람 확인을 맡긴다).
   글자·칸·그림 수가 다르면 differ 다. 그것들은 같고 그림 바이트만 다르면 검사 불능이다 — 엑셀·PowerPoint 는 저장할 때 그림을 다시
   압축할 수 있어서 캡처가 바뀐 것인지 열어 저장한 것인지 가리지 못한다.

결과 `status`: same / differ / cannot_check / not_applicable.
- 작업본이 지금 산출할 수 없는 상태(필수 `미정` 등으로 거부)라 다시 만들지 못하면, 그 산출물을 만드는 작업본을 찾지 못하면,
  산출물이나 다시 만든 파일을 읽지 못하면 검사 불능이다. 통과로도 위반으로도 치지 않는다(CLAUDE.md 원칙 7).

    python -m checker.export_drift compare --root . <산출물 경로>...    종료코드: same 0, differ 1, cannot_check 2
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import posixpath
import re
import subprocess
import sys
import unicodedata
import zipfile
from pathlib import Path

import yaml

from checker.pairing import CANNOT_CHECK

SAME = "same"
DIFFER = "differ"
NOT_APPLICABLE = "not_applicable"
EXIT_SAME, EXIT_DIFFER, EXIT_CANNOT = 0, 1, 2
MAX_LISTED = 10  # differ 일 때 결과에 싣는 다른 곳의 수(나머지는 개수만)

_PLACEHOLDER = re.compile(r"\{([^{}]+)\}")
_DRAWING = re.compile(r"(?m)^####\s+.+\s그림\s*$")
_FORMS_HEAD = re.compile(r"(?m)^##\s+양식 항목\s*$")
_SKIP_DIRS = {"templates", "node_modules", "src", "audit"}


class _CannotCheck(Exception):
    pass


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text.replace("\\", "/"))


def _cannot(message: str, **extra) -> dict:
    return {"status": CANNOT_CHECK, "message": message, **extra}


# ------------------------------------------------------------------ 어떤 파일이 산출물인가

def output_forms(root: Path) -> list[dict]:
    """원본이 SRS 가 아닌 양식 지도마다 `{name, pattern, kind}`. 지도를 읽지 못하면 _CannotCheck.

    `pattern` 은 `산출.폴더`/`산출.파일명` 의 `{자리}` 를 `/` 없는 아무 글자로 바꾼 경로 정규식이다(NFC 로 맞춘 경로에 쓴다).
    """
    from checker.export import is_srs_map

    folder = root / "templates" / "forms"
    out: list[dict] = []
    if not folder.is_dir():
        return out
    for f in sorted(folder.glob("*.yaml")):
        try:
            data = yaml.safe_load(f.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
            raise _CannotCheck(f"양식 지도 {f.relative_to(root).as_posix()} 를 읽지 못했습니다: {exc}") from None
        if not isinstance(data, dict) or is_srs_map(data):
            continue
        prod = data.get("산출")
        if not isinstance(prod, dict) or not prod.get("폴더") or not prod.get("파일명"):
            continue  # 산출하지 않는 지도(검사만 하는 양식)는 대상이 아니다
        kind = "pptx" if str(data.get("템플릿", "")).lower().endswith(".pptx") else "xlsx"

        def rx(template: str) -> str:
            parts = _PLACEHOLDER.split(_nfc(template))
            return "".join("[^/]+" if i % 2 else re.escape(p) for i, p in enumerate(parts))

        prefix = rx(str(prod["폴더"]).strip("/"))
        out.append({"name": f.stem, "kind": kind, "pattern": re.compile(f"{prefix}/{rx(str(prod['파일명']))}")})
    return out


def outputs_in(paths: list[str], root: Path) -> list[tuple[str, dict]]:
    """경로 목록에서 산출물인 것을 (경로, 지도) 로. 지도를 읽지 못하면 _CannotCheck."""
    forms = output_forms(root)
    found: list[tuple[str, dict]] = []
    for p in paths:
        name = _nfc(p.strip())
        for form in forms:
            if name.lower().endswith("." + form["kind"]) and form["pattern"].fullmatch(name):
                found.append((p.strip(), form))
                break
    return found


# ------------------------------------------------------------------ 작업본 찾기·다시 만들기

def _working_files(root: Path, form: str) -> list[Path]:
    """`## 양식 항목` 에 양식 form 의 소절(`### <form> · <시트>`)을 가진 md. 기준 폴더(templates)·코드(src)·원장(audit)·숨은 폴더는 보지 않는다."""
    from checker import export

    out: list[Path] = []
    for md in sorted(root.rglob("*.md")):
        rel = md.relative_to(root).parts
        if any(p.startswith(".") for p in rel[:-1]) or (rel and rel[0] in _SKIP_DIRS):
            continue
        try:
            text = md.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if not _FORMS_HEAD.search(text) or unicodedata.normalize("NFC", form) not in unicodedata.normalize("NFC", text):
            continue
        try:
            forms = export.parse_spec(text)
        except export.ExportError:
            continue
        if form in forms:
            out.append(md)
    return out


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-c", "core.quotepath=false", "-C", str(root), *args],
        capture_output=True, text=True, encoding="utf-8", timeout=60,
    )


def _in_ref(root: Path, rel: str, ref: str) -> bool | None:
    try:
        r = _git(root, "ls-tree", "--name-only", ref, "--", rel)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    return bool(r.stdout.strip())


def _baseline_ref(root: Path, output_rel: str, base: str) -> str:
    """화면 그림 변경 표시의 지난 판. base 에 없는 산출물이면 base, 있으면 그 산출물이 base 이력에 처음 들어온 커밋의 부모.

    찾지 못하면 git 이 읽지 못할 이름을 돌려준다 — 그림이 있어 지난 판이 필요할 때만 산출 엔진이 "읽지 못함" 으로 멈춘다(검사 불능).
    """
    if not _in_ref(root, output_rel, base):
        return base
    try:
        r = _git(root, "log", "--diff-filter=A", "--format=%H", base, "--", output_rel)
    except (OSError, subprocess.SubprocessError):
        return f"{base}:산출물이 처음 들어온 커밋을 찾지 못함"
    commits = [c for c in r.stdout.split() if c] if r.returncode == 0 else []
    return f"{commits[-1]}^" if commits else f"{base}:산출물이 처음 들어온 커밋을 찾지 못함"


def _rebuild(root: Path, md: Path, form: str, ref: str) -> tuple[str | None, bytes | None, str]:
    """작업본 md 의 양식 form 을 메모리에서 다시 만든다. (root 기준 경로, 바이트, "") 또는 (None, None, 못 만든 사유)."""
    from checker import export

    try:
        text = md.read_text(encoding="utf-8")
        sections = export.parse_spec(text).get(form)
        if sections is None:
            return None, None, "작업본에 이 양식 소절이 없습니다"
        rel = md.resolve().relative_to(root.resolve()).as_posix()
        writes, problems, _ = export.build_form(
            form, sections, root, None, None, rel, export._head_meta(text), None, compare_ref=ref,
        )
    except export.ExportError as exc:
        return None, None, f"다시 만들지 못했습니다: {exc.reason}"
    except (OSError, UnicodeDecodeError) as exc:
        return None, None, f"작업본을 읽지 못했습니다: {exc}"
    if problems:
        reasons = "; ".join(str(p.get("reason", "")) for p in problems[:3])
        return None, None, f"작업본이 지금 산출할 수 없는 상태입니다(산출 거부 {len(problems)}건: {reasons})"
    if not writes:
        return None, None, "산출 엔진이 파일을 내지 않았습니다"
    path, data = writes[0]
    return _nfc(Path(path).resolve().relative_to(root.resolve()).as_posix()), data, ""


# ------------------------------------------------------------------ 비교

def _norm(value) -> str:
    """칸 값을 비교용 글자로(srs_export_check 와 같은 규칙)."""
    if value is None:
        return ""
    if isinstance(value, float) and value == int(value):
        value = int(value)
    if hasattr(value, "isoformat"):
        value = value.isoformat()
    return str(value).replace("\r\n", "\n").replace("\r", "\n").strip()


def _media(zf: zipfile.ZipFile, prefix: str) -> list[str]:
    return sorted(hashlib.sha256(zf.read(n)).hexdigest() for n in zf.namelist() if n.startswith(prefix) and not n.endswith("/"))


def _same_zip(a: bytes, b: bytes) -> bool:
    with zipfile.ZipFile(io.BytesIO(a)) as za, zipfile.ZipFile(io.BytesIO(b)) as zb:
        if sorted(za.namelist()) != sorted(zb.namelist()):
            return False
        return all(za.read(n) == zb.read(n) for n in za.namelist())


def _short(text: str) -> str:
    return text if len(text) <= 40 else text[:40] + "…"


_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_R_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}Relationship"


def _num(text: str) -> str:
    """수 글자를 같은 모양으로(엑셀이 `12` 를 `12.0` 등으로 다시 쓸 수 있다)."""
    try:
        f = float(text)
    except ValueError:
        return text
    return str(int(f)) if f == int(f) and abs(f) < 1e15 else repr(f)


def _texts_of(el) -> str:
    """`<si>`·`<is>` 안의 글자. 윗주(`rPh`) 글자는 뺀다."""
    return "".join(t.text or "" for t in el.iter(_NS + "t") if t.getparent().tag != _NS + "rPh")


def _xlsx_content(data: bytes) -> tuple[list[str], dict[tuple[str, str], str], list[str]]:
    """(시트 이름 목록, {(시트, 칸): 값}, 그림 해시들). 값은 수식이면 `=수식`, 아니면 보이는 글자다.

    openpyxl 로 열지 않는다 — 개발사양서 템플릿은 styles.xml 이 11MB 라 한 번 여는 데 몇 초가 든다(#515). 시트 XML 과 공유 문자열만 읽는다.
    """
    from lxml import etree

    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = set(zf.namelist())
        rels = {
            r.get("Id"): r.get("Target", "")
            for r in etree.fromstring(zf.read("xl/_rels/workbook.xml.rels")).iter(_REL)
        }

        def part(target: str) -> str:
            return target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join("xl", target))

        sst: list[str] = []
        if "xl/sharedStrings.xml" in names:
            sst = [_texts_of(si) for si in etree.fromstring(zf.read("xl/sharedStrings.xml")).iter(_NS + "si")]
        sheets = [(s.get("name", ""), part(rels.get(s.get(_R_ID), ""))) for s in etree.fromstring(zf.read("xl/workbook.xml")).iter(_NS + "sheet")]
        cells: dict[tuple[str, str], str] = {}
        for title, path in sheets:
            root = etree.fromstring(zf.read(path))
            for c in root.iter(_NS + "c"):
                ref, kind = c.get("r"), c.get("t")
                f, v = c.find(_NS + "f"), c.find(_NS + "v")
                if f is not None and (f.text or "").strip():
                    value = "=" + f.text.strip()
                elif kind == "s" and v is not None and (v.text or "").strip().isdigit():
                    i = int(v.text)
                    value = sst[i] if i < len(sst) else ""
                elif kind == "inlineStr":
                    is_ = c.find(_NS + "is")
                    value = _texts_of(is_) if is_ is not None else ""
                elif v is not None and v.text is not None:
                    value = v.text if kind in ("str", "e") else "TRUE" if kind == "b" and v.text == "1" else "FALSE" if kind == "b" else _num(v.text)
                else:
                    value = ""
                value = _norm(value)
                if value and ref:
                    cells[(title, ref)] = value
        media = _media(zf, "xl/media/")
    return [t for t, _ in sheets], cells, media


def _cell_key(k: tuple[str, str]) -> tuple:
    col = re.sub(r"\d", "", k[1])
    row = int(re.sub(r"\D", "", k[1]) or 0)
    return (k[0], row, len(col), col)


def _diff_xlsx(want: bytes, have: bytes) -> list[dict]:
    w_names, w_cells, w_media = _xlsx_content(want)
    h_names, h_cells, h_media = _xlsx_content(have)
    diffs: list[dict] = []
    if w_names != h_names:
        diffs.append({"where": "시트 목록", "repo": _short(", ".join(h_names)), "regenerated": _short(", ".join(w_names))})
    for key in sorted(set(w_cells) | set(h_cells), key=_cell_key):
        if w_cells.get(key, "") != h_cells.get(key, ""):
            diffs.append({"where": f"{key[0]}!{key[1]}", "repo": _short(h_cells.get(key, "")), "regenerated": _short(w_cells.get(key, ""))})
    if w_media != h_media:
        same_count = len(w_media) == len(h_media)
        diffs.append({
            "where": "그림(xl/media)", "repo": f"{len(h_media)}개", "regenerated": f"{len(w_media)}개" + ("(내용이 다름)" if same_count else ""),
            **({"media_only": True} if same_count else {}),
        })
    return diffs


def _shape_texts(shapes) -> list[str]:
    out: list[str] = []
    for shp in shapes:
        if getattr(shp, "shape_type", None) == 6 or hasattr(shp, "shapes"):  # 묶음
            try:
                out += _shape_texts(shp.shapes)
                continue
            except AttributeError:
                pass
        if getattr(shp, "has_table", False) and shp.has_table:
            for row in shp.table.rows:
                out.append(" | ".join(_norm(c.text) for c in row.cells))
        elif getattr(shp, "has_text_frame", False) and shp.has_text_frame:
            t = "\n".join(_norm("".join(r.text for r in p.runs) or p.text) for p in shp.text_frame.paragraphs).strip()
            if t:
                out.append(t)
    return out


def _pptx_content(data: bytes) -> list[tuple[list[str], list[str]]]:
    from pptx import Presentation

    prs = Presentation(io.BytesIO(data))
    slides: list[tuple[list[str], list[str]]] = []
    for slide in prs.slides:
        pics = sorted(
            hashlib.sha256(rel.target_part.blob).hexdigest()
            for rel in slide.part.rels.values()
            if not rel.is_external and rel.reltype.endswith("/image")
        )
        slides.append((_shape_texts(slide.shapes), pics))
    return slides


def _diff_pptx(want: bytes, have: bytes) -> list[dict]:
    w, h = _pptx_content(want), _pptx_content(have)
    diffs: list[dict] = []
    if len(w) != len(h):
        diffs.append({"where": "쪽 수", "repo": str(len(h)), "regenerated": str(len(w))})
    for i, (ws, hs) in enumerate(zip(w, h), start=1):
        if ws[0] != hs[0]:
            gone = [t for t in hs[0] if t not in ws[0]]
            new = [t for t in ws[0] if t not in hs[0]]
            diffs.append({
                "where": f"{i}쪽 글자",
                "repo": _short(" / ".join(gone) or "(순서만 다름)"),
                "regenerated": _short(" / ".join(new) or "(순서만 다름)"),
            })
        if ws[1] != hs[1]:
            same_count = len(ws[1]) == len(hs[1])
            diffs.append({
                "where": f"{i}쪽 그림", "repo": f"{len(hs[1])}개", "regenerated": f"{len(ws[1])}개" + ("(내용이 다름)" if same_count else ""),
                **({"media_only": True} if same_count else {}),
            })
    return diffs


def _compare_bytes(kind: str, want: bytes, have: bytes) -> list[dict]:
    if _same_zip(want, have):
        return []
    return _diff_pptx(want, have) if kind == "pptx" else _diff_xlsx(want, have)


# ------------------------------------------------------------------ 한 산출물

def compare_output(
    root: Path, output_rel: str, form: dict, base: str = "origin/main", cache: dict | None = None, prefer: tuple[str, ...] = (),
) -> dict:
    """산출물 하나를 그 작업본으로 다시 만든 것과 비교한다. 결과에 `file`·`form`·`status` 가 있다.

    `cache` 는 여러 산출물을 볼 때 작업본 찾기·다시 만들기 결과를 나눠 쓰는 사전이다. `prefer` 의 작업본(이 PR 이 바꾼 md)부터 다시 만들어 본다.
    """
    cache = {} if cache is None else cache

    def rebuild(md: Path, ref: str):
        key = ("rebuild", str(md), form["name"], ref)
        if key not in cache:
            cache[key] = _rebuild(root, md, form["name"], ref)
        return cache[key]

    target = _nfc(output_rel)
    res = {"file": output_rel, "form": form["name"]}
    repo_file = root / output_rel
    if not repo_file.is_file():
        return {**res, **_cannot(f"`{output_rel}` 이 작업 폴더에 없습니다")}
    if ("md", form["name"]) not in cache:
        cache[("md", form["name"])] = _working_files(root, form["name"])
    first = {_nfc(p) for p in prefer}
    candidates = sorted(cache[("md", form["name"])], key=lambda m: _nfc(m.relative_to(root).as_posix()) not in first)
    if not candidates:
        return {**res, **_cannot(f"`### {form['name']}` 소절을 가진 작업본(md)을 찾지 못해 산출물과 비교하지 못했습니다")}
    reasons: list[str] = []
    for md in candidates:
        md_rel = md.relative_to(root).as_posix()
        path, data, why = rebuild(md, base)
        if path is None:
            reasons.append(f"{md_rel}: {why}")
            continue
        if path != target:
            continue
        try:
            text = md.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            text = ""
        if _DRAWING.search(text):
            ref = _baseline_ref(root, output_rel, base)
            if ref != base:
                path, data, why = rebuild(md, ref)
                if path is None:
                    return {**res, "working_file": md_rel, **_cannot(f"{md_rel}: {why}")}
        try:
            diffs = _compare_bytes(form["kind"], data, repo_file.read_bytes())
        except Exception as exc:  # noqa: BLE001 - 파일을 못 읽은 것은 같다고도 다르다고도 하지 않는다
            return {**res, "working_file": md_rel, **_cannot(f"산출물을 읽지 못했습니다: {type(exc).__name__}: {exc}")}
        if any(not d.get("media_only") for d in diffs):
            return {**res, "working_file": md_rel, "status": DIFFER, "differences": len(diffs), "items": diffs[:MAX_LISTED]}
        if diffs:
            # 글자·칸·그림 수는 같고 그림 바이트만 다르다. 엑셀·PowerPoint 는 저장할 때 그림을 다시 압축할 수 있어(기본 220ppi)
            # 캡처가 바뀐 것인지 열어 저장한 것인지 가리지 못한다 — 같다고도 다르다고도 하지 않는다.
            where = ", ".join(d["where"] for d in diffs[:5])
            return {**res, "working_file": md_rel, **_cannot(
                f"글자·칸은 작업본과 같고 그림 내용만 다릅니다({where}). 그림 파일이 바뀐 것인지, 엑셀·PowerPoint 로 열어 저장하며 그림이 다시 압축된 것인지 "
                "가리지 못했습니다 — 지금 작업본으로 다시 산출해 올리면 풀립니다"
            ), "items": diffs[:MAX_LISTED]}
        return {**res, "working_file": md_rel, "status": SAME}
    message = (
        "지금 작업본들로 다시 만들면 이 이름의 산출물이 나오지 않습니다(파일 이름에 들어가는 판·제목 같은 항목을 고친 뒤 다시 산출하지 않았거나, "
        "옛 판일 수 있습니다). 어느 작업본의 산출물인지 몰라 내용을 비교하지 못했습니다"
    )
    if reasons:
        message += f". 지금 산출할 수 없는 작업본 {len(reasons)}개는 다시 만들어 보지 못했습니다: " + " / ".join(reasons[:3])
    return {**res, **_cannot(message)}


def compare(root: Path, paths: list[str], base: str = "origin/main") -> dict:
    """경로 목록 중 산출물을 모두 비교한다. 산출물이 없으면 not_applicable. 목록에 있는 md 는 작업본 후보로 먼저 본다."""
    try:
        targets = outputs_in(paths, root)
    except _CannotCheck as exc:
        return _cannot(str(exc))
    if not targets:
        return {"status": NOT_APPLICABLE, "files": []}
    results = []
    cache: dict = {}
    try:
        for p, form in targets:
            results.append(compare_output(root, p, form, base, cache, tuple(x.strip() for x in paths if x.strip().endswith(".md"))))
    finally:
        from checker.readers import xlsx as xlsx_reader

        xlsx_reader.clear_cache()
    statuses = {r["status"] for r in results}
    status = DIFFER if DIFFER in statuses else CANNOT_CHECK if CANNOT_CHECK in statuses else SAME
    out: dict = {"status": status, "files": results}
    if status == CANNOT_CHECK:
        out["message"] = "; ".join(f"{r['file']}: {r['message']}" for r in results if r["status"] == CANNOT_CHECK)
    return out


# ------------------------------------------------------------------ PR 검사

_SPEC = re.compile(r"docs/spec/DEV-[^/]+\.md")


def spec_files(paths: list[str]) -> list[str]:
    """경로 목록에서 Spec 작업본(`docs/spec/DEV-*.md`)."""
    return [p.strip() for p in paths if _SPEC.fullmatch(_nfc(p.strip()))]


def check_spec_exports(changed: list[str], added: list[str], root: Path, base: str = "origin/main", cache: dict | None = None) -> list[dict]:
    """고친 Spec 마다 같은 PR 에 새 판 산출물이 있는지 본다(#1125, spec 스킬 "고치기" 2단계).

    spec 스킬은 양식이 있는 Spec 을 고치는 PR 마다 양식 변경이력에 새 버전 행을 더하고 개발사양서를 같은 PR 에서 다시 산출하게 한다.
    대상이 아닌 것: 이 PR 이 새로 만든 Spec(만들기는 산출을 묻기만 한다), `## 양식 항목` 이 없거나 원본이 SRS 가 아닌 산출 지도가 없는 Spec.
    결과 항목마다 `spec`·`form`·`status`(pass / violation / cannot_check). pass 면 `file` 이 그 산출물이고, 내용 비교는 산출물 대조가 한다.
    """
    from checker import export

    cache = {} if cache is None else cache
    added_n = {_nfc(a.strip()) for a in added}
    changed_n = {_nfc(c.strip()) for c in changed}
    out: list[dict] = []
    try:
        forms = {f["name"]: f for f in output_forms(root)}
    except _CannotCheck as exc:
        return [{"spec": "", "status": CANNOT_CHECK, "message": str(exc)}]
    for spec in spec_files(changed):
        if _nfc(spec) in added_n:
            continue  # 새 Spec: 만들기 단계는 산출을 묻기만 한다
        md = root / spec
        try:
            text = md.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            out.append({"spec": spec, "status": CANNOT_CHECK, "message": f"{spec} 를 읽지 못했습니다: {exc}"})
            continue
        if not _FORMS_HEAD.search(text):
            continue  # 양식이 없는 Spec
        try:
            names = [n for n in export.parse_spec(text) if n in forms]
        except export.ExportError as exc:
            out.append({"spec": spec, "status": CANNOT_CHECK, "message": f"{spec} 의 `## 양식 항목` 을 읽지 못했습니다: {exc.reason}"})
            continue
        for name in names:
            key = ("rebuild", str(md), name, base)
            if key not in cache:
                cache[key] = _rebuild(root, md, name, base)
            path, _, why = cache[key]
            if path is None:
                out.append({"spec": spec, "form": name, "status": CANNOT_CHECK, "message": (
                    f"{spec} 를 고쳤는데 {name} 를 다시 산출할 수 있는지 확인하지 못했습니다: {why}"
                )})
            elif path in changed_n:
                out.append({"spec": spec, "form": name, "status": "pass", "file": path})
            else:
                in_base = _in_ref(root, path, base)
                out.append({"spec": spec, "form": name, "status": "violation", "file": path, "in_base": bool(in_base)})
    return out


def for_pr(changed: list[str], root: Path, base: str = "origin/main", added: list[str] | None = None) -> dict | None:
    """PR 검사(`scripts/check_changed.py`)용. 바뀐(추가·수정) 파일 중 산출물도 Spec 작업본도 없으면 None(대상 아님, 키도 만들지 않는다).

    산출물이 작업본과 다르면 위반 `stale_output`, 고친 Spec 의 새 판 산출물이 PR 에 없으면 위반 `spec_not_exported`, 비교할 수 없으면 검사 불능이다.
    """
    added = list(added or [])
    try:
        targets = outputs_in(changed, root)
    except _CannotCheck as exc:
        return {"status": CANNOT_CHECK, "violations": [], "message": f"산출물이 작업본과 같은지 확인하지 못했습니다: {exc}"}
    specs = spec_files(changed)
    if not targets and not specs:
        return None
    result = compare(root, changed, base) if targets else {"status": NOT_APPLICABLE, "files": []}
    spec_results = check_spec_exports(changed, added, root, base) if specs else []
    if not targets and not spec_results:
        return None
    violations = []
    for r in result.get("files", []):
        if r["status"] != DIFFER:
            continue
        where = ", ".join(i["where"] for i in r.get("items", [])[:5])
        violations.append({
            "rule": "stale_output",
            "file": r["file"],
            "working_file": r.get("working_file"),
            "reason": (
                f"산출물이 옛 내용입니다 — `{r['file']}` 이 작업본 `{r.get('working_file')}` 으로 다시 만든 것과 {r.get('differences')}곳이 다릅니다(예: {where})."
            ),
            "fix": (
                "작업본을 고친 뒤 산출을 다시 하지 않은 것입니다. 그 스킬로 다시 산출해(이 브랜치에서 만든 판은 같은 버전으로 덮어써진다) 이 PR 에 올리십시오. "
                "작업본을 고치지 않았다면 산출한 플러그인 버전이 검사 엔진(stable)과 달라서일 수 있습니다 — /harness:update 뒤 다시 산출하십시오."
            ),
            "items": r.get("items", []),
        })
    for r in spec_results:
        if r["status"] != "violation":
            continue
        why = (
            f"양식 변경이력의 버전이 그대로라 `{r['file']}` 이 이미 main 에 있는 판입니다"
            if r.get("in_base") else f"이 PR 에 `{r['file']}` 이 없습니다"
        )
        violations.append({
            "rule": "spec_not_exported",
            "file": r["file"],
            "working_file": r["spec"],
            "reason": f"Spec 을 고쳤는데 {r['form']} 를 다시 산출하지 않았습니다 — `{r['spec']}` 를 고친 PR 인데 {why}.",
            "fix": (
                "양식 변경이력 표에 새 버전 행(0.1 올림, 이번 설계 변경 요약)을 더하고 \"양식 파일로 뽑아줘\" 로 새 판을 같은 PR 에 올리십시오(spec 스킬 \"고치기\" 2단계)."
            ),
        })
    cannot = [f"{r['file']}: {r['message']}" for r in result.get("files", []) if r["status"] == CANNOT_CHECK]
    cannot += [f"{r['spec']}: {r['message']}" for r in spec_results if r["status"] == CANNOT_CHECK]
    # 검사 불능이 하나라도 있으면 검사 불능(종료코드 2)이다. 함께 나온 위반도 `violations` 에 그대로 싣는다.
    status = CANNOT_CHECK if cannot else "violation" if violations else "pass"
    out = {"status": status, "violations": violations, "files": result.get("files", []), "specs": spec_results}
    if status == CANNOT_CHECK:
        out["message"] = "; ".join(cannot)
    return out


# ------------------------------------------------------------------ 진입점

def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="산출물이 작업본으로 다시 만든 것과 같은지 본다(#1125)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("compare", help="산출물 경로들을 작업본으로 다시 만든 것과 비교한다")
    p1.add_argument("--root", type=Path, default=Path("."))
    p1.add_argument("--base", default="origin/main", help="화면 그림 변경 표시의 지난 판을 읽을 git ref(기본 origin/main)")
    p1.add_argument("paths", nargs="+")
    args = parser.parse_args(argv)
    try:
        result = compare(args.root.resolve(), args.paths, args.base)
        code = {SAME: EXIT_SAME, NOT_APPLICABLE: EXIT_SAME, DIFFER: EXIT_DIFFER}.get(result["status"], EXIT_CANNOT)
    except Exception as exc:  # noqa: BLE001 - 예상 못 한 오류도 검사 불능이다
        result, code = _cannot(f"예상하지 못한 오류: {type(exc).__name__}: {exc}"), EXIT_CANNOT
    print(json.dumps(result, ensure_ascii=False))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
