# Jarvis in the cloud: the server in server/jarvis, unchanged, in a container on Vercel (the project
# tiny-device-os builds this on every push to main; deploy/vercel/README.md). It listens on $PORT; what it
# writes goes to /tmp/jarvis (deploy/vercel/start.sh) and is lost on a restart, except what the environment
# holds (JARVIS_LLM_API_KEY, JARVIS_DEVICES: the paired badge, JARVIS_ADMIN_TOKEN), unless TI_FS_TOKEN is set:
# then deploy/fs_sync.py keeps those files on TiDB Cloud Filesystem.
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY abi/kernel.toml abi/
COPY server/jarvis/*.py server/jarvis/admin.html server/jarvis/
COPY server/jarvis/data/badge_builtin16.txt server/jarvis/data/
COPY badge_scripts/lib/*.lua badge_scripts/lib/
COPY deploy/vercel/start.sh deploy/vercel/cloud.toml deploy/vercel/
COPY deploy/fs_sync.py deploy/
CMD ["sh", "deploy/vercel/start.sh"]
