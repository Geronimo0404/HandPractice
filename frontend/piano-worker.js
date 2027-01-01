// Local SoundFont renderer. Only the output thread consumes time.
// A seek, hand/rate change or new piece invalidates the previous PCM queue.
import {SpessaSynthProcessor,SoundBankLoader,SpessaLog} from './spessa.js';
SpessaLog.setLogLevel(false,false,false);
const quantum=128, packet=2048, capacity=24;
let sr, synth, sink, gain=1, pending, run, busy=false;
const scratch=[new Float32Array(quantum),new Float32Array(quantum)];
function failure(e){
  run=null;
  postMessage({error:e.message||String(e)});
}
async function init({url,rate,level}){
  sr=rate;
  gain=level;
  const response=await fetch(url);
  if(!response.ok)throw Error('无法读取音源文件');
  const bytes=await response.arrayBuffer();
  const head=new Uint8Array(bytes,0,12);
  if(String.fromCharCode(...head.slice(8))!=='sfbk')throw Error('需要 SF2 钢琴音源');
  const player=new SpessaSynthProcessor(sr,{effectsEnabled:false,eventsEnabled:false,decodedSampleBudget:192*1024*1024});
  await player.ready;
  const bank=SoundBankLoader.fromArrayBuffer(bytes);
  if(!bank.presets.some(p=>p.program===0&&p.bankMSB===0))throw Error('音源缺少钢琴音色（0/0）');
  player.soundBankManager.addSoundBank(bank,'piano');
  player.programChange(0,0);player.programChange(1,0);
  synth=player;
  postMessage({ready:true});
  begin();
}
function strike(e){
  if(e.v)synth.noteOn(e.h,e.p,e.v);
  else synth.noteOff(e.h,e.p);
}
function render(left,right,offset,count){
  let at=0;
  while(at<count){
    const n=Math.min(quantum,count-at);
    synth.process(left,right,offset+at,n);
    at+=n;
  }
}
function prepare(r,position){
  synth.stopAll(true);
  const edges=[],held=[];
  const toFrame=t=>Math.round((t-position)*sr/r.rate);
  r.cursor=0;r.pos=0;r.end=Math.max(1,toFrame(r.endTime));
  for(const [a,b,p,v,h] of r.notes){
    if(b<=position || a>=r.endTime)continue;
    const start=toFrame(a),end=Math.max(1,start+1,toFrame(b));
    const on={i:start,h,p,v};
    if(start<0)held.push(on);
    else edges.push(on);
    edges.push({i:Math.min(end,r.end),h,p,v:0});
  }
  // At the natural end, let the SoundFont release envelopes decay.
  // Explicit stops and loops still discard all out-of-window audio.
  if(!r.loop && r.ring)r.end+=Math.round(sr*.85);
  edges.sort((a,b)=>a.i-b.i||a.v-b.v);
  r.edges=edges;
  // Restore the decaying part of a held note, without striking it again.
  held.sort((a,b)=>a.i-b.i);
  for(let i=0;i<held.length;i++){
    strike(held[i]);
    let frames=(held[i+1]?.i??0)-held[i].i;
    while(frames>0){
      const n=Math.min(quantum,frames);
      scratch[0].fill(0);scratch[1].fill(0);
      synth.process(...scratch,0,n);
      frames-=n;
      if(!synth.voiceCount)break;
    }
  }
}
function begin(){
  if(!pending||!sink||!synth)return;
  run=pending;pending=null;
  run.sent=0;run.done=false;
  prepare(run,run.start);
  pump();
}
function limit(x){
  const z=Math.abs(x);
  return z<=.76?x:Math.sign(x)*(.76+.23*Math.tanh((z-.76)/.23));
}
function fill(r){
  const left=new Float32Array(packet),right=new Float32Array(packet);
  let offset=0;
  while(offset<packet){
    if(r.pos>=r.end){
      if(!r.loop){r.done=true;break;}
      // Keep rendering quanta aligned to the loop origin, even when
      // its length is not a multiple of the output packet size.
      if(offset)break;
      prepare(r,r.loopStart);
    }
    while(r.cursor<r.edges.length && r.edges[r.cursor].i<=r.pos)strike(r.edges[r.cursor++]);
    const stop=Math.min(r.end,r.edges[r.cursor]?.i??Infinity);
    const n=Math.min(stop-r.pos,packet-offset);
    render(left,right,offset,n);
    for(let j=0;j<n;j++){
      const i=j+offset,frame=r.pos+j;
      const env=gain*Math.min(1,frame/(sr*.002),(r.end-frame)/(sr*.005));
      left[i]=limit(left[i]*env);right[i]=limit(right[i]*env);
    }
    r.pos+=n;offset+=n;
  }
  if(!r.loop&&r.pos===r.end)r.done=true;
  r.sent++;
  sink.postMessage({id:r.id,voices:synth.voiceCount,left,right,last:r.done,count:offset},[left.buffer,right.buffer]);
}
function pump(){
  if(busy||!run||run.done||run.sent>=capacity)return;
  busy=true;
  // Yield between batches so that a seek can discard speculative work.
  setTimeout(()=>{
    busy=false;
    try{
      for(let i=0;i<3&&run&&!run.done&&run.sent<capacity;i++)fill(run);
      pump();
    }catch(e){failure(e);}
  },0);
}
onmessage=({data:d})=>{
  try{
    if(d.url){init(d).catch(failure);return;}
    if(d.port){
      sink=d.port;
      sink.onmessage=({data:id})=>{if(run?.id===id){run.sent--;pump();}};
    }else{
      run=null;
      pending=d.notes?d:null;
      synth?.stopAll(true);
    }
    begin();
  }catch(e){failure(e);}
};

