#!/usr/bin/env bash
# Low-rate background watcher. Polls every ~30s for any sign the server is
# back (tailnet peer online, or public TCP:22 accepts). When reachability
# returns, fires a short parallel hammer to deploy the fixed supervisor
# detached over the Cloudflare tunnel, then exits.

set -u
cd "$(dirname "$0")"

TS_BIN="$(command -v tailscale || echo /Applications/Tailscale.app/Contents/MacOS/Tailscale)"
WATCH_LOG="/tmp/coonet_watcher.log"
SENTINEL="/tmp/coonet_kicked"
rm -f "$SENTINEL"

B64=$(base64 < coonet-tunnel-supervisor.sh | tr -d '\n')
R='set -e
printf %s "'"$B64"'" | base64 -d > "$HOME/bin/coonet-tunnel-supervisor.sh"
chmod +x "$HOME/bin/coonet-tunnel-supervisor.sh"
rm -f "$HOME/.cloudflared/supervisor.pid"
pkill -f "cloudflared tunnel" 2>/dev/null || true
pkill -f coonet-tunnel-supervisor.sh 2>/dev/null || true
setsid nohup "$HOME/bin/coonet-tunnel-supervisor.sh" >> "$HOME/.cloudflared/supervisor.log" 2>&1 < /dev/null &
echo KICKED_OK'

reachable() {
  "$TS_BIN" status 2>/dev/null | awk '/coonet-server/ && /active/ && !/offline/ {f=1} END{exit !f}' && return 0
  nc -G 3 -z 193.198.104.14 22 >/dev/null 2>&1 && return 0
  return 1
}

attempt_kick() {
  local i target OUT
  for i in 1 2 3 4 5 6; do
    for target in svantipuric@100.65.11.47 svantipuric@infocov-compute.uniri.hr; do
      OUT=$(ssh -o ConnectTimeout=5 -o StrictHostKeyChecking=no -o BatchMode=yes \
                -o PreferredAuthentications=publickey -o IdentitiesOnly=yes \
                "$target" "$R" 2>&1)
      if [ $? -eq 0 ] && printf '%s' "$OUT" | grep -q KICKED_OK; then
        echo "$(date '+%F %T')  KICKED via $target (burst attempt $i)" | tee -a "$WATCH_LOG"
        : > "$SENTINEL"
        return 0
      fi
    done
  done
  return 1
}

echo "$(date '+%F %T')  watcher started (poll 30s)" | tee -a "$WATCH_LOG"
END=$(( $(date +%s) + 7*24*3600 ))   # week ceiling
while [ "$(date +%s)" -lt "$END" ]; do
  if reachable; then
    echo "$(date '+%F %T')  reachability detected; firing kick burst" | tee -a "$WATCH_LOG"
    if attempt_kick; then exit 0; fi
    echo "$(date '+%F %T')  burst missed window; back to polling" | tee -a "$WATCH_LOG"
  fi
  sleep 30
done
echo "$(date '+%F %T')  watcher ceiling reached" | tee -a "$WATCH_LOG"
exit 1
