"""Catalog: legacy metadata, built-in row, stable pins, active deletion, empty restart."""
import tempfile, sys, base64
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
import lastpractice as lp
def state(t):return dict(time=t,rate=1,view=0,enabled=dict(L=True,R=True))
def job(i):
    src=dict(name='test.musicxml',file=base64.b64encode(bytes([i])).decode(),interval='all',changes={})
    h=dict(title='同名',times=[0,1],blocks=[[0,1]],hands=['L'])
    return SimpleNamespace(key=str(i),source=src,header=h,signature=lp.signature(src,lp.pack(h)),
        seed=None,mscz=False,restored=False)
def ids():return [i['piece'] for i in lp.catalog({})['items']]
with tempfile.TemporaryDirectory() as folder:
    lp.ROOT=Path(folder)
    assert ids()==['AMinor'] and lp.resume()=={}
    assert lp.catalog({})['items'][0]['pinned'] is True
    a,b=job(1),job(2)
    x=lp.remember(a,state(.1))['piece'];y=lp.remember(b,state(.2))['piece']
    assert ids()==['AMinor',y,x]
    lp.catalog(dict(action='pin',piece=x,pinned=True))
    assert ids()==[x,'AMinor',y]
    lp.catalog(dict(action='pin',piece='AMinor',pinned=False))
    assert ids()==[x,y,'AMinor']
    lp.catalog(dict(action='rename',piece='AMinor',title='示范测试'))
    assert lp.catalog({})['items'][-1]['title']=='示范测试'
    demo=SimpleNamespace(source=dict(example='AMinor'),key='demo',signature='builtin')
    assert lp.remember(demo,state(.3),'A 小调练习')['alias']=='示范测试'
    assert lp.resume()['piece']=='AMinor' and lp.resume()['practice']==state(.3)
    lp.catalog(dict(action='remove',piece='AMinor'))
    assert ids()==[x,y] and lp.resume()['piece']==y
    assert not lp.checkpoint(dict(id='demo',seq=1,practice=state(.9)))['saved']
    lp.remember(b,state(.4))
    lp.catalog(dict(action='remove',piece=y))
    assert ids()==[x] and lp.resume()['practice']==state(.1)
    lp.catalog(dict(action='remove',piece=x))
    assert ids()==[] and lp.resume()==dict(empty=True)
    # Read persisted metadata again (simulated process restart).
    lp.active=lp.active_piece=None
    assert ids()==[] and lp.resume()==dict(empty=True)
    lp.remember(a,state(.5))
    assert ids()==[x] and lp.resume()['practice']==state(.5)
    print('pin/unpin, demo rename, demo removal, active removal, persisted empty catalog and reimport PASS')
