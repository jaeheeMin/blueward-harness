# #1160 공식 ADT MCP 의 CDS·BDEF 파일 이름(.acds·.abdl)

## 실측(2026-12-23, 080 RAP 시험 rap-test 세션 보고)
080 공식 MCP 의 메인 파일: DDLS `.ddls.acds`, DDLX `.ddlx.acds`, SRVD `.srvd.acds`, BDEF `.bdef.abdl`, TABL `.tabl.ddic`(#1158).
RAP 8개 객체를 objectName+objectType 으로 만들고 고쳐 통과했다. affFileName 으로는 시도하지 않았다.

## 문제
- `aff.code_extensions` 에 `.acds`·`.abdl` 이 없어 affFileName 으로 쓰면 언어를 몰라 거절된다.
- 저장소 `src/` 는 abapGit 이름(`.ddls.asddls` 등)이라 AFF 이름으로 받은 쓰기는 src 대조가 빗나간다(SAP 읽기로 넘어간다).
- #1158 이 `main_file_by_type` TABL 을 `tabl.ddic` 로 적어 objectName+TABL 쓰기도 src 의 `.tabl.astabldt` 를 못 찾았다.

## 고침
- `.acds` 는 cds, `.abdl` 은 bdef 언어(엔진 `code_checks.yaml`, 훅 code_extensions·pre_write_guard, PR·main 검사 경로).
- `main_file_by_type` TABL → `tabl.astabldt`.
- `aff.src_name_by_aff_suffix` 표(AFF → abapGit)를 더해 `_local_source` 가 두 이름을 다 찾는다.
- DCLS 의 AFF 이름은 080 에서 보지 못해 넣지 않았다.

## 시험
`test_official_adt_mcp.py`: 테이블(affFileName·TABL·TABL/DT), DDLS `.acds`, BDEF `.abdl` 이 src/ abapGit 파일과 대조해 통과·CR-001 거절.
