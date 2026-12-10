/* Blueward Harness 콘솔. 순수 JS, 빌드 없음(화면 규칙 계산은 flow-logic.js, 갈래 화면은 flow-ui.js). 세션에서 온 문자열은 모두 textContent 로만 넣는다. */
(function () {
  'use strict';

  /* ---------- 작은 도구 ---------- */
  var UI = window.UI, h = UI.h, add = UI.add;  // h·icon 은 ui.js 로 옮겼다(동작 같게)
  var NoticeBubble = UI.NoticeBubble, Button = UI.Button, ButtonGroup = UI.ButtonGroup, IconButton = UI.IconButton;
  var Option = UI.Option, Segmented = UI.Segmented, Switch = UI.Switch, Radio = UI.Radio, RowButton = UI.RowButton;  // 선택 컨트롤(R-STATE-1)
  var Row = UI.Row, EmptyState = UI.EmptyState, Loading = UI.Loading, ErrorState = UI.ErrorState, Notice = UI.Notice;
  function withKids(el) { for (var i = 1; i < arguments.length; i++) add(el, arguments[i]); return el; }  // 컴포넌트가 돌려준 요소에 안쪽 조각을 붙인다
  function clear(el) { while (el.firstChild) el.removeChild(el.firstChild); return el; }
  /* 부모의 자식들을 새 노드 목록 모양으로 고친다(#793). 같은 자리의 노드가 이미 같으면(isEqualNode) 손대지 않고, 다르면 안쪽만 고친다.
     이벤트가 올 때마다 목록을 통째로 지우고 다시 만들면 레이아웃·페인트가 매번 다시 돈다. 옛 노드의 이벤트 핸들러가 남으므로
     핸들러가 노드 모양 밖의 값을 쥐지 않는 조각(사이드 목록·머리줄)에만 쓴다. */
  function patchChildren(parent, next) {
    for (var i = 0; i < next.length; i++) {
      var old = parent.childNodes[i], nu = next[i];
      if (!old) parent.appendChild(nu);
      else if (old !== nu && !old.isEqualNode(nu)) patchNode(parent, old, nu);
    }
    while (parent.childNodes.length > next.length) parent.removeChild(parent.lastChild);
  }
  /* 부모의 자식을 새 목록으로 바꾸되, 앞에서부터 같은 노드(===)인 만큼은 그대로 둔다. 이벤트 핸들러를 가진 칸에도 안전하다(노드를 바꾸지 않는다). */
  function keepLeading(parent, next) {
    var i = 0;
    while (i < next.length && parent.childNodes[i] === next[i]) i++;
    if (i === next.length && parent.childNodes.length === next.length) return;
    while (parent.childNodes.length > i) parent.removeChild(parent.lastChild);
    for (; i < next.length; i++) parent.appendChild(next[i]);
  }
  function patchNode(parent, old, nu) {
    if (old.nodeType !== nu.nodeType || old.nodeName !== nu.nodeName || old.namespaceURI !== nu.namespaceURI) { parent.replaceChild(nu, old); return; }
    if (old.nodeType !== 1) { old.nodeValue = nu.nodeValue; return; }
    /* 사람 그림(theme-post.js portraitOf 의 data-portrait)은 안을 고치지 않는다. 움직이는 그림은 자기 팔·머리 요소를 쥐고 프레임마다 고치므로,
       옛 그림 안을 다른 사람·다른 순간의 모양으로 덮으면 머리 자리에 팔 동작이 들어가 얼굴이 사라진다. 같은 사람·상태면 그대로 두고, 다르면 통째로 바꾼다. */
    var pk = old.getAttribute('data-portrait');
    if (pk || nu.getAttribute('data-portrait')) { if (pk !== nu.getAttribute('data-portrait')) parent.replaceChild(nu, old); return; }
    var i, a;
    for (i = old.attributes.length - 1; i >= 0; i--) { a = old.attributes[i]; if (!nu.hasAttribute(a.name)) old.removeAttribute(a.name); }
    for (i = 0; i < nu.attributes.length; i++) { a = nu.attributes[i]; if (old.getAttribute(a.name) !== a.value) old.setAttribute(a.name, a.value); }
    patchChildren(old, Array.prototype.slice.call(nu.childNodes));
  }
  /* 입력 중인 칸 지키기. 화면을 다시 그리면(세션 이벤트·15초 주기 읽기) 카드 안 입력칸이 새 노드로 바뀌어 포커스가 빠지고 그 뒤 키 입력이 사라진다.
     그리기 전에 포커스가 있는 입력칸의 열쇠·값·커서를 적어 두고, 그린 뒤 같은 열쇠의 새 입력칸에 값·포커스·커서를 되돌린다.
     한글 같은 조합(IME) 중에는 그리기를 조합이 끝날 때까지 미룬다(조합 중인 노드를 바꾸면 조합이 끊긴다). */
  var composing = false, afterCompose = [];
  document.addEventListener('compositionstart', function () { composing = true; });
  document.addEventListener('compositionend', function () {
    composing = false;
    setTimeout(function () { if (composing) return; var q = afterCompose; afterCompose = []; q.forEach(function (f) { f(); }); }, 0);
  });
  var FIELD_SEL = 'input,textarea,select';
  function fieldKey(container, el) {
    var sig = function (e) { return (e.getAttribute('id') ? '#' + e.getAttribute('id') : '') + '|' + e.tagName + '|' + (e.getAttribute('aria-label') || e.getAttribute('placeholder') || e.getAttribute('class') || ''); };
    var list = container.querySelectorAll(FIELD_SEL), n = 0, mine = sig(el);
    for (var i = 0; i < list.length; i++) { if (list[i] === el) return mine + '@' + n; if (sig(list[i]) === mine) n++; }
    return '';
  }
  function typingIn(container) {
    var a = document.activeElement;
    return !!(a && a.tagName && /^(INPUT|TEXTAREA)$/.test(a.tagName) && container.contains(a));
  }
  function keepFocus(container, fn) {
    var a = document.activeElement;
    if (!typingIn(container)) { fn(); return; }
    var key = fieldKey(container, a), val = a.value, ss = a.selectionStart, se = a.selectionEnd;
    fn();
    if (document.activeElement === a && container.contains(a)) return;  // 같은 노드가 그대로 남았다
    if (!key) return;
    var list = container.querySelectorAll(FIELD_SEL);
    for (var i = 0; i < list.length; i++) {
      if (fieldKey(container, list[i]) !== key) continue;
      var nu = list[i];
      if (nu.disabled) return;
      if (val != null && nu.value !== val) nu.value = val;
      try { nu.focus({ preventScroll: true }); } catch (e) { nu.focus(); }
      try { if (ss != null) nu.setSelectionRange(ss, se); } catch (e) { /* 선택 범위를 못 정하는 칸 */ }
      return;
    }
  }
  /* 조합 중이면 true 를 돌려주고, 끝난 뒤 fn 을 한 번 더 부르게 맡긴다 */
  function deferWhileComposing(container, fn) {
    if (!composing || !typingIn(container)) return false;
    if (afterCompose.indexOf(fn) < 0) afterCompose.push(fn);
    return true;
  }
  var icon = UI.icon;
  function toDate(v) {
    if (v == null || v === '') return null;
    if (typeof v === 'number') return new Date(v < 1e12 ? v * 1000 : v);
    var d = new Date(v);
    return isNaN(d.getTime()) ? null : d;
  }
  function pad(n) { return n < 10 ? '0' + n : '' + n; }
  function clock(v) { var d = toDate(v); return d ? pad(d.getHours()) + ':' + pad(d.getMinutes()) : String(v == null ? '' : v); }
  function minutesSince(v) { var d = toDate(v); return d ? Math.max(0, Math.floor((Date.now() - d.getTime()) / 60000)) : null; }
  function elapsedParts(v) {
    var m = minutesSince(v);
    if (m == null) return null;
    if (m < 1) return [['방금', '']];
    if (m < 60) return [[String(m), '분']];
    var hr = Math.floor(m / 60), mm = m % 60;
    return mm ? [[String(hr), '시간'], [String(mm), '분']] : [[String(hr), '시간']];
  }
  function waitedText(v) { var m = minutesSince(v); return m == null ? '' : m < 1 ? ' · 방금' : ' · ' + (m < 60 ? m + '분째' : Math.floor(m / 60) + '시간째'); }
  function baseName(p) { var s = String(p || '').replace(/[\\/]+$/, ''); var i = Math.max(s.lastIndexOf('/'), s.lastIndexOf('\\')); return i >= 0 ? s.slice(i + 1) : s; }
  function fmtSize(n) {
    if (typeof n === 'string') return n;
    if (typeof n !== 'number') return '';
    if (n < 1024) return n + ' B';
    if (n < 1048576) return Math.max(1, Math.round(n / 1024)) + ' KB';
    return (n / 1048576).toFixed(1) + ' MB';
  }
  function safeHttp(u) {
    try { var p = new URL(u); return p.protocol === 'http:' || p.protocol === 'https:' ? p.href : null; } catch (e) { return null; }
  }
  // 화면에 보이는 글에서 비밀처럼 보이는 값을 `••••••••` 로 가린다(보이기만 바꾼다 — AI 에게 보내는 글·서버에 쌓인 원문은 그대로).
  function MS(t) { return window.BHLogic.maskSecrets(t); }
  function NOTICK(t) { return String(t == null ? '' : t).replace(/`/g, ''); }  // 판정기가 마크다운 꼴로 쓴 글의 백틱은 화면에 글자 그대로 나가므로 뺀다
  function str(v) { return v == null ? '' : typeof v === 'string' ? v : JSON.stringify(v); }

  /* ---------- API ---------- */
  function ApiError(status, message, data) { this.status = status; this.message = message; this.data = data; }
  var conn = { state: 'loading' };
  function setConn(s) { if (conn.state !== s) { if (s === 'down' && !offSince) offSince = Date.now() / 1000; conn.state = s; onConn(); } }
  /* 콘솔 연결이 끊긴(또는 숨겨진 탭이 닫은) 사이 서버가 승인·질문을 터미널로 넘기면 세션 기록에 한 줄 남긴다(hooks_api._terminal_without_browser).
     다시 붙었을 때 그 사이 시각의 기록만 세어 알린다. 이 탭이 열리기 전에 넘어간 건 알 수 없어 세지 않는다. */
  var offSince = 0, offClosed = false, handoffWait = 0, handoffInfo = null, HANDOFF_MARKS = ['콘솔이 열려 있지 않아 Claude Code 화면으로 넘겼어요', '콘솔이 연결돼 있지 않아 터미널로 넘겼어요'];  // 둘째는 옛 기록
  /* J12(Cozy Office): 승인·질문 카드는 브라우저가 붙어 있을 때만 생긴다(없으면 서버가 터미널로 넘긴다 — 서버 설계). 브라우저를 닫았다 다시 열면
     그 사이 넘어간 요청이 말없이 사라져 보였다. 콘솔이 붙어 있던 마지막 때를 이 브라우저(localStorage bh-post-seen, 탭끼리 같이 씀)에 적어 두고,
     다시 열면 그 뒤에 터미널로 넘어간 요청을 연결이 끊겼을 때와 같은 안내로 센다. 하루가 지난 기록은 세지 않는다. Sauce 는 전처럼 끊김만 센다. */
  var SEEN_KEY = 'bh-post-seen', SEEN_MAX_S = 86400, seenRead = false;
  function markSeen() {
    if (!isPostTheme() || !es || eventsPaused || conn.state !== 'ok') return;
    try { localStorage.setItem(SEEN_KEY, String(Math.floor(Date.now() / 1000))); } catch (e) { console.debug('콘솔을 본 때를 브라우저에 남기지 못했어(localStorage)', e); }
  }
  function readSeen() {
    if (seenRead) return;
    seenRead = true;
    if (!isPostTheme() || offSince) return;
    var t = 0;
    try { t = Number(localStorage.getItem(SEEN_KEY)) || 0; } catch (e) { console.debug('콘솔을 본 때를 읽지 못했어(localStorage)', e); }
    if (t && Date.now() / 1000 - t < SEEN_MAX_S) { offSince = t; offClosed = true; }
  }
  setInterval(markSeen, 20000);
  if (window.addEventListener) window.addEventListener('pagehide', markSeen);  // 시험의 가짜 window 엔 없을 수 있다
  function checkHandoff() {
    if (!offSince) return;
    if (isPostTheme() && !(projectWant && projectWant.all) && !repos.tried && handoffWait++ < 25) { setTimeout(checkHandoff, 400); return; }  // J11: 고른 프로젝트의 세션만 센다 — 저장소 판정을 받은 뒤에
    var since = offSince, closed = offClosed; offSince = 0; offClosed = false; handoffWait = 0;
    markSeen();
    var n = 0, sids = {};
    scopedSessions().forEach(function (s) {  // Post 는 고른 프로젝트의 세션만(J11), Sauce 는 모든 세션 그대로
      (s.log || []).forEach(function (l) {
        var t = toDate(l && l.time);
        if (l && typeof l.text === 'string' && HANDOFF_MARKS.some(function (m) { return l.text.indexOf(m) === 0; }) && t && t.getTime() / 1000 >= since - 2) { n++; sids[s.id] = true; }
      });
    });
    if (!n) return;
    /* 지나간 일이라 띠가 아니라 알림 목록(종 버튼)에 한 건으로 둔다. 세션이 하나면 그 세션으로 간다. */
    var ids = Object.keys(sids);
    handoffInfo = { n: n, closed: closed, at: Math.round(Date.now() / 1000), sid: ids.length === 1 ? ids[0] : '' };
    renderSide();
  }
  function errMessage(data, status) {
    if (data) {
      var m = data.error || data.message || data.detail;
      if (m && typeof m === 'object') m = m.message || JSON.stringify(m);
      if (m) return String(m);
    }
    return '요청을 처리하지 못했어요 (' + status + ')';
  }
  /* 브라우저는 한 서버에 HTTP/1.x 연결을 6개까지만 연다(SSE 가 1개씩 차지한다). 읽기(GET)는 동시에 MAX_GETS 개까지만 보내고
     나머지는 줄 세워, 느린 응답 몇 개가 연결을 다 쓰고 다른 요청을 막지 않게 한다. 쓰기(POST 등)는 줄 세우지 않는다.
     @ 파일 목록(/api/files)은 사람이 누른 즉시 답이 보여야 해서 줄 세우지 않는다(#1038). 한 번에 하나뿐이라 연결을 다 쓰지 않는다. */
  var MAX_GETS = 3, getsActive = 0, getsWaiting = [], GET_TIMEOUT_MS = 45000, UNQUEUED_GET = /^\/api\/files\?/;
  function api(method, path, body) {
    if (method !== 'GET' || UNQUEUED_GET.test(path)) return send(method, path, body);
    return new Promise(function (resolve, reject) {
      function go() {
        getsActive++;
        send(method, path, body).then(resolve, reject).then(function () {
          getsActive--;
          var next = getsWaiting.shift();
          if (next) next();
        });
      }
      if (getsActive < MAX_GETS) go(); else getsWaiting.push(go);
    });
  }
  function send(method, path, body) {
    var opts = { method: method, credentials: 'same-origin', cache: 'no-store', headers: {} };
    if (body !== undefined) { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body); }
    var timer = null;
    if (method === 'GET' && typeof AbortController === 'function') {  // 끝나지 않는 읽기가 줄을 영영 막지 않게 한다
      var ac = new AbortController();
      opts.signal = ac.signal;
      timer = setTimeout(function () { ac.abort(); }, GET_TIMEOUT_MS);
    }
    return fetch(path, opts).then(function (res) {
      clearTimeout(timer);
      if (res.status === 401) { setConn('auth'); throw new ApiError(401, '콘솔을 다시 열어 주세요.'); }
      setConn('ok');
      return res.text().then(function (t) {
        var data = null;
        if (t) { try { data = JSON.parse(t); } catch (e) { data = null; } }
        if (!res.ok) throw new ApiError(res.status, errMessage(data, res.status), data);
        return data;
      });
    }, function () {
      clearTimeout(timer);
      setConn('down');
      throw new ApiError(0, '서버에 연결할 수 없어요.');
    });
  }
  function qs(obj) {
    var p = new URLSearchParams();
    Object.keys(obj).forEach(function (k) {
      var v = obj[k];
      if (Array.isArray(v)) v.forEach(function (x) { p.append(k, x); });
      else if (v != null && v !== '') p.append(k, v);
    });
    var s = p.toString(); return s ? '?' + s : '';
  }
  function listOf(data, key) { return Array.isArray(data) ? data : (data && Array.isArray(data[key]) ? data[key] : []); }

  /* ---------- 상태 ---------- */
  var sessions = new Map();   // id -> session
  var requests = new Map();   // rid -> request
  var loadedOnce = false;
  var reqFetching = {};
  var SKILL_LABELS = {
    start: '작업 시작', sync: '최신 받기', deliver: '제출하기', wrapup: '남은 일 적어 두기', srs: '요구사항 문서',
    spec: '개발 Spec', scaffold: '구조 만들기', atc: 'ATC 고치기', prs: '내 PR', approvals: '승인 기다림',
    version: '버전 보기', update: '업데이트', open: '콘솔 열기'
  };
  function skillLabel(id, obj) {
    if (obj && (obj.label || obj.name)) return obj.label || obj.name;
    return SKILL_LABELS[id] || id || '';
  }

  /* ---------- 브라우저 알림(#651) ---------- */
  var askCfg = null;  // 서버에 저장된 {level}. 읽기 전엔 null
  var notifyCfg = null, notifyAsked = false;  // notifyCfg: 서버에 저장된 {turn, blocked, done}. 읽기 전엔 null
  function notifySupported() { return typeof window.Notification === 'function'; }
  function notifyPerm() { return notifySupported() ? window.Notification.permission : 'unsupported'; }
  function notifyActive() { return !!(notifyCfg && (notifyCfg.turn || notifyCfg.blocked || notifyCfg.done) && notifyPerm() === 'granted'); }
  function loadNotify() {
    if (notifyAsked) return;
    notifyAsked = true;
    api('GET', '/api/settings/notify').then(function (d) { notifyCfg = d || null; }, function () { notifyAsked = false; });
  }
  function pageVisible() { return document.visibilityState === 'visible' && (typeof document.hasFocus !== 'function' || document.hasFocus()); }
  function notifyChange(prev, next) {
    if (!notifyActive() || !prev) return;
    // 질문인지 승인인지는 요청을 받아 와야 안다. 받는 중이면 받은 뒤에 보낸다.
    var wait = (next.pendingRequestIds || []).map(function (r) { return reqFetching[r]; }).filter(Boolean);
    if (wait.length) Promise.all(wait).then(function () { notifySend(prev, next); }); else notifySend(prev, next);
  }
  function notifySend(prev, next) {
    if (!notifyActive()) return;
    var evs = window.BHLogic.notifyEvents(prev, next, notifyCfg, {
      visible: pageVisible(), name: sessionTitle(next),
      reqKind: function (rid) { return requests.has(rid) ? kindOf(requests.get(rid)) : ''; }
    });
    evs.forEach(function (e) {
      try {
        var n = new window.Notification(e.title, { body: e.body, tag: e.tag, renotify: true });
        n.onclick = function () {
          try { window.focus(); n.close(); } catch (x) { console.warn('알림 창을 앞으로 가져오지 못했습니다', x); }
          go(e.path);
        };
      } catch (x) { console.warn('알림을 띄우지 못했습니다', x); }
    });
  }

  /* J11: Post 에서 저장소 판정을 아직 못 받은 폴더의 세션 알림은 판정을 받은 뒤 보낸다(전에는 보이는 쪽으로 쳐서 다른 저장소 세션 알림이 1초 안에 한 번 떴다).
     판정을 끝내 못 받아도 5초 뒤에는 보낸다(같은 저장소 세션의 알림을 잃지 않게). 모든 저장소를 보거나 Sauce 면 기다리지 않는다. */
  var notifyHeld = [], notifyHeldTimer = 0, NOTIFY_HOLD_MS = 5000;
  function repoPending(s) { return isPostTheme() && !!window.BHPostLogic && !(projectWant && projectWant.all) && !!(s && s.cwd) && !(repos.folders && repos.folders[s.cwd]); }
  function notifyInProject(prev, m) {
    if (!prev || !notifyActive()) return;
    if (repoPending(m)) {
      notifyHeld.push([prev, m]);
      if (!notifyHeldTimer) notifyHeldTimer = setTimeout(function () { flushNotify(true); }, NOTIFY_HOLD_MS);
      ensureRepos();  // 새 폴더 판정을 바로 받으러 간다(알림이 필요한 숨은 탭은 그리기(requestAnimationFrame)가 돌지 않는다). 받는 중이면 끝난 뒤 폴더가 바뀐 것을 보고 다시 묻는다
      return;
    }
    if (inProject(m)) notifyChange(prev, m);
  }
  function flushNotify(force) {
    var keep = [];
    notifyHeld.splice(0).forEach(function (p) {
      if (!force && repoPending(p[1])) { keep.push(p); return; }
      if (inProject(p[1])) notifyChange(p[0], p[1]);
    });
    notifyHeld = keep;
    if (!keep.length || force) { clearTimeout(notifyHeldTimer); notifyHeldTimer = 0; }
  }
  function mergeSession(s) {
    if (!s || !s.id) return null;
    var prev = sessions.get(s.id);
    var old = prev || {};
    var m = Object.assign({}, old, s);
    if (typeof m.title === 'string' && m.title) m.title = MS(m.title);  // 세션 제목에 든 비밀값은 어느 화면에서든 가려 보인다(#1018). 서버도 저장 전에 가린다
    sessions.set(s.id, m);
    (m.pendingRequestIds || []).forEach(ensureRequest);
    if (loadedOnce) notifyInProject(prev, m);  // 첫 목록은 비교 기준만 잡는다. Post 는 고른 프로젝트 밖 세션을 알리지 않는다(#1070)
    return m;
  }
  function ensureRequest(rid) {
    if (requests.has(rid) || reqFetching[rid]) return;
    reqFetching[rid] = api('GET', '/api/requests/' + encodeURIComponent(rid)).then(function (r) {
      if (r) { r = r.request || r; if (!r.id) r.id = rid; requests.set(rid, r); scheduleSide(); if (view && view.onRequest) view.onRequest(rid); }
    }, function () {}).then(function () { delete reqFetching[rid]; });
  }
  /* 세션 이벤트는 훅(도구 호출)마다 와서 세션 스무 개가 일하면 초당 수십 번이다. 세션마다 읽기를 몰아서 한다(#793):
     보고 있는 세션은 0.3초에 한 번, 나머지는 1초에 한 번까지만. 오래 조용하던 세션의 첫 이벤트는 0.12초 뒤에 바로 읽는다.
     읽는 동안 온 이벤트는 읽기가 끝난 뒤 다음 읽기 하나로 묻힌다(마지막 상태는 반드시 읽는다). 보고 있지 않은 세션은 대화·기록(log)을 빼고 받는다. */
  var sessTimers = {}, sessLast = {};
  var SESS_GAP_OPEN = 300, SESS_GAP_OTHER = 1000, SESS_FIRST = 120;
  function refreshSession(id) {
    if (sessTimers[id]) return;  // 이미 예약됨: 이번 이벤트는 그 읽기에 묻힌다
    var open = route.name === 'session' && route.id === id;
    var wait = Math.max(SESS_FIRST, (open ? SESS_GAP_OPEN : SESS_GAP_OTHER) - (Date.now() - (sessLast[id] || 0)));
    sessTimers[id] = setTimeout(function () {
      delete sessTimers[id];
      sessLast[id] = Date.now();
      var openNow = route.name === 'session' && route.id === id;  // 대화(chat)는 지금 열어 본 세션만 받는다. 목록 갱신은 받아 둔 대화를 지우지 않는다
      api('GET', '/api/sessions/' + encodeURIComponent(id) + (openNow ? '' : '?chat=0&lite=1')).then(function (d) {
        d = d && d.session ? d.session : d;
        if (d && d.id) { mergeSession(d); scheduleSide(); loadLimits(); if (view && view.onSession) view.onSession(d.id); }
      }, function (e) { if (e.status === 404) { sessions.delete(id); scheduleSide(); if (view && view.onRemoved) view.onRemoved(id); } });
    }, wait);
  }
  function refreshRequest(rid) {
    api('GET', '/api/requests/' + encodeURIComponent(rid)).then(function (r) {
      r = r && r.request ? r.request : r; if (!r.id) r.id = rid;
      requests.set(rid, Object.assign({}, requests.get(rid) || {}, r));
      scheduleSide(); if (view && view.onRequest) view.onRequest(rid);
    }, function () {});
  }
  function loadSessions() {
    loadNotify();
    return api('GET', '/api/sessions').then(function (data) {
      var list = listOf(data, 'sessions'), seen = {};
      list.forEach(function (s) { if (s && s.id) { var rs = requests; (s.pendingRequestIds || []).forEach(function (rid) { var r = rs.get(rid); if (r && r.status && r.status !== 'pending') rs.delete(rid); }); } });
      list.forEach(function (s) { if (s && s.id) { seen[s.id] = true; mergeSession(s); } });
      Array.from(sessions.keys()).forEach(function (id) { if (!seen[id]) sessions.delete(id); });
      loadedOnce = true;
      scheduleSide(); loadLimits(true);
      if (view && view.onData) view.onData();
    });
  }

  /* ---------- SSE ---------- */
  var es = null, retry = 0, retryTimer = null;
  function connectEvents() {
    if (es) { es.close(); es = null; }
    clearTimeout(retryTimer);
    if (document.hidden && !notifyActive()) { eventsPaused = true; return; }  // 숨겨진 탭은 붙지 않는다(보이면 붙는다). 알림을 켰으면 숨겨져도 붙어 있어야 알림이 온다
    try { es = new EventSource('/api/events'); } catch (e) { return scheduleRetry(); }
    es.onopen = function () { retry = 0; readSeen(); setConn('ok'); loadSessions().then(checkHandoff, function (e) { console.warn('세션 목록을 불러오지 못했습니다', e); }); };
    es.addEventListener('session', function (ev) {
      var d = parse(ev.data); if (!d) return;
      d = d.session || d;
      if (d.id) refreshSession(d.id);
    });
    es.addEventListener('request', function (ev) {
      var d = parse(ev.data); if (!d) return;
      d = d.request || d;
      if (d.id) refreshRequest(d.id);
    });
    es.addEventListener('removed', function (ev) {
      var d = parse(ev.data) || {};
      var id = d.id || d.sessionId || d.requestId || (typeof d === 'string' ? d : null);
      if (id) {
        sessions.delete(id);
        var wasRequest = requests.has(id);
        if (wasRequest) {
          var r = requests.get(id);
          requests.set(id, Object.assign({}, r, { status: r.status === 'pending' || !r.status ? 'closed' : r.status }));
        }
        scheduleSide();
        if (view && view.onRemoved) view.onRemoved(id);
      }
    });
    es.onerror = function () {
      if (es && es.readyState === 2) { es.close(); es = null; scheduleRetry(); }
      else if (conn.state === 'ok') setConn('down');
    };
  }
  function scheduleRetry() {
    setConn(conn.state === 'auth' ? 'auth' : 'down');
    retry = Math.min(retry + 1, 6);
    clearTimeout(retryTimer);
    retryTimer = setTimeout(function () {
      loadSessions().then(connectEvents, function (e) { if (e.status === 401) return; scheduleRetry(); });
    }, Math.min(1000 * Math.pow(2, retry - 1), 15000));
  }
  /* 숨겨진 탭은 SSE 를 닫는다. 탭을 여러 개 열어 둬도 브라우저의 서버당 연결 6개를 SSE 가 다 차지하지 않는다. 다시 보이면 붙는다. */
  var eventsPaused = false;
  document.addEventListener('visibilitychange', function () {
    if (document.hidden) {
      if (notifyActive()) return;  // 알림을 켠 탭은 숨겨져도 SSE 를 닫지 않는다
      eventsPaused = true;
      if (es && !offSince) offSince = Date.now() / 1000;  // 숨긴 사이에도 서버는 연결 없음으로 본다
      if (es) { es.close(); es = null; }
      clearTimeout(retryTimer);
    } else if (eventsPaused) {
      eventsPaused = false;
      connectEvents();
    }
  });
  function parse(s) { try { return JSON.parse(s); } catch (e) { return null; } }

  /* ---------- 라우팅 ---------- */
  var view = null, tick = null;
  var mainEl = null, sideEl = null, appEl = null;

  function isPostTheme() { return !!(window.BH && window.BH.getTheme && window.BH.getTheme() === 'post'); }
  function parseRoute() {
    var p = location.pathname.replace(/\/+$/, '') || '/', m;
    if (p === '/') return { name: 'home' };
    if ((m = /^\/s\/([^/]+)$/.exec(p))) return { name: 'session', id: decodeURIComponent(m[1]) };
    if ((m = /^\/r\/([^/]+)$/.exec(p))) return { name: 'request', id: decodeURIComponent(m[1]) };
    if (p === '/new') return { name: 'new' };
    if (p === '/settings') return { name: 'settings' };
    if (p === '/docs') return { name: 'docs' };
    if (p === '/pipeline') return { name: 'pipeline' };
    if (p === '/troubles') return { name: 'troubles' };
    if (p === '/troubles/new') return { name: 'troubleNew', draft: new URLSearchParams(location.search).get('draft') || '' };
    if ((m = /^\/troubles\/([^/]+)\/([^/]+)\/(\d+)$/.exec(p))) return { name: 'troubleItem', repo: decodeURIComponent(m[1]) + '/' + decodeURIComponent(m[2]), number: m[3] };
    return { name: 'missing' };
  }
  var route = parseRoute();
  function go(path, replace) {
    if (path === location.pathname + location.search) return;
    history[replace ? 'replaceState' : 'pushState'](null, '', path);
    renderRoute();
    focusPageTitle();
  }
  /* Post: 화면을 옮기면 눌렀던 단추가 사라져 초점이 문서 맨 위로 튄다(새 작업 → 세션). 아직 아무 데도 초점이 없으면 새 화면의 제목으로 옮긴다.
     세션 화면은 목록이 온 뒤에야 제목이 생기니 잠깐 기다리며 다시 본다. 그 사이 사용자가 다른 곳을 누르거나 다른 화면으로 가면 건드리지 않는다. */
  var titleFocusTimer = null, titleFocusOff = null;
  function focusPageTitle() {
    clearTimeout(titleFocusTimer);
    if (titleFocusOff) titleFocusOff();
    if (!isPostTheme() || !mainEl) return;
    var name = route && route.name, id = route && route.id, tries = 0, user = false;
    function touched() { user = true; }
    document.addEventListener('pointerdown', touched, true); document.addEventListener('keydown', touched, true);
    titleFocusOff = function () { document.removeEventListener('pointerdown', touched, true); document.removeEventListener('keydown', touched, true); titleFocusOff = null; };
    (function look() {
      if (user || !route || route.name !== name || route.id !== id || ++tries > 20) { if (titleFocusOff) titleFocusOff(); return; }
      if (!document.activeElement || document.activeElement === document.body) {  // 화면이 데이터를 받아 다시 그리면 제목 노드가 바뀌어 초점이 또 떨어지니 잠깐 지켜본다
        var t = mainEl.querySelector('h1');
        if (t) { if (!t.hasAttribute('tabindex')) t.setAttribute('tabindex', '-1'); t.focus({ preventScroll: true }); }
      }
      titleFocusTimer = setTimeout(look, 150);
    })();
  }
  function onLinkClick(e) {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    var a = e.currentTarget;
    if (a.target === '_blank') return;
    e.preventDefault();
    go(a.getAttribute('href'));
  }
  function link(href, props) {
    var a = h.apply(null, ['a', Object.assign({ href: href, onClick: onLinkClick }, props)].concat([].slice.call(arguments, 2)));
    return a;
  }
  /* 이동하지만 버튼 모양인 것(처음 화면으로·설정). href 가 있는 Button 에 같은 이동 처리를 단다. */
  function linkButton(href, o) { return Button(Object.assign({ href: href, onClick: onLinkClick }, o)); }
  window.addEventListener('popstate', renderRoute);

  function renderRoute() {
    route = parseRoute();
    if (appEl) appEl.setAttribute('data-page', route.name);  // Post 틀이 화면마다 다르게 보이는 곳(세션·요청 화면만 세션 목록을 둔다)에 쓴다
    if (route.name === 'home' || route.name === 'new') lastProjectAsked = false;  // 마지막 폴더는 화면에 들어올 때마다 다시 읽는다
    if (view && view.destroy) view.destroy();
    clearInterval(tick); tick = null;
    view = null;
    if (conn.state === 'auth') return renderAuth();
    renderedOnce = true;
    if (introWanted()) {  // 헤더 · 목록 없이 가운데 밝은 판 하나(시안 01)
      appEl.setAttribute('data-intro', '1');
      clear(mainEl);
      mainEl.appendChild(introView());
      setTitle('처음 화면');
      return;
    }
    appEl.setAttribute('data-intro', '0');
    clear(mainEl);
    mainEl.scrollTop = 0; window.scrollTo(0, 0);
    var root = h('div');
    mainEl.appendChild(connBanner());
    mainEl.appendChild(root);
    var v = ({ home: homeView, session: sessionView, request: requestView, 'new': newView, settings: settingsView, docs: docsView, pipeline: pipelineView, troubles: troubleList, troubleNew: troubleNew, troubleItem: troubleItem, missing: missingView })[route.name](root);
    view = v || null;
    if (v && v.tick) tick = setInterval(v.tick, 15000);
    scheduleSide();
    setTitle(v && v.title ? v.title() : '');
  }
  function setTitle(t) { document.title = (t ? t + ' · ' : '') + 'Blueward Harness'; }

  /* ---------- 연결 상태 ---------- */
  function connBanner() {
    var b = h('div', { class: 'conn', role: 'status', 'data-conn': '1' });
    b.hidden = true; fillConn(b); return b;
  }
  function fillConn(b) {
    clear(b);
    if (conn.state === 'down') {
      b.hidden = false;
      b.appendChild(h('span', { text: '콘솔 서버와 연결이 끊겼어요. 다시 연결하는 중이라 화면 내용이 최신이 아닐 수 있어요. 계속 안 되면 Claude Code에서 /harness:open 을 실행해 주세요.' }));
      b.appendChild(Button({ variant: 'secondary', size: 'sm', legacy: 'btn sm', text: '다시 시도하기', onClick: function () { retry = 0; scheduleRetry(); } }));
    } else b.hidden = true;
  }
  function onConn() {
    if (!appEl) return;
    if (conn.state === 'auth') { renderAuth(); return; }
    var b = mainEl && mainEl.querySelector('[data-conn]');
    if (b) fillConn(b);
    if (conn.state === 'ok' && appEl.dataset.auth === '1') { appEl.dataset.auth = ''; renderRoute(); }
  }
  function renderAuth() {
    appEl.dataset.auth = '1';
    clear(mainEl);
    mainEl.appendChild(stateBox('plug', '콘솔을 다시 열어 주세요',
      [h('span', { text: '이 화면은 연결이 끊겼어요. 바탕화면의 Blueward Harness 를 다시 누르면 새로 열려요. 바로가기가 없으면 Claude Code 에서 ' }), h('code', { text: '/harness:open' }), h('span', { text: ' 을 실행해 주세요.' })]));
    if (es) { es.close(); es = null; }
    clearTimeout(retryTimer);
  }
  function stateBox(glyph, title, body, action) {
    return h('div', { class: 'state' },
      h('div', { class: 'glyph ' + glyph }, icon(glyph, 28)),
      h('h1', { text: title }),
      h('p', null, body),
      action || null);
  }
  function loadingBox(label) {
    return withKids(Loading({ text: label, legacy: 'state' }), h('div', { class: 'progress' }, h('i')));
  }

  /* ---------- 사이드바 ---------- */
  var collapsed = (function () {
    var v = window.BH.read('bh-side');
    if (v === '1') return true;
    if (v === '0') return false;
    return null;   // 아직 정하지 않음. 좁은 화면이면 접는다.
  })();
  function isCollapsed() {
    if (collapsed !== null) return collapsed;
    return appEl ? appEl.parentNode.clientWidth <= (isPostTheme() ? 1024 : 760) : false;  // Post 는 레일 88 + 목록 280 을 빼면 1024 밑에서 본문이 480px 밑이라(R-LAYOUT-5) 그 폭부터 접는다
  }
  var foldRefocus = false;  // Post: 접기·펴기 단추를 눌러 목록을 다시 만들면 새 단추로 포커스를 돌려준다(키보드 사용자가 자리를 잃지 않게)
  function setCollapsed(v) { collapsed = v; window.BH.write('bh-side', v ? '1' : '0'); foldRefocus = isPostTheme() && !!(document.activeElement && document.activeElement.closest && document.activeElement.closest('.fold-btn')); scheduleSide(); }
  var sideQueued = false;
  function scheduleSide() {
    if (sideQueued) return;
    sideQueued = true;
    requestAnimationFrame(function () { sideQueued = false; renderSide(); });
  }
  // 아직 답 안 한 요청 번호(이미 처리된 요청은 뺀다). 내 차례 계산의 기준이라 띠·알림·레일·홈이 같은 값을 쓴다(#1027 D5)
  function openIds(s) {
    return (s.pendingRequestIds || []).filter(function (rid) { var r = requests.get(rid); return !(r && r.status && r.status !== 'pending'); });
  }
  function groupOf(s) { return window.BHLogic.groupOf(s, openIds); }
  // 계획 모드에서 AI 가 계획을 다 세우고 "이대로 진행해도 되나" 묻는 요청(ExitPlanMode, #861)
  function isPlan(r) { return !!r && (r.toolName || r.tool_name) === 'ExitPlanMode'; }
  function requestTitle(r) {
    if (!r) return '요청을 확인해 주세요';
    if (isPlan(r)) return '계획 확인';
    if (kindOf(r) === 'elicitation' && r.elicitation) return MS('연결 도구(' + (r.elicitation.server || '?') + ')가 묻는 것: ' + String(r.elicitation.message || '').replace(/\s+/g, ' ').slice(0, 120));
    if (r.title) return MS(r.title);
    var qs_ = questionsOf(r);
    if (kindOf(r) === 'question') return qs_.length ? MS(qs_[0].question || qs_[0].header || '질문이 있어요') : '질문이 있어요';
    if (r.mcp) return mcpAsk(r.mcp);
    return (r.toolName || r.tool_name || '도구') + ' 사용을 허용할까요?';
  }
  /* MCP 도구 승인 문장(#864): 서버 이름이 abap·sap 이면 "SAP 시스템 도구", 아니면 "연결 도구". 도구 이름은 display_name 을 우선한다. */
  function mcpAsk(m) {
    var kind = /abap|sap/i.test(m.server || '') ? 'SAP 시스템 도구' : '연결 도구';
    return kind + (m.server ? '(' + m.server + ')' : '') + '의 \'' + (m.display || m.tool || '도구') + '\' 을(를) 써도 될까요?';
  }
  function kindOf(r) { return (r && (r.kind || r.type)) === 'elicitation' ? 'elicitation' : (r && (r.kind || r.type)) === 'question' ? 'question' : (r && (r.kind || r.type)) === 'permission' ? 'permission' : (questionsOf(r).length ? 'question' : 'permission'); }
  function answersAsk(r) { return kindOf(r) === 'elicitation' || kindOf(r) === 'question'; }  // 사용자가 값을 골라 답하는 요청(질문·MCP 질문)
  function questionsOf(r) {
    if (!r) return [];
    var q = r.questions || (r.toolInput && r.toolInput.questions) || (r.tool_input && r.tool_input.questions) || (r.input && r.input.questions);
    return Array.isArray(q) ? q : [];
  }
  function runningSubagents(s) { return (s.subagents || []).filter(function (a) { return a && a.state === 'running'; }); }
  function subagentSummary(s) { var n = runningSubagents(s).length; return n ? ' · 서브에이전트 ' + n + '개 실행 중' : ''; }
  function sideData() {
    var todo = [], run = [], idle = [], blocked = [], errs = [];
    var turnOf = {};  // 내 차례 항목은 BHLogic.turnItems 한 곳에서 정한다(띠·알림·레일·홈 타일이 같은 목록을 쓴다)
    var all = scopedSessions();  // Post 는 고른 프로젝트의 세션만(#1070). Sauce 는 모든 세션 그대로
    window.BHLogic.turnItems(all, openIds).forEach(function (it) { (turnOf[it.s.id] = turnOf[it.s.id] || []).push(it); });
    all.forEach(function (s) {
      var g = turnOf[s.id] ? 'todo' : groupOf(s) === 'todo' ? 'idle' : groupOf(s), sub = s.branch || baseName(s.cwd) || '';
      var title = s.title || baseName(s.cwd) || '이름 없는 세션';
      var bk = window.BHLogic.blockOf(s);  // 훅이 막아 아직 안 풀린 세션은 내 차례와 따로 센다(#790)
      var an = apiNote(s);
      if (!bk && an && an.sideTone === 'err') errs.push({ sname: title, sid: s.id, href: '/s/' + encodeURIComponent(s.id), side: an.side, t: s.updatedAt, it: (s.apiIssue && s.apiIssue.t) || (s.rateLimit && s.rateLimit.t) || 0,
        ik: an.kind + ':' + ((s.apiIssue && s.apiIssue.status) || (s.rateLimit && s.rateLimit.status) || '') });  // 받은 때를 모르면 종류·상태로 다시 생긴 오류를 구별한다
      if (!bk && an && an.side && g !== 'todo') {
        (g === 'running' ? run : idle).push({ href: '/s/' + encodeURIComponent(s.id), title: title, sub: an.side, t: s.updatedAt });
      } else if (bk) {
        blocked.push({ sname: title, sid: s.id, href: '/s/' + encodeURIComponent(s.id), kind: bk.kind, t: s.updatedAt, bt: bk.t || 0 });
      } else if (g === 'todo') {
        turnOf[s.id].forEach(function (it) {
          if (it.kind === 'fix') {  // 시안 G-24: 검사 실패한 내 PR 을 고칠 차례
            todo.push({ sname: title, sid: s.id, href: '/s/' + encodeURIComponent(s.id), verb: 'PR 고치기', title: title, sub: sub, t: s.updatedAt, fix: true });
            return;
          }
          if (it.kind === 'turn') {  // 시안 G-11: 작업 브랜치에 올릴 변경이 있는 세션(deliver 차례)
            todo.push({ sname: title, sid: s.id, href: '/s/' + encodeURIComponent(s.id), verb: skillLabel(s.turnSkill), title: title, sub: sub, t: s.updatedAt });
            return;
          }
          var r = requests.get(it.rid);
          todo.push({ sname: title, sid: s.id, rid: it.rid, href: '/r/' + encodeURIComponent(it.rid), verb: !r ? '요청 확인하기' : answersAsk(r) ? '답하기' : isPlan(r) ? '계획 확인하기' : '승인하기', title: requestTitle(r), sub: title, t: s.updatedAt });
        });
      } else if (g === 'running') {
        run.push({ href: '/s/' + encodeURIComponent(s.id), title: title, sub: (s.currentAction ? window.BHLogic.plainAction(s.currentAction, skillLabel) : (s.currentSkill ? skillLabel(s.currentSkill) : '작업 중')) + subagentSummary(s), t: s.updatedAt });
      } else {
        idle.push({ href: '/s/' + encodeURIComponent(s.id), title: title, sub: s.status === 'ended' ? '끝난 세션' : sub, t: s.updatedAt });
      }
    });
    // J10: Cozy Office 는 내 차례를 홈 덱(post-home.js deckItems)과 같은 순서(세션이 오래 기다린 순)로 둔다 — 말풍선·알림 창 1/N·띠의 첫 항목이 덱 1/N 과 같게.
    // 한 세션의 요청 여럿은 받은 순서 그대로(같은 값이면 원래 순서). Sauce 는 전처럼 목록 순서
    if (isPostTheme()) todo = todo.map(function (x, i) { return [x, i]; }).sort(function (a, b) { return ((a[0].t || 0) - (b[0].t || 0)) || a[1] - b[1]; }).map(function (p) { return p[0]; });
    return { todo: todo, run: run, idle: idle, blocked: blocked, errs: errs };
  }
  var annEl = null, headEl = null;
  function sessionTitle(s) { return s.title || baseName(s.cwd) || '이름 없는 세션'; }
  function sortedSessions() {
    var arr = scopedSessions();
    arr.sort(function (a, b) { return window.BHLogic.sessionOrder(a, b, openIds); });  // 묶음 안에서는 시작 시각으로 고정(#1027 D-6)
    return arr;
  }
  /* Post 프로젝트 거르기(#1070). 세션 목록·오늘 화면·알림·파이프라인·산출물이 같은 거른 목록(scopedSessions)을 써서 숫자가 서로 어긋나지 않는다.
     저장소 판정은 서버 /api/repos(git 공통 폴더 — 같은 저장소의 worktree 는 한 프로젝트), 거르는 규칙은 post-logic.js projectView.
     고른 프로젝트는 이 브라우저(localStorage bh-post-project: {path} 또는 {all: true})에 두고, 고른 적이 없으면 서버가 기억한 마지막 폴더다.
     판정을 못 읽었거나 마지막 폴더가 저장소가 아니면 거르지 않는다. Sauce 는 거르지 않는다(scopedSessions 가 모든 세션을 그대로 돌려준다). */
  var repos = { folders: null, last: '', sig: null, busy: false, tried: false, again: 0, gen: 0 }, PROJECT_KEY = 'bh-post-project', projectWant;
  try { projectWant = JSON.parse(localStorage.getItem(PROJECT_KEY) || 'null'); } catch (e) { projectWant = null; }
  function setProject(v) {
    projectWant = v;
    try { localStorage.setItem(PROJECT_KEY, JSON.stringify(v)); } catch (e) { console.warn('고른 프로젝트를 브라우저에 남기지 못했어(localStorage) — 새로 고치면 마지막 폴더로 돌아가', e); }
    scheduleSide(); if (view && view.onData) view.onData();
  }
  function repoOf(path) { var f = repos.folders && path ? repos.folders[path] : null; return f && f.state === 'yes' ? f : null; }
  // 지금 보는 프로젝트 { path, key, name, top }, 모든 저장소를 보면 null
  function postProject() {
    var w = projectWant && typeof projectWant === 'object' ? projectWant : null;
    if (w && w.all) return null;
    var path = w && repoOf(w.path) ? w.path : repos.last, f = repoOf(path);
    return f ? { path: path, key: f.key, name: f.name, top: f.top } : null;
  }
  function projectScope() {
    var all = Array.from(sessions.values());
    return isPostTheme() && window.BHPostLogic ? window.BHPostLogic.projectView(all, repos.folders, postProject()) : { list: all, tag: {} };
  }
  function scopedSessions() { return projectScope().list; }
  function inProject(s) { return !isPostTheme() || !window.BHPostLogic || window.BHPostLogic.projectView([s], repos.folders, postProject()).list.length > 0; }
  /* 팀 기록 칸을 고른 프로젝트로 거를 때(J11): 기록 저장소의 폴더(trouble.py collect 의 root, realpath)가 고른 저장소인가.
     판정받은 폴더의 맨 위 폴더(top)와 같거나 그 안이면 그 폴더의 저장소로 본다. Sauce·모든 저장소면 null, 판정 전이면 'wait' */
  function troubleScope() {
    if (!isPostTheme() || !window.BHPostLogic || (projectWant && projectWant.all)) return null;
    if (!repos.tried) return 'wait';
    var pj = postProject();
    if (!pj) return null;
    return { key: pj.key, has: function (root) {
      root = String(root || '');
      var best = null;
      Object.keys(repos.folders || {}).forEach(function (p) {
        var f = repos.folders[p], t = f && f.state === 'yes' ? String(f.top || '') : '';
        if (t && (root === t || root.indexOf(t + '/') === 0 || root.indexOf(t + '\\') === 0) && (!best || t.length > best.top.length)) best = f;
      });
      return !!best && best.key === pj.key;
    } };
  }
  // 세션 줄에 붙일 작은 표(같은 저장소의 다른 폴더 이름, git 저장소 아님, 저장소 확인 못 함). 붙일 게 없으면 null
  var tagTipEl = null, tagTipTimer = null, tagTipAnchor = null;
  function hideTagTip() {
    clearTimeout(tagTipTimer);
    if (tagTipEl && tagTipEl.parentNode) tagTipEl.parentNode.removeChild(tagTipEl);
    tagTipEl = null; tagTipAnchor = null;
  }
  // 잘린 저장소 칩의 전체 이름(L2): 300ms 뒤, 남색 카드 토큰 바탕 + 크림 글자. 칩 overflow 에 잘리지 않게 body 에 띄운다
  function showTagTip(el) {
    hideTagTip();
    var text = el.getAttribute('title');
    if (!text) return;
    var tip = h('span', { class: 'po-tip', role: 'tooltip', text: text });
    document.body.appendChild(tip);
    var r = el.getBoundingClientRect(), tr = tip.getBoundingClientRect(), W = window.innerWidth || 0;
    tip.style.left = Math.max(4, Math.min(r.left, W - tr.width - 4)) + 'px';
    tip.style.top = (r.bottom + 4) + 'px';
    tagTipEl = tip; tagTipAnchor = el;
  }
  function projectTagEl(s, tags) {
    var t = (tags || projectScope().tag)[s.id];
    if (!t) return null;
    var el = h('small', { class: 'po-ptag po-ptag-' + t.kind, title: t.kind === 'folder' ? '같은 저장소의 다른 폴더 · ' + t.text : t.text, text: t.text });
    function arm() {
      hideTagTip();
      tagTipTimer = setTimeout(function () { if (el.scrollWidth > el.clientWidth + 1) showTagTip(el); }, 300);
    }
    el.addEventListener('mouseenter', arm);
    el.addEventListener('mouseleave', hideTagTip);
    // 칩(<small>)은 초점을 받지 않으므로, 초점이 가는 줄 링크(<a>)의 focusin/focusout 으로 툴팁을 띄운다(L2).
    // 이 칸은 아직 줄 링크 안에 붙기 전에 만들어지므로, 붙은 다음(다음 틱)에 다시 찾는다
    function bindRow() {
      var row = el.closest ? el.closest('a') : null;
      if (!row) return false;
      row.addEventListener('focusin', arm);
      row.addEventListener('focusout', hideTagTip);
      return true;
    }
    if (!bindRow()) setTimeout(bindRow, 0);
    return el;
  }
  // 세션 폴더가 바뀌었을 때만 서버에 다시 묻는다. 못 읽으면 거르지 않고(모든 세션을 보인다) 30초 뒤, 판정 못 한 폴더가 있으면 60초 뒤 다시 묻는다
  function ensureRepos() {
    if (!isPostTheme() || repos.busy || !loadedOnce) return;
    var seen = {}, cwds = [];
    sessions.forEach(function (s) { if (s.cwd && !seen[s.cwd]) { seen[s.cwd] = 1; cwds.push(s.cwd); } });
    var sig = cwds.sort().join('\n');
    if (sig === repos.sig) return;
    repos.busy = true;
    var gen = repos.gen;  // 받는 동안 다시 받으라고 했으면(gen 이 바뀜) 이 응답으로 끝내지 않는다
    api('GET', '/api/repos').then(function (d) {
      repos.folders = (d && d.folders) || {}; repos.last = (d && d.last) || ''; repos.sig = gen === repos.gen ? sig : null;
      var unsure = Object.keys(repos.folders).some(function (p) { return repos.folders[p] && repos.folders[p].state !== 'yes'; });
      clearTimeout(repos.again);  // 저장소 아님·확인 못 함은 고쳐질 수 있다(git init, 잠깐 없던 폴더, git 시간 초과) — 그대로 두지 않고 다시 묻는다
      if (unsure) repos.again = setTimeout(function () { repos.sig = null; scheduleSide(); }, 60000);
    }, function () {
      repos.sig = gen === repos.gen ? sig : null; setTimeout(function () { repos.sig = null; scheduleSide(); }, 30000);
    }).then(function () { repos.busy = false; repos.tried = true; flushNotify(false); if (notifyHeld.length) ensureRepos(); scheduleSide(); if (view && view.onData) view.onData(); });
  }
  /* Cozy Office 팀 배정(J15 나머지): 갈래 없는 세션이 앉을 팀은 그 폴더 요구사항 판(/api/pipeline — 브랜치 이슈의 DEV 번호·SRS 다음 단계·Spec·PR)으로 정한다(post-logic.js reqBasisOf).
     근거가 쓴 갈래 스킬보다 먼저라(9회차 ④) 갈래 스킬을 쓴 세션도 `{type}/{이슈번호}-…` 브랜치에 있으면 그 폴더를 묻는다. 폴더마다 2분 기억하되, 브랜치가 바뀌면 바로, 그 이슈가 판에 아직 없으면(방금 만든 이슈) 20초 뒤 다시 묻는다
     (서버도 저장소마다 60초 기억). 기억은 폴더+브랜치마다(같은 폴더에 브랜치가 다른 세션이 있어도 번갈아 다시 묻지 않게). 못 읽었으면(unknown) 앞서 읽은 판을 그대로 쓴다. Sauce 는 묻지 않는다. */
  var reqs = { data: {}, at: {}, busy: {}, hooked: false }, REQS_MS = 120000, REQS_MISS_MS = 20000;
  function ensureReqs() {
    if (!isPostTheme() || !loadedOnce || !window.BHPostLogic) return;
    var PL = window.BHPostLogic, now = Date.now();
    if (!reqs.hooked) { reqs.hooked = true; PL.useReqs(function (cwd) { return reqs.data[cwd] || null; }); }
    sessions.forEach(function (s) {
      var cwd = s.cwd, br = String(s.branch || ''), m = /^[a-z]+\/(\d+)-/.exec(br);
      if (!cwd || !m || reqs.busy[cwd]) return;  // 콘솔 갈래 세션도 묻는다: 팀은 갈래로 정하지만 세션 화면 번호 칸(teamCells)이 이 판의 브랜치 이슈 번호를 쓴다(데이터를 채운 점검 S2)
      var d = reqs.data[cwd], key = cwd + '|' + br, miss = d && d.state === 'yes' && d.issues && d.issues.state === 'ok' && !(d.issues.byIssue || {})[m[1]];
      if (now - (reqs.at[key] || 0) < (miss ? REQS_MISS_MS : REQS_MS)) return;
      reqs.busy[cwd] = true;
      api('GET', '/api/pipeline?cwd=' + encodeURIComponent(cwd)).then(function (got) {
        var was = JSON.stringify(reqs.data[cwd] || null);
        if (got && got.state !== 'unknown') reqs.data[cwd] = got;  // 다시 읽는 중(loading)이어도 이전 판은 쓴다. 못 읽음은 앞 판을 덮지 않는다
        reqs.at[key] = got && got.loading ? now - REQS_MS + 2000 : now;  // 서버가 읽는 중이면 2초 뒤 다시 묻는다
        if (got && got.loading) setTimeout(scheduleSide, 2100);
        return was !== JSON.stringify(reqs.data[cwd] || null);
      }).catch(function () { reqs.at[key] = now; return false; }).then(function (changed) {
        reqs.busy[cwd] = false;
        if (changed) { scheduleSide(); if (view && view.onData) view.onData(); }
      });
    });
  }
  function onProjectPick(e) {
    var v = e.target && e.target.value;
    if (v === '*') { setProject({ all: true }); return; }
    var c = projectChoices().filter(function (x) { return x.key === v; })[0];
    if (c) setProject({ path: c.path });
  }
  // 고를 수 있는 프로젝트: 판정된 저장소마다 하나, 대표 폴더는 마지막 폴더 → 최근 폴더 → 세션 폴더 순으로 처음 본 것
  function projectChoices() {
    var by = {}, out = [];
    function add(p) { var f = repoOf(p); if (!f || by[f.key]) return; by[f.key] = { path: p, key: f.key, name: f.name }; out.push(by[f.key]); }
    if (repos.last) add(repos.last);
    Object.keys(repos.folders || {}).forEach(add);
    var names = {};
    out.forEach(function (c) { names[c.name] = (names[c.name] || 0) + 1; });
    out.forEach(function (c) { c.label = names[c.name] > 1 ? c.name + ' (' + folderLabel(c.path) + ')' : c.name; });
    return out;
  }
  var comboBox = UI.ComboBox;  // 직접 그린 고르기 칸(R14~R17)은 ui.js 부품(ComboBox)에 있다
  function projectPicker() {
    var cs = repos.folders ? projectChoices() : [];
    if (!cs.length) return null;
    var cur = postProject(), curKey = cur ? cur.key : '*';
    var opts = cs.map(function (c) { return { value: c.key, text: c.label }; });
    opts.push({ value: '*', text: '모든 저장소' });
    if (!opts.some(function (o) { return o.value === curKey; })) curKey = '*';
    return comboBox({ id: 'project', value: curKey, options: opts, size: 'sm',
      ariaLabel: '보는 프로젝트 · 바꾸면 세션 목록과 오늘 화면이 그 프로젝트로 바뀌어요', title: '보는 프로젝트',
      onChange: function (v) { onProjectPick({ target: { value: v } }); } });
  }
  function firstPending(s) {
    var ids = s.pendingRequestIds || [];
    for (var i = 0; i < ids.length; i++) {
      var r = requests.get(ids[i]);
      if (!(r && r.status && r.status !== 'pending')) return { rid: ids[i], r: r };
    }
    return null;
  }
  function planPending(s) { var p = firstPending(s); return !!(p && isPlan(p.r)); }  // 첫 대기 요청이 계획 확인인가
  // API 오류·재시도·사용 한도 안내(#865, api-notice.js). 훅 막힘과 원인이 달라 따로 본다
  function apiNote(s) { return window.BHApiNotice ? window.BHApiNotice.notice(s) : null; }
  /* 세션 한 줄 상태. 내 차례면 tone 이 attn 이다. */
  function sideStatus(s) {
    var g = groupOf(s), L = window.BHLogic, bk = L.blockOf(s), an = apiNote(s);
    if (bk) return bk.kind === 'cannot_check' ? { tone: 'unk', text: '? 확인 못 함 · 검사 결과 없음' } : { tone: 'fail', text: '✕ 막힘 · 고친 뒤 이어서' };
    if (an && an.side) return { tone: an.sideTone, text: an.side };  // 오류로 끝난 세션을 '끝난 세션'·'쉬는 중' 으로 뭉개지 않는다
    // 시안 G-24: PR 검사가 실패한 세션(AI 가 일하는 중이 아닐 때)은 "고쳐야 함 · PR #n". 내 차례 세션이면 tone 은 그대로 attn.
    if (g !== 'running' && s.status !== 'ended' && L.prNeedsFix(s) && !firstPending(s)) return { tone: g === 'todo' ? 'attn' : '', fix: true, text: '고쳐야 함 · PR #' + s.flowPr.number };
    if (g === 'todo') {
      var p = firstPending(s);
      var flowVerb = !p && isPostTheme() && window.BHPostLogic ? window.BHPostLogic.turnVerb(s, L) : null;  // Post: 구현 단계면 "내 차례 · 구현"
      var verb = p ? (!p.r ? '요청 확인하기' : answersAsk(p.r) ? '답하기' : isPlan(p.r) ? '계획 확인하기' : '승인하기') : flowVerb || (s.turnSkill === 'deliver' ? skillLabel(s.turnSkill) : '확인하기');
      return { tone: 'attn', text: '답 기다림 · ' + verb };
    }
    var ph = window.BHLogic.phaseSide(s);  // 승인 기다림 · PR #n / 끝 · PR #n 합쳐짐(내 차례로 세지 않는다)
    if (ph && g !== 'running') return { tone: '', text: ph };
    if (s.status === 'ended') return { tone: '', text: '끝난 세션' };
    if (g === 'running') return { tone: '', text: (s.currentAction ? window.BHLogic.plainAction(s.currentAction, skillLabel) : (s.currentSkill ? skillLabel(s.currentSkill) : '일하는 중')) + subagentSummary(s) };
    return { tone: '', text: '쉬는 중' };
  }
  /* 답을 기다리는 세션 안에서의 역할 색(Post [data-color-role]): 승인·계획 확인은 경고('warn'), PR 검사 실패는 오류('err'), 질문·답 필요는 알림('' = 기본).
     알림 말풍선(notice-logic.js kindMeta)·홈 덱(post-home.js toneOf)과 같은 배정이라, 같은 일이 자리마다 다른 색으로 보이지 않는다. */
  function turnTone(s) {
    if (!s) return '';
    var p = firstPending(s);
    if (p) return p.r && !answersAsk(p.r) ? 'warn' : '';
    return groupOf(s) !== 'running' && s.status !== 'ended' && !window.BHLogic.blockOf(s) && window.BHLogic.prNeedsFix(s) ? 'err' : '';
  }
  /* 맨 위 띠: 내 차례(대기 중인 질문·승인, 답을 기다리는 세션)가 있을 때만 있다. */
  function renderAnn(d) {  // 새 모양을 따로 만들고 보이는 띠에는 달라진 곳만 반영한다(#793)
    var box = h('div');
    buildAnn(d, box);
    patchChildren(annEl, Array.prototype.slice.call(box.childNodes));
  }
  function buildAnn(d, annEl) {
    if (d.todo.length) {
      var first = d.todo[0];
      annEl.appendChild(link(first.href, { class: 'ann', role: 'status' },
        h('span', { text: '답 기다림 ' + d.todo.length + '건 · ' + (first.fix ? '“' + first.sname + '” PR 의 검사 실패를 고쳐야 해요' : '“' + first.sname + '” 세션이 답을 기다려요') })));  // 제목에 조사가 바로 붙지 않게 따옴표와 "세션"
    }
    // 막힘·확인 못 함은 내 차례 건수에 넣지 않고 따로 알린다(#790). 시안 G-16: 둘을 합쳐 초록 띠 한 줄 "막힌 일 1건 · 확인 못 함 1건".
    // 막힘과 확인 못 함은 서로 다른 말이라 한 줄 안에서도 각각 센다(검사를 못 한 것을 막힘으로 뭉개지 않는다).
    var blockedAll = d.blocked || [];
    var nBlocked = blockedAll.filter(function (b) { return b.kind === 'blocked'; }), nCannot = blockedAll.filter(function (b) { return b.kind === 'cannot_check'; });
    if (nBlocked.length || nCannot.length) {
      var firstBk = nBlocked[0] || nCannot[0];
      annEl.appendChild(link(firstBk.href, { class: 'ann', role: 'status', 'data-ann': 'blocked', title: '“' + firstBk.sname + '” 세션부터 봐요' },
        h('span', { text: [nBlocked.length ? '막힌 일 ' + nBlocked.length + '건' : '', nCannot.length ? '확인 못 함 ' + nCannot.length + '건' : ''].filter(Boolean).join(' · ') })));
    }
    // API 오류(로그인·한도·서버 오류)는 훅 막힘과 다른 원인이라 따로 한 줄(#865)
    if ((d.errs || []).length) {
      annEl.appendChild(link(d.errs[0].href, { class: 'ann note', role: 'status', 'data-ann': 'api' },
        h('span', { text: '⚠ 오류 ' + d.errs.length + '건 · “' + d.errs[0].sname + '” 세션: ' + d.errs[0].side.replace(/^⚠\s*(오류 · )?/, '') })));
    }
    // 시안 G-12: 합쳐진 갈래의 세션 화면을 보는 동안은 초록 띠 "PR #n이 합쳐졌어 — 다음은 …"
    if (route && route.name === 'session') {
      var cs = sessions.get(route.id), band = cs ? window.BHLogic.finishedBand(cs, isPostTheme()) : '';
      if (band) annEl.appendChild(link('/s/' + encodeURIComponent(cs.id), { class: 'ann', role: 'status', 'data-ann': 'merged' }, h('span', { text: band })));
    }
    // 막지 않는 문제(하네스 새 판)는 홈을 그대로 열고 띠 한 줄로만 알린다. 내 차례 띠와 같이 있으면 둘 다 보인다.
    if (startData && startData.newVersion) {
      annEl.appendChild(link('/settings', { class: 'ann note', role: 'status' },
        h('span', { text: '하네스 새 버전 ' + startData.newVersion + '이 있어요. 터미널에서 /harness:update 를 실행해 주세요' })));
    }
  }

  /* ---------- 알림 말풍선 · 팝업 · 계정 한도(#1016) ----------
     헤더 오른쪽 알림 단추(종)에서 꼬리가 나온 말풍선으로 가장 급한 알림 한 줄을 띄우고, 누르면 팝업이 열려 버튼으로 바로 답한다.
     알림의 출처는 홈 띠(buildAnn)와 같은 sideData 라 같은 알림이 두 군데 겹치지 않게 띠는 감춘다(.ann-slot[data-bubble]).
     patchChildren 이 머리줄의 옛 노드와 그 이벤트 핸들러를 남기므로, 여기 핸들러는 닫힌 값이 아니라 모듈 상태만 읽는다. */
  var curNotices = [], bubbleItem = null, dismissed = readDismissed();
  var limits = { windows: [], failed: false, at: 0, busy: false };
  function readDismissed() {
    var out = {};
    try { (JSON.parse(sessionStorage.getItem('bh-nb-dismissed') || '[]') || []).forEach(function (id) { if (typeof id === 'string') out[id] = true; }); } catch (e) { console.warn('닫은 알림 표시를 읽지 못했어(sessionStorage) — 닫은 알림이 다시 보일 수 있어', e); }
    return out;
  }
  function writeDismissed() {
    try { sessionStorage.setItem('bh-nb-dismissed', JSON.stringify(Object.keys(dismissed).slice(-100))); } catch (e) { console.warn('닫은 알림을 브라우저에 남기지 못했어(sessionStorage) — 새로고침하면 다시 보일 수 있어', e); }
  }
  /* 알림 목록, 급한 순서: 답을 기다리는 일(질문·승인·계획·답 필요·PR 고치기) → 막힘·확인 못 함 → API 오류 → 합쳐짐 → 하네스 새 판. 홈 띠와 같은 순서다.
     항목마다 종류(kind)·역할 색(tone)·이름표(word)·한 줄 내용(text)을 싣는다(notice-logic.js kindMeta). line 은 "이름표 · 내용 외 N건" 한 줄이다. */
  function buildNotices(d) {
    var items = [], N = window.BHNotice;
    function add(it) { var m = N ? N.kindMeta(it.kind) : { tone: 'info', word: '알림', icon: 'bell' }; it.tone = m.tone; it.word = m.word; it.icon = m.icon; items.push(it); }
    /* 나를 찾는 일(답을 기다리는 일 · 막힘 · 확인 못 함). Sauce 는 답을 기다리는 일 다음에 막힘·확인 못 함. Cozy Office 는 오늘 화면의 덱·장면과 같은 순서로 섞는다:
       가장 오래 기다린 사람부터(post-home.js deckItems, 번들 group(list, 'ask')) — 말풍선·알림 창 1/N 의 첫 항목이 덱 맨 위 카드·장면의 메모와 같은 사람이게. */
    var asks = [], seatOf = {};
    if (isPostTheme()) sortedSessions().forEach(function (s, i) { seatOf[s.id] = i; });  // 같은 시각이면 장면 목록 순서(덱과 같은 기준)
    function ask(t, it) { asks.push({ t: t, seat: seatOf[it.sid] == null ? 1e9 : seatOf[it.sid], it: it }); }
    d.todo.forEach(function (x) {
      var r = x.rid ? requests.get(x.rid) : null;
      var kind = x.rid ? (!r ? 'req' : isPlan(r) ? 'plan' : kindOf(r) === 'elicitation' ? 'elicit' : kindOf(r) === 'question' ? 'question' : 'perm') : x.fix ? 'fix' : 'turn';
      var title = x.rid ? x.title : x.fix ? '“' + x.sname + '” PR 의 검사가 실패했어요' : '“' + x.sname + '” 세션이 답을 기다려요';
      ask(x.t, { id: x.rid ? 'req:' + x.rid : (x.fix ? 'fix:' : 'turn:') + x.sid, kind: kind, rid: x.rid || '', sid: x.sid, href: x.href, sname: x.sname, title: title,
        text: x.rid ? (kind === 'req' ? x.sname : x.sname + ' · ' + x.title) : x.fix ? x.sname + ' · 고쳐서 다시 푸시해 주세요' : x.sname });
    });
    var bl = d.blocked || [];
    bl.filter(function (b) { return b.kind === 'blocked'; }).concat(bl.filter(function (b) { return b.kind !== 'blocked'; })).forEach(function (b) {
      var blocked = b.kind === 'blocked';
      ask(b.t, { id: 'blk:' + b.sid + ':' + b.kind + ':' + b.bt, kind: blocked ? 'blocked' : 'cannot', sid: b.sid, href: b.href, sname: b.sname,
        title: blocked ? '하네스 검사가 막았어요' : '검사를 하지 못했어요. 통과도 위반도 아니에요', text: b.sname + (blocked ? ' · 고친 뒤 이어서 할 수 있어요' : ' · 통과도 위반도 아니에요') });
    });
    if (isPostTheme() && window.BHPostLogic) asks = window.BHPostLogic.byWait(asks);
    asks.forEach(function (x) { add(x.it); });
    (d.errs || []).forEach(function (e) {
      var al = N ? N.apiLine(String(e.ik || '').split(':')[0]) : '오류가 났어요';
      add({ id: 'api:' + e.sid + ':' + (e.it || e.ik), kind: 'api', sid: e.sid, href: e.href, sname: e.sname, title: al, text: e.sname + ' · ' + al });
    });
    if (route && route.name === 'session') {  // 시안 G-12: 합쳐진 갈래의 세션 화면을 보는 동안만
      var cs = sessions.get(route.id), band = cs ? window.BHLogic.finishedBand(cs, isPostTheme()) : '';
      if (band) add({ id: 'merged:' + cs.id, kind: 'merged', sid: cs.id, href: '/s/' + encodeURIComponent(cs.id), sname: sessionTitle(cs), title: band, text: sessionTitle(cs) });
    }
    if (handoffInfo) {
      var hs = handoffInfo.sid ? sessions.get(handoffInfo.sid) : null;
      add({ id: 'handoff:' + handoffInfo.at, kind: 'handoff', sid: hs ? hs.id : '', href: hs ? '/s/' + encodeURIComponent(hs.id) : '', sname: hs ? sessionTitle(hs) : '',
        title: (handoffInfo.closed ? '콘솔을 닫아 둔 동안' : '콘솔 연결이 끊긴 동안') + ' AI가 Claude Code 화면에서 ' + handoffInfo.n + '번 물었어요', text: 'Claude Code 화면에서 ' + handoffInfo.n + '번 물었어요' });
    }
    if (startData && startData.newVersion) {
      add({ id: 'ver:' + startData.newVersion, kind: 'ver', sid: '', href: '/settings', sname: '', title: '하네스 ' + startData.newVersion + ' 버전이 나왔어요',
        text: startData.newVersion + ' 버전이 나왔어요. 터미널에서 /harness:update 를 실행해 주세요' });
    }
    items.forEach(function (it) { it.line = N ? N.bubbleLine(it, items.length) : it.title; });
    return items;
  }
  function refreshNotices(d) {
    curNotices = buildNotices(d);
    if (loadedOnce && window.BHNotice) {  // 목록을 아직 못 읽었을 땐 정리하지 않는다(닫은 표시가 지워져 다시 뜨는 것을 막는다)
      var kept = window.BHNotice.pruneDismissed(dismissed, curNotices);
      if (Object.keys(kept).length !== Object.keys(dismissed).length) { dismissed = kept; writeDismissed(); }
    }
    bubbleItem = window.BHNotice ? window.BHNotice.pickBubble(curNotices, dismissed) : null;
  }
  function dismissBubble() {
    if (!bubbleItem) return;
    dismissed[bubbleItem.id] = true; writeDismissed();
    bubbleItem = window.BHNotice.pickBubble(curNotices, dismissed);
    renderHead(location.pathname);
    var b = headEl && headEl.querySelector('.nb-btn');
    if (b) b.focus();  // 닫은 ✕ 가 사라지니 초점을 알림 단추로 옮긴다
  }
  document.addEventListener('keydown', function (e) {  // 말풍선(또는 알림 단추)에 초점이 있을 때 Esc 로 접는다(「나중에 보기」와 같다)
    if (e.key !== 'Escape' || e.defaultPrevented || !bubbleItem || nb.open) return;
    var t = e.target;
    if (t && t.closest && t.closest('.nb-host')) { e.preventDefault(); dismissBubble(); }
  });
  /* 헤더 오른쪽 알림 단추 + 말풍선. 말풍선 자리(role=status)는 늘 두고 내용만 바꿔야 읽어 준다.
     말풍선을 누르면 그 알림이 팝업으로 열린다. 옆 단추(Sauce ✕ · Post 「나중에」)는 그 알림을 말풍선에서만 접는다(dismissBubble):
     알림 목록에는 남고(단추의 점·건수도 그대로), 다음 알림이 있으면 그게 뜨며, 이 탭을 닫으면 잊는다(sessionStorage). 지우거나 읽음으로 바꾸지 않는다.
     Post 는 종류의 역할 색(data-color-role) · 아이콘 · 이름표 · 남은 건수 · › 를 그린 버튼 모양이다(theme-post.css 「알림 말풍선」). */
  var NB_LATER = '말풍선에서만 접어요. 알림 목록(종 버튼)에는 남아 있어요';
  function noticeHost() {
    var n = curNotices.length, it = bubbleItem, post = isPostTheme(), top = curNotices[0];
    var open = function (e) { openNotices(bubbleItem && bubbleItem.id, headEl.querySelector('.nb-btn') || e.currentTarget); };
    var btnName = n ? '알림 ' + n + '건 열기' : '알림 열기';
    var btn = IconButton({ icon: 'bell', label: btnName, size: 40, legacy: 'nb-btn', attrs: { 'aria-haspopup': 'dialog' },
      onClick: function (e) { openNotices(null, e.currentTarget); },
      children: n ? h('i', { class: 'nb-dot', 'aria-hidden': 'true', 'data-color-role': top.tone, 'data-count': post ? (n > 99 ? '99+' : String(n)) : null }) : null });  // 건수는 ::after 로 그려 단추에 글자가 남지 않게(아이콘 단추)
    var bub;
    if (it && post) {
      // 알림이 모두 몇 건인지는 바로 옆 알림 단추의 숫자 한 곳에만 있다. 전에는 말풍선에도 「+N」(= 그 수 − 1, 「나중에」 로 접은 알림까지 셈)이 나란히 있었다
      bub = NoticeBubble({ legacy: 'nb-bubble', role: it.tone, kind: it.kind, mainLegacy: 'nb-say', mainAttrs: { title: it.word + (it.text ? ' · ' + it.text : '') + ' · 눌러서 열기' }, onOpen: open,
        mainKids: [h('i', { class: 'nb-ic', 'aria-hidden': 'true' }, icon(it.icon, 14)), h('b', { class: 'nb-kind', text: it.word }), it.text ? h('span', { class: 'nb-line', text: it.text }) : null,
          h('i', { class: 'nb-go', 'aria-hidden': 'true' }, icon('chev', 14))],
        closeLegacy: 'nb-x', closeText: '닫기', closeLabel: '이 알림 나중에 보기: ' + NB_LATER, closeTitle: NB_LATER, onClose: dismissBubble });
    } else if (it) {
      bub = NoticeBubble({ legacy: 'nb-bubble', role: it.tone, kind: it.kind, mainLegacy: 'nb-say', mainAttrs: { title: it.line }, onOpen: open, mainKids: [h('span', { text: it.line })],
        closeLegacy: 'nb-x', closeLabel: '이 알림 나중에 보기: ' + NB_LATER, closeTitle: NB_LATER, onClose: dismissBubble });
    } else bub = NoticeBubble({ legacy: 'nb-bubble', hidden: true });
    return h('span', { class: 'nb-host' }, btn, bub);
  }
  function limitEl() {
    var lv = window.BHNotice.limitView(limits.windows, Date.now(), limits.failed);
    return h('span', { class: 'lim' + (lv.unknown ? ' unk' : ''), role: 'group', title: lv.title, 'aria-label': '계정 사용 한도: ' + lv.text },
      lv.unknown ? h('span', { class: 'lim-i unk', text: lv.text }) : lv.chips.map(function (c) { return h('span', { class: 'lim-i' + (c.tone ? ' ' + c.tone : '') + (c.stale ? ' stale' : ''), text: c.text }); }));
  }
  var LIMITS_GAP_MS = 20000;
  function loadLimits(force) {
    if (limits.busy || (!force && Date.now() - limits.at < LIMITS_GAP_MS)) return;
    limits.busy = true; limits.at = Date.now();
    api('GET', '/api/account-limits').then(function (d) {
      limits.windows = d && Array.isArray(d.windows) ? d.windows : []; limits.failed = false;
    }, function () { limits.windows = []; limits.failed = true; }).then(function () { limits.busy = false; if (headEl) renderHead(location.pathname); if (view && view.onLimits) view.onLimits(); });
  }

  /* 팝업(#1016): 알림 한 건씩 보고 버튼으로 바로 답한다. 승인·질문은 승인 화면(requestView)과 같은 API 를 부른다. */
  /* flashFor/errFor: 응답 결과 안내는 그 응답을 보낸 알림에만 붙는다. own: 내가 답해서 목록에서 사라진 알림 id(→ 말없이 다음으로).
     gone: 다른 곳에서 처리돼 사라진 알림을 보고 있을 때(잠깐 단추를 막고 안내한 뒤 다음으로). shownId: 지금 그려 둔 알림 id. */
  var nb = { open: false, id: null, idx: 0, err: '', errFor: '', flash: '', flashFor: '', busy: false, picked: {}, own: '', gone: false, goneTimer: null, shownId: null, back: null, dlg: null, dialog: null, opener: null };
  var GONE_LOCK_MS = 1000;
  function openNotices(id, opener) {
    closeNotices(true);
    nb.open = true; nb.id = id || (curNotices[0] && curNotices[0].id) || null; nb.err = ''; nb.errFor = ''; nb.flash = ''; nb.flashFor = ''; nb.busy = false; nb.picked = {}; nb.own = ''; nb.gone = false; nb.shownId = null; nb.opener = opener || null;
    // 키보드 약속은 UI.Dialog 가 맡는다(R-DIALOG-1): 처음 초점은 제목(Enter 한 번에 승인되지 않게), Tab 가둠, 뒤 화면 inert, Esc·바깥 클릭 닫기. 안은 drawNotice 가 그린다(bare)
    nb.dialog = UI.Dialog({ bare: true, titleId: 'nb-h', legacy: 'nb-dialog', backLegacy: 'nb-back', dirty: function () { return false; },
      opener: function () { return (headEl && headEl.querySelector('.nb-btn')) || nb.opener; },  // 연 곳으로 초점을 돌려준다
      onClose: function () { closeNotices(true); } });
    nb.dlg = nb.dialog.panel; nb.back = nb.dialog.el;
    drawNotice();
    nb.dialog.open();
  }
  function closeNotices(quiet) {
    if (!nb.open) return;
    nb.open = false;
    clearTimeout(nb.goneTimer); nb.gone = false;
    var d = nb.dialog;
    nb.dialog = nb.back = nb.dlg = null;
    if (d) d.close(!!quiet);  // quiet 가 아니면 연 곳으로 초점이 돌아간다
  }
  function nbMove(step) {
    var n = curNotices.length; if (n < 2 || nb.busy || nb.gone) return;  // 답을 보내는 동안·잠긴 동안은 넘기지 않는다
    nb.idx = (nb.idx + step + n) % n; nb.id = curNotices[nb.idx].id; nb.flash = ''; nb.flashFor = ''; drawNotice();
  }
  /* variant: 'primary' | 'secondary' | 'success', legacy: Sauce 가 쓰던 옛 class. 같은 그룹 안 크기는 같게 모두 md 다(Sauce 는 legacy 의 sm 으로 작게 그린다). */
  function nbLink(href, text, variant, k, legacy) { return Button({ href: href, variant: variant || 'primary', legacy: legacy || 'pill dark', text: text, attrs: { 'data-k': k || 'open' }, onClick: function (e) { closeNotices(true); onLinkClick(e); } }); }
  function nbActs(list) { return ButtonGroup({ legacy: 'acts', children: list }); }
  function nbAnswer(it, body, done) {
    if (nb.busy || nb.gone) return;
    nb.busy = true; nb.err = ''; nb.errFor = ''; nb.flash = ''; nb.flashFor = ''; drawNotice();
    api('POST', '/api/requests/' + encodeURIComponent(it.rid) + '/answer', body).then(function () {
      var r = requests.get(it.rid);
      if (r) requests.set(it.rid, Object.assign({}, r, { status: 'answered' }));
      nb.flash = done; nb.flashFor = it.id; nb.own = it.id; nb.picked = {};
    }, function (e) {
      nb.errFor = it.id;
      if (e.status === 404 || e.status === 409 || e.status === 410) { nb.err = '이미 처리됐거나 닫힌 요청이에요. 목록을 다시 확인할게요.'; refreshRequest(it.rid); }
      else nb.err = '전달하지 못했어요: ' + e.message;  // 실패하면 닫지 않고 오류를 보인다
    }).then(function () { nb.busy = false; renderSide(); });
  }
  function nbPermBody(it) {
    var r = requests.get(it.rid), box = [];
    if (!r) return [Loading({ text: '요청을 불러오는 중이에요.', legacy: 'sub' }), nbActs([nbLink(it.href, '자세히 보기', 'secondary', 'detail', 'pill line sm')])];
    var input = r.toolInput || r.tool_input || r.input || {}, tool = r.toolName || r.tool_name || '도구', plan = isPlan(r), N = window.BHNotice;
    var verbs = N.permVerbs(r), acts = [];
    function deny() { return Button({ variant: 'secondary', legacy: 'pill line', text: verbs[1], disabled: nb.busy, attrs: { 'data-k': 'deny' }, onClick: function () { nbAnswer(it, { decision: 'deny' }, '하지 말라고 전했어요.'); } }); }
    if (r.risk === 'irreversible') box.push(h('p', { class: 'nb-warn', text: '되돌릴 수 없는 일이라 하네스가 꼭 사람에게 물어봐요.' }));
    if (!N.fitsPopup(r)) {
      /* 팝업에서 내용을 다 보여 줄 수 없는 요청(계획·MCP·파일 쓰기·샌드박스 해제·백그라운드·긴 명령)은 빠른 허락 단추를 두지 않는다.
         무엇을 허락하는지 다 안 보이는 채로 누르게 하지 않고, 전체 화면(/r/<id>)에서 보고 정하게 한다. */
      box.push(Notice({ role: 'info', legacy: 'sub', text: '이 요청은 여기서 내용을 다 보여 줄 수 없어요. 전체 화면에서 확인하고 정해 주세요.' }));
      box[box.length - 1].setAttribute('data-nb-toobig', '1');
      if (!plan) acts.push(deny());
      acts.push(nbLink(it.href, plan ? '계획 보기 · 진행 정하기' : '자세히 보기', 'primary', 'detail', 'pill dark'));
      return box.concat(nbActs(acts));
    }
    var what = String(input.command || input.file_path || input.pattern || input.url || input.query || '');
    if (input.description) box.push(h('p', { class: 'sub', text: MS(str(input.description)) }));
    box.push(h('pre', { class: 'box scroll', tabindex: '0', 'aria-label': tool + ' 입력 전체', text: MS(what) }));
    var sugg = Array.isArray(r.suggestionText) ? r.suggestionText.filter(function (x) { return x; }) : [];
    var canSess = N.canAllowSession(r) && sugg.length > 0;  // 추가될 규칙을 먼저 보여 줄 수 있을 때만 "다시 묻지 않기" 를 둔다(승인 화면과 같다)
    if (canSess) box.push(h('div', { class: 'sugg', role: 'group', 'aria-label': '다시 묻지 않기로 추가되는 규칙' },
      h('p', { class: 'sub', text: '"허용하고 이 세션에서 다시 묻지 않기"를 누르면 다음 규칙이 추가돼요' }),
      h('ul', { class: 'sugg-l' }, sugg.map(function (x) { return h('li', { class: 'mono', text: MS(x) }); }))));
    // 덜 중요한 것 → 주요 동작(허락)이 맨 오른쪽
    acts.push(nbLink(it.href, '자세히 보기', 'secondary', 'detail', 'pill line sm'));
    if (canSess) acts.push(Button({ variant: 'secondary', legacy: 'pill line', text: '허용하고 이 세션에서 다시 묻지 않기', disabled: nb.busy, attrs: { 'data-k': 'allow_session' }, onClick: function () { nbAnswer(it, { decision: 'allow_session' }, '허락했어요. 이 세션에서는 같은 작업을 다시 묻지 않아요.'); } }));
    acts.push(deny(), Button({ variant: r.risk === 'irreversible' ? 'danger' : 'success', legacy: 'pill dark', text: verbs[0], disabled: nb.busy, attrs: { 'data-k': 'allow', 'data-color-role': N.allowRole(r) }, onClick: function () { nbAnswer(it, { decision: 'allow' }, '허락했어요.'); } }));
    return box.concat(nbActs(acts));
  }
  function nbQuestionBody(it) {
    var r = requests.get(it.rid), qs_ = questionsOf(r), N = window.BHNotice;
    if (!qs_.length) return [ErrorState({ text: '질문 내용을 읽지 못했어요.', legacy: 'sub' }), nbActs([nbLink(it.href, '자세히 보기', 'secondary', 'detail', 'pill line sm')])];
    var instant = N.isInstantQuestion(qs_), out = [];
    function ans(i) { return (nb.picked[i] || []).join(', '); }
    qs_.forEach(function (q, i) {
      /* Post: 질문이 하나고 제목이 이미 그 질문이면 같은 줄을 두 번 쓰지 않는다(보기 묶음의 aria-label 이 질문을 말한다). Sauce 는 그대로 */
      if (!(isPostTheme() && qs_.length === 1 && q.question && q.question === it.title)) out.push(h('b', { class: 'nb-q', text: (qs_.length > 1 ? (i + 1) + '/' + qs_.length + ' · ' : '') + (q.question || q.header || '질문이 있어요') }));
      out.push(h('div', { class: 'qo', role: 'group', 'aria-label': q.question || '보기' }, (q.options || []).map(function (o, j) {
        var label = typeof o === 'string' ? o : o.label, on = (nb.picked[i] || []).indexOf(label) >= 0;
        return Option({ legacy: 'qopt', attrs: { 'data-k': 'opt-' + i + '-' + j }, selected: instant ? null : on, disabled: nb.busy, onClick: function () {
          if (instant) { var a = {}; a[q.question] = label; nbAnswer(it, { answers: a }, '세션에 답을 전했어요.'); return; }
          var cur = nb.picked[i] || [], on = cur.indexOf(label) >= 0;  // 머리줄·본문은 달라진 곳만 고치므로 누른 때의 값을 다시 읽는다
          nb.picked[i] = q.multiSelect ? (on ? cur.filter(function (x) { return x !== label; }) : cur.concat(label)) : (on ? [] : [label]);
          drawNotice();
        }, children: [h('span', { class: 't', text: label }), o && o.description ? h('small', { text: o.description }) : null] });
      })));
    });
    var acts = [];
    acts.push(nbLink(it.href, '직접 적어 답하기', instant ? 'secondary' : 'secondary', 'detail', 'pill line sm'));
    if (!instant) acts.push(Button({ variant: 'primary', legacy: 'pill dark', text: '답 보내기', disabled: nb.busy || qs_.some(function (q, i) { return !ans(i); }), attrs: { 'data-k': 'send' }, onClick: function () {
      var a = {}; qs_.forEach(function (q, i) { a[q.question] = ans(i); }); nbAnswer(it, { answers: a }, '세션에 답을 전했어요.');
    } }));
    return out.concat(nbActs(acts));
  }
  function nbBody(it) {
    /* 종류 줄: 말풍선과 같은 이름표·역할 색(data-color-role). Post 는 앞에 종류 아이콘을 그린다(색만으로 전하지 않게 이름표는 늘 글자로 있다). */
    var noSess = it.kind === 'ver' || it.kind === 'merged' || !it.sname;  // 지난 질문(handoff)도 세션이 여럿이면 이름 없이
    var out = [h('span', { class: 'eb nb-eb', 'data-color-role': it.tone },
      isPostTheme() ? h('i', { class: 'nb-ic', 'aria-hidden': 'true' }, icon(it.icon || 'bell', 14)) : null, h('span', { text: (it.kind === 'elicit' ? '연결 도구의 질문' : it.word || '알림') + (noSess ? '' : ' · ' + it.sname) })),
      UI.Title({ tag: 'p', legacy: 'nb-title', text: it.title })];
    if (it.kind === 'perm' || it.kind === 'plan') return out.concat(nbPermBody(it));
    if (it.kind === 'question') return out.concat(nbQuestionBody(it));
    if (it.kind === 'req') return out.concat(Loading({ text: '요청을 불러오는 중이에요.', legacy: 'sub' }), nbActs([nbLink(it.href, '자세히 보기', 'secondary', 'detail', 'pill line sm')]));
    if (it.kind === 'elicit') return out.concat(h('p', { class: 'sub', text: '연결 도구가 값을 물어봤어요. 입력칸이 있어서 전체 화면에서 답해 주세요.' }), nbActs([nbLink(it.href, '답하러 가기', 'primary', 'open', 'pill dark')]));
    if (it.kind === 'handoff') return out.concat(h('p', { class: 'sub', text: '콘솔이 받지 못한 질문은 여기서 답할 수 없어요. 아직 답하지 않았다면 Claude Code 화면에서 답해 주세요.' }),
      nbActs([Button({ variant: 'secondary', legacy: 'pill line', text: '알림 지우기', attrs: { 'data-k': 'clear' }, onClick: function () { handoffInfo = null; renderSide(); } }),
        it.href ? nbLink(it.href, '세션 열기', 'primary', 'open', 'pill dark') : null]));
    var s = it.sid ? sessions.get(it.sid) : null, an = s ? apiNote(s) : null;
    var note = it.kind === 'api' ? (an ? an.body : '세션에서 오류가 났어요.') : it.kind === 'blocked' ? '세션에서 고친 뒤 이어서 하면 돼요.' : it.kind === 'cannot' ? '통과인지 위반인지 알 수 없어요. 세션에서 확인해 주세요.'
      : it.kind === 'turn' ? '답하거나 확인해 주면 이어서 일해요.' : it.kind === 'fix' ? '고쳐서 다시 올려야 다음으로 넘어가요.' : it.kind === 'ver' ? '터미널에서 /harness:update 를 실행해 주세요.' : '';
    if (note) out.push(h('p', { class: 'sub', text: MS(note) }));
    out.push(nbActs([nbLink(it.href, it.kind === 'ver' ? '설정 열기' : '세션 열기', 'primary', 'open', 'pill dark')]));
    return out;
  }
  function drawNotice() {
    if (!nb.open || !nb.dlg) return;
    var items = curNotices, idx = -1, focusK = document.activeElement && document.activeElement.getAttribute ? document.activeElement.getAttribute('data-k') : null;  // 다시 그리기 전에 초점 자리를 적어 둔다
    items.forEach(function (x, i) { if (x.id === nb.id) idx = i; });
    if (idx >= 0 && nb.gone) { nb.gone = false; clearTimeout(nb.goneTimer); }
    if (idx < 0 && !nb.gone) {
      if (nb.id && nb.own !== nb.id && nb.shownId === nb.id) {
        /* 보던 알림이 다른 곳에서 처리돼 사라졌다. 같은 자리에 다음 알림을 바로 그리면 눈 깜짝할 새 다른 알림에 답할 수 있으니,
           안내와 함께 잠깐 단추를 막은 뒤 다음 알림을 보인다. */
        nb.gone = true; nb.picked = {}; nb.flash = ''; nb.flashFor = ''; nb.err = ''; nb.errFor = '';
        clearTimeout(nb.goneTimer);
        nb.goneTimer = setTimeout(function () { nb.gone = false; nb.goneTimer = null; nb.id = null; drawNotice(); }, GONE_LOCK_MS);
      } else {
        if (nb.own === nb.id) nb.own = '';  // 내가 답해서 사라진 알림은 말없이 다음으로
        if (items.length) idx = Math.min(nb.idx, items.length - 1);
      }
    }
    var gone = nb.gone, it = !gone && idx >= 0 ? items[idx] : null;
    if (!gone) { nb.idx = Math.max(idx, 0); nb.id = it ? it.id : null; }
    if (!gone && nb.shownId !== nb.id) { nb.picked = {}; nb.shownId = nb.id; }  // 알림이 바뀌면 고른 답을 비운다
    var locked = nb.busy || gone, box = h('div');
    box.appendChild(h('div', { class: 'nb-head' },
      h('h2', { id: 'nb-h', tabindex: '-1', text: '알림' }),
      items.length > 1 ? h('span', { class: 'nb-pager' },
        IconButton({ icon: 'back', label: '이전', size: 32, legacy: 'nb-nav', attrs: { 'data-k': 'prev', 'aria-label': '이전 알림', title: '이전 알림', disabled: locked }, onClick: function () { nbMove(-1); } }),
        h('span', { class: 'nb-count', 'data-nb-count': '1', text: (gone ? '·' : idx + 1) + '/' + items.length }),
        IconButton({ icon: 'chev', label: '다음', size: 32, legacy: 'nb-nav', attrs: { 'data-k': 'next', 'aria-label': '다음 알림', title: '다음 알림', disabled: locked }, onClick: function () { nbMove(1); } })) : null,
      IconButton({ icon: 'close', label: '닫기', size: 32, legacy: 'nb-close', attrs: { 'data-k': 'close', title: '닫기 (Esc)' }, onClick: function () { closeNotices(); } })));
    // 응답 결과 안내는 그 응답을 보낸 알림에만 붙는다(그 알림이 사라졌으면 다음 알림 위에 한 번 보인다)
    if (nb.flash && !gone && (nb.flashFor === nb.id || !items.some(function (x) { return x.id === nb.flashFor; }))) box.appendChild(h('p', { class: 'nb-flash', role: 'status', text: nb.flash }));
    box.appendChild(h('div', { class: 'nb-body' }, gone ? h('p', { class: 'nb-flash', role: 'status', 'data-nb-gone': '1', text: '이 알림은 이미 처리됐어요. 다음 알림을 불러올게요.' })
      : it ? nbBody(it) : h('p', { class: 'sub', text: nb.flash ? '답할 알림이 더 없어요.' : '지금은 알릴 게 없어요.' })));
    if (nb.err && nb.errFor === nb.id && !gone) box.appendChild(h('p', { class: 'nb-err', role: 'alert', text: nb.err }));
    patchChildren(nb.dlg, Array.prototype.slice.call(box.childNodes));  // 같은 알림이면 바뀐 곳만 고친다(초점·스크롤·alert 반복 읽기 방지)
    var cur = document.activeElement;
    if (!cur || !nb.dlg.contains(cur)) {
      var again = focusK && nb.dlg.querySelector('[data-k="' + focusK + '"]');
      var target = again && !again.disabled ? again : nb.dlg.querySelector('#nb-h');  // 눌렀던 단추가 사라지면 제목으로
      if (target) target.focus();
    }
  }

  /* ---------- 첫 화면 · 자동 점검 (시안 01) ----------
     첫 실행(이 PC 에서 시작하기를 아직 안 눌렀다: 서버가 상태 폴더에 표시를 둔다)이거나 막는 문제(GitHub 연결 등)가 있으면 01 화면을 띄운다.
     막지 않는 문제(옛 판)는 띠만. 점검은 서버가 백그라운드로 하고, 첫 실행이 아니면 홈을 막지 않는다. */
  var startData = null, introForce = false, introSkip = false, startPolls = 0, startTimer = null;
  function introWanted() { return !!startData && !introSkip && (introForce || startData.firstRun || startData.blocking); }
  function loadStart(refresh) {
    return api('GET', '/api/start-checks' + (refresh ? '?refresh=1' : '')).then(function (d) {
      startData = d && typeof d === 'object' ? d : null;
      clearTimeout(startTimer);
      if (startData && startData.loading && startPolls++ < 40) startTimer = setTimeout(function () { loadStart(false); }, 1500);
      if (renderedOnce) applyStart();
    }, function () { /* 점검을 못 읽으면 홈을 막지 않는다(검사 불능) */ });
  }
  var renderedOnce = false;
  function applyStart() {
    var on = !!(appEl && appEl.getAttribute('data-intro') === '1');
    if (on && introPage === 'project') return;  // 02 에서 고르는 중이면 점검 결과가 와도 다시 그리지 않는다(고른 것이 사라진다)
    if (on || introWanted()) renderRoute(); else renderAnn(sideData());
  }
  // 폴더 카드 칩: 준비됨(세션이 있으면 수) / 준비 필요 / 읽는 중 / 확인 못 함. 읽지 못한 것을 준비됨이나 준비 필요로 뭉개지 않는다.
  function readyChip(f) {
    if (f.ready === 'yes') return { cls: 'ok', text: typeof f.sessions === 'number' && f.sessions > 0 ? '준비됨 · 세션 ' + f.sessions : '준비됨' };
    if (f.ready === 'no') return { cls: 'warn', text: '준비 필요' };
    if (f.checking) return { cls: '', text: '확인하는 중' };
    return { cls: 'unk', text: '확인 못 함' };
  }
  // 시작하기를 누른 뒤 새로고침해도 01 로 돌아가지 않게 02 쪽에 있다는 표시를 브라우저에 남긴다(#796). 접근이 막히면 01 부터.
  function lsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function lsSet(k, v) { try { if (v == null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch (e) { console.warn('브라우저에 표시를 남기지 못했어(localStorage) — 새로고침하면 처음 화면부터 보일 수 있어', e); } }
  var introPage = lsGet('bh-intro-page') === 'project' ? 'project' : 'welcome', firstPickFolder = null;  // 첫 화면 두 쪽(01 환영 → 02 프로젝트 고르기) · 02 에서 준비 안 된 폴더를 골랐을 때 새 작업 화면이 03 을 띄울 폴더

  /* 시안 G-02 프로젝트 고르기. 카드는 고름 표시만 하고, [이 프로젝트로] 가 서버에 마지막 폴더로 기억시키고 첫 실행 표시를 남긴다.
     준비 안 됨이고 안내를 아직 안 봤으면 03(새 작업 화면의 프로젝트 준비), 아니면 홈(04). */
  function projectPickView() {
    var wrap = h('div', { class: 'intro' }), recent = null, sel = '', custom = '', msg = '', busy = false, browseBusy = false, customBusy = false, tries = 0, timer = null;
    var typing = false;  // OS 선택 창을 못 열었을 때만 경로 입력칸을 보인다
    function nameOf(p) { return baseName(p) || p; }
    // 시안 G-02 머리글자: 이름의 단어(-_. 공백 사이) 첫 글자 둘(harness-console-sandbox → HC). 단어가 하나면 앞 두 글자.
    function initials(nm) {
      var w = nm.split(/[-_.\s]+/).filter(Boolean), s = w.length > 1 ? w[0].charAt(0) + w[1].charAt(0) : (w[0] || '').slice(0, 2);
      return s.replace(/[^A-Za-z0-9가-힣]/g, '').toUpperCase() || '··';
    }
    // 시안처럼 긴 경로는 앞(드라이브·첫 칸) … 끝 두 칸으로 줄여 한 줄로. 전체 경로는 카드 title.
    function shortPath(p) {
      var sep = p.indexOf('\\') >= 0 ? '\\' : '/', parts = p.split(/[\\/]+/);
      if (parts.length <= 4) return p;
      return parts.slice(0, 2).join(sep) + sep + '…' + sep + parts.slice(-2).join(sep);
    }
    function parse(d) { return listOf(d, 'folders').map(function (f) { return typeof f === 'string' ? { path: f } : f; }).filter(function (f) { return f && f.path; }); }
    function load() {
      clearTimeout(timer);
      api('GET', '/api/folders/recent').then(function (d) {
        var next = parse(d), keep = (recent || []).filter(function (f) { return f.extra && !next.some(function (n) { return n.path === f.path; }); });
        recent = keep.concat(next);
        // 시안 G-02: 첫 줄(가장 최근에 쓴 폴더)을 처음부터 고른 상태로 둔다. 가장 쓸 만한 폴더이고 [이 프로젝트로] 를 바로 누를 수 있다. 다른 줄을 누르면 바뀐다.
        if (!sel) recent.slice(0, 1).forEach(function (f) { sel = f.path; });  // (새 작업 화면의 기본 폴더 규칙 #667 과 다른 화면: 여기는 고르는 화면이다)
        if (wrap.isConnected) draw();
        if (tries++ < 6 && next.some(function (f) { return f.checking; })) timer = setTimeout(load, 1500);
      }, function () { recent = recent || []; if (wrap.isConnected) draw(); });
    }
    function choose(p) {  // 직접 고른 폴더는 최근 목록에 없을 수 있어 맨 위에 더한다
      msg = ''; sel = p;
      if (!(recent || []).some(function (f) { return f.path === p; })) recent = [{ path: p, extra: true }].concat(recent || []);
      draw(); tries = 0; load();
    }
    function validated(p) {
      return api('POST', '/api/folders/validate', { path: p }).then(function (v) {
        if (v && (v.ok === true || v.valid === true)) choose(v.path || v.realpath || p);
        else msg = (v && (v.error || v.reason || v.message)) || '이 폴더를 사용할 수 없어요.';
      });
    }
    function browse() {
      if (browseBusy) return;
      browseBusy = true; msg = ''; draw();
      api('POST', '/api/folders/pick', { path: sel || '' }).then(function (d) {
        if (d && d.cancelled) return null;
        var p = d && d.path;
        if (!p) { msg = '고른 폴더를 받지 못했어요. 경로를 직접 적어 주세요.'; typing = true; return null; }
        return validated(p);
      }).then(null, function (e) { msg = e.message; typing = true; }).then(function () { browseBusy = false; if (wrap.isConnected) draw(); });
    }
    function typed() {
      var p = custom.trim(); if (!p || customBusy) return;
      customBusy = true; msg = ''; draw();
      validated(p).then(function () { custom = ''; }, function (e) { msg = e.message; }).then(function () { customBusy = false; if (wrap.isConnected) draw(); });
    }
    function confirmPick() {
      if (!sel || busy) return;
      busy = true; msg = ''; draw();
      var f = (recent || []).filter(function (x) { return x.path === sel; })[0] || {};
      api('POST', '/api/folders/last', { path: sel }).then(function (d) {
        var p = (d && d.path) || sel;
        if (isPostTheme()) { repos.gen++; repos.sig = null; setProject({ path: p }); }  // Post: 고른 프로젝트를 본다(#1070). 마지막 폴더가 바뀌었으니 저장소 판정도 다시 받는다
        function leave(path) { if (path === location.pathname + location.search) renderRoute(); else go(path); }
        return api('POST', '/api/start-checks/seen', {}).then(function () { if (startData) startData.firstRun = false; }, function () { introSkip = true; /* 표시를 못 남겨도 홈으로 간다 */ }).then(function () {
          introForce = false; introPage = 'welcome'; lsSet('bh-intro-page', null);
          if (f.ready === 'yes') return leave('/');
          return api('GET', '/api/folders/intro' + qs({ path: p })).then(function (i) { return i && i.show === true; }, function () { return false; }).then(function (show) {
            if (show) { firstPickFolder = p; leave('/new'); } else leave('/');
          });
        });
      }, function (e) { busy = false; msg = '이 폴더를 기억하지 못했어요: ' + e.message; draw(); });
    }
    function draw() {
      clear(wrap);
      var box = h('section', { class: 'light intro-box', 'data-pick': '1' },
        h('span', { class: 'eb', text: '1단계 · 프로젝트' }),
        h('h1', { text: '어느 고객사 프로젝트에서 일할까요?' }),
        h('span', { class: 'lm', text: (recent === null ? '' : recent.length ? '최근에 쓴 폴더예요. 처음이면 ' : '쓴 폴더가 아직 없어요. ') + 'GitHub에서 받은 고객사 저장소 폴더를 골라 주세요.' }));
      (recent || []).forEach(function (f) {
        var nm = nameOf(f.path), c = readyChip(f);
        box.appendChild(RowButton({ legacy: 'folder-opt proj', attrs: { 'data-pick-folder': f.path, title: f.path }, selected: f.path === sel, onClick: function () { sel = f.path; msg = ''; draw(); }, children: [
          h('span', { class: 'pi', 'aria-hidden': 'true', text: initials(nm) }),
          h('span', { class: 'pn' }, h('b', { text: nm }), h('small', { class: 'mono', text: shortPath(f.path) })),
          h('span', { class: ('chip2 ' + c.cls).trim(), 'data-ready': f.ready || 'unknown', text: c.text })] }));
      });
      box.appendChild(RowButton({ legacy: 'folder-opt proj add', attrs: { 'data-pick-browse': '1' }, disabled: browseBusy, onClick: browse, children: [
        h('span', { class: 'pi', 'aria-hidden': 'true', text: '+' }), h('span', { class: 'pn' }, h('span', { text: browseBusy ? '창 여는 중' : '다른 폴더 찾아보기' }))] }));
      if (browseBusy) box.appendChild(h('p', { class: 'note-muted', role: 'status', text: '폴더 선택 창을 열었어요. 창이 보이지 않으면 작업 표시줄을 확인해 주세요.' }));
      // 시안 G-02 엔 경로 입력칸이 없다(폴더는 "다른 폴더 찾아보기" 의 OS 선택 창으로 고른다). 선택 창을 못 열었을 때만 대신 입력칸을 보인다.
      if (typing) {
        box.appendChild(h('label', { for: 'pick-custom', class: 'field-label', text: '폴더 경로를 직접 적기' }));
        box.appendChild(Row({ legacy: 'inline-row', children: [
          h('input', { id: 'pick-custom', class: 'input', value: custom, placeholder: '예: C:\\Work\\public-cloud', autocomplete: 'off', onInput: function (e) { custom = e.target.value; }, onKeydown: function (e) { if (e.key === 'Enter' && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); typed(); } } }),
          Button({ variant: 'secondary', size: 'sm', legacy: 'pill line sm', text: customBusy ? '확인 중' : '사용하기', disabled: customBusy, attrs: { 'data-pick-use': '1' }, onClick: typed })] }));
      }
      box.appendChild(h('p', { class: 'note-attn', role: 'alert', text: msg, hidden: !msg }));
      box.appendChild(ButtonGroup({ legacy: 'acts end', children: [
        Button({ variant: 'secondary', legacy: 'pill line', text: '뒤로 가기', attrs: { 'data-pick-back': '1' }, onClick: function () { clearTimeout(timer); introPage = 'welcome'; lsSet('bh-intro-page', null); renderRoute(); } }),
        Button({ variant: 'primary', legacy: 'pill dark', text: busy ? '기억하는 중' : '이 프로젝트로 정하기', disabled: !sel || busy, attrs: { 'data-pick-ok': '1' }, onClick: confirmPick })] }));
      wrap.appendChild(box);
    }
    draw(); load();
    return wrap;
  }
  function introView() {
    var d = startData, blocking = d.blocking, names = { github: 'GitHub 연결', version: '하네스 버전', claude: 'Claude Code 로그인' };
    if (introPage === 'project' && !blocking) return projectPickView();
    var rows = (d.checks && d.checks.length ? d.checks : ['github', 'version', 'claude'].map(function (id) { return { id: id, name: names[id], state: 'wait', detail: '확인하는 중이에요' }; }));
    var CL = { ok: 'ok', fail: 'fail', old: 'wait', unknown: 'unk', wait: 'wait' };
    function done() { introPage = 'project'; lsSet('bh-intro-page', 'project'); renderRoute(); }
    var list = h('div', { class: 'checks' }, rows.map(function (c) {
      var kids = [h('i', { class: 'mk', 'aria-hidden': 'true' }), h('span', { class: 'cn', text: c.name }), h('span', { class: 'ct mono', text: c.detail || '' })];
      if (c.fix && (c.state === 'fail' || c.state === 'old')) kids.push(h('span', { class: 'fix', text: c.fix }));
      return h('div', { class: 'crow ' + CL[c.state], 'data-check': c.id }, kids);
    }));
    var steps = [['1', '프로젝트 고르기', '고객사 폴더 하나'], ['2', '할 일 말하기', '"요구사항 써 줘"처럼'], ['3', 'AI 질문에 답하기', '버튼으로 고르면 돼요']];
    var acts = blocking
      ? [Button({ variant: 'secondary', legacy: 'pill line', text: '그냥 열기', onClick: function () { introSkip = true; renderRoute(); } }),
         Button({ variant: 'primary', legacy: 'pill dark', text: d.loading ? '점검하는 중이에요' : '다시 확인하기', disabled: !!d.loading, onClick: function () { startPolls = 0; loadStart(true); } })]
      : [Button({ variant: 'primary', legacy: 'pill dark', text: '시작하기', attrs: { 'data-intro-start': '1' }, onClick: done })];
    return h('div', { class: 'intro' }, h('section', { class: 'light intro-box' },
      h('span', { class: 'eb', text: blocking ? '점검 결과' : (d.firstRun ? '처음 열기' : '처음 화면') }),
      h('h1', { text: blocking ? '먼저 고칠 것' : 'Blueward Harness에 온 걸 환영해요' }),
      h('span', { class: 'lm', text: blocking ? '아래 ✕ 줄을 고친 다음 "다시 점검"을 눌러 주세요. 급하면 그냥 열어도 되지만, GitHub 일은 안 될 수 있어요.'
        : 'AI와 함께 고객사 문서(SRS·Spec·매뉴얼·CTS·Role)를 만들고 개발하는 곳이에요. 시작 전에 필요한 것을 자동으로 확인했어요.' }),
      list,
      h('span', { class: 'eb', text: '사용 방법' }),
      h('div', { class: 'num3' }, steps.map(function (s) {
        return h('div', { class: 'n3' }, h('span', { class: 'eb', text: s[0] }), UI.Title({ level: 2, text: s[1] }), h('span', { class: 'lm sm', text: s[2] }));
      })),
      ButtonGroup({ legacy: 'acts end', children: acts })));
  }
  /* 헤더 오른쪽 프로젝트 이름: 지금 화면이 다루는 폴더만 보인다. 새 작업은 고른 작업 폴더, 세션·질문·승인은 그 세션.
     그 밖의 화면은 열린 세션들의 프로젝트가 하나뿐일 때만 보이고, 여럿이면 어느 것인지 알 수 없어 비워 둔다(예전에는 가장 위 세션 것을 보여 줘서 틀렸다). */
  function folderLabel(p) {
    var segs = String(p || '').replace(/[\\/]+$/, '').split(/[\\/]+/).filter(Boolean);
    return segs.slice(-2).join('/');
  }
  function projectName(s) { return baseName(s.repo) || folderLabel(s.cwd); }
  function projectOf() {
    if (route.name === 'new') return draft.cwd ? baseName(draft.cwd) : (new URLSearchParams(location.search).get('from') ? '' : lastProjectName());  // 시안 G-05: 경로가 아니라 프로젝트(폴더) 이름. 세션에서 왔으면 그 세션 폴더가 곧 정해지니 서버 기억을 묻지 않는다
    var s = null;
    if (route.name === 'session') s = sessions.get(route.id);
    else if (route.name === 'request') { var r = requests.get(route.id); s = r && sessions.get(r.sessionId || r.session_id); }
    if (s) return projectName(s);
    var names = {};
    sortedSessions().filter(function (x) { return x.status !== 'ended'; }).forEach(function (x) { var n = projectName(x); if (n) names[n] = 1; });
    var all = Object.keys(names);
    return all.length === 1 ? all[0] : (!all.length ? lastProjectName() : '');  // 세션이 없을 땐 서버가 기억한 마지막 폴더 이름(시안 G-04)
  }
  var lastProject = '', lastProjectAsked = false;
  // 화면이 이 이름을 쓸 때만 서버(마지막 폴더)에 묻는다
  function lastProjectName() {
    if (!lastProjectAsked) loadLastProject();
    return lastProject;
  }
  function loadLastProject() {
    lastProjectAsked = true;
    api('GET', '/api/folders/last').then(function (d) { lastProject = d && d.path ? (d.name || baseName(d.path)) : ''; scheduleSide(); }, function () { lastProjectAsked = false; });
  }
  /* 새 작업으로 가는 길. 세션·질문 화면에서 누르면 그 세션의 폴더를 기본값으로 쓰도록 출처 세션을 넘긴다(/new?from=세션id). */  function newHref() {
    var sid = null;
    if (route.name === 'session') sid = route.id;
    else if (route.name === 'request') { var r = requests.get(route.id); sid = r && (r.sessionId || r.session_id); }
    return sid ? '/new?from=' + encodeURIComponent(sid) : '/new';
  }

  /* 상단 헤더. 내 일 = 처음 화면, 작업 = 가장 위 세션(내 차례가 먼저), 산출물 = /docs, 새 작업 = /new. */
  function renderHead(cur) {
    if (isPostTheme()) return renderPostHead();
    var out = h('div');  // 새 모양을 따로 만들고 머리줄에는 달라진 곳만 반영한다(로고 그림이 매번 다시 만들어지지 않게, #793)
    var rows = sortedSessions(), work = rows[0] ? '/s/' + encodeURIComponent(rows[0].id) : null;
    var inWork = route.name === 'session' || route.name === 'request';
    var nav = h('nav', { class: 'topnav', 'aria-label': '메뉴' });
    nav.appendChild(link('/', { text: '내 일', 'aria-current': route.name === 'home' ? 'page' : null }));
    nav.appendChild(link(work || '/new', { text: '작업', 'aria-current': inWork ? 'page' : null }));  // 시안 G-04~06: 세션이 없어도 메뉴는 그대로, 갈 곳이 없으면 새 작업으로
    nav.appendChild(link('/docs', { text: '산출물', 'aria-current': route.name === 'docs' ? 'page' : null }));
    nav.appendChild(link(newHref(), { text: '새 작업', 'aria-current': route.name === 'new' ? 'page' : null }));
    nav.appendChild(link('/troubles', { text: '기록', 'aria-current': /^trouble/.test(route.name) ? 'page' : null }));
    out.appendChild(link('/', { class: 'brand', 'aria-label': 'Blueward Harness' }, h('img', { class: 'brand-logo', src: '/static/logo-sauce.png', alt: 'Blueward' })));
    out.appendChild(nav);
    out.appendChild(h('span', { class: 'sp' }));
    var proj = projectOf();
    if (proj) out.appendChild(h('span', { class: 'eb proj', title: '프로젝트', text: proj }));
    if (window.BHNotice) out.appendChild(limitEl());  // 계정 한도: 늘 보인다(#1016)
    out.appendChild(linkButton('/settings', { variant: 'secondary', legacy: 'pill ghost', attrs: { 'aria-current': cur === '/settings' ? 'page' : null }, text: '설정' }));  // 시안 헤더: 아이콘 없는 글자 단추(.bs)
    if (window.BHNotice) out.appendChild(noticeHost());
    patchChildren(headEl, Array.prototype.slice.call(out.childNodes));
  }
  /* ---------- Post 틀: 왼쪽 레일 + 위쪽 줄(theme-post.css 가 :root[data-theme="post"] 아래에서 그린다) ----------
     Post 일 때만 만든다. 알림 말풍선·한도·판 알림은 기능 그대로 위쪽 줄에 옮겨 둔다. 세션 목록(.side)은 세션·요청 화면에서만 보인다(CSS). */
  var railEl = null, postVer = '', postVerAsked = false;
  function loadPostVer() {
    if (postVerAsked) return; postVerAsked = true;
    api('GET', '/api/health').then(function (d) { postVer = d && d.version ? String(d.version) : ''; if (headEl) renderHead(location.pathname); }, function () { /* 못 읽으면 판 표시만 뺀다 */ });
  }
  function postFolder() {
    var s = null;
    if (route.name === 'session') s = sessions.get(route.id);
    else if (route.name === 'request') { var r = requests.get(route.id); s = r && sessions.get(r.sessionId || r.session_id); }
    if (!s && route.name === 'new' && draft.cwd) return folderLabel(draft.cwd);  // 새 작업은 고른 작업 폴더(프로젝트 이름과 같은 기준)
    return s ? folderLabel(s.cwd) : '';  // 세션이 없는 화면은 엉뚱한 세션의 폴더로 대신하지 않고 비운다
  }
  function postLimits() {
    var lv = window.BHNotice.limitView(limits.windows, Date.now(), limits.failed);
    var attrs = { class: 'ptop-lim' + (lv.unknown ? ' unk' : ''), role: 'group', title: lv.title, 'aria-label': '계정 사용 한도: ' + lv.text };
    if (lv.unknown) return h('span', attrs, h('span', { class: 'ptop-m unk', text: lv.text }));
    // 상태줄에서 읽은 값은 서버가 status 를 늘 allowed 로 둔다(store.statusline_windows: 상태줄은 비율만 안다) — 비율로 주의·막힘을 매긴다(96% 가 42% 와 같은 모양이던 것).
    // 칩 title·묶음 aria-label 도 같은 판정으로 고쳐 쓴다(화면은 ⚠ 인데 풀이가 "여유" 이지 않게)
    var tones = lv.chips.map(function (c) { return c.tone || (c.source === 'statusline' && c.pct != null ? (c.pct >= 100 ? 'err' : c.pct >= 80 ? 'warn' : '') : ''); });
    attrs['aria-label'] = '계정 사용 한도: ' + lv.chips.map(function (c, i) { return (tones[i] === 'err' ? '다 씀 ' : tones[i] === 'warn' ? '주의 ' : '') + c.name + ' ' + (c.pct == null ? '?' : c.pct + '%') + (c.when ? ' · ' + c.when + ' 에 풀려요' : ''); }).join(', ');
    function chipTitle(c, i) { return tones[i] && tones[i] !== c.tone ? c.name + ' 한도 · ' + (tones[i] === 'err' ? '다 썼어요' : '거의 찼어요') + '(상태줄의 쓴 비율로 판단)\n' + c.title.split('\n').slice(1).join('\n') : c.title; }
    attrs.title = lv.chips.map(chipTitle).join('\n\n');  // 묶음 title 도 칩과 같은 판정으로(96% 인데 「여유 있어」 로 나오던 것)
    return h('span', attrs, lv.chips.map(function (c, i) {
      var tone = tones[i], fixed = tone && tone !== c.tone;
      var mark = tone === 'err' ? '✕ ' : tone === 'warn' ? '⚠ ' : tone === 'unk' ? '? ' : '';
      return h('span', { class: 'ptop-m' + (tone ? ' ' + tone : '') + (c.stale ? ' stale' : ''), title: fixed ? chipTitle(c, i) : null },
        h('em', { text: mark + c.name + ' 한도' }),
        h('span', { class: 'ptop-bar' + (c.pct == null ? ' unk' : '') }, c.pct == null ? null : h('i', { style: 'width:' + Math.min(100, c.pct) + '%' })),
        h('b', { text: c.pct == null ? '?' : c.pct + '%' }),
        (tone === 'warn' || tone === 'err') && c.when ? h('small', { class: 'ptop-when', text: window.BHNotice.whenShort(c.when) + ' 풀림' }) : null);  // 급할 때만 풀리는 시각을 칩에(그 밖에는 title·aria-label). 좁은 폭에선 마우스를 올릴 수 없다
    }));
  }
  function renderPostHead() {
    loadPostVer();
    var out = h('div'), proj = projectOf(), folder = postFolder();
    var pick = projectPicker(), pj = postProject();  // 저장소를 판정했으면 보는 프로젝트를 고르는 칸(#1070), 아니면 지금처럼 이름만
    out.appendChild(h('div', { class: 'ptop-proj' }, h('i', { class: 'ptop-dot', 'aria-hidden': 'true' }), pick || h('b', { text: proj || 'Blueward Harness' }), folder && folder !== (pick ? pj && pj.name : proj) ? h('small', { text: folder }) : null));
    out.appendChild(h('span', { class: 'sp' }));
    if (window.BHNotice) out.appendChild(postLimits());  // 계정 한도: 늘 보인다(#1016)
    if (postVer) out.appendChild(link('/settings', { class: 'ptop-ver', title: startData && startData.newVersion ? '새 버전 ' + startData.newVersion + ' 이 있어요. 터미널에서 /harness:update 를 실행해 주세요' : '지금 버전 ' + postVer, 'aria-label': '하네스 ' + postVer + (startData && startData.newVersion ? ' · 새 버전 ' + startData.newVersion + ' 이 있어요' : '') },
      'v' + postVer, startData && startData.newVersion ? h('i', { class: 'ptop-vdot', 'aria-hidden': 'true' }) : null));
    if (window.BHNotice) out.appendChild(noticeHost());
    out.appendChild(IconButton({ icon: 'gear', label: '설정', size: 40, legacy: 'ptop-gear', href: '/settings', onClick: onLinkClick }));
    patchChildren(headEl, Array.prototype.slice.call(out.childNodes));
    var sel = headEl.querySelector('.ptop-pick');  // 남은 옛 칸은 속성만 고쳐져 고른 값이 안 따라오므로 값을 맞춘다
    if (sel) { sel.value = pj ? pj.key : '*'; if (sel._combo) sel._combo.sync(); }
  }
  function renderPostRail(d) {
    var rows = sortedSessions(), work = rows[0] ? '/s/' + encodeURIComponent(rows[0].id) : '/new', nm = route.name;
    /* 「오늘」 의 표시는 숫자 없는 점이다: 오늘 화면에 내 차례(답 기다림 · 막힘 · 확인 못 함 — 덱에 카드가 있다)가 있다는 것만 알린다.
       몇 건인지는 위쪽 알림 단추(알림 수)와 오늘 화면의 장면(상태별 수) 한 곳씩에만 있다 — 전에는 여기 숫자(내 차례 건수)가 알림 단추 숫자와 달라 보였다.
       오늘 화면을 보는 동안은 화면이 직접 말하니 점도 두지 않는다. 뜻은 색이 아니라 aria-label·title 의 글로 전한다. */
    var calls = nm !== 'home' && (d.todo.length || (d.blocked || []).length) ? '내 차례가 있어요' : '';
    function item(href, label, ic, on, note) {
      return link(href, { class: 'prail-item', 'aria-current': on ? 'page' : null, 'aria-label': note ? label + ' · ' + note : null, title: note || null }, icon(ic, 22), h('span', { text: label }), note ? h('i', { class: 'prail-badge', 'data-ui': 'badge', 'aria-hidden': 'true' }) : null);
    }
    patchChildren(railEl, [
      link('/', { class: 'prail-logo', 'aria-label': 'Blueward Harness 처음 화면' }, h('span', { class: 'prail-mark', 'aria-hidden': 'true' }), h('span', { class: 'prail-word', text: 'Blueward' })),
      link(newHref(), { class: 'prail-new', 'aria-current': nm === 'new' ? 'page' : null }, icon('plus', 22), h('span', { text: '새 작업' })),
      item('/', '오늘', 'inbox', nm === 'home', calls),
      item(work, '세션', 'rows', nm === 'session' || nm === 'request', ''),
      item('/pipeline', '파이프라인', 'route', nm === 'pipeline', ''),
      item('/docs', '산출물', 'doc', nm === 'docs', ''),
      item('/troubles', '팀 기록', 'lifebuoy', /^trouble/.test(nm), '')
    ]);
  }
  /* 세션 목록 폭(L1): 기본·최소 280, 최대 480. 끌기 막대(12px 칸)로 바꾸고 브라우저 저장소에 기억한다.
     접힘(64px)에서는 CSS 가 막대를 숨긴다. ← → 로 16px 씩. 좁은 화면은 저장값을 그대로 두고 보이는 폭만
     「480 과 (창 폭 − 목록 밖에 필요한 폭) 중 작은 값」으로 묶는다 — 단 280 아래로는 내리지 않는다.
     804 = 레일 88 + 셸 여백 56 + 막대 12 + 본문 왼쪽 8 + 점검 칸 340 + 사이 20 + 대화 칸 최소 280. 이 값들이 바뀌면 같이 고친다. */
  var LIST_W_MIN = 280, LIST_W_MAX = 480, LIST_BODY_MIN = 804;
  var listW = (function () { try { var v = parseFloat(window.localStorage.getItem('bh-list-w')); return isFinite(v) ? Math.max(LIST_W_MIN, Math.min(LIST_W_MAX, Math.round(v))) : LIST_W_MIN; } catch (e) { return LIST_W_MIN; } })();
  function listMaxW() { return Math.max(LIST_W_MIN, Math.min(LIST_W_MAX, (window.innerWidth || 0) - LIST_BODY_MIN)); }
  // 저장값은 그대로 두고 지금 창에 맞는 보이는 폭만 정한다. 다시 그릴 때마다 불러도 저장소를 건드리지 않는다
  function applyListW() {
    if (!appEl || !appEl.style || !appEl.style.setProperty) return;
    var max = listMaxW(), vis = Math.max(LIST_W_MIN, Math.min(listW, max));
    appEl.style.setProperty('--po-list-w', vis + 'px');
    var sp = appEl.querySelector('.po-split');
    if (sp) { sp.setAttribute('aria-valuenow', String(vis)); sp.setAttribute('aria-valuemin', String(LIST_W_MIN)); sp.setAttribute('aria-valuemax', String(max)); }
  }
  function setListW(v) {
    listW = Math.max(LIST_W_MIN, Math.min(LIST_W_MAX, Math.round(v)));
    applyListW();
    try { window.localStorage.setItem('bh-list-w', String(listW)); } catch (e) { /* 저장을 못 해도 이번 화면은 그대로 */ }
  }
  var splitEl = null, splitDrag = null;
  function onSplitMove(e) { if (splitDrag) { setListW(splitDrag.w + (e.clientX - splitDrag.x)); e.preventDefault(); } }
  function detachSplitDrag() {
    document.removeEventListener('pointermove', onSplitMove);
    document.removeEventListener('pointerup', onSplitUp);
    document.removeEventListener('pointercancel', onSplitUp);
  }
  function onSplitUp() {
    if (!splitDrag) return;
    splitDrag = null;
    if (splitEl) splitEl.removeAttribute('data-dragging');
    detachSplitDrag();
  }
  function ensureSplit() {
    if (!splitEl) {
      splitEl = h('div', { class: 'po-split', role: 'separator', tabindex: '0', 'aria-orientation': 'vertical', 'aria-label': '세션 목록 폭 조절', 'aria-valuemin': String(LIST_W_MIN), 'aria-valuemax': String(LIST_W_MAX), title: '끌어서 목록 폭을 바꿔요' }, h('i'));
      splitEl.addEventListener('pointerdown', function (e) {
        if (e.button != null && e.button !== 0) return;
        splitDrag = { x: e.clientX, w: listW };
        splitEl.setAttribute('data-dragging', '1');
        e.preventDefault();
        document.addEventListener('pointermove', onSplitMove);
        document.addEventListener('pointerup', onSplitUp);
        document.addEventListener('pointercancel', onSplitUp);
      });
      splitEl.addEventListener('keydown', function (e) {
        if (e.key === 'ArrowLeft') { e.preventDefault(); setListW(listW - 16); }
        else if (e.key === 'ArrowRight') { e.preventDefault(); setListW(listW + 16); }
      });
      if (window.addEventListener) window.addEventListener('resize', applyListW);  // 창이 바뀌면 저장값은 그대로 두고 보이는 폭만 다시 묶는다
    }
    var shell = appEl && appEl.querySelector('.shell');
    if (shell && splitEl.parentNode !== shell) shell.insertBefore(splitEl, mainEl);
    applyListW();
  }
  function syncPostFrame(d) {
    if (!isPostTheme()) {
      if (railEl && railEl.parentNode) railEl.parentNode.removeChild(railEl);
      if (splitEl && splitEl.parentNode) splitEl.parentNode.removeChild(splitEl);
      return;
    }
    if (!railEl) railEl = h('nav', { class: 'prail', 'aria-label': '주 메뉴' });
    if (railEl.parentNode !== appEl) appEl.insertBefore(railEl, appEl.firstChild);
    ensureSplit();
    renderPostRail(d);
  }
  /* 테마를 바꿔 화면을 다시 만들 때 입력 상태를 옮긴다. 글 칸(id 가 있는 input·textarea)의 글·커서·포커스·스크롤은 여기서 한꺼번에 보존하고,
     글이 아닌 뷰 상태(첨부·고른 답 따위)는 뷰의 keep() 이 돌려주는 값을 새 뷰가 takeCarry 로 받아 복원한다. */
  var carry = null;
  function takeCarry(name, id) { return carry && carry.name === name && carry.id === id ? carry.state : null; }
  var FOCUS_ATTRS = ['data-theme-opt', 'data-post-opt'];
  function snapFields() {
    var out = { fields: {}, focus: '', top: mainEl ? mainEl.scrollTop : 0, win: window.scrollY || 0 };
    if (!mainEl) return out;
    mainEl.querySelectorAll('input[id], textarea[id]').forEach(function (el) {
      if (el.type === 'file' || el.type === 'password') return;
      out.fields[el.id] = { v: el.value, s: el.selectionStart, e: el.selectionEnd };
    });
    var a = document.activeElement;
    if (a && a !== document.body && mainEl.contains(a)) {
      if (a.id) out.focus = '#' + CSS.escape(a.id);
      else FOCUS_ATTRS.forEach(function (k) { if (!out.focus && a.getAttribute(k)) out.focus = '[' + k + '="' + CSS.escape(a.getAttribute(k)) + '"]'; });
    }
    return out;
  }
  function restoreFields(snap) {
    if (!mainEl) return;
    Object.keys(snap.fields).forEach(function (id) {
      var el = mainEl.querySelector('#' + CSS.escape(id)), f = snap.fields[id];
      if (!el) return;
      if (el.value !== f.v) { el.value = f.v; el.dispatchEvent(new Event('input', { bubbles: true })); }  // 글이 비어 다시 만들어졌으면 채우고, 그 칸의 onInput 이 제 상태도 따라 고치게 한다
      if (f.s != null && el.setSelectionRange) el.setSelectionRange(f.s, f.e);  // 숫자 칸처럼 선택 범위가 없는 칸은 null 이라 건너뛴다
    });
    if (snap.focus) { var t = mainEl.querySelector(snap.focus); if (t && t.focus) t.focus({ preventScroll: true }); }
    mainEl.scrollTop = snap.top; window.scrollTo(0, snap.win);
  }
  // 테마가 바뀌면 새로 고침 없이 틀이 바뀐다. isPost 로 구조를 짓는 화면이 많아 모든 화면을 그 자리에서 다시 그리되, 입력하던 것은 그대로 둔다.
  /* J14: 본문 밖(위쪽 줄 테마 단추·건너뛰기 링크)에 초점이 있는 채 테마를 바꾸면 그 단추가 새 틀에 없어 초점이 body 로 떨어졌다
     (Cozy Office 위쪽 줄 테마 단추로 Sauce 로 바꾸면 늘 그랬다). 틀을 다시 그린 뒤 같은 단추가 있으면 그리로, 없으면 본문 제목으로 옮긴다. */
  function themeRefocus(was) {
    var tries = 0;
    (function look() {  // 위쪽 줄은 다음 그리기(scheduleSide)에서 바뀌니 잠깐 지켜본다. 초점이 다른 곳으로 옮겨 갔으면 건드리지 않는다
      var a = document.activeElement;
      if (a === was && was.isConnected) { if (++tries < 15) setTimeout(look, 100); return; }
      if (a && a !== document.body) return;  // 초점이 떨어진 때(body)만 옮긴다. 다른 곳(본문 칸 되돌리기 등)이 옮겼으면 그대로
      var cls = was && typeof was.className === 'string' ? was.className.trim().split(/\s+/).filter(function (c) { return /^(ptop-|po-skip|nb-btn)/.test(c); }).pop() : '';
      var t = cls ? document.querySelector('.' + cls) : null;
      if (!t && mainEl) { t = mainEl.querySelector('h1'); if (t && !t.hasAttribute('tabindex')) t.setAttribute('tabindex', '-1'); }
      if (t && t.focus) t.focus({ preventScroll: true });
      if (t && document.activeElement !== t && mainEl) { var h1 = mainEl.querySelector('h1'); if (h1) { if (!h1.hasAttribute('tabindex')) h1.setAttribute('tabindex', '-1'); h1.focus({ preventScroll: true }); } }  // 같은 단추가 있어도 숨어 있어 초점을 못 받으면 제목으로
    })();
  }
  document.addEventListener('bh-theme', function () {
    if (!appEl) return;
    var was = document.activeElement;
    if (was && was !== document.body && mainEl && typeof mainEl.contains === 'function' && !mainEl.contains(was)) themeRefocus(was);
    sideMode = null; scheduleSide();
    if (!renderedOnce || !route) return;
    var snap = snapFields();
    carry = { name: route.name, id: route.id, state: view && view.keep ? view.keep() : null };
    try { renderRoute(); } finally { carry = null; }
    restoreFields(snap);
  });
  // 접기·펼치기 단추 하나: 접힌 칸과 펼친 칸 모두 목록 맨 위, 같은 자리·같은 크기. 화살표 방향만 반대다(SVG).
  function foldBtn(collapsed) {
    return IconButton({ icon: collapsed ? 'unfold' : 'fold', label: collapsed ? '목록 펼치기' : '목록 접기', size: 32, legacy: 'fold-btn',
      attrs: { title: (collapsed ? '목록 펼치기' : '목록 접기') + ' ( [ )', 'aria-expanded': String(!collapsed), 'aria-keyshortcuts': '[' }, onClick: function () { setCollapsed(!collapsed); } });
  }
  // 세션 기억(#648): Post 는 BHPostScene.ctx(16px 링 + 「31%」, 토큰 수만 알면 「기억 3만」, 모르면 없음, studio 디자인 3 R16~R18). Sauce 는 종전 링.
  function memRing(s) {
    var m = window.BHLogic.memoryOf(s);
    if (!isPostTheme()) {
      if (m.kind === 'pct') return h('span', { class: 'ring pct' + (m.level ? ' ' + m.level : ''), style: '--p:' + m.pct, title: '컨텍스트 ' + m.pct + '% · ' + m.title }, h('b', { text: m.pct + '%' }));
      if (m.kind === 'tokens') return h('span', { class: 'ring unk', title: m.title }, h('b', { text: m.tokens >= 10000 ? Math.round(m.tokens / 10000) + '만' : '<1만' }));
      return h('span', { class: 'ring unk', title: m.title }, h('b', { text: '?' }));
    }
    return window.BHPostScene && window.BHPostScene.ctx ? window.BHPostScene.ctx(m) : null;  // 실화면은 theme-post.js 가 먼저 실린다. 가짜 DOM 스모크처럼 안 실린 판에서는 그리지 않는다
  }
  /* 왼쪽 세션 목록 줄의 기억 표시(L3·L4): 16px 고리 대신 아바타(34×40)를 감싸는 46×52 둥근 네모 고리. 경로·값은 drafts/list-ring.html 의 ring() 그대로.
     줄에는 숫자를 두지 않고 마우스를 올리면 사용량이 뜬다(2026-11-30 사용자 결정). 퍼센트를 모르면 고리 없음. */
  function listAvatar(s, state) {
    var m = window.BHLogic.memoryOf(s), PS = window.BHPostScene;
    var av = PS.avatar(s.id, state, { name: sessionTitle(s) });
    if (m.kind === 'tokens') {
      var tokens = m.tokens >= 10000 ? Math.round(m.tokens / 10000) + '만' : '<1만';
      return h('span', { class: 'po-avw', role: 'img', 'aria-label': '기억 ' + tokens, title: m.title }, av);
    }
    if (m.kind !== 'pct') return h('span', { class: 'po-avw' }, av);
    var pct = Math.max(0, Math.min(100, m.pct));
    var wrap = h('span', { class: 'po-avw' + (m.level ? ' ' + m.level : ''), role: 'img', 'aria-label': '기억 ' + pct + '%', title: '기억 ' + pct + '% · ' + m.title });
    var NS = 'http://www.w3.org/2000/svg';
    function svgEl(tag, attrs) { var n = document.createElementNS(NS, tag); Object.keys(attrs).forEach(function (k) { n.setAttribute(k, attrs[k]); }); return n; }
    var svg = svgEl('svg', { class: 'po-avring', viewBox: '0 0 46 52', width: '46', height: '52', 'aria-hidden': 'true' });
    svg.appendChild(svgEl('rect', { class: 'po-avring-tr', x: '1.5', y: '1.5', width: '43', height: '49', rx: '13', fill: 'none', 'stroke-width': '3' }));
    if (pct > 0) svg.appendChild(svgEl('path', { class: 'po-avring-ar', d: 'M23 1.5 H31.5 A13 13 0 0 1 44.5 14.5 V37.5 A13 13 0 0 1 31.5 50.5 H14.5 A13 13 0 0 1 1.5 37.5 V14.5 A13 13 0 0 1 14.5 1.5 H23', pathLength: '100', fill: 'none', 'stroke-width': '3', 'stroke-linecap': 'round', 'stroke-dasharray': pct + ' 100' }));
    wrap.appendChild(svg);
    wrap.appendChild(av);
    return wrap;
  }
  var sideMode = null;
  function renderSide() {
    if (!sideEl) return;
    if (tagTipEl && tagTipAnchor && tagTipAnchor.isConnected === false) hideTagTip();  // 칩이 다시 그려져 사라졌으면 툴팁도 남기지 않는다
    ensureRepos();  // Post: 세션 폴더가 바뀌었으면 저장소 판정을 다시 받는다(#1070)
    ensureReqs();  // Post: 갈래 없는 세션이 앉을 팀의 근거(요구사항 판)를 받는다
    var d = sideData(), col = isCollapsed(), cur = location.pathname;
    appEl.dataset.collapsed = col ? 'true' : 'false';
    renderAnn(d); refreshNotices(d); renderHead(cur); syncPostFrame(d); drawNotice();
    if (postScene) postScene.update();
    if (sideMode !== col) { clear(sideEl); sideMode = col; sideShownFor = ''; }  // 접힘·펼침이 바뀌면 처음부터 다시 만든다(단추 핸들러가 다르다)
    if (col) { patchChildren(sideEl, [renderRail(d, cur)]); postSideAfter(cur); return; }  // 달라진 곳만 고친다(이벤트마다 목록을 통째로 다시 만들지 않는다, #793)

    var rows = sortedSessions(), L = window.BHLogic;
    if (isPostTheme() && window.BHPostScene) { patchChildren(sideEl, [postSideList(rows, cur)]); syncTidyChecks(); syncFtabsNow(); postSideAfter(cur); return; }
    var nav = h('nav', { class: 'nav', 'aria-label': '세션 목록' });
    nav.appendChild(h('div', { class: 'sh' }, h('span', { class: 'eb', text: '세션 ' + rows.length }), h('span', { class: 'eb', text: '단계 · 컨텍스트' }), foldBtn(false)));
    var list = h('div', { class: 'nav-list' });
    if (!rows.length && loadedOnce) list.appendChild(EmptyState({ legacy: 's-empty', text: '아직 세션이 없어요. 새 작업을 시작하면 여기에 생겨요.' }));
    rows.forEach(function (s) {
      var st = sideStatus(s), p = firstPending(s);
      var onThis = cur === '/s/' + encodeURIComponent(s.id) || (p && cur === '/r/' + encodeURIComponent(p.rid));
      var steps = L ? L.stepsOf(s) : [];
      var bar = null;
      if (steps.length) {
        var now = steps.filter(function (x) { return x.state === 'now'; })[0];
        bar = h('span', { class: 'bar', role: 'img', 'aria-label': '진행 순서 ' + steps.length + '단계' + (now ? ', 지금 ' + now.name : '') },
          steps.map(function (x) { return h('i', { class: x.state === 'now' ? 'n' : x.state === 'done' || x.state === 'skipped' ? 'd' : '', title: x.name + ' · ' + x.label }); }));
      }
      list.appendChild(link('/s/' + encodeURIComponent(s.id), { class: 'srow' + (s.status === 'ended' ? ' ended' : ''), 'aria-current': onThis ? 'page' : null },
        memRing(s),
        h('span', { class: 'sinfo' },
          h('span', { class: 'n', text: sessionTitle(s) }),
          bar,
          h('small', { class: st.tone === 'attn' || st.fix ? 'w' : st.tone === 'fail' || st.tone === 'unk' || st.tone === 'err' ? 'bk ' + st.tone : '', title: st.text, text: st.text }))));
    });
    nav.appendChild(list);
    var foot = h('div', { class: 'nav-foot' });
    foot.appendChild(link(newHref(), { class: 'snew', text: '+ 새 작업' }));
    nav.appendChild(foot);
    patchChildren(sideEl, [nav]);
  }
  /* Post 세션 목록: 위에 걸러보기(전체·내 차례·일하는 중·끝남), 행마다 사람 아바타 + 기억 링 + 제목 + 상태 기호·문구 + 단계 막대.
     고른 걸러보기는 이 파일이 쥐고, 누름은 sideEl 한 곳에서 받는다(patchChildren 이 옛 노드의 핸들러를 남기므로 노드마다 핸들러를 달지 않는다). */
  var postFilter = 'all';
  // L5: 걸러보기 탭이 넘칠 때만 오른쪽 끝을 흐린다(살아 있는 DOM 을 찾아 본다 — 다시 그릴 때 노드가 바뀌어도 어긋나지 않게)
  function syncFtabsNow() {
    var sc = sideEl && sideEl.querySelector('.po-ftabs-scroll');
    if (!sc || !sc.classList) return;
    var over = sc.scrollWidth > sc.clientWidth + 1;
    sc.classList.toggle('fade', over && sc.scrollLeft + sc.clientWidth < sc.scrollWidth - 1);
  }
  /* J6: 고른 프로젝트 밖의 세션을 주소로 열면(다른 프로젝트 세션 링크·알림) 거른 목록에 지금 세션이 없어 어디인지 안 보였다.
     보는 프로젝트(고른 값)는 바꾸지 않고, 지금 세션 한 줄만 목록 맨 위에 「다른 프로젝트 · 이름」 표와 함께 덧붙인다. 걸러보기 숫자에는 안 센다. */
  function postGuest(rows) {
    if (!isPostTheme() || !route || route.name !== 'session') return null;
    var s = sessions.get(route.id);
    if (!s || rows.some(function (x) { return x.id === s.id; })) return null;
    var f = repoOf(s.cwd);
    return { s: s, tag: { kind: 'other', text: '다른 프로젝트' + (f ? ' · ' + f.name : '') } };
  }
  function postSideList(rows, cur) {
    var L = window.BHLogic, PL = window.BHPostLogic, PS = window.BHPostScene, guest = postGuest(rows);
    var states = rows.map(function (s) { return PL.stateOf(s, L); }), cnt = PL.filterCounts(states), tags = projectScope().tag;
    if (guest) { tags = Object.assign({}, tags); tags[guest.s.id] = guest.tag; }
    var tabs = Segmented({ label: '세션 걸러보기', role: 'tablist', legacy: 'po-ftabs', value: postFilter, after: foldBtn(false), options: PL.FILTERS.map(function (f) {
      return { value: f.id, text: (f.short || f.label) + ' ' + cnt[f.id], attrs: { 'data-pf': f.id, 'aria-label': f.label + ' ' + cnt[f.id] } };  // 보이는 글은 short 가 있으면 그것(판정 E1 나 — 접힌 목록과 같은 「내 차례」), 읽는 이름은 그대로
    }) });
    // L5: 글자 폭 탭을 가로로 밀어 보고, 넘칠 때만 오른쪽 끝을 흐린다. 접기 단추는 밀리는 칸 밖 오른쪽 끝에 고정.
    var tabScroll = h('div', { class: 'po-ftabs-scroll' });
    Array.prototype.slice.call(tabs.querySelectorAll('[role="tab"]')).forEach(function (b) { tabScroll.appendChild(b); });
    tabs.insertBefore(tabScroll, tabs.firstChild);
    tabScroll.addEventListener('scroll', syncFtabsNow);
    function revealSelected() {
      var sel = tabScroll.querySelector('[role="tab"][aria-selected="true"]');
      if (sel && sel.scrollIntoView) sel.scrollIntoView({ inline: 'nearest', block: 'nearest' });
    }
    if (window.requestAnimationFrame) window.requestAnimationFrame(revealSelected); else setTimeout(revealSelected, 0);
    setTimeout(syncFtabsNow, 80);  // 그려진 뒤 폭이 잡히면 넘침·흐림을 다시 본다
    if (window.ResizeObserver) new window.ResizeObserver(syncFtabsNow).observe(tabScroll);
    var list = h('div', { class: 'nav-list', role: 'tabpanel' });
    var shown = 0, endedShown = 0;
    if (guest) { rows = [guest.s].concat(rows); states = [PL.stateOf(guest.s, L)].concat(states); }
    rows.forEach(function (s, i) {
      var state = states[i];
      if (!(guest && i === 0) && !PL.filterMatch(postFilter, state)) return;  // 덧붙인 지금 세션 줄은 걸러보기와 상관없이 보인다
      if (!(guest && i === 0)) shown++;
      if (s.status === 'ended') endedShown++;
      var st = sideStatus(s), p = firstPending(s), steps = L.stepsOf(s);
      var onThis = cur === '/s/' + encodeURIComponent(s.id) || (p && cur === '/r/' + encodeURIComponent(p.rid));
      var bar = null;
      if (steps.length) {
        var now = steps.filter(function (x) { return x.state === 'now'; })[0];
        bar = h('span', { class: 'bar', role: 'img', 'aria-label': '진행 순서 ' + steps.length + '단계' + (now ? ', 지금 ' + now.name : '') },
          steps.map(function (x) { return h('i', { class: x.state === 'now' ? 'n' : x.state === 'done' || x.state === 'skipped' ? 'd' : '', title: x.name + ' · ' + x.label }); }));
      }
      var row = link('/s/' + encodeURIComponent(s.id), { class: 'srow po-si po-si-' + state + (s.status === 'ended' ? ' ended' : ''), 'aria-current': onThis ? 'page' : null, 'aria-keyshortcuts': 'Delete' },
        listAvatar(s, state),
        h('span', { class: 'sinfo' },
          h('span', { class: 'n', text: sessionTitle(s) }),
          h('small', { class: 'po-ss', title: st.text, 'data-color-role': state === 'turn' ? turnTone(s) || null : st.tone === 'err' ? 'err' : null }, PS.badge(state, state === 'turn' ? turnTone(s) || null : null), PL.statusText(st.text), projectTagEl(s, tags)),
          bar ? h('span', { class: 'po-sbar' }, bar) : null));  // 기억 사용량은 아바타를 감싸는 고리와 마우스를 올렸을 때의 설명(L3·L4, 2026-11-30 사용자 결정)
      list.appendChild(removableRow(s, row));
    });
    if (rows.length === (guest ? 1 : 0) && loadedOnce) list.appendChild(EmptyState({ legacy: 's-empty', text: guest ? '보는 프로젝트에는 아직 세션이 없어요.' : '아직 세션이 없어요. 새 작업을 시작하면 여기에 생겨요.' }));
    else if (rows.length > (guest ? 1 : 0) && !shown) list.appendChild(EmptyState({ legacy: 's-empty', text: '이 걸러보기에 맞는 세션이 없어요.' }));
    return h('nav', { class: 'nav po-slist', 'aria-label': '세션 목록' }, h('a', { class: 'po-skip', href: '#main', 'data-skip': '1', text: '세션 목록 건너뛰기' }), tabs, list, tidyArea(endedShown), h('div', { class: 'nav-foot' }, link(newHref(), { class: 'snew', text: '+ 새 작업' })));
  }
  /* ---------- 세션 목록에서 지우기(2026-12-01 사용자 결정, 세션 지우기 시안 C) ----------
     콘솔 목록에서만 뺀다(서버 store.remove). Claude 대화 기록 파일 · git 브랜치 · 저장소 파일은 지우지 않는다.
     일하는 중 · 시작하는 중 · 답 기다림 세션은 서버가 removeBlockedReason 을 내려 주고, 버튼은 잠긴 채 그 이유를 보여 준다.
     하나 지우기: 줄에 마우스를 올리거나 초점이 오면 오른쪽 위 휴지통 IconButton, 오른쪽 클릭 메뉴, Delete · Backspace 키. 누르면 바로 지우고 6초 동안 「되돌리기」.
     정리: 목록 끝(「+ 새 작업」 바로 위) 「끝난 세션 정리」(보이는 목록에 끝난 세션이 있을 때만) → 끝난 세션 줄 오른쪽 위(휴지통 자리)에 체크 칸, 줄 배치는 그대로 → 확인 대화상자(R-DIALOG-2, 한꺼번에 지운 것은 되돌리기가 없다).
     목록은 patchChildren 이 옛 노드를 남기므로 줄 안 버튼에는 핸들러를 달지 않고 sideEl 한 곳에서 받는다(onSideRemove*). */
  var tidyMode = false, tidySel = {};
  function tidyArea(endedShown) {
    if (tidyMode) return tidyBar();
    if (!endedShown) return null;
    // ui-allow R-COPY-2: 2026-12-01 사용자 결정(세션 지우기 시안 C 후속)의 버튼 이름 「끝난 세션 정리」(정리 모드로 들어가는 버튼)
    return h('div', { class: 'po-tidyfoot' }, Button({ variant: 'secondary', size: 'sm', legacy: 'po-tidy', text: '끝난 세션 정리', attrs: { 'data-tidy': '1', title: '끝난 세션을 골라 한꺼번에 지워요' } }));
  }
  function tidyIds() {
    return Object.keys(tidySel).filter(function (id) { var s = sessions.get(id); return tidySel[id] && s && s.status === 'ended'; });
  }
  function tidyBar() {
    if (!tidyMode) return null;
    var n = tidyIds().length;
    return h('div', { class: 'po-tidybar' },
      h('p', { class: 'po-tidy-t', role: 'status', text: '끝난 세션 ' + n + '개 골랐어요' }),
      ButtonGroup({ legacy: 'po-tidy-acts', children: [
        Button({ variant: 'secondary', size: 'sm', legacy: 'po-tidy-cancel', text: '취소하기', attrs: { 'data-tidy-cancel': '1' } }),
        Button({ variant: 'danger', size: 'sm', legacy: 'po-rmgo', text: n + '개 지우기', disabled: !n, attrs: { 'data-tidy-go': '1' } })] }));
  }
  function removableRow(s, row) {
    // 정리 모드: 끝난 세션 줄만 오른쪽 위(휴지통이 뜨는 자리)에 체크 칸. 다른 줄은 그대로라 배치가 움직이지 않는다
    var blocked = s.removeBlockedReason || '', pick = tidyMode && s.status === 'ended';
    return h('div', { class: 'po-srw', 'data-sid': s.id, 'data-remove-blocked': blocked ? '1' : null, 'data-picking': pick ? 'true' : null }, row,
      pick ? h('label', { class: 'po-spick', title: sessionTitle(s) + ' 고르기' },
        h('input', { type: 'checkbox', 'data-pick': s.id, 'aria-label': sessionTitle(s) + ' 고르기', checked: !!tidySel[s.id] }),
        withClass(UI.icon('check', 14), 'po-spick-mark'))
      : tidyMode ? null : IconButton({ icon: 'trash', label: '목록에서 지우기', size: 32, legacy: 'po-srm',
        attrs: { 'data-srm': s.id, title: blocked || '목록에서 지우기', disabled: !!blocked } }));
  }
  function withClass(el, c) { el.setAttribute('class', c); return el; }
  function syncTidyChecks() {  // patchChildren 은 속성만 고치니, 체크 상태(속성 아닌 값)는 그린 뒤 맞춘다
    if (!sideEl || !tidyMode) return;
    Array.prototype.forEach.call(sideEl.querySelectorAll('input[data-pick]'), function (c) { c.checked = !!tidySel[c.getAttribute('data-pick')]; });
  }
  /* 아래 상태 알림(6초). 되돌리기가 있으면 그 버튼 하나. 다른 알림이 오면 바꿔 단다. */
  var toastEl = null, toastTimer = 0;
  function hideToast() { clearTimeout(toastTimer); if (toastEl) { toastEl.hidden = true; clear(toastEl); } }
  function showToast(text, undo) {
    if (!toastEl) { toastEl = h('div', { class: 'po-toast', role: 'status', 'aria-live': 'polite', hidden: true }); document.body.appendChild(toastEl); }
    clearTimeout(toastTimer); clear(toastEl);
    toastEl.appendChild(h('span', { class: 'po-toast-t', text: text }));
    if (undo) toastEl.appendChild(Button({ variant: 'secondary', size: 'sm', legacy: 'po-toast-undo', text: '되돌리기', onClick: function () { hideToast(); undo(); } }));
    toastEl.hidden = false;
    toastTimer = setTimeout(hideToast, 6000);
  }
  function viewingSession(id) { return !!route && route.name === 'session' && route.id === id; }
  function rowLinkOf(id) { var w = sideEl && sideEl.querySelector('.po-srw[data-sid="' + (window.CSS && CSS.escape ? CSS.escape(id) : id) + '"]'); return w ? w.querySelector('a.srow') : null; }
  function dropLocal(id) {
    sessions.delete(id); delete tidySel[id];
    if (view && view.onRemoved) view.onRemoved(id);
  }
  function removeOne(id, focusNext) {
    var s = sessions.get(id);
    if (!s) return;
    if (s.removeBlockedReason) { showToast(s.removeBlockedReason); return; }
    var title = sessionTitle(s), next = null;
    if (focusNext) {
      var w = sideEl.querySelector('.po-srw[data-sid="' + (window.CSS && CSS.escape ? CSS.escape(id) : id) + '"]');
      var sib = w && (w.nextElementSibling || w.previousElementSibling);
      next = sib && sib.getAttribute('data-sid');
    }
    api('DELETE', '/api/sessions/' + encodeURIComponent(id), {}).then(function () {
      dropLocal(id);
      if (viewingSession(id)) go('/');
      scheduleSide();
      showToast('「' + title + '」 을 지웠어요', function () {
        api('POST', '/api/sessions/' + encodeURIComponent(id) + '/restore', {}).then(function (m) {
          mergeSession(m); scheduleSide();
          if (view && view.onData) view.onData();
        }, function (e) { showToast(e.message || '되돌리지 못했어요.'); });
      });
      if (next) setTimeout(function () { var a = rowLinkOf(next); if (a) a.focus(); }, 80);
    }, function (e) { showToast(e.message || '지우지 못했어요.'); });
  }
  function confirmTidy() {
    var ids = tidyIds();
    if (!ids.length) return;
    var dlg = null;
    var cancel = Button({ variant: 'secondary', legacy: 'btn', text: '취소하기', onClick: function () { dlg.dismiss(); } });
    var goBtn = Button({ variant: 'danger', legacy: 'po-rmgo', text: '지우기', onClick: function () { dlg.close(true); removeMany(ids); } });
    dlg = UI.Dialog({ title: '끝난 세션 ' + ids.length + '개를 목록에서 지울까요?',
      body: h('p', { text: '콘솔 목록에서만 빠지고 대화 기록과 저장소 파일은 그대로예요. 한꺼번에 지우면 되돌리기 버튼이 나오지 않아요.' }),
      actions: [cancel, goBtn], legacy: 'modal', backLegacy: 'modal-back', headLegacy: 'modal-head', titleLegacy: 'sect-h modal-h', closeLegacy: 'modal-x', closeTitle: '닫기 (Esc)', actionsLegacy: 'btn-row mt-24',
      opener: function () { return sideEl.querySelector('[data-tidy-go]') || sideEl.querySelector('[data-tidy]'); } });
    dlg.open();
  }
  function removeMany(ids) {
    api('POST', '/api/sessions/remove', { ids: ids }).then(function (res) {
      var gone = (res && res.removed) || [], left = (res && res.blocked) || [];
      gone.forEach(dropLocal);
      tidyMode = false; tidySel = {};
      if (route && route.name === 'session' && gone.indexOf(route.id) >= 0) go('/');
      scheduleSide();
      showToast('끝난 세션 ' + gone.length + '개를 지웠어요' + (left.length ? '. ' + left.length + '개는 지우지 못했어요' : ''));
      setTimeout(function () { var b = sideEl.querySelector('[data-tidy]'); if (b) b.focus(); }, 80);
    }, function (e) { showToast(e.message || '지우지 못했어요.'); });
  }
  /* 오른쪽 클릭 메뉴: 고르기 칸 목록(.ptop-combo-list)과 같은 모양. 「세션 열기」, 맨 끝에 위험 색 「목록에서 지우기」. */
  var rowMenu = null;
  function closeRowMenu(refocus) {
    if (!rowMenu) return;
    var m = rowMenu; rowMenu = null;
    document.removeEventListener('mousedown', m.outside, true);
    document.removeEventListener('keydown', m.esc, true);
    window.removeEventListener('resize', m.close);
    if (m.el.parentNode) m.el.parentNode.removeChild(m.el);
    if (refocus) { var a = rowLinkOf(m.sid); if (a) a.focus(); }
  }
  function openRowMenu(id, x, y) {
    closeRowMenu(false);
    var s = sessions.get(id);
    if (!s) return;
    var blocked = s.removeBlockedReason || '';
    var items = [{ act: 'open', text: '세션 열기' }, { act: 'remove', text: '목록에서 지우기', danger: true, off: blocked }];
    var ul = h('ul', { class: 'ptop-combo-list po-smenu', role: 'menu', 'aria-label': sessionTitle(s) + ' 메뉴' }, items.map(function (it) {
      return h('li', { class: 'ptop-combo-opt', role: 'menuitem', tabindex: '-1', 'data-act': it.act, 'data-color-role': it.danger ? 'danger' : null,
        'aria-disabled': it.off ? 'true' : null, title: it.off || null }, h('span', { text: it.text }));
    }));
    document.body.appendChild(ul);
    var r = ul.getBoundingClientRect();
    ul.style.left = Math.max(8, Math.min(x, window.innerWidth - r.width - 8)) + 'px';
    ul.style.top = Math.max(8, Math.min(y, window.innerHeight - r.height - 8)) + 'px';
    var lis = Array.prototype.slice.call(ul.querySelectorAll('[role="menuitem"]'));
    function act(li) {
      if (!li || li.getAttribute('aria-disabled') === 'true') return;
      var a = li.getAttribute('data-act');
      closeRowMenu(a !== 'open');
      if (a === 'open') go('/s/' + encodeURIComponent(id));
      else removeOne(id, true);
    }
    ul.addEventListener('click', function (e) { act(e.target.closest('[role="menuitem"]')); });
    ul.addEventListener('mousemove', function (e) { var li = e.target.closest('[role="menuitem"]'); if (li && document.activeElement !== li) li.focus(); });
    ul.addEventListener('keydown', function (e) {
      var i = lis.indexOf(document.activeElement);
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); lis[(i + (e.key === 'ArrowDown' ? 1 : -1) + lis.length) % lis.length].focus(); }
      else if (e.key === 'Home' || e.key === 'End') { e.preventDefault(); lis[e.key === 'Home' ? 0 : lis.length - 1].focus(); }
      else if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); act(document.activeElement); }
      else if (e.key === 'Tab') { e.preventDefault(); closeRowMenu(true); }
    });
    var m = { el: ul, sid: id,
      outside: function (e) { if (!ul.contains(e.target)) closeRowMenu(false); },
      esc: function (e) { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closeRowMenu(true); } },
      close: function () { closeRowMenu(false); } };
    rowMenu = m;
    document.addEventListener('mousedown', m.outside, true);
    document.addEventListener('keydown', m.esc, true);
    window.addEventListener('resize', m.close);
    lis[0].focus();
  }
  function onSideRemoveClick(e) {
    var t = e.target && e.target.closest ? e.target : null;
    if (!t || !isPostTheme()) return;
    var b;
    if ((b = t.closest('[data-srm]'))) { e.preventDefault(); if (!b.disabled) removeOne(b.getAttribute('data-srm'), true); return; }
    if (t.closest('[data-tidy]')) { tidyMode = !tidyMode; tidySel = {}; scheduleSide(); return; }
    if (t.closest('[data-tidy-cancel]')) { tidyMode = false; tidySel = {}; scheduleSide(); setTimeout(function () { var x = sideEl.querySelector('[data-tidy]'); if (x) x.focus(); }, 80); return; }
    if ((b = t.closest('[data-tidy-go]'))) { if (!b.disabled) confirmTidy(); return; }
    if ((b = t.closest('input[data-pick]'))) { tidySel[b.getAttribute('data-pick')] = b.checked; scheduleSide(); }
  }
  function onSideRemoveKey(e) {
    if ((e.key !== 'Delete' && e.key !== 'Backspace') || e.isComposing || !isPostTheme() || tidyMode) return;
    var a = e.target && e.target.closest ? e.target.closest('.po-srw > a.srow') : null;
    if (!a) return;
    e.preventDefault();
    removeOne(a.parentNode.getAttribute('data-sid'), true);
  }
  function onSideMenu(e) {
    var w = e.target && e.target.closest ? e.target.closest('.po-slist .po-srw') : null;
    if (!w || !isPostTheme()) return;
    e.preventDefault();
    var x = e.clientX, y = e.clientY;
    if (!x && !y) { var r = w.getBoundingClientRect(); x = r.left + 16; y = r.bottom; }  // 키보드(메뉴 키 · Shift+F10)로 열면 줄 아래
    openRowMenu(w.getAttribute('data-sid'), x, y);
  }
  /* Post 세션 목록을 그린 뒤: 접기 단추 포커스 되돌리기, 그리고 화면(주소)이 바뀌었을 때만 지금 세션 줄이 목록 창 안에 보이게 한다
     (세션이 수십 개면 지금 줄이 목록 아래에 묻혀 어디인지 안 보였다. 사용자가 목록을 굴린 뒤에는 건드리지 않는다). */
  var sideShownFor = '';
  function postSideAfter(cur) {
    if (!isPostTheme()) return;
    if (foldRefocus) { foldRefocus = false; var fb = sideEl.querySelector('.fold-btn'); if (fb) fb.focus(); }
    if (sideShownFor === cur) return;
    var rail = sideEl.querySelector('.rail');  // J7: 좁은 화면의 접힌 목록(고리 한 줄, 옆으로 민다)도 지금 세션 고리가 줄 안에 보이게
    var list = rail || sideEl.querySelector('.po-slist .nav-list'), row = list && list.querySelector('[aria-current="page"]');
    if (!list || (!row && !loadedOnce)) return;  // 세션을 아직 못 읽었으면 다음 그리기에서 다시 본다
    var ss = route.name === 'session' ? sessions.get(route.id) : null;
    if (ss && !ss.cwd) return;  // 막 시작한 세션은 내용을 받기 전이라 목록 자리가 아직 아니다 — 받은 뒤 그 자리로 굴린다(먼저 굴리면 줄이 옮겨 가 창 밖에 남았다)
    sideShownFor = cur;
    if (!row) return;
    var lr = list.getBoundingClientRect(), rr = row.getBoundingClientRect();
    if (rail) {  // 넓은 화면 세로 고리는 넘치지 않아 그대로
      if (rail.scrollWidth > rail.clientWidth + 1 && (rr.left < lr.left || rr.right > lr.right)) rail.scrollLeft += rr.left - lr.left - Math.max(0, (rail.clientWidth - row.offsetWidth) / 2);
      return;
    }
    if (rr.top < lr.top || rr.bottom > lr.bottom) list.scrollTop += rr.top - lr.top - Math.max(0, (list.clientHeight - row.offsetHeight) / 2);
  }
  /* 걸러보기 탭(role=tablist): 방향키·Home·End 로 고르고, 고른 탭만 Tab 이 선다(나머지는 tabindex -1) */
  function onPostFilterKey(e) {
    var b = e.target && e.target.closest ? e.target.closest('[data-pf]') : null;
    if (!b || ['ArrowLeft', 'ArrowRight', 'Home', 'End'].indexOf(e.key) < 0) return;
    var ids = window.BHPostLogic.FILTERS.map(function (f) { return f.id; }), i = ids.indexOf(b.getAttribute('data-pf'));
    i = e.key === 'Home' ? 0 : e.key === 'End' ? ids.length - 1 : (i + (e.key === 'ArrowRight' ? 1 : -1) + ids.length) % ids.length;
    e.preventDefault();
    postFilter = ids[i]; sideShownFor = ''; renderSide();
    var t = sideEl.querySelector('[data-pf="' + ids[i] + '"]'); if (t) t.focus();
  }
  function onPostFilter(e) {
    var b = e.target && e.target.closest ? e.target.closest('[data-pf]') : null;
    if (!b) return;
    postFilter = b.getAttribute('data-pf'); sideShownFor = ''; scheduleSide();
  }
  function renderRail(d, cur) {
    var n = d.todo.length, rows = sortedSessions(), countHref = d.todo.length ? d.todo[0].href : '/', guest = null;
    var railName = '답을 기다리는 일', railUnit = '건', railShort = '';  // Sauce: d.todo(답을 기다리는 일 건수)
    if (isPostTheme() && window.BHPostScene) {
      railName = '내 차례'; railUnit = '명'; railShort = '내 차례';  // 좁은 칸(64px)에도 같은 이름을 쓴다  // Post: 걸러보기 「내 차례」(세션 수 — 답 기다림 + 막힘 + 확인 못 함)와 같은 수 — 접으면 숫자가 바뀌지 않게
      var turnRows = rows.filter(function (s) { return window.BHPostLogic.filterMatch('turn', window.BHPostLogic.stateOf(s, window.BHLogic)); });
      n = turnRows.length;
      if (!d.todo.length && turnRows.length) countHref = '/s/' + encodeURIComponent(turnRows[0].id);
      guest = postGuest(rows);  // J6: 다른 프로젝트 세션을 보고 있으면 그 고리도 맨 앞에(숫자에는 안 센다)
      if (guest) rows = [guest.s].concat(rows);
    }
    return h('nav', { class: 'rail', 'aria-label': '세션 목록 (접힘)' },
      isPostTheme() ? h('a', { class: 'po-skip po-skip-rail', href: '#main', 'data-skip': '1', text: '세션 목록 건너뛰기' }) : null,  // Post: 접힌 칸(좁은 화면은 늘 접힘)도 세션마다 고리가 있어 펼친 목록처럼 건너뛰게 한다
      foldBtn(true),
      link(countHref, { class: 'rail-count' + (n ? ' has' : ''), 'aria-label': railName + ' ' + n + railUnit, title: railName + ' ' + n + railUnit },
        h('span', { class: 'n', text: String(n) }), h('span', { class: 'l', text: railShort || railName, 'aria-hidden': 'true' })),
      rows.map(function (s) {
        var st = sideStatus(s), p = firstPending(s), name = sessionTitle(s);
        var onThis = cur === '/s/' + encodeURIComponent(s.id) || (p && cur === '/r/' + encodeURIComponent(p.rid)), say = name + ' · ' + st.text + (guest && guest.s === s ? ' · ' + guest.tag.text : '');
        return link('/s/' + encodeURIComponent(s.id), { class: 'rail-ring' + (st.tone === 'attn' ? ' turn' : st.tone === 'fail' || st.tone === 'unk' || st.tone === 'err' ? ' bk ' + st.tone : '') + (s.status === 'ended' ? ' ended' : ''), 'data-color-role': st.tone === 'attn' ? turnTone(s) || null : null, 'aria-label': say, title: say, 'aria-current': onThis ? 'page' : null },
          isPostTheme() && window.BHPostScene ? window.BHPostScene.avatar(s.id, window.BHPostLogic.stateOf(s, window.BHLogic), { size: 'sm', name: sessionTitle(s) }) : h('span', { class: 'ring unk' }, h('b', { text: '?' })));  // Post: 접힌 칸에도 그 세션의 사람
      }),
      h('span', { class: 'rail-sp' }),
      link(newHref(), { class: 'rail-add', 'aria-label': '새 작업', title: '새 작업' }, icon('plus', 14)));
  }
  document.addEventListener('keydown', function (e) {
    if (e.key !== '[' || e.isComposing || e.keyCode === 229 || e.ctrlKey || e.metaKey || e.altKey) return;
    var t = e.target, tag = t && t.tagName;
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || (t && t.isContentEditable)) return;
    e.preventDefault();
    setCollapsed(!isCollapsed());
  });

  /* ---------- 공통 조각 ---------- */
  function topline(left) {
    return h('div', { class: 'topline' }, left ? h('span', { class: 'wrap-any', text: left }) : null);
  }
  function backToSession(sid, label) {
    return sid ? linkButton('/s/' + encodeURIComponent(sid), { variant: 'secondary', legacy: 'linkbtn', text: label || '세션으로 돌아가기' }) : linkButton('/', { variant: 'secondary', legacy: 'linkbtn', text: '처음 화면으로' });
  }
  function missingView(root) {
    root.appendChild(stateBox('warn', '이 주소의 화면이 없어요', '주소를 다시 확인하거나 처음 화면으로 이동해 주세요.', linkButton('/', { variant: 'primary', legacy: 'btn', text: '처음 화면으로' })));
  }

  /* ---------- 홈과 갈래 화면 조각(flow-ui.js) ---------- */
  var ui = window.BHFlowUI.create({
    h: h, clear: clear, api: api, qs: qs, listOf: listOf, icon: icon, link: link, linkButton: linkButton, go: go, sessions: { values: scopedSessions }, requests: requests,  // 홈·산출물은 Post 에서 고른 프로젝트의 세션만(#1070)
    baseName: baseName, fmtSize: fmtSize, clock: clock, safeHttp: safeHttp, mergeSession: mergeSession, refreshSession: refreshSession,
    kindOf: kindOf, isPlan: isPlan, skillLabel: skillLabel, requestTitle: requestTitle, topline: topline,
    startNew: function (text) { if (text && text.trim()) draft.text = text.trim(); go('/new'); }, stateBox: stateBox, loadingBox: loadingBox,
    loaded: function () { return loadedOnce; }, conn: function () { return conn.state; },
    troubleScope: troubleScope, projectPath: function () { var pj = isPostTheme() ? postProject() : null; return pj ? pj.path : ''; }  // Cozy Office 프로젝트 거르기(J11)
  });
  /* 판이 바뀐 뒤 처음 여는 홈에 "이번에 바뀐 것" 카드 하나(#647). 서버가 지난번 본 판과 비교해 줄 것만 주고, [알겠어]로 본 판을 남긴다.
     첫 실행 화면이 뜨는 동안에는 부르지도 않는다(boot). 카드를 못 읽으면 홈은 그대로다. */
  var whatsNew = null, whatsSlot = null, whatsMore = false, whatsNote = '', whatsStarted = false;
  function loadWhatsNew() {
    if (whatsStarted) return; whatsStarted = true;
    api('GET', '/api/whats-new').then(function (d) {
      whatsNew = d && d.items && d.items.length ? d : null;
      if (whatsSlot) drawWhatsNew();  // 홈을 떠나면 destroy 가 whatsSlot 을 비운다
    }, function () { /* 못 읽으면 카드를 안 띄운다 */ });
  }
  function drawWhatsNew() {
    var slot = whatsSlot; if (!slot) return;
    clear(slot);
    if (!whatsNew || introWanted()) return;
    var items = whatsNew.items, shown = items, total = 0, cut = items.length;
    items.forEach(function (it, i) { total += it.lines.length; if (total > 8 && cut === items.length && i > 0) cut = i; });
    if (!whatsMore && cut < items.length) shown = items.slice(0, cut);
    var body = h('div', { class: 'wn-list' }, shown.map(function (it) {
      return h('div', { class: 'wn-ver', 'data-wn-ver': it.version, title: '하네스 ' + it.version },  // 판 번호는 글로 보이지 않고 마우스를 올리면 나온다(#794)
        h('ul', null, it.lines.map(function (t) { return h('li', { text: t }); })));
    }));
    var acts = [Button({ variant: 'primary', legacy: 'pill dark', text: '확인하기', attrs: { 'data-wn-ok': '1' }, onClick: function () {
      api('POST', '/api/whats-new/seen', {}).then(function () { whatsNew = null; whatsNote = ''; drawWhatsNew(); },
        function (e) { whatsNote = '본 버전을 남기지 못했어요 · ' + (e && e.message || ''); drawWhatsNew(); });
    } })];
    if (cut < items.length) acts.unshift(Button({ variant: 'secondary', legacy: 'pill ghost', text: whatsMore ? '접기' : '펼치기', attrs: { 'data-wn-more': '1', 'aria-expanded': String(whatsMore) }, onClick: function () { whatsMore = !whatsMore; drawWhatsNew(); } }));
    slot.appendChild(h('section', { class: 'wn', 'data-whats-new': '1' },
      h('span', { class: 'eb accent', text: '이번에 바뀐 것' }),
      h('h2', { text: '하네스 새 소식' }),
      body,
      whatsNote ? h('p', { class: 'wn-note', text: whatsNote }) : null,
      ButtonGroup({ legacy: 'wn-acts', children: acts })));
  }
  /* Post 테마 장면(theme-post.js)에 올릴 세션 줄. 상태·단계는 post-logic.js 의 stateOf·stationOf(가이드 6.1·6.2) — 아바타와 같은 규칙이다. 끝난(ended) 세션도 그린다(상태 done — 쉬는 자리·「끝낸 일」). 장면에서 빠지는 건 지운 세션뿐이다. */
  /* t 는 "그 상태가 된 때" 다: 손 든(내 차례·막힘·확인 못 함) 사람은 손을 든 때, 끝낸 사람은 끝낸 때. 그 상태에 있는 동안 바뀌지 않는다.
     updatedAt 은 기다리는 동안에도 오른다(알림 훅·분마다 PR 다시 읽기의 touch). 그것을 쓰면 가장 오래 기다린 사람·자동 줌·핀 조명·자리 순서가 저절로 바뀌었다.
     서버에는 상태가 된 시각이 없어(상태 판정이 여기 post-logic.js 에 있다) 처음 그 상태로 본 때의 updatedAt 을 기억해 둔다. 그 상태를 떠나면 지운다. */
  var sceneSince = {};  // 세션 id → { k: 'ask' | 'done', t }
  var SCENE_ASK = { turn: 1, blocked: 1, unk: 1 };
  function sceneSinceOf(s, state) {
    var k = SCENE_ASK[state] ? 'ask' : state === 'done' ? 'done' : '';
    if (!k) { delete sceneSince[s.id]; return s.updatedAt; }
    var m = sceneSince[s.id];
    if (!m || m.k !== k) m = sceneSince[s.id] = { k: k, t: s.updatedAt };
    return m.t;
  }
  /* 끝난(ended) 세션은 카페 자리(번들 seating.ts CAPACITY done 6 + rest 4)에 들어가는 만큼만, 최근에 끝낸 것부터 올린다. 넘치면 같은 자리(완료 첫 칸·소파 첫 칸)에 새 얼굴이 계속 바뀌어 떴다.
     지금 보는(고른) 세션은 늘 넣는다: 작은 창에서 끝난 세션을 눌러 띄운 메모가 그 사람을 잃지 않게. */
  var CAFE_ROOM = 10, scenePin = null;
  function sceneList() {
    var L = window.BHLogic, PL = window.BHPostLogic, out = [], ended = {}, idle = 0, otherDone = 0;
    sortedSessions().forEach(function (s) {
      var title = sessionTitle(s), state = PL.stateOf(s, L);
      if (state === 'done' && s.status === 'ended') ended[s.id] = 1; else if (state === 'done') otherDone++; else if (state === 'idle') idle++;
      out.push({ id: s.id, title: title, state: state, tone: turnTone(s), station: PL.stationOf(s, L), tag: title.length > 7 ? title.slice(0, 6) + '…' : title, flow: PL.teamFlowOf(s), t: sceneSinceOf(s, state) });
    });
    var gone = out.filter(function (x) { return ended[x.id]; }), room = Math.max(0, CAFE_ROOM - idle - otherDone);
    if (gone.length <= room) return out;
    var keep = gone.slice().sort(function (a, b) { return (Number(b.t) || 0) - (Number(a.t) || 0) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0); }).slice(0, room).map(function (x) { return x.id; });
    if (scenePin && ended[scenePin] && keep.indexOf(scenePin) < 0) { if (keep.length) keep[keep.length - 1] = scenePin; else keep.push(scenePin); }
    return out.filter(function (x) { return !ended[x.id] || keep.indexOf(x.id) >= 0; });
  }
  /* 장면 붙이기: 사무실 장면이 실렸으면 그것으로, 아니면 옛 라인아트 장면(static/post/)으로. 사무실 장면의 말풍선은 제목을 textContent 로 쓴다(HTML 로 해석하지 않는다). */
  function attachScene(host, extra) {  // extra: 홈의 메모가 받는 장면 콜백 — onFocus(f)(보는 사람 머리 가운데 좌표·반지름 {id,x,y,r} | null) · onPick(id, via) · onBackground() · onOverview()
    var PS = window.BHPostScene, O = window.BHOfficeScene;
    return PS.attach(host, Object.assign({ list: sceneList, onNavigate: function (href) { go(href); } }, extra || {}), O || null);
  }
  var postScene = null;  // Post 테마 장면 제어(theme-post.js). 홈을 떠나면 destroy 한다(세션·요청 화면의 Post 배치는 sessionView·requestView 안)
  /* Post 의 오늘 화면(post-home.js). 틀(레일·위쪽 줄)은 renderSide 가 맡고 여기는 본문만 그린다. 장면은 "사무실" 패널 안에 붙는다. */
  var postHome = null;
  function postHomeView(root) {
    if (!postHome) postHome = window.BHPostHome.create({ h: h, clear: clear, link: link, linkButton: linkButton, L: window.BHLogic, home: ui.homeKit, questionCards: questionCards, kindOf: kindOf, isPlan: isPlan, turnTone: turnTone,
      sceneList: sceneList, pinScene: function (id) { scenePin = id || null; }, projectTag: function (s) { return projectTagEl(s); }, requestTitle: requestTitle, skillLabel: skillLabel, waited: function (v) { var m = minutesSince(v); return m != null && m >= 1440 ? Math.floor(m / 1440) + '일째' : waitedText(v).replace(/^ · /, ''); }, projectOf: function () { var pj = postProject(); return pj ? pj.name : projectWant && projectWant.all ? '모든 저장소' : projectOf(); },  // 날짜 줄: 고른 프로젝트(#1070). 모든 저장소를 보면 그렇게(첫 세션 폴더 이름으로 채우지 않는다)  // Post 홈 덱·메모: 하루가 넘으면 "72시간째" 대신 "3일째"
      loaded: function () { return loadedOnce && (repos.tried || !isPostTheme()); }, conn: function () { return conn.state; }, stateBox: stateBox, loadingBox: loadingBox });  // 저장소 판정 전에는 거르기 전 숫자를 그리지 않는다(#1070)
    var sceneHost = h('div', { class: 'po-stage', 'data-ui': 'illust', hidden: true });
    var hv = null;
    // 장면에서 사람·「내 차례」·「끝낸 일」 을 누르면 세션으로 가지 않고 그 사람의 메모(post-home.js onPick), 메모의 링크로 간다. onPick 을 주면 번들은 onNavigate 를 작은 창 목록의 「가서 …」 버튼에서만 부른다(그때는 바로 세션으로)
    // 홈을 떠나면(destroy) hv 를 비운다. 작은 창(PiP)의 장면은 홈보다 오래 살아 이 콜백을 그대로 쥐고 있으니, 그때 누른 사람은 메모 대신 그 세션으로 바로 간다
    postScene = attachScene(sceneHost, { onFocus: function (f) { if (hv && hv.onFocus) hv.onFocus(f); },
      onPick: function (id, via) { scenePin = id; if (hv && hv.onPick) { hv.onPick(id, via); return; } try { window.focus(); } catch (e) { console.debug('본 창을 앞으로 못 가져옴', e); } go('/s/' + encodeURIComponent(id)); },
      onBackground: function () { if (hv && hv.onBackground) hv.onBackground(); },
      onOverview: function () { if (postScene && postScene.noteOverview) postScene.noteOverview(); if (hv && hv.onOverview) hv.onOverview(); } });
    whatsSlot = h('div', { class: 'wn-slot' });
    var v = hv = postHome.view(root, { sceneHost: sceneHost, whatsSlot: whatsSlot, scene: function () { return postScene; } });
    drawWhatsNew();
    var d0 = v.destroy;
    v.destroy = function () { hv = null; whatsSlot = null; if (postScene) { postScene.destroy(); postScene = null; } d0(); };
    return v;
  }
  function homeView(root) {
    if (isPostTheme() && window.BHPostHome && window.BHPostScene) return postHomeView(root);
    whatsSlot = h('div', { class: 'wn-slot' });
    var rest = h('div');
    var sceneHost = h('div', { class: 'po-stage', 'data-ui': 'illust', hidden: true });
    root.appendChild(sceneHost); root.appendChild(whatsSlot); root.appendChild(rest);
    postScene = window.BHPostScene ? attachScene(sceneHost) : null;
    drawWhatsNew();
    var v = ui.homeView(rest);
    function leave() { whatsSlot = null; if (postScene) { postScene.destroy(); postScene = null; } }
    if (v && v.destroy) { var d0 = v.destroy; v.destroy = function () { leave(); d0(); }; }
    else v = Object.assign({}, v, { destroy: leave });
    return v;
  }
  function docsView(root) { return ui.docsPage(root); }
  /* Post 파이프라인 탭(post-pipeline.js). Sauce 에는 이 탭이 없어서 주소로 들어오면 안내만 한다. */
  var postPipe = null;
  function pipelineView(root) {
    if (!isPostTheme() || !window.BHPostPipeline) {
      root.appendChild(stateBox('warn', '파이프라인은 Cozy Office 테마에서 보여요', '설정에서 테마를 Cozy Office 로 바꾸면 요구사항이 어느 칸에 있는지 볼 수 있어요.', linkButton('/', { variant: 'primary', legacy: 'btn', text: '처음 화면으로' })));
      return null;
    }
    if (!postPipe) postPipe = window.BHPostPipeline.create({ h: h, clear: clear, link: link, linkButton: linkButton, api: api, qs: qs, L: window.BHLogic, PL: window.BHPostLogic,
      sessions: scopedSessions, turnTone: turnTone, loaded: function () { return loadedOnce && repos.tried; }, loadingBox: loadingBox,  // 저장소 판정 뒤에 읽는다(거르기 전 저장소까지 읽지 않게, #1070)
      home: function () { var pj = postProject(); return pj ? pj.path : ''; } });
    return postPipe.view(root);
  }
  /* 문제·해결 기록 화면(trouble.js) */
  var tb = window.BHTrouble.create({ h: h, clear: clear, api: api, qs: qs, link: link, linkButton: linkButton, go: go, safeHttp: safeHttp, loadingBox: loadingBox, combo: comboBox, troubleScope: troubleScope });  // 팀 기록 목록도 위 프로젝트 고르기를 따른다(2026-12-02)
  function troubleList(root) { return tb.listView(root); }
  function troubleNew(root) { return tb.newView(root, { draft: route.draft }); }
  function troubleItem(root) { return tb.itemView(root, route.repo, route.number); }

  /* ---------- 승인 도장(Post) ----------
     요청 처리 API 가 성공한 뒤에만 찍는다. 요청 id 별로 한 번이고, 처리된 요청은 카드가 곧 사라지니 인라인 카드는 3초 동안 도장 찍힌 모습을 남긴다.
     { decision, kind, k(단계 번호), flow(팀 갈래), at, until, shown, title, lines } — shown 이 true 면 다시 그릴 때 도장이 또 튕기지 않는다. */
  var stamps = {}, STAMP_MS = 3000;
  function markStamp(rid, kind, decision, info) {
    if (!isPostTheme() || stamps[rid]) return;  // 카드마다 한 번만
    Object.keys(stamps).forEach(function (k) {  // 오래된 도장 정리: 시간이 지났고 요청이 이미 처리됐거나 목록에서 사라진 것(아직 pending 이면 다시 찍히지 않게 남긴다)
      var q = requests.get(k);
      if (!stampActive(k) && !(q && (!q.status || q.status === 'pending'))) delete stamps[k];
    });
    var r = requests.get(rid), s = sessions.get(r && (r.sessionId || r.session_id)), PL = window.BHPostLogic;
    stamps[rid] = { decision: decision, kind: kind, k: s ? PL.stationOf(s, window.BHLogic) : 2, flow: s ? PL.teamFlowOf(s) : '', sid: s && s.id, at: new Date(), until: Date.now() + STAMP_MS, shown: false, title: info && info.title || '', lines: info && info.lines || [] };
    setTimeout(function () { if (view && view.onData) view.onData(); }, STAMP_MS + 100);  // 시간이 지나면 인라인 카드를 거둔다
  }
  /* still: 이미 다 찍힌 도장(다시 그릴 때 또 튕기지 않게). 찍힌 직후 다른 이벤트로 곧바로 다시 그리면(처리 응답 → onRequest) 튕김이 6ms 만에 끊겨
     멈춘 도장만 보였다 — 튕기는 시간(STAMP_ANIM_MS) 안에는 still 로 치지 않고, 새 도장이 지난 시간만큼 앞당겨 이어서 튕긴다(post-session.js seal). */
  var STAMP_ANIM_MS = 400;
  function stampInfo(rid) { var st = stamps[rid]; return st ? Object.assign({}, st, { still: st.shown && Date.now() - st.at.getTime() >= STAMP_ANIM_MS }) : null; }
  function stampActive(rid) { var st = stamps[rid]; return !!(st && Date.now() < st.until); }
  /* 방금 처리돼 이미 pending 이 아닌 인라인 카드의 자리를 지키는 도장 찍힌 카드. 시간이 지났거나 Post 가 아니면 null. */
  function stampStub(rid) {
    if (!stampActive(rid) || !window.BHPostSession) return null;
    var st = stamps[rid], info = stampInfo(rid);
    var box = h('div', { class: 'qgroup po-stub', 'data-ask': rid, 'data-stamped': '1' },
      h('b', { text: st.title || '요청을 처리했어요' }), st.lines.map(function (l) { return h('span', { class: 'sub', text: l }); }));
    window.BHPostSession.stamp(box, info); st.shown = true;
    return box;
  }
  /* 지금 도장이 찍혀 남아 있는 요청들(홈 덱이 처리된 카드를 잠깐 더 보여 줄 때 쓴다) */
  function activeStamps() { return Object.keys(stamps).filter(stampActive).map(function (rid) { return { rid: rid, sid: stamps[rid].sid, kind: stamps[rid].kind, decision: stamps[rid].decision }; }); }

  /* 질문 카드(askCard)와 그 자리에서 고르는 질문 폼(inlineQuestion). 세션 화면과 Post 홈 "내 차례" 카드가 같이 쓴다.
     redraw: 고른 값·보내는 중이 바뀔 때 부르는 다시 그리기, after: 답이 간 뒤 부르는 다시 읽기. 고른 값은 이 묶음 안에서 요청 id 별로 기억한다. */
  function questionCards(redraw, after, opts) {
    function askCard(rid) {
      var r = requests.get(rid);
      if (r && r.status && r.status !== 'pending') return stampStub(rid);
      var q = r && kindOf(r) === 'question', el = r && kindOf(r) === 'elicitation';
      return h('div', { class: 'ask', 'data-ask': rid },
        askHead(r, opts),
        h('b', { text: r ? requestTitle(r) : '확인해야 할 요청이 있어요' }),
        (r ? h('span', { class: 'sub', text: q ? 'AI가 물어본 게 있어요. 답하면 이어서 일해요.' : el ? 'AI가 쓰는 연결 도구가 값을 물어봐요. 답하면 이어서 일해요.' : isPlan(r) ? 'AI가 계획을 세웠어요. 읽어 보고 진행할지 정해 주세요.' : 'AI가 허락을 기다려요. 확인하고 정해 주세요.' })
          : Notice({ role: 'neutral', legacy: 'sub', inline: true, text: '요청 내용을 불러오는 중이거나 읽지 못했어요.' })),
        h('div', { class: 'acts' }, linkButton('/r/' + encodeURIComponent(rid), { variant: 'primary', legacy: 'pill acc', text: r ? (q || el ? '답하기' : isPlan(r) ? '계획 보기' : '승인하기') : '열기' })));
    }
    // 시안 G-13: 질문은 대화 안에서 바로 고른다. 질문이 하나이고 하나만 고르는 것이면 보기를 누르는 순간 답이 간다.
    // 여러 개를 묻거나 여러 개를 고르게 하면 모두 고른 뒤 [답 보내기]. 직접 적은 답은 [직접 적어 답하기](/r/…)에서.
    var qInline = {};  // 요청 id -> { picked: {칸 번호: [고른 것]}, busy, err }
    function inlineQuestion(rid) {
      var r = requests.get(rid);
      if (stampActive(rid) || (r && r.status && r.status !== 'pending')) return stampStub(rid);  // 방금 도장을 찍었으면 서버가 처리됨을 알리기 전에도 도장 찍힌 카드로 둔다
      var qsList = r && kindOf(r) === 'question' ? questionsOf(r) : [];
      if (!qsList.length) return askCard(rid);
      var st = qInline[rid] || (qInline[rid] = { picked: {}, text: {}, busy: false, err: '' }), multi = qsList.length > 1;
      // 시안 G-07: '직접 적기' 를 고르면 그 질문 카드 안에 입력칸이 열리고, 적은 글이 답이 된다. 질문이 이 보기를 안 주면 콘솔이 더한다.
      var OTHER = '직접 적기';
      function typed(i) { return String(st.text[i] || '').trim(); }
      function ans(i, q) {
        var p = (st.picked[i] || []).map(function (x) { return x === OTHER ? typed(i) : x; }).filter(Boolean);
        return q.multiSelect ? p.join(', ') : (p[0] || '');
      }
      function usesOther(i) { return (st.picked[i] || []).indexOf(OTHER) >= 0; }
      function send() {
        var body = {};
        qsList.forEach(function (q, i) { body[q.question] = ans(i, q); });
        st.busy = true; st.err = ''; redraw();
        api('POST', '/api/requests/' + encodeURIComponent(rid) + '/answer', { answers: body }).then(function () {
          st.done = true;
          markStamp(rid, 'question', 'answer', { title: '질문에 답을 보냈어요', lines: qsList.map(function (q) { return (q.question || '질문') + ' → ' + body[q.question]; }) });  // 성공한 뒤에만(Post)
        },
          function (e) { st.err = (e.status === 404 || e.status === 409 || e.status === 410) ? '이미 처리된 질문이에요.' : '전달하지 못했어요: ' + e.message; }).then(function () { st.busy = false; after(); redraw(); });
      }
      var cards = qsList.map(function (q, i) {
        var opts = (q.options || []).slice();
        if (!opts.some(function (o) { return (typeof o === 'string' ? o : o.label) === OTHER; })) opts.push(OTHER);
        var list = h('div', { class: 'qo' }, opts.map(function (o) {
          var label = typeof o === 'string' ? o : o.label, on = (st.picked[i] || []).indexOf(label) >= 0;
          return Option({ legacy: 'qopt', selected: on, disabled: st.busy, attrs: { title: o && o.description || null }, onClick: function () {
            var p = st.picked[i] || [];
            st.picked[i] = q.multiSelect ? (on ? p.filter(function (x) { return x !== label; }) : p.concat(label)) : (on ? [] : [label]);
            if (label === OTHER && !on) st.focus = i;
            if (!multi && !q.multiSelect && st.picked[i].length && !usesOther(i)) send(); else redraw();
          }, children: h('span', { class: 't', text: label }) });
        }));
        var box = h('div', { class: 'q', role: 'group', 'data-q': rid, 'aria-labelledby': 'iq-' + rid + '-' + i },
          h('span', { class: 'eb', text: (multi ? '질문 ' + (i + 1) + ' / ' + qsList.length : '질문') + (q.header ? ' · ' + q.header : '') + (q.multiSelect ? ' · 여러 개 선택' : '') }),
          h('b', { id: 'iq-' + rid + '-' + i, text: q.question || '질문이 있어요' }), list);
        if (usesOther(i)) {
          var box_in = h('input', { class: 'input q-other', 'aria-label': '직접 적은 답', value: st.text[i] || '', placeholder: '예: 구매팀 김OO, 10/28 회의', autocomplete: 'off', disabled: st.busy,
            onInput: function (e) { st.text[i] = e.target.value; syncFoot(); } });
          box.appendChild(box_in);
          if (st.focus === i) { st.focus = null; setTimeout(function () { box_in.focus(); }, 0); }
        }
        return box;
      });
      // 시안 G-07: [답 보내기] 는 카드들 아래 오른쪽 진한 알약. 질문이 하나이고 하나만 고르는 것이면 보기를 누르는 순간 답이 가니 단추가 없다(직접 적을 때는 있다).
      var need = multi || qsList[0].multiSelect || usesOther(0);
      var sendBtn = need ? Button({ variant: 'primary', legacy: 'pill dark', text: '답 보내기', onClick: send }) : null;
      var leftNote = need ? h('span', { class: 'quiet' }) : null;
      function syncFoot() {
        var left = qsList.filter(function (q, i) { return !ans(i, q); }).length;
        if (sendBtn) sendBtn.disabled = st.busy || left > 0;
        if (leftNote) { leftNote.textContent = left ? '아직 답하지 않은 질문이 ' + left + '개 있어요.' : ''; leftNote.hidden = !left; }
      }
      syncFoot();
      var foot = Row({ legacy: 'acts', justify: 'end', attrs: { 'data-q-foot': rid }, children: [leftNote, sendBtn,
        st.err ? h('span', { class: 'note-attn', role: 'alert', text: st.err }) : null] });
      return h('div', { class: 'qgroup', 'data-ask': rid }, cards, foot);
    }
    return { askCard: askCard, inlineQuestion: inlineQuestion, stamped: activeStamps,
      keep: function () { return qInline; }, adopt: function (o) { if (o) qInline = o; } };  // 테마를 바꿔 뷰를 다시 만들 때 고른 값을 넘긴다
  }
  /* 내 차례 카드 머리의 사람 아바타(Post, 가이드 2.2). 눈썹 줄을 그대로 두고 앞에 붙인다. 홈 덱처럼 이미 아바타가 있는 곳은 opts.noAvatar. */
  function askHead(r, opts) {
    var eb = h('span', { class: 'eb', text: '답 기다림' + waitedText(r && (r.createdAt || r.createdAtMs)) });
    if (!isPostTheme() || (opts && opts.noAvatar) || !window.BHPostScene) return eb;
    var sid = r && (r.sessionId || r.session_id);
    return h('div', { class: 'po-ask-h' }, window.BHPostScene.avatar(sid || '', 'turn'), eb);
  }

  /* ---------- 세션 (/s/:id) ---------- */
  function sessionView(root) {
    var id = route.id, detail = null, errored = null, fetching = false, timer = null;
    var COPY_FAIL = '복사하지 못했어요. 위 문구를 직접 골라 복사해 주세요.';  // 막힘 카드 복사 실패(실패 줄만 is-err)
    var memDismissed = {}, termCopyNote = {}, regions = {}, parts = {}, syncLegend = function () {}, placeLegend = function () {}, followVal = '', followNote = '', followErr = false, compactNote = '', compactErr = false, compactFrom = '', compactAt = 0, reportOpen = false, logAll = false, built = false, interruptAsk = false, rw = null, permBusy = false, permNote = '', sent = [], compactSending = false;
    var contInfo = {};  // 쉬는 터미널 세션 이어 가기(#867): 세션별 {state, why, checked, loading, busy, error, text}
    var srsCache = {};  // 작업 폴더별 SRS Status 응답(설정·표준 갈래 세션의 "SRS 상태" 칸)
    var chatAll = false, chatOpen = {}, chatKey = null;  // 앞 대화를 펼쳤는지 · 긴 AI 말을 펼친 것(시각별) · 마지막으로 그린 대화 모양(새 항목 감지)
    var kept = takeCarry('session', id);  // 테마를 바꿔 다시 만드는 중이면 쓰던 입력 상태(이어서 요청 글 · 첨부 · 질문 카드에서 고른 값)
    if (kept) followVal = kept.followVal;

    function cur() { return sessions.get(id) || {}; }
    function fetchDetail() {
      if (fetching) return; fetching = true;
      api('GET', '/api/sessions/' + encodeURIComponent(id)).then(function (d) {
        d = d && d.session ? d.session : d;
        detail = d; errored = null; mergeSession(Object.assign({}, d, { id: id })); scheduleSide(); draw();
      }, function (e) { errored = e; draw(); }).then(function () { fetching = false; });
    }
    function refetchSoon() { clearTimeout(timer); timer = setTimeout(fetchDetail, 250); }

    function draw() {
      var s = cur();
      if (!built) {
        if (errored && errored.status === 404) { clear(root); root.appendChild(stateBox('warn', '세션을 찾을 수 없어요', '이미 끝났거나 목록에서 지워진 세션이에요.', linkButton('/', { variant: 'primary', legacy: 'btn', text: '처음 화면으로' }))); return; }
        if (errored && !s.id) { clear(root); root.appendChild(stateBox('warn', '세션을 불러오지 못했어요', errored.message, Button({ variant: 'primary', legacy: 'btn', text: '다시 시도하기', onClick: function () { errored = null; fetchDetail(); } }))); return; }
        if (!s.id) { clear(root); root.appendChild(loadingBox('세션을 불러오는 중이에요.')); return; }
        build();
      }
      paint(s);
    }

    /* 위에서부터: 제목 블록 · 순서 알약 · 숫자 띠 · 알림 · 새 세션 점검 · (대화 판 + 만든 산출물) · 도구 줄 · 폴더 알림 · 서브에이전트 · 권한 · 파일 · 기록 · 기술 정보 */
    function build() {
      built = true; clear(root); postSig = '';  // 안내판 칸(regions.here)도 새로 만들어지니 지난 서명은 버린다
      post = isPostTheme() && !!window.BHPostSession;  // Post 는 같은 칸들을 3칸(목록 · 대화 판 · 점검 탭)으로 다시 배치한다
      var page = h('div', { class: 'page sess' + (post ? ' po-sess' : '') });
      function region(k, parent) { regions[k] = h('div', { 'data-r': k }); (parent || page).appendChild(regions[k]); return regions[k]; }
      region('memtop');  // 시안 G-18: 기억 배너는 제목 위 맨 꼭대기
      // 시안 G-09·12: 제목 블록(눈썹·제목·상태 줄·순서 알약) 오른쪽에 층 그림. 순서(갈래)가 있을 때만 그림이 보인다.
      var titleCol = h('div', { class: 'titlecol' });
      regions.head = h('div', { 'data-r': 'head' }); regions.stages = h('div', { 'data-r': 'stages' });
      titleCol.appendChild(regions.head); titleCol.appendChild(regions.stages);
      regions.iso = h('div', { class: 'iso', 'aria-hidden': 'true', hidden: true }, ['l1', 'l2', 'l3', 'l4'].map(function (c) { return h('i', { class: 'ly ' + c }); }));
      var titlerow = h('div', { class: 'titlerow' }, titleCol, regions.iso);
      page.appendChild(titlerow);
      ['strip', 'notices'].forEach(function (k) { region(k); });
      // 갈래·도구·점검·문서 칸은 한 번 만들어 두고 세션이 바뀔 때 update 만 부른다. 새 세션 점검은 대화 판 맨 위 카드다(시안 13).
      parts.checks = ui.startChecksPanel();
      parts.flow = ui.flowPanel({ compact: true, onAct: function () { if (/전달했어|이어서 할게/.test(followNote)) { followNote = ''; paintFollowNote(); } } });
      parts.docs = ui.docsPanel(function () { if (parts.docs) syncSide(); });
      // 이어서 요청 입력칸은 다시 그리지 않는다.
      var followAssist = null;
      // 여러 줄 입력칸(Enter 보내기 · Shift+Enter 줄바꿈 · 한글 조합 중 Enter 는 안 보냄) + 첨부(붙여 넣기·끌어 놓기·고르기). attach.js
      var comp = window.BHAttach.composer(h, { id: 'follow', dedupe: isPostTheme(), placeholder: '예: 표의 항목 순서를 바꿔 줘  (/ 로 스킬, @ 로 파일)',
        onInput: function (v) { followVal = v; followNote = ''; paintFollowNote(); },
        onSend: function () { sendFollow(); }, isBlocked: function () { return !!(followAssist && followAssist.isOpen()); } });
      var input = comp.field;
      if (kept) comp.restore(kept.items, followVal);
      followAssist = withAssist(input, function () { return cur().cwd; });
      var btn = Button({ variant: 'primary', size: 'sm', legacy: 'pill dark', text: '보내기', onClick: sendFollow });
      // 시안: 시작 점검 카드 · 대화 · 다음 일 카드가 모두 한 .msgs 안에서 12px 간격으로 이어진다. 대화 칸(msgsList)만 다시 그리고, 점검·갈래 칸은 그대로 둔다.
      regions.msgsList = h('div', { class: 'msgs-list', 'data-r': 'msgs' });
      regions.msgs = h('div', { class: 'msgs' }, parts.checks.el, regions.msgsList, parts.flow.el);
      regions.follow = h('div', { class: 'followbox', 'data-r': 'follow' },
        h('label', { for: 'follow', class: 'sr-only', text: '이 작업에 이어서 요청' }),
        comp.chips,
        h('div', { class: 'comp', 'data-ui': 'field-box' }, followAssist.wrap, comp.pick, btn),
        h('p', { class: 'note-accent', 'data-note': '1', role: 'status' }),
        h('p', { class: 'note-muted', 'data-why': '1' }),
        buildCont());
      comp.bindDrop(regions.follow);
      regions.followInput = input; regions.followBtn = btn; regions.followComp = comp;
      regions.after = ButtonGroup({ legacy: 'acts', attrs: { 'data-r': 'after', hidden: true } });
      var talk = h('section', { class: 'light talk', 'aria-label': 'AI와 대화' }, regions.msgs, regions.after, regions.follow);
      regions.side = h('aside', { class: 'sess-side', 'aria-label': '만든 산출물' }, parts.docs.el);
      page.appendChild(h('div', { class: 'sess-grid' }, talk, regions.side));
      // 시안 G-16: 대화 판에 막힘(✕)·확인 못 함(?) 카드가 있으면 "표시 약속" 칸. PR 카드는 따로 늦게 그려지기도 해서 바뀔 때마다 본다.
      // Post(S1)는 대화 판(.po-stream) 안 한 줄이라 첫 안내 줄([data-chat-partial]) 바로 뒤에 둔다. 안내 줄이 없으면 .msgs 맨 앞. Sauce 는 종전처럼 판 아래 전체 폭 칸.
      // 대화 칸은 다시 그릴 때마다(keepLeading) 자식을 갈아 끼우므로 그릴 때마다 다시 자리를 잡는다 — 이미 제자리면 아무것도 하지 않는다
      regions.legend = h('div', { 'data-r': 'legend' });
      placeLegend = function () {
        if (!isPostTheme() || !regions.legend) return;
        var partial = regions.msgsList.querySelector('[data-chat-partial]');
        if (partial) {
          if (regions.legend.parentNode !== regions.msgsList || regions.legend.previousElementSibling !== partial) regions.msgsList.insertBefore(regions.legend, partial.nextSibling);
        } else if (regions.legend.parentNode !== regions.msgs) {
          regions.msgs.insertBefore(regions.legend, regions.msgs.firstChild);
        }
      };
      if (isPostTheme()) placeLegend();
      else page.appendChild(regions.legend);
      syncLegend = function () {
        var has = !!talk.querySelector('.q.blocked, .q.unsure');
        if (has !== !!regions.legend.firstChild) regions.legend.replaceChildren.apply(regions.legend, has ? [ui.legend()] : []);
        placeLegend();
      };
      if (typeof window.MutationObserver === 'function') new window.MutationObserver(function () { syncLegend(); }).observe(talk, { childList: true, subtree: true, attributes: true, attributeFilter: ['class'] });
      region('folder'); region('subs');
      // 시안에 없는 옛 칸(도구 버튼 줄 · 권한 모드 · 검토 요청 주소와 바뀐 파일 · 일어난 일 기록 · 기술 정보)은 "자세히" 로 접는다. 기능은 그대로다.
      var fold = h('details', { class: 'more fold', 'data-fold': '1' }, h('summary', { text: '자세히 (도구 · 권한 · PR 주소 · 기록 · 기술 정보)' }));
      page.appendChild(fold);
      ['tools', 'perm', 'memory', 'files', 'log', 'tech'].forEach(function (k) { region(k, fold); });
      parts.tools = ui.toolsRow(function () { var s = cur(); return { session: s.id ? s : null, cwd: s.cwd }; }); regions.tools.appendChild(parts.tools.el);
      parts.folder = ui.folderNotice(); regions.folder.appendChild(parts.folder.el);
      if (post) postLayout(page, talk, titlerow, titleCol, fold);
      root.appendChild(page);
      // 권한 모드 고르개도 다시 그리지 않는다(열린 목록이 닫히지 않게).
      var sel = isPostTheme() ? comboBox({ id: 'sess-perm', selectId: 'perm-mode', describedBy: 'perm-note', value: '',
        options: permissionOptions().map(function (o) { return { value: o.value, text: o.label }; }),
        ariaLabel: '권한 모드', onChange: function (v) { changePermission({ target: { value: v } }); } })
        : h('select', { id: 'perm-mode', class: 'input', 'aria-describedby': 'perm-note', onChange: changePermission },  // Sauce: main 의 기본 select 그대로(R-SAUCE-1)
          permissionOptions().map(function (o) { return h('option', { value: o.value, text: o.label }); }));
      regions.permSelect = sel.tagName === 'SELECT' ? sel : sel.querySelector('select');
      regions.perm.appendChild(h('section', { class: 'mt-32', 'data-perm': '1' },
        h('label', { for: 'perm-mode', class: 'label', text: '권한 모드' }), sel,
        h('p', { class: 'note-muted', id: 'perm-note', role: 'status', 'data-perm-note': '1' })));
    }

    /* ---------- Post 배치 ----------
       Sauce 와 같은 칸(regions)을 다른 자리에 둔다. 가운데 대화 판 안에 머리(눈썹 · 제목 · 한 줄 · 순서 알약 · 정보 줄 + 자리 안내판) · 알림 · 대화 · 입력칸이 있고,
       오른쪽 점검 탭이 산출물 · 검사 · 기억 · 기록 · 기술에 옛 "자세히" 안의 칸을 나눠 담는다. 칸은 그대로 두고 부모만 바꾸니 부분 갱신은 그대로다. */
    var post = false, inspTab = 0, postSig = '';
    function postLayout(page, talk, titlerow, titleCol, fold) {
      var PL = window.BHPostLogic;
      regions.here = h('div', { class: 'po-here-slot' });
      regions.check = h('div', { 'data-r': 'check' }); regions.memInfo = h('div', { 'data-r': 'meminfo' });
      regions.noDocs = UI.EmptyState({ legacy: 'empty', text: '아직 고객 양식으로 내보낸 산출물이 없어요.' }); regions.noDocs.hidden = true;
      talk.className = 'light talk po-stream';
      var header = h('header', { class: 'po-sh' }, h('div', { class: 'po-sh-main' }, titleCol, regions.strip), regions.here);
      talk.insertBefore(regions.notices, talk.firstChild);
      talk.insertBefore(regions.memtop, talk.firstChild);
      talk.insertBefore(header, talk.firstChild);
      // 대화 아래 묶음(12-01 가독성 C-SESS-5): 다음 할 일 남색 카드 · 경고 띠 · (서브에이전트) · 입력칸 · 이어 가기 패널을 한 칸에 세로로 둔다.
      // 대화 기록과 이 묶음 사이 구분선 하나만 남기고, 상자들의 좌우 끝선은 판 안쪽 여백 선에 맞춘다
      regions.below = h('div', { class: 'po-below', 'data-r': 'below' }, parts.flow.el, regions.folder, regions.subs, regions.after, regions.follow);
      talk.appendChild(regions.below);
      var sec = function (title, nodes) { return [h('h2', { class: 'po-ih', text: title })].concat(nodes); };
      var bodies = [
        sec('만든 산출물', [regions.side, regions.noDocs]),  // 바뀐 파일 목록(regions.files)은 기술 탭에 둔다(같은 파일이 두 번 나오지 않게, #1037)
        sec('PR 검사', [regions.check]),
        sec('이 세션의 기억', [regions.memInfo, regions.memory]),  // C-CTX-4: 이 탭은 이 세션의 기억만. 계정 주간 한도는 헤더(postLimits)에만 둔다
        sec('이 세션에서 일어난 일', [regions.log]),
        sec('기술 정보', [regions.files, regions.tech, h('h3', { class: 'po-tg-h po-tg-tools', text: '도구' }), regions.perm, regions.tools])  // 넷째 묶음 「도구」(C-SESS-4)
      ];
      var panels = bodies.map(function (b, i) { return h('section', { class: 'light po-ipanel', role: 'tabpanel', id: 'po-pan-' + i, 'aria-labelledby': 'po-tab-' + i, hidden: i !== inspTab }, b); });
      function pick(i, focus) {
        inspTab = i;
        tabs.querySelectorAll('[role="tab"]').forEach(function (t, n) { t.setAttribute('aria-selected', String(n === i)); t.tabIndex = n === i ? 0 : -1; if (focus && n === i) t.focus(); });
        panels.forEach(function (pn, n) { pn.hidden = n !== i; });
      }
      var tabs = Segmented({ label: '점검', role: 'tablist', legacy: 'po-itabs', value: PL.INSP[inspTab], onChange: function (v, i, byKey) { pick(i, byKey); },
        options: PL.INSP.map(function (t, i) { return { value: t, text: t, attrs: { id: 'po-tab-' + i, 'aria-controls': 'po-pan-' + i } }; }) });
      var insp = h('aside', { class: 'po-insp', 'aria-label': '점검' }, tabs, panels);
      regions.pickInsp = function (i) { pick(i, true); insp.scrollIntoView({ block: 'nearest' }); };  // 대화의 PR 메모 단추(J9): 그 탭을 열고 초점을 옮긴다(좁은 화면은 점검 칸이 대화 아래라 그리로 내려간다)
      while (page.firstChild) page.removeChild(page.firstChild);
      page.appendChild(h('div', { class: 'po-sgrid' }, talk, insp));
    }
    // 자리 안내판: 세션이 바뀐 것(세션·상태·단계·팀)이 있을 때만 다시 만든다(이벤트마다 사람 그림을 다시 만들지 않는다)
    function paintHere(s) {
      if (!post || !regions.here) return;
      var PL = window.BHPostLogic, L = window.BHLogic, state = PL.stateOf(s, L), k = PL.stationOf(s, L), flow = PL.teamFlowOf(s), sig = s.id + '|' + state + '|' + k + '|' + flow;
      if (sig === postSig) return;
      postSig = sig;
      regions.here.replaceChildren(window.BHPostSession.here(s.id, state, k, flow));
    }
    // 점검 탭 "검사"(이 세션의 PR 검사)와 "컨텍스트"(이 세션의 기억, C-CTX-4). 요약해서 계속하기는 paintMemory 가 같은 자리에 둔다.
    // 숫자 「14%」 + 「사용」, 막대 하나(문턱 색은 C-CTX-3: 80% 넘음 warn, 90% 이상 hot), 「14만 / 100만 토큰 (컨텍스트 창)」, 문턱 안내 한 줄. 계정 한도는 두지 않는다(헤더에만).
    function memWan(n) { return n >= 10000 ? Math.round(n / 10000) + '만' : n < 1 ? '0' : '<1만'; }
    function paintInsp(s) {
      if (!post || !regions.check) return;
      var L = window.BHLogic, card = ui.prCard(s);
      regions.check.replaceChildren.apply(regions.check, [card || UI.EmptyState({ legacy: 'empty', text: '이 세션에 연결된 PR 이 없어요.' })]);
      var mem = L.memoryOf(s), win = s.context && s.context.window, kids;
      if (mem.kind === 'pct') {
        var pct = Math.max(0, Math.min(100, mem.pct));
        kids = [h('div', { class: 'po-mem-big' }, h('b', { text: pct + '%' }), h('span', { text: '사용' })),
          h('div', { class: 'po-mem-bar', role: 'img', 'aria-label': '기억 ' + pct + '%', title: mem.title }, pct > 0 ? h('i', { style: 'width:' + pct + '%' }) : null),
          h('p', { class: 'po-mem-cap', text: memWan(mem.tokens) + (win ? ' / ' + memWan(win) : '') + ' 토큰 (컨텍스트 창)' }),
          h('p', { class: 'po-mem-cap po-mem-note', text: '80%를 넘으면 노란색으로 바뀌고, 요약해서 이어 가기를 권해요.' })];
      } else if (mem.kind === 'tokens') {
        kids = [h('div', { class: 'po-mem-big' }, h('b', { text: memWan(mem.tokens) }), h('span', { text: '토큰 사용' })),
          h('p', { class: 'po-mem-cap', text: '컨텍스트 창 크기를 몰라서 %는 확인 못 함' })];
      } else {
        kids = [h('div', { class: 'po-mem-big' }, h('b', { text: '확인 못 함' })), h('p', { class: 'po-mem-cap', text: mem.title })];
      }
      regions.memInfo.replaceChildren(h('div', { class: 'po-mem' + (mem.level ? ' ' + mem.level : '') }, kids));
    }

    /* J9: Cozy Office 는 PR 카드 전체를 점검 탭 「검사」 에만 둔다(대화와 검사 탭에 같은 카드가 두 번 나왔다). 대화에는 PR 이름과 지금 상태 한 줄 + 검사 탭으로 가는 단추.
       막힘·확인 못 함은 카드와 같은 표시(q blocked/unsure)를 달아 표시 약속 칸(syncLegend)도 그대로 뜬다. */
    var PR_CHECKS = { pass: '검사 통과', pending: '검사 중', fail: '검사 실패', none: '검사 없음' };
    function prMemo(s) {
      var card = ui.prCard(s);
      if (!card) return null;
      var pr = s.flowPr, lines = window.BHLogic.prLines(pr, s.flowId), team = lines[lines.length - 1];
      var failed = /(^| )blocked( |$)/.test(card.className), unsure = /(^| )unsure( |$)/.test(card.className), why = card.querySelector('.sub');
      var say = why ? why.textContent : (PR_CHECKS[pr.checks] || '확인 못 함') + (team ? ' · ' + String(team.text).split(' · ')[0] : '');
      return h('div', { class: 'q prcard po-prmemo' + (failed ? ' blocked' : unsure ? ' unsure' : ''), 'data-pr-memo': '1' },
        failed ? h('span', { class: 'tagx fail', text: '✕ 막힘' }) : unsure ? h('span', { class: 'tagx unk', text: '? 확인 못 함' }) : null,
        h('div', { class: 'qh' }, h('b', { text: 'PR #' + pr.number + (pr.title ? ' · ' + pr.title : '') })),
        h('span', { class: 'sub', text: say }),
        // 제목 + 본문이 있는 카드라 동작은 카드 맨 아래 오른쪽 그룹(R-BTN-4)
        ButtonGroup({ legacy: 'acts', children: [Button({ variant: 'secondary', size: 'sm', legacy: 'pill line sm', text: '검사 탭에서 보기', onClick: function () { if (regions.pickInsp) regions.pickInsp(1); } })] }));
    }

    function paintPerm(s) {
      var box = regions.perm.querySelector('[data-perm]');
      if (!box) return;
      box.hidden = !s.managed;
      if (!s.managed) return;
      if (!permBusy) { regions.permSelect.value = s.permissionChoice || ''; if (regions.permSelect._combo) regions.permSelect._combo.sync(); }
      regions.permSelect.disabled = permBusy;
      if (regions.permSelect._combo) regions.permSelect._combo.disabled(permBusy);
      var live = s.permissionMode ? '지금 적용된 모드: ' + permissionLabel(s.permissionMode === 'default' ? '' : s.permissionMode) : '';
      var note = regions.perm.querySelector('[data-perm-note]');
      note.textContent = [permNote, live, s.permissionNote].filter(Boolean).join(' · ');  // permissionNote: auto 를 못 쓴 사정(서버가 쉬운 말과 원문으로 준다)
    }

    function changePermission(e) {
      var mode = e.target.value;
      permBusy = true; permNote = '권한 모드를 바꾸는 중이에요.'; paintPerm(cur());
      api('PUT', '/api/sessions/' + encodeURIComponent(id) + '/permission', { mode: mode }).then(function (d) {
        permNote = d && d.live === false ? '다음에 이어서 띄울 때 적용돼요.' : '권한 모드를 바꿨어요.';
      }, function (err) { permNote = '바꾸지 못했어요: ' + err.message; }).then(function () {
        permBusy = false; paintPerm(cur()); refetchSoon();
      });
    }

    function elapsedText(sec) {
      if (typeof sec !== 'number' || sec < 0) return '';
      if (sec < 60) return Math.floor(sec) + '초';
      var m = Math.floor(sec / 60);
      return m < 60 ? m + '분 ' + Math.floor(sec % 60) + '초' : Math.floor(m / 60) + '시간 ' + (m % 60) + '분';
    }

    function subRow(a, running) {
      var span = running ? (Date.now() / 1000 - a.startedAt) : a.durationSec;
      var meta = [a.state === 'done' ? '끝남' : '실행 중', elapsedText(span), a.background ? '백그라운드' : '', a.tools ? '도구 ' + a.tools + '회' : ''].filter(Boolean).join(' · ');
      return h('li', { class: running ? 'sub-run' : 'sub-done', 'data-sub': a.id },
        h('div', { class: 'sub-top' }, h('b', { text: a.type || '서브에이전트' }), h('span', { class: 'd', text: meta, 'data-sub-meta': running ? '1' : null })),
        a.description ? h('div', { class: 'sub-desc', text: a.description }) : null,
        running && a.currentAction ? h('div', { class: 'sub-act mono wrap-any', text: a.currentAction }) : null);
    }

    function paintSubs(s) {
      var all = (s.subagents || []).filter(function (a) { return a && typeof a === 'object'; });
      var runningList = all.filter(function (a) { return a.state === 'running'; });
      var doneList = all.filter(function (a) { return a.state === 'done'; }).reverse();
      var open = regions.subs.querySelector('details') ? regions.subs.querySelector('details').open : false;
      var out = [];
      if (runningList.length) out.push(h('section', { class: 'mt-32 subs-run' }, h('h2', { class: 'label', text: '서브에이전트 ' + runningList.length + '개 실행 중' }),
        h('ul', { class: 'plain-list sub-list' }, runningList.map(function (a) { return subRow(a, true); }))));
      if (doneList.length) out.push(h('details', { class: 'tech mt-16', open: open }, h('summary', { text: '끝난 서브에이전트 ' + doneList.length + '개' }),
        h('ul', { class: 'plain-list sub-list' }, doneList.map(function (a) { return subRow(a, false); }))));
      regions.subs.replaceChildren.apply(regions.subs, out);
    }

    // 쉬는 터미널 세션을 콘솔이 이어받는 칸(#867). 같은 세션을 두 프로세스가 --resume 하면 대화가 조용히 갈라져서,
    // 터미널이 닫힌 것을 서버가 확인했을 때만 "콘솔에서 이어 가기" 를 켜고, 아니면 새 세션으로 "갈라서 이어 가기" 만 둔다.
    function contOf() { return contInfo[id] || (contInfo[id] = { state: '', why: '', checked: false, loading: false, busy: false, error: '', text: '' }); }
    function buildCont() {
      var c = {};
      c.text = h('input', { class: 'cont-in', 'data-cont-text': '1', placeholder: '이어서 시킬 말', autocomplete: 'off', 'aria-label': '이어서 시킬 말',
        onInput: function (e) { contOf().text = e.target.value; paintCont(cur()); } });
      c.head = h('p', { class: 'cont-h', text: '터미널을 확인하고 있어요' });  // 제목은 paintCont 가 상태마다 바꾼다(C-COPY-6)
      c.state = h('p', { class: 'note-muted', 'data-cont-state': '1', role: 'status' });
      c.resume = Button({ variant: 'primary', size: 'sm', legacy: 'pill dark', text: '콘솔에서 이어 가기', attrs: { 'data-cont-resume': '1' }, onClick: function () { continueSession('resume'); } });
      c.fork = Button({ variant: 'secondary', size: 'sm', legacy: 'pill line', text: '포크하기', attrs: { 'data-cont-fork': '1' }, onClick: function () { continueSession('fork'); } });
      c.recheck = Button({ variant: 'secondary', size: 'sm', legacy: 'pill line', text: '다시 확인하기', attrs: { 'data-cont-recheck': '1' }, onClick: function () { checkLive(); } });
      c.hint = h('p', { class: 'note-muted', 'data-cont-hint': '1', text: '포크: 이 대화를 이어받은 새 세션을 만들어요. 원래 터미널 세션은 그대로 남고, 서로의 새 말은 보이지 않아요.' });
      c.error = h('p', { class: 'note-attn', 'data-cont-error': '1', role: 'alert' });
      regions.contParts = c;
      // 버튼을 풀이하는 힌트(포크)는 버튼 줄 위에 둔다(C-SESS-7)
      regions.cont = h('div', { class: 'contbox', 'data-r': 'cont', hidden: true }, c.head, c.state, c.text, c.hint, ButtonGroup({ legacy: 'acts', children: [c.recheck, c.fork, c.resume] }), c.error);
      return regions.cont;
    }
    function checkLive() {
      var c = contOf(), want = id;
      c.checked = true; c.loading = true; paintCont(cur());
      api('GET', '/api/sessions/' + encodeURIComponent(want) + '/liveness').then(function (d) {
        c.state = d && d.state || 'unknown'; c.why = d && d.why || '';
      }, function (e) { c.state = 'unknown'; c.why = '확인하지 못했어요: ' + e.message; }).then(function () {
        c.loading = false; if (id === want) paintCont(cur());
      });
    }
    function continueSession(mode) {
      var c = contOf(), want = id, text = c.text.trim();
      if (!text || c.busy || (mode === 'resume' && c.state !== 'ended')) return;  // 서버도 다시 확인한다
      c.busy = true; c.error = ''; paintCont(cur());
      api('POST', '/api/sessions/' + encodeURIComponent(want) + '/continue', { mode: mode, text: text }).then(function (d) {
        c.text = ''; regions.contParts.text.value = '';
        c.checked = false; c.state = '';
        if (d && d.id && d.id !== want) go('/s/' + encodeURIComponent(d.id)); else refetchSoon();
      }, function (e) { c.error = '이어 가지 못했어요: ' + e.message; }).then(function () {
        c.busy = false; if (id === want) paintCont(cur());
      });
    }
    function paintCont(s) {
      var p = regions.contParts, box = regions.cont;
      if (!p || !box) return;
      var show = !s.managed && s.canSend === false && !!s.id;
      box.hidden = !show;
      if (!show) return;
      var c = contOf();
      if (!c.checked && !c.loading) { checkLive(); return; }
      // 패널 제목은 상태마다 바뀌고 버튼 글과 같지 않다(C-COPY-6). 설명 줄은 제목과 같은 말을 되풀이하지 않는다
      var title = c.loading ? '터미널을 확인하고 있어요' : c.state === 'ended' ? '터미널이 닫혔어요' : c.state === 'alive' ? '터미널이 아직 열려 있어요' : '터미널 상태를 확인 못 했어요';
      var msg = c.loading ? '끝나면 여기서 이어 갈 수 있는지 알려 줄게요.'
        : c.state === 'ended' ? '여기서 이어 가면 이 세션이 콘솔 세션이 돼요.'
        : c.state === 'alive' ? '터미널 창을 닫은 뒤 “다시 확인” 을 눌러 주세요. 그대로 이어 가면 대화가 둘로 나뉘어요.'
        : (c.why ? c.why + ' ' : '') + '터미널 창을 닫았는지 알 수 없으면 “포크” 를 써 주세요.';
      p.head.textContent = title; p.head.setAttribute('data-cont-title', c.loading ? 'loading' : c.state === 'ended' || c.state === 'alive' ? c.state : 'unknown');
      p.state.textContent = msg;
      p.state.className = c.state === 'ended' ? 'note-muted' : 'note-attn';
      var typed = !!c.text.trim();
      p.resume.disabled = !(c.state === 'ended' && typed && !c.busy && !c.loading);
      p.fork.disabled = !(typed && !c.busy && !c.loading);
      p.recheck.disabled = c.busy || c.loading;
      p.text.disabled = c.busy;
      p.error.textContent = c.error; p.error.hidden = !c.error;
    }

    function paintFollowNote() {
      var n = regions.follow && regions.follow.querySelector('[data-note]');
      if (n) { n.textContent = followNote; n.hidden = !followNote; n.className = 'note-accent' + (followNote && followErr ? ' is-err' : ''); }  // 실패만 Post 에서 실패색(theme-post.css)
    }

    // over 가 글이면 입력칸 대신 그 글을 보낸다(막힘 카드의 "그렇게 고쳐 줘" 버튼)
    function sendFollow(over) {
      var s = cur(), typed = typeof over !== 'string', text = (typed ? followVal : over).trim(), comp = regions.followComp;
      var files = typed && s.canAttach !== false ? comp.payload() : [], meta = typed && s.canAttach !== false ? comp.meta() : [];
      if ((!text && !files.length) || s.canSend === false) return;
      if (typed && comp.busy()) { comp.note('첨부를 읽는 중이에요. 잠깐만 기다렸다가 다시 보내 주세요.'); return; }
      regions.followBtn.disabled = true;
      api('POST', '/api/sessions/' + encodeURIComponent(id) + '/messages', files.length ? { text: text, attachments: files } : { text: text }).then(function () {
        if (typed) { followVal = ''; comp.reset(); }
        sent.push({ text: text || window.BHAttach.PLACEHOLDER, at: Date.now() / 1000, attachments: meta });
        followNote = (s.status === 'running') ? '지금 단계가 끝나면 이어서 할게요.' : '이 작업에 전달했어요.'; followErr = false;
      }, function (e) { followNote = '보내지 못했어요: ' + e.message; followErr = true; }).then(function () {
        regions.followBtn.disabled = cur().canSend === false; paintFollowNote(); paintMsgs(cur());
      });
    }

    function interrupt() {
      interruptAsk = false;
      api('POST', '/api/sessions/' + encodeURIComponent(id) + '/interrupt', {}).then(function () { followNote = '중단을 요청했어요.'; followErr = false; paintFollowNote(); refetchSoon(); },
        function (e) { followNote = '중단하지 못했어요: ' + e.message; followErr = true; paintFollowNote(); });
      draw();
    }

    // 되돌리기(#862): 내 말 아래 단추 → 바뀔 파일 확인 카드 → 되돌린 결과 한 줄. rw = {uuid, phase: checking|ask|doing|done|fail, data, msg}
    function rewindCheck(uuid) {
      rw = { uuid: uuid, phase: 'checking' }; paintMsgs(cur());
      api('POST', '/api/sessions/' + encodeURIComponent(id) + '/rewind', { uuid: uuid, dryRun: true }).then(function (d) {
        rw = d.canRewind ? { uuid: uuid, phase: 'ask', data: d } : { uuid: uuid, phase: 'fail', msg: '되돌릴 수 없어요. 이유: ' + (d.error || '알려 주지 않았어요') };
      }, function (e) { rw = { uuid: uuid, phase: 'fail', msg: '되돌릴 수 있는지 확인하지 못했어요: ' + e.message }; }).then(function () { paintMsgs(cur()); });
    }
    function rewindDo(uuid) {
      rw = { uuid: uuid, phase: 'doing' }; paintMsgs(cur());
      api('POST', '/api/sessions/' + encodeURIComponent(id) + '/rewind', { uuid: uuid }).then(function (d) {
        rw = d.canRewind ? { uuid: uuid, phase: 'done', msg: '되돌렸어요. 파일을 이 요청을 보내기 전 모습으로 돌려놨어요. 대화는 그대로예요.' }
          : { uuid: uuid, phase: 'fail', msg: '되돌리지 못했어요. 이유: ' + (d.error || '알려 주지 않았어요') };
      }, function (e) { rw = { uuid: uuid, phase: 'fail', msg: '되돌렸는지 알 수 없어요: ' + e.message }; }).then(function () { paintMsgs(cur()); refetchSoon(); });
    }
    function chatRewind(c, s) {
      if (!s.managed || !c.uuid) return null;  // 터미널 세션(훅만)은 지점을 모른다
      var mine = rw && rw.uuid === c.uuid ? rw : null;
      var blocked = s.status === 'running' || s.status === 'starting' || s.status === 'ended';
      // 끝났거나 AI 가 일하는 중이면 되돌릴 수 없으니 내 말마다 잠긴 단추·안내를 늘어놓지 않는다(시안 G-18). 하던 되돌리기는 계속 보인다
      if (blocked && !mine) return null;
      var wrap = h('div', { class: 'rewind', 'data-rewind': c.uuid });
      if (!mine || mine.phase === 'checking' || mine.phase === 'doing') {
        var busy = !!mine;
        wrap.appendChild(UI.Row({ legacy: 'acts end', justify: 'end', children: [
          Button({ variant: 'secondary', legacy: 'skiplink', attrs: { 'data-rewind-open': '1' }, disabled: blocked || busy,
            text: mine && mine.phase === 'checking' ? '바뀔 파일 확인하는 중…' : mine && mine.phase === 'doing' ? '되돌리는 중…' : '이 요청 이전으로 되돌리기',
            onClick: function () { rewindCheck(c.uuid); } })] }));
        return wrap;
      }
      var close = function () { rw = null; paintMsgs(cur()); };
      if (mine.phase === 'ask') {
        var d = mine.data, files = d.filesChanged || [];
        var card = h('div', { class: 'ai rewind-card', 'data-rewind-card': 'ask' },
          h('span', { class: 'eb', text: '되돌리기 확인' }));
        if (!files.length) {
          card.appendChild(h('p', { text: '이 요청 이후로 AI 가 고친 파일이 없어서 되돌릴 게 없어요.' }));
          card.appendChild(ButtonGroup({ legacy: 'acts', children: [Button({ variant: 'secondary', size: 'sm', legacy: 'pill line sm', text: '닫기', onClick: close })] }));
          return card;
        }
        card.appendChild(h('p', { text: '이 요청을 보내기 전 모습으로 파일 ' + files.length + '개가 돌아가요(추가했던 ' + (d.insertions || 0) + '줄은 사라지고, 지웠던 ' + (d.deletions || 0) + '줄은 돌아와요).' }));
        var base = String(s.cwd || '').replace(/\\/g, '/').replace(/\/+$/, '').toLowerCase() + '/';  // 작업 폴더 밑 파일은 상대 경로로 보인다
        var shown = function (f) { var p = String(f).replace(/\\/g, '/'); return base.length > 1 && p.toLowerCase().indexOf(base) === 0 ? p.slice(base.length) : String(f); };
        card.appendChild(h('ul', { class: 'rewind-files' }, files.slice(0, 12).map(function (f) { return h('li', { text: shown(f) }); }),
          files.length > 12 ? h('li', { class: 'quiet', text: '… 외 ' + (files.length - 12) + '개' }) : null));
        card.appendChild(h('p', { class: 'quiet', 'data-rewind-limit': '1', text: '파일만 돌아가요. 대화 내용은 그대로 남고, 이미 커밋하거나 푸시한 것은 안 돌아가요. AI 가 명령어(bash)로만 바꾼 파일, 서브에이전트가 고친 파일, 내가 직접 고친 파일도 못 돌릴 수 있어요.' }));
        card.appendChild(ButtonGroup({ legacy: 'acts', children: [
          Button({ variant: 'secondary', size: 'sm', legacy: 'pill line sm', attrs: { 'data-rewind-cancel': '1' }, text: '취소하기', onClick: close }),
          Button({ variant: 'danger', size: 'sm', legacy: 'pill dark sm', attrs: { 'data-rewind-go': '1' }, text: '되돌리기', onClick: function () { rewindDo(c.uuid); } })] }));
        return card;
      }
      return UI.Row({ legacy: 'acts end rewind-result', attrs: { 'data-rewind-result': mine.phase }, children: [
        h('span', { class: 'quiet', text: mine.msg || '' }),
        Button({ variant: 'secondary', legacy: 'skiplink ui-row-end', text: '닫기', onClick: close })] });
    }

    function eyebrowFor(s) {
      var pend = (s.pendingRequestIds || []).length;
      if (pend) return ['attn', planPending(s) ? '계획 확인 기다림' : '답 기다림'];
      var an = apiNote(s);
      if (an && an.sideTone === 'err') return ['attn', '오류로 멈춤', 'err'];  // 셋째 = 역할 색(Post 머리 줄). 세션 목록·알림과 같은 오류 빨강
      if (s.status === 'running') return ['accent', '지금 하는 일'];
      if (s.status === 'starting') return ['accent', '시작하는 중'];
      if (s.status === 'ended') return ['sec', '끝난 세션'];
      if (s.askedInText) return ['attn', '답 기다림(추정)'];
      if (s.phase === 'approval') return ['accent', '지금 하는 일'];
      if (s.phase === 'finished') return ['accent', '끝남'];
      if (s.turnSkill === 'deliver' && s.flowId) return ['accent', '지금 하는 일'];  // 시안 G-09
      if (s.turnSkill) return ['attn', '작업을 마치고 기다려요'];
      return ['sec', '쉬는 중'];
    }
    // 큰 제목은 쉬운 말로(#818). 도구 이름·입력 원문은 "자세히 > 기술 정보" 의 현재 동작에만 있다
    function headlineFor(s) {
      var pend = (s.pendingRequestIds || []).length;
      if (pend) return planPending(s) ? 'AI가 계획을 세웠어요. 읽고 진행할지 정해 주세요' : 'Claude Code가 허락을 구해요';
      var an = apiNote(s);
      if (an && (an.sideTone === 'err' || an.kind === 'retry')) return an.title;
      if (s.status === 'running') return s.currentAction ? window.BHLogic.plainAction(s.currentAction, skillLabel) : (s.currentSkill ? skillLabel(s.currentSkill) + ' 진행 중' : '작업하는 중이에요');
      if (s.status === 'starting') return '세션을 시작하고 있어요';
      if (s.status === 'ended') return '세션이 끝났어요';
      if (s.askedInText) return '답을 기다리는 것 같아요(추정).';
      if (s.phase) return window.BHLogic.phaseLine(s, isPostTheme());
      var flowLine = isPostTheme() && window.BHPostLogic ? window.BHPostLogic.turnLine(s, window.BHLogic) : null;  // Post: git 추정 차례 대신 갈래의 지금 단계
      if (flowLine) return flowLine;
      if (s.turnSkill === 'deliver' && s.flowId) return 'AI가 올릴 준비를 마치고 답을 기다려요';
      if (s.turnSkill) return '이제 ' + skillLabel(s.turnSkill, flowItem(s, s.turnSkill)) + ' 차례예요.';
      return '다음 요청을 기다리고 있어요';
    }
    // 글로 물은 것으로 추정할 때, git 상태로 짐작한 차례는 제목에서 내려 참고 한 줄로만 보인다
    function askedNote(s) {
      if (!s.askedInText || (s.pendingRequestIds || []).length || s.status === 'running' || s.status === 'ended') return null;
      var tail = s.turnSkill ? ' 참고로 git 상태로는 ' + skillLabel(s.turnSkill, flowItem(s, s.turnSkill)) + ' 차례로 보여요.' : '';
      return h('div', { class: 'ai', 'data-asked': '1' }, h('span', { class: 'eb', text: '참고' }), '마지막 보고가 물음표로 끝나서 질문으로 추정했어요(틀릴 수 있어요).' + tail);
    }
    function flowItem(s, skill) { return (s.flow || []).filter(function (f) { return f.skill === skill; })[0]; }

    function modelLine(s) {
      var m = '';
      if (s.model) m = '모델: ' + s.model;
      else if (s.managed) m = '모델: ' + (s.modelChoice ? s.modelChoice + '(고른 값)' : '기본값');
      if (!m) return '';
      // 에포트는 init 에 실제 값이 없어 고른 값만 보인다(콘솔이 띄운 세션에서만)
      return s.managed ? m + ' · 에포트: ' + (s.effortChoice ? s.effortChoice + '(고른 값)' : '기본값')
        + ' · 권한: ' + (s.permissionChoice ? permissionLabel(s.permissionChoice) + '(고른 값)' : '기본') : m;
    }
    function elapsedStr(v) {
      var p = elapsedParts(v);
      return p ? p.map(function (x) { return x[0] + x[1]; }).join(' ') : '';
    }

    function paintHead(s) {
      var tt = s.title || baseName(s.cwd) || '세션';
      var eb = eyebrowFor(s), el = elapsedStr(s.startedAt), pend = (s.pendingRequestIds || []).length;
      var live = s.status === 'running' && !pend, headline = headlineFor(s);
      var ebText = (s.flowName ? s.flowName + ' · ' : '') + eb[1], ebCls = 'eb ' + (eb[0] === 'attn' ? 'attn' : eb[0] === 'accent' ? 'accent' : '');
      var stt = post ? window.BHPostLogic.stateOf(s, window.BHLogic) : '';  // Post: 눈썹 줄 앞에 상태 기호(색 + 모양)
      regions.head.replaceChildren(h('div', { class: 'ptitle' },
        post ? h('span', { class: ebCls + ' po-eb', 'data-state': stt, 'data-color-role': eb[2] || (stt === 'turn' ? turnTone(s) || null : null) }, window.BHPostScene.badge(stt, stt === 'turn' ? turnTone(s) || null : null), ebText) : h('span', { class: ebCls, text: ebText }),
        h('h1', { class: 'sess-title', title: tt, text: tt }),
        h('p', { class: 'line' }, live ? h('span', { class: 'live' }, h('i'), headline) : headline,
          el && s.status === 'running' ? h('span', { class: 'elapsed', 'data-elapsed': '1', text: ' · 경과 ' + el }) : null)));  // 모델·권한 줄은 시안에 없어 "자세히" 의 기술 정보(kv)에만 둔다
    }

    // 순서 알약: ✓ 끝난 단계 / 지금 단계 / 남은 단계. 끝났으면 다음 갈래 이름을 마지막 알약으로 보인다.
    // 시안: 순서 알약과 층 그림은 "올릴 차례"(G-09, turnSkill deliver)와 "갈래가 끝남"(G-12)에서만 보인다.
    // 질문(G-07)·일하는 중(G-08)·막힘(G-16)·확인(G-17)·기억(G-18) 화면에는 없다.
    function stagesShown(s) {
      if (s.flowFinished) return true;
      // G-09 는 AI 가 일을 끝내고(일하는 중 아님) 질문·확인 없이 "올릴 차례" 일 때
      return s.turnSkill === 'deliver' && s.phase !== 'approval' && s.status !== 'running' && !(s.pendingRequestIds || []).length;
    }
    function paintStages(s) {
      var bar = (s.flowId ? (s.flowSteps || []).length && (post || stagesShown(s)) : post && window.BHLogic.stepsOf(s).length) ? ui.stepBar(s, true) : null;  // Post: 순서 알약이 머리에 늘 있다(플로우 없는 세션은 기본 세 칸)
      if (bar && post && window.BHLogic.blockOf(s)) {  // 막힘·확인 못 함은 지금 알약이 ✕ / ?
        var cannot = window.BHLogic.blockOf(s).kind === 'cannot_check', nowLi = bar.querySelector('.step.now .snm');
        if (nowLi) { bar.querySelector('.step.now').classList.add(cannot ? 'unk' : 'is-blocked'); nowLi.textContent = (cannot ? '? ' : '✕ ') + nowLi.textContent; }
      }
      if (bar && (!post || s.flowFinished || s.upcomingFlow)) {
        // 끝난 갈래는 nextFlow, 진행 중(G-09 올릴 차례)은 서버가 SRS 를 읽어 미리 계산한 upcomingFlow(#858). 모르면 알약을 만들지 않는다
        var nx = window.BHLogic.nextOptions({ nextFlow: s.flowFinished ? s.nextFlow : s.upcomingFlow }).options.filter(function (o) { return !o.disabled; })[0];
        if (nx) bar.appendChild(h('li', { class: 'step next' }, h('span', { class: 'snm', text: '→ 다음: ' + window.BHLogic.nextShort(nx.label) })));
      }
      regions.stages.replaceChildren.apply(regions.stages, bar ? [bar] : []);
      regions.iso.hidden = !bar || post;
    }

    // 설정·표준 갈래 세션의 "SRS 상태" 칸(#718): 작업 폴더 SRS 의 Status 를 읽어 온다. 못 받은 동안은 칸을 비우고, 받으면 다시 그린다.
    function srsFor(s) {
      if (!s.cwd || (s.flowId !== 'config' && s.flowId !== 'standard')) return undefined;
      var hit = srsCache[s.cwd];
      if (!hit || (!hit.busy && Date.now() - hit.at > 5000)) {
        var e = srsCache[s.cwd] = { busy: true, at: Date.now(), data: hit && hit.data };
        api('GET', '/api/srs-status' + qs({ cwd: s.cwd })).then(function (d) { return d; }, function () { return { state: 'unknown' }; }).then(function (d) {
          e.busy = false; e.at = Date.now();
          var changed = JSON.stringify(d) !== JSON.stringify(e.data);
          e.data = d;
          if (changed && built && cur().cwd === s.cwd) paintStrip(cur());
        });
      }
      return srsCache[s.cwd].data;
    }
    function paintStrip(s) {
      var cells = window.BHLogic.sessionStrip(s, srsFor(s));
      if (post) {  // Post: 정보 줄. 단계 · 요구사항 · 개발 번호 · 작업 기록 · 검토 요청(없으면 –)
        var cs = window.BHLogic.currentStep(s);
        var full = cs ? String(cs.name || '') : '';  // 단계 칸은 위 단계 알약과 같은 짧은 이름(긴 이름이면 칸이 두 줄로 접혔다), 전체 이름(알약 title 과 같은 st.name)은 title
        var PL = window.BHPostLogic;  // 콘솔 갈래가 없는 세션은 안내판과 같은 팀 근거의 단계·번호(9회차 ①)
        regions.strip.replaceChildren(h('dl', { class: 'po-info', role: 'list', 'aria-label': '진행 정보' }, PL.infoRow(PL.teamCells(PL.plainCells(cells, s, window.BHLogic), s, PL.stationOf(s, window.BHLogic)), cs ? window.BHLogic.stepShort(cs) : '').map(function (c) {
          return h('div', { role: 'listitem', 'data-cell': c.id, title: c.id === 'step' && full && full !== c.value ? full : c.title || null }, h('dt', { text: c.label }), h('dd', { class: c.tone, text: c.value }));
        })));
        return;
      }
      regions.strip.replaceChildren(h('div', { class: 'strip', role: 'list', 'aria-label': '진행 숫자' }, cells.map(function (c) {
        return h('div', { role: 'listitem', 'data-cell': c.id, title: c.title || null }, h('span', { class: 'eb', text: c.label }), h('span', { class: 'x ' + (c.tone || ''), text: c.value }));
      })));
    }

    var mcpBusy = '', mcpErr = '';
    function mcpReconnect(name) {
      mcpBusy = name; mcpErr = ''; paintNotices(cur());
      api('POST', '/api/sessions/' + encodeURIComponent(id) + '/mcp/reconnect', { server: name }).then(function (d) {
        if (d && d.session && d.session.id) mergeSession(Object.assign({}, d.session, { id: id }));
        var still = ((cur().mcp || {}).servers || []).filter(function (m) { return m.name === name && m.problem; });
        if (still.length) mcpErr = name + ' 은(는) 아직 연결되지 않았어요. 잠시 뒤에 다시 눌러 보세요.';
      }, function (e) { mcpErr = (isPostTheme() && /다시 연결하지 못했어/.test(e.message) ? '' : '다시 연결하지 못했어요: ') + e.message; }).then(function () { mcpBusy = ''; paintNotices(cur()); });  // Post: 서버 글이 이미 같은 말로 시작하면 접두를 두 번 붙이지 않는다
    }

    // 기억 요약(#863): 일하는 중·요약 중에는 누를 수 없다. 서버도 한 번 더 막는다.
    // from: 누른 자리('banner' 기억 배너 · 'panel' 기억 칸). Post 는 결과 한 줄을 누른 자리 바로 아래에 둔다(입력칸 아래는 기억 탭에서 멀다). Sauce 는 전처럼 입력칸 아래.
    function compactButton(s, cls, from, size) {
      var squeezing = !!(s.compact && s.compact.state === 'running'), busy = s.status === 'running' || s.status === 'starting' || (s.pendingRequestIds || []).length > 0;
      return Button({ variant: 'secondary', size: size, legacy: cls, disabled: squeezing || busy || compactSending, text: squeezing ? '요약하는 중…' : '요약해서 계속하기',
        attrs: { 'data-compact': '1', title: squeezing ? '컨텍스트를 요약하는 중이에요.' : busy ? '일하는 중에는 요약할 수 없어요. 끝난 뒤에 눌러 주세요.' : '앞 대화를 짧게 줄여서 이 세션을 이어 가요.' },
        onClick: function () {
          if (squeezing || busy || compactSending) return;
          compactSending = true; paintNotices(cur()); paintMemory(cur());
          var post = isPostTheme(), say = function (t, err) { if (post) { compactNote = t; compactErr = err; compactFrom = from; compactAt = Date.now(); } else { followNote = t; followErr = err; } };
          api('POST', '/api/sessions/' + encodeURIComponent(id) + '/compact', {}).then(function () { say('컨텍스트를 요약하는 중이에요. 조금 걸려요.', false); },
            function (e) { say(e.message, true); }).then(function () { compactSending = false; paintFollowNote(); refetchSoon(); paintNotices(cur()); paintMemory(cur()); });
        } });
    }
    // Post: 요약 결과 한 줄(누른 자리에만). 누른 뒤 요약이 끝나거나 실패해 칸 글(방금 요약했어 · 지난번 요약은 실패했어)이 바뀌면 거둔다.
    // 배너는 실패 줄만 — 요약 중이면 배너 글이 이미 "기억을 요약하는 중이야" 라 같은 말이 두 번 뜬다.
    function compactSay(s, from) {
      if (!compactNote || compactFrom !== from || (from === 'banner' && !compactErr)) return null;
      var c = s.compact, settled = c && c.state !== 'running' && (c.at || 0) * 1000 >= compactAt - 2000;
      if (settled) return null;
      return h('p', { class: 'note-accent' + (compactErr ? ' is-err' : ''), role: 'status', 'data-compact-note': from, text: compactNote });
    }
    // 자세히 안의 기억 칸: 기억 사용량과 같은 [요약해서 계속하기]
    function paintMemory(s) {
      var box = regions.memory;
      if (!box) return;
      var mem = window.BHLogic.memoryOf(s);
      // Post 터미널 세션: 콘솔이 /compact 를 보낼 수 없다(서버도 409). 버튼이 없어 막막하지 않게, 터미널에 칠 명령을 복사하는 버튼과 안내 한 줄을 둔다
      if (post && !s.managed) {
        box.hidden = s.status === 'ended';
        if (box.hidden) return;
        var copied = termCopyNote[s.id];
        box.replaceChildren(h('section', { class: 'po-mem-act', 'data-memory-panel': '1', 'data-memory-terminal': '1' },
          h('p', { class: 'po-mem-cap', text: '터미널에서 연 세션이라 여기서 바로 요약할 수 없어요. 터미널에 /compact 를 입력해 주세요.' }),
          Button({ variant: 'secondary', size: 'sm', legacy: 'pill line sm', text: '/compact 복사하기', attrs: { 'data-compact-copy': '1', title: '터미널에 붙여 넣을 요약 명령을 복사해요.' },
            onClick: function () {
              var done = function (ok) { termCopyNote[s.id] = ok ? { t: '복사했어요. 터미널에 붙여 넣고 Enter 를 눌러 주세요.', err: false } : { t: COPY_FAIL, err: true }; paintMemory(cur()); };
              try { navigator.clipboard.writeText('/compact').then(function () { done(true); }, function () { done(false); }); } catch (e) { done(false); }
            } }),
          copied ? h('p', { class: 'note-accent' + (copied.err ? ' is-err' : ''), role: 'status', 'data-compact-note': 'copy', text: copied.t }) : null));
        return;
      }
      box.hidden = !s.managed;
      if (!s.managed) return;
      var last = s.compact && s.compact.state === 'failed' ? ' · 지난번 요약은 실패했어요' : s.compact && s.compact.state === 'done' ? ' · 방금 요약했어요' : '';
      var said = post ? last.replace(/^ · /, '') : (mem.kind === 'unknown' ? '컨텍스트 사용량은 확인 못 함' : mem.kind === 'pct' ? mem.pct + '% 사용(' + mem.words + ')' : mem.words + ' 사용') + last;  // Post 는 위 「이 세션의 기억」 칸에 숫자·토큰이 이미 있다(C-CTX-4: 각 1번)
      if (post) {  // C-CARD-2: 카드 버튼은 맨 아래 왼쪽 32px 보조 버튼. 위 「이 세션의 기억」 이 이미 제목이라 「컨텍스트 요약」 라벨은 두지 않는다(라벨과 버튼이 한 줄에 붙던 것)
        box.replaceChildren(h('section', { class: 'po-mem-act', 'data-memory-panel': '1' },
          said ? h('p', { class: 'po-mem-cap', text: said }) : null, compactButton(s, 'pill line sm', 'panel', 'sm'), compactSay(s, 'panel')));
        return;
      }
      box.replaceChildren(h('section', { class: 'mt-32', 'data-memory-panel': '1' }, h('span', { class: 'label', text: '컨텍스트 요약' }),
        said ? h('p', { class: 'note-muted', text: said }) : null,
        compactButton(s, 'pill line sm', 'panel'), compactSay(s, 'panel')));
    }

    function paintNotices(s) {
      var notices = [], top = [];
      // 시안 G-18: 기억이 90% 이상 찼으면 제목 위 맨 꼭대기에 노란 배너, [새 세션으로 넘기기](진한) [계속하기](테두리).
      // [계속하기] 는 그 세션에서는 새로고침해도 닫은 채로 둔다(localStorage, #796).
      var mem = window.BHLogic.memoryOf(s);
      if (mem.kind === 'pct' && mem.level === 'hot' && s.status !== 'ended' && !memDismissed[s.id] && lsGet('bh-mem-ok:' + s.id) !== '1') {
        var canHand = s.managed && s.flowId && !s.handedOffTo;
        var squeezing = !!(s.compact && s.compact.state === 'running');
        top.push(h('div', { class: 'banner mem', role: 'status', 'data-memory-banner': '1' },
          h('b', { class: 'mem-t', text: '이 세션 컨텍스트가 거의 찼어요 (' + mem.pct + '%)' }),
          h('span', { class: 'mem-d', text: squeezing ? '컨텍스트를 요약하는 중이에요. 조금 걸려요.' : canHand ? '더 길어지면 앞 내용을 잊고 실수할 수 있어요. 요약해서 이어 가거나 새 세션으로 넘기길 권해요.'
            : '더 길어지면 앞 내용을 잊고 실수할 수 있어요. ' + (s.managed ? '정해진 플로우가 없어서 여기서는 넘길 수 없어요. 컨텍스트를 요약해서 이어 가거나 새 작업으로 시작해 주세요.' : '터미널 세션이라 여기서는 넘길 수 없어요. 터미널에서 /harness:handoff 를 불러 주세요.')
              + (s.compact && s.compact.state === 'failed' ? ' (지난번 요약은 실패했어요.)' : '') }),
          ButtonGroup({ legacy: 'acts mem-acts', children: [
            s.managed ? compactButton(s, 'pill line mem-compact', 'banner') : null,
            Button({ variant: 'secondary', legacy: 'pill line mem-stay', text: '계속하기', onClick: function () { memDismissed[s.id] = true; lsSet('bh-mem-ok:' + s.id, '1'); paintNotices(cur()); } }),
            canHand ? Button({ variant: 'primary', legacy: 'pill dark mem-go', text: '새 세션으로 넘기기', onClick: function () { parts.flow.handoffSame(cur()); } }) : null] }),
          compactSay(s, 'banner')));
      }
      if (s.bypassPermissions || /bypass/i.test(String(s.permissionMode || ''))) {
        notices.push(h('div', { class: 'banner info' }, h('span', { text: '권한 우회 모드로 실행 중인 세션이에요. 이 세션은 승인 요청이 발생하지 않아 콘솔에 승인 화면이 뜨지 않아요.' })));
      }
      if (s.permissionNote) {
        notices.push(h('div', { class: 'banner info', 'data-perm-warn': '1', role: 'status' }, h('span', { text: s.permissionNote })));
      }
      // MCP(SAP 시스템 같은 연결 도구). 모두 연결됐으면 아무것도 안 그린다. 실패·로그인 필요는 눈에 띄게, 터미널 세션은 모른다고 말한다(#864).
      var mcp = s.mcp || {};
      if (mcp.state === 'problem') {
        var allBad = (mcp.servers || []).filter(function (m) { return m.problem; });
        // claude.ai 커넥터(Gmail·Slack 등)의 로그인 전은 이 작업과 무관한 경우가 많아 한 줄로 접는다(#1042)
        var conn = allBad.filter(function (m) { return m.connectorAuth; });
        var bad = allBad.filter(function (m) { return !m.connectorAuth; });
        var connFold = conn.length ? h('details', { class: 'mcp-conn', 'data-mcp-connectors': String(conn.length) },
          h('summary', { text: 'claude.ai 커넥터 ' + conn.length + '개가 로그인 전이에요' }),
          h('ul', { class: 'mcp-l' }, conn.map(function (m) { return h('li', { 'data-mcp-server': m.name }, h('span', { class: 'mcp-n', text: m.name })); }))) : null;
        if (!bad.length) notices.push(h('div', { class: 'banner info', 'data-mcp': 'connectors', role: 'status' }, connFold));
        else notices.push(h('div', { class: 'banner mcp', 'data-mcp': 'problem', role: 'status' },
          h('b', { class: 'mcp-t', text: '연결이 안 된 도구가 있어요' }),
          h('span', { class: 'mcp-d', text: 'AI가 아래 도구를 쓰려 해도 못 쓸 수 있어요.' }),
          h('ul', { class: 'mcp-l' }, bad.map(function (m) {
            return h('li', { 'data-mcp-server': m.name },
              h('span', { class: 'mcp-n', text: m.name + ' · ' + m.label }),
              m.error ? h('details', { class: 'mcp-more' }, h('summary', { text: '자세히' }), h('span', { class: 'mono', text: MS(m.error) })) : null,
              m.canReconnect ? Button({ variant: 'secondary', size: 'sm', legacy: 'pill line sm mcp-again', disabled: mcpBusy, text: mcpBusy === m.name ? '연결하는 중…' : '다시 연결하기', onClick: function () { mcpReconnect(m.name); } }) : null);
          })),
          connFold,
          mcpErr ? h('span', { class: 'mcp-err', role: 'alert', text: mcpErr }) : null));
      }  // 터미널 세션(unknown)은 띠를 띄우지 않고 "자세히 > 기술 정보" 에서 확인할 수 없다고 말한다(시안 G-09)
      if (s.handedOffTo) {
        notices.push(h('div', { class: 'banner info' }, h('span', { text: '다음 세션으로 넘어감 → ' }),
          link('/s/' + encodeURIComponent(s.handedOffTo), { text: '새 세션 보기' })));
      }
      if (s.forkedFrom) {
        notices.push(h('div', { class: 'banner info', 'data-forked': '1' }, h('span', { text: '터미널 세션에서 포크해요. 원래 터미널 세션은 그대로 있고, 거기에는 이 세션의 새 대화가 보이지 않아요. ' }),
          link('/s/' + encodeURIComponent(s.forkedFrom), { text: '원래 세션 보기' })));
      }
      regions.notices.replaceChildren.apply(regions.notices, notices);
      regions.memtop.replaceChildren.apply(regions.memtop, top);
    }

    // 이 일의 순서를 체크리스트로(AI 가 따로 알려 주는 할 일 목록은 데이터에 없다)
    function todoCard(s) {
      var steps = window.BHLogic.barSteps(s);
      if (!s.flowId || !steps.length) return null;
      return h('div', { class: 'q' }, h('span', { class: 'eb', text: '이 일의 순서' }),
        h('div', { class: 'todolist' }, steps.map(function (st) {
          return h('span', { class: st.state === 'done' || st.state === 'skipped' ? 'd' : st.state === 'now' ? 'n' : 'w', title: st.reason || null },
            h('i', { class: 'dot', 'aria-hidden': 'true' }), st.name + (st.state === 'now' ? ' · 지금' : st.state === 'skipped' ? ' (건너뜀)' : ''));
        })));
    }

    function reportMsg(s) {
      var rep = s.report, text = MS(rep && typeof rep === 'object' ? (rep.text || rep.markdown || rep.body || '') : (rep || ''));
      var when = rep && typeof rep === 'object' ? (rep.updatedAt || rep.at || rep.time) : null;
      var box = h('div', { class: 'ai', 'data-r': 'report' }, h('span', { class: 'eb', text: 'AI' + (when ? ' · ' + clock(when) + ' 기준' : '') }));
      if (!String(text).trim()) {
        box.appendChild(UI.EmptyState({ legacy: 'quiet', text: s.status === 'running' ? '이번 차례가 끝나면 Claude Code의 결과 보고가 여기에 나타나요.' : '아직 결과 보고가 없어요.' }));
        return box;
      }
      var long = String(text).split('\n').length > 28 || String(text).length > 2200;
      var body = h('div', { class: 'report-body' + (long && !reportOpen ? ' clip' : ''), tabindex: long ? '0' : null });
      body.appendChild(window.BHMarkdown.render(String(text)));
      box.appendChild(body);
      if (long) box.appendChild(Button({ variant: 'secondary', size: 'sm', legacy: 'disclose', icon: 'chev', attrs: { 'aria-expanded': String(reportOpen) }, text: reportOpen ? '접기' : '펼치기', onClick: function () { reportOpen = !reportOpen; paintMsgs(cur()); } }));
      return box;
    }

    // 대화 한 칸: 내 말은 말풍선(줄바꿈 그대로), AI 말은 마크다운(긴 글은 접기)
    // 바뀌지 않은 대화 칸은 만들어 둔 노드를 그대로 쓴다(#793): 이벤트마다 마크다운을 다시 풀고 노드를 다시 만들지 않는다.
    // 칸 모양에 드는 값(시각·글·펼침·첨부)이 키에 다 들어 있어야 한다. 이번 그리기에서 쓴 것만 다음으로 넘긴다.
    var chatCache = {}, chatNext = {};
    function chatCached(ck, build) {
      var el = (!chatNext[ck] && chatCache[ck]) || build();  // 같은 키가 두 칸이면 한 노드를 두 번 쓰지 않는다
      if (!chatNext[ck]) chatNext[ck] = el;
      return el;
    }
    function chatMe(c) {
      var key = 'me|' + String(c.t) + '|' + String(c.text) + '|' + JSON.stringify(c.attachments || null);  // 첨부(#860)도 칸 모양이라 키에 넣는다
      return chatCached(key, function () {
        var text = MS(window.BHLogic.hideSkillLine(c.text)), chips = window.BHAttach.chatChips(h, c.attachments);
        if (!chips) return h('div', { class: 'me', 'data-chat': 'me', text: text });
        return h('div', { class: 'me', 'data-chat': 'me' }, text && text !== window.BHAttach.PLACEHOLDER ? h('div', { text: text }) : null, chips);  // 첨부는 이름·형식·크기만 기록에 있다
      });
    }
    // 「생각하고 있어요」 · 「명령 실행 중」 한 줄. 같은 노드를 이어 써서(키 하나) 다시 그릴 때마다 읽기 프로그램이 되풀이해 읽지 않게, 글만 바꾼다
    function chatThinking(s) {
      var t = window.BHLogic.thinkingOf(s, sent.map(function (m) { return m.at; }), Date.now() / 1000, skillLabel);
      if (!t) return null;
      var el = chatCached('thinking', function () {
        return h('div', { class: 'po-think', 'data-chat': 'thinking', role: 'status', 'aria-live': 'polite' },
          h('span', { class: 'po-think-text' }),
          h('span', { class: 'po-think-dots', 'aria-hidden': 'true' }, h('i'), h('i'), h('i')));
      });
      var tx = el.querySelector('.po-think-text');
      if (tx.textContent !== t.text) tx.textContent = t.text;
      el.setAttribute('data-think', t.action ? 'action' : 'think');
      return el;
    }
    // 콘솔 · 하네스 훅이 넣은 글(예: 기억을 요약했어요 · 35,779 → 8,449 토큰, 마무리 안내). 실패·확인 못 함은 tone 으로 구분한다.
    // AI 답과 섞이지 않게 정보 아이콘 + 「하네스 안내」 이름을 단 칸으로 그린다(12-01 가독성 C-CHAT-4)
    var SVGNS_NOTE = 'http://www.w3.org/2000/svg';
    function noteIcon() {
      function put(n, at) { Object.keys(at).forEach(function (k) { n.setAttribute(k, at[k]); }); return n; }
      var svg = put(document.createElementNS(SVGNS_NOTE, 'svg'), { viewBox: '0 0 16 16', width: '16', height: '16', 'aria-hidden': 'true', class: 'hn-ic' });
      [['circle', { cx: '8', cy: '8', r: '8', class: 'hn-ic-bg' }], ['rect', { x: '7.1', y: '7', width: '1.8', height: '5', rx: '.9', class: 'hn-ic-fg' }], ['circle', { cx: '8', cy: '4.6', r: '1.1', class: 'hn-ic-fg' }]].forEach(function (p) {
        svg.appendChild(put(document.createElementNS(SVGNS_NOTE, p[0]), p[1]));
      });
      return svg;
    }
    function chatNote(c) {
      return h('div', { class: 'reqnote chat-note', 'data-chat': 'note', 'data-note-tone': c.tone || '' },
        h('div', { class: 'hn-name' }, noteIcon(), h('span', { text: '하네스 안내' })),
        h('div', { class: 'hn-body', text: String(c.text || '') }));
    }
    // same: 같은 분 안에 바로 앞 AI 칸에 이어진 칸이면 「AI · 시각」 라벨을 다시 달지 않는다(C-CHAT-2)
    function chatAi(c, same) {
      return chatCached('ai|' + String(c.t) + '|' + (chatOpen[String(c.t)] ? 1 : 0) + '|' + (same ? 1 : 0) + '|' + String(c.text), function () { return chatAiBuild(c, same); });
    }
    function chatAiBuild(c, same) {
      var text = MS(c.text || ''), key = String(c.t), open = !!chatOpen[key];
      var long = text.split('\n').length > 28 || text.length > 2200;
      var box = h('div', { class: 'ai' + (same ? ' ai-cont' : ''), 'data-chat': 'ai' }, same ? null : h('span', { class: 'eb', text: 'AI' + (c.t ? ' · ' + clock(c.t) : '') }));
      var body = h('div', { class: 'report-body' + (long && !open ? ' clip' : ''), tabindex: long ? '0' : null });
      body.appendChild(window.BHMarkdown.render(text));
      box.appendChild(body);
      if (long) box.appendChild(Button({ variant: 'secondary', size: 'sm', legacy: 'disclose', icon: 'chev', attrs: { 'aria-expanded': String(open) }, text: open ? '접기' : '펼치기', onClick: function () { chatOpen[key] = !open; paintMsgs(cur()); } }));
      return box;
    }
    var qc = questionCards(function () { draw(); }, function () { refetchSoon(); });
    if (kept) qc.adopt(kept.qInline);
    var askCard = qc.askCard, inlineQuestion = qc.inlineQuestion;
    // MCP 질문(#885): 대화 안에서 바로 폼으로 답한다. 내용을 아직 못 받았으면 '네 차례' 카드로
    function inlineElicit(rid) {
      var r = requests.get(rid);
      if (stampActive(rid) || (r && r.status && r.status !== 'pending')) return stampStub(rid);
      return elicitCard(rid, draw, refetchSoon) || askCard(rid);
    }
    // 질문·승인 요청: 기다리는 중이면 질문은 그 자리에서 고르고 승인은 '네 차례' 카드(여기서 한 번만), 끝났으면 답을 한 줄로
    function chatReq(c, s, drawn) {
      var pend = (s.pendingRequestIds || []).indexOf(c.id) >= 0;
      var stamped = stampActive(c.id) && (c.kind === 'question' || c.kind === 'elicitation');  // 방금 답해서 도장이 찍힌 카드는 처리됨으로 바뀐 뒤에도 잠깐 남긴다(Post)
      if ((pend && !c.answer) || stamped) { drawn[c.id] = true; return c.kind === 'question' ? inlineQuestion(c.id) : c.kind === 'elicitation' ? inlineElicit(c.id) : askCard(c.id); }
      var label = c.kind === 'question' ? '질문' : '승인 요청', plan = c.title === '계획 확인' || c.kind === 'elicitation';  // MCP 질문은 제목에 이미 "연결 도구(…)가 묻는 것" 이 있다
      return h('div', { class: 'reqnote', 'data-chat': 'req', 'data-chat-req': c.id },
        (plan ? '' : label + ': ') + MS(c.title || '') + ' → ' + (c.answer ? MS(c.answer) : '처리 결과를 알 수 없어요'));
    }
    // 하네스 훅이 막은 이유(#650): 막힘은 빨간 ✕ 카드, 검사를 못 해 멈춘 건 보라 점선 ? 카드
    var HOOK_NAMES = {
      'pre-bash-git-guard': 'git 명령 검사', 'stop-deliver': '마무리 확인', 'pre_write_guard': '파일 쓰기 검사',
      'agent_delegation_guard': '서브에이전트 호출 검사', 'mcp_source_guard': 'SAP 소스 쓰기 검사', 'activation_gate': '활성화 확인'
    };
    // API 오류·재시도·사용 한도 카드(#865). 훅 막힘(✕·?) 카드와 섞지 않고 ⚠ 표시와 노란 테두리를 쓴다. 원문은 "자세히" 안에만
    function apiCard(s) {
      var n = apiNote(s);
      if (!n) return null;
      var key = 'api:' + n.kind, open = !!chatOpen[key];
      var card = h('div', { class: 'bad q apierr ' + n.tone, 'data-chat': 'api', 'data-api-kind': n.kind, role: n.tone === 'err' ? 'alert' : 'status' });
      card.appendChild(h('span', { class: 'tagx', text: n.tag }));
      card.appendChild(UI.Title({ legacy: 'bt', text: n.title }));
      card.appendChild(h('span', { class: 'sm', 'data-api-body': '1', text: n.body }));
      if (n.raw) {
        if (open) card.appendChild(h('span', { class: 'sm mono', 'data-api-raw': '1', text: MS(n.raw) }));
        // 혼자 있는 단추라 테두리를 둔다(quiet-edge 는 다른 단추와 나란할 때만 글자 단추로 읽힌다, #900)
        card.appendChild(ButtonGroup({ legacy: 'acts', children: [Button({ variant: 'secondary', legacy: 'pill line', attrs: { 'data-api-more': '1', 'aria-expanded': String(open) },
          text: open ? '자세히 접기' : '자세히 보기', onClick: function () { chatOpen[key] = !open; paintMsgs(cur()); } })] }));
      }
      return card;
    }
    function chatBlock(c, s) {
      var cannot = c.kind === 'cannot_check', name = HOOK_NAMES[c.hook] || (/[A-Za-z]/.test(String(c.hook || '')) ? '하네스 검사' : String(c.hook || '하네스 훅'));  // 모르는 훅 이름은 영문 그대로 내지 않는다(#794)
      var text = String(c.text || ''), fix = String(c.fix || '').trim(), key = 'b' + String(c.t), open = !!chatOpen[key];
      // 원문 끝의 "다음: …" 줄은 아래 "고치는 법" 과 같은 글이라, 고치는 법이 있으면 원문에서는 뺀다(#791: 두 번 나오지 않게)
      var cut = fix ? text.search(/(^|\n)[ \t]*다음:/) : -1, body = cut >= 0 ? text.slice(0, cut) : text;
      var lines = body.split('\n'), first = lines[0].trim(), rest = lines.slice(1).join('\n').trim();
      var SENT = /^(.+?[.!?。](?=\s|$))\s*(.*)$/;  // 시안 G-23: 본문은 앞 두 문장, 셋째부터는 접기
      var m = first.match(SENT), m2 = m && m[2] ? m[2].match(SENT) : null;
      var head1 = m ? m[1] : first, head = m && m[2] ? head1 + ' ' + (m2 ? m2[1] : m[2]) : head1;
      var more = ((m2 ? m2[2] : '') + (rest ? '\n' + rest : '')).trim();
      // 영문 도구·훅 이름은 카드 본문에 그대로 두지 않고 쉬운 말로 바꿔 보인다(#794). 원문은 "검사 원문" 안에만 있고, AI 에게 보내는 글도 원문을 쓴다.
      // 우회 안내 문장(DELIVER=1 등)은 카드와 AI 에게 보내는 글에서 뺀다. 원문은 "검사 원문" 안에만 있다(#1018).
      var SB = window.BHLogic.stripBypass, origHead = head, origFix = fix, origMore = more;
      head = SB(head); fix = SB(fix); more = SB(more);
      var dropped = head !== origHead.trim() || fix !== origFix.trim() || more !== origMore.trim() || SB(text) !== text.trim();  // 서버가 이미 뺀 문장도 원문(text)에는 남아 있으니 "검사 원문" 에서 볼 수 있게
      var PW = window.BHLogic.plainReason, headShow = MS(PW(head)), fixShow = MS(PW(fix)), moreShow = MS(PW(more));
      var changed = headShow !== head || fixShow !== fix || moreShow !== more;
      var rawShow = MS(dropped ? text : changed ? (head + (more ? '\n' + more : '') + (fix ? '\n고치는 법: ' + fix : '')).trim() : more);
      var card = h('div', { class: 'bad q ' + (cannot ? 'unsure' : 'blocked'), 'data-chat': 'block', 'data-block-kind': cannot ? 'cannot_check' : 'blocked' });
      card.appendChild(h('span', { class: 'tagx ' + (cannot ? 'unk' : 'fail'), text: cannot ? '? 확인 못 함' : '✕ 막힘' }));
      card.appendChild(UI.Title({ legacy: 'bt', text: (cannot ? '검사를 못 해서 멈췄어요 · ' : '하네스 검사가 막았어요 · ') + name }));
      card.appendChild(h('span', { class: 'sm', 'data-block-head': '1', text: headShow }));
      if (rawShow && open) card.appendChild(h('span', { class: changed ? 'sm mono' : 'sm', 'data-block-more': '1', text: rawShow }));
      if (fix) card.appendChild(h('span', { class: 'sm', 'data-block-fix': '1', text: '고치는 법: ' + fixShow }));
      // 시안 G-16: 막힘 [그렇게 고쳐 줘](진한) [내가 직접 볼게](테두리) [검사 원문](글자) /
      //            확인 못 함 [검사 다시 돌리기](진한) [관리자에게 알리기](테두리). 보낼 수 없는 세션이면 보내는 단추는 빼고 나머지만.
      var hkey = 'h' + String(c.t), mine = !!chatOpen[hkey], note = chatOpen['n' + String(c.t)] || '';
      var raw = rawShow ? Button({ variant: 'secondary', legacy: 'pill line quiet-edge', text: open ? '원문 접기' : '검사 원문 보기', attrs: { 'data-block-raw': '1', 'aria-expanded': String(open) },
        onClick: function () { chatOpen[key] = !open; paintMsgs(cur()); } }) : null;
      // 시안 G-23: 막힘 카드 아래 "비슷한 기록 n건 — …" 한 줄(막힘 사유 낱말로 지난 기록을 찾는다). 확인 못 함 카드에는 두지 않는다.
      var simRow = cannot ? null : tb.similarRow(s, c, name + ' 막힘 ' + head1, function () { if (built) paintMsgs(cur()); });
      var send = s.canSend === true;
      if (mine) {
        // 직접 보기로 했으면 다음 할 일을 한 줄로 알리고, 마음이 바뀌면 되돌릴 수 있게 한다(#791)
        card.appendChild(h('p', { class: 'note-muted', 'data-block-mine': '1', text: '직접 보기로 했어요. ' + (send ? '고친 뒤 “다 고쳤으니 이어서 하기” 를 눌러 주세요.' : '터미널에서 고친 뒤 이어서 하면 돼요.') }));
        // 덜 중요한 것 → 주요 동작(primary 가 맨 오른쪽, R-BTN-3)
        card.appendChild(ButtonGroup({ legacy: 'acts', children: [raw,
          Button({ variant: 'secondary', legacy: 'pill line', text: '다시 고르기', attrs: { 'data-block-undo': '1' }, onClick: function () { chatOpen[hkey] = false; paintMsgs(cur()); } }),
          send ? Button({ variant: 'primary', legacy: 'pill dark', text: '다 고쳤으니 이어서 하기', attrs: { 'data-block-done': '1' }, onClick: function () { sendFollow('다 고쳤어. 하네스 훅이 막은 일을 이어서 해 줘.'); } }) : null] }));
        if (simRow) card.appendChild(simRow);
        return card;
      }
      var terminal = !send ? h('p', { class: 'note-muted', 'data-block-terminal': '1', text: cannot
        ? '이 세션은 터미널에서 열어서 여기서 다시 돌릴 수 없어요. 터미널에서 같은 일을 다시 시켜 주세요.'
        : '이 세션은 터미널에서 열어서 여기서 고쳐 달라고 보낼 수 없어요. 터미널에서 고쳐 주세요.' }) : null;
      var acts = cannot
        ? [Button({ variant: 'secondary', legacy: 'pill line', text: '관리자에게 알리기', attrs: { 'data-block-admin': '1' },
              onClick: function () {
                var msg = '[하네스 검사 못 함] ' + name + '\n' + MS(text) + (s.cwd ? '\n폴더: ' + s.cwd : '');  // 메신저로 나가는 글이라 비밀 값을 가린다(#827)
                var done = function (ok) { chatOpen['n' + String(c.t)] = ok ? '보낼 내용을 복사했어요. 팀 메신저에 붙여 넣어 관리자에게 알려 주세요.' : COPY_FAIL; paintMsgs(cur()); };
                try { navigator.clipboard.writeText(msg).then(function () { done(true); }, function () { done(false); }); } catch (e) { done(false); }
              } }),
           send ? Button({ variant: 'primary', legacy: 'pill dark', text: '검사 다시 돌리기', attrs: { 'data-block-send': '1' },
              onClick: function () { sendFollow('검사를 못 해서 멈춘 일을 다시 시도해 줘: ' + head + (fix ? '\n고치는 법: ' + fix : '')); } }) : null]
        : [raw,
           Button({ variant: 'secondary', legacy: 'pill line', text: '직접 보기', attrs: { 'data-block-self': '1' },
              onClick: function () { chatOpen[hkey] = true; paintMsgs(cur()); } }),
           send ? Button({ variant: 'primary', legacy: 'pill dark', text: '그렇게 고치기', attrs: { 'data-block-send': '1' },
              onClick: function () { sendFollow('하네스 훅이 막은 이유대로 고쳐 줘: ' + head + (fix ? '\n고치는 법: ' + fix : '')); } }) : null];
      card.appendChild(ButtonGroup({ legacy: 'acts', children: acts }));
      if (terminal) card.appendChild(terminal);
      if (note) card.appendChild(h('p', { class: 'note-accent' + (note === COPY_FAIL ? ' is-err' : ''), role: 'status', text: note }));
      if (simRow) card.appendChild(simRow);
      return card;
    }
    // 새 항목이 왔을 때 보던 자리가 대화 끝 근처일 때만 아래로 따라간다(위로 올려 읽는 중이면 그대로 둔다)
    function chatEndNear() {
      var el = regions.msgs;
      if (!el || !el.getBoundingClientRect || typeof window.innerHeight !== 'number') return false;
      return el.getBoundingClientRect().bottom <= window.innerHeight + 160;
    }
    var CHAT_FOLD = 12;
    function chatList(s, items, drawn) {
      var out = [], hidden = chatAll ? 0 : Math.max(0, items.length - CHAT_FOLD);
      if (s.chatPartial) out.push(h('p', { class: 'quiet', 'data-chat-partial': '1', text: '터미널에서 한 대화는 내 말과 AI 마지막 답만 보여요.' }));
      if (items.length > CHAT_FOLD) {
        out.push(Button({ variant: 'secondary', size: 'sm', legacy: 'disclose', icon: 'chev', attrs: { 'data-chat-fold': '1', 'aria-expanded': String(chatAll) },
          text: chatAll ? '앞 대화 접기' : '앞 대화 ' + hidden + '개 펼치기', onClick: function () { chatAll = !chatAll; paintMsgs(cur()); } }));
      }
      var prevAi = null;  // 바로 앞 AI 칸(하네스 안내는 건너뛴다 — 시안: 안내 뒤에 이어진 AI 칸도 라벨 없음)
      items.slice(hidden).forEach(function (c) {
        var same = c.role === 'ai' && !!prevAi && !!c.t && !!prevAi.t && clock(prevAi.t) === clock(c.t);
        if (c.role !== 'note') prevAi = c.role === 'ai' ? c : null;
        var el = c.role === 'me' ? chatMe(c) : c.role === 'ai' ? chatAi(c, same) : c.role === 'req' ? chatReq(c, s, drawn) : c.role === 'block' ? chatBlock(c, s) : c.role === 'note' ? chatNote(c) : null;
        if (el) out.push(el);
        var back = c.role === 'me' ? chatRewind(c, s) : null;
        if (back) out.push(back);
      });
      return out;
    }

    // 대화: 서버가 쌓은 대화(없으면 AI 마지막 보고) → 방금 보낸 말 → 순서·검토 요청 카드 → 네 차례(질문·승인) → 멈추기
    function paintMsgs(s) {
      chatNext = {};
      var items = (Array.isArray(s.chat) ? s.chat : []).filter(function (c) { return c && typeof c === 'object'; });
      var drawn = {}, out = [];
      if (items.length) {
        out = chatList(s, items, drawn);
        // 서버 대화에 같은 글이 들어왔으면 이 탭에서 방금 보낸 말은 지운다
        sent = sent.filter(function (m) {
          return !items.some(function (c) { return c.role === 'me' && String(c.text || '').trim() === m.text.trim() && (Number(c.t) || 0) >= m.at - 30; });
        });
      } else {
        out = [reportMsg(s)];
      }
      sent.forEach(function (m) { out.push(chatMe({ text: m.text, attachments: m.attachments })); });
      var think = post ? chatThinking(s) : null;  // Post: 내 말 뒤 AI 답이 오기 전까지 대화 끝(AI 쪽)에 「생각하고 있어요」(2026-12-02)
      if (think) out.push(think);
      var note = askedNote(s);
      if (note) out.push(note);
      if (s.status === 'running') { var td = todoCard(s); if (td) out.push(td); }
      var prc = s.phase === 'finished' ? null : post ? prMemo(s) : ui.prCard(s);  // 합쳐진 뒤에는 PR 카드를 두지 않는다(시안 G-12). Cozy Office 는 대화에 한 줄 메모(J9)
      if (prc) out.push(prc);
      if (s.phase === 'approval') out.push(h('div', { class: 'ai muted', 'data-approval-note': '1' }, '머지되면 여기와 홈에서 알려 줄게요. 그동안 다른 작업을 해도 돼요.'));
      (s.pendingRequestIds || []).forEach(function (rid) {
        if (drawn[rid]) return;
        var card = inlineQuestion(rid);
        if (card) out.push(card);
      });
      var tbAsk = tb.suggestCard(s, function () { if (built) paintMsgs(cur()); });  // 시안 G-23: 막힘이 풀렸을 때 "기록해 둘까?"
      if (tbAsk) out.push(tbAsk);
      var apc = apiCard(s);
      if (apc) out.push(apc);
      var last = items[items.length - 1];
      var key = items.length + ':' + (last ? String(last.t) + String(last.answer || '') : '');
      var follow = chatKey !== null && key !== chatKey && chatEndNear();
      chatKey = key;
      if (s.managed && s.status === 'running') {
        out.push(interruptAsk
          ? UI.Row({ legacy: 'acts', children: [h('span', { class: 'quiet', text: '진행 중인 작업을 멈출까요?' }), ButtonGroup({ legacy: 'acts ui-row-end', children: [
            Button({ variant: 'secondary', size: 'sm', legacy: 'pill line sm', text: '취소하기', onClick: function () { interruptAsk = false; draw(); } }),
            Button({ variant: 'danger', size: 'sm', legacy: 'pill dark sm', text: '멈추기', onClick: interrupt })] })] })
          : ButtonGroup({ legacy: 'acts', children: [Button({ variant: 'secondary', size: 'sm', legacy: 'pill line sm', text: '작업 멈추기', onClick: function () { interruptAsk = true; draw(); } })] }));
      }
      chatCache = chatNext;
      keepFocus(regions.msgsList, function () { keepLeading(regions.msgsList, out); });  // 입력 중인 칸은 새 노드로 바뀌어도 포커스·값·커서를 되돌린다. 앞에서부터 그대로인 칸은 건드리지 않는다(레이아웃이 뒤쪽만 다시 돈다, #793)
      placeLegend();  // 범례 칸은 다시 그릴 때 빠지므로 첫 안내 줄 바로 뒤에 다시 놓는다(S1)
      regions.after.hidden = s.phase !== 'approval';
      regions.after.replaceChildren.apply(regions.after, s.phase === 'approval' ? [Button({ variant: 'secondary', legacy: 'pill line', text: '다시 확인하기', attrs: { 'data-recheck': '1' }, onClick: function () {
          api('POST', '/api/sessions/' + encodeURIComponent(id) + '/flow/refresh', {}).then(refetchSoon, function () {});
        } }),
        Button({ variant: 'secondary', legacy: 'pill line', href: '/', text: '다른 작업 하러 가기', attrs: { 'data-go-other': '1' }, onClick: onLinkClick })] : []);
      var tail = regions.msgsList.lastChild;
      if (follow && tail && tail.scrollIntoView) tail.scrollIntoView({ block: 'nearest' });
    }

    function paint(s) {
      if (deferWhileComposing(root, paintAgain)) return;
      keepFocus(root, function () { paintNow(s); });
    }
    function paintAgain() { if (!gone && built) paint(cur()); }
    function paintNow(s) {
      var tt = s.title || baseName(s.cwd) || '세션';
      setTitle(tt);
      paintHead(s); paintStages(s); paintStrip(s); paintNotices(s);
      paintHere(s);
      paintMsgs(s);
      paintSubs(s);
      paintPerm(s);
      paintMemory(s);
      parts.checks.update(s); parts.flow.update(s); parts.tools.update();
      parts.folder.update(s.cwd, window.BHLogic.sameFolderBusy(s, Array.from(sessions.values())), function (path) { draft.cwd = path; draft.picked = null; });
      parts.docs.update(s);
      syncSide();
      paintFollow(s);
      paintFiles(s);
      paintLog(s);
      paintTech(s);
      paintInsp(s);
      syncLegend();
    }

    // 시안: 만든 산출물 칸은 올릴 차례(G-09)와 일하는 중에만, 그리고 보여 줄 문서가 있을 때만(G-07·16·18 은 대화 판이 본문 전체).
    // 승인 기다림(G-10)·끝남(G-12)·새 세션 점검(G-13)에는 없다.
    function syncSide() {
      var s = cur();
      if (post) { regions.side.hidden = !parts.docs.has(); regions.noDocs.hidden = parts.docs.has(); return; }  // Post: 산출물 탭 안에 늘 있다
      regions.side.hidden = !!s.phase || window.BHLogic.autoChecksOpen(s) || !parts.docs.has();
      regions.side.className = 'sess-side' + (s.status === 'running' ? ' run' : '');
    }

    function paintFollow(s) {
      var can = s.canSend !== false;
      // 시안 G-10: 승인을 기다리는 동안엔 입력칸이 없다. 검사가 실패해 AI 가 고쳐야 하면 남긴다.
      regions.follow.hidden = s.phase === 'approval' && !window.BHLogic.checksFailed(s);
      regions.followInput.disabled = !can; regions.followBtn.disabled = !can;
      regions.followComp.setEnabled(s.canAttach !== false);  // 터미널에서 연 세션은 첨부를 보낼 수 없다
      var why = regions.follow.querySelector('[data-why]');
      why.textContent = can ? '' : (s.cannotSendReason || '이 세션에는 지금 요청을 보낼 수 없어요.');
      // 아래 "콘솔에서 이어 가기" 칸이 보이면 '터미널에서만' 처럼 읽히지 않게 그 칸을 가리킨다(#867)
      if (!can && !s.managed && s.id) why.textContent = why.textContent.replace('터미널에서 이어서 말해 주세요.', '터미널에서 이어서 말하거나, 아래에서 콘솔로 이어 가세요.')  // 서버 store.py CANNOT_SEND_IDLE 의 뒤 문장과 글자가 같아야 한다;
      why.hidden = can;
      // 막힘이 있는데 터미널 세션이라 입력칸이 잠겼으면 이유를 눈에 띄는 색으로 한 번 더(#791). 막힘이 없을 땐 시안대로 작은 회색 글
      why.className = !can && window.BHLogic.blockOf(s) ? 'note-attn' : 'note-muted';
      paintCont(s);
      paintFollowNote();
    }

    function paintFiles(s) {
      var out = [];
      var prs = (s.prLinks || []).map(function (p) { return typeof p === 'string' ? { url: p } : p; }).filter(function (p) { return p && p.url; });
      if (prs.length) out.push(h('section', post ? { class: 'po-tg', 'data-tg': 'pr' } : { class: 'mt-40' }, post ? h('h3', { class: 'po-tg-h', text: 'PR' }) : h('h2', { class: 'label', text: 'PR' }),
        h('ul', { class: 'plain-list' }, prs.map(function (p) {
          var u = safeHttp(p.url);
          return h('li', null, u ? h('a', { href: u, target: '_blank', rel: 'noopener noreferrer', text: p.title || p.url }) : h('span', { text: p.title || p.url }), p.number ? h('span', { class: 'd', text: '#' + p.number }) : null);
        }))));
      var files = (s.changedFiles || []).map(function (f) { return typeof f === 'string' ? { path: f } : f; }).filter(function (f) { return f && f.path; });
      // Post 기술 탭(C-SESS-4 · 8): 묶음 「바뀐 파일 N개」. 줄마다 구분선 없이 13px 고정폭, 항목 사이 4px, 긴 경로는 「/」 뒤에서만 줄을 바꾼다
      if (files.length && post) out.push(h('section', { class: 'po-tg', 'data-tg': 'files' }, h('h3', { class: 'po-tg-h', text: '바뀐 파일 ' + files.length + '개' }),
        h('ul', { class: 'po-tfiles' }, files.map(function (f) {
          var delta = f.added != null || f.deleted != null ? '+' + (f.added || 0) + ' −' + (f.deleted || 0) : (f.delta || f.status || '');
          return h('li', null, h('span', { class: 'po-path', title: f.path }, slashBreaks(f.path, true)), delta ? h('span', { class: 'd', text: delta }) : null);
        }))));
      else if (files.length) out.push(h('section', { class: 'mt-40' }, h('h2', { class: 'label', text: '바뀐 파일 ' + files.length + '개' }),
        h('ul', { class: 'plain-list' }, files.map(function (f) {
          var delta = f.added != null || f.deleted != null ? '+' + (f.added || 0) + ' −' + (f.deleted || 0) : (f.delta || f.status || '');
          return h('li', null, h('span', { class: 'mono wrap-any', text: f.path }), delta ? h('span', { class: 'd', text: delta }) : null);
        }))));
      regions.files.replaceChildren.apply(regions.files, out);
    }

    function paintLog(s) {
      var log = (s.log || []).slice().reverse(), shown = logAll ? log : log.slice(0, 30);
      var sec = h('section', { class: 'mt-64' }, h('h2', { class: 'label', text: '이 세션에서 일어난 일' }));
      if (!log.length) sec.appendChild(UI.EmptyState({ legacy: 'note-muted', text: '아직 기록이 없어요.' }));
      else {
        sec.appendChild(h('ul', { class: 'logs' }, shown.map(function (l) { return h('li', null, h('time', { text: clock(l.time) }), h('span', { text: MS(l.text) })); })));
        if (log.length > shown.length) sec.appendChild(Button({ variant: 'secondary', size: 'sm', legacy: 'disclose', icon: 'chev', text: '이전 기록 ' + (log.length - shown.length) + '개 펼치기', onClick: function () { logAll = true; paintLog(cur()); } }));
      }
      regions.log.replaceChildren(sec);
    }

    // 모르면 모른다고, 연결됨으로 뭉개지 않는다(#864). init 을 못 받은 세션(none)은 줄을 안 그린다
    function mcpTechLine(m) {
      m = m || {};
      if (m.state === 'unknown') return '터미널에서 연 세션이라 여기서는 연결됐는지 확인할 수 없어요';
      if (m.state === 'ok') return '모두 연결됨';
      if (m.state === 'problem') return '연결 안 됨: ' + (m.servers || []).filter(function (x) { return x.problem; }).map(function (x) { return x.name; }).join(', ');
      return '';
    }

    /* 경로 글자를 「/」 뒤에서만 줄을 바꾸게(C-SESS-8): 「/」 마다 뒤에 줄바꿈 자리(wbr)를 둔다. path 면 「/」 사이 한 마디를 안 끊기게 감싼다
       (브라우저는 「-」 뒤에서도 끊는다). 칸보다 긴 마디(40자 넘음)는 감싸지 않아 칸 밖으로 넘치지 않고 그 안에서 줄을 바꾼다 */
    function slashBreaks(text, path) {
      var parts = String(text).split('/'), out = [];
      parts.forEach(function (p, i) {
        var seg = p + (i < parts.length - 1 ? '/' : '');
        if (seg) out.push(path && seg.length <= 40 ? h('span', { class: 'po-nw', text: seg }) : seg);
        if (i < parts.length - 1) out.push(h('wbr'));
      });
      return out;
    }
    // Post 기술 탭(C-SESS-4 · 8): 묶음 「세션」 · 「위치」, 항목은 라벨 위 · 값 아래. 경로 · ID 는 고정폭(m), 말은 본문
    function techGroup(key, title, rows) {
      rows = rows.filter(function (r) { return r[1]; });
      if (!rows.length) return null;
      return h('section', { class: 'po-tg', 'data-tg': key }, h('h3', { class: 'po-tg-h', text: title }),
        h('dl', { class: 'po-tkv' }, rows.map(function (r) {
          var o = r[2] || {}, val = String(r[1]);
          return h('div', null, h('dt', { text: r[0] }),
            h('dd', { class: [o.mono ? 'm' : '', o.clamp ? 'clamp' : ''].filter(Boolean).join(' ') || null, title: o.clamp ? val : null }, o.mono ? slashBreaks(val, o.path) : val));
        })));
    }
    function paintTechPost(s, subs) {
      var PL = window.BHPostLogic, st = PL ? PL.LABEL[PL.stateOf(s, window.BHLogic)] : '';  // 상태 이름은 목록 · 머리 칩과 같은 말(idle → 쉬는 중)
      var M = { mono: true }, P = { mono: true, path: true };
      regions.tech.replaceChildren(h('div', { class: 'tech po-tech' },
        techGroup('session', '세션', [
          ['상태', st], ['실행 방식', s.managed ? '콘솔이 띄운 세션' : '터미널 세션'],
          ['모델', modelLine(s).replace(/^모델: /, '').replace(/ · 에포트: /, ' · 에포트 '), M], ['권한 모드', s.permissionMode, M],
          ['서브에이전트', subs.length ? subs.join('\n') : '돌고 있는 서브에이전트 없음'], ['연결 도구(MCP)', mcpTechLine(s.mcp)]]),
        techGroup('place', '위치', [
          ['저장소', s.repo, P], ['브랜치', s.branch, P], ['작업 폴더', s.cwd, P],
          ['현재 동작', s.currentAction, { mono: true, clamp: true }], ['세션 ID', s.id, M]])));
    }

    function paintTech(s) {
      var open = regions.tech.querySelector('details') ? regions.tech.querySelector('details').open : false;
      var subs = (s.subagents || []).map(function (a) { return typeof a === 'string' ? a : [a.model || a.name || a.type, a.task || a.description || a.state || a.status].filter(Boolean).join(' · '); });
      if (post) { paintTechPost(s, subs); return; }
      var rows = [
        ['저장소', [s.repo, s.branch].filter(Boolean).join(' / ')],
        ['작업 폴더', s.cwd], ['현재 동작', s.currentAction], ['현재 스킬', s.currentSkill], ['상태', s.status],
        ['권한 모드', s.permissionMode], ['모델', modelLine(s).replace(/^모델: /, '').replace(/ · 에포트: /, ' · 에포트 ')], ['세션 ID', s.id], ['실행 방식', s.managed ? '콘솔이 띄운 세션' : '터미널 세션'],
        ['서브에이전트', subs.length ? subs.join('\n') : '돌고 있는 서브에이전트 없음'],
        ['연결 도구(MCP)', mcpTechLine(s.mcp)]
      ].filter(function (r) { return r[1]; });
      var dl = h('dl', { class: 'kv' });
      rows.forEach(function (r) { dl.appendChild(h('dt', { text: r[0] })); dl.appendChild(h('dd', { class: r[0] === '서브에이전트' ? '' : 'mono', text: r[1] })); });
      var d = post ? h('div', { class: 'tech' }, dl) : h('details', { class: 'tech', open: open }, h('summary', { text: '기술 정보 보기' }), dl);  // Post: 기술 탭 안이라 접지 않는다
      regions.tech.replaceChildren(d);
    }

    fetchDetail();
    draw();
    /* 이벤트로 오는 다시 그리기는 몰아서 한다(#793): 훅 이벤트가 초당 수십 번 와도 화면은 0.25초에 한 번, 프레임에 맞춰 그린다.
       사용자가 누른 단추의 draw() 는 그대로 바로 그린다. */
    var soonOn = false, soonLast = 0, gone = false;
    function drawSoon() {
      if (soonOn || gone) return;
      soonOn = true;
      setTimeout(function () {
        requestAnimationFrame(function () { soonOn = false; soonLast = Date.now(); if (!gone) draw(); });
      }, Math.max(0, 250 - (Date.now() - soonLast)));
    }
    return {
      title: function () { return cur().title || ''; },
      onSession: function (sid) { if (sid === id) drawSoon(); },
      onRequest: function () { drawSoon(); },
      onData: function () { drawSoon(); },
      onLimits: function () { if (built) paintInsp(cur()); },
      keep: function () { return built ? { followVal: followVal, items: regions.followComp.keep(), qInline: qc.keep() } : null; },
      onRemoved: function (rid) { if (rid === id) { errored = new ApiError(404, ''); built = false; draw(); } },
      tick: function () {
        var el = regions.head && regions.head.querySelector('[data-elapsed]');
        var t = elapsedStr(cur().startedAt);
        if (el && t) el.textContent = ' · 경과 ' + t;
        if (regions.subs && runningSubagents(cur()).length) paintSubs(cur());  // 서브에이전트 경과 시간
      },
      destroy: function () { gone = true; clearTimeout(timer); Object.keys(parts).forEach(function (k) { parts[k].destroy(); }); }
    };
  }

  /* ---------- MCP 질문(elicitation) 카드(#885) ----------
     연결 도구(MCP 서버)가 사용자에게 값을 묻는 요청. 질문 카드(.q·.qopt·.qgroup)와 같은 모양으로 대화 안과 /r/:rid 에서 함께 쓴다.
     redraw: 상태가 바뀔 때 다시 그리는 함수, done: 답이 간 뒤 부르는 함수(action 을 준다). */
  var elicitSt = {};  // 요청 id -> { vals: {칸 이름: 값}, busy, err }
  var ELICIT_RES = { accept: ['답을 보냈어요.', '연결 도구가 받은 값으로 이어 가요.'], decline: ['거절했어요.', '연결 도구는 답을 못 받고 이어 가요.'], cancel: ['닫았어요.', '연결 도구는 답을 못 받고 이어 가요.'] };
  // Post: url 모드의 [다 했어] 는 값을 보내지 않고 "주소에서 할 일을 마쳤다" 고 알리는 것이라, 값을 받아 이어 간다는 글이 맞지 않는다.
  function elicitRes(action, info) {
    if (action === 'accept' && info && info.mode === 'url' && isPostTheme()) return ['마쳤다고 알렸어요.', '연결 도구가 그 뒤를 이어 가요.'];
    return ELICIT_RES[action];
  }
  var FORMAT_HINT = { email: '예: name@example.com', uri: '예: https://example.com', date: '예: 2026-11-12', 'date-time': '예: 2026-11-12T09:00:00' };
  function safeHttpUrl(u) { try { var x = new URL(String(u)); return x.protocol === 'http:' || x.protocol === 'https:' ? x.href : ''; } catch (e) { return ''; } }
  function elicitCard(rid, redraw, done, plain) {
    var r = requests.get(rid), info = r && r.elicitation;
    if (!info) return null;
    var fields = Array.isArray(info.fields) ? info.fields : [], isUrl = info.mode === 'url';
    function isNum(f) { return f.type === 'number' || f.type === 'integer'; }
    // schema 의 default 는 맞는 모양일 때만 처음 값으로 채운다(보기에 없는 값·타입이 다른 값은 버린다)
    function defaultOf(f) {
      var d = f.default, vals = (f.options || []).map(function (o) { return o.value; });
      if (f.type === 'boolean') return typeof d === 'boolean' ? d : undefined;
      if (f.type === 'enum') return vals.indexOf(d) >= 0 ? d : undefined;
      if (f.type === 'multi') return Array.isArray(d) && d.every(function (x) { return vals.indexOf(x) >= 0; }) ? d.slice() : undefined;
      if (isNum(f)) return typeof d === 'number' && isFinite(d) ? String(d) : undefined;
      return typeof d === 'string' ? d : undefined;
    }
    var st = elicitSt[rid];
    if (!st) {
      st = elicitSt[rid] = { vals: {}, busy: false, err: '' };
      fields.forEach(function (f) { var d = defaultOf(f); if (d !== undefined) st.vals[f.key] = d; });
    }
    function blank(v) { return v == null || String(v).trim() === ''; }
    function filled(f) {
      var v = st.vals[f.key];
      if (f.type === 'boolean') return typeof v === 'boolean';
      if (f.type === 'multi') return Array.isArray(v) && v.length > 0;
      if (isNum(f)) return !blank(v) && isFinite(Number(v)) && (f.type !== 'integer' || Number.isInteger(Number(v)));
      return !blank(v);
    }
    function missing() { return fields.filter(function (f) { return f.required ? !filled(f) : (isNum(f) && !blank(st.vals[f.key]) && !filled(f)); }).length; }
    function content() {
      var out = {};
      fields.forEach(function (f) { if (filled(f)) out[f.key] = isNum(f) ? Number(st.vals[f.key]) : st.vals[f.key]; });
      return out;
    }
    function send(action) {
      var body = { action: action };
      if (action === 'accept' && !isUrl) body.content = content();
      var sent = false;
      st.busy = true; st.err = ''; redraw();
      api('POST', '/api/requests/' + encodeURIComponent(rid) + '/answer', body).then(function () {
          sent = true;
          var res = elicitRes(action, info);
          markStamp(rid, 'elicitation', action, { title: res[0], lines: res.slice(1).filter(Boolean) });  // 성공한 뒤에만(Post)
          if (done) done(action);
        },
        function (e) { st.err = (e.status === 404 || e.status === 409 || e.status === 410) ? '이미 처리된 질문이에요.' : '전달하지 못했어요: ' + e.message; }).then(function () { st.busy = false; redraw(); if (isPostTheme()) focusAfterAnswer(rid, sent, action); });
    }
    // Post: 누른 단추는 보내는 동안 비활성이 되고, 답이 가면 카드가 도장으로 바뀌다 사라져 포커스가 body 로 떨어진다. 포커스가 비었을 때만 이어 갈 자리로 옮긴다
    // (다른 곳에 두었으면 건드리지 않는다). 답이 갔으면 다음 요청 카드 → 결과 칸 → 대화 입력칸, 못 갔으면 누른 단추 자리.
    function focusAfterAnswer(rid, sent, action) {
      var a = document.activeElement;
      if (a && a !== document.body) return;
      var t = null;
      if (sent) {
        var next = [].filter.call(document.querySelectorAll('#main [data-ask]'), function (n) { return n.getAttribute('data-ask') !== rid && !n.hasAttribute('data-stamped'); })[0];
        t = next && next.querySelector('button:not([disabled]), a[href], input:not([disabled]), textarea:not([disabled])');
        if (!t) { t = document.querySelector('#main .result[role="status"]'); if (t) t.setAttribute('tabindex', '-1'); }
        if (!t) t = document.getElementById('follow');
      } else {
        t = document.querySelector('#main [data-ask="' + rid.replace(/["\\]/g, '') + '"] [data-elicit-' + (action === 'accept' ? 'send' : action) + ']');
      }
      if (t && !t.disabled) t.focus({ preventScroll: true });
    }
    var ebText = h('span', { class: 'eb', text: '연결 도구(' + (info.server || '?') + ')가 묻는 것' });
    var top = h('div', { class: 'q', role: 'group', 'data-elicit': rid, 'aria-labelledby': 'el-' + rid },
      isPostTheme() && !plain && window.BHPostScene ? h('div', { class: 'po-ask-h' }, window.BHPostScene.avatar(r.sessionId || r.session_id || '', 'turn'), ebText) : ebText,
      h('b', { id: 'el-' + rid, text: info.message || '값을 알려 달라고 해요' }));
    var href = isUrl ? safeHttpUrl(info.url) : '';
    var cantOpen = isUrl && !href && isPostTheme();  // Post: 열 수 없는 주소(javascript: 등)는 마칠 수가 없으니 [다 했어] 로 완료했다고 답하게 두지 않는다
    if (isUrl) {
      // 주소는 글자로 보이고, 누를 곳은 [주소 열기] 단추로 따로 둔다(회색 글자 링크는 누를 수 있는지 안 보여서, 558 지적)
      top.appendChild(h('span', { class: 'sub mono', 'data-elicit-url': '1', text: href || String(info.url || '') }));
      top.appendChild(href ? h('div', { class: 'acts' }, Button({ href: href, variant: 'secondary', legacy: 'pill line', attrs: { target: '_blank', rel: 'noopener noreferrer', 'data-elicit-open': '1' }, text: '주소 열기' }))
        : h('span', { class: 'note-attn', role: 'alert', text: cantOpen ? '열 수 없는 주소예요. 마칠 수 없으니 거절하거나 닫아 주세요.' : '열 수 없는 주소예요' }));
      if (href) top.appendChild(h('span', { class: 'sub', text: '주소를 열어 마친 다음 [다 했어요]를 눌러 주세요.' }));
    }
    var cards = fields.map(function (f, i) {
      var id = 'ef-' + rid + '-' + i, v = st.vals[f.key];
      var box = h('div', { class: 'q', role: 'group', 'data-elicit-field': f.key, 'aria-labelledby': id },
        h('span', { class: 'eb', text: (f.required ? '필수' : '선택') + (f.type === 'multi' ? ' · 여러 개 선택' : '') }),
        h('b', { id: id, text: f.title || f.key }));
      if (f.description) box.appendChild(h('span', { class: 'sub', text: f.description }));
      if (f.type === 'enum' || f.type === 'multi' || f.type === 'boolean') {
        var opts = f.type === 'boolean' ? [{ value: true, label: '예' }, { value: false, label: '아니오' }] : (f.options || []);
        box.appendChild(h('div', { class: 'qo' }, opts.map(function (o) {
          var on = f.type === 'multi' ? (v || []).indexOf(o.value) >= 0 : v === o.value;
          return Option({ legacy: 'qopt', selected: on, disabled: st.busy, onClick: function () {
            if (f.type === 'multi') { var p = v || []; st.vals[f.key] = on ? p.filter(function (x) { return x !== o.value; }) : p.concat(o.value); }
            else st.vals[f.key] = on ? undefined : o.value;
            redraw();
          }, children: h('span', { class: 't', text: o.label }) });
        })));
      } else {
        var hint = isNum(f) ? '숫자로 적어 주세요' + (f.minimum != null || f.maximum != null ? ' (' + (f.minimum != null ? f.minimum : '') + '~' + (f.maximum != null ? f.maximum : '') + ')' : '') : (FORMAT_HINT[f.format] || '');
        box.appendChild(h('input', { class: 'input q-other', type: isNum(f) ? 'number' : 'text', step: f.type === 'integer' ? '1' : isNum(f) ? 'any' : null,
          min: isNum(f) && f.minimum != null ? String(f.minimum) : null, max: isNum(f) && f.maximum != null ? String(f.maximum) : null,
          maxlength: f.type === 'string' && f.maxLength != null ? String(f.maxLength) : null, 'aria-labelledby': id, value: v == null ? '' : String(v),
          placeholder: hint, autocomplete: 'off', disabled: st.busy, onInput: function (e) { st.vals[f.key] = e.target.value; syncFoot(); } }));
      }
      return box;
    });
    var sendBtn = Button({ variant: 'primary', legacy: 'pill dark', attrs: { 'data-elicit-send': '1' }, text: isUrl ? '다 했다고 알리기' : '보내기', onClick: function () { send('accept'); } });
    var leftNote = h('span', { class: 'quiet' });
    function syncFoot() {
      var n = isUrl ? 0 : missing();
      sendBtn.disabled = st.busy || n > 0 || cantOpen;
      leftNote.textContent = n ? '아직 채우지 못한 항목이 ' + n + '개 있어요.' : ''; leftNote.hidden = !n;
    }
    syncFoot();
    var foot = UI.Row({ legacy: 'acts', attrs: { 'data-q-foot': rid }, children: [leftNote, st.err ? h('span', { class: 'note-attn', role: 'alert', text: st.err }) : null,
      ButtonGroup({ legacy: 'acts ui-row-end', children: [
        Button({ variant: 'secondary', legacy: 'pill line', attrs: { 'data-elicit-cancel': '1' }, disabled: st.busy, text: '닫기', onClick: function () { send('cancel'); } }),
        Button({ variant: 'secondary', legacy: 'pill line', attrs: { 'data-elicit-decline': '1' }, disabled: st.busy, text: '거절하기', onClick: function () { send('decline'); } }),
        sendBtn] })] });
    return h('div', { class: 'qgroup', 'data-ask': rid }, top, cards, foot);
  }

  /* ---------- 승인·질문 (/r/:rid) ---------- */
  var Input = UI.Input, Textarea = UI.Textarea, Select = UI.Select, EmptyState = UI.EmptyState, Loading = UI.Loading, ErrorState = UI.ErrorState;
  function withKids(el) { UI.add(el, Array.prototype.slice.call(arguments, 1)); return el; }  // Button 처럼 글자 외 자식이 더 필요한 컴포넌트에 자식을 붙인다
  function withOn(el, ev, fn) { el.addEventListener(ev, fn); return el; }
  function requestView(root) {
    var rid = route.id, req = requests.get(rid) || null, errored = null, outcome = null, busy = false;
    var why = '', answers = null, picked = null, otherTexts = null, sendErr = '', hadSession = false;
    var resultFocusUntil = 0;  // Post: MCP 질문에 답한 직후 결과 칸에 포커스를 두는 시한(ms)
    var planOpen = false, planRevise = false;  // 계획 카드: 긴 계획 펼침 · "고쳐 달라고 하기" 입력칸 열림(#861)

    function fetchReq() {
      api('GET', '/api/requests/' + encodeURIComponent(rid)).then(function (r) {
        r = r && r.request ? r.request : r; if (!r.id) r.id = rid;
        requests.set(rid, Object.assign({}, requests.get(rid) || {}, r)); req = requests.get(rid); errored = null; draw();
      }, function (e) { errored = e; draw(); });
    }
    function isPending() { return req && (!req.status || req.status === 'pending' || req.status === 'waiting') && !outcome; }
    function sessionOf() { return req && (sessions.get(req.sessionId || req.session_id) || {}); }

    var post = false;  // Post 일 때만 요청 화면을 시안 틀(뒤로 · 눈썹 · 제목 · 손 든 세션 사람 · 요청 카드 · 오른쪽 최근 대화)로 짠다. 그릴 때마다 정한다
    function draw() {
      if (deferWhileComposing(root, draw)) return;
      keepFocus(root, drawNow);
    }
    function drawNow() {
      clear(root);
      post = isPostTheme() && !!window.BHPostSession;
      if (!req) {
        if (errored && errored.status === 404) return root.appendChild(stateBox('warn', '요청을 찾을 수 없어요', '이미 지나간 요청이거나 콘솔이 다시 시작되어 기록이 없어요.', linkButton('/', { variant: 'primary', legacy: 'btn', text: '처음 화면으로' })));
        if (errored) return root.appendChild(stateBox('warn', '요청을 불러오지 못했어요', errored.message, Button({ variant: 'primary', legacy: 'btn', text: '다시 시도하기', onClick: function () { errored = null; draw(); fetchReq(); } })));
        return root.appendChild(loadingBox('요청을 불러오는 중이에요.'));
      }
      var isE = kindOf(req) === 'elicitation', isQ = kindOf(req) === 'question';
      hadSession = !!(sessionOf() || {}).id;
      var plan = !isQ && !isE && isPlan(req);  // 계획 글이 없어도 계획 카드로 그리고, 없다는 사실을 카드에 적는다(통과로 뭉개지 않는다)
      setTitle(isQ || isE ? '질문' : plan ? '계획 확인' : '승인');
      (isE ? drawElicitation : isQ ? drawQuestion : plan ? drawPlan : drawPermission)();
      fetchDetail();
    }

    function sid() { return req.sessionId || req.session_id; }
    /* 시안 G-07·17: 그 세션의 최근 대화(내 말 · AI 말)와 카드 아래 "AI에게 말하기" 입력창. 세션 화면의 대화 모양과 이어 요청을 그대로 따른다.
       대화는 세션 상세에만 있어 한 번 따로 읽는다. 못 읽으면 대화 없이 카드만 보인다. */
    var detail = null, detailTried = false, sayVal = '', sayNote = '', sayBusy = false, CHAT_SHOWN = 3;
    var kept = takeCarry('request', rid);  // 테마를 바꿔 다시 만드는 중이면 쓰던 입력 상태(고른 답 · 이유 · 말하기 글)를 받는다
    if (kept) { why = kept.why; picked = kept.picked; otherTexts = kept.otherTexts; planOpen = kept.planOpen; planRevise = kept.planRevise; sayVal = kept.sayVal; }
    function fetchDetail() {
      if (detailTried || !req || !sid()) return;
      detailTried = true;
      api('GET', '/api/sessions/' + encodeURIComponent(sid())).then(function (d) { detail = d && d.session ? d.session : d; if (detail) draw(); }, function () {});
    }
    function sessData() { return Object.assign({}, sessionOf() || {}, detail || {}); }
    function recentChat() {
      var items = (Array.isArray(sessData().chat) ? sessData().chat : []).filter(function (c) { return c && (c.role === 'me' || c.role === 'ai') && String(c.text || '').trim(); });
      return items.slice(-CHAT_SHOWN).map(function (c) {
        if (c.role === 'me') return h('div', { class: 'me', 'data-chat': 'me', text: MS(window.BHLogic.hideSkillLine(c.text)) });
        var text = MS(c.text), long = text.split('\n').length > 28 || text.length > 2200;
        var body = h('div', { class: 'report-body' + (long ? ' clip' : '') });
        body.appendChild(window.BHMarkdown.render(text));
        return h('div', { class: 'ai', 'data-chat': 'ai' }, h('span', { class: 'eb', text: 'AI' + (c.t ? ' · ' + clock(c.t) : '') }), body);
      });
    }
    function sayBox() {
      var s = sessData(), can = !!sid() && s.canSend !== false && s.status !== 'ended', box = h('div', { class: 'followbox', 'data-say': '1' });
      var note = h('p', { class: 'note-accent', role: 'status', text: sayNote, hidden: !sayNote });
      var input = withOn(Input({ legacy: 'comp-in', value: sayVal, placeholder: 'AI에게 말하기. 예: 잠깐, 이 파일은 지우지 말고 이름만 바꿔 줘  (/ 로 스킬, @ 로 파일)', disabled: !can, attrs: { id: 'say', autocomplete: 'off', 'data-ui': 'field-inner' },
        onInput: function (e) { sayVal = e.target.value; sayNote = ''; note.textContent = ''; note.hidden = true; } }), 'keydown',
        function (e) { if (e.key === 'Enter' && !e.isComposing && e.keyCode !== 229 && !(assist && assist.isOpen())) { e.preventDefault(); send(); } });
      var assist = withAssist(input, function () { return s.cwd || req.cwd; });
      var btn = Button({ variant: 'primary', size: 'sm', legacy: 'pill dark', disabled: !can || sayBusy, text: '보내기', onClick: send });
      function send() {
        var text = sayVal.trim(); if (!text || !can || sayBusy) return;
        sayBusy = true; btn.disabled = true;
        api('POST', '/api/sessions/' + encodeURIComponent(sid()) + '/messages', { text: text }).then(function () {
          sayVal = ''; input.value = ''; sayNote = s.status === 'running' ? '지금 단계가 끝나면 이어서 할게요.' : '이 작업에 전달했어요.';
        }, function (e) { sayNote = '보내지 못했어요: ' + e.message; }).then(function () { sayBusy = false; btn.disabled = false; note.textContent = sayNote; note.hidden = !sayNote; });
      }
      box.appendChild(h('label', { for: 'say', class: 'sr-only', text: 'AI에게 말하기' }));
      box.appendChild(h('div', { class: 'comp', 'data-ui': 'field-box' }, assist.wrap, btn));
      box.appendChild(note);
      if (!can) box.appendChild(h('p', { class: 'note-muted', 'data-say-why': '1', text: s.cannotSendReason || (sid() ? '이 세션에는 지금 말을 보낼 수 없어요.' : '세션을 알 수 없어 말을 보낼 수 없어요.') }));
      return box;
    }
    function ebText(isQ) {
      var s = sessionOf() || {}, open = isPending();
      var plan = !isQ && isPlan(req);
      return (s.flowName ? s.flowName + ' · ' : '') + (open ? '답 기다림' + waitedText(req.createdAt || req.createdAtMs) : (isQ ? '처리된 질문' : plan ? '처리된 계획 확인' : '처리된 승인 요청'));
    }
    /* 위 제목 블록(갈래 · 지금 하는 일, 세션 이름, 한 줄 상태) + 순서 알약 + 숫자 띠. 세션 화면과 같은 모양이다. */
    /* Post: 콘솔에서 답하지 않고 닫힌 요청(터미널로 넘어감·터미널에서 처리됨·시간 지남·닫힘). 초록 ✓ "처리된 질문 / 이미 처리된 질문이야" 로 보이면
       내가 답한 것처럼 읽힌다 — 머리는 체크 없이 "여기서 답하지 않은 …", 둘째 줄은 결과 제목(터미널로 넘어감 등)으로 쓴다. */
    var MINE_CODES = ['allow', 'allow_session', 'always', 'deny', 'answered', 'accept', 'decline', 'cancel'];
    function notMine() { return !isPending() && !outcome && MINE_CODES.indexOf(typeof req.resolution === 'string' ? req.resolution : '') < 0; }
    function head(page, isQ, line) {
      var s = sessionOf() || {}, open = isPending(), away = post && notMine();
      var kind = open ? 'turn' : away ? 'idle' : 'done';
      if (away) line = resultOf().title;
      var awayEb = (s.flowName ? s.flowName + ' · ' : '') + (isQ ? '여기서 답하지 않은 질문' : !isQ && isPlan(req) ? '여기서 정하지 않은 계획' : '여기서 답하지 않은 승인 요청');
      page.appendChild(h('div', { class: 'ptitle' },
        post ? h('span', { class: 'eb po-eb ' + (open ? 'attn' : ''), 'data-eb': '1', 'data-state': kind, 'data-color-role': open && !isQ ? 'warn' : null }, window.BHPostScene.badge(kind, open && !isQ ? 'warn' : null), away ? awayEb : ebText(isQ))
          : h('span', { class: 'eb ' + (open ? 'attn' : ''), 'data-eb': '1', text: ebText(isQ) }),
        h('h1', { class: 'sess-title', title: s.title || '', text: s.title || baseName(s.cwd) || (isQ ? '질문' : '승인') }),
        h('p', { class: 'line', text: line })));
      if (post) return;  // 시안 r1·r2 에는 숫자 띠가 없다
      // 질문(G-07)·확인(G-17) 화면에는 순서 알약이 없다(시안)
      if (s.id) {
        var cells = window.BHLogic.sessionStrip(s);
        page.appendChild(h('div', { class: 'strip', role: 'list', 'aria-label': '진행 숫자' }, cells.map(function (c) {
          return h('div', { role: 'listitem', 'data-cell': c.id, title: c.title || null }, h('span', { class: 'eb', text: c.label }), h('span', { class: 'x ' + (c.tone || ''), text: c.value }));
        })));
      }
    }

    /* 결과 */
    var RES = {
      allow: ['허락했어요.', '세션이 작업을 이어 가요.'], allow_session: ['허락했어요.', '이 세션에서는 같은 작업을 다시 묻지 않아요.'],
      always: ['허락했어요.', '이 세션에서는 같은 작업을 다시 묻지 않아요.'],
      deny: ['하지 말라고 했어요.', '세션이 다른 방법을 찾아요.'], answered: ['세션에 답을 전달했어요.', ''],
      terminal: ['터미널에서 처리했어요', '터미널에서 이미 답해서 콘솔에서는 할 일이 없어요.'],
      handoff: ['터미널로 넘어갔어요', '기다리는 시간이 지나 터미널의 질문창이 대신 처리해요.'],
      expired: ['닫힌 요청', '시간이 지났거나 세션이 끝나 더 이상 답할 수 없어요.'], closed: ['닫힌 요청', '세션이 끝났거나 다른 곳에서 처리되어 더 이상 답할 수 없어요.']
    };
    var PLAN_RES = Object.assign({}, RES, { allow: ['이 계획대로 진행하기로 했어요.', '권한 모드가 기본으로 돌아가고, AI가 계획대로 일을 시작해요.'],
      deny: ['고쳐 달라고 전했어요.', 'AI가 적어 준 말을 보고 계획을 다시 세워요.'] });
    function resTable() { return isPlan(req) ? PLAN_RES : RES; }
    /* 방금 이 화면에서 처리했으면 제목 줄에 "이미 처리된 …" 대신 결과 제목(허락했어 등)을 쓴다(#1018). 다시 열어 본 처리된 요청은 예전 글 그대로. */
    function doneLine(old) { return outcome && outcome.title ? outcome.title : old; }
    function resultOf() {
      if (outcome) return outcome;
      /* 서버가 내려 주는 결과 코드(req.resolution)로만 가른다. 한글 outcome 글은 보지 않는다(#1018). 코드가 없거나 모르는 값이면 닫힌 요청. */
      var code = typeof req.resolution === 'string' ? req.resolution : '';
      if (kindOf(req) === 'elicitation' && ELICIT_RES[code]) { var er = elicitRes(code, req.elicitation); return { title: er[0], note: er[1], extra: '' }; }
      var r = (Object.prototype.hasOwnProperty.call(resTable(), code) ? resTable()[code] : resTable().closed).slice();
      var custom = req.resultText || '';
      if (custom) r[1] = custom;
      return { title: r[0], note: r[1], extra: req.reason ? '전달한 이유: ' + MS(req.reason) : '' };
    }
    function resultBlock() {
      var r = resultOf();
      return h('div', { class: 'result ai', role: 'status' }, h('span', { class: 'eb', text: '결과' }), h('p', { class: 'big', text: r.title }), r.note ? h('p', { class: 'sub', text: r.note }) : null, r.extra ? h('p', { class: 'sub', text: r.extra }) : null,
        (r.lines || []).map(function (l) { return h('p', { class: 'sub', text: l }); }), backToSession(sid()));
    }

    /* 요청 화면의 마무리. Sauce 는 대화 판(panel) 한 장에 카드와 "AI에게 말하기" 를 담는다.
       Post 는 시안 r1·r2 처럼 뒤로 · 눈썹 · 제목 · 자리 안내 한 줄 · 요청 카드(.focus-card) · 접는 칸 + 오른쪽 최근 대화 · 세션 · AI에게 말하기.
       kind: permission · plan · question · elicitation. folds: 카드 아래로 뺀 접는 칸(자세히 · 이유). */
    function finish(page, panel, msgs, kind, folds) {
      if (!post) { panel.appendChild(msgs); if (isPending()) panel.appendChild(sayBox()); page.appendChild(panel); root.appendChild(page); return; }
      var PL = window.BHPostLogic, PSS = window.BHPostSession, L = window.BHLogic, s = sessData(), k = PL.stationOf(s, L);
      var main = h('section', { class: 'po-rmain' });
      while (page.firstChild) main.appendChild(page.firstChild);  // head() 가 쌓아 둔 제목 블록
      if (isPending()) main.appendChild(PSS.clerk(kind, sid(), k, PL.teamFlowOf(s)));
      msgs.className = 'msgs focus-card po-focus';
      var info = stampInfo(rid);
      if (info) { PSS.stamp(msgs, info); stamps[rid].shown = true; }  // 요청 처리가 성공한 뒤에만 도장(markStamp)
      main.appendChild(msgs);
      (folds || []).forEach(function (f) { main.appendChild(f); });
      var cs = L.currentStep(s), mem = L.memoryOf(s), kv = h('dl', { class: 'tech' });
      [['브랜치', s.branch], ['단계', cs ? L.shortStepName(cs.name) : ''], ['컨텍스트', mem.kind === 'unknown' ? '확인 못 함' : mem.text]].forEach(function (r) {
        if (r[1]) kv.appendChild(h('div', null, h('dt', { text: r[0] }), h('dd', { text: String(r[1]) })));
      });
      var chat = recentChat();
      var side = h('aside', { class: 'light po-rside', 'aria-label': '이 요청의 세션' }, h('h2', { class: 'po-rh', text: '최근 대화' }), chat.length ? h('div', { class: 'msgs' }, chat) : EmptyState({ legacy: 'empty', text: '아직 대화가 없어요.' }), h('h3', { text: '세션' }), kv, isPending() ? sayBox() : null);
      page.className = 'page po-req';
      page.appendChild(link('/', { class: 'po-back' }, icon('back', 14), '오늘로'));
      page.appendChild(h('div', { class: 'po-rgrid' }, main, side));
      root.appendChild(page);
    }

    /* 승인: 시안의 "확인 필요" 카드. 한 줄 요약은 바로 보이고, 명령 원문·입력 전체는 "자세히" 에 있다.
       쉬운 설명이 없는 명령, 샌드박스를 끄거나 백그라운드로 도는 명령, 파일을 쓰고 고치는 일은 접지 않고 열어 둔다(무엇을 허락하는지 가려지면 안 된다). */
    var TOOL_FIELDS = { Bash: ['명령', 'command'], Write: ['파일', 'file_path'], Edit: ['파일', 'file_path'], MultiEdit: ['파일', 'file_path'], Read: ['파일', 'file_path'], NotebookEdit: ['노트북', 'notebook_path'], WebFetch: ['주소', 'url'], Glob: ['패턴', 'pattern'], Grep: ['검색어', 'pattern'], WebSearch: ['검색어', 'query'] };
    function drawPermission() {
      var page = h('div', { class: 'page sess req' }), folds = [];
      var tool = req.toolName || req.tool_name || '도구', input = req.toolInput || req.tool_input || req.input || {};
      head(page, false, isPending() ? 'AI가 이 일을 해도 되는지 물어요' : doneLine('이미 처리된 요청이에요'));
      var panel = h('section', { class: 'light talk' }), msgs = h('div', { class: 'msgs' });
      /* 시안 17: 되돌릴 수 없는 일(서버가 req.risk = 'irreversible' 과 쉬운 말 사유 riskNote 를 준다)은 같은 카드에 꼬리표와 한 줄 설명을 더한다. */
      var irrev = req.risk === 'irreversible';
      var f = TOOL_FIELDS[tool], risk = irrev ? '하네스는 되돌릴 수 없는 일은 항상 사람에게 물어요.' : (req.risk || req.riskNote || req.warning);
      /* 시안 17: 단추는 행동을 그대로 말한다. 되돌릴 수 없는 일만 지우기 · 올리기를 가려내고, 나머지는 이번만 허락 / 하지 않기. */
      var cmdText = String(input && (input.command || input.file_path) || ''), noteText = String(req.riskNote || req.title || '');
      var verbs = ['이번만 허락하기', '하지 않기'];
      if (irrev) {
        if (/(^|[\s;&|])(rm|rmdir|del|erase|unlink)\s|Remove-Item|지우|삭제/i.test(cmdText + ' ' + noteText)) verbs = ['이번만 지우기', '지우지 않기'];
        else if (/git\s+push|gh\s+pr\s+(create|merge)|올리|푸시/i.test(cmdText + ' ' + noteText)) verbs = ['이번만 올리기', '올리지 않기'];
      }
      var mcpInfo = req.mcp || null;
      msgs.appendChild(h('div', { class: 'ai' }, h('span', { class: 'eb', text: 'AI' }), req.description || (mcpInfo ? mcpAsk(mcpInfo) : irrev ? tool + ' 도구를 쓰려는데 되돌릴 수 없는 일이라 확인이 필요해요.' : tool + ' 도구를 쓰려는데 확인이 필요해요.')));

      var card = h('div', { class: 'bad' + (irrev ? ' irrev' : ''), 'data-risk': irrev ? 'irreversible' : null });
      card.appendChild(h('span', { class: 'tagx', text: irrev ? '확인 필요 · 되돌릴 수 없음' : '확인 필요' }));
      card.appendChild(UI.Title({ legacy: 'bt', text: mcpInfo && !(irrev && req.riskNote) ? mcpAsk(mcpInfo) : req.title || (irrev && req.riskNote ? NOTICK(req.riskNote) : 'Claude Code가 ' + tool + ' 도구를 쓰려고 해요. 허락할까요?') }));  // MCP 는 서버 제목보다 쉬운 문장(#864)
      // 시안 17: 하네스 안내 줄은 강조 없이 연한 보통 글. 그 밖의 경고(req.risk 글)는 예전처럼 강조한다.
      if (risk) card.appendChild(h('span', { class: irrev ? 'muted-line' : 'warn-line', text: NOTICK(typeof risk === 'string' ? risk : (risk.text || risk.message || '')) }));
      /* 설명 줄은 하네스가 쉬운 말로 적은 이유(req.note, 판정기 사유)다. AI 가 적은 영어 description 은 아래 "자세히" 의 설명 칸으로 옮겼다(#1018). */
      var whyAsk = !irrev && typeof req.note === 'string' ? NOTICK(req.note).trim() : '';
      if (whyAsk) card.appendChild(h('span', { class: 'muted-line', 'data-note': '1', text: '묻는 이유: ' + MS(whyAsk) }));
      if (f && input && input[f[1]] != null && tool !== 'Bash') card.appendChild(h('span', { class: 'sm' }, f[0] + ': ', h('b', { text: MS(str(input[f[1]])) })));
      if (input && input.dangerouslyDisableSandbox) card.appendChild(h('span', { class: 'warn-line', text: '샌드박스를 끄고 실행해요(dangerouslyDisableSandbox)' }));
      if (input && input.run_in_background) card.appendChild(h('span', { class: 'sm', text: '백그라운드로 실행해요(run_in_background)' }));

      var rows = h('dl', { class: 'rows' });
      function row(k, v, mono, scroll) { if (v == null || v === '') return; rows.appendChild(h('dt', { text: k })); rows.appendChild(h('dd', { class: (mono ? 'mono' : '') + (scroll ? ' scroll' : ''), tabindex: scroll ? '0' : null, text: MS(v) })); }
      if (mcpInfo) { row('연결 서버', mcpInfo.server, true); row('도구 이름(원문)', tool, true); } else row('도구', tool, true);
      if (mcpInfo && input && typeof input === 'object' && Object.keys(input).length) row('AI가 넘기는 값', JSON.stringify(input, null, 2), true, true);
      if (f && input && input[f[1]] != null) row(f[0], str(input[f[1]]), true, tool === 'Bash');  // 여러 줄 명령(heredoc)의 줄바꿈을 그대로 보인다
      if (input && input.description) row('설명', str(input.description));
      if (input && typeof input.content === 'string') row('쓸 내용', input.content, true, true);
      if (input && typeof input.old_string === 'string') row('원래 글', input.old_string, true, true);
      if (input && typeof input.new_string === 'string') row('바꾼 글', input.new_string, true, true);
      var s = sessionOf() || {};
      row('작업 폴더', req.cwd || s.cwd, true);
      var friendly = tool === 'Bash' && input && input.description && !input.dangerouslyDisableSandbox && !input.run_in_background && (whyAsk || irrev);  // 쉬운 말 이유가 없으면 AI 설명이 유일한 안내라 펼쳐 둔다
      if (mcpInfo) friendly = !irrev;  // MCP 도구는 문장으로 묻고 원문 이름·넘기는 값은 접어 둔다(#864). 되돌릴 수 없는 요청(SAP 쓰기 등)은 펼쳐서 넘기는 값을 보고 정하게 한다
      var det = h('details', { class: 'more', open: !friendly }, h('summary', { text: tool === 'Bash' ? '자세히 (명령 원문)' : mcpInfo ? '자세히 (도구 이름·넘기는 값)' : '자세히 (바뀌는 내용)' }), rows);
      var kv = h('dl', { class: 'kv' });
      [['세션', s.title || sid()], ['브랜치', s.branch], ['도구 이름', tool], ['요청 번호', rid]].forEach(function (r) { if (r[1]) { kv.appendChild(h('dt', { text: r[0] })); kv.appendChild(h('dd', { class: 'mono', text: String(r[1]) })); } });
      /* 도구 이름·요청 번호·입력 전체는 팀원이 몰라도 되는 기술 정보라 한 겹 더 접어 둔다(#794). 무엇을 허락하는지는 위 "자세히" 의 명령·파일 줄에 그대로 있다. */
      var tech = h('details', { class: 'more', 'data-tech-fold': '1' }, h('summary', { text: '기술 정보' }), kv);
      tech.appendChild(h('h2', { class: 'label', text: '도구에 넘기는 입력 전체' }));
      tech.appendChild(h('pre', { class: 'box scroll', tabindex: '0', 'aria-label': '도구 입력 전체', text: MS(JSON.stringify(input, null, 2)) }));
      det.appendChild(tech);
      if (post) folds.push(det); else card.appendChild(det);  // Post: 자세히 · 이유는 카드 아래 접는 칸

      if (isPending()) {
        var canSess = !(irrev || req.canAllowSession === false || req.hasSuggestions === false || (Array.isArray(req.permissionSuggestions) && !req.permissionSuggestions.length) || (Array.isArray(req.permission_suggestions) && !req.permission_suggestions.length));
        var sugg = Array.isArray(req.suggestionText) ? req.suggestionText : [];
        if (canSess) card.appendChild(h('div', { class: 'sugg', role: 'group', 'aria-label': '다시 묻지 않기로 추가되는 규칙' },
          h('p', { class: 'sugg-h', text: '"허용하고 이 세션에서 다시 묻지 않기"를 누르면 다음 규칙이 이 세션이 끝날 때까지만 적용돼요(설정 파일에는 안 남아요)' }),
          sugg.length ? h('ul', { class: 'sugg-l' }, sugg.map(function (x) { return h('li', { class: 'mono', text: MS(x) }); }))
            : ErrorState({ legacy: 'sub', text: '규칙 내용을 읽지 못했어요. 위 입력 전체를 확인해 주세요.' })));
        // 추가될 규칙 원문은 기술 정보로 접어 둔다(#1042). 쉬운 말 목록은 위에 그대로 있다.
        if (canSess && req.suggestions) {
          tech.appendChild(h('h2', { class: 'label', text: '추가될 규칙 원문' }));
          tech.appendChild(h('pre', { class: 'box scroll', tabindex: '0', 'data-sugg-raw': '1', 'aria-label': '추가될 규칙 원문', text: MS(JSON.stringify(req.suggestions, null, 2)) }));
        }
        // 시안엔 이유 입력칸이 없어 접어 둔다(기능은 남김). 적은 이유가 있으면 펼친 채로 둔다.
        var whyFold = h('details', { class: 'more', 'data-why-fold': '1', open: !!why },
          h('summary', { text: '이유 적기(선택)' }),
          h('label', { for: 'why', class: 'field-label', text: verbs[1] + ' 를 누를 때 AI에게 전달할 이유' }),
          Input({ legacy: 'input', value: why, placeholder: '예: 리뷰가 끝난 뒤에 해 줘', attrs: { id: 'why', autocomplete: 'off' }, onInput: function (e) { why = e.target.value; } }));
        if (post) folds.push(whyFold); else card.appendChild(whyFold);
        if (sendErr) card.appendChild(h('p', { class: 'note-attn', role: 'alert', text: sendErr }));
        // 덜 중요한 것 → 주요 동작(맨 오른쪽). 되돌릴 수 없는 일이면 주요 동작이 danger
        card.appendChild(ButtonGroup({ legacy: 'acts', children: [
          canSess ? Button({ variant: 'secondary', legacy: 'pill line', text: '허용하고 이 세션에서 다시 묻지 않기', disabled: busy, onClick: function () { decide('allow_session'); } }) : null,
          Button({ variant: 'secondary', legacy: 'pill line', text: verbs[1], disabled: busy, attrs: { 'data-decide': 'deny' }, onClick: function () { decide('deny'); } }),
          Button({ variant: irrev ? 'danger' : 'success', legacy: 'pill dark', text: verbs[0], disabled: busy, attrs: { 'data-decide': 'allow', 'data-color-role': verbs[0] === '이번만 지우기' ? 'err' : 'ok' }, onClick: function () { decide('allow'); } })] }));
        msgs.appendChild(card);
      } else { msgs.appendChild(card); msgs.appendChild(resultBlock()); }
      finish(page, panel, msgs, 'permission', folds);
    }
    /* 계획 확인(#861): 계획 본문은 AI 말과 같은 마크다운으로 보인다. 긴 계획은 접어 두고, 명령·도구 입력은 "자세히" 에만 둔다.
       [이 계획대로 진행] = 허락(권한 모드는 AI 쪽에서 기본으로 돌아온다) / [고쳐 달라고 하기] = 사유를 적어 거절(사유가 AI 에게 간다). */
    function drawPlan() {
      var page = h('div', { class: 'page sess req' }), folds = [], input = req.toolInput || req.tool_input || req.input || {}, open = isPending();
      head(page, false, open ? 'AI가 계획을 세웠어요 · 읽고 진행할지 정해 주세요' : doneLine('이미 처리된 계획이에요'));
      var panel = h('section', { class: 'light talk' }), msgs = h('div', { class: 'msgs' });
      // Windows 에서 계획 파일 맨 앞에 BOM 이 붙어 오면 첫 제목 줄이 제목으로 안 그려진다(실측)
      var has = typeof input.plan === 'string' && input.plan.replace(/^\uFEFF/, '').trim() !== '';  // claude 가 계획 파일을 안 쓰면 input 이 {} 로 온다(실측)
      var text = has ? MS(String(input.plan).replace(/^\uFEFF/, '')) : '', long = text.split('\n').length > 28 || text.length > 2200;
      var card = h('div', { class: 'bad plan', 'data-plan': '1' }, h('span', { class: 'eb', text: '계획' + (open ? waitedText(req.createdAt || req.createdAtMs) : '') }));
      if (has) {
        var body = h('div', { class: 'report-body' + (long && !planOpen ? ' clip' : ''), 'data-plan-body': '1', tabindex: long ? '0' : null });
        body.appendChild(window.BHMarkdown.render(text));
        card.appendChild(body);
      } else {
        card.appendChild(EmptyState({ legacy: 'warn-line', attrs: { 'data-plan-empty': '1' }, text: '계획 본문이 없어요. AI가 계획 글을 보내지 않았어요' + (input.planFilePath ? '(계획 파일 위치만 왔어요: ' + MS(String(input.planFilePath)) + ')' : '') + '. 진행하기 전에 [고쳐 달라고 하기] 로 계획을 적어 달라고 할 수 있어요.' }));
      }
      if (has && long) card.appendChild(Button({ variant: 'secondary', size: 'sm', legacy: 'disclose', icon: 'chev', text: planOpen ? '접기' : '계획 펼치기', attrs: { 'aria-expanded': String(planOpen) }, onClick: function () { planOpen = !planOpen; draw(); } }));
      var rows = h('dl', { class: 'rows' }), s = sessionOf() || {};
      [['도구', req.toolName || req.tool_name, true], ['계획 파일', input.planFilePath, true], ['작업 폴더', req.cwd || s.cwd, true]].forEach(function (r) {
        if (r[1] == null || r[1] === '') return;
        rows.appendChild(h('dt', { text: r[0] })); rows.appendChild(h('dd', { class: 'mono', text: MS(String(r[1])) }));
      });
      var det = h('details', { class: 'more', 'data-tech-fold': '1' }, h('summary', { text: '자세히 (도구 입력 전체)' }), rows,
        h('pre', { class: 'box scroll', tabindex: '0', 'aria-label': '도구 입력 전체', text: MS(JSON.stringify(input, null, 2)) }));
      if (post) folds.push(det); else card.appendChild(det);
      if (open) {
        if (planRevise) {
          var send = Button({ variant: 'primary', legacy: 'pill dark', attrs: { 'data-decide': 'deny' }, disabled: busy || !why.trim(), text: '고쳐 달라고 보내기', onClick: function () { decide('deny'); } });
          card.appendChild(h('div', { class: 'plan-why', 'data-plan-why': '1' },
            h('label', { for: 'plan-why', class: 'field-label', text: '어떻게 고치면 좋을지 적어 주세요' }),
            Input({ legacy: 'input', value: why, placeholder: '예: 테스트 코드는 빼고, 문서만 먼저 고쳐 줘', attrs: { id: 'plan-why', autocomplete: 'off' }, disabled: busy,
              onInput: function (e) { why = e.target.value; send.disabled = busy || !why.trim(); } })));
          if (sendErr) card.appendChild(h('p', { class: 'note-attn', role: 'alert', text: sendErr }));
          card.appendChild(ButtonGroup({ legacy: 'acts', children: [
            Button({ variant: 'secondary', legacy: 'pill line', disabled: busy, text: '취소하기', onClick: function () { planRevise = false; draw(); } }), send] }));
        } else {
          if (sendErr) card.appendChild(h('p', { class: 'note-attn', role: 'alert', text: sendErr }));
          card.appendChild(ButtonGroup({ legacy: 'acts', children: [
            Button({ variant: 'secondary', legacy: 'pill line', attrs: { 'data-plan-revise': '1' }, disabled: busy, text: '고쳐 달라고 하기', onClick: function () { planRevise = true; draw(); var i = root.querySelector('#plan-why'); if (i) i.focus(); } }),
            Button({ variant: 'success', legacy: 'pill dark', attrs: { 'data-decide': 'allow', 'data-color-role': 'ok' }, disabled: busy, text: '이 계획대로 진행하기', onClick: function () { decide('allow'); } })] }));
        }
        msgs.appendChild(card);
      } else { msgs.appendChild(card); msgs.appendChild(resultBlock()); }
      finish(page, panel, msgs, 'plan', folds);
    }
    function decide(d) {
      busy = true; sendErr = ''; var reason = why.trim(); draw();
      var body = { decision: d }; if (d === 'deny' && reason) body.reason = reason;
      api('POST', '/api/requests/' + encodeURIComponent(rid) + '/answer', body).then(function () {
        var r = resTable()[d].slice(); if (d === 'deny' && reason) r[1] = '전달한 이유: ' + reason;
        outcome = { title: r[0], note: r[1] };
        markStamp(rid, isPlan(req) ? 'plan' : 'permission', d);  // 성공한 뒤에만(Post)
      }, function (e) { afterFail(e); }).then(function () { busy = false; draw(); });
    }
    function afterFail(e) {
      if (e.status === 404 || e.status === 409 || e.status === 410) { sendErr = ''; fetchReq(); req = Object.assign({}, req, { status: req.status === 'pending' ? 'closed' : req.status }); requests.set(rid, req); }
      else sendErr = '전달하지 못했어요: ' + e.message;
    }

    /* 질문: 보기 하나가 알약 버튼. 질문 글은 카드 안에 한 번만 나온다(위 제목은 세션 이름이라 겹치지 않는다, #635). */
    function qKey(q) { return q.question; }
    function initAnswers() {
      if (picked) return;
      picked = {}; otherTexts = {};
      questionsOf(req).forEach(function (q, i) { picked[i] = []; otherTexts[i] = ''; });
    }
    function answerOf(i, q) {
      var other = (otherTexts[i] || '').trim();
      if (q.multiSelect) {
        var parts = (picked[i] || []).slice(); if (other) parts.push(other);
        return parts.length ? parts.join(', ') : '';
      }
      return other || (picked[i] && picked[i][0]) || '';
    }
    function drawQuestion() {
      initAnswers();
      var qsList = questionsOf(req), page = h('div', { class: 'page sess req' });
      var multi = qsList.length > 1, open = isPending();
      head(page, true, open ? (multi ? 'AI가 ' + qsList.length + '가지를 물어봤어요 · 답하면 이어서 일해요' : 'AI가 물어본 게 있어요 · 답하면 이어서 일해요') : doneLine('이미 처리된 질문이에요'));
      var panel = h('section', { class: 'light talk' }), msgs = h('div', { class: 'msgs' });
      if (!post) recentChat().forEach(function (el) { msgs.appendChild(el); });  // 시안 G-07: 질문 카드 위에 그 세션의 최근 대화(Post 는 오른쪽 칸)
      qsList.forEach(function (q, i) {
        var opts = q.options || [], hasPrev = opts.some(function (o) { return o && o.preview; });
        var card = h('div', { class: 'q', role: 'group', 'aria-labelledby': 'qh-' + i });
        card.appendChild(h('span', { class: 'eb', text: (multi ? '질문 ' + (i + 1) + ' / ' + qsList.length : '질문') + (q.header ? ' · ' + q.header : '') + (q.multiSelect ? ' · 여러 개 선택' : '') }));
        card.appendChild(UI.Title({ attrs: { id: 'qh-' + i }, text: q.question || '질문이 있어요' }));
        var list = h('div', { class: 'qo' + (hasPrev ? ' col' : '') });
        opts.forEach(function (o) {
          var label = typeof o === 'string' ? o : o.label, on = picked[i].indexOf(label) >= 0;
          list.appendChild(Option({ legacy: 'qopt', selected: on, disabled: !open || busy, onClick: function () {
            if (q.multiSelect) { picked[i] = on ? picked[i].filter(function (x) { return x !== label; }) : picked[i].concat(label); }
            else { picked[i] = on ? [] : [label]; otherTexts[i] = ''; }
            draw();
          }, children: [h('span', { class: 't', text: label }), o && o.description ? h('small', { text: o.description }) : null] }));
        });
        if (hasPrev) {
          var sel = opts.filter(function (o) { return o && o.label === picked[i][picked[i].length - 1]; })[0];
          card.appendChild(h('div', { class: 'q-body' }, list, h('pre', { class: 'box lg q-preview' + (sel && sel.preview ? '' : ' empty'), 'aria-label': '선택한 항목 미리보기', text: sel && sel.preview ? sel.preview : '항목을 고르면 미리보기가 여기에 보여요.' })));
        } else card.appendChild(list);
        card.appendChild(h('label', { for: 'other-' + i, class: 'sr-only', text: '다른 답이 있으면 직접 적어 주세요' }));  // 시안엔 보이는 글 없이 입력칸만
        card.appendChild(Input({ legacy: 'input q-other', value: otherTexts[i], placeholder: '다른 답이 있으면 직접 적어 주세요. 예: 구매팀 김OO, 10/28 회의', attrs: { id: 'other-' + i, autocomplete: 'off' }, disabled: !open || busy,
          onInput: function (e) {
            otherTexts[i] = e.target.value;
            if (!q.multiSelect && e.target.value.trim() && picked[i].length) { picked[i] = []; card.querySelectorAll('.qopt').forEach(function (b) { b.setAttribute('aria-pressed', 'false'); }); }
            syncSend();
          } }));
        msgs.appendChild(card);
      });

      if (open) {
        var sendBtn = Button({ variant: 'primary', legacy: 'pill dark', attrs: { id: 'qsend' }, text: '답 보내기', disabled: busy, onClick: sendAnswers });
        msgs.appendChild(ButtonGroup({ legacy: 'acts end', children: [sendBtn] }));
        msgs.appendChild(h('p', { class: 'q-status', id: 'qstat', role: 'status' }));
        if (sendErr) msgs.appendChild(h('p', { class: 'note-attn', role: 'alert', text: sendErr }));
      } else msgs.appendChild(resultBlock());
      finish(page, panel, msgs, 'question');
      syncSend();
    }
    /* MCP 질문: 대화 위 질문 카드와 같은 폼. 칸 모양은 서버가 정리해 준 elicitation.fields 로만 그린다. */
    function drawElicitation() {
      var page = h('div', { class: 'page sess req' }), open = isPending();
      head(page, true, open ? '연결 도구가 값을 물어봤어요 · 답하면 이어서 일해요' : doneLine('이미 처리된 질문이에요'));
      var panel = h('section', { class: 'light talk' }), msgs = h('div', { class: 'msgs' });
      if (!post) recentChat().forEach(function (el) { msgs.appendChild(el); });
      if (open) {
        var card = elicitCard(rid, draw, function (action) { var r = elicitRes(action, req && req.elicitation); outcome = { title: r[0], note: r[1] }; resultFocusUntil = Date.now() + 1500; }, post);
        msgs.appendChild(card || ErrorState({ legacy: 'note-attn', text: '질문 내용을 읽지 못했어요. 닫고 다시 시도해 주세요.' }));
      } else msgs.appendChild(resultBlock());
      finish(page, panel, msgs, 'elicitation');
      // Post: 답이 간 뒤 서버 알림으로 한 번 더 다시 그려져도 포커스가 결과 칸에 남게(그 사이 사용자가 다른 곳에 두었으면 건드리지 않는다)
      if (post && resultFocusUntil > Date.now() && (!document.activeElement || document.activeElement === document.body)) {
        var rb = root.querySelector('.result[role="status"]');
        if (rb) { rb.setAttribute('tabindex', '-1'); rb.focus({ preventScroll: true }); }
      }
    }
    function allAnswered() { return questionsOf(req).every(function (q, i) { return !!answerOf(i, q); }); }
    function syncSend() {
      var b = root.querySelector('#qsend'), st = root.querySelector('#qstat'); if (!b) return;
      var left = questionsOf(req).filter(function (q, i) { return !answerOf(i, q); }).length;
      b.disabled = busy || left > 0;
      if (st) st.textContent = left ? '아직 답하지 않은 질문이 ' + left + '개 있어요.' : '';
    }
    function sendAnswers() {
      var qsList = questionsOf(req), ans = {}, lines = [];
      qsList.forEach(function (q, i) { ans[qKey(q)] = answerOf(i, q); lines.push(q.question + ' → ' + answerOf(i, q)); });
      busy = true; sendErr = ''; draw();
      api('POST', '/api/requests/' + encodeURIComponent(rid) + '/answer', { answers: ans }).then(function () {
        outcome = { title: '세션에 답을 전달했어요.', note: '', lines: lines };
        markStamp(rid, 'question', 'answer');  // 성공한 뒤에만(Post)
      }, afterFail).then(function () { busy = false; draw(); });
    }

    if (!req) fetchReq(); else { fetchReq(); }
    draw();
    return {
      title: function () { return ''; },
      keep: function () { return { why: why, picked: picked, otherTexts: otherTexts, planOpen: planOpen, planRevise: planRevise, sayVal: sayVal }; },
      onRequest: function (id) { if (id === rid) { req = requests.get(rid); draw(); } },
      /* 세션 정보가 뒤늦게 오면 제목 블록만 채우려고 다시 그린다. 이미 있을 때는 입력 중인 칸을 지우지 않게 그대로 둔다. */
      onSession: function () { if (req && !hadSession && (sessionOf() || {}).id) draw(); },
      onData: function () { if (req && !hadSession && (sessionOf() || {}).id) draw(); },
      onRemoved: function (id) { if (id === rid) { req = requests.get(rid) || req; draw(); } },
      tick: function () { var e = root.querySelector('[data-eb]'); if (e && isPending()) { var t = ebText(kindOf(req) !== 'permission'); if (e.lastChild && e.lastChild.nodeType === 3) e.lastChild.nodeValue = t; else e.textContent = t; } }
    };
  }

  /* ---------- 입력창 보조: 스킬 버튼, / 자동완성, @ 파일 멘션 ---------- */
  var ASSIST_MAX_ITEMS = 8;
  var ASSIST_FILE_DELAY = 150;
  var ASSIST_HINT_LENGTH = 60;
  var MENTION_QUOTE = '"';  /* 공백 든 경로는 @"경로" 로 감싼다(Claude Code 의 @ 멘션 형식) */
  var QUOTED_MENTION = /(^|\s)@"([^"]*)$/;
  var DEFAULT_PLUGIN = 'harness';
  var CARET_KEYS = ['ArrowLeft', 'ArrowRight', 'Home', 'End'];
  var skillInfo = null, skillWaiters = [], skillLoading = false;
  function withSkills(cb) {
    if (skillInfo) { cb(skillInfo); return; }
    skillWaiters.push(cb);
    if (skillLoading) return;
    skillLoading = true;
    // 스킬 이름·설명(/api/skills)과 순서·도구(/api/flows)를 함께 읽어 BHLogic.skillMenu 로 묶는다. 갈래 데이터를 못 읽어도 스킬 목록은 낸다.
    var flowsP = api('GET', '/api/flows').then(function (d) { return d; }, function (e) { console.warn('플로우 데이터를 불러오지 못했습니다', e); return null; });
    Promise.all([api('GET', '/api/skills'), flowsP]).then(function (r) {
      var d = r[0];
      skillInfo = { plugin: (d && d.plugin) || DEFAULT_PLUGIN, skills: window.BHLogic.skillMenu(listOf(d, 'skills'), r[1]) };
    }, function (e) { console.warn('스킬 목록을 불러오지 못했습니다', e); }).then(function () {
      skillLoading = false;
      var info = skillInfo || { plugin: DEFAULT_PLUGIN, skills: [] }; // 못 불러왔으면 비워 두고 다음에 다시 시도한다
      var w = skillWaiters; skillWaiters = [];
      w.forEach(function (f) { f(info); });
    });
  }
  function setFieldValue(field, value, caret) {
    field.value = value;
    field.focus();
    if (field.setSelectionRange) field.setSelectionRange(caret, caret);
    field.dispatchEvent(new Event('input', { bubbles: true }));
  }
  function skillCommand(info, name) { return '/' + info.plugin + ':' + name + ' '; }
  /* 입력칸을 감싸 / 와 @ 자동완성 목록을 붙인다. getRoot 는 @ 로 찾을 작업 폴더를 돌려준다. */
  function withAssist(field, getRoot, opts) {
    // opts.filePopup: 어느 테마에서든 @ 목록을 제목 있는 팝업으로 보이고 찾는 중·빈 폴더도 글로 알린다. opts.inline: 입력칸 아래 제자리를 차지해 아래 단추를 덮지 않는다(새 작업).
    var box = h('ul', { class: 'assist' + (opts && opts.inline ? ' assist-inline' : ''), role: 'listbox', hidden: true });
    var state = { items: [], index: 0, token: null, seq: 0, msg: '' }, timer = null;
    function isOpen() { return !box.hidden; }
    function close() { clearTimeout(timer); state.seq++; state.items = []; state.msg = ''; state.token = null; box.hidden = true; }
    // Post: 파일 목록은 제목 있는 팝업이고, 빈 폴더·읽는 중·못 읽음도 글로 알린다(Sauce 는 예전 그대로 비면 닫힘)
    function filePopup() { return (isPostTheme() || !!(opts && opts.filePopup)) && state.token && state.token.kind === '@'; }
    function render() {
      clear(box);
      if (filePopup()) box.appendChild(h('li', { role: 'presentation', class: 'assist-title', text: '작업 폴더 파일 고르기' }));
      if (filePopup() && !state.items.length && state.msg) box.appendChild(h('li', { role: 'presentation', class: 'assist-empty', text: state.msg }));
      var lastGroup = '', selEl = null;
      state.items.forEach(function (it, i) {
        // 스킬 목록: 묶음이 바뀌는 자리에 묶음 이름(작업 순서 · 도구). 고르는 항목이 아니라 화살표는 건너뛴다
        if (it.group && it.group !== lastGroup) box.appendChild(h('li', { role: 'presentation', class: 'assist-title assist-group', text: it.group }));
        lastGroup = it.group || lastGroup;
        var li = h('li', { role: 'option', class: 'assist-item', 'aria-selected': String(i === state.index), onMousedown: function (e) { e.preventDefault(); pick(i); } },
          h('span', { class: 'nm', text: it.label }), it.hint ? h('span', { class: 'hint', text: it.hint }) : null);
        if (i === state.index) selEl = li;
        box.appendChild(li);
      });
      box.hidden = !state.items.length && !(filePopup() && state.msg);
      if (selEl && !box.hidden) {  // 다 보이게 길어진 목록에서 화살표로 고른 줄이 가려지지 않게(목록 안에서만 스크롤한다. 화면은 움직이지 않는다)
        var top = selEl.getBoundingClientRect().top - box.getBoundingClientRect().top - box.clientTop + box.scrollTop, bot = top + selEl.offsetHeight;
        if (top < box.scrollTop) box.scrollTop = top; else if (bot > box.scrollTop + box.clientHeight) box.scrollTop = bot - box.clientHeight;
      }
    }
    function show(items, msg) { state.items = items; state.msg = msg || ''; state.index = 0; render(); }
    function pick(i) {
      var it = state.items[i], t = state.token;
      if (!it || !t) return;
      var next = field.value.slice(0, t.start) + it.insert + field.value.slice(t.end);
      if (t.kind === '@' && it.path && opts && opts.onFile) opts.onFile(it.path, it.insert.trim());
      close();
      setFieldValue(field, next, t.start + it.insert.length);
    }
    function tokenAt() {
      var pos = field.selectionStart;
      if (pos == null) return null;
      var before = field.value.slice(0, pos);
      var quoted = QUOTED_MENTION.exec(before);  /* @" 로 시작하면 닫는 따옴표 전까지(공백 포함)가 검색어 */
      if (quoted) return { kind: '@', query: quoted[2], start: pos - quoted[2].length - 2, end: pos };
      var m = /(^|\s)([\/@])([^\s]*)$/.exec(before);
      return m ? { kind: m[2], query: m[3], start: pos - m[3].length - 1, end: pos } : null;
    }
    function fileInsert(path) {
      return /\s/.test(path) ? '@' + MENTION_QUOTE + path + MENTION_QUOTE + ' ' : '@' + path + ' ';
    }
    function skillItems(info, query) {
      /* 이름(start) 과 접두를 붙인 이름(harness:start) 둘 다 받는다. /h, /ha 는 이름에 든 글자로만 거른다. */
      var q = query.toLowerCase(), pre = info.plugin.toLowerCase() + ':';
      if (q.indexOf(pre) === 0) q = q.slice(pre.length);
      else if (q === info.plugin.toLowerCase()) q = '';
      // 스킬은 다 보인다(2026-12-02: 8개에서 잘려 spec·srs·start·update 등이 안 보였다). 목록은 높이를 넘으면 안에서 스크롤한다.
      // 글자를 적으면 이름이 그 글자로 시작하는 것을 앞에 두되, 같은 묶음(작업 순서 → 도구) 차례는 지킨다.
      var hits = info.skills.filter(function (sk) { return sk.name.toLowerCase().indexOf(q) >= 0; });
      if (q) hits = hits.filter(function (sk) { return sk.name.toLowerCase().indexOf(q) === 0; }).concat(hits.filter(function (sk) { return sk.name.toLowerCase().indexOf(q) !== 0; }));
      return hits.map(function (sk) {
        var d = sk.description || '';
        return { label: '/' + sk.name, hint: d.length > ASSIST_HINT_LENGTH ? d.slice(0, ASSIST_HINT_LENGTH) + '…' : d, insert: skillCommand(info, sk.name), group: q ? '' : (sk.group || '') };
      });
    }
    function update() {
      var t = tokenAt();
      if (!t) { close(); return; }
      clearTimeout(timer);
      var mine = ++state.seq;
      state.token = t;
      if (t.kind === '/') {
        withSkills(function (info) { if (mine === state.seq) show(skillItems(info, t.query)); });
        return;
      }
      var root = getRoot();
      if (!root) { show([], '작업 폴더를 먼저 골라 주세요.'); return; }
      if (filePopup() && !state.items.length) show([], '파일을 찾는 중이에요.');
      timer = setTimeout(function () {
        api('GET', '/api/files' + qs({ root: root, q: t.query })).then(function (d) {
          if (mine !== state.seq || !document.body.contains(field)) return;
          show(listOf(d, 'files').slice(0, ASSIST_MAX_ITEMS * 2).map(function (p) { return { label: p, hint: '', insert: fileInsert(p), path: p }; }), t.query ? '맞는 파일이 없어요. 다른 글자로 찾아 보세요.' : '이 작업 폴더에서 고를 파일이 없어요.');
        }, function (e) { console.warn('파일을 찾지 못했습니다', e); if (mine === state.seq) show([], '파일 목록을 읽지 못했어요. 다시 눌러 주세요.'); });
      }, ASSIST_FILE_DELAY);
    }
    field.addEventListener('input', update);
    field.addEventListener('click', update);
    field.addEventListener('blur', close);
    field.addEventListener('keyup', function (e) { if (CARET_KEYS.indexOf(e.key) >= 0) update(); });
    field.addEventListener('keydown', function (e) {
      if (!isOpen() || e.isComposing || e.keyCode === 229) return;
      if (!state.items.length) { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); } return; }  // 글만 있는 안내 팝업은 Esc 로만 닫고 Enter 는 줄바꿈 그대로
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        state.index = (state.index + (e.key === 'ArrowDown' ? 1 : state.items.length - 1)) % state.items.length;
        render();
      } else if (e.key === 'Enter' || e.key === 'Tab') { e.preventDefault(); pick(state.index); }
      else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
    });
    /* 클립 버튼: 입력칸 끝에 @ 를 넣어 바로 목록(또는 안내)을 연다. 목록이 열려 있으면 다시 눌러 닫고, 그때 단독 @ 는 지운다(@ 만 남지 않게). */
    function toggleFiles() {
      var v = field.value, bare = /(^|\s)@$/.test(v);
      if (isOpen() && state.token && state.token.kind === '@') {
        close();
        if (bare) setFieldValue(field, v.slice(0, -1), v.length - 1); else field.focus();
        return;
      }
      var next = bare ? v : v + (v && !/\s$/.test(v) ? ' ' : '') + '@';
      setFieldValue(field, next, next.length);
    }
    return { wrap: h('div', { class: 'assist-wrap' }, field, box), isOpen: isOpen, toggleFiles: toggleFiles, refresh: update };
  }

  /* ---------- 새 작업 ---------- */
  var PERMISSION_FALLBACK = [{ value: '', label: '기본(그때그때 확인)' }, { value: 'acceptEdits', label: '파일 고치기는 자동 허용' }, { value: 'plan', label: '계획만 세우기' }, { value: 'auto', label: '알아서 하되 위험한 건 AI가 막기' }];
  /* 설정 "AI가 묻는 범위"(서버 ask.json). 시안 19 글. */
  var ASK_OPTIONS = [{ value: 'needed', label: '꼭 필요할 때만 (권장)', desc: 'GitHub에 올리기 · 파일 지우기 · 작업 폴더 밖 파일 · SAP에 저장하기' },
    { value: 'edits', label: '문서를 바꿀 때마다', desc: 'AI가 고친 내용을 하나씩 직접 볼 때' }, { value: 'all', label: '모든 명령마다', desc: '관리자 점검용 · 확인이 아주 많아져요' }];
  var draft = { text: '', cwd: '', note: '', answers: {}, picked: null, extraPaths: [], model: null, modelCustom: false, customName: '', effort: null, permission: null, flowId: null, flowUser: false, kindFlowId: '', insist: false, kind: -1 };
  /* 새 작업의 종류 버튼: [이름, 한 줄 설명, 갈래 id(없으면 도구만 쓰는 일), 입력칸에 미리 넣는 문장]. 갈래 id 는 workflow.json flows 와 같다. */
  var KINDS = [
    ['요구사항정의서', '고객 요구를 SRS로', 'srs', '요구사항정의서(SRS)를 만들고 싶어. '],
    ['개발 Spec', '요구사항으로 설계서', 'spec', '개발 Spec 을 만들고 싶어. '],
    ['사용자 매뉴얼', '화면 캡처 · pptx', '', '사용자 매뉴얼을 만들고 싶어. '],
    ['CTS 관리대장', '요청 건 기록 · xlsx', '', 'CTS 관리대장에 요청 건을 더하고 싶어. '],
    ['Role 정리', '메뉴 배정 · xlsx', '', 'Role(사용자 권한) 메뉴 배정을 정리하고 싶어. '],
    ['개발하기', 'Spec 승인된 건', 'dev', '새 기능을 개발하고 싶어. '],
    ['ATC 지적 고치기', 'SAP 검사 결과', '', 'ATC 지적을 돌려서 고치고 싶어. '],
    ['작은 수정', '오타 · 설정 한 줄', 'fix', '작은 수정을 하고 싶어. '],
    ['잘 모르겠어요', 'AI가 골라 줘요', '', ''],
    // 아래 둘은 시안(G-05)의 아홉 개 뒤에 이어 붙인다(칸 대신 아래 줄에 보인다)
    ['설정하기', '설정으로 처리할 건', 'config', '설정 건을 처리하고 싶어. '],
    ['표준 기능으로 처리', 'SAP 표준 앱으로 끝나는 건', 'standard', '표준 기능으로 처리할 건이야. ']
  ];
  var KINDS_GRID = 9;  // KINDS 앞쪽 9개는 칸으로, 뒤쪽은 아래 줄로
  var CUSTOM_MODEL = '__custom__';
  var MODEL_NAME = /^claude-[a-z0-9][a-z0-9.\-]{0,62}(\[1m\])?$/;
  var MODEL_FALLBACK = [{ value: '', label: '기본값(Claude Code 설정을 따름)' }, { value: 'fable', label: 'Fable' }, { value: 'opus', label: 'Opus' }, { value: 'sonnet', label: 'Sonnet' }, { value: 'haiku', label: 'Haiku' }];
  var EFFORT_FALLBACK = [{ value: '', label: '기본값' }, { value: 'low', label: '낮음' }, { value: 'medium', label: '보통' }, { value: 'high', label: '높음' }, { value: 'xhigh', label: '아주 높음' }, { value: 'max', label: '최대' }];
  var modelInfo = null;
  function modelOptions() { return (modelInfo && modelInfo.options) || MODEL_FALLBACK; }
  function effortOptions() { return (modelInfo && modelInfo.effortOptions) || EFFORT_FALLBACK; }
  function permissionOptions() { return (modelInfo && modelInfo.permissionOptions) || PERMISSION_FALLBACK; }
  function permissionLabel(v) {
    var hit = permissionOptions().filter(function (o) { return o.value === v; })[0];
    return hit ? hit.label : v;
  }
  function permissionChoice() {
    if (draft.permission == null) {
      var saved = window.BH.read('bh-permission');
      draft.permission = saved != null && permissionOptions().some(function (o) { return o.value === saved; }) ? saved : '';
    }
    return draft.permission;
  }
  function effortLabel(o) { return o.value ? o.label + ' (' + o.value + ')' : o.label; }
  function customOk() { return MODEL_NAME.test(draft.customName.trim()); }
  function modelChoice() {
    if (draft.model == null) {
      var saved = window.BH.read('bh-model');
      var known = function (v) { return modelOptions().some(function (o) { return o.value === v; }); };
      if (saved != null && known(saved)) draft.model = saved;
      else if (saved != null && MODEL_NAME.test(saved)) { draft.model = ''; draft.modelCustom = true; draft.customName = saved; }
      else draft.model = (modelInfo && modelInfo.default) || '';
    }
    return draft.modelCustom ? draft.customName.trim() : draft.model;
  }
  function effortChoice() {
    if (draft.effort == null) {
      var saved = window.BH.read('bh-effort');
      var known = function (v) { return effortOptions().some(function (o) { return o.value === v; }); };
      draft.effort = saved != null && known(saved) ? saved : ((modelInfo && modelInfo.defaultEffort) || '');
    }
    return draft.effort;
  }
  var ATTACH_READING = '첨부를 아직 읽는 중이에요. 잠깐 뒤에 다시 눌러 주세요.';
  var ATTACH_HINT = '그림(png·jpg·gif·webp)과 PDF 만 붙일 수 있어요. 붙여 넣기·끌어 놓기도 돼요.';
  function newView(root) {
    var step = 'write', aid = null, data = null, err = '', textErr = false;
    var recent = null, picking = false, custom = '', customMsg = '', customBusy = false;
    var browsing = false, dir = '', fsRows = null, fsErr = '', pollTimer = null, previewText = '', previewOpen = false, previewTimer = null;
    var customQ = {};  // 고를 보기가 있는 질문에서 '직접 쓰기' 를 연 것
    var newComp = null, briefAssist = null, attachMsg = '';  // 새 작업 입력칸(첨부 포함, #1038): 그릴 때마다 새로 만들되 첨부(keep/restore)는 이어 간다. attachMsg: 첨부를 읽는 중이라 못 보낼 때의 안내
    var drawnStep = null, errNet = false, beginRun = 0, startFolderWhy = '', sayEl = null, sayClear = null, said = {};  // startFolderWhy: 이대로 시작이 폴더 탓으로 실패한 까닭. sayEl·said: Post 스크린 리더 안내 칸과 이미 읽어 준 문구  // errNet: 시작 요청이 콘솔 서버에 닿지 못해 실패(분석 실패와 다른 말을 한다)
    var beginReq = null, startReq = null, handedOver = false;  // handedOver: 테마를 바꿔 새 화면이 진행 중인 요청을 넘겨받았다(이 화면은 그 답을 처리하지 않는다)
    var starting = false, startedId = null, startErr = '', alive = true, browseBusy = false, modelErr = false, advOpen = false;
    var BL = window.BHLogic, ready = null, readyCwd = null, readySig = 'null';
    var recentTimer = null, recentTries = 0, intro = null, introAdmin = null, introChecking = false, introTimer = null, introTries = 0, INTRO_MAX_TRIES = 10;  // intro: 준비 안 된 폴더를 처음 골랐을 때 보이는 "프로젝트 준비" 안내가 가리키는 폴더
    if (firstPickFolder) {  // 첫 실행 02 에서 준비 안 된 폴더를 골라 왔다: 그 폴더로 바로 03(프로젝트 준비) 안내를 확인한다
      draft.cwd = firstPickFolder; draft.picked = null;
      var firstP = firstPickFolder; firstPickFolder = null;
      setTimeout(function () { if (alive) checkIntro(firstP); }, 0);
    }
    var tools = ui.toolsRow(function () { return { session: null, cwd: draft.cwd, onInsert: insertTool }; });
    var folderWarn = ui.folderNotice(), chooser = ui.flowChooser(), preview = ui.flowPreview();
    function insertTool(skill) {
      var field = document.getElementById('brief');
      if (!field) { tools.say('요청을 적는 화면에서 누르면 입력칸에 넣어 줄게요.'); return; }
      var cmd = skillCommand(skillInfo || { plugin: DEFAULT_PLUGIN }, skill), rest = field.value.replace(/^\/\S*\s*/, '');
      setFieldValue(field, cmd + rest, cmd.length);
    }
    // 종류 버튼으로 고른 갈래를 AI 가 다르게 보면 사용자가 답할 때까지 갈래를 정하지 않는다(#668).
    function kindConflict() { return draft.flowUser ? null : BL.kindConflict(res().flow, draft.kindFlowId); }
    function effectiveFlow() {
      if (draft.flowUser) return draft.flowId;
      if (draft.kindFlowId) return kindConflict() ? null : draft.kindFlowId;
      var f = res().flow;
      return f && f.confident ? f.id : null;
    }
    // 시작할 수 없는 사유. 묻는 카드에 답하지 않았거나, 종류 버튼으로 개발을 골랐는데 Spec 이 없다고 확실할 때.
    function startBlock() {
      if (kindConflict()) return '위에서 AI 추천을 어떻게 할지 먼저 골라 주세요.';
      // AI 가 확신 없이 두 갈래를 내놓았는데 사용자도 종류 버튼도 고르지 않았으면 고를 때까지 시작하지 않는다.
      var f = res().flow;
      if (!draft.flowUser && !draft.kindFlowId && f && f.confident === false && f.alternativeId) return '어느 쪽에 더 가까운지 위에서 먼저 골라 주세요.';
      if (draft.kindFlowId === 'dev' && effectiveFlow() === 'dev') return BL.devBlock('dev', ready) || '';
      return '';
    }
    // 시작이 막혀 있을 때 단추를 누르면 골라야 할 카드로 화면을 옮기고, 그 안 첫 단추에 초점을 둔다.
    function focusChooser() {
      var el = chooser.el;
      if (!el || el.hidden) return;
      el.scrollIntoView({ block: 'center' });
      var b = el.querySelector('button'); if (b) b.focus();
    }
    function keepKind() {
      if (BL.devBlock(draft.kindFlowId, ready)) { draft.insist = true; draw(); return; }
      draft.flowId = draft.kindFlowId; draft.flowUser = true; draw(); schedulePreview();
    }

    function res() { return (data && data.result) || data || {}; }
    function candidates() { return listOf(res(), 'candidates').map(function (c) { return typeof c === 'string' ? { path: c } : c; }).filter(function (c) { return c && c.path; }); }
    function extraQs() { return listOf(res(), 'extraQuestions').map(function (q) { return typeof q === 'string' ? { question: q, options: [] } : q; }).filter(function (q) { return q && q.question && !q.flowChoice; }); }

    function loadModels() {
      if (modelInfo) return;
      api('GET', '/api/models').then(function (d) { modelInfo = d && Array.isArray(d.options) ? d : null; }, function () { modelInfo = null; }).then(function () { if (alive) draw(); });
    }
    function loadRecent() {
      api('GET', '/api/folders/recent').then(function (d) {
        recent = parseRecent(d);
        watchReady();
        return defaultFolder();
      }, function () { recent = []; return defaultFolder(); });
    }
    function parseRecent(d) { return listOf(d, 'folders').map(function (f) { return typeof f === 'string' ? { path: f } : f; }).filter(function (f) { return f && f.path; }); }
    // 서버가 폴더의 준비 여부를 아직 읽는 중(checking)이면 잠시 뒤 다시 묻는다. 값이 바뀐 때만 다시 그린다.
    function watchReady() {
      clearTimeout(recentTimer);
      if (!alive || recentTries >= 6 || !(recent || []).some(function (f) { return f.checking; })) return;
      recentTries++;
      recentTimer = setTimeout(function () {
        api('GET', '/api/folders/recent').then(function (d) {
          if (!alive) return;
          var next = parseRecent(d), sig = JSON.stringify(next);
          if (sig !== JSON.stringify(recent)) { recent = next; draw(); }
          watchReady();
        }, function () {});
      }, 1500);
    }
    /* 기본 폴더 순서: 세션 화면에서 왔으면 그 세션 폴더 → 콘솔에서 마지막으로 작업을 시작한 폴더(서버가 기억) → 없으면 기본값 없이 목록을 펼친다.
       다른 세션이 움직인 흔적으로는 정하지 않는다. */
    function defaultFolder() {
      var from = new URLSearchParams(location.search).get('from'), src = from ? sessions.get(from) : null;
      if (src && src.cwd) { draft.cwd = src.cwd; draft.picked = null; }
      if (from && !src) {  // 목록이 아직 안 왔으면 그 세션만 따로 읽는다
        return api('GET', '/api/sessions/' + encodeURIComponent(from)).then(function (s) { if (s && s.cwd) { draft.cwd = s.cwd; draft.picked = null; } }, function () {}).then(function () { return lastFolder(); });
      }
      if (draft.cwd) { draw(); return null; }
      return lastFolder();
    }
    function lastFolder() {
      if (draft.cwd) { if (alive) draw(); return null; }
      return api('GET', '/api/folders/last').then(function (d) { if (!draft.cwd && d && d.path) draft.cwd = d.path; }, function () {}).then(function () {
        // 기본 폴더가 없어도 목록을 처음부터 펼치지 않는다(시안 G-05 는 한 줄). "폴더를 골라 줘 [고르기]" 를 보이고,
        // 고르지 않고 작업 시작을 누르면 begin() 이 목록을 연다(#721). 다른 세션 흔적으로 정하지 않는 #669 기준은 그대로.
        if (alive) draw();
      });
    }

    /* 분석 상태 */
    /* Post: 막힌 까닭이 있는 칸으로 화면을 옮긴다. 좁은 폭(한 단)에서는 오른쪽 패널(모델·작업 폴더)이 맨 아래라 오류가 화면 밖에 떠서 "작업 시작" 이 아무 반응 없는 것처럼 보였다 */
    function showBlock(sel) {
      if (!isPostTheme()) return;
      var el = root.querySelector(sel);
      if (el) { el.scrollIntoView({ block: 'center' }); if (el.focus) el.focus({ preventScroll: true }); }
    }
    function begin() {
      if (!draft.text.trim()) { textErr = true; said.terr = ''; draw(); showBlock('#brief'); return; }  // said: 같은 오류를 다시 눌러도 다시 읽어 준다
      if (draft.modelCustom && !customOk()) { modelErr = true; said.merr = ''; if (isPostTheme()) advOpen = true; draw(); showBlock('#model-custom'); return; }  // 고급 설정이 닫혀 있으면 오류도 그 안에 숨는다
      if (!draft.cwd) { picking = true; err = ''; draw(); showBlock('[data-folder-toggle]'); return; }
      if (newComp && newComp.busy()) { attachMsg = ATTACH_READING; said.attach = ''; draw(); return; }
      attachMsg = '';
      // 종류 버튼의 갈래는 AI 추천과 겹쳐 보기 전까지 사용자가 확정한 선택이 아니다(#668).
      step = 'analyzing'; err = ''; errNet = false; var run = ++beginRun; draft.kindFlowId = kindFlow() || ''; draft.flowId = null; draft.flowUser = false; draft.insist = false;
      if (isPostTheme()) { customMsg = ''; startErr = ''; startFolderWhy = ''; }  // 지난번 폴더 안내·시작 오류는 새 분석과 상관없다(돌아와도, 새 확인 화면에도 다시 보이지 않게)
      draw();
      beginReq = api('POST', '/api/new', { text: draft.text.trim(), cwd: draft.cwd, model: modelChoice(), effort: effortChoice() });
      watchBegin(beginReq, run);
    }
    // 시작 요청의 답을 기다린다. 답이 오기 전에 테마를 바꿔 이 화면이 다시 만들어지면 새 화면이 같은 요청을 넘겨받아(keep → beginPending) 이어서 기다린다
    function watchBegin(req, run) {
      req.then(function (d) {
        if (handedOver || late(run)) return;
        aid = d && (d.id || d.analysisId); if (!aid) { step = 'failed'; err = '분석을 시작하지 못했어요.'; draw(); return; }  // 던지면 아래 오류 처리로 안 가서 「살펴보는 중」에 멈춘다
        history.replaceState(null, '', '/new?id=' + encodeURIComponent(aid));
        data = d; poll();
      }, function (e) { if (handedOver || !alive || late(run)) return; if (e.status === 400 && isPostTheme()) { folderCheck(e, run); return; } step = 'failed'; err = e.message; errNet = e.status === 0; draw(); });
    }
    // Post: 시작 요청이 느린 사이(윈도우의 느린 git) 요청을 고치거나 다시 시작했으면 늦게 온 답은 버린다. 안 그러면 쓰던 화면이 확인 화면으로 튄다
    function late(run) { return isPostTheme() && (!alive || run !== beginRun || step !== 'analyzing'); }
    /* Post: 서버가 시작 요청을 400 으로 거절했을 때 까닭이 작업 폴더(고른 뒤 지워짐 등)면 "Claude Code 가 살펴보지 못했어" 가 아니라 폴더 고르기로 돌려보낸다 */
    function folderCheck(e, run) {
      api('POST', '/api/folders/validate', { path: draft.cwd }).then(function (v) { return v && v.ok === false ? String(v.error || '') : ''; }, function () { return ''; }).then(function (why) {
        if (!alive || late(run)) return;  // 그 사이 요청을 고치거나 다시 시작했으면 늦게 온 답은 버린다
        if (!why) { step = 'failed'; err = e.message; draw(); return; }
        step = 'write'; picking = true; customMsg = '고른 작업 폴더를 쓸 수 없어요: ' + why + ' 다른 폴더를 골라 주세요.'; history.replaceState(null, '', '/new'); draw(); showBlock('#custom');
      });
    }
    function norm(st) {
      st = String(st || '').toLowerCase();
      if (/^(ready|done|complete|completed|ok|success)$/.test(st)) return 'ready';
      if (/fail|error|cancel/.test(st)) return 'failed';
      return 'analyzing';
    }
    function poll() {
      clearTimeout(pollTimer);
      var id = aid;
      function gone() { return !alive || (isPostTheme() && (id !== aid || step !== 'analyzing')); }  // Post: 기다리는 사이 요청 고치기·다시 시작을 눌렀으면 이 답은 버린다
      api('GET', '/api/new/' + encodeURIComponent(aid)).then(function (d) {
        if (gone()) return; data = d;
        var st = norm(d && d.status);  // 빈 본문이어도 폴링이 멈추지 않게
        if (st === 'ready') { enterReview(); }
        else if (st === 'failed') { step = 'failed'; err = (d && (d.error || d.message)) || '분석에 실패했어요.'; draw(); }
        else pollTimer = setTimeout(poll, 1200);
      }, function (e) {
        if (gone()) return;
        if (e.status === 404) { step = 'failed'; err = '분석 기록을 찾을 수 없어요. 콘솔이 다시 시작되었을 수 있어요.'; draw(); }
        else if (e.status === 401) return;
        else pollTimer = setTimeout(poll, 2500);
      });
    }
    function enterReview() {
      if (!draft.picked) draft.picked = candidates().map(function (c) { return c.path; });
      step = 'review'; draw(); schedulePreview();
    }

    /* 미리보기 */
    function pickedAll() { return (draft.picked || []); }
    function answerMap() { var m = {}; Object.keys(draft.answers).forEach(function (k) { if ((draft.answers[k] || '').trim()) m[k] = draft.answers[k].trim(); }); return m; }
    function schedulePreview() {
      if (!previewOpen || !aid) return;
      clearTimeout(previewTimer);
      previewTimer = setTimeout(function () {
        var am = answerMap();
        api('GET', '/api/new/' + encodeURIComponent(aid) + '/preview' + qs({ picked: pickedAll(), note: draft.note.trim(), flow: effectiveFlow(), extraAnswers: Object.keys(am).length ? JSON.stringify(am) : '' })).then(function (d) {
          previewText = MS(typeof d === 'string' ? d : (d && (d.text || d.message || d.preview)) || '');
          var pre = root.querySelector('[data-preview]'); if (pre) pre.textContent = previewText || '(내용이 없어요)';
        }, function (e) { var pre = root.querySelector('[data-preview]'); if (pre) pre.textContent = '미리보기를 불러오지 못했어요: ' + e.message; });  // ui-allow R-FEEDBACK-1: <pre> 미리보기 칸의 본문 자리라 컴포넌트를 끼울 수 없다
      }, 300);
    }

    // 서버가 첨부 때문에 거절했는가: 너무 큼(413)이거나, 첨부 검사의 말("첨부 …", "<파일 이름>: …")일 때만. 다른 400 에 첨부 안내를 붙이지 않는다
    function attachRejected(e, files) {
      var m = String(e.message || '');
      return e.status === 413 || /^첨부/.test(m) || files.some(function (f) { return m.indexOf(serverName(f.name) + ':') === 0; });
    }
    // 유니코드 속성 정규식을 못 읽는 오래된 브라우저에서도 app.js 가 깨지지 않게 문자열로 만든다(못 만들면 제어 문자만 지운다)
    var NON_PRINT = (function () { try { return new RegExp('[\\p{C}\\p{Zl}\\p{Zp}]|(?! )\\p{Zs}', 'gu'); } catch (e) { return /[\u0000-\u001f\u007f-\u009f\u2028\u2029]/g; } })();
    // 서버(attachments._clean_name)가 오류에 쓰는 이름: 경로를 떼고, 인쇄 못 하는 글자를 지우고, 100자까지, 비면 「첨부」
    function serverName(n) {
      var t = String(n || '').replace(/\\/g, '/').split('/').pop().trim().replace(NON_PRINT, '');
      return Array.from(t).slice(0, 100).join('') || '첨부';
    }
    function start() {
      if (newComp && newComp.busy()) { startErr = ATTACH_READING; said.start = ''; draw(); return; }
      starting = true; startErr = ''; startFolderWhy = ''; draw();
      var files = newComp ? newComp.payload() : [];
      var body = { picked: pickedAll(), extraAnswers: answerMap(), note: draft.note.trim(), model: modelChoice(), effort: effortChoice(), permission: permissionChoice(), flow: draft.flowUser || draft.kindFlowId ? effectiveFlow() : undefined };
      if (files.length) body.attachments = files;  // 그림·PDF 는 첫 요청과 함께 간다. 서버가 한 번 더 검사한다
      var startCwd = draft.cwd;
      startReq = { req: api('POST', '/api/new/' + encodeURIComponent(aid) + '/start', body), files: files, cwd: startCwd };
      watchStart(startReq);
    }
    function watchStart(sr) {
      var files = sr.files, startCwd = sr.cwd;
      sr.req.then(function (d) {
        if (handedOver) return;
        startedId = (d && (d.id || d.sessionId || (d.session && d.session.id))) || '';
        if (isPostTheme() && startCwd) setProject({ path: startCwd });  // Post: 새 작업을 시작한 폴더의 프로젝트를 본다(#1070)
        if (startedId) { mergeSession({ id: startedId }); }
        history.replaceState(null, '', '/new');
        // 시작에 성공하면 그 세션 화면으로 바로 넘어간다. id 를 못 받았을 때만 아래 링크를 보인다. 이동하면 이 화면은 destroy 되어 draw 가 막힌다(alive).
        if (startedId) go('/s/' + encodeURIComponent(startedId));
      }, function (e) {
        if (handedOver) return;
        startErr = '시작하지 못했어요: ' + e.message;
        if (!isPostTheme()) return;
        if (files.length && attachRejected(e, files)) { startErr += ' 첨부를 바꾸려면 "다른 걸로 하기" 로 돌아가서 빼 주세요.'; return; }  // 이 화면의 첨부 칩에는 빼기(×)가 없다
        // Post: 분석 뒤 작업 폴더가 지워졌으면 서버는 "고른 파일이 없어"·"claude 를 찾을 수 없어" 처럼 엉뚱한 까닭을 댄다. 폴더를 확인해 바로 말한다
        if (e.status === 400 || e.status === 502) return api('POST', '/api/folders/validate', { path: draft.cwd }).then(function (v) {
          if (v && v.ok === false) { startFolderWhy = String(v.error || ''); startErr = '시작하지 못했어요: 고른 작업 폴더를 쓸 수 없어요: ' + startFolderWhy + ' "다른 걸로 하기" 로 돌아가서 다른 폴더를 골라 주세요.'; }
        }, function () {});
      }).then(null, function (e) { console.error('새 작업 시작을 마무리하지 못했습니다', e); }).then(function () {  // 처리 중 오류가 나도 「시작하는 중」 단추가 잠긴 채 남지 않게
        if (handedOver) return;
        starting = false; draw();
        if (startErr && isPostTheme() && document.activeElement === document.body) { var sb = document.getElementById('start-go'); if (sb) sb.focus(); }  // 눌렀던 단추가 다시 그려져 초점이 문서 맨 위로 튀지 않게
      });
    }

    /* 폴더 */
    function useFolder(p) { draft.cwd = p; draft.picked = null; picking = false; browsing = false; fsRows = null; dir = ''; customMsg = ''; intro = null; draw(); backFocus('folder-toggle'); checkIntro(p); }  // 고른 줄이 목록과 함께 사라지니 목록을 열었던 단추로
    // 고른 폴더가 준비 안 됨(no)이고 이 폴더로 안내를 본 적이 없으면 서버가 show 를 true 로 준다. 확인 못 함이면 안내하지 않는다.
    // 서버는 관리자 여부(gh)를 기다리지 않고 바로 답한다. adminChecking 이면 1.5초마다 최대 10번 다시 묻고, 그래도 못 읽으면 확인 못 함으로 그린다.
    function checkIntro(p) {
      clearTimeout(introTimer); introTries = 0; introChecking = false;
      if (step !== 'write') return;
      askIntro(p);
    }
    function askIntro(p) {
      api('GET', '/api/folders/intro' + qs({ path: p })).then(function (d) {
        if (!alive || draft.cwd !== p || step !== 'write') return;
        if (!d || d.show !== true) { if (intro === p) { intro = null; introChecking = false; draw(); } return; }
        var checking = d.adminChecking === true && d.canSetup == null && introTries < INTRO_MAX_TRIES;
        var first = intro !== p;
        intro = p; introChecking = checking; introAdmin = d.canSetup === true ? true : d.canSetup === false ? false : null; draw();
        if (first) {
          if (mainEl) mainEl.scrollTop = 0;  // 목록을 내려서 골랐어도 안내 제목과 [만들기] 가 먼저 보이게
          window.scrollTo(0, 0);
        }
        if (checking) { introTries++; introTimer = setTimeout(function () { askIntro(p); }, 1500); return; }
        api('POST', '/api/folders/intro/seen', { path: p }).then(null, function (e) { console.debug('안내 표시를 남기지 못했습니다', e); });  // 최종 화면을 그린 뒤 한 번만, 보여 줬다고 서버에 남긴다(브라우저 저장소가 아니다)
      }, function () {});
    }
    function introDone(create) {
      clearTimeout(introTimer); introChecking = false;
      intro = null;
      if (create) { draft.text = skillCommand(skillInfo || { plugin: DEFAULT_PLUGIN }, 'scaffold'); draft.kind = -1; begin(); }
      else draw();
    }
    function drawIntro(page) {
      var nm = baseName(draft.cwd) || draft.cwd;
      page.appendChild(h('div', { class: 'ptitle' }, h('span', { class: 'eb accent', text: '1단계 · 프로젝트 준비' }), h('h1', { id: isPostTheme() ? 'new-title' : null, tabindex: isPostTheme() ? '-1' : null, title: draft.cwd, text: nm + ' 준비하기' }), h('p', { class: 'line', text: '이 폴더엔 아직 하네스 구조가 없어요' })));  // ui-allow R-FEEDBACK-1: 화면 부제 문장이지 빈 목록 표시가 아니다. 전체 경로는 제목 title 로(시안 G-03 엔 경로 줄이 없다)
      var panel = h('section', { class: 'light newbox', 'data-folder-intro': '1' });
      // 표준 구조는 저장소 관리자(GitHub admin)가 만든다. 팀원(false)이나 확인 못 함(null)이면 만들기 없이 관리자에게 말하라고만 한다.
      if (introChecking) {  // 서버가 관리자 여부를 읽는 중(gh 는 몇 초 걸린다). 단추 없이 한 줄만 보이고 결과가 오면 바뀐다
        panel.appendChild(h('div', { class: 'ask', 'data-intro-checking': '1' },
          h('span', { class: 'eb', text: '안내' }),
          h('b', { role: 'status', text: '관리자인지 확인하는 중이에요.' })));
        page.appendChild(panel);
        return;
      }
      if (introAdmin !== true) {
        panel.appendChild(h('div', { class: 'ask', 'data-intro-member': '1' },
          h('span', { class: 'eb', text: '안내' }),
          h('b', { text: '이 폴더는 아직 하네스 준비가 안 됐어요. 관리자에게 준비해 달라고 말해 주세요.' + (introAdmin === null ? ' (관리자인지 확인하지 못했어요)' : '') }),
          ButtonGroup({ legacy: 'acts', children: [Button({ variant: 'primary', legacy: 'pill acc', attrs: { 'data-intro-ok': '1' }, text: '확인하기', onClick: function () { introDone(false); } })] })));
        page.appendChild(panel);
        return;
      }
      panel.appendChild(h('div', { class: 'ask' },
        h('span', { class: 'eb', text: '먼저 할 일' }),
        UI.Title({ text: '표준 구조를 만들까요? 한 번만 하면 돼요' }),
        h('span', { class: 'sub', text: '만들고 나면 GitHub에 올려서 팀 승인을 받아요. 그다음부터 문서를 쓸 수 있어요.' }),
        ButtonGroup({ legacy: 'acts', children: [
          Button({ variant: 'secondary', legacy: 'pill line', attrs: { 'data-intro-later': '1' }, text: '닫기', onClick: function () { introDone(false); } }),
          Button({ variant: 'primary', legacy: 'pill acc', attrs: { 'data-intro-make': '1' }, text: '만들기', onClick: function () { introDone(true); } })] })));
      // 시안 G-03: 두 칸(.grid3 > .lt) 안에 줄(이름 | 설명)
      panel.appendChild(h('div', { class: 'grid3' },
        h('div', { class: 'lt' }, h('span', { class: 'eb', text: '만들어지는 것' }), [['templates/', '고객 양식 넣는 곳'], ['rules/', '문서 검사 기준'], ['docs/ssot/', '요구사항정의서 자리'], ['audit/', '변경 기록']].map(function (r) {
          return h('div', { class: 'srow2' }, h('span', { class: 'lm', text: r[0] }), h('span', { text: r[1] }));
        })),
        h('div', { class: 'lt' }, h('span', { class: 'eb', text: '만든 뒤 할 일' }), ['고객 양식 파일을 templates/에 넣기', 'GitHub에 올려 승인받기', '첫 작업 시작'].map(function (t, i) {
          return h('div', { class: 'srow2' }, h('span', { class: 'lm', text: String(i + 1) }), h('span', { text: t }));
        }))));
      page.appendChild(panel);
    }
    // Post: 누른 단추가 처리 중에 비활성으로 다시 그려져 초점이 문서 맨 위로 튄 채 끝났으면 그 칸으로 되돌린다(키보드만 쓰는 사람)
    function backFocus(id) {
      if (!isPostTheme() || document.activeElement !== document.body) return;
      var el = document.getElementById(id); if (el) el.focus({ preventScroll: true });
    }
    function validateCustom() {
      var p = custom.trim(); if (!p) return;
      customBusy = true; customMsg = ''; draw();
      api('POST', '/api/folders/validate', { path: p }).then(function (d) {
        var ok = d && (d.ok === true || d.valid === true);
        if (ok) { custom = ''; useFolder(d.path || d.realpath || p); }
        else customMsg = (d && (d.error || d.reason || d.message)) || '이 폴더를 사용할 수 없어요.';
      }, function (e) { customMsg = e.message; }).then(function () { customBusy = false; if (alive) { draw(); backFocus('custom'); } });
    }
    function browseFolder() {
      if (browseBusy) return;
      browseBusy = true; customMsg = ''; draw();
      api('POST', '/api/folders/pick', { path: draft.cwd || '' }).then(function (d) {
        if (d && d.cancelled) return null;
        var p = d && d.path;
        if (!p) { customMsg = '고른 폴더를 받지 못했어요. 경로를 직접 적어 주세요.'; return null; }
        return api('POST', '/api/folders/validate', { path: p }).then(function (v) {
          if (v && (v.ok === true || v.valid === true)) useFolder(v.path || v.realpath || p);
          else customMsg = (v && (v.error || v.reason || v.message)) || '이 폴더를 사용할 수 없어요.';
        });
      }).then(null, function (e) { customMsg = e.message; }).then(function () { browseBusy = false; if (alive) { draw(); backFocus('folder-browse'); } });
    }
    function loadFs() {
      fsRows = null; fsErr = ''; draw();
      api('GET', '/api/fs' + qs({ root: draft.cwd, dir: dir })).then(function (d) {
        fsRows = listOf(d, 'entries').concat(!Array.isArray(d) && !(d && d.entries) ? listOf(d, 'items') : []);
        draw();
      }, function (e) { fsErr = e.message; fsRows = []; draw(); });
    }
    // 직접 추가 줄을 빼면 다음 줄의 ✕(없으면 앞 줄, 다 빠졌으면 「다른 자료 직접 고르기」)로 초점을 둔다. 같은 클래스 칸의 순번으로 되살리면 엉뚱한 칸이나 문서 맨 위로 간다(Post)
    function dropExtra(p) {
      var cp = candidates().map(function (c) { return c.path; }), at = draft.picked.filter(function (x) { return cp.indexOf(x) < 0; }).indexOf(p);
      togglePath(p);
      if (!isPostTheme()) return;
      var xs = root.querySelectorAll('[data-extra-x]'), t = xs[Math.min(Math.max(at, 0), xs.length - 1)] || root.querySelector('[data-more-paths]');
      if (t) t.focus({ preventScroll: true });
    }
    function togglePath(p) {
      var i = draft.picked.indexOf(p);
      if (i >= 0) draft.picked.splice(i, 1); else draft.picked.push(p);
      draw(); schedulePreview();
    }

    /* 그리기 */
    var TITLES = {
      write: ['새 작업', '무엇을 할까요?', ''],  // 시안 G-05 는 제목 아래 설명 줄이 없다
      analyzing: ['새 작업 · 살펴보는 중', '요청과 폴더의 자료를 살펴보고 있어요', '파일은 아직 고치지 않아요.'],
      failed: ['새 작업 · 확인 못 함', '요청을 살펴보지 못했어요', '아래 이유를 보고 요청을 고쳐서 다시 해 보세요.'],
      review: ['새 작업 · 확인', '이렇게 진행할게요', '시작 전에 한 번만 봐 주세요']
    };
    // 개발 준비 상태(#668): 작업 폴더가 바뀔 때마다 한 번 읽는다. 읽지 못함·해당 없음이면 ready 는 null 이고 화면은 예전과 같다.
    function checkReady() {
      var cwd = draft.cwd;
      if (readyCwd === cwd) return;
      readyCwd = cwd; ready = null; readySig = 'null';
      if (!cwd) return;
      ui.devReadyFor(cwd).then(function (r) {
        if (!alive || cwd !== draft.cwd) return;
        var v = BL.devReadyView(r && r.ok ? r.data : null), sig = JSON.stringify(v);
        if (sig !== readySig) { readySig = sig; ready = v; draw(); }
      });
    }
    function draw() {
      if (!alive) return;
      checkReady();
      var keepFocus = document.activeElement && document.activeElement.id, selStart = document.activeElement && document.activeElement.selectionStart;
      var showIntro = intro && intro === draft.cwd && step === 'write', screen = showIntro ? 'intro' : step;
      var stepMoved = drawnStep !== null && drawnStep !== screen; drawnStep = screen;  // 화면 단계(프로젝트 준비 안내 포함)가 바뀌면 누른 단추가 사라져 초점이 문서 맨 위로 튄다: Post 는 새 제목으로 옮긴다
      var mark = isPostTheme() && !keepFocus ? focusMark() : null;  // id 없는 칸(바꾸기·체크·답 단추)도 다시 그린 뒤 같은 자리로
      var reopenFiles = !!(briefAssist && briefAssist.isOpen()); briefAssist = null;  // 다시 그려도 열려 있던 목록은 이어 보인다
      clear(root);
      var page = h('div', { class: 'page sess newp' });
      if (showIntro) {
        drawIntro(page);
        root.appendChild(page);
        renderHead(location.pathname);
        if (isPostTheme()) { placeFocus(stepMoved, keepFocus, selStart, mark); sayNew({}); }  // 안내로 바뀌면 그 제목으로, 안내 안에서 다시 그리면 있던 칸으로
        return;
      }
      var t = TITLES[step] || TITLES.review, post = isPostTheme();
      if (post) page.classList.add('po-new');  // Post: 시안 new 배치(눈썹 · 큰 질문 · 입력 판 · 종류 격자 + 순서 판)
      var eyebrow = post && step === 'write' && projectOf() ? t[0] + ' · ' + projectOf() : t[0];
      page.appendChild(h('div', { class: 'ptitle' }, h('span', { class: step === 'write' ? 'eb' : 'eb accent', text: eyebrow }), h('h1', { id: post ? 'new-title' : null, tabindex: post ? '-1' : null, text: t[1] }), t[2] ? h('p', { class: 'line', text: t[2] }) : null));  // Post: 단계가 바뀔 때 초점을 받는 제목(아래 stepMoved)
      var panel = h('section', { class: post && step === 'write' ? 'po-nwrap' : 'light newbox' + (step === 'review' ? ' rv' : '') });
      if (step === 'write') { drawWrite(panel, post); if (post) newComp.bindDrop(page); }  // Post: 글 칸 밖(제목 등)에 끌어 놓아도 첨부로 받는다(브라우저가 파일을 열어 화면을 떠나지 않게)
      else if (step === 'analyzing') drawAnalyzing(panel);
      else if (step === 'failed') drawFailed(panel);
      else drawReview(panel);
      page.appendChild(panel);
      if (step === 'write' || step === 'review') {
        // Post: 이름 없이 늘어서던 도구 버튼에 「도구」 이름과 설명 한 줄을 단다(2026-12-01). Sauce 는 그대로
        page.appendChild(isPostTheme() ? h('section', { class: 'po-ntools', 'aria-labelledby': 'new-tools-h' }, h('h2', { id: 'new-tools-h', text: '도구' }),
          h('p', { class: 'po-ntools-hint', text: '누르면 그 스킬을 위 입력칸에 넣어 줘요.' }), tools.el) : tools.el);
        tools.update();
      }
      root.appendChild(page);
      renderHead(location.pathname);  // 헤더의 프로젝트 이름이 지금 고른 작업 폴더를 따라가게
      placeFocus(stepMoved, keepFocus, selStart, mark);
      if (isPostTheme()) sayNew({ custom: step === 'write' && picking ? customMsg : '', terr: step === 'write' && textErr ? TERR : '', attach: step === 'write' ? attachMsg : '',
        merr: step === 'write' && draft.modelCustom && modelErr ? MERR : '', start: step === 'review' && startedId === null ? startErr : '', fs: step === 'review' && browsing && fsErr ? '폴더를 열지 못했어요: ' + fsErr : '' });
      if (reopenFiles && briefAssist && step === 'write') briefAssist.refresh();
    }
    var TERR = '어떤 일인지 한 줄이라도 적어 주세요.', MERR = '이름은 claude- 로 시작하고 영문 소문자, 숫자, 점, 하이픈만 쓸 수 있어요.';
    // Post: 오류 문구 칸은 다시 그릴 때마다 새로 생겨, role=alert 를 달면 스크린 리더가 같은 오류를 또 읽는다. 보이는 칸엔 달지 않고 늘 같은 안내 칸 하나로 새 문구만 읽어 준다
    function alertRole() { return isPostTheme() ? null : 'alert'; }
    function sayNew(cur) {
      var fresh = [];
      Object.keys(said).forEach(function (k) { if (!(k in cur)) said[k] = ''; });
      Object.keys(cur).forEach(function (k) { var t = cur[k] || ''; if (t && said[k] !== t) fresh.push(t); said[k] = t; });
      if (!fresh.length) { if (sayEl && !Object.keys(cur).some(function (k) { return cur[k]; })) sayEl.textContent = ''; return; }  // 오류가 다 사라지면 안내 칸도 비운다(지난 문구가 남아 읽히지 않게)
      if (!sayEl) { sayEl = h('div', { class: 'sr-only', role: 'alert', 'data-new-say': '1' }); document.body.appendChild(sayEl); }
      sayEl.textContent = '';
      setTimeout(function () { if (sayEl) sayEl.textContent = fresh.join(' '); }, 60);  // 비웠다 채워야 같은 문구도 다시 읽는다
      clearTimeout(sayClear); sayClear = setTimeout(function () { if (sayEl) sayEl.textContent = ''; }, 6000);  // 읽어 준 뒤에는 비워 지난 문구가 남지 않게
    }
    function placeFocus(moved, keep, selStart, mark) {
      if (moved && isPostTheme() && (!document.activeElement || document.activeElement === document.body)) { var hd = document.getElementById('new-title'); if (hd) { hd.focus({ preventScroll: true }); keep = ''; } }
      if (keep) { var f = document.getElementById(keep); if (f && f !== document.activeElement) { f.focus(); try { if (selStart != null) f.setSelectionRange(selStart, selStart); } catch (e) { console.debug('커서 위치를 되돌리지 못했습니다', e); } } }
      if (mark && !moved && document.activeElement === document.body) { var again = sameKind(mark)[mark.n]; if (again && !again.disabled) again.focus({ preventScroll: true }); }
    }
    // 초점이 이 화면 안의 id 없는 칸에 있으면 "태그·클래스가 똑같은 칸 중 몇 번째" 로 적어 둔다(같은 화면을 다시 그리면 순서는 같다)
    function focusMark() {
      var a = document.activeElement;
      if (!a || a === document.body || !root.contains(a)) return null;
      var m = { tag: a.tagName, cls: a.className };
      m.n = sameKind(m).indexOf(a);
      return m;
    }
    function sameKind(m) { return Array.prototype.filter.call(root.getElementsByTagName(m.tag), function (el) { return el.className === m.cls; }); }
    function folderBar(page) {
      // 시안 G-05: 작은 muted 한 줄 + 오른쪽 작업 시작 단추. 목록은 [바꾸기]·[고르기] 를 눌러야 펼친다(폴더 없이 작업 시작을 누를 때도 펼침).
      var bar = h('span', { class: 'folder-bar', title: draft.cwd || null },
        !draft.cwd && recent === null ? Loading({ legacy: 'k', inline: true, text: '작업 폴더를 불러오는 중이에요.' }) : h('span', { class: 'k', text: draft.cwd ? '작업 폴더는 이 프로젝트로 자동으로 정해져요.' : '작업 폴더를 골라 주세요.' }),
        Button({ variant: 'secondary', size: 'sm', legacy: isPostTheme() ? 'po-folderbtn' : 'textbtn', attrs: { id: isPostTheme() ? 'folder-toggle' : null, 'data-folder-toggle': '', 'aria-expanded': String(picking) }, text: picking ? '닫기' : (draft.cwd ? '바꾸기' : '고르기'), onClick: function () { picking = !picking; draw(); } }));
      if (!picking) return bar;
      var box = h('div', { class: 'folder-pick' });
      (recent || []).forEach(function (f) {
        var nm = baseName(f.path) || f.path;
        box.appendChild(RowButton({ legacy: 'folder-opt proj', selected: f.path === draft.cwd, onClick: function () { useFolder(f.path); }, children: [
          h('span', { class: 'pi', 'aria-hidden': 'true', text: nm.replace(/[^A-Za-z0-9가-힣]/g, '').slice(0, 2).toUpperCase() || '··' }),
          h('span', { class: 'pn' }, h('b', { text: nm }), h('small', { class: 'mono', title: isPostTheme() ? f.path : null, text: f.path }),  // Post 는 경로를 두 줄로 자른다(theme-post.css)
            f.ready === 'yes' && f.formsMissing === 'yes' ? h('small', { class: 'forms-hint', 'data-forms-missing': '1', title: BL.FORMS_MISSING_TEXT, text: BL.FORMS_MISSING_SHORT }) : null),
          (function () { var c = readyChip(f); return h('span', { class: ('chip2 ' + c.cls).trim(), 'data-ready': f.ready || 'unknown', text: c.text }); })()] }));
      });
      if (recent && !recent.length) box.appendChild(EmptyState({ legacy: 'note-muted', text: '최근에 쓴 폴더가 없어요. 아래에 경로를 적어 주세요.' }));
      box.appendChild(withKids(Button({ variant: 'secondary', legacy: 'folder-opt proj add', attrs: { id: 'folder-browse' }, disabled: browseBusy, onClick: browseFolder }),  // 시안 G-02: 점선 "다른 폴더 찾아보기" 줄
        h('span', { class: 'pi', 'aria-hidden': 'true', text: '+' }), h('span', { class: 'pn' }, h('span', { text: browseBusy ? '창 여는 중' : '다른 폴더 찾아보기' }))));
      box.appendChild(h('label', { for: 'custom', class: 'field-label', text: '다른 폴더 경로' }));
      box.appendChild(h('div', { class: 'inline-row' },
        withOn(Input({ legacy: 'input', value: custom, placeholder: 'C:\\Work\\project  또는  /Users/me/project', attrs: { id: 'custom', autocomplete: 'off' }, onInput: function (e) { custom = e.target.value; } }), 'keydown', function (e) { if (e.key === 'Enter' && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); validateCustom(); } }),
        Button({ variant: 'secondary', size: 'sm', legacy: 'pill line sm', disabled: customBusy, text: customBusy ? '확인 중' : '사용하기', onClick: validateCustom })));
      if (browseBusy) box.appendChild(h('p', { class: 'note-muted', role: 'status', text: '폴더 선택 창을 열었어요. 창이 보이지 않으면 작업 표시줄을 확인해 주세요. 고르면 이 화면에 자동으로 적용돼요.' }));
      box.appendChild(h('p', { class: 'note-attn', role: alertRole(), 'data-alert': '1', text: customMsg, hidden: !customMsg }));
      page.appendChild(box);
      return bar;
    }
    // 종류 버튼은 입력칸에 문장을 미리 넣고, 갈래가 있는 종류는 그 갈래로 시작하겠다고 정해 둔다(분석 결과보다 먼저 고른 사람의 선택).
    function pickKind(i) {
      var prev = KINDS[draft.kind], k = KINDS[i], same = draft.kind === i;
      var prefilled = !draft.text.trim() || (prev && draft.text.trim() === prev[3].trim());
      draft.kind = same ? -1 : i; draft.insist = false;
      if (prefilled) draft.text = same ? '' : k[3];
      draw();
      var f = document.getElementById('brief');
      if (f) { f.focus(); try { f.setSelectionRange(f.value.length, f.value.length); } catch (e) { console.debug('커서 위치를 되돌리지 못했습니다', e); } }
    }
    function kindFlow() { var k = KINDS[draft.kind]; return k ? k[2] : ''; }
    var KIND_ICONS = ['doc', 'route', 'doc', 'rows', 'shield', 'wrench', 'warn', 'wrench', 'help'];  // Post 종류 카드의 아이콘 칩(KINDS 앞쪽 아홉 개 순서)
    /* post 이면 Post 배치(시안 new): 입력 판 → 종류 격자 + 오른쪽 순서 판. 같은 부분(요소)을 순서만 다르게 붙인다. 아니면 예전 순서 그대로. */
    function drawWrite(panel, post) {
      var parts = [];  // [자리, 요소]: 예전 순서대로 쌓아 두었다가 아래에서 테마에 맞게 붙인다
      function put(slot, el) { if (el) parts.push([slot, el]); }
      function kindBtn(k, i) {
        var hint = BL.kindHint(k[2], ready);  // 판정 대상이 아니거나 확인 못 하면 null 이라 예전 그대로
        return RowButton({ legacy: 'kind' + (hint ? ' ' + hint.tone : ''), attrs: { 'data-kind': k[0] }, selected: draft.kind === i, onClick: function () { pickKind(i); }, children: [
          post ? h('span', { class: 'kind-ic', 'aria-hidden': 'true' }, icon(KIND_ICONS[i] || 'doc', 18)) : null,
          h('b', { text: k[0] }), h('small', { text: k[1] }), hint ? h('small', { class: 'khint', 'data-hint': k[2], text: hint.text }) : null] });
      }
      // 시안 G-05 의 아홉 개만 칸으로 두고, 나머지(설정하기·표준 기능)는 단추 줄 아래 한 줄에 둔다(칸 줄 수가 시안과 같게)
      put('kinds', h('div', { class: 'kinds', role: 'group', 'aria-label': '하고 싶은 일의 종류' }, KINDS.slice(0, KINDS_GRID).map(function (k, i) { return kindBtn(k, i); })));
      // 개발하기를 눌렀는데 Spec 있는 건이 없다고 확실하면 분석 전에 바로 알린다.
      if (kindFlow() === 'dev' && BL.devBlock('dev', ready)) {
        var specIdx = KINDS.map(function (k) { return k[2]; }).indexOf('spec');
        put('devask', ui.askCard({
          id: 'dev-nospec', label: '개발 시작 확인',
          lead: ['Spec 있는 개발 건이 아직 없어요. 개발은 ', h('b', { text: '개발 Spec' }), ' 이 승인돼 있어야 시작할 수 있어요.'],
          block: draft.insist ? BL.devBlock('dev', ready) : '',
          switchText: '개발 Spec 으로 바꾸기 (추천)', keepText: '그래도 개발하기',
          onSwitch: function () { pickKind(specIdx); }, onKeep: function () { draft.insist = true; draw(); }
        }));
      }
      put('label', post ? null : h('label', { for: 'brief', class: 'field-label', text: '하고 싶은 일을 한두 줄로' }));
      // 입력칸은 첨부(고르기·붙여 넣기·끌어 놓기)를 함께 받는 attach.js 입력칸이다. 다시 그리기 전의 첨부와 글을 새 칸으로 옮긴다.
      var kept = newComp ? newComp.keep() : [], keptNote = newComp ? newComp.keptNote() : '';
      newComp =window.BHAttach.composer(h, { id: 'brief', cls: 'textarea', inner: post, rows: '3', plain: true, dedupe: post, label: post ? '하고 싶은 일을 한두 줄로' : null, required: true, placeholder: '예: 구매요청을 올리면 팀장에게 승인 메일이 가면 좋겠어  (/ 로 스킬, @ 로 파일)',
        onInput: function (v) { draft.text = v; attachMsg = ''; said.attach = said.terr = ''; if (textErr) { textErr = false; var m = root.querySelector('[data-terr]'); if (m) m.hidden = true; newComp.field.removeAttribute('aria-invalid'); newComp.field.removeAttribute('aria-describedby'); } } });
      newComp.restore(kept, draft.text, keptNote);
      var brief = newComp.field;
      if (textErr) { brief.setAttribute('aria-invalid', 'true'); brief.setAttribute('aria-describedby', 'brief-err'); }
      // Post: 목록에서 고른 파일은 입력칸의 @경로 로 들어가고, 칸 아래에 칩(빼기 ×)으로도 보인다. 글에서 @경로 를 지우면 칩도 사라진다.
      var refRow = h('div', { class: 'ref-chips', 'data-ref-chips': '1', hidden: true });
      function mentionOf(p) { return /\s/.test(p) ? '@' + MENTION_QUOTE + p + MENTION_QUOTE : '@' + p; }
      function paintRefs() {
        draft.refs = (draft.refs || []).filter(function (p) { return draft.text.indexOf(mentionOf(p)) >= 0; });
        clear(refRow);
        draft.refs.forEach(function (p) {
          refRow.appendChild(h('span', { class: 'ref-chip' }, h('span', { class: 'nm', text: p }),
            IconButton({ icon: 'close', label: '빼기', size: 32, legacy: 'ref-x', attrs: { 'aria-label': '빼기: ' + p, title: '빼기: ' + p }, onClick: function () {
              var m = mentionOf(p), at = draft.text.indexOf(m);
              if (at >= 0) { var end = at + m.length; if (draft.text.charAt(end) === ' ') end++; setFieldValue(brief, draft.text.slice(0, at) + draft.text.slice(end), at); }
              paintRefs();
            } })));
        });
        refRow.hidden = !draft.refs.length;
      }
      brief.addEventListener('input', function () { if (post) paintRefs(); });
      briefAssist = withAssist(brief, function () { return draft.cwd; }, { filePopup: true, inline: true, onFile: function (p) { draft.refs = draft.refs || []; if (draft.refs.indexOf(p) < 0) draft.refs.push(p); setTimeout(paintRefs, 0); } });
      put('brief', briefAssist.wrap);
      if (post) { paintRefs(); put('refchips', refRow); }
      put('attachchips', newComp.chips);
      if (!post) newComp.bindDrop(panel);  // Post 는 아래 draw 에서 화면 전체(제목 포함)에 붙인다
      put('terr', h('p', { id: 'brief-err', class: 'note-attn', 'data-terr': '1', role: alertRole(), 'data-alert': '1', text: TERR, hidden: !textErr }));
      // 참고 파일 점선 칸(작업 폴더 파일 목록을 여는 단추): Post 는 시안 글자, Sauce 는 예전 글자. 둘 다 "작업 폴더에서 고르기" 임을 먼저 말한다.
      var refText = post ? '작업 폴더에서 고르기 (회의록 · 고객 메일 · 기존 양식)' : '작업 폴더에서 고르기: 참고 파일(회의록 · 고객 메일 · 기존 양식)은 여기를 눌러 골라 넣으세요';
      var refBox = RowButton({ legacy: 'refbox', attrs: { 'data-ref-pick': '1', 'aria-label': '작업 폴더에서 참고 파일 고르기', title: '작업 폴더의 파일 목록을 열어 참고 파일을 골라요. 내 컴퓨터의 그림·PDF 는 옆의 첨부 버튼으로 붙여요.' },
        onClick: function () { briefAssist.toggleFiles(); }, children: [post ? icon('clip', 16) : null, refText] });
      refBox.addEventListener('mousedown', function (e) { e.preventDefault(); });  // 입력칸의 초점을 뺏지 않는다(초점이 빠지면 목록이 닫혀 누른 뒤 @ 만 남는다)
      put('ref', refBox);
      // 그림·PDF 첨부(내 컴퓨터에서): 고르기 단추 + 한 줄 안내. Post 는 단추 줄에, Sauce 는 점선 칸 아래 한 줄에 둔다.
      var attachHint = h('p', { class: 'attach-hint note-muted', 'data-attach-hint': '1', text: ATTACH_HINT });
      put('attachpick', post ? newComp.pick : null);
      put('attachhint', post ? attachHint : h('div', { class: 'attach-line' }, newComp.pick, attachHint));
      put('attachmsg', h('p', { class: 'note-attn', 'data-attach-msg': '1', role: alertRole(), 'data-alert': '1', text: attachMsg, hidden: !attachMsg }));
      put('flowlabel', post ? null : h('span', { class: 'eb', text: '진행 순서' }));
      put('preview', preview.el);
      var k = KINDS[draft.kind];
      preview.update({ cwd: draft.cwd, flowId: kindFlow(), note: !k ? '어떤 순서로 할지는 AI가 요청을 읽은 다음 알려 줘요. 위에서 종류를 고르면 그 순서를 미리 볼 수 있어요.' : !k[2] && !k[3] ? 'AI가 요청을 읽고 어떤 순서로 할지 정해 줘요.' : '이 종류는 정해진 순서 없이 그 도구 스킬로 바로 시작해요.' });
      var folderLine = folderBar({ appendChild: function (el) { put('pick', el); } });  // 폴더 고르기 목록은 열렸을 때만 붙는다
      put('warn', folderWarn.el);
      folderWarn.update(draft.cwd, window.BHLogic.workingSessions(draft.cwd, Array.from(sessions.values())).length > 0, useFolder);
      modelChoice(); effortChoice(); permissionChoice();
      var startBtn = Button({ variant: 'primary', legacy: 'pill dark big', icon: post ? 'send' : null, text: '작업 시작하기', onClick: begin });
      put('bottom', post ? null : h('div', { class: 'bottom' }, folderLine, h('span', { class: 'sp' }), startBtn));
      if (KINDS.length > KINDS_GRID) put('more', h('div', { class: 'kinds-more', role: 'group', 'aria-label': '그 밖의 종류' }, h('span', { class: 'lm', text: '그 밖의 종류' }),
        KINDS.slice(KINDS_GRID).map(function (k, j) { var i = KINDS_GRID + j; return Option({ legacy: 'chip', size: 'sm', attrs: { 'data-kind': k[0], title: k[1] }, selected: draft.kind === i, text: k[0], onClick: function () { pickKind(i); } }); })));
      var adv = h('details', { class: 'more', open: advOpen, onToggle: function (e) { advOpen = e.target.open; } }, h('summary', { text: '고급 설정 (모델 · 생각 깊이 · 권한)' }));
      adv.appendChild(h('div', { class: 'field-pair' },
        h('div', { class: 'field' },
          h('label', { for: 'model', class: 'field-label', text: '모델' }),
          isPostTheme() ? comboBox({ id: 'new-model', selectId: 'model', value: draft.modelCustom ? CUSTOM_MODEL : draft.model,
            options: modelOptions().map(function (o) { return { value: o.value, text: o.label }; }).concat([{ value: CUSTOM_MODEL, text: '정식 이름 직접 입력' }]),
            ariaLabel: '모델', onChange: function (v) {
              if (v === CUSTOM_MODEL) { draft.modelCustom = true; modelErr = false; }
              else { draft.modelCustom = false; draft.model = v; window.BH.write('bh-model', draft.model); }
              draw();
            } })
          : Select({ legacy: 'input', attrs: { id: 'model' }, onChange: function (e) {  // Sauce: main 의 기본 select 그대로(R-SAUCE-1)
            if (e.target.value === CUSTOM_MODEL) { draft.modelCustom = true; modelErr = false; }
            else { draft.modelCustom = false; draft.model = e.target.value; window.BH.write('bh-model', draft.model); }
            draw();
          },
          options: modelOptions().map(function (o) { return { value: o.value, label: o.label }; })
            .concat([{ value: CUSTOM_MODEL, label: '정식 이름 직접 입력' }]), value: draft.modelCustom ? CUSTOM_MODEL : draft.model })),
        h('div', { class: 'field' },
          h('label', { for: 'effort', class: 'field-label', text: '에포트' }),
          isPostTheme() ? comboBox({ id: 'new-effort', selectId: 'effort', value: draft.effort,
            options: effortOptions().map(function (o) { return { value: o.value, text: effortLabel(o) }; }),
            ariaLabel: '에포트', onChange: function (v) { draft.effort = v; window.BH.write('bh-effort', draft.effort); } })
          : Select({ legacy: 'input', attrs: { id: 'effort' }, onChange: function (e) { draft.effort = e.target.value; window.BH.write('bh-effort', draft.effort); },
            options: effortOptions().map(function (o) { return { value: o.value, label: effortLabel(o) }; }), value: draft.effort }))));
      if (draft.modelCustom) {
        adv.appendChild(h('label', { for: 'model-custom', class: 'field-label', text: '모델 정식 이름' }));
        adv.appendChild(Input({ legacy: 'input', value: draft.customName, placeholder: '예: claude-opus-4-1', required: true, attrs: { id: 'model-custom', autocomplete: 'off', spellcheck: 'false', 'aria-invalid': modelErr ? 'true' : null, 'aria-describedby': modelErr ? 'model-err' : null },
          onInput: function (e) { draft.customName = e.target.value; modelErr = false; said.merr = ''; e.target.removeAttribute('aria-invalid'); e.target.removeAttribute('aria-describedby'); var m = root.querySelector('[data-merr]'); if (m) m.hidden = true; if (customOk()) window.BH.write('bh-model', draft.customName.trim()); } }));
        adv.appendChild(h('p', { id: 'model-err', class: 'note-attn', 'data-merr': '1', role: alertRole(), 'data-alert': '1', text: MERR, hidden: !modelErr }));
      }
      adv.appendChild(h('div', { class: 'field-pair' },
        h('div', { class: 'field' },
          h('label', { for: 'permission', class: 'field-label', text: '권한 모드' }),
          isPostTheme() ? comboBox({ id: 'new-permission', selectId: 'permission', value: draft.permission,
            options: permissionOptions().map(function (o) { return { value: o.value, text: o.label }; }),
            ariaLabel: '권한 모드', onChange: function (v) { draft.permission = v; window.BH.write('bh-permission', draft.permission); } })
          : Select({ legacy: 'input', attrs: { id: 'permission' }, onChange: function (e) { draft.permission = e.target.value; window.BH.write('bh-permission', draft.permission); },
            options: permissionOptions().map(function (o) { return { value: o.value, label: o.label }; }), value: draft.permission }))));
      adv.appendChild(h('p', { class: 'note-muted', text: '요청을 살펴볼 때와 작업을 진행할 때 같은 모델과 에포트(생각의 깊이)를 써요. 권한 모드는 작업을 진행하는 Claude Code 세션에만 적용돼요.' }));
      put('adv', adv);
      if (startedId !== null) put('started', h('div', { class: 'started', role: 'status' }, h('span', { text: '이전 작업을 시작했어요.' }), link(startedId ? '/s/' + encodeURIComponent(startedId) : '/', { text: '작업 화면으로 이동' })));
      if (!post) { parts.forEach(function (p) { panel.appendChild(p[1]); }); return; }
      function slot(n) { return parts.filter(function (p) { return p[0] === n; }).map(function (p) { return p[1]; }); }
      // Post(시안 new): 큰 입력 판(입력 · 참고 파일 점선 칸 · 빨간 작업 시작) → 종류 카드 격자 + 오른쪽 순서 판(작업 폴더 · 고급 설정)
      /* 입력 판 아래(2026-12-01 사용자 지적, C-SESS-6 · 7 적용): 힌트 한 줄 → 버튼 줄. 버튼은 같은 크기(md 40)로 오른쪽 끝에 모으고
         주 버튼(작업 시작하기)이 맨 오른쪽이다. 버튼을 설명하는 힌트는 버튼 줄 위, 입력 판 글 시작선에서 시작한다 */
      var refBtn = Button({ variant: 'secondary', icon: 'folder', legacy: 'po-refbtn', text: '작업 폴더에서 고르기',
        attrs: { 'data-ref-pick': '1', title: '작업 폴더의 파일 목록을 열어 회의록 · 고객 메일 · 기존 양식 같은 참고 파일을 골라요.' }, onClick: function () { briefAssist.toggleFiles(); } });
      refBtn.addEventListener('mousedown', function (e) { e.preventDefault(); });  // 입력칸의 초점을 뺏지 않는다(초점이 빠지면 목록이 닫혀 누른 뒤 @ 만 남는다)
      var attachBtn = Button({ variant: 'secondary', icon: 'clip', legacy: 'po-attachbtn', text: '첨부하기',
        attrs: { 'aria-label': '이미지나 PDF 붙이기', title: '내 컴퓨터의 그림 · PDF 붙이기 (붙여 넣기 · 끌어 놓기도 돼요)' }, onClick: function () { if (fileIn) fileIn.click(); } });
      var fileIn = newComp.pick.querySelector('input[type="file"]');  // 첨부 부품의 숨은 파일 칸(고른 파일은 그 부품이 받아 칩으로 그린다)
      var goBtn = Button({ variant: 'primary', icon: 'send', legacy: 'po-startbtn', text: '작업 시작하기', onClick: begin });
      panel.appendChild(h('div', { class: 'light po-launch' }, slot('brief'), slot('refchips'), slot('attachchips'), slot('terr'),
        h('div', { class: 'po-compfoot' },
          h('p', { class: 'po-comphint', 'data-attach-hint': '1', text: '회의록 · 고객 메일 · 기존 양식은 작업 폴더에서 고르고, 내 컴퓨터의 그림(png · jpg · gif · webp)과 PDF 는 첨부해요. 붙여 넣기 · 끌어 놓기도 돼요.' }),
          slot('attachmsg'),
          ButtonGroup({ legacy: 'po-compacts', children: [refBtn, attachBtn, goBtn] }), fileIn)));
      panel.appendChild(h('div', { class: 'po-ngrid' },
        h('div', { class: 'po-nleft' }, slot('devask'), slot('kinds'), slot('more')),
        h('aside', { class: 'light po-flow' }, h('h2', { class: 'po-fh', text: '진행 순서' }), slot('preview'),
          h('div', { class: 'po-folder' }, icon('folder', 16), folderLine), slot('pick'), slot('warn'), slot('adv'), slot('started'))));
    }
    function drawAnalyzing(panel) {
      panel.appendChild(h('p', { class: 'quiet', text: '필요한 자료를 고르면 확인을 요청할게요.' }));
      panel.appendChild(h('div', { class: 'progress', role: 'status', 'aria-label': '분석 중' }, h('i')));
      panel.appendChild(ButtonGroup({ legacy: 'acts', children: [Button({ variant: 'secondary', size: 'sm', legacy: 'pill line sm', text: '요청 고치기', onClick: function () { clearTimeout(pollTimer); aid = null; step = 'write'; history.replaceState(null, '', '/new'); draw(); } })] }));
    }
    function drawFailed(panel) {
      var post = isPostTheme();  // Post: 확인 못 함은 ? 보라 점선(막힘 카드와 같은 부품)
      panel.appendChild(h('div', { class: post ? 'bad q unsure' : 'bad' }, h('span', { class: post ? 'tagx unk' : 'tagx', text: post ? '? 확인 못 함' : '확인 못 함' }), UI.Title({ legacy: 'bt', text: post && errNet ? '콘솔 서버에 연결하지 못했어요' : 'Claude Code가 요청을 살펴보지 못했어요' }), h('span', { class: 'sm', text: err || '알 수 없는 오류예요.' })));
      panel.appendChild(ButtonGroup({ legacy: 'acts end', children: [
        Button({ variant: 'secondary', legacy: 'pill line', text: '요청 고치기', onClick: function () { step = 'write'; history.replaceState(null, '', '/new'); draw(); } }),
        Button({ variant: 'primary', legacy: 'pill dark', text: '다시 시도하기', onClick: begin })] }));
    }
    function drawReview(panel) {
      var msgs = h('div', { class: 'msgs' });
      if (draft.text.trim()) msgs.appendChild(h('div', { class: 'me', text: draft.text.trim() }));
      if (newComp && newComp.count()) msgs.appendChild(window.BHAttach.chatChips(h, newComp.meta()));  // 붙인 그림·PDF 는 시작할 때 첫 요청과 함께 간다
      // 시안 G-06: 이해한 글과 갈래 설명(chooser.line)이 AI 말 한 줄로 이어진다
      msgs.appendChild(h('div', { class: 'ai' }, h('span', { class: 'eb', text: 'AI' }), res().understood || '', chooser.line));
      panel.appendChild(msgs);
      panel.appendChild(chooser.el);
      var kd = KINDS[draft.kind];
      chooser.update({ cwd: draft.cwd, found: res().flow, selected: effectiveFlow(), userPicked: draft.flowUser || (!!draft.kindFlowId && !kindConflict()),
        kindFlowId: draft.kindFlowId, kindName: kd && kd[2] === draft.kindFlowId ? '그래도 ' + kd[0] : '', ready: ready, insist: draft.insist,
        onPick: function (fid) { draft.flowId = fid; draft.flowUser = true; draw(); schedulePreview(); }, onKeep: keepKind });

      // AI가 읽을 자료: 이름 + 오른쪽 한 줄(AI가 고른 까닭, 없으면 있는 폴더), 줄마다 체크
      /* Post(2026-12-02 사용자 지시, 새 작업 확인 화면 규칙 적용): 칸 이름 h2 16/600 위 · 내용 아래(이름과 내용 12). 자료 줄은
         [체크 24] [파일 이름 14/600 위 · 고른 까닭 14/400 아래 한 단] 두 칸, 줄마다 상자 대신 구분선 1px + 위아래 12, 글 시작선 하나.
         Sauce 는 종전(왼쪽 이름 · 오른쪽 까닭 한 줄) 그대로다. */
      var post = isPostTheme();
      function pickBody(name, why) {
        return h('span', { class: 'po-rv-pk' }, h('span', { class: 'po-rv-pn', text: name }), why ? h('span', { class: 'po-rv-pw', text: why }) : null);
      }
      var cands = candidates(), cp = cands.map(function (c) { return c.path; });
      var sec = h('div', { class: post ? 'lt po-rv-sec' : 'lt' });
      sec.appendChild(post ? h('h2', { class: 'po-rv-h', text: 'AI가 읽을 자료' }) : h('span', { class: 'eb', text: 'AI가 읽을 자료' }));
      var plist = post ? h('div', { class: 'po-rv-list' }) : sec;
      cands.forEach(function (c) {
        var on = draft.picked.indexOf(c.path) >= 0, dir = c.path.indexOf('/') >= 0 ? c.path.slice(0, c.path.lastIndexOf('/')) : '';
        var box = h('input', { type: 'checkbox', checked: on, 'aria-label': baseName(c.path) + ' 읽기', onChange: function () { togglePath(c.path); } });
        if (post) plist.appendChild(h('label', { class: 'pickrow po-rv-row', title: c.path }, box, pickBody(baseName(c.path), c.reason || dir || '작업 폴더')));
        else sec.appendChild(h('label', { class: 'srow2 pickrow', title: c.path },
          h('span', { class: 'lm' }, box, baseName(c.path)),
          h('span', { text: c.reason || dir || '작업 폴더' })));
      });
      (res().excluded || []).forEach(function (x) {
        if (post) plist.appendChild(h('div', { class: 'po-rv-row po-rv-off', title: String(x.path) }, h('span', { class: 'po-rv-gap', 'aria-hidden': 'true' }), pickBody('제외됨 · ' + baseName(String(x.path)), String(x.reason || ''))));
        else sec.appendChild(h('div', { class: 'srow2' }, h('span', { class: 'lm', title: String(x.path), text: '제외됨 · ' + baseName(String(x.path)) }), h('span', { text: String(x.reason || '') })));
      });
      if (!cands.length) plist.appendChild(EmptyState({ legacy: 'empty-line', text: '이 폴더에서 관련 자료를 찾지 못했어요. 직접 고르거나 그대로 진행할 수 있어요.' }));
      draft.picked.filter(function (p) { return cp.indexOf(p) < 0; }).forEach(function (p) {
        var x = IconButton({ icon: 'close', label: '빼기', size: 32, legacy: 'iconbtn', attrs: { 'data-extra-x': '1', 'aria-label': p + ' 빼기', title: p + ' 빼기' }, onClick: function () { dropExtra(p); } });
        if (post) plist.appendChild(h('div', { class: 'po-rv-row', title: p }, h('span', { class: 'po-rv-gap', 'aria-hidden': 'true' }), pickBody('직접 추가 · ' + baseName(p), dir0(p)), x));
        else sec.appendChild(h('div', { class: 'srow2' }, h('span', { class: 'lm', title: p, text: '직접 추가 · ' + baseName(p) }), x));
      });
      function dir0(p) { return p.indexOf('/') >= 0 ? p.slice(0, p.lastIndexOf('/')) : '작업 폴더'; }
      if (post) sec.appendChild(plist);
      sec.appendChild(ButtonGroup({ legacy: post ? 'po-rv-more' : 'srow2 more-row', children: [Button({ variant: 'secondary', size: 'sm', legacy: post ? '' : 'textbtn', attrs: { 'data-more-paths': '1', 'aria-expanded': String(browsing) }, text: browsing ? '폴더 닫기' : '다른 자료 직접 고르기', onClick: function () { browsing = !browsing; if (browsing) loadFs(); else draw(); } })] }));
      if (browsing) sec.appendChild(drawBrowser());

      // AI가 물어볼 것: 항목 | 값 줄. 값 자리에서 미리 고르거나 적을 수 있다
      /* Post: 칸 이름 h2 위 → 힌트(이름 바로 아래 8) → 질문마다 [질문 14/600 위 · 보기 아래 한 단]. 보기는 긴 문장이라 칸 폭 세로 목록(왼쪽 정렬),
         「직접 쓰기」 는 보조 sm 32 보기 목록 아래 오른쪽 끝. 질문 사이 구분선 1px + 위아래 12. 「그 밖에 알아 둘 것」 도 이름 위 · 글 칸 아래 */
      var qsec = post
        ? h('div', { class: 'lt po-rv-sec' }, h('div', { class: 'po-rv-hd' }, h('h2', { class: 'po-rv-h', text: 'AI가 물어볼 것' }), h('p', { class: 'po-rv-hint', text: '미리 알려 주면 시작한 뒤 다시 묻지 않아요.' })))
        : h('div', { class: 'lt' }, h('span', { class: 'eb', text: 'AI가 물어볼 것 (미리 알려 줘도 돼요)' }));
      var qlist = post ? h('div', { class: 'po-rv-list' }) : qsec;
      extraQs().forEach(function (q, i) {
        var id = 'xq' + i, opts = (q.options || []).map(function (o) { return typeof o === 'string' ? o : o.label; });
        var right = h(post ? 'div' : 'span', { class: post ? 'po-rv-opts' : 'qval' });
        opts.forEach(function (o, k) {
          if (k && !isPostTheme()) right.appendChild(document.createTextNode(' · '));  // Sauce 는 글자 단추 사이 점, Cozy 는 버튼이라 간격(.qval gap)으로
          right.appendChild(Option({ legacy: post ? 'po-rv-opt' : 'textbtn qo', size: post ? 'md' : 'sm', selected: draft.answers[q.question] === o, text: o, onClick: function () { draft.answers[q.question] = draft.answers[q.question] === o ? '' : o; draw(); schedulePreview(); } }));
        });
        var typed = draft.answers[q.question] && opts.indexOf(draft.answers[q.question]) < 0;
        if (!opts.length || typed || customQ[q.question]) {
          right.appendChild(Input({ legacy: 'qin', value: draft.answers[q.question] || '', placeholder: opts.length ? '직접 입력' : '몰라도 괜찮아요. 비워 두면 Claude Code가 다시 물어요.', label: q.question, attrs: { id: id, autocomplete: 'off' },
            onInput: function (e) { draft.answers[q.question] = e.target.value; schedulePreview(); }, onChange: function () { if (opts.length) draw(); } }));
        } else {
          if (!isPostTheme()) right.appendChild(document.createTextNode(' · '));
          right.appendChild(Button({ variant: 'secondary', size: 'sm', legacy: post ? 'po-rv-own' : 'textbtn', text: '직접 쓰기', onClick: function () { customQ[q.question] = true; draw(); var f = document.getElementById(id); if (f) f.focus(); } }));
        }
        if (post) qlist.appendChild(h('div', { class: 'po-rv-q', role: 'group', 'aria-label': q.question }, h('label', { class: 'po-rv-qt', for: id, text: q.question }), right));
        else qsec.appendChild(h('div', { class: 'srow2 qrow' }, h('label', { class: 'lm', for: id, text: q.question }), right));
      });
      var noteBox = Textarea({ legacy: post ? 'po-rv-note' : 'qin note', attrs: { id: 'note', rows: post ? '3' : '1' }, value: draft.note, placeholder: '선택 사항', onInput: function (e) { draft.note = e.target.value; schedulePreview(); } });
      if (post) {
        qlist.appendChild(h('div', { class: 'po-rv-q' }, h('label', { class: 'po-rv-qt', for: 'note', text: '그 밖에 알아 둘 것' }), noteBox));
        qsec.appendChild(qlist);
      } else qsec.appendChild(h('div', { class: 'srow2 qrow' }, h('label', { class: 'lm', for: 'note', text: '그 밖에 알아 둘 것' }), noteBox));
      panel.appendChild(h('div', { class: 'grid3' }, sec, qsec));

      panel.appendChild(chooser.grid);

      if (startedId === null) {
        if (startErr) panel.appendChild(h('p', { class: 'note-attn', role: alertRole(), 'data-alert': '1', text: startErr }));
        panel.appendChild(h('div', { class: 'acts end' }, chooser.tail,
          startBlock() ? h('span', { class: 'note-attn', role: 'status', text: startBlock() }) : null,
          ButtonGroup({ children: [Button({ variant: 'secondary', legacy: 'pill line', text: '다른 걸로 하기', onClick: function () {
            clearTimeout(pollTimer); step = 'write'; aid = null; history.replaceState(null, '', '/new');
            var why = isPostTheme() ? startFolderWhy : ''; startFolderWhy = '';
            if (why) { picking = true; customMsg = '고른 작업 폴더를 쓸 수 없어요: ' + why + ' 다른 폴더를 골라 주세요.'; }  // 폴더 탓으로 못 시작했으면 바로 폴더 고르기로
            draw(); if (why) showBlock('#custom');
          } }),
          Button({ variant: 'primary', legacy: 'pill dark big', attrs: { id: 'start-go', 'aria-disabled': startBlock() ? 'true' : null }, disabled: starting, text: starting ? '시작하는 중' : '이대로 시작하기', onClick: function () { if (startBlock()) focusChooser(); else start(); } })] })));
      } else {
        panel.appendChild(h('div', { class: 'started', role: 'status' }, h('span', { text: '작업을 시작했어요.' }), link(startedId ? '/s/' + encodeURIComponent(startedId) : '/', { text: '작업 화면으로 이동' })));
      }
      panel.appendChild(h('details', { class: 'more', open: previewOpen, onToggle: function (e) { previewOpen = e.target.open; if (previewOpen) schedulePreview(); } }, h('summary', { text: '세션에 보낼 내용 보기' }),
        h('pre', { class: 'box', 'data-preview': '1', text: previewText || '불러오는 중이에요.' })  /* ui-allow R-FEEDBACK-1: <pre> 미리보기 칸의 본문 자리라 컴포넌트를 끼울 수 없다 */));
    }
    function drawBrowser() {
      var box = h('div', { class: 'browser' });
      var root0 = baseName(draft.cwd) || draft.cwd;
      box.appendChild(h('div', { class: 'browser-bar' },
        dir ? IconButton({ icon: 'back', label: '상위 폴더', size: 32, legacy: 'iconbtn', onClick: function () { dir = dir.indexOf('/') >= 0 ? dir.slice(0, dir.lastIndexOf('/')) : ''; loadFs(); } }) : null,
        h('span', { text: root0 + (dir ? '/' + dir : '') })));
      if (fsRows === null) { box.appendChild(Loading({ legacy: 'msg', text: '불러오는 중이에요.' })); return box; }
      if (fsErr) box.appendChild(h('p', { class: 'msg', role: alertRole(), 'data-alert': '1', text: '폴더를 열지 못했어요: ' + fsErr }));
      var ul = h('ul');
      fsRows.forEach(function (r) {
        var name = r.name, isDir = /^(dir|directory|folder|d)$/i.test(String(r.kind || r.type || '')) || r.isDir === true, p = (dir ? dir + '/' : '') + name;
        if (isDir) ul.appendChild(h('li', null, withKids(Button({ variant: 'secondary', legacy: 'ent', icon: 'folder', onClick: function () { dir = p; loadFs(); } }), h('span', { class: 'nm', text: name }))));
        else ul.appendChild(h('li', null, h('label', { class: 'ent' }, h('input', { type: 'checkbox', checked: draft.picked.indexOf(p) >= 0, onChange: function () { togglePath(p); } }), h('span', { class: 'nm', text: name }), h('span', { class: 'sz', text: fmtSize(r.size) }))));
      });
      box.appendChild(ul);
      if (!fsRows.length && !fsErr) box.appendChild(EmptyState({ legacy: 'msg', text: '이 폴더에는 파일이 없어요.' }));
      return box;
    }

    // 주소에 분석 id 가 있으면 이어서 본다.
    var resume = new URLSearchParams(location.search).get('id');
    // Post: 쓰기 화면 밖(레일·여백)이나 다른 단계에 파일을 끌어 놓아도 브라우저가 파일을 열어 화면을 떠나지 않게 막고, 쓰기 화면이면 첨부로 받는다
    function fileDrag(e) { return !!(e.dataTransfer && Array.prototype.indexOf.call(e.dataTransfer.types || [], 'Files') >= 0); }
    function guardOver(e) { if (isPostTheme() && fileDrag(e)) e.preventDefault(); }
    function guardDrop(e) {
      if (!isPostTheme() || e.defaultPrevented || !fileDrag(e)) return;
      e.preventDefault();
      var files = Array.prototype.slice.call(e.dataTransfer.files || []);
      if (files.length && step === 'write' && newComp && !(intro && intro === draft.cwd)) newComp.add(files);
    }
    document.addEventListener('dragover', guardOver); document.addEventListener('drop', guardDrop);
    var kept0 = takeCarry('new', route.id);  // 테마를 바꿔 다시 만드는 중이면 앞 화면의 폴더 안내·실패·시작 오류를 이어 받는다
    if (kept0) {
      picking = !!kept0.picking; customMsg = kept0.customMsg || ''; startErr = kept0.startErr || ''; startFolderWhy = kept0.startFolderWhy || '';
      if (!resume && kept0.step === 'failed') { step = 'failed'; err = kept0.err || ''; errNet = !!kept0.errNet; }  // 주소에 분석 id 가 없는 실패(시작 요청 자체가 실패)는 서버에 남지 않는다
      advOpen = !!kept0.advOpen;
      if (kept0.intro) { intro = kept0.intro; introAdmin = kept0.introAdmin; introChecking = !!kept0.introChecking; if (introChecking) setTimeout(function () { if (alive && intro === kept0.intro) askIntro(kept0.intro); }, 0); }  // 프로젝트 준비 안내(관리자 확인 중이면 이어서 묻는다)
      if (kept0.beginPending && !resume) { kept0.claim(); step = 'analyzing'; beginReq = kept0.beginPending; watchBegin(beginReq, ++beginRun); }  // 분석 시작 요청이 가는 중에 바꿨다: 그 요청을 이어서 기다린다
      if (kept0.startPending) { kept0.claim(); starting = true; startReq = kept0.startPending; watchStart(startReq); }  // 작업 시작 요청이 가는 중에 바꿨다
      if (kept0.files && kept0.files.length) { newComp = window.BHAttach.composer(h, { id: 'brief', plain: true, dedupe: isPostTheme() }); newComp.restore(kept0.files, draft.text, ''); }  // 첨부도: 확인 화면에서 바꿔도 시작 때 함께 간다(쓰기 화면은 이 칸에서 옮겨 받는다)
    }
    if (resume) {
      aid = resume; step = 'analyzing'; draw();
      api('GET', '/api/new/' + encodeURIComponent(aid)).then(function (d) {
        if (isPostTheme() && (!alive || aid !== resume)) { if (alive) loadRecent(); return; }  // 그 사이 요청 고치기를 눌렀으면 이 답으로 확인 화면에 가지 않는다
        d = d || {};  // 빈 본문이어도 「살펴보는 중」 에 멈추지 않고 폴링으로 이어 간다
        data = d; if (d.cwd) draft.cwd = d.cwd; if (d.text && !draft.text) draft.text = d.text;
        var st = norm(d.status);
        if (st === 'ready') enterReview(); else if (st === 'failed') { step = 'failed'; err = d.error || d.message || '분석에 실패했어요.'; draw(); } else poll();
        loadRecent();
      }, function () { aid = null; step = 'write'; history.replaceState(null, '', '/new'); draw(); loadRecent(); loadModels(); });
    } else { draw(); loadRecent(); loadModels(); }
    return {
      title: function () { return '새 작업'; },
      keep: function () {
        var beginPending = step === 'analyzing' && !aid ? beginReq : null, startPending = starting ? startReq : null;
        return { claim: function () { handedOver = true; }, step: step, aid: aid, err: err, errNet: errNet, picking: picking, customMsg: customMsg, startErr: startErr, startFolderWhy: startFolderWhy, files: newComp ? newComp.keep() : null,
          advOpen: advOpen, intro: intro, introAdmin: introAdmin, introChecking: introChecking, beginPending: beginPending, startPending: startPending };
      },  // 테마를 바꿔 다시 만들 때 화면 상태(폴더 안내·실패·시작 오류)를 넘긴다
      destroy: function () { document.removeEventListener('dragover', guardOver); document.removeEventListener('drop', guardDrop); clearTimeout(sayClear); if (sayEl && sayEl.parentNode) sayEl.parentNode.removeChild(sayEl); sayEl = null; alive = false; clearTimeout(pollTimer); clearTimeout(recentTimer); clearTimeout(introTimer); clearTimeout(previewTimer); tools.destroy(); folderWarn.destroy(); chooser.destroy(); preview.destroy(); if (startedId !== null) draft = { text: '', cwd: draft.cwd, note: '', answers: {}, picked: null, extraPaths: [], kind: -1 }; }
    };
  }

  /* ---------- 설정 ---------- */
  /* 시안 19: 글자 크기 · 테마(#1013) · AI가 묻는 범위 · 알림(스위치 셋, 서버 notify.json) · 연결 상태 · 고급. 화면 밝기(다크 한 벌뿐)는 넣지 않았다. */
  function settingsView(root) {
    var alive = true, conn = { gh: '불러오는 중이에요', ver: '불러오는 중이에요', proj: '불러오는 중이에요' };
    // Post(2026-12-01 설정 화면 규칙 적용): 칸마다 이름(h2 16/600) 위 · 내용 아래 한 단, 내용 안 조각 사이 8px(힌트는 대상 바로 아래 8px, C-SESS-7).
    // Sauce 는 종전 모양(왼쪽 이름 · 오른쪽 내용, 내용은 div 하나로 감쌈) 그대로다. kids 는 배열, bare 면 Sauce 에서 감싸지 않는다(한 부품뿐인 칸).
    function set(label, kids, bare) {
      kids = (Array.isArray(kids) ? kids : [kids]).filter(Boolean);
      if (isPostTheme()) return h('div', { class: 'set po-set' }, h('h2', { class: 'po-set-h', text: label }), h('div', { class: 'sc' }, kids));
      return h('div', { class: 'set' }, h('span', { class: 'eb', text: label }), h('div', { class: 'sc' }, bare ? kids[0] : h('div', null, kids)));
    }
    // 이름 · 값 줄: Post 는 라벨(12/600 muted) 위 · 값(14/400) 아래(C-SESS-4 와 같은 꼴), Sauce 는 종전 한 줄(.srow2)
    function crow(k, v) {
      if (isPostTheme()) return h('div', { class: 'po-kv' }, h('span', { class: 'po-kv-k', text: k }), h('span', { class: 'po-kv-v', text: v }));
      return h('div', { class: 'srow2' }, h('span', { class: 'lm', text: k }), h('span', { text: v }));
    }
    function kvList(rows) { return isPostTheme() ? h('div', { class: 'po-kvlist' }, rows) : rows; }
    function cwdNow() { return (sortedSessions().filter(function (x) { return x.status !== 'ended'; })[0] || sortedSessions()[0] || {}).cwd; }
    var lastCwd;
    // 확인할 폴더는 세션 목록이 온 뒤에 정해진다. 목록이 오거나 첫 세션의 폴더가 바뀌면 다시 읽는다.
    function loadConn(first) {
      var cwd = cwdNow();
      if (first) api('GET', '/api/health').then(function (d) { conn.ver = d && d.version ? d.version + ' (이 콘솔이 실린 버전)' : '확인 못 함'; },
        function (e) { conn.ver = '확인 못 함 · ' + e.message; }).then(paintConn);
      if (!cwd && !loadedOnce) return;
      lastCwd = cwd || '';
      if (!cwd) { conn.gh = '확인 못 함 · 확인할 작업 폴더(세션)가 없어요'; conn.proj = '확인 못 함 · 확인할 작업 폴더(세션)가 없어요'; paintConn(); return; }
      ui.approvalsFor(cwd).then(function (r) {
        var d = r.ok ? r.data : null;
        conn.gh = !r.ok ? '확인 못 함 · ' + (r.error && r.error.message || '읽지 못했어요')
          : d && d.state === 'unknown' ? '확인 못 함 · ' + (d.reason || 'gh 로 읽지 못했어요')
          : d && d.state === 'no' && d.github === false ? 'GitHub 저장소가 아니에요(' + (d.reason || '원격이 GitHub 가 아니에요') + ')'  // 승인자가 아니라서 'no' 인 것과 다르다(github 가 false 일 때만)
          : d && d.loading ? '확인하는 중이에요' : '연결돼 있어요 (gh 로 PR 정보를 읽었어요)';
      }).then(paintConn);
      ui.flowsFor(cwd).then(function (r) {
        var c = r.ok && r.data && r.data.conditions && r.data.conditions['project-ready'], name = folderLabel(cwd);
        conn.proj = name + ' · ' + (!c ? '준비 여부 확인 못 함' : c.state === 'yes' ? '준비됨' : c.state === 'no' ? '준비 안 됨(templates/ · rules/ 없음)' : '준비 여부 확인 못 함');
      }).then(paintConn);
    }
    function paintConn() { if (alive) draw(); }
    // 한도 표시(#1039): 켜기는 바뀔 내용을 보여 주고 [바꾸기] 를 눌러야 settings.json 을 바꾼다. 끄기는 바로 원래대로.
    var limCfg = null, limErr = '', limAsk = false, limBusy = false, limNote = '';
    function loadLimits() {
      return api('GET', '/api/settings/limits').then(function (d) { limCfg = d; limErr = ''; },
        function (e) { limCfg = null; limErr = '한도 표시 상태를 읽지 못했어요 · ' + (e && e.message || ''); }).then(function () { if (alive) draw(); });
    }
    function saveLimits(on) {
      limBusy = true; limErr = ''; limNote = ''; draw();
      api('PUT', '/api/settings/limits', on ? { enabled: true, confirmed: true } : { enabled: false }).then(function (d) {
        limCfg = d; limAsk = false; limNote = d.note || (on ? (d.receivedAt ? '켰어요. 세션이 응답을 받을 때마다 헤더 한도가 새 값으로 바뀌어요.' : '켰어요. 세션이 다음 응답을 받으면 헤더에 한도가 떠요.') : '껐어요. settings.json 의 statusLine 을 켜기 전 그대로 돌려놨어요.');
      }, function (e) { limErr = (on ? '켜지 못했어요' : '끄지 못했어요') + ' · ' + (e && e.message || ''); }).then(function () { limBusy = false; if (alive) draw(); });
    }
    // Post: 위에 「바꾸는 파일 · 경로」 가 이미 있으니 서버 글의 같은 긴 경로는 「이 파일」 로 줄인다(390 에서 경로가 두 번 네 줄씩 접혔다)
    function limText(t) {
      var p = limCfg && limCfg.settingsPath;
      if (!t || !p || !isPostTheme()) return t;
      return t.split(p + ' 가 ').join('이 파일이 ').split(p + ' 를 ').join('이 파일을 ').split(p + ' 의 ').join('이 파일의 ');
    }
    function limitsSection() {
      var c = limCfg, on = !!(c && c.enabled);
      function cmdBox(label, text) { return h('div', { class: 'lcmd' }, h('span', { text: label }), h('code', { 'data-limits-cmd': label, text: text })); }
      var body = [Switch({ legacy: 'swrow', checked: on, label: '헤더에 계정 한도 보이기', attrs: { 'data-limits-switch': '1' }, disabled: !c || limBusy || (!on && !c.canEnable) || (isPostTheme() && on && !c.canEnable),  // Post: 켜진 채 되돌릴 수 없으면(원래 값 기억 파일 없음) 눌러도 같은 말이 한 번 더 뜰 뿐이라 막는다
        onChange: function () { if (on) saveLimits(false); else { limAsk = !limAsk; limNote = ''; draw(); } } })];
      if (c) body.push(h('p', { class: 'note-muted', 'data-limits-path': '1', text: '바꾸는 파일 · ' + c.settingsPath }));
      if (c && c.problem) body.push(h('p', { class: 'note-attn', role: 'alert', 'data-limits-problem': '1', text: limText(c.problem) }));
      if (c && limAsk && !on && c.canEnable) {
        body.push(h('div', { class: 'limits-confirm', role: 'group', 'aria-label': '켜기 전에 확인', 'data-limits-confirm': '1' },
          h('p', { class: 'note-muted', text: '켜면 위 파일의 statusLine 이 아래처럼 바뀌어요. 이미 쓰던 상태줄은 화면 그대로 나오고, 입력에 들어 있는 한도 값만 콘솔이 따로 받아 가요.' }),
          cmdBox('지금', c.current ? JSON.stringify(c.current) : '(statusLine 없음)'),
          cmdBox('바꾼 뒤', JSON.stringify(c.current && typeof c.current === 'object' ? Object.assign({}, c.current, { command: c.newCommand }) : { type: 'command', command: c.newCommand })),
          h('p', { class: 'note-muted', text: '끄면 지금 값 그대로 돌려놔요(없던 설정이면 지워요). 원래 값은 하네스 상태 폴더에 기억해 둬요.' }),
          ButtonGroup({ legacy: 'row', children: [
            Button({ variant: 'secondary', size: 'sm', legacy: 'pill line', attrs: { 'data-limits-confirm-no': '1' }, text: '취소하기', onClick: function () { limAsk = false; draw(); } }),
            Button({ variant: 'primary', size: 'sm', legacy: 'pill', attrs: { 'data-limits-confirm-yes': '1' }, disabled: limBusy, text: '바꾸기', onClick: function () { saveLimits(true); } })] })));
      }
      if (limNote) body.push(h('p', { class: 'note-muted', role: 'status', 'data-limits-note': '1', text: limNote }));
      if (limErr) body.push(h('p', { class: 'note-attn', role: 'alert', text: limText(limErr) }));
      var stateLine = h('p', { class: 'note-muted', 'data-limits-state': '1', text: on ? '켜져 있어요' + (c.receivedAt ? ' · 마지막으로 한도를 받은 때 ' + new Date(c.receivedAt * 1000).toLocaleString('ko-KR') : ' · 아직 받은 한도가 없어요(세션이 첫 응답을 받아야 와요)')
        : '꺼져 있어요 · 지금은 콘솔이 연 세션이 받은 값으로만 한도를 보여 줘요. Orca·터미널 세션의 한도는 켜야 보여요.' });
      if (isPostTheme()) body.splice(1, 0, stateLine); else body.push(stateLine);  // Post: 스위치를 풀이하는 상태 줄은 스위치 바로 아래(C-SESS-7)
      return set('계정 한도 표시', body);
    }
    var notifyErr = '', notifyAskState = '';  // notifyAskState: '' | waiting(허용창 답 기다림) | dismissed(답 없이 닫음)
    function saveNotify(key, val) {
      var body = {}; body[key] = val;
      api('PUT', '/api/settings/notify', body).then(function (d) { notifyCfg = d; notifyErr = ''; },
        function (e) { notifyErr = '알림 설정을 저장하지 못했어요 · ' + (e && e.message || ''); }).then(function () { if (alive) draw(); });
    }
    var askErr = '', scMsg = '';
    function saveAsk(level) {
      api('PUT', '/api/settings/ask', { level: level }).then(function (d) { askCfg = d; askErr = ''; },
        function (e) { askErr = '묻는 범위를 저장하지 못했어요 · ' + (e && e.message || ''); }).then(function () { if (alive) draw(); });
    }
    // 처음 켤 때만 브라우저에 권한을 묻는다. 사용자 클릭 안에서 바로 불러야 브라우저가 물어 준다.
    function toggleNotify(key, want) {
      notifyErr = '';
      if (!want) return saveNotify(key, false);
      var p = notifyPerm();
      if (p === 'granted') return saveNotify(key, true);
      if (p !== 'default') return draw();  // 막힘·미지원은 안내 문구가 이미 보인다. 켠 채로 두지 않는다
      notifyAskState = 'waiting'; draw();  // 허용창이 떠 있는 동안은 "답 기다리는 중" 으로 보인다. 아직 켜진 게 아니다
      Promise.resolve(window.Notification.requestPermission()).then(function (r) {
        notifyAskState = (r === 'default') ? 'dismissed' : '';  // 허용창을 답 없이 닫으면 default 로 돌아온다
        if (r === 'granted') saveNotify(key, true); else if (alive) draw();
      }, function () { notifyAskState = ''; if (alive) draw(); });
    }
    function loadModelsOnce() {
      if (modelInfo) return;
      api('GET', '/api/models').then(function (d) { modelInfo = d && Array.isArray(d.options) ? d : null; }, function () { modelInfo = null; }).then(function () { if (alive && modelInfo) draw(); });
    }
    function draw() {
      clear(root);
      var BH = window.BH, scale = BH.getScale();
      var page = h('div', { class: 'page home' });  // 시안 G-19 제목 블록·판 간격은 홈과 같은 구조(눈썹·제목이 한 줄 상자에 흐르고 칸 사이 16)
      page.appendChild(h('div', { class: 'ptitle' }, h('span', { class: 'eb', text: '설정' }), h('h1', { text: '보기와 알림' })));
      var sec = h('section', { class: 'light setbox' });

      var seg = Segmented({ label: '글자 크기', legacy: 'seg', optionLegacy: 'scale', value: scale, onChange: function (v) { BH.setScale(v); draw(); },
        options: BH.SCALES.map(function (z) { return { value: z[1], text: z[0] }; }) });
      sec.appendChild(set('글자 크기', [seg], true));

      /* 테마(#1013): 글자 크기와 같은 방식(브라우저에 저장, 바로 적용). 미리보기 칸은 테마가 바뀌어도 제 색이라 색을 그대로 적는다. */
      var themeNow = BH.getTheme();
      var themeGrid = h('div', { class: 'theme-grid', role: 'radiogroup', 'aria-label': '테마' }, BH.THEMES.map(function (th) {
        return Radio({ name: 'theme', legacy: 'theme-card', checked: th.id === themeNow, attrs: { 'data-theme-opt': th.id },
          onChange: function () { BH.setTheme(th.id); draw(); }, children: [
          h('span', { class: 'tc-prev tc-' + th.id, 'data-ui': 'illust', 'aria-hidden': 'true' }, h('i'), h('i'), h('i')),
          h('b', { text: th.name }), h('small', { text: th.tagline })] });
      }));
      sec.appendChild(set('테마', [themeGrid], true));

      /* Post 전용(D단계): 효과 강도 · 밝기. 다른 테마에는 이 칸이 없다. 둘 다 브라우저에 저장하고 바로 적용한다(bh-fx · bh-mode). */
      if (themeNow === 'post') {
        var postSeg = function (label, list, cur, apply) {
          return Segmented({ label: label, legacy: 'seg', optionLegacy: 'scale', value: cur, onChange: function (v) { apply(v); draw(); },
            options: list.map(function (o) { return { value: o[0], text: o[1], attrs: { 'data-post-opt': o[0] } }; }) });
        };
        sec.appendChild(set('효과 강도', [postSeg('효과 강도', BH.FX, BH.getFx(), BH.setFx),
          h('p', { class: 'note-muted', text: '차분은 장면 대신 세션 목록을 보이고 움직임을 모두 끄고, 화려는 창문 구름까지 움직여요. 운영체제의 동작 줄이기도 차분처럼 따라가요.' })]));
        sec.appendChild(set('밝기', [postSeg('밝기', BH.MODES, BH.getMode(), BH.setMode),
          h('p', { class: 'note-muted', text: '테마 기본은 밝게예요. 어둡게를 고르면 사무실 장면도 밤 모습으로 바뀌어요.' })]));
      }

      /* 시안 19 "AI가 묻는 범위": 서버 ask.json 과 이어진다. 읽기 전(askCfg 없음)에는 고르지 못한다. */
      var askNow = askCfg && askCfg.level;
      var askRadios = h('div', { class: 'radios', role: 'radiogroup', 'aria-label': 'AI가 묻는 범위' }, ASK_OPTIONS.map(function (o) {
        return Radio({ name: 'ask', legacy: 'radio', label: o.label, desc: o.desc, checked: o.value === askNow, attrs: { 'data-ask-opt': o.value }, disabled: !askCfg,
          onChange: function () { saveAsk(o.value); } });
      }));
      sec.appendChild(set('AI가 묻는 범위', [askRadios,
        askErr ? h('p', { class: 'note-attn', role: 'alert', text: askErr }) : null,
        askCfg && askCfg.problem ? h('p', { class: 'note-attn', role: 'alert', 'data-ask-problem': '1', text: askCfg.problem }) : null,
        h('p', { class: 'note-muted', 'data-ask-note': '1', text: '어떤 걸 골라도 위험한 일(main에 바로 올리기 · 강제 덮어쓰기 · SAP 운영 쓰기)은 하네스가 막아요. 지우기 · GitHub에 올리기 · 작업 폴더 밖 쓰기처럼 되돌릴 수 없는 일은 항상 물어요.' })]));

      // 시안 G-19: 설정엔 "AI가 묻는 범위" 하나만 둔다. 권한 모드(계획만 세우기 · 알아서 하되 위험한 건 AI가 막기 포함)는
      // 일마다 고르는 것이라 새 작업 "고급 설정" 의 권한 모드에서 고르고, 고른 값은 다음 새 작업에도 기억한다(bh-permission).

      var perm = notifyPerm(), rows = [['turn', '답을 기다리는 일이 생기면'], ['blocked', '막히거나 확인 못 한 일이 생기면'], ['done', 'AI가 일을 끝낼 때마다']];
      var anyOn = !!(notifyCfg && (notifyCfg.turn || notifyCfg.blocked || notifyCfg.done));
      var permText = perm === 'unsupported' ? '이 브라우저는 알림을 지원하지 않아요'
        : perm === 'granted' ? (anyOn ? '브라우저 알림 · 허용됨 · 켜져 있어요' : '브라우저 알림 · 허용됨 · 스위치는 모두 꺼져 있어요')
        : perm === 'denied' ? '브라우저 알림 · 막힘 · 알림이 오지 않아요'
        : notifyAskState === 'waiting' ? '브라우저 알림 · 허용창의 답을 기다리는 중이에요 (아직 안 켜졌어요) · 브라우저의 허용창에서 "허용" 을 눌러 주세요'
        : notifyAskState === 'dismissed' ? '브라우저 알림 · 허용창을 답 없이 닫았어요 (아직 안 켜졌어요) · 스위치를 다시 켜 주세요'
        : '브라우저 알림 · 아직 안 물음 (스위치를 처음 켤 때 브라우저가 물어요)';
      var staleOn = anyOn && perm !== 'granted' && perm !== 'unsupported';  // 저장된 값은 켜 둔 채인데 브라우저가 허용하지 않은 때
      sec.appendChild(set('알림', [
        h('div', { class: 'stack', role: 'group', 'aria-label': '알림' }, rows.map(function (r) {
          var on = !!(notifyCfg && notifyCfg[r[0]]) && perm === 'granted';
          return Switch({ legacy: 'swrow', checked: on, label: r[1], attrs: { 'data-notify-key': r[0] }, disabled: !notifyCfg || perm === 'unsupported',
            onChange: function () { toggleNotify(r[0], !on); } });
        })),
        h('p', { class: 'note-muted', 'data-notify-perm': perm, role: 'status', text: permText }),
        perm === 'denied' ? h('p', { class: 'note-attn', role: 'alert', text: '브라우저가 알림을 막았어요 · 주소창 왼쪽 자물쇠에서 알림을 허용해 주세요 (안 보이면 브라우저 설정의 사이트 알림에서 켤 수 있어요)' }) : null,
        staleOn ? h('p', { class: 'note-attn', role: 'alert', 'data-notify-stale': '1', text: '저장된 스위치는 켜 둔 채지만 브라우저가 허용하지 않아서 알림은 오지 않아요' }) : null,
        notifyErr ? h('p', { class: 'note-attn', role: 'alert', text: notifyErr }) : null,
        h('p', { class: 'note-muted', text: '콘솔 탭이 열려 있을 때만 알려 줘요. 지금 보고 있는 화면에서는 보내지 않아요.' })]));

      sec.appendChild(limitsSection());

      sec.appendChild(set('연결 상태', [].concat(kvList([crow('GitHub', conn.gh), crow('하네스 버전', conn.ver), crow('프로젝트', conn.proj)]))));

      var introHint = h('p', { class: 'note-muted', text: '시작할 때 한 번 보이는 환영 화면과 자동 점검을 다시 봐요.' });
      var post = isPostTheme();
      sec.appendChild(set('처음 화면', [
        post ? introHint : null,  // Post: 버튼을 설명하는 힌트는 버튼 줄 위(C-SESS-7)
        ButtonGroup({ children: [Button({ variant: 'secondary', size: 'sm', legacy: 'pill line', attrs: { 'data-intro-again': '1' }, text: '처음 화면 다시 보기', onClick: function () { introForce = true; introSkip = false; introPage = 'welcome'; lsSet('bh-intro-page', null); if (!startData) startData = { firstRun: false, blocking: false, checks: [] }; renderRoute(); loadStart(false); } })] }),
        post ? null : introHint]));

      var scHint = h('p', { class: 'note-muted', text: '바탕화면의 Blueward Harness 아이콘을 지웠다면 여기서 다시 만들 수 있어요.' });
      sec.appendChild(set('바탕화면 바로가기', [
        post ? scHint : null,
        ButtonGroup({ children: [Button({ variant: 'secondary', size: 'sm', legacy: 'pill line', attrs: { 'data-shortcut-make': '1' }, text: '만들기', onClick: function () {
          scMsg = '만드는 중이에요'; draw();
          api('POST', '/api/settings/shortcut', {}).then(function (d) {
            scMsg = d.status === 'failed' ? d.text : d.status === 'none' ? '이 PC 에서는 만들 수 없어요(Windows 만 지원)' : d.text;
          }, function (e) { scMsg = '바로가기를 만들지 못했어요 · ' + (e && e.message || ''); }).then(function () { if (alive) draw(); });
        } })] }),
        scMsg ? h('p', { class: 'note-muted', role: 'status', 'data-shortcut-msg': '1', text: scMsg }) : null,
        post ? null : scHint]));

      var model = modelChoice(), effort = effortChoice();
      var ml = (modelOptions().filter(function (o) { return o.value === model; })[0] || {}).label || model || '기본값';
      var el = (effortOptions().filter(function (o) { return o.value === effort; })[0] || {}).label || effort || '기본값';
      sec.appendChild(set('고급', [h('details', { class: 'more' }, h('summary', { text: 'AI 모델 · 생각 깊이 · 기술 정보' }),
        kvList([crow('AI 모델', ml), crow('생각 깊이', el)]),
        h('p', { class: 'note-muted', text: '모델과 생각 깊이는 새 작업 화면의 "고급 설정" 에서 바꿔요.' }))], true));
      page.appendChild(sec);
      root.appendChild(page);
    }
    function again() { if (alive && loadedOnce && (cwdNow() || '') !== lastCwd) loadConn(false); }
    api('GET', '/api/settings/notify').then(function (d) { notifyCfg = d; }, function (e) { notifyErr = '알림 설정을 읽지 못했어요 · ' + (e && e.message || ''); }).then(function () { if (alive) draw(); });
    api('GET', '/api/settings/ask').then(function (d) { askCfg = d; }, function (e) { askErr = '묻는 범위를 읽지 못했어요 · ' + (e && e.message || ''); }).then(function () { if (alive) draw(); });
    loadLimits();
    setTitle('설정'); loadModelsOnce(); loadConn(true); draw();
    return { onData: again, onSession: again, title: function () { return '설정'; }, destroy: function () { alive = false; } };  // renderRoute 가 title() 로 탭 제목을 다시 쓴다(없으면 '설정' 이 지워진다)
  }

  /* ---------- 시작 ---------- */
  function boot() {
    var root = document.getElementById('root');
    appEl = h('div', { id: 'app', 'data-collapsed': 'false' });
    sideEl = h('aside', { class: 'side' });
    mainEl = h('main', { class: 'main', id: 'main' });
    annEl = h('div', { class: 'ann-slot', 'data-bubble': window.BHNotice ? '1' : null });  // 알림 말풍선이 같은 알림을 보이니 띠는 감춘다(#1016)
    headEl = h('header', { class: 'top' });
    // Post: 키보드로 사이드 목록·머리를 지나치지 않고 본문으로 바로 가는 링크(평소엔 안 보이고 포커스가 오면 보인다). 기본(Sauce) 테마에는 두지 않는다.
    var skipEl = h('a', { class: 'po-skip po-skip-top', href: '#main', 'data-skip': '1', text: '본문으로 건너뛰기' });
    function syncSkip() {  // Sauce 에는 아예 붙이지 않는다(테마를 바꾸면 붙이고 뗀다)
      var on = isPostTheme(), r = document.getElementById('root');
      if (on && !skipEl.parentNode && r) r.insertBefore(skipEl, r.firstChild);
      else if (!on && skipEl.parentNode) skipEl.parentNode.removeChild(skipEl);
    }
    document.addEventListener('bh-theme', syncSkip);
    document.addEventListener('click', function (e) {  // 목록 안의 링크는 patchChildren 이 핸들러를 남기므로 한 곳에서 받는다
      var a = e.target && e.target.closest ? e.target.closest('[data-skip]') : null;
      if (!a || !isPostTheme()) return;
      e.preventDefault();
      mainEl.setAttribute('tabindex', '-1'); mainEl.focus();
      mainEl.addEventListener('blur', function () { mainEl.removeAttribute('tabindex'); }, { once: true });
    });
    appEl.appendChild(annEl); appEl.appendChild(headEl);
    sideEl.addEventListener('click', onPostFilter);
    sideEl.addEventListener('keydown', onPostFilterKey);
    sideEl.addEventListener('click', onSideRemoveClick);  // 세션 목록에서 지우기(시안 C)
    sideEl.addEventListener('keydown', onSideRemoveKey);
    sideEl.addEventListener('contextmenu', onSideMenu);
    appEl.appendChild(h('div', { class: 'shell' }, sideEl, mainEl));
    root.appendChild(appEl); syncSkip();  // 건너뛰기 링크는 #root 맨 앞 = 레일(#app 맨 앞에 끼워 넣는 메뉴)보다도 앞
    // 점검 결과(첫 실행인지)가 오면 그 화면으로 처음부터 그린다. 늦거나 못 읽으면 홈을 막지 않고 그대로 그린다.
    var first = function () { if (!renderedOnce) renderRoute(); };
    var wn = function () { if (!(startData && startData.firstRun)) loadWhatsNew(); };  // 첫 실행 화면이 뜨는 동안엔 바뀐 점을 띄우지 않는다
    loadStart(false).then(function () { first(); wn(); }, function () { first(); wn(); });
    setTimeout(first, 1200);
    loadSessions().then(function () { connectEvents(); }, function (e) { if (e.status !== 401) { connectEvents(); scheduleRetryIfDown(); } });
    setInterval(function () { if (headEl && renderedOnce) renderHead(location.pathname); }, 60000);  // 한도 풀리는 시각이 지나면 값을 내린다
    setInterval(function () { if (!document.hidden && renderedOnce) loadLimits(); }, 30000);  // 한도는 세션 이벤트가 없어도 다시 읽는다(상태줄이 새 값을 쓴 뒤에도 '한도 확인 못 함' 에 머물던 것)
    if (window.ResizeObserver) new ResizeObserver(function () { if (collapsed === null) scheduleSide(); }).observe(root);
  }
  function scheduleRetryIfDown() { if (conn.state === 'down') scheduleRetry(); }
  boot();
})();
