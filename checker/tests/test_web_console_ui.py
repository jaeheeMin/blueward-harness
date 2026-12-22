"""웹 콘솔 화면 파일(static/*.js) 시험 (#558). node 가 있으면 순서 막대·버튼 노출 규칙을 가짜 DOM 위에서 확인한다.

서버(*.py)와는 상관없다. 화면이 믿는 API 모양은 flow-logic.js 의 순수 함수로 모아 두었다.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "plugins" / "harness" / "console" / "static"
_SAUCE_ONLY = ':where(:root:not([data-theme="post"]))'


def sauce_css(name: str = "app.css") -> str:
    """app.css·trouble.css 는 모든 선택자 앞에 Sauce 용 :where(:root:not([data-theme="post"])) 접두가 붙어 있다(Cozy 는 cozy-base.css). 규칙 모양을 보는 시험은 접두를 뗀 글을 본다."""
    t = (STATIC / name).read_text(encoding="utf-8")
    t = t.replace(_SAUCE_ONLY + " {", ":root {").replace(_SAUCE_ONLY + " ", "")
    return t.replace(_SAUCE_ONLY.replace(":root", "html"), "html").replace(_SAUCE_ONLY, ":root")
JS_FILES = sorted(STATIC.glob("*.js"))
NODE = shutil.which("node")

_RUNNER = r"""
const assert = require('assert');
const path = require('path');
const dir = process.argv[2];
const L = require(path.join(dir, 'flow-logic.js'));

/* ---- 가짜 DOM: 화면 조각이 쓰는 만큼만 ---- */
function Text(s) { this.nodeType = 3; this.text = String(s); this.parentNode = null; }
function El(tag) { this.tag = tag; this.children = []; this.attrs = {}; this.parentNode = null; this._text = null; this.listeners = {}; this.dataset = {}; }
El.prototype = {
  nodeType: 1,
  appendChild(c) { if (c.parentNode) c.parentNode.removeChild(c); c.parentNode = this; this.children.push(c); this._text = null; return c; },
  removeChild(c) { const i = this.children.indexOf(c); if (i >= 0) this.children.splice(i, 1); c.parentNode = null; return c; },
  get firstChild() { return this.children[0] || null; },
  replaceChildren() { this.children = []; for (const c of arguments) this.appendChild(c); },
  setAttribute(k, v) { this.attrs[k] = String(v); },
  get className() { return this.attrs['class'] || ''; }, set className(v) { this.attrs['class'] = v; },
  get hidden() { return 'hidden' in this.attrs; }, set hidden(v) { if (v) this.attrs.hidden = ''; else delete this.attrs.hidden; },
  set textContent(v) { this.children = []; this._text = String(v); },
  get textContent() { return this._text !== null ? this._text : this.children.map(t => t.nodeType === 3 ? t.text : t.textContent).join(''); },
  addEventListener(n, f) { (this.listeners[n] = this.listeners[n] || []).push(f); },
  get isConnected() { return true; },
  click() { (this.listeners.click || []).forEach(f => f({ preventDefault() {} })); }
};
global.document = { createElement: t => new El(t), createElementNS: (ns, t) => new El(t), createTextNode: s => new Text(s), body: new El('body'), addEventListener() {}, removeEventListener() {} };
global.window = { BHLogic: L };
function h(tag, props) {
  const el = new El(tag);
  Object.keys(props || {}).forEach(k => {
    const v = props[k];
    if (v == null || v === false) return;
    if (k === 'class') el.attrs['class'] = v;
    else if (k === 'text') el.textContent = v;
    else if (k.slice(0, 2) === 'on' && typeof v === 'function') el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === 'disabled' || k === 'value') el[k] = v;
    else el.attrs[k] = v === true ? '' : String(v);
  });
  const add = c => { if (c == null || c === false) return; if (Array.isArray(c)) return c.forEach(add); el.appendChild(typeof c === 'object' ? c : new Text(c)); };
  for (let i = 2; i < arguments.length; i++) add(arguments[i]);
  return el;
}
function find(el, pred, out) {
  out = out || [];
  if (el.nodeType === 1) { if (pred(el)) out.push(el); el.children.forEach(c => find(c, pred, out)); }
  return out;
}
const tick = () => new Promise(r => setTimeout(r, 0));
function makeKit(routes, sessions) {
  const calls = [];
  const kit = {
    h, clear(el) { el.children = []; el._text = null; return el; }, qs(o) { const p = Object.keys(o).filter(k => o[k]).map(k => k + '=' + encodeURIComponent(o[k])); return p.length ? '?' + p.join('&') : ''; },
    listOf(d, k) { return Array.isArray(d) ? d : (d && Array.isArray(d[k]) ? d[k] : []); },
    api(method, url, body) {
      calls.push([method, url, body]);
      const key = method + ' ' + url.split('?')[0];
      if (!(key in routes)) return Promise.reject({ status: 404, message: 'nf' });
      const r = routes[key];
      return r instanceof Error ? Promise.reject(r) : Promise.resolve(typeof r === 'function' ? r(body, url) : r);
    },
    sessions: new Map((sessions || []).map(s => [s.id, s])), requests: new Map(),
    icon() { return new El('svg'); }, link(href, p) { return h('a', Object.assign({ href }, p)); }, linkButton(href, o) { return window.UI.Button(Object.assign({ href }, o)); }, go() {},
    baseName: p => String(p || '').split(/[\\/]/).filter(Boolean).pop() || '', fmtSize: n => n + 'B', clock: v => String(v), safeHttp: u => /^https?:/.test(u) ? u : null,
    mergeSession() {}, refreshSession() {}, kindOf: () => 'permission', skillLabel: s => s, topline: () => h('div'),
    stateBox: () => h('div'), loadingBox: () => h('div'), loaded: () => true, conn: () => 'ok'
  };
  return { kit, calls };
}
function loadUI(kit) {
  if (!document.createElementNS) document.createElementNS = (ns, tag) => new El(tag);
  delete require.cache[require.resolve(path.join(dir, 'ui.js'))];
  require(path.join(dir, 'ui.js'));  // 버튼·칩·상태 표시 컴포넌트(window.UI)
  delete require.cache[require.resolve(path.join(dir, 'flow-ui.js'))];
  require(path.join(dir, 'flow-ui.js'));
  return window.BHFlowUI.create(kit);
}
const FLOWS = { flows: [{ id: 'srs', name: '요구사항', description: 'SRS', steps: [{ kind: 'skill', skill: 'srs', name: 'SRS 쓰기' }, { kind: 'skill', skill: 'deliver', name: '제출' }, { kind: 'wait', name: '승인' }] }],
  tools: L.DEFAULT_TOOLS.map(t => Object.assign({}, t, { exposure: { visible: true, state: 'yes', reason: '' } })) };
const steps = (...states) => states.map((state, i) => ({ id: 's' + i, name: '단계' + i, kind: 'skill', skill: 'x' + i, state }));

const cases = {
  bar_states() {
    const s = { flowId: 'f', stepIndex: 2, flowSteps: steps('done', 'skipped', 'active', 'pending') };
    assert.deepStrictEqual(L.barSteps(s).map(x => x.state), ['done', 'skipped', 'now', 'wait']);
    assert.deepStrictEqual(L.barSteps(s).map(x => x.label), ['끝', '건너뜀', '지금', '대기']);
    // 지금 단계가 아직 pending 이어도 stepIndex 가 가리키면 지금으로 강조한다
    assert.strictEqual(L.barSteps({ stepIndex: 1, flowSteps: steps('done', 'pending', 'pending') })[1].state, 'now');
    assert.strictEqual(L.barSteps({ stepIndex: 1, flowSteps: steps('done', 'pending', 'pending') }).filter(x => x.state === 'now').length, 1);
    // 플로우가 끝나면 건너뜀만 빼고 모두 끝
    const fin = L.barSteps({ flowFinished: true, stepIndex: 3, flowSteps: steps('done', 'skipped', 'done') });
    assert.deepStrictEqual(fin.map(x => x.state), ['done', 'skipped', 'done']);
    assert.deepStrictEqual(L.barSteps({}), []);
  },
  plain_steps() {
    // 플로우 없는 세션도 기본 세 칸(서버 plainSteps)을 그린다. 플로우가 있으면 그 단계가 먼저다
    const plain = [{ id: 'write', name: '쓰기', short: '쓰기', state: 'done' }, { id: 'deliver', name: '푸시하고 PR 만들기', short: '푸시하기', state: 'done' }, { id: 'merge', name: '승인받고 머지 기다리기', short: '승인·머지', state: 'unknown' }];
    const got = L.stepsOf({ plainSteps: plain });
    assert.deepStrictEqual(got.map(x => x.state), ['done', 'done', 'unknown']);
    assert.deepStrictEqual(got.map(x => L.stepShort(x)), ['쓰기', '푸시하기', '승인·머지']);
    assert.strictEqual(got[2].label, '확인 못 함');
    assert.deepStrictEqual(L.stepsOf({ flowId: 'f', stepIndex: 0, flowSteps: steps('active'), plainSteps: plain }).map(x => x.state), ['now']);
    assert.deepStrictEqual(L.stepsOf({}), []);
  },
  next_action_one_button() {
    const base = { flowId: 'f', canSend: true, status: 'idle' };
    const at = (i, steps_) => Object.assign({}, base, { stepIndex: i, flowSteps: steps_ });
    const skill = L.nextAction(at(0, [{ id: 'a', name: 'A', kind: 'skill', skill: 'srs', state: 'pending' }]));
    assert.strictEqual(skill.type, 'skill'); assert.strictEqual(skill.skill, 'srs'); assert.strictEqual(skill.label, '/harness:srs 실행하기'); assert.strictEqual(skill.disabled, false);
    const work = L.nextAction(at(0, [{ id: 'a', name: 'A', kind: 'work', state: 'active' }]));
    assert.strictEqual(work.type, 'done'); assert.strictEqual(work.label, '끝남으로 표시하기'); assert.ok(!('skill' in work));
    const human = L.nextAction(at(0, [{ id: 'a', name: 'A', kind: 'human', state: 'active', hint: '넣기' }]));
    assert.strictEqual(human.type, 'human'); assert.strictEqual(human.refreshLabel, '다시 확인하기'); assert.strictEqual(human.hint, '넣기');
    const wait = L.nextAction(at(0, [{ id: 'a', name: 'A', kind: 'wait', state: 'active', helperSkill: 'prs' }]));
    assert.strictEqual(wait.type, 'wait'); assert.strictEqual(wait.label, '다시 확인하기'); assert.strictEqual(wait.helper, 'prs');
    // Claude Code 가 일하는 중이에요이거나 보낼 수 없으면 스킬 버튼은 막는다
    const busy = L.nextAction(Object.assign(at(0, [{ id: 'a', name: 'A', kind: 'skill', skill: 'srs', state: 'active' }]), { status: 'running' }));
    assert.strictEqual(busy.disabled, true);
    const noSend = L.nextAction(Object.assign(at(0, [{ id: 'a', name: 'A', kind: 'skill', skill: 'srs', state: 'pending' }]), { canSend: false, cannotSendReason: '끝난 세션' }));
    assert.strictEqual(noSend.disabled, true); assert.strictEqual(noSend.disabledReason, '끝난 세션');
    assert.strictEqual(L.nextAction({}).type, 'pick');
    assert.strictEqual(L.nextAction({ flowId: 'f', flowFinished: true, flowSteps: [] }).type, 'finished');
    assert.strictEqual(L.nextAction({ flowId: 'f', stepIndex: 5, flowSteps: [] }).type, 'none');
  },
  skip_needs_reason() {
    assert.ok(L.skipReasonError('   ')); assert.ok(L.skipReasonError('')); assert.strictEqual(L.skipReasonError(' 이유 '), '');
  },
  tools_always_and_conditions() {
    const ids = (flows, appr, ctx) => L.visibleTools(flows, appr, ctx).map(t => t.id);
    // 서버 데이터가 없어도 기본 도구가 보인다(승인자가 아니면 approvals 는 없고, 콘솔 세션이 아니면 reload 도 없다)
    assert.deepStrictEqual(ids(null, null, { hasSession: true, managed: false }), ['version', 'sync', 'update', 'handoff', 'wrapup', 'prs']);
    assert.deepStrictEqual(ids(FLOWS, { state: 'no' }, { hasSession: true, managed: true }), ['version', 'sync', 'update', 'handoff', 'wrapup', 'prs', 'reload']);
    assert.ok(ids(FLOWS, { state: 'yes' }, { hasSession: true, managed: true }).includes('approvals'));
    assert.ok(!ids(FLOWS, { state: 'unknown' }, { hasSession: true, managed: true }).includes('approvals'));
    // 새 작업 화면(세션 없음)에는 reload 가 없다
    assert.ok(!ids(FLOWS, { state: 'yes' }, { hasSession: false }).includes('reload'));
    // 서버가 숨기라고 한 도구는 숨긴다
    const hidden = { tools: [{ id: 'version', skill: 'version', exposure: { visible: false } }, { id: 'sync', skill: 'sync' }] };
    assert.deepStrictEqual(ids(hidden, null, { hasSession: true }), ['sync']);
    // workflow.json 이 단추를 내지 않는다고 한 도구(콘솔을 여는 open)도 숨긴다
    assert.deepStrictEqual(ids({ tools: [{ id: 'open', skill: 'open', hidden: true }, { id: 'sync', skill: 'sync' }] }, null, { hasSession: true }), ['sync']);
  },
  no_flow_id_and_job_warning() {
    assert.strictEqual(L.NO_FLOW_ID, 'none');  // 서버 analysis.NO_FLOW 와 같은 값
    const o = L.jobOutcome({ status: 'confirm', prompt: 'p', warning: '23건 중 20건만' });
    assert.ok(o.confirm && o.warning === '23건 중 20건만' && L.jobOutcome({ status: 'confirm', prompt: 'p' }).warning === '');
  },
  project_notice_says_not_ready_or_unknown_and_stays_quiet_when_ready() {
    const cond = (state, reason) => ({ conditions: { 'project-ready': { state, reason } } });
    assert.strictEqual(L.projectNotice(null), null);
    assert.strictEqual(L.projectNotice({}), null);  // 조건 자체를 못 받았으면 말할 근거가 없다
    assert.strictEqual(L.projectNotice(cond('yes', '')), null);
    const no = L.projectNotice(cond('no', 'templates 가 없습니다.'));
    assert.strictEqual(no.state, 'no'); assert.ok(no.text.includes('프로젝트 준비 안 됨') && no.text.includes('templates 가 없습니다.'));
    const unk = L.projectNotice(cond('unknown', 'git 을 실행하지 못했습니다.'));
    assert.strictEqual(unk.state, 'unknown'); assert.ok(unk.text.includes('확인하지 못했어') && !unk.text.includes('준비 안 됨'));
  },
  forms_notice_only_when_ready_and_server_says_missing() {
    const d = (state, forms) => ({ conditions: { 'project-ready': { state } }, formsMissing: forms });
    const n = L.formsNotice(d('yes', 'yes'));
    assert.ok(n.text.includes('고객 양식이 아직 없어요') && n.text.includes('templates/') && n.text.includes('md 로만 쓰는 프로젝트면 신경 쓰지 않아도 돼요'));
    assert.strictEqual(n.short, '고객 양식 아직 없음');
    assert.strictEqual(L.formsNotice(d('yes', 'no')), null);       // 양식이 있다
    assert.strictEqual(L.formsNotice(d('yes', 'unknown')), null);  // 못 읽었으면 말하지 않는다
    assert.strictEqual(L.formsNotice(d('yes', undefined)), null);
    assert.strictEqual(L.formsNotice(d('no', 'yes')), null);       // 준비 안 됨 안내가 따로 있다
    assert.strictEqual(L.formsNotice(null), null);
    assert.strictEqual(L.projectNotice(d('yes', 'yes')), null);    // 준비됨 판정은 그대로
  },
  pr_team_line_mentions_agent_merge_only_in_small_fix_flow() {
    const pr = { number: 6, state: 'OPEN', checks: 'pass' };
    const team = (flow) => L.prLines(pr, flow).find(l => l.id === 'team').text;
    assert.ok(team('fix').includes('승인은 GitHub 에서 해') && team('fix').includes('문서만 바꾼 PR 은 검사가 통과하면 Claude Code 가 바로 머지하기도 해요.'));
    assert.ok(!team('srs').includes('바로 머지하기도'));  // SRS·Spec·개발 PR 은 늘 사람이 병합한다
    assert.ok(!team(undefined).includes('바로 머지하기도'));
    assert.strictEqual(L.prLines({ number: 6, state: 'MERGED', checks: 'pass' }, 'fix').find(l => l.id === 'team').text, '머지됨');
  },
  reload_strip_and_result() {
    const live = [{ id: 'a', status: 'idle' }, { id: 'b', status: 'ended' }, { id: 'c', status: 'running' }];
    assert.strictEqual(L.reloadStrip(false, live), null);
    assert.strictEqual(L.reloadStrip(true, [{ id: 'b', status: 'ended' }]), null);
    assert.deepStrictEqual(L.reloadStrip(true, live), { count: 2, text: '돌고 있는 세션 2개 다시 적용 필요' });
    assert.strictEqual(L.reloadResult({ ok: true, harnessVersion: '0.10.140', plugins: [], errorCount: 0 }), 'harness 0.10.140 로 다시 적용했어요.');
    assert.strictEqual(L.reloadResult({ ok: true, plugins: [{ name: 'harness', version: '0.10.9' }], errorCount: 2 }), 'harness 0.10.9 로 다시 적용했어요. (오류 2개)');
    assert.ok(L.reloadResult({ queued: true }).includes('끝나면'));
  },
  summary_counts() {
    const list = [{ id: 1, group: 'todo', pendingRequestIds: ['q'] }, { id: 2, group: 'running' }, { id: 3, status: 'running' }, { id: 4 }, { id: 5, pendingRequestIds: ['r'] }];
    assert.strictEqual(L.summaryText(L.counts(list)), '세션 5개 · 일하는 중 2 · 답 기다림 2 · 쉬는 중 1');
    assert.strictEqual(L.summaryText(L.counts([])), '세션 0개 · 일하는 중 0 · 답 기다림 0 · 쉬는 중 0');
  },
  my_turn_is_only_real_requests() {
    // #1027 D5·D-3: main 에서 쉬는 세션(start)·남의 승인 대기(prs) 짐작, 글로 물은 추정(askedInText), 답할 요청 없는 서버 todo 는 답을 기다리는 일가 아니다.
    // 올릴 변경이 있는 작업 브랜치(deliver)는 답을 기다리는 일다(시안 G-11)
    assert.strictEqual(L.groupOf({ id: 1, status: 'idle', turnSkill: 'deliver' }), 'todo');
    assert.strictEqual(L.groupOf({ id: 11, status: 'idle', turnSkill: 'start' }), 'idle');
    assert.strictEqual(L.groupOf({ id: 12, status: 'idle', turnSkill: 'prs' }), 'idle');
    assert.strictEqual(L.groupOf({ id: 13, status: 'running', turnSkill: 'deliver' }), 'running');
    assert.strictEqual(L.groupOf({ id: 2, status: 'idle', askedInText: true }), 'idle');
    assert.strictEqual(L.groupOf({ id: 3, status: 'idle', group: 'todo' }), 'idle');
    assert.strictEqual(L.groupOf({ id: 4, status: 'starting' }), 'running');
    assert.strictEqual(L.groupOf({ id: 5, status: 'waiting', group: 'todo', pendingRequestIds: ['r1'] }), 'todo');
    // 화면이 이미 처리됐다고 아는 요청(openIds 가 비움)이면 서버가 todo 라 해도 답을 기다리는 일가 아니다
    assert.strictEqual(L.groupOf({ id: 6, status: 'waiting', group: 'todo', pendingRequestIds: ['r1'] }, () => []), 'idle');
    assert.strictEqual(L.groupOf({ id: 7, status: 'running', group: 'todo', pendingRequestIds: ['r1'] }, () => []), 'running');
    const pr = { number: 9, state: 'OPEN', checks: 'fail' };
    const list = [
      { id: 'a', status: 'waiting', group: 'todo', pendingRequestIds: ['r1', 'r2'] },
      { id: 'b', status: 'idle', turnSkill: 'start', askedInText: true },
      { id: 'c', status: 'idle', flowPr: pr },
      { id: 'd', status: 'ended', pendingRequestIds: ['r3'] },
      { id: 'e', status: 'idle', flowPr: pr, lastBlock: { kind: 'blocked', open: true } }
    ];
    // 띠·알림·레일·홈 타일은 이 한 목록의 길이를 쓴다: 요청 둘 + 고칠 PR 하나. 추정·끝난 세션·막힘은 뺀다
    assert.deepStrictEqual(L.turnItems(list).map(t => t.s.id + ':' + t.kind + ':' + t.rid), ['a:request:r1', 'a:request:r2', 'c:fix:']);
    assert.deepStrictEqual(L.turnItems([{ id: 'x', status: 'idle', turnSkill: 'deliver' }]).map(t => t.kind), ['turn']);
    assert.deepStrictEqual(L.turnItems([{ id: 'y', status: 'idle', turnSkill: 'deliver', flowPr: pr }]).map(t => t.kind), ['fix']);  // 고칠 PR 이 먼저
    assert.strictEqual(L.NO_TURN_TEXT, '지금 답을 기다리는 일이 없어요');
  },
  session_order_is_stable_within_a_group() {
    // #1027 D-6: 묶음은 지키고 같은 묶음 안에서는 시작 시각(없으면 id)으로 고정 — updatedAt 이 움직여도 순서는 그대로
    const mk = (id, startedAt, updatedAt, extra) => Object.assign({ id, status: 'idle', startedAt, updatedAt }, extra || {});
    const list = [mk('old', 100, 900), mk('new', 300, 100), mk('mid', 200, 500), mk('run', 50, 1, { status: 'running' }),
      mk('done', 400, 1, { status: 'ended' }), mk('ask', 10, 1, { status: 'waiting', pendingRequestIds: ['r'] })];
    const order = (l) => l.slice().sort((a, b) => L.sessionOrder(a, b)).map(s => s.id).join(',');
    assert.strictEqual(order(list), 'ask,run,new,mid,old,done');
    list.forEach(s => { s.updatedAt = 1000 - s.updatedAt; });  // 상태가 바뀌어 updatedAt 이 뒤집혀도
    assert.strictEqual(order(list), 'ask,run,new,mid,old,done');
    // 시작 시각이 없으면 id
    assert.strictEqual(['b', 'a'].map(id => ({ id, status: 'idle' })).sort((x, y) => L.sessionOrder(x, y)).map(s => s.id).join(','), 'a,b');
  },
  check_state_knows_skipped() {
    // #1027 B-3: 건너뛴 점검을 "아직" 으로 읽지 않는다
    const got = L.startChecks({ startChecks: [{ id: 'sync', state: 'skipped' }, { id: 'version', state: 'pending' }] });
    assert.deepStrictEqual(got.map(c => c.state + ':' + c.label), ['skipped:건너뜀', 'todo:아직']);
  },
  pr_cell_prefers_session_pr_links() {
    // #1027 D-1: flowPr 가 없어도 이 세션이 gh pr create 로 만든 PR(prCreated)이 있으면 "PR 아직" 이 아니라 번호를 보인다.
    // 플로우 세션은 prLinks(출력에 스친 남의 PR 주소)를 쓰지 않는다 — 실사용 시험에서 다른 브랜치의 #32 가 보였다
    const steps = [{ id: 's', name: 's', state: 'active' }];
    const cell = (extra) => L.sessionStrip(Object.assign({ flowId: 'f', flowSteps: steps }, extra)).slice(-1)[0];
    assert.strictEqual(cell({ prCreated: 'https://github.com/o/r/pull/77' }).value, 'PR #77');
    assert.strictEqual(cell({ prCreated: 'https://github.com/o/r/pull/78', flowUnknown: ['gh'] }).value, 'PR #78');
    assert.strictEqual(cell({ prLinks: ['https://github.com/o/r/pull/32'] }).value, 'PR 아직');
    assert.strictEqual(cell({}).value, 'PR 아직');
    assert.strictEqual(cell({ flowPr: { number: 5, state: 'OPEN' }, prCreated: 'https://github.com/o/r/pull/77' }).value, 'PR #5 승인 기다림');
    // 열린 PR 의 자동 검사가 실패했으면 초록 「검토 중」 이 아니라 빨강 「검사 실패」(홈 고쳐야 할 내 PR · 목록 칩과 같은 판정). 진행 중 · 통과는 그대로
    assert.deepStrictEqual(cell({ flowPr: { number: 9, state: 'OPEN', checks: 'fail' } }), { id: 'pr', label: 'PR', tone: 'r', value: 'PR #9 검사 실패' });
    assert.strictEqual(cell({ flowPr: { number: 9, state: 'OPEN', checks: 'pending' } }).value, 'PR #9 승인 기다림');
    assert.strictEqual(cell({ flowPr: { number: 9, state: 'MERGED', checks: 'fail' } }).value, 'PR #9 머지됨');
  },
  pr_badge_says_waiting_for_approval() {
    // #1027 항목 12: 승인 대기 검사의 실패는 서버가 checks 에서 빼고 awaitApproval 로 알린다 — 고치기가 아니라 승인 기다림
    const pr = { number: 3, state: 'OPEN', checks: 'pass', awaitApproval: true };
    assert.strictEqual(L.prBadge(pr).text, '승인 기다림');
    assert.strictEqual(L.prBadge({ number: 3, state: 'OPEN', checks: 'fail', awaitApproval: true }).text, '검사 실패');
    assert.strictEqual(L.prNeedsFix({ flowPr: pr }), false);
    assert.strictEqual(L.groupOf({ id: 1, status: 'idle', flowPr: pr }), 'idle');
    // 실사용 시험: 합쳐진 PR 이 표에서 "검사 진행 중" 으로 보였다 — 병합·닫힘이 검사 상태보다 먼저다
    assert.strictEqual(L.prBadge({ number: 34, state: 'MERGED', checks: 'pending' }).text, '머지됨');
    assert.strictEqual(L.prBadge({ number: 35, state: 'CLOSED', checks: 'fail' }).text, '닫힘');
  },
  fix_pr_counts_as_todo() {
    // 시안 G-24: 검사 실패한 내 PR 세션은 답을 기다리는 일. 일하는 중이에요·끝난 세션·막힘은 아니다
    const pr = { number: 812, state: 'OPEN', checks: 'fail' };
    const fix = { id: 1, group: 'idle', status: 'idle', flowPr: pr };
    assert.strictEqual(L.groupOf(fix), 'todo');
    assert.strictEqual(L.groupOf({ id: 2, group: 'running', status: 'running', flowPr: pr }), 'running');
    assert.strictEqual(L.groupOf({ id: 3, group: 'idle', status: 'ended', flowPr: pr }), 'idle');
    assert.strictEqual(L.groupOf({ id: 4, group: 'idle', status: 'idle', flowPr: { number: 3, state: 'OPEN', checks: 'pending' } }), 'idle');
    const blocked = { id: 5, group: 'idle', status: 'idle', flowPr: pr, lastBlock: { kind: 'blocked', open: true } };
    const c = L.counts([fix, blocked]);
    assert.strictEqual(c.todo, 1); assert.strictEqual(c.blocked, 1);
  },
  same_folder() {
    const a = { id: 'a', cwd: 'C:\\Work\\Proj\\', status: 'idle' };
    const list = [a, { id: 'b', cwd: 'c:/work/proj', status: 'running' }, { id: 'c', cwd: 'c:/work/proj', status: 'ended' }, { id: 'd', cwd: 'c:/other', status: 'idle' }];
    assert.deepStrictEqual(L.otherSessions(a.cwd, list, 'a').map(s => s.id), ['b']);
    assert.strictEqual(L.sameFolderBusy(a, list), true);
    assert.strictEqual(L.sameFolderBusy({ id: 'd', cwd: 'c:/other', status: 'idle' }, list), false);
    assert.strictEqual(L.sameFolderBusy({ id: 'z', cwd: 'c:/x', sameFolder: ['q'] }, list), true);
    assert.deepStrictEqual(L.otherSessions('', list, null), []);
    // 다음 세션으로 넘어간 세션은 경고에서 빠진다(양쪽 모두)
    const moved = { id: 'm', cwd: 'c:/work/proj', status: 'idle', handedOffTo: 'a' };
    assert.deepStrictEqual(L.otherSessions(a.cwd, list.concat([moved]), 'a').map(s => s.id), ['b']);
    assert.strictEqual(L.sameFolderBusy(a, [a, moved]), false);
    assert.strictEqual(L.sameFolderBusy(moved, list), false);
  },
  start_checks() {
    assert.deepStrictEqual(L.startChecks({}), []);
    const got = L.startChecks({ startChecks: [{ id: 'reload', state: 'todo' }, { id: 'sync', state: 'ok' }, { id: 'update', state: 'running' }, { id: 'version', state: 'fail' }] });
    // 시안 G-13: 새 세션이 스스로 하는 점검은 최신 내용 받기·하네스 버전 두 줄뿐(갱신·다시 불러오기는 도구 줄)
    assert.deepStrictEqual(got.map(c => c.id), ['sync', 'version']);
    assert.deepStrictEqual(got.map(c => c.state), ['done', 'fail']);
    assert.deepStrictEqual(got.map(c => c.name), ['최신 내용 받기', '하네스 버전']);
    assert.strictEqual(L.autoChecksOpen({ startChecks: [{ id: 'sync', state: 'done' }, { id: 'version', state: 'pending' }] }), true);
    assert.strictEqual(L.autoChecksOpen({ startChecks: [{ id: 'sync', state: 'done' }, { id: 'version', state: 'skipped' }, { id: 'update', state: 'pending' }] }), false);
    assert.strictEqual(L.autoChecksOpen({}), false);
  },
  start_checks_unknown_and_fail_with_reason() {
    // 훅·판 확인 결과: 확인 못 함(unknown)·다시 필요(fail)와 사유(#1059). 점검이 끝나지 않은 것(pending)과는 다르다
    const got = L.startChecks({ startChecks: [{ id: 'sync', state: 'unknown', reason: '원격이 없어' }, { id: 'version', state: 'fail', reason: '더 새 버전이 있어요(0.10.9)' }] });
    assert.deepStrictEqual(got.map(c => [c.state, c.label, c.reason]), [['unknown', '확인 못 함', '원격이 없어'], ['fail', '다시 필요', '더 새 버전이 있어요(0.10.9)']]);
    assert.strictEqual(L.startChecks({ startChecks: [{ id: 'sync', state: 'pending' }] })[0].label, '아직');
    assert.strictEqual(L.startChecks({ startChecks: [{ id: 'sync', state: 'done' }] })[0].reason, '');
  },
  next_flow_and_job() {
    const s = { nextFlow: { options: [{ flow: 'spec', label: '개발 Spec 만들기', value: '개발', count: 3 }, { flow: null, label: '권한(준비 중)', disabled: true }, { flow: null, label: '끝' }], hint: 'h', unknown: '' } };
    const o = L.nextOptions(s).options;
    assert.deepStrictEqual(o.map(x => x.clickable), [true, false, false]);
    assert.strictEqual(o[0].label, '개발 Spec 만들기 · 개발 (3건)'); assert.strictEqual(o[1].disabled, true);
    assert.deepStrictEqual(L.jobOutcome({ state: 'running' }), { done: false });
    assert.deepStrictEqual(L.jobOutcome({ state: 'done', sessionId: 'n1' }), { done: true, ok: true, sessionId: 'n1' });
    assert.strictEqual(L.jobOutcome({ state: 'error', error: '실패' }).ok, false);
    assert.strictEqual(L.jobOutcome({ state: 'done' }).ok, false);
  },
  docs_and_preview() {
    const files = [{ path: 'a.md', mtime: 1 }, { path: 'b.xlsx', mtime: 5 }, { path: 'c.pptx', mtime: 3 }, { nope: 1 }];
    assert.deepStrictEqual(L.docList(files).map(f => f.path), ['b.xlsx', 'c.pptx', 'a.md']);
    assert.deepStrictEqual(['a.md', 'b.xlsx', 'c.pptx', 'd.png', 'e.pdf', 'f.docx'].map(L.previewKind), ['md', 'table', 'slides', 'image', 'pdf', 'doc']);
    assert.strictEqual(L.normPreview({ kind: 'md', text: '# 가' }).text, '# 가');
    assert.strictEqual(L.normPreview({ table: { sheets: [{ name: 'S', rows: [[1]] }] } }).sheets[0].name, 'S');
    assert.strictEqual(L.normPreview({ slides: { slides: [{ index: 1, texts: ['t'] }] } }).slides.length, 1);
    assert.strictEqual(L.normPreview({ image: { url: '/x.png' } }).url, '/x.png');
    assert.strictEqual(L.normPreview({ kind: 'none' }).kind, 'none'); assert.strictEqual(L.normPreview(null).kind, 'none');
    assert.deepStrictEqual(L.versionPaths({ versions: ['v0.1.xlsx', { path: 'v0.2.xlsx' }, {}] }).map(v => v.path), ['v0.1.xlsx', 'v0.2.xlsx']);
    // 서버 versions 는 대표(최신) 파일도 담는다 -> 이전 버전 목록에서는 빠진다
    assert.deepStrictEqual(L.versionPaths({ path: 'a_v0.2.md', versions: [{ path: 'a_v0.2.md' }, { path: 'a_v0.1.md' }] }).map(v => v.path), ['a_v0.1.md']);
    assert.deepStrictEqual(L.versionPaths({ path: 'a_v0.1.md', versions: [{ path: 'a_v0.1.md' }] }), []);
  },
  approvals_merge() {
    assert.deepStrictEqual(L.mergeApprovals([{ state: 'no' }, null]), { state: 'no', reason: '', items: [] });
    const m = L.mergeApprovals([{ state: 'yes', items: [{ number: 1, url: 'u1' }] }, { state: 'yes', items: [{ number: 1, url: 'u1' }, { number: 2, url: 'u2' }] }, { state: 'unknown', reason: 'x' }]);
    assert.strictEqual(m.state, 'yes'); assert.strictEqual(m.items.length, 2);
    assert.deepStrictEqual(L.mergeApprovals([{ state: 'unknown', reason: 'gh 실패' }]), { state: 'unknown', reason: 'gh 실패', items: [] });
    assert.strictEqual(L.prBadge({ number: 7, url: 'u', checks: 'fail' }).text, '검사 실패');
    assert.strictEqual(L.prBadge(null), null);
  },
  async dom_tools_row() {
    const run = async (approvals, managed) => {
      const { kit } = makeKit({ 'GET /api/flows': FLOWS, 'GET /api/approvals': approvals });
      const ui = loadUI(kit);
      const row = ui.toolsRow(() => ({ session: { id: 's1', managed, cwd: '/w' }, cwd: '/w' }));
      row.update(); await tick(); await tick();
      return find(row.el, e => e.attrs['data-tool']).map(e => e.attrs['data-tool']);
    };
    assert.deepStrictEqual(await run({ state: 'no' }, false), ['version', 'sync', 'update', 'handoff', 'wrapup', 'prs']);
    assert.deepStrictEqual(await run({ state: 'yes', items: [] }, true), ['version', 'sync', 'update', 'handoff', 'wrapup', 'prs', 'reload', 'approvals']);
    // 서버 응답이 전부 404 여도 도구 줄은 남는다
    const { kit } = makeKit({});
    const ui = loadUI(kit);
    const row = ui.toolsRow(() => ({ session: { id: 's1', managed: false, cwd: '/w' }, cwd: '/w' }));
    row.update(); await tick(); await tick();
    assert.strictEqual(find(row.el, e => e.attrs['data-tool']).length, 6);
  },
  async dom_tool_run_and_update_strip() {
    const { kit, calls } = makeKit({ 'GET /api/flows': FLOWS, 'GET /api/approvals': { state: 'no' }, 'POST /api/sessions/s1/skills/update/run': {}, 'POST /api/reload-all': { ok: true } },
      [{ id: 's1', status: 'idle', managed: true }, { id: 's2', status: 'running' }]);
    const ui = loadUI(kit);
    const row = ui.toolsRow(() => ({ session: kit.sessions.get('s1'), cwd: '/w' }));
    row.update(); await tick(); await tick();
    const strip = () => find(row.el, e => (e.attrs['class'] || '') === 'reload-strip')[0];
    assert.ok(strip().hidden);
    find(row.el, e => e.attrs['data-tool'] === 'update')[0].click(); await tick(); await tick();
    assert.ok(!strip().hidden); assert.ok(strip().textContent.includes('돌고 있는 세션 2개'));
    find(strip(), e => e.tag === 'button')[0].click(); await tick(); await tick();
    assert.ok(calls.some(c => c[1] === '/api/reload-all'));
    assert.ok(strip().hidden);
    // reload 를 서버가 아직 안 만들었으면 조용히 숨기지 않고 알려 준다
    find(row.el, e => e.attrs['data-tool'] === 'reload')[0].click(); await tick(); await tick();
    assert.ok(find(row.el, e => (e.attrs['class'] || '').includes('tools-note'))[0].textContent.includes('아직 준비 안 됨'));
  },
  async dom_flow_panel_buttons() {
    const { kit } = makeKit({});
    const ui = loadUI(kit);
    const panel = ui.flowPanel();
    const sess = (kind, extra) => Object.assign({ id: 's1', cwd: '/w', flowId: 'srs', flowName: '요구사항', stepIndex: 0, status: 'idle', canSend: true,
      flowSteps: [{ id: 'a', name: '지금', kind, skill: kind === 'skill' ? 'srs' : undefined, state: 'active' }, { id: 'b', name: '다음', kind: 'skill', skill: 'deliver', state: 'pending' }] }, extra);
    const buttons = () => find(panel.el, e => e.tag === 'button').map(e => e.textContent);
    panel.update(sess('skill')); assert.deepStrictEqual(buttons(), ['이 단계 건너뛰기', '/harness:srs 다시 실행하기']);
    panel.update(sess('work')); assert.deepStrictEqual(buttons(), ['이 단계 건너뛰기', '끝남으로 표시하기']);
    panel.update(sess('wait')); assert.deepStrictEqual(buttons(), ['이 단계 건너뛰기', '다시 확인하기']);
    panel.update(sess('human')); assert.deepStrictEqual(buttons(), ['이 단계 건너뛰기', '다시 확인하기', '끝남으로 표시하기']);
    // 순서 막대: 지금 단계 하나만 강조
    assert.strictEqual(find(panel.el, e => e.tag === 'li' && e.attrs['aria-current'] === 'step').length, 1);
    assert.strictEqual(find(panel.el, e => e.tag === 'li' && (e.attrs['class'] || '').includes('step')).length, 2);
    // 끝난 플로우: 다음 플로우 버튼, 준비 중은 비활성
    panel.update(sess('skill', { flowFinished: true, nextFlow: { options: [{ flow: 'spec', label: '개발 Spec 만들기' }, { flow: null, disabled: true, label: '권한 양식' }] } }));
    const fin = find(panel.el, e => e.tag === 'button');
    assert.deepStrictEqual(fin.map(b => b.textContent), ['권한 양식준비 중', '여기서 계속하기', '넘길 내용 고치기', '새 세션에서 개발 Spec 시작하기']);
    assert.ok(!fin[3].disabled && fin[0].disabled === true);
    assert.ok(panel.el.textContent.includes('개발 Spec 만들기 · 새 세션에서 시작하길 권해요') && panel.el.textContent.includes('새 세션에 넘길 것'));
    find(panel.el, e => e.attrs['data-next-stay'])[0].click();  // [여기서 계속] 은 이 세션에서 이어 가기(되돌리는 단추가 남는다)
    assert.ok(panel.el.textContent.includes('이 세션에서 계속 이어 가는 중이에요') && find(panel.el, e => e.attrs['data-next-again']).length === 1);
    // 시안 G-09: 올릴 차례는 질문 한 줄 + 단추 둘, 건너뛰기는 같은 줄의 글자 단추. [아직] 은 카드를 접는다
    panel.update(Object.assign(sess('skill'), { flowSteps: [{ id: 'd', name: '푸시하고 PR 만들기', kind: 'skill', skill: 'deliver', state: 'pending' }] }));
    assert.deepStrictEqual(buttons(), ['이 단계 건너뛰기', '푸시 미루기', '푸시하고 PR 만들기']);
    assert.ok(panel.el.textContent.includes('GitHub에 푸시하고 PR 을 만들까요?') && panel.el.textContent.includes('답 기다림'));
    find(panel.el, e => e.attrs['data-ask-later'])[0].click();
    assert.deepStrictEqual(buttons(), ['이 단계 건너뛰기', '푸시하고 PR 만들기']);
    // 질문이 떠 있으면 같은 일의 할 일 카드를 두지 않고, 승인을 기다리는 동안에도 두지 않는다(시안 G-10·13)
    panel.update(sess('skill', { pendingRequestIds: ['q1'] })); assert.deepStrictEqual(buttons(), []);
    panel.update(sess('wait', { phase: 'approval' })); assert.deepStrictEqual(buttons(), []);
    // 판정 불능 사유를 숨기지 않는다
    panel.update(sess('wait', { flowUnknown: ['gh 를 못 읽음'] }));
    assert.ok(panel.el.textContent.includes('확인 못 함 · gh 를 못 읽음'));
    panel.destroy();
  },
  async dom_flow_picker_hides_by_exposure() {
    const flows = { flows: [{ id: 'srs', name: '요구사항', steps: [], exposure: { visible: true } }, { id: 'atc', name: 'ATC', steps: [], exposure: { visible: false } }] };
    const { kit } = makeKit({ 'GET /api/flows': flows });
    const ui = loadUI(kit);
    const panel = ui.flowPanel();
    panel.update({ id: 's1', cwd: '/w', status: 'idle' }); await tick(); await tick();
    assert.deepStrictEqual(find(panel.el, e => e.attrs['data-flow']).map(e => e.attrs['data-flow']), ['srs']);
    assert.ok(panel.el.textContent.includes('어떤 일이에요?'));
    panel.destroy();
    // 플로우 데이터를 못 쓰면(503) 준비 안 됨으로 알린다
    const err = Object.assign(new Error('x'), { status: 503 });
    const { kit: kit2 } = makeKit({ 'GET /api/flows': err });
    const p2 = loadUI(kit2).flowPanel();
    p2.update({ id: 's1', cwd: '/w2', status: 'idle' }); await tick(); await tick();
    assert.ok(p2.el.textContent.includes('아직 준비 안 됨'));
    p2.destroy();
  },
  session_strip_only_known_cells() {
    const cls = (c) => (c.value || '');
    const s = { branch: 'feat/636-x', flowId: 'srs', stepIndex: 1, flowSteps: steps('done', 'active', 'pending'), flowPr: { number: 6, state: 'OPEN', checks: 'pass' } };
    const cells = L.sessionStrip(s);
    // 요구사항·개발 번호는 데이터(다음 플로우의 REQ 번호)가 없으면 만들지 않는다
    assert.deepStrictEqual(cells.map(c => c.id), ['step', 'progress', 'issue', 'pr']);  // 기억 칸은 없다(링·배너가 보인다)
    assert.strictEqual(cls(cells[0]), '2 / 3 단계1');
    assert.strictEqual(cls(cells[1]), '33%'); assert.ok(cells[1].title.includes('3단계 중 1단계'));  // 근거를 같이 보인다
    assert.strictEqual(cls(cells[2]), '이슈 #636'); assert.strictEqual(cls(cells[3]), 'PR #6 승인 기다림');
    assert.deepStrictEqual(cells.map(c => c.label), ['단계', 'AI 진행', '작업 기록', 'PR']);
    // 승인을 기다리는 동안: 단계 "승인 기다림", AI 진행은 "끝"
    const ap = L.sessionStrip(Object.assign({}, s, { phase: 'approval', stepIndex: 2, flowSteps: steps('done', 'done', 'active') }));
    assert.deepStrictEqual([ap[0].value, ap[1].value], ['3 / 3 승인 기다림', '끝']);
    assert.deepStrictEqual(L.progressOf(s), { done: 1, total: 3, pct: 33 });
    // 플로우가 없으면 단계 칸만 "정해진 플로우 없음", 진행 %·PR 칸은 만들지 않는다
    assert.deepStrictEqual(L.sessionStrip({ id: 'x' }).map(c => [c.id, c.value]), [['step', '정해진 플로우 없음']]);
    // 끝난 플로우: 다음 플로우 옵션의 REQ 번호에서만 요구사항·개발 번호를 읽는다
    const fin = L.sessionStrip({ flowId: 'srs', flowFinished: true, flowSteps: steps('done', 'done'), flowPr: { number: 6, state: 'MERGED' },
      nextFlow: { options: [{ flow: 'spec', label: 'Spec', ids: ['REQ-001', 'REQ-002', 'REQ-003', 'bad'] }, { ids: ['REQ-001'] }] } });
    const by = Object.fromEntries(fin.map(c => [c.id, c.value]));
    assert.deepStrictEqual(by, { step: '2 / 2 끝', req: 'REQ-001, REQ-002 외 1개 확정', dev: 'DEV-001, DEV-002 외 1개', pr: 'PR #6 머지됨' });  // 플로우가 끝나면 AI 진행 칸은 없다
    // PR 이 아직 없으면 "PR 아직", 읽지 못했으면 "확인 못 함"
    assert.strictEqual(L.sessionStrip({ flowId: 'f', flowSteps: steps('active') }).slice(-1)[0].value, 'PR 아직');
    assert.strictEqual(L.sessionStrip({ flowId: 'f', flowSteps: steps('active'), flowUnknown: ['gh'] }).slice(-1)[0].value, '확인 못 함');
    // 검토 요청 줄: 검사는 합친 한 값, 팀 승인은 PR 상태에서만 읽는다
    assert.deepStrictEqual(L.prLines(null), []);
    const lines = L.prLines({ number: 6, state: 'OPEN', checks: 'none' });
    assert.deepStrictEqual(lines.map(l => [l.id, l.state]), [['doc', 'unk'], ['secret', 'unk'], ['team', 'wait']]);
    assert.deepStrictEqual(lines.map(l => l.name), ['문서 검사', '비밀값 검사', '팀 승인']);
    // 막 연 PR(서버가 checksStarting 을 단다)은 확인 못 함이 아니라 검사 시작을 기다리는 중(2026-12-14 실물, PR #911)
    const starting = L.prLines({ number: 6, state: 'OPEN', checks: 'pending', checksStarting: true });
    assert.deepStrictEqual(starting.map(l => [l.state, l.text]).slice(0, 2), [['wait', '검사 시작을 기다리는 중'], ['wait', '검사 시작을 기다리는 중']]);
    assert.deepStrictEqual(L.prLines({ number: 6, state: 'OPEN', checks: 'pending' }).map(l => l.text).slice(0, 2), ['검사 중', '검사 중']);
    // 합친 값이 통과면 둘 다 통과, 실패인데 어느 쪽인지 모르면 지어내지 않는다, status 이름(doc-guard·gitleaks)이 읽히면 그대로
    assert.deepStrictEqual(L.prLines({ number: 6, state: 'OPEN', checks: 'pass' }).map(l => l.state), ['ok', 'ok', 'wait']);
    assert.deepStrictEqual(L.prLines({ number: 6, state: 'MERGED', checks: 'fail' }).map(l => l.state), ['unk', 'unk', 'ok']);
    const named = L.prLines({ number: 6, state: 'OPEN', checks: 'fail', stepChecks: { 'doc-guard': 'pass', 'gitleaks': 'fail' } });
    assert.deepStrictEqual(named.map(l => [l.state, l.text]), [['ok', '양식에 맞음'], ['fail', '발견됨'], ['wait', named[2].text]]);
    assert.ok(L.prLines({ number: 6, state: 'OPEN', checks: 'pending' }, 'srs')[2].text.startsWith('승인 기다림 · 요구사항 문서라 승인자 확인이 필요해요'));
    // 승인 기다림·끝났어요의 글(시안 G-10·12)
    const done = { phase: 'finished', flowPr: { number: 6, state: 'MERGED' }, nextFlow: { options: [{ flow: 'spec', name: '개발 Spec', label: '개발 Spec 만들기', ids: ['REQ-001'] }] } };
    assert.strictEqual(L.finishedBand(done), 'PR #6이 머지됐어요. 다음은 개발 Spec');
    assert.strictEqual(L.phaseLine(done), 'PR #6이 머지됐어요. 다음 플로우는 개발 Spec이에요');
    assert.strictEqual(L.phaseSide(done), '끝남 · PR #6 머지됨');
    assert.strictEqual(L.phaseSide({ phase: 'approval', flowPr: { number: 7, state: 'OPEN' } }), '승인 기다림 · PR #7');
    assert.strictEqual(L.phaseLine({ phase: 'approval' }), 'GitHub에 올렸어요 · 승인 기다림');
    assert.strictEqual(L.finishedBand({ phase: 'approval' }), ''); assert.strictEqual(L.finishedBand({ phase: 'finished', flowPr: null }), '');
    assert.strictEqual(L.phaseLine({ phase: 'finished', flowPr: { number: 3, state: 'MERGED' }, nextFlow: { options: [{ flow: 'config', name: '설정', label: '설정하기' }] } }), 'PR #3이 머지됐어요. 다음 플로우는 설정이에요');
    assert.strictEqual(L.checksFailed({ flowPr: { checks: 'fail' } }), true); assert.strictEqual(L.checksFailed({ flowPr: { checks: 'pass' } }), false);
  },
  memory_of_pct_tokens_unknown_and_levels() {
    // % 는 서버가 창 크기를 알 때만 온다. 없으면 토큰 수만, 아무것도 없으면 확인 못 함.
    assert.deepStrictEqual(L.memoryOf({}).kind, 'unknown'); assert.strictEqual(L.memoryOf({}).text, '?');
    assert.strictEqual(L.memoryOf({ context: { tokens: null, window: null, pct: null } }).kind, 'unknown');
    const tok = L.memoryOf({ context: { tokens: 241482, window: null, pct: null } });
    assert.deepStrictEqual([tok.kind, tok.text, tok.pct, tok.level], ['tokens', '24만 토큰', null, '']);
    assert.ok(!/%/.test(tok.text));
    const lv = (pct) => L.memoryOf({ context: { tokens: 1000, window: 1000, pct } }).level;
    assert.deepStrictEqual([lv(64), lv(80), lv(81), lv(89), lv(90), lv(92)], ['', '', 'warn', 'warn', 'hot', 'hot']);  // 링 색: 80% 초과 노랑, 90% 이상 빨강
    assert.strictEqual(L.memoryOf({ context: { tokens: 5, window: 10, pct: 92 } }).text, '92%');
    // 숫자 띠에는 기억 칸이 없다(시안 G-09·10·12·13): 기억은 사이드바 링과 배너가 보인다
    assert.ok(!L.sessionStrip({ context: { tokens: 920000, window: 1000000, pct: 92 } }).some(c => c.id === 'memory'));
  },
  async dom_flow_cells_use_easy_words_and_review_adds_next_flow() {
    // 순서 칸은 스킬 명령이 아니라 단계의 plain·easy(데이터)로 쓰고, 확인 화면은 첫 칸 강조 + brief + 다음 플로우 칸을 더한다(G-05·06)
    const steps = [
      { id: 'srs', name: 'SRS 쓰기', short: '쓰기', plain: '요구사항 쓰기', easy: 'AI가 몇 가지 물어봐요', kind: 'skill', skill: 'srs' },
      { id: 'deliver', name: '푸시하고 PR 만들기', short: '푸시하기', plain: 'GitHub에 푸시하기', easy: '푸시하기 전에 물어봐요', brief: '푸시하기 전에 물어봐요', kind: 'skill', skill: 'deliver' },
      { id: 'merge', name: '승인받고 머지 기다리기', short: '승인·머지', kind: 'wait' }];
    const flows = { flows: [{ id: 'srs', name: '요구사항', steps, next: { srsColumn: { branches: { '개발': { flow: 'spec', label: '개발 Spec 만들기' }, '미정': { flow: null, label: 'x' } } } } },
                            { id: 'spec', name: '개발 Spec', steps: [] }], tools: [] };
    const { kit } = makeKit({ 'GET /api/flows': flows });
    const ui = loadUI(kit);
    const pv = ui.flowPreview();
    pv.update({ cwd: '/w', flowId: 'srs' }); await tick(); await tick();
    const cells = (el) => find(el, e => (e.attrs['class'] || '').split(' ').includes('fs')).map(e => e.textContent);
    assert.deepStrictEqual(cells(pv.el), ['1 요구사항 쓰기AI가 몇 가지 물어봐요', '2 GitHub에 푸시하기푸시하기 전에 물어봐요', '3 승인·머지밖에서 일이 끝나길 기다려요']);
    assert.ok(!pv.el.textContent.includes('/harness:'));
    pv.destroy();
    const ch = ui.flowChooser();
    ch.update({ cwd: '/w', found: { id: 'srs', confident: true, reason: '요구사항을 더하는 일' }, selected: 'srs', userPicked: false, kindFlowId: '', kindName: '', ready: null, insist: false, onPick: () => {}, onKeep: () => {} });
    await tick(); await tick();
    assert.deepStrictEqual(cells(ch.el), ['1 요구사항 쓰기이번 세션', '2 GitHub에 푸시하기푸시하기 전에 물어봐요', '3 승인·머지밖에서 일이 끝나길 기다려요', '4 개발 Spec다음 세션']);
    assert.ok(find(ch.el, e => (e.attrs['class'] || '').split(' ').includes('now')).length === 1);
    // 플로우 설명은 AI 말 한 줄(line)로 합쳐지고, 따로 "어떤 일이에요?" 제목이나 "이 일은" 줄은 없다
    assert.ok(ch.line.textContent.includes('이 일은 요구사항 플로우예요.') && ch.line.textContent.includes('요구사항을 더하는 일'));
    assert.ok(!ch.el.textContent.includes('어떤 일이에요?') && !ch.el.textContent.includes('이 일은'));
    // 다른 플로우로 바꾸기는 아래 단추 줄(tail)에, 고르는 칸은 grid 에
    assert.ok(ch.tail.textContent.includes('다른 플로우로 바꾸기'));
    ch.destroy();
  },
  async dom_pr_card_flow_preview_and_compact_panel() {
    const { kit } = makeKit({ 'GET /api/flows': FLOWS });
    const ui = loadUI(kit);
    assert.strictEqual(ui.prCard({}), null);
    const card = ui.prCard({ flowPr: { number: 6, state: 'OPEN', url: 'https://github.com/o/r/pull/6', title: 'docs: SRS', checks: 'pending' } });
    assert.ok(card.textContent.includes('PR #6 · docs: SRS') && card.textContent.includes('GitHub에서 보기'));
    assert.deepStrictEqual(find(card, e => e.attrs['data-line']).map(e => e.attrs['data-line'] + ':' + e.attrs['class'].split(' ')[1]), ['doc:wait', 'secret:wait', 'team:wait']);
    // 이렇게 진행돼: 플로우 id 가 있으면 그 순서 칸, 없으면 안내 글
    const pv = ui.flowPreview();
    pv.update({ cwd: '/w', flowId: 'srs' }); await tick(); await tick();
    const fs = find(pv.el, e => (e.attrs['class'] || '').split(' ').includes('fs'));
    assert.deepStrictEqual(fs.map(e => e.children[0].textContent), ['1 SRS 쓰기', '2 제출', '3 승인']);
    pv.update({ cwd: '/w', flowId: '', note: '순서는 나중에 알려 줘' });
    assert.ok(pv.el.textContent === '순서는 나중에 알려 줘' && !find(pv.el, e => e.attrs['data-flow-cells']).length);
    pv.destroy();
    // 세션 화면용 compact 칸: 플로우 이름·순서 막대는 제목 아래 알약이 맡고, 버튼은 그대로다
    const panel = ui.flowPanel({ compact: true });
    panel.update({ id: 's1', cwd: '/w', flowId: 'srs', flowName: '요구사항', stepIndex: 0, status: 'idle', canSend: true,
      flowSteps: [{ id: 'a', name: '지금', kind: 'skill', skill: 'srs', state: 'active' }, { id: 'b', name: '다음', kind: 'skill', skill: 'deliver', state: 'pending' }] });
    assert.deepStrictEqual(find(panel.el, e => e.tag === 'button').map(e => e.textContent), ['이 단계 건너뛰기', '/harness:srs 다시 실행하기']);
    assert.strictEqual(find(panel.el, e => e.tag === 'ol').length, 0);
    assert.ok(!panel.el.textContent.includes('요구사항') && panel.el.textContent.includes('지금 할 일 · 지금'));
    panel.destroy();
  },
  async dom_home_cards() {
    const sessions = [
      { id: 'a', title: '요구사항 쓰기', cwd: 'C:\Work\proj-a', branch: 'feat/636-req', group: 'todo', pendingRequestIds: ['r1'], flowId: 'srs', flowName: '요구사항', stepIndex: 1,
        flowSteps: steps('done', 'active', 'pending'), flowPr: { number: 4, state: 'open', url: 'https://github.com/o/r/pull/4', checks: 'pass' } },
      { id: 'b', title: '', cwd: '/home/x/proj-b', group: 'running', currentAction: '파일 읽는 중', subagents: [{ state: 'running' }, { state: 'done' }] },
    ];
    const { kit } = makeKit({ 'GET /api/approvals': { state: 'yes', items: [{ number: 9, title: '문서', url: 'https://github.com/o/r/pull/9', author: 'kim' }] } }, sessions);
    kit.requests.set('r1', { id: 'r1', status: 'pending' });
    const ui = loadUI(kit);
    const root = h('div');
    ui.homeView(root); await tick(); await tick();
    const text = root.textContent;
    assert.ok(!text.includes('세션 2개 ·'));  // 시안 G-11: 제목 아래 요약 줄은 없다(타일이 같은 숫자)
    assert.ok(text.includes('proj-a') && text.includes('proj-b'));
    assert.ok(find(root, e => e.tag === 'span' && (e.attrs.title || '').includes('서브에이전트 1개 실행 중')).length === 1 && !text.includes('서브에이전트 1개 실행 중'));  // 상태 칸은 칩 하나, 둘째 줄은 title
    assert.ok(text.includes('PR #4 · 검사 통과') && text.includes('이슈 #636'));
    // 시안 G-11: PR 칸 안에서는 큰 카드 없이 줄 하나("내가 승인할 PR #n …"). 머리와 문장이 붙어 나오지 않는다
    assert.ok(text.includes('내가 승인할 PR #') && !text.includes('내가 승인할 PR 1건') && !text.includes('건지금'));
    // 숫자 타일(시안 G-11): 답을 기다리는 일 / 일하는 중이에요 / 이번 주 산출물, 승인 기다리는 PR 은 데이터를 받은 뒤에만 보인다
    const tiles = find(root, e => (e.attrs['class'] || '').split(' ').includes('tile2'));
    assert.deepStrictEqual(tiles.slice(0, 2).map(t => t.textContent), ['답을 기다리는 일1', 'AI가 일하는 중1']);
    const weekTile = find(root, e => e.attrs['data-week-tile'])[0];
    assert.ok(weekTile && weekTile.textContent.startsWith('이번 주 산출물') && !text.includes('쉬는 중0'));
    const prTile = find(root, e => e.attrs['data-pr-tile'])[0];
    assert.ok(!prTile.hidden && prTile.textContent === '승인 기다리는 PR1');
    // 답을 기다리는 일 노랑 카드는 요청 화면으로 보낸다. 기억 %는 데이터가 없어 지어내지 않는다.
    const call = find(root, e => e.attrs['data-call'] === 'a')[0];
    assert.ok(call && call.textContent.includes('가서 승인하기'));
    assert.strictEqual(find(call, e => e.tag === 'a')[0].attrs.href, '/r/r1');
    const row = find(root, e => e.attrs['data-session'] === 'a')[0];
    assert.ok((row.attrs['class'] || '').includes('attn'));
    assert.ok(row.textContent.includes('답을 기다려요'));
    assert.strictEqual(find(row, e => e.tag === 'li' && e.attrs['aria-current'] === 'step').length, 1);
    const unk = find(row, e => (e.attrs['class'] || '').includes('unk'))[0];
    assert.ok(unk.textContent === '?' && unk.attrs.title === '컨텍스트 사용량 확인 못 함');
    assert.ok(!/\d+%/.test(root.textContent));
    // 승인자가 아니면 카드도 타일도 없다
    const { kit: k2 } = makeKit({ 'GET /api/approvals': { state: 'no' } }, sessions);
    const root2 = h('div'); loadUI(k2).homeView(root2); await tick(); await tick();
    assert.ok(!root2.textContent.includes('내가 승인할 PR'));
    assert.ok(find(root2, e => e.attrs['data-pr-tile'])[0].hidden);
    // 판정 불능은 사유와 함께 보인다
    const { kit: k3 } = makeKit({ 'GET /api/approvals': { state: 'unknown', reason: 'gh 로그인 안 됨' } }, sessions);
    const root3 = h('div'); loadUI(k3).homeView(root3); await tick(); await tick();
    assert.ok(root3.textContent.includes('승인할 PR 을 확인하지 못했어요 · gh 로그인 안 됨'));
    assert.ok(find(root3, e => e.attrs['data-pr-tile'])[0].textContent.includes('확인 못 함'));
    // 답을 기다리는 일가 없으면 노랑 카드가 없다
    const { kit: k4 } = makeKit({ 'GET /api/approvals': { state: 'no' } }, [sessions[1]]);
    const root4 = h('div'); loadUI(k4).homeView(root4); await tick(); await tick();
    assert.strictEqual(find(root4, e => e.attrs['data-call']).length, 0);
    // 답을 기다리는 일가 여러 건이어도 카드는 한 장(가장 오래 기다린 것) + "외 n건" 알약. 누르면 펼치고 다시 누르면 접는다. (#667)
    const many = [
      { id: 'n1', title: '새것', cwd: '/w/a', group: 'todo', pendingRequestIds: ['q1'], updatedAt: 300 },
      { id: 'n2', title: '가장 오래', cwd: '/w/b', group: 'todo', pendingRequestIds: ['q2'], updatedAt: 100 },
      { id: 'n3', title: '중간', cwd: '/w/c', group: 'todo', pendingRequestIds: ['q3'], updatedAt: 200 },
    ];
    const { kit: k5 } = makeKit({ 'GET /api/approvals': { state: 'no' } }, many);
    const root5 = h('div'); loadUI(k5).homeView(root5); await tick(); await tick();
    assert.deepStrictEqual(find(root5, e => e.attrs['data-call']).map(e => e.attrs['data-call']), ['n2']);
    const tog = find(root5, e => e.attrs['data-calls-toggle'])[0];
    assert.strictEqual(tog.tag, 'button'); assert.strictEqual(tog.textContent, '외 2건'); assert.strictEqual(tog.attrs['aria-expanded'], 'false');
    assert.strictEqual(find(root5, e => e.tag === 'details').length, 0);
    tog.click();
    assert.deepStrictEqual(find(root5, e => e.attrs['data-call']).map(e => e.attrs['data-call']), ['n2', 'n3', 'n1']);
    assert.strictEqual(tog.textContent, '접기'); assert.strictEqual(tog.attrs['aria-expanded'], 'true');
    tog.click();
    assert.deepStrictEqual(find(root5, e => e.attrs['data-call']).map(e => e.attrs['data-call']), ['n2']);
    // 한 건뿐이면 알약이 없다
    const { kit: k6 } = makeKit({ 'GET /api/approvals': { state: 'no' } }, [many[0]]);
    const root6 = h('div'); loadUI(k6).homeView(root6); await tick(); await tick();
    assert.strictEqual(find(root6, e => e.attrs['data-calls-toggle']).length, 0);
  },
  async dom_home_trouble_and_fix_pr() {
    // 시안 G-24: 홈에 "팀 기록 · 아직 안 풀린 문제 n건 [보기]" 칸과 "고쳐야 할 내 PR n건" 줄이 더해진다
    const mine = { state: 'ok', items: [
      { number: 812, title: '판매오더 조회 앱', url: 'https://github.com/o/r/pull/812', branch: 'feat/4-so', checks: 'fail' },
      { number: 3, title: 'CTS', url: 'https://github.com/o/r/pull/3', branch: 'docs/6', checks: 'pending' },
      { number: 820, title: '세션 없는 PR', url: 'https://github.com/o/r/pull/820', branch: 'docs/20', checks: 'fail' }] };
    const sessions = [{ id: 'a', title: '판매오더', cwd: '/w/proj-a', branch: 'feat/4-so', group: 'idle', canSend: true,
      flowId: 'srs', flowSteps: steps('done', 'active', 'pending'), flowPr: { number: 812, state: 'OPEN', checks: 'fail' } }];
    const sent = [];
    const routes = { 'GET /api/approvals': { state: 'no' }, 'GET /api/my-prs': mine,
      'GET /api/trouble': { loading: false, projects: [{ ok: true, name: 'r' }], stats: { open: 3 } },
      'POST /api/sessions/a/messages': body => { sent.push(body.text); return { sent: true }; } };
    const { kit } = makeKit(routes, sessions);
    const root = h('div'); loadUI(kit).homeView(root); await tick(); await tick(); await tick();
    const tb = find(root, e => e.attrs['data-trouble-tile'])[0];
    assert.ok(tb.textContent.startsWith('팀 기록') && tb.textContent.includes('아직 안 풀린 문제 3건') && tb.textContent.endsWith('보기'));
    assert.strictEqual(find(tb, e => e.tag === 'a')[0].attrs.href, '/troubles');
    // 검사가 실패한 내 PR 만(진행 중인 #3 은 아니다). 세션 없는 PR 도 읽는다. 머리의 건수는 첫 줄에만
    const rows = find(root, e => e.attrs['data-fix-pr']);
    assert.deepStrictEqual(rows.map(e => e.attrs['data-fix-pr']), ['812', '820']);
    assert.ok(rows[0].textContent.includes('고쳐야 할 내 PR 2건') && rows[0].textContent.includes('#812 판매오더 조회 앱 · 검사 실패') && rows[0].textContent.includes('AI 에게 고치라고 하기'));
    // 세션이 있고 보낼 수 있으면 그 세션에 말을 보낸다
    find(rows[0], e => e.tag === 'button')[0].click(); await tick(); await tick();
    assert.strictEqual(sent.length, 1); assert.ok(sent[0].includes('#812') && sent[0].includes('자동 검사가 실패'));
    // 답을 기다리는 일로 세지만(홈 타일 숫자) 노랑 답을 기다리는 일 카드는 없다 — 빨간 줄이 그 일을 한다
    assert.strictEqual(find(root, e => e.attrs['data-call']).length, 0);
    assert.strictEqual(find(root, e => (e.attrs['class'] || '').includes('tile2') && e.textContent.startsWith('답을 기다리는 일'))[0].textContent.replace(/\D+/g, ''), '1');
    // 세션 표 칩은 "고쳐야 함"
    assert.strictEqual(find(find(root, e => e.attrs['data-session'] === 'a')[0], e => (e.attrs['class'] || '') === 'tag')[0].textContent, '고쳐야 함');
    // 기록을 못 읽으면 0건이 아니라 확인 못 함, 내 PR 을 못 읽으면 줄이 아니라 확인 못 함 줄
    const bad = Object.assign({}, routes, { 'GET /api/trouble': { loading: false, projects: [{ ok: false, name: 'r', reason: 'gh 로그인 안 됨' }], stats: { open: 0 } },
      'GET /api/my-prs': { state: 'unknown', reason: 'gh 로 내 PR 목록을 읽지 못했습니다' } });
    const { kit: k2 } = makeKit(bad, sessions);
    const root2 = h('div'); loadUI(k2).homeView(root2); await tick(); await tick(); await tick();
    const tb2 = find(root2, e => e.attrs['data-trouble-tile'])[0];
    assert.ok(tb2.textContent.includes('확인 못 함 · gh 로그인 안 됨') && !tb2.textContent.includes('0건') && tb2.attrs['class'].includes('unk'));
    const rows2 = find(root2, e => e.attrs['data-fix-pr']);
    assert.deepStrictEqual(rows2.map(e => e.attrs['data-fix-pr']), ['unknown']);
    assert.ok(rows2[0].textContent.includes('? 확인 못 함 · ') && rows2[0].textContent.includes('내 PR 목록을 읽지 못했습니다') && !find(rows2[0], e => e.tag === 'button').length);
    // 실패한 PR 이 없으면 줄이 없다. 열린 문제가 0건이면 "0건"
    const none = Object.assign({}, routes, { 'GET /api/my-prs': { state: 'ok', items: [mine.items[1]] }, 'GET /api/trouble': { projects: [{ ok: true, name: 'r' }], stats: { open: 0 } } });
    const { kit: k3 } = makeKit(none, sessions);
    const root3 = h('div'); loadUI(k3).homeView(root3); await tick(); await tick(); await tick();
    assert.strictEqual(find(root3, e => e.attrs['data-fix-pr']).length, 0);
    assert.ok(find(root3, e => e.attrs['data-trouble-tile'])[0].textContent.includes('아직 안 풀린 문제 0건'));
    // 그 PR 의 세션이 없거나 보낼 수 없으면 새 작업 입력칸에 문장을 넣어 간다
    let started = '';
    const { kit: k4 } = makeKit(routes, [Object.assign({}, sessions[0], { canSend: false })]);
    k4.startNew = t => { started = t; };
    const root4 = h('div'); loadUI(k4).homeView(root4); await tick(); await tick(); await tick();
    find(find(root4, e => e.attrs['data-fix-pr'] === '820')[0], e => e.tag === 'button')[0].click();
    assert.ok(started.includes('#820') && started.includes('자동 검사가 실패'));
  },
  dev_ready_hints_and_block() {
    // 읽지 못함·해당 없음·읽는 중은 null: 종류 버튼에 아무 표시도 없고 개발을 막지도 않는다
    for (const d of [null, { state: 'unknown' }, { state: 'no' }, { state: 'yes', loading: true }]) {
      const v = L.devReadyView(d);
      assert.strictEqual(v, null);
      ['dev', 'spec', 'config', 'srs', ''].forEach(f => assert.strictEqual(L.kindHint(f, v), null));
      assert.strictEqual(L.devBlock('dev', v), null);
    }
    const none = L.devReadyView({ state: 'yes', specReady: 0, setup: 1, needSpec: [{ number: 1, label: 'REQ-001(구매오더)' }, { number: 2, label: 'REQ-002(판매)' }], needSpecCount: 2 });
    assert.deepStrictEqual(L.kindHint('dev', none), { tone: 'dim', text: 'Spec 있는 건 없음 · 개발 Spec 먼저' });
    assert.deepStrictEqual(L.kindHint('spec', none), { tone: 'hot', text: '할 차례 REQ-001(구매오더) 외 1건' });
    assert.deepStrictEqual(L.kindHint('config', none), { tone: '', text: '설정 건 1개' });
    assert.strictEqual(L.kindHint('srs', none), null);
    assert.ok(L.devBlock('dev', none).includes('Spec 없이 개발은 시작할 수 없어'));
    assert.strictEqual(L.devBlock('spec', none), null);
    const some = L.devReadyView({ state: 'yes', specReady: 2, setup: 0, needSpec: [], needSpecCount: 0 });
    assert.strictEqual(L.kindHint('dev', some).text, 'Spec 있는 건 2개');
    assert.strictEqual(L.kindHint('spec', some), null);
    assert.strictEqual(L.kindHint('config', some), null);
    assert.strictEqual(L.devBlock('dev', some), null);
    // 요구사항(SRS)이 없는 건은 Spec 이 있어도 세지 않고 따로 알린다(#837)
    const noReq = L.devReadyView({ state: 'yes', specReady: 0, setup: 0, needSpec: [], needSpecCount: 0, noReq: [{ number: 9, label: 'DEV-009(x)' }], noReqCount: 1 });
    assert.strictEqual(L.kindHint('dev', noReq).text, 'Spec 있는 건 없음 · 요구사항 없는 건 1개, 요구사항 먼저');
    assert.ok(L.devBlock('dev', noReq).includes('요구사항(SRS)에 없는 개발은 시작할 수 없어'));
    const mixed = L.devReadyView({ state: 'yes', specReady: 2, setup: 0, needSpec: [], needSpecCount: 0, noReqCount: 1 });
    assert.strictEqual(L.kindHint('dev', mixed).text, 'Spec 있는 건 2개 · 요구사항 없는 건 1개(요구사항 먼저)');
    assert.strictEqual(L.devBlock('dev', mixed), null);
  },
  standard_kind_hint_and_srs_status_cell() {
    // 숫자 띠·큰 순서 알약은 단계 이름 끝 괄호 설명을 뗀 짧은 이름(시안 G-09·12), 전체는 title
    assert.strictEqual(L.shortStepName('표준 건 작업 시작하기(그 [DEV-xxx] 로, 작업 기록과 작업 공간을 자동으로 만들어요)'), '표준 건 작업 시작하기');
    assert.strictEqual(L.shortStepName('SRS 쓰기'), 'SRS 쓰기');
    assert.strictEqual(L.shortStepName('(괄호만)'), '(괄호만)');  // 다 지워지면 원래 이름
    // step.short(workflow.json)가 있으면 그것, 없으면 괄호만 뗀 이름
    assert.strictEqual(L.stepShort({ name: '푸시하고 PR 만들기', short: '올리기' }), '올리기');
    assert.strictEqual(L.stepShort({ name: '표준 건 작업 시작하기(설명)' }), '표준 건 작업 시작하기');
    const shortStep = { flowId: 'srs', flowSteps: [{ name: 'SRS 쓰기', short: '쓰기', state: 'done' }, { name: '푸시하고 PR 만들기', short: '올리기', state: 'now' }, { name: '승인받고 머지 기다리기', short: '승인·머지', state: 'todo' }], stepIndex: 1 };
    const shortCell = L.sessionStrip(shortStep, undefined).find(c => c.id === 'step');
    if (shortCell && shortCell.value !== '확인 못 함') { assert.strictEqual(shortCell.value, '2 / 3 올리기'); assert.strictEqual(shortCell.title, '푸시하고 PR 만들기'); }
    const longStep = { flowId: 'standard', flowSteps: [{ name: '표준 건 작업 시작하기(그 [DEV-xxx] 로, 작업 기록과 작업 공간을 자동으로 만들어요)', state: 'now' }, { name: '올리기', state: 'todo' }], stepIndex: 0 };
    const stepCell = L.sessionStrip(longStep, undefined).find(c => c.id === 'step');
    if (stepCell && stepCell.value !== '확인 못 함') { assert.ok(!stepCell.value.includes('(')); assert.ok(stepCell.title.includes('자동으로 만들어요)')); }
    // 설정 수(setup)는 표준 건을 포함한다: 화면은 표준을 따로 세고 설정은 그만큼 뺀다(#718)
    const v = L.devReadyView({ state: 'yes', specReady: 1, setup: 3, standard: 2, needSpec: [], needSpecCount: 0 });
    assert.deepStrictEqual(L.kindHint('config', v), { tone: '', text: '설정 건 1개' });
    assert.deepStrictEqual(L.kindHint('standard', v), { tone: '', text: '표준 건 2개' });
    const onlyStd = L.devReadyView({ state: 'yes', specReady: 0, setup: 2, standard: 2, needSpec: [], needSpecCount: 0 });
    assert.strictEqual(L.kindHint('config', onlyStd), null);
    assert.strictEqual(L.kindHint('standard', L.devReadyView({ state: 'yes', specReady: 0, setup: 1, needSpec: [], needSpecCount: 0 })), null);
    assert.strictEqual(L.kindHint('standard', null), null);
    // 새 작업 종류 버튼: '설정하기' 바로 뒤에 표준 종류, standard 플로우로 시작
    const app = require('fs').readFileSync(path.join(dir, 'app.js'), 'utf8');
    assert.ok(/\['설정하기'[^\n]*'config'[^\n]*\],\s*\n\s*\['표준 기능으로 처리', 'SAP 표준 앱으로 끝나는 건', 'standard',/.test(app));
    // SRS 상태 칸: 설정·표준 플로우에서만, 받은 값(없으면 칸을 비움). 못 읽으면 확인 못 함
    const mk = (flowId, extra) => Object.assign({ flowId, flowSteps: [], title: 'REQ-002(판매) 표준 처리' }, extra);
    const ids = (s, srs) => L.sessionStrip(s, srs).map(c => c.id);
    const srs = { state: 'yes', items: { 'REQ-002': { status: 'In Process', next: '표준' }, 'REQ-003': { status: 'Done', next: '표준' } } };
    assert.ok(!ids(mk('standard'), undefined).includes('srs-status'));          // 아직 못 받음
    assert.ok(!ids(mk('dev'), srs).includes('srs-status'));                     // 개발 플로우엔 없다
    const cell = L.sessionStrip(mk('standard'), srs).find(c => c.id === 'srs-status');
    assert.deepStrictEqual([cell.label, cell.value], ['SRS 상태', '진행 중']); assert.ok(cell.title.includes('In Process'));
    assert.strictEqual(L.sessionStrip(mk('config', { title: 'DEV-003 설정' }), srs).find(c => c.id === 'srs-status').value, '끝');
    assert.strictEqual(L.sessionStrip(mk('config', { title: 'DEV-003 설정' }), srs).find(c => c.id === 'srs-status').tone, 'g');
    const two = mk('standard', { nextFlow: { options: [{ ids: ['REQ-002', 'REQ-003'] }] } });
    assert.strictEqual(L.sessionStrip(two, srs).find(c => c.id === 'srs-status').value, 'REQ-002 진행 중, REQ-003 끝');
    for (const bad of [{ state: 'unknown' }, { state: 'no' }, { state: 'yes', items: {} }]) {
      const c = L.sessionStrip(mk('standard'), bad).find(x => x.id === 'srs-status');
      assert.strictEqual(c.value, '확인 못 함');
    }
    assert.strictEqual(L.sessionStrip(mk('standard', { title: '이름에 번호 없음' }), srs).find(x => x.id === 'srs-status').value, '확인 못 함');
  },
  kind_conflict_rules() {
    const ai = { id: 'spec', confident: false, alternativeId: 'dev', reason: 'Spec 이 없어' };
    assert.deepStrictEqual(L.kindConflict(ai, 'dev'), { id: 'spec', reason: 'Spec 이 없어' });
    assert.strictEqual(L.kindConflict(ai, 'spec'), null);  // 같으면 묻지 않는다
    assert.strictEqual(L.kindConflict(ai, ''), null);      // 종류를 안 골랐으면 지금 동작 그대로
    assert.strictEqual(L.kindConflict(null, 'dev'), null);
  },
  async dom_ask_card_when_ai_differs() {
    const flows = { flows: ['spec', 'dev'].map(id => ({ id, name: id === 'spec' ? '개발 Spec' : '개발하기', steps: [{ kind: 'skill', skill: id, name: id }] })), tools: [] };
    const { kit } = makeKit({ 'GET /api/flows': flows });
    const ui = loadUI(kit);
    const ai = { id: 'spec', confident: false, alternativeId: 'dev', reason: 'Spec 이 없어서 먼저 해야 해' };
    const none = L.devReadyView({ state: 'yes', specReady: 0, setup: 0, needSpec: [], needSpecCount: 0 });
    const picks = [], keeps = [];
    const base = { cwd: '/w', found: ai, selected: null, userPicked: false, kindFlowId: 'dev', kindName: '그래도 개발하기', ready: none, insist: false,
      onPick: id => picks.push(id), onKeep: () => keeps.push(1) };
    const ch = ui.flowChooser();
    ch.update(base); await tick(); await tick();
    // AI 와 다르면 플로우 카드 대신 묻는 카드: AI 이유와 두 버튼. 두 후보 고르기 칩은 없다.
    assert.ok(ch.el.textContent.includes('AI 는 개발 Spec 부터 하자고 해요: Spec 이 없어서 먼저 해야 해'));
    assert.strictEqual(find(ch.el, e => e.attrs['data-flow']).length, 0);
    assert.strictEqual(find(ch.el, e => e.attrs['data-ask-block']).length, 0);
    const sw = find(ch.el, e => e.attrs['data-ask-switch'])[0], keep = find(ch.el, e => e.attrs['data-ask-keep'])[0];
    assert.ok(sw.textContent.includes('개발 Spec 쪽으로 바꾸기 (추천)')); assert.strictEqual(keep.textContent, '그래도 개발하기');
    sw.click(); assert.deepStrictEqual(picks, ['spec']);
    keep.click(); assert.strictEqual(keeps.length, 1);
    // Spec 없음이 확실하고 "그래도" 를 눌렀으면 막는 글
    ch.update(Object.assign({}, base, { insist: true })); await tick(); await tick();
    assert.ok(find(ch.el, e => e.attrs['data-ask-block'])[0].textContent.includes('Spec 없이 개발은 시작할 수 없어요. PR 검사(spec-ready)에서도 막혀요'));
    // 상태를 모르면(ready null) 막는 글 없이 추천 카드만
    ch.update(Object.assign({}, base, { insist: true, ready: null })); await tick(); await tick();
    assert.strictEqual(find(ch.el, e => e.attrs['data-ask-block']).length, 0);
    assert.strictEqual(find(ch.el, e => e.attrs['data-ask-switch']).length, 1);
    // 종류를 안 골랐으면 지금 동작: 확신 없을 때 두 후보 묻기
    ch.update(Object.assign({}, base, { kindFlowId: '', kindName: '' })); await tick(); await tick();
    assert.strictEqual(find(ch.el, e => e.attrs['data-ask']).length, 0);
    assert.deepStrictEqual(find(ch.el, e => e.attrs['data-flow'] && e.tag === 'button' && (e.attrs['class'] || '').includes('btn')).slice(0, 2).map(e => e.attrs['data-flow']), ['spec', 'dev']);
    // AI 도 같은 플로우면 묻지 않고, Spec 이 없다고 확실하면 시작을 막는 글만 보인다
    ch.update(Object.assign({}, base, { found: { id: 'dev', confident: true, reason: '' }, selected: 'dev', userPicked: true })); await tick(); await tick();
    assert.strictEqual(find(ch.el, e => e.attrs['data-ask']).length, 0);
    assert.strictEqual(find(ch.el, e => e.attrs['data-ask-block']).length, 1);
    // 이미 사용자가 플로우를 고른 뒤에는 다시 묻지 않는다
    ch.update(Object.assign({}, base, { userPicked: true, selected: 'spec' })); await tick(); await tick();
    assert.strictEqual(find(ch.el, e => e.attrs['data-ask']).length, 0);
  },
  async dom_home_empty() {
    const { kit } = makeKit({ 'GET /api/approvals': { state: 'no' } }, []);
    const went = [];
    kit.startNew = t => went.push(t); kit.go = p => went.push('go:' + p);
    const root = h('div');
    loadUI(kit).homeView(root); await tick(); await tick();
    assert.ok(root.textContent.includes('아직 시작한 작업이 없어요'));
    // 자주 하는 일 6개 + 숫자 타일 3개(산출물 수는 구할 수 없어 확인 못 함)
    const kinds = find(root, e => e.attrs['data-kind']);
    assert.deepStrictEqual(kinds.map(k => k.attrs['data-kind']), ['요구사항정의서', '개발 Spec', '사용자 매뉴얼', 'CTS 관리대장', 'Role 정리', '개발하기']);
    const tiles = find(root, e => (e.attrs['class'] || '').split(' ').includes('tile2'));
    assert.deepStrictEqual(tiles.map(t => t.textContent), ['답을 기다리는 일0', '일하는 중0', '만든 산출물0']);  // 시안 G-04 는 세 타일 모두 0
    kinds[0].click();
    assert.ok(went[0].includes('요구사항정의서'));
    // 입력창에 적은 글은 새 작업으로 넘어간다
    const input = find(root, e => e.tag === 'input')[0];
    input.value = '구매오더 조회 앱 요구사항 써 줘';
    find(root, e => e.tag === 'form')[0].listeners.submit[0]({ preventDefault() {} });
    assert.strictEqual(went[1], '구매오더 조회 앱 요구사항 써 줘');
    assert.strictEqual(find(root, e => (e.attrs['class'] || '').includes('call')).length, 0);
  },
  plain_action_logic() {
    const lab = id => ({ srs: '요구사항 문서' }[id] || id);
    const P = t => L.plainAction(t, lab);
    assert.strictEqual(P('Skill: harness:srs'), '요구사항 문서 진행 중');
    assert.strictEqual(P('Skill: srs'), '요구사항 문서 진행 중');
    assert.strictEqual(P('Skill: harness:zzz'), 'zzz 진행 중');  // 이름표가 없으면 스킬 id
    assert.strictEqual(P('Bash: git push origin main'), '명령 실행 중');
    for (const t of ['Write', 'Edit: a.md', 'MultiEdit: a', 'NotebookEdit: a']) assert.strictEqual(P(t), '파일 고치는 중');
    for (const t of ['Read: a.md', 'Glob: *.md', 'Grep: x', 'LS: .']) assert.strictEqual(P(t), '파일 살펴보는 중');
    assert.strictEqual(P('Agent: 조사'), '보조에게 맡기는 중');
    assert.strictEqual(P('Task'), '보조에게 맡기는 중');
    assert.strictEqual(P('WebSearch: x'), '웹에서 찾는 중');
    assert.strictEqual(P('mcp__abap-adt__getObjectSource: zcl'), 'SAP 연결 도구 쓰는 중');
    assert.strictEqual(P('mcp__other__tool'), '연결 도구 쓰는 중');
    assert.strictEqual(P('TodoWrite'), '할 일 정리하는 중');
    assert.strictEqual(P('Weird: x'), '작업하는 중');
    assert.strictEqual(P(''), '작업하는 중');
    assert.strictEqual(P(null), '작업하는 중');
    assert.strictEqual(P('Skill'), '작업하는 중');
    assert.ok(!P('Bash: rm -rf secret').includes('secret'));  // 입력 원문은 내지 않는다
    assert.strictEqual(L.plainAction('Skill: harness:srs'), 'srs 진행 중');  // 이름표 함수가 없어도 깨지지 않는다
    // 첫 내 말 풍선: 콘솔이 붙인 스킬 명령 줄만 숨긴다
    assert.strictEqual(L.hideSkillLine('/harness:spec\n구매오더 조회\n\n참고 파일: @docs/ssot/SRS.md'), '구매오더 조회\n\n참고 파일: @docs/ssot/SRS.md');
    assert.strictEqual(L.hideSkillLine('/harness:spec\n\n구매오더'), '구매오더');
    assert.strictEqual(L.hideSkillLine('/other-plugin:do_it\r\n내용'), '내용');
    assert.strictEqual(L.hideSkillLine('/harness:spec'), '/harness:spec');  // 남는 말이 없으면 그대로
    assert.strictEqual(L.hideSkillLine('/harness:spec 이어서 해 줘'), '/harness:spec 이어서 해 줘');  // 줄 전체가 명령일 때만
    assert.strictEqual(L.hideSkillLine('그냥 말\n/harness:spec\n뒤'), '그냥 말\n/harness:spec\n뒤');
    assert.strictEqual(L.hideSkillLine(undefined), '');
  },
  docs_logic() {
    const g = p => L.docGroup({ path: p });
    assert.deepStrictEqual(['docs/SRS.md', 'audit/log.md', 'out/CTS_v0.2.xlsx', 'img/a.png', 'x/매뉴얼.pptx', 'a.pdf'].map(g), ['spec', 'record', 'form', 'etc', 'form', 'form']);
    // 올림 칩의 근거는 커밋 여부와 이 세션의 PR 상태뿐이다. 근거가 없으면 확인 못 함이다.
    const merged = { number: 6, state: 'MERGED' }, open = { number: 6, state: 'OPEN' };
    assert.strictEqual(L.docChip({ changed: true }, { flowPr: merged }, false).text, '푸시 안 함');
    assert.strictEqual(L.docChip({ changed: true }, { flowPr: merged }, false).tone, 'warn');  // 시안 G-11·G-14: 안 올림은 노랑
    assert.strictEqual(L.docChip({ changed: false, upload: { state: 'local' } }, {}, false).tone, 'warn');
    assert.strictEqual(L.docChip({ changed: false, upload: { state: 'committed' } }, {}, false).tone, 'warn');
    assert.strictEqual(L.docChip({ changed: false }, { flowPr: open }, false).text, '승인 기다림');
    assert.strictEqual(L.docChip({ changed: false }, { flowPr: merged }, false).text, '머지됨');
    assert.deepStrictEqual([L.docChip({ changed: false }, {}, false).text, L.docChip({ changed: false }, {}, false).tone], ['확인 못 함', 'unk']);
    assert.strictEqual(L.docChip({ changed: false }, { flowPr: merged }, true).text, '확인 못 함');  // git 을 못 읽었으면 PR 상태가 있어도 단정하지 않는다
    // 서버가 파일마다 판정한 upload 가 있으면 PR 상태 짐작 대신 그것을 쓴다(#652)
    const up = (state, extra) => L.docChip({ changed: false, upload: Object.assign({ state }, extra) }, { flowPr: merged }, false);
    assert.deepStrictEqual([up('local').text, up('committed').text, up('merged').text, up('review', { prs: [{ number: 5 }, { number: 8 }] }).text, up('unknown').text],
      ['푸시 안 함', '푸시 안 함', '머지됨', '승인 기다림', '확인 못 함']);
    assert.ok(up('review', { prs: [{ number: 5 }, { number: 8 }] }).title.includes('#5, #8') && !up('merged').title.includes('세션'));
    assert.ok(up('committed').title.includes('열린 PR 이 없어') && up('local').title.includes('커밋 안 됨'));
    assert.strictEqual(up('unknown', { reason: 'gh 실패' }).title, 'gh 실패');
    assert.strictEqual(L.docChip({ changed: false, upload: { state: 'committed' } }, {}, true).text, '푸시 안 함');  // 서버 판정이 있으면 세션 쪽 짐작은 쓰지 않는다
    // 같은 폴더(경로 표기만 다른)의 같은 파일은 한 번만, 먼저 준 세션 쪽
    const a = { id: 'a', cwd: 'C:/w/p' }, b = { id: 'b', cwd: 'c:\\w\\p\\' };
    const out = L.mergeDocs([{ session: a, files: [{ path: 'docs/SRS.md', mtime: 5, changed: true }] }, { session: b, files: [{ path: 'docs/srs.md', mtime: 9 }, { path: 'x.xlsx', mtime: 1 }] }]);
    assert.deepStrictEqual(out.map(d => [d.session.id, d.group]), [['a', 'spec'], ['b', 'form']]);
    assert.ok(L.isFormOutput({ path: 'a.xlsx' }) && L.isFormOutput({ path: 'a.pptx' }) && !L.isFormOutput({ path: 'a.pdf' }) && !L.isFormOutput({ path: 'a.md' }));
    // 이번 주 산출물(시안 G-11): 최근 7일 안에 바뀐 문서만 센다. 시각은 초·밀리초 둘 다
    const now = 1000000000, day = 86400;
    const docs = [{ file: { mtime: now - day } }, { file: { mtime: (now - 2 * day) * 1000 } }, { file: { mtime: now - 8 * day } }, { file: {} }];
    assert.strictEqual(L.weekDocCount(docs, now), 2);
    const ss = [{ id: 'old', updatedAt: now - 9 * day }, { id: 'new', updatedAt: now - 60 }, { id: 'mid', updatedAt: now - 3 * day }, { id: 'gone', updatedAt: now, handedOffTo: 'x' }];
    assert.deepStrictEqual(L.weekPool(ss, now, 20).map(s => s.id), ['new', 'mid']);
    assert.deepStrictEqual(L.weekPool(ss, now, 1).map(s => s.id), ['new']);
  },
  async dom_docs_attach() {
    // 첨부(#998): 이름·크기만 보이고 열기·내려받기·미리보기가 없다. 빼기·넣기는 서버에 보내고, 답으로 다시 그린다.
    const s1 = { id: 's1', title: '계약 세션', cwd: '/w/p', updatedAt: 9, canSend: true };
    const att = [{ id: 'a1', name: '화면.png', type: 'image/png', size: 2048, listed: true }, { id: 'a2', name: '계약서.pdf', type: 'application/pdf', size: 1000, listed: false }];
    const files = { files: [{ path: 'docs/SRS_v0.1.md', kind: 'md', size: 100, mtime: 20, changed: true, versions: [] }], attachments: att };
    const { kit, calls } = makeKit({ 'GET /api/sessions/s1/files': files, 'GET /api/sessions/s1/files/preview': { kind: 'md', text: '# SRS' },
      'POST /api/sessions/s1/attachments/pick': b => { att.forEach(a => { if (a.id === b.id) a.listed = b.listed; }); return { attachments: att.map(a => Object.assign({}, a)) }; } }, [s1]);
    window.BHMarkdown = { render: t => h('div', { text: t }) };
    const root = h('div');
    const view = loadUI(kit).docsPage(root); for (let i = 0; i < 6; i++) await tick();
    const rows = () => find(root, e => e.attrs['data-attach']);
    assert.deepStrictEqual(rows().map(e => e.attrs['data-attach']), ['a1', 'a2']);  // 뺀 것은 '뺀 첨부' 접힘 안에
    assert.ok(root.textContent.includes('첨부한 파일') && root.textContent.includes('화면.png') && root.textContent.includes('2048B') && root.textContent.includes('뺀 첨부 1개'));
    const first = rows()[0];
    assert.ok(!first.textContent.includes('열기') && find(first, e => e.tag === 'a').length === 0);  // 열 수 없다
    assert.deepStrictEqual(find(first, e => e.tag === 'button').map(e => e.textContent), ['빼기']);
    assert.ok(root.textContent.includes('열 수 없어'));
    find(first, e => e.tag === 'button')[0].click(); await tick(); await tick();
    assert.ok(calls.some(c => c[0] === 'POST' && c[1] === '/api/sessions/s1/attachments/pick' && c[2].id === 'a1' && c[2].listed === false));
    assert.ok(root.textContent.includes('뺀 첨부 2개'));
    find(rows().filter(e => e.attrs['data-attach'] === 'a2')[0], e => e.tag === 'button')[0].click(); await tick(); await tick();
    assert.ok(calls.some(c => c[2] && c[2].id === 'a2' && c[2].listed === true) && root.textContent.includes('뺀 첨부 1개'));
    view.destroy();
    process.exit(0);
  },
  async dom_docs_panel_forms_only() {
    // #1037: 세션 오른쪽 "만든 산출물" 에는 양식 파일(xlsx·pptx·docx)만 보인다. md·그 밖의 파일은 목록에서 빠진다.
    const s1 = { id: 's1', title: '세션', cwd: '/w/p', updatedAt: 9, canSend: true, status: 'idle' };
    window.BHMarkdown = { render: t => h('div', { text: t }) };
    async function run(files) {
      const { kit, calls } = makeKit({ 'GET /api/sessions/s1/files': { files }, 'GET /api/sessions/s1/files/preview': { kind: 'table', sheets: [{ name: 'Backlog', rows: [['ID'], ['R1']] }] } }, [s1]);
      const panel = loadUI(kit).docsPanel(() => {});
      panel.update(s1); for (let i = 0; i < 6; i++) await tick();
      return { panel, calls, rows: find(panel.el, e => (e.attrs['class'] || '').includes('drow')).map(e => e.attrs['data-path']) };
    }
    // md 만 있는 세션: 목록에 md 가 없고 안내만, 미리보기 요청도 없다
    const a = await run([{ path: 'docs/status/1037-x.md', kind: 'md', size: 9, mtime: 5, changed: true }, { path: 'notes.txt', kind: 'txt', size: 1, mtime: 4 }]);
    assert.deepStrictEqual(a.rows, []);
    assert.ok(a.panel.el.textContent.includes('아직 고객 양식으로 내보낸 산출물이 없어'));
    assert.ok(!a.panel.el.textContent.includes('1037-x.md') && !a.calls.some(c => /preview/.test(c[1])));
    assert.strictEqual(a.panel.has(), false);  // Sauce 는 이 칸을 두지 않고, Post 는 산출물 탭에 같은 안내(noDocs)를 보인다
    // 양식 파일이 있는 세션: 그 파일만 보이고 가장 최근 양식 파일이 미리보기로 열린다(md 가 더 최근이어도)
    const b = await run([{ path: 'docs/status/1037-x.md', kind: 'md', size: 9, mtime: 50, changed: true }, { path: 'out/BW_Backlog List_v0.1.xlsx', kind: 'xlsx', size: 18000, mtime: 30, changed: true },
      { path: 'out/old.pptx', kind: 'pptx', size: 5, mtime: 10 }, { path: 'out/note.pdf', kind: 'pdf', size: 5, mtime: 60 }]);
    assert.deepStrictEqual(b.rows, ['out/BW_Backlog List_v0.1.xlsx', 'out/old.pptx']);
    assert.ok(b.calls.some(c => c[0] === 'GET' && c[1].startsWith('/api/sessions/s1/files/preview') && decodeURIComponent(c[1]).includes('BW_Backlog List_v0.1.xlsx')));
    assert.ok(!b.panel.el.textContent.includes('1037-x.md') && !b.panel.el.textContent.includes('아직 고객 양식으로'));
    assert.strictEqual(b.panel.has(), true);
    // Windows 경로 표기(\)여도 확장자·폴더 판정이 같다
    assert.ok(L.isFormOutput({ path: 'out\\BW_Backlog List_v0.1.xlsx' }) && L.isFormOutput({ path: 'C:\\w\\p\\a.DOCX' }) && !L.isFormOutput({ path: 'docs\\status\\a.md' }) && !L.isFormOutput({ path: 'audit\\a.xlsx' }));
    process.exit(0);
  },
  async dom_home_recent_forms_only() {
    // #1067: 홈 "최근 산출물" 목록과 "이번 주 산출물" 숫자도 양식 파일(xlsx·pptx·docx)만 센다. 없으면 탭과 같은 안내
    const now = Math.floor(Date.now() / 1000);
    const s1 = { id: 's1', title: '세션', cwd: '/w/p', updatedAt: now, canSend: true };
    async function run(files) {
      const { kit } = makeKit({ 'GET /api/sessions/s1/files': { files } }, [s1]);
      const box = h('div'); let week = 'none';
      loadUI(kit).homeKit.recentCard(box, n => { week = n; });
      for (let i = 0; i < 6; i++) await tick();
      return { text: box.textContent, rows: find(box, e => e.attrs['data-doc']).map(e => e.attrs['data-doc']), week };
    }
    const a = await run([{ path: 'docs/SRS_v0.1.md', kind: 'md', size: 9, mtime: now - 5 }, { path: 'out/a.pdf', kind: 'pdf', size: 1, mtime: now - 4 }]);
    assert.deepStrictEqual(a.rows, []); assert.strictEqual(a.week, 0);
    assert.ok(a.text.includes('아직 고객 양식으로 내보낸 산출물이 없어요.') && !a.text.includes('SRS_v0.1'));
    const b = await run([{ path: 'docs/SRS_v0.1.md', kind: 'md', size: 9, mtime: now - 1 }, { path: 'out/BW_Backlog_v0.1.xlsx', kind: 'xlsx', size: 9, mtime: now - 3 }, { path: 'out/m.pptx', kind: 'pptx', size: 9, mtime: now - 2 }]);
    assert.deepStrictEqual(b.rows, ['out/m.pptx', 'out/BW_Backlog_v0.1.xlsx']); assert.strictEqual(b.week, 2);
    process.exit(0);
  },
  async dom_docs_page_forms_only_empty() {
    // #1067: 산출물 탭에 md·작업 파일만 있으면 목록은 비고 안내만 보인다(양식 파일이 하나도 없을 때)
    const s1 = { id: 's1', title: '세션', cwd: '/w/p', updatedAt: 9, canSend: true };
    const { kit, calls } = makeKit({ 'GET /api/sessions/s1/files': { files: [{ path: 'docs/SRS_v0.1.md', kind: 'md', size: 9, mtime: 5, changed: true }, { path: 'notes.txt', kind: 'txt', size: 1, mtime: 4 }] } }, [s1]);
    window.BHMarkdown = { render: t => h('div', { text: t }) };
    const root = h('div');
    const view = loadUI(kit).docsPage(root); for (let i = 0; i < 5; i++) await tick();
    assert.ok(root.textContent.includes('아직 고객 양식으로 내보낸 산출물이 없어요.'));
    assert.ok(!root.textContent.includes('SRS_v0.1') && !root.textContent.includes('notes.txt') && find(root, e => (e.attrs['class'] || '').includes('drow')).length === 0);
    assert.ok(!calls.some(c => /preview/.test(c[1])));
    view.destroy();
    process.exit(0);
  },
  async dom_docs_page() {
    const s1 = { id: 's1', title: 'SRS 세션', cwd: '/w/p', updatedAt: 9, canSend: true, flowPr: { number: 6, state: 'OPEN' } };
    const files = { files: [
      { path: 'docs/SRS_v0.2.md', kind: 'md', size: 100, mtime: 20, changed: false, versions: ['docs/SRS_v0.1.md', 'docs/SRS_v0.2.md'] },
      { path: 'out/BW_Backlog_v0.1.xlsx', kind: 'xlsx', size: 18000, mtime: 30, changed: true, versions: ['out/BW_Backlog_v0.0.xlsx', 'out/BW_Backlog_v0.1.xlsx'] },
      { path: 'audit/log.md', kind: 'md', size: 5, mtime: 10, changed: true }, { path: 'out/note.pdf', kind: 'pdf', size: 5, mtime: 40 },
      { path: 'out/매뉴얼_v0.1.pptx', kind: 'pptx', size: 7, mtime: 8, changed: false }] };
    const table = { kind: 'table', sheets: [{ name: 'Backlog', rows: [['ID', 'Title', 'Source'], ['R1', 'a', ''], ['R2', 'b', 'x']] }] };
    const { kit, calls } = makeKit({ 'GET /api/sessions/s1/files': files,
      'GET /api/sessions/s1/files/preview': (b, url) => (/xlsx/.test(url) ? table : { kind: 'md', text: '# SRS\n\n버전: 0.2\n\n본문' }),
      'POST /api/sessions/s1/messages': { ok: true }, 'POST /api/sessions/s1/files/open': { ok: true } }, [s1]);
    window.BHMarkdown = { render: t => h('div', { text: t }) };
    const root = h('div');
    const view = loadUI(kit).docsPage(root); for (let i = 0; i < 5; i++) await tick();
    const btn = txt => find(root, e => e.tag === 'button' && e.textContent === txt)[0];
    const sentTo = () => calls.filter(c => c[0] === 'POST' && c[1] === '/api/sessions/s1/messages');
    // 가장 최근 산출물이 고객 양식 xlsx 이면 목록 없이 결과 화면(시안 G-15): 제목 · 원본 → 양식 · 칸 수 · 넓은 미리보기 · 빈 칸 안내
    for (const need of ['산출물 · 고객 양식', '고객 양식으로 내보냈어요', '요구사항정의서 v0.1 → 고객사 Backlog 양식(xlsx)', 'BW_Backlog_v0.1.xlsx', '18000B', '양식 칸 6개 중 5개 채움',
      '미리보기 · Backlog 시트', '비어 있는 칸 1개', 'Source 칸이 비어 있어', '폴더에서 보기', '내려받기', '문서 목록 보기']) assert.ok(root.textContent.includes(need), need);
    assert.ok(!root.textContent.includes('내가 만든 문서') && find(root, e => (e.attrs['class'] || '').includes('dlist')).length === 0);
    assert.strictEqual(find(root, e => (e.attrs['class'] || '') === 'sheet-tabs').length, 0);  // 시트가 하나면 시트 탭은 없다
    assert.deepStrictEqual(find(root, e => e.tag === 'th').map(e => e.textContent), ['ID', 'Title', 'Source']);
    const dl = find(root, e => e.tag === 'a' && e.textContent === '내려받기')[0];
    assert.ok(dl.attrs.href.startsWith('/api/sessions/s1/files/download?path=') && dl.attrs.href.includes('BW_Backlog_v0.1.xlsx') && dl.attrs.download === 'BW_Backlog_v0.1.xlsx');
    btn('폴더에서 보기').click(); await tick(); await tick();
    assert.ok(calls.some(c => c[1] === '/api/sessions/s1/files/open' && c[2].mode === 'reveal' && c[2].path === 'out/BW_Backlog_v0.1.xlsx'));
    // 빈 칸을 알려 주고 다시 뽑아 달라고 하면 이 세션에 말을 보낸다
    const inp = find(root, e => e.attrs.id === 'doc-ask')[0];
    assert.strictEqual(inp.attrs.placeholder, '예: 출처는 구매팀 김OO, 10/28 회의야');
    inp.listeners.input[0]({ target: { value: '출처는 구매팀' } });
    btn('보내기').click(); await tick(); await tick();
    assert.ok(sentTo().length === 1 && sentTo()[0][2].text.includes('out/BW_Backlog_v0.1.xlsx') && sentTo()[0][2].text.includes('비어 있는 칸') && sentTo()[0][2].text.includes('출처는 구매팀'));
    // '문서 목록 보기' → 목록에는 양식 파일(xlsx·pptx·docx)만. md·기록 폴더 파일·pdf 는 없다(#1067)
    btn('문서 목록 보기').click(); for (let i = 0; i < 4; i++) await tick();
    for (const need of ['내가 만든 문서', '고객 양식', 'BW_Backlog', 'v0.1 · xlsx', '매뉴얼', '승인 기다림', '푸시 안 함', '이전 버전 1개', '푸시 안 함 = 내 PC에만 · 승인 기다림 = PR 이 열려 있음 · 머지됨 = 팀 공용본']) assert.ok(root.textContent.includes(need), need);
    for (const no of ['요구사항 · 설계', '기록', 'SRS', 'log.md', 'note.pdf', '고객 양식으로 내보냈어요', '확인 못 함 = 알 수 없음']) assert.ok(!root.textContent.includes(no), no);
    assert.deepStrictEqual(find(root, e => (e.attrs['class'] || '').includes('drow') && !(e.attrs['class'] || '').includes('sub')).map(e => e.attrs['data-path']).sort(), ['out/BW_Backlog_v0.1.xlsx', 'out/매뉴얼_v0.1.pptx']);
    assert.ok(!btn('xlsx로 뽑기') && !btn('열기'));
    // 목록에서 xlsx 를 고르면 고객 양식 결과 카드(뽑기 버튼 없음), 목록은 그대로
    find(root, e => e.attrs['data-path'] === 'out/BW_Backlog_v0.1.xlsx')[0].click(); await tick(); await tick();
    const card = find(root, e => e.attrs['data-form-card'])[0];
    assert.ok(card && card.textContent.includes('BW_Backlog_v0.1.xlsx') && card.textContent.includes('18000B') && card.textContent.includes('양식 칸 6개 중 5개 채움') && card.textContent.includes('내려받기'));
    assert.ok(find(root, e => (e.attrs['class'] || '').includes('dlist')).length === 1 && !btn('xlsx로 뽑기'));
    view.destroy();
    process.exit(0);
  },
  docs_form_logic() {
    // 양식 칸 세기: 첫 줄이 칸 이름, 아래 내용 있는 줄 x 칸 이름 수. 비어 있는 칸은 이름으로 모은다. 못 읽었거나 잘렸으면 세지 않는다.
    const t = rows => ({ kind: 'table', sheets: [{ name: 'S', rows }] });
    assert.deepStrictEqual(L.formCells(t([['ID', 'T'], ['1', 'a'], ['2', 'b']])), { known: true, total: 4, filled: 4, empty: 0, blankNames: [] });
    assert.deepStrictEqual(L.formCells(t([['ID', 'T', 'Src'], ['1', 'a'], [], ['2', '', ' ']])), { known: true, total: 6, filled: 3, empty: 3, blankNames: ['Src', 'T'] });
    assert.strictEqual(L.formCells(t([['ID', 'T']])).known, false);  // 내용 줄이 없으면 칸 수를 말하지 않는다
    assert.strictEqual(L.formCells({ kind: 'table', sheets: [{ name: 'S', rows: [['a'], ['b']], truncated: true }] }).known, false);
    assert.strictEqual(L.formCells({ kind: 'table', sheets: [{ name: 'S', rows: [], error: 'x' }] }).known, false);
    assert.strictEqual(L.formCells({ kind: 'md', text: '' }).known, false);
    assert.strictEqual(L.formCells(null).known, false);
    assert.strictEqual(L.formCells({ kind: 'table', sheets: [] }).known, false);
    // 이름·원본·부제
    assert.deepStrictEqual(L.docLabel('docs/ssot/SRS.md'), { name: '요구사항정의서', ver: '', ext: 'md', base: 'SRS.md' });
    assert.deepStrictEqual(L.docLabel('CTS 관리대장_v0.2.xlsx'), { name: 'CTS 관리대장', ver: '0.2', ext: 'xlsx', base: 'CTS 관리대장_v0.2.xlsx' });
    assert.strictEqual(L.formSubtitle('x/BW_Backlog List_v0.1.xlsx'), '요구사항정의서 v0.1 → 고객사 Backlog 양식(xlsx)');
    assert.strictEqual(L.formSubtitle('개발사양서_v0.3.xlsx'), '개발 Spec v0.3 → 고객사 개발사양서 양식(xlsx)');
    assert.strictEqual(L.formSubtitle('모르는 양식_v0.1.xlsx'), '고객사 모르는 양식 양식(xlsx) v0.1');  // 원본을 모르면 지어내지 않는다
    // 가장 최근 산출물이 xlsx 양식일 때만 결과 화면
    const d = (path, group) => ({ key: path, file: { path }, group });
    assert.strictEqual(L.latestFormXlsx([d('a.xlsx', 'form'), d('s.md', 'spec')]).key, 'a.xlsx');
    assert.strictEqual(L.latestFormXlsx([d('s.md', 'spec'), d('a.xlsx', 'form')]), null);
    assert.strictEqual(L.latestFormXlsx([d('a.pptx', 'form')]), null);
    assert.strictEqual(L.latestFormXlsx([]), null);
  },
  async dom_start_checks_and_blocked_cards() {
    const { kit } = makeKit({}, []);
    const ui = loadUI(kit);
    const p = ui.startChecksPanel();
    p.update({ id: 's1', canSend: true, startChecks: [{ id: 'sync', state: 'done' }, { id: 'version', state: 'pending' }] });
    assert.ok(!p.el.hidden && p.el.attrs['class'] === 'q startchecks');
    assert.deepStrictEqual(find(p.el, e => e.attrs['data-check']).map(e => e.attrs['data-check'] + ':' + e.attrs['class']), ['sync:crow ok', 'version:crow todo']);
    assert.ok(p.el.textContent.includes('시작 점검 · 자동') && p.el.textContent.includes('최신 내용 받기') && p.el.textContent.includes('끝남'));
    assert.strictEqual(find(p.el, e => e.tag === 'button').length, 0);  // 스스로 하는 줄이라 버튼이 없다(잘못됐을 때만 다시 하기)
    p.update({ id: 's1', canSend: true, startChecks: [{ id: 'sync', state: 'done' }, { id: 'version', state: 'fail' }] });
    assert.deepStrictEqual(find(p.el, e => e.tag === 'button').map(b => b.textContent), ['다시 시도하기']);
    p.update({ id: 's1', canSend: true, startChecks: [{ id: 'sync', state: 'unknown', reason: '원격이 없어' }, { id: 'version', state: 'fail', reason: '더 새 버전이 있어요(0.10.9)' }] });
    assert.deepStrictEqual(find(p.el, e => e.attrs['data-check']).map(e => e.attrs['data-check'] + ':' + e.attrs['class']), ['sync:crow unk', 'version:crow fail']);
    assert.ok(p.el.textContent.includes('확인 못 함') && p.el.textContent.includes('원격이 없어') && p.el.textContent.includes('다시 필요') && p.el.textContent.includes('더 새 버전이 있어요(0.10.9)'));
    p.update({ id: 's1', startChecks: [] }); assert.ok(p.el.hidden);
    p.destroy();
    // 검사 실패는 ✕ 막혔어요, 결과를 못 읽으면 ? 확인하지 못했어요, 통과·진행 중에는 둘 다 없다
    const card = checks => ui.prCard({ flowPr: { number: 6, state: 'OPEN', title: 't', checks } });
    const fail = card('fail'), unk = card('none');
    assert.ok(fail.attrs['class'].includes('blocked') && fail.textContent.includes('✕ 막힘') && !fail.textContent.includes('? 확인 못 함'));
    assert.ok(unk.attrs['class'].includes('unsure') && unk.textContent.includes('? 확인 못 함') && unk.textContent.includes('통과도 실패도 아니에요'));
    for (const c of ['pass', 'pending']) { const ok = card(c); assert.ok(!/blocked|unsure/.test(ok.attrs['class']) && !ok.textContent.includes('✕ 막힘') && !ok.textContent.includes('? 확인 못 함'), c); }
  },
  api_notice_words_and_times() {
    const A = require(path.join(dir, 'api-notice.js'));
    const now = new Date(2026, 10, 10, 9, 0).getTime(), sec = ms => Math.floor(ms / 1000);
    const at = new Date(2026, 10, 10, 15, 5).getTime(), later = new Date(2026, 10, 12, 8, 30).getTime();
    assert.strictEqual(A.clockText(sec(at), now), '오늘 15:05');
    assert.strictEqual(A.clockText(sec(later), now), '11월 12일 08:30');
    assert.strictEqual(A.clockText(null, now), '');
    const idle = { status: 'idle' };
    let n = A.notice(Object.assign({ apiIssue: { kind: 'auth', status: 401, error: 'authentication_failed', raw: 'Invalid API key · Fix external API key' } }, idle), now);
    assert.strictEqual(n.kind, 'auth'); assert.strictEqual(n.sideTone, 'err');
    assert.ok(n.title.includes('로그인이 풀렸어') && n.body.includes('/login') && n.side.includes('로그인'));
    assert.ok(n.raw.includes('Invalid API key') && n.raw.includes('상태 401'));
    n = A.notice(Object.assign({ apiIssue: { kind: 'model', status: 404 } }, idle), now);
    assert.ok(n.title.includes('모델') && n.sideTone === 'err');
    n = A.notice(Object.assign({ apiIssue: { kind: 'other', status: 500, raw: 'boom' } }, idle), now);
    assert.ok(n.title.includes('오류') && n.raw.includes('boom'));
    // 모르는 종류·빈 원문도 성공으로 치지 않는다
    for (const k of ['unknown', 'weird']) {
      n = A.notice(Object.assign({ apiIssue: { kind: k } }, idle), now);
      assert.strictEqual(n.kind, 'unknown'); assert.ok(n.title.includes('알 수 없는 오류') && n.raw === '(원문 없음)' && n.sideTone === 'err');
    }
    // 재시도: 일하는 중이에요에만, n/max 와 다음 시도 초
    const retry = { kind: 'retry', attempt: 3, max: 10, delayMs: 2060 };
    n = A.notice({ status: 'running', apiIssue: retry }, now);
    assert.ok(n.title.includes('다시 시도하는 중 3/10') && n.body.includes('3초 뒤') && n.sideTone === '');
    assert.strictEqual(A.notice({ status: 'idle', apiIssue: retry }, now), null);
    // 한도: 걸리면 풀리는 시각(현지), 경고면 미리 알림, 지난 시각이면 없음
    n = A.notice({ status: 'idle', rateLimit: { status: 'rejected', type: 'five_hour', resetsAt: sec(at) } }, now);
    assert.ok(n.kind === 'limit' && n.body.includes('오늘 15:05') && n.side.includes('오늘 15:05') && n.sideTone === 'err');
    n = A.notice({ status: 'idle', apiIssue: { kind: 'limit', status: 429 } }, now);
    assert.ok(n.kind === 'limit' && n.body.includes('확인하지 못했어요'));
    n = A.notice({ status: 'running', rateLimit: { status: 'allowed_warning', type: 'seven_day', utilization: 0.99, resetsAt: sec(later) } }, now);
    assert.ok(n.kind === 'limit_warn' && n.tone === 'warn' && n.body.includes('7일 사용량이 99%') && n.body.includes('11월 12일 08:30') && n.side === '');
    assert.strictEqual(A.notice({ status: 'idle', rateLimit: { status: 'allowed_warning', resetsAt: sec(now) - 60 } }, now), null);
    n = A.notice({ status: 'idle', rateLimit: { status: 'mystery' } }, now);
    assert.ok(n.kind === 'limit_unknown' && n.body.includes('mystery'));
    assert.strictEqual(A.notice({ status: 'idle' }, now), null);
  },
  notice_logic_bubble_dismiss_verbs_and_limits() {
    const N = require(path.join(dir, 'notice-logic.js'));
    const items = [{ id: 'req:a' }, { id: 'blk:s:blocked:1' }, { id: 'api:s:1' }];
    assert.strictEqual(N.pickBubble(items, {}).id, 'req:a');  // 급한 순서(목록 순서) 첫 건
    assert.strictEqual(N.pickBubble(items, { 'req:a': true }).id, 'blk:s:blocked:1');  // 닫은 건 건너뛴다
    assert.strictEqual(N.pickBubble(items, { 'req:a': true, 'blk:s:blocked:1': true, 'api:s:1': true }), null);
    assert.strictEqual(N.pickBubble([], {}), null);
    // 알림 종류 → 역할 색 · 이름표 · 아이콘(말풍선·팝업·배지가 같이 쓴다). 답을 기다림 = 알림, 승인·계획 = 경고, 막힘·검사 실패·API 오류 = 오류, 확인 못 함 = 보라, 머지됨 = 성공, 새 판 = 새 소식
    const tones = k => N.kindMeta(k).tone;
    assert.deepStrictEqual(['question', 'elicit', 'req', 'turn'].map(tones), ['ask', 'ask', 'ask', 'ask']);
    assert.deepStrictEqual(['perm', 'plan'].map(tones), ['warn', 'warn']);
    assert.deepStrictEqual(['fix', 'blocked', 'api'].map(tones), ['err', 'err', 'err']);
    assert.deepStrictEqual(['cannot', 'merged', 'ver'].map(tones), ['unk', 'ok', 'info']);
    assert.deepStrictEqual(N.kindMeta('zzz'), { tone: 'info', word: '알림', icon: 'bell' });  // 모르는 종류에 급한 색을 지어내지 않는다
    assert.deepStrictEqual(N.kindMeta('toString'), N.kindMeta('zzz'));  // 물려받은 이름에 속지 않는다
    ['question', 'elicit', 'req', 'turn', 'perm', 'plan', 'fix', 'blocked', 'api', 'cannot', 'merged', 'ver'].forEach(k => { const m = N.kindMeta(k); assert.ok(m.word && m.icon && !/답을 기다리는 일/.test(m.word), k); });  // 색만으로 전하지 않게 이름표·아이콘이 늘 있다
    assert.strictEqual(N.bubbleLine({ kind: 'perm', text: '권한 일 · 파일 만들기' }, 3), '승인 요청 · 권한 일 · 파일 만들기 외 2건');
    assert.strictEqual(N.bubbleLine({ kind: 'turn', text: '질문 일' }, 1), '답 기다림 · 질문 일');
    assert.strictEqual(N.bubbleLine({ kind: 'ver', text: '' }, 1), '새 버전');
    assert.strictEqual(N.bubbleLine(null, 3), '');
    assert.strictEqual(N.apiLine('auth'), '로그인이 풀렸어요');
    assert.strictEqual(N.apiLine('mystery'), '알 수 없는 오류예요');  // 모르는 오류를 아는 오류로 뭉개지 않는다
    // 허락 단추 색: 지우는 일만 위험(빨강), 그 밖은 승인(초록)
    assert.strictEqual(N.allowRole({ toolInput: { command: 'touch a' } }), 'ok');
    assert.strictEqual(N.allowRole({ risk: 'irreversible', toolInput: { command: 'rm -rf x' } }), 'err');
    assert.strictEqual(N.allowRole({ risk: 'irreversible', toolInput: { command: 'git push origin main' } }), 'ok');
    // 더는 없는 알림의 닫은 표시는 잊어 같은 일이 다시 생기면 다시 뜨고, 화면 따라 있다 없다 하는 알림(ver·merged)은 지우지 않는다
    assert.deepStrictEqual(N.pruneDismissed({ 'req:a': true, 'req:gone': true, 'ver:1': true, 'merged:s': true }, items), { 'req:a': true, 'ver:1': true, 'merged:s': true });
    // 승인 단추 말: 기본 / 지우기 / 올리기 (승인 화면과 같다)
    assert.deepStrictEqual(N.permVerbs({ toolInput: { command: 'touch a' } }), ['이번만 허락하기', '하지 않기']);
    assert.deepStrictEqual(N.permVerbs({ risk: 'irreversible', toolInput: { command: 'rm -rf x' } }), ['이번만 지우기', '지우지 않기']);
    assert.deepStrictEqual(N.permVerbs({ risk: 'irreversible', toolInput: { command: 'git push origin main' } }), ['이번만 올리기', '올리지 않기']);
    assert.strictEqual(N.canAllowSession({ risk: 'irreversible' }), false);
    assert.strictEqual(N.canAllowSession({ permissionSuggestions: [] }), false);
    assert.strictEqual(N.canAllowSession({ toolInput: {} }), true);
    assert.strictEqual(N.isInstantQuestion([{ question: 'q', options: [{ label: 'a' }] }]), true);
    assert.strictEqual(N.isInstantQuestion([{ question: 'q', multiSelect: true, options: [{ label: 'a' }] }]), false);
    assert.strictEqual(N.isInstantQuestion([{ question: 'q', options: [{ label: 'a' }] }, { question: 'r', options: [{ label: 'b' }] }]), false);
    // 한도: 값이 없으면 "알 수 없음" — 0% 로 꾸미지 않는다
    const now = new Date(2026, 10, 10, 9, 0).getTime(), sec = ms => Math.floor(ms / 1000);
    const at = sec(new Date(2026, 10, 10, 15, 5).getTime()), later = sec(new Date(2026, 10, 12, 8, 30).getTime());
    let v = N.limitView([], now, false);
    assert.ok(v.unknown && v.text === '한도 확인 못 함' && !v.text.includes('%') && v.title.includes('0% 라는 뜻이 아니에요'));
    assert.ok(N.limitView(undefined, now, true).title.includes('읽지 못했어요'));
    // 값이 있으면 종류별로: 쓴 비율 · 풀리는 시각, 경고·참은 모양(⚠ ✕)이 붙는다
    v = N.limitView([{ type: 'five_hour', status: 'allowed', utilization: 0.42, resetsAt: at, t: sec(now) - 60 },
      { type: 'seven_day', status: 'allowed_warning', utilization: 0.91, resetsAt: later, t: sec(now) - 3600 }], now);
    assert.ok(!v.unknown && v.chips.length === 2);
    assert.strictEqual(v.chips[0].text, '5시간 42% · 15:05'); assert.strictEqual(v.chips[0].tone, ''); assert.strictEqual(v.chips[0].stale, false);
    assert.strictEqual(v.chips[1].text, '⚠ 주간 91% · 11월 12일 08:30'); assert.strictEqual(v.chips[1].tone, 'warn');
    assert.ok(v.chips[1].stale && v.chips[1].title.includes('오래된 값') && v.chips[0].title.includes('08:59 에 받은 값'));
    v = N.limitView([{ type: 'five_hour', status: 'rejected', utilization: 1, resetsAt: at, t: sec(now) }], now);
    assert.ok(v.chips[0].tone === 'err' && v.chips[0].text.startsWith('✕ ') && v.chips[0].title.includes('한도가 찼어'));
    // 쓴 비율을 안 알려 준 값은 ? — 퍼센트를 지어내지 않는다
    v = N.limitView([{ type: 'five_hour', status: 'allowed', utilization: null, resetsAt: at, t: sec(now) }], now);
    assert.strictEqual(v.chips[0].text, '5시간 ? · 15:05'); assert.ok(v.chips[0].title.includes('알려 주지 않았어요') && !/\d%/.test(v.text));
    v = N.limitView([{ type: 'five_hour', status: 'mystery', utilization: 0.1, resetsAt: at, t: sec(now) }], now);
    assert.ok(v.chips[0].tone === 'unk' && v.chips[0].title.includes('상태를 몰라요(mystery)'));
    // 풀릴 시각이 지난 값은 지금 쓴 비율이 아니라서 버린다(그것뿐이면 알 수 없음)
    assert.ok(N.limitView([{ type: 'five_hour', status: 'allowed', utilization: 0.9, resetsAt: sec(now) - 60, t: sec(now) - 7200 }], now).unknown);
    // 단위 방어: 0~1 은 비율, 1 초과 100 이하는 이미 퍼센트, 그 밖(음수·100 초과·숫자 아님)은 ?
    const one = u => N.limitView([{ type: 'five_hour', status: 'allowed', utilization: u, resetsAt: at, t: sec(now) }], now).chips[0].text;
    assert.strictEqual(one(0), '5시간 0% · 15:05'); assert.strictEqual(one(1), '5시간 100% · 15:05'); assert.strictEqual(one(42), '5시간 42% · 15:05'); assert.strictEqual(one(100), '5시간 100% · 15:05');
    for (const bad of [-0.1, 100.5, 250, 'x', true, NaN, Infinity]) assert.strictEqual(one(bad), '5시간 ? · 15:05', String(bad));
    // 빈 status 는 managed.py 처럼 allowed
    v = N.limitView([{ type: 'five_hour', status: '', utilization: 0.5, resetsAt: at, t: sec(now) }], now);
    assert.ok(v.chips[0].tone === '' && v.chips[0].title.includes('여유 있어') && v.chips[0].text === '5시간 50% · 15:05');
    // 닫은 알림 표시가 100개를 넘으면 최근 것을 남긴다(저장 때 slice(-100) 과 같다)
    const many = {}; for (let i = 0; i < 120; i++) many['ver:' + i] = true;
    const kept = Object.keys(N.pruneDismissed(many, []));
    assert.strictEqual(kept.length, 100); assert.strictEqual(kept[0], 'ver:20'); assert.strictEqual(kept[99], 'ver:119');
    // 팝업에서 다 보여 줄 수 있는 승인만 빠른 허락 단추를 둔다
    assert.strictEqual(N.fitsPopup({ toolName: 'Bash', toolInput: { command: 'touch a' } }), true);
    assert.strictEqual(N.fitsPopup({ toolName: 'Bash', toolInput: { command: 'x'.repeat(600) } }), true);
    for (const r of [{ toolName: 'Bash', toolInput: { command: 'x'.repeat(601) } }, { toolName: 'Bash', toolInput: { command: 'a', dangerouslyDisableSandbox: true } },
      { toolName: 'Bash', toolInput: { command: 'a', run_in_background: true } }, { toolName: 'Write', toolInput: { file_path: 'a', content: 'b' } }, { toolName: 'Edit', toolInput: { file_path: 'a' } },
      { toolName: 'ExitPlanMode', toolInput: { plan: 'p' } }, { toolName: 'Bash', mcp: { server: 's' }, toolInput: { command: 'a' } }, { toolName: 'Bash', toolInput: {} }, null]) {
      assert.strictEqual(N.fitsPopup(r), false, JSON.stringify(r));
    }
  },
  notify_events_compare_previous_and_next() {
    const on = { turn: true, blocked: true, done: true }, off = { turn: false, blocked: false, done: false };
    const base = { id: 's1', title: '구매오더', group: 'idle', pendingRequestIds: [], lastBlock: null };
    const ev = (prev, next, cfg, opts) => L.notifyEvents(prev, next, cfg || on, Object.assign({ visible: false, name: '구매오더', reqKind: r => (r === 'q1' ? 'question' : 'permission') }, opts));
    assert.deepStrictEqual(ev(undefined, Object.assign({}, base, { group: 'todo' })), []);  // 비교 기준이 없으면(첫 목록) 무알림
    // todo 로 새로 들어옴 / 새 요청(질문·승인) — 각각 한 번, 끈 스위치와 보이는 탭은 무알림
    let e = ev(base, Object.assign({}, base, { group: 'todo' }));
    assert.strictEqual(e.length, 1); assert.strictEqual(e[0].kind, 'turn'); assert.strictEqual(e[0].title, '답 기다림 · 구매오더');
    assert.strictEqual(e[0].body, '다음 단계'); assert.strictEqual(e[0].path, '/s/s1');
    e = ev(base, Object.assign({}, base, { group: 'todo', pendingRequestIds: ['q1'] }));
    assert.strictEqual(e.length, 1); assert.strictEqual(e[0].body, '질문'); assert.strictEqual(e[0].path, '/r/q1'); assert.ok(e[0].tag.includes('s1') && e[0].tag.includes('q1'));
    e = ev(Object.assign({}, base, { group: 'todo', pendingRequestIds: ['q1'] }), Object.assign({}, base, { group: 'todo', pendingRequestIds: ['q1', 'a2'] }));
    assert.strictEqual(e.length, 1); assert.strictEqual(e[0].body, '승인'); assert.strictEqual(e[0].path, '/r/a2');
    assert.deepStrictEqual(ev(Object.assign({}, base, { group: 'todo' }), Object.assign({}, base, { group: 'todo' })), []);  // 그대로면 다시 보내지 않는다
    assert.deepStrictEqual(ev(base, Object.assign({}, base, { group: 'todo' }), off), []);
    assert.deepStrictEqual(ev(base, Object.assign({}, base, { group: 'todo' }), on, { visible: true }), []);
    // 새 block: 시각이 직전보다 새로울 때만. cannot_check 는 다른 제목
    const b1 = Object.assign({}, base, { lastBlock: { t: 10, kind: 'blocked' } });
    e = ev(base, b1); assert.strictEqual(e.length, 1); assert.strictEqual(e[0].title, '막힘 · 구매오더'); assert.strictEqual(e[0].path, '/s/s1');
    assert.deepStrictEqual(ev(b1, Object.assign({}, b1)), []);
    e = ev(b1, Object.assign({}, base, { lastBlock: { t: 11, kind: 'cannot_check' } })); assert.strictEqual(e[0].title, '확인 못 함 · 구매오더');
    assert.deepStrictEqual(ev(base, b1, { turn: true, blocked: false, done: true }), []);
    // running -> idle 은 끝났어요 한 번. running -> todo 는 답을 기다리는 일가 대신 나가 겹치지 않는다
    const run = Object.assign({}, base, { group: 'running' });
    e = ev(run, base); assert.strictEqual(e.length, 1); assert.strictEqual(e[0].title, 'AI가 끝냈어요 · 구매오더');
    e = ev(run, Object.assign({}, base, { group: 'todo' })); assert.deepStrictEqual(e.map(x => x.kind), ['turn']);
    e = ev(run, Object.assign({}, base, { group: 'todo' }), { turn: false, blocked: false, done: true }); assert.deepStrictEqual(e.map(x => x.kind), ['done']);
    assert.deepStrictEqual(ev(base, run), []);  // 시작은 알리지 않는다
  },
  attach_textarea_keys() {
    // 이어서 요청 칸: 여러 줄 textarea. Enter 보내기, Shift+Enter 줄바꿈, 한글 조합 중 Enter 는 안 보냄, 자동완성 목록이 열려 있으면 안 보냄
    delete require.cache[require.resolve(path.join(dir, 'attach.js'))];
    require(path.join(dir, 'ui.js')); const A = require(path.join(dir, 'attach.js'));
    let sent = 0, blocked = false, typed = null;
    const c = A.composer(h, { id: 'follow', placeholder: '예', onInput: v => { typed = v; }, onSend: () => { sent++; }, isBlocked: () => blocked });
    assert.strictEqual(c.field.tag, 'textarea'); assert.strictEqual(c.field.attrs.id, 'follow'); assert.strictEqual(c.field.attrs.rows, '1');
    assert.ok(c.field.className.includes('comp-in'));  // 한 줄 칸과 같은 글꼴·자리를 쓰는 클래스
    const key = (o) => { let prevented = false; (c.field.listeners.keydown || []).forEach(f => f(Object.assign({ key: 'Enter', keyCode: 13, preventDefault() { prevented = true; } }, o))); return prevented; };
    assert.strictEqual(key({}), true); assert.strictEqual(sent, 1);
    assert.strictEqual(key({ shiftKey: true }), false); assert.strictEqual(sent, 1);          // 줄바꿈은 브라우저가 한다
    assert.strictEqual(key({ isComposing: true }), false); assert.strictEqual(key({ keyCode: 229 }), false); assert.strictEqual(sent, 1);
    assert.strictEqual(key({ key: 'a' }), false); assert.strictEqual(sent, 1);
    blocked = true; assert.strictEqual(key({}), false); assert.strictEqual(sent, 1); blocked = false;
    (c.field.listeners.input || []).forEach(f => f({ target: { value: '한 줄\n두 줄' } })); assert.strictEqual(typed, '한 줄\n두 줄');
    assert.ok(A.enterSends({ key: 'Enter' }) && !A.enterSends({ key: 'Enter', shiftKey: true }) && !A.enterSends({ key: 'Enter', isComposing: true }));
  },
  attach_plain_option_for_new_task_field() {
    // 새 작업 입력칸(#1038): 같은 composer 를 쓰되 Enter 는 줄바꿈(보내지 않음)이고 높이는 바깥 CSS 가 정한다. 칸 모양은 cls·rows 로 고른다.
    delete require.cache[require.resolve(path.join(dir, 'attach.js'))];
    require(path.join(dir, 'ui.js')); const A = require(path.join(dir, 'attach.js'));
    window.FileReader = function () { this.readAsDataURL = (f) => { this.result = 'data:' + f.type + ';base64,QUJD'; setTimeout(() => this.onload(), 0); }; };
    let sent = 0, typed = null;
    const c = A.composer(h, { id: 'brief', cls: 'textarea', rows: '3', plain: true, placeholder: '', onInput: v => { typed = v; }, onSend() { sent++; } });
    assert.strictEqual(c.field.attrs.id, 'brief'); assert.strictEqual(c.field.attrs.rows, '3'); assert.ok(c.field.className.includes('textarea') && !c.field.className.includes('comp-in'));
    let prevented = false;
    (c.field.listeners.keydown || []).forEach(f => f({ key: 'Enter', keyCode: 13, preventDefault() { prevented = true; } }));
    assert.strictEqual(prevented, false); assert.strictEqual(sent, 0);
    assert.ok(!c.field.style || !c.field.style.height);  // 높이를 자동으로 바꾸지 않는다
    (c.field.listeners.input || []).forEach(f => f({ target: { value: '한 줄\n두 줄' } })); assert.strictEqual(typed, '한 줄\n두 줄');
    // 다시 그릴 때 첨부·글·안내가 새 칸으로 이어진다(keep/restore)
    c.add([{ name: '화면.png', type: 'image/png', size: 10 }, { name: 'a.docx', type: 'application/x', size: 10 }]);
    const kept = c.keep(), note = c.keptNote();
    assert.ok(note.includes('a.docx'));
    const d = A.composer(h, { id: 'brief', cls: 'textarea', rows: '3', plain: true, placeholder: '' });
    d.restore(kept, '이어진 글', note);
    assert.strictEqual(d.field.value, '이어진 글'); assert.strictEqual(d.count(), 1); assert.ok(d.chips.hidden === false);
    return tick().then(() => { assert.deepStrictEqual(d.payload().map(a => a.name), ['화면.png']); assert.ok(!d.busy()); });  // 읽던 첨부는 같은 객체에 채워진다
  },
  attach_chips_limits_and_remove() {
    delete require.cache[require.resolve(path.join(dir, 'attach.js'))];
    require(path.join(dir, 'ui.js')); const A = require(path.join(dir, 'attach.js'));
    window.FileReader = function () { this.readAsDataURL = (f) => { this.result = 'data:' + f.type + ';base64,QUJD'; setTimeout(() => this.onload(), 0); }; };
    const c = A.composer(h, { id: 'f', placeholder: '', onSend() {} });
    const chips = () => find(c.chips, e => e.className === 'attach-chip');
    const note = () => find(c.chips, e => e.className === 'attach-note').map(e => e.textContent).join('|');
    const png = (n, size) => ({ name: n, type: 'image/png', size: size || 1000 }), pdf = (n, size) => ({ name: n, type: 'application/pdf', size: size || 1000 });
    assert.strictEqual(c.chips.hidden, true);
    c.add([png('화면.png'), pdf('계약서.pdf')]);
    assert.strictEqual(chips().length, 2); assert.strictEqual(c.chips.hidden, false); assert.ok(c.busy());
    return tick().then(() => {
      assert.ok(!c.busy());
      assert.deepStrictEqual(c.payload().map(a => [a.name, a.media_type, a.data]), [['화면.png', 'image/png', 'QUJD'], ['계약서.pdf', 'application/pdf', 'QUJD']]);
      assert.ok(find(c.chips, e => e.tag === 'img' && e.attrs.src.startsWith('data:image/png')).length === 1);  // 이미지는 작은 그림
      assert.ok(chips()[1].textContent.includes('계약서.pdf') && chips()[1].textContent.includes('PDF'));      // PDF 는 이름
      // 형식 밖·큰 것·빈 것은 조용히 버리지 않고 한 줄로 알린다
      c.add([{ name: 'a.docx', type: 'application/vnd.openxmlformats', size: 10 }]);
      assert.ok(note().includes('a.docx') && note().includes('PDF')); assert.strictEqual(chips().length, 2);
      c.add([png('big.png', 6 * 1024 * 1024)]); assert.ok(note().includes('5MB')); assert.strictEqual(chips().length, 2);
      c.add([pdf('big.pdf', 21 * 1024 * 1024)]); assert.ok(note().includes('20MB'));
      c.add([png('a.png'), png('b.png'), png('c.png'), png('d.png')]);  // 2 + 3 = 5개까지, 하나는 개수 초과
      assert.strictEqual(chips().length, 5); assert.ok(note().includes('5개'));
      // 빼기(×)
      const x = find(chips()[0], e => e.tag === 'button')[0]; assert.ok(x.attrs['aria-label'].includes('화면.png'));
      x.click(); assert.strictEqual(chips().length, 4); assert.ok(!c.meta().some(m => m.name === '화면.png'));
      // 서버 대화 기록의 첨부(이름·형식·크기)는 빼기 없이 보인다
      const row = A.chatChips(h, [{ name: '화면.png', type: 'image/png', size: 2048 }, { name: '계약서.pdf', type: 'application/pdf', size: 1 }]);
      assert.strictEqual(find(row, e => e.tag === 'button').length, 0); assert.ok(row.textContent.includes('계약서.pdf'));
      assert.strictEqual(A.chatChips(h, []), null);
      // 터미널에서 연 세션은 단추를 감추고 붙이지 않는다
      c.setEnabled(false); assert.strictEqual(c.pick.hidden, true); assert.strictEqual(chips().length, 0);
      c.add([png('x.png')]); assert.strictEqual(chips().length, 0); assert.ok(note().includes('터미널'));
      c.reset(); assert.strictEqual(c.field.value, '');
    });
  },
  attach_paste_drop_and_file_button() {
    delete require.cache[require.resolve(path.join(dir, 'attach.js'))];
    require(path.join(dir, 'ui.js')); const A = require(path.join(dir, 'attach.js'));
    window.FileReader = function () { this.readAsDataURL = (f) => { this.result = 'data:' + f.type + ';base64,QUJD'; setTimeout(() => this.onload(), 0); }; };
    const c = A.composer(h, { id: 'f', placeholder: '', onSend() {} });
    const fire = (el, name, ev) => { let prevented = false; (el.listeners[name] || []).forEach(f => f(Object.assign({ preventDefault() { prevented = true; } }, ev))); return prevented; };
    const file = (n, t) => ({ name: n, type: t, size: 500 });
    // 글 붙여 넣기는 그대로 두고, 파일이 든 붙여 넣기만 가로챈다
    assert.strictEqual(fire(c.field, 'paste', { clipboardData: { files: [], items: [] } }), false); assert.strictEqual(c.count(), 0);
    assert.strictEqual(fire(c.field, 'paste', { clipboardData: { files: [file('붙인.png', 'image/png')] } }), true); assert.strictEqual(c.count(), 1);
    // 끌어 놓기
    const zone = h('div'); c.bindDrop(zone);
    assert.strictEqual(fire(zone, 'drop', { dataTransfer: { files: [] } }), false);
    assert.strictEqual(fire(zone, 'drop', { dataTransfer: { files: [file('a.pdf', 'application/pdf')] } }), true); assert.strictEqual(c.count(), 2);
    assert.strictEqual(fire(zone, 'dragover', { dataTransfer: { types: ['Files'] } }), true);
    // 파일 고르기 단추: 숨은 input 을 누르고, 고른 파일을 붙인다
    const btn = find(c.pick, e => e.tag === 'button')[0], input = find(c.pick, e => e.tag === 'input')[0];
    assert.strictEqual(input.attrs.type, 'file'); assert.ok(input.attrs.accept.includes('application/pdf') && input.attrs.accept.includes('image/webp'));
    let clicked = 0; input.listeners.click = [() => { clicked++; }]; btn.click(); assert.strictEqual(clicked, 1);
    fire(input, 'change', { target: { files: [file('b.webp', 'image/webp')], value: 'x' } }); assert.strictEqual(c.count(), 3);
    assert.strictEqual(A.typeOf({ name: 'scan.PDF', type: '' }), 'application/pdf');  // 형식이 비어 오면 확장자로
    return tick();
  },
  async dom_post_parity_round2() {
    // 데모 대 실제 렌더링 맞추기 2회차(2026-12-01): Cozy Office 에서 데이터 조건 때문에 데모와 다른 부품이 그려지던 분기
    window.BH = { getTheme: () => 'post' };
    const plain = [{ id: 'write', name: '쓰기', short: '쓰기', state: 'now' }, { id: 'deliver', name: '푸시하고 PR 만들기', short: '푸시하기', state: 'wait' },
      { id: 'merge', name: '승인받고 머지 기다리기', short: '승인·머지', state: 'wait' }];
    // ① 플로우 없는 세션: 900px 넘는 일 고르기 격자 대신 갈래 세션과 같은 다음 단계 칸. [일 고르기] 로 격자를 펼친다
    const { kit } = makeKit({ 'GET /api/flows': { flows: [{ id: 'srs', name: '요구사항', steps: [], exposure: { visible: true } }] } });
    const panel = loadUI(kit).flowPanel({ compact: true });
    panel.update({ id: 's1', cwd: '/w', status: 'idle', canSend: true, plainSteps: plain }); await tick(); await tick();
    const box = find(panel.el, e => e.attrs['data-plain-next'])[0];
    assert.ok(box && box.attrs['class'] === 'nextstep ask' && box.textContent.includes('답 기다림') && box.textContent.includes('지금 할 일 · 쓰기'), box && box.textContent);
    assert.strictEqual(find(panel.el, e => e.attrs['data-flow']).length, 0);
    const pick = find(panel.el, e => e.attrs['data-plain-pick'])[0];
    assert.strictEqual(pick.attrs['aria-expanded'], 'false');
    pick.click(); await tick(); await tick();
    assert.deepStrictEqual(find(panel.el, e => e.attrs['data-flow']).map(e => e.attrs['data-flow']), ['srs']);
    assert.strictEqual(find(panel.el, e => e.attrs['data-plain-pick'])[0].attrs['aria-expanded'], 'true');
    panel.update({ id: 's1', cwd: '/w', status: 'running', canSend: true, plainSteps: plain.map(x => Object.assign({}, x, { state: 'done' })) });
    const box2 = find(panel.el, e => e.attrs['data-plain-next'])[0];
    assert.ok(box2.textContent.includes('다음 단계 · AI 가 끝나면') && box2.textContent.includes('이 일은 끝났어요'));
    panel.destroy();
    // ② 정보 줄: 단계 · AI 진행 칸을 결재란의 기본 세 칸으로(갈래 세션은 그대로)
    delete require.cache[require.resolve(path.join(dir, 'post-logic.js'))];
    const PLm = require(path.join(dir, 'post-logic.js'));
    const cells = [{ id: 'step', label: '단계', tone: '', value: '정해진 플로우 없음' }, { id: 'issue', label: '작업 기록', tone: '', value: '이슈 #994' }];
    assert.deepStrictEqual(PLm.plainCells(cells, { plainSteps: plain }, L).map(c => [c.id, c.value]), [['step', '쓰기'], ['issue', '이슈 #994'], ['progress', '0%']]);
    const fin = PLm.plainCells(cells, { plainSteps: plain.map(x => Object.assign({}, x, { state: 'done' })) }, L);
    assert.deepStrictEqual(fin.map(c => [c.id, c.value]), [['step', '3 / 3 끝'], ['issue', '이슈 #994']]);
    assert.strictEqual(PLm.plainCells(cells, { plainSteps: plain.map(x => Object.assign({}, x, { state: 'wait' })) }, L)[0].value, '–');  // 다 대기면 지어내지 않는다
    const unk = PLm.plainCells(cells, { plainSteps: [Object.assign({}, plain[0], { state: 'done' }), Object.assign({}, plain[1], { state: 'done' }), Object.assign({}, plain[2], { state: 'unknown' })] }, L);
    assert.deepStrictEqual([unk[0].value, unk[0].tone, unk[2].value], ['확인 못 함', 'u', '확인 못 함']);
    assert.strictEqual(PLm.plainCells(cells, { flowId: 'srs', plainSteps: plain }, L), cells);
    // ③ 홈 아래 칸: 지운 폴더(서버 403)는 확인 못 함 카드로 그리지 않고 뺀다. 못 읽은 폴더 줄은 고칠 PR 카드 안 한 줄(카드가 둘로 갈라지지 않는다)
    const gone = Object.assign(new Error('고른 작업 폴더가 아니에요.'), { status: 403 });
    const mine = { state: 'ok', items: [{ number: 5, title: '고칠 것', url: 'https://github.com/o/r/pull/5', checks: 'fail' }] };
    const hs = [{ id: 'a', cwd: '/gone', repo: '' }, { id: 'b', cwd: '/p1', repo: 'r1' }, { id: 'c', cwd: '/p2', repo: 'r2' }];
    const byCwd = (ok1, ok2) => (b, url) => url.includes('gone') ? Promise.reject(gone) : url.includes('p1') ? ok1 : ok2;
    const { kit: hk } = makeKit({ 'GET /api/my-prs': byCwd(mine, { state: 'unknown', reason: 'gh 로그인 안 됨' }), 'GET /api/flows': byCwd({ flows: [] }, { flows: [] }) }, hs);
    const HK = loadUI(hk).homeKit, fixBox = h('div'), projBox = h('div');
    HK.fixCard(fixBox); HK.projectCard(projBox);
    for (let i = 0; i < 6; i++) await tick();
    const cards = find(fixBox, e => (e.attrs['class'] || '').split(' ').indexOf('fixpr') >= 0);
    assert.deepStrictEqual(cards.map(c => c.attrs['data-fix-pr']), ['5']);
    assert.ok(cards[0].textContent.includes('확인 못 함 · p2: gh 로그인 안 됨') && !fixBox.textContent.includes('gone') && !fixBox.textContent.includes('고른 작업 폴더'), fixBox.textContent);
    assert.strictEqual(find(projBox, e => e.attrs['data-project-card'] === 'unknown').length, 0);
    // ④ 파이프라인: 요구사항이 없는 저장소뿐이어도 다섯 칸 판은 그대로(칸만 빈다), 그 저장소는 「넣지 않은 폴더」 에 다시 적지 않는다
    delete require.cache[require.resolve(path.join(dir, 'post-pipeline.js'))];
    const PPm = require(path.join(dir, 'post-pipeline.js'));
    const pSess = [{ id: 'p', cwd: '/r1', updatedAt: 2 }, { id: 'q', cwd: '/r2', updatedAt: 1 }];
    const { kit: pk } = makeKit({ 'GET /api/folders/last': {}, 'GET /api/pipeline': (b, url) => ({ state: 'no', repo: url.includes('r1') ? { key: 'k1', name: 'r1' } : { key: 'k2', name: 'r2' } }) });
    const proot = h('div');
    const pv = PPm.create(Object.assign({}, pk, { L: L, PL: { stateOf: () => 'idle' }, sessions: () => pSess, home: () => '/r1' })).view(proot);
    for (let i = 0; i < 6; i++) await tick();
    const board = find(proot, e => (e.attrs['class'] || '').includes('po-pl-none'))[0];
    assert.ok(board && board.attrs['data-repo'] === 'r1' && find(board, e => e.attrs['data-lane']).length === 5, proot.textContent);
    assert.ok(!proot.textContent.includes('보일 요구사항이 없어요') && proot.textContent.includes('파이프라인에 넣지 않은 폴더 1곳') && proot.textContent.includes('r2 · '));
    pv.destroy();
    delete window.BH;
  }
};

(async () => {
  const name = process.argv[3];
  assert.ok(cases[name], '없는 시험 ' + name);
  await cases[name]();
  process.exit(0);  // 홈의 1분 타이머(setInterval)가 node 를 붙잡아 두지 않게
})().catch(e => { console.error(e && e.stack || e); process.exit(1); });
"""

CASES = re.findall(r"^  (?:async )?(\w+)\(\) \{", _RUNNER[_RUNNER.index("const cases = {"):], flags=re.M)


@pytest.fixture(scope="module")
def runner(tmp_path_factory):
    path = tmp_path_factory.mktemp("ui") / "run_ui.js"
    path.write_text(_RUNNER, encoding="utf-8")
    return path


@pytest.mark.skipif(not NODE, reason="node 없음")
@pytest.mark.parametrize("case", CASES)
def test_ui_logic_and_dom(runner, case):
    out = subprocess.run([NODE, str(runner), str(STATIC), case], capture_output=True, text=True, encoding="utf-8")
    assert out.returncode == 0, out.stderr


def test_all_cases_found():
    assert len(CASES) >= 14, CASES


@pytest.mark.skipif(not NODE, reason="node 없음")
@pytest.mark.parametrize("js", JS_FILES, ids=lambda p: p.name)
def test_node_check_every_static_js(js):
    out = subprocess.run([NODE, "--check", str(js)], capture_output=True, text=True, encoding="utf-8")
    assert out.returncode == 0, out.stderr


def test_index_loads_modules_before_app():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    order = [html.index(f'src="/{n}"') for n in ("md.js", "flow-logic.js", "flow-ui.js", "app.js")]
    assert order == sorted(order)


def test_static_js_rules():
    for js in JS_FILES:
        text = js.read_text(encoding="utf-8")
        assert "innerHTML" not in text.replace("innerHTML 을", "") or js.name == "md.js", js.name
        assert not re.search(r"catch\s*\([^)]*\)\s*\{\s*\}", text), f"빈 catch: {js.name}"
        assert not re.search(r"\.then\(\s*null\s*,\s*function\s*\([^)]*\)\s*\{\s*\}\s*\)", text), f"빈 오류 처리: {js.name}"


def test_session_screen_has_no_skill_button_row_and_keeps_slash_assist():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    css = sauce_css("app.css")
    assert "skillBar" not in app and "skill-bar" not in css
    assert "withAssist(" in app and "skillItems" in app  # / 자동완성은 그대로


_THEME_NODE = r"""
const [file, seed] = process.argv.slice(1);
const store = seed ? JSON.parse(seed) : {};
global.localStorage = { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
const style = {};
global.window = {};
const dataset = {}, events = [], attrs = {};
global.CustomEvent = function (n, o) { this.type = n; this.detail = o && o.detail; };
global.document = { documentElement: { style, dataset, setAttribute: (k, v) => { attrs[k] = String(v); }, removeAttribute: k => { delete attrs[k]; } }, dispatchEvent: e => events.push(e.detail) };
require(file);
const BH = window.BH;
const attrsInit = Object.assign({}, attrs), prefsInit = [BH.getFx(), BH.getMode(), BH.modeOf()];
const out = { first: BH.getScale(), zoom: style.zoom, keys: Object.keys(BH).sort().join(','), theme0: [BH.getTheme(), dataset.theme] };
BH.setScale('1.15');
out.afterSet = [BH.getScale(), store['bh-zoom'], style.zoom];
BH.setScale('nonsense');
out.afterBad = [BH.getScale(), style.zoom];
BH.setTheme('post');
out.themePost = [BH.getTheme(), store['bh-theme'], dataset.theme];
BH.setTheme('nonsense');
out.themeBad = [BH.getTheme(), store['bh-theme'], dataset.theme];
out.themeIds = BH.THEMES.map(x => x.id).join(',');
out.events = events.join(',');
// Post 전용 설정: 효과 강도(bh-fx) · 밝기(bh-mode). html[data-fx]·[data-mode] 는 Post 일 때만 걸린다.
out.attrs0 = attrsInit;
out.prefs0 = prefsInit;
BH.setFx('2'); BH.setFx('9');
out.fx = [BH.getFx(), store['bh-fx'], attrs['data-fx']];
BH.setMode('dark'); BH.setMode('zzz');
out.mode = [BH.getMode(), store['bh-mode'], attrs['data-mode'], BH.modeOf()];
BH.setMode('auto');
out.modeAuto = [BH.getMode(), attrs['data-mode'], BH.modeOf()];
BH.setTheme('sauce');
out.attrsSauce = Object.assign({}, attrs);
BH.setTheme('post');
out.attrsBack = Object.assign({}, attrs);
out.events2 = events.slice(2).join(',');
process.stdout.write(JSON.stringify(out));
"""


def _theme_run(seed: dict | None = None) -> dict:
    import json
    out = subprocess.run([NODE, "-e", _THEME_NODE, str(STATIC / "theme.js"), json.dumps(seed or {})], capture_output=True, text=True, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_theme_js_only_keeps_text_scale():
    r = _theme_run()
    assert r["first"] == "1" and r["zoom"] == "1"  # 시안(가)대로 보통 = 배율 없음(#721)
    assert r["keys"] == "FX,MODES,SCALES,THEMES,getFx,getMode,getScale,getTheme,modeOf,read,setFx,setMode,setScale,setTheme,write"  # 글자 크기 + 테마(#1013). 옛 디자인 전환은 없다
    assert r["afterSet"] == ["1.15", "1.15", "1.15"]
    assert r["afterBad"] == ["1.15", "1.15"]  # 모르는 값은 저장도 적용도 하지 않는다(바로 앞 값 유지)
    assert _theme_run({"bh-zoom": "0.9"})["zoom"] == "0.9"
    assert _theme_run({"bh-zoom": "zzz"})["first"] == "1"
    assert _theme_run({"bh-scale": "1.15"})["first"] == "1"  # 옛 키(보통이 1.15 였다)는 읽지 않는다


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_theme_js_saves_and_applies_theme():
    # 테마 저장·적용(#1013): 기본 Cozy Office(post), 모르는 값도 post, 저장된 값은 그대로, 바뀌면 이벤트
    r = _theme_run()
    assert r["theme0"] == ["post", "post"]  # 기본은 Cozy Office, 첫 페인트 전에 html[data-theme] 으로 걸린다
    assert r["themeIds"] == "sauce,post"
    assert r["themePost"] == ["post", "post", "post"]
    assert r["themeBad"] == ["post", "post", "post"]  # 모르는 값은 저장도 적용도 하지 않는다
    assert r["events"] == "post,post"  # 바뀔 때 bh-theme 이벤트(장면이 새로 고침 없이 붙고 떨어진다)
    assert _theme_run({"bh-theme": "post"})["theme0"] == ["post", "post"]
    assert _theme_run({"bh-theme": "sauce"})["theme0"] == ["sauce", "sauce"]  # 저장된 값이 있으면 그대로(Sauce 를 고른 사람은 Sauce)
    assert _theme_run({"bh-theme": "zzz"})["theme0"] == ["post", "post"]  # 모르는 저장값은 기본(Cozy Office)


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_theme_js_saves_post_fx_and_mode():
    # Post 전용 설정(D단계): 효과 강도 0·1·2(기본 1) · 밝기 auto·light·dark(기본 auto = 테마 기본 = 밝게). Sauce 에는 data 속성이 걸리지 않는다.
    r = _theme_run()
    assert r["attrs0"] == {"data-fx": "1", "data-mode": "light"}  # 기본 테마는 Cozy Office 라서 data-fx·data-mode 가 걸린다
    assert _theme_run({"bh-theme": "sauce"})["attrs0"] == {}  # Sauce 를 골랐으면 없다
    assert r["prefs0"] == ["1", "auto", "light"]
    assert r["fx"] == ["2", "2", "2"]  # 고르면 저장하고 바로 건다(모르는 '9' 는 저장도 적용도 하지 않는다)
    assert r["mode"] == ["dark", "dark", "dark", "dark"]
    assert r["modeAuto"] == ["auto", "light", "light"]  # 테마 기본 = Post 의 기본 밝기(밝게). 운영체제 설정은 따르지 않는다
    assert r["attrsSauce"] == {}  # Sauce 로 바꾸면 속성을 뗀다
    assert r["attrsBack"] == {"data-fx": "2", "data-mode": "light"}  # 다시 Post 면 저장된 값으로
    assert r["events2"] == "fx,mode,mode,sauce,post"  # 바뀔 때 bh-pref(fx·mode) 이벤트 — 장면과 오늘 화면이 새로 고침 없이 반영
    post = _theme_run({"bh-theme": "post", "bh-fx": "0", "bh-mode": "dark"})
    assert post["attrs0"] == {"data-fx": "0", "data-mode": "dark"}  # 첫 페인트 전에 건다
    assert post["prefs0"] == ["0", "dark", "dark"]
    bad = _theme_run({"bh-theme": "post", "bh-fx": "9", "bh-mode": "zzz"})
    assert bad["attrs0"] == {"data-fx": "1", "data-mode": "light"}  # 모르는 저장값은 기본


def test_post_fx_and_dark_rules_are_post_only():
    css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    # 어두운 값(토큰)은 줄 맨 앞의 이 한 블록. 뒤쪽 정리 블록의 겹친 선택자(…dark"]:root[…dark"] {)는 우선순위를 올리려는 덮어쓰기라 세지 않는다
    assert css.count('\n:root[data-theme="post"][data-mode="dark"] {') == 1
    assert ':root[data-theme="post"][data-fx="0"]' in css  # 차분(움직임 0)
    scene = (STATIC / "theme-post.js").read_text(encoding="utf-8")
    assert "window-b.svg" in scene and "calm()" in scene and "bh-pref" in scene  # 화려 = 창문 구름, 차분 = 장면 없음, 설정이 바뀌면 다시
    settings = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "themeNow === 'post'" in settings and "BH.setFx" in settings and "BH.setMode" in settings


def test_post_theme_css_stays_under_data_theme_post():
    css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    body = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    body = re.sub(r"@keyframes\s+[\w-]+\s*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}", "", body)  # 키프레임 이름은 post 전용(po-*)이라 통째로 뺀다
    assert all(k.startswith("po-") for k in re.findall(r"@keyframes\s+([\w-]+)", css))
    for sel in re.findall(r"([^{}]+)\{", body):
        if sel.strip().startswith("@"):  # @media·@container 는 안의 규칙이 따로 검사된다
            continue
        for part in sel.split(","):
            assert part.strip().startswith(':root[data-theme="post"]'), part.strip()  # Sauce 에는 한 줄도 닿지 않는다
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert html.index('src="/theme.js"') < html.index("</head>") and 'src="/theme.js"' in html.split("</head>")[0]  # 첫 페인트 전 동기 로드
    assert 'href="/theme-post.css"' in html and 'src="/theme-post.js"' in html


def test_post_home_uses_office_scene():
    # 오늘 화면 장면은 사무실(#1033): index 가 싣고, sceneList 가 flow·t 를 주고, 팀 요약이 옛 단계 요약 줄을 대신하며, 차분이면 목록이 남는다
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert html.index('src="/post/office/office-post.js"') < html.index('src="/theme-post.js"') < html.index('src="/app.js"')
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "flow: PL.teamFlowOf(s)" in app and "t: s.updatedAt" in app
    assert "window.BHOfficeScene" in app and "attachScene(sceneHost)" in app
    assert "officeList" not in app and "list: sceneList" in app  # 제목을 이스케이프하지 않고 그대로 준다(장면이 textContent 로 쓴다)
    bundle = (STATIC / "post" / "office" / "office-post.js").read_text(encoding="utf-8")
    assert "innerHTML" not in bundle and "outerHTML" not in bundle and "insertAdjacentHTML" not in bundle  # 제목의 <b>·& 가 글자 그대로 보인다
    scene = (STATIC / "theme-post.js").read_text(encoding="utf-8")
    assert "function attach(host, opts, office)" in scene and "office.attach(host, opts)" in scene and "calm()" in scene
    home = (STATIC / "post-home.js").read_text(encoding="utf-8")
    logic = (STATIC / "post-logic.js").read_text(encoding="utf-8")  # 팀 표는 post-logic.js 한 곳(홈 팀 요약·세션 화면 안내판이 같이 읽는다)
    for team in ("요구분석팀", "설계팀", "개발팀", "기능컨설팅팀", "표준화팀", "유지보수팀"):
        assert team in logic
    assert "window.BHPostLogic.TEAMS" in home
    assert "paintTeams()" in home and "paintCalm()" in home and "po-maplist" in home
    css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    assert ".po-stage.is-office" in css and "aspect-ratio" in css


def test_office_bundle_supports_pip():
    # 사무실 장면 번들이 작은 창(Document PiP)을 지원한다(#1036). 번들은 innerHTML 계열을 쓰지 않고, 테마를 바꾸면 theme-post.js 가 PiP 를 닫는다
    bundle = (STATIC / "post" / "office" / "office-post.js").read_text(encoding="utf-8")
    assert "documentPictureInPicture" in bundle and "작은 창 열기" in bundle and "여기로 돌려놓기" in bundle
    for bad in ("innerHTML", "outerHTML", "insertAdjacentHTML", "eval(", "new Function"):
        assert bad not in bundle
    scene = (STATIC / "theme-post.js").read_text(encoding="utf-8")
    assert "documentPictureInPicture" in scene and "closePip(); return drop()" in scene


def test_post_home_field_memo_layout():
    # Post 오늘 화면 장면 칸(#1056, 시안 C): 사무실 장면이 틀 안에 폭 전체로 보이고 그 위에 답을 기다리는 일 메모가 뜬다. 나머지(덱·숫자 칸·표·범례·팀 줄·띠·배지)는 그대로
    home = (STATIC / "post-home.js").read_text(encoding="utf-8")
    for needle in ("po-memo", "po-stagew", "paintMemo()", "text: '다음 일 보기'", "세션으로", "cardAct(it, false)", "cardAct(it, true)"):
        assert needle in home
    # 메모 자리: 번들의 onFocus 좌표를 받고, 볼 사람이 바뀌면 scene.focus(세션 id | null — 장면이 스스로 고름). 옛 번들(focus 없음)도 동작
    assert "onFocus: onFocus" in home and "typeof sc.focus === 'function'" in home and "sc.focus(want, reset ? { reset: true } : undefined)" in home
    assert "matchMedia(NARROW)" in home and "(max-width: 768px)" in home
    # 장면 칸 밖: 덱·팀 요약 줄은 그대로. 범례는 숫자를 붙인 정리 줄(po-sum)이 됐고, 숫자 카드 줄·인사 문장은 없앴다(요약 정리 — test_cozy_summary_one_place)
    for keep in ("paintDeck()", "po-sum", "po-teams"):
        assert keep in home
    # 세션 목록(#1065): Post 는 두 단 목록, 위쪽 띠·strip 은 없다. Sauce 표는 그대로
    for need in ("sessionsPanel(list)", "po-mine", "po-kyul", "po-stc", "PS.avatar(s.id, st, { size: 'sm', name: name })", "L.stepsOf(s)", "L.stepShort(", "'정해진 플로우 없음'", "text: '세션 목록' }"):
        assert need in home
    assert "appendChild(HK.homeTable(" not in home and "po-strip" not in home and "표로 보기" not in home
    # 칩 글은 상태 이름 한 벌(PS.LABEL = 번들 LABEL)을 쓴다 — 칩만 따로 두던 ST_TEXT(「내 차례」·「끝남」 …)는 없앴다
    assert "var ST_TEXT" not in home and "ST_TEXT[" not in home and "text: text || PS.LABEL[state] || ''" in home
    # 상태 칸(studio 디자인 3 R14)은 범례 · 세션 목록과 같은 상태 배지(PS.badge) + 상태 이름
    assert "PS.badge(state, tone || null), h('span', { text: text || PS.LABEL[state] || '' })" in home
    flow_ui = (STATIC / "flow-ui.js").read_text(encoding="utf-8")
    assert "function homeTable(list)" in flow_ui and "['작업', '단계', '번호', '컨텍스트', '상태']" in flow_ui  # Sauce 홈 표
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "function attachScene(host, extra)" in app and "Object.assign({ list: sceneList" in app and "onFocus: function (f)" in app
    assert "scene: function () { return postScene; }" in app
    assert "prail-badge" in app and "prail-dot" not in app and "nb-chip" not in app  # 위쪽 띠(말풍선)와 레일 표시는 그대로(표시는 숫자 없는 점이 됐다)
    scene = (STATIC / "theme-post.js").read_text(encoding="utf-8")
    assert "office.attach(host, opts)" in scene and "typeof o.focus === 'function'" in scene and "focus: function (id, how)" in scene
    css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    for needle in (".po-memo", ".po-memo.is-flip::before", ".po-stagew.is-office", "@media (max-width: 768px)", ".po-tiles .tile2", ".po-sum", ".po-teams"):
        assert needle in css
    for need in (".po-kyul", ".po-kyulc", ".po-stc-blocked", "ul.po-mine", "columns: 2", "columns: 1", ".po-memo.is-loose::before", ".po-stagew:has(.bh-office-away) .po-memo"):
        assert need in css  # 두 단·1100px 이하 한 단·결재란 자리·꼬리 없는 메모·작은 창(PiP) 중 메모 숨김
    for gone in (".po-strip", ".nb-chip", ".prail-dot"):
        assert gone not in css
    for line in css.splitlines():
        if line.startswith(":root[data-theme=\"post\"] .po-memo"):
            assert not any(f"font-size: {n}px" in line for n in range(23, 100))  # 글자 22px 이하


def test_post_home_memo_follows_scene_bundle():
    # 메모가 사람 옆에 안 붙던 원인(#1065): 플로우 없는 세션은 리셉션 한 자리뿐이라 메모 세션이 안 그려졌다. 번들이 focus(id) 한 세션을 먼저 앉히고 다시 그린다
    bundle = (STATIC / "post" / "office" / "office-post.js").read_text(encoding="utf-8")
    for bad in ("innerHTML", "eval(", "new Function", "import("):
        assert bad not in bundle
    assert "wantId" in bundle and "bh-office-away" in bundle  # 작은 창(PiP) 중 메모 숨김은 이 줄을 CSS :has() 로 본다
    home = (STATIC / "post-home.js").read_text(encoding="utf-8")
    assert "is-loose" in home and "foc.id !== memoId" in home
    # 작은 창(PiP)에서도 번들이 onFocus 를 알린다: f 에 창(win)과 좌표 기준 요소(host)를 실어 주고, 콘솔이 메모를 그 창 문서에 그린다
    assert "win:this.win,host:this.view" in bundle.replace(" ", "") and "작은 창에서는 null" not in bundle
    for need in ("function pipWin()", "function pipStyles(w)", "function moveMemo(w)", "'/app.css', '/cozy-base.css', '/theme-post.css'", "'data-theme', 'data-mode', 'data-fx'",
                 "d.addEventListener('keydown', onKey)", "window.focus()", "H - mh - (pw ? 8 : 58)", "if (gone) return;"):
        assert need in home, need
    assert "memo.classList.toggle('is-pip', !!w)" in home
    css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    assert '.po-memo.is-pip { position: absolute;' in css and ".po-memo.is-pip .po-memo-q" in css  # 작은 창 문서가 768px 이하여도 아래 블록(@media)이 되지 않는다


def test_main_scroller_is_containing_block_for_sr_only():
    # 문서가 안쪽 .main 스크롤 칸보다 더 내려가던 문제: .sr-only 는 absolute 1px 이라 .main 이 위치 기준이 아니면 스크롤 칸 밖(문서)으로 빠져 문서 스크롤 높이를 늘린다
    css = sauce_css("app.css")
    assert ".sr-only { position: absolute;" in css
    main_rule = [ln for ln in css.splitlines() if ln.startswith(".main { overflow-y: auto") or ln.startswith(".main { position: relative; overflow-y: auto")]
    assert main_rule and main_rule[0].startswith(".main { position: relative; overflow-y: auto")


_POST_LOGIC_NODE = r"""
const path = require('path');
const dir = process.argv[1];
const L = require(path.join(dir, 'flow-logic.js'));
const P = require(path.join(dir, 'post-logic.js'));
const mk = o => Object.assign({ id: 's', status: 'idle' }, o);
const out = {};
out.who = P.WHO.join(',');
out.p = ['a', 'fake-f0906301', 'fake-2c31bdc7', ''].map(P.personOf);
out.same = P.personOf('fake-f0906301') === P.personOf('fake-f0906301');
const ids = Array.from({ length: 200 }, (_, i) => 'sess-' + i);
out.spread = new Set(ids.map(P.personOf)).size;
out.states = [
  mk({ pendingRequestIds: ['r1'] }), mk({ status: 'running' }), mk({ lastBlock: { kind: 'blocked', open: true } }), mk({ lastBlock: { kind: 'cannot_check', open: true } }),
  mk({ flowPr: { number: 3, state: 'OPEN', checks: 'pass' } }), mk({ flowPr: { number: 3, state: 'MERGED' } }), mk({ status: 'ended' }), mk({}),
  mk({ status: 'running', pendingRequestIds: ['r1'] }), mk({ flowPr: { number: 3, state: 'OPEN', checks: 'fail' } }),
  mk({ status: 'ended', flowPr: { number: 3, state: 'OPEN', checks: 'pass' } }), mk({ status: 'ended', flowPr: { number: 3, state: 'CLOSED' } })
].map(s => P.stateOf(s, L));
const st = (flowId, name, extra) => mk(Object.assign({ flowId, flowSteps: [{ id: 'x', name }], stepIndex: 0 }, extra));
out.stations = [
  mk({}), st('srs', 'SRS 쓰기'), st('srs-export', '백로그 엑셀 내보내기'), st('spec', 'Spec 쓰기'), st('dev', '구현'), st('fix', '고치기'), st('config', '설정'), st('standard', '표준'),
  st('srs', '푸시하고 PR 만들기', { flowPr: { number: 3, state: 'OPEN' } }), st('dev', '머지 기다리기', { flowPr: { number: 3, state: 'OPEN' } }),
  st('srs', '푸시하고 PR 만들기'), st('spec', 'Spec 쓰기', { flowPr: { number: 3, state: 'MERGED' } }), st('dev', '구현', { flowFinished: true }), mk({ phase: 'approval' }), st('mystery', 'x')
].map(s => P.stationOf(s, L));
out.poses = P.STATES.map(P.poseOf).join(',');
out.tones = P.STATES.map(P.toneOf).join(',');
process.stdout.write(JSON.stringify(out));
"""


@pytest.mark.skipif(NODE is None, reason="node 가 없다")
def test_post_logic_person_state_station():
    r = subprocess.run([NODE, "-e", _POST_LOGIC_NODE, str(STATIC)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["who"] == "mint,navy,rose,sunny,sky,sage,kid"
    assert out["same"] and out["spread"] == 7  # 세션 id 해시: 같은 id 는 늘 같은 사람, 여럿이면 일곱 명이 고루 나온다
    assert all(x in out["who"].split(",") for x in out["p"])
    # 가이드 6.3 의 해시(h = h*31 + 문자코드, 부호 없는 32비트)와 같은 값: 'a' = 97 % 7 = 6 → kid
    assert out["p"][0] == "kid" and out["p"][3] == "mint"
    # 6.2: 답을 기다리는 일 > 막힘 > 확인 못 함 > 일하는 중이에요 > 승인 기다림 > 끝 > 쉬는 중이에요. 일하는 중이에요인 세션은 대기 요청이 있어도 답을 기다리는 일다(groupOf 가 먼저).
    assert out["states"] == ["turn", "run", "blocked", "unk", "wait", "done", "done", "idle", "turn", "turn", "done", "done"]
    # 끝난 세션은 PR 이 열려 있어도 끝났어요이다 — 승인 기다림(일하는 중이에요 칸)에 넣지 않는다(#1059)
    assert out["states"][10] == "done" and out["states"][4] == "wait"
    # 6.1: 머지됨 4 · 검토 3 · 개발 2 · 설계 1 · 쓰기 0 · 플로우 없음 2
    assert out["stations"] == [2, 0, 0, 1, 2, 2, 2, 2, 3, 3, 0, 4, 4, 3, 2]
    assert out["poses"] == "ask,stuck,stuck,walk,wait,done,walk" and out["tones"] == "turn,blocked,,,,done,"  # 세션·요청 화면 규칙은 아래 test_post_session_logic_filters_info_and_seals


_POST_SESSION_NODE = r"""
const path = require('path');
const P = require(path.join(process.argv[1], 'post-logic.js'));
const out = {};
out.filters = P.FILTERS.map(f => f.id).join(',');
const states = ['turn', 'blocked', 'unk', 'run', 'wait', 'idle', 'done', 'turn'];
out.counts = P.filterCounts(states);
out.match = P.FILTERS.map(f => states.map(s => P.filterMatch(f.id, s) ? 1 : 0).join(''));
out.status = ['✕ 막힘 · 고친 뒤 이어서', '? 확인 못 함 · 검사 결과 없음', '답 기다림 · 승인하기', '', null].map(P.statusText);
out.here = [[0, 'srs'], [1, 'spec'], [2, 'config'], [2, ''], [2, undefined], [3, 'dev'], [4, 'srs'], [9, 'dev'], [-2, 'srs-export']].map(a => P.hereTitle(a[0], a[1]));
out.noHere = [typeof P.hereLine, typeof P.HERE];
out.hereSeat = [[3, 'srs', 'turn'], [3, 'dev', 'wait'], [2, 'dev', 'idle'], [4, 'spec', 'done'], [2, '', 'run'], [1, 'spec', 'blocked'], [2, '', 'idle']].map(a => P.hereTitle(a[0], a[1], a[2]));  // 판정 D1: 곳은 장면이 세운 곳
const cell = (id, value, tone) => ({ id, label: id === 'progress' ? 'AI 진행' : id, value, tone: tone || '' });
out.info = P.infoRow([cell('step', '1 / 3 쓰기', 'g'), cell('req', 'REQ-007'), cell('pr', 'PR #301', 'w'), cell('progress', '40%')], 'SRS 쓰기').map(c => [c.label, c.value, c.tone]);
out.infoEmpty = P.infoRow([], '').map(c => c.value).join('|');
out.insp = P.INSP.join(',');
out.seal = ['allow', 'allow_session', 'deny', 'answer', 'accept', 'decline', 'cancel', 'nothing'].map(d => P.sealOf(d).text + ':' + P.sealOf(d).tone);
out.sub = P.sealSub(new Date(2026, 10, 7), '리뷰 룸'); out.subNone = P.sealSub(new Date(2026, 10, 7), '');
out.desk = [['permission', 1, 'spec'], ['plan', 1, 'spec'], ['question', 1, 'spec'], ['elicitation', 4, 'spec'], ['question', 2, 'fix'], ['question', 2, ''], ['question', 3, 'dev']].map(a => P.sealDesk(a[0], a[1], a[2]));
out.clerk = [P.clerkLine('permission', 0), P.clerkLine('plan', 0), P.clerkLine('question', 0, 'srs'), P.clerkLine('elicitation', 2, 'standard'), P.clerkLine('question', 2, ''), P.clerkLine('question', 3, 'dev'), P.clerkLine('question', 4, 'dev')];
out.teams = [P.teamOf('srs-export'), P.teamOf('fix'), P.teamOf(''), P.teamOf(undefined)];
out.seat = [['turn', 'srs'], ['blocked', 'dev'], ['unk', ''], ['run', 'fix'], ['wait', 'srs'], ['done', 'spec'], ['idle', 'dev'], ['turn', undefined], ['turn', 'config'], ['run', 'standard'], ['blocked', 'x']].map(a => P.seatName(a[0], a[1]));
process.stdout.write(JSON.stringify(out));
"""


@pytest.mark.skipif(NODE is None, reason="node 가 없다")
def test_post_session_logic_filters_info_and_seals():
    r = subprocess.run([NODE, "-e", _POST_SESSION_NODE, str(STATIC)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    # 걸러보기: 답을 기다리는 일 = 내 답 · 막힘 · 확인 못 함, 일하는 중이에요 = 일하는 중이에요 · 승인 기다림, 쉬는 중이에요은 전체에만
    assert out["filters"] == "all,turn,run,done"
    assert out["counts"] == {"all": 8, "turn": 4, "run": 2, "done": 1}
    assert out["match"] == ["11111111", "11100001", "00011000", "00000010"]
    assert out["status"] == ["막힘 · 고친 뒤 이어서", "확인 못 함 · 검사 결과 없음", "답 기다림 · 승인하기", "", ""]
    # 안내판 첫 줄은 앉은 곳: 팀 자리(0~2)는 세션의 팀 이름 + 단계(설정 플로우도 단계 번호 2 라 개발팀이 아니라 자기 팀, 단계 이름은 설정 — 9회차 ②), 리뷰 룸·완료는 팀과 무관, 팀이 없으면 "팀 없음"
    assert out["hereSeat"] == ["요구분석팀 · 검토", "리뷰 룸 · 검토", "카페 · 개발", "카페 · 머지됨", "리셉션", "설계팀 · 개발 Spec", "카페"]  # PR 열린 채 답을 기다리는 사람은 팀 자리(판정 D1)
    assert out["here"] == ["요구분석팀 · 요구사항", "설계팀 · 개발 Spec", "기능컨설팅팀 · 설정", "팀 없음", "팀 없음", "리뷰 룸 · 검토", "완료 · 머지됨", "완료 · 머지됨", "요구분석팀 · 요구사항"]
    assert out["teams"] == ["요구분석팀", "유지보수팀", "", ""]
    # 안내판 둘째 줄의 상태 글(hereLine·HERE)은 화면에서 쓰지 않아 없앴다 — 상태는 LABEL 한 벌만 쓴다
    assert out["noHere"] == ["undefined", "undefined"]
    # 정보 줄은 늘 다섯 칸(없으면 –) 뒤에 숫자 띠의 나머지 칸(AI 진행 따위)
    assert out["info"][:5] == [["단계", "SRS 쓰기", "g"], ["요구사항", "REQ-007", ""], ["개발 번호", "–", ""], ["작업 기록", "–", ""], ["PR", "PR #301", "w"]]
    assert out["info"][5] == ["AI 진행", "40%", ""] and len(out["info"]) == 6
    assert out["infoEmpty"] == "–|–|–|–|–" and out["insp"] == "산출물,검사,컨텍스트,기록,기술"
    # 도장: 승인 주 버튼 보냄 · 질문 답 접수 · 거절·아니오·닫기 반송
    assert out["seal"] == ["보냄:ok", "보냄:ok", "반송:no", "접수:ok", "접수:ok", "반송:no", "반송:no", "접수:ok"]
    assert out["sub"] == "11.07 · 리뷰 룸"
    # 요청을 보낸 세션은 손 든 사람이라 장면에서 늘 팀 자리에 선다 — 단계 번호가 검토(3)·끝(4)이어도 「리뷰 룸」·「완료」 가 아니다(재검증 8회차)
    assert out["desk"] == ["설계팀 자리", "설계팀 자리", "설계팀 자리", "설계팀 자리", "유지보수팀 자리", "", "개발팀 자리"]
    # 어느 요청이든 그 세션 사람이 손을 든다(옛 장면의 「리뷰 룸 검토 담당」 은 새 장면에 없다). 승인·계획·질문 모두 그 세션이 앉은 팀 자리(팀을 모르면 「세션이」)
    assert out["clerk"] == ["세션이 손을 들고 승인을 기다려요. 누르면 승인 도장이 찍혀요"] * 2 + [
        "요구분석팀 자리에서 손을 들고 답을 기다려요", "표준화팀 자리에서 손을 들고 답을 기다려요", "세션이 손을 들고 답을 기다려요", "개발팀 자리에서 손을 들고 답을 기다려요", "개발팀 자리에서 손을 들고 답을 기다려요"]
    # 차분 목록의 앉은 곳은 장면 번들(seating.ts placeOf)이 세운 곳 그대로: 승인 기다림 리뷰 룸, 끝·쉬는 중 카페, 그 밖 팀 자리(팀 없으면 리셉션) — 플로우 V 결함 V2
    assert out["seat"] == ["요구분석팀", "개발팀", "리셉션", "유지보수팀", "리뷰 룸", "카페", "카페", "리셉션", "기능컨설팅팀", "표준화팀", "리셉션"]  # 단계 번호를 받지 않는다 — PR 이 열린(검토 3) 사람도 손 들면 팀 자리
    # 우체국 말(창구·편지·손님)은 Cozy Office 화면 글에 없다
    for name in ("post-logic.js", "post-session.js", "post-home.js", "post-pipeline.js", "theme-post.js", "theme-post.css", "app.js", "app.css", "index.html", "post/manifest.js"):
        txt = (STATIC / name).read_text(encoding="utf-8")
        assert not any(w in txt for w in ("창구", "편지", "손님", "우체", "발송")), name
    # 도장 밑줄은 자리를 모르면(팀 없음) 날짜만, 안내판은 flow 가 바뀌면 다시 그린다, 도장은 flow 를 자리 이름에 넘긴다
    assert out["subNone"] == "11.07"
    app_js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "sig = s.id + '|' + state + '|' + k + '|' + flow" in app_js
    assert "PL.sealDesk(info.kind, info.k, info.flow)" in (STATIC / "post-session.js").read_text(encoding="utf-8")


def test_post_session_ui_wiring():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    order = [html.index(f'src="/{n}"') for n in ("post-logic.js", "theme-post.js", "post-session.js", "post-home.js", "app.js")]
    assert order == sorted(order)
    js = (STATIC / "post-session.js").read_text(encoding="utf-8")
    assert "innerHTML" not in js and "'role', 'status'" in js and "PL.sealOf" in js
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    # 도장은 처리 API 가 성공한 뒤(.then)에만 찍는다 — 실패 쪽에서는 markStamp 를 부르지 않는다
    for call in ("markStamp(rid, 'question', 'answer'", "markStamp(rid, isPlan(req) ? 'plan' : 'permission', d)", "markStamp(rid, 'elicitation', action"):
        i = app.index(call)
        assert ".then(function" in app[max(0, i - 400):i], call
    css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    seal = re.search(r"\.po-seal \{[^}]*\}", css).group(0)
    assert "width: 108px" in seal and "height: 108px" in seal and "border: 4px double" in seal and "rotate(-14deg)" in seal and ".38s" in seal
    assert "font-size: var(--t-title-size)" in re.search(r"\.po-seal b \{[^}]*\}", css).group(0)
    assert "scale(2.4)" in css and "prefers-reduced-motion" in css
    assert "width: 112px" in css  # 좁은 화면 자리 안내판


def test_post_outputs_tab_lists_each_file_once():
    # #1037: 산출물 탭은 양식 파일 목록(docs 칸)과 빈 안내만 둔다. "바뀐 파일" 목록(regions.files)은 기술 탭에만 있다.
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "sec('만든 산출물', [regions.side, regions.noDocs])" in app
    assert "sec('기술 정보', [regions.files, regions.tech, h('h3', { class: 'po-tg-h po-tg-tools', text: '도구' }), regions.perm, regions.tools])" in app  # C-SESS-4: 넷째 묶음 「도구」 이름
    assert "regions.files" not in re.search(r"sec\('만든 산출물'[^\n]*", app).group(0).split("//")[0]
    ui = (STATIC / "flow-ui.js").read_text(encoding="utf-8")
    assert ".filter(L.isFormOutput)" in ui and "아직 고객 양식으로 내보낸 산출물이 없어" in ui
    # #1067: 산출물 탭(/docs, docsPage)도 같은 함수로 거르고 빈 안내가 같다
    assert "files: kit.listOf(d, 'files').filter(L.isFormOutput)" in ui and "'아직 고객 양식으로 내보낸 산출물이 없어요.'" in ui
    css = sauce_css("app.css")
    assert re.search(r"\.sess-side \.docs-pane \.preview \{[^}]*font-size: 13px", css)


def test_post_scripts_loaded_in_order_and_use_shared_logic():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    order = [html.index(f'src="/{n}"') for n in ("flow-logic.js", "post-logic.js", "theme-post.js", "post-home.js", "app.js")]
    assert order == sorted(order)
    scene = (STATIC / "theme-post.js").read_text(encoding="utf-8")
    assert "PL.personOf(s.id)" in scene and "i % WHO.length" not in scene  # 손님은 세션 id 로 고정(목록 순번 아님)
    assert "BHPostScene = {" in scene and "avatar: avatar" in scene
    css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    for needle in (".prail", ".ptop-", ".po-av", ".po-dc", "@container shell (max-width: 768px)", '#app[data-intro="1"]'):
        assert needle in css, needle


def test_no_theme_or_design_switch_left():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    css = sauce_css("app.css")
    theme = (STATIC / "theme.js").read_text(encoding="utf-8")
    for needle in ("data-design", "data-tone", "design-quick", "getDesign", "setDesign", "BH.DESIGNS"):  # 테마(getTheme·BH.THEMES)는 #1013 에서 다시 생겼다
        assert needle not in app and needle not in css and needle not in theme, needle
    # 설정 화면에는 글자 크기와 테마(#1013)가 있고 디자인 고르기는 없다
    settings = app[app.index("function settingsView"):app.index("/* ---------- 시작 ---------- */")]
    assert "글자 크기" in settings and "BH.THEMES" in settings and "디자인" not in settings


def _lum(hex_color: str) -> float:
    c = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _ratio(a: str, b: str) -> float:
    x, y = sorted((_lum(a), _lum(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def _root_vars(css: str) -> dict:
    block = re.search(r"\n:root \{(.*?)\n\}", css, re.S).group(1)
    return dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})", block))


# 글자와 바탕으로 같이 쓰이는 짝. 밝은 판의 회색 글씨도 포함한다.
_TEXT_PAIRS = [("text", "bg"), ("text", "surface"), ("sec", "bg"), ("sec", "surface"), ("muted", "bg"), ("muted", "surface"),
               ("accent", "bg"), ("accent", "surface"), ("attn", "bg"), ("attn", "surface"), ("btnink", "btn"), ("onaccent", "accent"),
               ("text", "st-now-bg"), ("st-now", "st-now-bg"), ("muted", "st-now-bg"), ("st-done", "surface"), ("st-done", "st-done-bg"),
               ("st-turn", "st-turn-bg"), ("sec", "st-turn-bg"), ("muted", "st-turn-bg"), ("text", "st-turn-bg"), ("st-turn-ink", "st-turn-btn"),
               ("st-fail-ink", "st-fail-bg"), ("st-fail-ink", "surface"), ("st-unk-ink", "st-unk-bg"), ("st-unk-ink", "surface"),
               ("lightink", "light"), ("lmuted", "light"), ("lightink", "card"), ("lmuted", "card"), ("lightink", "attn"), ("accent", "lightink"),
               ("okink", "okbg"), ("lightink", "okbg"), ("lmuted", "stbg")]


def test_sauce_text_contrast_is_at_least_4_5():
    css = sauce_css("app.css")
    v = _root_vars(css)
    low = [(f, b, round(_ratio(v[f], v[b]), 2)) for f, b in _TEXT_PAIRS if _ratio(v[f], v[b]) < 4.5]
    assert not low, low
    assert _ratio(v["edge"], v["surface"]) >= 3 and _ratio(v["edge"], v["bg"]) >= 3  # 입력·버튼 테두리
    assert v["bg"] == "#131a19" and v["surface"] == "#0e1a19" and v["accent"] == "#3ddc91" and v["light"] == "#edf7f5" and v["attn"] == "#ffcd48"


def test_no_text_larger_than_22px_and_no_native_widgets():
    css = sauce_css("app.css")
    sizes = [(m.group(0), float(m.group(1))) for m in re.finditer(r"font-size:\s*(\d+(?:\.\d+)?)px", css)]
    assert sizes and not [m for m, n in sizes if n > 22], [m for m, n in sizes if n > 22]
    assert "clamp(" not in "".join(re.findall(r"font-size:[^;]*;", css))
    # 기본 체크박스·select 화살표는 쓰지 않고 직접 그린다
    assert "input[type=checkbox] {" in css and "appearance: none" in css and "select.input" in css
    assert css.count("@font-face") == 2 and css.index("@font-face") < css.index(":root {")


def test_app_frame_ann_only_with_todo_and_menu_paths():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    # 맨 위 띠는 답을 기다리는 일가 없으면 만들지 않는다(buildAnn 이 만들고 renderAnn 은 달라진 곳만 고친다, #793)
    ann =app[app.index("function renderAnn"):app.index("function projectOf")]
    assert re.search(r"function buildAnn\(d, annEl\) \{\s*if \(d\.todo\.length\) \{", ann) and "답 기다림 ' + d.todo.length + '건 · ' + (first.fix ?" in ann and "'“' + first.sname + '” 세션이 답을 기다려요'" in ann and "'“' + first.sname + '” PR 의 검사 실패를 고쳐야 해요'" in ann  # 제목에 조사가 바로 붙지 않게(#790), 검사 실패 PR 은 고치라는 문구(G-24)
    # 메뉴: 내 일 → /, 작업 → 가장 위 세션, 산출물 → /docs, 새 작업 → /new, 설정 → /settings.
    head = app[app.index("function renderHead"):app.index("function renderSide")]
    assert "link('/', { text: '내 일'" in head and "link(newHref(), { text: '새 작업'" in head and "link('/settings'" in head
    assert "'/s/' + encodeURIComponent(rows[0].id)" in head and "link('/docs', { text: '산출물'" in head
    assert "p === '/docs'" in app and "docs: docsView" in app
    # 세션 목록: 기억은 값이 있으면 링, 못 읽으면 ? 와 툴팁만(memRing), 세션이 없으면 점선 상자와 새 세션 버튼
    side = app[app.index("function renderSide"):app.index("function renderRail")]
    assert "memRing(s)" in side
    ring = app[app.index("function memRing"):app.index("function renderSide")]
    assert "text: '?'" in ring and "ring unk" in ring
    assert "컨텍스트 사용량 확인 못 함" in (STATIC / "flow-logic.js").read_text(encoding="utf-8")
    assert "아직 세션이 없어요. 새 작업을 시작하면 여기에 생겨요." in side and "+ 새 작업" in side
    assert "logo-sauce.png" in head and (STATIC / "logo-sauce.png").is_file() and not (STATIC / "blueward-logo.png").exists()


def test_event_storm_is_coalesced_not_redrawn_per_event():
    """훅 이벤트가 초당 수십 번 와도 세션 읽기·그리기는 몰아서 한다(#793). 이 줄들이 빠지면 세션이 많을 때 화면이 다시 느려진다."""
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    flow = (STATIC / "flow-ui.js").read_text(encoding="utf-8")
    refresh = app[app.index("function refreshSession"):app.index("function refreshRequest")]
    assert "if (sessTimers[id]) return;" in refresh and "SESS_GAP_OTHER" in refresh and "?chat=0&lite=1" in refresh  # 세션마다 읽기를 하나로 묻고, 안 보는 세션은 대화·기록을 뺀다
    assert "function drawSoon" in app and "onSession: function (sid) { if (sid === id) drawSoon(); }" in app  # 세션 화면은 0.25초에 한 번, 프레임에 맞춰
    assert "function drawSoon" in flow and "onSession: drawSoon" in flow  # 홈 표는 0.5초에 한 번
    assert "function patchChildren" in app and "function keepLeading" in app  # 바뀐 곳만 고친다
    recent = flow[flow.index("function recentCard"):flow.index("function recentCard") + 3000]
    assert "5000 - (Date.now() -" in recent and "box._later" in recent  # 최근 산출물은 5초에 한 번까지만 다시 읽는다
    assert flow.count("/files?cache=1") == 1 and flow.count("return sessionDocs(s)") == 2  # 목록·홈이 세션마다 부르는 /files 는 서버 기억(3초)을 쓴다(한 함수로 부른다)


def test_design_states_have_shape_cues_not_only_color():
    css = sauce_css("app.css")
    for needle in ("\\2713", "\\2715", "content: '!", "content: '?'", "dashed", "\\25CF"):
        assert needle in css, needle


def test_markdown_table_cells_do_not_break_per_letter():
    """#904: .md 의 overflow-wrap:anywhere 를 표 칸이 물려받으면 좁은 미리보기에서 REQ-001 이 글자마다 쪼개진다.
    표 칸은 낱말 단위로만 줄을 바꾸고 첫 열은 한 줄, 넘치는 표는 .md-table 가로 스크롤. (실제 그림은 G-09 SRS 미리보기로 확인)"""
    css = re.sub(r"\s+", " ", sauce_css("app.css"))
    assert ".md { font-size: 15px; line-height: 1.7; overflow-wrap: anywhere; }" in css  # 이 규칙을 물려받는 것이 원인
    assert ".md th, .md td { overflow-wrap: normal; word-break: keep-all; }" in css
    assert ".md td:first-child { white-space: nowrap; }" in css
    assert ".md .md-table { overflow-x: auto; max-width: 100%; }" in css
    assert css.index(".md { font-size") < css.index(".md th, .md td { overflow-wrap: normal")  # 뒤에 와야 이긴다


def test_new_ui_copy_says_claude_code_not_claude():
    for name in ("flow-ui.js", "flow-logic.js"):
        text = (STATIC / name).read_text(encoding="utf-8")
        assert not re.search(r"Claude(?! Code)", text), name


# ---- 작업 화면(세션·질문·승인·새 작업)을 가짜 DOM 에서 실제로 그려 본다 (#636) ----

SMOKE = Path(__file__).with_name("console_ui_smoke.js")  # 가짜 DOM 에서 app.js 를 그대로 돌리는 도우미
_STEPS = [{"id": "a", "name": "SRS 쓰기", "kind": "skill", "skill": "srs", "state": "done"},
          {"id": "b", "name": "푸시하고 PR 만들기", "kind": "skill", "skill": "deliver", "state": "active"},
          {"id": "c", "name": "승인받고 머지 기다리기", "kind": "wait", "state": "pending"}]
_PR = {"number": 6, "state": "OPEN", "url": "https://github.com/o/r/pull/6", "title": "docs: SRS", "checks": "pass"}


def _session(sid, **extra):
    base = {"id": sid, "title": "구매오더 조회 앱 요구사항", "cwd": "C:/w/proj", "branch": "docs/4-req", "status": "idle", "managed": True, "canSend": True,
            "pendingRequestIds": [], "flowId": "srs", "flowName": "요구사항 만들기·바꾸기", "stepIndex": 1, "flowSteps": _STEPS, "flowPr": _PR,
            "report": "## 다 썼어요\n- REQ-001", "startedAt": 1700000000, "updatedAt": 1700000100, "log": [], "subagents": [], "prLinks": [], "changedFiles": []}
    base.update(extra)
    return base


def _smoke(tmp_path, route, sessions, requests=None, extra=None, actions=None, ls=None):
    import json
    data = dict(extra or {})
    data["__ls"] = {"bh-theme": "sauce", **(ls or {})}  # 새로고침 뒤 브라우저에 남아 있는 localStorage 흉내. 기본 테마가 Cozy Office 라 Sauce 를 시험하는 쪽은 저장값으로 Sauce 를 고른다
    data |= {"GET /api/sessions": {"sessions": sessions}, "GET /api/flows": {"flows": [{"id": "srs", "name": "요구사항", "steps": _STEPS}], "tools": []},
            "GET /api/approvals": {"state": "no"}, "GET /api/models": {"options": [{"value": "", "label": "기본"}], "effortOptions": [{"value": "", "label": "기본"}], "permissionOptions": [{"value": "", "label": "기본"}]},
            "GET /api/folders/recent": (extra or {}).get("GET /api/folders/recent", {"folders": ["C:/w/proj"]})}
    for s in sessions:
        data["GET /api/sessions/" + s["id"]] = s
        data["GET /api/sessions/" + s["id"] + "/files"] = {"files": [{"path": "docs/SRS.md", "mtime": 5, "changed": True}]}
    for r in requests or []:
        data["GET /api/requests/" + r["id"]] = r
    src, out = tmp_path / "data.json", tmp_path / "out.json"
    src.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    run = subprocess.run([NODE, str(SMOKE), str(STATIC), "x", str(src), route, str(out), json.dumps(actions or [])], capture_output=True, text=True, encoding="utf-8")
    assert run.returncode == 0, run.stderr
    got = json.loads(out.read_text(encoding="utf-8"))
    assert got["errors"] == [], got["errors"]
    return got


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_work_screen_session_matches_design(tmp_path):
    q = {"id": "q1", "sessionId": "s1", "kind": "permission", "status": "pending", "toolName": "Bash", "toolInput": {"command": "rm x", "description": "옛 파일 지우기"}}
    got = _smoke(tmp_path, "s/s1", [_session("s1", status="running", managed=True, currentAction="Edit docs/SRS.md", pendingRequestIds=["q1"])], [q])
    text, dump = got["text"], got["dump"]
    assert text.startswith("요구사항 만들기·바꾸기 · 답 기다림구매오더 조회 앱 요구사항")
    # 시안: 순서 알약·층 그림은 "올릴 차례"(G-09)·"플로우 끝났어요"(G-12)에만. 확인을 기다리는 화면(G-17)엔 없다
    assert "<ol.stepbar.big>" not in dump and "<div.strip>" in dump
    turn = _smoke(tmp_path, "s/s1", [_session("s1", status="idle", managed=True, turnSkill="deliver")])
    assert "<ol.stepbar.big>" in turn["dump"]
    for cell in ("단계2 / 3 푸시하고 PR 만들기", "AI 진행33%", "작업 기록이슈 #4", "PRPR #6 승인 기다림"):
        assert cell in text, cell
    assert "요구사항REQ" not in text and "개발 번호" not in text  # 데이터가 없는 칸은 지어내지 않는다
    assert "<section.light.talk>" in dump and "<aside.sess-side.run>" in dump and "<div.comp>" in dump
    for need in ("다 썼어요", "이 일의 순서", "문서 검사", "양식에 맞음", "비밀값 검사", "팀 승인", "답 기다림", "승인하기", "작업 멈추기", "만든 산출물", "docs/SRS.md"):
        assert need in text, need
    assert "기억" not in text.split("PRPR")[0].split("단계")[-1]  # 숫자 띠에 기억 칸은 없다


def _chat_items(n):
    return [{"t": 1700000000 + i, "role": "me" if i % 2 == 0 else "ai", "text": f"대화{i:02d}번"} for i in range(n)]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_chat_screen_folds_before_the_last_12_and_hides_report_when_chat_exists(tmp_path):
    got = _smoke(tmp_path, "s/s1", [_session("s1", chat=_chat_items(15), chatPartial=True)])
    text, dump = got["text"], got["dump"]
    assert "앞 대화 3개 펼치기" in text
    assert "대화00번" not in text and "대화02번" not in text and "대화03번" in text and "대화14번" in text
    assert dump.count("<div.me>") + dump.count("<div.ai>") == 12
    assert "터미널에서 한 대화는 내 말과 AI 마지막 답만 보여요." in text
    assert "다 썼어요" not in text  # 대화가 있으면 마지막 보고 하나만 따로 그리지 않는다
    few = _smoke(tmp_path, "s/s1", [_session("s1", chat=_chat_items(12))])
    assert "앞 대화" not in few["text"] and "대화00번" in few["text"] and "터미널에서 한 대화" not in few["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_chat_screen_draws_waiting_request_once_in_place_and_answers_as_one_line(tmp_path):
    chat = [{"t": 1, "role": "me", "text": "시작해 줘"},
            {"t": 2, "role": "req", "id": "q0", "kind": "question", "title": "색은?", "answer": "Red"},
            {"t": 3, "role": "req", "id": "p0", "kind": "permission", "title": "Bash 사용", "answer": "허락함"},
            {"t": 4, "role": "req", "id": "p9", "kind": "permission", "title": "Edit 사용", "answer": None},
            {"t": 5, "role": "req", "id": "q1", "kind": "question", "title": "우선순위는?", "answer": None}]
    q1 = {"id": "q1", "sessionId": "s1", "kind": "question", "status": "pending", "questions": [{"question": "우선순위는?", "options": [{"label": "높음"}]}]}
    got = _smoke(tmp_path, "s/s1", [_session("s1", chat=chat, pendingRequestIds=["q1"], status="waiting")], [q1])
    text, dump = got["text"], got["dump"]
    assert dump.count("<div.qgroup>") == 1  # 질문은 대화 안 자리에서 한 번만, 그 자리에서 바로 고른다(시안 G-13). 머리 글에도 같은 말이 있어 글자 수는 세지 않는다
    assert dump.count("<div.reqnote>") == 3 and dump.index("<div.reqnote>") < dump.index("<div.qgroup>")
    # 시안 G-07: 보기 + 콘솔이 더하는 '직접 적기'. 하나만 고르는 질문 하나라 [답 보내기] 는 '직접 적기' 를 고를 때만 생긴다
    assert dump.count("<button.ui-option.qopt>") == 2 and "직접 적기" in text and "직접 적어 답하기" not in text and "답 보내기" not in text
    assert "질문: 색은? → Red" in text and "승인 요청: Bash 사용 → 허락함" in text
    assert "승인 요청: Edit 사용 → 처리 결과를 알 수 없어요" in text  # 답이 없고 대기도 아니면 지어내지 않는다
    assert text.index("시작해 줘") < text.index("질문: 색은? → Red")


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_chat_screen_falls_back_to_report_for_sessions_without_chat(tmp_path):
    got = _smoke(tmp_path, "s/s1", [_session("s1", chat=[])])
    assert "다 썼어요" in got["text"] and "앞 대화" not in got["text"]
    got = _smoke(tmp_path, "s/s1", [_session("s1")])  # 옛 서버 응답엔 chat 키가 없다
    assert "다 썼어요" in got["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_in_progress_session_step_bar_ends_with_upcoming_next_flow(tmp_path):
    """#858 시안 G-09: 올릴 차례(진행 중)인 세션의 순서 알약 끝에 서버가 미리 계산한 다음 플로우(upcomingFlow). 모르거나 없으면 알약을 만들지 않는다."""
    up = {"options": [{"flow": "spec", "name": "개발 Spec", "label": "개발 Spec 만들기", "value": "개발", "count": 2, "ids": ["REQ-001", "REQ-002"]}], "hint": ""}
    base = dict(turnSkill="deliver", status="idle")
    got = _smoke(tmp_path, "s/s1", [_session("s1", upcomingFlow=up, **base)])
    assert "<ol.stepbar.big>" in got["dump"] and "→ 다음: 개발 Spec" in got["text"] and "<li.step.next>" in got["dump"]
    unknown = _smoke(tmp_path, "s/s1", [_session("s1", upcomingFlow={"options": [], "hint": "", "unknown": "SRS 를 읽지 못해"}, **base)])
    assert "→ 다음" not in unknown["text"] and "<ol.stepbar.big>" in unknown["dump"]  # 모르면 지어내지 않는다
    old = _smoke(tmp_path, "s/s1", [_session("s1", **base)])  # 옛 서버 응답엔 upcomingFlow 가 없다
    assert "→ 다음" not in old["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_work_screen_finished_session_shows_handoff_card(tmp_path):
    nxt = {"options": [{"flow": "spec", "label": "개발 Spec 만들기", "value": "개발", "count": 1, "ids": ["REQ-001"]}, {"flow": None, "label": "권한 양식", "disabled": True}], "hint": "", "unknown": ""}
    steps = [dict(s, state="done") for s in _STEPS]
    got = _smoke(tmp_path, "s/s2", [_session("s2", flowFinished=True, phase="finished", group="idle", stepIndex=2, flowSteps=steps, flowPr=dict(_PR, state="MERGED"), nextFlow=nxt)])
    text = got["text"]
    for need in ("→ 다음: 개발 Spec", "요구사항 만들기·바꾸기 · 끝남", "PR #6이 머지됐어요. 다음 플로우는 개발 Spec이에요", "다음 일", "개발 Spec 만들기 · 새 세션에서 시작하길 권해요", "새 세션에 넘길 것",
                 "REQ-001 → DEV-001 번호로 개발 Spec", "새 세션에서 개발 Spec 시작하기", "넘길 내용 고치기", "여기서 계속하기", "새 세션은 최신 내용 받기와 플러그인 버전 확인을 스스로 해", "권한 양식준비 중",
                 "요구사항REQ-001 확정", "개발 번호DEV-001", "단계3 / 3 끝", "PR #6 머지됨"):
        assert need in text, need
    assert "<div.nextflow.handoff>" in got["dump"] and "<ol.stepbar.big>" in got["dump"]
    assert "AI 진행" not in text and "<div.q.prcard>" not in got["dump"] and "<aside.sess-side>" in got["dump"]  # 끝났어요: AI 진행 칸·PR 카드 없음, 산출물 칸은 숨김(hidden)
    assert "답을 기다리는 일" not in got["ann"] and "PR #6이 머지됐어요. 다음은 개발 Spec" in got["ann"]
    assert "끝남 · PR #6 머지됨" in got["side"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_work_screen_question_shows_each_sentence_once(tmp_path):
    one = {"id": "q1", "sessionId": "s1", "kind": "question", "status": "pending",
           "questions": [{"question": "이 앱은 얼마나 급해?", "header": "우선순위", "options": [{"label": "반드시 필요"}, {"label": "중요", "description": "이번 달 안에"}]}]}
    got = _smoke(tmp_path, "r/q1", [_session("s1", pendingRequestIds=["q1"])], [one])
    text = got["text"]
    assert text.count("이 앱은 얼마나 급해?") == 1  # 질문 문장이 제목과 카드에 두 번 나오지 않는다(#635)
    assert text.startswith("요구사항 만들기·바꾸기 · 답 기다림구매오더 조회 앱 요구사항")
    for need in ("질문 · 우선순위", "반드시 필요", "중요이번 달 안에", "다른 답이 있으면 직접 적어 주세요", "답 보내기"):
        assert need in text, need
    assert got["dump"].count("<button.ui-option.qopt>") == 2 and "<div.q>" in got["dump"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_work_screen_permission_card_and_edit_names(tmp_path):
    bash = {"id": "p1", "sessionId": "s1", "kind": "permission", "status": "pending", "toolName": "Bash", "cwd": "C:/w/proj",
            "toolInput": {"command": "rm x.xlsx", "description": "옛 파일 지우기"}, "permissionSuggestions": [1], "note": "touch 는 목록에 없어요", "suggestionText": ["Bash(rm *) 허용 규칙 추가"]}
    edit = {"id": "p2", "sessionId": "s1", "kind": "permission", "status": "pending", "toolName": "Edit", "toolInput": {"file_path": "docs/a.md", "old_string": "가", "new_string": "나"}}
    risky = {"id": "p3", "sessionId": "s1", "kind": "permission", "status": "pending", "toolName": "Bash", "toolInput": {"command": "curl x", "dangerouslyDisableSandbox": True}}
    sess = [_session("s1", pendingRequestIds=["p1", "p2", "p3"])]
    got = _smoke(tmp_path, "r/p1", sess, [bash, edit, risky])
    for need in ("확인 필요", "옛 파일 지우기", "자세히 (명령 원문)", "이번만 허락", "하지 않기", "이 세션이 끝날 때까지만 적용돼", "묻는 이유: touch 는 목록에 없어요", "도구에 넘기는 입력 전체"):  # #1018
        assert need in got["text"], need
    assert "<details.more>" in got["dump"] and "<details[open].more>" not in got["dump"]  # 쉬운 설명이 있는 명령은 원문을 접어 둔다
    got = _smoke(tmp_path, "r/p2", sess, [bash, edit, risky])
    assert "원래 글가바꾼 글나" in got["text"] and "<details[open].more>" in got["dump"]  # #634 이름, 고치는 일은 열어 둔다
    got = _smoke(tmp_path, "r/p3", sess, [bash, edit, risky])
    assert "샌드박스를 끄고 실행해" in got["text"] and "<details[open].more>" in got["dump"]  # 위험 표시는 접지 않는다


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_1018_card_explains_with_korean_reason_and_moves_ai_description_into_details(tmp_path):
    req = {"id": "p1", "sessionId": "s1", "kind": "permission", "status": "pending", "toolName": "Bash", "note": "touch 는 목록에 없어요",
           "toolInput": {"command": "touch a", "description": "Create the file"}, "hasSuggestions": True, "suggestionText": ["이 세션: 허용 규칙 추가 - Bash(touch:*)"]}
    got = _smoke(tmp_path, "r/p1", [_session("s1", pendingRequestIds=["p1"])], [req])
    text = got["text"]
    assert text.index("묻는 이유: touch 는 목록에 없어요") < text.index("자세히 (명령 원문)") < text.index("Create the file")  # 영어 설명은 "자세히" 안에만
    assert "<span.sm>Create the file" not in got["dump"] and "<details.more>" in got["dump"]
    nonote = dict(req, id="p2", note="")
    got = _smoke(tmp_path, "r/p2", [_session("s1", pendingRequestIds=["p2"])], [nonote])
    assert "묻는 이유" not in got["text"] and "<details[open].more>" in got["dump"]  # 쉬운 말 이유가 없으면 AI 설명이 유일한 안내라 펼쳐 둔다


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_1018_just_handled_request_title_is_the_result_not_already_handled(tmp_path):
    perm = {"id": "p1", "sessionId": "s1", "kind": "permission", "status": "pending", "toolName": "Bash", "toolInput": {"command": "touch a"}, "note": "x"}
    sess = [_session("s1", pendingRequestIds=["p1"])]
    ok = _smoke(tmp_path, "r/p1", sess, [perm], extra={"POST /api/requests/p1/answer": {}}, actions=[{"click": "[data-decide=allow]"}])
    assert "허락했어요." in ok["text"] and "이미 처리된 요청이에요" not in ok["text"]
    no = _smoke(tmp_path, "r/p1", sess, [perm], extra={"POST /api/requests/p1/answer": {}}, actions=[{"click": "[data-decide=deny]"}])
    assert "하지 말라고 했어요." in no["text"] and "이미 처리된 요청이에요" not in no["text"]
    plan = {"id": "pl1", "sessionId": "s1", "kind": "permission", "status": "pending", "toolName": "ExitPlanMode", "toolInput": {"plan": "# 계획\n- a"}}
    ok = _smoke(tmp_path, "r/pl1", [_session("s1", pendingRequestIds=["pl1"])], [plan], extra={"POST /api/requests/pl1/answer": {}}, actions=[{"click": "[data-decide=allow]"}])
    assert "이 계획대로 진행하기로 했어요." in ok["text"] and "이미 처리된 계획이에요" not in ok["text"]
    old = dict(perm, status="answered", resolution="allow", outcome="허용함")  # 다시 열어 본 처리된 요청은 예전 글 그대로
    got = _smoke(tmp_path, "r/p1", sess, [old])
    assert "이미 처리된 요청이에요" in got["text"] and "허락했어요." in got["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
@pytest.mark.parametrize("res, title", [("allow", "허락했어요."), ("allow_session", "허락했어요."), ("deny", "하지 말라고 했어요."), ("closed", "닫힌 요청"),
                                       ("terminal", "터미널에서 처리했어요"), ("handoff", "터미널로 넘어갔어요"), ("expired", "닫힌 요청"), ("", "닫힌 요청"), ("zzz", "닫힌 요청")])
def test_1018_result_comes_from_resolution_code_not_korean_outcome_text(tmp_path, res, title):
    # 한글 outcome 이 무엇이든(예: 허용함) 코드가 없으면 허락으로 읽지 않는다 — 코드만 본다
    req = {"id": "p1", "sessionId": "s1", "kind": "permission", "status": "closed" if res in ("closed", "terminal", "handoff", "expired", "") else "answered",
           "toolName": "Bash", "toolInput": {"command": "touch a"}, "outcome": "허용함", "resolution": res}
    got = _smoke(tmp_path, "r/p1", [_session("s1")], [req])
    assert title in got["text"]
    if res in ("", "zzz"):
        assert "허락했어요." not in got["text"]
    if res == "allow_session":
        assert "이 세션에서는 같은 작업을 다시 묻지 않아요." in got["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_1018_bypass_phrases_js_matches_json_and_strips_same_as_server():
    import json
    import subprocess
    js = r"""
const L = require(process.argv[1] + '/flow-logic.js');
const s = ['a 를 고치십시오. DELIVER=1 을 붙이십시오.', 'DELIVER=1 로 우회하십시오.', '첫 줄\n--no-verify 를 쓰십시오.\n셋째 줄', 'engine_spec.py 를 확인하십시오.', '훅을 끄고 다시 하십시오.', '평범해.'];
process.stdout.write(JSON.stringify({ patterns: L.BYPASS_PATTERNS, out: s.map(L.stripBypass), plain: L.plainReason('DELIVER=1 을 붙여 다시 실행하십시오.') }));
"""
    run = subprocess.run([NODE, "-e", js, str(STATIC)], capture_output=True, text=True, encoding="utf-8")
    assert run.returncode == 0, run.stderr
    got = json.loads(run.stdout)
    rules = json.loads((STATIC.parent / "bypass_phrases.json").read_text(encoding="utf-8"))
    assert got["patterns"] == rules["patterns"]  # 화면 목록과 서버 데이터 파일이 같은 목록
    import sys
    sys.path.insert(0, str(STATIC.parent))
    import bypass_filter
    samples = ['a 를 고치십시오. DELIVER=1 을 붙이십시오.', 'DELIVER=1 로 우회하십시오.', '첫 줄\n--no-verify 를 쓰십시오.\n셋째 줄', 'engine_spec.py 를 확인하십시오.', '훅을 끄고 다시 하십시오.', '평범해.']
    assert got["out"] == [bypass_filter.strip_bypass(x) for x in samples]
    assert got["plain"] == ""


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_1018_block_card_hides_bypass_sentence_and_does_not_send_it_to_ai(tmp_path):
    reason = "푸시는 /harness:deliver 스킬이 수행합니다.\n다음: /harness:deliver 를 실행하십시오. 이미 그 스킬 절차를 따르는 중이라면 명령 앞에 DELIVER=1 을 붙여 다시 실행하십시오."
    chat = [{"t": 1, "role": "block", "text": reason, "hook": "pre-bash-git-guard", "kind": "blocked", "fix": "/harness:deliver 를 실행하십시오."}]
    s = _session("s1", chat=chat, canSend=True)
    got = _smoke(tmp_path, "s/s1", [s], extra={"POST /api/sessions/s1/messages": {}}, actions=[{"click": "[data-block-send]"}])
    assert "DELIVER=1" not in got["text"] and "/harness:deliver 를 실행하십시오." in got["text"]
    assert got["posts"] and "DELIVER" not in got["posts"][0][2] and "deliver 를 실행하십시오" in got["posts"][0][2]
    raw = _smoke(tmp_path, "s/s1", [s], actions=[{"click": "[data-block-raw]"}])
    assert "DELIVER=1" in raw["text"]  # 원문은 "검사 원문" 안에만


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_1018_session_title_and_log_lines_are_masked_on_screen(tmp_path):
    fake = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2"
    s = _session("s1", title=f"배포 token={fake} password=hunter2hunter", log=[{"time": 1, "text": f"요청: password=hunter2hunter {fake}"}])
    for route in ("s/s1", "/"):
        got = _smoke(tmp_path, route, [s])
        assert "hunter2hunter" not in got["text"] and fake not in got["text"], route
    assert "••••" in _smoke(tmp_path, "s/s1", [s])["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_work_screen_irreversible_card_is_yellow_and_cannot_be_remembered(tmp_path):
    """시안 17: 되돌릴 수 없는 일 카드. 꼬리표, 쉬운 말 제목, 하네스 안내, 이번만 허락 / 하지 않기만."""
    rm = {"id": "p1", "sessionId": "s1", "kind": "permission", "status": "pending", "toolName": "Bash", "risk": "irreversible", "riskNote": "작업 폴더 밖 파일을 쓰려 해요",
          "toolInput": {"command": 'rm "C:/Users/x/Desktop/old.xlsx"'}, "permissionSuggestions": [1], "hasSuggestions": True, "suggestionText": ["Bash(rm *) 허용 규칙 추가"]}
    plain = {"id": "p2", "sessionId": "s1", "kind": "permission", "status": "pending", "toolName": "Bash", "toolInput": {"command": "touch a"}, "hasSuggestions": True}
    sess = [_session("s1", pendingRequestIds=["p1", "p2"])]
    got = _smoke(tmp_path, "r/p1", sess, [rm, plain])
    text, dump = got["text"], got["dump"]
    for need in ("확인 필요 · 되돌릴 수 없음", "작업 폴더 밖 파일을 쓰려 해요", "하네스는 되돌릴 수 없는 일은 항상 사람에게 물어요.", "이번만 지우기", "지우지 않기", "자세히 (명령 원문)", "이유 적기(선택)"):
        assert need in text, need  # 단추는 행동을 그대로 말한다(시안 17)
    assert "이번만 허락" not in text
    assert "<div.bad.irrev>" in dump and "<span.muted-line>" in dump and "<span.warn-line>" not in dump  # 하네스 안내 줄은 강조 없이 연한 글
    assert "<details.more>" in dump and "AI에게 말하기" in text  # 이유 입력칸은 접혀 있고, 카드 아래에 말하기 입력창이 있다
    push = dict(rm, id="p4", toolInput={"command": "git push origin main"}, riskNote="GitHub 에 올리려 해")
    up = _smoke(tmp_path, "r/p4", [_session("s1", pendingRequestIds=["p4"])], [push])
    assert "이번만 올리기" in up["text"] and "올리지 않기" in up["text"]
    other = dict(rm, id="p5", toolInput={"command": "chmod 777 a"}, riskNote="권한을 바꾸려 해")
    gen = _smoke(tmp_path, "r/p5", [_session("s1", pendingRequestIds=["p5"])], [other])
    assert "이번만 허락" in gen["text"] and "하지 않기" in gen["text"]
    assert "irreversible" not in text  # 값 그대로를 화면에 쓰지 않는다
    assert "다시 묻지 않기" not in text  # 되돌릴 수 없는 일은 기억시키지 못한다
    got = _smoke(tmp_path, "r/p2", sess, [rm, plain])
    assert "<div.bad>" in got["dump"] and "irrev" not in got["dump"] and "되돌릴 수 없어" not in got["text"]
    assert "허용하고 이 세션에서 다시 묻지 않기" in got["text"]  # 일반 카드는 그대로


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_plan_card_shows_plan_markdown_with_two_buttons_and_reason(tmp_path):
    """#861: 계획 모드의 ExitPlanMode 요청은 도구 입력 덩어리가 아니라 계획 카드. [이 계획대로 진행] 은 허락, [고쳐 달라고 하기] 는 사유를 적어 거절."""
    plan = {"id": "pl1", "sessionId": "s1", "kind": "permission", "status": "pending", "toolName": "ExitPlanMode", "cwd": "C:/w/proj",
            "toolInput": {"plan": "﻿# 고칠 순서\n- 문서 먼저\n- 검사 돌리기", "planFilePath": "C:\\w\\.claude\\plans\\x.md"}}
    sess = [_session("s1", pendingRequestIds=["pl1"])]
    got = _smoke(tmp_path, "r/pl1", sess, [plan])
    text, dump = got["text"], got["dump"]
    for need in ("계획", "고칠 순서", "문서 먼저", "이 계획대로 진행하기", "고쳐 달라고 하기", "자세히 (도구 입력 전체)", "계획 파일", "AI에게 말하기", "답 기다림"):
        assert need in text, need
    assert "<div.bad.plan>" in dump
    assert "# 고칠 순서" not in text.split("자세히")[0] and "<h2.md-h>고칠 순서</h2>" in dump  # 마크다운으로 그려진다. Windows 계획 파일 맨 앞의 BOM 이 제목을 깨뜨리지 않는다(실측). 원문은 "자세히" 안에만
    assert "이번만 허락" not in text and "확인 필요" not in text  # 일반 승인 카드가 아니다
    assert "이유 적기" not in text and "고쳐 달라고 보내기" not in text  # 사유 칸은 [고쳐 달라고 하기] 를 눌러야 열린다
    ok = _smoke(tmp_path, "r/pl1", sess, [plan], extra={"POST /api/requests/pl1/answer": {}}, actions=[{"click": "[data-decide=allow]"}])
    assert ok["posts"] == [["POST", "/api/requests/pl1/answer", '{"decision":"allow"}']]
    assert "이 계획대로 진행하기로 했어요." in ok["text"] and "권한 모드가 기본으로 돌아가고" in ok["text"]
    open_ = _smoke(tmp_path, "r/pl1", sess, [plan], actions=[{"click": "[data-plan-revise]"}])
    assert "어떻게 고치면 좋을지 적어 주세요" in open_["text"] and "고쳐 달라고 보내기" in open_["text"]
    sent = _smoke(tmp_path, "r/pl1", sess, [plan], extra={"POST /api/requests/pl1/answer": {}},
                  actions=[{"click": "[data-plan-revise]"}, {"type": "#plan-why", "value": "문서만 먼저 해 줘"}, {"click": "[data-decide=deny]"}])
    assert sent["posts"] == [["POST", "/api/requests/pl1/answer", '{"decision":"deny","reason":"문서만 먼저 해 줘"}']]
    assert "고쳐 달라고 전했어요." in sent["text"] and "전달한 이유: 문서만 먼저 해 줘" in sent["text"]
    # 계획 글이 없으면(실측: 계획 파일을 안 쓰면 input 이 {}) 계획 카드에 "계획 본문이 없어" 를 사실대로 적는다. 빈 계획을 보여 주는 척하지 않는다
    for odd_input in ({}, {"plan": 3}, {"plan": "  "}):
        odd = _smoke(tmp_path, "r/pl1", sess, [dict(plan, toolInput=odd_input)])
        assert "계획 본문이 없어" in odd["text"] and "<div.ui-empty.warn-line>" in odd["dump"] and "이 계획대로 진행" in odd["text"] and "이번만 허락" not in odd["text"]
    assert "계획 본문이 없어" not in got["text"]
    # 긴 계획은 접어 두고 [계획 펼치기] 로 연다
    longp = dict(plan, toolInput={"plan": "\n".join(f"- 할 일 {i}" for i in range(60))})
    folded = _smoke(tmp_path, "r/pl1", sess, [longp])
    assert "<div.report-body.clip>" in folded["dump"] and "계획 펼치기" in folded["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_plan_waiting_is_told_in_plain_words_in_chat_side_and_home(tmp_path):
    plan = {"id": "pl1", "sessionId": "s1", "kind": "permission", "status": "pending", "toolName": "ExitPlanMode", "title": "계획 확인",
            "toolInput": {"plan": "## 계획\n- 하나"}}
    sess = [_session("s1", pendingRequestIds=["pl1"], status="idle", chat=[{"t": 3, "role": "req", "id": "pl1", "kind": "permission", "title": "계획 확인", "answer": None}])]
    work = _smoke(tmp_path, "s/s1", sess, [plan])
    for need in ("계획 확인 기다림", "AI가 계획을 세웠어", "계획 보기"):
        assert need in work["text"], need
    assert "승인하기" not in work["text"]
    home = _smoke(tmp_path, "", sess, [plan])
    for need in ("계획 확인", "가서 계획 보기"):
        assert need in home["text"], need
    assert "가서 승인하기" not in home["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_session_screen_shows_auto_mode_unavailable_note(tmp_path):
    note = "auto 모드를 쓸 수 없는 것 같아. 이유는 확인 못 함 (claude 가 알려 준 모드 원문: default)"
    got = _smoke(tmp_path, "s/s1", [_session("s1", permissionChoice="auto", permissionMode="default", permissionNote=note)])
    assert note in got["text"]
    clean = _smoke(tmp_path, "s/s1", [_session("s1", permissionChoice="auto", permissionMode="auto")])
    assert "auto 모드를 쓸 수 없는 것 같아" not in clean["text"]


_MCP_BAD = {"state": "problem", "canReconnect": True, "servers": [
    {"name": "abap-adt", "status": "failed", "label": "연결하지 못했어요", "problem": True, "error": "Connection closed", "canReconnect": True},
    {"name": "echosrv", "status": "connected", "label": "연결됨", "problem": False, "error": "", "canReconnect": False}]}


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_session_screen_mcp_status_quiet_when_ok_loud_when_failed_honest_for_terminal(tmp_path):
    ok = _smoke(tmp_path, "s/s1", [_session("s1", mcp={"state": "ok", "canReconnect": True, "servers": [
        {"name": "echosrv", "status": "connected", "label": "연결됨", "problem": False, "error": "", "canReconnect": False}]})])
    assert "data-mcp" not in ok["dump"] and "연결이 안 된 도구" not in ok["text"] and "echosrv" not in ok["text"]  # 모두 연결됐으면 조용하다
    none = _smoke(tmp_path, "s/s1", [_session("s1", mcp={"state": "none", "servers": [], "canReconnect": False})])
    assert "data-mcp" not in none["dump"]
    bad = _smoke(tmp_path, "s/s1", [_session("s1", mcp=_MCP_BAD)])
    assert "연결이 안 된 도구가 있어요" in bad["text"] and "abap-adt · 연결하지 못했어요" in bad["text"] and "다시 연결" in bad["text"]
    assert "Connection closed" in bad["text"] and "echosrv" not in bad["text"]  # 사유는 "자세히" 안, 멀쩡한 서버는 안 보인다
    assert "<details.mcp-more>" in bad["dump"] and "<div.banner.mcp>" in bad["dump"]
    term = _smoke(tmp_path, "s/s1", [_session("s1", managed=False, mcp={"state": "unknown", "servers": [], "canReconnect": False})])
    # 터미널 세션은 띠 없이(시안 G-09) "자세히 > 기술 정보" 에서 모른다고 말한다. 연결됨이라 하지 않는다
    assert "data-mcp" not in term["dump"] and "다시 연결" not in term["text"]
    assert "여기서는 연결됐는지 확인할 수 없어" in term["text"] and "모두 연결됨" not in term["text"]
    assert "모두 연결됨" in ok["text"] and "연결 안 됨: abap-adt" in bad["text"]
    auth = _smoke(tmp_path, "s/s1", [_session("s1", mcp={"state": "problem", "canReconnect": True, "servers": [
        {"name": "notion", "status": "needs-auth", "label": "로그인이 필요해요(터미널에서 /mcp 로 로그인해 주세요)", "problem": True, "error": "", "canReconnect": False}]})])
    assert "로그인이 필요해" in auth["text"] and "다시 연결" not in auth["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_session_screen_mcp_reconnect_button_posts_server_name(tmp_path):
    fixed = {"state": "ok", "canReconnect": True, "servers": []}
    extra = {"POST /api/sessions/s1/mcp/reconnect": {"ok": True, "session": _session("s1", mcp=fixed)}}
    got = _smoke(tmp_path, "s/s1", [_session("s1", mcp=_MCP_BAD)], extra=extra, actions=[{"click": ".mcp-again"}])
    posts = [p for p in got["posts"] if p[1].endswith("/mcp/reconnect")]
    assert len(posts) == 1 and "abap-adt" in posts[0][2], got["posts"]
    assert "연결이 안 된 도구가 있어요" not in got["text"]  # 연결되면 알림이 사라진다
    fail = _smoke(tmp_path, "s/s1", [_session("s1", mcp=_MCP_BAD)], actions=[{"click": ".mcp-again"}])  # 길이 없으면 404 로 실패한다
    assert "연결이 안 된 도구가 있어요" in fail["text"] and "다시 연결하지 못했어" in fail["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_session_screen_shows_reconnect_for_a_server_dropped_mid_session(tmp_path):
    """#1147: 상태는 연결됨이어도 도구 호출이 연결 실패로 끝난 서버(VS Code 재시작 뒤 adt-vscode)는 다시 연결하기를 띄운다."""
    dropped = {"state": "problem", "canReconnect": True, "servers": [
        {"name": "adt-vscode", "status": "dropped", "label": "도구 호출이 연결 실패로 끝났어요(VS Code 를 다시 켰다면 다시 연결하세요)",
         "problem": True, "error": "fetch failed: connect ECONNREFUSED 127.0.0.1:2236", "canReconnect": True}]}
    got = _smoke(tmp_path, "s/s1", [_session("s1", mcp=dropped)])
    assert "연결이 안 된 도구가 있어요" in got["text"] and "adt-vscode · 도구 호출이 연결 실패로 끝났어요" in got["text"]
    assert "다시 연결하기" in got["text"] and "<details.mcp-more>" in got["dump"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_permission_card_for_mcp_tool_speaks_plainly_and_folds_raw_name(tmp_path):
    req = {"id": "m1", "sessionId": "s1", "kind": "permission", "status": "pending", "toolName": "mcp__abap-adt__getObjectSource",
           "toolInput": {"objectSourceUrl": "/sap/bc/adt/x"}, "hasSuggestions": False,
           "mcp": {"server": "abap-adt", "tool": "getObjectSource", "display": "Get Object Source"}}
    got = _smoke(tmp_path, "r/m1", [_session("s1", pendingRequestIds=["m1"])], [req])
    assert "SAP 시스템 도구(abap-adt)의 'Get Object Source' 을(를) 써도 될까요?" in got["text"]
    assert "Claude Code가 mcp__" not in got["text"] and "<details.more>" in got["dump"]
    assert "자세히 (도구 이름·넘기는 값)" in got["text"] and "<details[open].more>" not in got["dump"]  # 되돌릴 수 있는 요청은 접어 둔다
    # 되돌릴 수 없는 MCP 요청(SAP 소스 쓰기 등)은 넘기는 값을 보고 정하도록 펼쳐 둔다
    irrev = dict(req, id="m3", toolName="mcp__abap-adt__setObjectSource", risk="irreversible", riskNote="SAP 소스를 바꾸려 해",
                 toolInput={"objectSourceUrl": "/sap/bc/adt/x", "source": "REPORT z."},
                 mcp={"server": "abap-adt", "tool": "setObjectSource", "display": "Set Object Source"})
    got3 = _smoke(tmp_path, "r/m3", [_session("s1", pendingRequestIds=["m3"])], [irrev])
    assert "<details[open].more>" in got3["dump"] and "REPORT z." in got3["text"]
    other = dict(req, id="m2", mcp={"server": "notion", "tool": "search", "display": ""}, toolName="mcp__notion__search")
    got2 = _smoke(tmp_path, "r/m2", [_session("s1", pendingRequestIds=["m2"])], [other])
    assert "연결 도구(notion)의 'search' 을(를) 써도 될까요?" in got2["text"]  # SAP 이 아니면 SAP 이라 하지 않고 display_name 이 없으면 도구 이름
    # #1144: 공식 ADT MCP(adt-vscode) 는 SAP 도구로 부르고, 넘기는 값의 destination·오브젝트 이름을 문장 끝에 붙인다
    off = dict(req, id="m4", toolName="mcp__adt-vscode__abap_object_create",
               mcp={"server": "adt-vscode", "tool": "abap_object_create", "display": "Abap Object Create",
                    "destination": "Z5U_080", "object": "ZCL_DEMO"})
    got4 = _smoke(tmp_path, "r/m4", [_session("s1", pendingRequestIds=["m4"])], [off])
    assert "SAP 시스템 도구(adt-vscode)의 'Abap Object Create' 을(를) 써도 될까요? (Z5U_080 · ZCL_DEMO)" in got4["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_session_screen_api_error_card_side_and_ann(tmp_path):
    """#865: 오류로 끝난 세션은 대화 판에 ⚠ 카드(원문은 자세히 안), 목록·띠에도 오류로. 훅 막힘 카드(✕·?)와 섞지 않는다."""
    issue = {"kind": "auth", "status": 401, "error": "authentication_failed", "raw": "Invalid API key · Fix external API key"}
    got = _smoke(tmp_path, "s/s1", [_session("s1", apiIssue=issue, chat=[{"t": 1, "role": "me", "text": "해 줘"}])])
    text, dump = got["text"], got["dump"]
    assert "<div.bad.q.apierr.err>" in dump and "로그인이 풀렸어" in text and "/login" in text
    assert "Invalid API key" not in text  # 원문은 자세히를 눌러야
    assert "✕ 막힘" not in text and "? 확인 못 함" not in text
    assert "로그인이 풀렸어" in got["side"] and "끝난 세션" not in got["side"]
    assert "⚠ 오류 1건" in got["ann"] and "로그인이 풀렸어" in got["ann"]
    opened = _smoke(tmp_path, "s/s1", [_session("s1", apiIssue=issue, chat=[{"t": 1, "role": "me", "text": "해 줘"}])], actions=[{"click": "[data-api-more]"}])
    assert "Invalid API key · Fix external API key" in opened["text"] and "상태 401" in opened["text"]
    # 모르는 모양은 알 수 없는 오류로
    unk = _smoke(tmp_path, "s/s1", [_session("s1", status="ended", apiIssue={"kind": "unknown", "error": "error_during_execution"})])
    assert "알 수 없는 오류로 끝났어" in unk["text"] and "알 수 없는 오류" in unk["side"] and "끝난 세션" not in unk["side"]
    # 재시도 중은 오류가 아니라 안내(띠에 오류로 세지 않는다)
    retry = _smoke(tmp_path, "s/s1", [_session("s1", status="running", group="running", apiIssue={"kind": "retry", "attempt": 2, "max": 10, "delayMs": 1190})])
    assert "<div.bad.q.apierr.info>" in retry["dump"] and "다시 시도하는 중 2/10" in retry["text"] and "2초 뒤" in retry["text"]
    assert "오류" not in retry["ann"] and "다시 시도 중 2/10" in retry["side"]
    clean = _smoke(tmp_path, "s/s1", [_session("s1")])
    assert "apierr" not in clean["dump"] and "오류" not in clean["ann"]
    # 홈 표: 오류 세션의 상태 칩은 '끝났어요' 이 아니라 ⚠ 오류
    home = _smoke(tmp_path, "", [_session("s1", status="ended", apiIssue=issue)], extra=_start())
    assert "<span.tagx.err>" in home["dump"] and "⚠ 오류 · 로그인이 풀렸어" in home["text"] and "<span.tag.ok>" not in home["dump"]
    # 혼자 있는 [자세히] 는 테두리 단추로 보인다(#900: quiet-edge 는 밝은 판에서 글자만 보였다)
    assert "<button.ui-btn.pill.line>" in got["dump"] and "<button.ui-btn.pill.line.quiet-edge>" not in got["dump"].split("apierr", 1)[1].split("</div", 1)[0]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_api_error_holds_next_step_until_login_or_limit(tmp_path):
    """#900: 로그인 풀림·사용 한도·쓸 수 없는 모델이면 다음 단계 [실행] 대신 '먼저 할 일' 을 두고, 넘길 수도 있다. 다른 오류는 막지 않는다."""
    chat = [{"t": 1, "role": "me", "text": "해 줘"}]
    for kind, title in (("auth", "로그인한 뒤 이어서 해요"), ("limit", "한도가 풀린 뒤 이어서 해요"), ("model", "다른 모델로 새로 시작해요")):
        got = _smoke(tmp_path, "s/s1", [_session("s1", apiIssue={"kind": kind, "t": 5}, chat=chat)])
        assert "<div.nextstep.ask>" in got["dump"] and title in got["text"] and "다시 멈춰" in got["text"], kind
        assert "답 기다림" not in got["text"] and "⚠ 오류 · 먼저 할 일" in got["text"], kind
    skipped = _smoke(tmp_path, "s/s1", [_session("s1", apiIssue={"kind": "auth", "t": 5}, chat=chat)], actions=[{"click": "[data-hold-skip]"}])
    assert "답 기다림" in skipped["text"] and "로그인한 뒤 이어서 해요" not in skipped["text"]
    nopick = _smoke(tmp_path, "s/s1", [_session("s1", apiIssue={"kind": "auth", "t": 5}, chat=chat, flowId=None, flowName=None, flowSteps=[], stepIndex=0)])
    assert "로그인한 뒤 이어서 해요" in nopick["text"] and "어떤 일이에요?" not in nopick["text"] and "그래도 먼저 일 고르기" in nopick["text"]
    other = _smoke(tmp_path, "s/s1", [_session("s1", apiIssue={"kind": "other", "t": 5}, chat=chat)])
    assert "먼저 할 일" not in other["text"] and "답 기다림" in other["text"]  # 일시적일 수 있는 서버 오류는 다시 해 볼 수 있다
    # 한도가 apiIssue 없이 rateLimit(rejected) 로만 와도 같다
    rl = _smoke(tmp_path, "s/s1", [_session("s1", rateLimit={"status": "rejected", "t": 6, "resetsAt": 4102444800}, chat=chat)])
    assert "한도가 풀린 뒤 이어서 해요" in rl["text"]
    # 모델 오류 안내는 없는 '설정' 이 아니라 새 작업의 고급 설정을 가리킨다
    model = _smoke(tmp_path, "s/s1", [_session("s1", apiIssue={"kind": "model", "t": 5}, chat=chat)])
    assert "설정에서 다른 모델로" not in model["text"] and "고급 설정" in model["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_work_screen_new_task_has_kinds_flow_and_advanced_fold(tmp_path):
    got = _smoke(tmp_path, "new", [], extra={"GET /api/folders/last": {"path": "C:/w/proj"}})
    text = got["text"]
    assert text.startswith("새 작업무엇을 할까요?")
    for kind in ("요구사항정의서", "개발 Spec", "사용자 매뉴얼", "CTS 관리대장", "Role 정리", "개발하기", "설정하기", "ATC 지적 고치기", "작은 수정", "잘 모르겠어"):
        assert kind in text, kind
    assert got["dump"].count("<button.ui-row-button.kind") == 9  # 시안 G-05 의 아홉 칸. 설정하기·표준 기능은 "그 밖의 종류" 줄(칸 줄 수가 시안과 같게)
    assert "그 밖의 종류" in text and "<div.kinds-more" in got["dump"]
    for need in ("하고 싶은 일을 한두 줄로", "참고 파일(회의록 · 고객 메일 · 기존 양식)", "진행 순서", "작업 폴더는 이 프로젝트로 자동으로 정해져요.", "작업 시작하기", "고급 설정 (모델 · 생각 깊이 · 권한)", "권한 모드"):
        assert need in text, need
    assert "/harness:" not in text.split("진행 순서")[1].split("작업 폴더")[0]  # 순서 칸은 스킬 명령이 아니라 쉬운 말
    # 시안 순서: 고급 설정은 작업 시작 줄 아래
    assert text.index("작업 시작") < text.index("고급 설정")
    assert "<details.more>" in got["dump"]  # 모델·생각 깊이·권한은 접힌 "고급" 안에 그대로 있다


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_new_task_has_folder_pick_button_and_attach(tmp_path):
    """새 작업 화면(#1038): 클립 단추는 "작업 폴더에서 고르기", 내 컴퓨터의 그림·PDF 는 첨부 단추. 눌러도 @ 는 하나만 남는다.
    가짜 화면(console_ui_smoke.js)은 Post 새 작업 배치(classList)를 그리지 못해 Sauce 만 본다. Post 는 실제 브라우저로 확인했다."""
    acts = [{"click": ".refbox"}, {"read": "#brief"}, {"click": ".refbox"}, {"read": "#brief"}]
    got = _smoke(tmp_path, "new", [], extra={"GET /api/folders/last": {"path": "C:/w/proj"}}, actions=acts)
    assert "작업 폴더에서 고르기" in got["text"] and "그림(png·jpg·gif·webp)과 PDF 만 붙일 수 있어" in got["text"]
    assert "<span.attach-pick>" in got["dump"] and "<textarea.textarea" in got["dump"] and "<div.attach-box" in got["dump"]
    assert got["values"] == ["@", "@"]  # 두 번 눌러도 "@ @" 가 되지 않는다(목록 열고 닫기는 브라우저 실측)
    assert [x for x in got["posts"] if "/start" in x[1]] == []


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_new_task_start_sends_no_attachments_key_when_none_attached(tmp_path):
    got = _smoke(tmp_path, "new?id=A1", [_session("s9")], extra=_review_extra(_CONFIDENT_FLOW), actions=[{"click": ".pill.dark.big"}])
    body = json.loads([x[2] for x in got["posts"] if "/start" in x[1]][0])
    assert "attachments" not in body


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_new_task_file_list_request_is_not_queued_behind_other_gets():
    src = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "UNQUEUED_GET = /^\\/api\\/files\\?/" in src and "UNQUEUED_GET.test(path)" in src
    assert "'/api/files' + qs(" in src  # 목록 요청은 이 주소 모양이라 줄 세우지 않는 규칙에 걸린다


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_new_task_default_folder_priority(tmp_path):
    """기본 폴더: 세션에서 왔으면 그 세션 → 마지막으로 시작한 폴더 → 없으면 기본값 없이 목록 펼침. 최근 폴더 첫 줄·다른 세션은 쓰지 않는다. (#667)"""
    other = _session("s9", cwd="C:/other/busy")  # 방금까지 움직인 다른 저장소 세션
    mine = _session("s1", cwd="C:/mine/repo")
    recent = {"GET /api/folders/recent": {"folders": ["C:/other/busy", "C:/mine/repo"]}}
    # 1) 세션 화면에서 왔다
    got = _smoke(tmp_path, "new?from=s1", [other, mine], extra=dict(recent, **{"GET /api/folders/last": {"path": "C:/last/one"}}))
    assert "repo" in got["head"] and "one" not in got["head"] and "작업 폴더는 이 프로젝트로 자동으로 정해져요." in got["text"]  # 프로젝트 이름은 헤더(경로 조각이 아니라 이름)
    assert "GET /api/folders/last" not in got["calls"]  # 세션 폴더가 있으면 서버 기억을 묻지 않는다
    # 2) 그냥 새 작업: 서버가 기억한 마지막 폴더
    got = _smoke(tmp_path, "new", [other, mine], extra=dict(recent, **{"GET /api/folders/last": {"path": "C:/last/one"}}))
    assert "one" in got["head"] and "바꾸기" in got["text"] and "프로젝트를 고르" not in got["text"]
    # 3) 둘 다 없으면 기본값 없이 "폴더를 골라 줘 [고르기]" 한 줄(최근 폴더 첫 줄을 쓰지 않는다). 목록은 처음부터 펼치지 않는다(시안 G-05, #721)
    got = _smoke(tmp_path, "new", [other, mine], extra=dict(recent, **{"GET /api/folders/last": {"path": None}}))
    assert "작업 폴더를 골라 주세요." in got["text"] and "busy" not in got["head"] and "고르기" in got["text"] and "닫기" not in got["text"]
    assert "C:/other/busy" not in got["text"]  # 후보 목록은 [고르기] 를 눌러야 보인다
    # 4) 새 세션 버튼은 세션 화면에서만 출처 세션을 넘긴다
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "'/new?from=' + encodeURIComponent(sid)" in app and app.count("link(newHref(),") == 5  # 헤더 메뉴 · 목록 아래 + 새 세션 · 접힌 레일 + · Post 레일 새 작업 · Post 목록 아래 + 새 세션
    assert "recent[0]" not in app


def _folder_rows():
    return {"GET /api/folders/recent": [
        {"path": "C:/p/ready2", "name": "ready2", "ready": "yes", "sessions": 2},
        {"path": "C:/p/ready0", "name": "ready0", "ready": "yes", "sessions": 0},
        {"path": "C:/p/needs", "name": "needs", "ready": "no", "sessions": 0},
        {"path": "C:/p/busy", "name": "busy", "ready": "unknown", "checking": True, "sessions": 0},
        {"path": "C:/p/unk", "name": "unk", "ready": "unknown", "checking": False, "sessions": 0}],
        "GET /api/folders/last": {"path": None}}


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_new_task_folder_cards_show_ready_chips_without_blurring_unknown(tmp_path):
    """폴더 카드 칩(시안 02): 준비됨 · 세션 n / 준비됨 / 준비 필요 / 확인하는 중 / 확인 못 함. 읽지 못한 것은 준비됨도 준비 필요도 아니다."""
    got = _smoke(tmp_path, "new", [], extra=_folder_rows(), actions=[{"click": "[data-folder-toggle]"}])  # 목록은 [고르기] 를 눌러야 펼친다(#721)
    assert re.findall(r"<span\.chip2([\w.]*)>", got["dump"]) == [".ok", ".ok", ".warn", "", ".unk"]
    # 카드 한 장마다 이름 · 경로 · 칩 순서로 글이 이어진다(가짜 DOM 의 dump 는 text 속성 글을 안 보여 줘 본문 글로 본다)
    text = got["text"]
    for card in ("ready2C:/p/ready2준비됨 · 세션 2", "ready0C:/p/ready0준비됨NE","needsC:/p/needs준비 필요", "busyC:/p/busy확인하는 중", "unkC:/p/unk확인 못 함"):
        assert card in text, card
    # 옛 서버 응답(ready 키 없음)은 준비됨으로 치지 않는다
    old = _smoke(tmp_path, "new", [], extra={"GET /api/folders/recent": {"folders": ["C:/w/proj"]}, "GET /api/folders/last": {"path": None}}, actions=[{"click": "[data-folder-toggle]"}])
    assert re.findall(r"<span\.chip2([\w.]*)>", old["dump"]) == [".unk"] and "projC:/w/proj확인 못 함" in old["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_new_task_first_pick_of_unready_folder_shows_prepare_screen_and_make_starts_scaffold(tmp_path):
    shown = {"GET /api/folders/intro": {"ready": "no", "seen": False, "show": True, "canSetup": True}, "POST /api/folders/intro/seen": {"seen": True}}
    pick = [{"click": "[data-folder-toggle]"}, {"click": ".folder-opt", "index": 2}]
    got = _smoke(tmp_path, "new", [], extra=dict(_folder_rows(), **shown), actions=pick)
    text = got["text"]
    for need in ("프로젝트 준비", "needs 준비하기", "이 폴더엔 아직 하네스 구조가 없어요", "먼저 할 일", "표준 구조를 만들까요? 한 번만 하면 돼요",
                 "만들고 나면 GitHub에 올려서 팀 승인을 받아요. 그다음부터 문서를 쓸 수 있어요.", "만들기", "닫기", "만들어지는 것",
                 "templates/", "고객 양식 넣는 곳", "rules/", "문서 검사 기준", "docs/ssot/", "요구사항정의서 자리", "audit/", "변경 기록",
                 "만든 뒤 할 일", "고객 양식 파일을 templates/에 넣기", "GitHub에 올려 승인받기", "첫 작업 시작"):
        assert need in text, need
    assert "하고 싶은 일을 한두 줄로" not in text and "<select" not in got["dump"]
    assert any(p[:2] == ["POST", "/api/folders/intro/seen"] and "C:/p/needs" in p[2] for p in got["posts"])  # 보여 줬다고 서버에 남긴다
    # [만들기] -> 그 폴더에서 scaffold 도구로 새 작업을 시작한다(입력칸에 도구를 넣고 분석을 시작하는 기존 경로)
    made = _smoke(tmp_path, "new", [], extra=dict(_folder_rows(), **shown), actions=pick + [{"click": "[data-intro-make]"}])
    new = [p for p in made["posts"] if p[1] == "/api/new"]
    assert len(new) == 1 and "/harness:scaffold" in new[0][2] and "C:/p/needs" in new[0][2], new
    # [나중에] -> 원래 새 작업 화면으로 돌아가고 작업을 시작하지 않는다
    later = _smoke(tmp_path, "new", [], extra=dict(_folder_rows(), **shown), actions=pick + [{"click": "[data-intro-later]"}])
    assert "하고 싶은 일을 한두 줄로" in later["text"] and "needs" in later["head"] and "작업 폴더는 이 프로젝트로 자동으로 정해져요." in later["text"] and "프로젝트 준비" not in later["text"]
    assert not [p for p in later["posts"] if p[1] == "/api/new"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_new_task_prepare_screen_for_non_admin_says_ask_admin_without_make_button(tmp_path):
    """준비 안 된 폴더: 관리자가 아니면(false) [만들기]·만들어지는 것 칸 없이 관리자에게 말하라고만 한다. 확인 못 함(null)은 그 사실을 문구 끝에 붙인다."""
    pick = [{"click": "[data-folder-toggle]"}, {"click": ".folder-opt", "index": 2}]
    base = {"ready": "no", "seen": False, "show": True}
    for can, tail in ((False, ""), (None, " (관리자인지 확인하지 못했어요)")):
        extra = dict(_folder_rows(), **{"GET /api/folders/intro": dict(base, canSetup=can), "POST /api/folders/intro/seen": {"seen": True}})
        got = _smoke(tmp_path, "new", [], extra=extra, actions=pick)
        assert "이 폴더는 아직 하네스 준비가 안 됐어요. 관리자에게 준비해 달라고 말해 주세요." + tail in got["text"], can
        for gone in ("만들기", "표준 구조를 만들까", "만들어지는 것", "만든 뒤 할 일", "닫기"):
            assert gone not in got["text"], (can, gone)
        assert "[data-intro-make]" not in got["dump"] and "확인" in got["text"]
        # [확인] -> 원래 새 작업 화면으로 돌아가고 작업을 시작하지 않는다
        back = _smoke(tmp_path, "new", [], extra=extra, actions=pick + [{"click": "[data-intro-ok]"}])
        assert "하고 싶은 일을 한두 줄로" in back["text"] and not [x for x in back["posts"] if x[1] == "/api/new"]
    assert "(관리자인지 확인하지 못했어요)" not in _smoke(tmp_path, "new", [], extra=dict(_folder_rows(), **{"GET /api/folders/intro": dict(base, canSetup=False), "POST /api/folders/intro/seen": {"seen": True}}), actions=pick)["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_new_task_prepare_screen_shows_checking_line_then_switches_when_admin_is_known(tmp_path):
    """서버가 관리자 여부를 읽는 중이면(adminChecking) 03 은 바로 뜨되 한 줄만 보이고, 다시 물어 결과가 오면 바뀐다. 최종 화면을 그린 뒤에만 seen 을 한 번 남긴다."""
    pick = [{"click": "[data-folder-toggle]"}, {"click": ".folder-opt", "index": 2}]
    checking = {"ready": "no", "seen": False, "show": True, "canSetup": None, "adminChecking": True}
    extra = dict(_folder_rows(), **{"GET /api/folders/intro": checking, "POST /api/folders/intro/seen": {"seen": True}})
    now = _smoke(tmp_path, "new", [], extra=extra, actions=pick)
    assert "관리자인지 확인하는 중이에요." in now["text"] and "프로젝트 준비" in now["text"] and "needs 준비하기" in now["text"]
    for gone in ("만들기", "확인하지 못했어", "표준 구조를 만들까", "만들어지는 것"):
        assert gone not in now["text"], gone
    assert "[data-intro-ok]" not in now["dump"] and not [p for p in now["posts"] if p[1] == "/api/folders/intro/seen"]  # 단추도 seen 도 아직 없다
    for can, want, tail in ((True, "표준 구조를 만들까요? 한 번만 하면 돼요", ""), (False, "관리자에게 준비해 달라고 말해 주세요.", ""), (None, "관리자에게 준비해 달라고 말해 주세요.", "(관리자인지 확인하지 못했어요)")):
        done = {"ready": "no", "seen": False, "show": True, "canSetup": can, "adminChecking": False}
        got = _smoke(tmp_path, "new", [], extra=extra, actions=pick + [{"set": {"GET /api/folders/intro": done}}, {"wait": 1800}])
        assert want in got["text"] and "확인하는 중이에요" not in got["text"] and tail in got["text"], can
        assert len([p for p in got["posts"] if p[1] == "/api/folders/intro/seen"]) == 1, can
    # 10번을 다시 물어도 못 읽으면 확인 못 함 화면(여기선 시간을 줄일 수 없어 코드 상수만 확인한다)
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "INTRO_MAX_TRIES = 10" in app and "setTimeout(function () { askIntro(p); }, 1500)" in app


def _review_extra(flow, **kw):
    """분석이 끝난 새 작업 화면(new?id=A1)을 흉내 내는 서버 답."""
    return dict({"GET /api/new/A1": {"status": "ready", "cwd": "C:/w/proj", "text": "요구사항을 쓰자", "result": {
        "understood": "요구사항을 이해했어", "candidates": [], "extraQuestions": [], "flow": flow}},
        "POST /api/new/A1/start": {"id": "s9"}}, **kw)


_CONFIDENT_FLOW = {"id": "srs", "name": "요구사항", "confident": True, "reason": "r"}
_UNSURE_FLOW = {"id": "xx", "name": "이름X", "confident": False, "alternativeId": "yy", "alternativeName": "이름Y", "reason": "r"}


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_new_task_start_success_moves_to_the_session_screen(tmp_path):
    got = _smoke(tmp_path, "new?id=A1", [_session("s9")], extra=_review_extra(_CONFIDENT_FLOW), actions=[{"click": ".pill.dark.big"}])
    assert [x[1] for x in got["posts"] if "/start" in x[1]] == ["/api/new/A1/start"]
    assert got["path"] == "/s/s9" and "작업을 시작했어" not in got["text"] and "작업 화면으로 이동" not in got["text"]
    # 시작 답에 id 가 없으면 옛 링크 한 줄로 남는다(이동할 곳을 모른다)
    noid = _smoke(tmp_path, "new?id=A1", [], extra=_review_extra(_CONFIDENT_FLOW, **{"POST /api/new/A1/start": {}}), actions=[{"click": ".pill.dark.big"}])
    assert noid["path"] == "/new" and "작업을 시작했어요." in noid["text"] and "작업 화면으로 이동" in noid["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_new_task_unsure_classification_blocks_start_until_user_picks_and_uses_server_names(tmp_path):
    extra = _review_extra(_UNSURE_FLOW)
    got = _smoke(tmp_path, "new?id=A1", [], extra=extra)
    assert "어느 쪽에 더 가까운지 위에서 먼저 골라 주세요." in got["text"]
    assert "이름X" in got["text"] and "이름Y" in got["text"] and "xx" not in got["text"] and "yy" not in got["text"]  # id 대신 서버가 준 이름
    assert got["ariaDisabled"] == ["이대로 시작하기"] and "이대로 시작하기" not in got["disabledButtons"]  # disabled 가 아니라 aria-disabled
    # 막힌 단추를 누르면 시작하지 않고 고르는 카드로 화면을 옮기고 그 안 첫 단추에 초점을 둔다
    pressed = _smoke(tmp_path, "new?id=A1", [], extra=extra, actions=[{"click": ".pill.dark.big"}])
    assert not [x for x in pressed["posts"] if "/start" in x[1]] and pressed["scrolled"] == [["flowchoose", '{"block":"center"}']] and pressed["active"] == ["button", "xx"]
    # 칩을 고르면 풀려서 시작된다
    picked = _smoke(tmp_path, "new?id=A1", [_session("s9")], extra=extra, actions=[{"click": "[data-flow=yy]"}, {"click": ".pill.dark.big"}])
    assert [x[1] for x in picked["posts"] if "/start" in x[1]] == ["/api/new/A1/start"] and picked["path"] == "/s/s9"
    # 확신하는 분류는 막지 않는다
    assert _smoke(tmp_path, "new?id=A1", [], extra=_review_extra(_CONFIDENT_FLOW))["ariaDisabled"] == []


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_new_task_unknown_kind_says_ai_decides_the_order_and_same_folder_warning_counts_only_working_sessions(tmp_path):
    unknown = [{"click": "[data-kind]", "index": 8}]  # 종류 칸 아홉 개 중 아홉째가 '잘 모르겠어'
    got = _smoke(tmp_path, "new", [], extra={"GET /api/folders/last": {"path": "C:/w/proj"}}, actions=unknown)
    assert "AI가 요청을 읽고 어떤 순서로 할지 정해 줘요." in got["text"] and "그 도구 스킬로 바로 시작해" not in got["text"]
    tool = _smoke(tmp_path, "new", [], extra={"GET /api/folders/last": {"path": "C:/w/proj"}}, actions=[{"click": "[data-kind]", "index": 2}])  # 사용자 매뉴얼
    assert "이 종류는 정해진 순서 없이 그 도구 스킬로 바로 시작해요." in tool["text"]  # 도구 스킬 종류는 그대로
    last = {"GET /api/folders/last": {"path": "C:/w/proj"}}
    for status, warn in (("idle", False), ("waiting", False), ("ended", False), ("running", True), ("starting", True)):
        got = _smoke(tmp_path, "new", [_session("s1", status=status)], extra=last)
        assert ("다른 세션이 일하고 있어" in got["text"]) is warn, status


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_new_task_prepare_screen_not_shown_when_seen_ready_or_unknown(tmp_path):
    for state in ({"ready": "no", "seen": True, "show": False}, {"ready": "yes", "seen": False, "show": False},
                  {"ready": "unknown", "seen": False, "show": False}):
        got = _smoke(tmp_path, "new", [], extra=dict(_folder_rows(), **{"GET /api/folders/intro": state}), actions=[{"click": "[data-folder-toggle]"}, {"click": ".folder-opt", "index": 2}])
        assert "하고 싶은 일을 한두 줄로" in got["text"] and "준비하기" not in got["text"], state
        assert not [p for p in got["posts"] if p[1] == "/api/folders/intro/seen"], state
    # 안내를 못 읽으면(오류) 막지 않고 원래 화면으로 간다
    err = _smoke(tmp_path, "new", [], extra=_folder_rows(), actions=[{"click": "[data-folder-toggle]"}, {"click": ".folder-opt", "index": 2}])
    assert "하고 싶은 일을 한두 줄로" in err["text"] and "준비하기" not in err["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_docs_screen_groups_files_and_has_menu(tmp_path):
    got = _smoke(tmp_path, "docs", [_session("s1")])
    for need in ("내가 만든 문서", "아직 고객 양식으로 내보낸 산출물이 없어요."):  # #1067: 기본 시험 세션의 파일은 SRS.md 하나뿐이라 양식 파일이 없다
        assert need in got["text"], need
    assert "SRS.md" not in got["text"] and "요구사항 · 설계" not in got["text"]
    assert "산출물" in got["head"] and "GET /api/sessions/s1/files?cache=1" in got["calls"]  # 새 서버 API 없이 세션별 문서 목록을 모은다(서버 기억을 쓰는 ?cache=1, #793)


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_settings_screen_matches_design(tmp_path):
    got = _smoke(tmp_path, "settings", [_session("s1")])
    text, dump = got["text"], got["dump"]
    for need in ("보기와 알림", "글자 크기", "작게", "보통", "크게", "AI가 묻는 범위", "연결 상태", "GitHub", "하네스 버전", "프로젝트", "고급", "AI 모델", "생각 깊이"):
        assert need in text, need
    assert dump.count("<button.ui-segment.scale>") == 3 and dump.count("<button.ui-radio.radio>") >= 1  # 시안 .seg / .radio 모양, 기본 위젯 없음
    assert "<select" not in dump and "<input" not in dump
    assert "화면 밝기" not in text  # 다크 한 벌뿐이라 넣지 않았다
    assert dump.count("<button.ui-switch.swrow>") == 4 and "답을 기다리는 일이 생기면" in text and "헤더에 계정 한도 보이기" in text  # 알림 스위치 셋(#651, 별도 시험에서 본다) + 한도 표시 하나(#1039)
    assert "연결돼 있어" in text and "준비 여부 확인 못 함" in text  # 조건 값이 없으면 준비됐다고 단정하지 않는다


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_settings_ask_range_has_three_steps_tied_to_server_and_default_permission_has_auto(tmp_path):
    perms = {"GET /api/models": {"options": [{"value": "", "label": "기본"}], "effortOptions": [{"value": "", "label": "기본"}],
                                 "permissionOptions": [{"value": "", "label": "기본(그때그때 확인)"}, {"value": "acceptEdits", "label": "파일 고치기는 자동 허용"},
                                                       {"value": "plan", "label": "계획만 세우기"}, {"value": "auto", "label": "알아서 하되 위험한 건 AI가 막기"}]}}
    got = _smoke(tmp_path, "settings", [_session("s1")], extra=dict(perms, **{"GET /api/settings/ask": {"level": "needed"}}))
    text, dump = got["text"], got["dump"]
    for need in ("AI가 묻는 범위", "꼭 필요할 때만 (권장)", "문서를 바꿀 때마다", "모든 명령마다",
                 "어떤 걸 골라도 위험한 일(main에 바로 올리기 · 강제 덮어쓰기 · SAP 운영 쓰기)은 하네스가 막아요."):
        assert need in text, need
    # 시안 G-19: 설정엔 "AI가 묻는 범위" 하나만. 권한 모드(계획만·auto 포함)는 새 작업 고급 설정에서 고른다
    assert "기본 권한" not in text and "data-perm-opt" not in dump
    new = _smoke(tmp_path, "new", [], extra=perms)
    assert "권한 모드" in new["text"] and new["dump"].count("<select.ui-field.input>") == 3 and "ptop-combo" not in new["dump"]  # 새 작업 고급 설정의 모델 · 에포트 · 권한 모드(선택지는 /api/models). smoke 는 Sauce 라 셋 다 기본 select(R-SAUCE-1). Post 의 직접 그린 칸은 부품 종류 검사(test_console_ui_render.py 상시 절)가 잰다
    assert "GET /api/settings/ask" in got["calls"]
    assert text.count("꼭 필요할 때만") == 1
    # 단계를 누르면 서버에 저장한다
    pick = _smoke(tmp_path, "settings", [_session("s1")], extra=dict(perms, **{"GET /api/settings/ask": {"level": "needed"}, "PUT /api/settings/ask": {"level": "edits"}}),
                  actions=[{"click": "[data-ask-opt=edits]"}])
    assert any(p[0] == "PUT" and p[1] == "/api/settings/ask" and '"level":"edits"' in p[2].replace(" ", "") for p in pick["posts"]), pick["posts"]
    # 서버가 설정 파일을 못 읽어 가장 엄격한 단계로 물러났으면 그 이유를 보인다
    strict = _smoke(tmp_path, "settings", [_session("s1")], extra=dict(perms, **{"GET /api/settings/ask": {"level": "all", "problem": "설정을 읽지 못해 모든 명령마다 물어요"}}))
    assert "설정을 읽지 못해 모든 명령마다 물어요" in strict["text"]
    assert "설정을 읽지 못해" not in text  # 정상이면 안 보인다
    # 서버 설정을 읽지 못하면 고르지 못하게 둔다(고른 척하지 않는다)
    broken = _smoke(tmp_path, "settings", [_session("s1")], extra=perms)
    assert "묻는 범위를 읽지 못했어요" in broken["text"]
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "value: 'bypassPermissions'" not in app and "dangerously-skip-permissions" not in app  # bypass 는 고를 수 없다


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_header_project_follows_the_folder_on_screen(tmp_path):
    other = _session("s1", cwd="C:/other/templete-func", repo="templete-func")
    got = _smoke(tmp_path, "new", [other], extra={"GET /api/folders/last": {"path": "C:/w/proj"}})
    assert "proj" in got["head"] and "w/proj" not in got["head"] and "templete-func" not in got["head"]  # 새 작업은 고른 작업 폴더를 따른다(가장 위 세션 것이 아니다)
    got = _smoke(tmp_path, "s/s1", [other])
    assert "templete-func" in got["head"]
    got = _smoke(tmp_path, "settings", [other, _session("s2", cwd="C:/w/proj")])
    assert "templete-func" not in got["head"] and "proj" not in got["head"].replace("프로젝트", "")  # 프로젝트가 여럿이면 비운다


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_session_screen_checks_card_blocked_card_and_fold(tmp_path):
    checks = [{"id": "sync", "state": "done"}, {"id": "version", "state": "pending"}]
    got = _smoke(tmp_path, "s/s1", [_session("s1", startChecks=checks, flowPr=dict(_PR, checks="fail"))])
    dump, text = got["dump"], got["text"]
    assert dump.index("<section.light.talk>") < dump.index("<div.msgs>") < dump.index("<div.q.startchecks>") < dump.index("<div.msgs-list>")  # 시작 점검은 대화 맨 위 ✓ 줄 카드(같은 .msgs 안)
    assert "<div.crow.ok>" in dump and "<div.crow.todo>" in dump and "시작 점검 · 자동" in text
    assert "<div.q.prcard.blocked>" in dump and "✕ 막힘" in text and "<div.q.prcard.unsure>" not in dump  # (아래 표시 약속 범례에도 같은 글이 있어 카드 모양으로 가린다)
    # 시안에 없는 옛 칸은 모두 "자세히" 안으로 접힌다(기능은 그대로)
    fold = dump.index("<details.more.fold>")
    assert "ptop-combo" not in dump  # Sauce 세션 화면의 권한 모드는 main 의 기본 select(R-SAUCE-1)
    for block in ("<section.toolsrow>", "<select.input>", "<section.mt-64>", "<details.tech>"):  # 도구 줄 · 권한 모드 · 기록 · 기술 정보(smoke 는 Sauce 라 권한 모드는 기본 select)
        assert dump.count(block) == 1 and dump.index(block) > fold, block
    for need in ("자세히 (도구", "권한 모드", "이 세션에서 일어난 일", "기술 정보 보기"):
        assert need in text, need
    assert dump.index("<section.light.talk>") < fold
    got = _smoke(tmp_path, "s/s1", [_session("s1", flowPr=dict(_PR, checks="none"))])
    assert "<div.q.prcard.unsure>" in got["dump"] and "? 확인 못 함" in got["text"] and "통과도 실패도 아니에요" in got["text"]


def test_third_chunk_css_and_legend():
    css = sauce_css("app.css")
    for needle in (".q.blocked", ".q.unsure", ".tagx.fail", ".tagx.unk", ".seg button", ".radio", ".rd.on", ".dgrid", ".drow", ".chip2", ".legend", ".dresult", ".folder-opt.proj"):
        assert needle in css, needle
    assert "border: 2px solid var(--danger)" in css and "border: 2px dashed var(--st-unk)" in css  # 막힘 = 빨간 실선, 확인 못 함 = 보라 점선
    ui = (STATIC / "flow-ui.js").read_text(encoding="utf-8")
    assert "표시 약속" in ui and "✕ 막혔어요" in ui and "? 확인하지 못했어요" in ui and "답을 기다리는 일" in ui


def test_work_screen_css_blocks_and_responsive_rules():
    css = sauce_css("app.css")
    for needle in (".sess-grid", ".strip", ".msgs", ".ask", ".qopt", ".bad", ".todo", ".crow", ".flow", ".fs", ".docs-pane", "details.more"):
        assert needle in css, needle
    # 시안 .split: 넓을 때 옆, 좁을 때 줄바꿈으로 아래(flex-wrap)
    assert re.search(r"\.sess-grid \{ display: flex; flex-wrap: wrap; gap: 18px;", css) and ".sess-grid > .talk { flex: 999 1 480px;" in css
    assert re.search(r"@container shell \(max-width: 760px\) \{ \.iso \{ display: none; \} \}", css)  # 좁은 창에서는 층 그림을 숨긴다
    assert "details.more > summary::-webkit-details-marker { display: none; }" in css  # 접힘 삼각형은 직접 그린다


# 첫 화면(시안 01) 시험용 점검 결과
_OK_CHECKS = [{"id": "github", "name": "GitHub 연결", "state": "ok", "detail": "me"},
              {"id": "version", "name": "하네스 버전", "state": "ok", "detail": "0.10.168"},
              {"id": "claude", "name": "Claude Code 로그인", "state": "unknown", "detail": "확인하지 못했어요 · 콘솔이 로그인 상태를 읽을 수 없어"}]


def _start(**kw):
    return {"GET /api/start-checks": dict({"firstRun": False, "loading": False, "blocking": False, "newVersion": None, "checks": _OK_CHECKS}, **kw)}


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_intro_screen_first_run_and_blocking(tmp_path):
    got = _smoke(tmp_path, "", [_session("s1")], extra=_start(firstRun=True))
    text, dump = got["text"], got["dump"]
    for need in ("처음 열기", "Blueward Harness에 온 걸 환영해요", "GitHub 연결", "하네스 버전", "Claude Code 로그인", "확인하지 못했어요", "사용 방법", "프로젝트 고르기", "시작하기"):
        assert need in text, need
    assert "<div.crow.ok>" in dump and "<div.crow.unk>" in dump and "다시 점검" not in text  # 확인 못 함은 ? 줄, 문제로 치지 않는다
    assert "<div.ptitle>" not in dump and "<section.light.intro-box>" in dump  # 홈을 그리지 않고 가운데 판 하나(헤더·목록은 CSS 가 숨긴다)
    css = sauce_css("app.css")
    assert '#app[data-intro="1"] .top' in css and '#app[data-intro="1"] .side' in css
    blocked = [dict(_OK_CHECKS[0], state="fail", detail="로그인이 안 돼 있어요", fix="터미널에서 gh auth login 을 하고 다시 점검해 주세요.")] + _OK_CHECKS[1:]
    got = _smoke(tmp_path, "", [_session("s1")], extra=_start(blocking=True, checks=blocked))  # 첫 실행이 아니어도 막는 문제면 뜬다
    assert "먼저 고칠 것" in got["text"] and "gh auth login" in got["text"] and "다시 점검" in got["text"] and "<div.crow.fail>" in got["dump"]
    assert "시작하기" not in got["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_intro_not_shown_after_first_run_and_old_version_is_a_strip(tmp_path):
    got = _smoke(tmp_path, "", [_session("s1")], extra=_start())
    assert "처음 열기" not in got["text"] and "시작하기" not in got["text"]  # 이미 본 PC 는 홈이 그대로 열린다
    got = _smoke(tmp_path, "", [_session("s1", pendingRequestIds=["q1"])], extra=_start(newVersion="0.10.169"),
                 requests=[{"id": "q1", "sessionId": "s1", "kind": "permission", "status": "pending", "toolName": "Bash", "toolInput": {"command": "ls"}}])
    assert "하네스 새 버전 0.10.169" in got["ann"] and "/harness:update" in got["ann"] and "답 기다림" in got["ann"]  # 답을 기다리는 일 띠와 함께 둘 다 보인다
    got = _smoke(tmp_path, "settings", [_session("s1")], extra=_start())
    assert "처음 화면 다시 보기" in got["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_first_run_start_leads_to_project_pick_then_home_or_prepare_screen(tmp_path):
    """시안 G-01 -> G-02: [시작하기] 는 바로 홈이 아니라 프로젝트 고르기로 간다. 확정은 [이 프로젝트로]."""
    extra = dict(_folder_rows(), **_start(firstRun=True), **{"POST /api/folders/last": {"path": "C:/p/ready2", "name": "ready2"}, "POST /api/start-checks/seen": {"firstRun": False}})
    start = [{"click": "[data-intro-start]"}]
    got = _smoke(tmp_path, "", [], extra=extra, actions=start)
    text, dump = got["text"], got["dump"]
    for need in ("1단계 · 프로젝트", "어느 고객사 프로젝트에서 일할까요?", "최근에 쓴 폴더예요. 처음이면 GitHub에서 받은 고객사 저장소 폴더를 골라 주세요.",
                 "ready2C:/p/ready2준비됨 · 세션 2", "needsC:/p/needs준비 필요", "다른 폴더 찾아보기", "뒤로", "이 프로젝트로"):
        assert need in text, need
    assert "환영해" not in text and not got["posts"]  # 아직 아무것도 기억시키지 않았다
    assert "data-pick-ok" in (STATIC / "app.js").read_text(encoding="utf-8") and "disabled: !sel || busy" in (STATIC / "app.js").read_text(encoding="utf-8")  # 고르기 전에는 [이 프로젝트로] 가 막혀 있다
    assert "REready2" in text and "NEneeds" in text  # 머리글자: 한 단어면 앞 두 글자(시안 G-02: 단어가 둘이면 단어 첫 글자 HC·PC)
    # 시안 G-02: 첫 줄(가장 최근 폴더)이 처음부터 골라져 있어 아무것도 안 눌러도 [이 프로젝트로] 를 누를 수 있다
    pre = _smoke(tmp_path, "", [], extra=extra, actions=start + [{"click": "[data-pick-ok]"}])
    assert any("/api/folders/last" in str(p_) for p_ in pre["posts"]), pre["posts"]
    # 카드를 눌러도 확정되지 않는다
    sel = _smoke(tmp_path, "", [], extra=extra, actions=start + [{"click": "[data-pick-folder]", "index": 0}])
    assert not sel["posts"]
    # [이 프로젝트로] -> 마지막 폴더 기억 + 첫 실행 표시, 준비된 폴더면 홈으로
    ok = _smoke(tmp_path, "", [], extra=extra, actions=start + [{"click": "[data-pick-folder]", "index": 0}, {"click": "[data-pick-ok]"}])
    posts = [(p[0], p[1]) for p in ok["posts"]]
    assert ("POST", "/api/folders/last") in posts and ("POST", "/api/start-checks/seen") in posts
    assert "C:/p/ready2" in [p[2] for p in ok["posts"] if p[1] == "/api/folders/last"][0] and ok["path"] == "/"
    assert "1단계 · 프로젝트" not in ok["text"]
    # 준비 안 됨 + 안내를 아직 안 봤으면 새 작업 화면의 프로젝트 준비(03)
    shown = dict(extra, **{"GET /api/folders/intro": {"ready": "no", "seen": False, "show": True}, "POST /api/folders/intro/seen": {"seen": True},
                           "POST /api/folders/last": {"path": "C:/p/needs", "name": "needs"}})
    prep = _smoke(tmp_path, "", [], extra=shown, actions=start + [{"click": "[data-pick-folder]", "index": 2}, {"click": "[data-pick-ok]"}])
    assert prep["path"] == "/new" and "needs 준비하기" in prep["text"] and "이 폴더엔 아직 하네스 구조가 없어요" in prep["text"]
    # 안내를 이미 봤으면 홈
    seen = dict(shown, **{"GET /api/folders/intro": {"ready": "no", "seen": True, "show": False}})
    home = _smoke(tmp_path, "", [], extra=seen, actions=start + [{"click": "[data-pick-folder]", "index": 2}, {"click": "[data-pick-ok]"}])
    assert home["path"] == "/" and "준비하기" not in home["text"]
    # [뒤로] -> 01
    back = _smoke(tmp_path, "", [], extra=extra, actions=start + [{"click": "[data-pick-back]"}])
    assert "환영해" in back["text"] and "시작하기" in back["text"] and not back["posts"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_project_pick_without_recent_folders_and_settings_replay(tmp_path):
    empty = dict(_start(firstRun=True), **{"GET /api/folders/recent": {"folders": []}})
    got = _smoke(tmp_path, "", [], extra=empty, actions=[{"click": "[data-intro-start]"}])
    assert "다른 폴더 찾아보기" in got["text"] and "<div.inline-row>" not in got["dump"] and "사용" not in got["text"]  # 시안 G-02: 경로 입력칸 없이 찾아보기만(선택 창을 못 열 때만 입력칸) and "<button.folder-opt.proj>" not in got["dump"]
    # 설정의 "처음 화면 다시 보기" 도 01 부터 시작해 02 로 이어진다
    again = _smoke(tmp_path, "settings", [_session("s1")], extra=dict(_start(), **_folder_rows()), actions=[{"click": "[data-intro-again]"}, {"click": "[data-intro-start]"}])
    assert "어느 고객사 프로젝트에서 일할까요?" in again["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_empty_home_subtitle_names_the_remembered_ready_project(tmp_path):
    ready = dict(_folder_rows(), **{"GET /api/folders/last": {"path": "C:/p/ready2", "name": "ready2"}})
    assert "프로젝트 준비 끝 · ready2" in _smoke(tmp_path, "", [], extra=ready)["text"]
    needs = dict(_folder_rows(), **{"GET /api/folders/last": {"path": "C:/p/needs", "name": "needs"}})
    assert "프로젝트 준비 끝" not in _smoke(tmp_path, "", [], extra=needs)["text"]
    assert "Claude Code 세션을 시작하면" in _smoke(tmp_path, "", [], extra=_folder_rows())["text"]  # 기억한 폴더가 없으면 지금 문구 그대로


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_question_and_permission_screens_show_chat_and_say_box(tmp_path):
    chat = [{"t": 1, "role": "me", "text": "구매오더 앱 써 줘"}, {"t": 2, "role": "ai", "text": "두 가지만 물어볼게."}]
    q = {"id": "q1", "sessionId": "s1", "kind": "question", "status": "pending",
         "questions": [{"question": "얼마나 급해?", "header": "우선순위", "options": [{"label": "반드시 필요"}]}]}
    got = _smoke(tmp_path, "r/q1", [_session("s1", pendingRequestIds=["q1"], chat=chat)], [q])
    dump, text = got["dump"], got["text"]
    assert "구매오더 앱 써 줘" in text and "두 가지만 물어볼게." in text and "AI에게 말하기" in text
    assert text.index("구매오더 앱 써 줘") < text.index("얼마나 급해?") < text.index("답 보내기") < text.index("AI에게 말하기")  # 대화 -> 질문 카드 -> 답 보내기 -> 말하기
    assert "<input.ui-field.input.q-other>" in dump and "<label.sr-only>" in dump and "다른 답이 있으면 직접 적어 주세요" in text  # 보이는 글 없이 입력칸 하나(label 은 sr-only)
    # 보낼 수 없는 세션은 입력창이 막히고 이유가 보인다
    no = _smoke(tmp_path, "r/q1", [_session("s1", pendingRequestIds=["q1"], chat=chat, canSend=False, cannotSendReason="터미널에서 연 세션이라 콘솔에서 말할 수 없어.")], [q])
    assert "터미널에서 연 세션이라 콘솔에서 말할 수 없어." in no["text"]


def _wn(*versions, current="0.10.186"):
    return {"GET /api/whats-new": {"current": current, "seen": "0.10.180", "items": [{"version": v, "lines": ls} for v, ls in versions]}}


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_whats_new_card_text_and_ok_button_posts_seen(tmp_path):
    extra = dict(_start(), **_wn(("0.10.186", ["첫 줄이야"]), ("0.10.185", ["둘째 줄이야", "셋째 줄이야"])), **{"POST /api/whats-new/seen": {"seen": "0.10.186"}})
    got = _smoke(tmp_path, "", [_session("s1")], extra=extra)
    for need in ("하네스 새 소식", "첫 줄이야", "둘째 줄이야", "확인"):
        assert need in got["text"], need
    assert "0.10.186" not in got["text"] and "0.10.185" not in got["text"]  # 판 번호는 글로 보이지 않는다(#794)
    assert "펼치기" not in got["text"]
    done = _smoke(tmp_path, "", [_session("s1")], extra=extra, actions=[{"click": "[data-wn-ok]"}])
    assert ["POST", "/api/whats-new/seen", "{}"] in [list(p) for p in done["posts"]]
    assert "이번에 바뀐 것" not in done["text"] and "첫 줄이야" not in done["text"]  # 누르면 카드가 닫힌다


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_whats_new_card_hidden_when_empty_or_first_run_and_folds_long_lists(tmp_path):
    assert "이번에 바뀐 것" not in _smoke(tmp_path, "", [_session("s1")], extra=dict(_start(), **_wn()))["text"]  # 줄이 없으면 안 뜬다
    first = _smoke(tmp_path, "", [_session("s1")], extra=dict(_start(firstRun=True), **_wn(("0.10.186", ["첫 줄이야"]))))
    assert "첫 줄이야" not in first["text"] and "GET /api/whats-new" not in first["calls"]  # 첫 실행 화면이 뜨는 동안엔 묻지도 않는다
    long = dict(_start(), **_wn(("0.10.186", [f"가{i}줄" for i in range(5)]), ("0.10.185", [f"나{i}줄" for i in range(5)])))
    got = _smoke(tmp_path, "", [_session("s1")], extra=long)
    assert "가0줄" in got["text"] and "나0줄" not in got["text"] and "펼치기" in got["text"]
    more = _smoke(tmp_path, "", [_session("s1")], extra=long, actions=[{"click": "[data-wn-more]"}])
    assert "나0줄" in more["text"] and "펼치기" not in more["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_memory_banner_ring_and_unknown_cases(tmp_path):
    hot = {"tokens": 920000, "window": 1000000, "pct": 92}
    got = _smoke(tmp_path, "s/s1", [_session("s1", context=hot)])
    assert "이 세션 컨텍스트가 거의 찼어요 (92%)" in got["text"] and "새 세션으로 넘기기" in got["text"] and "계속하기" in got["text"]
    assert "<span.ring.pct.hot>" in got["sideDump"] and "기억92%" not in got["text"]  # 링(사이드바)은 빨강, 숫자 띠에 기억 칸은 없다
    # 80% 초과 90% 미만은 노랑 링, 배너는 없다
    got = _smoke(tmp_path, "s/s1", [_session("s1", context={"tokens": 850000, "window": 1000000, "pct": 85})])
    assert "<span.ring.pct.warn>" in got["sideDump"] and "컨텍스트가 거의 찼어요" not in got["text"]
    # 64% 는 기본 링
    got = _smoke(tmp_path, "s/s1", [_session("s1", context={"tokens": 640000, "window": 1000000, "pct": 64})])
    assert "<span.ring.pct>" in got["sideDump"] and "컨텍스트가 거의 찼어요" not in got["text"]
    # 창 크기를 모르면 % 없이 토큰 수만, 배너 없음
    got = _smoke(tmp_path, "s/s1", [_session("s1", context={"tokens": 241482, "window": None, "pct": None})])
    assert "컨텍스트가 거의 찼어요" not in got["text"] and "<span.ring.unk>" in got["sideDump"]
    # 읽지 못했으면 지금처럼 ? 와 확인 못 함
    got = _smoke(tmp_path, "s/s1", [_session("s1")])
    assert "<span.ring.unk>" in got["sideDump"] and "컨텍스트가 거의 찼어요" not in got["text"]
    # 터미널 세션은 넘기기 버튼 없이 안내만
    got = _smoke(tmp_path, "s/s1", [_session("s1", managed=False, context=hot)])
    assert "컨텍스트가 거의 찼어요" in got["text"] and "새 세션으로 넘기기" not in got["text"] and "/harness:handoff" in got["text"]
    # 홈 표의 기억 열
    got = _smoke(tmp_path, "", [_session("s1", context=hot)])
    assert "92%" in got["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_memory_banner_compact_button_states_and_chat_note(tmp_path):
    """#863: 콘솔 세션의 기억 배너와 자세히 > 기억 칸에 [요약해서 계속하기]. 일하는 중이에요·요약 중에는 보내지 않고, 터미널 세션엔 없다."""
    hot = {"tokens": 920000, "window": 1000000, "pct": 92}
    url = "POST /api/sessions/s1/compact"
    idle = _smoke(tmp_path, "s/s1", [_session("s1", context=hot)], extra={url: {"ok": True}}, actions=[{"click": ".mem-compact"}])
    assert "요약해서 계속하기" in idle["text"] and "새 세션으로 넘기기" in idle["text"]
    assert [p[1] for p in idle["posts"] if p[1].endswith("/compact")] == ["/api/sessions/s1/compact"]
    assert "컨텍스트 요약92% 사용(92만 토큰)" in idle["text"]  # 자세히 안의 기억 칸
    panel = _smoke(tmp_path, "s/s1", [_session("s1", context=hot)], extra={url: {"ok": True}}, actions=[{"click": "[data-compact]", "index": 1}])  # 0 은 배너, 1 은 자세히 안의 기억 칸
    assert any(p[1].endswith("/compact") for p in panel["posts"])
    working = _smoke(tmp_path, "s/s1", [_session("s1", status="running", context=hot)], extra={url: {"ok": True}}, actions=[{"click": ".mem-compact"}])
    assert not any(p[1].endswith("/compact") for p in working["posts"])  # 일하는 중이에요에는 보내지 않는다
    squeezing = _smoke(tmp_path, "s/s1", [_session("s1", status="running", currentAction="Compact", compact={"state": "running"}, context=hot)],
                       extra={url: {"ok": True}}, actions=[{"click": ".mem-compact"}])
    assert "컨텍스트를 요약하는 중이에요" in squeezing["text"] and "요약하는 중…" in squeezing["text"]
    assert not any(p[1].endswith("/compact") for p in squeezing["posts"])
    failed = _smoke(tmp_path, "s/s1", [_session("s1", context=hot, compact={"state": "failed", "reason": "x"})])
    assert "지난번 요약은 실패했어" in failed["text"]
    term = _smoke(tmp_path, "s/s1", [_session("s1", managed=False, context=hot)])
    assert "요약해서 계속하기" not in term["text"] and "/harness:handoff" in term["text"]
    chat = [{"t": 1, "role": "me", "text": "요약해 줘"}, {"t": 2, "role": "note", "text": "컨텍스트를 요약했어요 · 35,779 → 8,449 토큰", "tone": "ok"},
            {"t": 3, "role": "note", "text": "컨텍스트를 요약하지 못했어요", "tone": "bad"}]
    noted = _smoke(tmp_path, "s/s1", [_session("s1", chat=chat)])
    assert "컨텍스트를 요약했어요 · 35,779 → 8,449 토큰" in noted["text"] and "<div.reqnote.chat-note>" in noted["dump"] and "컨텍스트를 요약하지 못했어요" in noted["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_first_run_start_survives_reload_and_memory_banner_stays_closed(tmp_path):
    """#796: 시작하기 뒤 새로고침하면 01 이 아니라 02, 계속하기는 새로고침해도 닫은 채."""
    extra = dict(_folder_rows(), **_start(firstRun=True))
    started = _smoke(tmp_path, "", [], extra=extra, actions=[{"click": "[data-intro-start]"}])
    assert started["ls"].get("bh-intro-page") == "project"
    reloaded = _smoke(tmp_path, "", [], extra=extra, ls=started["ls"])
    assert "어느 고객사 프로젝트에서 일할까요?" in reloaded["text"] and "환영해" not in reloaded["text"]
    back = _smoke(tmp_path, "", [], extra=extra, ls=started["ls"], actions=[{"click": "[data-pick-back]"}])
    assert "환영해" in back["text"] and "bh-intro-page" not in back["ls"]
    done = _smoke(tmp_path, "", [], extra=dict(extra, **{"POST /api/folders/last": {"path": "C:/p/ready2", "name": "ready2"}, "POST /api/start-checks/seen": {"firstRun": False}}),
                  ls=started["ls"], actions=[{"click": "[data-pick-folder]", "index": 0}, {"click": "[data-pick-ok]"}])
    assert "bh-intro-page" not in done["ls"]
    # 기억 90% 배너: 계속하기 -> 새로고침해도 닫힘, 다른 세션은 그대로 뜬다
    hot = {"tokens": 920000, "window": 1000000, "pct": 92}
    first = _smoke(tmp_path, "s/s1", [_session("s1", context=hot)], actions=[{"click": ".mem-stay"}])
    assert "컨텍스트가 거의 찼어요" not in first["text"] and first["ls"].get("bh-mem-ok:s1") == "1"
    again = _smoke(tmp_path, "s/s1", [_session("s1", context=hot)], ls=first["ls"])
    assert "컨텍스트가 거의 찼어요" not in again["text"]
    other = _smoke(tmp_path, "s/s2", [_session("s2", context=hot)], ls=first["ls"])
    assert "컨텍스트가 거의 찼어요" in other["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_chat_draws_hook_block_cards_two_kinds_and_fix_button(tmp_path):
    chat = [{"t": 1, "role": "me", "text": "문서 써 줘"},
            {"t": 2, "role": "block", "hook": "pre_write_guard", "kind": "blocked", "tool": "Write",
             "text": "문서가 템플릿을 따르지 않습니다. 개요 절이 없습니다.\n자세한 위반 목록입니다.\n\n다음: 개요 절을 추가하십시오.", "fix": "개요 절을 추가하십시오."},
            {"t": 3, "role": "block", "hook": "stop-deliver", "kind": "cannot_check", "text": "엔진을 받지 못해 검사 불능입니다.", "fix": ""}]
    got = _smoke(tmp_path, "s/s1", [_session("s1", chat=chat)])
    text, dump = got["text"], got["dump"]
    assert "<div.bad.q.blocked>" in dump and "<div.bad.q.unsure>" in dump
    assert "✕ 막힘" in text and "하네스 검사가 막았어요 · 파일 쓰기 검사" in text
    assert "? 확인 못 함" in text and "검사를 못 해서 멈췄어요 · 마무리 확인" in text
    assert "문서가 템플릿을 따르지 않습니다." in text and "자세한 위반 목록입니다." not in text  # 첫 문장만 크게, 나머지는 접힘
    assert "고치는 법: 개요 절을 추가하십시오." in text
    # 시안 G-16 단추: 막힘 [그렇게 고치기] [직접 보기] [검사 원문] / 확인 못 함 [검사 다시 돌리기] [관리자에게 알리기]
    assert text.count("그렇게 고치기") == 1 and "직접 보기" in text and "검사 원문" in text
    assert "검사 다시 돌리기" in text and "관리자에게 알리기" in text
    assert "<button.ui-btn.pill.dark>" in dump and "<button.ui-btn.pill.dark.sm>" not in dump  # 보내는 단추는 시안의 진한 단추(보통 크기)
    unsent = _smoke(tmp_path, "s/s1", [_session("s1", chat=chat, canSend=False)])
    assert "그렇게 고치기" not in unsent["text"] and "검사 다시 돌리기" not in unsent["text"] and "✕ 막힘" in unsent["text"]
    assert "직접 보기" in unsent["text"] and "관리자에게 알리기" in unsent["text"]  # 보내지 않는 단추는 남는다
    mine = _smoke(tmp_path, "s/s1", [_session("s1", chat=chat)], actions=[{"click": "[data-block-self]"}])
    assert "직접 보기로 했어요." in mine["text"] and mine["text"].count("직접 보기") == 1  # 「직접 보기로 했어요.」 한 문장뿐 — 단추 「직접 보기」 는 사라진다
    unknown = _smoke(tmp_path, "s/s1", [_session("s1", chat=[dict(chat[1], hook="새_훅")])])
    assert "하네스 검사가 막았어요 · 새_훅" in unknown["text"]  # 이름표에 없는 한글 이름은 원래 이름
    english = _smoke(tmp_path, "s/s1", [_session("s1", chat=[dict(chat[1], hook="activation_gate", text="비활성 오브젝트가 있습니다. inactiveObjects 로 확인하십시오.", fix="inactiveObjects 로 확인하십시오.")])])
    assert "하네스 검사가 막았어요 · 활성화 확인" in english["text"] and "inactiveObjects" not in english["text"] and "activation_gate" not in english["text"]  # 영문 이름은 카드에 안 나온다(#794)
    opened = _smoke(tmp_path, "s/s1", [_session("s1", chat=[dict(chat[1], hook="activation_gate", text="비활성 오브젝트가 있습니다. inactiveObjects 로 확인하십시오.", fix="inactiveObjects 로 확인하십시오.")])], actions=[{"click": "[data-block-raw]"}])
    assert "inactiveObjects" in opened["text"]  # 원문은 [검사 원문] 안에만
    repo = _smoke(tmp_path, "s/s1", [_session("s1", chat=[dict(chat[1], hook="mcp_activation_tracker", text="계속되면 jaeheeMin/blueward-harness 저장소에 이슈로 알리십시오.", fix="")])])
    assert "jaeheeMin/blueward-harness" in repo["text"]  # 아는 이름만 바꾸고 저장소 이름은 그대로(#794)


_BLOCK = {"t": 2, "role": "block", "hook": "pre_write_guard", "kind": "blocked", "tool": "Write",
          "text": "문서가 템플릿을 따르지 않습니다. 개요 절이 없습니다.\n자세한 위반 목록입니다.\n\n다음: 개요 절을 추가하십시오.", "fix": "개요 절을 추가하십시오."}
_UNSURE = {"t": 3, "role": "block", "hook": "stop-deliver", "kind": "cannot_check", "text": "엔진을 받지 못해 검사 불능입니다.", "fix": ""}


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_block_card_body_shows_first_two_sentences_and_folds_the_rest(tmp_path):
    """시안 G-23: 막힘 카드 본문은 앞 두 문장, 셋째부터는 [검사 원문] 안에 접힌다."""
    three = dict(_BLOCK, text="첫째 문장입니다. 둘째 문장입니다. 셋째 문장입니다.", fix="")
    closed = _smoke(tmp_path, "s/s1", [_session("s1", chat=[three])])
    assert "첫째 문장입니다. 둘째 문장입니다." in closed["text"] and "셋째 문장입니다." not in closed["text"]
    opened = _smoke(tmp_path, "s/s1", [_session("s1", chat=[three])], actions=[{"click": "[data-block-raw]"}])
    assert "셋째 문장입니다." in opened["text"]
    one = _smoke(tmp_path, "s/s1", [_session("s1", chat=[dict(three, text="한 문장입니다.")])])
    assert "한 문장입니다." in one["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_blocked_session_shows_apart_from_my_turn_in_home_side_and_banner(tmp_path):
    """#790: 막힘(✕)·확인 못 함(?)은 홈 표·사이드바·맨 위 띠에서 답을 기다리는 일와 따로 보이고, 답을 기다리는 일 숫자에 섞이지 않는다."""
    sessions = [_session("s1", title="막힌 일", status="idle", lastBlock={"t": 2, "kind": "blocked", "open": True}),
                _session("s2", title="못 한 일", status="idle", lastBlock={"t": 3, "kind": "cannot_check", "open": True}),
                _session("s3", title="풀린 일", status="idle", lastBlock={"t": 4, "kind": "blocked", "open": False}),
                _session("s4", title="질문 일", status="waiting", pendingRequestIds=["q1"], lastBlock={"t": 5, "kind": "blocked", "open": True})]
    q = {"id": "q1", "sessionId": "s4", "kind": "question", "status": "pending", "toolName": "AskUserQuestion", "toolInput": {"questions": [{"question": "어느 쪽?", "options": [{"label": "가"}]}]}}
    got = _smoke(tmp_path, "", sessions, [q])
    text, dump = got["text"], got["dump"]
    assert "<span.tagx.fail>" in dump and "<span.tagx.unk>" in dump and "✕ 막혔어요" in text and "? 확인하지 못했어요" in text
    assert text.count("가서 보기") == 2 and "답을 기다리는 일1" in text  # 막힘 둘은 답을 기다리는 일 숫자에 안 들어가고, 묻는 요청이 있는 세션만 답을 기다리는 일
    assert "✕ 막힘 · 고친 뒤 이어서" in got["side"] and "? 확인 못 함 · 검사 결과 없음" in got["side"]  # 사이드바
    assert "막힌 일 1건 · 확인 못 함 1건" in got["ann"]  # 시안 G-16: 둘을 세되 초록 띠 한 줄
    assert "답 기다림 1건 · “질문 일” 세션이 답을 기다려요" in got["ann"]  # 제목에 조사가 바로 붙지 않는다
    # 풀린 막힘(뒤에 말이 이어짐)과 목록이 열림 여부를 안 알려 주는 옛 서버는 막힘으로 치지 않는다
    calm = _smoke(tmp_path, "", [_session("s3", status="idle", lastBlock={"t": 4, "kind": "blocked", "open": False}), _session("s5", status="idle", lastBlock={"t": 4, "kind": "blocked"})])
    assert "<span.tagx.fail>" not in calm["dump"] and "✕ 막힘" not in calm["ann"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_open_block_card_comes_before_flow_picker_and_has_next_steps(tmp_path):
    """#791: 막힘이 열려 있으면 플로우 선택·다음 단계보다 "고친 뒤 이어서" 안내가 먼저, 직접 보기 뒤 다음 할 일과 되돌리기, 원문·고치는 법 중복 없음."""
    chat = [{"t": 1, "role": "me", "text": "문서 써 줘"}, _BLOCK]
    got = _smoke(tmp_path, "s/s1", [_session("s1", chat=chat, flowId=None, flowName=None, flowSteps=[], stepIndex=0)])
    assert "막힌 걸 고친 뒤 이어서 해요" in got["text"] and "어떤 일이에요?" not in got["text"] and "그래도 먼저 일 고르기" in got["text"]
    skipped = _smoke(tmp_path, "s/s1", [_session("s1", chat=chat, flowId=None, flowName=None, flowSteps=[], stepIndex=0)], actions=[{"click": "[data-hold-skip]"}])
    assert "어떤 일이에요?" in skipped["text"] and "막힌 걸 고친 뒤 이어서 해요" not in skipped["text"]
    # 막힘이 풀리면(뒤에 AI 말) 안내가 사라진다
    solved = _smoke(tmp_path, "s/s1", [_session("s1", chat=chat + [{"t": 4, "role": "ai", "text": "고쳤어."}], flowId=None, flowName=None, flowSteps=[], stepIndex=0)])
    assert "막힌 걸 고친 뒤 이어서 해요" not in solved["text"] and "어떤 일이에요?" in solved["text"]
    # 직접 보기 뒤: 다음 할 일, [다 고쳤으니 이어서 하기], [다시 고르기]
    mine = _smoke(tmp_path, "s/s1", [_session("s1", chat=chat)], actions=[{"click": "[data-block-self]"}])
    assert "직접 보기로 했어요." in mine["text"] and "다 고쳤으니 이어서 하기" in mine["text"] and "다시 고르기" in mine["text"]
    back = _smoke(tmp_path, "s/s1", [_session("s1", chat=chat)], actions=[{"click": "[data-block-self]"}, {"click": "[data-block-undo]"}])
    assert "직접 보기로 했어요." not in back["text"] and "직접 보기" in back["text"]
    # 원문을 펼쳐도 "다음:" 줄과 "고치는 법" 이 같은 글로 두 번 나오지 않는다
    raw = _smoke(tmp_path, "s/s1", [_session("s1", chat=chat)], actions=[{"click": "[data-block-raw]"}])
    assert "자세한 위반 목록입니다." in raw["text"] and raw["text"].count("개요 절을 추가하십시오.") == 1 and "다음: 개요" not in raw["text"]
    # 보낼 수 없는(터미널) 세션: 보내는 단추 대신 터미널에서 하라는 안내
    term = _smoke(tmp_path, "s/s1", [_session("s1", chat=[_UNSURE], canSend=False, managed=False, cannotSendReason="쉬는 터미널 세션이라 여기서는 새로 시킬 수 없어요. 터미널에서 이어서 말해 주세요.")])
    assert "검사 다시 돌리기" not in term["text"] and "터미널에서 같은 일을 다시 시켜 주세요" in term["text"]
    term2 = _smoke(tmp_path, "s/s1", [_session("s1", chat=[_BLOCK], canSend=False, managed=False, cannotSendReason="쉬는 터미널 세션입니다.")])
    assert "그렇게 고치기" not in term2["text"] and "터미널에서 고쳐 주세요" in term2["text"] and "<p.note-attn>" in term2["dump"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_session_meets_trouble_records_g23(tmp_path):
    """시안 G-23: 막힘 카드 아래 비슷한 기록, 막힘이 풀리면 기록해 둘까? 카드, [기록하기] 는 눌러야 AI 초안."""
    block = {"t": 2, "role": "block", "hook": "pre-bash-git-guard", "kind": "blocked", "tool": "Bash", "text": "그냥 git push 는 쓸 수 없어.", "fix": "올리기 단계로 푸시하면 돼."}
    chat = [{"t": 1, "role": "ai", "text": "푸시하려다 막혔어."}, block, {"t": 3, "role": "me", "text": "그렇게 고치기"}, {"t": 4, "role": "ai", "text": "다시 푸시했고 통과했어."}]
    sim = {"ok": True, "slug": "o/p", "items": [{"number": 790, "repo": "o/p", "title": "deliver 가 git 명령 검사에 막힘", "solved": True}, {"number": 655, "repo": "o/p", "title": "맨손 git push 가 거절됨", "solved": False}]}
    extra = {"GET /api/trouble/similar": sim, "POST /api/trouble/ai-draft": {"id": "d-abc", "hidden": 0}}
    got = _smoke(tmp_path, "s/s1", [_session("s1", status="idle", chat=chat)], extra=extra)
    assert "비슷한 기록 2건: #790 deliver 가 git 명령 검사에 막힘(해결됨) · #655 맨손 git push 가 거절됨(아직 안 풀림)" in got["text"]
    assert "기록해 둘까요?" in got["text"] and "방금 푼 문제를 팀 기록으로 남길까요?" in got["text"] and "기록하기" in got["text"] and "기록 건너뛰기" in got["text"]
    assert not [p for p in got["posts"] if "ai-draft" in p[1]]  # 보기만 해서는 초안을 만들지 않는다(자동 실행 없음)
    assert any("cwd=" in c and "similar" in c for c in got["calls"])
    pressed = _smoke(tmp_path, "s/s1", [_session("s1", status="idle", chat=chat)], extra=extra, actions=[{"click": "[data-trouble-write]"}])
    assert [p[1] for p in pressed["posts"] if "ai-draft" in p[1]] == ["/api/trouble/ai-draft"] and pressed["path"] == "/troubles/new"
    # 풀리기 전(막힘이 마지막)·일하는 중이에요에는 제안 카드가 없다
    assert "기록해 둘까?" not in _smoke(tmp_path, "s/s1", [_session("s1", status="idle", chat=chat[:2])], extra=extra)["text"]
    assert "기록해 둘까?" not in _smoke(tmp_path, "s/s1", [_session("s1", status="running", chat=chat)], extra=extra)["text"]
    # 기록 목록을 못 읽으면 "없음" 이 아니라 확인 못 함
    unknown = _smoke(tmp_path, "s/s1", [_session("s1", status="idle", chat=chat)], extra={"GET /api/trouble/similar": {"ok": False, "reason": "GitHub 로그인이 필요해요", "items": []}})
    assert "? 비슷한 기록 확인 못 함 · GitHub 로그인이 필요해요" in unknown["text"]
    # 초안을 못 만들면 이유와 빈 칸 쓰기를 보인다(지어내지 않는다)
    failed = _smoke(tmp_path, "s/s1", [_session("s1", status="idle", chat=chat)], extra={"GET /api/trouble/similar": sim}, actions=[{"click": "[data-trouble-write]"}])
    assert "빈 칸으로 쓰기" in failed["text"] and failed["path"] != "/troubles/new"


# ---- 브라우저 알림 (#651) ----

_OFF = {"turn": False, "blocked": False, "done": False}
_ALL = {"turn": True, "blocked": True, "done": True}


def _notify_env(permission, cfg=None, **env):
    return {"__env": dict({"notification": permission}, **env), "GET /api/settings/notify": cfg or _OFF}


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_settings_notify_group_shows_three_switches_and_permission_line(tmp_path):
    got = _smoke(tmp_path, "settings", [_session("s1")], extra=_notify_env("granted", {"turn": True, "blocked": False, "done": False}))
    text, dump = got["text"], got["dump"]
    for need in ("알림", "답을 기다리는 일이 생기면", "막히거나 확인 못 한 일이 생기면", "AI가 일을 끝낼 때마다", "브라우저 알림 · 허용됨", "콘솔 탭이 열려 있을 때만"):
        assert need in text, need
    assert dump.count("<button.ui-switch.swrow>") == 4 and "<input" not in dump  # 기본 checkbox 가 아니라 스위치 모양(알림 셋 + 한도 표시 하나(#1039))
    assert dump.count("<i.ui-switch-track.sw.on>") == 1  # 서버에 저장된 값(turn)만 켜져 있다
    assert "GET /api/settings/notify" in got["calls"]
    default = _smoke(tmp_path, "settings", [_session("s1")], extra=_notify_env("default"))
    assert "아직 안 물음" in default["text"] and "<i.ui-switch-track.sw.on>" not in default["dump"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_settings_notify_first_switch_asks_permission_and_saves_only_when_granted(tmp_path):
    saved = {"PUT /api/settings/notify": dict(_OFF, turn=True)}
    sw = [{"click": "button[data-notify-key=turn]"}]
    ok = _smoke(tmp_path, "settings", [_session("s1")], extra=dict(_notify_env("default", ask="granted"), **saved), actions=sw)
    assert ok["asked"] == 1 and any(p[0] == "PUT" and p[1] == "/api/settings/notify" and '"turn":true' in p[2].replace(" ", "") for p in ok["posts"])
    assert ok["dump"].count("<i.ui-switch-track.sw.on>") == 1
    no = _smoke(tmp_path, "settings", [_session("s1")], extra=dict(_notify_env("default", ask="denied"), **saved), actions=sw)
    assert no["asked"] == 1 and not [p for p in no["posts"] if p[0] == "PUT"] and "<i.ui-switch-track.sw.on>" not in no["dump"]  # 막히면 켠 채 두지 않는다
    assert "브라우저가 알림을 막았어요 · 주소창 왼쪽 자물쇠에서 알림을 허용해 주세요" in no["text"]
    denied = _smoke(tmp_path, "settings", [_session("s1")], extra=dict(_notify_env("denied"), **saved), actions=sw)
    assert denied["asked"] == 0 and not [p for p in denied["posts"] if p[0] == "PUT"] and "주소창 왼쪽 자물쇠" in denied["text"]
    gone = _smoke(tmp_path, "settings", [_session("s1")], extra=dict(_notify_env("absent"), **saved), actions=sw)
    assert "이 브라우저는 알림을 지원하지 않아요" in gone["text"] and not [p for p in gone["posts"] if p[0] == "PUT"]
    off = _smoke(tmp_path, "settings", [_session("s1")], extra=dict(_notify_env("granted", dict(_OFF, turn=True)), **{"PUT /api/settings/notify": _OFF}), actions=sw)
    assert any(p[0] == "PUT" and '"turn":false' in p[2].replace(" ", "") for p in off["posts"]) and off["asked"] == 0  # 끄는 건 묻지 않는다


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_settings_notify_state_line_tells_waiting_dismissed_denied_and_granted_apart(tmp_path):
    sw = [{"click": "button[data-notify-key=turn]"}]
    saved = {"PUT /api/settings/notify": dict(_OFF, turn=True)}
    # 허용창에 답 없이 닫으면(default 로 돌아옴) 켜진 걸로 보이지 않고 닫았다고 말한다
    shut = _smoke(tmp_path, "settings", [_session("s1")], extra=dict(_notify_env("default", ask="default"), **saved), actions=sw)
    assert "허용창을 답 없이 닫았어요 (아직 안 켜졌어요)" in shut["text"] and "<i.ui-switch-track.sw.on>" not in shut["dump"] and not [p for p in shut["posts"] if p[0] == "PUT"]
    # 막힘: 켜는 법 한 줄. 서버엔 켜 둔 값이 있어도 켜짐으로 그리지 않고 따로 경고한다
    denied = _smoke(tmp_path, "settings", [_session("s1")], extra=_notify_env("denied", dict(_OFF, turn=True)))
    assert "막힘 · 알림이 오지 않아" in denied["text"] and "브라우저 설정의 사이트 알림" in denied["text"]
    assert "<i.ui-switch-track.sw.on>" not in denied["dump"] and "data-notify-stale" not in denied["dump"] and "알림은 오지 않아" in denied["text"]
    # 허용됨: 스위치가 켜졌는지까지 구분
    on = _smoke(tmp_path, "settings", [_session("s1")], extra=_notify_env("granted", dict(_OFF, done=True)))
    assert "허용됨 · 켜져 있어" in on["text"] and "알림은 오지 않아" not in on["text"]
    off = _smoke(tmp_path, "settings", [_session("s1")], extra=_notify_env("granted"))
    assert "허용됨 · 스위치는 모두 꺼져 있어" in off["text"]
    ask = _smoke(tmp_path, "settings", [_session("s1")], extra=_notify_env("default"))
    assert "아직 안 물음" in ask["text"] and "알림은 오지 않아" not in ask["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_console_tells_when_requests_went_to_terminal_while_disconnected(tmp_path):
    import time
    later = time.time() + 60
    mark = {"time": later, "text": "콘솔이 열려 있지 않아 Claude Code 화면으로 넘겼어요: Bash"}
    sessions = [_session("s1", log=[mark, mark])]
    def gone(logs):  # 끊김 -> (그 사이 서버가 남긴 기록) -> 다시 붙음
        return [{"es": "error"}, {"set": {"GET /api/sessions": {"sessions": [_session("s1", log=logs)]}}}, {"es": "open"}]
    got = _smoke(tmp_path, "", [_session("s1")], actions=gone([mark, mark]))
    seen = got["head"] + got["text"] + got["dump"]
    assert "지난 질문" in seen and "Claude Code 화면에서 2번 물었어요" in seen and "data-handoff" not in got["dump"]  # 띠가 아니라 알림 목록(종 버튼)에
    # 옛 기록 글(터미널로 넘겼어요)도 센다
    oldmark = dict(mark, text="콘솔이 연결돼 있지 않아 터미널로 넘겼어요: Bash")
    legacy = _smoke(tmp_path, "", [_session("s1")], actions=gone([oldmark]))
    assert "Claude Code 화면에서 1번 물었어요" in legacy["head"] + legacy["text"] + legacy["dump"]
    # 끊긴 적 없으면, 또는 끊긴 사이가 아닌 옛 기록이면 알리지 않는다
    never = _smoke(tmp_path, "", sessions, actions=[{"es": "open"}])
    assert "번 물었어요" not in never["dump"] + never["text"] + never["head"]
    old = _smoke(tmp_path, "", [_session("s1")], actions=gone([dict(mark, time=1700000000)]))
    assert "번 물었어요" not in old["dump"] + old["text"] + old["head"]


def _live(tmp_path, sessions, actions, cfg=_ALL, requests=None, **env):
    extra = _notify_env("granted", cfg, **env)
    return _smoke(tmp_path, "", sessions, requests=requests, extra=extra, actions=actions)


def _change(sid, **fields):
    return [{"set": {"GET /api/sessions/" + sid: _session(sid, **fields)}}, {"emit": ["session", {"id": sid}]}]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_notify_sends_once_per_event_and_skips_first_list_visible_tab_and_off_switches(tmp_path):
    # 첫 목록(이미 답을 기다리는 일)은 기준만 잡고 보내지 않는다
    assert _live(tmp_path, [_session("s1", group="todo")], [])["notes"] == []
    # running -> idle: 끝났어요 한 번
    got = _live(tmp_path, [_session("s1", group="running")], _change("s1", group="idle"))
    assert [n["title"] for n in got["notes"]] == ["AI가 끝냈어요 · 구매오더 조회 앱 요구사항"] and got["notes"][0]["tag"] == "bh-done-s1"
    # 같은 상태로 다시 와도 더 보내지 않는다
    again = _live(tmp_path, [_session("s1", group="running")], _change("s1", group="idle") + _change("s1", group="idle"))
    assert len(again["notes"]) == 1
    # 새 요청(질문): 답을 기다리는 일 한 번, 본문은 질문, 누르면 창을 앞으로 하고 /r/<id> 로 간다
    q = {"id": "q9", "sessionId": "s1", "kind": "question", "status": "pending", "questions": [{"question": "무엇을?"}]}
    got = _live(tmp_path, [_session("s1", group="running")], _change("s1", group="todo", pendingRequestIds=["q9"]) + [{"clickNote": 0}],
                requests=[q])
    assert [n["title"] for n in got["notes"]] == ["답 기다림 · 구매오더 조회 앱 요구사항"] and got["notes"][0]["body"] == "질문"
    assert got["focused"] == 1 and got["path"] == "/r/q9"
    # 새 막힘 / 확인 못 함
    blk = _change("s1", lastBlock={"t": 50, "kind": "blocked"}) + _change("s1", lastBlock={"t": 60, "kind": "cannot_check"}) + _change("s1", lastBlock={"t": 60, "kind": "cannot_check"})
    got = _live(tmp_path, [_session("s1", lastBlock={"t": 40, "kind": "blocked"})], blk)
    assert [n["title"].split(" · ")[0] for n in got["notes"]] == ["막힘", "확인 못 함"]
    # 끈 스위치 / 보이는 탭은 보내지 않는다
    assert _live(tmp_path, [_session("s1", group="running")], _change("s1", group="idle"), cfg=_OFF)["notes"] == []
    assert _live(tmp_path, [_session("s1", group="running")], _change("s1", group="idle"), visible=True)["notes"] == []
    # 권한이 없으면 보내지 않는다
    off = _smoke(tmp_path, "", [_session("s1", group="running")], extra=_notify_env("denied", _ALL), actions=_change("s1", group="idle"))
    assert off["notes"] == []


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_header_keeps_work_menu_and_project_name_without_sessions(tmp_path):
    """시안 G-04: 세션이 없어도 메뉴(내 일·작업·산출물·새 작업)와 프로젝트 이름(경로가 아니라 이름, 마지막 폴더)이 보이고, 홈 입력칸 단추는 "보내기" 다."""
    last = {"GET /api/folders/last": {"path": "C:/Work/harness-sandbox", "name": "harness-sandbox"}}
    got = _smoke(tmp_path, "", [], extra=last)
    assert got["head"].startswith("내 일작업산출물새 작업") and "harness-sandbox" in got["head"] and "Work/" not in got["head"]
    assert "보내기" in got["text"] and "새 작업으로" not in got["text"]
    new = _smoke(tmp_path, "new", [], extra=last)
    assert "harness-sandbox" in new["head"] and "Work/" not in new["head"]


_IDLE_TERMINAL = "쉬는 터미널 세션이라 여기서는 새로 시킬 수 없어요. 터미널에서 이어서 말해 주세요."


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_current_action_shows_plain_words_raw_only_in_tech_info(tmp_path):
    """#818: 목록·내 일·홈 표·세션 제목은 쉬운 말, 원문은 기술 정보에만."""
    running = [_session("s1", status="running", managed=True, currentAction="Skill: harness:srs", title="구매오더"),
               _session("s2", status="running", managed=True, currentAction="Bash: git push origin main", title="다른 일", cwd="C:/w/other")]
    for route in ("s/s1", ""):
        got = _smoke(tmp_path, route, running)
        shown = got["text"] + got["side"]
        assert "명령 실행 중" in got["side"] and "요구사항 문서 진행 중" in shown, route  # 왼쪽 목록 둘째 줄
        assert "git push" not in got["side"] and "Skill:" not in got["side"], route
    one = _smoke(tmp_path, "s/s1", running)
    assert "요구사항 문서 진행 중" in one["text"].split("현재 동작")[0]  # 세션 제목
    assert "현재 동작Skill: harness:srs" in one["text"]  # 기술 정보의 원문
    assert "<p.action-line" not in one["dump"]
    files = _smoke(tmp_path, "s/s1", [_session("s1", status="running", managed=True, currentAction="Write: docs/SRS.md")])
    assert "파일 고치는 중" in files["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_idle_terminal_notice_once_and_casual(tmp_path):
    for flow in ({}, {"turnSkill": "deliver"}):
        got = _smoke(tmp_path, "s/s1", [_session("s1", managed=False, canSend=False, cannotSendReason=_IDLE_TERMINAL, **flow)])
        # 아래 "콘솔에서 이어 가기" 칸과 어긋나지 않게 그 칸을 가리키는 말로 한 번만(#867)
        shown = "쉬는 터미널 세션이라 여기서는 새로 시킬 수 없어요. 터미널에서 이어서 말하거나, 아래에서 콘솔로 이어 가세요."
        assert got["text"].count(shown) == 1 and _IDLE_TERMINAL not in got["text"], (flow, got["text"].count(shown))
    assert "입니다" not in _IDLE_TERMINAL and "십시오" not in _IDLE_TERMINAL


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_first_my_bubble_hides_skill_command_line(tmp_path):
    chat = [{"t": 1, "role": "me", "text": "/harness:spec\n구매오더 조회 앱 만들어 줘\n\n참고 파일: @docs/ssot/SRS.md"}, {"t": 2, "role": "ai", "text": "알겠어."}]
    got = _smoke(tmp_path, "s/s1", [_session("s1", chat=chat)])
    assert "구매오더 조회 앱 만들어 줘" in got["text"] and "참고 파일: @docs/ssot/SRS.md" in got["text"]
    assert "/harness:spec" not in got["text"].replace("/harness:spec 실행", "")


_TERM = {"managed": False, "canSend": False, "cannotSendReason": _IDLE_TERMINAL}


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_idle_terminal_resume_panel_follows_the_liveness_check(tmp_path):
    """#867: 터미널이 닫힌 걸 서버가 확인했을 때만 [콘솔에서 이어 가기]. 열려 있거나 모르면 이유와 포크만."""
    def live(state, why):
        return {"GET /api/sessions/s1/liveness": {"state": state, "why": why}}

    ended = _smoke(tmp_path, "s/s1", [_session("s1", **_TERM)], extra=live("ended", "닫힘"))
    assert "터미널이 닫혔어요" in ended["text"] and "여기서 이어 가면 이 세션이 콘솔 세션이 돼요." in ended["text"] and "포크" in ended["text"]  # 12-01 C-COPY-6: 닫힌 건 패널 제목이 말한다
    # 밝은 칸 위의 [다시 확인] 은 어두운 바탕용 ghost 가 아니라 line(그러면 글자가 묻힌다)
    assert "<button.ui-btn.pill.line>" in ended["dump"] and "<button.pill.ghost>" not in ended["dump"].split("<div.contbox>", 1)[-1].split("</div.contbox>", 1)[0]
    alive =_smoke(tmp_path, "s/s1", [_session("s1", **_TERM)], extra=live("alive", "열림"))
    assert "터미널이 아직 열려 있어요" in alive["text"] and "둘로 나뉘어" in alive["text"] and "여기서 이어 가면 이 세션이 콘솔 세션이 돼요." not in alive["text"]
    assert "터미널이 닫혔어요" not in alive["text"] and alive["text"].count("아직 열려 있어") == 1  # 12-01 C-COPY-6: 제목이 상태를 말하고 설명은 되풀이하지 않는다
    unknown = _smoke(tmp_path, "s/s1", [_session("s1", **_TERM)], extra=live("unknown", "세션 목록을 못 읽어."))
    assert "세션 목록을 못 읽어." in unknown["text"] and "“포크” 를 써 주세요" in unknown["text"]
    assert "터미널 상태를 확인 못 했어요" in unknown["text"] and "터미널이 닫혔어요" not in unknown["text"]
    managed = _smoke(tmp_path, "s/s1", [_session("s1")])
    assert not [c for c in managed["calls"] if c.endswith("/liveness")] and "여기서 이어 가면 이 세션이 콘솔 세션이 돼요." not in managed["text"]  # 콘솔 세션엔 확인도 없다(칸은 숨김)
    forked = _smoke(tmp_path, "s/s2", [_session("s2", forkedFrom="s1")])
    assert "터미널 세션에서 포크해요" in forked["text"] and "원래 세션 보기" in forked["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_idle_terminal_resume_panel_sends_mode_and_text_and_opens_the_new_session(tmp_path):
    base = {"GET /api/sessions/s1/liveness": {"state": "ended", "why": "닫힘"}, "POST /api/sessions/s1/continue": {"id": "s9", "mode": "fork", "forked": True},
            "GET /api/sessions/s9": _session("s9", forkedFrom="s1")}
    fork = _smoke(tmp_path, "s/s1", [_session("s1", **_TERM)], extra=base,
                  actions=[{"type": "[data-cont-text]", "value": "이어서 해 줘"}, {"click": "[data-cont-fork]"}])
    assert [p[:2] for p in fork["posts"]] == [["POST", "/api/sessions/s1/continue"]] and '"mode":"fork"' in fork["posts"][0][2] and "이어서 해 줘" in fork["posts"][0][2]
    assert fork["path"] == "/s/s9"  # 갈라진 새 세션 화면으로 간다
    resume = _smoke(tmp_path, "s/s1", [_session("s1", **_TERM)], extra=dict(base, **{"POST /api/sessions/s1/continue": {"id": "s1", "mode": "resume", "forked": False}}),
                    actions=[{"type": "[data-cont-text]", "value": "이어서"}, {"click": "[data-cont-resume]"}])
    assert '"mode":"resume"' in resume["posts"][0][2] and resume["path"] == "/s/s1"  # 같은 세션이라 화면은 그대로
    alive = _smoke(tmp_path, "s/s1", [_session("s1", **_TERM)], extra=dict(base, **{"GET /api/sessions/s1/liveness": {"state": "alive", "why": "열림"}}),
                   actions=[{"type": "[data-cont-text]", "value": "이어서"}, {"click": "[data-cont-resume]"}])
    assert alive["posts"] == []  # 열려 있으면 단추를 눌러도 보내지 않는다
    refused = _smoke(tmp_path, "s/s1", [_session("s1", **_TERM)], extra={k: v for k, v in base.items() if not k.startswith("POST")},  # 보내기가 404 로 거절된다
                     actions=[{"type": "[data-cont-text]", "value": "이어서"}, {"click": "[data-cont-fork]"}])
    assert "이어 가지 못했어" in refused["text"] and refused["path"] == "/s/s1"


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_secret_values_are_masked_in_chat_and_record_form(tmp_path):
    """#827: 화면에 보이는 비밀 값은 ••••••••. 대화는 보이기만 가리고, 기록 입력칸은 값 자체를 바꾼다."""
    chat = [{"t": 1, "role": "me", "text": "배포가 안 돼\nclient_secret=abcd1234efgh"},
            {"t": 2, "role": "ai", "text": "db_password: hunter2xyz 로 붙었어요."}]
    got = _smoke(tmp_path, "s/s1", [_session("s1", chat=chat)])
    assert "abcd1234efgh" not in got["text"] and "hunter2xyz" not in got["text"]
    assert "client_secret=••••••••" in got["text"] and "db_password: ••••••••" in got["text"]
    form = _smoke(tmp_path, "troubles/new", [], extra={"GET /api/trouble": {"loading": False, "projects": [{"ok": True, "name": "r", "repo": "o/r"}], "stats": {"open": 0}},
                                                       "POST /api/trouble/check": {"hits": []}, "GET /api/trouble/similar": {"ok": True, "items": []}},
                  actions=[{"type": "[aria-label=symptom]", "value": "ATC 막힘\nclient_secret=abcd1234efgh"}])
    assert form["values"] == ["ATC 막힘\nclient_secret=••••••••"], form["errors"]  # 입력칸 값이 실제로 바뀐다
    # 시안 G-22 의 비밀 줄 카드는 "가렸어" 로 보인다. 가린 값은 비밀이 아니니 [GitHub 에 올리기] 는 잠그지 않고, 같은 말을 하는 아래 알림 줄은 비운다.
    assert "비밀번호·키처럼 보이는 글이 있어요 · 가렸어요" in form["text"] and "증상 2번째 줄의 값을 •••••••• 로 바꿨어요." in form["text"], form["text"]
    assert "올리기 전에 지워 주세요" not in form["text"] and "비밀처럼 보이는 값을 가렸어요." not in form["text"]
    assert "비밀번호처럼 보이는 줄을 지워 줘" not in form["text"] and "비어 있는 칸: 프로젝트, 제목" in form["text"]  # 못 올리는 까닭은 빈 칸뿐이다(비밀 때문이 아니다)
    assert not [p for p in form["posts"] if "abcd1234efgh" in p[2]]  # 서버로 원래 값이 가지 않는다
    gone = _smoke(tmp_path, "troubles/new", [], extra={"GET /api/trouble": {"loading": False, "projects": [{"ok": True, "name": "r", "repo": "o/r"}], "stats": {"open": 0}},
                                                       "POST /api/trouble/check": {"hits": []}, "GET /api/trouble/similar": {"ok": True, "items": []}},
                  actions=[{"type": "[aria-label=symptom]", "value": "ATC 막힘\nclient_secret=abcd1234efgh"}, {"click": ".tb-masked button"}])
    assert not gone["errors"], gone["errors"]
    assert "client_secret" not in gone["text"] and "가렸어" not in gone["text"]  # [그 줄 지우기] 로 가린 줄이 빠지고 카드도 사라진다
    # 승인 화면: 명령 원문·도구 입력 전체도 보이기만 가린다(허락하면 원래 명령이 그대로 돈다)
    req = {"id": "p1", "sessionId": "s1", "kind": "permission", "status": "pending", "toolName": "Bash", "cwd": "C:/w/proj",
           "toolInput": {"command": "curl -H 'Authorization: Bearer abcdefghijklmnopqrstuvwx' https://x", "description": "API 확인"}}
    appr = _smoke(tmp_path, "r/p1", [_session("s1", pendingRequestIds=["p1"])], [req])
    assert "abcdefghijklmnopqrstuvwx" not in appr["text"] and "도구에 넘기는 입력 전체" in appr["text"] and "••••••••" in appr["text"]


def _rewind_chat():
    return [{"t": 1, "role": "me", "text": "표 고쳐 줘", "uuid": "u-1"}, {"t": 2, "role": "ai", "text": "고쳤어"}]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_rewind_button_only_on_console_messages_and_blocked_while_running(tmp_path):
    got = _smoke(tmp_path, "s/s1", [_session("s1", chat=_rewind_chat())])
    assert got["text"].count("이 요청 이전으로 되돌리기") == 1 and "<div.rewind>" in got["dump"]
    term = _smoke(tmp_path, "s/s1", [_session("s1", chat=_rewind_chat(), managed=False)])  # 터미널(훅만) 세션은 지점을 모른다
    assert "이 요청 이전으로 되돌리기" not in term["text"]
    old = _smoke(tmp_path, "s/s1", [_session("s1", chat=[{"t": 1, "role": "me", "text": "uuid 없는 옛 말"}])])
    assert "이 요청 이전으로 되돌리기" not in old["text"]
    run = _smoke(tmp_path, "s/s1", [_session("s1", chat=_rewind_chat(), status="running")])
    # 일하는 중이에요·끝난 세션은 내 말마다 잠긴 단추·안내를 붙이지 않는다(시안 G-18)
    assert "이 요청 이전으로 되돌리기" not in run["text"] and "되돌릴 수 없어" not in run["text"] and "<div.rewind>" not in run["dump"]
    ended = _smoke(tmp_path, "s/s1", [_session("s1", chat=_rewind_chat(), status="ended")])
    assert "이 요청 이전으로 되돌리기" not in ended["text"] and "되돌릴 수 없어" not in ended["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_rewind_card_lists_files_and_limits_then_rewinds(tmp_path):
    api = {"POST /api/sessions/s1/rewind": {"canRewind": True, "error": "", "filesChanged": ["a.txt", "docs/b.md"], "insertions": 3, "deletions": 5, "dryRun": True}}
    got = _smoke(tmp_path, "s/s1", [_session("s1", chat=_rewind_chat())], extra=api, actions=[{"click": "[data-rewind-open]"}])
    text = got["text"]
    for need in ("되돌리기 확인", "파일 2개", "a.txt", "docs/b.md", "추가했던 3줄", "지웠던 5줄", "대화 내용은 그대로", "커밋하거나 푸시한 것은 안 돌아가요.", "되돌리기", "취소"):
        assert need in text, need
    first = [p for p in got["posts"] if p[1].endswith("/rewind")]
    assert len(first) == 1 and '"dryRun":true' in first[0][2].replace(" ", "")
    done = _smoke(tmp_path, "s/s1", [_session("s1", chat=_rewind_chat())], extra=api, actions=[{"click": "[data-rewind-open]"}, {"click": "[data-rewind-go]"}])
    posts = [p for p in done["posts"] if p[1].endswith("/rewind")]
    assert len(posts) == 2 and "dryRun" not in posts[1][2] and "u-1" in posts[1][2]
    assert "되돌렸어요." in done["text"] and "대화는 그대로예요" in done["text"]
    cancel = _smoke(tmp_path, "s/s1", [_session("s1", chat=_rewind_chat())], extra=api, actions=[{"click": "[data-rewind-open]"}, {"click": "[data-rewind-cancel]"}])
    assert "되돌리기 확인" not in cancel["text"] and len([p for p in cancel["posts"] if p[1].endswith("/rewind")]) == 1  # 취소는 서버에 아무것도 안 보낸다


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_rewind_shows_claude_reason_and_does_not_pass_silently(tmp_path):
    no = {"POST /api/sessions/s1/rewind": {"canRewind": False, "error": "File rewinding is not enabled.", "filesChanged": [], "insertions": 0, "deletions": 0, "dryRun": True}}
    got = _smoke(tmp_path, "s/s1", [_session("s1", chat=_rewind_chat())], extra=no, actions=[{"click": "[data-rewind-open]"}])
    assert "되돌릴 수 없어요. 이유: File rewinding is not enabled." in got["text"] and "data-rewind-go" not in got["dump"]
    empty = {"POST /api/sessions/s1/rewind": {"canRewind": True, "error": "", "filesChanged": [], "insertions": 0, "deletions": 0, "dryRun": True}}
    e = _smoke(tmp_path, "s/s1", [_session("s1", chat=_rewind_chat())], extra=empty, actions=[{"click": "[data-rewind-open]"}])
    assert "되돌릴 게 없어" in e["text"] and "data-rewind-go" not in e["dump"]


_ELICIT_FIELDS = [
    {"key": "color", "title": "색", "description": "", "required": True, "type": "enum", "options": [{"value": "red", "label": "빨강"}, {"value": "blue", "label": "파랑"}]},
    {"key": "size", "title": "팀 인원", "description": "", "required": False, "type": "integer", "minimum": 1, "maximum": 50},
    {"key": "note", "title": "메모", "description": "", "required": False, "type": "string", "format": "email"},
    {"key": "ok", "title": "동의", "description": "", "required": False, "type": "boolean"},
]
_ELICIT_FORM = {"id": "e1", "sessionId": "s1", "kind": "elicitation", "status": "pending", "toolName": "elicitation:asksrv",
                "elicitation": {"server": "asksrv", "message": "좋아하는 색과 팀 인원을 알려 줘", "mode": "form", "fields": _ELICIT_FIELDS, "url": ""}}


def _elicit_url(url):
    return {"id": "e2", "sessionId": "s1", "kind": "elicitation", "status": "pending", "toolName": "elicitation:asksrv",
            "elicitation": {"server": "asksrv", "message": "이 주소에서 로그인해 줘", "mode": "url", "fields": [], "url": url}}


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_redraw_keeps_focus_and_value_of_inline_question_input(tmp_path):
    """다시 그려도(세션 이벤트·15초 주기) 대화 안 질문 카드의 '직접 적기' 입력칸은 포커스와 값을 잃지 않는다."""
    chat = [{"t": 1, "role": "req", "id": "q1", "kind": "question", "title": "우선순위는?", "answer": None}]
    q1 = {"id": "q1", "sessionId": "s1", "kind": "question", "status": "pending", "questions": [{"question": "우선순위는?", "options": [{"label": "높음"}]}]}
    sess = [_session("s1", chat=chat, pendingRequestIds=["q1"], status="waiting")]
    acts = [{"click": ".qopt", "index": 1}, {"wait": 50}, {"focus": ".q-other"}, {"type": ".q-other", "value": "구매팀 김OO"}, {"focus": ".q-other"},
            {"emit": ["session", {"id": "s1"}]}, {"emit": ["session", {"id": "s1"}]}, {"read": ".q-other"}]
    got = _smoke(tmp_path, "s/s1", sess, [q1], actions=acts)
    assert got["activeAttached"] and "q-other" in got["activeClass"] and got["activeValue"] == "구매팀 김OO", got
    assert got["values"][-1] == "구매팀 김OO"


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_elicitation_form_draws_fields_and_send_needs_required(tmp_path):
    """#885: MCP 질문 폼은 질문 카드 모양(.q·.qopt)으로 그려지고, 꼭 채워야 하는 칸이 비면 [보내기] 가 잠긴다."""
    sess = [_session("s1", pendingRequestIds=["e1"])]
    got = _smoke(tmp_path, "r/e1", sess, [_ELICIT_FORM])
    text, dump = got["text"], got["dump"]
    for need in ("연결 도구(asksrv)가 묻는 것", "좋아하는 색과 팀 인원을 알려 줘", "필수", "선택", "빨강", "파랑", "팀 인원", "메모", "동의", "예", "아니오", "보내기", "거절", "닫기",
                 "답 기다림", "아직 채우지 못한 항목이 1개 있어요."):
        assert need in text, need
    assert dump.count("<button.ui-option.qopt>") == 4 and "<div.qgroup>" in dump and "<div.q>" in dump and "<input.input.q-other>" in dump
    assert "보내기" in got["disabledButtons"] and "거절" not in got["disabledButtons"] and "닫기" not in got["disabledButtons"]
    picked = _smoke(tmp_path, "r/e1", sess, [_ELICIT_FORM], actions=[{"click": ".qopt", "index": 1}])
    assert "보내기" not in picked["disabledButtons"] and "아직 채우지 못한 항목" not in picked["text"]
    # 숫자 칸에 정수가 아닌 값을 적으면 다시 잠긴다
    odd = _smoke(tmp_path, "r/e1", sess, [_ELICIT_FORM], actions=[{"click": ".qopt", "index": 1}, {"type": ".q-other", "value": "2.5", "index": 0}])
    assert "보내기" in odd["disabledButtons"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_elicitation_defaults_prefill_only_matching_values(tmp_path):
    """#885 558 지적: schema 의 default 를 처음 값으로 채운다. 보기에 없거나 타입이 다른 default 는 버린다."""
    fields = [dict(_ELICIT_FIELDS[0], default="blue"), dict(_ELICIT_FIELDS[1], default=7), dict(_ELICIT_FIELDS[2], default="a@b.kr"),
              dict(_ELICIT_FIELDS[3], default=True)]
    form = dict(_ELICIT_FORM, elicitation=dict(_ELICIT_FORM["elicitation"], fields=fields))
    sess = [_session("s1", pendingRequestIds=["e1"])]
    sent = _smoke(tmp_path, "r/e1", sess, [form], extra={"POST /api/requests/e1/answer": {}}, actions=[{"click": "[data-elicit-send]"}])
    assert sent["posts"] == [["POST", "/api/requests/e1/answer", '{"action":"accept","content":{"color":"blue","size":7,"note":"a@b.kr","ok":true}}']]
    bad = [dict(_ELICIT_FIELDS[0], default="green"), dict(_ELICIT_FIELDS[1], default="7"), dict(_ELICIT_FIELDS[2], default=3), dict(_ELICIT_FIELDS[3], default="yes")]
    form2 = dict(_ELICIT_FORM, elicitation=dict(_ELICIT_FORM["elicitation"], fields=bad))
    got = _smoke(tmp_path, "r/e1", sess, [form2])
    assert "보내기" in got["disabledButtons"] and "아직 채우지 못한 항목이 1개 있어요." in got["text"]  # 꼭 채울 색이 비어 있다


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_elicitation_url_shows_open_button(tmp_path):
    """#885 558 지적: url 모드 주소는 글자로 보이고, 누를 곳은 [주소 열기] 단추(pill)다. 열 수 없는 주소엔 단추가 없다."""
    sess = [_session("s1", pendingRequestIds=["e2"])]
    shown = _smoke(tmp_path, "r/e2", sess, [_elicit_url("https://example.com/login")])
    assert "<a.ui-btn.pill.line>" in shown["dump"] and "주소 열기" in shown["text"] and "https://example.com/login" in shown["text"]
    bad = _smoke(tmp_path, "r/e2", sess, [_elicit_url("javascript:alert(1)")])
    assert "주소 열기" not in bad["text"] and bad["links"] == [l for l in bad["links"] if l[0] != "javascript:alert(1)"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_elicitation_form_posts_values_and_decline_cancel(tmp_path):
    sess = [_session("s1", pendingRequestIds=["e1"])]
    route = {"POST /api/requests/e1/answer": {}}
    sent = _smoke(tmp_path, "r/e1", sess, [_ELICIT_FORM], extra=route,
                  actions=[{"click": ".qopt", "index": 1}, {"type": ".q-other", "value": "4", "index": 0}, {"type": ".q-other", "value": "a@b.kr", "index": 1},
                           {"click": ".qopt", "index": 2}, {"click": "[data-elicit-send]"}])
    assert sent["posts"] == [["POST", "/api/requests/e1/answer", '{"action":"accept","content":{"color":"blue","size":4,"note":"a@b.kr","ok":true}}']]
    assert "답을 보냈어요." in sent["text"]
    no = _smoke(tmp_path, "r/e1", sess, [_ELICIT_FORM], extra=route, actions=[{"click": "[data-elicit-decline]"}])
    assert no["posts"] == [["POST", "/api/requests/e1/answer", '{"action":"decline"}']] and "거절했어요." in no["text"]
    cut = _smoke(tmp_path, "r/e1", sess, [_ELICIT_FORM], extra=route, actions=[{"click": "[data-elicit-cancel]"}])
    assert cut["posts"] == [["POST", "/api/requests/e1/answer", '{"action":"cancel"}']] and "닫았어요." in cut["text"]
    fail = _smoke(tmp_path, "r/e1", sess, [_ELICIT_FORM], actions=[{"click": "[data-elicit-decline]"}])  # 길이 없으면 404
    assert "이미 처리된 질문이에요." in fail["text"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_elicitation_url_mode_links_only_http_and_sends_without_content(tmp_path):
    sess = [_session("s1", pendingRequestIds=["e2"])]
    shown = _smoke(tmp_path, "r/e2", sess, [_elicit_url("https://example.com/login")])
    assert ["https://example.com/login", "_blank", "noopener noreferrer"] in shown["links"] and "열 수 없는 주소예요" not in shown["text"]
    assert "연결 도구(asksrv)가 묻는 것" in shown["text"] and "다 했다고 알리기" in shown["text"]
    ok = _smoke(tmp_path, "r/e2", sess, [_elicit_url("https://example.com/login")], extra={"POST /api/requests/e2/answer": {}}, actions=[{"click": "[data-elicit-send]"}])
    assert ok["posts"] == [["POST", "/api/requests/e2/answer", '{"action":"accept"}']]
    for bad in ("javascript:alert(1)", "file:///C:/x", "data:text/html,x", "not a url"):
        got = _smoke(tmp_path, "r/e2", sess, [_elicit_url(bad)])
        assert all(l[0] != bad for l in got["links"]), bad  # 다른 스킴은 링크로 만들지 않는다
        assert "열 수 없는 주소예요" in got["text"] and bad in got["text"] and "다 했다고 알리기" in got["text"], bad


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_elicitation_waiting_in_chat_is_drawn_in_place_as_form(tmp_path):
    chat = [{"t": 1, "role": "me", "text": "해 줘"},
            {"t": 2, "role": "req", "id": "e1", "kind": "elicitation", "title": "연결 도구(asksrv)가 묻는 것: 좋아하는 색", "answer": None},
            {"t": 3, "role": "req", "id": "e0", "kind": "elicitation", "title": "연결 도구(asksrv)가 묻는 것: 지난 질문", "answer": "보냄: color=red"}]
    got = _smoke(tmp_path, "s/s1", [_session("s1", chat=chat, pendingRequestIds=["e1"], status="waiting")], [_ELICIT_FORM])
    text, dump = got["text"], got["dump"]
    assert dump.count("<div.qgroup>") == 1 and "연결 도구(asksrv)가 묻는 것" in text and dump.count("<button.ui-option.qopt>") == 4
    assert "연결 도구(asksrv)가 묻는 것: 지난 질문 → 보냄: color=red" in text and "승인 요청:" not in text


# ---- 알림 말풍선 · 팝업 · 헤더 계정 한도(#1016) ----

def _q_session(sid="s1", rid="q1", title="구매오더 조회 앱 요구사항"):
    s = _session(sid, title=title, status="waiting", pendingRequestIds=[rid])
    q = {"id": rid, "sessionId": sid, "kind": "question", "status": "pending",
         "questions": [{"question": "요구사항을 올릴지 정해 주세요", "options": [{"label": "올려"}, {"label": "나중에"}]}]}
    return s, q


def _perm_session(sid="s2", rid="p1", title="권한 일"):
    s = _session(sid, title=title, status="waiting", pendingRequestIds=[rid])
    r = {"id": rid, "sessionId": sid, "kind": "permission", "status": "pending", "toolName": "Bash", "toolInput": {"command": "touch a", "description": "파일 만들기"}}
    return s, r


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_notice_bubble_shows_most_urgent_one_line_with_dot_on_every_screen(tmp_path):
    s, q = _q_session()
    for route in ("", "s/s1", "settings", "docs"):
        got = _smoke(tmp_path, route, [s], [q])
        assert got["bubble"].startswith("질문 · 구매오더 조회 앱 요구사항 · 요구사항을 올릴지 정해 주세요"), (route, got["bubble"])  # 이름표 · 세션 · 내용(「답을 기다리는 일」 는 쓰지 않는다)
        assert got["dot"] == 1, route  # 알림이 있으면 단추에 점
        assert "<div.nb-bubble>" not in got["dump"]  # (말풍선은 머리줄에 있다 — 본문에 겹쳐 그리지 않는다)
    got = _smoke(tmp_path, "", [s], [q])
    assert '<div class="nb-bubble"' not in got["head"] and "알림" not in got["limits"]
    # 알림이 없으면 말풍선도 점도 없다(단추는 늘 있다)
    calm = _smoke(tmp_path, "", [_session("s1")])
    assert calm["bubble"] == "" and calm["dot"] == 0


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_notice_bubble_priority_follows_strip_order(tmp_path):
    """말풍선 우선순위는 띠 순서: 답을 기다리는 일 → 막힘 → API 오류. 막힘·오류만 있으면 막힘이 먼저."""
    s, q = _q_session()
    blocked = _session("s3", title="막힌 일", status="idle", lastBlock={"t": 2, "kind": "blocked", "open": True})
    api = _session("s4", title="로그인 일", status="idle", apiIssue={"kind": "auth", "status": 401, "t": 5})
    got = _smoke(tmp_path, "", [api, blocked, s], [q])
    assert got["bubble"].startswith("질문 · ") and got["bubble"].endswith(" 외 2건")  # 다른 알림이 더 있으면 건수를 뒤에
    got = _smoke(tmp_path, "", [api, blocked])
    assert got["bubble"].startswith("막힘 · 막힌 일 · 고친 뒤 이어서 할 수 있어요")
    got = _smoke(tmp_path, "", [api])
    assert got["bubble"] == "오류 · 로그인 일 · 로그인이 풀렸어요"
    # 같은 알림이 홈 띠와 말풍선 두 군데 겹치지 않게 띠는 감춘다(DOM 에만 있다)
    assert got["annBubble"] == "1" and "로그인이 풀렸어" in got["ann"]  # 띠 데이터는 DOM 에 남기고(.ann-slot[data-bubble] 로 감춘다) 말풍선만 보인다
    assert got["dot"] == 1


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_notice_bubble_close_remembers_by_id_and_new_notice_shows_again(tmp_path):
    s, q = _q_session()
    got = _smoke(tmp_path, "", [s], [q], actions=[{"click": ".nb-x"}])
    assert got["bubble"] == "" and got["dot"] == 1  # 말풍선은 닫혀도 점은 남는다(알림이 아직 있다)
    assert json.loads(got["ss"]["bh-nb-dismissed"]) == ["req:q1"]
    # 새로고침해도 같은 알림은 다시 안 뜬다
    again = _smoke(tmp_path, "", [s], [q], extra={"__ss": {"bh-nb-dismissed": '["req:q1"]'}})
    assert again["bubble"] == "" and again["dot"] == 1
    # 새 알림은 뜬다
    s2, p = _perm_session()
    new = _smoke(tmp_path, "", [s, s2], [q, p], extra={"__ss": {"bh-nb-dismissed": '["req:q1"]'}})
    assert new["bubble"].startswith("승인 요청 · 권한 일 · ") and new["bubble"].endswith(" 외 1건") and "답을 기다리는 일" not in new["bubble"]
    # 풀린(더는 없는) 알림의 닫은 표시는 잊어서 같은 일이 다시 생기면 다시 뜬다
    gone = _smoke(tmp_path, "", [_session("s1")], extra={"__ss": {"bh-nb-dismissed": '["req:gone","ver:9"]'}})
    assert json.loads(gone["ss"]["bh-nb-dismissed"]) == ["ver:9"]
    # 닫은 뒤 초점은 알림 단추로
    assert got["activeK"].endswith("nb-btn")


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_notice_popup_answers_permission_with_existing_answer_api(tmp_path):
    s, p = _perm_session()
    got = _smoke(tmp_path, "", [s], [p], actions=[{"click": ".nb-say"}])
    d = got["dialog"]
    assert "승인 요청 · 권한 일" in d and "touch a" in d and "이번만 허락" in d and "하지 않기" in d
    assert "다시 묻지 않기" not in d  # 추가될 규칙(suggestionText)을 못 보여 주면 이 단추를 두지 않는다(#1016 검토)
    assert 'role="dialog"' not in d and "<div.ui-dialog.nb-dialog>" in got["dialogDump"]
    assert "1/" not in d  # 한 건이면 n/m 은 없다
    done = _smoke(tmp_path, "", [s], [p], extra={"POST /api/requests/p1/answer": {"ok": True}}, actions=[{"click": ".nb-say"}, {"click": "[data-k=allow]"}])
    assert ["POST", "/api/requests/p1/answer", '{"decision":"allow"}'] in done["posts"]  # 새 경로 없이 기존 응답 API
    assert "허락했어요." in done["dialog"] and "답할 알림이 더 없어요" in done["dialog"]
    deny = _smoke(tmp_path, "", [s], [p], extra={"POST /api/requests/p1/answer": {"ok": True}}, actions=[{"click": ".nb-btn"}, {"click": "[data-k=deny]"}])
    assert ["POST", "/api/requests/p1/answer", '{"decision":"deny"}'] in deny["posts"]
    ps = dict(p, suggestionText=["Bash(touch a:*)"])  # 추가될 규칙을 먼저 보여 줄 수 있으면 "다시 묻지 않기" 를 둔다
    sess = _smoke(tmp_path, "", [s], [ps], extra={"POST /api/requests/p1/answer": {"ok": True}}, actions=[{"click": ".nb-btn"}, {"click": "[data-k=allow_session]"}])
    assert ["POST", "/api/requests/p1/answer", '{"decision":"allow_session"}'] in sess["posts"]
    shown = _smoke(tmp_path, "", [s], [ps], actions=[{"click": ".nb-btn"}])
    assert "Bash(touch a:*)" in shown["dialog"] and shown["dialog"].index("Bash(touch a:*)") < shown["dialog"].index("이번만 허락")  # 규칙을 먼저 보여 준 뒤 단추
    # 응답이 실패하면 오류를 보이고 닫지 않는다(여기선 서버가 없는 요청이라고 답한 경우)
    fail = _smoke(tmp_path, "", [s], [p], actions=[{"click": ".nb-btn"}, {"click": "[data-k=allow]"}])
    assert "이미 처리됐거나 닫힌 요청이에요" in fail["dialog"] and "이번만 허락" in fail["dialog"] and "답할 알림이 더 없어" not in fail["dialog"]
    assert all(p_[0] == "POST" and "/answer" in p_[1] for p_ in fail["posts"])


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_notice_popup_question_options_send_answers_and_irreversible_verbs(tmp_path):
    s, q = _q_session()
    got = _smoke(tmp_path, "", [s], [q], extra={"POST /api/requests/q1/answer": {"ok": True}}, actions=[{"click": ".nb-say"}])
    assert "질문 · 구매오더 조회 앱 요구사항" in got["dialog"] and "올려" in got["dialog"] and "나중에" in got["dialog"] and "답 보내기" not in got["dialog"]
    sent = _smoke(tmp_path, "", [s], [q], extra={"POST /api/requests/q1/answer": {"ok": True}}, actions=[{"click": ".nb-say"}, {"click": "[data-k=opt-0-1]"}])
    assert ["POST", "/api/requests/q1/answer", '{"answers":{"요구사항을 올릴지 정해 주세요":"나중에"}}'] in sent["posts"]  # 보기 하나가 곧 답
    assert "세션에 답을 전했어요." in sent["dialog"]
    # 여러 가지를 묻거나 여러 개 고르는 질문은 골라 두고 [답 보내기]
    multi = dict(q, questions=[{"question": "색은?", "multiSelect": True, "options": [{"label": "빨강"}, {"label": "파랑"}]}])
    pick = _smoke(tmp_path, "", [s], [multi], actions=[{"click": ".nb-btn"}])
    assert "답 보내기" in pick["dialog"] and "답 보내기" in pick["dialogDisabled"]
    two = _smoke(tmp_path, "", [s], [multi], extra={"POST /api/requests/q1/answer": {"ok": True}}, actions=[{"click": ".nb-btn"}, {"click": "[data-k=opt-0-0]"}, {"click": "[data-k=opt-0-1]"}, {"click": "[data-k=send]"}])
    assert ["POST", "/api/requests/q1/answer", '{"answers":{"색은?":"빨강, 파랑"}}'] in two["posts"]
    # 되돌릴 수 없는 일은 승인 화면과 같은 말로 묻고 "다시 묻지 않기" 는 없다
    s2, p = _perm_session()
    irrev = dict(p, risk="irreversible", riskNote="파일을 지워", toolInput={"command": "rm -rf build"})
    got = _smoke(tmp_path, "", [s2], [irrev], actions=[{"click": ".nb-btn"}])
    assert "이번만 지우기" in got["dialog"] and "지우지 않기" in got["dialog"] and "다시 묻지 않기" not in got["dialog"] and "되돌릴 수 없는 일" in got["dialog"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_notice_popup_pages_between_items_and_other_kinds_open_session(tmp_path):
    s, q = _q_session()
    s2, p = _perm_session()
    blocked = _session("s3", title="막힌 일", status="idle", lastBlock={"t": 2, "kind": "blocked", "open": True})
    api = _session("s4", title="로그인 일", status="idle", apiIssue={"kind": "auth", "status": 401, "t": 5})
    base = [s, s2, blocked, api]
    got = _smoke(tmp_path, "", base, [q, p], actions=[{"click": ".nb-btn"}])
    assert "1/4" in got["dialog"] and "질문" in got["dialog"]
    nxt = _smoke(tmp_path, "", base, [q, p], actions=[{"click": ".nb-btn"}, {"click": "[data-k=next]"}])
    assert "2/4" in nxt["dialog"] and "승인 요청 · 권한 일" in nxt["dialog"]
    blk = _smoke(tmp_path, "", base, [q, p], actions=[{"click": ".nb-btn"}, {"click": "[data-k=next]"}, {"click": "[data-k=next]"}])
    assert "3/4" in blk["dialog"] and "막힘 · 막힌 일" in blk["dialog"] and "세션 열기" in blk["dialog"]
    err = _smoke(tmp_path, "", base, [q, p], actions=[{"click": ".nb-btn"}, {"click": "[data-k=prev]"}])  # 처음에서 이전은 끝으로
    assert "4/4" in err["dialog"] and "로그인이 풀렸어" in err["dialog"] and "/login" in err["dialog"] and "세션 열기" in err["dialog"]
    # 세션 열기는 팝업을 닫고 그 세션으로 간다
    opened = _smoke(tmp_path, "", base, [q, p], actions=[{"click": ".nb-btn"}, {"click": "[data-k=prev]"}, {"click": "[data-k=open]"}])
    assert opened["dialog"] == "" and opened["path"] == "/s/s4"
    # 말풍선의 글자를 누르면 그 알림부터 연다
    api_only = _smoke(tmp_path, "", [blocked, api], actions=[{"click": ".nb-say"}])
    assert "1/2" in api_only["dialog"] and "막힘 · 막힌 일" in api_only["dialog"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_notice_popup_closes_with_esc_and_keeps_focus_inside(tmp_path):
    s, p = _perm_session()
    s2, q = _q_session()
    got = _smoke(tmp_path, "", [s, s2], [p, q], actions=[{"click": ".nb-btn"}])
    assert got["dialog"] and got["activeK"] == "nb-h"  # 열면 제목으로 초점(키보드로 열고 Enter 한 번에 승인되지 않게)
    esc = _smoke(tmp_path, "", [s, s2], [p, q], actions=[{"click": ".nb-btn"}, {"key": "Escape"}])
    assert esc["dialog"] == "" and esc["activeK"].endswith("nb-btn")  # 닫으면 연 단추로 초점을 돌려준다
    close = _smoke(tmp_path, "", [s, s2], [p, q], actions=[{"click": ".nb-btn"}, {"click": "[data-k=close]"}])
    assert close["dialog"] == ""
    # Tab 이 끝 단추에서 처음으로, Shift+Tab 이 처음에서 끝으로 돈다(팝업 밖으로 초점이 나가지 않는다)
    assert _smoke(tmp_path, "", [s, s2], [p, q], actions=[{"click": ".nb-btn"}, {"focus": ".nb-dialog pre"}, {"key": "Tab"}])["activeK"] == "prev"
    assert _smoke(tmp_path, "", [s, s2], [p, q], actions=[{"click": ".nb-btn"}, {"focus": "[data-k=prev]"}, {"key": "Tab", "shift": True}])["activeK"] == "box scroll"  # 끝 칸은 Tab 으로 닿는 긴 글 상자(pre tabindex=0)
    empty = _smoke(tmp_path, "", [_session("s1")], actions=[{"click": ".nb-btn"}])
    assert "지금은 알릴 게 없어요." in empty["dialog"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_header_shows_account_limits_or_says_unknown(tmp_path):
    import time
    now = time.time()
    far = 4102444800  # 2100년: 풀릴 시각이 지나지 않은 값
    unknown = _smoke(tmp_path, "", [_session("s1")], extra={"GET /api/account-limits": {"windows": [], "source": "rate_limit_event"}})
    assert unknown["limits"] == "한도 확인 못 함" and "%" not in unknown["limits"] and "0% 라는 뜻이 아니에요" in unknown["limitsTitle"]
    failed = _smoke(tmp_path, "", [_session("s1")])  # 한도 API 를 못 읽어도 0% 로 꾸미지 않는다
    assert failed["limits"] == "한도 확인 못 함" and "읽지 못했어요" in failed["limitsTitle"]
    wins = [{"type": "five_hour", "status": "allowed", "utilization": 0.42, "resetsAt": far, "t": now},
            {"type": "seven_day", "status": "allowed_warning", "utilization": 0.91, "resetsAt": far, "t": now - 7200}]
    got = _smoke(tmp_path, "", [_session("s1")], extra={"GET /api/account-limits": {"windows": wins}})
    assert "5시간 42%" in got["limits"] and "⚠ 주간 91%" in got["limits"] and "알 수 없음" not in got["limits"]
    assert "오래된 값" in got["limitsTitle"] and "에 받은 값" in got["limitsTitle"]
    rej = _smoke(tmp_path, "", [_session("s1")], extra={"GET /api/account-limits": {"windows": [dict(wins[0], status="rejected", utilization=1.0)]}})
    assert "✕ 5시간 100%" in rej["limits"]
    # 다른 화면에서도 늘 보인다
    assert "5시간 42%" in _smoke(tmp_path, "settings", [_session("s1")], extra={"GET /api/account-limits": {"windows": wins}})["limits"]


def test_header_limits_refetch_on_timer_without_session_events():
    """세션 이벤트가 없어도 한도를 주기로 다시 읽는다(상태줄 감싸개가 나중에 값을 써도 헤더가 '한도 확인 못 함' 에 머물지 않게)."""
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "setInterval(function () { if (!document.hidden && renderedOnce) loadLimits(); }, 30000);" in app


def test_statusline_record_shows_real_values_in_account_limits(tmp_path):
    """감싸개가 쓴 기록 모양 그대로 서버가 5시간 68% 로 바꿔 낸다."""
    import json, sys, time
    sys.path.insert(0, str(STATIC.parent))
    from store import statusline_windows
    now = time.time()
    (tmp_path / "statusline_limits.json").write_text(json.dumps({"t": now, "rate_limits": {"five_hour": {"used_percentage": 68, "resets_at": now + 3600}, "seven_day": {"used_percentage": 39, "resets_at": now + 86400}}}), encoding="utf-8")
    w = statusline_windows(tmp_path)
    assert w["five_hour"]["utilization"] == 0.68 and w["seven_day"]["utilization"] == 0.39 and w["five_hour"]["source"] == "statusline"


def _post_vars(block: str) -> dict:
    return {k: v.strip() for k, v in re.findall(r"(--[a-z0-9-]+):\s*([^;]+);", block)}


def test_post_colors_are_assigned_by_role():
    """Cozy Office 색은 역할로만 쓴다(2026-11-19): 주 = 남색, 알림 = 파랑, 경고 = 노랑, 오류 = 빨강, 승인/성공 = 초록, 확인 못 함 = 보라. 빨강은 오류에만, 로고는 남색."""
    css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    light_raw = _post_vars(css.split(':root[data-theme="post"] {', 1)[1].split("\n}", 1)[0])
    dark_raw = dict(light_raw, **_post_vars(css.split(':root[data-theme="post"][data-mode="dark"] {', 1)[1].split("\n}", 1)[0]))
    # 옛 변수는 tokens.css 의 역할 토큰을 가리키는 별칭이라, 값은 토큰까지 따라가 풀어서 본다(밝게·어둡게 따로)
    tk = (STATIC / "tokens.css").read_text(encoding="utf-8")
    tk_light = _post_vars(tk.split(':root[data-theme="post"][data-mode="dark"]', 1)[0])
    tk_dark = dict(tk_light, **_post_vars(tk.split(':root[data-theme="post"][data-mode="dark"] {', 1)[1]))

    def _resolve(d):
        out = {}
        for k, v in d.items():
            seen = 0
            while re.fullmatch(r"var\((--[\w-]+)\)", v) and seen < 10:
                v = d.get(re.fullmatch(r"var\((--[\w-]+)\)", v).group(1), v)
                seen += 1
            out[k] = v
        return out
    light = _resolve(dict(tk_light, **light_raw))
    dark = _resolve(dict(tk_dark, **dark_raw))
    # 옛 변수는 역할로 이어진다 — 주 버튼·고른 칸이 빨강이 아니다
    assert light_raw["--accent"] == "var(--pri)" and light_raw["--btn"] == "var(--pri)" and light_raw["--accent-fill"] == "var(--pri)" and light_raw["--pri"] == "var(--c-primary-fill)" and light["--pri"] == "#24304A"
    assert light_raw["--attn"] == "var(--warn)" and light_raw["--danger"] == "var(--err-fill)" and light_raw["--st-now"] == "var(--pri)"
    assert "--accent" not in _post_vars(css.split(':root[data-theme="post"][data-mode="dark"] {', 1)[1].split("\n}", 1)[0])  # 어두운 모드는 역할 값만 바꾼다
    # 판정 D4 → R3(v5): 덱 맨 위 카드는 메모와 같은 남색 1.5px 실선 하나, 단단한 그림자는 앱 전체 0개
    assert '.po-dc.is-top { padding: var(--s-4) var(--s-5); border: var(--line-w-2) solid var(--btn-edge); border-radius: var(--r-lg); background: var(--btn-face); box-shadow: var(--sh-btn); }' in css and "box-shadow: 0 3px 0 var(--btn-drop)" not in css
    assert '--sh-btn: none;' in (STATIC / "tokens.css").read_text(encoding="utf-8")
    assert '.po-dc-unk.is-top { border-color: var(--unk-line); }' in css and "dashed var(--ask-line)" not in css and "outline: 6px solid var(--paper)" not in css
    # 로고는 남색(어둡게 크림) — 빨강은 오류에만(2026-11-28 사용자 결정)
    assert "#C73E31" not in css and light["--brand"] == "#24304A" and dark["--brand"] == "#F3EEE3"
    assert _ratio(light["--brand"], light["--paper"]) >= 3 and _ratio(dark["--brand"], dark["--paper"]) >= 3  # 그림 대비 3:1
    # 글자 4.5:1 — 역할 글자색은 바탕·종이·옅은 바탕 위에서, 채움 위 글자는 채움 위에서(밝게·어둡게 둘 다)
    for name, v in (("light", light), ("dark", dark)):
        def ratio(a, b):
            x, y = sorted((_lum(v[a] if a.startswith("--") else a), _lum(v[b] if b.startswith("--") else b)), reverse=True)
            return (x + 0.05) / (y + 0.05)
        for role in ("ask", "warn", "err", "ok", "unk"):
            for ground in ("--bg", "--paper", "--surface", f"--{role}-bg"):
                assert ratio(f"--{role}", ground) >= 4.5, (name, role, ground, ratio(f"--{role}", ground))
        for role in ("ask", "err", "ok"):
            assert ratio(v.get(f"--on-{role}", "#FFFFFF"), f"--{role}-fill") >= 4.5, (name, role)
        assert ratio("--on-warn", "--warn-fill") >= 4.5 and ratio("--on-pri", "--pri") >= 4.5, name
    # 버튼 말씨: 1.5px 선 하나(그림자 없음, R5). 승인(초록)·위험(빨강)은 역할 속성으로만
    assert "border: 1.5px solid var(--bd); background: var(--btn-face); color: var(--text);" in css and "box-shadow: 0 2px 0 var(--btn-drop)" not in css
    assert ':root[data-theme="post"]:root[data-theme="post"] .pill[data-color-role="ok"] { border-color: var(--ok-fill); background: var(--ok-fill);' in css
    assert ':root[data-theme="post"]:root[data-theme="post"] .pill[data-color-role="err"] {' in css and 'border-color: var(--err-fill); background: var(--err-fill);' in css
    assert ':root[data-theme="post"] :focus-visible { outline: var(--line-w-2) solid var(--c-focus, var(--focus)); outline-offset: 2px; }' in css
    # 답을 기다리는 표시는 알림(파랑), 그 안에서 승인·계획은 경고, PR 검사 실패는 오류
    assert ".po-st-turn { background: var(--ask-fill); color: var(--on-ask); }" in css and '.po-st-turn[data-color-role="warn"] { background: var(--warn-fill);' in css and '.po-st-turn[data-color-role="err"] { background: var(--err-fill);' in css
    assert ".po-stc-err { color: var(--err); }" in css and "background: var(--ask-fill)" in css.split(".prail-badge {", 1)[1].split("}", 1)[0]
    # 도장: 승인/성공 = 초록(전에는 강조색 빨강). 결재란 끝난 칸은 도장 대신 끝남 아이콘(초록 채움, studio 디자인 3 R13)
    assert "border: 4px double var(--ok-line); color: var(--ok);" in css and ".sti-done { fill: var(--ok-fill); }" in css and ".po-kyul .done em::after" not in css
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "'data-color-role': N.allowRole(r)" in app and "'data-color-role': verbs[0] === '이번만 지우기' ? 'err' : 'ok'" in app and "'data-color-role': 'ok' }, disabled: busy, text: '이 계획대로 진행하기'" in app
    assert "function turnTone(s)" in app and "turnTone: turnTone" in app
    home = (STATIC / "post-home.js").read_text(encoding="utf-8")
    assert "function toneOf(it)" in home and "'data-color-role': toneOf(it)" in home


def test_post_notice_bubble_is_a_button_colored_by_kind():
    """햄버거 옆 알림 말풍선(Cozy Office): 종류의 역할 색 · 아이콘 · 이름표 · › 가 있는 버튼 모양, 옆 단추는 하는 일을 글자로 말한다(「나중에」 = 말풍선에서만 접기)."""
    css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    for tone in ("ask", "warn", "err", "ok", "unk", "info"):
        assert f'.top .nb-bubble[data-color-role="{tone}"] {{ --bub-bg:' in css, tone
    assert '.top [data-ui="bubble-main"]:hover span { text-decoration: none; }' in css  # 링크처럼 밑줄이 생기지 않는다
    assert '.top .nb-bubble:has([data-ui="bubble-main"]:hover) { transform: translateY(-1px);' in css and '.top .nb-bubble:has([data-ui="bubble-main"]:active) { transform: translateY(2px);' in css  # 올리면 뜨고 누르면 내려간다
    assert ".top .nb-bubble :focus-visible { outline: var(--line-w-2) solid var(--c-focus, var(--focus));" in css
    nb = css.split("알림 말풍선: 위쪽 줄 안", 1)[1].split("새 작업(시안 new)", 1)[0]
    assert not re.findall(r"#[0-9a-fA-F]{6}\b", re.sub(r"--bub-hover: #[0-9A-Fa-f]{6}", "", re.sub(r"/\*.*?\*/", "", nb, flags=re.S)))  # 색은 역할 변수로만(올렸을 때 채움 넷은 예외)
    root = css.split(':root[data-theme="post"] {', 1)[1].split("\n}", 1)[0]
    for tone in ("ask", "warn", "err", "ok"):  # 값으로 적은 올렸을 때 채움도 그 위 글자와 4.5:1
        tokens = (STATIC / "tokens.css").read_text(encoding="utf-8").split('[data-mode="dark"]', 1)[0]  # 밝은 모드 값
        hov_t = re.search(r'\.nb-bubble\[data-color-role="%s"\] \{[^}]*--bub-hover: var\((--c-[\w-]+)\);' % tone, css).group(1)
        ink_t = re.search(r"--on-%s: var\((--c-[\w-]+)\);" % tone, root).group(1)
        hov = re.search(re.escape(hov_t) + r": (#[0-9A-Fa-f]{6});", tokens).group(1)
        ink = re.search(re.escape(ink_t) + r": (#[0-9A-Fa-f]{6});", tokens).group(1)
        assert _ratio(ink, hov) >= 4.5, (tone, ink, hov)
    for tone in ("warn", "err"):  # 같은 일은 자리마다 같은 색: 접힌 목록 동그라미 · 차분 목록 · 세션 머리 줄도 역할을 따른다
        assert f'.rail-ring.turn[data-color-role="{tone}"]::after {{ background: var(--{tone}-fill); }}' in css
        assert f'.po-ml-turn[data-color-role="{tone}"] small {{ color: var(--{tone}); }}' in css
        assert f'.eb.po-eb[data-state][data-color-role="{tone}"] {{ color: var(--{tone}); }}' in css
    assert ".nb-dot { top: var(--s-1); right: var(--s-1);" in css and "background: var(--text); color: var(--on-pri);" in css  # 숫자 원은 종류와 묶지 않은 한 색(R9). 4px 는 --s-1
    assert ".ptop-vdot" in css and '.nb-eb[data-color-role="info"] { --nb-tone: var(--ask);' in css  # 새 판 = 새 소식(파랑)으로 한 가지
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    host = app[app.index("function noticeHost()"):app.index("function limitEl()")]
    assert "class: 'nb-ic'" in host and "class: 'nb-kind', text: it.word" in host and "class: 'nb-line', text: it.text" in host and "icon('chev', 14)" in host
    assert "NoticeBubble(" in host and "Button(" not in host.replace("IconButton(", "")  # 말풍선은 버튼이 아니라 쪼갠 컴포넌트(ui-btn 규칙이 안 덮는다)
    assert "closeLegacy: 'nb-x'" in host and "closeText: '닫기'" in host and "onClose: dismissBubble" in host and "이 알림 닫기" not in app
    assert "var NB_LATER = '말풍선에서만 접어요. 알림 목록(종 버튼)에는 남아 있어요';" in app  # ✕ 가 하던 일(지우기·읽음이 아니라 이 탭에서 말풍선만 접기)을 이름표로
    assert "role: it.tone" in host and "'data-color-role': top.tone" in host  # 말풍선과 알림 단추 배지가 같은 역할 색
    assert "return ['attn', '오류로 멈춤', 'err'];" in app and "'data-color-role': eb[2] || (stt === 'turn' ? turnTone(s) || null : null)" in app  # API 오류로 멈춘 세션의 머리 줄 = 오류 빨강
    assert "'data-color-role': st.tone === 'attn' ? turnTone(s) || null : null, 'aria-label': say" in app and "tone: turnTone(s), station:" in app


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_notice_bubble_line_and_post_button_parts(tmp_path):
    s, p = _perm_session()
    got = _smoke(tmp_path, "", [s], [p])
    assert got["bubble"] == "승인 요청 · 권한 일 · Bash 사용을 허용할까요?"  # 한 건이면 「외 N건」 이 없다
    # Cozy Office 로 바꾸면 같은 알림이 버튼 모양으로 다시 그려진다: 이름표 · 내용 · (+N) · 「나중에」 가 따로 있다(Post 분기를 실제로 돌린다)
    post = _smoke(tmp_path, "", [s], [p], actions=[{"theme": "post"}])
    assert post["bubble"] == "승인 요청권한 일 · Bash 사용을 허용할까요?닫기", post["bubble"]
    s2, q = _q_session()
    two = _smoke(tmp_path, "", [s, s2], [p, q], actions=[{"theme": "post"}])
    assert two["bubble"].endswith("닫기") and "+1" not in two["bubble"] and "외 1건" not in two["bubble"], two["bubble"]  # 알림이 몇 건인지는 옆 알림 단추 숫자 한 곳에만(말풍선의 +N 은 뺐다)
    later = _smoke(tmp_path, "", [s], [p], actions=[{"theme": "post"}, {"click": ".nb-x"}])
    assert later["bubble"] == "" and later["dot"] == 1 and any(k.startswith("req:") for k in json.loads(later["ss"].get("bh-nb-dismissed", "[]")))  # 「나중에」 = 말풍선만 접고 알림 단추의 배지는 남는다
    blocked = _session("s3", title="막힌 일", status="idle", lastBlock={"t": 2, "kind": "cannot_check", "open": True})
    assert _smoke(tmp_path, "", [blocked])["bubble"] == "확인 못 함 · 막힌 일 · 통과도 위반도 아니에요"  # 검사 불능을 막힘으로 뭉개지 않는다
    done = _smoke(tmp_path, "", [s], [p], extra={"POST /api/requests/p1/answer": {"ok": True}}, actions=[{"click": ".nb-say"}])
    assert "승인 요청 · 권한 일" in done["dialog"] and "이번만 허락" in done["dialog"]


def test_notice_assets_wired_and_css_uses_variables_only():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert html.index('src="/api-notice.js"') < html.index('src="/notice-logic.js"') < html.index('src="/app.js"')
    css = sauce_css("app.css").split("알림 말풍선 · 팝업 · 헤더 계정 한도(#1016)", 1)[1]
    assert "prefers-reduced-motion: no-preference" in css and "animation: nb-in" in css  # 움직임 줄이기면 등장 효과 없음
    assert ".nb-bubble[hidden]" in css and "max-width: min(460px, calc(100vw - 32px))" in css  # 좁은 화면에서 넘치지 않게
    body = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    assert not re.findall(r"#[0-9a-fA-F]{3,8}\b", re.sub(r"--nb-err:[^;]+;", "", re.sub(r"\.nb-warn[^}]*\}|rgba\([^)]*\)", "", body)))  # 색은 변수(단, 경고 글자 두 색·그림자는 예외)
    post = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    assert "--bub-bg" in post and "--bub-ink" in post and "--bub-dot" in post  # Post 도 변수만 덮는다
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    nb = app[app.index("알림 말풍선 · 팝업 · 계정 한도(#1016)"):app.index("첫 화면 · 자동 점검 (시안 01)")]
    ui = (STATIC / "ui.js").read_text(encoding="utf-8")
    assert "innerHTML" not in nb and "UI.Dialog(" in nb and "titleId: 'nb-h'" in nb  # 알림 창은 UI.Dialog 로 만든다(aria-modal·Esc 는 ui.js 한 곳)
    assert "role: 'dialog'" in ui and "aria-modal" in ui and "'Escape'" in ui and ui.count("aria-modal") == 2 and "aria-modal" not in app
    # 검토 반영: NodeList 에는 filter 가 없다(진짜 브라우저), 같은 알림이면 팝업을 통째로 다시 만들지 않는다, 답하는 동안은 넘기지 않는다
    assert "UI.Dialog(" in nb and not re.search(r"querySelectorAll\([^)]*\)\.(filter|map)", nb)  # Tab 가둠·Esc·inert 는 UI.Dialog(ui.js)가 맡는다
    assert "patchChildren(nb.dlg" in nb and "clear(nb.dlg)" not in nb
    assert re.search(r"function nbMove\(step\) \{[^}]*nb\.busy", nb)


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_notice_popup_does_not_quick_allow_what_it_cannot_show_in_full(tmp_path):
    """#1016 검토: 팝업에서 내용을 다 못 보여 주는 승인(파일 쓰기·MCP·샌드박스 해제·백그라운드·긴 명령·계획)은 빠른 허락 단추 없이 [자세히 보기]·[거절] 만."""
    def pop(**kw):
        s, r = _perm_session()
        r = dict(r, **kw)
        return _smoke(tmp_path, "", [s], [r], actions=[{"click": ".nb-btn"}])
    cases = {
        "write": dict(toolName="Write", toolInput={"file_path": "docs/a.md", "content": "본문"}),
        "edit": dict(toolName="Edit", toolInput={"file_path": "docs/a.md", "old_string": "a", "new_string": "b"}),
        "mcp": dict(toolName="mcp__abap__write", toolInput={"x": 1}, mcp={"server": "abap", "tool": "write"}),
        "sandbox": dict(toolInput={"command": "ls", "dangerouslyDisableSandbox": True}),
        "background": dict(toolInput={"command": "sleep 9", "run_in_background": True}),
        "long": dict(toolInput={"command": "echo " + "x" * 700}),
    }
    for name, kw in cases.items():
        got = pop(**kw)["dialog"]
        assert "이번만 허락" not in got and "다시 묻지 않기" not in got, name
        assert "여기서 내용을 다 보여 줄 수 없어요" in got and "자세히 보기" in got and "하지 않기" in got, name
    # 계획은 [계획 보기 · 진행 정하기] 만(고쳐 달라고 하기는 이유가 필요해 전체 화면에서)
    plan = pop(toolName="ExitPlanMode", toolInput={"plan": "## 계획"})["dialog"]
    assert "계획 보기 · 진행 정하기" in plan and "이 계획대로 진행" not in plan and "하지 않기" not in plan
    # 다 보이는 명령(600자 이하)은 자르지 않고 전체를 보인다. 되돌릴 수 없는 일은 승인 화면과 같은 말
    full = "echo " + "y" * 590
    ok = pop(toolInput={"command": full})["dialog"]
    assert full in ok and "이번만 허락" in ok
    assert "되돌릴 수 없는 일" in pop(risk="irreversible", toolInput={"command": "rm -rf build"})["dialog"]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_notice_popup_locks_then_moves_on_when_item_is_handled_elsewhere(tmp_path):
    """#1016 검토: 보던 알림이 다른 곳에서 처리돼 사라지면 안내와 함께 잠깐 단추를 막은 뒤 다음 알림을 보인다(눈 깜짝할 새 다른 알림에 답하지 않게)."""
    s, q = _q_session()
    s2, p = _perm_session()
    handled = dict(s, status="idle", pendingRequestIds=[])
    got = _smoke(tmp_path, "", [s, s2], [q, p], actions=[{"click": ".nb-btn"}, {"set": {"GET /api/sessions/s1": handled}}, {"emit": ["session", {"id": "s1"}]}])
    assert "이 알림은 이미 처리됐어" in got["dialog"] and "이번만 허락" not in got["dialog"]  # 다음 알림을 바로 그리지 않는다
    assert "다음 알림을 불러올게요" in got["dialog"] and "허락" not in got["dialog"].replace("이미 처리됐어", "")  # 잠긴 동안은 눌러 답할 단추가 없다
    after = _smoke(tmp_path, "", [s, s2], [q, p], actions=[{"click": ".nb-btn"}, {"set": {"GET /api/sessions/s1": handled}}, {"emit": ["session", {"id": "s1"}]}, {"wait": 1300}])
    assert "이 알림은 이미 처리됐어" not in after["dialog"] and "승인 요청 · 권한 일" in after["dialog"] and "이번만 허락" in after["dialog"]
    # 내가 답해서 사라진 알림은 안내 없이 바로 다음으로(결과 안내는 한 번)
    mine = _smoke(tmp_path, "", [s, s2], [q, p], extra={"POST /api/requests/q1/answer": {"ok": True}}, actions=[{"click": ".nb-btn"}, {"click": "[data-k=opt-0-0]"}])
    assert "이미 처리됐어" not in mine["dialog"] and "세션에 답을 전했어요." in mine["dialog"] and "승인 요청 · 권한 일" in mine["dialog"]
    # 다른 알림으로 넘기면 안내·고른 답은 비워진다
    multi = dict(q, questions=[{"question": "색은?", "multiSelect": True, "options": [{"label": "빨강"}, {"label": "파랑"}]}])
    moved = _smoke(tmp_path, "", [s, s2], [multi, p], actions=[{"click": ".nb-btn"}, {"click": "[data-k=opt-0-0]"}, {"click": "[data-k=next]"}, {"click": "[data-k=prev]"}])
    assert "답 보내기" in moved["dialogDisabled"]  # 처음으로 돌아와도 고른 것이 없다
    kept = _smoke(tmp_path, "", [s, s2], [multi, p], actions=[{"click": ".nb-btn"}, {"click": "[data-k=opt-0-0]"}, {"emit": ["session", {"id": "s2"}]}])
    assert "답 보내기" not in kept["dialogDisabled"]  # 같은 알림이면 다른 세션 갱신에 고른 답이 지워지지 않는다


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_notice_dismiss_id_for_api_error_without_time_uses_kind_and_status(tmp_path):
    api = _session("s4", title="로그인 일", status="idle", apiIssue={"kind": "auth", "status": 401})  # 받은 때(t)를 모른다
    got = _smoke(tmp_path, "", [api], actions=[{"click": ".nb-x"}])
    assert json.loads(got["ss"]["bh-nb-dismissed"]) == ["api:s4:auth:401"]
    other = _smoke(tmp_path, "", [_session("s4", title="로그인 일", status="idle", apiIssue={"kind": "other", "status": 500})], extra={"__ss": {"bh-nb-dismissed": '["api:s4:auth:401"]'}})
    assert other["bubble"].startswith("오류 · 로그인 일 · 서버가 오류를 돌려줬어요")  # 종류가 다른 새 오류는 다시 뜬다


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_theme_switch_keeps_session_input_choices_and_focus(tmp_path):
    """테마를 바꿔 화면을 다시 만들어도 이어서 요청 글·질문 카드에서 고른 값이 남는다(Post 위쪽 줄 테마 단추가 부르는 경로)."""
    q1 = {"id": "q1", "sessionId": "s1", "kind": "question", "status": "pending", "questions": [{"question": "색은?", "multiSelect": True, "options": [{"label": "빨강"}, {"label": "파랑"}]}]}
    chat = [{"t": 5, "role": "req", "id": "q1", "kind": "question", "title": "색은?", "answer": None}]
    sess = [_session("s1", chat=chat, pendingRequestIds=["q1"], status="waiting")]
    acts = [{"type": "#follow", "value": "표 순서를 바꿔 줘"}, {"click": ".qopt", "index": 1}, {"focus": "#follow"}, {"theme": "post"}, {"theme": "sauce"}, {"read": "#follow"}]
    got = _smoke(tmp_path, "s/s1", sess, [q1], actions=acts)
    assert got["values"][-1] == "표 순서를 바꿔 줘"  # 글이 두 번 바뀐 뒤에도
    assert got["pressed"][:2] == ["false", "true"]  # 고른 보기가 그대로
    assert got["activeId"] == "follow"  # 포커스도 돌아온다


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_theme_switch_keeps_request_screen_inputs(tmp_path):
    plan = {"id": "pl1", "sessionId": "s1", "kind": "permission", "status": "pending", "toolName": "ExitPlanMode", "toolInput": {"plan": "1. 문서 고치기"}}
    sess = [_session("s1", status="waiting", pendingRequestIds=["pl1"])]
    got = _smoke(tmp_path, "r/pl1", sess, [plan], actions=[{"click": "[data-plan-revise]"}, {"type": "#plan-why", "value": "문서만 먼저"}, {"type": "#say", "value": "잠깐만"},
                                                         {"theme": "post"}, {"read": "#plan-why"}, {"read": "#say"}])
    assert got["values"][-2:] == ["문서만 먼저", "잠깐만"]  # 이유 칸은 열린 채, 말하기 칸 글도 그대로


def test_theme_switch_rerenders_every_route_and_resets_post_sig():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    handler = app[app.index("document.addEventListener('bh-theme'"):]
    handler = handler[:handler.index("});")]
    assert "route.name ===" not in handler and "renderRoute()" in handler  # 홈·세션·요청·새 작업만이 아니라 모든 화면
    assert "snapFields()" in handler and "view.keep" in handler and "restoreFields(snap)" in handler
    build = app[app.index("function build() {"):]
    assert "postSig = ''" in build[:build.index("post = isPostTheme()")]  # 다시 만든 안내판 칸이 빈 채 남지 않게
    assert "keep: function () { return built" in app and "keep: function () { return { why: why" in app


def test_post_home_deck_restores_focus_after_redraw():
    js = (STATIC / "post-home.js").read_text(encoding="utf-8")
    paint = js[js.index("function paintDeck()"):js.index("/* 차분:")]
    assert "var mark = focusMark();" in paint and "focusBack(mark);" in paint  # 덱을 다시 그려도 포커스를 돌려놓는다
    assert "CSS.escape(id)" in js  # pickTop 의 선택자
    assert "stampKind" in js and "it.stampKind === 'plan'" in js  # 도장이 찍힌 카드의 종류 글


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_1042_rule_raw_json_lives_in_details_tech_info_not_in_the_card(tmp_path):
    raw = [{"type": "addRules", "rules": [{"toolName": "Bash", "ruleContent": "touch:*"}], "behavior": "allow", "destination": "session"}]
    req = {"id": "p1", "sessionId": "s1", "kind": "permission", "status": "pending", "toolName": "Bash", "note": "touch 는 목록에 없어요",
           "toolInput": {"command": "touch a", "description": "Create the file"}, "hasSuggestions": True,
           "suggestionText": ["이 세션: 허용 규칙 추가 - Bash(touch:*)"], "suggestions": raw}
    text = _smoke(tmp_path, "r/p1", [_session("s1", pendingRequestIds=["p1"])], [req])["text"]
    assert text.count('"addRules"') == 1 and "추가될 규칙 원문" in text
    assert text.index("기술 정보") < text.index("추가될 규칙 원문") < text.index('"addRules"')  # 원문은 기술 정보 안
    assert "이 세션: 허용 규칙 추가 - Bash(touch:*)" in text  # 쉬운 말 목록은 그대로
    none = _smoke(tmp_path, "r/p1", [_session("s1", pendingRequestIds=["p1"])], [dict(req, suggestions=None)])["text"]
    assert "추가될 규칙 원문" not in none and "이 세션: 허용 규칙 추가" in none


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_mcp_ok_without_servers_shows_no_connector_line(tmp_path):
    """서버가 커넥터 로그인 전을 빼고 보내면(state ok, 빈 목록) 세션 화면에 MCP 띠도 커넥터 한 줄도 없다."""
    ok = _smoke(tmp_path, "s/s1", [_session("s1", mcp={"state": "ok", "servers": [], "canReconnect": True})])
    assert "커넥터" not in ok["text"] and "연결이 안 된 도구가 있어요" not in ok["text"] and "<div.banner.mcp>" not in ok["dump"]


# ---- Post 테마 검증 플로우 C(2026-11-18): 상태·숫자 정합 ----

@pytest.mark.skipif(not NODE, reason="node 없음")
def test_post_verify_c_docs_gone_folder_is_not_failure_and_not_asked_again(tmp_path):
    """작업 폴더가 없어진 세션(서버 409)은 "읽기 실패" 와 따로 "폴더가 없어 읽지 못함" 으로 알리고, 다시 그려도 또 묻지 않는다."""
    extra = {"__status": {"GET /api/sessions/s2/files": 409}, "GET /api/sessions/s2/files": {"error": "세션의 작업 폴더가 없어요."}}
    got = _smoke(tmp_path, "docs", [_session("s1"), _session("s2", cwd="C:/w/gone")], extra=extra)
    assert "1개 세션은 작업 폴더가 없어져서(지운 폴더 등) 문서를 읽지 못했어요." in got["text"]
    assert "세션의 문서를 읽지 못했어요" not in got["text"] and "git 상태를 읽지 못해서" not in got["text"]  # 서버 오류·git 못 읽음과 섞지 않는다
    assert "아직 고객 양식으로 내보낸 산출물이 없어요." in got["text"]
    flow = (STATIC / "flow-ui.js").read_text(encoding="utf-8")
    assert "GONE_RECHECK_MS" in flow and "goneDirs[key] = Date.now()" in flow  # 같은 세션·폴더는 잠깐 다시 묻지 않는다


_POST_C_NODE = r"""
const path = require('path');
const L = require(path.join(process.argv[1], 'flow-logic.js'));
const P = require(path.join(process.argv[1], 'post-logic.js'));
const out = {};
const s = { id: 'a', status: 'idle', group: 'todo', pendingRequestIds: ['r1'] };
const answered = sess => (sess.pendingRequestIds || []).filter(r => r !== 'r1');  // r1 은 이미 답한 요청
out.plain = P.stateOf(s, L);
out.passed = P.stateOf(s, L, answered);
P.useOpenIds(answered);
out.registered = P.stateOf(s, L);
P.useOpenIds(null);
out.reset = P.stateOf(s, L);
out.label = P.FILTERS.map(f => f.label).join(',');
// 같은 순간: 답을 기다리는 일 세션 2(대기 요청 2건 세션 + 올릴 차례 세션), 확인 못 함 1, 일하는 중이에요 1, 끝났어요 1
const list = [
  { id: 'q', status: 'idle', group: 'todo', pendingRequestIds: ['r2', 'r3'] },
  { id: 'd', status: 'idle', group: 'todo', turnSkill: 'deliver', pendingRequestIds: [] },
  { id: 'u', status: 'idle', group: 'idle', pendingRequestIds: [], lastBlock: { kind: 'cannot_check', open: true } },
  { id: 'r', status: 'running', group: 'running', pendingRequestIds: [] },
  { id: 'e', status: 'ended', group: 'idle', pendingRequestIds: [] }];
out.turnItems = L.turnItems(list).length;
out.counts = L.counts(list);
out.filter = P.filterCounts(list.map(x => P.stateOf(x, L)));
process.stdout.write(JSON.stringify(out));
"""


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_post_verify_c_state_uses_open_ids_and_filter_name_differs_from_turn():
    r = subprocess.run([NODE, "-e", _POST_C_NODE, str(STATIC)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    # 이미 답한 요청만 남은 세션은 답을 기다리는 일가 아니다 — 직접 넘기든 화면이 알려 두든(useOpenIds) 같고, 안 알리면 서버 값을 믿는다
    assert out["plain"] == "turn" and out["passed"] == "idle" and out["registered"] == "idle" and out["reset"] == "turn"
    # 목록 걸러보기는 답을 기다리는 일 + 막힘 + 확인 못 함 묶음이라 "답을 기다리는 일" 가 아니라 "할 일" 이다(홈·띠의 답을 기다리는 일 N건과 이름이 겹치지 않게)
    assert out["label"] == "전체,내 차례,일하는 중,끝남"
    # 답을 기다리는 일 건수(요청·올릴 차례 하나하나) 3 = 홈 타일·띠·알림의 답을 기다리는 일, 할 일(세션 수) 3 = 답을 기다리는 일 세션 2 + 확인 못 함 1
    assert out["turnItems"] == 3 and out["counts"]["todo"] == 2 and out["counts"]["unsure"] == 1 and out["counts"]["running"] == 1
    assert out["filter"] == {"all": 5, "turn": 3, "run": 1, "done": 1}



# ---- Post 파이프라인 탭(post-pipeline.js) ----
_POST_PIPELINE_NODE = r"""
const path = require('path');
const dir = process.argv[1];
const L = require(path.join(dir, 'flow-logic.js'));
const PL = require(path.join(dir, 'post-logic.js'));
const P = require(path.join(dir, 'post-pipeline.js'));
const it = (n, o) => Object.assign({ number: n, req: 'REQ-00' + n, dev: 'DEV-00' + n, title: 't' + n, kind: '', spec: false, prs: [] }, o);
const items = [
  it(1, { spec: true }), it(2, { prs: [{ number: 9, kind: 'spec' }] }), it(3, { spec: true, prs: [{ number: 10, kind: 'work' }] }), it(4, { kind: '설정' }),
  it(5, { unsure: true, prs: [{ number: 11, kind: 'spec' }] }), it(6, { done: true, prs: [{ number: 12, kind: 'work' }] }), it(7), it(8, { spec: true }), it(9, { spec: true })
];
const sessions = [
  { id: 'a', title: 'Spec 쓰기 DEV-007', flowId: 'spec', status: 'running', group: 'running', updatedAt: 1 },
  { id: 'b', branch: 'feat/40-dev008-list', status: 'idle', group: 'todo', pendingRequestIds: ['r'], updatedAt: 1 },
  { id: 'c', flowPr: { number: 10, state: 'OPEN' }, status: 'idle', group: 'idle', updatedAt: 1 },
  { id: 'd', flowReason: '이전 세션에서 넘김 DEV-009', status: 'idle', group: 'idle', lastBlock: { kind: 'blocked', open: true }, updatedAt: 1 },
  { id: 'e', title: 'DEV-009 다시', status: 'running', group: 'running', updatedAt: 5 },
  { id: 'f', title: 'DEV-001 넘김', status: 'running', group: 'running', handedOffTo: 'g', updatedAt: 9 }
];
const out = {};
out.nums = P.numsIn('feat: DEV-013 (DEV-013) feat/881-dev013-x REQ-19 device12 DEV-1234567');
out.lanes = P.board(items, sessions, L, PL).map(l => l.map(c => c.item.number + ':' + c.state + (c.session ? '@' + c.session.id : '')));
out.lane = [P.laneOf(it(1, { done: true, kind: '설정' })), P.laneOf(it(2), [{ flowId: 'spec' }]), P.laneOf(it(3, { unsure: true }), [{ flowId: 'spec' }])];
out.sub = [P.summary({ items, hidden: 2 }), P.summary({ items: [it(1, { req: '' })] })];
out.groups = P.groups([{ cwd: '/a', data: { repo: { key: 'k', name: 'r' }, state: 'yes', loading: true } }, { cwd: '/b', data: { repo: { key: 'k', name: 'r' }, state: 'yes' } },
  { cwd: '/c', data: { repo: { key: 'z', name: 'z' }, state: 'no' } }, { cwd: '/d', error: { status: 403 } }]).map(g => g.key + ':' + g.cwds.join('+') + ':' + !!g.data.loading);
const pl = (prs) => { const r = P.prLine({ prs }); return r ? [r.g, r.tone, r.text] : null; };
out.prLine = [pl([]), pl([{ number: 858, kind: 'work', checks: 'fail' }]), pl([{ number: 812, kind: 'work', checks: 'pass', awaitApproval: true }]),
  pl([{ number: 5, kind: 'work', checks: 'pending' }]), pl([{ number: 6, kind: 'work', checks: 'pass', draft: true }]), pl([{ number: 7, kind: 'work', checks: 'pass' }]),
  pl([{ number: 3, kind: 'spec', checks: 'fail' }, { number: 4, kind: 'work', checks: 'pass', awaitApproval: true }]), pl([{ number: 9, kind: 'work', checks: 'pass' }, { number: 8, kind: 'work', checks: 'fail' }])];
out.sessLabel = [P.sessLabel('turn', 'err'), P.sessLabel('turn', 'warn'), P.sessLabel('turn', ''), P.sessLabel('blocked', null), P.sessLabel('run', null)];
process.stdout.write(JSON.stringify(out));
"""


@pytest.mark.skipif(NODE is None, reason="node 가 없다")
def test_post_pipeline_attaches_sessions_and_places_lanes():
    r = subprocess.run([NODE, "-e", _POST_PIPELINE_NODE, str(STATIC)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["nums"] == [13, 19]  # 브랜치의 dev013 도 번호, device12·일곱 자리는 아니다
    # 칸: 1 요구사항(미정·아무것도 없음) · 2 Spec(Spec PR·Spec 세션) · 3 개발(Spec 있음·설정) · 4 검토(작업 PR) · 5 머지됨
    # 세션: 이름(a)·브랜치(b)·세션 PR 번호(c)·플로우 사유(d) 로 붙는다. 넘긴 세션(f)은 붙이지 않는다. 한 건에 여럿이면 막힘이 앞선다(d > e)
    # 칸 안: 막힘 > 답을 기다리는 일 > 번호순
    assert out["lanes"] == [["5:idle"], ["2:idle", "7:run@a"], ["9:blocked@d", "8:turn@b", "1:idle", "4:idle"], ["3:wait@c"], ["6:idle"]]
    assert out["lane"] == [4, 1, 0]  # 완료가 먼저, 다음 단계 미정이면 Spec 세션이 있어도 요구사항 칸
    assert out["sub"] == ["SRS 9건 · Spec 있는 개발 건 4 · 설정 1 · 표준 0 · 보류·취소 2건 뺌", "원장 1건 · Spec 있는 개발 건 0 · 설정 0 · 표준 0"]
    assert out["groups"] == ["k:/a+/b:false", "z:/c:false"]  # 같은 저장소 worktree 는 한 판, 다 읽은 값이 읽는 중 값을 대신한다
    # 판정 P2: 카드 아래 줄의 PR 상태 — 일 PR 먼저, 여럿이면 급한 것(검사 실패 > 승인 대기 > 초안 > 검사 중 > 그 밖)
    assert out["prLine"] == [None, ["blocked", "err", "검사 실패 · PR #858"], ["wait", "", "승인 기다림 · PR #812"], ["run", "", "검사 중 · PR #5"],
                             ["idle", "", "초안 · PR #6"], ["wait", "", "검토 기다림 · PR #7"], ["wait", "", "승인 기다림 · PR #4"], ["blocked", "err", "검사 실패 · PR #8"]]
    # 판정 P4: 답을 기다리는 세션은 홈과 같은 이름 — PR 검사 실패는 「고쳐야 함」
    assert out["sessLabel"] == ["고쳐야 함", "승인 기다림", "답 기다림", "막힘", "일하는 중"]


def test_post_pipeline_wiring_route_rail_and_scoped_css():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    order = [html.index(f'src="/{n}"') for n in ("flow-logic.js", "post-logic.js", "post-home.js", "post-pipeline.js", "app.js")]
    assert order == sorted(order) and '<link rel="stylesheet" href="/post-pipeline.css">' in html
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "if (p === '/pipeline') return { name: 'pipeline' };" in app and "pipeline: pipelineView" in app
    assert "item('/pipeline', '파이프라인', 'route', nm === 'pipeline', '')" in app
    assert "!isPostTheme() || !window.BHPostPipeline" in app  # Sauce 로 주소를 치고 오면 안내만 한다
    js = (STATIC / "post-pipeline.js").read_text(encoding="utf-8")
    assert "innerHTML" not in js and "'/api/pipeline'" in js and "하네스는 이 순서를 지키게 해요." in js
    assert "요구사항을 확인하지 못했어요." in js  # 못 읽은 저장소는 빈 판이 아니라 이유를 보인다
    css = (STATIC / "post-pipeline.css").read_text(encoding="utf-8")
    rules = [ln for ln in css.splitlines() if "{" in ln and not ln.lstrip().startswith(("@media", "/*"))]
    assert rules and all(ln.lstrip().startswith(':root[data-theme="post"] .po-pl') or ln.lstrip().startswith(':root[data-theme="post"] a.po-pl') or ln.lstrip().startswith(':root[data-theme="post"] button.po-pl') for ln in rules)
    assert "border-left" not in css and "--bg:" not in css  # 시안에 없는 강조선·토큰 복사 없음


def test_post_home_B_session_chips_whats_new_and_pr_poll_and_letter_avatar():
    # 2026-11-18 Post 홈 검증 B. post-*.js 는 가짜 DOM 시험이 안 불러와서 원문 확인에 더해 Aside 실화면으로 봤다(docs/status/2026-11-18-post-verify-B.md).
    home = (STATIC / "post-home.js").read_text(encoding="utf-8")
    # 세션 표: 번호·기억·API 오류·고쳐야 함 칩. 기억을 모르면 ? 를 지어내지 않고 뺀다
    assert "L.issueOf(s)" in home and "L.prBadge(s.flowPr)" in home and "L.memoryOf(s)" in home and "m.kind !== 'unknown'" in home
    assert "L.prNeedsFix(s)" in home and "'고쳐야 함'" in home and "BHApiNotice.notice(s)" in home
    # 새 소식 칸은 세션이 없을 때·불러오는 중에도 붙고, 세션이 생기면 foot 으로 되돌린다
    assert home.count("restSlot.appendChild(slots.whatsSlot)") == 2 and "foot.appendChild(slots.whatsSlot)" in home
    # 검사가 실패한 PR 세션도 카드로 올리고, 한 세션의 요청 여럿은 "요청 +N". 덱 머리에는 숫자가 없다(요약 정리 — 수는 장면 아래 정리 줄에)
    assert "fix: true" in home and "return '고쳐야 함'" in home and "turnTotal" not in home and "h('h2', { text: '내 차례' })" in home
    assert "'요청 +' + it.more" in home and "].filter(Boolean).join(' · ')" in home  # G3: 요청 수와 시각은 한 묶음(좁은 폭에서 시각만 다음 줄로 떨어지지 않게)
    # 열린 PR 상태를 홈이 열려 있는 동안 1분마다 다시 읽고, 홈을 떠나면 멈춘다(Sauce 홈과 같은 간격)
    assert "MY_PRS_POLL_MS = 20000" in home and "clearInterval(prTimer)" in home and "delete fixBox.dataset.ready" in home
    ui = (STATIC / "flow-ui.js").read_text(encoding="utf-8")
    assert "var CACHE_MS = 60000;" in ui  # 확인 주기(20초)는 이 캐시(60초)보다 짧아야 캐시가 풀린 뒤 곧 새로 읽는다
    # #1066: 사무실 번들이 없을 때의 작은 아바타는 잘린 라인아트 직원 그림이 아니라 글자(번들이 있으면 장면의 그 사람 얼굴 — test_cozy_portraits_are_the_scene_person), 기억을 모르는 점선 ? 링은 Post 에서 뺀다
    js = (STATIC / "theme-post.js").read_text(encoding="utf-8")
    assert "if (size === 'sm') return letterAvatar(opts.name);" in js and "po-av-letter" in js
    assert "Intl.Segmenter" in js and "letterOf: letterOf" in js and "po-ava" not in home  # 국기·가족 이모지·제로폭 시작 제목도 한 글자. 홈 「세션 목록」 도 같은 avatar() 를 쓴다(따로 만든 글자 칸 .po-ava 는 없앴다)
    assert "stChip('turn', 'err', '고쳐야 함', 'PR #' + s.flowPr.number + ' 의 자동 검사가 실패했어요')" in home
    css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    logic = (STATIC / "flow-logic.js").read_text(encoding="utf-8")
    assert ".po-rest > .wn-slot:empty { display: none; }" in css and ".po-stc-err { width: 150px;" in css.replace(".po-mine .po-stc-err", ".po-stc-err")  # 빈 새 소식 칸 간격·오류 칩 줄바꿈
    # 기억은 16px 링 + 숫자(R16~R18, R-RING-1). 토큰 수만 알면 「기억 3만」 글자, 모르면 아무것도 그리지 않는다(점선 ? 링 없음)
    assert ".po-ctx-ring { display: block; flex: none; width: 16px; height: 16px; }" in css and ".po-ctx.hot .po-ctx-ar { stroke: var(--c-danger-line); }" in css and ".po-si .ring" not in css
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    mem = app[app.index("function memRing"):app.index("var sideMode")]
    assert "window.BHPostScene.ctx(m)" in mem and "function memoryOf" in logic
    assert "function ctx(m)" in js and "'po-ctx-ring'" in js and "'기억 ' + m.pct + '%'" in js and "Math.round(m.tokens / 10000) + '만'" in js


def test_post_verify_B2_memo_count_teams_and_session_fixes():
    # 2026-11-18 Post 검증 B 2회차. post-*.js 는 가짜 DOM 시험이 안 불러와서 원문 확인이고, 본체는 Aside 실화면이다(docs/status/2026-11-18-post-verify-B.md).
    home = (STATIC / "post-home.js").read_text(encoding="utf-8")
    # 메모 머리는 덱 카드와 같은 종류 이름이다. 몇 번째인지(1/N)는 장면 버튼 한 곳에만 있다(요약 정리 — 전에는 「답을 기다리는 일 1/4」 와 버튼 「1/6」 이 나란히 달랐다)
    assert "function memoKind(it)" in home and "n: mine.length" in home and "memoCount" not in home and "var head = [memoKind(it), team, w];" in home
    assert "'다음 ' + (i + 1) + '/' + items.length" not in home and "text: '다음 일 보기', onClick: function () { step(1, true); }" in home
    # 메모의 "다음" 은 포커스를 덱 카드로 옮기지 않는다(화면이 덱까지 튀어 메모가 밀려 나간다). J·K 는 그대로 덱 카드로
    assert "function pickTop(id, stay)" in home and "if (stay) return;" in home
    # 팀 칸: 플로우가 없거나 팀이 없는 세션은 "팀 없음" 으로 세어 합이 장면 인원(= 머리 "N개")과 같다
    assert "'팀 없음'" in home and "!teamOf(s.flow)" in home and "sceneSub.textContent = kit.sceneList().length + '개';" in home
    # 닫힌·합쳐진 PR 칩은 남은 검사 결과 색이 아니라 상태로
    assert "prSt === 'CLOSED' ? 'none'" in home and "prSt === 'MERGED' ? 'pass'" in home
    # 차분 목록은 앞 12개 + 펼치기
    assert "CALM_MAX = 12" in home and "'나머지 ' + (all.length - shown.length) + '개 펼치기'" in home
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "m >= 1440 ? Math.floor(m / 1440) + '일째'" in app  # Post 홈 덱·메모의 오래 기다린 요청은 "N일째"
    css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    assert ':root[data-theme="post"] .po-eb .po-st-idle { display: none; }' in css and ".po-maplist .po-ml-more { grid-column: 1 / -1; }" in css
    # 틀: 상태줄 한도는 비율로 주의·막힘(서버가 status 를 allowed 로 고정), 급할 때만 풀리는 시각을 칩에
    assert "c.source === 'statusline' && c.pct != null ? (c.pct >= 100 ? 'err' : c.pct >= 80 ? 'warn' : '')" in app and "class: 'ptop-when'" in app
    notice = (STATIC / "notice-logic.js").read_text(encoding="utf-8")
    assert "when: when ? when.replace(/^오늘 /, '') : '', source: w.source || ''," in notice
    # 사이드 목록: 접기 단추 포커스 되돌림, 지금 세션 줄을 목록 창 안으로, 걸러보기 탭 방향키·roving tabindex, 글자 아바타에 이름을 넘김
    assert "function postSideAfter(cur)" in app and "sideMode = col; sideShownFor = '';" in app and "foldRefocus" in app and "function onPostFilterKey(e)" in app and "sideEl.addEventListener('keydown', onPostFilterKey);" in app
    assert "legacy: 'po-ftabs', value: postFilter" in app and "PS.avatar(s.id, state, { name: sessionTitle(s) })" in app and "class: 'po-avring'" in app  # L3: 왼쪽 목록 아바타는 34×40, 고리는 아바타를 감싼다
    # 요청 화면: 도장 튕김이 다시 그리기로 끊기지 않게(STAMP_ANIM_MS 안에는 still 이 아니고, 지난 시간만큼 앞당겨 이어서), 여기서 답하지 않은 요청은 체크 없이
    assert "still: st.shown && Date.now() - st.at.getTime() >= STAMP_ANIM_MS" in app
    sess = (STATIC / "post-session.js").read_text(encoding="utf-8")
    assert "sp.style.animationDelay = -gone + 'ms'" in sess
    assert "function notMine()" in app and "'여기서 답하지 않은 질문'" in app and "if (away) line = resultOf().title;" in app
    assert ':root[data-theme="post"] .qopt { border-radius: var(--r-lg); }' in css
    # 새 작업: 막힌 까닭이 있는 칸으로 화면을 옮기고(좁은 폭에서 오류가 화면 밖), 고급 설정이 닫혀 있으면 연다
    assert "function showBlock(sel)" in app and "if (isPostTheme()) advOpen = true; draw(); showBlock('#model-custom');" in app and "showBlock('[data-folder-toggle]')" in app
    assert "background-color: var(--field); color: var(--text); border-radius: var(--r-md); }" in css and ".folder-pick .folder-opt .pn small.mono { display: -webkit-box;" in css and "title: isPostTheme() ? f.path : null" in app
    assert "attrs['aria-label'] = '계정 사용 한도: ' + lv.chips.map" in app and "(상태줄의 쓴 비율로 판단)" in app  # 칩 풀이·묶음 이름도 같은 판정
    assert "var a = calmList.querySelectorAll('a')[CALM_MAX]; if (a) a.focus();" in home  # 더 보기를 누르면 새로 보인 첫 줄로 포커스


def test_post_new_task_extra_cases_X1():
    # 2026-11-18 Post 새 작업 못 본 케이스 점검 1회차. post-*.js 는 가짜 DOM 시험이 안 불러와서 원문 확인이고, 본체는 Aside 실화면이다(docs/status/2026-11-18-post-extra-newwork.md).
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    # 작업 폴더가 고른 뒤 지워져 시작이 400 으로 거절되면 "Claude Code 가 못 살펴봤어" 가 아니라 폴더 고르기로 돌려보낸다(Post 만)
    assert "if (e.status === 400 && isPostTheme()) { folderCheck(e, run); return; }" in app and "function folderCheck(e, run)" in app
    assert "customMsg = '고른 작업 폴더를 쓸 수 없어요: ' + why + ' 다른 폴더를 골라 주세요.'" in app and "showBlock('#custom')" in app
    # 서버에 닿지 못한 시작은 분석 실패와 다른 말을 한다
    assert "errNet = e.status === 0" in app and "post && errNet ? '콘솔 서버에 연결하지 못했어요'" in app
    # 키보드: 단계가 바뀌면 초점이 문서 맨 위로 튀지 않게 제목으로, 시작 오류·글 비어 있음·폴더 창 취소 뒤에는 누른 칸으로
    assert "id: post ? 'new-title' : null, tabindex: post ? '-1' : null" in app and "document.getElementById('new-title')" in app and "drawnStep !== screen" in app  # 2회차: 프로젝트 준비 안내도 한 단계
    assert "if (startErr && isPostTheme() && document.activeElement === document.body) { var sb = document.getElementById('start-go'); if (sb) sb.focus(); }" in app
    assert "folderCheck(e, run)" in app and "run !== beginRun || step !== 'analyzing'" in app  # 늦게 온 폴더 확인이 다시 시작한 요청을 덮지 않게 and "id: 'start-go'" in app
    assert "textErr = true; said.terr = ''; draw(); showBlock('#brief'); return;" in app  # 3회차: 같은 오류도 다시 읽어 준다
    assert "backFocus('folder-browse')" in app and "backFocus('custom')" in app and "function backFocus(id)" in app
    # 첨부가 서버에서 거절되면 그 화면의 칩에는 빼기(×)가 없어 돌아가는 길을 알려 준다
    assert "files.length && attachRejected(e, files)" in app and '"다른 걸로 하기" 로 돌아가서 빼 주세요.' in app  # 2회차: 첨부 탓인 400·413 에만
    # 아주 긴 폴더 이름: 제목·눈썹은 어디서든 줄을 바꾸고, 위쪽 줄은 알림·테마 단추 대신 이름만 줄어든다
    assert ':root[data-theme="post"] .ptitle .eb, :root[data-theme="post"] .ptitle h1 { overflow-wrap: anywhere; }' in css
    assert ':root[data-theme="post"] #app > .top > :not(.ptop-proj):not(.sp):not(.ptop-lim) { flex-shrink: 0; }' in css and ".ptop-proj b { flex: 0 1 auto; min-width: 0;" in css
    assert ':root[data-theme="post"] #new-title:focus, :root[data-theme="post"] main h1[tabindex="-1"]:focus, ' in css  # 코드가 주는 제목 초점은 고리 없음(Tab 으로 닿지 않음)


def test_post_new_task_extra_cases_X3():
    # 2026-11-18 Post 새 작업 못 본 케이스 2회차(1회차 수정분 독립 재확인). 본체는 Aside 실화면(docs/status/2026-11-18-post-extra-newwork.md 「2회차」).
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    # 느린 분석 시작(윈도우 git) 중 요청 고치기·다시 시작을 누르면 늦게 온 시작·폴링 답은 버린다(쓰던 화면이 확인 화면으로 튀지 않게)
    assert "function late(run) { return isPostTheme() && (!alive || run !== beginRun || step !== 'analyzing'); }" in app
    assert "if (isPostTheme() && (!alive || aid !== resume)) { if (alive) loadRecent(); return; }" in app  # 주소 ?id= 로 이어 보는 첫 답도
    assert "if (handedOver || late(run)) return;\n        aid = d && (d.id || d.analysisId);" in app and "if (handedOver || !alive || late(run)) return; if (e.status === 400 && isPostTheme())" in app
    assert "function gone() { return !alive || (isPostTheme() && (id !== aid || step !== 'analyzing')); }" in app
    # 폴더 탓 400 안내·지난 시작 오류는 새 분석을 시작하면 지운다
    assert "if (isPostTheme()) { customMsg = ''; startErr = ''; startFolderWhy = ''; }" in app  # 3회차: 폴더 탓 시작 실패 까닭도
    # 분석 뒤 폴더가 지워진 채 시작하면 "claude 를 찾을 수 없어" 대신 폴더를 확인해 말하고, 첨부 안내는 첨부 탓일 때만
    assert "function attachRejected(e, files)" in app and "e.status === 400 || e.status === 502) return api('POST', '/api/folders/validate'" in app
    assert "startFolderWhy = String(v.error || ''); startErr = '시작하지 못했어요: 고른 작업 폴더를 쓸 수 없어요: ' + startFolderWhy + ' \"다른 걸로 하기\" 로 돌아가서 다른 폴더를 골라 주세요.';" in app  # 3회차: 까닭을 남겨 돌아갈 때 폴더 고르기로
    # 키보드: 폴더를 고르면 목록을 열었던 단추로, id 없는 칸(바꾸기·체크·답 단추)도 다시 그린 뒤 같은 자리로, 프로젝트 준비 안내는 그 제목으로
    assert "draw(); backFocus('folder-toggle'); checkIntro(p); }" in app and "id: isPostTheme() ? 'folder-toggle' : null" in app
    assert "var mark = isPostTheme() && !keepFocus ? focusMark() : null;" in app and "function focusMark()" in app and "return el.className === m.cls;" in app
    assert "if (isPostTheme()) { placeFocus(stepMoved, keepFocus, selStart, mark); sayNew({}); }" in app and "screen = showIntro ? 'intro' : step" in app  # 안내 화면도 있던 칸을 먼저 되돌린다
    assert "h('h1', { id: isPostTheme() ? 'new-title' : null, tabindex: isPostTheme() ? '-1' : null, title: draft.cwd" in app


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_post_x2_docs_many_sessions_sauce_has_no_truncation_note(tmp_path):
    # 2026-11-18 Post 데이터 있는 화면 점검(X2). 산출물 탭은 최근 12개 세션만 읽는다 — Post 만 몇 개가 빠졌는지 알린다(Sauce 는 그대로).
    got = _smoke(tmp_path, "docs", [_session(f"s{i}", updatedAt=1700000100 + i) for i in range(14)])
    assert "더 오래된 세션" not in got["text"] and "data-docs-more" not in json.dumps(got, ensure_ascii=False)


def test_post_x2_data_screens_source_and_css():
    # post-*.js 와 Post 전용 분기는 가짜 DOM 시험이 안 불러와서 원문 확인이다. 본체는 Aside 실화면(docs/status/2026-11-18-post-extra-datascreens.md).
    ui = (STATIC / "flow-ui.js").read_text(encoding="utf-8")
    tb = (STATIC / "trouble.js").read_text(encoding="utf-8")
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    # 산출물: 같은 이름의 파일이 여러 세션에서 오면 둘째 줄에 세션 이름, 다시 그려도 키보드 포커스 유지, 좁은 화면에서 고르면 미리보기로, 미리보기 못 하는 문서의 안내가 버튼 위치와 맞게
    assert "multiSess ? entry.session.title || kit.baseName(entry.session.cwd) : ''" in ui and "multiSess = isPost() && all.reduce(" in ui
    assert "t.focus({ preventScroll: true })" in ui and "if (a.classList.contains('drow')) return { dkey: a.getAttribute('data-dkey') };" in ui and "'data-dkey': post ? entry.key : null" in ui  # 같은 경로 파일이 다른 세션에 있어도 키(폴더|경로)로 되돌림(2회차에 줄 밖 칸까지 넓힘)
    assert "function pick(entry, byUser)" in ui and "pv.scrollIntoView({ block: 'start' })" in ui and "pick(entry, true)" in ui
    assert "(ctx.btnAt || '아래') + ' 버튼으로 열어 보세요.'" in ui and ui.count("btnAt: isPost() ? '위' : ''") == 2
    assert "data-docs-more" in ui and "isPost() ? sessionList().filter(" in ui
    # 산출물 탭(Post)은 홈 「최근 산출물」 이 읽는 이번 주 세션도 모은다 — 세션이 12개를 넘으면 홈은 파일이 있는데 탭은 「없어요」 였다(데이터를 채운 점검 S1)
    assert "if (isPost()) L.weekPool(all, Date.now() / 1000, WEEK_POOL).forEach(function (s) { if (top.indexOf(s) < 0) top.push(s); });" in ui
    # 세션 화면 번호 칸(S2): 콘솔 플로우 세션의 폴더도 요구사항 판을 묻는다
    assert "if (!cwd || !m || reqs.busy[cwd]) return;" in app and "if (!cwd || !m || s.flowId || reqs.busy[cwd]) return;" not in app
    assert "'최근에 움직인 세션 ' + pool().length + '개의 문서만 모았어요. 더 오래된 세션 ' + rest + '개의 문서는 여기에 안 나와요.'" in ui
    assert ":root[data-theme=\"post\"] .ext { display: inline-grid; place-items: center; flex: none; width: 44px;" in css and ".ext-docx { background: #2B579A;" in css
    assert ".docs-page .dprev { scroll-margin-top: 88px; }" in css and ".docs-page .drow .dn small { font-size: var(--t-caption-size); color: var(--muted); overflow: hidden; display: -webkit-box; -webkit-line-clamp: 2;" in css
    # 팀 기록: 거르기·찾기·종류 고르기로 화면을 다시 그려도(목록·한 건·새 기록 셋 다) Post 에서는 누르던 칸에 포커스가 남는다
    assert "function focusKey(page)" in tb and "function focusBack(page, key)" in tb and tb.count("focusBack(page, key);") == 3 and tb.count("var key = focusKey(page)") == 3 and "sameButtons(page, a.className, a.textContent).indexOf(a)" in tb
    assert "!isPostNow()" in tb[tb.index("function focusKey(page)"):tb.index("function focusBack(page, key)")] and "getTheme() === 'post'" in tb[tb.index("function isPostNow()"):tb.index("function focusKey(page)")]
    # MCP url 모드: 열 수 없는 주소(javascript: 등)는 Post 에서 [다 했어요] 도 막고, 긴 주소는 줄을 바꾼다
    assert "var cantOpen = isUrl && !href && isPostTheme();" in app and "sendBtn.disabled = st.busy || n > 0 || cantOpen;" in app
    assert ":root[data-theme=\"post\"] [data-elicit-url] { overflow-wrap: anywhere; word-break: break-all; }" in css
    # Tab 건너뛰기 링크: Post 만(Sauce 에서는 hidden), 레일보다도 앞, 목록 맨 앞에 하나 더, 포커스가 올 때만 보임
    assert "var on = isPostTheme(), r = document.getElementById('root');" in app and "document.addEventListener('bh-theme', syncSkip);" in app and "skipEl.parentNode.removeChild(skipEl)" in app  # Sauce 에는 붙이지 않는다
    assert "root.appendChild(appEl); syncSkip();" in app and "text: '세션 목록 건너뛰기' }), tabs, list," in app and "text: '본문으로 건너뛰기'" in app
    assert ":root[data-theme=\"post\"] .po-skip:not(:focus) { position: absolute; width: 1px; height: 1px;" in css and ":root[data-theme=\"post\"] #main:focus:not(:focus-visible) { outline: none; }" in css


def test_post_x2_docs_old_versions_stay_open_when_picked():
    # 이전 판을 고르면 목록이 다시 그려져 접힌 칸 안에 고른 줄이 숨던 것: Post 는 고른 이전 판이 든 칸을 열어 두고, 연 상태를 기억한다
    ui = (STATIC / "flow-ui.js").read_text(encoding="utf-8")
    assert "det.open = d.key in st.oldOpen ? st.oldOpen[d.key] : oldKeys.indexOf(st.sel) >= 0;" in ui and "st.oldOpen[d.key] = det.open;" in ui and "oldOpen: {}" in ui  # 2회차: 사람이 닫은 칸은 다시 그려도 닫힌 채


_POST_PROJECT_NODE = r"""
const path = require('path');
const P = require(path.join(process.argv[1], 'post-logic.js'));
const folders = {
  '/w/a': { state: 'yes', key: 'K1', name: 'a', top: '/w/a', folder: 'a' },
  '/w/a/sub': { state: 'yes', key: 'K1', name: 'a', top: '/w/a', folder: 'a' },
  '/w/a-wt': { state: 'yes', key: 'K1', name: 'a', top: '/w/a-wt', folder: 'a-wt' },
  '/w/b': { state: 'yes', key: 'K2', name: 'b', top: '/w/b', folder: 'b' },
  '/w/plain': { state: 'no', reason: 'x' },
  '/w/gone': { state: 'unknown', reason: 'y' }
};
const list = ['/w/a', '/w/a/sub', '/w/a-wt', '/w/b', '/w/plain', '/w/gone', '/w/new', ''].map((cwd, i) => ({ id: 's' + i, cwd }));
const v = P.projectView(list, folders, { key: 'K1', top: '/w/a' });
const all = P.projectView(list, folders, null), before = P.projectView(list, null, { key: 'K1', top: '/w/a' });
process.stdout.write(JSON.stringify({ ids: v.list.map(s => s.id), tag: v.tag, all: all.list.length, allTags: Object.keys(all.tag).length, before: before.list.length, copy: v.list !== list && all.list !== list }));
"""


@pytest.mark.skipif(NODE is None, reason="node 가 없다")
def test_post_project_view_filters_by_repo_and_tags_other_folders():
    """#1070: 같은 저장소(worktree 포함)만 보이고 다른 폴더엔 폴더 이름, 다른 저장소는 뺀다. 2026-12-01 사용자 결정: git 아님·판정 못 함·폴더 없는
    세션도 뺀다(고른 저장소 것만). 아직 판정을 못 받은 폴더만 그대로 보인다. 프로젝트가 없거나 판정 전이면 거르지 않는다."""
    r = subprocess.run([NODE, "-e", _POST_PROJECT_NODE, str(STATIC)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["ids"] == ["s0", "s1", "s2", "s6"]  # 다른 저장소(s3)·git 아님(s4)·판정 못 함(s5)·폴더 없음(s7)은 빠지고, 판정 전(s6)만 남는다
    assert out["tag"] == {"s2": {"kind": "folder", "text": "a-wt"}}
    assert out["all"] == 8 and out["allTags"] == 0 and out["before"] == 8 and out["copy"] is True


def test_post_project_scope_only_in_post_and_feeds_every_count():
    """#1070: 거르기는 Post 에서만(Sauce 는 모든 세션 그대로), 그리고 사이드 목록·알림(sideData)·홈(flow-ui kit)·파이프라인이 같은 거른 목록을 쓴다."""
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "return isPostTheme() && window.BHPostLogic ? window.BHPostLogic.projectView(all, repos.folders, postProject()) : { list: all, tag: {} };" in app
    assert "var all = scopedSessions();" in app and "window.BHLogic.turnItems(all, openIds)" in app  # 띠·알림·레일·덱 숫자
    assert "var arr = scopedSessions();" in app  # 사이드 목록·장면(sceneList)·레일
    assert "sessions: { values: scopedSessions }, requests: requests," in app and "sessions: scopedSessions, turnTone: turnTone, loaded:" in app  # 홈·산출물, 파이프라인
    assert "if (loadedOnce) notifyInProject(prev, m);" in app and "if (inProject(m)) notifyChange(prev, m);" in app  # 판정 전 폴더 알림은 판정 뒤에(J11)
    assert "if (isPostTheme() && startCwd) setProject({ path: startCwd });" in app and "comboBox({ id: 'project'" in app  # 고르기 칸은 ui.js 의 ComboBox(직접 그린 칸, native select 는 값의 원천)
    assert "kit.projectTag ? kit.projectTag(s) : null" in (STATIC / "post-home.js").read_text(encoding="utf-8")
    assert ':root[data-theme="post"] .po-ptag {' in (STATIC / "theme-post.css").read_text(encoding="utf-8")


def test_post_project_pipeline_follows_picked_project_and_rechecks_unsure_folders():
    """#1070 리뷰: 파이프라인은 마지막 폴더 대신 고른 프로젝트 폴더를, 저장소 판정 뒤에 읽는다. 판정 못 한 폴더가 있으면 다시 묻는다."""
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    pipe = (STATIC / "post-pipeline.js").read_text(encoding="utf-8")
    assert "var last = (kit.home && kit.home()) || st.last;" in pipe and "if (last && !seen[last]) out.push(last);" in pipe
    assert "loaded: function () { return loadedOnce && repos.tried; }" in app and "home: function () { var pj = postProject(); return pj ? pj.path : ''; } });" in app
    assert "if (unsure) repos.again = setTimeout(function () { repos.sig = null; scheduleSide(); }, 60000);" in app


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_post_x2b_sauce_folded_rail_has_no_skip_link(tmp_path):
    # 2026-11-18 X2 2회차. 접힌 세션 목록(좁은 화면은 늘 접힘)에도 Post 는 「세션 목록 건너뛰기」를 두지만, 같이 쓰는 renderRail 의 Sauce 는 그대로.
    got = _smoke(tmp_path, "s/s1", [_session("s1"), _session("s2")], ls={"bh-side": "1"})
    assert got["sideDump"].startswith("<aside.side><nav.rail><button.ui-btn.ui-icon-btn.fold-btn>") and "po-skip" not in got["sideDump"] and "건너뛰기" not in got["side"]


def test_post_x2b_regression_source_and_css():
    # 2026-11-18 X2 2회차(독립 시선 회귀). Post 전용 분기라 원문 확인이다. 본체는 Aside 실화면(docs/status/2026-11-18-post-extra-datascreens.md 「2회차」).
    ui = (STATIC / "flow-ui.js").read_text(encoding="utf-8")
    tb = (STATIC / "trouble.js").read_text(encoding="utf-8")
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    # 산출물: 문서 줄만이 아니라 시트 탭·이전 버전 칸·단추(폴더에서 보기)·입력칸도 다시 그린 뒤(세션이 움직여 다시 모을 때 포함) 포커스 유지, 누르던 곳이 없어지면 고른 문서 줄로
    draw = ui[ui.index("function sameAs(tag, cls, text)"):ui.index("function drawNow()")]
    assert "if (!isPost() || !a || a === page || !page.contains(a)) return null;" in draw and "if (a.id) return { id: a.id };" in draw
    assert "sameAs(a.tagName, a.className, a.textContent).indexOf(a)" in draw and "t = page.querySelector('.drow[aria-current=\"true\"]') || page.querySelector('.drow');" in draw
    # 팀 기록 새 기록: [그 줄 지우기] 뒤 포커스는 줄을 지운 칸으로(Post)
    assert "focusField(masked[0].field);" in tb and "focusField(first.field);" in tb and "var label = k === 'title' ? '제목' : fieldLabel(k)" in tb
    assert "getTheme() === 'post'" in tb[tb.index("function focusField(k)"):tb.index("function drawSimilar()")]
    # 건너뛰기: 접힌 목록에도 Post 만 링크, 포커스가 오면 위 링크와 같은 자리. 건너뛴 본문 머리가 좁은 화면의 위 메뉴줄에 가리지 않게
    assert "isPostTheme() ? h('a', { class: 'po-skip po-skip-rail', href: '#main', 'data-skip': '1', text: '세션 목록 건너뛰기' }) : null," in app
    assert ':root[data-theme="post"] .po-skip-top:focus, :root[data-theme="post"] .po-skip-rail:focus { position: fixed; top: var(--s-2); left: var(--s-2); z-index: 200; }' in css
    assert ':root[data-theme="post"] #main { scroll-margin-top: 88px; }' in css


def test_post_side_list_scrolls_to_new_session_after_its_data_arrives():
    """새 작업을 시작해 바로 넘어간 세션은 내용을 받기 전이라 목록 자리가 아직 아니다 — 그때 굴리면 줄이 옮겨 가 창 밖에 남았다(Aside 실화면)."""
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    body = app.split("function postSideAfter(cur) {", 1)[1].split("\n  }\n", 1)[0]
    assert "var ss = route.name === 'session' ? sessions.get(route.id) : null;" in body and "if (ss && !ss.cwd) return;" in body
    assert body.index("if (ss && !ss.cwd) return;") < body.index("sideShownFor = cur;")


def test_post_sweep_design_fixes_css():
    # 2026-11-18 하네스 기능 전수 실화면 점검(5회차). Post 전용 CSS 라 원문 확인이다. 본체는 Aside 실화면(docs/status/2026-11-18-post-verify-sweep.md).
    css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    # 세션 오른쪽 기술·기록 탭: app.css 의 .mt-* 가 !important 라 Post 의 12px 도 !important 여야 위 빈 칸이 사라진다. 기록 탭 제목은 한 번만
    assert ".mt-16 { margin-top: 16px !important; }" in sauce_css("app.css")
    assert ':root[data-theme="post"] .po-ipanel .mt-64 { margin-top: var(--s-3) !important; }' in css
    assert ':root[data-theme="post"] .po-ipanel [data-r="log"] > section > h2.label { display: none; }' in css
    assert "var sec = h('section', { class: 'mt-64' }, h('h2', { class: 'label', text: '이 세션에서 일어난 일' }));" in app
    # 처리 알림 한 줄(전달했어·건너뛰었어·되돌렸어·거절 사유)은 실패 색과 거의 같은 강조 빨강이 아니라 본문 글자색
    assert ':root[data-theme="post"] .light .note-accent { color: var(--lightink); }' in css
    assert ':root[data-theme="post"] .light .note-accent,' not in css
    # `/`·`@` 목록: 이름 칸이 눌려 끊기지 않고, 목록은 입력 줄 전체 너비
    assert ':root[data-theme="post"] .assist-item .nm { font-family: var(--code); flex: 0 0 auto; max-width: 60%; }' in css
    assert ':root[data-theme="post"] .comp { position: relative; }' in css and ':root[data-theme="post"] .comp .assist-wrap { position: static; }' in css
    # 설정 계정 한도 확인의 「바꾸기」는 주 단추, 홈 검토 요청 칸의 PR 링크는 밑줄
    assert "legacy: 'pill', attrs: { 'data-limits-confirm-yes': '1' }" in app
    yes = re.search(r"([^{}]*\.pill\[data-limits-confirm-yes\],[^{}]*\{)\s*border-color: var\(--pri\); background: var\(--pri\); color: var\(--on-pri\);", css)
    assert yes and ".pill.dark" in yes.group(1)  # 주 단추(.pill.dark)와 같은 규칙에 묶여 있다(역할 색: 주 = 남색)
    assert ':root[data-theme="post"] .po-prslot a.lm, :root[data-theme="post"] .approvals a.lm { color: var(--lightink); text-decoration: underline; text-underline-offset: 3px; }' in css
    # 홈 새 소식은 아래 칸 한 줄을 다 쓰고 300px 단으로 흐른다(좁은 칸 하나에 700px 넘게 서지 않게)
    assert ':root[data-theme="post"] .po-foot > .wn-slot { grid-column: 1 / -1; }' in css
    assert ':root[data-theme="post"] .po-foot .wn-list, :root[data-theme="post"] .po-rest > .wn-slot .wn-list { display: block; column-width: 300px; column-gap: calc(var(--s-6) + var(--s-1)); }' in css


_POST_TURN_NODE = r"""
const path = require('path');
const L = require(path.join(process.argv[1], 'flow-logic.js'));
const P = require(path.join(process.argv[1], 'post-logic.js'));
const dev = [{ id: 'start', name: '개발 건 고르고 작업 시작하기(작업 기록과 작업 공간을 자동으로 만들어요)', short: '시작', kind: 'skill', skill: 'start' },
  { id: 'implement', name: '구현(SAP 080 에서 개발·활성화)', short: '구현', kind: 'work' },
  { id: 'deliver', name: '푸시하고 PR 만들기', short: '올리기', kind: 'skill', skill: 'deliver' },
  { id: 'merge', name: '머지 기다리기', short: '머지', kind: 'wait' }];
const spec = [{ id: 'spec', name: 'Spec 쓰기', short: '쓰기', kind: 'skill', skill: 'spec' }].concat(dev.slice(2));
const s = (steps, i, turn, extra) => Object.assign({ id: 'x', flowId: 'f', flowSteps: steps, stepIndex: i, turnSkill: turn }, extra || {});
const both = x => [P.turnLine(x, L), P.turnVerb(x, L)];
process.stdout.write(JSON.stringify({
  specFirst: both(s(spec, 0, 'start')), implement: both(s(dev, 1, 'deliver')), deliver: both(s(dev, 2, 'deliver')),
  deliverNoChange: both(s(dev, 2, 'start')), wait: both(s(dev, 3, 'start')), finished: both(s(dev, 3, 'start', { flowFinished: true })),
  noFlow: both({ id: 'y', turnSkill: 'deliver' })
}));
"""


def test_post_turn_text_follows_flow_step():
    # 2026-11-18 6회차: 플로우 세션의 머리 제목·사이드 줄·홈 덱이 git 으로 짐작한 차례(turnSkill)를 따라
    # spec 첫 단계(main)에 "이제 작업 시작 차례야", 구현 중(변경 있음)에 "AI가 올릴 준비를 마치고…"·"답을 기다려요 · 제출하기", 덱에 "제출하기 끝났어요" 이 나왔다.
    r = subprocess.run([NODE, "-e", _POST_TURN_NODE, str(STATIC)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    got = json.loads(r.stdout)
    assert got["specFirst"] == ["이제 Spec 쓰기 차례예요.", "쓰기"]
    assert got["implement"] == ["이제 구현 차례예요.", "구현"]
    assert got["deliver"] == [None, None]  # 올릴 변경이 있는 올리기 단계는 원래 글(G-09 "AI가 올릴 준비를 마치고…")
    assert got["deliverNoChange"] == ["이제 푸시하고 PR 만들기 차례예요.", None]
    assert got["wait"] == ["지금은 머지 기다리기 단계예요.", "머지"]
    assert got["finished"] == [None, None] and got["noFlow"] == [None, None]
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    home = (STATIC / "post-home.js").read_text(encoding="utf-8")
    # Sauce 는 그대로: Post 일 때만 부른다
    assert "var flowLine = isPostTheme() && window.BHPostLogic ? window.BHPostLogic.turnLine(s, window.BHLogic) : null;" in app
    assert app.index("var flowLine = isPostTheme()") < app.index("if (s.turnSkill === 'deliver' && s.flowId) return 'AI가 올릴 준비를 마치고 답을 기다려요';")
    # 확인 대기·승인 기다림(phase)·일하는 중이에요은 플로우 글보다 먼저 걸러진다
    head = app.split("function headlineFor(s) {", 1)[1].split("\n    }\n", 1)[0]
    assert head.index("if (pend) return") < head.index("if (s.phase) return window.BHLogic.phaseLine(s, isPostTheme());") < head.index("var flowLine = isPostTheme()")
    assert head.index("if (s.status === 'running')") < head.index("var flowLine = isPostTheme()")
    assert "var flowVerb = !p && isPostTheme() && window.BHPostLogic ? window.BHPostLogic.turnVerb(s, L) : null;" in app
    assert ": flowVerb || (s.turnSkill === 'deliver' ? skillLabel(s.turnSkill) : '확인하기');" in app
    assert "끝났어요 — 다음을 정해 줘" not in home
    assert "(PL && PL.turnLine(s, L)) || (s.turnSkill !== 'deliver' ? '확인할 일이 있어요' : s.flowId ? L.ASK_TEXT.deliver.q : '이제 ' + kit.skillLabel(s.turnSkill) + ' 차례예요.')" in home


def test_post_mcp_error_readable_on_yellow_banner_in_dark():
    # 6회차 실화면: 어두운 모드에서 노란 MCP 띠 안 실패 문구가 바탕과 같은 색이었다. studio 디자인 3 R8 · R10 부터 띠는 진한 노랑 채움이 아니라
    # 옅은 노랑 바탕 + 보통 글자이고, 띠 안 실패 문구는 다른 경고 글자와 같은 --c-warning-fg 하나다(띠 전용 글자색 없음). Post 전용 CSS 라 원문 확인
    css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    assert ':root[data-theme="post"] .banner { border-radius: var(--r-md); background: var(--warn-bg); color: var(--text); }' in css
    assert not re.search(r'\.banner,[^{}]*\{ background: var\(--warn-fill\)', css) and ".banner .mcp-err" not in css
    assert ':root[data-theme="post"] .mcp-err { color: var(--attn); }' in css and "--attn: var(--warn);" in css and "--warn: var(--c-warning-fg);" in css
    assert ':root[data-theme="post"] .folder-notice { border: var(--line-w) solid var(--warn-line); background: var(--warn-bg); color: var(--text); }' in css
    tokens = (STATIC / "tokens.css").read_text(encoding="utf-8")
    for block in tokens.split('[data-mode="dark"]', 1):
        val = lambda k: re.search(re.escape(k) + r": (#[0-9A-Fa-f]{6});", block).group(1)
        soft = val("--c-warning-soft")
        assert _ratio(val("--c-warning-fg"), soft) >= 4.5 and _ratio(val("--c-text"), soft) >= 4.5, soft  # 띠 안 글자 4.5:1(밝게 · 어둡게)
        assert _ratio(val("--c-warning-line"), soft) >= 3, soft  # 띠 선 3:1


_POST_PR_SUBJECT_NODE = r"""
const path = require('path');
const L = require(path.join(process.argv[1], 'flow-logic.js'));
const s = n => ({ phase: 'finished', flowPr: { number: n, state: 'MERGED' }, nextFlow: { options: [{ flow: 'spec', label: '개발 Spec 만들기' }] } });
process.stdout.write(JSON.stringify({
  sauce502: L.phaseLine(s(502)), post502: L.phaseLine(s(502), true), post501: L.phaseLine(s(501), true),
  bandSauce: L.finishedBand(s(502)), bandPost: L.finishedBand(s(502), true), bandPost10: L.finishedBand(s(10), true)
}));
"""


def test_post_shared_flow_text_fixes():
    # 6회차: 공유 코드라 미뤘던 Post 화면의 틀린 글 넷을 Post 분기로 고쳤다(Sauce 는 그대로). 본체는 Aside 실화면(docs/status/2026-11-18-post-verify-sweep2.md)
    r = subprocess.run([NODE, "-e", _POST_PR_SUBJECT_NODE, str(STATIC)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    got = json.loads(r.stdout)
    # 1. PR 번호 뒤 조사: Post 만 읽는 소리대로(#502가, #501이, #10이). Sauce 는 전과 같은 '이'
    assert got["sauce502"].startswith("PR #502이 머지됐어요.") and got["bandSauce"].startswith("PR #502이 머지됐어요")
    assert got["post502"].startswith("PR #502가 머지됐어요.") and got["post501"].startswith("PR #501이 머지됐어요.")
    assert got["bandPost"].startswith("PR #502가 머지됐어요") and got["bandPost10"].startswith("PR #10이 머지됐어요")
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    flow = (STATIC / "flow-ui.js").read_text(encoding="utf-8")
    assert app.count("window.BHLogic.finishedBand(cs, isPostTheme())") == 2 and "window.BHLogic.phaseLine(s, isPostTheme())" in app
    # 2. MCP 다시 연결 실패: 서버 글(「MCP 를 다시 연결하지 못했어: …」) 앞에 같은 말을 또 붙이지 않는다(Post 만)
    assert "mcpErr = (isPostTheme() && /다시 연결하지 못했어/.test(e.message) ? '' : '다시 연결하지 못했어요: ') + e.message; }).then(function () { mcpBusy = ''; paintNotices(cur()); });  // Post:" in app  # 주석이 .then 을 삼키지 않게(리뷰가 잡음)
    # 3. 머지되지 않고 닫힌 PR 카드는 검사 실패가 아니라 닫힘을 말한다(Post 만)
    assert "var closed = postTheme() && String(pr.state || '').toUpperCase() === 'CLOSED';" in flow
    assert "closed ? h('span', { class: 'sub', text: '이 PR은 머지되지 않고 닫혔어요. GitHub 에서 다시 열거나 새로 올려야 넘어가요.' })" in flow
    assert ": failed ? h('span', { class: 'sub', text: '자동 검사가 잘못을 찾았어요. 고쳐서 다시 올려야 넘어가요.' })" in flow
    # 4. 이미 다음 세션으로 넘긴 세션의 끝난 플로우 카드는 넘기기 단추 대신 새 세션 보기(Post 만)
    assert "if (nx.options.length && s.handedOffTo && postTheme()) {" in flow
    assert "attrs: { 'data-next-handed': '1' }, text: '새 세션 보기'" in flow
    assert flow.index("if (nx.options.length && s.handedOffTo && postTheme()) {") < flow.index("'data-next-start': '1'")


def test_post_new_task_extra_cases_X3_round3():
    # 2026-11-18 Post 새 작업 3회차: "Post 에서 하네스 기능은 다 돼야 한다" 에 따라 2회차가 내려놓은 것을 고침. 본체는 Aside 실화면(docs/status/2026-11-18-post-extra-newwork.md 「3회차」).
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    attach = (STATIC / "attach.js").read_text(encoding="utf-8")
    # 오류 문구 칸은 다시 그릴 때마다 새로 생긴다: Post 는 보이는 칸에 role=alert 를 달지 않고 늘 같은 안내 칸 하나로 새 문구만 읽어 준다(「!」 표시는 data-alert 로)
    assert "function alertRole() { return isPostTheme() ? null : 'alert'; }" in app and "function sayNew(cur)" in app and "'data-new-say': '1'" in app
    assert app.count("role: alertRole(), 'data-alert': '1',") == 6 and '.note-attn[data-alert]::before' in css
    assert "if (sayEl && sayEl.parentNode) sayEl.parentNode.removeChild(sayEl);" in app  # 화면을 떠나면 안내 칸도 치운다
    # 이대로 시작이 폴더 탓으로 실패한 뒤 「다른 걸로 할래」 는 폴더 고르기로
    assert "var why = isPostTheme() ? startFolderWhy : ''; startFolderWhy = '';" in app and "draw(); if (why) showBlock('#custom');" in app
    # 멈춤 방지: 분석 id 없음·빈 폴링 본문·시작 처리 중 오류
    assert "if (!aid) { step = 'failed'; err = '분석을 시작하지 못했어요.'; draw(); return; }" in app and "var st = norm(d && d.status);" in app
    assert "}).then(null, function (e) { console.error('새 작업 시작을 마무리하지 못했습니다', e); }).then(function () {" in app
    # 서버가 줄인 첨부 이름(100자·인쇄 못 하는 글자)도 첨부 탓으로 알아본다
    assert "function serverName(n)" in app and "m.indexOf(serverName(f.name) + ':') === 0" in app
    # 테마를 바꿔도 폴더 안내·실패·시작 오류가 이어진다
    assert "var kept0 = takeCarry('new', route.id);" in app and "step: step, aid: aid, err: err, errNet: errNet" in app
    # 같은 파일 두 번은 칩 하나, 글 칸 밖(제목 등)에 끌어 놓아도 첨부(Post)
    assert "opts.dedupe && items.some(function (x) { return x.name === file.name && x.size === file.size" in attach and "dedupe: post," in app and "dedupe: isPostTheme()," in app
    assert "if (step === 'write') { drawWrite(panel, post); if (post) newComp.bindDrop(page); }" in app and "if (!post) newComp.bindDrop(panel);" in app
    assert ':root[data-theme="post"] .newp .note-attn { overflow-wrap: anywhere; }' in css  # 오류 문구 속 긴 이름이 390 에서 넘치지 않게
    # 리뷰 반영: 이어 보기 첫 답 빈 본문, 테마 전환 첨부 이어받기, 화면 밖 끌어놓기 막기, 오래된 브라우저 정규식, 안내 칸 비우기, 붙여 넣은 다른 그림
    assert "d = d || {};  // 빈 본문이어도" in app and "files: newComp ? newComp.keep() : null" in app and "newComp.restore(kept0.files, draft.text, '');" in app
    assert "document.addEventListener('dragover', guardOver); document.addEventListener('drop', guardDrop);" in app and "document.removeEventListener('drop', guardDrop);" in app
    assert "var NON_PRINT = (function () { try { return new RegExp(" in app and "/u'" not in app and "sayClear = setTimeout(function () { if (sayEl) sayEl.textContent = ''; }, 6000);" in app
    assert "x.lm === file.lastModified" in attach and "lm: file.lastModified" in attach and ".attach-note { color: var(--attn); font-weight: var(--t-body-weight); overflow-wrap: anywhere; }" in css


def test_post_x2c_remaining_defects_source():
    # 2026-11-18 X2 3회차. 앞 회차가 판정 대기로 넘긴 것 중 Post 에서 안 되던 것. 원문 확인이고 본체는 Aside 실화면(docs/status/2026-11-18-post-extra-datascreens.md 「3회차」).
    tb = (STATIC / "trouble.js").read_text(encoding="utf-8")
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    ui = (STATIC / "flow-ui.js").read_text(encoding="utf-8")
    # 1) 찾기·거르기를 잇달아 하면 마지막 요청만 그린다(순수 결함 수정이라 Sauce 도 같다)
    wf = tb[tb.index("function waitFor(fetch, draw, state)"):tb.index("// Post: 화면을 통째로")]
    assert "mine = state.seq = (state.seq || 0) + 1" in wf and wf.count("state.seq !== mine") == 2 and "state.seq === mine) draw(null, e)" in wf
    # 3) 올리기·이걸로 해결·GitHub 에 올리기 뒤 포커스(Post). 6) 새 기록 칸 이름은 Post 만 한글, Sauce 는 영어 키 그대로
    assert "after = 'text'" in tb and "'resolve:' + [].indexOf.call(page.querySelectorAll('button.tb-small'), ev.currentTarget)" in tb
    assert "if (then && isPostNow() && !page.contains(document.activeElement)) focusAfter(then, d);" in tb
    assert "carry.landed = itemHref(r.repo, r.number);" in tb and "var after = carry.landed && carry.landed === itemHref(repo, number) ? 'title' : '';" in tb
    assert "isPostNow() && !page.contains(document.activeElement) && slots.submit" in tb
    assert "var FIELD_NAME = { symptom: '증상', cause: '원인', solution: '해결 방법' };" in tb
    assert "function fieldLabel(k) { return isPostNow() && FIELD_NAME[k] ? FIELD_NAME[k] : k; }" in tb and "'aria-label': fieldLabel(k) }" in tb
    # 2) MCP 요청에 답한 뒤 포커스가 비었을 때만 다음 요청 카드 → 결과 칸 → 대화 입력칸(Post)
    fa = app[app.index("function focusAfterAnswer(rid, sent, action)"):app.index("var ebText = h('span'")]
    assert "if (a && a !== document.body) return;" in fa and "document.getElementById('follow')" in fa and ".result[role=\"status\"]" in fa
    assert "if (isPostTheme()) focusAfterAnswer(rid, sent, action);" in app and "resultFocusUntil = Date.now() + 1500;" in app
    # 4) url 모드 [다 했어요] 의 결과 문구는 Post 만 값을 받는다는 말을 빼고, Sauce 는 ELICIT_RES 그대로
    er = app[app.index("function elicitRes(action, info)"):app.index("var FORMAT_HINT")]
    assert "info.mode === 'url' && isPostTheme()" in er and "return ELICIT_RES[action];" in er and "'마쳤다고 알렸어요.'" in er
    assert "ELICIT_RES[action][0]" not in app and "ELICIT_RES[code]) { var er = elicitRes(code, req.elicitation)" in app
    # 8) 「이전 버전 N개」 접는 칸은 판이 늘어 글이 바뀌어도 어느 문서 것인지(data-sumkey)로 포커스를 되찾는다
    assert "k.sum ? [].filter.call(page.querySelectorAll('summary'), function (n) { return n.getAttribute('data-sumkey') === k.sum; })[0]" in ui


def test_post_settings_first_run_and_limits_fixes():
    # 7회차: 가짜 HOME·CLAUDE_CONFIG_DIR 로 띄운 시험 서버에서 한도 켜기·끄기와 첫 화면 끝까지 실화면 확인(docs/status/2026-11-18-post-verify-settings.md). Sauce 는 그대로
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    # 1. 첫 화면 [이 프로젝트로]: Post 는 고른 폴더를 보는 프로젝트로 두고 저장소 판정을 다시 받는다(전에는 고르기 전 마지막 폴더가 머리 줄에 남았다)
    pick = app.split("function confirmPick() {", 1)[1].split("\n    function draw() {", 1)[0]
    assert "if (isPostTheme()) { repos.gen++; repos.sig = null; setProject({ path: p }); }" in pick
    # 판정을 받는 중에 눌렀으면 늦게 온 옛 응답이 sig 를 덮어 다시 받지 않는 일이 없게 세대 번호로 가른다(리뷰)
    ens = app.split("function ensureRepos() {", 1)[1].split("\n  function onProjectPick", 1)[0]
    assert "var gen = repos.gen;" in ens and ens.count("repos.sig = gen === repos.gen ? sig : null;") == 2
    assert pick.index("var p = (d && d.path) || sel;") < pick.index("setProject({ path: p })") < pick.index("api('POST', '/api/start-checks/seen'")
    # 2. 한도: 켜진 채 되돌릴 수 없으면(원래 값 기억 파일 없음) Post 는 스위치를 막는다 — 눌러도 같은 말이 한 번 더 떴다
    assert "disabled: !c || limBusy || (!on && !c.canEnable) || (isPostTheme() && on && !c.canEnable)," in app
    # 3. 한도 문구의 긴 settings.json 경로는 위 「바꾸는 파일 · 경로」 와 겹치니 Post 만 「이 파일」 로 줄인다(조사도 맞춘다)
    lim = app.split("function limText(t) {", 1)[1].split("\n    }\n", 1)[0]
    assert "if (!t || !p || !isPostTheme()) return t;" in lim
    assert "split(p + ' 가 ').join('이 파일이 ')" in lim and "split(p + ' 를 ').join('이 파일을 ')" in lim and "split(p + ' 의 ').join('이 파일의 ')" in lim
    assert "'data-limits-problem': '1', text: limText(c.problem) })" in app and "role: 'alert', text: limText(limErr) })" in app
    # 4. 한도 켜기 확인의 「지금」「바꾼 뒤」 이름표가 어두운 바탕에서 Sauce 색(#55625f)이라 안 보였다 → Post 흐린 글 색, 아래 문장 간격
    assert ':root[data-theme="post"] .limits-confirm .lcmd > span { color: var(--lmuted); }' in css
    assert ':root[data-theme="post"] .limits-confirm .lcmd + p { margin-top: var(--s-3); }' in css


_POST_LIMTEXT_NODE = r"""
// Windows 의 autocrlf checkout 은 app.js 를 CRLF 로 바꾼다. 줄바꿈을 맞춘 뒤 함수 끝을 자른다(#1090).
const src = require('fs').readFileSync(require('path').join(process.argv[1], 'app.js'), 'utf8').replace(/\r\n/g, '\n');
const body = src.split('function limText(t) {')[1].split('\n    }\n')[0];
const run = (post, path, t) => new Function('isPostTheme', 'limCfg', 't', body)(() => post, { settingsPath: path }, t);
const P = 'C:\\Users\\김\\.claude\\settings.json';
process.stdout.write(JSON.stringify({
  json: run(true, P, P + ' 가 올바른 JSON 이 아니어서 건드리지 않았어요(x).'),
  read: run(true, P, '끄지 못했어요 · ' + P + ' 를 읽지 못했어요: e'),
  top: run(true, P, P + ' 의 맨 위가 객체가 아니어서 건드리지 않았어요.'),
  sauce: run(false, P, P + ' 가 올바른 JSON 이 아니어서 건드리지 않았어요(x).'),
  other: run(true, P, '지금 statusLine 이 command 형식이 아니라서 감싸지 않았어요.'),
  empty: run(true, P, '')
}));
"""


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_post_limits_text_shortens_settings_path_only_in_post():
    r = subprocess.run([NODE, "-e", _POST_LIMTEXT_NODE, str(STATIC)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    got = json.loads(r.stdout)
    assert got["json"] == "이 파일이 올바른 JSON 이 아니어서 건드리지 않았어요(x)."
    assert got["read"] == "끄지 못했어요 · 이 파일을 읽지 못했어요: e"
    assert got["top"] == "이 파일의 맨 위가 객체가 아니어서 건드리지 않았어요."
    assert got["sauce"].startswith("C:\\Users\\김\\.claude\\settings.json 가 ")  # Sauce 는 서버 글 그대로
    assert got["other"] == "지금 statusLine 이 command 형식이 아니라서 감싸지 않았어요." and got["empty"] == ""


def test_post_regress_sweep_fixes():
    # 8회차 전 화면 회귀 재훑기(docs/status/2026-11-18-post-verify-regress.md). 모두 Post 분기·Post 선택자라 Sauce 는 그대로
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    ui = (STATIC / "flow-ui.js").read_text(encoding="utf-8")
    tb = (STATIC / "trouble.js").read_text(encoding="utf-8")
    css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    # 1. 접힌 세션 칸(390 은 늘 접힘)의 「내가 할 일」이 답을 기다리는 일 요청 수라 펼친 목록 「할 일」(답을 기다리는 일 + 막힘 + 확인 못 함, 세션 수)과 달랐다
    rail = app.split("function renderRail(d, cur) {", 1)[1].split("\n  }\n", 1)[0]
    assert "if (isPostTheme() && window.BHPostScene) {" in rail
    assert "window.BHPostLogic.filterMatch('turn', window.BHPostLogic.stateOf(s, window.BHLogic))" in rail and "n = turnRows.length;" in rail
    assert "countHref = d.todo.length ? d.todo[0].href : '/'" in rail and "link(countHref, { class: 'rail-count'" in rail
    # 판정 E1 나·L5: 걸러보기는 글자 폭 탭을 가로로 밀어 보고(넘칠 때만 오른쪽 끝 흐림), 접기 단추는 밀리는 칸 밖 오른쪽 끝에 고정. 보이는 글 「내 차례」, 읽는 이름 그대로, 지금 보는 세션은 실선
    _css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    assert ".po-ftabs-scroll { display: flex;" in _css and "overflow-x: auto;" in _css and ".po-ftabs .fold-btn { flex: none;" in _css and '.srow[aria-current="page"] { border-color: var(--btn-edge); border-style: solid;' in _css
    assert "text: (f.short || f.label) + ' ' + cnt[f.id], attrs: { 'data-pf': f.id, 'aria-label': f.label + ' ' + cnt[f.id] }" in (STATIC / "app.js").read_text(encoding="utf-8")
    assert "railShort = '내 차례'" in rail and "text: railShort || railName, 'aria-hidden': 'true'" in rail  # 판정 C2: 좁은 칸 보이는 글만 한 줄로, 읽는 이름은 그대로
    assert rail.index("var n = d.todo.length") < rail.index("if (isPostTheme()")  # Sauce 는 요청 수 그대로
    # 2. 좁은 화면에서 붙어 있는 위 메뉴줄(z 5)을 스크롤할 때 머리 줄 말풍선(.nb-bubble 40)·도장(.po-seal 6)이 덮었다
    #    → 메뉴줄을 그 위로, 대화상자·알림 창·연결 끊김 띠(.conn, 전처럼 메뉴줄 위)는 그보다 위
    acss = sauce_css("app.css")
    narrow = [b for b in css.split("@container shell (max-width: 768px) {")[1:] if '#app > .prail { position: sticky;' in b.split("\n}", 1)[0]]
    assert len(narrow) == 1
    block = narrow[0].split("\n}", 1)[0]
    def z(text, sel):
        return int(re.search(r"z-index: (\d+)", text.split(sel, 1)[1].split("}", 1)[0]).group(1))
    zr = z(block, '#app > .prail {')
    assert z(acss, ".nb-bubble {") < zr and z(css, ':root[data-theme="post"] .po-seal {') < zr
    assert zr < z(acss, ".modal-back {") and zr < z(acss, ".nb-back {") and zr < z(block, ':root[data-theme="post"] .conn {')
    # 3. 작업 폴더가 없어진 세션의 플로우 고르기 칸이 「일 목록: 고른 작업 폴더가 아니야.」(서버 403) — Post 는 폴더가 없어졌다고 말한다
    pick = ui.split("function drawPicker(s) {", 1)[1].split("\n      }\n", 1)[0]
    assert "postTheme() && s.cwd && r.error && r.error.status === 403" in pick
    assert "'일 목록: 이 세션의 작업 폴더가 없어져서(지운 폴더 등) 일을 고를 수 없어요.'" in pick and ": failText(r.error, '일 목록') }));" in pick
    # 4. 팀 기록에서 못 읽은 프로젝트 줄이 「? 확인하지 못했어요 · projC · 확인 못 함 — …」 로 같은 말을 두 번
    assert "' · ' + p.name + (isPostNow() ? ' · ' : ' · 확인 못 함 · ') + p.reason" in tb  # Sauce 는 전 문구 그대로


def test_cozy_office_display_name():
    # 2026-11-18: 테마 표시 이름이 Post → Cozy Office. 내부 id(post)·저장 값·선택자는 그대로(이미 고른 사람의 설정이 깨지지 않게)
    theme = (STATIC / "theme.js").read_text(encoding="utf-8")
    assert "{ id: 'post', name: 'Cozy Office', tagline: '사무실 · 세션이 팀 자리에 앉아 일해요', mode: 'light' }" in theme
    assert "name: 'Post'" not in theme and "THEME_KEY = 'bh-theme'" in theme
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "'파이프라인은 Cozy Office 테마에서 보여요', '설정에서 테마를 Cozy Office 로 바꾸면" in app
    assert "테마 기본은 밝게예요. 어둡게를 고르면 사무실 장면도 밤 모습으로 바뀌어요." in app and "낮 모습 그대로" not in app and "낮 우체국" not in app
    assert "themeNow === 'post'" in app and "data-theme-opt" in app  # 내부 id 는 그대로
    assert "ptop-theme" not in app  # 위쪽 줄 테마 단추는 없다(설정에서 고른다)
    guide = (ROOT / "docs" / "guide" / "harness-guide.html").read_text(encoding="utf-8")
    assert "테마(Sauce · Cozy Office)" in guide and "새로 고침 없이" in guide and "기본이 Cozy Office" in guide
    assert "Post" not in guide and "우체국" not in guide
    # 길잡이의 Cozy Office 장면 말은 사무실 말(창구·손님·편지는 다른 탭의 비유에만 있다)
    assert "1번 창구" not in guide and "검토 창구 직원" not in guide and "그 세션의 손님" not in guide and "요구분석팀 · 요구사항" in guide
    # 설정 테마 카드 미리보기(.tc-post)는 항공우편 줄무늬(135deg)가 아니라 창문 줄 + 책상
    appcss = sauce_css("app.css")
    assert ".tc-prev.tc-post {" in appcss and "135deg" not in appcss[appcss.index(".tc-prev.tc-post {"):appcss.index(".tc-prev.tc-post {") + 300]
    # 사무실 번들이 없을 때만 쓰는 옛 라인아트 장면의 읽기 프로그램 안내·로그도 우체국 말이 아니다
    tp = (STATIC / "theme-post.js").read_text(encoding="utf-8")
    assert "우체국" not in tp and "창구" not in tp and "'세션 장면. 세션 '" in tp


_POST_PORTRAIT_NODE = r"""
const path = require('path');
const dir = process.argv[1];
function mkEl(tag) {
  const e = { tagName: String(tag).toUpperCase(), className: '', attrs: {}, children: [], textContent: '',
    setAttribute(k, v) { this.attrs[k] = String(v); }, getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; },
    appendChild(c) { this.children.push(c); return c; } };
  return e;
}
let fx = '1', reduced = false, pics = [];
const listeners = {};
global.document = { createElement: mkEl, addEventListener(t, f) { (listeners[t] = listeners[t] || []).push(f); }, querySelectorAll() { return pics; }, body: null };
global.Image = function () { return mkEl('img'); };
const mqHear = [];
global.matchMedia = () => ({ matches: reduced, addEventListener(t, f) { mqHear.push(f); } });
global.window = { BHPostLogic: require(path.join(dir, 'post-logic.js')), BH: { getTheme: () => 'post', getFx: () => fx } };
require(path.join(dir, 'theme-post.js'));
require(path.join(dir, 'post-session.js'));
const PS = window.BHPostScene, PSS = window.BHPostSession;
const calls = [];
const bundle = { portrait(id, o) { calls.push([id, o.state, o.crop, o.animate]); const s = mkEl('svg'); s.who = id; return s; }, lookOf() { return {}; } };
const show = (e) => ({ cls: e.className, kid: e.children.map((c) => c.tagName + (c.who != null ? ':' + c.who : '') + (c.src ? ':' + c.src : '') + (c.attrs.preserveAspectRatio ? ':' + c.attrs.preserveAspectRatio : '')), text: e.textContent, hidden: e.attrs['aria-hidden'] });
const out = {};
// 1. 번들이 있다: 어느 크기든 장면의 그 사람
window.BHOfficeScene = bundle;
out.card = show(PS.avatar('s-1', 'turn'));
out.head = show(PS.avatar('s-1', 'done', { size: 'lg' }));
out.row = show(PS.avatar('s-1', 'blocked', { size: 'sm', name: '구매오더' }));
out.plain = show(PS.avatar('s-1', 'run'));
out.still = show(PS.avatar('s-1', 'turn', { still: true }));
out.noId = show(PS.avatar(null, 'turn'));
fx = '0'; out.calm = show(PS.avatar('s-1', 'turn')); fx = '1';
reduced = true; out.reduced = show(PS.avatar('s-1', 'turn')); reduced = false;
const fig = (f) => ({ cls: f.className, box: show(f.children[0]), cap: f.children[1].textContent });
out.clerkQ = fig(PSS.clerk('question', 's-1', 0, 'srs'));
out.clerkP = fig(PSS.clerk('permission', 's-1', 2, 'dev'));
out.here = show(PSS.here('s-1', 'unk', 0, 'srs').children[0]);
out.calls = calls.slice();
out.keys = [PS.avatar('s-1', 'done', { size: 'sm', name: 'x' }), PS.avatar('s-1', 'turn')].map((b) => b.children[0].attrs['data-portrait']);  // 그림마다 누구·상태·자르기·움직임 열쇠(app.js patchNode 가 본다)
// 1-1. 화면이 떠 있는 동안 효과 강도가 바뀌면 움직이던 그림만 그 자리에서 멈춘 그림으로 갈아 끼운다(목록 줄은 처음부터 멈춘 그림이라 그대로)
calls.length = 0;
const boxA = PS.avatar('s-9', 'turn'), boxB = PS.avatar('s-9', 'turn', { size: 'sm' });
[boxA, boxB].forEach((b) => { b.replaceChild = function (n, o) { this.children[this.children.indexOf(o)] = n; n.parentNode = this; o.parentNode = null; }; b.children[0].parentNode = b; });
pics = [boxA.children[0], boxB.children[0]];
const firstA = pics[0], firstB = pics[1];
(listeners['bh-pref'] || []).forEach((f) => f({ detail: 'mode' }));
out.swapMode = boxA.children[0] === firstA;
fx = '0'; (listeners['bh-pref'] || []).forEach((f) => f({ detail: 'fx' }));
out.swap = [boxA.children[0] !== firstA, boxB.children[0] === firstB, calls.map((c) => c[3])];
pics = [boxA.children[0], boxB.children[0]]; const stillA = pics[0];
fx = '1'; (listeners['bh-pref'] || []).forEach((f) => f({ detail: 'fx' }));
out.swapBack = [boxA.children[0] !== stillA, calls.map((c) => c[3]), (listeners['bh-pref'] || []).length];
// 운영체제의 움직임 줄이기가 켜지면(matchMedia change) 같은 식으로 멈춘 그림으로. 문서에서 빠진 그림(parentNode 없음)은 건너뛴다
pics = [boxA.children[0], firstA]; const movingA = pics[0]; calls.length = 0;
reduced = true; mqHear.forEach((f) => f());
out.swapReduced = [boxA.children[0] !== movingA, calls.map((c) => c[3]), mqHear.length];
reduced = false; pics = [];
// 2. 번들이 그리다 죽는다: 옛 그림으로
window.BHOfficeScene = { portrait() { throw new Error('boom'); } };
const warn = console.warn; let warned = 0; console.warn = () => { warned++; };
out.broken = show(PS.avatar('s-1', 'turn', { size: 'sm', name: '구매오더' }));
console.warn = warn; out.warned = warned;
window.BHOfficeScene = { portrait() { return null; } };  // 번들이 아무것도 안 돌려준다: 옛 그림으로(예외도 경고도 없이)
out.empty = show(PS.avatar('s-1', 'turn', { size: 'sm', name: '구매오더' }));
// 3. 번들이 없다(옛 번들 포함): 작은 칸은 글자, 큰 칸은 라인아트 직원, 요청 화면도 라인아트 직원이 손을 든다(검토 담당 그림이 아니다)
for (const b of [undefined, { attach() {} }]) {
  window.BHOfficeScene = b;
  const k = b ? 'old' : 'none';
  out[k + 'Row'] = show(PS.avatar('s-1', 'turn', { size: 'sm', name: ' 구매오더' }));
  out[k + 'Card'] = show(PS.avatar('s-1', 'turn'));
  out[k + 'Clerk'] = fig(PSS.clerk('permission', 's-1', 2, 'dev'));
}
out.who = window.BHPostLogic.personOf('s-1');
process.stdout.write(JSON.stringify(out));
"""


_CTX_NODE = r"""
const path = require('path');
const dir = process.argv[1];
function mkEl(tag) {
  const e = { tagName: String(tag).toUpperCase(), className: '', attrs: {}, children: [], textContent: '',
    setAttribute(k, v) { this.attrs[k] = String(v); }, getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; },
    appendChild(c) { this.children.push(c); return c; } };
  return e;
}
global.document = { createElement: mkEl, createElementNS: (ns, tag) => mkEl(tag) };
global.window = { BHPostLogic: require(path.join(dir, 'post-logic.js')) };
require(path.join(dir, 'theme-post.js'));
const ctx = window.BHPostScene.ctx;
function dump(e) {
  if (!e) return null;
  const svg = e.children.find((c) => c.tagName === 'SVG'), num = e.children.find((c) => c.className === 'po-ctx-n');
  return { cls: e.className, role: e.attrs.role || '', aria: e.attrs['aria-label'] || '', text: e.textContent,
    svg: svg ? { cls: svg.attrs['class'], vb: svg.attrs.viewBox, w: svg.attrs.width, h: svg.attrs.height, hidden: svg.attrs['aria-hidden'],
      circles: svg.children.map((c) => ({ cls: c.attrs['class'], sa: c.attrs['stroke-dasharray'] || '', tf: c.attrs.transform || '' })) } : null,
    num: num ? num.textContent : null };
}
const out = {};
out.none = dump(ctx(null));
out.unknown = dump(ctx({ kind: 'unknown', title: 'T' }));
out.tokens = dump(ctx({ kind: 'tokens', tokens: 30000, title: 'T' }));
out.small = dump(ctx({ kind: 'tokens', tokens: 9999, title: 'T' }));
out.pct = dump(ctx({ kind: 'pct', pct: 31, tokens: 310000, level: '', title: 'T' }));
out.warn = dump(ctx({ kind: 'pct', pct: 85, level: 'warn', title: 'T' }));
out.hot = dump(ctx({ kind: 'pct', pct: 92, level: 'hot', title: 'T' }));
out.zero = dump(ctx({ kind: 'pct', pct: 0, level: '', title: 'T' }));
process.stdout.write(JSON.stringify(out));
"""


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_context_ring_builder_speaks_percent_or_tokens():
    """R-RING-1: % 를 알면 16px 링 + 숫자, 토큰 수만 알면 「기억 3만」 글자, 모르면 그리지 않는다."""
    r = subprocess.run([NODE, "-e", _CTX_NODE, str(STATIC)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["none"] is None and out["unknown"] is None
    assert out["tokens"] == {"cls": "po-ctx", "role": "img", "aria": "기억 3만", "text": "기억 3만", "svg": None, "num": None}
    assert out["small"]["text"] == "기억 <1만" and out["small"]["svg"] is None
    assert out["pct"] == {"cls": "po-ctx", "role": "img", "aria": "기억 31%", "text": "",
        "svg": {"cls": "po-ctx-ring", "vb": "0 0 16 16", "w": "16", "h": "16", "hidden": "true",
                "circles": [{"cls": "po-ctx-tr", "sa": "", "tf": ""}, {"cls": "po-ctx-ar", "sa": "12.7 40.8", "tf": "rotate(-90 8 8)"}]},
        "num": "31%"}
    assert out["warn"]["cls"] == "po-ctx warn" and out["hot"]["cls"] == "po-ctx hot"
    assert len(out["zero"]["svg"]["circles"]) == 1  # 0% 는 찬 고리를 그리지 않는다


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_cozy_portraits_are_the_scene_person():
    # 2026-11-19 합류 2: 세션을 나타내는 사람 그림은 어느 화면에서든 사무실 장면의 그 사람(BHOfficeScene.portrait). 기록 docs/status/2026-11-19-cozy-office-portraits.md
    r = subprocess.run([NODE, "-e", _POST_PORTRAIT_NODE, str(STATIC)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    pic = "SVG:s-1:xMidYMax slice"  # 칸 비율이 그림과 조금 달라도 빈 띠 없이 아래를 맞춘다
    # 카드 머리(34×40) = 머리·어깨, 세션 머리(88×104) = 허리까지, 목록 줄(30×36) = 머리·어깨. 바탕색 플로우는 상태(내 답 · 막힘 · 끝)
    assert out["card"] == {"cls": "po-av po-av-pic po-av-turn", "kid": [pic], "text": "", "hidden": "true"}
    assert out["head"]["cls"] == "po-av po-av-pic po-av-done lg" and out["head"]["kid"] == [pic]
    assert out["row"]["cls"] == "po-av po-av-pic po-av-blocked sm" and out["row"]["kid"] == [pic] and out["row"]["text"] == ""  # 글자 아바타가 아니다
    assert out["plain"]["cls"] == "po-av po-av-pic" and out["noId"]["kid"] == ["SVG::xMidYMax slice"]  # id 가 없어도 죽지 않는다
    # 요청 화면: 질문도 승인도 그 세션 사람이 손을 든다(같은 바탕색). 세션 머리는 avatar 의 큰 그림
    for k, cap in (("clerkQ", "요구분석팀 자리에서 손을 들고 답을 기다려요"), ("clerkP", "개발팀 자리에서 손을 들고 승인을 기다려요. 누르면 승인 도장이 찍혀요")):
        assert out[k] == {"cls": "po-clerk is-ask", "box": {"cls": "po-av-pic po-av-turn", "kid": [pic], "text": ""}, "cap": cap}, k  # 칸이 아니라 figure 가 aria-hidden
    assert out["here"]["cls"] == "po-av po-av-pic lg" and out["here"]["kid"] == [pic]
    # 번들에 넘기는 값: 상태 그대로(몸짓은 번들이 정한다), 자르기, 움직임. 목록 줄·still·차분·움직임 줄이기는 안 움직인다
    assert out["calls"] == [
        ["s-1", "turn", "bust", True], ["s-1", "done", "half", True], ["s-1", "blocked", "bust", False], ["s-1", "run", "bust", True], ["s-1", "turn", "bust", False], ["", "turn", "bust", True],
        ["s-1", "turn", "bust", False], ["s-1", "turn", "bust", False], ["s-1", "turn", "half", True], ["s-1", "turn", "half", True], ["s-1", "unk", "half", True]]
    # 효과 강도를 차분으로 바꾸면 움직이던 그림이 멈춘 그림으로, 되돌리면 다시 움직이는 그림으로 바뀐다. 밝기 변경은 건드리지 않고, 듣는 곳은 한 번만 건다
    assert out["swapMode"] is True and out["swap"] == [True, True, [True, False, False]] and out["swapBack"] == [True, [True, False, False, True], 1]
    assert out["swapReduced"] == [True, [False], 1]  # 움직임 줄이기 변경도 듣는다(한 번만 건다). 문서에서 빠진 옛 그림은 다시 그리지 않는다
    assert out["empty"] == {"cls": "po-av po-av-letter sm", "kid": [], "text": "구", "hidden": "true"}
    # 2026-12-02 세션 목록 얼굴이 사라짐: 목록을 다시 그릴 때 patchNode 가 움직이는 그림 안을 다른 그림 모양으로 덮어 머리에 팔 동작이 들어갔다.
    # 그림에 열쇠를 달고, patchNode 는 열쇠가 같으면 그대로 두고 다르면 통째로 바꾼다(안을 고치지 않는다)
    assert out["keys"] == ["s-1|done|bust|0", "s-1|turn|bust|1"]
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "var pk = old.getAttribute('data-portrait');" in app and "if (pk !== nu.getAttribute('data-portrait')) parent.replaceChild(nu, old); return;" in app
    # 번들이 죽거나 없으면 옛 그림: 작은 칸은 제목 첫 글자, 큰 칸·요청 화면은 라인아트 직원
    who = out["who"]
    assert out["broken"] == {"cls": "po-av po-av-letter sm", "kid": [], "text": "구", "hidden": "true"} and out["warned"] == 1
    for k in ("none", "old"):
        assert out[k + "Row"] == {"cls": "po-av po-av-letter sm", "kid": [], "text": "구", "hidden": "true"}, k
        assert out[k + "Card"]["cls"].startswith("po-av po-av-turn") and "po-av-pic" not in out[k + "Card"]["cls"], k
        assert out[k + "Card"]["kid"] == [f"IMG:/static/post/people/{who}/ask-1.svg", f"IMG:/static/post/people/{who}/ask-2.svg"], k
        assert out[k + "Clerk"]["cls"].startswith("po-clerk is-ask") and out[k + "Clerk"]["box"]["kid"] == [f"IMG:/static/post/people/{who}/ask-1.svg", f"IMG:/static/post/people/{who}/ask-2.svg"], k
    # 번들에 portrait · lookOf 가 실제로 있고, 그림 규칙은 svg 를 칸에 꽉 채운다. 옛 검토 담당 도장 그림(.po-c1 · .po-c2)은 요청 화면에서 뺐다
    bundle = (STATIC / "post" / "office" / "office-post.js").read_text(encoding="utf-8")
    assert "portrait:" in bundle and "lookOf:" in bundle
    css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    assert ':root[data-theme="post"] .po-av-pic > svg { display: block; width: 100%; height: 100%; }' in css
    assert ".po-c1" not in css and "po-st1" not in css and ".po-ava " not in css and ".po-clerk span.po-av-turn {" in css
    sess = (STATIC / "post-session.js").read_text(encoding="utf-8")
    assert "clerk/idle.svg" not in sess and "PS.portraitOf(sessionId, 'turn', 'half', true)" in sess
    home = (STATIC / "post-home.js").read_text(encoding="utf-8")
    assert "PS.avatar(s.id, st, { size: 'sm', name: name })" in home and "PS.avatar(s.id, s.state, { size: 'sm', name: name })" in home and "PS.avatar(s.id, st)" in home  # 세션 목록 · 차분 목록 · 덱 카드


def test_post_avatar_cells_use_av_tokens_for_dark_mode():
    # 2026-11-26 사용자 판정 「사람 칸 어둡게 값: 어두운 남색 유지」 를 지키는 단언
    lines = (STATIC / "theme-post.css").read_text(encoding="utf-8").splitlines()
    for sel, bg, edge in (
        (".po-av {", "--av-bg", "--av-edge"),
        (".po-av-turn {", "--av-turn-bg", "--av-turn-edge"),
        (".po-av-blocked {", "--av-blocked-bg", "--av-blocked-edge"),
        (".po-av-done {", "--av-done-bg", "--av-done-edge"),
        (".po-clerk span {", "--av-bg", "--av-edge"),
        (".po-clerk span.po-av-turn {", "--av-turn-bg", "--av-turn-edge"),
    ):
        head = ':root[data-theme="post"] ' + sel
        found = [l for l in lines if l.startswith(head)]
        assert len(found) == 1, head
        assert f"var({bg})" in found[0] and f"var({edge})" in found[0], found[0]
        assert not re.search(r"#[0-9A-Fa-f]{3,8}", found[0]), found[0]
    dark = (STATIC / "tokens.css").read_text(encoding="utf-8").split('[data-mode="dark"]', 1)[1]
    assert "--av-bg: #3A4459" in dark


def test_cozy_diorama_bundle_wired_to_memo():
    # 2026-11-19 합류 1: 코드로 그린 디오라마 번들(BHOfficeScene version 2)을 오늘 화면 메모에 연결. 기록 docs/status/2026-11-19-cozy-office-merge.md
    bundle = (STATIC / "post" / "office" / "office-post.js").read_text(encoding="utf-8")
    assert bundle.startswith("var BHOfficeScene=") and "window.BHOfficeScene=" in bundle
    for need in ("setMemoOpen", "onBackground", "onOverview", "onPick", "내 차례", "끝낸 일", "전체 보기", "작은 창", "of-btn", "of-tip", "--of-ask", "--of-done", "is-night"):
        assert need in bundle, need
    for old in ("bh-office-tools", "data-office-live", "ot-bubble", "Office layout", "hello, team"):
        assert old not in bundle, old  # 옛 라인아트 장면의 부품·영어 그림 이름(V4)
    assert "var(--of-ask" in bundle and bundle.count("#C73E31") == 0 and "--of-pri: #24304A" in bundle and "--of-pri: #F3EEE3" in bundle  # 「?」 말풍선·숫자 배지는 알림 파랑(역할 색). 주 버튼은 남색(밝게 #24304A·어둡게 #F3EEE3, 2026-11-28 사용자 결정)
    for bad in ("eval(", "new Function", "import(", "innerHTML"):
        assert bad not in bundle
    assert set(re.findall(r"https?://[^\s\"'`)]+", bundle)) == {"http://www.w3.org/2000/svg"}
    # theme-post.js: 번들 제어를 focus·overview·setMemoOpen 까지 넘기고, 다시 붙을 때 마지막 값을 돌려준다
    scene = (STATIC / "theme-post.js").read_text(encoding="utf-8")
    for need in ("overview: function () { wantOver = true;", "setMemoOpen: function (open) { wantMemo = !!open;", "noteOverview: function () { wantOver = true; }",
                 "if (wantOver) scene.overview(); else if (wantFocus) scene.focus(wantFocus);", "if (wantMemo) scene.setMemoOpen(true);"):
        assert need in scene, need
    # app.js: 사람·버튼(onPick)·빈 바닥(onBackground)·전체 보기(onOverview)를 홈에 넘긴다. onNavigate 는 작은 창 목록의 버튼만 부르니 바로 세션으로
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    for need in ("onPick: function (id, via)", "onBackground: function () { if (hv && hv.onBackground) hv.onBackground(); }", "postScene.noteOverview()", "hv.onOverview()"):
        assert need in app, need
    assert "Object.assign({ list: sceneList, onNavigate: function (href) { go(href); } }, extra || {})" in app
    # post-home.js: 메모 닫기(Esc·빈 바닥·×)는 메모만 접고 장면에는 알리지 않는다(줌·조명 유지). 끌기로 숨기던 코드는 없다
    home = (STATIC / "post-home.js").read_text(encoding="utf-8")
    assert "onPick: onPick, onBackground: onBackground, onOverview: onOverview," in home
    close = home[home.index("function closeMemo()"):home.index("function closeBtn()")]
    assert "shutId = memoId; memo.hidden = true;" in close and "sc.focus" not in close and "syncFocus" not in close
    assert "memo.style.visibility === 'hidden' || !memo.getClientRects().length" in close  # 안 보이는 메모(자리 기다림·작은 창)에는 Esc 가 아무것도 안 한다
    assert ".of-btn.is-ask:not(:disabled)" in close  # 초점이 메모 안에 있었으면 다시 여는 버튼으로
    assert "'aria-label': '메모 닫기', title: '닫기 (Esc)'" in home and home.count("closeBtn()))") == 2  # 덱 메모·사람 메모 둘 다 ×
    assert "if (e.key === 'Escape')" in home and "document.querySelector('.nb-back, .modal-back')" in home  # 팝업이 떠 있으면 그쪽 Esc
    assert "function onBackground() { if (!gone && !narrowNow()) closeMemo(); }" in home  # 좁은 화면은 메모가 장면 아래라 바닥을 눌러도 그대로
    assert "over = true; memo.hidden = memoHidden(); tellOpen();" in home  # 전체 보기
    for gone in ("away = true", "addEventListener('dblclick'", "lastTap", "addEventListener('pointermove'"):
        assert gone not in home, gone
    # 장면과 같은 사람을 고른다: 고른 사람이 없으면 가장 오래 기다린 사람(번들 lead 와 같은 규칙), 손 든·끝낸 사람으로 고른 것은 그 상태가 풀리면 놓는다
    assert "var ASK = { turn: 1, blocked: 1, unk: 1 };" in home and "function leadOf(list)" in home
    assert "pickKindOf(pi.state) !== pickKind" in home and "syncFocus(pickId ? pickId : lead ? null : next);" in home
    assert "if (over || (told === want && !reset)) return;" in home and "sc.setMemoOpen(open)" in home
    # 장면이 작은 창에서 다른 사람을 고른 채 돌아오면(콘솔은 못 들었다) 다시 그린 뒤에도 어긋난 것을 보고 장면을 따른다 — 메모가 숨은 채 남지 않게
    rec = home[home.index("function reconcile()"):home.index("/* 메모 머리의 첫 글")]
    assert "chased !== foc.id || adopted === foc.id" in rec and "if (!over && memoId && !inScene) return;" in rec and "setPick(foc.id); paintDeck(); paintMemo();" in rec
    assert home.count("reconcile();") == 2  # 덱 메모·사람 메모(또는 메모 없음) 두 플로우 끝
    assert "if (memo.hidden || memo.style.visibility === 'hidden') return;" in home  # 숨은 메모는 읽기 프로그램에 알리지 않는다
    # 메모 자리: 머리 반지름 r 의 1.62배 옆(시안), 자리가 없으면 왼쪽, 아래 버튼 줄은 비운다. 그 사람이 틀 밖이면 자리만 숨긴다
    place = home[home.index("function placeMemo()"):home.index("function pipWin()")]
    for need in ("(foc.r > 0 ? foc.r : 21) * 1.62", "var flip = hx + gap + mw > W - 10", "H - mh - (pw ? 8 : 58)", "memo.style.visibility = 'hidden'", "memo.classList.toggle('is-flip', flip)"):
        assert need in place, need
    # theme-post.css: 장면 색 변수를 역할 토큰에 잇고, 옛 선택자·틀린 주석은 없다
    css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    rule = next(line for line in css.splitlines() if line.startswith(':root[data-theme="post"] .bh-office { --of-text'))
    block = rule + css[css.index(rule) + len(rule):css.index(rule) + len(rule) + 200]
    for need in ("--of-ask: var(--ask-fill)", "--of-done: var(--ok-fill)", "--of-focus: var(--focus)", "--of-paper: var(--btn-face)", "--of-line: var(--btn-edge)", "--of-shadow: var(--btn-drop)", "--of-hover: var(--btn-lift)"):
        assert need in block, need
    assert "data-office-live" not in css and "ot-bubble" not in css and "aspect-ratio 를 직접 넣는다" not in css and "장면 그림(SVG)·사람 아바타 바탕" not in css
    assert ".po-memo-x" in css and ".po-stage.is-office { aspect-ratio: 2.4 / 1;" in css and "aspect-ratio: 1.6 / 1" in css
    # 장면 틀이 좁으면(720px 미만) 메모는 장면 아래 블록, 떠 있는 메모는 질문 세 줄·제목 한 줄로 높이를 묶는다
    assert "var UNDER_W = 720;" in home and "stageFrame.clientWidth < UNDER_W" in home and "stageFrame.classList.toggle('is-under', narrow)" in home
    assert ".po-stagew.is-under .po-memo { position: static;" in css and ".po-stagew:not(.is-under) .po-memo-q { display: -webkit-box;" in css and "-webkit-line-clamp: 3" in css
    assert "border-left" not in "".join(line for line in css.splitlines() if ".po-memo {" in line)  # 왼쪽 세로 강조선 없음(꼬리 ::before 만 선을 쓴다)


def test_cozy_survey_memo_person_click_drag_hide_and_small_fixes():
    # 2026-11-18 Cozy Office 2회차(사용자 보고): 사무실 장면에서 사람을 누르면 세션으로 바로 가지 않고 그 사람의 메모, 메모의 「가서 확인하기」로 세션 이동.
    # 2026-11-19 디오라마 번들(계약 version 2) 연결: 사람·버튼은 onPick 으로 받고, 메모는 Esc·빈 바닥·× 로 닫는다(끌기로는 안 닫힌다) — test_cozy_diorama_bundle_wired_to_memo
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    home = (STATIC / "post-home.js").read_text(encoding="utf-8")
    assert "onPick: function (id, via) { scenePin = id; if (hv && hv.onPick) { hv.onPick(id, via); return; }" in app  # 홈 장면만 가로챈다(세션·요청 화면은 그대로)
    assert "hv.onPerson" not in app and "function onPerson(" not in home
    pick = home[home.index("function onPick(id)"):home.index("function paintDeck()")]
    assert "if (gone || !officeOn) return;" in pick and "if (!sceneSession(id)) { if (over) { leaveOver(); paintMemo(); } return; }" in pick  # 홈을 떠난 뒤·콘솔이 모르는 세션은 메모를 안 띄운다
    assert "pickTop(id, true); return;" in pick and "setPick(id); paintMemo();" in pick  # 덱에 있는 세션이면 덱 맨 위도 그 카드로
    paint = home[home.index("function paintMemo()"):home.index("function personMemo(s)")]
    assert "if (next && next !== shutId) shutId = null;" in paint and "memo.hidden = memoHidden();" in paint  # 닫은 뒤 다시 그려도 닫힘 유지, 다른 사람이 메모에 오면 다시 보인다
    assert "function memoHidden() { return !memoId || over || shutId === memoId; }" in home
    assert "function noMemo() { memo.hidden = true; memoId = null; pickId = null;" in home  # 메모를 치우는 곳은 memoId 도 비운다(크기 바뀜에 옛 메모가 되살아나지 않게). 닫아 둔 사람(shutId)은 남긴다
    assert "function pickTop(id, stay) { topId = id; setPick(id);" in home  # J·K·다음이면 다시 뜬다
    pm = home[home.index("function personMemo(s)"):home.index("function onPick(id)")]
    assert "'가서 확인하기'" in pm and "'세션 메모'" in pm and "'/s/' + encodeURIComponent(s.id)" in pm
    # 날짜 줄: 모든 저장소를 보면 첫 세션 폴더 이름(projC 따위)으로 채우지 않는다
    assert "projectWant && projectWant.all ? '모든 저장소' : projectOf()" in app
    # 설정 화면 탭 제목: renderRoute 가 title() 로 다시 써서 '설정' 이 지워지던 것
    assert "title: function () { return '설정'; }, destroy: function () { alive = false; } };" in app
    guide = (ROOT / "docs" / "guide" / "harness-guide.html").read_text(encoding="utf-8")
    assert "사람을 누르면 그 사람의 메모가 떠" in guide and "사람을 누르면 그 세션으로 가." not in guide


def test_cozy_defects_round3_source():
    # 2026-11-18 Cozy Office 3회차 결함 D1~D16·D18. 원문 확인이고 본체는 Aside 실화면(docs/status/2026-11-18-cozy-office-defects.md).
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    ui = (STATIC / "flow-ui.js").read_text(encoding="utf-8")
    logic = (STATIC / "flow-logic.js").read_text(encoding="utf-8")
    tb = (STATIC / "trouble.js").read_text(encoding="utf-8")
    home = (STATIC / "post-home.js").read_text(encoding="utf-8")
    att = (STATIC / "attach.js").read_text(encoding="utf-8")
    css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    # D1 끝난 세션엔 플로우 고르기를 안 띄운다 · D4 흐린 도구의 까닭이 눈에 보인다 · D5 단계 단추를 누르면 입력칸 아래 앞 안내를 치운다
    assert "else if (s.status === 'ended' && s.canSend === false) el.appendChild(h('p', { class: 'note-muted', 'data-flow-ended': '1'" in ui
    assert "data-tools-why" in ui and "' 까닭은 입력칸 아래에 있어요.'" in ui
    assert "opts.onAct()" in ui and "onAct: function () { if (/전달했어|이어서 할게/.test(followNote)) { followNote = ''; paintFollowNote(); } }" in app
    # D2 묻는 이유의 백틱 · D6 PR 배지 조사 · D7 한도 묶음 title · D9 처음 화면 문구 · D10 한도 켠 직후 문구
    assert "function NOTICK(t)" in app and "NOTICK(req.note).trim()" in app
    assert "prSubject(pr.number, true) + ' 머지됐어요.'" in logic and "' 이 머지됐어요.'" not in logic
    assert "attrs.title = lv.chips.map(chipTitle).join('\\n\\n');" in app
    assert "'쓴 폴더가 아직 없어요. '" in app and "d.receivedAt ? '켰어요. 세션이 응답을 받을 때마다 헤더 한도가" in app
    # D8 좁은 화면 연결 끊김 띠는 메뉴줄 아래
    assert ':root[data-theme="post"] .conn { z-index: 46; top: calc(var(--s-16) + var(--s-5)); }' in css
    # D11 직접 추가 줄을 빼면 다음 줄·앞 줄·「다른 자료 직접 고르기」로 초점 · D12 진행 중인 요청과 화면 상태를 테마 전환 때 넘김 · 첨부 안내는 새로 붙이면 지움 · D13 화면을 옮긴 뒤 제목으로 초점
    assert "function dropExtra(p)" in app and "'data-extra-x': '1'" in app and "'data-more-paths': '1'" in app
    assert "function watchBegin(req, run)" in app and "function watchStart(sr)" in app and "claim: function () { handedOver = true; }" in app
    assert "beginPending: beginPending, startPending: startPending" in app and "advOpen: advOpen, intro: intro" in app
    assert "noteText = bad.length ? bad[0]" in att
    assert "function focusPageTitle()" in app and "renderRoute();\n    focusPageTitle();" in app
    # D14 한글 조합 중엔 목록을 다시 그리지 않는다 · D15 접는 칸은 어느 문서 것인지로 · 올린 기록 표시는 그 기록 주소로만
    assert "if (composing && input.isConnected) { deferred = [d, e]; return; }" in tb
    assert "carry.landed = itemHref(r.repo, r.number);" in tb
    assert "'data-sumkey': 'old|' + d.key" in ui and "'data-sumkey': 'off|' + sid(session)" in ui
    # D18 메모가 바뀌면 읽기 프로그램에 알린다(지난 시간은 빼고 판단)
    assert "'data-memo-live': '1'" in home and "function announceMemo()" in home
    assert home.count("announceMemo();") == 4  # 사람 메모 경로 + 덱 메모 경로 + 메모가 자리를 잡아 보이게 될 때(placeMemo 의 장면 아래·떠 있는 두 플로우)


_POST_TEAM_NODE = r"""
const path = require('path'), fs = require('fs');
const P = require(path.join(process.argv[1], 'post-logic.js'));
const out = {
  fixed: P.teamFlowOf({ flowId: 'dev', currentSkill: 'srs', usedSkills: ['srs'] }),          // 플로우가 있으면 그대로
  srs: P.teamFlowOf({ flowId: null, currentSkill: 'srs', usedSkills: ['srs'] }),
  spec: P.teamFlowOf({ currentSkill: 'spec', usedSkills: ['spec'] }),
  usedLater: P.teamFlowOf({ currentSkill: 'deliver', usedSkills: ['srs', 'deliver'] }),       // 지금은 도구 스킬이어도 앞서 쓴 플로우 스킬
  latest: P.teamFlowOf({ currentSkill: 'deliver', usedSkills: ['srs', 'spec', 'deliver'] }),    // 둘 다 썼으면 나중 것
  current: P.teamFlowOf({ currentSkill: 'srs', usedSkills: ['spec', 'srs'] }),
  tool: P.teamFlowOf({ currentSkill: 'deliver', usedSkills: ['start', 'deliver', 'open'] }),
  none: P.teamFlowOf({}), nul: P.teamFlowOf(null),
  stSrs: P.stationOf({ currentSkill: 'srs', usedSkills: ['srs'] }, null), stSpec: P.stationOf({ usedSkills: ['spec', 'deliver'] }, null), stNone: P.stationOf({ usedSkills: ['deliver'] }, null),  // 창구도 같은 팀을 따른다
  map: P.SKILL_TEAM_FLOW,
};
console.log(JSON.stringify(out));
"""


def test_cozy_teams_terminal_session_sits_in_team_by_used_flow_skill():
    # 2026-11-18 Cozy Office 4회차(J15 사용자 판정): 터미널 세션도 쓴 플로우 스킬로 맞는 팀에 앉힌다. 플로우(flowId)가 있으면 그대로.
    r = subprocess.run([NODE, "-e", _POST_TEAM_NODE, str(STATIC)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["fixed"] == "dev" and out["srs"] == "srs" and out["spec"] == "spec"
    assert out["usedLater"] == "srs" and out["latest"] == "spec" and out["current"] == "srs"
    assert out["stSrs"] == 0 and out["stSpec"] == 1 and out["stNone"] == 2
    assert out["tool"] == "" and out["none"] == "" and out["nul"] == ""  # start·deliver 같은 도구·공용 스킬은 팀을 정하지 않는다
    # 스킬 → 팀 표는 workflow.json 에서 읽은 것만: 그 스킬을 단계로 가진 플로우가 모두 같은 팀일 때만 들어 있다(start 는 개발·설정·표준·유지보수가 같이 써서 빠진다)
    wf = json.loads((STATIC.parents[1] / "workflow.json").read_text(encoding="utf-8"))
    logic = (STATIC / "post-logic.js").read_text(encoding="utf-8")
    teams = {fid: t for t, ids in re.findall(r"\['([^']+)', \[([^\]]*)\]\]", logic[logic.index("var TEAMS"):logic.index("function teamOf")])
             for fid in re.findall(r"'([^']+)'", ids)}
    skill_teams = {}
    for f in wf["flows"]:
        for st in f["steps"]:
            if st.get("skill"):
                skill_teams.setdefault(st["skill"], set()).add(teams.get(f["id"]))
    derivable = {sk for sk, ts in skill_teams.items() if len(ts) == 1 and None not in ts}
    assert derivable == set(out["map"]) == {"srs", "spec"}, (derivable, out["map"])
    for sk, fid in out["map"].items():
        assert teams[fid] in skill_teams[sk]
    # 목록 API 가 쓴 스킬을 낸다 · 장면 줄·팀 줄·메모·세션 줄이 같은 판정을 쓴다
    store = (STATIC.parent / "store.py").read_text(encoding="utf-8")
    assert '"usedSkills": list(s["skillStates"])' in store
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "flow: PL.teamFlowOf(s), t: sceneSinceOf(s, state)" in app
    home = (STATIC / "post-home.js").read_text(encoding="utf-8")
    assert home.count("teamOf(PL.teamFlowOf(s))") == 3
    # 우체국 말을 사무실 말로(2026-11-18 5회차): 안내판·요청 줄·도장 밑줄이 세션의 팀(teamFlowOf)을 같이 받는다
    assert "window.BHPostSession.here(s.id, state, k, flow)" in app and "PSS.clerk(kind, sid(), k, PL.teamFlowOf(s))" in app and "flow: s ? PL.teamFlowOf(s) : ''" in app
    assert "PL.seatName(s.state, s.flow)" in home and "PL.hereTitle(" not in home  # 차분 목록은 단계 번호가 아니라 장면이 세운 곳(V2)
    assert "'aria-label': '다음 일 보기'" in home and "덱 카드 ' + items.length" not in home  # 몇 번째는 장면 버튼 한 곳(V3)


_POST_REQ_TEAM_NODE = r"""
const path = require('path');
const P = require(path.join(process.argv[1], 'post-logic.js'));
const it = (n, o) => Object.assign({ number: n, req: 'REQ-' + n, kind: '', spec: false, next: '개발', unsure: false, prs: [] }, o || {});
const D = { state: 'yes', items: [it(2, { spec: true, prs: [{ number: 21, kind: 'work', branch: 'feat/41-x' }, { number: 22, kind: 'spec', branch: 'docs/42-y' }] }),
  it(3, { kind: '설정', next: '설정' }), it(6, { kind: '표준', next: '표준' }), it(5, { unsure: true, next: '' }), it(7), it(8, { req: '', spec: true })],
  issues: { state: 'ok', byIssue: { '40': { dev: 2, main: true }, '41': { dev: 2, main: false }, '42': { dev: 2, main: false }, '43': { dev: 2, main: false },
    '30': { dev: 3, main: true }, '31': { dev: 3, main: false }, '60': { dev: 6, main: true }, '50': { dev: 5, main: true }, '70': { dev: 7, main: false }, '71': { dev: 7, main: true }, '80': { dev: 8, main: true }, '90': { dev: 99, main: true } } } };
const q = (branch, o, d) => P.reqFlowOf(Object.assign({ branch: branch, changedFiles: [] }, o || {}), d === undefined ? D : d);
const out = {
  devMain: q('feat/40-dev-body'), cfg: q('feat/30-cfg'), cfgSub: q('docs/31-cfg-note'), std: q('chore/60-std'),
  subWorkPr: q('feat/41-x'), subSpecPr: q('docs/42-y'), subSrc: q('fix/43-z', { changedFiles: ['src/zsd/a.abap'] }),
  subSpecFile: q('docs/43-z', { changedFiles: ['docs/spec/DEV-002-판매.md'] }), subOtherSpec: q('docs/43-z', { changedFiles: ['docs/spec/DEV-0021-x.md'] }),
  subNothing: q('feat/43-z'), subNoSpec: q('feat/70-spec-draft'), subNoSpecFile: q('docs/70-spec-draft', { changedFiles: ['docs/spec/'] }), ledgerOnly: q('feat/80-x'),
  mainNoSpec: q('feat/71-x'), mainNoSpecSrc: q('feat/71-x', { changedFiles: ['src/zsd/b.abap'] }), mainNoSpecSpec: q('feat/71-x', { changedFiles: ['docs/spec/DEV-007-반품.md'] }),
  unsure: q('feat/50-x'), noItem: q('feat/90-x'), noIssue: q('feat/12-x'), prefixOnly: q('fix/x-y'), main: q('main'),
  issuesUnknown: q('feat/40-x', {}, Object.assign({}, D, { issues: { state: 'unknown', byIssue: {} } })), notProject: q('feat/40-x', {}, { state: 'no' }), noData: q('feat/40-x', {}, null),
};
// 콘솔 플로우 > 요구사항 근거(useReqs 로 받은 폴더 판) > 쓴 플로우 스킬(9회차 ④)
P.useReqs(cwd => cwd === '/p' ? D : null);
out.viaTeam = P.teamFlowOf({ cwd: '/p', branch: 'feat/30-cfg', usedSkills: ['start'] });
out.skillFirst = P.teamFlowOf({ cwd: '/p', branch: 'feat/30-cfg', usedSkills: ['spec', 'start'] });
out.flowFirst = P.teamFlowOf({ cwd: '/p', branch: 'feat/30-cfg', flowId: 'fix' });
out.otherCwd = P.teamFlowOf({ cwd: '/q', branch: 'feat/30-cfg' });
out.station = P.stationOf({ cwd: '/p', branch: 'feat/40-x' }, null);
out.title = P.hereTitle(P.stationOf({ cwd: '/p', branch: 'chore/60-std' }, null), P.teamFlowOf({ cwd: '/p', branch: 'chore/60-std' }));
P.useReqs(null);
out.off = P.teamFlowOf({ cwd: '/p', branch: 'feat/30-cfg' });
console.log(JSON.stringify(out));
"""


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_cozy_teams_terminal_session_sits_in_team_by_requirement_of_branch_issue():
    # 2026-11-18 Cozy Office 7회차(J15 나머지): 플로우 스킬을 안 쓴 터미널 세션은 브랜치 이슈의 DEV 번호 → SRS 다음 단계·Spec·바꾼 파일로 개발·설정·표준(·설계) 팀.
    r = subprocess.run([NODE, "-e", _POST_REQ_TEAM_NODE, str(STATIC)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["devMain"] == "dev" and out["cfg"] == "config" and out["cfgSub"] == "config" and out["std"] == "standard"
    assert out["subWorkPr"] == "dev" and out["subSpecPr"] == "spec" and out["subSrc"] == "dev" and out["subSpecFile"] == "spec"
    assert out["subOtherSpec"] == "" and out["subNothing"] == ""  # Spec 이 main 에 있고 아직 바꾼 게 없는 하위 작업은 개발·Spec 수정 중 어느 것인지 못 가른다
    assert out["subNoSpecFile"] == "spec" and out["mainNoSpecSrc"] == "dev" and out["mainNoSpecSpec"] == "spec"
    # Spec·요구사항이 main 에 없는 본체 이슈와 아직 아무것도 안 바꾼 하위 작업은 spec 스킬이 이어 쓰는지·문서 일인지 못 가른다(리뷰 반영)
    for k in ("subNoSpec", "ledgerOnly", "mainNoSpec", "unsure", "noItem", "noIssue", "prefixOnly", "main", "issuesUnknown", "notProject", "noData", "otherCwd", "off"):
        assert out[k] == "", k  # 근거가 없거나 못 읽으면 팀 없음(브랜치 접두어로 짐작하지 않는다)
    # 9회차 ④: 근거가 쓴 플로우 스킬보다 먼저(spec 을 쓴 뒤 start 로 설정 건을 시작하면 설정 건의 팀)
    assert out["viaTeam"] == "config" and out["skillFirst"] == "config" and out["flowFirst"] == "fix"
    assert out["station"] == 2 and out["title"].startswith("표준화팀")
    # 배선: Cozy Office 에서만 폴더 요구사항 판을 받아 post-logic 에 알린다(Sauce 는 묻지 않는다). smoke 는 post-*.js 를 안 실어 BHPostLogic 을 확인하고 부른다
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    body = app[app.index("function ensureReqs()"):app.index("function onProjectPick(e)")]
    assert "if (!isPostTheme() || !loadedOnce || !window.BHPostLogic) return;" in body and "PL.useReqs(" in body and "PL.SKILL_TEAM_FLOW[k]" not in body and "got.state !== 'unknown'" in body and "'/api/pipeline?cwd='" in body
    assert "ensureReqs();" in app[app.index("function renderSide()"):]


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_cozy_office_design_g1_to_g10(tmp_path):
    """Cozy Office 디자인 다듬기(2026-11-18 6회차, G1~G10). 모양은 Aside 실화면으로 봤고, 여기서는 규칙·문구·자산이 돌아가지 않게 묶는다."""
    css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    # G1: 사람 그림에서 우편 물건(봉투)·검토 담당의 우편 모자띠를 뺐다 — 새로 그리지 않고 그 묶음만 지움. 자르기는 머리부터 허리까지, 어린이 그림은 따로
    for f in (STATIC / "post" / "people").glob("*/*.svg"):
        assert "M-7.6 -5 L0 1 L7.6 -5" not in f.read_text(encoding="utf-8"), f
    for f in (STATIC / "post" / "clerk").glob("*.svg"):
        assert "#4E9C9A" not in f.read_text(encoding="utf-8"), f
    assert ".po-clerk img { position: absolute; left: 50%; top: calc(-1 * calc(var(--s-8) + var(--s-1))); width: 104px;" in css and ".po-clerk.is-ask img { top: calc(-1 * var(--s-6)); }" in css
    assert ".po-av.is-kid img { width: 127px; top: calc(-1 * calc(var(--s-16) + var(--s-4))); }" in css and "(who === 'kid' ? ' is-kid' : '')" in (STATIC / "theme-post.js").read_text(encoding="utf-8")
    # G2: 좁은 폭 위쪽 줄은 화면마다 같은 자리(프로젝트 + 테마 / 한도 · 판 · 알림)
    assert "#app > .top > .ptop-proj { flex: 1 1 100%; }" in css and "#app > .top > .ptop-gear { margin-left: auto; }" in css and ".ptop-gear { order" not in css  # 순서는 DOM 그대로(Tab 순서), 톱니가 이 줄 끝(R8)
    # G3: 요청 수와 시각은 한 묶음, 좁은 폭 카드 머리는 격자(열기는 둘째 줄)
    assert ".po-dc-h { display: grid; grid-template-columns: auto auto auto minmax(0, 1fr) auto; }" in css and ".po-dc-wait + .po-dc-wait" not in css
    # G4: 단계 칸은 짧은 이름(전체 이름은 title), 칸은 열 맞춘 격자
    assert "PL.infoRow(PL.teamCells(PL.plainCells(cells, s, window.BHLogic), s, PL.stationOf(s, window.BHLogic)), cs ? window.BHLogic.stepShort(cs) : '')" in app and ".po-info { display: grid; grid-template-columns: repeat(auto-fill, minmax(96px, 1fr));" in css
    # G5·G6: 처음 화면 세 단계는 좁은 폭에서 한 줄씩, 폴더 이름은 두 줄까지
    assert ".num3 { grid-template-columns: minmax(0, 1fr); gap: var(--s-2); }" in css and ".folder-opt.proj .pn b { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2;" in css
    # G7: 처리 알림 실패 줄만 실패색
    assert ".light .note-accent.is-err" in css and "function noteCls(t)" in (STATIC / "flow-ui.js").read_text(encoding="utf-8")
    chat = [{"t": 1, "role": "block", "text": "그냥 git push 는 쓸 수 없어.\n다음: 올리기 단계로 푸시해.", "hook": "pre-bash-git-guard", "kind": "blocked", "fix": "올리기 단계로 푸시해."}]
    s = _session("s1", chat=chat, canSend=True)
    got = _smoke(tmp_path, "s/s1", [s], extra={"__status": {"POST /api/sessions/s1/messages": 500}, "POST /api/sessions/s1/messages": {"error": "세션이 응답하지 않아"}}, actions=[{"click": "[data-block-send]"}])
    assert "보내지 못했어요: 세션이 응답하지 않아" in got["text"] and "<p.note-accent.is-err" in got["dump"], got["dump"][-800:]
    ok = _smoke(tmp_path, "s/s1", [s], extra={"POST /api/sessions/s1/messages": {}}, actions=[{"click": "[data-block-send]"}])
    assert "이 작업에 전달했어" in ok["text"] and "is-err" not in ok["dump"]
    # G8: Post 는 요약 결과를 누른 자리(기억 칸·기억 배너) 아래에
    assert "compactButton(s, 'pill line sm', 'panel'), compactSay(s, 'panel')" in app and "compactSay(s, 'banner')" in app and "(from === 'banner' && !compactErr)" in app
    assert ".banner.mem > [data-compact-note] { flex: 1 1 100%;" in css and "note === COPY_FAIL ? ' is-err' : ''" in app
    assert "title: c.id === 'step' && full && full !== c.value ? full : c.title || null" in app and "var full = cs ? String(cs.name || '') : ''" in app
    # G9: 도장이 남은 카드 문구는 찍힌 도장 글자로, 한도 풀리는 시각은 도장 밑줄과 같은 MM.DD
    out = json.loads(subprocess.run([NODE, "-e", """
      const P = require(process.argv[1]), N = require(process.argv[2]);
      console.log(JSON.stringify({ a: P.stampedLine('allow'), d: P.stampedLine('deny'), q: P.stampedLine('answer'),
        w1: N.whenShort('11월 21일 09:00'), w2: N.whenShort('09:00'), w3: N.whenShort('1월 3일 23:05') }));
    """, str(STATIC / "post-logic.js"), str(STATIC / "notice-logic.js")], capture_output=True, text=True, encoding="utf-8", check=True).stdout)
    assert out == {"a": "방금 승인했어요, 보냄 도장을 찍었어요", "d": "방금 돌려보냈어요, 반송 도장을 찍었어요", "q": "방금 답했어요, 접수 도장을 찍었어요",
                   "w1": "11.21 09:00", "w2": "09:00", "w3": "01.03 23:05"}
    assert "방금 답했어 — 처리됐어" not in (STATIC / "post-home.js").read_text(encoding="utf-8") and "decision: stamps[rid].decision" in app
    # G10: 세션 없을 때 새 소식도 단으로, 점검 탭 빈 칸은 간격을 먹지 않는다
    assert ".po-rest > .wn-slot .wn-list { display: block; column-width: 300px;" in css and ".po-ipanel > [data-r]:empty { display: none; }" in css


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_cozy_office_judge_j6_to_j14():
    """Cozy Office 8회차: 판정 대기 J6~J14 중 고친 것(진행 기록 docs/status/2026-11-18-cozy-office-judge.md)."""
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    ui = (STATIC / "flow-ui.js").read_text(encoding="utf-8")
    css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    pipe = (STATIC / "post-pipeline.js").read_text(encoding="utf-8")
    home = (STATIC / "post-home.js").read_text(encoding="utf-8")
    # J6: 고른 프로젝트 밖 세션을 주소로 열면 그 세션 한 줄만 목록·고리 맨 앞에(다른 프로젝트 표, 걸러보기 숫자에는 안 셈). 보는 프로젝트는 그대로
    assert "function postGuest(rows)" in app and "'다른 프로젝트' + (f ? ' · ' + f.name : '')" in app
    assert "var states = rows.map(function (s) { return PL.stateOf(s, L); }), cnt = PL.filterCounts(states)" in app and "if (guest) { rows = [guest.s].concat(rows);" in app
    assert "guest = postGuest(rows);" in app and "setProject(" not in app.split("function postGuest(rows)")[1].split("function postSideList")[0]
    # J7: 좁은 화면 고리는 한 줄 + 옆으로 밀기, 지금 고리는 줄 안으로
    assert ":root[data-theme=\"post\"] .side .rail { flex-wrap: nowrap; overflow-x: auto;" in css
    assert "var list = rail || sideEl.querySelector('.po-slist .nav-list')" in app and "rail.scrollLeft += rr.left - lr.left" in app
    # J9: 대화에는 PR 메모 한 줄(검사 탭으로), 카드 전체는 검사 탭에만
    assert "post ? prMemo(s) : ui.prCard(s)" in app and "'검사 탭에서 보기'" in app and "regions.pickInsp = function (i)" in app
    assert "'q prcard po-prmemo' + (failed ? ' blocked' : unsure ? ' unsure' : '')" in app  # 표시 약속 칸(syncLegend)이 그대로 뜬다
    # J10: Cozy Office 답을 기다리는 일는 덱과 같은 순서(세션이 오래 기다린 순, 같으면 원래 순서)
    assert "if (isPostTheme()) todo = todo.map(function (x, i) { return [x, i]; }).sort(" in app
    # 덱은 장면과 같은 순서(가장 오래 기다린 사람부터, 막힘·확인 못 함도 섞어)이고 알림도 그 순서다(요약 정리)
    assert "return PL.byWait(live).map(function (r) { return r.it; }).concat(left);" in home
    assert "if (isPostTheme() && window.BHPostLogic) asks = window.BHPostLogic.byWait(asks);" in app
    # J11: 판정 전 폴더 알림은 판정 뒤(최대 5초), 터미널로 넘어간 요청 수·팀 기록은 고른 프로젝트, 파이프라인은 지금 폴더 결과만, 빈 홈은 고른 프로젝트
    assert "function repoPending(s)" in app and "flushNotify(false); if (notifyHeld.length) ensureRepos();" in app and "NOTIFY_HOLD_MS = 5000" in app
    assert "      ensureRepos();  // 새 폴더 판정을 바로 받으러 간다" in app  # 숨은 탭은 그리기가 돌지 않아 scheduleSide 로는 판정을 못 받는다(리뷰)
    assert "padding: var(--s-1) var(--s-1) var(--s-2); }  /* 안쪽 여백" in css and "UI.Loading({ inline: true, text: '불러오는 중이에요' })); tbTile.className = 'tile2'; }" in ui
    assert "scopedSessions().forEach(function (s) {  // Post 는 고른 프로젝트의 세션만(J11)" in app
    assert "troubleScope: troubleScope" in app and "if (!repos.tried) return 'wait';" in app
    assert "kit.qs({ limit: 1, status: 'open', project: ok.slug })" in ui and "if (stats.refresh) stats.refresh();" in home
    assert "res = st.results ? st.results.filter(function (r) { return want.indexOf(r.cwd) >= 0; }) : null;" in pipe
    assert "var chosen = kit.projectPath ? kit.projectPath() : '';" in ui
    # J12: 브라우저를 닫아 둔 사이 터미널로 넘어간 요청도 다시 열면 알린다(Cozy Office)
    assert "SEEN_KEY = 'bh-post-seen'" in app and "readSeen(); setConn('ok');" in app and "(handoffInfo.closed ? '콘솔을 닫아 둔 동안' : '콘솔 연결이 끊긴 동안')" in app
    # J14: 본문 밖 초점(테마 단추·건너뛰기)이 테마 전환으로 떨어지면 같은 단추나 본문 제목으로, 고른 문서의 세션은 12개 밖이어도 모은다
    assert "function themeRefocus(was)" in app and "if (a && a !== document.body) return;" in app
    assert "var pin = isPost() && st.picked && st.picked.session ? st.picked.session.id : '';" in ui
    # J13: 코드 폴더는 서버 값(workPrefix)을 따른다
    out = json.loads(subprocess.run([NODE, "-e", """
      const P = require(process.argv[1]);
      const it = { number: 2, req: 'REQ-002', kind: '', spec: false, next: '개발', unsure: false, prs: [] };
      const d = (wp) => Object.assign({ state: 'yes', items: [it], issues: { state: 'ok', byIssue: { '41': { dev: 2, main: false } } } }, wp ? { workPrefix: wp } : {});
      const s = (f) => ({ branch: 'feat/41-x', changedFiles: [f] });
      console.log(JSON.stringify([P.reqFlowOf(s('src/a.abap'), d()), P.reqFlowOf(s('app/a.abap'), d()), P.reqFlowOf(s('app/a.abap'), d('app/')), P.reqFlowOf(s('src/a.abap'), d('app/'))]));
    """, str(STATIC / "post-logic.js")], capture_output=True, text=True, encoding="utf-8", check=True).stdout)
    assert out == ["dev", "", "dev", ""]


_POST_TEAMS3_NODE = r"""
const path = require('path');
const P = require(path.join(process.argv[1], 'post-logic.js')), PP = require(path.join(process.argv[1], 'post-pipeline.js'));
const it = (n, o) => Object.assign({ number: n, req: 'REQ-00' + n, dev: 'DEV-00' + n, kind: '', spec: false, next: '개발', unsure: false, prs: [] }, o || {});
const D = { state: 'yes', items: [it(2, { spec: true }), it(3, { kind: '설정', next: '설정' }), it(6, { kind: '표준', next: '표준' }), it(7), it(5, { unsure: true, next: '' })],
  issues: { state: 'ok', byIssue: { '40': { dev: 2, main: true }, '44': { dev: 2, main: false }, '30': { dev: 3, main: true }, '31': { dev: 3, main: false }, '60': { dev: 6, main: true },
    '70': { dev: 7, main: false }, '50': { dev: 5, main: true }, '90': { dev: 99, main: true } } } };
P.useReqs(cwd => cwd === '/p' ? D : null);
const S = (branch, o) => Object.assign({ cwd: '/p', branch: branch, changedFiles: [] }, o || {});
const out = {
  // ④ 순서: 콘솔 플로우 > 이슈·요구사항 근거 > 쓴 플로우 스킬
  flowFirst: P.teamFlowOf(S('chore/30-x', { flowId: 'fix', currentSkill: 'srs' })),
  reqOverSkill: P.teamFlowOf(S('chore/31-x', { currentSkill: 'srs', usedSkills: ['srs'] })),
  skillWhenNoBasis: P.teamFlowOf(S('docs/13-srs', { usedSkills: ['srs', 'deliver'] })),
  // C: 플로우 스킬 뒤에 start 를 쓰면(새 일) 앞 플로우 스킬은 팀을 정하지 않는다. 지금 쓰는 플로우 스킬은 늘 정한다
  cStart: P.teamFlowOf(S('fix/12-x', { usedSkills: ['srs', 'start'] })), cStartDeliver: P.teamFlowOf(S('fix/12-x', { usedSkills: ['srs', 'start', 'deliver'] })),
  cAgain: P.teamFlowOf(S('fix/12-x', { usedSkills: ['start', 'srs'] })), cNow: P.teamFlowOf(S('fix/12-x', { currentSkill: 'spec', usedSkills: ['spec', 'start'] })),
  // B: 다른 플러그인 스킬 이름(foo:spec)은 서버가 그대로 남기니 플로우 스킬이 아니다
  foreign: P.teamFlowOf(S('docs/13-x', { usedSkills: ['foo:spec'] })),
  // ③ 커밋 뒤 푸시 전: changedFiles 가 비어도 branchTouch 로
  commitCode: P.teamFlowOf(S('feat/44-x', { branchTouch: { code: true, specs: [] } })), commitSpec: P.teamFlowOf(S('docs/70-x', { branchTouch: { code: false, specs: [7] } })),
  commitOtherSpec: P.teamFlowOf(S('docs/70-x', { branchTouch: { code: false, specs: [8] } })), commitNone: P.teamFlowOf(S('feat/44-x', { branchTouch: null })),
  // ① 근거와 번호
  basisCfg: P.teamBasisOf(S('chore/30-x')), basisNoTeam: P.teamBasisOf(S('feat/50-x')), basisNoItem: P.teamBasisOf(S('feat/90-x')), basisSkill: P.teamBasisOf(S('docs/13-x', { usedSkills: ['srs'] })),
  cellsCfg: P.infoRow(P.teamCells([{ id: 'step', label: '단계', value: '정해진 플로우 없음' }, { id: 'issue', label: '작업 기록', value: '이슈 #30' }], S('chore/30-x'), 2), ''),
  cellsSkill: P.infoRow(P.teamCells([{ id: 'step', label: '단계', value: '정해진 플로우 없음' }], S('docs/13-x', { usedSkills: ['srs'] }), 0), ''),
  cellsNone: P.infoRow(P.teamCells([{ id: 'step', label: '단계', value: '정해진 플로우 없음' }], S('feat/50-x'), 2), ''),
  cellsHas: P.teamCells([{ id: 'step', label: '단계', value: '정해진 플로우 없음' }, { id: 'req', label: '요구사항', value: 'REQ-009' }], S('chore/30-x'), 2).filter(c => c.id === 'req').map(c => c.value),
  cellsFlow: P.teamCells([{ id: 'step', label: '단계', value: '2 / 4 구현' }], S('chore/30-x', { flowId: 'dev' }), 2),
  cellsFlowHas: P.teamCells([{ id: 'step', label: '단계', value: '2 / 4 구현' }, { id: 'req', label: '요구사항', value: 'REQ-009' }], S('chore/30-x', { flowId: 'dev' }), 2).filter(c => c.id === 'req').map(c => c.value),
  cellsFlowNone: P.teamCells([{ id: 'step', label: '단계', value: '2 / 4 구현' }], S('feat/88-x', { flowId: 'dev' }), 2),
  // ② 단계 이름
  here: [P.hereTitle(2, 'config'), P.hereTitle(2, 'standard'), P.hereTitle(2, 'fix'), P.hereTitle(2, 'dev'), P.hereTitle(1, 'spec'), P.hereTitle(3, 'config'), P.hereTitle(2, '')],
  // D: 장면에서 팀 자리에 앉는 상태
  desk: ['turn', 'blocked', 'unk', 'run', 'wait', 'done', 'idle'].map(P.atDesk),
  // E: 파이프라인 칸 — Spec 쓰는 세션은 팀 판정으로, 브랜치 이슈의 DEV 번호로도 붙는다
  laneSkill: PP.laneOf(it(7), [{ usedSkills: ['spec'] }], P), laneOld: PP.laneOf(it(7), [{ usedSkills: ['spec'] }]),
  laneBasis: PP.board([it(7)], [S('docs/70-x', { changedFiles: ['docs/spec/DEV-007-반품.md'] })], { reqIds: () => [] }, Object.assign({}, P, { stateOf: () => 'run' }))[1].map(c => c.item.number),
};
console.log(JSON.stringify(out));
"""


@pytest.mark.skipif(not NODE, reason="node 없음")
def test_cozy_teams3_order_basis_stage_desk_and_lane():
    # 2026-11-19 사용자 판정(Cozy Office 9회차): 7회차 본 것 ①~④ + 4회차 판정 대기 B·C·D·E. 진행 기록 docs/status/2026-11-19-cozy-office-teams3.md
    r = subprocess.run([NODE, "-e", _POST_TEAMS3_NODE, str(STATIC)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["flowFirst"] == "fix" and out["reqOverSkill"] == "config" and out["skillWhenNoBasis"] == "srs"
    assert out["cStart"] == "" and out["cStartDeliver"] == "" and out["cAgain"] == "srs" and out["cNow"] == "spec"
    assert out["foreign"] == ""
    assert out["commitCode"] == "dev" and out["commitSpec"] == "spec" and out["commitOtherSpec"] == "" and out["commitNone"] == ""
    assert out["basisCfg"] == {"flow": "config", "by": "req", "issue": "30", "devNo": 3, "dev": "DEV-003", "req": "REQ-003"}
    assert out["basisNoTeam"]["flow"] == "" and out["basisNoTeam"]["dev"] == "DEV-005"  # 팀은 못 정해도 이슈가 가리키는 번호는 사실
    assert out["basisNoItem"] == {"flow": "", "by": "", "issue": "90", "devNo": 99, "dev": "DEV-099", "req": ""}
    assert out["basisSkill"]["flow"] == "srs" and out["basisSkill"]["by"] == "skill" and out["basisSkill"]["skill"] == "srs"
    cells = {c["id"]: c for c in out["cellsCfg"]}
    assert cells["step"]["value"] == "설정" and "브랜치 이슈 #30 의 DEV-003" in cells["step"]["title"] and "기능컨설팅팀" in cells["step"]["title"]
    assert cells["req"]["value"] == "REQ-003" and cells["dev"]["value"] == "DEV-003" and cells["issue"]["value"] == "이슈 #30"
    skill = {c["id"]: c for c in out["cellsSkill"]}
    assert skill["step"]["value"] == "요구사항" and "/harness:srs" in skill["step"]["title"] and skill["dev"]["value"] == "–"
    none = {c["id"]: c for c in out["cellsNone"]}
    assert none["step"]["value"] == "정해진 플로우 없음" and none["dev"]["value"] == "DEV-005"
    assert out["cellsHas"] == ["REQ-009"]  # 이미 있는 칸(다음 플로우 번호)은 덮지도 겹치지도 않는다
    # 콘솔 플로우 세션: 단계 칸은 그대로, 번호 칸은 브랜치 이슈가 가리키는 요구사항으로 채운다(데이터를 채운 점검 S2 — 전에는 「–」)
    assert out["cellsFlow"] == [{"id": "step", "label": "단계", "value": "2 / 4 구현"}, {"id": "req", "label": "요구사항", "tone": "", "value": "REQ-003"},
                                {"id": "dev", "label": "개발 번호", "tone": "", "value": "DEV-003"}]
    assert out["cellsFlowHas"] == ["REQ-009"] and out["cellsFlowNone"] == [{"id": "step", "label": "단계", "value": "2 / 4 구현"}]  # 플로우가 준 번호는 그대로 · 근거 없으면 안 지어낸다
    assert out["here"] == ["기능컨설팅팀 · 설정", "표준화팀 · 표준", "유지보수팀 · 수정", "개발팀 · 개발", "설계팀 · 개발 Spec", "리뷰 룸 · 검토", "팀 없음"]
    assert out["desk"] == [True, True, True, True, False, False, False]
    assert out["laneSkill"] == 1 and out["laneOld"] == 0 and out["laneBasis"] == [7]
    # 장면 번들(외부 빌드본)이 사람을 세우는 규칙과 atDesk 가 같다: wait → 리뷰 룸, done → 완료, idle → 카페(rest), 그 밖 → 팀 자리
    bundle = (STATIC / "post" / "office" / "office-post.js").read_text(encoding="utf-8")
    # 디오라마 번들(계약 version 2)의 자리 규칙(ai-office-iso src/diorama/seating.ts placeOf). 축약 변수 이름은 빌드마다 달라질 수 있어 모양으로 본다
    assert re.search(r'if\((\w+)\.state==="wait"\)return"review";if\(\1\.state==="done"\)return"done";if\(\1\.state==="idle"\)return"rest"', bundle)
    home = (STATIC / "post-home.js").read_text(encoding="utf-8")
    body = home[home.index("function paintTeams()"):home.index("function draw()")]
    assert "PL.atDesk(s.state)" in body and "카페·리뷰 룸·완료에 " in body
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "PL.teamCells(PL.plainCells(cells, s, window.BHLogic), s, PL.stationOf(s, window.BHLogic))" in app
    body = app[app.index("function ensureReqs()"):app.index("function onProjectPick(e)")]
    assert "key = cwd + '|' + br" in body and "reqs.at[key] = got && got.loading" in body and "reqs.br" not in body  # 같은 폴더에 브랜치가 다른 세션이 있어도 번갈아 묻지 않게(리뷰 반영)


def test_cozy_summary_one_place():
    # 요약 정리(2026-11-19, docs/status/2026-11-19-cozy-office-summary.md): 같은 정보는 한 화면에서 한 자리에만.
    home = (STATIC / "post-home.js").read_text(encoding="utf-8")
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    # 세션 수는 장면 머리, 상태별 수는 장면 아래 정리 줄(범례 겸용, 장면과 같은 목록·같은 상태 판정). 일곱 상태를 다 세어 더하면 장면 머리 수다
    assert "var SUM = ['turn', 'blocked', 'unk', 'run', 'wait', 'done', 'idle'];" in home
    body = home[home.index("function paintSum()"):home.index("function noMemo()")]
    assert "kit.sceneList().forEach(function (s) { n[s.state] = (n[s.state] || 0) + 1; });" in body and "'data-sum': k" in body and "PS.LABEL[k]" in body
    assert "sceneSub.textContent = kit.sceneList().length + '개';" in home and "stageFrame, calmList, sumRow, teamRow);" in home  # 차분 목록 아래에도 같은 줄
    # 같은 수를 되풀이하던 자리는 없다: 인사 문장 · 덱 머리 숫자 · 숫자 카드 줄 · 「세션 목록 N개」
    for gone in ("po-lede", "네 답을 기다리는 일이 ' +", "따로 셈", "tiles2 po-tiles", "'세션 목록 ' + list.length", "L.counts(", "stats.prTile", "stats.weekTile", "po-legend"):
        assert gone not in home, gone
    assert ".po-lede" not in css and ".po-legend" not in css and ".nb-more" not in css
    # 숫자 카드 줄에만 있던 정보는 자리를 옮겼다: 이번 주 산출물 → 최근 산출물 칸, 팀 기록 → 아래 칸들 옆
    assert "HK.recentCard(recentBody, showWeek);" in home and "recentBody.appendChild" in home and "'이번 주에 고객 양식으로 ' + n + '개 내보냈어요'" in home and "h('div', { class: 'po-tiles po-tb' }, stats.tbTile)" in home  # 「보기」 단추가 다시 그리는 칸 밖에 남는다
    assert "fixBox, recent, prSlot, tbSlot, slots.whatsSlot" in home
    assert "'끝난 세션 ' + ended + '개도 같이 보여요'" in home  # 세션 목록이 장면 머리 수보다 긴 까닭만 말한다
    # 왼쪽 메뉴 「오늘」 은 숫자 없는 점(오늘 화면에서는 없음), 뜻은 aria-label·title 글로. 알림 수는 알림 단추 한 곳, 말풍선에 +N 없음
    rail = app[app.index("function renderPostRail(d)"):app.index("function syncPostFrame(d)")]
    assert "nm !== 'home' && (d.todo.length || (d.blocked || []).length) ? '내 차례가 있어요' : ''" in rail
    assert "'aria-label': note ? label + ' · ' + note : null, title: note || null" in rail and "text: String(badge)" not in app
    host = app[app.index("function noticeHost()"):app.index("function limitEl()")]
    assert "nb-more" not in host and "'data-count': post ? (n > 99 ? '99+' : String(n)) : null" in host
    # 세션 화면 안내판은 앉은 곳만(상태 한 줄은 머리 상태 표시가 말한다), 팀 기록 머리 문장은 Post 에서 안 풀린 수를 되풀이하지 않는다
    sess = (STATIC / "post-session.js").read_text(encoding="utf-8")
    assert "PL.hereTitle(k, flow, state)" in sess and "PL.hereLine(state)));" not in sess
    assert "(isPostNow() ? '' : ' · 아직 안 풀린 것 ' + st.open)" in (STATIC / "trouble.js").read_text(encoding="utf-8")
    # 작은 창(번들, 사용자 2026-11-19): 옆 목록 없이 큰 장면과 똑같이 — 버튼 넷 + 「여기로 돌려놓기」, 확대 · 축소(Ctrl/Cmd+휠 · 핀치)
    bundle = (STATIC / "post" / "office" / "office-post.js").read_text(encoding="utf-8")
    for gone in ("지금은 내 차례가 없어요.", "지금은 일하는 사람이 없어요."):
        assert gone not in bundle, gone
    assert "여기로 돌려놓기" in bundle and "ctrlKey" in bundle and "metaKey" in bundle and "passive:!1" in bundle.replace(" ", "")
    assert "답을 기다리는 일" not in bundle


def test_cozy_ask_order_is_one_rule(tmp_path):
    # 내 차례의 순서는 한 함수(post-logic.js byWait)다: 덱 · 알림이 이것을 쓰고, 장면 번들의 group(list, 'ask') 과 같은 결과를 낸다
    # (t 오름차순 — 모르면 맨 뒤, 같으면 장면 목록 순서, 그래도 같으면 받은 순서). 막힘 · 확인 못 함도 답을 기다리는 일와 섞인다.
    script = tmp_path / "bywait.js"
    script.write_text("""
const assert = require('assert');
const P = require(process.argv[2]);
// 번들 규칙을 그대로 옮긴 것(ai-office-iso src/office-post.ts group · src/diorama/seating.ts timeOf)
const timeOf = (s) => (typeof s.t === 'number' ? s.t : s.t ? Date.parse(s.t) || Infinity : Infinity);
const group = (list) => list.map((s, i) => ({ s, i })).sort((a, b) => timeOf(a.s) - timeOf(b.s) || a.i - b.i).map(({ s }) => s.id);
const scene = [  // 장면 목록 순서(seat = 여기서 몇 번째)
  { id: 'q-new', t: 500 }, { id: 'blk-old', t: 100 }, { id: 'tie-b', t: 300 }, { id: 'unk', t: 200 }, { id: 'tie-a', t: 300 },
  { id: 'none-1' }, { id: 'iso', t: '1970-01-01T00:00:00.150Z' }, { id: 'none-2', t: null }, { id: 'zero', t: 0 }];
const want = group(scene);
assert.deepStrictEqual(want, ['zero', 'blk-old', 'iso', 'unk', 'tie-b', 'tie-a', 'q-new', 'none-1', 'none-2']);  // 숫자 0 은 숫자다(번들과 같다). 값이 없으면 맨 뒤
const rows = scene.map((s, i) => ({ t: s.t, seat: i, id: s.id }));
// 받은 순서가 달라도(덱: 답을 기다리는 일 다음 막힘, 알림: 요청마다) 결과는 장면 순서와 같다
for (const order of [rows, rows.slice().reverse(), [rows[4], rows[2], rows[8], rows[0], rows[7], rows[1], rows[5], rows[3], rows[6]]]) {
  assert.deepStrictEqual(P.byWait(order).map((r) => r.id), want);
}
// 한 세션의 요청 여럿(같은 t · 같은 seat)은 받은 순서 그대로
assert.deepStrictEqual(P.byWait([{ t: 5, seat: 1, id: 'r1' }, { t: 5, seat: 1, id: 'r2' }, { t: 1, seat: 9, id: 'x' }]).map((r) => r.id), ['x', 'r1', 'r2']);
assert.deepStrictEqual(P.byWait([]), []);
const src = [{ t: 2, seat: 0 }, { t: 1, seat: 1 }]; P.byWait(src); assert.strictEqual(src[0].t, 2);  // 받은 배열은 안 바꾼다
console.log('ok');
""", encoding="utf-8")
    out = subprocess.run(["node", str(script), str(STATIC / "post-logic.js")], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0 and out.stdout.strip() == "ok", out.stderr
    home = (STATIC / "post-home.js").read_text(encoding="utf-8")
    # 도장만 남은 카드(이미 처리됨)는 순서에 넣지 않고 끝에: 맨 위 카드는 늘 장면이 스스로 고르는 사람
    assert "left = all.filter(function (it) { return it.kind === 'turn' && !it.n; });" in home


# ---- #1087 병합 의도 대조 2회차: 병합에서 빠지거나 두 쪽 고침이 겹쳐 깨졌던 자리 ----


def _post_css() -> str:
    return (STATIC / "theme-post.css").read_text(encoding="utf-8")


def test_post_brief_placeholder_rule_is_valid_after_merge():
    css = _post_css()
    # 병합이 `#brief: :placeholder` 로 깨뜨려 규칙 전체가 버려졌다. 선택자 안 「: :」 는 어디에도 없어야 한다
    assert ':root[data-theme="post"] .po-launch #brief::placeholder { color: var(--c-neutral-fg-muted); }' in css
    assert ": :" not in css


def test_post_n3_steps_grid_stays_in_narrow_container():
    css = _post_css()
    start = css.index('@container shell (max-width: 768px) {  /* 처음 화면 "이렇게 써" 세 단계')
    block = css[start:css.index("\n}", start)]
    assert ':root[data-theme="post"] .n3 { display: grid; grid-template-columns: 20px minmax(0, 1fr);' in block  # main 의 좁은 폭 격자(병합에서 빠졌다)


def test_post_settings_box_keeps_main_layout():
    css = _post_css()
    # 우리 쪽 `.more` 일괄 여백이 설정 화면 접기 칸만 16px 밀었다(사용자 의도: 설정 화면은 main 이 고친 것)
    assert ':root[data-theme="post"]:root[data-theme="post"] .setbox .more { padding-left: 0; padding-right: 0; }' in css
    # v3 고르기 블록이 main 의 설정 부품(라디오 · 테마 카드 · 토글 줄)을 덮지 않는다(토글 줄 상자 · 고른 칸 600 이 겹쳐 생겼다)
    assert not re.search(r'^:root\[data-theme="post"\](?:\[data-mode="dark"\])?:root\[data-theme="post"\](?:\[data-mode="dark"\])? \.(?:radio|swrow|theme-card)\b', css, re.M)


def test_post_notice_line_text_has_no_underline():
    css = _post_css()
    # v4 5절: 알림 줄의 내용 글에는 밑줄을 두지 않는다
    assert not re.search(r'\.nb-line[^{}]*\{[^}]*text-decoration:\s*underline', css)


def test_post_deck_collapsed_card_opens_by_row_not_button():
    home = (STATIC / "post-home.js").read_text(encoding="utf-8")
    blk = home[home.index("var hd = h('div', { class: 'po-dc-h' }"):home.index("deckSlot.appendChild")]
    # main 8c8aa89(사용자 2026-11-19): 접힌 카드는 「열기」 단추 대신 줄 전체를 누른다(Enter · Space 도)
    assert "role: 'button'" in blk and "onKeydown" in blk and "pickTop(it.id)" in blk
    assert "'열기'" not in blk and "UI.Button" not in blk


# ---------------------------------------------------------------- 2026-11-28 studio 최종 검사(규칙 3 · 6 · 12, 쓰지 않게 된 v5 토큰)
def _between(text: str, start: str, end: str) -> str:
    return text[text.index(start):text.index(end)]


def _css_rule(css: str, selector: str) -> str:
    i = css.index(selector)
    return css[i:css.index("}", i) + 1]


def test_final_check_header_gear_is_icon_button():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    ui = (STATIC / "ui.js").read_text(encoding="utf-8")
    head = _between(app, "function renderPostHead", "function renderPostRail")
    assert "IconButton({ icon: 'gear', label: '설정', size: 40, legacy: 'ptop-gear', href: '/settings'" in head
    assert "link('/settings', { class: 'ptop-gear" not in head
    rail = _between(app, "function renderPostRail(d)", "function syncPostFrame(d)")
    assert "'/settings'" not in rail and "prail-sp" not in rail
    meanings = ui[ui.index("var ICON_MEANINGS = {"):].split("};", 1)[0]
    assert "settings:" not in meanings and "gear: ['설정 열기', '설정']" in meanings
    body = _between(ui, "function iconButton", "/* ---------- 배치")
    assert "o.href ? h('a'" in body


def test_final_check_office_scene_button_40():
    office = (STATIC / "post" / "office" / "office-post.js").read_text(encoding="utf-8")
    assert "height: 38px" not in office
    assert "height: 40px" in _css_rule(office, ".bh-office .of-btn {")
    assert "height: 40px" in _css_rule(office, ".bh-office.is-narrow .of-btn {")


def test_final_check_unused_v5_tokens_gone():
    tokens = (STATIC / "tokens.css").read_text(encoding="utf-8")
    assert "--ask-hover" not in tokens and "--warn-hover" not in tokens and "--warn-band-ink" not in tokens


def test_final_check_usage_word_memory():
    home = (STATIC / "post-home.js").read_text(encoding="utf-8")
    js = (STATIC / "theme-post.js").read_text(encoding="utf-8")
    assert "PS.ctx(m)" in home  # 사용량 표시는 theme-post.js 의 링 하나가 그린다(R-RING-1)
    assert "'기억 ' + m.pct + '%'" in js and "'컨텍스트 ' + m.text" not in home


def test_post_status_icons_are_drawn_shapes_from_one_table():
    """studio 디자인 3 R13 · R25: 상태 표시는 글자 기호(✓ ✕ ? !)가 아니라 한 표(post-logic.js ICON)의 그린 모양이고, 범례 · 세션 목록 · 머리 줄 · 단계 표 · 파이프라인이 같은 배지 함수를 쓴다."""
    out = json.loads(subprocess.run(["node", "-e", r"""
const P = require(process.argv[1]);
const kinds = ['turn', 'blocked', 'unk', 'run', 'wait', 'done', 'idle', 'skipped'];
console.log(JSON.stringify({
  icon: kinds.map(k => P.iconOf(k, null)), warn: P.iconOf('turn', 'warn'), err: P.iconOf('turn', 'err'),
  glyph: kinds.map(k => P.glyphOf(k, null)), warnGlyph: P.glyphOf('turn', 'warn'), shapes: Object.keys(P.ICON).sort(), legacy: P.GLYPH,
}));
""", str(STATIC / "post-logic.js")], capture_output=True, text=True, encoding="utf-8", check=True).stdout)
    assert out["icon"] == ["turn", "blocked", "unk", "run", "", "done", "", "skipped"]
    assert out["shapes"] == ["blocked", "done", "run", "skipped", "turn", "unk"]
    assert out["err"] == "blocked" and out["warn"] == ""  # 오류 쪽 내 차례는 막힘과 같은 그림, 경고 쪽은 그림이 정해지지 않아 ⚠ 글자 그대로
    assert out["glyph"] == ["", "", "", "", "…", "", "", ""] and out["warnGlyph"] == "⚠︎"  # 승인 기다림 … · 쉬는 중(기호 없음)은 지금 모양
    assert out["legacy"] == {"turn": "!", "blocked": "✕", "unk": "?", "done": "✓", "wait": "…"}  # 옛 라인아트 장면의 사람 표지(theme-post.js drawPeople)는 범위 밖이라 글자 그대로
    js = (STATIC / "theme-post.js").read_text(encoding="utf-8")
    assert "PL.ICON[ic].forEach" in js and "badge: badge, ctx: ctx }" in js
    home = (STATIC / "post-home.js").read_text(encoding="utf-8")
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "function stMark(kind, tone) { return PS.badge(kind, tone || null); }" in home
    assert "PS.badge(state, state === 'turn' ? turnTone(s) || null : null)" in app and "window.BHPostScene.badge(stt," in app and "window.BHPostScene.badge(kind, open && !isQ ? 'warn' : null)" in app
    assert "window.BHPostScene.badge(g, pl ? null : tone)" in (STATIC / "post-pipeline.js").read_text(encoding="utf-8")
    assert "window.BHPostScene.badge(kind)" in (STATIC / "flow-ui.js").read_text(encoding="utf-8")
    for f in ("post-home.js", "app.js", "post-pipeline.js", "flow-ui.js"):
        assert "glyphOf(" not in (STATIC / f).read_text(encoding="utf-8"), f
    # 단계 표: 칸마다 아이콘 하나, 지금 칸은 세션이 막힘 · 확인 못 함이면 그 아이콘(색 바탕 없음)이고 읽기 이름에 붙는다(R15). 도장 · 가로줄은 없다
    assert "var KYUL_NOW = { unk: ['unk', 'unk', ' · 확인 못 함'], blocked: ['is-blocked', 'blocked', ' · 막힘'] };" in home and "kyul(x.steps, st)" in home
    css = (STATIC / "theme-post.css").read_text(encoding="utf-8")
    assert "grid-template-rows: 18px 28px;" in css and ".po-kyul .now, :root[data-theme=\"post\"] .po-kyul .now small { background: var(--pri-soft); }" in css
    assert "em::after" not in css.split(".po-kyul", 1)[1].split("/* 상태 칩", 1)[0]
    assert "붉은 도장" not in home
    # 「세션 목록」 줄은 4열 격자(R14): 아바타 28px · 글 · 단계 표 · 상태 칸 100px
    assert ".po-mine .po-ssa { display: grid; grid-template-columns: 28px minmax(0, 1fr) auto 100px; column-gap: var(--s-3); align-items: center; }" in css


def test_post_memo_does_not_jitter_with_head_motion(tmp_path):
    """사무실 장면 메모(말풍선)가 머리 동작에 떨리지 않는다. 사용자 녹화 `흔들림.mov`(60fps): 사람을 누른 뒤 메모가
    4px 계단으로 미끄러지고, 멈춘 뒤에도 머리 동작마다 4px 씩 오갔다. 원인은 onFocus 가 좌표가 1px 바뀔 때마다
    placeMemo 를 부르고 그 자리를 4 의 배수로 반올림한 것이다. 장면 좌표는 녹화 실측 모양(카메라 이동 5px/프레임, 머리 동작 ±3px)으로 만든다."""
    if not shutil.which("node"):
        pytest.skip("검사 못 함: node 가 없어 메모 따라가기 시험을 건너뜀(통과 아님)")
    script = tmp_path / "memo_gate.js"
    script.write_text(r"""
const assert = require('assert');
const P = require(process.argv[2]);
const r = 21, bob = [0, 1, 2, 3, 2, 1, 0, -1, -2, -3, -2, -1];
// 고치기 전 동작: 좌표가 올 때마다 자리를 다시 잡고 4 의 배수로 반올림 — 머리 동작만으로 메모 자리가 바뀐다
const oldLeft = (x) => Math.round((x + r * 1.62) / 4) * 4;
assert.ok(new Set(bob.map((d) => oldLeft(300 + d))).size > 1, '고치기 전 재현: 머리 동작에 메모 자리가 바뀌어야 한다');
// 카메라 이동(5px/프레임): 매 프레임 따라가고, 자리는 머리 좌표 그대로(계단 없음)
let g = null, t = 0, placed = [];
for (let i = 0; i < 40; i++) { t += 16; const f = { id: 'a', x: 100 + i * 5, y: 200, r }; const o = P.memoGate(g, f, t); g = o.gate; if (o.place) placed.push(g.ax); }
// 움직이기 시작한 첫 한 걸음(5px)은 머리 동작과 구별하지 못해 건너뛰고, 그 뒤로는 매 프레임 5px 씩(4px 계단 없음)
assert.ok(placed.length >= 38, String(placed.length));
assert.deepStrictEqual(placed.slice(2).map((x, i) => x - placed[i + 1]), Array(placed.length - 2).fill(5));
// 카메라가 멈추고 0.3초가 지나면 머리 동작(±3px)으로는 메모를 옮기지 않는다
t += 400; let moved = 0;
for (let k = 0; k < 5; k++) for (const d of bob) { t += 16; const o = P.memoGate(g, { id: 'a', x: 295 + d, y: 200 + d, r }, t); g = o.gate; if (o.place) moved++; }
assert.strictEqual(moved, 0, '머리 동작에 메모가 움직였다');
assert.strictEqual(g.moving, false);  // 멈춘 자리는 4 의 배수로 다시 맞춘다(post-home placeMemo)
// 끌기처럼 다시 크게 움직이면 바로 따라간다
t += 16; assert.strictEqual(P.memoGate(g, { id: 'a', x: 320, y: 200, r }, t).place, true);
// 다른 사람을 보면 첫 좌표에서 바로 자리를 잡는다
assert.strictEqual(P.memoGate(g, { id: 'b', x: 321, y: 200, r }, t + 16).place, true);
console.log('ok');
""", encoding="utf-8")
    out = subprocess.run(["node", str(script), str(STATIC / "post-logic.js")], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0 and out.stdout.strip() == "ok", out.stderr
    home = (STATIC / "post-home.js").read_text(encoding="utf-8")
    on = home[home.index("function onFocus(f)"):home.index("/* 다시 그린 뒤에도 장면이 보는 사람과 메모가 다르면")]
    assert "PL.memoGate(memoGateSt, nf, Date.now())" in on and "if (move) placeMemo();" in on
    place = home[home.index("function placeMemo()"):home.index("function pipWin()")]
    assert "memoGateSt && memoGateSt.moving ? 1 : 4" in place  # 따라가는 동안은 1px 단위(4 의 배수로 맞추면 4px 계단으로 튄다), 멈춘 자리는 4 의 배수


# ---- 사무실 장면이 저절로 움직이던 것(손 든 순서·자리·줌), 끝난 세션이 한 자리에 계속 뜨던 것, 작은 창 클릭 ----

def _scene_list_js(tmp_path, body):
    """app.js 의 sceneList 덩어리(sceneSince ~ sceneList)만 떼어 가짜 세션으로 돌린다."""
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    start = app.index("  var sceneSince = {};")
    end = app.index("  /* 장면 붙이기:")
    script = tmp_path / "scene_list.js"
    script.write_text("const assert = require('assert');\nlet sessions = [];\n"
                      "const window = { BHLogic: {}, BHPostLogic: { stateOf: (s) => s.st, stationOf: () => 0, teamFlowOf: () => null } };\n"
                      "function sortedSessions() { return sessions.slice(); }\nfunction sessionTitle(s) { return s.id; }\nfunction turnTone() { return ''; }\n"
                      + app[start:end] + "\n" + body + "\nconsole.log('ok');\n", encoding="utf-8")
    out = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stderr + out.stdout


def test_scene_t_is_stable_while_waiting(tmp_path):
    """가장 오래 기다린 사람(장면의 lead·자동 줌·핀 조명·덱 맨 위)은 t 로 정한다. updatedAt 은 기다리는 동안에도 오른다
    (알림 훅 touch, 분마다 PR 다시 읽기의 touch) — t 는 손을 든 때로 고정되고, 그 상태를 떠나면 다시 잰다."""
    if not NODE:
        pytest.skip("검사 못 함: node 가 없음(통과 아님)")
    _scene_list_js(tmp_path, r"""
const t = (id) => sceneList().filter((x) => x.id === id)[0].t;
sessions = [{ id: 'a', st: 'turn', updatedAt: 100 }, { id: 'b', st: 'turn', updatedAt: 200 }, { id: 'c', st: 'run', updatedAt: 50 }];
assert.strictEqual(t('a'), 100); assert.strictEqual(t('b'), 200);
sessions[0].updatedAt = 300;  // 기다리는 중에 touch
assert.strictEqual(t('a'), 100);
sessions[0].st = 'blocked'; sessions[0].updatedAt = 310;  // 손 든 묶음 안에서 바뀌어도 그대로
assert.strictEqual(t('a'), 100);
sessions[0].st = 'run'; sessions[0].updatedAt = 400; assert.strictEqual(t('a'), 400);  // 손을 내렸다
sessions[0].st = 'turn'; sessions[0].updatedAt = 500; assert.strictEqual(t('a'), 500);  // 다시 들었다: 새로 잰다
sessions[0].updatedAt = 900; assert.strictEqual(t('a'), 500);
sessions[2].updatedAt = 60; assert.strictEqual(t('c'), 60);  // 손 들지 않은 사람은 updatedAt 그대로
""")
    home = (STATIC / "post-home.js").read_text(encoding="utf-8")
    # 덱 순서도 같은 t(장면 줄)로 — 맨 위 카드 = 장면의 lead
    assert "since[x.id] = x.t;" in home and "t: since[it.id] != null ? since[it.id] : it.s.updatedAt" in home
    assert "{ t: it.s.updatedAt, seat: seat(it), it: it }" not in home


def test_scene_caps_ended_sessions_but_keeps_the_picked_one(tmp_path):
    """끝난 세션은 카페 자리(완료 6 + 소파 4)만큼만, 최근에 끝낸 것부터 장면에 올린다(넘치면 같은 자리에 새 얼굴이 계속 바뀌어 떴다).
    쉬는 사람이 소파를 쓰면 그만큼 줄고, 지금 보는(고른) 세션은 늘 들어간다(작은 창 끝난 세션 메모)."""
    if not NODE:
        pytest.skip("검사 못 함: node 가 없음(통과 아님)")
    _scene_list_js(tmp_path, r"""
const ids = () => sceneList().map((x) => x.id);
sessions = [];
for (let i = 0; i < 14; i++) sessions.push({ id: 'e' + i, st: 'done', status: 'ended', updatedAt: 1000 + i });
sessions.push({ id: 'w', st: 'turn', updatedAt: 5 }, { id: 'i1', st: 'idle', updatedAt: 7 }, { id: 'i2', st: 'idle', updatedAt: 8 });
let got = ids();
assert.ok(got.includes('w') && got.includes('i1') && got.includes('i2'));  // 끝나지 않은 세션은 그대로
const ended = got.filter((x) => x[0] === 'e');
assert.strictEqual(ended.length, 8);  // 10 - 쉬는 사람 2
assert.deepStrictEqual(ended.slice().sort(), ['e10', 'e11', 'e12', 'e13', 'e6', 'e7', 'e8', 'e9']);  // 최근에 끝낸 것
assert.deepStrictEqual(got.filter((x) => x[0] === 'e'), sessions.map((s) => s.id).filter((x) => ended.includes(x)));  // 목록 순서는 그대로
scenePin = 'e0';  // 오래전에 끝난 세션을 골랐다
got = ids();
assert.ok(got.includes('e0')); assert.strictEqual(got.filter((x) => x[0] === 'e').length, 8);
scenePin = null;
for (let i = 0; i < 12; i++) sessions.push({ id: 'j' + i, st: 'idle', updatedAt: 1 });  // 소파도 넘친다: 끝난 세션 자리가 없다
scenePin = 'e3'; got = ids();
assert.deepStrictEqual(got.filter((x) => x[0] === 'e'), ['e3']);  // 그래도 고른 세션은 남는다
sessions = [{ id: 'x', st: 'done', status: 'ended', updatedAt: 1 }]; scenePin = null;
assert.deepStrictEqual(ids(), ['x']);  // 자리가 넉넉하면 거르지 않는다
""")


def _bundle_seat_js(tmp_path, body):
    """번들(office-post.js)의 자리 배정 함수(seating.ts seat)만 떼어 돌린다. 번들은 직접 고친 것(1cce6c1·3980df8)이 있어 다시 빌드하지 않는다."""
    b = (STATIC / "post" / "office" / "office-post.js").read_text(encoding="utf-8")
    grab = lambda pat: re.search(pat, b, re.S).group(0)
    code = "\n".join(["const " + grab(r"xe=\{[^}]*\}") + ";", "const " + grab(r"ei=\[[^\]]*\]") + ";", "const " + grab(r"Lt=\{[^}]*\}") + ";",
                      "const " + grab(r"st=c=>[^,]*") + ";", "const " + grab(r"Yt=c=>[^;]*") + ";",
                      grab(r"function ii\(c\)\{.*?return t<3\?`team:\$\{ei\[t\]\}`:t===3\?\"review\":\"done\"\}"),
                      grab(r"function si\(c,t\)\{.*?return\{at:e,shown:f,where:r\}\}")])
    script = tmp_path / "bundle_seat.js"
    script.write_text("const assert = require('assert');\n" + code + "\n" + body + "\nconsole.log('ok');\n", encoding="utf-8")
    out = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stderr + out.stdout


def test_office_bundle_picked_person_moves_only_when_hidden(tmp_path):
    """고른 사람(wantId)이 이미 보이면 자리를 옮기지 않는다(전에는 늘 맨 앞 — 완료 첫 칸으로 순간 이동하고 다른 사람이 다 밀렸다).
    가려질 때만, 같은 줄에서 마지막으로 보이는 사람 자리에 들어간다(카페의 완료 → 소파 넘침까지 센다)."""
    if not NODE:
        pytest.skip("검사 못 함: node 가 없음(통과 아님)")
    _bundle_seat_js(tmp_path, r"""
const mk = (n, state, pre) => Array.from({ length: n }, (_, i) => ({ id: pre + i, state, t: i }));
const show = (a) => a.at.done.map((x) => x.id).join() + '|' + a.at.rest.map((x) => x.id).join();
let list = [...mk(9, 'done', 'd'), ...mk(2, 'idle', 'r')];
assert.strictEqual(show(si(list, null)), 'd0,d1,d2,d3,d4,d5|r0,r1,d6,d7');
assert.strictEqual(show(si(list, 'd3')), 'd0,d1,d2,d3,d4,d5|r0,r1,d6,d7');  // 보이는 사람: 아무도 안 움직인다
assert.strictEqual(show(si(list, 'd7')), 'd0,d1,d2,d3,d4,d5|r0,r1,d6,d7');  // 소파로 넘친 사람도 보인다
assert.strictEqual(show(si(list, 'd8')), 'd0,d1,d2,d3,d4,d5|r0,r1,d6,d8');  // 가려진 사람: 마지막으로 보이던 d7 자리에만
list = [...mk(9, 'done', 'd'), ...mk(4, 'idle', 'r')];
assert.strictEqual(show(si(list, 'd8')), 'd0,d1,d2,d3,d4,d8|r0,r1,r2,r3');
const desk = mk(7, 'run', 'a').map((x) => ({ ...x, flow: 'srs' }));
assert.strictEqual(si(desk, 'a2').at['team:ba'].map((x) => x.id).join(), 'a0,a1,a2,a3');
assert.strictEqual(si(desk, 'a6').at['team:ba'].map((x) => x.id).join(), 'a0,a1,a2,a6');
""")


def test_office_bundle_chairs_by_id_and_console_focus_keeps_free_view():
    """책상 의자는 순서가 아니라 세션 id 로 정한다(순서가 바뀔 때마다 사람이 의자를 건너뛰었다). 부르는 자리(CALL rank)는 그대로 차례대로.
    콘솔이 스스로 바꾸는 focus 는 사용자가 끌어 둔 시점(free)을 풀지 않는다 — 장면에서 직접 고를 때(pick)와 { reset: true } 만 푼다."""
    b = (STATIC / "post" / "office" / "office-post.js").read_text(encoding="utf-8")
    assert b.count('_c=[...F].sort((g,A)=>g.id<A.id?-1:g.id>A.id?1:0),m=(g,A)=>_c[g*2+(A==="front"?1:0)]') == 1
    assert "D=g=>st(g)?F.filter(st).indexOf(g):-1" in b  # 부르는 차례는 줄 순서(가장 오래 기다린 사람부터)
    assert b.count("focus(t,a){if(!this.dead)") == 1 and b.count("a&&a.reset&&(this.free=!1)") == 1
    assert "this.focus(t,{reset:!0}),this.opts.onPick" in b and "focus(r,f){l()?.focus(r,f)}" in b
    scene = (STATIC / "theme-post.js").read_text(encoding="utf-8")
    assert "o.focus(id, how)" in scene and "scene.focus(wantFocus, how)" in scene
    home = (STATIC / "post-home.js").read_text(encoding="utf-8")
    pick = home[home.index("function pickTop(id, stay)"):home.index("function step(d, stay)")]
    assert "aimed = true;" in pick  # 덱 카드·J·K·메모 「다음」 은 사용자가 고른 것
    rec = home[home.index("function reconcile()"):home.index("/* 메모 머리의 첫 글")]
    assert "aimed" not in rec  # 장면을 따라 맞추는 것은 시점을 풀지 않는다


def test_pip_click_after_leaving_home_and_memo_fixes():
    """홈을 떠나면(destroy) 작은 창의 장면은 남지만 메모는 없다: 그때 누른 사람은 그 세션으로 바로 간다(전에는 hv.onPick 이 gone 으로 돌아가 아무 일도 없었다).
    사람 메모 머리 줄도 잘리면 title 로 전체 글. 밝게·어둡게를 바꾸면 작은 창 문서의 html 속성도 맞춘다."""
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    view = app[app.index("function postHomeView(root)"):app.index("function homeView(root)")]
    assert "go('/s/' + encodeURIComponent(id));" in view and "v.destroy = function () { hv = null;" in view
    home = (STATIC / "post-home.js").read_text(encoding="utf-8")
    pm = home[home.index("function personMemo(s)"):home.index("/* 장면에서 사람(via 'person')")]
    assert "h('span', { class: 'po-memo-kind', text: head, title: head })" in pm
    assert "document.addEventListener('bh-theme', onPref);" in home and "document.removeEventListener('bh-theme', onPref);" in home
    pref = home[home.index("function onPref(ev)"):home.index("document.addEventListener('bh-pref', onPref);")]
    assert "pipStyles(pw)" in pref and "memo.ownerDocument.defaultView" in pref
