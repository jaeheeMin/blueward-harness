# #1116 공식 ADT MCP 가 주 경로인데 atc·spec 스킬과 researcher 가 예전 도구 기준으로 적힌 곳

## 고친 것
- `skills/atc/SKILL.md` 6단계: 공식 순서 `abap_object_edit_file`(저장, 비활성) → `abap_object_check`(저장된 소스만 검사) →
  `abap_object_activate` 를 먼저 적고, `lock`/`setObjectSource`/`unLock`/`syntaxCheckCode` 는 "커뮤니티 MCP 예비 기간에만" 으로 남겼다.
  고치기 전 소스 보관·되돌리기, 가드 거절 시 우회 금지, 같은 variant 재실행·전후 표는 그대로. 도구 대응표의 소스 쓰기·문법 확인 줄도 같은 순서로 맞췄다.
- `agents/researcher.md`: 쓰지 않는 도구에 `env/adt-tiers.yaml` `write_tools` 의 `abap_` 항목 8개를 더했다(예전 이름은 그대로).
- `skills/spec/SKILL.md`·길잡이 개발 탭: UIAD 를 공식 경로에서는 사람이 Eclipse ADT 에서 만들고 Claude 는 값을 정리해
  `sap-handoff.md` 형식으로 맡긴다. `setObjectSource` 는 예비 기간에만.

## UIAD 판단 근거(SAP 호출 없이 문서 사본으로만)
- VS Code ADT 문서 "Supported Object Types" 는 `Launchpad App Descriptor Items` / `UIAD` 를 지원 오브젝트로 적는다
  (S/4HANA 2025 FPS00 부터). "Creating Launchpad App Descriptor Items" 는 VS Code 생성 마법사 절차다.
- "Model Context Protocol Tools" 는 `abap_object_create` 가 만들 수 있는 종류를 `abap_repository_list_creatable_types`
  ("based on the system version") 로 알려 준다고만 하고 UIAD 를 따로 적지 않는다. 080 에서 이 목록에 UIAD 가 있는지는 확인하지 않았다.
- 그래서 "확인되지 않음" 으로 보고 사람에게 넘기는 쪽으로 적었다. 080 에서 `abap_repository_list_creatable_types` 에 UIAD 가 있고
  `abap_object_edit_file` 로 JSON 을 쓸 수 있음이 확인되면 spec 문장을 그 도구로 바꾼다.

## 확인 못 한 것
- 새 세션에서 ATC 지적을 실제로 고치게 해 공식 순서를 따르는지(080 필요).
- researcher 가 공식 쓰기 도구를 부르지 않는지 실제 세션 확인.

## UIAD 문장 고침 (12/13 저녁)
처음 문장("UIAD 는 사람이 Eclipse 에서 만든다")은 틀렸다. SAP 문서("SAP Fiori Applications in the ABAP Environment")와 080 기록(DEV-007·009 의 `_UI5R`)대로 UIAD 는 UI5 배포 때 manifest.json inbound 로 자동 생성되고 읽기 전용이다. spec 은 표 값을 manifest 로 옮기게 고쳤다. 080 실측: 생성 가능 목록에 UIAD 없음, SIA6 액션은 "does not support actions in agentic flow". UI5 공식 배포 길은 따로 다룬다.
