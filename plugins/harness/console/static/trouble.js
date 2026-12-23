/* 문제·해결 기록 화면 셋(시안 G-20 목록 · G-21 한 건 · G-22 새 기록, #733). 서버 API 는 trouble.py. 글은 모두 textContent 로만 넣는다. */
(function () {
  'use strict';
  var UI = window.UI;
  var CHIP_ROLE = { ok: 'success', warn: 'warning', unk: 'unknown', err: 'danger', fail: 'danger' };  // 옛 태그 톤 -> Chip 역할. 글에 기호가 이미 있으면 Chip 이 더 붙이지 않고, 없으면 Cozy Office 에서만 역할 기호를 붙인다
  function chipOf(tone, text, legacy) { return UI.Chip({ role: CHIP_ROLE[tone] || 'neutral', text: text, legacy: legacy }); }
  // 고르기 칩(선택지): 고른 것은 aria-pressed 로 표시한다(Option, R-STATE-1)
  function pickBtn(on, text, legacy, onClick) { return UI.Option({ size: 'sm', legacy: legacy, selected: on, text: text, onClick: onClick }); }
  function goClick(go) {  // app.js onLinkClick 과 같은 약속(수정키·가운데 단추는 브라우저에 맡긴다)
    return function (e) {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      e.preventDefault(); go(e.currentTarget.getAttribute('href'));
    };
  }

  var STAGES = ['개발', '문서 검사', 'SAP 운송', '배포', '기타'];
  var KIND = {
    open: { tag: null, dot: 'tb-d-open' },
    try: { tag: '시도 · 안 됨', cls: 'fail', dot: 'tb-d-fail' },
    candidate: { tag: '해결 후보', cls: 'warn', dot: 'tb-d-warn' },
    solved: { tag: '해결', cls: 'ok', dot: 'tb-d-ok' },
    note: { tag: null, dot: 'tb-d-open' }
  };
  var DRAFT_KEY = 'bh-trouble-draft';
  var SEEN_KEY = 'bh-trouble-prfail', SKIP_KEY = 'bh-trouble-skip';  // 세션 화면: 검사 실패로 본 PR · 기록 제안을 넘긴 것

  function dateText(iso) {
    var d = new Date(iso);
    if (isNaN(d.getTime())) return '';
    var m = d.getMonth() + 1, day = d.getDate();
    return (m < 10 ? '0' : '') + m + '-' + (day < 10 ? '0' : '') + day;
  }
  function itemHref(repo, number) { return '/troubles/' + repo.split('/').map(encodeURIComponent).join('/') + '/' + number; }
  function counts(it) {
    var parts = [];
    if (it.tries) parts.push('시도 ' + it.tries);
    if (it.candidates) parts.push('후보 ' + it.candidates);
    if (it.solvedNotes) parts.push('해결 ' + it.solvedNotes);
    return parts.join(' · ');
  }
  // 비밀처럼 보이는 값은 입력칸에서도 화면에서도 `••••••••` 로 바꾼다(flow-logic.js 의 maskSecrets, 서버 trouble.py 와 같은 규칙).
  var MASK_NOTE = '비밀처럼 보이는 값을 가렸어요.';
  function M(t) { return window.BHLogic && window.BHLogic.maskSecrets ? window.BHLogic.maskSecrets(t) : String(t == null ? '' : t); }
  function stored(key) { try { return window.localStorage.getItem(key); } catch (e) { return null; } }
  function store(key, value) {
    try { if (value == null) window.localStorage.removeItem(key); else window.localStorage.setItem(key, value); } catch (e) { return false; }
    return true;
  }

  function create(kit) {
    var h = kit.h, clear = kit.clear, api = kit.api, qs = kit.qs, link = kit.link, linkButton = kit.linkButton, go = kit.go;
    var filter = { status: 'all', q: '', project: '', author: '' };
    var carry = { warnings: [], landed: '' };  /* 방금 올린 기록의 경고를 한 건 화면이 한 번 보여 준다 */

    function chip(done) { return UI.Chip({ role: done ? 'success' : 'neutral', text: done ? '해결됨' : '아직 안 풀림', legacy: done ? 'tag ok' : 'tag' }); }
    function waitFor(fetch, draw, state) {
      var tries = 0, mine = state.seq = (state.seq || 0) + 1;  // 찾기·거르기를 잇달아 하면 늦게 온 옛 응답이 새 결과를 덮지 않게 마지막 요청만 그린다
      function once() {
        if (state.dead || state.seq !== mine) return;
        fetch().then(function (data) {
          if (state.dead || state.seq !== mine) return;
          draw(data);
          if (data && data.loading && tries++ < 30) state.timer = setTimeout(once, 1500);
        }, function (e) { if (!state.dead && state.seq === mine) draw(null, e); });
      }
      once();
    }
    // Post: 화면을 통째로 다시 그려도(거르기·찾기·종류 고르기·올린 뒤 다시 읽기) 키보드로 누르던 칸에 포커스가 남게 한다. 새로 그린 노드는 포커스가 없어 body 로 떨어진다.
    // 칸을 알아보는 값: 입력칸은 id·aria-label, 단추는 모양(태그·class·글).
    function isPostNow() { return !!(window.BH && window.BH.getTheme && window.BH.getTheme() === 'post'); }
    function focusKey(page) {
      var a = document.activeElement;
      if (!a || !page.contains(a) || !isPostNow()) return null;
      if (a.id) return ['id', a.id];
      if (a.getAttribute('aria-label') && /^(SELECT|TEXTAREA|INPUT)$/.test(a.tagName)) return ['label', a.tagName, a.getAttribute('aria-label')];
      if (a.tagName === 'BUTTON') return ['button', a.className, a.textContent, sameButtons(page, a.className, a.textContent).indexOf(a)];  // 같은 단추가 여럿(후보마다 '이걸로 해결')이면 몇 번째인지까지
      return null;
    }
    function sameButtons(page, cls, text) { return [].filter.call(page.querySelectorAll('button'), function (n) { return n.className === cls && n.textContent === text; }); }
    function focusBack(page, key) {
      if (!key) return;
      var found = null;
      if (key[0] === 'id') found = document.getElementById(key[1]);
      else if (key[0] === 'label') found = [].filter.call(page.querySelectorAll(key[1].toLowerCase()), function (n) { return n.getAttribute('aria-label') === key[2]; })[0];
      else found = sameButtons(page, key[1], key[2])[key[3]];
      if (found && !found.disabled && page.contains(found)) found.focus({ preventScroll: true });
    }
    function errBox(e, title) {
      var msg = e && e.status === 404 ? e.message : (e && e.message) || '읽지 못했어요';
      return UI.Notice({ role: 'unknown', legacy: 'tb-empty tb-unk', children: [h('span', { class: 'tb-unk-t', text: '? 확인 못 함' }), ' · ' + (title || '') + msg] });
    }
    function selectPill(id, label, value, options, onPick) {
      if (isPostNow()) {  // Post: 직접 그린 고르기 칸(R14~R17). 글에 「이름 · 값」 을 같이 적어 보이는 이름이 곧 칸의 이름이다(main 의 말씨 그대로)
        return kit.combo({ id: id, value: value, ariaLabel: label, title: label,
          options: [{ value: '', text: label + ' · 전체' }].concat(options.map(function (o) { return { value: o.value, text: label + ' · ' + o.text }; })),
          onChange: onPick });
      }
      // Sauce: main 의 기본 select 그대로(R-SAUCE-1)
      var sel = h('select', { class: 'tb-selnat', 'aria-label': label }, h('option', { value: '', text: '전체' }),
        options.map(function (o) { return h('option', { value: o.value, text: o.text }); }));
      sel.value = value;
      sel.addEventListener('change', function () { onPick(sel.value); });
      var cur = options.filter(function (o) { return o.value === value; })[0];
      return h('label', { class: 'qopt tb-sel' }, h('span', { text: label + ' · ' + (cur ? cur.text : '전체') + ' ▾' }), sel);
    }

    /* ---------- G-20 목록 ---------- */
    function listView(root) {
      var state = { dead: false, timer: null }, page = h('div', { class: 'tb-page' });
      root.appendChild(page);
      /* Cozy Office: 위 프로젝트 고르기를 따른다(2026-12-02 사용자 지적 — daon 을 골라도 모든 저장소 기록이 섞여 보였다. 홈 칸(J11)만 거르고 이 화면은 거르지 않았다).
         kit.troubleScope(): null 이면 모든 저장소(이 화면의 「프로젝트」 고르기로 거른다), 'wait' 면 저장소 판정 전, { key, has(root) } 면 그 저장소만.
         그 저장소의 기록 폴더(projects[].root)를 찾아 slug 로 서버에 다시 묻고, 머리 숫자(기록 · 이번 달 · 안 풀림 · 해결됨 · 단계)도 그 저장소 기록으로 센다. */
      function scopeNow() { return kit.troubleScope ? kit.troubleScope() : null; }
      function scopeKeyOf(sc) { return sc === 'wait' ? 'wait' : sc ? sc.key : ''; }
      var shownScope = scopeKeyOf(scopeNow());
      var WAITING = { loading: true, roots: 0, projects: [], authors: [], items: [], matched: 0, stats: { total: 0, month: 0, open: 0, solved: 0, topStage: '', truncated: [], limit: 0 } };
      function statsOf(items, base) {
        var now = new Date(), stages = {};
        items.forEach(function (i) { if (i.stage) stages[i.stage] = (stages[i.stage] || 0) + 1; });
        var top = '';
        Object.keys(stages).forEach(function (k) {  // 서버 a_list 와 같은 규칙: 많은 것, 같으면 STAGES 앞쪽
          var rank = function (x) { var i = STAGES.indexOf(x); return i < 0 ? 99 : i; };
          if (!top || stages[k] > stages[top] || (stages[k] === stages[top] && rank(k) < rank(top))) top = k;
        });
        return { total: items.length, month: items.filter(function (i) { var t = new Date(i.createdAt); return !isNaN(t.getTime()) && t.getFullYear() === now.getFullYear() && t.getMonth() === now.getMonth(); }).length,
          open: items.filter(function (i) { return !i.solved; }).length, solved: items.filter(function (i) { return i.solved; }).length, topStage: top,
          truncated: (base.truncated || []), limit: base.limit };
      }
      function fetchScoped(sc, query) {
        if (sc === 'wait') return Promise.resolve(WAITING);  // waitFor 가 1.5초 뒤 다시 묻는다
        if (!sc) return api('GET', '/api/trouble' + qs(query));
        return api('GET', '/api/trouble' + qs({ limit: 1, refresh: query.refresh })).then(function (b) {
          var mine = (b.projects || []).filter(function (p) { return p && sc.has(p.root); });
          var slug = (mine.filter(function (p) { return p.ok && p.slug; })[0] || {}).slug;
          var only = function (d) { return Object.assign({}, d, { projects: mine }); };
          if (!slug) return only({ loading: b.loading, roots: b.roots, authors: [], items: [], matched: 0, stats: statsOf([], b.stats || {}) });
          var all = api('GET', '/api/trouble' + qs({ project: slug, limit: 200 }));
          var shown = api('GET', '/api/trouble' + qs({ status: query.status, q: query.q, author: query.author, project: slug }));
          return Promise.all([all, shown]).then(function (r) {
            var items = r[0].items || [];
            var st = statsOf(items, r[0].stats || {});
            st.truncated = (r[0].stats && r[0].stats.truncated || []).filter(function (n) { return mine.some(function (p) { return p.name === n; }); });
            return only(Object.assign({}, r[1], { loading: b.loading || r[0].loading || r[1].loading, stats: st,
              authors: items.map(function (i) { return i.author; }).filter(function (a, k, xs) { return a && xs.indexOf(a) === k; }).sort() }));
          });
        });
      }
      function reload(refresh) {
        clearTimeout(state.timer);
        var sc = scopeNow(); shownScope = scopeKeyOf(sc);
        var query = { status: filter.status, q: filter.q, project: sc ? '' : filter.project, author: filter.author, refresh: refresh ? '1' : '' };
        waitFor(function () {
          var now = scopeNow();
          if (scopeKeyOf(now) !== shownScope) { shownScope = scopeKeyOf(now); sc = now; }  // 판정이 끝나 'wait' 에서 저장소로 바뀌었다
          return fetchScoped(sc, query).then(function (d) { query.refresh = ''; return d; });
        }, draw, state);
      }
      function search() { filter.q = input.value.trim(); reload(false); }
      var input = h('input', { class: 'comp-in', 'data-ui': 'field-inner', id: 'tb-q', placeholder: '오류 문구나 키워드로 찾기', value: filter.q });
      input.addEventListener('keydown', function (e) { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); search(); } });

      // 찾기칸에 한글을 조합하는 동안 목록을 다시 그리면(읽는 중 폴링) 입력칸이 떼어졌다 붙어 조합이 끊긴다. 조합이 끝날 때까지 미루고, 끝나면 마지막 것만 그린다.
      var composing = false, deferred = null;
      input.addEventListener('compositionstart', function () { composing = true; });
      input.addEventListener('compositionend', function () { composing = false; if (deferred) { var x = deferred; deferred = null; draw(x[0], x[1]); } });
      function draw(d, e) {
        if (composing && input.isConnected) { deferred = [d, e]; return; }
        var key = focusKey(page);
        drawNow(d, e);
        focusBack(page, key);
      }
      function drawNow(d, e) {
        clear(page);
        if (!d) {
          page.appendChild(h('section', { class: 'light' }, errBox(e, '기록 목록을 ')));
          return;
        }
        var ok = d.projects.filter(function (p) { return p.ok; }), bad = d.projects.filter(function (p) { return !p.ok; });
        var st = d.stats, post = isPostNow();
        // Post(C-TRB-1): 눈썹 글 없이 제목 「문제 해결 기록」 + 한 줄. Sauce 는 main 의 머리 그대로(R-SAUCE-1)
        page.appendChild(h('div', { class: 'ptitle' }, post ? null : h('span', { class: 'eb', text: '문제·해결 기록' }), h('h1', { text: post ? '문제 해결 기록' : '팀이 겪은 문제와 푼 방법' }),
          h('span', { class: 'line', text: d.loading && !d.projects.length ? '읽는 중이에요' : '프로젝트 ' + ok.length + '곳 · 기록 ' + st.total + '건' + (isPostNow() ? '' : ' · 아직 안 풀린 것 ' + st.open) +  // Post: 안 풀린 수는 바로 아래 「안 풀림」 칸 한 곳에만
            (st.truncated && st.truncated.length ? ' (최근 ' + st.limit + '건만 읽은 곳 있음)' : '') })));
        page.appendChild(h('div', { class: 'strip' },
          h('div', null, h('span', { class: 'eb', text: '이번 달 기록' }), h('data', { class: 'x', text: String(st.month) })),
          h('div', null, h('span', { class: 'eb', text: post ? '안 풀림' : '아직 안 풀림' }), h('data', { class: 'x' + (st.open ? ' w' : ''), text: String(st.open) })),
          h('div', null, h('span', { class: 'eb', text: '해결됨' }), h('data', { class: 'x', text: String(st.solved) })),
          h('div', null, h('span', { class: 'eb', text: post ? '자주 막히는 단계' : '많이 겪은 단계' }), h('data', { class: 'x', text: st.topStage || '-' }))));
        var light = h('section', { class: 'light tb-light' });
        var seg = UI.Segmented({ label: '상태', legacy: 'seg', value: filter.status, onChange: function (v) { filter.status = v; reload(false); },
          options: [['all', '전체'], ['open', '아직'], ['solved', '해결됨']].map(function (o) { return { value: o[0], text: o[1] }; }) });
        light.appendChild(h('div', { class: 'tb-bar' },
          h('div', { class: 'comp tb-find', 'data-ui': 'field-box' }, h('label', { for: 'tb-q', class: 'sr-only', text: '기록 찾기' }), input,
            UI.Button({ variant: 'primary', legacy: 'pill dark', text: '찾기', onClick: search })),
          seg,
          h('div', { class: 'qo' },
            scopeNow() ? null : selectPill('tb-project', '프로젝트', filter.project, ok.map(function (p) { return { value: p.slug, text: p.name }; }), function (v) { filter.project = v; reload(false); }),  // 위에서 프로젝트를 골랐으면 이 칸은 두지 않는다(모든 저장소일 때만)
            selectPill('tb-author', '쓴 사람', filter.author, d.authors.map(function (a) { return { value: a, text: a }; }), function (v) { filter.author = v; reload(false); })),
          h('span', { class: 'tb-sp' }),
          linkButton('/troubles/new', { variant: 'primary', legacy: 'pill acc', text: '+ 새 기록' })));
        var rows = h('div');
        d.items.forEach(function (it) {
          rows.appendChild(link(itemHref(it.repo, it.number), { class: 'rec' },
            chip(it.solved),
            h('div', null, h('b', { text: M(it.title) }), h('small', { text: [it.project, it.pr ? 'PR #' + it.pr + (it.prTitle ? ' ' + it.prTitle : '') : 'PR 없음',
              '단계 ' + (it.stage || '-'), it.author, dateText(it.createdAt)].join(' · ') })),
            h('span', { class: 'cnt', text: counts(it) })));
        });
        if (!d.items.length && !d.loading) {
          var msg = !d.roots ? '아직 열어 본 프로젝트 폴더가 없어요. 새 작업을 시작하면 그 폴더의 기록이 여기 모여요.'
            : !st.total && !bad.length ? '아직 기록이 없어요. 문제를 겪으면 [+ 새 기록] 으로 남겨 주세요.'
            : st.total ? '조건에 맞는 기록이 없어요.' : '';
          if (msg) rows.appendChild(UI.EmptyState({ legacy: 'tb-empty', text: msg }));
        }
        if (d.loading && !d.items.length) rows.appendChild(UI.Loading({ legacy: 'tb-empty', text: 'GitHub 에서 읽는 중이에요…' }));
        light.appendChild(rows);
        bad.forEach(function (p) {
          light.appendChild(UI.Row({ legacy: 'tb-empty', children: [h('span', null, h('span', { class: 'tb-unk-t', text: '? 확인 못 함' }), ' · ' + p.name + (isPostNow() ? ' · ' : ' · 확인 못 함 · ') + p.reason),  // Post: 앞 표시(? 확인 못 함)와 같은 말을 한 줄에 두 번 쓰지 않는다
            UI.Button({ variant: 'secondary', size: 'sm', legacy: 'tb-again ui-row-end', text: '다시 확인하기', onClick: function () { reload(true); } })] }));
        });
        if (d.items.length || ok.length) {
          light.appendChild(h('span', { class: 'tb-foot', text: '최근 순 ' + d.items.length + '건을 보는 중' + (d.matched > d.items.length ? ' (맞는 ' + d.matched + '건 중)' : '') +
            (bad.length && ok.length ? ' · ' + ok.map(function (p) { return p.name; }).join(', ') + ' 기록만 읽었어요' : '') +
            (st.truncated && st.truncated.length ? ' · ' + st.truncated.join(', ') + ' 은 최근 ' + st.limit + '건만 읽었어요' : '') }));
        }
        page.appendChild(light);
      }
      reload(false);
      return { title: function () { return isPostNow() ? '문제 해결 기록' : '문제·해결 기록'; }, destroy: function () { state.dead = true; clearTimeout(state.timer); },
        onData: function () { if (scopeKeyOf(scopeNow()) !== shownScope) reload(false); } };  // 위에서 고른 프로젝트가 바뀌었을 때만 다시 읽는다(세션 자료가 올 때마다 부른다)
    }

    /* ---------- G-21 한 건 ---------- */
    function itemView(root, repo, number) {
      var state = { dead: false }, page = h('div', { class: 'tb-page' }), title = '문제·해결 기록';
      var compose = { kind: 'candidate', text: '', busy: false, note: '' };
      var after = carry.landed && carry.landed === itemHref(repo, number) ? 'title' : '';  // Post: 누른 단추가 비활성이 되거나 사라지면 다시 그린 뒤 이어 갈 자리('title' 제목 · 'text' 이야기 칸 · 'resolve:N' N번째 [이걸로 해결])
      carry.landed = '';  // 올린 바로 그 기록 화면만 제목으로 포커스를 받는다(다른 기록을 먼저 열면 이 표시는 버린다)
      root.appendChild(page);
      page.appendChild(kit.loadingBox('기록을 읽는 중이에요'));

      function post(path, body) { return api('POST', path, body); }
      function afterWrite(res) {
        compose.busy = false;
        compose.note = res.warnings && res.warnings.length ? res.warnings.join(' · ') : '';
        if (!compose.note) compose.text = '';
        fetchItem();
      }
      function failed(e) { compose.busy = false; compose.note = e.message; fetchItem(); }
      function fetchItem() {
        api('GET', '/api/trouble/item' + qs({ repo: repo, number: number })).then(function (d) { if (!state.dead) draw(d); }, function (e) {
          if (state.dead) return;
          clear(page);
          // ui-allow R-FEEDBACK-1: 빈 상태 표시가 아니라 이 화면의 제목 h1 이다(오류 설명은 아래 errBox)
          page.appendChild(h('div', { class: 'ptitle' }, h('span', { class: 'eb', text: '기록 번호 #' + number }), h('h1', { text: e.status === 404 ? '이 기록을 찾지 못했어요' : '기록을 읽지 못했어요' })));
          page.appendChild(h('section', { class: 'light' }, errBox(e, ''), linkButton('/troubles', { variant: 'secondary', legacy: 'linkbtn', text: '목록으로' })));
        });
      }
      function summaryRow(label, content) {
        // Cozy Office(2026-12-02 사용자 지시, 팀 기록 상세 규칙 적용): 라벨(12/600 muted) 위 · 값 아래 한 단, 설정 화면의 .po-kv 와 같은 부품
        if (isPostNow()) return h('div', { class: 'po-kv' }, h('span', { class: 'po-kv-k', text: label }), content);
        return h('div', { class: 'set tb-set96' }, h('span', { class: 'tb-lm', text: label }), content || h('span', { class: 'tb-lm', text: '' }));
      }
      // 카드 이름: Cozy Office 는 카드 제목 h2(16/600, R-TYPE-3), Sauce 는 종전 눈썹 글
      function cardHead(text) { return isPostNow() ? h('h2', { class: 'po-tb-h', text: text }) : h('span', { class: 'eb', text: text }); }
      function draw(d) {
        var key = focusKey(page), then = after;
        after = '';
        drawNow(d);
        focusBack(page, key);
        if (then && isPostNow() && !page.contains(document.activeElement)) focusAfter(then, d);
      }
      // [올리기] 는 비활성이 되며 포커스를 잃고, [이걸로 해결] 은 해결되면 사라진다 — 그래서 누른 단추를 되찾지 않고 이어 쓸 자리로 보낸다. 새 기록에서 막 넘어왔을 땐 제목.
      function focusAfter(then, d) {
        var el = null;
        if (then === 'text') el = page.querySelector('textarea[aria-label="내 이야기"]');
        else if (then.indexOf('resolve:') === 0 && !d.solved) el = page.querySelectorAll('button.tb-small')[Number(then.slice(8))];
        if (!el && then !== 'text') { el = page.querySelector('h1'); if (el) el.setAttribute('tabindex', '-1'); }
        if (el && !el.disabled) el.focus({ preventScroll: then === 'text' });
      }
      function drawNow(d) {
        title = '기록 #' + d.number + ' ' + M(d.title);
        clear(page);
        var cozy = isPostNow();
        var meta = h('div', { class: 'tb-meta' }, chip(d.solved));
        if (d.prNumber) {
          var prText = 'PR #' + d.prNumber + (d.prTitle ? ' ' + d.prTitle : '');
          var prChip = UI.Chip({ role: 'neutral', text: prText, legacy: 'tag tb-dk', attrs: cozy ? { title: prText } : null });
          if (cozy) {  // 긴 PR 제목은 칩 안에서 말줄임(칩 높이 · 글자는 다른 칩과 같고, 전체 글은 툴팁)
            var last = prChip.lastChild;
            prChip.replaceChild(h('span', { class: 'po-tb-trunc', text: last.textContent }), last);
            prChip.classList.add('po-tb-prchip');
          }
          meta.appendChild(prChip);
        }
        meta.appendChild(UI.Chip({ role: 'neutral', text: '단계 ' + (d.stage || '-'), legacy: 'tag tb-dk' }));
        meta.appendChild(h('span', { class: 'tb-by', text: d.author + ' · ' + dateText(d.createdAt) }));
        page.appendChild(h('div', { class: 'ptitle' }, h('span', { class: 'eb', text: '기록 번호 #' + d.number + ' · 프로젝트 ' + d.project }), h('h1', { text: M(d.title) }), meta));

        var left = h('div', { class: 'tb-left' }), right = h('div', { class: 'tb-right' });
        if (carry.warnings.length) {
          left.appendChild(h('div', { class: 'tb-bad', role: 'status' }, chipOf('fail', '! 일부만 됐어요', 'tagx fail'), h('span', { text: carry.warnings.join(' · ') })));
          carry.warnings = [];
        }
        var rows = [
          summaryRow('증상', cozy ? (d.symptom ? h('pre', { class: 'po-tb-code', text: M(d.symptom) }) : h('span', { class: 'po-kv-v', text: '(적지 않았어요)' }))
            : h('span', { class: 'mono tb-sym', text: M(d.symptom) || '(적지 않았어요)' })),
          summaryRow('원인', h('span', { class: cozy ? 'po-kv-v' : null, text: M(d.cause) || '아직 몰라요' })),
          summaryRow('해결 방법', d.solution ? h('span', { class: cozy ? 'po-kv-v' : null, text: M(d.solution) }) :
            h('span', { class: cozy ? 'po-tb-none' : 'tb-lm', text: "아직 없어요. 아래 후보에서 '이걸로 해결하기' 를 누르면 여기 채워져요" }))];
        left.appendChild(h('div', { class: 'lt' }, cardHead('요약'), cozy ? h('div', { class: 'po-kvlist' }, rows) : rows));
        var hist = h('div', { class: 'lt' }, cardHead('이력'));
        d.history.forEach(function (c) {
          if (cozy) { hist.appendChild(postHistRow(c)); return; }
          var k = KIND[c.kind] || KIND.note, text = h('span');
          if (k.tag) { text.appendChild(chipOf(k.cls, k.tag, 'tagx ' + k.cls)); text.appendChild(h('br')); }
          text.appendChild(document.createTextNode(M(c.text)));
          if (c.kind === 'candidate' && !d.solved) {
            text.appendChild(UI.ButtonGroup({ legacy: 'acts', children: [UI.Button({ variant: 'primary', size: 'sm', legacy: 'pill dark tb-small', text: '이걸로 해결하기', disabled: compose.busy, onClick: function (ev) {
              compose.busy = true; compose.note = '';
              after = 'resolve:' + [].indexOf.call(page.querySelectorAll('button.tb-small'), ev.currentTarget);
              post('/api/trouble/resolve', { repo: repo, number: Number(number), commentId: c.id }).then(afterWrite, failed);
            } })] }));
          }
          hist.appendChild(h('div', { class: 'tl' }, h('span', null, h('b', { text: dateText(c.createdAt) }), h('small', { text: c.author })), h('i', { class: 'tb-dot ' + k.dot }), text));
        });
        left.appendChild(hist);
        // Cozy Office 이력 한 줄: [날짜 · 쓴 사람] [점] [종류 칩 · 글 · 버튼] 세 칸 격자, 세 칸의 첫 줄 가운데가 한 선
        function postHistRow(c) {
          var k = KIND[c.kind] || KIND.note, body = h('div', { class: 'po-tl-body' });
          if (k.tag) body.appendChild(h('div', { class: 'po-tl-kind' }, chipOf(k.cls, k.tag, 'tagx ' + k.cls)));
          body.appendChild(h('p', { class: 'po-tl-text', text: M(c.text) }));
          if (c.kind === 'candidate' && !d.solved) {
            body.appendChild(UI.ButtonGroup({ legacy: 'acts', children: [UI.Button({ variant: 'primary', size: 'sm', legacy: 'pill dark tb-small', text: '이걸로 해결하기', disabled: compose.busy, onClick: function (ev) {
              compose.busy = true; compose.note = '';
              after = 'resolve:' + [].indexOf.call(page.querySelectorAll('button.tb-small'), ev.currentTarget);
              post('/api/trouble/resolve', { repo: repo, number: Number(number), commentId: c.id }).then(afterWrite, failed);
            } })] }));
          }
          return h('div', { class: 'po-tl' }, h('div', { class: 'po-tl-when' }, h('span', { class: 'po-tl-date', text: dateText(c.createdAt) }), h('span', { class: 'po-tl-who', text: c.author })),
            h('i', { class: 'po-tl-dot tb-dot ' + k.dot, 'aria-hidden': 'true' }), body);
        }

        var kinds = [['try', '시도해 봤어요'], ['candidate', '해결 후보'], ['solved', '해결됐어요']];
        var ta = h('textarea', { class: 'tb-fld', rows: 3, placeholder: '무엇을 해 봤는지, 어떻게 됐는지 적어 주세요. 비밀번호·키는 빼고요.', value: compose.text, 'aria-label': '내 이야기' });
        var send = UI.Button({ variant: 'primary', size: cozy ? 'sm' : null, legacy: 'pill dark', text: '올리기' });
        var kindName = (kinds.filter(function (o) { return o[0] === compose.kind; })[0] || kinds[1])[1];
        // Cozy Office: 비어 있어 [올리기] 가 꺼져 있으면 왜 꺼졌는지 힌트가 말한다(R-BTN-2 비활성 색은 그대로)
        function hintText() { return compose.note || "'" + kindName + "' 로 올라가요." + (cozy && !ta.value.trim() ? ' 내용을 적으면 올릴 수 있어요.' : ' 다르면 위에서 골라 주세요.'); }
        var hint = h(cozy ? 'p' : 'span', { class: cozy ? 'po-tb-hint' : 'tb-lm tb-hint', role: 'status' });
        var opts = cozy ? UI.Segmented({ label: '올릴 종류', legacy: 'seg po-tb-kind', value: compose.kind,
          onChange: function (v) { compose.text = ta.value; compose.kind = v; draw(d); },
          options: kinds.map(function (o) { return { value: o[0], text: o[1] }; }) })
          : h('span', { class: 'qo' }, kinds.map(function (o) {
            return pickBtn(compose.kind === o[0], o[1], 'qopt', function () { compose.text = ta.value; compose.kind = o[0]; draw(d); });
          }));
        function sync() {
          var m = M(ta.value);
          if (m !== ta.value) { ta.value = m; compose.note = MASK_NOTE; }
          compose.text = ta.value; send.disabled = compose.busy || !ta.value.trim();
          if (hint.textContent !== hintText()) hint.textContent = hintText(); }
        ta.addEventListener('input', sync);
        send.addEventListener('click', function () {
          sync(); if (send.disabled) return;
          compose.busy = true; compose.note = ''; after = 'text';
          post('/api/trouble/comment', { repo: repo, number: Number(number), kind: compose.kind, text: ta.value }).then(afterWrite, failed);
          send.disabled = true;
        });
        sync();
        // Cozy Office: 종류 고르기(Segmented) → 글 칸 → 힌트(칸 바로 아래 8, C-SESS-7) → 버튼 줄 오른쪽 끝(위 내용과 16, R-BTN-3)
        if (cozy) left.appendChild(h('div', { class: 'lt po-tb-compose' }, cardHead('내 이야기 더하기'), opts, h('div', { class: 'po-tb-field' }, ta, hint),
          UI.ButtonGroup({ legacy: 'po-tb-acts', children: [send] })));
        else left.appendChild(h('div', { class: 'lt' }, cardHead('내 이야기 더하기'), opts, ta, h('div', { class: 'tb-end' }, hint, send)));

        var pr = d.pr;
        var prCard = h('div', { class: 'lt' + (cozy ? ' po-tb-pr' : '') }, cardHead('관련 PR'));
        if (!d.prNumber) prCard.appendChild(UI.EmptyState({ legacy: cozy ? null : 'tb-lm', inline: true, text: '이 기록에는 PR 이 없어요' }));
        else if (cozy && pr && pr.state === 'ok') {  // 라벨 위 · 값 아래(.po-kv), 상자 없이. 버튼은 보조 sm 으로 카드 맨 아래 오른쪽 끝
          var checksText = pr.checks === 'pass' ? '모두 통과' : pr.checks === 'pending' ? '검사 중' : pr.checks === 'none' ? '없음' : (pr.failed || 1) + '개 실패';
          var stRole = pr.label === '머지됨' ? 'success' : pr.label === '검사 실패' ? 'danger' : pr.label === '검사 중' ? 'warning' : 'neutral';
          prCard.appendChild(h('p', { class: 'po-tb-prname', text: '#' + pr.number + ' ' + pr.title }));
          prCard.appendChild(h('div', { class: 'po-kvlist' },
            h('div', { class: 'po-kv' }, h('span', { class: 'po-kv-k', text: '상태' }), h('span', { class: 'po-tb-kvchip' }, UI.Chip({ role: stRole, text: pr.label }))),
            h('div', { class: 'po-kv' }, h('span', { class: 'po-kv-k', text: '검사' }), h('span', { class: 'po-kv-v' + (pr.checks === 'fail' ? ' po-tb-fail' : ''), text: checksText }))));
          var pu = kit.safeHttp(pr.url);
          if (pu) prCard.appendChild(UI.ButtonGroup({ legacy: 'po-tb-acts', children: [UI.Button({ href: pu, variant: 'secondary', size: 'sm', legacy: 'po-tb-propen', attrs: { target: '_blank', rel: 'noopener noreferrer' }, text: 'PR 열기' })] }));
        } else if (pr && pr.state === 'ok') {
          prCard.appendChild(h('b', { class: 'tb-b6', text: '#' + pr.number + ' ' + pr.title }));
          prCard.appendChild(h('div', { class: 'tb-row' }, h('span', { text: '상태' }), h('span', { class: pr.label === '머지됨' ? 'tag ok' : 'tag', text: pr.label })));
          var cx = h('span', { text: pr.checks === 'pass' ? '모두 통과' : pr.checks === 'pending' ? '검사 중' : pr.checks === 'none' ? '없음' : (pr.failed || 1) + '개 실패' });
          if (pr.checks === 'fail') cx.className = 'tb-bad-t';
          prCard.appendChild(h('div', { class: 'tb-row' }, h('span', { text: '검사' }), cx));
          var u = kit.safeHttp(pr.url);
          if (u) prCard.appendChild(h('div', { class: 'acts' }, UI.Button({ href: u, variant: 'secondary', legacy: 'pill line', attrs: { target: '_blank', rel: 'noopener noreferrer' }, text: 'PR 열기' })));
        } else if (pr && pr.state === 'missing') {
          prCard.appendChild(h('b', { class: 'tb-b6', text: '#' + d.prNumber }));
          prCard.appendChild(h('span', { class: 'tb-lm', text: pr.reason }));
        } else {
          prCard.appendChild(h('b', { class: 'tb-b6', text: '#' + d.prNumber + (d.prTitle ? ' ' + d.prTitle : '') }));
          prCard.appendChild(h('span', { class: 'tb-unk-t', text: '? 확인 못 함' }));
          prCard.appendChild(h('span', { class: 'tb-lm', text: pr ? pr.reason : '' }));
        }
        right.appendChild(prCard);
        var sim = h('div', { class: 'lt' }, cardHead('비슷한 기록'));
        if (d.similarOk === false) sim.appendChild(UI.Notice({ role: 'unknown', inline: true, children: [h('span', { class: 'tb-unk-t', text: '? ' }), h('span', { class: 'tb-lm', text: '비슷한 기록을 확인하지 못했어요. 목록을 읽지 못했어요' })] }));
        else if (!d.similar.length) sim.appendChild(cozy ? UI.EmptyState({ inline: true, text: '비슷한 기록이 아직 없어요' }) : h('span', { class: 'tb-lm', text: '비슷한 기록이 아직 없어요' }));
        d.similar.forEach(function (s) {
          sim.appendChild(link(itemHref(s.repo, s.number), { class: 'tb-row tb-simrow' }, h('span', { text: '#' + s.number + ' ' + M(s.title) }), chip(s.solved)));
        });
        right.appendChild(sim);
        var gh = kit.safeHttp(d.url);
        if (gh) right.appendChild(h('a', { class: 'tb-gh', href: gh, target: '_blank', rel: 'noopener noreferrer', text: 'GitHub 에서 보기 ↗' }));
        right.appendChild(h('span', { class: 'tb-note', text: '이 기록은 ' + d.project + ' 이슈 #' + d.number + ' 로 남아 있어요. 팀원 모두 볼 수 있어요.' }));
        page.appendChild(h('section', { class: 'light' }, h('div', { class: 'tb-split' }, left, right)));
      }
      fetchItem();
      return { title: function () { return title; }, destroy: function () { state.dead = true; } };
    }

    /* ---------- G-22 새 기록 ---------- */
    function newView(root, opts) {
      opts = opts || {};
      var state = { dead: false }, page = h('div', { class: 'tb-page' }), seed = {}, aiSource = '', savedNote = '';
      var f = { repo: '', pr: '', stage: STAGES[0], title: '', symptom: '', cause: '', solved: false, solution: '' };
      var prInfo = null, prTimer = null, hits = [], checkTimer = null, similarList = [], simTimer = null, busy = false, err = null, simFail = false, draftNote = '', maskNote = '';
      var projects = [];
      root.appendChild(page);
      page.appendChild(kit.loadingBox('프로젝트를 읽는 중이에요'));

      function applySeed(d) {
        ['repo', 'pr', 'stage', 'title', 'symptom', 'cause', 'solution'].forEach(function (k) { if (d[k]) f[k] = String(d[k]); });
        f.solved = d.solved === true;
        var masked = false;
        ['title', 'symptom', 'cause', 'solution'].forEach(function (k) { var m = M(f[k]); if (m !== f[k]) { f[k] = m; masked = true; } });
        if (masked) maskNote = MASK_NOTE;
      }
      function boot() {
        var saved = null;
        var pend = opts.draft ? api('GET', '/api/trouble/draft' + qs({ id: opts.draft })).then(function (d) { aiSource = (d.source && d.source.title) || ''; applySeed(d); if (d.hidden) draftNote = '초안에서 비밀처럼 보인 ' + d.hidden + '줄을 가렸어요. 필요하면 다시 적어 주세요.'; },function (e) { draftNote = '초안을 읽지 못했어요 · ' + (e && e.message || '') + ' (빈 칸에서 시작해요)'; }) : Promise.resolve();
        pend.then(function () {
          if (!opts.draft) {
            try { saved = JSON.parse(stored(DRAFT_KEY) || 'null'); } catch (e) { saved = null; }
            if (saved && typeof saved === 'object') { applySeed(saved); savedNote = '나중에 쓰려고 저장해 둔 글을 불러왔어요.'; }
          }
          return api('GET', '/api/trouble');
        }).then(function wait(d) {
          if (state.dead) return null;
          if (d.loading && !d.projects.some(function (p) { return p.ok; })) { setTimeout(function () { api('GET', '/api/trouble').then(wait, fail); }, 1200); return null; }
          projects = d.projects.filter(function (p) { return p.ok; });
          // 프로젝트 기본값: 저장해 둔 글 · 초안의 프로젝트 > 목록에서 거르고 있는 프로젝트 > 첫 프로젝트(판정 T2 — 첫 프로젝트로 두면 다른 저장소에 이슈가 올라가기 쉬웠다)
          if (!projects.some(function (p) { return p.slug === f.repo; })) f.repo = projects.some(function (p) { return p.slug === filter.project; }) ? filter.project : projects[0] ? projects[0].slug : '';
          draw();
          if (f.pr) checkPr();
          recheck(); findSimilar();
          return null;
        }).then(null, fail);
      }
      function fail(e) { if (state.dead) return; clear(page); page.appendChild(h('section', { class: 'light' }, errBox(e, '프로젝트를 '))); }

      function checkPr() {
        clearTimeout(prTimer);
        var n = f.pr.replace('#', '').trim();
        if (!/^\d+$/.test(n) || !f.repo) { prInfo = null; drawPrChip(); return; }
        prInfo = { state: 'loading' }; drawPrChip();
        prTimer = setTimeout(function () {
          api('GET', '/api/trouble/pr' + qs({ repo: f.repo, number: n })).then(function (r) { if (!state.dead && n === f.pr.replace('#', '').trim()) { prInfo = r; drawPrChip(); } },
            function (e) { prInfo = { state: 'unknown', reason: e.message }; drawPrChip(); });
        }, 400);
      }
      function recheck() {
        clearTimeout(checkTimer);
        checkTimer = setTimeout(function () {
          api('POST', '/api/trouble/check', { fields: { title: f.title, symptom: f.symptom, cause: f.cause, solution: f.solution } }).then(function (r) {
            if (state.dead) return;
            hits = r.hits || []; drawBad(); drawMirror(); drawSubmit(); drawPreview();
          }, function (e) { hits = [{ field: '', line: 0, label: '비밀 검사를 못 했어요 · ' + e.message, unknown: true }]; drawBad(); drawSubmit(); });
        }, 300);
      }
      function findSimilar() {
        clearTimeout(simTimer);
        simTimer = setTimeout(function () {
          var text = f.title + ' ' + (f.symptom.split('\n')[0] || '');
          if (text.trim().length < 4) { similarList = []; drawSimilar(); return; }
          // 판정 T2: 쓰는 동안에도 모든 프로젝트에서 찾는다 — 기록 화면 · 목록과 같은 범위. 같은 문제(gitleaks · 권한 · 훅)는 프로젝트를 넘어 반복된다
          api('GET', '/api/trouble/similar' + qs({ q: text })).then(function (r) { if (!state.dead) { similarList = r.items || []; simFail = r.ok === false; drawSimilar(); } }, function () { similarList = []; simFail = true; drawSimilar(); });
        }, 500);
      }

      var slots = {};
      function slot(name, cls) { return (slots[name] = h('div', { class: cls || '' })); }
      function setField(k, v) { f[k] = v; recheck(); drawBad(); drawPreview(); drawSubmit(); if (k === 'title' || k === 'symptom') findSimilar(); }  // drawBad: 가린 줄 카드는 서버 검사를 기다리지 않고 바로 보인다
      // 칸 이름(aria-label). Sauce 는 영어 키 그대로(기존 시험이 잡는다), Post 는 스크린 리더가 읽을 말로.
      var FIELD_NAME = { symptom: '증상', cause: '원인', solution: '해결 방법' };
      function fieldLabel(k) { return isPostNow() && FIELD_NAME[k] ? FIELD_NAME[k] : k; }
      function textarea(k, rows, extra) {
        var ta = h('textarea', { class: 'tb-fld' + (extra ? ' ' + extra : ''), rows: rows, value: f[k], 'aria-label': fieldLabel(k) });
        function grow() { ta.style.height = ''; if (ta.scrollHeight > ta.clientHeight + 1) ta.style.height = ta.scrollHeight + 2 + 'px'; }
        ta.addEventListener('input', function () { setField(k, maskInput(ta)); grow(); });
        setTimeout(grow, 0);
        return ta;
      }
      // 입력칸 값에서 비밀처럼 보이는 값을 실제로 `••••••••` 로 바꾼다(겹쳐 가리는 게 아니다). 바뀌면 알림을 켜고 칸 끝에 커서를 둔다.
      function maskInput(el) {
        var m = M(el.value);
        if (m !== el.value) {
          el.value = m; maskNote = MASK_NOTE; drawMask();
          try { el.setSelectionRange(m.length, m.length); } catch (e) { console.debug('커서를 칸 끝으로 옮기지 못했어', e); }
        }
        return el.value;
      }
      function drawMask() { var s = slots.mask; if (s) s.textContent = maskedLines().length ? '' : maskNote; }  // 가린 줄 카드(drawBad)가 같은 말을 하면 비운다
      function setRow(label, hint, content) {
        return h('div', { class: 'set tb-set110' }, h('span', null, label, hint ? [h('br'), h('small', { class: 'tb-lm', text: hint })] : null), content);
      }
      function radios(list, current, onPick) {
        return h('span', { class: 'qo' }, list.map(function (o) {
          return pickBtn(current === o.value, o.text, 'qopt', function () { onPick(o.value); });
        }));
      }
      function drawPrChip() {
        var s = slots.prchip; if (!s) return; clear(s);
        if (!f.pr.trim() || !prInfo) return;
        if (prInfo.state === 'loading') s.appendChild(h('span', { class: 'tb-lm', text: '확인하는 중…' }));
        else if (prInfo.state === 'ok') s.appendChild(chipOf('ok', '✓ #' + prInfo.number + ' ' + prInfo.title + ' · ' + (prInfo.checks === 'fail' ? '검사 실패' : prInfo.label), 'tag ok'));
        else if (prInfo.state === 'missing') s.appendChild(chipOf('err', '✕ ' + prInfo.reason, 'tag tb-tag-err'));  // 없는 PR = 오류 역할(Cozy Office 는 빨강, theme-post.css)
        else s.appendChild(chipOf('unk', '? 확인 못 함 · ' + prInfo.reason, 'tag tb-tag-unk'));  // 확인 못 함 = 보라 점선(통과도 없음도 아니다)
      }
      function lines(k) { return (f[k] || '').split('\n'); }
      // 이미 `••••••••` 로 가린 줄(시안 G-22 의 비밀 줄 카드를 이 줄로 보인다, #827). 가린 값은 비밀로 치지 않으니 올리기는 잠그지 않는다.
      function maskedLines() {
        var mark = (window.BHLogic && window.BHLogic.MASK) || '••••••••', out = [];
        ['title', 'symptom', 'cause', 'solution'].forEach(function (k) {
          lines(k).forEach(function (ln, i) { if (ln.indexOf(mark) >= 0) out.push({ field: k, line: i + 1, label: ln.trim() }); });
        });
        return out;
      }
      // 카드의 [그 줄 지우기]: 고른 줄을 칸에서 뺀다(제목은 통째로 비운다).
      function dropLines(list) {
        if (list.some(function (x) { return x.field === 'title'; })) f.title = '';
        ['symptom', 'cause', 'solution'].forEach(function (k) {
          var drop = {}; list.filter(function (x) { return x.field === k; }).forEach(function (x) { drop[x.line] = 1; });
          if (Object.keys(drop).length) f[k] = lines(k).filter(function (_, i) { return !drop[i + 1]; }).join('\n');
        });
      }
      function drawMirror() {
        var m = slots.mirror; if (!m) return; clear(m);
        var bad = {};
        hits.concat(maskedLines()).filter(function (x) { return x.field === 'symptom'; }).forEach(function (x) { bad[x.line] = 1; });
        lines('symptom').forEach(function (ln, i) {
          if (i) m.appendChild(document.createTextNode('\n'));
          m.appendChild(bad[i + 1] ? h('mark', { text: ln }) : document.createTextNode(ln));
        });
        m.appendChild(document.createTextNode('\n'));
      }
      function drawBad() {
        var s = slots.bad; if (!s) return; clear(s);
        var real = hits.filter(function (x) { return !x.unknown; });
        if (hits.some(function (x) { return x.unknown; })) {
          s.appendChild(UI.Notice({ role: 'unknown', legacy: 'tb-empty tb-unk', children: [h('span', { class: 'tb-unk-t', text: '? 확인 못 함' }), ' · ' + hits[0].label] }));
        }
        var names = { title: '제목', symptom: '증상', cause: '원인', solution: '해결 방법', text: '댓글' };
        function where(list) { var first = list[0]; return (names[first.field] || first.field) + ' ' + first.line + '번째 줄'; }
        function more(list) { return list.length > 1 ? ' 외 ' + (list.length - 1) + '곳.' : ''; }
        var masked = real.length ? [] : maskedLines();
        if (slots.mask) slots.mask.textContent = masked.length ? '' : maskNote;  // 가린 줄 카드가 보이면 아래 알림 줄은 겹치니 비운다
        if (masked.length) {
          s.appendChild(h('div', { class: 'tb-bad tb-masked' }, chipOf('warn', '! 확인하고 올려 주세요', 'tagx warn'),
            UI.Title({ legacy: 'tb-b15', text: '비밀번호·키처럼 보이는 글이 있어요 · 가렸어요' }),
            h('span', { class: 'tb-s135', text: where(masked) + '의 값을 ' + ((window.BHLogic && window.BHLogic.MASK) || '••••••••') + ' 로 바꿨어요.' + more(masked) + ' 필요 없는 줄이면 지워 주세요.' }),
            UI.ButtonGroup({ legacy: 'acts', children: [UI.Button({ variant: 'secondary', legacy: 'pill line', text: masked.length > 1 ? '그 줄들 지우기' : '그 줄 지우기', onClick: function () {
              dropLines(masked); maskNote = ''; draw(); recheck(); focusField(masked[0].field);
            } })] })));
          return;
        }
        if (!real.length) return;
        var first = real[0];
        s.appendChild(h('div', { class: 'tb-bad' }, chipOf('fail', '✕ 올리기 전에 지워 주세요', 'tagx fail'),
          UI.Title({ legacy: 'tb-b15', text: '비밀번호·키처럼 보이는 글이 있어요' }),
          h('span', { class: 'tb-s135', text: where(real) + " '" + first.label + "'." + more(real) + ' 지우고 올려 주세요.' }),
          UI.ButtonGroup({ legacy: 'acts', children: [UI.Button({ variant: 'secondary', legacy: 'pill line', text: real.length > 1 ? '그 줄들 지우기' : '그 줄 지우기', onClick: function () {
            dropLines(real); hits = []; draw(); recheck(); focusField(first.field);
          } })] })));
      }
      // Post: [그 줄 지우기] 를 누르면 카드째 사라져 포커스가 body 로 떨어진다. 줄을 지운 칸으로 옮긴다(제목은 '제목', 나머지는 칸 이름이 aria-label). 커서는 칸 끝에.
      function focusField(k) {
        if (!(window.BH && window.BH.getTheme && window.BH.getTheme() === 'post')) return;
        var label = k === 'title' ? '제목' : fieldLabel(k), el = [].filter.call(page.querySelectorAll('input, textarea'), function (n) { return n.getAttribute('aria-label') === label; })[0];
        if (!el) return;
        el.focus();
        try { el.setSelectionRange(el.value.length, el.value.length); } catch (e) { console.debug('커서를 칸 끝으로 옮기지 못했어', e); }
      }
      function projName(slug) { var p = projects.filter(function (x) { return x.slug === slug; })[0]; return p ? p.name : String(slug || '').split('/').pop(); }
      function drawSimilar() {
        var s = slots.similar; if (!s) return; clear(s);
        var it = similarList[0];
        if (!it) {
          if (simFail) s.appendChild(UI.Notice({ role: 'unknown', legacy: 'tb-s125', inline: true, children: [h('span', { class: 'tb-unk-t', text: '? ' }), '비슷한 기록을 확인하지 못했어요. 목록을 읽지 못했어요'] }));
          return;
        }
        s.appendChild(h('div', { class: 'lt' }, h('span', { class: 'eb', text: '이미 있는 비슷한 기록' }), h('b', { class: 'tb-b6', text: '#' + it.number + ' ' + M(it.title) }),
          h('span', { class: 'tb-s125', text: [it.repo !== f.repo ? '프로젝트 ' + projName(it.repo) : '', it.author, dateText(it.createdAt), it.solved ? '해결됨' : '아직 안 풀림'].filter(Boolean).join(' · ') }),  // 다른 프로젝트 기록이면 어느 프로젝트인지
          h('div', { class: 'acts' }, linkButton(itemHref(it.repo, it.number), { variant: 'secondary', legacy: 'pill line', text: '거기에 더하기' }))));
      }
      function canSubmit() { return !busy && f.repo && f.stage && f.title.trim() && f.symptom.trim() && !hits.length && (!f.solved || f.solution.trim()); }
      function missing() {
        var m = [];
        if (!f.repo) m.push('프로젝트');
        if (!f.stage) m.push('단계');
        if (!f.title.trim()) m.push('제목');
        if (!f.symptom.trim()) m.push('증상');
        if (f.solved && !f.solution.trim()) m.push('해결 방법');
        return m;
      }
      function drawSubmit() {
        var b = slots.submit; if (b) b.disabled = !canSubmit();
        var w = slots.why;
        if (w) {
          var m = missing(), secret = hits.some(function (x) { return !x.unknown; });
          w.textContent = busy || canSubmit() ? '' : m.length ? '아직 못 올려요. 비어 있는 칸: ' + m.join(', ') + (f.solved && !f.solution.trim() ? " (해결 방법을 모르면 상태를 '아직이에요' 로)" : '') : secret ? '아직 못 올려요. 비밀번호처럼 보이는 줄을 지워 주세요.' : '';
        }
        var n = slots.note; if (!n) return;
        var proj = projects.filter(function (p) { return p.slug === f.repo; })[0];
        n.textContent = '올리면 ' + (proj ? proj.name : '') + ' 이슈로 남고 팀원 모두 볼 수 있어요.' +
          (hits.some(function (x) { return !x.unknown; }) ? ' 비밀번호 줄을 지우면 올릴 수 있어요.' : '');
      }
      // Post(C-TRB-2): 미리보기는 작성 칸과 같은 순서 · 같은 이름(FORM_ROWS)으로 값을 보인다. 빈 칸은 「(비어 있음)」
      var FORM_ROWS = [['repo', '프로젝트'], ['pr', '관련 PR'], ['stage', '단계'], ['title', '제목'], ['symptom', '증상'], ['cause', '원인'], ['solved', '상태'], ['solution', '해결 방법']];
      function previewList() {
        var EMPTY = '(비어 있음)', firstLine = lines('symptom')[0] || '', more = lines('symptom').length > 1 || firstLine.length > 60;
        var val = {
          repo: projName(f.repo) || EMPTY,
          pr: f.pr.trim() ? '#' + f.pr.replace('#', '').trim() : '없음',
          stage: f.stage || EMPTY,
          title: PREFIX + (f.title.trim() || EMPTY),
          symptom: firstLine.trim() ? firstLine.slice(0, 60) + (more ? '…' : '') : EMPTY,
          cause: f.cause.trim() || EMPTY,
          solved: f.solved ? '해결됨' : '아직 안 풀림',
          solution: f.solution.trim() || EMPTY
        };
        return h('dl', { class: 'tb-pvlist' }, FORM_ROWS.map(function (r) {
          return h('div', { class: 'tb-pvrow' }, h('dt', { text: r[1] }), h('dd', { class: r[0] === 'symptom' && firstLine.trim() ? 'mono' : null, text: val[r[0]] }));
        }));
      }
      // Post(C-TRB-3): 폼 한 줄 = 라벨 칸(이름 + 아래 힌트) · 입력 칸
      function formRow(label, hint, content) {
        return h('div', { class: 'tb-frow' }, h('div', { class: 'tb-flabel' }, h('span', { class: 'tb-fname', text: label }), hint ? h('small', { class: 'tb-fhint', text: hint }) : null), h('div', { class: 'tb-fval' }, content));
      }
      // Post(C-TRB-2): 작성 · 미리보기 카드의 같은 틀(머리 줄 48 · 몸 · 아래 줄)
      function card(cls, name, headExtra, body, foot) {
        return h('section', { class: 'tb-card ' + cls, 'aria-label': name }, h('div', { class: 'tb-chead' }, h('h2', { class: 'tb-cname', text: name }), headExtra),
          h('div', { class: 'tb-cbody' }, body), foot ? h('div', { class: 'tb-cfoot' }, foot) : null);
      }
      function drawPreview() {
        var s = slots.preview; if (!s) return; clear(s);
        if (isPostNow()) { s.appendChild(previewList()); return; }
        var firstLine = lines('symptom')[0] || '', more = lines('symptom').length > 1 || firstLine.length > 60;
        var parts = [h('h2', { class: 'tb-ph', text: PREFIX + (f.title || '(제목)') }),
          h('span', { text: [f.pr.trim() ? 'PR #' + f.pr.replace('#', '').trim() : 'PR 없음', '단계 ' + (f.stage || '-'), '상태 ' + (f.solved ? '해결됨' : '아직 안 풀림')].join(' · ') }),
          h('h3', { text: '증상' }), h('span', { class: 'mono', text: (firstLine.slice(0, 60) || '(비어 있음)') + (more ? '…' : '') })];
        if (f.cause.trim()) parts.push(h('h3', { text: '원인' }), h('span', { text: f.cause.trim() }));
        if (f.solution.trim()) parts.push(h('h3', { text: f.solved ? '해결 방법' : '해결 후보' }), h('span', { text: f.solution.trim() }));
        s.appendChild(h('div', { class: 'tb-paper' }, h('div', { class: 'tb-ptool' }, h('span', { text: 'GitHub 에 이렇게 올라가요' }), h('span', { class: 'tb-sp' }),
          h('span', { class: 'tag ok', text: 'type:trouble' })), h('div', { class: 'tb-pbody' }, parts)));
      }
      function submit() {
        if (!canSubmit()) return;
        busy = true; err = null; drawSubmit(); drawErr();
        api('POST', '/api/trouble', { repo: f.repo, pr: f.pr.replace('#', '').trim(), stage: f.stage, title: f.title, symptom: f.symptom, cause: f.cause,
          solution: f.solution, solved: f.solved }).then(function (r) {
          store(DRAFT_KEY, null);
          carry.warnings = r.warnings || [];
          carry.landed = itemHref(r.repo, r.number);  // Post: 올린 기록 화면의 제목으로 포커스(눌렀던 단추가 있던 화면은 사라진다)
          go(carry.landed);
        }, function (e) {
          busy = false; err = { kind: e.status === 409 ? 'label' : e.status === 504 ? 'unsure' : 'fail', text: e.message }; drawSubmit(); drawErr();
          if (isPostNow() && !page.contains(document.activeElement) && slots.submit && !slots.submit.disabled) slots.submit.focus({ preventScroll: true });  // 올리는 동안 비활성이던 단추가 포커스를 잃었다
        });
      }
      function drawErr() {
        var s = slots.err; if (!s) return; clear(s);
        if (!err) return;
        if (err.kind === 'unsure') s.appendChild(UI.Row({ legacy: 'tb-empty tb-unk', attrs: { role: 'alert' }, children: [h('span', null, h('span', { class: 'tb-unk-t', text: '? 올렸는지 확인 못 함' }), ' · ' + err.text),
          UI.Button({ variant: 'secondary', size: 'sm', legacy: 'tb-again ui-row-end', text: '목록 보기', onClick: function () { go('/troubles'); } })] }));
        else s.appendChild(h('div', { class: 'tb-bad', role: 'alert' }, chipOf('fail', err.kind === 'label' ? '✕ 라벨이 없어요' : err.kind === 'save' ? '✕ 저장하지 않았어요' : '✕ 올리지 못했어요', 'tagx fail'),
          h('span', { class: 'tb-s135', text: err.text }),
          err.kind === 'label' ? UI.ButtonGroup({ legacy: 'acts', children: [UI.Button({ variant: 'secondary', legacy: 'pill line', text: '다시 시도하기', onClick: submit })] }) : null));
      }

      function draw() {
        var key = focusKey(page);
        drawNow();
        focusBack(page, key);
      }
      function drawNow() {
        clear(page);
        if (!projects.length) {
          // ui-allow R-FEEDBACK-1: 빈 상태 표시가 아니라 이 화면(새 기록)의 제목 h1 이다
          page.appendChild(h('div', { class: 'ptitle' }, h('span', { class: 'eb', text: '새 기록' }), h('h1', { text: '기록을 남길 프로젝트가 없어요' })));
          page.appendChild(h('section', { class: 'light' }, UI.EmptyState({ legacy: 'tb-empty', text: 'GitHub 저장소를 읽은 프로젝트가 없어서 지금은 올릴 수 없어요. 목록에서 확인하지 못한 이유를 봐 주세요.' }), linkButton('/troubles', { variant: 'secondary', legacy: 'linkbtn', text: '목록으로' })));
          return;
        }
        if (isPostNow()) { drawPost(); return; }
        page.appendChild(h('div', { class: 'ptitle' }, h('span', { class: 'eb', text: '새 기록' }), h('h1', { text: '어떤 문제였어요?' })));
        var light = h('section', { class: 'light tb-light' });
        if (aiSource) light.appendChild(h('div', { class: 'ask tb-ai' }, h('span', { class: 'eb', text: 'AI 초안' }), h('span', { class: 'tb-grow', text: "세션 '" + aiSource + "' 대화로 AI 가 미리 채웠어요. 틀린 곳만 고쳐 주세요." })));
        var prIn = h('input', { class: 'tb-fld tb-pr', value: f.pr, 'aria-label': '관련 PR 번호', inputmode: 'numeric' });
        prIn.addEventListener('input', function () { f.pr = prIn.value; checkPr(); drawPreview(); drawSubmit(); });
        var titleIn = h('input', { class: 'tb-fld', value: f.title, 'aria-label': '제목' });
        titleIn.addEventListener('input', function () { setField('title', maskInput(titleIn)); });
        var mirror = slot('mirror', 'tb-mirror'), symTa = textarea('symptom', 3, 'mono tb-symta');
        symTa.addEventListener('input', drawMirror);
        var form = h('div', { class: 'lt' },
          setRow('프로젝트', '', radios(projects.map(function (p) { return { value: p.slug, text: p.name }; }), f.repo, function (v) { f.repo = v; draw(); checkPr(); findSimilar(); })),
          setRow('관련 PR', '', h('span', { class: 'tb-prline' }, prIn, slot('prchip'))),
          setRow('단계', '', radios(STAGES.map(function (s) { return { value: s, text: s }; }), f.stage, function (v) { f.stage = v; draw(); })),
          setRow('제목', '', titleIn),
          setRow('증상', '오류 문구를 붙여 넣어 주세요', h('div', { class: 'tb-symwrap' }, mirror, symTa)),
          setRow('원인', '모르면 비워 두세요', textarea('cause', 2)),
          setRow('상태', '', radios([{ value: 'yes', text: '해결됐어요' }, { value: 'no', text: '아직이에요. 후보만 있어요' }], f.solved ? 'yes' : 'no', function (v) { f.solved = v === 'yes'; draw(); })),
          setRow('해결 방법', '또는 후보', textarea('solution', 2)));
        var left = h('div', { class: 'tb-left' }, form, slot('bad'));
        var right = h('div', { class: 'tb-right tb-right280' }, slot('similar'), slot('preview'));
        light.appendChild(h('div', { class: 'tb-split' }, left, right));
        var submitBtn = UI.Button({ variant: 'primary', legacy: 'pill acc tb-submit', text: 'GitHub 에 올리기', onClick: submit });
        slots.submit = submitBtn;
        light.appendChild(slot('err'));
        slots.why = h('span', { class: 'tb-note125', role: 'status' });
        light.appendChild(h('div', { class: 'tb-actions' }, slots.why, UI.ButtonGroup({ children: [
          UI.Button({ variant: 'secondary', legacy: 'pill line tb-quiet', text: '취소하기', onClick: function () { go('/troubles'); } }),
          UI.Button({ variant: 'secondary', legacy: 'pill line', text: '임시 저장하기', onClick: saveDraft }),
          submitBtn] })));
        slots.note = h('span', { class: 'tb-note125' });
        light.appendChild(slots.note);
        slots.mask = h('span', { class: 'tb-note125 tb-masknote', role: 'status', text: maskNote });
        light.appendChild(slots.mask);
        if (savedNote) light.appendChild(h('span', { class: 'tb-note125', text: savedNote }));
        if (draftNote) light.appendChild(h('span', { class: 'tb-note125', text: draftNote }));
        page.appendChild(light);
        drawPrChip(); drawMirror(); drawBad(); drawSimilar(); drawPreview(); drawSubmit(); drawErr();
      }
      // Post(C-TRB-1~4): 제목 「새 기록」, 작성 카드(왼쪽) · 미리보기 카드(오른쪽 280px)를 나란히. 버튼 줄은 작성 카드 맨 아래, 올리면 안내는 미리보기 카드 맨 아래
      function drawPost() {
        page.appendChild(h('div', { class: 'ptitle' }, h('h1', { text: '새 기록' })));
        var light = h('section', { class: 'light tb-light' });
        if (aiSource) light.appendChild(h('div', { class: 'ask tb-ai' }, h('span', { class: 'eb', text: 'AI 초안' }), h('span', { class: 'tb-grow', text: "세션 '" + aiSource + "' 대화로 AI 가 미리 채웠어요. 틀린 곳만 고쳐 주세요." })));
        var prIn = h('input', { class: 'tb-fld tb-pr', value: f.pr, 'aria-label': '관련 PR 번호', inputmode: 'numeric' });
        prIn.addEventListener('input', function () { f.pr = prIn.value; checkPr(); drawPreview(); drawSubmit(); });
        var titleIn = h('input', { class: 'tb-fld', value: f.title, 'aria-label': '제목' });
        titleIn.addEventListener('input', function () { setField('title', maskInput(titleIn)); });
        var mirror = slot('mirror', 'tb-mirror'), symTa = textarea('symptom', 3, 'mono tb-symta');
        symTa.addEventListener('input', drawMirror);
        var form = h('div', { class: 'tb-form' },
          formRow('프로젝트', '', radios(projects.map(function (p) { return { value: p.slug, text: p.name }; }), f.repo, function (v) { f.repo = v; draw(); checkPr(); findSimilar(); })),
          formRow('관련 PR', '', h('span', { class: 'tb-prline' }, prIn, slot('prchip'))),
          formRow('단계', '', radios(STAGES.map(function (s) { return { value: s, text: s }; }), f.stage, function (v) { f.stage = v; draw(); })),
          formRow('제목', '', titleIn),
          formRow('증상', '오류 문구를 붙여 넣어 주세요', h('div', { class: 'tb-symwrap' }, mirror, symTa)),
          formRow('원인', '모르면 비워 두세요', textarea('cause', 2)),
          formRow('상태', '', radios([{ value: 'yes', text: '해결됐어요' }, { value: 'no', text: '아직이에요. 후보만 있어요' }], f.solved ? 'yes' : 'no', function (v) { f.solved = v === 'yes'; draw(); })),
          formRow('해결 방법', '또는 후보', textarea('solution', 2)));
        var notes = h('div', { class: 'tb-notes' });
        slots.mask = h('span', { class: 'tb-note125 tb-masknote', role: 'status', text: maskNote });
        notes.appendChild(slots.mask);
        if (savedNote) notes.appendChild(h('span', { class: 'tb-note125', text: savedNote }));
        if (draftNote) notes.appendChild(h('span', { class: 'tb-note125', text: draftNote }));
        var submitBtn = UI.Button({ variant: 'primary', size: 'sm', legacy: 'pill acc tb-submit', text: 'GitHub 에 올리기', onClick: submit });
        slots.submit = submitBtn;
        slots.why = h('p', { class: 'tb-why', role: 'status' });
        var write = card('tb-write', '작성', null, [form, notes], [slots.why, UI.ButtonGroup({ legacy: 'tb-btns', children: [
          UI.Button({ variant: 'secondary', size: 'sm', legacy: 'pill line', text: '취소하기', onClick: function () { go('/troubles'); } }),
          UI.Button({ variant: 'secondary', size: 'sm', legacy: 'pill line', text: '임시 저장하기', onClick: saveDraft }),
          submitBtn] })]);
        slots.preview = h('div', { class: 'tb-pv' });
        slots.note = h('p', { class: 'tb-pvnote' });
        var preview = card('tb-preview', '미리보기', h('span', { class: 'tag ok', text: 'type:trouble' }), slots.preview, slots.note);
        var left = h('div', { class: 'tb-col' }, write, slot('bad'), slot('err'));
        var right = h('div', { class: 'tb-col tb-col280' }, preview, slot('similar'));
        light.appendChild(h('div', { class: 'tb-two' }, left, right));
        page.appendChild(light);
        drawPrChip(); drawMirror(); drawBad(); drawSimilar(); drawPreview(); drawSubmit(); drawErr();
      }
      function saveDraft() {
        if (hits.some(function (x) { return !x.unknown; })) { err = { kind: 'save', text: '비밀번호·키처럼 보이는 글이 있어 저장하지 않았어요. 그 줄을 지우고 저장해 주세요.' }; drawErr(); return; }
        var ok = store(DRAFT_KEY, JSON.stringify(f));
        if (ok) go('/troubles'); else { err = { kind: 'save', text: '이 브라우저에서는 저장할 수 없어서 임시 저장을 못 했어요.' }; drawErr(); }
      }
      var PREFIX = '[기록] ';
      boot();
      return { title: function () { return '새 기록'; }, destroy: function () { state.dead = true; clearTimeout(prTimer); clearTimeout(checkTimer); clearTimeout(simTimer); } };
    }

    /* ---------- 세션 화면에서 만나는 곳(시안 G-23, #734) ---------- */
    var sim = {}, asks = {}, failSeen = readJson(SEEN_KEY), skipped = readJson(SKIP_KEY);
    function save(key, obj) { store(key, JSON.stringify(obj)); }

    // 막힘 카드 아래 한 줄: 비슷한 기록 n건 — #790 제목(해결됨) · …  불러오는 중이거나 없으면 줄이 없고, 못 읽었으면 "확인 못 함"(없음이 아니다).
    function similarRow(s, c, query, redraw) {
      var key = s.id + ':' + c.t, st = sim[key];
      if (!st) {
        st = sim[key] = { state: 'loading' };
        api('GET', '/api/trouble/similar' + qs({ cwd: s.cwd, q: query })).then(function (r) { sim[key] = r && r.ok ? { state: 'ok', items: r.items || [] } : { state: 'fail', reason: (r && r.reason) || '' }; },
          function (e) { sim[key] = { state: 'fail', reason: (e && e.message) || '' }; }).then(redraw);
      }
      if (st.state === 'loading' || (st.state === 'ok' && !st.items.length)) return null;
      var line = h('span', { 'data-similar-line': '1' });
      if (st.state === 'fail') line.appendChild(h('span', { class: 'tb-unk-t', text: '? 비슷한 기록 확인 못 함' + (st.reason ? ' · ' + st.reason : '') }));
      else {
        line.appendChild(document.createTextNode('비슷한 기록 ' + st.items.length + '건: '));
        st.items.forEach(function (it, i) {
          if (i) line.appendChild(document.createTextNode(' · '));
          line.appendChild(link(itemHref(it.repo, it.number), { 'data-similar-item': String(it.number), text: '#' + it.number + ' ' + M(it.title) + '(' + (it.solved ? '해결됨' : '아직 안 풀림') + ')' }));
        });
      }
      return h('div', { class: 'tb-simrow', 'data-similar': st.state }, line);
    }

    // "기록해 둘까?" 카드. 막힘이 풀렸거나 검사가 실패에서 통과로 바뀌었을 때만 뜨고, [기록하기] 를 누를 때만 AI 가 초안을 쓴다.
    function suggestCard(s, redraw) {
      var pr = s.flowPr;
      if (pr && pr.number && pr.checks === 'fail' && failSeen[s.id] !== pr.number) { failSeen[s.id] = pr.number; save(SEEN_KEY, failSeen); }
      var sug = suggestFor(s, failSeen[s.id]);
      if (!sug || (skipped[s.id] || {})[sug.key]) return null;
      var key = s.id + ':' + sug.key, st = asks[key] || (asks[key] = { busy: false, err: '' });
      function skip() { (skipped[s.id] = skipped[s.id] || {})[sug.key] = 1; save(SKIP_KEY, skipped); }
      function write() {
        st.busy = true; st.err = ''; redraw();
        api('POST', '/api/trouble/ai-draft', { sessionId: s.id }).then(function (d) { skip(); st.busy = false; go('/troubles/new?draft=' + encodeURIComponent(d.id)); },
          function (e) { st.busy = false; st.err = (e && e.message) || '초안을 못 만들었어요'; redraw(); });
      }
      return h('div', { class: 'ask', 'data-trouble-ask': sug.kind },
        h('span', { class: 'eb', text: '기록해 둘까요?' }),
        UI.Title({ text: '방금 푼 문제를 팀 기록으로 남길까요?' }),
        h('span', { class: 'sub', text: st.busy ? 'AI 가 이 대화를 읽고 초안을 쓰는 중이에요. 조금 걸려요.' : 'AI 가 대화로 초안을 써 둬요. 확인만 하면 돼요.' }),
        st.err ? h('span', { class: 'sub tb-askerr', role: 'alert', text: st.err }) : null,
        window.UI.ButtonGroup({ legacy: 'acts', children: [
          window.UI.Button({ variant: 'secondary', legacy: 'pill line', disabled: st.busy, text: '기록 건너뛰기', attrs: { 'data-trouble-skip': '1' }, onClick: function () { skip(); redraw(); } }),
          st.err ? window.UI.Button({ variant: 'secondary', legacy: 'pill line', href: '/troubles/new', text: '빈 칸으로 쓰기', attrs: { 'data-trouble-blank': '1' }, onClick: goClick(go) }) : null,
          window.UI.Button({ variant: 'primary', legacy: 'pill acc', disabled: st.busy, text: st.busy ? '초안 쓰는 중…' : '기록하기', attrs: { 'data-trouble-write': '1' }, onClick: write })] }));
    }

    return { listView: listView, itemView: itemView, newView: newView, similarRow: similarRow, suggestCard: suggestCard };
  }

  function readJson(key) { try { var v = JSON.parse(stored(key) || '{}'); return v && typeof v === 'object' ? v : {}; } catch (e) { return {}; } }

  // 기록을 권할 때: (1) 마지막 막힘(✕) 뒤에 AI 가 이어서 말했고 지금 쉬는 중 (2) 이 세션 PR 의 검사가 실패로 보였다가 통과로 바뀜(seenFail 은 화면이 본 실패한 PR 번호).
  // "확인 못 함" 막힘은 풀렸는지 알 수 없어 권하지 않는다. 풀렸다고 단정하지 않고 사람이 [기록하기] 를 고른다.
  function suggestFor(s, seenFail) {
    if (!s || ['running', 'waiting', 'starting'].indexOf(s.status) >= 0 || (s.pendingRequestIds || []).length) return null;
    var chat = Array.isArray(s.chat) ? s.chat : [], bi = -1, i;
    for (i = 0; i < chat.length; i++) if (chat[i] && chat[i].role === 'block' && chat[i].kind !== 'cannot_check') bi = i;
    if (bi >= 0) for (i = bi + 1; i < chat.length; i++) if (chat[i] && chat[i].role === 'ai') return { key: 'b' + chat[bi].t, kind: 'block' };
    var pr = s.flowPr;
    if (pr && pr.number && pr.checks === 'pass' && seenFail === pr.number) return { key: 'pr' + pr.number, kind: 'pr' };
    return null;
  }

  window.BHTrouble = { create: create, dateText: dateText, itemHref: itemHref, counts: counts, STAGES: STAGES, suggestFor: suggestFor };
})();
