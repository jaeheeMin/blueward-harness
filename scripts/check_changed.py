"""바뀐 파일 목록을 받아 검사한다. GitHub Actions 워크플로가 부른다.

`doc-guard --auto` 를 그대로 쓰지 않고 한 겹 두는 이유는, Actions 가 넘기는 목록을
먼저 걸러야 하기 때문이다. 존재하지 않는 경로를 엔진에 넘기면 리더가 오류를 내는데
그것은 규칙 파일이 깨진 것과 구분되지 않는다.

**검사할 수 없는 상태를 통과로 답하지 않는다.** 목록에 이름이 있는데 그 경로가 실제
파일이 아니면 무언가 어긋난 것이다. 지워진 파일은 워크플로가 `--diff-filter=d` 로 이미
빼고 넘기므로 정상 상황이 아니다. 실제로 이 자리에서 한 번 당했다. git 이 한글 경로를
따옴표와 8진수로 감싸 내놓는 바람에 모든 경로가 깨졌는데, 그때 이 스크립트가 말없이
"검사 대상 없음" 으로 넘겨 위반 문서가 있는 PR 이 초록불로 통과했다.

같은 이유로 목록 파일 자체가 없는 것과 목록이 비어 있는 것도 구분한다. 목록이 비어
있으면 "바뀐 것이 없다" 는 뜻이라 통과(0)가 맞지만, 목록 파일을 읽지 못하면 무엇이
바뀌었는지조차 알아내지 못한 것이므로 검사 불능(2)이다.

기준 폴더(`templates/` 와 `rules/` 를 함께 가진 폴더)가 저장소 안에 하나도 없어도
지금까지는 조용히 통과했다. 관할 glob 이 아무 것도 매치하지 못해 모든 문서가
out_of_scope 로 빠지기 때문이다. 이 워크플로를 부르는 저장소는 검사받을 뜻으로 부른
것이므로, 기준 폴더가 아예 없는 것은 관할 밖이 아니라 설정을 빠뜨린 것이다(#24). 바뀐
파일이 있는데 기준 폴더가 하나도 없으면 검사 불능으로 끝낸다. 바뀐 파일이 없을 때는 이
검사를 하지 않는다 — 그것은 정당한 통과이지 설정 오류가 아니다.

**공통 개발 규칙(CR-001, CR-002, CR-003, CR-007, #54, #81)은 문서 검사와 소관이 갈린다.** `checker.code_rules`
가 아는 확장자(`.abap`, `.js`/`.ts`, `.cds` 등)는 doc-guard 의 `--auto` 로 보내지 않고
따로 검사한다 — 기준 폴더를 요구하지 않으므로, 바뀐 파일이 전부 코드뿐이면 기준 폴더가
하나도 없어도(#24 가드) 검사 불능으로 끝내지 않는다. 그 가드는 문서에만 해당한다. 두
검사의 리포트는 하나의 JSON 에 함께 담되(`code_rules` 키), 종료코드는 둘 중 더 나쁜
쪽을 따른다 — 검사 불능(2) > 위반(1) > 통과(0).

**SRS·Spec·원장 번호 짝 검사(#284)**: 바뀐 파일에 `docs/ssot/SRS.md`, `docs/spec/`,
`audit/ledger/` 경로가 하나라도 있으면 `checker.pairing` 을 돌려 리포트에 `pairing` 키로 합친다.
같은 우선순위로 종료코드에 반영한다. `audit/ledger/` 가 없는 저장소는 대상이 아니라 키도 만들지
않고 동작도 바뀌지 않는다.

**Spec 간 객체 겹침 검사(#292)**: 바뀐 파일에 `docs/spec/` 경로가 있으면 `checker.overlap` 을 돌려
`overlap` 키로 합친다. 경고만 하므로 위반은 없고 읽지 못한 Spec 이 있으면 검사 불능(2)이다.
두 교차 검사는 `rules/cross-checks/switches.yaml`(`checker.cross_switches`)로 각각 끌 수 있고,
파일이 없으면 둘 다 켠다. 그 파일이 잘못되면 `cross_checks` 키에 검사 불능을 싣고 종료코드 2 다.

**열린 PR 끼리 판 번호 겹침(#315)**: 환경변수 `DOC_GUARD_OPEN_PRS`(PR 이벤트에서 워크플로가
`scripts/fetch_open_prs.py` 의 결과 JSON 경로로 채움)가 있고, 바뀐 파일에 SRS 나 `_v<판>` 산출 파일이 있으면
`checker.version_overlap` 을 돌려 `version_overlap` 키로 합친다. 경고만 하고 위반은 없다. 열린 PR 정보를 못
읽었으면(파일 없음·깨짐·API 실패) 검사 불능(2)이다. 환경변수가 없으면(push, 로컬) 대상이 아니라 키도 없다.
스위치 `판_겹침` 으로 끌 수 있다.

**SRS 고치기·주기 분리 검사(#974)**: 환경변수 `DOC_GUARD_DIFF_FILE` 과 `DOC_GUARD_ADDED_FILES`(둘 다 PR 이벤트에서 워크플로가 항상 채운다)가
있고 바뀐 파일에 `docs/ssot/SRS.md` 나 `.xlsx` 가 있으면 `checker.srs_split` 을 돌려 `srs_split` 키로 합친다. `버전:` 줄과 내용이 함께 바뀐
PR, 판이 base + 0.1 이 아니거나 그 판 Backlog 엑셀이 없는 PR, 엑셀만 있고 `버전:` 이 안 바뀐 PR 은 위반(종료코드 1)이다. diff·추가 목록·
양식 지도를 읽지 못하면 검사 불능(2)이다. 환경변수가 없으면(push, 로컬) 대상이 아니라 키도 없다. 스위치 `SRS_분리` 로 끌 수 있다.
이 PR 이 Backlog 엑셀을 **추가**했으면(산출 PR) 같은 `srs_split` 키에서 `checker.srs_export_check` 로 그 엑셀이 병합 뒤 SRS 내용과 같은 칸 값인지도 본다(#976).
PR 검사는 병합 결과(`refs/pull/N/merge`)를 체크아웃하므로 검사 시점 main 의 내용이 들어 있다. 다르면 위반 `stale_xlsx`(1), 다시 만들거나 읽지 못하면 검사 불능(2)이다.

**산출물 대조(#1125)**: 환경변수 `DOC_GUARD_ADDED_FILES` 가 있고(PR 이벤트) 바뀐(추가·수정) 파일에 원본이 SRS 가 아닌 양식 지도의 산출물 모양
(개발사양서·매뉴얼 pptx·CTS·Role·단위테스트 …)이 있으면 `checker.export_drift` 로 그 산출물이 같은 PR 의 작업본으로 다시 만든 것과 같은지 보고
`export_drift` 키로 합친다. 다르면 위반 `stale_output`(1), 다시 만들거나 작업본을 찾거나 읽지 못하면 검사 불능(2)이다.
이미 있는 Spec(`docs/spec/DEV-*.md`, `## 양식 항목` 있음)을 고친 PR 은 그 Spec 의 새 판 산출물(개발사양서)이 같은 PR 에 있어야 하고, 없으면 위반
`spec_not_exported`(1)다(spec 스킬 "고치기"). 새 Spec·양식 없는 Spec 은 대상이 아니다. 다른 작업본만 고친 PR 은 대상이 아니다.
화면 그림 변경 표시의 지난 판은 `origin/$BASE_REF`(없으면 origin/main)에서 읽는다. 스위치 `산출_대조` 로 끌 수 있다.

**pptx 레이아웃 검사 불능(#1124)**: 바뀐 파일에 `.pptx` 가 있으면(`templates/` 아래 고객 양식은 빼고) `layout_unchecked` 키에 그 목록을 싣는다.
doc-guard 는 pptx 의 파일 이름만 보고, 글 넘침·겹침·그림 위치는 Actions 에서 그릴 앱이 없어 검사하지 못한다. 파일 이름 통과를 레이아웃 통과로
뭉개지 않게 PR 코멘트가 「레이아웃 검사 불능」 으로 따로 알린다(원칙 7). 종료코드는 바꾸지 않는다 — 검사 불능(2)으로 두면 매뉴얼 PR 이 늘
막혀 담당자 문제로 보이는데, 이것은 설정 오류가 아니라 PR 검사가 원래 못 하는 일이다. 렌더 검사는 산출 때 `checker.pptx_render` 가 한다.

**개발 표준 이름 검사(#943)**: 환경변수 `DOC_GUARD_ADDED_FILES`(PR 이벤트에서 워크플로가 `--diff-filter=A` 로 만든
추가 파일 목록 경로)가 있고 프로젝트에 `conventions/naming.yaml` 이 있으면, `src/` 에 새로 생긴 객체 이름만
`checker.naming_rules` 로 검사해 `naming` 키로 합친다. 이미 있는 객체를 고치는 PR 은 막지 않는다. 설정이
없으면 대상이 아니라 키도 없고, 설정이나 목록을 읽지 못하면 검사 불능(2)이다.

**CAP·UI5 개발 표준 검사(#944)**: 환경변수 `DOC_GUARD_DIFF_FILE`(PR 이벤트에서 워크플로가 `git diff -U0 --no-renames` 로 만든
diff 파일 경로)가 있고 프로젝트에 `conventions/cap-ui5.yaml` 이 있으면, 바뀐 파일 중 UI5 대상(`webapp/` 의 JS,
`*.view.xml`, `*.fragment.xml`, `i18n/*.properties`)의 **추가·변경된 줄만** `checker.ui5_rules` 로 검사해 `ui5` 키로 합친다.
violation 규칙이 걸리면 종료코드 1, warn 은 종료코드를 바꾸지 않는다. 설정이 없으면(또는 push·로컬처럼 환경변수가 없으면)
대상이 아니라 키도 없고, 설정이나 diff 를 읽지 못하면 검사 불능(2)이다. diff 를 못 읽었다고 파일 전체 검사로 넘어가지 않는다.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from checker.cli import EXIT_CONFIG_ERROR, EXIT_PASS, EXIT_VIOLATION, _check_auto, main
from checker.code_rules import EXIT_CANNOT_CHECK as CODE_EXIT_CANNOT_CHECK
from checker.code_rules import build_report as _build_code_report
from checker.code_rules import exit_code_for as _code_exit_code
from checker.code_rules import language_for_suffix
from checker.model import ConfigError
from checker.naming_rules import evaluate_files as _evaluate_naming
from checker import export_drift, srs_export_check, srs_split, ui5_rules
from checker.cross_switches import DISABLED, SwitchError, load_switches
from checker.overlap import check_overlap
from checker.spec_notes import check_spec_notes
from checker.pairing import CANNOT_CHECK, LEDGER_DIR, SKIPPED, SPEC_DIR, SRS_PATH, check_pairing
from checker.pairing import exit_code_for as _pairing_exit_code
from checker.version_overlap import NOT_NEEDED, check_version_overlap, read_failure, touches_version

OPEN_PRS_ENV = "DOC_GUARD_OPEN_PRS"  # 열린 PR 정보 JSON 경로(PR 이벤트에서만 워크플로가 채움)
PR_NUMBER_ENV = "DOC_GUARD_PR_NUMBER"
ADDED_FILES_ENV = "DOC_GUARD_ADDED_FILES"  # 이 PR 이 새로 추가한 파일 목록 경로(PR 이벤트에서 워크플로가 채움, #943)
DIFF_FILE_ENV = "DOC_GUARD_DIFF_FILE"  # 이 PR 의 `git diff -U0 --no-renames` 출력 경로(PR 이벤트에서 워크플로가 채움, #944)

EMPTY_REPORT = (
    '{"summary": {"scoped": 0, "passed": 0, "violations": 0, "skipped": 0,'
    ' "out_of_scope": 0}, "files": []}'
)


def split_by_language(found: list[str]) -> tuple[list[str], list[str]]:
    """doc-guard 가 볼 파일과 `checker.code_rules` 가 볼 파일을 가른다.

    `checker.code_rules` 가 아는 언어(확장자)면 코드 쪽으로 보낸다. doc-guard 는 그런
    확장자를 관할하는 규칙이 없으므로, 보내 봤자 매번 out_of_scope 로 떨어져 리포트만
    어지럽힌다.
    """
    doc_files, code_files = [], []
    for name in found:
        (code_files if language_for_suffix(Path(name)) else doc_files).append(name)
    return doc_files, code_files


def touches_pairing_files(found: list[str]) -> bool:
    """바뀐 파일에 SRS·Spec·원장 경로가 하나라도 있는지(번호 짝 검사를 돌릴 조건)."""
    for name in found:
        p = Path(name).as_posix()
        if p == SRS_PATH or p.startswith((SPEC_DIR + "/", LEDGER_DIR + "/")):
            return True
    return False


def touches_spec_files(found: list[str]) -> bool:
    """바뀐 파일에 Spec 경로가 있는지(객체 겹침 검사를 돌릴 조건)."""
    return any(Path(name).as_posix().startswith(SPEC_DIR + "/") for name in found)


def _check_version_overlap(path: Path) -> dict | None:
    """열린 PR 정보 파일(`fetch_open_prs.py` 가 씀)로 판 번호 겹침(#315)을 본다. 읽을 일이 없었으면 None.

    파일이 없거나 깨졌거나 이 PR 번호를 모르면 검사 불능이다 — 조용히 넘어가지 않는다.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return read_failure(f"열린 PR 정보 {path} 를 읽지 못했습니다: {exc}")
    if not isinstance(data, dict):
        return read_failure(f"열린 PR 정보 {path} 의 모양이 사전이 아닙니다")
    if data.get("status") == NOT_NEEDED:
        return None
    number = os.environ.get(PR_NUMBER_ENV, "")
    if not number.isdigit():
        return {"status": CANNOT_CHECK, "warnings": [], "message": f"이 PR 번호({PR_NUMBER_ENV})를 알 수 없습니다"}
    return check_version_overlap(data, int(number))


def _check_naming_for_added(added_path: str | None) -> dict | None:
    """이 PR 이 `src/` 에 새로 추가한 객체의 이름만 `conventions/naming.yaml` 로 본다(#943). 대상이 아니면 None.

    이미 있는 객체를 고치는 PR 은 이름 규칙 밖이어도 막지 않으므로 추가된 파일 목록(`--diff-filter=A`)만 받는다.
    환경변수가 없거나(push, 로컬) 설정 파일이 없으면 대상이 아니라 키도 만들지 않는다. 설정을 읽지 못하거나
    추가 목록을 읽지 못하면 검사 불능이다.
    """
    if not added_path:
        return None
    try:
        lines = Path(added_path).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        return {"status": CANNOT_CHECK, "message": f"추가된 파일 목록 {added_path} 를 읽지 못했습니다: {exc}"}
    result = _evaluate_naming([ln.strip() for ln in lines if ln.strip()], Path.cwd())
    return None if result["status"] == "not_applicable" else result


def _check_ui5_for_diff(diff_path: str | None, found: list[str]) -> dict | None:
    """바뀐 UI5 파일의 추가·변경된 줄만 `conventions/cap-ui5.yaml` 로 본다(#944). 대상이 아니면 None.

    환경변수가 없거나(push, 로컬) 설정 파일이 없거나 바뀐 UI5 파일이 없으면 대상이 아니라 키도 만들지 않는다.
    설정을 읽지 못하거나 diff 를 읽지 못하면 검사 불능이다 — 줄을 모르면서 파일 전체 검사로 넘어가지 않는다.
    """
    if not diff_path:
        return None
    root = Path.cwd()
    config_path = ui5_rules.find_config(root)
    if config_path is None:
        return None
    names = [n for n in found if ui5_rules.target_kind(Path(n).as_posix())]
    if not names:
        return None
    try:
        added = ui5_rules.diff_added_lines(Path(diff_path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        return {"status": CANNOT_CHECK, "message": f"바뀐 줄 목록(diff) {diff_path} 를 읽지 못했습니다: {exc}", "findings": [], "unchecked": []}
    result = ui5_rules.evaluate_files([Path(n).as_posix() for n in names], root, added, config_path)
    if result["status"] == "not_applicable" or (
        result["status"] == "pass" and not result.get("checked") and not result.get("findings")
    ):
        return None
    return result


def split_listing(text: str) -> tuple[list[str], list[str]]:
    """목록을 실제 파일과 그렇지 않은 것으로 가른다."""
    found, missing = [], []
    for line in text.splitlines():
        name = line.strip()
        if not name:
            continue
        (found if Path(name).is_file() else missing).append(name)
    return found, missing


def has_standards_root(root: Path, depth: int = 2) -> bool:
    """기준 폴더가 하나라도 있는지 본다.

    `templates/` 와 `rules/` 를 함께 둔 폴더가 기준 폴더다. `checker.locate` 의
    `find_standards_root` 는 문서 하나에서 위로 올라가며 찾지만, 여기서는 저장소 전체에
    그런 폴더가 정말 하나도 없는지를 위에서 아래로 훑어 확인한다.
    """
    for level in range(depth + 1):
        pattern = "/".join(["*"] * level + ["templates"])
        for templates in root.glob(pattern):
            if templates.is_dir() and (templates.parent / "rules").is_dir():
                return True
    return False


def _wants_drift(found: list[str]) -> bool:
    """PR 이벤트(추가 파일 목록이 있다)이고 바뀐 파일에 양식 지도 모양의 산출물(xlsx·pptx)이 있으면 산출물 대조(#1125) 대상이다.

    지도를 읽지 못하면 대상으로 본다 — `export_drift.for_pr` 가 검사 불능으로 알린다.
    """
    if not os.environ.get(ADDED_FILES_ENV):
        return False
    if export_drift.spec_files(found):
        return True  # 고친 Spec 은 새 판 개발사양서가 같은 PR 에 있어야 한다(spec 스킬 "고치기")
    if not any(Path(n).suffix.lower() in (".xlsx", ".pptx") for n in found):
        return False
    try:
        return bool(export_drift.outputs_in(found, Path.cwd()))
    except export_drift._CannotCheck:
        return True


def _layout_unchecked(found: list[str]) -> dict | None:
    """바뀐 pptx(양식 폴더 `templates/` 밖) 목록. 글 넘침·겹침은 PR 검사가 그려 볼 수 없어 검사 불능으로 알린다(#1124)."""
    files = [Path(n).as_posix() for n in found
             if Path(n).suffix.lower() == ".pptx" and "templates" not in Path(n).parts]
    return {"status": "layout_unchecked", "files": files} if files else None


def _added_files(path: str | None) -> list[str]:
    """이 PR 이 추가한 파일 목록. 못 읽으면 빈 목록 — 새 Spec 을 고친 Spec 으로 잘못 보면 위반이 나서 드러난다(조용히 통과하지 않는다)."""
    if not path:
        return []
    try:
        return [ln.strip() for ln in Path(path).read_text(encoding="utf-8").splitlines() if ln.strip()]
    except (OSError, UnicodeDecodeError):
        return []


def config_error(message: str) -> int:
    """검사할 수 없는 상태를 알린다. 통과라고도 위반이라고도 답하지 않는다."""
    print(json.dumps({"status": "config_error", "message": message}, ensure_ascii=False))
    print(message, file=sys.stderr)
    return EXIT_CONFIG_ERROR


def _force_utf8() -> None:
    """한글 메시지가 Windows 콘솔 코드페이지에서 깨지지 않게 한다.

    이것이 없으면 Windows 콘솔 기본 인코딩(cp949 등)에서 한글이 담긴 출력이
    UnicodeEncodeError 를 낸다. 이 스크립트의 출력은 거의 항상 한글이다.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8")


def main_entry(argv: list[str] | None = None) -> int:
    _force_utf8()
    args = sys.argv[1:] if argv is None else argv
    if not args:
        print("사용법: check_changed.py <바뀐 파일 목록 파일>", file=sys.stderr)
        return EXIT_CONFIG_ERROR

    listing_path = Path(args[0])
    try:
        listing_text = listing_path.read_text(encoding="utf-8")
    except OSError as exc:
        # 목록 파일 자체가 없다. 목록이 비어 있는 것과는 다르다 — 비어 있으면 "바뀐 것이
        # 없다" 지만, 파일이 없으면 무엇이 바뀌었는지조차 알아낼 수 없었다는 뜻이다.
        return config_error(f"바뀐 파일 목록 {listing_path} 를 읽지 못했습니다: {exc}")

    found, missing = split_listing(listing_text)

    if missing:
        print(
            f"목록에 있으나 실제 파일이 아닌 경로 {len(missing)}건: "
            + ", ".join(missing[:5])
            + ("..." if len(missing) > 5 else ""),
            file=sys.stderr,
        )

    if missing and not found:
        # 전부 깨졌다. 통과라고 답하면 보호가 필요한 순간에 보호가 사라진다.
        return config_error(
            "바뀐 파일 목록의 경로가 하나도 실제 파일이 아닙니다. "
            "경로가 이스케이프되었거나 작업 디렉터리가 어긋났을 수 있습니다."
        )

    if not found:
        # 애초에 목록이 비어 있었다. 검사할 것이 없고 그 사실은 리포트가 싣는다. 기준
        # 폴더 유무도 따지지 않는다 — 바뀐 것이 없다는 정당한 통과이지 설정 오류가
        # 아니다.
        print(EMPTY_REPORT)
        return EXIT_PASS

    doc_files, code_files = split_by_language(found)
    # UI5 의 화면 XML·i18n properties 는 문서가 아니다(#944). doc-guard 로 보내 봤자 out_of_scope 로 떨어지고, 기준 폴더가 없는
    # 저장소에서는 이 가드가 검사 불능으로 막기만 한다. UI5 검사(`ui5` 키)가 따로 본다.
    doc_files = [n for n in doc_files if not ui5_rules.target_kind(Path(n).as_posix())]

    if doc_files and not has_standards_root(Path.cwd()):
        # 바뀐 문서가 있는데 대조할 기준 폴더가 하나도 없다. 지금까지는 모든 문서가
        # out_of_scope 로 빠져 조용히 통과했다(#24) — 기준 폴더를 만드는 것을 잊은
        # Project Repository 가 정확히 이 모양이 된다. 코드만 바뀐 경우는 이 가드를
        # 타지 않는다 — CR-001/CR-002 는 기준 폴더가 있든 없든 항상 적용된다.
        return config_error(
            "이 저장소에서 `templates/` 와 `rules/` 를 함께 가진 폴더를 찾지 못해 "
            "검사할 수 없습니다. doc-guard 를 쓰는 Project Repository 라면 "
            "`/scaffold` 로 구조를 만드십시오."
        )

    pairing_result = None
    overlap_result = None
    version_result = None
    switch_error = None
    wants_pairing = touches_pairing_files(found + missing)  # 지워진 경로도 트리거(목록에 들어온다면)
    wants_overlap = touches_spec_files(found + missing)
    open_prs_path = os.environ.get(OPEN_PRS_ENV)  # PR 이벤트에서만 워크플로가 채운다. 없으면 이 검사는 대상이 아니다.
    wants_version = bool(open_prs_path) and any(touches_version(n) for n in found + missing)
    split_result = None
    wants_split = bool(os.environ.get(DIFF_FILE_ENV) and os.environ.get(ADDED_FILES_ENV)) and any(srs_split.touches(found + missing))
    drift_result = None
    wants_drift = _wants_drift(found)
    if wants_pairing or wants_overlap or wants_version or wants_split or wants_drift:
        try:
            switches = load_switches(Path.cwd())
        except SwitchError as exc:
            # 스위치를 읽지 못하면 켜진 건지 꺼진 건지 모른다. 돌리지도 건너뛰지도 않고 검사 불능.
            switch_error = {"status": CANNOT_CHECK, "message": str(exc)}
            switches = {}
        if wants_pairing and switches.get("번호_짝") is False:
            pairing_result = {"status": DISABLED}
        elif wants_pairing and switches.get("번호_짝"):
            # SRS·Spec·원장 중 하나라도 바뀌었다. 번호 짝(#284)은 저장소 전체를 보므로 바뀐
            # 파일과 무관한 기존 어긋남도 나온다. 원장이 없는 저장소는 skipped 라 건너뛴다.
            result = check_pairing(Path.cwd())
            if result["status"] != SKIPPED:
                pairing_result = result
        if wants_overlap and switches.get("객체_겹침") is False:
            overlap_result = {"status": DISABLED}
        elif wants_overlap and switches.get("객체_겹침"):
            # Spec 이 바뀌었다. 객체 겹침(#292)도 Spec 전체를 본다. 경고만 하고 위반은 없다.
            # 이 PR 이 바꾼 Spec 이 낀 겹침만 경고한다(#503). 지워진 Spec 은 비교 대상이 아니라 found 만 넘긴다.
            changed_specs = [
                Path(n).as_posix() for n in found if Path(n).as_posix().startswith(SPEC_DIR + "/")
            ]
            result = check_overlap(Path.cwd(), changed_specs)
            if result["status"] != SKIPPED:
                overlap_result = result
        if wants_split and switches.get("SRS_분리") is False:
            split_result = {"status": DISABLED}
        elif wants_split and switches.get("SRS_분리"):
            split_result = srs_split.evaluate(
                os.environ.get(DIFF_FILE_ENV), os.environ.get(ADDED_FILES_ENV), Path.cwd(), found + missing
            )
            # 이 PR 이 Backlog 엑셀을 추가했으면 그 엑셀이 병합 뒤 SRS 내용과 같은지도 본다(#976).
            split_result = srs_export_check.merge_into_split(split_result, os.environ.get(ADDED_FILES_ENV), Path.cwd())
        if wants_drift and switches.get("산출_대조") is False:
            drift_result = {"status": DISABLED}
        elif wants_drift and switches.get("산출_대조"):
            # 이 PR 이 추가·수정한 산출물(개발사양서·매뉴얼·CTS·Role·단위테스트 …)이 같은 PR 의 작업본으로 다시 만든 것과 같은지 본다(#1125).
            base = os.environ.get("BASE_REF")
            drift_result = export_drift.for_pr(
                found, Path.cwd(), f"origin/{base}" if base else "origin/main", _added_files(os.environ.get(ADDED_FILES_ENV))
            )
        if wants_version and switches.get("판_겹침") is False:
            version_result = {"status": DISABLED}
        elif wants_version and switches.get("판_겹침"):
            version_result = _check_version_overlap(Path(open_prs_path))

    # 바뀐 Spec 의 미정·빈 사용 객체 표·개발 ID 를 경고한다(#1128). 경고만 하는 검사라 스위치 없이 돈다. 알릴 것이 없으면 None.
    notes_result = check_spec_notes(
        Path.cwd(), [Path(n).as_posix() for n in found if Path(n).as_posix().startswith(SPEC_DIR + "/")]
    )
    naming_result = _check_naming_for_added(os.environ.get(ADDED_FILES_ENV))
    ui5_result = _check_ui5_for_diff(os.environ.get(DIFF_FILE_ENV), found)
    # 목록 일부가 실제 파일이 아니다(#1128). 지워진 파일은 목록 단계에서 빠지므로(--diff-filter=d) 여기 남은 것은
    # 경로가 깨졌거나 작업 디렉터리가 어긋난 것이다. 남은 파일은 검사하되 끝은 통과가 아니라 검사 불능이다(원칙 7).
    missing_result = (
        {
            "status": CANNOT_CHECK,
            "message": f"바뀐 파일 목록의 경로 {len(missing)}건이 실제 파일이 아니라 검사하지 못했습니다.",
            "paths": missing,
        }
        if missing else None
    )
    layout_result = _layout_unchecked(found)
    extras = [
        r for r in (layout_result, pairing_result, overlap_result, version_result, split_result, drift_result, switch_error, naming_result,
                    ui5_result, notes_result, missing_result)
        if r is not None
    ]
    if not code_files and not extras:
        # 코드 파일도 교차 검사 대상도 없다. doc-guard 만 있던 예전 그대로 동작한다.
        if not doc_files:
            print(EMPTY_REPORT)  # 바뀐 것이 전부 UI5 파일(검사 대상 설정이 없다)이라 doc-guard 가 볼 문서가 없다
            return EXIT_PASS
        return main(["--auto", *doc_files])

    try:
        doc_report = (
            _check_auto([Path(f) for f in doc_files])
            if doc_files
            else {
                "summary": {"scoped": 0, "passed": 0, "violations": 0, "skipped": 0, "out_of_scope": 0},
                "files": [],
            }
        )
    except ConfigError as exc:
        return config_error(str(exc))

    combined = dict(doc_report)
    code_exit = EXIT_PASS
    if code_files:
        code_report = _build_code_report([Path(f) for f in code_files])
        code_exit = _code_exit_code(code_report)
        combined["code_rules"] = {"report": code_report, "exit": code_exit}
    if pairing_result:
        combined["pairing"] = pairing_result
    if overlap_result:
        combined["overlap"] = overlap_result
    if version_result:
        combined["version_overlap"] = version_result
    if split_result:
        combined["srs_split"] = split_result
    if drift_result:
        combined["export_drift"] = drift_result
    if switch_error:
        combined["cross_checks"] = switch_error
    if naming_result:
        combined["naming"] = naming_result
    if ui5_result:
        combined["ui5"] = ui5_result
    if notes_result:
        combined["spec_notes"] = notes_result
    if missing_result:
        combined["missing_paths"] = missing_result
    if layout_result:
        combined["layout_unchecked"] = layout_result
    extra_exits = [_pairing_exit_code(r) for r in extras]  # 겹침은 위반이 없어 0 또는 2
    print(json.dumps(combined, ensure_ascii=False))

    if code_exit == CODE_EXIT_CANNOT_CHECK or EXIT_CONFIG_ERROR in extra_exits:
        return EXIT_CONFIG_ERROR
    if doc_report["summary"]["violations"] or code_exit == EXIT_VIOLATION or EXIT_VIOLATION in extra_exits:
        return EXIT_VIOLATION
    return EXIT_PASS


if __name__ == "__main__":
    raise SystemExit(main_entry())
