# #1164 공식 SAP 경로만 쓰는 프로젝트에서 커뮤니티 ADT MCP 도구 막기

## 왜
사용자 결정(2026-12-29): SAP 가 정한 공식 방법이 아닌 길은 팀원이 쓰지 못해야 한다. 옛 커뮤니티 연결은 관리자 시험 때만 쓴다.
12/29 까지는 public-cloud 의 커밋된 `.mcp.json` 에 커뮤니티 서버가 있고 훅은 그 쓰기 도구만 티어로 봐서, RAP 시험 객체 삭제(`deleteObject`)가
막힘 없이 됐다.

## 고침
- `adt_tiers.py`: `official_only`(선택, 불) 를 읽고 `decide_official_only` 로 판정. `servers` 에 있는 서버의 `abap_` 아닌 도구는 거절,
  `HARNESS_ALLOW_COMMUNITY_ADT=1` 이면 통과.
- 새 훅 `community_adt_guard.py`(매처 `mcp__.*`): 파일이 없거나 해당 서버가 아니면 바로 통과. 파일이 깨졌으면 글자에 `official_only` 와
  그 서버 이름이 함께 있을 때만 막는다. uv 가 없으면 `official_only: true` 인 프로젝트에서만 막는다(다른 MCP 도구를 다 막지 않게).
- scaffold 예시·README·sap-handoff·길잡이.

## 남은 일
public-cloud: `env/adt-tiers.yaml` 에 `official_only: true`, `.mcp.json` 의 커뮤니티 서버를 개인 범위로 옮기기(하네스 릴리즈 뒤).
