#!/bin/sh
# The container's start: Jarvis's files on the container's own disk (/tmp/jarvis), seeded from the image
# (the badge's public libraries), a fresh shared key (no test clients in the cloud), then Jarvis.
# With TI_FS_TOKEN set, deploy/fs_sync.py first restores the kept files from TiDB Cloud Filesystem and
# keeps uploading them, so a restart or a new deployment loses nothing (without it: as before).
set -e
# The clock Jarvis speaks and schedules in (Vercel reserves TZ itself): an IANA name or a POSIX rule.
if [ -n "$JARVIS_TZ" ]; then
    export TZ="$JARVIS_TZ"
    case "$TZ" in */*) [ -f "/usr/share/zoneinfo/$TZ" ] || echo "start.sh: no zoneinfo for $TZ: the clock stays UTC" >&2 ;; esac
fi
S=/tmp/jarvis
mkdir -p "$S/logs"
[ -d "$S/badge_scripts" ] || cp -r /app/badge_scripts "$S/badge_scripts"
mkdir -p "$S/face_styles"
key=$(python -c 'import secrets; print(secrets.token_hex(24))')
sed "s/@DEVICE_KEY@/$key/" /app/deploy/vercel/cloud.toml > "$S/config.toml"
cd /app
PYTHONPATH=/app/server exec python /app/deploy/fs_sync.py "$S" -- python -m jarvis --config "$S/config.toml"
