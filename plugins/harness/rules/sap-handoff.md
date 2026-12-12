# SAP 일을 사람에게 Eclipse 로 넘기는 규칙

SAP 공식 ADT MCP(VS Code ADT 확장 안의 `abap_*` 도구)로 할 수 없는 일은 Claude 가 다른 길로 대신 하지 않고, **그 일이 필요한
순간에** 사람에게 Eclipse ADT 에서 할 일을 정확히 짚어 맡긴다. 끝나면 공식 MCP 조회 도구로 결과를 확인한다(2026-12-12 결정, #1102).

## 넘기는 일

| 일 | 언제까지 | 근거 |
|---|---|---|
| IAM 앱 게시(Publish Locally) | 계속 | 공식 MCP 가 거절한다: "Object type 'SIA6' does not support actions in agentic flow. Please perform actions in the editor." VS Code ADT 1.2.1 에는 IAM 앱 게시 명령·메뉴가 없다 |
| 비즈니스 카탈로그 게시(Publish Locally), Business Role Template 게시 | 계속 | 위와 같다 |
| 전송요청(트랜스포트) 릴리스 | 고객 시스템이 2702 가 될 때까지(개발 시스템 TDD 는 2027-02-13) | VS Code ADT 로는 그 전까지 릴리스할 수 없다 |

**다른 길로 대신 하지 않는다.** ADT HTTP API 를 직접 부르거나, 다른 MCP 서버·스크립트로 같은 일을 하는 것은 SAP API Policy
(FAQ 33)에 어긋난다. 커뮤니티 ADT MCP 로 되돌아간 저장소(공식 경로를 쓰지 않는 저장소)는 그 서버의 쓰기 도구 규칙
(`env/adt-tiers.yaml`)을 따른다 — 이 규칙은 공식 경로(`adt-vscode`)를 쓰는 저장소에 적용한다.

## 넘기는 말의 형식

그 일이 다음 단계를 막는 순간에, 대상 이름과 순서를 한 번에 적어 맡긴다. 앞서 미리 몰아서 알리지 않는다.

```
🚨 직접 해 주세요: Eclipse ADT 에서 다음을 해 주세요(공식 MCP 로는 할 수 없어요).
1. 프로젝트 <destination, 예: Z5U_080> 에서 <오브젝트 종류> <오브젝트 이름> 을 여세요.
2. <할 일, 예: 오른쪽 위 Publish Locally 를 누르세요>.
3. 끝나면 "했어" 라고 알려 주세요. 제가 결과를 확인할게요.
```

- IAM 앱: `IAM App <이름>`(예: `ZDEV001_EXT`) — Overview 탭의 Publish Locally.
- 비즈니스 카탈로그: `Business Catalog <이름>` — Publish Locally. 앱을 더한 뒤라면 앱 할당도 함께 확인해 달라고 적는다.
- 전송요청 릴리스: `Transport Organizer` 에서 요청 `<번호>`(설명 `<설명>`)의 task 를 먼저, 그다음 요청을 Release.
  ATC 가 release 를 막으면(priority 1·2) 그 지적을 먼저 `/harness:atc` 로 처리한다.

## 끝난 뒤 확인

사람이 했다고 하면 공식 MCP 조회 도구로 결과를 본다. 확인하지 못하면 "확인 불능" 이라고 말하고 됐다고 하지 않는다.

- 게시: `abap_object_read_file`(또는 `abap_object_list_file_uris`)로 그 오브젝트를 다시 읽어 게시 상태가 보이면 확인한다.
  게시 상태가 응답에 없으면 "공식 MCP 로는 게시 여부를 확인하지 못했다" 고 알리고, 사람이 Eclipse 화면에서 본 상태를 적는다.
- 전송요청: `abap_transport_get_request` 로 그 오브젝트의 요청을 다시 읽어 릴리스됐는지 본다.

확인한 결과(무엇을 언제 확인했는지)는 진행 원장이나 PR 본문에 남긴다.
