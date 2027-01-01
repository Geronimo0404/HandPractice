import os,sys,pathlib,tempfile
app=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(app/'tools'))
from smoke import launch,close
from playwright.sync_api import sync_playwright
with tempfile.TemporaryDirectory() as state,sync_playwright() as pw:
 p,url=launch("server.py",state)
 try:
  b=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),args=['--no-sandbox','--enable-unsafe-swiftshader','--use-gl=angle','--use-angle=swiftshader','--disable-dev-shm-usage'])
  t=b.new_page(viewport={"width":1380,"height":820})
  errors=[]
  t.on('pageerror',lambda e:errors.append(str(e)))
  t.goto(url,wait_until='domcontentloaded')
  ev=t.evaluate
  def wait(s):
   import time
   start=time.monotonic()
   while not ev(s):
    assert time.monotonic()-start<90,(errors,s)
    t.wait_for_timeout(100)
  t.add_init_script("""window.log=[];window.onpageshow=e=>log.push(['history',e.persisted]);const f=window.fetch;window.fetch=async(...args)=>{const res=await f(...args);if(args[0]==='/poll'){let m=await res.clone().json();log.push([m.restored||false,m.block, m.cached||false, m.batch?.length||0]);}return res}""")
  t.reload()
  wait("typeof ready!=='undefined' && ready && $('loading').hidden")
  file=app/'tools/fixtures/scores/Study.musicxml'
  t.locator('#file').set_input_files(str(file))
  done="typeof ready!=='undefined'&&ready&&filedata?.name==='Study.musicxml'&&$('loading').hidden&&!currentJob&&transport.audio.loaded"
  wait(done)
  print('cold',ev('[model.duration,model.blocks.length,log.slice(-1),model.motion.ranges(transport.enabled)]'))
  ev("transport.setHands({L:false,R:true});setRate(.75);setView(1);transport.interval=[4,9];transport.loop=true;transport.jump(6.2);practiceMemory.save(true)")
  t.wait_for_timeout(250)
  stateDir=pathlib.Path(state)/'HandPractice/LastPractice'
  mtimes=lambda:{z.name:z.stat().st_mtime_ns for z in stateDir.glob('blocks/*.tile')}
  pre=mtimes()
  assert len(pre)==ev('model.blocks.length')
  def check(name):
   wait(done)
   print(name,ev('[practiceMemory.state(),log,model.motion.ranges(transport.enabled),transport.playing]'))
   assert ev('!transport.playing&&transport.t===6.2&&transport.rate===.75&&!transport.enabled.L&&transport.enabled.R&&stage.view===1&&transport.loop&&log.some(x=>x[0]===true&&x[2])')
   assert mtimes()==pre
  t.reload()
  check('refresh')
  t.goto(url+'banks.json')
  t.go_back()
  check('back')
  t.go_back()
  t.go_forward()
  check('forward')
  t.goto('about:blank')
  close(p)
  p,url=launch('server.py',state)
  t.goto(url)
  check('restart')
  ev('stage.r.shadowMap.enabled=false')
  t.locator('#play').click()
  wait('transport.t>6.6&&transport.audio.lastClock')
  print('playback',ev('[transport.t, transport.audio.lastClock,transport.audio.failure]'))
  ev('transport.pause()')
  # Lose just the tile containing the playhead. Delay delivery of its
  # replacement to make missing-frame behaviour reproducible on fast PCs.
  ev('transport.jump(5);practiceMemory.save(true)')
  t.wait_for_timeout(200)
  k=ev('model.blocks.findIndex(([a,b])=>model.times[a]<=5 && model.times[b]>5)')
  next(stateDir.glob('blocks/*-'+str(k)+'.tile')).unlink()
  t.add_init_script("""const actual=window.fetch;window.fetch=async(...a)=>{
    const r=await actual(...a);
    if(a[0]==='/poll' && (await r.clone().json()).data && !(await r.clone().json()).cached)
        await new Promise(ok=>window.deliver=ok);
    return r}""")
  t.reload()
  wait(done.replace('&&!currentJob',''))
  assert ev("!transport.playing && model.motion.state('R',5)===PENDING && !stage.hands.find(h=>h.side==='R').obj.visible")
  ev('stage.r.shadowMap.enabled=false')
  t.locator('#play').click()
  wait('transport.t>5.15 && transport.audio.lastClock')
  assert ev("transport.playing && !stage.hands.find(h=>h.side==='R').obj.visible && !transport.audio.failure")
  print('Missing current block, sound continues at',ev('transport.t'))
  ev('transport.jump(8.1)')
  wait("stage.hands.find(h=>h.side==='R').obj.visible")
  ev('transport.pause();transport.jump(5)')
  wait('!!window.deliver')
  ev('deliver()')
  wait(done)
  assert ev("stage.hands.find(h=>h.side==='R').obj.visible&&transport.t===5")
  assert all(mtimes()[name]==stamp for name,stamp in pre.items() if not name.endswith('-'+str(k)+'.tile'))
  print('Seek, partial restore, visibility PASS')
  assert not errors,errors
 finally:close(p)
