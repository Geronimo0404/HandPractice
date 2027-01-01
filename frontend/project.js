// Local downloads always create a new copy. No writable handle to the import.
function downloadCopy(blob,suffix){
  const link=document.createElement("a");
  const title=(model.title||filedata?.name?.replace(/\.[^.]+$/,"")||"HandPractice")
    .replace(/[\x00-\x1f<>:"/\\|?*]/g,"_").trim().slice(0,90);
  link.download=(title||"HandPractice")+suffix;
  link.href=URL.createObjectURL(blob);
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),10000);
}
function exportXML(){
  downloadCopy(new Blob([model.xml],{type:"application/xml"}),"-指法.musicxml");
}
function decodeFile(encoded){
  return Uint8Array.from(atob(encoded),c=>c.charCodeAt(0));
}
function snapshot(d){
  return d.events.map(n=>[n.id,n.bar,n.tick,n.p,n.h,n.f]);
}
function locate(d,time){
  const m=floorIndex(d.bars,time+.000001,b=>b[1]);
  const seg=d.tempo[floorIndex(d.tempo,time+.000001,b=>b[1])];
  const ticks=seg[0]+(time-seg[1])/seg[2]-d.bars[m][3];
  return {bar:m,offset:[Math.round(ticks*1000000),1000000]};
}
function position(d,ref,fallback){
  if(!ref||!Number.isInteger(ref.bar)||!Array.isArray(ref.offset)||ref.offset[1]<=0)return fallback;
  const bar=d.bars[ref.bar];
  if(!bar)return fallback;
  const tick=bar[3]+ref.offset[0]/ref.offset[1];
  if(!(tick>=bar[3]-.001&&tick<=bar[4]+.001))return fallback;
  const seg=d.tempo[floorIndex(d.tempo,tick+.0001,s=>s[0])];
  return Math.min(d.duration,Math.max(0,seg[1]+(tick-seg[0])*seg[2]));
}
function projectBusy(label){
  $("loading").hidden=false;
  $("cancel").hidden=true;
  progressView(label);
}
async function saveProject(){
  projectBusy("保存工程");
  try{
    const source=filedata||new File([model.original],(model.example||"AMinor")+".musicxml");
    const loop=transport.loop?transport.interval:null;
    const practice={alias:model.alias||undefined,rate:transport.rate,view:stage.view,enabled:transport.enabled,
      time:transport.t,at:locate(model,transport.t),selection:source.interval||null,loop,
      endpoints:loop?.map(t=>locate(model,t)),example:model.example||null};
    const msg=await HandPracticeAPI.saveProject({name:source.name,file:base64(new Uint8Array(await source.arrayBuffer())),
      noteCount:model.notation.refs.length,changes:edits,snapshot:snapshot(model),practice});
    downloadCopy(new Blob([decodeFile(msg.file)],{type:"application/zip"}),".xmlhp");
  }catch(e){
    dialog("无法保存工程");
    content.textContent=e.message;
  }finally{$("loading").hidden=true;}
}
function checkSnapshot(project,d){
  if(JSON.stringify(snapshot(d))!==JSON.stringify(project.snapshot))
    project.notice=[project.notice,"自动指法与保存时不同，已按当前版本重新计算。"].filter(Boolean).join(" ");
  const p=project.practice;
  if(p&&p.time>d.duration+.001){
    project.practice=null;
    project.notice="乐谱时间已变化，已重置练习位置。";
  }
}
function restorePractice(project){
  const p=project.practice;
  if(p){
    transport.rate=p.rate;
    const enabled={L:p.enabled.L,R:p.enabled.R};
    if(stage.hands.some(hand=>enabled[hand.side]))transport.setHands(enabled);
    if(p.loop&&p.loop[1]<=model.duration+.001){
      const pair=p.loop.map((t,i)=>position(model,p.endpoints?.[i],t));
      if(pair[1]>pair[0]){
        strip.selection=transport.interval=pair;
        transport.loop=true;
        strip.mode(true);
        $("loop").ariaPressed="true";
        $("loop").classList.add("on");
        $("loop").title="循环：开";
      }
    }
    transport.wait?.rebuild();
    setView(p.view);
    transport.jump(position(model,p.at,p.time));
  }
  if(project.notice){
    dialog("工程提示");
    content.textContent=project.notice;
  }
}
async function openFile(file){
  if(!/\.xmlhp$/i.test(file.name))return load(()=>compile(file),file);
  const epoch=++loadEpoch;
  transport.pause();
  projectBusy("载入工程");
  try{
    if(file.size>30000000)throw Error("工程文件超过大小限制");
    const project=await HandPracticeAPI.openProject({file:base64(new Uint8Array(await file.arrayBuffer()))});
    if(epoch!==loadEpoch)return;
    const source=new File([decodeFile(project.source)],project.name);
    if(project.recover){
      $("loading").hidden=true;
      dialog("无法恢复工程");
      content.textContent=project.recover;
      action("只打开原谱",()=>openFile(source));
      return;
    }
    const example=project.practice?.example;
    if(Object.hasOwn(preset,example)&&!project.selection&&!Object.keys(project.changes).length){
      const d=await get(example);
      const original=await source.text();
      if(epoch!==loadEpoch)return;
      if(d.original===original)
        return load(()=>Object.assign(d,{example}),null,{},project.practice.time,project);
    }
    if(project.selection)source.interval=project.selection;
    const seek=project.practice?.time??0;
    const changes=project.changes;
    return load(()=>compile(source,changes,false,source.interval,seek,project.practice),source,changes,seek,project);
  }catch(e){if(epoch===loadEpoch)error(e);}
}
