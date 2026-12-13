# #1112 공식 ADT MCP 연결 확인이 로그오프된 destination 을 로그온됨으로 판정

## 실측(2026-12-13, 080, Mac)
| 상태 | `abap_destination_list` | `abap_repository_search_object`(CL_ABAP_UNIT_ASSERT, 1개) | `abap_repository_list_creatable_types` |
|---|---|---|---|
| 로그온 끊김 | `[Z5U_080]`(0.01초) | isError "The user is logged off, a relogon attempt failed or was not yet performed."(0.00초) | 성공(판정에 못 씀) |
| 로그온 | `[Z5U_080]`(0.01초) | 성공 0.14~0.21초 | 성공 |

## 고침
- `adt_vscode.logon_state()` — 검색을 한 번 불러 on / off / unknown. "logged off"·NOT_LOGGED_ON 이 아닌 실패는 unknown(통과로도 끊김으로도 치지 않는다).
- 세션 시작 확인(`adt_vscode_check.py`): 목록에 있는 쓰기 허용 destination(많아야 2개)에 logon_state. off → 「VS Code 로그온이 끊겼어요 … 다시 로그온하세요」,
  unknown·제한(3초) 초과 → 「로그온 상태를 확인하지 못했어요」.
- `/harness:adt-connect` connect·status 도 같은 판정(`check_logon`). 끊겼는데 「연결됐어요」 라고 하던 것도 같은 원인.
- 길잡이 SAP 탭에 로그온이 자주 끊긴다는 것과 다시 로그온하는 법.

## 실물 확인(public-cloud, 080)
- 끊긴 상태: 고치기 전 훅은 사용자에게 아무 말 없음 → 고친 훅 「VS Code 로그온이 끊겼어요. 「ABAP: Log On to Destination」 으로 Z5U_080 에 다시 로그온하세요.」(0.06초).
- 로그온 상태: 고친 훅 사용자 안내 없음(0.21~0.34초), `adt_connect.py status` → 「연결됐어요. 로그온된 destination: Z5U_080」.
- Windows 실물 확인은 아직(CI 시험만).

## 고치며 더 확인한 것
- 검색이 돌려줄 수 있는 다른 실패 실측: 허용 destination 밖이면 "Destination access denied ... not permitted by the current ADT MCP Server
  access restrictions preferences." → 「확인하지 못했어요」 가 아니라 `denied` 로 보고 「/harness:adt-connect 를 다시 실행하세요」.
- 로그온이 다시 끊기는 데 1시간이 안 걸렸다(12/13 오후, 로그온 뒤 한 시간 안에 끊김 재확인).
- 이 PR 의 Windows CI 에서 `test_console_session_remove.py::test_tidy_mode_checkboxes_and_confirm_dialog` 실패(이 PR 과 무관한 시험 쪽 경쟁 상태):
  서버의 'removed' SSE 가 지우기 요청 응답보다 먼저 와 목록만 먼저 바뀌고, 정리 모드는 응답을 받아야 끝나는데 시험이 곧바로 한 번만 확인했다.
  재현: 응답을 1.5초 늦추는 fetch 를 끼우면 옛 판정은 실패, 기다리는 판정은 통과. 시험을 끝날 때까지 기다리게 고쳤다.
