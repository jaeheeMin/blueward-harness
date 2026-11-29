#!/usr/bin/env bash
# 시연용 데모 Project Repository 를 이 저장소 밖에 만든다.
#
#   demo/build.sh [basak|teunteun|all] [--dest DIR]
#
# 기본 위치는 ~/harness-demo/<이름> 이다. 이 저장소 안에 만들지 않는 이유: 하위 폴더에서
# 띄운 Claude 세션은 이 저장소의 CLAUDE.md("harness 플러그인을 적용하지 않는다")를 함께
# 읽고, git 루트도 이 저장소로 잡혀 start·deliver 스킬이 플러그인 저장소에 이슈와 브랜치를
# 만든다.
#
# 이미 있는 폴더는 덮어쓰지 않고 멈춘다. 고객 양식 사본은 이 저장소에 두지 않는다
# (공개 저장소다). DEMO_FORMS_DIR 에 양식 폴더를 주면 templates/forms/ 로 복사한다.
#
# 만드는 동안은 숨은 임시 폴더에 쓰고 첫 커밋까지 끝난 뒤에 제 이름으로 옮긴다. 중간에
# 실패하면 임시 폴더를 지우므로 반쯤 만든 저장소가 남지 않는다.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"
DEST="$HOME/harness-demo"
TARGET="all"

while [ $# -gt 0 ]; do
  case "$1" in
    --dest)
      if [ $# -lt 2 ]; then echo "--dest 뒤에 폴더를 주십시오" >&2; exit 2; fi
      DEST="$2"; shift 2 ;;
    basak|teunteun|all) TARGET="$1"; shift ;;
    -h|--help) sed -n '2,15p' "$0"; exit 0 ;;
    *) echo "모르는 인자: $1" >&2; exit 2 ;;
  esac
done

client_of() {
  case "$1" in
    basak) echo "바삭제과" ;;
    teunteun) echo "튼튼상사" ;;
  esac
}

build_one() {
  local name="$1" src="$HERE/projects/$1" out="$DEST/$1" client tmp
  client="$(client_of "$name")"
  if [ ! -d "$src" ]; then
    echo "$name: 원본 폴더가 없습니다($src)" >&2
    return 1
  fi
  if [ -e "$out" ]; then
    # 상위 폴더의 다른 저장소 HEAD 를 이 폴더의 커밋으로 읽지 않도록, 이 폴더가 저장소 루트인지 함께 본다
    if [ "$(git -C "$out" rev-parse --show-toplevel 2>/dev/null)" = "$(cd "$out" && pwd -P)" ] \
      && git -C "$out" rev-parse -q --verify HEAD >/dev/null 2>&1; then
      echo "$name: $out 이 이미 있어 건너뜁니다. 다시 만들려면 그 폴더를 먼저 옮기십시오." >&2
      return 0
    fi
    echo "$name: $out 이 있지만 커밋이 없는 폴더입니다. 확인한 뒤 옮기고 다시 실행하십시오." >&2
    return 1
  fi
  mkdir -p "$DEST"
  tmp="$(mktemp -d "$DEST/.$name.tmp.XXXXXX")"
  chmod 755 "$tmp"  # mktemp 는 700 으로 만든다. 옮긴 뒤 보통 폴더와 같은 권한이 되게 한다
  if ! make_into "$name" "$src" "$tmp" "$client"; then
    rm -rf "$tmp"
    echo "$name: 만들다 실패해 임시 폴더를 지웠습니다" >&2
    return 1
  fi
  mv "$tmp" "$out"
  echo "$name: $out 을 만들었습니다"
}

# build_one 이 `||` 뒤에서 불리면 bash 는 그 안의 set -e 를 무시한다. 그래서 단계마다 실패를
# 직접 돌려준다.
make_into() {
  local name="$1" src="$2" out="$3" client="$4"
  git -C "$out" init -q -b main || return 1
  uv run --no-project python "$REPO/plugins/harness/skills/scaffold/scaffold.py" \
    --client "$client" --project "S4HANA Public Cloud 도입" --root "$out" >/dev/null || return 1
  # 원본(입력 자료, 예제 코드, 환경 파일)을 scaffold 결과 위에 덮는다
  cp -R "$src/." "$out/" || return 1
  if [ -f "$out/.mcp.json" ]; then
    # 가짜 ADT MCP 서버 경로를 이 체크아웃의 demo/tools 로 바꾼다
    sed -i.bak "s|__DEMO_TOOLS__|$HERE/tools|g" "$out/.mcp.json" || return 1
    rm -f "$out/.mcp.json.bak"
  fi
  if [ "$name" = "basak" ]; then
    uv run --no-project --with openpyxl python "$HERE/tools/make_basak_xlsx.py" \
      "$out/자료/현행_유통기한임박재고관리.xlsx" >/dev/null || return 1
  fi
  if [ -n "${DEMO_FORMS_DIR:-}" ] && [ -d "${DEMO_FORMS_DIR}/$name" ]; then
    cp -R "${DEMO_FORMS_DIR}/$name/." "$out/templates/forms/" || return 1
  fi
  git -C "$out" add -A || return 1
  git -C "$out" -c user.name="$client 데모" -c user.email=demo@example.invalid \
    commit -qm "chore: $client 데모 저장소 초기 구조와 입력 자료" || return 1
}

failed=0
if [ "$TARGET" = "all" ]; then
  # 하나가 실패해도 나머지는 만들고, 끝에 실패를 종료 코드로 알린다
  for n in basak teunteun; do
    if [ -d "$HERE/projects/$n" ]; then build_one "$n" || failed=1; fi
  done
else
  build_one "$TARGET" || failed=1
fi
exit "$failed"
