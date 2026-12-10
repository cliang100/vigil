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

sudo docker compose -f docker-compose.yml -f deploy/compose.prod.yml up -d --build
echo "Vigil will be at https://$(echo "$ip" | tr . -).sslip.io in a minute or two."
