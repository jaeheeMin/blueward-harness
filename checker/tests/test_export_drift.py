"""PR 이 올린 산출물이 같은 PR 의 작업본으로 다시 만든 것과 같은지 보는 `checker/export_drift.py`(#1125)를 검증한다.

12/13 산출물 점검에서 Spec 작업본의 Purpose 를 고친 뒤 산출을 다시 하지 않았는데 같은 PR 의 옛 개발사양서가 위반 0 으로 통과했다.
그 경우(작업본만 고치고 산출물을 다시 내지 않은 PR)가 「산출물이 옛 내용」 으로 걸리는지, xlsx(개발사양서·CTS·Role·단위테스트 모양)와
pptx(매뉴얼 모양) 둘 다 본다. 비교할 수 없는 경우는 검사 불능이어야 한다(통과 아님).
"""
from __future__ import annotations

import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import openpyxl
import pytest
from pptx import Presentation

from checker import export, export_drift as ed
from checker.tests import test_export as te
from checker.tests import test_export_pptx as tp

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from check_changed import main_entry  # noqa: E402
from render_report import exit2_cause, render  # noqa: E402

SPEC_REL = "docs/spec/DEV-001-시험.md"
XLSX = "docs/out/T_01_시험 건 1_v1.1.xlsx"
MANUAL_REL = "docs/spec/DEV-001.md"
PPTX = "docs/out/M_Production(생산)_생산계획 보드_v0.1.pptx"


def _produce(root: Path, md_rel: str) -> list[str]:
    code, report = export.run(root / md_rel, root, None)
    assert code in (export.EXIT_OK, export.EXIT_WARNING), report
    return report["files"]


@pytest.fixture
def proj(tmp_path: Path) -> Path:
    """test_export 의 시험 양식(xlsx)으로 작업본을 쓰고 진짜 산출 결과를 저장소 산출물로 둔다."""
    root = tmp_path / "repo"
    (root / "templates" / "forms").mkdir(parents=True)
    (root / "rules").mkdir()
    (root / "templates" / "forms" / "시험양식.yaml").write_text(te.MAP, encoding="utf-8")
    (root / "rules" / "test.yaml").write_text(te.RULES, encoding="utf-8")
    te._make_template(root / "templates" / "시험.xlsx")
    (root / SPEC_REL).parent.mkdir(parents=True)
    (root / SPEC_REL).write_text(te.SPEC, encoding="utf-8")
    assert _produce(root, SPEC_REL) == [XLSX]
    return root


@pytest.fixture
def mproj(tmp_path: Path) -> Path:
    """test_export_pptx 의 시험 매뉴얼(pptx) 양식으로 같은 일을 한다."""
    root = _pptx_proj(tmp_path)
    (root / MANUAL_REL).write_text(tp.SPEC, encoding="utf-8")
    assert _produce(root, MANUAL_REL) == [PPTX]
    return root


def _pptx_proj(tmp_path: Path) -> Path:
    (tmp_path / "templates" / "forms").mkdir(parents=True)
    (tmp_path / "rules").mkdir()
    (tmp_path / "docs" / "img").mkdir(parents=True)
    (tmp_path / "docs" / "spec").mkdir(parents=True)
    (tmp_path / "templates" / "forms" / "시험매뉴얼.yaml").write_text(tp.MAP, encoding="utf-8")
    (tmp_path / "rules" / "test.yaml").write_text(tp.RULES, encoding="utf-8")
    tp._make_template(tmp_path / "templates" / "시험.pptx")
    (tmp_path / "docs" / "img" / "a.png").write_bytes(tp._png((0, 150, 0), (320, 200)))
    (tmp_path / "docs" / "img" / "b.png").write_bytes(tp._png((150, 0, 150), (100, 200)))
    return tmp_path


def _one(root: Path, path: str = XLSX) -> dict:
    result = ed.compare(root, [path])
    assert len(result["files"]) == 1, result
    return result["files"][0]


def _edit(root: Path, rel: str, old: str, new: str) -> None:
    p = root / rel
    text = p.read_text(encoding="utf-8")
    assert old in text
    p.write_text(text.replace(old, new), encoding="utf-8")


# --- 어떤 파일이 산출물인가 --------------------------------------------------

def test_지도의_산출_폴더와_파일명_모양에_맞는_xlsx_pptx_만_산출물이다(proj):
    found = ed.outputs_in([XLSX, "docs/out/메모.xlsx", "docs/spec/DEV-001-시험.md", "docs/other/T_01_x_v1.1.xlsx"], proj)
    assert [p for p, _ in found] == [XLSX]
    assert found[0][1]["name"] == "시험양식" and found[0][1]["kind"] == "xlsx"


def test_SRS_원본_지도는_대상이_아니다_srs_export_check_가_본다(proj):
    (proj / "templates" / "forms" / "Backlog.yaml").write_text(te.BACKLOG_MAP, encoding="utf-8")
    assert [f["name"] for f in ed.output_forms(proj)] == ["시험양식"]


def test_산출물이_없는_목록은_대상이_아니다(proj):
    assert ed.compare(proj, ["docs/spec/DEV-001-시험.md"]) == {"status": "not_applicable", "files": []}
    assert ed.for_pr(["docs/메모.md"], proj) is None
    assert ed.for_pr(["docs/spec/DEV-001-시험.md"], proj, added=["docs/spec/DEV-001-시험.md"]) is None  # 새 Spec


# --- xlsx(개발사양서·CTS·Role·단위테스트 모양) --------------------------------

def test_같은_작업본으로_만든_산출물이면_same(proj):
    r = _one(proj)
    assert r["status"] == "same" and r["working_file"] == SPEC_REL


def test_작업본만_고치고_다시_산출하지_않으면_differ_이고_다른_칸을_알려_준다(proj):
    """12/13 재현: Spec 작업본의 값(개발사양서의 Purpose 같은 칸)을 고치고 산출을 다시 하지 않았다."""
    _edit(proj, SPEC_REL, "| 수량 | 12 |", "| 수량 | 13 |")
    r = _one(proj)
    assert r["status"] == "differ"
    assert {"where": "Info!B6", "repo": "12", "regenerated": "13"} in r["items"]


def test_작업본_표에_행을_더하면_새_행이_differ(proj):
    _edit(proj, SPEC_REL, "| 4 | f |", "| 4 | f |\n| 5 | g |")
    r = _one(proj)
    assert r["status"] == "differ" and any(i["where"].startswith("Log!") and i["repo"] == "" for i in r["items"])


def test_엑셀로_다시_저장해_바이트가_달라도_값이_같으면_same(proj):
    before = (proj / XLSX).read_bytes()
    wb = openpyxl.load_workbook(proj / XLSX)
    wb.save(proj / XLSX)
    assert (proj / XLSX).read_bytes() != before
    assert _one(proj)["status"] == "same"


def test_산출물의_값을_손으로_고치면_differ(proj):
    wb = openpyxl.load_workbook(proj / XLSX)
    wb["Info"]["A20"] = "손으로 고침"
    wb.save(proj / XLSX)
    r = _one(proj)
    assert r["status"] == "differ"
    assert {"where": "Info!A20", "repo": "손으로 고침", "regenerated": "손대지 않을 칸"} in r["items"]


def test_다른_곳_목록은_열_개까지만_싣고_개수는_다_센다(proj):
    rows = "\n".join(f"| {n} | 줄{n} |" for n in range(5, 25))
    _edit(proj, SPEC_REL, "| 4 | f |", "| 4 | f |\n" + rows)
    r = _one(proj)
    assert r["differences"] > ed.MAX_LISTED and len(r["items"]) == ed.MAX_LISTED


def test_그림_바이트만_다르면_검사_불능이다_다시_압축됐는지_가리지_못한다(proj):
    """엑셀·PowerPoint 는 저장할 때 그림을 다시 압축할 수 있다. 글자·칸이 같은데 그림 내용만 다르면 같다고도 다르다고도 하지 않는다."""
    def with_media(data: bytes, blob: bytes) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(data)) as zi, zipfile.ZipFile(buf, "w") as zo:
            for it in zi.infolist():
                zo.writestr(it, zi.read(it.filename))
            zo.writestr("xl/media/image1.png", blob)
        return buf.getvalue()

    want = (proj / XLSX).read_bytes()
    diffs = ed._compare_bytes("xlsx", with_media(want, b"A"), with_media(want, b"B"))
    assert diffs and all(d.get("media_only") for d in diffs)
    diffs = ed._compare_bytes("xlsx", with_media(want, b"A"), want)  # 그림 수가 다르면 확실히 다르다
    assert diffs and not any(d.get("media_only") for d in diffs)


def test_작업본이_지금_산출할_수_없는_상태면_검사_불능(proj):
    _edit(proj, SPEC_REL, "| 코드 | X-01 |", "| 코드 | 미정 |")
    r = _one(proj)
    assert r["status"] == "cannot_check" and "산출할 수 없는 상태" in r["message"]


def test_파일명_항목을_고쳐_다른_이름이_나오면_어느_작업본의_산출물인지_몰라_검사_불능(proj):
    _edit(proj, SPEC_REL, "| 1.1 | 2026-10-08 | 수정<br>두 줄 |", "| 1.1 | 2026-10-08 | 수정<br>두 줄 |\n| 1.2 | 2026-10-09 | 또 |")
    r = _one(proj)
    assert r["status"] == "cannot_check" and "이 이름의 산출물이 나오지 않습니다" in r["message"]


def test_양식_소절을_가진_작업본이_없으면_검사_불능(proj):
    (proj / SPEC_REL).unlink()
    r = _one(proj)
    assert r["status"] == "cannot_check" and "찾지 못해" in r["message"]


def test_templates_안의_md_는_작업본으로_보지_않는다(proj):
    (proj / "templates" / "견본.md").write_text(te.SPEC, encoding="utf-8")
    assert ed._working_files(proj, "시험양식") == [proj / SPEC_REL]


def test_작업본이_여럿이면_이름이_맞는_작업본과_비교한다(proj):
    other = te.SPEC.replace("| 코드 | X-01 |", "| 코드 | X-02 |")
    (proj / "docs" / "spec" / "DEV-000-다른.md").write_text(other, encoding="utf-8")  # 정렬상 먼저 온다
    r = _one(proj)
    assert r["status"] == "same" and r["working_file"] == SPEC_REL


def test_저장소_안에_아무것도_쓰지_않는다(proj):
    before = sorted(p.relative_to(proj).as_posix() for p in proj.rglob("*") if p.is_file())
    _edit(proj, SPEC_REL, "| 수량 | 12 |", "| 수량 | 13 |")
    ed.compare(proj, [XLSX])
    assert sorted(p.relative_to(proj).as_posix() for p in proj.rglob("*") if p.is_file()) == before


def test_양식_지도를_못_읽으면_검사_불능(proj):
    (proj / "templates" / "forms" / "깨짐.yaml").write_text("산출: [깨짐\n", encoding="utf-8")
    assert ed.compare(proj, [XLSX])["status"] == "cannot_check"


# --- pptx(사용자 매뉴얼 모양) -------------------------------------------------

def test_매뉴얼_pptx_같은_작업본이면_same(mproj):
    r = _one(mproj, PPTX)
    assert r["status"] == "same" and r["working_file"] == MANUAL_REL


def test_매뉴얼_작업본_글을_고치고_다시_산출하지_않으면_differ(mproj):
    _edit(mproj, MANUAL_REL, "| 기능 설명 | 첫째 화면 설명입니다. |", "| 기능 설명 | 첫째 화면 설명을 고쳤습니다. |")
    r = _one(mproj, PPTX)
    assert r["status"] == "differ"
    assert any("쪽 글자" in i["where"] and "고쳤습니다" in i["regenerated"] for i in r["items"])


def test_매뉴얼_번호_설명을_더하면_쪽_수가_달라져_differ(mproj):
    _edit(mproj, MANUAL_REL, "7. 일곱\n", "7. 일곱\n8. 여덟\n9. 아홉\n10. 열\n")
    r = _one(mproj, PPTX)
    assert r["status"] == "differ" and any(i["where"] == "쪽 수" for i in r["items"])


def test_매뉴얼_캡처_그림을_바꾸면_검사_불능이다(mproj):
    (mproj / "docs" / "img" / "a.png").write_bytes(tp._png((200, 10, 10), (320, 200)))
    r = _one(mproj, PPTX)
    assert r["status"] == "cannot_check" and "그림 내용만" in r["message"]


def test_매뉴얼을_다시_저장해_바이트가_달라도_글자가_같으면_same(mproj):
    """PowerPoint 로 열어 저장한 것처럼 압축·문서 속성이 바뀌어도 쪽 글자·그림이 같으면 같다."""
    path = mproj / PPTX
    before = path.read_bytes()
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(before)) as zi, zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as zo:
        for it in zi.infolist():
            data = zi.read(it.filename)
            if it.filename == "docProps/app.xml":
                data = data.replace(b"</Properties>", b"<Company>x</Company></Properties>")
            zo.writestr(it.filename, data)
    path.write_bytes(buf.getvalue())
    assert path.read_bytes() != before and not ed._same_zip(before, path.read_bytes())
    assert _one(mproj, PPTX)["status"] == "same"


# --- 화면 그림 변경 표시의 지난 판 ---------------------------------------------

def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout.strip()


def test_지난_판은_base_에_없는_산출물이면_base_있으면_처음_들어온_커밋의_부모(proj):
    _git(proj, "init", "-q")
    _git(proj, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "첫")
    first = _git(proj, "rev-parse", "HEAD")
    _git(proj, "update-ref", "refs/remotes/origin/main", "HEAD")
    assert ed._baseline_ref(proj, XLSX, "origin/main") == "origin/main"
    _git(proj, "add", "-A")
    _git(proj, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "산출")
    added = _git(proj, "rev-parse", "HEAD")
    _git(proj, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "뒤")
    _git(proj, "update-ref", "refs/remotes/origin/main", "HEAD")
    assert ed._baseline_ref(proj, XLSX, "origin/main") == f"{added}^"
    assert _git(proj, "rev-parse", f"{added}^") == first


def test_그림이_있는_작업본은_지난_판_ref_로_다시_만든다(proj, monkeypatch):
    seen: list[str] = []
    real = ed._rebuild

    def spy(root, md, form, ref):
        seen.append(ref)
        return real(root, md, form, ref)

    monkeypatch.setattr(ed, "_rebuild", spy)
    monkeypatch.setattr(ed, "_baseline_ref", lambda root, rel, base: "abc^")
    monkeypatch.setattr(ed, "_DRAWING", __import__("re").compile("시험양식"))  # 그림 절이 있는 작업본으로 친다
    ed.compare(proj, [XLSX])
    assert seen[:2] == ["origin/main", "abc^"]


# --- CLI ---------------------------------------------------------------------

def test_cli_종료코드는_same_0_differ_1_검사불능_2(proj, capsys):
    assert ed.main(["compare", "--root", str(proj), XLSX]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "same"
    _edit(proj, SPEC_REL, "| 수량 | 12 |", "| 수량 | 13 |")
    assert ed.main(["compare", "--root", str(proj), XLSX]) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "differ"
    _edit(proj, SPEC_REL, "| 코드 | X-01 |", "| 코드 | 미정 |")
    assert ed.main(["compare", "--root", str(proj), XLSX]) == 2
    assert json.loads(capsys.readouterr().out)["status"] == "cannot_check"


# --- PR 검사 연결(check_changed) ---------------------------------------------

def _pr(root: Path, monkeypatch, capsys, changed: list[str], added: list[str] | None = None, switches: str | None = None):
    if switches is not None:
        (root / "rules" / "cross-checks").mkdir(parents=True, exist_ok=True)
        (root / "rules" / "cross-checks" / "switches.yaml").write_text(switches, encoding="utf-8")
    (root / "changed.txt").write_text("\n".join(changed) + "\n", encoding="utf-8")
    (root / "diff.txt").write_text("", encoding="utf-8")
    (root / "added.txt").write_text("\n".join(added if added is not None else changed) + "\n", encoding="utf-8")
    monkeypatch.chdir(root)
    monkeypatch.delenv("DOC_GUARD_OPEN_PRS", raising=False)
    monkeypatch.setenv("DOC_GUARD_DIFF_FILE", "diff.txt")
    monkeypatch.setenv("DOC_GUARD_ADDED_FILES", "added.txt")
    code = main_entry(["changed.txt"])
    out = capsys.readouterr().out
    return code, json.loads(out[out.index("{"):])


def test_PR_검사_산출물이_작업본과_같으면_통과(proj, monkeypatch, capsys):
    code, report = _pr(proj, monkeypatch, capsys, [XLSX, SPEC_REL])
    assert report["export_drift"]["status"] == "pass", report["export_drift"]
    assert code == 0, report
    assert "작업본으로 다시 만든 것과 같습니다" in render(report, code)


def test_PR_검사_작업본만_고치고_산출물을_다시_내지_않으면_위반_stale_output(proj, monkeypatch, capsys):
    """완료 기준: 작업본만 고치고 산출물을 다시 내지 않은 PR 이 「산출물이 옛 내용」 으로 걸린다."""
    _edit(proj, SPEC_REL, "| 수량 | 12 |", "| 수량 | 13 |")
    code, report = _pr(proj, monkeypatch, capsys, [XLSX, SPEC_REL])
    assert code == 1
    drift = report["export_drift"]
    assert drift["status"] == "violation" and [v["rule"] for v in drift["violations"]] == ["stale_output"]
    text = render(report, code)
    assert "산출물이 옛 내용" in text and "Info!B6" in text and "stale_output" not in text


def test_PR_검사_다시_만들지_못하면_검사_불능이다(proj, monkeypatch, capsys):
    _edit(proj, SPEC_REL, "| 코드 | X-01 |", "| 코드 | 미정 |")
    code, report = _pr(proj, monkeypatch, capsys, [XLSX])
    assert code == 2 and report["export_drift"]["status"] == "cannot_check"
    assert "검사 불능" in render(report, code)
    assert exit2_cause(report) == "config"


def test_PR_검사_Spec_만_고치고_개발사양서를_다시_산출하지_않으면_위반(proj, monkeypatch, capsys):
    """사용자 결정(#1125): 양식이 있는 Spec 을 고치는 PR 은 새 판 개발사양서를 같은 PR 에 올린다."""
    _edit(proj, SPEC_REL, "| 수량 | 12 |", "| 수량 | 13 |")
    code, report = _pr(proj, monkeypatch, capsys, [SPEC_REL], added=[])
    assert code == 1
    drift = report["export_drift"]
    assert [v["rule"] for v in drift["violations"]] == ["spec_not_exported"]
    assert "이미 main 에 있는 판" not in drift["violations"][0]["reason"]  # git 이 없으니 base 에 있는지 모른다 — 없다고 말한다
    text = render(report, code)
    assert "Spec 을 고쳤는데 시험양식 를 다시 산출하지 않았습니다" in text and "새 버전 행" in text


def test_PR_검사_Spec_과_새_판_산출물을_함께_올리면_통과(proj, monkeypatch, capsys):
    new = te.SPEC.replace("| 수량 | 12 |", "| 수량 | 13 |").replace(
        "| 1.1 | 2026-10-08 | 수정<br>두 줄 |", "| 1.1 | 2026-10-08 | 수정<br>두 줄 |\n| 1.2 | 2026-10-09 | 수량 변경 |")
    (proj / SPEC_REL).write_text(new, encoding="utf-8")
    new_xlsx = XLSX.replace("v1.1", "v1.2")
    assert _produce(proj, SPEC_REL) == [new_xlsx]
    code, report = _pr(proj, monkeypatch, capsys, [SPEC_REL, new_xlsx], added=[new_xlsx])
    drift = report["export_drift"]
    assert drift["status"] == "pass" and code == 0, drift
    assert [s["status"] for s in drift["specs"]] == ["pass"]
    assert "새 판 산출물이 이 PR 에 있습니다" in render(report, code)


def test_PR_검사_Spec_과_새_판을_올렸는데_그_뒤_Spec_을_또_고치면_stale_output(proj, monkeypatch, capsys):
    new = te.SPEC.replace("| 1.1 | 2026-10-08 | 수정<br>두 줄 |", "| 1.1 | 2026-10-08 | 수정<br>두 줄 |\n| 1.2 | 2026-10-09 | 변경 |")
    (proj / SPEC_REL).write_text(new, encoding="utf-8")
    new_xlsx = XLSX.replace("v1.1", "v1.2")
    _produce(proj, SPEC_REL)
    _edit(proj, SPEC_REL, "| 수량 | 12 |", "| 수량 | 14 |")
    code, report = _pr(proj, monkeypatch, capsys, [SPEC_REL, new_xlsx], added=[new_xlsx])
    assert code == 1 and [v["rule"] for v in report["export_drift"]["violations"]] == ["stale_output"]


def test_PR_검사_새_Spec_은_산출을_요구하지_않는다(proj, monkeypatch, capsys):
    code, report = _pr(proj, monkeypatch, capsys, [SPEC_REL], added=[SPEC_REL])
    assert "export_drift" not in report


def test_PR_검사_양식_없는_Spec_은_대상이_아니다(proj, monkeypatch, capsys):
    _edit(proj, SPEC_REL, "## 양식 항목", "## 메모")
    code, report = _pr(proj, monkeypatch, capsys, [SPEC_REL], added=[])
    assert "export_drift" not in report


def test_PR_검사_고친_Spec_을_산출할_수_없으면_검사_불능(proj, monkeypatch, capsys):
    _edit(proj, SPEC_REL, "| 코드 | X-01 |", "| 코드 | 미정 |")
    code, report = _pr(proj, monkeypatch, capsys, [SPEC_REL], added=[])
    assert code == 2 and report["export_drift"]["status"] == "cannot_check"


def test_PR_검사_다른_작업본만_고친_PR_은_대상이_아니다(proj, monkeypatch, capsys):
    other = "docs/manual/x.md"
    (proj / other).parent.mkdir(parents=True)
    (proj / other).write_text(te.SPEC, encoding="utf-8")
    code, report = _pr(proj, monkeypatch, capsys, [other], added=[])
    assert "export_drift" not in report


def test_버전을_안_올리면_main_에_있는_판이라고_알린다(proj, monkeypatch):
    monkeypatch.setattr(ed, "_in_ref", lambda root, rel, ref: True)
    _edit(proj, SPEC_REL, "| 수량 | 12 |", "| 수량 | 13 |")
    r = ed.for_pr([SPEC_REL], proj, added=[])
    assert "이미 main 에 있는 판" in r["violations"][0]["reason"]


def test_PR_검사_스위치로_끄면_disabled(proj, monkeypatch, capsys):
    _edit(proj, SPEC_REL, "| 수량 | 12 |", "| 수량 | 13 |")
    code, report = _pr(proj, monkeypatch, capsys, [XLSX], switches="산출_대조: false\n")
    assert report["export_drift"] == {"status": "disabled"} and code == 0
    assert "산출물 대조: 이 저장소 설정" in render(report, code)


def test_push_나_로컬처럼_추가_목록이_없으면_대상이_아니다(proj, monkeypatch, capsys):
    _edit(proj, SPEC_REL, "| 수량 | 12 |", "| 수량 | 13 |")
    (proj / "changed.txt").write_text(XLSX + "\n", encoding="utf-8")
    monkeypatch.chdir(proj)
    monkeypatch.delenv("DOC_GUARD_ADDED_FILES", raising=False)
    monkeypatch.delenv("DOC_GUARD_DIFF_FILE", raising=False)
    monkeypatch.delenv("DOC_GUARD_OPEN_PRS", raising=False)
    main_entry(["changed.txt"])
    out = capsys.readouterr().out
    assert "export_drift" not in json.loads(out[out.index("{"):])
