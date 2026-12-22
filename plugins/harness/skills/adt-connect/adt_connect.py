"""`/harness:adt-connect` — VS Code ADT 확장 안의 SAP 공식 ADT MCP 서버에 Claude Code 를 잇고, 원래대로 되돌린다(#1102).

    adt_connect.py connect [--root DIR] [--wait 초] [--install-vscode]
                                                      # VS Code·ABAP 확장 확인(#1105) → 설정 쓰기 → 토큰 기다림 → 등록 → 연결 확인
    adt_connect.py undo    [--root DIR]               # 등록 지우기 → 백업한 VS Code 설정 되돌리기
    adt_connect.py status  [--root DIR]               # 읽기만: 등록·설정·연결 상태

stdout 은 JSON 한 줄(`status`, `message`, `steps`)이다. 종료코드 0 = 끝남, 1 = 사람이 할 일이 남음(VS Code 켜기·로그온),
2 = 하지 않았거나 못 함(파일 없음, 설정을 안전하게 못 고침, claude 명령 실패 등. 무엇을 손으로 할지 message 에 있다).

- 바꾸는 VS Code 키: `adt.mcpServer.enabled`, `adt.mcpServer.accessRestrictionsEnabled`, `adt.mcpServer.accessRestrictions`
  (`destinations` = `env/adt-tiers.yaml` 의 모든 서버 항목이 맡는 destination, `packages-objectChanges` = `writes_allowed: true`
  항목의 `packages`), `adt.mcpServer.enableEditFileToolForABAPObjects`. 읽기 전용 항목(100 등)도 destination 은 넣어 읽을 수
  있게 하고(#1117), 그 항목의 쓰기는 하네스 가드(writes_allowed: false)가 막는다. VS Code 로는 destination 하나만 읽기 전용으로
  만들 수 없다. 연결 확인이 로그온을 요구하는 곳은 쓰기 허용 항목뿐이다(읽기 전용은 쓰는 사람만 로그온한다).
- 처음 쓰기 전에 네 키의 원래 값(없었는지 포함)을 저장소 밖 `<CLAUDE_CONFIG_DIR 또는 ~/.claude>/harness-adt-connect/backup.json`
  에 남긴다. 다시 실행해도 백업은 덮지 않는다(처음 값이 정본). `undo` 는 이 값을 그대로 되돌리고 없던 키는 지운다.
  같은 PC 의 다른 저장소도 연결돼 있으면 VS Code 설정은 그 저장소까지 끊길 때 되돌린다.
- 토큰(`adt.mcpServer.token`)은 확장이 쓴다. 이 스크립트는 읽어 `claude mcp add --scope local` 에 넘기기만 하고, 어떤 출력·
  파일에도 쓰지 않는다(claude 명령의 출력도 가려서 낸다).
- 다시 실행해도 된다: 값이 같으면 쓰지 않고, 등록된 토큰이 같으면 다시 등록하지 않는다. 토큰이 바뀌었으면 다시 등록한다.
- 준비 확인(#1105): `code` 명령이 없으면 VS Code 를 말없이 깔지 않는다. `status: action`, `next: install-vscode` 로 멈추고,
  사용자가 설치해도 된다고 하면 `connect --install-vscode` 가 Windows 는 winget(사용자 범위), macOS 는 brew cask 로 설치한다.
  설치 뒤에도 `code` 를 못 찾으면 됐다고 하지 않고 `cannot` 과 공식 내려받기 주소를 낸다. ABAP 확장(sapse.adt-vscode)이
  없으면 `code --install-extension` 으로 설치하고 목록을 다시 읽어 확인한다.
- 되돌리기는 백업한 원래 글자(`raw`)를 그 자리에 다시 넣어, 다른 데를 안 고쳤으면 설정 파일이 연결 전과 글자까지 같다(#1105).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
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
EXTENSION_ID = "sapse.adt-vscode"
VSCODE_DOWNLOAD = "https://code.visualstudio.com/download"
EXTENSION_PAGE = "https://marketplace.visualstudio.com/items?itemName=SAPSE.adt-vscode"
WINGET_ARGS = ["install", "-e", "--id", "Microsoft.VisualStudioCode", "--scope", "user",
               "--accept-package-agreements", "--accept-source-agreements", "--silent"]
BREW_ARGS = ["install", "--cask", "visual-studio-code"]
INSTALL_TIMEOUT = 420  # 확장 설치까지 Bash 도구 한도(10분) 안에서 끝나게
EXTENSION_TIMEOUT = 120
LIST_TIMEOUT = 60


class Stop(Exception):
    def __init__(self, status: str, message: str, steps: list | None = None, next_step: str | None = None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.steps = steps or []
        self.next_step = next_step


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


def _hidden_kwargs() -> dict:
    try:
        import platform_compat  # noqa: PLC0415
        return platform_compat.hidden_window_kwargs()
    except Exception:  # noqa: BLE001
        return {}


def run_claude(args: list[str], cwd: Path, secrets=()) -> tuple[int, str]:
    kwargs = _hidden_kwargs()
    try:
        proc = subprocess.run(claude_command() + args, cwd=str(cwd), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=60, stdin=subprocess.DEVNULL, **kwargs)
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, av.mask(f"{type(exc).__name__}: {exc}", *secrets)
    return proc.returncode, av.mask((proc.stdout or "") + (proc.stderr or ""), *secrets).strip()


# --- 준비: VS Code·ABAP 확장 (#1105) ------------------------------------------------

def _platform() -> str:
    return sys.platform


def run_cmd(args: list[str], timeout: float) -> tuple[int, str]:
    """외부 명령(code·winget·brew). 실패도 (코드, 출력)으로. 시험은 이 함수를 바꿔 끼운다.

    Windows 의 code.cmd 도 목록으로 바로 부른다(CreateProcess 가 .cmd 를 cmd 로 돌린다). 인자는 고정 글자뿐이다."""
    try:
        proc = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, stdin=subprocess.DEVNULL, **_hidden_kwargs())
    except subprocess.TimeoutExpired:
        return 124, f"{int(timeout)}초 안에 끝나지 않았어요"
    except (OSError, subprocess.SubprocessError) as exc:
        return 127, f"{type(exc).__name__}: {exc}"
    return proc.returncode, av.mask((proc.stdout or "") + (proc.stderr or "")).strip()


def _tail(text: str, limit: int = 300) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else "…" + text[-limit:]


def code_candidates(env=None, platform: str | None = None, home: Path | None = None) -> list[str]:
    """PATH 밖에서 `code` 를 찾을 자리(설치 직후에는 PATH 가 아직 안 바뀐다)."""
    env = os.environ if env is None else env
    platform = platform or _platform()
    home = home or Path.home()
    out: list[str] = []
    if platform.startswith("win"):
        local = env.get("LOCALAPPDATA") or str(home / "AppData" / "Local")
        out.append(os.path.join(local, "Programs", "Microsoft VS Code", "bin", "code.cmd"))
        for var in ("ProgramFiles", "ProgramFiles(x86)"):
            if env.get(var):
                out.append(os.path.join(env[var], "Microsoft VS Code", "bin", "code.cmd"))
    elif platform == "darwin":
        # macOS 경로는 늘 「/」 다. Path 로 이으면 Windows 에서 돌린 시험에서 역슬래시가 섞인다(12/13 CI)
        app = "Visual Studio Code.app/Contents/Resources/app/bin/code"
        out += ["/Applications/" + app, str(home).replace("\\", "/").rstrip("/") + "/Applications/" + app,
                "/opt/homebrew/bin/code", "/usr/local/bin/code"]
    else:
        out += ["/usr/bin/code", "/usr/share/code/bin/code", "/snap/bin/code"]
    return out


def find_code(env=None, platform: str | None = None, which=None, exists=None) -> str | None:
    """VS Code 의 `code` 명령 경로. 없으면 None. `HARNESS_VSCODE_CODE_CMD` 로 바꿀 수 있다(시험용)."""
    env = os.environ if env is None else env
    which = which or shutil.which
    exists = exists or os.path.isfile
    override = env.get("HARNESS_VSCODE_CODE_CMD")
    if override:
        return override if exists(override) else None
    platform = platform or _platform()
    if platform.startswith("win"):
        # Git Bash 의 PATH 에는 확장자 없는 sh 스크립트 `code` 도 있어 그대로는 못 부른다. .cmd·.exe 만 쓴다.
        found = which("code.cmd") or which("code")
        if found and not found.lower().endswith((".cmd", ".exe", ".bat")):
            found = None
    else:
        found = which("code")
    if found:
        return found
    return next((c for c in code_candidates(env, platform) if exists(c)), None)


def _find_installer(platform: str, which=None, exists=None) -> list[str] | None:
    which = which or shutil.which
    exists = exists or os.path.isfile
    if platform.startswith("win"):
        exe = which("winget")
        return [exe] + WINGET_ARGS if exe else None
    if platform == "darwin":
        exe = which("brew") or next((p for p in ("/opt/homebrew/bin/brew", "/usr/local/bin/brew") if exists(p)), None)
        return [exe] + BREW_ARGS if exe else None
    return None


def install_vscode(steps: list) -> str:
    """사용자가 설치해도 된다고 한 뒤에만 부른다. 설치 뒤 `code` 경로. 못 하면 Stop(cannot)."""
    platform = _platform()
    manual = f"{VSCODE_DOWNLOAD} 에서 VS Code 를 받아 설치한 뒤 /harness:adt-connect 를 다시 실행하세요."
    cmd = _find_installer(platform)
    if cmd is None:
        tool = "winget" if platform.startswith("win") else ("brew(Homebrew)" if platform == "darwin" else "자동 설치 도구")
        raise Stop("cannot", f"{tool} 를 찾지 못해 VS Code 를 설치하지 못했어요. " + manual, steps)
    rc, out = run_cmd(cmd, INSTALL_TIMEOUT)
    code = find_code()
    if code is None:
        why = f"설치 명령이 실패했어요(코드 {rc}: {_tail(out)})" if rc != 0 else "설치 명령은 끝났는데 code 명령이 보이지 않아요"
        raise Stop("cannot", f"VS Code 를 설치하지 못했어요. {why}. 회사 PC 정책으로 막혔을 수 있어요. " + manual, steps)
    steps.append("VS Code 를 설치했어요(" + ("winget, 이 사용자 범위" if platform.startswith("win") else "brew cask") + ")"
                 + ("" if rc == 0 else f". 설치 명령은 코드 {rc} 로 끝났지만 code 명령을 찾았어요"))
    return code


def _extensions(code: str) -> set[str] | None:
    rc, out = run_cmd([code, "--list-extensions"], LIST_TIMEOUT)
    if rc != 0:
        return None
    return {line.strip().lower() for line in out.splitlines() if line.strip()}


def ensure_prerequisites(steps: list, allow_install: bool) -> bool:
    """VS Code 와 ABAP 확장이 있는지 보고, 없으면 (허락받은 만큼) 설치한다. 이번에 ABAP 확장을 설치했으면 True."""
    code = find_code()
    if code is None:
        if not allow_install:
            how = ("winget 으로 이 사용자에게만" if _platform().startswith("win")
                   else "Homebrew 로" if _platform() == "darwin" else None)
            if how is None:
                raise Stop("cannot", f"이 PC 에서 VS Code 를 찾지 못했어요. {VSCODE_DOWNLOAD} 에서 받아 설치한 뒤 "
                                     "/harness:adt-connect 를 다시 실행하세요.", steps)
            raise Stop("action", f"이 PC 에 VS Code 가 없어요. {how} 설치할까요? 설치하면 SAP ABAP 확장까지 이어서 깔아요.",
                       steps, next_step="install-vscode")
        code = install_vscode(steps)
    else:
        steps.append("VS Code: 이미 있어 건너뛰었어요")
    have = _extensions(code)
    if have is None:
        raise Stop("cannot", "VS Code 확장 목록을 읽지 못해 ABAP 확장이 있는지 확인하지 못했어요. VS Code 확장 화면에서 "
                             f"「ABAP」(SAP, {EXTENSION_ID})을 찾아 설치한 뒤 다시 실행하세요.", steps)
    if EXTENSION_ID in have:
        steps.append(f"ABAP 확장({EXTENSION_ID}): 이미 있어 건너뛰었어요")
        return False
    rc, out = run_cmd([code, "--install-extension", EXTENSION_ID], EXTENSION_TIMEOUT)
    have = _extensions(code)
    if have is None or EXTENSION_ID not in have:
        why = f"코드 {rc}: {_tail(out)}" if rc != 0 else "설치 뒤 확장 목록에 보이지 않아요"
        raise Stop("cannot", f"ABAP 확장({EXTENSION_ID})을 설치하지 못했어요({why}). VS Code 확장 화면에서 「ABAP」 을 찾아 "
                             f"설치하거나 {EXTENSION_PAGE} 에서 설치한 뒤 다시 실행하세요.", steps)
    steps.append(f"ABAP 확장({EXTENSION_ID})을 설치했어요")
    return True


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
    # 읽기 전용 항목(100 등)의 destination 도 허용 목록에 넣는다(#1117, 12/13 결정). VS Code 는 destination 하나를 읽기 전용으로
    # 만들 수 없어(packages-objectChanges 는 허용 destination 모두에 걸린다) 쓰기는 하네스 가드(mcp_source_guard.py →
    # adt_tiers.py 의 writes_allowed: false)가 SAP 에 닿기 전에 막는다. 패키지는 쓰기 허용 항목에서만 정한다.
    # destination 을 정할 수 없는 읽기 전용 항목은 건너뛴다(그 항목은 공식 경로로 읽지 못할 뿐, 쓰기 연결에는 상관없다).
    for name in tiers.servers:
        if name in writable:
            continue
        for p in adt_tiers.destination_prefixes(tiers, name):
            for pattern in (p, p + "_*"):
                if pattern not in dests:
                    dests.append(pattern)
    write_dests = [p for n in writable for p in adt_tiers.destination_prefixes(tiers, n)]
    values = {
        av.ENABLED_KEY: True,
        av.RESTRICT_ON_KEY: True,
        av.RESTRICT_KEY: {"destinations": ",".join(dests), "packages-objectChanges": ",".join(packages)},
        av.EDIT_TOOL_KEY: True,
    }
    # 두 번째 값은 연결 확인이 꼭 로그온돼 있어야 하는 곳(쓰기 허용 항목)만이다. 읽기 전용(100)은 쓰는 사람만 로그온한다.
    return values, ", ".join(dict.fromkeys(write_dests))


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


WHERE_UNKNOWN = ("adt-vscode 등록 위치를 확인하지 못했어요. 이 폴더에서 `claude mcp get adt-vscode` 로 등록이 있는지 "
                 "확인하고, 있으면 `claude mcp remove adt-vscode --scope local` 로 지운 뒤 다시 실행하세요.")


def shared_note(root: Path, key: Path) -> str:
    """worktree 라 등록을 본 저장소와 함께 쓰면 그 안내(#1138). 아니면 빈 글자."""
    if av._norm(str(key)) == av._norm(str(root)):
        return ""
    return f"이 등록은 본 저장소({key})와 그 worktree 들이 함께 써요"


def ensure_registration(root: Path, token: str, url: str, steps: list) -> Path:
    """등록을 맞추고 등록 키 폴더를 돌려준다. worktree 면 Claude Code 가 본 저장소 키로 남긴다(#1138)."""
    readable, entry, key = av.find_registration(root)
    if readable and entry and av.bearer_of(entry) == token and entry.get("url") == url:
        steps.append("adt-vscode 등록: 이미 같은 토큰으로 등록돼 있어 그대로 뒀어요")
        return key
    if entry or not readable:
        rc, out = run_claude(["mcp", "remove", av.SERVER_NAME, "--scope", "local"], root, (token,))
        if rc != 0 and entry:
            raise Stop("cannot", f"예전 adt-vscode 등록을 지우지 못했어요: {out}")
    rc, out = run_claude(["mcp", "add", "--scope", "local", "--transport", "http", av.SERVER_NAME, url,
                          "--header", f"Authorization: Bearer {token}"], root, (token,))
    if rc != 0:
        if "already exists" in out.lower():
            # 등록은 있는데 어느 키인지 우리가 못 찾았다 — 원문 대신 확인할 방법을 알린다(검사 불능)
            raise Stop("cannot", WHERE_UNKNOWN, steps)
        raise Stop("cannot", f"claude mcp add 가 실패했어요: {out}")
    readable, entry, key = av.find_registration(root)
    if readable and (entry is None or av.bearer_of(entry) != token):
        raise Stop("cannot", "claude mcp add 는 끝났는데 " + WHERE_UNKNOWN, steps)
    note = shared_note(root, key)
    steps.append("adt-vscode 를 이 폴더(local 범위)에 등록했어요" + (f". {note}" if note else ""))
    return key


# 확장을 설치·설정한 직후에는 VS Code 화면에 로그온돼 보여도 MCP 가 PROJECT_NOT_LOGGED_ON 을 돌려준다. VS Code 를 완전히 껐다
# 켜고 다시 로그온하니 풀렸다(2026-12-14 Windows 실측, #1139).
NEW_EXTENSION = ("ABAP 확장을 막 설치했다면 VS Code 를 완전히 껐다 켠 뒤 다시 로그온하세요(화면에는 로그온돼 보여도 SAP 도구는 "
                 "로그온 안 됨으로 실패할 수 있어요).")
FIRST_TIME = ("처음이면 VS Code 명령 팔레트(Ctrl+Shift+P, Mac 은 Cmd+Shift+P)에서 「ABAP: New Destination...」 으로 "
              "destination 을 먼저 만든 뒤 「ABAP: Log On to Destination」 으로 로그온하세요. " + NEW_EXTENSION)
# VS Code 를 다시 켜면 열려 있던 세션의 adt-vscode 연결이 끊긴다(ECONNREFUSED, 2026-12-14 Windows 실측, #1139).
RECONNECT = ("VS Code 를 다시 켰으면 열려 있던 Claude Code 세션의 adt-vscode 연결이 끊겨요. 터미널은 /mcp 에서 adt-vscode 를 "
             "Reconnect 하고, 웹 콘솔 세션은 「다시 연결하기」 를 누르세요.")


def check_logon(url: str, token: str | None, result: av.Probe, expected: str | None) -> dict:
    """목록에 있는 쓰기 허용 destination 에 지금 로그온돼 있는지 실제로 묻는다(#1112). destination → on | off | unknown.
    목록(`abap_destination_list`)은 VS Code 로그온이 끊긴 뒤에도 destination 을 그대로 돌려준다(080 실측)."""
    if result.state != "ok" or not result.destinations:
        return {}
    want = [d.strip().upper() for d in (expected or "").split(",") if d.strip()]
    picked = [d for d in result.destinations
              if not want or any(d.upper() == w or d.upper().startswith(w + "_") for w in want)][:2]
    return {d: av.logon_state(url, token, d, connect_timeout=1.0, timeout=5.0) for d in picked}


def describe_probe(result: av.Probe, expected: str, logon: dict | None = None) -> tuple[str, str]:
    """(status, 사용자에게 할 말). logon 은 check_logon 의 결과(없으면 목록만으로 판정)."""
    want = [d.strip() for d in expected.split(",") if d.strip()]
    if result.state == "not_listening":
        return "action", "VS Code 가 꺼져 있거나 ADT MCP 서버가 아직 안 떴어요. VS Code 를 켜고 「ABAP: Log On to Destination」 으로 " \
                         f"{expected} 에 로그온하세요. " + FIRST_TIME
    if result.state == "unauthorized":
        return "cannot", "VS Code ADT MCP 가 토큰을 거절했어요. /harness:adt-connect 를 다시 실행하세요."
    if result.state == "error":
        return "action", f"VS Code ADT MCP 연결을 확인하지 못했어요({result.detail}). VS Code 가 켜져 있고 로그온했는지 확인하세요."
    upper = [d.upper() for d in result.destinations]
    ok = [w for w in want if any(d == w.upper() or d.startswith(w.upper() + "_") for d in upper)]
    if not result.destinations:
        return "action", (f"VS Code 에서 「ABAP: Log On to Destination」 으로 {expected} 에 로그온하세요. 지금 로그온된 곳이 없어요. "
                          + FIRST_TIME)
    if not ok:
        return "action", (f"VS Code 에 로그온된 곳({', '.join(result.destinations)})에 {expected} 가 없어요. "
                          f"「ABAP: Log On to Destination」 으로 {expected} 에 로그온하세요.")
    off = [d for d, s in (logon or {}).items() if s == "off"]
    denied = [d for d, s in (logon or {}).items() if s == "denied"]
    unknown = [d for d, s in (logon or {}).items() if s not in ("on", "off", "denied")]
    if denied:
        return "action", (f"VS Code ADT MCP 가 {', '.join(denied)} 를 쓰지 못하게 막고 있어요(허용 destination 밖). "
                          "/harness:adt-connect 를 다시 실행하세요.")
    if off:
        return "action", (f"VS Code 로그온이 끊겼어요({', '.join(off)}). 「ABAP: Log On to Destination」 으로 다시 로그온하세요. "
                          + NEW_EXTENSION)
    if unknown:
        return "action", (f"VS Code ADT MCP 에 {', '.join(unknown)} 가 보이지만 로그온 상태는 확인하지 못했어요. "
                          "SAP 도구가 'logged off' 로 실패하면 「ABAP: Log On to Destination」 으로 다시 로그온하세요.")
    return "ok", f"연결됐어요. 로그온된 destination: {', '.join(result.destinations)}"


# --- 명령 -----------------------------------------------------------------------

def connect(root_arg: str | None, wait: float, install: bool = False) -> tuple[str, str, list]:
    steps: list[str] = []
    root = project_root(root_arg)
    values, expected = wanted_settings(root)
    mcp_json = root / ".mcp.json"
    if mcp_json.is_file() and f'"{av.SERVER_NAME}"' in mcp_json.read_text(encoding="utf-8", errors="replace"):
        raise Stop("refused", ".mcp.json 에 adt-vscode 가 있어요. 토큰이 저장소에 들어가지 않게 .mcp.json 에서 그 항목을 빼고 "
                              "다시 실행하세요.")
    new_extension = ensure_prerequisites(steps, install)  # 무엇을 바꾸기 전에 VS Code·ABAP 확장부터(#1105)
    settings = av.vscode_settings_path()
    try:
        current = av.read_jsonc(settings)
    except av.JsoncError as exc:
        raise Stop("cannot", f"VS Code 설정 파일을 안전하게 읽지 못해 고치지 않았어요({exc}). " + _hand_settings(values),
                   steps) from exc
    try:
        original_text = settings.read_bytes().decode("utf-8-sig")
    except (OSError, UnicodeDecodeError):
        original_text = ""

    directory = state_dir()
    backup = load_backup(directory)
    if backup is None:
        keys = {}
        for k in av.MANAGED_KEYS:
            keys[k] = {"exists": k in current, "value": current.get(k)}
            raw = av.raw_value(original_text, k) if k in current else None
            if raw is not None:
                keys[k]["raw"] = raw  # 원래 글자(들여쓰기·안쪽 주석 포함). 토큰 키는 다루지 않아 들어가지 않는다
        backup = {"settings": str(settings), "keys": keys, "projects": []}
        save_backup(directory, backup)
        steps.append(f"원래 VS Code 값을 백업했어요({directory / BACKUP_NAME})")
    elif av._norm(backup.get("settings", "")) != av._norm(str(settings)):
        raise Stop("cannot", f"백업({directory / BACKUP_NAME})이 다른 VS Code 설정 파일의 것이에요. 먼저 그 연결을 되돌리세요.",
                   steps)

    old_token = current.get(av.TOKEN_KEY) if isinstance(current.get(av.TOKEN_KEY), str) else None
    changes = {k: v for k, v in values.items() if current.get(k) != v}
    was_enabled = current.get(av.ENABLED_KEY) is True
    if changes:
        try:
            av.write_settings(settings, changes)
        except (av.JsoncError, OSError) as exc:
            raise Stop("cannot", f"VS Code 설정을 안전하게 고치지 못해 그대로 뒀어요({exc}). " + _hand_settings(values),
                       steps) from exc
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
        return "action", ("VS Code 가 아직 ADT MCP 토큰을 쓰지 않았어요. VS Code 를 켜 두고 /harness:adt-connect 를 다시 "
                          "실행하세요. " + FIRST_TIME), steps

    key = ensure_registration(root, token, url, steps)
    # 백업의 projects 는 등록 키(worktree 면 본 저장소)로 남긴다 — 같은 등록을 두 번 세지 않게(#1138)
    projects = [p for p in backup.get("projects", []) if av._norm(p) not in (av._norm(str(root)), av._norm(str(key)))]
    backup["projects"] = projects + [str(key)]
    save_backup(directory, backup)

    result = av.probe(url, token, connect_timeout=1.0, timeout=5.0)
    if result.state == "unauthorized":
        new_token = _read_token(settings)
        if new_token and new_token != token:
            key = ensure_registration(root, new_token, url, steps)
            result = av.probe(url, new_token, connect_timeout=1.0, timeout=5.0)
            token = new_token
    status, message = describe_probe(result, expected, check_logon(url, token, result, expected))
    if changes and status == "ok":
        message += ". 설정을 바꿔 ADT MCP 서버가 다시 떴다면 VS Code 에서 다시 로그온해야 할 수 있어요"
    if new_extension and NEW_EXTENSION not in message:
        message += ". " + NEW_EXTENSION.rstrip(".")
    message += ". Claude Code 를 새로 열거나 /mcp 에서 adt-vscode 를 다시 연결하면 도구가 보여요(웹 콘솔 세션은 「다시 연결하기」). " + RECONNECT
    return status, message, steps


def undo(root_arg: str | None) -> tuple[str, str, list]:
    steps: list[str] = []
    root = project_root(root_arg)
    readable, entry, key = av.find_registration(root)
    if entry or not readable:
        rc, out = run_claude(["mcp", "remove", av.SERVER_NAME, "--scope", "local"], root, (av.bearer_of(entry),))
        readable, entry, _ = av.find_registration(root)
        if entry is not None:
            raise Stop("cannot", f"adt-vscode 등록을 지우지 못했어요: {out}")
        shared = av._norm(str(key)) != av._norm(str(root))
        steps.append(("adt-vscode 등록을 지웠어요" + (f". 본 저장소({key})와 그 worktree 들이 함께 쓰던 등록이라 그쪽 연결도 "
                                                      "함께 끊겼어요" if shared else ""))
                     if rc == 0 else "지울 adt-vscode 등록이 없었어요")
    else:
        steps.append("지울 adt-vscode 등록이 없었어요")

    directory = state_dir()
    backup = load_backup(directory)
    if backup is None:
        return "ok", "되돌릴 VS Code 설정 백업이 없어요(이 PC 에서 연결한 적이 없거나 이미 되돌렸어요).", steps
    mine = {av._norm(str(root)), av._norm(str(key))}
    others = [p for p in backup.get("projects", []) if av._norm(p) not in mine]
    if others:
        backup["projects"] = others
        save_backup(directory, backup)
        return "ok", ("이 폴더의 연결은 끊었어요. 다른 저장소(" + ", ".join(others) + ")도 VS Code ADT MCP 를 쓰고 있어 "
                      "VS Code 설정은 그대로 뒀어요. 그 저장소에서도 되돌리면 설정이 원래대로 돌아가요."), steps
    keys = backup.get("keys") or {}
    changes = {k: _restore_value(v) for k, v in keys.items() if k in av.MANAGED_KEYS and isinstance(v, dict)}
    settings = Path(backup.get("settings") or av.vscode_settings_path())
    try:
        current = av.read_jsonc(settings)
        try:
            current_text = settings.read_bytes().decode("utf-8-sig")
        except FileNotFoundError:
            current_text = ""
        changes = {k: v for k, v in changes.items() if not _already(k, v, current, current_text)}
        if changes:
            av.write_settings(settings, changes)
    except (av.JsoncError, OSError) as exc:
        hand = "; ".join(f'"{k}": ' + ("(지우기)" if v is av.REMOVE else json.dumps(v, ensure_ascii=False))
                         for k, v in changes.items())
        raise Stop("cannot", f"VS Code 설정을 안전하게 되돌리지 못했어요({exc}). 직접 되돌려 주세요: {hand}") from exc
    (directory / BACKUP_NAME).unlink(missing_ok=True)
    steps.append("VS Code 설정을 연결 전 값으로 되돌렸어요" if changes else "VS Code 설정은 이미 연결 전 값이었어요")
    return "ok", "VS Code ADT MCP 연결을 되돌렸어요. Claude Code 를 새로 열면 adt-vscode 도구가 사라져요.", steps


def _restore_value(entry: dict):
    """백업 항목 → edit_jsonc 값. 원래 글자(raw)가 있고 그 뜻이 백업 값과 같으면 글자째 되돌린다."""
    if not entry.get("exists"):
        return av.REMOVE
    raw = entry.get("raw")
    if isinstance(raw, str):
        try:
            if av.parse_raw(raw) == entry.get("value"):
                return av.Raw(raw)
        except av.JsoncError:
            pass
    return entry.get("value")


def _already(key: str, value, current: dict, current_text: str) -> bool:
    if value is av.REMOVE:
        return key not in current
    if isinstance(value, av.Raw):
        return av.raw_value(current_text, key) == str(value)
    return current.get(key) == value


def status(root_arg: str | None) -> tuple[str, str, list]:
    steps: list[str] = []
    root = project_root(root_arg)
    readable, entry, _key = av.find_registration(root)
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
    url, token = entry.get("url") or av.DEFAULT_URL, av.bearer_of(entry)
    result = av.probe(url, token, connect_timeout=1.0, timeout=5.0)
    if setting_problem is None:
        st, message = describe_probe(result, expected, check_logon(url, token, result, expected))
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
    parser.add_argument("--install-vscode", action="store_true",
                        help="VS Code 가 없으면 설치한다(사용자가 설치해도 된다고 한 뒤에만)")
    args = parser.parse_args(argv)
    next_step = None
    try:
        if args.command == "connect":
            st, message, steps = connect(args.root, args.wait, args.install_vscode)
        elif args.command == "undo":
            st, message, steps = undo(args.root)
        else:
            st, message, steps = status(args.root)
    except Stop as stop:
        st, message, steps, next_step = stop.status, stop.message, stop.steps, stop.next_step
    payload = {"status": st, "message": message, "steps": steps}
    if next_step:
        payload["next"] = next_step
    out = av.mask(json.dumps(payload, ensure_ascii=False))
    print(out)
    return {"ok": 0, "action": 1}.get(st, 2)


if __name__ == "__main__":
    raise SystemExit(main())
