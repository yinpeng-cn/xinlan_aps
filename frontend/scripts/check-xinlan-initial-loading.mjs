import assert from "node:assert/strict";
import fs from "node:fs";

const files = {
  entry: fs.readFileSync(new URL("../src/views/module_xinlan/prototype/index.vue", import.meta.url), "utf8"),
  customer: fs.readFileSync(new URL("../public/xinlan-v3.3.21/assets/js/customer-master.js", import.meta.url), "utf8"),
  order: fs.readFileSync(new URL("../public/xinlan-v3.3.21/assets/js/order-management.js", import.meta.url), "utf8"),
  process: fs.readFileSync(new URL("../public/xinlan-v3.3.21/assets/js/process-data.js", import.meta.url), "utf8"),
  schedule: fs.readFileSync(new URL("../public/xinlan-v3.3.21/assets/js/schedule-api.js", import.meta.url), "utf8"),
  production: fs.readFileSync(new URL("../public/xinlan-v3.3.21/assets/js/plan-schedule.js", import.meta.url), "utf8"),
};

assert.match(files.entry, /xinlan-initial-loading/);
assert.match(files.entry, /xinlan:initial-data-ready/);
for (const [name, source] of Object.entries(files).slice(1)) {
  assert.match(source, /xinlan:initial-data-ready/, `${name} must report initial data readiness`);
}
console.log("Xinlan initial loading regression checks passed");
