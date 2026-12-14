"""고객이 산출물 엑셀에 채운 칸을 작업본으로 되가져오기(`checker.import_xlsx`, #1123)를 검증한다.

시험 양식은 openpyxl 로 코드에서 만든다. 단위테스트 List 를 본뜬다: 목록 시트(키 Test Case ID, 고객 칸 예정일(날짜)·상태,
지도가 가져오지 않는 칸 O 는 `비우기`), 반복 견본 TC(키 순서, 고객 칸 Test 결과), 사람 행 표(`행_금지`).
흐름: v0.1 산출 → 고객이 엑셀에 채움 → 되가져오기 → v0.2 산출에 남는지, 작업본·산출물 대조가 같은지.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import openpyxl
import pytest
import yaml

from checker import export, export_drift, import_xlsx
from checker.blank_template import map_problems

MAP = """\
양식: 시험목록
설명: 시험용
템플릿: ../시험목록.xlsx
산출:
  폴더: docs/unittest
  파일명: "시험목록_v{버전}.xlsx"
  자리:
    버전: {메타: 버전}
시트:
  - 이름: 목록
    표:
      - 이름: 목록
        머리글_행: 1
        시작_행: 2
        md_전용: [근거]
        열: {Test Case ID: A, Test Case 명: B, 예정일: C, 상태: D}
        되가져오기:
          키: [Test Case ID]
          열: [예정일, 상태]
    비우기: [O2:O50]
  - 이름: TC
    반복: true
    표:
      - 이름: 단계
        머리글_행: 1
        시작_행: 2
        열: {순서: A, 수행업무: B, Test 결과: C}
        되가져오기:
          키: [순서]
          열: [Test 결과]
  - 이름: 사람
    표:
      - 이름: 사용자
        머리글_행: 1
        시작_행: 2
        최대_행: 20
        열: {사원 번호: A, 이름: B}
        행_금지: 사람 정보는 저장소에 두지 않는다
"""

MD = """\
# 시험목록

버전: {ver}

## 양식 항목

### 시험목록 · 목록

#### 목록

| Test Case ID | Test Case 명 | 근거 |
|---|---|---|
| FI.01.01.01 | 전표 입력 | 시험 |
| FI.01.01.02 | 전표 조회 | 시험 |

### 시험목록 · TC · FI.01.01.01

#### 단계

| 순서 | 수행업무 |
|---|---|
| 01 | 화면 진입 |
| 02 | 저장 |

### 시험목록 · 사람

양식 지도: 사람 행은 비워 둔다.
"""


def _template(path: Path) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "목록"
    for i, h in enumerate(["Test Case ID", "Test Case 명", "예정일", "상태"], 1):
        ws.cell(1, i, h)
    ws.cell(1, 15, "KU")
    for r in range(2, 6):
        ws.cell(r, 3).number_format = "yyyy-mm-dd"
        for c in (1, 2, 4, 15):
            ws.cell(r, c).number_format = "@"
    tc = wb.create_sheet("TC")
    for i, h in enumerate(["순서", "수행업무", "Test 결과"], 1):
        tc.cell(1, i, h)
    for r in range(2, 6):
        tc.cell(r, 1).number_format = "@"
    p = wb.create_sheet("사람")
    p.cell(1, 1, "사원 번호")
    p.cell(1, 2, "이름")
    wb.save(path)


@pytest.fixture
def proj(tmp_path: Path) -> Path:
    (tmp_path / "templates" / "forms").mkdir(parents=True)
    (tmp_path / "docs" / "unittest").mkdir(parents=True)
    (tmp_path / "templates" / "forms" / "시험목록.yaml").write_text(MAP, encoding="utf-8")
    _template(tmp_path / "templates" / "시험목록.xlsx")
    (tmp_path / "docs" / "unittest" / "목록.md").write_text(MD.format(ver="0.1"), encoding="utf-8")
    return tmp_path


def _md(proj: Path) -> Path:
    return proj / "docs" / "unittest" / "목록.md"


def _xlsx(proj: Path, ver: str) -> Path:
    return proj / "docs" / "unittest" / f"시험목록_v{ver}.xlsx"


def _export(proj: Path, capsys) -> dict:
    code = export.main(["--spec", str(_md(proj)), "--form", "시험목록", "--root", str(proj)])
    report = json.loads(capsys.readouterr().out)
    assert code in (0, 3), report
    return report


def _import(proj: Path, capsys, ver: str = "0.1", *extra: str) -> tuple[int, dict]:
    code = import_xlsx.main(["--workbook", str(_md(proj)), "--form", "시험목록", "--from", str(_xlsx(proj, ver)),
                             "--root", str(proj), *extra])
    out = capsys.readouterr().out
    assert out.count("\n") == 1, "stdout 은 JSON 한 줄이어야 한다"
    return code, json.loads(out)


def _fill(path: Path, edits: dict[str, dict[str, object]]) -> None:
    wb = openpyxl.load_workbook(path)
    for sheet, cells in edits.items():
        for ref, v in cells.items():
            wb[sheet][ref] = v
    wb.save(path)


def _bump(proj: Path, ver: str) -> None:
    p = _md(proj)
    p.write_text(p.read_text(encoding="utf-8").replace("버전: 0.1", f"버전: {ver}"), encoding="utf-8")


CUSTOMER = {
    "목록": {"C2": dt.datetime(2026, 12, 20), "D2": "완료", "D3": "진행|중\n재확인"},
    "FI.01.01.01": {"C2": "P", "C3": "F"},
}


# ---------------------------------------------------------------- 완료 기준: v0.1 에 채운 칸이 v0.2 에 남는다

def test_v0_1_에_채운_칸이_되가져오기_뒤_v0_2_산출에_그대로_남는다(proj, capsys):
    _export(proj, capsys)
    _fill(_xlsx(proj, "0.1"), CUSTOMER)

    code, report = _import(proj, capsys)
    assert code == 0, report
    assert report["written"] is True
    got = {(c["sheet"], c["key"][next(iter(c["key"]))], c["column"]): c["new"] for c in report["changes"]}
    assert got == {
        ("목록", "FI.01.01.01", "예정일"): "2026-12-20",
        ("목록", "FI.01.01.01", "상태"): "완료",
        ("목록", "FI.01.01.02", "상태"): "진행|중\n재확인",
        ("FI.01.01.01", "01", "Test 결과"): "P",
        ("FI.01.01.01", "02", "Test 결과"): "F",
    }
    text = _md(proj).read_text(encoding="utf-8")
    assert "| Test Case ID | Test Case 명 | 근거 | 예정일 | 상태 |" in text  # 없던 열은 표 끝에 더한다
    assert "| FI.01.01.02 | 전표 조회 | 시험 |  | 진행\\|중<br>재확인 |" in text

    _bump(proj, "0.2")
    _export(proj, capsys)
    wb = openpyxl.load_workbook(_xlsx(proj, "0.2"))
    assert wb["목록"]["C2"].value == dt.datetime(2026, 12, 20)  # 날짜 칸은 날짜로 다시 나간다
    assert wb["목록"]["D2"].value == "완료"
    assert wb["목록"]["D3"].value == "진행|중\n재확인"
    assert wb["FI.01.01.01"]["C2"].value == "P" and wb["FI.01.01.01"]["C3"].value == "F"

    drift = export_drift.compare(proj, ["docs/unittest/시험목록_v0.2.xlsx"])
    assert drift["status"] == "same", drift


def test_check_는_작업본을_고치지_않고_바뀔_값만_보인다(proj, capsys):
    _export(proj, capsys)
    _fill(_xlsx(proj, "0.1"), CUSTOMER)
    before = _md(proj).read_text(encoding="utf-8")
    code, report = _import(proj, capsys, "0.1", "--check")
    assert code == 0
    assert report["written"] is False and len(report["changes"]) == 5
    assert _md(proj).read_text(encoding="utf-8") == before


def test_다시_돌리면_바뀔_값이_없다(proj, capsys):
    _export(proj, capsys)
    _fill(_xlsx(proj, "0.1"), CUSTOMER)
    _import(proj, capsys)
    after = _md(proj).read_text(encoding="utf-8")
    code, report = _import(proj, capsys)
    assert code == 0 and report["changes"] == [] and report["written"] is False
    assert _md(proj).read_text(encoding="utf-8") == after


# ---------------------------------------------------------------- 맞추지 못한 행은 버리지 않고 알린다

def test_키가_작업본에_없거나_빈_행은_unmatched_로_알리고_종료코드_3(proj, capsys):
    _export(proj, capsys)
    _fill(_xlsx(proj, "0.1"), {"목록": {"A4": "FI.09.09.09", "D4": "완료", "D5": "보류"}})
    code, report = _import(proj, capsys)
    assert code == 3
    reasons = {(u["row"], u["reason"]) for u in report["unmatched"]}
    assert (4, "작업본에 이 키의 행이 없다") in reasons
    assert (5, "키 칸이 비어 있어 작업본 행과 맞추지 못했다") in reasons
    assert {u["values"]["상태"] for u in report["unmatched"]} == {"완료", "보류"}


def test_작업본에_없는_반복_시트의_고객_값도_알린다(proj, capsys):
    _export(proj, capsys)
    wb = openpyxl.load_workbook(_xlsx(proj, "0.1"))
    extra = wb.copy_worksheet(wb["FI.01.01.01"])
    extra.title = "FI.01.01.09"
    extra["C2"] = "P"
    wb.save(_xlsx(proj, "0.1"))
    code, report = _import(proj, capsys)
    assert code == 3
    assert any(u["sheet"] == "FI.01.01.09" and u["cells"] == 1 for u in report["unmatched"])


def test_엑셀_칸이_비면_작업본_값을_둔다(proj, capsys):
    p = _md(proj)
    p.write_text(p.read_text(encoding="utf-8").replace(
        "| Test Case ID | Test Case 명 | 근거 |\n|---|---|---|\n| FI.01.01.01 | 전표 입력 | 시험 |",
        "| Test Case ID | Test Case 명 | 근거 | 상태 |\n|---|---|---|---|\n| FI.01.01.01 | 전표 입력 | 시험 | 진행 |",
    ).replace("| FI.01.01.02 | 전표 조회 | 시험 |", "| FI.01.01.02 | 전표 조회 | 시험 | |"), encoding="utf-8")
    _export(proj, capsys)
    _fill(_xlsx(proj, "0.1"), {"목록": {"D2": None}})
    code, report = _import(proj, capsys)
    assert code == 3
    assert report["kept"][0]["value"] == "진행"
    assert "| FI.01.01.01 | 전표 입력 | 시험 | 진행 |" in p.read_text(encoding="utf-8")


def test_수식_칸은_가져오지_않는다(proj, capsys):
    _export(proj, capsys)
    _fill(_xlsx(proj, "0.1"), {"목록": {"D2": "=A2"}})
    code, report = _import(proj, capsys)
    assert code == 3
    assert report["unmatched"][0]["reason"] == "수식 칸이라 가져오지 않았다"
    assert report["changes"] == []


# ---------------------------------------------------------------- 지도가 가져오지 않는 칸은 값 없이 수만 알린다

def test_비우기_칸과_행_금지_표의_값은_가져오지_않고_수만_알린다(proj, capsys):
    _export(proj, capsys)
    _fill(_xlsx(proj, "0.1"), {"목록": {"O2": "홍길동"}, "사람": {"A2": "10001", "B2": "김사원", "A3": "10002"}})
    code, report = _import(proj, capsys)
    assert code == 3
    out = json.dumps(report, ensure_ascii=False)
    assert "홍길동" not in out and "김사원" not in out and "10001" not in out  # 사람 정보는 결과에도 싣지 않는다
    nc = {(n["sheet"], n.get("range") or n.get("table")): n for n in report["not_carried"]}
    assert nc[("목록", "O2:O50")]["cells"] == 1
    assert nc[("사람", "사용자")]["rows"] == 2
    assert "김사원" not in _md(proj).read_text(encoding="utf-8")


def test_비우기에서_되가져오기로_옮긴_담당자_칸은_v0_2_에_남는다(proj, capsys):
    """단위테스트 담당자 이름 칸은 작업본에 둘 수 있다(2026-12-14 결정). 지도에서 `비우기` 를 빼고 `열`·`되가져오기` 로 옮긴 모양."""
    m = proj / "templates" / "forms" / "시험목록.yaml"
    data = yaml.safe_load(m.read_text(encoding="utf-8"))
    t = data["시트"][0]["표"][0]
    t["열"]["KU"] = "O"
    t["되가져오기"]["열"].append("KU")
    data["시트"][0].pop("비우기")
    m.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    _export(proj, capsys)
    _fill(_xlsx(proj, "0.1"), {"목록": {"O2": "김KU"}})
    code, report = _import(proj, capsys)
    assert code == 0 and report["not_carried"] == []
    assert [(c["column"], c["new"]) for c in report["changes"]] == [("KU", "김KU")]
    _bump(proj, "0.2")
    _export(proj, capsys)
    assert openpyxl.load_workbook(_xlsx(proj, "0.2"))["목록"]["O2"].value == "김KU"
    assert export_drift.compare(proj, ["docs/unittest/시험목록_v0.2.xlsx"])["status"] == "same"


# ---------------------------------------------------------------- 읽지 못함은 검사 불능(2)

def test_지도에_되가져오기가_없으면_가져오지_않고_빈칸이_될_값만_알린다(proj, capsys):
    _export(proj, capsys)
    m = proj / "templates" / "forms" / "시험목록.yaml"
    data = yaml.safe_load(m.read_text(encoding="utf-8"))
    for s in data["시트"]:
        for t in s.get("표") or []:
            t.pop("되가져오기", None)
    m.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    _fill(_xlsx(proj, "0.1"), {"목록": {"D2": "완료"}, "사람": {"A2": "10001"}})
    before = _md(proj).read_text(encoding="utf-8")
    code, report = _import(proj, capsys)
    assert code == 3 and report["status"] == "warning" and report["written"] is False
    assert report["changes"] == [] and "되가져오기" in report["unchecked"][0]["reason"]
    assert report["not_carried"][0]["rows"] == 1
    assert _md(proj).read_text(encoding="utf-8") == before


def test_엑셀을_읽지_못하면_검사_불능(proj, capsys):
    _xlsx(proj, "0.1").write_bytes(b"not a zip")
    code, report = _import(proj, capsys)
    assert code == 2 and "읽지 못했다" in report["problems"][0]["reason"]


def test_작업본_표에_키_열이_없으면_unchecked(proj, capsys):
    _export(proj, capsys)
    _fill(_xlsx(proj, "0.1"), CUSTOMER)
    p = _md(proj)
    p.write_text(p.read_text(encoding="utf-8").replace("| 순서 | 수행업무 |", "| 수행업무 | 순서 |").replace(
        "| 01 | 화면 진입 |", "| 화면 진입 | 01 |").replace("| 02 | 저장 |", "| 저장 | 02 |"), encoding="utf-8")
    code, report = _import(proj, capsys)
    assert code == 0  # 열 순서가 달라도 이름으로 찾는다
    p.write_text(p.read_text(encoding="utf-8").replace("| 수행업무 | 순서 | Test 결과 |", "| 수행업무 | 차례 | Test 결과 |"), encoding="utf-8")
    _fill(_xlsx(proj, "0.1"), {"FI.01.01.01": {"C2": "PP"}})
    code, report = _import(proj, capsys)
    assert code == 3
    assert report["unchecked"][0]["sheet"] == "FI.01.01.01" and "키 열 순서" in report["unchecked"][0]["reason"]


# ---------------------------------------------------------------- 지도 검증

@pytest.mark.parametrize("spec, msg", [
    ("[A]", "사전이어야"),
    ({"키": ["없는 열"], "열": ["상태"]}, "`열` 에 없다"),
    ({"키": ["Test Case ID"]}, "`되가져오기.열` 는 열 이름 목록"),
    ({"키": ["Test Case ID"], "열": ["Test Case ID"]}, "키와 열에 함께"),
    ({"키": ["Test Case ID"], "열": ["상태"], "기타": 1}, "모르는 키"),
])
def test_되가져오기_지도_오류(spec, msg):
    t = {"이름": "목록", "시작_행": 2, "열": {"Test Case ID": "A", "상태": "D"}, "되가져오기": spec}
    probs = map_problems({"시트": [{"이름": "목록", "표": [t]}]})
    assert any(msg in m for _, m in probs), probs


def test_행_금지_표에는_되가져오기를_둘_수_없다():
    t = {"이름": "사용자", "시작_행": 2, "열": {"이름": "B", "부서": "C"}, "행_금지": "사람 정보",
         "되가져오기": {"키": ["이름"], "열": ["부서"]}}
    probs = map_problems({"시트": [{"이름": "사람", "표": [t]}]})
    assert any("`행_금지` 표는 `되가져오기`" in m for _, m in probs), probs


def test_고객_칸이_비우기와_겹치면_지도_오류다():
    data = yaml.safe_load(MAP)
    data["시트"][0]["비우기"] = ["C2:D50"]
    probs = map_problems(data)
    assert any("겹친다" in m for _, m in probs), probs


@pytest.mark.parametrize("value, text", [
    (dt.datetime(2026, 12, 20), "2026-12-20"),
    (dt.datetime(2026, 12, 20, 9, 30), "2026-12-20 09:30"),
    (dt.date(2026, 1, 2), "2026-01-02"),
    (dt.time(9, 5), "09:05"),
    (3.0, "3"),
    (1.5, "1.5"),
    (True, "TRUE"),
    ("  a\r\nb ", "a\nb"),
    (None, ""),
])
def test_칸_값은_산출이_다시_쓰는_모양으로_적는다(value, text):
    assert import_xlsx.cell_text(value) == text


def test_작업본의_다른_칸과_줄은_글자_그대로_둔다(proj, capsys):
    """`\\|` 가 든 칸이 풀려 표가 깨지거나, 고치지 않은 줄의 모양이 바뀌면 안 된다(실제 CTS 작업본 시험에서 난 일)."""
    p = _md(proj)
    p.write_text(p.read_text(encoding="utf-8").replace("| FI.01.01.01 | 전표 입력 | 시험 |", "| FI.01.01.01 | 전표 입력 | 운송 안 됨 \\| 시스템별 |")
                 .replace("| FI.01.01.02 | 전표 조회 | 시험 |", "| FI.01.01.02 | 전표 조회 | A \\| B |"), encoding="utf-8")
    _export(proj, capsys)
    _fill(_xlsx(proj, "0.1"), {"목록": {"D2": "완료"}})
    before = p.read_text(encoding="utf-8").splitlines()
    code, _ = _import(proj, capsys)
    assert code == 0
    after = p.read_text(encoding="utf-8").splitlines()
    assert "| FI.01.01.01 | 전표 입력 | 운송 안 됨 \\| 시스템별 |  | 완료 |" in after
    assert "| FI.01.01.02 | 전표 조회 | A \\| B |  |  |" in after  # 고치지 않은 줄은 빈 칸만 덧붙는다
    assert "|---|---|---|---|---|" in after  # 구분선 모양도 그대로
    assert [l for l in after if l not in before and not l.startswith("|")] == []
    body = export.parse_spec(p.read_text(encoding="utf-8"))["시험목록"]["목록"][1]["목록"]
    header, rows, bad = export._parse_table(body, "x")
    assert bad == [] and rows[0][2] == "운송 안 됨 | 시스템별"
