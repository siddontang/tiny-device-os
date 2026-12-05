# This fork (siddontang/tiny-device-os)

A fork of [ngaut/tiny-device-os](https://github.com/ngaut/tiny-device-os) that runs its own cloud Jarvis.
Everything else is upstream's; keep the differences small so upstream merges stay easy.

| | Upstream | This fork |
| --- | --- | --- |
| Cloud Jarvis | `tiny-device-os.vercel.app` | `siddon-jarvis.vercel.app` (Vercel project `siddon-jarvis`) |
| Files Jarvis writes in the cloud | the container's `/tmp/jarvis`, lost on a restart | also kept on TiDB Cloud Filesystem (`deploy/fs_sync.py`), folder `/tiny-device-os/jarvis/` |
| Firmware's cloud host | built in | `firmware/ear-voice/main/cloud_host.h` (`JARVIS_CLOUD_HOST`) |

The firmware offers its P-256 key only to `JARVIS_CLOUD_HOST`, so a badge must run this fork's firmware to
register with this fork's cloud (and upstream's firmware to use upstream's).

## Kept files

`deploy/fs_sync.py` restores the folder into `/tmp/jarvis` before Jarvis starts, uploads changes every few
seconds and once more on shutdown. It keeps standing instructions, permissions, pairings, the badge's program and
history, and face styles; not logs, `config.toml` or the public Lua libraries (those come from the image).
Without `TI_FS_TOKEN` the container behaves exactly as upstream.

`TI_FS_TOKEN` is currently the filesystem's owner token: scoped tokens (`ti fs generate-file-system-scoped-token
--allow "/tiny-device-os/:read,list,write,delete"`) last at most 7 days, too short for a deployment nobody
redeploys. If the token is revoked or expires, the deployment logs `restore failed ... HTTP 401` and keeps
running without keeping files; put a new token in the Vercel environment and redeploy.

## Deploying

Vercel environment (Production): `JARVIS_LLM_API_KEY`, `JARVIS_ADMIN_TOKEN`, `JARVIS_BADGE_PINS`,
`TI_FS_TOKEN`, `TI_REGION_CODE`, `JARVIS_FS_ROOT`, `JARVIS_TZ` (the clock for reminders and "what time is it";
Vercel reserves `TZ`). A push to `main` runs `.github/workflows/deploy-cloud.yml`: the fork's server tests, then
`deploy/vercel/deploy.py` with the repository secrets `VERCEL_TOKEN`, `VERCEL_TEAM_ID`, `VERCEL_PROJECT_ID`.
From a Mac: the same three in the environment, then `python3 deploy/vercel/deploy.py`.

## Updating from upstream

    git fetch upstream && git merge upstream/main     # conflicts, if any, are in the files in the table above
    python3 tests/test_fs_sync.py && python3 tests/test_cloud.py
    git push origin main                               # deploys the server
    # firmware changes: rebuild and flash firmware/ear-voice (8-badge-flash.command)
