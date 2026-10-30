import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const source=fs.readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/warp-beam.js',import.meta.url),'utf8');
const body=source.slice(source.indexOf('  function occupancyCell('),source.indexOf('  function occupancyTurnoverText('));
const sandbox={Date,Number,Boolean,
  parseOccupancyMoment:v=>v?new Date(v):null,
  shiftDays:(v,n)=>new Date(new Date(v).getTime()+n*86400000),
  fmtClock:()=> '12:00',fmtMoment:()=> 'actual release',
  occupancyHoverText:()=> 'planned reservation',occupancyTurnoverText:v=>`${v}min`};
vm.createContext(sandbox);vm.runInContext(body,sandbox);
const day=new Date();day.setHours(0,0,0,0);
const cell=sandbox.occupancyCell;
assert.equal(cell({beam:{status:'使用中'},reservations:[]},day).text,'无预占');
const covering={beam:{status:'空轴'},reservations:[{reserved_from:new Date(Date.now()-3600000),
  reserved_to:new Date(Date.now()+3600000),order_no:'ORDER',operation_name:'织造'}]};
assert.equal(cell(covering,day).text,'正式预占 · ORDER');
assert.equal(covering.beam.status,'空轴');
const release=new Date(day.getTime()+12*3600000).toISOString();
assert.match(cell({beam:{offAt:release,outsourced:true},reservations:[]},day).text,/预计返厂/);
assert.match(cell({beam:{actualOffAt:release,outsourced:true},reservations:[]},day).text,/^返厂/);
assert.match(cell({beam:{offAt:release},reservations:[]},day).text,/预计了机/);
console.log('PASS: reservation windows never fabricate physical lifecycle; outsourced release labels');
