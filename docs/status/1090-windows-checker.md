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

- (a) `console_ui/parts.py`: 페이지 스크립트보다 먼저 `setInterval`·`setTimeout` 을 감싸는 `HOLD_JS` 를 심고(`install_timer_hold`,
  parts_worker 가 브라우저를 연 직후), `collect_states` 가 수집하는 동안만 정기 갱신을 멈춘다. setInterval 차례는 건너뛰고 setTimeout 은
  미뤘다가 풀 때 돌린다. 재시도와 "검사 못 함" 판정은 그대로다. 검사 못 함이면 시도마다 변경 수·사라진 노드·걸린 시간·바뀐 요소를
  사유에 남긴다. 시험 둘 추가: 200ms 갱신 화면을 느리게 재도 멈춤이 있으면 첫 시도에 재고(미룬 setTimeout 도 돈다), 멈춤이 없으면
  검사 못 함이다. 로컬 부품 검사의 재시도 기록이 6건에서 0건이 됐다(위반 0 · 측정 못 함 0).
  - CDP 가상 시간(`Emulation.setVirtualTimePolicy` pause)은 수집 중 변경 0 이었지만 풀 때(`advance`) 페이지 시계가 수만 초 앞으로 내달려 버렸다.
    `Page.setWebLifecycleState frozen` 은 CDP DOM 명령까지 멈춰 못 썼다.
  - R17: 고르기 칸이 뜰 때까지(최대 30초) 기다린다. 고르기 칸 동작이 타이머에 기댈 수 있어 이 시험에는 멈춤을 넣지 않았다.
  - `_run_parts_check` 의 자식 출력을 UTF-8 로 읽는다(Windows 에서 사유가 깨져 보이던 것).
- (b) 시험이 읽은 `app.js` 의 CRLF 를 LF 로 맞춘 뒤 자른다.
- (c) release-tag 태그 단계 맨 위에 `export PYTHONUTF8=1`.
- 건너뛰게 만든 시험은 없다. plugin.json version 은 건드리지 않았다.
