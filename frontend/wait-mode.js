// Attack times are on the existing base score clock. Physical keys and
// demonstration frames never share state. No MIDI clock, output or pedal.
class WaitSequence {
  constructor(events,start=0,end=Infinity,enabled=null){
    this.steps=[];
    const live=new Map();
    const sorted=events.filter(e=>(!enabled||enabled[e.h]===true) && e.a<end && (e.release??e.b)>start)
      .sort((a,b)=>a.a-b.a);
    for(const e of sorted){
      let group=this.steps.at(-1);
      if(!group || e.a-group.t>1e-6){
        for(const [p,n] of live)if((n.release??n.b)<=e.a+1e-6)live.delete(p);
        group={t:e.a,attack:new Map(),hold:new Map(live)};
        this.steps.push(group);
      }
      group.attack.set(e.p,e);
      group.hold.delete(e.p);
      const prev=live.get(e.p);
      if(!prev || (prev.release??prev.b)<(e.release??e.b))live.set(e.p,e);
    }
    this.steps=this.steps.filter(g=>g.t>=start-1e-6);
    this.index=0;
    this.keys=new Map(); // pitch -> channels physically down
    this.reset(0);
  }
  get target(){return this.steps[this.index]}
  at(t){
    let lo=0,hi=this.steps.length;
    while(lo<hi){
      const mid=(lo+hi)>>>1;
      if(this.steps[mid].t<t-1e-6)lo=mid+1;else hi=mid;
    }
    return lo;
  }
  reset(index){
    this.index=index;
    // A key carried in from a previous step may satisfy a hold, never
    // a fresh attack. Ignore trailing releases from a correct chord.
    this.struck=new Set();
    this.wrong=new Set();
  }
  input(data,armed){
    if(!data||data.length!==3)return false;
    const [status,p,v]=data,op=status&240,ch=1<<(status&15);
    if((op!==144&&op!==128)||p>127||v>127)return false;
    const prev=this.keys.get(p)||0,down=op===144&&v>0;
    const next=down?prev|ch:prev&~ch;
    if(next)this.keys.set(p,next);else this.keys.delete(p);
    if(!!next===!!prev)return false;
    if(!next){
      this.struck.delete(p);
      this.wrong.delete(p);
    }
    const goal=this.target;
    if(!armed || !goal)return false;
    if(next){
      if(goal.attack.has(p))this.struck.add(p);
      else if(!goal.hold.has(p))this.wrong.add(p);
    }
    if(this.wrong.size || this.struck.size!==goal.attack.size)return false;
    for(const p of goal.hold.keys())if(!this.keys.has(p))return false;
    return true;
  }
}

// Transport owns play/pause/seek. Wait mode advances up to the next attack
// only. A player moving ahead of the demonstration can skip the travel time.
class WaitMode {
  constructor(owner){
    this.owner=owner;
    this.active=false;
    this.connected=false;
    this.locked=false;
  }
  // Colour is derived directly from physical channel state, never grading.
  get pressed(){return this.sequence?.keys}
  rebuild(switching=false){
    const o=this.owner;
    if(!o.track)return;
    const old=this.sequence;
    // Filter attacks BEFORE computing holds or merging equal pitches.
    const s=this.sequence=new WaitSequence(o.track.events,...o.window(),o.enabled);
    // Preserve only physical key-down bits to require a fresh attack.
    if(old)s.keys=new Map(old.keys);
    this.locate(true,switching&&this.active);
  }
  locate(unlock=true,forwardOnly=false){
    if(unlock)this.locked=false;
    const o=this.owner,s=this.sequence;
    if(!s)return;
    let i=s.at(o.t);
    // A pause within a sounding attack should let the student play it.
    // Never rewind to an expired chord or back across a loop boundary.
    const prev=s.steps[i-1];
    if(!forwardOnly && prev && (!s.steps[i]||s.steps[i].t>o.t+1e-6) &&
        [...prev.attack.values(),...prev.hold.values()].every(e=>(e.release??e.b)>o.t+1e-6))i--;
    s.reset(i);
    this.last=performance.now();
  }
  pause(explicit){
    if(explicit&&this.active)this.locked=true;
    this.active=false;
    this.locate(false);
  }
  disconnect(){
    this.connected=false;
    this.sequence?.keys.clear();
    if(this.active)this.owner.pause();
    else if(this.owner.track)this.owner.refresh(false);
  }
  get target(){
    if(!this.connected || (this.owner.playing&&!this.active))return null;
    return this.sequence?.target;
  }
  message(data,available=true){
    const o=this.owner,s=this.sequence;
    if(!this.connected||!s||data?.length!==3)return;
    const [status,p,v]=data, op=status&240;
    if((op!==144&&op!==128)||p>127||v>127)return;
    const held=s.keys.has(p);
    const attack=op===144&&v>0&&!held;
    // No automatic start on Note Off, velocity zero, device events, or
    // a duplicate Note On from a second layer of the same keyboard.
    const initiate=attack && available && !o.playing && !this.locked;
    if(initiate && o.loop && o.interval && (o.t<o.interval[0]||o.t>=o.interval[1]))
      o.jump(o.interval[0]);
    if(initiate && s.target){
      this.active=true;
      o.playing=true;
      this.last=performance.now();
      focusMotion(o.t);
    }
    const matched=s.input(data,available&&this.active&&o.playing);
    if(held===s.keys.has(p))return;
    if(matched){
      o.t=Math.max(o.t,s.target.t);
      s.reset(s.index+1);
      this.last=performance.now();
    }
    // Do not move the cursor, reset playback or restart the sampler on
    // unsolicited input during a demonstration.
    if(this.active&&available)o.refresh();
    else this.repaint?.();
  }
  tick(){
    const o=this.owner,s=this.sequence,now=performance.now();
    const goal=s.target?.t??o.window()[1];
    const dt=Math.max(0,(now-this.last)/1000);
    this.last=now;
    if(o.t>=goal && s.target){
      if(this.revealing?.())o.refresh(false);
      return;
    }
    o.t=Math.min(goal,o.t+dt*o.rate);
    if(!s.target && o.t>=goal){
      if(o.loop && o.interval){o.jump(o.interval[0]);return}
      o.pause();
      return;
    }
    o.refresh();
  }
}
