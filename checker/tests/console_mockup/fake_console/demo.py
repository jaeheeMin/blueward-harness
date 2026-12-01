"""데모 콘솔(R21): 가짜 데이터가 찬 웹 콘솔을 사람이 열어 보는 진입점.

  uv run --no-project python -m checker.tests.console_mockup.fake_console.demo [--port 4881] [--no-open]

실제 콘솔(4873)과 다른 포트(기본 4881)로, 임시 상태 폴더(CLAUDE_PLUGIN_DATA)로 띄우고 브라우저 주소를 출력한다.
Ctrl-C 로 끈다. 실제 상태 폴더 ~/.claude/harness-console 은 읽지도 쓰지도 않는다(시작할 때 확인한다).

시험은 start_demo(port, state_dir) 를 부르면 같은 데이터를 얻는다 — (url, stop) 을 돌려준다.
데이터 만들기는 서버와 같은 serve.py 를 띄운 뒤 별도 프로세스(--build-only)에서 lib·screens 로 한다.
lib 는 포트·상태 폴더를 import 시점에 환경변수에서 읽으므로, 부르는 프로세스의 값을 바꾸지 않으려고 나눴다.
"""
from __future__ import annotations

import argparse
import http.client
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
import webbrowser
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
DEFAULT_PORT = 4881
PROTECTED_PORTS = (4873, 4874)  # 사용자의 실제 콘솔·시험 콘솔 포트
SLUG = "example/public-cloud"
SERVE_TIMEOUT = 30.0
BUILD_TIMEOUT = 300.0


class DemoError(RuntimeError):
    """데모 콘솔을 띄우거나 데이터를 만들지 못했다. 통과로 뭉개지 않고 그대로 알린다."""


def api_call(port: int, method: str, path: str, body=None, cookie: str | None = None, timeout: float = 15.0):
    """(상태, JSON, 응답). 연결하지 못하면 OSError 를 그대로 올린다."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        headers = {"Host": f"127.0.0.1:{port}"}
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if cookie:
            headers["Cookie"] = f"harness_console={cookie}"
        conn.request(method, path, body=data, headers=headers)
        resp = conn.getresponse()
        raw = resp.read()
        text = raw.decode("utf-8", "replace")
        try:
            parsed = json.loads(text) if text else None
        except ValueError:
            parsed = text
        return resp.status, parsed, resp
    finally:
        conn.close()


def _health(port: int) -> bool:
    try:
        status, data, _ = api_call(port, "GET", "/api/health", timeout=2)
    except OSError:
        return False
    return status == 200 and isinstance(data, dict) and data.get("app") == "harness-console"


def _tail(path: Path, size: int = 1200) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[-size:].strip()
    except OSError:
        return ""


def start_demo(port: int = DEFAULT_PORT, state_dir: str | Path | None = None, *, open_browser: bool = False):
    """데모 콘솔을 띄우고 (브라우저 주소, 끄는 함수) 를 돌려준다. state_dir 를 주면 그 안에 만들고 지우지 않는다."""
    port = int(port)
    if not 0 < port < 65536:
        raise DemoError(f"포트 번호가 올바르지 않아요: {port}")
    if port in PROTECTED_PORTS:
        raise DemoError(f"포트 {port} 는 실제 콘솔이 쓰는 포트예요. --port 로 다른 포트를 주세요(기본 {DEFAULT_PORT}).")
    real_state = (Path.home() / ".claude" / "harness-console").resolve()
    made = state_dir is None
    root = Path(state_dir) if state_dir is not None else Path(tempfile.mkdtemp(prefix="harness-console-demo-"))
    root = root.expanduser().resolve()
    data_dir, run_dir = root / "state", root / "run"
    # 실제 콘솔 상태 폴더는 이 도구가 읽거나 쓰면 안 된다(넘겨받은 경로가 그 안을 가리켜도 포함).
    assert data_dir != real_state and real_state not in data_dir.parents, f"실제 콘솔 상태 폴더를 쓰려 했어요: {data_dir}"
    assert run_dir != real_state and real_state not in run_dir.parents, f"실제 콘솔 상태 폴더를 쓰려 했어요: {run_dir}"
    data_dir.mkdir(parents=True, exist_ok=True)
    run_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "first-run.json").write_text("{}", encoding="utf-8")  # 첫 실행 환영 화면 대신 오늘 화면이 뜨게
    if _health(port):
        raise DemoError(f"포트 {port} 에 이미 콘솔이 떠 있어요. 그 콘솔을 끄거나 --port 로 다른 포트를 주세요.")
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            if sys.platform != "win32":  # server.py 의 allow_reuse_address 와 같이, 막 끈 서버의 TIME_WAIT 은 받아 준다
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1", port))
    except OSError as e:
        raise DemoError(f"포트 {port} 를 쓸 수 없어요: {e}") from e

    env = dict(os.environ, HARNESS_CONSOLE_PORT=str(port), CONSOLE_CHECK_PORT=str(port), CLAUDE_PLUGIN_DATA=str(data_dir),
               CONSOLE_CHECK_RUN=str(run_dir), CONSOLE_CHECK_REPO=str(REPO), PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    env.pop("HARNESS_NO_SCAFFOLD_HINT", None)
    log_path = run_dir / "serve.log"
    log = open(log_path, "wb")
    # 터미널의 Ctrl-C(프로세스 묶음 신호)를 serve.py 도 같이 받게 새 세션으로 떼지 않는다 — 뜬 채 남는 서버를 막는다.
    detach = {"creationflags": 0x08000000 | 0x00000200} if sys.platform == "win32" else {}
    proc = subprocess.Popen([sys.executable, "-B", str(HERE / "serve.py")], cwd=str(REPO), env=env, stdin=subprocess.DEVNULL,
                            stdout=log, stderr=subprocess.STDOUT, close_fds=True, **detach)

    stopped = {"done": False}

    def stop() -> None:
        if stopped["done"]:
            return
        stopped["done"] = True
        try:
            api_call(port, "POST", "/api/shutdown", {}, timeout=5)
        except OSError:
            pass
        for _ in range(50):
            if proc.poll() is not None:
                break
            time.sleep(0.1)
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(5)
        log.close()
        if made:
            shutil.rmtree(root, ignore_errors=True)

    deadline = time.time() + SERVE_TIMEOUT
    while time.time() < deadline:
        if _health(port):
            break
        if proc.poll() is not None:
            break
        time.sleep(0.15)
    if not _health(port):
        stop()
        raise DemoError("데모 서버가 뜨지 않았어요: " + (_tail(log_path) or "이유를 받지 못했어요"))

    built = subprocess.run([sys.executable, "-B", "-m", "checker.tests.console_mockup.fake_console.demo", "--build-only"],
                           cwd=str(REPO), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=BUILD_TIMEOUT)
    if built.returncode != 0:
        detail = (built.stderr or built.stdout).strip()[-1600:]
        stop()
        raise DemoError("데모 데이터를 만들지 못했어요: " + (detail or f"종료 코드 {built.returncode}"))

    url = ""
    for _ in range(50):
        try:
            status, _, _ = api_call(port, "POST", "/api/open", {})
        except OSError:
            status = None
        auth = run_dir / "auth_url.txt"
        if status == 200 and auth.exists():
            url = auth.read_text(encoding="utf-8").strip()
            break
        time.sleep(0.1)
    if not url:
        stop()
        raise DemoError("브라우저 주소를 받지 못했어요.")
    url = url + ("&" if "?" in url else "?") + "theme=post"  # Cozy Office 로 바로 연다(theme.js 가 저장하고 주소에서 지운다)
    if open_browser:
        try:
            webbrowser.open(url)
        except OSError:
            pass
    return url, stop


# ---------------------------------------------------------------- 데모 데이터(--build-only)
SRS = """# SRS(요구사항정의서)

| ID | Title | Status | 다음 단계 |
|---|---|---|---|
| REQ-001 | 구매오더 조회 앱 | In Process | 개발 |
| REQ-002 | 구매오더 변경 이력 | Planned | 개발 |
| REQ-003 | 출고 지시서 인쇄 | In Process | 개발 |
| REQ-004 | 입고 검수 기록 | Done | 개발 |
| REQ-005 | 재고 실사 확인 | New | |
| REQ-006 | 공통 코드 관리 | Planned | 설정 |
"""

LEDGER = """# 진행 원장

| ID | 내용 | Spec | 상태 |
|---|---|---|---|
| DEV-004 | 입고 검수 기록 | - | 완료 |
"""


D2_ANSWER = """지금 다시 확인해 보니 설정은 제대로 들어가 있어요. 다만 새로 생긴 작업장 `post-A`, `post-B` 에는 설정이 빠져 있어서 방금 넣었어요.

- **플러그인 끄기:** 작업장 11곳 모두 들어가 있어요. 원래 8곳에 `post-A`, `post-B` 를 더했어요.
- **git 훅:** `.git/hooks-dev` 를 가리키고 있고, 거기엔 pre-push 만 있어요.

되돌리기 체크리스트 1~6번은 나중에 되돌릴 때 하는 순서라 지금은 안 하는 게 맞아요."""
D2_DELIVER = "커밋되지 않은 변경이 docs/1-purchase-order-spec 브랜치에 남아 있습니다. /harness:deliver 를 실행해 커밋과 동기화와 푸시와 PR 까지 마치십시오."


def _write_xlsx(path: Path, sheet: str, header: list[str], rows: list[list[str]]) -> None:
    """표 하나짜리 최소 xlsx. 데모가 openpyxl 없이도 돌게 표준 라이브러리로 쓴다(콘솔 미리보기가 읽는 최소 구조)."""

    def col(i: int) -> str:
        return chr(65 + i) if i < 26 else "A" + chr(65 + i - 26)

    def row_xml(values: list[str], idx: int) -> str:
        cells = "".join(f'<c r="{col(i)}{idx}" t="inlineStr"><is><t>{escape(str(v))}</t></is></c>' for i, v in enumerate(values))
        return f'<row r="{idx}">{cells}</row>'

    sheet_xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                 '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                 + "".join(row_xml(r, i + 1) for i, r in enumerate([header] + rows)) + "</sheetData></worksheet>")
    workbook = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                f'<sheets><sheet name="{escape(sheet)}" sheetId="1" r:id="rId1"/></sheets></workbook>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="xl/workbook.xml"/></Relationships>')
    types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             '<Default Extension="xml" ContentType="application/xml"/>'
             '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
             '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
             "</Types>")
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)


def _wait(api, path: str, ok, what: str, timeout: float = 60.0):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        status, data = api.get(path)
        last = data
        if status == 200 and ok(data):
            return data
        time.sleep(0.4)
    raise DemoError(f"{what} 준비를 확인하지 못했어요: {path} -> {json.dumps(last, ensure_ascii=False)[:400]}")


def build() -> None:
    """서버가 떠 있는 상태에서 데모 데이터를 만든다(별도 프로세스). 서버와 같은 포트·상태 폴더를 환경변수로 받는다."""
    from .lib import LOGIN, RUN, STATE, WORK, Api, git, hook_flow_session, make_project, pr, set_gh, transcript, wait_for, write
    from .screens import _list_issues

    api = Api().login()

    # 요구사항이 있는 저장소: origin 은 로컬 bare(서버의 git fetch 가 진짜로 읽는다), github 원격은 PR·이슈를 읽는 근거다.
    root = make_project("public-cloud", "fix/3-outbound-print")
    bare = WORK / "_origin_public-cloud.git"
    git(root, "remote", "set-url", "origin", str(bare).replace("\\", "/"))
    git(root, "remote", "add", "github", f"https://github.com/{SLUG}.git")
    git(root, "checkout", "-q", "main")
    write(root / "docs" / "ssot" / "SRS.md", SRS)
    write(root / "audit" / "ledger" / "DEV-004.md", LEDGER)
    write(root / "docs" / "spec" / "DEV-002-purchase-history.md", "# DEV-002 구매오더 변경 이력 Spec\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "demo: 요구사항 판")
    git(root, "push", "-q", "origin", "main")
    git(root, "checkout", "-q", "fix/3-outbound-print")
    # Spec 을 쓰는 세션들의 작업 폴더(같은 저장소 worktree 라 파이프라인에서 한 판으로 묶인다).
    spec_wt = WORK / "public-cloud-spec"
    git(root, "worktree", "add", "-q", "-b", "docs/1-purchase-order-spec", str(spec_wt), "main")

    other = make_project("purchase-manual", "docs/7-manual")
    git(other, "remote", "set-url", "origin", str(WORK / "_origin_purchase-manual.git").replace("\\", "/"))
    git(other, "remote", "add", "github", "https://github.com/example/purchase-manual.git")

    # trouble 은 저장소마다 origin 이 같은 worktree 들을 하나로 묶어 그중 한 폴더 이름으로 gh 를 부른다 — 두 이름 다 알려 준다.
    (RUN / "trouble_state.json").write_text(json.dumps({
        "repos": {root.name: {"slug": SLUG}, spec_wt.name: {"slug": SLUG},
                  other.name: {"error": "To get started with GitHub CLI, please run: gh auth login"}},
        "issues": {SLUG: _list_issues()}, "labels": ["type:trouble"]}, ensure_ascii=False), encoding="utf-8")
    set_gh([
        pr(812, "fix/3-outbound-print", "OPEN", "[DEV-003] 출고 지시서 인쇄", LOGIN, ["src/zcl_outbound.clas.abap"], "fail"),
        pr(813, "dev/2-purchase-history", "OPEN", "[DEV-002] 구매오더 변경 이력", LOGIN, ["docs/spec/DEV-002-purchase-history.md"], "pending"),
        pr(814, "docs/6-common-code", "OPEN", "[DEV-006] 공통 코드 관리", LOGIN, ["docs/spec/DEV-006-common-code.md"], "pass"),
    ])

    api.post("/api/folders/last", {"path": str(other)})
    api.post("/api/folders/last", {"path": str(root)})

    _write_xlsx(root / "BW_Backlog List_v0.1.xlsx", "Backlog", ["ID", "Title", "Status", "다음 단계"],
                [["REQ-001", "구매오더 조회 앱", "Open", "개발"], ["REQ-002", "구매오더 변경 이력", "Open", "설정"]])
    write(spec_wt / "docs" / "spec" / "DEV-001-purchase-order.md", "# DEV-001 구매오더 조회 앱 Spec(초안)\n")

    # 세션 다섯: 컨텍스트 31% · 85% · 93% · 토큰 수만 · 모름.
    hook_flow_session(api, "d1", root, "출고 지시서 인쇄", "srs", "srs", "docs/ssot/SRS.md",
                      "출고 지시서 인쇄를 올렸어요. 검사가 실패했어요.", tokens=310_000,
                      extra_files=["BW_Backlog List_v0.1.xlsx"])
    hook_flow_session(api, "d2", spec_wt, "구매오더 매뉴얼", "srs", "srs", None, "작업 중", tokens=850_000, stop=False)
    hook_flow_session(api, "d3", spec_wt, "CTS 관리대장 11월", "srs", "srs", None, "작업 중", tokens=930_000, stop=False)
    hook_flow_session(api, "d4", spec_wt, "DEV-001 구매오더 조회 앱 Spec", "spec", "spec", "docs/spec/DEV-001-purchase-order.md",
                      "Spec 초안을 썼어요.", tokens=120_000, stop=False)
    api.event("d4", str(spec_wt), "SessionStart", model="claude-haiku-4-5", transcript_path=transcript("d4", 120_000, model="claude-haiku-4-5"))
    hook_flow_session(api, "d5", spec_wt, "입고 검수 기록", "srs", "srs", None, "작업 중", tokens=90_000, stop=False)
    (STATE / "transcript-d5.jsonl").unlink(missing_ok=True)

    # 확인 못 함(?)과 막힘(✕) 카드. 일하는 중인 세션은 막힘으로 세지 않으므로(stop 뒤 쉬는 세션만), 먼저 턴을 끝낸다.
    # d2 대화(12-01 가독성 C-CHAT-1~4): 목록 · 인라인 코드가 든 AI 답, 하네스 안내(마무리 훅), 같은 분에 이어진 AI 칸
    api.stop("d2", str(spec_wt), D2_ANSWER)
    api.hook("blocked", {"session_id": "d2", "cwd": str(spec_wt), "hook": "stop-deliver", "reason": D2_DELIVER})
    api.stop("d2", str(spec_wt), "구매오더 매뉴얼을 정리하던 중이에요.")
    api.stop("d3", str(spec_wt), "CTS 관리대장을 만들던 중이에요.")
    api.hook("blocked", {"session_id": "d2", "cwd": str(spec_wt), "hook": "pre_write_guard", "tool_name": "Write",
                         "reason": "저장 안 됨 — 양식에 없는 칸이 있어. Spec 화면 표에 '비고2' 칸이 들어갔는데 고객 양식에는 없어.\n다음: '비고2' 내용을 '비고' 칸으로 옮기면 돼."})
    api.hook("blocked", {"session_id": "d3", "cwd": str(spec_wt), "hook": "pre_write_guard", "tool_name": "Write",
                         "reason": "AI 리뷰를 확인하지 못했어. 검토 도구에 접속하지 못했어(인증 오류).\n다음: 검사를 다시 돌려 봐."})

    # 화면이 처음 그릴 때 "불러오는 중" 이 아니라 데이터를 그리도록 서버 기억을 데운다.
    _wait(api, "/api/folders/recent", lambda d: isinstance(d, list) and len(d) >= 2 and not any(x.get("checking") for x in d), "최근 폴더")
    _wait(api, "/api/start-checks", lambda d: isinstance(d, dict) and not d.get("loading") and d.get("checks"), "시작 점검")
    _wait(api, "/api/pipeline?cwd=" + urllib.parse.quote(str(root)),
          lambda d: isinstance(d, dict) and not d.get("loading") and d.get("state") == "yes" and d.get("items"), "요구사항 파이프라인")
    _wait(api, "/api/trouble", lambda d: isinstance(d, dict) and not d.get("loading") and len(d.get("projects") or []) >= 2, "팀 기록")
    _wait(api, "/api/my-prs?cwd=" + urllib.parse.quote(str(root)), lambda d: isinstance(d, dict) and not d.get("loading"), "내 PR")
    wait_for(lambda: (lambda d: d if d and not d.get("unknown") and any(f["path"].endswith(".xlsx") for f in d.get("files") or []) else None)(
        api.get(f"/api/sessions/d1/files?cache=1")[1]), 30)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            pass
    parser = argparse.ArgumentParser(prog="python -m checker.tests.console_mockup.fake_console.demo",
                                     description="가짜 데이터가 찬 웹 콘솔을 띄운다(실제 콘솔 4873 과 다른 포트, 임시 상태 폴더).")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"포트(기본 {DEFAULT_PORT})")
    parser.add_argument("--no-open", action="store_true", help="브라우저를 열지 않고 주소만 출력한다")
    parser.add_argument("--state-dir", default=None, help="상태 폴더(기본: 임시 폴더, 끝나면 지움)")
    parser.add_argument("--build-only", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.build_only:
        build()
        return 0
    try:
        url, stop = start_demo(args.port, args.state_dir, open_browser=not args.no_open)
    except DemoError as e:
        print(f"데모 콘솔을 띄우지 못했어요: {e}", file=sys.stderr)
        return 2
    print(f"데모 콘솔: {url}", flush=True)  # 파일로 넘겨 받아 주소를 읽는 스크립트도 바로 보게
    print("Cozy Office 테마가 아니면 설정(/settings)에서 한 번 골라 주세요 — 이 포트에 기억돼요.", flush=True)
    print("Ctrl-C 로 끕니다.", flush=True)

    def _terminated(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _terminated)  # 창을 닫거나 kill 해도 서버를 남기지 않는다
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        print("\n데모 콘솔을 끄는 중이에요…")
    finally:
        stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
