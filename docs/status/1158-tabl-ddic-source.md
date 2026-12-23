# #1158 공식 ADT MCP 로 DB 테이블 소스(.tabl.ddic)를 고치면 언어를 몰라 거절됨

## 실측(2026-12-23, 080 RAP 시험 — public-cloud rap-test 세션)
- `abap_object_create` 로 TABL `ZCMA9990_RAPTEST`(client 키만)를 만들고 활성화한 뒤, `abap_object_edit_file` 로 필드를 더하려 하자
  objectName+objectType 으로도 affFileName(`zcma9990_raptest.tabl.ddic`)으로도 「objectIdentifier 로 어떤 언어의 파일인지 판별할 수 없어」 로 거절됐다.
- 080 의 테이블 AFF 파일: `<이름>.tabl.ddic`(메인 소스), `.tabl.json`, `.tabl.settings.json`.

## 원인
`mcp_object_source_map.json` 의 `aff.code_extensions` 에 abapGit 확장자 `.astabldt` 만 있고 `.ddic` 이 없었다. `main_file_by_type` 에도 TABL 이 없었다.

## 고침
- `mcp_object_source_map.json`: `code_extensions` 에 `.ddic`, `main_file_by_type` 에 `TABL: tabl.ddic`.
- `checker/code_checks.yaml`: cds 언어 suffixes 에 `.ddic`(테이블 DDL 은 CDS 와 같은 주석·문자열 문법).
- `pre_write_guard.py` CODE_SUFFIXES 에 `.ddic`(사본 목록을 엔진과 맞춤).
- 구조(TABL/DS)는 같은 TABL 종류라 함께 풀린다. DTEL·DOMA 는 AFF 에서 `.json` 이라 코드 검사 대상이 아니다.

## 시험
- `test_official_adt_mcp.py`: affFileName·objectName+TABL·TABL/DT 세 모양으로 깨끗한 필드 추가는 통과, 한글 필드 이름은 CR-001 거절.
- 로컬에서 `uvx --from <작업 트리>` 는 pyproject.toml 이 안 바뀌면 예전에 빌드한 엔진을 다시 쓴다(`--refresh` 로도 안 바뀜). 엔진 데이터를
  고친 뒤 훅 시험이 이상하면 `touch pyproject.toml` 로 다시 빌드하게 한다.
