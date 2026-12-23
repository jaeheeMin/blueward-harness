#!/usr/bin/env bash
# 세션 시작 로그온 확인(adt_vscode_check.py)을 기한 안에 돌린다(#1154).
#
# 사용: adt-check-deadline.sh <기한 초>   (hooks.json 의 timeout 보다 짧게 준다)
#
# Windows 에서 세션 시작 때 여러 훅이 함께 돌면 uv 기동이 10초 넘게 밀려 Claude Code 가 훅을 취소한 적이 있다.
# 취소되면 아무 말도 남지 않아, 로그온 상태를 확인하지 못한 것이 「문제없음」 처럼 된다(CLAUDE.md 원칙 7).
# 그래서 이 감싸개가 기한을 쥐고, 기한 안에 끝나면 훅 출력을 그대로 내고, 넘기면 SAP 저장소(env/adt-tiers.yaml 있음)에서만
# 「확인하지 못했다」 를 남긴다. 어떤 경우든 exit 0 — 세션을 막지 않는다.
limit="${1:-20}"
case "$limit" in ''|*[!0-9]*) limit=20 ;; esac
[ "${HARNESS_NO_ADT_CHECK:-}" = "1" ] && exit 0

input="$(cat)"
out="$(mktemp 2>/dev/null || echo "${TMPDIR:-/tmp}/adt-check-$$.json")"
trap 'rm -f "$out"' EXIT

if [ -n "${HARNESS_ADT_CHECK_CMD:-}" ]; then  # 시험용: 훅 대신 돌릴 명령
  printf '%s' "$input" | bash -c "$HARNESS_ADT_CHECK_CMD" >"$out" 2>/dev/null &
else
  printf '%s' "$input" | uv run --no-project python "${CLAUDE_PLUGIN_ROOT}/hooks/adt_vscode_check.py" >"$out" 2>/dev/null &
fi
pid=$!

ticks=$((limit * 5))
i=0
while kill -0 "$pid" 2>/dev/null; do
  if [ "$i" -ge "$ticks" ]; then
    kill "$pid" 2>/dev/null
    top="$(git rev-parse --show-toplevel 2>/dev/null)"
    [ -n "$top" ] && [ -f "$top/env/adt-tiers.yaml" ] || exit 0
    printf '%s\n' '{"systemMessage":"harness: VS Code SAP 로그온 상태를 확인하지 못했어요(세션 시작 확인이 시간 안에 끝나지 않음). SAP 도구가 logged off·No ABAP project found 로 실패하면 VS Code 에서 「ABAP: Log On to Destination」 으로 다시 로그온하세요.","hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":"[harness] 세션 시작 때 VS Code ADT MCP(adt-vscode) 로그온 확인이 시간 안에 끝나지 않아 로그온 상태를 확인하지 못했다. 로그온됐다고 가정하지 않는다 — abap_destination_list 가 destination 을 돌려줘도 로그온 증거가 아니다(끊긴 뒤에도 목록은 그대로). SAP 일 전에 abap_repository_search_object 로 한 번 확인하고, logged off·PROJECT_NOT_LOGGED_ON·No ABAP project found for destination 으로 실패하면 쓰기를 멈추고 사용자에게 VS Code 에서 다시 로그온하라고 알린다. IAM 앱·카탈로그 게시, 오브젝트 삭제, 전송요청 릴리스는 rules/sap-handoff.md 대로 사람에게 넘긴다."}}'
    exit 0
  fi
  sleep 0.2
  i=$((i + 1))
done
wait "$pid" 2>/dev/null
cat "$out"
exit 0
