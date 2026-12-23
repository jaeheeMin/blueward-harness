"""2026-12-02 사용자 지적: 산출물 화면의 고객 양식 xlsx 미리보기가 엑셀처럼 안 보였다.

- 병합된 칸의 글(개발사양서 Title 시트의 문서개요 등)이 한 열에 갇혀 낱말마다 줄이 바뀌었다 → 병합을 colspan·rowspan 으로.
- 표가 카드 폭의 60% 만 쓰고 짧은 이름(Project Name)도 줄이 바뀌었다 → 시트의 열 너비 비율로 카드 폭을 채운다.
- 위에 빈 회색 머리 줄, 아래에 빈 줄이 길게 붙었다 → 앞뒤 빈 행·열을 잘라 낸다.

단위 시험은 openpyxl 로 만든 작은 xlsx 를 docfiles.read_xlsx 로 읽는다. 실측은 데모 콘솔(헤드리스 브라우저)에
같은 꼴의 xlsx 를 넣고 산출물 화면 표를 잰다. 브라우저가 없으면 '검사 못 함' 으로 건너뛴다(CI 에서는 실패).
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from openpyxl import Workbook
from openpyxl.styles import Font

ROOT = Path(__file__).resolve().parents[2]
CONSOLE = ROOT / "plugins" / "harness" / "console"
STATIC = CONSOLE / "static"
NODE = shutil.which("node")
sys.path.insert(0, str(CONSOLE))

import docfiles  # noqa: E402

LONG = "사용자 요구 사항에 따른 추가 개발 사항의 기능적 개발 요청 내역 작성 및 개발 이후 개발에 따른 기술적 내역을 기술함"


def title_like(path: Path) -> Path:
    """개발사양서 Title 시트 꼴: A 열은 좁은 여백, 1행은 빈 줄, 값은 B2 부터. 병합 · 열 너비 · 굵은 글씨 · 서식만 있는 빈 꼬리."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Title"
    for col, w in zip("ABCDEFGH", (1.5, 12.125, 20.625, 18.125, 19.5, 18.625, 13.125, 13.5)):
        ws.column_dimensions[col].width = w
    ws["A2"] = " "  # 빈칸 한 글자는 값이 아니다
    ws["B2"] = "개발사양서(Functional Spec.)"
    ws.merge_cells("B2:H2")
    ws["B2"].font = Font(bold=True)
    ws["B4"] = "문서개요"
    ws["C4"] = LONG
    ws.merge_cells("C4:H4")
    ws["B6"] = "Project Identification"
    ws.merge_cells("B6:H6")
    ws["B7"], ws["D7"], ws["F7"] = "Project Name", "Consultant", "Process Innovator(Customer)"
    for rng in ("B7:C7", "D7:E7", "F7:H7"):
        ws.merge_cells(rng)
    ws["B8"] = "다온유통 S4HANA Public Cloud 도입"
    ws.merge_cells("B8:C8")
    ws["B11"], ws["C11"], ws["D11"] = "Version", "Date", "Description"
    ws["B12"], ws["C12"], ws["D12"] = "0.1", "2026-12-01", "최초 작성"
    ws.merge_cells("D12:H12")
    ws.merge_cells("D13:H13")  # 값이 없는 병합(빈 변경 이력 줄)은 범위를 늘리지 않는다
    for r in range(13, 60):  # 서식만 있는 빈 꼬리(원래 미리보기가 빈 줄을 길게 그렸다)
        ws.cell(row=r, column=2).font = Font(bold=True)
        ws.cell(row=r, column=30).font = Font(bold=True)
    wb.save(path)
    return path


def read_one(path: Path) -> dict:
    return docfiles.read_xlsx(str(path))["sheets"][0]


# ---------------------------------------------------------------- 단위: 서버가 읽는 시트 모양

def test_merges_become_spans_relative_to_trimmed_grid(tmp_path):
    sh = read_one(title_like(tmp_path / "t.xlsx"))
    # 1행(빈 줄)과 A 열(좁은 여백)은 잘려 B2 가 (0, 0) 이다
    assert sh["rows"][0] == ["개발사양서(Functional Spec.)"]
    assert sh["rows"][2] == ["문서개요", LONG]
    merges = {tuple(m) for m in sh["merges"]}
    assert (0, 0, 1, 7) in merges          # B2:H2
    assert (2, 1, 1, 6) in merges          # C4:H4 — 문서개요 글이 여섯 열을 쓴다
    assert {(5, 0, 1, 2), (5, 2, 1, 2), (5, 4, 1, 3)} <= merges  # B7:C7 · D7:E7 · F7:H7
    assert (10, 2, 1, 5) in merges         # D12:H12
    assert not any(m[0] == 11 for m in merges)  # 값 없는 D13:H13 은 내지 않는다
    assert [0, 0] in sh["bold"]


def test_rowspan_merges_and_clipping(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws["A1"], ws["B1"] = "구분", "내용"
    ws["A2"] = "세로 병합"
    ws.merge_cells("A2:A4")
    ws["B2"], ws["B3"], ws["B4"] = "하나", "둘", "셋"
    ws["C5"] = "끝"
    ws.merge_cells("C5:AZ5")  # 40열 상한 밖까지 가는 병합은 상한에서 자른다
    wb.save(tmp_path / "r.xlsx")
    sh = read_one(tmp_path / "r.xlsx")
    merges = {tuple(m) for m in sh["merges"]}
    assert (1, 0, 3, 1) in merges
    assert (4, 2, 1, docfiles.MAX_COLS - 2) in merges
    assert len(sh["widths"]) == docfiles.MAX_COLS and sh["truncated"] is False  # 상한 밖에 값은 없다


def test_widths_follow_column_dimensions_and_default(tmp_path):
    sh = read_one(title_like(tmp_path / "t.xlsx"))
    assert sh["widths"] == [12.12, 20.62, 18.12, 19.5, 18.62, 13.12, 13.5]  # B..H, A 열(1.5)은 잘렸다
    wb = Workbook()
    ws = wb.active
    ws["A1"], ws["C1"] = "a", "c"
    ws.column_dimensions["B"].width = 40
    wb.save(tmp_path / "w.xlsx")
    w = read_one(tmp_path / "w.xlsx")["widths"]
    assert len(w) == 3 and w[1] == 40 and w[0] == w[2] and 8 <= w[0] <= 9  # 너비를 안 준 열은 엑셀 기본(약 8.43)


def test_trailing_and_leading_empty_rows_and_columns_are_trimmed(tmp_path):
    sh = read_one(title_like(tmp_path / "t.xlsx"))
    assert len(sh["rows"]) == 11  # B2..B12, 서식만 있는 13~59행은 없다
    assert sh["rows"][-1] == ["0.1", "2026-12-01", "최초 작성"]
    assert sh["rows"][0][0].strip() and all(len(r) <= len(sh["widths"]) for r in sh["rows"])
    assert len(sh["widths"]) == 7  # 서식만 있는 AD 열(30번째)은 범위를 늘리지 않는다
    assert sh["rows"][1] == [] and sh["rows"][3] == []  # 사이의 빈 줄은 자리를 지킨다


def test_empty_sheet_and_value_beyond_column_cap(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws["B3"].font = Font(bold=True)  # 서식만
    ws2 = wb.create_sheet("넓음")
    ws2["A1"] = "첫"
    ws2.cell(row=1, column=docfiles.MAX_COLS + 5, value="상한 밖")
    wb.save(tmp_path / "e.xlsx")
    a, b = docfiles.read_xlsx(str(tmp_path / "e.xlsx"))["sheets"]
    assert a["rows"] == [] and a["merges"] == [] and a["truncated"] is False
    assert b["rows"] == [["첫"]] and b["truncated"] is True


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_form_cells_skip_cells_covered_by_a_merge():
    sheet = {"name": "s", "rows": [["이름", "", "값"], ["가", "", "1"], ["나", "", ""]], "merges": [[0, 0, 1, 2], [1, 0, 1, 2], [2, 0, 1, 2]]}
    run = subprocess.run([NODE, "-e", """
const L = require(process.argv[1] + '/flow-logic.js');
process.stdout.write(JSON.stringify(L.formCells({ kind: 'table', sheets: [JSON.parse(process.argv[2])] })));
""", str(STATIC), json.dumps(sheet, ensure_ascii=False)], capture_output=True, text=True, encoding="utf-8")
    assert run.returncode == 0, run.stderr
    got = json.loads(run.stdout)
    assert got["total"] == 4 and got["empty"] == 1 and got["blankNames"] == ["값"]


# ---------------------------------------------------------------- 실측: 데모 콘솔 산출물 화면

def _ci() -> bool:
    return os.environ.get("CI", "").lower() not in ("", "0", "false", "no")


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_demo_docs_preview_fills_card_and_keeps_merged_text_whole(tmp_path_factory):
    from checker.tests.console_mockup.cdp import Browser, find_browser
    from checker.tests.console_mockup.fake_console.demo import api_call, start_demo

    exe = find_browser()
    if not exe:
        msg = "검사 못 함: 헤드리스 브라우저가 없어 xlsx 미리보기 실측을 건너뜀(통과 아님)"
        if _ci():
            pytest.fail(msg)
        pytest.skip(msg)
    state = tmp_path_factory.mktemp("xlsxdemo")
    port = _free_port()
    url, stop = start_demo(port, state)
    try:
        target = next(state.rglob("BW_Backlog List_v0.1.xlsx"))
        title_like(target)  # 데모 세션이 만든 양식 파일 자리에 Title 시트 꼴 파일을 둔다(미리보기는 열 때 디스크에서 읽는다)
        base = f"http://127.0.0.1:{port}"
        status, _, resp = api_call(port, "GET", url.split(base, 1)[1])
        assert status == 302
        cookie = resp.getheader("Set-Cookie").split(";")[0].split("=", 1)[1]
        with Browser(exe) as br:
            br.set_cookie("harness_console", cookie, base)
            br.set_viewport(1440, 1000)
            br.goto(base + "/")
            br.evaluate("localStorage.setItem('bh-theme','post');localStorage.setItem('bh-mode','light');localStorage.setItem('bh-side','0')")
            br.goto(base + "/docs")
            got = None
            for _ in range(40):
                time.sleep(0.25)
                got = br.evaluate("""(function(){
                  var t=document.querySelector('.dsheet table.sheet'), w=t&&t.closest('.sheet-wrap');
                  if(!t||!t.rows.length) return null;
                  var tw=t.getBoundingClientRect().width, cols=[].map.call(t.querySelectorAll('col'),function(c){return parseFloat(c.style.width);});
                  var lh=parseFloat(getComputedStyle(t.rows[0].cells[0]).lineHeight);
                  var cells=[].concat.apply([],[].map.call(t.rows,function(tr){return [].slice.call(tr.cells);}));
                  var merged=cells.filter(function(c){return c.colSpan>1 && c.textContent.trim();}).map(function(c){
                    var start=0, tr=c.parentNode; // 열 위치: 앞 칸 colspan 합(이 표의 병합은 한 줄짜리)
                    for(var i=0;i<c.cellIndex;i++) start+=tr.cells[i].colSpan;
                    var pct=0; for(var k=start;k<start+c.colSpan;k++) pct+=cols[k]||0;
                    var r=c.getBoundingClientRect(), cs=getComputedStyle(c);
                    return {text:c.textContent.trim().slice(0,20), w:r.width, span:tw*pct/100,
                      lines:Math.round((r.height-parseFloat(cs.paddingTop)-parseFloat(cs.paddingBottom))/lh)};});
                  var label=cells.filter(function(c){return /^(Project Name|Project Identification)$/.test(c.textContent.trim());}).map(function(c){
                    var cs=getComputedStyle(c); return Math.round((c.getBoundingClientRect().height-parseFloat(cs.paddingTop)-parseFloat(cs.paddingBottom))/lh);});
                  return {tw:tw, ww:w.getBoundingClientRect().width, scroll:w.scrollWidth-w.clientWidth, nrows:t.rows.length, ncols:cols.length,
                    first:t.rows[0].textContent.trim(), lastGap:t.rows[t.rows.length-1].className, merged:merged, label:label};
                })()""")
                if got and got["ncols"]:
                    break
        assert got and got["ncols"] == 7, f"산출물 화면에 새 미리보기 표가 없음: {got}"
        assert got["tw"] >= 0.9 * got["ww"], f"표가 카드 폭을 다 안 씀: {got['tw']} / {got['ww']}"
        assert got["scroll"] <= 1, "카드보다 좁은 원래 폭인데 가로로 밀림"
        assert got["first"] == "개발사양서(Functional Spec.)", "위에 빈 머리 줄이 남음"
        assert got["nrows"] == 11 and got["lastGap"] != "sheet-gap", "아래에 빈 줄이 남음"
        assert got["merged"], "병합 칸이 colspan 으로 안 그려짐"
        for m in got["merged"]:
            assert m["w"] >= m["span"] - 2, f"병합 글 칸이 병합 폭보다 좁음: {m}"
        long_cell = next(m for m in got["merged"] if m["text"].startswith("사용자 요구"))
        assert long_cell["lines"] <= 2, f"문서개요 글이 낱말마다 줄이 바뀜: {long_cell}"
        assert got["label"] and max(got["label"]) == 1, f"짧은 이름이 줄바꿈됨: {got['label']}"
    finally:
        stop()
