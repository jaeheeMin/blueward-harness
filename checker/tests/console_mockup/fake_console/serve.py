"""시험 콘솔 launcher. 저장소의 console 코드를 읽기만 하고, App 에 gh·claude 흉내를 끼워 넣어 띄운다.
- run: git 은 진짜로, gh 는 gh_state.json 을 읽어 흉내 낸다.
- claude_cmd: fake_claude_dispatch.py (분석은 analysis.json, 세션은 checker/tests/fake_claude.py)
- browser_open: 로그인 주소를 auth_url.txt 에 적는다(브라우저를 띄우지 않는다).
환경변수 HARNESS_CONSOLE_PORT·CLAUDE_PLUGIN_DATA·CONSOLE_CHECK_RUN·CONSOLE_CHECK_REPO 를 lib.start_server 가 넣어 준다."""
import json
import os
import signal
import sys
import threading
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
RUN = Path(os.environ["CONSOLE_CHECK_RUN"])
CONSOLE = Path(os.environ["CONSOLE_CHECK_REPO"]) / "plugins/harness/console"
sys.path.insert(0, str(CONSOLE))

import gitstate  # noqa: E402
import server  # noqa: E402


# 데모 주소의 ?theme=post 를 일회용 /auth 리다이렉트 뒤에도 남긴다(theme.js 가 읽어 저장하고 주소에서 지운다).
_ORIG_AUTH = server.Handler.auth
AUTH_THEMES = ("post", "sauce")


def _auth_with_theme(self, query):
    theme = (query.get("theme") or [""])[0]
    if theme not in AUTH_THEMES:
        return _ORIG_AUTH(self, query)
    orig_send = self.send

    def send(status, body=b"", ctype="application/json; charset=utf-8", headers=None):
        if status == 302 and headers and headers.get("Location") == "/":
            headers = dict(headers, Location="/?theme=" + theme)
        return orig_send(status, body, ctype, headers)

    self.send = send
    try:
        return _ORIG_AUTH(self, query)
    finally:
        self.send = orig_send


server.Handler.auth = _auth_with_theme
PORT = int(os.environ["HARNESS_CONSOLE_PORT"])
STATE = Path(os.environ["CLAUDE_PLUGIN_DATA"])


def gh_state() -> dict:
    try:
        return json.loads((RUN / "gh_state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"login": "jaeheemin", "prs": []}


def opt(a, name):
    return a[a.index(name) + 1] if name in a and a.index(name) + 1 < len(a) else None


def fake_trouble_gh(a, cwd):
    """문제·해결 기록(trouble.py)이 부르는 gh 읽기 명령. trouble_state.json 이 없으면 None(기존 흉내가 처리).
    repos 는 폴더 이름 -> {slug} 또는 {error}(gh 가 실패한 저장소), issues 는 slug -> 이슈 목록(본문·댓글 포함), labels 는 라벨 이름 목록."""
    try:
        ts = json.loads((RUN / "trouble_state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if a[:2] == ["repo", "view"] and "--json" in a:
        repo = ts["repos"].get(Path(cwd).name)
        if repo is None:
            return 1, "none of the git remotes configured for this repository"
        return (1, repo["error"]) if "error" in repo else (0, json.dumps({"nameWithOwner": repo["slug"]}))
    slug = opt(a, "-R")
    if a[:2] == ["issue", "list"]:
        return 0, json.dumps(ts["issues"].get(slug, []), ensure_ascii=False)
    if a[:2] == ["issue", "view"]:
        hit = next((i for i in ts["issues"].get(slug, []) if str(i["number"]) == a[2]), None)
        return (0, json.dumps(dict(hit, labels=[{"name": "type:trouble"}]), ensure_ascii=False)) if hit else (1, "could not resolve to an issue")
    if a[:2] == ["label", "list"]:
        return 0, json.dumps([{"name": n} for n in ts.get("labels", [])])
    # 쓰기(새 기록·이력 댓글·해결 방법 고치기): trouble_state.json 에 그대로 적어 다음 읽기에 보이게 한다
    items = ts["issues"].setdefault(slug, [])
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    if a[:2] == ["issue", "create"]:
        n = max([i["number"] for i in items] + [0]) + 1
        items.insert(0, {"number": n, "title": opt(a, "--title"), "state": "OPEN", "author": {"login": gh_state().get("login", "jaeheemin")},
                         "body": opt(a, "--body") or "", "createdAt": now, "url": f"https://github.com/{slug}/issues/{n}", "comments": []})
        out = (0, f"https://github.com/{slug}/issues/{n}")
    elif a[:2] in (["issue", "comment"], ["issue", "edit"]):
        hit = next((i for i in items if str(i["number"]) == a[2]), None)
        if hit is None:
            return 1, "could not resolve to an issue"
        if a[1] == "comment":
            hit["comments"].append({"id": f"c{hit['number']}-{len(hit['comments'])}", "author": {"login": gh_state().get("login", "jaeheemin")}, "createdAt": now, "body": opt(a, "--body")})
        else:
            hit["body"] = opt(a, "--body")
        out = (0, hit["url"])
    else:
        return None
    (RUN / "trouble_state.json").write_text(json.dumps(ts, ensure_ascii=False), encoding="utf-8")
    return out


def fake_gh(args, cwd):
    st, a = gh_state(), args[1:]
    if a[:2] == ["api", "user"]:
        return 0, st["login"] + "\n"
    tb = fake_trouble_gh(a, cwd)
    if tb is not None:
        return tb
    if a[:2] == ["repo", "view"]:
        return 0, "ADMIN\n"
    if a[:2] == ["api", "repos/{owner}/{repo}"] and ".permissions.admin" in a:
        return 0, "true\n"  # 시안 G-03 은 관리자 화면([만들기]·[나중에])이다(#1010)
    prs = st["prs"]
    if a[:2] == ["pr", "view"]:
        hit = next((p for p in prs if str(p["number"]) == a[2]), None)
        return (0, json.dumps(hit)) if hit else (1, "no pull requests found")
    if a[:2] == ["pr", "list"]:
        head, state = opt(a, "--head"), opt(a, "--state") or "open"
        out = [p for p in prs if (head is None or p["headRefName"] == head) and (state == "all" or p["state"].lower() == state)]
        return 0, json.dumps(out, ensure_ascii=False)
    return 1, "fake gh: 지원하지 않는 명령"


def fake_run(args, cwd):
    if args and args[0] == "gh":
        return fake_gh(args, cwd)
    return gitstate.run_command(args, cwd, 25.0)


def browser_open(url):
    (RUN / "auth_url.txt").write_text(url, encoding="utf-8")
    return True


def main():
    plugin_root = Path(os.environ.get("CLAUDE_PLUGIN_ROOT") or CONSOLE.parent)
    app = server.App(PORT, STATE, plugin_root, browser_open=browser_open,
                     claude_cmd=lambda: [sys.executable, "-B", str(HERE / "fake_claude_dispatch.py")],
                     run=fake_run, git_inspect=lambda cwd: gitstate.inspect(cwd, run=fake_run))
    app.remote_latest = lambda: app.version  # 원격(ls-remote)을 부르지 않는다: "최신" 으로 본다
    srv = server.make_server(app)
    STATE.mkdir(parents=True, exist_ok=True)
    (RUN / "serve.pid").write_text(f"{os.getpid()}\n{PORT}\n")

    def stop(*_):
        threading.Thread(target=srv.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        srv.serve_forever()
    finally:
        app.shutdown()
        (RUN / "serve.pid").unlink(missing_ok=True)


if __name__ == "__main__":
    main()
