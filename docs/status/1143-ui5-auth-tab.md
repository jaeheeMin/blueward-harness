# #1143 UI5 배포 뒤 크롬에 뜬 인증 탭은 직접 닫고, 캡처에서는 reentrance-ticket 을 가리도록 안내

## 실측(2026-12-21~22, Windows, 다른 세션의 시험)
- `npm run deploy`·`fiori undeploy` 때 Chrome 이 열려 「Authentication Successful · You can close this tab now」 가 뜨고 탭이 저절로 안 닫힌다.
  SAP 배포 도구 페이지라 하네스가 고칠 수 없다. 주소창에 `reentrance-ticket` 이 보인다.

## 고침
- `rules/sap-handoff.md`: 「배포 뒤 뜨는 브라우저 탭」 — Claude 가 배포·undeploy 뒤 탭을 닫아 달라고 한 줄 알리고, 이슈·PR·메신저에 올리는
  캡처에 그 탭(주소창)이 들어가지 않게 하라고 함께 알린다.
- spec SKILL 의 Launchpad 순서 중 UI5 배포 단계, manual SKILL 의 캡처 절(캡처 도구는 탭의 화면 영역만 찍어 주소창이 안 들어간다 —
  `manual_capture` 의 `screenshot_png` 는 CDP 로 그 탭 화면만 찍는다. 손으로 찍는 그림만 조심), 길잡이 SAP 탭.
- UI5 배포 절차를 따로 담은 스킬은 없다(Claude 가 프로젝트의 deploy 스크립트를 부른다). 그래서 규칙에 두었다.
