import assert from 'node:assert/strict';
import vm from 'node:vm';
import {readFileSync,existsSync} from 'node:fs';
const ctx=vm.createContext({console,floorIndex:(xs,t)=>{let i=0;while(i+1<xs.length&&xs[i+1]<=t)i++;return i;}});
vm.runInContext(readFileSync(new URL('../frontend/motionbuffer.js',import.meta.url),'utf8'),ctx);
const run=v=>vm.runInContext(v,ctx);
run(`
const data={times:[0,1,2,3,4,5],duration:5,events:[{eventId:1,h:"L",a:0,b:5,release:5}],hands:["L","R"],paths:{L:Array(6),R:Array(6)},blocks:[[0,3],[3,5]],failed:[]};
const m=new MotionBuffer(data);
function rows(n){return Array.from({length:n},()=>Array(91).fill(0))}
m.install("L",0,3,rows(4));m.install("R",0,3,rows(4));
// Bad shared frame 3, mark both adjacent intervals.
m.rejectIntervals({L:[[2,4]]});
m.install("L",3,5,rows(3));m.install("R",3,5,rows(3));
`);
assert.deepEqual(Array.from(run('m.byHand.L')),[1,1,2,2,1]);
assert.deepEqual(Array.from(run('m.byHand.R')),[1,1,1,1,1]);
assert.equal(run('m.rejectIntervals({L:[[1,99]]})'),false);
assert.equal(run('m.state("L",1.2)'),1);
assert.equal(run('m.state("L",2.2)'),2);
assert.equal(run('m.state("L",4.2)'),1);
// Legacy and audio-only failure must remain conservative.
assert.equal(run('m.rejectIntervals(undefined)'),false);
run('m.rejectEvents([1])');
assert.deepEqual(Array.from(run('m.byHand.L')),[2,2,2,2,2]);
run(`const legacy=new MotionBuffer({...data,blocks:null,failed:[1]});`);
assert.equal(run('legacy.state("L",0.5)'),2);
console.log('localized masks, seam propagation, other hand unaffected, legacy fallback PASS');
if(process.argv[2]&&existsSync(process.argv[2])){
 ctx.real=JSON.parse(readFileSync(process.argv[2],'utf8'));
 run(`const d={...real,hands:["L","R"],paths:{L:Array(real.times.length),R:Array(real.times.length)},blocks:[real.span],failed:[]};
 const local=new MotionBuffer(d);
 for(const h of d.hands)local.install(h,...real.span,real.block.paths[h]);
 local.rejectIntervals(real.block.invalidIntervals);`);
 assert.equal(run('local.state("L",30.6)'),1);
 assert.equal(run('local.state("L",31.974)'),2);
 assert.equal(run('local.state("R",31.974)'),1);
 assert.equal(run('local.state("L",32.15)'),1);
 console.log('Believe me: 30.6s left hand visible, actual invalid sample hidden, right hand unaffected, recovery PASS');
}
