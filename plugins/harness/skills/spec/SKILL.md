---
name: spec
description: SRS 요구사항으로 개발 Spec 을 만들거나, SRS 가 바뀌어 Spec 을 고칠 때 쓴다. 사용자가 "스펙 만들어줘", "개발 스펙", "스펙 수정" 이라고 말할 때 사용한다. 이럴 땐 쓰지 않는다 — SRS 자체를 만들거나 요구사항 변경을 SRS 에 담는 말이면 srs 스킬로.
---

# /harness:spec

`docs/spec/` 의 개발 Spec 을 만들거나 고치는 입구다. 개발자는 설계에
참여하지 않고 이 Spec 만 보고 개발하므로, Spec 은 SRS 의 REQ 를 근거로
빠짐없이 적고 진행 원장(`audit/ledger/`)에 같은 번호로 등록한다. `<이 스킬의
base directory>` 는 이 스킬이 로드될 때 위에 표시되는 경로다.

`git rev-parse --show-toplevel` 로 Project Repository 루트를 확인한다.

## 0단계: 브랜치 확인

Spec 을 쓰기 전에, 지금 브랜치가 이 개발 건에 맞는지 확인한다(#281). 확인은
`<이 스킬의 base directory>/../start/SKILL.md` 의 "다른 스킬이 부르는 브랜치 확인" 을 그대로 따른다 — 미커밋 변경,
main 이면 start 절차, 다른 작업 브랜치면 같은 일인지 판단·질문, 판정 불능이 거기 있다. start 를 따로 부르라고 하지
않는다. 이 스킬에서 정하는 것은 아래뿐이다.

- **언제.** 미커밋 변경 확인은 바로 한다. 브랜치 비교는 대상 DEV 가 정해진 뒤에 한다 — 만들기는 3 에서 DEV 번호를
  정한 직후, 고치기는 고칠 Spec 이 정해진 직후다. 그 전에는 SRS·Spec·원장을 읽기만 하고 파일을 쓰지 않는다.
- **비교 대상.** 브랜치 이슈의 DEV(제목 `[DEV-xxx]` 또는 하위 작업 `(DEV-xxx)`)가 Spec 을 만들거나 고칠 DEV 와 같으면
  같은 일이다. 다르거나 DEV 가 없으면 묻는다.
- **main 이면: 항상 하위 작업 이슈로 브랜치를 만든다.** 대표 `[DEV-xxx]` 이슈(SRS 단계에서 찜해 둔 개발 이슈)는 개발
  본체용이라 개발 PR 이 병합될 때 닫혀야 한다. Spec PR 의 `Closes` 가 그 이슈를 닫으면 개발 단계가 쓸 이슈가 사라지므로,
  Spec 단계는 `[DEV-xxx]` 이슈를 브랜치에 쓰지 않는다. `reserve` 도 부르지 않고 start 의 하위 작업 방식대로 일반
  이슈를 만든다 — 제목 `<요약> (DEV-xxx)`(예: `판매오더 조회 앱 Spec 작성 (DEV-002)`), 본문 `DEV-xxx 하위 작업` 과
  대표 `[DEV-xxx]` 이슈 링크(`start/reserve_number.py list` 의 `issues` 에서 찾는다. 없으면 원장 줄이나 SRS 링크).
  브랜치는 `feat/{이슈번호}-…` 다. Spec PR 이 병합되면 이 하위 작업 이슈만 닫히고 `[DEV-xxx]` 는 열려 있다. 원장에 이미
  있는 DEV 면 start 의 "이미 원장에 있는 DEV" 단계가 상태를 `진행` 으로 바꾼다. 단 원장 상태가 `완료` 인 DEV(예: SRS 없이 끝나 REQ 를
  사후 등록한 건, #859)의 Spec 작성·수정은 원장 상태를 바꾸지 않는다 — `진행` 으로 바꿀지도 묻지 않고, Spec 칸만 채운다. `/harness:deliver` 는 하위 작업 이슈의
  `(DEV-xxx)` 로도 같은 줄을 찾아 `리뷰` 로 갱신한다(`완료` 인 줄은 제외 — deliver 가 그대로 둔다).

## Spec 번호(DEV)

요구사항 1건 = Spec 1건 = 개발 1건이고 번호는 하나다. Spec 번호는 근거 요구사항의
번호를 그대로 쓴다(`REQ-003` → `DEV-003`). Spec 파일 하나가 그 번호를 갖고
(`docs/spec/DEV-003-<요약>.md`), 진행 원장의 개발 건 표 ID 칸에도 같은 번호를
적어 SRS·Spec·원장이 한 번호로 연결되게 한다. 숫자는 3자리로 0 을 채운다.

**요구사항(REQ)이 SRS 에 없으면 Spec 을 쓰지 않는다**(#837). SRS 를 거치지 않는 개발은 없다 — Spec 의 DEV 번호는
origin/main 의 `docs/ssot/SRS.md` 요구사항 표에 이미 있는 REQ 에서만 나온다. 번호는 새로 계산하지 않고 이 스킬이
`reserve_number.py` 로 새로 찜하지도 않는다(번호 찜은 `/harness:srs` 가 REQ 를 올릴 때 하는 일이다). 대응 REQ 가 없으면
멈추고 쉬운 말로 알린다: "이 개발은 요구사항(SRS)에 아직 없어서 Spec 을 쓸 수 없어요. 먼저 `/harness:srs` 로 요구사항을
올려서 병합해야 Spec 을 쓸 수 있어요." 같은 PR 에 SRS 와 Spec 을 함께 담는 PR 검사 허용이 있어도 이 스킬은 쓰지 않는다 —
REQ 가 병합된 SRS 부터 있어야 한다.

## 만들기

1. `git fetch origin` 뒤 origin/main 의 `docs/ssot/SRS.md`(`git show origin/main:docs/ssot/SRS.md`)를 읽는다. 이 브랜치에서 SRS 를
   고쳤어도 병합 전의 REQ 는 근거가 아니다. 없는데 `docs/ssot/PRD.md` 가 있으면 예전
   이름(PRD)으로 만든 저장소다 — 멈추고 그렇게 알린 뒤, 옮기는 방법은
   `/harness:srs` 스킬의 "옛 구조 확인" 절을 따르라고 안내한다. 아직 `templates/harness/SRS.md` 의 빈
   스텁 그대로면(요구사항 절에 표가 없거나 `REQ-001` 한 줄만 비어 있으면) 이 Spec 이
   근거로 삼을 SRS 가 없다는 뜻이니, 멈추고 먼저 `/harness:srs` 로 SRS 를
   만들라고 안내한다.
2. 이번 Spec 이 다룰 REQ 하나를 정한다(요구사항 1건 = Spec 1건). 사용자가 REQ 번호를 직접 줬으면 그것을
   쓰되, 그 REQ 의 상태(Backlog Status)가 `Dropped` 나 `Duplicate` 면 Spec 을 만들지 않고 그렇다고
   알린다. `On Hold` 도 만들지 않고 보류 중이라고 알린다(사용자가 `/harness:srs` 로 상태를 바꾸면 진행).
   그 REQ 의 `다음 단계` 열(SRS 요구사항 표)도 본다.
   사용자가 준 REQ 번호(또는 이슈 제목·브랜치의 DEV 번호에 대응하는 REQ)가 origin/main 의 요구사항 표에 없으면
   Spec 을 쓰지 않고 멈춘다 — 위 "Spec 번호" 의 안내를 그대로 한다.
   - `개발` — 그대로 진행한다.
   - `미정` — (`/harness:srs` 는 미정을 미결 사항에 남겨 두고 나중에 정하는 길이고, 여기는 Spec 을 만들다 그 자리에서 정하는 길이다.) 먼저 개발인지 설정·표준인지 사용자에게 정하게 하고(모르면 멈춘다), `/harness:srs` 의 고치기대로 SRS 의
     다음 단계(개발이면 RICEFW ID `DEV-xxx` 도)를 고치고 변경 기록(`audit/changes/`, 종류 "결정")을 남긴 뒤 진행한다.
     `설정`·`표준` 으로 정해지면 아래 `설정`·`표준` 처럼 한다.
   - `설정`·`표준` — Spec 을 만들지 않고 이 요구사항은 설정(또는 SAP 표준 앱·기능)으로 해결돼 Spec 이 없다고 알린다.
     원장에는 올리지 않는다(원장은 개발 건만) — 진행은 SRS 의 Status 로 본다(`/harness:srs` 의 "설정·표준 요구사항").
     내용은 SRS 상세 절의 `Configuration Considerations` 에 쓴다고 안내하고 여기서 끝낸다. 방금 `미정` 에서 정했다면
     `/harness:srs` 의 고치기대로 바뀐 SRS 를 `/harness:deliver` 로 올려 PR 병합을 기다린다(바뀐 파일이 없으면 올릴 것도 없다).
     옛 원장에 Spec 칸이 `설정` 인 줄이 있으면 읽기만 하고 건드리지 않는다.
   - 열이 없는 옛 SRS — 지금처럼 Spec 대상으로 보되, `/harness:srs` 로 `다음 단계` 열을 추가하자고 안내한다.

   번호를 안 줬으면 SRS 의 요구사항 표에서 `다음 단계` 가 `개발` 이고 상태가 `On Hold`·`Dropped`·`Duplicate` 가
   아니면서
   아직 어느 Spec 의 `## 근거 요구사항` 에도 적히지 않은 REQ(= 아직 Spec 이 없는 REQ)를 찾아(표에 있는 REQ 만 후보다) 목록으로
   보여 주고 고르게 한다(번호에는 제목을 괄호로 붙여 `REQ-002(판매오더 조회 앱)` 로 보인다). `미정` 인 REQ 가 있으면 목록 끝에 "다음 단계 미정 N건" 으로 따로 알려 준다(고르면 위 `미정`
   처럼 먼저 정한다). `설정`·`표준` 은 후보가 아니다. 상태 값은 Backlog Status(New / Planned / In Process / Done / On Hold /
   Dropped / Duplicate) 하나뿐이다 — 옛 `유효`·`변경됨`·`폐기` 로 적힌 SRS 면 `Dropped` 는 `폐기` 에 해당하고
   나머지는 Spec 대상으로 보되, 상태 값을 바꾸자는 안내는 `/harness:srs` 쪽 일이라고 알린다. 상세는 REQ 의
   `### REQ-xxx` 상세 절(Short Description, Acceptance Criteria …)에 있으니 함께 읽는다. 이 개발 건이 속할 프로그램(진행 원장 파일)도 함께
   묻는다 — `audit/ledger/*.md` 목록을 보여 주거나, 새 프로그램이면
   `templates/harness/audit-ledger.md` 틀로 새 파일을 만든다.
3. DEV 번호를 정한다. 2 의 REQ 번호가 있으면 그 숫자가 DEV 번호다(`REQ-003` →
   `DEV-003`). 그 번호가 `audit/ledger/*.md` 의 개발 건 표에 이미 있고 Spec 칸이
   `-` 이면 그 줄을 이어받는다. Spec 칸이 `설정` 이어도 SRS 의 그 REQ 다음 단계가 `개발` 이면 막지 않고 `-` 처럼
   취급해 이어받고, Spec 을 쓸 때 Spec 칸을 Spec 경로로 채운다. SRS 다음 단계가 `설정`·`표준` 이면 Spec 을 만들지
   않는다(2 의 `설정`·`표준`). (2 의 프로그램 선택도 그 원장 파일로 정해진 것으로 보고 다시 묻지 않는다.) 번호를 직접
   계산하지 않고 `claim` 으로 새로 찜하지도 않는다. 근거 REQ 가 없으면 번호를 정하지 않고 위 "Spec 번호" 대로 멈춘다. 같은 번호의 Spec 이 이미 있으면 새로 만들지 않고 "고치기" 로
   안내한다.
4. 양식을 고른다. `templates/forms/*.yaml`(양식 지도)을 모두 읽어 본다.
   - 폴더가 없거나 비었으면 "지도 없음" 이다. 이 단계를 건너뛰고 기존처럼
     `templates/harness/spec.md` 틀만 쓴다.
   - 읽지 못한 지도(파싱 오류, 필수 키 없음)가 하나라도 있으면 목록에서
     조용히 빼지 않는다. 어느 파일이 왜 안 읽히는지 알리고 멈춘다.
   - 모두 읽혔으면 각 지도의 `양식`·`설명` 을 목록으로 보여 주고, 이번
     개발 건에 쓸 양식을 매번 묻는다. 여러 개를 고를 수 있고, 하나도 안
     고르는 것도 된다.
   - 지도 형식은 `<이 스킬의 base directory>/form-map.md` 에 있다.
5. `templates/harness/spec.md` 틀대로 `docs/spec/DEV-xxx-<요약>.md` 를
   쓴다. `## 근거 요구사항` 에는 2 에서 고른 REQ 번호 하나를 적는다. 상태(Status)는 SRS 가 정본이라
   적지 않는다.
   Convention·Template·규칙 본문은 옮겨 적지 않고 링크만 적는다. `## 참조`
   에는 공통 개발 규칙(harness Plugin 의 `conventions/common.md`)을 GitHub
   링크 `https://github.com/jaeheeMin/blueward-harness/blob/main/plugins/harness/conventions/common.md`
   로 적는다 — 어느 저장소에서 이 Spec 을 읽어도 그대로 열리도록 상대 경로가
   아니라 이 고정 URL 을 쓴다. 이 프로젝트 `conventions/*.md` 는 저장소 안
   상대 경로로 함께 링크한다. 이번 설계와 관련된 CR 번호가 있으면 적는다 —
   예를 들어 설계에 반복문 안에서 DB 를 조회하는 부분이 있으면 CR-002 를
   적는다. 설계에서 아직 불명확한 점은 추측으로 채우지 않고 사용자에게 묻되,
   그래도 안 정해진 것은 `## 상세 설계` 아래 "미정" 으로 남긴다.
   `## 사용 객체` 표(`| 종류 | 이름 | 작업 | 비고 |`)에는 이 개발 건이 만들거나(생성)
   고치거나(수정) 읽기만 하는(참조) SAP 객체를 한 줄씩 적는다. 종류는 틀에 적힌 목록
   (`conventions/naming.md` 의 원어: Database Table, CDS View, Service Definition …)에서만
   고르고, 이름은 영문자로 시작하는 객체 이름이다(대소문자 무관, 네임스페이스는 `/DMO/I_TRAVEL` 꼴,
   공백·하이픈·한글 불가). 설계에서 객체가 정해지지 않았거나 이름을
   모르면 추측으로 채우지 않고 사용자에게 묻는다. 그래도 모르면 그 줄을 쓰지 않고(표를 비워
   둠) `## 상세 설계` 에 "미정" 으로 남긴다. 다른 개발 건과 같은 객체를 겹쳐 쓰는지 이 표로
   비교하므로 객체마다 한 줄이다. 종류에는 앱 디스크립터(`Launchpad App Descriptor Item`)와
   `IAM App`, `Business Catalog` 도 있다. 이미 있는 카탈로그에 앱을 더하는 일은 그 카탈로그 `수정` 으로
   적는다(다른 Spec 도 같은 카탈로그를 수정하면 PR 에서 겹침 경고가 뜬다).
   **Launchpad 노출을 묻는다.** 이 개발 건을 Launchpad 타일로 띄우는지 사용자에게 묻는다. 띄우면
   `## Launchpad 노출` 표(`| 타일 제목 | 부제 | 아이콘 | 시맨틱 오브젝트 | 액션 | 파라미터 | 카탈로그 | 배치 |`)를
   타일마다 한 행씩 채우고, 앱 디스크립터와 카탈로그도 `## 사용 객체` 에 적는다. 값은 SRS 와 사용자에게서만
   받고 추측하지 않는다. 모르면 묻고, 그래도 모르면 그 행을 쓰지 않고 `## 상세 설계` 에 "미정" 으로 남긴다.
   앱 디스크립터를 쓸 때 SAPUI5 App ID(SAP 필수값, 표에는 열이 없다)를 사용자에게 묻고 추측하지 않는다.
   새 시맨틱 오브젝트는 영문자·숫자로 짓고(SAP 문서 규칙. 이미 있는 밑줄 값은 그대로 적는다), 액션은 소문자로 시작한다.
   띄우지 않으면 틀의 이 절을 지운다. UIAD 는 UI5 앱을 배포할 때 manifest.json 의 `sap.app.crossNavigation.inbounds`
   로 자동으로 생기고(`<BSP 이름>_UI5R`), 읽기 전용이라 고칠 수 없다(SAP 문서 "SAP Fiori Applications in the ABAP
   Environment", 080 실측 DEV-007·009). 그래서 Claude 는 이 표의 값(시맨틱 오브젝트·액션·타일 제목·부제·아이콘·
   파라미터)을 앱의 manifest.json inbound 로 옮기고, UIAD 를 따로 만들지 않는다. 타일을 바꾸려면 manifest 를 고쳐
   다시 배포한다. inbound ID 를 바꾸면 이미 걸린 참조가 깨지니 바꾸기 전에 사용자에게 알린다. 이미 배포한 앱에
   다른 타일이 더 필요할 때만 UIAD 를 따로 만드는데, 080 의 공식 ADT MCP 생성 가능 목록에 UIAD 가 없어(2026-12-13
   실측) 사람이 편집기에서 만들게 `<이 스킬의 base directory>/../../rules/sap-handoff.md` 형식으로 맡긴다.
   IAM 앱에 UIAD 를 넣고 Publish Locally 하는 일, 카탈로그 만들기·앱 배정·게시도 공식 ADT MCP 로 안 되니(080: "Object type
   'SIA6' does not support actions in agentic flow", SIA1·SIA7 도 같은 답, 2026-12-21) 같은 형식으로 맡긴다.
   **데이터를 바꾸는 동작이 있는지 묻는다**(#361). 이 개발 건에 생성·변경·삭제·전기·액션처럼 데이터를 바꾸는
   동작이 있는지 SRS·설계로 판단하고, 불분명하면 사용자에게 묻는다. 있으면 `## 권한` 표
   (`| 동작 | 검사 방식 | 권한 객체 | 활동 | 검사 기준 필드 | 비고 |`)를 동작마다 한 행씩 채운다. 검사 방식은
   `global` / `instance` / `global, instance` / `update 위임` / `검사 안 함` 중 하나이고, 어느 것이 맞는지·권한
   객체·활동·검사 기준 필드(예: 플랜트)는 SRS 와 사용자에게서만 받는다. 모르면 묻고 추측하지 않으며, 그래도 모르면
   그 행을 쓰지 않고 `## 상세 설계` 에 "미정" 으로 남긴다. **권한 검사를 빼거나(`검사 안 함`) 데이터 기준 없이 앱
   사용 권한만 보기로 하는 결정이면** 이유와 결정자(누가 정했는지)·날짜를 사용자에게서 받아 `비고` 에 적는다. 비워 두면
   검사가 거절한다. 이런 행은 PR 에서 승인자가 확인한다고 사용자에게 알린다. 읽기만 하는 앱이면 틀의 이 절을
   지운다.
   **권한 객체와 Launchpad 노출 객체를 `## 사용 객체` 에 적게 한다**(#749). 아래는 개발 단계에서 Claude 가 따르는
   안내이고, 기계가 순서나 빠진 객체를 막지는 않는다(종류 허용 값만 검사한다).
   - `## 권한` 표에 새로 만드는 커스텀 권한 객체를 적었으면 그 `Authorization Object`(권한 필드가 새것이면
     `Authorization Field` 도)와 그 객체를 읽는 `Access Control` 을 `## 사용 객체` 에도 적게 한다. 객체는 Y·Z 로 시작한다
     (https://help.sap.com/docs/abap-cloud/abap-development-tools-user-guide/defining-authorization-objects).
   - Business Role 에서 필드 값으로 범위를 제한해야 하면 사용자에게 묻고, 필요하면 `Restriction Field`·`Restriction Type` 을
     적는다. 권한 필드를 Role 에서 유지하려면 대응하는 Restriction Field 가 필요하고(https://help.sap.com/docs/abap-cloud/abap-development-tools-user-guide/defining-restriction-fields),
     정의하면 IAM App 의 권한 값을 Role 값이 덮어쓴다. Business Role Template 은 선택이다
     (https://help.sap.com/docs/abap-cloud/abap-development-tools-user-guide/creating-business-role-template).
   - Launchpad 에 노출하는 객체는 공식 순서대로 만든다고 알린다(https://help.sap.com/docs/SAP_S4HANA_CLOUD/6aa39f1ac05441e5a23f484f31e477e7/04330b95ea524c9bb89a3d1777c616e6.html).
     패키지는 운송 가능한 소프트웨어 컴포넌트에 만든다(ZLOCAL 객체는 import 할 수 없다,
     https://help.sap.com/docs/SAP_S4HANA_CLOUD/6aa39f1ac05441e5a23f484f31e477e7/851595ea424b432d98d899c5d0f5ce8e.html)
     → 권한 객체 → Access Control → BDEF `authorization master` → 서비스 바인딩 게시 뒤 권한 기본값에서 Synchronize 로 내
     권한 객체를 넣는다(빼면 개발 테넌트에서 시험이 안 된다,
     https://help.sap.com/docs/SAP_S4HANA_CLOUD/6aa39f1ac05441e5a23f484f31e477e7/964057839dc3401b91d03fabaa567c79.html,
     https://help.sap.com/docs/SAP_S4HANA_CLOUD/6aa39f1ac05441e5a23f484f31e477e7/266999e6b9244e728583e10dbbffc8bd.html)
     → UI5 배포(BSP·LADI 자동 생성. 배포 뒤 Chrome 에 뜬 인증 탭은 사람이 닫는다 — `sap-handoff.md`) → IAM App(Services 탭,
     UI5 Application ID 에 LADI) Publish Locally → (선택) Restriction
     → Business Catalog(Apps 탭) Publish Locally → (선택) Business Role Template Publish Locally.
     이 중 IAM App·Business Catalog·Business Role Template 의 Publish Locally, Business Catalog 만들기(모듈마다 처음 한 번)와
     Apps 탭의 앱 배정은 SAP 공식 ADT MCP 로 할 수 없어(공식 MCP 가 거절한다) 개발 단계에서 사람이 Eclipse 에서 한다고 Spec 에
     적어 두게 한다(새 앱 하나에 약 6번 클릭. IAM App 만들기는 Claude 가 한다). 개발 중 그 차례가 오면 Claude 가
     `<이 스킬의 base directory>/../../rules/sap-handoff.md` 대로 오브젝트 이름과 순서를 짚어 맡기고, 끝나면 조회 도구로 확인한다.
   - Access Control 의 `@AccessControl.authorizationCheck` 값은 SAP 문서끼리 다르다. IAM 가이드(Implementing a Read
     Protection, https://help.sap.com/docs/SAP_S4HANA_CLOUD/6aa39f1ac05441e5a23f484f31e477e7/2a5524a8e57c4888a7ebec4898272484.html)는
     `#CHECK`, ABAP 키워드 문서(RAP - CDS-Based Authorization,
     https://help.sap.com/docs/abap-cloud/abap-keyword/rap-cds-based-authorization)는 "#CHECK should not be used at all. Use #MANDATORY instead" 라고
     한다. 두 문서를 모두 알리고 어느 쪽을 쓸지는 정하지 않은 채 사용자에게 묻는다. 권한 객체·Restriction 이름 규칙이 프로젝트
     `conventions/naming.md` 에 없으면 채우게 안내만 한다(CR-008).
   4 에서 양식을 골랐으면 고른 지도를 읽어 `## 양식 항목` 절을 맨 뒤
   (`## 사용 객체`, 있으면 `## 권한`, `## Launchpad 노출` 다음)에 쓴다. 절 순서는 상세 설계 → 사용 객체 → 권한 → Launchpad 노출 → 양식 항목이다. 표기와 키의 뜻은 `form-map.md` 를 따른다.
   양식 지도에 없는 시트·칸·`#### <표·서술>`·표 열(오타 포함)은 쓰지 않는다 — 저장할 때(훅)·PR 의 doc-guard
   (`form_columns` 규칙)가 "양식 밖" 으로 거절하고 산출도 멈춘다. 필요한 항목이 지도에 없으면 만들어 쓰지 말고
   사용자에게 알려 양식 지도를 먼저 고치게 한다.
   - **화면 구성은 지도에 `화면:` 이 있을 때 그림으로 쓴다.** 지도 시트(예: Display Screen)에 `화면:`(이름·영역)이 있으면 그 화면의 필터 바·액션·
     결과 테이블을 `#### 화면 1 그림` 아래 `##### 필터 바`(`| 이름 | 필수 |`)·`##### 액션`(`| 이름 |`)·`##### 결과 테이블`(`| 열 |`) 표로 쓴다.
     첫 진입 조회가 Go 버튼(manual)이면 `#### 화면 1 그림` 바로 아래에 `| 항목 | 값 |` 표로 `조회 | Go` 를 적는다(생략하면 자동=live, 필터를 바꾸면 바로 조회).
     **어느 시트에 쓰나:** 목록 조회 앱(List Report)은 화면 한 장(Display Screen 화면 1)에 필터 바·액션·결과 테이블을 그린다. Initial Screen 은 설계자가 요청할 때만
     그린다(예: 단건 진입 앱 — SAP Initial Page floorplan). **Spec 을 만들 때 Initial Screen 절은 기본으로 `해당 없음` 으로 두고, 설계자가 요청하면 그림 절을 넣는다.**
     요청이 없으면 산출물에는 빈 양식이 그대로 남는다. 안 쓰는 시트나 영역(예: 화면 2)은 숨기거나 지우지 않고 그대로 둔다
     (근거: SAP Fiori Design Guidelines 의 List Report 와 Initial Page floorplan 설명. Public Cloud 의 UI 는 Fiori 뿐이라 ALV 를 쓰지 않는다).
     산출이 영역에 셀·병합으로 그려 주므로 사람이 목업을 따로 그리지 않아도 된다(그림 문법·배치는 `form-map.md` "화면 그리기"). SRS 와 사용자에게서 받은
     값만 쓰고, 영역에 다 안 들어갈 만큼 많으면(결과 테이블 열은 열 너비를 1칸으로 줄이고 그래도 넘으면 여러 줄로 나눠 배치해 보고 그래도 행이 모자라면, 행은 바로 산출이 거부한다) 사용자에게 알려 줄이거나 지도의 영역·`칸_수` 를 고치거나 실제 화면 캡처를 쓰게 한다.
     지도에 `화면:` 이 없는 시트에는 그림 절을 쓰지 않는다(양식 밖이라 저장이 막힌다). 화면이 없으면 `#### … 그림` 절을 두지 않는다.
   - **실제 화면 캡처는 지도 `화면:` 에 `캡처:` 가 있을 때 `#### <화면 이름> 캡처` 로 쓴다.** 본문은 그림 한 줄 `![설명](docs/spec/img/<이름>_v<판>.png)` 과 `| 번호 | 설명 |` 표
     (번호는 1부터 연속)뿐이다. 그림 경로는 Spec 파일 기준이 아니라 **저장소 루트 기준**이고, 이미지는 `docs/spec/img/` 에 둔다. 파일 이름 **끝**(확장자 바로 앞)에 이번에 산출할 판(`_v0.2` 등, 변경이력 마지막 Version)을
     붙인다(`화면1_v0.2.png` 는 되고 `화면1_v0.2_최종.png` 는 판 번호가 끝에 없어 멈춘다) — 판이 다르면 산출이 "캡처가 옛 판" 으로 멈추니 Spec 을 새 판으로 올릴 때 캡처도 다시 찍어 새 파일 이름으로 바꾼다. 같은 화면에 `그림` 절도 쓰면 영역이 겹쳐 멈추므로 둘 중 하나만 쓴다
     (지도에서 캡처 영역을 따로 잡았으면 둘 다 가능). 영역에 비해 그림이 너무 커서 50% 미만으로 줄어야 하거나 설명이 설명 칸 행 수보다 많으면 산출이 멈춘다 — 캡처를 필요한 부분만 잘라 찍거나
     사용자에게 알려 지도의 영역을 고치게 한다. 자동으로 화면을 찍는 기능은 아직 없다 — 캡처 파일은 사람이 만들어 저장소에 넣는다(`form-map.md` "화면 캡처").
   - **파일명에 들어가는 항목부터 먼저 묻는다.** 지도 `산출.파일명` 의 `{이름}`
     자리마다 출처(`산출.자리`, 없으면 같은 이름의 칸)를 찾아 그 값을 받는다
     (예: 개발사양서는 개발 ID·Title, 버전은 처음이면 변경이력 0.1). 받은
     값으로 파일명을 만들어 지도 `검사_규칙` 의 filename 패턴(`패턴`/`pattern`)과
     바로 대조하고, 파일 이름에 못 쓰는 문자(`\ / : * ? " < > |`)가 있는지
     본다. 안 맞으면 무엇이 왜 안 맞는지(예: 개발 ID 는 `CO-006-01` 처럼
     `모듈-번호-순번`) 알리고 다시 묻는다. 맞으면 산출될 파일명(예:
     `BW_개발사양서_CO-006-01_예산관리 센터 사용자 필드 추가_v0.1.xlsx`)을
     보여 주고 확인받은 뒤 나머지 항목으로 넘어간다. 이 항목들은 `미정` 으로
     남기지 않는다 — 사용자가 아직 모른다고 하면 남기되, 양식 파일을 만들 수
     없다는 점을 그 자리에서 알린다.
   - 지도의 모든 시트를 담고, 칸·표·서술을 모두 적는다.
   - 해당 없는 시트는 `해당 없음`(시트 단위로만), `자동: true` 칸은 `자동`,
     `예시` 값은 옮기지 않는다.
   - 모르는 값은 추측하지 않고 묻는다. 그래도 없으면 `미정`.
   - `최대_행` 을 넘으면 사용자에게 알린다.
   - 지도를 못 읽거나 형식이 틀리면 통과로 넘기지 않고 멈춰서 알린다. 사용자가
     양식 없이 쓰라고 할 때만 양식 없이 쓴다.
   - 정본 관계: 양식에 칸·표·서술이 있는 내용은 `## 양식 항목` 이 정본이다.
     `## 상세 설계` 에는 같은 내용을 다시 쓰지 않고 "양식 항목 참조" 와 양식에
     자리가 없는 설계만 적는다.
   - 변경이력: 양식의 변경이력 표(예: Title 변경이력, Cover Change History,
     개정이력)는 처음 만들 때 한 행(버전 0.1)을 적는다. 그 뒤에는 Spec 을 고치는 PR 마다 새 버전 행을 더하고
     같은 PR 에서 개발사양서를 다시 산출한다(아래 "고치기" 2단계).
   - DEV 번호(`DEV-001`)와 양식의 개발 ID(예: `CO-006-01`)는 다른 체계다. 둘 다
     적되 섞지 않는다.
   - 양식 xlsx 파일은 작업본이 다 채워진 뒤 아래 "양식 파일 산출" 로 만든다.
6. 진행 원장에 등록한다. 그 프로그램의 `## 개발 건` 표에
   `| DEV-xxx | 내용 | [spec](../../docs/spec/DEV-xxx-<요약>.md) | 담당 |
   대기 |` 행을 추가하고(원장 표 머리의 칸 수에 맞춰 채운다(옛 원장에 `마지막 PR` 칸이 남아 있으면 빈칸으로 둔다)), 2 에서 고른 REQ 번호가 `## 관련 요구사항` 에
   없으면 더한다. 3 에서 `/harness:start` 가 만든 줄을 이어받았으면 행을 새로
   추가하지 않고 그 줄의 Spec 칸만 위 링크로 채운다 — 상태·담당은
   건드리지 않는다.
7. 저장 전에 doc-guard 훅(`pre_write_guard.py`)이 `rules/spec.yaml` 로 파일
   이름과 필수 절을 검사한다. 막히면 사유를 읽고 빠진 절을 채운다. 훅이 죽어
   검사를 못 한 경우에는 통과나 위반이 아니라 검사를 못 했다고 알린다.
8. 마무리를 안내한다. 개발자에게 새 Spec 의 경로를 알려 준다. 안내와 보고에서 번호를 말할 때는
   `DEV-003(판매오더 조회 앱)` 처럼 괄호로 제목을 붙인다(`<이 스킬의 base directory>/../../rules/issue-and-release.md` "REQ·DEV 번호를 말할 때").
   경로·파일명은 그대로 쓴다. 필수 항목이 `미정` 이거나
   `최대_행` 을 넘은 것이 있으면 목록으로 알리고, 이대로는 양식 파일 산출이
   거부된다고 알린다. 양식을 골랐으면 양식 파일로 뽑을지 묻는다(새 Spec 은 묻기만 한다 — 고치는 PR 부터는 "고치기" 2단계대로 매번 산출한다). 개발 결과를
   올리는 PR 은 `/harness:deliver` 로 만든다. 개발이 끝난 뒤의 결과(080 반영 확인, 시험 결과,
   구현하며 확정된 사항)는 Spec 에 적지 않고 `audit/changes/` 기록 파일에 종류 `구현 결과` 로 적는다(#552).
   `docs/spec/` 는 새 Spec 파일을 올릴 때만 위험 경로라 승인자 Approve 가 필요하다(이미 있는 Spec 을 고치는 PR 은 승인 대상이 아니다, #736). 고치면서 새 판 캡처 그림(`docs/spec/img/…_v<판>.png`)이 새로 생겨도 승인 대상이 아니다(#1005) — 그림을 빼거나 옛 판으로 되돌려 승인을 피하라고 권하지 않는다.
   Spec PR 이 병합되면 `/harness:start` 로 개발을 시작한다(개발 PR 은 그 Spec 이 main 에 있어야 시작할 수 있다).

## 고치기 (SRS 가 바뀌었거나 설계가 바뀌었을 때)

설계가 바뀔 때만 Spec 을 고친다. 개발 결과 기록은 이 절이 아니라 `audit/changes/YYYYMMDD-<요약>.md`
(종류 `구현 결과`, `templates/harness/audit-change.md` 틀)에만 적는다. Spec 을 고치는 PR 은 PR 검사상 승인 대상이 아니다(새 Spec 파일만 승인 대상, #736).
예외로 구현하며 쓰는 객체가 바뀌었으면 그것은 설계 변경이라 `## 사용 객체` 를 고친다.

1. 무엇이 왜 바뀌는지와 어느 REQ 가 바뀌었는지 받는다. 고칠 Spec 의 REQ 가 origin/main SRS 에 없으면(옛 Spec 이어도) 고치지 않고
   멈춰 위 "Spec 번호" 의 안내대로 `/harness:srs` 로 REQ 를 올리게 한다(PR 검사도 이런 Spec 변경을 막는다). `/harness:srs` 로
   SRS 를 고쳤다면 그때 남긴 변경 기록(`audit/changes/`)을 근거로 쓴다. 기존 개발의 하위 작업(이슈 제목 끝
   `(DEV-xxx)`)도 새 Spec 을 만들지 않고 그 DEV 의 Spec 을 고친다.
2. 해당 Spec 을 고친다. `## 변경 이력` 에 날짜, 바뀐 내용, 근거가 된 변경
   기록 링크를 한 행 추가한다.
   설계가 바뀌어 쓰는 객체가 달라지면 `## 사용 객체` 표도 함께 고친다. 그 절이 없는
   옛 Spec 이면 표를 넣을지 사용자에게 묻고(선택 절이라 없어도 검사는 통과한다), 넣기로
   하면 모르는 객체는 추측하지 않고 묻는다.
   `## Launchpad 노출` 절이 없는 Spec 이라도 이 개발이 Launchpad 타일로 노출된다면(설계에 앱·카탈로그가
   보이거나 사용자가 말하면) 절을 넣을지 묻는다. 노출이 없으면 넣지 않는다. 절이 있으면 바뀐 노출에 맞게
   표를 고친다.
   `## 권한` 절이 없는 Spec 이라도 이 개발이 데이터를 바꾸는 동작을 가졌다면(설계에 쓰기·전기·삭제가 보이거나
   사용자가 말하면) 절을 넣을지 묻는다. 읽기만 하면 넣지 않는다. 절이 있으면 바뀐 동작에 맞게 표를 고치고,
   `검사 안 함` 으로 바꾸는 결정이면 위와 같이 이유·결정자·날짜를 받는다.
   `## 양식 항목` 이 있으면 바뀐 설계에 맞게 그 값도 함께 갱신한다.
   **양식이 있는 Spec(`## 양식 항목` 이 있다)을 고치는 PR 은 개발사양서를 같은 PR 에서 새 판으로 다시 산출한다**(#1125).
   양식 변경이력 표(Title·Cover 등)에 새 버전 행을 더하고(버전은 0.1 올림, 큰 변경이면 사용자에게 묻는다. 이번 PR 의 설계 변경을
   요약해 담는다) 아래 "양식 파일 산출" 로 그 판 xlsx 를 만들어 함께 올린다. 고객이 개발사양서를 따로 받을 때만 산출하면 Spec 을 고친 뒤
   팀이 보는 xlsx 가 옛 내용으로 남기 때문이다. 같은 브랜치에서 이미 새 판을 만들었으면 버전을 또 올리지 않고 그 판을 다시 산출한다.
   PR 검사(산출물 대조)가 고친 Spec 의 새 판 xlsx 가 PR 에 없으면 「Spec 을 고쳤는데 개발사양서를 다시 산출하지 않음」 으로,
   있는데 Spec 과 다르면 「산출물이 옛 내용」 으로 막는다. 필수 항목이 `미정` 이라 산출이 거부되면 값을 받아 채운다 — PR 검사도 검사 불능으로 멈춘다.
   개발 결과만 남기는 PR 은 Spec 을 고치지 않으므로 산출하지 않는다. 양식이 없는 Spec 은 해당 없다.
3. 이번 변경에 대응하는 변경 기록이 아직 없으면(예: 설계만 바뀌고 SRS 는
   그대로인 경우) `audit/changes/YYYYMMDD-<요약>.md` 를
   `templates/harness/audit-change.md` 틀로 새로 쓴다. 종류는 "설계 변경"
   으로 적는다.
4. 진행 원장은 상태를 그대로 두고, 필요하면 `## 메모` 에 한 줄 남긴다.
5. 마무리를 안내한다. 개발자에게 바뀐 Spec 을 다시 AI 에 넣어 고치라고
   알린다.

## 양식 파일 산출

Spec 을 만들고 사용자가 양식 파일을 원할 때("양식 파일로 뽑아줘", "xlsx 로 만들어줘"), 그리고 양식이 있는 Spec 을 고친 PR 마다
("고치기" 2단계) 쓴다. 작업본 `## 양식 항목` 의 값을 지도의 `템플릿` 복사본에
채워 `산출.폴더` 에 `산출.파일명` 으로 만든다. 서식·병합 셀·그림·다른 시트는
그대로 두고 값만 바꾼다(지도 `화면:` 영역에 `#### … 그림` 을 그릴 때만 그 영역에 서식·병합을 더한다). 양식이 없는 Spec 에는 쓰지 않는다.

```bash
uv run --no-project python "${CLAUDE_PLUGIN_ROOT}/hooks/run_engine.py" export --spec docs/spec/DEV-001-<요약>.md --root "$(git rev-parse --show-toplevel)"
```

Bash·PowerShell 도구 어느 쪽에서든 같은 한 줄이다(Windows Git Bash 에서도 같다). 엔진 판은 플러그인 판과 같은 태그(`v{version}`)이고
`run_engine.py` 가 `engine_spec.py` 로 정해 `uvx` 를 부른다(`DOC_GUARD_ENGINE` 이 있으면 그것이 우선). 판을 정하지 못하면(uv 가 없거나
플러그인 설치가 깨짐) 래퍼가 `확인 불능: …` 사유를 stderr 에 내고 종료코드 2 로 끝난다. 그러면 거기서 멈춰 사유를
알리고 "산출 불능" 이라고 말한다. `@main` 이나 다른 판으로 대신 받지 않는다. 판을 `$( )` 로 따로 구해 `uvx --from` 에 넣는 식으로 풀어 쓰지 않는다.
양식이 여럿이면 모두 만들고, 하나만 만들려면 `--form <양식 이름 또는 지도 파일 경로>` 를 더한다
(`--form Backlog` 와 `--form templates/forms/Backlog.yaml` 은 같다. 경로는 `--root` 기준 상대 또는 절대이고
`templates/forms/` 안의 지도 파일이어야 한다. 없는 파일이면 종료코드 2). 같은 이름 산출 파일이 이미 있으면
엔진이 그 파일이 `origin/main` 에 있는지 본다 — 없으면(이 브랜치에서 만든 판) 같은 버전으로 다시 산출하고
결과 JSON 에 `replaced: true` 가 붙는다. 엔진은 fetch 하지 않으므로 산출 전에 `/harness:sync` 나 `git fetch origin` 으로
`origin/main` 을 최신으로 맞춘다. 새 판이면 이 fetch 를 산출 전에 꼭 한다 — 화면 그림(`#### … 그림`)이 있으면 엔진이 `origin/main` 의 같은
Spec 과 비교해 바뀐 화면 항목에 번호·색을 자동으로 표시하고 지도 `변경:` 의 변경 내용 표를 채운다(`form-map.md` "화면 변경 표시").
"지난 판과 비교하지 못했다" 로 멈추면(검사 불능, 통과 아님) `git fetch origin` 뒤 다시 산출한다. 결과는
stdout 의 JSON 한 줄이다. stdout 이 JSON 으로 읽히지 않으면(uvx 실패, 엔진 못 받음 등)
종료코드와 무관하게 "산출 불능" 이라고 알린다. 거부(rejected)로 취급하지 않고 통과로도 넘기지 않는다.

- `status: ok` (종료코드 0) — `files` 의 경로를 알린다. 엑셀로 한 번 열어
  서식이 양식대로인지 확인하라고 사용자에게 권한다. 이 확인은 사람 몫이다.
  `warnings` 가 있으면 항목별 내용을 그대로 사용자에게 보여 준다(예: 해당 없음 시트에 템플릿
  샘플 그림·셀이 남아 있다, 제어 문자를 지웠다). 지도 밖 샘플은 산출이 지우지 않으므로
  지도의 `비우기`·`그림_지우기` 로 지운다. 지도에 `견본_검사: true` 가 있으면 남은 견본은 경고가 아니라 거부(`problems` 의 `type: leftover-sample`)다 — 빈 양식 만들기로 템플릿을 비우거나, 고정 문구면 지도 `유지:` 에 넣게 한다(`form-map.md` "남은 견본 검사"). `type: leftover-review` 경고(머리글·바닥글, 직접 적은 드롭다운 목록)는 통과가 아니니 사람이 확인하게 한다. `#### 화면 N 그림` 이 영역을 넘어 거부되면(`problems` 에 넘친 항목) 항목을 줄이거나 지도의 영역을 넓히게 한다(빈 양식 만들기: `form-map.md` 의 `checker.blank_template`). `rejected`·`error` 에서도 `warnings` 는 보여 준다.
- `status: warning` (3) — 파일은 만들었지만 표 값이 양식의 드롭다운 목록 밖이거나(`type: dropdown`), 허용 값을 읽지 못해
  검사하지 못한 열이 있다(`type: dropdown-unchecked` — 통과가 아니니 그렇다고 알린다). `warnings` 의 `type: dropdown`
  항목(행·열·값·허용 값)을 그대로 보여 주고 허용 값 중에서 고치게 한다. 고친 뒤 다시 산출하려면 방금 만든 파일을
  (아직 커밋 전이면) 지우거나 `--check` 로 먼저 확인한 뒤 산출한다.
  pptx 지도(`템플릿` 이 .pptx)의 산출은 `type: layout-unchecked` 경고만 있으면 이 항목(3)이어도 위처럼 고쳐 다시 산출하는 일이 아니다 —
  산출은 됐고, 글 넘침·겹침·그림 위치는 화면 없이 확인하지 못했다(검사 불능, 통과 아님). 파일 경로와 함께 그렇게 알리고 PowerPoint 로 열어
  쪽마다 사람이 확인하게 한다. `format-merged`·`animation-removed`·`pages-split`·`slide-dropped` 경고도 항목대로 그대로 보여 준다.
  `est-overflow`·`toc-wrap`·`toc-misaligned`(글 칸 넘침·목차 어긋남 추정, #1124)이 있으면 글을 줄일 일이 남은 것이다 — 매뉴얼 스킬의 "산출" 대로 한다.
- `status: rejected` (1) — 아무 파일도 만들지 않았다. `problems` 의 양식·시트·항목·
  사유를 그대로 보여 주고 작업본을 고친 뒤 다시 돌린다. 값을 추측해 채우지 않고
  모르는 값은 사용자에게 묻는다. 같은 이름 파일이 이미 있어 거부된 것이면 아래 "버전 올리기".
  사유가 "main 에 있는 판인지 판단하지 못해" 이면(git 없음·origin/main 못 읽음) 검사 불능이다 — fetch 한 뒤 다시 한다.
- `status: error` (2) — 작업본·지도·템플릿을 읽지 못했거나 작업본이 지도에 없는 것을
  가리키거나(양식 밖 항목을 모두 모아 알린다 — 작업본을 지도의 이름으로 고친다), 경로가 저장소 밖이거나, 예상하지 못한 오류가 났다. 산출하지 못했다고
  알리고 `problems` 의 원인을 보여 준다. 통과로 넘기지 않는다.

**버전 올리기.** main 에 이미 있는 판은 덮어쓰지 않고 지우지도 않는다(거부 사유 "main 에 이미 있는 판이다").
이 브랜치에서 만든 판(origin/main 에 없음)은 버전을 올리지 않아도 그대로 다시 산출된다. Spec 을 고치는 PR 은
작업본의 양식 변경이력 표(예: Change History, 변경이력, 개정이력)에 행을 더해 새
버전으로 올린 뒤(이번 PR 의 설계 변경을 요약해 이 행에 담는다. Spec `## 변경 이력` 에는 같은 PR 에서 이미 적었으므로 다시 적지 않는다) 다시 산출한다. 파일
이름의 `v<버전>` 은 그 표의 마지막 행에서 오므로 새 파일이 만들어지고 이전 판은 남는다.

**검사는 이 스킬이 하지 않는다.** 저장 전 훅은 xlsx 같은 바이너리를 못 보므로 산출한
파일의 검사(파일 이름, 필수 시트, 표 머리글)는 PR 을 열 때 Actions(doc-guard)가
맡는다. 산출 성공은 doc-guard 통과가 아니다.

## 저장 전 검사

`docs/spec/` 아래 파일을 쓰거나 고칠 때마다 doc-guard 훅이 `rules/spec.yaml`
로 파일 이름(`DEV-\d{3,}-<요약>.md`)과 필수 절을 검사한다. 검사를 통과하지
못하면 저장이 막히고 사유가 나온다 — 그 사유대로 고친다.
