# #1110 공식 ADT MCP: 새 오브젝트 편집 검사, 활성화·가드 안내

## 발견 (2026-12-13 080 시험, public-cloud, v0.12.0)

- `abap_object_create` 로 ZCL_MJH_ADT_SMOKE 를 만든 뒤 `abap_object_edit_file` → 「src/ 아래에 zcl_mjh_adt_smoke.clas.abap 가 없다」 로 늘 검사 불능(ask). 비대화 세션(`claude -p`)에서는 ask 가 곧 거절이라 끝까지 못 갔다.
- 생성 뒤 안내가 공식 MCP 에 없는 `inactiveObjects`·`activateObjects`·`activateByName`·`deleteObject` 를 가리켰다.
- Z5U_100 쓰기 거절 문구가 예전 서버 이름(`abap-adt-z5u`, `abap-adt-z5u-dev`)으로 안내했다.

## 바꾼 것

- `adt_vscode.call_tool()`: 도구 하나를 부르는 공용 함수(연결 확인 `probe()` 도 이것을 쓴다). `registered_entry()` 를 연결 확인 훅에서 옮겼다.
- `mcp_source_guard`: src/ 에 사본이 없으면(파일 없음·src/ 폴더 없음) 이 폴더에 등록된 adt-vscode 에서 같은 destination·objectIdentifier 로 `abap_object_read_file`(기본 작업 영역 판)을 불러 바꾸기를 적용해 검사한다. 연결 0.5초·응답 8초. 못 읽으면 사유를 붙여 예전처럼 되묻는다. 사본이 여럿이거나 읽기 오류면 SAP 를 읽지 않는다. `HARNESS_NO_ADT_REMOTE_READ=1` 로 끈다.
- `adt_activation.next_fix()`: 남은 오브젝트가 adt-vscode 것이면 공식 도구만, 예전 서버 것이면 예전 도구만, 섞이면 둘 다 안내한다.
- `adt_tiers`: destination 판정 거절 문구는 서버 항목 이름 대신 destination(Z5U_080(080 development))으로 말한다.

## 실측 (2026-12-13 080, 재로그온 뒤)

- `abap_object_read_file` 결과는 소스 그대로가 아니라 `{"content", "lineRange", "totalLines", "truncated"}` JSON 글자였다. 이 모양을 풀고, `truncated` 면 `offset` 으로 이어 받는다(최대 20번). 모양이 다르면 되묻는다.
- public-cloud 에서 고친 훅을 ZCL_MJH_ADT_SMOKE 에 돌림: 메서드 선언 넣기는 묻지 않고 통과, `DATA 주문번호` 는 SAP 전체 소스 기준 7번째 줄 CR-001 로 거절.
