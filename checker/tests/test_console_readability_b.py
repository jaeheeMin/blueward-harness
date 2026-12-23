"""2026-12-01 웹 콘솔 가독성 3 · 4(세션 대화, 대화 아래 묶음) 데모 콘솔 실측 시험.

규칙(design studio 가독성 8건 rules.md)의 「확인 방법」 칸마다 시험 하나: C-CHAT-1~4, C-SESS-5~7, C-COPY-6.
데모 콘솔(checker.tests.console_mockup.fake_console.demo)의 세션 d2 는 목록 · 인라인 코드가 든 AI 답, 하네스 안내(마무리 훅),
같은 분에 이어진 AI 칸, 다음 할 일 남색 카드, 경고 띠, 입력칸, 이어 가기 패널을 모두 갖는다. 브라우저가 없으면 '검사 못 함' 으로 건너뛴다(CI 에서는 실패).
"""
from __future__ import annotations

import pytest

from checker.tests.test_console_1093_layout import _js, _open, _rect, demo  # noqa: F401  (demo 는 모듈 fixture)

WIDTHS = (1440, 760, 390)
MODES = ("light", "dark")

# 역할 토큰을 실제 색(rgb)으로 바꿔 읽는 도우미
_TOK = """
function tok(name, prop){var p=document.createElement('i');p.style.position='absolute';p.style[prop||'color']='var('+name+')';document.body.appendChild(p);var v=getComputedStyle(p)[prop||'color'];p.remove();return v;}
function rgb(s){var m=String(s).match(/[\\d.]+/g)||[0,0,0];return m.slice(0,3).map(Number);}
function lum(c){c=c.map(function(v){v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);});return 0.2126*c[0]+0.7152*c[1]+0.0722*c[2];}
function contrast(a,b){var x=lum(rgb(a)),y=lum(rgb(b));return (Math.max(x,y)+0.05)/(Math.min(x,y)+0.05);}
"""


def _d2(demo, width=1440, mode="light"):
    _open(demo, "/s/d2", width=width, mode=mode, side="0")


# ---------------------------------------------------------------- C-CHAT-1
@pytest.mark.parametrize("width", (2000, 1440, 390))
def test_C_CHAT_1_answer_and_notice_width_at_most_640(demo, width):
    br = demo["br"]
    _d2(demo, width)
    out = _js(br, _rect(None) + """
      var ai=[].map.call(document.querySelectorAll('.po-stream .msgs .ai[data-chat=ai]'),function(e){return r(e).w;});
      var nt=[].map.call(document.querySelectorAll('.po-stream .chat-note'),function(e){return r(e).w;});
      var me=document.querySelector('.po-stream .msgs .me'), ms=me?getComputedStyle(me):null;
      var list=document.querySelector('.po-stream .msgs');
      return {ai:ai, nt:nt, meMax:ms?ms.maxWidth:null, meR:me?r(me).r:null, listR:r(list).r, meW:me?r(me).w:null, listW:r(list).w};
    """)
    assert out["ai"] and out["nt"], out
    assert all(w <= 640 for w in out["ai"] + out["nt"]), out  # 본문 폭 ≤ 640
    assert out["meMax"] == "78%" and abs(out["meR"] - out["listR"]) <= 1 and out["meW"] <= out["listW"] * 0.78 + 1, out  # 내 말풍선은 오른쪽, 최대 78%


# ---------------------------------------------------------------- C-CHAT-2
def test_C_CHAT_2_label_once_for_consecutive_ai_blocks(demo):
    br = demo["br"]
    _d2(demo)
    out = _js(br, _rect(None) + _TOK + """
      var ai=[].slice.call(document.querySelectorAll('.po-stream .msgs .ai[data-chat=ai]'));
      var labels=ai.map(function(a){var e=a.querySelector(':scope > .eb');return e?e.textContent:null;});
      var first=ai[0], eb=first&&first.querySelector(':scope > .eb'), body=first&&first.querySelector('.report-body');
      var s=eb?getComputedStyle(eb):null;
      return {n:ai.length, labels:labels, fs:s&&parseFloat(s.fontSize), fw:s&&s.fontWeight, color:s&&s.color, muted:tok('--c-text-muted'),
        gap:eb&&body?Math.round(body.getBoundingClientRect().top-eb.getBoundingClientRect().bottom):null};
    """)
    assert out["n"] >= 2, out
    shown = [x for x in out["labels"] if x]
    assert len(shown) == 1 and shown[0].startswith("AI · "), out  # 같은 분에 이어진 AI 칸은 라벨 한 번
    assert out["fs"] == 12 and out["fw"] == "600" and out["color"] == out["muted"], out
    assert out["gap"] == 4, out


# ---------------------------------------------------------------- C-CHAT-3
def test_C_CHAT_3_paragraph_list_and_inline_code_rhythm(demo):
    br = demo["br"]
    _d2(demo)
    out = _js(br, _rect(None) + _TOK + """
      var md=document.querySelector('.po-stream .msgs .ai[data-chat=ai] .md');
      var kids=[].slice.call(md.children), gaps=[];
      for(var i=1;i<kids.length;i++)gaps.push({tag:kids[i].tagName,prev:kids[i-1].tagName,g:Math.round(kids[i].getBoundingClientRect().top-kids[i-1].getBoundingClientRect().bottom)});
      var ul=md.querySelector('ul'), lis=[].slice.call(ul.children);
      var liGaps=[];for(var j=1;j<lis.length;j++)liGaps.push(Math.round(lis[j].getBoundingClientRect().top-lis[j-1].getBoundingClientRect().bottom));
      var code=md.querySelector('code'), cs=getComputedStyle(code);
      var lh=parseFloat(getComputedStyle(md).lineHeight);
      function lines(e){var h=e.getBoundingClientRect().height,n=Math.max(1,Math.round(h/lh));return {h:h,n:n,off:Math.abs(h-n*lh)};}
      var withCode=[].slice.call(md.querySelectorAll('p, li')).filter(function(e){return e.querySelector('code');}).map(lines);
      var noCode=[].slice.call(md.querySelectorAll('p, li')).filter(function(e){return !e.querySelector('code');}).map(lines);
      return {gaps:gaps, liGaps:liGaps, pl:getComputedStyle(ul).paddingLeft, fs:parseFloat(cs.fontSize), ff:cs.fontFamily,
        bg:cs.backgroundColor, soft:tok('--c-neutral-soft','backgroundColor'), pad:[cs.paddingTop,cs.paddingRight,cs.paddingBottom,cs.paddingLeft],
        lh:lh, withCode:withCode, noCode:noCode};
    """)
    assert out["gaps"] and all(g["g"] == 12 for g in out["gaps"]), out["gaps"]  # 문단 사이 · 목록 앞뒤 12
    assert any(g["tag"] == "UL" for g in out["gaps"]) and any(g["prev"] == "UL" for g in out["gaps"]), out["gaps"]
    assert out["liGaps"] and all(g == 8 for g in out["liGaps"]), out["liGaps"]  # 항목 사이 8
    assert out["pl"] == "20px"
    assert out["fs"] == 13 and ("monospace" in out["ff"].lower() or "menlo" in out["ff"].lower()), out["ff"]
    assert out["bg"] == out["soft"], out
    assert out["pad"] == ["0px", "4px", "0px", "4px"], out["pad"]
    assert out["withCode"] and out["noCode"]
    assert all(x["off"] <= 1 for x in out["withCode"] + out["noCode"]), out  # 코드 있는 줄 높이 = 없는 줄 높이(본문 줄 높이의 배수)


# ---------------------------------------------------------------- C-CHAT-4
@pytest.mark.parametrize("mode", MODES)
def test_C_CHAT_4_harness_notice_looks_different_from_ai(demo, mode):
    br = demo["br"]
    _d2(demo, mode=mode)
    out = _js(br, _rect(None) + _TOK + """
      var n=document.querySelector('.po-stream .chat-note'); if(!n)return {none:true};
      var s=getComputedStyle(n), name=n.querySelector('.hn-name'), ns=getComputedStyle(name), ic=name.querySelector('svg'), body=n.querySelector('.hn-body'), bs=getComputedStyle(body);
      return {name:name.textContent, nfs:parseFloat(ns.fontSize), nfw:ns.fontWeight, ic:ic?[r(ic).w,r(ic).h]:null,
        bfs:parseFloat(bs.fontSize), bfw:bs.fontWeight, color:bs.color, text2:tok('--c-text-2'), bg:s.backgroundColor, panel:tok('--c-panel','backgroundColor'),
        bw:[s.borderTopWidth,s.borderLeftWidth], pad:[s.paddingTop,s.paddingRight,s.paddingBottom,s.paddingLeft], rad:s.borderTopLeftRadius,
        cr:contrast(bs.color,s.backgroundColor), crName:contrast(ns.color,s.backgroundColor), isAi:n.classList.contains('ai')};
    """)
    assert not out.get("none"), "하네스 안내 칸이 없다"
    assert out["name"] == "하네스 안내" and out["ic"] == [16, 16] and out["nfs"] == 12 and out["nfw"] == "600", out
    assert out["bfs"] == 14 and out["bfw"] == "400" and out["color"] == out["text2"], out
    assert out["cr"] >= 4.5 and out["crName"] >= 4.5, out  # 안내 칸 글자색 대비 4.5:1
    assert out["bg"] == out["panel"] and out["bw"] == ["0px", "0px"], out
    assert out["pad"] == ["12px", "16px", "12px", "16px"] and out["rad"] == "10px" and not out["isAi"], out


# ---------------------------------------------------------------- C-SESS-5
_BELOW = """
  var st=document.querySelector('.po-stream'), below=st&&st.querySelector(':scope > .po-below');
  if(!below)return {none:true};
  var ss=getComputedStyle(st), inL=st.getBoundingClientRect().left+parseFloat(ss.borderLeftWidth)+parseFloat(ss.paddingLeft), inR=st.getBoundingClientRect().right-parseFloat(ss.borderRightWidth)-parseFloat(ss.paddingRight);
  function vis(e){return e&&getComputedStyle(e).display!=='none'&&e.getBoundingClientRect().height>0;}
  var nav=below.querySelector('.nextstep.ask'), warn=below.querySelector('.folder-notice'), comp=below.querySelector('.followbox .comp'),
      why=below.querySelector('.followbox > [data-why]'), cont=below.querySelector('.contbox');
  var items=[nav,warn,comp,cont].filter(vis);
  function bottom(e){if(e===comp&&vis(why))return why.getBoundingClientRect().bottom;return e.getBoundingClientRect().bottom;}
  var gaps=[];for(var i=1;i<items.length;i++)gaps.push(Math.round(items[i].getBoundingClientRect().top-bottom(items[i-1])));
"""


@pytest.mark.parametrize("width", WIDTHS)
def test_C_SESS_5_bundle_one_column_gap_16_one_divider_edges(demo, width):
    br = demo["br"]
    _d2(demo, width)
    out = _js(br, _rect(None) + _BELOW + """
      var bs=getComputedStyle(below), msgs=st.querySelector(':scope > .msgs');
      var edges=items.map(function(e){var b=e.getBoundingClientRect();return [Math.round(b.left-inL),Math.round(inR-b.right)];});
      var others=[nav,warn,below.querySelector('.followbox'),below.querySelector('.flowpanel')].filter(Boolean).map(function(e){return getComputedStyle(e).borderTopStyle==='none'||e===warn?0:parseFloat(getComputedStyle(e).borderTopWidth);});
      return {n:items.length, gaps:gaps, edges:edges, bt:bs.borderTopWidth, bts:bs.borderTopStyle,
        lineL:Math.round(below.getBoundingClientRect().left-st.getBoundingClientRect().left), lineR:Math.round(st.getBoundingClientRect().right-below.getBoundingClientRect().right),
        above:Math.round(below.getBoundingClientRect().top-msgs.getBoundingClientRect().bottom), padTop:bs.paddingTop, others:others,
        msgsHasNav:!!msgs.querySelector('.nextstep')};
    """)
    assert not out.get("none"), out
    assert out["n"] == 4, out  # 남색 카드 · 경고 띠 · 입력칸 · 이어 가기 패널
    assert out["gaps"] == [16, 16, 16], out  # 묶음 안 간격 모두 16
    assert all(e == [0, 0] for e in out["edges"]), out  # 상자 좌우 끝선 = 판 안쪽 여백 선
    assert out["bt"] == "1px" and out["bts"] == "solid" and out["lineL"] <= 2 and out["lineR"] <= 2, out  # 구분선 1px 하나, 판 끝까지
    assert out["above"] == 16 and out["padTop"] == "16px", out
    assert all(o == 0 for o in out["others"]) and not out["msgsHasNav"], out  # 묶음 안 다른 구분선 없음


# ---------------------------------------------------------------- C-SESS-6
@pytest.mark.parametrize("width", (1440, 390))
def test_C_SESS_6_boxes_same_padding_title_desc_buttons_bottom_right(demo, width):
    br = demo["br"]
    _d2(demo, width)
    out = _js(br, _rect(None) + _BELOW + """
      function box(e, titleSel, descSel){
        var s=getComputedStyle(e), b=e.getBoundingClientRect(), g=e.querySelector(':scope > [data-ui="button-group"]');
        var btns=g?[].slice.call(g.querySelectorAll('button')).filter(vis):[];
        var t=titleSel?e.querySelector(titleSel):null, d=descSel?e.querySelector(descSel):null;
        var last=[].slice.call(e.children).filter(function(c){return vis(c)&&!c.matches('[data-cont-error]');}).pop();
        return {pad:[s.paddingTop,s.paddingRight,s.paddingBottom,s.paddingLeft],
          title:t?[parseFloat(getComputedStyle(t).fontSize),getComputedStyle(t).fontWeight]:null,
          desc:d?[parseFloat(getComputedStyle(d).fontSize),getComputedStyle(d).fontWeight]:null,
          gRight:g?Math.round(b.right-parseFloat(s.borderRightWidth)-parseFloat(s.paddingRight)-g.getBoundingClientRect().right):null,
          gBottom:g?Math.round(b.bottom-parseFloat(s.borderBottomWidth)-parseFloat(s.paddingBottom)-g.getBoundingClientRect().bottom):null,
          lastIsGroup:last===g, hs:btns.map(function(x){return Math.round(x.getBoundingClientRect().height);}),
          variants:btns.map(function(x){return x.getAttribute('data-variant');}),
          btnRight:btns.length?Math.round(g.getBoundingClientRect().right-btns[btns.length-1].getBoundingClientRect().right):null};
      }
      return {nav:box(nav,':scope > :is(h2,h3,b)',':scope > .sub'), warn:box(warn,null,null), cont:box(cont,':scope > .cont-h',':scope > [data-cont-state]')};
    """)
    assert not out.get("none"), out
    for k in ("nav", "warn", "cont"):
        b = out[k]
        assert b["pad"] == ["16px", "20px", "16px", "20px"], (k, b)  # 세 상자 안쪽 여백 같음
        assert b["gRight"] == 0 and b["gBottom"] == 0 and b["lastIsGroup"] and b["btnRight"] == 0, (k, b)  # 버튼 그룹 오른쪽 끝 = 내용 오른쪽 끝, 맨 아래
        assert b["hs"] and all(h == 32 for h in b["hs"]), (k, b)
    for k in ("nav", "cont"):
        assert out[k]["title"] == [16, "600"] and out[k]["desc"] == [12, "400"], (k, out[k])
    assert out["cont"]["variants"][-1] == "primary" and out["cont"]["variants"].count("primary") == 1, out["cont"]  # 주 버튼 맨 오른쪽


# ---------------------------------------------------------------- C-SESS-7
@pytest.mark.parametrize("width", (1440, 390))
def test_C_SESS_7_hints_sit_8_below_target_on_its_start_line(demo, width):
    br = demo["br"]
    _d2(demo, width)
    out = _js(br, _rect(None) + _BELOW + """
      var hint=cont.querySelector('[data-cont-hint]'), field=cont.querySelector('.cont-in'), g=cont.querySelector(':scope > [data-ui="button-group"]');
      return {why:vis(why)?{dx:Math.round(why.getBoundingClientRect().left-comp.getBoundingClientRect().left),dy:Math.round(why.getBoundingClientRect().top-comp.getBoundingClientRect().bottom),pl:getComputedStyle(why).paddingLeft}:null,
        fork:{dx:Math.round(hint.getBoundingClientRect().left-field.getBoundingClientRect().left),dy:Math.round(hint.getBoundingClientRect().top-field.getBoundingClientRect().bottom),
              aboveButtons:hint.getBoundingClientRect().bottom<=g.getBoundingClientRect().top, pl:getComputedStyle(hint).paddingLeft}};
    """)
    assert not out.get("none"), out
    assert out["why"] and out["why"]["dx"] == 0 and out["why"]["dy"] == 8 and out["why"]["pl"] == "0px", out  # 입력칸 힌트: 시작 x 같음, 바로 아래 8
    assert out["fork"]["dx"] == 0 and out["fork"]["dy"] == 8 and out["fork"]["pl"] == "0px", out
    assert out["fork"]["aboveButtons"], out  # 버튼을 풀이하는 힌트는 버튼 줄 위


# ---------------------------------------------------------------- C-COPY-6
# 이어 가기 패널 제목은 상태마다(사용자 결정 2026-12-01): 닫힘 · 확인 중 · 아직 열림 · 확인 못 함. 네 제목 모두 버튼 글과 같지 않다
_CONT_TITLES = {"ended": "터미널이 닫혔어요", "loading": "터미널을 확인하고 있어요", "alive": "터미널이 아직 열려 있어요", "unknown": "터미널 상태를 확인 못 했어요"}

_SAME = """
  var below=document.querySelector('.po-stream > .po-below'), same=[];
  [].forEach.call(below.querySelectorAll('.nextstep, .folder-notice, .contbox'),function(b){
    var t=b.querySelector(':scope > :is(h2,h3,b,.cont-h)'), p=[].slice.call(b.querySelectorAll('button'));
    p.forEach(function(x){if(t&&t.textContent.trim()===x.textContent.trim())same.push(t.textContent);});
  });
  var cont=below.querySelector('.contbox'), head=cont.querySelector('.cont-h'), st=cont.querySelector('[data-cont-state]');
  return {same:same, title:head.textContent, kind:head.getAttribute('data-cont-title'), desc:st.textContent,
    buttons:[].map.call(cont.querySelectorAll('button'),function(x){return x.textContent;})};
"""


@pytest.mark.parametrize("state", ("ended", "loading", "alive", "unknown"))
def test_C_COPY_6_panel_title_follows_state_and_differs_from_buttons(demo, state):
    br = demo["br"]
    _d2(demo)
    if True:  # liveness 응답을 상태마다 직접 정해 [다시 확인하기] 로 다시 그린다. 데모 서버의 응답은 이 PC 의
        # Claude Code 세션 목록(sessions 폴더)에 달려 있어, 그 폴더가 없는 CI 에서는 닫힘 대신 unknown 이 온다
        reply = "new Promise(function(){})" if state == "loading" else \
            "Promise.resolve(new Response(JSON.stringify({state:'%s',why:'%s'}),{status:200,headers:{'Content-Type':'application/json'}}))" % (state, "세션 목록을 못 읽어." if state == "unknown" else "열림")
        br.evaluate("(function(){var f=window.fetch;window.fetch=function(u,o){if(String(u).indexOf('/liveness')>=0)return " + reply + ";return f.apply(this,arguments);};"
                    "document.querySelector('[data-cont-recheck]').click();})()")
        import time
        time.sleep(0.6)
    out = _js(br, _SAME)
    assert out["kind"] == state and out["title"] == _CONT_TITLES[state], out  # 제목 = 상태 글
    assert out["same"] == [] and out["title"] not in out["buttons"], out  # 제목 · 버튼 글 겹침 0
    assert out["title"] not in out["desc"] and out["title"].replace("터미널", "").strip() not in out["desc"], out  # 설명이 제목을 되풀이하지 않는다
    if state == "ended":
        assert "콘솔에서 이어 가기" in out["buttons"], out
