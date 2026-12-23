# #1152 산출 xlsx 의 여러 줄 칸이 줄바꿈 꺼짐·고정 행 높이로 첫 줄만 보이고 경고도 없음

## 실측(2026-12-23, Windows, Excel 2016 — 인증 안 된 제한 모드, 인증 창은 「취소」)
- public-cloud 복사본의 산출 xlsx 6개를 읽기 전용으로 열어 행 높이를 자동 맞춤 높이와 비교했다(저장 안 함). COM 스크립트는 scratchpad, 저장소 밖.
- CTS 관리대장 CBO·Configuration: 여러 줄 행이 16.5pt 고정(CBO 11행은 108pt 필요), CBO L7 줄바꿈 꺼짐. Backlog T15·L27, 개발사양서 「Display Screen」 E열 8칸 줄바꿈 꺼짐.
- 양식 원본과 같은 칸을 비교: 양식에서는 빈 칸·한 줄 행(줄바꿈 꺼짐, CTS 는 16.5pt 고정)이다. 엔진이 여러 줄 값을 쓰며 서식을 그대로 둬서 생긴 일.
  Role Mapping 「App List」 F열의 줄바꿈 꺼짐은 양식 원본 값 그대로라 범위 밖.

## 원인
- 엔진은 wrapText 를 켜지 않았다. `SheetXml.autofit`(고정 높이 풀기)은 SRS 표에만 불렸다.
- `TallEstimator.estimate` 는 줄바꿈 꺼진 칸을 None 으로 넘겨, 잘리는 칸이 경고 0건이었다(검사 못 한 것을 통과로 뭉갬).

## 고침(`checker/export.py`)
- 쓴 값에 줄바꿈이 있고 칸 서식에 wrapText 가 없으면 `cell_style.StylesXml.derive(서식, {"줄바꿈": True})` 로 줄바꿈만 켠 xf 를 덧붙여 입힌다
  (글꼴·테두리·숫자 형식은 그대로). styles.xml 이 없거나 서식을 못 만들면 경고로 알린다.
- 높이 어림은 덧붙인 xf 까지 본다. 어느 산출물이든 쓴 칸이 두 줄 이상으로 어림되면 그 행의 고정 높이를 푼다. 세로 병합 칸은 어림이 None 이라 건드리지 않는다.
- 결과로 전에 건너뛰던 칸도 높이 상한 경고(`cell-too-tall`)를 받는다(Backlog REQ-012 T15 약 128줄 등).

## 시험
- `checker/tests/test_export.py`: 여러 줄 값 → 줄바꿈 켜짐·굵게 유지·고정 높이 풀림, 한 줄 값의 서식·높이 그대로, 세로 병합 칸은 높이 그대로·이미 줄바꿈이면 서식 그대로.
  zip 바이트 시험은 styles.xml 이 cellXfs 끝에 덧붙이는 것만 허용하게 바꿨다.
- 실물: 같은 복사본으로 CTS 두 개·Backlog·개발사양서를 `--out` 으로 다시 산출해 Excel 로 다시 쟀다. 줄바꿈 꺼진 여러 줄 칸 0, 엔진이 쓴 행의 잘림 0.
  남은 두 행은 엔진이 쓴 칸이 아니다 — CTS Configuration 「Error 내역」 4행 양식 머리글(「종속여부」), 개발사양서 Cover 2행 빈 간격 행(5pt).
  개발사양서는 복사본이 git 저장소가 아니라 지난 판 비교가 검사 불능이어서, 임시 git 사본으로 산출했다.

## 범위 밖(따로 본다)
- CTS 「오픈 단계」 열 너비가 좁아 '1차 오픈' 이 잘리는 것(양식 열 너비).
- CTS CBO Description 의 「DEV-004 … (재요청)」 행만 글꼴·테두리가 다른 것.
- CTS 처리시간 칸에 양식 날짜 서식이 걸린 것은 이미 `date-text`(cause: template) 경고로 나온다.
