# #1117 100(커스터마이징) 테넌트를 공식 ADT MCP 로 읽기 전용 연결

2026-12-13.

## 결정

사용자가 안 A 를 골랐다. `/harness:adt-connect` 는 `env/adt-tiers.yaml` 의 **모든 서버 항목**(writes_allowed true·false)의
destination 을 VS Code `adt.mcpServer.accessRestrictions.destinations` 에 넣는다. `packages-objectChanges` 는 지금처럼
쓰기 허용 항목에서만 정한다. 읽기 전용 destination 의 쓰기는 하네스 가드(`mcp_source_guard.py` → `adt_tiers.py`)가 막는다.

## 실측(2026-12-13, 실제 테넌트)

- destinations 가 `Z5U_080,Z5U_080_*` 일 때 100 은 `abap_repository_search_object` 가 "Destination access denied ... not permitted by
  the current ADT MCP Server access restrictions" 로 실패했다.
- `Z5U_080,Z5U_080_*,Z5U_100,Z5U_100_*` 로 넣은 뒤 080·100 모두 `abap_repository_search_object` 로 읽혔다.
- `mcp_source_guard.py` 를 로컬에서 destination `Z5U_100` 으로 `abap_object_edit_file`·`abap_object_create`·`abap_object_activate`
  에 돌리면 `permissionDecision: deny`("쓰기가 허용되지 않은 곳 Z5U_100(100 customizing)").
- VS Code 확장 스키마: "Package restrictions apply only to object creation and modification in the allowed destinations". VS Code
  설정으로는 destination 하나만 읽기 전용으로 만들 수 없다. 100 쓰기를 막는 것은 하네스 가드뿐이다.

## 바꾼 것

- `adt_connect.py wanted_settings`: 쓰기 허용 항목 다음에 읽기 전용 항목의 destination(`X`, `X_*`)을 더한다. destination 을 정할 수
  없는 읽기 전용 항목은 건너뛴다. 두 번째 반환값(연결 확인이 요구하는 destination)은 쓰기 허용 항목의 것만이다.
- 세션 시작 확인(`adt_vscode_check.py`)은 코드 변경 없음. 이미 쓰기 허용 destination 만 요구하고 그것만 로그온을 묻는다.
  - 080 만 로그온: 조용(정상)
  - 080 + 100: 조용. 로그온 상태는 080 만 묻는다
  - 100 만: 「Z5U_080 에 로그온하세요」
  - 없음: 「Z5U_080 에 로그온하세요」
- `adt-connect/SKILL.md`: 100 을 쓰는 사람은 `Z5U_100`(HTTP, `https://my406600.s4hana.cloud.sap`) destination 을 더 만들고 로그온.
- `cts/SKILL.md`: 공식 경로 0단계에 100 은 `Z5U_100` 으로 읽는다고 적고, 커뮤니티 서버 `abap-adt-z5u` 는 공식 경로가 안 될 때의 대안으로만.
- 길잡이 `harness-guide.html` adt-connect 절, scaffold `adt-tiers.example.yaml` 설명·읽기 전용 항목의 `destinations` 예시.

## 확인하지 못한 것

- Windows 에서 같은지(이슈의 확인 항목). 실측은 Mac 이다.
- 100 에서 소스 읽기·트랜스포트 조회(`abap_object_read_file`, `abap_transport_get_request`) 실호출. 실측은 검색만이다.
- 병합 뒤 길잡이 아티팩트 재게시.
