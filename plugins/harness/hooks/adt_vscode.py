"""VS Code ADT 확장 안의 SAP 공식 ADT MCP 서버와 Claude Code 를 잇는 데 쓰는 공통 함수(#1102).

`/harness:adt-connect` 스킬의 `adt_connect.py`(연결·원복)와 세션 시작 확인 훅 `adt_vscode_check.py` 가 함께 쓴다.
stdlib 만 쓴다 — 훅은 `uv run --no-project` 로 돌고, 팀원 PC 는 대부분 Windows(Git Bash)다.

- **VS Code 사용자 설정**: macOS `~/Library/Application Support/Code/User/settings.json`, Windows
  `%APPDATA%\\Code\\User\\settings.json`, Linux `~/.config/Code/User/settings.json`. `HARNESS_VSCODE_SETTINGS` 로 바꿀 수 있다
  (시험용). 파일은 JSONC 다(주석·끝 쉼표 허용). 여기 있는 작은 해석기는 최상위 키 값만 바꾸거나 더하거나 지우고 나머지 글자
  (주석 포함)는 그대로 둔다. 바꾼 결과를 다시 읽어 기대한 값과 다르거나 주석이 하나라도 사라지면 쓰지 않는다(`JsoncError`).
- **Claude Code 등록**: `claude mcp add --scope local` 은 `<설정 폴더>/.claude.json`(`CLAUDE_CONFIG_DIR` 이 있으면 그 아래,
  없으면 홈의 `.claude.json`)의 `projects.<폴더>.mcpServers.<이름>` 에 남는다. 등록 여부와 URL·헤더는 이 파일을 읽어 안다
  (`claude mcp get` 은 서버에 붙어 보느라 느려서 세션 시작 훅에 못 쓴다). `HARNESS_CLAUDE_JSON` 으로 바꿀 수 있다(시험용).
- **연결 확인**: streamable HTTP 로 initialize → notifications/initialized → tools/call `abap_destination_list`.
  토큰은 어떤 출력에도 넣지 않는다 — 이 모듈의 함수는 토큰을 돌려주거나 받기만 하고 글자로 내지 않는다.
"""
from __future__ import annotations

import http.client
import json
import os
import re
import socket
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

SERVER_NAME = "adt-vscode"
DEFAULT_URL = "http://localhost:2236/mcp"
TOKEN_KEY = "adt.mcpServer.token"
ENABLED_KEY = "adt.mcpServer.enabled"
RESTRICT_ON_KEY = "adt.mcpServer.accessRestrictionsEnabled"
RESTRICT_KEY = "adt.mcpServer.accessRestrictions"
EDIT_TOOL_KEY = "adt.mcpServer.enableEditFileToolForABAPObjects"
MANAGED_KEYS = (ENABLED_KEY, RESTRICT_ON_KEY, RESTRICT_KEY, EDIT_TOOL_KEY)


# --- 경로 -----------------------------------------------------------------------

def vscode_settings_path(env=None, platform: str | None = None, home: Path | None = None) -> Path:
    env = os.environ if env is None else env
    override = env.get("HARNESS_VSCODE_SETTINGS")
    if override:
        return Path(override)
    platform = platform or sys.platform
    home = home or Path.home()
    if platform.startswith("win"):
        appdata = env.get("APPDATA")
        base = Path(appdata) if appdata else home / "AppData" / "Roaming"
        return base / "Code" / "User" / "settings.json"
    if platform == "darwin":
        return home / "Library" / "Application Support" / "Code" / "User" / "settings.json"
    config = env.get("XDG_CONFIG_HOME")
    return (Path(config) if config else home / ".config") / "Code" / "User" / "settings.json"


def claude_json_path(env=None, home: Path | None = None) -> Path:
    env = os.environ if env is None else env
    override = env.get("HARNESS_CLAUDE_JSON")
    if override:
        return Path(override)
    config = env.get("CLAUDE_CONFIG_DIR")
    if config:
        return Path(config) / ".claude.json"
    return (home or Path.home()) / ".claude.json"


def repo_top(cwd: str | os.PathLike | None) -> Path | None:
    """cwd 에서 위로 올라가며 `.git` 이 있는 폴더(저장소 꼭대기). 없으면 None."""
    start = Path(cwd) if cwd else Path.cwd()
    try:
        start = start.resolve()
    except OSError:
        pass
    for parent in [start, *start.parents]:
        if (parent / ".git").exists():
            return parent
    return None


def main_checkout(top: Path | str) -> Path | None:
    """git worktree 꼭대기(top)의 본 저장소 폴더(#1138). worktree 가 아니면 None.

    worktree 의 `.git` 은 `gitdir: <본 저장소>/.git/worktrees/<이름>` 한 줄짜리 파일이고, 그 폴더의 `commondir` 가 본
    저장소의 `.git` 을 가리킨다(보통 상대 경로 `../..`). git 을 부르지 않고 이 두 파일만 읽는다 — 세션 시작 훅은 빨라야
    한다. 경로는 상대·절대, Windows(`C:/…`)·macOS·Linux 어느 모양이든 그대로 푼다.
    `.git` 이 폴더(일반 저장소), `commondir` 가 없음(서브모듈), 본 저장소가 bare 이거나 옮겨져 따라갈 수 없음 → None."""
    git = Path(top) / ".git"
    try:
        if not git.is_file():
            return None
        first = git.read_text(encoding="utf-8", errors="replace").splitlines()[0]
    except (OSError, IndexError):
        return None
    match = re.match(r"\s*gitdir:\s*(.+?)\s*$", first)
    if not match:
        return None
    gitdir = Path(match.group(1))
    if not gitdir.is_absolute():
        gitdir = Path(top) / gitdir
    try:
        common_text = (gitdir / "commondir").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None
    if not common_text:
        return None
    common = Path(common_text)
    if not common.is_absolute():
        common = gitdir / common
    try:
        common = common.resolve()
    except OSError:
        return None
    if common.name != ".git" or not common.is_dir():
        return None
    return common.parent


def registration_keys(top: Path | str) -> list[Path]:
    """저장소 꼭대기 top 의 local 등록이 `.claude.json` 에 남는 폴더 키를 찾을 순서대로(#1138).

    worktree 에서 `claude mcp add --scope local` 을 하면 Claude Code 는 본 저장소 폴더를 키로 남기고 거기서 읽는다(2026-12-14
    Windows 실측). 그래서 local 등록은 본 저장소와 그 worktree 모두가 함께 쓴다. 본 저장소 키를 먼저 보고, 예전 판이 worktree
    키로 남겼을 때를 대비해 worktree 키를 다음에 본다. worktree 가 아니면 top 하나."""
    top = Path(top)
    main = main_checkout(top)
    return [main, top] if main is not None and _norm(str(main)) != _norm(str(top)) else [top]


def _norm(path: str) -> str:
    text = str(path).replace("\\", "/").rstrip("/")
    return text.lower() if (os.name == "nt" or re.match(r"^[A-Za-z]:/", text)) else text


# --- JSONC ----------------------------------------------------------------------

class JsoncError(Exception):
    """설정 파일을 안전하게 읽거나 고칠 수 없다."""


_TOKEN_RE = re.compile(r"""
    (?P<ws>\s+)
  | (?P<line>//[^\n]*)
  | (?P<block>/\*.*?\*/)
  | (?P<str>"(?:[^"\\\n]|\\.)*")
  | (?P<punct>[{}\[\],:])
  | (?P<lit>-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null)
""", re.VERBOSE | re.DOTALL)


def _tokens(text: str):
    """(종류, 시작, 끝) 목록. 공백은 빼고 주석은 넣는다. 모르는 글자는 JsoncError."""
    out = []
    pos = 0
    while pos < len(text):
        m = _TOKEN_RE.match(text, pos)
        if not m:
            raise JsoncError(f"{pos}번째 글자를 읽지 못했어요: {text[pos:pos + 20]!r}")
        kind = m.lastgroup
        if kind != "ws":
            out.append((kind, m.start(), m.end()))
        pos = m.end()
    return out


@dataclass
class _Member:
    key: str
    key_start: int
    value_start: int
    value_end: int
    comma: tuple[int, int] | None  # 값 뒤 쉼표 위치


@dataclass
class Jsonc:
    text: str
    data: dict
    members: list
    open_brace: int
    close_brace: int
    comments: int


def parse_jsonc(text: str) -> Jsonc:
    """최상위가 객체인 JSONC 를 읽는다. 최상위 키가 겹치면 어느 값을 고칠지 몰라 JsoncError."""
    if text.startswith("﻿"):
        raise JsoncError("BOM 이 붙은 파일은 글자 위치가 어긋나 고치지 않아요")
    toks = _tokens(text)
    comments = sum(1 for k, _, _ in toks if k in ("line", "block"))
    code = [(k, s, e) for k, s, e in toks if k not in ("line", "block")]
    if not code:
        return Jsonc(text, {}, [], -1, -1, comments)  # 빈 파일
    i = 0

    def value(i):
        kind, s, e = code[i]
        if kind == "str" or kind == "lit":
            try:
                return json.loads(text[s:e]), i + 1
            except ValueError as exc:
                raise JsoncError(f"값을 읽지 못했어요: {text[s:e][:20]!r}") from exc
        if kind == "punct" and text[s] == "{":
            return obj(i)
        if kind == "punct" and text[s] == "[":
            out = []
            i += 1
            while True:
                if i >= len(code):
                    raise JsoncError("[ 가 닫히지 않았어요")
                if text[code[i][1]] == "]":
                    return out, i + 1
                v, i = value(i)
                out.append(v)
                if i < len(code) and text[code[i][1]] == ",":
                    i += 1
                elif i >= len(code) or text[code[i][1]] != "]":
                    raise JsoncError("배열 안에 쉼표가 없어요")
        raise JsoncError(f"값이 올 자리에 {text[s:e][:20]!r} 가 있어요")

    def obj(i, members=None):
        out = {}
        i += 1
        while True:
            if i >= len(code):
                raise JsoncError("{ 가 닫히지 않았어요")
            kind, s, e = code[i]
            if kind == "punct" and text[s] == "}":
                return out, i + 1
            if kind != "str":
                raise JsoncError(f"키가 올 자리에 {text[s:e][:20]!r} 가 있어요")
            key = json.loads(text[s:e])
            if i + 1 >= len(code) or text[code[i + 1][1]] != ":":
                raise JsoncError(f"키 {key!r} 뒤에 : 가 없어요")
            vstart = code[i + 2][1] if i + 2 < len(code) else len(text)
            v, j = value(i + 2)
            vend = code[j - 1][2]
            comma = None
            if j < len(code) and text[code[j][1]] == ",":
                comma = (code[j][1], code[j][2])
                j += 1
            elif j >= len(code) or text[code[j][1]] != "}":
                raise JsoncError(f"키 {key!r} 값 뒤에 쉼표가 없어요")
            if members is not None:
                if key in out:
                    raise JsoncError(f"최상위 키 {key!r} 가 두 번 있어요")
                members.append(_Member(key, s, vstart, vend, comma))
            out[key] = v
            i = j

    if code[0][0] != "punct" or text[code[0][1]] != "{":
        raise JsoncError("최상위가 { } 객체가 아니에요")
    members: list = []
    data, end = obj(0, members)
    if end != len(code):
        raise JsoncError("최상위 객체 뒤에 글자가 더 있어요")
    return Jsonc(text, data, members, code[0][1], code[end - 1][1], comments)


def read_jsonc(path: Path) -> dict:
    """설정 파일 값(dict). 파일이 없으면 빈 dict."""
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise JsoncError(f"읽지 못했어요: {exc}") from exc
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise JsoncError("UTF-8 이 아니에요") from exc
    return parse_jsonc(text).data


class _Remove:
    def __repr__(self):
        return "REMOVE"


REMOVE = _Remove()  # edit_jsonc 에서 "이 키를 지운다"


class Raw(str):
    """edit_jsonc 에 원래 글자 그대로 넣을 값(원복용, #1105). 들여쓰기·주석까지 연결 전 모양을 지킨다."""


def raw_value(text: str, key: str) -> str | None:
    """최상위 키 값의 원래 글자. 키가 없거나 읽지 못하면 None."""
    try:
        doc = parse_jsonc(text)
    except JsoncError:
        return None
    member = next((m for m in doc.members if m.key == key), None)
    return None if member is None else text[member.value_start:member.value_end]


def parse_raw(raw: str):
    """Raw 글자가 뜻하는 값. 읽지 못하면 JsoncError."""
    return parse_jsonc('{"v": ' + raw + "\n}").data["v"]


def _newline(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def _indent_of(text: str, member: _Member) -> str:
    line_start = text.rfind("\n", 0, member.key_start) + 1
    lead = text[line_start:member.key_start]
    return lead if lead.strip() == "" else "    "


def _dump(value, indent: str, nl: str) -> str:
    """값 글자. 최상위 키의 들여쓰기(indent)가 그 파일의 한 단계라 안쪽도 같은 폭으로 늘린다(#1105: 2칸 파일에
    4칸을 더해 중첩 객체가 6칸이 되던 것). Raw 는 그대로 넣는다."""
    if isinstance(value, Raw):
        return str(value)
    out = json.dumps(value, ensure_ascii=False, indent=indent or "    ")
    return out.replace("\n", nl + indent)


def edit_jsonc(text: str, changes: dict) -> str:
    """최상위 키를 바꾼 글자. changes 의 값이 `REMOVE` 면 키를 지운다. 결과를 다시 읽어 확인한다."""
    doc = parse_jsonc(text)
    nl = _newline(text)
    if doc.open_brace < 0:
        if text.strip():
            raise JsoncError("주석만 있는 파일은 고치지 않아요")
        text = "{" + nl + "}" + nl
        doc = parse_jsonc(text)
    expected = dict(doc.data)
    for key, value in changes.items():
        doc = parse_jsonc(text)
        member = next((m for m in doc.members if m.key == key), None)
        if value is REMOVE:
            expected.pop(key, None)
            if member is None:
                continue
            text = _remove_member(doc, member)
            continue
        expected[key] = parse_raw(value) if isinstance(value, Raw) else value
        if member is not None:
            indent = _indent_of(text, member)
            text = text[:member.value_start] + _dump(value, indent, nl) + text[member.value_end:]
            continue
        if doc.members:
            last = doc.members[-1]
            indent = _indent_of(text, last)
            piece = f'{json.dumps(key, ensure_ascii=False)}: {_dump(value, indent, nl)}'
            if last.comma:  # 끝 쉼표가 있는 파일: 같은 모양을 지킨다
                at = last.comma[1]
                text = text[:at] + nl + indent + piece + "," + text[at:]
            else:
                at = last.value_end
                text = text[:at] + "," + nl + indent + piece + text[at:]
        else:
            indent = "    "
            piece = f'{json.dumps(key, ensure_ascii=False)}: {_dump(value, indent, nl)}'
            at = doc.open_brace + 1
            text = text[:at] + nl + indent + piece + nl + text[at:]
    after = parse_jsonc(text)
    if after.data != expected:
        raise JsoncError("고친 결과를 다시 읽으니 기대한 값과 달라 쓰지 않아요")
    return text


def _remove_member(doc: Jsonc, member: _Member) -> str:
    text = doc.text
    idx = doc.members.index(member)
    line_start = text.rfind("\n", 0, member.key_start) + 1
    start = line_start if text[line_start:member.key_start].strip() == "" else member.key_start
    if member.comma:
        end = member.comma[1]
        # 같은 줄 끝의 줄바꿈까지 지운다(그 사이에 주석이 있으면 남긴다)
        rest = text[end:]
        m = re.match(r"[ \t]*\r?\n", rest)
        if m:
            end += m.end()
        elif start == line_start:
            start = member.key_start
        return text[:start] + text[end:]
    # 마지막 키: 앞 키의 쉼표를 지운다
    if idx > 0 and doc.members[idx - 1].comma:
        cs, ce = doc.members[idx - 1].comma
        between = text[ce:start]
        if "/" in between:  # 사이에 주석이 있으면 위치를 짐작하지 않는다
            raise JsoncError(f"키 {member.key!r} 앞에 주석이 있어 안전하게 지울 수 없어요")
        prev_end = doc.members[idx - 1].value_end
        return text[:prev_end] + text[member.value_end:]
    return text[:start] + text[member.value_end:]


def write_settings(path: Path, changes: dict) -> None:
    """설정 파일의 최상위 키를 바꿔 쓴다. 주석이 줄거나 값이 기대와 다르면 쓰지 않는다(JsoncError)."""
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        raw = b""
    except OSError as exc:
        raise JsoncError(f"읽지 못했어요: {exc}") from exc
    bom = raw.startswith(b"\xef\xbb\xbf")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise JsoncError("UTF-8 이 아니에요") from exc
    before_comments = parse_jsonc(text).comments
    new_text = edit_jsonc(text, changes)
    if new_text == text:
        return
    # 원래 글자(Raw)를 되돌리면 그 안의 주석이 돌아와 늘 수 있다. 줄어드는 것만 막는다.
    if parse_jsonc(new_text).comments < before_comments:
        raise JsoncError("고치면 주석이 사라져 쓰지 않아요")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".harness-tmp")
    tmp.write_bytes((b"\xef\xbb\xbf" if bom else b"") + new_text.encode("utf-8"))
    os.replace(tmp, path)


# --- Claude Code 등록 -----------------------------------------------------------

def registration(project: Path | str, env=None) -> tuple[bool, dict | None]:
    """(읽었는가, 등록 항목). 파일을 못 읽으면 (False, None), 등록이 없으면 (True, None).

    `projects` 키 중 project 와 같은 폴더(대소문자·구분자 차이 무시)를 찾는다."""
    path = claude_json_path(env)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return True, None
    except (OSError, ValueError):
        return False, None
    projects = data.get("projects") if isinstance(data, dict) else None
    if not isinstance(projects, dict):
        return True, None
    want = _norm(str(project))
    for key, value in projects.items():
        if isinstance(key, str) and _norm(key) == want and isinstance(value, dict):
            servers = value.get("mcpServers")
            if isinstance(servers, dict) and isinstance(servers.get(SERVER_NAME), dict):
                return True, servers[SERVER_NAME]
    return True, None


def find_registration(top: Path | str, env=None) -> tuple[bool, dict | None, Path]:
    """저장소 꼭대기 top 의 adt-vscode 등록(#1138). (읽었는가, 등록 항목, 등록 키 폴더).

    `registration_keys` 순서로 찾는다. 못 찾으면 키 폴더는 Claude Code 가 새로 남길 곳(본 저장소 또는 top)이다."""
    keys = registration_keys(top)
    for folder in keys:
        readable, entry = registration(folder, env)
        if not readable:
            return False, None, folder
        if entry is not None:
            return True, entry, folder
    return True, None, keys[0]


def bearer_of(entry: dict | None) -> str | None:
    """등록 항목의 Authorization 헤더에서 토큰만. 없으면 None."""
    headers = entry.get("headers") if isinstance(entry, dict) else None
    if not isinstance(headers, dict):
        return None
    for name, value in headers.items():
        if isinstance(name, str) and name.lower() == "authorization" and isinstance(value, str):
            m = re.match(r"^\s*Bearer\s+(\S+)\s*$", value)
            if m:
                return m.group(1)
    return None


def mask(text: str, *secrets: str | None) -> str:
    for secret in secrets:
        if secret:
            text = text.replace(secret, "***")
    return re.sub(r"(?i)(Bearer\s+)\S+", r"\1***", text)


# --- 연결 확인 ------------------------------------------------------------------

@dataclass
class Probe:
    state: str  # ok | not_listening | unauthorized | error
    destinations: tuple[str, ...] = ()
    detail: str = ""


def _post(conn, path, body, headers):
    conn.request("POST", path, body=json.dumps(body).encode("utf-8"), headers=headers)
    resp = conn.getresponse()
    raw = resp.read()
    return resp.status, resp.getheader("Mcp-Session-Id"), raw.decode("utf-8", "replace")


def _messages(body: str):
    """JSON 또는 event-stream 응답에서 JSON-RPC 메시지들."""
    out = []
    for line in body.splitlines():
        line = line.strip()
        if line.startswith("data:"):
            line = line[5:].strip()
        if line.startswith("{"):
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    if not out and body.strip().startswith("{"):
        try:
            out.append(json.loads(body))
        except ValueError:
            pass
    return out


def _rejected(status: int, body: str) -> bool:
    """토큰 거절. 확장 1.2.1 은 401 이 아니라 400 과 "invalid bearer token"·"invalid Authorization header" 를 준다(2026-12-12 실측)."""
    if status in (401, 403):
        return True
    low = (body or "").lower()
    return status == 400 and ("bearer token" in low or "authorization header" in low)


def parse_destination_list(text: str) -> tuple[str, ...] | None:
    """`[Z5U_080]`, `[]`, JSON 배열 모두 받는다. 모양이 다르면 None."""
    text = (text or "").strip()
    try:
        value = json.loads(text)
        if isinstance(value, list) and all(isinstance(v, str) for v in value):
            return tuple(v.strip() for v in value if v.strip())
    except ValueError:
        pass
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        if not inner:
            return ()
        parts = [p.strip().strip("\"'") for p in inner.split(",")]
        if all(re.fullmatch(r"[A-Za-z0-9_]+", p) for p in parts):
            return tuple(parts)
    return None


@dataclass
class ToolCall:
    state: str  # ok | tool_error | not_listening | unauthorized | error
    text: str = ""
    detail: str = ""


def call_tool(url: str, token: str | None, name: str, arguments: dict,
              connect_timeout: float = 0.5, timeout: float = 2.0) -> ToolCall:
    """VS Code ADT MCP 도구 하나를 부른다(initialize → initialized → tools/call). 어떤 실패도 예외로 내지 않는다.

    `ok` 면 text 가 도구 결과 글자, `tool_error` 면 도구가 isError 로 돌려준 글자다. 토큰은 detail 에 넣지 않는다."""
    try:
        parts = urlsplit(url)
        host = parts.hostname or "127.0.0.1"
        if host == "localhost":
            host = "127.0.0.1"  # 확장은 127.0.0.1 에서 듣는다. Windows 의 ::1 시도로 늦어지지 않게
        port = parts.port or (443 if parts.scheme == "https" else 80)
        path = parts.path or "/"
        if parts.scheme != "http":
            return ToolCall("error", detail="http 가 아닌 주소라 확인하지 않았어요")
    except ValueError:
        return ToolCall("error", detail="등록된 주소를 읽지 못했어요")
    try:
        sock = socket.create_connection((host, port), timeout=connect_timeout)
    except (ConnectionRefusedError, socket.timeout, TimeoutError):
        return ToolCall("not_listening")
    except OSError as exc:
        return ToolCall("not_listening", detail=type(exc).__name__)
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    conn.sock = sock
    sock.settimeout(timeout)
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        status, sid, body = _post(conn, path, {
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                       "clientInfo": {"name": "harness-adt-check", "version": "1"}}}, headers)
        if _rejected(status, body):
            return ToolCall("unauthorized", detail=f"HTTP {status}")
        if status != 200:
            return ToolCall("error", detail=f"initialize HTTP {status}")
        if sid:
            headers["Mcp-Session-Id"] = sid
        _post(conn, path, {"jsonrpc": "2.0", "method": "notifications/initialized"}, headers)
        status, _, body = _post(conn, path, {
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": name, "arguments": arguments}}, headers)
        if _rejected(status, body):
            return ToolCall("unauthorized", detail=f"HTTP {status}")
        if status != 200:
            return ToolCall("error", detail=f"tools/call HTTP {status}")
        for msg in _messages(body):
            if msg.get("id") != 2:
                continue
            result = msg.get("result")
            if not isinstance(result, dict):
                return ToolCall("error", detail="도구가 오류를 돌려줬어요")
            text = "".join(c.get("text", "") for c in result.get("content") or [] if isinstance(c, dict))
            return ToolCall("tool_error" if result.get("isError") else "ok", text=text)
        return ToolCall("error", detail="응답에 결과가 없어요")
    except (socket.timeout, TimeoutError):
        return ToolCall("error", detail="응답이 늦어 기다리지 않았어요")
    except (OSError, http.client.HTTPException, ValueError) as exc:
        return ToolCall("error", detail=type(exc).__name__)
    finally:
        conn.close()


def probe(url: str, token: str | None, connect_timeout: float = 0.5, timeout: float = 2.0) -> Probe:
    """`abap_destination_list` 까지 불러 본다. 어떤 실패도 예외로 내지 않는다."""
    call = call_tool(url, token, "abap_destination_list", {}, connect_timeout, timeout)
    if call.state in ("not_listening", "unauthorized", "error"):
        return Probe(call.state, detail=call.detail)
    if call.state == "tool_error":
        if "NOT_LOGGED_ON" in call.text.upper():
            return Probe("ok", ())
        return Probe("error", detail="도구가 오류를 돌려줬어요")
    dests = parse_destination_list(call.text)
    if dests is None:
        return Probe("error", detail="destination 목록 모양을 읽지 못했어요")
    return Probe("ok", dests)


# 로그온 여부를 실제로 묻는 도구(#1112). `abap_destination_list` 는 VS Code 로그온이 끊긴 뒤에도 destination 을 그대로
# 돌려주고 `abap_repository_list_creatable_types` 는 끊겨도 성공한다(2026-12-13 080 실측). 검색은 SAP 에 요청을 보내므로
# 끊겼으면 "The user is logged off, a relogon attempt failed or was not yet performed." 로 바로 실패한다.
LOGON_PROBE_TOOL = "abap_repository_search_object"
LOGON_PROBE_PATTERN = "CL_ABAP_UNIT_ASSERT"


def looks_logged_off(text: str) -> bool:
    upper = (text or "").upper()
    # 끊긴 뒤 읽기 도구는 "No ABAP project found for destination: Z5U_080" 으로도 실패한다(2026-12-23 Windows 실측, #1154).
    return ("LOGGED OFF" in upper or "NOT_LOGGED_ON" in upper or "NOT LOGGED ON" in upper
            or "NO ABAP PROJECT FOUND" in upper)


def looks_access_denied(text: str) -> bool:
    """VS Code 설정의 허용 destination 밖이면 "Destination access denied. ... not permitted by the current ADT MCP Server
    access restrictions preferences." 로 답한다(2026-12-13 실측)."""
    upper = (text or "").upper()
    return "DESTINATION ACCESS DENIED" in upper or "ACCESS RESTRICTIONS" in upper


def logon_state(url: str, token: str | None, destination: str,
                connect_timeout: float = 0.5, timeout: float = 2.0) -> str:
    """destination 에 지금 로그온돼 있는가: on | off | denied | unknown. denied 는 VS Code 의 허용 destination 밖.
    어떤 실패도 예외로 내지 않고, 모르면 unknown 이다."""
    call = call_tool(url, token, LOGON_PROBE_TOOL,
                     {"destination": destination, "pattern": LOGON_PROBE_PATTERN, "maximumResults": 1},
                     connect_timeout, timeout)
    if call.state == "ok":
        return "on"
    if call.state == "tool_error" and looks_logged_off(call.text):
        return "off"
    if call.state == "tool_error" and looks_access_denied(call.text):
        return "denied"
    return "unknown"


def registered_entry(cwd: str | os.PathLike):
    """cwd 에서 저장소 꼭대기까지 올라가며 찾은 (등록된 폴더, adt-vscode 등록 항목). 없으면 None, 못 읽으면 ("?", None).

    저장소 꼭대기에서는 `registration_keys` 로 찾는다(worktree 면 본 저장소 키 먼저, #1138). 본 저장소 키로 찾았어도 돌려주는
    폴더는 지금 작업 중인 worktree 꼭대기다 — 부르는 쪽이 그 폴더의 `env/adt-tiers.yaml` 을 읽는다."""
    start = Path(cwd)
    top = repo_top(start)
    try:
        start = start.resolve()
    except OSError:
        pass
    chain = [start, *start.parents]
    if top is not None and top in chain:
        chain = chain[: chain.index(top)]
    for folder in chain:
        readable, entry = registration(folder)
        if not readable:
            return "?", None
        if entry is not None:
            return folder, entry
    if top is None:
        return None
    readable, entry, _key = find_registration(top)
    if not readable:
        return "?", None
    return (top, entry) if entry is not None else None
