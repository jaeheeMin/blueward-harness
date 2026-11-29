"""선택자 → 종류 배정표(E1). kinds.json 의 규칙을 위에서부터 처음 맞는 것 하나로 적용한다.

규칙 모양: {"kind": 종류, "tag": 태그 정규식, "need": [클래스 토큰(모두 있어야)], "bad": [없어야 할 토큰], "path": 경로 정규식 또는 null}
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
KINDS_PATH = HERE / "kinds.json"


@lru_cache(maxsize=1)
def load() -> dict:
    return json.loads(KINDS_PATH.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _compiled() -> tuple:
    out = []
    for r in load()["rules"]:
        out.append((r["kind"], re.compile(r["tag"]), set(r.get("need") or ()), set(r.get("bad") or ()),
                    re.compile(r["path"]) if r.get("path") else None))
    return tuple(out)


def kind_names() -> list[str]:
    return list(load()["kinds"])


def kind_of(tag: str, classes: str, path: str = "") -> str | None:
    """태그(+의사 요소 접미어)·클래스 문자열·경로로 종류를 고른다. 배정이 없으면 None."""
    toks = set(classes.split())
    for kind, tag_re, need, bad, path_re in _compiled():
        if not tag_re.match(tag):
            continue
        if not need <= toks or (bad & toks):
            continue
        if path_re and not path_re.search(path):
            continue
        return kind
    return None
