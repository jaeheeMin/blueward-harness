# #1108 /harness:update 가 user 범위 설치도 갱신

## 재현 (2026-12-13, Mac)

- `installed_plugins.json`: user 항목 0.10.349, public-cloud project 항목 0.12.0(직전 `/harness:update` 가 project 만 올림).
- public-cloud 에서 새 세션(`claude -p`)의 SessionStart 안내와 `${CLAUDE_PLUGIN_ROOT}` 가 0.10.349 였다.
- `claude plugin update harness@blueward-harness --scope user` 뒤 새 세션은 0.12.0 을 실었고, 0.12.0 에만 있는 adt-vscode 연결 확인 문구가 나왔다.
- `/reload-plugins` 직후에는 0.12.0 으로 보였다. 껐다 켜면 user 쪽이 실렸다.
- 공식 문서는 두 범위에 다 설치됐을 때 어느 설치본이 실리는지 적지 않았다. user 가 먼저인지, 목록의 첫 항목이 먼저인지는 이 재현으로 가리지 못했다.

## 바꾼 것

- `installed_version.py`: user 항목이 있으면 `user_state`(current·stale·unknown)를 낸다. project 우선이라는 짐작 문장을 재현 결과로 고쳤다.
- update 스킬: `user_state` 가 `stale` 이면 `state` 와 상관없이 갱신으로 가고, project 갱신 뒤 `--scope user` 갱신도 한다. user 설치를 새로 만들지는 않는다.
- README 두 곳과 길잡이의 터미널 설치 안내를 `--scope project` 로 맞췄다(Desktop 안내는 이미 project).
