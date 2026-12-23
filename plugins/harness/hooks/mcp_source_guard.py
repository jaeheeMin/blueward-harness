"""MCP ADT 도구로 SAP 오브젝트에 바로 쓰거나 이름을 새로 붙이는 경로에도 공통
개발 규칙(CR-001, CR-002, CR-003, CR-007)을 건다(#60, #61, #81).

Claude 가 ADT MCP 서버(예: npm `mcp-abap-abap-adt-api`)의 도구로 오브젝트에 바로
쓰거나 리팩토링으로 새 이름을 붙이면 Write/Edit 도구를 거치지 않으므로
`pre_write_guard.py` 가 이 경로를 보지 못한다. 이 훅은 `hooks.json` 의
`PreToolUse` 매처로 그 호출들을 가로채, 같은 `checker.code_rules` 엔진으로
검사한다. 매처가 서버 이름에 매이지 않으므로 이 스크립트도 어떤 MCP 서버가
불렀는지 신경 쓰지 않는다 — 도구 이름 끝(마지막 `__` 뒤)으로만 갈래를 나눈다.

**테넌트 판정(#148).** 코드 규칙 검사 앞에 `adt_tiers.py` 의 판정이 먼저 돈다 —
프로젝트의 `env/adt-tiers.yaml` 에서 `writes_allowed: false` 인 서버의 `write_tools`
도구는 거절, `data_tools`(기본 `tableContents`, `runQuery`)는 사용자에게 되묻는다
(`ask`). 파일이 없으면 쓰기 도구는 아래 코드 규칙만, 데이터 도구는 되묻기만 한다.
파일이 있는데 읽지 못하면 거절한다. 테넌트 판정을 통과한 호출만 아래 두 갈래로
간다. 서버 이름은 이 판정에서만 쓰고, 아래 갈래는 여전히 도구 이름 끝으로만 나눈다.

**두 갈래.**

1. `setObjectSource` — 코드 본문(`source`)을 통째로 검사한다(#60). 엔진이
   아는 규칙을 전부 본다 — 지금은 CR-001, CR-002, CR-003(SELECT *, ABAP),
   CR-007(빈 CATCH, ABAP)이다(#81). 규칙이 늘어도 이 경로는 고치지 않는다 —
   `checker.code_rules` 가 `code_checks.yaml` 을 보고 언어에 맞는 규칙을
   알아서 고른다(CLAUDE.md 원칙 2).
2. `renamePreview`, `renameExecute`, `extractMethodPreview`,
   `extractMethodExecute`, `createObject` — 리팩토링/생성이 새로 붙이는
   **이름**만 검사한다(#61). 이 도구들은 기존 코드를 옮기거나 이름만 바꿀 뿐이고
   이름 하나짜리 텍스트에는 반복문도 SELECT 문도 CATCH 블록도 있을 수 없으므로,
   CR-002/CR-003/CR-007 의 대상이 아니다 — **CR-001 만** 본다(`_filter_report_to_rules`).
   `extractMethodExecute` 만 예외적으로 이름 필드가 따로 없다 — 새 메서드 이름은
   `refactoring.affectedObjects[].textReplaceDeltas[].contentNew` 안의 ABAP
   코드 조각에만 있어서, 그 조각들을 이어 붙여 검사한다.

**공식 ADT MCP(#1101).** SAP 공식 ADT MCP 서버의 도구(이름이 모두 `abap_` 로 시작)도 매처가 잡는다.
어떤 도구가 쓰기·데이터·늘 막는 도구인지는 `env/adt-tiers.yaml` 의 `write_tools`·`data_tools`·
`deny_tools` 에서 읽고, 쓰기 허용은 서버 이름이 아니라 도구 입력의 `destination` 으로 판정한다
(`adt_tiers.py`). 코드 규칙은 두 도구에 건다 — `abap_object_create` 는 `objectContent`(JSON 글자)의
`name` 을 `createObject` 처럼 CR-001(과 이름 규칙)으로, `abap_object_edit_file` 은 바꾸기를 적용한 뒤
소스로 본다(아래 `_handle_official_edit` 앞 주석: 저장소 `src/` 의 같은 파일에 적용해 전체를 검사하고,
만들 수 없으면 newString 조각만 검사한 뒤 사람에게 되묻는다).

**개발 표준 이름 규칙(#943).** 프로젝트에 `conventions/naming.yaml` 이 있으면 `createObject` 와
`renameExecute`·`renamePreview` 는 CR-001 을 통과한 새 이름을 `checker.naming_rules`(엔진, uvx)로 한 번 더
본다. 파일이 없으면 이 검사를 하지 않는다(엔진도 부르지 않는다). 종류는 createObject 의 `objtype`, 이름
바꾸기의 `adtObjectUri.uri` 에서 얻되 `oldName` 이 그 객체 이름과 같을 때만 본다(메서드·변수 이름
바꾸기는 건너뛴다). 엔진 실패나 검사 불능은 거절한다.

**입력 모양.** #61 조사로 확인한 각 도구의 `tool_input` 모양:

| 도구 | 새 이름 위치 | 형태 |
|---|---|---|
| `setObjectSource` | `objectSourceUrl` + `source` | 문자열 |
| `renamePreview` | `renameRefactoring.newName` | 객체(방어적으로 JSON 문자열도 받는다) |
| `renameExecute` | `refactoring.newName` | 객체(방어적으로 JSON 문자열도 받는다) |
| `extractMethodPreview` | `proposal` 을 JSON.parse 한 `.name` | JSON 문자열(방어적으로 객체도 받는다) |
| `extractMethodExecute` | 이름 필드 없음 — `refactoring` 을 JSON.parse 한 `.affectedObjects[].textReplaceDeltas[].contentNew` | JSON 문자열(방어적으로 객체도 받는다) |
| `createObject` | `name` | 문자열 |
| `deployUi5App` | `name` (`sourceDir` 내용은 검사 안 함) | 문자열 |
| `undeployUi5App` | `name` (삭제할 BSP 이름) | 문자열 |
| `publishBusinessCatalog` | `name` | 문자열 |
| `abap_object_create`(공식) | `objectContent` 를 JSON.parse 한 `.name` | JSON 문자열(방어적으로 객체도 받는다) |
| `abap_object_edit_file`(공식) | 이름 없음 — `objectIdentifier` + `oldString`·`newString`·`replaceAll` | 객체 + 문자열 |

모양이 예상과 다르면(필드가 없거나, JSON 파싱이 안 되거나, 이름이 빈 문자열이거나
문자열이 아니면) 검사 불능으로 거절한다(CLAUDE.md 원칙 7) — 짐작해서 통과시키지
않는다.

**`setObjectSource` 의 언어 판별.** `objectSourceUrl` 은 파일 확장자가 없는 ADT
REST 경로다(`.../source/main` 처럼 끝난다). `checker.code_rules` 는 파일
확장자로 언어를 정하므로, 이 경로가 어떤 언어인지는 URL 패턴으로 먼저 판별해야
한다. 그 매핑은 `mcp_object_source_map.json` 데이터로 둔다(CLAUDE.md 원칙 2) —
코드에 조건문을 늘어놓지 않는다. 목록에 없는 패턴은 "판별 못 함" 으로 보고
통과시키지 않는다 — 잘못 짚은 매핑으로 아무것도 안 보면서 통과하는 것보다, 새
패턴이 나올 때마다 검사 불능으로 드러나 매핑을 넓히게 하는 편이 안전하다. 이름만
보는 나머지 다섯 도구는 모두 ABAP 리팩토링/생성 도구라 언어 판별 없이 `.abap`
로 고정한다.

**엔진.** 판정은 `pre_write_guard.py` 의 코드 검사 경로와 같은 `checker.code_rules`
를 `uvx` 로 부른다(엔진 import 금지, #12 사정과 동일). 이 파일도 `pre_write_guard.py`
와 같은 이유로 stdlib 만 쓴다 — 훅은 `uv run --no-project` 로 실행되어 프로젝트
의존성(pyyaml 등)이 없다. 그래서 URL 매핑도 YAML 이 아니라 표준 라이브러리
`json` 으로 읽을 수 있는 JSON 으로 둔다.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

# 스크립트로 실행되면 이 폴더가 sys.path 맨 앞이라 바로 import 되지만, 다른 방식으로
# 불려도 같은 폴더의 모듈을 찾게 한다.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import adt_activation  # noqa: E402
import adt_tiers  # noqa: E402
import adt_vscode  # noqa: E402

import console_block  # noqa: E402
import engine_spec as _engine_spec  # noqa: E402

_PAYLOAD: dict | None = None  # 막을 때 웹 콘솔에 알리려고 훅 입력을 기억해 둔다(#650)

# 엔진을 실행할 시간. `pre_write_guard.py` 와 같은 이유로 넉넉히 둔다.
ENGINE_TIMEOUT_SECONDS = 110

# 이 매처와 짝이 맞는지 스스로도 한 번 더 확인한다(hooks.json 이 이미 걸러 주지만,
# 이 스크립트가 다른 매처에 잘못 물릴 경우에도 스스로를 지킨다). 그룹 1 이 도구
# 이름 끝(마지막 `__` 뒤)이고, `_main()` 이 이 값으로 갈래를 나눈다.
_TOOL_NAME_RE = re.compile(
    r"^mcp__.*__"
    r"(setObjectSource|renamePreview|renameExecute"
    r"|extractMethodPreview|extractMethodExecute|createObject|deployUi5App|undeployUi5App|publishBusinessCatalog"
    r"|abap_object_edit_file|abap_object_create)$"
)

# 이름만 보는 도구들 중 새 이름이 `{필드}.{키}` 에 있고, 그 필드가 객체 또는 JSON
# 문자열로 올 수 있는 것들(CLAUDE.md 원칙 2 — 도구마다 분기 대신 표로 둔다).
# `createObject` 는 `name` 이 바로 문자열이라 이 표에 없다(따로 다룬다).
_NAME_FIELD_BY_TOOL_KIND = {
    "renamePreview": ("renameRefactoring", "newName"),
    "renameExecute": ("refactoring", "newName"),
    "extractMethodPreview": ("proposal", "name"),
}

# `name` 이 바로 문자열인 도구들(#313). `deployUi5App` 의 `sourceDir` 파일 내용은 UI5 소스라
# 검사하지 않고, `publishBusinessCatalog` 도 이름만 본다.
_DIRECT_NAME_TOOLS = frozenset(
    {"createObject", "deployUi5App", "undeployUi5App", "publishBusinessCatalog"}
)

_URL_MAP_PATH = Path(__file__).with_name("mcp_object_source_map.json")

ALLOW = 0

# 거부 메시지는 "왜 막혔는지" 와 "다음에 할 일" 을 함께 담는다(#113 Hook 거부 메시지에
# 원인과 다음 할 일 함께 안내). `pre_write_guard.py` 의 같은 이름 문구와 맞춘다 —
# Claude 가 스스로 못 하는 일(프로그램 설치)은 "사람이 할 일" 로 밝힌다.
NEXT_ENGINE_FAIL = (
    "다음: 🚨 직접 해 주세요: uv 가 없다면 PowerShell 에서 `winget install --id astral-sh.uv -e` "
    "로 설치한 뒤 Claude Code 를 새 터미널에서 다시 여십시오. 이미 설치돼 있다면 네트워크"
    "(엔진을 처음 받을 때 필요)를 확인하고 같은 작업을 다시 시도하십시오. 계속되면 위 사유를 "
    "붙여 jaeheeMin/blueward-harness 저장소에 이슈로 알리십시오."
)
NEXT_RETRY = (
    "다음: 같은 작업을 한 번 더 시도하십시오. 계속되면 위 내용을 붙여 "
    "jaeheeMin/blueward-harness 저장소에 이슈로 알리십시오(🚨 직접 해 주세요)."
)
NEXT_FIX_INPUT = (
    "다음: Claude 가 이 MCP 호출의 입력을 확인해 올바른 형태로 다시 호출하십시오. 같은 "
    "현상이 계속되면 호출 내용을 붙여 jaeheeMin/blueward-harness 저장소에 이슈로 "
    "알리십시오(🚨 직접 해 주세요)."
)


def allow() -> None:
    sys.exit(ALLOW)


def allow_with_notice(notice: str) -> None:
    """쓰기는 허용하되 경고를 Claude 에게 보여 준다(`pre_write_guard.py` 와 같다, #361)."""
    payload = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "additionalContext": notice,
        }
    }
    json.dump(payload, sys.stdout, ensure_ascii=False)
    sys.stdout.write("\n")
    sys.exit(0)


def deny(reason: str) -> None:
    """쓰기를 막고 사유를 사람과 Claude 에게 보여준다.

    입출력 인코딩은 `main()` 이 시작하자마자 `_force_utf8_io()` 로 한곳에서 못
    박는다(`pre_write_guard.py` 의 #14 대응과 같은 이유).
    """
    payload = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }
    json.dump(payload, sys.stdout, ensure_ascii=False)
    sys.stdout.write("\n")
    console_block.report(_PAYLOAD, "mcp_source_guard", reason)  # 실패해도 조용히 돌아온다
    sys.exit(0)


def engine_spec() -> str:
    """검사 엔진을 어디서 받을지 정한다(#149).

    기본은 플러그인 판(plugin.json version)과 같은 태그 `v{version}` 이다 — 판 계산은
    `engine_spec.py` 한 곳이 한다. `DOC_GUARD_ENGINE` 환경변수를 두면 그것을 `uvx --from`
    에 그대로 넘긴다 — 개발과 테스트가 로컬 체크아웃 경로를 가리켜 네트워크 없이 빠르게
    돌리는 통로다. version 을 읽지 못하면 `@main` 으로 넘어가지 않고 검사 불능으로 막는다.
    """
    try:
        return _engine_spec.engine_spec()
    except _engine_spec.EngineSpecError as exc:
        deny(
            "harness 가 검사 엔진의 판을 정하지 못해 검사할 수 없었습니다.\n"
            f"사유: {exc}\n"
            "확인되지 않는 상태로 통과시키지 않습니다.\n\n"
            "다음: 🚨 직접 해 주세요: 플러그인 설치가 깨졌을 수 있습니다. 플러그인을 다시 설치하거나 "
            "갱신하십시오. 계속되면 위 사유를 붙여 jaeheeMin/blueward-harness 저장소에 이슈로 "
            "알리십시오."
        )


def engine_hint() -> str:
    """엔진을 못 받거나 못 돌렸을 때 사유 문구 앞에 붙일 원인 후보(태그 없음 등)."""
    try:
        return _engine_spec.tag_hint(_engine_spec.engine_spec())
    except _engine_spec.EngineSpecError:
        return ""


# 맵 항목의 "check" 값. 지금은 "none"(코드가 아닌 소스 — 코드 검사 엔진을 부르지 않는다,
# #327)만 안다. 모르는 값이나 suffix 와 check 가 함께/모두 없는 항목은 읽다가 ValueError 로
# 끝나고, main() 이 그것을 거부로 바꾼다(조용히 통과시키지 않는다 — CLAUDE.md 원칙 7).
NO_CODE_CHECK = "none"


def _load_url_patterns() -> list[tuple[re.Pattern[str], str]]:
    raw = json.loads(_URL_MAP_PATH.read_text(encoding="utf-8"))
    patterns: list[tuple[re.Pattern[str], str]] = []
    for item in raw.get("patterns", []):
        regex = item.get("regex")
        suffix = item.get("suffix")
        check = item.get("check")
        unknown = set(item) - {"regex", "suffix", "check"}
        if not isinstance(regex, str) or unknown:
            raise ValueError(f"{_URL_MAP_PATH.name} 항목을 해석할 수 없습니다: {item!r}")
        if check is None and isinstance(suffix, str) and suffix.startswith("."):
            value = suffix
        elif check == NO_CODE_CHECK and suffix is None:
            value = NO_CODE_CHECK
        else:
            raise ValueError(
                f"{_URL_MAP_PATH.name} 항목의 suffix/check 값을 알 수 없습니다: {item!r}"
            )
        patterns.append((re.compile(regex, re.IGNORECASE), value))
    return patterns


def suffix_for_url(url: str) -> str | None:
    """`objectSourceUrl` 을 알려진 언어 확장자(`.abap`, `.cds`)로 바꾼다.

    쿼리스트링을 떼고 URL 디코딩을 한 경로에 패턴을 검색한다 — 인코딩된 경로나
    끝에 `?version=active` 같은 것이 붙어도 판별이 흔들리지 않게 하기 위해서다.
    아는 패턴이 없으면 None(=판별 못 함)이다. 코드가 아닌 소스(UIAD JSON 등,
    맵의 `check: none`)면 `NO_CODE_CHECK` 를 돌려준다 — 확장자는 항상 "." 로 시작하니
    섞이지 않는다.
    """
    # urlsplit 은 줄바꿈·탭을 조용히 떼어 버리므로(`...main` 뒤의 개행이 사라진다) 제어문자·
    # 공백이 든 URL 은 판별하지 않는다.
    if re.search(r"[\x00-\x20\x7f]", url):
        return None
    path = unquote(urlsplit(url).path or url)
    for pattern, suffix in _load_url_patterns():
        if pattern.search(path):
            return suffix
    return None


def format_code_violations(report: dict) -> str:
    """`checker.code_rules` 의 리포트를 사람이 읽을 안내문으로 바꾼다.

    `pre_write_guard.py::format_code_violations` 와 같다 — `harness:allow` 로
    예외 처리된 발견은 보여주지 않는다.
    """
    lines = []
    for entry in report.get("files", []):
        if entry.get("status") != "violation":
            continue
        for f in entry.get("findings", []):
            if f.get("allowed") or f.get("level") == "warn":  # 경고(CR-009)는 막는 이유가 아니다
                continue
            lines.append(
                f"  - [{f.get('rule')}] {entry.get('file')}:{f.get('line')}:{f.get('col')} {f.get('message')}"
            )
            fix = f.get("fix")
            if fix:
                lines.append(f"      고치기: {fix}")
    return "\n".join(lines)


def format_code_warnings(report: dict) -> str:
    """`level: warn` 발견(CR-009)을 안내문으로 바꾼다. 예외 처리된 것은 뺀다."""
    lines = []
    for entry in report.get("files", []):
        for f in entry.get("findings", []):
            if f.get("allowed") or f.get("level") != "warn":
                continue
            lines.append(
                f"  - [{f.get('rule')}] {entry.get('file')}:{f.get('line')}:{f.get('col')} {f.get('message')}"
            )
            fix = f.get("fix")
            if fix:
                lines.append(f"      고치기: {fix}")
    return "\n".join(lines)


def _warning_notice(report: dict) -> str:
    text = format_code_warnings(report)
    if not text:
        return ""
    return (
        "harness 경고(막지 않음): 공통 개발 규칙 경고가 있습니다(conventions/common.md).\n"
        + text
        + "\n의도한 것이면 `METHOD` 줄이나 바로 위 줄에 `harness:allow CR-009 <이유와 결정자>` 를 남기십시오."
    )


def _engine_command(staged: Path) -> list[str]:
    """검사 엔진을 부르는 명령을 짓는다. `setObjectSource` 경로와 이름만 보는
    경로가 함께 쓴다(설계: "엔진 호출은 같은 훅에서 공유한다")."""
    return [
        "uvx", "--from", engine_spec(), "python", "-P", "-m", "checker.code_rules",
        "--json", str(staged),
    ]


def _check_code(url: str, content: str, suffix: str, tool: str = "setObjectSource",
                label: str = "objectSourceUrl") -> None:
    """공통 개발 규칙(CR-001, CR-002, CR-003, CR-007)을 MCP 로 쓰려는 코드에 적용한다.

    `pre_write_guard.py::_check_code` 와 같은 구조다. 다른 점은 검사 대상이 디스크
    파일이 아니라 MCP 호출의 `source` 문자열이라, 임시 파일 이름을 원래 경로가
    아니라 판별한 언어의 확장자로 직접 짓는다는 것뿐이다. `allow()`/`deny()` 는
    `sys.exit` 로 끝나므로 이 함수는 값을 돌려주지 않는다.
    """
    with tempfile.TemporaryDirectory(prefix="doc-guard-mcp-") as tmp:
        staged = Path(tmp) / f"mcp_source{suffix}"
        staged.write_text(content, encoding="utf-8")

        cmd = _engine_command(staged)
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        try:
            done = subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8", env=env,
                timeout=ENGINE_TIMEOUT_SECONDS,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            deny(
                "harness 가 공통 개발 규칙 검사 엔진을 받거나 실행하지 못해 이 MCP 쓰기를 "
                "확인할 수 없었습니다.\n"
                f"{label}: {url}\n"
                f"사유: {exc}\n"
                "확인되지 않는 상태로 통과시키지 않습니다.\n\n"
                + engine_hint()
                + NEXT_ENGINE_FAIL
                + " 로컬에서 개발·테스트 중이라면 DOC_GUARD_ENGINE 환경변수로 엔진 경로를 "
                "지정할 수 있습니다."
            )

    if done.returncode == 0:
        try:
            ok_report = json.loads(done.stdout)
        except json.JSONDecodeError:
            allow()
        for entry in ok_report.get("files", []):
            entry["file"] = url
        notice = _warning_notice(ok_report)
        if notice:
            allow_with_notice(notice)
        allow()

    try:
        report = json.loads(done.stdout)
    except json.JSONDecodeError:
        deny(
            "공통 개발 규칙 검사기의 출력을 해석하지 못했습니다.\n"
            f"{label}: {url}\n"
            f"{(done.stderr or done.stdout or '').strip()[:500]}\n"
            "확인되지 않는 상태로 통과시키지 않습니다.\n\n"
            + engine_hint()
            + NEXT_RETRY
        )

    # 리포트의 file 은 임시 스테이징 경로다. 사람에게는 원래 objectSourceUrl 을 보여준다.
    for entry in report.get("files", []):
        entry["file"] = url

    if done.returncode == 1:
        deny(
            f"harness: 이 MCP 쓰기({tool})가 공통 개발 규칙을 어겼습니다"
            "(conventions/common.md).\n"
            f"{label}: {url}\n\n"
            + format_code_violations(report)
            + "\n\n다음: Claude 가 위 항목을 고쳐 다시 쓰십시오. 정말 예외라면 같은 줄이나 "
              "바로 위 줄에 주석으로 `harness:allow CR-00N <이유>` 를 남기고 다시 쓰십시오."
            + (("\n\n" + _warning_notice(report)) if format_code_warnings(report) else "")
        )

    if done.returncode == 2:
        reasons = [f.get("reason", "") for f in report.get("files", []) if f.get("status") == "error"]
        deny(
            "공통 개발 규칙 검사기가 이 MCP 쓰기의 코드를 읽지 못했습니다.\n"
            f"{label}: {url}\n"
            + "\n".join(r for r in reasons if r)
            + "\n확인되지 않는 상태로 통과시키지 않습니다.\n\n"
            "다음: 위 사유가 코드 내용(문법, 인코딩)의 문제라면 Claude 가 고쳐 다시 쓰십시오. "
            "그렇지 않으면 같은 작업을 한 번 더 시도하고, 계속되면 위 내용을 붙여 "
            "jaeheeMin/blueward-harness 저장소에 이슈로 알리십시오(🚨 직접 해 주세요)."
        )

    # 0, 1, 2 는 checker.code_rules 가 약속한 종료코드다. 그 밖은 계약에 없다.
    deny(
        f"공통 개발 규칙 검사기가 알 수 없는 종료코드({done.returncode})로 끝나 이 MCP "
        "쓰기를 확인할 수 없었습니다.\n"
        f"{label}: {url}\n"
        "확인되지 않는 상태로 통과시키지 않습니다.\n\n"
        + NEXT_RETRY
    )


def _parse_json_or_dict(value: object) -> dict | None:
    """MCP 도구 입력이 이미 파싱된 객체로도, JSON 문자열로도 올 수 있어(#61 조사) 둘
    다 방어적으로 받는다. 그 밖의 모양이거나 JSON 이 객체가 아니면 None(=판별 못
    함)이다."""
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return None
        return parsed if isinstance(parsed, dict) else None
    return None


def _filter_report_to_rules(report: dict, keep_rules: set[str]) -> bool:
    """리포트에서 `keep_rules` 에 없는 규칙의 발견을 지운다.

    이름만 보는 경로(rename*, extractMethodPreview, createObject, extractMethodExecute)
    는 CR-002(반복문 안 DB 조회)의 대상이 아니다 — 이름 하나짜리 코드나 옮기기만
    하는 코드 조각에는 반복문 판정이 의미가 없다. 엔진이 그래도 다른 규칙을 얹어
    내더라도 여기서 걸러 이 경로 밖의 규칙으로 막지 않는다. `report` 를 제자리에서
    고치고, 필터링 뒤에도 예외 처리되지 않은 위반이 남아 있으면 True 를 돌려준다.
    """
    still_violation = False
    for entry in report.get("files", []):
        kept = [f for f in entry.get("findings", []) if f.get("rule") in keep_rules]
        entry["findings"] = kept
        has_violation = any(not f.get("allowed") and f.get("level") != "warn" for f in kept)
        entry["status"] = "violation" if has_violation else "pass"
        if has_violation:
            still_violation = True
    return still_violation


def _run_engine_and_get_violations(
    tool: str, content: str, suffix: str, context: str, on_clean=None
) -> dict:
    """스테이징한 코드를 엔진으로 검사한다.

    통과(0)면 여기서 끝낸다(`allow()`) — 그 전에 `on_clean` 이 있으면 부른다(이름 규칙, #943). 엔진을 못 받거나 실행하지 못했거나
    (`OSError`/타임아웃), 출력을 해석하지 못했거나, 종료코드가 2(검사 불능)이거나
    0/1/2 어디에도 없으면 여기서 끝낸다(`deny()`) — `_check_code` 와 같은 fail-closed
    (CLAUDE.md 원칙 7). 위반(1)일 때만 리포트를 돌려줘 호출부가 규칙별로 다시
    걸러 판정하게 한다(이름/코드 조각 경로는 CR-001 만 본다, `_filter_report_to_rules`).

    `context` 는 실패 메시지에 넣을 한 줄 설명이다(예: "새 이름: 주문번호").
    """
    with tempfile.TemporaryDirectory(prefix="doc-guard-mcp-") as tmp:
        staged = Path(tmp) / f"mcp_source{suffix}"
        staged.write_text(content, encoding="utf-8")

        cmd = _engine_command(staged)
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        try:
            done = subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8", env=env,
                timeout=ENGINE_TIMEOUT_SECONDS,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            deny(
                f"harness 가 공통 개발 규칙 검사 엔진을 받거나 실행하지 못해 이 MCP 쓰기"
                f"({tool})를 확인할 수 없었습니다.\n"
                f"{context}\n"
                f"사유: {exc}\n"
                "확인되지 않는 상태로 통과시키지 않습니다.\n\n"
                + engine_hint()
                + NEXT_ENGINE_FAIL
                + " 로컬에서 개발·테스트 중이라면 DOC_GUARD_ENGINE 환경변수로 엔진 경로를 "
                "지정할 수 있습니다."
            )

    if done.returncode == 0:
        if on_clean is not None:
            on_clean()
        allow()

    try:
        report = json.loads(done.stdout)
    except json.JSONDecodeError:
        deny(
            "공통 개발 규칙 검사기의 출력을 해석하지 못했습니다.\n"
            f"MCP 도구: {tool}\n{context}\n"
            f"{(done.stderr or done.stdout or '').strip()[:500]}\n"
            "확인되지 않는 상태로 통과시키지 않습니다.\n\n"
            + engine_hint()
            + NEXT_RETRY
        )

    if done.returncode == 2:
        reasons = [f.get("reason", "") for f in report.get("files", []) if f.get("status") == "error"]
        deny(
            f"공통 개발 규칙 검사기가 이 MCP 쓰기({tool})의 코드를 읽지 못했습니다.\n"
            f"{context}\n"
            + "\n".join(r for r in reasons if r)
            + "\n확인되지 않는 상태로 통과시키지 않습니다.\n\n"
            "다음: 위 사유가 입력 내용의 문제라면 Claude 가 고쳐 다시 호출하십시오. 그렇지 "
            "않으면 같은 작업을 한 번 더 시도하고, 계속되면 위 내용을 붙여 "
            "jaeheeMin/blueward-harness 저장소에 이슈로 알리십시오(🚨 직접 해 주세요)."
        )

    if done.returncode != 1:
        deny(
            f"공통 개발 규칙 검사기가 알 수 없는 종료코드({done.returncode})로 끝나 이 MCP "
            f"쓰기({tool})를 확인할 수 없었습니다.\n{context}\n"
            "확인되지 않는 상태로 통과시키지 않습니다.\n\n"
            + NEXT_RETRY
        )

    for entry in report.get("files", []):
        entry["file"] = f"{tool} ({context})"

    return report


NAMING_CONFIG = "conventions/naming.yaml"


def _find_naming_config(cwd: object) -> Path | None:
    """작업 폴더에서 위로 올라가며 `conventions/naming.yaml` 을 찾는다(#943). `.git` 폴더에서 멈춘다.

    파일이 없으면 None — 이름 규칙을 검사하지 않는 지금 동작 그대로다. 훅은 pyyaml 이 없어 파일을 읽지
    않고 있는지만 보며, 읽고 판정하는 것은 엔진(`checker.naming_rules`)이 한다.
    """
    start = Path(cwd) if isinstance(cwd, str) and cwd else Path(os.getcwd())
    try:
        start = start.resolve()
    except OSError:
        pass
    for parent in [start, *start.parents]:
        if (parent / NAMING_CONFIG).is_file():
            return parent / NAMING_CONFIG
        if (parent / ".git").exists():
            return None
    return None


# 이름 규칙 종류를 알 수 없는 생성 유형. 펑션 모듈·인클루드는 이름이 그룹 안의 것이라 표준 대상이 아니다.
_NAMING_SKIP_OBJTYPES = frozenset({"FUGR/FF", "FUGR/I"})


def _naming_kind(tool: str, tool_kind: str, tool_input: dict) -> str | None:
    """이름 규칙 검사에 쓸 객체 종류. 알 수 없어 검사하지 않는 경우는 None.

    createObject 는 `objtype`(`CLAS/OC` 등)으로 안다. 못 읽으면 거절한다(설정 파일이 있을 때만 불린다).
    renameExecute·renamePreview 는 `adtObjectUri` 로 종류를 안다. abap-adt-api 의 RenameRefactoringProposal 은
    `{oldName, newName, adtObjectUri: UriParts}` 이고 UriParts 는 `{uri, query, range, hashparms}` 객체다
    (문자열도 방어로 받는다). `uri` 에서 `key_from_url` 로 객체 종류·이름을 얻고, `oldName` 이 그 객체 이름과
    같을 때(대소문자 무시)만 객체 이름 바꾸기로 보고 검사한다. 클래스 이름 바꾸기는 커서가 소스 안이라 uri 에
    `/source/main` 이 붙을 수 있어 URL 모양으로는 거르지 않는다. `oldName` 이 다르면(메서드·변수)
    종류가 없어 건너뛴다. 모양이 낯설면(uri·oldName 없음, 종류 못 얻음) 검사하지 않고 CR-001 만 본다.
    """
    if tool_kind in ("createObject", "abap_object_create"):
        objtype = tool_input.get("objtype" if tool_kind == "createObject" else "objectType")
        if not isinstance(objtype, str) or not objtype.strip():
            deny(
                f"이 MCP 쓰기({tool})의 objtype 이 없거나 문자열이 아니어서 개발 표준 이름 규칙"
                f"({NAMING_CONFIG})을 확인할 수 없습니다.\n확인되지 않는 상태로 통과시키지 않습니다.\n\n"
                + NEXT_FIX_INPUT
            )
        objtype = objtype.strip().upper()
        return None if objtype in _NAMING_SKIP_OBJTYPES else objtype
    if tool_kind in ("renameExecute", "renamePreview"):
        sub_field, _ = _NAME_FIELD_BY_TOOL_KIND[tool_kind]
        parsed = _parse_json_or_dict(tool_input.get(sub_field))
        if not parsed:
            return None
        uri = parsed.get("adtObjectUri")
        if isinstance(uri, dict):
            uri = uri.get("uri")  # abap-adt-api 의 UriParts 는 객체 { uri, query, range, hashparms }
        old_name = parsed.get("oldName")
        if not isinstance(uri, str) or not isinstance(old_name, str):
            return None
        key = adt_activation.key_from_url(uri)
        if key is None or key["type"] == "URL" or old_name.strip().upper() != key["name"]:
            return None  # 종류를 못 얻었거나 oldName 이 객체 이름이 아니다(메서드·변수)
        return key["type"]
    return None


def _check_naming(tool: str, kind: str, name: str, cwd: object) -> None:
    """`conventions/naming.yaml` 의 이름 규칙으로 새 이름을 본다(#943). 위반이면 거절하고, 통과하면 돌아간다.

    엔진을 못 부르거나 검사 불능(설정 오류)이면 거절한다 — 통과로 뭉개지 않는다(원칙 7).
    """
    root = str(cwd) if isinstance(cwd, str) and cwd else os.getcwd()
    cmd = [
        "uvx", "--from", engine_spec(), "python", "-P", "-m", "checker.naming_rules",
        "check", "--type", kind, "--name", name, "--root", root,
    ]
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    try:
        done = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", env=env,
            timeout=ENGINE_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        deny(
            "harness 가 개발 표준 이름 규칙 검사 엔진을 받거나 실행하지 못해 이 MCP 쓰기를 "
            f"확인할 수 없었습니다.\n{kind} 새 이름: {name}\n사유: {exc}\n"
            "확인되지 않는 상태로 통과시키지 않습니다.\n\n"
            + engine_hint() + NEXT_ENGINE_FAIL
        )
    try:
        result = json.loads(done.stdout)
        if not isinstance(result, dict):
            raise ValueError("JSON 객체가 아니다")
    except ValueError:
        deny(
            "개발 표준 이름 규칙 검사기의 출력을 해석하지 못했습니다.\n"
            f"MCP 도구: {tool}, {kind} 새 이름: {name}\n"
            f"{(done.stderr or done.stdout or '').strip()[:500]}\n"
            "확인되지 않는 상태로 통과시키지 않습니다.\n\n"
            + engine_hint() + NEXT_RETRY
        )

    if done.returncode == 0:
        return
    if done.returncode == 1 and result.get("status") == "violation":
        rules = result.get("rules") or []
        how = " 또는 ".join(
            f"{r.get('형식')}" + (f"(최대 {r['최대_길이']}자)" if r.get("최대_길이") else "") for r in rules
        )
        deny(
            f"harness: 이 MCP 쓰기({tool})가 새로 붙이려는 이름이 이 프로젝트의 개발 표준 이름 규칙을 "
            f"따르지 않습니다({NAMING_CONFIG}).\n"
            f"{kind} 새 이름: {name}\n"
            f"이유: {'; '.join(result.get('reasons') or [])}\n"
            f"{NAMING_CONFIG} 의 {kind} 형식은 {how} 입니다.\n\n"
            "다음: Claude 가 표준에 맞는 이름으로 같은 MCP 도구를 다시 호출하십시오. 표준에 없는 "
            "정당한 이름이면 사람이 결정해 그 이름을 같은 파일의 예외 목록에 넣은 뒤 다시 시도하십시오."
        )
    deny(
        "개발 표준 이름 규칙을 확인하지 못했습니다(검사 불능).\n"
        f"MCP 도구: {tool}, {kind} 새 이름: {name}\n"
        f"사유: {result.get('message') or (done.stderr or '').strip()[:300] or '종료코드 ' + str(done.returncode)}\n"
        "확인되지 않는 상태로 통과시키지 않습니다.\n\n"
        f"다음: {NAMING_CONFIG} 을 고쳐야 하는 사유라면 🚨 직접 해 주세요: 이 Project Repository 의 "
        f"{NAMING_CONFIG} 을 고칠 수 있는 담당자가 파일을 고칩니다. 그 밖이면 같은 작업을 한 번 더 시도하십시오."
    )


def _check_name(tool: str, name: str, naming_kind: str | None = None, cwd: object = None) -> None:
    """rename*/extractMethodPreview/createObject 가 새로 붙이려는 이름에 CR-001 만
    적용한다(#61) — 이름 하나짜리 코드에는 CR-002 대상(반복문)이 있을 수 없지만,
    엔진 쪽이 나중에 바뀌어도 흔들리지 않게 방어적으로 걸러 둔다.

    CR-001 을 통과하면 `naming_kind` 가 있을 때 프로젝트 이름 규칙(`conventions/naming.yaml`, #943)도 본다."""
    context = f"새 이름: {name}"
    def check_naming() -> None:
        if naming_kind:
            _check_naming(tool, naming_kind, name, cwd)

    report = _run_engine_and_get_violations(tool, name + "\n", ".abap", context, check_naming)

    if not _filter_report_to_rules(report, {"CR-001"}):
        check_naming()
        allow()

    deny(
        f"harness: 이 MCP 쓰기({tool})가 새로 붙이려는 이름이 공통 개발 규칙을 어겼습니다"
        "(conventions/common.md).\n"
        f"{context}\n\n"
        + format_code_violations(report)
        + "\n\n다음: Claude 가 이름을 영문으로 바꿔 같은 MCP 도구를 다시 호출하십시오."
    )


def _check_extract_method_execute_content(tool: str, content: str) -> None:
    """`extractMethodExecute` 가 반영하려는 코드 조각(`contentNew` 이어붙임)에
    CR-001 만 적용한다(#61) — 옮기기만 할 뿐인 데다 조각이 온전한 오브젝트가
    아니므로 CR-002(반복문 안 DB 조회)는 이 경로의 관할이 아니다."""
    context = "새 메서드 이름은 아래 코드 조각 안에서만 확인할 수 있다"
    report = _run_engine_and_get_violations(tool, content, ".abap", context)

    if not _filter_report_to_rules(report, {"CR-001"}):
        allow()

    deny(
        f"harness: 이 MCP 쓰기({tool})가 반영하려는 코드에 공통 개발 규칙 CR-001 위반이 "
        "있습니다(conventions/common.md). extractMethodExecute 는 기존 코드를 옮기는 "
        "것뿐이라 CR-002(반복문 안 DB 조회)는 여기서 보지 않습니다.\n\n"
        + format_code_violations(report)
        + "\n\n다음: Claude 가 위 이름을 고쳐 다시 시도하십시오. 정말 예외라면 해당 코드 줄이나 "
          "바로 위 줄에 주석으로 `harness:allow CR-001 <이유>` 를 남기고 다시 시도하십시오."
    )


def _extract_name(tool: str, tool_kind: str, tool_input: dict) -> str:
    """rename*/extractMethodPreview/createObject 호출에서 새로 붙이려는 이름을
    뽑는다. 입력 모양이 예상과 다르면(#61 조사, 모듈 docstring 의 표) 검사 불능으로
    거절한다 — 짐작해서 통과시키지 않는다(CLAUDE.md 원칙 7)."""
    if tool_kind == "abap_object_create":
        # 공식 ADT MCP(#1101): objectContent 는 JSON 글자(080 시험: name·description·packageName 등)다.
        parsed = _parse_json_or_dict(tool_input.get("objectContent"))
        name = None if parsed is None else parsed.get("name")
        if not isinstance(name, str) or not name.strip():
            deny(
                f"이 MCP 쓰기({tool})의 objectContent 를 JSON 객체로 해석하지 못했거나 그 안의 name 이 "
                "없거나 빈 문자열이어서 새 이름을 확인할 수 없습니다.\n확인되지 않는 상태로 통과시키지 "
                "않습니다.\n\n" + NEXT_FIX_INPUT
            )
        return name

    if tool_kind in _DIRECT_NAME_TOOLS:
        name = tool_input.get("name")
        if not isinstance(name, str) or not name.strip():
            deny(
                f"이 MCP 쓰기({tool})의 name 이 없거나 빈 문자열이거나 문자열이 아니어서 "
                "새 이름을 확인할 수 없습니다.\n확인되지 않는 상태로 통과시키지 않습니다.\n\n"
                + NEXT_FIX_INPUT
            )
        return name

    sub_field, key = _NAME_FIELD_BY_TOOL_KIND[tool_kind]
    raw = tool_input.get(sub_field)
    parsed = _parse_json_or_dict(raw)
    if parsed is None:
        deny(
            f"이 MCP 쓰기({tool})의 {sub_field} 를 객체로도, JSON 문자열로도 해석하지 못해 "
            "새 이름을 확인할 수 없습니다.\n확인되지 않는 상태로 통과시키지 않습니다.\n\n"
            + NEXT_FIX_INPUT
        )

    name = parsed.get(key)
    if not isinstance(name, str) or not name.strip():
        deny(
            f"이 MCP 쓰기({tool})의 {sub_field}.{key} 가 없거나 빈 문자열이거나 문자열이 "
            "아니어서 새 이름을 확인할 수 없습니다.\n확인되지 않는 상태로 통과시키지 "
            "않습니다.\n\n"
            + NEXT_FIX_INPUT
        )
    return name


def _handle_extract_method_execute(tool: str, tool_input: dict) -> None:
    """`refactoring` 안의 코드 조각(`contentNew`)들을 모아 검사한다(#61).

    이 도구는 이름을 담는 필드가 따로 없다 — 새 메서드 이름은
    `affectedObjects[].textReplaceDeltas[].contentNew` 안의 ABAP 코드 조각에만
    있다. 구조가 예상과 다르면(`refactoring` 을 해석할 수 없거나, `affectedObjects`
    가 배열이 아니거나, 조각을 하나도 못 찾으면) 검사 불능으로 거절한다.
    """
    raw = tool_input.get("refactoring")
    parsed = _parse_json_or_dict(raw)
    if parsed is None:
        deny(
            f"이 MCP 쓰기({tool})의 refactoring 을 객체로도, JSON 문자열로도 해석하지 못해 "
            "검사할 코드를 찾을 수 없습니다.\n확인되지 않는 상태로 통과시키지 않습니다.\n\n"
            + NEXT_FIX_INPUT
        )

    affected = parsed.get("affectedObjects")
    if not isinstance(affected, list):
        deny(
            f"이 MCP 쓰기({tool})의 refactoring.affectedObjects 가 없거나 배열이 아니어서 "
            "검사할 코드를 찾을 수 없습니다.\n확인되지 않는 상태로 통과시키지 않습니다.\n\n"
            + NEXT_FIX_INPUT
        )

    contents: list[str] = []
    for obj in affected:
        if not isinstance(obj, dict):
            continue
        deltas = obj.get("textReplaceDeltas")
        if not isinstance(deltas, list):
            continue
        for delta in deltas:
            if not isinstance(delta, dict):
                continue
            content_new = delta.get("contentNew")
            if isinstance(content_new, str) and content_new:
                contents.append(content_new)

    if not contents:
        deny(
            f"이 MCP 쓰기({tool})의 "
            "refactoring.affectedObjects[].textReplaceDeltas[].contentNew 에서 검사할 "
            "코드를 하나도 찾지 못했습니다.\n확인되지 않는 상태로 통과시키지 않습니다.\n\n"
            + NEXT_FIX_INPUT
        )

    _check_extract_method_execute_content(tool, "\n".join(contents))


# --- 공식 ADT MCP abap_object_edit_file (#1101) ------------------------------
#
# 커뮤니티 setObjectSource 는 바뀐 뒤 소스 전체를 받지만, 공식 abap_object_edit_file 은 오브젝트
# 식별자(uri·affFileName·objectName+objectType 중 하나)와 정확한 문자열 바꾸기(oldString → newString,
# replaceAll)만 받는다. 훅에는 서버의 지금 소스가 없으므로 이렇게 판정한다.
#
# 1. 식별자로 언어(확장자)를 정한다. 모르면 setObjectSource 의 모르는 URL 과 같이 거절한다.
#    코드가 아닌 파일(.json·.properties·.xml)은 코드 검사를 하지 않는다(티어 판정은 이미 거쳤다).
# 2. 바뀐 뒤 소스 전체를 만들 수 있으면 setObjectSource 와 같은 검사를 건다.
#    - oldString 이 빈 글자면(빈 파일에 넣기) newString 이 곧 파일 전체다.
#    - 저장소 src/ 아래에 같은 AFF·abapGit 파일 이름이 딱 하나 있고 oldString 이 그 안에 정확히 한 번
#      (replaceAll 이면 한 번 이상) 있으면 그 파일에 바꾸기를 적용한 결과를 검사한다.
#    - src/ 에 그 파일이 없으면(방금 abap_object_create 로 만든 오브젝트 등, #1110) 이 폴더에 등록된
#      adt-vscode 에서 abap_object_read_file 로 같은 destination·objectIdentifier 의 지금 소스(작업 영역 판)를
#      읽어 거기에 바꾸기를 적용한다. 읽기는 쓰기가 아니라 티어 판정과 상관없다. 토큰은 어디에도 내지 않는다.
# 3. 만들 수 없으면(파일이 없음·여럿·oldString 을 못 찾음) 통과시키지 않는다. newString 조각만
#    검사해 위반이면 거절하고, 위반이 없어도 "전체는 검사하지 못했다" 고 사람에게 되묻는다(ask).
#    통과로도 위반으로도 뭉개지 않는다(CLAUDE.md 원칙 7).

def _aff_rules() -> dict:
    raw = json.loads(_URL_MAP_PATH.read_text(encoding="utf-8"))
    aff = raw.get("aff")
    if not isinstance(aff, dict):
        raise ValueError(f"{_URL_MAP_PATH.name} 에 aff 항목이 없습니다")
    code = aff.get("code_extensions")
    non_code = aff.get("non_code_extensions")
    main = aff.get("main_file_by_type")
    src_names = aff.get("src_name_by_aff_suffix", {})
    if (not isinstance(code, list) or not isinstance(non_code, list) or not isinstance(main, dict)
            or not isinstance(src_names, dict)
            or not all(isinstance(x, str) and x.startswith(".") for x in code + non_code)
            or not all(isinstance(k, str) and isinstance(v, str) for k, v in [*main.items(), *src_names.items()])):
        raise ValueError(f"{_URL_MAP_PATH.name} 의 aff 항목을 해석할 수 없습니다: {aff!r}")
    return {"code": [x.lower() for x in code], "non_code": [x.lower() for x in non_code],
            "main": {k.upper(): v.lower() for k, v in main.items()},
            "src_names": {k.lower(): v.lower() for k, v in src_names.items()}}


_AFF_NAME_RE = re.compile(r"^(?:\([^)]+\)|#[^#]+#)?[^./\\#()]+\.[a-z0-9]{4}(?:\.[^/\\]+)+$", re.IGNORECASE)


def _aff_main_file(obj_type: str, name: str) -> str | None:
    main = _aff_rules()["main"].get(obj_type.split("/")[0].strip().upper()[:4])
    if not main or not name.strip():
        return None
    nm = name.strip().lower()
    if nm.startswith("/"):  # 네임스페이스 /ABC/CL_X -> AFF (abc)cl_x
        parts = nm.split("/")
        if len(parts) == 3:
            nm = f"({parts[1]}){parts[2]}"
    return f"{nm}.{main}"


def _official_object(ident: object) -> tuple[str, str | None, str | None]:
    """objectIdentifier -> (사람에게 보일 이름, 언어 확장자 또는 NO_CODE_CHECK 또는 None, AFF 파일 이름 또는 None)."""
    if not isinstance(ident, dict):
        return repr(ident), None, None
    aff_name = None
    if isinstance(ident.get("affFileName"), str) and ident["affFileName"].strip():
        aff_name = ident["affFileName"].strip()
        label = aff_name
    elif isinstance(ident.get("uri"), str) and ident["uri"].strip():
        uri = ident["uri"].strip()
        label = uri
        if re.search(r"[\x00-\x20\x7f]", uri):
            return label, None, None
        path = unquote(urlsplit(uri).path or uri)
        if path.lower().startswith("/sap/bc/adt/"):
            suffix = suffix_for_url(path)
            main = None
            if re.search(r"/source/main/?$", path, re.IGNORECASE):
                key = adt_activation.key_from_url(path)
                if key is not None and key["type"] != "URL":
                    main = _aff_main_file(key["type"], key["name"])
            return label, suffix, main
        aff_name = path.rstrip("/").rsplit("/", 1)[-1]  # abap:/repotree-v1/…/<AFF 파일>, flat:/, semanticfs:/
    elif isinstance(ident.get("objectName"), str) and ident["objectName"].strip():
        obj_type = ident.get("objectType")
        label = f"{ident['objectName']}({obj_type})" if obj_type else ident["objectName"]
        if not isinstance(obj_type, str) or not obj_type.strip():
            return label, None, None
        aff_name = _aff_main_file(obj_type, ident["objectName"])
        if aff_name is None:
            return label, None, None
    else:
        return repr(ident), None, None

    if not _AFF_NAME_RE.match(aff_name):
        return label, None, None
    ext = "." + aff_name.rsplit(".", 1)[-1].lower()
    rules = _aff_rules()
    if ext in rules["code"]:
        return label, ext, aff_name
    if ext in rules["non_code"]:
        return label, NO_CODE_CHECK, aff_name
    return label, None, aff_name


def _repo_root(cwd: object) -> Path | None:
    start = Path(cwd) if isinstance(cwd, str) and cwd else Path(os.getcwd())
    try:
        start = start.resolve()
    except OSError:
        pass
    for parent in [start, *start.parents]:
        if (parent / ".git").exists():
            return parent
    return None


def _local_source(cwd: object, aff_name: str | None) -> tuple[str | None, str]:
    """저장소 src/ 아래의 같은 이름 파일 내용. (내용 또는 None, 못 쓴 사유)."""
    if not aff_name:
        return None, "오브젝트의 파일 이름을 정할 수 없다"
    root = _repo_root(cwd)
    if root is None or not (root / "src").is_dir():
        return None, "저장소에 src/ 폴더가 없다"
    names = {aff_name.lower()}
    # 공식 MCP 의 AFF 이름(zx.ddls.acds)이면 src/ 의 abapGit 이름(zx.ddls.asddls)도 찾는다(#1160).
    for aff_suffix, src_suffix in _aff_rules()["src_names"].items():
        if aff_name.lower().endswith("." + aff_suffix):
            names.add(aff_name.lower()[: -len(aff_suffix)] + src_suffix)
    for nm in list(names):
        ns = re.match(r"^\(([^)]+)\)(.+)$", nm)
        if ns:  # AFF (abc)cl_x.clas.abap == abapGit #abc#cl_x.clas.abap
            names.add(f"#{ns.group(1)}#{ns.group(2)}")
    found = []
    for dirpath, dirnames, filenames in os.walk(root / "src"):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        found += [Path(dirpath) / f for f in filenames if f.lower() in names]
    if not found:
        return None, f"src/ 아래에 {aff_name} 가 없다"
    if len(found) > 1:
        return None, f"src/ 아래에 {aff_name} 가 {len(found)}개 있어 어느 것인지 모른다"
    try:
        return found[0].read_text(encoding="utf-8-sig"), ""
    except (OSError, UnicodeDecodeError) as exc:
        return None, f"{found[0]} 를 읽지 못했다: {exc}"


REMOTE_READ_CONNECT_SECONDS = 0.5
REMOTE_READ_SECONDS = 8.0
REMOTE_READ_MAX_PAGES = 20


def _remote_source(cwd: object, tool_input: dict) -> tuple[str | None, str]:
    """이 폴더에 등록된 adt-vscode 에서 같은 오브젝트의 지금 소스를 읽는다(#1110). (내용 또는 None, 못 읽은 사유)."""
    if os.environ.get("HARNESS_NO_ADT_REMOTE_READ") == "1":
        return None, "SAP 에서 읽기가 꺼져 있다(HARNESS_NO_ADT_REMOTE_READ)"
    dest = tool_input.get("destination")
    ident = tool_input.get("objectIdentifier")
    if not isinstance(dest, str) or not dest.strip() or not isinstance(ident, dict):
        return None, "destination·objectIdentifier 가 없어 SAP 에서 읽지 못했다"
    try:
        found = adt_vscode.registered_entry(cwd if isinstance(cwd, str) and cwd else os.getcwd())
    except Exception as exc:  # noqa: BLE001 — 읽기 실패는 검사 불능으로 되묻는다
        return None, f"adt-vscode 등록을 읽지 못했다({type(exc).__name__})"
    if found is None:
        return None, "이 폴더에 adt-vscode 가 등록돼 있지 않아 SAP 에서 읽지 못했다"
    folder, entry = found
    if entry is None:
        return None, "adt-vscode 등록 파일을 읽지 못했다"
    url = entry.get("url") if isinstance(entry.get("url"), str) else adt_vscode.DEFAULT_URL
    token = adt_vscode.bearer_of(entry)
    # 결과는 {"content": 소스, "lineRange": {"start","end"}, "totalLines", "truncated"} JSON 글자다(2026-12-13 080 실측).
    # 잘려 오면 다음 줄부터 이어 받는다. 모양이 다르면 소스로 쓰지 않는다(통과로 뭉개지 않는다).
    parts, offset = [], None
    for _ in range(REMOTE_READ_MAX_PAGES):
        args = {"destination": dest.strip(), "objectIdentifier": ident}
        if offset is not None:
            args["offset"] = offset
        call = adt_vscode.call_tool(url, token, "abap_object_read_file", args,
                                    REMOTE_READ_CONNECT_SECONDS, REMOTE_READ_SECONDS)
        if call.state != "ok":
            break
        try:
            page = json.loads(call.text)
        except ValueError:
            page = None
        if not isinstance(page, dict) or not isinstance(page.get("content"), str):
            return None, "SAP 가 돌려준 소스 모양을 읽지 못했다"
        parts.append(page["content"])
        if page.get("truncated") is not True:
            return "\n".join(parts), ""
        end = (page.get("lineRange") or {}).get("end") if isinstance(page.get("lineRange"), dict) else None
        if not isinstance(end, int) or (offset is not None and end < offset):
            return None, "SAP 가 소스를 잘라 보냈는데 다음 줄 위치를 알 수 없다"
        offset = end + 1
    else:
        return None, f"SAP 소스가 {REMOTE_READ_MAX_PAGES}번에 나눠 받아도 끝나지 않았다"
    why = {
        "not_listening": "VS Code ADT MCP 가 듣지 않는다(VS Code 꺼짐)",
        "unauthorized": "VS Code ADT MCP 가 토큰을 거절했다",
        "tool_error": "SAP 에서 읽기가 실패했다: " + adt_vscode.mask(call.text, token)[:200],
    }.get(call.state, f"SAP 에서 읽지 못했다({adt_vscode.mask(call.detail, token)})")
    return None, why


def _after_source(old: str, new: str, replace_all: bool, local: str | None,
                  where: str = "src/ 의 파일") -> tuple[str | None, str]:
    if old == "":
        return new, ""  # 빈 파일에 넣기 — newString 이 파일 전체다
    if local is None:
        return None, ""
    text = local.replace("\r\n", "\n")
    old_n, new_n = old.replace("\r\n", "\n"), new.replace("\r\n", "\n")
    count = text.count(old_n)
    if count == 0:
        return None, f"{where}에서 oldString 을 찾지 못했다(서버 소스와 다를 수 있다)"
    if count > 1 and not replace_all:
        return None, f"{where}에 oldString 이 {count}번 있다"
    return text.replace(old_n, new_n) if replace_all else text.replace(old_n, new_n, 1), ""


def _handle_official_edit(tool: str, tool_input: dict, cwd: object) -> None:
    old = tool_input.get("oldString")
    new = tool_input.get("newString")
    if not isinstance(old, str) or not isinstance(new, str):
        deny(
            f"이 MCP 쓰기({tool})의 oldString·newString 이 없거나 문자열이 아니어서 공통 개발 규칙을 "
            "확인할 수 없습니다.\n확인되지 않는 상태로 통과시키지 않습니다.\n\n" + NEXT_FIX_INPUT
        )
    label, suffix, aff_name = _official_object(tool_input.get("objectIdentifier"))
    if suffix is None:
        deny(
            f"이 MCP 쓰기({tool})의 objectIdentifier 로 어떤 언어의 파일인지 판별할 수 없어 공통 개발 "
            f"규칙을 확인할 수 없습니다.\nobjectIdentifier: {label}\n"
            "확인되지 않는 상태로 통과시키지 않습니다.\n\n"
            "다음: Claude 가 objectIdentifier 에 affFileName(예: zcl_x.clas.abap, abap_object_list_file_uris "
            "로 확인)이나 objectName 과 objectType 을 함께 담아 다시 호출하십시오. 알려진 파일 종류인데도 "
            f"막히면 {_URL_MAP_PATH.name} 의 aff 항목을 넓혀야 하니 jaeheeMin/blueward-harness 저장소에 "
            "이슈로 요청하십시오(🚨 직접 해 주세요)."
        )
    if suffix == NO_CODE_CHECK:
        allow()  # 코드가 아닌 파일(메타 JSON·텍스트). 티어 판정은 이미 거쳤다.

    local, why_local = (None, "") if old == "" else _local_source(cwd, aff_name)
    where = "src/ 의 파일"
    no_copy = why_local == "저장소에 src/ 폴더가 없다" or (why_local.startswith("src/ 아래에") and why_local.endswith("가 없다"))
    if local is None and old != "" and no_copy:
        # src/ 에 사본이 없다(방금 만든 오브젝트 등) — SAP 의 지금 소스로 만든다(#1110)
        remote, why_remote = _remote_source(cwd, tool_input)
        if remote is not None:
            local, where = remote, "SAP 의 지금 소스"
        else:
            why_local = f"{why_local}. {why_remote}"
    after, why_after = _after_source(old, new, tool_input.get("replaceAll") is True, local, where)
    if after is not None:
        _check_code(label, after, suffix, tool=tool, label="objectIdentifier")
        return

    why = why_after or why_local
    reason = (
        f"harness: 이 MCP 쓰기({tool})는 바꿀 부분만 보내 바뀐 뒤 소스 전체를 만들 수 없어 공통 개발 "
        f"규칙을 전체 소스로 검사하지 못했습니다(검사 불능).\nobjectIdentifier: {label}\n사유: {why}\n"
    )
    if not new.strip():
        ask(reason + "넣는 글자가 없어(지우기) 조각 검사도 하지 않았습니다. 바꾸는 내용을 확인하고 허용하십시오.")

    def ask_after_fragment() -> None:
        ask(reason + "newString 조각만 검사해 위반은 없었지만, 반복문 안 DB 조회(CR-002)처럼 앞뒤 코드를 "
            "봐야 하는 규칙은 확인하지 못했습니다. 바꾸는 내용을 확인하고 허용하십시오.")

    report = _run_engine_and_get_violations(tool, new, suffix, f"objectIdentifier: {label}", ask_after_fragment)
    for entry in report.get("files", []):
        entry["file"] = f"{label} (newString)"
    if not format_code_violations(report):
        ask_after_fragment()
    deny(
        f"harness: 이 MCP 쓰기({tool})의 newString 이 공통 개발 규칙을 어겼습니다(conventions/common.md).\n"
        f"objectIdentifier: {label}\n\n"
        + format_code_violations(report)
        + "\n\n다음: Claude 가 위 항목을 고쳐 다시 쓰십시오. 정말 예외라면 같은 줄이나 바로 위 줄에 주석으로 "
          "`harness:allow CR-00N <이유>` 를 남기고 다시 쓰십시오."
    )


def ask(reason: str) -> None:
    """사용자에게 되묻는다. 사유는 권한 대화상자에 보인다(Claude Code 훅 문서)."""
    payload = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": reason,
        }
    }
    json.dump(payload, sys.stdout, ensure_ascii=False)
    sys.stdout.write("\n")
    sys.exit(0)


def _check_tenant(tool: str, tool_input: object, cwd: object) -> None:
    """`env/adt-tiers.yaml` 로 테넌트별 쓰기 차단과 데이터 추출 되묻기를 건다(#148).

    막거나 되물으면 여기서 끝나고(`deny()`/`ask()`), 그대로 두면 돌아가 기존 코드 규칙
    검사가 이어진다. 판정 로직은 `adt_tiers.py` 의 순수 함수다.
    """
    if adt_tiers.split_mcp_tool_name(tool) is None:
        return

    tiers = None
    path = adt_tiers.find_tiers_file(cwd if isinstance(cwd, str) and cwd else None)
    if path is not None:
        try:
            tiers = adt_tiers.load_tiers(path)
        except adt_tiers.TiersError as exc:
            deny(adt_tiers.load_error_reason(path, exc))

    try:
        defaults = adt_tiers.load_defaults()
    except (OSError, ValueError, adt_tiers.TiersError) as exc:
        deny(
            "harness: 기본 데이터 도구 목록(mcp_default_tools.json)을 읽지 못해 이 MCP 호출을 "
            f"확인할 수 없었습니다.\n사유: {exc}\n확인되지 않는 상태로 통과시키지 않습니다.\n\n"
            + NEXT_RETRY
        )

    decision = adt_tiers.decide(tool, tool_input, tiers, defaults.data_tools, defaults)
    if decision.kind == "deny":
        deny(decision.reason)
    if decision.kind == "ask":
        ask(decision.reason)


def _main() -> None:
    global _PAYLOAD
    try:
        payload = json.loads(sys.stdin.read() or "{}")
        _PAYLOAD = payload if isinstance(payload, dict) else None
    except json.JSONDecodeError:
        # 입력을 읽지 못하면 이 호출이 setObjectSource 인지조차 알 수 없다. 모른다는
        # 것을 통과로 바꾸지 않는다(CLAUDE.md 원칙 7).
        deny(
            "harness 훅이 Claude Code 가 넘긴 입력을 해석하지 못해 이 MCP 쓰기를 확인할 "
            "수 없었습니다.\n확인되지 않는 상태로 통과시키지 않습니다.\n\n"
            + NEXT_RETRY
        )

    tool = payload.get("tool_name") or ""
    tool_input = payload.get("tool_input") or {}

    # 1단계(#148): 테넌트 판정. 쓰기 금지 서버의 쓰기 도구는 코드 규칙을 보기 전에
    # 막고, 데이터 추출 도구는 되묻는다. 통과하면 2단계(기존 코드 규칙 검사)로 간다.
    _check_tenant(tool, tool_input, payload.get("cwd"))

    # 2단계: 기존 코드 규칙(CR) 검사. 여섯 도구만 대상이고 나머지는 여기서 통과한다.
    match = _TOOL_NAME_RE.match(tool)
    if not match:
        allow()

    tool_kind = match.group(1)

    if tool_kind == "setObjectSource":
        url = tool_input.get("objectSourceUrl")
        source = tool_input.get("source")

        if not isinstance(source, str) or not source:
            deny(
                "이 MCP 쓰기(setObjectSource)에 source(코드 본문)가 없거나 문자열이 아니어서 "
                "공통 개발 규칙을 확인할 수 없습니다.\n"
                f"objectSourceUrl: {url!r}\n확인되지 않는 상태로 통과시키지 않습니다.\n\n"
                "다음: Claude 가 source 에 코드 본문(문자열)을 담아 setObjectSource 를 "
                "다시 호출하십시오."
            )

        if not isinstance(url, str) or not url:
            deny(
                "이 MCP 쓰기(setObjectSource)에 objectSourceUrl 이 없거나 문자열이 아니어서 "
                "어떤 언어인지 판별할 수 없어 공통 개발 규칙을 확인할 수 없습니다.\n"
                "확인되지 않는 상태로 통과시키지 않습니다.\n\n"
                "다음: Claude 가 objectSourceUrl 에 오브젝트의 source 경로(/sap/bc/adt/... "
                "/source/main)를 담아 setObjectSource 를 다시 호출하십시오."
            )

        suffix = suffix_for_url(url)
        if suffix is None:
            deny(
                "이 objectSourceUrl 이 알려진 ABAP/CDS 오브젝트 경로 패턴과 맞지 않아 어떤 "
                "언어인지 판별할 수 없어 공통 개발 규칙을 확인할 수 없습니다.\n"
                f"objectSourceUrl: {url}\n"
                "확인되지 않는 상태로 통과시키지 않습니다.\n\n"
                "다음: 이 경로가 실제로 ABAP 이나 CDS 라면 "
                f"{_URL_MAP_PATH.name} 에 패턴을 추가하십시오({_URL_MAP_PATH}). 패턴 추가는 "
                "harness Plugin 을 고치는 일이므로 jaeheeMin/blueward-harness 저장소에 "
                "이슈로 요청하십시오(🚨 직접 해 주세요). 경로를 잘못 넣은 것이라면 Claude 가 "
                "올바른 objectSourceUrl 로 다시 호출하십시오."
            )

        if suffix == NO_CODE_CHECK:
            # 코드가 아닌 소스(#327, UIAD 앱 디스크립터 JSON). 티어 가드는 위 1단계에서 이미
            # 거쳤고, 코드 규칙(CR)은 적용 대상이 아니라 엔진을 부르지 않는다.
            allow()

        _check_code(url, source, suffix)
        return

    if tool_kind == "extractMethodExecute":
        _handle_extract_method_execute(tool, tool_input)
        return

    if tool_kind == "abap_object_edit_file":
        _handle_official_edit(tool, tool_input, payload.get("cwd"))
        return

    # renamePreview, renameExecute, extractMethodPreview, createObject, deployUi5App,
    # undeployUi5App, publishBusinessCatalog — 새
    # 이름 하나만 CR-001 로 본다(#61, 모듈 docstring).
    name = _extract_name(tool, tool_kind, tool_input)
    cwd = payload.get("cwd")
    naming_kind = None
    if tool_kind in ("createObject", "abap_object_create", "renameExecute", "renamePreview") and _find_naming_config(cwd):
        naming_kind = _naming_kind(tool, tool_kind, tool_input)  # 이름 규칙 파일이 있을 때만(#943)
    _check_name(tool, name, naming_kind, cwd)


def _force_utf8_io() -> None:
    """stdin·stdout·stderr 인코딩을 한곳에서 못 박는다.

    `pre_write_guard.py::_force_utf8_io` 와 같은 이유다(#14) — 인코딩 설정을
    여러 곳에 흩어 두면 한쪽만 고쳐지고 다른 쪽은 잊히는 일이 생긴다.
    """
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8")


def main() -> None:
    """`_main` 을 감싸 무엇이 터지든 막는 쪽으로 떨어지게 한다.

    `pre_write_guard.py::main` 과 같은 fail-closed 방어다(CLAUDE.md 원칙 7).
    `allow()`/`deny()` 는 `sys.exit` 로 끝나므로(`SystemExit` 는 `Exception` 이
    아니다) 정상 종료 경로는 이 처리에 걸리지 않는다.
    """
    _force_utf8_io()
    try:
        _main()
    except Exception as exc:  # noqa: BLE001 - 의도적으로 전부 잡아 fail-closed 로 만든다
        deny(
            "harness 훅에서 예상치 못한 오류가 나 이 MCP 쓰기를 확인할 수 없었습니다.\n"
            f"사유: {type(exc).__name__}: {exc}\n"
            "확인되지 않는 상태로 통과시키지 않습니다.\n\n"
            + NEXT_RETRY
        )


if __name__ == "__main__":
    main()
