# Cozy Office 디자인 정리 · 색 토큰화 · 여백 4배수 · 단추 통일 · 누르는 영역 (#1087, 2026-11-26)

## 배경

사용자 요청(2026-11-26): 웹 콘솔에서 테마를 벗어나는 색, 지켜지지 않은 간격 규칙, 들쭉날쭉한 단추를 모두 정리한다.
design studio(세션 design-skills-1126-03)가 범위를 Cozy Office(`data-theme="post"`) 밝게 · 어둡게로 정하고(Sauce 무변경),
규칙표 R1~R19 를 승인받아 잠갔다. 산출물: `design-skills/out/2026-11-26-console-design-cleanup/`
(`rules.md` 규칙표, `deviations.md` 어긋난 곳 목록, `draft.patch` 4화면 분량 시안, `review-notes.md` 시안 검토).
이 기록은 그 규칙표를 theme-post.css 에 구현한 것이다. 판 0.10.331, 새 소식 `whats_new.d/1087.json`.

## 한 일 (모두 `plugins/harness/console/static/theme-post.css`, 다른 static 파일은 무변경)

| 규칙 | 한 일 |
|---|---|
| R8~R12 단추 | 시안 패치를 적용한 뒤 끝에 붙어 있던 표식 블록을 기존 단추 절 자리에 합쳤다. 크기 두 단계(40/16/14 · 32/12/13), 누르는 것 모서리 10px, 보조 · 주 · 고른 보기 말씨. 화면별 단추 크기 규칙을 이기도록 이 절만 `:root[data-theme="post"]` 를 두 번 겹친다(절 머리 주석에 이유). 화면 규칙에 남아 있던 단추 padding 선언(`.po-compbar .pill.big` · `.tb-actions .pill.acc` · `.po-focus .qopt` · `.po-compbar .refbox` · `.ptop-theme`)과 옛 `.tool` 말씨 두 줄은 죽은 선언이라 지웠다 |
| R4 남색 카드 | 카드 토큰 `--card-bg`(밝게 #24304A · 어둡게 #2D364B) · `--card-ink` · `--card-ink-muted` · `--card-line`(#C9D0E0 · #AEB6C8) · `--card-pri-bg` · `--card-pri-ink`. 어둡게 `.ask` 바탕 덮어쓰기 줄은 토큰으로 대신해 지웠다. 카드 안 보조 단추 글자는 `color: inherit` 로 app.css `.ask` 의 #fff 를 받던 것을 `--card-ink` 로 |
| R1 · R2 색 | 직접 적은 색 78건을 모두 토큰으로. 같은 값이라도 어둡게에서 뒤집히는 기존 토큰(`--paper` · `--text` · `--pri` 등)에 기계적으로 잇지 않고, 지금 보이는 값을 지키는 토큰을 따로 두었다. 새 토큰: 역할 단추 올림 · 그림자(`--ok-hover` · `--ok-drop` · `--err-hover` · `--err-drop` · `--ask-hover` · `--warn-hover`), 그림자 · 가림막(`--shadow-paper` · `--shadow-float` · `--backdrop`), `--logo-bg` · `--warn-band-ink` · `--knob`, 사람 칸 `--av-*` 8개, 파일 종류 `--ext-*` 8개, 옛 낮 장면 `--sc-*` 11개. 어둡게 값: 카드 · 그림자 · 가림막 · 사람 칸만 따로 두고, 역할 채움 단추 · 파일 종류 · 로고 · 노란 띠 글자는 채움이 두 모드 같아 같은 값. 남은 직접 색은 드롭다운 화살표 data URI 안 색뿐이다(변수를 쓸 수 없음) |
| R3 공통 파일 색 | 23건 중 Cozy Office 가 이미 덮지 않은 것만 덮었다: `.ask` · `.ask .sub` 글자(#fff → `--card-ink`), `.crow.fail .mk` 글자(→ `--on-err`), `.sw::after` 손잡이(→ `--knob`). `.docs-pane` · `.dsheet table.sheet` · `.tagx.fail` · `.tb-fld` · `.tb-paper` · `.stepbar .step.done`(Cozy Office 는 `.po-sh` 안에서만 그림) 은 이미 덮여 있었다. `.tc-prev.tc-sauce` · `.tc-prev.tc-post`(설정 테마 고르기 카드)는 그 테마의 모습을 보여 주는 그림이라 R2 의 「그림 자체의 색」 예외, `.ly`(Sauce 입체 그림)는 Cozy Office 에서 숨겨져 있다. 색 값 단위 대조라 다른 요소의 #fff 가 함께 잡힌 것이다 |
| R5~R7 여백 | `deviations.md` 3절 180선언 + 촬영에 안 잡힌 theme-post.css 선언 36곳을 R7 법(가장 가까운 4의 배수, 같은 거리면 큰 쪽)으로. theme-post.css 선언은 제자리에서, app.css · trouble.css · attach.css 선언은 같은 선택자의 Cozy Office 규칙에 더하거나 파일 끝 새 절에 덮어썼다. 시안의 겹친 여백 줄은 위 결과와 대조해 지우고, 위 결과가 덮지 않는 줄만 새 절에 옮겼다(겹친 접두사 유지). 시안의 `.po-stream > [data-r]` 줄은 `:not(:empty)` 조건 없이 빈 칸에도 여백을 주어 지웠다(원래 선언을 제자리에서 고침). R6 예외: 2px, `.sr-only` · `.po-skip` 의 -1px, 사무실 장면 `.of-*`, 옛 낮 장면 이름표 `.po-tag` |
| R11 한 묶음 주 단추 하나 | 고칠 것 없음. `deviations.md` 6절의 G-16 `div.bad.q > div.acts` 2개는 서로 다른 카드 두 장(확인 못 함 「검사 다시 돌리기」, 막힘 「그렇게 고치기」)이 같은 경로 문자열로 묶인 것이다. 시험 콘솔 G-16 DOM 에서 카드마다 `.pill.dark` 가 하나씩임을 확인했다(app.js 2632~2647 도 카드마다 하나) |
| R19 누르는 영역 | `@media (pointer: coarse)` 에서 단추 · 아이콘 단추에 `::after` 를 44×44 이상(가운데 정렬)으로. 보이는 크기는 그대로. 대상 단추에 기존 `::after` · `position: absolute` 가 없음을 확인했다 |
| R17 확인 중 발견 | G-17(승인 요청) 390px 가로 넘침 45px — main 에서도 같았다. `.po-rmain` 격자가 열 너비를 정하지 않아 nowrap 세션 제목만큼 늘었다. `grid-template-columns: minmax(0, 1fr)` |
| 시안 결함 둘 | 시안의 보조 단추 올림(hover) 규칙이 `[data-color-role]` 를 빼지 않아 초록 승인 · 빨강 위험 단추가 올리면 크림색이 됐다 → 역할 단추 규칙도 같은 우선순위로 올려 올림 규칙 뒤에 둠. 시안의 transition 이 우선순위를 올려 「움직임 줄이기」(reduced-motion) 규칙을 이겼다 → 그 규칙도 같은 우선순위로 올리고, 보조 단추의 `.pill:not([data-color-role])` 선택자(한 단계 더 높음)도 목록에 넣었다. main 은 움직임 줄이기에서도 단추 transition 190건이 남아 있었다 |

## 지난 판정(#1084)과의 대조

판정표 원본은 Claude 아티팩트 「Cozy Office 판정표」 였다(이 저장소 · 트랜스크립트에 본문 없음, 2026-11-26 읽은 사본을 세션 스크래치에 둠).
'지금 그대로' 9개(A3 장면 사람 크기, B1 숫자 카드 줄, B2 왼쪽 메뉴 「오늘」 점, B3 덱 머리 이름, B4 덱 순서, B5 PR 한 건 여러 칸,
C1 390 정리 줄 네 줄, C3 단추 명사구, D2 요청 화면 큰 사람)는 문구 · 순서 · 칸 구성 · 장면 번들 · 등장 인물에 대한 판정이라 이번 변경이 뒤집는 것이 없다.
닿는 자리는 `.prail-badge` 바깥 여백(-18→-16), `.po-clerk` 바깥 여백(-6→-4), 390 정리 줄 간격이다(점 · 사람 · 문구는 그대로).

## 사용자 판정 (2026-11-26, 확정)

- 사람 칸 어둡게 값: **어두운 남색 유지**(규칙표 R2 를 따른 현재 구현 그대로)
- 28px: **허용**(R5 단계 목록에 28 을 더해 읽는다. 화면은 그대로이며 design-skills 의 규칙표 원본은 이 저장소 밖이라 고치지 않았다)
- 3회차가 찾은 걸러 보기 탭 간격(아래 「3회차 검증」 관찰 1): 질문에 「규칙을 지켜 무조건」 로 답해, 4의 배수 여백을 지킨 현재 상태를 유지한다(수정 없음). 간격을 이전 수준으로 되돌리려면 `.po-ftabs` 칸 안 padding 을 줄이는 구현 회차가 필요하다

아래는 판정 전 2회차가 올린 확인 항목 원문이다.

- 사람 칸 어둡게 값: `deviations.md` 는 사람 칸(`.po-av` · `.po-clerk`)을 theme-post.css 1172줄 주석(「사람 아바타 바탕은 낮 모습 그대로」)에 따라 고정으로 분류했지만, 규칙표 R2 가 「크림색으로 남는 이름표 · 아바타 칸은 어둡게 값을 둔다」 고 정해 R2 를 따랐다. 옛 낮 장면 이름표(`.po-tag`)는 그림 일부로 보고 고정. 되돌리려면 어둡게 블록의 `--av-*` 한 줄을 지우면 된다
- R5 목록(0 · 4 · 8 · 12 · 16 · 20 · 24 · 32 · 40)에 28 이 없지만 `deviations.md` 와 R17 확인 기준(4의 배수)을 따라 26 → 28 을 썼다(`.light` · `.tb-pbody` · `.ptop-pick` 등)

## 부품 종류 규칙 v3 반영 (2026-11-27, 디자인 스튜디오 인계)

사용자가 보고 「버튼이 구데기가 됐다」 며 반려한 뒤, 디자인 스튜디오가 부품 종류 규칙(버튼 · 선 · 그림자 · 칩 · 점선 · 이름표)을 만들고 시안 v3 를 사용자가 승인했다(2026-11-27 08:33 KST). 정본 규칙표: `design-skills/out/2026-11-26-console-ux-rules/rules.md`.

- 처음 본 화면은 옛 판이었다: 127.0.0.1:4873 서버가 0.10.309(플러그인 캐시)를 서빙 중이었다. 반영 뒤 서버를 작업 트리 판으로 다시 띄운다
- 종류별 규격: 주 버튼은 `--pri` 채움(그림자 없음), 보조 버튼은 베이지 선, 글자 버튼은 상자 없음, 칩은 높이 24px · 선 0, 알림 줄 · 이름표는 선 · 그림자 없음. 단단한 그림자는 사무실 장면 위 메모(`.po-memo`)와 장면 안 `.of-btn` 에만 남긴다
- 점선은 「아직 비어 있는 자리」에만 쓰고, 「확인 못 함」은 보라 실선으로 바꿨다(2026-11-19 「점선 = 확인 못 함」 약속을 사용자가 뒤집음)
- 반영: `theme-post.css` 끝에 v3 블록(표식 `design-studio ux-rules v3`)을 붙임. 남색 카드 안 못 누르는 버튼 바탕의 고정값 `rgba(255,255,255,.08)` 은 `color-mix(in srgb, var(--card-ink) 8%, transparent)` 로 바꿈
- 올리기 · 누르기 · 고른 상태에서 앞쪽 옛 규칙이 더 높은 우선순위로 그림자와 들림을 되살리는 자리(`.btn` · `.pill` 의 `:hover` 등, 승인 초록 버튼, 알림 줄 `:has(.nb-say:hover)`)는 같은 블록 끝에서 한 번 더 지움
- 홈 덱 카드(`post-home.js`): 접힌 카드의 「열기」 버튼을 머리 줄이 아니라 글 아래 `.po-dc-act` 로 옮김(맨 위 카드 본문 버튼과 같은 자리). 머리 줄 버튼용 CSS(`.po-dc-h .pill`)는 지움
- 확인(실제 저장소, `catalog.py --repo orig` + `kinds/check.py`): 아래 「v3 확인」 에 적은 값

## 확인

2회차(구현 세션) 스스로 점검. 3회차는 편집하지 않은 세션이 다시 쟀다(아래 「3회차 검증」).

### 3회차 검증 (편집하지 않은 세션, 2026-11-26): 통과

- 독립 측정 5벌(밝게 · 어둡게 · 손가락 기기 밝게 · 어둡게 · 움직임 줄이기 밝게) × 24화면 × 1440 · 390 = 240장 + HEAD 사본 밝게 48장. 넘침 · 콘솔 오류 · 단추 높이 40/32 밖 · 모서리 10px 밖 · 글자 14/13px 밖 · 4의 배수 아닌 여백(R6 예외 제외) · 누르는 영역 44px 미만 · 움직임 줄이기 단추 transition 모두 0(남은 16건은 사무실 번들 `of-btn`)
- HEAD 대비 높이 위반 326 → 0, 모서리 50 → 0, 4의 배수 아닌 여백 5126 → 0, G-17 390 넘침 1화면 → 0. 1440px 그림은 화면별 1~9% 픽셀이 바뀌고 390px 화면은 여백이 커져 2~5% 길어졌다
- Sauce 실패 줄: HEAD 에서 새로 만든 사본도 149줄, diff 없음. 콘솔 · 플러그인 시험 5개 파일 묶음 exit 0
- 관찰(실패 아님) 1: 왼쪽 목록 걸러 보기 탭 「나를 찾는 사람 N」 칸이 padding 8px 로 바뀌며 칸 사이 간격이 좁아짐(글자는 안 잘림, 1440 의 5화면). 2: `.pill.line.quiet-edge`(「여기서 계속」)는 HEAD 부터 테두리 · 그림자 없는 예외. 3: 어둡게 역할 알림 말풍선 `.nb-ic` 흰 바탕은 HEAD 와 같은 토큰 값
- 한계: 손가락 기기 「글자 잘림」은 `::after` 때문에 거짓 양성이라 판정에 쓰지 않았고, 어둡게는 눈으로 3장(G-09 · G-20 · G-11 390)만 봤다

- 시험 콘솔(checker/tests/console_mockup/fake_console) 24화면 × 1440 · 390 × 밝게 · 어둡게 96장 + 손가락 기기 흉내(`Emulation.setTouchEmulationEnabled` + `pointer: coarse`) 밝게 · 어둡게 96장, 모두 촬영 성공
  - 가로 넘침 0(손가락 기기 포함) · 콘솔 오류 0
  - 보이는 단추 높이 40/32 밖 0, 누르는 단추 모서리 10px 밖 0(R10 예외 · 카드형 · 사무실 번들 제외)
  - R6 밖 4의 배수 아닌 여백 0(남은 1건은 `.qgroup .acts .quiet` 의 `margin-right: auto` 계산값)
  - 한 부모 아래 채운 주 단추 둘 이상 0, 단추 글자 잘림 0(일반 포인터 기준)
  - 움직임 줄이기 흉내(`prefers-reduced-motion: reduce`) 48장: 단추 transition 0건(main 사본 190건)
  - 390 정리 줄(`.po-sum`, 지난 판정 「네 줄」): G-11 · G-24 모두 4줄 · 114px 로 main 사본과 같다
  - 손가락 기기에서 누르는 영역 44px 미만 0. 테두리 바깥 2px 를 `elementFromPoint` 로 찍으면 위 · 왼쪽 · 오른쪽은 모두 그 단추가 잡혔다. 아래쪽 140건은 40px 단추의 넓힌 영역이 정확히 2px 라 아래 경계(포함 안 됨)에 찍힌 측정 경계값이고, 32px 질문 보기 1건은 바로 아래 보기의 넓힌 영역이 잡힌 것이다
  - 남색 카드 단추 밝게 `#FFFCF6`/`#24304A`, 사람 칸 어둡게 바탕이 모두 어두운 값
- Sauce 시안 대조(`python -m checker.tests.console_mockup.check_console`, 24화면): main 과 실패 세부 줄이 정확히 같다(149줄, `diff` 없음, 종료 1 은 main 에서도 같음. 인계의 「22줄」 은 G-09 · G-05 두 화면만 돌린 수)
- 시험: `test_plugin_version` · `test_plugin_layout` · `test_plugin_version_overlap` 337 passed · 2 xfailed, `test_web_console` · `test_web_console_ui` 1593 passed · 2 skipped(아래 시험 고친 뒤). 나머지 `checker/tests` 전체 4690 passed · 18 skipped · 2 xfailed. `test_web_console_ui::test_post_theme_css_stays_under_data_theme_post` 가 `:is(…)` 안의 쉼표를 선택자 경계로 읽어 실패 → `:is()` 를 풀어 선택자마다 접두사를 붙였다. 옛 값을 문자열로 고정하던 시험 6개(`nb-bubble` 올림 채움 대비, `.ext-docx` 색, 한도 확인 주 단추 묶음, MCP 띠 글자 대비, `.lcmd + p` 10px, 왼쪽 메뉴 띠 `4px 4px 6px`)는 지키려는 뜻(대비 4.5:1, 주 단추와 같은 규칙)을 그대로 두고 토큰을 풀어 읽거나 새 단계 값으로 고쳤다(`checker/tests/test_web_console_ui.py`)
- 위임한 여백 작업은 전후 사본을 선언 단위로 비교해 padding · margin · gap 밖 속성 변경 0 을 확인했다. 보고서에 「더했다」 고 적힌 `.tag` · `.chip2` · `.tb-sym` · `.tb-fld` · `.dsheet` 셀 · `.n3` 여백은 실제로 없어 직접 더했다

### v3 확인 (2026-11-27, 실제 저장소 작업 트리)

- `catalog.py --repo orig` 밝게 · 어둡게 각각 24화면 × 1440 · 390 = 48장 모두 성공, 요소 2559개, 콘솔 오류 0. `kinds/check.py`: 종류 없음 0, 규격 어긋남 0, 단단한 그림자는 `.po-memo`(4) 뿐(장면 안 `.of-btn` 은 이 목록에 안 잡힘)
- 시험: `test_web_console` · `test_web_console_ui` · `test_plugin_version` · `test_plugin_layout` · `test_plugin_version_overlap` 묶음 exit 0
- 서버: 127.0.0.1:4873 이 0.10.309(플러그인 캐시, pid 12111, 2026-11-17 부터)였다. 끄고 작업 트리 서버로 다시 띄워 `/api/health` version 0.10.331 을 확인했다
- 한계: 올리기 · 누르기 상태의 그림자는 렌더한 화면에 없어서 측정하지 못했고 선택자 우선순위로만 막았다. `work/unrendered.md` 의 렌더되지 않은 변형 169개는 소스의 점선 · 단단한 그림자 선언을 훑어 확인했을 뿐 화면으로 렌더해 보지 않았다. 어두운 모드 크림 주 버튼의 눈 확인은 사용자 몫이다

## 남은 화면 문제 v4 반영 (2026-11-27, 디자인 스튜디오 인계)

- 인계: 스튜디오 `out/2026-11-27-console-ux-leftovers/{handoff.md,rules.md,v4.patch}`. 사용자 승인 관문 3번(의도 · 규칙표 · 시안)을 거쳤다
- **색 변경(결정 뒤집음)**: 주 버튼 · 왼쪽 위 로고 사각형(`.prail-mark`) · 켠 스위치를 빨강 `#C73E31`로 바꿨다. 2026-11-19 「로고는 하늘색」 결정(9fced85, #1084 · #1085)을 뒤집는 변경이고, 사용자가 이 사실을 안내받고 골랐다. 헤더 로고 바탕(`.brand-logo`, `#24304A`)과 로고 그림 파일은 그대로다. `--brand` 토큰(하늘색)도 그대로 둔다
- 패치 `v4.patch` 적용(4파일): `theme-post.css` 끝에 v4 블록(색 · 여백 · 간격 · 넘침 · 한 줄 정렬), `app.js` 알림 버튼 아이콘 menu → bell, `post-pipeline.js` · `post-pipeline.css` 「뺐어요」 안내를 「파이프라인에 넣지 않은 폴더 N곳」 묶음으로 교체
- 헤더 톱니는 넣지 않았다(왼쪽 메뉴 맨 아래 「설정」이 이미 있음)
- 작은 창(PiP)은 패치로 안 고쳐져서 `static/post/office/office-post.js` 번들(CSS 문자열 + `drawList`)을 직접 고쳤다: 장면 버튼 한 벌(높이 38px · 선 1.5px · 그림자 `0 2px 0` · 고른 상태는 바탕만 · 숫자 원 한 색), 도구 줄을 창 가장자리에서 16px, 목록 구분선 1px 실선, 「쉬는 중」 위 점선 → 1px 실선, 카드를 `li > div.of-card > (button.of-row, button.of-pill)` 로 바꿔 「가서 확인하기」를 카드 안으로(주 버튼 빨강 · 그림자 없음), 카드에 `st-<상태>` 클래스(확인 못 함 = 보라, 막힘 = 오류색), 작은 창 밖으로 나갔을 때 패널에 남는 `.bh-office-away` 버튼은 포인트가 아니라 보조 버튼으로. **이 번들의 원본 소스는 다른 저장소이므로 같은 변경을 거기에도 넣어야 다음 빌드에서 사라지지 않는다**
- 시험 고침: `test_post_fx_and_dark_rules_are_post_only`(어두운 토큰 블록 수를 줄 맨 앞 한 곳으로 한정), `test_post_colors_are_assigned_by_role` · `test_cozy_diorama_bundle_wired_to_memo`(11-19 「#C73E31 없음」 고정을 새 결정에 맞춤)

## 남은 것

- 판 번호 0.10.331: 판정표 아티팩트에 「고쳤어요(0.10.331)」 라는 다른 작업 표기가 있으나 이 저장소의 브랜치 · 워크트리 · 열린 PR 어디에도 0.10.331 이 없었다(2026-11-26). 먼저 병합되는 쪽이 판을 갖고, 늦은 쪽이 판을 다시 매긴다
- 길잡이: 스킬 · 규칙 · 훅 동작 변경이 아니라 판 표기만 고쳤다. 병합 뒤 아티팩트 다시 올리기는 `docs/guide/README.md` 절차

## origin/main 병합 (2026-11-28)

main 의 UI 작업(2026-11-20, 토큰 · 부품 · 실측 검사)을 바탕으로 두고 v5 결정을 다시 얹었다. 겉모습이 부딪히는 곳은 v5 가 이기고, 구조(토큰 이름 · `ui.js` 부품 · `data-ui`)는 main 을 따랐다.

- 남색: 사용자 결정(2026-11-28)대로 주 색을 남색으로 되돌렸다. v4 의 빨강(`#C73E31`)은 테마 CSS · 사무실 번들 · 주 색 값에서 모두 걷어냈다(오류 빨강은 유지).
- 그림자: `tokens.css` 의 `--sh-btn` · `--sh-card` 를 `none`, `--sh-pop` 을 `0 8px 24px rgba(36,48,74,.12)` 하나로. `--line-w` 1.5px, `--c-neutral-line` 밝게 `#B9A98C` · 어둡게 `#4A5570`.
- 부품: `ui.js` 에 `ComboBox`(직접 그린 고르기 칸, R14~R17)를 넣고 app.js · trouble.js 가 그것을 쓴다. 화면에 보이는 기본 `select` 0.
- 규칙: `UI_RULES.md` 의 v5 와 반대인 문장(버튼 바닥 그림자 · `--sh-btn` · `--sh-card` · `--line-w: 1px` · 컨텍스트/기억 용어)을 v5 값으로 바꾸고 그 줄에 2026-11-28 사용자 결정 표시를 달았다.
- 검사: `scripts/check_console_ui.py` 위반 0. 실측 `test_console_kinds.py` 12 통과. `kinds.json` 에 `ui-segment` · `modal-x` · `ui-option` · `ui-row-button` 배정을 더했다.
- 시험: 옛 값을 고정한 단언은 지키려는 뜻(그림자 0, 남색, 12px/400, 토큰 값)을 유지한 채 병합 결과 값으로 고쳤다.

## 병합 의도 대조 2회차 (2026-11-28)

잣대는 핸드오프 `.claude/handoff/2026-11-28-console-v5-final-check.md` 의 「사용자 의도」 다섯 줄, design studio v3 · v4 · v5 규칙표(v5 R7 은 남색으로 뒤집음), 병합 뒤 `UI_RULES.md` 다. 1회차가 W5 보고와 스크린샷 4장에 기댄 것을 넘어, 세 판(기준 9fced85 · 우리 af8fb92 · main 7c92f3b)과 병합 5747c0e 를 기계적으로 대조했다.

- 대조 방법
  - 양방향 diff 와, 두 쪽에 모두 있는데 병합에 없는 줄(`sort -u` + `comm`) · 선택자(CSS 를 선택자 집합으로 풀어 비교)
  - theme-post.css 선언 단위 대조(DeepSeek 수집 표 A · B · B-빨강 · C)
  - 데모 콘솔 probe: 설정 상자 안 요소 129개의 사각형 · 선 · 바탕 · 글자를 main 과 병합 판에서 밝게 · 어둡게 × 1440 · 390 으로 뽑아 diff, Sauce 세 화면의 `select` 목록, 알림 말풍선 밑줄, 팀 기록 고르기 칸 글자

| 의도 | 확인 방법 | 결과 | 고친 것 |
|---|---|---|---|
| 1. 플러그인 미적용 정리는 우리 것 | `.claude/settings.json` · `.githooks/` 부재, `git grep -I 'githooks\|enabledPlugins'` | 살아 있음. 남은 참조는 CLAUDE.md 안내문 · `scripts/install-hooks.sh`(기존) · Project Repository 스캐폴드뿐 | 없음 |
| 2. 구조는 main | 공통 줄 · 선택자 소실 대조 | 두 쪽 모두에 있던 것 중 병합에서 빠진 것 셋: 좁은 폭 `.n3` 격자, `#brief::placeholder`(병합이 `#brief: :placeholder` 로 깨뜨려 규칙 전체가 버려짐), 입력칸 초점(main 의 `--line-w-2` · `--c-focus` · 2px 대신 기준 값) | 셋 다 main 값으로 |
| 2. 구조는 main (Sauce) | Sauce `/troubles` · `/new` · 세션 화면 probe | W5 가 Sauce 까지 ComboBox 로 바꿔 R-SAUCE-1 을 어겼다(새 작업 세 칸, 세션 권한 모드, 팀 기록 걸러 보기 두 칸). trouble.css 의 `.tb-sel` · `.tb-selnat` 두 줄도 빠졌다 | Post 만 ComboBox, Sauce 는 main 의 기본 `select` 그대로. 고친 뒤 Sauce 세 화면의 `select` 목록이 main 과 같음 |
| 2. 구조는 main (부품 CSS) | ui.css diff, 실측 `test_console_kinds.py::test_R1_R2_border` | 노랑 배너 위 버튼 선의 main 3:1 고침(`--c-warning-on`)이 `--c-neutral-line` 으로 바뀌었다. 처음엔 main 값으로 되돌렸으나, 실측 시험이 v5 R1(보조 버튼 선은 `--bd`)과 어긋난다고 잡았다(세션 · G-18 화면 8건). v5 가 정한 자리라 결함이 아니다 | v5 값으로 두고, 위 주석이 「남색」 이라 적은 모순만 고침. 배너 위 대비는 선 대비 질문에 합침 |
| 2. 겉모습은 v5 (용어) | v5 규칙표 6절 · 접수 기록, `UI_RULES.md` R-COPY-3, main 검사기를 병합 판에 실행 | v5 가 정한 것은 사용량 표시 「기억 31%」 · 「기억 3만」 뿐이다(R18~R20, 접수 「작은 회색 숫자 기억 31%」). W5 는 규칙 행 · 검사 항목 · 시험을 통째로 「기억」으로 뒤집었고 Sauce 링 title 도 바꿨다. 되살린 검사 항목은 사용량 표시 3곳(`app.js` 의 「기억 N%」 글자 · title, `post-pipeline.js` 카드)을 잡았다. 처음에 「main 검사기를 병합 판에 돌리면 위반 0」 이라고 본 것은 스크래치패드 경로에서 돌린 검사기가 저장소를 읽지 못한 측정이었다 | main 의 행 · 검사 항목 · 시험 단언을 되살리고, 검사 항목에 「기억 {}%」 허용 패턴, 행에 표시 예외, 정적 시험에 예외 단언. Sauce 링 title 「컨텍스트」 |
| 2. 겉모습은 v5 (규칙 글) | `UI_RULES.md` 와 CSS 대조 | 작은 버튼 글자(CSS 13px, 글은 12)와 아이콘 버튼 모서리(CSS `--r-md`, 글은 `--r-pill`)가 CSS 보다 늦었다 | 두 행을 v5 값으로, 2026-11-28 사용자 결정 표시 |
| 2. 덱 접힌 카드 | 기준 · main · v3 인계 대조 | 기준(11-19 16:43)의 머리 줄 「열기」를 v3 인계가 「글 아래로」 옮기라 했고 W5 가 그렇게 뒀다. 그런데 main 8c8aa89(11-19 21:25)가 사용자 결정으로 단추를 없애고 줄 전체를 누르게 바꿨다. v3 는 이 결정이 없는 기준에서 만든 지시다 | main 판으로 되돌림(J · K, `.po-dc[role="button"]` CSS 는 이미 살아 있었음). studio 확인 질문에 올림 |
| 3. 주 색 남색 | 표 B-빨강 12행, 정적 `#C73E31` 검색, 스크린샷 | 12행 모두 주 색 토큰(`--pri` 계열 · `--accent-line` · `.prail-mark`)이고 오류 빨강이 딸려 간 자리 0. 「검사 실패」 말풍선 빨강 유지 | 없음 |
| 4. 설정 화면은 main 고침 | 설정 상자 요소 129개 diff(밝게 · 어둡게 × 1440 · 390) | 겹침 셋: v3 고르기 블록의 `.swrow` 가 토글 줄을 안쪽 여백 0 의 상자로 감쌈, 같은 블록이 고른 라디오 · 테마 카드 글자를 600 으로 올림(바탕은 ui.css 가 이겨 v3 의 연한 바탕도 main 의 400 도 아닌 섞인 상태), 우리 쪽 `.more` 일괄 여백이 「AI 모델 · 생각 깊이」 접기 칸만 16px 밀어 다른 줄과 어긋남. v3 규칙표는 라디오 · 스위치를 고르기 버튼에 넣었지만, main 이 설정 화면을 부품으로 바꾼 뒤(b163a25)를 모르는 기준에서 정했다 | v3 블록(밝게 · 어둡게)에서 `.radio` · `.swrow` · `.theme-card` 21줄을 빼고 `.setbox .more` 여백 0. 고친 뒤 남은 차이는 v5 줄(카드 그림자 0, 1.5px 선 색, 버튼 바닥 그림자 0)과 판 번호뿐 |
| 4. 알림 말풍선 | probe 로 밑줄 요소 수집 | v3 정리 블록의 `.nb-bubble .nb-line` 밑줄이 헤더 말풍선 글에 걸렸다. v4 5절 「알림 줄의 내용 글에는 밑줄을 두지 않는다」 와 main 주석이 같은 목표 | 규칙을 지움. 밑줄 요소 0 |
| 5. 사무실 장면 | `office-post.js` main 대비 diff | 번들 `office-post.js` 를 직접 고친 것(그림자 0, `--of-pri` 남색 밝게 #24304A · 어둡게 #F3EEE3)이 살아 있다. 그 밖에는 v4 값(좁은 폭 `.of-btn` 38px, 도구 줄 16px, `.bh-office-away` 선)뿐이다. main 이 뺀 작은 창 세션 목록은 되살리지 않았다 | 없음 |

- 11-26 항목 생존: `@media (pointer: coarse)` 1곳, `prefers-reduced-motion` 3곳, `.po-rmain` `minmax(0, 1fr)` 그대로
- `test_web_console_ui.py` 의 main 대비 단언 변경은 v5 값(그림자 0, 남색, 기억 글자, 톱니 R8)으로 설명되지만 둘은 아니었다. smoke 시험은 `bh-theme: sauce` 로 돌아서(`_smoke` 의 `__ls`), W5 가 고친 새 작업 · 세션 화면의 `<span.ptop-combo>` 단언은 Sauce 가 ComboBox 로 바뀐 결함을 고정하고 있었다. main 의 `<select.ui-field.input>` · `<select.input>` 단언으로 되돌렸다. Post 의 ComboBox 는 `test_console_kinds.py` 가 화면에서 잰다
- 새 소식 `whats_new.d/1087.json`: 「「열기」 버튼은 글 아래로 옮겼고」 와 「그림자는 사무실 장면 위 메모와 장면 버튼에만」 두 문장이 사실과 달라 고쳤다
- 앞 절 「origin/main 병합」 에서 뒤집힌 것: 「화면에 보이는 기본 select 0」 은 Post 에서만 참이다(Sauce 는 main 의 기본 select). 「컨텍스트/기억 용어를 v5 값으로」 는 사용량 표시만 v5 이고 나머지는 main 의 「컨텍스트」 로 되돌렸다
- `UI.Select` 는 Sauce 의 새 작업 세 칸이 다시 쓴다. 다음 회차에서 죽은 코드로 지우지 않는다
- 시험(첫 `/verify` 가 「고친 동작을 지키는 시험이 없다」 로 되돌려 더함): `test_web_console_ui.py` 끝에 다섯 개(`#brief::placeholder` 와 선택자 안 「: :」 0, 좁은 폭 `.n3` 격자, `.setbox .more` 여백 0 과 v3 블록의 설정 부품 0, 알림 줄 밑줄 0, 덱 접힌 카드 줄 누르기), Sauce 새 작업 기본 select 3개 · 세션 화면 ComboBox 0, 정적 시험의 「기억 N%」 예외. 양성 대조: HEAD 스냅샷에 고친 시험 파일만 넣으면 7개 모두 실패, 고친 트리에서는 모두 통과
- 결과: 네 파일 묶음 1656 passed · 2 skipped(Windows 셸 링크 둘), `check_console_ui.py` 위반 0 · 경고 328. 한 번은 `test_console_kinds.py` 의 화면 수집 픽스처가 `IndexError: list index out of range` 로 10 errors 를 냈고, 단독 실행(12 passed)과 같은 명령 재실행에서는 재현되지 않았다. 병렬 수집이 흔들리는 시험이라 다음 회차(규칙 위반 검사)에서 원인을 본다
- Sauce 전체 화면 대조(커밋 뒤 추가): body 아래 모든 요소의 계산된 스타일을 main 7c92f3b 와 HEAD 에서 11화면(`/` · `/new` · `/troubles` · `/settings` · `/docs` · `/pipeline` · 세션 5개)에서 1440 밝게와 390 어둡게 두 조합으로 비교했다. 두 조합 모두 차이는 판 글자(0.10.334 → 0.10.335)와 데모 시각(1분 차이)뿐이다. 「요약해서 계속하기」 단추는 데모 화면에 나오지 않아 이 비교에 잡히지 않았다
- 「요약해서 계속하기」 단추(고치지 않음): 병합 판은 main 의 `Button({ variant: 'secondary', size: 'sm', ... })` 에서 `size` 가 빠져 있다. 우리 쪽은 `h('button')` 이었다. Sauce 는 `data-size` 규칙이 모두 Post 범위라 그대로다. 처음에는 잃어버린 main 줄로 보고 `size: 'sm'` 을 되돌렸는데, `test_console_kinds.py::test_R6_R9a_button_height_radius` 가 기억 배너 같은 줄의 「요약해서 계속하기」 32px · 「계속하기」(`mem-stay`, main 에서도 기본 크기) 40px 을 4건 위반으로 잡았다. v5 R6 「같은 줄 버튼은 같은 높이」 를 따른 결과라 병합 판을 그대로 두고 되돌림을 취소했다. 이 자리는 그 시험이 지킨다

- 가드 시험(200506a 에서 고침): `test_pr_author_guard.py::test_DELIVER_푸시가_남의_PR_브랜치면_거부한다` 는 이 브랜치에서 실패했다. 가드 `enabled_plugin_guard.check_push` 가 실제 저장소에서 origin/main 공통 조상과 HEAD 의 `.claude/settings.json` 을 비교하는데, 우리 쪽 af8fb92 가 의도 1번대로 그 파일을 지워서 「enabledPlugins 가 빠진다」 거절이 작성자 검사보다 먼저 나온다. 시험이 cwd 를 임시 저장소로 주지 않는 것이 원인이다. (뒤집힌 판단, 같은 날 고침) 처음에는 「main 에 병합되면 풀린다」 고 보고 남겼다. 그런데 `-x` 없이 다시 돌리자 같은 파일에서 14건이 같은 거절 문구로 실패했고, PR 검사(`checker.yml`)는 `fetch-depth: 0` 으로 origin/main 을 받아 전체 시험을 돌리므로 PR 에서도 그대로 빨간불이 된다. 병합 전에 막히니 「병합 뒤 풀린다」 는 성립하지 않는다. 그래서 이번 회차에 `_guard` 도우미를 원격 없는 빈 임시 저장소에서 돌리게 고쳤다(같은 파일의 `test_DELIVER_푸시_현재_브랜치_PR_도_본다` 가 이미 쓰는 방식). 원격이 없으면 `_base_ref` 가 기준 없음으로 통과시킨다

### 고치지 않고 남긴 것(studio 질문 · 다음 회차)

- 선 대비: v5 R2 의 선 색 #B9A98C(밝게, 바탕 대비 약 2.25) · #4A5570(어둡게, 약 2.01)은 R-A11Y-1 「경계 3:1」 과 부딪힌다. main 은 라디오 · 입력칸 · 입력 상자 선에 3:1 토큰(`--c-line-strong` 등)을 썼다. 실측 검사는 `CONSOLE_UI_CHECK=1` 없이 skip 이라 통과 근거가 없다
- main 실측 검사(`checker/tests/console_ui/rules.py`)는 v5 와 맞춘 적이 없다. 버튼 「바닥 그림자 없음(모든 버튼에 있어야 함)」(246줄), 비활성 그림자(281줄), 경계 3:1 을 그대로 잰다. 다음 회차(규칙 위반 검사)에서 스위치를 켜고 돌린다
- 왼쪽 메뉴 맨 아래 「설정」 과 헤더 톱니가 둘 다 있다(v5 R8 은 톱니만 정함)
- 헤더 톱니는 `IconButton` 이 아니라 링크다(R-BTN-6). `ICON_MEANINGS` 에 `gear` 와 `settings` 가 같은 뜻으로 둘 있다
- 「기억」 · 「컨텍스트」 앱 전체 통일(지금은 사용량 표시만 「기억」)
- 덱 접힌 카드: v3 인계(「열기」 를 글 아래로)와 main 의 사용자 결정(줄 전체 누르기, 11-19) 중 main 으로 되돌렸다. 확인만 받는다
- 설정 「AI가 묻는 범위」 라디오 카드 폭이 서로 다르다(main 에도 있음)
- 설정 화면의 라디오 · 토글 줄 · 테마 카드: v3 규칙표는 이것들을 「고르기 버튼」(고르면 연한 바탕)으로 정했는데, 사용자 의도 4번(설정 화면은 main 이 고친 것)에 따라 main 모양으로 뒀다. v3 결정을 뒤집은 것이라 확인을 받는다
- 팀 기록 고르기 칸 글: 우리 쪽 v5 칸은 「전체」 만 보였고 main 의 기본 칸은 「프로젝트 · 전체」 처럼 칸 이름을 같이 적었다. Post 칸에 main 의 글을 넣었으니(보이는 이름이 곧 칸 이름) 두 쪽 중 하나를 고른 것으로 보고 확인을 받는다
- 설정 화면은 기본 상태만 129개 요소로 대조했다. 마우스 올림 · 누름 · 초점 상태는 재지 않았다
- 새 소식 다섯째 문장 「작은 창은 「가서 확인하기」 버튼을 카드 안으로 옮기고」 의 근거를 우리 쪽 diff 에서 찾지 못했다(그 버튼 배치를 바꾼 줄 0). 다음 회차에서 작은 창을 열어 보고 틀리면 문장을 고친다(3회차에서 풀림: main 대비 JS · CSS · 번들에 배치를 바꾼 줄이 없어 그 구절을 지웠다. 「규칙 위반 검사 3회차」 의 「새 소식」)
- 사무실 좁은 폭 장면 버튼 38px(v5 R6 은 40 · 32 두 단계)
- 좁은 폭 `.n3` 격자는 데모 데이터에 처음 화면이 없어 화면으로 재지 못했고 CSS 줄로만 확인했다

## 규칙 위반 검사 3회차 (2026-11-28)

잣대는 v5 규칙표(R7 은 남색으로 뒤집음), v5 가 유효로 둔 v3 종류 표와 v4 여백 · 줄 목록 절, 병합 뒤 `UI_RULES.md` 다. 두 실측 검사기(main 의 `checker/tests/console_ui`, 우리 쪽 `checker/tests/console_kinds`)와 시안 대조(`checker/tests/console_mockup`)를 선택 실행 스위치까지 켜고 돌렸다.

- 시작 상태: HEAD 9cc346e 에서 검사기 A(`python -m checker.tests.console_ui.check`)를 처음 켜자 381건 측정 · 측정 못 함 0 · 위반 2338줄이었다. 같은 검사기로 main 7c92f3b 를 재면 위반 0 이라, 위반은 전부 우리 쪽(v5 작업 · 병합)에서 생겼다
- 사무실 번들 `post/office/office-post.js` 를 직접 고친 것(그림자 0, `--of-pri` 남색 밝게 #24304A · 어둡게 #F3EEE3)은 이 회차에서 건드리지 않았다

### 위반 모양별 판정

| 위반 모양 | 근거 | 처리 |
|---|---|---|
| 버튼 「바닥 그림자 없음」 · 비활성 「그림자 없음」 | v5 R3(그림자 0), UI_RULES R-BTN-1 · R-BTN-2 | 검사기 A 를 뒤집음: 그림자가 있으면 위반 |
| 작은 버튼 글자 12 → 13 | v5 R6 | 검사기 A, UI_RULES R-TYPE-1 버튼 글자 문장 |
| 카드 제목 16 / 600 | v5 R11 | 검사기 A 에 16 / 600 / 1.4 허용, 줄높이를 정하지 않아 1.6 을 물려받던 `.eb` 제목 네 곳은 화면에 `--t-heading-lh`(1.4) |
| 카드 안 글 시작 20px | v4 2절(안쪽 여백 16 · 20 · 24) | 검사기 A |
| 숨긴 값 원천 `select.ptop-pick`, 고르기 칸 단추 | v5 R14(직접 그린 고르기 칸) | 검사기 A 의 입력칸 · 대비 · 버튼 규칙에서 뺌(aria-hidden 이면서 2px 이하일 때만). 고르기 칸은 검사기 B 의 combo 종류가 잰다 |
| 숫자 원 왼쪽 18px | v5 R9(위 · 오른쪽 4px, 왼쪽은 계산값) | `measure.js` 의 반대쪽 판정을 왼쪽 · 위에도 대칭으로 |
| 알림 말풍선 「닫기 구분선 없음」 | v3 종류 표(알림 줄 · `.nb-x` 는 선 0) | 검사기 A 를 뒤집음: 닫기 부분에 선이 있으면 위반 |
| 입력칸 · 버튼 경계 대비 3:1 미만(선 색이 정확히 #B9A98C · #4A5570 인 것) | v5 R2 와 R-A11Y-1 충돌 | studio 질문. 그 묶음만 `test_console_ui_border_contrast_v5_r2`(xfail strict), 나머지는 0 단언 |
| 「찾기」 · 「이 단계 건너뛰기」 등 글자 버튼에 상자 · 채움이 남음 | v3 종류 표, v5 R9a | 화면: 글자 버튼 블록이 `ui.css` 의 `.ui-btn` 겹침 선택자에 지고 있었다. `#app` 을 붙여 이기게 하고 「찾기」 모서리 8px(근거 없는 ui-allow)를 `--r-md` 로. 올리면 `--surface` 바탕이되, 남색 질문 카드(`.ask`) · `[data-surface="inverse"]` 위에서는 크림 글자가 묻혀 바탕을 투명으로 둠(studio 확인 항목) |
| 홈 「보기」 13/400, 세션 줄 상태 기호 14px · 9px, 입력칸 좌우 16, 기억 배너 버튼 위 간격 20, `.tile2` 여백 16 · 20 두 벌, refbox 줄높이 1.3 | R-BTN-1 · R-BADGE-1 · R-FORM-1 · R-BTN-3 · R-LAYOUT-3 · R-TYPE-1 | 화면: 600, 우리 쪽이 더한 14px 줄 삭제(main 18px), 좌우 12, 묶음 여백 4(배너 줄 간격 12 와 합쳐 16), 20 한 벌, `--t-body-lh` |
| 보조 버튼 · 누르는 카드 올림에 선이 그대로 | v5 R5, v3 「누르는 카드: 올리면 남색 선」 | 화면: refbox · `.kind` · `.folder-opt`(빈 자리 · 고른 것 제외) · `a.po-pl-req` 올림 선 `--text` |
| 탭 · 걸러 보기 선 0(바깥 상자에만 선) | v3 종류 표 · v5 R9a 문장은 탭마다 선, 승인된 v5 시안 · 기준 판 9fced85 는 바깥 상자에만 선 | studio 질문. 높이 32 는 `test_R9a_tabs_32` 엄격, 선 · 모서리는 `test_R9a_tab_border_radius`(xfail strict) |
| 고른 선택지(`.qopt`)가 남색 채움 | v3 「고르면 연한 남색 바탕」 과 main R-STATE-1 「선택지는 `--c-selected-bg` + `--c-selected-line`」 충돌 | studio 질문. 지금 화면은 main 쪽. `test_v3_select_pressed_soft`(xfail strict) |
| 설정 화면 라디오 · 토글 줄 · 테마 카드 · 크기 칸 | 2회차에 사용자 의도 4번으로 main 모양을 둠 | `test_v3_select_settings_border_radius`(xfail strict), 2회차 studio 질문 그대로 |

- 배정을 바로잡은 것(화면은 그대로): 홈 「내 세션」 줄 `a.po-ssa` 와 팀 기록 `.tb-page a.rec` 는 v3 「이동 줄」 · v4 34줄 「줄 목록은 줄마다 상자를 두지 않는다」 에 따라 navrow, 메모 「다음」 `po-memo-next` 는 main 에서도 `UI.Button({ variant: 'secondary' })` 라 보조 버튼, `ui-option.textbtn` 은 글자 버튼, `label.pickrow` 안 체크 상자는 표식, 파이프라인 요청 줄 `a.po-pl-req` 는 누르는 카드(`.turn` · `.blocked` 는 상태 카드)
- (뒤집힌 판단, 같은 회차) 처음에는 `.tb-page .rec` 를 v3 「누르는 카드」 로 보고 구분선을 1.5px `--bd`, 올림 선을 남색으로 바꿨다. 그 블록이 v4 34줄(기록 줄은 줄 사이 1px 구분선)을 따른 것임을 확인하고 HEAD 값(1px `--bd2`, 올리면 `--soft` 바탕)으로 되돌렸다. v3 종류 표의 `.rec` 는 v4 이전 카드 모양을 가리킨다

### 리더가 스크린샷에서 본 의심 셋

- 알림 숫자 원: 종 버튼 `[1328, 9.5, 40, 40]` 안 `[1347, 14.5, 16, 16]`, 버튼 선 1px 을 뺀 안쪽 경계에서 위 · 오른쪽 정확히 4px. 위반이 아니다. 다만 검사기 B 의 R9 는 부모 사각형 ±1px 만 봐서 테두리에 걸쳐도 통과했다. 안쪽 경계 · 4px · 높이 16 · 글자 10/600 · 모드별 색과, 숫자 원이 1건 이상 수집됐는지(데모 24건)를 단언하게 고쳤다
- 왼쪽 메뉴 「설정」(`a.prail-item`)과 헤더 톱니(`a.ptop-gear.pill`)가 둘 다 `/settings` 로 간다. v4 6절이 이 중복 때문에 헤더 설정을 뺐고 v5 R8 이 톱니를 되살렸다. 왼쪽 메뉴를 뺄지는 어느 규칙표에도 없어 studio 질문 그대로
- 「AI가 묻는 범위」 라디오 카드 폭 326 · 213.6 · 223.7px(`div.radios` flex 에서 글 길이만큼). 폭을 정한 규칙이 없어 studio 질문 그대로. 시험이 못 잡은 이유도 규칙이 없어서다

### 검사기 B 에 더한 것

- v3 글자 버튼 · 이름표 · 알림 줄 상자 없음, v5 R5 보조 버튼 올림 · 누름, 누르는 카드 올림 남색 선, 고르기 칸 선 · 바탕(R14), 탭 아닌 고르기 버튼 선 · 모서리, 상태 카드 · 남색 카드 선 굵기(전에는 `BORDER_KINDS` 에 없어 분기가 닿지 않았다), 고른 상태(`sel`)는 R-STATE-1 의 남색 선을 받음
- 수집 정확도: 요소 순번 `seq` 로 기본 · 올림 기록을 같은 요소끼리 맞춤(잘린 경로가 겹쳐 비활성 쌍둥이와 견주던 거짓 위반), 상태를 강제하기 전 전이를 꺼 중간값을 재던 거짓 위반 296건 제거, 초점 상태에 `focus-visible` 도 강제
- 1.5px 선: `deviceScaleFactor` 2 로 재도 계산값이 1px 이라 1px 도 1.5px 값으로 받는 판정을 유지했다(주석을 사실에 맞게)
- W5 배정 넷: `ui-segment` · `modal-x` · `ui-row-button` 은 높이 36 · 선 3px · 그림자 · 모서리 4px 망가뜨림을 모두 잡았다. `ui-option` 은 그림자만 잡아서 탭 아닌 고르기 버튼 검사를 더했다

### 흔들리던 `IndexError`

- 원인: `checker/tests/console_mockup/cdp.py` 의 `Browser._start` 가 `DevToolsActivePort` 파일이 생기자마자 읽어, 브라우저가 내용을 쓰기 전이면 빈 문자열을 쪼개다 `IndexError` 가 났다. `test_console_kinds.py` 는 화면 수집을 병렬로 띄워서 가끔 이 순간에 걸렸다(2회차 10 errors, 3회차 15 errors 한 번)
- 고침: 같은 마감 안에서 첫 낱말이 숫자일 때까지 다시 읽고, 끝내 비면 「브라우저 디버그 포트 파일이 비어 있음」 `RuntimeError`(검사 못 함). 같은 종류인 `pages[0]` 도 「브라우저 페이지를 못 받음」 으로. `test_cdp_start.py` 3개(옛 읽기 방식의 `IndexError` 재현 포함). 고친 뒤 `test_console_kinds.py` 를 잇달아 두 번 돌려 오류 0

### 시안 대조

- 대조기가 테마를 정하지 않아, 기본 테마가 post 로 바뀐 6ac5f2d(11-20)부터 Post 화면을 Sauce 시안과 견주고 있었다. 재기 전에 `bh-theme=sauce` 를 걸게 고쳤다
- 건 뒤에도 24화면 149줄이 다르다. main 7c92f3b 사본에 같은 수정을 넣어 돌리면 줄 단위 차이 0 이라 main 에서부터 있던 차이다(Sauce `--bg` #131a19 와 시안 rgb(19, 35, 34) 등). `known_diffs.json` 에 고정하고, 새 차이는 `test_console_mockup_no_new_diffs` 가 엄격하게, 전체 0 은 `test_console_matches_mockups` 가 xfail strict 로 잡는다. 두 번 재어 줄이 흔들리지 않음을 확인했다

### 새 소식

- 다섯째 문장의 「작은 창은 「가서 확인하기」 버튼을 카드 안으로 옮기고」 를 지웠다. 그 버튼 배치를 바꾼 줄이 JS · CSS · 번들 어디에도 없다(main 대비 diff). 「장면 버튼 높이와 모양 한 벌」(v4 장면 블록)과 「눌리는 범위만 넓힘」(`pointer: coarse` 블록)은 실제로 있어 남겼다. 작은 창 문서에는 번들만 들어가므로 `post/office/office-post.js` 의 main 대비 변경도 전수로 읽었다: 색 토큰(`--of-pri` 등), 그림자 제거, 좁은 폭 버튼 높이 38 · 위치 16, 자리 비움 버튼 선이 전부이고 버튼 배치를 바꾼 줄은 없다

### 최종 검증 (작업 트리 기준, 커밋 전)

- `CONSOLE_UI_CHECK=1` 실측 render 67 passed · 1 xfailed, `test_console_kinds.py` 32 passed · 3 xfailed, `CONSOLE_MOCKUP_CHECK=1` 시안 대조 27 passed · 1 xfailed, 정적 검사 위반 0
- `checker/tests` 전체 6440 passed · 23 skipped(선택 실행 4 · 외부 도구 없음 등) · 5 xfailed
- 검사기 A 원자료: 측정 381 · 측정 못 함 0, 남은 위반 492건은 모두 v5 R2 선 색 묶음
- 파이프라인 상태 카드(`data-color-role` 이 없는 `.turn` · `.blocked`)는 올리면 상태 색 선이 남색으로 덮인다. 전에도 `--line2` 로 덮었고 정한 규칙이 없어 그대로 두었다

## 필요 없어진 부분 정리 4회차 (2026-11-28)

동작을 지키며 구조만 바꾸는 정리다. 통과 조건은 「지우기 전후 원자료 측정이 같다」 이고, 화면은 한 픽셀도 바꾸지 않는다. 기준은 HEAD 55dd3cf 다.

- 사무실 번들 `post/office/office-post.js` 를 직접 고친 것(그림자 0, `--of-pri` 남색 밝게 #24304A · 어둡게 #F3EEE3)은 이 회차에서 건드리지 않았다. 번들 안 CSS · 코드와 `theme-post.css` 의 `--of-*` 도 지우지 않았다
- 검색 범위는 `plugins/harness/console/**`(번들 포함) · `checker/**` · `scripts/**` 의 `.js` · `.py` · `.html` · `.json` · `.md` 다. class 는 이름 전체 일치(`(?<![\w-])이름(?![\w-])`)와, JS 가 문자열로 잇는 접두사(`'po-st-' +`, `'b-' +` 등 `'…-' +` 꼴 전부)를 함께 봤다. 토큰은 `--이름` 전체 일치와 `getPropertyValue` · `setProperty` · 동적 조립(`'--' +`)을 봤다. 지울 줄의 글을 시험이 문자열로 고정하는지도 `checker/**` · `scripts/**` 의 문자열 상수 전수와 대조했다

### 지운 것

| 대상 | 위치(지우기 전) | 참조 0 근거 |
|---|---|---|
| 그림자 토큰 `--ok-drop` · `--err-drop` · `--shadow-paper`(밝게 · 어둡게) · `--pri-drop`(두 곳) | `tokens.css:74` · `:75` · `:117`, `theme-post.css:17` · `:1854` | 쓰는 곳 0. `--pri-drop` 은 병합 기준 9fced85 에서 6곳에 쓰였고 v5 작업본 af8fb92 부터 0 이다. 나머지 셋은 af8fb92 에서도 쓰는 곳 0 |
| `--bub-on-dot` | `theme-post.css:156` | main 7c92f3b 에서 1곳 쓰였고 지금 0 |
| `--st-turn-btn` · `--st-turn-ink`(Post 쪽 정의) | `theme-post.css:34`, `cozy-base.css:19` | 9fced85 · main · 지금 모두 쓰는 곳 0. Sauce `app.css:14` 의 같은 이름은 `test_web_console_ui.py:1765` 대비 짝이 읽으므로 남겼다 |
| `.po-num` | `theme-post.css:313` | 만드는 JS 0(마지막 사용 b35afdd #1082) |
| `.po-ss > .po-mem-wrap` | `theme-post.css:550` | 만드는 JS 0. 바로 아래 `:not(.po-mem-wrap)` 줄은 지우면 특정도가 바뀌어 남겼다 |
| 팀 기록 `tb-selbox`(native select) 네 줄 | `ui.css:211`, `theme-post.css:2110` · `:2121` · `:2122` | main 의 `trouble.js` 는 Post 에서 `UI.Select({ legacy: 'tb-selbox input' })` 를 썼고, 우리 쪽이 고르기 칸(ComboBox)으로 바꾸어 만드는 곳 0. 2121줄의 `.tb-page select.ui-field.ui-field` 도 Post 에서 `UI.Select` 를 부르는 곳이 0 이라 같이 죽었다(`UI.Select` 는 `app.js:4161` · `:4173` · `:4187` 의 Sauce 갈래만) |
| Post 쪽 `cozy-base.css` 의 죽은 class: `.mem-near` · `.backbtn` · `.cand-extra` · `.attn-text` · `.flow-line` · `.grp-h` · `.mt-44` | `cozy-base.css:117` · `:205` · `:206` · `:324` · `:325` · `:361`(조각) · `:366` · `:458`~`:460` · `:790` · `:817` · `:818` · `:833`(조각) · `:859`, `theme-post.css:956` · `:960`(선택자 목록의 조각) | 만드는 JS 0, 접두사 조립 0, `kinds.json` · `rules_map.json` 참조 0 |
| Post 링 `.ring.pct*` 네 줄 · `.po-mem .ring` 두 줄(검토 뒤) | `cozy-base.css:113`~`:116`, `theme-post.css:656` · `:657` | Post 의 `memRing` 과 대체 갈래(`app.js:1629`)가 만들지 않는 모양. 아래 「검토 뒤 고친 것」 |
| 아이콘 `palette`(뜻 「테마 바꾸기」) | `ui.js:63` · `:110` | 옛 헤더 테마 토글의 아이콘. v5 R8 로 토글이 없어져 부르는 곳 0(main 에서도 0) |

### 남긴 것

- `--c-*` · `--t-*` 중 쓰는 곳이 0 인 것(`--c-unknown-fill` · `--t-code-weight` 등 11개): UI_RULES 1장의 역할 · 글자 체계이고, 검사기 A 의 `measure.js:820`~`:833` 이 `--c-*` 를 모두 풀어 색 집합(`tokenColors`)으로 쓴다. 지우면 색 판정이 바뀐다
- 문자열로 잇는 class(`b-*` · `po-st-*` · `po-stc-*` · `po-si-*` · `po-memo-*` · `po-ml-*` · `po-ptag-*` · `po-seal-no` · `ext-*` · `tc-*`): 값의 범위를 다 세지 않았으므로 지우지 않았다. `po-seal-no` 는 `post-logic.js:185` 가 `tone: 'no'` 를 돌려줘 살아 있다
- Post 의 `.ring` · `.ring b` · `.ring.unk`(`cozy-base.css:110`~`:112`): `app.js:1629` 가 `window.BHPostScene` 이 없을 때 `ring unk` 를 그리는 대체 갈래가 있다. 그 갈래가 만들지 않는 `.ring.pct*`(`cozy-base.css:113`~`:116`)와 `.po-mem .ring`(`theme-post.css:656` · `:657`)은 검토 뒤 지웠다(아래 「검토 뒤 고친 것」)
- Post 의 `select.input`(`theme-post.css:900` · `:901` · `:1339` · `:2061`, `cozy-base.css:210` · `:211` · `:777`): Post 에서는 그리는 곳이 없다(`app.js:1977`~`:1981`, `app.js:4155`~`:4187`, `trouble.js:93`~`:104` 가 모두 Post 갈래에서 고르기 칸을 쓴다). 그러나 `test_web_console_ui.py:3996` 이 900줄의 글을 그대로 고정하고 있고, 이 회차는 `checker/**` 를 고치지 않는다. 검사기를 합치는 회차가 시험과 함께 지운다 → 6회차(e0116e2)에서 시험 단언과 함께 지웠다(「검사기 두 벌을 하나로 6회차」 절)
- Sauce `app.css` 의 죽은 class(`.attn-text` · `.backbtn` · `.cand-extra` · `.docitem` · `.flow-line` · `.grp-h` · `.mem-near` · `.mt-44`): main 7c92f3b 에서부터 만드는 JS 가 0 이었다. 우리 작업이 만든 죽은 코드가 아니고 Sauce 는 main 과 같아야 하므로 언급만 한다
- 병합에서 쓰는 곳을 잃은 토큰(`--ask-hover` · `--warn-hover` · `--backdrop` · `--knob` · `--warn-band-ink` · `--av-*` 8개 · `--ext-*` 8개 · `--sc-*` 11개): 아래 「병합 대조가 놓친 회귀」 때문에 지우지 않았다(5회차가 판정했다. `--av-*` 는 다시 잇고, 값이 같거나 다시 이어도 효과가 없는 `--backdrop` · `--knob` · `--ext-*` · `--sc-*` 는 지우고, 값이 다른 셋은 남김)

### 병합 대조가 놓친 회귀: 사람 칸 어둡게 바탕 (5회차에서 고침)

- 2026-11-26 「사용자 판정(확정)」 의 첫 줄이 「사람 칸 어둡게 값: 어두운 남색 유지」 다. v5 작업본 af8fb92 는 이를 토큰으로 구현했다: `.po-av` · `.po-clerk span` 바탕 `var(--av-bg)`(어둡게 #3A4459), `.po-av-turn` · `.po-av-blocked` · `.po-av-done` · `.po-clerk span.po-av-turn` 은 `--av-*-bg` · `--av-*-edge`
- 병합 5747c0e 가 이 여섯 줄에서 main 의 직접 색을 남겼다. 지금 `theme-post.css:266` · `:270` · `:271` · `:272` · `:692` · `:694` 는 #EFE4CF · #CFE0F6 · #FFD9D3 · #D8EBDD 와 「ui-allow R-TOKEN-1: 사람 아바타 바탕은 낮 모습 고정(어두운 모드에서도 같은 값)」 주석이다. 그래서 어둡게 모드의 사람 칸이 밝은 바탕이다. 확정된 사용자 결정이 병합에서 빠진 회귀다
- 고치는 방법: 여섯 줄을 af8fb92 의 `var(--av-*)` 로 되돌리고 main 의 ui-allow 주석을 걷어 낸다. `tokens.css` 의 `--av-*` 밝게 · 어둡게 정의는 그대로 있다. 화면이 바뀌므로 이 정리 회차가 고치지 않았다
- 같은 병합에서 쓰는 곳을 잃은 나머지 토큰: `--backdrop` 은 지금 쓰는 `--c-scrim`(`theme-post.css:1220`)과 밝게 · 어둡게 값이 같아 화면 차이가 없다. `--knob` · `--ext-*` · `--sc-*` · `--ask-hover` · `--warn-hover` · `--warn-band-ink` 는 어둡게 값을 따로 두지 않은 토큰이라, 지금 직접 색과 값이 같으면 화면 차이가 없다(값 대조는 하지 않았다). 사람 칸을 고치는 회차가 R-TOKEN-1 에 따라 다시 이을지, 지울지 함께 정한다

### 주 관문: 지우기 전후 원자료

- 같은 수집 스크립트로 세 번 떴다. 지우기 전 두 번(before, before2: 손대지 않은 55dd3cf, 잡음 대조용)과 지운 뒤 한 번(after)이다. 검사기 A(`python -m checker.tests.console_ui.check --raw`)는 화면 × 테마 × 폭 381건 · 측정 못 함 0, 검사기 B(`checker.tests.console_kinds.collect_worker --dump`, 데모 1 + 시험 콘솔 4묶음)는 120회 × 기본 · 올림 · 누름 · 초점이다
- 판정: 경로마다 after 값이 before 나 before2 중 하나와 같으면 같은 것으로 본다. kinds 기록은 요소 경로로 맞추고 순번 `seq` 는 뺀다. 지운 토큰 7개가 루트 토큰 표에서 빠진 것(7 × 381 = 2667건)만 예외로 허용한다
- 결과: 계산 스타일(색 · 선 · 모서리 · 글자 · 바탕 · 그림자)은 올림 · 누름 · 초점 상태까지 모두 같다. 남은 차이는 A/A 에서도 같은 요소가 흔들린 세 갈래뿐이다
  - 시각 글자(「AI · 09:32」)와 질문 카드의 임의 id(`data-q=…`)
  - 위치 값: `G-13` · `G-07` 대화 칸 안 버튼 줄(스크롤 상태에 따라 두 값을 오간다. A/A 에서 154px), 사무실 장면 위 메모(A/A 에서 4px). 카드 높이와 문서 높이는 세 번 모두 같다
  - `X-conn-down` 의 가짜 gh 응답 순서: 「고쳐야 할 내 PR · 확인 못 함」 카드(`.fixpr`)가 실행마다 생기거나 빠지며 옆 카드 높이가 바뀐다. 이 카드는 before 에는 없었고, before2 에서는 768 어둡게, after 에서는 1440 어둡게 · 768 밝게에 나타났다. 그래서 after 의 두 설정은 A/A 와 설정 단위로 똑같이 맞지는 않는다. 지운 선택자가 이 카드에 닿지 않는다는 근거는 아래 정적 대조다
- 3자 판정은 「두 기준 중 하나와 같으면 통과」 라서 너그럽다. 그래서 지운 class 이름이 세 원자료 어디에도 없음(0건)을 따로 확인해 뒷받침했다(검토자가 확인). 다음 정리 회차는 이 확인을 비교기 안에 넣는다
- 검토 뒤 고친 것: 빈 절이 된 `cozy-base.css` 의 「새 작업의 갈래」 주석 한 줄을 지웠다(주석만이라 원자료와 무관하다). Post 의 `.ring.pct` · `.ring.pct.warn` · `.ring.pct.hot` · `.ring.pct b` · `.po-mem .ring` · `.po-mem .ring b` 여섯 줄도 지웠다. Post 에서 `memRing`(`app.js:1476`)은 `span.po-mem` 이나 null 만 돌려주고 대체 갈래는 `ring unk` 만 그린다. 세 원자료의 Post 화면에 `ring` class 요소가 0 이고(`rail-ring` 만 있다), 검사기 B 의 R18(`checks.py:374`)도 Post 화면의 `.ring` 을 위반으로 잡는다. 시험이 이 줄들의 글을 고정한 곳도 없다. 그래서 원자료를 다시 뜨지 않고, 이 편집 뒤의 작업 트리로 시험 전부를 다시 돌렸다(아래 최종 검증)
- 시험이 CSS 글을 고정한 줄(`select.input` 900줄)은 편집 목록에서 미리 뺐다. 빠른 소스 시험 `test_web_console_ui.py` · `test_console_ui_static.py` 는 292 passed, `scripts/check_console_ui.py` 는 exit 0 이다

### 최종 검증 (작업 트리 기준, 커밋 전)

- `CONSOLE_UI_CHECK=1` 실측 render 67 passed · 1 xfailed, `test_console_kinds.py` 32 passed · 3 xfailed, `CONSOLE_MOCKUP_CHECK=1` 시안 대조 폴더(`checker/tests/console_mockup`) 27 passed · 1 xfailed, `scripts/check_console_ui.py` exit 0, `checker/tests` 전체 6440 passed · 23 skipped · 5 xfailed. 3회차와 같은 수다
- `kinds.json` 이 지운 class 를 가리키는 곳은 0 이라 검사기를 합치는 회차에 넘길 배정 정리는 없다. 그 회차가 할 일은 위 「남긴 것」 의 `select.input` 묶음(시험 고정을 풀고 함께 지움)이다 → 6회차(e0116e2)에서 지웠다
- 링 여섯 줄을 지운 뒤 다시 돌린 결과(같은 날 오후, 15분 평균 load 20 안팎): 빠른 시험 292 passed, 정적 검사 0, 시안 대조 27 passed · 1 xfailed, `test_console_kinds.py` 는 처음 R5 11건으로 실패했다가 같은 작업 트리에서 다시 돌려 32 passed · 3 xfailed(위반은 G-05 어둡게 도구 버튼의 누름 바탕이라 링과 무관하고, 부하 아래 누름 상태를 잰 흔들림이다). 전체 실행의 실패 1건도 같은 R5 다(6439 passed · 23 skipped · 5 xfailed)
- render 는 두 번 모두 1 failed · 66 passed · 1 xfailed 였다. 남은 위반은 Sauce 768 G-23 의 R-LAYOUT-4 한 건(비슷한 기록 링크 `#655` 와 `#790` 의 줄바꿈 상자가 겹침)이다. 링을 되살린 작업 트리와 4회차 전 커밋 55dd3cf 에서도 지금 같은 위반이 재현된다. 같은 55dd3cf 를 오전(before · before2)에 쟀을 때는 버튼 줄 y 가 305px 아래(629 → 지금 324)였고 겹침이 없었다. 같은 커밋에서 실행 시각만 달랐으므로, 실행 시각에 따라 G-23 Sauce 화면 위쪽 내용 높이가 달라지고 그때 화면 안에 들어온 링크 겹침이 잡히는 것으로 본다(가설이다. 무엇이 305px 를 바꾸는지는 확인하지 않았다). 이 회차의 변경과 무관하고, 이 회차는 `checker/**` 와 Sauce CSS 를 고치지 않으므로 다음 회차로 넘긴다 → 6회차 판정: 원인은 높이 변화가 아니라 `main.main` 안쪽 스크롤 위치다(「검사기 두 벌을 하나로 6회차」 절의 G-23 항목)

## 병합이 끊은 토큰 연결 복구 5회차 (2026-11-28)

4회차가 찾은 회귀(병합 5747c0e 가 사람 칸 여섯 줄에 main 의 직접 색을 남겨 어둡게에서도 밝은 바탕이 된 것)를 고치고, 같은 병합에서 쓰는 곳을 잃은 나머지 토큰을 판정했다. 사무실 번들 `post/office/office-post.js` 를 직접 고친 것(그림자 0, `--of-pri` 남색 밝게 #24304A · 어둡게 #F3EEE3)은 이 회차에서 건드리지 않았다. 번들은 사람 칸(`po-av` · `po-clerk`)을 그리지 않는다(번들 안 참조 0).

### 사람 칸 여섯 줄

- `theme-post.css` 의 `.po-av` · `.po-av-turn` · `.po-av-blocked` · `.po-av-done` · `.po-clerk span` · `.po-clerk span.po-av-turn` 에서 바탕 · 아래 선 색만 `var(--av-*)` 로 바꾸고 「ui-allow R-TOKEN-1: 사람 아바타 바탕은 낮 모습 고정」 주석을 걷어 냈다. 2026-11-26 사용자 판정(확정) 「사람 칸 어둡게 값: 어두운 남색 유지」 를 되살린 것이다
- 줄 구조는 main 그대로 두었다(`border-bottom: 3px solid`, `var(--r-*)` 모서리). af8fb92 의 줄은 `box-shadow: inset` 과 px 모서리를 써서 통째로 되돌리면 그림자 없음 결정과 모양 규칙에 걸린다
- R-TOKEN-1 판정: 사람 칸은 모두 `data-ui="illust"` 안이다(`.po-av` 는 `theme-post.js:30` 의 `el()` 이, `.po-clerk` 는 `post-session.js:32` 가 단다). 그래서 검사기 A 의 색 집합(colors · radii · shadows)이 어둡게 #3A4459 등을 재지 않고, 정적 검사는 `var()` 를 색 리터럴로 보지 않는다. main 의 ui-allow 주석은 직접 색을 정적 검사에서 허용하려던 것이라 토큰으로 되돌리면 필요 없다. af8fb92 에는 `checker/tests/console_ui` 가 없었다. 그때는 검사기 A 를 「통과」 한 것이 아니라 「재지 않은」 것이다
- 글자 아바타 `.po-av-letter` 는 자기 바탕(`--surface`)과 `border` 를 따로 두어 이 변경과 닿지 않는다. 번들이 실려 있어 지금 화면에는 나오지 않는다
- 시험: `test_web_console_ui.py::test_post_avatar_cells_use_av_tokens_for_dark_mode`(여섯 줄이 `var(--av-*)` 를 쓰고 색 리터럴이 없음, 어둡게 블록 `--av-bg: #3A4459`). 고치기 전 코드에서 `.po-av` 줄로 실패하고 고친 뒤 통과한다

### 나머지 끊긴 토큰

| 토큰 | 지금 그리는 값 | 판정 |
| --- | --- | --- |
| `--backdrop` | `.modal-back` · `.nb-back` 가 `--c-scrim` 을 쓴다. 밝게 · 어둡게 값이 같다 | 정의 삭제(화면 불변) |
| `--knob` | 스위치 손잡이는 main 의 `ui.css:168` 이 4겹 선택자로 `--c-neutral-fg` 를 칠한다. af8fb92 의 `.sw::after { background: var(--knob) }` 는 다시 이어도 진다 | 정의 삭제(화면 불변. 설정 화면은 main 이 고친 것, 사용자 의도 4번) |
| `--ext-*` 8개 | `.ext-xlsx` 등 네 줄이 같은 값을 직접 색 + ui-allow(파일 형식 고유색)로 쓴다 | 정의 삭제. 구조는 main(ui-allow 직접 색)을 따른다 |
| `--sc-*` 11개 | 옛 라인아트 장면(`.po-sign` · `.po-tag` 등)이 같은 값을 직접 색 + ui-allow 로 쓴다 | 정의 삭제. 같은 이유 |
| `--ask-hover` · `--warn-hover` | 알림 거품 올림이 main 의 `--c-info-hover` · `--c-warning-hover` 를 쓴다. 값이 다르다(밝게 #29548F ↔ #285496, 어둡게 #29548F ↔ #4A7CC6 / #FFE08A ↔ #FFCB45) | 정의를 남기고 화면도 그대로. 다시 이으면 겉모습 결정이라 studio 질문으로 넘김 |
| `--warn-band-ink` | 노랑 띠 안 `.banner .mcp-err` 글자가 main 의 `--c-warning-on`(#24304A)을 쓴다. v5 값은 #8A4B00 | 같은 이유로 남기고 studio 질문으로 넘김 |

- 지우기 전에 `plugins` · `checker` · `scripts` · `.github` 전체에서 지운 토큰 21개의 참조가 0 임을 확인했다
- 정적 검사의 예외(ui-allow) 81 → 75건(사람 칸 여섯 줄)

### 검증

- 계산 스타일 직접 읽기(데모 콘솔 `/s/d1`, 시험 콘솔 G-12 · G-17, 1440): 여섯 class 모두 밝게는 이전 직접 색(#EFE4CF · #D9CDB8 등)과 같고, 어둡게는 `--av-*` 어둡게 값(#3A4459 · #4A5570 · #2F4A75 · #44639A · #5A2F37 · #7A4049 · #2A4D3F · #3B6855)과 같다. 아래 선 3px 그대로
- 전후 원자료(4회차 `capture.sh` · `compare3.py`, 기준은 4회차 before · before2): 사람 칸 색 차이 736건이 모두 어둡게이고, 밝게 · Sauce 의 사람 칸 차이는 0건이다. 검사기 A 의 색 집합은 illust 안을 빼지만 화면 표면 목록(`visual.surf`)은 illust 안도 모아서 이 차이가 보였다. 나머지 차이는 바뀐 선택자 · 토큰과 닿지 않는다
  - 4회차가 지운 토큰 7개(기준이 4회차 전 커밋에서 떠서 생긴 차이), 시각 글자, `data-q=` 임의 id, G-07 · G-13 대화 칸 버튼 줄 위치, 사무실 메모 위치, G-24 좌우 0.1px
  - 처음 보는 흔들림: demo-session-390 세로 위치(before · before2 사이에도 227px 다름), G-23 Post 밝게 1024 버튼 줄이 514px 위로(4회차가 Sauce 768 에서 본 실행 시각에 따른 높이 변화와 같은 모양), X-pipeline 의 「확인 못 함」 줄 유무, G-07 1440 밝게 `.qopt` 강제 올림 · 누름이 기본값으로 수집된 42건, G-08 · G-18 누를 수 있는 요소 수 +1. 바뀐 것이 사람 칸 여섯 줄과 참조 0 인 토큰 정의뿐이라 이 차이들을 만들 수 없다
- 관문: 빠른 시험 293 passed, 정적 검사 위반 0, `test_console_kinds.py` 32 passed · 3 xfailed, `CONSOLE_UI_CHECK=1` render 67 passed · 1 xfailed, `CONSOLE_MOCKUP_CHECK=1` 시안 대조 27 passed · 1 xfailed, `checker/tests` 전체 6441 passed · 23 skipped · 5 xfailed
- render 가 이번에는 통과했지만 Sauce 768 G-23 링크 겹침을 고친 것이 아니다. 실행 시각에 따라 나타나는 현상이라 이번 실행에서 재현되지 않았을 뿐이다. 원인 확인은 검사기를 합치는 회차 몫이다 → 6회차 판정: 안쪽 스크롤 위치가 원인이고, 측정을 맨 위로 고정했다(같은 절)
- 스크린샷(데모 `/s/d1`, 1440, 지워질 수 있음): `/private/tmp/claude-501/-Users-jaime-git-repo-blueward-harness/c1829039-b02d-48c9-bb8c-8b0ee164304c/scratchpad/shots/avatar-light.png` · `/private/tmp/claude-501/-Users-jaime-git-repo-blueward-harness/c1829039-b02d-48c9-bb8c-8b0ee164304c/scratchpad/shots/avatar-dark.png` · 확대본 `/private/tmp/claude-501/-Users-jaime-git-repo-blueward-harness/c1829039-b02d-48c9-bb8c-8b0ee164304c/scratchpad/shots/avatar-light-crop.png` · `/private/tmp/claude-501/-Users-jaime-git-repo-blueward-harness/c1829039-b02d-48c9-bb8c-8b0ee164304c/scratchpad/shots/avatar-dark-crop.png`
- 남은 「낮 모습」 문구: `plugins/harness/console` · `docs/guide` · `checker` · `scripts` 에서 세 곳이 나왔다. `theme-post.css:1326` 어둡게 블록 머리 주석의 「사람 아바타 바탕 · 노랑 꼬리표는 낮 모습 그대로다」 는 이 회차 수정으로 틀린 글이 되어 「노랑 꼬리표는 낮 모습 그대로다」 로 고쳤다(옛 라인아트 장면 `.po-tag` 는 지금도 직접 색이다). 설정 화면 안내 `app.js:4482` 「어둡게를 골라도 장면 그림은 낮 모습 그대로 두고 둘레만 어두워져요」(시험 `test_web_console_ui.py:4446` 이 고정)는 사무실 장면 그림을 말하는 문장이라 고치지 않았다. 다만 같은 1326 주석은 「사무실 장면(디오라마 번들)은 밤 장면을 스스로 그린다」 고 적고 있어 두 글이 어긋날 수 있다(번들 동작은 확인 안 함). studio 질문 목록에 덧붙였다. 처음 찾을 때 출력을 220자로 잘라 1326 주석 뒤쪽을 놓쳤고, 검토자가 잡았다
- 새 소식 문장은 설정 화면 낱말 「어둡게」 에 맞춰 「어둡게를 고르면 사람 그림 칸 바탕도 짙은 남색으로 바뀌어요.」 로 정했다

## 검사기 두 벌을 하나로 6회차 (2026-11-28)

main 의 실측 검사기(검사기 A: `checker/tests/console_ui/` 의 measure.js · rules.py · check.py)와 우리 쪽 부품 종류 검사(검사기 B: 옛 `checker/tests/console_kinds/` · `test_console_kinds.py`)를 검사기 A 의 틀 하나로 합쳤다. 같은 회차에 G-23 겹침 흔들림의 원인, 부품 검사 누름 상태(R5) 흔들림의 원인, Post `select.input` 일곱 줄을 처리했다. 사무실 번들 `post/office/office-post.js` 를 직접 고친 것(그림자 0, `--of-pri` 남색 밝게 #24304A · 어둡게 #F3EEE3)은 이 회차에서 건드리지 않았다.

커밋(로컬, 푸시 안 함): 041ed23(틀 하나로 옮김) · 70748fd(띄우기 하나 · 스크롤 고정 · 상태 강제 재시도) · 0c7e05a(분류기 하나 · 기준값 한 곳) · e0116e2(Post `select.input` 일곱 줄) · 4b693a8(기록) · 9877129(모든 화면을 맨 위에서 측정) · a765032(주석이 가리키는 규칙 번호) · 이 기록을 고친 커밋.

### 합친 모양

- 한 패키지: 부품 종류 검사를 `checker/tests/console_ui/` 로 옮겼다(`collect.py` → `parts.py`, `checks.py` → `parts_rules.py`, `collect_worker.py` → `parts_worker.py`, `kinds.json` · `kinds.py` · `shadow.py` · `rules_map.json` 은 이름 그대로). `checker/tests/console_kinds/` 와 `test_console_kinds.py` 는 지웠다
- 한 규칙 등록부: 부품 판정 키를 `V5-E1` … `V5-R18` · `V3-select` … 번호로 바꾸고 `rules.py` 의 `PARTS` 에 설명을 달아 `RULES` 에 합쳤다. 이 번호는 v5 규칙표 번호라 `R-영문-숫자` 모양이 아니고, `scripts/check_console_ui.py` 의 UI_RULES.md 동기화 대상이 아니다. 등록부와 판정 키가 같은지는 `test_parts_rule_keys_match_the_register` 가 고정한다
- 한 실행기: `python -m checker.tests.console_ui.check --profile parts` 가 데모 콘솔 1판 + G-01~G-24 4판을 동시에 띄워 같은 `Hit` 줄과 종료 코드(0 통과 · 1 위반 · 2 검사 못 함)로 낸다. 전체 실측은 `--profile full`(기본) 그대로다
- 한 시험 파일: 부품 검사 시험을 `test_console_ui_render.py` 의 상시 절로 옮겼다(시험 이름 그대로. 도우미 `_badge` 만 이름이 겹쳐 `_parts_badge`). 전체 실측은 `CONSOLE_UI_CHECK=1` 선택 실행, 부품 검사는 상시 실행이다(브라우저가 없으면 CI 실패 · 로컬 건너뜀). xdist 에서는 작업자 하나만 수집하고 나머지는 결과 파일을 기다린다(작업자마다 브라우저 수집이 따로 돌던 부하를 없앰)
- 한 띄우기: 부품 수집 G 화면 · 데모 화면이 검사기 A 의 `screens.wait_loaded` · `apply_cfg`(`settle`)를 쓴다. 그 결과 늦게 그려지는 요소가 이제 모인다(G-02 의 세 번째 프로젝트 칸, 데모 today 1440 밝게의 「고쳐야 할 내 PR 1건」 상자, 기록 6826 → 6841). 판정은 381줄 그대로다
- 한 분류기: 전체 실측도 글자 버튼 · 고르기 칸 단추를 `kinds.json` 의 `text` · `combo` 종류로 가른다(`rules.py` 의 `_kind` · `_text_btn` · `_combo`, 글자 버튼은 상자가 없을 때만). 요소 경로 함수는 `kpath.js` 하나를 두 검사기가 같이 쓴다. 옛 원자료(경로 없음)를 `--from-raw` 로 다시 판정하면 검사 못 함(2)이다
- 한 기준값: 버튼 높이 40 · 32(허용 0.6 미만), 모서리 10(허용 0), 선 색 #B9A98C · #4A5570 을 `spec.py` 한 곳에 두고 두 판정이 가져다 쓴다. 부품 검사의 버튼 높이 허용 오차가 1.0 에서 0.6 으로 좁아졌다(기준 원자료에서 0.6~1.0 구간 버튼 0개, 모서리 10 이 아닌 버튼 0개라 판정 불변)

### 두 번 재던 규칙 짝 판정

| 짝 | 검사기 A | 부품 검사 | 판정 |
| --- | --- | --- | --- |
| 버튼 높이 · 모서리 | R-BTN-1: 42화면 × 밝게 · 어둡게 · Sauce × 1440 · 1024 · 768, 기본 상태 | V5-R6R9a: G 24화면 + 데모 × 밝게 · 어둡게 × 1440 · 390, 올림 · 누름 · 초점 포함 | 모집단이 겹치지 않는 부분이 커서(A 만 1024 · 768 · X 화면 · Sauce, B 만 390 · 데모 · 강제 상태) 둘 다 남긴다. 기준값과 허용 오차는 `spec.py` 하나로 합쳤다 |
| 글자 버튼 상자 없음 | R-BTN-1 이 글자 버튼을 상자 버튼 규칙에서 뺀다(말풍선 닫기 쪽 선은 `closeBorder > 0` 위반) | V3-text: text 종류는 선 0 · 바탕 투명 | 분류를 `kinds.json` 하나로 합쳤다. 같은 행 4572개에서 옛 선택자 분류와 새 분류가 갈린 행 0개(1440 · 1024 · 768, 세 테마). 기준(선 0)은 같다 |
| 고르기 칸 단추 | R-BTN-1 이 `[data-ui=combo]` 안 단추를 뺀다 | V5-R14 · combo 종류 | 분류를 `kinds.json` 하나로 합쳤다(위와 같은 대조에서 갈린 행 0개) |
| 선 색 | R-A11Y-1 경계 3:1(v5 R2 선 색 묶음 492줄은 xfail strict) | V5-R1R2 선 색 정확히 --bd | 색 값을 `spec.py` 하나로 합쳤다. 두 규칙 문장이 부딪히는 것은 기존 studio 질문(선 대비) 그대로 |
| 그림자 | R-SHAPE-1 · R-BTN-1(버튼 그림자 없음). 그림(`data-ui="illust"`) 안은 UI_RULES.md:14 에 따라 재지 않음 | V5-R3 · V5-R4(단단한 그림자 없음, 번지는 그림자는 떠 있는 것만). 그림 안도 잰다 | 규칙 문장의 범위가 원래 다르다(UI_RULES 는 그림을 모양 규칙에서 뺌, v5 R3 은 예외 없음). 둘 다 통과라 그대로 둔다 |
| 그림 안 표면 | 색 · 모서리 · 그림자 집합은 그림 안을 빼고, 표면 목록(`visual.surf`, R-LAYOUT-2 · R-LAYOUT-3)은 그림 안도 모은다 | (해당 없음) | UI_RULES.md:14 가 「여백 · 누름 크기 · 대비 같은 나머지 규칙은 그대로 잰다」 고 정했으므로 규칙대로다. 그대로 둔다 |
| 숫자 원 | R-BADGE-1(`[data-ui=badge]`, 개수 배지 글자 `--t-label` 12/600) | V5-R9(`nb-dot`, 10/600) | 재는 요소가 겹치지 않아 둘 다 통과한다. 규칙 문장끼리 글자 크기가 다르다 → studio 질문 |
| 같은 줄 카드 | R-LAYOUT-7 「높이를 맞추려 늘이지 않는다」(아래 빈칸 40px 이상 · 내용 비율 0.75 미만이면 위반) | V5-R10R12 「같은 줄 카드 높이가 같다」 | 지금은 둘 다 통과한다. 규칙 문장이 반대 방향이다 → studio 질문 |

### xfail(strict) 다섯 개와 `known_diffs.json`

- 합친 검사기 시험 파일(`test_console_ui_render.py`) 한 곳: 선 대비(`test_console_ui_border_contrast_v5_r2`, 492줄), 탭 선 · 모서리(`test_R9a_tab_border_radius`, 349줄 중 선 · 모서리 갈래), 설정 화면 고르기 버튼(`test_v3_select_settings_border_radius`, 16줄), 고른 선택지(`test_v3_select_pressed_soft`, 16줄). 사유 문장은 그대로 옮겼다
- 시안 대조(`console_mockup/test_console_mockup.py` 의 `test_console_matches_mockups`, 149줄)와 `known_diffs.json` 은 두 검사기가 아니라 시안 대조 몫이라 그 자리에 둔다

### G-23 겹침 흔들림

- 원인: 세션 화면은 `main.main` 이 안쪽 스크롤 칸이다(`app.css:70`). 늦게 오는 다시 그리기가 `app.js:2726` 의 `scrollIntoView` 로 그 칸을 내리는 일이 실행마다 다르게 일어난다. 시안 대조와 부품 검사는 화면 설정 `scroll_top`(G-16 · G-23)으로 안쪽 칸까지 맨 위로 되돌리는데, 검사기 A 는 그 설정을 읽지 않고 `window` 만 올렸다. 그래서 G-23 은 내용 전체가 305px(Sauce 768) · 514px(Post 밝게 1024) 평행 이동한 상태로 재지는 일이 있었다. 높이가 바뀐 요소 · 한쪽에만 있는 요소는 0개이고, 글이 바뀐 것은 시각 글자(`AI · HH:MM`, 5글자 고정) 하나다. 시각에 기대는 시험 데이터 가설은 기각했다(시각 글자는 폭 · 높이를 바꾸지 않는다)
- 처리: 검사기 A 의 띄우기가 `scroll_top` 을 적용하고, 측정 평가 안에서 한 번 더 되돌린 뒤 바로 잰다(되돌리기와 측정 사이에 다시 그리기가 끼어들 수 없다). UI_RULES.md:167 「겹침 · 넘침(R-LAYOUT-4)은 늘 문서 맨 위(스크롤 0)에서 잰다」 와 같은 뜻이다. 고친 뒤 G-23 은 네 번(G-23 만 두 번, 전체 실측 두 번) 모두 버튼 줄 y 가 맨 위 위치(Sauce 768 에서 629)로 같다. 같은 설정을 쓰는 G-16 Sauce 768 은 고치기 전 기준 원자료에서 252px 내려간 상태(버튼 y 312)로 재졌고, 고친 뒤에는 맨 위(564)다
- 같은 원인이 `scroll_top` 설정이 없는 세션 화면에도 남아 있었다. 2 · 3단계 뒤 코드로 세 번(기준 원자료 · 3단계 전 · 3단계 뒤) 잰 원자료에서 G-07 Post 밝게 1440 의 버튼 줄이 197px, G-08 Post 밝게 1440 이 61px, X-perm-plain Post 밝게 1440 의 「보내기」 가 53px, G-13 Post 어둡게 1440 이 5px 움직였고, 누를 수 있는 요소 수가 G-07 Post 밝게 1440(32 · 35 · 35) · G-08 Post 밝게 1440(25 · 25 · 24) · G-16 Sauce 768(20 · 18 · 18) · G-18 Sauce 768(17 · 16 · 16)에서 달랐다. 위반 줄은 세 번 같았지만, G-23 처럼 측정 집합이 흔들리면 다른 화면에서 관문이 다시 흔들릴 수 있다. 그래서 측정 평가 안의 되돌리기를 화면 설정과 상관없이 모든 화면에 걸었다(9877129, UI_RULES.md:167 「늘 맨 위에서 잰다」 그대로). 고친 뒤 이 일곱 화면(G-07 · G-08 · G-13 · G-16 · G-18 · G-23 · X-perm-plain)의 측정 키 63개를 세 번 재서 버튼 줄 y 목록과 누를 수 있는 요소 수가 모두 같았다(위 수들은 모두 맨 위 값 32 · 24 · 18 · 16 으로 모였다). 부품 검사와 시안 대조의 띄우기(`screens.apply_cfg` 의 `scroll_top`)는 그대로다
- 겹침 자체: Sauce `.tb-simrow a` 에 `inline-block` 이 없어 두 줄로 접힌 링크 상자가 이웃 링크와 겹치는 진짜 결함이다(`trouble.css:100`, main 7c92f3b 에도 같음). Post 는 `cozy-base.css:1291` 이 `inline-block` 을 둬 겹치지 않는다. Sauce CSS 는 이 회차가 고치지 않는다(종료 경계)
- 맨 위 위치에서 Sauce 768 의 그 링크는 막힘 카드 아래끝(1095px)이 화면 높이(1000px) 밖이라 측정 집합에 들어오지 않는다. 그래서 이 겹침은 지금 **검사 못 함**이다(통과가 아니다). `sauce_baseline.json` 에는 넣지 않았다(재지 않는 것을 기준선에 넣을 수 없다)
- 안쪽 스크롤 칸 밖이라 재지 못하는 요소 수(지우기 전 측정, `select.input` 절의 측정과 같은 반복): 43화면 × 1440 · 768 에서 안쪽 스크롤 칸 보이는 영역 밖에 완전히 있는 누를 수 있는 요소가 Post 밝게 114개 · 어둡게 115개 · Sauce 538개다. 가장 많은 곳은 G-23 Sauce 768(밖 25 · 안 3, 비슷한 기록 링크 두 개 포함), G-23 Sauce 1440(23), G-16 · G-18 · X-modal-handoff Sauce(21~22)다. 이 수는 9877129 전에, `scroll_top` 설정이 없는 화면은 따라가기 스크롤이 내린 위치 그대로 한 번 잰 값이다. 지금 측정은 늘 맨 위에서 하므로 맨 위 기준 수와 조금 다를 수 있다. 원자료 `/private/tmp/claude-501/-Users-jaime-git-repo-blueward-harness/949f03fe-c996-45c1-aae2-60d6b6e1ffd3/scratchpad/step4/offscreen.json`(지워질 수 있음)

### 부품 검사 누름 상태(R5) 흔들림

- 원인: `collect_states` 가 노드 목록을 한 번만 받아 올림 · 누름 · 초점 세 상태에 썼다. 그 사이 화면이 다시 그려지면 새 노드는 강제되지 않은 채 기본값으로 모였다(5회차 원자료 G-07 1440 밝게 `.qopt` 일곱 개의 올림 · 누름이 모두 기본값). 부하가 높을 때 다시 그리기가 늦어져 더 자주 일어났다
- 처리: 상태마다 노드 목록을 새로 받고, 요소 노드 추가 · 삭제를 세는 감시와 사라진 노드 수로 수집 중 다시 그리기를 알아챈다. 그러면 0.5초 뒤 처음부터 다시 모으고(최대 4번), 끝내 못 하면 「검사 못 함」 오류로 종료 코드 2 를 낸다. 다시 모은 화면은 meta `notes` 에 남는다(이번 원자료: 데모 today 1440 · 390 밝게가 두 번째 시도에서 잼)
- 양성 대조: 조각 페이지에서 노드 목록을 받은 직후 단추를 다시 그리면, 1단계(041ed23) 수집 함수는 누름 바탕을 기본값 `rgb(255, 252, 246)` 으로 모으고 고친 함수는 `rgb(239, 231, 216)` 으로 모은다(`test_collect_states_recollects_after_rerender`). 계속 다시 그리면 「검사 못 함」(`test_collect_states_reports_unmeasurable_when_always_rerendering`)

### Post `select.input` 일곱 줄

- 지운 줄: `theme-post.css` 896 · 897 · 1335 · 2057, `cozy-base.css` 203 · 204 · 762(화살표 그림 · 반복 · 자리, 어둡게 화살표, 글꼴 상속, `appearance: none`, 목록 항목 색 두 줄). 그 글을 고정하던 `test_web_console_ui.py` 의 단언 한 줄을 지우고 위 주석에서 「select 화살표는 반복·자리까지 함께」 를 뺐다
- 근거: Post 의 권한 모드 고르개는 `comboBox` 이고 `select.input` 은 Sauce 갈래에서만 만든다(`app.js:1978-1981`). Post 에 그려지는 `select` 는 숨은 값 칸 `select.ptop-pick`(`#perm-mode` 포함) 뿐이다. 테마는 설정 화면 테마 카드(`app.js:4467`)에서만 바뀌고, 바뀌면 `app.js:1458-1467` 이 지금 화면을 다시 그리므로 Sauce 때 만든 `select.input` 이 Post 에 남지 않는다
- 측정: 43화면 × Post 밝게 · 어둡게 × 1440 · 768(172조합)에서 지우기 전 · 뒤 모두 `select.input` 0개, 모든 `select` 의 계산값(바탕 그림 · 반복 · 자리 · 크기, `appearance`, 오른쪽 여백, 글꼴, 글자색, 바탕색, 첫 항목 바탕 · 글자색) 차이 0줄. 설정 화면을 Sauce 로 열어 Post 테마 카드를 누른 뒤 세션 화면(`/s/h1`, 1440 · 768)으로 가는 흐름에서도 0개

### 판정 불변 확인

- 부품 판정: 기준 원자료(이 회차 시작 때 HEAD e0d051e 에서 뜬 120회 덤프)를 옛 `console_kinds.checks` 와 새 `parts_rules` 에 태워 위반 줄 차이 0줄(1 · 3단계 뒤 각각). xfail 묶음 349 · 16 · 16 그대로
- 전체 실측: 기준(e0d051e) · 2단계 뒤 · 3단계 뒤 · 9877129 뒤 네 번 모두 위반 492줄(R-A11Y-1 선 대비 묶음)로 같고 한쪽에만 있는 줄 0줄, 측정 381 · 측정 못 함 0
- 새 양성 대조 시험 중 3단계 다섯 개는 2단계 커밋(70748fd) 코드에 돌려 의도한 이유로 실패함을 확인했다(글자 버튼 행이 빠지지 않아 R-BTN-1 위반, 옛 원자료가 종료 코드 1, 높이 39.3 이 통과, `kpath` 없음, `measure_script` 없음). 2단계의 다시 그리기 시험은 1단계 수집 함수에 같은 주입을 넣어 누름 바탕이 기본값으로 모이는 것을 확인했다. 2단계의 나머지 둘(띄우기 스크롤 되돌리기, 계속 다시 그리기 → 검사 못 함)은 옛 코드에 해당 상수 · 오류가 없어 실패할 수밖에 없고, 옛 코드에 돌려 보지는 않았다

### 최종 검증

- `CONSOLE_UI_CHECK=1` render(전체 실측 + 부품 검사 상시 절, HEAD e0116e2): 108 passed · 4 xfailed(949초). 5회차의 render 67 passed · 1 xfailed 와 `test_console_kinds.py` 32 passed · 3 xfailed 를 합친 99 passed · 4 xfailed 에 새 시험 9개(1단계 1 · 2단계 3 · 3단계 5)를 더한 수다
- `CONSOLE_MOCKUP_CHECK=1` 시안 대조: 27 passed · 1 xfailed
- 정적 검사 `scripts/check_console_ui.py`: 위반 0 · 경고 324 · 예외(ui-allow) 75
- `checker/tests` 전체(CI 와 같은 `-n auto`): 6450 passed · 23 skipped · 5 xfailed(196초). 5회차 6441 passed 에 새 시험 9개. xdist 수집 한 번은 1단계에서 `-n 4` 로 돌려 `parts_worker` 프로세스가 동시에 5개(한 벌)를 넘지 않는 것으로 확인했다(관문 실행에서는 따로 세지 않았다)
- 9877129 · a765032 뒤 마지막 HEAD(a765032)에서 다시 돌린 관문: `CONSOLE_UI_CHECK=1` render 108 passed · 4 xfailed(975초), `checker/tests` 전체 6450 passed · 23 skipped · 5 xfailed(204초). 시안 대조와 정적 검사는 바뀐 측정 함수(`check.measure_script`)를 쓰지 않아 다시 돌리지 않았다
- `/verify`(critic): e0116e2 PASS. 지적 두 개 중 지운 줄 위에 남은 대화상자 머리 주석은 같은 커밋에서 지웠고, 이 진행 기록의 옛 줄(4회차 「남긴 것」 · 「검사기를 합치는 회차에 넘길 것」 · G-23 가설 두 줄)에는 6회차 결과를 덧붙였다

### 남은 것 · 다음 회차가 알아야 할 것

- `parts_worker.py:12` 의 `import os` 는 쓰이지 않는 옛 줄이다(옮기기 전부터 있었다). 지우지 않았다
- 안쪽 스크롤 칸 아래쪽 요소는 겹침 · 누름 크기 규칙이 재지 않는다(위 G-23 절의 수). 검사기 출력의 「검사 못 함」 목록(`screens.py` 의 `UNMAKEABLE`)에도 이 항목을 넣었다. 아래쪽까지 재려면 측정 위치를 늘리는 결정이 필요하고, 새로 잡히는 위반 중 Sauce CSS 몫은 이 체인의 종료 경계 밖이다
- studio 질문으로 더한 것: 숫자 원 글자 크기(UI_RULES R-BADGE-1 12/600 ↔ v5 R9 10/600), 같은 줄 카드 높이(UI_RULES R-LAYOUT-7 「늘이지 않음」 ↔ v5 R10 「높이 같음」)

## studio 인계 반영 8회차 (2026-11-28)

studio 최종 검사(`design-skills/out/2026-11-28-console-v5-final-check/rules.md`) 규칙표 1~13 과 인계 11번(쓰지 않게 된 v5 토큰 셋)을 반영했다. 14 · 15 는 다음 회차다.

### 규칙별 반영

| 규칙 | 바꾼 곳 |
|---|---|
| 1 테두리 | `tokens.css` `--c-neutral-line` 밝게 #97825C(24줄) · 어둡게 #6D7C9E(92줄), `checker/tests/console_ui/spec.py` `BORDER` 같은 값. 어둡게는 studio 값 #617093 이 아니다(아래 「어둡게 테두리 대비」 절) |
| 2 · 3 설정은 헤더 톱니만 | `app.js:1380` 톱니를 `IconButton({ icon: 'gear', href: '/settings' })` 로, `renderPostRail` 의 설정 항목과 `.prail-sp` 빈칸 삭제. `ui.js` 의 `iconButton` 이 `href` 를 받아 `a` 로 그린다. 쓰지 않게 된 `settings` 아이콘과 ICON_MEANINGS 항목 삭제. 종 · 톱니 사이 8px 는 `theme-post.css` 의 `.ptop-gear` 왼쪽 여백(-8px)이 ui.css `margin: 0` 을 이기도록 선택자를 높였다 |
| 4 탭 선은 바깥 상자만 | `.seg` 바깥 선을 2px(`--line-w-2`)에서 1.5px(`--line-w`)로. main 도 2px 였지만 규칙 4 가 `.ui-segmented` 를 바깥 상자로 짚었다. 설정 화면 고르기 칸에도 같이 걸린다 |
| 5 라디오 같은 폭 | `.radios > [data-ui=radio]` 에 `align-self: stretch`(ui.css `flex-start` 를 이기는 선택자), `.radios` 에 `width: fit-content; max-width: 100%`. 앞의 것만 두면 768 폭에서 라디오가 606px 로 화면 폭만큼 늘어나 R-LAYOUT-4 에 걸렸다(render 관문 1차) |
| 6 장면 버튼 40 | 사무실 번들 `static/post/office/office-post.js` 23 · 38줄 `height: 38px` → `40px` |
| 7 · 9 · 11 규칙 문서 예외 | `UI_RULES.md` R-LAYOUT-7 · R-BTN-6 · R-BADGE-1 · R-STATE-1 · R-FORM-1 · R-A11Y-1 |
| 8 알림 숫자 원 | `UI_RULES.md` R-BADGE-1 에 `nb-dot`(16 높이, 10/600) 줄 |
| 10 390 메뉴 글자 | CSS 변경 없음. 설정 칸이 빠져 칸이 넓어지면서 「파이프라인」 이 들어왔다(부품 검사 F-R10 0줄) |
| 12 「기억」 | `post-home.js:146` `'기억 ' + m.text`, `UI_RULES.md` R-COPY-3 |
| 12 밝기 안내 | `app.js` 설정 화면 문장 「테마 기본은 밝게예요. 어둡게를 고르면 사무실 장면도 밤 모습으로 바뀌어요.」 |
| 13 경계 대비 예외 삭제 | `test_console_ui_render.py` 의 경계 대비 xfail 과 본 시험의 R-A11Y-1 거르기 줄 삭제 |

- 사무실 번들 `office-post.js` 는 이 체인에서 직접 고친다(그림자 0, `--of-pri` 남색, 이번 회차 장면 버튼 40px). 원본 소스는 찾지 않는다
- 길잡이 `docs/guide/harness-guide.html:633` 메뉴 목록에서 설정을 빼고 「설정은 위쪽 줄 톱니에만 있어」 를 붙였다. 새 소식 `whats_new.d/1087.json` 네 줄(plugin.json 0.10.335 그대로)

### 검사기

- 새 부품 규칙: F-R5(세로로 놓인 라디오 묶음의 폭이 같음, 가로 Segmented 는 뺌), F-R10(레일 항목 `scrollWidth > clientWidth` 이면 위반. `parts.py` 가 `sw` · `cw` 를 모은다)
- xfail 셋을 정한 결정으로 바꿈: 탭 선 · 모서리(`test_R9a_tab_border_radius`, 규칙 4), 설정 화면 고르기 선 · 모서리(`test_v3_select_settings_border_radius`, 「그대로 두는 것」 의 설정 화면 main 모양), 고른 선택지(`test_v3_select_pressed_soft` → `test_F_R7_selected_option_navy`, 「그대로 두는 것」 의 남색 바탕 + 선). 측정은 그대로 두고 기대값만 바꿨다. `rules_map.json` 의 시험 이름도 맞췄다
- 이 xfail 들이 가리던 결함 둘이 드러나 고쳤다: 종 · 톱니 사이 16px, `.seg` 바깥 선 2px(위 표)
- 양성 대조: 고치기 전 코드에서 문자열 시험이 실패, F-R10 78줄(scrollWidth 49 · 47 > clientWidth 46), F-R5 326 · 213.6 · 223.7px 를 잡음. 고친 뒤 부품 검사 위반 0 · 측정 못 함 0

### 어둡게 테두리 대비

- render 관문 1차(R-A11Y-1 거르기를 지운 뒤): 어둡게 1440 에서 9줄이 3:1 미달. 메모 카드 닫기(`po-memo-x`)와 알림의 「세션으로」(`pill.line`)가 #262E41 위 2.74, 연결 끊김 띠의 「다시 시도하기」 가 #3A3020 위 2.62. 밝게는 0줄
- 원인: studio 는 바탕 4종(바닥 #161B27 · 패널 · 입력칸 #1B2130 · 카드 #202738)에서만 대비를 계산했다(review-notes 「3.01~3.48」). 검사기는 테두리를 버튼 바깥 바탕과 비교하므로(`measure.js` 경계 대비, `backdrop(e, false)`) 측정 오류가 아니다. 규칙 1 의 목적(3:1 이상) · 규칙 13(예외 없이 통과)과 값 #617093 이 함께 성립하지 않았다
- 결정(2026-11-28 20:45 사용자 승인, 승인 페이지 `~/.agent-lanes/approval-page/runs/approval-page-20261128-203115/`): 같은 색상 · 채도에서 밝기만 올린 #6D7C9E. 대비 #3A3020 3.10 · #262E41 3.24 · 카드 3.57 · 바닥 4.12. 다른 선택지는 #617093 유지 + 9줄 예외, studio 재질문이었다
- 라디오 2줄(위 표 규칙 5)과 시험 목록의 옛 시험 이름 1건도 1차 관문에서 잡혀 고쳤다

### 최종 검증

- `CONSOLE_UI_CHECK=1` render 2차(어둡게 #6D7C9E 뒤): 전체 실측 `test_console_ui_render_has_no_violations` 통과(R-A11Y-1 0줄, 측정 못 함 0). 같은 회차 부품 검사는 「화면이 수집 중에 계속 다시 그려져」 검사 불능으로 20 errors. 같은 코드의 G-19 부품 검사가 20:37(부하 낮음)에는 통과하고 21:12(load average 102)에는 실패해 부하로 판정했다. 부하가 21 로 내려간 21:33 에 부품 검사 전체 위반 0 · 측정 못 함 0(다시 그린 화면 4개는 두 번째 시도에서 잼), 이어서 render 파일 115 passed · 1 skipped(건너뛴 1건은 위 전체 실측). xfail 은 6회차 4건 → 0건
- `CONSOLE_MOCKUP_CHECK=1` 시안 대조: 27 passed · 1 xfailed(Sauce 149줄, 그대로). 기준선 변경 없음. 첫 실행은 사용자가 띄운 데모 콘솔이 4881 을 써서 검사 불능으로 멈췄고 `CONSOLE_CHECK_PORT=4882` 로 다시 돌렸다
- 정적 검사 `scripts/check_console_ui.py`: 위반 0 · 예외(ui-allow) 75(6회차와 같음)
- `checker/tests` 전체(`-n auto`): 6440 passed · 22 skipped · 2 xfailed, 브라우저 시험 22건(부품 검사 준비 20 · 스모크 2)은 load average 103 에서 실패·검사 불능. 그 22건만 `--lf` 로 병렬 없이 다시 돌려 22 passed. 합계 6462 passed · 22 skipped · 2 xfailed(6회차 6450 · 23 · 5)
- `/verify`(critic): PASS. 지적 둘 중 swrow 단위 시험의 사실과 다른 주석은 고쳤고, `SETTINGS_SELECT` 의 `"swrow"` 가 새 건너뛰기로 도달하지 않는 값이 된 것은 남겼다. 열린 질문: 규칙 10 은 CSS 없이 설정 칸 삭제의 부수 효과로 통과하므로 메뉴 항목이 다시 늘면 재발할 수 있다(F-R10 이 390 폭에서 막는다, 360 이하는 재지 않음). `.seg` 1.5px 는 `whats_new` 에 넣지 않았다

### 남은 것 · 다음 회차가 알아야 할 것

- 규칙표 14 · 15 는 다음 회차(Sauce 시안 기준선 갱신, 안쪽 스크롤 칸 아래쪽까지 측정)
- 다음 회차에 함께 묶을 것(2026-11-28 20:30 사용자 결정): 사용자가 데모 콘솔에서 짚은 입력칸 안 「보내기」 넘침(새 작업 · 세션 아래 · 산출물 쪽), 산출물 빈 상태 카드 자리, 노랑 띠 안 버튼 높이, 헤더 프로젝트 고르기 테두리(R-FORM-1 「선 없음」 ↔ v5 R14). 결재란 모양과 색 통일감(역할 색 수 · 톤)은 그 뒤 studio 회차
- 헤더 판 칩 `.ptop-ver` 는 아직 `/settings` 로 간다. 규칙표에 없어 고치지 않았다
- `hopen --mock` 은 4881 을 쓰므로 시안 대조와 같이 돌리면 `CONSOLE_CHECK_PORT` 를 바꾼다

## studio 인계 반영 9회차 (2026-11-28)

studio 최종 검사 규칙표 14 · 15 와, 사용자가 데모 콘솔(`hopen --mock`)에서 짚은 넷(입력칸 안 「보내기」 넘침, 산출물 빈 상태 카드 자리, 노랑 띠 버튼 높이, 헤더 고르기 칸 테두리)을 반영했다. 짚은 것은 눈으로 본 판정이라 먼저 실측했다.

### 사용자가 짚은 것: 실측과 처리

| 짚은 것 | 실측 | 처리 |
|---|---|---|
| 입력칸 안 「보내기」 넘침 | Post 한 줄 입력칸 `.comp[data-ui=field-box]` 는 높이 40 · 선 1.5px 인데 버튼도 40 이라 위아래 테두리를 덮는다(+1px: G-04 홈 새 작업 입력 `form.comp`, G-15 · G-17 산출물 문서 묻기, X-perm-plain · X-plan · X-question-request). 여러 줄 입력칸(세션 화면 아래, G-07 · G-08 등 13화면)은 버튼 아래끝이 테두리에 틈 0 으로 붙고, 옆 「첨부하기」(32)와 높이가 달랐다. 세 곳 모두 재현 | R-FORM-1 이 한 줄 입력칸을 높이 40 · 좌우 12 로 고정하고 버튼은 40 · 32 두 가지뿐이라(R-BTN, v5 R6), 테두리 안에 들어가는 해법은 32 하나다. `.comp` 안 「보내기」 네 곳에 `size: 'sm'`(`flow-ui.js:808` · `:1403`, `app.js:1942` · `:3059`. `app.js:2974` 는 `.comp` 밖이라 그대로). 여러 줄 칸은 `cozy-base.css:1302` 의 `margin-bottom: var(--s-2)` 가 `ui.css:6` `.ui-btn.ui-btn.ui-btn.ui-btn { margin: 0 }`(0,6,0)에 져서 사라진 것이라 `theme-post.css:1271` 에서 선택자를 높여 되살렸다. v5 원본(af8fb92)은 상자에 `padding: 4px 4px 4px 20px` 를 줘 버튼을 안쪽 4px 에 두었고, 병합이 높이 40 · 좌우 12(R-FORM-1)로 바꾸며 그 여백이 빠졌다. `size: 'sm'` 모양은 `ui.css` 의 Post 선택자에만 있어 Sauce 는 바뀌지 않는다 |
| 산출물 빈 상태 카드 자리 | 세션 0 인 `/docs` 에서 제목 x 116, 카드 x 484(가운데 560px). 카드 제목이 두 번째 h1 이라 R-TYPE-2 에도 걸림 | 원인은 404 · 인증 끊김용 전체 화면 상태 상자(`app.js:532` `stateBox`, UI_RULES `--w-box`)를 제목 아래에 쓴 것(`flow-ui.js:899`). 「보여 줄 것이 없음」 은 `EmptyState`(R-FEEDBACK-1)라, 바로 아래 912줄 갈래와 같은 `section.light.dsec` + `UI.EmptyState` + `.acts` 버튼 줄로 바꿨다. 버튼을 `.acts` 없이 두면 화면 폭만큼 늘어나 R-LAYOUT-4 6건이 났다 |
| 노랑 띠 「이 작업용 폴더 따로 만들기」 높이 | Post 1440 · 768 밝게 · 어둡게 모두 32(`size: 'sm'`) | 위반 아님(R-BTN 40 · 32). 고치지 않았다 |
| 헤더 고르기 칸 테두리 | Post 헤더 고르기 칸은 `ui.js:246` `span.ptop-combo[data-ui=combo]`(sm). main 의 `data-ui="picker"` 를 다는 코드는 0곳 | 근거로 정함(사용자에게 올리지 않음): v5 R14 가 「닫힌 칸: 높이 헤더 32 · 화면 안 40px, 바탕 `--field`, 선 1.5px」 로 헤더 칸을 직접 정했고 R17 이 대상에 저장소 고르기를 넣었다. 병합 기준은 「구조는 main, 겉모습 결정은 v5」(인계 「사용자 의도」). 테두리는 그대로 두고 UI_RULES R-FORM-1 의 「프로젝트 고르기(Picker) 선 없음」 문장을 v5 R14 고르기 칸 규격으로 고쳤다 |

### 검사기가 놓친 이유와 고친 것 (넷이 서로 다른 갈래)

| 갈래 | 놓친 것 | 고친 것 |
|---|---|---|
| 측정 잘림 | 겹침(R-LAYOUT-4)만 `clipRect` 가 안쪽 스크롤 칸 보이는 영역으로 잘라 `height >= 4` 에서 빠졌다. 누름 크기 · 버튼 행 · offscreen · overflow · stretched · 정렬선은 처음부터 화면 높이로 자르지 않았다(`measure.js` 조사표, 결과 A) | 규칙 15. 맨 위(스크롤 0)에서 한 번 재되, 가장 가까운 세로 스크롤 조상이 같은 두 요소는 그 조상의 세로 자르기를 뺀 상자로 비교한다(`measure.js` `vScrollAnc` · `clipRect(e, skipV)`). 다른 칸이거나 붙는 · 고정 막대와의 짝은 그대로라 붙는 막대 위 겹침 오판(UI_RULES.md:167 이 막던 것)은 생기지 않고, 새 위반 집합은 옛 집합을 포함한다. 겹침 행에 `below`, 원자료에 `interactiveBelow`(아래쪽에서 후보에 든 수) |
| 규칙 없음 | 입력칸 안 버튼과 입력칸 테두리의 관계를 재는 판정이 없었다. 겹침은 누를 수 있는 요소끼리만 견줘 상자와 버튼은 대상이 아니었다. 산출물 화면 상자는 y 428 로 맨 위에서 보이는데도 8회차 관문을 지났다(측정 위치 문제가 아님) | `measure.js` `boxKids`: `[data-ui=field-box]` 안 버튼이 상자 padding box 안에서 테두리와 2px 이상 떨어져야 한다(`rules.py` `BOX_GAP`, R-LAYOUT-4 「입력칸 안 버튼이 입력칸 테두리를 덮음 / 에 붙음」). UI_RULES R-LAYOUT-4 에 한 줄 |
| 화면 목록 빠짐 | 세션 0 인 `/docs`, 양식 산출물 없는 `/docs`, 같은 폴더 노랑 띠 화면이 검사 화면 목록에 없었다 | `screens.py` 에 `X-docs-empty` · `X-docs-none` · `X-folder-busy`. 새 화면이 빈 상태 카드의 두 번째 h1(R-TYPE-2)을 바로 잡았다 |
| 죽은 규칙 | `rules.py` 의 picker 판정은 대상(`data-ui=picker`)이 화면에 없어 한 번도 돌지 않았다 | combo 판정으로 바꿈: 헤더 32 · 화면 안 40(±0.6), 모서리 10, 선 있음, 바탕 있음, 이름 필수(`measure.js` 가 `[data-ui=combo]` 닫힌 버튼을 `ui: 'combo'` 로 모음). `test_console_ui_render.py` 의 picker 단위 시험을 combo 로 |

- `screens.py` `UNMAKEABLE` 의 「안쪽 스크롤 칸 아래쪽 요소의 겹침 · 누름 크기」 항목을 지우고, UI_RULES.md:167 측정 위치 문장을 위 방식으로 고쳤다

### 양성 대조 (화면을 고치기 전 코드에 새 검사기)

- 전체 실측(408건, 측정 못 함 0, 702초): Post 밝게 · 어둡게 각 58줄, Sauce 1줄. 「보내기」 R-LAYOUT-4 108줄(19화면 × 1440 · 1024 · 768 × 두 테마, 덮음 +1px 과 붙음 +0px), 빈 상태 카드 R-TYPE-2 2줄, Sauce 768 G-23 `a[data-similar-item=655]` × `a[data-similar-item=790]` 200.8×15(`below: true`, 6회차 G-23 절의 그 겹침). 아래쪽 겹침 후보 830개(Post 밝게 274 · 어둡게 274 · Sauce 282)로 측정이 칸 아래쪽까지 닿음을 확인
- Post 에서 새로 잡힌 아래쪽 겹침은 0줄이었다
- 원자료: 스크래치패드 `rawC`(지워질 수 있음)

### 규칙 15 가 새로 잡은 Sauce 위반

- `trouble.css:100` `.tb-simrow a` 에 `display: inline-block; max-width: 100%`(Post `cozy-base.css:1288` 과 같은 짝). `line-height` 는 Sauce 가 13px 상속을 쓰는 자리라 넣지 않았다. Sauce CSS 는 규칙 15 가 잡은 이 한 줄만 고쳤다. 화면 JS(「보내기」 `size: 'sm'`, 빈 산출물 `EmptyState`)는 두 테마가 같이 쓰므로 Sauce `/docs` 빈 화면도 바뀌었다. `size: 'sm'` 모양은 Post 선택자에만 있어 Sauce 버튼 모양은 그대로다
- `sauce_baseline.json`(R-SAUCE-1 기준선)은 다시 쓰지 않았다. 새로 보이게 된 위반을 기준선에 흡수하지 않고 고쳤다

### 규칙 14: 시안 대조 Sauce 기준선

- `extract_baseline.py --from-console` 을 더해(측정은 `check_console.py` 의 `measure_screen` 을 그대로 부름, 판정 로직 · 허용 오차 불변) `baseline.json` 을 지금 Sauce 콘솔 24화면 × 1440 · 1280 값으로 새로 떴다(`_meta.source = "console-sauce"`). `known_diffs.json` 은 `screens: {}`, `test_console_matches_mockups` 의 xfail(strict) 삭제
- 149줄 가운데 44줄(22건 × 두 폭)은 치수가 아니라 `screen_config.py` 의 시안 글자(expect) 비교였다. 기준선을 바꿔도 남으므로 규칙 14 「기준은 지금 Sauce 화면」 에 따라 20건을 콘솔 글자로 바꿨다(예: G-09 「올리기」 → 「푸시하기」, G-23 「괜찮아」 → 「기록 건너뛰기」). G-14 두 건(`main.main` 의 「요구사항정의서」 · `xlsx`)은 Sauce `/docs`(G-14 상태)에 문서 목록이 없어(「아직 양식으로 뽑은 산출물이 없어요.」) 뺐다. 44줄 모두 main 7c92f3b 의 알려진 차이와 문자열이 같아 이 브랜치의 퇴행이 아니다. Sauce G-14 에 문서 목록이 없는 것이 맞는지는 이 회차가 정하지 않았다(Sauce 는 범위 밖, 규칙표에 없음)
- 시험 단언: `test_baseline_has_real_logo_and_colors` 의 바탕색을 시안 rgb(19, 35, 34) → 콘솔 rgb(19, 26, 25)(Sauce `--bg` #131a19), `test_g09_difference_on_main_before_762_763_is_caught` 는 콘솔 G-09 에 없는 요소(right · paper) 기대값을 빼고 기준선 값과 대조
- 양성 대조: `app.css:51` `.top` 위아래 여백을 14 → 40px 로 바꾸면 `test_console_matches_mockups` 가 156줄로 실패, `app.css` 한 파일만 되돌린 뒤 다시 28 passed
- 이전 회차 기록의 「149줄 · xfail」(63 · 76 · 213 · 352 · 436줄)은 그때의 사실이라 지우지 않는다. 이 회차부터 0줄 · xfail 0 이다

### 새 소식 · 길잡이

- `whats_new.d/1087.json` 두 줄(「보내기」 크기, 빈 산출물 안내 자리). plugin.json 0.10.335 그대로
- 길잡이 `docs/guide/harness-guide.html` 은 입력칸 버튼 크기 · 빈 산출물 카드를 설명하지 않아 고칠 곳이 없다

### 최종 검증

- `CONSOLE_UI_CHECK=1 pytest checker/tests/test_console_ui_render.py`(전체 실측 + 부품 검사): 116 passed, 888초. 시작 load 7.0, 끝 35.5(시안 대조 · 전체 pytest 를 옆에서 함께 돌림)
- `CONSOLE_MOCKUP_CHECK=1 CONSOLE_CHECK_PORT=4882 pytest checker/tests/console_mockup`: 28 passed(xfail 0), 두 번(258초 · 261초)
- `scripts/check_console_ui.py`: 위반 0, 예외(ui-allow) 75
- `pytest checker/tests -n auto`: 6462 passed, 22 skipped, 2 xfailed(`test_plugin_layout.py:530` · `:539` 푸시 감지 한계, 이번 변경과 무관), 198초
- 좁은 실측(G-04 · G-08 · G-15 · G-17 · G-23 · X-docs-empty · X-perm-plain · X-session-ended × 1440 · 768): 위반 0, 측정 못 함 0
- 관문 시간: 전체 실측 한 번에 걸리는 시간의 약 74%가 고정 대기(`screens.py` `wait_loaded` 1초, `apply_cfg` 0.8초)다. 화면 3개 × 테마 3 × 폭 3 을 작업자 하나로 재면 76초 중 측정 스크립트는 1.0초였다. 이번 회차에서는 고치지 않았다

### 새 검사를 지키는 시험

- 첫 `/verify`(critic)가 시험 없음으로 돌려보냈다: 새 검사 둘은 지금 화면이 위반 0 이라, 검사기가 꺼져도 전체 실측이 초록이다. 변이(`sameVa = false`, `boxKids` 수집 제거)에서 기존 조각 시험이 모두 통과하는 것으로 확인됐다
- `test_console_ui_render.py` 에 조각 시험 5개(같은 칸 아래 겹침 `below`, `interactiveBelow`, 칸 안 · 밖 짝은 겹침 아님, 스크롤 조상 없는 겹침, 입력칸 안 40 · 32 버튼 `over`)와 combo 수집 조각 1개, 판정 시험 1개(덮음 · 붙음 · 통과), `test_console_mockup.py` 에 `extract_from_console` 의 `_meta` 시험 1개를 더했다
- 변이 확인: `sameVa = false` → 겹침 시험 실패, `vScrollAnc` 를 `null` 로(규칙 15 전체 되돌림) → 겹침 · `interactiveBelow` 시험 실패, `boxKids` 수집 제거 → 버튼 `over` 시험 실패, `BOX_GAP = 0` → 「붙음」 판정 시험 실패

### 남은 것 · 다음 회차가 알아야 할 것

- `/new` 의 큰 입력 칸(`div.light.po-launch`)은 `field-box` 가 아니라 새 「입력칸 안 버튼」 판정 대상이 아니다. 지금은 「작업 시작하기」 가 칸 안쪽에 여유 있게 놓여 문제가 없다
- `extract_baseline.py:14,21` 의 `re` · `STATIC` import 는 원래부터 쓰이지 않는다. 지우지 않았다
- 다음은 인계 「남은 순서」 의 studio 디자인 3 회차(결재란 모양, 색 통일감)다
- combo 바탕 판정은 `rgb()` 형식만 읽는다. `color(srgb …)` 같은 값이면 바탕 투명으로 오탐할 수 있다(지금 화면은 `rgb` 라 나지 않음)

## studio 디자인 3 반영 11회차 (2026-11-29)

studio 디자인 3 규칙표(`design-skills/out/2026-11-29-console-v5-design-3/rules.md`) 1~3절과 R25 를 반영했다. 상태 색 다섯 톤(R1~R7), 경고 노랑 한 계열과 노랑 띠 한 모양(R8~R11), 오늘 화면 「내 세션」 단계 표(결재란)의 아이콘 · 4열 정렬 · 읽기 이름(R12~R15), 같은 상태 아이콘을 콘솔 전체 상태 표시에(R25). 컨텍스트 링(R16~R19), UI_RULES 규칙 줄 추가, R24 최종 확인은 12회차 몫이라 하지 않았다.

사무실 번들(`post/office/office-post.js`)은 이전 회차에서 직접 고쳤다(그림자 0 · `--of-pri` 남색 · 장면 버튼 40px). 원본 장면 소스가 없어 번들을 다시 빌드할 수 없으니, 번들을 고칠 때는 같은 방식으로 직접 고친다.

### 규칙별 변경

| 규칙 | 바꾼 것 |
|---|---|
| R1~R5 색 값 | `tokens.css` Post 밝게 · 어둡게 블록의 warning · danger · unknown · success · info 7값씩 70개를 규칙표 값으로(R20: 색 값은 이 블록에서만). 다른 역할 값은 그대로 |
| R6 대비 | 새 값 전부: 글자 fg 대 바탕 ≥5.05, 선 대 soft ≥3.56, on 대 fill ≥5.25. R-A11Y-1 에 걸린 톤 없음(승인 페이지로 올릴 것 없음) |
| R8 노랑 띠 한 모양 | `.banner`(info 제외) · `.folder-notice` 를 옅은 노랑 바탕(`--warn-bg`) + 황토 선(`--warn-line`) + 보통 글자로. `.tag` · `.ann.note` · 칩 채움은 `--warn-fill` 그대로. 근거: R8 끝 문장과 7회차 규칙 15 |
| R9 띠 안 버튼 | `ui.css` 의 띠 전용 버튼 선 색(`--c-neutral-line`) 규칙을 지워 보통 보조 버튼과 같게 |
| R10 연결 오류 글자 | `.banner .mcp-err` 의 `--c-warning-on` 을 지워 `.mcp-err { color: var(--attn) }`(= `--warn`) |
| R12 · R13 단계 표 | 머리 18 + 몸 28, 칸마다 상태 아이콘 하나(끝남 · 지금 · 건너뜀, 아직 안 한 칸은 비움). 지금 칸만 `--pri-soft` 바탕. 붉은 도장 · 가로줄(`em::after`) 제거. 세션이 막힘 · 확인 못 함이면 지금 칸에 그 아이콘 |
| R14 4열 정렬 | `.po-mine .po-ssa` 를 격자 `auto minmax(0, 1fr) auto 100px` 로. 상태 칸은 배지 + 상태 이름(알약 바탕 없음). 셋째 줄 항목 사이에 1px 구분선. 768 이하는 3열(단계 표 숨김) |
| R15 읽기 이름 | 단계 표 `aria-label` 「결재란: X 단계」 에 「 · 막힘」 · 「 · 확인 못 함」 접미 |
| R25 상태 아이콘 | `post-logic.js` 에 18×18 svg 도형 표 `ICON`(답 기다림 · 막힘 · 확인 못 함 · 일하는 중 · 끝남 · 건너뜀)과 `iconOf`. `theme-post.js` `BHPostScene.badge(kind, tone)` 하나가 그리고, 범례 · 왼쪽 세션 목록 · 세션 머리 줄 · 알림 · 단계 표 · 파이프라인 · 문서 검사 칸(`post-home.js` · `app.js` 3곳 · `post-pipeline.js` · `flow-ui.js`)이 모두 부른다. `glyphOf` 를 부르는 곳은 `theme-post.js` `badge` 하나(옛 라인아트 장면은 `GLYPH` 를 직접 읽고 그대로) |

- 측정기: `measure.js` 의 R-BADGE-1 「도형으로 그린 상태 기호」 갈래가 가상 요소뿐 아니라 안쪽 `svg` 그림도 도형으로 친다. UI_RULES.md 의 같은 갈래 문장에 상태 아이콘을 예로 더했다(새 규칙 줄은 아님)
- 문서 검사 칸(`flow-ui.js` `metaBox`)은 Post 에서만 그려져(`flow-ui.js:936` `isPost()`) Sauce 화면은 바뀌지 않는다. Sauce CSS 는 고치지 않았다

### 규칙표에 없어 지금 모양으로 둔 것

- 답 기다림 + 경고 톤은 ⚠ 글자 그대로(그림이 정해지지 않음). 승인 기다림 「…」 · 쉬는 중(기호 없음)은 함정 지시대로 지금 모양
- API 오류 칩(`po-stc-err`)은 배지 없이 알약 모양 그대로, 100px 칸 안에서 줄을 바꾼다
- 다시 그려짐 띠(`reload-strip`)와 「새 세션으로 넘기기」(primary)는 그대로
- 옛 규칙 `.po-mine .po-stc { width: 92px }` · `.po-stc-err { width: 150px … }` 는 기존 시험이 문자열을 고정하고 있고 뒤쪽 규칙이 덮어 남겼다

### R14 에서 적용하지 않은 두 값 (사용자 결정 대기)

규칙표 R14 는 「아바타 28px」 와 「셋째 줄 높이 16px」 를 명시한다. 둘 다 적용하지 않았고, 근거로 가를 수 없어 회차 끝에 승인 페이지로 올렸다.

- 아바타 열 28px: 시안(`drafts/icons-draft.html`)의 아바타는 28×28 빈 네모 자리표시다. 콘솔 「내 세션」 의 사람 그림은 `.po-av.sm` 30×36 이다. 28px 열에 맞추려면 사람 그림을 줄여야 하는데 그 크기를 정한 규칙이 없다. 지금은 열을 `auto`(30px)로 두었다
- 셋째 줄 16px: 시안 셋째 줄에는 PR 칩이 없다. 콘솔 셋째 줄에는 PR 칩(`prchip`)이 있고, UI_RULES R-CHIP-1 은 칩 높이를 24px 로 정한다. 두 규칙이 부딪치고 어느 쪽이 이기는지 정한 문서가 없다. 지금은 줄 높이를 정하지 않고 1×10px 구분선만 넣었다

### 정렬 실측 (데모, 「내 세션」 다섯 줄 · 두 단)

- 1440 · 1024, 밝게 · 어둡게 모두 단계 표 시작 x 가 단마다 같다(1440: 442 · 1089, 1024: 673). 상태 칸 x 도 같다(1440: 648 · 1295, 1024: 879). 배지 18×18, 상태 글자는 배지 오른쪽 26px 에서 시작
- 읽기 이름: 「결재란: 푸시하기 단계 · 막힘」, 「결재란: 푸시하기 단계 · 확인 못 함」, 「결재란: 쓰기 단계」

### 새 검사를 지키는 시험

- `test_console_ui_render.py` `test_badge_1_svg_drawn_status_icon_is_a_status_symbol_not_a_dot`: 글자 없는 18px 원 안 svg 를 상태 기호(`drawn`)로 재는지. b320b68 의 `measure.js` 에서는 「점」 으로 분류돼 실패
- `test_web_console_ui.py` `test_post_status_icons_are_drawn_shapes_from_one_table`: 아이콘 표 · 호출부 · 단계 표 · 4열 격자, 옛 라인아트 장면 표지 글자 `GLYPH` 다섯 개 유지. 옛 모양 단언 4개(`field_memo_layout` · `assigned_by_role` · `session_chips_whats_new…` · `mcp_error_readable_on_yellow_banner_in_dark`)를 새 모양으로 고쳤고, 고친 시험을 b320b68 사본에서 돌리면 4개 모두 실패

### `/verify` 가 잡은 것

- 첫 `/verify`(critic)가 FAIL: `GLYPH` 표를 `{ wait: '…' }` 로 줄여 `glyphOf` 에 다시 쓰면서, 같은 표를 읽는 옛 라인아트 장면(`theme-post.js:130` `drawPeople`, 사무실 번들이 없을 때 쓰는 대체 장면)의 사람 표지 글자 ! ✕ ? ✓ 가 사라졌다. 사무실 장면은 범위 밖(R22)이다. 관문 넷은 이 경로를 재지 않아 초록이었다
- `GLYPH` 를 HEAD 표 그대로 되돌리고 `glyphOf` 만 경고 ⚠ · 승인 기다림 … 만 돌려주게 고쳤다. 시험에 `GLYPH` 다섯 개 단언을 더했고, 줄인 표로 되돌리면 그 시험이 실패하는 것을 확인했다
- 고친 뒤 `pytest checker/tests -n auto`: 6472 passed, 22 skipped, 2 xfailed. 두 번째 `/verify`: PASS. 옛 라인아트 장면은 사무실 번들(`window.BHOfficeScene`)이 없을 때만 그려지고(`theme-post.js:211`) 콘솔은 번들을 늘 싣기 때문에 실측 화면이 이 경로에 닿지 않는다. 그래서 render · 시안 대조 관문은 다시 돌리지 않았다

### 새 소식 · 길잡이

- `whats_new.d/1087.json` 세 줄(상태 아이콘, 「내 세션」 정렬과 단계 표 아이콘, 노랑 띠 한 모양과 상태 색 톤). plugin.json 0.10.335 그대로
- 길잡이 `docs/guide/harness-guide.html` 은 단계 표 · 노랑 띠 · 상태 색을 설명하지 않아 고칠 곳이 없다. 622줄 「막힌(✕) 카드」 는 Sauce 를 포함한 공용 설명이라 그대로 두었다

### 최종 검증

- `CONSOLE_UI_CHECK=1 pytest checker/tests/test_console_ui_render.py`: 첫 회는 시안 대조 · 전체 pytest 와 동시에 돌려(load 27) 1 failed. 측정 못 함 18건(`X-modal-handoff` 전 테마 · `X-pipeline` Sauce 1024 · 768, 페이지 스크립트 DOMException)과 Sauce `X-pipeline` 1440 의 알림 말풍선 × 연결 끊김 띠 「다시 시도하기」 겹침 3줄이었다. 「다시 시도하기」 가 있는 연결 끊김 띠(`div.conn`)는 바꾸기 전 실측에 없던 요소라 부하로 서버 응답이 늦어 뜬 것으로 본다(띠를 띄우는 코드와 DOMException 본문은 확인하지 않았다). 두 화면만 다시 재니 18건 측정, 위반 0, Sauce 기준선으로 뺀 것 6건(바꾸기 전과 같음). 단독으로 다시 돌린 관문: 124 passed, 880초(load 15 → 7)
- `CONSOLE_MOCKUP_CHECK=1 CONSOLE_CHECK_PORT=4882 pytest checker/tests/console_mockup`: 29 passed, 258초(Sauce 불변)
- `scripts/check_console_ui.py`: 위반 0, 경고 325(R-LAYOUT-1), 예외(ui-allow) 75
- `pytest checker/tests -n auto`: 6472 passed, 22 skipped, 2 xfailed(9회차와 같은 `test_plugin_layout.py` 푸시 감지 한계), 206초
- 바꾸기 전 전체 실측(b320b68 사본): 408건, 측정 못 함 0, Sauce 기준선 안 162건. 바꾼 뒤 판정 위반 0 이라 요청서 질문 3번(「여기도 룰 안 지킨 거 많고」)에 대해 검사기에 남는 Post 위반은 없다. Sauce 기준선 162건은 Sauce 범위 밖이라 그대로다

### 남은 것 · 다음 회차가 알아야 할 것

- 12회차: 컨텍스트 링(R16~R19), UI_RULES 에 단계 표 · 컨텍스트 링 · 경고 한 계열 줄과 검사기 규칙 · 화면 목록, R24 최종 확인
- 사용자가 데모에서 짚은 사무실 장면 메모 흔들림(고치지 않음, 범위 밖): 사람을 누르면 메모가 카메라 이동을 따라 약 1초 동안 4px 계단으로 미끄러지고, 멈춘 뒤에도 사람 머리의 일하는 동작 때문에 4px 씩 오간다(사용자 녹화 60fps 실측: top 136 ↔ 140, left 226 ↔ 232). 원인은 `post-home.js:356` `onFocus` 가 머리 좌표가 바뀔 때마다 `placeMemo()` 를 부르고 `:314` 가 4 의 배수로 반올림하는 것으로 본다. 근거는 녹화 실측과 코드 읽기이고, 헤드리스에서 사람 누르기가 먹지 않아 재현은 하지 못했다. 같은 코드가 실제 콘솔에도 쓰이므로 데모만의 문제는 아닐 것이다. 승인된 동작 시안(머리를 따라가는 메모)을 바꾸는 일이라 사용자 결정을 받아 따로 한다
- 인계의 범위 밖 「왼쪽 세션 목록 모양」 은 고치지 않았다. 목록 안 상태 기호만 R25 에 따라 같은 아이콘으로 바뀌었다
- `parts_worker.py` 의 쓰이지 않는 import 는 이번 변경과 무관해 지우지 않았다

## studio 디자인 3 반영 12회차 (2026-11-29)

studio 디자인 3 규칙표 4절 컨텍스트 링(R16~R19), 인계 「구현할 것」 6(UI_RULES 에 단계 표 · 컨텍스트 링 · 경고 한 계열 줄, 검사기 규칙 · 화면 목록), R24 최종 확인을 했다. R14 의 두 값(「내 세션」 아바타 열 28px, 셋째 줄 높이 16px)은 사용자 답이 없어 적용하지 않았다(승인 실행 폴더 `approval-page-20261129-024421` 에 result.json 없음, 원격 페이지 DB 에 `approval/result` 문서 없음, 슬랙 DM 스레드에 답 없음. 03:50 · 05:30 · 05:48 에 확인, 06:52 에는 세 판의 result.json · 원격 DB · 슬랙 스레드 아홉 곳 모두 답 없음). 05:48 에 승인 페이지 2판(`approval-page-20261129-044153`)을 띄웠다. 2판 배경에는 컨텍스트 링이 들어간 사실을 반영했다

사무실 번들(`post/office/office-post.js`)은 이전 회차에서 직접 고쳤다(그림자 0 · `--of-pri` 남색 · 장면 버튼 40px). 원본 장면 소스가 없어 번들을 다시 빌드할 수 없으니, 번들을 고칠 때는 같은 방식으로 직접 고친다. 이 회차는 번들을 건드리지 않았다.

### 컨텍스트 링 (R16~R19)

| 자리 | 바꾼 것 |
|---|---|
| 그리는 함수 | `theme-post.js` `BHPostScene.ctx(m)` 하나. % 를 알면 `span.po-ctx[role=img][aria-label="기억 31%"]` 안에 16×16 svg(바탕 고리 + 찬 고리, 반지름 6.5, `rotate(-90 8 8)` 로 12시에서 시계 방향, `stroke-dasharray` 로 찬 만큼) + `span.po-ctx-n` 「31%」. 토큰 수만 알면 「기억 3만」 글자, 모르면 null |
| 쓰는 곳 | 오늘 화면 「내 세션」 셋째 줄(`post-home.js` `metaLine`), 파이프라인 카드(`post-pipeline.js` `ring`), 세션 점검 탭 컨텍스트 칸(`app.js` `memRing` 의 Post 갈래). `memRing` 의 Sauce 갈래와 Sauce 홈 표(`flow-ui.js` `homeTable`)는 그대로 |
| 색 | `theme-post.css` `.po-ctx*`: 찬 고리 `--c-primary-fill`(어둡게는 크림), 80% 넘음 `--c-warning-line` · 숫자 `--c-warning-fg` 12/600, 90% 이상 `--c-danger-line` · `--c-danger-fg` 12/600, 기본 숫자 12/400 `--c-text-muted`. 문턱은 `flow-logic.js` `memoryOf` 의 level 그대로 |
| 바탕 고리 | `--track` 이 아니라 `--c-neutral-active`. `--track` 은 어둡게에서 `theme-post.css:1346` 이 `--c-neutral-hover` 로 덮어, 시안(`icons-draft.html` 어둡게 `--track:#343E57` = `--c-neutral-active`)과 달라진다 |
| 지운 것 | 옛 글자 표시 CSS `span.po-mem` · `.warn` · `.hot`, `.po-rt .t3 .mono.warn` · `.hot`(쓰는 곳 0). 점검 탭의 `div.po-mem` 배치 규칙은 그대로 |
| 시안 CSS 에서 옮기지 않은 것 | 시안의 `.t3 { height: 16px }` 는 R14 셋째 줄 높이(사용자 결정 대기)라 옮기지 않았다. 링은 지금 셋째 줄(줄바꿈 · PR 칩 24px) 안에 들어갔다 |

- `app.js` `memRing` 은 `window.BHPostScene` 이 없을 때 null 을 돌려준다. 가짜 DOM 스모크(`checker/tests/console_ui_smoke.js`)는 theme-post.js 를 싣지 않아 그대로 부르면 4건이 TypeError 로 실패했다. 실화면은 theme-post.js 가 먼저 실린다
- 왼쪽 세션 목록(Post `renderSide`)의 `mem = memRing(s)` 는 줄에 그려지지 않는 값이다(전부터). 왼쪽 목록 모양은 범위 밖이라 새로 그리지 않았다
- R19: 「기억 N%」 글자를 그리던 Post 자리 셋이 모두 링이 됐다. 점검 탭 기술 칸의 「컨텍스트 31%」(`app.js` 기술 dl)는 「기억 N%」 표시가 아니라 이름 · 값 줄이라 그대로다. 설명 글 속 「컨텍스트」 낱말도 그대로

### UI_RULES 새 규칙 줄과 검사기

| 규칙 | 문서(`UI_RULES.md` 4절) | 측정(`measure.js` `visual()`) | 판정(`rules.py`) |
|---|---|---|---|
| R-STEPS-1 단계 표는 한 모양 | 칸 64 × 머리 18 + 몸 28, 선 1.5 · 모서리 6, 칸마다 도형 상태 기호 하나 이하, 색 바탕은 일하는 칸에만, 같은 단 시작선 같음. 아바타 열 · 셋째 줄 높이는 정하지 않아 규칙에 없음을 적음 | `out.steps`: 표마다 모서리 · 선 굵기 · 단 키(줄의 x + 패널), 칸마다 크기 · 머리 · 몸 · 바탕 · 배지 수와 크기 · 일하는 중 여부 | `r_steps_1` |
| R-RING-1 컨텍스트 사용량은 링 + 숫자 | R16~R19 값 그대로, 화면 읽기용 이름 「기억 31%」, 토큰만 알면 「기억 3만」, Sauce 는 종전 링 | `out.ring`(링 크기 · 숫자 사이 · 선 굵기 · 끝 모양 · 찬 고리 · 바탕 고리 색 · 숫자 글자 · 크기 · 굵기 · 색 · 이름), `out.ringText`(화면 글자에 남은 「기억 N%」) | `r_ring_1`, 링이 있어야 할 오늘 화면(G-11 · X-post-rich · X-post-calm · X-post-mem)에 링 0개면 `x_ring_1` |
| R-WARN-1 경고는 한 노랑 계열 | 노랑 띠 둘(`.banner.mem` · `.folder-notice`) 바탕 · 선 · 글자 · 모서리, 경고 글자(「PR 아직」 · `.note-attn` · 80% 넘음)는 `--c-warning-fg` 하나. 실패를 알리는 줄(`role="alert"` · `data-alert`)은 오류라 danger. 경고 배지 · 칩 채움은 다루지 않음 | `out.warnBand`, `out.warnText`(`.note-attn:not([role=alert]):not([data-alert])` · `.po-ctx.warn .po-ctx-n` · `[data-cell="pr"] .w`) | `r_warn_1` |

- 세 규칙은 `EVERY_WIDTH` 에 넣어 1024 에서도 판정한다. `SAUCE_RULES` 에는 넣지 않았다(Post 만)
- 토큰 값을 못 읽으면 통과가 아니라 「검사 못 함」 위반을 낸다
- 선 굵기는 계산값 1px 도 1.5px 로 받는다. 이 크롬은 1.5px 선을 1px 로 돌려주고, 기존 부품 검사(`parts_rules.py` V5-R1R2)도 같은 기준이다. 처음 판정은 이것을 몰라 고치기 전 화면에서 단계 표 16건 · 노랑 띠 8건을 잘못 잡았다
- 화면 목록: `screens.py` 에 Post 전용 `X-post-mem` 을 더했다. G-11 을 띄운 뒤 G-11 의 내 프로젝트 폴더(`proj-g11`)에 92% · 85% 세션을 더한다. 「내 세션」 은 고른 프로젝트의 세션만 보이므로, 처음처럼 다른 폴더에 만들면 그 한 줄만 보여 노랑 문턱과 여러 줄 시작선을 재지 못했다. G-11 · `_hub_world` 는 Sauce 시안 대조가 같이 써서 고치지 않았다
- X-pipeline 은 파이프라인 카드가 하나도 없는 화면(머리 · 안내만)이라 링이 있어야 할 화면에서 뺐다
- 링 자리 셋 중 점검 탭과 파이프라인 카드는 처음 측정에서 그려진 적이 없었다(G-07 · G-08 · G-18 은 점검 탭 「컨텍스트」 가 닫혀 있고, X-pipeline 은 카드가 없다). 그래서 Post 전용 화면 둘을 더하고 `RING_SCREENS` 와 UI_RULES R-RING-1 검사 문장에 넣었다
  - `X-post-insp-ctx`: G-11 의 내 프로젝트에 92% 세션(`h4`)을 더하고 `/s/h4` 에서 `#po-tab-2` 를 눌러 「컨텍스트」 탭을 연다
  - `X-post-pipeline-ring`: `proj-xpl` 의 SRS 에 `REQ-001` 줄을 커밋 · push 하고 origin 을 로컬 bare 로 돌린 뒤(`/api/pipeline` 이 `git fetch origin main` 을 한다, `demo.py:281` 과 같은 방법), 제목에 `REQ-001` 이 든 42% 세션을 만든다
  - 링 실측: 두 화면 × 밝게 · 어둡게 × 1440 · 1024 = 8건, R-RING-1 위반 0(점검 탭 92% 빨강 · 12/600, 카드 42% 기본 · 12/400, 크기 16 · 사이 4 · 선 2.5 · round)

### 새 검사가 고치기 전 화면에서 실패하는지

- 고치기 전 화면(검사기만 바꾼 상태)에서 R24 화면 아홉(G-11 · X-post-rich · X-post-calm · X-post-mem · X-pipeline · X-folder-busy · G-18 · G-07 · G-08) × 밝게 · 어둡게 × 1440 · 1024 = 36건 측정, 측정 못 함 0. R-RING-1 24건(링 0개, 「기억 42%」 · 「기억 92%」 글자 남음), R-STEPS-1 · R-WARN-1 0건(11회차가 이미 맞춤)
- 고친 뒤 같은 36건: 위반 0. X-post-mem 은 문턱 셋(42% 기본 · 85% 노랑 · 92% 빨강)이 모두 잡히고, 단계 표 시작선이 1440 은 442 · 1089, 1024 는 673 으로 단마다 같다(11회차 데모 실측과 같은 값). 밝게 찬 고리 #24304a · 숫자 #5b647d, 어둡게 #f3eee3 · #9ca3b5, 빨강 밝게 #b4513f · #9a3a2c, 어둡게 #c4705f · #e9a193
- 합성 입력 시험(`test_console_ui_render.py` 상시 절): `r_steps_1` · `r_ring_1` · `x_ring_1` · `r_warn_1` 마다 맞는 입력은 위반 0, 규칙 조각마다 깬 입력은 위반
- 링 함수 단위 시험(`test_web_console_ui.py` `test_context_ring_builder_speaks_percent_or_tokens`, 가짜 DOM `node -e`): 모름 → null, 토큰 「기억 3만」 · 「기억 <1만」, 31% 구조 · `stroke-dasharray 12.7 40.8` · `rotate(-90 8 8)`, warn · hot class, 0% 는 찬 고리 없음
- 옛 글자를 고정하던 시험 셋을 새 사실로 고쳤다(`test_post_home_B_session_chips…`, `test_final_check_usage_word_memory`, `test_post_status_icons_are_drawn_shapes_from_one_table` 의 export 모양)

### R24 최종 확인

- 화면: 오늘 화면 G-11 · X-post-rich(그리고 X-post-calm · X-post-mem), 세션 화면 G-07 · G-08 · X-folder-busy(그리고 G-18 · X-pipeline) × 밝게 · 어둡게 × 1440 · 1024. 판정은 위 표대로 위반 0(측정 36건, 측정 못 함 0). R-TOKEN · 3:1(R-A11Y-1) · 상태 칩(R-CHIP-1 · R-BADGE-1)과 새 규칙 셋 모두 0. 1024 에서도 새 규칙 셋이 돌았다(`EVERY_WIDTH`)
- 관문은 하나씩 차례로 돌렸다(load 5 안팎)
  - `scripts/check_console_ui.py`: 위반 0, 경고 326(R-LAYOUT-1, 11회차 325 에서 `.po-ctx` 의 `inline-flex` 하나 늘어남), 예외(ui-allow) 75
  - `CONSOLE_UI_CHECK=1 pytest checker/tests/test_console_ui_render.py`(단독): 137 passed, 1008초(11회차 124 + 새 합성 입력 시험)
  - `CONSOLE_MOCKUP_CHECK=1 CONSOLE_CHECK_PORT=4882 pytest checker/tests/console_mockup`: 29 passed, 251초(Sauce 불변)
  - `pytest checker/tests`: 6486 passed, 22 skipped, 2 xfailed(11회차와 같은 `test_plugin_layout.py` 두 건), 1254초
- R14 두 값은 결정 대기로 적용하지 않았으므로, 규칙표 전체 가운데 R14 의 「아바타 28px」 · 「셋째 줄 16px」 만 지키지 않은 상태다
- 위 관문 넷은 첫 묶음(커밋 f0355f9) 판이다. 그 뒤 0% 판정, 새 화면 둘, 파이프라인 줄높이, 기억 배너 버튼 오른쪽 끝을 고치고 관문 넷을 다시 돌렸다(`gates2`)
  - `scripts/check_console_ui.py`: 위반 0, 경고 326, 예외 75
  - `CONSOLE_UI_CHECK=1` render(단독): 1 failed, 137 passed, 996초. 실패는 `X-post-pipeline-ring` 768 폭의 R-LAYOUT-4 2건(밝게 · 어둡게): 좁은 화면 칸 머리 접기 버튼 `h3 > button.ui-row-button.po-pl-lh` 가 676px 로 줄 폭을 다 차지하고 글은 72.9px
  - `CONSOLE_MOCKUP_CHECK=1 CONSOLE_CHECK_PORT=4882`: 29 passed, 249초(Sauce 불변)
  - `pytest checker/tests`: 6487 passed, 22 skipped, 2 xfailed, 1306초
- 칸 머리 실패는 규칙끼리 부딪친다. UI_RULES R-LAYOUT-4 는 「버튼 · 칩 · `details` 요약 줄은 내용 폭만큼만」 이고, `ui.js:432` RowButton 설명은 「줄 · 카드 전체가 눌리는 것(…접기 머리). 모양은 카드라 버튼 규격에서 빠진다」 이다. 측정(`measure.js` 3) 늘어난 단추)은 RowButton 도 버튼처럼 재고, 글이 줄을 채우는 폴더 줄 · 종류 줄은 통과하며 글이 짧은 칸 머리만 걸린다. 좁은 화면 칸 머리 접힘은 `2026-11-18-post-verify-A.md` 에서 들어왔고, 넓은 화면 칸 머리와 같은 모양(개수 · 화살표 오른쪽 끝)이다. 처음에는 근거로 가를 수 없다고 보고 「줄 전체 유지 + 규칙 예외」 를 권고해 승인 페이지 3판(`approval-page-20261129-063745`)에 R14 두 값과 함께 올렸다. 그 뒤 8회차 선례(설정 화면 라디오 줄이 768 에서 606px 로 늘어난 것을 R-LAYOUT-4 위반으로 보고 `.radios` 에 `width: fit-content`, 위 「5 라디오 같은 폭」 줄)와, `ui.js` 설명이 RowButton 을 빼 주는 것은 버튼 규격(R-BTN-1 · 3 · 4)뿐이라는 점을 대조해 권고를 「내용 폭으로 줄임」 으로 바꾸고 같은 주소 · 같은 PIN 으로 다시 게시했다(06:50). 고르는 것은 사용자 몫으로 둔다(줄이면 좁은 화면에서 누르는 범위가 줄어든다). 결정이 날 때까지 이 묶음은 커밋하지 않는다

### `/verify` 가 잡은 것

- 첫 `/verify`(critic)가 FAIL: 0% 링을 판정이 위반으로 잡는다. 그리는 함수는 0% 에서 찬 고리를 두지 않는데(`ctx` 의 `m.pct > 0`), `r_ring_1` 은 찬 고리의 색 · 선 굵기 · 끝 모양을 요구했다. `memoryOf` 는 토큰이 있고 반올림한 % 가 0 이면(100만 창에 3천 토큰) `pct` 0 을 돌려주므로 실제로 생기는 값이다. 지금 화면 목록에는 0% 세션이 없어 관문이 초록이었다
- `r_ring_1` 은 숫자가 「0%」 이고 찬 고리가 없을 때만 찬 고리 검사를 건너뛴다(바탕 고리 · 크기 · 숫자는 그대로 본다). 합성 입력 시험 `test_ring_1_zero_percent_ring_has_no_arc_and_still_passes` 는 고치기 전 판정에서 실패, 고친 뒤 통과. 31% 인데 찬 고리가 없으면 여전히 위반이다. 원자료 셋(고치기 전 · 고친 뒤 · X-post-mem)을 다시 판정해도 결과가 같다(24건 · 0건 · 0건). 고친 뒤 `pytest checker/tests/test_console_ui_render.py checker/tests/test_console_ui_static.py`: 179 passed, 1 skipped(브라우저 전체 실측, 위 관문에서 통과)

### 새 화면이 드러낸 기존 결함 셋

새 화면 둘을 처음 재자 링 밖에서 1440 · 1024 에서 위반 8건(밝게 · 어둡게 각 4), 관문 render 의 768 에서 2건이 나왔다. 세 곳 모두 전에는 재는 화면이 없었다. 앞의 둘은 고쳤고, 768 칸 머리는 아래 「R24 최종 확인」 에 적은 대로 결정 대기다.

- 파이프라인 카드 글자(R-TYPE-1 6건): 요구사항 번호 `.po-pl-no`, 칸 머리 개수 `.po-pl-lh > b`, 카드 번호 `.po-pl-rid` 의 `font:` 단축 속성이 줄높이를 `normal` 로 되돌렸다. `post-pipeline.css:17` · `:18` · `:34` 에 `--t-label-lh` · `--t-caption-lh` 만 붙였다(크기 · 굵기 · 색 그대로). 실측 줄높이 15.6 · 18px
- 기억 배너 버튼(R-BTN-4 2건): 관리하지 않는(터미널) 세션이 90% 를 넘으면 배너에 「계속하기」 하나만 남고, 1440 에서 설명 다음 줄 왼쪽으로 떨어졌다. 승인된 띠 시안(`drafts/band-options.html` · `gate-draft.html`, `justify-content: space-between`)도 버튼을 띠 오른쪽 끝에 둔다. `theme-post.css` `.banner.mem .mem-acts` 에 `margin-left: auto` 를 더해 다음 줄로 내려가도 오른쪽 끝에 선다. 다시 잰 X-post-insp-ctx · X-post-pipeline-ring · G-18 · X-post-mem · G-07 × 테마 둘 × 폭 둘 = 20건 위반 0
- G-18 은 같은 배너인데 위반이 없었다. 단추 셋이 묶음 폭에 꼭 맞아 측정이 `segmented-fill` 로 잡고, `rules.py` `_action` 이 그 모양을 R-BTN-4 판정에서 통째로 뺀다. 폭에 맞게 줄어드는 여러 단추 묶음은 R-BTN-4 가 보지 못한다는 뜻이다. 판정기 설계에 대한 일이라 이번에는 고치지 않고 적어 둔다

### 새 소식 · 길잡이

- `whats_new.d/1087.json`: 「오늘 화면 세션 목록의 사용량도 다른 화면처럼 「기억 93%」 로 보여 줘요」 를 링 설명으로 바꿨다. 그 문장의 끝(「보여 줘요」 두 번)은 「토큰 수만 글자로 나와요」 로 다듬었다. plugin.json 0.10.335 그대로
- 길잡이 `docs/guide/harness-guide.html` 의 Post 오늘 화면 「내 세션」 줄 설명이 11회차 전 모양(초록 결재 도장 · 남색 줄)이라, 이슈 번호와 컨텍스트 링 · 단계 표 아이콘 · 지금 칸만 색 바탕 · 상태 칩 아이콘으로 고쳤다. 병합 뒤 아티팩트에 다시 올린다(`docs/guide/README.md`)
- 같은 줄 앞부분의 왼쪽 세션 목록 설명(「세션마다 기억 사용량 글자 `기억 31%`」)은 전부터 틀려 있었다. Post 왼쪽 목록은 줄 앞에 세션 그림을 두고 기억 표시가 없으며(`app.js` `postSideList`, `mem = memRing(s)` 는 그리지 않는 값), Sauce 는 기억 고리다. 「세션마다 이름 · 단계 막대 · 한 줄 상태, 줄 앞에는 Cozy Office 는 세션 그림, Sauce 는 기억 사용량 고리」 로 고쳤다

### 남은 것

- R14 두 값: 사용자 결정 대기. 승인 페이지 세 판이 열려 있다(1판 `approval-page-20261129-024421`, 2판 `approval-page-20261129-044153`, 3판 `approval-page-20261129-063745`. 1 · 2판은 원격 페이지와 슬랙 DM 도 있다). 답은 세 곳 모두에서 확인한다. 3판이 가장 새 판이다
- R-BTN-4 판정이 `segmented-fill` 묶음을 보지 못하는 것(위)
- 파이프라인 칸 머리 폭: 사용자 결정 대기(승인 페이지 3판). 그때까지 render 관문 1건 실패, 마지막 묶음 미커밋
- `measure.js` 에 `function vis` 가 세 스코프에 따로 있다(6 · 550 · 864줄)(동작 문제 없음, 이번 변경과 무관해 그대로)
- 결정 셋은 07:26 에 승인 페이지 2 · 3판으로 도착했다: 아바타 28px 로 맞춤, 셋째 줄 16px 고정과 PR 은 글자, 칸 머리 내용 폭으로 줄임. 반영과 마지막 묶음 커밋은 13회차가 한다

## studio 디자인 3 반영 13회차 (2026-11-29)

사용자가 승인 페이지 2 · 3판(07:26, `approval-page-20261129-044153` · `approval-page-20261129-063745` 의 `result.json`)으로 정한 결정 셋을 반영하고, 12회차가 남긴 미커밋 묶음과 함께 커밋했다. 사무실 번들 `office-post.js` 는 앞 회차에 직접 고친 상태(그림자 0 · `--of-pri` 남색) 그대로이고 이 회차는 건드리지 않았다.

### 결정별 변경

| 결정 | 바꾼 곳 | 실측(고치기 전 → 뒤) |
| --- | --- | --- |
| 아바타 28px 로 맞춤 | `theme-post.css` `.po-mine .po-ssa` 격자 첫 열 `auto` → `28px`(넓은 화면 4열과 768 이하 3열 둘 다), `.po-mine .po-av.sm` 28×34, `.po-mine .po-av.po-av-letter` 28×28. 왼쪽 세션 목록 · 접힌 칸 · 메모 줄의 작은 그림(`.po-av.sm` 30×36)은 그대로 | 열 30px · 그림 30×36 → 열 28px · 그림 28×34 |
| 셋째 줄 16px 고정, PR 은 글자 | `post-home.js` `metaLine` 의 PR 을 `prchip` 칩에서 `po-prt` 글자(같은 class 로 `pass` · `fail` · `pending`)로. `.po-rt .t3` 를 `nowrap` · `height: 16px` · `overflow: hidden`, 항목은 줄지 않고 PR 글자만 말줄임. 색은 앞 칩과 같은 역할 색(통과 `--ok`, 실패 `--err`, 진행 중 `--sec`, 그 밖은 줄 색 `--muted`). 줄높이는 caption 토큰(18px) 그대로 두고 높이로 16px 을 맞췄다(R-TYPE-1 이 줄높이를 토큰과 대조한다). 쓰이지 않게 된 `.po-rt .t3 .prchip` 한 줄은 지웠다. 다른 화면의 PR 칩은 그대로 | 셋째 줄 18px(PR 이 있으면 칩 때문에 24px) → 16px, 넘침 없음(1440 · 768 · 390) |
| 칸 머리 내용 폭으로 줄임 | `post-pipeline.css` `button.po-pl-lh` 에 `width: fit-content; max-width: 100%`(8회차 `.radios` 와 같은 방식). 넓은 화면의 `div.po-pl-lh` 는 100% 그대로라 개수가 오른쪽 끝에 남는다. UI_RULES R-LAYOUT-4 문장은 고치지 않았다 | 768 접기 머리 676px(글 72.9px) → 본문 폭 80% 문턱 아래라 늘어남 측정 대상 아님 |

### 규칙과 검사기

- UI_RULES R-STEPS-1 의 「아바타 열 폭과 셋째 줄 높이는 아직 정하지 않아 이 규칙에 없다」 를 지우고 두 값과 PR 글자를 규칙 줄로 적었다(근거: 사용자 결정 2026-11-29)
- `measure.js` 에 `out.mine`(「내 세션」 줄마다 첫 열 폭, 아바타 종류 · 크기, 셋째 줄 높이 · 넘침 · 칩 수 · PR 글자 수), `rules.py` `r_steps_1` 에 그 판정, 화면 묶음 판정 `x_steps_1` 을 더했다
- 빈 모집단 막기: 기존 측정 화면에는 「내 세션」 줄에 PR 이 붙은 세션이 없어서 「칩 없음」 판정이 아무것도 재지 않고 통과할 수 있었다. 새 화면 `X-post-mine-pr`(G-11 + 내 프로젝트 브랜치의 PR #12, 검사 통과)를 더하고, `x_steps_1` 은 그 화면에서 사람 그림과 PR 글자가 함께 있는 줄이 0개면 위반으로 잡는다
- 함정: 세션 PR(`flowPr`)은 브랜치로 찾은 PR 이 아니라 그 세션이 만든 PR(`hooks_api.py` `PR_CREATE` 에 맞는 Bash 명령과 응답의 PR 주소 → `prCreated` → `flows.evaluate` 의 `createdPr`)만 붙는다. 처음에는 `set_gh` 만 바꿔 PR 이 붙지 않았고, 화면 준비 조건이 늦게 맞아도 측정은 그대로 진행돼 잰 줄에 PR 글자 0 이었다. 화면이 Bash PR 만들기 이벤트를 보내고 `flowPr.number == 12` 를 기다리게 했다

### 고치기 전 실패

- 화면: CSS · JS 를 고치기 전에 새 측정 · 판정으로 G-11 · X-post-rich · X-post-calm · X-post-pipeline-ring(밝게, 1440 · 768)을 쟀더니 R-STEPS-1 27건(아바타 열 30px · 아바타 폭 30 · 그림 높이 36 · 셋째 줄 18) + R-LAYOUT-4 1건(칸 머리 676px). `X-post-mine-pr` 은 셋째 줄 24px · 셋째 줄 칩 1개도 잡혔다. 고친 뒤 같은 화면 넷 + X-post-mem 을 밝게 · 어둡게 × 1440 · 768 · 390 으로 다시 재서 R-STEPS-1 · R-LAYOUT-4 0건(390 의 R-LAYOUT-5 8건은 관문이 재지 않는 폭에서 늘 나오는 본문 최소 폭 판정이라 이 변경과 무관)
- 합성 입력 시험 셋(`test_steps_1_my_session_row_*`, `test_steps_1_pr_row_must_be_measured_on_its_screen`): HEAD 의 `rules.py` 로 돌리면 둘이 실패하고, 고친 판정에서는 통과한다

### 새 소식 · 길잡이

- 새 소식: 「내 세션」 줄에 셋째 줄 PR 글자 한 문장, 좁은 화면 칸 머리 한 줄을 더했다. 글쓰기 기준(`ai-writing-polish`, 끝까지 읽음)으로 바꾼 문장과 12회차 문장을 보니 「보여 줘요」 가 네 번 반복돼(L1-3) 이번 문장은 「적어요」, 12회차 컨텍스트 문장은 「표시해요」 로 바꿨다. 대시 · 번역투 · 문체 섞임은 없었다
- 길잡이: 「내 세션」 줄 설명에 연결된 PR 이 칩이 아니라 글자이고 검사 결과 색이라는 구절을 더했다. 좁은 화면 칸 머리 폭은 길잡이가 설명하지 않는 세부라 고치지 않았다

### 관문

- `scripts/check_console_ui.py`: 위반 0, 경고 326, 예외 75
- `CONSOLE_UI_CHECK=1` render(단독): 141 passed, 1000초(12회차의 칸 머리 768 실패 해소)
- `CONSOLE_MOCKUP_CHECK=1 CONSOLE_CHECK_PORT=4882` 시안 대조: 29 passed, 259초(Sauce 불변)
- `pytest checker/tests`: 1 failed, 6489 passed, 22 skipped, 2 xfailed, 1282초. 실패는 `test_web_console_ui.py::test_post_status_icons_are_drawn_shapes_from_one_table` 이 11회차 격자 문자열(첫 열 `auto`)을 고정한 단언이라 결정 값 `28px` 로 고쳤고, 그 파일을 다시 돌려 257 passed
- `/verify`(critic): PASS. 참고 지적 넷(통과를 막지 않음) 가운데 둘은 남은 것으로 적는다

### 남은 것

- 글자 아바타(번들이 없을 때) 28×28 은 실측 화면이 없다. 시험 콘솔은 늘 사무실 번들을 실어 글자 아바타 경로를 그리지 않고, `r_steps_1` 도 글자 아바타는 폭만 본다
- 셋째 줄 PR 글자가 좁은 폭에서 말줄임으로 잘려도 `t3Over` 는 줄 전체의 넘침만 보아 잡지 못한다(지금 측정 폭 1440 · 768 · 390 에서는 잘리지 않음). 잘린 글을 보여 줄 `title` 은 규칙표에 없는 겉모습이라 넣지 않았다
- 무관한 dead code(지우지 않음): `measure.js` 의 `function vis` 세 정의, `parts_worker.py` 의 쓰이지 않는 `import os`

## 사용자 지적 묶음 14회차 (2026-11-29)

13회차 커밋(fc6bf03) 뒤 사용자가 실제 콘솔 화면에서 짚은 것 일곱 가지를 고치고, 같은 종류를 다시 놓치지 않게 판정을 더했다. 사용자 지시: 「싹 다 진행하고 커밋하고 main 머지까지」.

| 지적 | 원인 | 고친 것 |
|---|---|---|
| 막힌 단계 알약 「✕ 푸시하기」 만 글자가 위에 붙음 | JS 가 막힘 알약에 `blk` class 를 붙이는데 `cozy-base.css:1063` 의 범용 `.blk { display: block }` 이 `:where()` 로 감싼 `.step { display: flex }` 를 이김. 줄이 36px 로 늘어나면 block 알약 글자만 위에 남음(G-16 실측 글자 −6px) | 상태 class 를 `is-blocked` 로(`app.js` · `theme-post.css` 두 줄 · 결재란 `post-home.js`) |
| 안 깨진 알약도 여백이 어색함 | 같은 알약에 여백 두 벌: 끝남 · 지금 4 · 16, 남음 · 다음 8 · 12(`theme-post.css` 점선 상자 규칙) | 상태와 상관없이 8 · 12, 높이 36 한 벌 |
| 「다시 확인하기」 만 테두리 없음 | 승인 기다림 화면에서 이 버튼만 글자 버튼(`skiplink`, v5 R9a 상자 없음)인데 옆 「다른 작업 하러 가기」 는 상자 버튼. 같은 모양이 G-09 · 일반 할 일 카드의 「이 단계 건너뛰기」 에도 있음 | 세 곳을 `pill line` 으로. 혼자 놓인 글자 버튼(되돌리기 열기, 닫기, 그래도 다음 단계 보기)은 v5 R9a 그대로 |
| 파이프라인 카드 아이콘이 두 줄 사이에 뜸 | `.po-pl-req > .po-st { grid-row: span 2 }` + 가운데 정렬(번호 줄과 11.8px 어긋남) | 첫 줄(`grid-row: 1`)에 맞춤 |
| 사무실 장면 메모(말풍선) 떨림 | 10회차가 녹화로 원인을 찾고 「승인된 동작 시안이라」 고치지 않았던 것. 장면은 머리 좌표가 1px 만 바뀌어도 `onFocus` 를 부르고, `placeMemo` 가 자리를 4 의 배수로 반올림 → 카메라를 따라갈 때 4px 계단, 멈춘 뒤 머리 동작에 4px 왕복 | `BHPostLogic.memoGate`: 최근 0.3초 좌표 범위가 dead(max(8, 머리 반지름 × 0.4)) 를 넘으면 매 프레임 1px 단위로 따라가고, 아니면 머리 동작으로 보고 그대로 둔다. 움직임이 멈추면 0.32초 뒤 한 번 4 의 배수 자리로(R-SPACE-1 은 떠 있는 메모의 top · left 도 잰다). 사람 누르기는 헤드리스에서 먹지 않아, 녹화 실측 모양의 좌표 열로만 시험했다 |
| 왼쪽 세션 목록에 컨텍스트 링 없음 | 12회차가 「왼쪽 목록 모양은 범위 밖」 으로 넘김. 2026-11-28 사용자 결정은 「세션 줄 · 파이프라인 카드 · 오늘 화면 세션 목록」 모두였다(R-COPY-3 예외 줄). `renderSide` 가 `mem = memRing(s)` 를 만들고 버리고 있었음 | 단계 막대 오른쪽 끝에 링(`span.po-sbar`) |
| 오늘 화면 아래 칸 버튼 위치가 카드마다 다름 | `.po-foot .fixpr > .pill { margin-top: auto }` 를 ui.css 의 `.ui-btn ×4 { margin: 0 }` 이 이김(G-24 「AI 에게 고치라고 하기」 가 바닥에서 51.4px) | 더 높은 선택자로 `margin-top: auto` |

### 규칙과 판정

- UI_RULES: R-LAYOUT-3(순서 알약 한 벌, 상태 class 이름이 범용 class 와 겹치지 않게), R-LAYOUT-7(두 줄 카드 앞 아이콘은 첫 줄), R-BTN-1(같은 줄 버튼은 같은 종류), 새 R-BTN-7(카드 안 버튼은 카드 바닥 왼쪽), R-RING-1(왼쪽 세션 목록 줄)
- 측정 `measure.js`: `pills` · `plIcon` · `leftList` · `footBtns` · `btnRows`
- 판정 `rules.py`: `r_layout_3` · `r_layout_7_icon` · `r_btn_7` · `r_btn_1_row` · `x_ring_1_left`(`LEFT_RING_SCREENS = {X-post-insp-ctx}`. 홈은 왼쪽 목록이 `display: none` 이라 처음 고른 X-post-mem 은 빈 모집단이었다. 넓은 화면에서 목록을 못 재면 「검사 못 함」 으로 낸다)
- 시험: 합성 판정 다섯(`test_console_ui_render.py`), 메모 따라가기(`test_web_console_ui.py::test_post_memo_does_not_jitter_with_head_motion`)

### 고치기 전 실패

- 새 판정을 HEAD(fc6bf03) 작업 트리에 복사해 G-09 · G-10 · G-16 · G-24 · X-post-insp-ctx · X-post-pipeline-ring × 밝게 · 어둡게 1440 을 쟀다: R-LAYOUT-3 12 · R-BTN-1 6 · R-BTN-7 2 · R-LAYOUT-7 2 · R-RING-1 2, 합 24건. 고친 뒤 같은 화면(+ X-modal-skip)에서 0건
- 합성 판정 다섯은 HEAD `rules.py` 에서 5 failed, 지금 5 passed
- 메모 시험은 고치기 전 `post-logic.js` · `post-home.js` 로 실패(`memoGate` 없음). 시험 안의 고치기 전 식(4 의 배수 반올림)은 머리 동작 ±3px 만으로 메모 자리가 바뀌는 것을 재현한다
- 고친 직후 R-SPACE-1 4건(메모 top · left 가 4 의 배수가 아님)이 새로 생겨, 멈춘 자리만 4 의 배수로 맞추는 방식으로 바꿨다

### 남은 것

- 문구와 글자 스타일 전수 정리(사용자 지시 「말투고 뭐고 싹 다」 · 「어떤 건 헤딩이고 어떤 건 볼드고 어떤 건 힌트.. 제발 룰대로」): 화면 글 전체를 R-COPY · ai-writing-polish 로, 카드 안 제목 · 본문 · 힌트를 R-TYPE-1 일곱 스타일 역할로 맞추는 일. 예: 홈 「최근 산출물」 의 「이번 주에 1개 뽑았어요」(「뽑다」 를 양식 내보내기 뜻으로 일곱 문구가 씀), 아래 칸 카드마다 다른 제목 · 굵은 글 · 옅은 글. 다음 회차 몫
- 엔진 태그: origin 태그가 v0.10.322 에서 멈췄고 `stable` 은 2026-11-17 #1063 커밋이다. 2026-11-17 14:43 뒤로 이 저장소의 Actions 실행이 한 건도 없다(PR #1085 도 검사 0건으로 병합). release-tag 가 돌지 않아 0.10.323 ~ 0.10.334 태그가 없다. 우리 토큰은 Actions 설정을 읽지 못해(403) 꺼짐인지 사용량 한도인지 가르지 못했다. 저장소 owner 몫

## 화면 문구 · 글자 역할 15회차 (2026-11-29)

14회차 「남은 것」 첫 줄. 사용자 원문: 「'이번 주에 1개 뽑았어요' 뭐지? … 말투고 뭐고 싹 다」, 「어떤 건 글씨 크기가 어떻고 어떤건 헤딩이고 어떤 건 볼드고 어떤 건 힌트.. 제발 룰대로」, 「단추라고 쳐하지말고 버튼이라고 하면 되잖아」.

### 역할 표(UI_RULES 새 R-TYPE-3)

| 역할 | 스타일 | 색 |
|---|---|---|
| 화면 제목(h1) | title 22/700/1.3 | 본문색 |
| 카드 제목(h2, `role=heading`) | heading 크기 16, 600 또는 700, 1.4 | 본문색 |
| 소제목 · 항목 이름(h3, 목록 줄의 b) | subheading 14/600/1.4 | 본문색 |
| 본문 | body 14/400/1.6 | 본문색 |
| 힌트 | caption 12/400/1.5 | 힌트색 |
| 라벨(eb · dt · th · 묶음 이름) | label 12/600/1.3 | 힌트색 또는 강조색 |
| 숫자 | 22/700 또는 16/700 | 본문색 |

- 14px 이상 글은 힌트색으로 칠하지 않는다(옅게 보일 글이면 힌트 크기로). 문장 속 일부만 굵게 쓰지 않는다(숫자만인 앞머리는 예외)
- 버튼(`summary` 포함) · 칩 · 배지 · 코드 · 입력칸 · 헤더 · 내비(왼쪽 메뉴, 세션 목록)는 표에서 뺀다. 각자 규칙이 정한다
- b · strong 태그 자체를 막는 판정은 뺐다. 약 80곳 대부분이 항목 이름이라 범위가 결함과 맞지 않았다
- 「본문색 힌트(12/400 진한 글)」 판정도 뺐다. HEAD 에서 86줄이 왼쪽 메뉴 글자였고, 내비는 표 밖으로 정했다

### 판정

- 측정 `measure.js`: 타입 행에 `tone`(text · muted · other, `--c-text` · `--c-text-muted` 계산값과 비교) · `inl`(본문 안 600 이상 inline 조각) · `empty`(빈 상태 · 불러오는 중) · `num` 을 더했다. `role="heading"` 을 제목으로, `summary` 를 버튼으로, `nav` · `.prail` 을 내비로 분류한다. 제목 흉내 판정은 600 부터(16 · 22 크기)
- 판정 `rules.py::r_type_3`. 색 필드가 없는 옛 원자료도 스타일은 판정한다(필드가 없다고 판정이 꺼지지 않게)
- 정적 `scripts/check_console_ui.py` COPY_BANS_ALL 에 「뽑」(→ 내보내기)
- 정적 검사가 `workflow.json` 화면 문자열(플로우 · 단계 · 도구 이름)에도 R-COPY-2 를 건다. 전에는 R-COPY-3 · R-COPY-5 만 봐서, 서버 데이터로 그리는 「고객에게 줄 백로그 뽑기」 · 「하네스 다시 불러오기」 가 정적 0건으로 통과했다(`/verify` 검토가 찾음). 넓힌 검사는 고치기 전 파일에서 5건, 고친 뒤 0건. 시험 `test_copy2_workflow_json_screen_fields`, 「뽑」 양성 · 음성은 `test_copy2_synonyms_in_any_text`
- 합성 시험 `test_type_3_text_roles_follow_the_role_table` · `test_type_3_still_judges_style_on_rows_without_color_fields`

### 고치기 전 실패

- 정적 「뽑」: 9건
- R-TYPE-3: HEAD(be5ab7c) detached 작업 트리에 새 measure.js · rules.py 를 넣고 post 밝게 · 어둡게 × 1440 · 768(200건)을 잰 결과 636줄(첫 분류기) → 분류기를 다듬은 뒤 492줄. 작업 트리는 272 → 98 → 4 → 0
- 고치는 중 R-TYPE-1 이 2 → 4 건 생겼다가(크기만 바꾸고 줄높이가 남은 곳) 0. 마지막 전체 실측(모든 규칙, 200건)은 위반 0, 측정 못 함 0

### 고친 것

- CSS(`cozy-base.css` · `theme-post.css`): dt · th · eb · 묶음 이름을 label 로, h3 를 subheading 으로, 카드 제목(po-ih · po-rh · po-fh · .n3)을 heading 크기 600 으로, 14px 옅은 글(quiet · note-muted · po-date · t2 · po-memo-s · crow .ct · elapsed · lm · tb-by · tb-lm · q-status · muted-line · ptitle .line · po-sum)을 caption 으로. 제목 위 eb 의 body 줄높이 덮어쓰기 여섯 곳을 label 줄높이로. 홈 아래 칸 PR 제목은 subheading, 정리 줄 숫자 · 상태는 본문. 문장 속 b(`.ask-q b` · `.flow-ai b` · `.tline b`)는 400
- JS: 홈 카드 제목 span 에 `role="heading" aria-level="2"`(h2 로 바꾸면 Sauce `app.css` 의 `.light h2` 가 걸린다)
- 문구(R-COPY-2 표에 네 줄): 뽑다 → 내보내다(9곳), 「+ 새 세션」 → 「+ 새 작업」, 하네스 다시 불러오기 → 다시 적용하기, 다시 읽기 → 다시 확인하기, 모름 → 확인 못 함, push 뜻 올리다 → 푸시(「푸시 안 함」 칩, 「푸시 미루기」 버튼. 「아직 푸시하지 않기」 는 R-COPY-2 「하지 않기」 에 걸려 바꿨다)
- `workflow.json`: 「고객에게 줄 백로그 내보내기」 · 「백로그 엑셀 내보내기」(짧은 이름 「내보내기」) · 「하네스 다시 적용하기」. 서버 문구(`managed.py` · `server.py`)의 「플러그인을 다시 불러오지 못했어요 / 불러왔어요 / 불러올 수 있어요」 도 「다시 적용」 으로
- 새 소식 세 줄, 길잡이 화면 인용 다섯 곳

### 손대지 않은 것

- `app.js` · `notice-logic.js` 의 「이번만 올리기 / 올리지 않기」: push · PR 만들기 · 머지를 함께 덮는 뜻이라 「푸시」 로 좁히지 않았다
- `trouble.js` 「? 올렸는지 확인 못 함」: GitHub 이슈 올리기 뜻
- `post-pipeline.js` 「검토 기다림」 · 「승인 기다림」: 서로 다른 상태
- `workflow.json` 「새 세션으로 이어 가기」: 실제로 새 세션에 인계하는 뜻
- R-TYPE-3 의 색 판정은 힌트색(`--c-text-muted`)만 본다. `--sec`(`--c-text-2`) 14px 글은 `tone=other` 로 판정 밖이다
- 길잡이의 「뽑」 나머지(「백로그 뽑아 줘」 같은 스킬 입력 말, 번호표 뽑기)
- 사무실 장면 번들 `post/office/office-post.js`, Sauce 테마, 로고, plugin.json version(0.10.335)

## main 반영 16회차 (2026-11-29)

- 시작 상태: origin/main 에 1~14회차가 squash 커밋 1cce6c1 로 이미 있었다(트리가 로컬 be5ab7c 와 차이 0). 그 위에 b49f23c(#1088). v0.10.335 · stable 태그가 b49f23c 에 붙어 있었다
- 회사 Mac 세션(blueward-harness-1129-08)이 15회차 커밋을 main 위로 옮기고 판을 0.10.336 으로 손으로 올린 커밋(b016cd5)을 만들어 관문 넷(정적 위반 0, render 148 passed, mockup 29 passed, 전체 6506 passed · 22 skipped · 2 xfailed)과 `/verify` 를 통과시켰다. 그러나 이 Mac 의 GitHub 계정 둘은 쓰기 권한이 없어 푸시가 403 으로 막혔다
- 그사이 #1089(판은 PR 이 아니라 병합 뒤 Actions 가 올린다)가 main 에 들어가 release-tag 가 봇 커밋 ad5b888 로 0.10.336 을 매겼다. 그래서 b016cd5 는 버리고 15회차 본체만 다른 Mac 쪽 세션이 패치로 받아 올렸다
- main: 877d413(15회차 본체) · 827eb53(15회차 새 소식을 version 없는 조각 `whats_new.d/2026-11-29-1087-round15.json` 으로) → release-tag run(headSha 827eb53) success → 봇 커밋 123cab1 v0.10.337, v0.10.337 · stable 태그가 123cab1 에 있음
- 길잡이 레일 판 표기를 「harness 0.10.337」 로 고치고 게시본을 다시 올렸다(이 커밋은 문서만이라 판을 올리지 않는다)
