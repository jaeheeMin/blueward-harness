"""공식 SAP 경로만 쓰는 프로젝트에서 예전 커뮤니티 ADT MCP 도구를 막는 PreToolUse 훅(#1164).

`env/adt-tiers.yaml` 에 `official_only: true` 가 있으면, 그 파일 `servers` 에 적힌 MCP 서버(예전 커뮤니티
ADT 연결)의 도구를 읽기·쓰기 가리지 않고 거절한다. 공식 ADT MCP(`abap_*` 도구)는 건드리지 않는다.
관리자가 시험할 때만 개인 설정(저장소에 안 올라가는 `.claude/settings.local.json` 의 `env`)에
`HARNESS_ALLOW_COMMUNITY_ADT=1` 을 두어 푼다. 판정은 `adt_tiers.decide_official_only` 가 한다.

모든 `mcp__` 도구에 걸리므로, 파일이 없거나 `official_only` 가 아니거나 `servers` 에 없는 서버면 아무것도
출력하지 않고 바로 통과한다. 쓰기 도구의 티어·데이터 판정과 코드 검사는 `mcp_source_guard.py` 가 그대로 한다.

파일을 해석하지 못하면 이 훅은 어느 서버가 커뮤니티 서버인지 알 수 없다. 그때 파일 글자에
`official_only` 와 그 서버 이름이 함께 보이면 통과시키지 않고 막는다(CLAUDE.md 원칙 7). 그렇지 않으면
판정할 근거가 없어 통과시키고, 커뮤니티 쓰기 도구는 `mcp_source_guard.py` 가 검사 불능으로 막는다.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import adt_tiers  # noqa: E402
import console_block  # noqa: E402

_PAYLOAD: dict = {}


def _deny(reason: str) -> None:
    json.dump({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}, sys.stdout, ensure_ascii=False)
    sys.stdout.write("\n")
    console_block.report(_PAYLOAD, "community_adt_guard", reason)
    sys.exit(0)


def _main() -> None:
    global _PAYLOAD
    try:
        _PAYLOAD = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return  # 모양을 모르는 입력은 이 훅의 대상이 아니다(쓰기는 mcp_source_guard 가 따로 본다)
    if not isinstance(_PAYLOAD, dict):
        return
    tool_name = _PAYLOAD.get("tool_name")
    parsed = adt_tiers.split_mcp_tool_name(tool_name) if isinstance(tool_name, str) else None
    if parsed is None:
        return
    cwd = _PAYLOAD.get("cwd") if isinstance(_PAYLOAD.get("cwd"), str) else None
    path = adt_tiers.find_tiers_file(cwd)
    if path is None:
        return
    try:
        tiers = adt_tiers.load_tiers(path)
        defaults = adt_tiers.load_defaults()
    except adt_tiers.TiersError as exc:
        server = parsed[0]
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError):
            text = ""
        if "official_only" in text and server in text:
            _deny(
                f"harness: env/adt-tiers.yaml 을 해석하지 못해 MCP 서버 {server!r} 가 공식 경로 밖의 연결인지 "
                f"확인할 수 없습니다.\n사유: {exc}\n확인되지 않는 상태로 통과시키지 않습니다.\n\n"
                "다음: 멈추고 사람에게 알리십시오. env/adt-tiers.yaml 을 고치는 것은 사람이 정합니다(🚨 직접 해 주세요)."
            )
        return
    decision = adt_tiers.decide_official_only(tool_name, tiers, defaults)
    if decision.kind == "deny":
        _deny(decision.reason)


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    try:
        _main()
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 — 예상 못 한 오류는 커뮤니티 서버일 때만 막아야 하나 알 수 없어 막는다
        _deny(
            "harness: 공식 경로 확인 훅에서 예상치 못한 오류가 나 이 MCP 호출을 확인할 수 없었습니다.\n"
            f"사유: {type(exc).__name__}: {exc}\n확인되지 않는 상태로 통과시키지 않습니다.\n\n"
            "다음: 같은 요청을 한 번 다시 해 보고, 또 막히면 멈추고 사람에게 알리십시오."
        )
    sys.exit(0)


if __name__ == "__main__":
    main()
