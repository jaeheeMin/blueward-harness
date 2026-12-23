"""`이번 차례` 판단(web-console.md §7). 위에서부터 처음 맞는 것을 고른다."""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from datetime import datetime
from typing import Callable

from platform_compat import hidden_window_kwargs

Runner = Callable[[list[str], str], tuple[int, str]]
GIT_UNAVAILABLE = 127  # run_command 가 실행 불능(없음·시간 초과)에 돌려주는 종료코드


def run_command(args: list[str], cwd: str, timeout: float = 5.0, merge_stderr: bool = False) -> tuple[int, str]:
    """명령을 실행해 (종료코드, stdout) 을 돌려준다. 실행 불능은 (127, ""). merge_stderr 면 오류 글도 stdout 에 합친다(오류 요약용)."""
    try:
        done = subprocess.run(args, cwd=cwd, capture_output=not merge_stderr, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, **({"stdout": subprocess.PIPE, "stderr": subprocess.STDOUT} if merge_stderr else {}),
                              **hidden_window_kwargs())
    except (OSError, subprocess.SubprocessError):
        return 127, ""
    return done.returncode, done.stdout


def _git(run: Runner, cwd: str, *args: str) -> tuple[int, str]:
    return run(["git", "-c", "core.quotepath=false", *args], cwd)  # 한글 파일명을 \\ooo 로 바꾸지 않게


def default_branch(run: Runner, cwd: str) -> str:
    rc, out = _git(run, cwd, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    if rc == 0 and out.strip():
        return out.strip().split("/", 1)[-1]
    for name in ("main", "master"):
        if _git(run, cwd, "rev-parse", "--verify", "--quiet", f"refs/heads/{name}")[0] == 0:
            return name
    return "main"


def branch_files(run: Runner, cwd: str, base: str) -> list[str] | None:
    """작업 브랜치가 기본 브랜치에서 갈라진 뒤(merge-base) 커밋한 파일. 커밋하면 git status 에서 사라지므로 푸시·PR 전에도 무엇을 바꿨는지 알려고 쓴다.
    원격 기본 브랜치가 없으면 로컬 기본 브랜치와 견준다. 둘 다 못 읽으면 None(바꾼 게 없다고 하지 않는다)."""
    for ref in (f"origin/{base}", base):
        rc, out = _git(run, cwd, "diff", "--name-only", f"{ref}...HEAD", "--")
        if rc == 0:
            return [line.strip() for line in out.splitlines() if line.strip()]
        if rc == GIT_UNAVAILABLE:  # git 이 없거나 시간 초과 — 다른 ref 로 또 기다리지 않는다
            return None
    return None


def inspect(cwd: str, run: Runner = run_command) -> dict:
    """{"isRepo", "repo", "branch", "changedFiles", "skill", "unknown", "ahead", "branchFiles"}. skill 은 start/deliver/prs/None.
    branchFiles: 작업 브랜치가 기본 브랜치에서 갈라진 뒤 커밋한 파일(저장소 맨 위 기준 경로). 기본 브랜치에 있거나 못 읽었으면 None."""
    result = {"isRepo": False, "repo": "", "branch": "", "changedFiles": [], "skill": None, "unknown": False, "ahead": 0,
              "onBase": False, "branchFiles": None}
    if not cwd or not os.path.isdir(cwd):
        return result
    rc, top = _git(run, cwd, "rev-parse", "--show-toplevel")
    if rc != 0 or not top.strip():
        return result  # 1. git 저장소가 아니다 -> 차례 없음
    result["isRepo"] = True
    result["repo"] = os.path.basename(top.strip().rstrip("/\\"))
    rc, branch = _git(run, cwd, "rev-parse", "--abbrev-ref", "HEAD")
    branch = branch.strip() if rc == 0 else ""
    result["branch"] = branch
    rc, status = _git(run, cwd, "status", "--porcelain")
    files = [line[3:].strip().strip('"') for line in status.splitlines() if len(line) > 3] if rc == 0 else []
    result["changedFiles"] = files
    base = default_branch(run, cwd)
    result["onBase"] = branch in (base, "HEAD", "")  # 기본 브랜치(또는 분리된 HEAD)에 있다 = 새 작업 브랜치가 아직 없다
    if result["onBase"]:
        result["skill"] = "start"  # 2. 기본 브랜치에 있다
        return result
    ahead = 0
    rc, out = _git(run, cwd, "rev-list", "--count", "@{u}..HEAD")
    if rc != 0:  # 올려 둔 곳이 없으면 기본 브랜치 대비로 센다
        rc, out = _git(run, cwd, "rev-list", "--count", f"origin/{base}..HEAD")
    if rc == 0 and out.strip().isdigit():
        ahead = int(out.strip())
    result["ahead"] = ahead
    result["branchFiles"] = branch_files(run, cwd, base)
    if files or ahead:
        result["skill"] = "deliver"  # 3. 커밋 안 된 변경이나 원격보다 앞선 커밋
        return result
    rc, out = run(["gh", "pr", "list", "--head", branch, "--state", "open", "--json", "number"], cwd)
    if rc != 0:
        result["unknown"] = True  # gh 가 없거나 실패 -> PR 판단을 건너뛴다
        result["skill"] = "start"
        return result
    if out.strip() not in ("", "[]"):
        result["skill"] = "prs"  # 4. 열린 PR
        return result
    result["skill"] = "start"  # 5. 그 밖
    return result


# ---- 갈래 진행 판정과 승인자 판정에 쓰는 gh 조회. 실패는 "unknown" 으로 돌려주고 없음·통과로 뭉개지 않는다 ----
GH_TIMEOUT = 20.0
PR_LIST_LIMIT = 100
PR_FIELDS = "number,state,url,title,mergedAt,statusCheckRollup,createdAt"
# 막 연 PR 은 GitHub 이 검사를 아직 안 달아 statusCheckRollup 이 빈 목록이다(2026-12-14 실물, public-cloud PR #911).
# 실측: 두 저장소 최근 PR 80개에서 첫 검사가 붙기까지 대개 4~10초, 길어야 82초. 그 동안만 "검사 시작을 기다리는 중" 이고,
# 이 시간이 지나도 검사가 없으면 통과가 아니라 none(확인 못 함)이다(CLAUDE.md 7).
CHECKS_START_WINDOW = 300
FAILED_CONCLUSIONS = {"FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "STARTUP_FAILURE", "ACTION_REQUIRED"}
PASSED_CONCLUSIONS = {"SUCCESS", "NEUTRAL", "SKIPPED"}
ADMIN_PERMISSION = "ADMIN"
WHEN_NO_FILE_ADMIN = "admin"


def gh_runner() -> Runner:
    """gh 호출은 git 보다 오래 걸릴 수 있어 제한 시간을 늘린 실행기."""
    return lambda args, cwd: run_command(args, cwd, GH_TIMEOUT)


def repo_root(run: Runner, cwd: str) -> str:
    rc, top = _git(run, cwd, "rev-parse", "--show-toplevel")
    return top.strip() if rc == 0 and top.strip() else ""


def repo_root_checked(run: Runner, cwd: str) -> tuple[str, bool]:
    """(맨 위 폴더, git 을 실행하지 못했는가). 저장소가 아닌 것(("", False))과 git 실행 실패(("", True))를 가른다."""
    rc, top = _git(run, cwd, "rev-parse", "--show-toplevel")
    if rc == GIT_UNAVAILABLE:
        return "", True
    return (top.strip() if rc == 0 and top.strip() else ""), False


# ---- 문서 목록(바뀐 파일)과 작업용 폴더(worktree) ----
SLOW_GIT_TIMEOUT = 180.0   # fetch·worktree add 는 네트워크와 체크아웃 때문에 오래 걸릴 수 있다
ERROR_SUMMARY_LIMIT = 300


def status_paths(run: Runner, cwd: str, checked: tuple[str, bool] | None = None) -> tuple[list[str], str]:
    """git status 의 바뀐·새 파일을 절대 경로로. (경로 목록, 못 읽은 사유). 저장소가 아니면 ([], ""), git 을 실행하지 못했거나
    status 가 실패하면 ([], 사유) — 빈 목록을 '바뀐 것 없음' 으로 읽지 않게 사유를 따로 낸다.
    checked 는 방금 repo_root_checked 로 읽은 값(같은 git 호출을 두 번 하지 않게, #793)."""
    root, failed = checked if checked is not None else repo_root_checked(run, cwd)
    if failed:
        return [], "git 을 실행하지 못했어요."
    if not root:
        return [], ""
    rc, out = _git(run, cwd, "status", "--porcelain", "-z", "-uall")
    if rc != 0:
        return [], "git status 가 실패했어요."
    entries, paths, i = out.split("\0"), [], 0
    while i < len(entries):
        entry, i = entries[i], i + 1
        if len(entry) < 4:
            continue
        if entry[0] in "RC" or entry[1] in "RC":
            i += 1  # 이름을 바꾼 줄은 원래 이름이 다음 항목으로 따라온다
        if "D" in entry[:2]:
            continue
        paths.append(os.path.join(root, *entry[3:].split("/")))
    return paths, ""


# ---- 산출물 칩: 파일마다 팀에 올라갔는가(#652) ----
OPEN_PR_FILES_LIMIT = 100  # gh 가 PR 하나에 돌려주는 바뀐 파일 수의 상한. 이만큼이면 잘렸을 수 있다


def open_pr_files(run: Runner, cwd: str) -> dict:
    """열린 PR 들의 바뀐 파일. {"state": "ok"|"unknown", "prs": [{number,url,files,truncated}], "reason"}. 경로는 저장소 맨 위 기준."""
    rc, out = run(["gh", "pr", "list", "--state", "open", "--json", "number,url,headRefName,files", "--limit", "50"], cwd)
    data = _json(out) if rc == 0 else None
    if not isinstance(data, list):
        return {"state": "unknown", "prs": [], "reason": "gh 로 열린 PR 의 바뀐 파일을 읽지 못했어요(gh 가 없거나 로그인·네트워크 문제)."}
    prs = []
    for d in data:
        if not isinstance(d, dict):
            continue
        files = {str(f.get("path")) for f in d.get("files") or [] if isinstance(f, dict) and f.get("path")}
        prs.append({"number": d.get("number"), "url": d.get("url", ""), "files": files, "truncated": len(files) >= OPEN_PR_FILES_LIMIT})
    return {"state": "ok", "prs": prs, "reason": ""}


def _tree_blobs(run: Runner, cwd: str, ref: str, rels: list[str]) -> dict[str, str] | None:
    """ref 의 파일들 blob sha (cwd 기준 상대 경로 -> sha). 없는 파일은 빠진다. 읽지 못하면 None."""
    rc, out = _git(run, cwd, "ls-tree", "-z", ref, "--", *[":(literal)" + r for r in rels])
    if rc != 0:
        return None
    blobs = {}
    for entry in out.split("\0"):
        meta, _, path = entry.partition("\t")
        parts = meta.split()
        if path and len(parts) == 3 and parts[1] == "blob":
            blobs[path] = parts[2]
    return blobs


BASE_FETCH_GAP = 60.0  # 같은 폴더에서 origin/<기본> 을 이 간격(초)보다 자주 가져오지 않는다
_base_fetched: dict[tuple[str, str], float] = {}


def _refresh_base(run: Runner, cwd: str, base: str, now: Callable[[], float] = time.monotonic) -> None:
    """판정 전에 `git fetch origin <기본>` 을 한 번 한다. 실패해도(오프라인 등) 진행한다 — 그 뒤 origin ref 를 읽는 쪽이 unknown 을 말한다.
    시도한 시각을 폴더·브랜치별로 기억해 BASE_FETCH_GAP 안에는 다시 가져오지 않는다."""
    key, t = (os.path.normcase(os.path.realpath(cwd)), base), now()
    last = _base_fetched.get(key)
    if last is not None and t - last < BASE_FETCH_GAP:
        return
    _base_fetched[key] = t
    _git(run, cwd, "fetch", "--quiet", "origin", base)


def upload_states(run: Runner, cwd: str, files: list[tuple[str, bool]], open_prs: Callable[[], dict]) -> dict[str, dict]:
    """산출물 파일마다 {"state": local|merged|review|committed|unknown, "prs": [{number,url}], "reason"}. files 는 (cwd 기준 상대 경로, 커밋 안 됨).
    저장소가 squash 병합이라 커밋 조상 관계로는 합쳐짐을 알 수 없어 내용(blob)으로 본다. 순서:
    1 커밋 안 됨 -> local. 2 origin/<기본> 의 같은 경로 blob 이 HEAD 와 같음 -> merged. 3 열린 PR 의 바뀐 파일에 있음 -> review.
    4 그 밖 -> committed. git 실패 -> unknown. 판정 전에 origin/<기본> 을 한 번 가져온다(60초에 한 번, 실패해도 진행). origin/<기본> 을 못 읽으면 "안 올림" 이 아니라 unknown.
    gh 실패는 3 이 필요한 파일만 unknown(2 까지는 gh 없이 판정). 파일 수만큼 git 을 부르지 않고 ls-tree 를 묶어 한 번씩 부른다."""
    out: dict[str, dict] = {}
    rest = []
    for rel, changed in files:
        if changed:
            out[rel] = {"state": "local", "prs": [], "reason": ""}
        else:
            rest.append(rel)
    if not rest:
        return out

    def fail(reason: str) -> None:
        for rel in rest:
            out[rel] = {"state": "unknown", "prs": [], "reason": reason}

    rc, text = _git(run, cwd, "rev-parse", "--show-prefix", "HEAD")
    lines = text.split("\n")
    if rc != 0 or len(lines) < 2:
        fail("git 으로 현재 커밋을 읽지 못했어요.")
        return out
    prefix = lines[0].strip()
    head = _tree_blobs(run, cwd, "HEAD", rest)
    if head is None:
        fail("git 으로 커밋된 파일을 읽지 못했어요.")
        return out
    base = default_branch(run, cwd)
    _refresh_base(run, cwd, base)  # 옛 로컬 origin/<기본> 과 비교하면 이미 병합된 문서가 "안 올림" 으로 보인다(#1027 D-8)
    rc, _ = _git(run, cwd, "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{base}")
    if rc == GIT_UNAVAILABLE:
        fail("git 을 실행하지 못했어요.")
        return out
    if rc != 0:  # 비교할 main 을 못 읽었다 = 올렸는지 알 수 없다. "안 올림" 으로 단정하지 않는다
        fail(f"origin/{base} 를 읽지 못해 main 에 머지됐는지 알 수 없어요.")
        return out
    main_blobs = _tree_blobs(run, cwd, f"origin/{base}", rest)
    if main_blobs is None:
        fail(f"git 으로 origin/{base} 의 파일을 읽지 못했어요.")
        return out
    need = []
    for rel in rest:
        if rel not in head:  # 커밋에 없는 파일(무시 목록 등)은 올라간 적이 없다
            out[rel] = {"state": "local", "prs": [], "reason": ""}
        elif main_blobs.get(rel) == head[rel]:
            out[rel] = {"state": "merged", "prs": [], "reason": ""}
        else:
            need.append(rel)
    if not need:
        return out
    got = open_prs()
    if got.get("state") != "ok":
        for rel in need:
            out[rel] = {"state": "unknown", "prs": [], "reason": got.get("reason") or "열린 PR 을 읽지 못했어요."}
        return out
    prs = got.get("prs") or []
    for rel in need:
        full = prefix + rel
        hit = [{"number": p["number"], "url": p["url"]} for p in prs if full in p["files"]]
        if hit:
            out[rel] = {"state": "review", "prs": hit, "reason": ""}
        elif any(p["truncated"] for p in prs):  # 바뀐 파일이 많은 PR 은 목록이 잘렸을 수 있어 '없다' 고 단정하지 않는다
            out[rel] = {"state": "unknown", "prs": [], "reason": "바뀐 파일이 많은 열린 PR 이 있어 이 파일이 들어 있는지 알 수 없어요."}
        else:
            out[rel] = {"state": "committed", "prs": [], "reason": ""}
    return out


def summarize_error(out: str) -> str:
    text = " ".join((out or "").split())
    return text[-ERROR_SUMMARY_LIMIT:] if text else "자세한 오류 글이 없어요."


def worktree_path(root: str, short_id: str) -> str:
    root = root.rstrip("/\\")
    return os.path.join(os.path.dirname(root), f"{os.path.basename(root)}-wt-{short_id}")


def add_worktree(run: Runner, slow_run: Runner, root: str, path: str) -> str:
    """origin 을 가져와 기본 브랜치 끝에서 떼어낸(detached) 작업용 폴더를 만든다. 브랜치는 만들지 않는다. 성공이면 "", 실패면 사유."""
    rc, out = _git(slow_run, root, "fetch", "origin")
    if rc != 0:
        return "git fetch 가 실패했어요: " + summarize_error(out)
    base = default_branch(run, root)
    rc, out = _git(slow_run, root, "worktree", "add", "--detach", path, f"origin/{base}")
    if rc != 0:
        return "git worktree add 가 실패했어요: " + summarize_error(out)
    return ""


def _json(out: str):
    try:
        return json.loads(out)
    except ValueError:
        return None


# 사람 승인을 기다리느라 실패로 보이는 검사(pr-checks.yml·pr-review.yml 의 commit status 이름. checker/pr_queue.py GATE_GROUPS 와 같다).
# 이 둘의 실패는 고칠 일이 아니라 승인자를 기다리는 일이라 "검사 실패" 로 세지 않는다(#1027).
APPROVAL_GATES = frozenset({"risk-gate", "ssot-approval"})
# 검사 묶음 job(pr-checks·pr-review·main-checks)의 실패는 안에 든 단계 status(doc-guard·gitleaks·승인 관문 등)의 실패를 다시 보인 것이라
# 실패로 세지 않는다 — 승인 관문만 실패해도 job 이 실패해 "고쳐야 할 PR" 로 보였다(#1027 실사용 시험). 엔진 checker.risk_gate 의
# EXCLUDED_CHECK_GROUPS 와 같다. merge-order·pr-queue 는 순서 표시라 아예 세지 않는다(checker.pr_queue 와 같다).
JOB_GROUPS = frozenset({"pr-checks", "pr-review", "main-checks"})
ORDER_GROUPS = frozenset({"merge-order", "pr-queue"})


def _rollup_group(item: dict) -> str:
    """`pr-checks / check` 처럼 워크플로 이름이 앞에 붙은 이름의 앞 조각(엔진 checker.risk_gate._check_group 과 같다)."""
    return str(item.get("context") or item.get("name") or "").split(" / ", 1)[0].strip()


def _rollup_failed(item: dict) -> bool:
    return str(item.get("conclusion") or item.get("state") or "").upper() in FAILED_CONCLUSIONS


def _is_gate_failure(item: dict) -> bool:
    return _rollup_group(item) in APPROVAL_GATES and _rollup_failed(item)


def _ignored(item: dict) -> bool:
    """요약에서 빼는 줄: 순서 표시, 알림 job, 승인 관문·검사 묶음 job 의 실패(실패만. 진행 중이면 기다림으로 센다)."""
    group, name = _rollup_group(item), str(item.get("context") or item.get("name") or "")
    if group in ORDER_GROUPS or name.rsplit(" / ", 1)[-1].strip() == "alert":
        return True
    return (group in APPROVAL_GATES or group in JOB_GROUPS) and _rollup_failed(item)


def awaiting_approval(rollup) -> bool:
    """사람 승인을 기다리는 검사(risk-gate·ssot-approval)가 실패 상태로 있는가."""
    return isinstance(rollup, list) and any(isinstance(i, dict) and _is_gate_failure(i) for i in rollup)


def summarize_checks(rollup) -> str:
    """statusCheckRollup 을 fail/pending/pass/none 으로 줄인다. 승인 대기 검사의 실패는 세지 않는다(awaiting_approval 이 따로 말한다)."""
    if not isinstance(rollup, list) or not rollup:
        return "none"
    pending = False
    counted = 0
    for item in rollup:
        if not isinstance(item, dict) or _ignored(item):
            continue
        counted += 1
        status = str(item.get("status") or "")
        conclusion = str(item.get("conclusion") or item.get("state") or "").upper()
        if conclusion in FAILED_CONCLUSIONS:
            return "fail"
        if (status and status != "COMPLETED") or conclusion not in PASSED_CONCLUSIONS:
            pending = True
    if not counted:
        return "none"
    return "pending" if pending else "pass"


STEP_CHECKS = ("doc-guard", "gitleaks")  # 앞 검사 status 의 이름(pr-checks.yml 의 "앞 검사 status 달기")


def step_checks(rollup) -> dict:
    """statusCheckRollup 에서 문서 검사(doc-guard)·비밀값 검사(gitleaks) 한 줄씩의 결과를 fail/pending/pass 로 뽑는다. 못 찾은 이름은 담지 않는다."""
    out: dict = {}
    for item in rollup if isinstance(rollup, list) else []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("context") or item.get("name") or "")
        if name not in STEP_CHECKS:
            continue
        status = str(item.get("status") or "")
        conclusion = str(item.get("conclusion") or item.get("state") or "").upper()
        out[name] = ("fail" if conclusion in FAILED_CONCLUSIONS
                     else "pending" if (status and status != "COMPLETED") or conclusion not in PASSED_CONCLUSIONS else "pass")
    return out


def _created_ts(value) -> float | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def checks_starting(raw: dict, now: float | None = None) -> bool:
    """열린 PR 에 검사가 하나도 안 달렸고(빈 목록) 만든 지 CHECKS_START_WINDOW 초 안인가. 만든 시각을 못 읽으면 False(기다림으로 치지 않는다)."""
    if str(raw.get("state") or "").upper() != "OPEN" or raw.get("statusCheckRollup") != []:
        return False
    created = _created_ts(raw.get("createdAt"))
    if created is None:
        return False
    age = (time.time() if now is None else now) - created
    return -CHECKS_START_WINDOW < age < CHECKS_START_WINDOW


def _checks_of(raw: dict, now: float | None = None) -> tuple[str, bool]:
    """(checks, checksStarting). 막 연 PR 의 빈 검사 목록은 pending 으로 올리고 checksStarting 을 단다."""
    if checks_starting(raw, now):
        return "pending", True
    return summarize_checks(raw.get("statusCheckRollup")), False


def _pr_item(raw: dict, now: float | None = None) -> dict:
    checks, starting = _checks_of(raw, now)
    return {"number": raw.get("number"), "state": str(raw.get("state") or "").upper(), "url": raw.get("url", ""),
            "title": raw.get("title", ""), "checks": checks, "checksStarting": starting,
            "stepChecks": step_checks(raw.get("statusCheckRollup")), "awaitApproval": awaiting_approval(raw.get("statusCheckRollup"))}


def pr_status(run: Runner, cwd: str, branch: str, number: int | None = None) -> dict:
    """{"state": "ok"|"unknown", "pr": {number,state,url,title,checks}|None, "reason"}. 병합된 PR 은 번호로 다시 본다(브랜치가 바뀌어도)."""
    if number:
        rc, out = run(["gh", "pr", "view", str(number), "--json", PR_FIELDS], cwd)
        data = _json(out) if rc == 0 else None
        if not isinstance(data, dict):
            return {"state": "unknown", "pr": None, "reason": f"gh 로 PR #{number} 를 읽지 못했어요."}
        return {"state": "ok", "pr": _pr_item(data), "reason": ""}
    if not branch or branch in ("HEAD", default_branch(run, cwd)):
        return {"state": "ok", "pr": None, "reason": ""}
    rc, out = run(["gh", "pr", "list", "--head", branch, "--state", "all", "--limit", "5", "--json", PR_FIELDS], cwd)
    data = _json(out) if rc == 0 else None
    if not isinstance(data, list):
        return {"state": "unknown", "pr": None, "reason": "gh 로 PR 상태를 읽지 못했어요(gh 가 없거나 로그인·네트워크 문제)."}
    items = [_pr_item(d) for d in data if isinstance(d, dict)]
    for want in ("OPEN", "MERGED", "CLOSED"):
        hit = next((i for i in items if i["state"] == want), None)
        if hit:
            return {"state": "ok", "pr": hit, "reason": ""}
    return {"state": "ok", "pr": None, "reason": ""}


REPO_PR_LIMIT = 100


def repo_prs(run: Runner, root: str, limit: int = REPO_PR_LIMIT) -> dict:
    """저장소 하나에서 내가 올린 PR 을 열림·닫힘·합쳐짐 가리지 않고 한꺼번에 읽는다(gh 한 번, #1059).
    {"state": "ok"|"unknown", "reason", "prs": {번호: pr_status 의 pr 항목과 같은 모양}}. 못 읽으면 빈 목록이 아니라 unknown 이다."""
    rc, out = run(["gh", "pr", "list", "--state", "all", "--author", "@me", "--limit", str(limit), "--json", PR_FIELDS], root)
    data = _json(out) if rc == 0 else None
    if not isinstance(data, list):
        return {"state": "unknown", "reason": f"gh 로 PR 목록을 읽지 못했어요(종료코드 {rc}).", "prs": {}}
    return {"state": "ok", "reason": "", "prs": {d["number"]: _pr_item(d) for d in data if isinstance(d, dict) and d.get("number")}}


def parse_approvers(text: str | None) -> tuple[dict[str, set[str]], set[str], bool]:
    """`.github/ssot-approvers` 읽기. checker.ssot_approval.parse_approvers 와 같은 형식이다(엔진은 이 플러그인 밖이라 따로 둔다).
    (작성자별 승인자, 기본 승인자, 내용이 있는가)."""
    by_author: dict[str, set[str]] = {}
    default: set[str] = set()
    has_entries = False
    for line in (text or "").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        has_entries = True
        if ":" not in line:
            default.add(line.lstrip("@").strip().lower())
            continue
        left, right = line.split(":", 1)
        key = left.strip().lstrip("@").strip().lower()
        logins = {t.lstrip("@").lower() for t in re.split(r"[\s,]+", right) if t.lstrip("@")}
        if key == "*":
            default |= logins
        elif key:
            by_author.setdefault(key, set()).update(logins)
    return by_author, default, has_entries


GITHUB_REMOTE = re.compile(r"github\.com[:/]", re.IGNORECASE)


def is_github_repo(run: Runner, cwd: str) -> bool:
    """폴더가 git 저장소이고 원격 하나라도 GitHub 이면 True. git 을 실행하지 못했으면(127) 판단하지 못하므로 True 로 두어 gh 가 말하게 한다."""
    rc, out = _git(run, cwd, "remote", "-v")
    if rc == 127:
        return True
    return rc == 0 and bool(GITHUB_REMOTE.search(out))


def _approver_rules(run: Runner, cwd: str, rel_file: str, when_no_file: str) -> dict:
    """{"state": "yes"|"no"|"unknown", "reason", "login", "rules", "admin"}. rules 는 (by_author, default, has_entries)."""
    if not is_github_repo(run, cwd):
        return {"state": "no", "reason": "git 원격이 GitHub 인 저장소가 아니라 승인자를 따지지 않아요.", "login": "", "rules": None,
                "admin": None, "github": False}
    rc, out = run(["gh", "api", "user", "--jq", ".login"], cwd)
    login = out.strip().lower() if rc == 0 else ""
    if not login:
        return {"state": "unknown", "reason": "gh 로 내 GitHub 아이디를 읽지 못했어요(gh 로그인·네트워크 확인).", "login": "", "rules": None, "admin": None}
    root = repo_root(run, cwd) or cwd
    text = None
    path = os.path.join(root, *rel_file.split("/"))
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
        except OSError as e:
            return {"state": "unknown", "reason": f"{rel_file} 을 읽지 못했어요: {e}", "login": login, "rules": None, "admin": None}
    rules = parse_approvers(text)
    base = {"login": login, "rules": rules, "admin": None}
    if rules[2]:
        everyone = set(rules[1]).union(*rules[0].values())
        yes = login in everyone
        return dict(base, state="yes" if yes else "no",
                    reason="" if yes else f"{rel_file} 의 승인자에 {login} 가 없어요.")
    rc, out = run(["gh", "repo", "view", "--json", "viewerPermission", "--jq", ".viewerPermission"], cwd)
    if rc != 0 or not out.strip():
        return dict(base, state="unknown", reason="gh 로 저장소 권한을 읽지 못했어요(gh 로그인·네트워크 확인).")
    admin = out.strip().upper() == ADMIN_PERMISSION
    return dict(base, state="yes" if admin else "no", admin=admin,
                reason=f"{rel_file} 이 없어 저장소 admin 만 승인자로 봐요." + ("" if admin else " 내 권한은 admin 이 아니에요."))


def approver_state(run: Runner, cwd: str, rel_file: str, when_no_file: str) -> dict:
    info = _approver_rules(run, cwd, rel_file, when_no_file)
    return {"state": info["state"], "reason": info["reason"], "login": info["login"]}


def approval_prs(run: Runner, cwd: str, rel_file: str, when_no_file: str) -> dict:
    """내 승인을 기다리는 열린 PR. {"state": "ok"|"no"|"unknown", "reason", "login", "items"}. 병합 순서는 계산하지 않는다(/harness:approvals 가 한다)."""
    info = _approver_rules(run, cwd, rel_file, when_no_file)
    out_base = {"state": info["state"], "reason": info["reason"], "login": info["login"], "items": []}
    if info.get("github") is False:  # GitHub 저장소가 아니라서 'no' 인 것과 승인자가 아니라서 'no' 인 것을 화면이 가르게 한다(#1027 D-9)
        out_base["github"] = False
    if info["state"] != "yes":
        return out_base
    rc, out = run(["gh", "pr", "list", "--state", "open", "--limit", str(PR_LIST_LIMIT), "--json",
                   "number,title,url,author,isDraft,headRefOid,latestReviews"], cwd)
    data = _json(out) if rc == 0 else None
    if not isinstance(data, list):
        return dict(out_base, state="unknown", reason="gh 로 열린 PR 목록을 읽지 못했어요.")
    by_author, default, has_entries = info["rules"]
    login, items = info["login"], []
    for pr in data:
        if not isinstance(pr, dict) or pr.get("isDraft"):
            continue
        author = str((pr.get("author") or {}).get("login", "")).lower()
        if not author or author == login:
            continue
        if has_entries and login not in {a for a in (by_author[author] if author in by_author else default) if a != author}:
            continue
        head = pr.get("headRefOid")
        mine = [r for r in pr.get("latestReviews") or [] if isinstance(r, dict) and str((r.get("author") or {}).get("login", "")).lower() == login]
        if any(r.get("state") == "APPROVED" and (r.get("commit") or {}).get("oid") == head for r in mine):
            continue  # 최신 커밋을 이미 승인했다
        items.append({"number": pr.get("number"), "title": pr.get("title", ""), "url": pr.get("url", ""), "author": author,
                      "staleApproval": any(r.get("state") == "APPROVED" for r in mine)})
    items.sort(key=lambda i: i["number"] or 0)
    return dict(out_base, items=items)


def my_open_prs(run: Runner, cwd: str, now: float | None = None) -> dict:
    """내가 올린 열린 PR(세션과 상관없이). {"state": "ok"|"no"|"unknown", "reason", "items": [{number,title,url,branch,checks}]}.
    checks 는 summarize_checks 의 fail/pending/pass/none. 읽지 못하면 빈 목록이 아니라 unknown 이다."""
    if not is_github_repo(run, cwd):
        return {"state": "no", "reason": "git 원격이 GitHub 인 저장소가 아니에요.", "items": []}
    rc, out = run(["gh", "pr", "list", "--author", "@me", "--state", "open", "--limit", str(PR_LIST_LIMIT), "--json",
                   "number,title,url,headRefName,statusCheckRollup,state,createdAt"], cwd)
    data = _json(out) if rc == 0 else None
    if not isinstance(data, list):
        return {"state": "unknown", "reason": "gh 로 내 PR 목록을 읽지 못했어요(gh 로그인·네트워크 확인).", "items": []}
    items = [{"number": d.get("number"), "title": d.get("title", ""), "url": d.get("url", ""), "branch": d.get("headRefName", ""),
              "checks": _checks_of(d, now)[0], "awaitApproval": awaiting_approval(d.get("statusCheckRollup"))} for d in data if isinstance(d, dict) and d.get("number")]
    items.sort(key=lambda i: i["number"])
    return {"state": "ok", "reason": "", "items": items}
