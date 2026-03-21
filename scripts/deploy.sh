#!/usr/bin/env bash
# Pull latest images and restart the CooNet stack.
# Run this on the production server.
# Usage: ./scripts/deploy.sh
set -euo pipefail

cd ~/coonet

echo "→ Pulling latest images ..."
docker compose -f docker-compose.prod.yml pull

echo "→ Restarting services ..."
docker compose -f docker-compose.prod.yml up -d --remove-orphans

echo "→ Cleaning up old images ..."
docker image prune -f

echo "✓ Deployment complete."
echo "  App: http://$(hostname -I | awk '{print $1}'):${APP_PORT:-9080}"
