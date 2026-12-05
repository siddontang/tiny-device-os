#!/usr/bin/env python3
"""Deploy Jarvis to the Vercel project and team configured in the environment.

    python3 deploy/vercel/deploy.py            # upload this checkout's server and deploy it to production
    python3 deploy/vercel/deploy.py --secrets  # first: put the secrets in the project's environment

Both need VERCEL_TOKEN, VERCEL_PROJECT_ID and VERCEL_TEAM_ID in the environment (a token from vercel.com/account/settings/tokens, e.g. in
~/.zprofile like JARVIS_LLM_API_KEY). --secrets copies from this computer to the project, without printing
them: JARVIS_LLM_API_KEY (the cloud models: chat, speech recognition and speech), JARVIS_DEVICES (the
badge's pairing, from devices.json: no new pairing needed), JARVIS_ADMIN_TOKEN (new; printed once: open
your deployment's /?token=<it> URL to sign in to the admin page) and, when set here, TI_FS_TOKEN,
TI_REGION_CODE and JARVIS_FS_ROOT (files kept on TiDB Cloud Filesystem). Run it again after pairing a
new badge, then deploy.

What is sent: requirements.txt, server/jarvis, abi/kernel.toml, badge_scripts/lib,
this folder (as the Dockerfile and the container's start), and cloud.toml: config.toml's [llm], [jarvis],
[standing] and [scripts] with the cloud's [server], [asr] and [tts] (no keys: those are environment).
"""
import argparse
import hashlib
import json
import os
import secrets
import sys
import time
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
TEAM = os.environ.get("VERCEL_TEAM_ID", "")
PROJECT = os.environ.get("VERCEL_PROJECT_ID", "")
API = "https://api.vercel.com"

CLOUD = {
    "server": {
        "host": "0.0.0.0", "port": 8080, "discovery_port": 0, "device_key": "@DEVICE_KEY@",
        "devices_file": "/tmp/jarvis/devices.json", "log_dir": "/tmp/jarvis/logs", "log_cap_mb": 40,
        "standing_file": "/tmp/jarvis/standing.json", "grants_file": "/tmp/jarvis/grants.json",
        "scripts_dir": "/tmp/jarvis/badge_scripts", "face_dir": "/tmp/jarvis/face_styles",
    },
    "asr": {"backend": "openai", "url": "https://api.openai.com/v1", "model": "gpt-transcribe",
            "language": "", "timeout": 30},
    "tts": {"backend": "openai", "url": "https://api.openai.com/v1", "model": "gpt-4o-mini-tts", "voice": "fable",
            "instruct": "A calm, composed British butler. Speak naturally; Mandarin when the text is Chinese.",
            "sample_rate": 24000, "timeout": 60},
}
KEPT = ("llm", "jarvis", "standing", "scripts")       # from config.toml as they are


def toml_value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, list):
        return "[" + ", ".join(toml_value(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ", ".join(f"{json.dumps(k)} = {toml_value(x)}" for k, x in v.items()) + "}"
    raise TypeError(type(v))


def cloud_toml():
    local = {}
    if (ROOT / "config.toml").exists():
        with open(ROOT / "config.toml", "rb") as f:
            local = tomllib.load(f)
    cfg = {k: dict(local[k]) for k in KEPT if k in local}
    cfg.update(CLOUD)
    out = ["# Jarvis on Vercel (deploy/vercel/deploy.py writes this; start.sh fills in the device key)."]
    for section, values in cfg.items():
        out.append(f"\n[{section}]")
        for k, v in values.items():
            if "key" in k and k != "device_key":           # (never a secret in a file)
                continue
            out.append(f"{k} = {toml_value(v)}")
    return "\n".join(out) + "\n"


def files():
    """{path in the deployment: bytes}"""
    # Mirror Docker's positive list, including for direct CLI deployments.
    out = {}
    for entry in (ROOT / ".dockerignore").read_text().splitlines():
        if not entry.startswith("!"):
            continue
        pattern = entry[1:]
        paths = sorted(ROOT.glob(pattern))
        if not paths:
            raise FileNotFoundError(pattern)
        for p in paths:
            if not p.is_file() or p.resolve() != p.absolute():
                raise ValueError(f"Expected a regular public file: {p}")
            out[str(p.relative_to(ROOT))] = p.read_bytes()
    return out


def call(method, path, token, body=None, data=None, headers=None):
    req = urllib.request.Request(API + path, method=method, data=data if data is not None else
                                 (json.dumps(body).encode() if body is not None else None))
    req.add_header("Authorization", f"Bearer {token}")
    if body is not None:
        req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        sys.exit(f"{method} {path}: {e.code} {e.read()[:400].decode(errors='replace')}")


def set_secrets(token):
    llm = os.environ.get("JARVIS_LLM_API_KEY", "")
    if not llm:
        sys.exit("JARVIS_LLM_API_KEY is not in this shell's environment")
    dev = ROOT / "devices.json"
    devices = json.loads(dev.read_text()).get("devices", {}) if dev.exists() else {}
    badges = {k: v for k, v in devices.items() if v.get("node") == "badge"}
    admin = secrets.token_urlsafe(24)
    env = [{"key": "JARVIS_LLM_API_KEY", "value": llm}, {"key": "JARVIS_ADMIN_TOKEN", "value": admin}]
    if badges:
        env.append({"key": "JARVIS_DEVICES", "value": json.dumps(badges)})
    for key in ("TI_FS_TOKEN", "TI_REGION_CODE", "JARVIS_FS_ROOT"):     # keeping files: deploy/fs_sync.py
        if os.environ.get(key):
            env.append({"key": key, "value": os.environ[key]})
    for e in env:
        e.update(type="sensitive", target=["production"])
    call("POST", f"/v10/projects/{PROJECT}/env?teamId={TEAM}&upsert=true", token, env)
    print(f"Set {', '.join(e['key'] for e in env)} on {PROJECT} ({len(badges)} paired badge(s)).")
    print(f"Admin sign-in: append /?token={admin} to your deployment URL (shown only now).")


def deploy(token):
    fs = files()
    refs = []
    for name, data in fs.items():
        sha = hashlib.sha1(data).hexdigest()
        call("POST", f"/v2/files?teamId={TEAM}", token, data=data,
             headers={"x-vercel-digest": sha, "Content-Type": "application/octet-stream"})
        refs.append({"file": name, "sha": sha, "size": len(data)})
    print(f"uploaded {len(refs)} files")
    d = call("POST", f"/v13/deployments?teamId={TEAM}&skipAutoDetectionConfirmation=1", token,
             {"name": PROJECT, "project": PROJECT, "target": "production", "files": refs})
    print(f"deployment {d['id']}: building https://{d['url']}")
    for _ in range(180):
        time.sleep(5)
        d = call("GET", f"/v13/deployments/{d['id']}?teamId={TEAM}", token)
        if d.get("readyState") in ("READY", "ERROR", "CANCELED"):
            break
    print(f"{d.get('readyState')}: https://{d['url']} (badge endpoint: /badge)")
    return d.get("readyState") == "READY"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--secrets", action="store_true", help="copy the secrets to the project's environment")
    ap.add_argument("--list", action="store_true", help="only list what would be sent")
    ap.add_argument("--config", action="store_true", help="write cloud.toml from config.toml (then commit it)")
    a = ap.parse_args()
    if a.config:
        (HERE / "cloud.toml").write_text(cloud_toml())
        print(f"wrote {HERE / 'cloud.toml'}")
        return
    if a.list:
        for name, data in files().items():
            print(f"{len(data):8d}  {name}")
        print(cloud_toml())
        return
    token = os.environ.get("VERCEL_TOKEN", "")
    if not token:
        sys.exit("VERCEL_TOKEN is not set: make one at https://vercel.com/account/settings/tokens "
                 "and export it in your shell")
    if not TEAM or not PROJECT:
        sys.exit("Set VERCEL_TEAM_ID and VERCEL_PROJECT_ID for the intended deployment")
    if a.secrets:
        set_secrets(token)
    else:
        sys.exit(0 if deploy(token) else 1)


if __name__ == "__main__":
    main()
