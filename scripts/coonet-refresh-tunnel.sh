#!/usr/bin/env bash
# Discover the server's current Cloudflare quick-tunnel URLs and wire them into
# the local SSH config fragment (~/.ssh/coonet-tunnel.conf) so `ssh coonet`
# works, and print the app URL for the browser.
#
# It reads ~/.cloudflared/urls.txt from the server. That read only needs a
# brief connectivity window (tailnet or direct public); once captured, the
# tunnel itself is perimeter-independent. URLs rotate only when the server-side
# supervisor restarts, so this rarely needs re-running.

set -u

TAILNET="svantipuric@100.65.11.47"
PUBLIC="svantipuric@infocov-compute.uniri.hr"
FRAG="$HOME/.ssh/coonet-tunnel.conf"
ROUNDS="${1:-40}"

read_urls() {
  ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -o BatchMode=yes \
    "$1" 'cat "$HOME/.cloudflared/urls.txt" 2>/dev/null' 2>/dev/null
}

for i in $(seq 1 "$ROUNDS"); do
  for T in "$TAILNET" "$PUBLIC"; do
    OUT="$(read_urls "$T")"
    APP="$(printf '%s\n' "$OUT" | awk '$1=="app"{print $2}')"
    SSHU="$(printf '%s\n' "$OUT" | awk '$1=="ssh"{print $2}')"
    if [ -n "$SSHU" ]; then
      HOSTN="${SSHU#https://}"; HOSTN="${HOSTN%%/*}"
      cat > "$FRAG" <<EOF
# CooNet server over Cloudflare quick tunnel. Auto-generated $(date '+%F %T')
# by scripts/coonet-refresh-tunnel.sh. Re-run that script if the URL rotates.
Host coonet
  HostName $HOSTN
  User svantipuric
  ProxyCommand cloudflared access ssh --hostname %h
  ServerAliveInterval 10
  ServerAliveCountMax 6
  StrictHostKeyChecking accept-new
EOF
      echo "OK via ${T%%@*}@..."
      echo "  SSH : ssh coonet   (HostName $HOSTN)"
      [ -n "$APP" ] && echo "  APP : $APP" || echo "  APP : (not registered yet)"
      exit 0
    fi
  done
  sleep 15
done
echo "Could not retrieve tunnel URLs after $ROUNDS rounds." >&2
exit 1
