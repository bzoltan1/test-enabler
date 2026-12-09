#!/bin/bash
# Deploy one container per package:  host/run.sh openssl dovecot gvfs
#                          or:       host/run.sh $(host/next-packages.sh 3)
# Functional tests (-tests subpackages) instead of unit tests:
#   host/run.sh --mode functional tiff
#   host/run.sh --mode functional $(host/next-packages.sh --mode functional 3)
# Settings: enabler.conf, overridable from the environment:
#   SUBMIT_FACTORY [1]  SUBMIT_SLE [0]  PHASES [unit: factory,sle; functional: factory]
#   LOCAL_BUILD_LIMIT [12] REVIEW_ROUNDS [4] OBS_ROUNDS [4] WALL_HOURS [24]
#   BUILD_MEMORY [8192] BUILD_JOBS [4] KEEP_BUILD_ROOT [0]
#   CPUS / MEMORY [unset: cgroup limits]
#   COST_LIMIT_USD [0 = none]: stop a package when its priced model cost exceeds it
# The container name te-<pkg> (functional: tf-<pkg>) is the claim: podman
# refuses a second container with the same name, so two deployments of one
# package race safely (the second fails). A package does not start while
# the other mode's container for it runs (ALLOW_CROSS_MODE=1 overrides);
# the orchestrator then also waits for the other mode's open requests.
set -euo pipefail
source "$(dirname "$0")/common.sh"
require_aws_creds
[ $# -ge 1 ] || { echo "usage: $0 <package>..." >&2; exit 2; }
mkdir -p "$RESULTS"
LIMIT_ARGS=()
[ -n "${MEMORY:-}" ] && LIMIT_ARGS+=(--memory "$MEMORY" --memory-swap=-1)
[ -n "${CPUS:-}" ] && LIMIT_ARGS+=(--cpus "$CPUS")
for pkg in "$@"; do
  name=$(cname "$pkg")
  vol=$(vname "$pkg")
  other=$(other_cname "$pkg")
  if [ "${ALLOW_CROSS_MODE:-0}" != 1 ] &&
     [ "$(podman inspect -f '{{.State.Running}}' "$other" 2>/dev/null)" = true ]; then
    echo "$name: not started, $other (the other mode) is running on $pkg" >&2
    continue
  fi
  mode_mounts "$pkg"
  if ! podman run -d --name "$name" --label test-enabler=1 --label package="$pkg" \
    --label enabler-mode="$ENABLER_MODE" \
    --userns=keep-id:uid=1000,gid=1000 --device /dev/kvm \
    "${LIMIT_ARGS[@]}" "${SECRET_ARGS[@]}" \
    -v "$vol:/work" \
    -v "$RESULTS:/results" \
    -v "$data:/data:ro" \
    "${MODE_ARGS[@]}" \
    "${ENV_ARGS[@]}" \
    -e SUBMIT_FACTORY="${SUBMIT_FACTORY:-1}" -e SUBMIT_SLE="${SUBMIT_SLE:-0}" \
    -e PHASES="${PHASES:-$DEFAULT_PHASES}" \
    -e LOCAL_BUILD_LIMIT="${LOCAL_BUILD_LIMIT:-12}" -e REVIEW_ROUNDS="${REVIEW_ROUNDS:-4}" \
    -e OBS_ROUNDS="${OBS_ROUNDS:-4}" -e WALL_HOURS="${WALL_HOURS:-24}" \
    -e BUILD_MEMORY="${BUILD_MEMORY:-8192}" -e BUILD_JOBS="${BUILD_JOBS:-4}" \
    -e BUILD_DISK_MB="${BUILD_DISK_MB:-20000}" -e KEEP_BUILD_ROOT="${KEEP_BUILD_ROOT:-0}" \
    -e COST_LIMIT_USD="${COST_LIMIT_USD:-0}" \
    -e RUNTIME_TEST_LIMIT="${RUNTIME_TEST_LIMIT:-8}" -e RUNTIME_GATE_ROUNDS="${RUNTIME_GATE_ROUNDS:-2}" \
    -e XDG_DATA_HOME=/work/.local/share \
    localhost/test-enabler:latest run "$pkg" >/dev/null; then
    echo "$name: not started (already exists? podman rm $name to redeploy)" >&2
    continue
  fi
  # When the container exits: merge the result into this mode's
  # progress.md, keep its stdout in the results directory, drop the
  # container and its work volume, and curate what the run learned into
  # the automatic lessons (host/learn.sh; AUTO_LEARN=0 turns it off).
  # Workers name build roots freely (br, br-l156, b1, rb, rbi, ...), so
  # pruning fixed directory names leaks tens of GB per finished job.
  nohup bash -c "podman wait '$name' >/dev/null 2>&1
    '$here/host/sync-progress.sh' --mode '$ENABLER_MODE'
    podman logs '$name' > '$RESULTS/$pkg/container.log' 2>&1 || true
    podman rm '$name' >/dev/null 2>&1 || true
    podman volume rm '$vol' >/dev/null 2>&1 || true
    '$here/host/learn.sh' --mode '$ENABLER_MODE' '$pkg' || true
    echo \"\$(date '+%F %T') $name: log saved, container and work volume removed\"" \
    >> "$RESULTS/sync.log" 2>&1 &
  echo "started $name  (podman logs -f $name; results: $RESULTS/$pkg)"
done
