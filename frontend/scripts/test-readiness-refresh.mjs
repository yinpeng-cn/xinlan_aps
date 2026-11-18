import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const source = fs.readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/plan-schedule.js', import.meta.url), 'utf8');
const slice = (start, end) => {
  const at = source.indexOf(start);
  assert(at >= 0 && source.indexOf(end, at) > at, `source boundaries: ${start}`);
  return source.slice(at, source.indexOf(end, at));
};
function harness() {
  const listeners = new Map(), timers = new Map(), events = [];
  const chains = ['B1', 'B2'].map(batchNo => ({
    order: 'O1', batchNo, formalScheduleException: { reason: `old ${batchNo}` },
    linkedScheduled: false, planConfirmed: false,
  }));
  chains.push({ order: 'O2', batchNo: 'B1', formalScheduleException: { reason: 'other order' },
    mesDispatched: true, dispatchStatus: 'RECEIVED', linkedScheduled: true,
    resourceReservations: { reed: 2 } });
  const list = { innerHTML: '', setAttribute() {}, removeAttribute() {}, querySelector: () => ({ addEventListener() {} }) };
  let timerId = 0;
  const window = {
    XinlanBackend: { schedule: { readiness: async () => ({ chains: [] }) } },
    XinlanModuleRegistry: { current: () => 'plan' },
    setTimeout(fn) { timers.set(++timerId, fn); return timerId; },
    clearTimeout(id) { timers.delete(id); },
    addEventListener(name, fn) { listeners.set(name, fn); },
    dispatchEvent(event) { events.push(event); listeners.get(event.type)?.(event); },
  };
  const ctx = vm.createContext({ window, E: chains, A: [], e: () => list, d: 'overview',
    St: () => ({}), xinlanChainWeaves: () => [],
    overviewSelectionTargets: [], xinlanSyncOverviewSelectAll() {},
    CustomEvent: class { constructor(type, options) { this.type = type; this.detail = options.detail; } },
    xinlanMapLimited: async (ids, limit, fn) => Promise.all(ids.map(fn)),
    Pt() {}, xinlanRenderExecutionBar() {}, he() {}, console: { warn() {} },
  });
  vm.runInContext(slice('  const xinlanBackendReadiness = new Map();', '  // 交期行只报两种事实'), ctx);
  vm.runInContext(slice('  function xinlanChainPreScheduleCheck(chain)', '  function xinlanSchemePreScheduleCheck(scheme)'), ctx);
  // Execute the real render guard; reaching the remaining renderer needs the full DOM.
  vm.runInContext(slice('  function ce(scopeSchemeIds = null)', '    if ("pending" === d) pt();') + '\n}', ctx);
  const run = code => vm.runInContext(code, ctx);
  async function flush() {
    for (const [id, fn] of [...timers]) { timers.delete(id); fn(); }
    await run('xinlanReadinessRun');
    await Promise.resolve();
  }
  const begin = () => run('xinlanBeginOverviewSync(); xinlanOverviewSyncWorkshops = new Set(["织造", "染色"]);');
  const sync = (ids = [1], allowed = []) => ctx.xinlanSyncBackendReadiness(ids, allowed);
  return { chains, list, window, events, run, flush, begin, sync };
}
const row = (batch = 'B1', extra = {}) => ({ production_order_no: 'O1', batch_no: batch,
  plan_id: 1, plan_status: 'TRIAL', checks: [{ key: 'reed', state: 'ok' }], ...extra });

{
  const h = harness(), bridge = h.window.XinlanReadinessBridge;
  const sibling = h.chains[1].formalScheduleException;
  const mesBefore = JSON.stringify(h.chains[2]);
  h.begin();
  h.window.XinlanBackend.schedule.readiness = async () => ({ chains: [row()] });
  h.sync(); await h.flush();
  assert.equal(h.chains[0].formalScheduleException, undefined, 'new authority supersedes old execution failure');
  assert.equal(h.chains[1].formalScheduleException, sibling, 'other batch is untouched');
  assert.equal(JSON.stringify(h.chains[2]), mesBefore, 'other order and MES facts are untouched');
  assert.equal(h.chains[0].planConfirmed, false, 'refresh must not confirm');
  assert.equal(h.chains[0].linkedScheduled, false, 'refresh must not lock');
  assert.equal(bridge.get('O1', '拟B1').checks[0].state, 'ok');

  const currentBlock = row('B1', { checks: [{ key: 'reed', state: 'bad', detail: 'current shortage' }], blocked_by: ['reed'] });
  h.chains[0].formalScheduleException = { reason: 'previous run' };
  bridge.register([currentBlock]);
  assert.equal(h.chains[0].formalScheduleException, undefined);
  assert.equal(bridge.get('O1', 'B1'), currentBlock, 'current authoritative blocking evidence is retained');
  h.chains[0].dyeIds = [];
  const check = h.run('xinlanChainPreScheduleCheck(E[0])');
  assert.equal(check.runnable, false, 'current blocker still prevents formal scheduling');
  assert.equal(check.blockers[0].detail, 'current shortage');
  bridge.register([row('B1', { plan_status: 'CONFIRMED', plan_id: 3 })]);
  const newerFailure = h.chains[0].formalScheduleException = { reason: 'new execution failure' };
  bridge.register([row('B1', { plan_id: 9 })]);
  assert.equal(h.chains[0].formalScheduleException, newerFailure, 'rejected lower-priority authority cannot erase a failure');
  bridge.register([row('B1', { checks: [] })]);
  assert.equal(h.chains[0].formalScheduleException, newerFailure, 'empty checks cannot supersede a failure');

  bridge.register([row('B1', { production_order_no: 'O2' })]);
  const { formalScheduleException, ...expectedMes } = JSON.parse(mesBefore);
  assert.deepEqual(h.chains[2], expectedMes, 'matched MES chain only loses obsolete exception, preserving every MES/lock fact');
}

for (const response of [null, {}, { chains: [] }, { chains: [row('B1', { checks: [] })] },
  { chains: [row('B1', { batch_id: 99 })] }, new Error('network')]) {
  const h = harness(), old = h.chains[0].formalScheduleException;
  h.begin();
  h.window.XinlanBackend.schedule.readiness = async () => {
    if (response instanceof Error) throw response;
    return response;
  };
  h.sync([1], [2]); await h.flush();
  assert.deepEqual(Array.from(h.events.at(-1).detail.failedPlanIds), [1]);
  assert.match(h.list.innerHTML, /读取失败/);
  h.list.innerHTML = 'accidental redraw'; h.run('ce()');
  assert.match(h.list.innerHTML, /读取失败/, 'later rendering cannot revive old conclusions');
  assert.equal(h.chains[0].formalScheduleException, old, 'failed read cannot claim old failure is resolved');
  assert.equal(h.window.XinlanReadinessBridge.size(), 0);
  h.begin();
  h.window.XinlanBackend.schedule.readiness = async () => ({ chains: [row()] });
  h.sync(); await h.flush();
  assert.deepEqual(Array.from(h.events.at(-1).detail.failedPlanIds), [], 'new epoch recovers from failed read');
  assert.equal(h.chains[0].formalScheduleException, undefined);
}

{
  const h = harness();
  h.list.innerHTML = 'old cards';
  h.sync(); await h.flush();
  assert.match(h.list.innerHTML, /读取失败/, 'standalone task refresh also replaces old cards on an empty response');
}

{
  const h = harness(); let resolve;
  h.begin();
  h.window.XinlanBackend.schedule.readiness = () => new Promise(done => { resolve = done; });
  h.sync();
  const pending = h.flush(); await Promise.resolve(); await Promise.resolve();
  assert.equal(typeof resolve, 'function');
  const newer = h.chains[0].formalScheduleException = { reason: 'failure after request began' };
  resolve({ chains: [row()] }); await pending;
  assert.equal(h.chains[0].formalScheduleException, newer, 'in-flight read cannot erase a newer execution result');
}

for (const staleFails of [false, true]) {
  const h = harness(); let resolve, reject;
  h.begin();
  h.window.XinlanBackend.schedule.readiness = () => new Promise((done, fail) => { resolve = done; reject = fail; });
  h.sync();
  const pending = h.flush(); await Promise.resolve(); await Promise.resolve();
  h.begin();
  const old = h.chains[0].formalScheduleException;
  if (staleFails) reject(Error('stale failure')); else resolve({ chains: [row()] });
  await pending;
  assert.equal(h.window.XinlanReadinessBridge.size(), 0, 'old epoch cannot write authority');
  assert.equal(h.chains[0].formalScheduleException, old, 'old epoch cannot clear failure');
  assert.equal(h.events.length, 0, 'old epoch cannot finish the new sync');
  h.window.XinlanBackend.schedule.readiness = async id => ({ chains: [row(id === 1 ? 'B1' : 'B2', { plan_id: id })] });
  h.sync([1]); h.sync([2]); await h.flush();
  assert.equal(h.window.XinlanReadinessBridge.size(), 2, 'debounced workshop requests remain merged');
  assert.equal(h.chains[0].formalScheduleException, undefined);
  assert.equal(h.chains[1].formalScheduleException, undefined);
  assert.deepEqual(Array.from(h.events.at(-1).detail.failedPlanIds), []);
}
console.log('PASS: authoritative readiness refresh, scoped failure retirement, current blockers/MES, invalid responses, redraw guard, recovery and epoch races');
