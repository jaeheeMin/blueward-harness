"""SAP 공식 ADT MCP(VS Code ADT 확장 안) 도구를 MCP 가드·소스 대조·활성화 추적에 연결(#1101).

공식 서버는 하나이고 도구 이름이 모두 `abap_` 로 시작하며, 도구마다 `destination` 인자로
시스템·클라이언트를 고른다. 커뮤니티 ADT MCP 경로는 그대로 두므로(되돌아갈 길) 예전 파일과
커뮤니티 도구 판정이 바뀌지 않는 것도 함께 본다.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from checker.tests.test_adt_tiers import TIERS_YAML, _decision, _project, _reason, _run
from checker.tests.test_plugin_layout import PLUGIN_ROOT

HOOKS_DIR = PLUGIN_ROOT / "hooks"
ENGINE_ROOT = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(HOOKS_DIR))
import adt_tiers  # noqa: E402

DEFAULTS = adt_tiers.load_defaults()
SERVER = "adt-vscode"
AI_TOOLS = ["abap_explain_object", "abap_atc_ai_start_fix", "abap_atc_ai_get_fix_result", "abap_docs_dcp"]

OFFICIAL_YAML = """\
system: Z5U

servers:
  abap-adt-z5u:
    client: "100"
    role: customizing
    writes_allowed: false
    data_access: deny

  abap-adt-z5u-dev:
    client: "080"
    role: development
    writes_allowed: true

write_tools:
  - setObjectSource
  - createObject
  - abap_object_edit_file
  - abap_object_create
  - abap_object_activate

data_tools:
  - tableContents
  - runQuery
  - abap_feed_query

deny_tools:
  - abap_explain_object
  - abap_atc_ai_start_fix
  - abap_atc_ai_get_fix_result
  - abap_docs_dcp
"""

needs_uv = pytest.mark.skipif(shutil.which("uv") is None, reason="uv 가 없으면 엔진을 받을 수 없다")


def _tiers(text: str = OFFICIAL_YAML) -> adt_tiers.Tiers:
    return adt_tiers.parse_tiers(text)


def _decide(tool: str, tool_input: dict, tiers=None, defaults=DEFAULTS):
    return adt_tiers.decide(f"mcp__{SERVER}__{tool}", tool_input, tiers, defaults.data_tools, defaults)


# --- destination 판정(순수 함수) ---------------------------------------------

@pytest.mark.parametrize("dest", ["Z5U_080_USER_KO", "Z5U_080", "z5u_080_user_ko", " Z5U_080_ANOTHER_EN "])
def test_080_destination_의_공식_쓰기는_통과한다(dest):
    d = _decide("abap_object_edit_file", {"destination": dest}, _tiers())
    assert d.kind == "pass"


@pytest.mark.parametrize("dest", ["Z5U_100_USER_KO", "Z5U_100"])
def test_100_destination_의_공식_쓰기는_거절한다(dest):
    d = _decide("abap_object_create", {"destination": dest}, _tiers())
    assert d.kind == "deny"
    assert "writes_allowed: false" in d.reason and "abap-adt-z5u(100 customizing)" in d.reason
    assert "abap-adt-z5u-dev" in d.reason  # 쓰기 허용 항목을 알린다
    assert "다음: 멈추고 사람에게 알리십시오" in d.reason


def test_시스템_id_만_주면_클라이언트가_둘이라_거절하고_전체_id_를_요구한다():
    d = _decide("abap_object_edit_file", {"destination": "Z5U"}, _tiers())
    assert d.kind == "deny"
    assert "시스템 ID 만" in d.reason and "클라이언트가 여럿" in d.reason
    assert "전체 destination ID" in d.reason
    assert "abap-adt-z5u(100 customizing)" in d.reason and "abap-adt-z5u-dev(080 development)" in d.reason


def test_시스템_id_만_주면_항목이_하나여도_거절한다():
    """서버는 로그온된 destination 중 첫 번째를 쓰므로 파일에 080 하나뿐이어도 훅은 클라이언트를 모른다."""
    tiers = _tiers(
        "system: Z5U\nservers:\n  abap-adt-z5u-dev:\n    client: \"080\"\n    writes_allowed: true\n"
        "write_tools: [abap_object_edit_file]\n"
    )
    d = _decide("abap_object_edit_file", {"destination": "Z5U"}, tiers)
    assert d.kind == "deny" and "전체 destination ID" in d.reason


@pytest.mark.parametrize("tool_input", [{}, {"destination": ""}, {"destination": "   "}, {"destination": 80}])
def test_destination_이_없으면_거절한다(tool_input):
    d = _decide("abap_object_activate", tool_input, _tiers())
    assert d.kind == "deny"
    assert "destination 이 없어" in d.reason and "통과시키지 않습니다" in d.reason


@pytest.mark.parametrize("dest", ["Z5U_200_USER_KO", "ABC_080", "weird-destination"])
def test_파일에_없는_destination_의_쓰기는_거절한다(dest):
    d = _decide("abap_object_edit_file", {"destination": dest}, _tiers())
    assert d.kind == "deny"
    assert "어느 서버 항목에도 맞지 않아" in d.reason


def test_destinations_를_적으면_system_client_대신_그것으로_찾는다():
    text = OFFICIAL_YAML.replace(
        '    role: development\n', '    role: development\n    destinations: [QAS_200]\n')
    tiers = _tiers(text)
    assert _decide("abap_object_edit_file", {"destination": "QAS_200_DEV_EN"}, tiers).kind == "pass"
    assert _decide("abap_object_edit_file", {"destination": "Z5U_080"}, tiers).kind == "deny"


def test_같은_destination_을_맡는_항목이_섞여_있으면_거절한다():
    text = OFFICIAL_YAML.replace('    client: "100"\n', '    client: "080"\n')
    d = _decide("abap_object_edit_file", {"destination": "Z5U_080_USER_KO"}, _tiers(text))
    assert d.kind == "deny" and "writes_allowed: false" in d.reason


def test_따옴표_없이_적은_클라이언트도_세_자리로_맞춘다():
    text = OFFICIAL_YAML.replace('client: "080"', "client: 080")
    assert _decide("abap_object_edit_file", {"destination": "Z5U_080"}, _tiers(text)).kind == "pass"


@pytest.mark.parametrize("value", ["[Z5U]", "[080]", "[]", "Z5U_080"])
def test_destinations_모양이_틀리면_tierserror(value):
    text = OFFICIAL_YAML.replace('    role: development\n', f'    role: development\n    destinations: {value}\n')
    with pytest.raises(adt_tiers.TiersError):
        _tiers(text)


def test_write_tools_에_없는_공식_조회_도구는_통과한다():
    assert _decide("abap_object_read_file", {"destination": "Z5U_100"}, _tiers()).kind == "pass"


def test_파일이_없으면_공식_쓰기는_테넌트로는_막지_않는다():
    assert _decide("abap_object_edit_file", {"destination": "Z5U_100"}, None).kind == "pass"


# --- 데이터 도구·AI-Unit 도구 -------------------------------------------------

def test_feed_query_는_데이터_경로로_가_data_access_deny_항목이면_거절한다():
    d = _decide("abap_feed_query", {"destination": "Z5U_100_USER_KO", "feedId": "/sap/bc/adt/runtime/dumps"}, _tiers())
    assert d.kind == "deny" and "data_access: deny" in d.reason


def test_feed_query_는_ask_항목이면_되묻는다():
    d = _decide("abap_feed_query", {"destination": "Z5U_080_USER_KO", "feedId": "x"}, _tiers())
    assert d.kind == "ask" and "abap_feed_query" in d.reason


def test_feed_query_시스템_id_만이면_가장_엄한_data_access_를_쓴다():
    d = _decide("abap_feed_query", {"destination": "Z5U", "feedId": "x"}, _tiers())
    assert d.kind == "deny"


def test_feed_query_는_파일이_없어도_기본_목록으로_되묻는다():
    assert "abap_feed_query" in DEFAULTS.data_tools
    d = _decide("abap_feed_query", {"destination": "Z5U_100", "feedId": "x"}, None)
    assert d.kind == "ask"


def test_feed_query_allow_항목이어도_필드_선택이_없어_되묻는다():
    text = OFFICIAL_YAML.replace("    writes_allowed: true\n", "    writes_allowed: true\n    data_access: allow\n")
    d = _decide("abap_feed_query", {"destination": "Z5U_080", "feedId": "x"}, _tiers(text))
    assert d.kind == "ask"


@pytest.mark.parametrize("tool", AI_TOOLS)
@pytest.mark.parametrize("dest", ["Z5U_080_USER_KO", "Z5U_100", None])
def test_deny_tools_의_ai_unit_도구는_destination_과_관계없이_거절한다(tool, dest):
    d = _decide(tool, {} if dest is None else {"destination": dest}, _tiers())
    assert d.kind == "deny" and "deny_tools" in d.reason


def test_deny_tools_를_안_적으면_ai_unit_도구를_막지_않는다():
    text = OFFICIAL_YAML.split("deny_tools:")[0]
    assert _decide("abap_explain_object", {"destination": "Z5U_080"}, _tiers(text)).kind == "pass"


def test_기본_파일의_deny_tools_도_적용된다():
    defaults = adt_tiers.Defaults(DEFAULTS.data_tools, frozenset({"abap_docs_dcp"}), DEFAULTS.destination_tool_prefix)
    assert _decide("abap_docs_dcp", {"destination": "Z5U_080"}, None, defaults).kind == "deny"


# --- 예전 파일·커뮤니티 경로 그대로 -------------------------------------------

_COMMUNITY_CASES = [
    ("mcp__abap-adt-z5u__setObjectSource", {}),
    ("mcp__abap-adt-z5u-dev__setObjectSource", {}),
    ("mcp__abap-adt-unknown__createObject", {}),
    ("mcp__abap-adt-z5u__runQuery", {"sqlQuery": "SELECT * FROM t000"}),
    ("mcp__abap-adt-z5u__tableContents", {"ddicEntityName": "T000"}),
    ("mcp__abap-adt-z5u__getObjectSource", {}),
    ("mcp__abap-adt-z5u__runClass", {}),
]


@pytest.mark.parametrize("tool,tool_input", _COMMUNITY_CASES)
def test_예전_파일과_커뮤니티_도구는_판정이_그대로다(tool, tool_input):
    tiers = adt_tiers.parse_tiers(TIERS_YAML)
    old = adt_tiers.decide(tool, tool_input, tiers, frozenset({"tableContents", "runQuery"}))
    new = adt_tiers.decide(tool, tool_input, tiers, DEFAULTS.data_tools, DEFAULTS)
    assert (old.kind, old.reason) == (new.kind, new.reason)


def test_예전_파일은_새_키_없이_그대로_읽힌다():
    tiers = adt_tiers.parse_tiers(TIERS_YAML)
    assert tiers.deny_tools == frozenset()
    assert all(info["destinations"] is None for info in tiers.servers.values())


def test_예전_파일에는_공식_도구가_write_tools_에_없어_쓰기_판정을_하지_않는다():
    tiers = adt_tiers.parse_tiers(TIERS_YAML)
    assert _decide("abap_object_edit_file", {"destination": "XXX_100"}, tiers).kind == "pass"


# --- 훅(설치본) ---------------------------------------------------------------

@pytest.fixture(scope="module")
def hook(tmp_path_factory) -> Path:
    dest = tmp_path_factory.mktemp("harness-installed-official") / "harness"
    shutil.copytree(PLUGIN_ROOT, dest)
    return dest / "hooks" / "mcp_source_guard.py"


def _tool(name: str) -> str:
    return f"mcp__{SERVER}__{name}"


def _edit(dest="Z5U_080_USER_KO", ident=None, old="lv_a", new="lv_b", **extra):
    return {"destination": dest, "objectIdentifier": ident or {"affFileName": "zcl_x.clas.abap"},
            "oldString": old, "newString": new, **extra}


def _with_src(repo: Path, rel: str, text: str) -> Path:
    path = repo / "src" / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_훅_100_destination_공식_쓰기는_엔진_전에_거절한다(hook, tmp_path):
    repo = _project(tmp_path, OFFICIAL_YAML)
    code, out = _run(hook, repo, _tool("abap_object_edit_file"), _edit(dest="Z5U_100_USER_KO"))
    assert code == 0 and _decision(out) == "deny" and "writes_allowed: false" in _reason(out)


def test_훅_시스템_id_만이면_거절한다(hook, tmp_path):
    repo = _project(tmp_path, OFFICIAL_YAML)
    code, out = _run(hook, repo, _tool("abap_object_activate"),
                     {"destination": "Z5U", "objectIdentifiers": [{"objectName": "ZCL_X"}]})
    assert _decision(out) == "deny" and "전체 destination ID" in _reason(out)


def test_훅_destination_없으면_거절한다(hook, tmp_path):
    repo = _project(tmp_path, OFFICIAL_YAML)
    code, out = _run(hook, repo, _tool("abap_object_activate"), {"objectIdentifiers": [{"objectName": "ZCL_X"}]})
    assert _decision(out) == "deny" and "destination 이 없어" in _reason(out)


def test_훅_feed_query_는_되묻고_ai_unit_은_거절한다(hook, tmp_path):
    repo = _project(tmp_path, OFFICIAL_YAML)
    _, out = _run(hook, repo, _tool("abap_feed_query"), {"destination": "Z5U_080", "feedId": "x"})
    assert _decision(out) == "ask"
    _, out = _run(hook, repo, _tool("abap_atc_ai_start_fix"), {"destination": "Z5U_080", "worklistId": "w"})
    assert _decision(out) == "deny" and "deny_tools" in _reason(out)


def test_훅_공식_조회_도구는_통과한다(hook, tmp_path):
    repo = _project(tmp_path, OFFICIAL_YAML)
    code, out = _run(hook, repo, _tool("abap_object_read_file"),
                     {"destination": "Z5U_100", "objectIdentifier": {"objectName": "ZCL_X"}})
    assert code == 0 and out is None


def test_훅_파일이_깨졌으면_공식_도구도_검사_불능으로_거절한다(hook, tmp_path):
    repo = _project(tmp_path, OFFICIAL_YAML.replace("write_tools:", "write_tools: &a"))
    _, out = _run(hook, repo, _tool("abap_feed_query"), {"destination": "Z5U_080", "feedId": "x"})
    assert _decision(out) == "deny" and "확인할 수 없었습니다" in _reason(out)


# --- abap_object_edit_file 소스 대조 -----------------------------------------

@needs_uv
def test_edit_file_로컬_파일에_적용한_결과가_깨끗하면_통과한다(hook, tmp_path):
    repo = _project(tmp_path, OFFICIAL_YAML)
    _with_src(repo, "zpkg/zcl_x.clas.abap", "DATA lv_a TYPE i.\n")
    code, out = _run(hook, repo, _tool("abap_object_edit_file"), _edit(), str(ENGINE_ROOT))
    assert code == 0 and out is None


@needs_uv
def test_edit_file_로컬_파일에_적용한_결과가_위반이면_거절한다(hook, tmp_path):
    repo = _project(tmp_path, OFFICIAL_YAML)
    _with_src(repo, "zcl_x.clas.abap", "DATA lv_a TYPE i.\n")
    _, out = _run(hook, repo, _tool("abap_object_edit_file"), _edit(new="주문번호"), str(ENGINE_ROOT))
    assert _decision(out) == "deny"
    assert "CR-001" in _reason(out) and "zcl_x.clas.abap" in _reason(out)


@needs_uv
def test_edit_file_은_앞뒤_코드를_합쳐_cr002_도_본다(hook, tmp_path):
    """newString 조각만으로는 반복문이 안 보이지만, 로컬 파일에 적용하면 LOOP 안의 SELECT 가 된다."""
    repo = _project(tmp_path, OFFICIAL_YAML)
    _with_src(repo, "zcl_x.clas.abap",
              "LOOP AT lt_order INTO ls_order.\n  \" here\nENDLOOP.\n")
    new = "SELECT SINGLE vbeln FROM vbak INTO ls_vbak-vbeln WHERE vbeln = ls_order-vbeln."
    _, out = _run(hook, repo, _tool("abap_object_edit_file"),
                  _edit(ident={"objectName": "ZCL_X", "objectType": "CLAS"}, old="\" here", new=new),
                  str(ENGINE_ROOT))
    assert _decision(out) == "deny" and "CR-002" in _reason(out)


@needs_uv
def test_edit_file_로컬_파일이_없으면_조각만_보고_되묻는다(hook, tmp_path):
    repo = _project(tmp_path, OFFICIAL_YAML)
    _, out = _run(hook, repo, _tool("abap_object_edit_file"), _edit(), str(ENGINE_ROOT))
    assert _decision(out) == "ask"
    reason = _reason(out)
    assert "검사 불능" in reason and "src/" in reason and "CR-002" in reason


@needs_uv
def test_edit_file_로컬_파일이_없어도_조각에_위반이_있으면_거절한다(hook, tmp_path):
    repo = _project(tmp_path, OFFICIAL_YAML)
    _, out = _run(hook, repo, _tool("abap_object_edit_file"), _edit(new="DATA 주문번호 TYPE i."), str(ENGINE_ROOT))
    assert _decision(out) == "deny" and "CR-001" in _reason(out)


@needs_uv
@pytest.mark.parametrize("local", ["DATA lv_c TYPE i.\n", "DATA lv_a TYPE i.\nDATA lv_a2 TYPE lv_a.\n"])
def test_edit_file_oldstring_을_못_찾거나_여럿이면_되묻는다(hook, tmp_path, local):
    repo = _project(tmp_path, OFFICIAL_YAML)
    _with_src(repo, "zcl_x.clas.abap", local)
    _, out = _run(hook, repo, _tool("abap_object_edit_file"), _edit(), str(ENGINE_ROOT))
    assert _decision(out) == "ask" and "검사 불능" in _reason(out)


@needs_uv
def test_edit_file_replaceall_이면_여러_곳을_바꿔_검사한다(hook, tmp_path):
    repo = _project(tmp_path, OFFICIAL_YAML)
    _with_src(repo, "zcl_x.clas.abap", "DATA lv_a TYPE i.\nDATA lv_a2 TYPE lv_a.\n")
    code, out = _run(hook, repo, _tool("abap_object_edit_file"), _edit(replaceAll=True), str(ENGINE_ROOT))
    assert code == 0 and out is None


@needs_uv
def test_edit_file_빈_파일에_넣기는_newstring_전체를_검사한다(hook, tmp_path):
    repo = _project(tmp_path, OFFICIAL_YAML)
    ident = {"uri": "abap:/repotree-v1/Z5U_080/System%20Library/ZLOCAL/zcl_x.clas.testclasses.abap"}
    code, out = _run(hook, repo, _tool("abap_object_edit_file"),
                     _edit(ident=ident, old="", new="CLASS ltc_x DEFINITION FOR TESTING.\nENDCLASS.\n"),
                     str(ENGINE_ROOT))
    assert code == 0 and out is None
    _, out = _run(hook, repo, _tool("abap_object_edit_file"),
                  _edit(ident=ident, old="", new="DATA 주문 TYPE i.\n"), str(ENGINE_ROOT))
    assert _decision(out) == "deny" and "CR-001" in _reason(out)


def test_edit_file_언어를_모르는_식별자는_거절한다(hook, tmp_path):
    repo = _project(tmp_path, OFFICIAL_YAML)
    for ident in ({"objectName": "ZCL_X"}, {"affFileName": "readme"}, {"uri": "flat:/Z5U_080/x.zzzz.bin"}, "x"):
        _, out = _run(hook, repo, _tool("abap_object_edit_file"), _edit(ident=ident))
        assert _decision(out) == "deny" and "판별할 수 없어" in _reason(out), ident


def test_edit_file_코드가_아닌_파일은_코드_검사를_하지_않는다(hook, tmp_path):
    repo = _project(tmp_path, OFFICIAL_YAML)  # 엔진이 없는 곳을 가리켜도 통과해야 한다
    code, out = _run(hook, repo, _tool("abap_object_edit_file"),
                     _edit(ident={"affFileName": "zcl_x.clas.json"}, old='"a"', new='"주문"'))
    assert code == 0 and out is None


@needs_uv
def test_object_create_는_objectcontent_의_이름을_cr001_로_본다(hook, tmp_path):
    repo = _project(tmp_path, OFFICIAL_YAML)
    base = {"destination": "Z5U_080", "objectType": "CLAS/OC", "transportRequestNumber": ""}
    _, out = _run(hook, repo, _tool("abap_object_create"),
                  {**base, "objectContent": json.dumps({"name": "ZCL_주문", "packageName": "ZLOCAL"})},
                  str(ENGINE_ROOT))
    assert _decision(out) == "deny" and "CR-001" in _reason(out)
    code, out = _run(hook, repo, _tool("abap_object_create"),
                     {**base, "objectContent": json.dumps({"name": "ZCL_ORDER", "packageName": "ZLOCAL"})},
                     str(ENGINE_ROOT))
    assert code == 0 and out is None
    _, out = _run(hook, repo, _tool("abap_object_create"), {**base, "objectContent": "not json"})
    assert _decision(out) == "deny" and "objectContent" in _reason(out)


# --- 활성화 추적 ---------------------------------------------------------------

@pytest.fixture(scope="module")
def act_hooks(tmp_path_factory) -> Path:
    dest = tmp_path_factory.mktemp("harness-installed-official-act") / "harness"
    shutil.copytree(PLUGIN_ROOT, dest)
    return dest / "hooks"


@pytest.fixture
def git_repo(tmp_path) -> Path:
    r = tmp_path / "repo"
    r.mkdir()
    subprocess.run(["git", "init", "-q", str(r)], check=True)
    return r


def _post(hooks, repo, tool, tool_input, response="ok"):
    payload = {"session_id": "s1", "cwd": str(repo), "tool_name": _tool(tool),
               "tool_input": tool_input, "tool_response": response}
    done = subprocess.run([sys.executable, str(hooks / "mcp_activation_tracker.py")],
                          input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr


def _gate(hooks, repo):
    done = subprocess.run([sys.executable, str(hooks / "activation_gate.py"), "check", str(repo)],
                          capture_output=True, text=True, encoding="utf-8", timeout=60)
    return done.returncode, done.stdout


def _create_class(hooks, repo):
    _post(hooks, repo, "abap_object_create", {
        "destination": "Z5U_080", "objectType": "CLAS/OC", "transportRequestNumber": "",
        "objectContent": json.dumps({"name": "zcl_x", "packageName": "ZLOCAL"})}, "Class created successfully")


OK = [{"type": "text", "text": "Activation successful"}]


@pytest.mark.parametrize("ident", [
    {"objectName": "ZCL_X", "objectType": "CLAS"},
    {"objectName": "zcl_x"},
    {"affFileName": "zcl_x.clas.abap"},
    {"uri": "abap:/repotree-v1/Z5U_080/System%20Library/ZLOCAL/Classes/ZCL_X/zcl_x.clas.abap"},
    {"uri": "/sap/bc/adt/oo/classes/zcl_x"},
])
def test_공식_생성은_written_이고_활성화_성공으로_닫힌다(act_hooks, git_repo, ident):
    _create_class(act_hooks, git_repo)
    code, out = _gate(act_hooks, git_repo)
    assert code == 1 and "CLAS:ZCL_X" in out
    _post(act_hooks, git_repo, "abap_object_activate", {"destination": "Z5U_080", "objectIdentifiers": [ident]}, OK)
    assert _gate(act_hooks, git_repo)[0] == 0


def test_공식_편집도_written_으로_남는다(act_hooks, git_repo):
    _post(act_hooks, git_repo, "abap_object_edit_file",
          {"destination": "Z5U_080", "objectIdentifier": {"affFileName": "zcl_x.clas.testclasses.abap"},
           "oldString": "", "newString": "x"}, "Edit successful.")
    code, out = _gate(act_hooks, git_repo)
    assert code == 1 and "CLAS:ZCL_X" in out and "abap_object_activate" in out


def test_공식_활성화_오류_응답은_failed(act_hooks, git_repo):
    _create_class(act_hooks, git_repo)
    _post(act_hooks, git_repo, "abap_object_activate",
          {"destination": "Z5U_080", "objectIdentifiers": [{"objectName": "ZCL_X", "objectType": "CLAS"}]},
          {"isError": True, "content": [{"type": "text", "text": "Syntax error in line 3"}]})
    code, out = _gate(act_hooks, git_repo)
    assert code == 1 and "failed" in out and "Syntax error" in out


def test_공식_활성화_응답을_모르면_unknown(act_hooks, git_repo):
    _create_class(act_hooks, git_repo)
    _post(act_hooks, git_repo, "abap_object_activate",
          {"destination": "Z5U_080", "objectIdentifiers": [{"objectName": "ZCL_X", "objectType": "CLAS"}]},
          "Something happened")
    code, out = _gate(act_hooks, git_repo)
    assert code == 1 and "unknown" in out


def test_공식_패키지_생성은_바로_활성이다(act_hooks, git_repo):
    _post(act_hooks, git_repo, "abap_object_create", {
        "destination": "Z5U_080", "objectType": "DEVC/K", "transportRequestNumber": "",
        "objectContent": json.dumps({"name": "YCM_MCP_TEST", "description": "t"})}, "Package created successfully")
    assert _gate(act_hooks, git_repo)[0] == 0


# --- hooks.json 매처 ----------------------------------------------------------

def _matchers(event: str, script: str) -> str:
    data = json.loads((HOOKS_DIR / "hooks.json").read_text(encoding="utf-8"))
    found = [e["matcher"] for e in data["hooks"][event] for h in e["hooks"] if script in h.get("command", "")]
    assert len(found) == 1
    return found[0]


@pytest.mark.parametrize("tool", ["setObjectSource", "runQuery", "createObject", "abap_object_edit_file",
                                  "abap_feed_query", "abap_object_read_file", *AI_TOOLS])
@pytest.mark.parametrize("server", ["abap-adt-z5u-dev", "adt-vscode"])
def test_가드_매처가_커뮤니티와_공식_도구를_모두_잡는다(tool, server):
    assert re.fullmatch(_matchers("PreToolUse", "mcp_source_guard.py"), f"mcp__{server}__{tool}")


@pytest.mark.parametrize("tool", ["getObjectSource", "abapLint", "query"])
def test_가드_매처는_abap_로_시작하지_않는_다른_도구를_잡지_않는다(tool):
    assert not re.fullmatch(_matchers("PreToolUse", "mcp_source_guard.py"), f"mcp__adt-vscode__{tool}")


@pytest.mark.parametrize("tool", ["setObjectSource", "activateObjects", "inactiveObjects",
                                  "abap_object_create", "abap_object_edit_file", "abap_object_activate"])
def test_추적_매처가_커뮤니티와_공식_도구를_잡는다(tool):
    assert re.fullmatch(_matchers("PostToolUse", "mcp_activation_tracker.py"), f"mcp__adt-vscode__{tool}")


def test_추적_매처는_공식_조회_도구를_잡지_않는다():
    assert not re.fullmatch(_matchers("PostToolUse", "mcp_activation_tracker.py"), "mcp__adt-vscode__abap_object_read_file")


def test_예시_yaml_이_해석되고_ai_unit_도구를_막는다():
    example = PLUGIN_ROOT / "skills" / "scaffold" / "skeleton" / "env" / "adt-tiers.example.yaml"
    tiers = adt_tiers.parse_tiers(example.read_text(encoding="utf-8"))
    assert set(AI_TOOLS) <= tiers.deny_tools
    assert {"abap_object_edit_file", "abap_object_create", "abap_object_activate"} <= tiers.write_tools
    assert "abap_feed_query" in tiers.data_tools
