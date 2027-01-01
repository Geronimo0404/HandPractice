const $ = (id) => document.getElementById(id);
const local = !window.BUNDLE;
const get = async (key) =>
  window.BUNDLE?.[key] || (await HandPracticeAPI.resource(key));
const preset={AMinor:"A 小调练习"};
let loadEpoch=0;
let rig,
  model,
  filedata,
  edits = {},
  ready = false;
const modal = $("menu"),
  content = $("content");
function dialog(title) {
  $("heading").textContent = title;
  content.replaceChildren();
  if (!modal.open) modal.showModal();
}
function action(label, fn) {
  let b = document.createElement("button");
  b.textContent = label;
  b.onclick = () => {
    modal.close();
    fn();
  };
  content.append(b);
  return b;
}
function error(e) {
  $("loading").hidden = true;
  if($("drawer").open)$("drawer").close();
  if(e.name==='AbortError')return;
  const msg=String(e.message||e);
  dialog(/跨度|同时占用/.test(msg)?'跨度或指法超限':/结构|谱表|跳转|MSCZ|反复/.test(msg)?'暂不支持的乐谱结构':'无法打开');
  content.textContent = e.message || String(e);
  console.error(e);
}
$("close").onclick = () => modal.close();
function stamp(t) {
  return String(Math.floor(t / 60)).padStart(2,"0") + ":" + String(Math.floor(t % 60)).padStart(2, "0");
}
function openStage() {
  try {
    return new Stage($("piano"));
  } catch (e) {
    error(
      Error("无法启动 3D 画面。请在 Edge 或 Chrome 中开启图形加速后重新打开。"),
    );
    throw e;
  }
}
const stage = openStage();
const strip = new ScoreStrip(
  $("strip"),
  (t) => {
    transport.pause();
    transport.jump(t, false);
  },
  (range) => {
    transport.interval = range;
    transport.pause();
    transport.loop = Boolean(range);
    transport.wait?.rebuild();
    $("loop").title="循环：开";
    if (range){strip.browse=0;transport.jump(range[0],true);}
  },
);
const transport = new Transport((t, follow) => {
  displayTempo(t);
  model.motion.paint(transport.enabled,t);
  stage.draw(t,transport.enabled,transport.playing,transport.wait);
  strip.draw(t, follow);
  const label=stamp(t / transport.rate);
  if($("clock").textContent!==label){
    $("clock").textContent=label;
    $("seek").ariaValueText=label;
  }
  practiceMemory.save();
  $("seek").style.setProperty("--pos",100*t/model.duration+"%");
  $("seek").value = (t / model.duration) * 1000;
  if($("play").ariaLabel===(transport.playing?"暂停":"播放"))return;
  $("symbol").setAttribute(
    "d",
    transport.playing ? "M5 4h5v16H5z M14 4h5v16h-5z" : "M6.6 4v16l14-8z",
  );
  $("play").ariaLabel = transport.playing ? "暂停" : "播放";
  $("play").title = $("play").ariaLabel+"（Space）";
});
transport.onLocate=()=>{if(stage.framing)stage.framing.reset=true;};
async function load(loader, file = null, changes = {}, position = 0, project = null) {
  const epoch=++loadEpoch;
  if (ready) transport.pause();
  if(!file)stopTask();
  $("loading").hidden = false;
  $("cancel").hidden=true;
  progressView("加载乐谱和动画");
  try {
    const data = await loader();
    if(epoch!==loadEpoch)return;
    if (data.error) throw Error(data.error);
    $("cancel").hidden=true;
    progressView("加载乐谱和动画",file?3:null);
    await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
    rig ??= await get("rig");
    if(epoch!==loadEpoch)return;
    data.motion??=new MotionBuffer(data);
    await strip.load(data);
    if(epoch!==loadEpoch)return;
    if(project && !project.automatic)checkSnapshot(project,data);
    if(file)progressView("加载乐谱和动画",4);
    stage.load(data, rig);
    if (!file || file !== filedata) transport.rate = 1;
    model = data;
    filedata = file;
    edits = changes;
    data.title=data.notation.title || file?.name.replace(/\.[^.]+$/,"").trim() || "乐谱";
    $("title").textContent=data.title;
    $("edit").hidden = !local || !$("developer").checked;
    updateReport(data);
    strip.selection=null;strip.mark();
    $("loop").ariaPressed="false";
    $("loop").title="循环：关";
    $("loop").classList.remove("on");
    transport.load(data,position);
    if(project)restorePractice(project);
    if(file)progressView("加载乐谱和动画",5);
    showHands();
    await practiceMemory.adopt(data,project);
    if(epoch!==loadEpoch)return;
    ready = true;
    setPlaylistEmpty(false);

    $("loading").hidden = true;
  } catch (e) {
    if(epoch!==loadEpoch||e.name==="AbortError")return;
    stopTask();
    if(project?.automatic)throw e;
    if (ready) {
      await strip.load(model);
      strip.selection = transport.interval;
      strip.mode($("loop").ariaPressed==="true");
      strip.mark();
      showHands();
      transport.refresh();
    }
    error(e);
    if(file&&project)action("只打开原谱",()=>openFile(new File([file],file.name)));
    else if(file)action("选择较短乐段", () => choose(file));
  }
}
async function choose(f) {
  const epoch=++loadEpoch;
  $("loading").hidden = false;
  try {
    const m = f.meta || (await compile(f, {}, true));
    if(epoch!==loadEpoch)return;
    if (m.error) throw Error(m.error);
    f.meta = m;
    dialog("选择练习小节");
    let desc = document.createElement("p");
    desc.textContent =
      (m.expanded ? "按演奏顺序展开反复后 " : "") +
      "共 " +
      m.bars +
      " 小节 · " +
      m.notes +
      " 个音符";
    content.append(desc);
    if (/\.mscz$/i.test(f.name)) {
      const note = document.createElement("p");
      note.textContent = "MSCZ 试读可能遗漏表情、连奏或跨谱表信息。需要完整记谱时请导出 MusicXML。";
      content.append(note);
    }
    function field(label, value) {
      let row = document.createElement("label");
      row.className = "row";
      row.textContent = label;
      let n = document.createElement("input");
      n.type = "number";
      n.min = 1;
      n.max = m.bars;
      n.value = value;
      n.style.cssText = "width:95px;font:inherit;padding:6px";
      row.append(n);
      content.append(row);
      return n;
    }
    let left = field("起始小节", f.interval?.[0] || 1),
      right = field("结束小节", f.interval?.[1] || Math.min(m.bars, 8));
    const go = action("打开选段", () => {});
    go.onclick = () => {
      let a = +left.value,
        b = +right.value;
      if (
        !Number.isInteger(a) ||
        !Number.isInteger(b) ||
        a < 1 ||
        b > m.bars ||
        a > b
      ) {
        desc.textContent = "请在 1 至 " + m.bars + " 之间选择有效区间";
        return;
      }
      modal.close();
      const part = new File([f], f.name);
      part.meta = m;
      part.interval = [a, b];
      load(() => compile(part), part);
    };
    if (f.interval && f.interval[1] < m.bars)
      action("下一段", () => {
        left.value = f.interval[1] + 1;
        right.value = Math.min(m.bars, f.interval[1] * 2 - f.interval[0] + 1);
        go.click();
      });
  } catch (e) {
    if(epoch===loadEpoch)error(e);
  } finally {
    if(epoch===loadEpoch)$("loading").hidden = true;
  }
}
function base64(bytes) {
  let s = "";
  for (let i = 0; i < bytes.length; i += 16384)
    s += String.fromCharCode(...bytes.subarray(i, i + 16384));
  return btoa(s);
}
const drawer=$("drawer");
function setPlaylistEmpty(empty){
  document.body.classList.toggle("emptyPlaylist",empty);
  $("emptyLibrary").hidden=!empty;
  for(const id of ["save","export","angle","edit"])$(id).disabled=empty;
}
function clearPlaylistView(){
  transport.pause();
  ready=false;
  practiceMemory.owner=null;
  stopTask();
  transport.track=null;
  if(transport.wait)transport.wait.sequence=null;
  model=null;filedata=null;edits={};
  $("title").textContent="HandPractice";
  $("report").hidden=true;
  $("whole").hidden=true;
  $("loading").hidden=true;
  setPlaylistEmpty(true);
}
function loadExample(id){
  return load(async()=>Object.assign(await get(id),{example:id}));
}
$("library").title="侧边栏";
$("library").onclick=()=>{
  if(!ready&&!document.body.classList.contains("emptyPlaylist"))return;
  transport.pause();
  $("whole").hidden=!filedata?.interval;
  renderPieces();
  drawer.showModal();
  $("library").ariaExpanded="true";
};
$("dismiss").onclick=()=>drawer.close();
drawer.onclose=()=>{$("library").ariaExpanded="false";};
drawer.onclick=e=>{if(e.target===drawer&&e.clientX>=drawer.getBoundingClientRect().right)drawer.close();};
$("whole").onclick=()=>{drawer.close();openFile(new File([filedata],filedata.name));};
$("save").onclick=()=>{drawer.close();saveProject()};
$("export").onclick=()=>{drawer.close();exportXML()};
$("developer").onchange=()=>{
  $("diagnostics").hidden=!$("developer").checked;
  $("edit").hidden=!ready || !local || !$("developer").checked;
  if(!$("developer").checked)$("skeleton").checked=false;
  $("skeleton").onchange();
  if(ready)updateReport(model);
};
$("skeleton").onchange=()=>{
  stage.debug=$("developer").checked&&$("skeleton").checked;
  if(ready)transport.refresh(false);
};
$("report").onclick = () => {
  if(!$("developer").checked)return;
  drawer.close();
  transport.pause();
  const checked=model.checks?.filter(Boolean).length || 0;
  const partial=model.blocks && checked<model.blocks.length;
  dialog(model.warnings.length+" 条提示 · "+(model.failed?.length??0)+" 个触键偏差音"+(partial?"（已检查 "+checked+"/"+model.blocks.length+" 段）":""));
  const rows=[...model.warnings].sort((a,b)=>a[0]-b[0]);
  const groups=new Map();
  for(const [,msg] of rows){
    const key=warningType(msg);
    groups.set(key,(groups.get(key)||0)+1);
  }
  const filter=document.createElement("select");
  filter.ariaLabel="筛选提示类型";
  filter.add(new Option("全部提示",""));
  for(const [key,count] of groups)filter.add(new Option(key+" · "+count,key));
  function list(){
    content.replaceChildren(filter);
    content.scrollTop=0;
    for (let [t,msg] of rows) {
      const group=warningType(msg);
      if(filter.value && group!==filter.value)continue;
      const m=model.bars[floorIndex(model.bars,t+.0005,b=>b[1])][0]+1+(model.offset||0);
      const name=msg.replace(/^L · /,'左手 ').replace(/^R · /,'右手 ');
      action(group+"　"+m+" 小节 · "+t.toFixed(3)+" s　"+name,()=>transport.jump(t));
    }
  }
  filter.onchange=list;
  list();
};
$("open").hidden = !local;
$("open").onclick = () => {
  transport.pause();
  drawer.close();
  $("file").click();
};
$("emptyImport").onclick=()=>$("file").click();
$("file").onchange = () => {
  let f = $("file").files[0];
  if (f) openFile(f);
  $("file").value = "";
};
$("edit").onclick = () => {
  transport.pause();
  dialog("指法");
  const e = model.events.filter((e) => e.id !== null && !e.audioOnly);
  if (!e.length) {
    content.textContent = "本段没有可独立编辑的谱面音符。";
    return;
  }
  const nearest = e.reduce((a, b) =>
    Math.abs(a.a - transport.t) < Math.abs(b.a - transport.t) ? a : b,
  );
  let modified = { ...edits };
  for (let n of e.filter((n) => Math.abs(nearest.a - n.a) < 0.001)) {
    let row = document.createElement("div");
    row.className = "row";
    row.textContent =
      (n.h === "L" ? "左手" : "右手") +
      " · " +
      model.notation.pitch(n).n + model.notation.pitch(n).oct +
      "　" +
      n.f +
      " 指";
    let s = document.createElement("select");
    for (let i = 0; i <= 5; i++)
      s.add(new Option(i ? i + " 指" : "原谱 / 自动", i));
    s.value = modified[n.id]?.finger ?? modified[n.id] ?? 0;
    s.onchange = () => {
      if (+s.value) modified[n.id] = {finger:+s.value,hand:n.h};
      else delete modified[n.id];
    };
    row.append(s);
    content.append(row);
  }
  let source =
    filedata || new File([model.original || model.xml], "练习.musicxml");
  action("应用并重新计算", () =>
    load(() => compile(source, modified,false,source.interval,transport.t), source, modified, transport.t),
  );
  action("导出当前指法", exportXML);
};
function setView(view){
  stage.view=+!!view;
  $("piano").classList.toggle("side",!!stage.view);
  stage.paint();
  $("angle").classList.toggle("on",!!stage.view);
  $("angle").title=$("angle").ariaLabel=stage.view?"切换至俯视":"切换至侧视";
}
$("angle").onclick = () => setView(!stage.view);
$("play").onclick = () => transport.toggle();
// The score clock is expressed in seconds at the printed tempo.
function nativeTempo(t) {
  const seg = model.tempo[floorIndex(model.tempo, t + 1e-7, (v) => v[1])];
  return 60 / (480 * seg[2]);
}
function displayTempo(t) {
  const orig = nativeTempo(t);
  if(displayTempo.last!==transport.rate){
    for(const b of presets)b.ariaPressed=String(Math.abs(+b.dataset.rate-transport.rate)<1e-7);
    displayTempo.last=transport.rate;
  }
  const value=+(orig*transport.rate).toFixed(2);
  if(document.activeElement!==$("speed") && $("speed").valueAsNumber!==value)
    $("speed").value=value;

}
function setRate(r) {
  transport.audio.stop();
  model.motion.rateChanged(transport.rate,r);
  transport.rate = r;
  transport.refresh(false);
}
let baseTempo;
$("speed").onfocus = () => {
  baseTempo = nativeTempo(transport.t);
  $("speed").select();
};
$("speed").onkeydown = (e) => {
  if (e.key === "Enter") e.target.blur();
  if (e.key === "Escape") {
    e.target.value = "";
    e.target.blur();
  }
};
$("speed").onchange = (e) => {
  const bpm = e.target.valueAsNumber;
  if (Number.isFinite(bpm) && bpm >= 1 && bpm <= 999)
    setRate(bpm / (baseTempo || nativeTempo(transport.t)));
};
$("speed").onblur = () => displayTempo(transport.t);
$("original").onclick = () => setRate(1);
$("seek").oninput = () => {
  strip.browse=0;
  let t = (+$("seek").value / 1000) * model.duration;
  let [a, b] = transport.window();
  transport.jump(
    transport.playing && transport.loop && (t < a || t >= b) ? a : t,
  );
};
const presets=[...document.querySelectorAll("[data-rate]")];
for(const b of presets)b.onclick=()=>setRate(+b.dataset.rate);
function tempoStep(id,dir){
  const el=$(id);
  let timer,held;
  function step(){
    const tempo=nativeTempo(transport.t);
    const target=Math.min(999,Math.max(1,Math.round(tempo*transport.rate*100)/100+dir));
    setRate(target/tempo);
  }
  function stop(){
    clearTimeout(timer);
    held=false;
  }
  el.onpointerdown=e=>{
    if(e.button!==0||!ready)return;
    el.setPointerCapture(e.pointerId);
    $("speed").blur();
    stop();
    held=true;
    step();
    function repeat(){
      if(!held)return;
      step();
      timer=setTimeout(repeat,90);
    }
    timer=setTimeout(repeat,380);
  };
  el.onpointerup=el.onpointercancel=el.onlostpointercapture=stop;
  el.onclick=e=>{if(!e.detail && ready)step()};
  window.addEventListener("blur",stop);
}
tempoStep("slower",-1);
tempoStep("faster",1);
$("home").onclick=()=>{strip.browse=0;transport.jump(transport.window()[0]);};
$("loop").onclick = () => {
  const on=!strip.picking;
  if(on)transport.pause();
  transport.audio.stop();
  transport.loop=false;
  transport.interval=null;
  if(transport.wait.active)transport.pause();
  transport.wait.rebuild();
  strip.selection=null;
  strip.mode(on);
  $("loop").classList.toggle("on",on);
  $("loop").ariaPressed=String(on);
  $("loop").title=on?"循环：开":"循环：关";
  transport.refresh(false);
};
function showHands(){
  strip.hands(transport.enabled);
  for(const h of "LR"){
    const b=$("hand"+h);
    b.ariaPressed=String(transport.enabled[h]);
    b.hidden=stage.hands.length<2;
  }
}
for(const h of "LR")$("hand"+h).onclick=()=>{
  const enabled={...transport.enabled,[h]:!transport.enabled[h]};
  if(!enabled.L&&!enabled.R)enabled[h==="R"?"L":"R"]=true;
  transport.setHands(enabled);
  showHands();
  transport.refresh(false);
};
window.onkeydown = (e) => {
  if (
    e.code === "Space" &&
    ready && $("loading").hidden &&
    !modal.open && !drawer.open &&
    !["INPUT", "SELECT"].includes(e.target.tagName)
  ) {
    e.preventDefault();
    transport.toggle();
  }
};
window.addEventListener("resize", () => {
  if (ready) {
    strip.fit();
    transport.refresh();
  }
});
document.addEventListener("visibilitychange", () => {
  if (document.hidden && ready) transport.pause();
});
$("cancel").onclick=cancelWork;
$("cache").onclick=cancelWork;
window.addEventListener("pageshow",e=>{
  if(e.persisted && ready){
    strip.fit();
    transport.refresh(false);
    focusMotion(transport.t);
  }
});
window.addEventListener("pagehide",e=>{
  if(ready)transport.pause();
  // Frozen history entries keep their task and resume polling on pageshow.
  if(!e.persisted && currentJob?.key)HandPracticeAPI.cancel({job:currentJob.key},true).catch(()=>{});
});
$("seek").title="播放位置";
$("open").removeAttribute("title");
$("cache").removeAttribute("title");
setupPractice(transport);
practiceMemory.start();
