#!/bin/sh
# Redeploys when main has new commits. setup.sh runs it from cron every 5 minutes.
set -eu
cd "$(dirname "$0")/.."
git fetch -q origin main
[ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] && exit 0
git merge -q --ff-only origin/main
sudo docker compose -f docker-compose.yml -f deploy/compose.prod.yml up -d --build
echo "$(date -u +%FT%TZ) deployed $(git rev-parse --short HEAD)"
