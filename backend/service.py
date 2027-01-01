"""HTTP-free application boundary. All motion, jobs and persistence stay here."""
import os
os.environ["OPENBLAS_NUM_THREADS"] = "1"
import secrets
from types import SimpleNamespace
from jobs import Jobs
import lastpractice

class PracticeService:
    def __init__(self):
        self.jobs = Jobs()

    def dispatch(self, path, req):
        if path == "/resume":
            return lastpractice.resume(req.get("piece"))
        if path == "/pieces":return lastpractice.catalog(req)
        if path == "/remember" and "example" in req:
            name = req["example"]
            if name not in ("AMinor",):
                raise ValueError("示范曲无效")
            preset = SimpleNamespace(source=dict(example=name),key=secrets.token_hex(16),signature="builtin")
            return lastpractice.remember(preset,req["practice"],"A 小调练习",req.get("alias",""))
        if path == "/checkpoint":
            return lastpractice.checkpoint(req)
        if path.endswith("-project"):
            import projects
            return projects.dispatch(path,req)
        return self.jobs.dispatch(path,req)

    def close(self):
        if self.jobs.current:
            self.jobs.current.stop()
