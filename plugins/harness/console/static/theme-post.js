/* Post(Cozy Office) 테마의 옛 라인아트 장면(사무실 번들이 안 실렸을 때만 쓰는 대체). 홈 위쪽 띠에 라인아트 부품(static/post/)을 manifest 좌표대로 쌓는다.
   칸 다섯 개가 순서의 다섯 단계이고, 세션은 그 앞에 선 사람이다. 장식이 아니라 세션 상태를 그대로 옮긴다
   (내 차례 = 손을 흔든다 · 막힘/확인 못 함 = 머뭇거린다 · 일하는 중 = 걷는다 · 승인 기다림 = 선다 · 끝 = 손을 든다).
   Post 일 때만 그린다. 테마가 바뀌면 bh-theme 이벤트로 새로 고침 없이 붙고 떨어진다. prefers-reduced-motion 이면 멈춘 한 장면이다. */
(function () {
  'use strict';
  var BASE = '/static/post/';
  var VW = 1600, VH = 240, PLAQ = 50;
  var STEP = [
    { name: '요구사항', hint: '무엇을 만들지 쓰기' }, { name: '개발 Spec', hint: '어떻게 만들지 설계' },
    { name: '개발', hint: 'AI가 만드는 중' }, { name: '검토', hint: '팀 승인 받기' }, { name: '머지됨', hint: '끝, 반영됨' }
  ];
  var MAX_PEOPLE = 14;
  var PL = window.BHPostLogic;  // 사람 고정 배정·상태·단계 규칙(post-logic.js). 장면과 모든 화면의 아바타가 같은 함수를 쓴다
  var LABEL = PL.LABEL, GLYPH = PL.GLYPH;

  var manifest = null, loading = null;
  function loadManifest(cb) {
    if (window.BWPOST) { manifest = window.BWPOST; return cb(true); }
    if (loading) return loading.push(cb);
    loading = [cb];
    var sc = document.createElement('script');
    sc.src = BASE + 'manifest.js';
    function done(ok) { manifest = ok ? window.BWPOST : null; var l = loading; loading = null; l.forEach(function (f) { f(!!manifest); }); }
    sc.onload = function () { done(!!window.BWPOST); };
    sc.onerror = function () { console.debug('세션 장면 부품 목록을 읽지 못했습니다'); done(false); };
    document.head.appendChild(sc);
  }

  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; if (/(^| )po-av( |$)/.test(cls || '')) e.setAttribute('data-ui', 'illust'); return e; }  // 아바타(po-av*)는 그림이라 실측이 안쪽 색·모양을 안 잰다
  function reducedMotion() { return typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches; }
  function isPost() { return !!(window.BH && window.BH.getTheme && window.BH.getTheme() === 'post'); }
  /* 효과 강도(theme.js): '0' 차분 · '1' 보통 · '2' 화려. 움직이는지는 anim = fx !== '0' && !reduced(가이드 2.7) */
  function fxLevel() { return window.BH && window.BH.getFx ? window.BH.getFx() : '1'; }
  function calm() { return fxLevel() === '0'; }
  function animOn() { return !calm() && !reducedMotion(); }

  /* 장면 하나(띠 + 단계 이름표). list 는 [{ id, title, state, station, tag }]. */
  function Scene(host, opts) {
    var M = manifest, L = M.layout, F = M.files, P = {};
    L.people.forEach(function (q) { P[q.name] = q; });
    var anim = !reducedMotion(), rich = anim && fxLevel() === '2';  // 차분(0)은 장면 자체를 그리지 않는다(attach). 움직임 줄이기는 멈춘 한 장면
    var anims = [], peopleSig = null, raf = 0, alive = true, ro = null;
    var wrap = el('div', 'po'), band = el('div', 'po-band'), plaq = el('div', 'po-plaq');
    var peopleLayer = el('div', 'po-people');
    wrap.setAttribute('role', 'img');
    wrap.appendChild(band); wrap.appendChild(plaq);
    host.appendChild(wrap);

    function put(file, x, y, op, parent) {
      var e = F[file]; if (!e) return el('i');
      var img = new Image(e[0], e[1]); img.src = BASE + file; img.alt = ''; img.decoding = 'async';
      img.style.cssText = 'left:' + (x - e[2]) + 'px;top:' + (y - e[3]) + 'px;width:' + e[0] + 'px;height:' + e[1] + 'px;opacity:' + (op == null ? 1 : op);
      (parent || band).appendChild(img); return img;
    }
    function flip(list, per, ph) { anims.push(function (t) { var k = Math.floor(t / per + (ph || 0)) % list.length; list.forEach(function (im, i) { im.style.opacity = i === k ? 1 : 0; }); }); }

    /* 바뀌지 않는 배경·칸·소품 */
    put('bg/wall.svg', 800, 120);
    // 화려(fx=2)에서만 창문마다 구름이 4초 주기로 바뀐다(창문 사이 0.37 위상차)
    L.windows.forEach(function (w, i) {
      var wa = put('bg/window-a.svg', w.x, w.y);
      if (rich) flip([wa, put('bg/window-b.svg', w.x, w.y, 0)], (L.poseTiming && L.poseTiming.window) || 4, i * .37);
    });
    var ck = L.clock; put(ck.face, ck.x, ck.y);
    var hh = put(ck.hour, ck.x, ck.y), mm = put(ck.minute, ck.x, ck.y);
    [hh, mm].forEach(function (im, i) { var e = F[i ? ck.minute : ck.hour]; im.style.transformOrigin = e[2] + 'px ' + e[3] + 'px'; });
    hh.style.transform = 'rotate(105deg)'; mm.style.transform = 'rotate(252deg)';
    if (anim) anims.push(function (t) { mm.style.transform = 'rotate(' + (252 + t * 6) + 'deg)'; hh.style.transform = 'rotate(' + (105 + t * .5) + 'deg)'; });
    var cv = L.conveyor; put(cv.rail, cv.x, cv.y);
    var cf = cv.frames.map(function (f, i) { return put(f, cv.x, cv.y, i ? 0 : 1); }); if (anim) flip(cf, cv.framePeriod);
    var lt = [put(cv.letters, cv.x, cv.y), put(cv.letters, cv.x + cv.lettersTile, cv.y)];
    if (anim) anims.push(function (t) { var off = (t * cv.lettersSpeed) % cv.lettersTile, e = F[cv.letters]; lt[0].style.left = (cv.x - e[2] - off) + 'px'; lt[1].style.left = (cv.x - e[2] + cv.lettersTile - off) + 'px'; });
    L.lights.forEach(function (l) { put(l.off, l.x, l.y); put(l.on, l.x, l.y); });
    put('bg/floor.svg', 800, 120);
    L.signs.forEach(function (s, i) {
      put(s.file, s.x, s.y);
      var d = el('span', 'po-sign', (i + 1) + '  ' + STEP[i].name);
      d.style.cssText = 'left:' + s.face.x + 'px;top:' + s.face.y + 'px;width:' + s.face.w + 'px;height:' + s.face.h + 'px';
      band.appendChild(d);
    });
    L.stations.forEach(function (st) {
      put(st.base, st.x, st.y);
      if (st.id === 'review') {
        var cl = L.clerk, cp = cl.poses.map(function (f, i) { return put(f, cl.x, cl.y, i ? 0 : 1); });
        if (anim) anims.push(function (t) { var k = Math.floor(t / cl.stampPeriod) % 4; cp[0].style.opacity = k === 0 || k === 3 ? 1 : 0; cp[1].style.opacity = k === 1 ? 1 : 0; cp[2].style.opacity = k === 2 ? 1 : 0; });
        put(st.overlays[0], st.x, st.y);
      } else if (st.overlays.length === 2) {
        var ov = st.overlays.map(function (f, i) { return put(f, st.x, st.y, i ? 0 : 1); });
        if (anim) flip(ov, st.id === 'workshop' ? (L.poseTiming.gears || .3) : (L.poseTiming.mailIn || .4));
      }
    });
    L.props.forEach(function (q) { put(q.file, q.x, q.y); });
    band.appendChild(peopleLayer);

    /* 세션 사람. 바뀐 것이 있을 때만 이 층을 다시 만든다. */
    var peopleAnims = [];
    function drawPeople(list) {
      while (peopleLayer.firstChild) peopleLayer.removeChild(peopleLayer.firstChild);
      peopleAnims = [];
      var per = [0, 0, 0, 0, 0], ln = L.lanes.front;
      list.slice(0, MAX_PEOPLE).forEach(function (s, i) {
        var k = Math.max(0, Math.min(4, s.station | 0)), j = per[k]++, sta = L.stations[k], info = P[PL.personOf(s.id)] || P[PL.WHO[0]];
        var x0 = sta.standX + (j % 2 ? -1 : 1) * 112 * Math.ceil(j / 2), w = info.w, h = info.h;  // 0, -112, 112, -224, 224 … 겹치지 않게 번갈아 선다
        var a = el('a', 'po-s b-' + s.state);
        a.href = '/s/' + encodeURIComponent(s.id); a.tabIndex = -1;
        a.addEventListener('click', function (ev) {
          if (ev.defaultPrevented || ev.button || ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey) return;
          if (opts.onNavigate) { ev.preventDefault(); opts.onNavigate(a.getAttribute('href')); }
        });
        a.style.cssText = 'left:' + x0 + 'px;top:' + (ln.y - h) + 'px;width:' + w + 'px;height:' + h + 'px';
        var dir = info.name + '/';
        function img(n, op) { var im = new Image(w, h); im.alt = ''; im.src = BASE + 'people/' + dir + n + '.svg'; im.style.opacity = op; a.appendChild(im); return im; }
        function pf(list2, per2, ph) { if (anim) peopleAnims.push(function (t) { var q = Math.floor(t / per2 + ph) % list2.length; list2.forEach(function (im, n) { im.style.opacity = n === q ? 1 : 0; }); }); }
        var st = s.state;
        if (st === 'turn') pf([img('ask-1', 1), img('ask-2', 0)], L.poseTiming.ask || .35, i * .3);
        else if (st === 'blocked' || st === 'unk') pf([img('stuck-1', 1), img('stuck-2', 0)], L.poseTiming.stuck || .5, i * .3);
        else if (st === 'wait') img('wait', 1);
        else if (st === 'done') img('done', 1);
        else if (st === 'run') {
          var rf = [1, 2, 3, 4].map(function (n) { return img('walk-' + n, n === 1 ? 1 : 0); }), lf = [1, 2, 3, 4].map(function (n) { return img('walk-' + n + '-left', 0); });
          var span = 46, cyc = 4 * span / info.speed;
          if (anim) peopleAnims.push(function (t) {
            var u = ((t + i) % cyc) / cyc, right = u < .5, d = right ? u * 2 : 2 - u * 2, f = Math.floor((t / info.period) * 4) % 4;
            a.style.left = (x0 - span + d * 2 * span) + 'px';
            rf.forEach(function (im, q) { im.style.opacity = right && q === f ? 1 : 0; }); lf.forEach(function (im, q) { im.style.opacity = !right && q === f ? 1 : 0; });
          });
        } else img('walk-1', 1);
        var tag = el('span', 'po-tag');
        if (GLYPH[st]) tag.appendChild(el('i', null, GLYPH[st]));
        tag.appendChild(el('b', null, st === 'turn' ? LABEL.turn : s.tag));
        tag.appendChild(el('small', null, st === 'turn' ? s.tag : LABEL[st]));
        a.appendChild(tag);
        peopleLayer.appendChild(a);
      });
    }
    function drawPlaque(list) {
      while (plaq.firstChild) plaq.removeChild(plaq.firstChild);
      var cnt = [0, 0, 0, 0, 0];
      list.forEach(function (s) { cnt[Math.max(0, Math.min(4, s.station | 0))]++; });
      L.stations.forEach(function (st, i) {
        var sp = el('span'); sp.style.setProperty('--x', st.x);
        sp.appendChild(el('b', null, (i + 1) + ' ' + STEP[i].name + ' · ' + cnt[i]));
        sp.appendChild(el('small', null, STEP[i].hint));
        plaq.appendChild(sp);
      });
    }
    function describe(list) {
      var shown = list.length, cut = shown > MAX_PEOPLE ? '(그림에는 ' + MAX_PEOPLE + '개만 그렸어요)' : '';
      var turn = list.filter(function (s) { return s.state === 'turn'; }).length;
      wrap.setAttribute('aria-label', '세션 장면. 세션 ' + shown + '개가 다섯 단계(요구사항 · 개발 Spec · 개발 · 검토 · 머지됨) 중 어디에 있는지 보여 줘요' + cut + (turn ? ' · 답 기다림 세션 ' + turn + '개' : '') + '. 같은 내용이 왼쪽 세션 목록에 있어요.');
    }

    function fit() {
      var W = host.clientWidth || VW, s = Math.max(W / VW, W < 700 ? .55 : 0);
      wrap.style.setProperty('--s', s);
      band.style.transform = 'scale(' + s + ')';
      wrap.style.height = (VH * s + PLAQ) + 'px'; host.style.height = (VH * s + PLAQ) + 'px';
      wrap.style.width = Math.max(W, VW * s) + 'px';
      host.style.overflowX = W < VW * s - 1 ? 'auto' : 'hidden';
    }
    fit();
    if (typeof ResizeObserver === 'function') { ro = new ResizeObserver(fit); ro.observe(host); }

    var t0 = performance.now();
    function frame(now) {
      if (!alive) return;
      var t = (now - t0) / 1000;
      for (var q = 0; q < anims.length; q++) anims[q](t);
      for (q = 0; q < peopleAnims.length; q++) peopleAnims[q](t);
      raf = requestAnimationFrame(frame);
    }
    function onVis() { cancelAnimationFrame(raf); if (!document.hidden && alive && anim) raf = requestAnimationFrame(frame); }
    document.addEventListener('visibilitychange', onVis);

    return {
      update: function (list) {
        var sig = list.map(function (s) { return s.id + '|' + s.state + '|' + s.station + '|' + s.tag; }).join(';');
        if (sig !== peopleSig) { peopleSig = sig; drawPeople(list); drawPlaque(list); }
        describe(list);
        if (!anim) { anims.forEach(function (f) { f(.2); }); peopleAnims.forEach(function (f) { f(.2); }); }
      },
      start: function () { if (anim) raf = requestAnimationFrame(frame); },
      destroy: function () {
        alive = false; cancelAnimationFrame(raf); document.removeEventListener('visibilitychange', onVis);
        if (ro) ro.disconnect();
        if (wrap.parentNode) wrap.parentNode.removeChild(wrap);
        host.style.height = ''; host.style.overflowX = '';
      }
    };
  }

  /* 홈이 부른다. host 는 빈 div. 테마가 post 일 때만 장면이 있고, 테마가 바뀌면 붙거나 떨어진다.
     opts: { list(): 장면에 올릴 세션 목록, onNavigate(href), onFocus(f) — 사무실 장면이 메모 자리를 알린다, onPick(id, via)·onBackground()·onOverview() — 사람·버튼·빈 바닥·전체 보기를 눌렀다 }
     (번들 계약 version 2 — ai-office-iso src/office-post.ts 머리 주석. onFocus 의 f 는 작은 창에서 win·host 를 더 싣는다). office(window.BHOfficeScene)를 주면 옛 라인아트 장면 대신 사무실 장면을 붙인다.
     돌려주는 것: { update(), focus(id | null), overview(), setMemoOpen(open), destroy() }. focus·overview·setMemoOpen 은 장면이 아직 안 붙었거나(폭 0) 설정이 바뀌어 다시 붙을 때를 위해 마지막 값을 기억했다가 붙은 뒤에 준다. */
  // 사무실 번들의 작은 창(Document PiP)은 번들 안에 닫기 API 가 없어 브라우저 API 로 닫는다(PiP 는 이 장면만 쓴다)
  function closePip() {
    try { var w = window.documentPictureInPicture && window.documentPictureInPicture.window; if (w) w.close(); } catch (e) { console.warn('작은 창(PiP)을 닫지 못함', e); }
  }

  function attach(host, opts, office) {
    var scene = null, dead = false, reduce = typeof matchMedia === 'function' ? matchMedia('(prefers-reduced-motion: reduce)') : null;
    var waitRo = null, wantFocus = null, wantOver = false, wantMemo = false;  // wantFocus: 메모가 보여 달라고 한 세션, wantOver: 전체 보기, wantMemo: 콘솔 메모가 열려 있다
    function drop() { if (waitRo) { waitRo.disconnect(); waitRo = null; } if (scene) { scene.destroy(); scene = null; } host.classList.remove('is-office'); host.hidden = true; }
    function sync() {
      if (dead) return;
      if (!isPost() || calm()) { closePip(); return drop(); }  // 차분 = 장면을 그리지 않고 세션 목록(post-home.js)이 대신한다. 작은 창(PiP)도 함께 닫는다(홈을 떠날 때의 destroy 는 PiP 를 살려 둔다)
      if (scene || waitRo) return;
      host.hidden = false;
      if (office) {  // AI 오피스 장면(post/office/office-post.js): 부품 목록을 안 받고 바로 붙는다. 팀 요약 줄은 post-home.js 가 그린다
        host.classList.add('is-office');
        // 칸이 숨겨져 폭이 0 일 때 붙이면 장면이 scale(Infinity) 로 그려져 콘솔 오류가 난다 — 폭이 생길 때까지 기다렸다 붙인다
        var mount = function () {
          if (dead || scene || !host.clientWidth) return;
          if (waitRo) { waitRo.disconnect(); waitRo = null; }
          var o = office.attach(host, opts);
          scene = { update: function () { o.update(); }, destroy: function () { o.destroy(); },
            focus: function (id, how) { if (typeof o.focus === 'function') o.focus(id, how); },  // how: { reset: true } 면 사용자가 고른 것이라 끌어 둔 시점을 풀고 그 사람에게 간다(없으면 시점은 그대로). 옛 번들(version 1 앞)은 focus·overview·setMemoOpen 이 없다
            overview: function () { if (typeof o.overview === 'function') o.overview(); },
            setMemoOpen: function (open) { if (typeof o.setMemoOpen === 'function') o.setMemoOpen(open); } };
          if (wantOver) scene.overview(); else if (wantFocus) scene.focus(wantFocus);
          if (wantMemo) scene.setMemoOpen(true);
        };
        if (!host.clientWidth && typeof ResizeObserver === 'function') { if (!waitRo) { waitRo = new ResizeObserver(mount); waitRo.observe(host); } } else mount();
        return;
      }
      loadManifest(function (ok) {
        if (dead || scene || !isPost() || calm()) return;
        if (!ok) { host.hidden = true; return; }
        scene = Scene(host, opts);
        scene.update(opts.list()); scene.start();
      });
    }
    function onTheme() { sync(); }
    function onMotion() { drop(); sync(); }  // 움직임·효과 강도 설정이 바뀌면 다시 만든다
    function onPref(ev) { if (ev && ev.detail === 'fx') onMotion(); }
    document.addEventListener('bh-theme', onTheme);
    document.addEventListener('bh-pref', onPref);
    if (reduce && reduce.addEventListener) reduce.addEventListener('change', onMotion);
    host.hidden = true;
    sync();
    return {
      update: function () { if (scene) scene.update(opts.list()); },
      focus: function (id, how) { wantFocus = id || null; wantOver = false; if (scene && scene.focus) scene.focus(wantFocus, how); },  // 사무실 장면이 그 세션의 주인공을 보여 준다. null 이면 장면이 스스로 고른다(가장 오래 기다린 사람, 없으면 전체). 옛 라인아트 장면은 아무것도 안 한다
      overview: function () { wantOver = true; if (scene && scene.overview) scene.overview(); },  // 「전체 보기」 버튼과 같은 동작
      noteOverview: function () { wantOver = true; },  // 사용자가 장면의 「전체 보기」 를 눌렀다(장면은 이미 그렇게 보고 있다) — 다시 붙을 때 그 모습으로
      setMemoOpen: function (open) { wantMemo = !!open; if (scene && scene.setMemoOpen) scene.setMemoOpen(wantMemo); },  // 콘솔 메모가 열려 있으면 장면이 그 사람 위의 호버 한 줄을 숨긴다
      destroy: function () {
        dead = true; document.removeEventListener('bh-theme', onTheme); document.removeEventListener('bh-pref', onPref);
        if (reduce && reduce.removeEventListener) reduce.removeEventListener('change', onMotion);
        drop();
      }
    };
  }

  /* 사무실 번들이 없을 때의 작은 아바타(#1066): 라인아트 직원 그림을 30×36 칸에 잘라 넣으면 손 흔드는 팔·소품이 겹쳐 팔이 여러 개처럼 보인다.
     그래서 번들이 없으면 'sm' 는 그림 대신 제목 첫 글자를 둥근 칸에 쓴다. 이름은 opts.name 으로 받고, 이름을 안 넘긴 곳은 같은 줄의 제목에서 읽어 채운다(fillLetters).
     번들이 있으면 작은 칸도 장면의 그 사람 얼굴이다(아래 avatar). */
  /* 제목의 첫 글자 하나. 앞 공백·제로폭 문자는 건너뛰고, 국기·가족 이모지·키캡처럼 여러 코드 조각이 한 글자인 것은 한 글자로 센다(Intl.Segmenter 가 없으면 코드 한 개). */
  function letterOf(name) {
    var t = String(name || '').replace(/^[\s\u200b-\u200d\u2060\ufeff]+/, '');
    if (!t) return '';
    try { if (typeof Intl !== 'undefined' && Intl.Segmenter) return new Intl.Segmenter().segment(t)[Symbol.iterator]().next().value.segment; } catch (e) { console.debug('첫 글자를 나누지 못해 코드 한 개로 대신함', e); }
    return Array.from(t)[0];
  }
  function nameAround(av) {
    var row = av.closest('.po-si'), n = row && row.querySelector('.sinfo .n');
    if (n) return n.textContent;
    var rail = av.closest('.rail-ring');  // 접힌 레일 링크의 title 은 "이름 · 상태"
    return rail ? rail.getAttribute('title') || '' : '';
  }
  function fillLetters() {
    var list = document.querySelectorAll('.po-av-letter:not([data-fixed])');
    for (var i = 0; i < list.length; i++) { var nm = nameAround(list[i]), c = nm ? letterOf(nm) || '?' : ''; if (list[i].textContent !== c) list[i].textContent = c; }  // 이름이 있는데 글자가 없으면(공백뿐) 홈 목록과 같이 ?
  }
  var letterWatch = null;
  function watchLetters() {
    if (letterWatch || typeof MutationObserver !== 'function' || !document.body) return;
    letterWatch = new MutationObserver(fillLetters);  // 글자를 쓰는 것도 변경이지만 같은 값이면 다시 쓰지 않아 한 번에 멈춘다
    letterWatch.observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ['title'] });
  }
  function letterAvatar(name) {
    var span = el('span', 'po-av po-av-letter sm', name ? letterOf(name) || '?' : '');
    span.setAttribute('aria-hidden', 'true');
    if (name) span.setAttribute('data-fixed', '1'); else watchLetters();
    return span;
  }

  /* 사무실 장면(office-post.js)이 그 세션에 그리는 바로 그 사람을 따로 그린 그림(svg). 생김새(피부·머리·옷)는 세션 id 로 정해져 장면과 어긋날 수 없고(같은 코드 — BHOfficeScene.lookOf),
     몸짓은 상태를 따른다(답을 기다림 = 손 흔듦 · 막힘/확인 못 함 = 머리에 손 · 일하는 중 = 타자 · 승인 기다림 = 서 있음 · 끝 = 손 들고 활짝 · 쉼 = 찻잔).
     crop: 'bust'(머리·어깨) · 'half'(허리까지). movable 이 참이면 움직여도 되는 자리다 — 효과 강도가 차분이 아니고 움직임 줄이기가 꺼져 있을 때(animOn) 숨쉬고 깜빡이고 손을 흔든다
     (그림이 페이지에서 빠지면 번들이 스스로 멈춘다). 그 설정이 화면이 떠 있는 동안 바뀌면 이미 그려진 그림도 그 자리에서 다시 그린다(refreshPortraits).
     번들이 안 실렸거나 옛 번들이면(portrait 없음) null — 부르는 쪽이 옛 그림(라인아트·글자)으로 대신한다. */
  var drawn = typeof WeakMap === 'function' ? new WeakMap() : null, watching = false;  // drawn: 움직여도 되는 그림 → 다시 그릴 때 쓸 값
  function portraitOf(sessionId, state, crop, movable) {
    var O = window.BHOfficeScene;
    if (!O || typeof O.portrait !== 'function') return null;
    try {
      var id = String(sessionId == null ? '' : sessionId), move = !!movable && animOn();
      var svg = O.portrait(id, { state: state, crop: crop, animate: move });
      if (!svg) return null;
      if (svg.setAttribute) svg.setAttribute('preserveAspectRatio', 'xMidYMax slice');  // 칸 비율이 그림(0.85 : 1)과 조금 달라도 빈 띠 없이 채우고 아래를 맞춘다
      if (svg.setAttribute) svg.setAttribute('data-portrait', [id, state, crop, move ? 1 : 0].join('|'));  // 이 그림이 누구인지. 목록을 다시 그릴 때(app.js patchNode) 안을 고치지 않고 통째로 두거나 바꾼다 — 움직이는 그림은 자기 팔·머리 요소를 쥐고 있어 안을 고치면 머리에 팔 동작이 들어가 얼굴이 사라진다
      if (movable && drawn) { drawn.set(svg, { id: id, state: state, crop: crop, move: move }); watchMotion(); }
      return svg;
    } catch (e) { console.warn('세션 프로필 그림을 그리지 못해 옛 그림으로 대신함', e); return null; }
  }
  /* 효과 강도·움직임 줄이기가 바뀌면 화면에 있는 그림 가운데 움직임이 지금 설정과 다른 것만 새로 그려 갈아 끼운다(차분으로 바꿨는데 계속 손을 흔들지 않게). */
  function refreshPortraits() {
    if (!drawn || typeof document.querySelectorAll !== 'function') return;
    var list = document.querySelectorAll('.po-av-pic > svg'), on = animOn();
    for (var i = 0; i < list.length; i++) {
      var old = list[i], was = drawn.get(old);
      if (!was || was.move === on || !old.parentNode) continue;
      var fresh = portraitOf(was.id, was.state, was.crop, true);
      if (fresh) old.parentNode.replaceChild(fresh, old);
    }
  }
  function watchMotion() {
    if (watching || typeof document.addEventListener !== 'function') return;
    watching = true;
    document.addEventListener('bh-pref', function (ev) { if (ev && ev.detail === 'fx') refreshPortraits(); });
    var mq = typeof matchMedia === 'function' ? matchMedia('(prefers-reduced-motion: reduce)') : null;
    if (mq && mq.addEventListener) mq.addEventListener('change', refreshPortraits);
  }

  /* 세션 사람 아바타(span.po-av). 어느 화면에서든 사무실 장면의 그 사람이다(portraitOf). 바탕색은 상태 갈래(toneOf)다.
     opts.size: 'sm'(30×36, 목록 줄 — 세션이 100개가 넘을 수 있어 움직이지 않는다) · 'lg'(88×104, 세션 머리, 허리까지) · 생략(34×40, 카드 머리).
     opts.still: 참이면 안 움직인다. Post 가 아니어도 만들 수 있지만 보이는 것은 Post 일 때뿐이다(CSS).
     번들이 없으면 옛 그림이다: 'sm' 는 글자 아바타(opts.name 의 첫 글자 — 위 letterAvatar), 나머지는 라인아트 직원(personOf). */
  /* 상태 표시 배지(18px 원) 하나: 범례 · 세션 목록 · 머리 줄 · 단계 표 · 파이프라인이 같이 쓴다(studio 디자인 3 R25) */
  var SVGNS = 'http://www.w3.org/2000/svg';
  function badge(kind, tone) {
    var ic = PL.iconOf(kind, tone), el = document.createElement('i');
    el.className = 'po-st po-st-' + kind + (ic ? ' po-st-ic' : '');
    el.setAttribute('data-ui', 'badge'); el.setAttribute('aria-hidden', 'true');
    if (tone) el.setAttribute('data-color-role', tone);
    if (!ic) { el.textContent = PL.glyphOf(kind, tone); return el; }
    var svg = document.createElementNS(SVGNS, 'svg');
    svg.setAttribute('viewBox', '0 0 18 18'); svg.setAttribute('width', '18'); svg.setAttribute('height', '18'); svg.setAttribute('class', 'sti sti-k-' + ic);
    PL.ICON[ic].forEach(function (p) {
      var n = document.createElementNS(SVGNS, p[0]);
      Object.keys(p[1]).forEach(function (k) { n.setAttribute(k, p[1][k]); });
      n.setAttribute('class', p[2]); svg.appendChild(n);
    });
    el.appendChild(svg);
    return el;
  }
  /* 컨텍스트 사용량(studio 디자인 3 R16~R18, UI_RULES R-RING-1): % 를 알면 16px 링 + 「31%」, 토큰 수만 알면 「기억 3만」, 모르면 그리지 않는다 */
  function ctx(m) {
    if (!m || (m.kind !== 'pct' && m.kind !== 'tokens')) return null;
    if (m.kind === 'tokens') {
      var tx = '기억 ' + (m.tokens >= 10000 ? Math.round(m.tokens / 10000) + '만' : '<1만');
      var t = el('span', 'po-ctx', tx);
      t.setAttribute('role', 'img'); t.setAttribute('aria-label', tx); t.setAttribute('title', m.title);
      return t;
    }
    var box = el('span', 'po-ctx' + (m.level ? ' ' + m.level : ''));
    box.setAttribute('role', 'img'); box.setAttribute('aria-label', '기억 ' + m.pct + '%'); box.setAttribute('title', m.title);
    var svg = document.createElementNS(SVGNS, 'svg');
    svg.setAttribute('class', 'po-ctx-ring'); svg.setAttribute('viewBox', '0 0 16 16'); svg.setAttribute('width', '16'); svg.setAttribute('height', '16'); svg.setAttribute('aria-hidden', 'true');
    var tr = document.createElementNS(SVGNS, 'circle');
    tr.setAttribute('class', 'po-ctx-tr'); tr.setAttribute('cx', '8'); tr.setAttribute('cy', '8'); tr.setAttribute('r', '6.5');
    svg.appendChild(tr);
    if (m.pct > 0) {
      var C = 2 * Math.PI * 6.5, ar = document.createElementNS(SVGNS, 'circle');
      ar.setAttribute('class', 'po-ctx-ar'); ar.setAttribute('cx', '8'); ar.setAttribute('cy', '8'); ar.setAttribute('r', '6.5');
      ar.setAttribute('transform', 'rotate(-90 8 8)'); ar.setAttribute('stroke-dasharray', (C * m.pct / 100).toFixed(1) + ' ' + C.toFixed(1));
      svg.appendChild(ar);
    }
    box.appendChild(svg);
    box.appendChild(el('span', 'po-ctx-n', m.pct + '%'));
    return box;
  }
  function avatar(sessionId, state, opts) {
    var size = opts && opts.size, tone = PL.toneOf(state);
    var pic = portraitOf(sessionId, state, size === 'lg' ? 'half' : 'bust', size !== 'sm' && !(opts && opts.still));
    if (pic) {
      var box = el('span', 'po-av po-av-pic' + (tone ? ' po-av-' + tone : '') + (size ? ' ' + size : ''));
      box.setAttribute('aria-hidden', 'true');
      box.appendChild(pic);
      return box;
    }
    if (size === 'sm') return letterAvatar(opts.name);
    var who = PL.personOf(sessionId), pose = PL.poseOf(state);
    var span = el('span', 'po-av' + (tone ? ' po-av-' + tone : '') + (size ? ' ' + size : '') + (who === 'kid' ? ' is-kid' : ''));  // 어린이 그림은 작게 그려져 있어 자르는 자리가 다르다(theme-post.css)
    span.setAttribute('aria-hidden', 'true');
    function img(n, cls) { var im = new Image(); im.alt = ''; im.decoding = 'async'; im.src = BASE + 'people/' + who + '/' + n + '.svg'; if (cls) im.className = cls; span.appendChild(im); }
    img(pose === 'ask' ? 'ask-1' : pose === 'stuck' ? 'stuck-1' : pose === 'walk' ? 'walk-1' : pose);
    if (pose === 'ask' && animOn()) img('ask-2', 'po-av-b');  // 두 장을 번갈아 손을 흔든다. 움직임 줄이기·차분이면 한 장
    return span;
  }

  /* 다른 화면이 쓰는 것: personOf·stateOf·stationOf(post-logic.js 와 같은 함수), avatar, portraitOf, isPost, STEP(단계 이름·풀이) */
  window.BHPostScene = { attach: attach, STEP: STEP, avatar: avatar, portraitOf: portraitOf, isPost: isPost, calm: calm, animOn: animOn, letterOf: letterOf, personOf: PL.personOf, stateOf: PL.stateOf, stationOf: PL.stationOf, poseOf: PL.poseOf, LABEL: PL.LABEL, GLYPH: PL.GLYPH, badge: badge, ctx: ctx };
})();
