---
name: release
description: harness 플러그인·엔진을 릴리즈한다. 직전 태그 이후 main 변경을 보고 시맨틱 버저닝 자리(major·minor·patch)를 정해 release-tag 워크플로를 수동 실행하고, 버전·태그·stable·GitHub 릴리즈(커밋 제목으로 자동 작성)를 확인한다. "/release", "릴리즈 해", "릴리즈 해줘"
---

# 릴리즈

main 에 push 해도 버전은 오르지 않는다. 사용자가 "릴리즈 해" 라고 할 때만 이 스킬로 `.github/workflows/release-tag.yml` 을
돌린다. 워크플로가 plugin.json version 을 올리고, 새 소식 조각에 버전을 쓰고, 봇 커밋과 `v{version}` 태그를 올리고,
`stable` 을 옮기고, GitHub 릴리즈(노트는 직전 태그 이후 커밋 제목)를 만들고, Teams 로 알린다.
릴리즈 노트 초안을 사용자에게 보여 주거나 확인받지 않는다.

릴리즈 주기(2026-12-12 결정): 주 1회 정한 요일에 하고, 팀원 작업에 영향 있는 고장은 바로 한다. 팀원은 `stable` 태그를
받으므로 이 스킬이 `stable` 을 옮겨야 팀원에게 간다. 스킬이 스스로 주기를 챙기지는 않는다(사용자가 부를 때만).

## 할 일

1. `git fetch --tags origin` 뒤 `git status -sb` 로 로컬 main 이 origin/main 보다 앞서 있는지 본다. 앞서 있으면
   (push 안 한 커밋) 그 커밋은 이번 릴리즈에 안 들어간다고 한 줄로 알리고, push 할지 물은 뒤 진행한다.
2. 직전 태그를 찾는다: `git tag --list 'v[0-9]*' | sort -V | tail -1`. 그 뒤 변경을 읽는다:
   `git log --first-parent --invert-grep --grep='^chore(release): v' --format='%h %s' <직전 태그>..origin/main`.
   비어 있으면 "릴리즈할 변경이 없어" 라고 하고 멈춘다.
3. 올릴 자리를 정한다(시맨틱 버저닝, 지금 `0.x` 라도 같은 기준).
   - **major**: Project Repository 쪽이 손대야 따라오는 깨지는 변경. 재사용 워크플로 입력·출력을 없애거나 이름을
     바꿈, `rules.yaml`·템플릿 형식이 옛 것과 안 맞게 바뀜, 스킬·명령을 없애거나 이름을 바꿈, 커밋 메시지에
     `BREAKING CHANGE` 나 `feat!:` 가 있음. 애매하면 diff(`git diff <직전 태그>..origin/main --stat` 과 해당 파일)를 본다.
   - **minor**: 깨지지 않는 새 기능. `feat:` 커밋, 새 스킬·규칙 종류·콘솔 기능.
   - **patch**: 나머지(`fix:`·`docs:`·`chore:`·`refactor:`·시험만).
   가장 높은 것 하나를 고른다. major 는 실행 전에 이유를 한 줄로 말하고 확인받는다. minor·patch 는 바로 실행한다.
4. 실행: `gh workflow run release-tag.yml --ref main -f bump=<patch|minor|major>`. 몇 초 뒤
   `gh run list -w release-tag.yml -L 1 --json databaseId,status` 로 실행 id 를 찾고 `gh run watch <id> --exit-status` 로 끝까지 본다.
5. 확인: `git fetch --tags origin` 뒤 새 `v{version}` 과 `stable` 이 origin/main 끝(봇 커밋)을 가리키는지,
   `gh release view v{version} --json url` 로 릴리즈가 있는지 본다.
6. 사용자에게 짧게 알린다: 새 버전(이전 → 새, 고른 자리와 이유 한 줄), 릴리즈 링크. 실패하면 실행 로그
   (`gh run view <id> --log-failed`)에서 사유를 찾아 그대로 말한다. 통과라고 뭉개지 않는다.
7. 로컬 main 을 봇 커밋까지 당긴다(`git pull --ff-only`). 안 되면 사유를 알리고, 작업 트리의 안 올린 변경은 건드리지 않는다.

## 하지 않는 것

- plugin.json version 이나 태그를 손으로 고치거나 붙이지 않는다. 워크플로만 쓴다.
- 이미 만든 태그를 옮기거나 지우지 않는다.
