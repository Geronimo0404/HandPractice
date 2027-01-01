import assert from 'node:assert/strict';
import vm from 'node:vm';
import {readFileSync} from 'node:fs';
class El {
  constructor(tag){this.tagName=tag;this.children=[];this.dataset={};this.attrs={};this.classes=new Set();this.classList={add:c=>this.classes.add(c),contains:c=>this.classes.has(c),toggle:(c,on)=>on?this.classes.add(c):this.classes.delete(c)};}
  append(...items){items.forEach(e=>{e.parent=this;this.children.push(e)})}
  replaceChildren(...items){this.children=[];this.append(...items)}
  replaceWith(el){const i=this.parent.children.indexOf(this);this.parent.children[i]=el;el.parent=this.parent}
  setAttribute(k,v){this.attrs[k]=v}
  select(){this.selected=true}
  focus(){}
  namespaceURI='http://www.w3.org/2000/svg';
}
let items=[{piece:'AMinor',title:'A 小调练习',pinned:true,demo:true},{piece:'abc',title:'测试',pinned:false,demo:false}];
const list=new El('div'),title=new El('h1'),drawer={open:true,close(){this.open=false}},model={piece:'abc'};
let calls=[],cleared=0,opened=[];
let fail;
const ctx=vm.createContext({
  local:true,model,drawer,document:{createElement:t=>new El(t),createElementNS:(_,t)=>new El(t)},
  $:id=>id==='pieces'?list:title,confirm:()=>true,error:e=>{fail=e},
  practiceMemory:{owner:model,open:async p=>opened.push(p)},transport:{pause(){}},
  stopTask:async()=>{},clearPlaylistView:()=>cleared++,
  HandPracticeAPI:{pieces:async(req={})=>{
    calls.push(req);const found=items.find(x=>x.piece===req.piece);
    if(req.action==='pin'){found.pinned=req.pinned;return found}
    if(req.action==='rename'){found.title=req.title;return found}
    if(req.action==='remove'){items=items.filter(x=>x.piece!==req.piece);return {removed:true}}
    return {items};
  }}
});
vm.runInContext(readFileSync(new URL('../frontend/pieces.js',import.meta.url),'utf8'),ctx);
const run=x=>vm.runInContext(x,ctx);
await run('renderPieces()');
assert.equal(list.children.length,2);
const row=i=>list.children[i],actions=i=>row(i).children[1].children;
assert.equal(row(0).children[0].children[0].textContent,'示范乐曲');
assert.equal(actions(0).length,3);assert.equal(actions(0)[0].attrs['aria-pressed'],'true');
assert.equal(actions(1)[0].title,'置顶');
await actions(1)[0].onclick();
assert.equal(items[1].pinned,true);
assert.equal(actions(1)[0].title,'取消置顶');
await actions(1)[1].onclick();
const field=row(1).children[0];assert.equal(field.tagName,'input');assert.equal(field.selected,true);
field.value='新曲名';field.onkeydown({key:'Enter',preventDefault(){}});
await new Promise(r=>setImmediate(r));
assert.equal(title.textContent,'新曲名');assert.equal(model.alias,'新曲名');
assert.equal(row(1).children[0].title,'新曲名');
await actions(0)[2].onclick();
assert.equal(items.length,1);
assert.equal(list.children.length,1);
await actions(0)[2].onclick();
assert.equal(items.length,0);assert.equal(cleared,1);assert.equal(fail,undefined);
console.log('Actual pieces.js: source label, 3 inline actions, pin, rename, inactive and active removal PASS');
