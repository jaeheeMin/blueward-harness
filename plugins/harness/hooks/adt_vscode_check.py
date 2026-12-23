"""세션 시작 때 VS Code ADT MCP(공식 경로) 연결을 한 번 확인한다(#1102).

- **공식 경로를 쓰는 저장소인가**: 이 폴더(저장소 꼭대기까지 위로)에 `adt-vscode` 가 local 범위로 등록돼 있는가
  (`/harness:adt-connect` 가 등록한다. `.claude.json` 의 `projects.<폴더>.mcpServers.adt-vscode`. git worktree 면 본 저장소 폴더 키도
  본다 — #1138). 아니면 아무 말도 하지 않는다
  — 커뮤니티 ADT MCP 를 쓰는 저장소, SAP 를 안 쓰는 저장소는 이 훅과 상관없다.
- **확인**: 등록된 주소·토큰으로 `abap_destination_list` 를 부른다(연결 0.5초, 응답 2초, 전체 3초 제한).
  - 서버가 듣지 않음 → 「VS Code 를 켜고 로그온하세요」
  - 듣지만 로그온된 destination 이 없음(또는 `env/adt-tiers.yaml` 의 쓰기 허용 destination 이 없음) → 「로그온하세요」
  - 목록에는 있지만 로그온이 끊김 → 「다시 로그온하세요」. 목록(`abap_destination_list`)은 끊긴 뒤에도 destination 을 그대로
    돌려주므로(#1112, 080 실측) 쓰기 허용 destination 에 `abap_repository_search_object` 를 한 번 불러 "logged off" 인지 본다.
    제한 안에 답을 못 받으면 「로그온 상태를 확인하지 못했어요」(통과로 치지 않는다)
  - 읽기 전용 항목의 destination(100 등)은 VS Code 허용 목록에는 들어가지만(#1117) 쓰는 사람만 로그온하므로, 로그온돼 있지
    않아도 알리지 않고 로그온 상태를 묻지도 않는다. 꼭 로그온해야 하는 곳은 쓰기 허용 destination 뿐이다.
  - 토큰 거절 → 「/harness:adt-connect 를 다시 실행하세요」
  - 그 밖(시간 초과, 모양이 다름, 설정 파일을 못 읽음) → 「확인하지 못했어요」. 통과로 치지 않는다(CLAUDE.md 원칙 7).
  - 정상 → 사용자에게는 말하지 않고, Claude 에게 Eclipse 로 넘길 일(`rules/sap-handoff.md`)만 한 줄 알린다.
- 같은 세션(session_id)에서는 한 번만 알린다(`CLAUDE_PLUGIN_DATA/adt-vscode-check.json`).
- 이 훅은 검사가 아니라 안내다. 어떤 오류든 삼키고 exit 0 으로 끝나 세션을 막지 않는다. `HARNESS_NO_ADT_CHECK=1` 이면 끈다.
- 토큰은 어떤 출력에도 넣지 않는다.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import adt_vscode as av  # noqa: E402

TOTAL_LIMIT = 3.0
MAX_SESSIONS = 20
HANDOFF_HINT = (
    "[harness] 이 저장소는 SAP 공식 ADT MCP(adt-vscode, VS Code ADT 확장)를 쓴다. IAM 앱 게시, 비즈니스 카탈로그 만들기·앱 배정·게시, "
    "ABAP 오브젝트 삭제, (2702 전까지) 전송요청 릴리스는 공식 MCP 로 할 수 없으니, 그 일이 필요해지면 harness 규칙 rules/sap-handoff.md 대로 "
    "사람에게 Eclipse 에서 할 일을 짚어 맡기고 끝난 뒤 abap_ 조회 도구로 확인한다. ADT API 직접 호출 같은 다른 길로 대신 하지 않는다."
)
# VS Code 를 다시 켜면 열려 있던 세션의 adt-vscode 연결이 끊긴다(ECONNREFUSED, 2026-12-14 Windows 실측, #1139). 세션 시작 확인으로는
# 도중의 끊김을 못 잡으니, 그 순간 Claude 가 알리게 한다.
RECONNECT_HINT = (
    "세션 도중 abap_ 도구가 logged off·PROJECT_NOT_LOGGED_ON·No ABAP project found for destination 으로 실패하면 VS Code 로그온이 "
    "끊긴 것이니 쓰기를 멈추고 사용자에게 VS Code 에서 「ABAP: Log On to Destination」 으로 다시 로그온하라고 알린다(abap_destination_list "
    "목록은 끊긴 뒤에도 그대로라 로그온 증거가 아니다). "
    "세션 도중 abap_ 도구가 연결 거부(ECONNREFUSED, fetch failed 등)로 실패하면 VS Code 를 다시 켠 것이다. 사용자에게 터미널은 "
    "/mcp 에서 adt-vscode 를 Reconnect, 웹 콘솔 세션은 「다시 연결하기」 를 누르라고 알린다. 그래도 토큰 거절로 실패하면 "
    "/harness:adt-connect 를 다시 실행하게 한다."
)
NEW_EXTENSION = ("ABAP 확장을 막 설치했다면 VS Code 를 완전히 껐다 켠 뒤 다시 로그온하세요(화면에는 로그온돼 보여도 SAP 도구는 "
                 "로그온 안 됨으로 실패할 수 있어요).")
RECONNECT_USER = ("VS Code 를 켠 뒤에도 이 세션에서 SAP 도구가 안 되면 터미널은 /mcp 에서 adt-vscode 를 Reconnect, "
                  "웹 콘솔은 「다시 연결하기」 를 누르세요.")
CLAUDE_HINT = HANDOFF_HINT + " " + RECONNECT_HINT


def _user_action() -> str:
    try:
        from user_action import USER_ACTION  # noqa: PLC0415
        return USER_ACTION
    except Exception:  # noqa: BLE001
        return "🚨 직접 해 주세요:"


def _registered_entry(cwd: str):
    """(등록된 폴더, 항목) 또는 None. 못 읽으면 ("?", None)."""
    return av.registered_entry(cwd)


def _expected(folder: Path) -> list[str]:
    """env/adt-tiers.yaml 의 쓰기 허용 항목이 맡는 destination. 못 읽으면 빈 목록(목록이 비었는지만 본다)."""
    try:
        import adt_tiers  # noqa: PLC0415
        path = folder / adt_tiers.TIERS_RELATIVE_PATH
        if not path.is_file():
            return []
        tiers = adt_tiers.load_tiers(path)
        out = []
        for name, info in tiers.servers.items():
            if info["writes_allowed"] is True:
                out.extend(adt_tiers.destination_prefixes(tiers, name))
        return out
    except Exception:  # noqa: BLE001
        return []


def logon_targets(destinations, expected: list[str], most: int = 2) -> list[str]:
    """로그온을 실제로 물어볼 destination: 쓰기 허용 destination 에 맞는 것, 쓰기 허용을 모르면 목록 앞에서부터. 많아야 most 개."""
    picked = [d for d in destinations if not expected or any(d.upper() == w or d.upper().startswith(w + "_") for w in expected)]
    return picked[:most]


def decide(probe: av.Probe | None, expected: list[str], logon: dict | None = None) -> tuple[str | None, str]:
    """(사용자에게 띄울 말 또는 None, Claude 에게 줄 말). logon 은 destination → on | off | unknown."""
    want = ", ".join(expected) if expected else "개발 클라이언트"
    act = _user_action()
    if probe is None:
        return ("harness: VS Code ADT MCP 연결을 제때 확인하지 못했어요. SAP 도구가 안 되면 VS Code 가 켜져 있고 "
                "로그온했는지 확인하세요.",
                "[harness] 세션 시작 때 adt-vscode 연결을 확인하지 못했다(시간 초과). 연결됐다고 가정하지 말고, abap_ 도구가 "
                "실패하면 사용자에게 VS Code 를 켜고 로그온하라고 알린다.")
    if probe.state == "not_listening":
        msg = (f"{act} VS Code 를 켜고 「ABAP: Log On to Destination」 으로 {want} 에 로그온하세요. 지금은 SAP 에 연결돼 있지 않아요. "
               + RECONNECT_USER)
        return msg, ("[harness] VS Code ADT MCP 서버(adt-vscode)가 듣지 않는다(VS Code 꺼짐). 사용자가 VS Code 를 켜고 로그온하기 "
                     "전에는 abap_ 도구가 실패한다. SAP 일을 시작하기 전에 이 사실을 한 번 짚는다. " + CLAUDE_HINT)
    if probe.state == "unauthorized":
        msg = f"{act} VS Code ADT MCP 토큰이 바뀌어 연결이 안 돼요. /harness:adt-connect 를 다시 실행하세요."
        return msg, ("[harness] adt-vscode 가 토큰을 거절했다. 사용자가 /harness:adt-connect 를 다시 실행해야 한다. " + CLAUDE_HINT)
    if probe.state == "error":
        why = f"({probe.detail})" if probe.detail else ""
        return (f"harness: VS Code ADT MCP 연결을 확인하지 못했어요{why}. SAP 도구가 안 되면 VS Code 가 켜져 있고 로그온했는지 "
                "확인하세요.",
                f"[harness] 세션 시작 때 adt-vscode 연결을 확인하지 못했다{why}. 연결됐다고 가정하지 않는다. " + CLAUDE_HINT)
    upper = [d.upper() for d in probe.destinations]
    missing = [w for w in expected if not any(d == w or d.startswith(w + "_") for d in upper)]
    if not probe.destinations or missing:
        now = ", ".join(probe.destinations) if probe.destinations else "없음"
        msg = f"{act} VS Code 에서 「ABAP: Log On to Destination」 으로 {want} 에 로그온하세요. 지금 로그온된 곳: {now}."
        return msg, (f"[harness] adt-vscode 는 듣지만 {want} 에 로그온돼 있지 않다(지금: {now}). 로그온 전에는 abap_ 도구가 "
                     "PROJECT_NOT_LOGGED_ON 으로 실패한다. " + CLAUDE_HINT)
    logon = logon or {}
    off = [d for d, s in logon.items() if s == "off"]
    denied = [d for d, s in logon.items() if s == "denied"]
    unknown = [d for d, s in logon.items() if s not in ("on", "off", "denied")]
    if denied:
        names = ", ".join(denied)
        msg = f"{act} VS Code ADT MCP 가 {names} 를 쓰지 못하게 막고 있어요(허용 destination 밖). /harness:adt-connect 를 다시 실행하세요."
        return msg, (f"[harness] adt-vscode 가 {names} 를 'Destination access denied' 로 거절했다(VS Code 설정의 허용 destination 밖). "
                     "사용자가 /harness:adt-connect 를 다시 실행해야 한다. " + CLAUDE_HINT)
    if off:
        names = ", ".join(off)
        msg = f"{act} VS Code 로그온이 끊겼어요. 「ABAP: Log On to Destination」 으로 {names} 에 다시 로그온하세요. " + NEW_EXTENSION
        return msg, (f"[harness] adt-vscode 목록에는 {names} 가 있지만 로그온이 끊겼다({av.LOGON_PROBE_TOOL} 가 logged off 로 답함). "
                     "다시 로그온하기 전에는 abap_ 도구가 'The user is logged off' 로 실패한다. " + CLAUDE_HINT)
    if unknown:
        names = ", ".join(unknown)
        return (f"harness: VS Code ADT MCP 의 {names} 로그온 상태를 확인하지 못했어요. SAP 도구가 'logged off' 로 실패하면 "
                "「ABAP: Log On to Destination」 으로 다시 로그온하세요.",
                f"[harness] adt-vscode 목록에는 {names} 가 있지만 로그온 상태는 확인하지 못했다. 로그온됐다고 가정하지 않고, "
                "abap_ 도구가 'logged off' 로 실패하면 사용자에게 VS Code 에서 다시 로그온하라고 알린다. " + CLAUDE_HINT)
    return None, f"[harness] adt-vscode 연결 확인: 로그온된 destination {', '.join(probe.destinations)}. " + CLAUDE_HINT


def _state_path(env) -> Path:
    data = env.get("CLAUDE_PLUGIN_DATA")
    base = Path(data) if data else Path(tempfile.gettempdir()) / "harness-adt-vscode-check"
    return base / "adt-vscode-check.json"


def _already_told(env, session: str) -> bool:
    if not session:
        return False
    path = _state_path(env)
    try:
        told = json.loads(path.read_text(encoding="utf-8")).get("sessions", [])
        told = told if isinstance(told, list) else []
    except (OSError, ValueError, AttributeError):
        told = []
    if session in told:
        return True
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"sessions": (told + [session])[-MAX_SESSIONS:]}), encoding="utf-8")
    except OSError:
        pass
    return False


def run(payload: dict, env=None, prober=av.probe, limit: float = TOTAL_LIMIT,
        logon_checker=av.logon_state) -> str | None:
    env = os.environ if env is None else env
    if env.get("HARNESS_NO_ADT_CHECK") == "1":
        return None
    cwd = payload.get("cwd") or os.getcwd()
    if not isinstance(cwd, str):
        return None
    found = _registered_entry(cwd)
    # 등록이 없거나 .claude.json 을 못 읽었다 — 공식 경로인지조차 모른다. 말하지 않는다(확인했다고도 하지 않는다)
    if found is None or found[1] is None:
        return None
    folder, entry = found
    session = payload.get("session_id") if isinstance(payload.get("session_id"), str) else ""
    if _already_told(env, session):
        return None
    expected = _expected(Path(folder))
    url = entry.get("url") if isinstance(entry.get("url"), str) else av.DEFAULT_URL
    token = av.bearer_of(entry)
    box: dict = {}

    targets: list[str] = []
    box["logon"] = {}

    def work():
        probe = prober(url, token, connect_timeout=0.5, timeout=2.0)
        box["probe"] = probe
        if probe.state != "ok":
            return
        targets.extend(logon_targets(probe.destinations, expected))
        for name in list(targets):
            box["logon"][name] = logon_checker(url, token, name, connect_timeout=0.5, timeout=2.0)

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(limit)
    logon = {name: box["logon"].get(name, "unknown") for name in list(targets)}
    system, context = decide(box.get("probe"), expected, logon)
    out: dict = {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": av.mask(context, token)}}
    if system:
        out["systemMessage"] = av.mask(system, token)
    return json.dumps(out, ensure_ascii=False)


def main() -> int:
    try:
        for stream in (sys.stdin, sys.stdout):
            stream.reconfigure(encoding="utf-8")
        try:
            payload = json.loads(sys.stdin.read() or "{}")
        except ValueError:
            payload = {}
        out = run(payload if isinstance(payload, dict) else {})
        if out:
            sys.stdout.write(out + "\n")
            sys.stdout.flush()
    except Exception:  # noqa: BLE001 - 안내일 뿐이라 어떤 실패도 세션을 막지 않는다
        pass
    os._exit(0)  # 시간 초과로 남은 확인 스레드를 기다리지 않는다


if __name__ == "__main__":
    main()
