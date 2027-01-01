"""Independent score records, real worker, browser and restarted service."""
import os,tempfile,sys,pathlib,time,zipfile,json
from playwright.sync_api import sync_playwright
from smoke import launch,close,ROOT
with tempfile.TemporaryDirectory() as d,sync_playwright() as pw:
    root=pathlib.Path(d)
    original=(ROOT/'tools/fixtures/scores/Accidentals.musicxml').read_text(encoding='utf8')
    files=[root/'homr.1.musicxml',root/'homr.2.musicxml']
    for f,header in zip(files,['<work><work-title>  同名  </work-title></work><movement-title>次标题</movement-title>','<work><work-title>   </work-title></work><movement-title>同名</movement-title>']):
        f.write_text(original.replace('<work><work-title>黑白键转换</work-title></work>',header),encoding='utf8')
    data=[f.read_bytes() for f in files]
    p,url=launch('server.py',d)
    try:
        b=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),args=['--no-sandbox','--enable-unsafe-swiftshader','--use-gl=angle','--use-angle=swiftshader'])
        t=b.new_page(viewport={'width':1366,'height':768},accept_downloads=True)
        errors=[]
        t.on('pageerror',lambda e:errors.append(str(e)))
        t.on('dialog',lambda dialog:dialog.accept())
        t.add_init_script("""window.results=[];const raw=window.fetch;window.fetch=async(...args)=>{
          let r=await raw(...args);if(args[0]==='/poll'){let m=await r.clone().json();if(m.data)results.push([m.restored,m.cached])}return r}""")
        ev=t.evaluate
        def wait(s):
            end=time.monotonic()+100
            while not ev(s):
                assert time.monotonic()<end,(s,errors,ev("document.body.innerText.slice(-250)"))
                t.wait_for_timeout(120)
        ready="typeof ready!=='undefined'&&ready&&$('loading').hidden&&!currentJob&&!modal.open"
        def drawer(count):
            t.locator('#library').click()
            wait(f"drawer.open && $('pieces').children.length==={count}")
            t.wait_for_timeout(200)
        def openrow(i):
            t.locator('[data-piece]').nth(i).click()
            wait(ready+"&&!drawer.open")
        def more(i,label):
            row=t.locator('.pieceRow').nth(i)
            row.hover()
            row.get_by_role('button',name=label,exact=True).click()
        def load(f):
            t.locator('#file').set_input_files(str(f))
            wait(ready+"&&filedata?.name==="+json.dumps(f.name))
            assert ev("model.title==='同名' && $('title').textContent==='同名'")
            return ev('model.piece')
        t.goto(url);wait(ready)
        assert ev("model.example==='AMinor' && model.events.length===200 && model.bars.length===14")
        assert ev("!ScoreLabels.read({...model,xml:model.xml.replace(/<work>.*?<\\/work>/,'')}).title")
        ev("stage.r.shadowMap.enabled=false;transport.jump(4)")
        drawer(1)
        ev("$('developer').click()")
        assert ev("!$('diagnostics').hidden&&!$('testPieces')&&$('skeleton')!==null")
        ev("$('dismiss').click()")
        if os.getenv('HP_MINOR'):t.screenshot(path=os.environ['HP_MINOR'])
        first=load(files[0])
        ev("transport.setHands({L:false,R:true});showHands();setRate(.75);transport.interval=[.1,1.5];transport.loop=true;transport.jump(.7);practiceMemory.save(true)")
        second=load(files[1])
        assert first!=second and len(first)==64
        ev("transport.jump(.3);practiceMemory.save(true)")
        drawer(3)
        assert ev("Array.from(document.querySelectorAll('[data-piece]'),x=>x.title)")==['A 小调练习','同名','同名']
        assert ev("document.querySelector('[aria-current=true]').dataset.piece")==second
        print('Title priority, same-name isolation, hidden fixtures PASS')
        ev("results=[]")
        openrow(2)
        wait('model.piece==='+json.dumps(first))
        assert ev("transport.t===.7 && transport.rate===.75 && !transport.enabled.L && transport.loop && results.length && results.every(x=>x[0]&&x[1])")
        drawer(3)
        more(1,'重命名')
        t.locator('.pieceRow input').fill('重命名测试')
        t.locator('.pieceRow input').press('Enter')
        wait("$('title').textContent==='重命名测试' && document.querySelectorAll('[data-piece]').length===3")
        if os.getenv('HP_LIST'):t.screenshot(path=os.environ['HP_LIST'])
        with t.expect_download() as down:t.locator('#save').click()
        project=root/down.value.suggested_filename
        down.value.save_as(str(project))
        assert project.name=='重命名测试.xmlhp'
        with zipfile.ZipFile(project) as z:
            assert z.read('source/original.musicxml')==data[0]
            assert json.loads(z.read('practice.json'))['alias']=='重命名测试'
        wait(ready)
        drawer(3);openrow(0);wait("model.example==='AMinor'")
        assert ev("transport.t===4 && !transport.loop")
        drawer(3);openrow(1);wait("model.title==='重命名测试'")
        t.goto('about:blank');close(p)
        p,url=launch('server.py',d);t.goto(url);wait(ready)
        assert ev("model.title==='重命名测试' && !transport.playing && transport.t===.7 && !transport.enabled.L && results.length && results.every(x=>x[0]&&x[1])")
        print('Independent state, project, rename, cached switch and restart PASS')
        drawer(3);more(0,'重命名')
        t.locator('.pieceRow input').fill('示范测试')
        t.locator('.pieceRow input').press('Enter')
        wait("document.querySelector('[data-piece=AMinor]').title==='示范测试'")
        more(1,'置顶')
        wait("document.querySelectorAll('.piece-pin[aria-pressed=true]').length===2")
        # Current imported score sorts first among pins. Unpin it, then remove.
        more(0,'取消置顶')
        wait("document.querySelector('[data-piece=AMinor]')===document.querySelector('[data-piece]')")
        more(1,'移除')
        wait(ready+"&&model.example==='AMinor'")
        wait("HandPracticeAPI.pieces().then(r=>r.items.length===2)")
        assert all(f.read_bytes()==a for f,a in zip(files,data)) and project.is_file()
        drawer(2);openrow(1);wait("model.piece==="+json.dumps(second))
        assert ev('transport.t===.3 && transport.rate===1 && transport.enabled.L && transport.enabled.R')
        t.locator('#file').set_input_files(str(project))
        wait(ready+"&&model.title==='重命名测试'")
        print("Project state",ev("practiceMemory.state()"))
        assert ev("Math.abs(transport.t-.7)<1e-7 && transport.loop && !transport.enabled.L")
        # Remove demo, including after restarting with other records. Then remove remaining items.
        drawer(3);more(0,'移除')
        wait("document.querySelectorAll('[data-piece]').length===2 && !document.querySelector('[data-piece=AMinor]')")
        ev("$('dismiss').click()")
        t.goto('about:blank');close(p)
        p,url=launch('server.py',d);t.goto(url);wait(ready)
        drawer(2)
        assert ev("!document.querySelector('[data-piece=AMinor]')")
        # Remove inactive first, then active last. Empty library survives restart.
        idx=ev("Array.from(document.querySelectorAll('[data-piece]')).findIndex(x=>x.getAttribute('aria-current')==='false')")
        more(idx,'移除')
        wait("document.querySelectorAll('[data-piece]').length===1")
        more(0,'移除')
        wait("document.body.classList.contains('emptyPlaylist') && $('loading').hidden && !ready")
        t.goto('about:blank');close(p)
        p,url=launch('server.py',d);t.goto(url)
        wait("document.body.classList.contains('emptyPlaylist') && $('loading').hidden")
        drawer(0)
        ev("$('dismiss').click()")
        load(files[0])
        assert ev("!document.body.classList.contains('emptyPlaylist')")
        assert not errors,errors
        print('Remove active cache, other score preserved, independent XMLHP reopen PASS')
        b.close()
    finally:close(p)
