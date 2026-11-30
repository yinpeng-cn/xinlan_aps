import assert from "node:assert/strict";
import fs from "node:fs";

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
assert.match(
  source,
  /kind: !sourceBatches\.length\s*\?\s*"locked"\s*:\s*xinlanFiniteNumber\(batch\.quantity\) < Math\.max\(1, xinlanFiniteNumber\(e\.techCard\.beamCapacity\)\) \? "tail" : "normal"/,
  "已排产批次只作历史展示，不能进入本轮尾量处理",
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
  styles,
  /\.piece-dye-workshop-field\s*\{[\s\S]*?grid-template-columns:\s*minmax\(0, 1fr\)[\s\S]*?align-items:\s*stretch/,
  "染色适配车间的标签和下拉框必须上下排列",
);
assert.match(
  source,
  /const XINLAN_BEAM_DYE_WORKSHOPS = Object\.freeze\(\[\s*\{ code: "WS-DY-03", name: "束染车间" \}/,
  "束染工序必须提供束染车间选项",
);
assert.match(
  source,
  /if \(xinlanIsBeamDyeCard\(card\)\) return XINLAN_BEAM_DYE_WORKSHOPS/,
  "束染工序必须复用染色适配车间下拉框",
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

console.log("Xinlan batch-confirmation UI regression checks passed");
