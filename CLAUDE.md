# CLAUDE.md

이 저장소에서 지킬 행동 규칙의 요약과 세부 문서 색인이다. 미결 사항과 현재
요약은 [`docs/status.md`](docs/status.md), 작업별 진행 기록은 `docs/status/` 에
있다 — 훅, Actions, 스캐폴드, 승인 검사, 코드 검사 등을 건드리기 전에 관련
기록을 읽는다(이슈 번호로 파일을 찾거나 `grep -r`. 2026-10-13 까지 기록은
`docs/status/archive-until-2026-10-13.md`).

## 이 저장소는 무엇인가

문서가 정해진 템플릿을 따르는지 검사하고, 어긋나면 거절하며 쓸 템플릿을
안내하는 체계(**doc-guard**)의 Plugin Repository(`jaeheeMin/blueward-harness`)다.

- `checker/` — 검사 엔진. 문서·코드를 읽어 규칙 위반 목록을 낸다.
- `plugins/harness/` — 엔진을 부르는 훅과 협업 Skill·규칙을 담은 Claude Code
  플러그인. 엔진은 들어 있지 않다. 이 저장소 자체가 마켓플레이스다.
- `.github/workflows/pr-checks.yml`·`pr-review.yml`·`main-checks.yml` — Project Repository 가 불러 쓰는
  재사용 워크플로(PR 검사·승인 재판정·main push 검사. gitleaks·doc-guard·ssot-approval·risk-gate·pr-queue 가 단계로 들어 있다).

**Project Repository** 는 고객사 프로젝트마다 따로 생기며, 산출물과 함께 검사
기준(`templates/`, `rules/`)을 담는다. 검사는 거기서 PR 을 열 때 걸리고, 엔진만
이 저장소에서 가져간다.

## 건드리기 전에 알아야 할 것

1. **엔진은 플러그인 밖에 둔다.** 같은 엔진을 훅(팀원 PC)과 Actions(GitHub
   서버) 두 곳에서 부른다. Actions 는 이 저장소를 체크아웃하고, 훅은 `uvx` 로
   이 저장소의 GitHub 원격을 받는다(마켓플레이스 설치본엔 엔진이 없다).
2. **규칙은 코드가 아니라 데이터다.** 고객사별 `rules.yaml`, 규칙 종류는 모듈
   등록. 규칙이 늘 때 엔진 코드를 고치게 되면 설계가 어긋난 것이다.
3. **기준은 Project Repository 안에 둔다.** 저장소 간 읽기 권한이 필요 없게.
4. **주 관문은 Actions, 훅은 보조다.** 오피스로 만든 문서는 훅을 안 거친다.
5. **문서를 올리는 사람은 쓴 팀원이다.** 고객사 직접 업로드는 범위 밖.
6. **문서 버전은 파일명에 남긴다**(`개발사양서_v0.1.xlsx`), 이전 판도 지우지 않는다.
7. **"검사를 못 했다" 를 "통과" 나 "위반" 으로 뭉개지 않는다.** 검사할 수
   없으면 통과시키지도, 위반이라 하지도 말고 검사 불능이라고 말한다.
8. **커밋·PR 은 `plugins/harness/.claude-plugin/plugin.json` 의 version 을 바꾸지 않는다. 버전은 사용자가
   "릴리즈 해" 라고 할 때만 오른다(#1089, 수동 릴리즈 2026-12-02).** main 에 push 해도 버전·태그는 그대로다.
   릴리즈는 이 저장소의 `/release` 스킬(`.claude/skills/release/`)이 변경을 보고 시맨틱 버저닝 자리(major·minor·patch)를
   정해 `release-tag.yml` 을 수동 실행하고, 워크플로가 plugin.json 에 새 버전을 쓰는 봇 커밋을 push 하고 엔진 태그
   `v{version}` 을 붙이고 `stable` 을 옮기고 GitHub 릴리즈(노트는 커밋 제목)를 만든다. 그 전까지 main 의 변경은 팀원에게
   퍼지지 않는다. 릴리즈는 주 1회 정한 요일에, 팀원 작업에 영향 있는 고장은 바로 한다(2026-12-12). 팀원은 플러그인을
   `stable` 태그로 받는다(scaffold 설정의 `"ref": "stable"`). 훅은 엔진을 plugin.json version 과 같은 태그로, caller workflow 는 `@stable`
   로 받는다(#149). PR 이 version 을 바꾸면 PR 검사가 실패한다. 팀원이 알 만한 변경의 새 소식은
   `plugins/harness/console/whats_new.d/<이슈번호>.json` 에 `{"lines": [...]}` 로 쓰고(PR 끼리 충돌하지 않게),
   version 은 적지 않는다(릴리즈 때 Actions 가 매긴다).
9. **스킬·규칙·훅 동작을 바꾸면 길잡이도 고친다.**
   `docs/guide/harness-guide.html` 의 해당 탭을 같은 PR 에서 고치고, 병합 뒤
   아티팩트에 다시 올린다(`docs/guide/README.md`). public-cloud 쪽 변경은 이
   저장소에 길잡이 갱신 이슈로 남긴다.
10. **진행 기록은 `docs/status/<이슈번호>-<영문-요약>.md` 한 파일로 쓴다.**
   `docs/status.md` 에 기록을 붙이지 않는다(PR 끼리 같은 자리 충돌이 난다).
   `docs/status.md` 에는 기록 목록(색인)도 두지 않는다.
11. **작업 순서(어떤 일을 어떤 스킬 순서로 하는가)의 정본은 `plugins/harness/workflow.json` 이다.** 항목마다
   근거 스킬·규칙 문장(`basis`)을 달고, 웹 콘솔은 이 파일을 읽어 그리기만 한다. 스킬·규칙의 절차 문장을 바꾸면 이 파일의
   `quote` 도 맞추고, 새 스킬은 순서나 도구로 넣는다(PR 검사가 확인한다).

## 이 저장소에는 harness 플러그인을 적용하지 않는다

이 저장소는 플러그인을 **만드는** 곳이라, 플러그인이 Project Repository 에 거는 규칙·훅·스킬을
여기서 따르지 않는다. 브랜치·이슈·PR 절차, `/harness:start`·`/harness:deliver`, 커밋·푸시를 막는 훅
모두 이 저장소에는 없다(`.claude/settings.json` 의 `enabledPlugins` 와 `.githooks/` 를 두지 않는다).

플러그인을 시험할 때만 새 Claude Code 세션을 띄우며 작업 트리의 플러그인을 명시해 싣는다.
훅이 엔진을 plugin.json version 태그로 받으므로, 아직 태그가 없는 판은 엔진도 작업 트리로 지정한다.

```bash
DOC_GUARD_ENGINE="$PWD" claude --plugin-dir "$PWD/plugins/harness"
```

## 플러그인이 담은 규칙 (Project Repository 용)

정본은 `plugins/harness/rules/` 다. 고칠 때 찾아가는 색인이고, 이 저장소의 작업 규칙이 아니다.

| 문서 | 내용 |
|---|---|
| `branching.md` | 브랜치 이름 형식, main 직접 커밋·푸시 금지 |
| `commit-and-pr.md` | 커밋·PR 형식, 푸시 전 fetch·rebase, `--force` 금지 |
| `issue-and-release.md` | 이슈 제목·본문·라벨, 이슈 크기, 릴리즈 버전과 노트, REQ·DEV 번호 표기 |
| `delegation.md` | 메인 세션과 서브에이전트 역할, 모델 고정, 자기 승인 금지 |
| `governance.md` | 리뷰·병합, 스킬을 거쳐야 하는 작업, 훅이 막았을 때 대응 |
| `sap-handoff.md` | 공식 ADT MCP 로 못 하는 SAP 일(IAM 앱·카탈로그 게시, 2702 전 전송요청 릴리스)을 사람에게 Eclipse 로 넘기는 때와 말 형식 |

## 플러그인이 담은 스킬 (Project Repository 용)

| 스킬 | 언제 |
|---|---|
| `/harness:start` | 새 작업 시작 — 이슈와 브랜치 |
| `/harness:deliver` | 작업 마무리 — 커밋, 동기화, 푸시, PR |
| `/harness:wrapup` | 못 끝낸 작업을 이슈로 |
| `/harness:handoff` | 하던 일을 새 세션이 이어 가게 인계 파일을 메모리에 저장 |
| `/harness:open` | 로컬 웹 콘솔 열기 — 세션 상태 보기, 승인·질문에 답하기, 새 작업 시작(콘솔 훅이 함께 걸린다. 상태 수집은 async, 승인·질문·Stop 은 동기) |
| `/harness:scaffold` | Project Repository 표준 구조 만들기 |
| `/harness:srs` | SRS(요구사항정의서) 만들기·고치기 |
| `/harness:spec` | SRS 요구사항으로 개발 Spec 만들기·고치기 |
| `/harness:manual` | 사용자 매뉴얼 작업본 쓰기·고치기, 화면 자동 캡처, 고객 양식 pptx 산출 |
| `/harness:cts` | CTS 관리대장 작업본에 요청 건·Error 내역 더하기, 트랜스포트(읽기 전용)에서 요청 표 채우기, 고객 양식 xlsx 산출 |
| `/harness:role` | User Role Mapping 작업본에 Role·메뉴 배정 쓰기, Spec 카탈로그 대조, 고객 양식 xlsx 산출(사람 행은 비움) |
| `/harness:unittest` | 단위테스트 List 작업본(LoB 별 Test Case·단계) 쓰기, SAP Best Practices 공식 테스트 스크립트로 초안, 고객 양식 xlsx 산출(사람 칸은 비움) |
| `/harness:sync` | GitHub 의 최신 상태를 지금 로컬 브랜치로 당겨받기 |
| `/harness:prs` | 내 열린 PR 의 상태와 병합 순서 확인(세션 시작에도 알린다) |
| `/harness:approvals` | 내 승인을 기다리는 PR 보기(승인은 GitHub 에서 사람이) |
| `/harness:update` | 플러그인 갱신 + 현재 폴더 판 확인(사용자가 직접 부를 때만) |
| `/harness:version` | 설치된 플러그인의 이 폴더 판과 받아 둔 최신 판을 표로 보기(읽기만) |
| `/harness:atc` | SAP ATC 지적 실행·분류·처리(`env/adt-tiers.yaml` 이 있는 Project Repository 에서) |
| `/harness:adt-connect` | VS Code ADT 확장 안의 SAP 공식 ADT MCP(`adt-vscode`)에 이 PC 를 잇기·되돌리기(세션 시작 때 연결 확인 훅이 함께 걸린다) |

`/intake` 는 필요해지면 `jaeheeMin/public-cloud` 에서 가져온다. 이 저장소 자체의 릴리즈는 `.claude/skills/release/` 의
`/release` 로 한다(플러그인 배포물 아님).
