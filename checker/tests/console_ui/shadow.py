"""box-shadow 계산값을 그림자 하나씩 나눠 분류한다.

단단한 그림자 = inset 아님 · blur 0 · offset(x 또는 y) ≠ 0.
번지는 그림자 = inset 아님 · blur > 0.
`0 0 0 Npx`(spread 링)과 inset 은 선 대용 링이라 R3 · R4 위반이 아니다.
"""
from __future__ import annotations

import re

_COLOR_RE = re.compile(r"(?:rgba?|hsla?|oklch|oklab|lab|lch|color)\([^)]*\)")


def _split(value: str) -> list[str]:
    parts, buf, depth = [], [], 0
    for ch in value:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    if buf:
        parts.append("".join(buf))
    return [p.strip() for p in parts if p.strip()]


def _px(tok: str) -> float:
    t = tok[:-2] if tok.endswith("px") else tok
    try:
        return float(t)
    except ValueError:
        return 0.0


def parse(value: str) -> list[dict]:
    if not value or value.strip() == "none":
        return []
    out = []
    for chunk in _split(value):
        colors = _COLOR_RE.findall(chunk)
        color = colors[-1] if colors else ""
        inset = False
        nums = []
        for tok in _COLOR_RE.sub(" ", chunk).split():
            if tok == "inset":
                inset = True
            else:
                nums.append(_px(tok))
        nums += [0.0] * (4 - len(nums))
        out.append({"inset": inset, "x": nums[0], "y": nums[1], "blur": nums[2], "spread": nums[3], "color": color})
    return out


def hard(parts: list[dict]) -> bool:
    return any((not p["inset"]) and p["blur"] == 0 and (p["x"] != 0 or p["y"] != 0) for p in parts)


def soft(parts: list[dict]) -> bool:
    return any((not p["inset"]) and p["blur"] > 0 for p in parts)


def kinds(value: str) -> str:
    parts = parse(value)
    if hard(parts) and soft(parts):
        return "hard+soft"
    if hard(parts):
        return "hard"
    if soft(parts):
        return "soft"
    return "none" if not parts else "ring"
