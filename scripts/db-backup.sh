#!/usr/bin/env bash
# Export the CooNet PostgreSQL database from the local Docker container.
# Usage: ./scripts/db-backup.sh
set -euo pipefail

TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_FILE="coonet_backup_${TIMESTAMP}.sql"

echo "→ Dumping database to ${BACKUP_FILE} ..."
docker compose exec -T db pg_dump \
    -U "${POSTGRES_USER:-coonet}" \
    --no-owner \
    --no-acl \
    "${POSTGRES_DB:-coonet}" > "${BACKUP_FILE}"

echo "✓ Backup saved: ${BACKUP_FILE} ($(du -h "${BACKUP_FILE}" | cut -f1))"
echo ""
echo "Next step: copy to server with:"
echo "  scp ${BACKUP_FILE} <user>@<server>:~/coonet/"
