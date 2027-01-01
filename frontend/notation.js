// Display metadata is derived only from the printed copy. Never rewrite the export.
const ScoreLabels = (() => {
  const value=(e,k)=>e.querySelector(k)?.textContent.trim()||"";
  const acc=n=>({"-2":"𝄫","-1":"♭","0":"","1":"♯","2":"𝄪"}[Number(n)]??"");
  const cls={C:0,D:2,E:4,F:5,G:7,A:9,B:11};
  const spells="C C♯ D D♯ E F F♯ G G♯ A A♯ B".split(" ");
  const altSpells="C D♭ D E♭ E F G♭ G A♭ A B♭ B".split(" ");
  const kinds={
    major:["",[0,4,7]],minor:["m",[0,3,7]],augmented:["+",[0,4,8]],diminished:["°",[0,3,6]],
    dominant:["7",[0,4,7,10]],"major-seventh":["maj7",[0,4,7,11]],"minor-seventh":["m7",[0,3,7,10]],
    "diminished-seventh":["°7",[0,3,6,9]],"half-diminished":["ø7",[0,3,6,10]],
    "augmented-seventh":["+7",[0,4,8,10]],"major-minor":["m(maj7)",[0,3,7,11]],
    "major-sixth":["6",[0,4,7,9]],"minor-sixth":["m6",[0,3,7,9]],
    "suspended-second":["sus2",[0,2,7]],"suspended-fourth":["sus4",[0,5,7]],
    power:["5",[0,7]],other:["",[]],none:["N.C.",[]]
  };
  for(const [i,name] of ["ninth","11th","13th"].entries())
    for(const [base,suffix] of [["dominant",""],["major","maj"],["minor","m"]])
      kinds[base+"-"+name]=[suffix+(9+i*2),[...kinds[base==="dominant"?base:base+"-seventh"][1],...[14,17,21].slice(0,i+1)]];
  const raise=s=>s.replace(/[0-9]/g,c=>"⁰¹²³⁴⁵⁶⁷⁸⁹"[+c]);
  function chord(parts){
    const item=k=>parts.find(e=>e.localName===k);
    const k=item("kind"),name=k?.textContent.trim();
    const root=item("root"),step=root&&value(root,"root-step"),alter=root&&Number(value(root,"root-alter"));
    const custom=k?.getAttribute("text")?.trim();
    if(name==="none")return custom||"N.C.";
    let label=step?step+acc(alter):item("function")?.textContent.trim()||item("numeral")?.querySelector("numeral-root")?.getAttribute("text");
    if(!label)return "";
    const [suffix,tones]=Object.hasOwn(kinds,name)?kinds[name]:[name||"",[]];
    let tail=custom||suffix;
    tail=tail.replace(/#(?=\d)/g,"♯").replace(/b(?=\d)/g,"♭");
    label+=raise(tail);
    const changes=[];
    for(const d of parts.filter(n=>n.localName==="degree"&&n.getAttribute("print-object")!=="no")){
      const mod=value(d,"degree-type"),a=acc(value(d,"degree-alter"));
      const spec=(mod==="subtract"?"no":mod==="add"&&!a?"add":"")+a+value(d,"degree-value");
      if(!tail.includes(spec))changes.push(raise(spec));
    }
    if(changes.length)label+="("+changes.join(",")+")";
    const bass=item("bass"),inv=Number(item("inversion")?.textContent||0);
    if(bass&&value(bass,"bass-step"))label+="/"+value(bass,"bass-step")+acc(value(bass,"bass-alter"));
    else if(inv>0&&step){
      const letters="CDEFGAB";
      const j=(name==="power"?4:name==="suspended-second"&&inv===1?1:name==="suspended-fourth"&&inv===1?3:name?.endsWith("-sixth")&&inv===3?5:2*inv);
      const letter=letters[(letters.indexOf(step)+j)%7];
      const diff=((cls[step]+alter+tones[inv]-cls[letter]+30)%12)-6;
      label+=Math.abs(diff)<=2&&!changes.length?"/"+letter+acc(diff):" ("+inv+"转位)";
    }
    return label;
  }
  function harmony(h){
    const groups=[];
    for(const node of h.children){
      if(["root","function","numeral"].includes(node.localName))groups.push([]);
      groups.at(-1)?.push(node);
    }
    return groups.map(chord).filter(Boolean).join("/");
  }
  function read(d){
    const doc=new DOMParser().parseFromString(d.xml,"application/xml");
    const measures=doc.querySelectorAll("part > measure");
    let div=1,fifths=0;
    const pitches=[],symbols=[],keys=[],refs=[];
    for(const [m,bar] of measures.entries()){
      const range=d.bars[m];
      let pos=0,ordinal=0;
      for(const node of bar.children){
        const tag=node.localName;
        if(tag==="attributes"){
          div=Number(value(node,"divisions"))||div;
          if(node.querySelector("fifths"))fifths=Number(value(node,"fifths"));
        }else if(tag==="harmony"){
          if(range&&node.getAttribute("print-object")!=="no"){
            const tick=range[3]+pos+Number(value(node,"offset")||0)*480/div;
            const tempo=d.tempo[floorIndex(d.tempo,tick+.001,s=>s[0])];
            const label=harmony(node);
            const t=tempo[1]+(tick-tempo[0])*tempo[2];
            if(label&&Number.isFinite(t))symbols.push({t:Math.max(0,t),label});
          }
          node.removeAttribute("default-x");
        }else if(tag==="note"){
          const p=node.querySelector("pitch");
          if(p){
            const step=value(p,"step"),oct=Number(value(p,"octave")),a=Number(value(p,"alter"));
            const midi=(oct+1)*12+cls[step]+a;
            pitches.push({midi,n:step+acc(a),oct});
            refs.push([bar.parentNode.id,m,ordinal,value(node,"staff")||"1",value(node,"voice")||"1",step,a,oct]);
          }
          if(!node.querySelector("chord,grace"))pos+=Number(value(node,"duration"))*480/div;
          ordinal++;
        }else if(tag==="backup"||tag==="forward"){
          pos+=(tag==="backup"?-1:1)*Number(value(node,"duration"))*480/div;
        }
      }
      keys[m]=fifths;
    }
    const chords=[];
    for(const s of symbols.sort((a,b)=>a.t-b.t)){
      const last=chords.at(-1);
      if(last&&Math.abs(last.t-s.t)<.00001){
        if(!last.label.split(" · ").includes(s.label))last.label+=" · "+s.label;
      }else chords.push(s);
    }
    // Our overlay provides matching typography above the staff and keyboard.
    // Only suppress OSMD duplicates on the render copy.
    if(chords.length)doc.querySelectorAll("harmony").forEach(h=>h.remove());
    const written=new Map();
    for(const n of d.source)written.set(n.tick+"/"+n.p,pitches[n.id]);
    function pitch(e){
      const v=pitches[e.id];
      if(v?.midi===e.p)return v;
      return written.get(e.tick+"/"+e.p) || {n:(keys[e.bar]<0?altSpells:spells)[e.p%12],oct:Math.floor(e.p/12)-1};
    }
    const title=value(doc,"work > work-title")||value(doc,"movement-title");
    return {pitch,refs,chords,title,xml:chords.length?new XMLSerializer().serializeToString(doc):d.xml};
  }
  function show(label,info){
    const text=info.n+info.oct;
    if(label.dataset.name===text)return;
    label.dataset.name=text;
    const sub=document.createElement("sub");
    sub.textContent=info.oct;
    label.replaceChildren(document.createTextNode(info.n),sub);
  }
  return {read,show};
})();
