import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import ts from 'typescript';
import { parse, compileScript } from 'vue/compiler-sfc';

const entry = readFileSync(new URL('../src/views/module_xinlan/prototype/index.vue', import.meta.url), 'utf8');
const { descriptor, errors } = parse(entry);
assert.equal(errors.length, 0);
compileScript(descriptor, { id: 'initial-loading-performance' });
const ast = ts.createSourceFile('entry.ts', descriptor.scriptSetup.content, ts.ScriptTarget.Latest, true, ts.ScriptKind.TS);
const preload = ast.statements.find(n => ts.isFunctionDeclaration(n) && n.name?.text === 'preloadScripts');
const js = ts.transpileModule(preload.getText(ast), { compilerOptions: { target: ts.ScriptTarget.ES2022 } }).outputText;
const appended = [], tracked = [];
const warmup = vm.createContext({ URL, Set, injectedNodes: tracked, document: {
  createElement: () => ({ dataset: {} }), head: { appendChild: n => appended.push(n) },
} });
vm.runInContext(js, warmup);
warmup.preloadScripts(['a.js', 'b.js?v=1', 'a.js'], 'http://localhost/xinlan/index.html');
assert.equal(appended.length, 2);
assert.equal(tracked.length, 2, 'preload links must participate in unmount cleanup');
assert.equal(appended[0].href, 'http://localhost/xinlan/a.js');
assert.equal(appended[1].href, 'http://localhost/xinlan/b.js?v=1');
assert.ok(appended.every(n => n.rel === 'preload' && n.as === 'script'));
assert.match(entry, /for \(const source of scriptSources\)\s*\{\s*await appendScript/);

const processSource = readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/process-data.js', import.meta.url), 'utf8');
const start = processSource.indexOf('  async function loadProcessRoutesFromBackend()');
const end = processSource.indexOf('  function installBackendImportBridge()', start);
const loader = processSource.slice(start, end);
function setup() {
  const pending = new Map(), calls = [], registered = [];
  const context = vm.createContext({ Map, Number, window: {}, localDate: v => v, localStamp: v => v,
    md: { registerProcessRoutes: rows => registered.push(rows) },
    authFetch: url => { calls.push(url); return new Promise((resolve, reject) => pending.set(url, { resolve, reject })); },
  });
  vm.runInContext(loader, context);
  return { context, pending, calls, registered };
}
const routes = '/api/v1/xinlan/process-routes?status=ACTIVE';
const operations = '/api/v1/xinlan/process-routes/operations?status=ACTIVE';
const first = setup();
const loading = first.context.loadProcessRoutesFromBackend();
assert.deepEqual(first.calls, [routes, operations], 'both requests must start before either resolves');
first.pending.get(operations).resolve({ ok: true, json: async () => ({ data: [{ route_id: 1, seq_no: 1, standard_minutes: 120 }] }) });
assert.equal(first.registered.length, 0, 'do not expose partially assembled routes');
first.pending.get(routes).resolve({ ok: true, json: async () => ({ data: [{ id: 1, route_code: 'R', status: 'ACTIVE' }] }) });
await loading;
assert.equal(first.registered[0][0].steps[0].standardHours, 2);
const failed = setup();
const rejected = assert.rejects(failed.context.loadProcessRoutesFromBackend(), /HTTP 500/);
failed.pending.get(routes).resolve({ ok: false, status: 500 });
failed.pending.get(operations).resolve({ ok: true, json: async () => ({ data: [] }) });
await rejected;
assert.equal(failed.registered.length, 0);
console.log('PASS: script preloading/cleanup and execution order; concurrent process reads, correct assembly and failure handling');

const planSource = readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/plan-schedule.js', import.meta.url), 'utf8');
const baselineLoader = planSource.slice(planSource.indexOf('  let xinlanBeamMetersBaseline = null;'),
  planSource.indexOf('  // 正式排产在任务上只写织轴数字 id'));
const baselineCalls = [], baselineEvents = new Map(), baselineResponses = [];
let currentModule = 'business-analysis', paints = 0;
const baselineContext = vm.createContext({
  Promise, Array, Error, console: { warn() {} }, d: 'overview',
  xinlanReadAccessToken: () => 'test-token', Pt: () => paints++,
  fetch: (url, options) => { baselineCalls.push({ url, options }); return new Promise(resolve => baselineResponses.push(resolve)); },
  window: { XinlanModuleRegistry: { current: () => currentModule },
    addEventListener: (name, handler) => baselineEvents.set(name, handler) },
});
vm.runInContext(baselineLoader, baselineContext);
assert.equal(baselineCalls.length, 0, 'home initialization must not request a beam baseline');
const enter = (name, mode) => baselineEvents.get('xinlan:module-changed')({ detail: { name, mode } });
enter('business-analysis', 'monitor'); enter('plan', 'pending');
assert.equal(baselineCalls.length, 0, 'monitor and batch confirmation do not need baseline');
currentModule = 'plan';
enter('plan', 'overview'); enter('plan', 'weaving');
const firstBaseline = baselineContext.xinlanLoadBeamMetersBaseline();
assert.equal(baselineCalls.length, 1, 'concurrent entry and internal navigation share one request');
assert.equal(baselineCalls[0].options.headers.Authorization, 'Bearer test-token');
baselineResponses.shift()({ ok: false, status: 504 });
assert.equal(await firstBaseline, null);
enter('plan', 'dye');
const retryBaseline = baselineContext.xinlanLoadBeamMetersBaseline();
assert.equal(baselineCalls.length, 2, 'failed loads can retry on next entry');
currentModule = 'business-analysis';
baselineResponses.shift()({ ok: true, json: async () => ({ data: { groups: [] } }) });
await retryBaseline;
assert.equal(paints, 0, 'a hidden schedule must not repaint on late response');
currentModule = 'plan'; enter('plan', 'overview');
await baselineContext.xinlanLoadBeamMetersBaseline();
assert.equal(baselineCalls.length, 2, 'successful baseline is reused within the page');
console.log('PASS: on-demand beam baseline, request coalescing, retry and hidden-page repaint guard');
