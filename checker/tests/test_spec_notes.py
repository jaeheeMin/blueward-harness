"""바뀐 Spec 의 확인할 곳(#1128): 상세 설계 미정, 빈 사용 객체 표, 개발 ID 하네스 번호·중복."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from check_changed import main_entry  # noqa: E402
from render_report import exit2_cause, render  # noqa: E402

from checker.cli import EXIT_PASS  # noqa: E402
from checker.spec_notes import check_spec_notes  # noqa: E402

OBJ_ROWS = "| ABAP Class | ZCL_PP_REPORT | 생성 | |\n"


def _spec(root: Path, name: str, design: str = "- 모델: RAP 조회", objects: str | None = OBJ_ROWS,
          dev_id: str | None = "PP-020") -> str:
    path = root / "docs" / "spec" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    obj = "" if objects is None else f"## 사용 객체\n\n| 종류 | 이름 | 작업 | 비고 |\n|---|---|---|---|\n{objects}\n"
    form = "" if dev_id is None else (
        "## 양식 항목\n\n### 개발사양서 · Cover\n\n| 항목 | 값 |\n|---|---|\n"
        f"| 개발 ID | {dev_id} |\n| Title | 시험 |\n"
    )
    path.write_text(
        f"# {name}\n\n## 근거 요구사항\n\nREQ-001\n\n## 상세 설계\n\n{design}\n\n{obj}## 참조\n\n없음\n\n{form}",
        encoding="utf-8",
    )
    return f"docs/spec/{name}"


def _kinds(r: dict | None) -> list[str]:
    return [w["kind"] for w in (r or {}).get("warnings", [])]


def test_다_채운_Spec_은_알릴_것이_없다(tmp_path):
    rel = _spec(tmp_path, "DEV-001-a.md")
    assert check_spec_notes(tmp_path, [rel]) is None


def test_상세_설계에_미정이_남으면_개수와_줄을_알린다(tmp_path):
    rel = _spec(tmp_path, "DEV-001-a.md", design="- 계산식: 미정\n- 권한: 미정(확인 뒤)\n- 미정이라는 말이 아닌 미정이다\n\n### 미정\n")
    r = check_spec_notes(tmp_path, [rel])
    [w] = [x for x in r["warnings"] if x["kind"] == "undecided"]
    assert r["status"] == "pass" and w["count"] == 2 and "2곳" in w["message"]
    assert w["lines"] == ["- 계산식: 미정", "- 권한: 미정(확인 뒤)"]


def test_사용_객체_표가_자리표시_줄뿐이면_알린다(tmp_path):
    rel = _spec(tmp_path, "DEV-001-a.md", objects="|  |  |  |  |\n")
    assert _kinds(check_spec_notes(tmp_path, [rel])) == ["objects_empty"]


def test_사용_객체_절이_없는_옛_Spec_은_보지_않는다(tmp_path):
    rel = _spec(tmp_path, "DEV-001-a.md", objects=None)
    assert check_spec_notes(tmp_path, [rel]) is None


def test_개발_ID_에_DEV_번호를_쓰면_알린다(tmp_path):
    rel = _spec(tmp_path, "DEV-003-a.md", dev_id="DEV-003")
    [w] = check_spec_notes(tmp_path, [rel])["warnings"]
    assert w["kind"] == "dev_id_dev_number" and "DEV-003" in w["message"]


def test_개발_ID_가_다른_Spec_과_겹치면_알린다(tmp_path):
    _spec(tmp_path, "DEV-010-a.md", dev_id="SD-006-01")
    rel = _spec(tmp_path, "DEV-023-b.md", dev_id="SD-006-01")
    [w] = check_spec_notes(tmp_path, [rel])["warnings"]
    assert w["kind"] == "dev_id_duplicate" and w["files"] == ["docs/spec/DEV-010-a.md", rel]


def test_바뀐_Spec_이_안_낀_기존_중복은_알리지_않는다(tmp_path):
    _spec(tmp_path, "DEV-010-a.md", dev_id="SD-006-01")
    _spec(tmp_path, "DEV-023-b.md", dev_id="SD-006-01")
    rel = _spec(tmp_path, "DEV-030-c.md", dev_id="SD-007")
    assert check_spec_notes(tmp_path, [rel]) is None


def test_PR_검사는_경고만_싣고_통과로_끝난다(tmp_path, monkeypatch, capsys):
    (tmp_path / "대한물산" / "templates").mkdir(parents=True)  # Spec 은 관할 밖(out_of_scope)이 되게 기준 폴더를 따로 둔다
    (tmp_path / "대한물산" / "rules").mkdir()
    rel = _spec(tmp_path, "DEV-001-a.md", design="- 계산식: 미정", objects="|  |  |  |  |\n")
    (tmp_path / "changed.txt").write_text(rel + "\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    code = main_entry(["changed.txt"])
    report = json.loads(capsys.readouterr().out)
    assert code == EXIT_PASS
    assert {w["kind"] for w in report["spec_notes"]["warnings"]} == {"undecided", "objects_empty"}
    text = render(report, code)
    assert "## Spec 확인할 곳" in text and "- 계산식: 미정" in text
    assert exit2_cause(report) == "config"  # 종료코드 2 원인 판정에 끼어도 retry 로 오인하지 않는다
