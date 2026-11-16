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
const wanted = new Set(["initialDataSources", "initialDataReady", "legacyScriptsLoaded", "updateInitialReadiness", "markInitialDataReady", "initialLoadTimer", "initialLoadTimedOut"]);
const declarations = ast.statements.filter(node => {
  if (ts.isFunctionDeclaration(node)) return wanted.has(node.name?.text);
  if (ts.isVariableStatement(node)) return node.declarationList.declarations.some(decl => wanted.has(decl.name.getText(ast)));
  return false;
}).map(node => node.getText(ast)).join("\n");
const { outputText } = ts.transpileModule(declarations, { compilerOptions: { target: ts.ScriptTarget.ES2022 } });
const create = () => {
  const ready = { value: false };
  const error = { value: "" };
  const api = new Function("legacyReady", "loadError", outputText + `
    return {
      timeout() { initialLoadTimedOut(); },
      notify(source) { markInitialDataReady({ detail: { source } }); },
      scriptsLoaded() { legacyScriptsLoaded = true; updateInitialReadiness(); }
    };
  `)(ready, error);
  return { ready, error, ...api };
};

// 首页全部必需数据加载完成后无需等待按需加载的排产模块。
const first = create();
for (const source of ["customer", "order", "process"]) first.notify(source);
assert.equal(first.ready.value, false, "脚本尚未挂载完不能提前显示页面");
first.scriptsLoaded();
assert.equal(first.ready.value, true, "未进入排产页也必须能够打开首页");

// 网络完成顺序和重复/无关事件不得改变等待条件。
const second = create();
second.scriptsLoaded();
for (const source of ["schedule", "production", "customer", "customer", "order"]) second.notify(source);
assert.equal(second.ready.value, false, "不能用重复或无关事件替代工艺数据");
second.notify("process");
assert.equal(second.ready.value, true);
console.log("Prototype readiness: lazy schedule, script completion and event ordering PASS");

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
