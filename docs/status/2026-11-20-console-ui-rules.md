# 웹 콘솔 UI 규칙과 검사 (2026-11-20)

빠른 개발 모드라 이슈 없이 로컬 브랜치 `fix/console-ui-rules` 에서 했다.

## 무엇을 했나

- **규칙 정본**: `plugins/harness/console/UI_RULES.md`. 색 역할 8(primary·secondary·success·warning·danger·neutral·info·unknown)과 선택·hover·비활성 상태, 4px 여백 단계, 글자 스타일 일곱, 모서리·그림자, 레이아웃(폭 1296/640/560, 끊는 폭 1024·768), 버튼(변형 넷·크기 둘·모양 하나·그룹 오른쪽 끝·8px), 칩·배지·입력칸·대화상자·알림 말풍선·도구 줄·문구(해요체, 「…하기」, 용어표)를 규칙 ID 로 적었다.
- **토큰**: `static/tokens.css`(`--c-*`, `--s-*`, `--t-*`, `--r-*`, `--sh-*`). 옛 Post 변수는 토큰 별칭이다.
- **컴포넌트**: `static/ui.js`·`ui.css` 의 `UI.Button·ButtonGroup·IconButton·Row·Stack·Chip·Input·Textarea·Select·Dialog·EmptyState·Loading·ErrorState·Notice·Title·Option·Segmented·Switch·Radio·RowButton`. 화면 코드는 이것과 토큰만 쓴다.
- **테마 분리**: Sauce(app.css·trouble.css·attach.css)는 고치지 않기로 했고 `:where(:root:not([data-theme="post"]))` 아래로 묶었다. Cozy Office 는 `cozy-base.css`(Sauce 규칙 복사본, 특이도 0) + theme-post.css + post-pipeline.css + tokens.css + ui.css. 기본 테마는 Cozy Office(`theme.js DEFAULT_THEME = 'post'`).
- **정적 검사**: `scripts/check_console_ui.py` — CSS·JS·workflow.json 화면 문구를 규칙 ID 로 검사, 예외는 `ui-allow R-ID: 이유` 주석, R-META 로 규칙 문서와 검사 목록을 맞춘다.
- **실측 검사**: `checker/tests/console_ui/` — 시험 콘솔을 띄워 화면×테마(post-light·post-dark·sauce)×폭(1440·1024·768) 381가지를 CDP 로 재고 규칙 위반을 낸다. Sauce 는 `sauce_baseline.json` 기준선보다 나빠지지 않는지만 본다.
  `uv run --no-project --python 3.12 --with openpyxl python -m checker.tests.console_ui.check --ports 5201,5202,5203,5204 --shots <폴더>` (전체 약 8분). pytest 로는 `CONSOLE_UI_CHECK=1` 일 때만 전체 실측이 돈다.
- 헤더 계정 한도가 「한도 확인 못 함」 에 멈추던 것: 30초마다 다시 읽는다.
- workflow.json 화면 문구의 옛 용어(합치기·올리기·갈래·검토 요청·판)를 머지·푸시·플로우·PR·버전으로.

## 사용자 결정

- Sauce 스타일은 고치지 않는다(기준선 비교만).
- 텍스트 옆 버튼은 줄 오른쪽 끝. 버튼은 모두 같은 그림자. ghost 변형 없음, 승인은 success(초록).
- 되돌릴 수 없는 일의 승인 카드는 그 자체가 확인 단계다(R-DIALOG-2).
- 버전은 「판」 이 아니라 「버전」, 전문 용어는 억지 번역 없이 음차.

## 결과

- 정적 검사: 위반 0.
- 실측(381 화면×테마×폭): 3281 → 2435 → 735 → 242 → 50 → 6. 남은 6건은 아래 결정 대기. Sauce 는 기준선보다 나빠진 곳 0.
- 시험: 6385 통과, 실패 0.
- Aside 기능 확인(시험 콘솔): 기본 테마, 고른 보기 글자 대비, 직접 적기 40초 입력 중 포커스 유지, 알림 말풍선·닫기, 알림 창 Tab 가둠·Esc 복귀, 목록 거르기·접기, 테마·글자 크기·밝기 화살표 고르기 모두 통과.
- 같이 고친 결함: 질문 카드 고른 보기 글자가 안 보이던 것(post-main), 세션이 다시 그려질 때 직접 적기 입력칸 포커스가 빠지던 것(한글 조합 중엔 미룸), 헤더 알림 말풍선 「닫기」 겹침, 어두운 카드 위 버튼 강조 뒤집힘, 테마 라디오 화살표.

## 남은 것

- **R-BADGE-1 「내 차례」 상태 기호 색**: 같은 「!」 기호가 종류(질문·승인 파랑 / 경고 노랑 / 오류 빨강)마다 색이 달라 '같은 기호 = 같은 색' 에 걸린다(G-07·G-10f·G-17). 색을 하나로 할지, 종류마다 기호를 달리할지 사용자 결정 대기.
- 실측 xfail(test_console_ui_render.py 전체 실측 시험)은 위 6건이 0 이 되면 뗀다.
- 길잡이(docs/guide/harness-guide.html)는 기본 테마 문장만 고쳤다. 게시본 재게시는 미룬 일과 함께.
- 전체 실측은 `CONSOLE_UI_CHECK=1` 이 있어야 pytest 에서 돈다(약 8분). PR 검사에 넣을지는 나중에 정한다.
