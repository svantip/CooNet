#!/usr/bin/env bash
# Resiliently deploy the tunnel supervisor to the server: install the script,
# add rootless persistence (cron @reboot + 5-min watchdog), start it now, and
# capture the live trycloudflare URLs. Tries tailnet and direct public paths
# every interval until a window opens, then exits.

set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
SUP_SRC="$HERE/coonet-tunnel-supervisor.sh"
TAILNET="svantipuric@100.65.11.47"
PUBLIC="svantipuric@infocov-compute.uniri.hr"
LOG="$HERE/deploy-supervisor.log"
INTERVAL=45
MAX_MIN=120
cycles=$(( MAX_MIN * 60 / INTERVAL ))
SSHOPT="-o ConnectTimeout=10 -o ServerAliveInterval=5 -o ServerAliveCountMax=3 -o StrictHostKeyChecking=no -o BatchMode=yes"

B64=$(base64 < "$SUP_SRC" | tr -d '\n')

REMOTE='set -e
mkdir -p "$HOME/bin" "$HOME/.cloudflared"
printf %s "'"$B64"'" | base64 -d > "$HOME/bin/coonet-tunnel-supervisor.sh"
chmod +x "$HOME/bin/coonet-tunnel-supervisor.sh"
SUP="$HOME/bin/coonet-tunnel-supervisor.sh"
SLOG="$HOME/.cloudflared/supervisor.log"
PIDFILE="$HOME/.cloudflared/supervisor.pid"
WD="kill -0 \"\$(cat $PIDFILE 2>/dev/null)\" 2>/dev/null || setsid $SUP >> $SLOG 2>&1 < /dev/null"
CT=$(mktemp)
crontab -l 2>/dev/null | grep -v coonet-tunnel-supervisor.sh > "$CT" || true
echo "@reboot $SUP >> $SLOG 2>&1" >> "$CT"
echo "*/5 * * * * $WD" >> "$CT"
crontab "$CT"; rm -f "$CT"
echo "CRON:"; crontab -l | grep coonet || true
if ! { [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE" 2>/dev/null)" 2>/dev/null; }; then
  setsid nohup "$SUP" >> "$SLOG" 2>&1 < /dev/null &
fi
sleep 30
echo "PROCS:"; pgrep -af "cloudflared tunnel" | head
echo "SUPLOG:"; tail -n 5 "$SLOG" 2>/dev/null
echo "APPLOG:"; tail -n 6 "$HOME/.cloudflared/app.log" 2>/dev/null || echo "(none)"
echo "SSHLOG:"; tail -n 6 "$HOME/.cloudflared/ssh.log" 2>/dev/null || echo "(none)"
echo "URLS:"; cat "$HOME/.cloudflared/urls.txt" 2>/dev/null || echo "(no urls yet)"'

echo "=== deploy-supervisor start $(date '+%F %T') ===" | tee -a "$LOG"
for i in $(seq 1 "$cycles"); do
  for TARGET in "$TAILNET" "$PUBLIC"; do
    echo "[$(date '+%T')] cycle $i try $TARGET" | tee -a "$LOG"
    OUT=$(ssh $SSHOPT "$TARGET" "$REMOTE" 2>&1); RC=$?
    echo "$OUT" | tee -a "$LOG"
    if [ $RC -eq 0 ] && echo "$OUT" | grep -q "trycloudflare.com"; then
      echo "=== DEPLOYED via $TARGET at $(date '+%F %T') ===" | tee -a "$LOG"
      exit 0
    fi
    echo "  [rc=$RC]" | tee -a "$LOG"
  done
  sleep "$INTERVAL"
done
echo "=== deploy-supervisor gave up after ${MAX_MIN}m $(date '+%F %T') ===" | tee -a "$LOG"
exit 1
