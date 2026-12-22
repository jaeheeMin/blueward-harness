# #1147 세션 도중 끊긴 MCP 연결(VS Code 재시작 뒤 adt-vscode)을 웹 콘솔에서 다시 연결하게 하기

## 배경
- VS Code 를 다시 켜면 열려 있던 세션의 adt-vscode 가 끊긴다(ECONNREFUSED, 2026-12-14 Windows 실측). 콘솔에는 「다시 연결하기」(#864, control_request
  `mcp_reconnect`)가 있지만 MCP 상태를 세션 시작(init) 때만 받아, 도중에 끊겨도 「연결됨」 으로 남고 버튼이 뜨지 않았다.

## 고침
- `managed.py`: assistant 의 tool_use 에서 MCP 도구 이름을 id 로 기억하고(`proc.tool_names`, 200개까지), user 이벤트의 tool_result 를 읽는다.
  MCP 도구 결과가 연결 실패 모양의 오류(`MCP_DROP_RE`: ECONNREFUSED·ECONNRESET·fetch failed·connection refused·socket hang up·not connected·
  connection closed)면 세션에 `mcpDropped[서버] = 오류 글` 을 적고 `mcp_status` 로 상태를 다시 받는다. 같은 서버 도구가 다시 성공하면 지운다.
  `reconnect_mcp` 가 다시 연결한 뒤 상태가 connected 면 지운다. SAP 로그오프 같은 다른 오류, MCP 가 아닌 도구의 오류는 상관없다.
- `store.mcp_view`: 상태가 connected 여도 `mcpDropped` 에 있는 서버는 「도구 호출이 연결 실패로 끝났어요(VS Code 를 다시 켰다면 다시 연결하세요)」,
  문제, 다시 연결 가능으로 보인다(연결됨이라 하지 않는다). 상태가 failed 로 바뀌었으면 원래 표시(연결하지 못했어요)를 쓴다.
- 길잡이 콘솔 탭, `whats_new.d/1147.json`.

## 시험
- `test_web_console.py`: 도중 끊김 → 상태 다시 받기 → connected 여도 다시 연결하기 → 다시 연결 뒤 걷힘, 같은 서버 성공으로 걷힘, 로그오프·MCP 아닌 도구 오류는 무시.
- `test_web_console_ui.py`: 끊긴 서버의 배너·버튼.

## 확인 못 한 것
- 연결이 끊긴 뒤 claude 가 tool_result 에 어떤 글을 싣는지, 상태를 failed 로 바꾸는지, connected 로 보이는 서버에 `mcp_reconnect` 가 먹히는지는
  실제 VS Code(Windows)로 재지 않았다. 문구를 넓게 잡았고, 실물 확인 결과에 따라 `MCP_DROP_RE` 를 고친다.
