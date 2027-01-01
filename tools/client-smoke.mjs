// Exercise the real frontend gateway against a running service (Node 18+).
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
const base = process.argv[2];
const page = await (await fetch(base)).text();
const token = page.match(/name="local" content="([^"]+)"/)[1];
const ctx = vm.createContext({document:{querySelector:()=>({content:token})},
  fetch:(url,options={})=>fetch(new URL(url,base),{...options,headers:{...options.headers,Origin:new URL(base).origin}})});
vm.runInContext(readFileSync(new URL('../frontend/api.js',import.meta.url),'utf8')+'\nglobalThis.api=HandPracticeAPI;',ctx);
const api = ctx.api;
const fixture = JSON.parse(readFileSync(new URL('./fixtures/accidentals.json',import.meta.url),'utf8'));
const rig = await api.resource('rig');
assert(rig.L && rig.R);
assert((await api.banks()).length>0);
const job = (await api.compile(fixture.request)).job;
assert(job);
await api.priority({job,position:0,revision:1});
let header,seen=0;
for(let i=0;i<600;i++){
  const msg=await api.poll({job,header:!!header,seen,position:0,revision:1});
  if(msg.header){header=msg.header;assert.deepEqual(header,fixture.header);}
  if(msg.data){assert.deepEqual({block:msg.block,data:msg.data},fixture.blocks[seen]);seen++;}
  if(msg.done&&seen===fixture.blocks.length)break;
  await new Promise(r=>setTimeout(r,100));
}
assert.equal(seen,fixture.blocks.length);
const practice={time:0.1,rate:1,view:0,enabled:{L:true,R:true},loop:null};
const {id}=await api.remember({job,practice});
assert((await api.checkpoint({id,seq:1,practice:{...practice,time:.2}},true)).saved);
assert.equal((await api.resume()).practice.time,.2);
assert((await api.cancel({job},true)).cancelled);
console.log('Real frontend API adapter: resources, jobs, priority, persistence and cancel PASS');
