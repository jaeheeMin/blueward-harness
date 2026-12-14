"""매뉴얼 pptx 넘침(#1124): 모든 글 칸·목차 넘침 추정, 번호 동그라미 여백, 앱으로 그려 재기, PR 의 레이아웃 검사 불능 표시.

Keynote·PowerPoint 를 실제로 부르는 시험은 없다 — 앱 호출은 가짜(run)로 바꾸고, 판정·탐침·그림 재기는 앱 없이 본다.
Windows(PowerPoint COM) 경로는 이 시험으로만 확인했다(실물 확인 못 함).
"""
from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image
from pptx import Presentation
from pptx.oxml.ns import qn
from pptx.util import Emu

from checker import pptx_render
from checker.tests.test_export_pptx import SPEC, _out, _run, _shape, proj  # noqa: F401  (proj 는 fixture)

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from check_changed import main_entry  # noqa: E402
from render_report import render  # noqa: E402

LONG = "아주 긴 기능 설명 문장이다. " * 40


def _est(rep: dict) -> list[dict]:
    return [w for w in rep["warnings"] if w["type"] == "est-overflow"]


# ---------------------------------------------------------------- 2. 모든 글 칸 넘침 추정

def test_보통_매뉴얼은_넘침_추정_경고가_없다(proj, capsys):
    code, rep = _run(proj, capsys)
    assert code == 3 and _est(rep) == []


def test_긴_기능_설명은_넘침_추정으로_경고한다(proj, capsys):
    code, rep = _run(proj, capsys, SPEC.replace("첫째 화면 설명입니다.", LONG))
    assert code == 3
    hits = [w for w in _est(rep) if w["item"] == "기능 설명"]
    assert hits and hits[0]["sheet"] == "본문 · 첫째 화면" and "추정" in hits[0]["reason"]


@pytest.mark.parametrize("item,old", [("업무명", "| 업무명 | 계획 관리 |\n| 화면 제목 | 첫째 제목 |"),
                                      ("화면 제목", "| 화면 제목 | 첫째 제목 |")])
def test_업무명_화면_제목도_넘침_추정을_한다(proj, capsys, item, old):
    long = "긴 글자 " * 40
    new = old.replace("계획 관리", long) if item == "업무명" else old.replace("첫째 제목", long)
    code, rep = _run(proj, capsys, SPEC.replace(old, new))
    assert code == 3 and any(w["item"] == item for w in _est(rep)), rep["warnings"]


def test_넘침_추정이_있으면_사람_확인만_남았다고_하지_않는다(proj, capsys):
    code, rep = _run(proj, capsys, SPEC.replace("첫째 화면 설명입니다.", LONG))
    assert code == 3 and not rep["next"].startswith("다음: 산출은 됐다.")
    assert "est-overflow" in rep["next"]


# ---------------------------------------------------------------- 3. 목차

def _many_screens(n: int, title: str) -> str:
    head, _, _ = SPEC.partition("### 시험매뉴얼 · 본문 · 첫째 화면")
    body = ""
    for i in range(1, n + 1):
        body += (f"### 시험매뉴얼 · 본문 · 화면{i:02d}\n\n| 항목 | 값 |\n|---|---|\n| 업무명 | 계획 관리 |\n"
                 f"| 화면 제목 | {title.format(i=i)} |\n| 기능 설명 | 설명. |\n\n#### 그림\n\ndocs/img/a.png\n\n"
                 "#### 번호 설명\n\n1. 하나\n\n")
    return head + body


def test_목차가_칸_아래로_넘치면_몇_번부터인지_경고한다(proj, capsys):
    code, rep = _run(proj, capsys, _many_screens(15, "화면{i}"))
    assert code == 3
    hits = [w for w in _est(rep) if w["sheet"] == "목차" and w["item"] == "목록.글"]
    assert hits and "번부터" in hits[0]["reason"], rep["warnings"]


def test_목차_제목이_한_줄을_넘으면_번호와_어긋난다고_경고한다(proj, capsys):
    code, rep = _run(proj, capsys, _many_screens(2, "아주 긴 화면 제목 {i} " + "가나다라마바사 " * 12))
    assert code == 3
    hits = [w for w in rep["warnings"] if w["type"] == "toc-wrap"]
    assert hits and hits[0]["sheet"] == "목차" and "1번" in hits[0]["reason"], rep["warnings"]


def test_목차_번호와_제목의_줄_높이가_다르면_어긋난다고_경고한다(proj, capsys):
    def bigger_numbers(prs):
        for r in _shape(prs.slides[1], "견본_목차번호")._element.iter(qn("a:rPr")):
            r.set("sz", "1800")

    from checker.tests.test_export_pptx import _edit_template
    _edit_template(proj, bigger_numbers)
    code, rep = _run(proj, capsys)
    assert any(w["type"] == "toc-misaligned" for w in rep["warnings"]), rep["warnings"]


def test_양식_파일은_바뀌지_않는다(proj, capsys):
    tpl = proj / "templates" / "시험.pptx"
    before = tpl.read_bytes()
    _run(proj, capsys, _many_screens(15, "화면{i}"))
    assert tpl.read_bytes() == before


# ---------------------------------------------------------------- 4. 번호 동그라미 여백

def test_번호_동그라미의_안쪽_여백은_0이다(proj, capsys):
    code, rep = _run(proj, capsys)
    prs = Presentation(str(_out(proj, rep)))
    badges = [s for s in prs.slides[2].shapes if s.has_text_frame and s.text_frame.text in ("1", "2")
              and s.left >= 7000000 and s.width < 400000]
    assert len(badges) == 2
    for b in badges:
        body = b._element.find(".//" + qn("a:bodyPr"))
        assert [body.get(k) for k in ("lIns", "tIns", "rIns", "bIns")] == ["0", "0", "0", "0"]
    tpl = Presentation(str(proj / "templates" / "시험.pptx"))  # 양식은 그대로
    assert _shape(tpl.slides[2], "견본_번호")._element.find(".//" + qn("a:bodyPr")).get("lIns") is None


# ---------------------------------------------------------------- 5. 그려 재기 — 판정

T = {"slide": 1, "id": 7, "text": "글", "box": (100 * 12700, 100 * 12700, 200 * 12700, 150 * 12700)}


def _pt(*v):
    return tuple(int(x * 12700) for x in v)


def test_판정_상자_안이면_경고_없음():
    assert pptx_render.judge([T], {(1, 7): {"bbox": _pt(101, 101, 199, 149), "outside": 0}}, (0, 0)) == []


def test_판정_아래로_넘치면_넘침과_길이():
    [f] = pptx_render.judge([T], {(1, 7): {"bbox": _pt(101, 101, 199, 180), "outside": 300}}, (0, 0))
    assert f["type"] == "render-overflow" and "아래 30pt" in f["reason"]


def test_판정_번진_점_몇_개는_넘침이_아니다():
    assert pptx_render.judge([T], {(1, 7): {"bbox": _pt(101, 101, 199, 180), "outside": 2}}, (0, 0)) == []


def test_판정_글이_안_그려지면_render_missing():
    [f] = pptx_render.judge([T], {(1, 7): {"bbox": None}}, (0, 0))
    assert f["type"] == "render-missing"


def test_판정_PowerPoint_테두리는_화소_수_없이_본다():
    [f] = pptx_render.judge([T], {(1, 7): {"bbox": _pt(100, 90, 200, 150)}}, (0, 0))
    assert "위 10pt" in f["reason"]


# ---------------------------------------------------------------- 5. 탐침·그림 재기

def _deck(tmp_path: Path) -> Path:
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(9144000), Emu(5143500)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    a = s.shapes.add_textbox(Emu(914400), Emu(914400), Emu(1828800), Emu(457200))
    a.text_frame.text = "가나다"
    b = s.shapes.add_shape(9, Emu(4000000), Emu(914400), Emu(278674), Emu(261257))  # 9 = 타원
    b.text_frame.text = "1"
    b.line.width = Emu(25400)
    s.shapes.add_picture(io.BytesIO(_png()), Emu(0), Emu(3000000), Emu(500000), Emu(500000))
    p = tmp_path / "d.pptx"
    prs.save(str(p))
    return p


def _png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (10, 10), (255, 0, 0)).save(buf, "PNG")
    return buf.getvalue()


def test_탐침은_그림을_빼고_상자마다_다른_색을_칠하고_선_굵기는_둔다(tmp_path):
    data = _deck(tmp_path).read_bytes()
    tgts, skipped = pptx_render.targets(Presentation(io.BytesIO(data)))
    assert [t["text"] for t in tgts] == ["가나다", "1"] and skipped == []
    probe, mapping = pptx_render.make_probe(data, tgts)
    prs = Presentation(io.BytesIO(probe))
    s = prs.slides[0]
    assert not [x for x in s.shapes if x._element.tag == qn("p:pic")]
    assert s._element.get("showMasterSp") == "0"
    colors = set()
    for x in s.shapes:
        for f in x._element.iter(qn("a:rPr")):
            colors.add(f.find(qn("a:solidFill")).find(qn("a:srgbClr")).get("val"))
    assert len(colors) == 2
    oval = [x for x in s.shapes if x.text_frame.text == "1"][0]
    ln = oval._element.find(qn("p:spPr")).find(qn("a:ln"))
    assert ln.get("w") == "25400" and ln.find(qn("a:solidFill")) is not None  # 선은 흰색으로, 굵기는 그대로
    assert mapping[:-1] == [{"slide": 1, "colors": {tgts[0]["id"]: 0, tgts[1]["id"]: 3}, "n": 8}]  # 이웃 상자는 먼 색
    assert len(mapping[-1]["calibration"]) == 8 and len(prs.slides) == 2  # 끝은 색 보정 쪽
    assert Presentation(io.BytesIO(data)).slides[0].shapes[2]._element.tag == qn("p:pic")  # 원본은 그대로


def test_상자가_많으면_쪽을_복제해_나눠_칠한다(tmp_path):
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    for i in range(pptx_render.HUES_PER_PASS * 3 + 3):
        s.shapes.add_textbox(Emu(10000 * i), Emu(10000), Emu(100000), Emu(100000)).text_frame.text = f"t{i}"
    buf = io.BytesIO()
    prs.save(buf)
    tgts, _ = pptx_render.targets(Presentation(io.BytesIO(buf.getvalue())))
    probe, mapping = pptx_render.make_probe(buf.getvalue(), tgts)
    pages = mapping[:-1]
    assert [m["slide"] for m in pages] == [1, 1, 1, 1] and [len(m["colors"]) for m in pages] == [8, 8, 8, 3]
    assert len(Presentation(io.BytesIO(probe)).slides) == 5
    assert all(len(set(m["colors"].values())) == len(m["colors"]) for m in pages)  # 한 번 그릴 때 색이 겹치지 않는다


def test_그림에서_색별로_상자_밖_화소를_센다(tmp_path):
    size = (9144000, 5143500)  # 720x405 pt → 그림 720x405 이면 1px = 1pt
    tgts = [{"slide": 1, "id": 5, "text": "a", "box": _pt(100, 100, 200, 120)},
            {"slide": 1, "id": 6, "text": "b", "box": _pt(300, 100, 400, 120)},
            {"slide": 1, "id": 8, "text": "c", "box": _pt(500, 100, 600, 120)}]
    mapping = [{"slide": 1, "colors": {5: 0, 6: 3, 8: 6}, "n": 8}]
    im = Image.new("RGB", (720, 405), (255, 255, 255))
    c0, c1 = pptx_render._hue_rgb(0), pptx_render._hue_rgb(3)
    for x in range(110, 190):
        for y in range(105, 160):  # 0번 색: 아래로 넘친다
            im.putpixel((x, y), c0)
        for y in range(105, 115):  # 1번 색: 상자 안
            im.putpixel((x + 200, y), tuple(int(v * 0.6 + 255 * 0.4) for v in c1))  # 흰 바탕과 섞인 가장자리도 같은 색으로 센다
    im.putpixel((150, 300), (40, 40, 40))  # 회색 점은 세지 않는다
    png = tmp_path / "s.png"
    im.save(png)
    m = pptx_render.measure_images([png], mapping, tgts, size)
    assert m[(1, 5)]["outside"] > 1000 and m[(1, 5)]["bbox"][3] >= 159 * 12700
    assert m[(1, 6)]["outside"] == 0
    assert m[(1, 8)] == {"bbox": None}  # 2번 색은 그려지지 않았다
    found = pptx_render.judge(tgts, m, size)
    assert [(f["id"], f["type"]) for f in found] == [(5, "render-overflow"), (8, "render-missing")]


def test_그린_쪽_수가_다르면_검사_불능(tmp_path):
    with pytest.raises(pptx_render.CannotCheck):
        pptx_render.measure_images([], [{"slide": 1, "colors": {1: 0}, "n": 1}], [], (1, 1))


# ---------------------------------------------------------------- 5. 앱 부르기(가짜)

def _fake_keynote(rc=0, stays=0):
    """osascript·pgrep 가짜. stays: Keynote 가 스크립트 뒤에도 남아 있는 pgrep 횟수."""
    calls = []
    state = {"left": stays, "ran": False}

    def fake(cmd, **kw):
        calls.append(cmd)
        if cmd[0] == "pgrep":
            if not state["ran"]:
                return subprocess.CompletedProcess(cmd, 1, "", "")  # 처음에는 꺼져 있었다
            alive = state["left"] > 0
            state["left"] -= 1
            return subprocess.CompletedProcess(cmd, 0 if alive else 1, "", "")
        if cmd[:2] == ["osascript", "-"]:
            assert "export" in kw["input"] and "close d saving no" in kw["input"]
            state["ran"] = True
            return subprocess.CompletedProcess(cmd, rc, "", "" if rc == 0 else "AppleEvent 시간이 초과되었습니다")
        return subprocess.CompletedProcess(cmd, 0, "", "")  # quit

    return fake, calls


needs_keynote = pytest.mark.skipif(not Path("/Applications/Keynote.app").exists(), reason="Keynote 가 있는 Mac 에서만")


@needs_keynote
def test_Keynote_가_실패하면_검사_불능이고_통과가_아니다(tmp_path):
    fake, _ = _fake_keynote(rc=1)
    code, rep = pptx_render.check(_deck(tmp_path), run=fake, platform="darwin")
    assert code == 2 and rep["status"] == "cannot_check" and "통과 아님" in rep["message"]


@needs_keynote
def test_스크립트_뒤에_Keynote_가_남으면_다시_종료한다(tmp_path):
    fake, calls = _fake_keynote(rc=1, stays=2)
    with pytest.raises(pptx_render.CannotCheck):
        pptx_render.render_keynote(tmp_path / "p.pptx", tmp_path / "o", run=fake, sleep=lambda s: None)
    assert ["osascript", "-e", 'tell application "Keynote" to quit'] in calls


@needs_keynote
def test_Keynote_를_끝내_못_닫으면_검사_불능(tmp_path):
    fake, _ = _fake_keynote(rc=0, stays=10**6)
    with pytest.raises(pptx_render.CannotCheck, match="종료하지 못했다"):
        pptx_render.render_keynote(tmp_path / "p.pptx", tmp_path / "o", run=fake, sleep=lambda s: None)


def test_Keynote_가_없으면_검사_불능(tmp_path, monkeypatch):
    monkeypatch.setattr(pptx_render.shutil, "which", lambda n: None)
    with pytest.raises(pptx_render.CannotCheck, match="Keynote 가 없다"):
        pptx_render.render_keynote(tmp_path / "p.pptx", tmp_path / "o", run=lambda *a, **k: None)


def test_Keynote_스크립트는_열기_내보내기_닫기만_한다():
    words = set(pptx_render.KEYNOTE_SCRIPT.replace("(", " ").replace(")", " ").split())
    assert {"open", "export", "close"} <= words
    assert not words & {"save", "delete", "make", "set", "duplicate", "move"} - {"set"}  # set 은 변수에만 쓴다
    assert "saving no" in pptx_render.KEYNOTE_SCRIPT


def _fake_powerpoint(rows, rc=0):
    seen = {}

    def fake(cmd, **kw):
        seen["cmd"] = cmd
        out = Path(cmd[-1])
        script = Path(cmd[cmd.index("-File") + 1]).read_text(encoding="utf-8-sig")
        seen["script"] = script
        if rc == 0:
            out.write_text(json.dumps(rows), encoding="utf-8")
        return subprocess.CompletedProcess(cmd, rc, "", "" if rc == 0 else "PowerPoint.Application 을 만들지 못했다")

    return fake, seen


def test_PowerPoint_COM_결과로_넘침을_판정한다(tmp_path, monkeypatch):
    deck = _deck(tmp_path)
    tgts, _ = pptx_render.targets(Presentation(str(deck)))
    a = tgts[0]
    l, t = a["box"][0] / 12700, a["box"][1] / 12700
    rows = [{"slide": 1, "id": a["id"], "left": l + 2, "top": t + 2, "width": 50, "height": 80}]  # 상자 높이 36pt 보다 크다
    fake, seen = _fake_powerpoint(rows)
    monkeypatch.setattr(pptx_render.shutil, "which", lambda n: "C:/powershell.exe" if n == "powershell" else None)
    code, rep = pptx_render.check(deck, run=fake, platform="win32")
    assert code == 3 and rep["app"] == "powerpoint"
    [f] = rep["findings"]
    assert f["id"] == a["id"] and f["type"] == "render-overflow" and "아래" in f["reason"]
    s = seen["script"]
    assert "Presentations.Open($Path, -1, 0, 0)" in s and "BoundHeight" in s and "$pres.Close()" in s and "$app.Quit()" in s


def test_PowerPoint_가_없거나_실패하면_검사_불능(tmp_path, monkeypatch):
    fake, _ = _fake_powerpoint([], rc=1)
    monkeypatch.setattr(pptx_render.shutil, "which", lambda n: "C:/powershell.exe" if n == "powershell" else None)
    code, rep = pptx_render.check(_deck(tmp_path), run=fake, platform="win32")
    assert code == 2 and rep["status"] == "cannot_check" and "통과 아님" in rep["message"]
    monkeypatch.setattr(pptx_render.shutil, "which", lambda n: None)
    code, rep = pptx_render.check(_deck(tmp_path), run=fake, platform="win32")
    assert code == 2 and "PowerShell" in rep["message"]


def test_그릴_앱이_없는_운영체제는_검사_불능(tmp_path):
    code, rep = pptx_render.check(_deck(tmp_path), platform="linux")
    assert code == 2 and rep["status"] == "cannot_check"


def test_못_읽는_파일은_검사_불능(tmp_path):
    p = tmp_path / "x.pptx"
    p.write_bytes(b"not a zip")
    code, rep = pptx_render.check(p, platform="darwin")
    assert code == 2 and rep["status"] == "cannot_check"


def test_엔진_모듈_목록에_있다():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugins" / "harness" / "hooks"))
    import run_engine

    assert "pptx_render" in run_engine.MODULES


# ---------------------------------------------------------------- 1. PR 결과: 레이아웃 검사 불능

def test_PR_검사는_pptx_레이아웃을_검사_불능으로_따로_알린다(tmp_path, monkeypatch, capsys):
    root = tmp_path
    (root / "rules").mkdir()
    (root / "templates").mkdir()
    (root / "rules" / "manual-output.yaml").write_text(
        '관할: "docs/manual/**/*.pptx"\n규칙:\n  - 종류: filename\n    패턴: \'^.+_v\\d+\\.\\d+\\.pptx$\'\n', encoding="utf-8")
    out = root / "docs" / "manual" / "Sales" / "사용자매뉴얼_Sales_1.조회_v0.1.pptx"
    out.parent.mkdir(parents=True)
    out.write_bytes(_deck(tmp_path).read_bytes())
    rel = out.relative_to(root).as_posix()
    (root / "changed.txt").write_text(rel + "\n", encoding="utf-8")
    monkeypatch.chdir(root)
    code = main_entry(["changed.txt"])
    report = json.loads(capsys.readouterr().out)
    assert code == 0  # 파일 이름은 통과, 레이아웃은 막지 않는다(검사 불능으로 알린다)
    assert report["layout_unchecked"]["files"] == [rel]
    text = render(report, code)
    assert "레이아웃 검사 불능" in text and "통과도 위반도 아닙니다" in text
    assert "모두 템플릿을 따릅니다." not in text  # 파일 이름만 본 것을 통과로 뭉개지 않는다


def test_pptx_가_없으면_레이아웃_절도_없다():
    text = render({"summary": {"scoped": 1, "passed": 1, "violations": 0, "out_of_scope": 0}, "files": []}, 0)
    assert "레이아웃" not in text and "모두 템플릿을 따릅니다." in text


def test_색_관리로_밀린_색도_보정_쪽에서_배워_가른다(tmp_path):
    """Keynote 는 초록(0,255,64)을 (117,251,97)처럼 20° 넘게 밀어 그린다. 보정 쪽에서 실제 색을 배워야 놓치지 않는다."""
    size = (9144000, 5143500)

    def shifted(k: int) -> tuple[int, int, int]:  # 색 번호 k 가 그려진 색: 색상 +15(약 21°), 채도 0.6
        hsv = Image.new("HSV", (1, 1), (int(k * 32 + 15) % 256, 150, 250))
        return hsv.convert("RGB").getpixel((0, 0))

    cal_boxes = [_pt(50, 10 + 45 * k, 650, 50 + 45 * k) for k in range(8)]
    cal = Image.new("RGB", (720, 405), (255, 255, 255))
    for k, (l, t, r, b) in enumerate(cal_boxes):
        for x in range(int(l / 12700) + 5, int(r / 12700) - 5):
            for y in range(int(t / 12700) + 5, int(b / 12700) - 5):
                cal.putpixel((x, y), shifted(k))
    page = Image.new("RGB", (720, 405), (255, 255, 255))
    for x in range(110, 190):
        for y in range(105, 160):
            page.putpixel((x, y), shifted(3))
    pc, pp = tmp_path / "cal.png", tmp_path / "page.png"
    cal.save(pc)
    page.save(pp)
    tgts = [{"slide": 1, "id": 5, "text": "a", "box": _pt(100, 100, 200, 120)},
            {"slide": 1, "id": 6, "text": "b", "box": _pt(300, 100, 400, 120)}]
    mapping = [{"slide": 1, "colors": {5: 3, 6: 4}, "n": 8}, {"calibration": cal_boxes}]
    m = pptx_render.measure_images([pp, pc], mapping, tgts, size)
    assert m[(1, 5)]["outside"] > 1000 and m[(1, 6)] == {"bbox": None}


def test_보정_쪽이_비면_검사_불능(tmp_path):
    blank = tmp_path / "b.png"
    Image.new("RGB", (72, 40), (255, 255, 255)).save(blank)
    with pytest.raises(pptx_render.CannotCheck, match="색 보정"):
        pptx_render.calibrate(blank, [_pt(0, 0, 72, 40)], (914400, 508000))
