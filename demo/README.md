# 시연용 데모 프로젝트

12월 2일 사내 발표에서 harness 플러그인을 시연할 때 쓰는 가상 고객사 두 곳의 Project Repository 원본이다.
시연 계획 전체(분 단위 진행표, 장면별 확인 상태, 직접 테스트하는 방법)는 [`plan/demo-plan.html`](plan/demo-plan.html) 에 있다.
이 파일은 Artifact 로 올린 페이지의 본문이라 문서 머리(`<!doctype>` 등)가 없다.

| 이름 | 고객사 | 진행 단계 | 시연에서 보여 주는 것 |
|---|---|---|---|
| `basak` | 바삭제과(과자 제조) | 요구사항 정리에서 개발로 넘어가는 시점 | 무대에서 맡기는 SRS 작업, 문서 거절, 코드 거절 |
| `teunteun` | 튼튼상사(생활용품 도매) | 테스트와 운영 이관 준비 | 홈 화면과 산출물 화면에서 진행 중인 다른 프로젝트 |

회사 이름, 사람 이름, 거래처, 자재 코드는 모두 지어낸 값이다.

## 만들기

```bash
demo/build.sh            # 두 곳 모두. 기본 위치는 ~/harness-demo/<이름>
demo/build.sh basak      # 하나만
demo/build.sh all --dest /tmp/demo
```

스크립트는 저장소 밖에 프로젝트마다 별도 git 저장소를 만든다. 실제 scaffold 스크립트로 표준 구조를 만든 뒤
`projects/<이름>/` 의 원본을 덮고, 바삭제과의 현행 엑셀을 생성하고, 첫 커밋을 남긴다. 이미 있는 폴더는 덮어쓰지 않는다.

이 저장소 안에 바로 만들지 않는 이유는 두 가지다.

- 하위 폴더에서 띄운 Claude 세션은 이 저장소의 `CLAUDE.md`("harness 플러그인을 적용하지 않는다")를 함께 읽는다
- git 루트가 이 저장소로 잡혀 start·deliver 스킬이 플러그인 저장소에 이슈와 브랜치를 만든다

## 고객 양식

고객 양식 사본(Backlog, 개발사양서, CTS 관리대장, 단위테스트, 권한)은 이 저장소에 커밋하지 않는다. 이 저장소는 공개
저장소다. 양식을 쓸 때는 `DEMO_FORMS_DIR=<양식 폴더> demo/build.sh` 로 넘기면 `<양식 폴더>/<이름>/` 의 파일이
그 프로젝트의 `templates/forms/` 로 복사된다. `demo/.gitignore` 가 `forms/` 와 xlsx·pptx 를 막는다.

## 세션 띄우기

```bash
cd ~/harness-demo/basak
DOC_GUARD_ENGINE=~/git-repo/blueward-harness claude --plugin-dir ~/git-repo/blueward-harness/plugins/harness
```

작업 트리의 플러그인과 엔진을 그대로 쓴다. 저장소 설정에 있는 마켓플레이스 플러그인 설치 안내는 건너뛴다.
리허설과 본 시연은 개인 설정이 섞이지 않도록 `CLAUDE_CONFIG_DIR` 로 시연용 설정 폴더를 따로 쓴다.
테스트할 문장과 기대 결과는 시연 계획의 "바삭제과 데모로 직접 해 보기" 절에 있다.

## 폴더

| 경로 | 내용 |
|---|---|
| `projects/basak/자료/` | Fit-to-Standard 회의록 셋, 거래명세서 요청 메일 |
| `projects/basak/src/` | 유통기한 임박 재고 CDS 뷰와 승인 판정 클래스(코드 규칙 위반 0건) |
| `projects/basak/.mcp.json`, `env/adt-tiers.yaml` | 가짜 ADT MCP 서버 두 개(개발 080 쓰기 허용, 운영 100 쓰기 금지) |
| `projects/teunteun/` | 튼튼상사 입력 자료, 트랜스포트 조회 결과 흉내 파일, 예제 코드 |
| `tools/make_basak_xlsx.py` | 바삭제과 현행 유통기한 임박 재고 엑셀 생성 |
| `tools/fake_adt_mcp.py` | 운영 테넌트 쓰기 차단 장면을 녹화하려고 만든 가짜 ADT MCP 서버. SAP 에 연결하지 않는다 |
| `plan/demo-plan.html` | 시연 계획 |
