"""Independent UI preview. No motion engine, numpy, worker or persistent user data."""
from pathlib import Path
import sys, json, secrets, copy, base64
from threading import RLock
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from shared.local_http import serve

class FixtureService:
    def __init__(self):
        self.fixture=json.loads((ROOT/"tools/fixtures/accidentals.json").read_text(encoding="utf8"))
        self.lock=RLock()
        self.job=None
        self.memory={}
        self.owner=None
        self.serial=-1

    def dispatch(self,path,req):
        with self.lock:
            if path=="/pieces":return {"items":[{"piece":"AMinor","title":"A 小调练习","pinned":True,"demo":True}]}
            if path=="/resume":return {} if req.get("piece") else copy.deepcopy(self.memory)
            if path=="/checkpoint":
                if req.get("id")!=self.owner or req["seq"]<=self.serial:return {"saved":False}
                self.serial=req["seq"];self.memory["practice"]=req["practice"];return {"saved":True}
            if path in ("/save-project","/open-project"):
                raise ValueError("界面预览模式：工程读写请使用正式后端测试")
            if path=="/compile":
                expected=self.fixture["request"]
                if req.get("file")!=expected["file"] or req.get("changes") or req.get("interval","all")!="all":
                    raise ValueError("界面预览仅支持 tools/fixtures/scores/Accidentals.musicxml 的固定测试数据；不会执行实际指法计算")
                self.job=secrets.token_hex(16)
                self.inspect=bool(req.get("inspect"))
                self.source={k:expected[k] for k in ("name","file","interval","changes")}
                return {"job":self.job}
            if path=="/remember":
                if "example" in req:source={"example":req["example"]}
                elif self.job and req.get("job")==self.job:source=self.source
                else:raise ValueError("测试任务不存在")
                self.owner=secrets.token_hex(16)
                self.serial=-1
                self.memory={"source":source,"practice":req["practice"]}
                return {"id":self.owner}
            if self.job is None or req.get("job")!=self.job:return {"error":"计算任务已结束或被替换"}
            if path=="/cancel":self.job=None;return {"cancelled":True}
            if path=="/priority":return {}
            if path=="/poll":
                header=self.fixture["header"];blocks=self.fixture["blocks"]
                if self.inspect:
                    return dict(ready=0,done=True,workers=0,header=dict(bars=len(header["bars"]),measures=len(header["bars"]),notes=len(header["source"]),expanded=header.get("expanded",False)))
                seen=int(req.get("seen",0))
                out=dict(phase="生成演奏动作",ready=len(blocks),done=True,workers=0)
                if not req.get("header"):out["header"]=header
                if 0<=seen<len(blocks):out.update(blocks[seen])
                return out
            raise ValueError("未知测试接口")
    def close(self):pass

if __name__=="__main__":
    serve(FixtureService(),int(sys.argv[1]) if len(sys.argv)>1 else 0,
          open_browser=len(sys.argv)==1,label="HandPractice FRONTEND FIXTURE ONLY")
