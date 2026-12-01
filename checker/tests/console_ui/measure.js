// 웹 콘솔 한 화면을 재서 JSON 으로 돌려준다(judge 는 rules.py). 값만 낸다.
// 구성: buttons(단추 배치·모양) / layout(넘침·겹침·본문 폭·카드 정렬) / visual(글자·표면·칩·대비) / extra(여백·색 집합·제목·폼·크기·떠 있는 것)
(function () {
function buttons() {
  var SEL = 'button, [role=button], a.btn, a[class*=btn], a.pill, input[type=button], input[type=submit]';
  function vis(e) {
    var r = e.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return false;
    for (var n = e; n && n.nodeType === 1; n = n.parentElement) {
      var s = getComputedStyle(n);
      if (s.display === 'none' || s.visibility === 'hidden' || s.opacity === '0') return false;
      if (n.hasAttribute('hidden')) return false;
    }
    var d = e.closest('details'); if (d && !d.open && !e.closest('summary')) return false;
    return true;
  }
  function isRow(e) { var s = getComputedStyle(e); return /flex|grid/.test(s.display); }
  function rowParent(b) {
    var p = b.parentElement;
    // 단추 하나만 감싼 꼭 맞는 래퍼는 건너뛰고 위 조상을 줄로 본다
    for (var k = 0; k < 3 && p && p.parentElement; k++) {
      var bw = b.getBoundingClientRect().width, pw = p.getBoundingClientRect().width;
      if (pw <= bw + 4 && p.children.length === 1) p = p.parentElement; else break;
    }
    if (p && isRow(p)) return p;
    // 직접 부모가 block 이면 그 부모를 줄로 본다(인라인 흐름)
    return p;
  }
  function content(p) {
    var r = p.getBoundingClientRect(), s = getComputedStyle(p);
    var pl = parseFloat(s.paddingLeft) + parseFloat(s.borderLeftWidth), pr = parseFloat(s.paddingRight) + parseFloat(s.borderRightWidth);
    var pt = parseFloat(s.paddingTop) + parseFloat(s.borderTopWidth);
    return { l: r.left + pl, r: r.right - pr, t: r.top + pt, padL: pl, padR: pr, w: r.width - pl - pr };
  }
  function short(e) {
    var s = e.tagName.toLowerCase();
    if (e.id) s += '#' + e.id;
    var c = (e.getAttribute('class') || '').split(/\s+/).filter(Boolean).slice(0, 2);
    if (c.length) s += '.' + c.join('.');
    var a = Array.from(e.attributes).filter(function (x) { return /^data-/.test(x.name); })[0];
    if (a) s += '[' + a.name + ']';
    var p = e.parentElement;
    if (p) {
      var pc = (p.getAttribute('class') || '').split(/\s+/).filter(Boolean)[0];
      s = p.tagName.toLowerCase() + (pc ? '.' + pc : '') + '>' + s;
    }
    return s;
  }
  function label(e) {
    var t = (e.innerText || e.value || '').replace(/\s+/g, ' ').trim();
    if (!t) t = e.getAttribute('aria-label') || e.getAttribute('title') || '';
    return t.slice(0, 40);
  }
  function textW(e) {
    var rg = document.createRange(); rg.selectNodeContents(e);
    var rs = Array.from(rg.getClientRects()).filter(function (r) { return r.width > 0 && !(r.width > e.getBoundingClientRect().width + 1); });
    if (!rs.length) return 0;
    return Math.max.apply(null, rs.map(function (r) { return r.right; })) - Math.min.apply(null, rs.map(function (r) { return r.left; }));
  }
  function bgAlpha(e) {
    var m = getComputedStyle(e).backgroundColor.match(/rgba?\(([^)]+)\)/);
    if (!m) return 0;
    var p = m[1].split(',').map(parseFloat);
    return p.length > 3 ? p[3] : 1;
  }
  function bgColor(e) { return getComputedStyle(e).backgroundColor; }
  function hasBgImg(e) { var s = getComputedStyle(e).backgroundImage; return s && s !== 'none'; }
  function effBg(e) {
    for (var n = e.parentElement; n; n = n.parentElement) { if (bgAlpha(n) >= 0.5) return bgColor(n); }
    return 'rgb(255, 255, 255)';
  }
  // 채움 = 배경이 불투명하고 바로 뒤 바탕색과 다름(카드 바탕과 같은 흰 단추는 채움 아님)
  function filled(e) { return (bgAlpha(e) >= 0.5 && bgColor(e) !== effBg(e)) || (hasBgImg(e) && /gradient/.test(getComputedStyle(e).backgroundImage)); }
  function classPrimary(e) { return /(^|[\s_-])(pri|primary|go|cta|accent|acc|dark|main|ok|submit)([\s_-]|$)/i.test(e.getAttribute('class') || ''); }
  function region(e) {
    if (e.closest('dialog,[role=dialog],.modal,.overlay')) return 'dialog';
    // 되돌릴 수 없는 일의 승인 카드(data-risk=irreversible, 알림 말풍선의 .nb-warn 카드)는 그 자체가 확인 단계다(R-DIALOG-2)
    if (e.closest('[data-risk=irreversible]')) return 'confirm';
    var cardC = e.closest('.nb-bubble, .bad'); if (cardC && cardC.querySelector('.nb-warn')) return 'confirm';
    if (e.closest('header')) return 'header';
    if (e.closest('aside')) return 'aside';
    if (e.closest('nav')) return 'nav';
    if (e.closest('main')) return 'main';
    return 'other';
  }
  // 줄 안 이웃: P 의 직계 자식 요소·텍스트 조각 중 단추가 아니고 단추를 품지도 않은 것의 rect
  function inkRects(node) {
    var out = [], w = document.createTreeWalker(node, NodeFilter.SHOW_TEXT, null), t;
    while ((t = w.nextNode())) {
      if (!t.textContent.trim()) continue;
      var pe = t.parentElement; if (pe && !vis(pe)) continue;
      var rg = document.createRange(); rg.selectNodeContents(t);
      Array.from(rg.getClientRects()).forEach(function (r) { if (r.width > 0 && r.height > 0) out.push(r); });
    }
    if (!out.length) { var r = node.getBoundingClientRect(); if (r.width > 0 && r.height > 0) out.push(r); }
    return out;
  }
  function neighbors(P, groupSet) {
    var out = [];
    function addRects(node) {
      if (node.nodeType === 3) {
        if (!node.textContent.trim()) return;
        var rg = document.createRange(); rg.selectNode(node);
        Array.from(rg.getClientRects()).forEach(function (r) { if (r.width > 0) out.push(r); });
      } else if (node.nodeType === 1) {
        if (!vis(node)) return;
        if (groupSet.has(node)) return;
        if (node.querySelector && node.querySelector(SEL) && Array.from(groupSet).some(function (g) { return node.contains(g); })) {
          Array.from(node.childNodes).forEach(addRects); return;
        }
        if (node.matches(SEL)) return;
        if (node.querySelector(SEL)) return;
        var r0 = node.getBoundingClientRect();
        if (r0.width > 0 && r0.height > 0 && (node.innerText || '').trim() === '' && !node.querySelector('img,svg,canvas')) return;
        inkRects(node).forEach(function (r) { out.push(r); });  // 글자 요소 상자가 아니라 실제 글자 끝(잉크)
      }
    }
    Array.from(P.childNodes).forEach(addRects);
    return out;
  }
  function styleOf(b, c) {
    var bw = [c.borderTopWidth, c.borderRightWidth, c.borderBottomWidth, c.borderLeftWidth];
    return { h: Math.round(b.getBoundingClientRect().height * 10) / 10, pad: [c.paddingTop, c.paddingRight, c.paddingBottom, c.paddingLeft].join(' '),
      bw: bw[0] === bw[1] && bw[1] === bw[2] && bw[2] === bw[3] ? bw[0] : bw.join(' '), bs: c.borderTopStyle, bc: c.borderTopColor, radius: c.borderTopLeftRadius,
      shadow: c.boxShadow, bg: c.backgroundColor, bgimg: c.backgroundImage === 'none' ? '' : c.backgroundImage.slice(0, 60), color: c.color, fs: c.fontSize, fw: c.fontWeight,
      td: c.textDecorationLine, op: c.opacity, cursor: c.cursor };
  }
  function disStyle(b) {
    if (b.tagName !== 'BUTTON' || b.disabled) return null;
    var tr = b.style.transition; b.style.transition = 'none';
    b.disabled = true; var o = styleOf(b, getComputedStyle(b)); b.disabled = false; b.style.transition = tr;
    return { bg: o.bg, bgimg: o.bgimg, bc: o.bc, bw: o.bw, color: o.color, op: o.op, shadow: o.shadow, cursor: o.cursor, td: o.td };
  }
  // 단추 묶음 바로 위 이웃(보이는 것)의 오른쪽 끝·묶음과의 세로 간격(R-BTN-3: 오른쪽 끝선 맞춤, 위 내용과 16px)
  function aboveOf(P) {
    var n = P.previousElementSibling; while (n && (!vis(n) || n.getBoundingClientRect().height < 1)) n = n.previousElementSibling;
    if (!n) return null;
    var q = n.getBoundingClientRect(), r = P.getBoundingClientRect();
    return { gap: Math.round((r.top - q.bottom) * 10) / 10, right: Math.round(q.right * 10) / 10, rightIn: Math.round((q.right - parseFloat(getComputedStyle(n).paddingRight || 0)) * 10) / 10, w: Math.round(q.width) };  // right: 이웃의 border-box 오른쪽 끝(안쪽 여백을 빼면 같은 영역 끝에 맞춘 묶음이 어긋나 보인다)
  }
  function linklike(b, c) {
    var noBg = bgAlpha(b) < 0.1 && !(hasBgImg(b)), noBorder = parseFloat(c.borderTopWidth) === 0 && parseFloat(c.borderBottomWidth) === 0 && parseFloat(c.borderLeftWidth) === 0;
    var tx = (b.innerText || '').trim();
    return noBg && noBorder && tx !== '' && (/underline/.test(c.textDecorationLine) || parseFloat(c.paddingLeft) <= 2) && b.getBoundingClientRect().height < 40 && !b.matches('.nb-x,.nb-btn,.fold-btn') && !/tab|seg|kind|radio|swrow|row/.test(b.getAttribute('class') || '');
  }
  var CARDS = ['.bad', '.ask', '.call', '.prcard', '.nextstep', '.nextflow', '.contbox', '.banner', '.q', '.dresult', '.nb-bubble', 'section.light', '.docs-pane', '.tile'];
  // 패널·페이지 큰 틀(채팅 패널 section.light, 문서 칸 .docs-pane)은 카드가 아니다: 건너뛰고 가장 가까운 카드(테두리나 그림자가 있는 작은 표면)를 쓴다
  var PANELS = ['section.light', '.docs-pane'];
  function isPanel(n) { for (var i = 0; i < PANELS.length; i++) if (n.matches(PANELS[i])) return true; return false; }
  function cardEl(b) { for (var n = b.parentElement; n; n = n.parentElement) { if (isPanel(n)) continue; for (var i = 0; i < CARDS.length; i++) if (n.matches(CARDS[i])) return n; } return null; }
  function cardOf(b) { var n = cardEl(b); if (!n) return ''; return n.tagName.toLowerCase() + '.' + (n.getAttribute('class') || '').split(/\s+/).filter(Boolean).slice(0, 3).join('.'); }
  function cardText(b) { var n = cardEl(b); return n ? (n.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 160) : ''; }
  function cardPad(b) { var n = cardEl(b); if (!n) return null; var c = getComputedStyle(n); return [parseFloat(c.paddingLeft), parseFloat(c.paddingTop), parseFloat(c.paddingRight)]; }
  function cardRect(b) { var n = cardEl(b); if (!n) return null; var r = n.getBoundingClientRect(), br = b.getBoundingClientRect(); return [Math.round(br.left - r.left), Math.round(br.top - r.top), Math.round(r.right - br.right), Math.round(r.bottom - br.bottom), Math.round(r.width), Math.round(r.height)]; }
  // 선택 컨트롤(Option·Segmented·Switch·Radio·RowButton, R-STATE-1): 버튼 규칙(R-BTN-1·3·4)이 아니라 R-STATE-1 로 본다
  var SEL_UI = ['option', 'segment', 'switch', 'radio', 'row-button'];
  function selKind(b) { var n = b.closest('[data-ui]'); var d = n ? n.getAttribute('data-ui') : ''; return d === 'segmented' ? 'segment' : (SEL_UI.indexOf(d) >= 0 ? d : ''); }
  function selState(b) { var a = ['aria-pressed', 'aria-selected', 'aria-checked']; for (var i = 0; i < a.length; i++) { var v = b.getAttribute(a[i]); if (v === 'true' || v === 'false') return v; } return ''; }
  function selLook(b) {
    var c = getComputedStyle(b), i = b.querySelector('.ui-radio-dot, .ui-switch-track'), ic = i ? getComputedStyle(i) : null;
    return { bg: c.backgroundColor, color: c.color, bc: parseFloat(c.borderTopWidth) > 0 ? c.borderTopColor : '', fw: c.fontWeight, inner: ic ? ic.backgroundColor + ' ' + ic.backgroundImage.slice(0, 40) + ' ' + ic.borderTopColor : '' };
  }
  var all = Array.from(document.querySelectorAll(SEL)).filter(vis);
  // 안에 다른 단추를 품은 [role=button] 은 겹침 방지
  all = all.filter(function (e) { return !all.some(function (o) { return o !== e && e.contains(o); }); });
  var byP = new Map();
  all.forEach(function (b) { var P = rowParent(b); if (!byP.has(P)) byP.set(P, []); byP.get(P).push(b); });
  var rows = [], groups = [];
  byP.forEach(function (btns, P) {
    // 줄(수직으로 겹치는 단추 묶음)로 쪼갠다
    btns.sort(function (a, b) { var ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect(); return ra.top - rb.top || ra.left - rb.left; });
    var lines = [];
    btns.forEach(function (b) {
      var r = b.getBoundingClientRect(), L = lines[lines.length - 1];
      if (L) { var lr = L.rect; var ov = Math.min(lr.bottom, r.bottom) - Math.max(lr.top, r.top); if (ov > Math.min(lr.bottom - lr.top, r.height) * 0.5) { L.b.push(b); L.rect = { top: Math.min(lr.top, r.top), bottom: Math.max(lr.bottom, r.bottom) }; return; } }
      lines.push({ b: [b], rect: { top: r.top, bottom: r.bottom } });
    });
    var pr = P.getBoundingClientRect(), cs = getComputedStyle(P), c = content(P);
    var stack = lines.length >= 2 && lines.every(function (L) { return L.b.length === 1; }) &&
      (function () { var ls = lines.map(function (L) { return L.b[0].getBoundingClientRect().left; }); return Math.max.apply(null, ls) - Math.min.apply(null, ls) <= 2; })();
    lines.forEach(function (L) {
      var g = L.b.sort(function (a, b) { return a.getBoundingClientRect().left - b.getBoundingClientRect().left; });
      var rs = g.map(function (b) { return b.getBoundingClientRect(); });
      var gl = rs[0].left, gr = rs[rs.length - 1].right, lg = gl - c.l, rg = c.r - gr;
      var gaps = []; for (var i = 1; i < rs.length; i++) gaps.push(rs[i].left - rs[i - 1].right);
      var maxGap = gaps.length ? Math.max.apply(null, gaps) : 0;
      var medGap = gaps.length ? gaps.slice().sort(function (a, b) { return a - b; })[Math.floor(gaps.length / 2)] : null;
      var tol = 2;
      var set = new Set(g);
      var nb = neighbors(P, set).filter(function (r) { return Math.min(r.bottom, L.rect.bottom) - Math.max(r.top, L.rect.top) > 2; });
      var nbBefore = nb.filter(function (r) { return r.right <= gl + 1; });
      var nbAfter = nb.filter(function (r) { return r.left >= gr - 1; });
      var allNb = neighbors(P, set);
      var nbAbove = allNb.filter(function (r) { return r.bottom <= L.rect.top + 2; });
      var nbBelow = allNb.filter(function (r) { return r.top >= L.rect.bottom - 2; });
      var textGap = nbBefore.length ? gl - Math.max.apply(null, nbBefore.map(function (r) { return r.right; })) : null;
      var textGapAfter = nbAfter.length ? Math.min.apply(null, nbAfter.map(function (r) { return r.left; })) - gr : null;
      // 정렬
      var align;
      if (g.length >= 2 && lg <= c.padL * 0 + tol && rg <= tol && maxGap > 40) align = 'spread';
      else if (rs.length === 1 && rs[0].width >= c.w * 0.95) align = 'fill';
      else if (g.length >= 2 && lg <= tol && rg <= tol) align = 'fill-group';
      else if (rg <= tol) align = 'right';
      else if (lg <= tol) align = 'left';
      else if (Math.abs(lg - rg) <= 4) align = 'center';
      else align = lg < rg ? 'left~' : 'right~';
      var pat;
      if (nbBefore.length && rg <= tol && g.length >= 1 && gl - c.l > 24) pat = 'row-end';
      else if (nbBefore.length && textGap <= 16 && textGap >= -2) pat = 'inline-after-text';
      else if (nbBefore.length) pat = 'after-text-far';
      else if (nbAfter.length && !nbBefore.length) pat = (g.length > 1 ? 'before-text-group' : 'before-text');
      else if (nbAbove.length && !nbBefore.length && !nbAfter.length) {
        pat = 'next-line';
      } else if (stack) pat = 'stack';
      else pat = (align === 'right' ? 'row-end' : align === 'center' ? 'center' : align === 'spread' ? 'spread' : align === 'fill' ? 'full-width' : align === 'fill-group' ? 'segmented-fill' : align.indexOf('left') === 0 ? 'left-group' : 'right-group~');
      if (stack && pat !== 'next-line') pat = 'stack';
      // 주요 버튼
      var f = g.map(filled), cp = g.map(classPrimary);
      var prim = 'n/a', primIdx = [];
      if (g.length >= 2) {
        var nf = f.filter(Boolean).length;
        if (nf > 0 && nf < g.length) primIdx = f.map(function (x, i) { return x ? i : -1; }).filter(function (i) { return i >= 0; });
        else {
          var ncp = cp.filter(Boolean).length;
          if (ncp > 0 && ncp < g.length) primIdx = cp.map(function (x, i) { return x ? i : -1; }).filter(function (i) { return i >= 0; });
        }
        if (!primIdx.length) prim = 'none';
        else if (primIdx.length > 1) prim = 'multi';
        else prim = primIdx[0] === 0 ? 'left' : primIdx[0] === g.length - 1 ? 'right' : 'middle';
      }
      var grpId = groups.length;
      groups.push(1);
      g.forEach(function (b, i) {
        var r = rs[i], tw = textW(b), lab = label(b);
        var cs2 = getComputedStyle(b);
        var padH = parseFloat(cs2.paddingLeft) + parseFloat(cs2.paddingRight);
        var card = r.height >= 56 && /\n/.test(b.innerText || '');
        var iconOnly = (lab.replace(/[\s×✕✖xX+\-–·…⋯⋮↻⟳▾▸▴←→↑↓⤢]/g, '') === '' || !(b.innerText || '').trim()) && r.width <= 56;
        var stretched = r.width >= c.w * 0.95 && c.w > 80 && (tw + padH) < r.width * 0.75;
        // 폭이 같은 줄 안에서 내용보다 훨씬 넓은 경우(flex:1 로 자란 단추)도 잡는다
        var grown = !stretched && tw > 0 && r.width > tw + padH + 48 && (g.length > 1 || r.width >= c.w * 0.5) && cs2.flexGrow !== '0' && /flex/.test(cs.display) || (!stretched && tw > 0 && r.width > tw + padH + 48 && cs2.display !== 'inline' && /grid/.test(cs.display));
        // v5 R14 · v3 종류 표: 글자 버튼 · 고르기 칸 단추는 부품 종류표(kinds.json)의 text · combo 종류로 가른다(rules.py `_kind`)
        // 글자 버튼은 상자가 없을 때만(noBox) 상자 버튼 규칙에서 뺀다
        rows.push({
          kpath: __bhPath(b, 5), noBox: bgAlpha(b) < 0.1 && parseFloat(cs2.borderTopWidth) === 0,
          text: lab, sel: short(b), cls: b.getAttribute('class') || '', region: region(b),
          rect: [Math.round(r.left), Math.round(r.top + window.scrollY), Math.round(r.width), Math.round(r.height)],
          row: short(P), rowDisplay: cs.display, rowDir: cs.flexDirection, rowJustify: cs.justifyContent, rowGap: cs.columnGap,
          rowRect: [Math.round(pr.left), Math.round(pr.top + window.scrollY), Math.round(pr.width), Math.round(pr.height)],
          padL: Math.round(c.padL), padR: Math.round(c.padR),
          group: grpId, groupSize: g.length, groupIdx: i, gap: g.length > 1 ? Math.round((medGap || 0) * 10) / 10 : null,
          lg: Math.round(lg), rg: Math.round(rg), align: align, pattern: pat,
          textGap: textGap === null ? null : Math.round(textGap), textGapAfter: textGapAfter === null ? null : Math.round(textGapAfter),
          primary: prim, isPrimary: primIdx.indexOf(i) >= 0, filled: f[i], classPrimary: cp[i], bg: bgColor(b),
          iconOnly: iconOnly, card: card, stretched: stretched, grown: !!grown, textW: Math.round(tw), padH: Math.round(padH),
          disabled: !!b.disabled || b.getAttribute('aria-disabled') === 'true' || b.classList.contains('disabled'),
          st: styleOf(b, cs2), stDis: disStyle(b), linklike: linklike(b, cs2), tag: b.tagName.toLowerCase(),
          label: (b.getAttribute('aria-label') || '') + '', title: (b.getAttribute('title') || '') + '', inner: (b.innerText || '').trim().slice(0, 12),
          svgD: (function () { var sv = b.querySelector('svg'); if (!sv) return ''; return Array.from(sv.querySelectorAll('path')).map(function (x) { return x.getAttribute('d'); }).join('|').slice(0, 200) + '#' + sv.querySelectorAll('circle').length; })(),
          groupUi: P.getAttribute('data-ui') || '', above: aboveOf(P), inToolbar: !!b.closest('[data-ui=toolbar]'),
          selUi: selKind(b), selected: selState(b), selLook: selLook(b), dataUi: b.getAttribute('data-ui') || '', variant: b.getAttribute('data-variant') || '', dsize: b.getAttribute('data-size') || '', iconAttr: b.getAttribute('data-icon') || (b.querySelector('[data-icon]') ? b.querySelector('[data-icon]').getAttribute('data-icon') : ''),
          peerLinks: Array.prototype.filter.call(P.children, function (x) { var q = x.getBoundingClientRect(); return x.tagName === 'A' && x.getAttribute('href') && vis(x) && !set.has(x) && Math.min(q.bottom, L.rect.bottom) - Math.max(q.top, L.rect.top) > 2; }).map(function (x) { return (x.innerText || '').trim().slice(0, 20); }),
          cardSel: cardOf(b), cardText: cardText(b), cardPad: cardPad(b), cardRect: cardRect(b)
        });
      });
    });
  });
  return { rows: rows, scrollW: document.documentElement.scrollWidth, mode: document.documentElement.getAttribute('data-mode') || '', theme: document.documentElement.getAttribute('data-theme') || '' };
}
// 한 화면의 레이아웃을 재서 JSON 으로 돌려준다(measure_layout.py 가 evaluate 로 부른다). 판정(통과·위반)은 하지 않고 값만 낸다.
// 임계값은 여기 맨 위 T 에 모아 두었다. 바꾸면 결과 수가 달라진다.
function layout() {
  var T = {
    EPS: 1,            // 가로 넘침 판정 여유(px)
    OVERLAP_MIN: 4,    // 겹친 넓이가 이 값(px²) 이상이어야 겹침
    STRETCH_FRAC: 0.8, // 단추·칩 너비가 본문 너비의 이 비율 이상이면서
    STRETCH_TEXT: 0.5, // 글 너비가 자기 너비의 이 비율 미만이면 "늘어남"
    CARD_MIN_W: 120, CARD_MIN_H: 30,
    BLANK_PX: 40       // 카드 아래쪽 빈 공간 후보 기준(px)
  };
  var W = window.innerWidth, H = window.innerHeight;
  var num = function (v) { return Math.round(v * 10) / 10; };
  function cs(e) { return getComputedStyle(e); }
  function visible(e) {
    var r = e.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return false;
    var c = cs(e);
    if (c.visibility === 'hidden' || c.display === 'none' || parseFloat(c.opacity) === 0) return false;
    for (var p = e; p && p !== document.body; p = p.parentElement) { if (p.hidden) return false; if (p.tagName === 'DETAILS' && !p.open && e !== p && !(e.tagName === 'SUMMARY' && e.parentElement === p)) { var sm = false; for (var q = e; q && q !== p; q = q.parentElement) if (q.tagName === 'SUMMARY' && q.parentElement === p) sm = true; if (!sm) return false; }  // 닫힌 details 안(요약 제외)은 안 보이는 것
      var pc = cs(p); if (pc.display === 'none' || pc.visibility === 'hidden') return false; }
    return true;
  }
  function cls(e) { return (typeof e.className === 'string' ? e.className : (e.getAttribute('class') || '')).trim().split(/\s+/).filter(Boolean); }
  function sel(e) {
    var s = e.tagName.toLowerCase();
    if (e.id) s += '#' + e.id;
    var c = cls(e).slice(0, 3); if (c.length) s += '.' + c.join('.');
    var d = Array.prototype.filter.call(e.attributes, function (a) { return /^data-/.test(a.name) && a.name !== 'data-theme'; })[0];
    if (d) s += '[' + d.name + (d.value ? '=' + d.value.slice(0, 16) : '') + ']';
    var p = e.parentElement;
    if (p && p !== document.body) { var pc = cls(p).slice(0, 2); s = p.tagName.toLowerCase() + (pc.length ? '.' + pc.join('.') : '') + ' > ' + s; }
    return s;
  }
  function txt(e) { return (e.innerText || e.textContent || e.getAttribute('aria-label') || e.getAttribute('title') || '').replace(/\s+/g, ' ').trim().slice(0, 36); }
  function R(r) { return [num(r.left), num(r.top + scrollY), num(r.width), num(r.height)]; }
  // 요소가 실제로 보이는 영역: 조상 가운데 overflow 가 visible 이 아닌 것의 상자로 자른다.
  // skipV 를 주면 그 조상 하나의 세로 자르기만 뺀다(같은 세로 스크롤 칸 안의 두 요소를 스크롤 위치와 상관없는 좌표로 견줄 때)
  function clipRect(e, skipV) {
    var r = e.getBoundingClientRect(), l = r.left, t = r.top, rr = r.right, b = r.bottom;
    for (var p = e.parentElement; p && p !== document.documentElement; p = p.parentElement) {
      var c = cs(p);
      if (c.position === 'fixed') break;
      if (/(hidden|clip|auto|scroll)/.test(c.overflowX + ' ' + c.overflowY)) {
        var pr = p.getBoundingClientRect();
        if (/(hidden|clip|auto|scroll)/.test(c.overflowX)) { l = Math.max(l, pr.left); rr = Math.min(rr, pr.right); }
        if (p !== skipV && /(hidden|clip|auto|scroll)/.test(c.overflowY)) { t = Math.max(t, pr.top); b = Math.min(b, pr.bottom); }
      }
    }
    return { left: l, top: t, right: rr, bottom: b, width: rr - l, height: b - t };
  }
  // 가장 가까운 세로 스크롤 조상(overflowY auto·scroll). 없으면 null
  function vScrollAnc(e) {
    for (var p = e.parentElement; p && p !== document.documentElement; p = p.parentElement) {
      if (/^(auto|scroll)$/.test(cs(p).overflowY)) return p;
    }
    return null;
  }
  function isFixed(e) { for (var p = e; p && p !== document.documentElement; p = p.parentElement) if (cs(p).position === 'fixed') return true; return false; }

  var out = { W: W, H: H };
  var root = document.documentElement;
  out.theme = root.getAttribute('data-theme') || ''; out.mode = root.getAttribute('data-mode') || ''; out.fx = root.getAttribute('data-fx') || '';
  out.docScrollW = root.scrollWidth; out.docClientW = root.clientWidth; out.bodyScrollW = document.body.scrollWidth;
  out.docScrollH = root.scrollHeight;
  var scope = document.querySelector('.nb-back') || document.body;  // 대화상자가 떠 있으면 그것만 재지 않고 전체를 잰다(아래 overlay 표시)
  out.dialogOpen = !!document.querySelector('.nb-back, .modal-back, .modal');

  var all = Array.prototype.slice.call(document.body.querySelectorAll('*')).filter(function (e) { return !/^(SCRIPT|STYLE|PATH|CIRCLE|RECT|LINE|G|USE|DEFS|POLYLINE|POLYGON|TITLE)$/i.test(e.tagName) && !(e.closest('svg') && e.tagName !== 'svg'); });
  var vis = all.filter(visible);

  // 1) 가로 넘침·잘림
  var of = [];
  vis.forEach(function (e) {
    if (e.matches('.sr-only, .po-skip') || e.closest('.sr-only')) return;  // 화면 읽기용 숨김 글·본문 건너뛰기 링크는 일부러 1px 로 잘라 둔다
    var c = cs(e), cw = e.clientWidth, sw = e.scrollWidth;
    if (cw > 0 && sw > cw + T.EPS) {
      var ox = c.overflowX, type;
      if (/(auto|scroll)/.test(ox)) type = 'scroller';
      else if (/(hidden|clip)/.test(ox)) type = c.textOverflow === 'ellipsis' ? 'ellipsis' : 'clipped';
      else type = 'spill';
      if (type === 'spill' && !(e.getBoundingClientRect().right > W + T.EPS)) {  // 자기 상자 밖으로 내용이 삐져나왔지만 화면 안이면 spill-in 으로만 센다
        type = 'spill-in';
      }
      of.push({ type: type, sel: sel(e), text: txt(e), clientW: cw, scrollW: sw, over: sw - cw, rect: R(e.getBoundingClientRect()) });
    }
    if (cw > 0 && e.scrollHeight > e.clientHeight + T.EPS && /(hidden|clip)/.test(c.overflowY) && e.clientHeight > 0 && c.display !== 'inline') {
      of.push({ type: 'clipped-y', sel: sel(e), text: txt(e), clientW: e.clientHeight, scrollW: e.scrollHeight, over: e.scrollHeight - e.clientHeight, rect: R(e.getBoundingClientRect()) });
    }
  });
  out.overflow = of;
  // 화면 밖으로 나간 요소(가로)
  var off = [];
  vis.forEach(function (e) {
    if (isFixed(e) && !e.closest('.nb-dialog, .modal')) return;
    var r = clipRect(e);
    if (r.width < 1) return;
    var raw = e.getBoundingClientRect();
    if (raw.right > W + T.EPS || raw.left < -T.EPS) {
      var ownScroller = false;
      for (var p = e.parentElement; p; p = p.parentElement) { var pc = cs(p); if (/(auto|scroll)/.test(pc.overflowX) && p.getBoundingClientRect().right <= W + T.EPS) { ownScroller = true; break; } }
      if (!ownScroller) off.push({ sel: sel(e), text: txt(e), left: num(raw.left), right: num(raw.right), over: num(Math.max(raw.right - W, -raw.left)) });
    }
  });
  out.offscreen = off;
  // 안 보이는 스크롤러 목록(가로)
  out.hScrollers = of.filter(function (x) { return x.type === 'scroller'; }).length;

  // 2) 본문 상자
  var main = document.querySelector('main.main'), mr = main && main.getBoundingClientRect();
  var page = main && (main.querySelector('.page') || (function () { var d = Array.prototype.filter.call(main.querySelectorAll(':scope > div:not([data-conn])'), visible)[0]; if (!d) return null; var st = d.matches('.state') ? d : d.querySelector(':scope > .state'); return st || d.firstElementChild; })());
  if (page && !page.matches('.state') && page.closest('.state')) page = page.closest('.state');  // 상태 상자 안 글머리·아이콘(.glyph)이 아니라 상자 자체가 본문이다
  var introBox = document.querySelector('.intro-box');
  var pg = page || introBox;
  out.main = mr ? { left: num(mr.left), width: num(mr.width), right: num(W - mr.right), clientW: main.clientWidth, scrollW: main.scrollWidth } : null;
  var rail = document.querySelector('.prail'), side = document.querySelector('aside.side, .side');
  out.rail = rail && visible(rail) ? num(rail.getBoundingClientRect().width) : 0;
  out.side = side && visible(side) ? num(side.getBoundingClientRect().width) : 0;
  out.sideRect = side && visible(side) ? { left: num(side.getBoundingClientRect().left), right: num(side.getBoundingClientRect().right) } : null;  // 세션형 화면: 목록 + 본문의 합 폭(R-LAYOUT-5)
  if (pg && visible(pg)) {
    var pr = pg.getBoundingClientRect(), pc = cs(pg);
    out.page = { sel: sel(pg), left: num(pr.left), width: num(pr.width), marginL: num(pr.left), marginR: num(W - pr.right), inMainL: mr ? num(pr.left - mr.left) : null, inMainR: mr ? num(mr.right - pr.right) : null, maxWidth: pc.maxWidth, padL: pc.paddingLeft, padR: pc.paddingRight, isState: pg.matches('.state, .intro-box') };
  } else out.page = null;
  var h1 = main && main.querySelector('h1');
  out.h1 = h1 && visible(h1) ? { left: num(h1.getBoundingClientRect().left), text: txt(h1) } : null;
  // 화면에 실제로 깔린 가장 넓은 본문 가로줄(카드·표 등): 오른쪽 끝이 어디까지 가는지
  var rightmost = 0, leftmost = 1e9;
  if (main) Array.prototype.forEach.call(main.querySelectorAll('*'), function (e) { if (!visible(e)) return; var r = e.getBoundingClientRect(); if (r.width > 20 && r.height > 8) { rightmost = Math.max(rightmost, r.right); leftmost = Math.min(leftmost, r.left); } });
  out.contentSpan = { left: num(leftmost === 1e9 ? 0 : leftmost), right: num(rightmost) };

  // 3) 늘어난 단추·칩
  var mainW = main ? main.clientWidth : W;
  var str = [];
  var BTN = 'button, a.pill, a.btn, .pill, .btn, .tag, .tagx, .chip, [class*="chip"], .kind, a.linkbtn, input[type=submit], summary';
  Array.prototype.forEach.call(document.body.querySelectorAll(BTN), function (e) {
    if (!visible(e) || e.closest('svg')) return;
    var r = e.getBoundingClientRect();
    if (r.width < mainW * T.STRETCH_FRAC) return;
    var rg = document.createRange(); rg.selectNodeContents(e);
    var tw = 0; Array.prototype.forEach.call(rg.getClientRects(), function (q) { tw = Math.max(tw, q.width); });
    var sp = cs(e.parentElement);
    str.push({ sel: sel(e), text: txt(e), width: num(r.width), mainW: mainW, frac: num(r.width / mainW), textW: num(tw), textFrac: num(tw / r.width), parentDisplay: sp.display, narrowText: tw < r.width * T.STRETCH_TEXT });
  });
  out.stretched = str;

  // 4) 겹침: 서로 다른 상호작용 요소의 보이는 영역이 겹침
  var INT = 'button, a[href], input:not([type=hidden]), select, textarea, summary, [role=button], [tabindex]:not([tabindex="-1"])';
  var DLG = '[role=dialog], [aria-modal=true], dialog[open], .nb-dialog, .modal';
  var els = Array.prototype.filter.call(document.body.querySelectorAll(INT), function (e) { return visible(e) && !e.closest('svg'); }).map(function (e) {
    var va = vScrollAnc(e), r = clipRect(e), raw = e.getBoundingClientRect(), vr = va ? va.getBoundingClientRect() : null;
    return {
      e: e, va: va, r: r, rn: va ? clipRect(e, va) : r,
      below: !!(vr && (raw.top < vr.top - 0.5 || raw.bottom > vr.bottom + 0.5))
    };
  }).filter(function (o) { return (o.r.width >= 4 && o.r.height >= 4) || (o.rn.width >= 4 && o.rn.height >= 4); });
  var ov = [];
  for (var i = 0; i < els.length; i++) for (var j = i + 1; j < els.length; j++) {
    var a = els[i], b = els[j];
    if (a.e.contains(b.e) || b.e.contains(a.e)) continue;
    if (!!a.e.closest(DLG) !== !!b.e.closest(DLG)) continue;  // 대화상자 안과 그 뒤 화면 요소는 겹쳐 보여도 뒤 화면이 inert 로 가려지는 것이 설계라 세지 않는다(대화상자 안끼리는 센다)
    if (a.e.matches('.of-view') || b.e.matches('.of-view')) continue;  // 사무실 장면 전체를 덮는 입력 판(.of-view)은 메모·말풍선이 그 위에 뜨는 것이 설계라 뺀다(측정 못 한 것이 아니라 제외한 것)
    // 같은 세로 스크롤 칸 안(둘 다 없음 포함)이면 그 칸의 세로 자르기를 뺀 상자로, 아니면 지금처럼 자른 상자로 견준다
    var sameVa = a.va === b.va, ar = sameVa ? a.rn : a.r, br = sameVa ? b.rn : b.r;
    var w = Math.min(ar.right, br.right) - Math.max(ar.left, br.left), hh = Math.min(ar.bottom, br.bottom) - Math.max(ar.top, br.top);
    if (w > 0 && hh > 0 && w * hh >= T.OVERLAP_MIN) ov.push({ a: sel(a.e), aText: txt(a.e), b: sel(b.e), bText: txt(b.e), area: num(w * hh), w: num(w), h: num(hh), below: !!(a.below || b.below) });
  }
  out.overlaps = ov;
  out.interactiveCount = els.length;
  out.interactiveBelow = els.filter(function (o) { return o.below && o.rn.height >= 4; }).length;  // 스크롤 칸 아래쪽에서 겹침 후보에 든 수(측정이 아래쪽까지 닿는지 보는 근거)

  // 5) 왼쪽 기준선(카드 안 콘텐츠 x 시작점)
  var CARD = '.light, .q, .call, .bad, .ask, .banner, .po-panel, .po-dc, .tile2, .kind, .nextstep, .contbox, .docs-pane, .tiles2 > *, .ann, .strip, .state, .startchecks, .nextflow, .intro-box, .po-memo, .focus-card';
  var INLINE_UI = '[data-ui=button], [data-ui=icon-button], [data-ui=chip], [data-ui=option], [data-ui=segmented], [data-ui=switch], [data-ui=radio], [data-ui=row-button], button, [role=button], [role=tab], summary, svg, .tagx, .tag, .eb, .chip, [class*=chip], .pill, .glyph, .ico, .icon, .badge, i';  // .eb = 눈썹 라벨 칩, i = 아이콘 글자
  function hasSurface(e) {  // 카드는 자기 면(바탕·선·그림자)이 있어야 한다. 면이 없는 칸(안쪽 묶음·바탕 투명한 줄 묶음)은 카드가 아니라 글 묶음이다
    var c = cs(e), bg = c.backgroundColor.match(/rgba?\(([^)]+)\)/), a = bg ? (bg[1].split(/[ ,\/]+/).filter(Boolean).length > 3 ? parseFloat(bg[1].split(/[ ,\/]+/).filter(Boolean)[3]) : 1) : 0;
    if (a >= 0.02) return true;
    if (c.boxShadow !== 'none' || (c.backgroundImage && c.backgroundImage !== 'none')) return true;
    return ['Top', 'Right', 'Bottom', 'Left'].some(function (d) { return parseFloat(c['border' + d + 'Width']) > 0 && c['border' + d + 'Style'] !== 'none'; });
  }
  var cardEls = main ? Array.prototype.filter.call(main.querySelectorAll(CARD), function (e) { var r = e.getBoundingClientRect(); return visible(e) && r.width >= T.CARD_MIN_W && r.height >= T.CARD_MIN_H && hasSurface(e); }) : [];
  var rows = [];
  cardEls.forEach(function (e) {
    var r = e.getBoundingClientRect(), c = cs(e);
    var padX = r.left + parseFloat(c.borderLeftWidth) + parseFloat(c.paddingLeft);
    var rg = document.createRange(), first = null;
    var walker = document.createTreeWalker(e, NodeFilter.SHOW_TEXT, null);
    var n;
    while ((n = walker.nextNode())) {
      if (!n.nodeValue.trim()) continue;
      var pe = n.parentElement; if (!pe || !visible(pe) || pe.closest('script,style')) continue;
      // 칩·아이콘·버튼·배지 안의 글은 그 칩의 안쪽 여백만큼 밀려 시작하므로 카드 안 일반 글의 시작 x 만 잰다(정렬선은 글 블록 기준)
      var sk = pe.closest(INLINE_UI);
      if (sk && sk.matches('.eb') && sk !== e) {  // 눈썹 글(.eb)이 자기 칩 모양(안쪽 여백·바탕·선)이 없으면 일반 글이다(칸 이름 글이 정렬선이다)
        var ec = cs(sk), ebg = ec.backgroundColor.match(/rgba?\(([^)]+)\)/), eparts = ebg ? ebg[1].split(/[ ,\/]+/).filter(Boolean) : [], ea = eparts.length > 3 ? parseFloat(eparts[3]) : (ebg ? 1 : 0);
        if (parseFloat(ec.paddingLeft) === 0 && ea < 0.02 && parseFloat(ec.borderLeftWidth) === 0) sk = sk.parentElement ? sk.parentElement.closest(INLINE_UI) : null;
      }
      if (sk && sk !== e && e.contains(sk)) continue;
      if (pe.closest('.sr-only')) continue;  // 화면 읽기용 숨김 글은 1px 로 잘라 둔 것이라 정렬선이 아니다
      rg.selectNodeContents(n); var q = rg.getClientRects()[0]; if (!q || q.width < 1) continue;
      // 정렬선 = 일반 글 블록들이 시작하는 가장 왼쪽 x(오른쪽에 붙은 말풍선·들여쓴 목록 줄이 첫 줄이어도 흔들리지 않는다)
      if (!first || q.left < first.left) first = { top: q.top, left: q.left };
    }
    var nested = false; for (var p = e.parentElement; p && p !== main; p = p.parentElement) { if (p.matches && p.matches(CARD)) { nested = true; break; } }
    // 높이
    var kids = Array.prototype.filter.call(e.children, function (k) { var kc = cs(k); return visible(k) && kc.position !== 'absolute' && kc.position !== 'fixed'; });
    var innerH = e.clientHeight - parseFloat(c.paddingTop) - parseFloat(c.paddingBottom);
    var cTop = kids.length ? Math.min.apply(null, kids.map(function (k) { return k.getBoundingClientRect().top; })) : 0;
    var cBot = kids.length ? Math.max.apply(null, kids.map(function (k) { return k.getBoundingClientRect().bottom; })) : 0;
    var bottomBlank = kids.length ? (r.bottom - parseFloat(c.borderBottomWidth) - parseFloat(c.paddingBottom)) - cBot : 0;
    var par = e.parentElement, sibRow = false;
    if (par) sibRow = cardEls.some(function (o) { return o !== e && o.parentElement === par && Math.abs(o.getBoundingClientRect().top - r.top) <= 2; });
    rows.push({ sel: sel(e), text: txt(e), x: num(r.left), w: num(r.width), h: num(r.height), padX: num(padX), textX: first ? num(first.left) : null, nested: nested,
      sibRow: sibRow, innerH: num(innerH), contentH: num(cBot - cTop), ratio: innerH > 0 ? num((cBot - cTop) / innerH) : null, bottomBlank: num(bottomBlank), kids: kids.length,
      parentDisplay: par ? cs(par).display : '', alignSelf: c.alignSelf });
  });
  out.cards = rows;
  function distinct(list, tol) {
    var v = list.filter(function (x) { return x != null; }).sort(function (a, b) { return a - b; }), g = [];
    v.forEach(function (x) { if (!g.length || x - g[g.length - 1][0] > tol) g.push([x, 1]); else g[g.length - 1][1]++; });
    return g.map(function (q) { return q[0] + '×' + q[1]; });
  }
  var top = rows.filter(function (x) { return !x.nested; });
  out.baselines = {
    outerX: distinct(top.map(function (x) { return x.x; }), 1),
    padX: distinct(rows.map(function (x) { return x.padX; }), 1),
    textX: distinct(rows.map(function (x) { return x.textX; }), 1),
    h1X: out.h1 ? [out.h1.left] : []
  };
  out.cardCount = rows.length;
  return out;
}
function visual() {
  // 한 화면 상태를 재서 {type, surf, chip, colr, cont, tokens, meta} 로 돌려준다. 값은 모두 getComputedStyle·getBoundingClientRect 실측.
  // "role"(글자 역할)·"family"(색 계열)·"kind" 는 아래 규칙으로 붙인 추정 분류이고, 원자료 열(tag·selector·값)은 실측이다.
  var CHIP_RE = /(^|[-_])(tag|tagx|chip|chip2|prchip|badge|pill|state|stage|stagew|q-status|ref-chip|attach-chip)($|[-_ ])|^(tag|tagx|chip|chip2|prchip|badge)/;
  var CHIP_CLASS = /^(tag|tagx|chip|chip2|prchip|po-tag|badge|prail-badge|ref-chip|attach-chip|q-status)$/;
  var cv = document.createElement('canvas'); cv.width = cv.height = 1;
  var cx = cv.getContext('2d', { willReadFrequently: true });
  var ccache = {};
  function parse(c) {
    if (!c) return null;
    if (ccache[c]) return ccache[c];
    var m = c.match(/^rgba?\(([^)]+)\)$/), out;
    if (m) {
      var p = m[1].split(/[ ,\/]+/).filter(Boolean).map(parseFloat);
      out = [p[0], p[1], p[2], p.length > 3 ? p[3] : 1];
    } else {
      cx.clearRect(0, 0, 1, 1); cx.fillStyle = '#000'; cx.fillStyle = c; cx.fillRect(0, 0, 1, 1);
      var d = cx.getImageData(0, 0, 1, 1).data;
      out = [d[0], d[1], d[2], d[3] / 255];
    }
    ccache[c] = out; return out;
  }
  function hex(c) { return '#' + [0, 1, 2].map(function (i) { return ('0' + Math.round(c[i]).toString(16)).slice(-2); }).join(''); }
  function fmtc(c) { return hex(c) + (c[3] < 0.995 ? '/' + (Math.round(c[3] * 100) / 100) : ''); }
  function over(top, bot) {  // top(rgba) 를 bot(불투명 rgb) 위에
    var a = top[3];
    return [top[0] * a + bot[0] * (1 - a), top[1] * a + bot[1] * (1 - a), top[2] * a + bot[2] * (1 - a), 1];
  }
  function lum(c) {
    var v = [0, 1, 2].map(function (i) { var s = c[i] / 255; return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4); });
    return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2];
  }
  function ratio(a, b) { var l1 = lum(a), l2 = lum(b); if (l1 < l2) { var t = l1; l1 = l2; l2 = t; } return (l1 + 0.05) / (l2 + 0.05); }
  function hsl(c) {
    var r = c[0] / 255, g = c[1] / 255, b = c[2] / 255, mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2, d = mx - mn, h = 0, s = 0;
    if (d) {
      s = d / (1 - Math.abs(2 * l - 1));
      if (mx === r) h = ((g - b) / d) % 6; else if (mx === g) h = (b - r) / d + 2; else h = (r - g) / d + 4;
      h *= 60; if (h < 0) h += 360;
    }
    return [h, s, l];
  }
  function family(c) {
    var x = hsl(c), h = x[0], s = x[1], l = x[2];
    if (s < 0.2 || l < 0.04 || l > 0.985) return null;  // 무채색(회색·검정·흰색)은 뺀다
    if (h < 12 || h >= 345) return h >= 345 || h < 12 ? 'red' : '';
    if (h < 38) return 'orange'; if (h < 66) return 'yellow'; if (h < 170) return 'green'; if (h < 200) return 'cyan';
    if (h < 255) return 'blue'; if (h < 330) return 'purple'; return 'pink';
  }
  function vis(e) {
    var r = e.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return false;
    for (var n = e; n && n.nodeType === 1; n = n.parentElement) {
      var s = getComputedStyle(n);
      if (s.display === 'none' || s.visibility === 'hidden' || s.opacity === '0') return false;
    }
    var d = e.closest('details'); if (d && !d.open && !e.closest('summary')) return false;
    if (e.closest('.sr-only')) return false;  // 보이지 않게 숨긴 요소(화면 읽기용)는 글자·경계 대비를 재지 않는다
    return true;
  }
  function hiddenValSrc(e) {  // v5 R14: 고르기 칸이 값의 원천으로 숨긴 native select(aria-hidden + 1px clip)는 재지 않는다
    var r = e.getBoundingClientRect();
    return (r.width <= 2 || r.height <= 2) && !!e.closest('[aria-hidden="true"]');
  }
  function sel(e) {
    var s = e.tagName.toLowerCase();
    var cl = (typeof e.className === 'string' ? e.className : (e.className && e.className.baseVal) || '').split(/\s+/).filter(function (c) { return c && !/^(on|open|is-|active|hidden|sel)$/.test(c) && c.length < 28; }).slice(0, 3);
    return s + (cl.length ? '.' + cl.join('.') : '');
  }
  function isChip(e) {
    if (e.getAttribute && e.getAttribute('data-ui') === 'badge') return false;  // 상태 기호·개수 배지는 칩이 아니라 R-BADGE-1 로 본다
    if (e.getAttribute && e.getAttribute('role') === 'status' && e.tagName === 'P') return false;  // 상태 안내 글 줄(role=status 문단)은 칩이 아니라 글이다
    if (e.getAttribute && e.getAttribute('data-ui') === 'chip') return true;
    if (e.getAttribute && /^(option|segment|switch|radio|row-button)$/.test(e.getAttribute('data-ui') || '')) return false;  // 선택 컨트롤은 칩이 아니라 R-STATE-1 로 본다(옛 class 이름이 chip 이어도)
    var cl = (typeof e.className === 'string' ? e.className : '').split(/\s+/);
    return cl.some(function (c) { return CHIP_CLASS.test(c); });
  }
  function chipOf(e) { for (var n = e, k = 0; n && n !== document.body && k < 3; n = n.parentElement, k++) if (isChip(n)) return n; return null; }
  function isBtn(e) {
    var t = e.tagName;
    return t === 'BUTTON' || e.getAttribute('role') === 'button' || (t === 'INPUT' && /button|submit/.test(e.type)) || (t === 'A' && /(^| )(btn|pill)/.test(e.className || ''));
  }
  function ownText(e) {
    var t = '';
    for (var n = e.firstChild; n; n = n.nextSibling) if (n.nodeType === 3) t += n.nodeValue;
    return t.replace(/\s+/g, ' ').trim();
  }
  function bgOf(e) { var s = getComputedStyle(e); return parse(s.backgroundColor); }
  function hasImg(s) { return s.backgroundImage && s.backgroundImage !== 'none'; }
  var BASE = [255, 255, 255, 1];
  function backdrop(e, includeSelf) {  // 위로 올라가며 배경을 겹쳐 실제 뒤 배경색을 만든다
    var chain = [], uncertain = [], opac = 1;
    for (var n = includeSelf ? e : e.parentElement; n && n.nodeType === 1; n = n.parentElement) {
      var s = getComputedStyle(n), b = parse(s.backgroundColor);
      if (hasImg(s)) uncertain.push(/gradient/.test(s.backgroundImage) ? 'gradient' : 'image');
      if (b && b[3] > 0) chain.push(b);
      if (b && b[3] >= 0.995 && !hasImg(s)) break;
    }
    var acc = BASE;
    for (var i = chain.length - 1; i >= 0; i--) acc = over(chain[i], acc);
    for (var m = e; m && m.nodeType === 1; m = m.parentElement) { var o = parseFloat(getComputedStyle(m).opacity); if (o < 1) opac *= o; }
    return { c: acc, unc: uncertain, op: opac };
  }

  var cfg = {}, out = { type: [], surf: [], chip: [], colr: [], cont: [], tokens: {}, meta: {} };
  var root = document.documentElement;
  out.meta = { theme: root.getAttribute('data-theme'), mode: root.getAttribute('data-mode'), scrollW: root.scrollWidth, innerW: innerWidth, zoom: root.style.zoom || '' };
  function agg(arr, map, key, row) {
    if (map[key]) { map[key].n++; return map[key]; }
    row.n = 1; map[key] = row; arr.push(row); return row;
  }
  var mT = {}, mS = {}, mC = {}, mR = {}, mK = {};
  var rootCs = getComputedStyle(root), textTone = { text: fmtc(parse(rootCs.getPropertyValue('--c-text').trim()) || [0, 0, 0, 0]), muted: fmtc(parse(rootCs.getPropertyValue('--c-text-muted').trim()) || [0, 0, 0, 0]) };
  var all = Array.prototype.slice.call(document.body.querySelectorAll('*')).filter(function (e) { return !/^(SCRIPT|STYLE|SVG|PATH|G|DEFS|LINE|CIRCLE|RECT|POLYLINE|POLYGON|USE|TEMPLATE|NOSCRIPT|BR|OPTION)$/i.test(e.tagName); });
  var visSet = new Map();
  all.forEach(function (e) { visSet.set(e, vis(e)); });

  // ---- 글자 위계 / 대비 / 색 사용(글자)
  all.forEach(function (e) {
    if (!visSet.get(e) || hiddenValSrc(e)) return;
    var tag = e.tagName.toLowerCase(), isField = /^(input|textarea|select)$/.test(tag);
    var txt = ownText(e);
    if (isField && !/^(checkbox|radio|hidden|file|range|color)$/.test(e.type || '')) {
      if (tag === 'select') { var o = e.options && e.options[e.selectedIndex]; txt = o ? o.text.trim() : ''; } else txt = (e.value || e.placeholder || '').trim();
    }
    var r = e.getBoundingClientRect();
    if (!txt || r.width < 2 || r.height < 2) return;
    var s = getComputedStyle(e), fs = parseFloat(s.fontSize), fw = s.fontWeight, ff = s.fontFamily.split(',')[0].replace(/["']/g, '').trim();
    var lh = s.lineHeight === 'normal' ? 'normal' : (Math.round(parseFloat(s.lineHeight) * 100) / 100) + 'px', ls = s.letterSpacing === 'normal' ? '0' : s.letterSpacing;
    var cls = typeof e.className === 'string' ? e.className : '';
    var chip = chipOf(e), mono = /mono|consolas|menlo|courier|d2coding/i.test(s.fontFamily);
    var role;
    if (tag === 'h1') role = '화면제목(h1)';
    else if (/^h[2-6]$/.test(tag)) role = '제목(' + tag + ')';
    else if (e.getAttribute('role') === 'heading') role = '제목(h' + (e.getAttribute('aria-level') || '2') + ')';  // Sauce 모양을 지키려고 span 에 제목 역할만 단 곳(R-TYPE-3)
    else if (isBtn(e) || e.closest('button,[role=button],summary')) role = '단추';
    else if (e.closest('[data-ui=badge]')) role = '배지';
    else if (chip) role = '칩·배지';
    else if (mono || /^(code|pre|kbd|samp)$/.test(tag) || e.closest('code,pre')) role = '코드';
    else if (e.closest('.topnav, header.top nav, .top, nav, .prail')) role = '내비·헤더';
    else if (tag === 'label' || tag === 'th' || tag === 'dt' || tag === 'legend' || /(^| )(eb|label|lbl|kicker|cap|field-label)( |$)/.test(cls)) role = '라벨';
    else if (isField) role = '입력';
    else if (fs <= 12.5 || /(^| )(sub|hint|muted|meta|note|desc|small|dim|lead2)( |$)/.test(cls)) role = '보조';
    else role = '본문';
    var col = parse((e instanceof SVGElement) ? s.fill : s.color), bd = backdrop(e, true);
    var cstyle = [fs + 'px', fw, lh, ff, ls].join('|');
    var selr = sel(e);
    // R-TYPE-3 글 역할: 글자색이 본문색 · 힌트색 중 무엇인지, 문장 속 일부를 굵게 한 글인지, 빈 상태 · 숫자만인 글인지
    var tone = fmtc(col) === textTone.muted ? 'muted' : fmtc(col) === textTone.text ? 'text' : 'other';
    var pe = e.parentElement, inl = parseInt(fw, 10) >= 600 && !!pe && pe.tagName !== 'BUTTON' && !!ownText(pe) && /^inline/.test(s.display);
    if (!e.closest('[data-ui=illust]')) agg(out.type, mT, selr + '#' + cstyle + '#' + tone + (inl ? '#inl' : ''), { sel: selr, role: role, fs: fs, fw: fw, lh: lh, ff: ff, ls: ls, half: fs % 1 !== 0 ? 'y' : 'n', sample: txt.slice(0, 24),
      tag: tag, tone: tone, inl: inl, empty: !!e.closest('[data-ui=empty-state],[data-ui=loading]'), num: /^[\d.,%+\-–·\s]+$/.test(txt) });
    // 색(글자)
    var eff = col.slice(); eff[3] = col[3] * bd.op;
    var fg = over(eff, bd.c);
    var fam = family(col);
    var par = e.parentElement ? sel(e.parentElement) : '';
    var disabled = !!(e.disabled || e.closest('[disabled],[aria-disabled=true]'));
    if (fam) agg(out.colr, mR, 'T|' + selr + '|' + fmtc(col), { usage: 'text', sel: selr, parent: par, color: fmtc(col), family: fam, ctx: (role === '단추' ? 'button' : chip ? 'chip' : role), disabled: disabled ? 'y' : 'n', sample: txt.slice(0, 24), bgBehind: hex(bd.c) });
    // 대비
    var large = fs >= 24 || (fs >= 18.66 && parseInt(fw, 10) >= 700);
    var cr = ratio(fg, bd.c), need = large ? 3 : 4.5;
    agg(out.cont, mK, 'T|' + selr + '|' + fmtc(col) + '|' + hex(bd.c) + '|' + bd.op, { kind: 'text', sel: selr, role: role, fg: hex(fg), bg: hex(bd.c), ratio: Math.round(cr * 100) / 100, need: need, fs: fs, fw: fw,
      pass: (col[3] === 0 ? 'x' : ((e instanceof SVGElement) ? '?' : (cr >= need ? 'y' : 'n'))), note: [(e instanceof SVGElement) ? 'SVG 글자: 뒤 도형 색을 못 읽음(측정 못 함)' : '', col[3] === 0 ? '투명 글자(겹침 기법, 측정 대상 아님)' : '', bd.unc.length ? '배경 ' + bd.unc.join('+') + ' 있음(추정)' : '', bd.op < 1 ? '투명도 ' + (Math.round(bd.op * 100) / 100) : '', disabled ? '비활성(대비 면제)' : '', col[3] < 1 ? '글자 알파 ' + col[3] : ''].filter(Boolean).join(';'), sample: txt.slice(0, 24) });
  });
  // 입력·단추의 경계 대비(UI 3:1)
  all.forEach(function (e) {
    if (!visSet.get(e) || hiddenValSrc(e)) return;
    var tag = e.tagName.toLowerCase();
    var du = e.getAttribute('data-ui') || '';
    if (du === 'field-inner') return;  // 안쪽 입력칸은 선이 없고 바깥 상자가 선을 맡는다. 고르기 칸(combo)은 보이는 버튼이 선·바탕을 가져 경계 대비를 잰다(v5 R14, R-FORM-1)
    if (!/^(input|textarea|select)$/.test(tag) && !isBtn(e) && du !== 'field-box') return;
    if (/^(checkbox|radio|hidden)$/.test(e.type || '') && tag === 'input') { /* 체크 상자는 따로 */ }
    var s = getComputedStyle(e), bd = backdrop(e, false);
    var bw = parseFloat(s.borderTopWidth) > 0 && s.borderTopStyle !== 'none' ? parse(s.borderTopColor) : null, bg = parse(s.backgroundColor);
    var edge = null, how = '';
    var cands = [];
    if (bw && bw[3] > 0) cands.push(['border', over(bw, bd.c)]);
    if (bg && bg[3] > 0) cands.push(['fill', over(bg, bd.c)]);
    if (!cands.length) { agg(out.cont, mK, 'U|' + sel(e) + '|none', { kind: 'ui', sel: sel(e), role: isBtn(e) ? '단추' : '입력', fg: '', bg: hex(bd.c), ratio: 1, need: 3, fs: '', fw: '', pass: 'n', note: '경계·바탕 없음(글자만)', sample: ownText(e).slice(0, 24) }); return; }
    var best = cands.map(function (c) { return [c[0], ratio(c[1], bd.c), c[1]]; }).sort(function (a, b) { return b[1] - a[1]; })[0];
    agg(out.cont, mK, 'U|' + sel(e) + '|' + best[0] + hex(best[2]) + hex(bd.c), { kind: 'ui', sel: sel(e), role: isBtn(e) ? '단추' : '입력', fg: hex(best[2]) + '(' + best[0] + ')', bg: hex(bd.c), ratio: Math.round(best[1] * 100) / 100, need: 3, fs: '', fw: '',
      pass: best[1] >= 3 ? 'y' : 'n', note: (e.disabled ? '비활성(면제)' : '') + (bd.unc.length ? ';배경 ' + bd.unc.join('+') : ''), sample: (ownText(e) || e.placeholder || '').slice(0, 24) });
  });
  // 자리표시자 글자 대비
  all.forEach(function (e) {
    if (!visSet.get(e) || hiddenValSrc(e) || !/^(input|textarea)$/i.test(e.tagName) || !e.placeholder || e.value) return;
    var s = getComputedStyle(e, '::placeholder'), bd = backdrop(e, true), col = parse(s.color);
    var fg = over([col[0], col[1], col[2], col[3] * (parseFloat(s.opacity) || 1)], bd.c), cr = ratio(fg, bd.c), fs = parseFloat(getComputedStyle(e).fontSize);
    agg(out.cont, mK, 'P|' + sel(e) + '|' + hex(fg) + hex(bd.c), { kind: 'placeholder', sel: sel(e), role: '입력', fg: hex(fg), bg: hex(bd.c), ratio: Math.round(cr * 100) / 100, need: 4.5, fs: fs, fw: '', pass: cr >= 4.5 ? 'y' : 'n', note: '', sample: e.placeholder.slice(0, 24) });
  });

  // ---- 표면 / 칩 / 배경·테두리 색 사용
  function sideInfo(s) {
    return ['Top', 'Right', 'Bottom', 'Left'].map(function (d) {
      var w = parseFloat(s['border' + d + 'Width']), st = s['border' + d + 'Style'], c = parse(s['border' + d + 'Color']);
      return (w > 0 && st !== 'none' && c[3] > 0) ? { w: w, st: st, c: c } : null;
    });
  }
  function borderTxt(sd) {
    var n = sd.filter(Boolean);
    if (!n.length) return 'none';
    var names = ['T', 'R', 'B', 'L'], first = n[0];
    var same = n.length === 4 && n.every(function (x) { return x.w === first.w && fmtc(x.c) === fmtc(first.c); });
    if (same) return first.w + 'px ' + first.st + ' ' + fmtc(first.c);
    return sd.map(function (x, i) { return x ? names[i] + ':' + x.w + 'px ' + fmtc(x.c) : ''; }).filter(Boolean).join(' ');
  }
  function radiusTxt(s) {
    var r = [s.borderTopLeftRadius, s.borderTopRightRadius, s.borderBottomRightRadius, s.borderBottomLeftRadius].map(function (x) { return Math.round(parseFloat(x) * 10) / 10; });
    return r.every(function (x) { return x === r[0]; }) ? r[0] + 'px' : r.join('/') + 'px';
  }
  var maxDepth = 0, deepSel = '';
  function walk(e, depth) {
    var tag = e.tagName.toLowerCase();
    if (/^(script|style|svg|td|th|tr|thead|tbody|tfoot|option|img|br|path)$/.test(tag)) { }
    var kids = Array.prototype.slice.call(e.children);
    var d = depth;
    if (visSet.get(e) !== false && e !== document.body) {
      var s = getComputedStyle(e), r = e.getBoundingClientRect();
      var ok = visSet.get(e) && r.width >= 40 && r.height >= 20 && !/^(svg|td|th|tr|thead|tbody|tfoot|option|img|br|path|input|textarea|select|button|summary)$/.test(tag) && !isBtn(e) && !isChip(e);
      var short = ownText(e) || (e.textContent || '').trim();
      var inter = tag === 'button' || tag === 'a' || e.getAttribute('role') === 'button' || !!e.closest('button,a,summary');
      var heur = false;
      if (visSet.get(e) && !isChip(e) && !inter && /^(span|i|b|em|small|div|strong|label)$/.test(tag) && short.length >= 1 && short.length <= 16 && r.height >= 14 && r.height <= 34 && r.width <= 220 && /^inline/.test(s.display) || (visSet.get(e) && !isChip(e) && !inter && /^(span|i|b|em|small|strong)$/.test(tag) && short.length >= 1 && short.length <= 16 && r.height >= 14 && r.height <= 34 && r.width <= 220)) {
        var hb = parse(s.backgroundColor), hs = sideInfo(s).filter(Boolean).length;
        if (/^\d{1,2}$/.test(short) && Math.abs(r.width - r.height) < 1) hb = null, hs = 0;  // 숫자 하나뿐인 정사각 원(흐름 단계 번호)은 칩이 아니라 번호 표시다
        heur = (hb && hb[3] >= 0.05 && parseFloat(s.borderTopLeftRadius) >= 4) || (hs >= 3 && parseFloat(s.borderTopLeftRadius) >= 4);
      }
      var asChip = visSet.get(e) && (isChip(e) || heur) && r.width >= 2 && !e.closest('[data-ui=badge]');
      if (ok) {
        var bg = parse(s.backgroundColor), bdp = backdrop(e, false), sd = sideInfo(s), nb = sd.filter(Boolean).length;
        var shadow = s.boxShadow !== 'none' ? s.boxShadow : '', img = hasImg(s) ? 'img' : '';
        var bgdiff = bg && bg[3] >= 0.02 && (Math.abs(over(bg, bdp.c)[0] - bdp.c[0]) + Math.abs(over(bg, bdp.c)[1] - bdp.c[1]) + Math.abs(over(bg, bdp.c)[2] - bdp.c[2]) >= 6);
        var isSurf = bgdiff || nb >= 3 || !!shadow || !!img;
        var isLine = !isSurf && nb >= 1 && nb <= 2;
        if (isSurf || isLine) {
          var selr = sel(e), pad = [s.paddingTop, s.paddingRight, s.paddingBottom, s.paddingLeft].map(function (x) { return Math.round(parseFloat(x) * 10) / 10; });
          var padt = pad.every(function (x) { return x === pad[0]; }) ? pad[0] + '' : pad.join(' ');
          var bgt = bg && bg[3] > 0 ? fmtc(bg) : 'none';
          if (isSurf) d = depth + 1;
          var sh = shadow ? shadow.replace(/rgba?\([^)]*\)/g, function (m) { return fmtc(parse(m)); }) : 'none';
          agg(out.surf, mS, [selr, bgt, borderTxt(sd), radiusTxt(s), sh, padt, isSurf ? 'surface' : 'line', d].join('#'), { sel: selr, kind: isSurf ? 'surface' : 'line', bg: bgt, bgEff: hex(over(bg || [0, 0, 0, 0], bdp.c)), border: borderTxt(sd), radius: radiusTxt(s), shadow: sh, padding: padt, depth: isSurf ? d : '', parent: e.parentElement ? sel(e.parentElement) : '', w: Math.round(r.width), h: Math.round(r.height), img: img });
          if (isSurf && d > maxDepth) { maxDepth = d; deepSel = selr; }
        }
      }
      if (asChip) {
        var cl = typeof e.className === 'string' ? e.className : '';
        var bg2 = parse(s.backgroundColor), sd2 = sideInfo(s), pad2 = [s.paddingTop, s.paddingRight, s.paddingBottom, s.paddingLeft].map(function (x) { return Math.round(parseFloat(x) * 10) / 10; });
        var bd2 = backdrop(e, false), txt2 = (e.textContent || '').replace(/\s+/g, ' ').trim();
        var padt2 = pad2.every(function (x) { return x === pad2[0]; }) ? pad2[0] + '' : (pad2[0] === pad2[2] && pad2[1] === pad2[3] ? pad2[0] + ' ' + pad2[1] : pad2.join(' '));
        var lh2 = s.lineHeight === 'normal' ? 'normal' : Math.round(parseFloat(s.lineHeight) * 10) / 10;
        var selr2 = sel(e);
        var how = isChip(e) ? 'class' : 'heuristic'; var key = [how, selr2, tag, Math.round(r.height), padt2, radiusTxt(s), s.fontSize, s.fontWeight, s.color, s.backgroundColor, borderTxt(sd2)].join('#');
        agg(out.chip, mC, key, { how: how, sel: selr2, tag: tag, interactive: (tag === 'button' || tag === 'a' || e.getAttribute('role') === 'button') ? 'y' : 'n', h: Math.round(r.height * 10) / 10, w: Math.round(r.width), padding: padt2, radius: radiusTxt(s), fs: parseFloat(s.fontSize), fw: s.fontWeight, lh: lh2,
          ls: s.letterSpacing === 'normal' ? '0' : s.letterSpacing, color: fmtc(parse(s.color)), bg: bg2[3] > 0 ? fmtc(bg2) : 'none', border: borderTxt(sd2), dot: !!e.querySelector('i,.dot,svg,[class*=dot]') ? 'y' : 'n', sample: txt2.slice(0, 24), parent: e.parentElement ? sel(e.parentElement) : '' });
      }
      // 배경·테두리 색 사용(색 계열)
      var bgc = parse(s.backgroundColor), ctxk = isBtn(e) ? 'button' : (isChip(e) ? 'chip' : (/^(input|textarea|select)$/.test(tag) ? 'field' : 'box'));
      if (bgc && bgc[3] >= 0.02) {
        var fb = family(bgc);
        if (fb) agg(out.colr, mR, 'B|' + sel(e) + '|' + fmtc(bgc), { usage: 'bg', sel: sel(e), parent: e.parentElement ? sel(e.parentElement) : '', color: fmtc(bgc), family: fb, ctx: ctxk, disabled: e.disabled ? 'y' : 'n', sample: (ownText(e) || (e.textContent || '').trim()).slice(0, 24), bgBehind: hex(backdrop(e, false).c) });
      }
      var sdx = sideInfo(s);
      ['T', 'R', 'B', 'L'].forEach(function (nm, i) {
        var x = sdx[i]; if (!x) return;
        var fb2 = family(x.c); if (!fb2) return;
        agg(out.colr, mR, 'L' + nm + '|' + sel(e) + '|' + fmtc(x.c) + '|' + x.w, { usage: 'border-' + nm + (x.w >= 2 ? '(' + x.w + 'px)' : ''), sel: sel(e), parent: e.parentElement ? sel(e.parentElement) : '', color: fmtc(x.c), family: fb2, ctx: ctxk, disabled: 'n', sample: (ownText(e) || (e.textContent || '').trim()).slice(0, 24), bgBehind: hex(backdrop(e, false).c) });
      });
    }
    kids.forEach(function (k) { walk(k, d); });
  }
  walk(document.body, 0);
  // 상태 기호·개수 배지(data-ui=badge): 모양을 재서 R-BADGE-1 로 판정한다
  out.badge = [];
  Array.prototype.forEach.call(document.querySelectorAll('[data-ui=badge]'), function (e) {
    if (!vis(e)) return;
    var r = e.getBoundingClientRect(), s = getComputedStyle(e);
    if (r.width < 2 || r.height < 2) return;
    var t = (e.textContent || '').replace(/\s+/g, ' ').trim(), bg = parse(s.backgroundColor);
    var pc = function (ps) { var c = getComputedStyle(e, ps).content; return c && c !== 'none' && c !== 'normal' && c !== '""' && c !== "''"; };
    // ::before/::after 가 크기를 가진 도형(content "" 이어도 width·height 가 있음)이나 안쪽 svg 그림을 그리면 글자 없는 상태 기호다
    var ps = function (p2) { var q = getComputedStyle(e, p2); return q.content !== 'none' && q.content !== 'normal' && q.display !== 'none' && parseFloat(q.width) > 0 && parseFloat(q.height) > 0; };
    var drawn = t === '' && (ps('::before') || ps('::after') || !!e.querySelector('svg'));
    out.badge.push({ sel: sel(e), text: t.slice(0, 12), drawn: drawn, kind: (t === '' && !drawn && !pc('::before') && !pc('::after')) ? 'dot' : (/^\d+\+?$/.test(t) ? 'count' : 'status'), w: Math.round(r.width * 10) / 10, h: Math.round(r.height * 10) / 10, radius: parseFloat(s.borderTopLeftRadius), fs: parseFloat(s.fontSize), fw: s.fontWeight,
      color: fmtc(parse(s.color)), bg: bg && bg[3] > 0 ? fmtc(bg) : 'none' });
  });

  // ---- 단계 표 · 컨텍스트 링 · 노랑 띠(R-STEPS-1 · R-RING-1 · R-WARN-1)
  function r1(v) { return Math.round(v * 10) / 10; }
  function colorOr(el, prop) { var b = parse(getComputedStyle(el)[prop]); return b && b[3] > 0.001 ? fmtc(b) : 'none'; }
  function txtOf(el) { return (el.textContent || '').replace(/\s+/g, ' ').trim(); }
  out.steps = [];
  Array.prototype.forEach.call(document.querySelectorAll('.po-kyul'), function (e) {
    if (!vis(e)) return;
    var r = e.getBoundingClientRect(), s = getComputedStyle(e);
    if (r.width < 2 || r.height < 2) return;
    var li = e.closest('ul.po-mine > li'), panel = e.closest('.po-panel');
    var colKey = (li ? r1(li.getBoundingClientRect().left) : '') + '|' + (panel ? sel(panel) : '');
    var cells = Array.prototype.map.call(e.children, function (c) {
      if (c.tagName.toLowerCase() !== 'span') return null;
      var cr = c.getBoundingClientRect(), head = c.querySelector('small'), body = c.querySelector('em'), badges = c.querySelectorAll('[data-ui=badge]');
      var b0 = badges.length ? badges[0].getBoundingClientRect() : null;
      return { cls: typeof c.className === 'string' ? c.className : '', w: r1(cr.width), h: r1(cr.height),
        headH: head ? r1(head.getBoundingClientRect().height) : 0, bodyH: body ? r1(body.getBoundingClientRect().height) : 0,
        bg: colorOr(c, 'backgroundColor'), badges: badges.length, bw: b0 ? r1(b0.width) : 0, bh: b0 ? r1(b0.height) : 0, run: !!c.querySelector('.sti-k-run') };
    }).filter(Boolean);
    out.steps.push({ sel: sel(e), colKey: colKey, left: r1(r.left), radius: r1(parseFloat(s.borderTopLeftRadius) || 0), borderW: r1(parseFloat(s.borderTopWidth) || 0), cells: cells, tableBg: colorOr(e, 'backgroundColor') });
  });
  // 「세션 목록」 줄(R-STEPS-1 의 아바타 열 · 셋째 줄): 아바타 열 폭, 사람 그림 크기, 셋째 줄 높이 · 넘침, 셋째 줄 PR 이 칩인지 글자인지
  out.mine = [];
  Array.prototype.forEach.call(document.querySelectorAll('ul.po-mine > li > .po-ssa'), function (a) {
    if (!vis(a)) return;
    var av = a.querySelector(':scope > .po-av'), t3 = a.querySelector('.po-rt > .t3'), s = getComputedStyle(a);
    var ar = av ? av.getBoundingClientRect() : null, tr = t3 ? t3.getBoundingClientRect() : null;
    var t3chips = t3 ? Array.prototype.filter.call(t3.querySelectorAll('*'), function (c) { var k = typeof c.className === 'string' ? c.className : ''; return /(^|\s)(prchip|chip)(\s|$)/.test(k) || c.getAttribute('data-ui') === 'chip'; }).length : 0;
    out.mine.push({ sel: sel(a), col1: (s.gridTemplateColumns || '').split(' ')[0] || '', avKind: av ? (av.classList.contains('po-av-letter') ? 'letter' : av.classList.contains('po-av-pic') ? 'pic' : 'img') : '',
      avW: ar ? r1(ar.width) : 0, avH: ar ? r1(ar.height) : 0, t3: !!t3, t3H: tr ? r1(tr.height) : 0, t3Over: t3 ? t3.scrollWidth > t3.clientWidth + 1 : false,
      t3Chips: t3chips, t3Pr: t3 ? t3.querySelectorAll('.po-prt').length : 0 });
  });
  // 세션 머리 순서 알약(R-LAYOUT-3): 알약마다 display · 여백 · 높이, 글자 가운데와 알약 가운데의 세로 차이
  out.pills = [];
  Array.prototype.forEach.call(document.querySelectorAll('.stepbar.big > li.step'), function (li) {
    if (!vis(li)) return;
    var s = getComputedStyle(li), lr = li.getBoundingClientRect(), t = li.querySelector('.snm'), tr = t ? t.getBoundingClientRect() : null;
    out.pills.push({ sel: sel(li), cls: typeof li.className === 'string' ? li.className : '', display: s.display, padding: s.padding, h: r1(lr.height),
      textOff: tr ? r1((tr.top + tr.height / 2) - (lr.top + lr.height / 2)) : 0 });
  });
  // 파이프라인 카드 상태 아이콘(R-LAYOUT-7): 아이콘 가운데와 첫 줄(번호 줄) 가운데의 세로 차이
  out.plIcon = [];
  Array.prototype.forEach.call(document.querySelectorAll('.po-pl-req'), function (c) {
    var i = c.querySelector(':scope > .po-st'), d = c.querySelector(':scope > .po-pl-rid');
    if (!vis(c) || !i || !d) return;
    var ir = i.getBoundingClientRect(), dr = d.getBoundingClientRect();
    out.plIcon.push({ sel: sel(c), slim: c.classList.contains('slim'), off: r1((ir.top + ir.height / 2) - (dr.top + dr.height / 2)) });
  });
  // 왼쪽 세션 목록(R-RING-1, 2026-11-30 L3·L4): 아바타를 감싸는 46×52 둥근 네모 고리. 줄 끝 숫자(.po-ctx)는 없어야 한다
  var sl = document.querySelector('.po-slist .nav-list');
  out.leftList = sl && vis(sl) ? {
    rows: sl.querySelectorAll('.srow').length,
    rings: sl.querySelectorAll('.po-avw svg.po-avring').length,
    ctx: sl.querySelectorAll('.po-ctx').length,
    items: Array.prototype.map.call(sl.querySelectorAll('.srow.po-si'), function (row) {
      var wrap = row.querySelector('.po-avw'), av = wrap && wrap.querySelector(':scope > .po-av'), aria = wrap ? (wrap.getAttribute('aria-label') || '') : '';
      var pm = /^기억 (\d{1,3})%$/.exec(aria);
      var svg = wrap && wrap.querySelector('svg.po-avring'), tr = svg && svg.querySelector('.po-avring-tr'), ar = svg && svg.querySelector('.po-avring-ar');
      var wr = wrap ? wrap.getBoundingClientRect() : null, ar2 = av ? av.getBoundingClientRect() : null, sr = svg ? svg.getBoundingClientRect() : null;
      return {
        aria: aria, title: wrap ? (wrap.getAttribute('title') || '') : '', role: wrap ? (wrap.getAttribute('role') || '') : '',
        cls: wrap ? (typeof wrap.className === 'string' ? wrap.className : '') : '',
        pct: pm ? pm[1] + '%' : '', ctx: !!(row.querySelector('.po-ctx')),
        wrapW: wr ? r1(wr.width) : 0, wrapH: wr ? r1(wr.height) : 0, avW: ar2 ? r1(ar2.width) : 0, avH: ar2 ? r1(ar2.height) : 0,
        svg: svg ? { w: r1(sr.width), h: r1(sr.height), rx: svg.querySelector('.po-avring-tr') ? svg.querySelector('.po-avring-tr').getAttribute('rx') : '',
          sw: tr ? r1(parseFloat(getComputedStyle(tr).strokeWidth) || 0) : 0, pathLen: ar ? ar.getAttribute('pathLength') : null,
          cap: ar ? getComputedStyle(ar).strokeLinecap : '', dash: ar ? ar.getAttribute('stroke-dasharray') : null,
          track: tr ? fmtc(parse(getComputedStyle(tr).stroke)) : '', arc: ar ? fmtc(parse(getComputedStyle(ar).stroke)) : '' } : null
      };
    })
  } : null;
  // 홈 아래 칸 카드 버튼(R-BTN-7): 카드 바닥과 버튼 바닥 사이(카드 아래 안쪽 여백만큼이어야 한다)
  out.footBtns = [];
  Array.prototype.forEach.call(document.querySelectorAll('.po-foot :is(.fixpr, .po-mini, .tile2)'), function (c) {
    if (!vis(c)) return;
    var bs = Array.prototype.filter.call(c.querySelectorAll('button, a.ui-btn, a.pill'), vis);
    if (!bs.length) return;
    var b = bs[bs.length - 1], cr = c.getBoundingClientRect(), br = b.getBoundingClientRect();
    out.footBtns.push({ sel: sel(c), btn: txtOf(b).slice(0, 20), gap: r1(cr.bottom - br.bottom), padB: r1(parseFloat(getComputedStyle(c).paddingBottom) || 0) + r1(parseFloat(getComputedStyle(c).borderBottomWidth) || 0) });
  });
  // 같은 줄 버튼의 종류(R-BTN-1): 한 부모 안 같은 줄에 상자 있는 버튼과 글자 버튼(테두리 · 바탕 없음)이 섞였는지
  out.btnRows = [];
  var rowsByKey = new Map();
  Array.prototype.forEach.call(document.querySelectorAll('.ui-btn'), function (b) {
    if (!vis(b) || !b.parentElement) return;
    var s = getComputedStyle(b), r = b.getBoundingClientRect(), bg = parse(s.backgroundColor);
    var boxed = (parseFloat(s.borderTopWidth) || 0) > 0 || (bg && bg[3] > 0);
    var arr = rowsByKey.get(b.parentElement) || []; arr.push({ top: Math.round(r.top), boxed: boxed, text: txtOf(b).slice(0, 16) }); rowsByKey.set(b.parentElement, arr);
  });
  rowsByKey.forEach(function (arr, par) {
    var lines = {};
    arr.forEach(function (x) { (lines[x.top] = lines[x.top] || []).push(x); });
    Object.keys(lines).forEach(function (k) {
      var l = lines[k];
      if (l.some(function (x) { return x.boxed; }) && l.some(function (x) { return !x.boxed; })) out.btnRows.push({ sel: sel(par), texts: l.map(function (x) { return (x.boxed ? '[상자]' : '[글자]') + x.text; }) });
    });
  });
  out.ring = [];
  Array.prototype.forEach.call(document.querySelectorAll('.po-ctx'), function (e) {
    if (!vis(e)) return;
    var r = e.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return;
    var svg = e.querySelector('svg'), numEl = e.querySelector('.po-ctx-n'), svgObj = null, num = null;
    if (!svg && numEl) return;  // 왼쪽 목록 줄의 숫자만(고리는 아바타를 감싼다 — 따로 잰다)
    if (svg) {
      var sr = svg.getBoundingClientRect(), arc = e.querySelector('.po-ctx-ar'), tr = e.querySelector('.po-ctx-tr'), as = arc ? getComputedStyle(arc) : null;
      svgObj = { w: r1(sr.width), h: r1(sr.height), gap: numEl ? r1(numEl.getBoundingClientRect().left - sr.right) : null,
        arc: arc ? fmtc(parse(as.stroke)) : '', track: tr ? fmtc(parse(getComputedStyle(tr).stroke)) : '',
        sw: as ? r1(parseFloat(as.strokeWidth) || 0) : 0, cap: as ? as.strokeLinecap : '' };
    }
    if (numEl) { var ns = getComputedStyle(numEl); num = { text: txtOf(numEl), fs: parseFloat(ns.fontSize), fw: ns.fontWeight, color: fmtc(parse(ns.color)) }; }
    out.ring.push({ sel: sel(e), cls: typeof e.className === 'string' ? e.className : '', aria: e.getAttribute('aria-label') || '', role: e.getAttribute('role') || '', text: txtOf(e), svg: svgObj, num: num });
  });
  out.ringText = [];
  var tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (var tn = tw.nextNode(); tn && out.ringText.length < 20; tn = tw.nextNode()) {
    var p = tn.parentElement;
    if (!p || !vis(p) || p.closest('.po-ctx') || p.closest('[data-ui=illust]')) continue;
    var tt = (tn.nodeValue || '').replace(/\s+/g, ' ').trim();
    if (/기억\s*\d+\s*%/.test(tt)) out.ringText.push({ sel: sel(p), text: tt });
  }
  out.warnBand = [];
  Array.prototype.forEach.call(document.querySelectorAll('.banner.mem, .folder-notice'), function (e) {
    if (!vis(e)) return;
    var r = e.getBoundingClientRect(), s = getComputedStyle(e);
    if (r.width < 2 || r.height < 2) return;
    out.warnBand.push({ sel: sel(e), kind: e.classList.contains('mem') ? 'mem' : 'folder', bg: colorOr(e, 'backgroundColor'), line: fmtc(parse(s.borderTopColor)),
      lineW: r1(parseFloat(s.borderTopWidth) || 0), color: fmtc(parse(s.color)), radius: r1(parseFloat(s.borderTopLeftRadius) || 0) });
  });
  out.warnText = [];
  Array.prototype.forEach.call(document.querySelectorAll('.note-attn:not([role="alert"]):not([data-alert]), .po-ctx.warn .po-ctx-n, [data-cell="pr"] .w'), function (e) {
    if (!vis(e)) return;
    var r = e.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return;
    out.warnText.push({ sel: sel(e), text: txtOf(e).slice(0, 20), color: fmtc(parse(getComputedStyle(e).color)) });
  });
  out.meta.maxDepth = maxDepth; out.meta.deepSel = deepSel;

  // ---- 루트 토큰(지금 테마에서 풀린 값)
  try {
    var names = {};
    Array.prototype.forEach.call(document.styleSheets, function (ss) {
      var rules; try { rules = ss.cssRules; } catch (er) { return; }
      Array.prototype.forEach.call(rules, function (ru) {
        if (ru.style && ru.selectorText && /(^|,)\s*(:root|html)/.test(ru.selectorText)) for (var i = 0; i < ru.style.length; i++) if (ru.style[i].indexOf('--') === 0) names[ru.style[i]] = 1;
      });
    });
    var rs = getComputedStyle(root);
    Object.keys(names).forEach(function (n) { var v = rs.getPropertyValue(n).trim(); out.tokens[n] = v; });
  } catch (er2) { out.meta.tokenErr = String(er2); }
  out.colr = [];
  return out;
}
function extra() {
  // 여백·색 집합·제목·폼·누름 크기·떠 있는 것·한 줄에 한 낱말 글을 잰다. 사무실 장면(그림)은 뺀다.
  var out = { spacing: [], colors: [], tokenColors: {}, headings: [], mimic: [], forms: [], boxKids: [], targets: [], pointer: [], floaters: [], oneWord: [], radii: [], shadows: [] };
  var SKIPTAG = /^(SCRIPT|STYLE|PATH|CIRCLE|RECT|LINE|G|USE|DEFS|POLYLINE|POLYGON|TITLE|TEMPLATE|NOSCRIPT|BR|OPTION|HEAD|META|LINK)$/i;
  var SCENE = '.of-view, .po-scene, canvas, svg';
  function cs(e) { return getComputedStyle(e); }
  function vis(e) {
    var r = e.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return false;
    for (var n = e; n && n.nodeType === 1; n = n.parentElement) {
      var s = cs(n);
      if (s.display === 'none' || s.visibility === 'hidden' || n.hasAttribute('hidden')) return false;
    }
    var d = e.closest('details'); if (d && !d.open && !e.closest('summary')) return false;
    return true;
  }
  function hiddenValSrc(e) {  // v5 R14: 고르기 칸이 값의 원천으로 숨긴 native select(aria-hidden + 1px clip)는 입력칸으로 재지 않는다
    var r = e.getBoundingClientRect();
    return (r.width <= 2 || r.height <= 2) && !!e.closest('[aria-hidden="true"]');
  }
  function cl(e) { return (typeof e.className === 'string' ? e.className : (e.getAttribute('class') || '')).trim().split(/\s+/).filter(Boolean); }
  function sel(e) {
    var s = e.tagName.toLowerCase();
    if (e.id) s += '#' + e.id;
    var c = cl(e).filter(function (x) { return !/^(on|open|is-.*|active|hidden|sel|selected|cur)$/.test(x) && x.length < 28; }).slice(0, 3);
    if (c.length) s += '.' + c.join('.');
    var d = e.getAttribute('data-ui'); if (d) s += '[data-ui=' + d + ']';
    return s;
  }
  function txt(e) { return (e.innerText || e.textContent || e.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim().slice(0, 30); }
  function ownText(e) { var t = ''; for (var n = e.firstChild; n; n = n.nextSibling) if (n.nodeType === 3) t += n.nodeValue; return t.replace(/\s+/g, ' ').trim(); }
  var all = Array.prototype.filter.call(document.body.querySelectorAll('*'), function (e) { return !SKIPTAG.test(e.tagName) && !e.closest('svg'); });
  var V = all.filter(vis);
  var root = document.documentElement;
  // 토큰 색 집합(--c-* 를 풀어서)
  var probe = document.createElement('i'); probe.style.cssText = 'position:fixed;left:-9px;top:-9px;width:1px;height:1px'; document.body.appendChild(probe);
  var names = {};
  Array.prototype.forEach.call(document.styleSheets, function (ss) {
    var rules; try { rules = ss.cssRules; } catch (er) { return; }
    (function walkRules(rs) {
      Array.prototype.forEach.call(rs, function (ru) {
        if (ru.cssRules && !ru.style) { walkRules(ru.cssRules); return; }
        if (ru.style && ru.selectorText && /(^|,)\s*(:root|html)/.test(ru.selectorText)) for (var i = 0; i < ru.style.length; i++) if (/^--c-/.test(ru.style[i])) names[ru.style[i]] = 1;
      });
    })(rules);
  });
  var rcs = cs(root);
  Object.keys(names).forEach(function (n) {
    if (!rcs.getPropertyValue(n).trim()) return;
    probe.style.color = ''; probe.style.color = 'var(' + n + ')';
    out.tokenColors[n] = cs(probe).color;
  });
  document.body.removeChild(probe);
  out.spaceTokens = {}; ['--s-0', '--s-1', '--s-2', '--s-3', '--s-4', '--s-5', '--s-6', '--s-8', '--s-10', '--s-12', '--s-16'].forEach(function (n) { out.spaceTokens[n] = rcs.getPropertyValue(n).trim(); });
  // 여백·색·모서리·그림자
  var sp = {}, col = {}, rad = {}, shd = {};
  function put(map, key, init) { if (map[key]) map[key].n++; else { init.n = 1; map[key] = init; } }
  V.forEach(function (e) {
    if (e.closest(SCENE)) return;
    var rr0 = e.getBoundingClientRect(); if (rr0.width <= 2 || rr0.height <= 2) return;  // 화면 읽기용으로 1px 로 접어 둔 것(건너뛰기 링크 등)
    var s = cs(e), se = sel(e), tag = e.tagName.toLowerCase();
    ['paddingTop', 'paddingRight', 'paddingBottom', 'paddingLeft', 'marginTop', 'marginBottom', 'marginLeft', 'marginRight', 'rowGap', 'columnGap'].forEach(function (p) {
      var v = s[p]; if (!v || v === 'normal' || v === '0px') return;
      var px = parseFloat(v); if (isNaN(px) || px < 0) return;
      if (/margin(Left|Right)/.test(p) && s.marginLeft === s.marginRight && px > 16 && s.display === 'block' && e.parentElement && e.getBoundingClientRect().width < e.parentElement.getBoundingClientRect().width - 1) return; // 가운데 맞춤 auto
      if (px % 1 !== 0) return;  // % 나 em 에서 나온 값은 못 가린다
      if (px % 4 !== 0) put(sp, se + '|' + p + '|' + v, { sel: se, prop: p, value: v, sample: txt(e) });
    });
    if (s.position !== 'static' && !e.matches('html,body')) {
      ['top', 'right', 'bottom', 'left'].forEach(function (p) {
        var v = s[p]; if (!v || v === 'auto') return;
        var px = parseFloat(v); if (isNaN(px) || px < 0 || px % 1 !== 0 || px % 4 === 0) return;
        if (s.position === 'sticky') return;
        var opp = { right: 'left', bottom: 'top', left: 'right', top: 'bottom' }[p];  // 반대쪽 끝이 4 배수 자리면 이쪽은 부모 크기에서 나온 계산값이라 정한 여백이 아니다(v5 R9: 숫자 원은 위·오른쪽 4px 로 걸고 left 는 계산값)
        if (opp && s[opp] !== 'auto' && parseFloat(s[opp]) % 4 === 0) return;
        put(sp, se + '|' + p + '|' + v, { sel: se, prop: p, value: v, sample: txt(e) });
      });
    }
    var ill = !!e.closest('[data-ui=illust]');  // 그림(일러스트)은 색·모양 규칙(R-TOKEN-1·R-SHAPE-1) 밖
    function addColor(c, kind) {
      if (ill || !c || /^rgba\(\d+, \d+, \d+, 0\)$/.test(c) || c === 'transparent') return;
      put(col, c + '|' + kind, { color: c, kind: kind, sel: se, sample: txt(e) });
    }
    if (ownText(e) || /^(input|textarea|select)$/.test(tag)) addColor(s.color, 'text');
    addColor(s.backgroundColor, 'bg');
    ['Top', 'Right', 'Bottom', 'Left'].forEach(function (d) { if (parseFloat(s['border' + d + 'Width']) > 0 && s['border' + d + 'Style'] !== 'none') addColor(s['border' + d + 'Color'], 'border'); });
    var br = parseFloat(s.borderTopLeftRadius);
    if (!ill && br > 0 && e.getBoundingClientRect().width >= 8) put(rad, se + '|' + br, { sel: se, radius: br, sample: txt(e), w: Math.round(e.getBoundingClientRect().width), h: Math.round(e.getBoundingClientRect().height) });
    if (!ill && s.boxShadow !== 'none') put(shd, s.boxShadow, { shadow: s.boxShadow, sel: se, sample: txt(e) });
  });
  out.spacing = Object.keys(sp).map(function (k) { return sp[k]; });
  out.colors = Object.keys(col).map(function (k) { return col[k]; });
  out.radii = Object.keys(rad).map(function (k) { return rad[k]; });
  out.shadows = Object.keys(shd).map(function (k) { return shd[k]; });
  // 제목 단계
  Array.prototype.forEach.call(document.querySelectorAll('h1,h2,h3,h4,h5,h6,[role=heading]'), function (e) {
    if (!vis(e)) return;
    var lvl = /^H[1-6]$/.test(e.tagName) ? +e.tagName[1] : +(e.getAttribute('aria-level') || 2);
    out.headings.push({ lvl: lvl, text: txt(e), sel: sel(e), inDialog: !!e.closest('[role=dialog],dialog,.modal,.nb-dialog') });
  });
  V.forEach(function (e) {
    if (e.closest(SCENE) || /^(H[1-6]|BUTTON|A|LABEL|INPUT|SELECT|TEXTAREA|TH|SUMMARY|OPTION)$/.test(e.tagName) || e.closest('button,a,summary,th,[role=heading]')) return;
    var s = cs(e), t = ownText(e);
    if (!t || t.length > 40 || s.display === 'inline' || e.children.length > 0 && !/^(P|B|DIV|SPAN|STRONG)$/.test(e.tagName)) return;
    var fs = parseFloat(s.fontSize), fw = parseInt(s.fontWeight, 10);
    if (((fs === 22 || fs === 16) && fw >= 600) && /^(b|strong|p|div|span)$/i.test(e.tagName)) out.mimic.push({ sel: sel(e), text: t.slice(0, 24), fs: fs, fw: fw });
  });
  // 폼 입력칸
  function accName(e) {
    if (e.getAttribute('aria-label')) return 'aria-label';
    var lb = e.getAttribute('aria-labelledby');
    if (lb && lb.split(/\s+/).every(function (id) { return document.getElementById(id); })) return 'aria-labelledby';
    if (e.labels && e.labels.length) return 'label';
    return '';
  }
  Array.prototype.forEach.call(document.querySelectorAll('input:not([type=hidden]), textarea, select'), function (e) {
    if (!vis(e) || e.closest(SCENE) || hiddenValSrc(e)) return;
    var s = cs(e), r = e.getBoundingClientRect(), ty = e.type || '';
    var ph = e.getAttribute('placeholder') != null && !e.value ? cs(e, '::placeholder') : null;
    var du = e.getAttribute('data-ui') || '';
    if (du === 'field-inner') return;  // 겹친 입력칸의 안쪽 칸: 바깥 상자(field-box)가 입력칸 모양을 맡는다
    out.forms.push({ ui: du, fw: parseInt(s.fontWeight, 10), sel: sel(e), tag: e.tagName.toLowerCase(), type: ty, h: Math.round(r.height * 10) / 10, w: Math.round(r.width), padL: parseFloat(s.paddingLeft), padR: parseFloat(s.paddingRight),
      radius: parseFloat(s.borderTopLeftRadius), fs: parseFloat(s.fontSize), ff: s.fontFamily.split(',')[0].replace(/["']/g, '').trim(), bw: parseFloat(s.borderTopWidth), name: accName(e), hasPlaceholder: e.getAttribute('placeholder') != null,
      required: e.required || e.getAttribute('aria-required') === 'true', invalid: e.getAttribute('aria-invalid') || '', hidden: false, inDialog: !!e.closest('[role=dialog],.nb-dialog,.modal') });
  });
  // 겹친 입력칸: 바깥 상자(data-ui=field-box)로 입력칸 규격을 잰다(안쪽 field-inner 는 위에서 건너뜀)
  Array.prototype.forEach.call(document.querySelectorAll('[data-ui=field-box]'), function (b) {
    if (!vis(b) || b.closest(SCENE) || hiddenValSrc(b)) return;
    var inn = b.querySelector('[data-ui=field-inner]') || b.querySelector('input:not([type=hidden]), textarea, select');
    var s = cs(b), r = b.getBoundingClientRect(), si = inn ? cs(inn) : s;
    out.forms.push({ ui: 'field-box', fw: parseInt(si.fontWeight, 10), sel: sel(b), tag: inn && inn.tagName.toLowerCase() === 'textarea' ? 'textarea' : 'input', type: inn ? (inn.type || '') : '', h: Math.round(r.height * 10) / 10, w: Math.round(r.width),
      padL: parseFloat(s.paddingLeft) + (inn ? parseFloat(si.paddingLeft) : 0), padR: parseFloat(s.paddingRight) + (inn ? parseFloat(si.paddingRight) : 0), radius: parseFloat(s.borderTopLeftRadius), fs: parseFloat(si.fontSize), ff: si.fontFamily.split(',')[0].replace(/["']/g, '').trim(),
      bw: parseFloat(s.borderTopWidth), name: inn ? accName(inn) : '', hasPlaceholder: !!(inn && inn.getAttribute('placeholder') != null), required: false, invalid: '', hidden: false, inDialog: !!b.closest('[role=dialog],.nb-dialog,.modal') });
  });
  // 겹친 입력칸 안 버튼: 버튼 border box 가 상자의 padding box 안에 있는지(R-LAYOUT-4)
  Array.prototype.forEach.call(document.querySelectorAll('[data-ui=field-box]'), function (b) {
    if (!vis(b) || b.closest(SCENE) || hiddenValSrc(b)) return;
    var br = b.getBoundingClientRect(), bs = cs(b);
    var bl = br.left + parseFloat(bs.borderLeftWidth), bt = br.top + parseFloat(bs.borderTopWidth);
    var bri = br.right - parseFloat(bs.borderRightWidth), bb = br.bottom - parseFloat(bs.borderBottomWidth);
    Array.prototype.forEach.call(b.querySelectorAll('button, a[href], [role=button]'), function (k) {
      if (!vis(k) || k.closest('[data-ui=field-inner]')) return;
      var kr = k.getBoundingClientRect();
      if (kr.width <= 2 || kr.height <= 2) return;
      function r1(v) { return Math.round(v * 10) / 10; }
      out.boxKids.push({ box: sel(b), kid: sel(k), text: txt(k),
        over: { top: r1(bt - kr.top), right: r1(kr.right - bri), bottom: r1(kr.bottom - bb), left: r1(bl - kr.left) } });
    });
  });
  // 닫힌 고르기 칸(data-ui=combo): 보이는 버튼을 입력칸 규격으로 잰다(헤더 32 · 화면 40, v5 R14)
  Array.prototype.forEach.call(document.querySelectorAll('[data-ui=combo]'), function (c) {
    if (!vis(c)) return;
    var btn = c.querySelector('.ptop-combo-btn') || c.querySelector('button');
    if (!btn || !vis(btn)) return;
    var s = cs(btn), r = btn.getBoundingClientRect(), bm = String(s.backgroundColor).match(/^rgba?\(([^)]+)\)$/);
    var bg = bm ? bm[1].split(/[ ,\/]+/).filter(Boolean).map(parseFloat) : [0, 0, 0, 0];
    out.forms.push({ ui: 'combo', inHeader: !!(c.closest('#app > .top') || c.closest('header')), fw: parseInt(s.fontWeight, 10), sel: sel(btn), tag: 'button', type: '', h: Math.round(r.height * 10) / 10, w: Math.round(r.width),
      padL: parseFloat(s.paddingLeft), padR: parseFloat(s.paddingRight), radius: parseFloat(s.borderTopLeftRadius), fs: parseFloat(s.fontSize), ff: s.fontFamily.split(',')[0].replace(/["']/g, '').trim(),
      bw: parseFloat(s.borderTopWidth), bgAlpha: bg.length > 3 ? bg[3] : 1, name: accName(btn), hasPlaceholder: false, required: false, invalid: '', hidden: false, inDialog: !!c.closest('[role=dialog],.nb-dialog,.modal') });
  });
  // 알림 말풍선(data-ui=bubble, Cozy 쪼갠 버튼): 높이·두 부분 겹침·구분선. Sauce 에선 규격 밖이라 재지 않는다
  out.bubbles = [];
  if (document.documentElement.getAttribute('data-theme') === 'post') Array.prototype.forEach.call(document.querySelectorAll('[data-ui=bubble]'), function (b) {
    if (!vis(b)) return;
    var m = b.querySelector('[data-ui=bubble-main]'), c = b.querySelector('[data-ui=bubble-close]'), r = b.getBoundingClientRect(), bs = cs(b);
    var mr = m ? m.getBoundingClientRect() : null, cr = c ? c.getBoundingClientRect() : null;
    var ov = mr && cr ? Math.max(0, Math.min(mr.right, cr.right) - Math.max(mr.left, cr.left)) : 0;
    var cb = c ? cs(c) : null, mb = m ? cs(m) : null;
    out.bubbles.push({ sel: sel(b), h: Math.round(r.height * 10) / 10, bw: parseFloat(bs.borderTopWidth) || 0, overlap: Math.round(ov * 10) / 10, hasClose: !!c,
      closeH: cr ? Math.round(cr.height * 10) / 10 : 0, closeTop: cr ? Math.round(cr.top) : null, closeBorder: cb ? parseFloat(cb.borderLeftWidth) || 0 : 0,
      btnLike: !!(b.querySelector('.ui-btn') || (mb && (parseFloat(mb.borderTopWidth) > 0 || mb.boxShadow !== 'none')) || (cb && (parseFloat(cb.borderTopWidth) > 0 || cb.boxShadow !== 'none'))) });
  });
  // 도구 줄(data-ui=toolbar): 줄바꿈·정렬·간격
  out.toolbars = [];
  Array.prototype.forEach.call(document.querySelectorAll('[data-ui=toolbar]'), function (b) {
    if (!vis(b)) return;
    var s = cs(b), r = b.getBoundingClientRect(), kids = Array.prototype.filter.call(b.children, vis);
    var l0 = kids.length ? Math.min.apply(null, kids.map(function (k) { return k.getBoundingClientRect().left; })) : r.left;
    var inPanel = !!b.closest('.po-ipanel'), cols = (s.gridTemplateColumns || '').trim().split(/\s+/).filter(Boolean);
    out.toolbars.push({ sel: sel(b), display: s.display, wrap: s.flexWrap, jc: s.justifyContent, rg: parseFloat(s.rowGap) || 0, cg: parseFloat(s.columnGap) || 0, dir: s.flexDirection, n: kids.length,
      inPanel: inPanel, cols: inPanel ? cols.length : 0, widths: inPanel ? kids.map(function (k) { return Math.round(k.getBoundingClientRect().width * 10) / 10; }) : [],
      heights: inPanel ? kids.map(function (k) { return Math.round(k.getBoundingClientRect().height * 10) / 10; }) : [],
      leftOff: Math.round((l0 - r.left - parseFloat(s.paddingLeft) - parseFloat(s.borderLeftWidth)) * 10) / 10, multi: kids.length > 1 && new Set(kids.map(function (k) { return Math.round(k.getBoundingClientRect().top); })).size > 1 });
  });
  // 누를 수 있는 것의 크기, 의미 없는 요소의 손 모양 커서
  var INTER = 'button, a[href], input:not([type=hidden]), select, textarea, summary, [role=button], [role=tab], [role=switch], [role=checkbox], [role=radio]';
  Array.prototype.forEach.call(document.body.querySelectorAll(INTER), function (e) {
    if (!vis(e) || e.closest(SCENE) || e.disabled) return;
    var r = e.getBoundingClientRect();
    if (e.tagName === 'INPUT' && /^(checkbox|radio)$/.test(e.type) && e.labels && e.labels.length) return;  // 라벨이 누름 영역을 넓힌다
    var inline = e.tagName === 'A' && e.parentElement && Array.prototype.some.call(e.parentElement.childNodes, function (n) { return n.nodeType === 3 && n.nodeValue.trim().length > 3; });
    if (r.width <= 2 && r.height <= 2) return;
    if (r.width < 24 || r.height < 24) out.targets.push({ sel: sel(e), text: txt(e), w: Math.round(r.width * 10) / 10, h: Math.round(r.height * 10) / 10, inline: !!inline });
  });
  V.forEach(function (e) {
    if (e.closest(SCENE) || e.closest(INTER) || e.matches(INTER) || e.tagName === 'LABEL') return;
    if (cs(e).cursor === 'pointer' && !e.closest('[onclick]') && !e.closest('label')) out.pointer.push({ sel: sel(e), text: txt(e) });
  });
  // 떠 있는 것: 말풍선·메뉴·팝오버·대화상자
  var FL = '.nb-bubble, .nb-dialog, .modal, [role=dialog], [role=menu], [role=listbox], [role=tooltip], .assist, .po-memo';
  var W = innerWidth, H = innerHeight;
  Array.prototype.forEach.call(document.querySelectorAll(FL), function (e) {
    if (!vis(e)) return;
    var r = e.getBoundingClientRect(), isDlg = e.matches('.nb-dialog, .modal, [role=dialog]'), flow = /^(static|relative)$/.test(cs(e).position);
    var covers = [];
    if (!isDlg) {
      Array.prototype.forEach.call(document.body.querySelectorAll(INTER), function (b) {
        if (e.contains(b) || !vis(b)) return;
        var q = b.getBoundingClientRect();
        var cx = q.left + q.width / 2, cy = q.top + q.height / 2;
        if (cx < 0 || cy < 0 || cx > W || cy > H) return;
        var top = document.elementFromPoint(cx, cy);
        if (top && e.contains(top)) covers.push(sel(b) + ' "' + txt(b).slice(0, 14) + '"');
      });
    }
    out.floaters.push({ sel: sel(e), text: txt(e), left: Math.round(r.left), top: Math.round(r.top), right: Math.round(r.right), bottom: Math.round(r.bottom), W: W, H: H, flow: flow, dialog: isDlg, covers: covers.slice(0, 5) });
  });
  // 한 줄에 한 낱말씩 떨어지는 글
  V.forEach(function (e) {
    if (e.closest(SCENE) || !e.childNodes.length) return;
    var t = ownText(e); if (t.length < 8 || /^(BUTTON|SELECT|TEXTAREA|INPUT|PRE|CODE)$/.test(e.tagName)) return;
    var words = t.split(' ').length; if (words < 4) return;
    var rg = document.createRange(), tops = {}, n;
    var w = document.createTreeWalker(e, NodeFilter.SHOW_TEXT, null);
    while ((n = w.nextNode())) { if (n.parentElement !== e || !n.nodeValue.trim()) continue; rg.selectNodeContents(n); Array.prototype.forEach.call(rg.getClientRects(), function (q) { tops[Math.round(q.top / 4)] = 1; }); }
    var lines = Object.keys(tops).length;
    if (lines >= 4 && words / lines <= 1.3) out.oneWord.push({ sel: sel(e), text: t.slice(0, 30), lines: lines, words: words, w: Math.round(e.getBoundingClientRect().width) });
  });
  // 테두리·그림자 표면 겹 수(조상까지 센다)
  var memo = new Map();
  function surf(e) {
    var s = cs(e), n = 0;
    if (/^(BUTTON|INPUT|SELECT|TEXTAREA|SUMMARY|TD|TH|TR|IMG|LI)$/.test(e.tagName)) return false;
    if (e.matches('a.ui-btn, a.btn, a.pill, [role=button], [data-ui=button], [data-ui=icon-button], [data-ui=chip], [data-ui=badge], [data-ui=option]')) return false;  // 링크로 만든 단추·칩은 컨트롤이지 표면이 아니다
    var sides = ['Top', 'Right', 'Bottom', 'Left'].filter(function (d) { return parseFloat(s['border' + d + 'Width']) > 0 && s['border' + d + 'Style'] !== 'none' && !/rgba\(\d+, \d+, \d+, 0\)/.test(s['border' + d + 'Color']); }).length;
    var r = e.getBoundingClientRect();
    if (r.width < 40 || r.height < 20) return false;
    return sides >= 3 || (s.boxShadow !== 'none' && r.width >= 80);
  }
  function depth(e) {
    if (!e || e === document.body || e === document.documentElement) return 0;
    if (memo.has(e)) return memo.get(e);
    var d = depth(e.parentElement) + (surf(e) ? 1 : 0);
    memo.set(e, d); return d;
  }
  var maxD = 0, maxSel = '';
  V.forEach(function (e) { if (e.closest(SCENE) || !surf(e)) return; var d = depth(e); if (d > maxD) { maxD = d; maxSel = sel(e); } });
  out.surfDepth = { max: maxD, sel: maxSel };
  out.dialogOpen = !!document.querySelector('.nb-dialog, .modal, [role=dialog]');
  return out;
}
// Tab 순회용: 지금 포커스된 요소와 고리(윤곽선·그림자)를 돌려준다
window.__uiTab = function () {
  var a = document.activeElement, o = {};
  function snap(e) { var s = getComputedStyle(e); return { os: s.outlineStyle, ow: s.outlineWidth, oc: s.outlineColor, oo: s.outlineOffset, bs: s.boxShadow, bg: s.backgroundColor, bc: s.borderTopColor, col: s.color }; }
  var p = window.__uiPrev; o.prevBlur = (p && p.isConnected && p !== a) ? snap(p) : null;
  if (!a || a === document.body || a === document.documentElement) { window.__uiPrev = null; o.cur = null; return o; }
  var r = a.getBoundingClientRect(), cls = (typeof a.className === 'string' ? a.className : '').trim().split(/\s+/).filter(Boolean).slice(0, 3).join('.');
  var par = a.parentElement, pcl = par && typeof par.className === 'string' ? par.className.trim().split(/\s+/)[0] : '';
  var fw = a.closest(':focus-within') !== a ? getComputedStyle(a.parentElement || a) : null;
  o.cur = { sel: a.tagName.toLowerCase() + (cls ? '.' + cls : ''), text: (a.innerText || a.value || a.getAttribute('aria-label') || '').trim().replace(/\s+/g, ' ').slice(0, 24), fv: a.matches(':focus-visible'), snap: snap(a),
    w: Math.round(r.width), h: Math.round(r.height), seen: a.hasAttribute('data-uitab'), key: a.tagName + '|' + a.id + '|' + Array.prototype.indexOf.call(par ? par.children : [], a) + '|' + pcl,
    parentRing: par ? (function () { var s = getComputedStyle(par); return { os: s.outlineStyle, ow: s.outlineWidth, bs: s.boxShadow }; })() : null, inView: r.bottom > 0 && r.top < innerHeight,
    // 겹친 입력칸(2026-12-01 「입력칸만 남색 테두리」): 안쪽 칸 대신 바깥 상자 테두리가 primary 선으로 바뀌면 포커스 표시로 친다
    boxNavy: (function () { var box = a.closest('[data-ui="field-box"], .comp, .po-launch'); if (!box || box === a) return false;
      var i = document.createElement('i'); i.style.cssText = 'position:absolute;border:1px solid var(--c-primary-line)'; document.body.appendChild(i);
      var want = getComputedStyle(i).borderTopColor; i.remove(); return getComputedStyle(box).borderTopColor === want; })() };
  a.setAttribute('data-uitab', '1'); window.__uiPrev = a; return o;
};
try { window.scrollTo(0, 0); } catch (er) { /* 맨 위에서 한 번만 잰다 */ }
return {
  meta: { theme: document.documentElement.getAttribute('data-theme') || '', mode: document.documentElement.getAttribute('data-mode') || '', W: innerWidth, H: innerHeight },
  buttons: buttons(), layout: layout(), visual: visual(), extra: extra()
};
})()
