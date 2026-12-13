# #1126 Role 산출이 Spec 대조에서 카탈로그를 놓치고 사람 정보를 막지 않던 것

2026-12-13. 근거: 12/13 산출물 기능 점검(public-cloud 복사본 role-ut 에서 스킬 절차대로 산출).

## 고친 것

- `checker/role_check.py`
  - `## Launchpad 노출` 안에서 카탈로그 열이 있는 표를 모두 읽는다(전에는 첫 표만 보고 돌아갔다).
  - 빈 줄로 끊겨 머리글·구분선 없이 이어진 `|` 줄(DEV-012 의 둘째 묶음)은 앞 표와 열 수가 같으면 그 표의 뒷부분으로 읽는다.
    다르면 검사 불능.
  - 절이 없는 Spec 에 `_BC_` 가 든 이름(`--catalog-hint`)이 있으면 skipped 가 아니라 unchecked(검사 불능).
  - 대조 본체를 `compare()` 로 떼어 산출이 같이 쓴다.
- 양식 지도 표 키 두 개(규칙은 데이터 — 지도에 적고 엔진은 읽기만 한다)
  - `행_금지: <사유>` — 작업본 그 표에 값 있는 행이 있으면 form_columns(저장·PR)가 위반, export 가 거부(종료코드 1).
    판정 함수 `export.forbidden_rows` 를 둘이 같이 쓴다. 표 밖 글 줄도 센다.
  - `Spec_대조: {열, 폴더}` — export 가 그 표의 카탈로그를 Spec 과 대조해 `catalog-missing`·`catalog-unchecked` 경고(종료코드 3).
    배정하지 않기로 한 카탈로그가 있을 수 있어(스킬 규칙) 거부가 아니라 경고로 했다. 검사 불능은 경고로 통과가 아님을 표시한다.
  - 두 키의 모양 오류는 지도 오류(`blank_template.map_problems` → `export.table_key_problems`).
- 스킬 `role/SKILL.md`, `spec/form-map.md`, 길잡이 role 탭을 함께 고쳤다.

## 사람 행을 어디서 막나

rules/role.yaml 파라미터와 양식 지도 키 중 지도를 골랐다. 산출(export)은 rules 를 읽지 않고 지도만 읽으므로, 지도에 두면 doc-guard 와
산출이 같은 데이터·같은 함수로 막는다. 양식 지도는 Project Repository 에만 있으므로 public-cloud 의
`templates/forms/사용자권한관리.yaml` 에 키를 더해야 실제로 막힌다(후속).

## 확인

- role-ut 복사본: DEV-012 → `ZPP_BC_PRODMASTER` 3줄 missing, DEV-005 → unchecked(`ZMJH_BC_GLATTR`). public-cloud 실제 Spec 으로도 같은
  결과이고 다른 Spec 에 새 unchecked 는 없다.
- 복사본 지도에 두 키를 더하고 작업본에 `#### 사용자` 사람 행(A1001·홍길동)을 넣으면 doc-guard 위반, export rejected(xlsx 안 만듦),
  경고에 catalog-missing.
- 시험: `checker/tests/test_role_mapping.py` 에 12건.

## 남은 것

- public-cloud 지도에 `행_금지`(ID-Role Mapping · 사용자)와 `Spec_대조`(Role to Area Menu · 메뉴 배정)를 더한다.
- DEV-005 는 `## Launchpad 노출` 절로 옮겨야 대조된다(public-cloud 쪽 Spec 수정).
