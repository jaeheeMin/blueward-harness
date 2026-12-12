# #1101 SAP 공식 ADT MCP 도구를 MCP 가드·소스 대조·활성화 추적에 연결 (2026-12-12)

## 배경
SAP 공식 ADT MCP 서버(VS Code ADT 확장 안)는 도구 이름(`abap_*`)과 입력 모양이 커뮤니티 ADT MCP 와 다르다.
`hooks.json` 매처가 커뮤니티 이름만 잡아 공식 도구 호출은 가드에 오지 않았다. 공식 서버는 하나이고 도구마다
`destination` 인자로 시스템·클라이언트를 고르므로, 서버 이름으로 쓰기를 가르던 판정도 그대로는 쓸 수 없다.
커뮤니티 경로는 되돌아갈 길이라 그대로 둔다. 근거: 080 시험(2026-11-30)의 도구 목록·입력 스키마.

## 한 것
| 파일 | 내용 |
|---|---|
| `plugins/harness/hooks/hooks.json` | PreToolUse 매처에 `abap_.*`, PostToolUse 매처에 `abap_object_create`·`abap_object_edit_file`·`abap_object_activate` |
| `plugins/harness/hooks/adt_tiers.py` | `deny_tools`, 서버 항목 `destinations`, destination 판정(`resolve_destination`), `load_defaults` |
| `plugins/harness/hooks/mcp_default_tools.json` | 기본 데이터 도구에 `abap_feed_query`, `deny_tools`(빈 목록), `destination_tool_prefix: abap_` |
| `plugins/harness/hooks/mcp_source_guard.py` | `abap_object_edit_file` 소스 대조, `abap_object_create` 이름 검사(CR-001·이름 규칙) |
| `plugins/harness/hooks/mcp_object_source_map.json` | `aff` 표(코드·코드 아닌 확장자, 타입별 메인 파일 이름) |
| `plugins/harness/hooks/adt_activation.py`·`mcp_activation_tracker.py` | 공식 생성·편집은 `written`, 활성화는 응답 글자로 판정. objectIdentifiers 세 모양 |
| `plugins/harness/skills/scaffold/skeleton/env/adt-tiers.example.yaml` | 공식 쓰기 도구, `abap_feed_query`, AI-Unit 도구 4개 `deny_tools`, `destinations` 설명 |
| `plugins/harness/README.md`, `docs/guide/harness-guide.html` | 공식 도구 판정 표와 길잡이 문장 |
| `checker/tests/test_official_adt_mcp.py`, `test_plugin_layout.py` | 새 시험, 매처 기대값 |

## 판단: 도구 분류는 데이터, 매처는 `abap_` 전체
어떤 공식 도구가 쓰기·데이터·늘 막는 도구인지는 `env/adt-tiers.yaml` 의 `write_tools`·`data_tools`·`deny_tools` 에서
읽는다(원칙 2). 매처는 이름 목록 대신 `abap_.*` 로 넓혔다. 공식 조회 도구도 훅이 한 번 돌지만(통과) 이름을 늘릴 때마다
매처를 고치지 않아도 된다. destination 으로 판정할 도구는 `mcp_default_tools.json` 의 `destination_tool_prefix` 로 정한다.

## 판단: destination 판정
- 서버 항목이 맡는 destination 은 명시한 `destinations`(예: `Z5U_080`), 없으면 최상위 `system` + `client`(`Z5U_080`).
  destination 이 그 값과 같거나 그 값 + `_` 로 시작하면(`Z5U_080_USER_KO`) 맞다. `client: 080` 처럼 따옴표 없이 적어
  정수로 읽혀도 세 자리로 맞춘다.
- 쓰기는 맞는 항목이 모두 `writes_allowed: true` 일 때만 허용. destination 없음, 어느 항목에도 안 맞음, false 항목에
  걸림은 거절.
- **시스템 ID 만(`Z5U`)은 항목이 하나여도 거절한다.** 이슈는 "여러 클라이언트에 맞으면 거절" 이었지만, 공식 서버는
  시스템 ID 만 받으면 로그온된 destination 중 첫 번째를 쓰므로 파일에 080 만 적혀 있어도 실제로는 100 이 골라질 수 있다.
  훅이 확인할 수 없으니 전체 destination ID 를 쓰게 한다.
- 데이터 도구는 맞는 항목들 중 가장 엄한 `data_access`(deny > ask > allow), 못 찾으면 모르는 서버처럼 되묻는다.
- 예전 파일: 새 키가 없으면 커뮤니티 도구 판정은 글자 하나 다르지 않다(시험으로 비교). 예전 파일의 `write_tools` 에는
  공식 이름이 없으므로, 공식 도구는 그 파일을 고치기 전까지 테넌트 판정 없이 코드 규칙 검사만 받는다.
  서버 항목의 `system` 키는 받지 않았다 — 예전 파일에 있던 무시되던 키의 뜻을 바꾸지 않으려고 최상위 `system` 과
  `destinations` 만 쓴다.

## 판단: `abap_object_edit_file` 소스 대조
도구는 오브젝트 식별자와 정확한 문자열 바꾸기만 보내고 훅에는 서버 소스가 없다.
1. 식별자로 언어를 정한다: `affFileName`, `abap:/`·`flat:/`·`semanticfs:/` URI 끝의 AFF 파일 이름, ADT URI
   (`mcp_object_source_map.json` 의 기존 패턴), `objectName`+`objectType`(타입별 메인 파일). 못 정하면 거절
   (`setObjectSource` 의 모르는 URL 과 같은 결정). `.json`·`.properties`·`.xml` 은 코드 검사를 하지 않는다.
2. `oldString` 이 빈 글자면 `newString` 이 파일 전체라 그대로 전체 검사.
3. 저장소 `src/` 아래 같은 이름 파일(AFF `(ns)` 와 abapGit `#ns#` 둘 다)이 딱 하나 있고 `oldString` 이 정확히 한 번
   (`replaceAll` 이면 한 번 이상) 있으면 바꾼 결과를 `setObjectSource` 와 같은 엔진 검사에 넣는다(CR-002 처럼 앞뒤 코드가
   필요한 규칙까지 본다).
4. 그 밖에는 통과시키지 않는다. `newString` 조각만 검사해 위반이면 거절, 없으면 "전체는 검사하지 못했다(검사 불능)" 로
   사람에게 되묻는다(ask). 모르는 URL 처럼 거절하지 않은 것은, 새로 만든 오브젝트는 `src/` 에 아직 없어 거절하면 공식
   편집 도구를 거의 쓸 수 없기 때문이다. 통과로도 위반으로도 뭉개지 않는다(원칙 7).
`src/` 파일이 서버보다 늦으면 `oldString` 밖의 줄이 다를 수 있다. 이 한계는 README 에 적었다.

## 판단: AI-Unit 도구
`deny_tools` 를 새로 두고, scaffold 예시에 `abap_explain_object`·`abap_atc_ai_start_fix`·`abap_atc_ai_get_fix_result`·
`abap_docs_dcp` 를 적었다. `mcp_default_tools.json` 의 `deny_tools` 는 비워 두었다 — 파일이 없는 저장소에서는 쓰기도
막지 않는 지금 방침과 맞추고, 막을지는 프로젝트가 정한다.

## 판단: 활성화 추적
공식 활성화 응답은 JSON 이 아니라 글자("Activation successful")다. 이 글자가 있으면 `active`, 오류 응답(`isError`)이면
`failed`, 그 밖은 `unknown`(관문이 막는다). 공식 서버에는 `inactiveObjects` 에 맞는 도구가 없어, 기록을 닫는 길은
`abap_object_activate` 다. `objectName` 만 오면(종류 없음) 같은 이름의 기록 항목 모두에 맞춘다. 기록의 서버 키는 MCP
서버 이름(공식이면 하나)이다. `abap_object_edit_file` 도 `written` 으로 남긴다 — 쓰고 활성화하지 않은 채 푸시하는 일을
막는 관문이 공식 경로에서도 돌게 하려고(이슈 할 일에는 생성·활성화만 적혀 있었다).

## 남은 것
- 공식 실패 응답(활성화 오류, 편집 실패)의 실제 모양은 시험하지 못했다(080 시험은 성공만). 모양이 다르면 `unknown` 으로
  막히므로 안전한 쪽이다.
- `abap_object_create` 의 `objectContent` 가 모든 유형에서 `name` 을 갖는지는 패키지·클래스로만 확인했다. 없으면 검사
  불능으로 거절한다. 펑션 모듈을 펑션 그룹으로 묶는 처리(커뮤니티 `parentName`)는 공식 입력 모양을 몰라 넣지 않았다.
- 웹 콘솔의 위험 분류(`console/safe_tools.json` 의 `sap_write_tools`, `risk.py`)는 아직 커뮤니티 이름만 안다.
- 병합 뒤 길잡이 아티팩트를 다시 올린다(`docs/guide/README.md`).
