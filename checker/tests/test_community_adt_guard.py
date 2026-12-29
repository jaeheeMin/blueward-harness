"""공식 SAP 경로만 쓰는 프로젝트에서 예전 커뮤니티 ADT MCP 도구를 막는 훅(#1164) 테스트."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from checker.tests.test_plugin_layout import PLUGIN_ROOT

HOOKS_DIR = PLUGIN_ROOT / "hooks"
sys.path.insert(0, str(HOOKS_DIR))
import adt_tiers  # noqa: E402

BASE = """\
system: Z5U
servers:
  abap-adt-z5u:
    client: "100"
    writes_allowed: false
  abap-adt-z5u-dev:
    client: "080"
    writes_allowed: true
write_tools:
  - setObjectSource
"""
OFFICIAL = "official_only: true\n" + BASE
DEFAULTS = adt_tiers.load_defaults()


def _decide(tool: str, text: str | None, env: dict | None = None) -> adt_tiers.Decision:
    tiers = None if text is None else adt_tiers.parse_tiers(text)
    return adt_tiers.decide_official_only(tool, tiers, DEFAULTS, env or {})


@pytest.mark.parametrize("tool", ["searchObject", "getObjectSource", "deleteObject", "lock", "setObjectSource"])
@pytest.mark.parametrize("server", ["abap-adt-z5u", "abap-adt-z5u-dev"])
def test_official_only_면_커뮤니티_서버의_읽기_쓰기_모두_막는다(server, tool):
    d = _decide(f"mcp__{server}__{tool}", OFFICIAL)
    assert d.kind == "deny" and "official_only" in d.reason and "sap-handoff" in d.reason


@pytest.mark.parametrize("tool", [
    "mcp__adt-vscode__abap_object_edit_file",          # 공식 ADT MCP
    "mcp__abap-adt-z5u-dev__abap_object_create",       # 접두어가 abap_ 면 공식 도구로 본다
    "mcp__claude-artifacts__read_artifact",            # servers 에 없는 서버
    "Bash",
])
def test_공식_도구와_관계없는_도구는_통과한다(tool):
    assert _decide(tool, OFFICIAL).kind == "pass"


def test_official_only_가_없거나_false_거나_파일이_없으면_지금_동작_그대로다():
    for text in (BASE, "official_only: false\n" + BASE, None):
        assert _decide("mcp__abap-adt-z5u-dev__deleteObject", text).kind == "pass"


def test_개인_설정_환경변수로_관리자_시험_때만_푼다():
    tool = "mcp__abap-adt-z5u-dev__deleteObject"
    assert _decide(tool, OFFICIAL, {adt_tiers.COMMUNITY_OVERRIDE_ENV: "1"}).kind == "pass"
    assert _decide(tool, OFFICIAL, {adt_tiers.COMMUNITY_OVERRIDE_ENV: "true"}).kind == "deny"


def test_official_only_값이_불이_아니면_검사_불능이다():
    with pytest.raises(adt_tiers.TiersError):
        adt_tiers.parse_tiers("official_only: yes\n" + BASE)


def _matcher() -> str:
    hooks = json.loads((HOOKS_DIR / "hooks.json").read_text(encoding="utf-8"))
    found = [e["matcher"] for e in hooks["hooks"]["PreToolUse"]
             for h in e["hooks"] if "community_adt_guard.py" in h.get("command", "")]
    assert len(found) == 1
    return found[0]


@pytest.mark.parametrize("tool", ["mcp__abap-adt-z5u__searchObject", "mcp__x__getObjectSource",
                                  "mcp__adt-vscode__abap_object_read_file"])
def test_매처가_모든_mcp_도구를_잡는다(tool):
    assert re.fullmatch(_matcher(), tool)


@pytest.fixture(scope="module")
def hook(tmp_path_factory) -> Path:
    dest = tmp_path_factory.mktemp("installed") / "harness"
    shutil.copytree(PLUGIN_ROOT, dest)
    return dest / "hooks" / "community_adt_guard.py"


def _run(hook: Path, repo: Path, tool: str, env_extra: dict | None = None) -> dict | None:
    env = {k: v for k, v in os.environ.items() if k != adt_tiers.COMMUNITY_OVERRIDE_ENV}
    env.update(env_extra or {})
    done = subprocess.run([sys.executable, str(hook)],
                          input=json.dumps({"tool_name": tool, "tool_input": {}, "cwd": str(repo)}),
                          capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout) if done.stdout.strip() else None


def _repo(tmp_path: Path, text: str) -> Path:
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / "env").mkdir()
    (repo / "env" / "adt-tiers.yaml").write_text(text, encoding="utf-8")
    return repo


def test_훅_official_only_프로젝트의_커뮤니티_도구를_거절한다(hook, tmp_path):
    out = _run(hook, _repo(tmp_path, OFFICIAL), "mcp__abap-adt-z5u-dev__deleteObject")
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_훅_공식_도구와_다른_프로젝트는_아무것도_내지_않는다(hook, tmp_path):
    assert _run(hook, _repo(tmp_path, OFFICIAL), "mcp__adt-vscode__abap_object_create") is None
    assert _run(hook, _repo(tmp_path / "b", BASE), "mcp__abap-adt-z5u-dev__deleteObject") is None


def test_훅_환경변수로_풀린다(hook, tmp_path):
    out = _run(hook, _repo(tmp_path, OFFICIAL), "mcp__abap-adt-z5u-dev__deleteObject",
               {adt_tiers.COMMUNITY_OVERRIDE_ENV: "1"})
    assert out is None


def test_훅_파일이_깨졌고_official_only_와_서버가_보이면_거절한다(hook, tmp_path):
    broken = "official_only: true\nservers:\n  abap-adt-z5u-dev:\n    writes_allowed: maybe\nwrite_tools: [x]\n"
    out = _run(hook, _repo(tmp_path, broken), "mcp__abap-adt-z5u-dev__searchObject")
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert _run(hook, _repo(tmp_path / "b", broken), "mcp__claude-artifacts__read_artifact") is None
