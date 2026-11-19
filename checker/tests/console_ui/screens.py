"""실측 대상 화면(G-01~24 + 시험 콘솔로 더 만든 상태 X-* + G-10f/G-10n)과 테마·폭, 화면 띄우기·기다리기.

화면 상태 만들기는 checker/tests/console_mockup/fake_console 를 그대로 쓴다(저장소 파일은 안 고친다).
못 만드는 화면은 docs 가 아니라 UNMAKEABLE 에 이유와 함께 적는다. 검사 결과의 '검사 못 한 화면' 에 같이 나온다.
"""
from __future__ import annotations

import json
import time

from checker.tests.console_mockup.fake_console import lib, screens as scr
from checker.tests.console_mockup.fake_console.lib import LOGIN, add_req_row, hook_flow_session, make_project, pr, set_gh
from checker.tests.console_mockup.fake_console.screens import _hold_request, _hub_world, _managed_srs, _ready_home, wait_for
from checker.tests.console_mockup.screen_config import SCREEN_CONFIG

# 테마 이름 -> (data-theme, data-mode)
THEMES = {"post-light": ("post", "light"), "post-dark": ("post", "dark"), "sauce": ("sauce", "auto")}
WIDTHS = (1440, 1024, 768)
RULE_THEMES = ("post-light", "post-dark")  # 규칙을 적용하는 테마. sauce 는 '깨지지 않음' 만


# ---------------------------------------------------------------- G-10 변형(PR 검사 결과가 다른 PR 카드)
def _g10_checks(checks, name):
    def build(api):
        br = "docs/12-srs-purchase-order"
        root = make_project(name, br)
        add_req_row(root)
        set_gh([pr(7, br, "OPEN", "SRS: 구매오더 조회 앱 요구사항", LOGIN, ["docs/ssot/SRS.md"], checks),
                pr(9, "docs/9-other", "OPEN", "SRS: 승인 요청 시험 PR", "teammate", ["docs/ssot/SRS.md"], "pass")])
        hook_flow_session(api, "g10x", root, "구매오더 조회 앱 요구사항을 SRS 에 추가해 줘", "srs", "srs", "docs/ssot/SRS.md", "SRS 를 올렸어요. 승인을 기다리는 중이에요.")
        return "/s/g10x"
    return build


# ---------------------------------------------------------------- 추가 상태 X-*
def x_missing(api):
    _ready_home(api)
    return "/zzz-없는-주소"


def x_s404(api):
    _ready_home(api)
    return "/s/does-not-exist"


def x_r404(api):
    _ready_home(api)
    return "/r/does-not-exist"


def x_auth(api):
    _ready_home(api)
    return "/"


def x_conn_down(api):
    _hub_world(api, "xd")
    return "/"


def x_home_request(api):
    scr.g17(api)
    return "/"


def x_notice_dialog(api):
    scr.g17(api)
    return "/"


def x_ended(api):
    root = make_project("proj-xended", "main")
    hook_flow_session(api, "xended", root, "구매오더 매뉴얼 마무리", "srs", "srs", None, "작업을 마쳤어요.", stop=True)
    api.event("xended", str(root), "SessionEnd")
    time.sleep(1)
    return "/s/xended"


def x_plan(api):
    _hub_world(api, "xp", mine=False)
    root, real = _managed_srs(api, "proj-xp", "구매오더 조회 앱 개발 Spec 쓰기", tokens=300_000)
    c = str(root)
    rid = _hold_request(api, real, "permission", "xp", {"session_id": real, "cwd": c, "hook_event_name": "PermissionRequest", "tool_name": "ExitPlanMode",
                        "tool_input": {"plan": "## 계획\n1. SRS 에서 REQ-001 읽기\n2. 개발 Spec 표 만들기\n3. 검사 돌리기"}})
    assert rid, "계획 요청이 안 쌓였다"
    return f"/r/{rid}"


def x_perm_plain(api):
    _hub_world(api, "xb", mine=False)
    root, real = _managed_srs(api, "proj-xb", "구매오더 조회 앱 개발 Spec 쓰기", tokens=300_000)
    c = str(root)
    rid = _hold_request(api, real, "permission", "xb", {"session_id": real, "cwd": c, "hook_event_name": "PermissionRequest", "tool_name": "Bash",
                        "tool_input": {"command": "npm test", "description": "시험 돌리기"}})
    assert rid, "승인 요청이 안 쌓였다"
    return f"/r/{rid}"


def x_pipeline(api):
    scr.g11(api)
    return "/pipeline"


def x_pipeline_empty(api):
    _ready_home(api)
    return "/pipeline"


def x_question_request(api):
    path = scr.g07(api)
    sid = path.split("/s/")[1]
    rid = wait_for(lambda: ((api.get(f"/api/sessions/{sid}")[1] or {}).get("pendingRequestIds") or [None])[0], 10)
    assert rid, "질문 요청 번호 없음"
    return f"/r/{rid}"


# 화면 id -> (설명, 상태 만들기, 설정). 설정: clicks/ready/first_run 은 console_mockup 의 SCREEN_CONFIG 와 같은 뜻,
# opt: bad_cookie(쿠키를 깨뜨림) / kill_server(띄운 뒤 서버를 끔) / fx(Post 효과) / only_post / dialog(키보드 조사용 열기 단추 선택자)
def _entry(desc, builder, cfg=None, opt=None):
    return {"desc": desc, "build": builder, "cfg": cfg or {}, "opt": opt or {}}


def _all() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for sid, fn in sorted(scr.BUILDERS.items()):
        out[sid] = _entry("", fn, SCREEN_CONFIG.get(sid, {}))
    out["G-10f"] = _entry("G-10 에서 PR 검사만 실패(막혔어요 칩 PR 카드)", _g10_checks("fail", "proj-g10f"), SCREEN_CONFIG.get("G-10", {}))
    out["G-10n"] = _entry("G-10 에서 PR 검사 없음(칩이 붙는지)", _g10_checks("none", "proj-g10n"), SCREEN_CONFIG.get("G-10", {}))
    out["X-missing"] = _entry("없는 주소(404 화면)", x_missing)
    out["X-s404"] = _entry("없는 세션 /s/<id>", x_s404)
    out["X-r404"] = _entry("없는 요청 /r/<id>", x_r404)
    out["X-auth"] = _entry("콘솔을 다시 열어 줘(쿠키 없음)", x_auth, opt={"bad_cookie": True})
    out["X-conn-down"] = _entry("서버 연결 끊김(서버를 끄고 8초 뒤)", x_conn_down, opt={"kill_server": True})
    out["X-home-request"] = _entry("승인 요청이 쌓인 홈(헤더 알림 말풍선)", x_home_request, {"ready": ".nb-btn"})
    out["X-notice-dialog"] = _entry("알림 패널(대화상자) 열림", x_notice_dialog, {"clicks": [".nb-btn"], "ready": ".nb-dialog"}, {"dialog": ".nb-btn"})
    out["X-session-ended"] = _entry("끝난 터미널 세션 + 콘솔에서 이어 가기 상자", x_ended, {"ready": "[data-r=cont]:not([hidden])"})
    out["X-plan"] = _entry("계획 확인 요청 /r/<id>", x_plan)
    out["X-perm-plain"] = _entry("보통 승인 요청 /r/<id>", x_perm_plain)
    out["X-pipeline"] = _entry("파이프라인 탭", x_pipeline, {"ready": ".po-pl-page"})
    out["X-pipeline-empty"] = _entry("파이프라인 탭(세션 없음)", x_pipeline_empty, {"ready": ".po-pl-page"})
    out["X-question-request"] = _entry("질문 /r/<id> 전용 화면", x_question_request)
    out["X-modal-skip"] = _entry("G-09 '이 단계 건너뛰기' 대화상자", scr.g09, {"clicks": [".skiplink"], "ready": ".modal"}, {"dialog": ".skiplink"})
    out["X-modal-handoff"] = _entry("G-18 '새 세션으로 넘기기' 대화상자", scr.g18, {"clicks": [".mem-go"], "ready": ".modal"}, {"dialog": ".mem-go"})
    out["X-post-calm"] = _entry("G-11 홈을 Post 차분(fx=0)으로", scr.g11, SCREEN_CONFIG.get("G-11", {}), {"fx": "0", "only_post": True})
    out["X-post-rich"] = _entry("G-11 홈을 Post 화려(fx=2)로", scr.g11, SCREEN_CONFIG.get("G-11", {}), {"fx": "2", "only_post": True})
    return out


SCREENS = _all()

# 시험 콘솔로 못 만드는 화면(검사 못 함). 값이 이유다. 검사 출력의 '검사 못 한 화면' 에 그대로 나온다.
UNMAKEABLE = {
    "첫 화면 점검 중(wait)·점검 실패(blocking)": "점검 응답을 느리게/실패로 돌려주는 가짜 gh·claude 상태가 시험 콘솔에 없음",
    "홈 로딩·서버 연결 불가 상자": "첫 불러오기 전 한순간의 상태라 안정해서 못 띄움",
    "홈 '외 n건'·새 소식 카드·인계 띠": "내 차례 2건 이상·whats-new·인계 직후 상태를 만드는 builder 없음",
    "Post 작은 창(PiP)·장면 확대 버튼": "헤드리스 Chrome 이 Document PiP 를 못 띄움",
    "세션 오류로 멈춤·한도·MCP·권한 우회·서브에이전트·되감기·자동완성 팝업": "해당 훅 이벤트나 입력 상호작용을 만드는 builder·스크립트 없음",
    "새 작업 분석 중·분석 실패·폴더 찾아보기": "분석을 느리게/실패시키는 옵션, 트리 클릭 스크립트 없음",
    "팀 기록 읽기 실패·비었음": "가짜 gh 가 오류·빈 목록을 돌려주는 상태 없음",
    "hover·active 모양 강제 측정": "정적 검사(상태 규칙 유무) 몫으로 두고 실측에는 넣지 않음(CDP 강제 상태는 느려서 뺌)",
}


# ---------------------------------------------------------------- 띄우기
def settle(br, cfg: dict) -> None:
    end = time.time() + 15
    while time.time() < end and not br.evaluate("!!document.querySelector('main.main > *')"):
        time.sleep(0.3)
    time.sleep(1.0)
    end = time.time() + 15
    while time.time() < end and br.evaluate("document.body.innerText.indexOf('불러오는 중') >= 0"):
        time.sleep(0.4)
    end = time.time() + 15
    while time.time() < end and not br.evaluate("Array.from(document.images).every(function(i){return i.complete})"):
        time.sleep(0.3)
    for sel in cfg.get("clicks", []):
        end = time.time() + 15
        while time.time() < end and not br.evaluate(f"!!document.querySelector({json.dumps(sel)})"):
            time.sleep(0.3)
        br.evaluate(f"(function(){{var e=document.querySelector({json.dumps(sel)});if(e)e.click()}})()")
        time.sleep(1.0)
    if cfg.get("ready"):
        end = time.time() + 15
        while time.time() < end and not br.evaluate(f"!!document.querySelector({json.dumps(cfg['ready'])})"):
            time.sleep(0.3)
        time.sleep(0.5)
    time.sleep(0.8)


def apply_theme(br, theme: str, fx: str = "1") -> tuple[str, str]:
    th, mode = THEMES[theme]
    br.goto(lib.BASE + "/zzz-theme")  # 같은 출처에서 테마·밝기·효과 저장(이 주소는 어떤 상태도 안 건드린다)
    br.evaluate(f"localStorage.setItem('bh-theme','{th}');localStorage.setItem('bh-mode','{mode}');localStorage.setItem('bh-fx','{fx}');localStorage.removeItem('bh-zoom')")
    return th, mode
