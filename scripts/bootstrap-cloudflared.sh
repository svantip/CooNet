#!/usr/bin/env bash
# Resilient bootstrap: waits for ANY connection window (tailnet or direct
# public) to the server, then installs cloudflared rootless and exits.
# Survives the intermittent UNIRI perimeter outages without hammering.

set -u

TAILNET="svantipuric@100.65.11.47"
PUBLIC="svantipuric@infocov-compute.uniri.hr"
LOG="/Users/svantipuric/FIDIT_projects/CooNet/scripts/bootstrap-cloudflared.log"
INTERVAL=45
MAX_MIN=120
cycles=$(( MAX_MIN * 60 / INTERVAL ))

SSHOPT="-o ConnectTimeout=10 -o ServerAliveInterval=5 -o ServerAliveCountMax=3 -o StrictHostKeyChecking=no -o BatchMode=yes"

REMOTE='set -e; mkdir -p ~/bin ~/.cloudflared; A=$(uname -m); case "$A" in x86_64) B=amd64;; aarch64) B=arm64;; armv7l) B=arm;; *) echo "UNKNOWN_ARCH:$A"; exit 3;; esac; echo "ARCH=$A -> $B"; if [ -x ~/bin/cloudflared ]; then echo "already present:"; ~/bin/cloudflared --version; exit 0; fi; URL="https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-$B"; echo "downloading $URL"; curl -fL --retry 3 -m 120 -o ~/bin/cloudflared "$URL" && chmod +x ~/bin/cloudflared && ~/bin/cloudflared --version'

echo "=== bootstrap start $(date '+%F %T') ===" | tee -a "$LOG"
for i in $(seq 1 "$cycles"); do
  for TARGET in "$TAILNET" "$PUBLIC"; do
    echo "[$(date '+%T')] cycle $i try $TARGET" | tee -a "$LOG"
    OUT=$(ssh $SSHOPT "$TARGET" "$REMOTE" 2>&1); RC=$?
    echo "$OUT" | tee -a "$LOG"
    if [ $RC -eq 0 ]; then
      echo "=== INSTALLED via $TARGET at $(date '+%F %T') ===" | tee -a "$LOG"
      exit 0
    fi
    echo "  [rc=$RC]" | tee -a "$LOG"
  done
  sleep "$INTERVAL"
done
echo "=== bootstrap gave up after ${MAX_MIN}m $(date '+%F %T') ===" | tee -a "$LOG"
exit 1
