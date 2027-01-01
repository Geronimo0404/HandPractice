const T = THREE,
  vec = (...a) => new T.Vector3(...a),
  sat = (x) => Math.min(1, Math.max(0, x)),
  smooth = (x) => sat(x) ** 2 * (3 - 2 * sat(x));
function floorIndex(a, t, fn = (x) => x) {
  let lo = 0,
    hi = a.length;
  while (lo < hi) {
    let m = (lo + hi) >> 1;
    if (fn(a[m]) <= t) lo = m + 1;
    else hi = m;
  }
  return Math.max(0, lo - 1);
}
// Bounded post-skinning correction. Mirrors webskin.WebPatch in Python.
// Build the neighbourhood from the frozen 0.6.5 diagnostic region.
class WebPatch {
  constructor(d) {
    const marked = new Set(d.webTri),
      ring = new Set(marked);
    const tri = [];
    for (let i = 0; i < d.tri.length; i += 3) {
      const t = d.tri.slice(i, i + 3);
      tri.push(t);
      if (t.some((j) => marked.has(j))) t.forEach((j) => ring.add(j));
    }
    const local = tri.filter((t) => t.some((j) => ring.has(j)));
    this.nodes = [...new Set(local.flat())].sort((a, b) => a - b);
    const ids = new Map(this.nodes.map((v, i) => [v, i]));
    const x = this.nodes.map((i) => vec().fromArray(d.v, 3 * i));
    this.gain = this.nodes.map((i) =>
      marked.has(i) ? 1 : ring.has(i) ? 0.45 : 0,
    );
    const sum = x.map(() => 0),
      seen = new Set();
    this.edges = [];
    this.faces = local.map((t) => {
      let [a, b, c] = t.map((i) => ids.get(i));
      for (let [i, j] of [
        [a, b],
        [b, c],
        [c, a],
      ]) {
        if (j < i) [i, j] = [j, i];
        const k = i * x.length + j;
        if (seen.has(k)) continue;
        seen.add(k);
        const len = x[i].distanceTo(x[j]),
          wt = Math.max(0.8, len) ** -1.8;
        this.edges.push({ i, j, len, wt });
        sum[i] += wt;
        sum[j] += wt;
      }
      const area = vec()
        .subVectors(x[b], x[a])
        .cross(vec().subVectors(x[c], x[a]))
        .length();
      return { a, b, c, min: 0.44 * area };
    });
    this.scale = sum.map((s, i) => (1.16 * this.gain[i]) / s);
    this.x = x;
    this.move = x.map(() => vec());
    this.base = x.map(() => vec());
  }
  apply(positions) {
    const { x, move, base, nodes, scale, gain } = this;
    for (let i = 0; i < nodes.length; ++i)
      x[i].copy(base[i].fromArray(positions, 3 * nodes[i]));
    const delta = vec(),
      ab = vec(),
      ac = vec(),
      n = vec(),
      ga = vec(),
      gb = vec(),
      gc = vec();
    for (let step = 0; step < 5; ++step) {
      for (let m of move) m.set(0, 0, 0);
      for (const { i, j, len, wt } of this.edges) {
        const size = delta.subVectors(x[j], x[i]).length();
        const error = size - Math.max(0.79 * len, Math.min(size, 1.23 * len));
        if (!error) continue;
        const factor = (wt * error) / Math.max(1e-8, size);
        move[i].addScaledVector(delta, factor * scale[i]);
        move[j].addScaledVector(delta, -factor * scale[j]);
      }
      for (const { a, b, c, min } of this.faces) {
        ab.subVectors(x[b], x[a]);
        ac.subVectors(x[c], x[a]);
        const area = n.crossVectors(ab, ac).length();
        if (area >= min) continue;
        n.multiplyScalar(1 / Math.max(area, 1e-8));
        gb.crossVectors(ac, n);
        gc.crossVectors(n, ab);
        ga.addVectors(gb, gc).negate();
        const k =
          (0.7 * (min - area)) /
          Math.max(1e-8, ga.lengthSq() + gb.lengthSq() + gc.lengthSq());
        move[a].addScaledVector(ga, k * gain[a]);
        move[b].addScaledVector(gb, k * gain[b]);
        move[c].addScaledVector(gc, k * gain[c]);
      }
      for (let i = 0; i < nodes.length; ++i) {
        x[i]
          .sub(base[i])
          .multiplyScalar(0.96)
          .add(move[i])
          .clampLength(0, 3)
          .add(base[i]);
      }
    }
    for (let i = 0; i < nodes.length; ++i)
      x[i].toArray(positions, 3 * nodes[i]);
  }
}

class Glove {
  constructor(d, frames, scene, hand) {
    this.side=hand;
    this.frames = frames;
    this.missing = false;
    this.reveal = null;
    this.bones = d.j.map((p, i) => {
      const b = new T.Bone();
      b.position.fromArray(p);
      if (i) b.position.sub(vec(...d.j[d.parent[i]]));
      return b;
    });
    this.bones.forEach((b, i) => {
      if (i) this.bones[d.parent[i]].add(b);
    });
    const geom = new T.BufferGeometry(),
      n = d.v.length / 3;
    // Evaluate the same four-weight LBS on the CPU before applying the
    // nonlinear fold correction. Always start from immutable bind offsets.
    this.thumbPatch = d.thumbPatch || [];
    this.web = new WebPatch(d);
    this.positions = new Float64Array(d.v.length+d.arm.v.length);
    this.cups=[13,17].map(k=>this.bones[k].position.clone());
    this.armTurns=Array.from({length:4},()=>new T.Quaternion());
    this.armLinks=d.arm.w.map(([i,b,weight])=>({
      i:3*i, b, weight, seam:i<n, p:i<n?vec().fromArray(d.v,3*i):vec().fromArray(d.arm.v,3*(i-n))
    }));
    this.offset=d.v.length;
    this.joints=[];
    const pool = Array.from({ length: n }, () => []);
    for (let [i, b, w] of d.w) pool[i].push([b, w]);
    this.links = [];
    pool.forEach((a, i) => {
      a = a.sort((a, b) => b[1] - a[1]).slice(0, 4);
      const total = a.reduce((s, v) => s + v[1], 0);
      if(a.length===2){
        const b=Math.max(a[0][0],a[1][0]);
        if (b>1 && b%4!==0 && d.parent[b]===Math.min(a[0][0],a[1][0]) && a[1][1]/total>.005)
          this.joints.push([i*3,this.bones[b],vec().fromArray(d.v,3*i).distanceTo(vec(...d.j[b]))]);
      }
      for (let [b, w] of a) {
        const p = vec()
          .fromArray(d.v, 3 * i)
          .sub(vec(...d.j[b]));
        this.links.push({
          index: 3 * i,
          weight: w / total,
          p,
          bone: this.bones[b],
        });
      }
    });
    geom.setAttribute(
      "position",
      new T.Float32BufferAttribute(this.positions, 3).setUsage(T.DynamicDrawUsage),
    );
    geom.setIndex(d.arm.tri);
    geom.computeVertexNormals();
    let obj = (this.obj = new T.Mesh(
      geom,
      new T.MeshStandardMaterial({
        color: 0xe4a17b,
        roughness: 0.72,
        side: T.DoubleSide,
      }),
    ));
    obj.add(this.bones[0]);

    obj.castShadow = obj.receiveShadow = true;
    obj.frustumCulled = false;
    scene.add(obj);
  }
  display(track,t,i,u,enabled,playing) {
    // The mesh owns both the forearm and the debug skeleton. Never render a
    // cached endpoint on its own, even if the next block has already arrived.
    const reliable=track.state(this.side,t)===RELIABLE &&
      this.frames[i] && this.frames[i+1];
    if(!enabled || !reliable){
      this.obj.visible=false;
      this.missing=!reliable;
      this.reveal=null;
      return;
    }
    // Only opacity interpolates across a gap. Pose always follows the live
    // score clock, so late tiles cannot pull the hand back to an old key.
    this.pose(i,u);
    const now=performance.now();
    if(this.missing && playing)this.reveal=now;
    this.missing=false;
    const opacity=playing && this.reveal!==null ? smooth((now-this.reveal)/120) : 1;
    if(opacity===1)this.reveal=null;
    const mat=this.obj.material;
    if(mat.transparent!==(opacity<1)){
      mat.transparent=opacity<1;
      mat.needsUpdate=true;
    }
    mat.opacity=opacity;
    this.obj.castShadow=opacity===1;
    this.obj.visible=true;
  }
  pose(i,u) {
    const a=this.frames[i],b=this.frames[i+1];
    const root = this.bones[0];
    root.position.fromArray(a).lerp(vec().fromArray(b), u);
    let j = 3,
      tmp = new T.Quaternion();
    this.bones.forEach((bone, k) => {
      if (k && k % 4 === 0) return;
      bone.quaternion
        .fromArray(a, j)
        .normalize()
        .slerp(tmp.fromArray(b, j).normalize(), u);
      j += 4;
    });
    for (const [k,rest] of this.cups.entries()){
      const q=new T.Quaternion().fromArray(a,j).normalize().slerp(tmp.fromArray(b,j).normalize(),u);
      this.bones[13+4*k].position.copy(rest).applyQuaternion(q);
      j+=4;
    }
    for(const q of this.armTurns){
      q.fromArray(a,j).normalize().slerp(tmp.fromArray(b,j).normalize(),u);
      j+=4;
    }
    root.updateMatrixWorld(true);
    const out = this.positions,
      q = vec();
    out.fill(0);
    for (const { index: i, weight: w, p, bone } of this.links) {
      q.copy(p).applyMatrix4(bone.matrixWorld);
      out[i] += w * q.x;
      out[i + 1] += w * q.y;
      out[i + 2] += w * q.z;
    }
    const center=vec(), delta=vec();
    for(const [i,bone,radius] of this.joints){
      center.setFromMatrixPosition(bone.matrixWorld);
      q.fromArray(out,i).sub(center);
      const gain=.74*Math.min(.28,Math.max(0,radius/Math.max(1e-7,q.length())-1));
      q.multiplyScalar(1+gain).add(center).toArray(out,i);
    }
    this.web.apply(out);
    // Evaluate on the interpolated skeleton, including seeks.
    center.setFromMatrixPosition(this.bones[2].matrixWorld);
    delta.setFromMatrixPosition(this.bones[5].matrixWorld);
    const opening = smooth((center.distanceTo(delta)-49)/23);
    center.setFromMatrixPosition(this.bones[4].matrixWorld);
    delta.setFromMatrixPosition(this.bones[20].matrixWorld);
    const gainThumb = opening * smooth((center.distanceTo(delta)-136)/30);
    if (gainThumb>0) {
      const rotThumb = this.bones[1].getWorldQuaternion(tmp);
      for (const [id,x,y,z] of this.thumbPatch) {
        delta.set(x,y,z).applyQuaternion(rotThumb).multiplyScalar(gainThumb);
        q.fromArray(out,id*3).add(delta).toArray(out,id*3);
      }
    }
    for(let i=this.offset;i<out.length;i+=3)root.position.toArray(out,i);
    for (const {i,b,weight,p,seam} of this.armLinks){
      q.copy(p).applyQuaternion(this.armTurns[b]);
      if(seam)q.sub(delta.copy(p).applyQuaternion(root.quaternion));
      out[i]+=q.x*weight; out[i+1]+=q.y*weight; out[i+2]+=q.z*weight;
    }
    const geom = this.obj.geometry;
    geom.attributes.position.array.set(out);
    geom.attributes.position.needsUpdate = true;
    geom.computeVertexNormals();
  }
}
class Stage {
  constructor(host) {
    this.host = host;
    // The two hand controls use the same sRGB palette as the key materials.
    const palette=getComputedStyle(host);
    const swatch=name=>new T.Color(palette.getPropertyValue("--key-"+name).trim());
    this.keyColors={L:swatch("left"),R:swatch("right"),midi:swatch("midi")};
    const r = (this.r = new T.WebGLRenderer({ antialias: true, alpha: true }));
    r.setPixelRatio(Math.min(2, devicePixelRatio));
    host.appendChild(r.domElement);
    r.shadowMap.enabled = true;
    r.shadowMap.type = T.PCFSoftShadowMap;
    this.cam = new T.OrthographicCamera(-1, 1, 1, -1, 1, 3500);
    new ResizeObserver(() => this.paint()).observe(host);
    this.view = 0;
  }
  load(data, rig) {
    if (this.scene)
      this.scene.traverse((o) => {
        o.geometry?.dispose();
        o.material?.dispose();
        o.skeleton?.dispose();
      });
    let scene = (this.scene = new T.Scene());
    this.data = data;
    scene.add(new T.HemisphereLight(0xfffbf5, 0xd0d7e0, 1.66));
    const sun = new T.DirectionalLight(0xfff3e9, 1.92);
    sun.castShadow = true;
    sun.shadow.mapSize.set(2048, 2048);
    sun.shadow.normalBias = 0.2;
    sun.shadow.bias = -0.00018;
    scene.add(sun, sun.target);
    const box = (w, h, l, x, y, z, c, rough = 0.5) => {
      let o = new T.Mesh(
        new T.BoxGeometry(w, h, l),
        new T.MeshStandardMaterial({ color: c, roughness: rough }),
      );
      o.position.set(x, y, z);
      o.castShadow = o.receiveShadow = true;
      scene.add(o);
      return o;
    };
    this.keys = {};
    // Notches and bevels stay inside the original key outlines. The
    // centre, top plane, pitch spacing and ten-millimetre travel are unchanged.
    for (const [i, k] of data.keys.entries()) {
      const y = k.b ? 1 : -12,
        height = k.b ? 22 : 24,
        c = k.b ? 0x131317 : 0xf4f2eb;
      const bevel = k.b ? 0.78 : 0.32,
        x = k.w / 2 - (k.b ? 0.275 : 0.425) - bevel,
        z = k.h / 2 - bevel;
      const outline = new T.Shape();
      outline.moveTo(-x, -z);
      outline.lineTo(x, -z);
      const low = data.keys[i - 1],
        high = data.keys[i + 1];
      const cut = k.h / 2 - 92.6;
      let l = -x,
        r = x;
      if (!k.b && high?.b) {
        r = high.x - k.x - high.w / 2 - bevel - 0.26;
        outline.lineTo(x, cut);
        outline.lineTo(r, cut);
      }
      if (!k.b && low?.b) l = low.x - k.x + low.w / 2 + bevel + 0.26;
      outline.lineTo(r, z);
      outline.lineTo(l, z);
      if (l !== -x) {
        outline.lineTo(l, cut);
        outline.lineTo(-x, cut);
      }
      outline.closePath();
      const geom = new T.ExtrudeGeometry(outline, {
        depth: height - 2 * bevel,
        bevelEnabled: true,
        bevelSegments: 3,
        bevelThickness: bevel,
        bevelSize: bevel,
        steps: 1,
      });
      geom.rotateX(-Math.PI / 2);
      geom.translate(0, -height / 2 + bevel, 0);
      const key = new T.Mesh(
        geom,
        new T.MeshStandardMaterial({ color: c, roughness: k.b ? 0.31 : 0.47 }),
      );
      key.position.set(k.x, y, -145.7 + k.h / 2);
      key.castShadow = key.receiveShadow = true;
      scene.add(key);
      this.keys[k.p] = {key,y,c,x:k.x};
    }
    // Case, bottom board, fallboard and felt. The front lip is below
    // the depressed keys, so it cannot obscure fingertip contact.
    box(1296, 46, 396, 611, -62, -177, 0x211d1b);
    box(1223, 5, 151, 611, -37, -72, 0x191916);
    box(1296, 114, 204, 611, -4, -272, 0x211f20, 0.29);
    box(1302, 10, 226, 611, 56, -275, 0x302929, 0.31);
    box(1223, 51, 24, 611, -3, -159, 0x151416, 0.27);
    box(1223, 3, 3, 611, 14, -146.8, 0x8f3735, 0.81);
    box(1223, 2, 1.4, 611, 23.3, -151, 0xb09a6d, 0.26);
    box(1225, 46, 13, 611, -38, 8, 0x211e1d, 0.36);
    box(1225, 3, 12, 611, -15, 8, 0x39312c, 0.39);
    box(1296, 16, 6, 611, -65, 22, 0x191819, 0.3);
    for (const x of [-19, 1241]) {
      box(36, 75, 187, x, -18, -70, 0x261f1e, 0.34);
      box(34, 4, 182, x, 20, -70, 0x382e2a, 0.28);
      box(36, 112, 222, x, 0, -268, 0x231f1e, 0.34);
    }
    this.hands = Object.entries(data.paths).map(
      ([h, f]) => new Glove(rig[h], f, scene, h),
    );
    this.cx = 611;
    this.framing = new LessonCamera(this);
    sun.position.set(this.cx - 115, 600, -130);
    sun.target.position.set(this.cx, 0, 0);
    Object.assign(sun.shadow.camera, {
      left: -890,
      right: 890,
      top: 490,
      bottom: -490,
      far: 1200,
    });
    this.tags = this.host.querySelector(".tags");
    this.tags.replaceChildren();
    this.chord=document.getElementById("chord");
    this.chord.textContent="";
    this.chord.hidden=true;
    const measure=document.createElement("canvas").getContext("2d");
    measure.font="600 20px Segoe UI,sans-serif";
    this.chordWidth=data.notation.chords.reduce((w,c)=>Math.max(w,measure.measureText(c.label).width),0);
    this.labels = {};
    for (let p of new Set(data.events.map((e) => e.p))) {
      let label = document.createElement("span");
      ScoreLabels.show(label,data.notation.pitch(data.events.find(e=>e.p===p)));
      label.hidden = true;
      this.tags.append(label);
      this.labels[p] = label;
    }
  }
  draw(t, enabled={L:true,R:true}, playing=false, practice=null) {
    this.t = t;
    this.cameraPlaying = playing;
    this.enabled = enabled;
    const names=this.data.notation.chords;
    const chord=names[floorIndex(names,t+.00001,s=>s.t)];
    const text=chord&&chord.t<=t+.00001?chord.label:"";
    if(this.chord.textContent!==text){
      this.chord.hidden=!text;
      this.chord.textContent=text;
    }
    const track=this.data.motion,i=track.index(t);
    const a=this.data.times[i],b=this.data.times[i+1];
    const u=b>a?sat((t-a)/(b-a)):0;
    for(const h of this.hands){
      h.display(track,t,i,u,enabled[h.side],playing);
      drawBones(h,!!this.debug && h.obj.visible && h.obj.castShadow);
    }
    let down = {};
    for (let e of this.data.events) {
      if(!enabled[e.h])continue;
      const lead = e.lead || 0.042;
      const end = e.release ?? e.b;
      if (t < e.a - lead || t >= end) continue;
      let d = Math.max(
        0,
        (6+(e.travelMM??10)) *
          smooth((t - e.a + lead) / lead) *
          smooth((end - t) / Math.min(0.05, (end - e.a) * 0.35)) -
          6,
      );
      if (!down[e.p] || down[e.p].d < d) down[e.p] = { d, h: e.h, event:e };
    }
    const goal=practice?.target;
    for(const [pitch,item] of Object.entries(this.keys)){
      const p=Number(pitch),{key,y,c}=item;
      const demo=down[p],target=goal?.attack.get(p)??goal?.hold.get(p);
      // A future target is lit but not depressed. The demonstration owns
      // the physical key displacement and the original note labels.
      key.position.y=y-(demo?.d||0);
      const shown=goal ? target : (demo?.d>=2 && demo.event);
      // MIDI overrides colour only. On release, use the current score state,
      // even if the target or hand has changed since the original attack.
      const state=practice?.pressed?.has(p) ? "midi" : (shown?.h ?? null);
      if(item.state!==state){
        item.state=state;
        key.material.color.set(state?this.keyColors[state]:c);
      }
      if(this.labels[p]){
        this.labels[p].hidden=!shown;
        if(shown)ScoreLabels.show(this.labels[p],this.data.notation.pitch(shown));
      }
    }
    this.paint();
  }
  paint() {
    if (!this.scene) return;
    let w = this.host.clientWidth,
      h = this.host.clientHeight-this.tags.offsetHeight;
    if (!w || !h) return;
    if (this.w !== w || this.h !== h) {
      this.r.setSize(w, h);
      this.w = w;
      this.h = h;
    }
    const {x,width}=this.framing.frame(w,h);
    const labels=[];
    if(!this.view)for(const [p,label] of Object.entries(this.labels)){
      if(label.hidden)continue;
      const u=(.5+(this.keys[p].x-x)/width)*w;
      label.style.left=u+"px";
      labels.push({label,u});
    }
    // Keep neighbouring accidentals centred. Stagger only on close intervals.
    let prev=null;
    for(const item of labels){
      item.row=prev&&item.u-prev.u<(prev.label.offsetWidth+item.label.offsetWidth)/2+2?
        (prev.row===1?-1:1):0;
      if(item.row&&prev.row===0){
        prev.row=-1;
        prev.label.style.top="27%";
      }
      item.label.style.top=item.row===1?"76%":item.row===-1?"27%":"50%";
      prev=item;
    }
    this.r.render(this.scene, this.cam);
  }
}
