# #1105 /harness:adt-connect 가 VS Code·ABAP 확장이 없으면 설치, 원복 글자 같음 (2026-12-13)

## 배경
#1102 후속. 팀원 PC 준비 단계를 줄인다(실사용자는 대부분 Windows). 12/13 실측에서 원복 뒤 VS Code 설정 값은 같았지만
`adt.mcpServer.accessRestrictions` 안쪽 들여쓰기가 4칸에서 6칸으로 바뀌었다.

## 한 것
| 파일 | 내용 |
|---|---|
| `plugins/harness/skills/adt-connect/adt_connect.py` | `connect` 가 설정을 바꾸기 전 준비 확인(`ensure_prerequisites`), `--install-vscode`, 백업에 원래 글자(`raw`), 원복 때 글자째 되돌림, 첫 사용자 안내(「ABAP: New Destination...」) |
| `plugins/harness/hooks/adt_vscode.py` | `_dump` 가 파일의 들여쓰기 단위를 따름, `Raw`·`raw_value`·`parse_raw`, `write_settings` 는 바뀐 게 없으면 쓰지 않고 주석은 줄 때만 거절 |
| `plugins/harness/skills/adt-connect/SKILL.md` | 언제 묻는지, 설치 명령, Bash timeout 600000 |
| `docs/guide/harness-guide.html` | SAP 탭 adt-connect 절 |
| `plugins/harness/console/whats_new.d/1105.json` | 새 소식 |
| `checker/tests/test_adt_connect.py` | 시험 추가(설치 흐름 8종, code 찾기, run_cmd 시간 초과, 원복 글자 같음 등) |

## 판단: 설치 흐름
- `code` 가 없으면 말없이 깔지 않는다. `status: action`, `next: install-vscode` 로 멈추고 SKILL.md 가 Claude 에게 예·아니요로
  묻게 한다. 된다고 하면 `connect --install-vscode` 가 Windows `winget install -e --id Microsoft.VisualStudioCode --scope user
  --accept-package-agreements --accept-source-agreements --silent`, macOS `brew install --cask visual-studio-code` 를 돌린다.
  Linux 는 자동 설치하지 않는다.
- 성공 판정은 설치 명령의 종료코드가 아니라 **설치 뒤 `code` 를 실제로 찾았는가**다. 못 찾으면 `cannot` 과
  https://code.visualstudio.com/download. 설치 직후에는 PATH 가 안 바뀌므로 `%LOCALAPPDATA%\Programs\Microsoft VS Code\bin\code.cmd`,
  Program Files, `/Applications/Visual Studio Code.app/...`, Homebrew bin 을 함께 본다.
- Windows 에서는 `code.cmd`·`.exe` 만 쓴다. Git Bash PATH 의 확장자 없는 `code`(sh 스크립트)는 CreateProcess 로 못 부른다.
  `.cmd` 는 목록 인자로 바로 부른다(인자는 고정 글자뿐).
- ABAP 확장은 스킬을 부른 것 자체가 연결 의사라 따로 묻지 않는다. 설치 뒤 `--list-extensions` 를 다시 읽어 확인한다.
- 시간 한도: 설치 420초, 확장 설치 120초, 목록 60초(Bash 도구 10분 안).

## 판단: 원복 글자 같음
- 원인: `_dump` 가 늘 `indent=4` 로 쓰고 최상위 들여쓰기를 앞에 붙여, 2칸 파일은 안쪽이 2+4=6칸이 됐다. 이제 최상위 키의
  들여쓰기를 한 단계로 보고 안쪽도 그만큼 늘린다(탭 파일은 탭).
- 이슈 지시의 "파일 전체 원문을 백업해 두었다가 연결 직후 글자와 같으면 통째로 되돌리기" 는 쓰지 않았다. 연결 직후 확장이
  같은 파일에 토큰을 써서 실제로는 거의 맞지 않고, 원문 통째 백업은 다시 연결할 때 예전 토큰을 백업 파일에 남긴다. 대신
  관리하는 네 키마다 **원래 값 글자(`raw`)** 를 백업해 원복 때 그 자리에 넣는다. 다른 데를 안 고쳤으면 연결 전과 바이트까지
  같고(시험), 사용자가 다른 키를 고쳤거나 토큰이 생겼어도 네 키는 원래 글자로 돌아간다. `raw` 가 없는 예전 백업은 값으로
  되돌리되 파일 들여쓰기를 따른다.

## 확인하지 못한 것
- 실제 Windows 에서 winget 설치(회사 정책 차단, 이미 설치된 경우 종료코드), Git Bash 에서 `code.cmd --list-extensions` 실행은
  시험 흉내만 했다. 실제 PC 에서 확인해야 한다.
