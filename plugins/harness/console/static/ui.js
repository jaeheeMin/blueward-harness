/* 웹 콘솔 UI 컴포넌트(UI_RULES.md). 순수 JS. flow-ui.js·app.js 보다 먼저 불러온다.
   Cozy Office 모양은 ui.css(:root[data-theme="post"] 아래에만). Sauce 는 옛 class 를 legacy 인자로 받아 그대로 달아 모양을 지킨다.
   검사 스크립트가 'Button' · 'IconButton' 같은 대문자 이름의 호출을 찾으므로 소문자 이름과 같은 함수를 대문자로도 내보낸다. */
(function () {
  'use strict';

  /* ---------- 작은 도구 ---------- */
  function add(parent, c) {
    if (c == null || c === false) return;
    if (Array.isArray(c)) { c.forEach(function (x) { add(parent, x); }); return; }
    parent.appendChild(typeof c === 'object' ? c : document.createTextNode(String(c)));
  }
  function h(tag, props) {
    var el = document.createElement(tag);
    if (props) {
      Object.keys(props).forEach(function (k) {
        var v = props[k];
        if (v == null || v === false) return;
        if (k === 'class') el.className = v;
        else if (k === 'text') el.textContent = v;
        else if (k.slice(0, 2) === 'on' && typeof v === 'function') el.addEventListener(k.slice(2).toLowerCase(), v);
        else if (k === 'value' || k === 'checked' || k === 'disabled' || k === 'open') el[k] = v;
        else if (v === true) el.setAttribute(k, '');
        else el.setAttribute(k, String(v));
      });
    }
    for (var i = 2; i < arguments.length; i++) add(el, arguments[i]);
    return el;
  }
  function cls() { return Array.prototype.slice.call(arguments).filter(function (x) { return x; }).join(' '); }
  function problem() { console.error.apply(console, ['[UI]'].concat([].slice.call(arguments))); }
  function setAttrs(el, attrs) {
    if (!attrs) return;
    Object.keys(attrs).forEach(function (k) {
      var v = attrs[k];
      if (v == null || v === false) return;
      el.setAttribute(k, v === true ? '' : String(v));
    });
  }

  /* ---------- 아이콘 ---------- */
  var SVGNS = 'http://www.w3.org/2000/svg';
  var ICONS = {
    menu: { d: 'M4 7h16M4 12h16M4 17h10', w: 2 }, chev: { d: 'M9 5l7 7-7 7', w: 2 }, back: { d: 'M15 5l-7 7 7 7', w: 2 }, fold: { d: 'M12 6l-6 6 6 6M19 6l-6 6 6 6', w: 2 }, unfold: { d: 'M12 6l6 6-6 6M5 6l6 6-6 6', w: 2 }, close: { d: 'M6 6l12 12M18 6L6 18', w: 2 },
    brand: { d: 'M4 6l7 6-7 6M13 6l7 6-7 6', w: 2.2 },
    folder: { d: 'M3 6h6l2 2h10v11H3z', w: 1.8 }, plus: { d: 'M12 5v14M5 12h14', w: 2 },
    panel: { d: 'M4 5h16v14H4zM9 5v14', w: 1.8 }, warn: { d: 'M12 4l9 16H3zM12 10v4M12 17v.5', w: 1.6 },
    plug: { d: 'M9 3v5M15 3v5M6 8h12v3a6 6 0 01-12 0zM12 17v4', w: 1.6 },
    // Post 레일·위쪽 줄
    inbox: { d: 'M4 13l2-7h12l2 7v5H4zM4 13h5l1 2h4l1-2h5', w: 1.8 }, rows: { d: 'M4 6h16v5H4zM4 14h16v5H4z', w: 1.8 },
    doc: { d: 'M7 3h7l4 4v14H7zM14 3v4h4M10 12h5M10 16h5', w: 1.8 },
    lifebuoy: { d: 'M5.6 5.6l3.5 3.5M14.9 14.9l3.5 3.5M18.4 5.6l-3.5 3.5M9.1 14.9l-3.5 3.5', w: 1.8, extra: [['circle', { cx: 12, cy: 12, r: 9 }], ['circle', { cx: 12, cy: 12, r: 3.5 }]] },
    // Post 새 작업 종류 칩·참고 파일·보내기·찾기
    clip: { d: 'M20 11.5l-8 8a5 5 0 01-7-7l8.5-8.5a3.3 3.3 0 014.7 4.7L9.7 17.2a1.7 1.7 0 01-2.4-2.4L15 7', w: 1.8 }, send: { d: 'M21 3L10 14M21 3l-7 18-4-7-7-4z', w: 1.8 },
    search: { d: 'M16 16l5 5', w: 1.8, extra: [['circle', { cx: 11, cy: 11, r: 6.5 }]] }, shield: { d: 'M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6z', w: 1.8 },
    wrench: { d: 'M14.5 6.5a4 4 0 005 5l-9.7 9.7a2.1 2.1 0 01-3-3L16.5 8.5', w: 1.8 },
    // 알림 말풍선·팝업의 종류 아이콘(notice-logic.js kindMeta). bell 은 알림 단추(IconButton)의 종
    chat: { d: 'M5 5h14a1 1 0 011 1v9a1 1 0 01-1 1h-7l-4.5 3.5V16H5a1 1 0 01-1-1V6a1 1 0 011-1z', w: 1.9 }, check: { d: 'M5 12.5l4.5 4.5L19 7.5', w: 2.4 },
    bell: { d: 'M6 16.5v-5.5a6 6 0 0112 0v5.5l1.5 2h-15zM10 20.5a2.2 2.2 0 004 0', w: 1.8 }, help: { d: 'M9.5 9.5a2.5 2.5 0 114 2c-1 .7-1.5 1.2-1.5 2.5M12 17.5v.5', w: 1.8, extra: [['circle', { cx: 12, cy: 12, r: 9 }]] },
    trash: { d: 'M4 7h16M9.5 7V4.5h5V7M6.5 7l1 13h9l1-13M10 11v5.5M14 11v5.5', w: 1.8 },  // 세션 목록 줄의 「목록에서 지우기」(2026-12-01 세션 지우기 시안 C)
    route: { d: 'M6 9v3a3 3 0 003 3h6a3 3 0 013 3', w: 1.8, extra: [['circle', { cx: 6, cy: 6, r: 2.5 }], ['circle', { cx: 18, cy: 19, r: 2.5 }]] },
    gear: { d: 'M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z', w: 1.8 },
  };
  function icon(name, size) {
    var def = ICONS[name], s = document.createElementNS(SVGNS, 'svg');
    s.setAttribute('aria-hidden', 'true'); s.setAttribute('width', size || 16); s.setAttribute('height', size || 16);
    s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('fill', 'none'); s.setAttribute('stroke', 'currentColor');
    s.setAttribute('stroke-width', def.w); s.setAttribute('stroke-linecap', 'round'); s.setAttribute('stroke-linejoin', 'round');
    var p = document.createElementNS(SVGNS, 'path'); p.setAttribute('d', def.d); s.appendChild(p);
    (def.extra || []).forEach(function (e) {
      var n = document.createElementNS(SVGNS, e[0]);
      Object.keys(e[1]).forEach(function (k) { n.setAttribute(k, e[1][k]); });
      s.appendChild(n);
    });
    return s;
  }

  /* 아이콘 -> 그 아이콘이 가리키는 뜻(IconButton 의 label). 한 아이콘은 한 뜻이다(R-BTN-6). 새 짝은 여기에만 더한다. */
  /* close: 닫기는 창·말풍선, 빼기는 첨부·참고 파일·자료를 목록에서 뺀다. back: 상위 폴더·이전(알림) */
  var ICON_MEANINGS = {
    bell: ['알림 열기', '알림'],
    menu: ['메뉴 열기', '메뉴'],
    close: ['닫기', '빼기'],
    back: ['뒤로 가기', '뒤로', '상위 폴더', '이전'],
    chev: ['다음'],
    fold: ['목록 접기', '접기'],
    unfold: ['목록 펼치기', '펼치기'],
    brand: ['홈으로 가기'],
    gear: ['설정 열기', '설정'],
    folder: ['폴더 고르기', '폴더'],
    plus: ['새로 만들기', '추가하기'],
    panel: ['패널 열기', '패널'],
    warn: ['주의'],
    plug: ['연결'],
    inbox: ['받은 일'],
    rows: ['목록'],
    doc: ['문서'],
    lifebuoy: ['문제 해결'],
    clip: ['파일 붙이기'],
    send: ['보내기'],
    search: ['찾기'],
    shield: ['검사'],
    wrench: ['도구'],
    chat: ['대화'],
    check: ['완료'],
    help: ['도움말'],
    route: ['작업 순서'],
    trash: ['목록에서 지우기', '지우기'],
  };
  function meaningOk(name, label) {
    var list = ICON_MEANINGS[name];
    if (!list) return false;
    return list.some(function (m) { return label === m || String(label).indexOf(m) >= 0; });
  }

  /* ---------- 버튼 ---------- */
  var VARIANTS = ['primary', 'secondary', 'success', 'danger'];
  /* Button({ variant, size, text, icon, legacy, disabled, onClick, attrs, href }) — href 가 있으면 같은 모양의 링크(<a>)다(이동 동작). */
  function button(o) {
    o = o || {};
    var variant = o.variant || 'secondary', size = o.size || 'md';
    if (VARIANTS.indexOf(variant) < 0) { problem('Button: 모르는 variant(ghost 는 없어요. secondary 로)', variant); variant = 'secondary'; }
    if (size !== 'md' && size !== 'sm') { problem('Button: 모르는 size', size); size = 'md'; }
    var el = o.href ? h('a', { href: o.href }) : h('button', { type: 'button' });
    el.className = cls('ui-btn', o.legacy);
    el.setAttribute('data-ui', 'button'); el.setAttribute('data-variant', variant); el.setAttribute('data-size', size);
    setAttrs(el, o.attrs);
    if (o.icon) el.appendChild(icon(o.icon, size === 'sm' ? 14 : 16));
    if (o.text != null) el.appendChild(document.createTextNode(String(o.text)));
    if (o.disabled) { if (o.href) el.setAttribute('aria-disabled', 'true'); else el.disabled = true; }
    if (typeof o.onClick === 'function') el.addEventListener('click', o.onClick);
    return el;
  }
  /* ButtonGroup({ children, legacy }): 오른쪽 정렬, 간격 8. 순서는 덜 중요한 것 → primary(마지막, 하나). */
  function buttonGroup(o) {
    o = o || {};
    var kids = [];
    (function flat(c) { if (Array.isArray(c)) c.forEach(flat); else if (c) kids.push(c); })(o.children);
    var prim = kids.filter(function (k) { var v = k.getAttribute && k.getAttribute('data-variant'); return v === 'primary' || v === 'success' || v === 'danger'; });
    if (prim.length > 1) problem('ButtonGroup: 주요 버튼(primary·success·danger)이 둘이에요', prim.length);
    if (prim.length === 1 && kids[kids.length - 1] !== prim[0]) problem('ButtonGroup: 주요 버튼은 맨 오른쪽(마지막)이어야 해요');
    var el = h('div', { class: cls('ui-btn-group', o.legacy), 'data-ui': 'button-group' });
    setAttrs(el, o.attrs);
    kids.forEach(function (k) { el.appendChild(k); });
    return el;
  }
  /* IconButton({ icon, label, size: 32|40, onClick, legacy, attrs, href }): aria-label 과 title 필수, 아이콘과 뜻의 짝은 ICON_MEANINGS 에 있어야 한다. href 가 있으면 같은 모양의 링크(<a>)다(이동 동작, Button 과 같다). */
  function iconButton(o) {
    o = o || {};
    var size = o.size === 32 ? 32 : 40;
    if (o.size != null && o.size !== 32 && o.size !== 40) problem('IconButton: size 는 32 또는 40', o.size);
    if (!o.label) problem('IconButton: label(aria-label·title)이 필요해요', o.icon);
    if (!ICON_MEANINGS[o.icon]) problem('IconButton: ICON_MEANINGS 표에 없는 아이콘', o.icon);
    else if (o.label && !meaningOk(o.icon, o.label)) problem('IconButton: 아이콘과 뜻의 짝이 표에 없어요', o.icon, o.label);
    var props = { class: cls('ui-btn ui-icon-btn', o.legacy), 'data-ui': 'icon-button', 'data-size': String(size),
      'aria-label': o.label || null, title: o.label || null };
    var el = o.href ? h('a', Object.assign({ href: o.href }, props)) : h('button', Object.assign({ type: 'button' }, props));
    setAttrs(el, o.attrs);
    if (ICONS[o.icon]) el.appendChild(icon(o.icon, size === 32 ? 16 : 18));
    (function flat(c) { if (Array.isArray(c)) c.forEach(flat); else if (c) el.appendChild(c); })(o.children);
    if (typeof o.onClick === 'function') el.addEventListener('click', o.onClick);
    return el;
  }

  /* ---------- 배치 ---------- */
  function gapVar(g) { return g == null || g === '' ? null : 'var(--s-' + String(g).replace(/^--s-/, '') + ')'; }
  function box(kind, o) {
    o = o || {};
    var el = h('div', { class: cls('ui-' + kind, o.legacy), 'data-ui': kind });
    var g = gapVar(o.gap);
    if (g) el.style.setProperty('--ui-gap', g);
    if (o.align) el.setAttribute('data-align', o.align);
    if (o.justify) el.setAttribute('data-justify', o.justify);
    if (o.wrap) el.setAttribute('data-wrap', 'true');
    setAttrs(el, o.attrs);
    add(el, o.children);
    return el;
  }
  function row(o) { return box('row', o); }
  function stack(o) { return box('stack', o); }

  /* ---------- 칩 ---------- */
  var CHIP_ROLES = ['primary', 'secondary', 'success', 'warning', 'danger', 'neutral', 'info', 'unknown'];
  var CHIP_SYMBOLS = { danger: '✕', success: '✓', unknown: '?', warning: '!' };
  /* 역할 기호(✓ ✕ ? !)는 Cozy Office 에서만 보인다: Sauce 는 옛 모양 그대로(기호가 새로 생기지 않는다). 테마가 바뀌면 화면이 다시 그려져(app.js 의 bh-theme) 칩도 새로 만들어진다.
     글이 이미 기호로 시작하면(예: '✕ 막힘') 또 붙이지 않는다. symbol 로 직접 준 기호는 테마와 상관없이 그린다('' 면 기호 없음). */
  function cozyNow() { var d = document.documentElement; return !!(d && d.dataset && d.dataset.theme === 'post'); }
  function chip(o) {
    o = o || {};
    var role = o.role || 'neutral', text = String(o.text == null ? '' : o.text);
    if (CHIP_ROLES.indexOf(role) < 0) { problem('Chip: 모르는 role', role); role = 'neutral'; }
    var sym = o.symbol;
    if (sym == null) sym = CHIP_SYMBOLS[role] && cozyNow() && !/^\s*[✕✓?!]/.test(text) ? CHIP_SYMBOLS[role] : '';
    var el = h('span', { class: cls('ui-chip', o.legacy), 'data-ui': 'chip', 'data-role': role });
    if (sym) el.appendChild(h('span', { class: 'ui-chip-sym', 'aria-hidden': 'true', text: sym }));
    el.appendChild(document.createTextNode(text));
    setAttrs(el, o.attrs);
    return el;
  }

  /* ---------- 입력칸 ---------- */
  /* Input/Textarea/Select({ label, value, placeholder, required, error, legacy, attrs, onInput, onChange, options }):
     label 은 aria-label 로 달린다(보이는 label 을 따로 두면 label 인자를 빼고 id 를 attrs 로). error 가 있으면 칸 아래 오류 문장을 붙인 묶음을 돌려준다. */
  function field(tag, o) {
    o = o || {};
    var el = h(tag, { class: cls('ui-field', o.legacy), 'data-ui': tag });
    if (tag === 'input') el.type = o.type || 'text';
    setAttrs(el, o.attrs);
    if (o.label) el.setAttribute('aria-label', o.label);
    else if (!el.getAttribute('aria-labelledby') && !el.id) problem('입력칸에 이름(label)이 없어요');
    if (o.placeholder) el.setAttribute('placeholder', o.placeholder);
    if (o.required) el.setAttribute('aria-required', 'true');
    if (o.disabled) el.disabled = true;
    if (tag === 'select') (o.options || []).forEach(function (op) {
      var v = typeof op === 'string' ? op : op.value, t = typeof op === 'string' ? op : op.label;
      el.appendChild(h('option', { value: v, text: t }));
    });
    if (o.value != null) el.value = o.value;
    if (typeof o.onInput === 'function') el.addEventListener('input', o.onInput);
    if (typeof o.onChange === 'function') el.addEventListener('change', o.onChange);
    if (!o.error) return el;
    el.setAttribute('aria-invalid', 'true');
    var eid = 'ui-err-' + Math.random().toString(36).slice(2, 8);
    el.setAttribute('aria-describedby', eid);
    return stack({ gap: '1', children: [el, h('p', { class: 'ui-field-err', id: eid, role: 'alert', text: o.error })] });
  }
  function input(o) { return field('input', o); }
  function textarea(o) { return field('textarea', o); }
  function select(o) { return field('select', o); }

  /* ComboBox({ id, selectId, value, options, ariaLabel, title, describedBy, size, disabled, onChange }):
     직접 그린 고르기 칸(UI_RULES R14~R17). 화면에는 칸과 목록을 그리고, native select 는 값의 원천으로만 남긴다(보이지 않는다).
     머리 줄은 이벤트마다 다시 그려지지만 patchChildren 이 노드를 그대로 두므로, 열어 둔 목록 상태는 id 별로 둔다. */
  var comboState = {};
  function comboBox(cfg) {
    var id = cfg.id, opts = cfg.options || [];
    var st = comboState[id] || (comboState[id] = { open: false, at: 0, outside: null });
    function current() { return opts.filter(function (o) { return o.value === sel.value; })[0] || opts[0] || { value: '', text: '' }; }
    var sel = h('select', { id: cfg.selectId || null, class: 'ptop-pick', tabindex: '-1', 'aria-hidden': 'true',
      onChange: function (e) { commit(e.target.value); } },
      opts.map(function (o) { return h('option', { value: o.value, text: o.text }); }));
    sel.value = cfg.value;
    var label = h('span', { class: 'ptop-combo-t', text: current().text });
    var chev = icon('chev', 16); chev.setAttribute('class', 'ptop-combo-chev');
    var list = h('ul', { class: 'ptop-combo-list', role: 'listbox', 'aria-label': cfg.ariaLabel || '', id: id + '-list', hidden: true });
    var btn = h('button', { type: 'button', class: 'ptop-combo-btn', 'aria-haspopup': 'listbox', 'aria-controls': id + '-list', 'aria-expanded': 'false',
      'aria-label': cfg.ariaLabel || null, 'aria-describedby': cfg.describedBy || null, title: cfg.title || null, disabled: cfg.disabled || null }, label, chev);
    var root = h('span', { class: 'ptop-combo' + (cfg.size === 'sm' ? ' sm' : ''), 'data-ui': 'combo' }, sel, btn, list);
    function optId(i) { return id + '-opt-' + i; }
    function paint() {
      var k = current().value;
      while (list.firstChild) list.removeChild(list.firstChild);
      opts.forEach(function (o, i) {
        var on = o.value === k, check = null;
        if (on) { check = icon('check', 16); check.setAttribute('class', 'ptop-combo-check'); }
        list.appendChild(h('li', { class: 'ptop-combo-opt' + (i === st.at ? ' hot' : ''), role: 'option', id: optId(i), 'aria-selected': String(on) }, check, h('span', { text: o.text })));
      });
    }
    function close() {
      if (!st.open) return;
      st.open = false; list.hidden = true;
      btn.setAttribute('aria-expanded', 'false'); btn.removeAttribute('aria-activedescendant');
      if (st.outside) { document.removeEventListener('mousedown', st.outside, true); st.outside = null; }
    }
    function outside(e) { if (!root.isConnected || !root.contains(e.target)) close(); }
    function openList() {
      if (st.open) return;
      st.open = true; st.at = Math.max(0, opts.indexOf(current()));
      paint(); list.hidden = false;
      btn.setAttribute('aria-expanded', 'true'); btn.setAttribute('aria-activedescendant', optId(st.at));
      if (st.outside) document.removeEventListener('mousedown', st.outside, true);  // 다시 그려도 감시는 하나만
      st.outside = outside; document.addEventListener('mousedown', outside, true);
    }
    function move(d) {
      if (!opts.length) return;
      st.at = (st.at + d + opts.length) % opts.length;
      paint(); btn.setAttribute('aria-activedescendant', optId(st.at));
    }
    function commit(v) { if (cfg.onChange) cfg.onChange(v); }
    function choose(i) {
      var o = opts[i];
      close();
      if (!o) return;
      label.textContent = o.text;  // 다음 그리기 전에도 닫힌 칸이 고른 값을 바로 보이게
      if (o.value !== sel.value) { sel.value = o.value; commit(o.value); }
      if (btn.focus) btn.focus();
    }
    function sync() { label.textContent = current().text; st.at = Math.max(0, opts.indexOf(current())); if (st.open) paint(); }
    btn.addEventListener('click', function () { if (st.open) close(); else openList(); });
    btn.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); if (!st.open) openList(); else move(e.key === 'ArrowDown' ? 1 : -1); return; }
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); if (st.open) choose(st.at); else openList(); return; }
      if (e.key === 'Escape' && st.open) { e.preventDefault(); close(); return; }
      if (e.key === 'Tab' && st.open) close();
    });
    list.addEventListener('mousedown', function (e) { if (e.target && e.target.closest && e.target.closest('[role="option"]')) e.preventDefault(); });  // 고를 때 버튼의 초점을 뺏지 않는다
    list.addEventListener('mousemove', function (e) {
      var li = e.target && e.target.closest ? e.target.closest('[role="option"]') : null, i = li ? Number(li.id.replace(id + '-opt-', '')) : -1;
      if (i >= 0 && i !== st.at) { st.at = i; paint(); btn.setAttribute('aria-activedescendant', optId(st.at)); }
    });
    list.addEventListener('click', function (e) {
      var li = e.target && e.target.closest ? e.target.closest('[role="option"]') : null;
      if (li) choose(Number(li.id.replace(id + '-opt-', '')));
    });
    if (st.open) { paint(); list.hidden = false; btn.setAttribute('aria-expanded', 'true'); btn.setAttribute('aria-activedescendant', optId(st.at)); }  // 다시 그려도 열어 둔 목록은 그대로
    /* 숨은 native select 는 값의 원천일 뿐이다. 칸 이름(label for=선택 id)을 누르거나 초점이 닿으면 브라우저가 OS 기본 목록을 띄우므로,
       누름은 막고 초점은 직접 그린 칸 버튼으로 넘긴다(모든 고르기 칸 공통, 2026-12-01 사용자 지적). */
    function toBtn(e) {
      if (e && e.preventDefault && e.type !== 'focus') e.preventDefault();
      if (btn.disabled || !btn.focus) return;
      if (e && e.type === 'focus') setTimeout(function () { if (document.activeElement === sel) btn.focus(); }, 0);  // focus 처리 안에서 바로 옮기면 브라우저가 무시한다
      else btn.focus();
    }
    sel.setAttribute('inert', '');  // 초점 · 누름을 아예 못 받게(값 읽기 · 쓰기는 그대로). 아래 처리는 inert 를 모르는 브라우저용
    sel.addEventListener('mousedown', toBtn);
    sel.addEventListener('click', toBtn);
    sel.addEventListener('keydown', toBtn);
    sel.addEventListener('focus', toBtn);
    sel._combo = { sync: sync, close: close, disabled: function (d) { btn.disabled = !!d; sel.disabled = !!d; if (d) close(); } };
    return root;
  }

  /* ---------- 상태 표시 ---------- */
  /* inline: true 면 뿌리와 글 요소를 span 으로 그린다(옛 DOM 이 한 줄 안의 span 이던 자리, Sauce 에서 줄 안에 그대로 있게).
     아니면 뿌리는 div, 글은 p 다(Sauce 의 `.state p` 같은 옛 규칙이 글 p 에 닿는다). */
  function emptyState(o) {
    o = o || {};
    return h(o.inline ? 'span' : 'div', { class: cls('ui-empty', o.legacy), 'data-ui': 'empty-state' },
      o.title ? h('b', { class: 'ui-state-title', text: o.title }) : null,
      o.text ? h(o.inline ? 'span' : 'p', { class: 'ui-state-text', text: o.text }) : null, o.action || null);
  }
  function loading(o) {
    o = o || {};
    return h(o.inline ? 'span' : 'div', { class: cls('ui-loading', o.legacy), 'data-ui': 'loading', role: 'status' }, h(o.inline ? 'span' : 'p', { class: 'ui-state-text', text: o.text || '불러오는 중이에요.' }));
  }
  function errorState(o) {
    o = o || {};
    return h(o.inline ? 'span' : 'div', { class: cls('ui-error', o.legacy), 'data-ui': 'error-state', role: 'alert' },
      o.title ? h('b', { class: 'ui-state-title', text: o.title }) : null,
      h(o.inline ? 'span' : 'p', { class: 'ui-state-text', text: o.text || '' }), o.action || null);
  }
  /* Notice({ role: 'success'|'info'|'warning'|'danger'|'unknown'|'neutral', text }) — 한 줄 알림(role=status) */
  function notice(o) {
    o = o || {};
    var role = o.role || 'info';
    if (CHIP_ROLES.indexOf(role) < 0) { problem('Notice: 모르는 role', role); role = 'info'; }
    return h(o.inline ? 'span' : 'div', { class: cls('ui-notice', o.legacy), 'data-ui': 'notice', 'data-role': role, role: 'status' }, o.text == null ? null : h('span', { text: o.text }), o.children || null);
  }

  /* ---------- 대화상자(R-DIALOG-1) ---------- */
  var FOCUSABLE = 'button, a[href], input, textarea, select, [tabindex]';  // 막힌(disabled)·숨은·tabindex=-1 은 아래에서 거른다
  var dlgSeq = 0;
  /* dialog({ title, body, actions, onClose, legacy, backLegacy, headLegacy, titleLegacy, closeLegacy, closeLabel, closeTitle, actionsLegacy, opener, dirty, bare, titleId, initialFocus }) -> { el, panel, titleEl, open(), close(quiet), dismiss() }
     대화상자 키보드 약속(R-DIALOG-1)은 이 함수 하나가 맡는다. 테마와 상관없이:
     open(): 문서에 붙이고 제목에 포커스(Enter 한 번에 확정되지 않게), 뒤 화면은 inert, Tab 은 안에서만, Esc·바깥 클릭으로 닫힘(입력 중인 글이 있으면 바깥 클릭은 무시),
     닫으면 연 버튼으로 포커스가 돌아간다(close(true) 면 돌려주지 않는다). actions 는 버튼 배열(덜 중요한 것 → 주요 동작).
     onClose(how): 닫힐 때마다 불린다. how 는 ✕·Esc·바깥 클릭·dismiss() 로 닫았으면 'dismiss', 코드가 close() 로 닫았으면 없다.
     opener: 포커스를 돌려줄 곳(요소, 또는 닫을 때 요소를 돌려주는 함수). dirty(): true 면 바깥 클릭을 무시한다.
     bare: 머리(제목·✕)·본문 틀을 만들지 않고 body 를 그대로 panel 에 넣는다(안을 자주 다시 그리는 알림 창용). 제목은 body 안 요소 id 를 titleId 로 알려 준다. */
  function dialog(o) {
    o = o || {};
    var id = 'ui-dlg-' + (++dlgSeq), opened = false, opener = null, inerted = [], bare = !!o.bare, tid = o.titleId || id + '-t';
    var titleEl = null, panel;
    if (bare) {
      panel = h('div', { class: cls('ui-dialog', o.legacy), 'data-ui': 'dialog', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': tid, tabindex: '-1' }, o.body || null);
    } else {
      titleEl = h('h2', { class: cls('ui-dialog-title', o.titleLegacy), id: tid, tabindex: '-1', text: o.title || '' });
      var closeBtn = iconButton({ icon: 'close', label: o.closeLabel || '닫기', size: 32, legacy: o.closeLegacy, attrs: { title: o.closeTitle || null }, onClick: function () { dismiss(); } });
      var bodyEl = h('div', { class: 'ui-dialog-body' }, o.body || null);
      var acts = o.actions && o.actions.length ? buttonGroup({ children: o.actions, legacy: o.actionsLegacy }) : null;
      panel = h('div', { class: cls('ui-dialog', o.legacy), 'data-ui': 'dialog', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': tid },
        h('div', { class: cls('ui-dialog-head', o.headLegacy) }, titleEl, closeBtn), bodyEl, acts);
    }
    var back = h('div', { class: cls('ui-dialog-back', o.backLegacy), 'data-ui': 'dialog-back' }, panel);
    function typing() {
      if (typeof o.dirty === 'function') return !!o.dirty();
      return Array.prototype.some.call(panel.querySelectorAll('input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]), textarea'), function (f) { return f.value !== f.defaultValue; });
    }
    function firstFocus() {
      if (typeof o.initialFocus === 'function') { var f = o.initialFocus(); if (f) return f; }
      return titleEl || panel.querySelector('#' + tid) || panel;
    }
    function onKey(e) {
      if (e.isComposing) return;
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); dismiss(); return; }
      if (e.key !== 'Tab') return;
      var list = Array.prototype.filter.call(panel.querySelectorAll(FOCUSABLE), function (n) { return !n.disabled && !n.hidden && n.getAttribute('tabindex') !== '-1' && n.getClientRects().length && !(n.type === 'hidden'); });
      if (!list.length) { e.preventDefault(); firstFocus().focus(); return; }
      var act = document.activeElement, at = list.indexOf(act), inside = panel.contains(act);  // 제목·상자처럼 Tab 순서에 없는 곳에서 시작하면 at 이 -1
      if (e.shiftKey ? (!inside || at <= 0) : (!inside || at === list.length - 1)) { e.preventDefault(); (e.shiftKey ? list[list.length - 1] : list[0]).focus(); }
    }
    back.addEventListener('mousedown', function (e) { if (e.target === back && !typing()) dismiss(); });
    function open() {
      if (opened) return api;
      opened = true; opener = o.opener !== undefined ? o.opener : document.activeElement;
      document.body.appendChild(back);
      Array.prototype.forEach.call(document.body.children, function (n) {
        if (n !== back && !n.inert) { n.inert = true; inerted.push(n); }
      });
      document.addEventListener('keydown', onKey, true);
      firstFocus().focus();
      return api;
    }
    function close(quiet, how) {
      if (!opened) return;
      opened = false;
      document.removeEventListener('keydown', onKey, true);
      inerted.forEach(function (n) { n.inert = false; }); inerted = [];
      if (back.parentNode) back.parentNode.removeChild(back);
      var to = typeof opener === 'function' ? opener() : opener;
      if (!quiet && to && to.focus && to.isConnected) to.focus();
      if (typeof o.onClose === 'function') o.onClose(how);
    }
    function dismiss() { close(false, 'dismiss'); }  // 사람이 닫은 것(✕·Esc·바깥 클릭·취소 버튼)
    var api = { el: back, panel: panel, titleEl: titleEl, open: open, close: function (quiet) { close(quiet); }, dismiss: dismiss };
    return api;
  }

  /* ---------- 선택 컨트롤(R-STATE-1) ---------- */
  /* 고른 상태는 aria-pressed / aria-selected / aria-checked 로만 표시한다(class 로 표시 금지).
     Sauce 의 옛 선택 class(.on)가 모양에 꼭 필요한 자리는 legacyOn 으로 받아 aria 와 함께 달아 준다(Cozy 는 안 쓴다). */
  function fill(el, o) {
    if (o.children != null) add(el, o.children);
    else if (o.text != null) el.appendChild(document.createTextNode(String(o.text)));
  }
  function mark(el, attr, on, legacyOn) {
    el.setAttribute(attr, on ? 'true' : 'false');
    if (on && legacyOn) el.className = cls(el.className, legacyOn);
  }
  function sizeOf(name, o, dflt) {
    var size = o.size || dflt;
    if (size !== 'md' && size !== 'sm') { problem(name + ': 모르는 size', size); size = dflt; }
    return size;
  }
  /* Option({ text|children, selected, onClick, legacy, legacyOn, attrs, size, disabled }): 여러 개 중 고르는 선택지(aria-pressed).
     selected 를 안 주면(null) 누르면 바로 실행되는 선택지라 aria-pressed 를 달지 않는다. size: md 40 · sm 32. */
  function optionBtn(o) {
    o = o || {};
    var el = h('button', { type: 'button', class: cls('ui-option', o.legacy), 'data-ui': 'option', 'data-size': sizeOf('Option', o, 'md') });
    setAttrs(el, o.attrs);
    if (o.selected != null) mark(el, 'aria-pressed', !!o.selected, o.legacyOn);
    fill(el, o);
    if (o.disabled) el.disabled = true;
    if (typeof o.onClick === 'function') el.addEventListener('click', o.onClick);
    return el;
  }
  /* RowButton({ children, onClick, legacy, legacyOn, attrs, selected, current, disabled }): 줄·카드 전체가 눌리는 것(폴더·종류·문서 줄·접기 머리).
     모양은 카드라 버튼 규격(R-BTN-1·3·4)에서 빠진다(data-ui="row-button"). selected 를 주면 고르는 줄(aria-pressed). */
  function rowButton(o) {
    o = o || {};
    var el = h('button', { type: 'button', class: cls('ui-row-button', o.legacy), 'data-ui': 'row-button' });
    setAttrs(el, o.attrs);
    if (o.selected != null) mark(el, 'aria-pressed', !!o.selected, o.legacyOn);
    if (o.current && o.selected) el.setAttribute('aria-current', 'true');  // 목록에서 지금 보는 줄(.drow). 모양 선택자는 [aria-current="true"]
    fill(el, o);
    if (o.disabled) el.disabled = true;
    if (typeof o.onClick === 'function') el.addEventListener('click', o.onClick);
    return el;
  }
  /* Segmented({ label, options: [{ value, text, attrs, legacy }], value, onChange, legacy, optionLegacy, role, attrs, after, size })
     role 'radiogroup'(기본, 칸마다 role=radio·aria-checked) 또는 'tablist'(role=tab·aria-selected). 칸 하나만 Tab 으로 닿고(roving) 화살표·Home·End 로 옮긴다.
     onChange(value, index, byKey) 를 주면 화살표 이동도 고름으로 친다. 안 주면 바깥에서 따로 받는다(위임). after: 칸 뒤에 덧붙일 것. */
  function segmented(o) {
    o = o || {};
    var tabs = o.role === 'tablist', opts = o.options || [];
    var el = h('div', { class: cls('ui-segmented', o.legacy), 'data-ui': 'segmented', role: tabs ? 'tablist' : 'radiogroup', 'aria-label': o.label || null, 'data-size': sizeOf('Segmented', o, 'sm') });
    if (!o.label) problem('Segmented: label(aria-label)이 필요해요');
    setAttrs(el, o.attrs);
    var cur = -1;
    opts.forEach(function (op, i) { if (op.value === o.value) cur = i; });
    var btns = opts.map(function (op, i) {
      var on = i === cur;
      var b = h('button', { type: 'button', role: tabs ? 'tab' : 'radio', class: cls('ui-segment', o.optionLegacy, op.legacy), 'data-ui': 'segment' });
      setAttrs(b, op.attrs);
      mark(b, tabs ? 'aria-selected' : 'aria-checked', on);
      b.tabIndex = on || (cur < 0 && i === 0) ? 0 : -1;
      b.appendChild(document.createTextNode(String(op.text == null ? '' : op.text)));
      if (op.disabled) b.disabled = true;
      b.addEventListener('click', function () { if (typeof o.onChange === 'function') o.onChange(op.value, i, false); });
      b.addEventListener('keydown', function (e) {
        if (typeof o.onChange !== 'function' || !opts.length) return;
        var to = e.key === 'Home' ? 0 : e.key === 'End' ? opts.length - 1
          : e.key === 'ArrowRight' || (!tabs && e.key === 'ArrowDown') ? (i + 1) % opts.length
          : e.key === 'ArrowLeft' || (!tabs && e.key === 'ArrowUp') ? (i - 1 + opts.length) % opts.length : -1;
        if (to < 0) return;
        e.preventDefault();
        o.onChange(opts[to].value, to, true);
        // 다시 그리지 않는 쪽도 맞게 보이게, 여기서 표시·초점을 같이 옮긴다
        btns.forEach(function (x, n) { mark(x, tabs ? 'aria-selected' : 'aria-checked', n === to); x.tabIndex = n === to ? 0 : -1; });
        if (btns[to]) btns[to].focus();
        if (o.label) refocusNth('[data-ui="segmented"][aria-label="' + attrEsc(o.label) + '"] [data-ui="segment"]', to);  // onChange 가 화면을 다시 그렸으면 새 칸에 초점
      });
      return b;
    });
    btns.forEach(function (b) { el.appendChild(b); });
    add(el, o.after);
    return el;
  }
  /* Switch({ label, checked, onChange, legacy, legacyOn, attrs, disabled }): 켜고 끄는 스위치(role=switch, aria-checked). 상태는 바깥이 쥔다(누르면 onChange). */
  function switchBtn(o) {
    o = o || {};
    var el = h('button', { type: 'button', role: 'switch', class: cls('ui-switch', o.legacy), 'data-ui': 'switch' });
    setAttrs(el, o.attrs);
    mark(el, 'aria-checked', !!o.checked);
    var track = h('i', { class: 'ui-switch-track sw', 'aria-hidden': 'true' });
    // Sauce 옛 class(.sw.on)가 켜진 모양이라 aria-checked 와 함께 단다. Cozy 는 aria-checked 로만 그린다
    if (o.checked && o.legacyOn !== false) track.className = cls(track.className, 'on');
    el.appendChild(track);
    if (o.children != null) add(el, o.children); else if (o.label != null) el.appendChild(h('b', { text: o.label }));
    if (o.disabled) el.disabled = true;
    if (typeof o.onChange === 'function') el.addEventListener('click', o.onChange);
    return el;
  }
  function attrEsc(v) { return String(v).replace(/["\\]/g, '\\$&'); }
  function refocusNth(sel, idx) {  // 다시 그린 화면에서 같은 무리의 idx 번째 칸에 초점. 테마 바꾸기처럼 그리기가 늦게 오면 1.5초 동안 지켜보다 초점이 떨어지면 새 칸으로
    var tries = 0, tok = refocusNth.tok = (refocusNth.tok || 0) + 1;  // 새로 고르면 앞서 지켜보던 것은 멈춘다(빠르게 화살표를 연달아 눌러도 앞 칸으로 되돌아가지 않게)
    (function go() {
      if (tok !== refocusNth.tok) return;
      var a = document.activeElement, t = document.querySelectorAll(sel)[idx];
      if (t && t.isConnected && a !== t && (!a || a === document.body || !a.isConnected || a.matches(sel))) t.focus();
      if (++tries < 30) setTimeout(go, 50);
    })();
  }
  /* Radio({ name, label, desc, checked, onChange, legacy, attrs, children, disabled }): 라디오(role=radio, aria-checked). 묶음은 바깥 role=radiogroup.
     children 을 주면 안쪽 그림(점·글)을 그걸로 바꾼다(테마 고르기 카드처럼). */
  function radio(o) {
    o = o || {};
    var el = h('button', { type: 'button', role: 'radio', class: cls('ui-radio', o.legacy), 'data-ui': 'radio', 'data-name': o.name || null });
    setAttrs(el, o.attrs);
    mark(el, 'aria-checked', !!o.checked);
    if (o.name) {  // Tab 은 무리에서 고른 칸 하나에만 닿는다(화살표로 옮긴다). 고른 칸이 없는 무리면 첫 칸이 받는다
      el.tabIndex = o.checked ? 0 : -1;
      if (!o.checked) setTimeout(function () {
        var g = el.closest && el.closest('[role="radiogroup"]');
        if (!g) { el.tabIndex = 0; return; }
        var l = g.querySelectorAll('[data-ui="radio"]');
        if (!Array.prototype.some.call(l, function (x) { return x.tabIndex === 0; }) && l[0] === el) el.tabIndex = 0;
      }, 0);
    }
    if (o.children != null) add(el, o.children);
    else {
      var dot = h('i', { class: 'ui-radio-dot rd', 'aria-hidden': 'true' });
      // Sauce 옛 class(.rd.on)가 고른 점이라 aria-checked 와 함께 단다. Cozy 는 aria-checked 로만 그린다
      if (o.checked) dot.className = cls(dot.className, 'on');
      el.appendChild(dot);
      el.appendChild(h('span', null, h('b', { text: o.label == null ? '' : o.label }), o.desc ? h('small', { text: o.desc }) : null));
    }
    if (o.disabled) el.disabled = true;
    if (typeof o.onChange === 'function') el.addEventListener('click', o.onChange);
    // 화살표·Home·End 로 같은 무리(radiogroup) 안 다른 칸을 고른다. 고르면 화면이 다시 그려질 수 있어 같은 자리 새 칸에 초점을 옮긴다
    el.addEventListener('keydown', function (e) {
      var g = el.closest && el.closest('[role="radiogroup"]');
      if (!g) return;
      var list = Array.prototype.filter.call(g.querySelectorAll('[data-ui="radio"]'), function (x) { return !x.disabled; });
      var i = list.indexOf(el), n = list.length;
      if (i < 0 || !n) return;
      var to = e.key === 'Home' ? 0 : e.key === 'End' ? n - 1
        : e.key === 'ArrowRight' || e.key === 'ArrowDown' ? (i + 1) % n
        : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? (i - 1 + n) % n : -1;
      if (to < 0) return;
      e.preventDefault();
      var target = list[to];
      target.click();
      if (target.isConnected !== false) target.focus();
      if (o.name) refocusNth('[data-ui="radio"][data-name="' + attrEsc(o.name) + '"]', to);  // 고른 뒤 화면이 (늦게라도) 다시 그려지면 새 칸으로
    });
    return el;
  }

  /* Title({ text|children, level, tag, legacy, attrs }): 카드·알림·칸의 제목(R-TYPE-2). Cozy 는 제목 요소(h2, level 로 h3~)로, Sauce 는 옛 b·p·span(tag)을 그대로 쓴다
     (Sauce 선택자가 b·p 에 걸려 있어 화면이 바뀌면 안 된다). 글자 모양은 legacy class 가 정한다. */
  function title(o) {
    o = o || {};
    var lv = o.level || 2, el = h(cozyNow() ? 'h' + lv : (o.tag || 'b'), { class: cls(o.legacy) || null });
    setAttrs(el, o.attrs);
    fill(el, o);
    return el;
  }

  /* NoticeBubble({ role, kind, mainKids, mainLegacy, mainAttrs, onOpen, closeText, closeLabel, closeTitle, onClose, legacy }): 알림 말풍선(쪼갠 버튼).
     바깥 data-ui="bubble" 하나 안에 왼쪽 열기(data-ui="bubble-main")와 오른쪽 닫기(data-ui="bubble-close")가 붙는다. 선택 컨트롤처럼 버튼과 다른 계열이라
     ui-btn 을 달지 않는다(버튼 모양 규칙 R-BTN-1·3·4·6 밖, 말풍선 규격은 UI_RULES 「알림 말풍선」). closeText 가 없으면 닫기는 close 아이콘이다(Sauce). */
  function noticeBubble(o) {
    o = o || {};
    if (o.hidden) return h('div', { class: cls(o.legacy) || null, 'data-ui': 'bubble', role: 'status', hidden: true });  // 알림이 없을 때는 말풍선 자리(role=status)만 둔다
    var main = h('button', { type: 'button', class: cls(o.mainLegacy) || null, 'data-ui': 'bubble-main' });
    setAttrs(main, o.mainAttrs);
    (function flat(c) { if (Array.isArray(c)) c.forEach(flat); else if (c) main.appendChild(c); })(o.mainKids);
    if (typeof o.onOpen === 'function') main.addEventListener('click', o.onOpen);
    var close = null;
    if (o.onClose || o.closeText) {
      if (!o.closeLabel) problem('NoticeBubble: closeLabel(aria-label)이 필요해요');
      close = h('button', { type: 'button', class: cls(o.closeLegacy) || null, 'data-ui': 'bubble-close', 'aria-label': o.closeLabel || null, title: o.closeTitle || null });
      if (o.closeText) close.appendChild(document.createTextNode(o.closeText)); else close.appendChild(icon('close', 14));
      if (typeof o.onClose === 'function') close.addEventListener('click', o.onClose);
    }
    var el = h('div', { class: cls(o.legacy) || null, 'data-ui': 'bubble', role: 'status', 'data-color-role': o.role || null, 'data-kind': o.kind || null }, main, close);
    return el;
  }

  var UI = {
    h: h, add: add, icon: icon, ICON_MEANINGS: ICON_MEANINGS,
    button: button, buttonGroup: buttonGroup, iconButton: iconButton, row: row, stack: stack, chip: chip,
    input: input, textarea: textarea, select: select, comboBox: comboBox, dialog: dialog,
    emptyState: emptyState, loading: loading, errorState: errorState, notice: notice,
    title: title, noticeBubble: noticeBubble, option: optionBtn, rowButton: rowButton, segmented: segmented, switchBtn: switchBtn, radio: radio
  };
  UI.Button = button; UI.ButtonGroup = buttonGroup; UI.IconButton = iconButton; UI.Row = row; UI.Stack = stack; UI.Chip = chip;
  UI.Input = input; UI.Textarea = textarea; UI.Select = select; UI.ComboBox = comboBox; UI.Dialog = dialog;
  UI.EmptyState = emptyState; UI.Loading = loading; UI.ErrorState = errorState; UI.Notice = notice;
  UI.Title = title; UI.NoticeBubble = noticeBubble; UI.Option = optionBtn; UI.RowButton = rowButton; UI.Segmented = segmented; UI.Switch = switchBtn; UI.Radio = radio;
  window.UI = UI;
})();
