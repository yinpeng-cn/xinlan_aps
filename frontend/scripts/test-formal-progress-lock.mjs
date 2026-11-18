import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const source = readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/plan-schedule.js', import.meta.url), 'utf8');
const nodes = new Map();
const e = (id) => {
  if (!nodes.has(id)) {
    const classes = new Set();
    nodes.set(id, {style:{}, classList:{
      add: (name) => classes.add(name),
      remove: (name) => classes.delete(name),
      contains: (name) => classes.has(name),
    }});
  }
  return nodes.get(id);
};
const ctx=vm.createContext({e, g:null});
vm.runInContext(source.slice(source.indexOf('  function Je('), source.indexOf("  window.addEventListener('xinlan:schedule-backend-applied'")),ctx);
ctx.Je('正式排产进度','working',()=>false);
ctx.xinlanSetFormalProgressLocked(true);
assert.equal(e('modalClose').hidden,true);
assert.equal(e('modalCancel').style.display,'none');
assert.equal(e('modalConfirm').disabled,true);
ctx.Fe();
ctx.Je('another title','overwrite',()=>true);
assert.equal(e('modalMask').classList.contains('open'),true);
assert.equal(e('modalTitle').textContent,'正式排产进度');
ctx.xinlanSetFormalProgressLocked(false);
ctx.Fe();
assert.equal(e('modalMask').classList.contains('open'),false);
assert.equal(e('modalClose').hidden,false);
assert.equal(e('modalConfirm').disabled,false);
console.log('PASS: the progress modal cannot be closed, confirmed or replaced in flight, and unlocks on completion');
