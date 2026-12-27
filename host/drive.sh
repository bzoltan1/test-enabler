#!/bin/bash
# Keep N package jobs running: resume interrupted runs first, then pull the
# next candidates from the list, and refill as jobs finish.
#   host/drive.sh [concurrency] [hours]
# concurrency defaults to MAX_JOBS (2). hours 0 (the default) runs until there
# is nothing interrupted, nothing left in the list, and nothing running.
# DRIVE_ONCE=1 does one pass (for tests); POLL=60 sets the seconds per pass.
# The cap is lowered when memory or disk is tight, so a laptop stays safe.
# --mode unit|functional (or ENABLER_MODE) selects the mode, like the other
# host scripts.
set -uo pipefail
source "$(dirname "$0")/common.sh"
if [ "$ENABLER_MODE" = integration ]; then
  conc=${1:-${MAX_PRS:-5}}
  export MAX_PRS=$conc
  JOB_RE='^ti-'
else
  conc=${1:-${MAX_JOBS:-2}}
  JOB_RE='^(te|tf)-'
fi
hours=${2:-0}
poll=${POLL:-60}
export MAX_JOBS=$conc            # run.sh's own gate matches the driver
log="$UNIT_RESULTS/drive.log"
mkdir -p "$UNIT_RESULTS"
say() { echo "[$(date -u +%FT%TZ)] $*" | tee -a "$log" >&2; }

# Packages whose container is actually running.
running_pkgs() {
  podman ps --filter "label=test-enabler=1" \
            --format '{{.Names}}' 2>/dev/null | sed -n "s/^$CPREFIX-//p"
}
# Host-wide, to match run.sh's MAX_JOBS gate (both modes share the cap).
count_running() {
  podman ps --filter "label=test-enabler=1" --format '{{.Names}}' 2>/dev/null \
    | grep -cE "$JOB_RE" || true
}
is_running() { [ "$(podman inspect -f '{{.State.Running}}' "$(cname "$1")" 2>/dev/null)" = true ]; }

# Interrupted: a recorded phase still says running (a killed run), not
# finished, and no live container. Running packages are filtered by the caller.
interrupted() {
  python3 - "$RESULTS" <<'PY'
import glob, json, os, sys
res = sys.argv[1]
out = []
for p in glob.glob(os.path.join(res, "*", "state.json")):
    d = os.path.basename(os.path.dirname(p))
    if d.startswith("_"):
        continue
    try:
        s = json.load(open(p))
    except Exception:
        continue
    if s.get("finished"):
        continue
    if any((v or {}).get("status") == "running" for v in (s.get("phases") or {}).values()):
        out.append((s.get("started", ""), s.get("package", d)))
for _, pkg in sorted(out):
    print(pkg)
PY
}

is_finished() {
  python3 - "$RESULTS/$1/state.json" <<'PY'
import json, sys
try:
    print("yes" if json.load(open(sys.argv[1])).get("finished") else "no")
except Exception:
    print("no")
PY
}

# Remove result containers and volumes a dead waiter left behind. Only
# finished runs, so an interrupted run keeps its volume for the resume.
clean_finished() {
  for c in $(podman ps -a --filter "label=enabler-mode=$ENABLER_MODE" \
                              --filter status=exited --format '{{.Names}}'); do
    pkg=${c#"$CPREFIX"-}
    [ "$(is_finished "$pkg")" = yes ] || continue
    podman rm "$c" >/dev/null 2>&1 && say "cleaned finished $c"
    podman volume rm "$(vname "$pkg")" >/dev/null 2>&1 || true
  done
}

start_one() {  # start_one <pkg>; 0 when started
  local pkg=$1
  is_running "$pkg" && return 1
  # A stale exited container blocks the name; remove it, keep the volume.
  podman rm -f "$(cname "$pkg")" >/dev/null 2>&1 || true
  if "$here/host/run.sh" "$pkg" >>"$log" 2>&1; then
    say "started $(cname "$pkg")"
    return 0
  fi
  say "failed to start $(cname "$pkg")"
  return 1
}

end=$(( $(date +%s) + hours * 3600 ))
say "drive start conc=$conc hours=$hours mode=$ENABLER_MODE"

while :; do
  if [ "$hours" -gt 0 ] && [ "$(date +%s)" -ge "$end" ]; then
    say "time budget reached"; break
  fi

  clean_finished

  avail=$(awk '/MemAvailable/{print int($2/1048576)}' /proc/meminfo)
  free_g=$(df -BG --output=avail / | tail -1 | tr -dc 0-9)
  cap=$conc
  [ "$free_g" -lt 40 ] && cap=0
  [ "$avail" -lt 10 ] && cap=$(( conc - 1 ))
  [ "$avail" -lt 6 ] && cap=0
  [ "$cap" -lt 0 ] && cap=0

  running=$(count_running)
  slots=$(( cap - running )); [ "$slots" -lt 0 ] && slots=0
  started=0

  while [ "$slots" -gt 0 ]; do
    picked=""
    while read -r p; do
      [ -n "$p" ] && is_running "$p" || { [ -n "$p" ] && { picked=$p; break; }; }
    done < <(interrupted)
    if [ -z "$picked" ]; then
      picked=$("$here/host/next-packages.sh" 1)
    fi
    [ -z "${picked:-}" ] && break
    if start_one "$picked"; then
      started=$(( started + 1 )); slots=$(( slots - 1 ))
    else
      break
    fi
  done

  running=$(count_running)
  say "running=$running cap=$cap started=$started avail=${avail}G free=${free_g}G"
  [ "${DRIVE_ONCE:-0}" = 1 ] && break

  if [ "$running" -eq 0 ] && [ "$started" -eq 0 ] && \
     [ -z "$(interrupted)" ] && \
     [ -z "$("$here/host/next-packages.sh" 1)" ]; then
    say "nothing left to run"; break
  fi
  sleep "$poll"
done
say "drive end"
