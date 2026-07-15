#!/usr/bin/env bash
# Parallel overlapping hammer: many concurrent short SSH attempts on BOTH the
# tailnet and direct-public paths so a connection attempt is always in flight,
# catching even sub-second perimeter windows. First worker through deploys the
# fixed supervisor (detached) and trips a sentinel that stops everyone.

set -u
cd "$(dirname "$0")"

SENTINEL="/tmp/coonet_kicked"
WINLOG="/tmp/coonet_hammer.log"
rm -f "$SENTINEL"
: > "$WINLOG"

B64=$(base64 < coonet-tunnel-supervisor.sh | tr -d '\n')
R='set -e
printf %s "'"$B64"'" | base64 -d > "$HOME/bin/coonet-tunnel-supervisor.sh"
chmod +x "$HOME/bin/coonet-tunnel-supervisor.sh"
rm -f "$HOME/.cloudflared/supervisor.pid"
pkill -f "cloudflared tunnel" 2>/dev/null || true
pkill -f coonet-tunnel-supervisor.sh 2>/dev/null || true
setsid nohup "$HOME/bin/coonet-tunnel-supervisor.sh" >> "$HOME/.cloudflared/supervisor.log" 2>&1 < /dev/null &
echo KICKED_OK'

worker() {
  local id="$1" target="$2"
  while [ ! -f "$SENTINEL" ]; do
    OUT=$(ssh -o ConnectTimeout=4 -o StrictHostKeyChecking=no -o BatchMode=yes \
              -o PreferredAuthentications=publickey -o IdentitiesOnly=yes \
              -o TCPKeepAlive=yes "$target" "$R" 2>&1)
    if [ $? -eq 0 ] && printf '%s' "$OUT" | grep -q KICKED_OK; then
      if ( set -o noclobber; : > "$SENTINEL" ) 2>/dev/null; then
        echo "=== KICKED by worker $id via $target at $(date '+%F %T') ===" | tee -a "$WINLOG"
      fi
      return 0
    fi
  done
}

PIDS=""
# 4 workers per path = 8 concurrent; staggered start spreads the SYNs out.
for i in 1 2 3 4; do
  worker "T$i" svantipuric@100.65.11.47 & PIDS="$PIDS $!"
  worker "P$i" svantipuric@infocov-compute.uniri.hr & PIDS="$PIDS $!"
  sleep 0.4
done

# Stop everything once the sentinel appears (or after a long ceiling).
END=$(( $(date +%s) + 18000 ))   # 5h ceiling
while [ ! -f "$SENTINEL" ] && [ "$(date +%s)" -lt "$END" ]; do sleep 2; done
# shellcheck disable=SC2086
kill $PIDS 2>/dev/null
if [ -f "$SENTINEL" ]; then
  cat "$WINLOG"
  exit 0
fi
echo "=== ceiling reached, no window in 5h $(date '+%F %T') ==="
exit 1
