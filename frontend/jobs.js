// One active import, one in-memory cache for its complete performance clock.
let currentJob = null;
// Serialize creation, never allow a late /compile to replace a newer job.
let launching=Promise.resolve();
const sleep = ms => new Promise(r => setTimeout(r,ms));
// Only count completed work. Five foreground operations for a score import:
// parse, plan, first playable motion, notation layout, scene installation.
// A file inspection or a seek has no known work denominator.
function progressView(label,finished=null) {
  const node=$("phase"),bar=$("work");
  const text=/载入工程/.test(label)?"正在载入工程…":
    /保存工程/.test(label)?"正在保存工程…":
    /加载|载入演奏/.test(label)?"正在载入演奏…":
    /解析/.test(label)?"正在解析乐谱…":
    /生成.*指法|分配/.test(label)?"正在生成指法…":
    /检查/.test(label)?"正在检查演奏动作…":"正在生成演奏动作…";
  if(node.textContent!==text)node.textContent=text;
  if(finished===null)bar.removeAttribute("value");
  else{
    bar.max=5;
    bar.value=Math.max(bar.value,finished);
  }
}
function stopTask() {
  const task=currentJob;
  currentJob=null;
  if(task?.data?.motion && task.seen<task.data.blocks.length){
    task.data.motion.finish("已取消后台计算");
    if(model===task.data)updateReport(model);
  }
  $('cache').hidden=true;
  if(task) {
    task.stopped=true;
    if(task.key) return HandPracticeAPI.cancel({job:task.key}).catch(()=>{});
  }
}
function cancelWork(){
  ++loadEpoch;
  stopTask();
  $('loading').hidden=true;
  if(ready)transport.pause();
}
function warningType(msg){
  if(/动作未完成|动作不可用/.test(msg))return "动作生成";
  if(/拇指与手掌网格相交/.test(msg))return '同手自碰撞';
  if(/指网格相交/.test(msg))return '同手指间碰撞';
  if(/双手距离|网格包络|三维网格相交/.test(msg))return '双手碰撞风险';
  if(/落点|键深|触面|off |shifted/.test(msg))return '触键偏离';
  if(/键面相交/.test(msg))return '碰键';
  if(/跨度|anatomy/.test(msg))return '跨度超限';
  if(/腕部|手指过近|组合手型|虎口|solver|speed/.test(msg))return '手型与动作';
  if(/不支持|暂不|未支持|模拟|装饰|MSCZ/.test(msg))return '乐谱支持范围';
  return '指法与时值';
}
function updateReport(data){
  $('report').hidden=!$('developer').checked||!data.warnings.length;
  $('report').textContent='动作提示 · '+data.warnings.length;
  $('report').title='动作提示';
}
function prioritize(t) {
  if(currentJob?.data===model && !currentJob.stopped)currentJob.position=t;
}
// A seek must not wait behind an old poll on a busy rendering thread.
function focusMotion(t){
  const task=currentJob;
  if(!task || task.stopped || task.data!==model)return;
  task.position=t;
  task.revision++;
  clearTimeout(task.focusTimer);
  task.focusTimer=setTimeout(()=>{
    if(currentJob===task&&!task.stopped)
      HandPracticeAPI.priority({job:task.key,position:task.position,revision:task.revision,
        loop:transport.loop?transport.interval:null}).catch(()=>{});
  },45);
}
function installBlock(task,index,b){
  const d=task.data;
  if(task!==currentJob||task.stopped||d.checks[index])return;
  const [lo,hi]=d.blocks[index];
  // A rejected held note can invalidate an interval before this block.
  const watch=model===d && (!transport.playing||transport.wait?.active);
  const previous=watch && d.hands.map(h=>d.motion.state(h,transport.t));
  const warn=(t,m)=>{
    const key=t+'|'+m;
    if(!task.messages.has(key))d.warnings.push([t,m]);
    task.messages.add(key);
  };
  for(const h of d.hands){
    const error=b.begin!==lo||b.last!==hi?'分段位置不匹配':b.handErrors?.[h];
    const reason=d.motion.install(h,lo,hi,b.paths?.[h],error);
    if(reason)warn(d.times[lo],h+' · 动作不可用 · '+reason);
  }
  const localized=d.motion.rejectIntervals(b.invalidIntervals);
  if(!localized)d.motion.rejectEvents(b.failed||[]);
  d.failed=[...new Set(d.failed.concat(b.failed||[]))];
  if(localized){
    for(const [h,ranges] of Object.entries(b.invalidIntervals))
      for(const [start] of ranges)warn(d.times[start],h+' · 动作不可用 · 触键偏离');
  }else for(const id of b.failed||[]){
    const e=d.motion.events.get(id);
    if(e)warn(e.a,e.h+' · 动作不可用 · 触键偏离');
  }
  d.checks[index]={error:!!Object.keys(b.handErrors||{}).length,stats:b.stats,collision:b.collision,checked:b.checked};
  for(const [t,m] of b.warnings||[])warn(t,m);
  task.seen++;
  if(model===d){
    updateReport(d);
    if((!transport.playing||transport.wait?.active)){
      const t=transport.t;
      if(d.hands.some((h,i)=>previous[i]!==d.motion.state(h,t)))transport.refresh(false);
      else d.motion.paint(transport.enabled,t);
    }
  }
}
// Count only the contiguous, processed prefix from the requested attack.
// A rejected hand is terminal, not buffer credit: never wait for it again.
// The actual grey ranges still come exclusively from MotionBuffer.ranges.
function primed(task){
  const d=task.data, age=(performance.now()-task.since)/1000;
  const i=d.blocks.findIndex(([,end])=>d.times[end]>task.position);
  if(i<0 || age>=32)return true;
  // A restored score can play immediately, even if the local tile is missing.
  if(task.restored)return !!d.checks[i] || age>=.2;
  if(!d.checks[i])return false;
  const measured=task.measured||0;
  const speed=measured?task.seconds/Math.max(.001,age):1;
  const target=Math.max(10,Math.min(20,14*task.rate/Math.max(.25,speed)))*task.rate;
  const end=Math.min(d.duration,task.loop?.[1]??Infinity,task.position+target);
  let until=task.position;
  for(let k=i;k<d.blocks.length && until<end;k++){
    if(!d.checks[k])break;
    until=d.times[d.blocks[k][1]];
    if(d.checks[k].error)return true;
  }
  return until>=end-1e-5 || (age>=20 && until-task.position>=10*task.rate);
}
async function compile(file,changes={},inspect=false,interval=file.interval,position=0,practice=null){
  const previous=stopTask();
  const task=currentJob={file,position,seen:0,rate:practice?.rate||1,loop:practice?.loop,
    revision:0,measured:0,seconds:0,cached:0,delay:130};
  $('cancel').hidden=false;
  progressView(practice?'加载乐谱和动画':'解析乐谱');
  function check(){
    if(task.stopped||task!==currentJob)throw new DOMException('已取消','AbortError');
  }
  async function poll(){
    check();
    const msg=await HandPracticeAPI.poll({job:task.key,batch:true,seen:task.seen,header:!!task.data,position:task.position,revision:task.revision,
      loop:task.data && task.data===model ? (transport.loop?transport.interval:null) : task.loop});
    check();
    if(msg.restored)task.restored=true;
    if(msg.header) {
      const d=task.data=msg.header;
      if(!inspect) {
        d.job=task.key;
        task.messages=new Set(d.warnings.map(([t,m])=>t+'|'+m));
        d.paths=Object.fromEntries(d.hands.map(h=>[h,new Array(d.times.length)]));
        d.failed??=[];d.checks=[];
        d.motion=new MotionBuffer(d);
        task.since=performance.now();
        if(!file.meta)file.meta={bars:d.bars.length,notes:d.source.length,expanded:d.expanded};
      }
    }
    if(msg.data){
      installBlock(task,msg.block,msg.data);
      if(msg.cached)task.cached++;
      else{
        const [a,b]=task.data.blocks[msg.block];
        task.measured++;
        task.seconds+=task.data.times[b]-task.data.times[a];
      }
    }
    for(const part of msg.batch||[]){
      installBlock(task,part.block,part.data);
      task.cached++;
    }
    task.delay=msg.ready>task.seen?0:task.restored?40:task.presented?225:practice?65:145;
    const count=task.data?.blocks?.length;
    if(msg.motionError)throw Error(msg.motionError);
    if(count)$('cache').hidden=task.seen>=count;
    if(!$('loading').hidden && !task.presented){
      const phase=msg.phase||"解析乐谱";
      const completed=inspect?null:count?2:/解析/.test(phase)?null:1;
      progressView(phase,completed);
    }
    if(msg.done && count && task.seen<count && !msg.data)throw Error("未返回剩余动作");
    if(msg.done && (!count||task.seen===count)) {
      if(!task.data)throw Error('没有收到乐谱');
      currentJob=null;
      $('cache').hidden=true;
      return true;
    }
    return false;
  }
  function finishMotion(e){
    const d=task.data;
    d.motion.finish(e.message||"后台计算中断");
    currentJob=null;
    task.stopped=true;
    $('cache').hidden=true;
    HandPracticeAPI.cancel({job:task.key}).catch(()=>{});
    if(d===model){
      updateReport(d);
      if((!transport.playing||transport.wait?.active))transport.refresh(false);
    }
    return d;
  }
  async function background(){
    try {
      while(!task.stopped){
        await sleep(task.delay);
        if(await poll())break;
      }
    } catch(e) {
      if(task.stopped)return;
      finishMotion(e);
    }
  }
  try{
    await previous;check();
    const bytes=await file.arrayBuffer();check();
    const start=launching.then(()=>{check();return HandPracticeAPI.compile({file:base64(new Uint8Array(bytes)),changes,inspect,
      mscz:/\.mscz$/i.test(file.name),interval:interval||'all',position,name:file.name,loop:task.loop});});
    launching=start.catch(()=>{});
    const job=await start;
    task.key=job.job;
    if(task.stopped)await HandPracticeAPI.cancel({job:task.key}).catch(()=>{});
    check();
    while(true){
      const done=await poll();
      if(inspect && done)return task.data;
      // Bounded startup only. Once installed, even a cold seek has
      // immediate sound and notation. No deferred seek/resume callbacks.
      if(!inspect && task.data && (done || primed(task))){
        task.presented=true;
        if(!done)background();
        return task.data;
      }
      await sleep(task.delay);
    }
  }catch(e){
    if(task.stopped||task!==currentJob)throw new DOMException('已取消','AbortError');
    if(task.data?.motion)return finishMotion(e);
    stopTask();
    throw e;
  }
}
