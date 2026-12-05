"""deploy/fs_sync.py against a small in-process stand-in for the TiDB Cloud Filesystem API
(GET ?list, GET, PUT, DELETE). No network.

  python3 tests/test_fs_sync.py
"""
import json
import os
import pathlib
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parent.parent
SYNC = ROOT / "deploy" / "fs_sync.py"
results = []


def check(name, cond, info=""):
    results.append((name, bool(cond)))
    print(("  ✓ " if cond else "  ✗ ") + name + (f"  [{info}]" if info and not cond else ""))


class Store(BaseHTTPRequestHandler):
    files = {}          # "/a/b" -> bytes
    fail = False
    token = "t0k"

    def log_message(self, *a):
        pass

    def _path(self):
        u = urllib.parse.urlsplit(self.path)
        assert u.path.startswith("/v1/fs/")
        return urllib.parse.unquote(u.path[len("/v1/fs"):]), u.query

    def _reply(self, code, body=b'{"status":"ok"}'):
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _guard(self):
        if self.headers.get("Authorization") != "Bearer " + Store.token:
            self._reply(401, b"{}")
            return False
        if Store.fail:
            self._reply(503, b"{}")
            return False
        return True

    def do_GET(self):
        if not self._guard():
            return
        p, q = self._path()
        if q == "list":
            seen = {}
            for f in Store.files:
                if f.startswith(p) and f != p:
                    head = f[len(p):].split("/", 1)
                    seen[head[0]] = len(head) > 1
            self._reply(200, json.dumps({"entries": [{"name": n, "isDir": d} for n, d in seen.items()]}).encode())
        elif p in Store.files:
            self._reply(200, Store.files[p])
        else:
            self._reply(404, b'{"error":"not found"}')

    def do_PUT(self):
        if not self._guard():
            return
        p, _ = self._path()
        Store.files[p] = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self._reply(200)

    def do_DELETE(self):
        if not self._guard():
            return
        p, _ = self._path()
        Store.files.pop(p, None)
        self._reply(200)


def run(local, script, env, stop_after=None):
    """Run fs_sync around `python -c script`; SIGTERM it after stop_after seconds if given."""
    p = subprocess.Popen([sys.executable, str(SYNC), str(local), "--", sys.executable, "-c", script],
                         env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if stop_after is not None:
        time.sleep(stop_after)
        p.send_signal(signal.SIGTERM)
    out, _ = p.communicate(timeout=60)
    return p.returncode, out


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Store)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    env = dict(os.environ, TI_FS_TOKEN=Store.token, TI_FS_URL=f"http://127.0.0.1:{srv.server_port}",
               JARVIS_FS_ROOT="/tdo/jarvis/", JARVIS_FS_EVERY="0.2")
    env.pop("TI_REGION_CODE", None)
    R = "/tdo/jarvis/"

    print("first start: nothing kept yet; Jarvis writes state")
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        (d / "badge_scripts/lib").mkdir(parents=True)
        (d / "badge_scripts/lib/core.lua").write_text("-- from the image")
        write = ("import pathlib,time;d=pathlib.Path(%r);"
                 "(d/'standing.json').write_text('{\"items\":[1]}');"
                 "(d/'badge_scripts/badge.lua').write_text('print(1)');"
                 "(d/'face_styles').mkdir(exist_ok=True);(d/'face_styles/matrix.lua').write_text('m');"
                 "(d/'logs').mkdir(exist_ok=True);(d/'logs/x.log').write_text('log');"
                 "(d/'config.toml').write_text('k=1');(d/'grants.json.tmp').write_text('t');"
                 "time.sleep(0.6);(d/'face_styles/matrix.lua').unlink();time.sleep(30)") % str(d)
        code, out = run(d, write, env, stop_after=2.0)
        check("Jarvis gets SIGTERM and fs_sync exits like it (143)", code == 128 + signal.SIGTERM, f"{code} {out}")
        f = Store.files
        check("state files uploaded", f.get(R + "standing.json") == b'{"items":[1]}' and f.get(R + "badge_scripts/badge.lua") == b"print(1)", str(list(f)))
        check("logs, config.toml, temp files and image libraries not uploaded",
              not any(k.startswith(R + "logs/") or k.endswith(("config.toml", ".tmp")) or "/lib/" in k for k in f), str(list(f)))
        check("a file Jarvis deleted is deleted remotely", R + "face_styles/matrix.lua" not in f, str(list(f)))

    print("restart on a fresh disk: everything kept comes back before Jarvis starts")
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        probe = ("import pathlib,sys;d=pathlib.Path(%r);"
                 "sys.exit(0 if (d/'standing.json').read_text()=='{\"items\":[1]}' and (d/'badge_scripts/badge.lua').exists() else 3)") % str(d)
        code, out = run(d, probe, env)
        check("restored before Jarvis starts", code == 0, out)

    print("the filesystem is down at start: nothing kept is overwritten")
    before = dict(Store.files)
    Store.fail = True
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        clobber = ("import pathlib,time;d=pathlib.Path(%r);(d/'standing.json').write_text('{}');"
                   "(d/'started').write_text('');time.sleep(1.5)") % str(d)

        def recover():                       # the filesystem comes back while Jarvis runs
            while not (d / "started").exists():
                time.sleep(0.05)
            Store.fail = False
        threading.Thread(target=recover, daemon=True).start()
        t0 = time.time()
        code, out = run(d, clobber, env)
        check("Jarvis still runs", code == 0, out)
        check("an empty start is not uploaded", Store.files == before, str(Store.files))
        check("the failure is logged", "WITHOUT keeping files" in out, out)
        print(f"    ({time.time() - t0:.0f} s)")
    Store.fail = False

    print("without TI_FS_TOKEN the command runs as upstream")
    env2 = dict(env)
    env2.pop("TI_FS_TOKEN")
    with tempfile.TemporaryDirectory() as d:
        code, out = run(d, "print('plain')", env2)
        check("plain run", code == 0 and "plain" in out, out)

    srv.shutdown()
    bad = [n for n, ok in results if not ok]
    print(f"\n{len(results) - len(bad)}/{len(results)} passed")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
