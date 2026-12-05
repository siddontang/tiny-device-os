# Jarvis on Vercel

The same server as on the Mac (`server/jarvis`), in a container on Vercel.
The default badge endpoint is `wss://tiny-device-os.vercel.app/badge`.
Set the badge's Cloud host when using a different deployment.

| | On the Mac | On Vercel |
| --- | --- | --- |
| Chat model | OpenAI (`config.toml` [llm]) | the same settings |
| Speech recognition | MLX, local | OpenAI `gpt-transcribe` |
| Speech | MLX (Kokoro), local | OpenAI `gpt-4o-mini-tts`, voice `fable` |
| Admin page | `http://127.0.0.1:8765/`, this Mac only | `https://tiny-device-os.vercel.app/?token=...` once, then a cookie |
| Files Jarvis writes | the repo | `/tmp/jarvis` in the container: gone on a restart or deploy, unless kept on TiDB Cloud Filesystem (below) |
| Logs | `logs/`, the newest 40 MB | Vercel's runtime logs (and `/tmp/jarvis/logs`) |

A restart clears standing instructions, permissions and program history. The badge keeps its own
program and libraries. Anyone can register automatically and incur API charges.

## Keeping files across restarts

With `TI_FS_TOKEN` and `TI_REGION_CODE` (and optionally `JARVIS_FS_ROOT`, default `/tiny-device-os/jarvis/`)
in the environment, `deploy/fs_sync.py` restores Jarvis's files from TiDB Cloud Filesystem before it starts
and keeps uploading them: standing instructions, permissions, pairings, the badge's program and face styles
survive a restart or a deploy. See [FORK.md](../../FORK.md).

## Durable badge registration

A pairing stored only in the instance's temporary directory disappears on restart. Another
instance may never see it. Existing badges can still use the private `JARVIS_DEVICES` setting.
The `--secrets` command reads the Mac's registrations and rotates the admin token.

For a badge running the P-256 firmware, connect it by USB and check its hardware identity.
Store its **cloud public fingerprint** in the private production environment variable
`JARVIS_BADGE_PINS`, separated by whitespace when registering several badges. Redeploy
to apply it on every instance. Remove the fingerprint from that setting and redeploy
to revoke registration. Revoke any separately configured legacy key as well. Resetting
the pairing on the badge changes its fingerprint. Neither fingerprints nor device secrets
belong in source control. The container preserves the environment supplied by the deployment.

The badge offers its public key only over certificate-verified TLS to tiny-device-os.vercel.app.
The server checks SHA-256 of the ID, a colon and the lowercase uncompressed SEC1 public key
in hex. A matching fingerprint permits an ephemeral P-256 ECDH exchange. X9.63 with SHA-256
binds the session key to the ID and both nonces. Both peers check the existing HMAC proofs
and use that connection's key for signed scripts and libraries. TLS authenticates the
cloud host. With `27-usb-badge.command --cloud`, the badge runs that same TLS and
public-key exchange over USB; the Mac forwards encrypted bytes to port 443. Plain
LAN and local USB connections continue to require a shared registration key.

## Deploying

Connect the project to your Git repository and select `main` as the production branch.
With that integration enabled, **every push to `main` deploys**. Vercel builds
the repository's `Dockerfile` (framework: container; `.dockerignore` leaves out the firmware and tests) and
runs `deploy/vercel/start.sh`, which starts Jarvis with `deploy/vercel/cloud.toml`.

`cloud.toml` is `config.toml`'s [llm], [jarvis], [standing] and [scripts] with the cloud's [server], [asr]
and [tts], and no keys. After changing those sections in `config.toml`:
`python3 deploy/vercel/deploy.py --config`, then commit.

Its secrets are the project's environment variables (Settings, Environment Variables, Production):

| Variable | What |
| --- | --- |
| `JARVIS_LLM_API_KEY` | the OpenAI key: chat, speech recognition and speech |
| `JARVIS_ADMIN_TOKEN` | any long random string; open `https://tiny-device-os.vercel.app/?token=<it>` once to sign in |
| `JARVIS_BADGE_PINS` | whitespace-separated fingerprints for registered P-256 badges |
| `JARVIS_DEVICES` | the paired badge, from the Mac's `devices.json`, so the badge needs no new pairing |

`python3 deploy/vercel/deploy.py --secrets` sets all three from this Mac (with `VERCEL_TOKEN` in the
environment, along with `VERCEL_TEAM_ID` and `VERCEL_PROJECT_ID`), without printing the model key; or set them in the dashboard and redeploy. Without
`JARVIS_ADMIN_TOKEN` the admin page answers no one. `deploy.py` alone also deploys this checkout without
Git (uncommitted changes too).

Vercel ends a connection after the function's longest duration; the badge reconnects by itself within
a second or so. With a second instance briefly running then, an admin-page action may answer "the badge is
not online": try again.

The direct deployment CLI reads `VERCEL_TOKEN`, `VERCEL_TEAM_ID` and `VERCEL_PROJECT_ID`
from your shell. `--list` and `--config` work without deployment credentials.
Keep per-machine settings in ignored local files or environment variables.
