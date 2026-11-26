import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";

const source = fs.readFileSync(
  new URL("../public/xinlan-v3.3.21/assets/js/plan-schedule.js", import.meta.url),
  "utf8",
);
const styles = fs.readFileSync(
  new URL("../public/xinlan-v3.3.21/assets/css/plan-schedule.css", import.meta.url),
  "utf8",
);

assert.doesNotMatch(
  source,
  /if \(databaseBacked\) \{[\s\S]*?return `<section class="review-section batch-suggestion-section">/,
  "数据库批次不能绕过高保真原型的尾量处理界面",
);
assert.doesNotMatch(source, /已确认合缸方案|confirmed-merge-schemes/, "拆合缸方案页不再重复展示已确认合缸记录");
assert.match(
  source,
  /const hasMergeCandidates = t\.candidates\.length > 0/,
  "没有合缸候选时需要单独处理选项编号",
);
assert.match(
  source,
  /const start = hasMergeCandidates \? 2 : 1/,
  "没有候选时首个可执行选项应从 1 开始",
);
assert.match(
  source,
  /e\.batchConfirmed \|\| d \|\| databaseBacked \? r : et\(e, a, t\.capacity\)/,
  "数据库候选重算后不能再与本地候选混比",
);
assert.match(
  source,
  /const proposalByNo = new Map\(\)/,
  "同一合缸方案的多条明细必须先按方案编号去重",
);
assert.match(
  source,
  /if \(!memberOrder \|\| !memberBatch \|\| memberOrder === e\.order \|\| proposal\.member_has_pending_batch !== true\) return items/,
  "缺少真实成员订单或批次号时不能显示候选",
);
assert.match(
  styles,
  /\.batch-capacity-input\s*\{[\s\S]*background:\s*#fff/,
  "容量输入框必须使用可读的浅色背景",
);
assert.match(
  source,
  /type=\"number\" min=\"1\" max=\"50000\" step=\"100\" value=\"\$\{e\}\" aria-label=\"单批参考容量\"/,
  "固定单批容量允许直接编辑 800 米等小于 1000 的值",
);
assert.match(
  source,
  /const openBatches = databaseBatches\.filter\(/,
  "数据库已确认批次不能重复纳入本轮建议",
);
assert.match(
  source,
  /manualScheduleQty > 0[\s\S]{0,80}\? manualScheduleQty[\s\S]{0,80}: xinlanFiniteNumber\(e\.unplannedQty\)/,
  "数据库本轮排单数量必须以未排数量为准",
);
assert.match(
  source,
  /memberConfirmed \? "已确认可用" : "方案未确认"/,
  "数据库候选状态必须映射为原型定义的中文状态",
);
assert.match(
  source,
  /member_has_pending_batch/,
  "合缸候选必须标记成员订单是否仍有待排尾量",
);

const batchDecision = vm.runInNewContext(
  source.slice(source.indexOf("  function tt("), source.indexOf("  function at(")) + "\ntt",
  { xinlanFiniteNumber: Number, xinlanSmallQtyThreshold: () => 3000 },
);
const order = {
  order: "NEW-ORDER",
  unplannedQty: 28600,
  techCard: { beamCapacity: 5600 },
  dbBatches: [6200, 6200, 6200, 6200, 3800].map((quantity, index) => ({
    batch_no: `NEW-ORDER-P${index + 1}`, quantity, status: "READY",
  })),
  mergeProposals: [
    { tail: 3800, source: 1000, risk: "LOW" },
    { tail: 600, source: 5000, risk: "LOW" },
    { tail: 600, source: 5001, risk: "HIGH" },
  ].map(({ tail, source, risk }, index) => ({
    proposal_no: `MERGE-${index}`, member_production_order_no: `SOURCE-${index}`,
    member_batch_no: "P01", member_quantity: source, member_has_pending_batch: true,
    proposal_order_quantity: tail, total_quantity: tail + source, risk_level: risk,
  })),
};
const inherited = batchDecision(order);
assert.equal(inherited.capacity, 5600);
assert.deepEqual(Array.from(inherited.batches, (batch) => batch.qty), [5600, 5600, 5600, 5600, 5600, 600]);
assert.equal(inherited.tailQty, 600);
assert.equal(inherited.mergeCandidatesStale, true);
assert.deepEqual(Array.from(inherited.candidates, (candidate) => candidate.overCapacity), [false, true]);

const opened = { ...order, batchDecision: inherited };
const generated = { production_order_no: opened.order };
const requests = [];
const ensureMergeProposals = vm.runInNewContext(
  source.slice(source.indexOf("  const xinlanMergeSyncAttempted"), source.indexOf("  async function xinlanRecalculateMergeProposals")) +
    "\nxinlanEnsureMergeProposals",
  {
    O: [opened],
    xinlanSplitAutoGenerate: () => true,
    window: { XinlanBackend: { productionBatches: {
      async generateSplitMergeProposals(...args) { requests.push(args); return generated; },
    } } },
  },
);
assert.equal(await ensureMergeProposals(opened), generated);
assert.equal(await ensureMergeProposals(opened), false);
assert.deepEqual(requests, [["NEW-ORDER", 5600]]);

const overridden = batchDecision({ ...order, batchCapacityOverride: 6500 });
assert.equal(overridden.capacity, 6500);
assert.equal(overridden.tailQty, 2600);
assert.equal(overridden.candidates.length, 0);

const confirmed = batchDecision({
  ...order, unplannedQty: 0, batchConfirmed: true, confirmedBatchCapacity: 6200,
  dbBatches: order.dbBatches.map((batch) => ({ ...batch, status: "SCHEDULED" })),
});
assert.equal(confirmed.capacity, 6200);
assert.equal(confirmed.tailQty, 0);
assert(confirmed.batches.every((batch) => batch.kind === "locked"));

console.log("Xinlan batch-confirmation UI regression checks passed");
