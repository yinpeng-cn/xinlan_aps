import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { parse, compileScript } from "vue/compiler-sfc";
import ts from "typescript";

const source = readFileSync(new URL("../src/views/module_xinlan/prototype/index.vue", import.meta.url), "utf8");
const { descriptor, errors } = parse(source);
assert.equal(errors.length, 0);
compileScript(descriptor, { id: "readiness-regression" });
const script = descriptor.scriptSetup.content;
const ast = ts.createSourceFile("prototype.ts", script, ts.ScriptTarget.Latest, true, ts.ScriptKind.TS);
const wanted = new Set(["initialDataSources", "initialDataReady", "legacyScriptsLoaded", "updateInitialReadiness", "markInitialDataReady", "initialLoadTimer", "initialLoadTimedOut", "preloadScheduleOverview"]);
const declarations = ast.statements.filter(node => {
  if (ts.isFunctionDeclaration(node)) return wanted.has(node.name?.text);
  if (ts.isVariableStatement(node)) return node.declarationList.declarations.some(decl => wanted.has(decl.name.getText(ast)));
  return false;
}).map(node => node.getText(ast)).join("\n");
const { outputText } = ts.transpileModule(declarations, { compilerOptions: { target: ts.ScriptTarget.ES2022 } });
const create = ({ token = "", superuser = false, permissions = [] } = {}) => {
  const ready = { value: false };
  const error = { value: "" };
  let preloads = 0;
  const window = { XinlanScheduleApi: { sync: () => { preloads++; return new Promise(() => {}); } } };
  const useUserStore = () => ({ getBasicInfo: { is_superuser: superuser }, getPerms: permissions });
  const api = new Function("legacyReady", "loadError", "window", "readStoredToken", "useUserStore", outputText + `
    return {
      timeout() { initialLoadTimedOut(); },
      notify(source) { markInitialDataReady({ detail: { source } }); },
      scriptsLoaded() { legacyScriptsLoaded = true; preloadScheduleOverview(); updateInitialReadiness(); }
    };
  `)(ready, error, window, () => token, useUserStore);
  return { ready, error, preloads: () => preloads, ...api };
};

// 首页全部必需数据加载完成后无需等待后台排产预加载。
const first = create({ token: "session", permissions: ["module_xinlan:schedule:query"] });
for (const source of ["customer", "order", "process"]) first.notify(source);
assert.equal(first.ready.value, false, "脚本尚未挂载完不能提前显示页面");
first.scriptsLoaded();
assert.equal(first.ready.value, true, "未进入排产页也必须能够打开首页");
assert.equal(first.preloads(), 1, "查询权限允许在打开排产页之前启动同步");
for (const [options, expected] of [
  [{ token: "session", superuser: true }, 1],
  [{ token: "session" }, 0],
  [{ permissions: ["module_xinlan:schedule:query"] }, 0],
]) {
  const session = create(options);
  session.scriptsLoaded();
  assert.equal(session.preloads(), expected);
}

// 网络完成顺序和重复/无关事件不得改变等待条件。
const second = create();
second.scriptsLoaded();
for (const source of ["schedule", "production", "customer", "customer", "order"]) second.notify(source);
assert.equal(second.ready.value, false, "不能用重复或无关事件替代工艺数据");
second.notify("process");
assert.equal(second.ready.value, true);
console.log("Prototype readiness: authorized schedule preload, script completion and event ordering PASS");

const stuck = create();
stuck.scriptsLoaded();
stuck.notify("customer");
stuck.notify("order");
stuck.timeout();
assert.match(stuck.error.value, /工艺/);
assert.equal(stuck.ready.value, false);
stuck.notify("process");
assert.equal(stuck.ready.value, true);
assert.equal(stuck.error.value, "");
const scriptsStuck = create();
["customer", "order", "process"].forEach(s => scriptsStuck.notify(s));
scriptsStuck.timeout();
assert.match(scriptsStuck.error.value, /脚本/);
console.log("Initial loading timeout and late recovery PASS");
