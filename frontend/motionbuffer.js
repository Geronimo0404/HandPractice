// Status belongs to an interval [times[i],times[i+1]), not to a frame.
// Adjacent chunks share a frame. Two isolated endpoints do not fill a hole.
const PENDING=0, RELIABLE=1, UNAVAILABLE=2;
class MotionBuffer {
  constructor(d) {
    this.data=d;
    this.hands=d.hands || Object.keys(d.paths);
    this.length=d.times.length-1;
    this.byHand={};
    this.used={};
    this.events=new Map(d.events.map(e=>[e.eventId,e]));
    for(const h of this.hands){
      const mask=this.byHand[h]=new Uint8Array(this.length);
      if(!d.blocks)mask.fill(RELIABLE);
      const used=this.used[h]=new Uint8Array(this.length);
      for(const e of d.events)if(e.h===h)
        used.fill(1,this.index(Math.max(0,e.a-.24)),this.index((e.release??e.b)+.12)+1);
    }
    this.revision=0;
    const localized=this.rejectIntervals(d.invalidIntervals);
    // Notes that were rejected before IK (e.g. audio-only unreachable notes)
    // must still be masked for the full physical duration.
    this.rejectEvents(localized ? (d.failed||[]).filter(id=>this.events.get(id)?.audioOnly) : (d.failed||[]));
  }
  index(t){
    return Math.min(this.length-1,floorIndex(this.data.times,t));
  }
  state(h,t){
    return this.byHand[h]?.[this.index(t)]??UNAVAILABLE;
  }
  // A future tempo-sensitive planner can request interval invalidation
  // here. The current motion tracks use the original score clock.
  rateChanged(previous,next){ }
  // Ranges are global half-open interpolation intervals, including shared
  // tile boundaries. Reject first, then later install preserves the mask.
  rejectIntervals(intervals){
    if(!intervals||typeof intervals!=="object"||Array.isArray(intervals))return false;
    const entries=Object.entries(intervals);
    if(!entries.length||!entries.every(([h,ranges])=>this.byHand[h]&&Array.isArray(ranges)&&ranges.length&&
      ranges.every(r=>Array.isArray(r)&&r.length===2&&Number.isInteger(r[0])&&Number.isInteger(r[1])&&0<=r[0]&&r[0]<r[1]&&r[1]<=this.length)))return false;
    for(const [h,ranges] of entries)for(const [lo,hi] of ranges)this.byHand[h].fill(UNAVAILABLE,lo,hi);
    this.revision++;
    return true;
  }
  rejectEvents(ids){
    const d=this.data;
    for(const id of ids){
      const e=this.events.get(id);
      if(!e||!this.byHand[e.h])continue;
      const lo=this.index(Math.max(0,e.a-(e.lead??.042)));
      const stop=e.release??e.artEnd??e.b;
      const hi=this.index(Math.max(0,stop-.000001))+1;
      this.byHand[e.h].fill(UNAVAILABLE,lo,Math.max(lo+1,hi));
    }
    if(ids.length)this.revision++;
  }
  install(h,lo,hi,rows,reason){
    const mask=this.byHand[h],frames=this.data.paths[h];
    if(!reason && (!Array.isArray(rows)||rows.length!==hi-lo+1||
      !rows.every(row=>Array.isArray(row)&&row.length===91&&row.every(Number.isFinite))))
      reason="动作帧缺失或数据无效";
    if(!reason){
      for(const i of [lo,hi]){
        if(frames[i]&&frames[i].some((v,j)=>Math.abs(v-rows[i-lo][j])>.00002)){
          reason="分段边界姿态不一致";
          break;
        }
      }
    }
    // Check both seam frames before publishing any part of this hand.
    if(reason)mask.fill(UNAVAILABLE,lo,hi);
    else{
      for(let i=lo;i<=hi;i++)frames[i]??=rows[i-lo];
      for(let i=lo;i<hi;i++)if(mask[i]===PENDING)mask[i]=RELIABLE;
    }
    this.revision++;
    return reason;
  }
  finish(reason){
    const d=this.data;
    for(const h of this.hands){
      const mask=this.byHand[h];
      for(let i=0;i<this.length;i++)if(mask[i]===PENDING){
        d.warnings.push([d.times[i],h+" · 动作未完成 · "+reason]);
        while(i<this.length&&mask[i]===PENDING)mask[i++]=UNAVAILABLE;
      }
    }
    this.revision++;
  }
  ranges(enabled){
    const masks=this.hands.filter(h=>enabled[h]).map(h=>this.byHand[h]);
    const out=[],times=this.data.times;
    let start=null;
    for(let i=0;i<=this.length;i++){
      const ok=i<this.length && masks.length && masks.every(row=>row[i]===RELIABLE);
      if(ok && start===null)start=times[i];
      if(!ok && start!==null){
        out.push([start,i===this.length?this.data.duration:times[i]]);
        start=null;
      }
    }
    return out;
  }
  paint(enabled,t){
    const key=[this.revision,+enabled.L,+enabled.R].join('/');
    if(this.key!==key){
      const stops=['#eceeea 0%'];
      for(const [a,b] of this.ranges(enabled)){
        const x=100*a/this.data.duration+'%',y=100*b/this.data.duration+'%';
        stops.push('#eceeea '+x,'#bcc5c1 '+x,'#bcc5c1 '+y,'#eceeea '+y);
      }
      stops.push('#eceeea 100%');
      $('seek').style.setProperty('--buffer','linear-gradient(to right,'+stops.join(',')+')');
      this.key=key;
    }
    const i=this.index(t);
    const relevant=this.hands.filter(h=>enabled[h] && this.used[h][i] && this.byHand[h][i]!==RELIABLE);
    const bad=relevant.filter(h=>this.state(h,t)===UNAVAILABLE);
    const affected=bad.length?bad:relevant;
    const name=affected.length===2?'双手':affected[0]==='L'?'左手':'右手';
    const label=!affected.length?'':bad.length?('此段'+name+'示范暂不可用'):(name+'动作生成中…');
    const node=$('motionNotice');
    if(node.textContent!==label)node.textContent=label;
    node.hidden=!label;
  }
}
