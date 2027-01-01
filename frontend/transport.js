// The score and animation read the audio device's consumed-frame clock.
// Scheduling, note release, loop wrap and synthesis never wait for a draw.
class Instrument {
  constructor(){
    this.rev=0;
    this.voiceCount=0;
    this.lastClock=null;
    this.banks=HandPracticeAPI.banks().then(banks=>{
      if(!banks.length)throw Error('找不到钢琴音源，请检查 soundfonts 文件夹。');
      const list=$('bank');
      for(const item of banks)list.add(new Option(item.name,item.url));
      $('bankRow').hidden=banks.length<2;
      list.onchange=()=>{transport.pause();this.open(banks[list.selectedIndex]);};
      this.open(banks[0]);
    }).catch(e=>this.fail(e));
  }
  fail(e){
    this.failure=e.message||String(e);
    if(transport.playing&&!transport.wait?.active){
      transport.pause();
      dialog('钢琴音源载入失败');
      content.textContent=this.failure;
    }
  }
  open(bank){
    this.worker?.terminate();
    this.failure=null;this.loaded=false;
    const w=this.worker=new Worker('piano-worker.js',{type:'module'});
    w.onmessage=({data})=>{
      if(w!==this.worker)return;
      if(data.error)this.fail(Error(data.error));
      if(data.ready)this.loaded=true;
    };
    w.onerror=e=>{if(w===this.worker)this.fail(Error(e.message||'音频线程无法启动'));};
    w.postMessage({...bank,rate:48000});
    if(this.node)this.connect();
  }
  connect(){
    const {port1,port2}=new MessageChannel();
    this.node.port.postMessage({port:port1},[port1]);
    this.worker.postMessage({port:port2},[port2]);
  }
  enable(){
    if(!this.ac){
      this.ac=new AudioContext({sampleRate:48000,latencyHint:'interactive'});
      this.init=this.ac.audioWorklet.addModule('piano-output.js').then(()=>{
        const node=this.node=new AudioWorkletNode(this.ac,'piano-output',{
          numberOfInputs:0,numberOfOutputs:1,outputChannelCount:[2]});
        node.port.onmessage=({data})=>{
          if(data.id!==this.rev)return;
          if(!this.lastClock)$("play").removeAttribute("aria-busy");
          this.lastClock=data;this.voiceCount=data.voices;
        };
        node.onprocessorerror=()=>this.fail(Error('声音输出中断，请重新载入。'));
        node.connect(this.ac.destination);
        if(this.worker)this.connect();
      });
    }
    return Promise.all([this.ac.resume(),this.init,this.banks]);
  }
  stop(){
    const id=++this.rev;
    this.node?.port.postMessage({id});
    this.worker?.postMessage({id});
    this.lastClock=null;
    this.spec=null;
    this.voiceCount=0;
    $("play").removeAttribute("aria-busy");
  }
  start(owner){
    this.stop();
    const id=++this.rev;
    $("play").setAttribute("aria-busy","true");
    const [loopStart,endTime]=owner.window();
    const spec=this.spec={id,ring:true,rate:owner.rate,start:owner.t,loopStart,endTime,
      loop:!!(owner.loop&&owner.interval)};
    const notes=owner.audible.filter(e=>e.a<endTime&&(e.artEnd??e.b)>(spec.loop?loopStart:owner.t))
      .map(e=>[e.a,e.artEnd??e.b,e.p,Math.max(1,Math.min(127,Math.round(e.v??80))),e.h==='R'?1:0]);
    this.enable().then(()=>{
      if(this.rev!==id)return;
      if(this.failure)throw Error(this.failure);
      this.node.port.postMessage({id});
      this.worker.postMessage({...spec,notes});
    }).catch(e=>{if(id===this.rev)this.fail(e);});
  }
  read(){
    const c=this.lastClock,s=this.spec;
    if(!c||!s)return null;
    const samples=c.frames+Math.max(-512,Math.min(512,(this.ac.currentTime-c.time)*48000));
    const plain=s.start+Math.max(0,samples)*s.rate/48000;
    if(c.end||(!s.loop&&plain>=s.endTime))return {t:s.endTime,end:true};
    if(s.loop&&plain>=s.endTime)return {t:s.loopStart+(plain-s.endTime)%(s.endTime-s.loopStart)};
    return {t:Math.min(s.endTime,plain)};
  }
}
class Transport {
  constructor(onFrame) {
    this.enabled={L:true,R:true};
    this.t=0;this.rate=1;this.playing=false;
    this.loop=false;this.interval=null;
    this.audio=new Instrument();
    this.onFrame=onFrame;
    const run=()=>{
      requestAnimationFrame(run);
      if(this.playing)this.tick();
    };
    requestAnimationFrame(run);
  }
  load(track,start=0){
    this.playing=false;
    this.track=track;
    this.t=Math.min(track.duration,Math.max(0,start));
    this.loop=false;this.interval=null;
    this.setHands({L:true,R:true});
    this.jump(start);
  }
  setHands(enabled){
    this.enabled=enabled;
    this.audible=this.track.events.filter(e=>enabled[e.h]);
    // An active practice advances through the new hand's rests on its own clock.
    this.wait?.rebuild(true);
    if(this.playing&&!this.wait?.active)this.audio.start(this);else this.audio.stop();
  }
  window(){return this.loop&&this.interval?this.interval:[0,this.track.duration];}
  jump(t,follow=true){
    this.t=Math.min(this.track.duration,Math.max(0,t));
    this.onLocate?.();
    focusMotion(this.t);
    this.wait?.locate();
    if(this.playing&&!this.wait?.active)this.audio.start(this);
    else this.audio.stop();
    this.refresh(follow);
  }
  refresh(follow=true){
    if(this.playing&&!this.wait?.active&&!this.audio.spec)this.audio.start(this);
    prioritize(this.t);
    this.onFrame(this.t,follow);
  }
  pause(explicit=false){
    if(this.playing&&!this.wait?.active)this.t=this.audio.read()?.t??this.t;
    this.playing=false;
    this.wait?.pause(explicit);
    this.audio.stop();
    if(this.track)this.refresh(false);
  }
  toggle(){
    if(this.playing)return this.pause(true);
    const [a,b]=this.window();
    if(this.t>=b||this.t<a)this.jump(a);
    if(this.wait)this.wait.locked=false;
    this.playing=true;
    try{this.audio.start(this);}catch(e){this.audio.fail(e);}
    this.refresh();
  }
  tick(){
    if(this.wait?.active)return this.wait.tick();
    const clock=this.audio.read();
    if(!clock)return;
    if(clock.t<this.t-.001)this.onLocate?.();
    this.t=clock.t;
    if(clock.end){this.playing=false;this.wait?.locate()}
    this.refresh();
  }
}

