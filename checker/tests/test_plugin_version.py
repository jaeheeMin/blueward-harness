"""#1089 — PR 이 plugin.json version 을 바꾸지 않았는지 검사(예전 #136 올림 검사를 뒤집음)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from checker.plugin_version import PLUGIN_JSON, WHATS_NEW_DIR, _is_released, is_reusable_workflow, judge, judge_fragments, main, parse_version

REPO_ROOT = Path(__file__).resolve().parents[2]
SKILL = "plugins/harness/skills/start/SKILL.md"


@pytest.mark.parametrize(
    "text, expected",
    [("0.10.17", (0, 10, 17)), ("1.0", (1, 0)), (" 2.3.4 ", (2, 3, 4))],
)
def test_version_을_정수_튜플로_읽는다(text, expected):
    assert parse_version(text) == expected


def test_version_은_문자열이_아니라_정수로_비교한다():
    assert parse_version("0.10.9") < parse_version("0.10.17")


@pytest.mark.parametrize("bad", ["", "abc", "1.x.0", "1..2", "v1.0.0", "1.0.0-rc1", None, 3])
def test_version_형식이_틀리면_예외다(bad):
    with pytest.raises(ValueError):
        parse_version(bad)


def test_plugin_json_을_안_건드리면_무엇을_바꿔도_통과한다():
    # 버전은 릴리즈 때 Actions 가 올린다(#1089). 배포되는 파일을 바꿔도 PR 은 version 을 올리지 않는다.
    for files in (["README.md"], ["checker/engine.py"], [SKILL], ["pyproject.toml", "scripts/risk_gate.py"], []):
        assert judge(files, "0.10.17", "0.10.17").code == 0, files


def test_PR_이_version_을_올리면_실패한다():
    v = judge([SKILL, PLUGIN_JSON], "0.10.17", "0.10.18")
    assert v.code == 1
    assert "버전은 릴리즈 때 Actions 가 올린다" in v.message
    assert "다음:" in v.message and "0.10.17" in v.message


def test_PR_이_version_을_내려도_실패한다():
    assert judge([PLUGIN_JSON], "0.10.17", "0.10.9").code == 1


def test_plugin_json_의_다른_칸만_바꾸면_통과한다():
    assert judge([PLUGIN_JSON], "0.10.17", "0.10.17").code == 0


def test_workflow_call_을_가진_yaml_만_재사용_워크플로로_본다():
    assert is_reusable_workflow("name: x\non:\n  workflow_call:\n    inputs: {}\n")
    assert not is_reusable_workflow("name: x\non:\n  push:\n")
    assert not is_reusable_workflow("# 부르는 쪽: workflow_call: 로 부른다\non: push\n")


@pytest.mark.parametrize(
    "path, released",
    [
        (SKILL, True), ("checker/engine.py", True), ("pyproject.toml", True), ("uv.lock", True),
        ("scripts/risk_gate.py", True), ("checker/tests/test_x.py", False), ("checker/README.md", False),
        ("checker_notes/a.md", False), ("scripts_old/x.py", False), ("docs/status.md", False),
    ],
)
def test_배포되는_파일_범위(path, released):
    assert _is_released(path) is released


def test_재사용_워크플로만_배포물이다():
    wf = ".github/workflows/pr-checks.yml"
    assert _is_released(wf, frozenset({wf}))
    assert not _is_released(".github/workflows/checker.yml", frozenset({wf}))


@pytest.mark.parametrize("bad", ["", "latest", "1.a"])
def test_version_형식이_틀리면_통과가_아니라_판정_불가다(bad):
    v = judge([PLUGIN_JSON], "0.10.17", bad)
    assert v.code == 2
    assert "다음:" in v.message


def test_형식이_틀려도_plugin_json_을_안_건드렸으면_따지지_않는다():
    assert judge(["README.md"], "0.10.17", "latest").code == 0


def test_새_조각에_version_이_없으면_통과한다():
    assert judge_fragments({WHATS_NEW_DIR + "1089.json": '{"lines": ["줄"]}'}).code == 0
    assert judge_fragments({}).code == 0


def test_새_조각에_version_을_적으면_실패한다():
    v = judge_fragments({WHATS_NEW_DIR + "1089.json": '{"version": "0.10.336", "lines": ["줄"]}'})
    assert v.code == 1 and "버전은 릴리즈 때 Actions 가 올린다" in v.message and "1089.json" in v.message


@pytest.mark.parametrize("text", ["{ 깨짐", '{"lines": "줄"}', '["줄"]', '{"lines": [1]}'])
def test_새_조각_모양이_틀리면_실패한다(text):
    assert judge_fragments({WHATS_NEW_DIR + "1.json": text}).code == 1


# --- git 을 실제로 쓰는 진입점 ------------------------------------------------


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=cwd, check=True, capture_output=True,
    )


def _write(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")


def _plugin_json(version: str) -> str:
    return json.dumps({"name": "harness", "version": version})


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    """main 에 version 0.1.0 인 plugin.json 이 있고, feat 브랜치로 옮겨 간 저장소."""
    _git(tmp_path, "init", "-q", "-b", "main")
    _write(tmp_path, PLUGIN_JSON, _plugin_json("0.1.0"))
    _write(tmp_path, SKILL, "원본\n")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "base")
    _git(tmp_path, "checkout", "-q", "-b", "feat")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _commit(repo: Path) -> None:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "change")


def test_진입점_배포되는_파일만_바꾸면_0(repo):
    _write(repo, SKILL, "바뀜\n")
    _write(repo, ".github/workflows/pr-checks.yml", "on:\n  workflow_call:\n")
    _commit(repo)
    assert main(["--base", "main"]) == 0


def test_진입점_version_을_올리면_1(repo, capsys):
    _write(repo, SKILL, "바뀜\n")
    _write(repo, PLUGIN_JSON, _plugin_json("0.1.1"))
    _commit(repo)
    assert main(["--base", "main"]) == 1
    assert "버전은 릴리즈 때 Actions 가 올린다" in capsys.readouterr().err


def test_진입점_base_를_못_읽으면_통과가_아니라_2(repo, capsys):
    _write(repo, SKILL, "바뀜\n")
    _commit(repo)
    assert main(["--base", "없는-ref"]) == 2
    assert "검사 불능" in capsys.readouterr().err


def test_진입점_plugin_json_이_깨졌으면_2(repo):
    _write(repo, PLUGIN_JSON, "{ 깨짐")
    _commit(repo)
    assert main(["--base", "main"]) == 2


def test_스크립트가_모듈_진입점을_부른다(repo):
    _write(repo, PLUGIN_JSON, _plugin_json("0.2.0"))
    _commit(repo)
    done = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "check_plugin_version.py"), "--base", "main"],
        cwd=repo, capture_output=True, text=True, encoding="utf-8",
        env={**os.environ, "PYTHONPATH": str(REPO_ROOT)},
    )
    assert done.returncode == 1


def test_진입점_새_조각에_version_을_적으면_1(repo, capsys):
    _write(repo, WHATS_NEW_DIR + "7.json", '{"version": "0.1.1", "lines": ["줄"]}')
    _commit(repo)
    assert main(["--base", "main"]) == 1
    assert "7.json" in capsys.readouterr().err


def test_진입점_새_조각에_version_이_없으면_0(repo):
    _write(repo, WHATS_NEW_DIR + "7.json", '{"lines": ["줄"]}')
    _commit(repo)
    assert main(["--base", "main"]) == 0


def test_진입점_이미_있던_조각의_version_은_따지지_않는다(repo):
    # main 에 이미 있는 조각은 release-tag 가 version 을 매긴 것이다. PR 이 줄만 고쳐도 통과한다.
    _git(repo, "checkout", "-q", "main")
    _write(repo, WHATS_NEW_DIR + "6.json", '{"version": "0.1.0", "lines": ["옛 줄"]}')
    _commit(repo)
    _git(repo, "checkout", "-q", "-b", "feat2")
    _write(repo, WHATS_NEW_DIR + "6.json", '{"version": "0.1.0", "lines": ["고친 줄"]}')
    _commit(repo)
    assert main(["--base", "main"]) == 0
