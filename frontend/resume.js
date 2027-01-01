// Session state is local to the Python service. Its random HTTP port can
// change on every launch. Never request a writable handle to the user's file.
const practiceMemory = {
  owner:null, seq:0, previous:"",
  state(){
    return {time:transport.t,rate:transport.rate,view:stage.view,
      enabled:{...transport.enabled},loop:transport.loop?transport.interval:null};
  },
  async adopt(data,project){
    this.owner=null;
    if(!local || (!data.job && data.example!=="AMinor"))return;
    const practice=this.state();
    try{
      const reply=await HandPracticeAPI.remember({job:data.job,example:data.job?undefined:data.example,practice,title:data.title,alias:project?.practice?.alias});
      if(model===data){
        data.piece=reply.piece||data.example;
        data.alias=reply.alias||"";
        if(data.alias)$("title").textContent=data.title=data.alias;
        this.owner=data;
        this.id=reply.id;
        this.seq=0;
        this.previous=JSON.stringify(practice);
      }
    }catch(e){
      if(model===data && !modal.open){
        dialog("无法记录本次练习");
        content.textContent="请使用保存工程保留进度。";
      }
    }
  },
  save(force=false){
    if(!this.owner || model!==this.owner || !ready)return;
    const now=performance.now();
    if(!force && transport.playing && now-this.saved<1000)return;
    const practice=this.state(),key=JSON.stringify(practice);
    if(key===this.previous)return;
    this.saved=now;
    this.previous=key;
    const seq=++this.seq;
    this.flushing=HandPracticeAPI.checkpoint({id:this.id,seq,practice},true).catch(()=>{
      if(seq===this.seq && model===this.owner)this.previous="";
    });
  },
  async open(piece){
    this.save(true);
    const epoch=++loadEpoch;
    projectBusy("载入工程");
    try{
      await this.flushing;
      const {source,practice,empty}=await HandPracticeAPI.resume(piece);
      if(epoch!==loadEpoch)return;
      if(empty){clearPlaylistView();return;}
      if(!source || source.example){
        if(!source && piece && piece!=="AMinor")throw Error("练习记录不存在");
        if(source?.example!=="AMinor")return loadExample("AMinor");
        return load(async()=>Object.assign(await get("AMinor"),{example:"AMinor"}),null,{},practice.time,{practice,automatic:true});
      }
      const file=new File([decodeFile(source.file)],source.name);
      if(Array.isArray(source.interval))file.interval=source.interval;
      const run=()=>compile(file,source.changes,false,file.interval,practice.time,practice);
      return load(run,file,source.changes,practice.time,{practice,automatic:true});
    }catch(e){
      if(epoch===loadEpoch)$("loading").hidden=true;
      throw e;
    }
  },
  async start(){
    if(!local)return loadExample("AMinor");
    try{await this.open();if(ready||document.body.classList.contains('emptyPlaylist'))return;}catch{}
    try{
      const {items}=await HandPracticeAPI.pieces();
      if(!items.some(item=>item.piece==="AMinor")){clearPlaylistView();return;}
    }catch{}
    await loadExample("AMinor");
    if(ready){
      dialog("未能恢复上次练习");
      content.textContent="已打开默认示范曲。";
    }
  }
};
window.addEventListener("pagehide",()=>practiceMemory.save(true));
document.addEventListener("visibilitychange",()=>{
  if(document.hidden)practiceMemory.save(true);
});
window.addEventListener("click",()=>practiceMemory.save(true));
window.addEventListener("change",()=>practiceMemory.save(true));
