"""Cold, warm, partial and stale recovery against the real worker and tile store."""
import base64, sys, tempfile, time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
import jobs, lastpractice as last

def wait(task):
    deadline=time.monotonic()+160
    while not task.done:
        assert time.monotonic()<deadline
        time.sleep(.02)
    assert not task.error,task.error
    assert len(task.parts)==len(task.header['blocks'])
    return {part['block']:part['data'] for part in task.parts}

def test(path):
    req=dict(file=base64.b64encode(path.read_bytes()).decode(),name=path.name,mscz=path.suffix=='.mscz')
    if req['mscz']:req['interval']=[1,5]
    cold=jobs.Task(req)
    ref=wait(cold)
    assert len(ref)>1 and not any(b.get('handErrors') for b in ref.values())
    k=len(ref)//2
    position=cold.header['times'][cold.header['blocks'][k][0]]+.01
    practice=dict(time=position,rate=.75,view=1,enabled=dict(R=True,L=False),loop=None)
    cold.remember(practice)
    assert last.resume()['practice']==practice
    assert not last.read_plan(dict(cold.source,changes={'1':4}),cold.mscz)
    assert not last.read_plan(dict(cold.source,interval=[1,1]),cold.mscz)
    assert not last.read_plan(dict(cold.source,file=req['file']+'x'),cold.mscz)
    assert not last.read_plan(cold.source,not cold.mscz)
    saved=last.ENGINE
    last.ENGINE='previous'
    assert not last.read_plan(cold.source,cold.mscz)
    last.ENGINE=saved
    req['position']=position
    start=time.monotonic()
    warm=jobs.Task(req)
    recovered=wait(warm)
    assert warm.restored and not warm.procs and warm.header==cold.header
    assert warm.parts[0]['block']==k and recovered==ref
    print(path.name,len(ref),'restored with zero workers in',round(time.monotonic()-start,3),'s, first block',k)
    warm.remember(practice)
    old={i:last.tile(warm.signature,i).stat().st_mtime_ns for i in ref}
    last.tile(warm.signature,k).write_bytes(b'truncated')
    partial=jobs.Task(req)
    data=wait(partial)
    assert partial.restored and [p['block'] for p in partial.parts if not p.get('cached')]==[k]
    assert data==ref, [(i,[f for f in ref[i] if ref[i][f]!=data[i].get(f)]) for i in ref if data[i]!=ref[i]]
    partial.remember(practice)
    assert all(last.tile(warm.signature,i).stat().st_mtime_ns==old[i] for i in ref if i!=k)
    print('Only damaged block rendered. Exact frame and report equality.')
    (last.directory(last.piece_id(cold.source))/'last.plan').write_bytes(b'corrupt')
    fallback=jobs.Task(req)
    assert wait(fallback)==ref and not fallback.restored and all(p.get('cached') for p in fallback.parts)
    assert last.resume()['practice']==practice
    print('Damaged plan recovered without rendering valid blocks.')

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as temp:
        last.ROOT=Path(temp)
        for file in sys.argv[1:] or [ROOT/'tools/fixtures/scores/Study.musicxml']:
            test(Path(file))
