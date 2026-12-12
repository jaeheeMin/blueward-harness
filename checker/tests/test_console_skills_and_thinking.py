"""2026-12-02 사용자 지적(스킬 목록 · 생각 중 표시 · 팀 기록 프로젝트 거르기) 시험.

- `/` 스킬 목록(새 작업 · 세션 입력칸): 하네스 스킬이 다 보인다. update · scaffold 도 보이고, 콘솔을 여는 open 만 빠진다.
  전에는 서버가 update · scaffold 를 숨겼고(HIDDEN_SKILLS), 화면이 8개에서 잘라 spec · srs · start · sync · unittest · version · wrapup 이 안 보였다.
- 대화 끝 「생각하고 있어요」: 내 말 뒤 AI 답이 오기 전까지(일하는 중), 도구를 쓰는 중이면 그 동작. AI 답이 오거나 일하는 중이 아니면 사라진다.
- 팀 기록 목록 · 산출물 · 파이프라인은 위 프로젝트 고르기를 따른다(팀 기록은 전에 모든 저장소가 섞였다).
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "plugins" / "harness"
CONSOLE = PLUGIN / "console"
STATIC = CONSOLE / "static"
NODE = shutil.which("node")
sys.path.insert(0, str(CONSOLE))

import server as console_server  # noqa: E402

ALL_SKILLS = sorted(p.parent.name for p in (PLUGIN / "skills").glob("*/SKILL.md"))
SHOWN = sorted(n for n in ALL_SKILLS if n != "open")


def _node(js: str, *args: str):
    run = subprocess.run([NODE, "-e", js, str(STATIC), *args], capture_output=True, text=True, encoding="utf-8")
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


# ---------------------------------------------------------------- 정적 · 단위

def test_server_skill_info_hides_only_open():
    names = [i["name"] for i in console_server.load_skill_info(PLUGIN)]
    assert sorted(names) == SHOWN
    assert "update" in names and "scaffold" in names and "open" not in names


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_skill_menu_lists_every_runnable_skill_in_flow_then_tool_order():
    skills = console_server.load_skill_info(PLUGIN)
    flows = json.loads((PLUGIN / "workflow.json").read_text(encoding="utf-8"))
    got = _node("""
const L = require(process.argv[1] + '/flow-logic.js');
const skills = JSON.parse(process.argv[2]), flows = JSON.parse(process.argv[3]);
process.stdout.write(JSON.stringify(L.skillMenu(skills, flows)));
""", json.dumps(skills, ensure_ascii=False), json.dumps(flows, ensure_ascii=False))
    names = [i["name"] for i in got]
    assert sorted(names) == SHOWN and len(names) == len(set(names))
    assert names[:4] == ["srs", "spec", "start", "deliver"], names  # 작업 순서 스킬이 먼저(갈래 단계 차례)
    tool_order = [t["skill"] for t in flows["tools"] if t.get("kind") == "skill" and not t.get("hidden")]
    assert names[4:4 + len(tool_order)] == tool_order  # 그다음 도구 차례(workflow.json)
    assert {i["group"] for i in got[:4]} == {"작업 순서"} and {i["group"] for i in got[4:]} == {"도구"}
    assert all(i["description"] for i in got)


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_skill_menu_adds_tool_skills_an_old_server_hid():
    """서버가 아직 옛 판이라 /api/skills 에 update · scaffold 가 없어도 도구 데이터로 채운다(콘솔을 다시 띄우기 전에도 보이게)."""
    skills = [i for i in console_server.load_skill_info(PLUGIN) if i["name"] not in ("update", "scaffold")]
    flows = json.loads((PLUGIN / "workflow.json").read_text(encoding="utf-8"))
    got = _node("""
const L = require(process.argv[1] + '/flow-logic.js');
process.stdout.write(JSON.stringify(L.skillMenu(JSON.parse(process.argv[2]), JSON.parse(process.argv[3]))));
""", json.dumps(skills, ensure_ascii=False), json.dumps(flows, ensure_ascii=False))
    by = {i["name"]: i for i in got}
    assert by["update"]["description"] == "하네스 갱신" and "scaffold" in by and "open" not in by
    # 갈래 데이터를 못 읽어도 스킬 목록은 낸다(이름 차례)
    bare = _node("""
const L = require(process.argv[1] + '/flow-logic.js');
process.stdout.write(JSON.stringify(L.skillMenu([{name:'b',description:'x'},{name:'a',description:'y'}], null).map(function(i){return i.name;})));
""")
    assert bare[-2:] == ["a", "b"]


THINK_JS = """
const L = require(process.argv[1] + '/flow-logic.js');
const cases = JSON.parse(process.argv[2]);
process.stdout.write(JSON.stringify(cases.map(function (c) { return L.thinkingOf(c.s, c.sent || [], c.now || 1000, function (id) { return id; }); })));
"""


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_thinking_rules():
    me = {"role": "me", "text": "해 줘", "t": 900}
    ai = {"role": "ai", "text": "했어", "t": 950}
    note = {"role": "note", "text": "하네스 안내", "t": 960}
    cases = [
        {"s": {"status": "running", "chat": [ai, me]}},                                  # 0 내 말 뒤 일하는 중 -> 생각
        {"s": {"status": "running", "chat": [me, ai]}},                                  # 1 AI 답이 왔으면 없음
        {"s": {"status": "idle", "chat": [ai, me]}},                                     # 2 일하는 중이 아니면 없음
        {"s": {"status": "idle", "chat": [ai]}, "sent": [995]},                          # 3 방금 보낸 말(서버 대화 전) -> 생각
        {"s": {"status": "idle", "chat": [ai]}, "sent": [100]},                          # 4 오래된 보낸 말은 세지 않음
        {"s": {"status": "running", "chat": [me], "currentAction": "Bash: ls -la"}},     # 5 도구 중이면 그 동작
        {"s": {"status": "running", "chat": [me], "pendingRequestIds": ["r1"]}},         # 6 답을 기다리는 질문이 있으면 없음
        {"s": {"status": "waiting", "chat": [me]}},                                      # 7
        {"s": {"status": "ended", "chat": [me]}, "sent": [999]},                         # 8
        {"s": {"status": "running", "chat": [me, note]}},                                # 9 하네스 안내는 차례를 바꾸지 않음
        {"s": {"status": "running", "chat": [ai]}},                                      # 10 AI 답 뒤 계속 일해도 새 말이 없으면 없음
    ]
    got = _node(THINK_JS, json.dumps(cases, ensure_ascii=False))
    assert got[0] == {"text": "생각하고 있어요", "action": False}
    assert got[1] is None and got[2] is None and got[4] is None
    assert got[3] == {"text": "생각하고 있어요", "action": False}
    assert got[5]["action"] is True and got[5]["text"] != "생각하고 있어요"
    assert got[6] is None and got[7] is None and got[8] is None
    assert got[9] == {"text": "생각하고 있어요", "action": False}
    assert got[10] is None


def test_thinking_css_respects_reduced_motion_and_tokens():
    css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    assert "@keyframes po-think" in css
    i = css.index("@media (prefers-reduced-motion: reduce) { :root[data-theme=\"post\"]:root[data-theme=\"post\"] .po-think-dots > i { animation: none;")
    assert i > 0
    kinds = json.loads((ROOT / "checker" / "tests" / "console_ui" / "kinds.json").read_text(encoding="utf-8"))
    needs = [r["need"] for r in kinds["rules"]]
    assert ["po-think"] in needs and ["assist-group"] in needs


def test_ui_rules_and_whats_new_recorded():
    rules = (CONSOLE / "UI_RULES.md").read_text(encoding="utf-8")
    assert "2026-12-02 사용자 지적(스킬 목록·생각 중 표시)" in rules
    news = json.loads((CONSOLE / "whats_new.d" / "console-skills-thinking.json").read_text(encoding="utf-8"))
    assert news["lines"]


# ---------------------------------------------------------------- 데모 콘솔 실측

def _ci() -> bool:
    return os.environ.get("CI", "").lower() not in ("", "0", "false", "no")


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    from checker.tests.console_mockup.cdp import Browser, find_browser
    from checker.tests.console_mockup.fake_console.demo import api_call, start_demo

    exe = find_browser()
    if not exe:
        msg = "검사 못 함: 헤드리스 브라우저가 없어 스킬 목록 · 생각 중 실측을 건너뜀(통과 아님)"
        if _ci():
            pytest.fail(msg)
        pytest.skip(msg)
    port = _free_port()
    url, stop = start_demo(port, tmp_path_factory.mktemp("demo_skills"))
    try:
        base = f"http://127.0.0.1:{port}"
        status, _, resp = api_call(port, "GET", url.split(base, 1)[1])
        assert status == 302
        cookie = resp.getheader("Set-Cookie").split(";")[0].split("=", 1)[1]
        folders = api_call(port, "GET", "/api/repos", cookie=cookie)[1]["folders"]
        br = Browser(exe).__enter__()
        try:
            br.set_cookie("harness_console", cookie, base)
            br.set_viewport(1440, 1000)
            br.goto(base + "/")
            yield {"br": br, "base": base, "port": port, "cookie": cookie, "folders": folders, "api": api_call}
        finally:
            br.__exit__(None, None, None)
    finally:
        stop()


def _open(demo, path, project=None, mode="light"):
    br = demo["br"]
    pj = json.dumps(project if project is not None else {"all": True})
    br.evaluate(f"localStorage.setItem('bh-theme','post');localStorage.setItem('bh-mode','{mode}');localStorage.setItem('bh-post-project',{json.dumps(pj)});")
    br.goto(demo["base"] + path)
    time.sleep(1.8)


def _js(br, script):
    return br.evaluate("(function(){" + script + "})()")


def _type_slash(br, sel):
    _js(br, "var f=document.querySelector(%s);f.focus();f.value='/';f.setSelectionRange(1,1);f.dispatchEvent(new Event('input',{bubbles:true}));" % json.dumps(sel))
    time.sleep(1.0)


def _menu(br):
    return _js(br, """
      var box=document.querySelector('.assist:not([hidden])'); if(!box) return null;
      return {names:[].map.call(box.querySelectorAll('.assist-item .nm'),function(e){return e.textContent;}),
        groups:[].map.call(box.querySelectorAll('.assist-group'),function(e){return e.textContent;}),
        role:[].map.call(box.querySelectorAll('.assist-group'),function(e){return e.getAttribute('role');})};
    """)


def _key(br, key, code):
    br.call("Input.dispatchKeyEvent", type="keyDown", key=key, code=key, windowsVirtualKeyCode=code)
    br.call("Input.dispatchKeyEvent", type="keyUp", key=key, code=key, windowsVirtualKeyCode=code)


def _check_menu(br):
    m = _menu(br)
    assert m, "/ 목록이 안 열림"
    names = [n.lstrip("/") for n in m["names"]]
    assert sorted(names) == SHOWN, names
    assert "update" in names and "open" not in names
    assert m["groups"] == ["작업 순서", "도구"] and set(m["role"]) == {"presentation"}
    # 화살표로 맨 끝까지 내려가도 고른 줄이 목록 안에 보인다(목록이 길어 안에서 스크롤)
    for _ in range(len(names) - 1):
        _key(br, "ArrowDown", 40)
    time.sleep(0.2)
    v = _js(br, """
      var box=document.querySelector('.assist:not([hidden])'), sel=box.querySelector('[aria-selected=true]');
      var a=box.getBoundingClientRect(), b=sel.getBoundingClientRect();
      return {name:sel.querySelector('.nm').textContent, inside:b.top>=a.top-1 && b.bottom<=a.bottom+1, scrolled:box.scrollTop>0};
    """)
    assert v["name"] == "/" + names[-1] and v["inside"] and v["scrolled"], v
    _key(br, "Enter", 13)
    time.sleep(0.2)
    return names


def test_new_work_slash_menu_shows_all_skills(demo):
    br = demo["br"]
    _open(demo, "/new")
    _type_slash(br, ".po-new textarea")
    names = _check_menu(br)
    val = _js(br, "return document.querySelector('.po-new textarea').value;")
    assert val == "/harness:" + names[-1] + " "


def test_new_work_tools_row_has_update(demo):
    br = demo["br"]
    _open(demo, "/new")
    titles = _js(br, "return [].map.call(document.querySelectorAll('.po-ntools .tool'),function(b){return b.title;});")
    assert "/harness:update" in titles and "/harness:open" not in titles


def test_session_composer_slash_menu_shows_all_skills(demo):
    br = demo["br"]
    _open(demo, "/s/d5")
    _type_slash(br, ".po-stream textarea, .followbox textarea, textarea")
    _check_menu(br)


def _hook(demo, name, body):
    status, _, _ = demo["api"](demo["port"], "POST", f"/hooks/{name}", body)
    assert status == 200, status


def _think(br):
    return _js(br, """
      var e=document.querySelector('[data-chat=thinking]'); if(!e) return null;
      var list=e.parentNode, kids=[].slice.call(list.children), dots=[].slice.call(e.querySelectorAll('.po-think-dots > i'));
      var cs=getComputedStyle(e), last=kids.filter(function(k){return k.getAttribute('data-chat');}).pop();
      return {text:e.querySelector('.po-think-text').textContent, role:e.getAttribute('role'), live:e.getAttribute('aria-live'),
        dots:dots.length, anim:dots.length?getComputedStyle(dots[0]).animationName:'', hidden:e.querySelector('.po-think-dots').getAttribute('aria-hidden'),
        last:last===e, left:Math.round(e.getBoundingClientRect().left-e.closest('.msgs').getBoundingClientRect().left-parseFloat(getComputedStyle(e.closest('.msgs')).paddingLeft)), color:cs.color, fs:cs.fontSize};
    """)


def test_thinking_appears_after_prompt_and_goes_on_ai_reply(demo):
    br = demo["br"]
    sid, cwd = "think1", next(p for p in demo["folders"] if p.endswith("public-cloud"))
    _hook(demo, "event", {"session_id": sid, "cwd": cwd, "hook_event_name": "SessionStart"})
    _hook(demo, "stop", {"session_id": sid, "cwd": cwd, "hook_event_name": "Stop", "last_assistant_message": "준비됐어요."})
    _open(demo, "/s/" + sid, project={"path": cwd})
    assert _think(br) is None, "AI 답 뒤 쉬는 중인데 표시가 있음"
    _hook(demo, "event", {"session_id": sid, "cwd": cwd, "hook_event_name": "UserPromptSubmit", "prompt": "SRS 를 고쳐 줘"})
    time.sleep(2.5)
    t = _think(br)
    assert t, "내 말 뒤에 생각 중 표시가 없음"
    assert t["text"] == "생각하고 있어요" and t["role"] == "status" and t["live"] == "polite"
    # 움직임 줄이기가 켜진 PC(GitHub windows 러너가 그렇다)에서는 점이 멈춘다(theme-post.css prefers-reduced-motion)
    reduced = br.evaluate("matchMedia('(prefers-reduced-motion: reduce)').matches")
    assert t["dots"] == 3 and t["anim"] == ("none" if reduced else "po-think") and t["hidden"] == "true" and t["last"]
    assert t["left"] <= 1 and t["fs"] == "14px"  # AI 쪽(왼쪽), 본문 14
    _hook(demo, "event", {"session_id": sid, "cwd": cwd, "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "ls"}})
    time.sleep(2.5)
    t2 = _think(br)
    assert t2 and t2["text"] != "생각하고 있어요" and "중" in t2["text"], t2  # 도구 중이면 그 동작(예: 명령 실행 중)
    _hook(demo, "stop", {"session_id": sid, "cwd": cwd, "hook_event_name": "Stop", "last_assistant_message": "고쳤어요."})
    time.sleep(2.5)
    assert _think(br) is None, "AI 답이 왔는데 표시가 남음"


def test_thinking_dots_still_when_reduced_motion(demo):
    br = demo["br"]
    sid, cwd = "think2", next(p for p in demo["folders"] if p.endswith("public-cloud"))
    _hook(demo, "event", {"session_id": sid, "cwd": cwd, "hook_event_name": "SessionStart"})
    _hook(demo, "event", {"session_id": sid, "cwd": cwd, "hook_event_name": "UserPromptSubmit", "prompt": "생각해 줘"})
    br.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
    try:
        _open(demo, "/s/" + sid, project={"path": cwd}, mode="dark")
        t = _think(br)
        assert t and t["anim"] == "none"
    finally:
        br.call("Emulation.setEmulatedMedia", features=[])


# ---- 팀 기록 · 산출물 · 파이프라인은 위 프로젝트 고르기를 따른다 ----

def _troubles(br):
    for _ in range(20):
        m = _js(br, """
          var line=document.querySelector('.tb-page .ptitle .line'); if(!line || /읽는 중/.test(line.textContent)) return null;
          return {line:line.textContent, recs:document.querySelectorAll('.tb-page a.rec').length,
            unk:[].map.call(document.querySelectorAll('.tb-page .tb-empty .tb-unk-t'),function(e){return e.parentNode.textContent;}),
            projectCombo:!!document.getElementById('tb-project-list')};
        """)
        if m:
            return m
        time.sleep(0.5)
    raise AssertionError("팀 기록 목록이 그려지지 않음")


def test_troubles_follow_top_project_picker(demo):
    br = demo["br"]
    pc = next(p for p in demo["folders"] if p.endswith("public-cloud"))
    pm = next(p for p in demo["folders"] if p.endswith("purchase-manual"))
    _open(demo, "/troubles", project={"all": True})
    a = _troubles(br)
    assert a["projectCombo"] and any("purchase-manual" in u for u in a["unk"]), a  # 모든 저장소: 이 화면의 「프로젝트」 칸으로 거른다
    _open(demo, "/troubles", project={"path": pc})
    m = _troubles(br)
    assert m["line"].startswith("프로젝트 1곳 · 기록 8건") and m["recs"] == 8, m
    assert not m["unk"] and not m["projectCombo"], m  # 다른 저장소(purchase-manual) 줄이 섞이지 않고, 고르기 칸도 없다
    _open(demo, "/troubles", project={"path": pm})
    p = _troubles(br)
    assert p["recs"] == 0 and p["line"].startswith("프로젝트 0곳 · 기록 0건"), p
    assert len(p["unk"]) == 1 and "purchase-manual" in p["unk"][0], p


def test_troubles_rescope_when_picker_changes_in_place(demo):
    br = demo["br"]
    pc = next(p for p in demo["folders"] if p.endswith("public-cloud"))
    pm = next(p for p in demo["folders"] if p.endswith("purchase-manual"))
    _open(demo, "/troubles", project={"path": pc})
    assert _troubles(br)["recs"] == 8
    # 화면을 떠나지 않고 위 프로젝트 고르기 칸에서 바꾸면 그 자리에서 다시 읽는다(onData)
    key = demo["folders"][pm]["key"]
    ok = _js(br, """
      var sel=[].filter.call(document.querySelectorAll('select'),function(s){return [].some.call(s.options,function(o){return o.value==='*';});})[0];
      if(!sel) return false; sel.value=%s; sel.dispatchEvent(new Event('change',{bubbles:true})); return true;
    """ % json.dumps(key))
    assert ok, "위 프로젝트 고르기 칸이 없음"
    time.sleep(2.0)
    assert _troubles(br)["recs"] == 0


def test_docs_and_pipeline_follow_top_project_picker(demo):
    br = demo["br"]
    pc = next(p for p in demo["folders"] if p.endswith("public-cloud"))
    pm = next(p for p in demo["folders"] if p.endswith("purchase-manual"))
    _open(demo, "/pipeline", project={"path": pc})
    time.sleep(1.5)
    repos_pc = _js(br, "return [].map.call(document.querySelectorAll('.po-pl[data-repo]'),function(e){return e.getAttribute('data-repo');});")
    _open(demo, "/pipeline", project={"path": pm})
    time.sleep(1.5)
    repos_pm = _js(br, "return [].map.call(document.querySelectorAll('.po-pl[data-repo]'),function(e){return e.getAttribute('data-repo');});")
    assert repos_pc and all(r == "public-cloud" for r in repos_pc), repos_pc
    assert "public-cloud" not in repos_pm, repos_pm
    _open(demo, "/docs", project={"path": pc})
    time.sleep(2.0)
    docs_pc = _js(br, "return document.querySelector('.docs-page').textContent;")
    _open(demo, "/docs", project={"path": pm})
    time.sleep(2.0)
    docs_pm = _js(br, "return document.querySelector('.docs-page').textContent;")
    assert ".xlsx" in docs_pc and ".xlsx" not in docs_pm and "아직 만든 문서가 없어요" in docs_pm, (docs_pc[:300], docs_pm[:300])
