"""콘솔 화면에서 보이는 부품을 전수로 재는 브라우저 쪽 도우미.

화면 하나를 적재적소 상태(기본 · 올림 · 누름 · 초점)로 한 번에 강제한 뒤, 보이는 요소와 그 계산값을 돌려준다.
CDP CSS.forcePseudoState 는 요소마다 부르므로, 한 화면의 모든 노드에 한꺼번에 보내 왕복을 줄인다.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
KPATH_JS = (HERE / "kpath.js").read_text(encoding="utf-8")
THEMES = ("post",)
WIDTHS = ((1440, 900), (390, 844))

COLLECT_JS = KPATH_JS + "\n" + r"""
(function () {
  var CLICK_SEL = 'button,a[href],summary,[role=button],[role=tab],[role=link],[role=checkbox],[role=radio],[role=switch],select,[tabindex="0"],[onclick],input';
  function r2(n) { return Math.round(n * 100) / 100; }
  function num(v) { var f = parseFloat(v); return isFinite(f) ? f : 0; }
  var SIDES = ['Top', 'Right', 'Bottom', 'Left'];
  function transparent(v) { return !v || v === 'rgba(0, 0, 0, 0)' || v === 'transparent'; }
  function ancestors(e, depth) {
    var out = [], n = e.parentElement;
    for (var i = 0; i < depth && n && n.nodeType === 1; i++) { out.push(__bhPath(n, 5)); n = n.parentElement; }
    return out;
  }
  function inHead(e) {
    var n = e;
    while (n && n.nodeType === 1) {
      if (n.tagName.toLowerCase() === 'header' && (' ' + __bhCls(n) + ' ').indexOf(' top ') >= 0) return true;
      n = n.parentElement;
    }
    return false;
  }
  function inScene(e) {
    var n = e;
    while (n && n.nodeType === 1) {
      if ((' ' + __bhCls(n) + ' ').indexOf(' bh-office ') >= 0) return true;
      n = n.parentElement;
    }
    return false;
  }
  var CARD_HINTS = { 'light': 1, 'tile2': 1, 'po-dc': 1, 'po-panel': 1 };
  var TITLE_HINTS = { 'eb': 1, 'sect-h': 1, 'po-dc-s': 1, 't': 1, 'ttl': 1, 'title': 1, 'h': 1, 'hd': 1 };
  function isCardLike(e) {
    var toks = __bhCls(e).split(/\s+/);
    for (var i = 0; i < toks.length; i++) if (CARD_HINTS[toks[i]]) return true;
    return false;
  }
  function titleOf(e) {
    var cands = e.querySelectorAll('h1,h2,h3,h4,h5,h6,[class]');
    for (var i = 0; i < cands.length; i++) {
      var c = cands[i], tag = c.tagName.toLowerCase(), ok = /^h[1-6]$/.test(tag);
      if (!ok) { var toks = __bhCls(c).split(/\s+/); for (var j = 0; j < toks.length && !ok; j++) if (TITLE_HINTS[toks[j]]) ok = true; }
      if (!ok) continue;
      var t = (c.innerText || '').trim();
      if (!t) continue;
      return { fs: r2(num(getComputedStyle(c).fontSize)), text: t.slice(0, 24) };
    }
    return null;
  }
  function selected(e) {
    if (e.getAttribute('aria-pressed') === 'true') return true;
    if (e.getAttribute('aria-selected') === 'true') return true;
    if (e.getAttribute('aria-checked') === 'true') return true;
    return e.hasAttribute('aria-current') && e.getAttribute('aria-current') !== 'false';
  }
  function rec(e, tag, cs, r, clickable, pseudo) {
    var bw = SIDES.map(function (s) { return num(cs['border' + s + 'Width']); });
    var bs = SIDES.map(function (s) { return cs['border' + s + 'Style']; });
    var bc = SIDES.map(function (s) { return cs['border' + s + 'Color']; });
    var pr = e.parentElement ? e.parentElement.getBoundingClientRect() : null;
    // R9 숫자 원은 부모의 선 두께를 뺀 안쪽 경계를 재야 한다. 배지 후보(.nb-dot)에서만 부모 계산값을 더 읽는다.
    var pbw = null;
    if (!pseudo && e.parentElement && (' ' + __bhCls(e) + ' ').indexOf(' nb-dot ') >= 0) {
      var pcs = getComputedStyle(e.parentElement);
      pbw = SIDES.map(function (s) { return num(pcs['border' + s + 'Width']); });
    }
    return {
      tag: tag, cls: __bhCls(e), path: pseudo ? __bhPath(e, 5) + pseudo : __bhPath(e, 5),
      pid: __bhPath(e, 5), anc: ancestors(e, 8), text: (e.innerText || e.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 40),
      click: !!clickable, dis: pseudo ? false : (!!e.disabled || e.getAttribute('aria-disabled') === 'true'),
      scene: inScene(e), head: inHead(e), pseudo: !!pseudo, role: e.getAttribute('role') || '',
      sel: pseudo ? false : selected(e),
      x: r2(r.left), y: r2(r.top), w: r2(r.width), h: r2(r.height),
      sw: pseudo ? null : e.scrollWidth, cw: pseudo ? null : e.clientWidth,
      pr: pr ? [r2(pr.left), r2(pr.top), r2(pr.width), r2(pr.height)] : null, pbw: pbw,
      fs: r2(num(cs.fontSize)), fw: r2(num(cs.fontWeight)),
      bw: bw, bs: bs, bc: bc, bg: cs.backgroundColor, color: cs.color,
      shadow: cs.boxShadow, rad: r2(num(cs.borderTopLeftRadius)), rads: cs.borderRadius,
      clip: cs.clip || '', content: cs.content || '',
      title: pseudo ? null : (isCardLike(e) ? titleOf(e) : null)
    };
  }
  function hasBorder(cs) {
    for (var s = 0; s < 4; s++) if (num(cs['border' + SIDES[s] + 'Width']) > 0 && cs['border' + SIDES[s] + 'Style'] !== 'none') return true;
    return false;
  }
  function pseudoList(e) {
    var res = [], names = ['::before', '::after'];
    for (var k = 0; k < names.length; k++) {
      var ps;
      try { ps = getComputedStyle(e, names[k]); } catch (err) { continue; }
      if (!ps) continue;
      var content = ps.content;
      if (!content || content === 'none' || content === 'normal' || content === '') continue;
      var shadow = ps.boxShadow && ps.boxShadow !== 'none';
      if (!hasBorder(ps) && !shadow && transparent(ps.backgroundColor)) continue;
      res.push({ name: names[k], cs: ps });
    }
    return res;
  }
  var out = [], all = document.querySelectorAll('*');
  for (var i = 0; i < all.length; i++) {
    var e = all[i];
    var cs = getComputedStyle(e);
    if (cs.display === 'none' || cs.visibility !== 'visible') continue;
    var r = e.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) continue;
    if (cs.clip && cs.clip !== 'auto' && r.width <= 1 && r.height <= 1) continue;
    var tag = e.tagName.toLowerCase();
    var clickable = e.matches(CLICK_SEL) || (tag === 'label' && !!e.querySelector('input'));
    var shadow = cs.boxShadow && cs.boxShadow !== 'none';
    var radius = num(cs.borderTopLeftRadius);
    var bg = cs.backgroundColor, opaque = !transparent(bg);
    var parentBg = e.parentElement ? getComputedStyle(e.parentElement).backgroundColor : '';
    var look = hasBorder(cs) || shadow || (radius > 0 && (opaque || bg !== parentBg));
    if (clickable || look) { var o = rec(e, tag, cs, r, clickable, null); o.seq = i; out.push(o); }
    var ps = pseudoList(e);
    for (var k = 0; k < ps.length; k++) { var po = rec(e, tag + ps[k].name, ps[k].cs, r, false, ps[k].name); po.seq = i; out.push(po); }
  }
  return out;
})()
"""


# 화면이 수집 중에 다시 그려졌는지 세는 MutationObserver. 설치 겸 읽기라 부를 때마다 지금까지 센 수를 돌려준다.
# 요소 노드의 추가·삭제만 센다(글자만 바뀌는 시각 글자 같은 갱신으로 영원히 재시도하지 않게).
MUT_JS = r"""
(function () {
  if (!window.__bhMut) {
    window.__bhMutN = 0;
    window.__bhMutLast = [];
    new MutationObserver(function (list) {
      for (var i = 0; i < list.length; i++) {
        var ns = [list[i].addedNodes, list[i].removedNodes], hit = false;
        for (var j = 0; j < ns.length && !hit; j++)
          for (var k = 0; k < ns[j].length; k++)
            if (ns[j][k].nodeType === 1) { hit = true; break; }
        if (hit) {
          window.__bhMutN++;
          // 검사 불능일 때 무엇이 다시 그려졌는지 보이게 마지막 몇 건을 남긴다(#1090)
          var t = list[i].target, d = function (n) { return n.nodeType === 1 ? n.tagName.toLowerCase() + (n.className && typeof n.className === 'string' ? '.' + n.className.trim().split(/\s+/).slice(0, 2).join('.') : '') : '#' + n.nodeType; };
          var a = list[i].addedNodes[0], rm = list[i].removedNodes[0];
          window.__bhMutLast.push(d(t) + (a ? ' +' + d(a) : '') + (rm ? ' -' + d(rm) : ''));
          if (window.__bhMutLast.length > 5) window.__bhMutLast.shift();
        }
      }
    }).observe(document.documentElement, {childList: true, subtree: true});
    window.__bhMut = 1;
  }
  return window.__bhMutN;
})()
"""

# 화면의 정기 갱신(app.js 의 15초 tick 이 홈을 통째로 다시 그린다, PR 상태 1분 재조회 등)을 수집하는 동안만 멈춘다(#1090).
# 수집 한 번이 느린 러너(Windows CI 에서 시도당 약 37초)에서는 15초 tick 을 매번 맞아 네 번 다 "다시 그려짐" 으로 끝났다.
# 페이지 스크립트보다 먼저 setInterval·setTimeout 을 감싸 두고(Page.addScriptToEvaluateOnNewDocument), 멈춘 동안
# setInterval 의 차례는 건너뛰고(다음 차례에 다시 돈다) setTimeout 은 미뤘다가 풀 때 돌린다. requestAnimationFrame 과
# 이벤트 처리는 건드리지 않는다. CDP 가상 시간(Emulation.setVirtualTimePolicy)은 풀 때 시계가 앞으로 내달려 쓰지 않는다.
HOLD_JS = r"""
(function () {
  if (window.__bhHold) return;
  var held = false, queued = {}, si = window.setInterval, st = window.setTimeout, ct = window.clearTimeout;
  window.setInterval = function (fn, ms) {
    if (typeof fn !== 'function') return si.apply(window, arguments);
    var a = Array.prototype.slice.call(arguments, 2);
    return si.call(window, function () { if (!held) fn.apply(window, a); }, ms);
  };
  window.setTimeout = function (fn, ms) {
    if (typeof fn !== 'function') return st.apply(window, arguments);
    var a = Array.prototype.slice.call(arguments, 2), id;
    id = st.call(window, function () { if (held) queued[id] = function () { fn.apply(window, a); }; else fn.apply(window, a); }, ms);
    return id;
  };
  window.clearTimeout = function (id) { delete queued[id]; return ct.call(window, id); };
  window.__bhHold = function (on) {
    held = !!on;
    if (!held) { var q = queued; queued = {}; Object.keys(q).forEach(function (k) { st.call(window, q[k], 0); }); }
    return held;
  };
})();
"""


def install_timer_hold(br) -> None:
    """이후 여는 모든 문서에 HOLD_JS 를 먼저 심는다. 브라우저를 연 직후, 첫 goto 전에 부른다."""
    br.call("Page.addScriptToEvaluateOnNewDocument", source=HOLD_JS)


_MISSING = object()  # CSS.forcePseudoState 성공 응답도 빈 dict 라, 사라진 노드와 구분하려고 따로 둔다


def call_many(br, calls: list[tuple[str, dict]], ignore_missing: bool = False) -> list[dict]:
    """CDP 명령 여럿을 한꺼번에 보내고 응답을 id 별로 모은다(브라우저 도우미의 한 번짜리 call 을 그대로 확장).

    ignore_missing: 화면이 다시 그려져 사라진 노드(Could not find node)는 건너뛴다. 그 노드는 이미 화면에 없다.
    """
    ids = []
    for method, params in calls:
        br._id += 1
        ids.append(br._id)
        br.ws.send(json.dumps({"id": br._id, "method": method, "params": params}))
    got = {}
    while len(got) < len(ids):
        msg = json.loads(br.ws.recv())
        mid = msg.get("id")
        if mid in ids:
            if "error" in msg:
                if ignore_missing and "Could not find node" in str(msg["error"].get("message", "")):
                    got[mid] = _MISSING
                    continue
                raise RuntimeError(f"{msg.get('method', 'CDP')}: {msg['error']}")
            got[mid] = msg.get("result", {})
    return [got[i] for i in ids]


def _node_ids(br) -> list[int]:
    root = br.call("DOM.getDocument", depth=-1, pierce=True)["root"]["nodeId"]
    res = br.call("DOM.querySelectorAll", nodeId=root, selector="*")
    return res.get("nodeIds") or []


def _force(br, nodes: list[int], states: list[str]) -> int:
    """노드에 상태를 강제하고, 그사이 사라진 노드 수를 돌려준다."""
    if not nodes:
        return 0
    res = call_many(br, [("CSS.forcePseudoState", {"nodeId": n, "forcedPseudoClasses": states}) for n in nodes],
                    ignore_missing=True)
    return sum(1 for r in res if r is _MISSING)


def collect_states(br, attempts: int = 4) -> tuple[dict[str, list[dict]], int]:
    """기본 · 올림 · 누름 · 초점을 차례로 강제해 화면 전체 부품을 잰다. (상태별 기록, 성공한 시도 번호)를 돌려준다.

    수집 중에 화면이 다시 그려지면 새 노드는 강제되지 않은 채 기본값으로 잰다. 시도마다 DOM 변경이
    없었는지(요소 추가·삭제 0)와 사라진 노드가 없었는지 확인하고, 어긋나면 처음부터 다시 잰다.
    """
    br.call("DOM.enable")
    br.call("CSS.enable")
    # 상태를 강제한 직후 transition 이 진행 중이면 중간값을 잰다(예: 누름 바탕이 --surface 로 가는 도중).
    # 끝난 값(R5 등)을 재도록 전이·애니메이션을 끈다.
    br.evaluate("(function(){var s=document.createElement('style');s.textContent="
                "'*,*::before,*::after{transition:none!important;animation:none!important}';"
                "document.head.appendChild(s);})()")
    tried = []
    # 정기 갱신을 멈춘다. HOLD_JS 가 없는 문서(install_timer_hold 전에 연 화면)면 아무것도 안 하고 재시도에 맡긴다.
    br.evaluate("window.__bhHold && window.__bhHold(true)")
    try:
        return _collect_attempts(br, attempts, tried)
    finally:
        br.evaluate("window.__bhHold && window.__bhHold(false)")


def _collect_attempts(br, attempts: int, tried: list[str]) -> tuple[dict[str, list[dict]], int]:
    for attempt in range(1, attempts + 1):
        started = time.monotonic()
        c0 = br.evaluate(MUT_JS)
        out = {"base": br.evaluate(COLLECT_JS)}
        missing = 0
        for state in ("hover", "active", "focus"):
            # 콘솔의 초점 고리는 :focus-visible 에 걸려 있어 focus 와 함께 강제해야 계산값에 나온다(E3).
            forced = ["focus", "focus-visible"] if state == "focus" else [state]
            nodes = _node_ids(br)  # 강제 직전에 새로 받는다(앞 상태에서 다시 그려졌으면 옛 목록은 이미 사라졌다)
            missing += _force(br, nodes, forced)
            try:
                out[state] = br.evaluate(COLLECT_JS)
            finally:
                missing += _force(br, nodes, [])
        changed = br.evaluate(MUT_JS) - c0
        if changed == 0 and missing == 0:
            return out, attempt
        last = br.evaluate("(window.__bhMutLast || []).join(' | ')")
        tried.append(f"{attempt}회 변경 {changed} · 사라진 노드 {missing} · {time.monotonic() - started:.1f}s · {last}")
        time.sleep(0.5)
    raise RuntimeError("검사 못 함: 화면이 수집 중에 계속 다시 그려져 올림 · 누름 · 초점 상태를 강제하지 못했다"
                       f"(시도 {attempts}번: " + " / ".join(tried) + ")")


def set_theme(br, mode: str) -> None:
    br.evaluate("(function(){try{localStorage.setItem('bh-theme','post');localStorage.setItem('bh-mode',%s);}catch(e){}})()"
                % json.dumps(mode))


def click(br, selector: str) -> bool:
    return bool(br.evaluate(
        "(function(){var e=document.querySelector(%s);if(!e||e.disabled)return false;e.click();return true})()"
        % json.dumps(selector)))


def press_key(br, selector: str, key: str) -> None:
    br.evaluate("(function(){var e=document.querySelector(%s);if(!e)return;e.focus();"
                "e.dispatchEvent(new KeyboardEvent('keydown',{key:%s,bubbles:true,cancelable:true}));})()"
                % (json.dumps(selector), json.dumps(key)))


def open_state(br, name: str) -> bool:
    """알림 창 · 대화상자 · 펼친 고르기 목록을 실제 화면 단추로 연다. 열렸으면 True."""
    if name == "combo":
        if not click(br, ".ptop-combo-btn:not(:disabled)"):
            return False
        time.sleep(0.4)
        return bool(br.evaluate("!!document.querySelector('.ptop-combo-list:not([hidden])')"))
    if name == "notices":
        if not click(br, ".nb-btn"):
            return False
        time.sleep(0.4)
        return bool(br.evaluate("!!document.querySelector('.nb-dialog')"))
    if name == "modal":
        for sel in ("[data-next-start]:not(:disabled)", ".skiplink:not(:disabled)", "[data-next-edit]:not(:disabled)",
                    ".pill.line[data-next-start]"):
            if click(br, sel):
                time.sleep(0.4)
                if br.evaluate("!!document.querySelector('.modal')"):
                    return True
        return False
    return False
