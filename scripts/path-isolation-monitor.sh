#!/usr/bin/env bash
# Path-isolation monitor: distinguishes a university-perimeter outage from
# server / local / tailnet faults by probing both ingress paths each tick.
# Exits early once a discriminating bad window is captured, else after MAX_MIN.

set -u

PUB_IP="193.198.104.14"          # infocov-compute.uniri.hr (static)
TAILNET_IP="100.65.11.47"        # coonet-server on the tailnet
TS="/Applications/Tailscale.app/Contents/MacOS/Tailscale"
LOG="/Users/svantipuric/FIDIT_projects/CooNet/scripts/path-isolation.log"
INTERVAL=60
MAX_MIN=150
ticks=$(( MAX_MIN * 60 / INTERVAL ))

up_down() { [ "$1" -eq 0 ] && echo UP || echo DOWN; }

probe_tcp() { nc -z -G 5 "$1" "$2" >/dev/null 2>&1; }

echo "=== monitor start $(date '+%F %T') pub=$PUB_IP tailnet=$TAILNET_IP ===" | tee -a "$LOG"

for i in $(seq 1 "$ticks"); do
  T=$(date '+%F %T')

  ping -c1 -t3 1.1.1.1 >/dev/null 2>&1;            LOCAL=$(up_down $?)
  ping -c1 -t3 "$PUB_IP" >/dev/null 2>&1;          P_ICMP=$(up_down $?)
  probe_tcp "$PUB_IP" 22;                          P_SSH=$(up_down $?)
  probe_tcp "$PUB_IP" 9080;                        P_APP=$(up_down $?)
  "$TS" ping -c1 "$TAILNET_IP" >/dev/null 2>&1;    T_PING=$(up_down $?)
  ssh -o ConnectTimeout=8 -o BatchMode=yes -o StrictHostKeyChecking=no \
      "svantipuric@$TAILNET_IP" true >/dev/null 2>&1; T_SSH=$(up_down $?)

  LINE="$T local=$LOCAL | pub: icmp=$P_ICMP ssh=$P_SSH app=$P_APP | tailnet: ping=$T_PING ssh=$T_SSH"
  echo "$LINE" | tee -a "$LOG"

  # Discriminating bad window: my internet is fine, public ingress fully dead.
  if [ "$LOCAL" = UP ] && [ "$P_ICMP" = DOWN ] && [ "$P_SSH" = DOWN ] && [ "$P_APP" = DOWN ]; then
    if [ "$T_PING" = UP ] || [ "$T_SSH" = UP ]; then
      VERDICT="CONFIRMED: university PUBLIC PERIMETER outage — all public ingress (icmp/22/9080) dead while the box is still reachable internally via tailnet. Server is fine; the inbound university path is the fault."
    else
      VERDICT="CONFIRMED: WHOLE-UPLINK outage — public AND tailnet both dead while your internet is up. The server's entire network path/box uplink dropped, not just the perimeter."
    fi
    {
      echo "================ $VERDICT ================"
      echo "at $T"
      echo "evidence: $LINE"
      echo "traceroute to public IP:"
      traceroute -m 12 -w 2 -q 1 "$PUB_IP" 2>&1 | tail -14
    } | tee -a "$LOG"
    echo "=== monitor exiting after capture $(date '+%F %T') ===" | tee -a "$LOG"
    exit 0
  fi
done

echo "=== monitor ended (no bad window in ${MAX_MIN}m) $(date '+%F %T') ===" | tee -a "$LOG"
exit 0
