import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const source = readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/process-data.js', import.meta.url), 'utf8');
const html = readFileSync(new URL('../public/xinlan-v3.3.21/index.html', import.meta.url), 'utf8');
const nodes = new Map(), downloads = [], calls = [], notices = [];
function element(id) {
  if (!nodes.has(id)) nodes.set(id, { listeners: new Map(), addEventListener(type, fn) { this.listeners.set(type, fn); }, click() {} });
  return nodes.get(id);
}
let reloads = 0;
const context = vm.createContext({
  $, console: { error() {} }, Date, Map, Number, String, Array, FormData,
  md: { state: { processRoutes: [{ productCode: 'XF,01', steps: [{ operationCode: 'WEAVING', process: '织造', standardHours: 0.2666667, waitAfterHours: 0, durationMode: 'BY_QUANTITY', standardQty: 5000, quantityUnit: 'M', machineGroup: 'MACHINE' }] }] } },
  download: (name, text) => downloads.push({ name, text }), toast() {}, audit() {}, render() {},
  updateNotice: text => notices.push(text), pager: { reset() {} }, startSync() {},
  root: { addEventListener() {} }, window: { addEventListener() {} },
  closeDrawer() {}, openDrawer() {}, applySyncedResult() {},
  loadProcessRoutesFromBackend: async () => reloads++,
  authFetch: async (url, options) => { calls.push({ url, options }); return { ok: true, json: async () => ({ data: { imported_count: 1, operation_count: 1 } }) }; },
});
function $(id) { return element(id); }
vm.runInContext(source.slice(source.indexOf('  function productionRoutes('), source.indexOf('  const pager=')), context);
vm.runInContext(source.slice(source.indexOf('  function csvCell('), source.indexOf('  // 读取项目登录时保存的访问令牌。')), context);
vm.runInContext(source.slice(source.indexOf('  function installBackendImportBridge()'), source.indexOf('  async function initProcessDataPage()')), context);
context.bind(); context.installBackendImportBridge();
element('processDownloadTemplateBtn').listeners.get('click')();
assert.equal(downloads.length, 1);
assert.equal(downloads[0].name, '工艺数据导入模板.csv');
assert.equal(downloads[0].text.split('\n')[0], '路线编码,版本,产品,工序顺序,工序,标准周期小时,工序后等待小时,生效日期,状态,数据来源,周期模式,标准数量,计量单位,准备分钟,换型分钟,资源类型,允许外协,外协提前分钟');
assert.match(downloads[0].text, /"XF,01"/);
assert.match(downloads[0].text, /"织造","0.2666667"/);
assert.doesNotMatch(downloads[0].text, /WEAVING/);
assert.match(downloads[0].text, /"BY_QUANTITY","5000","M"/);
assert.match(html, /accept="\.csv,text\/csv"[^>]+id="processImportFile"/);
const onChange = element('processImportFile').listeners.get('change');
const input = { files: [new File([downloads[0].text], '工艺.csv', { type: 'text/csv' })], value: 'selected' };
let stopped = 0;
await onChange({ target: input, stopImmediatePropagation: () => stopped++ });
assert.equal(stopped, 1);
assert.equal(calls.length, 1);
assert.equal(calls[0].url, '/api/v1/xinlan/process-routes/import');
assert.equal(await calls[0].options.body.get('file').text(), downloads[0].text);
assert.equal(reloads, 1, 'successful imports must reload persisted backend data');
assert.equal(input.value, '');
input.files = [new File(['[]'], 'wrong.json')];
await onChange({ target: input, stopImmediatePropagation() {} });
assert.equal(calls.length, 1, 'wrong file type cannot reach the import API');
assert.ok(notices.some(text => text.includes('CSV')));
assert.doesNotMatch(source, /工艺数据导入模板\.json|目前只支持 JSON/);
context.md.state.processRoutes.push({...context.md.state.processRoutes[0],id:'MOCK-ROUTE',sourceSystem:'MOCK'});
assert.equal(context.productionRoutes().length,1);
element('processExportBtn').listeners.get('click')();
assert.doesNotMatch(downloads.at(-1).text,/MOCK-ROUTE/);
assert.equal(context.md.state.processRoutes.length,2,'page filtering preserves historical scheduling references');
assert.doesNotMatch(source,/Math\.min\(2,rows\.length\)|function applySyncedResult/);
console.log('PASS: CSV template button, file filter, authenticated database upload bridge, reload and invalid-type rejection');
