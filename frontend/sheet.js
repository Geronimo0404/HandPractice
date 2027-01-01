class ScoreStrip {
  constructor(node, move, range) {
    this.el = node;
    this.move = move;
    this.range = range;
    this.paper = node.querySelector("#paper");
    this.ink = node.querySelector("#notation");
    this.needle = node.querySelector("#needle");
    this.shade = node.querySelector("#shade");
    this.events();
  }
  async load(data) {
    this.data = data;
    this.el.scrollLeft = 0;
    this.browse=0;
    this.paper.style.width = "100%";
    this.ink.replaceChildren();
    this.ink.style.width = "1000px";
    this.ink.style.zoom = 1;
    const os = (this.os = new opensheetmusicdisplay.OpenSheetMusicDisplay(
      this.ink,
      {
        backend: "svg",
        autoResize: false,
        renderSingleHorizontalStaffline: true,
        drawTitle: false,
        drawCredits: false,
        drawPartNames: false,
        drawMeasureNumbers: true,
        measureNumberInterval: 1,
        drawFingerings: true,
        fingeringPosition: "auto",
        drawMetronomeMarks: false,
        followCursor: false,
        newSystemFromXML: false,
        newPageFromXML: false,
      },
    ));
    data.notation=ScoreLabels.read(data);
    await os.load(data.notation.xml);
    if(this.os!==os)return;
    os.render();
    const svg = this.ink.querySelector("svg");
    if (!svg) throw Error("乐谱排版失败");
    this.w = svg.getBoundingClientRect().width;
    this.h = svg.getBoundingClientRect().height;
    this.ink.style.width = this.w + "px";
    const c = os.cursor;
    c.reset();
    this.anchors = [];
    this.hits = [];
    this.picking=false;
    this.pending=null;
    this.el.classList.remove("picking");
    const byTick=new Map(), byId=new Map(), byPitch=new Map();
    function append(map,key,value){
      if(!map.has(key))map.set(key,[]);
      map.get(key).push(value);
    }
    for(const n of data.source)append(byTick,n.tick,n);
    for(const e of data.events){
      if(e.id!=null)byId.set(e.bar+"-"+e.id,e);
      append(byPitch,e.p,e);
    }
    const consumed=new Set();
    let count = 0,
      pass = 0,
      last = -1;
    const rect = this.ink.getBoundingClientRect();
    while (!c.Iterator.EndReached && count++ < 12000) {
      let it = c.Iterator,
        m = it.CurrentMeasureIndex,
        rel = it.CurrentRelativeInMeasureTimestamp.RealValue * 1920;
      if (last !== m) {
        if (last !== -1) pass++;
        last = m;
      }
      let bar = data.bars[pass];
      if (!bar) break;
      const notes = c.GNotesUnderCursor() || [],
        heads = notes
          .flatMap((n) => n.getNoteheadSVGs?.() || [])
          .filter(Boolean);
      let gn = notes[0],
        box = (heads[0] || gn?.getSVGGElement?.())?.getBoundingClientRect();
      let x = box?.width
        ? box.left + box.width / 2 - rect.left
        : gn?.PositionAndShape?.AbsolutePosition?.x * 10;
      if (Number.isFinite(x) && Number.isFinite(rel)) {
        let tick = bar[3] + rel,
          seg = data.tempo[floorIndex(data.tempo, tick + 0.001, (t) => t[0])];
        let time = seg[1] + (tick - seg[0]) * seg[2];
        // One OSMD chord may return the same SVG array for every
        // constituent note. Match unique noteheads in written staff order.
        const atTick=[...(byTick.get(Math.round(tick))||[])].sort((a,b)=>a.staff-b.staff||b.p-a.p);
        const boxes=Array.from(new Set(heads),el=>({el,box:el.getBoundingClientRect()}))
          .sort((a,b)=>a.box.top-b.box.top);
        const matched=[];
        for(const {el,box} of boxes){
          let candidates=notes.filter(n=>n.getNoteheadSVGs?.()?.includes(el))
            .map(n=>n.sourceNote?.halfTone+12).filter(Number.isFinite);
          let written=atTick.find(n=>!consumed.has(n)&&candidates.includes(n.p))
            ||atTick.find(n=>!consumed.has(n));
          if(!written)continue;
          consumed.add(written);
          const pitch=byPitch.get(written.p)||[];
          const e=byId.get(pass+"-"+written.id)||
            pitch.find(e=>e.a<=time+.0001 && e.b>time-.0001);
          const hit={el,x:box.left+box.width/2-rect.left,y:box.top+box.height/2-rect.top,
            t:written.tie?time:(e?.a??time),h:e?.h,p:written.p,bar:pass,at:time};
          this.hits.push(hit);
          matched.push(hit);
        }
        if(matched.length)x=matched.reduce((a,b)=>a+b.x,0)/matched.length;
        if (!this.anchors.length || time > this.anchors.at(-1).t + 0.0001)
          this.anchors.push({ x, t: time, heads, m: pass, matched });
      }
      c.next();
    }
    if (!this.anchors.length) throw Error("无法取得乐谱时间锚点");
    this.anchors.push({
      x: Math.max(this.anchors.at(-1).x + 20, this.w - 26),
      t: data.duration,
      heads: [],
      m: data.bars.length - 1,
    });
    this.stops=[...new Set([...this.hits.map(n=>n.t),data.duration])].sort((a,b)=>a-b);
    this.active = null;
    this.selection = null;
    const row=document.getElementById("chords");
    this.chordMarks=data.notation.chords.map(({t,label})=>{
      const tag=document.createElement("span");
      tag.textContent=label;
      return {t,tag};
    });
    row.replaceChildren(...this.chordMarks.map(c=>c.tag));
    this.highlight=null;
    this.fit();
  }
  fit() {
    if (!this.w) return;
    const H=this.el.clientHeight;
    const size=Math.round(Math.min(19,Math.max(12,H*.077)));
    const gap=this.chordMarks?.length?size+9:0;
    this.ink.style.top=gap/2+"px";
    this.z=Math.max(.12,Math.min(1.42,(H-10-gap)/this.h));
    this.ink.style.zoom = this.z;
    this.paper.style.width = Math.ceil(this.w * this.z + (gap?110:36)) + "px";
    this.paper.style.setProperty("--chord-size",size+"px");
    const marks=this.chordMarks||[];
    for(const c of marks){
      c.x=this.xAt(c.t);
      c.tag.style.left=c.x+"px";
    }
    const widths=marks.map(c=>c.tag.offsetWidth);
    marks.forEach(({x,tag},i)=>{
      const space=(marks[i+1]?.x??Infinity)-x-3;
      const scale=Math.min(1,Math.max(.48,space/Math.max(1,widths[i])));
      tag.style.transform="translateX(-12%) scaleX("+scale+")";
    });
    this.needle.style.top=this.shade.style.top=Math.max(H*.05,gap)+"px";
    this.needle.style.height=this.shade.style.height=(H*.95-Math.max(H*.05,gap))+"px";
    this.mark();
  }
  xAt(t) {
    let i = floorIndex(this.anchors, t + 0.00001, (a) => a.t),
      p = this.anchors[i],
      q = this.anchors[i + 1];
    return (
      this.z *
      (q && q.x > p.x ? p.x + (q.x - p.x) * sat((t - p.t) / (q.t - p.t)) : p.x)
    );
  }
  mark() {
    this.shade.hidden = !this.selection && this.pending===null;
    this.shade.classList.toggle("pending",this.pending!==null);
    if(this.pending!==null){
      this.shade.style.left=this.xAt(this.pending)+"px";
      this.shade.style.width="0px";
    }
    if (this.selection) {
      let [a, b] = this.selection.map((t) => this.xAt(t));
      this.shade.style.left = Math.min(a, b) + "px";
      this.shade.style.width = Math.abs(a - b) + "px";
    }
  }
  draw(t, follow) {
    this.now=t;
    const mark=this.chordMarks[floorIndex(this.chordMarks,t+.00001,e=>e.t)];
    const next=mark?.t<=t+.00001?mark.tag:null;
    if(next!==this.highlight){
      this.highlight?.classList.remove("sounding");
      next?.classList.add("sounding");
      this.highlight=next;
    }
    let a = this.anchors[floorIndex(this.anchors, t + 0.00001, (x) => x.t)];
    if (a !== this.active) {
      this.active?.heads.forEach((h) => h.classList.remove("hit"));
      a.heads.forEach(h=>h.classList.toggle("hit",!h.classList.contains("dimNote")));
      this.active = a;
    }
    let x = this.xAt(t);
    this.needle.style.left = x + "px";
    if (follow && !this.drag && !(this.browse>performance.now()))
      this.el.scrollLeft = Math.max(0, x - this.el.clientWidth * 0.35);
  }
  hands(enabled) {
    const visible=new Map();
    for(const n of this.hits)
      visible.set(n.el,visible.get(n.el)||!n.h||enabled[n.h]);
    for(const [el,on] of visible)el.classList.toggle("dimNote",!on);
    this.active?.heads.forEach(h=>h.classList.toggle("hit",!h.classList.contains("dimNote")));
  }
  mode(picking) {
    this.picking=picking;
    this.pending=null;
    this.el.classList.toggle("picking",picking);
    this.mark();
  }
  closest(px,py,edge) {
    const rect=this.ink.getBoundingClientRect();
    const x=(px-rect.left)/this.z,y=(py-rect.top)/this.z;
    let best,dist=Infinity;
    for(const n of this.hits){
      const d=Math.hypot(n.x-x,edge?0:n.y-y);
      if(d<dist-.01 || (best && Math.abs(d-dist)<.01 &&
        Math.abs(n.t-this.now)<Math.abs(best.t-this.now))){
        dist=d;
        best=n;
      }
    }
    if(edge==="end" && x>=this.anchors.at(-1).x-9)return this.data.duration;
    if(!edge && dist*this.z>22)return null;
    return best?.t??null;
  }
  select(t){
    if(!this.picking)return this.move(t);
    if(this.pending===null){
      this.selection=null;
      this.pending=t;
      this.range(null);
      this.move(t);
    }else{
      const a=Math.min(this.pending,t),last=Math.max(this.pending,t);
      this.pending=null;
      // End boundary is exclusive. Include the second tapped attack.
      const b=this.stops.find(v=>v>last+.0001)??this.data.duration;
      if(b>a){
        this.selection=[a,b];
        this.range(this.selection);
      }
    }
    this.mark();
  }
  events() {
    const e=this.el;
    e.onpointerdown=v=>{
      if(!this.anchors || v.button!==0 || !v.isPrimary)return;
      this.drag={x:v.clientX,y:v.clientY,edge:v.target.dataset.edge,
        old:this.selection,left:e.scrollLeft};
      e.setPointerCapture(v.pointerId);
    };
    e.onpointermove=v=>{
      const d=this.drag;
      if(!d || !v.isPrimary)return;
      if(!d.changed && Math.hypot(v.clientX-d.x,v.clientY-d.y)<5)return;
      d.changed=true;
      if(!d.edge){
        e.classList.add("panning");
        e.scrollLeft=d.left+d.x-v.clientX;
        return;
      }
      const rect=e.getBoundingClientRect();
      if(v.clientX>rect.right-26)e.scrollLeft+=14;
      if(v.clientX<rect.left+26)e.scrollLeft-=14;
      const t=this.closest(v.clientX,v.clientY,d.edge);
      if(t===null)return;
      const [a,b]=this.selection;
      if(d.edge==="start" && t<b)this.selection=[t,b];
      if(d.edge==="end" && t>a)this.selection=[a,t];
      this.mark();
    };
    e.onpointerup=v=>{
      const d=this.drag;
      if(!d || !v.isPrimary)return;
      this.drag=null;
      e.classList.remove("panning");
      if(d.edge){
        if(d.changed)this.range(this.selection);
      }else if(!d.changed){
        const t=this.closest(d.x,d.y);
        if(t!==null)this.select(t);
      }else this.browse=performance.now()+1800;
    };
    e.onlostpointercapture=()=>{
      if(this.drag?.edge)this.selection=this.drag.old;
      this.drag=null;
      e.classList.remove("panning");
      this.mark();
    };
    e.onwheel = (v) => {
      this.browse=performance.now()+1800;
      if (
        this.el.scrollWidth > this.el.clientWidth &&
        Math.abs(v.deltaY) > Math.abs(v.deltaX)
      ) {
        v.preventDefault();
        e.scrollLeft += v.deltaY;
      }
    };
  }
}
