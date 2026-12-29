# #1088 12월 2일 시연용 데모 프로젝트(demo/)

## 무엇을 했나

- `demo/` 에 가상 고객사 두 곳(바삭제과, 튼튼상사)의 Project Repository 원본, 만들기 스크립트(`demo/build.sh`), 시연 계획 페이지를 두었다.
- 만들기 스크립트는 실제 `scaffold.py` 로 표준 구조를 만든 뒤 원본을 덮고 첫 커밋을 남긴다. 위치는 저장소 밖 `~/harness-demo/<이름>` 이다.
- 가짜 ADT MCP 서버(`demo/tools/fake_adt_mcp.py`)와 `env/adt-tiers.yaml` 로 운영 테넌트 쓰기 차단 장면을 SAP 없이 녹화할 수 있게 했다.

## 저장소 밖에 만드는 이유

- 하위 폴더에서 띄운 세션은 이 저장소의 CLAUDE.md("harness 플러그인을 적용하지 않는다")를 함께 읽는다.
- git 루트가 이 저장소로 잡혀 start·deliver 스킬이 플러그인 저장소에 이슈와 브랜치를 만든다.

## 확인한 것(2026-11-29)

- 바삭제과 저장소에서 작업 트리 플러그인을 실은 실제 Claude 세션(`claude -p --plugin-dir`)으로 ABAP 저장을 시켰더니 CR-002, CR-003 으로 거절됐다.
- 완료 조건 절을 뺀 Spec 을 `pre_write_guard.py` 에 넣으면 거절된다.
- `mcp__adt-prd-100__setObjectSource` 호출을 `mcp_source_guard.py` 에 넣으면 `writes_allowed: false` 로 거절되고, `adt-dev-080` 은 통과한다.
- 예제 ABAP 세 파일은 `checker.code_rules` 에서 위반 0건이다.
- `demo/build.sh all --dest <임시>` 로 두 저장소가 만들어지고 첫 커밋이 남는다.

## 남은 것

- 고객 양식 사본(사용자 제공 대기). 공개 저장소라 커밋하지 않고 `DEMO_FORMS_DIR` 로 넘긴다.
- 시연용 GitHub 비공개 저장소 push: `gh` 토큰에 `workflow` 범위가 없어 `.github/workflows/` 가 든 첫 push 가 거절됐다.
- SRS, Spec, CTS, 단위테스트, 권한 산출물은 원격과 양식이 생긴 뒤 실제 스킬로 만든다.
- 콘솔 새 작업과 SRS 스킬은 GitHub 원격 없이는 진행되지 않는다(start 스킬 "원격이 없을 때").

## 고객사 이름 바꿈 (2026-11-30)

- 사용자 지시: 데모 고객사는 실제로 있을 법한 이름이어야 한다. 바삭제과 → 해든제과(`haeden`), 튼튼상사 → 다온유통(`daon`).
  폴더·스크립트 인자·엑셀 생성 스크립트 이름·메일 도메인(`*.example`)까지 같이 바꿨다. 업종과 자료 내용(유통기한 할인 승인,
  대형마트 거래명세서, 여신 한도)은 도메인에 맞아 그대로다.
- 구매 담당 참석자 이름이 현직 정치인과 같아(오세훈) 오승민으로 바꿨다.
- 시연용 비공개 저장소: `jaeheeMin/harness-demo-haeden`, `jaeheeMin/harness-demo-daon`.
