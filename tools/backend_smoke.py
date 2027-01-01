"""Run the engine without the frontend, and compare the pre-refactor fixture."""
import os,sys,subprocess,json,pathlib
ROOT=pathlib.Path(__file__).resolve().parents[1]
fixture=json.loads((ROOT/'tools/fixtures/accidentals.json').read_text(encoding='utf8'))
p=subprocess.Popen([sys.executable,'-B','-X','utf8',str(ROOT/'backend/worker65.py')],
    stdin=subprocess.PIPE,stdout=subprocess.PIPE,cwd=ROOT,env={**os.environ,'OPENBLAS_NUM_THREADS':'1'})
try:
    p.stdin.write((json.dumps(fixture['request'])+'\n').encode());p.stdin.flush()
    messages=[];i=0
    for line in p.stdout:
        msg=json.loads(line)
        if 'error' in msg:raise RuntimeError(msg)
        if 'header' in msg or 'block' in msg:messages.append(msg)
        if 'nextBlock' in msg:
            p.stdin.write((str(i)+'\n').encode());p.stdin.flush();i+=1
    assert p.wait()==0
    assert messages==[{'header':fixture['header']},*fixture['blocks']], 'Engine output differs from baseline'
    print('Backend-only regression: complete header and all motion blocks match baseline.')
finally:
    if p.poll() is None:p.kill();p.wait()
