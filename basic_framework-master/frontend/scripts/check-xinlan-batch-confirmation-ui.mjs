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
  /const configuredCapacity = Number\(e\.techCard\.beamCapacity \|\| 0\)/,
  "固定单批容量应优先使用数据库配置值",
);
assert.match(
  source,
  /const proposalIsValid = proposalItems\.length > 0[\s\S]*?proposalItems\.every/,
  "已有拆缸方案必须先校验总量和单批容量",
);
assert.match(
  source,
  /const calculatedQuantities = \[\][\s\S]*?Math\.min\(capacity, calculatedRemaining\)[\s\S]*?proposalItems\.length === calculatedQuantities\.length/,
  "拆缸方案必须符合固定容量的前满后尾规则",
);
assert.match(
  source,
  /if \(proposalIsValid\) \{[\s\S]*?else \{[\s\S]*?while \(remaining > 0\)/,
  "首次打开订单时，无效历史方案必须按未排数量重新拆缸",
);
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
  /const pendingBatches = databaseBatches\.filter\(/,
  "数据库已确认批次不能重复纳入本轮建议",
);
assert.match(
  source,
  /Number\(e\.scheduleQtyOverride \|\| e\.unplannedQty \|\| 0\)/,
  "数据库本轮排单数量必须以未排数量为准",
);
assert.match(
  source,
  /=== \"CONFIRMED\" \? \"已确认可用\" : \"方案未确认\"/,
  "数据库候选状态必须映射为原型定义的中文状态",
);
assert.match(
  source,
  /member_has_pending_batch/,
  "合缸候选必须标记成员订单是否仍有待排尾量",
);

console.log("Xinlan batch-confirmation UI regression checks passed");
