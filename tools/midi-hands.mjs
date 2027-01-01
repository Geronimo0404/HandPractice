import vm from 'node:vm';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
let ms=0;
const source=['transport','wait-mode'].map(n=>readFileSync(new URL('../frontend/'+n+'.js',import.meta.url),'utf8')).join('\n');
const {Transport,WaitMode}=vm.runInNewContext(source+'\n;({Transport,WaitMode})',{performance:{now:()=>ms},focusMotion(){},prioritize(){}});
const o=Object.create(Transport.prototype);
const ev=(h,p,a,b)=>({h,p,a,b,release:b});
Object.assign(o,{t:0,rate:1,playing:false,track:{duration:5,events:[
 ev('L',72,0,3),ev('R',48,0,1),ev('R',55,0,1),
 ev('L',67,1,1.5),ev('L',67,1.5,2),ev('R',72,2,2.5),ev('R',72,2.5,3),
 ev('L',60,3,4),ev('R',60,3,4),ev('R',64,3,4),ev('L',55,4,5)
]},audio:{stop(){},start(){throw Error('Unexpected demonstration')}},onFrame(){}});
const w=o.wait=new WaitMode(o);w.connected=true;
const mode=(h)=>o.setHands({L:h.includes('L'),R:h.includes('R')});
const key=(p,v=100)=>w.message([144,p,v]),up=p=>key(p,0);
const next=(dt)=>{ms+=dt*1000;o.tick()};
const group=()=>[...w.target.attack.keys()];
mode('L');key(72);mode('R');assert.deepEqual(group(),[48,55]);up(72);
mode('R');key(48);assert.equal(w.sequence.index,0);key(55);up(48);up(55);
next(1.6);assert.equal(o.t,1.6);next(1);assert.equal(o.t,2);
assert.equal(w.target.hold.size,0);key(72);next(1);assert.equal(o.t,2.5);key(72);
assert.equal(w.sequence.index,2);up(72);key(72);next(1);up(72);
assert.deepEqual(group(),[60,64]);key(64);key(72);
mode('L');assert.ok(w.active&&o.playing);assert.deepEqual([...w.pressed.keys()],[64,72]);
assert.equal(w.sequence.wrong.size+w.sequence.struck.size,0);assert.deepEqual(group(),[60]);
up(64);up(72);key(60);up(60);next(1);assert.deepEqual(group(),[55]);
o.jump(0);mode('LR');assert.deepEqual(group(),[72,48,55]);key(72);mode('L');
assert.deepEqual(group(),[72]);key(72);assert.equal(w.sequence.index,0);up(72);key(72);
next(1);up(72);key(67);assert.equal(w.sequence.index,1);key(72);up(67);next(.5);
key(67);up(67);next(1);assert.equal(o.t,2.5);next(1);assert.equal(o.t,3);
assert.deepEqual(group(),[60]);up(72);key(60);up(60);next(.3);mode('R');
assert.equal(w.target,undefined);next(2);assert.ok(!o.playing);
console.log('Crossed pitches, unequal rhythms, rests, held chords, repeats, same-pitch overlap, active switching PASS');
