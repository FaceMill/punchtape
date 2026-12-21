#!/bin/bash
# Retake the README screenshots in docs/img from the demo site (tests/demo), the way the
# browser test runs it. Needs Docker and the local/punchtape-admin image
# (./host/build-images.sh admin). Usage: tools/screenshots.sh
set -euo pipefail
PROJECT=$(cd "$(dirname "$0")/.." && pwd)
WORK=$(mktemp -d)
trap 'docker rm -f punchtape-shots-demo >/dev/null 2>&1; rm -rf "$WORK"' EXIT
mkdir -p "$WORK/config" "$WORK/generated" "$WORK/srv" "$WORK/tls" "$WORK/out"
RUN=(-e PUNCHTAPE_DRY_RUN=1 -e OFFICE_HOSTNAME=cnc-files.example.com -e PYTHONPATH=/app -e CNC_UID=2000 -e CNC_GID=2000 -v "$WORK/config":/app/config
     -v "$WORK/generated":/app/generated -v "$WORK/srv":/srv/cnc -v "$WORK/tls":/tls -v "$PROJECT/tests/demo":/demo:ro)

docker run --rm "${RUN[@]}" local/punchtape-admin sh -c \
    'openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj /CN=localhost -keyout /tls/key.pem -out /tls/cert.pem 2>/dev/null && python /demo/seed.py' \
    | grep -v INFO
# Settings -> Updates as on an up-to-date server (the demo has no host updater)
VERSION=$(git -C "$PROJECT" describe --tags --abbrev=0 2>/dev/null || echo v0.0)
python3 - "$WORK/config/update-status.json" "$VERSION" <<'PY'
import json, sys, time
path, v = sys.argv[1], sys.argv[2]
json.dump({"checked_at": time.time(), "current": v, "commit": "", "on_release": True, "latest": v,
           "available": False, "releases": [v], "whats_new": [], "running": False, "message": "",
           "level": "ok", "reachable": True, "last": None, "log": []}, open(path, "w"))
PY

docker run -d --name punchtape-shots-demo --cap-add NET_ADMIN "${RUN[@]}" local/punchtape-admin sh -c \
    'ip addr add 192.168.50.40/32 dev lo && (python /demo/fake_fanuc.py &) && (python /demo/fake_focas.py &) && sleep 1 && exec gunicorn --workers 1 --threads 8 --bind 0.0.0.0:8443 --certfile /tls/cert.pem --keyfile /tls/key.pem "punchtape:create_app()"' >/dev/null
sleep 6
docker run --rm --network container:punchtape-shots-demo -e BASE=https://localhost:8443 -e OUT=/out \
    -v "$PROJECT/tools":/tools:ro -v "$WORK/out":/out mcr.microsoft.com/playwright/python:v1.48.0-jammy \
    sh -c "pip install -q playwright==1.48.0 2>/dev/null; python /tools/screenshots.py"
cp "$WORK"/out/*.png "$PROJECT/docs/img/"
echo "Screenshots written to docs/img/"
