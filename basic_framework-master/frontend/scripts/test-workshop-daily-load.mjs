import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const source = readFileSync(new URL("../public/xinlan-v3.3.21/assets/js/business-analysis.js",import.meta.url),"utf8");
const start = source.indexOf("  function buildWorkshops(){");
const end = source.indexOf("  function buildShortages(){",start);
const run = new Function("devices","esc", "const allWorkshopNames=[];"+source.slice(start,end)+";return {rows:buildWorkshops(),renderDailyBars};");
const result = run([
  {workshop:"test",available:48,occupied:24,daily:[
    {date:"2026-10-29",available_minutes:1440,planned_minutes:1440},
    {date:"2026-10-30",available_minutes:1440,planned_minutes:0},
  ]},
  {workshop:"test",available:24,occupied:6,daily:[
    {date:"2026-10-29",available_minutes:720,planned_minutes:0},
    {date:"2026-10-30",available_minutes:720,planned_minutes:360},
  ]},
],value=>String(value));
assert.deepEqual(result.rows[0].bars,[66.67,16.67],"按每日可用工时加权，不能平均设备百分比");
assert.equal(result.rows[0].load,41.67);
const html = result.renderDailyBars(result.rows[0]);
assert.equal((html.match(/<i /g)||[]).length,2);
assert(html.includes("2026-10-29")&&html.includes("66.67%")&&html.includes("2026-10-30"));
assert(!source.includes("按全部方案任务时窗与停机日历统计，含试排和正式排产"));
console.log("Daily workshop weighted aggregation, dated tooltips and hidden window caption PASS");
