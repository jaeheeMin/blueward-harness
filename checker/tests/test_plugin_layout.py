"""harness 플러그인의 레이아웃이 이슈 #37 이 요구하는 모양을 갖췄는지 검증한다.

`doc-guard` 플러그인을 `harness` 로 이름을 바꾸고, 협업 Skill·규칙·훅을
플러그인 안으로 옮긴 뒤 생긴 새 계약을 지킨다.

- 플러그인 이름이 실제로 `harness` 로 바뀌었는가 (`plugin.json`, `marketplace.json`)
- `hooks.json` 이 유효한 JSON 이고, 네 훅이 모두 등록되어 있으며, 각 훅이 가리키는
  파일이 실제로 존재하는가
- Skill 넷(`start`, `deliver`, `wrapup`, `scaffold`)이 모두 있고 frontmatter 에
  `name:` 이 있는가
- Skill 이 규칙 문서를 저장소 루트 기준 경로(`rules/xxx.md`)로 참조하고 있지
  않은가 — 설치된 플러그인은 저장소 루트가 아니므로 그런 경로는 항상 깨진다
- 훅 스크립트에 특정 저장소 이름이 하드코딩되어 있지 않은가
"""
from __future__ import annotations

import base64
import json
import re
import shutil
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
PLUGIN_ROOT = REPO_ROOT / "plugins" / "harness"


def test_플러그인_이름이_harness_다():
    plugin_json = json.loads(
        (PLUGIN_ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")
    )
    assert plugin_json["name"] == "harness"


def test_마켓플레이스_항목이_harness_를_가리킨다():
    marketplace = json.loads(
        (REPO_ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8")
    )
    entries = [p for p in marketplace["plugins"] if p["name"] == "harness"]
    assert len(entries) == 1
    assert entries[0]["source"] == "./plugins/harness"


HOOK_MATCHERS = {
    "Write|Edit",
    "Write|Edit|NotebookEdit",  # #601 서브에이전트 편집 직전 해시

    "Bash|PowerShell",
    "Agent|Task",
    "mcp__.*",  # #1164 community_adt_guard: official_only 프로젝트의 커뮤니티 ADT MCP 도구
    "mcp__.*__(setObjectSource|renamePreview|renameExecute|extractMethodPreview|extractMethodExecute|createObject"
    "|deleteObject|activateObjects|activateByName|createTransport|transportRelease|transportDelete"
    "|publishServiceBinding|unPublishServiceBinding|deployUi5App|undeployUi5App|publishBusinessCatalog|runClass|gitPullRepo|pushRepo|tableContents|runQuery|abap_.*)",
}


POST_HOOK_MATCHERS = {
    "mcp__.*__(setObjectSource|createObject|deleteObject|activateObjects|activateByName|inactiveObjects|abap_object_create|abap_object_edit_file|abap_object_activate)",
    "Write|Edit|NotebookEdit",  # #601 서브에이전트 편집 기록
    "Agent|Task",  # #601 경고를 메인 세션에 전달
}


def _hook_file_refs(hooks_json: dict) -> list[str]:
    """hooks.json 의 모든 command 문자열에서 `hooks/<파일>` 참조를 뽑는다."""
    refs: list[str] = []
    for entries in hooks_json["hooks"].values():
        for entry in entries:
            for hook in entry["hooks"]:
                if "/console/" in hook["command"]:  # 웹 콘솔 훅은 hooks/ 밖이다(#558, test_web_console.py 가 본다)
                    continue
                match = re.search(r"hooks/([A-Za-z0-9_.\-]+)", hook["command"])
                assert match, f"훅 command 에서 파일을 못 찾았다: {hook['command']}"
                refs.append(match.group(1))
    return refs


def test_hooks_json_이_유효하고_네_훅을_모두_담고_있다():
    hooks_json = json.loads((PLUGIN_ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))

    refs = _hook_file_refs(hooks_json)
    assert set(refs) == {
        "pre_write_guard.py",
        "pre-bash-git-guard.sh",
        "session-start-sync.sh",
        "stop-deliver.sh",
        "mcp_source_guard.py",
        "agent_delegation_guard.py",
        "mcp_activation_tracker.py",
        "update_notice.py",
        "pr_table_notice.py",
        "subagent_edit_guard.py",  # #601
        "adt-check-deadline.sh",  # #1102 adt_vscode_check.py 를 기한 안에 돌리는 감싸개(#1154)
        "community_adt_guard.py",  # #1164 official_only 프로젝트에서 커뮤니티 ADT MCP 도구 막기
    }

    # 각 훅이 가리키는 파일이 실제로 플러그인 안에 있어야 한다.
    for ref in refs:
        assert (PLUGIN_ROOT / "hooks" / ref).is_file(), f"{ref} 가 없다"

    events = hooks_json["hooks"]
    assert "PreToolUse" in events
    assert "SessionStart" in events
    assert "Stop" in events
    # #314: 옛 판 안내는 UserPromptSubmit, 짧은 타임아웃, 실패해도 프롬프트를 막지 않는다.
    notice = events["UserPromptSubmit"][0]["hooks"][0]
    assert notice["timeout"] <= 10
    assert notice["async"] is True  # 프롬프트를 늦추지 않는다. 안내는 다음 턴에 Claude 에게 간다.
    assert notice["command"].rstrip().endswith("|| exit 0")
    # #389: 뒤에서 만든 PR 표는 같은 턴에 컨텍스트에 들어가야 하므로 async 가 아니다.
    pr_table = events["UserPromptSubmit"][1]["hooks"][0]
    assert "pr_table_notice.py" in pr_table["command"]
    assert pr_table["timeout"] == 30  # #768: 바쁜 PC 에서 uv 기동만 2~3초라 10초를 넘긴 적이 있다
    assert "async" not in pr_table
    assert pr_table["command"].rstrip().endswith("|| exit 0")

    # 웹 콘솔 훅(console/hook_post.py: AskUserQuestion, *)은 기존 command 훅 매처와 따로 본다(#558)
    pre_matchers = {entry["matcher"] for entry in events["PreToolUse"] if "/console/" not in entry["hooks"][0]["command"]}
    assert pre_matchers == HOOK_MATCHERS

    # #190: 활성화 기록 훅은 PostToolUse 한 곳에 둔다.
    post_matchers = {entry["matcher"] for entry in events["PostToolUse"] if "/console/" not in entry["hooks"][0]["command"]}
    assert post_matchers == POST_HOOK_MATCHERS


_MCP_SERVERS = ["abap-adt", "abap-adt-z5u", "abap-adt-z5u-dev"]
_MCP_SOURCE_GUARD_TOOL_NAMES = [
    "setObjectSource",
    "renamePreview",
    "renameExecute",
    "extractMethodPreview",
    "extractMethodExecute",
    "createObject",
]


def _mcp_source_guard_matcher() -> str:
    hooks_json = json.loads((PLUGIN_ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    matchers = [
        entry["matcher"]
        for entry in hooks_json["hooks"]["PreToolUse"]
        for hook in entry["hooks"]
        if "mcp_source_guard.py" in hook.get("command", "")
    ]
    assert len(matchers) == 1
    return matchers[0]


@pytest.mark.parametrize("server", _MCP_SERVERS)
@pytest.mark.parametrize("tool_name", _MCP_SOURCE_GUARD_TOOL_NAMES)
def test_mcp_source_guard_매처가_세_서버의_여섯_도구를_모두_잡는다(server, tool_name):
    """#61: rename*, extractMethod*, createObject 를 세 ADT 서버 이름 어디서 불러도
    `mcp_source_guard.py` 매처가 잡아야 한다."""
    matcher = _mcp_source_guard_matcher()
    assert re.fullmatch(matcher, f"mcp__{server}__{tool_name}")


@pytest.mark.parametrize(
    "tool_name", ["renameEvaluate", "validateNewObject", "extractMethodEvaluate", "getObjectSource"]
)
def test_mcp_source_guard_매처는_다루지_않는_도구를_잡지_않는다(tool_name):
    """#61: 이름이 비슷한 관련 없는 도구(예: renameEvaluate)까지 잡아 불필요하게
    막지 않는다."""
    matcher = _mcp_source_guard_matcher()
    assert not re.fullmatch(matcher, f"mcp__abap-adt-z5u__{tool_name}")


@pytest.mark.parametrize("name", ["start", "deliver", "wrapup", "handoff", "scaffold", "srs", "spec", "manual", "cts", "role", "unittest", "sync"])
def test_스킬이_있고_frontmatter_에_name_이_있다(name):
    skill_md = PLUGIN_ROOT / "skills" / name / "SKILL.md"
    assert skill_md.is_file(), f"{skill_md} 가 없다"

    text = skill_md.read_text(encoding="utf-8")
    assert text.startswith("---"), "frontmatter 로 시작하지 않는다"
    frontmatter = text.split("---", 2)[1]
    assert re.search(r"^name:\s*\S+", frontmatter, re.MULTILINE), "name: 이 없다"


@pytest.mark.parametrize("name", ["start", "deliver", "wrapup", "handoff", "srs", "spec", "manual", "cts", "role", "unittest", "sync"])
def test_스킬이_저장소_루트_기준_규칙_경로를_쓰지_않는다(name):
    """설치된 플러그인은 저장소 루트가 아니므로 `rules/xxx.md` 처럼 곧바로 쓴
    경로는 항상 깨진다. 스킬의 base directory 에서 상대 경로(`../../rules/`)로
    참조해야 한다."""
    skill_md = PLUGIN_ROOT / "skills" / name / "SKILL.md"
    text = skill_md.read_text(encoding="utf-8")

    broken = []
    for match in re.finditer(r"rules/[a-zA-Z][a-zA-Z\-]*\.md", text):
        prefix = text[max(0, match.start() - 6) : match.start()]
        if prefix != "../../":
            broken.append(text[max(0, match.start() - 20) : match.end()])

    assert not broken, f"{skill_md} 에 저장소 루트 기준 rules/ 경로가 남아 있다: {broken}"


def test_공통_개발_규칙_문서에_CR_001부터_009까지_있다():
    """#53 — common.md 가 CR-001 ~ CR-009 아홉 개 헤딩을 모두 가지고 있는가."""
    common_md = PLUGIN_ROOT / "conventions" / "common.md"
    assert common_md.is_file(), f"{common_md} 가 없다"

    text = common_md.read_text(encoding="utf-8")
    for n in range(1, 10):
        assert re.search(rf"^## CR-{n:03d}\b", text, re.MULTILINE), f"CR-{n:03d} 헤딩이 없다"


@pytest.mark.parametrize(
    "sh_name",
    ["pre-bash-git-guard.sh", "session-start-sync.sh", "stop-deliver.sh", "adt-check-deadline.sh"],
)
def test_훅_스크립트에_저장소_이름이_하드코딩되어_있지_않다(sh_name):
    text = (PLUGIN_ROOT / "hooks" / sh_name).read_text(encoding="utf-8")
    assert "doc-guard-unfinished" not in text
    assert "sap-unfinished" not in text


# --- push 가드 훅이 실제로 동작하는지 -----------------------------------

def _find_bash() -> str | None:
    """훅을 돌릴 진짜 bash 를 찾는다.

    Windows 에서는 PATH 에서 `System32\bash.exe`(WSL 실행기)가 먼저 잡히곤 한다. 리눅스
    배포판이 없는 곳에서는 이것이 JSON 대신 안내 문구를 내므로 훅 검사에 쓸 수 없다.
    Claude Code 가 Windows 에서 훅을 돌리는 Git Bash 를 먼저 찾는다.
    """
    if os.name == "nt":
        for candidate in (
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "bin" / "bash.exe",
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Git" / "bin" / "bash.exe",
        ):
            if candidate.is_file():
                return str(candidate)
        found = shutil.which("bash")
        if found and "system32" not in found.lower():
            return found
        return None
    return shutil.which("bash")


_BASH = _find_bash()
_HAS_BASH = _BASH is not None
_HAS_JQ = shutil.which("jq") is not None


_DEFAULT_FAKE_PRS = "5=me,51=me,100=me,123=me,200=me"


def _run_guard(
    command: str, env: dict | None = None, cwd: str | None = None
) -> tuple[int, dict | None]:
    payload_obj = {"tool_name": "Bash", "tool_input": {"command": command}}
    if cwd is not None:
        payload_obj["cwd"] = cwd
    payload = json.dumps(payload_obj)
    # 기존 merge 테스트가 쓰는 PR 번호는 내 PR 로 등록해 둔다(#150). 가짜 gh 는 등록 안 된 번호에 실패한다.
    full_env = {**os.environ, "FAKE_GH_AUTHORS": _DEFAULT_FAKE_PRS, **(env or {})}
    done = subprocess.run(
        [_BASH, str(PLUGIN_ROOT / "hooks" / "pre-bash-git-guard.sh")],
        input=payload,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=full_env,
        timeout=180,
    )
    out = json.loads(done.stdout) if done.stdout.strip() else None
    return done.returncode, out


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
@pytest.mark.skipif(not _HAS_JQ, reason="jq 가 없으면 훅이 모든 git 명령을 거부한다")
def test_선언_없는_push_는_막는다(tmp_path):
    # 진짜 gh 를 부르지 않도록 가짜 gh 와 임시 저장소에서 돌린다(#264).
    env, repo = _chain_env(tmp_path)
    code, out = _run_guard("git push origin HEAD", env=env, cwd=repo)
    assert code == 0
    assert out is not None
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
@pytest.mark.skipif(not _HAS_JQ, reason="jq 가 없으면 훅이 모든 git 명령을 거부한다")
def test_DELIVER_선언이_있으면_통과시킨다(tmp_path):
    # #150: 푸시 브랜치의 PR 작성자를 gh 로 확인하므로 가짜 gh(열린 PR 없음)를 쓴다.
    bin_dir = tmp_path / "gh-bin"
    bin_dir.mkdir()
    _add_fake_gh(bin_dir)
    # CI 체크아웃은 detached HEAD 라 푸시 브랜치를 못 정해 검사 불능이 된다. 브랜치에 선 저장소에서 돌린다.
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", "-b", "feat/1-work", str(repo)], check=True)
    code, out = _run_guard(
        "DELIVER=1 git push -u origin HEAD",
        env={"PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}"},
        cwd=str(repo),
    )
    assert code == 0
    assert out is None


# --- 묶인 push·commit 도 조각마다 판정한다(#264) ----------------------------
#
# 예전에는 명령에서 처음 나오는 git 하위 명령만 봐서 `git status && git push` 의 push 가
# 가드를 지나갔다. 진짜 gh 는 부르지 않도록 가짜 gh 를 PATH 앞에 둔다.


def _chain_env(tmp_path: Path, branch: str = "feat/1-work") -> tuple[dict, str]:
    bin_dir = tmp_path / "gh-bin"
    bin_dir.mkdir()
    _add_fake_gh(bin_dir)
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", "-b", branch, str(repo)], check=True)
    return {"PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}"}, str(repo)


def _denied(out: dict | None) -> bool:
    return out is not None and out["hookSpecificOutput"]["permissionDecision"] == "deny"


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
@pytest.mark.skipif(not _HAS_JQ, reason="jq 가 없으면 훅이 모든 git 명령을 거부한다")
@pytest.mark.parametrize(
    "command",
    [
        "git push origin feat/x",
        "git status && git push origin feat/x",
        "git add x; git push origin feat/x",
        "git fetch || git push origin feat/x",
        "git log | git push origin feat/x",
        "git status\ngit push origin feat/x",
        "echo hi && git -C . push origin feat/x",
        "(git status; git push origin feat/x)",
        'bash -c "git push origin feat/x"',
    ],
)
def test_선언_없는_푸시는_다른_명령과_묶여도_막는다(tmp_path, command):
    env, repo = _chain_env(tmp_path)
    code, out = _run_guard(command, env=env, cwd=repo)
    assert code == 0
    assert _denied(out)
    assert "/harness:deliver" in out["hookSpecificOutput"]["permissionDecisionReason"]


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
@pytest.mark.skipif(not _HAS_JQ, reason="jq 가 없으면 훅이 모든 git 명령을 거부한다")
@pytest.mark.parametrize(
    "command",
    [
        "git status && git push --force origin feat/x",
        "git add x; git push -f origin feat/x",
        "DELIVER=1 git status && git push -uf origin feat/x",
        "git fetch || git push origin feat/x --force",
        "DELIVER=1 git push --force origin feat/x",
    ],
)
def test_묶인_강제_푸시는_선언이_있어도_막는다(tmp_path, command):
    env, repo = _chain_env(tmp_path)
    code, out = _run_guard(command, env=env, cwd=repo)
    assert code == 0
    assert _denied(out)
    assert "--force" in out["hookSpecificOutput"]["permissionDecisionReason"]


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
@pytest.mark.skipif(not _HAS_JQ, reason="jq 가 없으면 훅이 모든 git 명령을 거부한다")
def test_main_푸시도_묶이면_선언_없이는_막는다(tmp_path):
    env, repo = _chain_env(tmp_path)
    code, out = _run_guard("git status && git push origin main", env=env, cwd=repo)
    assert code == 0
    assert _denied(out)


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
@pytest.mark.skipif(not _HAS_JQ, reason="jq 가 없으면 훅이 모든 git 명령을 거부한다")
@pytest.mark.parametrize(
    "command",
    [
        'gh issue create --title "git push 가 묶이면 샌다" --body "git push origin x"',
        'git commit -m "git push 고침"',
        "git log --grep push",
        "git status && git log --oneline",
        "echo 'git push origin x'",
        "git status <<'EOF'\ngit push origin x\nEOF",
    ],
)
def test_따옴표_안의_push_글자는_푸시로_읽지_않는다(tmp_path, command):
    env, repo = _chain_env(tmp_path)
    code, out = _run_guard(command, env=env, cwd=repo)
    assert code == 0
    assert out is None


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
@pytest.mark.skipif(not _HAS_JQ, reason="jq 가 없으면 훅이 모든 git 명령을 거부한다")
@pytest.mark.parametrize(
    "command",
    [
        "DELIVER=1 git push -u origin HEAD",
        "DELIVER=1 git push --force-with-lease origin HEAD",
        "DELIVER=1 git status && git push -u origin HEAD",
    ],
)
def test_deliver_흐름의_푸시는_계속_통과한다(tmp_path, command):
    env, repo = _chain_env(tmp_path)
    code, out = _run_guard(command, env=env, cwd=repo)
    assert code == 0
    assert out is None


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
@pytest.mark.skipif(not _HAS_JQ, reason="jq 가 없으면 훅이 모든 git 명령을 거부한다")
def test_main_에서의_커밋은_다른_git_명령과_묶여도_막는다(tmp_path):
    env, repo = _chain_env(tmp_path, branch="main")
    code, out = _run_guard('git status && git commit -m "x"', env=env, cwd=repo)
    assert code == 0
    assert _denied(out)
    assert "main" in out["hookSpecificOutput"]["permissionDecisionReason"]


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
@pytest.mark.skipif(not _HAS_JQ, reason="jq 가 없으면 훅이 모든 git 명령을 거부한다")
@pytest.mark.parametrize(
    "command",
    [
        '"git" push origin feat/x',
        'git "push" origin feat/x',
        "git 'push' origin feat/x",
        "echo `git push origin feat/x`",
        'echo "$(git push origin feat/x)"',
        "{ git status; git push origin feat/x; }",
        "DELIVER=10 git push origin feat/x",
        "DELIVER=1foo git push origin feat/x",
    ],
)
def test_따옴표나_역따옴표로_감춘_푸시와_가짜_선언도_막는다(tmp_path, command):
    env, repo = _chain_env(tmp_path)
    code, out = _run_guard(command, env=env, cwd=repo)
    assert code == 0
    assert _denied(out)


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
@pytest.mark.skipif(not _HAS_JQ, reason="jq 가 없으면 훅이 모든 git 명령을 거부한다")
@pytest.mark.parametrize(
    "command",
    [
        'bash -c "git push origin feat/x"',
        "echo don't && git push origin feat/x",
        "DELIVER=1 bash -c 'git push origin feat/x'",
    ],
)
def test_따옴표를_해석할_수_없으면_검사_불능으로_이유를_밝혀_막는다(tmp_path, command):
    env, repo = _chain_env(tmp_path)
    code, out = _run_guard(command, env=env, cwd=repo)
    assert code == 0
    assert _denied(out)
    reason = out["hookSpecificOutput"]["permissionDecisionReason"]
    assert "검사 불능" in reason and "따옴표를 해석할 수 없어" in reason and "다음:" in reason


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
@pytest.mark.skipif(not _HAS_JQ, reason="jq 가 없으면 훅이 모든 git 명령을 거부한다")
@pytest.mark.parametrize(
    "command",
    [
        "git stash push",
        "git stash push -m wip",
        "git remote set-url --push origin https://example.com/a/b.git",
        "git config push.default current",
        "git log --grep=push",
        "git log --grep push --oneline",
        'git log --grep="a\\"b" | grep push',
        "git log --grep=push --author=O'Brien",
        "git log --author=\"O'Brien\" --grep=push",
        "git log --grep=\"it's\" | grep push",
        'git commit -m "git push 고침"',
        'git commit -m "$(cat <<\'EOF\'\nfix: git push guard\n\nbody mentions push and git\nEOF\n)"',
        "git status | grep push",
        "cat .git/config | grep push",
        "echo 'git push origin x'",
        'gh issue create --title "git push 가 샌다" --body "git push origin x"',
        "git status <<'EOF'\ngit push origin x\nEOF",
        "ls -la",
    ],
)
def test_일상_명령은_push_낱말이_있어도_막지_않는다(tmp_path, command):
    env, repo = _chain_env(tmp_path)
    code, out = _run_guard(command, env=env, cwd=repo)
    assert code == 0
    assert out is None


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
@pytest.mark.skipif(not _HAS_JQ, reason="jq 가 없으면 훅이 모든 git 명령을 거부한다")
@pytest.mark.parametrize(
    "command, scanned",
    [
        ("ls -la", False),
        ("echo hello && cat README.md | head", False),
        ("git status && git log --oneline", False),  # 따옴표 없는 단순 명령은 awk 없이 bash 로 나눈다
        ('git log --grep="x"', True),
        ("bash -c 'ls'", True),
    ],
)
def test_스캔은_필요할_때만_awk_를_부른다(tmp_path, command, scanned):
    # bash -x 의 실행 추적에 awk 호출이 남는지 본다(msys 는 /usr/bin 이 PATH 앞이라 가짜 awk 를 못 끼운다).
    env, repo = _chain_env(tmp_path)
    payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": repo})
    done = subprocess.run(
        [_BASH, "-x", str(PLUGIN_ROOT / "hooks" / "pre-bash-git-guard.sh")],
        input=payload, capture_output=True, text=True, encoding="utf-8", errors="replace",
        env={**os.environ, **env}, timeout=180,
    )
    assert done.returncode == 0
    assert done.stdout.strip() == ""
    called = any(re.match(r"\++ awk ", line) for line in done.stderr.splitlines())
    assert called is scanned


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
@pytest.mark.skipif(not _HAS_JQ, reason="jq 가 없으면 훅이 모든 git 명령을 거부한다")
def test_awk_없이_나눈_단순_명령도_묶인_푸시를_막는다(tmp_path):
    # 따옴표 없는 단순 명령은 awk 없이 bash 치환으로 나눈다. 그 경로에서도 묶인 푸시를 잡는다.
    env, repo = _chain_env(tmp_path)
    for command in ("git status && git push origin feat/x", "git add x; git push origin feat/x", "git log | git push origin feat/x"):
        code, out = _run_guard(command, env=env, cwd=repo)
        assert code == 0
        assert _denied(out)


@pytest.mark.xfail(reason="알려진 한계: 변수로 하위 명령을 감춘 형태는 알아채지 못한다. 최종 방어선은 pre-push 와 브랜치 보호", strict=True)
@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
@pytest.mark.skipif(not _HAS_JQ, reason="jq 가 없으면 훅이 모든 git 명령을 거부한다")
def test_알려진_한계_변수로_감춘_하위_명령(tmp_path):
    env, repo = _chain_env(tmp_path)
    code, out = _run_guard("x=push; git $x origin feat/x", env=env, cwd=repo)
    assert _denied(out)


@pytest.mark.xfail(reason="알려진 한계: 따옴표 밖에 git·push 낱말이 따로 있으면 푸시로 읽어 막는다(echo git push)", strict=True)
@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
@pytest.mark.skipif(not _HAS_JQ, reason="jq 가 없으면 훅이 모든 git 명령을 거부한다")
def test_알려진_한계_따옴표_없는_echo_는_푸시로_오인한다(tmp_path):
    env, repo = _chain_env(tmp_path)
    code, out = _run_guard("echo git push", env=env, cwd=repo)
    assert out is None


# --- gh pr merge 가드(#49) ---------------------------------------------------
#
# 여기서는 실제 gh api 를 부르지 않는다(네트워크 필요). PR 번호와 저장소를
# 명령 자체에서 뽑을 수 있는 형태(`-R owner/repo` + 숫자 PR)로 줘서 `gh pr
# view` 호출 없이 곧장 판정 로직 호출로 넘어가게 하고, `DOC_GUARD_ENGINE` 을
# 존재하지 않는 경로로 줘 판정 로직 자체를 받지 못하게 만든다. CLAUDE.md
# 원칙 7 — 판정 불가는 통과가 아니라 거부다.

_HAS_UVX = shutil.which("uvx") is not None
_HAS_GH = shutil.which("gh") is not None


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
@pytest.mark.skipif(not _HAS_JQ, reason="jq 가 없으면 훅이 모든 git/gh 명령을 거부한다")
@pytest.mark.skipif(not _HAS_UVX, reason="uvx 가 없으면 이 경로를 재현할 수 없다")
@pytest.mark.skipif(not _HAS_GH, reason="gh 가 없으면 이 경로를 재현할 수 없다")
def test_gh_pr_merge_는_판정_엔진을_못_받으면_거부한다(tmp_path):
    missing_engine = str(tmp_path / "존재하지-않는-엔진-경로")
    code, out = _run_guard(
        "gh pr merge 123 -R owner/repo",
        env={"DOC_GUARD_ENGINE": missing_engine},
    )
    assert code == 0
    assert out is not None
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    reason = out["hookSpecificOutput"]["permissionDecisionReason"]
    assert "확인되지 않는 상태로 통과시키지 않습니다" in reason or "확인하지 못해" in reason


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
@pytest.mark.skipif(not _HAS_JQ, reason="jq 가 없으면 훅이 모든 git/gh 명령을 거부한다")
def test_gh_pr_가_아닌_명령은_영향을_받지_않는다():
    """`gh` 로 시작하지만 `pr merge` 가 아닌 명령은 이 검사를 타지 않는다."""
    code, out = _run_guard("gh pr view 123 -R owner/repo")
    assert code == 0
    assert out is None


# --- gh pr merge 가드가 엔진 빌드 로그(stderr)에 흔들리지 않는지(#63) ---------
#
# uv 가 캐시 없이 엔진을 새로 빌드하면 "Building doc-guard-checker ...",
# "Installed N packages ..." 같은 진행 로그를 stderr 로 낸다. 예전에는 훅이
# `2>&1` 로 stdout 과 합쳐 받아, 판정 자체는 정상(종료코드 0, SRS 변경 없음)인데도
# 그 로그가 JSON 앞에 섞여 jq 해석이 실패해 "확인하지 못해 merge 를 막습니다" 로
# 잘못 거절했다. 여기서는 진짜 uvx 를 부르지 않고, PATH 맨 앞에 그 상황을 흉내
# 내는 가짜 uvx 스크립트를 두어 재현한다 — 네트워크나 실제 엔진 빌드가 필요 없다.


def _fake_uvx_prelude() -> str:
    """가짜 uvx 스크립트 첫머리. 호출을 기록하고 merge_command 는 진짜 모듈로 보낸다(#101).

    merge 가드는 uvx 를 세 종류로 부른다(명령 분해, SRS 승인, 사람 병합 경로).
    분해 호출만 진짜 checker.merge_command 로 넘겨 훅과의 연동까지 실제로
    확인하고, 나머지는 각 가짜가 미리 정한 답을 낸다. PYTHONPATH 는
    `_run_guard_with_fake_uvx` 가 준다.
    """
    py = Path(sys.executable).as_posix()
    return (
        "#!/usr/bin/env bash\n"
        'echo "$*" >> "${FAKE_UVX_LOG:-/dev/null}"\n'
        'case "$*" in\n'
        f"  *checker.merge_command*--mutations*) exec '{py}' -m checker.merge_command --mutations ;;\n"
        f"  *checker.merge_command*) exec '{py}' -m checker.merge_command ;;\n"
        # 병합 순서 검사(#370). 기본은 "앞 PR 없음". FAKE_PRQ_B64/FAKE_PRQ_RC 로 시나리오를 정한다.
        "  *checker.pr_queue*)\n"
        '    if [ -n "${FAKE_PRQ_B64:-}" ]; then printf \'%s\' "$FAKE_PRQ_B64" | base64 -d; exit "${FAKE_PRQ_RC:-0}"; fi\n'
        '    printf \'%s\' \'{"status":"ok","pr":0,"before":[]}\'; exit 0 ;;\n'
        "esac\n"
    )


@pytest.fixture()
def fake_uvx(tmp_path):
    """PATH 맨 앞에 둘 가짜 `uvx` 실행 파일을 만드는 헬퍼를 돌려준다.

    반환값은 `(stdout, stderr, exit_code) -> bin_dir` 함수다. bin_dir 을
    `_run_guard` 의 PATH 맨 앞에 붙이면, 훅이 부르는 `uvx` 가 진짜 대신 이
    스크립트로 간다. 인자는 무엇이 오든 무시하고 미리 정한 내용만 낸다.
    """
    bin_dir = tmp_path / "fake-bin"
    bin_dir.mkdir()

    def _make(stdout: str, stderr: str = "", exit_code: int = 0) -> Path:
        script = bin_dir / "uvx"
        # base64 로 내용을 담아 셸 이스케이프(따옴표·한글) 문제를 피한다.
        out_b64 = base64.b64encode(stdout.encode("utf-8")).decode("ascii")
        err_b64 = base64.b64encode(stderr.encode("utf-8")).decode("ascii")
        script.write_text(
            _fake_uvx_prelude()
            + f"printf '%s' '{err_b64}' | base64 -d >&2\n"
            f"printf '%s' '{out_b64}' | base64 -d\n"
            f"exit {exit_code}\n",
            encoding="utf-8",
            newline="\n",
        )
        script.chmod(0o755)
        _add_fake_gh(bin_dir)
        return bin_dir

    return _make


def _run_guard_with_fake_uvx(
    command: str, fake_uvx_dir: Path, extra_env: dict | None = None
) -> tuple[int, dict | None]:
    fake_path = f"{fake_uvx_dir}{os.pathsep}{os.environ.get('PATH', '')}"
    return _run_guard(
        command,
        env={"PATH": fake_path, "PYTHONPATH": str(REPO_ROOT), **(extra_env or {})},
    )


_BUILD_LOG_STDERR = (
    "Building doc-guard-checker (blueward-harness)==0.1.0\n"
    "Installed 10 packages in 15ms\n"
)


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
@pytest.mark.skipif(not _HAS_JQ, reason="jq 가 없으면 훅이 모든 git/gh 명령을 거부한다")
@pytest.mark.skipif(shutil.which("base64") is None,
                     reason="base64 가 없으면 가짜 uvx 출력을 안전하게 담을 수 없다")
def test_엔진_빌드_로그가_stderr에_섞여도_승인_판정을_읽는다(fake_uvx):
    """#63: uv 가 새로 빌드할 때의 stderr 로그가 JSON 해석을 방해하면 안 된다."""
    stdout_json = json.dumps({"touches_ssot": False, "approved": True, "reason": "SRS 변경 없음"})
    bin_dir = fake_uvx(stdout_json, _BUILD_LOG_STDERR, 0)
    code, out = _run_guard_with_fake_uvx("gh pr merge 123 -R owner/repo", bin_dir)
    assert code == 0
    assert out is None  # 통과 — merge 를 막지 않는다


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
@pytest.mark.skipif(not _HAS_JQ, reason="jq 가 없으면 훅이 모든 git/gh 명령을 거부한다")
@pytest.mark.skipif(shutil.which("base64") is None,
                     reason="base64 가 없으면 가짜 uvx 출력을 안전하게 담을 수 없다")
def test_엔진_빌드_로그가_섞여도_미승인_판정은_여전히_막는다(fake_uvx):
    """#63 수정이 거절해야 할 경우까지 통과시키게 되지 않았는지 확인한다."""
    stdout_json = json.dumps({"touches_ssot": True, "approved": False, "reason": "승인 없음"})
    bin_dir = fake_uvx(stdout_json, _BUILD_LOG_STDERR, 1)
    code, out = _run_guard_with_fake_uvx("gh pr merge 123 -R owner/repo", bin_dir)
    assert code == 0
    assert out is not None
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    reason = out["hookSpecificOutput"]["permissionDecisionReason"]
    assert "승인 없음" in reason
    # #113(Hook 거부 메시지에 원인과 다음 할 일 함께 안내): 누구에게 무엇을 요청할지 적혀야 한다.
    assert ".github/ssot-approvers" in reason
    assert "Approve" in reason


def test_git_가드의_모든_거부_메시지에_다음_할_일이_들어_있다():
    """#113(Hook 거부 메시지에 원인과 다음 할 일 함께 안내): deny 한 줄마다 '다음:' 이
    직접 있거나 '다음:' 을 담은 $next_* 변수를 붙여야 한다."""
    text = (PLUGIN_ROOT / "hooks" / "pre-bash-git-guard.sh").read_text(encoding="utf-8")
    lines = [ln for ln in text.splitlines() if re.match(r'\s*deny "', ln)]
    assert len(lines) >= 10
    for ln in lines:
        assert "다음:" in ln or "$next_" in ln, f"다음 할 일이 없는 거부 메시지: {ln.strip()[:80]}"
    # 변수 자체가 설치·로그인 명령을 담는지도 본다.
    assert "winget install --id astral-sh.uv -e" in text
    assert "winget install --id GitHub.cli -e" in text
    assert "gh auth login" in text
    assert "winget install --id jqlang.jq -e" in text
    assert "저장소 관리자에게" not in text


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
@pytest.mark.skipif(not _HAS_JQ, reason="jq 가 없으면 훅이 모든 git/gh 명령을 거부한다")
@pytest.mark.skipif(shutil.which("base64") is None,
                     reason="base64 가 없으면 가짜 uvx 출력을 안전하게 담을 수 없다")
def test_판정_출력이_json이_아니면_여전히_거절한다(fake_uvx):
    """stdout 자체가 JSON 이 아니면(엔진이 정말 실패한 경우) 여전히 막는다."""
    bin_dir = fake_uvx("이것은 JSON 이 아니다\n", _BUILD_LOG_STDERR, 1)
    code, out = _run_guard_with_fake_uvx("gh pr merge 123 -R owner/repo", bin_dir)
    assert code == 0
    assert out is not None
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    reason = out["hookSpecificOutput"]["permissionDecisionReason"]
    assert "확인되지 않는 상태로 통과시키지 않습니다" in reason
    # stderr 의 빌드 로그가 "자세히" 에 담겨야 한다 — 사람이 원인을 알 수 있게.
    assert "Building" in reason or "Installed" in reason


# --- 병합 가드: 사람이 직접 병합해야 하는 경로(#104) ---------------------
#
# 훅은 uvx 를 두 번 부른다(SRS 승인, 사람 병합 경로). 가짜 uvx 가 인자를 보고
# 서브명령별로 다른 답을 내게 해서 두 번째 검사만 따로 확인한다.


def _make_dispatch_uvx(tmp_path: Path, human_stdout: str, human_rc: int) -> Path:
    bin_dir = tmp_path / "dispatch-bin"
    bin_dir.mkdir()
    ssot_b64 = base64.b64encode(
        json.dumps({"touches_ssot": False, "approved": True, "reason": "SRS 변경 없음"}).encode("utf-8")
    ).decode("ascii")
    human_b64 = base64.b64encode(human_stdout.encode("utf-8")).decode("ascii")
    script = bin_dir / "uvx"
    script.write_text(
        _fake_uvx_prelude()
        + 'case "$*" in\n'
        f"  *check-human-merge*) printf '%s' '{human_b64}' | base64 -d; exit {human_rc} ;;\n"
        f"  *) printf '%s' '{ssot_b64}' | base64 -d; exit 0 ;;\n"
        "esac\n",
        encoding="utf-8",
        newline="\n",
    )
    script.chmod(0o755)
    _add_fake_gh(bin_dir)
    return bin_dir


_HUMAN_MERGE_SKIPS = [
    pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다"),
    pytest.mark.skipif(not _HAS_JQ, reason="jq 가 없으면 훅이 모든 git/gh 명령을 거부한다"),
    pytest.mark.skipif(shutil.which("base64") is None, reason="base64 가 없으면 가짜 uvx 를 만들 수 없다"),
]


def _needs_hook_env(fn):
    for mark in _HUMAN_MERGE_SKIPS:
        fn = mark(fn)
    return fn


@_needs_hook_env
def test_보호_경로를_바꾼_PR_의_병합은_사람_몫이라고_거부한다(tmp_path):
    payload = json.dumps(
        {"requires_human": True, "paths": ["plugins/harness/a.sh", "checker/x.py"], "pr": 123, "repo": "owner/repo"}
    )
    bin_dir = _make_dispatch_uvx(tmp_path, payload, 1)
    code, out = _run_guard_with_fake_uvx("gh pr merge 123 -R owner/repo", bin_dir)
    assert code == 0
    assert out is not None
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    reason = out["hookSpecificOutput"]["permissionDecisionReason"]
    assert "사람이 직접 merge" in reason
    assert "plugins/harness/a.sh" in reason
    assert "Merge 버튼" in reason


@_needs_hook_env
def test_보호_경로를_안_바꾼_PR_의_병합은_통과시킨다(tmp_path):
    payload = json.dumps({"requires_human": False, "paths": [], "pr": 123, "repo": "owner/repo"})
    bin_dir = _make_dispatch_uvx(tmp_path, payload, 0)
    code, out = _run_guard_with_fake_uvx("gh pr merge 123 -R owner/repo", bin_dir)
    assert code == 0
    assert out is None


@_needs_hook_env
def test_사람_병합_경로_판정_불능이면_거부한다(tmp_path):
    payload = json.dumps({"requires_human": None, "paths": [], "reason": "판정 불가: 네트워크"})
    bin_dir = _make_dispatch_uvx(tmp_path, payload, 2)
    code, out = _run_guard_with_fake_uvx("gh pr merge 123 -R owner/repo", bin_dir)
    assert code == 0
    assert out is not None
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "확인하지 못해" in out["hookSpecificOutput"]["permissionDecisionReason"]


@_needs_hook_env
def test_사람_병합_경로_판정_출력이_json이_아니면_거부한다(tmp_path):
    bin_dir = _make_dispatch_uvx(tmp_path, "이것은 JSON 이 아니다", 0)
    code, out = _run_guard_with_fake_uvx("gh pr merge 123 -R owner/repo", bin_dir)
    assert code == 0
    assert out is not None
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"


# --- 병합 가드: 명령을 나눠 조각마다 판정한다(#101) ---------------------------
#
# 가짜 uvx 는 checker.merge_command 만 진짜 모듈로 보내고 나머지 호출은
# FAKE_UVX_LOG 에 기록한다. 가짜 gh 는 `gh repo view` 에 "own/repo" 를 답한다.


_PASS_CHECKS = [
    {"name": "test (ubuntu-latest)", "state": "SUCCESS", "bucket": "pass", "link": "https://example.com/1"},
    {"name": "alert", "state": "SUCCESS", "bucket": "pass", "link": "https://example.com/2"},
]


def _check(name: str, bucket: str, link: str = "https://example.com/run/9") -> dict:
    return {"name": name, "state": bucket.upper(), "bucket": bucket, "link": link}


# 작성자 확인(#150)용 가짜 gh 답. 환경 변수로 시나리오를 정한다.
#   FAKE_GH_LOGIN   지금 로그인 계정(기본 Me)
#   FAKE_GH_AUTHOR  `pr view` 의 기본 작성자(기본 me — 로그인과 대소문자만 다르다)
#   FAKE_GH_AUTHORS "번호=작성자,..." 번호별 작성자
#   FAKE_GH_LIST    "브랜치=작성자,..." `pr list --head` 가 돌려줄 열린 PR 작성자
#   FAKE_GH_FAIL    login / view / list 중 하나면 그 호출이 실패한다
#   FAKE_GH_LOG     있으면 호출 인자를 기록한다
#   FAKE_GH_PERM    `repo view --json viewerPermission` 의 답(기본 WRITE). FAKE_GH_FAIL=perm 이면 실패
_FAKE_GH_AUTHOR_LINES = [
    "  *'viewerPermission'*)",
    '    echo "$*" >> "${FAKE_GH_LOG:-/dev/null}"',
    '    [ "${FAKE_GH_FAIL:-}" = perm ] && exit 1',
    '    echo "${FAKE_GH_PERM-WRITE}" ;;',
    "  *'api user'*)",
    '    echo "$*" >> "${FAKE_GH_LOG:-/dev/null}"',
    '    [ "${FAKE_GH_FAIL:-}" = login ] && exit 1',
    '    echo "${FAKE_GH_LOGIN-Me}" ;;',
    "  *'pr view'*'--json author'*)",
    '    echo "$*" >> "${FAKE_GH_LOG:-/dev/null}"',
    '    [ "${FAKE_GH_FAIL:-}" = view ] && exit 1',
    '    ref="${3:-}"; case "$ref" in -*) ref="" ;; esac',
    '    author="${FAKE_GH_AUTHOR-me}"',
    '    known=0',
    '    for kv in ${FAKE_GH_AUTHORS//,/ }; do [ "${kv%%=*}" = "$ref" ] && { author="${kv#*=}"; known=1; }; done',
    '    # 등록되지 않은 PR 지정은 실패한다(진짜 gh 가 없는 PR 에 하는 것처럼). 지정이 없으면(현재 브랜치) 기본 작성자.',
    '    [ -n "$ref" ] && [ "$known" = 0 ] && { echo "no pull requests found" >&2; exit 1; }',
    '    echo "$author" ;;',
    "  *'pr list'*)",
    '    echo "$*" >> "${FAKE_GH_LOG:-/dev/null}"',
    '    [ "${FAKE_GH_FAIL:-}" = list ] && exit 1',
    '    head=""; prev=""; for a in "$@"; do [ "$prev" = --head ] && head="$a"; prev="$a"; done',
    '    for kv in ${FAKE_GH_LIST//,/ }; do [ "${kv%%=*}" = "$head" ] && echo "${kv#*=}"; done',
    "    exit 0 ;;",
]


def _add_fake_gh(bin_dir: Path, checks: dict | None = None) -> None:
    """가짜 gh. `repo view` 는 own/repo 를, `pr checks <번호>` 는 번호별로 정한 답을 낸다(#120).

    checks 는 {PR 번호: 답} 이다. 답이 list 면 그 JSON 을 종료코드 0 으로, 문자열이면
    "none"(검사 없음: stdout 비고 종료코드 1, stderr 'no checks reported'),
    "error"(HTTP 오류, 종료코드 1), "garbled"(JSON 아닌 stdout) 흉내를 낸다.
    ("fail-rc1" 처럼 종료코드만 다른 실제 gh 동작은 list 뒤에 종료코드를 튜플로 준다.)
    번호가 없으면 모두 통과하는 검사를 낸다.
    """
    checks = checks or {}
    lines = ["#!/usr/bin/env bash", 'case "$*" in']
    lines += _FAKE_GH_AUTHOR_LINES
    lines += ["  *'repo view'*) echo own/repo ;;"]
    entries = list(checks.items()) + [("*", _PASS_CHECKS)]
    for num, spec in entries:
        rc = 0
        if isinstance(spec, tuple):
            spec, rc = spec
        pat = "*'pr checks'*" if num == "*" else f"*'pr checks {num} '*"
        if isinstance(spec, list):
            b64 = base64.b64encode(json.dumps(spec).encode("utf-8")).decode("ascii")
            body = f"printf '%s' '{b64}' | base64 -d; exit {rc}"
        elif spec == "none":
            body = "echo \"no checks reported on the 'x' branch\" >&2; exit 1"
        elif spec == "error":
            body = "echo 'HTTP 502: Bad Gateway' >&2; exit 1"
        else:  # garbled
            body = "echo '<html>not json</html>'; exit 0"
        lines.append(f"  {pat}) {body} ;;")
    lines += ["  *) exit 1 ;;", "esac", ""]
    gh = bin_dir / "gh"
    gh.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    gh.chmod(0o755)


def _run_merge_scenario(tmp_path: Path, command: str) -> tuple[dict | None, list[str]]:
    payload = json.dumps({"requires_human": False, "paths": [], "pr": 1, "repo": "x/y"})
    bin_dir = _make_dispatch_uvx(tmp_path, payload, 0)
    _add_fake_gh(bin_dir)
    log = tmp_path / "uvx.log"
    code, out = _run_guard_with_fake_uvx(command, bin_dir, {"FAKE_UVX_LOG": str(log)})
    assert code == 0
    lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return out, lines


@_needs_hook_env
def test_세미콜론으로_묶은_두_merge_는_각자의_저장소로_검사한다(tmp_path):
    out, log = _run_merge_scenario(
        tmp_path,
        "gh pr merge 100 --squash; gh pr merge 51 --squash -R jaeheeMin/public-cloud",
    )
    assert out is None
    joined = "\n".join(log)
    for sub in ("check-pr", "check-human-merge"):
        assert f"{sub} --repo own/repo --pr 100" in joined
        assert f"{sub} --repo jaeheeMin/public-cloud --pr 51" in joined
    # 첫 PR 이 두 번째의 저장소로 조회되는 일이 없어야 한다.
    assert "--repo jaeheeMin/public-cloud --pr 100" not in joined


@_needs_hook_env
def test_따옴표_안에만_있는_gh_pr_merge_는_merge_검사를_받지_않는다(tmp_path):
    out, log = _run_merge_scenario(
        tmp_path, 'gh issue create --title t --body "본문에 gh pr merge 5 라고 적음"'
    )
    assert out is None
    assert not any("check-pr" in line or "check-human-merge" in line for line in log)


@_needs_hook_env
def test_heredoc_본문의_gh_pr_merge_는_merge_검사를_받지_않는다(tmp_path):
    out, log = _run_merge_scenario(
        tmp_path, "gh issue create --body-file - <<'EOF'\n설명\ngh pr merge 5\nEOF\n"
    )
    assert out is None
    assert not any("check-pr" in line or "check-human-merge" in line for line in log)


@_needs_hook_env
def test_명령을_나누지_못하면_한_명령에_하나씩_실행하라며_거부한다(tmp_path):
    out, log = _run_merge_scenario(tmp_path, 'echo "미완 && gh pr merge 5 -R o/r')
    assert out is not None
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "한 명령에 하나씩" in out["hookSpecificOutput"]["permissionDecisionReason"]
    assert not any("check-pr" in line for line in log)


# --- 병합 가드: 검사가 실패·진행 중인 PR 은 거부한다(#120) ---------------------
#
# 가짜 gh 가 `gh pr checks <번호> ... --json` 에 미리 정한 답을 낸다. 실제 gh 는
# 검사 실패면 종료코드 1, 진행 중이면 8 을 내면서도 JSON 을 stdout 에 낸다.


def _merge_with_checks(tmp_path: Path, command: str, checks: dict | None) -> tuple[dict | None, list[str]]:
    payload = json.dumps({"requires_human": False, "paths": [], "pr": 1, "repo": "x/y"})
    bin_dir = _make_dispatch_uvx(tmp_path, payload, 0)
    _add_fake_gh(bin_dir, checks)
    log = tmp_path / "uvx.log"
    code, out = _run_guard_with_fake_uvx(command, bin_dir, {"FAKE_UVX_LOG": str(log)})
    assert code == 0
    lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return out, lines


def _reason(out: dict) -> str:
    assert out is not None
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    return out["hookSpecificOutput"]["permissionDecisionReason"]


@_needs_hook_env
def test_검사가_모두_통과면_다음_검사로_넘어가_통과한다(tmp_path):
    out, log = _merge_with_checks(tmp_path, "gh pr merge 123 -R owner/repo", {123: _PASS_CHECKS})
    assert out is None
    assert any("check-pr" in line for line in log)  # 기존 uvx 검사까지 갔다


@_needs_hook_env
def test_검사가_실패한_PR_의_병합은_이름과_링크와_다음_할_일로_거부한다(tmp_path):
    checks = {123: ([_check("test (windows-latest)", "fail", "https://example.com/run/77"),
                     _check("alert", "pass")], 1)}
    out, log = _merge_with_checks(tmp_path, "gh pr merge 123 -R owner/repo", checks)
    reason = _reason(out)
    assert "test (windows-latest)" in reason
    assert "https://example.com/run/77" in reason
    assert "다음:" in reason
    assert "gh run view --log-failed" in reason
    assert "alert" not in reason
    assert not any("check-pr" in line for line in log)  # 싼 검사가 먼저 막았다


@_needs_hook_env
def test_merge_order_와_pr_queue_job_은_실패해도_진행_중이어도_검사로_세지_않는다(tmp_path):
    # 순서는 바로 다음 순서 검사(checker.pr_queue --pr)가 정확한 메시지로 막는다(#370).
    checks = {123: ([
        _check("test (ubuntu-latest)", "pass"),
        _check("merge-order", "fail"),
        _check("pr-queue / queue", "cancel"),
        _check("pr-queue / queue", "pending"),
    ], 1)}
    out, log = _merge_with_checks(tmp_path, "gh pr merge 123 -R owner/repo", checks)
    assert out is None
    assert any("check-pr" in line for line in log)  # 검사 단계를 지나 기존 uvx 검사까지 갔다


@_needs_hook_env
def test_merge_order_가_빨간불이어도_다른_검사_실패는_그대로_거부한다(tmp_path):
    checks = {123: ([_check("merge-order", "fail"), _check("build", "fail")], 1)}
    out, _ = _merge_with_checks(tmp_path, "gh pr merge 123 -R owner/repo", checks)
    reason = _reason(out)
    assert "build" in reason and "merge-order" not in reason


@_needs_hook_env
def test_취소된_검사도_실패처럼_거부한다(tmp_path):
    out, _ = _merge_with_checks(
        tmp_path, "gh pr merge 123 -R owner/repo", {123: ([_check("build", "cancel")], 1)}
    )
    reason = _reason(out)
    assert "build" in reason and "다음:" in reason


@_needs_hook_env
def test_실패한_검사_이름의_따옴표와_달러는_지우고_JSON_이_깨지지_않는다(tmp_path):
    out, _ = _merge_with_checks(
        tmp_path,
        "gh pr merge 123 -R owner/repo",
        {123: ([_check('bad "q" $x `y` \\z', "fail")], 1)},
    )
    reason = _reason(out)
    assert "bad q x y z" in reason


@_needs_hook_env
def test_진행_중인_검사가_있으면_watch_안내와_함께_거부한다(tmp_path):
    checks = {123: ([_check("test (ubuntu-latest)", "pending"), _check("alert", "pass")], 8)}
    out, log = _merge_with_checks(tmp_path, "gh pr merge 123 -R owner/repo", checks)
    reason = _reason(out)
    assert "test (ubuntu-latest)" in reason
    assert "아직 끝나지 않았습니다" in reason
    assert "gh pr checks 123 --watch" in reason
    assert "다음:" in reason
    assert not any("check-pr" in line for line in log)


@_needs_hook_env
def test_건너뛴_검사만_있으면_통과한다(tmp_path):
    out, _ = _merge_with_checks(
        tmp_path, "gh pr merge 123 -R owner/repo",
        {123: [_check("optional", "skipping"), _check("alert", "pass")]},
    )
    assert out is None


@_needs_hook_env
def test_검사가_하나도_없는_PR_은_통과한다(tmp_path):
    out, log = _merge_with_checks(tmp_path, "gh pr merge 123 -R owner/repo", {123: "none"})
    assert out is None
    assert any("check-pr" in line for line in log)


@_needs_hook_env
def test_검사_목록이_빈_배열이어도_통과한다(tmp_path):
    out, _ = _merge_with_checks(tmp_path, "gh pr merge 123 -R owner/repo", {123: []})
    assert out is None


@_needs_hook_env
@pytest.mark.parametrize("mode", ["error", "garbled"])
def test_검사_상태를_못_얻으면_검사_불능으로_거부한다(tmp_path, mode):
    out, log = _merge_with_checks(tmp_path, "gh pr merge 123 -R owner/repo", {123: mode})
    reason = _reason(out)
    assert "확인하지 못해" in reason
    assert "검사 불능" in reason
    assert "다음:" in reason
    assert not any("check-pr" in line for line in log)


def _run_at(name: str, bucket: str, started: str, workflow: str = "risk-gate") -> dict:
    return {**_check(name, bucket), "workflow": workflow, "startedAt": started}


@_needs_hook_env
def test_같은_이름_옛_실패와_새_통과면_통과한다(tmp_path):
    checks = {123: ([
        _run_at("risk-gate / check", "fail", "2026-10-10T01:00:00Z"),
        _run_at("risk-gate / check", "pass", "2026-10-10T02:00:00Z"),
    ], 1)}
    out, log = _merge_with_checks(tmp_path, "gh pr merge 123 -R owner/repo", checks)
    assert out is None
    assert any("check-pr" in line for line in log)


@_needs_hook_env
def test_같은_이름_새_실패와_옛_통과면_거부한다(tmp_path):
    checks = {123: ([
        _run_at("risk-gate / check", "pass", "2026-10-10T01:00:00Z"),
        _run_at("risk-gate / check", "fail", "2026-10-10T02:00:00Z"),
    ], 1)}
    out, _ = _merge_with_checks(tmp_path, "gh pr merge 123 -R owner/repo", checks)
    assert "risk-gate / check" in _reason(out)


@_needs_hook_env
def test_같은_이름_새_진행_중과_옛_통과면_대기로_거부한다(tmp_path):
    checks = {123: ([
        _run_at("risk-gate / check", "pass", "2026-10-10T01:00:00Z"),
        _run_at("risk-gate / check", "pending", "0001-01-01T00:00:00Z"),
    ], 8)}
    out, _ = _merge_with_checks(tmp_path, "gh pr merge 123 -R owner/repo", checks)
    assert "아직 끝나지 않았습니다" in _reason(out)


@_needs_hook_env
def test_옛_실패와_새_건너뜀이면_건너뜀이_실패를_가리지_못해_거부한다(tmp_path):
    checks = {123: ([
        _run_at("risk-gate / check", "fail", "2026-10-10T01:00:00Z"),
        _run_at("risk-gate / check", "skipping", "2026-10-10T02:00:00Z"),
    ], 1)}
    out, _ = _merge_with_checks(tmp_path, "gh pr merge 123 -R owner/repo", checks)
    assert "risk-gate / check" in _reason(out)


@_needs_hook_env
def test_같은_그룹이_모두_건너뜀이면_통과한다(tmp_path):
    checks = {123: [
        _run_at("risk-gate / check", "skipping", "2026-10-10T01:00:00Z"),
        _run_at("risk-gate / check", "skipping", "2026-10-10T02:00:00Z"),
    ]}
    out, _ = _merge_with_checks(tmp_path, "gh pr merge 123 -R owner/repo", checks)
    assert out is None


@_needs_hook_env
def test_이름이_같아도_워크플로가_다르면_각각_최신을_본다(tmp_path):
    checks = {123: ([
        _run_at("check", "fail", "2026-10-10T01:00:00Z", "ssot-approval"),
        _run_at("check", "pass", "2026-10-10T02:00:00Z", "risk-gate"),
    ], 1)}
    out, _ = _merge_with_checks(tmp_path, "gh pr merge 123 -R owner/repo", checks)
    assert "check" in _reason(out)


@_needs_hook_env
def test_두_merge_중_두번째_PR_이_빨간불이면_그_PR_을_짚어_거부한다(tmp_path):
    checks = {200: ([_check("doc-guard", "fail", "https://example.com/run/200")], 1)}
    out, _ = _merge_with_checks(
        tmp_path, "gh pr merge 100 -R o/r; gh pr merge 200 -R o/r", checks
    )
    reason = _reason(out)
    assert "PR #200" in reason
    assert "doc-guard" in reason


# --- 병합 가드: PR 위험도에 따른 승인 요구(#102) -----------------------------
#
# 훅은 SRS 승인·사람 병합 경로 검사 뒤에 `checker.risk_gate check-pr` 를 부른다. 가짜 uvx 가
# risk_gate 호출에만 정해 둔 답을 내고 나머지(승인·사람 경로)는 통과로 답한다.


def _make_risk_uvx(tmp_path: Path, risk_stdout: str, risk_rc: int) -> Path:
    bin_dir = tmp_path / "risk-bin"
    bin_dir.mkdir()
    risk_b64 = base64.b64encode(risk_stdout.encode("utf-8")).decode("ascii")
    ssot_b64 = base64.b64encode(
        json.dumps({"touches_ssot": False, "approved": True, "reason": "SRS 변경 없음"}).encode("utf-8")
    ).decode("ascii")
    human_b64 = base64.b64encode(
        json.dumps({"requires_human": False, "paths": [], "pr": 1, "repo": "x/y"}).encode("utf-8")
    ).decode("ascii")
    script = bin_dir / "uvx"
    script.write_text(
        _fake_uvx_prelude()
        + 'case "$*" in\n'
        f"  *checker.risk_gate*) printf '%s' '{risk_b64}' | base64 -d; exit {risk_rc} ;;\n"
        f"  *check-human-merge*) printf '%s' '{human_b64}' | base64 -d; exit 0 ;;\n"
        f"  *) printf '%s' '{ssot_b64}' | base64 -d; exit 0 ;;\n"
        "esac\n",
        encoding="utf-8",
        newline="\n",
    )
    script.chmod(0o755)
    _add_fake_gh(bin_dir)
    return bin_dir


@_needs_hook_env
def test_위험도가_낮거나_게이트가_꺼져_있으면_통과시킨다(tmp_path):
    payload = json.dumps({"enabled": False, "risk": "low", "reasons": ["risk-gate 설정 없음"],
                          "requires_approval": False, "approved": None, "next": ""})
    bin_dir = _make_risk_uvx(tmp_path, payload, 0)
    log = tmp_path / "uvx.log"
    code, out = _run_guard_with_fake_uvx("gh pr merge 123 -R owner/repo", bin_dir, {"FAKE_UVX_LOG": str(log)})
    assert code == 0
    assert out is None
    assert any("checker.risk_gate check-pr --repo owner/repo --pr 123" in ln for ln in log.read_text(encoding="utf-8").splitlines())


@_needs_hook_env
def test_위험하지만_승인됐으면_통과시킨다(tmp_path):
    payload = json.dumps({"enabled": True, "risk": "high", "reasons": ["위험 경로를 바꿈: rules/a.yaml"],
                          "requires_approval": True, "approved": True, "next": ""})
    code, out = _run_guard_with_fake_uvx("gh pr merge 123 -R owner/repo", _make_risk_uvx(tmp_path, payload, 0))
    assert code == 0
    assert out is None


@_needs_hook_env
def test_위험하고_승인이_없으면_이유와_다음_할_일로_거부한다(tmp_path):
    payload = json.dumps({
        "enabled": True, "risk": "high",
        "reasons": ["바뀐 줄이 500줄로 기준(300줄)을 넘음", "위험 경로를 바꿈: rules/a.yaml"],
        "requires_approval": True, "approved": False,
        "next": "다음: 🚨 직접 해 주세요: 승인자(.github/ssot-approvers 의 사람, 작성자 제외)에게 최신 커밋을 보고 Approve 를 요청하십시오. 또는 PR 을 나눠 기준 이하로 줄이십시오.",
    })
    code, out = _run_guard_with_fake_uvx("gh pr merge 123 -R owner/repo", _make_risk_uvx(tmp_path, payload, 1))
    assert code == 0
    reason = _reason(out)
    assert "PR #123" in reason and "위험도가 높" in reason
    assert "500줄" in reason and "rules/a.yaml" in reason
    assert "다음: 🚨 직접 해 주세요" in reason and "Approve" in reason
    assert reason.count("다음:") == 1  # 엔진이 준 안내 하나만


@_needs_hook_env
def test_위험도_사유는_다섯_개까지만_보이고_따옴표는_지운다(tmp_path):
    reasons = [f"사유 번호 {i} 큰따옴표\"포함" for i in range(8)]
    payload = json.dumps({"enabled": True, "risk": "high", "reasons": reasons,
                          "requires_approval": True, "approved": False, "next": "다음: 🚨 직접 해 주세요: 승인 요청"})
    code, out = _run_guard_with_fake_uvx("gh pr merge 123 -R owner/repo", _make_risk_uvx(tmp_path, payload, 1))
    assert code == 0
    reason = _reason(out)  # JSON 이 깨지지 않고 파싱됐다
    assert "사유 번호 4" in reason and "사유 번호 5" not in reason
    assert "등 8개" in reason


@_needs_hook_env
def test_엔진이_다음_안내를_안_주면_기본_안내를_붙인다(tmp_path):
    payload = json.dumps({"enabled": True, "risk": "high", "reasons": ["x"], "requires_approval": True,
                          "approved": False, "next": ""})
    code, out = _run_guard_with_fake_uvx("gh pr merge 123 -R owner/repo", _make_risk_uvx(tmp_path, payload, 1))
    assert code == 0
    assert "다음: 🚨 직접 해 주세요" in _reason(out)


@_needs_hook_env
def test_위험도_판정_불능이면_검사_불능으로_거부한다(tmp_path):
    payload = json.dumps({"enabled": None, "risk": None, "reasons": ["판정 불가: 네트워크"],
                          "requires_approval": None, "approved": None, "next": ""})
    code, out = _run_guard_with_fake_uvx("gh pr merge 123 -R owner/repo", _make_risk_uvx(tmp_path, payload, 2))
    assert code == 0
    reason = _reason(out)
    assert "위험도를 확인하지 못해" in reason and "검사 불능" in reason
    assert "다음:" in reason


@_needs_hook_env
def test_위험도_판정_출력이_json이_아니면_exit_0_이어도_거부한다(tmp_path):
    code, out = _run_guard_with_fake_uvx("gh pr merge 123 -R owner/repo", _make_risk_uvx(tmp_path, "JSON 아님", 0))
    assert code == 0
    assert "위험도를 확인하지 못해" in _reason(out)


# --- 세션 시작 훅의 공통 개발 규칙 요약(#53) --------------------------------
#
# 임시 git 저장소를 만들어 그 안에서 session-start-sync.sh 를 직접 돌린다.
# 원격을 연결하지 않으므로 훅의 fetch/pull 단계는 "원격이 없다" 로 바로
# 건너뛴다 — 네트워크를 기다리거나 실패해 멈추지 않는다.


def _init_temp_git_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "test"], cwd=repo, check=True)
    (repo / "README.md").write_text("test\n", encoding="utf-8", newline="\n")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True)


def _run_session_start_sync(
    repo: Path,
    project_dir: Path | None = None,
    stdin_cwd: str | None = None,
    extra_env: dict[str, str] | None = None,
) -> str:
    env = {
        **os.environ,
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN_ROOT),
        "CLAUDE_PROJECT_DIR": str(project_dir if project_dir is not None else repo),
        **(extra_env or {}),
    }
    # stdin_cwd 를 명시하지 않으면 cwd 필드 없는 "{}" 를 보낸다 — jq 유무와
    # 무관하게 CLAUDE_PROJECT_DIR 로 그대로 대체되어(#71) 기존 동작과 같다.
    # subprocess.run 에 input 을 항상 명시적으로 줘야 한다: 안 주면 부모(pytest)
    # 프로세스의 stdin 을 그대로 물려받는데, 훅이 이제 `cat` 으로 stdin 을 읽으므로
    # 터미널에 매달린 stdin 이면 EOF 없이 멈춘다.
    payload = json.dumps({"cwd": stdin_cwd}) if stdin_cwd is not None else "{}"
    done = subprocess.run(
        [_BASH, str(PLUGIN_ROOT / "hooks" / "session-start-sync.sh")],
        input=payload,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=60,
    )
    return done.stdout


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
def test_세션_시작_요약에_공통_개발_규칙이_들어간다(tmp_path):
    repo = tmp_path / "project"
    _init_temp_git_repo(repo)

    out = _run_session_start_sync(repo)

    assert "공통 개발 규칙" in out
    assert "CR-001" in out
    expected_common_md = f"{PLUGIN_ROOT}/conventions/common.md"
    assert expected_common_md in out

    lines = out.splitlines()
    start = next(i for i, line in enumerate(lines) if "공통 개발 규칙(harness)" in line)
    block = lines[start:]
    assert len(block) <= 14, f"요약 블록이 너무 길다({len(block)}줄): {block}"


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
def test_프로젝트_conventions_가_있으면_함께_안내한다(tmp_path):
    repo = tmp_path / "project"
    _init_temp_git_repo(repo)
    (repo / "conventions").mkdir()
    (repo / "conventions" / "naming.md").write_text(
        "# naming\n", encoding="utf-8", newline="\n"
    )
    (repo / "conventions" / "README.md").write_text(
        "# conventions\n", encoding="utf-8", newline="\n"
    )

    out = _run_session_start_sync(repo)

    assert "conventions/naming.md" in out
    assert "이 저장소의 Convention" in out
    assert "CR-004 제외" in out


# --- upstream 없는 브랜치에서도 자동 동기화가 실패하지 않는다(#87) -----------
#
# 옛 훅은 `git pull --rebase` 를 맨몸으로 불렀다. 이 명령은 현재 브랜치에
# upstream 이 없으면(예: 방금 만든 로컬 브랜치) "There is no tracking
# information for the current branch" 로 실패하는데, public-cloud 저장소에서
# `/harness:start` 로 막 만든 브랜치에서 이 증상이 그대로 재현됐다(#87). 이제는
# upstream 이 있으면 그것을, 없으면 origin/main 을 기준으로 리베이스한다.
#
# 아래 테스트는 실제 origin 원격(bare 저장소)을 두고, 그 원격을 앞서가게 한
# 뒤 훅이 스스로 fetch·rebase 하는지 서브프로세스로 확인한다.


def _init_bare_origin(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "--bare"], cwd=path, check=True)
    # 클론했을 때 "remote HEAD refers to nonexistent ref" 경고 없이 main 을
    # 바로 체크아웃하도록, bare 저장소의 HEAD 를 미리 main 으로 맞춰 둔다.
    subprocess.run(["git", "symbolic-ref", "HEAD", "refs/heads/main"], cwd=path, check=True)


def _clone(origin: Path, dest: Path) -> None:
    subprocess.run(["git", "clone", "-q", str(origin), str(dest)], check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=dest, check=True)
    subprocess.run(["git", "config", "user.name", "test"], cwd=dest, check=True)


def _commit_all(repo: Path, message: str) -> None:
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", message], cwd=repo, check=True)


def _log_subjects(repo: Path) -> str:
    done = subprocess.run(
        ["git", "log", "--format=%s"], cwd=repo, capture_output=True, text=True, check=True
    )
    return done.stdout


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
def test_upstream_없는_브랜치는_origin_main_기준으로_리베이스한다(tmp_path):
    origin = tmp_path / "origin.git"
    _init_bare_origin(origin)

    seed = tmp_path / "seed"
    _clone(origin, seed)
    (seed / "README.md").write_text("v1\n", encoding="utf-8", newline="\n")
    _commit_all(seed, "init")
    subprocess.run(["git", "push", "-q", "origin", "HEAD:main"], cwd=seed, check=True)

    work = tmp_path / "work"
    _clone(origin, work)
    subprocess.run(["git", "switch", "-q", "-c", "local-no-upstream"], cwd=work, check=True)

    # 로컬 브랜치를 만든 뒤에 origin/main 을 더 앞서가게 한다 — work 는 upstream
    # 이 없는 상태로 origin/main 보다 뒤처진다.
    (seed / "README.md").write_text("v1\nv2\n", encoding="utf-8", newline="\n")
    _commit_all(seed, "second commit on main")
    subprocess.run(["git", "push", "-q", "origin", "HEAD:main"], cwd=seed, check=True)

    out = _run_session_start_sync(work)

    assert "원격 짝 브랜치가 없어 origin/main 기준으로 맞췄습니다" in out
    assert "second commit on main" in _log_subjects(work)


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
def test_upstream_있고_뒤처지면_upstream_기준으로_리베이스한다(tmp_path):
    origin = tmp_path / "origin.git"
    _init_bare_origin(origin)

    seed = tmp_path / "seed"
    _clone(origin, seed)
    (seed / "README.md").write_text("v1\n", encoding="utf-8", newline="\n")
    _commit_all(seed, "init")
    subprocess.run(["git", "push", "-q", "origin", "HEAD:main"], cwd=seed, check=True)
    subprocess.run(
        ["git", "push", "-q", "-u", "origin", "HEAD:feature/1-thing"], cwd=seed, check=True
    )

    work = tmp_path / "work"
    _clone(origin, work)
    subprocess.run(
        ["git", "switch", "-q", "-c", "feature/1-thing", "origin/feature/1-thing"],
        cwd=work,
        check=True,
    )
    subprocess.run(
        ["git", "branch", "-q", "--set-upstream-to=origin/feature/1-thing"], cwd=work, check=True
    )

    # 다른 참여자가 같은 원격 브랜치에 커밋을 얹는다.
    other = tmp_path / "other"
    _clone(origin, other)
    subprocess.run(["git", "switch", "-q", "feature/1-thing"], cwd=other, check=True)
    (other / "feature.txt").write_text("more\n", encoding="utf-8", newline="\n")
    _commit_all(other, "feat: extend feature file")
    subprocess.run(["git", "push", "-q", "origin", "feature/1-thing"], cwd=other, check=True)

    out = _run_session_start_sync(work)

    assert "기준으로 최신 상태로 맞췄습니다" in out
    assert "origin/feature/1-thing" in out
    assert "feat: extend feature file" in _log_subjects(work)


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
def test_이미_최신이면_그대로_보고한다(tmp_path):
    origin = tmp_path / "origin.git"
    _init_bare_origin(origin)

    seed = tmp_path / "seed"
    _clone(origin, seed)
    (seed / "README.md").write_text("v1\n", encoding="utf-8", newline="\n")
    _commit_all(seed, "init")
    subprocess.run(["git", "push", "-q", "origin", "HEAD:main"], cwd=seed, check=True)

    work = tmp_path / "work"
    _clone(origin, work)
    before = _log_subjects(work)

    out = _run_session_start_sync(work)

    assert "이미 최신 상태입니다" in out
    assert _log_subjects(work) == before


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
def test_미커밋_변경이_있으면_자동_동기화를_건너뛴다(tmp_path):
    origin = tmp_path / "origin.git"
    _init_bare_origin(origin)

    seed = tmp_path / "seed"
    _clone(origin, seed)
    (seed / "README.md").write_text("v1\n", encoding="utf-8", newline="\n")
    _commit_all(seed, "init")
    subprocess.run(["git", "push", "-q", "origin", "HEAD:main"], cwd=seed, check=True)

    work = tmp_path / "work"
    _clone(origin, work)
    (work / "README.md").write_text("v1\ndirty\n", encoding="utf-8", newline="\n")

    # origin/main 을 앞서가게 해서 "당겨받을 것이 있는데도 건너뛰는지"를 본다.
    (seed / "README.md").write_text("v1\nv2\n", encoding="utf-8", newline="\n")
    _commit_all(seed, "second commit on main")
    subprocess.run(["git", "push", "-q", "origin", "HEAD:main"], cwd=seed, check=True)

    before_head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=work, capture_output=True, text=True, check=True
    ).stdout
    before_dirty = (work / "README.md").read_text(encoding="utf-8")

    out = _run_session_start_sync(work)

    assert "커밋되지 않은 변경이 있어 자동 동기화(리베이스)를 건너뛰었습니다" in out
    assert "원격을 가져왔습니다" in out
    assert "/harness:sync" in out
    after_head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=work, capture_output=True, text=True, check=True
    ).stdout
    assert after_head == before_head
    assert (work / "README.md").read_text(encoding="utf-8") == before_dirty


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
def test_리베이스_충돌이_나면_되돌리고_보고한다(tmp_path):
    origin = tmp_path / "origin.git"
    _init_bare_origin(origin)

    base = tmp_path / "base"
    _clone(origin, base)
    subprocess.run(["git", "switch", "-q", "-c", "feature/2-conflict"], cwd=base, check=True)
    (base / "README.md").write_text("line1\nline2\n", encoding="utf-8", newline="\n")
    _commit_all(base, "feat: unrelated setup commit")
    subprocess.run(
        ["git", "push", "-q", "-u", "origin", "feature/2-conflict"], cwd=base, check=True
    )

    work = tmp_path / "work"
    _clone(origin, work)
    subprocess.run(["git", "switch", "-q", "feature/2-conflict"], cwd=work, check=True)
    (work / "README.md").write_text("LOCAL\nline2\n", encoding="utf-8", newline="\n")
    _commit_all(work, "feat: change first line locally")
    # 일부러 push 하지 않는다 — 로컬에만 있는 커밋으로 남겨 리베이스 충돌을 만든다.

    other = tmp_path / "other"
    _clone(origin, other)
    subprocess.run(["git", "switch", "-q", "feature/2-conflict"], cwd=other, check=True)
    (other / "README.md").write_text("REMOTE\nline2\n", encoding="utf-8", newline="\n")
    _commit_all(other, "feat: change first line remotely")
    subprocess.run(["git", "push", "-q", "origin", "feature/2-conflict"], cwd=other, check=True)

    before_head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=work, capture_output=True, text=True, check=True
    ).stdout

    out = _run_session_start_sync(work)

    assert "충돌해 원래 상태로 되돌렸습니다" in out
    assert "/harness:sync" in out
    git_dir = subprocess.run(
        ["git", "rev-parse", "--git-dir"], cwd=work, capture_output=True, text=True, check=True
    ).stdout.strip()
    assert not (work / git_dir / "rebase-merge").exists()
    after_head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=work, capture_output=True, text=True, check=True
    ).stdout
    assert after_head == before_head


# --- 이미 올린 브랜치는 origin/main 을 합쳐 받는다(#914) -----------------------
#
# upstream 이 있는 브랜치는 upstream 으로 맞춘 뒤 origin/main 이 앞서 있으면 merge 로 합친다.
# 리베이스가 아니라 merge 이므로 올린 이력이 바뀌지 않아, 다음 푸시에 --force-with-lease 가 필요 없다.


def _rev(repo: Path, ref: str) -> str:
    return subprocess.run(
        ["git", "rev-parse", ref], cwd=repo, capture_output=True, text=True, check=True
    ).stdout.strip()


def _is_ancestor(repo: Path, ancestor: str, descendant: str) -> bool:
    done = subprocess.run(
        ["git", "merge-base", "--is-ancestor", ancestor, descendant], cwd=repo
    )
    return done.returncode == 0


def _setup_pushed_feature(tmp_path: Path) -> tuple[Path, Path]:
    """main 과 upstream 이 있는 feature/1-thing 을 둔 (seed, work) 를 만든다. 둘 다 init 에서 출발."""
    origin = tmp_path / "origin.git"
    _init_bare_origin(origin)
    seed = tmp_path / "seed"
    _clone(origin, seed)
    (seed / "README.md").write_text("v1\n", encoding="utf-8", newline="\n")
    _commit_all(seed, "init")
    subprocess.run(["git", "push", "-q", "origin", "HEAD:main"], cwd=seed, check=True)
    subprocess.run(["git", "push", "-q", "origin", "HEAD:feature/1-thing"], cwd=seed, check=True)

    work = tmp_path / "work"
    _clone(origin, work)
    subprocess.run(
        ["git", "switch", "-q", "-c", "feature/1-thing", "origin/feature/1-thing"],
        cwd=work,
        check=True,
    )
    return seed, work


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
def test_upstream_있는_브랜치는_origin_main_을_합쳐_받는다(tmp_path):
    seed, work = _setup_pushed_feature(tmp_path)
    # 로컬 커밋을 올려 두고(upstream 과 같은 상태), main 만 앞서가게 한다.
    (work / "feature.txt").write_text("mine\n", encoding="utf-8", newline="\n")
    _commit_all(work, "feat: local feature file")
    subprocess.run(["git", "push", "-q", "origin", "feature/1-thing"], cwd=work, check=True)
    (seed / "main.txt").write_text("from main\n", encoding="utf-8", newline="\n")
    _commit_all(seed, "feat: second commit on main")
    subprocess.run(["git", "push", "-q", "origin", "HEAD:main"], cwd=seed, check=True)
    pushed_tip = _rev(work, "HEAD")

    out = _run_session_start_sync(work)

    assert "origin/main 의 새 변경을 합쳐 받았습니다" in out
    assert _is_ancestor(work, "origin/main", "HEAD")
    # 올린 이력은 그대로(원격 브랜치가 HEAD 의 조상) — 다음 푸시가 fast-forward 다.
    assert _rev(work, "origin/feature/1-thing") == pushed_tip
    assert _is_ancestor(work, "origin/feature/1-thing", "HEAD")
    assert (work / "main.txt").exists()
    assert (work / "feature.txt").exists()


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
def test_origin_main_합치다_충돌이_나면_되돌리고_충돌_파일을_알린다(tmp_path):
    seed, work = _setup_pushed_feature(tmp_path)
    (work / "README.md").write_text("LOCAL\n", encoding="utf-8", newline="\n")
    _commit_all(work, "feat: change readme locally")
    subprocess.run(["git", "push", "-q", "origin", "feature/1-thing"], cwd=work, check=True)
    (seed / "README.md").write_text("MAIN\n", encoding="utf-8", newline="\n")
    _commit_all(seed, "feat: change readme on main")
    subprocess.run(["git", "push", "-q", "origin", "HEAD:main"], cwd=seed, check=True)
    before_head = _rev(work, "HEAD")

    out = _run_session_start_sync(work)

    assert "합치다 충돌해 원래 상태로 되돌렸습니다" in out
    assert "README.md" in out
    assert "/harness:sync" in out
    git_dir = subprocess.run(
        ["git", "rev-parse", "--git-dir"], cwd=work, capture_output=True, text=True, check=True
    ).stdout.strip()
    assert not (work / git_dir / "MERGE_HEAD").exists()
    assert _rev(work, "HEAD") == before_head
    assert (work / "README.md").read_text(encoding="utf-8") == "LOCAL\n"


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
def test_main_브랜치에서는_origin_main_을_합치지_않는다(tmp_path):
    seed, work = _setup_pushed_feature(tmp_path)
    subprocess.run(["git", "switch", "-q", "main"], cwd=work, check=True)
    (seed / "main.txt").write_text("from main\n", encoding="utf-8", newline="\n")
    _commit_all(seed, "feat: second commit on main")
    subprocess.run(["git", "push", "-q", "origin", "HEAD:main"], cwd=seed, check=True)

    out = _run_session_start_sync(work)

    # main 은 upstream(origin/main) 기준으로 맞출 뿐 merge 커밋을 만들지 않는다.
    assert "합쳐 받았습니다" not in out
    assert "origin/main 기준으로 최신 상태로 맞췄습니다" in out
    merges = subprocess.run(
        ["git", "rev-list", "--merges", "HEAD"], cwd=work, capture_output=True, text=True, check=True
    ).stdout.strip()
    assert merges == ""


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
def test_upstream_없는_브랜치는_main_이_앞서도_합치지_않고_리베이스한다(tmp_path):
    seed, work = _setup_pushed_feature(tmp_path)
    subprocess.run(["git", "switch", "-q", "-c", "local-only"], cwd=work, check=True)
    (work / "local.txt").write_text("mine\n", encoding="utf-8", newline="\n")
    _commit_all(work, "feat: local only commit")
    (seed / "main.txt").write_text("from main\n", encoding="utf-8", newline="\n")
    _commit_all(seed, "feat: second commit on main")
    subprocess.run(["git", "push", "-q", "origin", "HEAD:main"], cwd=seed, check=True)

    out = _run_session_start_sync(work)

    assert "원격 짝 브랜치가 없어 origin/main 기준으로 맞췄습니다" in out
    assert "합쳐 받았습니다" not in out
    merges = subprocess.run(
        ["git", "rev-list", "--merges", "HEAD"], cwd=work, capture_output=True, text=True, check=True
    ).stdout.strip()
    assert merges == ""
    assert _is_ancestor(work, "origin/main", "HEAD")


# --- 원격 브랜치가 지워진 브랜치·원격보다 앞선 로컬 main(#978) ----------------
#
# gone 브랜치는 합쳐 받지 않고 끝난 작업이라고 알린다(병합 판정은 gh). gh 가 안 되면 검사 불능.
# 로컬 main 이 origin/main 보다 앞서 있으면 "최신" 이라 하지 않는다. 가짜 gh 를 PATH 맨 앞에 끼운다.


def _fake_gh_env(tmp_path: Path, stdout: str, exit_code: int) -> dict[str, str]:
    bin_dir = tmp_path / "fakebin"
    bin_dir.mkdir()
    (bin_dir / "gh").write_text(
        f"#!/usr/bin/env bash\nprintf '%s\\n' '{stdout}'\nexit {exit_code}\n",
        encoding="utf-8",
        newline="\n",
    )
    (bin_dir / "gh").chmod(0o755)  # Linux 는 실행 권한이 없으면 PATH 의 진짜 gh 가 대신 불린다
    return {"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}


def _setup_gone_feature(tmp_path: Path) -> tuple[Path, Path]:
    """upstream 이 있던 feature/1-thing 이 원격에서 지워지고 main 은 앞서간 (seed, work)."""
    seed, work = _setup_pushed_feature(tmp_path)
    subprocess.run(
        ["git", "--git-dir", str(tmp_path / "origin.git"), "branch", "-q", "-D", "feature/1-thing"],
        check=True,
    )
    (seed / "main.txt").write_text("from main\n", encoding="utf-8", newline="\n")
    _commit_all(seed, "feat: second commit on main")
    subprocess.run(["git", "push", "-q", "origin", "HEAD:main"], cwd=seed, check=True)
    return seed, work


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
def test_gone_브랜치가_병합됐으면_합치지_않고_끝난_작업이라_알린다(tmp_path):
    seed, work = _setup_gone_feature(tmp_path)
    before_head = _rev(work, "HEAD")

    out = _run_session_start_sync(work, extra_env=_fake_gh_env(tmp_path, "123", 0))

    assert "끝난 작업입니다(PR #123 병합됨" in out
    assert "/harness:start" in out
    assert "이미 최신 상태입니다" not in out
    assert "합쳐 받았습니다" not in out
    assert _rev(work, "HEAD") == before_head
    assert not (work / "main.txt").exists()


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
def test_gone_브랜치인데_gh_가_실패하면_검사_불능으로_알리고_합치지_않는다(tmp_path):
    seed, work = _setup_gone_feature(tmp_path)
    before_head = _rev(work, "HEAD")

    out = _run_session_start_sync(
        work, extra_env=_fake_gh_env(tmp_path, "HTTP 401: bad credentials", 1)
    )

    assert "병합됐는지 확인하지 못했습니다(검사 불능" in out
    assert "bad credentials" in out
    assert "끝난 작업입니다" not in out
    assert "이미 최신 상태입니다" not in out
    assert _rev(work, "HEAD") == before_head
    assert not (work / "main.txt").exists()


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
def test_gone_브랜치인데_병합된_PR_이_없으면_그대로_알리고_합치지_않는다(tmp_path):
    seed, work = _setup_gone_feature(tmp_path)
    before_head = _rev(work, "HEAD")

    out = _run_session_start_sync(work, extra_env=_fake_gh_env(tmp_path, "", 0))

    assert "병합된 PR 을 찾지 못했습니다" in out
    assert "끝난 작업입니다" not in out
    assert _rev(work, "HEAD") == before_head


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
def test_정상_추적_브랜치는_gh_없이_지금처럼_합쳐_받는다(tmp_path):
    seed, work = _setup_pushed_feature(tmp_path)
    (seed / "main.txt").write_text("from main\n", encoding="utf-8", newline="\n")
    _commit_all(seed, "feat: second commit on main")
    subprocess.run(["git", "push", "-q", "origin", "HEAD:main"], cwd=seed, check=True)

    # gh 가 실패해도 gone 이 아니면 부르지 않으므로 결과가 같아야 한다.
    out = _run_session_start_sync(work, extra_env=_fake_gh_env(tmp_path, "boom", 1))

    assert "origin/main 의 새 변경을 합쳐 받았습니다" in out
    assert "끝난 작업" not in out
    assert "병합됐는지 확인하지 못했습니다" not in out


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
def test_로컬_main_이_원격보다_앞서면_최신이라_하지_않고_커밋_수를_알린다(tmp_path):
    seed, work = _setup_pushed_feature(tmp_path)
    subprocess.run(["git", "switch", "-q", "main"], cwd=work, check=True)
    (work / "local.txt").write_text("stray\n", encoding="utf-8", newline="\n")
    _commit_all(work, "chore: stray commit on local main")
    (work / "local2.txt").write_text("stray2\n", encoding="utf-8", newline="\n")
    _commit_all(work, "chore: second stray commit")
    before_head = _rev(work, "HEAD")

    out = _run_session_start_sync(work)

    assert "로컬 main 에 origin/main 에 없는 커밋이 2개 있습니다" in out
    assert "섞입니다" in out
    assert "이미 최신 상태입니다" not in out
    assert _rev(work, "HEAD") == before_head


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
def test_로컬_main_이_원격과_같으면_지금처럼_최신이라_알린다(tmp_path):
    seed, work = _setup_pushed_feature(tmp_path)
    subprocess.run(["git", "switch", "-q", "main"], cwd=work, check=True)

    out = _run_session_start_sync(work)

    assert "이미 최신 상태입니다(origin/main 기준)" in out
    assert "섞입니다" not in out


# --- 미커밋 판정에서 인계 메모 제외(#59) ------------------------------------
#
# /harness:deliver 는 .superpowers/ 와 *handoff*.md 를 스테이징에서 뺀다. 두
# 훅이 그것을 "커밋되지 않은 변경" 으로 세면 deliver 로 없앨 수 없는 경고가
# 매 세션 뜬다.


def _run_stop_deliver(
    repo: Path, project_dir: Path | None = None, stdin_cwd: str | None = None
) -> str:
    env = {
        **os.environ,
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN_ROOT),
        "CLAUDE_PROJECT_DIR": str(project_dir if project_dir is not None else repo),
    }
    payload = json.dumps({"cwd": stdin_cwd}) if stdin_cwd is not None else "{}"
    done = subprocess.run(
        [_BASH, str(PLUGIN_ROOT / "hooks" / "stop-deliver.sh")],
        input=payload,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout


def _leave_handoff_only(repo: Path) -> None:
    (repo / "harness-handoff.md").write_text("메모\n", encoding="utf-8")
    (repo / "docs").mkdir()
    (repo / "docs" / "인계-handoff.md").write_text("메모\n", encoding="utf-8")
    (repo / ".superpowers").mkdir()
    (repo / ".superpowers" / "state.json").write_text("{}\n", encoding="utf-8")


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
def test_인계_메모만_남으면_stop_훅이_막지_않는다(tmp_path):
    repo = tmp_path / "project"
    _init_temp_git_repo(repo)
    _leave_handoff_only(repo)

    assert _run_stop_deliver(repo).strip() == ""


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
def test_인계_메모_말고_다른_변경이_있으면_stop_훅이_막는다(tmp_path):
    repo = tmp_path / "project"
    _init_temp_git_repo(repo)
    _leave_handoff_only(repo)
    (repo / "README.md").write_text("changed\n", encoding="utf-8", newline="\n")

    out = _run_stop_deliver(repo)

    assert '"decision"' in out and "block" in out
    assert "/harness:deliver" in out


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
def test_인계_메모만_남으면_세션_시작_훅이_미커밋_경고를_내지_않는다(tmp_path):
    repo = tmp_path / "project"
    _init_temp_git_repo(repo)
    _leave_handoff_only(repo)

    assert "커밋되지 않은 변경" not in _run_session_start_sync(repo)

    (repo / "README.md").write_text("changed\n", encoding="utf-8", newline="\n")
    out = _run_session_start_sync(repo)
    assert "커밋되지 않은 변경" in out
    assert "README.md" in out
    # "handoff" 단어 자체는 Plugin 경로(예: worktree 이름)에 섞일 수 있어 파일 이름으로 본다.
    assert "harness-handoff.md" not in out
    assert "인계-handoff.md" not in out
    assert ".superpowers" not in out


# --- 세션이 다른 worktree 로 옮겨도 stdin cwd 를 따라간다(#71) ----------------
#
# CLAUDE_PROJECT_DIR 은 세션을 "처음 연" 폴더 그대로 남는다. Claude Code 는
# 세션이 실제로 있는 위치를 훅 stdin JSON 의 `cwd` 로 넘긴다(SessionStart,
# Stop, PreToolUse 공통 필드). 여기서는 CLAUDE_PROJECT_DIR 을 저장소 A 에,
# stdin cwd 를 저장소 B 에 고정해 두고, 세 훅이 A 가 아니라 B 를 보고
# 판단하는지 확인한다.


def _ensure_branch(repo: Path, branch: str) -> None:
    """repo 의 현재 브랜치를 `branch` 로 맞춘다. init.defaultBranch 설정이
    환경마다 달라(예: master) 매번 같은 이름을 보장할 수 없으므로, 이미 그
    이름이면 건너뛰고 아니면 새로 만든다."""
    current = subprocess.run(
        ["git", "symbolic-ref", "--short", "HEAD"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    if current != branch:
        subprocess.run(["git", "checkout", "-q", "-b", branch], cwd=repo, check=True)


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
def test_stop_훅이_A가_깨끗해도_cwd인_B가_더러우면_막는다(tmp_path):
    repo_a = tmp_path / "repo-a"
    repo_b = tmp_path / "repo-b"
    _init_temp_git_repo(repo_a)
    _init_temp_git_repo(repo_b)
    (repo_b / "README.md").write_text("changed-in-b\n", encoding="utf-8", newline="\n")

    out = _run_stop_deliver(repo_b, project_dir=repo_a, stdin_cwd=str(repo_b))

    assert '"decision"' in out and "block" in out


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
def test_stop_훅이_A가_더러워도_cwd인_B가_깨끗하면_막지_않는다(tmp_path):
    repo_a = tmp_path / "repo-a"
    repo_b = tmp_path / "repo-b"
    _init_temp_git_repo(repo_a)
    _init_temp_git_repo(repo_b)
    (repo_a / "README.md").write_text("changed-in-a\n", encoding="utf-8", newline="\n")

    out = _run_stop_deliver(repo_b, project_dir=repo_a, stdin_cwd=str(repo_b))

    assert out.strip() == ""


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
def test_세션_시작_훅이_A가_아니라_cwd인_B의_브랜치를_보고한다(tmp_path):
    repo_a = tmp_path / "repo-a"
    repo_b = tmp_path / "repo-b"
    _init_temp_git_repo(repo_a)
    _init_temp_git_repo(repo_b)
    _ensure_branch(repo_a, "feature/repo-a")
    _ensure_branch(repo_b, "feature/repo-b")

    out = _run_session_start_sync(repo_b, project_dir=repo_a, stdin_cwd=str(repo_b))

    assert "현재 브랜치: feature/repo-b" in out
    assert "feature/repo-a" not in out


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
def test_세션_시작_훅이_존재하지_않는_cwd면_CLAUDE_PROJECT_DIR로_대체한다(tmp_path):
    """cwd 가 stdin 에 있어도 존재하지 않는 경로면 기존 동작(CLAUDE_PROJECT_DIR)을
    그대로 유지한다."""
    repo_a = tmp_path / "repo-a"
    _init_temp_git_repo(repo_a)
    _ensure_branch(repo_a, "feature/repo-a")
    missing = str(tmp_path / "이런-폴더는-없다")

    out = _run_session_start_sync(repo_a, project_dir=repo_a, stdin_cwd=missing)

    assert "현재 브랜치: feature/repo-a" in out


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
@pytest.mark.skipif(not _HAS_JQ, reason="jq 가 없으면 훅이 모든 git 명령을 거부한다")
def test_git_가드가_cwd인_B가_main이면_A가_feature여도_커밋을_막는다(tmp_path):
    repo_a = tmp_path / "repo-a"
    repo_b = tmp_path / "repo-b"
    _init_temp_git_repo(repo_a)
    _init_temp_git_repo(repo_b)
    _ensure_branch(repo_a, "feature/repo-a")
    _ensure_branch(repo_b, "main")

    code, out = _run_guard(
        "git commit -m test",
        env={"CLAUDE_PROJECT_DIR": str(repo_a)},
        cwd=str(repo_b),
    )

    assert code == 0
    assert out is not None
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "main 브랜치" in out["hookSpecificOutput"]["permissionDecisionReason"]


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
@pytest.mark.skipif(not _HAS_JQ, reason="jq 가 없으면 훅이 모든 git 명령을 거부한다")
def test_git_가드가_cwd인_B가_feature면_A가_main이어도_커밋을_막지_않는다(tmp_path):
    repo_a = tmp_path / "repo-a"
    repo_b = tmp_path / "repo-b"
    _init_temp_git_repo(repo_a)
    _init_temp_git_repo(repo_b)
    _ensure_branch(repo_a, "main")
    _ensure_branch(repo_b, "feature/repo-b")

    code, out = _run_guard(
        "git commit -m test",
        env={"CLAUDE_PROJECT_DIR": str(repo_a)},
        cwd=str(repo_b),
    )

    assert code == 0
    assert out is None


@pytest.mark.skipif(not _HAS_BASH, reason="bash 가 없으면 훅을 실행해 볼 수 없다")
@pytest.mark.skipif(not _HAS_JQ, reason="jq 가 없으면 훅이 모든 git 명령을 거부한다")
def test_git_가드가_존재하지_않는_cwd면_CLAUDE_PROJECT_DIR로_대체한다(tmp_path):
    """cwd 가 stdin 에 있어도 존재하지 않는 경로면 기존 동작(CLAUDE_PROJECT_DIR)을
    그대로 유지한다."""
    repo_a = tmp_path / "repo-a"
    _init_temp_git_repo(repo_a)
    _ensure_branch(repo_a, "main")
    missing = str(tmp_path / "이런-폴더는-없다")

    code, out = _run_guard(
        "git commit -m test",
        env={"CLAUDE_PROJECT_DIR": str(repo_a)},
        cwd=missing,
    )

    assert code == 0
    assert out is not None
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "main 브랜치" in out["hookSpecificOutput"]["permissionDecisionReason"]


# --- Skill 배선 전수 검사(#136) -------------------------------------------------
#
# 위의 이름 지정 검사는 스킬을 목록에 적어 둔 것만 본다. 새 스킬이 목록에서 빠져도
# 걸리도록 skills/ 아래 SKILL.md 를 전부 훑는다.

_SKILL_MDS = sorted((PLUGIN_ROOT / "skills").glob("*/SKILL.md"))


def _frontmatter_fields(text: str) -> dict[str, str]:
    assert text.startswith("---"), "frontmatter 로 시작하지 않는다"
    block = text.split("---", 2)[1]
    fields: dict[str, str] = {}
    for m in re.finditer(r"^([A-Za-z_-]+):[ \t]*(.*)$", block, re.MULTILINE):
        fields[m.group(1)] = m.group(2).strip()
    return fields


def test_스킬이_하나_이상_있다():
    assert _SKILL_MDS, "skills/*/SKILL.md 가 하나도 없다"


@pytest.mark.parametrize("skill_md", _SKILL_MDS, ids=lambda p: p.parent.name)
def test_모든_스킬의_name_이_디렉터리_이름과_같고_description_이_있다(skill_md):
    fields = _frontmatter_fields(skill_md.read_text(encoding="utf-8"))
    assert fields.get("name") == skill_md.parent.name, (
        f"{skill_md} 의 name({fields.get('name')!r}) 이 디렉터리 이름과 다르다"
    )
    assert fields.get("description"), f"{skill_md} 에 description 이 없거나 비어 있다"


# https://code.claude.com/docs/en/skills.md 의 frontmatter reference 표에 있는 필드(#147).
# 문서는 모르는 필드를 오류 없이 무시한다고 하므로, 오타가 조용히 묻히지 않게 막는다.
_SKILL_FRONTMATTER_FIELDS = {
    "name", "description", "when_to_use", "argument-hint", "arguments",
    "disable-model-invocation", "user-invocable", "allowed-tools",
    "disallowed-tools", "model", "effort", "context", "agent", "background",
    "hooks", "paths", "shell", "metadata", "license", "compatibility",
}


@pytest.mark.parametrize("skill_md", _SKILL_MDS, ids=lambda p: p.parent.name)
def test_스킬_frontmatter_필드는_공식_지원_목록_안에_있고_compatibility_는_500자_이하다(skill_md):
    fields = _frontmatter_fields(skill_md.read_text(encoding="utf-8"))
    unknown = sorted(set(fields) - _SKILL_FRONTMATTER_FIELDS)
    assert not unknown, f"{skill_md} 에 공식 문서에 없는 frontmatter 필드가 있다: {unknown}"
    assert len(fields.get("compatibility", "")) <= 500, f"{skill_md} compatibility 가 500자를 넘는다"


_PLUGIN_REL_REF = re.compile(r"\.\./\.\./(?:rules|conventions)/[A-Za-z0-9_.\-]+\.md")


@pytest.mark.parametrize("skill_md", _SKILL_MDS, ids=lambda p: p.parent.name)
def test_스킬이_참조한_규칙_문서가_실제로_있다(skill_md):
    """`../../rules/x.md`, `../../conventions/x.md` 는 스킬 디렉터리 기준이다. 문서
    이름을 바꾸거나 지우고 스킬을 안 고치면 조용히 깨지므로 존재를 확인한다."""
    text = skill_md.read_text(encoding="utf-8")
    missing = [
        ref
        for ref in sorted(set(_PLUGIN_REL_REF.findall(text)))
        if not (skill_md.parent / ref).is_file()
    ]
    assert not missing, f"{skill_md} 가 없는 문서를 참조한다: {missing}"


# --- agents 전수 검사(#139) -----------------------------------------------------
#
# agents/*.md 는 서브에이전트 하나다. 모델과 쓰기 금지를 정의가 고정하므로 그 값이
# 빠지거나 바뀌면 걸리도록 전수로 훑는다.

_AGENT_MDS = sorted((PLUGIN_ROOT / "agents").glob("*.md"))
_READ_ONLY_AGENTS = {"researcher", "reviewer"}
# Plugin agents 에서는 무시되는 필드(공식 문서). 써도 동작하지 않으니 못 쓰게 한다.
_IGNORED_AGENT_FIELDS = ("permissionMode", "hooks", "mcpServers", "initialPrompt")


def test_에이전트가_하나_이상_있다():
    assert _AGENT_MDS, "agents/*.md 가 하나도 없다"


@pytest.mark.parametrize("agent_md", _AGENT_MDS, ids=lambda p: p.stem)
def test_모든_에이전트의_name_이_파일_이름과_같고_description_과_model_이_있다(agent_md):
    fields = _frontmatter_fields(agent_md.read_text(encoding="utf-8"))
    assert fields.get("name") == agent_md.stem, (
        f"{agent_md} 의 name({fields.get('name')!r}) 이 파일 이름과 다르다"
    )
    assert fields.get("description"), f"{agent_md} 에 description 이 없거나 비어 있다"
    assert fields.get("model") == "sonnet", f"{agent_md} 의 model 이 sonnet 이 아니다"


@pytest.mark.parametrize("agent_md", _AGENT_MDS, ids=lambda p: p.stem)
def test_에이전트는_Plugin_에서_무시되는_필드를_쓰지_않는다(agent_md):
    fields = _frontmatter_fields(agent_md.read_text(encoding="utf-8"))
    used = [f for f in _IGNORED_AGENT_FIELDS if f in fields]
    assert not used, f"{agent_md} 가 Plugin agents 에서 무시되는 필드를 쓴다: {used}"


@pytest.mark.parametrize(
    "agent_md",
    [p for p in _AGENT_MDS if p.stem in _READ_ONLY_AGENTS],
    ids=lambda p: p.stem,
)
def test_읽기_전용_에이전트는_쓰기_도구를_disallowedTools_로_뺀다(agent_md):
    """허용 목록(tools) 대신 금지 목록을 쓴다. 허용 목록은 MCP 조회 도구까지 막는데, MCP 서버
    이름은 사용자마다 달라 하나씩 나열할 수 없다."""
    fields = _frontmatter_fields(agent_md.read_text(encoding="utf-8"))
    assert "tools" not in fields, f"{agent_md} 가 tools 허용 목록을 쓴다(MCP 조회까지 막힌다)"
    denied = {t.strip() for t in fields.get("disallowedTools", "").split(",") if t.strip()}
    missing = {"Write", "Edit", "NotebookEdit"} - denied
    assert not missing, f"{agent_md} 의 disallowedTools 에 쓰기 도구가 빠졌다: {sorted(missing)}"


def test_읽기_전용_에이전트_둘이_모두_있다():
    assert _READ_ONLY_AGENTS <= {p.stem for p in _AGENT_MDS}


def test_plugin_json_에_agents_키가_없다():
    """agents 키를 넣으면 agents/ 자동 탐색을 대체한다."""
    plugin_json = json.loads(
        (PLUGIN_ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")
    )
    assert "agents" not in plugin_json


# --- 병합 가드: 먼저 병합해야 하는 PR 이 열려 있으면 거부(#370) --------------------
#
# 가짜 uvx 는 checker.pr_queue 호출에 FAKE_PRQ_B64(base64 로 담은 stdout)와 FAKE_PRQ_RC 로 답한다.


def _merge_with_queue(tmp_path: Path, stdout: str | None, rc: int = 0, command: str = "gh pr merge 123 -R owner/repo"):
    payload = json.dumps({"requires_human": False, "paths": [], "pr": 1, "repo": "x/y"})
    bin_dir = _make_dispatch_uvx(tmp_path, payload, 0)
    log = tmp_path / "uvx.log"
    env = {"FAKE_UVX_LOG": str(log), "FAKE_PRQ_RC": str(rc)}
    if stdout is not None:
        env["FAKE_PRQ_B64"] = base64.b64encode(stdout.encode("utf-8")).decode("ascii")
    code, out = _run_guard_with_fake_uvx(command, bin_dir, env)
    assert code == 0
    lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return out, lines


@_needs_hook_env
def test_앞_PR_이_없으면_순서_검사를_통과하고_엔진을_PR_번호로_부른다(tmp_path):
    out, log = _merge_with_queue(tmp_path, None)
    assert out is None
    assert any("checker.pr_queue --repo owner/repo --pr 123 --json" in ln for ln in log)


@_needs_hook_env
def test_앞_PR_이_열려_있으면_이유와_함께_거부한다(tmp_path):
    payload = json.dumps({
        "status": "ok", "pr": 123,
        "before": [
            {"number": 120, "title": "먼저 할 일", "url": "https://github.com/owner/repo/pull/120",
             "reasons": ["본문의 먼저: 줄"]},
            {"number": 121, "title": "url 없는 PR", "reasons": []},  # url 이 없으면 저장소와 번호로 만든다
        ],
    }, ensure_ascii=False)
    out, log = _merge_with_queue(tmp_path, payload, 1)
    reason = _reason(out)
    assert "[#120](https://github.com/owner/repo/pull/120) 먼저 할 일" in reason
    assert "[#121](https://github.com/owner/repo/pull/121) url 없는 PR" in reason
    assert "[PR #123](https://github.com/owner/repo/pull/123) 보다" in reason
    assert "본문의 먼저: 줄" in reason
    assert "먼저 [#120](https://github.com/owner/repo/pull/120) 을 병합" in reason
    assert "먼저:" in reason and "/harness:prs" in reason
    # 순서 검사에서 막히면 뒤의 승인·위험도 검사는 부르지 않는다.
    assert not any("check-pr" in ln or "check-human-merge" in ln or "checker.risk_gate" in ln for ln in log)


@_needs_hook_env
def test_순서를_정하지_못하면_통과시키지_않고_사유를_보인다(tmp_path):
    payload = json.dumps({"status": "cannot_check", "message": "PR 상태 확인 불능 — PR #123 는 순서 판정 불능(순환)"},
                         ensure_ascii=False)
    out, _ = _merge_with_queue(tmp_path, payload, 2)
    reason = _reason(out)
    assert "확인하지 못해 merge 를 막습니다" in reason
    assert "순환" in reason
    assert "/harness:prs" in reason


@_needs_hook_env
def test_순서_검사_엔진이_JSON_아닌_출력으로_실패해도_거부한다(tmp_path):
    out, _ = _merge_with_queue(tmp_path, "Traceback: 엔진 오류", 1)
    reason = _reason(out)
    assert "확인하지 못해 merge 를 막습니다" in reason
    assert "Traceback" in reason


@_needs_hook_env
def test_순서_검사가_ok_인데_종료코드가_이상하면_거부한다(tmp_path):
    out, _ = _merge_with_queue(tmp_path, json.dumps({"status": "ok", "pr": 123, "before": []}), 3)
    assert "확인하지 못해" in _reason(out)


# --- 병합 가드: 산출 엑셀이 낡은 SRS 산출 PR(#976) -----------------------------
#
# 가짜 uvx 가 `checker.srs_export_check merge-guard` 에만 정한 답을 내고, 나머지(SRS 승인 등)는 모두 통과시킨다.


def _make_export_guard_uvx(tmp_path: Path, stdout: str, rc: int) -> Path:
    bin_dir = tmp_path / "export-guard-bin"
    bin_dir.mkdir()
    ok_b64 = base64.b64encode(
        json.dumps({"touches_ssot": False, "approved": True, "requires_human": False, "paths": []}).encode("utf-8")
    ).decode("ascii")
    out_b64 = base64.b64encode(stdout.encode("utf-8")).decode("ascii")
    script = bin_dir / "uvx"
    script.write_text(
        _fake_uvx_prelude()
        + 'case "$*" in\n'
        f"  *checker.srs_export_check*merge-guard*) printf '%s' '{out_b64}' | base64 -d; exit {rc} ;;\n"
        f"  *) printf '%s' '{ok_b64}' | base64 -d; exit 0 ;;\n"
        "esac\n",
        encoding="utf-8",
        newline="\n",
    )
    script.chmod(0o755)
    _add_fake_gh(bin_dir)
    return bin_dir


@_needs_hook_env
def test_산출_PR_이_아니면_엑셀_확인을_통과한다(tmp_path):
    bin_dir = _make_export_guard_uvx(tmp_path, json.dumps({"status": "pass", "reason": "not_applicable"}), 0)
    log = tmp_path / "uvx.log"
    code, out = _run_guard_with_fake_uvx("gh pr merge 123 -R owner/repo", bin_dir, {"FAKE_UVX_LOG": str(log)})
    assert code == 0 and out is None
    assert "checker.srs_export_check merge-guard --repo owner/repo --pr 123" in log.read_text(encoding="utf-8")


@_needs_hook_env
def test_산출_PR_의_SRS_가_main_과_같으면_엑셀_확인을_통과한다(tmp_path):
    bin_dir = _make_export_guard_uvx(tmp_path, json.dumps({"status": "pass", "reason": "산출 PR 의 SRS 가 base 와 같습니다"}), 0)
    code, out = _run_guard_with_fake_uvx("gh pr merge 123 -R owner/repo", bin_dir)
    assert code == 0 and out is None


@_needs_hook_env
def test_엑셀을_만든_뒤_main_의_SRS_가_바뀌었으면_병합을_거부한다(tmp_path):
    stale = json.dumps({"status": "stale", "reason": "엑셀을 만든 뒤 main 의 SRS 가 바뀌었습니다.", "next": "다음: x"})
    bin_dir = _make_export_guard_uvx(tmp_path, stale, 1)
    code, out = _run_guard_with_fake_uvx("gh pr merge 123 -R owner/repo", bin_dir)
    assert code == 0 and out is not None
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    reason = out["hookSpecificOutput"]["permissionDecisionReason"]
    assert "엑셀을 만든 뒤 main 의 SRS 가 바뀌었다" in reason and "백로그 뽑아 줘" in reason and "다음:" in reason


@_needs_hook_env
def test_엑셀_확인이_검사_불능이면_통과가_아니라_거부한다(tmp_path):
    cannot = json.dumps({"status": "cannot_check", "message": "gh 실패"})
    bin_dir = _make_export_guard_uvx(tmp_path, cannot, 2)
    code, out = _run_guard_with_fake_uvx("gh pr merge 123 -R owner/repo", bin_dir)
    assert out is not None and out["hookSpecificOutput"]["permissionDecision"] == "deny"
    reason = out["hookSpecificOutput"]["permissionDecisionReason"]
    assert "확인하지 못해" in reason and "통과시키지 않습니다" in reason


@_needs_hook_env
def test_엑셀_확인_출력이_json_이_아니면_거부한다(tmp_path):
    bin_dir = _make_export_guard_uvx(tmp_path, "이것은 JSON 이 아니다", 0)
    code, out = _run_guard_with_fake_uvx("gh pr merge 123 -R owner/repo", bin_dir)
    assert out is not None and out["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_plugin_json_과_새_소식_파일은_JSON_으로_읽히고_키가_겹치지_않는다():
    """#1075 병합 때 웹 충돌 해결이 version 줄 둘과 깨진 whats_new.json 을 main 에 남겼다. 같은 일을 PR 검사에서 막는다."""
    def strict(pairs):
        keys = [k for k, _ in pairs]
        assert len(keys) == len(set(keys)), f"같은 키가 두 번 있다: {keys}"
        return dict(pairs)

    console = PLUGIN_ROOT / "console"
    for path in [PLUGIN_ROOT / ".claude-plugin" / "plugin.json", console / "whats_new.json", *sorted((console / "whats_new.d").glob("*.json"))]:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=strict)
        if path.parent.name == "whats_new.d":
            # version 은 릴리즈 때 release-tag 가 매긴다(#1089). PR 이 막 더한 조각에는 없다.
            assert isinstance(data.get("lines"), list), path.name
            assert "version" not in data or isinstance(data["version"], str), path.name
