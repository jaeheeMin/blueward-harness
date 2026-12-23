# #1102 VS Code ADT MCP 연결 스킬과 세션 시작 연결 확인 (2026-12-12)

## 배경
#1101 로 공식 ADT MCP(`abap_*`) 도구가 가드에 걸리게 됐다. 남은 것은 팀원 PC 를 공식 서버에 잇는 일이다. 공식 서버는 VS Code
ADT 확장(`sapse.adt-vscode`) 안에서 돌고, 사용자 설정을 켜면 확장이 토큰을 같은 파일에 쓰고 `127.0.0.1:2236/mcp`(streamable
HTTP, Bearer)에서 듣는다. 서버가 다시 뜨면 VS Code 에서 다시 로그온해야 한다(그 전에는 `PROJECT_NOT_LOGGED_ON`).
근거: 2026-12-12 이 Mac 실측(설정 키, 등록 명령, `abap_destination_list` 응답 `[Z5U_080]`·`[]`, 잘못된 토큰은 401 이 아니라
**400** `{"error":"Request to ADT MCP Server rejected: invalid bearer token."}`, 확장 1.2.1 의 `tools/list` 33개).

## 한 것
| 파일 | 내용 |
|---|---|
| `plugins/harness/skills/adt-connect/SKILL.md`·`adt_connect.py` | 새 스킬 `/harness:adt-connect` — `connect`·`undo`·`status` |
| `plugins/harness/hooks/adt_vscode.py` | 공통: VS Code·`.claude.json` 경로, JSONC 해석·최상위 키 편집, 등록 읽기, 연결 확인(`probe`) |
| `plugins/harness/hooks/adt_vscode_check.py`, `hooks.json` | SessionStart 연결 확인 |
| `plugins/harness/hooks/adt_tiers.py` | `destination_prefixes(tiers, name)` 공개 함수 |
| `plugins/harness/rules/sap-handoff.md` | Eclipse 로 넘기는 일과 말 형식(새 규칙) |
| `plugins/harness/skills/{atc,cts,spec,deliver}/SKILL.md` | 공식 경로 도구·Eclipse 인계 |
| `plugins/harness/console/safe_tools.json`·`risk.py`·`static/flow-logic.js` | 공식 도구 위험 분류, 막힘 카드 쉬운 말 |
| `plugins/harness/skills/scaffold/skeleton/env/adt-tiers.example.yaml` | `packages` 키, adt-connect 설명 |
| `plugins/harness/workflow.json`, `README.md`, `CLAUDE.md`, `docs/guide/harness-guide.html` | 도구·색인·길잡이 |
| `checker/tests/test_adt_connect.py` | 새 시험 43개 |

## 판단: 무엇을 쓰나
- 허용 destination 은 `writes_allowed: true` 항목만(사용자 결정: 080 부터). 항목마다 `<system>_<client>` 또는 `destinations` 를
  `Z5U_080,Z5U_080_*` 로 쓴다 — #1101 판정(같거나 `_` 로 이어짐)과 같은 범위이고 더 넓히지 않는다.
- 패키지는 서버 항목의 새 선택 키 `packages`(목록, 훅은 읽지 않음). **없으면 스킬이 멈춘다.** 짐작해 `*` 로 열지 않았다 —
  모두 허용이면 관리자가 `["*"]` 로 적는다.
- 편집 도구(`enableEditFileToolForABAPObjects`)는 켠다. #1101 가드가 `abap_object_edit_file` 을 소스 대조하므로.

## 판단: JSONC
VS Code 설정은 주석·끝 쉼표가 있다. 작은 해석기로 최상위 키의 값 위치만 찾아 그 글자만 바꾸고, 새 키는 마지막 키 뒤에(끝 쉼표 모양을
지켜) 넣고, 지울 때는 그 키 줄만 지운다. 쓴 뒤 다시 읽어 값이 기대와 다르거나 주석 수가 줄면 쓰지 않는다. 마지막 키 앞에 주석이
붙어 있어 쉼표 위치를 짐작해야 하는 경우, 최상위 키가 겹치는 경우, 주석만 있는 파일 등은 거절하고 손으로 적을 값을 알려 준다.
원래 없던 키를 넣었다 지우면 글자까지 원래와 같다(시험).

## 판단: 백업과 되돌리기
- 백업은 `<CLAUDE_CONFIG_DIR 또는 ~/.claude>/harness-adt-connect/backup.json`. 이슈 예시의 `${CLAUDE_PLUGIN_DATA}` 를 쓰지 않은
  것은, 스킬 Bash 에서는 그 변수가 없어 훅·스킬이 다른 곳을 볼 수 있어서다. 토큰은 백업에 넣지 않는다.
- 처음 연결 때만 백업한다(다시 실행해도 덮지 않음). `undo` 는 `claude mcp remove adt-vscode --scope local` 뒤 백업 값을 되돌리고,
  없던 키는 지우고, 백업을 지운다. VS Code 설정은 PC 하나에 하나라 같은 PC 의 다른 저장소도 연결돼 있으면(백업의 `projects`)
  그 저장소까지 되돌릴 때 설정을 돌린다.
- `adt.mcpServer.token` 은 확장이 쓰는 값이라 되돌리지 않는다.

## 판단: 등록과 토큰
- 등록 여부·토큰은 `.claude.json` 의 `projects.<폴더>.mcpServers.adt-vscode` 에서 읽는다(`claude mcp get` 은 서버에 붙어 보느라
  느리다). 같은 토큰·URL 이면 다시 등록하지 않고, 다르면 remove 뒤 add.
- 토큰은 subprocess 인자로만 넘긴다(셸·기록에 안 남음). claude 출력은 토큰과 `Bearer …` 를 가려서 낸다. 시험이 stdout·백업에
  토큰이 없음을 본다.
- 처음 켤 때는 확장이 새 토큰을 쓰는 틈을 주려고, 예전 토큰과 같으면 최대 5초 더 기다린다(같은 토큰을 다시 쓰는 경우도 있어 그 뒤엔
  그대로 쓴다). 토큰이 끝내 없으면 등록하지 않고 VS Code 를 켜 두고 다시 실행하라고 한다.

## 판단: 세션 시작 신호
공식 경로 표식은 **이 폴더(저장소 꼭대기까지)에 `adt-vscode` 가 local 범위로 등록돼 있음**이다. `env/adt-tiers.yaml` 에 새 키를
두는 대신 등록을 쓴 것은, 공식 경로를 쓰는지는 사람(PC)마다 다르고 등록이 곧 Claude Code 가 그 서버에 붙으려 한다는 뜻이라서다.
`.claude.json` 을 못 읽으면 경로를 모르니 말하지 않는다(됐다고도 하지 않는다). 세션마다 한 번(`CLAUDE_PLUGIN_DATA`), 연결 0.5초·
응답 2초·전체 3초, 항상 exit 0. 확인하지 못한 경우(시간 초과·모양 다름)는 "확인하지 못했어요" 로 알린다.

## 판단: Eclipse 인계를 어디에
새 규칙 `rules/sap-handoff.md` 에 넘기는 일·때·말 형식·확인 방법을 두고, 그 일이 생기는 스킬(spec 의 Launchpad 순서, deliver 의
활성화 확인 뒤, cts 의 릴리스, atc 의 운송)과 adt-connect 에서 가리킨다. 공식 경로 세션에는 세션 시작 훅이 Claude 에게 한 줄로
이 규칙을 알린다 — 스킬을 거치지 않고 개발하다 게시 차례가 와도 놓치지 않게.

## 판단: 콘솔 위험 분류
공식 쓰기 도구는 `sap_write_tools` 에(서버와 관계없이 되돌릴 수 없음), 읽기 도구는 `sap_read_tools` 에 더했다. 공식 읽기는 서버
이름이 하나라 `env/adt-tiers.yaml` 서버 이름과 맞출 수 없어, destination 이 파일 항목으로 풀릴 때만(받지 않는 도구는 파일을 읽을 수
있을 때만) 안전이다. `abap_atc_run_start`·`abap_unit_run_tests` 는 커뮤니티 `createAtcRun`·`runClass` 처럼 쓰기 쪽에 두었다.
`abap_feed_query`(데이터)·AI 도구는 어느 목록에도 없어 묻는다.

## 남은 것
- Windows(Git Bash) PC 에서 연결 → 원복 → 재연결 실측은 못 했다(이 Mac 의 실제 VS Code 설정은 건드리지 않았다). 경로 분기·
  `find_claude`(Windows `.cmd` 처리)·subprocess 인자 전달은 기존 콘솔 코드를 재사용했다. 완료 기준의 Windows 확인이 남아 있다.
- `.claude.json` 의 Windows 프로젝트 키 모양(`C:/…` 대 `C:\…`)은 대소문자·구분자를 무시하고 맞추지만 실물로 확인하지 못했다.
- 게시 결과를 공식 조회 도구로 확인할 수 있는지(IAM 앱 읽기 응답에 게시 상태가 있는지)는 실측 전이다. 규칙은 없으면 "확인하지 못했다"
  고 말하게 했다.
- 커뮤니티 경로 안내(README 예시의 `abap-adt-z5u`, 길잡이의 `/c080`·`/c100` 표, cts 의 커뮤니티 도구 절차)는 되돌아갈 길이라
  남겼다. 철거 이슈에서 뺀다.
- 병합 뒤 길잡이 아티팩트를 다시 올린다(`docs/guide/README.md`).
