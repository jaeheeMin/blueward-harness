"""실측 예외 표. {(규칙 ID, 화면, 선택자): 이유}. 화면이 "*" 이면 모든 화면에 적용한다.

정적 검사의 `ui-allow R-ID: 이유` 주석처럼 그 요소를 만든 소스에서 뺄 수는 없어서(실측은 화면에 나온 요소를 보므로) 여기에 둔다.
이유가 빈칸이면 실패한다. 예외는 검사가 끝날 때마다 걸린 것과 함께 출력한다.
"""
from __future__ import annotations

ALLOW: dict[tuple[str, str, str], str] = {
    # ("R-LAYOUT-4", "G-11", "div.of-view"): "사무실 장면 전체를 덮는 입력 판은 메모·말풍선이 그 위에 뜨는 것이 설계",
}


def validate(table: dict | None = None) -> list[str]:
    """이유가 빈 항목을 돌려준다(비어 있으면 정상)."""
    t = ALLOW if table is None else table
    return [f"{k}: 이유 없음" for k, why in t.items() if not str(why).strip()]


def is_allowed(rule: str, screen: str, sel: str, table: dict | None = None) -> str | None:
    t = ALLOW if table is None else table
    return t.get((rule, screen, sel)) or t.get((rule, "*", sel))
