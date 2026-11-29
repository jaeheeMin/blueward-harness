"""PR 이 plugin.json version 을 바꾸지 않았는지 검사한다(#1089. 예전에는 올렸는지 검사했다, #136·#149).

버전은 PR 이 아니라 병합 뒤 Actions(`.github/workflows/release-tag.yml`)가 올린다. 배포되는 파일이 main 에
들어오면 그 워크플로가 다음 패치 버전을 정해 plugin.json 과 새 소식 조각에 매기고 봇 커밋으로 push 한 뒤
`v{version}`·`stable` 태그를 붙인다. PR 마다 version 줄을 고치면 열린 PR 끼리 늘 같은 줄에서 충돌했다.

`_is_released` 는 배포되는 파일의 범위다(release-tag.yml 의 paths 와 같아야 한다 — 시험이 맞춘다).
`checker/tests/` 와 `checker/` 안의 `*.md` 문서는 배포되는 코드가 아니므로 제외한다.

판정(`judge`)은 입력만 보는 순수 함수이고, git 을 읽는 일은 `main` 이 한다.

새로 더한 새 소식 조각(`whats_new.d/*.json`)에 `version` 을 적었는지도 본다(`judge_fragments`).

종료코드: 0 통과(plugin.json version 이 그대로이고 새 조각에 version 이 없음), 1 PR 이 version 을 바꿨거나
조각에 version 을 적었음, 2 판정 불가.
읽지 못한 것을 통과로 답하지 않는다(원칙 7).
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass

PLUGIN_DIR = "plugins/harness/"
ENGINE_DIR = "checker/"
ENGINE_TESTS_DIR = "checker/tests/"
SCRIPTS_DIR = "scripts/"
WORKFLOWS_DIR = ".github/workflows/"
# 엔진 패키지의 의존성과 설정. 바뀌면 엔진이 달라진다.
ENGINE_BUILD_FILES = ("pyproject.toml", "uv.lock")
PLUGIN_JSON = "plugins/harness/.claude-plugin/plugin.json"
# 새 소식 조각. PR 은 `{"lines": [...]}` 만 쓰고, version 은 병합 뒤 release-tag 가 매긴다(#1089).
WHATS_NEW_DIR = "plugins/harness/console/whats_new.d/"


@dataclass(frozen=True)
class Verdict:
    code: int
    message: str


def parse_version(text: object) -> tuple[int, ...]:
    """`0.10.17` 을 `(0, 10, 17)` 로. 점으로 나눈 정수만 받는다(`0.10.9 < 0.10.17`)."""
    if not isinstance(text, str):
        raise ValueError(f"version 이 문자열이 아니다: {text!r}")
    parts = text.strip().split(".")
    if not all(p.isascii() and p.isdigit() for p in parts):
        raise ValueError(f"version 형식이 점으로 나눈 정수가 아니다: {text!r}")
    return tuple(int(p) for p in parts)


def _is_released(path: str, reusable_workflows: frozenset[str] = frozenset()) -> bool:
    """배포되는(병합되면 release-tag 가 새 버전을 매기는) 파일인가.

    배포 대상: `plugins/harness/` 전부, 엔진(`checker/`. 시험 `checker/tests/` 와 안의 `*.md`
    문서는 제외), `pyproject.toml`·`uv.lock`, `scripts/`, 그리고 Project Repository 가 부르는
    재사용 워크플로(`workflow_call` 을 가진 `.github/workflows/*.yml`, 목록은 호출하는 쪽이 넘긴다).
    `.github/workflows/release-tag.yml` 이나 `checker.yml` 같은 이 저장소 전용 워크플로는 배포물이 아니다.
    """
    if path.startswith(PLUGIN_DIR):
        return True
    if path.startswith(ENGINE_DIR):
        return not path.startswith(ENGINE_TESTS_DIR) and not path.endswith(".md")
    if path in ENGINE_BUILD_FILES or path.startswith(SCRIPTS_DIR):
        return True
    return path in reusable_workflows


RELEASE_HINT = "버전은 병합 뒤 Actions 가 올린다"


def judge(changed_files: list[str], base_version: str, head_version: str) -> Verdict:
    """PR 이 plugin.json version 을 바꿨으면 1. plugin.json 을 안 건드렸거나 version 이 같으면 0."""
    if PLUGIN_JSON not in changed_files:
        return Verdict(0, f"plugin.json 을 바꾸지 않았다. {RELEASE_HINT}.")
    try:
        base = parse_version(base_version)
        head = parse_version(head_version)
    except ValueError as e:
        return Verdict(
            2,
            f"version 을 읽지 못해 검사하지 못했다({e}). 통과시키지 않는다. "
            f"다음: {PLUGIN_JSON} 의 version 을 base 와 같은 값으로 되돌리십시오.",
        )
    if head == base:
        return Verdict(0, f"plugin.json version 이 base 와 같다({base_version}). {RELEASE_HINT}.")
    return Verdict(
        1,
        f"이 PR 이 plugin.json version 을 바꿨다(base {base_version}, 지금 {head_version}). "
        f"{RELEASE_HINT}(release-tag.yml, #1089). PR 이 고치면 열린 PR 끼리 같은 줄에서 충돌한다. "
        f"다음: {PLUGIN_JSON} 의 version 을 {base_version} 으로 되돌리십시오. "
        f"새 소식 조각(whats_new.d/<이슈번호>.json)에도 version 을 적지 않습니다.",
    )


def judge_fragments(added: dict[str, str]) -> Verdict:
    """PR 이 새로 더한 새 소식 조각(경로 -> 내용)에 version 이 없고 lines 가 문자열 목록인지."""
    bad, unreadable = [], []
    for path, text in sorted(added.items()):
        try:
            data = json.loads(text)
        except ValueError:
            unreadable.append(path)
            continue
        lines = data.get("lines") if isinstance(data, dict) else None
        if not isinstance(lines, list) or not all(isinstance(x, str) for x in lines):
            unreadable.append(path)
        elif "version" in data:
            bad.append(path)
    if unreadable:
        return Verdict(1, f"새 소식 조각 모양이 `{{\"lines\": [\"줄\"]}}` 이 아니다: {', '.join(unreadable)}. 다음: 그 모양으로 고치십시오.")
    if bad:
        return Verdict(
            1,
            f"새 소식 조각에 version 을 적었다: {', '.join(bad)}. {RELEASE_HINT}(병합 뒤 조각에도 매긴다, #1089). "
            f"다음: 조각에서 \"version\" 칸을 지우고 `{{\"lines\": [...]}}` 만 남기십시오.",
        )
    return Verdict(0, "")


_WORKFLOW_CALL_RE = re.compile(r"^\s*workflow_call\s*:", re.MULTILINE)


def is_reusable_workflow(text: str) -> bool:
    """워크플로 YAML 이 `on: workflow_call` 을 가졌는지(다른 저장소가 불러 쓰는 재사용 워크플로인지)."""
    return bool(_WORKFLOW_CALL_RE.search(text))


class GitError(Exception):
    pass


def _git(*args: str) -> str:
    try:
        done = subprocess.run(
            ["git", *args], capture_output=True, text=True, encoding="utf-8", timeout=120
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        raise GitError(f"git 을 실행하지 못했다: {e}") from e
    if done.returncode != 0:
        raise GitError(f"git {' '.join(args)} 실패: {done.stderr.strip()}")
    return done.stdout


def _version_of(text: str, where: str) -> str:
    try:
        return json.loads(text)["version"]
    except (ValueError, KeyError, TypeError) as e:
        raise GitError(f"{where} 의 plugin.json 에서 version 을 읽지 못했다: {e}") from e


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="PR 이 plugin.json version 을 바꾸지 않았는지 검사(버전은 병합 뒤 Actions 가 올린다)")
    ap.add_argument("--base", required=True, help="비교할 base ref 또는 커밋(예: origin/main)")
    args = ap.parse_args(argv)
    try:
        # base...HEAD: base 와의 공통 조상 이후 이 브랜치가 바꾼 파일.
        names = _git("diff", "--name-only", "-z", f"{args.base}...HEAD").split("\0")
        changed = [n for n in names if n]
        base_text = _git("show", f"{args.base}:{PLUGIN_JSON}")
        base_version = _version_of(base_text, f"base({args.base})")
        with open(PLUGIN_JSON, encoding="utf-8") as f:
            head_version = _version_of(f.read(), "HEAD")
        added_names = _git("diff", "--name-only", "-z", "--diff-filter=A", f"{args.base}...HEAD", "--", WHATS_NEW_DIR).split("\0")
        added = {}
        for name in (n for n in added_names if n.endswith(".json")):
            with open(name, encoding="utf-8") as f:
                added[name] = f.read()
    except (GitError, OSError) as e:
        print(
            f"plugin version 검사 불능: {e}. 통과시키지 않는다. "
            f"다음: base ref 를 읽을 수 있는지(git fetch, fetch-depth) 확인하고 다시 돌리십시오.",
            file=sys.stderr,
        )
        return 2
    code = 0
    for verdict in (judge(changed, base_version, head_version), judge_fragments(added)):
        if verdict.message:
            print(verdict.message, file=sys.stderr if verdict.code else sys.stdout)
        code = max(code, verdict.code)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
