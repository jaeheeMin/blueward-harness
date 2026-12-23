/* 갈래·도구·문서 칸 화면 조각. app.js 가 쓰는 도구(kit)를 받아 조각을 만든다. 세션에서 온 글은 모두 textContent 로만 넣는다. */
(function () {
  'use strict';
  var UI = window.UI;
  var CHIP_ROLE = { ok: 'success', warn: 'warning', unk: 'unknown', err: 'danger', fail: 'danger' };  // 옛 칩 톤 -> Chip 역할. 글에 기호가 이미 있으면 Chip 이 더 붙이지 않고, 없으면 Cozy Office 에서만 역할 기호를 붙인다
  function chipOf(tone, text, title, legacy) { return UI.Chip({ role: CHIP_ROLE[tone] || 'neutral', text: text, legacy: legacy, attrs: title ? { title: title } : null }); }
  /* 문서 올림 칩의 툴팁(Post, C-ART-6): 산출물 목록 아래 범례 문장 대신 같은 풀이를 칩 title 에 둔다. 칩의 자세한 사정(title)에 풀이가 이미 있으면 되풀이하지 않는다 */
  var CHIP_MEANS = { '푸시 안 함': [/내 PC에만/, '내 PC에만 있어요'], '승인 기다림': [/PR 이 열려/, 'PR 이 열려 있어요'], '머지됨': [/팀 공용본/, '팀 공용본이에요'], '확인 못 함': [/알 수 없/, '푸시했는지 알 수 없어요'] };
  function chipTip(c) {
    var m = CHIP_MEANS[c.text], t = c.title || '';
    if (!(window.BH && window.BH.getTheme && window.BH.getTheme() === 'post')) return t;  // Sauce 는 범례 문장이 그대로라 툴팁도 그대로
    if (!m || m[0].test(t)) return t;
    return [m[1], t].filter(Boolean).join(' · ');
  }

  var CACHE_MS = 60000;  // 서버 server.py CACHE_SECONDS(60초)와 같다. 더 짧게 물어도 서버가 같은 답을 주고, 더 길면 서버보다 오래 묵는다(#1027)
  var MY_PRS_POLL_MS = CACHE_MS + 1000;  // 홈이 열려 있는 동안 내 PR 상태를 다시 읽는 간격. 서버·프런트 캐시가 모두 끝난 뒤에 묻는다(D8)
  var LOADING_POLL_MS = 2000;  // 서버가 gh 를 읽는 중(loading)이라고 할 때 다시 묻는 간격
  var LOADING_POLL_MAX = 15;
  var JOB_POLL_MS = 1000;
  var JOB_POLL_MAX = 180;
  var DOCS_REFETCH_MS = 4000;
  var MAX_APPROVAL_FOLDERS = 3;
  var NOT_READY = '아직 준비 안 됨';
  var NOT_READY_STATUS = [404, 501, 503];
  var HARNESS_PREFIX = '/harness:';

  window.BHFlowUI = { create: create };

  function create(kit) {
    var L = window.BHLogic;
    var h = kit.h, clear = kit.clear, api = kit.api;
    var Button = window.UI.Button, ButtonGroup = window.UI.ButtonGroup;  // 단추는 컴포넌트로(덜 중요한 것 → 주요 동작, 주요가 맨 오른쪽)
    var cache = { flows: {}, approvals: {}, devReady: {}, myPrs: {} };
    var updatePressed = false;
    var stripWatchers = [];

    /* ---------- 공통 ---------- */
    function failText(e, what) {
      if (e && NOT_READY_STATUS.indexOf(e.status) >= 0) return failed((what ? what + ': ' : '') + NOT_READY);
      return failed((what ? what + ': ' : '') + (e && e.message ? e.message : '요청을 처리하지 못했어요.'));
    }
    /* 처리 알림 한 줄(note-accent)은 성공·실패가 같은 칸을 쓴다. 실패 글을 기억해 두고 그 줄에만 is-err 를 단다(Post 만 실패색, theme-post.css) */
    var failedNotes = {};
    function failed(t) { failedNotes[t] = 1; return t; }
    function noteCls(t) { return 'note-accent' + (failedNotes[t] ? ' is-err' : ''); }
    /* 같은 주소는 CACHE_MS 안에 한 번만 부른다(진행 중인 요청도 같이 쓴다). 서버가 loading 을 주면 gh 가 아직 읽는 중이다:
       wait 면 그동안 가벼운 재요청으로 끝나기를 기다리고, 아니면 받은 값을 바로 쓰고 캐시만 짧게 둔다. */
    function cached(store, key, url, wait) {
      var hit = store[key], now = Date.now();
      if (hit && now - hit.at < CACHE_MS) return hit.promise;
      function once(n) {
        return api('GET', url).then(function (d) {
          if (d && d.loading) {
            if (wait && n < LOADING_POLL_MAX) return new Promise(function (ok) { setTimeout(ok, LOADING_POLL_MS); }).then(function () { return once(n + 1); });
            if (store[key] && store[key].promise === p) store[key].at = now - CACHE_MS + LOADING_POLL_MS;
          }
          return { ok: true, data: d };
        }, function (e) { return { ok: false, error: e }; });
      }
      var p = once(0);
      store[key] = { at: now, promise: p };
      return p;
    }
    function flowsFor(cwd) { return cached(cache.flows, cwd || '', '/api/flows' + kit.qs({ cwd: cwd }), false); }
    function approvalsFor(cwd) {
      if (!cwd) return Promise.resolve({ ok: false, error: null });
      return cached(cache.approvals, cwd, '/api/approvals' + kit.qs({ cwd: cwd }), true);
    }
    // 내가 올린 열린 PR 과 검사 결과(홈 "고쳐야 할 내 PR", #735). 읽는 중이면 끝나기를 기다린다.
    function myPrsFor(cwd) {
      if (!cwd) return Promise.resolve({ ok: false, error: null });
      return cached(cache.myPrs, cwd, '/api/my-prs' + kit.qs({ cwd: cwd }), true);
    }
    // 이 폴더의 개발 건별 Spec 유무(#668). 읽는 중이면 끝나기를 기다린다. 결과는 L.devReadyView 로 거른다.
    function devReadyFor(cwd) {
      if (!cwd) return Promise.resolve({ ok: false, error: null });
      return cached(cache.devReady, cwd, '/api/dev-ready' + kit.qs({ cwd: cwd }), true);
    }
    // 묻는 카드: 문장 + (선택) 막힌 이유 + 두 버튼(추천 / 그래도). 새 작업 화면의 두 곳이 같이 쓴다.
    function askCard(o) {
      return h('div', { class: 'askcard', role: 'group', 'aria-label': o.label || '확인', 'data-ask': o.id || 'flow' },
        h('p', { class: 'ask-q' }, o.lead),
        o.block ? h('p', { class: 'note-attn', role: 'alert', 'data-ask-block': '1', text: o.block }) : null,
        UI.ButtonGroup({ legacy: 'chips', children: [
          UI.Button({ variant: 'secondary', legacy: 'btn', attrs: { 'data-ask-keep': '1' }, text: o.keepText, onClick: o.onKeep }),
          UI.Button({ variant: 'primary', legacy: 'btn primary', attrs: { 'data-ask-switch': '1' }, text: o.switchText, onClick: o.onSwitch })] }));
    }
    function sid(s) { return encodeURIComponent(s.id); }
    function sessionList() { return Array.from(kit.sessions.values()); }
    /* 산출물 탭·홈 최근 산출물이 세션마다 부르는 문서 목록. 작업 폴더가 없어진 세션(지운 worktree 등)은 서버가 409 를 준다.
       다시 물어도 같은 답이라 세션 id·폴더별로 GONE_RECHECK_MS 동안 기억해 두고 묻지 않는다(목록이 바뀔 때마다 409 가 반복되지 않게).
       이건 읽기 실패(failed)와 따로 센다(gone) — 서버 오류가 아니라 읽을 폴더가 없는 것이고, 그 세션의 문서는 "읽지 못함" 이다. */
    var GONE_RECHECK_MS = 5 * 60000, goneDirs = {};
    function sessionDocs(s) {
      var key = s.id + '\n' + (s.cwd || ''), at = goneDirs[key];
      if (at && Date.now() - at < GONE_RECHECK_MS) return Promise.reject({ status: 409, gone: true });
      return api('GET', '/api/sessions/' + sid(s) + '/files?cache=1').then(function (d) { delete goneDirs[key]; return d; }, function (e) {
        if (e && e.status === 409) { goneDirs[key] = Date.now(); e.gone = true; }
        throw e;
      });
    }
    function docsMiss(s, e) { return e && e.gone ? { session: s, files: [], gone: true } : { session: s, files: [], unknown: true, failed: e }; }
    function goneNote(n) { return n + '개 세션은 작업 폴더가 없어져서(지운 폴더 등) 문서를 읽지 못했어요. 그 세션의 문서는 목록에 없어요.'; }
    /* 홈 칸(승인할 PR · 고쳐야 할 내 PR · 프로젝트 준비)이 물을 작업 폴더: 세션 폴더를 저장소마다 하나씩 MAX_APPROVAL_FOLDERS 개까지.
       Cozy Office 는 서버가 403(아는 작업 폴더가 아님)으로 답한 폴더를 '확인 못 함' 카드로 그리지 않고 뺀다 — 서버는 있는 세션 폴더를 늘 아는 폴더로 치니
       세션 폴더의 403 은 폴더가 지워진 것이다(산출물 칸의 goneNote · 파이프라인의 「작업 폴더가 지워져서」 와 같은 판정). 뺀 자리는 다음 폴더가 채운다.
       GONE_RECHECK_MS 가 지나면 다시 묻는다(같은 경로에 폴더를 다시 만들었을 수 있다). Sauce 는 종전대로 확인 못 함 줄을 그린다 */
    var goneCwds = {};
    function homeCwds() {
      var cwds = [], seen = {}, now = Date.now(), skip = postTheme();
      sessionList().forEach(function (s) {
        var key = s.repo || L.normPath(s.cwd);
        if (s.cwd && skip && goneCwds[s.cwd] && now - goneCwds[s.cwd] < GONE_RECHECK_MS) return;
        if (s.cwd && !seen[key] && cwds.length < MAX_APPROVAL_FOLDERS) { seen[key] = 1; cwds.push(s.cwd); }
      });
      return cwds;
    }
    /* 폴더별 응답 rs 에서 지워진 폴더(403)를 기억하고 뺀 [{ cwd, r }] 을 돌려준다. 하나라도 뺐으면 gone = true(부른 쪽이 다음 폴더로 다시 읽는다) */
    function liveResults(cwds, rs) {
      var out = [], gone = false;
      rs.forEach(function (r, i) {
        if (postTheme() && r && !r.ok && r.error && r.error.status === 403) { goneCwds[cwds[i]] = Date.now(); gone = true; return; }
        out.push({ cwd: cwds[i], r: r });
      });
      return { list: out, gone: gone };
    }
    function folderName(s) { return kit.baseName(s.cwd) || '폴더 확인 못 함'; }

    /* 대화상자: 확인·취소. body 는 노드 목록, validate 는 오류 글을 돌려준다. 키보드 약속은 UI.Dialog 가 맡는다(R-DIALOG-1). */
    var openModal = null;
    function closeModal(quiet) {
      if (!openModal) return;
      var m = openModal;
      openModal = null;
      m.close(quiet);
    }
    function modal(o) {
      closeModal(true);
      var err = h('p', { class: 'note-attn', role: 'alert', hidden: true });
      var dlg = null;
      var ok = UI.Button({ variant: 'primary', legacy: 'btn primary', text: o.confirmText || '확인하기', onClick: function () {
        var bad = o.validate ? o.validate() : '';
        if (bad) { err.textContent = bad; err.hidden = false; return; }
        var run = o.onConfirm;
        closeModal();
        if (run) run();
      } });
      var cancel = UI.Button({ variant: 'secondary', legacy: 'btn', text: '취소하기', onClick: function () { dlg.dismiss(); } });  // 취소 버튼·✕·Esc·바깥 클릭은 모두 dismiss
      var extras = o.extra ? o.extra(ok) : [];
      dlg = UI.Dialog({
        title: o.title, body: [o.body, err], actions: [cancel].concat(extras, [ok]),
        legacy: 'modal', backLegacy: 'modal-back', headLegacy: 'modal-head', titleLegacy: 'sect-h modal-h', closeLegacy: 'modal-x', closeTitle: '닫기 (Esc)', actionsLegacy: 'btn-row mt-24',
        dirty: function () { return Array.prototype.some.call(dlg.panel.querySelectorAll('textarea, input'), function (x) { return !x.readOnly && !x.disabled && String(x.value).trim() !== ''; }); },
        onClose: function (how) { if (openModal === dlg) openModal = null; if (how === 'dismiss' && o.onCancel) o.onCancel(); }
      });
      openModal = dlg;
      dlg.open();
    }

    /* ---------- 순서 막대 ---------- */
    function stepBar(s, big) {
      var steps = L.stepsOf(s);  // 플로우가 없는 세션은 git·PR 상태로 찍은 기본 세 칸
      return h('ol', { class: 'stepbar' + (big ? ' big' : ''), 'aria-label': '진행 순서' }, steps.map(function (st) {
        // 큰 순서 알약(세션 제목 아래, 시안 G-09·12)은 짧은 이름. 전체 이름은 title 로(이유가 있으면 이유와 함께).
        var full = big && L.stepShort(st) !== st.name ? st.name : '';
        return h('li', { class: 'step ' + (st.state === 'unknown' ? 'wait unk' : st.state), 'aria-current': st.state === 'now' ? 'step' : null, title: [full, st.reason].filter(Boolean).join(' · ') || null },
          big ? null : h('span', { class: 'dot', 'aria-hidden': 'true' }),
          h('span', { class: 'snm', text: (big && st.state === 'done' ? '✓ ' : big && st.state === 'unknown' ? '? ' : '') + (big ? L.stepShort(st) : st.name) }),
          h('span', { class: 'slb sr-only', text: st.label }));
      }));
    }
    function prChip(s) {
      var pr = L.prBadge(s.flowPr);
      if (!pr) return null;
      var url = kit.safeHttp(pr.url);
      var label = 'PR #' + pr.number + ' · ' + pr.text;
      return h('span', { class: 'prchip ' + pr.checks }, url ? h('a', { href: url, target: '_blank', rel: 'noopener noreferrer', text: label }) : label);
    }

    function postTheme() { return !!(window.BH && window.BH.getTheme && window.BH.getTheme() === 'post'); }
    /* 올림·승인 기다림·합쳐짐: 검토 요청(PR) 카드. 줄은 데이터에 있는 것만(검사는 합친 한 값, 승인은 PR 상태에서 읽는다). */
    function prCard(s) {
      var pr = s && s.flowPr, lines = L.prLines(pr, s && s.flowId);
      if (!lines.length) return null;
      var url = kit.safeHttp(pr.url);
      var label = 'PR #' + pr.number + (pr.title ? ' · ' + pr.title : '');
      // 검사가 실패했으면 ✕ 막힘(빨간 테두리), 결과를 못 읽었으면 ? 확인 못 함(보라 점선). 통과·실패 어느 쪽으로도 치지 않는다.
      var failed = pr.checks === 'fail' || lines.some(function (ln) { return ln.state === 'fail'; }), unsure = !failed && lines.some(function (ln) { return ln.state === 'unk'; });
      // Post: 합쳐지지 않고 닫힌 PR 은 팀 승인 줄이 실패라 검사 실패 문구가 붙었다(검사는 아직 도는 중이어도). 닫힘을 그대로 말한다
      var closed = postTheme() && String(pr.state || '').toUpperCase() === 'CLOSED';
      return h('div', { class: 'q prcard' + (failed ? ' blocked' : unsure ? ' unsure' : ''), 'data-pr-card': '1' },
        failed ? chipOf('fail', '✕ 막힘', null, 'tagx fail') : unsure ? chipOf('unk', '? 확인 못 함', null, 'tagx unk') : null,
        closed ? h('span', { class: 'sub', text: '이 PR은 머지되지 않고 닫혔어요. GitHub 에서 다시 열거나 새로 올려야 넘어가요.' })
          : failed ? h('span', { class: 'sub', text: '자동 검사가 잘못을 찾았어요. 고쳐서 다시 올려야 넘어가요.' }) : unsure ? h('span', { class: 'sub', text: '검사 결과를 못 읽었어요. 통과도 실패도 아니에요.' }) : null,
        h('div', { class: 'qh' }, h('b', { text: label })),
        lines.map(function (ln) {
          return h('div', { class: 'crow ' + ln.state, 'data-line': ln.id }, h('i', { class: 'mk', 'aria-hidden': 'true' }), h('span', { class: 'cn', text: ln.name }), h('span', { class: 'ct', text: ln.text }));
        }),
        // 여러 줄 본문 카드의 동작은 카드 맨 아래 오른쪽 그룹(R-BTN-4)
        url ? window.UI.ButtonGroup({ legacy: 'acts', children: [window.UI.Button({ variant: 'secondary', size: 'sm', legacy: 'pill line sm', href: url, text: 'GitHub에서 보기', attrs: { target: '_blank', rel: 'noopener noreferrer' } })] }) : null);
    }

    /* ---------- 도구 실행 ---------- */
    function runSkill(s, skill) {
      return api('POST', '/api/sessions/' + sid(s) + '/skills/' + encodeURIComponent(skill) + '/run', {});
    }
    // 도구 하나를 실행하고 사람이 읽을 결과 글을 돌려준다.
    function runTool(s, toolId, name) {
      if (toolId === 'reload') {
        return api('POST', '/api/sessions/' + sid(s) + '/reload', {}).then(function (d) { return L.reloadResult(d); }, function (e) { return failText(e, '다시 적용하기'); });
      }
      return runSkill(s, toolId).then(function () {
        if (toolId === 'update') { updatePressed = true; notifyStrip(); }
        return name + ' 실행을 요청했어요.';
      }, function (e) { return failText(e, name); });
    }
    function notifyStrip() { stripWatchers.forEach(function (f) { f(); }); }

    /* ---------- 항상 열린 도구 줄 ---------- */
    // getCtx() -> { session, cwd, onInsert(skill) }. 세션이 없으면(새 작업) 누른 도구를 입력칸에 넣어 준다.
    function toolsRow(getCtx) {
      var el = h('section', { class: 'toolsrow', 'aria-label': '도구' });
      var strip = h('div', { class: 'reload-strip', role: 'status', hidden: true });
      var project = h('p', { class: 'note-attn project-notice', role: 'status', hidden: true, 'data-project-notice': '1' });
      var list = h('div', { class: 'tools-list', 'data-ui': 'toolbar' });
      var why = h('p', { class: 'note-muted tools-why', 'data-tools-why': '1', hidden: true });  // 도구 단추가 흐린 까닭을 눈에 보이게(title 은 읽기 프로그램·터치가 모른다)
      var note = h('p', { class: 'note-muted tools-note', role: 'status', hidden: true });
      el.appendChild(strip); el.appendChild(project); el.appendChild(list); el.appendChild(why); el.appendChild(note);
      var data = { flows: null, approvals: null, key: null }, alive = true;

      function say(text) { note.textContent = text; note.hidden = !text; }
      function paintStrip() {
        var info = L.reloadStrip(updatePressed, sessionList());
        strip.hidden = !info;
        clear(strip);
        if (!info) return;
        strip.appendChild(UI.Row({ children: [h('span', { text: info.text + ' · ' }),
          UI.Button({ variant: 'secondary', size: 'sm', legacy: 'btn sm ui-row-end', text: '모두 다시 적용하기', onClick: reloadAll })] }));
      }
      function reloadAll() {
        say('모두 다시 적용하는 중이에요.');
        api('POST', '/api/reload-all', {}).then(function (d) {
          updatePressed = false; notifyStrip();
          say(d && d.queued ? '지금 하는 일이 끝나면 다시 적용할게요.' : '돌고 있는 세션에 다시 적용했어요.');
        }, function (e) { say(failText(e, '모두 다시 적용하기')); });
      }
      function paint() {
        var ctx = getCtx(), s = ctx.session;
        var tools = L.visibleTools(data.flows, data.approvals, { hasSession: !!s, managed: !!(s && s.managed) });
        var blocked = s && s.canSend === false ? (s.cannotSendReason || '이 세션에는 지금 요청을 보낼 수 없어요.') : '';
        var pn = L.projectNotice(data.flows) || L.formsNotice(data.flows);
        project.hidden = !pn;
        project.textContent = pn ? pn.text : '';
        why.textContent = blocked && tools.length ? '지금은 이 세션에 요청을 보낼 수 없어서 도구를 누를 수 없어요.' + (s.phase === 'approval' ? '' : ' 까닭은 입력칸 아래에 있어요.') : ''; why.hidden = !(blocked && tools.length);  // 까닭 글은 입력칸 아래에 한 번만 두고(#867) 여기서는 흐린 이유와 어디 있는지만
        clear(list);
        tools.forEach(function (t) {
          var isConsole = t.kind === 'console';
          list.appendChild(UI.Button({ variant: 'secondary', size: 'sm', legacy: 'tool', text: t.name, disabled: !!blocked, attrs: { 'data-tool': t.id, title: blocked || (isConsole ? t.name : HARNESS_PREFIX + t.skill) },
            onClick: function () {
              if (!s) { if (ctx.onInsert && t.skill) ctx.onInsert(t.skill); return; }
              say(t.name + ' 요청을 보내는 중이에요.');
              runTool(s, t.id, t.name).then(function (msg) { if (alive) say(msg); });
            } }));
        });
        paintStrip();
      }
      function load() {
        var ctx = getCtx(), key = ctx.cwd || '';
        Promise.all([flowsFor(key), approvalsFor(key)]).then(function (r) {
          if (!alive) return;
          data.flows = r[0].ok ? r[0].data : null;
          data.approvals = r[1].ok ? r[1].data : null;
          data.key = key;
          paint();
        });
      }
      stripWatchers.push(paintStrip);
      function update() {
        var key = getCtx().cwd || '';
        paint();
        if (data.key !== key) load();
      }
      load();
      return { el: el, update: update, say: say, destroy: function () { alive = false; stripWatchers = stripWatchers.filter(function (f) { return f !== paintStrip; }); } };
    }

    /* ---------- 새 세션 점검 ---------- */
    function startChecksPanel() {
      // 시안 13: 대화 판 맨 위의 "시작 점검" 카드. 한 줄에 ✓ 동그라미 · 이름 · 상태 · (다시) 하기 버튼.
      var el = h('div', { class: 'q startchecks', 'aria-label': '새 세션 점검', hidden: true });
      var note = h('p', { class: 'note-muted', role: 'status', hidden: true });
      var last = null, alive = true;
      var CROW = { done: 'ok', run: 'run', fail: 'fail', unknown: 'unk', skipped: 'todo', todo: 'todo' };
      function draw() {
        var s = last, checks = s ? L.startChecks(s) : [];
        el.hidden = !checks.length;
        clear(el);
        if (!checks.length) return;
        // 시안 G-13: 새 세션이 스스로 하는 두 줄(최신 내용 받기 · 하네스 판). 버튼 없이 상태만 보이고, 잘못됐을 때만 다시 하기가 나온다.
        el.appendChild(h('span', { class: 'eb', text: '시작 점검 · 자동' }));
        checks.forEach(function (c) {
          el.appendChild(h('div', { class: 'crow ' + CROW[c.state], 'data-check': c.id },
            h('i', { class: 'mk', 'aria-hidden': 'true' }), h('span', { class: 'cn', text: c.name }), h('span', { class: 'ct', text: c.label }),
            c.reason && (c.state === 'fail' || c.state === 'unknown') ? h('span', { class: 'ct', text: c.reason }) : null,
            c.state === 'fail' || c.state === 'unknown' ? UI.Button({ variant: 'secondary', size: 'sm', legacy: 'pill line sm ui-row-end', disabled: s.canSend === false, text: '다시 시도하기',
              onClick: function () {
                note.hidden = false; note.textContent = c.name + ' 요청을 보내는 중이에요.';
                runTool(s, c.id, c.name).then(function (msg) { if (alive) { note.textContent = msg; kit.refreshSession(s.id); } });
              } }) : null));
        });
        el.appendChild(note);
      }
      return { el: el, update: function (s) { last = s; draw(); }, destroy: function () { alive = false; } };
    }

    /* ---------- 갈래 칸(세션 화면) ---------- */
    // opts.onAct: 단계 단추를 눌러 요청을 보내는 순간 부른다.
    // opts.compact: 세션 화면처럼 제목 아래에 순서 알약을 따로 두는 쪽에서 쓴다(갈래 이름·순서 막대를 이 칸에서 뺀다).
    function flowPanel(opts) {
      var compact = !!(opts && opts.compact);
      var el = h('section', { class: 'flowpanel' + (compact ? ' compact' : ''), 'aria-label': '진행 순서' });
      var st = { busy: false, msg: '', picker: null, pickerCwd: null, job: '', later: {}, stay: {}, editFirst: false, skipHold: {}, pickOpen: {} };
      var last = null, alive = true, pollTimer = null;

      function ensurePicker(s) {
        if (st.pickerCwd === s.cwd) return;
        st.pickerCwd = s.cwd; st.picker = null;
        flowsFor(s.cwd).then(function (r) { if (!alive) return; st.picker = r; draw(); });
      }
      function act(promise, okMsg) {
        st.busy = true; st.msg = ''; draw();
        if (opts && typeof opts.onAct === 'function') opts.onAct();  // 입력칸 아래의 앞 안내(이 작업에 전달했어 등)를 치운다
        return promise.then(function (d) {
          if (d && d.id && d.id === last.id) kit.mergeSession(d);
          st.msg = okMsg || '';
        }, function (e) { st.msg = failText(e); }).then(function () {
          st.busy = false; if (alive) draw(); kit.refreshSession(last.id);
        });
      }
      function post(path, body, okMsg) { return act(api('POST', '/api/sessions/' + sid(last) + path, body), okMsg); }

      function askSkip(step) {
        var reason = h('textarea', { class: 'textarea', rows: '3', placeholder: '예: 이번에는 양식이 필요 없어서', 'aria-label': '건너뛰는 이유' });
        modal({
          title: '"' + (step.name || step.id) + '" 단계를 건너뛸까요?',
          body: [h('p', { class: 'note-muted', text: '순서를 건너뛰면 기록에 이유가 남아요. 이유를 꼭 적어 주세요.' }), reason],
          confirmText: '건너뛰기', validate: function () { return L.skipReasonError(reason.value); },
          onConfirm: function () { post('/flow/skip', { reason: reason.value.trim() }, '단계를 건너뛰었어요.'); }
        });
      }
      function choose(flowId) { act(api('PUT', '/api/sessions/' + sid(last) + '/flow', { flowId: flowId })); }

      function askNext(opt, editFirst) {
        modal({
          title: '"' + opt.label + '" 로 넘어갈까요?',
          body: [h('p', { text: '지금 세션에서 한 일을 정리해 새 세션으로 넘어가요.' })],
          confirmText: '넘어가기', onConfirm: function () { startNext(opt, editFirst); }
        });
      }
      function startNext(opt, editFirst) {
        st.editFirst = !!editFirst;
        st.busy = true; st.job = '새 세션을 준비하고 있어요.'; st.msg = ''; draw();
        api('POST', '/api/sessions/' + sid(last) + '/flow/next', { flowId: opt.flow, ids: (opt.ids || []).filter(function (i) { return /^REQ-\d{1,6}$/.test(i); }) }).then(function (d) {
          var jobId = d && (d.jobId || d.id);
          if (!jobId) throw new Error('작업 번호를 받지 못했어요.');
          pollJob(jobId, 0);
        }, function (e) { st.busy = false; st.job = ''; st.msg = failText(e, '새 세션으로 넘기기'); if (alive) draw(); });
      }
      // 인계 결과를 사람이 보고 새 세션을 시작한다: [이대로 새 세션 시작] [고쳐서 시작] [취소]
      function askStart(jobId, prompt, warning, edit) {
        var box = h('textarea', { class: 'textarea', rows: '10', readOnly: true, 'aria-label': '새 세션에 보낼 이어 가기 글', maxlength: '4000' });
        box.value = prompt;
        function begin(path, body, label) {
          st.busy = true; st.job = label; st.msg = ''; draw();
          api('POST', '/api/jobs/' + encodeURIComponent(jobId) + path, body).then(function () { if (path === '/confirm') pollJob(jobId, 0); else { st.busy = false; st.job = ''; if (alive) draw(); } },
            function (e) { st.busy = false; st.job = ''; st.msg = failText(e, path === '/confirm' ? '새 세션 시작' : '취소'); if (alive) draw(); });
        }
        modal({
          title: '새 세션에 이 글을 보낼까요?',
          body: [h('p', { class: 'note-muted', text: '지금 세션이 정리한 이어 가기 글이에요. 읽어 보고 그대로 시작하거나, 고쳐서 시작해 주세요.' }),
                 warning ? h('p', { class: 'note-attn', role: 'status', text: warning }) : null, box],
          confirmText: '이대로 새 세션 시작하기',
          validate: function () { return box.value.trim() ? '' : '보낼 글이 비어 있어요.'; },
          onConfirm: function () { begin('/confirm', { prompt: box.value }, '새 세션을 시작하고 있어요.'); },
          onCancel: function () { begin('/cancel', {}, '취소하고 있어요.'); },
          extra: function (ok) {
            function editNow() { box.readOnly = false; box.focus(); ok.textContent = '고친 내용으로 새 세션 시작하기'; }
            if (edit) editNow();  // [넘길 내용 고치기] 로 왔으면 처음부터 고칠 수 있게 연다
            return [UI.Button({ variant: 'secondary', legacy: 'btn', text: '고쳐서 시작하기', onClick: editNow })];
          }
        });
      }
      function pollJob(jobId, n) {
        if (!alive) return;
        api('GET', '/api/jobs/' + encodeURIComponent(jobId)).then(function (job) {
          var out = L.jobOutcome(job);
          if (out.confirm) { st.busy = false; st.job = ''; var edit = st.editFirst; st.editFirst = false; if (alive) { draw(); askStart(jobId, out.prompt, out.warning, edit); } return; }
          if (!out.done && n < JOB_POLL_MAX) { pollTimer = setTimeout(function () { pollJob(jobId, n + 1); }, JOB_POLL_MS); return; }
          st.busy = false; st.job = '';
          if (out.done && out.ok) { kit.go('/s/' + encodeURIComponent(out.sessionId)); return; }
          st.msg = out.done ? failed('새 세션으로 넘기지 못했어요: ' + out.error) : '새 세션이 아직 준비되지 않았어요. 잠시 뒤 다시 확인해 주세요.';
          if (alive) draw();
        }, function (e) { st.busy = false; st.job = ''; st.msg = failText(e, '진행 상태 확인'); if (alive) draw(); });
      }

      function drawPicker(s) {
        var box = h('div', { class: 'flowpick' });
        box.appendChild(h('h2', { class: 'sect-h', text: '어떤 일이에요?' }));
        box.appendChild(h('p', { class: 'note-muted', text: '일을 고르면 그 순서대로만 진행해요.' }));
        var r = st.picker;
        if (!r) box.appendChild(UI.Loading({ legacy: 'note-muted', text: '불러오는 중이에요.' }));
        else if (!r.ok) box.appendChild(h('p', { class: 'note-attn', role: 'alert', text: postTheme() && s.cwd && r.error && r.error.status === 403
          ? '일 목록: 이 세션의 작업 폴더가 없어져서(지운 폴더 등) 일을 고를 수 없어요.'  // Post: 서버는 세션 폴더가 있으면 늘 아는 폴더로 친다 — 세션 폴더로 403 이면 폴더가 없어진 것(고른 폴더가 틀린 게 아니다)
          : failText(r.error, '일 목록') }));
        else {
          var flows = kit.listOf(r.data, 'flows').filter(function (f) { return !(f.exposure && f.exposure.visible === false); });
          var grid = h('div', { class: 'flowpick-grid' });
          flows.forEach(function (f) {
            grid.appendChild(UI.Option({ legacy: 'opt', disabled: st.busy, attrs: { 'data-flow': f.id }, onClick: function () { choose(f.id); }, children: [
              h('span', { class: 't', text: f.name }), f.description ? h('span', { class: 'd', text: f.description }) : null,
              f.steps ? h('span', { class: 'd order', text: '순서: ' + L.orderText(f) }) : null] }));
          });
          box.appendChild(grid);
        }
        el.appendChild(box);
      }

      /* Cozy Office: 플로우 없는 세션도 갈래 세션의 다음 단계 칸(nextstep)과 같은 칸을 둔다. 지금 할 일은 머리 결재란의 기본 세 칸(L.stepsOf)에서 읽고,
         일 고르기 격자(drawPicker)는 [일 고르기] 로 펼친다 — 전에는 900px 넘는 격자가 늘 떠서 데모 세션 화면과 섹션이 달랐다. Sauce 는 격자 그대로 */
      function drawPlainNext(s) {
        var steps = L.stepsOf(s), now = steps.filter(function (x) { return x.state === 'now'; })[0];
        var fin = steps.length > 0 && steps.every(function (x) { return x.state === 'done' || x.state === 'skipped'; });
        var busyNow = s.status === 'running' || s.status === 'starting', open = !!st.pickOpen[s.id];
        var box = h('div', { class: 'nextstep ask', 'data-plain-next': '1' });
        box.appendChild(h('span', { class: 'eb', text: busyNow ? '다음 단계 · AI 가 끝나면' : '답 기다림' }));  // 갈래 세션의 drawAction 과 같은 눈썹
        box.appendChild(UI.Title({ text: fin ? '이 일은 끝났어요' : now ? '지금 할 일 · ' + L.stepShort(now) : '정해진 플로우 없이 하는 일이에요' }));
        box.appendChild(h('p', { class: 'sub', text: '정해진 플로우가 없는 세션이에요. 일을 고르면 그 순서대로만 진행해요.' }));
        box.appendChild(ButtonGroup({ legacy: 'acts', children: [Button({ variant: 'secondary', size: 'sm', legacy: 'pill line', attrs: { 'aria-expanded': String(open), 'data-plain-pick': '1' }, text: '일 고르기',
          onClick: function () { st.pickOpen[s.id] = !open; draw(); } })] }));
        el.appendChild(box);
      }

      function drawAction(s) {
        var a = L.nextAction(s), box = h('div', { class: 'nextstep ask' });
        if (a.type === 'none') { box.appendChild(h('p', { class: 'sub', text: a.note })); el.appendChild(box); return; }
        var busyNow = s.status === 'running' || s.status === 'starting';
        var ask = a.type === 'skill' && !busyNow ? L.ASK_TEXT[a.skill] : null;  // 시안 G-09: 올릴 차례는 질문 한 줄 + 단추 둘
        box.appendChild(h('span', { class: 'eb', text: busyNow ? '다음 단계 · AI 가 끝나면' : '답 기다림' }));
        if (ask) {
          var later = !!st.later[s.id];
          box.appendChild(UI.Title({ text: later ? ask.later : ask.q }));
          box.appendChild(h('p', { class: 'sub', text: (a.cannotSend ? '' : a.disabledReason) || (later ? ask.laterSub : ask.sub) }));  // 일하는 중이면 그 이유. 터미널이라 못 보내는 이유는 입력칸 아래에 한 번만(#818)
          box.appendChild(ButtonGroup({ legacy: 'acts', children: [
            Button({ variant: 'secondary', size: 'sm', legacy: 'pill line', disabled: st.busy, text: '이 단계 건너뛰기', attrs: { 'data-step-skip': '1' }, onClick: function () { askSkip(a.step); } }),
            later ? null : Button({ variant: 'secondary', size: 'sm', legacy: 'pill line', text: '푸시 미루기', attrs: { 'data-ask-later': '1' }, onClick: function () { st.later[s.id] = true; draw(); } }),
            Button({ variant: 'primary', size: 'sm', legacy: 'pill acc', disabled: st.busy || a.disabled, text: ask.yes, attrs: { title: a.disabledReason || null },
              onClick: function () { act(runSkill(last, a.skill), HARNESS_PREFIX + a.skill + ' 실행을 요청했어요.'); } })] }));
          el.appendChild(box);
          return;
        }
        box.appendChild(UI.Title({ text: '지금 할 일 · ' + a.stepName }));
        if (a.hint) box.appendChild(h('p', { class: 'sub', text: a.hint }));
        var skipBtn = Button({ variant: 'secondary', size: 'sm', legacy: 'pill line', disabled: st.busy, text: '이 단계 건너뛰기', attrs: { 'data-step-skip': '1' }, onClick: function () { askSkip(a.step); } });
        var row = [skipBtn];
        if (a.type === 'skill') {
          row.push(Button({ variant: 'primary', size: 'sm', legacy: 'pill acc', disabled: st.busy || a.disabled, text: a.label, attrs: { title: a.disabledReason || null },
            onClick: function () { act(runSkill(last, a.skill), HARNESS_PREFIX + a.skill + ' 실행을 요청했어요.'); } }));
        } else if (a.type === 'done' || a.type === 'human') {
          if (a.type === 'human') row.push(Button({ variant: 'secondary', size: 'sm', legacy: 'pill line', disabled: st.busy, text: a.refreshLabel, onClick: function () { post('/flow/refresh', {}, '다시 확인했어요.'); } }));
          row.push(Button({ variant: 'primary', size: 'sm', legacy: 'pill acc', disabled: st.busy, text: a.label,
            onClick: function () { post('/flow/done', {}, '이 단계를 끝냈어요.'); } }));
        } else {
          box.appendChild(h('p', { class: 'sub', text: a.step.state === 'active' ? '밖에서 일이 끝나길 기다리는 중이에요.' : '아직 시작 전이에요.' }));
          if (a.helper) row.push(Button({ variant: 'secondary', size: 'sm', legacy: 'pill line', disabled: st.busy || a.helperDisabled, text: HARNESS_PREFIX + a.helper + ' 보기',
            onClick: function () { act(runSkill(last, a.helper), HARNESS_PREFIX + a.helper + ' 실행을 요청했어요.'); } }));
          row.push(Button({ variant: 'primary', size: 'sm', legacy: 'pill acc', disabled: st.busy, text: a.label, onClick: function () { post('/flow/refresh', {}, '다시 확인했어요.'); } }));
        }
        if (a.disabledReason && !a.cannotSend && a.type === 'skill') box.appendChild(h('p', { class: 'sub', text: a.disabledReason }));
        box.appendChild(ButtonGroup({ legacy: 'acts', children: row }));
        el.appendChild(box);
      }

      function drawFinished(s) {
        var nx = L.nextOptions(s), box = h('div', { class: 'nextflow handoff' });
        if (nx.unknown) { box.appendChild(h('span', { class: 'eb', text: '다음 일' })); box.appendChild(h('b', { text: '이 일은 끝났어요' })); box.appendChild(h('p', { class: 'sub attn', role: 'alert', text: '판정 불능 · ' + nx.unknown })); }
        var main = nx.options.filter(function (o) { return o.clickable; })[0];
        if (nx.hint && !nx.options.length) { box.appendChild(h('span', { class: 'eb', text: '다음 일' })); box.appendChild(h('b', { text: '이 일은 끝났어요' })); box.appendChild(h('p', { class: 'sub', text: nx.hint })); }
        if (nx.options.length && s.handedOffTo && postTheme()) {
          // Post: 이미 다음 세션으로 넘겼으면 넘기기 단추를 다시 두지 않는다(또 누르면 같은 일을 하는 세션이 하나 더 생긴다). 기억 띠도 넘긴 세션엔 넘기기를 숨긴다
          box.appendChild(h('span', { class: 'eb', text: '다음 일' }));
          box.appendChild(h('b', { text: '다음 일은 새 세션으로 넘겼어요' }));
          box.appendChild(UI.ButtonGroup({ legacy: 'acts', children: [UI.Button({ variant: 'secondary', legacy: 'pill line', attrs: { 'data-next-handed': '1' }, text: '새 세션 보기', onClick: function () { kit.go('/s/' + encodeURIComponent(s.handedOffTo)); } })] }));
        } else if (nx.options.length) {
          var mem = L.memoryOf(s), first = L.nextFirst(s) || { short: main ? L.nextShort(main.label) : '', label: main ? main.label : '' };
          if (st.stay[s.id]) {
            // [여기서 계속]: 이 세션에서 이어 가기로 했다. 다시 넘기고 싶으면 한 줄에서 되돌린다.
            box.appendChild(h('span', { class: 'eb', text: '다음 일' }));
            box.appendChild(h('b', { text: '이 세션에서 계속 이어 가는 중이에요' }));
            box.appendChild(UI.ButtonGroup({ legacy: 'acts', children: [UI.Button({ variant: 'secondary', legacy: 'pill line', attrs: { 'data-next-again': '1' }, text: '다음 일 다시 보기', onClick: function () { st.stay[s.id] = false; draw(); } })] }));
          } else {
            var title = main ? L.nextBase(first.label || main.label) + ' · 새 세션에서 시작하길 권해요' : '다음에 이어서 할 일을 골라 주세요';
            box.appendChild(h('span', { class: 'eb', text: '다음 일' }));
            box.appendChild(UI.Title({ text: title }));
            box.appendChild(h('p', { class: 'sub', 'data-memory': mem.kind, text: (mem.kind === 'pct' ? '이 세션이 컨텍스트를 ' + mem.pct + '% 썼어요. ' : mem.kind === 'tokens' ? '이 세션이 컨텍스트를 ' + mem.words + ' 썼어요(%는 확인 못 함). ' : '')
              + '새로 시작하면 앞 대화를 다시 읽지 않아 더 빠르고 정확해요.' }));
            if (main) {
              var hand = h('div', { class: 'handoff-list', 'data-handoff-list': '1' }, h('span', { class: 'eb', text: '새 세션에 넘길 것' }));
              if (main.ids && main.ids.length) hand.appendChild(h('span', { text: '· ' + main.ids.join(', ') + ' → ' + main.ids.map(function (i) { return 'DEV-' + i.slice(4); }).join(', ') + ' 번호로 ' + first.short }));
              hand.appendChild(h('span', { text: '· 지금까지 한 일과 남은 일을 정리해서 넘겨요' }));
              hand.appendChild(h('span', { text: '· 지켜야 할 규칙과 이 세션 상태(브랜치 · 열린 PR)를 시작 전에 읽고 고칠 수 있어요' }));
              box.appendChild(hand);
            }
            var row = [], mainRow = [], notes = [];
            nx.options.forEach(function (o) {
              if (o.disabled) { var offBtn = Button({ variant: 'secondary', legacy: 'pill off', disabled: true, text: o.label }); offBtn.appendChild(h('small', { text: '준비 중' })); row.push(offBtn); }
              else if (o.clickable && o === main) {
                // 덜 중요한 것 → 주요 동작(맨 오른쪽)
                mainRow.push(Button({ variant: 'secondary', legacy: 'pill line quiet-edge', text: '여기서 계속하기', attrs: { 'data-next-stay': '1' }, onClick: function () { st.stay[s.id] = true; draw(); } }));
                mainRow.push(Button({ variant: 'secondary', legacy: 'pill line', disabled: st.busy, text: '넘길 내용 고치기', attrs: { 'data-next-edit': '1' }, onClick: function () { askNext(o, true); } }));
                mainRow.push(Button({ variant: 'primary', legacy: 'pill dark', disabled: st.busy, text: '새 세션에서 ' + (first.short || o.label) + ' 시작하기', attrs: { 'data-next-start': '1' }, onClick: function () { askNext(o); } }));
              } else if (o.clickable) row.push(Button({ variant: 'secondary', legacy: 'pill line', disabled: st.busy, text: o.label, onClick: function () { askNext(o); } }));
              else notes.push(h('span', { class: 'sub', text: o.label }));
            });
            notes.forEach(function (n) { box.appendChild(n); });
            box.appendChild(ButtonGroup({ legacy: 'acts', children: row.concat(mainRow) }));
            box.appendChild(h('span', { class: 'fine', text: '새 세션은 최신 내용 받기와 플러그인 버전 확인을 스스로 해요. 문제가 있을 때만 알려 줄게요.' }));
          }
        } else if (!nx.unknown && !nx.hint) { box.appendChild(h('span', { class: 'eb', text: '다음 일' })); box.appendChild(h('b', { text: '이 일은 끝났어요' })); box.appendChild(UI.EmptyState({ legacy: 'sub', text: '이어서 할 일이 없어요.' })); }
        el.appendChild(box);
      }

      // 막힘 카드가 열려 있는 동안은 갈래 고르기·다음 단계보다 "고친 뒤 이어서" 가 먼저다(#791). [먼저 일 고르기] 로 넘어갈 수는 있다.
      function drawHold(s, bk) {
        var cant = bk.kind === 'cannot_check', can = s.canSend !== false;
        var box = h('div', { class: 'nextstep ask', 'data-block-hold': bk.kind });
        box.appendChild(h('span', { class: 'eb', text: cant ? '? 확인 못 함 · 먼저 할 일' : '✕ 막힘 · 먼저 할 일' }));
        box.appendChild(UI.Title({ text: cant ? '검사를 다시 돌린 뒤 이어서 해요' : '막힌 걸 고친 뒤 이어서 해요' }));
        box.appendChild(h('p', { class: 'sub', text: (cant ? '검사를 못 했어요. 통과도 실패도 아니에요. ' : '') + (can
          ? '위 카드에서 고치는 법을 보고 AI 에게 맡기거나 직접 고쳐 주세요.'
          : '이 세션은 터미널에서 열었어요. 터미널에서 고친 뒤 이어서 하면 돼요.') }));
        box.appendChild(ButtonGroup({ legacy: 'acts', children: [Button({ variant: 'secondary', size: 'sm', text: s.flowId ? '그래도 다음 단계 보기' : '그래도 먼저 일 고르기', attrs: { 'data-hold-skip': '1' }, onClick: function () { st.skipHold[s.id + ':' + bk.t] = true; draw(); } })] }));
        el.appendChild(box);
      }

      // 로그인 풀림·사용 한도·쓸 수 없는 모델(#865) 은 지금 실행해도 같은 오류로 다시 멈춘다. 막힘처럼 "먼저 할 일" 을 앞에 둔다(#900)
      var API_HOLD = {
        auth: ['로그인한 뒤 이어서 해요', '지금 실행하면 같은 오류로 다시 멈춰요. 위 ⚠ 카드대로 터미널에서 /login 으로 로그인한 다음 이어서 하세요.'],
        limit: ['한도가 풀린 뒤 이어서 해요', '지금 실행하면 같은 오류로 다시 멈춰요. 위 ⚠ 카드에 적힌 시각 뒤에 이어서 하세요.'],
        model: ['다른 모델로 새로 시작해요', '이 세션은 같은 모델이라 실행해도 다시 멈춰요. 새 작업 화면 아래 "고급 설정" 에서 다른 모델을 골라 시작하세요.']
      };
      function apiHoldOf(s) {
        var n = window.BHApiNotice ? window.BHApiNotice.notice(s) : null;
        if (!n || !API_HOLD[n.kind]) return null;
        var t = (s.apiIssue && s.apiIssue.t) || (s.rateLimit && s.rateLimit.t) || 0;
        return st.skipHold[s.id + ':api:' + n.kind + ':' + t] ? null : { kind: n.kind, key: s.id + ':api:' + n.kind + ':' + t };
      }
      function drawApiHold(s, ah) {
        var box = h('div', { class: 'nextstep ask', 'data-api-hold': ah.kind });
        box.appendChild(h('span', { class: 'eb', text: '⚠ 오류 · 먼저 할 일' }));
        box.appendChild(h('b', { text: API_HOLD[ah.kind][0] }));
        box.appendChild(h('p', { class: 'sub', text: API_HOLD[ah.kind][1] }));
        box.appendChild(ButtonGroup({ legacy: 'acts', children: [Button({ variant: 'secondary', size: 'sm', text: s.flowId ? '그래도 다음 단계 보기' : '그래도 먼저 일 고르기', attrs: { 'data-hold-skip': '1' }, onClick: function () { st.skipHold[ah.key] = true; draw(); } })] }));
        el.appendChild(box);
      }

      function draw() {
        var s = last;
        if (!s) return;
        clear(el);
        var hold = L.blockOf(s); if (hold && st.skipHold[s.id + ':' + hold.t]) hold = null;  // 새 막힘이 오면 다시 안내한다
        var apiHold = hold ? null : apiHoldOf(s);
        if (!s.flowId) {
          if (hold) drawHold(s, hold); else if (apiHold) drawApiHold(s, apiHold);
          else if (s.status === 'ended' && s.canSend === false) el.appendChild(h('p', { class: 'note-muted', 'data-flow-ended': '1', text: '끝난 세션이라 일을 새로 고를 수 없어요. 새 작업에서 시작해 주세요.' }));  // 끝난 세션에 갈래를 붙여도 이어 갈 수 없다
          else if (postTheme()) { drawPlainNext(s); if (st.pickOpen[s.id]) { ensurePicker(s); drawPicker(s); } }
          else { ensurePicker(s); drawPicker(s); }
        } else {
          if (!compact) {
            el.appendChild(h('div', { class: 'flow-head' },
              h('h2', { class: 'flow-name', text: s.flowName || s.flowId }),
              s.flowReason ? h('span', { class: 'flow-reason', text: s.flowReason }) : null,
              prChip(s)));
            el.appendChild(stepBar(s, true));
          }
          (s.flowUnknown || []).forEach(function (u) { el.appendChild(h('p', { class: 'note-attn', role: 'status', text: '확인 못 함 · ' + (typeof u === 'string' ? u : u.reason || JSON.stringify(u)) })); });
          // 질문이 떠 있으면 그 질문이 네 차례 카드라 겹치지 않게 뺀다(G-13). 승인을 기다리는 동안은 할 일 카드 대신 대화 쪽 안내(G-10).
          if (hold) drawHold(s, hold); else if (apiHold && !s.flowFinished) drawApiHold(s, apiHold); else if (s.flowFinished) drawFinished(s); else if (!(s.pendingRequestIds || []).length && s.phase !== 'approval') drawAction(s);
        }
        if (st.job) el.appendChild(h('p', { class: 'note-accent', role: 'status', text: st.job }));
        if (st.msg) el.appendChild(h('p', { class: noteCls(st.msg), role: 'status', text: st.msg }));
      }
      return {
        el: el,
        update: function (s) { last = s; draw(); },
        // 기억 배너의 [새 세션으로 넘기기]: 지금 갈래를 새 세션에서 이어 간다(다음 갈래 카드와 같은 인계 절차)
        handoffSame: function (s) { last = s; askNext({ flow: s.flowId, label: (s.flowName || s.flowId) + ' 이어서', ids: [] }); },
        destroy: function () { alive = false; clearTimeout(pollTimer); closeModal(); }
      };
    }

    /* ---------- 같은 폴더 알림 ---------- */
    // update(cwd, busy, onSwitch(path))
    function folderNotice() {
      var el = h('div', { class: 'folder-notice', role: 'status', hidden: true });
      var state = { busy: false, msg: '' }, alive = true;
      var last = null;
      function draw() {
        clear(el);
        if (!last) { el.hidden = true; return; }
        el.hidden = !(last.busy || state.msg);
        if (el.hidden) return;
        if (last.busy) {
          el.appendChild(h('p', { text: '이 폴더에서 다른 세션이 일하고 있어요. 같은 파일을 고치면 서로 덮어쓸 수 있어요.' }));
          el.appendChild(UI.ButtonGroup({ children: [UI.Button({ variant: 'secondary', size: 'sm', legacy: 'btn sm', disabled: state.busy, text: state.busy ? '만드는 중' : '이 작업용 폴더 따로 만들기', onClick: make })] }));
        }
        if (state.msg) el.appendChild(h('p', { class: noteCls(state.msg), text: state.msg }));
      }
      function make() {
        state.busy = true; state.msg = ''; draw();
        api('POST', '/api/folders/worktree', { cwd: last.cwd }).then(function (d) {
          if (!d || !d.path) throw new Error('새 폴더 경로를 받지 못했어요.');
          state.msg = '작업용 폴더를 만들었어요: ' + d.path;
          if (last.onSwitch) last.onSwitch(d.path);
        }, function (e) { state.msg = failText(e, '작업용 폴더 만들기'); }).then(function () { state.busy = false; if (alive) draw(); });
      }
      return { el: el, update: function (cwd, busy, onSwitch) { last = { cwd: cwd, busy: busy, onSwitch: onSwitch }; draw(); }, destroy: function () { alive = false; } };
    }

    /* ---------- 만든 문서 칸 ---------- */
    /* 엑셀 시트 한 장을 표로. 서버(docfiles._read_sheet)가 준 열 너비(widths, 엑셀 글자 수)·병합(merges [행, 열, 행 수, 열 수])·굵은 칸(bold)을 따른다.
       열 너비는 비율로 카드 폭을 채우고, 원래 폭(글자 수 × SHEET_PX + 칸 여백 차이 SHEET_PAD)이 카드보다 넓으면 표가 그 폭을 지켜 .sheet-wrap 안에서만 가로로 밀린다.
       병합이 아닌 칸의 글은 엑셀처럼 오른쪽 빈 칸으로 넘쳐 보이게 그 빈 칸까지 합친다. 값은 글자로만 넣는다(textContent). */
    var SHEET_PX = 7.5, SHEET_PAD = 16, SHEET_MIN_COL = 24;
    function sheetTable(sheet, rows, header) {
      var widths = kit.listOf(sheet, 'widths').map(function (w) { var n = Number(w); return isFinite(n) && n > 0 ? n : 0; });
      var ncol = widths.length;
      rows.forEach(function (r) { if (Array.isArray(r) && r.length > ncol) ncol = r.length; });
      var nrow = rows.length, span = {}, covered = {}, bold = {};
      kit.listOf(sheet, 'merges').forEach(function (m) {
        if (!Array.isArray(m) || m.length < 4) return;
        var r = m[0] | 0, c = m[1] | 0, rs = Math.min(m[2] | 0, nrow - r), cs = Math.min(m[3] | 0, ncol - c);
        if (r < 0 || c < 0 || rs < 1 || cs < 1 || (rs === 1 && cs === 1) || covered[r + ',' + c] || span[r + ',' + c]) return;
        for (var i = r; i < r + rs; i++) for (var j = c; j < c + cs; j++) if (i !== r || j !== c) covered[i + ',' + j] = true;
        span[r + ',' + c] = [rs, cs];
      });
      kit.listOf(sheet, 'bold').forEach(function (b) { if (Array.isArray(b)) bold[(b[0] | 0) + ',' + (b[1] | 0)] = true; });
      var table = h('table', { class: 'sheet' + (widths.length ? ' sheet-fit' : '') });
      if (widths.length) {
        var px = [], total = 0;
        for (var k = 0; k < ncol; k++) { var w = Math.max(SHEET_MIN_COL, (k < widths.length ? widths[k] : 8.43) * SHEET_PX + SHEET_PAD); px.push(w); total += w; }
        var cg = h('colgroup');
        px.forEach(function (w) { var col = h('col'); col.style.width = (w / total * 100).toFixed(3) + '%'; cg.appendChild(col); });
        table.appendChild(cg);
        table.style.minWidth = Math.round(total) + 'px';
      }
      var body = h('tbody');
      rows.forEach(function (r, ri) {
        var cells = Array.isArray(r) ? r : [r], tr = h('tr'), filled = false;
        var text = function (c) { var v = cells[c]; return v == null ? '' : String(v); };
        for (var c = 0; c < ncol; c++) {
          var key = ri + ',' + c;
          if (covered[key]) continue;
          var t = text(c), sp = span[key], cs = sp ? sp[1] : 1;
          if (!sp && t && widths.length) while (c + cs < ncol && !text(c + cs) && !covered[ri + ',' + (c + cs)] && !span[ri + ',' + (c + cs)]) cs++;
          var cell = h(header && ri === 0 ? 'th' : 'td', { text: t, class: bold[key] ? 'sheet-b' : null, colspan: cs > 1 ? cs : null, rowspan: sp && sp[0] > 1 ? sp[0] : null });
          if (t.trim()) filled = true;
          tr.appendChild(cell);
          c += cs - 1;
        }
        if (!filled && !Object.keys(span).some(function (k2) { var a = k2.split(','), sp2 = span[k2]; return (a[0] | 0) < ri && (a[0] | 0) + sp2[0] > ri; })) tr.className = 'sheet-gap';
        body.appendChild(tr);
      });
      table.appendChild(body);
      return table;
    }
    /* 미리보기 한 장: 세션 화면의 문서 칸과 산출물 화면이 같이 쓴다. ctx = { sheet, name, setSheet(i) } */
    function renderPreview(p, ctx) {
      var box = h('div', { class: 'preview' });
      if (p.kind === 'md') {
        box.appendChild(h('div', { class: 'report-body' }, window.BHMarkdown.render(p.text)));
      } else if (p.kind === 'table') {
        if (!p.sheets.length) box.appendChild(UI.EmptyState({ legacy: 'note-muted', text: '표가 비어 있어요.' }));
        else {
          var idx = Math.min(ctx.sheet, p.sheets.length - 1);
          if (!ctx.header || p.sheets.length > 1) box.appendChild(UI.Segmented({ label: '시트', role: 'tablist', legacy: 'sheet-tabs', optionLegacy: 'chip', value: idx, onChange: function (v) { ctx.setSheet(v); },
            options: p.sheets.map(function (sh, i) { return { value: i, text: sh.name || ('시트 ' + (i + 1)) }; }) }));
          var rows = kit.listOf(p.sheets[idx], 'rows');
          box.appendChild(h('div', { class: 'md-table sheet-wrap' }, sheetTable(p.sheets[idx], rows, !!ctx.header)));
          if (!rows.length) box.appendChild(UI.EmptyState({ legacy: 'note-muted', text: '이 시트는 비어 있어요.' }));
        }
      } else if (p.kind === 'slides') {
        if (!p.slides.length) box.appendChild(UI.EmptyState({ legacy: 'note-muted', text: '슬라이드에서 읽은 글이 없어요.' }));
        p.slides.forEach(function (sl, i) {
          box.appendChild(h('section', { class: 'slide' }, h('h3', { class: 'label', text: '슬라이드 ' + (sl.index != null ? sl.index : i + 1) }),
            kit.listOf(sl, 'texts').map(function (t) { return h('p', { text: String(t) }); })));
        });
      } else if (p.kind === 'image') {
        var okUrl = p.url.charAt(0) === '/' && p.url.charAt(1) !== '/' ? p.url : kit.safeHttp(p.url);
        box.appendChild(okUrl ? h('img', { class: 'preview-img', src: okUrl, alt: ctx.name }) : h('p', { class: 'note-muted', text: '그림 주소를 받지 못했어요.' }));
      } else box.appendChild(h('p', { class: 'note-muted', text: p.reason || '이 종류는 미리 볼 수 없어요. ' + (ctx.btnAt || '아래') + ' 버튼으로 열어 보세요.' }));
      return box;
    }

    /* ---------- 첨부한 파일(#998): 이름·크기만 보인다. 원본은 저장하지 않아 열기·미리보기·내려받기가 없다. 목록에 넣고 빼는 값은 서버가 기억한다 ---------- */
    function attachBlock(session, items, onChange) {
      var list = (items || []).filter(function (a) { return a && a.id; });
      if (!list.length) return null;
      function pickIt(a, on) {
        api('POST', '/api/sessions/' + sid(session) + '/attachments/pick', { id: a.id, listed: on }).then(function (d) { onChange(kit.listOf(d, 'attachments')); },
          function () { onChange(null); });
      }
      function row(a) {
        var kind = /pdf/i.test(a.type) ? 'PDF' : '이미지';
        return h('div', { class: 'drow attach', 'data-attach': a.id },
          h('span', { class: 'dn' }, h('b', { class: 'wrap-any', text: a.name }), h('small', { text: [kind, a.size != null ? kit.fmtSize(a.size) : ''].filter(Boolean).join(' · ') })),
          UI.Button({ variant: 'secondary', size: 'sm', legacy: 'pill line xs', text: a.listed ? '빼기' : '넣기', onClick: function () { pickIt(a, !a.listed); } }));
      }
      var on = list.filter(function (a) { return a.listed; }), off = list.filter(function (a) { return !a.listed; });
      var box = h('div', { class: 'attach-list' }, h('span', { class: 'eb', text: '첨부한 파일' }));
      on.forEach(function (a) { box.appendChild(row(a)); });
      if (off.length) {
        var det = h('details', { class: 'more docs-old' }, h('summary', { 'data-sumkey': 'off|' + sid(session), text: '뺀 첨부 ' + off.length + '개' }));
        off.forEach(function (a) { det.appendChild(row(a)); });
        box.appendChild(det);
      }
      box.appendChild(h('span', { class: 'dnote', text: '첨부한 파일은 콘솔에 저장하지 않아서 열 수 없어요. 이름과 크기만 보여요.' }));
      return box;
    }

    /* ---------- 산출물 화면 (/docs): 모든 세션이 만든 문서를 한 곳에서 ---------- */
    // 새 서버 API 는 없다. 세션마다 /files 를 불러 모은다(최근에 바뀐 세션 DOCS_PAGE_MAX 개까지). 양식으로 뽑은 파일(L.isFormOutput)만 남긴다(#1067, 세션 칸 #1037 과 같은 기준).
    var DOCS_PAGE_MAX = 12;
    function docsPage(root) {
      var st = { parts: null, sel: null, preview: null, previewError: null, sheet: 0, note: '', say: '', oldOpen: {} };
      var alive = true, loading = false, loadedAt = 0, timer = null, askVal = '';
      var page = h('div', { class: 'page docs-page' });
      root.appendChild(page);

      // J14: Cozy Office 는 고른 문서의 세션이 최근 DOCS_PAGE_MAX 개 밖으로 밀려도 그 세션은 계속 모은다(목록에서 고르던 문서가 빠지고 포커스가 body 로 갔다)
      function pool() {
        var all = sessionList().filter(function (s) { return !s.handedOffTo; }).sort(function (a, b) { return (b.updatedAt || 0) - (a.updatedAt || 0); }), top = all.slice(0, DOCS_PAGE_MAX);
        // Cozy Office: 홈 「최근 산출물」(recentCard)이 읽는 이번 주 세션(WEEK_POOL)도 모은다. 세션이 12개를 넘으면 홈은 「이번 주에 6개 뽑았어요」 인데 이 탭은 「없어요」 였다(데이터를 채운 점검 S1)
        if (isPost()) L.weekPool(all, Date.now() / 1000, WEEK_POOL).forEach(function (s) { if (top.indexOf(s) < 0) top.push(s); });
        var pin = isPost() && st.picked && st.picked.session ? st.picked.session.id : '';
        if (pin && !top.some(function (s) { return s.id === pin; })) top = top.concat(all.filter(function (s) { return s.id === pin; }));
        return top;
      }
      function sig() { return pool().map(function (s) { return s.id; }).join('|'); }
      function load() {
        if (loading) return;
        loading = true; loadedAt = Date.now(); st.sig = sig();
        Promise.all(pool().map(function (s) {
          return sessionDocs(s).then(function (d) { return { session: s, files: kit.listOf(d, 'files').filter(L.isFormOutput), attachments: kit.listOf(d, 'attachments'), unknown: !!(d && d.unknown), note: d && d.note ? String(d.note) : '' }; },
            function (e) { return docsMiss(s, e); });
        })).then(function (parts) { st.parts = parts; }).then(function () {
          loading = false;
          if (alive && sig() !== st.sig) { load(); return; }  // 읽는 동안 세션이 늘거나 줄었으면 다시 모은다
          if (alive && !(document.activeElement && document.activeElement.id === 'doc-ask')) draw();  // 고쳐 달라고 쓰는 중이면 입력칸을 다시 그리지 않는다
        });
      }
      function later() {
        if (timer || !alive) return;
        timer = setTimeout(function () { timer = null; if (alive && Date.now() - loadedAt > 5000) load(); }, 1500);
      }
      // 세션 데이터가 바뀔 때: 세션 구성이 달라졌으면 바로 다시 모으고, 아니면 가끔만 다시 읽는다.
      function refresh() {
        if (!alive) return;
        if (!kit.loaded()) { draw(); return; }
        if (sig() !== st.sig) load(); else later();
      }
      function docs() { return st.parts ? L.mergeDocs(st.parts) : []; }
      function selected() {
        if (!st.sel) return null;
        var hit = docs().filter(function (d) { return d.key === st.sel; })[0];
        if (hit) return hit;
        return st.picked || null;
      }
      function pick(entry, byUser) {
        st.sel = entry.key; st.picked = entry; st.preview = null; st.previewError = null; st.sheet = 0; st.note = ''; st.say = '';
        draw();
        // Post 좁은 화면: 목록 아래에 쌓인 미리보기가 화면 밖이면 누른 문서의 미리보기로 내려 준다(눌러도 아무 일도 없어 보이지 않게). 처음 자동으로 고르는 것은 건드리지 않는다.
        var pv = byUser && isPost() ? page.querySelector('.dprev') : null;
        if (pv && pv.getBoundingClientRect().top > window.innerHeight * 0.75) pv.scrollIntoView({ block: 'start' });
        api('GET', '/api/sessions/' + sid(entry.session) + '/files/preview' + kit.qs({ path: entry.file.path })).then(function (d) { st.preview = L.normPreview(d); },
          function (e) { st.previewError = e; }).then(function () { if (alive && st.sel === entry.key) draw(); });
      }
      function openFile(entry, mode) {
        st.note = mode === 'reveal' ? '탐색기를 여는 중이에요.' : '기본 프로그램으로 여는 중이에요.'; draw();
        api('POST', '/api/sessions/' + sid(entry.session) + '/files/open', { path: entry.file.path, mode: mode }).then(function () {
          st.note = mode === 'reveal' ? '탐색기에서 위치를 열었어요.' : '열었어요.';
        }, function (e) { st.note = failText(e, '열기'); }).then(function () { if (alive) draw(); });
      }
      // 고쳐 달라고 하기·양식으로 뽑기는 이 문서를 만든 세션에 말을 보내는 일이다(콘솔이 직접 고치거나 뽑지 않는다).
      function ask(entry, text) {
        st.say = '세션에 보내는 중이에요.'; draw();
        api('POST', '/api/sessions/' + sid(entry.session) + '/messages', { text: text }).then(function () {
          st.say = '"' + (entry.session.title || kit.baseName(entry.session.cwd) || '세션') + '" 세션에 보냈어요. 끝나면 이 목록이 바뀌어요.'; askVal = '';
          setTimeout(function () { if (alive) load(); }, 4000);
        }, function (e) { st.say = failText(e, '보내기'); }).then(function () { if (alive) draw(); });
      }

      // 시안 G-14: 한 줄에 이름 · 판 · 확장자 + 올림 칩. 크기·세션은 줄에 올려 두면 보이는 설명으로 둔다.
      function rowTitle(entry) {
        var f = entry.file;
        return [f.path, f.size != null ? kit.fmtSize(f.size) : '', entry.session.title || ''].filter(Boolean).join(' · ');
      }
      // Post: 줄 앞에 형식 배지(확장자)와 둘째 줄(판 · 바뀐 시각 — 파일에 있는 값만)을 더한다. 다른 테마는 그대로.
      function isPost() { return !!(window.BH && window.BH.getTheme && window.BH.getTheme() === 'post'); }
      function when(v) {
        if (!v) return '';
        var d = new Date(v > 1e12 ? v : v * 1000);
        if (isNaN(d.getTime())) return '';
        return d.toDateString() === new Date().toDateString() ? kit.clock(v) : (d.getMonth() + 1) + '/' + d.getDate() + ' ' + kit.clock(v);
      }
      var multiSess = false;  // Post: 목록에 세션이 둘 이상 섞이면 같은 이름의 파일을 가르도록 둘째 줄에 세션 이름을 더한다
      function row(entry, sub) {
        var f = entry.file, on = st.sel === entry.key, c = entry.chip, lb = L.docLabel(f.path), post = isPost();
        var tail = lb.ver ? ' v' + lb.ver + ' · ' + lb.ext : '';
        var second = post ? [lb.ver ? 'v' + lb.ver : '', when(f.mtime), multiSess ? entry.session.title || kit.baseName(entry.session.cwd) : ''].filter(Boolean).join(' · ') : '';
        return UI.RowButton({ legacy: 'drow' + (sub ? ' sub' : ''), legacyOn: 'on', current: true, selected: on, attrs: { 'data-path': f.path, title: rowTitle(entry), 'data-dkey': post ? entry.key : null }, onClick: function () { pick(entry, true); }, children: [
          post ? h('span', { class: 'ext ext-' + (lb.ext || 'doc'), 'aria-hidden': 'true', text: (lb.ext || '문서').toUpperCase() }) : null,
          h('span', { class: 'dn' }, h('span', { class: 'dl' }, h('b', { text: lb.name }), tail && !post ? h('span', { class: 'dv', text: tail }) : null), second ? h('small', { text: second }) : null),
          c ? chipOf(c.tone, c.text, chipTip(c), 'chip2 ' + c.tone) : null] });
      }
      function listBox(all) {
        var box = h('div', { class: 'lt dlist' }), unsure = false;
        L.DOC_GROUPS.forEach(function (g) {
          var items = all.filter(function (d) { return d.group === g[0]; });
          if (!items.length) return;
          box.appendChild(h('span', { class: 'eb', text: g[1] }));
          items.forEach(function (d) {
            if (d.chip && d.chip.text === '확인 못 함') unsure = true;
            box.appendChild(row(d, false));
            var olds = L.versionPaths(d.file);
            if (olds.length) {
              var det = h('details', { class: 'more docs-old' }, h('summary', { 'data-sumkey': 'old|' + d.key, text: '이전 버전 ' + olds.length + '개' }));
              var oldKeys = olds.map(function (v) { return d.key.split('|')[0] + '|' + v.path.toLowerCase(); });
              olds.forEach(function (v, i) { det.appendChild(row({ key: oldKeys[i], file: v, session: d.session, chip: null }, true)); });
              if (isPost()) {  // 다시 그려도(이전 판을 고르면 미리보기를 읽고 새로 그린다) 연 채로 두고, 고른 이전 판이 접힌 칸 안에 숨지 않게 한다. 사람이 열고 닫은 것이 있으면 그대로(닫은 칸을 다시 그릴 때 저절로 열지 않는다)
                det.open = d.key in st.oldOpen ? st.oldOpen[d.key] : oldKeys.indexOf(st.sel) >= 0;
                det.addEventListener('toggle', function () { st.oldOpen[d.key] = det.open; });
              }
              box.appendChild(det);
            }
          });
        });
        if (!isPost()) box.appendChild(h('span', { class: 'dnote', text: '푸시 안 함 = 내 PC에만 · 승인 기다림 = PR 이 열려 있음 · 머지됨 = 팀 공용본' + (unsure ? ' · 확인 못 함 = 알 수 없음' : '') }));  // Post 는 칩 툴팁(C-ART-6)
        return box;
      }

      // ---- 고객 양식 결과(시안 G-15) ----
      function cellsText(cells) {
        if (!cells.known) return cells.pending ? '양식 칸 세는 중' : '양식 칸 수 확인 못 함';
        return cells.empty ? '양식 칸 ' + cells.total + '개 중 ' + cells.filled + '개 채움' : '양식 칸 ' + cells.total + '개 모두 채움';
      }
      function sizeWhen(f) {
        var fresh = f.mtime && Date.now() - (f.mtime > 1e12 ? f.mtime : f.mtime * 1000) < 120000;
        return [f.size != null ? kit.fmtSize(f.size) : '', f.mtime ? (fresh ? '방금' : kit.clock(f.mtime)) : ''].filter(Boolean);
      }
      function cellsOf(f) {
        if (!/\.xlsx$/i.test(f.path)) return null;
        return st.preview ? L.formCells(st.preview) : st.previewError ? { known: false } : { known: false, pending: true };
      }
      function resultCard(entry, cells) {
        var f = entry.file, ext = (/\.([a-z0-9]+)$/i.exec(f.path) || [])[1] || '';
        var info = sizeWhen(f).concat(cells ? [cellsText(cells)] : []).join(' · ');
        return h('div', { class: 'q dresult', 'data-form-card': '1' },
          h('span', { class: 'pi', text: ext.toUpperCase() }),
          h('span', { class: 'dn' }, h('b', { text: kit.baseName(f.path) }), h('small', { text: info })),
          UI.ButtonGroup({ children: [
            UI.Button({ variant: 'secondary', legacy: 'pill line', text: '폴더에서 보기', onClick: function () { openFile(entry, 'reveal'); } }),
            UI.Button({ variant: 'primary', legacy: 'pill dark', href: '/api/sessions/' + sid(entry.session) + '/files/download' + kit.qs({ path: f.path }), attrs: { download: kit.baseName(f.path) }, text: '내려받기' })] }));
      }
      // 카드 · 미리보기 · (빈 칸 안내) · AI 에게 말하기. 결과 화면과 목록 화면(양식 파일을 고른 때)이 같이 쓴다.
      // noCard: Post 목록 화면은 머리(previewBox)가 파일 이름 · 칸 수 · 버튼을 한 번만 보이므로 파일 상자를 두지 않는다(C-ART-4)
      function resultBody(entry, can, noCard) {
        var f = entry.file, isX = /\.xlsx$/i.test(f.path);
        var cells = cellsOf(f);
        var out = noCard ? [] : [resultCard(entry, cells)], sheetName = '';
        if (isX && st.preview && st.preview.kind === 'table' && st.preview.sheets.length) {
          var si = Math.min(st.sheet, st.preview.sheets.length - 1);
          sheetName = st.preview.sheets[si].name || ('시트 ' + (si + 1));
        }
        if (isX) out.push(h('span', { class: 'eb', text: '미리보기' + (sheetName ? ' · ' + sheetName + ' 시트' : '') }));
        if (st.note) out.push(h('p', { class: noteCls(st.note), role: 'status', text: st.note }));
        if (st.previewError) out.push(h('p', { class: 'note-muted', role: 'status', text: failText(st.previewError, '미리보기') }));
        else if (!st.preview) out.push(UI.Loading({ legacy: 'note-muted', text: '불러오는 중이에요.' }));
        else out.push(h('div', { class: 'dsheet' }, renderPreview(st.preview, { sheet: st.sheet, name: kit.baseName(f.path), header: true, btnAt: isPost() ? '위' : '', setSheet: function (i) { st.sheet = i; draw(); } })));
        if (cells && cells.known && cells.empty) {
          var names = cells.blankNames.slice(0, 3).join(', ') + (cells.blankNames.length > 3 ? ' 외 ' + (cells.blankNames.length - 3) + '곳' : '');
          out.push(UI.Notice({ role: 'warning', legacy: 'banner', children: [h('b', { text: '비어 있는 칸 ' + cells.empty + '개' }),
            h('span', { class: 'bt', text: names + ' 칸이 비어 있어요. 알게 되면 알려 주세요. 다시 내보낼게요.' })] }));
        }
        out.push(composer(entry, can, '"' + f.path + '" 의 비어 있는 칸을 채워서 다시 내보내 줘: ', '예: 출처는 구매팀 김OO, 10/28 회의야'));
        if (!can) out.push(h('p', { class: 'note-muted', text: entry.session.cannotSendReason || '이 세션에는 지금 말을 보낼 수 없어요.' }));
        if (st.say) out.push(h('p', { class: noteCls(st.say), role: 'status', text: st.say }));
        return out;
      }
      function composer(entry, can, prefix, placeholder) {
        var input = h('input', { id: 'doc-ask', class: 'comp-in', 'data-ui': 'field-inner', type: 'text', value: askVal, disabled: !can, autocomplete: 'off', placeholder: placeholder,
          onInput: function (e) { askVal = e.target.value; } });
        function send() { var t = askVal.trim(); if (t) ask(entry, prefix + t); }
        input.addEventListener('keydown', function (e) { if (e.key === 'Enter' && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); send(); } });
        return h('div', { class: 'dask' }, h('label', { for: 'doc-ask', class: 'sr-only', text: 'AI에게 말하기' }),
          h('div', { class: 'comp', 'data-ui': 'field-box' }, input, UI.Button({ variant: 'primary', size: 'sm', legacy: 'pill dark', disabled: !can, text: '보내기', onClick: send })));
      }
      function previewBox(entry) {
        var f = entry.file, c = entry.chip, s = entry.session, can = s.canSend !== false;
        var form = L.isFormOutput(f), lb = L.docLabel(f.path);
        var ver = lb.ver || (st.preview && st.preview.kind === 'md' ? (/^\s*버전:\s*v?(\d+(?:\.\d+)*)/m.exec(st.preview.text) || [])[1] || '' : '');
        var box = h('div', { class: 'dprev' }), post = isPost();
        if (post && form) {  // C-ART-4 · 5: 머리 한 덩어리. 첫 줄 파일 이름 + 올림 칩(버전 글자 없음) + 버튼, 둘째 줄 검사 결과 · 크기 · 시각
          box.appendChild(h('div', { class: 'dhead dh2' }, h('div', { class: 'dh-t' }, h('h2', { class: 'wrap-any', text: kit.baseName(f.path) }), c ? chipOf(c.tone, c.text, chipTip(c), 'chip2 ' + c.tone) : null),
            UI.ButtonGroup({ legacy: 'dh-acts', children: [
              UI.Button({ variant: 'secondary', size: 'sm', legacy: 'pill line sm', text: '폴더에서 보기', onClick: function () { openFile(entry, 'reveal'); } }),
              DL_EXT.test(f.path) ? UI.Button({ variant: 'primary', size: 'sm', legacy: 'pill dark sm', href: '/api/sessions/' + sid(s) + '/files/download' + kit.qs({ path: f.path }), attrs: { download: kit.baseName(f.path) }, text: '내려받기' }) : null] }),
            headMeta(f)));
          resultBody(entry, can, true).forEach(function (n) { box.appendChild(n); });
          return box;
        }
        var chipText = c ? (ver ? 'v' + ver + ' · ' : '') + c.text : (ver ? 'v' + ver : '');
        box.appendChild(h('div', { class: 'dhead' }, h('h2', { class: 'wrap-any', text: form ? kit.baseName(f.path) : lb.name }), chipText ? chipOf(c ? c.tone : '', chipText, c ? c.title : '', 'chip2 ' + (c ? c.tone : '')) : null,
          h('span', { class: 'sp' }),
          form ? null : UI.ButtonGroup({ children: [
            UI.Button({ variant: 'secondary', size: 'sm', legacy: 'pill line sm', text: '열기', onClick: function () { openFile(entry, 'open'); } }),
            UI.Button({ variant: 'secondary', size: 'sm', legacy: 'pill line sm', text: '폴더에서 보기', onClick: function () { openFile(entry, 'reveal'); } })] }),
          null));
        if (form) { resultBody(entry, can).forEach(function (n) { box.appendChild(n); }); return box; }
        if (st.note) box.appendChild(h('p', { class: noteCls(st.note), role: 'status', text: st.note }));
        var pane = h('div', { class: 'docs-pane' });
        pane.appendChild(h('div', { class: 'ptool' }, h('span', { text: lb.base + (ver ? ' · v' + ver : '') }),
          c ? chipOf(c.tone, c.text === '푸시 안 함' ? '아직 푸시 안 함' : c.text, c.title, 'chip2 ' + c.tone) : null,
          h('span', { class: 'sp' }), h('span', { class: 'pt-m', text: '세션 ' + (s.title || kit.baseName(s.cwd) || '이름 없는 세션') }),));
        if (st.previewError) pane.appendChild(h('p', { class: 'note-muted', role: 'status', text: failText(st.previewError, '미리보기') }));
        else if (!st.preview) pane.appendChild(UI.Loading({ legacy: 'note-muted', text: '불러오는 중이에요.' }));
        else pane.appendChild(renderPreview(st.preview, { sheet: st.sheet, name: kit.baseName(f.path), btnAt: isPost() ? '위' : '', setSheet: function (i) { st.sheet = i; draw(); } }));
        box.appendChild(pane);
        box.appendChild(composer(entry, can, '"' + f.path + '" 을(를) 고쳐 줘: ', '이 문서 고쳐 달라고 하기. 예: 표시 항목에 납품일 추가'));
        if (!can) box.appendChild(h('p', { class: 'note-muted', text: s.cannotSendReason || '이 세션에는 지금 말을 보낼 수 없어요.' }));
        if (st.say) box.appendChild(h('p', { class: noteCls(st.say), role: 'status', text: st.say }));
        return box;
      }

      /* Post 문서 머리 둘째 줄(C-ART-4 · 5): 검사 결과 · 크기 · 시각(12/400). 다 채움 = 끝남 아이콘(C-STATE-1) + 글, 빈 칸 있음 = 아이콘 없이 경고 글(아래 노란 띠는 그대로),
         칸 수를 확인 못 함 = 확인 못 함 아이콘. 세는 중이면 아이콘 없이 글만. 옛 오른쪽 칸(문서 검사 · 할 수 있는 일 · 버전 이력)은 두지 않는다(C-ART-3) */
      var DL_EXT = /\.(md|txt|csv|xlsx|pptx|docx|pdf|png|jpe?g|gif)$/i;
      function headMeta(f) {
        var cells = cellsOf(f), kind = !cells ? '' : cells.pending ? 'pending' : !cells.known ? 'unk' : cells.empty ? 'empty' : 'done';
        var line = h('p', { class: 'dhmeta', 'data-check': kind || null });
        if (kind === 'done' || kind === 'unk') line.appendChild(window.BHPostScene.badge(kind));
        // 검사 결과와 크기 · 시각은 한 글 줄로 잇는다. 따로 flex 칸이면 칸 사이 8px 가 「 · 」 앞에 더 붙어 간격이 어긋난다
        var rest = sizeWhen(f).join(' · ');
        var txt = h('span', { class: 'dh-txt' });
        if (cells) txt.appendChild(h('span', { class: 'dh-chk' + (kind === 'empty' ? ' warn' : ''), text: cellsText(cells) }));
        if (rest) txt.appendChild(document.createTextNode((cells ? ' · ' : '') + rest));
        if (txt.childNodes.length) line.appendChild(txt);
        return line;
      }

      // 첨부는 세션마다 따로 읽은 것이라 세션별로 한 칸씩. 넣고 뺀 결과가 오면 그 세션 몫만 바꿔 다시 그린다.
      function attachBoxes() {
        return (st.parts || []).map(function (p) {
          return attachBlock(p.session, p.attachments, function (list) { if (list) p.attachments = list; else loadedAt = 0; if (alive) draw(); });
        }).filter(Boolean);
      }
      function title(eb, h1, line) {
        return h('div', { class: 'ptitle' }, h('span', { class: 'eb', text: eb }), h('h1', { text: h1 }), line ? h('span', { class: 'line', text: line }) : null);
      }
      // Post: 다시 그려도(고르기·판 바뀜·읽기 끝·세션이 움직여 다시 모으기) 키보드로 누르던 곳에 포커스가 남게 한다. 노드가 새로 생겨 그대로면 body 로 떨어진다.
      // 알아보는 값: 문서 줄은 data-dkey, 입력칸은 id, 나머지(시트 탭·이전 판 칸·단추·링크)는 태그·class·글과 몇 번째인지. 누르던 곳이 없어졌으면(결과 화면 → 목록) 고른 문서 줄로.
      function sameAs(tag, cls, text) { return [].filter.call(page.querySelectorAll(tag), function (n) { return n.className === cls && n.textContent === text; }); }
      function focusKey() {
        var a = document.activeElement;
        if (!isPost() || !a || a === page || !page.contains(a)) return null;
        if (a.classList.contains('drow')) return { dkey: a.getAttribute('data-dkey') };
        if (a.id) return { id: a.id };
        if (a.tagName === 'SUMMARY' && a.getAttribute('data-sumkey')) return { sum: a.getAttribute('data-sumkey') };  // 접는 칸은 어느 문서·세션 것인지로 알아본다(글이 바뀌거나 위 칸이 생기고 없어져도)
        return { tag: a.tagName, cls: a.className, text: a.textContent, i: sameAs(a.tagName, a.className, a.textContent).indexOf(a) };
      }
      function focusBack(k) {
        if (!k) return;
        var t = k.dkey ? [].filter.call(page.querySelectorAll('.drow'), function (b) { return b.getAttribute('data-dkey') === k.dkey; })[0]
          : k.sum ? [].filter.call(page.querySelectorAll('summary'), function (n) { return n.getAttribute('data-sumkey') === k.sum; })[0]  // 「이전 판 N개」 는 판이 늘면 글이 바뀌니 글이 아니라 어느 문서 것인지로
          : k.id ? document.getElementById(k.id) : sameAs(k.tag, k.cls, k.text)[k.i];
        if (!t || t.disabled || !page.contains(t)) t = page.querySelector('.drow[aria-current="true"]') || page.querySelector('.drow');
        if (t) t.focus({ preventScroll: true });
      }
      function draw() {
        var k = focusKey();
        drawNow();
        focusBack(k);
      }
      function drawNow() {
        clear(page);
        if (!kit.loaded()) { page.appendChild(title('산출물', '내가 만든 문서')); page.appendChild(kit.loadingBox('세션을 불러오는 중이에요.')); return; }
        if (!pool().length) { page.appendChild(title('산출물', '내가 만든 문서')); page.appendChild(h('section', { class: 'light dsec' }, UI.EmptyState({ legacy: 'note-muted', text: '아직 만든 문서가 없어요. 작업을 시작하면 세션이 만든 문서가 여기에 모여요.' }), h('div', { class: 'acts' }, kit.linkButton('/new', { variant: 'primary', legacy: 'btn', text: '새 작업 시작하기' })))); return; }
        if (!st.parts) { page.appendChild(title('산출물', '내가 만든 문서')); page.appendChild(kit.loadingBox('문서를 모으는 중이에요.')); return; }
        var all = docs();
        multiSess = isPost() && all.reduce(function (n, d) { return n.indexOf(d.session.id) < 0 ? n.concat(d.session.id) : n; }, []).length > 1;
        var failed = st.parts.filter(function (p) { return p.failed; }), unsure = st.parts.filter(function (p) { return p.unknown && !p.failed; }), gone = st.parts.filter(function (p) { return p.gone; });
        var notes = [];
        if (failed.length) notes.push(UI.ErrorState({ legacy: 'note-attn', text: failed.length + '개 세션의 문서를 읽지 못했어요. 목록에 빠진 문서가 있을 수 있어요.' }));
        else if (unsure.length) notes.push(h('p', { class: 'note-attn', role: 'status', text: unsure.length + '개 세션은 git 상태를 읽지 못해서 올림 여부를 "확인 못 함"으로 보여요.' }));
        if (gone.length) notes.push(h('p', { class: 'note-muted', role: 'status', 'data-docs-gone': String(gone.length), text: goneNote(gone.length) }));
        // Post: 세션이 DOCS_PAGE_MAX 개를 넘으면 오래된 세션의 문서는 읽지 않는다. 말 없이 빠지면 "없다" 로 읽히니 몇 개가 빠졌는지 알린다.
        var rest = isPost() ? sessionList().filter(function (s) { return !s.handedOffTo; }).length - pool().length : 0;
        if (rest > 0) notes.push(h('p', { class: 'note-muted', role: 'status', 'data-docs-more': String(rest), text: '최근에 움직인 세션 ' + pool().length + '개의 문서만 모았어요. 더 오래된 세션 ' + rest + '개의 문서는 여기에 안 나와요.' }));
        st.parts.forEach(function (p) { if (p.note && !p.unknown) notes.push(h('p', { class: 'note-muted', role: 'status', text: p.note })); });  // 칩은 그대로 두고 안내만 한 줄 더한다
        if (!all.length) { page.appendChild(title('산출물', '내가 만든 문서')); page.appendChild(h('section', { class: 'light dsec' }, notes, UI.EmptyState({ legacy: 'note-muted', text: rest > 0 ? '모은 세션에는 고객 양식으로 내보낸 산출물이 없어요.' : '아직 고객 양식으로 내보낸 산출물이 없어요.' }), attachBoxes())); return; }
        // 시안 G-15: 방금 고객 양식 xlsx 를 뽑았으면(가장 최근 산출물이 그 파일) 목록 없이 결과 화면을 먼저 보인다. '문서 목록 보기' 로 나가면 시안 G-14 목록 화면.
        var fresh = st.view === 'list' ? null : L.latestFormXlsx(all);
        if (fresh && (!st.sel || st.sel === fresh.key || st.inResult)) {
          st.inResult = true;
          if (st.sel !== fresh.key) setTimeout(function () { if (alive && st.sel !== fresh.key) pick(fresh); }, 0);
          page.appendChild(h('div', { class: 'ptitle-row' }, title('산출물 · 고객 양식', '고객 양식으로 내보냈어요', L.formSubtitle(fresh.file.path)),
            UI.Button({ variant: 'secondary', size: 'sm', legacy: 'pill line sm', text: '문서 목록 보기', onClick: function () { st.view = 'list'; st.inResult = false; st.sel = null; st.picked = null; st.auto = false; draw(); } })));
          page.appendChild(h('section', { class: 'light dres' }, notes, resultBody(fresh, fresh.session.canSend !== false)));
          return;
        }
        page.appendChild(title('산출물', '내가 만든 문서'));
        var sec = h('section', { class: 'light dsec' }, notes);
        // 시안 G-14: 처음 들어오면 가장 최근 글 문서(md)를, 없으면 가장 최근 문서를 골라 미리보기까지 보인다. 한 번만(사람이 고른 뒤엔 건드리지 않는다).
        if (!st.sel && !st.auto) {
          st.auto = true;
          var first = all[0];
          setTimeout(function () { if (alive && !st.sel) pick(first); }, 0);
        }
        var cur = selected();
        var lb = listBox(all);
        attachBoxes().forEach(function (b) { lb.appendChild(b); });
        sec.appendChild(h('div', { class: 'dgrid' }, lb,
          cur ? previewBox(cur) : h('div', { class: 'dprev' }, h('p', { class: 'empty-line', text: '왼쪽에서 문서를 골라 주세요. 미리보기와 고치기 입력칸이 여기에 나와요.' }))));
        page.appendChild(sec);
      }
      draw(); refresh();
      return {
        title: function () { return '산출물'; },
        onData: refresh, onSession: refresh, onRequest: function () {}, onRemoved: refresh,
        destroy: function () { alive = false; clearTimeout(timer); }
      };
    }

    function docsPanel(onShape) {
      var el = h('section', { class: 'docs', 'aria-label': '만든 문서' });
      var listBox = h('div', { class: 'docs-list' });
      var pane = h('div', { class: 'docs-pane paper', hidden: true });
      var wrap = h('div', { class: 'docs-wrap' }, pane, listBox);  // 시안 G-09: 위에 흰 문서 미리보기, 아래에 문서 줄
      el.appendChild(h('h2', { class: 'eb', title: '이 세션에서 쓴 파일과 시작 뒤 새로 바뀐 파일이에요. 같은 폴더의 다른 세션이 바꾼 파일이 섞일 수 있어요.', text: '만든 산출물' }));
      el.appendChild(wrap);
      var st = { files: null, error: null, selected: null, preview: null, previewError: null, sheet: 0, note: '', at: 0, stamp: null };
      var last = null, alive = true, loading = false;

      function fetchFiles(s) {
        if (loading) return;
        loading = true; st.at = Date.now();
        api('GET', '/api/sessions/' + sid(s) + '/files').then(function (d) { st.files = L.docList(kit.listOf(d, 'files')).filter(L.isFormOutput); st.attach = kit.listOf(d, 'attachments'); st.error = null; st.unknown = d && d.unknown ? String(d.reason || '') : null; st.note = d && d.note ? String(d.note) : ''; st.truncated = !!(d && d.truncated); },
          function (e) { st.error = e; }).then(function () { loading = false; if (alive) { drawList(); autoPick(); } });
      }
      function selectFile(f) {
        st.selected = f.path; st.preview = null; st.previewError = null; st.sheet = 0; st.note = '';
        drawList(); drawPane();
        api('GET', '/api/sessions/' + sid(last) + '/files/preview' + kit.qs({ path: f.path })).then(function (d) { st.preview = L.normPreview(d); },
          function (e) { st.previewError = e; }).then(function () { if (alive && st.selected === f.path) drawPane(); });
      }
      function openFile(mode) {
        st.note = mode === 'reveal' ? '탐색기를 여는 중이에요.' : '기본 프로그램으로 여는 중이에요.'; drawPane();
        api('POST', '/api/sessions/' + sid(last) + '/files/open', { path: st.selected, mode: mode }).then(function () {
          st.note = mode === 'reveal' ? '탐색기에서 위치를 열었어요.' : '열었어요.';
        }, function (e) { st.note = failText(e, '열기'); }).then(function () { if (alive) drawPane(); });
      }

      function item(f, sub) {
        var picked = st.selected === f.path, c = sub ? null : L.docChip(f, last, st.unknown != null);
        return UI.RowButton({ legacy: 'drow' + (sub ? ' sub' : ''), legacyOn: 'on', current: true, selected: picked, attrs: { 'data-path': f.path }, onClick: function () { selectFile(f); }, children: [
          h('span', { class: 'dn' }, h('b', { class: 'wrap-any', text: kit.baseName(f.path) }),
            h('small', { text: [L.kindBadge(f), f.size != null ? kit.fmtSize(f.size) : '', f.mtime ? kit.clock(f.mtime) : ''].filter(Boolean).join(' · ') })),
          c ? chipOf(c.tone, c.text, chipTip(c), 'chip2 ' + c.tone) : null] });
      }
      // 처음엔 가장 최근 양식 파일(xlsx·pptx·docx)을 미리 보여 준다(#1037: md 는 이 목록에 없다). 사람이 닫을 방법은 없다(다른 문서를 고르면 바뀐다).
      function autoPick() {
        if (st.selected || st.auto || !st.files || !st.files.length) return;
        st.auto = true;
        selectFile(st.files[0]);
      }
      // 시안 G-07·16·18: 보여 줄 문서(또는 확인 못 했다는 말)가 없으면 세션 화면이 이 칸을 아예 두지 않는다.
      // 처음 불러오는 동안은 "불러오는 중이에요" 와 함께 칸을 두고, 다 읽은 뒤에 비어 있으면 거둔다.
      function has() { return !st.files || !!(st.error || st.files.length || (st.attach || []).length || st.unknown != null || st.truncated || st.note); }
      function drawList() {
        drawListBody();
        if (last && st.files) {
          var ab = attachBlock(last, st.attach, function (list) { if (list) st.attach = list; else st.at = 0; if (alive) drawList(); });
          if (ab) listBox.appendChild(ab);
        }
        if (onShape) onShape();
      }
      function drawListBody() {
        clear(listBox);
        if (st.error && !st.files) { listBox.appendChild(h('p', { class: 'note-muted', role: 'status', text: failText(st.error, '문서 목록') })); return; }
        if (!st.files) { listBox.appendChild(UI.Loading({ legacy: 'note-muted', text: '불러오는 중이에요.' })); return; }
        if (st.unknown != null) listBox.appendChild(h('p', { class: 'note-attn', role: 'status', text: '바뀐 문서를 확인하지 못했어요.' + (st.unknown ? ' (' + st.unknown + ')' : '') + ' 아래 목록에 빠진 문서가 있을 수 있어요.' }));
        if (st.note) listBox.appendChild(h('p', { class: 'note-muted', role: 'status', text: st.note }));
        if (st.truncated) listBox.appendChild(h('p', { class: 'note-attn', role: 'status', text: '문서가 너무 많아 목록이 잘렸어요. 더 있을 수 있어요.' }));
        if (!st.files.length) { listBox.appendChild(UI.EmptyState({ legacy: 'note-muted', text: st.unknown != null ? '확인된 산출물이 없어요.' : '아직 고객 양식으로 내보낸 산출물이 없어요.' })); return; }
        // 시안 G-08(일하는 중): 오른쪽은 문서 미리보기 한 장 — 다른 문서 목록은 눌렀을 때만 펼친다(고를 수 있게 남겨 둔다).
        // G-09(일을 마치고 내 차례): 미리보기 아래에 문서 줄 목록을 보인다.
        if (st.selected && !st.showList && last && last.status === 'running') {
          var others = st.files.length - 1;
          if (others > 0) listBox.appendChild(UI.Button({ variant: 'secondary', size: 'sm', legacy: 'disclose', attrs: { 'data-docs-more': '1', 'aria-expanded': 'false' }, text: '다른 문서 ' + others + '개 보기',
            onClick: function () { st.showList = true; drawList(); } }));
          return;
        }
        st.files.forEach(function (f) {
          listBox.appendChild(item(f, false));
          var olds = L.versionPaths(f);
          if (olds.length) {
            var det = h('details', { class: 'tech flat docs-old' }, h('summary', { 'data-sumkey': 'old|' + f.path, text: '이전 버전 ' + olds.length + '개' }));
            olds.forEach(function (v) { det.appendChild(item(v, true)); });
            listBox.appendChild(det);
          }
        });
      }
      function drawPreview(p) { return renderPreview(p, { sheet: st.sheet, name: kit.baseName(st.selected), setSheet: function (i) { st.sheet = i; drawPane(); } }); }
      function drawPane() {
        clear(pane);
        pane.hidden = !st.selected;
        if (!st.selected) return;
        var sel = (st.files || []).filter(function (f) { return f.path === st.selected; })[0], c = sel ? L.docChip(sel, last, st.unknown != null) : null;
        pane.appendChild(h('div', { class: 'pane-head' },
          h('span', { class: 'wrap-any', text: kit.baseName(st.selected) }),
          c ? chipOf(c.tone, c.text, chipTip(c), 'chip2 ' + c.tone) : null,
          h('span', { class: 'sp' }),
          UI.ButtonGroup({ children: [
            UI.Button({ variant: 'secondary', size: 'sm', legacy: 'pill line sm', text: '열기', onClick: function () { openFile('open'); } }),
            UI.Button({ variant: 'secondary', size: 'sm', legacy: 'pill line sm', text: '탐색기에서 위치 보기', onClick: function () { openFile('reveal'); } })] })));
        if (st.note) pane.appendChild(h('p', { class: noteCls(st.note), role: 'status', text: st.note }));
        if (st.previewError) pane.appendChild(h('p', { class: 'note-muted', role: 'status', text: failText(st.previewError, '미리보기') }));
        else if (!st.preview) pane.appendChild(UI.Loading({ legacy: 'note-muted', text: '불러오는 중이에요.' }));
        else pane.appendChild(drawPreview(st.preview));
      }
      function update(s) {
        last = s;
        var stamp = [s.updatedAt, (s.changedFiles || []).length].join('|');
        if (!st.files || (stamp !== st.stamp && Date.now() - st.at > DOCS_REFETCH_MS)) { st.stamp = stamp; fetchFiles(s); }
        drawList();
      }
      drawList();
      return { el: el, update: update, has: has, destroy: function () { alive = false; } };
    }

    /* ---------- 새 작업: 순서 칸("이렇게 진행돼")과 분석한 갈래 보여 주고 바꾸기 ---------- */
    /* 순서 칸은 스킬 명령이 아니라 쉬운 말로 보인다. 이름은 단계의 plain(없으면 short·name), 설명은 easy(없으면 종류별 한마디).
       확인 화면(o.review)은 첫 칸을 지금 단계로 테두리 강조하고 "이번 세션", 둘째 칸부터는 brief(없으면 easy), 맨 끝에 다음 갈래 칸("다음 세션")을 더한다. */
    var STEP_NOTE = { skill: function () { return ''; }, work: function () { return '직접 하는 일'; }, human: function () { return '사람이 확인'; }, wait: function () { return '밖에서 일이 끝나길 기다려요'; } };
    // 이 갈래 다음에 오는 갈래 하나: next.flow, 없으면 srsColumn 갈림길 중 처음으로 갈래가 있는 것(workflow.json 에 적힌 순서)
    function nextFlowOf(flow, flows) {
      var n = flow.next, id = '';
      if (n && n.flow) id = n.flow;
      else if (n && n.srsColumn) { var br = n.srsColumn.branches || {}; Object.keys(br).some(function (k) { if (br[k] && br[k].flow) { id = br[k].flow; return true; } return false; }); }
      return id ? (flows || []).filter(function (f) { return f.id === id; })[0] || null : null;
    }
    function flowCells(flow, o) {
      o = o || {};
      var steps = kit.listOf(flow, 'steps');
      // Post: 번호를 동그라미 칩으로 따로 그린다(글자는 "1 이름" 그대로, 시안 new 의 순서 판)
      var post = !!(window.BH && window.BH.getTheme && window.BH.getTheme() === 'post');
      function label(n, t) { return post ? [h('span', { class: 'fs-n', text: String(n) }), ' ' + t] : (n + ' ' + t); }
      var cells = steps.map(function (st, i) {
        var note = o.review ? (i === 0 ? '이번 세션' : st.brief || st.easy || '') : st.easy || '';
        if (!note && STEP_NOTE[st.kind]) note = STEP_NOTE[st.kind](st);
        return h('div', { class: 'fs' + (o.review && i === 0 ? ' now' : '') }, h('b', null, label(i + 1, st.plain || st.short || st.name || st.id)), note ? h('small', { text: note }) : null);
      });
      var nx = o.review ? nextFlowOf(flow, o.flows) : null;
      if (nx) cells.push(h('div', { class: 'fs next', 'data-next-flow': nx.id }, h('b', null, label(steps.length + 1, nx.name)), h('small', { text: '다음 세션' })));
      return h('div', { class: 'flow', 'data-flow-cells': flow.id }, cells);
    }
    // update({cwd, flowId, note}): 갈래 id 가 있으면 그 갈래의 순서를, 없으면 note 를 보인다.
    function flowPreview() {
      var el = h('div', { class: 'flowpreview', 'data-flow-preview': '1' }), alive = true, last = null;
      function draw(r) {
        clear(el);
        if (!last || !last.flowId) { el.appendChild(h('p', { class: 'quiet', text: last ? last.note || '' : '' })); return; }
        if (!r) { el.appendChild(UI.Loading({ legacy: 'quiet', text: '불러오는 중이에요.' })); return; }
        if (!r.ok) { el.appendChild(h('p', { class: 'quiet', role: 'status', text: failText(r.error, '진행 순서') })); return; }
        var flow = kit.listOf(r.data, 'flows').filter(function (f) { return f.id === last.flowId; })[0];
        el.appendChild(flow ? flowCells(flow) : UI.EmptyState({ legacy: 'quiet', text: '이 프로젝트에는 이 일의 순서가 없어요.' }));
      }
      function update(o) {
        last = o;
        draw(null);
        if (o.flowId) flowsFor(o.cwd).then(function (r) { if (alive && last === o) draw(r); });
      }
      return { el: el, update: update, destroy: function () { alive = false; } };
    }

    /* ---------- 새 작업: 분석한 갈래 보여 주고 바꾸기 ---------- */
    // update({cwd, found, selected, onPick(id)})
    // 시안 G-06 구성: 갈래 설명은 AI 말 한 줄 안에 합쳐지고(line), 그 아래에 순서 칸(el), "다른 갈래로 바꾸기"는 아래 단추 줄(tail)과 고르는 칸(grid)에 따로 둔다.
    function flowChooser() {
      var el = h('section', { class: 'flowchoose', hidden: true });
      var line = h('span', { class: 'flow-ai', 'data-flow-line': '1' });
      var tail = h('span', { class: 'flow-tail' });
      var grid = h('div', { class: 'flowgrid', hidden: true });
      var open = false, alive = true, last = null;
      // 갈래 목록에서 못 찾으면 서버 분석 결과가 준 이름(found.name · alternativeName)을 쓰고, 그것도 없으면 일반 말을 쓴다. id 는 화면에 내지 않는다.
      function nameOf(flows, id, fallback) { var f = flows.filter(function (x) { return x.id === id; })[0]; return (f && f.name) || fallback || '다른 일'; }
      function foundName(found, id) { return found && (id === found.id ? found.name : id === found.alternativeId ? found.alternativeName : '') || ''; }
      function draw(r) {
        clear(el); clear(line); clear(tail); clear(grid);
        el.hidden = true; grid.hidden = true;
        if (!last || !r) return;
        if (!r.ok) { el.hidden = false; el.appendChild(h('p', { class: 'note-muted', text: failText(r.error, '작업 플로우') })); return; }
        var flows = kit.listOf(r.data, 'flows').filter(function (f) { return !(f.exposure && f.exposure.visible === false); });
        if (!flows.length) return;
        // 도구 스킬만 쓰는 일(scaffold, cts, role, manual …)은 어느 갈래에도 억지로 넣지 않는다. 서버가 같은 id(none)로 알아듣는다.
        flows.push({ id: L.NO_FLOW_ID, name: '순서 없이 이 도구만', steps: [] });
        var found = last.found, picked = last.selected;
        var cur = flows.filter(function (f) { return f.id === picked; })[0];
        // 종류 버튼으로 고른 갈래를 AI 가 다르게 보면 조용히 덮어쓰지 않고 먼저 묻는다(#668).
        var conflict = !last.userPicked && L.kindConflict(found, last.kindFlowId);
        if (conflict) {
          var aiName = nameOf(flows, conflict.id, foundName(found, conflict.id));
          el.hidden = false;
          el.appendChild(askCard({
            id: 'flow', label: 'AI 추천 확인',
            lead: ['AI 는 ', h('b', { text: aiName }), ' 부터 하자고 해요' + (conflict.reason ? ': ' + conflict.reason : '')],
            block: last.insist ? L.devBlock(last.kindFlowId, last.ready) : '',
            switchText: aiName + ' 쪽으로 바꾸기 (추천)', keepText: last.kindName || '그래도 ' + nameOf(flows, last.kindFlowId, ''),
            onSwitch: function () { last.onPick(conflict.id); }, onKeep: function () { last.onKeep(); }
          }));
          return;
        }
        if (found && found.confident === false && found.alternativeId && !last.userPicked) {
          el.hidden = false;
          el.appendChild(h('p', { class: 'note-muted', text: '어느 쪽에 더 가까운지 골라 주세요. ' + (found.reason || '') }));
          var two = UI.Row({ legacy: 'chips', wrap: true });
          [found.id, found.alternativeId].forEach(function (id) {
            two.appendChild(UI.Option({ legacy: 'btn', selected: picked === id, attrs: { 'data-flow': id }, text: nameOf(flows, id, foundName(found, id)), onClick: function () { last.onPick(id); } }));
          });
          el.appendChild(two);
        } else if (cur && cur.id === L.NO_FLOW_ID) {
          line.appendChild(document.createTextNode(' 도구만 쓰는 일이라 정해진 순서 없이 그 도구 스킬로 바로 시작할게요.' + (found && found.id === cur.id && found.reason ? ' ' + found.reason : '')));
        } else if (cur) {
          line.appendChild(document.createTextNode(' 이 일은 '));
          line.appendChild(h('b', { text: cur.name }));
          line.appendChild(document.createTextNode(' 플로우예요.' + (found && found.id === cur.id && found.reason ? ' ' + found.reason : '')));
          el.hidden = false;
          el.appendChild(flowCells(cur, { review: true, flows: flows }));
        } else {
          line.appendChild(document.createTextNode(' 고르지 않으면 정해진 순서 없이 시작할게요.'));
        }
        var blocked = last.kindFlowId === 'dev' && picked === 'dev' ? L.devBlock('dev', last.ready) : '';  // 종류 버튼으로 개발을 골랐는데 Spec 이 없다고 확실할 때
        if (blocked) { el.hidden = false; el.appendChild(h('p', { class: 'note-attn', role: 'alert', 'data-ask-block': '1', text: blocked })); }
        tail.appendChild(UI.Button({ variant: 'secondary', size: 'sm', icon: 'chev', legacy: 'disclose', attrs: { 'aria-expanded': String(open) }, text: '다른 플로우로 바꾸기', onClick: function () { open = !open; draw(r); } }));
        if (open) {
          grid.hidden = false;
          flows.forEach(function (f) {
            grid.appendChild(UI.Option({ size: 'sm', legacy: 'chip', selected: f.id === picked, attrs: { 'data-flow': f.id }, text: f.name, onClick: function () { last.onPick(f.id); } }));
          });
        }
      }
      function update(o) {
        last = o;
        flowsFor(o.cwd).then(function (r) { if (alive) draw(r); });
      }
      return { el: el, line: line, tail: tail, grid: grid, update: update, destroy: function () { alive = false; } };
    }

    /* ---------- 홈 ---------- */
    function approvalCard(box, onMerged) {
      var cwds = homeCwds();
      var sig = cwds.join('|');
      if (box.dataset.sig === sig && box.dataset.ready) return;
      box.dataset.sig = sig;
      Promise.all(cwds.map(approvalsFor)).then(function (rs) {
        if (box.dataset.sig !== sig || !box.isConnected) return;
        var live = liveResults(cwds, rs);
        if (live.gone && homeCwds().join('|') !== sig) { approvalCard(box, onMerged); if (box.dataset.ready) return; }  // 지운 폴더를 빼고 다음 폴더로 다시 읽는다(앞에 그린 칸은 그대로 둔다)
        box.dataset.ready = '1';
        var merged = L.mergeApprovals(live.list.map(function (x) { return x.r.ok ? x.r.data : null; }));
        clear(box);
        if (onMerged) onMerged(merged);
        var compact = !!box.dataset.compact;  // 홈 "검토 요청(PR)" 칸 안(시안 G-11): 머리 없이 줄만
        if (merged.state === 'yes') {
          var items = merged.items;
          if (!compact) {
            // 세션이 없을 때의 따로 선 칸: eb 머리 + 줄(이름 · 오른쪽 짧은 글). 머리와 문장은 각자 한 줄(.blk)
            box.appendChild(h('span', { class: 'eb blk', text: '내가 승인할 PR ' + items.length + '건' }));
            if (!items.length) box.appendChild(UI.EmptyState({ legacy: 'quiet blk', text: '지금 기다리는 PR 이 없어요.' }));
          }
          items.forEach(function (it) {
            var url = kit.safeHttp(it.url);
            var label = (compact ? '내가 승인할 PR ' : '') + '#' + it.number + ' ' + (it.title || '');
            box.appendChild(h('div', { class: 'srow2', 'data-approval': String(it.number) }, url ? h('a', { class: 'lm', href: url, target: '_blank', rel: 'noopener noreferrer', text: label }) : h('span', { class: 'lm', text: label }),
              h('span', { text: (it.author ? it.author + (compact ? ' 가 올림' : '') : '') + (it.staleApproval ? ' · 새 변경 뒤 다시 확인' : '') })));
          });
        } else if (merged.state === 'unknown') {
          if (!compact) box.appendChild(h('span', { class: 'eb blk', text: '내가 승인할 PR' }));
          box.appendChild(h('span', { class: 'note-attn blk', role: 'status', text: '승인할 PR 을 확인하지 못했어요 · ' + (merged.reason || '이유를 읽지 못했어요.') }));
        }
      });
    }

    // 홈 "고쳐야 할 내 PR"(시안 G-24, #735): 내가 올린 열린 PR 중 자동 검사가 실패한 것. 세션에 연결되지 않은 PR 도 gh 로 읽는다.
    // 못 읽은 폴더는 없는 것으로 치지 않고 "? 확인 못 함" 줄로 알린다. 고치라고 하기는 그 PR 의 세션이 있고 보낼 수 있으면 그 세션에, 아니면 새 작업 입력칸에 문장을 넣어 간다.
    var FIX_ROWS = 3;
    function fixCard(box) {
      var cwds = homeCwds();
      var sig = cwds.join('|');
      function target(it) {
        return sessionList().filter(function (s) {
          return s.status !== 'ended' && s.canSend !== false && ((s.flowPr && s.flowPr.number === it.number) || (it.branch && s.branch === it.branch));
        })[0] || null;
      }
      function say(it) { return 'PR #' + it.number + (it.title ? ' (' + it.title + ')' : '') + ' 의 자동 검사가 실패했어. 실패한 검사를 보고 고쳐 줘.'; }
      function paint() {
        var d = box._fix;
        clear(box);
        if (!d) return;
        var fails = d.items, shown = fails.slice(0, FIX_ROWS);
        // Cozy Office: 고칠 PR 카드가 있으면 못 읽은 폴더는 둘째 카드로 가르지 않고 첫 카드 안 한 줄(unknown Notice)로 둔다 — 아래 칸 줄의 카드 하나가 한 칸이다
        var unkLine = postTheme() && d.unknown.length && shown.length ? UI.Notice({ role: 'unknown', legacy: 'fix-unk', text: '확인 못 함 · ' + d.unknown.join(' / ') }) : null;
        shown.forEach(function (it, i) {
          var url = kit.safeHttp(it.url), s = target(it), msg = h('span', { class: 'quiet', role: 'status', hidden: true });
          var label = '#' + it.number + ' ' + (it.title || '') + ' · 검사 실패';
          var btn = UI.Button({ variant: (window.BH && window.BH.getTheme && window.BH.getTheme() === 'post') ? 'secondary' : 'primary', size: 'sm', legacy: 'pill dark', attrs: { 'data-fix-send': String(it.number) }, text: 'AI 에게 고치라고 하기', onClick: function () {
            if (!s) { startNew(say(it)); return; }
            btn.disabled = true;
            api('POST', '/api/sessions/' + sid(s) + '/messages', { text: say(it) }).then(function () { msg.textContent = '세션에 보냈어요.'; },
              function (e) { msg.textContent = failText(e, '보내기'); }).then(function () { msg.hidden = false; btn.disabled = false; });
          } });
          box.appendChild(h('div', { class: 'fixpr', 'data-fix-pr': String(it.number) },
            h('div', { class: 'ft' }, h('span', { class: 'eb', role: 'heading', 'aria-level': '2', text: '고쳐야 할 내 PR' + (i === 0 ? ' ' + fails.length + '건' : '') }), h('br'),
              h('b', null, url ? h('a', { href: url, target: '_blank', rel: 'noopener noreferrer', text: label }) : label)),
            i === 0 ? unkLine : null, msg, btn));
        });
        if (fails.length > shown.length) box.appendChild(h('span', { class: 'quiet', text: '고쳐야 할 PR 이 ' + (fails.length - shown.length) + '건 더 있어요.' }));
        if (d.unknown.length && !unkLine) {
          box.appendChild(h('div', { class: 'fixpr unk', 'data-fix-pr': 'unknown' },
            h('div', { class: 'ft' }, h('span', { class: 'eb', role: 'heading', 'aria-level': '2', text: '고쳐야 할 내 PR' }), h('br'),
              h('b', { text: '? 확인 못 함 · ' + d.unknown.join(' / ') }))));
        }
      }
      if (box.dataset.sig === sig && box.dataset.ready) { paint(); return; }  // 세션만 바뀌면 다시 읽지 않고 단추의 대상만 새로 정한다
      box.dataset.sig = sig;
      Promise.all(cwds.map(myPrsFor)).then(function (rs) {
        if (box.dataset.sig !== sig || !box.isConnected) return;
        var live = liveResults(cwds, rs);
        if (live.gone && homeCwds().join('|') !== sig) { fixCard(box); if (box.dataset.ready) return; }  // 지운 폴더를 빼고 다음 폴더로 다시 읽는다
        box.dataset.ready = '1';
        var items = [], seen = {}, unknown = [];
        live.list.forEach(function (x) {
          var r = x.r, name = kit.baseName(x.cwd) || x.cwd, d = r.ok ? r.data : null;
          if (!d) { unknown.push(name + ': ' + failText(r.error, '내 PR 목록')); return; }
          if (d.state === 'unknown') { unknown.push(name + ': ' + (d.reason || '내 PR 목록을 읽지 못했어요')); return; }
          (d.items || []).forEach(function (it) { if (it && it.checks === 'fail' && !seen[it.url || it.number]) { seen[it.url || it.number] = 1; items.push(it); } });
        });
        items.sort(function (a, b) { return (a.number || 0) - (b.number || 0); });
        box._fix = { items: items, unknown: unknown };
        paint();
      });
    }

    // 프로젝트 준비 안내: 세션이 있는 폴더 중 templates/·rules/ 가 없는 곳을 알린다. 읽지 못한 폴더는 숨기지 않고 '확인 못 함' 으로 적는다.
    function projectCard(box) {
      var cwds = homeCwds();
      var sig = cwds.join('|');
      if (box.dataset.sig === sig && box.dataset.ready) return;
      box.dataset.sig = sig;
      Promise.all(cwds.map(flowsFor)).then(function (rs) {
        if (box.dataset.sig !== sig || !box.isConnected) return;
        var live = liveResults(cwds, rs);
        if (live.gone && homeCwds().join('|') !== sig) { projectCard(box); if (box.dataset.ready) return; }  // 지운 폴더를 빼고 다음 폴더로 다시 읽는다
        box.dataset.ready = '1';
        clear(box);
        var lines = [], unk = [];
        live.list.forEach(function (x) {
          var r = x.r, name = kit.baseName(x.cwd) || x.cwd;
          if (!r.ok) { unk.push(name + ': 프로젝트 준비 여부를 확인하지 못했어요 - ' + failText(r.error)); return; }
          var pn = L.projectNotice(r.data);
          if (pn) lines.push(name + ': ' + pn.text);
          else { var fn = L.formsNotice(r.data); if (fn) lines.push(name + ': ' + fn.text); }
        });
        // 할 일 안내는 시안의 흰 칸(.lt). 정말 못 읽은 폴더만 "? 확인 못 함" 모양(보라 점선)을 쓴다.
        if (lines.length) {
          box.appendChild(h('section', { class: 'lt', 'data-project-card': '1' },
            h('span', { class: 'eb', text: '프로젝트 준비' }),
            lines.map(function (t) { return h('div', { class: 'srow2' }, h('span', null, h('b', { class: 'lw', text: '! ' }), t)); })));
        }
        if (unk.length) {
          box.appendChild(h('section', { class: 'approval-card unknown', 'data-project-card': 'unknown' },
            h('h2', { class: 'sect-h', text: '프로젝트 준비' }),
            h('ul', { class: 'plain-list' }, unk.map(function (t) { return h('li', null, h('span', { class: 'note-attn', text: t })); }))));
        }
      });
    }

    // 홈 아래 오른쪽 칸 "최근 산출물"(시안 G-11): 최근에 움직인 세션 몇 개의 문서 목록을 모아 가장 최근 몇 개를 칩과 함께 보인다.
    // 읽지 못하면 있는 것처럼 두지 않고 "확인 못 함" 이라고 쓴다.
    // 같은 목록으로 홈 숫자 칸 "이번 주 산출물" 도 센다(onWeek(n), 읽지 못하면 onWeek(null)). 이번 주에 움직인 세션은 WEEK_POOL 개까지 본다.
    var RECENT_POOL = 6, RECENT_ROWS = 4, WEEK_POOL = 20;
    function recentCard(box, onWeek) {
      var nowSec = Date.now() / 1000, all = sessionList();
      var recentFirst = all.filter(function (s) { return !s.handedOffTo; }).sort(function (a, b) { return (b.updatedAt || 0) - (a.updatedAt || 0); }).slice(0, RECENT_POOL);
      var pool = recentFirst.slice();
      L.weekPool(all, nowSec, WEEK_POOL).forEach(function (s) { if (pool.indexOf(s) < 0) pool.push(s); });
      // 순서만 바뀐 것(일하는 세션의 updatedAt 갱신)으로는 다시 읽지 않는다. 세션 묶음이 바뀔 때만 6개 파일 목록을 다시 묻는다.
      var sig = pool.map(function (s) { return s.id; }).sort().join('|');
      if (box.dataset.sig === sig && box.dataset.ready) return;
      // 일하는 세션이 있으면 최근 6개가 계속 바뀌어 매번 스무 개 넘는 목록(git 을 여러 번 실행)을 다시 읽게 된다. 5초에 한 번까지만 읽고, 모자란 시간 뒤에 한 번 다시 본다(#793)
      var wait = 5000 - (Date.now() - (Number(box.dataset.at) || 0));
      if (box.dataset.ready && wait > 0) {
        if (!box._later) box._later = setTimeout(function () { box._later = null; if (box.isConnected) recentCard(box, onWeek); }, wait);
        return;
      }
      box.dataset.at = String(Date.now());
      box.dataset.sig = sig;
      if (!box.dataset.ready) { clear(box); box.appendChild(UI.Title({ tag: 'span', legacy: 'eb', text: '최근 산출물' })); box.appendChild(UI.Loading({ legacy: 'quiet', inline: true, text: '불러오는 중이에요.' })); }
      Promise.all(pool.map(function (s) {
        return sessionDocs(s).then(function (d) { return { session: s, files: kit.listOf(d, 'files').filter(L.isFormOutput), unknown: !!(d && d.unknown) }; },  // 산출물 탭·세션 칸과 같은 기준(#1067)
          function (e) { return docsMiss(s, e); });
      })).then(function (parts) {
        if (box.dataset.sig !== sig || !box.isConnected) return;
        box.dataset.ready = '1';
        clear(box);
        box.appendChild(UI.Title({ tag: 'span', legacy: 'eb', text: '최근 산출물' }));
        var failed = parts.filter(function (p) { return p.failed; }).length, gone = parts.filter(function (p) { return p.gone; }).length;
        var allDocs = L.mergeDocs(parts), none = parts.length && failed + gone === parts.length;  // 한 세션도 못 읽었으면 "없음" 이 아니라 확인 못 함
        if (onWeek) onWeek(none ? null : L.weekDocCount(allDocs, Date.now() / 1000));
        var docs = allDocs.slice(0, RECENT_ROWS);
        if (none) { box.appendChild(UI.Notice({ role: 'unknown', legacy: 'note-attn', inline: true, text: '확인 못 함 · 문서 목록을 읽지 못했어요.' })); return; }
        if (!docs.length) box.appendChild(UI.EmptyState({ legacy: 'quiet', text: '아직 고객 양식으로 내보낸 산출물이 없어요.' }));
        docs.forEach(function (d) {
          box.appendChild(h('div', { class: 'srow2', 'data-doc': d.file.path }, h('span', { class: 'lm', title: d.session.title || null, text: kit.baseName(d.file.path) }),
            chipOf(d.chip.tone, d.chip.text, d.chip.title, 'chip2 ' + d.chip.tone)));
        });
        if (failed) box.appendChild(UI.ErrorState({ legacy: 'quiet', inline: true, text: '일부 세션의 문서를 읽지 못했어요. 목록에 빠진 문서가 있을 수 있어요.' }));
        if (gone) box.appendChild(h('span', { class: 'quiet', role: 'status', 'data-docs-gone': String(gone), text: goneNote(gone) }));
      });
    }

    // 자주 하는 일: 누르면 새 작업 화면의 입력칸에 이 문장을 미리 넣어 간다(새 작업 화면은 종류를 미리 고르는 인자를 받지 않는다).
    var KINDS = [
      ['요구사항정의서', '고객 요구를 SRS 로', '요구사항정의서(SRS)를 만들고 싶어. '],
      ['개발 Spec', '요구사항으로 설계서', '개발 Spec 을 만들고 싶어. '],
      ['사용자 매뉴얼', '화면 캡처 · pptx', '사용자 매뉴얼을 만들고 싶어. '],
      ['CTS 관리대장', '요청 건 · xlsx', 'CTS 관리대장에 요청 건을 더하고 싶어. '],
      ['Role 정리', '메뉴 배정 · xlsx', 'Role(사용자 권한) 메뉴 배정을 정리하고 싶어. '],
      ['개발하기', 'Spec 승인된 건', '새 기능을 개발하고 싶어. ']
    ];
    function startNew(text) { if (kit.startNew) kit.startNew(text); else kit.go('/new'); }
    function pad2(n) { return n < 10 ? '0' + n : '' + n; }
    function today() { var d = new Date(); return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()); }
    function issueOf(s) { var m = /^[\w.-]+\/(\d+)-/.exec(s.branch || ''); return m ? m[1] : ''; }
    function tile(label, value, cls) {
      return h('div', { class: 'tile2' + (cls ? ' ' + cls : '') }, h('span', { class: 'eb', text: label }), h('data', { class: 'v', text: value }));
    }
    function tbar(s) {
      var steps = L.stepsOf(s);
      if (!steps.length) return h('span', { class: 'none', text: '–' });
      return h('ol', { class: 'tbar', 'aria-label': '진행 순서' }, steps.map(function (st) {
        return h('li', { class: st.state, 'aria-current': st.state === 'now' ? 'step' : null, title: st.name + ' · ' + st.label },
          h('span', { class: 'sr-only', text: st.name + ' ' + st.label }));
      }));
    }
    function pendingOf(s) {
      return (s.pendingRequestIds || []).map(function (rid) { return { rid: rid, r: kit.requests.get(rid) }; })
        .filter(function (x) { return !(x.r && x.r.status && x.r.status !== 'pending'); })[0] || null;
    }
    // 아직 답 안 한 요청 번호. 내 차례 계산(BHLogic.turnItems·groupOf)이 띠·알림·레일과 같은 값을 쓰게 app.js 의 openIds 와 같은 규칙이다(#1027 D5)
    function openIds(s) {
      return (s.pendingRequestIds || []).filter(function (rid) { var r = kit.requests.get(rid); return !(r && r.status && r.status !== 'pending'); });
    }
    if (window.BHPostLogic) window.BHPostLogic.useOpenIds(openIds);  // Post 의 상태(stateOf: 목록 걸러보기·아바타·장면)도 처리된 요청을 내 차례로 세지 않게 같은 기준을 쓴다
    function emptyHome(root, approvals, projects) {
      var page = h('div', { class: 'page home' });
      var sub = h('p', { class: 'line', text: 'Claude Code 세션을 시작하면 왼쪽 목록에 생겨요. 지금 바로 맡길 일이 있으면 아래에서 시작하세요.' });
      // ui-allow R-FEEDBACK-1: 빈 상태 표시가 아니라 이 화면(첫 작업 시작)의 제목 h1 이다
      page.appendChild(h('div', { class: 'ptitle' }, h('span', { class: 'eb accent', text: '내 일' }), h('h1', { text: '아직 시작한 작업이 없어요' }), sub));
      // 시안 G-04: 서버가 기억한 마지막 폴더가 준비됐으면 "프로젝트 준비 끝 · 이름". 못 읽거나 준비됨이 아니면 위 문구 그대로.
      // J11(6회차): Cozy Office 에서 프로젝트를 골랐으면 서버의 마지막 폴더가 아니라 그 프로젝트(kit.projectPath)로 말한다
      var chosen = kit.projectPath ? kit.projectPath() : '';
      (chosen ? Promise.resolve({ path: chosen, name: kit.baseName(chosen) }) : api('GET', '/api/folders/last')).then(function (d) {
        if (!d || !d.path) return null;
        return api('GET', '/api/folders/recent').then(function (r) {
          var hit = kit.listOf(r, 'folders').filter(function (f) { return f && f.path === d.path && f.ready === 'yes'; })[0];
          if (hit && sub.isConnected) sub.textContent = '프로젝트 준비 끝 · ' + (d.name || kit.baseName(d.path));
        });
      }).then(null, function (e) { console.debug('마지막 폴더를 읽지 못했습니다', e); });
      var grid = h('div', { class: 'kinds' }, KINDS.map(function (k) {
        return UI.RowButton({ legacy: 'kind', attrs: { 'data-kind': k[0] }, onClick: function () { startNew(k[2]); }, children: [h('b', { text: k[0] }), h('small', { text: k[1] })] });
      }));
      var input = h('input', { id: 'home-brief', class: 'comp-in', 'data-ui': 'field-inner', type: 'text', placeholder: '하고 싶은 일을 적어 주세요. 예: 구매오더 조회 앱 요구사항 써 줘', autocomplete: 'off' });
      var form = h('form', { class: 'comp', 'data-ui': 'field-box', onSubmit: function (e) { e.preventDefault(); startNew(input.value); } },
        h('label', { class: 'sr-only', for: 'home-brief', text: '하고 싶은 일' }), input,
        UI.Button({ variant: 'primary', size: 'sm', legacy: 'pill dark', attrs: { type: 'submit' }, text: '보내기' }));
      page.appendChild(h('section', { class: 'light' }, h('h2', { text: '첫 작업을 시작해 볼까요?' }),
        h('p', { class: 'lm', text: '자주 하는 일이에요. 눌러도 되고, 아래에 하고 싶은 일을 그냥 적어도 돼요.' }), grid, form));
      page.appendChild(h('div', { class: 'tiles2' }, tile('답을 기다리는 일', '0', ''), tile('일하는 중', '0', ''), tile('만든 산출물', '0', '')));
      approvals.className = 'approvals lt';  // 세션이 없을 땐 표 아래 칸이 없으니 따로 선 흰 칸. 비면 숨는다(.lt:empty)
      page.appendChild(approvals);
      page.appendChild(projects);
      root.appendChild(page);
    }
    // 표시 약속(시안 16): 화면 어디서나 같은 뜻으로 쓰는 세 가지 표시
    function legend() {
      // Post(S1): 전체 폭 패널 대신 대화 판 안 한 줄 — 그린 아이콘 16px + 이름 12/600 + 풀이 12. Sauce 는 종전 흰 칸(.lt legend) 그대로.
      if (postTheme() && window.BHPostScene && window.BHPostScene.badge) {
        function item(kind, name, why) { return h('span', null, window.BHPostScene.badge(kind), h('b', { text: name }), h('span', { text: why })); }
        return h('div', { class: 'po-marks', role: 'group', 'aria-label': '표시 약속' },
          item('blocked', '막혔어요', '잘못을 찾았어요. 고쳐야 넘어가요'),
          item('unk', '확인하지 못했어요', '검사를 못 했어요. 통과로도 실패로도 치지 않아요'),
          item('turn', '답을 기다려요', '내 답이나 확인이 필요해요'));
      }
      // 시안 G-16: 막힘·확인 못 함 카드가 있는 세션 화면 아래, 전체 폭 흰 칸(.lt) 안에 줄(표시 | 뜻). 홈에는 없다(G-04·G-11).
      return h('div', { class: 'lt legend', role: 'group', 'aria-label': '표시 약속' },
        h('span', { class: 'eb', text: '표시 약속' }),
        h('div', { class: 'srow2' }, h('b', { class: 'lf', text: '✕ 막혔어요' }), h('span', { text: '잘못을 찾았어요. 고쳐야 넘어가요' })),
        h('div', { class: 'srow2' }, h('b', { class: 'lu', text: '? 확인하지 못했어요' }), h('span', { text: '검사를 못 했어요. 통과로도 실패로도 치지 않아요' })),
        h('div', { class: 'srow2' }, h('b', { class: 'lw', text: '! 답을 기다려요' }), h('span', { text: '내 답이나 확인이 필요해요' })));
    }
    /* 홈 숫자 칸의 "승인 기다리는 PR"·"이번 주 산출물"·"팀 기록" 세 칸과 그 값을 채우는 함수. Sauce 홈과 Post 홈(post-home.js)이 같이 쓴다.
       load() 를 부르면 팀 기록 숫자를 읽어 온다. */
    function homeStats() {
      var prVal = h('data', { class: 'v', text: '…' });
      var prTile = h('div', { class: 'tile2', 'data-pr-tile': '1' }, h('span', { class: 'eb', text: '승인 기다리는 PR' }), prVal);
      prTile.hidden = true;
      // 시안 G-11 의 넷째 칸 "이번 주 산출물". 값은 최근 산출물 칸이 읽은 문서 목록으로 센다(새로 묻지 않는다).
      var weekVal = h('data', { class: 'v', text: '…' });
      var weekTile = h('div', { class: 'tile2', 'data-week-tile': '1' }, h('span', { class: 'eb', text: '이번 주 산출물' }), weekVal);
      function showWeek(n) {
        weekVal.textContent = n == null ? '확인 못 함' : String(n);
        weekTile.className = 'tile2' + (n == null ? ' unk' : '');
      }
      // 시안 G-24 다섯째 칸 "팀 기록 · 아직 안 풀린 문제 n건 [보기]". 값은 기록 API(/api/trouble)의 열린 이슈 수다.
      // 일부 저장소만 읽었으면 title 에 적고, 하나도 못 읽었으면 0 이 아니라 "확인 못 함".
      var tbLine = h('span', { class: 'tline', role: 'status' }, UI.Loading({ inline: true, text: '불러오는 중이에요' }));
      var tbTile = h('div', { class: 'tile2', 'data-trouble-tile': '1' }, h('span', { class: 'eb', role: 'heading', 'aria-level': '2', text: '팀 기록' }), tbLine,
        h('div', { class: 'acts' }, kit.linkButton('/troubles', { variant: 'secondary', size: 'sm', legacy: 'pill line sm', text: '보기' })));
      function showTrouble(d, err) {
        var okP = d ? (d.projects || []).filter(function (p) { return p.ok; }) : [], badP = d ? (d.projects || []).filter(function (p) { return !p.ok; }) : [];
        clear(tbLine);
        tbLine.title = '';
        if (!d || !okP.length) {
          tbTile.className = 'tile2 unk';
          tbLine.textContent = '확인 못 함 · ' + (err ? err : badP[0] && badP[0].reason ? badP[0].reason : '기록을 읽을 저장소를 찾지 못했어요');
          return;
        }
        var n = d.stats && d.stats.open || 0;
        tbTile.className = 'tile2';
        tbLine.appendChild(document.createTextNode('아직 안 풀린 문제 '));
        tbLine.appendChild(h('b', { class: n ? 'w' : null, text: n + '건' }));
        if (badP.length) tbLine.title = badP.map(function (p) { return p.name; }).join(', ') + ' 는 읽지 못해 세지 못했어요.';
      }
      /* J11(Cozy Office): 프로젝트를 골랐으면 그 저장소의 기록만 센다(전에는 이 PC 가 아는 모든 저장소 합). kit.troubleScope() 가
         null 이면 거르지 않고(Sauce·모든 저장소), { key, has(root) } 면 그 저장소 기록 줄의 열린 수, 'wait' 면 아직 저장소 판정 전이라 기다린다. */
      var tbGen = 0, tbKey = null;
      function scopeKey() { var sc = kit.troubleScope ? kit.troubleScope() : null; return sc === 'wait' ? null : sc ? sc.key : ''; }
      function scoped(d) {
        var sc = kit.troubleScope ? kit.troubleScope() : null;
        if (!sc || sc === 'wait' || !d) return Promise.resolve(d);
        var mine = (d.projects || []).filter(function (p) { return p && sc.has(p.root); }), ok = mine.filter(function (p) { return p.ok && p.slug; })[0];
        if (!ok) return Promise.resolve({ projects: mine, stats: {}, loading: d.loading });
        return api('GET', '/api/trouble' + kit.qs({ limit: 1, status: 'open', project: ok.slug })).then(function (e) { return { projects: mine, stats: { open: (e && e.matched) || 0 }, loading: d.loading }; });
      }
      function loadTrouble(n, gen) {
        if (gen == null) {
          gen = ++tbGen;
          if (tbKey !== null && scopeKey() !== tbKey) { clear(tbLine); tbLine.title = ''; tbLine.appendChild(UI.Loading({ inline: true, text: '불러오는 중이에요' })); tbTile.className = 'tile2'; }  // 프로젝트를 바꿨으면 앞 프로젝트 숫자를 남기지 않는다
          tbKey = scopeKey();
        }
        if (tbKey === null) return;  // 저장소 판정 뒤 refresh 가 다시 부른다
        api('GET', '/api/trouble?limit=1').then(scoped).then(function (d) {
          if (gen !== tbGen) return;  // 그 사이 프로젝트를 바꿔 다시 읽기 시작했다
          if (d && d.loading && n < 30) { if ((d.projects || []).some(function (p) { return p.ok; })) showTrouble(d); setTimeout(function () { loadTrouble(n + 1, gen); }, 1500); return; }
          showTrouble(d);
        }, function (e) { if (gen === tbGen) showTrouble(null, e && e.message || '읽지 못했어요'); });
      }
      function showPr(merged) {
        if (merged.state === 'yes') { prVal.textContent = String(merged.items.length); prTile.className = 'tile2'; prTile.hidden = false; }
        else if (merged.state === 'unknown') { prVal.textContent = '확인 못 함'; prTile.className = 'tile2 unk'; prTile.hidden = false; }
        else prTile.hidden = true;
      }
      return { prTile: prTile, weekTile: weekTile, tbTile: tbTile, showPr: showPr, showWeek: showWeek, load: function () { loadTrouble(0); },
        refresh: function () { if (scopeKey() !== tbKey) loadTrouble(0); } };  // 고른 프로젝트가 바뀌었을 때만 다시 센다
    }
    /* 홈의 "세션 목록" 표와 "검토 요청(PR)" 칸. Sauce 홈과 Post 홈(post-home.js)이 같은 데이터·같은 칸을 쓴다. */
    function homeTable(list) {
        var head = h('tr', null, ['작업', '단계', '번호', '컨텍스트', '상태'].map(function (t) { return h('th', { scope: 'col', text: t }); }));
        var rows = list.map(function (s) {
          var g = L.groupOf(s, openIds), todoRow = g === 'todo' && !L.blockOf(s), ended = s.status === 'ended';
          var title = s.title || folderName(s) || '이름 없는 세션';
          var subs = L.runningSubCount(s);
          var rowPend = todoRow ? pendingOf(s) : null, rowPlan = !!(rowPend && rowPend.r && kit.isPlan && kit.isPlan(rowPend.r));
          var doing = ended ? '끝난 세션' : rowPlan ? '계획 확인 기다림' : s.currentAction ? L.plainAction(s.currentAction, kit.skillLabel) : (s.currentSkill ? kit.skillLabel(s.currentSkill) + ' 진행 중' : todoRow ? '답을 기다려요' : g === 'running' ? '작업하는 중' : '쉬는 중');
          var tip = doing + (subs ? ' · 서브에이전트 ' + subs + '개 실행 중' : '');  // 둘째 줄 대신 칩 title 로(시안: 상태 칸은 칩 하나)
          var bk = L.blockOf(s);
          var fixRow = !bk && !ended && g !== 'running' && !pendingOf(s) && L.prNeedsFix(s);  // 시안 G-24: PR 검사가 실패한 세션(일하는 중이 아닐 때)
          var an = !bk && window.BHApiNotice ? window.BHApiNotice.notice(s) : null;  // API 오류(#865)는 '끝남'·'쉬는 중' 이 아니라 ⚠ 오류로
          var chip = an && an.sideTone === 'err' ? h('span', { class: 'tagx err', title: an.title, text: an.side }) : bk ? h('span', { class: 'tagx ' + (bk.kind === 'cannot_check' ? 'unk' : 'fail'), title: bk.kind === 'cannot_check' ? '검사를 못 해서 멈췄어요. 통과도 실패도 아니에요' : '하네스 검사가 막았어요. 고친 뒤 이어서 해요', text: bk.kind === 'cannot_check' ? '? 확인하지 못했어요' : '✕ 막혔어요' })
            : todoRow || fixRow ? h('span', { class: 'tag', title: tip, text: fixRow ? '고쳐야 함' : '답을 기다려요' }) : h('span', { class: 'tag ok', title: tip, text: ended ? '끝났어요' : g === 'running' ? '일하는 중이에요' : '쉬는 중이에요' });
          var issue = issueOf(s), pr = prChip(s);
          var nums = h('td', { 'data-l': '번호' }, issue ? h('span', { class: 'mono', text: '이슈 #' + issue }) : null, pr, !issue && !pr ? h('span', { class: 'none', text: '–' }) : null);
          return h('tr', { class: todoRow ? 'attn' : '', 'data-session': s.id },
            h('td', { 'data-l': '작업' }, kit.link('/s/' + encodeURIComponent(s.id), { class: 'rt', text: title }),
              h('span', { class: 'rs', text: s.flowId ? (s.flowName || s.flowId) : '정해진 플로우 없음', title: s.cwd || null })),
            h('td', { 'data-l': '단계' }, tbar(s)),
            nums,
            h('td', { 'data-l': '컨텍스트' }, (function () {
              var m = L.memoryOf(s);
              return h('span', { class: 'mono' + (m.kind === 'unknown' ? ' unk' : '') + (m.level ? ' ' + m.level : ''), title: m.title, text: m.text });
            })()),
            h('td', { 'data-l': '상태' }, chip));
        });
        return h('section', { class: 'light tablebox' }, h('h2', { text: '세션 목록' }),
          h('table', { class: 'list' }, h('thead', null, head), h('tbody', null, rows)));
    }
    function homePrBox(list, approvals) {
        var own = list.filter(function (s) { return s.flowPr && s.flowPr.number; }).slice(0, 4);
        return h('div', { class: 'lt', 'data-pr-box': '1' }, h('span', { class: 'eb', role: 'heading', 'aria-level': '2', text: 'PR' }),
          own.length ? own.map(function (s) {
            var pr = L.prBadge(s.flowPr);
            return h('div', { class: 'srow2' }, h('span', { class: 'lm', text: 'PR #' + pr.number + (pr.title ? ' ' + pr.title : '') }), h('span', { text: pr.text }));
          }) : UI.EmptyState({ legacy: 'quiet', text: '이 콘솔의 세션에 연결된 PR 이 없어요.' }),
          approvals);
    }
    function homeView(root) {
      var approvals = h('div', { class: 'approvals' });
      var recent = h('div', { class: 'lt', 'data-recent': '1' });
      var projects = h('div', { class: 'projects' });
      var hs = homeStats(), prTile = hs.prTile, weekTile = hs.weekTile, tbTile = hs.tbTile, showPr = hs.showPr, showWeek = hs.showWeek;
      hs.load();
      var fixBox = h('div', { class: 'fixbox' });
      var homeOpen = false;  // "외 n건" 펼침. 이 화면에서만 기억한다
      function draw() {
        clear(root);
        if (!kit.loaded()) {
          root.appendChild(kit.conn() === 'down' ? kit.stateBox('warn', '서버에 연결할 수 없어요', '서버가 꺼졌을 수 있어요. 다시 연결을 시도하고 있어요.') : kit.loadingBox('세션을 불러오는 중이에요.'));
          return;
        }
        var list = sessionList();
        if (!list.length) { emptyHome(root, approvals, projects); approvalCard(approvals, showPr); projectCard(projects); return; }
        list.sort(function (a, b) { return L.sessionOrder(a, b, openIds); });  // 묶음 안에서는 시작 시각으로 고정(#1027 D-6)
        var c = L.counts(list, openIds), page = h('div', { class: 'page home' });
        var turns = L.turnItems(list, openIds);  // 내 차례: 사이드 띠·알림·레일과 같은 목록(막힘·확인 못 함은 따로, #790)
        var proj = folderName(list[0]);
        page.appendChild(h('div', { class: 'ptitle' }, h('span', { class: 'eb', text: today() + ' · ' + proj }), h('h1', { text: '오늘 내 일' })));  // "세션 n개 · …" 줄은 시안에 없다(타일이 같은 숫자를 보인다)
        page.appendChild(h('div', { class: 'tiles2' }, tile('답을 기다리는 일', String(turns.length), turns.length ? 'warn' : ''), tile('AI가 일하는 중', String(c.running), ''), prTile, weekTile, tbTile));  // 시안 G-11 순서 + G-24 다섯째 칸
        page.appendChild(fixBox);  // 시안 G-24: 타일 줄 바로 아래
        if (!turns.length) page.appendChild(h('p', { class: 'quiet', 'data-no-turn': '1', role: 'status', text: L.NO_TURN_TEXT }));

        // 내 차례 카드는 세션마다 하나(요청이 여럿이면 첫 요청). 고칠 PR 은 위 fixBox 에 따로 있어 카드에서 뺀다.
        var todo = list.filter(function (s) { return turns.some(function (t) { return t.s === s && (t.kind === 'request' || t.kind === 'turn'); }); });  // 올릴 차례도 카드(시안 G-11)
        // 내 차례는 가장 오래 기다린 한 건만 카드로 두고, 나머지는 "외 n건" 을 눌러 펼친다(펼침 상태는 이 화면에서만 기억).
        var waiting = todo.slice().sort(function (a, b) { return (a.updatedAt || 0) - (b.updatedAt || 0); });
        function callCard(s) {
          var pend = pendingOf(s), name = s.title || folderName(s) || '이름 없는 세션';
          var href = pend ? '/r/' + encodeURIComponent(pend.rid) : '/s/' + encodeURIComponent(s.id);
          var plan = !!(pend && pend.r && kit.isPlan && kit.isPlan(pend.r));  // 계획 확인 요청(#861)
          var verb = pend && pend.r && (kit.kindOf(pend.r) === 'elicitation' || kit.kindOf(pend.r) === 'question') ? '가서 답하기' : plan ? '가서 계획 보기' : pend ? '가서 승인하기' : '가서 확인하기';
          var what = pend ? (kit.requestTitle ? kit.requestTitle(pend.r) : (pend.r && pend.r.title) || '요청을 확인해 주세요') : s.turnSkill === 'deliver' ? kit.skillLabel(s.turnSkill) + ' 끝남. 다음을 정해 주세요' : '확인할 일이 있어요';  // 제목은 「확인할 일이 있어요」(눈썹 「답을 기다려요」 와 겹치지 않게, 문구 6회차). Post 덱(post-home.js cardAct)도 같은 글
          return h('div', { class: 'call', 'data-call': s.id },
            h('div', { class: 'ct' }, h('span', { class: 'eb', text: '답을 기다려요 · ' + name }), h('b', { text: what })),
            kit.linkButton(href, { variant: 'primary', legacy: 'pill dark', text: verb }));
        }
        if (waiting.length) {
          page.appendChild(callCard(waiting[0]));
          if (waiting.length > 1) {
            var rest = waiting.slice(1), more = h('div', { class: 'calls-more', 'data-calls-more': '1' }), moreBtn = UI.Button({ variant: 'secondary', size: 'sm', legacy: 'pill line sm', attrs: { 'data-calls-toggle': '1' }, text: '', onClick: function () { homeOpen = !homeOpen; paintMore(); } });
            var paintMore = function () {
              moreBtn.setAttribute('aria-expanded', String(homeOpen));
              moreBtn.textContent = homeOpen ? '접기' : '외 ' + rest.length + '건';
              clear(more);
              if (homeOpen) rest.forEach(function (s) { more.appendChild(callCard(s)); });
            };
            paintMore();
            page.appendChild(h('div', { class: 'calls-rest' }, moreBtn, more));
          }
        }

        // 훅이 막아 아직 안 풀린 세션(#790): 내 차례 카드와 따로, 같은 모양의 카드로 먼저 알린다. 글자에도 ✕·? 를 넣어 색에만 기대지 않는다
        list.forEach(function (s) {
          var bk = L.blockOf(s);
          if (!bk) return;
          var cant = bk.kind === 'cannot_check', name = s.title || folderName(s) || '이름 없는 세션';
          page.appendChild(h('div', { class: 'call', 'data-call-block': s.id, 'data-block-kind': bk.kind },
            h('div', { class: 'ct' }, h('span', { class: 'eb', text: (cant ? '? 확인하지 못했어요 · ' : '✕ 막혔어요 · ') + name }), h('b', { text: cant ? '검사를 못 해서 멈췄어요. 통과도 실패도 아니에요' : '하네스 검사가 막았어요. 고친 뒤 이어서 해요' })),
            kit.linkButton('/s/' + encodeURIComponent(s.id), { variant: 'primary', legacy: 'pill dark', text: '가서 보기' })));
        });

        page.appendChild(homeTable(list));
        // 시안 G-11 표 아래 두 칸: 왼쪽 검토 요청(PR) 줄, 오른쪽 최근 산출물 줄
        approvals.className = 'approvals';
        approvals.dataset.compact = '1';  // 검토 요청 칸 안에서는 줄로 그린다(시안 G-11)
        var prBox = homePrBox(list, approvals);
        page.appendChild(h('div', { class: 'grid3' }, prBox, recent));
        page.appendChild(projects);
        root.appendChild(page);
        recentCard(recent, showWeek);
        approvalCard(approvals, showPr);
        projectCard(projects);
        fixCard(fixBox);
      }
      draw();
      // 세션 이벤트가 초당 수십 번 와도 홈 표는 0.5초에 한 번, 프레임에 맞춰 다시 그린다(#793)
      var soonOn = false, soonLast = 0, gone = false;
      function drawSoon() {
        if (soonOn || gone) return;
        soonOn = true;
        setTimeout(function () {
          requestAnimationFrame(function () { soonOn = false; soonLast = Date.now(); if (!gone) draw(); });
        }, Math.max(0, 500 - (Date.now() - soonLast)));
      }
      // 열린 PR 의 상태(검사 통과·실패·병합)는 GitHub 에서 바뀌므로 홈이 열려 있는 동안 1분마다 다시 읽는다(#1027 D8). 홈을 떠나면 멈춘다.
      var prTimer = setInterval(function () {
        if (gone || !fixBox.isConnected || document.hidden) return;
        cache.myPrs = {};
        delete fixBox.dataset.ready;
        fixCard(fixBox);
      }, MY_PRS_POLL_MS);
      return { onData: drawSoon, onSession: drawSoon, onRequest: drawSoon, onRemoved: draw, title: function () { return ''; }, destroy: function () { gone = true; clearInterval(prTimer); } };
    }

    return {
      stepBar: stepBar, prCard: prCard, flowPreview: flowPreview, toolsRow: toolsRow, startChecksPanel: startChecksPanel, flowPanel: flowPanel, folderNotice: folderNotice,
      docsPanel: docsPanel, docsPage: docsPage, flowsFor: flowsFor, approvalsFor: approvalsFor, flowChooser: flowChooser, devReadyFor: devReadyFor, askCard: askCard, homeView: homeView, legend: legend, closeModal: closeModal,
      // Post 홈(post-home.js)이 Sauce 홈과 같은 데이터·칸을 쓰려고 꺼내 준다
      homeKit: { sessionList: sessionList, folderName: folderName, pendingOf: pendingOf, openIds: openIds, approvalCard: approvalCard, recentCard: recentCard, fixCard: fixCard, projectCard: projectCard, emptyHome: emptyHome, homeStats: homeStats, today: today, homeTable: homeTable, homePrBox: homePrBox }
    };
  }
})();
