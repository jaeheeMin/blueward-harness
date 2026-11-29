"""#149 — 엔진을 plugin.json version 태그로 고정하고, caller 는 stable 을 부른다.

세 갈래를 본다.
- 훅(py 둘, sh 하나)과 스킬이 엔진 판을 `engine_spec.py` 한 곳에서 얻는다. version 을 못 읽으면
  `@main` 으로 넘어가지 않고 검사 불능으로 막는다.
- 재사용 워크플로의 `engine-ref` 기본값과 scaffold caller 가 `stable` 이다.
- `release-tag.yml` 의 구조와, 안의 셸 스크립트가 실제 git 저장소에서 하는 일.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
PLUGIN_ROOT = ROOT / "plugins" / "harness"
HOOKS = PLUGIN_ROOT / "hooks"
WORKFLOWS = ROOT / ".github" / "workflows"
SKELETON_WORKFLOWS = PLUGIN_ROOT / "skills" / "scaffold" / "skeleton" / "dot-github" / "workflows"
REPO_URL = "git+https://github.com/jaeheeMin/blueward-harness"


def _load_engine_spec():
    spec = importlib.util.spec_from_file_location("engine_spec_under_test", HOOKS / "engine_spec.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


engine_spec = _load_engine_spec()


def _plugin_version() -> str:
    return json.loads((PLUGIN_ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]


@pytest.fixture(autouse=True)
def _no_override(monkeypatch):
    monkeypatch.delenv("DOC_GUARD_ENGINE", raising=False)


# --- engine_spec.py ---------------------------------------------------------


def test_엔진_주소는_plugin_json_version_의_태그다():
    assert engine_spec.engine_spec() == f"{REPO_URL}@v{_plugin_version()}"


def test_DOC_GUARD_ENGINE_이_있으면_그것이_우선이다(monkeypatch):
    monkeypatch.setenv("DOC_GUARD_ENGINE", "/local/checkout")
    assert engine_spec.engine_spec() == "/local/checkout"


def test_다른_plugin_json_의_version_을_따른다(tmp_path):
    pj = tmp_path / "plugin.json"
    pj.write_text(json.dumps({"version": "1.2.3"}), encoding="utf-8")
    assert engine_spec.engine_spec(pj) == f"{REPO_URL}@v1.2.3"


@pytest.mark.parametrize(
    "text",
    ["", "{깨짐", "{}", json.dumps({"version": 3}), json.dumps({"version": "latest"}),
     json.dumps({"version": "v0.1.0"}), json.dumps({"version": "0.1\n"})],
)
def test_version_을_못_읽으면_main_으로_넘어가지_않고_실패한다(tmp_path, text):
    pj = tmp_path / "plugin.json"
    pj.write_text(text, encoding="utf-8")
    with pytest.raises(engine_spec.EngineSpecError):
        engine_spec.engine_spec(pj)


def test_plugin_json_이_없어도_실패한다(tmp_path):
    with pytest.raises(engine_spec.EngineSpecError):
        engine_spec.engine_spec(tmp_path / "없음.json")


def test_태그_고정일_때만_태그_없음_단서를_낸다():
    assert "v0.10.54" in engine_spec.tag_hint(f"{REPO_URL}@v0.10.54")
    assert "태그" in engine_spec.tag_hint(f"{REPO_URL}@v0.10.54")
    assert engine_spec.tag_hint("/local/checkout") == ""
    assert engine_spec.tag_hint(f"{REPO_URL}@main") == ""


def test_CLI_는_주소를_찍고_못_읽으면_종료코드_2다(tmp_path):
    ok = subprocess.run([sys.executable, str(HOOKS / "engine_spec.py")], capture_output=True, text=True,
                        encoding="utf-8", env={k: v for k, v in os.environ.items() if k != "DOC_GUARD_ENGINE"})
    assert ok.returncode == 0
    assert ok.stdout.strip() == f"{REPO_URL}@v{_plugin_version()}"

    # plugin.json 이 없는 위치로 복사하면 못 읽는다.
    shutil.copy(HOOKS / "engine_spec.py", tmp_path / "engine_spec.py")
    bad = subprocess.run([sys.executable, str(tmp_path / "engine_spec.py")], capture_output=True, text=True,
                         encoding="utf-8", env={k: v for k, v in os.environ.items() if k != "DOC_GUARD_ENGINE"})
    assert bad.returncode == 2
    assert bad.stdout.strip() == ""
    assert "검사 엔진 판을 정하지 못했다" in bad.stderr


# --- 훅과 스킬이 모두 이 한 곳을 쓴다 ----------------------------------------


@pytest.mark.parametrize("name", ["pre_write_guard.py", "mcp_source_guard.py", "pre-bash-git-guard.sh"])
def test_훅에_main_엔진_주소가_남아_있지_않다(name):
    text = (HOOKS / name).read_text(encoding="utf-8")
    assert "blueward-harness@main" not in text
    assert "engine_spec" in text


@pytest.mark.parametrize("name", ["srs", "spec", "manual", "cts", "role", "unittest"])
def test_스킬이_main_엔진_주소를_쓰지_않고_run_engine_래퍼로_부른다(name):
    # #1043 — 스킬은 `e="$(…engine_spec.py)"` + `uvx --from "$e"` 두 줄 대신 run_engine.py 한 줄을 부른다(래퍼가 engine_spec 으로 판을 정한다)
    text = (PLUGIN_ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
    assert "blueward-harness@main" not in text
    assert "hooks/run_engine.py" in text
    assert 'uvx --from "$e"' not in text and 'e="$(uv run' not in text


def test_훅과_스킬은_엔진을_콘솔_스크립트_exe_가_아니라_python_m_으로_부른다():
    # #908 — uv 가 만드는 콘솔 스크립트(doc-guard.exe)는 서명이 없어 Smart App Control 이
    # 켜진 Windows 에서 막힌다. 엔진은 늘 `uvx --from <engine> python -P -m checker.xxx` 로 부른다.
    import re

    # py 훅의 리스트("uvx", "--from", ...)·셸 한 줄·SKILL.md 의 `\` 줄잇기 모양을 모두 잡는다.
    pattern = re.compile(r'uvx"?,?[ \t]+"?--from"?,?[ \t]+\S+?,?(?:[ \t]+\\\n)?\s+"?([A-Za-z0-9_.-]+)')
    calls, bad = 0, []
    for p in list(HOOKS.glob("*.py")) + list(HOOKS.glob("*.sh")) + list((PLUGIN_ROOT / "skills").rglob("SKILL.md")):
        for m in pattern.finditer(p.read_text(encoding="utf-8")):
            calls += 1
            if m.group(1) != "python":
                bad.append(f"{p.relative_to(ROOT)}: {m.group(0)}")
    assert calls >= 10  # 정규식이 줄잇기 모양을 놓쳐 0 건으로 통과하지 않게(스킬은 run_engine.py 로 옮겨 가서 훅 쪽만 센다, #1043)
    assert bad == []
    # run_engine.py 는 리스트로 만든다 — 그 모양도 python -P -m 이다
    assert '"python", "-P", "-m", f"checker.{module}"' in (HOOKS / "run_engine.py").read_text(encoding="utf-8")


def test_저장소_어디에도_엔진을_main_으로_받는_주소가_없다():
    hits = []
    for base in (PLUGIN_ROOT, ROOT / ".github", ROOT / "checker", ROOT / "scripts"):
        for p in base.rglob("*"):
            if not p.is_file() or "__pycache__" in p.parts or p.suffix in {".pyc", ".xlsx", ".docx", ".pptx"}:
                continue
            if p.name == "test_engine_pin.py":
                continue
            try:
                text = p.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            if "blueward-harness@main" in text or ".yml@main" in text:
                hits.append(str(p.relative_to(ROOT)))
    assert hits == []


@pytest.mark.parametrize("name", ["pre_write_guard.py", "mcp_source_guard.py"])
def test_py_훅은_version_을_못_읽으면_검사_불능으로_거부한다(tmp_path, name):
    # plugin.json 이 없는 곳에 훅 폴더만 복사해 "설치가 깨진" 상태를 만든다.
    hooks = tmp_path / "hooks"
    shutil.copytree(HOOKS, hooks, ignore=shutil.ignore_patterns("__pycache__"))
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]);"
        f"import {name[:-3]} as m; m.engine_spec()"
    )
    env = {k: v for k, v in os.environ.items() if k != "DOC_GUARD_ENGINE"}
    env["PYTHONIOENCODING"] = "utf-8"  # main() 이 하는 입출력 UTF-8 고정을 대신한다
    done = subprocess.run([sys.executable, "-c", code, str(hooks)], capture_output=True, text=True,
                          encoding="utf-8", env=env, timeout=60)
    out = json.loads(done.stdout)
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    reason = out["hookSpecificOutput"]["permissionDecisionReason"]
    assert "판을 정하지 못해" in reason and "다음:" in reason
    assert "@main" not in reason


@pytest.mark.parametrize("name", ["pre_write_guard.py", "mcp_source_guard.py"])
def test_py_훅_엔진_주소가_version_태그다(name):
    spec = importlib.util.spec_from_file_location(f"hook_{name[:-3]}", HOOKS / name)
    sys.path.insert(0, str(HOOKS))
    try:
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        sys.path.remove(str(HOOKS))
    assert mod.engine_spec() == f"{REPO_URL}@v{_plugin_version()}"
    assert "태그" in mod.engine_hint()


def _find_bash() -> str | None:
    if os.name == "nt":
        for base in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                     os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")):
            c = Path(base) / "Git" / "bin" / "bash.exe"
            if c.is_file():
                return str(c)
        found = shutil.which("bash")
        return found if found and "system32" not in found.lower() else None
    return shutil.which("bash")


_BASH = _find_bash()


@pytest.mark.skipif(_BASH is None, reason="bash 가 없으면 sh 훅을 돌려 볼 수 없다")
@pytest.mark.skipif(shutil.which("jq") is None, reason="jq 가 없으면 훅이 gh 명령을 거부만 한다")
@pytest.mark.skipif(shutil.which("uv") is None or shutil.which("uvx") is None, reason="uv 가 필요하다")
def test_sh_훅은_version_을_못_읽으면_검사_불능으로_거부한다(tmp_path):
    hooks = tmp_path / "hooks"
    shutil.copytree(HOOKS, hooks, ignore=shutil.ignore_patterns("__pycache__"))
    env = {k: v for k, v in os.environ.items() if k != "DOC_GUARD_ENGINE"}
    done = subprocess.run(
        [_BASH, str(hooks / "pre-bash-git-guard.sh")],
        input=json.dumps({"tool_name": "Bash", "tool_input": {"command": "gh pr merge 123 -R owner/repo"},
                          "cwd": str(tmp_path)}),
        capture_output=True, text=True, encoding="utf-8", env=env, timeout=180,
    )
    out = json.loads(done.stdout)
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    reason = out["hookSpecificOutput"]["permissionDecisionReason"]
    assert "엔진의 판을 정하지 못했습니다" in reason and "다음:" in reason
    assert "@main" not in reason


# --- caller 와 재사용 워크플로 ------------------------------------------------


def _on(wf: dict) -> dict:
    return wf.get("on", wf.get(True))


@pytest.mark.parametrize("path", sorted(WORKFLOWS.glob("*.yml")), ids=lambda p: p.name)
def test_재사용_워크플로의_engine_ref_기본값은_stable_이다(path):
    wf = yaml.safe_load(path.read_text(encoding="utf-8"))
    call = (_on(wf) or {}).get("workflow_call")
    if not isinstance(call, dict) or "engine-ref" not in (call.get("inputs") or {}):
        pytest.skip("engine-ref 입력이 없는 워크플로")
    assert call["inputs"]["engine-ref"]["default"] == "stable"


def test_engine_ref_를_가진_워크플로가_있다():
    names = []
    for path in WORKFLOWS.glob("*.yml"):
        wf = yaml.safe_load(path.read_text(encoding="utf-8"))
        call = (_on(wf) or {}).get("workflow_call")
        if isinstance(call, dict) and "engine-ref" in (call.get("inputs") or {}):
            names.append(path.name)
    assert len(names) >= 5


@pytest.mark.parametrize("path", sorted(SKELETON_WORKFLOWS.glob("*.yml")), ids=lambda p: p.name)
def test_scaffold_caller_는_stable_을_부른다(path):
    wf = yaml.safe_load(path.read_text(encoding="utf-8"))
    uses = [j["uses"] for j in wf["jobs"].values() if "uses" in j]
    assert uses, "caller 가 재사용 워크플로를 부르지 않는다"
    for u in uses:
        assert u.startswith("jaeheeMin/blueward-harness/.github/workflows/")
        assert u.endswith("@stable")


# --- release-tag.yml ---------------------------------------------------------

RELEASE_TAG = WORKFLOWS / "release-tag.yml"


@pytest.fixture(scope="module")
def release_wf() -> dict:
    return yaml.safe_load(RELEASE_TAG.read_text(encoding="utf-8"))


def _script(wf: dict) -> str:
    steps = wf["jobs"]["tag"]["steps"]
    return next(s["run"] for s in steps if s.get("id") == "tag")


def _step(wf: dict, name: str) -> dict:
    return next(s for s in wf["jobs"]["tag"]["steps"] if s.get("name") == name)


def _reusable_workflow_files() -> set[str]:
    found = set()
    for path in WORKFLOWS.glob("*.yml"):
        wf = yaml.safe_load(path.read_text(encoding="utf-8"))
        triggers = _on(wf)
        if isinstance(triggers, dict) and "workflow_call" in triggers:
            found.add(f".github/workflows/{path.name}")
    return found


def test_release_tag_는_배포되는_파일_변경과_수동_실행으로_돈다(release_wf):
    on = _on(release_wf)
    assert on["push"]["branches"] == ["main"]
    assert "workflow_dispatch" in on
    paths = on["push"]["paths"]
    for needed in ("plugins/harness/**", "checker/**", "pyproject.toml", "uv.lock", "scripts/**"):
        assert needed in paths
    # 배포물이 아닌 시험과 checker 안의 문서는 빼야 그 변경만으로 새 버전을 매기지 않는다.
    assert paths.index("!checker/tests/**") > paths.index("checker/**")
    assert paths.index("!checker/**/*.md") > paths.index("checker/**")


def test_release_tag_paths_가_재사용_워크플로_전부를_담는다():
    # 재사용 워크플로가 새로 생기거나 사라지면 paths 와 PR 검사가 어긋나므로 여기서 잡는다.
    wf = yaml.safe_load(RELEASE_TAG.read_text(encoding="utf-8"))
    listed = {p for p in _on(wf)["push"]["paths"] if p.startswith(".github/workflows/")}
    assert listed == _reusable_workflow_files()
    assert len(listed) >= 6


def _paths_match(patterns: list[str], f: str) -> bool:
    """GitHub paths 필터를 흉내 낸다: 앞에서부터 보며 일반 패턴이 맞으면 켜고 ! 패턴이 맞으면 끈다."""
    import re

    def to_re(pat: str):
        out, i = "", 0
        while i < len(pat):
            if pat.startswith("**/", i):
                out += "(?:.*/)?"
                i += 3
            elif pat.startswith("**", i):
                out += ".*"
                i += 2
            elif pat[i] == "*":
                out += "[^/]*"
                i += 1
            else:
                out += re.escape(pat[i])
                i += 1
        return re.compile(out + r"\Z")

    on = False
    for pat in patterns:
        if pat.startswith("!"):
            if to_re(pat[1:]).match(f):
                on = False
        elif to_re(pat).match(f):
            on = True
    return on


def test_release_tag_paths_가_PR_검사의_배포_범위와_같다():
    from checker.plugin_version import _is_released

    wf = yaml.safe_load(RELEASE_TAG.read_text(encoding="utf-8"))
    paths = _on(wf)["push"]["paths"]
    reusable = frozenset(_reusable_workflow_files())
    samples = [
        "plugins/harness/skills/start/SKILL.md", "plugins/harness/.claude-plugin/plugin.json",
        "checker/engine.py", "checker/README.md", "checker/tests/test_x.py", "checker/sub/NOTES.md",
        "pyproject.toml", "uv.lock", "scripts/risk_gate.py", ".github/workflows/pr-checks.yml",
        ".github/workflows/checker.yml", ".github/workflows/release-tag.yml", "docs/status.md", "README.md",
    ]
    for f in samples:
        assert _paths_match(paths, f) == _is_released(f, reusable), f


def test_release_tag_는_contents_와_issues_쓰기_권한만_가진다(release_wf):
    assert release_wf["permissions"] == {"contents": "write", "issues": "write"}


def test_release_tag_는_실패하거나_건너뛰면_owner_에게_이슈를_만든다(release_wf):
    notify = _step(release_wf, "실패하거나 건너뛰면 이슈로 알리기")
    assert "failure()" in notify["if"] and "steps.tag.outputs.problem" in notify["if"]
    assert notify["env"]["GH_REPO"] == "${{ github.repository }}"
    assert notify["env"]["OWNER"] == "${{ github.repository_owner }}"
    assert "issues/${num}/assignees" in notify["run"] and "assignees[]=${OWNER}" in notify["run"]
    assert "gh issue comment" in notify["run"]  # 열린 알림 이슈가 있으면 코멘트만


def test_release_tag_는_main_에서만_돌고_이력과_태그를_받는다(release_wf):
    job = release_wf["jobs"]["tag"]
    assert job["if"] == "github.ref == 'refs/heads/main'"
    checkout = next(s for s in job["steps"] if str(s.get("uses", "")).startswith("actions/checkout"))
    assert checkout["with"]["fetch-depth"] == 0


def test_release_tag_실행이_겹치지_않게_줄_세운다(release_wf):
    assert release_wf["concurrency"] == {"group": "release-tag", "cancel-in-progress": False}


TEAMS_STEP = "Teams 로 새 판 알리기"


def test_Teams_알림은_새_태그를_붙였을_때만_돌고_실패해도_job_을_깨지_않는다(release_wf):
    step = _step(release_wf, TEAMS_STEP)
    assert "steps.tag.outputs.tagged != ''" in step["if"]
    assert step["continue-on-error"] is True
    assert step["env"]["WEBHOOK"] == "${{ secrets.TEAMS_PLUGIN_ALERT_WEBHOOK }}"
    assert step["env"]["TAGGED"] == "${{ steps.tag.outputs.tagged }}"
    # secret 이 비면 건너뛴다
    assert '[ -z "$WEBHOOK" ]' in step["run"] and "exit 0" in step["run"]


def test_Teams_알림은_사용자_입력을_run_에_직접_넣지_않고_JSON_은_jq_로_만든다(release_wf):
    step = _step(release_wf, TEAMS_STEP)
    assert "${{" not in step["run"]  # 모든 값은 env 로 받는다
    assert "jq -n" in step["run"]
    assert "application/vnd.microsoft.card.adaptive" in step["run"]
    assert "https://claude.ai/artifact/XcbPn4JkPkeLGgVKBG4yEi" in step["env"]["GUIDE_URL"]
    assert "/reload-plugins" in step["run"]
    assert "git log --first-parent" in step["run"]


def test_Teams_알림은_이슈_알림_뒤에_있고_태그_단계_출력으로_tagged_를_받는다(release_wf):
    names = [s.get("name") for s in release_wf["jobs"]["tag"]["steps"]]
    assert names.index(TEAMS_STEP) > names.index("버전을 올리고 태그를 붙이고 stable 을 옮기기")
    assert "tagged=" in _script(release_wf)


@pytest.mark.skipif(_BASH is None, reason="bash 가 없으면 스크립트를 돌려 볼 수 없다")
class TestReleaseTagScript:
    """워크플로의 run 스크립트를 실제 git 저장소(원격은 bare 저장소)에서 돌린다."""

    @pytest.fixture
    def env(self, tmp_path, release_wf):
        origin = tmp_path / "origin.git"
        work = tmp_path / "work"
        self._git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
        self._git(tmp_path, "clone", "-q", str(origin), str(work))
        script = _script(release_wf).replace("python3", f'"{Path(sys.executable).as_posix()}"')
        (tmp_path / "run.sh").write_text(script, encoding="utf-8", newline="\n")
        self.tmp, self.origin, self.work = tmp_path, origin, work
        self.output = tmp_path / "gh_output.txt"
        self.output.write_text("", encoding="utf-8")
        return self

    @staticmethod
    def _git(cwd: Path, *args: str) -> str:
        done = subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
            cwd=cwd, check=True, capture_output=True, text=True, encoding="utf-8",
        )
        return done.stdout.strip()

    def commit(self, version: str | None, message: str = "c") -> str:
        pj = self.work / "plugins" / "harness" / ".claude-plugin" / "plugin.json"
        pj.parent.mkdir(parents=True, exist_ok=True)
        if version is not None:
            pj.write_text(json.dumps({"name": "harness", "version": version}), encoding="utf-8", newline="\n")
        (self.work / "f.txt").write_text(message + os.urandom(4).hex(), encoding="utf-8")
        self._git(self.work, "add", "-A")
        self._git(self.work, "commit", "-q", "-m", message)
        self._git(self.work, "push", "-q", "origin", "HEAD:main")
        return self._git(self.work, "rev-parse", "HEAD")

    def run(self, sha: str) -> subprocess.CompletedProcess:
        # Actions 의 checkout 처럼 그 커밋의 작업 트리에서 돈다.
        self._git(self.work, "checkout", "-q", "--detach", sha)
        return subprocess.run(
            [_BASH, str(self.tmp / "run.sh")], cwd=self.work, capture_output=True, text=True,
            encoding="utf-8", env={**os.environ, "GITHUB_SHA": sha, "GITHUB_OUTPUT": str(self.output),
                                   "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@e.com",
                                   "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@e.com"},
            timeout=120,
        )

    def problem(self) -> str:
        for line in self.output.read_text(encoding="utf-8").splitlines():
            if line.startswith("problem="):
                return line[len("problem="):]
        return ""

    def remote_tag(self, name: str) -> str:
        done = subprocess.run(["git", "rev-parse", "-q", "--verify", f"refs/tags/{name}^{{commit}}"],
                              cwd=self.origin, capture_output=True, text=True, encoding="utf-8")
        return done.stdout.strip()

    def remote_main(self) -> str:
        return self._git(self.origin, "rev-parse", "refs/heads/main")

    def start(self, version: str = "0.10.54") -> str:
        """v{version}·stable 이 붙은 배포 상태에서 시작한다. 그 커밋 sha."""
        sha = self.commit(version, f"chore(release): v{version} [skip ci]")
        self._git(self.work, "tag", f"v{version}", sha)
        self._git(self.work, "tag", "-f", "stable", sha)
        self._git(self.work, "push", "-q", "-f", "origin", f"refs/tags/v{version}", "refs/tags/stable")
        return sha

    def merge(self, message: str = "feat: 병합") -> str:
        """PR 병합처럼 plugin.json version 은 그대로 두고 커밋한다. main 끝에서 잇는다."""
        self._git(self.work, "fetch", "-q", "origin")
        self._git(self.work, "checkout", "-q", "--detach", "origin/main")
        return self.commit(None, message)

    def remote_version(self) -> str:
        return json.loads(self._git(self.origin, "show", "main:plugins/harness/.claude-plugin/plugin.json"))["version"]

    def remote_file(self, rel: str) -> str:
        return self._git(self.origin, "show", f"main:{rel}")

    def released(self, version: str) -> str:
        """main 끝이 v{version} 봇 커밋이고 v{version}·stable 이 그 커밋을 가리키는지. 그 커밋 sha."""
        head = self.remote_main()
        assert self.remote_version() == version
        assert self.remote_tag(f"v{version}") == head
        assert self.remote_tag("stable") == head
        msg = self._git(self.origin, "log", "-1", "--format=%s", "main")
        assert msg == f"chore(release): v{version} [skip ci]"
        return head

    def test_병합하면_다음_패치_버전으로_올리고_태그를_붙인다(self, env):
        env.start("0.10.54")
        sha = env.merge()
        done = env.run(sha)
        assert done.returncode == 0, done.stderr
        bot = env.released("0.10.55")
        assert env._git(env.origin, "rev-parse", f"{bot}^") == sha  # 봇 커밋은 병합 커밋 바로 위
        assert env.tagged() == "v0.10.55"

    def test_PR_이_version_을_안_올린_병합마다_다음_패치로_올린다(self, env):
        env.start("0.10.54")
        assert env.run(env.merge()).returncode == 0
        env.released("0.10.55")
        second = env.merge("feat: 두 번째 병합 (#2)")
        assert env.run(second).returncode == 0
        env.released("0.10.56")
        assert env.remote_tag("v0.10.55") != env.remote_tag("v0.10.56")

    def test_가장_큰_태그가_plugin_json_보다_크면_태그_다음으로_올린다(self, env):
        sha = env.commit("0.10.54")
        env._git(env.work, "tag", "v0.10.60", sha)
        env._git(env.work, "push", "-q", "origin", "refs/tags/v0.10.60")
        assert env.run(env.commit(None, "x")).returncode == 0
        env.released("0.10.61")

    def test_version_없는_새_소식_조각에_새_버전을_매기고_있던_조각은_두지_않는다(self, env):
        frag = env.work / "plugins" / "harness" / "console" / "whats_new.d"
        frag.mkdir(parents=True)
        (frag / "1.json").write_text(json.dumps({"version": "0.10.10", "lines": ["옛 조각"]}), encoding="utf-8")
        (frag / "2.json").write_text(json.dumps({"lines": ["새 조각 줄"]}, ensure_ascii=False), encoding="utf-8")
        (frag / "3.json").write_text("{ 깨짐", encoding="utf-8")
        env.start("0.10.54")
        sha = env.merge()
        done = env.run(sha)
        assert done.returncode == 0, done.stderr
        env.released("0.10.55")
        base = "plugins/harness/console/whats_new.d/"
        assert json.loads(env.remote_file(base + "2.json")) == {"version": "0.10.55", "lines": ["새 조각 줄"]}
        assert json.loads(env.remote_file(base + "1.json")) == {"version": "0.10.10", "lines": ["옛 조각"]}
        assert env.remote_file(base + "3.json") == "{ 깨짐"
        assert "새 소식 조각을 못 읽음" in done.stderr
        body = env._git(env.origin, "log", "-1", "--format=%b", "main")
        assert base + "2.json" in body and base + "1.json" not in body

    def test_plugin_json_의_다른_칸과_모양은_그대로_둔다(self, env):
        pj = env.work / "plugins" / "harness" / ".claude-plugin" / "plugin.json"
        pj.parent.mkdir(parents=True)
        pj.write_text('{\n  "name": "harness",\n  "version": "0.10.54",\n  "keywords": ["a", "b"]\n}\n', encoding="utf-8")
        sha = env.commit(None, "x")
        env._git(env.work, "tag", "v0.10.54", sha)
        env._git(env.work, "push", "-q", "origin", "refs/tags/v0.10.54")
        assert env.run(env.merge()).returncode == 0
        assert env.remote_file("plugins/harness/.claude-plugin/plugin.json") == '{\n  "name": "harness",\n  "version": "0.10.55",\n  "keywords": ["a", "b"]\n}'

    def test_같은_커밋에_다시_돌려도_더_올리지_않는다(self, env):
        env.start("0.10.54")
        sha = env.merge()
        assert env.run(sha).returncode == 0
        bot = env.released("0.10.55")
        env.output.write_text("", encoding="utf-8")
        again = env.run(sha)  # 밀린 실행이나 workflow_dispatch: main 끝은 이미 v0.10.55 봇 커밋이다
        assert again.returncode == 0, again.stderr
        assert env.remote_main() == bot and env.remote_tag("v0.10.56") == ""
        assert env.tagged() == "" and env.problem() == ""

    def test_GITHUB_SHA_가_아니라_main_끝을_한_번에_덮는다(self, env):
        env.start("0.10.54")
        first = env.merge("a")
        env.commit(None, "b")  # 이 병합의 실행은 밀려나 돌지 않았다고 본다
        assert env.run(first).returncode == 0
        env.released("0.10.55")
        log = env._git(env.origin, "log", "--first-parent", "--format=%s", "main").splitlines()
        assert log[:3] == ["chore(release): v0.10.55 [skip ci]", "b", "a"]

    def test_태그_push_가_실패했던_봇_커밋은_다시_올리지_않고_태그만_붙인다(self, env):
        env.start("0.10.54")
        env.merge()
        sha = env.commit("0.10.55", "chore(release): v0.10.55 [skip ci]")  # 봇 커밋은 들어갔고 태그는 없다
        done = env.run(sha)
        assert done.returncode == 0, done.stderr
        assert env.remote_main() == sha and env.remote_tag("v0.10.55") == sha and env.remote_tag("stable") == sha
        assert env.tagged() == "v0.10.55"

    def test_태그_없는_버전_뒤에_병합이_있으면_빠진_태그를_보충하고_올린다(self, env):
        env.start("0.10.54")
        bot = env.commit("0.10.55", "chore(release): v0.10.55 [skip ci]")
        later = env.commit(None, "feat: 다음 병합")
        assert env.run(later).returncode == 0
        env.released("0.10.56")
        assert env.remote_tag("v0.10.55") == bot
        assert env.tagged() == "v0.10.55 v0.10.56"

    def test_새_버전_태그가_이미_있으면_올리지_않고_실패한다(self, env):
        sha = env.commit("0.10.54")
        env._git(env.work, "tag", "v0.10.54", sha)
        other = env.commit(None, "x")
        env._git(env.work, "tag", "v0.10.55", sha)  # 이상한 상태: 다음 버전 태그가 이미 있다
        env._git(env.work, "push", "-q", "origin", "--tags")
        done = env.run(other)
        # 가장 큰 태그가 0.10.55 이므로 0.10.56 으로 올린다 — 태그를 덮어쓰지 않는다
        assert done.returncode == 0, done.stderr
        env.released("0.10.56")
        assert env.remote_tag("v0.10.55") == sha

    def test_모양이_틀린_version_은_실패한다(self, env):
        sha = env.commit("latest")
        done = env.run(sha)
        assert done.returncode == 1
        assert env.remote_tag("stable") == "" and env.remote_main() == sha
        assert "version 을 읽지 못했" in env.problem()

    def test_push_가_계속_거절되면_실패하고_사유를_남긴다(self, env):
        env.start("0.10.54")
        sha = env.merge()
        hook = env.origin / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\necho 보호된 브랜치 >&2\nexit 1\n", encoding="utf-8", newline="\n")
        hook.chmod(0o755)
        done = env.run(sha)
        assert done.returncode == 1
        assert "push 하지 못했다" in env.problem()
        assert env.remote_main() == sha and env.remote_tag("v0.10.55") == ""
        # 거절된 시도의 로컬 태그는 지운다(다음 시도가 새 main 끝 위에 다시 만든다)
        assert env._git(env.work, "tag", "--list", "v0.10.55") == ""
        assert env.tagged() == ""

    def test_봇_커밋과_태그는_한_번의_atomic_push_로_올린다(self, env, release_wf):
        script = _script(release_wf)
        assert 'git push --atomic origin HEAD:refs/heads/main "refs/tags/v$version"' in script
        assert 'git push origin "HEAD:refs/heads/main"' not in script  # 커밋만 따로 올리는 길이 없다

    def test_한_번_거절되면_로컬_태그를_지우고_다시_올린다(self, env):
        env.start("0.10.54")
        sha = env.merge()
        # 첫 push 만 거절한다(main 이 그 사이 움직인 경우와 같은 길). 로컬 태그를 안 지우면 다시 만들 때 실패한다.
        flag = env.tmp / "once"
        hook = env.origin / "hooks" / "pre-receive"
        hook.write_text(
            f'#!/bin/sh\nif [ ! -e "{flag.as_posix()}" ]; then touch "{flag.as_posix()}"; exit 1; fi\nexit 0\n',
            encoding="utf-8", newline="\n")
        hook.chmod(0o755)
        done = env.run(sha)
        assert done.returncode == 0, done.stderr
        assert "다시 받아서 한다(1/3)" in done.stdout
        bot = env.released("0.10.55")
        assert env._git(env.origin, "rev-parse", f"{bot}^") == sha
        assert env.tagged() == "v0.10.55"

    def test_stable_이_조상이_아니면_옮기지_않고_사유를_남긴다(self, env):
        sha = env.start("0.10.54")
        sha = env.merge()
        env._git(env.work, "checkout", "-q", "--orphan", "other")
        env._git(env.work, "commit", "-q", "--allow-empty", "-m", "다른 뿌리")
        env._git(env.work, "tag", "-f", "stable")
        env._git(env.work, "push", "-q", "-f", "origin", "refs/tags/stable")
        done = env.run(sha)
        assert done.returncode == 0, done.stderr
        assert env.remote_version() == "0.10.55" and env.remote_tag("v0.10.55") == env.remote_main()
        assert "조상이 아니라 옮기지 않았다" in env.problem()

    def test_plugin_json_version_에_태그가_하나도_없으면_그_버전을_태그로_붙인다(self, env):
        sha = env.commit("0.10.54")
        assert env.run(sha).returncode == 0
        assert env.remote_main() == sha and env.remote_tag("v0.10.54") == sha and env.remote_tag("stable") == sha

    def test_정상이면_알림_사유를_남기지_않는다(self, env):
        env.start("0.10.54")
        sha = env.merge()
        assert env.run(sha).returncode == 0
        assert env.problem() == ""

    def tagged(self) -> str:
        found = ""
        for line in self.output.read_text(encoding="utf-8").splitlines():
            if line.startswith("tagged="):
                found = line[len("tagged="):]
        return found

    def _teams_script(self, release_wf, curl_body: str) -> Path:
        """Teams 단계의 run 을 파일로 쓰고, curl 을 대신할 셸 함수 파일(BASH_ENV 로 읽힌다)을 만든다."""
        script = _step(release_wf, TEAMS_STEP)["run"]
        (self.tmp / "teams.sh").write_bytes(script.encode("utf-8"))
        fake = self.tmp / "fake_curl.sh"
        fake.write_bytes(("curl() {\n" + curl_body + "\n}\n").encode("utf-8"))
        return fake

    def _teams(self, fake: Path, **env_vars) -> subprocess.CompletedProcess:
        return subprocess.run(
            [_BASH, str(self.tmp / "teams.sh")], cwd=self.work, capture_output=True, text=True, encoding="utf-8",
            env={**os.environ, "BASH_ENV": fake.as_posix(), "RUN_URL": "https://example.com/run",
                 "GUIDE_URL": "https://claude.ai/artifact/XcbPn4JkPkeLGgVKBG4yEi", **env_vars},
            timeout=120)

    @pytest.mark.skipif(shutil.which("jq") is None, reason="jq 가 없으면 카드를 만들어 볼 수 없다")
    def test_Teams_카드에_새_판과_직전_태그_이후_병합_목록이_담긴다(self, env, release_wf):
        env.start("0.10.53")
        assert env.run(env.merge("release (#10)")).returncode == 0  # v0.10.54 봇 커밋
        env.merge("feat: 첫 변경 (#12)")
        last = env.commit(None, "fix: 둘째 변경 (#13)")
        assert env.run(last).returncode == 0  # v0.10.55 봇 커밋
        env._git(env.work, "fetch", "-q", "--tags", "origin")
        # 가짜 curl(셸 함수)은 --data @payload.json 의 파일을 그대로 복사한다.
        fake = env._teams_script(
            release_wf, 'while [ $# -gt 0 ]; do case "$1" in @*) cp "${1#@}" "$CAPTURE";; esac; shift; done')
        capture = env.tmp / "captured.json"

        done = env._teams(fake, TAGGED="v0.10.55", WEBHOOK="", CAPTURE=str(capture))  # secret 이 없으면 보내지 않는다
        assert done.returncode == 0 and not capture.exists()

        done = env._teams(fake, TAGGED="v0.10.55", WEBHOOK="https://example.com/hook", CAPTURE=str(capture))
        assert done.returncode == 0, done.stderr
        assert capture.exists(), done.stdout + done.stderr
        card = json.loads(capture.read_text(encoding="utf-8"))
        joined = "\n".join(b["text"] for b in card["attachments"][0]["content"]["body"])
        assert "하네스 v0.10.55 배포됨" in joined
        assert "v0.10.54" in joined  # 직전 태그
        assert "feat: 첫 변경 (#12)" in joined and "fix: 둘째 변경 (#13)" in joined
        assert "release (#10)" not in joined  # 직전 태그 이전은 담지 않는다
        assert "chore(release)" not in joined  # 봇 커밋은 병합 목록에서 뺀다
        assert "/reload-plugins" in joined

    @pytest.mark.skipif(shutil.which("jq") is None, reason="jq 가 없으면 카드를 만들어 볼 수 없다")
    def test_Teams_전송이_실패해도_경고만_남기고_성공으로_끝난다(self, env, release_wf):
        env.start("0.10.53")
        assert env.run(env.merge()).returncode == 0
        fake = env._teams_script(release_wf, "return 22")
        done = env._teams(fake, TAGGED="v0.10.54", WEBHOOK="https://example.com/hook")
        assert done.returncode == 0
        assert "::warning" in done.stdout
