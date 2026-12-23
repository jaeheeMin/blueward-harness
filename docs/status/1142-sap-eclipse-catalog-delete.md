# #1142 IAM 앱 게시 말고도 카탈로그 만들기·앱 배정·오브젝트 삭제를 사람에게 Eclipse 로 넘기기

## 실측(2026-12-21~22, Windows, 080, 다른 세션의 시험)
- 공식 MCP(VS Code ADT, Eclipse ADT 3.62.1 둘 다, 도구 33개): IAM 앱(SIA6) 만들기는 된다. 게시, 비즈니스 카탈로그(SIA1) 만들기,
  카탈로그 앱 배정(SIA7), 오브젝트 삭제는 안 된다.
- `abap_object_list_actions`: SIA6·SIA1·SIA7·CLAS/OC 모두 agentic flow 에서 지원하지 않음(편집기에서), SIA1·SIA7 은 AFF 를 아직 제공하지 않음.
  응답 영어 원문은 받지 못해 규칙에는 요지로 적었다(SIA6 원문만 #1101 때 받은 것).
- 클릭 수: IAM 앱 Publish Locally 1번, 카탈로그 만들기 약 5번(모듈마다 한 번), 앱 배정 + 카탈로그 Publish Locally 약 5번 → 새 앱마다 약 6번.
- UI5 앱은 `fiori undeploy` 로 Claude 가 지울 수 있고 BSP·SICF·UIAD 가 함께 지워졌다.

## 고침
- `rules/sap-handoff.md`: 넘기는 일 표에 카탈로그 만들기·앱 배정·오브젝트 삭제를 더하고, Claude 가 하는 일(IAM 앱 만들기, UI5 undeploy)을
  따로 적었다. 「새 Fiori 앱 하나에 사람이 하는 일」 표(순서·누가·클릭 수)와 2~4 를 한 번에 맡긴다는 것. 넘기는 말 형식과 끝난 뒤 확인에
  카탈로그 만들기·앱 배정·삭제를 더했다.
- 세션 시작 훅이 Claude 에게 주는 한 줄(`adt_vscode_check.HANDOFF_HINT`), adt-connect·deliver·spec SKILL 의 넘기는 일 목록, 길잡이 SAP 탭
  「Eclipse 로 넘기는 일」.
- manual 스킬에는 게시·정리 단계가 없어 고치지 않았다. `workflow.json` 이 인용한 문장은 바뀌지 않았다.

## 확인 못 한 것
- 카탈로그·배정을 `abap_repository_search_object` 로 찾을 수 있는지는 실측 전이다. 못 찾으면 확인 불능이라고 말하게 했다.
- Eclipse 메뉴 경로(New → Other ABAP Repository Object → Cloud Identity and Access Management → Business Catalog)는 SAP 문서 기준이고 화면으로 확인하지 않았다.
