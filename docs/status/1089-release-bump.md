# #1089 플러그인 버전을 PR 대신 병합 뒤 Actions 가 올리기

## 왜

배포되는 파일을 고친 PR 마다 `plugin.json` version 과 새 소식 조각의 version 을 직접 올려서, 관련 없는 PR 끼리도 둘 이상
열리면 같은 줄에서 늘 충돌했다(최근 30일 main 의 plugin.json 변경 커밋 168개). #1074·#1077 의 재매김은 5~10분씩 걸리고 CI 가
한 번 더 돌았다.

## 무엇을 바꿨나

- PR 검사(`checker/plugin_version.py`)를 뒤집었다. PR 이 plugin.json version 을 바꾸면 실패("버전은 병합 뒤 Actions 가 올린다").
  PR 이 새로 더한 새 소식 조각에 `version` 이 있어도 실패한다.
- `release-tag.yml` 이 main 끝을 받아 다음 패치 버전(max(가장 큰 `v*` 태그, plugin.json version)+1)을 plugin.json 과
  version 없는 조각에 쓰고, 봇 커밋 `chore(release): v{version} [skip ci]` 과 `v{version}` 태그를 `git push --atomic` 한 번으로 올리고 `stable` 을 옮긴다.
  push 가 거절되면 세 번까지 다시 받아서 한다. 실패 알림 이슈·Teams 알림·concurrency 는 그대로다.
- 조각에 version 을 써 넣는 쪽을 골랐다. 콘솔(`server.py` `read_whats_new_fragments`)이 조각의 version 을 버전 키로 읽기 때문이다.
  병합 직후 봇 커밋 전의 version 없는 조각은 콘솔이 "못 읽은 조각" 으로 치지 않고 조용히 건너뛴다.
- 걷어냄: `checker/version_rebase.py`(#1074), `checker/plugin_version_overlap.py`·`scripts/check_plugin_version_overlap.py`(#324·#470)와
  시험, `checker.yml` 의 겹침 단계, deliver·sync 스킬의 "판 번호 충돌" 절차, `run_engine.py` 모듈 목록의 `version_rebase`.
- 문서: CLAUDE.md 원칙 8, `rules/issue-and-release.md`·`commit-and-pr.md`, agents 두 곳, README 두 곳, `checker/README.md`, 길잡이 네 곳.

## 확인한 것(2026-11-29)

- main 브랜치 보호: `gh api .../branches/main/protection` → 404 "Branch not protected", rulesets·branch rules 모두 빈 목록.
  봇 push 를 막는 것이 없다. 워크플로 기본 권한은 read 지만 release-tag 는 `contents: write` 를 명시한다.
- GITHUB_TOKEN 으로 push 한 커밋·태그는 새 워크플로를 만들지 않는다(workflow_dispatch·repository_dispatch 만 예외). `[skip ci]` 도 넣었다.

## 남은 것

- 옛 방식으로 열린 PR 의 전환: main 과 충돌하면 plugin.json 은 main 쪽을 택하고, 새 소식 조각(`whats_new.d/<이슈>.json`)에서 `version` 칸을 지운다.
- 하네스 저장소 PR 끼리 plugin.json version 순으로 병합 순서를 정하는 규칙(`checker/pr_queue.py` (d), `pre-bash-git-guard.sh`,
  `pr-queue-self.yml`, `rules/governance.md`, 길잡이)은 그대로 두었다. PR 이 version 을 바꾸지 않으니 이 규칙에 걸릴 PR 이 없다.
  코드와 문서를 함께 걷어내는 것은 따로 한다.
- 병합 뒤 첫 실행이 0.10.336 을 매기는지 Actions 에서 확인한다.

## 수동 릴리즈로 바꿈(2026-12-02)

### 왜

main 에 바로 push 하는 일이 많아지자 push 마다 patch 버전이 올랐다(12/1 하루 push 5번에 0.10.344 → 0.10.348).
사용자가 "릴리즈 해" 라고 할 때만 버전·태그·릴리즈가 생기게 하기로 했다.

### 무엇을 바꿨나

- `release-tag.yml`: `push` 트리거와 paths 를 지우고 `workflow_dispatch` 만 남겼다. 입력 `bump`(patch·minor·major, 기본 patch).
  시맨틱 버저닝으로 고른 자리를 올리고 아래 자리를 0 으로 한다. 태그 단계 뒤에 "GitHub 릴리즈 만들기" 단계를 더했다 —
  노트는 직전 태그 이후 커밋 제목(봇 커밋 제외). `gh --generate-notes` 는 PR 기준이라 main 직접 커밋에서는 비어 나와 쓰지 않았다.
  이미 릴리즈가 있으면 건드리지 않는다.
- 이 저장소 전용 스킬 `.claude/skills/release/SKILL.md`(`/release`): 변경을 읽고 major·minor·patch 를 정해 워크플로를
  실행하고 결과를 확인한다. 릴리즈 노트 초안은 사용자에게 보여 주지 않는다(사용자 결정). major 만 실행 전에 이유를 말하고 확인받는다.
- 시험(`test_engine_pin.py`): paths 와 배포 범위를 맞추던 시험 두 개를 지우고, push 트리거가 없음·bump 입력·릴리즈 단계·
  bump 별 버전 계산(patch 0.10.55, minor 0.11.0, major 1.0.0)·틀린 bump 실패를 더했다.
- 문서: CLAUDE.md 원칙 8, `rules/issue-and-release.md`, README, `checker/README.md`, `engine_spec.py`·`plugin_version.py` 설명,
  길잡이 두 곳, "병합 뒤 Actions 가 올린다" 문구를 "릴리즈 때" 로.

### 알아 둘 것

- 마켓플레이스는 main 을 가리킨다. 이미 설치한 팀원은 version 이 같으면 갱신을 받지 않지만, 릴리즈 사이에 새로 설치하면
  main 의 플러그인 파일과 직전 태그의 엔진을 받는다.
- 길잡이 아티팩트 재게시는 아직 하지 않았다.
