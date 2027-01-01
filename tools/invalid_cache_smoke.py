"""Legacy failed tiles must regenerate; all unaffected cache remains usable."""
import sys,tempfile,zlib,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
import lastpractice as lp
with tempfile.TemporaryDirectory() as d:
 lp.ROOT=Path(d)
 sig='a'*64
 rows=[[0]*91 for _ in range(4)]
 def save(i,extra):
  block=dict(begin=0,last=3,paths={'L':rows},**extra)
  raw=zlib.compress(lp.pack([sig,i,block]),1)
  lp.write(lp.tile(sig,i),hashlib.sha256(raw).digest()+raw)
 save(0,{'failed':[]})
 save(1,{'failed':[12]})
 save(2,{'failed':[12],'invalidIntervals':{'L':[[1,3]]}})
 assert lp.cached(sig,0,[0,3],['L'])['cached']
 assert lp.cached(sig,1,[0,3],['L']) is None
 assert lp.cached(sig,2,[0,3],['L'])['data']['invalidIntervals']=={'L':[[1,3]]}
 print('Selective legacy failed tile refresh; good and localized tiles reusable PASS')
