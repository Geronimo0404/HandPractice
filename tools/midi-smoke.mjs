import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const src = name=>readFileSync(new URL('../frontend/'+name,import.meta.url),'utf8');
const {WaitSequence,PianoInput}=vm.runInNewContext(src('wait-mode.js')+'\n'+src('midi-input.js')+'\n;({WaitSequence,PianoInput})');
const event=(p,a,b,h='R')=>({p,a,b,h,release:b});
let s=new WaitSequence([event(48,0,3,'L'),event(60,0,1),event(60,1,2),event(64,2,3)]);
const key=(pitch,value=96,channel=0)=>s.input([144+channel,pitch,value],true);
assert.equal(key(48),false);
assert.equal(key(59),false);
assert.equal(key(60),false);
assert.equal(key(59,0),true);
s.reset(1);
assert.equal(key(60),false);
assert.equal(key(60,84,1),false);
assert.equal(key(60,0),false);
assert.equal(key(60),false);
key(60,0,1);
s.input([128,60,64],true);
assert.equal(key(60),true);
s.reset(2);
key(48,0);
assert.equal(key(64),false);
assert.equal(key(48),true);
assert.equal(s.input([176,64,127],true),false);
console.log('Repeat, multiple channels, chord, hold and correction PASS');
for(const name of ['AMinor','Study','Wide','Ties','Repetition','Accidentals','Glissando']){
  const d=JSON.parse(name==='AMinor'?src(name+'.json'):readFileSync(new URL('./fixtures/generated/'+name+'.json',import.meta.url),'utf8'));
  for(const hands of ['R','L','LR']){
    const events=d.events.filter(e=>hands.includes(e.h));
    s=new WaitSequence(events);
    for(let i=0;i<s.steps.length;i++){
      s.reset(i);
      const goal=s.target;
      for(const p of [...s.keys.keys()])if(!goal.hold.has(p))key(p,0);
      const missing=[...goal.hold.keys()].filter(p=>!s.keys.has(p));
      for(const p of missing)assert.equal(key(p),false);
      let j=0;
      for(const p of goal.attack.keys())assert.equal(key(p),++j===goal.attack.size);
    }
    assert.equal(s.steps.reduce((n,g)=>n+g.attack.size,0),events.length);
  }
  console.log(name,'all attacks PASS');
}
s=new WaitSequence([event(50,0,4),event(55,1,2),event(57,2,3)],1,2);
assert.equal(s.steps.length,1);
assert.equal(key(55),false);
assert.equal(key(50),true);
assert.equal(s.at(1),0);
assert.equal(s.at(1.5),1);
console.log('Loop boundaries and held note at seek PASS');
