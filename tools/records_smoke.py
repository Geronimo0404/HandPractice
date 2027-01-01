"""Old layout migration, stable identity, stale checkpoints and eviction."""
import tempfile, sys, hashlib, base64
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
import lastpractice as lp
def source(n):
    return dict(name='same.musicxml',file=base64.b64encode(bytes([n])).decode(),interval='all',changes={})
def job(n):
    h=dict(title='same',times=[0,1],blocks=[[0,1]],hands=['L'])
    return SimpleNamespace(key=str(n),source=source(n),header=h,signature=lp.signature(source(n),lp.pack(h)),
        seed=dict(notes=[1],fingers=[5],contacts={'L':[]}),mscz=False,restored=False)
def state(t):
    return dict(time=t,rate=.75,view=0,enabled=dict(L=True,R=False))
with tempfile.TemporaryDirectory() as folder:
    lp.ROOT=Path(folder)
    a,b=job(1),job(2)
    x,y=map(lp.piece_id,[a.source,b.source])
    lp.save_record(lp.ROOT,dict(schema=1,id=a.key,source=a.source,practice=state(0)))
    lp.write(lp.ROOT/'position.json',lp.pack(dict(id=a.key,practice=state(.7))))
    lp.save_plan(a)
    (lp.directory(x)/'last.plan').replace(lp.ROOT/'last.plan')
    lp.write(lp.tile(a.signature,0),b'x'*100)
    assert lp.resume()['practice']==state(.7)
    assert lp.read_plan(a.source,False)[0]==a.header
    assert lp.piece_id(dict(a.source,name='new.xml',changes={'2':3}))==x
    assert lp.piece_id(dict(a.source,interval=[1,4]))!=x
    lp.remember(a,state(.7))
    lp.remember(b,state(.2))
    assert not lp.checkpoint(dict(id=a.key,seq=1,practice=state(.8)))['saved']
    assert lp.tile(a.signature,0).exists()
    assert [i['piece'] for i in lp.catalog({})['items']]==['AMinor',y,x]
    lp.catalog(dict(action='rename',piece=x,title='My alias'))
    lp.LIMIT=10
    lp.trim_cache()
    assert not lp.tile(a.signature,0).exists() and lp.read_plan(a.source,False) is None
    assert lp.read_plan(b.source,False) and lp.resume(x)['title']=='My alias'
    assert lp.resume(x)['practice']==state(.7)
    lp.catalog(dict(action='remove',piece=x))
    assert lp.resume()['piece']==y and len(lp.catalog({})['items'])==2
    print('Previous layout, stable identity, stale write, motion budget, preserved settings PASS')
