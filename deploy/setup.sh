#!/bin/sh
# One-time setup on a fresh Debian VM (Google Cloud e2-micro). Run from the repo root:
#   sh deploy/setup.sh
set -eu

if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sudo sh
fi

# No domain needed: sslip.io turns the VM's IP into a hostname Caddy can get a certificate for.
ip=$(curl -fsS -H Metadata-Flavor:Google \
  http://metadata.google.internal/computeMetadata/v1/instance/network-interfaces/0/access-configs/0/external-ip)
echo "DOMAIN=$(echo "$ip" | tr . -).sslip.io" > .env

# --force-recreate: monitors.yaml and the Caddyfile are only read at startup.
sudo docker compose -f docker-compose.yml -f deploy/compose.prod.yml up -d --build --force-recreate

# Pull and redeploy new commits on main every 5 minutes; flock skips a run while a build is still going.
job="*/5 * * * * flock -n /tmp/vigil-update.lock sh $PWD/deploy/update.sh >> $HOME/vigil-update.log 2>&1"
# grep exits 1 when there is no crontab yet; without "|| true", set -e would drop the echo and install an empty one.
{ crontab -l 2>/dev/null | grep -v deploy/update.sh || true; echo "$job"; } | crontab -
echo "Vigil will be at https://$(echo "$ip" | tr . -).sslip.io in a minute or two."
