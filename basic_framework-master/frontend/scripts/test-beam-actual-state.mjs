import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const source=fs.readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/warp-beam.js',import.meta.url),'utf8');
const body=source.slice(source.indexOf('  function occupancyCell('),source.indexOf('  function occupancyTurnoverText('));
const sandbox={Date,Number,Boolean,String,
  parseOccupancyMoment:v=>v?new Date(v):null,
  shiftDays:(v,n)=>new Date(new Date(v).getTime()+n*86400000),
  fmtClock:()=> '12:00',fmtMoment:()=> 'actual release',
  occupancyOrderText:()=> 'ORDER',occupancyHoverText:()=> 'planned reservation',occupancyTurnoverText:v=>`${v}min`};
vm.createContext(sandbox);vm.runInContext(body,sandbox);
const day=new Date();day.setHours(0,0,0,0);
const cell=sandbox.occupancyCell;
assert.equal(cell({beam:{status:'使用中'},reservations:[]},day).text,'空轴');
assert.match(cell({beam:{status:'使用中'},reservations:[]},day).title,/实际空轴未确认/);
const covering={beam:{status:'空轴'},reservations:[{reserved_from:new Date(Date.now()-3600000),
  reserved_to:new Date(Date.now()+3600000),order_no:'ORDER',operation_name:'织造'}]};
assert.equal(cell(covering,day).segments[0].text,'使用中');
assert.equal(covering.beam.status,'空轴');
const release=new Date(day.getTime()+12*3600000).toISOString();
assert.match(cell({beam:{offAt:release,turnaroundMinutes:120,outsourced:true},reservations:[]},day).segments[0].title,/预计返厂/);
assert.equal(cell({beam:{actualOffAt:release},reservations:[]},day).segments.length,0,'release alone cannot fabricate execution intervals');
const past=new Date(day.getTime()-2*86400000);
const at=h=>new Date(+past+h*3600000);
for(const [operation_code,cls] of [['OP-101','dyeing'],['OP-102','dyeing'],['OP-107','dyeing'],['OP-109','mounting'],['OP-110','mounting'],['OP-001','using'],['UNKNOWN','unknown']]){
  const result=cell({reservations:[{operation_code,reserved_from:at(1),reserved_to:at(5)}]},past).segments;
  assert.equal(result[0].cls,cls);assert.equal(result[0].basis,'计划');assert.doesNotMatch(result[0].text,/^计划/);
}
for(const [status,cls] of [['AVAILABLE','free'],['DYEING','dyeing'],['FULL','dyeing'],['MOUNTING','mounting'],['OCCUPIED','using'],['TURNAROUND','repair']]){
  const result=cell({reservations:[],events:[{lifecycle_status:status,actual_from:at(1),actual_to:at(5)}]},past).segments;
  assert.equal(result[0].cls,cls);assert.match(result[0].text,/^实际/);
}
assert.equal(cell({reservations:[],events:[{lifecycle_status:'AVAILABLE',actual_from:at(1),actual_to:at(2)},
 {lifecycle_status:'DYEING',actual_from:at(2),actual_to:at(3)}]},past).segments.length,2);
assert.equal(cell({reservations:[],beam:{offAt:at(23.5),turnaroundMinutes:120}},at(24)).segments[0].cls,'repair');
const future=new Date(+day+3*86400000);
assert.equal(cell({reservations:[],events:[{lifecycle_status:'AVAILABLE',actual_from:future,actual_to:new Date(+future+3600000)}]},future).segments.length,0);
console.log('PASS: five lifecycle colors, planned/actual evidence, multiple stages, midnight turnaround, future and unknown boundaries');
