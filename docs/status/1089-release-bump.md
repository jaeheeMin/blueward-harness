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
