# #1139 VS Code 를 다시 켜야 하는 때(확장 첫 설치 뒤 로그온, 재시작 뒤 /mcp 재연결)를 안내에 넣기

## 실측(2026-12-14, Windows, public-cloud worktree, 다른 세션의 시험)
1. 확장 설치·설정 직후 VS Code 화면에는 080·100 이 로그온돼 보여도 MCP 가 PROJECT_NOT_LOGGED_ON. VS Code 를 완전히 껐다 켜고 다시 로그온하니 풀렸다.
2. VS Code 를 다시 켜면 열려 있던 세션의 adt-vscode 가 끊긴다(ECONNREFUSED). `/mcp` → Reconnect 로 돌아왔다.

## 고침
- `adt_connect.py`: `NEW_EXTENSION`(확장을 막 설치했으면 VS Code 를 껐다 켠 뒤 다시 로그온)을 처음 안내(`FIRST_TIME`)와 로그온 끊김 안내에 붙이고,
  이번 실행에서 확장을 설치했으면(`ensure_prerequisites` 가 True) 결과 메시지에도 붙인다. 결과 메시지 끝에 `RECONNECT`(VS Code 를 다시 켜면
  터미널은 /mcp Reconnect, 웹 콘솔은 「다시 연결하기」).
- 세션 시작 훅(`adt_vscode_check.py`): VS Code 가 꺼져 있을 때 사용자 안내에 켠 뒤 다시 연결하는 법, 로그온 끊김 안내에 `NEW_EXTENSION`.
  Claude 에게 주는 말에 `RECONNECT_HINT`(세션 도중 abap_ 도구가 연결 거부로 실패하면 다시 연결하라고 알린다)를 늘 붙인다 — 도중의 끊김은 시작 확인으로 못 잡는다.
- adt-connect SKILL, 길잡이 SAP 탭, `whats_new.d/1139.json`.
- 콘솔이 도중의 끊김을 스스로 알아채 「다시 연결하기」 를 띄우는 일은 #1147 로 나눴다(지금 콘솔은 세션 시작 때 failed 일 때만 버튼을 띄운다).

## 시험
- `test_adt_connect.py`: 확장 설치 여부 반환, VS Code 꺼짐 안내에 /mcp·다시 연결하기, 정상일 때 Claude 에게 ECONNREFUSED 안내, 로그온 끊김·처음 안내에 재시작 안내.
- connect 흐름 시험은 Windows 에서 `.cmd` 감싸개 임시 사본으로 돌려 통과(`test_connect_then_undo_is_byte_identical` 만 main 과 같은 CRLF 이유로 실패).
