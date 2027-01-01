"""HandPractice. Loopback only, local practice data, no upstream requests."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import sys, webbrowser, secrets, json, traceback

def encode(obj):
    return json.dumps(obj,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()

APP = Path(__file__).resolve().parents[1]
root = APP / "frontend"
ROUTES = frozenset(("/compile","/poll","/cancel","/save-project","/open-project","/remember","/priority","/resume","/checkpoint","/pieces"))


# Only serve local SF2 files found at startup. Never resolve HTTP paths
# against arbitrary files or read an entire multi-GB bank into Python RAM.
banks=sorted((root.parent / "soundfonts").glob("*.sf2"),
             key=lambda f:(not f.stem.lower().startswith("salamander"),f.name.lower()))
def describe(i,p):
    name={"YDP":"YDP Grand Piano","Salamander":"Salamander Grand Piano"}.get(p.stem,p.stem)
    return dict(name=name,url=f"piano-{i}.sf2",level=1.65 if p.stem.lower().startswith("salamander") else 1.2)


def asset(name):
    return APP / "shared" / "rig.json" if name == "rig.json" else root / name

class Handler(BaseHTTPRequestHandler):
    def reply(self, b, mime="application/json", code=200):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'",
        )
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.headers.get("Host") != self.server.addr:
            return self.send_error(403)
        name = self.path.split("?")[0][1:] or "index.html"
        if name=="banks.json":
            return self.reply(encode([describe(i,p) for i,p in enumerate(banks)]))
        for i,path in enumerate(banks):
            if name!=f"piano-{i}.sf2":continue
            if not path.is_file():return self.send_error(404)
            with path.open("rb") as f:
                self.send_response(200)
                self.send_header("Content-Type","application/octet-stream")
                self.send_header("Content-Length",str(path.stat().st_size))
                self.send_header("Cache-Control","no-store")
                self.end_headers()
                try:shutil.copyfileobj(f,self.wfile,512*1024)
                except (ConnectionError,BrokenPipeError):pass
            return
        if (
            not name.replace(".", "").replace("-", "").isalnum()
            or not asset(name).is_file()
        ):
            return self.send_error(404)
        b = asset(name).read_bytes()
        if name == "index.html":
            b = b.replace(b"__TOKEN__", self.server.token.encode())
        self.reply(
            b,
            {
                "html": "text/html; charset=utf-8",
                "css": "text/css",
                "js": "text/javascript",
                "json": "application/json",
            }.get(name.split(".")[-1], "application/octet-stream"),
        )

    def do_POST(self):
        if (
            self.path not in ROUTES
            or self.headers.get("Host") != self.server.addr
            or self.headers.get("X-Local") != self.server.token
            or self.headers.get("Origin") != "http://" + self.server.addr
        ):
            return self.send_error(403)
        try:
            n = int(self.headers.get("Content-Length", "-1"))
            if not 0 < n < (41000000 if self.path.endswith("-project") else 34000000):
                raise ValueError("谱面文件过大")
            req = json.loads(self.rfile.read(n))
            out=encode(self.server.service.dispatch(self.path, req))
        except Exception as ex:
            if not isinstance(ex, ValueError):
                traceback.print_exc()
            return self.reply(
                json.dumps({"error": str(ex) or "无法解析该片段"}).encode(), code=422
            )
        self.reply(out)

    def log_message(self, *a):
        pass


def serve(service, port=0, open_browser=False, label="HandPractice 0.7.1.4 Demo (Decoupled)"):
    token = secrets.token_hex(24)
    with ThreadingHTTPServer(
        ("127.0.0.1", port), Handler
    ) as s:
        s.addr = "127.0.0.1:" + str(s.server_port)
        s.token = token
        s.service = service
        url = "http://" + s.addr + "/"
        print(label + "   " + url + "   (Ctrl+C to close)", flush=True)
        if open_browser:
            webbrowser.open(url)
        try:
            s.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            service.close()
