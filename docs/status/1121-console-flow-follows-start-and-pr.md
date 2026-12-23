# #1121 웹 콘솔 「작은 수정」 진행 칸이 start·PR 을 따라가게

## 측정 (2026-12-13, public-cloud 세션 6b18a7da)

- 콘솔이 세션에 보낸 첫 말은 `/harness:start [요청]` 슬래시 명령이다. 세션 기록에 `<command-name>/harness:start</command-name>` 과
  start 의 SKILL.md 본문이 그대로 실려 있다. 슬래시 명령은 Skill **도구**를 거치지 않으므로 기록의 Skill 호출이 deliver 하나뿐이었다.
  start 를 건너뛴 것이 아니다. 세션은 start 절차대로 `git pull` → `issue-and-release.md`·`branching.md` 읽기 → `gh issue create` →
  `git checkout -b` → `pr_queue --mine` 을 했다.
- 콘솔 저장 상태(`sessions.json`)도 `skillStates.start = done` 이다(UserPromptExpansion 훅이 start 를 받았다).
- 이슈 초안을 보여 주는 단계가 없었던 것은 start SKILL.md 3단계가 초안 확인 없이 `gh issue create` 를 하라고 적혀 있기 때문이다.
  규칙(`rules/`)·훅 어디에도 "초안을 먼저 보인다" 는 문장이 없다. 손으로 친 `gh issue create`·`git checkout -b` 를 막는 훅도 없다 —
  start 자신이 Bash 로 그 명령을 치므로 훅은 스킬 안팎을 가를 수 없다. 이번 PR 은 이 부분을 바꾸지 않았다(아래 미결).
- 시작(12:09:39)부터 PR 생성(12:15:47)·턴 끝 Stop(12:16:22)까지 **한 턴**이었다. 저장 상태의 세 단계 `doneAt` 이 모두 12:16:23 이다.

## 원인 (진행 칸)

- `flows.py` 의 start 단계 완료 근거는 `skill_done` + `on_work_branch` 이고, `skill_done` 은 턴 끝(Stop, `turn_ended`)에만 켜진다.
- 턴 중간의 판정은 1분 다시 판정(`refresh_open_prs`, PR 을 만든 뒤부터)뿐이다. PR 을 만든 뒤 35초 만에 턴이 끝나 그것도 돌지 않았다.
- 그래서 브랜치를 만든 뒤 080 작업·deliver·PR 동안 내내 「작업 시작하기 · 지금」 이었다. 턴 끝에 한꺼번에 「머지 기다리기」 로 넘어갔다.

## 고친 것

- `flows._left_base`: 작업 브랜치를 만드는 스킬 단계(done 에 `on_work_branch`)가 진행 중이고, 그 스킬이 시작된 뒤 기본 브랜치에 있는 것을
  보았는데 지금 작업 브랜치면 `skill_done` 으로 친다. 기본 브랜치를 본 적이 없으면(작업 브랜치에서 start 를 시작해 1단계 deliver 정리 중일 수 있다)
  예전처럼 턴 끝을 기다린다. 브랜치를 못 읽으면 아니라고 본다.
- `hooks_api._post_tool_use`: start 단계가 도는 중(`flows.watches_branch`)이면 Bash 가 끝날 때마다, 이 세션이 `gh pr create` 로 PR 을
  만들면 그 자리에서 `refresh_git` 으로 다시 판정한다(PR 이 열리면 기존 #1027 D-1 규칙으로 머지 앞 단계가 끝난다).
- 시험: `test_1121_fix_flow_follows_start_branch_and_pr_within_one_turn`, `test_1121_start_on_a_work_branch_waits_for_the_turn_end`.
- 문서: `docs/design/web-console.md` 갈래 판정 절, 길잡이 「갈래와 순서 막대」.

## 미결

- start 가 이슈 초안을 사람에게 보여 주고 만들게 할지는 스킬 동작 변경이라 정하지 않았다(srs·spec 이 부르는 브랜치 확인 절에도 걸린다).
- ~~콘솔에서 「작은 수정」 을 다시 돌려 실물로 진행 칸 이동을 확인하는 일은 못 했다.~~ → 했다(아래 「실물 확인 (2026-12-14, Aside)」).

## 같이 고친 것: 시험용 브라우저가 쌓이던 것 (2026-12-13)

콘솔 화면 시험이 띄운 헤드리스 브라우저가, 시험 작업자가 강제로 끊기면 부모 없이 남았다(`__exit__` 가 안 돎).
이날 25개가 쌓여 부하가 645 까지 올랐고, 그 탓에 다른 PR 들의 콘솔 화면 시험이 시간 초과로 실패했다.
`checker/tests/console_mockup/cdp.py` 의 `reap_orphans` 가 브라우저를 띄우기 전에, 시험 프로필(`console-check-`)을 쓰는
부모 없는(ppid 1) 본 프로세스만 끈다(POSIX). 정리 뒤 `test_console_ui_render.py` 152 통과.

## 실물 확인 (2026-12-14, Aside)

public-cloud 에서 「작은 수정」 세션을 콘솔로 돌렸다(이슈 #910, PR #911. 둘 다 병합하지 않고 닫았다).

- start 단계 끝: 13:49:27, 작업 브랜치를 만든 바로 뒤.
- 고치기·deliver 단계 끝: 13:50:18, PR 을 만든 바로 뒤.
- 턴 끝(Stop): 13:50:37.
- 고치기 전에는 세 단계가 모두 턴 끝에 한꺼번에 끝났다. 이번에는 턴 안에서 차례로 끝났다.

### 같은 날 찾은 결함 두 개와 고친 것 (브랜치 `fix/console-pr-card-pending-and-cd-semicolon`, 이슈 없이 작은 수정)

1. **PR 을 만든 바로 뒤 PR 카드가 「? 확인 못 함」** (13:50, 세션 983f79ef). 1분 뒤에는 「검사 중 · 승인 기다림」 이었다.
   원인: 막 연 PR 은 GitHub 이 검사를 아직 안 달아 `statusCheckRollup` 이 빈 목록이고, `gitstate.summarize_checks` 가 이를 `none` 으로,
   `flow-logic.js` `stepLine` 이 pass·pending 이 아닌 값을 `unk` 로 바꿨다.
   고친 것: `gitstate.PR_FIELDS` 에 `createdAt` 을 더하고, 열린 PR 의 검사 목록이 비었고 만든 지 `CHECKS_START_WINDOW`(300초) 안이면
   `checks=pending`, `checksStarting=true` 로 둔다(`checks_starting`). 화면 줄은 「검사 시작을 기다리는 중」. 300초가 지나도 검사가 없거나
   만든 시각을 못 읽으면 예전처럼 `none`(확인 못 함)이고 통과로 치지 않는다(CLAUDE.md 7). `my_open_prs` 도 같은 기준이다.
   300초 근거: 두 저장소 최근 PR 80개의 만든 시각과 첫 검사 `startedAt` 차이가 대개 4~10초, 다시 돌린 검사로 보이는 것을 빼면 길어야 82초.
   시험: `test_just_opened_pr_without_checks_waits_then_becomes_unknown_not_pass`, `test_web_console_ui` 의 `session_strip_only_known_cells`.
2. **`cd 폴더; 명령` 이 `cd 폴더 && 명령` 과 달리 승인 카드를 띄움** (세션 33bc74b3, `cd <public-cloud>; uv run … run_engine.py code_rules --json src/x.clas.abap`).
   `risk.classify` 로 확인: `&&` 이거나 cd 가 없으면 safe, `;` 면 unknown.
   고친 것: `risk.classify_bash` 가 맨 앞 `cd 폴더;` 를 만나면 `cd 폴더 && 명령`(cd 한 폴더)과 cd 를 뺀 `명령`(cd 가 실패해 원래 폴더에서 돈다)
   두 가지로 판정해 둘 다 safe 일 때만 safe, 어느 쪽이든 위험이면 위험이다. `cd sub; cat ../x` 처럼 두 폴더에서 뜻이 갈리면 묻는다.
   맨 앞이 아닌 cd, 두 번째 cd, `||`·`&`, PowerShell 은 그대로다.
   시험: `test_leading_cd_semicolon_is_safe_only_when_safe_in_both_folders`. 전에는 `;` 면 묻는다고 적었던 두 시험의 기대값을 바꿨다
   (`test_1018_field_commands_from_real_sessions`, `test_risk_cd_is_safe_only_as_leading_cd_and_and_into_a_real_work_folder`).
