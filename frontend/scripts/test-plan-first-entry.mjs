import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const listeners=new Map(),requests=[];
const window={localStorage:{getItem:()=>null},sessionStorage:{getItem:()=>null},
  addEventListener:(name,fn)=>{const list=listeners.get(name)||[];list.push(fn);listeners.set(name,list);},
  dispatchEvent(){},setTimeout};
const document={body:{dataset:{planMode:'overview'}},getElementById:()=>null,addEventListener(){}};
const fetch=async url=>{requests.push(url);return {ok:true,json:async()=>({data:url.includes('/overview')?{plan_ids:[3],plans:[{id:3,status:'CONFIRMED'}],tasks:[]}:[]})};};
vm.runInNewContext(fs.readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/schedule-api.js',import.meta.url),'utf8'),
  {window,document,fetch,AbortSignal,URLSearchParams,CustomEvent:class{constructor(name,options){this.type=name;this.detail=options.detail;}},setTimeout,console});
const enter=mode=>{for(const fn of listeners.get('xinlan:module-changed')||[])fn({detail:mode});};
const settle=()=>new Promise(setImmediate);
assert.equal(requests.length,0,'home must not eagerly query scheduling');
enter({name:'plan',mode:'pending'});enter({name:'business-analysis',mode:'monitor'});await settle();
assert.equal(requests.length,0,'pending batches and monitor do not load schedule tasks');
enter({name:'plan',mode:'overview'});enter({name:'plan',mode:'overview'});await settle();
assert.equal(requests.filter(x=>x.includes('/overview')).length,1,'first entry triggers exactly one in-flight overview');
assert.equal(requests.filter(x=>x.includes('/tasks')).length,2,'overview loads both workshops');
requests.length=0;
enter({name:'plan',mode:'weaving'});await settle();
assert.equal(requests.filter(x=>x.includes('/overview')).length,1);
assert.equal(requests.filter(x=>x.includes('/tasks')).length,1,'single workshop entry avoids the other workshop');
assert(requests.find(x=>x.includes('/tasks')).includes(encodeURIComponent('织造')));
console.log('PASS: first plan entry loads data, duplicate entry deduplicates, unrelated pages stay lazy');
