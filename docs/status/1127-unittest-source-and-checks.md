# #1127 단위테스트 공식 스크립트 받는 절차와 짝·값 검사 (2026-12-13)

## 무엇을 했나
12/13 산출물 기능 점검(public-cloud 복사본)에서 나온 단위테스트 List 의 빈틈을 막았다.

- `unittest/SKILL.md` 4단계 — 공식 테스트 스크립트를 스킬이 직접 받지 않는다. 점검에서 rapid.sap.com 은 연결 거부, SAP Signavio Process Navigator 는
  SAP 로그인 화면으로 넘어갔다. 사람이 로그인해 내려받아 `docs/unittest-scripts/<스코프 아이템 ID>/` 에 넣으면 스킬이 읽는다. 문서 주소는 적지 않았다(지어내지 않음).
  플러그인에 없는 `sap-docs` 스킬 언급은 지웠다(출처는 받은 파일과 help.sap.com 같은 SAP 공식 문서).
  폴더를 `docs/unittest/` 밖에 둔 까닭: 엔진 관할 glob 은 fnmatch 라 `docs/unittest/*.xlsx` 가 하위 폴더의 xlsx 스크립트까지 잡아 파일명 규칙에 걸린다.
- 새 모듈 `checker/list_match.py` — 지도 키 세 개를 산출(`checker.export`)에서 푼다.
  - 반복 시트 `목록_대조`(시트·표·ID_열·번호_열·모듈_열): 목록 행 ↔ 견본 소절 짝, 빈 ID·중복 ID, ID 와 `번호_열` 중 처음 비어 있지 않은 값, 소절 표의 모듈 열과
    ID 첫 토큰. 어긋나면 거부(1). 목록 표에 ID 열이 없으면 검사 불능(2).
  - 표 `근거_열`: 비었거나 `확인 필요` 가 남은 행은 `type: basis-missing` 경고(3).
  - 최상위 `드롭다운_위반: 거부`: `type: dropdown` 을 경고 대신 problems 로(거부 1). 키가 없으면 예전대로 경고.
  - 모양 검사는 `blank_template.map_problems` 에 붙여 산출·`form_columns` 규칙이 같이 본다.
- `spec/form-map.md` 에 "목록 대조" 절, 길잡이 단위테스트 탭(받는 절차·짝 검사), whats_new.

## 설계 결정
- 단위테스트 고유 글자(Task No·모듈)를 엔진에 박지 않고 지도 키로 두었다(규칙은 데이터). 기본은 꺼짐이라 다른 양식 동작은 그대로다.
- 짝이 틀리면 엔진은 어느 쪽이 맞는지 고르지 않고 사유만 낸다.

## 남은 일
- public-cloud 의 `templates/forms/단위테스트 List.yaml` 에 키를 더해야 검사가 걸린다(SKILL "규칙 설치" 의 지도 키 블록). 이 저장소에서는 public-cloud 를 고치지 않았다.
  점검 사본 지도에 키를 더해 틀린 작업본(`neg/p`)을 `--check` 하면 짝 2건·Task No·모듈 거부와 근거 경고 6건, `예` 는 dropdown 거부로 나왔다.
- 병합 뒤 길잡이 아티팩트 재게시.

## 시험
- `checker/tests/test_unittest_skill.py`: 목록 대조·드롭다운 거부·근거 경고·지도 모양 오류 시험을 더했다.
