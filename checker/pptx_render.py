"""산출한 pptx 를 이 PC 에 있는 앱으로 그려 글 넘침을 잰다(#1124). 쓰기 없음 — 받은 pptx 는 고치지 않는다.

`checker.export_pptx` 의 넘침 추정(글자 수·폭·글꼴 크기)은 어림값이라, 산출 뒤 실제로 그려 상자 밖으로 나간 글을 찾는다.

- **Mac**: Keynote(osascript). 열기 → 쪽 그림(PNG) 내보내기 → 닫기만 한다. 그 밖의 일은 Keynote 에서 하지 않는다.
  Keynote 는 상자 위치를 돌려주지 않아서, 임시 사본(**탐침**)을 만들어 그린다. 탐침에서는 그림·표·묶음·선과 도형 채우기·
  배경·마스터 도형을 걷어 내고, 잴 글 상자마다 서로 다른 색(채도 최대, 색상만 다름)을 입힌다. 위치·크기·글꼴·줄간격은 그대로라
  줄바꿈은 원본과 같다. 그린 그림에서 그 색의 화소가 상자(pptx 좌표) 밖에 있으면 넘침이다. 글자가 있는데 화소가 하나도
  없으면 그려지지 않은 것이다(번호 동그라미 안 숫자처럼 글자 자리가 모자란 경우).
- **Windows**: PowerPoint(COM, PowerShell). 창 없이 읽기 전용으로 열어(`Presentations.Open(..., ReadOnly, Untitled, WithWindow=msoFalse)`)
  도형마다 `TextFrame2.TextRange.BoundLeft/Top/Width/Height`(글이 실제로 차지한 테두리, 포인트, 쪽 좌표)를 읽고 닫는다.
  근거: https://learn.microsoft.com/en-us/office/vba/api/office.textrange2.boundheight ,
  https://learn.microsoft.com/en-us/office/vba/api/office.textrange2.boundtop ,
  https://learn.microsoft.com/en-us/office/vba/api/powerpoint.presentations.open
- 앱이 없거나 실패하면 **검사 불능**(종료코드 2)이다. 통과라고 하지 않는다.

잴 대상은 쪽 맨 위의 글 상자(`p:sp`)다. 묶음·표 안의 글, 돌린 상자, 세로 글은 재지 않고 `skipped` 로 알린다.
Keynote 는 Mac 글꼴로 대신 그리므로(양식 글꼴이 없으면) PowerPoint 와 줄바꿈이 조금 다를 수 있다 — 결과에 그렇게 적는다.

    python -m checker.pptx_render <산출.pptx> [--images <폴더>]   stdout JSON 한 줄. 0 넘침 없음, 3 넘침·안 그려짐 있음, 2 검사 불능.
"""
from __future__ import annotations

import argparse
import colorsys
import io
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.oxml.ns import qn

EXIT_OK, EXIT_CANNOT_CHECK, EXIT_WARNING = 0, 2, 3
EMU_PT = 12700
HUES_PER_PASS = 8  # 한 번 그릴 때 쓸 색 수(색상 45° 간격). 더 많으면 쪽을 복제해 나눠 그린다.
# 24색(15°)으로 해 보니 Keynote 의 색 관리로 색상이 몇 도씩 밀려 이웃 색과 섞였다(#1124 실물 시험)
STRIDE = 3         # 차례로 놓인 상자(번호와 그 설명 등)가 가까운 색을 받지 않게 3칸씩 건너 고른다
MIN_SAT = 0.4       # 이 채도보다 옅은 화소(흰 바탕과 섞인 가장자리, 회색 글)는 세지 않는다
TOL_PT = 2.0        # 상자 가장자리 허용(포인트)
MIN_OUT_PX = 6      # 상자 밖 화소가 이만큼 이상이어야 넘침으로 본다(점 하나 번짐은 넘침이 아니다)
TIMEOUT = 300
APP_NOTE = {
    "keynote": "Keynote 로 그린 결과다. 양식 글꼴이 이 Mac 에 없으면 대신 글꼴로 그려 PowerPoint 와 줄바꿈이 조금 다를 수 있다.",
    "powerpoint": "PowerPoint 가 잰 글 테두리(TextRange2.Bound*)다.",
}


class CannotCheck(Exception):
    """앱이 없거나 그리기·재기에 실패했다."""


# ---------------------------------------------------------------- 잴 대상

def _rotated(sp) -> bool:
    xfrm = sp.find(qn("p:spPr") + "/" + qn("a:xfrm"))
    body = sp.find(".//" + qn("a:bodyPr"))
    vert = body is not None and body.get("vert") not in (None, "horz")
    return (xfrm is not None and int(xfrm.get("rot", 0)) % 21600000 != 0) or vert


def targets(prs) -> tuple[list[dict], list[dict]]:
    """쪽마다 잴 글 상자 [{slide, id, text, box:(l,t,r,b) EMU}] 와 재지 않은 것 [{slide, id, reason}]."""
    out, skipped = [], []
    for si, slide in enumerate(prs.slides, 1):
        for s in slide.shapes:
            el = s._element
            if el.tag != qn("p:sp") or not s.has_text_frame or not s.text_frame.text.strip():
                if el.tag in (qn("p:grpSp"), qn("p:graphicFrame")) and el.find(".//" + qn("a:t")) is not None:
                    skipped.append({"slide": si, "id": s.shape_id, "reason": "묶음·표 안의 글은 재지 않는다"})
                continue
            if s.left is None or s.width is None:
                skipped.append({"slide": si, "id": s.shape_id, "reason": "위치를 알 수 없다"})
                continue
            if _rotated(el):
                skipped.append({"slide": si, "id": s.shape_id, "reason": "돌렸거나 세로 글이라 재지 않는다"})
                continue
            out.append({"slide": si, "id": s.shape_id, "text": " ".join(s.text_frame.text.split())[:40],
                        "box": (s.left, s.top, s.left + s.width, s.top + s.height)})
    return out, skipped


# ---------------------------------------------------------------- 판정(앱과 무관)

def judge(tgts: list[dict], measured: dict, slide_size: tuple[int, int]) -> list[dict]:
    """measured[(slide, id)] = {"bbox": (l,t,r,b) EMU 또는 None, "outside": 상자 밖 화소 수(그림으로 잰 경우)}.
    넘침(`render-overflow`)·안 그려짐(`render-missing`) 목록을 낸다."""
    tol = TOL_PT * EMU_PT
    found = []
    for t in tgts:
        m = measured.get((t["slide"], t["id"]))
        if m is None:
            continue
        l, top, r, b = t["box"]
        bbox = m.get("bbox")
        if bbox is None:
            found.append({**_head(t), "type": "render-missing",
                          "reason": f"글({t['text']!r})이 그려지지 않았다 — 상자가 작거나 안쪽 여백이 커 글자 자리가 없다"})
            continue
        if "outside" in m and m["outside"] < MIN_OUT_PX:
            continue
        over = {
            "아래": bbox[3] - (b + tol), "위": (top - tol) - bbox[1],
            "오른쪽": bbox[2] - (r + tol), "왼쪽": (l - tol) - bbox[0],
        }
        sides = [f"{k} {round((v + tol) / EMU_PT)}pt" for k, v in over.items() if v > 0]
        if sides:
            found.append({**_head(t), "type": "render-overflow", "bbox": list(bbox),
                          "reason": f"글({t['text']!r})이 상자 밖으로 넘친다: " + ", ".join(sides)})
    return found


def _head(t: dict) -> dict:
    return {"slide": t["slide"], "id": t["id"], "box": list(t["box"])}


# ---------------------------------------------------------------- 탐침(Keynote 용 임시 사본)

def _hue_rgb(k: int, n: int = HUES_PER_PASS) -> tuple[int, int, int]:
    r, g, b = colorsys.hsv_to_rgb(k / n, 1.0, 1.0)
    return round(r * 255), round(g * 255), round(b * 255)


def _paint_text(sp, rgb: tuple[int, int, int] | None) -> None:
    """도형 안 글자를 모두 한 색으로 칠한다(None 이면 연한 회색 — 세지 않는 색). 효과·강조·외곽선은 걷어 낸다."""
    hexv = "D8D8D8" if rgb is None else "%02X%02X%02X" % rgb
    fills = {qn(f"a:{x}") for x in ("noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill")}
    for r in list(sp.iter(qn("a:r"), qn("a:fld"))):
        if r.find(qn("a:rPr")) is None:
            r.insert(0, etree.Element(qn("a:rPr")))
    for rpr in list(sp.iter(qn("a:rPr"), qn("a:endParaRPr"), qn("a:defRPr"))):
        for c in list(rpr):
            if c.tag in fills or c.tag in (qn("a:effectLst"), qn("a:effectDag"), qn("a:highlight"), qn("a:ln")):
                rpr.remove(c)
        fill = etree.Element(qn("a:solidFill"))
        etree.SubElement(fill, qn("a:srgbClr")).set("val", hexv)
        rpr.insert(0, fill)


FILL_TAGS = ("solidFill", "gradFill", "blipFill", "pattFill", "grpFill")


def _has_fill(sp) -> tuple[bool, bool]:
    """(채우기가 있나, 선이 있나). spPr 에 적힌 것이 먼저고, 없으면 p:style 의 fillRef·lnRef 번호(0 은 없음)로 본다."""
    sppr = sp.find(qn("p:spPr"))
    style = sp.find(qn("p:style"))

    def ref(name: str) -> bool:
        e = style.find(qn(f"a:{name}")) if style is not None else None
        return e is not None and int(e.get("idx", 0)) > 0

    names = [etree.QName(c).localname for c in sppr] if sppr is not None else []
    fill = True if any(n in FILL_TAGS for n in names) else False if "noFill" in names else ref("fillRef")
    ln = sppr.find(qn("a:ln")) if sppr is not None else None
    if ln is None:
        line = ref("lnRef")
    else:
        lnames = [etree.QName(c).localname for c in ln]
        line = True if any(n in FILL_TAGS for n in lnames) else False if "noFill" in lnames else ref("lnRef")
    return fill, line


def _blank_shape(sp) -> None:
    """도형 채우기·선을 흰색으로(없던 것은 없게), 그림자는 없앤다. 글 배치는 그대로다.
    채우기·선의 유무는 지우지 않는다 — Keynote 는 채운 도형 안의 글이 넘치면 잘라 그리지 않는데(번호 동그라미), 그것도 재야 한다."""
    sppr = sp.find(qn("p:spPr"))
    if sppr is None:
        return
    fill, line = _has_fill(sp)
    old_ln = sppr.find(qn("a:ln"))
    for c in list(sppr):
        if etree.QName(c).localname in ("noFill", *FILL_TAGS, "ln", "effectLst", "effectDag", "scene3d", "sp3d"):
            sppr.remove(c)
    geom = [c for c in sppr if etree.QName(c).localname in ("xfrm", "custGeom", "prstGeom")]
    at = (list(sppr).index(geom[-1]) + 1) if geom else 0

    def paint(white: bool):
        if not white:
            return etree.Element(qn("a:noFill"))
        e = etree.Element(qn("a:solidFill"))
        etree.SubElement(e, qn("a:srgbClr")).set("val", "FFFFFF")
        return e

    # 선 굵기·모양은 그대로 둔다(Keynote 는 선 굵기만큼 글 자리를 줄인다). 색만 흰색으로
    ln = old_ln if old_ln is not None else etree.Element(qn("a:ln"))
    for c in list(ln):
        if etree.QName(c).localname in ("noFill", *FILL_TAGS):
            ln.remove(c)
    ln.insert(0, paint(line))
    for i, e in enumerate((paint(fill), ln, etree.Element(qn("a:effectLst")))):
        sppr.insert(at + i, e)


def _white_bg(slide_el) -> None:
    csld = slide_el.find(qn("p:cSld"))
    old = csld.find(qn("p:bg"))
    if old is not None:
        csld.remove(old)
    bg = etree.fromstring(
        '<p:bg xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:bgPr><a:solidFill>'
        '<a:srgbClr val="FFFFFF"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>')
    csld.insert(0, bg)
    slide_el.set("showMasterSp", "0")


CAL_TEXT = "가나다라마바사아자차카타파하"


def _calibration_slide(prs) -> list[tuple[int, int, int, int]]:
    """끝에 색 보정 쪽을 붙인다. 색 번호마다 굵은 글 한 줄을 그 색으로 쓴다. 상자 위치(EMU)를 낸다.
    Keynote 는 색 관리로 색상·채도를 바꿔 그린다(초록 0,255,64 → 117,251,97 처럼 20° 넘게 밀린다). 그래서 실제로 그려진 색을 여기서 배운다."""
    slide = prs.slides.add_slide(prs.slide_layouts[0] if len(prs.slide_layouts) else None)
    tree = slide.shapes._spTree
    for e in list(tree)[2:]:
        tree.remove(e)
    boxes = []
    h = prs.slide_height // (HUES_PER_PASS + 1)
    for k in range(HUES_PER_PASS):
        top = h // 2 + k * h
        tb = slide.shapes.add_textbox(prs.slide_width // 10, top, prs.slide_width * 8 // 10, h)
        tb.text_frame.text = CAL_TEXT
        r = tb.text_frame.paragraphs[0].runs[0]
        r.font.size = min(int(h * 0.6), 36 * EMU_PT)
        r.font.bold = True
        _paint_text(tb._element, _hue_rgb(k))
        boxes.append((tb.left, tb.top, tb.left + tb.width, tb.top + tb.height))
    _white_bg(slide._element)
    return boxes


def make_probe(data: bytes, tgts: list[dict]) -> tuple[bytes, list[dict]]:
    """탐침 pptx 와 그림 번호별 색 지도 [{"slide": 원래 쪽, "colors": {shape_id: 색 번호}, "n"}, ..., {"calibration": [상자]}] 를 낸다.
    쪽에 잴 상자가 HUES_PER_PASS 보다 많으면 쪽을 복제해 나눠 칠한다(복제 쪽은 끝에 붙는다). 맨 끝은 색 보정 쪽이다."""
    from checker.export_pptx import _dup  # 견본 쪽 복제와 같은 방법(관계 다시 잇기)

    prs = Presentation(io.BytesIO(data))
    slides = list(prs.slides)
    by_slide: dict[int, list[int]] = {}
    for t in tgts:
        by_slide.setdefault(t["slide"], []).append(t["id"])
    plan: list[tuple[object, int, list[int]]] = []
    extra: list[tuple[object, int, list[int]]] = []
    for si, slide in enumerate(slides, 1):
        ids = by_slide.get(si, [])
        groups = [ids[i:i + HUES_PER_PASS] for i in range(0, len(ids), HUES_PER_PASS)] or [[]]
        plan.append((slide, si, groups[0]))
        for g in groups[1:]:
            extra.append((_dup(prs, slide), si, g))
    mapping: list[dict] = []
    for slide, si, ids in plan + extra:
        tree = slide.shapes._spTree
        for e in list(tree)[2:]:
            if e.tag != qn("p:sp"):
                tree.remove(e)
        timing = slide._element.find(qn("p:timing"))
        if timing is not None:
            slide._element.remove(timing)
        colors = {sid: (i * STRIDE) % HUES_PER_PASS for i, sid in enumerate(ids)}
        for sp in tree.iter(qn("p:sp")):
            _blank_shape(sp)
            sid = int(sp.find(".//" + qn("p:cNvPr")).get("id"))
            _paint_text(sp, _hue_rgb(colors[sid]) if sid in colors else None)
        _white_bg(slide._element)
        mapping.append({"slide": si, "colors": colors, "n": HUES_PER_PASS})
    mapping.append({"calibration": _calibration_slide(prs)})
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue(), mapping


# ---------------------------------------------------------------- 그림에서 재기

def _hsv(png: Path):
    from PIL import Image

    with Image.open(png) as im:
        return im.convert("RGB").convert("HSV")


def calibrate(png: Path, boxes: list, slide_size: tuple[int, int]) -> list[tuple[int, int]]:
    """보정 쪽 그림에서 색 번호마다 실제로 그려진 (색상, 채도)(PIL HSV 0~255)를 배운다. 못 배우면 검사 불능."""
    hsv = _hsv(png)
    w, h = hsv.size
    kx, ky = w / slide_size[0], h / slide_size[1]
    out = []
    for k, (l, t, r, b) in enumerate(boxes):
        crop = hsv.crop((int(l * kx), int(t * ky), int(r * kx), int(b * ky)))
        raw = crop.tobytes()  # HSV 3바이트씩
        hs = [(raw[i], raw[i + 1]) for i in range(0, len(raw), 3) if raw[i + 1] >= 64]
        if len(hs) < 20:
            raise CannotCheck(f"색 보정 쪽에서 {k}번 색을 찾지 못했다(그린 그림이 비었거나 색이 바뀌었다)")
        top = sorted(hs, key=lambda x: -x[1])[: max(len(hs) // 3, 10)]  # 가장자리(흰 바탕과 섞임)를 빼고 진한 화소만
        hues = sorted(x[0] for x in top)
        out.append((hues[len(hues) // 2], sorted(x[1] for x in top)[len(top) // 2]))
    return out


def _hue_dist(a: int, b: int) -> int:
    d = abs(a - b) % 256
    return min(d, 256 - d)


def measure_images(pngs: list[Path], mapping: list[dict], tgts: list[dict], slide_size: tuple[int, int]) -> dict:
    """쪽 그림에서 색마다 화소를 모아 테두리(EMU)와 상자 밖 화소 수를 잰다. 색은 보정 쪽에서 배운 실제 색으로 가른다."""
    from PIL import ImageChops

    if len(pngs) != len(mapping):
        raise CannotCheck(f"그린 쪽 수({len(pngs)})가 탐침 쪽 수({len(mapping)})와 다르다")
    pages = list(zip(pngs, mapping))
    cal = None
    if mapping and "calibration" in mapping[-1]:
        cal = calibrate(pngs[-1], mapping[-1]["calibration"], slide_size)
        pages = pages[:-1]
    boxes = {(t["slide"], t["id"]): t["box"] for t in tgts}
    sw, sh = slide_size
    tol = TOL_PT * EMU_PT
    out: dict = {}
    for png, m in pages:
        if not m["colors"]:
            continue
        n = m["n"]
        ref = cal or [(round(k * 256 / n) % 256, 255) for k in range(n)]
        hsv = _hsv(png)
        w, h = hsv.size
        kx, ky = w / sw, h / sh
        hue, sat, _ = hsv.split()
        # 채도: 배운 채도 중 가장 옅은 것의 절반보다 진해야 센다(흰 바탕과 많이 섞인 가장자리·회색 글은 세지 않는다)
        floor = max(int(min(s for _, s in ref) * 0.5), int(MIN_SAT * 255 * 0.5))
        satm = sat.point(lambda v: 255 if v >= floor else 0)
        for sid, k in m["colors"].items():
            c = ref[k][0]
            gap = min(_hue_dist(c, ref[j][0]) for j in range(n) if j != k) if n > 1 else 128
            lut = [255 if _hue_dist(v, c) <= gap / 2 * 0.9 and
                   all(_hue_dist(v, c) <= _hue_dist(v, ref[j][0]) for j in range(n)) else 0 for v in range(256)]
            mask = ImageChops.multiply(hue.point(lut), satm)
            bb = mask.getbbox()
            if bb is None:
                out[(m["slide"], sid)] = {"bbox": None}
                continue
            l, t, r, b = boxes[(m["slide"], sid)]
            area = (max(int((l - tol) * kx), 0), max(int((t - tol) * ky), 0),
                    min(int((r + tol) * kx) + 1, w), min(int((b + tol) * ky) + 1, h))
            total = mask.histogram()[255]
            inner = mask.crop(area).histogram()[255] if area[2] > area[0] and area[3] > area[1] else 0
            out[(m["slide"], sid)] = {
                "bbox": (int(bb[0] / kx), int(bb[1] / ky), int(bb[2] / kx), int(bb[3] / ky)),
                "outside": total - inner,
            }
    return out


# ---------------------------------------------------------------- 앱 부르기

KEYNOTE_SCRIPT = """on run argv
  set wasRunning to application "Keynote" is running
  set f to POSIX file (item 1 of argv)
  set failed to ""
  tell application "Keynote"
    set nBefore to count of documents
    open f
    -- 막 켠 Keynote 는 open 이 문서를 돌려주지 않을 때가 있어 문서가 늘 때까지 기다린다
    repeat 120 times
      if (count of documents) > nBefore then exit repeat
      delay 0.5
    end repeat
    if (count of documents) > nBefore then
      set d to front document
      try
        export d to (POSIX file (item 2 of argv)) as slide images with properties {image format:PNG, skipped slides:true}
      on error msg
        set failed to msg
      end try
      try
        close d saving no
      end try
    else
      set failed to "Keynote 가 파일을 열지 못했다"
    end if
  end tell
  if not wasRunning then
    try
      tell application "Keynote" to quit
    end try
  end if
  if failed is not "" then error failed
end run
"""


def _keynote_running(run) -> bool:
    return run(["pgrep", "-x", "Keynote"], capture_output=True, text=True, check=False).returncode == 0


def _quit_keynote(run, sleep=time.sleep) -> bool:
    """우리가 켠 Keynote 가 남아 있으면 종료한다(스크립트 안의 quit 가 듣지 않은 일이 실물 시험에서 있었다). 꺼졌으면 True."""
    for _ in range(3):
        if not _keynote_running(run):
            return True
        run(["osascript", "-e", 'tell application "Keynote" to quit'], capture_output=True, text=True, timeout=30, check=False)
        for _ in range(10):
            if not _keynote_running(run):
                return True
            sleep(1)
    return not _keynote_running(run)


def render_keynote(probe: Path, outdir: Path, run=subprocess.run, sleep=time.sleep) -> list[Path]:
    """Keynote 로 쪽 그림을 낸다. 열기·내보내기·닫기만 한다. 원래 켜져 있지 않았으면 끝에 종료하고 꺼졌는지 확인한다."""
    if not Path("/Applications/Keynote.app").exists() or not shutil.which("osascript"):
        raise CannotCheck("이 Mac 에 Keynote 가 없다")
    was = _keynote_running(run)
    try:
        res = run(["osascript", "-", str(probe), str(outdir)], input=KEYNOTE_SCRIPT, capture_output=True, text=True,
                  timeout=TIMEOUT, check=False)
    finally:
        closed = was or _quit_keynote(run, sleep)
    if res.returncode != 0:
        raise CannotCheck(f"Keynote 로 그리지 못했다: {(res.stderr or res.stdout).strip()[:300]}")
    if not closed:
        raise CannotCheck("그린 뒤 Keynote 를 종료하지 못했다 — Keynote 를 직접 종료한다")
    pngs = sorted(outdir.rglob("*.png"))
    if not pngs:
        raise CannotCheck("Keynote 가 쪽 그림을 내지 않았다")
    return pngs


POWERPOINT_SCRIPT = r"""param([string]$Path, [string]$Out)
$ErrorActionPreference = 'Stop'
$was = @(Get-Process -Name POWERPNT -ErrorAction SilentlyContinue).Count -gt 0
$app = New-Object -ComObject PowerPoint.Application
$pres = $null
try {
  # ReadOnly=msoTrue(-1), Untitled=msoFalse(0), WithWindow=msoFalse(0)
  $pres = $app.Presentations.Open($Path, -1, 0, 0)
  $rows = @()
  foreach ($slide in $pres.Slides) {
    foreach ($sh in $slide.Shapes) {
      if (-not $sh.HasTextFrame) { continue }
      $tr = $sh.TextFrame2.TextRange
      if ($tr.Text.Trim().Length -eq 0) { continue }
      $rows += [pscustomobject]@{ slide = $slide.SlideIndex; id = $sh.Id; left = $tr.BoundLeft; top = $tr.BoundTop;
                                  width = $tr.BoundWidth; height = $tr.BoundHeight }
    }
  }
  ConvertTo-Json -InputObject @($rows) -Compress | Out-File -FilePath $Out -Encoding utf8
} finally {
  if ($pres -ne $null) { $pres.Close() }
  if (-not $was) { $app.Quit() }
  [System.Runtime.InteropServices.Marshal]::ReleaseComObject($app) | Out-Null
}
"""


def measure_powerpoint(pptx: Path, work: Path, run=subprocess.run) -> dict:
    """PowerPoint 가 잰 글 테두리(포인트)를 EMU 로 낸다. measured[(slide, id)] = {"bbox": ...}."""
    shell = shutil.which("powershell") or shutil.which("pwsh")
    if not shell:
        raise CannotCheck("PowerShell 을 찾지 못했다")
    script, out = work / "measure.ps1", work / "measure.json"
    script.write_text(POWERPOINT_SCRIPT, encoding="utf-8-sig")
    res = run([shell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script),
               str(pptx.resolve()), str(out)], capture_output=True, text=True, timeout=TIMEOUT, check=False)
    if res.returncode != 0:
        raise CannotCheck(f"PowerPoint 로 재지 못했다(설치돼 있지 않을 수 있다): {(res.stderr or res.stdout).strip()[:300]}")
    try:
        rows = json.loads(out.read_text(encoding="utf-8-sig") or "[]")
    except (OSError, ValueError) as e:
        raise CannotCheck(f"PowerPoint 결과를 읽지 못했다: {e}") from None
    if isinstance(rows, dict):
        rows = [rows]
    measured = {}
    for r in rows:
        l, t = float(r["left"]) * EMU_PT, float(r["top"]) * EMU_PT
        measured[(int(r["slide"]), int(r["id"]))] = {
            "bbox": (int(l), int(t), int(l + float(r["width"]) * EMU_PT), int(t + float(r["height"]) * EMU_PT))}
    return measured


# ---------------------------------------------------------------- 전체

def check(pptx: Path, images: Path | None = None, run=subprocess.run, platform: str = sys.platform) -> tuple[int, dict]:
    try:
        data = pptx.read_bytes()
        prs = Presentation(io.BytesIO(data))
    except Exception as e:  # 깨진 파일 등 종류가 다양하다
        return EXIT_CANNOT_CHECK, {"status": "cannot_check", "message": f"{pptx} 를 읽지 못했다: {type(e).__name__}: {e}"}
    size = (prs.slide_width, prs.slide_height)
    tgts, skipped = targets(prs)
    base = {"file": str(pptx), "slides": len(prs.slides), "checked": len(tgts), "skipped": skipped}
    try:
        with tempfile.TemporaryDirectory(prefix="pptx-render-") as tmp:
            work = Path(tmp)
            if platform == "darwin":
                app = "keynote"
                probe_bytes, mapping = make_probe(data, tgts)
                probe = work / "probe.pptx"
                probe.write_bytes(probe_bytes)
                pngs = render_keynote(probe, work / "slides", run)
                measured = measure_images(pngs, mapping, tgts, size)
                if images is not None:
                    images.mkdir(parents=True, exist_ok=True)
                    for i, p in enumerate(pngs, 1):
                        shutil.copyfile(p, images / f"probe.{i:03d}.png")
            elif platform.startswith("win"):
                app = "powerpoint"
                measured = measure_powerpoint(pptx, work, run)
            else:
                raise CannotCheck(f"이 운영체제({platform})에서 그릴 앱(Keynote·PowerPoint)을 쓰지 못한다")
    except CannotCheck as e:
        return EXIT_CANNOT_CHECK, {**base, "status": "cannot_check", "message": str(e) + " — 글 넘침은 검사 불능(통과 아님)이다."}
    except subprocess.TimeoutExpired:
        return EXIT_CANNOT_CHECK, {**base, "status": "cannot_check", "message": f"앱이 {TIMEOUT}초 안에 끝나지 않았다 — 검사 불능(통과 아님)이다."}
    findings = judge(tgts, measured, size)
    status = "warning" if findings else "ok"
    return (EXIT_WARNING if findings else EXIT_OK), {**base, "status": status, "app": app, "note": APP_NOTE[app],
                                                     "findings": findings}


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="python -m checker.pptx_render", description="pptx 를 이 PC 의 앱으로 그려 글 넘침을 잰다(쓰기 없음).")
    p.add_argument("pptx", type=Path)
    p.add_argument("--images", type=Path, help="Keynote 로 그린 탐침 쪽 그림을 이 폴더에 남긴다(Mac)")
    args = p.parse_args(argv)
    code, rep = check(args.pptx, args.images)
    sys.stdout.write(json.dumps(rep, ensure_ascii=False) + "\n")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
