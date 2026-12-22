# #1138 worktree 에서 adt-connect 가 등록을 못 찾아 늘 실패하고, 세션 시작 로그온 확인도 건너뜀

## 실측(2026-12-14, Windows, public-cloud worktree `window-test`, harness 0.13.0/0.14.0)
- worktree 에서 `claude mcp add --scope local` → `.claude.json` 의 `projects` 키는 본 저장소(`…/orca/public-cloud`)로 남고 worktree 키는 생기지 않았다.
  같은 폴더의 `claude mcp get adt-vscode` 는 Local config, Connected — Claude Code 는 본 저장소 키에서 읽는다.
- 하네스는 worktree 꼭대기 키로만 찾아: connect 첫 실행 「등록이 보이지 않아요」, 다시 실행 「already exists」, status 「등록돼 있지 않아요」,
  세션 시작 훅은 말없음(080 로그온이 끊긴 채 세션이 열림).

## 고침
- `adt_vscode.main_checkout()` — worktree 의 `.git` 파일(`gitdir:`) → 그 폴더의 `commondir` 로 본 저장소를 찾는다. git 을 부르지 않는다(훅 속도·stdlib).
  `.git` 이 폴더(일반 저장소)·`commondir` 없음(서브모듈)·본 저장소가 bare 거나 사라짐 → None(예전처럼 저장소 꼭대기).
- `registration_keys()`·`find_registration()` — 본 저장소 키 먼저, 없으면 worktree 키(예전 판이 남긴 등록 대비). 두 키에 다른 토큰이 있으면 본 저장소 쪽.
- `registered_entry()`(세션 시작 훅, `mcp_source_guard` 의 SAP 소스 읽기 #1110)가 이 순서로 찾고, 돌려주는 폴더는 worktree 꼭대기(그 `env/adt-tiers.yaml` 을 읽는다).
- `adt_connect.py` connect·status·undo 가 `find_registration` 을 쓴다. add 가 「already exists」 인데 등록을 못 찾으면 원문 대신
  「등록 위치를 확인하지 못했어요」 + `claude mcp get` 으로 확인하는 법(검사 불능). 백업 `projects` 는 등록 키(본 저장소)로 남긴다.
  worktree 에서 연결·되돌리면 등록을 함께 쓴다는 것을 steps 에 적는다.
- SKILL.md·길잡이 SAP 탭에 worktree 에서 등록을 함께 쓴다는 것.

## 시험
- `checker/tests/test_adt_connect.py`: 본 저장소 찾기(상대·절대 commondir, 상대 gitdir, 진짜 `git worktree add`), 서브모듈·본 저장소 사라짐·bare·깨진 `.git`,
  두 키 우선순위, worktree 하위 폴더에서 훅이 로그온 끊김을 알림, worktree connect·다시 connect·status·undo, 보이지 않는 키의 「already exists」.
- 가짜 claude 는 `FAKE_CLAUDE_KEY` 로 등록 키를 받고, 이미 있으면 진짜처럼 「already exists」 로 실패한다.
- connect 흐름 시험은 Windows 에서 건너뛴다(가짜 claude 가 shebang). 로컬 Windows 에서 `.cmd` 감싸개로 임시로 돌려 두 새 시험 통과를 확인했다.
  이때 `test_connect_then_undo_is_byte_identical` 만 실패하는데 main 에서도 같다 — 시험이 원본을 `write_text` 로 써 Windows 에서 CRLF 가 되고 LF 바이트와 비교해서다(코드 결함 아님).

## 확인 못 한 것
- macOS 에서 worktree 의 local 등록이 어느 키에 남는지는 실측하지 않았다. worktree 키를 두 번째로 보는 찾기가 그 대비다. 맥에서 실측해 이 파일에 더한다.
- 실물(public-cloud worktree)에서의 확인은 병합·릴리즈 뒤에 한다.
