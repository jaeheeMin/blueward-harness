# #1123 고객이 산출물 엑셀에 채운 칸을 작업본으로 되가져오기

2026-12-14. 근거: 12/13 산출물 기능 점검 「산출물 기능 → 부족한 점 점검」. 산출은 작업본(md) → xlsx 한 방향이라 고객이 채운 칸이
다음 버전에서 빈칸으로 덮였다.

## 정한 것

- **값은 작업본에 넣는다(안 A).** 산출 때 이전 버전에서 붙여 넣는 안(B)은 `checker.export_drift`(#1125)의 "작업본으로 다시 만들면 같은 xlsx"
  를 깨뜨린다. 작업본에 넣으면 다시 산출해도 같은 칸이 나오고 대조도 같다고 본다.
- **어느 칸을 가져오는지는 지도 데이터다.** 표 키 `되가져오기: {키: [...], 열: [...]}`. `비우기` 는 "고객 칸" 과 "견본 글자 지우기" 가
  섞여 있어(예 단위테스트 `S1` 은 견본 안내 문구) 그것으로 가르지 않았다. 고객 칸은 표 `열` 로 올리고 `비우기` 에서 뺀다(겹치면 지도 오류).
- **범위**: 단위테스트 List, CTS 관리대장(CBO·Configuration), 사용자권한관리(Role). SRS·매뉴얼은 범위 밖.
- **단위테스트 담당자 이름은 작업본에 둔다(사용자 결정 2026-12-14).** 처음 안은 단위테스트 스킬의 "사람 정보는 이 저장소에 두지 않는다" 를 지켜
  이름 칸(KU·컨설턴트·연계 담당자·Test 담당자(PI)·Document Control 작성자·결재)을 가져오지 않았다. 사용자가 이 칸을 작업본에 두기로 정해
  스킬 문장을 바꾸고(팀원이 알려 주면 적고, 고객이 채운 값은 되가져온다) 지도 patch 에서 이 열을 `비우기` → `열`·`되가져오기` 로 옮겼다.
  - 전: "**사람 정보는 이 저장소에 두지 않는다.** … 사람 이름 칸이라 작업본에 두지 않고 비워 산출한다. 사용자가 이름을 알려 줘도 작업본에 적지 않는다."
  - 후: "**담당자 이름은 작업본에 적는다.** … 팀원이 이름을 알려 주면 작업본의 그 열에 적고, 고객이 엑셀에 채워 돌려줬으면 아래 "고객이 채운 칸 가져오기" 로 가져온다."
- **Role 은 그대로.** 사번·이름·이메일·SAP ID 는 작업본에 두지 않는다(#1126 `행_금지`). 그 칸의 고객 값은 값 없이 행 수만 `not_carried` 로 알리고
  새 버전에서 빈칸이 된다.
- CTS 의 `처리자` 는 넣었다. CTS 작업본은 이미 `요청자` 이름을 적고 있고 CTS 스킬에 사람 정보 금지 규칙이 없다.

## 고친 것

- `checker/import_xlsx.py`(새) — `--workbook --form --from --root [--check]`. 읽기는 openpyxl 읽기 전용.
  - 키로 엑셀 행과 작업본 행을 맞춘다(반복 견본 시트는 작업본 소절 ID = 엑셀 시트 이름). 날짜는 `YYYY-MM-DD`, 정수 실수는 소수점 없이,
    시각은 `HH:MM`, 줄바꿈은 `<br>`, `|` 는 `\|`.
  - 작업본 표에 고객 열이 없으면 표 끝에 더한다. 고친 줄만 다시 쓰고 나머지 줄은 글자 그대로 둔다(빈 칸만 덧붙인다).
  - 버리지 않고 알리는 것: `unmatched`(키가 작업본에 없음·빔·중복, 수식 칸, 작업본에 없는 반복 시트), `kept`(엑셀이 빈 칸 → 작업본 값 유지),
    `not_carried`(`비우기`·`행_금지` 칸의 고객 값, 수만), `unchecked`(작업본에 키 열 없음, 이전 버전에 시트 없음, 지도에 `되가져오기` 없음).
  - 종료코드 0 ok / 3 warning / 2 error(못 읽음, 아무것도 쓰지 않음).
- `checker/export.py` `table_key_problems` 가 `import_xlsx.map_problems` 로 `되가져오기` 모양을 검사한다(키·열이 표 `열` 에 있는지, 겹침,
  `행_금지`·`여러_줄: 행` 표 금지).
- `plugins/harness/hooks/run_engine.py` MODULES 에 `import_xlsx`. 웹 콘솔 safe 목록(`safe_tools.json`)에는 넣지 않았다 — 작업본을 쓰는 모듈이라
  `--check` 만 따로 허용할 방법이 지금 목록 형식에 없다. 콘솔에서 부르면 사람에게 묻는다(시험 `test_web_console_risk` 에 not-safe 로 추가).
- 스킬: `unittest`·`cts` 에 「고객이 채운 칸 가져오기」, `role` 에 「고객이 채운 칸 확인」(사람 행·App List 는 가져오지 않음, 비게 될 수만 알림).
  각 「버전 올리기」 0단계에서 부른다. `spec/form-map.md` 에 `되가져오기` 형식. 길잡이 cts·role·unittest 탭.

## 시험

- `checker/tests/test_import_xlsx.py` 29개: v0.1 → 채움 → 가져오기 → v0.2 에 남음 + `export_drift.compare` same, `비우기` 에서 `되가져오기` 로 옮긴 담당자 칸, `--check` 는 안 씀,
  다시 돌리면 바뀔 값 없음, unmatched(키 없음·빔·작업본에 없는 반복 시트), kept, 수식, not_carried(사람 정보가 결과 JSON 에 없음),
  지도에 키 없음, 엑셀 못 읽음, 키 열 없음, 지도 오류 5종·`행_금지`·`비우기` 겹침, 값 모양 9종, `\|` 칸과 고치지 않은 줄 보존.
- 전체 `uv run pytest -q -n 8` 결과는 PR 본문에 적는다.

## 실사용 시험 (public-cloud 복사본)

복사본: `git clone /Users/minjaehui/Documents/public-cloud …/scratchpad/i1123/pc`, 지도 변경(아래 patch)을 적용. 작업본은 12/13 점검 복사본
(`prodcheck/role-ut`, `prodcheck/manual-cts`)의 Production.md·Role md·CTS Configuration md, CBO 는 스킬 형식으로 새로 썼다(`\|` 칸 포함).
엔진은 이 브랜치 작업 트리(`DOC_GUARD_ENGINE=<worktree>`, uv 캐시가 옛 빌드를 쓰지 않게 `UV_NO_CACHE=1`). 스크립트는 `scratchpad/i1123/realtest.sh`.

명령(스킬 절차 그대로):

```bash
uv run --no-project python "<plugin>/hooks/run_engine.py" export --spec "<작업본>" --form "<양식>" --root "<복사본>"           # v0.1
python fill.py                                                                                                              # 고객처럼 openpyxl 로 칸 채움(사본 _고객회신.xlsx)
uv run --no-project python "<plugin>/hooks/run_engine.py" import_xlsx --workbook "<작업본>" --form "<양식>" --from "<고객회신.xlsx>" --root "<복사본>" --check
uv run --no-project python "<plugin>/hooks/run_engine.py" import_xlsx --workbook "<작업본>" --form "<양식>" --from "<고객회신.xlsx>" --root "<복사본>"
# 버전: 0.1 → 0.2 (단위테스트는 개정 이력 한 줄)
uv run --no-project python "<plugin>/hooks/run_engine.py" export --spec "<작업본>" --form "<양식>" --root "<복사본>"           # v0.2
python verify.py                                                                                                            # v0.2 칸 확인
python -m checker.export_drift compare --root "<복사본>" "<v0.2 xlsx>"
python -m checker.cli --auto "<작업본>"                                                                                      # 저장 규칙
```

결과:

| 양식 | 가져온 칸 | 알린 것 | v0.2 칸 확인 | export_drift v0.2 | 작업본 규칙 |
|---|---|---|---|---|---|
| 단위테스트 List | 19(개정 이력 2: 작성자·결재 / List 8: KU·컨설턴트·연계 담당자, 예정일·완료일 날짜, 상태, 비고 / TC 9: Test 담당자·컨설턴트·Test 결과·이슈·처리방안·Status) | 없음 | 22칸 OK(담당자 이름 7칸 포함) | same | pass |
| CTS Configuration | 6(처리일자 날짜, 처리시간 `14:30`, 처리자, 처리결과, 승인) | unmatched 1(작업본에 없는 Request NO `Z5UK900999`) | 8칸 OK(맞추지 못한 행은 v0.2 에 없음) | same | pass |
| CTS CBO | 6 | 없음 | 6칸 OK | same | pass |
| 사용자권한관리 | 0 | not_carried 2(ID-Role Mapping 사람 1행, App List Selected 1칸), unchecked 1(지도에 `되가져오기` 없음 — Role 은 정상) | 사람 칸·Selected 빈칸 4칸 OK | same | pass |

- 담당자 이름 결정 뒤 다시 돌렸다(위 표). 시험 스크립트가 v0.2 개정 이력 줄을 3칸으로 더해 산출이 "셀 수(3)가 머리글(5)과 다르다" 로
  거부한 일이 한 번 있었다 — 되가져오기로 개정 이력에 작성자·결재 열이 더해졌기 때문이다. 스크립트를 머리글 칸 수에 맞춰 고쳐 다시 돌렸다.
  팀원도 판을 올릴 때 그 표의 칸 수대로 줄을 더한다(틀리면 산출이 거부해서 알 수 있다).
- 처음 돌렸을 때 CTS Configuration 작업본의 `\|` 칸이 풀려 표가 깨졌다(표 전체를 다시 쓰면서). 고친 줄만 다시 쓰고 날 글자를 그대로 두게
  고친 뒤 처음부터 다시 돌린 결과가 위 표다. 같은 경우를 단위 시험에 넣었다.
- v0.2 CTS 산출의 `date-text`(cause: template) 경고: 템플릿의 `처리시간` 칸에 날짜 서식이 걸려 있어 `14:30` 이 글자로 들어갔다는 기존 양식 문제
  경고다. 되가져오기 때문이 아니다. 고객이 엑셀 시각으로 넣은 값은 v0.2 에서 글자 `14:30` 이 된다(엑셀 시각 값이 아님).
- 확인 못 함: 엑셀(Office)로 직접 열어 채운 파일. 시험의 "고객 입력" 은 openpyxl 로 쓴 것이다. Excel 이 저장할 때 바뀌는 모양(공유 문자열,
  날짜 서식 번호 등)은 openpyxl 읽기가 흡수할 것으로 보지만 실제 Excel 저장본으로 시험하지 않았다. Windows 에서도 돌려 보지 않았다.

## public-cloud 후속(릴리즈 뒤)

`scratchpad/i1123/public-cloud.patch`(지도만, 작업본은 고칠 필요 없음 — 가져올 때 열을 더한다):

- `단위테스트 List.yaml` — Document Control 개정 이력 `열` 에 작성자 D·결재(승인) E, `되가져오기: {키: [Version], 열: [작성자, 결재(승인)]}`, `비우기` 없앰.
  List 표 `열` 에 KU O·컨설턴트 P·연계 담당자 R·예정일 S·완료일 T·상태 U·비고 V, `되가져오기: {키: [Test Case ID], 열: [그 7개]}`, `비우기` → `[S1]`(견본 안내 문구).
  TC.견본 표 `열` 에 Test 담당자 H·컨설턴트 I·Test 결과 K·이슈 L·처리방안 M·Status N, `되가져오기: {키: [순서], 열: [그 6개]}`, `비우기` 없앰.
  주석의 "사람이 채우는 칸이라 비워 둔다" 를 담당자 이름 칸/고객 칸으로 나눠 고침.
- `CTS_관리대장_CBO.yaml`·`CTS_관리대장_Configuration.yaml` — 요청 표에 `되가져오기: {키: [Request NO], 열: [처리일자, 처리시간, 처리자, 처리결과, 승인]}`.
- `사용자권한관리.yaml` — ID-Role Mapping 사용자 표에 `행_금지`(#1126 가드를 지도에 켬).

## 남은 것 / 결정 필요

- Role 사람 행은 작업본에 둘 수 없어(#1126) 새 버전에서 빈칸이 된다. 몇 행이 비는지 알리고 고객에게 옮겨 적어 달라고 전한다(사용자 결정: 그대로).
- Role 의 `App List` Selected(5,270행 참조 목록의 선택 칸)는 작업본 표가 아니라 가져오지 않는다. 표로 만들려면 지도·산출 구조를 바꿔야 한다.
- CTS `Error 내역` 표는 `되가져오기` 를 두지 않았다. `조치사항` 을 누가 채우는지 근거가 없고 같은 Request NO 에 여러 Error 가 있을 수 있어 키를 정해야 한다.
