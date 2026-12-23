# #1154 Windows 에서 세션 시작 훅이 시간 초과로 취소돼 콘솔에 로그온 끊김 알림이 안 뜨고 확인 못 함도 안 남음

## 실측(2026-12-23, Windows, 하네스 0.15.0, public-cloud worktree `window-test`, 다른 세션이 조사)
- 080 로그온이 끊긴 상태로 웹 콘솔 「+ 새 작업」. 세션 기록(콘솔 세션 00d19312…)에서
  `adt_vscode_check.py` 12.7초 > 10초, `console/session_start_hook.py` 11.2초 > 5초, Stop `hook_post.py stop` 5.4초 > 5초 — 모두 `hook_cancelled`.
- 따로 재면 `adt_vscode_check.py` 0.7~1.2초, `uv run --no-project python -c pass` 0.8초. 세션 시작 때 여러 훅(git fetch 동기화, Orca 훅 7.8초 등)이
  함께 돌며 uv 기동이 밀렸다. 12/13 Mac 콘솔에선 통과.
- 작업 AI 는 `abap_destination_list` 만 보고 080 로그온돼 있다고 오판, 읽기가 「No ABAP project found for destination: Z5U_080」 로 실패(쓰기 없음).

## 고침
- hooks.json 시간 제한: `session_start_hook.py` 5→30초, `hook_post.py stop` 5→30초, 로그온 확인 10→30초. 세 스크립트는 파이썬이 뜬 뒤 스스로
  1초·5초·3초로 끊으므로, 늘어난 제한은 uv 기동 지연만 견딘다(서버·VS Code 가 느릴 때 기다리는 시간은 그대로).
- `hooks/adt-check-deadline.sh`: 로그온 확인을 20초 기한으로 돌린다. 기한 안이면 훅 출력을 그대로, 넘기면 SAP 저장소(`env/adt-tiers.yaml`)에서만
  사용자에게 「로그온 상태를 확인하지 못했어요」, Claude 에게 「목록은 로그온 증거가 아니다 — 쓰기 전 확인」 을 남긴다. `HARNESS_NO_ADT_CHECK=1` 이면 말없음.
  등록 여부(.claude.json) 대신 `env/adt-tiers.yaml` 로 SAP 저장소를 가린다 — 셸에서 싸게 볼 수 있는 표지다.
- `adt_vscode.looks_logged_off` 가 「No ABAP project found」 도 끊김으로 본다. Claude 안내(CLAUDE_HINT)에 끊김 문구 셋과 목록이 증거가 아님을 더했다.
- 길잡이 SAP 탭: 「No ABAP project found」, 「로그온 상태를 확인하지 못했어요」 의 뜻.

## 시험
- `test_adt_connect.py`: 감싸개 — 기한 안 출력 그대로, 기한 넘김 → 확인 못 함 JSON, SAP 저장소 아님·꺼짐 → 말없음, 감싸개 기한 < hooks.json 제한.
  「No ABAP project found」 판별. `test_plugin_layout.py`·`test_web_console.py` 의 훅 목록·시간 제한 갱신.

## 확인 못 한 것
- 실물: 병합·릴리즈 뒤 Windows 콘솔에서 끊긴 상태로 새 작업을 시작해 알림이 뜨는지 본다.
- uv 기동 자체를 줄이는 방법(파이썬 직접 실행 등)은 하지 않았다.
