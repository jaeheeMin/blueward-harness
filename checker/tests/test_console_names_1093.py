"""#1093 오늘 화면 패널 이름: 사무실 · 내 차례 · 세션 목록 (규칙 N1~N3).

화면 글·aria-label·길잡이에 옛 이름이 0건인지 정적으로 본다. 지난 새 소식(whats_new*)은
그때의 기록이라 바꾸지 않으므로 검사 대상이 아니다.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "plugins" / "harness" / "console" / "static"
GUIDE = ROOT / "docs" / "guide" / "harness-guide.html"
OLD_NAMES = ("나를 찾는 사람", "찾는 사람", "지금 세션들", "내 세션")


def _screen_files():
    return sorted(STATIC.rglob("*.js")) + sorted(STATIC.rglob("*.css"))


def test_screen_text_and_guide_have_no_old_panel_names():
    hits = []
    for path in _screen_files() + [GUIDE]:
        text = path.read_text(encoding="utf-8")
        for old in OLD_NAMES:
            if old in text:
                hits.append(f"{path.relative_to(ROOT)}: {old}")
    assert hits == [], hits


def test_new_panel_names_are_used():
    def screen(name):
        return (STATIC / name).read_text(encoding="utf-8")

    home = screen("post-home.js")
    assert "text: '사무실'" in home
    assert "text: '내 차례'" in home
    assert "text: '세션 목록'" in home
    assert "'내 차례가 있어요'" in screen("app.js")
    assert "label: '내 차례'" in screen("post-logic.js")
    assert '"내 차례"' in screen("post/office/office-post.js")

    guide = GUIDE.read_text(encoding="utf-8")
    for name in ("사무실", "내 차례", "세션 목록"):
        assert name in guide
