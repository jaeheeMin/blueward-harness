"""2026-12-01 웹 콘솔 가독성 6·7번(기술 탭 · 문서 화면) 데모 콘솔 실측 시험.

규칙표(design studio 가독성 8건 rules.md)의 C-SESS-4 · C-SESS-8 · C-ART-3~6 줄마다 시험 하나(C-CHECK-2).
데모 콘솔(checker.tests.console_mockup.fake_console.demo)을 헤드리스 브라우저로 열어 실제 DOM 을 잰다.
브라우저가 없으면 '검사 못 함' 으로 건너뛴다(CI 에서는 실패).
"""
from __future__ import annotations

import os
import re
import socket
import subprocess
import time

import pytest

LONG_SID = "cx-long-path"
LONG_ACTION_CMD = ("cd /Users/someone/orca/workspaces/blueward-harness/main; "
                   "W=/Users/someone/orca/workspaces/blueward-harness/view-orig; ls -la $W/plugins/harness/console/static; "
                   "git -C $W log --oneline -20 -- plugins/harness/console/static/flow-ui.js")
# 상태 이름(C-SESS-8): 다른 화면(post-logic.js LABEL)과 같은 한국어 이름만
STATE_NAMES = {"답 기다림", "막힘", "확인 못 함", "일하는 중", "승인 기다림", "끝남", "쉬는 중"}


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
        msg = "검사 못 함: 헤드리스 브라우저가 없어 가독성 6·7번 실측을 건너뜀(통과 아님)"
        if _ci():
            pytest.fail(msg)
        pytest.skip(msg)
    port = _free_port()
    url, stop = start_demo(port, tmp_path_factory.mktemp("demo_read_c"))
    try:
        base = f"http://127.0.0.1:{port}"
        status, _, resp = api_call(port, "GET", url.split(base, 1)[1])
        assert status == 302
        cookie = resp.getheader("Set-Cookie").split(";")[0].split("=", 1)[1]
        # 긴 작업 폴더 · 긴 현재 동작이 있는 터미널 세션 하나(C-SESS-8 줄바꿈 · 두 줄 말줄임을 재려고)
        long_cwd = tmp_path_factory.mktemp("w") / "customer-projects" / "purchase-order-workspace" / "blueward-harness-main"
        long_cwd.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", "-b", "docs/12-purchase-order-long-branch-name", str(long_cwd)], check=True)
        subprocess.run(["git", "-C", str(long_cwd), "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "init"], check=True)
        for body in ({"session_id": LONG_SID, "cwd": str(long_cwd), "hook_event_name": "SessionStart", "source": "startup"},
                     {"session_id": LONG_SID, "cwd": str(long_cwd), "hook_event_name": "PreToolUse", "tool_name": "Bash",
                      "tool_input": {"command": LONG_ACTION_CMD}}):
            st, _, _ = api_call(port, "POST", "/hooks/event", body)
            assert st == 200
        br = Browser(exe).__enter__()
        try:
            br.set_cookie("harness_console", cookie, base)
            br.set_viewport(1440, 900)
            br.goto(base + "/")
            br.evaluate("localStorage.setItem('bh-theme','post')")
            yield {"br": br, "base": base, "cwd": str(long_cwd)}
        finally:
            br.__exit__(None, None, None)
    finally:
        stop()


def _open(demo, path, *, width=1440, height=1000, mode="light"):
    br = demo["br"]
    br.set_viewport(width, height)
    br.evaluate(f"localStorage.setItem('bh-theme','post');localStorage.setItem('bh-mode','{mode}');localStorage.setItem('bh-side','0');localStorage.removeItem('bh-list-w');")
    br.goto(demo["base"] + path)
    time.sleep(1.8)


def _until(br, cond, timeout=8.0):
    end = time.time() + timeout
    while time.time() < end:
        if br.evaluate("(function(){try{return !!(" + cond + ");}catch(e){return false;}})()"):
            return True
        time.sleep(0.15)
    return False


def _js(br, script):
    return br.evaluate("(function(){" + script + "})()")


R = "function r(e){if(!e)return null;var b=e.getBoundingClientRect();return {l:b.left,r:b.right,t:b.top,b:b.bottom,w:b.width,h:b.height};}"
FONT = "function f(e){var s=getComputedStyle(e);return {fs:parseFloat(s.fontSize),fw:s.fontWeight,fam:s.fontFamily,lh:parseFloat(s.lineHeight),color:s.color};}"
# 글자 사이마다 줄이 바뀌는지 재서, 바뀐 자리 앞뒤 글자를 돌려준다(글자 중간 줄바꿈 판정)
BREAKS = """function breaks(el){var out=[], w=document.createTreeWalker(el,NodeFilter.SHOW_TEXT), txt='', pos=[];
  while(w.nextNode()){var n=w.currentNode;for(var i=0;i<n.length;i++){var rg=document.createRange();rg.setStart(n,i);rg.setEnd(n,i+1);var rs=rg.getClientRects();
    if(!rs.length)continue;txt+=n.data[i];pos.push(rs[0].top);}}
  for(var k=1;k<pos.length;k++) if(pos[k]-pos[k-1]>2) out.push(txt.slice(Math.max(0,k-12),k)+'|'+txt.slice(k,k+12));
  return out;}"""


def _tech(demo, sid="d2", width=1440, mode="light"):
    _open(demo, f"/s/{sid}", width=width, mode=mode)
    br = demo["br"]
    br.evaluate("document.querySelector('[aria-controls=po-pan-4]').click()")
    time.sleep(0.4)
    return _js(br, R + FONT + BREAKS + """
      var p=document.querySelector('#po-pan-4');
      var heads=[].map.call(p.querySelectorAll('.po-tg-h'),function(e){var s=getComputedStyle(e);return {text:e.textContent,fs:parseFloat(s.fontSize),fw:s.fontWeight,r:r(e)};});
      var groups=[].map.call(p.querySelectorAll('.po-tg'),function(g){return {key:g.getAttribute('data-tg'),r:r(g)};});
      var tools=p.querySelector('.po-tg-tools'), tl=p.querySelector('.tools-list');
      var items=[].map.call(p.querySelectorAll('.po-tkv > div'),function(d){var dt=d.querySelector('dt'),dd=d.querySelector('dd');
        return {dt:dt.textContent,dd:dd.textContent,cls:dd.className,title:dd.getAttribute('title'),dtR:r(dt),ddR:r(dd),dtF:f(dt),ddF:f(dd),
          clamp:getComputedStyle(dd).webkitLineClamp,over:dd.scrollHeight>dd.clientHeight+1,breaks:breaks(dd)};});
      var gaps=[].map.call(p.querySelectorAll('.po-tkv'),function(dl){var ds=dl.children,g=[];for(var i=1;i<ds.length;i++)g.push(Math.round(ds[i].getBoundingClientRect().top-ds[i-1].getBoundingClientRect().bottom));return g;});
      var files=[].map.call(p.querySelectorAll('.po-tfiles li'),function(li){var s=getComputedStyle(li),pa=li.querySelector('.po-path');return {r:r(li),bt:parseFloat(s.borderTopWidth),bb:parseFloat(s.borderBottomWidth),pf:f(pa),breaks:breaks(pa)};});
      var hasKv=!!p.querySelector('dl.kv');
      return {heads:heads,groups:groups,tools:tools?r(tools):null,tl:tl?{r:r(tl),cols:getComputedStyle(tl).gridTemplateColumns.split(' ').length}:null,
        items:items,gaps:gaps,files:files,hasKv:hasKv,text:p.innerText};
    """)


def _group_gap(out, a, b):
    """묶음 a 아래끝 → 묶음 b 머리 윗끝."""
    ga = [g for g in out["groups"] if g["key"] == a][0]["r"]
    hb = [h for h in out["heads"] if h["text"].startswith(b)][0]["r"]
    return round(hb["t"] - ga["b"])


# ---------------------------------------------------------------- C-SESS-4 기술 탭 묶음
def test_C_SESS_4_tech_tab_four_groups_label_above_value(demo):
    for width in (1440, 390):
        out = _tech(demo, "d2", width=width)
        names = [h["text"] for h in out["heads"]]
        assert names[0].startswith("바뀐 파일 ") and names[0].endswith("개"), names
        assert names[1:] == ["세션", "위치", "도구"], names  # 묶음 넷, 이 차례
        assert all(h["fs"] == 14 and h["fw"] == "600" for h in out["heads"]), out["heads"]  # 묶음 이름 14/600
        assert _group_gap(out, "files", "세션") == 24 and _group_gap(out, "session", "위치") == 24, out["groups"]
        assert abs(out["tools"]["t"] - [g for g in out["groups"] if g["key"] == "place"][0]["r"]["b"] - 24) <= 1  # 위치 → 도구 24
        assert not out["hasKv"]  # 라벨 칸 · 값 칸 2열(dl.kv)은 없다
        assert out["items"], out
        for it in out["items"]:
            assert it["ddR"]["t"] >= it["dtR"]["b"] - 0.5, it  # 라벨 위 · 값 아래
            assert abs(it["ddR"]["l"] - it["dtR"]["l"]) <= 0.5, it  # 같은 시작선
            assert it["dtF"]["fs"] == 12 and it["dtF"]["fw"] == "600", it  # 라벨 12/600
        assert all(g == 12 for gs in out["gaps"] for g in gs), out["gaps"]  # 항목 사이 12
        sess = [it["dt"] for it in out["items"]]
        assert sess[:2] == ["상태", "실행 방식"] and "세션 ID" in sess and "작업 폴더" in sess
        assert out["tl"] and out["tl"]["cols"] == 2  # 도구 버튼 2열 격자 그대로
        assert abs(out["tl"]["r"]["t"] - out["tools"]["b"] - 12) <= 1  # 「도구」 이름 아래 12


# ---------------------------------------------------------------- C-SESS-8 값 글자 · 줄바꿈 · 상태 이름
def test_C_SESS_8_values_mono_slash_breaks_and_korean_state(demo):
    for sid, width in (("d2", 1440), (LONG_SID, 1440), (LONG_SID, 1024), (LONG_SID, 390)):
        out = _tech(demo, sid, width=width)
        by = {it["dt"]: it for it in out["items"]}
        for name in ("모델", "작업 폴더", "세션 ID", "현재 동작"):
            if name not in by:
                continue
            it = by[name]
            assert it["ddF"]["fs"] == 13 and re.search(r"monospace|Menlo|Consolas", it["ddF"]["fam"]), (sid, it)  # 경로 · ID 13 고정폭
        for name in ("상태", "실행 방식", "서브에이전트"):
            it = by[name]
            assert it["ddF"]["fs"] == 14 and it["ddF"]["fw"] == "400" and "monospace" not in it["ddF"]["fam"], (sid, it)  # 말은 14/400
        # 글자 중간 줄바꿈 0: 경로는 「/」 뒤에서만, 그 밖의 고정폭 값(현재 동작 · ID)은 「/」 · 빈칸 · 「-」 뒤에서만
        for it in out["items"]:
            if "m" in it["cls"].split():
                for b in it["breaks"]:
                    before, after = b.split("|", 1)
                    if it["dt"] in ("저장소", "브랜치", "작업 폴더"):
                        assert before[-1:] in ("/", "\\"), (sid, width, it["dt"], b)  # Windows 경로는 「\」 뒤
                    else:
                        assert before[-1:] in ("/", " ", "-") or after[:1] == " ", (sid, width, it["dt"], b)
        for fl in out["files"]:
            for b in fl["breaks"]:
                assert b.split("|", 1)[0][-1:] == "/", (sid, b)
        # 상태 값은 한국어 이름
        assert by["상태"]["dd"] in STATE_NAMES, by["상태"]
        assert not re.search(r"\b(idle|running|ended|waiting|done)\b", by["상태"]["dd"])
        # 바뀐 파일: 구분선 없이 13px 고정폭, 항목 사이 4
        for fl in out["files"]:
            assert fl["bt"] == 0 and fl["bb"] == 0 and fl["pf"]["fs"] == 13 and re.search(r"monospace|Menlo", fl["pf"]["fam"]), fl
        for a, b in zip(out["files"], out["files"][1:]):
            assert round(b["r"]["t"] - a["r"]["b"]) == 4, (a, b)
    # 긴 경로 세션: 작업 폴더가 「/」 뒤에서 줄을 바꾸고, 현재 동작은 두 줄 + 말줄임 + 툴팁
    out = _tech(demo, LONG_SID, width=1440)
    by = {it["dt"]: it for it in out["items"]}
    assert by["작업 폴더"]["breaks"], by["작업 폴더"]  # 실제로 줄이 바뀌는 길이로 잰다
    act = by["현재 동작"]
    assert act["clamp"] == "2" and act["over"] and act["title"] and act["title"].startswith("Bash: cd /Users/someone"), act
    assert act["ddR"]["h"] <= 2 * act["ddF"]["lh"] + 1, act  # 두 줄까지
    assert by["상태"]["dd"] == "일하는 중"


# ---------------------------------------------------------------- C-ART 문서 화면(목록 화면에서 xlsx 를 고른 상태)
def _docs_list(demo, *, width=1440, mode="light", preview=None):
    """산출물 → 문서 목록 보기 → xlsx 고르기. preview: None(실제 데모) · 'empty'(빈 칸 있는 표) · 'fail'(미리보기 못 읽음)."""
    br = demo["br"]
    script = None
    if preview:  # 미리보기 응답을 페이지가 뜨기 전에 바꿔 둔다(콘솔이 같은 미리보기를 한 번 읽으면 기억해 두므로)
        script = br.call("Page.addScriptToEvaluateOnNewDocument", source="""(function(kind){var of=window.fetch;window.fetch=function(u,o){
          if(String(u).indexOf('/files/preview')>=0){
            if(kind==='fail')return Promise.resolve(new Response(JSON.stringify({error:'읽지 못했어요'}),{status:500,headers:{'Content-Type':'application/json'}}));
            return Promise.resolve(new Response(JSON.stringify({kind:'table',sheets:[{name:'Backlog',rows:[['ID','Title','Status'],['REQ-001','구매오더 조회 앱',''],['REQ-002','구매오더 변경 이력','Open']]}]}),{status:200,headers:{'Content-Type':'application/json'}}));}
          return of.apply(this,arguments);};})(%r)""" % preview)["identifier"]
    try:
        _open(demo, "/docs", width=width, mode=mode)
    finally:
        if script:
            br.call("Page.removeScriptToEvaluateOnNewDocument", identifier=script)
    listed = "!!document.querySelector('.docs-page .dlist .drow[data-path$=\\\".xlsx\\\"]')"
    for _ in range(4):  # 처음 그린 뒤 세션 데이터가 와서 화면을 다시 그리면 누른 것이 사라질 수 있어 다시 누른다
        if _until(br, listed, 2.0):
            break
        br.evaluate("var b=[].filter.call(document.querySelectorAll('button'),function(x){return x.textContent==='문서 목록 보기';})[0]; if(b) b.click();")
    assert _until(br, listed, 4.0), "문서 목록 화면으로 못 감: " + str(br.evaluate("(document.querySelector('.main')||document.body).innerText.slice(0,400)"))
    br.evaluate("var r=document.querySelector('.docs-page .dlist .drow[data-path$=\\\".xlsx\\\"]'); if(r) r.click();")
    _until(br, "!!document.querySelector('.docs-page .dprev .dhmeta') && !document.querySelector('.docs-page .dprev .dhmeta[data-check=pending]') && !!document.querySelector('.docs-page .drow[aria-current=true]')")
    time.sleep(0.3)
    return _js(br, R + FONT + """
      var page=document.querySelector('.docs-page'), grid=page&&page.querySelector('.dgrid'), pv=page&&page.querySelector('.dprev');
      if(!pv) return {none:true, text:page?page.innerText.slice(0,300):''};
      var head=pv.querySelector('.dhead'), h2=head&&head.querySelector('h2'), chip=head&&head.querySelector('.chip2'), meta=pv.querySelector('.dhmeta');
      var acts=head?[].map.call(head.querySelectorAll('.dh-acts > *'),function(b){return {text:b.textContent,r:r(b)};}):[];
      var badge=meta&&meta.querySelector('.po-st'), svg=badge&&badge.querySelector('svg');
      var chk=meta&&meta.querySelector('.dh-chk');
      var row=page.querySelector('.dlist .drow[aria-current="true"]'), rowChip=row&&row.querySelector('.chip2');
      var root=getComputedStyle(document.documentElement);
      return {grid:grid?[].map.call(grid.children,function(c){return c.className;}):[], pv:r(pv), pvText:pv.innerText, pageText:page.innerText,
        name:h2?h2.textContent:null, h2:h2?f(h2):null, h2R:r(h2), chip:chip?{text:chip.textContent,title:chip.getAttribute('title')}:null,
        acts:acts, headR:r(head), meta:meta?{text:meta.innerText,f:f(meta),r:r(meta),check:meta.getAttribute('data-check')}:null,
        badge:badge?{cls:badge.className,r:r(badge),svg:svg?svg.getAttribute('class'):null,shapes:svg?[].map.call(svg.children,function(n){return n.getAttribute('class');}):[]}:null,
        chk:chk?{text:chk.textContent,color:getComputedStyle(chk).color}:null, warnFg:root.getPropertyValue('--c-warning-fg').trim(),
        banner:!!pv.querySelector('[data-ui="notice"][data-role="warning"], .banner'),
        rowChip:rowChip?{text:rowChip.textContent,title:rowChip.getAttribute('title')}:null,
        oldInList:[].map.call(page.querySelectorAll('.docs-old'),function(d){return !!d.closest('.dlist');}),
        dnote:[].map.call(page.querySelectorAll('.dnote'),function(d){return d.textContent;}),
        dmeta:!!page.querySelector('.dmeta, .dresult')};
    """)


def _rgb(hexv):
    hexv = hexv.lstrip("#")
    return "rgb(%d, %d, %d)" % tuple(int(hexv[i:i + 2], 16) for i in (0, 2, 4))


def test_C_ART_3_docs_two_columns_no_info_column(demo):
    for width, mode in ((1440, "light"), (1024, "dark"), (390, "light")):
        out = _docs_list(demo, width=width, mode=mode)
        assert not out.get("none"), out
        assert len(out["grid"]) == 2 and "dlist" in out["grid"][0] and "dprev" in out["grid"][1], out["grid"]  # 왼쪽 목록 · 오른쪽 상세 두 칸
        for word in ("문서 검사", "할 수 있는 일", "버전 이력"):
            assert word not in out["pageText"], word
        assert not out["dmeta"]
        assert all(out["oldInList"])  # 이전 버전은 왼쪽 목록 「이전 버전 N개」 에만


def test_C_ART_4_docs_head_is_one_block_with_done_icon(demo):
    for width, mode in ((1440, "light"), (1440, "dark"), (1024, "light")):
        out = _docs_list(demo, width=width, mode=mode)
        name = out["name"]
        assert name == "BW_Backlog List_v0.1.xlsx", out
        assert out["pvText"].count(name) == 1, out["pvText"]  # 파일 이름을 다시 적는 파일 상자가 없다
        assert out["h2"]["fs"] == 16 and out["h2"]["fw"] == "600", out["h2"]
        assert out["chip"]["text"].replace("!", "").strip() == "푸시 안 함" and "v0.1" not in out["chip"]["text"], out["chip"]  # 버전 글자 없음
        assert [a["text"] for a in out["acts"]] == ["폴더에서 보기", "내려받기"], out["acts"]
        assert abs(out["acts"][-1]["r"]["r"] - out["headR"]["r"]) <= 1  # 오른쪽 끝
        assert abs((out["acts"][0]["r"]["t"] + out["acts"][0]["r"]["b"]) / 2 - (out["h2R"]["t"] + out["h2R"]["b"]) / 2) <= 1  # 첫 줄에 같이 선다
        assert out["meta"]["r"]["t"] >= out["h2R"]["b"] and out["meta"]["f"]["fs"] == 12 and out["meta"]["f"]["fw"] == "400", out["meta"]
        assert out["meta"]["text"].startswith("양식 칸 8개 모두 채움") and "1 KB" in out["meta"]["text"], out["meta"]
        b = out["badge"]
        assert b and "po-st-done" in b["cls"] and b["svg"] == "sti sti-k-done" and "sti-done" in b["shapes"] and "sti-on-line" in b["shapes"], b  # C-STATE-1 끝남 SVG
        assert round(b["r"]["w"]) == 16 and round(b["r"]["h"]) == 16, b
    narrow = _docs_list(demo, width=390)
    assert narrow["meta"]["r"]["t"] >= narrow["h2R"]["b"] and narrow["acts"][0]["r"]["t"] >= narrow["meta"]["r"]["b"], narrow  # 좁으면 이름 → 결과 → 버튼


def test_C_ART_5_docs_each_info_once_and_check_states(demo):
    out = _docs_list(demo)
    pv = out["pvText"]
    for info in ("BW_Backlog List_v0.1.xlsx", "v0.1", "푸시 안 함", "양식 칸 8개 모두 채움", "1 KB"):
        assert pv.count(info) == 1, (info, pv)
    clock = re.findall(r"\b\d{1,2}:\d{2}\b|방금", out["meta"]["text"])
    assert len(clock) == 1 and pv.count(clock[0]) == 1, (clock, pv)
    # 빈 칸 있음: 체크 없이 경고 글 + 노란 띠
    empty = _docs_list(demo, preview="empty")
    assert empty["meta"]["check"] == "empty" and empty["badge"] is None, empty["meta"]
    assert empty["chk"]["text"] == "양식 칸 6개 중 5개 채움" and empty["chk"]["color"] == _rgb(empty["warnFg"]), empty["chk"]
    assert empty["banner"] and "비어 있는 칸 1개" in empty["pvText"]
    assert empty["pvText"].count("양식 칸 6개 중 5개 채움") == 1
    # 확인 못 함: C-STATE-1 확인 못 함 아이콘
    unk = _docs_list(demo, preview="fail")
    assert unk["meta"]["check"] == "unk" and unk["badge"] and "po-st-unk" in unk["badge"]["cls"] and "sti-unk" in unk["badge"]["shapes"], unk
    assert "양식 칸 수 확인 못 함" in unk["meta"]["text"]


def test_C_ART_6_docs_legend_moves_to_chip_title(demo):
    out = _docs_list(demo)
    assert not any("푸시 안 함 =" in t for t in out["dnote"]), out["dnote"]  # 범례 문장 0개
    assert "푸시 안 함 = 내 PC에만" not in out["pageText"]
    for chip in (out["chip"], out["rowChip"]):
        assert chip and chip["title"] and "내 PC에만" in chip["title"], chip  # 같은 풀이를 칩 title 로
