import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
const code=readFileSync(new URL('../frontend/framing.js', import.meta.url),'utf8');
let wall=0;
const Camera=vm.runInNewContext(code+'\nLessonCamera',{performance:{now:()=>wall},
    smooth:x=>Math.max(0,Math.min(1,x)), RELIABLE:1, floorIndex:()=>0});
function pan(side,rate,hz=60) {
  wall=0;
  let pos,look;
  const hand={side:'R',positions:[400,0,0],offset:3,frames:[[400]],
    obj:{visible:true,geometry:{index:{array:[]}}}};
  const st={t:0,cameraPlaying:true,view:side,enabled:{R:true},cx:600,hands:[hand],
    data:{events:[],motion:{state:()=>1},notation:{chords:[]}},
    cam:{up:{set(){}},position:{set(...x){pos=x}},lookAt(...x){look=x},updateProjectionMatrix(){}}};
  const camera=new Camera(st), frame=()=>camera.frame(1000,600);
  const {x,width}=frame(),initial=[...pos.slice(1),...look.slice(1)];
  hand.frames[0][0]=648;
  const samples=[];
  for(let i=1;i<=hz/2;i++){
    wall=i*1000/hz;
    st.t+= (Array.isArray(rate)?rate[+(i>hz/4)]:rate)/hz;
    // Same future wrist, stationary current contact, no hard edge clamp.
    const f=frame();
    assert.equal(f.width,width);
    assert.deepEqual([...pos.slice(1),...look.slice(1)],initial);
    assert.equal(pos[0],look[0]);
    samples.push(f.x);
  }
  assert(samples[0]>x && samples.at(-1)>samples[0]);
  assert.equal(frame().x,samples.at(-1));
  st.cameraPlaying=false;frame();wall+=20000;st.cameraPlaying=true;
  assert.equal(frame().x,samples.at(-1));
  hand.positions[0]=hand.frames[0][0]=900;
  camera.reset=true;st.t=70;
  assert.equal(frame().x,900);
  hand.positions[0]=hand.frames[0][0]=350;
  camera.reset=true;st.t=0;
  assert.equal(frame().x,350);
  return samples;
}
for(const side of [0,1]){
  const ref=pan(side,1);
  for(const rate of [.5,.75,2,[.5,2]])assert.deepEqual(pan(side,rate),ref);
  for(const hz of [30,120])assert(Math.abs(pan(side,1,hz).at(-1)-ref.at(-1))<1e-8);
  console.log('Pan, rate changes, fixed lens, pause, seeks OK',side,ref.at(-1));
}
