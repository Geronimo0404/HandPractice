// List metadata only. Fetch and validate the actual practice on selection.
let piecesRevision=0;
const pieceIcons={
  pin:'M8 3h8l-1 6 3 4v2H6v-2l3-4-1-6zM12 15v6',
  edit:'M4 16L17 3l4 4-13 13-5 1zM14 6l4 4',
  remove:'M6 6l12 12M18 6L6 18'
};
function pieceButton(label,action){
  const button=document.createElement("button");
  button.type="button";
  button.textContent=label;
  button.onclick=()=>Promise.resolve().then(action).catch(error);
  return button;
}
function iconButton(icon,label,action){
  const button=pieceButton("",action);
  button.className="pieceIcon piece-"+icon;
  button.title=label;button.ariaLabel=label;
  const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
  svg.setAttribute("viewBox","0 0 24 24");
  svg.setAttribute("aria-hidden","true");
  const path=document.createElementNS(svg.namespaceURI,"path");path.setAttribute("d",pieceIcons[icon]);
  svg.append(path);button.append(svg);
  return button;
}
function pieceRow({piece,title,pinned=false,demo=false}){
  const row=document.createElement("div");
  row.className="pieceRow";
  row.classList.toggle("current",piece===model?.piece);
  const selected=piece===model?.piece;
  const open=pieceButton("",async()=>{
    if(!selected){drawer.close();await practiceMemory.open(piece);}
    else drawer.close();
  });
  open.className="pieceOpen";
  const name=document.createElement("span");
  name.className="pieceName";name.textContent=title;
  if(demo){
    const source=document.createElement("span");
    source.className="pieceSource";source.textContent="示范乐曲";
    open.append(source);
  }
  open.append(name);
  open.title=title;open.dataset.piece=piece;
  open.setAttribute("aria-current",String(selected));
  const actions=document.createElement("div");
  actions.className="pieceActions";
  const pin=iconButton("pin",pinned?"取消置顶":"置顶",async()=>{
    pin.disabled=true;
    try{await HandPracticeAPI.pieces({action:"pin",piece,pinned:!pinned});await renderPieces();}
    finally{pin.disabled=false;}
  });
  pin.setAttribute("aria-pressed",String(pinned));
  const edit=iconButton("edit","重命名",()=>{
    if(row.classList.contains("editing"))return;
    row.classList.add("editing");
    const field=document.createElement("input");
    field.className="pieceNameField";field.value=title;field.maxLength=120;field.ariaLabel="曲名";
    open.replaceWith(field);
    let busy=false, cancelled=false;
    const finish=async()=>{
      if(busy||cancelled)return;
      const value=field.value.trim();
      if(!value){renderPieces();return;}
      if(value===title){renderPieces();return;}
      busy=true;
      try{
        const result=await HandPracticeAPI.pieces({action:"rename",piece,title:value});
        if(piece===model?.piece)$("title").textContent=model.title=model.alias=result.title;
        await renderPieces();
      }catch(e){busy=false;error(e);}
    };
    field.onkeydown=e=>{
      if(e.key==="Enter"&&!e.isComposing){e.preventDefault();finish();}
      if(e.key==="Escape"){e.preventDefault();e.stopPropagation();cancelled=true;renderPieces();}
    };
    field.onblur=()=>{if(!cancelled)finish();};
    field.select();
  });
  const remove=iconButton("remove","移除",async()=>{
    if(!confirm("移除「"+title+"」？原始乐谱与已保存的工程会保留，未保存的练习记录会被清除。"))return;
    if(selected){
      transport.pause();practiceMemory.owner=null;
      await stopTask();
    }
    await HandPracticeAPI.pieces({action:"remove",piece});
    if(selected){
      const {items}=await HandPracticeAPI.pieces();
      drawer.close();
      clearPlaylistView();
      if(items.length)await practiceMemory.open(items[0].piece);
    }
    if(drawer.open)await renderPieces();
  });
  actions.append(pin,edit,remove);
  row.append(open,actions);
  return row;
}
async function renderPieces(){
  const rev=++piecesRevision;
  const list=$("pieces");
  if(!local){
    list.replaceChildren(pieceRow({piece:"AMinor",title:preset.AMinor,demo:true,pinned:true}));
    return;
  }
  try{
    const {items}=await HandPracticeAPI.pieces();
    if(rev===piecesRevision)list.replaceChildren(...items.map(pieceRow));
  }catch(e){if(rev===piecesRevision&&drawer.open)error(e);}
}
