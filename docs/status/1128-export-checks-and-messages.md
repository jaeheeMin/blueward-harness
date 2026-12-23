# #1128 산출물 검사 시점과 안내문 바로잡기

2026-12-13. 근거는 12/13 산출물 기능 점검(public-cloud 복사본에서 스킬 절차대로 실제 산출).

## 바꾼 것

| 사례 | 고친 곳 | 동작 |
|---|---|---|
| SRS 드롭다운 값이 산출 때에야 경고 | `checker/pairing.py` `_dropdown_findings` | 번호 짝(PR)이 SRS 원본 지도(`원본: SRS`)마다 `export.list_values` 로 템플릿 드롭다운 허용 값을 읽어 SRS 요구사항 표 값과 대조한다. 밖이면 경고 `srs_dropdown`(위반 아님, 산출도 경고만 하므로). 허용 값을 못 읽으면 `srs_dropdown_unchecked`(통과 아님). `enforced: false`·빈 목록 열은 산출처럼 건너뛴다 |
| `--check` + 저장소 밖 `--out` 이 ValueError | `checker/export.py` run | 미리보기면 `files` 에 그 경로를 그대로 싣는다 |
| date-text 안내가 글 칸에도 「YYYY-MM-DD 로 고친다」 | `checker/export.py` put·`_warning_note` | 칸 이름(표 열 머리 또는 칸 항목)이 날짜 자리(`일자·날짜·일시·기한·date·…일`)가 아니면 `cause: template` 으로 가르고 「양식 문제」 로 안내. 날짜 자리면 `cause: value` 로 예전 안내 |
| 「같은 이름은 덮지 않는다」 문구가 실제(replaced)와 다름 | `checker/export.py` 경고 산출 `next` | 다시 산출하면 이 브랜치 판은 같은 버전으로 덮어쓴다고 적는다(main 에 있는 판이면 버전을 올린다). 미리보기는 그 경로를 덮어쓴다 |
| Spec 미정·빈 사용 객체 표에 PR 경고 없음 | 새 `checker/spec_notes.py`, `scripts/check_changed.py`, `scripts/render_report.py` | PR 이 바꾼 Spec 의 `## 상세 설계` 미정 줄(제목 줄 제외) 수와 앞 5줄, `## 사용 객체` 표가 자리표시 줄뿐인지 알린다. 경고만, 스위치 없음 |
| 개발 ID 중복·`DEV-` 번호 | 같은 `spec_notes.py` | `## 양식 항목` 의 `| 개발 ID | 값 |` 이 `DEV-` 로 시작하면 `dev_id_dev_number`, 다른 Spec 과 같으면(바뀐 Spec 이 낀 경우만) `dev_id_duplicate`. `rules/dev-spec.yaml` 파일명 패턴 `[A-Z]+-\d+` 가 `DEV-003` 도 받아 규칙으로는 못 잡는다 |
| 바뀐 파일 목록 일부가 실제 파일이 아니면 종료 0 | `scripts/check_changed.py` | 남은 파일은 검사하고 리포트에 `missing_paths`(cannot_check, 경로 목록)를 싣고 종료 2. 코멘트에 「바뀐 파일 목록 · 검사 불능」 절. `exit2_cause` 는 `config` |

## 실측

- 점검 복사본(srs-spec)의 SRS 를 `neg/badstatus` 것(REQ-026 Status `신규`)으로 바꾼 사본에서 `check_pairing` → `srs_dropdown` 1건만(다른 열 오탐 없음).
- 같은 복사본 Spec 에서 `spec_notes`: DEV-015 미정 5곳·빈 사용 객체 표, DEV-003 개발 ID `DEV-003`, DEV-010·DEV-023 개발 ID `SD-006-01` 중복.

## 남은 것

- 개발 ID 칸 이름은 `개발 ID` 로 고정이다(고객 양식 라벨). 다른 양식이 다른 이름을 쓰면 지도에서 읽게 바꿔야 한다.
- SRS 드롭다운 대조는 진행 원장(`audit/ledger/`)이 있고 `번호_짝` 스위치가 켜진 저장소의 PR 에서만 돈다. 저장 훅에는 넣지 않았다.
- date-text 의 날짜 자리 판정은 이름 어림이다. 이름이 날짜 같지 않은 날짜 열이면 「양식 문제」 로 안내된다.
