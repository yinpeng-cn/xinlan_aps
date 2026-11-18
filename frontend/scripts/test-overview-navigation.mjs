import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const source = readFileSync(new URL("../public/xinlan-v3.3.21/assets/js/plan-schedule.js", import.meta.url), "utf8");
function section(start, end) {
  const from = source.indexOf(`  function ${start}(`);
  const to = source.indexOf(`  function ${end}(`, from);
  assert.ok(from >= 0 && to > from);
  return source.slice(from, to);
}
const elements = new Map();
const tasks = [];
let resourceChecks = 0;
let readinessChecks = 0;
const context = vm.createContext({
  Ct: chain => chain.tasks,
  be: task => { resourceChecks++; return task.risk || task.conflict; },
  $e: task => task.process === "weaving",
  xinlanWorkshopVisiblePlan: () => true,
  xinlanHasProductionQuantity: quantity => quantity > 0,
  xinlanChainFormalReadinessCheck: chain => {
    readinessChecks++;
    return { runnable: !chain.blocked };
  },
  A: tasks,
  e: id => {
    if (!elements.has(id)) elements.set(id, { textContent: "" });
    return elements.get(id);
  },
  xinlanBackendWorkshopTaskCounts: { dye: 4, weaving: 7 },
  d: "overview",
  window: { XinlanReadinessBridge: { get: () => null } },
});
vm.runInContext([
  section("we", "Ce"),
  section("xinlanTasksLocked", "xinlanChainLifecycleState"),
  section("xinlanChainLockedOnServer", "xinlanChainLifecycleText"),
  section("xinlanChainFormalSelectable", "xinlanChainTaskRegenerable"),
].join("\n"), context);

const pending = { status: "unscheduled", process: "weaving", risk: true };
const scheduled = { status: "scheduled", process: "weaving", machine: "M1", start: "2026-11-18" };
const locked = { status: "locked" };
const running = { status: "running" };
assert.equal(context.xinlanChainPlanned({ tasks: [pending, scheduled] }), false);
assert.equal(context.xinlanChainPlanned({ tasks: [] }), false);
assert.equal(context.xinlanChainPlanned({ tasks: [locked, running] }), true);
assert.equal(context.xinlanChainPlanned({ tasks: [locked], formalScheduleException: {} }), false);
assert.equal(context.xinlanChainPlanned({ tasks: [scheduled], linkedScheduled: true }), true);
assert.equal(context.xinlanChainPlanned({
  tasks: [{ ...scheduled, backendLockState: "UNLOCKED" }], linkedScheduled: true,
}), false);
context.window.XinlanReadinessBridge.get = () => ({ blocked_by: ["reed"] });
assert.equal(context.xinlanChainPlanned({ tasks: [locked], linkedScheduled: true }), false);
assert.equal(context.gt({ tasks: [pending] }), "pending");
assert.equal(resourceChecks, 0, "neither lock-state reads nor unscheduled tasks need a resource scan");
assert.equal(context.gt({ tasks: [{ ...scheduled, risk: true }] }), "risk");
assert.equal(context.gt({ tasks: [scheduled] }), "scheduled");
assert.equal(resourceChecks, 2, "actual scheduled-task risk remains evaluated");
assert.equal(context.xinlanChainFormalSelectable({ tasks: [locked], qty: 5 }), false);
assert.equal(context.xinlanChainFormalSelectable({ tasks: [scheduled], qty: 5 }), true);
assert.equal(context.xinlanChainFormalSelectable({ tasks: [scheduled], qty: 5, blocked: true }), false);
assert.equal(resourceChecks, 2, "eligibility reads the lock state without scanning resources");
assert.equal(readinessChecks, 2, "eligible work still needs the authoritative readiness check");

tasks.push(pending, { ...scheduled, conflict: true });
context.we();
assert.equal(resourceChecks, 2, "overview must not compute hidden workshop metrics");
assert.equal(elements.get("dyeTabCount").textContent, "4");
assert.equal(elements.get("weavingTabCount").textContent, "7");
context.d = "weaving";
context.we();
assert.equal(elements.get("alertUnscheduled").textContent, 2);
assert.equal(elements.get("alertConflict").textContent, 1);
assert.equal(elements.get("alertRisk").textContent, 2);
console.log("PASS: overview lock and badge reads skip unnecessary resource work; workshop risks still update");
