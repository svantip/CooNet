# CooNet — Production Deployment Guide

This guide walks you through deploying CooNet to a **shared Ubuntu server**
accessed via SSH. The setup uses Docker Compose with pre-built images pulled
from GitHub Container Registry (ghcr.io).

---

## Prerequisites

- SSH access to the server
- Docker and Docker Compose installed on the server
- A GitHub account with access to the `svantip/CooNet` repository

### Installing Docker (if not already installed)

```bash
# Check if Docker is already installed
docker --version

# If not, install Docker Engine
sudo apt-get update
sudo apt-get install -y ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc

echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] \
  https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | \
  sudo tee /etc/apt/sources.list.d/docker.list > /dev/null

sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin

# Allow your user to run Docker without sudo
sudo usermod -aG docker $USER
newgrp docker
```

---

## Step 1: Prepare the server directory

```bash
mkdir -p ~/coonet
cd ~/coonet
```

## Step 2: Copy files to server

From your **local machine**, copy the compose file:

```bash
scp docker-compose.prod.yml <user>@<server>:~/coonet/
```

## Step 3: Create the production `.env` file

On the server, create `~/coonet/.env`:

```bash
cat > ~/coonet/.env << 'EOF'
# ── Database ─────────────────────────────────────────
POSTGRES_USER=coonet
POSTGRES_PASSWORD=<GENERATE_A_STRONG_PASSWORD>
POSTGRES_DB=coonet
DATABASE_URL=postgresql+asyncpg://coonet:<SAME_PASSWORD_HERE>@db:5432/coonet

# ── Backend ──────────────────────────────────────────
SECRET_KEY=<GENERATE_WITH: openssl rand -base64 32>
ADMIN_API_KEY=<GENERATE_WITH: openssl rand -hex 32>
CORS_ORIGINS=http://<SERVER_IP>:9080

# ── Scraper ──────────────────────────────────────────
SCRAPE_CRON_HOUR=*/1
SCRAPE_CRON_MINUTE=0

# ── Notifications (optional) ─────────────────────────
SMTP_EMAIL=
SMTP_PASSWORD=
SMTP_TO=
DISCORD_WEBHOOK_URL=

# ── App Port (change if 9080 is taken) ───────────────
APP_PORT=9080
EOF
```

Generate strong values:

```bash
# Generate SECRET_KEY
openssl rand -base64 32

# Generate POSTGRES_PASSWORD
openssl rand -base64 16

# Generate ADMIN_API_KEY (bootstrap key for the app's primary API key)
openssl rand -hex 32
```

**Important:** Replace `<GENERATE_A_STRONG_PASSWORD>`, `<SAME_PASSWORD_HERE>`,
`<GENERATE_WITH: ...>`, and `<SERVER_IP>` with actual values.

## Step 4: Authenticate with GitHub Container Registry

Create a GitHub Personal Access Token (PAT) with `read:packages` scope at:
https://github.com/settings/tokens

```bash
echo "<YOUR_GITHUB_PAT>" | docker login ghcr.io -u <your-github-username> --password-stdin
```

## Step 5: Start the database (before restoring data)

```bash
cd ~/coonet
docker compose -f docker-compose.prod.yml up -d db
```

Wait for it to be healthy:

```bash
docker compose -f docker-compose.prod.yml ps
# db should show "healthy"
```

## Step 6: Restore your existing database

From your **local machine**, create the backup:

```bash
cd /path/to/CooNet
./scripts/db-backup.sh
# Creates: coonet_backup_YYYYMMDD_HHMMSS.sql
```

Copy to server:

```bash
scp coonet_backup_*.sql <user>@<server>:~/coonet/
```

On the **server**, restore:

```bash
cd ~/coonet
cat coonet_backup_*.sql | docker compose -f docker-compose.prod.yml exec -T db \
    psql -U coonet coonet
```

## Step 7: Bootstrap the primary API key

The site's read endpoints (articles, portals list, stats, MCP mount) are
public — no credentials needed.  Write endpoints and admin reads (settings,
curation, junk patterns, runs) are protected by the backend's `X-API-Key`
header.  The `ADMIN_API_KEY` you set in `.env` (Step 3) is consumed once
on first boot to seed the **primary** row in the `api_keys` table.

After first boot, the SPA's Settings page is your control panel:

1.  Open `http://<SERVER_IP>:9080/settings` in a browser.
2.  Paste the value of `ADMIN_API_KEY` into the "App key" card and click
    **Unlock**.  The key is stored in your browser's localStorage and
    sent as `X-API-Key` on every request.
3.  Click **Regenerate** on the App key card to rotate the bootstrap
    value into a fresh production key.  The old key is revoked
    immediately; the SPA on this device switches to the new one
    automatically.
4.  (Optional) Use the "Additional API keys" section to mint named
    secondary keys for external scripts or MCP clients.

The `ADMIN_API_KEY` env var is **not** consulted on subsequent boots
once a primary row exists in the DB — the DB row is the source of
truth.  You can leave it in `.env` (ignored) or clear it after first
boot.

## Step 8: Start the full stack

```bash
cd ~/coonet
docker compose -f docker-compose.prod.yml up -d
```

## Step 9: Verify

```bash
# Check all containers are running
docker compose -f docker-compose.prod.yml ps

# Test health endpoint (no auth required)
curl http://localhost:9080/api/health

# Open in browser (will prompt for username/password)
# http://<SERVER_IP>:9080
```

---

## Ongoing Deployments

After the initial setup, deployments happen automatically when you push to
`main` (once you add GitHub Secrets). You can also deploy manually:

```bash
# On the server
cd ~/coonet
./scripts/deploy.sh
```

### Required GitHub Secrets

Go to **Settings → Secrets → Actions** in your GitHub repo and add:

| Secret | Value |
|--------|-------|
| `SSH_HOST` | `infocov-compute.uniri.hr` (or your server hostname) |
| `SSH_USER` | `svantipuric` (or your SSH username) |
| `SSH_PRIVATE_KEY` | Full contents of your private key file — `cat ~/.ssh/id_ed25519` (include the `-----BEGIN…-----` and `-----END…-----` lines) |
| `SSH_PASSPHRASE` | The passphrase that unlocks the private key, if any. Leave unset only if the key has no passphrase. |

Your local `ssh-agent` is irrelevant to GitHub Actions — CI runs on a
fresh `ubuntu-latest` VM with no access to your Mac's keychain.  The
deploy step needs both halves (encrypted key + passphrase) injected via
secrets to authenticate non-interactively.

---

## Useful Commands

```bash
# View logs
docker compose -f docker-compose.prod.yml logs -f backend
docker compose -f docker-compose.prod.yml logs -f frontend

# Restart a specific service
docker compose -f docker-compose.prod.yml restart backend

# Stop everything
docker compose -f docker-compose.prod.yml down

# Stop and remove all data (⚠️ deletes database!)
docker compose -f docker-compose.prod.yml down -v

# Create a database backup
docker compose -f docker-compose.prod.yml exec -T db \
    pg_dump -U coonet --no-owner coonet > backup_$(date +%Y%m%d).sql
```

---

## Troubleshooting

**Port 9080 is already in use:**
Change `APP_PORT` in `.env` to another value (e.g., `9081`), then restart.

**Cannot pull images (403/401):**
Re-authenticate: `docker login ghcr.io -u <username>`

**Backend won't start:**
Check logs: `docker compose -f docker-compose.prod.yml logs backend`
Common issue: wrong `DATABASE_URL` in `.env`.

**Database restore fails:**
Ensure the DB container is running and healthy before restoring.
