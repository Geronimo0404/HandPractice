"""Run the actual browser UI against the real backend and the independent fixture."""
import os,sys,subprocess, tempfile, pathlib, json,re,time, urllib.request,urllib.error,signal
ROOT=pathlib.Path(__file__).resolve().parents[1]
FIX=json.loads((ROOT/'tools/fixtures/accidentals.json').read_text(encoding='utf8'))

def launch(entry, state):
    p=subprocess.Popen([sys.executable,'-B','-X','utf8',str(ROOT/entry),'0'],cwd=ROOT,stdout=subprocess.PIPE,
      stderr=subprocess.PIPE,env={**os.environ,'LOCALAPPDATA':str(state)})
    line=p.stdout.readline().decode()
    match=re.search(r'http://127\.0\.0\.1:\d+/',line)
    if not match:raise RuntimeError(line+p.stderr.read().decode())
    return p,match[0]

def close(p):
    p.send_signal(signal.SIGINT)
    try:p.wait(timeout=5)
    except subprocess.TimeoutExpired:p.kill();p.wait()

def test_http(url, real=False):
    html=urllib.request.urlopen(url).read().decode()
    token=re.search(r'name="local" content="([^"]+)"',html)[1]
    assert "__TOKEN__" not in html
    origin=url.rstrip('/')
    def post(path,body,authenticated=True):
        head={'Content-Type':'application/json','Origin':origin}
        if authenticated:head['X-Local']=token
        with urllib.request.urlopen(urllib.request.Request(origin+path,json.dumps(body).encode(),head)) as r:
            return json.load(r)
    try:post('/resume',{},False);raise AssertionError('missing token was accepted')
    except urllib.error.HTTPError as e:assert e.code==403
    assert post('/resume',{})=={}
    req=FIX['request']; key=post('/compile',req)['job']
    seen=0;header=None;blocks=[];end=time.monotonic()+60
    while time.monotonic()<end:
        res=post('/poll',dict(job=key,seen=seen,header=bool(header),position=0,revision=0))
        if res.get('error') or res.get('motionError'):raise RuntimeError(res)
        if 'header' in res:header=res['header']
        if 'block' in res:
            blocks.append({k:res[k] for k in ['block','data']});seen+=1
        if res['done'] and seen==len(header['blocks']):break
        time.sleep(.1)
    assert header==FIX['header'], 'header changed'
    assert blocks==FIX['blocks'], 'motion blocks changed'
    practice=dict(time=.1,rate=1,view=0,enabled={'L':True,'R':True},loop=None,selection=None)
    ident=post('/remember',dict(job=key,practice=practice))['id']
    practice['time']=.2
    assert post('/checkpoint',dict(id=ident,seq=1,practice=practice))['saved']
    restored=post('/resume',{})
    assert restored['practice']['time']==.2 and restored['source']['file']==req['file']
    if real:
        snap=[[n[k] for k in ['id','bar','tick','p','h','f']] for n in header['events']]
        saved=post('/save-project',dict(name=req['name'],file=req['file'],noteCount=len(header['source']),changes={},snapshot=snap,practice=practice))
        opened=post('/open-project',dict(file=saved['file']))
        assert opened['source']==req['file'] and opened['snapshot']==snap and not opened.get('recover')
        print('Project: original score and fingering snapshot roundtrip PASS',flush=True)
    post('/cancel',{'job':key})
    print('HTTP: auth, compile, poll, complete motion, remember, checkpoint, resume, cancel PASS',flush=True)

def test_browser(browser,url):
    page=browser.new_page(viewport={'width':1440,'height':900},accept_downloads=True)
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    def wait(expr,timeout=30000):
        # Evaluate the condition directly. Page CSP forbids string eval in
        # the page-world helper used by some Playwright versions.
        end=time.monotonic()+timeout/1000
        while not page.evaluate(expr):
            if time.monotonic()>=end:raise TimeoutError(expr)
            page.wait_for_timeout(100)
    page.goto(url,wait_until='domcontentloaded')
    wait("typeof ready!=='undefined' && ready && document.querySelector('#loading').hidden",timeout=60000)
    assert page.locator('#title').inner_text()
    page.locator('#library').click()
    wait("document.querySelector('#drawer').open")
    with page.expect_file_chooser() as chooser:
        page.locator('#open').click()
    chooser.value.set_files(str(ROOT/'tools/fixtures/scores/Accidentals.musicxml'))
    wait("document.querySelector('#loading').hidden && ready && filedata && filedata.name==='Accidentals.musicxml'",timeout=90000)
    assert page.evaluate("model.events.length")==len(FIX['header']['events'])
    page.evaluate('transport.jump(model.duration/2)')
    assert page.evaluate('transport.t')>0
    page.locator('#angle').click()
    assert page.evaluate('stage.view')==1
    assert not errors,errors
    print('UI: default score, drawer, import, seek, view PASS',flush=True)
    page.close()

if __name__=='__main__':
    http_only='--http-only' in sys.argv
    if not http_only: from playwright.sync_api import sync_playwright
    for entry in ('server.py','tools/frontend_preview.py'):
        with tempfile.TemporaryDirectory(prefix='hp-test-') as state:
            p,url=launch(entry,state)
            try:
                print(entry,flush=True)
                test_http(url,real=entry=='server.py')
            finally:close(p)
        if not http_only:
            with tempfile.TemporaryDirectory(prefix='hp-test-browser-') as state, sync_playwright() as pw:
                p,url=launch(entry,state)
                try:
                    browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),headless=True,
                      args=['--no-sandbox','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
                    test_browser(browser,url)
                    browser.close()
                finally:close(p)
