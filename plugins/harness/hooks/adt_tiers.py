"""MCP ADT 서버(테넌트)별 쓰기 차단과 데이터 추출 되묻기의 판정 로직(#148).

`mcp_source_guard.py` 가 부르는 순수 함수 모음이다 — 파일 읽기와 입출력은
호출부가 하고, 여기서는 "이 호출을 막을지, 되물을지, 그냥 둘지" 만 정한다.
그래서 훅을 띄우지 않고도 단위 테스트할 수 있다.

**입력 파일.** Project Repository 의 `env/adt-tiers.yaml`. 읽는 키:

    system: XXX                       # 선택, 안내문과 공식 ADT MCP destination 판정(#1101)에 쓴다
    servers:
      <MCP 서버 이름>:
        client: "100"                 # 선택, 안내문과 destination 판정(#1101)에 쓴다
        role: customizing             # 선택, 안내문에만 쓴다
        writes_allowed: false         # 필수, true/false
        data_access: ask              # 선택, ask(기본)·deny·allow — deny 면 data_tools 를 막고,
                                      # allow 면 필드를 고른 runQuery 는 묻지 않고 SELECT * 는 막는다
        destinations: [Z5U_080]       # 선택(#1101), 이 항목이 맡는 공식 ADT MCP destination.
                                      # 없으면 최상위 system + client(예: Z5U_080)로 정한다
    write_tools: [setObjectSource, ...]   # 필수, 쓰기로 취급하는 도구 이름
    data_tools: [tableContents, runQuery] # 선택, 되묻는 도구 이름
    deny_tools: [abap_explain_object]     # 선택(#1101), 서버와 관계없이 늘 막는 도구 이름
    official_only: true                   # 선택(#1164), true 면 servers 에 적힌 커뮤니티 서버의 도구를
                                          # 모두 막는다(공식 ADT MCP 만 쓴다). 개인 설정의
                                          # HARNESS_ALLOW_COMMUNITY_ADT=1 이면 푼다(관리자 시험용)

**공식 ADT MCP(#1101).** SAP 공식 ADT MCP 서버(VS Code ADT 확장 안)는 서버가 하나이고 도구마다
`destination` 인자(`Z5U_080_USER_KO` 같은 destination ID, 또는 3글자 시스템 ID)로 시스템·클라이언트를
고른다. 도구 이름이 `mcp_default_tools.json` 의 `destination_tool_prefix`(`abap_`)로 시작하면 서버
이름이 아니라 destination 으로 서버 항목을 찾는다. 쓰기는 destination 이 `writes_allowed: true` 항목으로만
(같은 destination 을 맡는 항목이 여럿이면 모두 true 일 때만) 풀릴 때 허용한다. 3글자 시스템 ID 만 주면
서버가 로그온된 destination 중 첫 번째를 고르므로 훅은 어느 클라이언트인지 알 수 없다 — 쓰기는 막고
전체 destination ID 를 쓰게 한다. destination 이 없어도 막는다. 데이터 도구는 맞는 항목들 중 가장 엄한
`data_access`(deny > ask > allow)를 쓰고, 못 찾으면 모르는 서버처럼 되묻는다. 새 키가 없는 예전 파일은
커뮤니티 도구에 대해 예전과 똑같이 판정한다(새 키는 destination 판정에만 쓰인다).

그 밖의 키(host, proxy_port, tier, login_skill 등)는 사람이 보는 정보라 무시한다.
`atc_variant`(서버 항목의 선택 키)는 `/harness:atc` 스킬이 파일을 직접 읽어 쓰므로
이 해석기는 읽지도 거절하지도 않는다(#179).
어떤 도구가 쓰기인지는 코드에 박지 않고 이 파일에서 읽는다(CLAUDE.md 원칙 2).
파일이 없을 때 데이터 도구를 알아야 하므로 기본 `data_tools` 만
`mcp_default_tools.json` 에 둔다.

**YAML 해석기.** 훅은 `uv run --no-project` 로 돌아 PyYAML 이 없다(`mcp_source_guard.py`
의 stdlib 만 쓰는 이유와 같다). 이 파일이 쓰는 모양(맵, 맵 안의 맵, 글자 목록,
`[a, b]` 한 줄 목록, 주석, 따옴표 글자)만 읽는 작은 해석기를 둔다. 이 밖의 YAML
문법(앵커, 여러 줄 글자, 탭 들여쓰기 등)을 만나면 짐작하지 않고 `TiersError` 를
낸다 — 호출부는 그것을 검사 불능으로 거절한다(CLAUDE.md 원칙 7).

**도구 이름.** `mcp__<서버>__<도구>`. 서버 이름에 `__` 가 들어갈 수 있는지 문서에
근거가 없으므로 안전하게 나눈다 — 도구 이름은 ADT MCP 에서 모두 camelCase 라 `__`
가 없으니 "첫 `mcp__` 뒤부터 마지막 `__` 앞까지" 를 서버로, 마지막 `__` 뒤를 도구로
본다. 서버 이름에 `__` 가 있어도 맞게 나뉜다.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

TIERS_RELATIVE_PATH = Path("env") / "adt-tiers.yaml"
DATA_ACCESS_VALUES = ("ask", "deny", "allow")
# 엄한 순서(앞일수록 엄하다). 공식 ADT MCP 의 destination 이 여러 항목에 맞을 때 쓴다(#1101).
_DATA_ACCESS_STRICTNESS = ("deny", "ask", "allow")
# destination ID 는 `<시스템 ID 3글자>_<클라이언트 3자리>[_<사용자>_<언어>]` 꼴이다(공식 ADT MCP 도구 설명의
# 예 `ABC_000_USER_EN`, 080 시험의 `Z5U_080`).
_FULL_DESTINATION_RE = re.compile(r"^[A-Z0-9]{3}_\d{3}(?:_.*)?$")
_SYSTEM_ID_RE = re.compile(r"^[A-Z0-9]{3}$")
_DEFAULT_TOOLS_PATH = Path(__file__).with_name("mcp_default_tools.json")


class TiersError(Exception):
    """`env/adt-tiers.yaml` 을 읽거나 해석하지 못했다(검사 불능)."""


@dataclass(frozen=True)
class Tiers:
    system: str | None
    # 서버 이름 -> 표시 정보. writes_allowed 는 bool.
    servers: dict[str, dict] = field(default_factory=dict)
    write_tools: frozenset[str] = frozenset()
    data_tools: frozenset[str] = frozenset()
    deny_tools: frozenset[str] = frozenset()
    official_only: bool = False


@dataclass(frozen=True)
class Defaults:
    """`mcp_default_tools.json` 의 값(#1101)."""
    data_tools: frozenset[str] = frozenset()
    deny_tools: frozenset[str] = frozenset()
    destination_tool_prefix: str | None = None


@dataclass(frozen=True)
class Decision:
    kind: str  # "pass" | "deny" | "ask"
    reason: str = ""


PASS = Decision("pass")


# --- 도구 이름 ----------------------------------------------------------------

def split_mcp_tool_name(name: str) -> tuple[str, str] | None:
    """`mcp__<서버>__<도구>` 를 (서버, 도구)로 나눈다. 이 모양이 아니면 None."""
    if not isinstance(name, str) or not name.startswith("mcp__"):
        return None
    rest = name[len("mcp__"):]
    server, sep, tool = rest.rpartition("__")
    if not sep or not server or not tool:
        return None
    return server, tool


# --- 기본 목록 ----------------------------------------------------------------

def load_default_data_tools(path: Path = _DEFAULT_TOOLS_PATH) -> frozenset[str]:
    return load_defaults(path).data_tools


def load_defaults(path: Path = _DEFAULT_TOOLS_PATH) -> Defaults:
    """기본 데이터 도구·늘 막는 도구·destination 도구 접두어(#1101)를 읽는다."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    lists = {}
    for key, required in (("data_tools", True), ("deny_tools", False)):
        tools = raw.get(key)
        if tools is None and not required:
            tools = []
        if not isinstance(tools, list) or not all(isinstance(t, str) for t in tools):
            raise TiersError(f"{path.name} 의 {key} 가 글자 목록이 아니다")
        lists[key] = frozenset(tools)
    prefix = raw.get("destination_tool_prefix")
    if prefix is not None and (not isinstance(prefix, str) or not prefix):
        raise TiersError(f"{path.name} 의 destination_tool_prefix 가 비어 있지 않은 글자가 아니다")
    return Defaults(lists["data_tools"], lists["deny_tools"], prefix)


# --- 파일 찾기 ----------------------------------------------------------------

def find_tiers_file(cwd: str | None) -> Path | None:
    """작업 폴더에서 위로 올라가며 `env/adt-tiers.yaml` 을 찾는다. 없으면 None.

    `.git` 이 있는 폴더(저장소 루트, 연결된 worktree 포함)까지만 올라간다 — 저장소
    밖의 우연한 파일을 기준으로 삼지 않는다.
    """
    start = Path(cwd) if cwd else Path(os.getcwd())
    try:
        start = start.resolve()
    except OSError:
        pass
    for parent in [start, *start.parents]:
        candidate = parent / TIERS_RELATIVE_PATH
        if candidate.is_file():
            return candidate
        if (parent / ".git").exists():
            return None
    return None


# --- 작은 YAML 해석기 ---------------------------------------------------------

def _strip_comment(line: str) -> str:
    quote = ""
    for i, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = ""
        elif ch in "\"'":
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            return line[:i]
    return line


def _scalar(text: str, lineno: int):
    text = text.strip()
    if text == "":
        return None
    if text[0] in "\"'":
        if len(text) < 2 or text[-1] != text[0]:
            raise TiersError(f"{lineno}번째 줄: 따옴표가 닫히지 않았다")
        return text[1:-1]
    if text[0] == "[":
        if text[-1] != "]":
            raise TiersError(f"{lineno}번째 줄: [ 목록이 한 줄에서 닫히지 않았다")
        inner = text[1:-1].strip()
        if not inner:
            return []
        return [_scalar(part, lineno) for part in inner.split(",")]
    if text[0] in "{&*!|>":
        raise TiersError(f"{lineno}번째 줄: 지원하지 않는 YAML 문법이다: {text[:20]}")
    low = text.lower()
    if low in ("true", "false"):
        return low == "true"
    if low in ("null", "~"):
        return None
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    return text


def parse_simple_yaml(text: str) -> dict:
    """이 모듈이 아는 YAML 부분집합을 dict 로 읽는다. 모르는 문법은 `TiersError`."""
    lines: list[tuple[int, str, int]] = []
    for lineno, raw in enumerate(text.splitlines(), start=1):
        body = _strip_comment(raw).rstrip()
        if not body.strip():
            continue
        leading = body[: len(body) - len(body.lstrip())]
        if "\t" in leading:
            raise TiersError(f"{lineno}번째 줄: 들여쓰기에 탭을 쓸 수 없다")
        lines.append((len(leading), body.strip(), lineno))

    if not lines:
        raise TiersError("내용이 비어 있다(주석뿐이다)")

    def parse_block(i: int, indent: int):
        if lines[i][1].startswith("- ") or lines[i][1] == "-":
            return parse_list(i, indent)
        return parse_map(i, indent)

    def parse_list(i: int, indent: int):
        items = []
        while i < len(lines) and lines[i][0] == indent:
            content, lineno = lines[i][1], lines[i][2]
            if not (content.startswith("- ") or content == "-"):
                raise TiersError(f"{lineno}번째 줄: 목록 항목이 아니다: {content[:30]}")
            item = content[1:].strip()
            if ":" in item and not item.startswith(("\"", "'")):
                raise TiersError(f"{lineno}번째 줄: 목록 안의 맵은 지원하지 않는다")
            items.append(_scalar(item, lineno))
            i += 1
        if i < len(lines) and lines[i][0] > indent:
            raise TiersError(f"{lines[i][2]}번째 줄: 들여쓰기가 맞지 않는다")
        return items, i

    def parse_map(i: int, indent: int):
        result: dict = {}
        while i < len(lines) and lines[i][0] == indent:
            content, lineno = lines[i][1], lines[i][2]
            if content.startswith("- "):
                raise TiersError(f"{lineno}번째 줄: 맵 안에 목록 항목이 섞였다")
            m = re.match(r"""^("[^"]*"|'[^']*'|[^:\s][^:]*?)\s*:(?:\s+(.*))?$""", content)
            if not m:
                raise TiersError(f"{lineno}번째 줄: `키: 값` 모양이 아니다: {content[:30]}")
            key = m.group(1).strip()
            if key[0] in "\"'":
                key = key[1:-1]
            if key in result:
                raise TiersError(f"{lineno}번째 줄: 키가 겹친다: {key}")
            rest = m.group(2)
            i += 1
            if rest is None or rest.strip() == "":
                if i < len(lines) and lines[i][0] > indent:
                    result[key], i = parse_block(i, lines[i][0])
                elif i < len(lines) and lines[i][0] == indent and lines[i][1].startswith("- "):
                    # `key:` 아래에 같은 들여쓰기로 이어지는 목록(YAML 이 허용하는 모양)
                    result[key], i = parse_list(i, indent)
                else:
                    result[key] = None
            else:
                result[key] = _scalar(rest, lineno)
        if i < len(lines) and lines[i][0] > indent:
            raise TiersError(f"{lines[i][2]}번째 줄: 들여쓰기가 맞지 않는다")
        return result, i

    value, end = parse_block(0, lines[0][0])
    if end != len(lines):
        raise TiersError(f"{lines[end][2]}번째 줄: 최상위 들여쓰기가 맞지 않는다")
    if not isinstance(value, dict):
        raise TiersError("최상위가 `키: 값` 맵이 아니다")
    return value


# --- 파일 -> Tiers ------------------------------------------------------------

def _string_list(value, name: str, required: bool) -> frozenset[str]:
    if value is None:
        if required:
            raise TiersError(f"필수 키 {name} 가 없거나 비어 있다")
        return frozenset()
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise TiersError(f"{name} 는 도구 이름 글자의 목록이어야 한다")
    return frozenset(value)


def parse_tiers(text: str) -> Tiers:
    data = parse_simple_yaml(text)

    servers_raw = data.get("servers")
    if not isinstance(servers_raw, dict) or not servers_raw:
        raise TiersError("필수 키 servers 가 없거나 서버가 하나도 없다")
    servers: dict[str, dict] = {}
    for name, info in servers_raw.items():
        if not isinstance(info, dict):
            raise TiersError(f"servers.{name} 가 맵이 아니다")
        allowed = info.get("writes_allowed")
        if not isinstance(allowed, bool):
            raise TiersError(f"servers.{name}.writes_allowed 가 없거나 true/false 가 아니다")
        data_access = info["data_access"] if "data_access" in info else "ask"
        if data_access not in DATA_ACCESS_VALUES:  # 글자가 아닌 값(None, bool 등)도 여기서 걸린다
            raise TiersError(
                f"servers.{name}.data_access 가 ask, deny, allow 중 하나가 아니다: {data_access!r}"
            )
        destinations = info.get("destinations")
        if destinations is not None:
            if (not isinstance(destinations, list) or not destinations
                    or not all(isinstance(d, str) and _FULL_DESTINATION_RE.match(d.strip().upper())
                               for d in destinations)):
                raise TiersError(
                    f"servers.{name}.destinations 는 <시스템 ID>_<클라이언트> 꼴(예: Z5U_080) 글자의 "
                    f"목록이어야 한다: {destinations!r}"
                )
            destinations = tuple(d.strip().upper() for d in destinations)
        servers[name] = {
            "writes_allowed": allowed,
            "data_access": data_access,
            "client": None if info.get("client") is None else str(info["client"]),
            "role": None if info.get("role") is None else str(info["role"]),
            "destinations": destinations,
        }

    write_tools = _string_list(data.get("write_tools"), "write_tools", required=True)
    data_tools = _string_list(data.get("data_tools"), "data_tools", required=False)
    deny_tools = _string_list(data.get("deny_tools"), "deny_tools", required=False)
    system = data.get("system")
    official_only = data.get("official_only", False)
    if not isinstance(official_only, bool):
        raise TiersError(f"official_only 가 true/false 가 아니다: {official_only!r}")
    return Tiers(
        system=None if system is None else str(system),
        servers=servers,
        write_tools=write_tools,
        data_tools=data_tools,
        deny_tools=deny_tools,
        official_only=official_only,
    )


def load_tiers(path: Path) -> Tiers:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise TiersError(f"파일을 읽지 못했다: {exc}") from exc
    return parse_tiers(text)


# --- 판정 ---------------------------------------------------------------------

COMMUNITY_OVERRIDE_ENV = "HARNESS_ALLOW_COMMUNITY_ADT"


def decide_official_only(tool_name: str, tiers: Tiers | None, defaults: Defaults | None,
                         environ: dict | None = None) -> Decision:
    """`official_only: true` 인 프로젝트에서 커뮤니티 ADT MCP 도구를 막는다(#1164).

    `servers` 에 적힌 서버의 도구 중 공식 ADT MCP 접두어(`abap_`)로 시작하지 않는 것은 읽기·쓰기 모두
    거절한다. 개인 설정 환경변수 `HARNESS_ALLOW_COMMUNITY_ADT=1` 이면 통과(관리자 시험용) — 그 뒤
    티어·데이터 판정은 `mcp_source_guard.py` 가 그대로 한다.
    """
    if tiers is None or not tiers.official_only:
        return PASS
    parsed = split_mcp_tool_name(tool_name)
    if parsed is None:
        return PASS
    server, tool = parsed
    if server not in tiers.servers:
        return PASS
    prefix = defaults.destination_tool_prefix if defaults else None
    if prefix and tool.startswith(prefix):
        return PASS
    env = os.environ if environ is None else environ
    if env.get(COMMUNITY_OVERRIDE_ENV) == "1":
        return PASS
    return Decision("deny", (
        f"harness: 이 프로젝트는 SAP 공식 경로만 씁니다(env/adt-tiers.yaml 의 official_only: true). "
        f"MCP 서버 {server!r} 는 예전 커뮤니티 ADT 연결이라 도구 {tool} 를 부를 수 없습니다.\n\n"
        "다음: 공식 ADT MCP(adt-vscode 의 abap_* 도구)로 같은 일을 하십시오. 공식 MCP 로 안 되는 일"
        "(오브젝트 삭제, IAM 앱·카탈로그 게시 등)은 plugins/harness/rules/sap-handoff.md 대로 사람에게 "
        "Eclipse 로 넘기십시오(🚨 직접 해 주세요). 다른 도구나 스크립트로 우회하지 마십시오."
    ))

# `SELECT *`, `SELECT SINGLE *`, 새 문법 `FROM t FIELDS *` 를 모두 CR-003 대상으로
# 본다. 엔진(`checker/code_rules.py`)의 CR-003 도 `FIELDS` 뒤 필드 목록을 보므로 같다.
_SELECT_STAR_RE = re.compile(
    r"\bSELECT\s+(?:(?:SINGLE|DISTINCT)\s+)*\*|\bFIELDS\s+\*", re.IGNORECASE
)


def _iter_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _iter_strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _iter_strings(v)


def has_select_star(tool_input: object) -> bool:
    """입력의 어느 글자 값에든 SELECT * 가 있으면 True. 쿼리 칸 이름(`sqlQuery` 등)에
    기대지 않고 모든 글자 값을 본다 — 칸 이름이 바뀌어도 놓치지 않는다."""
    return any(_SELECT_STAR_RE.search(s) for s in _iter_strings(tool_input))


def _has_query_text(tool_input: object) -> bool:
    """runQuery 입력에 비어 있지 않은 sqlQuery 글자가 있는가(필드 판정을 할 수 있는가)."""
    if not isinstance(tool_input, dict):
        return False
    q = tool_input.get("sqlQuery")
    return isinstance(q, str) and bool(q.strip())


def _server_label(name: str, info: dict) -> str:
    extra = " ".join(x for x in (info.get("client"), info.get("role")) if x)
    return f"{name}({extra})" if extra else name


def _destination_label(tiers: "Tiers", name: str, info: dict) -> str:
    """공식 ADT MCP 경로의 안내용 이름 — 서버 항목 이름 대신 destination 으로 말한다(#1110). 예: Z5U_080(080 development)."""
    extra = " ".join(x for x in (info.get("client"), info.get("role")) if x)
    dests = "/".join(_destination_prefixes(tiers, info)) or name
    return f"{dests}({extra})" if extra else dests


# --- 공식 ADT MCP destination (#1101) ---------------------------------------

def _destination_prefixes(tiers: Tiers, info: dict) -> tuple[str, ...]:
    """서버 항목이 맡는 destination 앞부분들(`Z5U_080`). 명시한 destinations 가 먼저다."""
    if info.get("destinations"):
        return info["destinations"]
    system = tiers.system.strip().upper() if tiers.system else None
    client = info.get("client")
    if not system or not client:
        return ()
    client = client.strip()
    if client.isdigit():
        client = client.zfill(3)  # YAML 에 따옴표 없이 080 을 적으면 정수 80 으로 읽힌다
    return (f"{system}_{client}".upper(),)


def destination_prefixes(tiers: Tiers, name: str) -> tuple[str, ...]:
    """서버 항목 `name` 이 맡는 destination 앞부분들(#1102 의 `/harness:adt-connect` 가 VS Code 허용 목록을 만들 때 쓴다)."""
    info = tiers.servers.get(name)
    return _destination_prefixes(tiers, info) if info is not None else ()


def resolve_destination(tiers: Tiers, destination: object) -> tuple[str, list[str]]:
    """destination 을 서버 항목 이름들로 푼다. (종류, 이름 목록).

    종류: `missing`(없음·빈 글자·글자 아님), `full`(전체 destination ID 이거나 항목이 맡는 값과 맞음),
    `system`(3글자 시스템 ID 만 — 이름 목록은 그 시스템의 항목 전부), `unknown`(그 밖의 모양).
    `full` 인데 이름 목록이 비었으면 파일의 어느 항목도 맡지 않는 destination 이다.
    """
    if not isinstance(destination, str) or not destination.strip():
        return "missing", []
    d = destination.strip().upper()
    matched = [
        name for name, info in tiers.servers.items()
        if any(d == p or d.startswith(p + "_") for p in _destination_prefixes(tiers, info))
    ]
    if matched or _FULL_DESTINATION_RE.match(d):
        return "full", matched
    if _SYSTEM_ID_RE.match(d):
        return "system", [
            name for name, info in tiers.servers.items()
            if any(p.split("_", 1)[0] == d for p in _destination_prefixes(tiers, info))
        ]
    return "unknown", []


def _decide_destination_write(tiers: Tiers, tool: str, tool_input: object) -> Decision:
    destination = tool_input.get("destination") if isinstance(tool_input, dict) else None
    kind, names = resolve_destination(tiers, destination)
    if kind == "missing":
        return Decision("deny", (
            f"harness: 공식 ADT MCP 쓰기 도구 {tool} 에 destination 이 없어 어느 시스템·클라이언트에 "
            "쓰는지 확인할 수 없습니다. 확인되지 않는 상태로 통과시키지 않습니다.\n\n"
            + _next_for_writable(tiers, by_destination=True, extra=(
                "쓰기가 허용된 클라이언트의 전체 destination ID(예: Z5U_080_USER_KO)를 destination 에 "
                "담아 다시 호출해도 되는지 사람에게 확인하십시오."
            ))
        ))
    if kind == "system":
        labels = ", ".join(_destination_label(tiers, n, tiers.servers[n]) for n in names) or "(없음)"
        many = " 이 시스템에는 클라이언트가 여럿 있습니다." if len(names) > 1 else ""
        return Decision("deny", (
            f"harness: destination {destination!r} 는 시스템 ID 만 있어 어느 클라이언트인지 훅이 알 수 "
            f"없습니다.{many} 공식 ADT MCP 는 시스템 ID 만 받으면 로그온된 destination 중 첫 번째를 쓰므로 "
            f"쓰기 도구 {tool} 를 허용하지 않습니다.\n"
            f"이 시스템의 destination(env/adt-tiers.yaml): {labels}\n\n"
            "다음: 전체 destination ID(예: Z5U_080_USER_KO, abap_destination_list 로 확인)를 "
            "destination 에 담아 다시 호출하십시오. 쓰기가 허용된 클라이언트인지는 사람이 정합니다"
            "(🚨 직접 해 주세요)."
        ))
    if not names:
        known = ", ".join(
            f"{n}({'/'.join(_destination_prefixes(tiers, i)) or 'destination 정보 없음'})"
            for n, i in tiers.servers.items()
        )
        return Decision("deny", (
            f"harness: destination {destination!r} 는 env/adt-tiers.yaml 의 어느 서버 항목에도 맞지 "
            f"않아 쓰기 도구 {tool} 를 허용할 수 없습니다. 모르는 destination 은 쓰기 허용으로 보지 "
            f"않습니다.\n파일에 있는 서버: {known}\n\n"
            + _next_for_writable(tiers, by_destination=True, extra=(
                "맞는 destination 이라면 env/adt-tiers.yaml 의 최상위 system 과 서버 항목의 client, 또는 "
                "destinations 를 적으십시오(🚨 직접 해 주세요)."
            ))
        ))
    blocked = [n for n in names if tiers.servers[n]["writes_allowed"] is not True]
    if blocked:
        labels = ", ".join(_destination_label(tiers, n, tiers.servers[n]) for n in blocked)
        return Decision("deny", (
            f"harness: destination {destination!r} 는 쓰기가 허용되지 않은 곳 {labels} 이라 "
            f"쓰기 도구 {tool} 를 부를 수 없습니다(env/adt-tiers.yaml 의 writes_allowed: false).\n\n"
            + _next_for_writable(tiers, exclude_names=set(blocked), by_destination=True)
        ))
    return PASS


def _data_access_for(tiers: Tiers | None, server: str, tool_input: object,
                     by_destination: bool) -> tuple[str | None, str]:
    """데이터 도구 판정에 쓸 (data_access, 안내용 이름). 항목을 못 찾으면 data_access 는 None."""
    if tiers is None:
        return None, server
    if not by_destination:
        info = tiers.servers.get(server)
        return (None, server) if info is None else (info["data_access"], _server_label(server, info))
    destination = tool_input.get("destination") if isinstance(tool_input, dict) else None
    _, names = resolve_destination(tiers, destination)
    if not names:
        return None, f"{server}(destination {destination!r})"
    access = min((tiers.servers[n]["data_access"] for n in names), key=_DATA_ACCESS_STRICTNESS.index)
    labels = ", ".join(_server_label(n, tiers.servers[n]) for n in names)
    return access, f"{server}(destination {destination!r} → {labels})"


def decide(
    tool_name: str,
    tool_input: object,
    tiers: Tiers | None,
    default_data_tools: frozenset[str],
    defaults: Defaults | None = None,
) -> Decision:
    """테넌트 관점의 판정. `pass` 면 호출부가 기존 코드 규칙(CR) 검사로 넘어간다.

    `tiers` 가 None 이면 `env/adt-tiers.yaml` 이 없는 것이다 — 쓰기 도구는 건드리지
    않고(`pass`), 기본 데이터 도구만 되묻는다(2026-10-04 결정, #148).
    `data_access: deny` 인 서버의 데이터 도구는 거절한다. 키가 없거나 `ask` 면, 그리고
    `servers` 에 없는 서버면 되묻는다(모르는 서버는 쓰기와 달리 바꾸지 않았다, #161).
    파일이 있으나 깨진 경우는 호출부가 `TiersError` 로 처리한다(여기까지 오지 않는다).
    """
    parsed = split_mcp_tool_name(tool_name)
    if parsed is None:
        return PASS
    server, tool = parsed

    data_tools = default_data_tools if tiers is None else (default_data_tools | tiers.data_tools)
    deny_tools = (defaults.deny_tools if defaults else frozenset()) | (
        tiers.deny_tools if tiers is not None else frozenset())
    prefix = defaults.destination_tool_prefix if defaults else None
    by_destination = bool(prefix) and tool.startswith(prefix)

    if tool in deny_tools:
        return Decision("deny", (
            f"harness: 도구 {tool} 는 이 프로젝트에서 쓰지 않기로 해 막습니다(env/adt-tiers.yaml 의 "
            "deny_tools 또는 harness 기본 목록). 서버·destination 과 관계없이 막습니다.\n\n"
            "다음: 멈추고 사람에게 알리십시오. 이 도구가 꼭 필요하면 사람이 env/adt-tiers.yaml 의 "
            "deny_tools 에서 빼기로 정합니다(🚨 직접 해 주세요). 다른 도구로 같은 일을 우회하지 마십시오."
        ))

    if tiers is not None and tool in tiers.write_tools and by_destination:
        # 공식 ADT MCP(#1101): 서버가 하나라 서버 이름이 아니라 destination 으로 판정한다.
        return _decide_destination_write(tiers, tool, tool_input)

    if tiers is not None and tool in tiers.write_tools:
        info = tiers.servers.get(server)
        if info is None:
            known = ", ".join(sorted(tiers.servers)) or "(없음)"
            return Decision("deny", (
                f"harness: MCP 서버 {server!r} 는 env/adt-tiers.yaml 의 servers 에 없어 쓰기 "
                f"도구 {tool} 를 허용할 수 없습니다. 모르는 서버는 쓰기 허용으로 보지 않습니다.\n"
                f"파일에 있는 서버: {known}\n\n"
                + _next_for_writable(tiers, extra=(
                    f"{server!r} 가 맞는 서버라면 env/adt-tiers.yaml 의 servers 에 추가하고 "
                    "writes_allowed 를 정하십시오(🚨 직접 해 주세요)."
                ))
            ))
        if info["writes_allowed"] is not True:
            return Decision("deny", (
                f"harness: MCP 서버 {_server_label(server, info)} 는 writes_allowed: false 라 "
                f"쓰기 도구 {tool} 를 부를 수 없습니다(env/adt-tiers.yaml).\n\n"
                + _next_for_writable(tiers, exclude=server)
            ))
        return PASS

    if tool in data_tools:
        access, label = _data_access_for(tiers, server, tool_input, by_destination)
        if access == "deny":
            return Decision("deny", (
                f"harness: MCP 서버 {label} 는 data_access: deny 라 데이터 "
                f"도구 {tool} 를 부를 수 없습니다(env/adt-tiers.yaml). 이 서버의 테이블 데이터는 "
                "대화에 싣지 않습니다.\n\n"
                "다음: 멈추고 사람에게 알리십시오. 이 서버에서 데이터를 꺼내야 하는지, 필요하면 "
                "data_access 를 바꿀지는 사람이 정합니다(🚨 직접 해 주세요). 사람이 정하기 전에는 다른 "
                "서버로 옮겨 다시 시도하지 마십시오."
            ))
        if access == "allow":
            if has_select_star(tool_input):
                return Decision("deny", (
                    "harness: 모든 칸을 꺼내는 쿼리는 막습니다(공통 개발 규칙 CR-003). 필요한 "
                    "필드만 골라 다시 조회하십시오.\n\n"
                    "다음: 필드 목록을 적어(예: SELECT FROM I_Product FIELDS Product, ProductType) "
                    "다시 요청하십시오."
                ))
            if tool == "runQuery" and _has_query_text(tool_input):
                return PASS  # 필드를 고른 쿼리 — Claude Code 기본 권한 흐름으로
            # tableContents 는 입력에 필드 지정이 없어(ddicEntityName, sqlQuery 는 행 필터,
            # rowNumber, decode) 테이블 통째 = 모든 칸이다. 쿼리 글자를 못 찾는 runQuery 도
            # 판정할 수 없으니 통과시키지 않고 되묻는다(CLAUDE.md 원칙 7).
        reason = (
            f"harness: {server} 의 {tool} 는 SAP 테이블 데이터를 꺼내 대화에 싣습니다. 개인정보나 "
            "기밀이 섞일 수 있으니 필요한 테이블·필드·행 수만 가져오는지 확인하고 허용하십시오."
        )
        if has_select_star(tool_input):
            reason += (
                "\n쿼리에 SELECT *(또는 FIELDS *)가 있습니다 — 공통 개발 규칙 CR-003 은 필요한 "
                "필드만 조회하라고 합니다. 필드를 줄여 다시 요청하게 하려면 거절하십시오."
            )
        if tiers is None:
            reason += (
                "\n(env/adt-tiers.yaml 이 없어 테넌트별 쓰기 차단은 꺼져 있고, 데이터 도구는 "
                "기본 목록으로 되묻습니다.)"
            )
        return Decision("ask", reason)

    return PASS


def _next_for_writable(tiers: Tiers, exclude: str | None = None, extra: str | None = None,
                       exclude_names: set[str] | None = None, by_destination: bool = False) -> str:
    skip = set(exclude_names or ()) | ({exclude} if exclude else set())
    writable = [
        _destination_label(tiers, n, i) if by_destination else _server_label(n, i)
        for n, i in tiers.servers.items()
        if i["writes_allowed"] is True and n not in skip
    ]
    where = "destination" if by_destination else "서버"
    if writable:
        text = (
            f"다음: 멈추고 사람에게 알리십시오. 다른 {where}(쓰기 허용: " + ", ".join(writable)
            + f")에서 해야 하는 작업인지는 사람이 정합니다(🚨 직접 해 주세요). 사람이 정하기 전에는 "
            f"다른 {'destination 으로' if by_destination else '서버로'} 옮겨 다시 시도하지 마십시오."
        )
    else:
        text = (
            "다음: 멈추고 사람에게 알리십시오. env/adt-tiers.yaml 에 writes_allowed: true 인 "
            "서버가 없습니다. 쓰기가 필요하면 사람이 파일을 확인해 개발 서버의 writes_allowed 를 "
            "정하십시오(🚨 직접 해 주세요)."
        )
    if extra:
        text += "\n" + extra
    return text


def load_error_reason(path: Path, exc: Exception) -> str:
    return (
        "harness: env/adt-tiers.yaml 을 읽거나 해석하지 못해 이 MCP 호출이 어느 테넌트에 "
        "쓰는지 확인할 수 없었습니다. 확인되지 않는 상태로 통과시키지 않습니다.\n"
        f"파일: {path}\n사유: {exc}\n\n"
        "다음: 사람이 env/adt-tiers.yaml 을 고치십시오 — 필수 키는 servers(서버마다 "
        "writes_allowed: true/false)와 write_tools(도구 이름 목록)입니다. data_access 를 적었다면 ask, deny, allow 중 하나여야 합니다. destinations 를 적었다면 Z5U_080 꼴 목록 합니다. 예시는 harness "
        "플러그인 README 의 \"테넌트별 쓰기 차단\" 절에 있습니다."
    )
