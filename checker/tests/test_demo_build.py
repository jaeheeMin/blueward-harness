"""demo/build.sh 가 시연용 데모 저장소를 저장소 밖에 만드는지 본다(#1088)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
BUILD = REPO / "demo" / "build.sh"

# 데모는 맥에서 만든다. Windows 의 bash 는 WSL 스텁일 수 있고 경로 모양도 달라 건너뛴다.
pytestmark = pytest.mark.skipif(os.name == "nt" or shutil.which("uv") is None or shutil.which("git") is None,
                                reason="uv 와 git 이 있는 macOS·Linux 에서만 데모 저장소를 만든다")


def _build(dest: Path, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(BUILD), *args, "--dest", str(dest)],
                          capture_output=True, text=True, timeout=300, env=env)


def test_builds_both_projects_with_first_commit(tmp_path):
    r = _build(tmp_path, "all")
    assert r.returncode == 0, r.stderr
    for name in ("haeden", "daon"):
        out = tmp_path / name
        # scaffold 결과(기준 폴더)와 원본(입력 자료)이 함께 있어야 한다
        assert (out / "templates" / "harness" / "SRS.md").is_file()
        assert (out / "rules" / "spec.yaml").is_file()
        assert any((out / "자료").glob("회의록_*.md"))
        log = subprocess.run(["git", "-C", str(out), "log", "--oneline"],
                             capture_output=True, text=True, check=True).stdout.strip().splitlines()
        assert len(log) == 1
        status = subprocess.run(["git", "-C", str(out), "status", "--porcelain"],
                                capture_output=True, text=True, check=True).stdout
        assert status == ""


def test_haeden_gets_generated_xlsx_and_local_mcp_path(tmp_path):
    r = _build(tmp_path, "haeden")
    assert r.returncode == 0, r.stderr
    out = tmp_path / "haeden"
    assert (out / "자료" / "현행_유통기한임박재고관리.xlsx").is_file()
    mcp = json.loads((out / ".mcp.json").read_text(encoding="utf-8"))
    args = [a for s in mcp["mcpServers"].values() for a in s["args"]]
    assert not any("__DEMO_TOOLS__" in a for a in args)
    assert all(Path(a).is_file() for a in args if a.endswith(".py"))


def test_existing_folder_is_not_overwritten(tmp_path):
    out = tmp_path / "haeden"
    out.mkdir()
    (out / "keep.txt").write_text("x", encoding="utf-8")
    git = ["git", "-C", str(out), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run(git[:3] + ["init", "-q"], check=True)
    subprocess.run(git + ["add", "-A"], check=True)
    subprocess.run(git + ["commit", "-qm", "keep"], check=True)
    r = _build(tmp_path, "haeden")
    assert r.returncode == 0
    assert "건너뜁니다" in r.stderr
    assert sorted(p.name for p in out.iterdir()) == [".git", "keep.txt"]


def test_unknown_argument_fails(tmp_path):
    r = _build(tmp_path, "nope")
    assert r.returncode == 2


def test_folder_without_commit_is_an_error(tmp_path):
    out = tmp_path / "haeden"
    out.mkdir()
    subprocess.run(["git", "-C", str(out), "init", "-q"], check=True)
    r = _build(tmp_path, "haeden")
    assert r.returncode == 1
    assert "커밋이 없는" in r.stderr


def test_failure_midway_leaves_no_half_built_repo(tmp_path):
    # xlsx 생성 단계만 실패시키는 uv 래퍼. 나머지 uv 호출은 진짜 uv 로 넘긴다.
    bindir = tmp_path / "bin"
    bindir.mkdir()
    real_uv = shutil.which("uv")
    wrapper = bindir / "uv"
    wrapper.write_text(
        "#!/usr/bin/env bash\n"
        'case "$*" in *make_haeden_xlsx*) exit 7 ;; esac\n'
        f'exec "{real_uv}" "$@"\n', encoding="utf-8")
    wrapper.chmod(0o755)
    env = {**os.environ, "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}"}
    dest = tmp_path / "out"
    r = _build(dest, "all", env=env)
    assert r.returncode == 1
    assert not (dest / "haeden").exists()
    assert not list(dest.glob(".haeden.tmp.*"))
    # 앞 프로젝트가 실패해도 뒤 프로젝트는 만든다
    assert (dest / "daon" / ".git").is_dir()


def test_dest_without_value_fails(tmp_path):
    r = subprocess.run(["bash", str(BUILD), "haeden", "--dest"], capture_output=True, text=True)
    assert r.returncode == 2
