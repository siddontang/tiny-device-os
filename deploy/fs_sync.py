#!/usr/bin/env python3
"""Keep the cloud Jarvis's files on TiDB Cloud Filesystem, so a restart or a new deployment keeps them.

    python3 deploy/fs_sync.py /tmp/jarvis -- python -m jarvis --config /tmp/jarvis/config.toml

1. Restore: copy every file under the remote folder into the local directory.
2. Run the command (Jarvis). Every few seconds, upload the files it created or changed and remove
   the remote copies of files it deleted.
3. On SIGTERM/SIGINT: pass the signal to Jarvis, wait for it, upload once more, exit with its code.

What is kept: standing instructions, permissions, pairings, the badge's program and its history, face
styles: everything in the directory except logs/, config.toml (made at each start), badge_scripts/lib/
(the public libraries, which come from the image so that a deployment updates them) and temporary files.

Environment (without TI_FS_TOKEN the command just runs, as upstream):
    TI_FS_TOKEN      a filesystem token; a scoped one limited to the folder is enough (read, list, write, delete)
    TI_REGION_CODE   e.g. aws-us-east-1 (the filesystem's region), or TI_FS_URL for the full base URL
    JARVIS_FS_ROOT   the remote folder, default /tiny-device-os/jarvis/
    JARVIS_FS_EVERY  seconds between uploads, default 3

Several instances (Vercel briefly runs two during a deployment) share the folder: the last upload of a file
wins. If the first restore fails, nothing is uploaded or deleted while Jarvis runs, so an empty start never
overwrites what is kept.
"""
import hashlib
import json
import logging
import os
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

log = logging.getLogger("fs_sync")
SKIP_DIRS = {"logs", "badge_scripts/lib"}
SKIP_FILES = {"config.toml"}
SKIP_SUFFIXES = (".tmp", ".new", ".swp", "~")
MAX_FILE = 8 << 20          # Jarvis's own files are small; anything bigger is not state
RETRIES = 4                 # per request: 0.5 + 1 + 2 + 4 s of waiting at most


class Remote:
    def __init__(self, base, root, token):
        self.base = base.rstrip("/") + "/v1/fs"
        self.root = "/" + root.strip("/") + "/"
        self.token = token

    def _url(self, rel, query=""):
        return self.base + urllib.parse.quote(self.root + rel) + (("?" + query) if query else "")

    def _call(self, method, rel, query="", data=None):
        req = urllib.request.Request(self._url(rel, query), method=method, data=data)
        req.add_header("Authorization", "Bearer " + self.token)
        if data is not None:
            req.add_header("Content-Type", "application/octet-stream")
        last = None
        for attempt in range(RETRIES):
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    return r.read()
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return None
                last = f"HTTP {e.code}"
                if e.code < 500 and e.code != 429:
                    break
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                last = type(e).__name__
            time.sleep(min(8, 0.5 * 2 ** attempt))
        # Never include the token, request bodies or file contents in errors.
        raise IOError(f"{method} {self.root}{rel}: {last}")

    def list(self, rel=""):
        body = self._call("GET", rel, "list")
        return json.loads(body).get("entries", []) if body else []

    def walk(self, rel=""):
        for e in self.list(rel):
            path = rel + e["name"]
            if e.get("isDir"):
                yield from self.walk(path + "/")
            else:
                yield path

    def get(self, rel):
        return self._call("GET", rel)

    def put(self, rel, data):
        self._call("PUT", rel, data=data)

    def delete(self, rel):
        self._call("DELETE", rel)


def kept(rel):
    if rel in SKIP_FILES or rel.endswith(SKIP_SUFFIXES) or rel.endswith(".restore"):
        return False
    return not any(rel == d or rel.startswith(d + "/") for d in SKIP_DIRS)


def scan(local):
    """{relative path: (size, mtime_ns)} for the files that are kept."""
    out = {}
    for dirpath, dirnames, filenames in os.walk(local):
        for name in filenames:
            p = Path(dirpath) / name
            rel = p.relative_to(local).as_posix()
            if not kept(rel) or p.is_symlink():
                continue
            try:
                st = p.stat()
            except FileNotFoundError:
                continue
            if st.st_size <= MAX_FILE:
                out[rel] = (st.st_size, st.st_mtime_ns)
    return out


def digest(path):
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except FileNotFoundError:
        return None


class Sync:
    def __init__(self, local, remote):
        self.local = Path(local)
        self.remote = remote
        self.seen = {}           # rel -> (size, mtime_ns)
        self.sums = {}           # rel -> sha256 of what the remote has
        self.writable = False
        self.lock = threading.Lock()

    def restore(self):
        self.local.mkdir(parents=True, exist_ok=True)
        n = 0
        for rel in self.remote.walk():
            if not kept(rel):
                continue
            data = self.remote.get(rel)
            if data is None:
                continue
            p = self.local / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_name(p.name + ".restore")
            tmp.write_bytes(data)
            os.replace(tmp, p)
            self.sums[rel] = hashlib.sha256(data).hexdigest()
            n += 1
        self.seen = scan(self.local)
        self.writable = True
        return n

    def push(self):
        """Upload what changed since the last push; remove remote copies of deleted files."""
        if not self.writable:
            return 0
        with self.lock:
            now = scan(self.local)
            changes = 0
            for rel, stat in now.items():
                if self.seen.get(rel) == stat and rel in self.sums:
                    continue
                s = digest(self.local / rel)
                if s is None or s == self.sums.get(rel):
                    continue
                self.remote.put(rel, (self.local / rel).read_bytes())
                self.sums[rel] = s
                changes += 1
            for rel in set(self.sums) - set(now):
                if not (self.local / rel).exists():
                    self.remote.delete(rel)
                    del self.sums[rel]
                    changes += 1
            self.seen = now
            return changes


def remote_from_env():
    token = os.environ.get("TI_FS_TOKEN", "").strip()
    if not token:
        return None
    base = os.environ.get("TI_FS_URL", "").strip()
    if not base:
        region = os.environ.get("TI_REGION_CODE", "").strip()
        if not region:
            raise SystemExit("fs_sync: TI_FS_TOKEN is set but neither TI_REGION_CODE nor TI_FS_URL is")
        base = f"https://{region}.drive9.ai"
    return Remote(base, os.environ.get("JARVIS_FS_ROOT", "/tiny-device-os/jarvis/"), token)


def main(argv):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s fs_sync %(levelname)s %(message)s")
    if "--" not in argv or argv.index("--") != 1:
        raise SystemExit(__doc__)
    local, cmd = argv[0], argv[2:]
    remote = remote_from_env()
    if remote is None:
        log.info("TI_FS_TOKEN not set: files are not kept across restarts")
        os.execvp(cmd[0], cmd)
    sync = Sync(local, remote)
    for attempt in range(2):
        try:
            log.info("restored %d files from %s", sync.restore(), remote.root)
            break
        except (IOError, ValueError) as e:
            log.error("restore failed (%s), attempt %d", e, attempt + 1)
            time.sleep(2)
    else:
        log.error("restore failed: running WITHOUT keeping files, so nothing kept is overwritten")

    child = subprocess.Popen(cmd)
    stop = threading.Event()

    def forward(signum, _frame):
        stop.set()
        if child.poll() is None:
            child.send_signal(signum)

    signal.signal(signal.SIGTERM, forward)
    signal.signal(signal.SIGINT, forward)
    every = float(os.environ.get("JARVIS_FS_EVERY", "3"))

    def loop():
        while not stop.wait(every):
            try:
                n = sync.push()
                if n:
                    log.info("kept %d change(s)", n)
            except (IOError, OSError) as e:
                log.warning("upload failed, will retry: %s", e)

    t = threading.Thread(target=loop, daemon=True)
    t.start()
    code = child.wait()
    stop.set()
    t.join(timeout=every + 35)
    try:
        n = sync.push()
        log.info("final upload: %d change(s)", n)
    except (IOError, OSError) as e:
        log.error("final upload failed: %s", e)
    return 128 - code if code < 0 else code          # killed by a signal: the shell's convention


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
