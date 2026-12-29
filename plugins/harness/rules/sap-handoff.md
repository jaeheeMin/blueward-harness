# SAP 일을 사람에게 Eclipse 로 넘기는 규칙

SAP 공식 ADT MCP(VS Code ADT 확장 안의 `abap_*` 도구)로 할 수 없는 일은 Claude 가 다른 길로 대신 하지 않고, **그 일이 필요한
순간에** 사람에게 Eclipse ADT 에서 할 일을 정확히 짚어 맡긴다. 끝나면 공식 MCP 조회 도구로 결과를 확인한다(2026-12-12 결정, #1102).

## 넘기는 일

| 일 | 언제까지 | 근거 |
|---|---|---|
| IAM 앱 게시(Publish Locally) | 계속 | 공식 MCP 가 거절한다: "Object type 'SIA6' does not support actions in agentic flow. Please perform actions in the editor." VS Code ADT 1.2.1 에는 IAM 앱 게시 명령·메뉴가 없다 |
| 비즈니스 카탈로그 만들기(SIA1) | 계속. 모듈(카탈로그)마다 처음 한 번 | `abap_object_list_actions` 가 SIA1 을 agentic flow 에서 지원하지 않고(편집기에서 하라), AFF 를 아직 제공하지 않는다고 답한다(2026-12-21 080 실측) |
| 카탈로그에 앱 배정(SIA7, 카탈로그 Apps 탭) | 계속 | SIA1 과 같은 답(2026-12-21 080 실측) |
| 비즈니스 카탈로그 게시(Publish Locally), Business Role Template 게시 | 계속 | IAM 앱 게시와 같다 |
| 오브젝트 삭제(클래스 등 ABAP 오브젝트) | 계속 | 공식 MCP 에 삭제 도구가 없고, `abap_object_list_actions` 가 CLAS 등도 agentic flow 에서 지원하지 않는다고 답한다(2026-12-21 080 실측) |
| 전송요청(트랜스포트) 릴리스 | 고객 시스템이 2702 가 될 때까지(개발 시스템 TDD 는 2027-02-13) | VS Code ADT 로는 그 전까지 릴리스할 수 없다 |

2026-12-21 실측은 VS Code ADT 와 Eclipse ADT 3.62.1 의 공식 MCP(도구 33개) 모두 같았다. SAP 블로그(공식 문서 아님)
「ADT MCP server major update」 는 `abap_object_run_action` 이 지금은 서비스 바인딩만 되고 앞으로 모든 종류를 지원할 예정이라고
한다 — 지원되면 이 표를 줄인다.

**Claude 가 하는 일(넘기지 않는다).** IAM 앱(SIA6) 만들기는 공식 MCP(`abap_object_create`)로 된다. UI5 앱 지우기는
앱 폴더에서 프로젝트의 undeploy 스크립트(`npm run undeploy`, 안에서 `fiori undeploy` 를 부른다)로 Claude 가 하고, BSP·SICF 노드·UIAD 가 함께 지워진다
(2026-12-21 080 확인).

**배포 뒤 뜨는 브라우저 탭.** Windows 에서 UI5 배포(`npm run deploy`)·undeploy 를 하면 Chrome 이 열려 「Authentication Successful ·
You can close this tab now」 가 뜨고 탭이 저절로 닫히지 않는다(2026-12-21 실측). SAP 배포 도구가 띄우는 페이지라 하네스가 고칠 수
없다. Claude 는 배포·undeploy 가 끝나면 "Chrome 에 뜬 인증 탭은 닫아 주세요" 라고 한 줄 알린다. 그 탭 주소창에는
`reentrance-ticket` 이 보이니, 이슈·PR·메신저에 올리는 캡처에 그 탭(주소창)이 들어가지 않게 하라고 함께 알린다.

## 새 Fiori 앱 하나에 사람이 하는 일

Launchpad 에 띄우는 새 앱 하나마다 사람 몫은 Eclipse 에서 **약 6번 클릭**이다(2026-12-21 080 실측). 카탈로그가 이미
있는 모듈이면 카탈로그 만들기는 건너뛴다.

| 순서 | 누가 | 일 | 클릭 |
|---|---|---|---|
| 1 | Claude | UI5 배포, IAM 앱 만들기(Services 탭, UI5 Application ID) | — |
| 2 | 사람 | IAM 앱 Publish Locally | 1번 |
| 3 | 사람(모듈에 카탈로그가 없을 때만) | 비즈니스 카탈로그 만들기 | 약 5번, 모듈마다 한 번 |
| 4 | 사람 | 카탈로그 Apps 탭에 IAM 앱 배정, 카탈로그 Publish Locally | 약 5번 |
| 5 | Claude | 조회 도구로 확인(아래 「끝난 뒤 확인」) | — |

2~4 는 사이에 Claude 가 할 일이 없어 잇달아 일어난다. 그래서 2 의 차례가 오면 2~4 를 한 번에 순서대로 맡긴다(앞서 미리
몰아서 알리지 않는다는 원칙은 그대로 — 1 이 끝나기 전에 알리지 않는다).

**다른 길로 대신 하지 않는다.** ADT HTTP API 를 직접 부르거나, 다른 MCP 서버·스크립트로 같은 일을 하는 것은 SAP API Policy
(FAQ 33)에 어긋난다. 커뮤니티 ADT MCP 로 되돌아간 저장소(공식 경로를 쓰지 않는 저장소)는 그 서버의 쓰기 도구 규칙
(`env/adt-tiers.yaml`)을 따른다 — 이 규칙은 공식 경로(`adt-vscode`)를 쓰는 저장소에 적용한다.
`env/adt-tiers.yaml` 에 `official_only: true` 가 있으면 훅이 커뮤니티 서버의 도구를 읽기·쓰기 모두 막는다(#1164).
막혔다고 그 서버를 다른 이름으로 다시 붙이거나 스크립트로 같은 일을 하지 않는다. 관리자 시험용 예외(개인 설정의
`HARNESS_ALLOW_COMMUNITY_ADT=1`)는 사람이 자기 PC 에서만 켠다 — Claude 가 켜거나 켜자고 권하지 않는다.

## 넘기는 말의 형식

그 일이 다음 단계를 막는 순간에, 대상 이름과 순서를 한 번에 적어 맡긴다. 앞서 미리 몰아서 알리지 않는다.

```
🚨 직접 해 주세요: Eclipse ADT 에서 다음을 해 주세요(공식 MCP 로는 할 수 없어요).
1. 프로젝트 <destination, 예: Z5U_080> 에서 <오브젝트 종류> <오브젝트 이름> 을 여세요.
2. <할 일, 예: 오른쪽 위 Publish Locally 를 누르세요>.
3. 끝나면 "했어" 라고 알려 주세요. 제가 결과를 확인할게요.
```

- IAM 앱: `IAM App <이름>`(예: `ZDEV001_EXT`) — Overview 탭의 Publish Locally.
- 비즈니스 카탈로그 만들기: 패키지 `<패키지>` 에서 New → Other ABAP Repository Object → Cloud Identity and Access Management → Business Catalog, 이름 `<이름>`
  (근거: help.sap.com ADT 사용자 가이드 creating-business-catalog). 프로젝트 이름 규칙(`conventions/naming.md`)이 있으면 그 이름.
- 카탈로그 앱 배정: `Business Catalog <이름>` 의 Apps 탭에서 Add → IAM 앱 `<IAM 앱 이름>`.
- 비즈니스 카탈로그 게시: `Business Catalog <이름>` — Publish Locally. 앱을 더한 뒤라면 앱 배정도 함께 확인해 달라고 적는다.
- 오브젝트 삭제: 프로젝트 `<destination>` 의 `<오브젝트 종류> <이름>` 을 Project Explorer 에서 오른쪽 클릭 → Delete. 지운 뒤
  전송요청에 들어갔는지 함께 봐 달라고 적는다. UI5 앱이면 넘기지 않고 Claude 가 undeploy 한다(위).
- 전송요청 릴리스: `Transport Organizer` 에서 요청 `<번호>`(설명 `<설명>`)의 task 를 먼저, 그다음 요청을 Release.
  ATC 가 release 를 막으면(priority 1·2) 그 지적을 먼저 `/harness:atc` 로 처리한다.

## 끝난 뒤 확인

사람이 했다고 하면 공식 MCP 조회 도구로 결과를 본다. 확인하지 못하면 "확인 불능" 이라고 말하고 됐다고 하지 않는다.

- 만들기·앱 배정: `abap_repository_search_object` 로 카탈로그(와 배정)가 생겼는지 찾는다. 못 찾으면 확인 불능이라고 말한다.
- 삭제: `abap_repository_search_object` 로 그 오브젝트가 더는 나오지 않는지 본다.
- 게시: `abap_object_read_file`(또는 `abap_object_list_file_uris`)로 그 오브젝트를 다시 읽어 게시 상태가 보이면 확인한다.
  게시 상태가 응답에 없으면 "공식 MCP 로는 게시 여부를 확인하지 못했다" 고 알리고, 사람이 Eclipse 화면에서 본 상태를 적는다.
- 전송요청: `abap_transport_get_request` 로 그 오브젝트의 요청을 다시 읽어 릴리스됐는지 본다.

확인한 결과(무엇을 언제 확인했는지)는 진행 원장이나 PR 본문에 남긴다.
