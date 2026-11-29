"""전체 실측(rules.py)과 부품 판정(parts_rules.py)이 같은 규칙에 함께 쓰는 기준값."""
BUTTON_HEIGHTS = (40, 32)  # md · sm
BUTTON_RADIUS = 10
BUTTON_HEIGHT_TOL = 0.6  # 높이와의 차가 이 값 미만이면 맞음
BUTTON_RADIUS_TOL = 0  # 모서리는 이 값과 같아야 함
BORDER = {"light": "#97825c", "dark": "#6d7c9e"}  # --c-neutral-line 밝게 · 어둡게(2026-11-28 studio 최종 검사 규칙 1. 어둡게는 studio 값 #617093 이 옅은 칠 #262E41 · #3A3020 위에서 3:1 미달이라 20:45 사용자 승인으로 밝힘)
