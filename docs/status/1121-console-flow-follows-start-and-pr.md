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
- 콘솔에서 「작은 수정」 을 다시 돌려 실물로 진행 칸 이동을 확인하는 일은 못 했다.

## 같이 고친 것: 시험용 브라우저가 쌓이던 것 (2026-12-13)

콘솔 화면 시험이 띄운 헤드리스 브라우저가, 시험 작업자가 강제로 끊기면 부모 없이 남았다(`__exit__` 가 안 돎).
이날 25개가 쌓여 부하가 645 까지 올랐고, 그 탓에 다른 PR 들의 콘솔 화면 시험이 시간 초과로 실패했다.
`checker/tests/console_mockup/cdp.py` 의 `reap_orphans` 가 브라우저를 띄우기 전에, 시험 프로필(`console-check-`)을 쓰는
부모 없는(ppid 1) 본 프로세스만 끈다(POSIX). 정리 뒤 `test_console_ui_render.py` 152 통과.
