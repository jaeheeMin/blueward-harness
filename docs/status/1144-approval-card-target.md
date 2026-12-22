# #1144 콘솔 승인 요약 카드에 destination 과 오브젝트 이름 보이기

## 실측(2026-12-21~22, Windows, 다른 세션의 시험)
- 「오늘」 화면 승인 요약 카드: 「연결 도구(adt-vscode)의 'Abap Object Create' 을(를) 써도 될까요?」 만 보이고 destination·오브젝트 이름이 없었다.
  자세히 화면에는 넘기는 값이 다 있었다.

## 고침
- `store.mcp_target(tool_input)`: destination 과 오브젝트 이름을 넘기는 값에서 찾는다 — 공식 ADT MCP 의 objectIdentifier(objectName·objectType,
  affFileName, uri 끝), abap_object_create 의 objectContent(JSON 글자의 name), 커뮤니티 도구의 objectName·name·objectSourceUrl 끝. 없으면 키를 두지 않는다.
  제어 글자를 지우고 60자로 자른다. `mcp_request_info` 가 요청 공개값 `mcp` 에 `destination`·`object` 로 싣고, 대화의 요청 제목에도 붙인다.
- `app.js mcpAsk`: 문장 끝에 「(Z5U_080 · ZCL_DEMO)」. Sauce·Post 테마 모두 `requestTitle` → `mcpAsk` 를 쓰므로 오늘 화면·자세히 화면이 같다.
  서버 이름에 adt 가 들어가면(adt-vscode) 「SAP 시스템 도구」 로 부른다(전엔 abap·sap 만).
- 길잡이(콘솔 탭), `whats_new.d/1144.json`.

## 시험
- `test_web_console.py::test_mcp_approval_shows_destination_and_object_name`(추출 규칙·없을 때·제어 글자·공개값·요청 제목),
  `test_web_console_ui.py::test_permission_card_for_mcp_tool_speaks_plainly_and_folds_raw_name`(카드 문장).
