"""Exercise the production Three.js piano with both orthographic views."""
import os,time,tempfile
from smoke import launch, close
from playwright.sync_api import sync_playwright

TEST="""view=>{
    setView(view);
    const keys=Object.entries(stage.keys).map(([p,k])=>[Number(p),k]);
    const check=(ok,msg)=>{if(!ok)throw Error(msg)};
    check(keys.length===88,'keyboard size');
    const source={L:0x55bbbe,R:0xd8bd87,midi:0x8b7da8};
    for(const h of ['L','R']){
      const css=getComputedStyle(document.getElementById('hand'+h)).color;
      check(new T.Color(css).getHex()===source[h],'button '+h);
    }
    const t=model.events.find(e=>e.p===74).a;
    const gl=stage.r.getContext();
    const frame=practice=>{
      stage.draw(t,{L:true,R:true},false,practice);
      const buf=new Uint8Array(gl.drawingBufferWidth*gl.drawingBufferHeight*4);
      gl.readPixels(0,0,gl.drawingBufferWidth,gl.drawingBufferHeight,gl.RGBA,gl.UNSIGNED_BYTE,buf);
      return buf;
    };
    const diff=(a,b)=>a.reduce((n,x,i)=>n+(x!==b[i]),0);
    const count=stage.scene.children.length;
    const normal={target:{attack:new Map(),hold:new Map()},pressed:new Set()};
    const plain=frame(normal);
    const y=keys.map(([p,k])=>k.key.position.y);
    const verify=fn=>keys.forEach(([p,k],i)=>{
      const mat=k.key.material;
      check(mat.isMeshStandardMaterial && mat.depthTest && mat.depthWrite && !mat.transparent,'depth/material '+p);
      check(mat.color.getHex()===(source[fn(p)]??k.c),'key colour '+p);
      check(y[i]===k.key.position.y && !k.marker && !k.key.children.length,'overlay/travel '+p);
      check(stage.scene.children.length===count,'extra meshes');
    });
    verify(()=>null);
    for(const h of ['L','R']){
      const goal={attack:new Map(keys.map(([p])=>[p,{p,h}])),hold:new Map()};
      const input={target:goal,pressed:new Set()};
      check(diff(plain,frame(input))>0,'invisible targets');
      verify(()=>h);
      input.pressed=new Set(keys.map(([p])=>p));
      frame(input);verify(()=>'midi');
      input.pressed.clear();
      frame(input);verify(()=>h);
    }
    const sample={target:{attack:new Map([[74,{h:'R',p:74}]]),hold:new Map([[62,{h:'L',p:62}]])},pressed:new Set([68,71])};
    const state=p=>p===62?'L':p===74?'R':sample.pressed.has(p)?'midi':null;
    const coloured=frame(sample);
    verify(state);
    check(diff(plain,coloured)>0,'not visible');
    // With just the real key meshes hidden, even a single pixel of added
    // colour on the rail or the neighbouring keys must fail this comparison.
    const group=[62,68,71,74].map(p=>stage.keys[p].key);
    for(const key of group)key.visible=false;
    const extra=diff(frame(normal),frame(sample));
    for(const key of group)key.visible=true;
    check(extra===0,'pixels outside key meshes '+extra);
    frame(null);
    check(stage.keys[74].state==='R'&&stage.keys[62].state==='L','demonstration D5/D4');
    frame({pressed:new Set([74,62])});
    check(stage.keys[74].state==='midi'&&stage.keys[62].state==='midi','override');
    frame({pressed:new Set()});
    check(stage.keys[74].state==='R'&&stage.keys[62].state==='L','release');
    frame(sample);
    return {view,keys:keys.length,extra};
}"""
with tempfile.TemporaryDirectory() as root,sync_playwright() as pw:
    p,url=launch('server.py',root)
    try:
        b=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),args=['--no-sandbox','--enable-unsafe-swiftshader','--use-gl=angle','--use-angle=swiftshader'])
        page=b.new_page(viewport={'width':1280,'height':760})
        page.add_init_script("Object.defineProperty(navigator,'requestMIDIAccess',{value:undefined})")
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(url)
        start=time.monotonic()
        while not page.evaluate("typeof ready!=='undefined' && ready && $('loading').hidden"):
            assert time.monotonic()-start<60,errors
            page.wait_for_timeout(100)
        for view in [0,1]:
            result=page.evaluate(TEST,view)
            print(result,'PASS')
            if os.getenv('HP_CAPTURE_DIR'):
                page.locator('#piano').screenshot(path=os.path.join(os.environ['HP_CAPTURE_DIR'],f'keys13-{view}.png'))
        assert not errors,errors
        b.close()
    finally:close(p)
