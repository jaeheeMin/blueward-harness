# #1090 main 의 checker windows-latest 실패 고치기

## 무엇이 깨졌나(90f7a7d 실행, ubuntu 는 통과)

- (a) 콘솔 부품 실측 20개 setup 오류 「화면이 수집 중에 계속 다시 그려져 … (시도 4번)」, 같은 계열로 `test_R17_combo_keyboard` 실패
- (b) `test_post_limits_text_shortens_settings_path_only_in_post`: `node -e` 가 `SyntaxError: Unexpected token 'function'`
- (c) #1089 시험 `test_version_없는_새_소식_조각에_…`: stderr 의 한글이 `\uXXXX` 로 나와 비교 실패

## 원인

- (a) 데모 콘솔 홈은 `app.js` 의 `setInterval(v.tick, 15000)` 으로 15초마다 통째로 다시 그려진다(로컬에서 30초에 요소 추가·삭제 104번,
  스택은 `draw < tick`). 부품 수집 한 번은 Mac 에서 1.2초인데 Windows 러너에서는 약 37초(4번에 149초)라 15초 tick 을 매번 맞았다.
  Mac 에서도 화면 6개가 "다시 그려져 2번째 시도에서 잼" 이었다. Windows 고유 결함이 아니라 느린 러너에서 드러난 수집기의 경쟁 조건이다.
  R17 은 고정 2.5초 대기 뒤 고르기 칸이 아직 안 그려져 `null` 을 받았다.
- (b) Windows 러너의 checkout(core.autocrlf)이 `app.js` 를 CRLF 로 바꿔, 시험이 함수 끝을 `'\n    }\n'` 로 자르지 못하고 파일 나머지를
  `new Function` 에 넣었다.
- (c) release-tag 단계 안의 python3 가 stderr 로 한글을 낼 때 Windows 기본 인코딩(cp1252)의 backslashreplace 로 바뀌었다.

## 고친 것

- (a) `console_ui/parts.py`: 페이지 스크립트보다 먼저 `setInterval` 을 감싸는 `HOLD_JS` 를 심고(`install_timer_hold`,
  parts_worker 가 브라우저를 연 직후), `collect_states` 가 수집하는 동안만 setInterval 차례를 건너뛴다. setTimeout·rAF·이벤트는 멈추지
  않는다 — 첫 PR 실행에서 setTimeout 까지 미뤘더니 아직 그려지는 중인 화면(pipeline 390px 어둡게, 요소 6173 < 로컬 6301)이 반쯤 그려진
  채 굳어 헤더 버튼 선·모서리가 없는 값으로 재여 위반 5종이 났다. 수집 전에 `document.fonts.ready` 도 기다린다(글꼴이 늦게 오면 글 폭이
  바뀌어도 DOM 변경으로 안 잡힌다). 재시도와 "검사 못 함" 판정은 그대로다. 검사 못 함이면 시도마다 변경 수·사라진 노드·걸린 시간·바뀐 요소를
  사유에 남긴다. 시험 둘 추가: 200ms 갱신 화면을 느리게 재도 멈춤이 있으면 첫 시도에 재고, 멈춤이 없으면
  검사 못 함이다. setTimeout 으로 이어 그리는 화면은 멈추지 않고 다시 잰다는 시험도 더했다.
  로컬 부품 검사는 위반 0 · 측정 못 함 0. 화면이 뜬 뒤 늦게 오는 응답(`div.fixbox`·`span.tline`)으로 2번째 시도에 재는 화면은 남는데,
  다 그려진 값을 재려는 재시도라 그대로 둔다.
  - CDP 가상 시간(`Emulation.setVirtualTimePolicy` pause)은 수집 중 변경 0 이었지만 풀 때(`advance`) 페이지 시계가 수만 초 앞으로 내달려 버렸다.
    `Page.setWebLifecycleState frozen` 은 CDP DOM 명령까지 멈춰 못 썼다.
  - R17: 고르기 칸이 뜰 때까지(최대 30초) 기다린다. 고르기 칸 동작이 타이머에 기댈 수 있어 이 시험에는 멈춤을 넣지 않았다.
  - `_run_parts_check` 의 자식 출력을 UTF-8 로 읽는다(Windows 에서 사유가 깨져 보이던 것).
- (b) 시험이 읽은 `app.js` 의 CRLF 를 LF 로 맞춘 뒤 자른다.
- (c) release-tag 태그 단계 맨 위에 `export PYTHONUTF8=1`.
- 건너뛰게 만든 시험은 없다. plugin.json version 은 건드리지 않았다.

## R17 빈 화면의 원인: 서버 접속 대기열 (2026-11-30)

- 진단 커밋의 사유로 원인이 나왔다. 페이지 HTML 은 왔는데 `#root` 가 비었고, css·js 24개 중 앞 6개만 받고 7번째부터는 24ms 만에
  전부 `load fail` 이었다. 서버 `/api/sessions` 는 200 이었다.
- 콘솔 `Server(ThreadingHTTPServer)` 의 `request_queue_size` 가 socketserver 기본값 5 였다. Linux·macOS 는 listen 대기열이 넘친
  접속을 기다리게 두지만 Windows 는 바로 거절(RST)한다. 브라우저가 한꺼번에 여는 접속이 넘쳐 스크립트가 못 불렸다.
- 시험만의 문제가 아니다. 실제 콘솔 서버라 Windows 사용자 화면도 빌 수 있었다. `request_queue_size = 128` 로 올렸고, 측정용
  `measure_lib.serve_dir` 도 같게 했다. 새 소식 `whats_new.d/1090.json`.
- 시험 `test_server_accepts_a_burst_of_connections`: 대기열 값이 64 이상인지, accept 하지 않는 서버에 접속 40개가 다 붙는지.
  macOS 에서는 기본값으로도 붙어서, 값 확인이 실제 지킴이다.
