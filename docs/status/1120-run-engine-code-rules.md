# #1120 세션이 SAP 수정 1단계 검사기(code_rules)를 run_engine 으로 부르게 (2026-12-13)

## 배경
public-cloud `.claude/rules/abap-src.md:28` 수정 순서 1단계는 "harness 검사기를 통과시키고, 바꿀 코드를 사용자에게 보여 준다" 이다.
12/13 웹 콘솔 전체 흐름 시험(public-cloud#906)에서 세션이 `run_engine.py code_rules` 를 불렀으나 MODULES 에 없어
"부를 수 있는 엔진 모듈이 아니다" 로 거절됐고, 그 PC 에 있던 하네스 사본으로 `python -m checker.code_rules` 를 돌려 넘어갔다.
팀원 PC 에는 사본이 없다. 080 에 쓰는 순간에는 `mcp_source_guard.py` 가 같은 엔진으로 막으므로 안전 구멍은 아니었다.

## 한 것
| 파일 | 내용 |
|---|---|
| `plugins/harness/hooks/run_engine.py` | MODULES 에 `code_rules` |
| `plugins/harness/console/safe_tools.json` | `harness_modules.code_rules`: `--json` 과 작업 폴더 안 경로(최대 50개)만 읽기로 판정 |
| `plugins/harness/README.md` | 코드 규칙 절에 초안 미리 검사 명령(`run_engine.py code_rules --json <초안>`)과 종료 코드 |
| `plugins/harness/console/whats_new.d/1120.json` | 새 소식 |
| `checker/tests/test_run_engine.py` | 가짜 uvx 가 이 저장소 엔진을 실제로 돌려, 한글·공백 경로의 통과·위반 초안에서 JSON summary 와 종료 코드(0·1)를 확인 |
| `checker/tests/test_web_console_risk.py` | `run_engine.py code_rules` 가 작업 폴더 안이면 safe, 밖 경로·목록 밖 옵션·변수는 묻는지 |

## 판단
- `checker/code_rules.py` 의 `main` 은 argparse 로 `--json` 과 경로만 받고, 결과를 stdout JSON 으로만 낸다(파일을 쓰지 않는다).
  훅(`mcp_source_guard.py`·`pre_write_guard.py`)도 `uvx --from <판> python -P -m checker.code_rules --json <파일>` 로 같은 꼴로 부른다.
  그래서 래퍼로 부르는 것과 훅이 080 에 쓰기 직전 판정하는 것이 같은 엔진·같은 판이다.
- 읽기만 하므로 웹 콘솔 읽기 목록에도 넣었다. 넣지 않으면 1단계마다 승인 요청이 떠서 흐름이 끊긴다.
  경로 인자는 다른 읽기 모듈처럼 작업 폴더 밖이면 묻는다.

## 남은 것
- 1단계 문장의 정본은 public-cloud `.claude/rules/abap-src.md` 다. 이 저장소의 스킬·규칙·scaffold 에는 초안 검사를
  지시하는 문장이 없어 고칠 곳이 없었다. public-cloud 쪽에서 1단계에 `run_engine.py code_rules` 경로를 적어야 한다.
- Windows(Git Bash) 실기 시험은 CI(Windows) 의 `test_run_engine.py` 로 대신한다(가짜 uvx 는 `.cmd`).
  팀원 PC 실물 확인은 릴리즈 뒤 한다. 릴리즈 전까지 팀원의 플러그인(stable)에는 이 변경이 없다.

## 실물 확인 (2026-12-14, 웹 콘솔)
- main 의 플러그인으로 콘솔 세션이 public-cloud 에서 `run_engine.py code_rules` 를 돌려 통과했다(파일 1개, 위반 0).
- 그 세션은 승인 카드가 11번 떴다. 대부분은 세션이 하네스 플러그인 경로를 찾느라 친 명령이다. public-cloud `abap-src.md` 1단계에
  경로를 적는 일이 아직 남았다(위 「남은 것」). 한 번은 `cd …;` 로 이은 명령이 `&&` 와 달리 판정 못 함이 된 탓이고,
  `fix/console-pr-card-pending-and-cd-semicolon` 에서 고쳤다(`docs/status/1121-console-flow-follows-start-and-pr.md`).
