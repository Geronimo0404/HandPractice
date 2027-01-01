// Listen on one input only. Do not open outputs or request SysEx.
class PianoInput {
  constructor(change,receive){
    this.change=change;
    this.receive=receive;
    this.generation=0;
  }
  list(){
    return [...(this.access?.inputs.values()||[])].filter(p=>p.state==='connected');
  }
  async start(){
    if(this.access)return this.select(this.preferred);
    const gen=++this.generation;
    if(!navigator.requestMIDIAccess){
      this.change(null,'浏览器不支持 MIDI');
      return;
    }
    this.change(null,'正在连接…');
    try{
      const access=await navigator.requestMIDIAccess({sysex:false});
      if(gen!==this.generation)return;
      this.access=access;
      access.onstatechange=event=>{
        if(event.port.type!=='input'||this.access!==access)return;
        const ports=this.list();
        if(this.port && ports.includes(this.port))this.change(this.port);
        else if(!this.opening || !ports.includes(this.opening))this.select(this.preferred);
      };
      await this.select(this.preferred);
    }catch(e){
      if(gen===this.generation)this.change(null,
        ['SecurityError','NotAllowedError'].includes(e.name)?'未获 MIDI 权限':
        e.name==='NotSupportedError'?'当前环境不支持 MIDI':'无法连接 MIDI');
    }
  }
  release(){
    const old=this.port;
    this.port=null;
    if(old){
      old.onmidimessage=null;
      old.close().catch(()=>{});
    }
  }
  async select(id){
    const ports=this.list();
    const next=ports.find(p=>p.id===id)
      || ports.find(p=>/piano|piaggero|keyboard/i.test(p.name))
      || ports[0];
    if(next && this.port===next)return;
    const gen=++this.generation;
    this.release();
    this.opening=next;
    if(!next){
      this.change(null,'未连接');
      return;
    }
    this.change(null,'正在连接…');
    try{
      await next.open();
      if(gen!==this.generation){
        if(this.opening!==next&&this.port!==next)next.close().catch(()=>{});
        return;
      }
      this.opening=null;
      this.preferred=next.id;
      this.port=next;
      next.onmidimessage=event=>{
        if(this.port===next && gen===this.generation)this.receive(event.data);
      };
      this.change(next);
    }catch(e){
      if(gen!==this.generation)return;
      this.opening=null;
      this.change(null,'无法打开 MIDI 输入');
    }
  }
  stop(){
    ++this.generation;
    if(this.access)this.access.onstatechange=null;
    this.access=this.opening=null;
    this.release();
  }
}
