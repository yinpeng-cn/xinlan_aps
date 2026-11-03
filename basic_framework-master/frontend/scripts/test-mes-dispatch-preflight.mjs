import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const source=readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/p1-execution.js',import.meta.url),'utf8');
let selected=['C1'],failure='',calls=0;
const chains=[{id:'C1',batchNo:'PB-1',linkedScheduled:true},{id:'C2',batchNo:'PB-2',linkedScheduled:true}];
const exportMesCsv=async(nos,preview)=>{
  calls++;assert.equal(preview,true);assert(nos.length>0);
  if(failure==='network')throw Error('request failed');
  if(failure==='scope')selected=['C2'];
  return {ready:failure!=='invalid',batch_nos:nos,mes_connected:false};
};
const window={addEventListener(){},dispatchEvent(){},XinlanDebug:{chains,plans:[],execution:{selectedDispatchChainIds:()=>selected}},XinlanScheduleApi:{exportMesCsv}};
const memory=new Map();
vm.runInNewContext(source,{window,document:{addEventListener(){},getElementById(){return null;}},
  localStorage:{getItem:k=>memory.get(k)??null,setItem:(k,v)=>memory.set(k,v),removeItem:k=>memory.delete(k)},
  CustomEvent:class{},setTimeout(){},console,Date,alert(){}});
const api=window.XinlanP1Execution;
await api.prepareDispatch();assert.equal(calls,1);
for(const kind of ['network','scope','invalid']){
  selected=['C1'];failure=kind;await assert.rejects(api.prepareDispatch());
}
failure='';selected=[];await assert.rejects(api.prepareDispatch());
selected=['C1','missing'];await assert.rejects(api.prepareDispatch());
selected=['C1','C2'];chains[1].batchNo='PB-1';await assert.rejects(api.prepareDispatch());
chains[1].batchNo='PB-2';await api.prepareDispatch();
delete window.XinlanScheduleApi.exportMesCsv;await assert.rejects(api.prepareDispatch());
assert.equal((await api.retryDispatch('old')).ok,false);
assert.equal(api.dispatches().length,0,'CSV preview does not simulate MES receipts');
assert(chains.every(c=>c.linkedScheduled===true&&c.dispatchStatus===undefined));
console.log('CSV preflight: exact selection, server validation, network errors and no MES-state mutation PASS');

window.XinlanScheduleApi.mesDispatchHistory=async()=>[{id:'SERVER-PACKET',batchNo:'PB-1',status:'EXPORTED'}];
window.XinlanScheduleApi.mesPreparationStatus=async nos=>Object.fromEntries(nos.map(no=>[no,{
  YARN:{status:'COMPLETED',defaulted:true,source:'DEFAULT_NO_RECEIPT',actual_at:null},
  WARP:{status:'COMPLETED',defaulted:true,source:'DEFAULT_NO_RECEIPT',actual_at:null}
}]));
await api.refreshDispatchData();
assert.equal(api.dispatches()[0].id,'SERVER-PACKET');
assert(chains.every(c=>c.preparationFeedback.YARN.defaulted&&c.preparationFeedback.WARP.actual_at===null));
window.XinlanScheduleApi.mesPreparationStatus=async nos=>Object.fromEntries(nos.map(no=>[no,{
  YARN:{status:'IN_PROGRESS',defaulted:false,source:'MES',actual_at:'2026-11-01T00:00:00Z'},
  WARP:{status:'COMPLETED',defaulted:true,source:'DEFAULT_NO_RECEIPT',actual_at:null}
}]));
await api.refreshDispatchData();
assert.equal(chains[0].preparationFeedback.YARN.status,'IN_PROGRESS');
assert.equal(chains[0].preparationFeedback.YARN.defaulted,false);
assert(chains.every(c=>c.linkedScheduled===true&&c.dispatchStatus===undefined));
console.log('Server ledger history and per-stage default/real preparation feedback PASS');

const safety=readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/p0-interaction-safety.js',import.meta.url),'utf8');
const nodes=new Map();
function node(){return {textContent:'',innerHTML:'',disabled:false,className:'',style:{},
  classList:{add(){},remove(){},toggle(){}},focus(){},
  addEventListener(name,fn){this[name]=fn;},querySelector(){return node();}};}
for(const id of ['p0SafeTitle','p0SafeSub','p0SafeBody','p0SafeOk','p0SafeCancel'])nodes.set(id,node());
let dispatchAttempts=0,downloadOk=false;
const w={addEventListener(){},XinlanDebug:{chains:[],plans:[],execution:{current:()=>({successChainIds:[]})}},
  XinlanP1Execution:{dispatchCurrent:async()=>{dispatchAttempts++;return {ok:downloadOk,message:'CSV validation result'};}}};
vm.runInNewContext(safety,{window:w,document:{getElementById:id=>nodes.get(id),
  createElement:node,body:{appendChild(){}},addEventListener(){}},
  MutationObserver:class{},setTimeout(){},Date,console});
await w.XinlanP0Safety.guardLifecycle('dispatch');
assert.equal(dispatchAttempts,0,'opening confirmation must not export');
await nodes.get('p0SafeOk').click();
assert.equal(dispatchAttempts,1);assert.equal(nodes.get('p0SafeOk').disabled,false);
downloadOk=true;
await w.XinlanP0Safety.guardLifecycle('dispatch');await nodes.get('p0SafeOk').click();
assert.equal(dispatchAttempts,2);
console.log('CSV confirmation awaits actual export result and allows retry after failure PASS');
