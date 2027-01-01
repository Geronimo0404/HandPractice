"""Single active import; a bounded pool shares the same block priority queue."""
import json, secrets, subprocess, sys, os, time
from pathlib import Path
from threading import Lock, Thread
import lastpractice as last

def encode(obj):
    return json.dumps(obj,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()

class Task:
    def __init__(self,req):
        self.key=secrets.token_hex(16)
        self.status=dict(phase='解析乐谱')
        self.lock=Lock()
        self.cancelled=self.done=self.committed=False
        self.priority=float(req.get('position',0))
        self.loop=req.get('loop')
        self.revision=0
        self.parts=[]
        self.procs=[]
        self.header=self.error=None
        self.source=dict(name=req.get("name","练习.musicxml"),file=req['file'],
                         interval=req.get('interval','all'),changes=req.get('changes',{}))
        self.inspect=bool(req.get('inspect'))
        self.mscz=bool(req.get('mscz'))
        self.restored=False
        self.seed=None
        # Private worker options are generated locally, never forwarded from HTTP.
        self.request=encode(dict(self.source,inspect=self.inspect,mscz=self.mscz,_seed=True))+b'\n'
        self.active=1
        Thread(target=self.run,args=(True,),daemon=True).start()

    def stop(self):
        with self.lock:
            self.cancelled=True
            procs=list(self.procs)
        for p in procs:
            if p.poll() is None:
                try:p.terminate()
                except OSError:pass
        for p in procs:p.wait()

    def rank(self,i):
        times=self.header['times']
        lo,hi=self.header['blocks'][i]
        a,b=times[lo],times[hi]
        if a<=self.priority<b:return (0,0)
        if self.loop:
            start,end=self.loop
            if a<end and b>start:
                return (1 if a>=self.priority else 2,a)
        return (3 if a>=self.priority else 4,a)

    def setup(self,header):
        self.signature=last.signature(self.source,encode(header))
        if self.seed is not None:
            self.request=encode(dict(_motion=self.seed,blocks=header['blocks'],times=header['times']))+b'\n'
        self.header=header
        spans=header.get('blocks',[])
        remaining=set(range(len(spans)))
        # Republish even distant cached ranges, with the seek target first.
        for i in sorted(remaining,key=self.rank):
            if self.cancelled:return
            hit=last.cached(self.signature,i,spans[i],header['hands'])
            if hit:
                with self.lock:self.parts.append(hit)
                remaining.remove(i)
        with self.lock:
            self.remaining=remaining
            # Each process has a private rig and the original overlap context.
            # Leave cores available for audio, notation and the GPU driver.
            extra=min(2,(os.cpu_count() or 1)//4,len(remaining)//4)
            for _ in range(extra):
                if self.cancelled:break
                self.active+=1
                Thread(target=self.run,args=(False,),daemon=True).start()

    def publish(self,msg):
        with self.lock:
            if self.cancelled:return
            self.parts.append(msg)
            save=self.committed
            complete=len(self.parts)==len(self.header['blocks'])
        if save:
            last.save_tile(self,msg)
            if complete:last.trim_cache()

    def remember(self,state,title='',alias=''):
        with self.lock:
            if self.cancelled or not self.header or 'blocks' not in self.header:
                raise ValueError('未完成导入')
            result=last.remember(self,state,title,alias)
            self.committed=True
            ready=self.parts.copy()
        for msg in ready:last.save_tile(self,msg)
        if any(not msg.get("cached") for msg in ready):last.trim_cache()
        return result

    def run(self,leader):
        p=None
        index=None
        try:
            if leader and not self.inspect:
                hit=last.read_plan(self.source,self.mscz)
                if hit:
                    header,self.seed=hit
                    self.restored=True
                    self.status=dict(phase='加载乐谱和动画')
                    self.setup(header)
                    if self.cancelled or not self.remaining:return
            with self.lock:
                if self.cancelled:return
                p=subprocess.Popen([sys.executable,'-B','-X','utf8',str(Path(__file__).with_name('worker65.py'))],
                                     stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                     creationflags=getattr(subprocess,'BELOW_NORMAL_PRIORITY_CLASS',0))
                self.procs.append(p)
            with p.stdin,p.stdout:
                p.stdin.write(self.request)
                p.stdin.flush()
                for line in p.stdout:
                    if self.cancelled:break
                    msg=json.loads(line)
                    if 'header' in msg:
                        if leader:
                            self.seed=msg.get('seed')
                            self.setup(msg['header'])
                        elif last.signature(self.source,encode(msg['header']))!=self.signature:
                            raise ValueError('并行任务的指法或时间轴不一致')
                    elif 'nextBlock' in msg:
                        with self.lock:
                            index=min(self.remaining,key=self.rank,default=None)
                            if index is not None:self.remaining.remove(index)
                        started=time.monotonic()
                        p.stdin.write((str(-1 if index is None else index)+'\n').encode())
                        p.stdin.flush()
                    elif 'block' in msg:
                        if msg['block']!=index:raise ValueError('分块序号不一致')
                        msg['elapsed']=time.monotonic()-started
                        self.publish(msg)
                        index=None
                    elif 'error' in msg:raise ValueError(msg['error'])
                    elif leader:self.status=msg
            if p.wait()!=0 and not self.cancelled:raise ValueError('动作进程异常退出')
        except Exception as e:
            if p and p.poll() is None:p.kill();p.wait()
            if not self.cancelled:
                if index is not None:
                    a,b=self.header['blocks'][index]
                    self.publish(dict(block=index,data=dict(begin=a,last=b,paths={},handErrors={
                        h:str(e) for h in self.header['hands']})))
                if leader:self.error=str(e)
        finally:
            with self.lock:
                self.active-=1
                self.done=self.active==0
                if self.done:self.request=None

    def aim(self,req):
        rev=req.get('revision',0)
        if rev>=self.revision and 'position' in req:
            self.revision=rev
            self.priority=max(0,float(req['position']))
            self.loop=req.get('loop')

    def poll(self,req):
        with self.lock:
            if self.error and not (self.header and self.header.get('blocks')):
                return dict(error=self.error)
            self.aim(req)
            seen=int(req.get('seen',0))
            out=dict(self.status,ready=len(self.parts),done=self.done,workers=self.active)
            if self.restored:out['restored']=True
            if self.header is not None and not req.get('header'):
                out['header']=self.header
            if seen>=0 and seen<len(self.parts):
                out.update(self.parts[seen])
                if out.get('cached') and req.get('batch'):
                    batch=[]
                    for part in self.parts[seen+1:seen+4]:
                        if not part.get('cached'):break
                        batch.append(part)
                    if batch:out['batch']=batch
            elif self.done and self.header and self.header.get("blocks") and seen<len(self.header["blocks"]):
                out["motionError"]=self.error or "动作进程提前结束"
            return out

class Jobs:
    def __init__(self):
        self.current=None
        self.lock=Lock()
    def dispatch(self,path,req):
        with self.lock:
            job=self.current
            if path=='/compile':
                if job:job.stop()
                self.current=Task(req)
                return dict(job=self.current.key)
            if not job or job.key!=req.get('job'):return dict(error='计算任务已结束或被替换')
            if path=='/priority':
                with job.lock:job.aim(req)
                return {}
            if path=='/remember':return job.remember(req['practice'],req.get('title'),req.get('alias'))
            if path=='/cancel':
                job.stop()
                self.current=None
                return dict(cancelled=True)
            return job.poll(req)
