"""세션과 요청 상태. 세션은 sessions.json 에 원자적으로 저장하고, 대기 중인 요청은 저장하지 않는다(web-console.md §3)."""
from __future__ import annotations

import json
import os
import queue
import re
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Callable

import context_usage
import flows
import platform_compat
from docfiles import SKIP_DIRS
from secrets_mask import mask_secrets

LOG_LIMIT = 200
REQUEST_KEEP = 200
SAVE_INTERVAL = 2.0
MAX_SESSIONS = 500
MAX_PENDING_REQUESTS = 100
LATE_JOIN_SECONDS = 30  # 사람이 control 쪽 요청에 답한 뒤 늦게 온 승인 훅을 카드 없이 넘기는 시간(#952)
MAX_SKILL_STATES = 100
MAX_SUBAGENTS = 200
MAX_PENDING_STOP = 20
MAX_CHANGED_FILES = 500
MAX_PR_LINKS = 50
CHAT_LIMIT = 200  # 세션마다 남기는 대화 항목 수
# managed.py _launch 가 임시 세션에 적는 키. rekey 가 실제 id 세션과 합칠 때 옮긴다. ended 는 일부러 뺐다(init 이 왔으니 살아 있는 세션이라, 실제 세션 기본값 False 가 맞다)
LAUNCH_KEYS = ("starting", "managed_alive", "modelChoice", "effortChoice", "permissionChoice", "forkedFrom", "startChecks")
CHAT_TEXT_LIMIT = 8000  # 항목 하나의 글자 수
SUBSCRIBER_MAXSIZE = 1000
REMOVED_KEEP_SECONDS = 600.0  # 목록에서 지운 세션을 되돌릴 수 있게 들고 있는 시간(화면의 되돌리기는 6초지만, 새로 고침·재시작에도 남게 넉넉히)
REMOVED_LIMIT = 100
REMOVE_BLOCKED = "멈춘 뒤 지울 수 있어요"
TERMINAL_IDLE_SECONDS = 600.0  # 터미널 세션은 이만큼 신호가 없으면 쉬는 상태로 본다(Esc 로 끊으면 Stop 이 오지 않는다)
REPLACE_RETRIES = 5
REPLACE_RETRY_DELAY = 0.05
# 새 세션 점검 항목(sync, version, update, reload). 상태: pending(대기) / done(했음) / skipped(건너뜀)
START_CHECK_IDS = ("sync", "version", "update", "reload")
CHECK_PENDING, CHECK_DONE, CHECK_SKIPPED = "pending", "done", "skipped"
CHECK_FAIL, CHECK_UNKNOWN = "fail", "unknown"  # 훅·판 확인 결과: 다시 필요 / 확인 못 함(#1059)

# 제목 우선순위: SessionStart 의 session_title > 첫 요청 글 > 폴더 이름
TITLE_FOLDER, TITLE_PROMPT, TITLE_SESSION = 1, 2, 3

_DROP_TAGS = "system-reminder|task-notification|local-command-stdout|local-command-caveat"
_DROP_BLOCK = re.compile(rf"<({_DROP_TAGS})\b[^>]*>.*?</\1\s*>", re.S)
_DROP_OPEN = re.compile(rf"<({_DROP_TAGS})\b[^>]*>.*\Z", re.S)
_COMMAND_TAG = re.compile(r"<command-[a-z-]+>")
# 옛 판이 60자로 잘라 저장한 이름은 여는 태그의 > 가 없다 — 줄 끝까지를 태그로 본다
_CROSS_SESSION = re.compile(r"<cross-session-message\b[^>\n]*(?:>|$)|</cross-session-message\s*>", re.M)
_PLACEHOLDER = re.compile(r"\[Image #\d+\]|\[Image: source: [^\]]*\]|\[Pasted text #\d+[^\]]*\]")
_BRANCH = re.compile(r"^[A-Za-z]+/(\d+)-(.+)$")


def prompt_title(text: str) -> str:
    """프롬프트 전체 글에서 세션 이름이 될 한 줄을 고른다. 사람이 쓴 글이 아니거나 슬래시 명령이면 빈 문자열."""
    text = str(text or "")
    text = _DROP_BLOCK.sub("", text)
    text = _DROP_OPEN.sub("", text)
    if _COMMAND_TAG.search(text):
        return ""
    cross = bool(_CROSS_SESSION.search(text))
    text = _CROSS_SESSION.sub("", text)
    text = _PLACEHOLDER.sub("", text)
    for line in text.split("\n"):
        line = line.strip()
        if line:
            if line.startswith("/"):
                return ""
            return ("다른 세션: " if cross else "") + line
    return ""


def chat_clean(text: str) -> str:
    """대화에 남길 내 말. 시스템 블록(task-notification, system-reminder, local-command-*)을 걷어 내고, 남는 글이 없으면 빈 문자열."""
    text = _DROP_OPEN.sub("", _DROP_BLOCK.sub("", str(text or "")))
    return text.strip()


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and v not in (float("inf"), float("-inf")) else None


def _options_of(spec) -> list[dict] | None:
    """enum(+enumNames)·oneOf/anyOf(const+title) 에서 고를 값 목록. 모양이 이상하면 None."""
    if isinstance(spec.get("enum"), list):
        names = spec.get("enumNames") if isinstance(spec.get("enumNames"), list) else []
        vals = spec["enum"]
        if not vals or not all(isinstance(v, str) for v in vals):
            return None
        return [{"value": v, "label": str(names[i]) if i < len(names) and isinstance(names[i], str) and names[i] else v} for i, v in enumerate(vals)]
    for key in ("oneOf", "anyOf"):
        if isinstance(spec.get(key), list):
            out = []
            for o in spec[key]:
                if not isinstance(o, dict) or not isinstance(o.get("const"), str):
                    return None
                out.append({"value": o["const"], "label": str(o.get("title") or o["const"])})
            return out or None
    return None


def elicitation_fields(schema, order=None) -> list[dict] | None:
    """MCP elicitation 의 requested_schema 를 화면·검증이 같이 쓰는 필드 목록으로 정리한다(property_order 순서).
    지원하지 못하는 모양(객체 아님·알 수 없는 타입·중첩)이면 None — 지어내지 않고 호출한 쪽이 닫는다."""
    if not isinstance(schema, dict) or schema.get("type") not in (None, "object") or not isinstance(schema.get("properties"), dict):
        return None
    props = schema["properties"]
    required = schema.get("required") if isinstance(schema.get("required"), list) else []
    keys = [k for k in (order if isinstance(order, list) else []) if isinstance(k, str) and k in props]
    keys += [k for k in props if k not in keys]
    fields = []
    for key in keys:
        spec = props[key]
        if not isinstance(spec, dict):
            return None
        f = {"key": key, "title": str(spec.get("title") or key)[:200], "description": str(spec.get("description") or "")[:500],
             "required": key in required, "default": spec.get("default")}
        t = spec.get("type")
        if t == "array":
            items = spec.get("items") if isinstance(spec.get("items"), dict) else {}
            opts = _options_of(items)
            if opts is None:
                return None
            f.update(type="multi", options=opts, minItems=_num(spec.get("minItems")), maxItems=_num(spec.get("maxItems")))
        elif _options_of(spec) is not None:
            f.update(type="enum", options=_options_of(spec))
        elif t == "string":
            f.update(type="string", format=str(spec.get("format") or ""), minLength=_num(spec.get("minLength")), maxLength=_num(spec.get("maxLength")))
        elif t in ("number", "integer"):
            f.update(type=t, minimum=_num(spec.get("minimum")), maximum=_num(spec.get("maximum")))
        elif t == "boolean":
            f.update(type="boolean")
        else:
            return None
        fields.append(f)
    return fields


def elicitation_summary(content, fields=None) -> str:
    """보낸 값 요약. 칸 제목=값 을 이어 붙인다. fields(elicitation_fields 결과)가 있으면 키 대신 칸 제목, 보기 값 대신 보기 이름을 쓴다."""
    if not isinstance(content, dict) or not content:
        return ""
    by_key = {f["key"]: f for f in fields or []}
    parts = []
    for k, v in content.items():
        f = by_key.get(k) or {}
        labels = {o["value"]: o["label"] for o in f.get("options") or []}
        if isinstance(v, bool):
            v = "예" if v else "아니오"
        elif isinstance(v, list):
            v = ", ".join(str(labels.get(x, x)) for x in v)
        elif isinstance(v, str):
            v = labels.get(v, v)
        parts.append(f"{f.get('title') or k}={' '.join(str(v).split())}")
    return ", ".join(parts)[:300]


def request_title(kind: str, tool_name, tool_input) -> str:
    """대화에 남길 요청 제목. 질문이면 첫 질문 글, 승인이면 도구 이름."""
    if kind == "elicitation" and isinstance(tool_input, dict):
        return f"연결 도구({str(tool_input.get('server') or '?')[:60]})가 묻는 것: " + " ".join(str(tool_input.get("message") or "").split())[:120]
    if kind == "question" and isinstance(tool_input, dict):
        for q in tool_input.get("questions") or []:
            if isinstance(q, dict) and str(q.get("question") or q.get("header") or "").strip():
                return " ".join(str(q.get("question") or q.get("header")).split())[:200]
        return "질문"
    if tool_name == "ExitPlanMode":
        return "계획 확인"  # 계획 모드에서 AI 가 계획을 다 세우고 진행해도 되는지 묻는 요청(#861)
    mcp = mcp_request_info(tool_name, tool_input=tool_input)
    if mcp:
        where = " · ".join(v for v in (mcp.get("destination"), mcp.get("object")) if v)
        return (f"연결 도구({mcp['server']})의 {mcp['tool']} 사용" + (f" ({where})" if where else ""))[:140]
    return str(tool_name or "도구")[:100] + " 사용"


def request_answer(r) -> str:
    """처리된 요청의 답 요약. 응답 구조를 알 수 없으면 outcome 만 쓴다(답을 지어내지 않는다)."""
    if r.status != "answered":
        return r.outcome or "닫혔어요"
    if r.kind == "elicitation":
        action = r.response.get("action") if isinstance(r.response, dict) else None
        if action == "accept":
            ti = r.tool_input if isinstance(r.tool_input, dict) else {}
            got = elicitation_summary(r.response.get("content"), elicitation_fields(ti.get("schema"), ti.get("propertyOrder")))
            return "보냈어요" + (": " + got if got else "")
        return {"decline": "거절했어요", "cancel": "닫았어요"}.get(action, r.outcome or "처리했어요")
    out = r.response.get("hookSpecificOutput") if isinstance(r.response, dict) else None
    out = out if isinstance(out, dict) else {}
    if r.kind == "question":
        answers = (out.get("updatedInput") or {}).get("answers") if isinstance(out.get("updatedInput"), dict) else None
        if isinstance(answers, dict):
            values = [" ".join(str(v).split()) for v in answers.values() if isinstance(v, str) and v.strip()]
            if values:
                return " / ".join(values)[:400]
        return r.outcome or "답했어요"
    decision = out.get("decision") if isinstance(out.get("decision"), dict) else {}
    plan = r.tool_name == "ExitPlanMode"
    if decision.get("behavior") == "allow":
        return "이 계획대로 진행하기로 했어요" if plan else "허락했어요(이 세션에서 다시 묻지 않기)" if decision.get("updatedPermissions") else "허락했어요"
    if decision.get("behavior") == "deny":
        return "고쳐 달라고 했어요" if plan else "거절했어요"
    return r.outcome or "처리했어요"


# 스킬 이름의 쉬운 말. static/app.js 의 SKILL_LABELS 와 같게 둔다.
SKILL_TITLES = {
    "start": "작업 시작", "sync": "최신 받기", "deliver": "제출하기", "wrapup": "이슈로 남기기", "srs": "요구사항 문서",
    "spec": "개발 Spec", "scaffold": "구조 만들기", "atc": "ATC 고치기", "prs": "내 PR", "approvals": "승인 기다림",
    "version": "버전 보기", "update": "업데이트", "open": "콘솔 열기",
}


def display_title(s: dict) -> str:
    """화면에 보일 이름. 요청 글 이름이 아직 없으면 브랜치·스킬·폴더 순으로 대신한다(저장값은 바꾸지 않는다)."""
    if s.get("title_rank", 0) >= TITLE_PROMPT and s.get("title"):
        return s["title"]
    m = _BRANCH.match(str(s.get("branch") or ""))
    if m:
        return f"#{m.group(1)} " + " ".join(m.group(2).replace("-", " ").split())
    turn = s.get("turn") if isinstance(s.get("turn"), dict) else {}
    skill = str(s.get("currentSkill") or turn.get("skill") or "")
    cwd = str(s.get("cwd") or "")
    folder = re.split(r"[\\/]", cwd.rstrip("/\\"))[-1] or cwd  # Windows 경로를 Linux 에서 읽어도 폴더 이름만
    tail = f" · {folder}" if folder else ""
    if skill:  # 하네스 스킬만 네임스페이스를 뗀다. 다른 플러그인 스킬(`foo:spec`)엔 하네스 제목을 붙이지 않는다(훅의 스킬 이름과 같은 규칙, Cozy Office 9회차 B)
        name = skill.split(":", 1)[1] if skill.startswith("harness:") else skill
        return SKILL_TITLES.get(name, name) + tail  # 같은 스킬 세션이 여럿이어도 폴더로 가려 본다
    return "이름 없는 세션" + tail


def _short(value, limit: int = 60) -> str:
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", str(value))
    return " ".join(text.split())[:limit]


def mcp_target(tool_input) -> dict:
    """승인 요약에 보일 대상(#1144): SAP destination(Z5U_080 등)과 오브젝트 이름. 넘기는 값에 없으면 그 키를 두지 않는다(지어내지 않는다).

    오브젝트 이름은 공식 ADT MCP 의 objectIdentifier(objectName·objectType, affFileName, uri 끝), abap_object_create 의 objectContent
    (JSON 글자의 name), 커뮤니티 도구의 objectName·name·objectSourceUrl 끝에서 찾는다."""
    if not isinstance(tool_input, dict):
        return {}
    out = {}
    dest = tool_input.get("destination")
    if isinstance(dest, str) and dest.strip():
        out["destination"] = _short(dest)
    name = ""
    ident = tool_input.get("objectIdentifier")
    if isinstance(ident, dict):
        if isinstance(ident.get("objectName"), str) and ident["objectName"].strip():
            kind = ident.get("objectType")
            name = ident["objectName"].strip() + (f" ({kind.strip()})" if isinstance(kind, str) and kind.strip() else "")
        elif isinstance(ident.get("affFileName"), str) and ident["affFileName"].strip():
            name = ident["affFileName"].strip()
        elif isinstance(ident.get("uri"), str) and ident["uri"].strip():
            name = _url_tail(ident["uri"])
    if not name:
        content = tool_input.get("objectContent")
        if isinstance(content, str):
            try:
                content = json.loads(content)
            except ValueError:
                content = None
        if isinstance(content, dict) and isinstance(content.get("name"), str) and content["name"].strip():
            name = content["name"].strip()
    if not name:
        for key in ("objectName", "name"):
            if isinstance(tool_input.get(key), str) and tool_input[key].strip():
                name = tool_input[key].strip()
                break
    if not name and isinstance(tool_input.get("objectSourceUrl"), str):
        name = _url_tail(tool_input["objectSourceUrl"])
    if name:
        out["object"] = _short(name)
    return out


def _url_tail(url: str) -> str:
    """ADT 주소의 오브젝트 이름 부분(/oo/classes/zcl_x/source/main → zcl_x). 모양이 다르면 마지막 조각."""
    from urllib.parse import unquote, urlsplit  # noqa: PLC0415
    path = unquote(urlsplit(url.strip()).path or url.strip()).rstrip("/")
    path = re.sub(r"/source/main$", "", path, flags=re.IGNORECASE)
    return path.rsplit("/", 1)[-1]


def mcp_request_info(tool_name, known: dict | None = None, tool_input=None) -> dict:
    """MCP 도구(mcp__<서버>__<도구>) 승인이면 {"server", "tool", "display"}(+ 아는 경우 "destination"·"object"), 아니면 {}.
    claude 가 서버 이름·display_name 을 줬으면(known) 그것을 우선한다.
    서버 이름에 밑줄 둘이 들어 있으면 도구 이름으로는 나눌 수 없어 known 이 없을 때는 첫 구분에서 나눈다."""
    name = str(tool_name or "")
    if not name.startswith("mcp__"):
        return {}
    known = known if isinstance(known, dict) else {}
    server, _, tool = name[5:].partition("__")
    server = str(known.get("server") or server)[:100]
    if server and name.startswith(f"mcp__{server}__"):
        tool = name[len(f"mcp__{server}__"):]
    return {"server": server, "tool": tool[:100], "display": str(known.get("display") or "")[:100], **mcp_target(tool_input)}


# claude 가 알려 주는 MCP 서버 상태(init·mcp_status)를 쉬운 말로. (쉬운 말, 문제인가)
MCP_STATUS_TEXT = {
    "connected": ("연결됐어요", False),
    "failed": ("연결하지 못했어요", True),
    "needs-auth": ("로그인이 필요해요(터미널에서 /mcp 로 로그인해 주세요)", True),
    "pending": ("연결하는 중이에요", False),
    "disabled": ("꺼져 있어요", False),
}


def mcp_servers_of(raw) -> list[dict]:
    """claude 가 준 mcp_servers·mcpServers 를 [{name, status, error}] 로 줄인다. 모양이 다르면 빈 목록."""
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw:
        if isinstance(item, dict) and isinstance(item.get("name"), str) and item["name"]:
            out.append({"name": item["name"][:100], "status": str(item.get("status") or "")[:40],
                        "error": str(item.get("error") or "")[:300],
                        "scope": str(item.get("scope") or item.get("source") or "")[:40]})  # 출처 필드가 오면 커넥터 구분에 쓴다(없으면 이름으로)
    return out


def mcp_is_connector(sv: dict) -> bool:
    """claude.ai 계정에 연결된 커넥터(Gmail·Slack 등)인가. 프로젝트 .mcp.json·플러그인 서버와 구분한다(#1042)."""
    return str(sv.get("name") or "").lower().startswith("claude.ai ") or str(sv.get("scope") or "").lower() == "claude.ai"


def mcp_view(s: dict) -> dict:
    """세션 화면의 MCP 연결 상태. state: unknown(터미널 세션은 init 을 못 받아 모름) / none(보일 것 없음: 끝난 세션·서버 없음) /
    ok(모두 연결됨, 화면은 조용히) / problem(실패·로그인 필요가 있음). 모르는 상태 이름은 '확인 못 함' 으로 두고 문제로 본다."""
    if not s.get("managed"):
        return {"state": "unknown", "servers": [], "canReconnect": False}
    servers = s.get("mcpServers") if isinstance(s.get("mcpServers"), list) else []
    if not s.get("managed_alive") or not servers:
        return {"state": "none", "servers": [], "canReconnect": False}
    items = []
    dropped = s.get("mcpDropped") if isinstance(s.get("mcpDropped"), dict) else {}
    for sv in servers:
        if sv.get("status") == "needs-auth" and mcp_is_connector(sv):
            continue  # claude.ai 커넥터(Gmail·Slack 등)의 로그인 전은 이 작업과 무관하다. 문제로 치지도, 보이지도 않는다(2026-12-10 사용자 지적, #1042 는 접기만 했다)
        if sv.get("status") == "connected" and sv["name"] in dropped:
            # 상태는 연결됨인데 도구 호출이 연결 실패로 끝났다(#1147, VS Code 를 다시 켜면 adt-vscode 가 이렇게 끊긴다). 연결됨이라 하지 않는다
            items.append({"name": sv["name"], "status": "dropped", "label": "도구 호출이 연결 실패로 끝났어요(VS Code 를 다시 켰다면 다시 연결하세요)",
                          "problem": True, "error": str(dropped[sv["name"]])[:200], "canReconnect": True})
            continue
        text, bad = MCP_STATUS_TEXT.get(sv.get("status"), (f"상태를 확인하지 못했어요({sv.get('status') or '비어 있어요'})", True))
        items.append({"name": sv["name"], "status": sv.get("status", ""), "label": text, "problem": bad, "error": sv.get("error", ""),
                      "canReconnect": sv.get("status") == "failed" or text.startswith("상태를")})  # 로그인은 다시 연결로 안 풀린다
    if not items:
        return {"state": "ok", "servers": [], "canReconnect": True}
    bad_any = any(i["problem"] for i in items)
    return {"state": "problem" if bad_any else "ok", "servers": items, "canReconnect": True}


class RequestLimit(Exception):
    """대기 중인 요청이 너무 많다. 호출한 쪽은 요청을 조용히 허용하지 말고 터미널로 넘기거나 거부해야 한다."""


class Subscriber(queue.Queue):
    """SSE 구독자 한 명의 큐. 가득 차면 closed 로 표시하고, 연결 쪽이 끊어서 브라우저가 다시 붙게 한다."""

    def __init__(self):
        super().__init__(maxsize=SUBSCRIBER_MAXSIZE)
        self.closed = False


def describe_suggestions(suggestions) -> list[str]:
    """permission_suggestions 를 사람이 읽는 문장으로 바꾼다. 화면은 이 문장을 '허용하고 다시 묻지 않기' 위에 보여 준다."""
    out: list[str] = []
    for sug in suggestions or []:
        if not isinstance(sug, dict):
            out.append("알 수 없는 제안")
            continue
        kind = sug.get("type")
        dest = {"session": "이 세션", "localSettings": "이 폴더의 로컬 설정", "projectSettings": "프로젝트 설정",
                "userSettings": "사용자 설정"}.get(sug.get("destination"), str(sug.get("destination") or "이 세션"))
        if kind in ("addRules", "replaceRules", "removeRules"):
            verb = {"addRules": "추가", "replaceRules": "교체", "removeRules": "제거"}[kind]
            behavior = {"allow": "허용", "deny": "거부", "ask": "묻기"}.get(sug.get("behavior"), str(sug.get("behavior") or ""))
            rules = [r for r in sug.get("rules") or [] if isinstance(r, dict)]
            if not rules:
                out.append(f"{dest}: 규칙 {verb}({behavior})")
            for r in rules:
                content = r.get("ruleContent")
                name = str(r.get("toolName", "?"))
                out.append(f"{dest}: {behavior} 규칙 {verb} - {name}({content})" if content else f"{dest}: {behavior} 규칙 {verb} - {name} 전체")
        elif kind == "setMode":
            out.append(f"{dest}: 권한 모드를 {sug.get('mode')} 로 변경")
        elif kind in ("addDirectories", "removeDirectories"):
            verb = "추가" if kind == "addDirectories" else "제거"
            out.append(f"{dest}: 접근 폴더 {verb} - " + ", ".join(str(d) for d in sug.get("directories") or []))
        else:
            out.append(f"{dest}: {kind}")
    return out


def session_suggestions(suggestions) -> list[dict]:
    """'이 세션에서 다시 묻지 않기' 로 돌려줄 제안(#1018). 허용 규칙 추가(addRules, behavior allow)만 남기고 저장 위치를 session 으로 바꾼다.
    공식 문서(hooks, Permission update entries): destination session 은 "in-memory only, discarded when the session ends" 이고
    localSettings·projectSettings·userSettings 는 설정 파일에 쓴다. setMode(acceptEdits 등)는 세션 전체 쓰기 자동 허용이라 넘기지 않는다."""
    out = []
    for sug in suggestions or []:
        if isinstance(sug, dict) and sug.get("type") == "addRules" and sug.get("behavior") == "allow" and isinstance(sug.get("rules"), list) and sug["rules"]:
            out.append(dict(sug, destination="session"))
    return out


class Request:
    """승인 또는 질문 하나. 훅 연결이 이 객체의 event 를 기다린다."""

    def __init__(self, rid, session_id, kind, tool_name, tool_input, suggestions, key, created):
        self.rid = rid
        self.session_id = session_id
        self.kind = kind  # "permission" | "question" | "elicitation"(MCP 서버가 묻는 값. tool_input 은 server·message·mode·schema·propertyOrder·url·elicitationId)
        self.tool_name = tool_name
        self.tool_input = tool_input
        self.suggestions = suggestions if isinstance(suggestions, list) else []
        self.key = key
        self.created = created
        self.risk = ""  # "irreversible" 이면 되돌릴 수 없는 일이라 노랑 카드로 묻는다(#649)
        self.risk_note = ""  # 무엇을 하려는지 쉬운 말
        self.mcp: dict = {}  # MCP 도구 승인이면 claude 가 준 {"server", "display"}(훅으로만 온 요청은 비어 있고 도구 이름에서 읽는다)
        self.status = "pending"  # pending | answered | closed
        self.outcome = ""  # 화면에 보여 줄 처리 결과(한글 글, 판정에는 쓰지 않는다)
        self.reason = ""  # 거절할 때 사용자가 적어 보낸 이유(새로 고쳐도 결과 화면이 다시 보여 주게)
        self.resolution = ""  # 처리 결과 코드: allow allow_session deny answered closed terminal handoff expired (MCP 질문은 accept decline cancel). 대기 중이면 빈 값(#1018).
        self.response = None  # 훅에 돌려줄 값(answered 일 때)
        self.answered_at = None
        self.sources: set[str] = set()  # 이 요청을 기다린 승인 경로("hook" | "control"). control 만 기다린 요청이면 늦게 온 훅 하나를 카드 없이 넘긴다(#952)
        self.waiters = 0
        self.event = threading.Event()

    def public(self) -> dict:
        data = {
            "id": self.rid,
            "sessionId": self.session_id,
            "kind": self.kind,
            "toolName": self.tool_name,
            "toolInput": self.tool_input,
            "hasSuggestions": bool(session_suggestions(self.suggestions)),
            "suggestionText": describe_suggestions(session_suggestions(self.suggestions)),
            "status": self.status,
            "outcome": self.outcome,
            "resolution": self.resolution,
            "createdAt": self.created,
            "answeredAt": self.answered_at,
        }
        if self.reason:
            data["reason"] = self.reason
        if self.risk:
            data["risk"], data["riskNote"] = self.risk, self.risk_note
        elif self.risk_note:
            data["note"] = self.risk_note
        mcp = mcp_request_info(self.tool_name, self.mcp, self.tool_input)
        if mcp:
            data["mcp"] = mcp
        if self.kind == "question" and isinstance(self.tool_input, dict):
            data["questions"] = self.tool_input.get("questions", [])
        if self.kind == "elicitation" and isinstance(self.tool_input, dict):
            ti = self.tool_input
            data["elicitation"] = {"server": ti.get("server", ""), "message": ti.get("message", ""), "mode": ti.get("mode", ""),
                                   "fields": elicitation_fields(ti.get("schema"), ti.get("propertyOrder")) or [] if ti.get("mode") == "form" else [],
                                   "url": ti.get("url", "")}
        return data


class Store:
    def __init__(self, state_dir: Path | None, clock: Callable[[], float] = time.time):
        self.dir = Path(state_dir) if state_dir else None
        self.clock = clock
        self.lock = threading.RLock()
        self.sessions: dict[str, dict] = {}
        self.aliases: dict[str, str] = {}
        self.requests: dict[str, Request] = {}
        self.folders: list[str] = []
        self.removed: dict[str, dict] = {}  # 목록에서 지운 세션 id -> {"session", "index", "at"}. 되돌리기·다시 활동하면 돌아온다
        self.flow_data: dict | None = None  # 서버가 읽어 둔 갈래 정의. 화면에는 현재 이름·설명으로 내보낸다
        self.subscribers: list[Subscriber] = []
        self._dirty = False
        self._last_save = 0.0
        self._seq = 0  # 저장 요청 순번. 늦게 만든 스냅샷이 먼저 쓰이는 일이 없게 한다
        self._written_seq = 0
        self._io_lock = threading.Lock()
        self.sleep = time.sleep
        self.load()

    # ---- 저장 ----
    def _file(self, name: str) -> Path | None:
        return self.dir / name if self.dir else None

    def load(self) -> None:
        f = self._file("sessions.json")
        if not f or not f.exists():
            return
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        for s in data.get("sessions", []):
            if isinstance(s, dict) and isinstance(s.get("id"), str):
                s["turn_running"] = False
                s["managed_alive"] = False
                if isinstance(s.get("apiIssue"), dict) and s["apiIssue"].get("kind") == "retry":
                    s.pop("apiIssue")  # 콘솔을 다시 켠 뒤에는 "다시 시도하는 중" 일 수 없다
                if isinstance(s.get("compact"), dict) and s["compact"].get("state") == "running":
                    # 요약 중에 콘솔이 꺼졌다. 끝났는지 모르니 "확인 못 함" 으로 두어 단추가 잠긴 채 남지 않게 한다(#863)
                    s["compact"] = {"state": "unknown", "at": s["compact"].get("at"), "reason": "요약 중에 콘솔이 꺼져서 결과를 확인 못 했어요"}
                    if s.get("currentAction") == "Compact":
                        s["currentAction"] = ""
                if not isinstance(s.get("chat"), list):
                    s["chat"] = []
                else:
                    s["chat"] = [c for c in s["chat"] if isinstance(c, dict)][-CHAT_LIMIT:]
                if s.get("title_rank") == TITLE_PROMPT:  # 옛 버전이 저장한 "[Image #17]" 같은 이름을 정리한다
                    # 비어도 rank 는 그대로 둔다 — 첫 요청은 이미 지나갔으니 대화 중간 말("응 계속 해")이 이름이
                    # 되지 않고 display_title 의 브랜치·스킬·폴더 이름으로 보이게 한다
                    s["title"] = " ".join(prompt_title(str(s.get("title") or "")).split())[:60]
                if s.get("title"):
                    s["title"] = mask_secrets(str(s["title"]))  # 옛 버전이 가리지 않고 저장한 제목(#1018)
                self.sessions[s["id"]] = s
        self.folders = [p for p in data.get("folders", []) if isinstance(p, str)]
        now = self.clock()
        for e in data.get("removed", []) if isinstance(data.get("removed"), list) else []:
            s = e.get("session") if isinstance(e, dict) else None
            if not isinstance(s, dict) or not isinstance(s.get("id"), str) or s["id"] in self.sessions:
                continue
            at = e.get("at") if isinstance(e.get("at"), (int, float)) else 0.0
            if now - at > REMOVED_KEEP_SECONDS:
                continue
            s["turn_running"] = False
            s["managed_alive"] = False
            s.setdefault("chat", [])
            self.removed[s["id"]] = {"session": s, "index": int(e.get("index") or 0), "at": at}

    def save(self, force: bool = False) -> None:
        """직렬화는 잠금 안에서 끝내고(다른 스레드가 세션을 바꾸는 중에 읽지 않는다), 파일 쓰기는 잠금 밖에서 한다.
        저장이 실패해도 예외를 밖으로 내지 않는다. 훅 처리가 저장 때문에 깨지면 안 된다."""
        if not self.dir:
            return
        try:
            with self.lock:
                now = self.clock()
                if not force and now - self._last_save < SAVE_INTERVAL:
                    self._dirty = True
                    return
                self._dirty = False
                self._last_save = now
                self._prune_removed()
                text = json.dumps({"sessions": [{k: v for k, v in s.items() if k != "managed_alive"} for s in self.sessions.values()],
                                   "folders": self.folders,
                                   "removed": [{"at": e["at"], "index": e["index"],
                                                "session": {k: v for k, v in e["session"].items() if k != "managed_alive"}}
                                               for e in self.removed.values()]}, ensure_ascii=False, default=str)
                self._seq += 1
                seq = self._seq
            self._write(text, seq)
        except Exception:
            pass

    def _write(self, text: str, seq: int) -> None:
        with self._io_lock:
            if seq < self._written_seq:
                return  # 더 새로운 스냅샷이 이미 쓰였다
            tmp = None
            try:
                self.dir.mkdir(parents=True, exist_ok=True)
                fd, tmp = tempfile.mkstemp(dir=self.dir, prefix="sessions.", suffix=".tmp")
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    fh.write(text)
                for attempt in range(REPLACE_RETRIES):
                    try:
                        os.replace(tmp, self.dir / "sessions.json")
                        tmp = None
                        self._written_seq = seq
                        return
                    except PermissionError:  # Windows 에서 다른 프로세스가 파일을 잠시 잡고 있을 수 있다
                        if attempt == REPLACE_RETRIES - 1:
                            raise
                        self.sleep(REPLACE_RETRY_DELAY)
            except Exception:
                pass
            finally:
                if tmp:
                    try:
                        os.unlink(tmp)
                    except OSError:
                        pass

    def flush(self) -> None:
        self.save(force=True)

    # ---- 구독(SSE) ----
    def subscribe(self) -> Subscriber:
        q = Subscriber()
        with self.lock:
            self.subscribers.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self.lock:
            if q in self.subscribers:
                self.subscribers.remove(q)

    def browser_connected(self) -> bool:
        with self.lock:
            return bool(self.subscribers)

    def publish(self, kind: str, payload: dict) -> None:
        with self.lock:
            targets = list(self.subscribers)
        for q in targets:
            try:
                q.put_nowait((kind, payload))
            except queue.Full:
                q.closed = True  # 따라오지 못하는 구독자는 끊어서 다시 붙게 한다
                self.unsubscribe(q)

    # ---- 세션 ----
    def resolve_id(self, sid: str) -> str:
        with self.lock:
            return self.aliases.get(sid, sid)

    def get(self, sid: str) -> dict | None:
        with self.lock:
            return self.sessions.get(self.resolve_id(sid))

    def ensure(self, sid: str, cwd: str = "") -> dict:
        """처음 보는 session_id 는 자동 등록한다."""
        with self.lock:
            sid = self.resolve_id(sid)
            s = self.sessions.get(sid)
            if s is None and sid in self.removed:
                # 목록에서 지운 세션에 훅 이벤트가 다시 왔다. 지운 뒤에도 실제로 다시 움직인 세션이니 지운 것을 무르고 그대로 되살린다
                # (새 빈 세션으로 만들면 대화·로그를 잃는다). 지우기는 콘솔 목록에서만 빼는 일이라 이 판단이 사용자의 뜻과 어긋나지 않는다.
                s = self._restore_locked(sid)
            if s is None:
                now = self.clock()
                self._make_room()
                s = {
                    "id": sid, "title": "", "title_rank": 0, "cwd": cwd, "repo": "", "branch": "", "managed": False,
                    "permissionMode": "", "model": "", "currentSkill": "", "currentAction": "", "startedAt": now, "updatedAt": now,
                    "log": [], "chat": [], "report": "", "changedFiles": [], "touchedFiles": [], "prLinks": [], "subagents": [], "skillStates": {},
                    "pending_stop": [], "turn_running": False, "ended": False, "managed_alive": False,
                    "turn": {"skill": None, "unknown": False}, "flowState": None,
                }
                self.sessions[sid] = s
                if cwd:
                    self.set_title(s, os.path.basename(cwd.rstrip("/\\")) or cwd, TITLE_FOLDER)
                    self.add_folder(cwd)
            elif cwd and not s["cwd"]:
                s["cwd"] = cwd
                self.set_title(s, os.path.basename(cwd.rstrip("/\\")) or cwd, TITLE_FOLDER)
                self.add_folder(cwd)
            return s

    def pending_count(self) -> int:
        """답을 기다리는 승인·질문 요청 수."""
        with self.lock:
            return sum(1 for r in self.requests.values() if r.status == "pending")

    def _make_room(self) -> None:
        """세션이 상한을 넘으면 오래된 끝난 세션부터, 그다음 쉬는 세션 순으로 지운다. 대기 요청이 있거나 도는 세션은 지우지 않는다."""
        over = len(self.sessions) - MAX_SESSIONS + 1
        if over <= 0:
            return
        busy = {r.session_id for r in self.requests.values() if r.status == "pending"}

        def removable(s):
            return s["id"] not in busy and not s.get("managed_alive") and not s.get("starting")

        pool = sorted((s for s in self.sessions.values() if removable(s)),
                      key=lambda s: (0 if s.get("ended") else 1 if not s.get("turn_running") else 2, s["updatedAt"]))
        for s in pool[:over]:
            self.sessions.pop(s["id"], None)
            self.publish("removed", {"kind": "session", "id": s["id"]})

    # ---- 목록에서 지우기(2026-12-01 세션 지우기 시안 C) ----
    # 콘솔 목록(sessions.json)에서만 뺀다. Claude 대화 기록 파일·git 브랜치·저장소 파일은 건드리지 않는다.
    def remove_reason(self, s: dict) -> str:
        """지울 수 없으면 그 이유(화면에 그대로 보인다), 지울 수 있으면 "". 일하는 중·시작하는 중·답을 기다리는 요청이 있는 세션,
        콘솔이 띄운 프로세스가 살아 있는 세션은 지우지 않는다(_make_room 과 같은 기준)."""
        with self.lock:
            if any(r.session_id == s["id"] and r.status == "pending" for r in self.requests.values()):
                return REMOVE_BLOCKED
            if s.get("starting") or s.get("managed_alive") or turn_running(self, s):
                return REMOVE_BLOCKED
            return ""

    def remove(self, sid: str) -> tuple[dict | None, str]:
        """(지운 세션, 이유). 없는 세션이면 (None, ""), 지울 수 없으면 (None, 이유)."""
        with self.lock:
            sid = self.resolve_id(sid)
            s = self.sessions.get(sid)
            if s is None:
                return None, ""
            why = self.remove_reason(s)
            if why:
                return None, why
            index = list(self.sessions).index(sid)
            self.sessions.pop(sid)
            self.removed.pop(sid, None)
            self.removed[sid] = {"session": s, "index": index, "at": self.clock()}
            self._prune_removed()
        self.save(force=True)
        self.publish("removed", {"kind": "session", "id": sid})
        return s, ""

    def restore(self, sid: str) -> dict | None:
        """지운 세션을 같은 자리·같은 데이터로 되살린다. 들고 있지 않으면 None."""
        with self.lock:
            s = self._restore_locked(self.resolve_id(sid))
        if s is None:
            return None
        self.save(force=True)
        self.publish("session", {"id": s["id"]})
        return s

    def _restore_locked(self, sid: str) -> dict | None:
        e = self.removed.pop(sid, None)
        if e is None or sid in self.sessions:
            return self.sessions.get(sid)
        items = list(self.sessions.items())
        items.insert(max(0, min(e["index"], len(items))), (sid, e["session"]))
        self.sessions.clear()
        self.sessions.update(items)
        return e["session"]

    def _prune_removed(self) -> None:
        now = self.clock()
        for sid in [k for k, e in self.removed.items() if now - e["at"] > REMOVED_KEEP_SECONDS]:
            self.removed.pop(sid, None)
        while len(self.removed) > REMOVED_LIMIT:
            self.removed.pop(next(iter(self.removed)))

    def set_title(self, s: dict, title: str, rank: int) -> None:
        title = mask_secrets(" ".join(str(title).split()))[:60]  # 비밀값은 저장 전에 가린다(#1018). 가린 뒤 자르니 값이 반쯤 남지 않는다
        if title and rank >= s.get("title_rank", 0):
            s["title"], s["title_rank"] = title, rank

    def add_log(self, s: dict, text: str) -> None:
        with self.lock:
            s["log"].append({"time": self.clock(), "text": mask_secrets(str(text))[:500]})  # 비밀값은 저장 전에 가린다(#1018)
            del s["log"][:-LOG_LIMIT]

    def add_chat(self, s: dict, role: str, text: str = "", **extra) -> bool:
        """대화 목록(s["chat"], 오래된 것부터)에 항목을 더한다. 바로 앞 항목이 같은 role·같은 글이면 더하지 않는다
        (훅과 콘솔 전송, 콘솔 마지막 블록과 Stop 보고가 같은 글을 두 번 알린다). 더했으면 True."""
        text = mask_secrets(str(text or "")).strip()[:CHAT_TEXT_LIMIT]  # 비밀값은 저장 전에 가린다(#1018)
        if isinstance(extra.get("fix"), str):
            extra["fix"] = mask_secrets(extra["fix"])
        if role != "req" and not text:
            return False
        with self.lock:
            chat = s.get("chat")
            if not isinstance(chat, list):
                chat = s["chat"] = []
            if role != "req" and not extra.get("attachments") and chat and chat[-1].get("role") == role and chat[-1].get("text") == text:
                return False
            item = {"t": self.clock(), "role": role}
            if role != "req":
                item["text"] = text
            item.update(extra)
            chat.append(item)
            del chat[:-CHAT_LIMIT]
        return True

    def _chat_answer(self, r: "Request") -> None:
        """처리된 요청의 답을 같은 id 의 대화 항목에 채운다(store.lock 안에서 부른다)."""
        s = self.sessions.get(r.session_id)
        for item in reversed((s.get("chat") if s else None) or []):
            if isinstance(item, dict) and item.get("role") == "req" and item.get("id") == r.rid:
                item["answer"] = request_answer(r)
                return

    def touch(self, s: dict, publish: bool = True) -> None:
        with self.lock:
            s["updatedAt"] = self.clock()
        self.save()
        if publish:
            self.publish("session", {"id": s["id"]})

    def rekey(self, old: str, new: str) -> dict | None:
        """콘솔이 띄운 세션의 임시 id 를 실제 session_id 로 바꾼다. 훅이 먼저 실제 id 로 등록했으면 합친다."""
        with self.lock:
            if old == new:
                return self.sessions.get(new)
            s = self.sessions.pop(old, None)
            if s is None:
                return self.sessions.get(new)
            existing = self.sessions.get(new)
            if existing:
                existing["managed"] = True
                for key in LAUNCH_KEYS:  # 콘솔이 띄울 때 적은 값. 훅이 먼저 만든 세션엔 없거나 기본값이라 임시 세션 쪽이 이긴다(#1073)
                    if key in s:
                        existing[key] = s[key]
                existing["cwd"] = existing["cwd"] or s["cwd"]
                existing["startedAt"] = min(existing["startedAt"], s["startedAt"])
                if s.get("startChecks") and not existing.get("startChecks"):  # 훅이 먼저 실제 id 로 등록했어도 새 세션 점검 목록을 잃지 않는다
                    existing["startChecks"] = s["startChecks"]
                if s.get("checkResults"):
                    existing["checkResults"] = {**s["checkResults"], **(existing.get("checkResults") or {})}
                apply_check_results(existing)  # 먼저 와서 보관해 둔 훅 결과를 이제 점검 목록에 반영한다
                if s["title_rank"] > existing["title_rank"]:
                    existing["title"], existing["title_rank"] = s["title"], s["title_rank"]
                existing["log"] = (s["log"] + existing["log"])[-LOG_LIMIT:]
                existing["chat"] = (list(s.get("chat") or []) + list(existing.get("chat") or []))[-CHAT_LIMIT:]
                target = existing
            else:
                s["id"] = new
                self.sessions[new] = s
                target = s
            self.aliases[old] = new
            for r in self.requests.values():
                if r.session_id == old:
                    r.session_id = new
        self.publish("removed", {"kind": "session", "id": old})
        self.publish("session", {"id": new})
        return target

    def touch_peers(self, s: dict) -> None:
        """같은 폴더의 다른 세션 화면이 sameFolder 를 다시 받게 알린다(저장하지는 않는다)."""
        with self.lock:
            ids = same_folder_ids(self, s)
        for sid in ids:
            self.publish("session", {"id": sid})

    # ---- 폴더 ----
    def add_folder(self, path: str) -> None:
        with self.lock:
            self.folders[:] = [f for f in self.folders if not platform_compat.same_path(f, path)]
            self.folders.insert(0, path)
            del self.folders[20:]

    # ---- 요청 ----
    def add_request(self, sid, kind, tool_name, tool_input, suggestions, key, risk: str = "", risk_note: str = "",
                    mcp: dict | None = None, source: str = "") -> tuple[Request, bool]:
        """같은 세션·도구·입력의 동시 호출은 요청 하나로 합친다. (요청, 새로 만들었는지) 를 돌려준다.
        mcp 는 claude 가 준 MCP 서버 이름·display_name({"server", "display"}). 합쳐질 때 먼저 온 요청에 없던 정보만 채운다.
        source 는 승인이 온 경로("hook" | "control"). 늦게 온 훅은 late_hook_after_control 로 먼저 거른다(#952)."""
        same_suggestions = suggestions if isinstance(suggestions, list) else []
        with self.lock:
            sid = self.resolve_id(sid)
            for r in self.requests.values():
                # 제안(permission_suggestions)이 다르면 합치지 않는다. 합치면 먼저 온 위조 요청의 제안이
                # 진짜 요청의 '다시 묻지 않기' 답으로 적용된다.
                if (r.status == "pending" and r.session_id == sid and r.kind == kind and r.key == key
                        and r.suggestions == same_suggestions):
                    if mcp and not r.mcp:
                        r.mcp = dict(mcp)
                    if source:
                        r.sources.add(source)
                    return r, False
            if sum(1 for r in self.requests.values() if r.status == "pending") >= MAX_PENDING_REQUESTS:
                raise RequestLimit("대기 중인 요청이 너무 많아요.")
            r = Request(uuid.uuid4().hex[:12], sid, kind, tool_name, tool_input, suggestions, key, self.clock())
            r.risk, r.risk_note = risk, risk_note
            r.mcp = dict(mcp) if mcp else {}
            if source:
                r.sources.add(source)
            self.requests[r.rid] = r
            s = self.sessions.get(sid)
            if s is not None:
                self.add_chat(s, "req", id=r.rid, kind=kind, title=request_title(kind, tool_name, tool_input), answer=None)
            self._prune_requests()
        self.publish("request", {"id": r.rid, "sessionId": sid})
        self.publish("session", {"id": sid})
        return r, True

    def late_hook_after_control(self, sid, kind, key, suggestions) -> bool:
        """콘솔이 띄운 세션은 같은 도구 호출의 승인이 control_request 로 바로, PermissionRequest 훅으로 몇 초 늦게 온다(#952).
        사람이 그 사이 control 쪽 요청에 답했으면 늦은 훅이 합칠 대기 요청이 없어 카드를 또 만들었다. 이 훅이면 True —
        부른 쪽은 카드도 답도 없이 빈 응답을 돌려준다. 훅 입력엔 호출 id(tool_use_id)가 없어(11-14 실측) 이 훅이 그 호출 것인지
        모르므로 앞 답을 넘기지 않는다: 앞 호출의 훅이면 claude 는 이미 control 답으로 진행했고, 같은 명령의 다음 호출 훅이면
        claude 가 그 호출의 control_request 로 넘어가 거기서 카드가 뜬다. control 만 기다린 요청 하나에 훅 한 번, LATE_JOIN_SECONDS 안에서만."""
        same_suggestions = suggestions if isinstance(suggestions, list) else []
        with self.lock:
            sid = self.resolve_id(sid)
            now = self.clock()
            late = [r for r in self.requests.values()
                    if r.status == "answered" and r.session_id == sid and r.kind == kind and r.key == key
                    and r.suggestions == same_suggestions and r.sources == {"control"}
                    and r.answered_at is not None and 0 <= now - r.answered_at <= LATE_JOIN_SECONDS]
            if not late:
                return False
            max(late, key=lambda x: x.answered_at).sources.add("hook")
            return True

    def _prune_requests(self) -> None:
        done = [r for r in self.requests.values() if r.status != "pending"]
        for r in sorted(done, key=lambda x: x.created)[:-REQUEST_KEEP]:
            self.requests.pop(r.rid, None)
            self.publish("removed", {"kind": "request", "id": r.rid})

    def resolve(self, rid: str, response, outcome: str, code: str = "answered", reason: str = "") -> bool:
        """답변을 확정한다. 이미 닫혔으면 False(먼저 처리한 쪽이 이긴다). code 는 화면이 결과를 가르는 코드(Request.resolution)."""
        with self.lock:
            r = self.requests.get(rid)
            if r is None or r.status != "pending":
                return False
            r.status, r.response, r.outcome, r.answered_at, r.resolution = "answered", response, outcome, self.clock(), code
            r.reason = reason
            self._chat_answer(r)
            r.event.set()
        self.publish("request", {"id": rid, "sessionId": r.session_id})
        self.publish("session", {"id": r.session_id})
        return True

    def close(self, rid: str, outcome: str, code: str = "closed") -> bool:
        with self.lock:
            r = self.requests.get(rid)
            if r is None or r.status != "pending":
                return False
            r.status, r.outcome, r.answered_at, r.resolution = "closed", outcome, self.clock(), code
            self._chat_answer(r)
            r.event.set()
        self.publish("request", {"id": rid, "sessionId": r.session_id})
        self.publish("session", {"id": r.session_id})
        return True

    def pending_for(self, sid: str) -> list[Request]:
        with self.lock:
            sid = self.resolve_id(sid)
            return sorted((r for r in self.requests.values() if r.session_id == sid and r.status == "pending"),
                          key=lambda r: r.created)

    def close_session(self, sid: str, outcome: str, before: float | None = None, code: str = "closed") -> int:
        """before 가 있으면 그 시각까지 만들어진 요청만 닫는다(늦게 도착한 이벤트가 새 요청을 닫지 않게)."""
        n = 0
        for r in self.pending_for(sid):
            if before is None or r.created <= before:
                n += self.close(r.rid, outcome, code)
        return n

    def get_request(self, rid: str) -> Request | None:
        with self.lock:
            return self.requests.get(rid)


def new_start_checks() -> list[dict]:
    return [{"id": cid, "state": CHECK_PENDING} for cid in START_CHECK_IDS]


def mark_check(s: dict, cid: str, state: str = CHECK_DONE, reason: str = "", retry: bool = True) -> bool:
    """새 세션 점검 한 항목을 대기에서 바꾼다. 이미 했거나 건너뛴 항목, 없는 항목은 그대로 둔다. 바뀌었으면 True.
    다시 필요(fail)·확인 못 함(unknown)인 항목은 그 스킬을 직접 해서 했음(done)이 될 수 있다(retry). 훅 결과는 대기 항목만 바꾼다. reason 은 화면에 보일 한 줄 사유다(#1059)."""
    for item in s.get("startChecks") or []:
        if item["id"] != cid:
            continue
        if item["state"] == CHECK_PENDING or (retry and state == CHECK_DONE and item["state"] in (CHECK_FAIL, CHECK_UNKNOWN)):
            item["state"] = state
            if reason:
                item["reason"] = reason[:200]
            else:
                item.pop("reason", None)
            return True
    return False


def record_check(s: dict, cid: str, state: str, reason: str = "") -> bool:
    """훅이 알려 준 점검 결과를 세션에 남기고, 점검 목록이 있으면 바로 반영한다. 콘솔이 띄운 세션은 임시 id 로 시작했다가 실제 id 로 이어지는데
    (rekey) 훅 결과가 이어지기 전에 오면 점검 목록이 아직 없다. 그래서 결과를 따로 보관했다가 rekey 가 반영한다(apply_check_results)."""
    s.setdefault("checkResults", {})[cid] = {"state": state, "reason": reason[:200]}
    return mark_check(s, cid, state, reason, retry=False)


def apply_check_results(s: dict) -> None:
    for cid, r in (s.get("checkResults") or {}).items():
        if isinstance(r, dict):
            mark_check(s, cid, str(r.get("state") or ""), str(r.get("reason") or ""), retry=False)


REPORT_TAIL_TRIM = " \t*_`~\"'”’)」』>]"


# 답을 달라는 말투(#954). 답할 말(알려·골라·정해…)을 달라는 요청과, 사용자가 답하면 그다음을 하겠다는 제안만 잡는다.
# "확인해 주세요" 처럼 답 없이 끝나는 부탁, "끝나면 알려 줄게" 처럼 내가 할 일은 잡지 않는다.
_ASK_REQUEST = re.compile(r"((알려|말해|말씀해|골라|정해|답해|선택해)\s?|라고\s?(해|말해)\s?)(주세요|주십시오|주시겠어요|줘|주라)(?![가-힣])")
# 제안은 답에 해당하는 동사로만: "재시작하시면 적용되겠습니다" 같은 설명은 잡지 않는다(#964 점검)
_ASK_OFFER = re.compile(r"((알려|말해|말씀해|골라|정해|승인해|허락해|확인해)\s?주(시)?면|(원하|말씀하)시면|라고\s?(하시면|하면|해\s?주(시)?면))"
                        r"\s.*(겠습니다|[가-힣]게요?)(?![가-힣])")
# 사용자가 아무 말 없을 때 할 일을 미리 말하는 꼴("없으면 다음으로 넘어갈게")도 답을 기다리는 신호다
_ASK_DEFAULT = re.compile(r"(없|괜찮|좋|맞)(으시)?(으)?면\s.*(넘어갈게|넘어가겠습니다|진행할게|진행하겠습니다|올릴게|올리겠습니다)")
# 끝인사로 늘 붙는 "필요하면 말해 줘" 류는 답을 기다리는 게 아니다
_ASK_GENERIC = re.compile(r"(필요(하|한|해|할)|궁금|언제든|더\s?(있|필요|궁금|도움)|다른\s?(것|거|게|건)|추가로)")
# 요청 앞의 조건절("문제가 생기면·끝나면·막히면 알려 줘")은 일이 생길 때 알려 달라는 끝인사다. 허락을 묻는 조건("괜찮으면")만 남긴다.
# '면' 으로 끝나는 명사(화면·측면…)는 조건절이 아니다(#964 점검)
_ASK_CONDITION = re.compile(r"([가-힣]+)면\s")
# 면 앞 글자. -이면·-다면·-지면·-내면 처럼 동사 활용과 겹치는 글자는 넣지 않는다
_MYEON_NOUNS = frozenset("화측장정표전양방국단후외반평곡")
_ASK_APPROVAL = re.compile(r"(괜찮|좋|원하|맞|동의하)(으시|시)?(으)?면\s")
_ASK_LATER = re.compile(r"(나중에|아니면)")  # "괜찮으면 나중에 알려 줘" · "좋으면 두고, 아니면 알려 줘" 는 끝인사에 가깝다
# 고르기·정하기 요청이나, 마지막 조건절과 요청 사이의 의문사("…두 개면 어느 쪽인지 골라 줘")는 진짜 질문이다.
# 조건절 안의 의문사("무슨 문제가 생기면 알려 줘")는 세지 않는다(#964 점검)
_ASK_CHOICE_VERB = re.compile(r"(골라|정해|선택해)\s?(주|줘)")
_ASK_INTERROGATIVE = re.compile(r"어느|어떤|어떻게|무엇|뭘|무슨")
REPORT_ASK_SENTENCES = 3  # 끝에서 몇 문장까지 보나


def _last_condition_end(text: str) -> int:
    """동사 활용 조건절(…면 )이 끝나는 마지막 위치. 없으면 -1. '면' 으로 끝나는 명사(화면·측면…)는 조건절이 아니다."""
    ends = [m.end() for m in _ASK_CONDITION.finditer(text) if m.group(1)[-1] not in _MYEON_NOUNS]
    return ends[-1] if ends else -1


def _sentence_asks(sent: str) -> bool:
    if _ASK_GENERIC.search(sent):
        return False
    if _ASK_OFFER.search(sent) or _ASK_DEFAULT.search(sent):
        return True
    m = _ASK_REQUEST.search(sent)
    if not m:
        return False
    before = sent[:m.start()]
    cond_end = _last_condition_end(before)
    if cond_end < 0 or _ASK_CHOICE_VERB.search(sent) or _ASK_INTERROGATIVE.search(before[cond_end:]):
        return True
    return bool(_ASK_APPROVAL.search(before)) and not _ASK_LATER.search(sent)


def report_asks(report: str) -> bool:
    """마지막 결과 보고가 내 답을 기다리며 끝났는가(추정). 도구 질문창(AskUserQuestion)이 아니라 글로 물은 경우를 잡으려는 것이라
    틀릴 수 있고, 화면은 이를 추정으로 보여 준다. 끝 줄의 끝 글자가 물음표이거나, 끝 문장 몇 개에 답을 달라는 말투
    ("알려 주세요", "골라 줘", "…하시면 …겠습니다", "'이대로 올려' 라고 하면 …할게")가 있으면 그렇다고 본다(#954)."""
    lines = [ln.strip() for ln in str(report or "").splitlines() if ln.strip()]
    if not lines:
        return False
    if lines[-1].rstrip(REPORT_TAIL_TRIM).endswith(("?", "？")):
        return True
    sentences = [x.strip() for x in re.split(r"(?<=[.!。！])\s+|\n+", "\n".join(lines[-REPORT_ASK_SENTENCES:])) if x.strip()]
    return any(_sentence_asks(sent) for sent in sentences[-REPORT_ASK_SENTENCES:])


def _skipped(s: dict, p: str) -> bool:
    """건너뛰는 폴더(.git, node_modules 등) 안의 경로인가."""
    try:
        rel = os.path.relpath(p, s["cwd"]) if s.get("cwd") and os.path.isabs(p) else p
    except ValueError:
        return False
    return any(part in SKIP_DIRS for part in rel.replace("\\", "/").split("/")[:-1])


def _key(p: str) -> str:
    """경로 비교용 키. 구분자(\\ /)와 대소문자(Windows)를 같게 본다."""
    return os.path.normcase(os.path.normpath(p))


def _after_start(s: dict, p: str) -> bool:
    """세션이 시작된 뒤에 마지막으로 바뀐 파일인가(세션 시작 시각을 모르거나 파일을 못 읽으면 아니라고 본다)."""
    started = s.get("startedAt")
    if not isinstance(started, (int, float)):
        return False
    try:
        return os.stat(p).st_mtime >= started
    except OSError:
        return False


def set_baseline(s: dict, paths) -> None:
    """세션을 처음 본 때 이미 바뀌어 있던 파일을 기준선으로 한 번만 적는다. 이 파일들은 git status 만으로는 이 세션 것으로 치지 않는다.
    기준선이 늦게 잡혀도(첫 refresh_git 이 첫 턴 끝에 오면) 세션 시작 뒤에 바뀐 파일은 기준선에 넣지 않는다 — 그 턴에 만든 파일이 빠지지 않게."""
    if "baselineFiles" not in s:
        s["baselineFiles"] = [_key(p) for p in paths if isinstance(p, str) and p and not _after_start(s, p)]


def remember_touched(s: dict, paths, from_status: bool = False) -> None:
    """이 세션이 만들거나 바꾼 파일 경로를 쌓는다. changedFiles(지금 git 상태)와 달리 커밋해도 지우지 않는다(만든 문서 목록용).
    from_status 이면 git status 에서 온 경로라 기준선(세션 시작 전부터 바뀌어 있던 파일)은 뺀다. 훅의 Edit·Write 경로는 이 세션 것이 확실해 그대로 쌓는다.
    작업 폴더 밖 경로(작업 폴더가 저장소 하위일 때 git status 에 같이 나온다)는 쌓지 않고, 구분자·대소문자만 다른 경로는 같은 것으로 본다.
    상한에 닿으면 touchedTruncated 를 켜서 화면이 목록이 잘렸다고 알리게 한다."""
    touched = s.setdefault("touchedFiles", [])
    base = set(s.get("baselineFiles") or []) if from_status else set()
    seen = {_key(t) for t in touched}
    for p in paths:
        if not isinstance(p, str) or not p:
            continue
        k = _key(p)
        if k in seen or k in base or _skipped(s, p):
            continue
        if s.get("cwd") and os.path.isabs(p) and not platform_compat.is_within(p, s["cwd"]):
            continue
        if len(touched) >= MAX_CHANGED_FILES:
            s["touchedTruncated"] = True
            break
        touched.append(p)
        seen.add(k)


def same_folder_ids(store: "Store", s: dict) -> list[str]:
    """같은 폴더(정규화해 비교)에서 살아 있는 다른 세션 id. 끝난 세션과 프로세스가 죽은 콘솔 세션은 뺀다."""
    if not s["cwd"] or s.get("handedOffTo"):  # 넘어간 세션 자신도 경고를 받지 않는다
        return []
    with store.lock:
        return [o["id"] for o in store.sessions.values()
                if o is not s and o["cwd"] and not o["ended"] and not o.get("handedOffTo") and (o.get("managed_alive") or not o["managed"])
                and platform_compat.same_path(o["cwd"], s["cwd"])]


CANNOT_SEND_IDLE = "쉬는 터미널 세션이라 여기서는 새로 시킬 수 없어요. 터미널에서 이어서 말해 주세요."
CANNOT_SEND_ENDED = "끝난 터미널 세션이에요."


def turn_running(store: "Store", s: dict) -> bool:
    """터미널 세션은 마지막 신호 뒤 TERMINAL_IDLE_SECONDS 가 지나면 쉬는 것으로 본다(Esc 로 끊으면 Stop 이 오지 않는다).
    승인 대기가 있거나 콘솔이 띄운 세션이면 신호가 없어도 도는 것으로 둔다."""
    if not s["turn_running"]:
        return False
    if s["managed"] or any(r.session_id == s["id"] and r.status == "pending" for r in store.requests.values()):
        return True
    last = s.get("lastSignalAt", s["updatedAt"])
    return store.clock() - last <= TERMINAL_IDLE_SECONDS


def can_send(s: dict, store: "Store | None" = None) -> tuple[bool, str]:
    if s["managed"]:
        return True, ""
    if s["ended"]:
        return False, CANNOT_SEND_ENDED
    if (turn_running(store, s) if store is not None else s["turn_running"]):
        return True, ""
    return False, CANNOT_SEND_IDLE


def last_block_of(chat: list) -> dict | None:
    """마지막 훅 막힘. open 은 그 뒤에 내 말·AI 말이 아직 없다는 뜻(있으면 이미 이어 간 것이라 풀린 걸로 본다 — 확인 못 함은 풀렸는지 알 수 없어도 이어 갔으면 닫는다)."""
    items = [c for c in chat if isinstance(c, dict)]
    for i in range(len(items) - 1, -1, -1):
        c = items[i]
        if c.get("role") == "block":
            return {"t": c.get("t"), "kind": c.get("kind") or "blocked",
                    "open": not any(x.get("role") in ("me", "ai") for x in items[i + 1:])}
    return None


def public_session(store: Store, s: dict, skills: list[str], include_chat: bool = False) -> dict:
    """화면에 내려보내는 세션 모델(web-console.md §8). 대화(chat)는 크기 때문에 include_chat 일 때만(단일 세션 응답) 싣는다."""
    with store.lock:
        pending = [r.rid for r in store.pending_for(s["id"])]
        running = turn_running(store, s)
        ok, why = can_send(s, store)
        reserved = {i["skill"] for i in s["pending_stop"] if i.get("kind") == "skill"}
        flow = []
        for name in skills:
            item = {"skill": name, "state": s["skillStates"].get(name, "idle"), "reserved": name in reserved}
            if not ok:
                item["disabledReason"] = why
            flow.append(item)
        if s["ended"] and not s["managed"]:
            status = "ended"
        elif pending:
            status = "waiting"
        elif running:
            status = "running"
        elif s.get("starting"):
            status = "starting"
        elif s["ended"]:
            status = "ended"
        else:
            status = "idle"
        turn_skill = s["turn"].get("skill")
        asks = bool(not pending and not running and not s["ended"] and not s.get("starting")
                    and s.get("reportFresh") and report_asks(s["report"]))  # 이번 턴에 받은 보고일 때만
        phase = flows.phase_of(s) if not (pending or asks or running or s.get("starting") or s["ended"]) else ""
        # 내 차례는 사람이 답할 대기 요청이 있는 세션, 그리고 작업 브랜치에 올릴 변경이 있는 세션(deliver 차례, 시안 G-11 "요구사항 올리기")이다(#1027 D5).
        # main 에서 쉬는 세션(start 짐작)·남의 승인을 기다리는 세션(prs 짐작)과 글로 물은 듯한 보고(asks)는 내 차례가 아니다. 시작하는 중도 일하는 중 묶음이다.
        if pending or (turn_skill == "deliver" and not running and not s["ended"] and not s.get("starting") and not phase):
            group = "todo"
        elif running or (s.get("starting") and not s["ended"]):
            group = "running"
        else:
            group = "idle"
        extra = {"chat": [dict(c) for c in s.get("chat") or [] if isinstance(c, dict)]} if include_chat else {}
        last_block = last_block_of(s.get("chat") or [])  # 목록 갱신만으로 새 막힘을 알아채게(알림용) · open 은 홈·목록 표시용
        return dict(flows.public_fields(s, store.flow_data), **extra, **{
            "chatPartial": not s["managed"],  # 터미널 세션은 내 말과 AI 마지막 답만 안다
            "id": s["id"], "title": display_title(s), "cwd": s["cwd"], "repo": s["repo"], "branch": s["branch"],
            "managed": s["managed"], "canAttach": bool(s["managed"]), "status": status, "group": group, "permissionMode": s["permissionMode"],
            "model": s.get("model", ""), "modelChoice": s.get("modelChoice", ""),
            "effortChoice": s.get("effortChoice", ""), "permissionChoice": s.get("permissionChoice", ""),
            "permissionNote": s.get("permissionNote", ""),
            "apiIssue": dict(s["apiIssue"]) if isinstance(s.get("apiIssue"), dict) else None,  # API 오류·재시도(#865). 훅 막힘(lastBlock)과 따로
            "rateLimit": dict(s["rateLimit"]) if isinstance(s.get("rateLimit"), dict) else None,
            "currentSkill": s["currentSkill"], "currentAction": s["currentAction"],
            "usedSkills": list(s["skillStates"]),  # 이 세션이 쓴 스킬 이름(쓴 차례대로, 목록에도). Cozy Office 가 터미널 세션도 쓴 갈래 스킬로 팀에 앉힌다
            "startedAt": s["startedAt"], "updatedAt": s["updatedAt"], "log": list(s["log"]), "report": s["report"],
            "changedFiles": list(s["changedFiles"]), "prLinks": list(s["prLinks"]), "prCreated": str(s.get("prCreated") or ""),
            # 이 브랜치가 커밋한 파일의 요약 {code, specs}(pipeline.branch_touch). 커밋하면 changedFiles 가 비어도 Cozy Office 가 팀을 정할 수 있게
            "branchTouch": dict(s["branchTouch"]) if isinstance(s.get("branchTouch"), dict) else None,
            "subagents": list(s["subagents"]),
            "flow": flow, "turnSkill": turn_skill, "turnUnknown": bool(s["turn"].get("unknown")),
            "askedInText": asks, "lastBlock": last_block, "phase": phase,
            "pendingRequestIds": pending, "canSend": ok, "cannotSendReason": why,
            "removeBlockedReason": store.remove_reason(s),  # 목록에서 지울 수 없으면 그 이유(""면 지울 수 있음)
            "bypassPermissions": s["permissionMode"] == "bypassPermissions",
            "pluginVersions": [dict(p) for p in s.get("pluginVersions") or []],
            "mcp": mcp_view(s),
            "sameFolder": same_folder_ids(store, s), "handedOffTo": s.get("handedOffTo") or None,
            "forkedFrom": s.get("forkedFrom") or None,
            "startChecks": [dict(c) for c in s.get("startChecks") or []],
            "context": context_usage.for_session(s),
            "compact": {k: v for k, v in s["compact"].items() if k in ("state", "pre", "post", "auto", "reason")} if isinstance(s.get("compact"), dict) else None,
        })


def statusline_windows(state_dir: Path | None) -> dict[str, dict]:
    """상태줄 감싸개(statusline_wrap.py, #1039)가 남긴 한도. 상태줄 입력의 used_percentage(0~100)를 rate_limit_event 의
    utilization(0~1)과 같은 단위로 바꾼다. 파일이 없거나 깨졌으면 빈 값(= 모름). 받은 시각은 감싸개가 적은 t."""
    if not state_dir:
        return {}
    try:
        doc = json.loads((Path(state_dir) / "statusline_limits.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    rl = doc.get("rate_limits") if isinstance(doc, dict) else None
    t = doc.get("t") if isinstance(doc, dict) else None
    if not isinstance(rl, dict) or not isinstance(t, (int, float)) or isinstance(t, bool):
        return {}
    num = lambda v: v if isinstance(v, (int, float)) and not isinstance(v, bool) else None  # noqa: E731
    out = {}
    for kind in ("five_hour", "seven_day"):
        w = rl.get(kind)
        if not isinstance(w, dict):
            continue
        used, reset = num(w.get("used_percentage")), num(w.get("resets_at"))
        if used is not None and not 0 <= used <= 100:
            used = None
        if used is None and reset is None:
            continue
        out[kind] = {"type": kind, "status": "allowed", "resetsAt": reset, "utilization": None if used is None else used / 100,
                     "t": t, "source": "statusline"}
    return out


def account_limits(store: Store) -> list[dict]:
    """계정 사용 한도(헤더 표시용). 한도는 계정 단위라 세션마다 받은 rate_limit_event 값(s["rateWindows"], 종류별)과
    상태줄 감싸개가 남긴 값(statusline_limits.json)을 모아 종류마다 가장 늦게 받은 값 하나만 낸다.
    5시간 · 7일 · 그 밖 순. 받은 적이 없으면 빈 목록(= 모름. 0% 가 아니다)."""
    best: dict[str, dict] = {}
    with store.lock:
        for s in store.sessions.values():
            wins = s.get("rateWindows")
            if not isinstance(wins, dict):
                continue
            for kind, w in wins.items():
                if isinstance(w, dict) and (kind not in best or (w.get("t") or 0) > (best[kind].get("t") or 0)):
                    best[kind] = dict(w, type=kind, source="rate_limit_event")
    for kind, w in statusline_windows(store.dir).items():
        if kind not in best or (w.get("t") or 0) > (best[kind].get("t") or 0):
            best[kind] = w
    order = {"five_hour": 0, "seven_day": 1}
    return sorted(best.values(), key=lambda w: (order.get(w["type"], 9), w["type"]))
