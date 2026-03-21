#!/usr/bin/env bash
# Restore a CooNet database backup into the production Docker container.
# Usage: ./scripts/db-restore.sh <backup_file.sql>
set -euo pipefail

BACKUP_FILE="${1:?Usage: $0 <backup_file.sql>}"

if [ ! -f "${BACKUP_FILE}" ]; then
    echo "✗ File not found: ${BACKUP_FILE}"
    exit 1
fi

echo "→ Restoring ${BACKUP_FILE} into production database ..."
docker compose -f docker-compose.prod.yml exec -T db psql \
    -U "${POSTGRES_USER:-coonet}" \
    "${POSTGRES_DB:-coonet}" < "${BACKUP_FILE}"

echo "✓ Database restored successfully."
echo ""
echo "Next step: start the full stack with:"
echo "  docker compose -f docker-compose.prod.yml up -d"
