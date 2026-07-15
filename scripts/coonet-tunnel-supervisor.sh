#!/usr/bin/env bash
# Rootless supervisor for CooNet outbound Cloudflare quick tunnels.
# Keeps an app tunnel (http://localhost:9080) and an SSH tunnel
# (ssh://localhost:22) alive, restarting either if it dies, and publishes
# the current trycloudflare URLs to ~/.cloudflared/urls.txt so the client
# side can discover them. No root / systemd required.

set -u

CF="$HOME/bin/cloudflared"
D="$HOME/.cloudflared"
URLS="$D/urls.txt"
PIDFILE="$D/supervisor.pid"
mkdir -p "$D"

# Single-instance guard via pidfile (immune to pgrep self-match).
if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE" 2>/dev/null)" 2>/dev/null; then
  exit 0
fi
echo $$ > "$PIDFILE"
trap 'rm -f "$PIDFILE"' EXIT
echo "# supervisor started $(date '+%F %T') pid=$$" >> "$D/supervisor.log"

start_tunnel() {
  local name="$1"
  local target="$2"
  local log="$D/$name.log"
  : > "$log"
  nohup "$CF" tunnel --no-autoupdate --url "$target" >"$log" 2>&1 &
  echo $!
}

extract_url() {
  grep -ohE 'https://[a-z0-9-]+\.trycloudflare\.com' "$1" 2>/dev/null | head -1
}

APP_PID=$(start_tunnel app http://localhost:9080)
SSH_PID=$(start_tunnel ssh ssh://localhost:22)

while true; do
  if ! kill -0 "$APP_PID" 2>/dev/null; then APP_PID=$(start_tunnel app http://localhost:9080); fi
  if ! kill -0 "$SSH_PID" 2>/dev/null; then SSH_PID=$(start_tunnel ssh ssh://localhost:22); fi
  {
    echo "# updated $(date '+%F %T')"
    echo "app $(extract_url "$D/app.log")"
    echo "ssh $(extract_url "$D/ssh.log")"
  } > "$URLS"
  sleep 20
done
