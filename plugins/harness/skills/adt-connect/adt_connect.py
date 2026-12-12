"""`/harness:adt-connect` — VS Code ADT 확장 안의 SAP 공식 ADT MCP 서버에 Claude Code 를 잇고, 원래대로 되돌린다(#1102).

    adt_connect.py connect [--root DIR] [--wait 초]   # 설정 쓰기 → 토큰 기다림 → adt-vscode 등록 → 연결 확인
    adt_connect.py undo    [--root DIR]               # 등록 지우기 → 백업한 VS Code 설정 되돌리기
    adt_connect.py status  [--root DIR]               # 읽기만: 등록·설정·연결 상태

stdout 은 JSON 한 줄(`status`, `message`, `steps`)이다. 종료코드 0 = 끝남, 1 = 사람이 할 일이 남음(VS Code 켜기·로그온),
2 = 하지 않았거나 못 함(파일 없음, 설정을 안전하게 못 고침, claude 명령 실패 등. 무엇을 손으로 할지 message 에 있다).

- 바꾸는 VS Code 키: `adt.mcpServer.enabled`, `adt.mcpServer.accessRestrictionsEnabled`, `adt.mcpServer.accessRestrictions`
  (`destinations` = `env/adt-tiers.yaml` 의 `writes_allowed: true` 항목이 맡는 destination, `packages-objectChanges` = 그 항목의
  `packages`), `adt.mcpServer.enableEditFileToolForABAPObjects`. 읽기 전용 항목(100 등)은 넣지 않는다.
- 처음 쓰기 전에 네 키의 원래 값(없었는지 포함)을 저장소 밖 `<CLAUDE_CONFIG_DIR 또는 ~/.claude>/harness-adt-connect/backup.json`
  에 남긴다. 다시 실행해도 백업은 덮지 않는다(처음 값이 정본). `undo` 는 이 값을 그대로 되돌리고 없던 키는 지운다.
  같은 PC 의 다른 저장소도 연결돼 있으면 VS Code 설정은 그 저장소까지 끊길 때 되돌린다.
- 토큰(`adt.mcpServer.token`)은 확장이 쓴다. 이 스크립트는 읽어 `claude mcp add --scope local` 에 넘기기만 하고, 어떤 출력·
  파일에도 쓰지 않는다(claude 명령의 출력도 가려서 낸다).
- 다시 실행해도 된다: 값이 같으면 쓰지 않고, 등록된 토큰이 같으면 다시 등록하지 않는다. 토큰이 바뀌었으면 다시 등록한다.
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parent.parent / "hooks"))
sys.path.insert(0, str(_HERE.parent.parent / "console"))

import adt_tiers  # noqa: E402
import adt_vscode as av  # noqa: E402

BACKUP_NAME = "backup.json"


class Stop(Exception):
    def __init__(self, status: str, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def state_dir(env=None) -> Path:
    env = os.environ if env is None else env
    override = env.get("HARNESS_ADT_CONNECT_DIR")
    if override:
        return Path(override)
    base = env.get("CLAUDE_CONFIG_DIR")
    return (Path(base) if base else Path.home() / ".claude") / "harness-adt-connect"


def claude_command(env=None) -> list[str]:
    env = os.environ if env is None else env
    override = env.get("HARNESS_CLAUDE_CMD")
    if override:
        return [override]
    try:
        import platform_compat  # noqa: PLC0415
        cmd = platform_compat.find_claude()
    except Exception:  # noqa: BLE001
        cmd = None
    if not cmd:
        raise Stop("cannot", "claude 명령을 찾지 못했어요. Claude Code 가 설치된 터미널에서 다시 실행하세요.")
    return cmd


def run_claude(args: list[str], cwd: Path, secrets=()) -> tuple[int, str]:
    kwargs = {}
    try:
        import platform_compat  # noqa: PLC0415
        kwargs = platform_compat.hidden_window_kwargs()
    except Exception:  # noqa: BLE001
        pass
    try:
        proc = subprocess.run(claude_command() + args, cwd=str(cwd), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=60, stdin=subprocess.DEVNULL, **kwargs)
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, av.mask(f"{type(exc).__name__}: {exc}", *secrets)
    return proc.returncode, av.mask((proc.stdout or "") + (proc.stderr or ""), *secrets).strip()


# --- 기준 읽기 ------------------------------------------------------------------

def project_root(arg: str | None) -> Path:
    root = av.repo_top(arg or os.getcwd())
    if root is None:
        raise Stop("cannot", "git 저장소 안에서 실행하세요(Project Repository 폴더).")
    if (root / ".claude-plugin" / "marketplace.json").is_file():
        raise Stop("refused", "여기는 harness 플러그인 저장소예요. SAP 를 쓰는 Project Repository 에서 실행하세요.")
    return root


def wanted_settings(root: Path) -> tuple[dict, str]:
    """(VS Code 에 쓸 값, 쓰기 허용 destination 설명)."""
    path = root / adt_tiers.TIERS_RELATIVE_PATH
    if not path.is_file():
        raise Stop("refused", "env/adt-tiers.yaml 이 없어 어느 SAP 클라이언트에 연결할지 몰라요. 관리자가 "
                              "env/adt-tiers.example.yaml 을 보고 env/adt-tiers.yaml 을 만든 뒤 다시 실행하세요.")
    try:
        tiers = adt_tiers.load_tiers(path)
        raw = adt_tiers.parse_simple_yaml(path.read_text(encoding="utf-8-sig"))
    except (adt_tiers.TiersError, OSError) as exc:
        raise Stop("cannot", f"env/adt-tiers.yaml 을 읽지 못했어요: {exc}") from exc
    writable = [n for n, info in tiers.servers.items() if info["writes_allowed"] is True]
    if not writable:
        raise Stop("refused", "env/adt-tiers.yaml 에 writes_allowed: true 인 서버가 없어요. 연결할 개발 클라이언트를 "
                              "관리자가 정해 적은 뒤 다시 실행하세요.")
    dests: list[str] = []
    packages: list[str] = []
    for name in writable:
        prefixes = adt_tiers.destination_prefixes(tiers, name)
        if not prefixes:
            raise Stop("refused", f"env/adt-tiers.yaml 의 {name} 항목으로 destination 을 정하지 못했어요. 최상위 system 과 "
                                  f"항목의 client, 또는 항목의 destinations 를 적으세요.")
        for p in prefixes:
            for pattern in (p, p + "_*"):
                if pattern not in dests:
                    dests.append(pattern)
        pk = (raw.get("servers") or {}).get(name, {}).get("packages")
        if isinstance(pk, str):
            pk = [pk]
        if pk is None:
            # packages 를 따로 적지 않았으면 개발 표준의 고객 오브젝트 접두어(naming.object_prefixes, 예: [Z, Y])
            # 로 시작하는 패키지를 허용한다. SAP 표준 패키지는 이 접두어로 시작하지 않는다(12/13 결정).
            prefixes_cfg = (raw.get("naming") or {}).get("object_prefixes") if isinstance(raw.get("naming"), dict) else None
            if isinstance(prefixes_cfg, str):
                prefixes_cfg = [prefixes_cfg]
            if isinstance(prefixes_cfg, list) and prefixes_cfg and all(isinstance(x, str) and x.strip() for x in prefixes_cfg):
                pk = [x.strip().rstrip("*") + "*" for x in prefixes_cfg]
        if not isinstance(pk, list) or not pk or not all(isinstance(x, str) and x.strip() for x in pk):
            raise Stop("refused", f"env/adt-tiers.yaml 의 {name} 항목에 packages(만들고 고쳐도 되는 패키지 패턴, 예: "
                                  f"[ZDEV*])도, 최상위 naming.object_prefixes(예: [Z, Y])도 없어요. 관리자가 정해 적은 뒤 다시 실행하세요. 모두 허용하려면 [\"*\"] 로 적어요.")
        for x in pk:
            if x.strip() not in packages:
                packages.append(x.strip())
    values = {
        av.ENABLED_KEY: True,
        av.RESTRICT_ON_KEY: True,
        av.RESTRICT_KEY: {"destinations": ",".join(dests), "packages-objectChanges": ",".join(packages)},
        av.EDIT_TOOL_KEY: True,
    }
    return values, ", ".join(d for d in dests if not d.endswith("_*"))


def _hand_settings(values: dict) -> str:
    lines = [f'"{k}": {json.dumps(v, ensure_ascii=False)}' for k, v in values.items()]
    return "VS Code 에서 설정(JSON)을 열어 다음 값을 직접 적어 주세요: " + "; ".join(lines)


# --- 백업 -----------------------------------------------------------------------

def load_backup(directory: Path) -> dict | None:
    try:
        data = json.loads((directory / BACKUP_NAME).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise Stop("cannot", f"백업 파일({directory / BACKUP_NAME})을 읽지 못했어요: {exc}") from exc
    return data if isinstance(data, dict) else None


def save_backup(directory: Path, data: dict) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    tmp = directory / (BACKUP_NAME + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, directory / BACKUP_NAME)


# --- 등록·확인 ------------------------------------------------------------------

def _listening(url: str) -> bool:
    try:
        parts = urlsplit(url)
        host = "127.0.0.1" if parts.hostname in (None, "localhost") else parts.hostname
        with socket.create_connection((host, parts.port or 80), timeout=0.5):
            return True
    except (OSError, ValueError):
        return False


def _read_token(settings: Path) -> str | None:
    try:
        token = av.read_jsonc(settings).get(av.TOKEN_KEY)
    except av.JsoncError:
        return None
    return token if isinstance(token, str) and token.strip() else None


def ensure_registration(root: Path, token: str, url: str, steps: list) -> None:
    readable, entry = av.registration(root)
    if readable and entry and av.bearer_of(entry) == token and entry.get("url") == url:
        steps.append("adt-vscode 등록: 이미 같은 토큰으로 등록돼 있어 그대로 뒀어요")
        return
    if entry or not readable:
        rc, out = run_claude(["mcp", "remove", av.SERVER_NAME, "--scope", "local"], root, (token,))
        if rc != 0 and entry:
            raise Stop("cannot", f"예전 adt-vscode 등록을 지우지 못했어요: {out}")
    rc, out = run_claude(["mcp", "add", "--scope", "local", "--transport", "http", av.SERVER_NAME, url,
                          "--header", f"Authorization: Bearer {token}"], root, (token,))
    if rc != 0:
        raise Stop("cannot", f"claude mcp add 가 실패했어요: {out}")
    readable, entry = av.registration(root)
    if readable and (entry is None or av.bearer_of(entry) != token):
        raise Stop("cannot", "claude mcp add 는 끝났는데 이 폴더의 등록이 보이지 않아요. Claude Code 를 이 폴더에서 연 뒤 "
                             "다시 실행하세요.")
    steps.append("adt-vscode 를 이 폴더(local 범위)에 등록했어요")


def describe_probe(result: av.Probe, expected: str) -> tuple[str, str]:
    """(status, 사용자에게 할 말)."""
    want = [d.strip() for d in expected.split(",") if d.strip()]
    if result.state == "not_listening":
        return "action", "VS Code 가 꺼져 있거나 ADT MCP 서버가 아직 안 떴어요. VS Code 를 켜고 「ABAP: Log On to Destination」 으로 " \
                         f"{expected} 에 로그온하세요."
    if result.state == "unauthorized":
        return "cannot", "VS Code ADT MCP 가 토큰을 거절했어요. /harness:adt-connect 를 다시 실행하세요."
    if result.state == "error":
        return "action", f"VS Code ADT MCP 연결을 확인하지 못했어요({result.detail}). VS Code 가 켜져 있고 로그온했는지 확인하세요."
    upper = [d.upper() for d in result.destinations]
    ok = [w for w in want if any(d == w.upper() or d.startswith(w.upper() + "_") for d in upper)]
    if not result.destinations:
        return "action", f"VS Code 에서 「ABAP: Log On to Destination」 으로 {expected} 에 로그온하세요. 지금 로그온된 곳이 없어요."
    if not ok:
        return "action", (f"VS Code 에 로그온된 곳({', '.join(result.destinations)})에 {expected} 가 없어요. "
                          f"「ABAP: Log On to Destination」 으로 {expected} 에 로그온하세요.")
    return "ok", f"연결됐어요. 로그온된 destination: {', '.join(result.destinations)}"


# --- 명령 -----------------------------------------------------------------------

def connect(root_arg: str | None, wait: float) -> tuple[str, str, list]:
    steps: list[str] = []
    root = project_root(root_arg)
    values, expected = wanted_settings(root)
    mcp_json = root / ".mcp.json"
    if mcp_json.is_file() and f'"{av.SERVER_NAME}"' in mcp_json.read_text(encoding="utf-8", errors="replace"):
        raise Stop("refused", ".mcp.json 에 adt-vscode 가 있어요. 토큰이 저장소에 들어가지 않게 .mcp.json 에서 그 항목을 빼고 "
                              "다시 실행하세요.")
    settings = av.vscode_settings_path()
    try:
        current = av.read_jsonc(settings)
    except av.JsoncError as exc:
        raise Stop("cannot", f"VS Code 설정 파일을 안전하게 읽지 못해 고치지 않았어요({exc}). " + _hand_settings(values)) from exc

    directory = state_dir()
    backup = load_backup(directory)
    if backup is None:
        backup = {"settings": str(settings),
                  "keys": {k: {"exists": k in current, "value": current.get(k)} for k in av.MANAGED_KEYS},
                  "projects": []}
        save_backup(directory, backup)
        steps.append(f"원래 VS Code 값을 백업했어요({directory / BACKUP_NAME})")
    elif av._norm(backup.get("settings", "")) != av._norm(str(settings)):
        raise Stop("cannot", f"백업({directory / BACKUP_NAME})이 다른 VS Code 설정 파일의 것이에요. 먼저 그 연결을 되돌리세요.")

    old_token = current.get(av.TOKEN_KEY) if isinstance(current.get(av.TOKEN_KEY), str) else None
    changes = {k: v for k, v in values.items() if current.get(k) != v}
    was_enabled = current.get(av.ENABLED_KEY) is True
    if changes:
        try:
            av.write_settings(settings, changes)
        except (av.JsoncError, OSError) as exc:
            raise Stop("cannot", f"VS Code 설정을 안전하게 고치지 못해 그대로 뒀어요({exc}). " + _hand_settings(values)) from exc
        steps.append("VS Code 설정을 고쳤어요: " + ", ".join(changes))
    else:
        steps.append("VS Code 설정은 이미 맞아 그대로 뒀어요")

    url = os.environ.get("HARNESS_ADT_MCP_URL") or av.DEFAULT_URL  # 시험용으로만 바꾼다
    started = time.monotonic()
    deadline = started + max(wait, 0)
    token = _read_token(settings)
    while time.monotonic() < deadline:
        # 방금 켰으면 확장이 새 토큰을 쓸 틈을 준다(같은 토큰을 다시 쓰는 경우도 있어 5초 뒤에는 그대로 쓴다)
        fresh = token and (was_enabled or token != old_token or time.monotonic() - started > 5)
        if fresh and _listening(url):
            break
        time.sleep(0.5)
        token = _read_token(settings)
    if not token:
        save_backup(directory, backup)
        return "action", ("VS Code 가 아직 ADT MCP 토큰을 쓰지 않았어요. VS Code 를 켜 두고(ABAP 확장 설치 필요) "
                          "/harness:adt-connect 를 다시 실행하세요."), steps

    ensure_registration(root, token, url, steps)
    projects = [p for p in backup.get("projects", []) if av._norm(p) != av._norm(str(root))]
    backup["projects"] = projects + [str(root)]
    save_backup(directory, backup)

    result = av.probe(url, token, connect_timeout=1.0, timeout=5.0)
    if result.state == "unauthorized":
        new_token = _read_token(settings)
        if new_token and new_token != token:
            ensure_registration(root, new_token, url, steps)
            result = av.probe(url, new_token, connect_timeout=1.0, timeout=5.0)
    status, message = describe_probe(result, expected)
    if changes and status == "ok":
        message += ". 설정을 바꿔 ADT MCP 서버가 다시 떴다면 VS Code 에서 다시 로그온해야 할 수 있어요"
    message += ". Claude Code 를 새로 열거나 /mcp 에서 adt-vscode 를 다시 연결하면 도구가 보여요."
    return status, message, steps


def undo(root_arg: str | None) -> tuple[str, str, list]:
    steps: list[str] = []
    root = project_root(root_arg)
    readable, entry = av.registration(root)
    if entry or not readable:
        rc, out = run_claude(["mcp", "remove", av.SERVER_NAME, "--scope", "local"], root, (av.bearer_of(entry),))
        readable, entry = av.registration(root)
        if entry is not None:
            raise Stop("cannot", f"adt-vscode 등록을 지우지 못했어요: {out}")
        steps.append("adt-vscode 등록을 지웠어요" if rc == 0 else "지울 adt-vscode 등록이 없었어요")
    else:
        steps.append("지울 adt-vscode 등록이 없었어요")

    directory = state_dir()
    backup = load_backup(directory)
    if backup is None:
        return "ok", "되돌릴 VS Code 설정 백업이 없어요(이 PC 에서 연결한 적이 없거나 이미 되돌렸어요).", steps
    others = [p for p in backup.get("projects", []) if av._norm(p) != av._norm(str(root))]
    if others:
        backup["projects"] = others
        save_backup(directory, backup)
        return "ok", ("이 폴더의 연결은 끊었어요. 다른 저장소(" + ", ".join(others) + ")도 VS Code ADT MCP 를 쓰고 있어 "
                      "VS Code 설정은 그대로 뒀어요. 그 저장소에서도 되돌리면 설정이 원래대로 돌아가요."), steps
    keys = backup.get("keys") or {}
    changes = {k: (v.get("value") if v.get("exists") else av.REMOVE) for k, v in keys.items() if k in av.MANAGED_KEYS}
    settings = Path(backup.get("settings") or av.vscode_settings_path())
    try:
        current = av.read_jsonc(settings)
        changes = {k: v for k, v in changes.items()
                   if not ((v is av.REMOVE and k not in current) or (v is not av.REMOVE and current.get(k) == v))}
        if changes:
            av.write_settings(settings, changes)
    except (av.JsoncError, OSError) as exc:
        hand = "; ".join(f'"{k}": ' + ("(지우기)" if v is av.REMOVE else json.dumps(v, ensure_ascii=False))
                         for k, v in changes.items())
        raise Stop("cannot", f"VS Code 설정을 안전하게 되돌리지 못했어요({exc}). 직접 되돌려 주세요: {hand}") from exc
    (directory / BACKUP_NAME).unlink(missing_ok=True)
    steps.append("VS Code 설정을 연결 전 값으로 되돌렸어요" if changes else "VS Code 설정은 이미 연결 전 값이었어요")
    return "ok", "VS Code ADT MCP 연결을 되돌렸어요. Claude Code 를 새로 열면 adt-vscode 도구가 사라져요.", steps


def status(root_arg: str | None) -> tuple[str, str, list]:
    steps: list[str] = []
    root = project_root(root_arg)
    readable, entry = av.registration(root)
    if not readable:
        return "cannot", "Claude Code 설정(.claude.json)을 읽지 못해 등록 여부를 확인하지 못했어요.", steps
    if entry is None:
        return "action", "이 폴더에는 adt-vscode 가 등록돼 있지 않아요. /harness:adt-connect 로 연결하세요.", steps
    try:
        _, expected = wanted_settings(root)
        setting_problem = None
    except Stop as exc:
        # 설정(env/adt-tiers.yaml)이 모자라도 연결 상태는 그대로 알린다. 기대 destination 을 모를 때
        # 「로그온된 곳이 틀렸다」고 지어내지 않는다.
        expected, setting_problem = None, exc
    result = av.probe(entry.get("url") or av.DEFAULT_URL, av.bearer_of(entry), connect_timeout=1.0, timeout=5.0)
    if setting_problem is None:
        st, message = describe_probe(result, expected)
        return st, message, steps
    if result.state == "ok" and result.destinations:
        now = f"VS Code 연결은 돼 있어요(로그온된 destination: {', '.join(result.destinations)}). "
    else:
        _, now = describe_probe(result, "개발 클라이언트")
        now += " "
    status_word = "cannot" if setting_problem.status == "cannot" else "action"
    return status_word, now + "다만 " + setting_problem.message, steps


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    parser = argparse.ArgumentParser(description="VS Code ADT MCP 연결(#1102)")
    parser.add_argument("command", choices=("connect", "undo", "status"))
    parser.add_argument("--root", default=None)
    parser.add_argument("--wait", type=float, default=30.0)
    args = parser.parse_args(argv)
    try:
        if args.command == "connect":
            st, message, steps = connect(args.root, args.wait)
        elif args.command == "undo":
            st, message, steps = undo(args.root)
        else:
            st, message, steps = status(args.root)
    except Stop as stop:
        st, message, steps = stop.status, stop.message, []
    out = av.mask(json.dumps({"status": st, "message": message, "steps": steps}, ensure_ascii=False))
    print(out)
    return {"ok": 0, "action": 1}.get(st, 2)


if __name__ == "__main__":
    raise SystemExit(main())
