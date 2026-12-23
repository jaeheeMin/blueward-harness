---
name: adt-connect
description: 이 PC 의 Claude Code 를 VS Code ADT 확장 안의 SAP 공식 ADT MCP 서버(adt-vscode)에 잇거나, 이은 것을 원래대로 되돌린다. 사용자가 "SAP 연결해줘", "VS Code ADT 연결", "ADT MCP 붙여줘", "adt-vscode 등록해줘", "SAP 연결 끊어줘", "ADT 연결 되돌려줘" 라고 말하거나, 세션 시작 안내가 토큰이 바뀌었다며 다시 실행하라고 할 때 사용한다. 이럴 땐 쓰지 않는다 — ATC 지적 처리는 atc 스킬로, SAP 에 로그온하는 일은 사람이 VS Code 에서 한다(이 스킬은 로그온하지 않는다).
compatibility: Project Repository 의 env/adt-tiers.yaml(writes_allowed true 인 항목과 그 packages), claude 명령, uv 가 필요하다. VS Code 가 없으면 사용자에게 물은 뒤 설치하고(Windows winget, macOS Homebrew), ABAP 확장(sapse.adt-vscode)이 없으면 설치한다. 이 PC 의 VS Code 사용자 설정과 Claude Code 의 이 폴더(local 범위) MCP 등록을 바꾼다.
---

# /harness:adt-connect

비개발자가 VS Code 를 켜고 SAP 에 한 번 로그온하면 Claude Code 가 SAP 공식 ADT MCP 에 붙도록 이 PC 를 설정한다.
`<이 스킬의 base directory>` 는 이 스킬이 로드될 때 위에 표시되는 경로다.

## 무엇을 바꾸나

| 어디 | 무엇 |
|---|---|
| VS Code 사용자 설정(`settings.json`) | `adt.mcpServer.enabled` = true, `adt.mcpServer.accessRestrictionsEnabled` = true, `adt.mcpServer.accessRestrictions` = `destinations`(env/adt-tiers.yaml 의 모든 서버 항목이 맡는 destination, 예: `Z5U_080,Z5U_080_*,Z5U_100,Z5U_100_*`)·`packages-objectChanges`(`writes_allowed: true` 항목의 `packages`, 없으면 최상위 `naming.object_prefixes` 로 시작하는 패키지, 예: `Z*,Y*`), `adt.mcpServer.enableEditFileToolForABAPObjects` = true |
| Claude Code 이 폴더 등록(local 범위, 저장소에 안 남음) | `adt-vscode` = `http://localhost:2236/mcp`, 헤더 `Authorization: Bearer <확장이 쓴 토큰>`. git worktree 에서 실행하면 Claude Code 가 본 저장소 폴더로 등록하므로 본 저장소와 그 worktree 들이 이 등록을 함께 쓴다(#1138) |
| 백업(저장소 밖) | `<CLAUDE_CONFIG_DIR 또는 ~/.claude>/harness-adt-connect/backup.json` — 처음 연결 전 네 키의 원래 값과 원래 글자 |
| 프로그램(없을 때만) | VS Code(사용자가 된다고 한 뒤에만), ABAP 확장 `sapse.adt-vscode` |

- 읽기 전용 항목(`writes_allowed: false`, 예: 100 커스터마이징)의 destination 도 허용 목록에 넣는다(#1117). 그 클라이언트는 공식 MCP 로
  읽을 수 있다. VS Code 는 destination 하나만 읽기 전용으로 만들 수 없어(`packages-objectChanges` 는 허용 destination 모두에 걸린다)
  읽기 전용 클라이언트의 쓰기 도구는 harness 가드(`hooks/mcp_source_guard.py`, `writes_allowed: false`)가 SAP 에 닿기 전에 막는다.
- 패키지(`packages-objectChanges`)는 쓰기 허용 항목에서만 정한다.
- 토큰은 화면·저장소·로그에 내지 않는다. 스크립트 출력에도 없다. 사용자가 토큰을 보여 달라고 해도 출력하지 않는다.
- VS Code 설정 파일에 주석이 있어도 그대로 둔다. 안전하게 고칠 수 없으면(모르는 문법 등) 쓰지 않고 손으로 적을 값을 알려 준다.

## 절차

0. Project Repository 꼭대기에서 실행한다. `env/adt-tiers.yaml` 이 없거나, `writes_allowed: true` 항목이 없거나, 그 항목에
   `packages` 도 `naming.object_prefixes` 도 없으면 스크립트가 멈추고 무엇을 적어야 하는지 알린다(관리자가 정한다. 지어 적지 않는다).
1. 사용자에게 VS Code 를 켜 두라고 한 번 알리고 실행한다.

   ```bash
   uv run --no-project python "<이 스킬의 base directory>/adt_connect.py" connect
   ```

   - 설정을 바꾸기 전에 VS Code(`code` 명령)와 ABAP 확장이 있는지 본다. 있으면 건너뛴다.
   - **VS Code 가 없으면** 아무것도 깔지 않고 종료코드 `1`, JSON 의 `"next": "install-vscode"` 로 멈춘다. 이때 사용자에게
     "VS Code 가 없어요. 설치할까요?" 를 예·아니요로 묻는다(AskUserQuestion). 된다고 하면 Bash 도구 timeout 을 600000 으로 주고
     다시 실행한다. 아니라고 하면 https://code.visualstudio.com/download 에서 직접 설치하라고 알리고 멈춘다.

     ```bash
     uv run --no-project python "<이 스킬의 base directory>/adt_connect.py" connect --install-vscode
     ```

     Windows(팀원 대부분)는 `winget install -e --id Microsoft.VisualStudioCode --scope user --accept-package-agreements
     --accept-source-agreements --silent`(관리자 권한 없이 이 사용자에게만), macOS 는 `brew install --cask visual-studio-code`
     로 설치한다. winget·brew 가 없거나 설치가 실패하거나 설치 뒤에도 `code` 를 못 찾으면 종료코드 `2` 와 공식 내려받기 주소를
     낸다. 설치됐다고 말하지 않는다. Linux 는 자동 설치하지 않는다.
   - **ABAP 확장이 없으면** 따로 묻지 않고 `code --install-extension sapse.adt-vscode` 로 설치한 뒤 목록을 다시 읽어 확인한다
     (연결하려고 스킬을 불렀으므로). 못 깔면 종료코드 `2` 로 확장 화면에서 「ABAP」 을 찾아 설치하라고 안내한다.
   - 설정을 쓰고 확장이 토큰을 쓸 때까지 최대 30초 기다린 뒤 `claude mcp add --scope local --transport http adt-vscode …`
     로 등록하고 `abap_destination_list` 로 연결을 확인한다.
   - 다시 실행해도 된다. 값이 같으면 쓰지 않고, 토큰이 바뀌었으면 등록을 새로 한다. 백업은 처음 값을 지킨다.
2. 출력(JSON 한 줄)의 `message` 를 그대로 전하고 `steps` 를 짧게 요약한다. 종료코드:
   - `0` 연결됨. Claude Code 를 새로 열거나 `/mcp` 에서 `adt-vscode` 를 다시 연결해야(웹 콘솔 세션은 「다시 연결하기」) 도구가 보인다고 알린다.
     VS Code 를 다시 켜면 열려 있던 세션의 연결이 끊기니 그때도 같은 방법으로 다시 연결한다고 알린다(#1139, 2026-12-14 Windows 실측).
     이번 실행에서 ABAP 확장을 설치했으면 VS Code 를 완전히 껐다 켠 뒤 다시 로그온하라고 알린다 — 설치 직후에는 화면에 로그온돼
     보여도 SAP 도구가 로그온 안 됨(PROJECT_NOT_LOGGED_ON)으로 실패했다(같은 실측).
   - `1` 사람이 할 일이 남았다(VS Code 설치 허락, VS Code 켜기, 로그온). 처음 쓰는 사람은 VS Code 명령 팔레트에서
     「ABAP: New Destination...」 으로 destination 을 먼저 만들고 「ABAP: Log On to Destination」 으로 로그온한다(본인 계정이라
     사람이 한다). 한 뒤 다시 실행하거나 새 세션을 연다. 꼭 로그온해야 하는 곳은 쓰기 허용 destination(예: `Z5U_080`)뿐이다.
   - 100(커스터마이징)을 읽어야 하는 사람(CTS 커스터마이징 요청 읽기, 설정값 조회)은 destination 을 하나 더 만든다:
     「ABAP: New Destination...」 에서 HTTP, `https://my406600.s4hana.cloud.sap`, 이름 `Z5U_100` 으로 만들고 「ABAP: Log On to
     Destination」 으로 로그온한다. 100 을 안 쓰면 만들지 않아도 된다(로그온돼 있지 않아도 연결 확인은 실패로 치지 않는다).
   - `2` 하지 않았거나 못 했다. 사유와 손으로 할 일을 그대로 전한다. 연결됐다고 말하지 않는다.
3. 상태만 보려면 `… adt_connect.py status`(읽기만 한다).

## 되돌리기

사용자가 "연결 끊어줘", "되돌려줘" 라고 하면 실행한다.

```bash
uv run --no-project python "<이 스킬의 base directory>/adt_connect.py" undo
```

`claude mcp remove adt-vscode --scope local` 로 이 폴더 등록을 지우고, 백업한 VS Code 값을 원래 글자(들여쓰기 포함) 그대로
되돌린다(연결 전에 없던 키는 지운다). 설치한 VS Code·ABAP 확장은 지우지 않는다. 같은 PC 의 다른 저장소도 연결돼 있으면 VS Code 설정은 그 저장소까지 되돌릴 때 원래대로 돌린다.
worktree 에서 되돌리면 본 저장소와 다른 worktree 의 연결도 함께 끊긴다(등록을 함께 쓴다).
커뮤니티 ADT MCP(.mcp.json 의 서버)는 건드리지 않는다 — 되돌아갈 길로 남아 있다.

## 공식 경로로 못 하는 일

IAM 앱 게시, 비즈니스 카탈로그 만들기·앱 배정·게시, ABAP 오브젝트 삭제, (2702 전까지) 전송요청 릴리스는 공식 MCP 로 할 수 없다
(새 Fiori 앱 하나에 사람 몫은 Eclipse 에서 약 6번 클릭이다). 그 일이 필요해지면
`<이 스킬의 base directory>/../../rules/sap-handoff.md` 대로 사람에게 Eclipse 에서 할 일을 짚어 맡기고, 끝나면 조회 도구로
확인한다. 다른 길(ADT API 직접 호출 등)로 대신 하지 않는다.

## 세션 시작 확인

이 폴더에 `adt-vscode` 가 등록돼 있으면 세션을 열 때 훅(`hooks/adt_vscode_check.py`)이 연결을 한 번 확인하고, VS Code 가
꺼져 있거나 로그온 전이면 「VS Code 를 켜고 로그온하세요」 를 알린다(켠 뒤에도 그 세션에서 SAP 도구가 안 되면 `/mcp` 에서
Reconnect, 웹 콘솔은 「다시 연결하기」). 확인하지 못했으면 됐다고 하지 않고 확인하지 못했다고 알린다. 세션 도중 VS Code 를 다시 켜
끊긴 것은 시작 확인으로 못 잡으니, 훅이 Claude 에게 abap_ 도구가 연결 거부로 실패하면 다시 연결하라고 알리게 한다.
로그온을 요구하는 곳은 쓰기 허용 destination(080)뿐이다. 읽기 전용 destination(100)은 로그온돼 있지 않아도 알리지 않는다.
