// All values in world mm. Geometry is read after pose interpolation.
// Moves the camera only. The same pose may be examined in either view.
class LessonCamera {
  constructor(stage){
    this.stage=stage;
    this.reset=true;
    
    this.markers=stage.data.events.map(e=>({t:e.a,end:e.release??e.b,h:e.h,x:stage.keys[e.p].x})).sort((a,b)=>a.t-b.t);
    // The entire score clock is known before motion tiles arrive. Freeze
    // one lens for the widest simultaneous and impending contact range.
    // A bass-to-treble passage alone does not force a full-keyboard view.
    this.span=0;
    let active=[];
    for(const e of this.markers){
      active=active.filter(a=>a.end>=e.t-.68);
      active.push(e);
      let l=e.x,r=e.x;
      for(const a of active){l=Math.min(l,a.x);r=Math.max(r,a.x)}
      this.span=Math.max(this.span,r-l);
    }
    for(const hand of stage.hands){
      // Distal open ring of the existing forearm, identified once by topology.
      const pairs=new Map(),idx=hand.obj.geometry.index.array;
      for(let i=0;i<idx.length;i+=3)for(let k=0;k<3;k++){
        const a=idx[i+k],b=idx[i+(k+1)%3],key=Math.min(a,b)*65536+Math.max(a,b);
        if(pairs.has(key))pairs.delete(key);else pairs.set(key,[a,b]);
      }
      hand.rim=Array.from(new Set([...pairs.values()].flat())).filter(i=>i*3>=hand.offset);
    }
  }
  frame(w,h,now=performance.now()){
    const st=this.stage,side=!!st.view,t=st.t||0,cam=st.cam;
    const key=[w,h,+side,...st.hands.map(hand=>+st.enabled?.[hand.side])].join("/");
    // Only an explicit locate (including loop wrap), a change of practice
    // hands or a new view resets the pan. A large score delta can be normal
    // at high BPM. Sample targets in score time, ease in real seconds.
    const instant=this.reset||key!==this.key;
    const dt=Math.max(0,Math.min(.12,(now-(this.lastWall??now))*.001));
    this.reset=false;this.key=key;
    this.lastWall=st.cameraPlaying===false ? undefined : now;
    // Oblique teaching view from the player. Keeping the x axis horizontal
    // keeps labels on the same projected keys even at very wide spans.
    const rise=side ? .9 : 1,depth=side?Math.sqrt(1-rise*rise):0;
    let lo=Infinity,hi=-Infinity;
    for(const hand of st.hands){
      if(!hand.obj.visible)continue;
      const v=hand.positions;
      for(let j=0;j<hand.offset;j+=3){
        lo=Math.min(lo,v[j]);hi=Math.max(hi,v[j]);
      }
    }

    // Respect the fixed left chord column without shifting any key names.
    const room=!side && st.data.notation.chords.length?Math.min(.21,Math.max(88,st.chordWidth+26)/w):.016;
    const insetL=room+.022,insetR=.04;
    let aheadL=lo,aheadR=hi;
    for(const e of this.markers){
      if(e.t>t+.68)break;
      if(e.end<t-.025||!st.enabled?.[e.h])continue;
      const pad=18+34*smooth((e.t-t)/.24);
      aheadL=Math.min(aheadL,e.x-pad);aheadR=Math.max(aheadR,e.x+pad);
      if(e.t<=t+.08){lo=Math.min(lo,e.x-17);hi=Math.max(hi,e.x+17)}
    }
    for(const hand of st.hands){
      if(!hand.obj.visible)continue;
      for(const lead of [.16,.36,.58]){
        if(st.data.motion.state(hand.side,t+lead)!==RELIABLE)continue;
        const k=floorIndex(st.data.times,t+lead);
        const row=hand.frames[k];
        if(row){aheadL=Math.min(aheadL,row[0]-75);aheadR=Math.max(aheadR,row[0]+75)}
      }
    }
    // A missing mesh must not snap the view back to middle C. Prefer
    // audible keys, and keep the current centre during a silent gap.
    if(!Number.isFinite(aheadL))aheadL=aheadR=this.x??st.cx;
    if(!Number.isFinite(lo))lo=hi=(aheadL+aheadR)/2;
    const ratio=w/h,fit=1-insetL-insetR;
    // Only resizing, changing the view or loading another score can
    // change the projection. Keep the player-side edge fixed, including
    // on seeks, loops, changes of hand visibility and cold-cache loads.
    const lens=[w,h,+side].join("/");
    if(this.lens!==lens){
      this.lens=lens;
      this.low=side?-104:-132;
      this.width=Math.max((side?308:327)*ratio,(this.span+2*128)/fit);
    }
    const width=this.width,height=width/ratio;
    if(instant)this.x=(aheadL+aheadR)/2;
    const clamp=(x,a,b)=>a<=b?Math.max(a,Math.min(x,b)):(a+b)/2;
    let goal=clamp(this.x,aheadR-width*(.5-insetR-.055),aheadL+width*(.5-insetL-.055));
    if(!instant)this.x+=(goal-this.x)*(1-Math.exp(-dt*6.5));
    // Hard fit only for the real silhouette and imminent contacts. For small
    // scores, centre on the instrument when it already fits in the viewport.
    const left=hi-width*(.5-insetR),right=lo+width*(.5-insetL);
    // Keep useful keys on screen when practising at either end of the piano.
    let x=clamp(this.x,left,right);
    const minX=width/2-28,maxX=1250-width/2;
    if(width<1278)x=clamp(clamp(x,minX,maxX),left,right);
    this.x=x;
    const center=this.low+height/2;
    cam.up.set(0,depth,-rise);
    cam.position.set(x,depth*center+1050*rise,-rise*center+1050*depth);
    cam.lookAt(x,depth*center,-rise*center);
    Object.assign(cam,{left:-width/2,right:width/2,top:height/2,bottom:-height/2});
    cam.updateProjectionMatrix();
    return {x,width};
  }
}

function drawBones(hand,on){
  if(!on&&!hand.overlay)return;
  if(!hand.overlay){
    const points=new T.BufferGeometry();
    const buf=new T.BufferAttribute(new Float32Array((hand.bones.length-1)*6),3);
    points.setAttribute("position",buf);
    const lines=new T.LineSegments(points,new T.LineBasicMaterial({color:0x63ffec,depthTest:false,depthWrite:false,transparent:true}));
    lines.frustumCulled=false;lines.renderOrder=100;
    hand.obj.add(lines);
    hand.overlay=lines;
  }
  hand.overlay.visible=on;
  if(on){
    const buf=hand.overlay.geometry.attributes.position;
    for(let i=1;i<hand.bones.length;i++){
      const bone=hand.bones[i];
      for(const [k,b] of [bone.parent,bone].entries()){
        const m=b.matrixWorld.elements;
        buf.setXYZ((i-1)*2+k,m[12],m[13],m[14]);
      }
    }
    buf.needsUpdate=true;
  }
}
