# #1113 훅 시험이 Windows CI 에서 실제 winget 설치를 시도해 시간 초과

## 증상
- run 49049210350(Windows): `test_origin_main_합치다_충돌이_나면_되돌리고_충돌_파일을_알린다` 가 60초 제한에 걸림(그 시험 99초).
- 통과한 실행(49052148653)에서도 세션 시작 훅 시험이 Windows 에서 11~20초(Mac 1.3초).

## 원인
- checker.yml 은 gitleaks 를 PATH 에 두지 않고 `GITLEAKS_BIN` 으로만 준다.
- Windows 에서 훅 시험이 `session-start-sync.sh` → `ensure-tools.sh` 를 돌리면 gitleaks 가 없다고 보고 진짜 `winget install --id Gitleaks.Gitleaks` 를 `--scope user` 와 범위 없이 두 번 부른다(한 번 최대 90초).
  실패 기록(`$HOME/.claude/harness/tool-install-failures`, 24시간)이 남기 전에 병렬 작업자(-n auto)들이 같은 길을 탄다.

## 재현(Mac)
- `HARNESS_FAKE_UNAME=MINGW64_NT`, gitleaks 없는 PATH, 5초 걸리고 실패하는 가짜 winget: 훅 12초, winget 두 번 호출.
  실패 기록이 남은 두 번째 실행은 0초.

## 고침
- `checker/tests/conftest.py` 에 autouse fixture `_no_auto_install` — 시험 전체 기본 `HARNESS_NO_AUTO_INSTALL=1`.
  설치를 시험하는 `test_ensure_tools.py` 는 자기 환경에서 이 값을 지운다(그대로 통과).

## 같이 고친 것: 세션 시작 PR 블록 시험의 고정 시간 판정
- `test_session_pr_block.py` 의 rc124 시험이 로컬에서 훅 시험 8개 파일을 -n auto(15작업자)로 함께 돌리면 main 에서도 3번 중 2번
  `elapsed < 15` 로 실패(16.9초, 18.8초).
- 원인: 부하가 없으면 훅 앞단은 약 2초인데, 병렬 부하에서는 프로세스 기동이 느려져 이 파일의 모든 시험에서 훅이 12~22초로 늘었다
  (엔진을 부르지 않는 fetch 실패 시험도 18초). 훅이 엔진을 기다린 것이 아니라 "15초" 라는 고정 시간이 기계 상태에 달려 있었다.
- 고침: 가짜 엔진이 `release` 파일이 생길 때까지 끝나지 않게(`hold`) 하고 시간 비교를 없앴다. 훅이 엔진을 기다리면 훅이 끝나지 않아
  시험이 실패한다. 확인: 훅의 백그라운드 `&` 를 지운 변이로 `test_pr_block_does_not_wait_for_engine` 이 시간 초과로 실패했다.
  고친 뒤 같은 부하 실행 3번 모두 통과.
