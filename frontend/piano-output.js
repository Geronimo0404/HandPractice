// AudioWorklet consumes only already-rendered stereo PCM. Count frames
// actually played, never advance the score during a worker underrun.
class Output extends AudioWorkletProcessor {
  constructor(){
    super();
    this.queue=[];this.id=-1;this.l=this.r=0;this.fade=0;
    this.port.onmessage=({data:d})=>{
      if(d.port){
        this.source=d.port;
        this.source.onmessage=({data:x})=>{
          if(x.id===this.id)this.queue.push(x);
          else if(x.id>this.id)this.future=(this.future||[]).filter(q=>q.id===x.id).concat(x);
        };
        return;
      }
      this.id=d.id;
      this.queue=(this.future||[]).filter(q=>q.id===d.id);
      this.future=(this.future||[]).filter(q=>q.id>d.id);
      this.frames=0;this.underruns=0;this.pos=0;this.waiting=true;this.starved=false;
      this.fade=192;
    };
  }
  process(inputs,outputs){
    const [l,r]=outputs[0];
    if(this.waiting&&(this.queue.length>=4||this.queue.at(-1)?.last))this.waiting=false;
    let n=0,end=false;
    while(!this.waiting&&n<l.length&&this.queue.length){
      const p=this.queue[0], take=Math.min(l.length-n,p.count-this.pos);
      this.voices=p.voices;
      for(let i=0;i<take;i++){
        l[n]=p.left[this.pos];r[n++]=p.right[this.pos++];
      }
      if(this.pos===p.count){
        this.queue.shift();this.source.postMessage(this.id);this.pos=0;
        if(p.last){end=true;break;}
      }
    }
    if(n){
      this.fade=0;
      if(!this.frames||end||this.frames%512===0)
        this.port.postMessage({id:this.id,voices:this.voices,underruns:this.underruns,frames:this.frames+n,time:currentTime+n/sampleRate,end});
      this.frames+=n;
      this.l=l[n-1];this.r=r[n-1];
      if(!this.queue.length){
        this.waiting=true;
        this.starved=!end;
      }
    }else if(this.starved){
      this.starved=false;
      this.underruns++;
    }else if(this.fade>0){
      for(let j=0;j<l.length&&this.fade;j++){
        const a=--this.fade/192;l[j]=this.l*a;r[j]=this.r*a;
      }
    }
    return true;
  }
}
registerProcessor('piano-output',Output);

