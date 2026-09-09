import assert from "node:assert/strict";
import fs from "node:fs";

const plan = fs.readFileSync(new URL("../public/xinlan-v3.3.21/assets/js/plan-schedule.js", import.meta.url), "utf8");
const api = fs.readFileSync(new URL("../public/xinlan-v3.3.21/assets/js/schedule-api.js", import.meta.url), "utf8");
const appShell = fs.readFileSync(new URL("../public/xinlan-v3.3.21/assets/js/app-shell.js", import.meta.url), "utf8");
const overviewCss = fs.readFileSync(new URL("../public/xinlan-v3.3.21/assets/css/aps-closed-loop-fixes.css", import.meta.url), "utf8");

assert.match(plan, /if \(t === d && !a && !n\) return;/);
assert.match(api, /Date\.now\(\) - latestOverviewAt < 1500/);
assert.match(api, /if \(mode === "weaving" \|\| mode === "dye"\)/);
const planSubmenuHandler = appShell.match(/document\.querySelectorAll\("\.plan-submenu-item"\)[\s\S]{0,240}/)?.[0] || "";
assert.match(planSubmenuHandler, /currentName!=="plan"/);
assert.match(planSubmenuHandler, /show\("plan",item\.dataset\.workshopMode\|\|""\)/);
assert.doesNotMatch(plan, /xinlanBackendWorkshopTaskCounts\[workshopKey\][\s\S]{0,700}try \{ we\(\); \} catch/);
assert.match(plan, /function Pt\(\) \{[\s\S]{0,220}if \("overview" === d\)[\s\S]{0,100}else \{[\s\S]{0,100}Ce\(\);[\s\S]{0,100}xe\(\);[\s\S]{0,100}qe\(\);/);
assert.match(plan, /refresh: \(\) => \{ Pt\(\); \}/);
assert.doesNotMatch(plan, /try \{ ce\(\); we\(\); Ce\(\); Pt\(\); \} catch/);
assert.match(plan, /function ce\(\) \{\s*if \("pending" === d\) pt\(\);/);
assert.match(plan, /\.slice\(overviewVirtualStart, overviewVirtualEnd\)\s*\.map\(\(e, h\) =>/);
assert.match(plan, /requestAnimationFrame\(\(\) => \{[\s\S]{0,180}\"overview\" === d && ce\(\);/);
assert.match(plan, /function xinlanApplyOverviewVirtualSpacers\(count, list\)/);
assert.match(overviewCss, /\.linkage-panel\.readable \.linkage-row\{[\s\S]{0,180}content-visibility:auto;[\s\S]{0,80}contain-intrinsic-size:134px;/);
assert.match(overviewCss, /\.linkage-panel\.readable \.overview-virtual-spacer\{/);
console.log("Xinlan navigation performance regression checks passed");
