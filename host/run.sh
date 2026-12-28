#!/bin/bash
# Deploy one container per package:  host/run.sh openssl dovecot gvfs
#                          or:       host/run.sh $(host/next-packages.sh 3)
# Functional tests (-tests subpackages) instead of unit tests:
#   host/run.sh --mode functional tiff
#   host/run.sh --mode functional $(host/next-packages.sh --mode functional 3)
# Settings: enabler.conf, overridable from the environment:
#   SUBMIT_FACTORY [1]  SUBMIT_SLE [0]  PHASES [unit: factory,sle; functional: factory]
#   LOCAL_BUILD_LIMIT [12] REVIEW_ROUNDS [4] OBS_ROUNDS [2] WALL_HOURS [24]
#   BUILD_MEMORY [6144] BUILD_JOBS [3] KEEP_BUILD_ROOT [0]
#   Integration mode (--mode integration): MAX_PRS [5] open PRs at a time,
#   WALL_HOURS [720], REVIEW_ROUNDS_MIN/MAX [5/10], OSADO_REVIEWERS (logins).
#   MAX_JOBS [2]: host-wide cap on running package containers; run.sh waits
#     for a slot before starting the next package. 0 disables the gate.
#   CONTAINER_CPUS [2] CONTAINER_MEMORY [10g] CONTAINER_MEMORY_SWAP [= memory]:
#     cgroup caps per container (CPUS / MEMORY are aliases; memory-swap
#     equal to memory stops a build from thrashing swap)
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

# --- resource caps and the host-wide job gate -------------------------
# MAX_JOBS caps how many package containers run at once, host-wide across
# both modes, so a laptop is never oversubscribed. `run.sh pkg1 pkg2 ...`
# starts at most MAX_JOBS and waits for one to exit before starting the
# next. 0 disables the gate. Each container also gets a cgroup CPU and
# memory cap; memory-swap equals memory so a build cannot thrash swap.
# BUILD_MEMORY (the KVM build VM, passed below) must stay under
# CONTAINER_MEMORY or the build is OOM-killed inside the cgroup.
MAX_JOBS=${MAX_JOBS:-2}
CONTAINER_CPUS=${CPUS:-${CONTAINER_CPUS:-2}}
CONTAINER_MEMORY=${MEMORY:-${CONTAINER_MEMORY:-10g}}
CONTAINER_CAPS=${CONTAINER_CAPS:-auto}   # auto | on | off
JOB_SLOT_POLL=${JOB_SLOT_POLL:-30}
case "$MAX_JOBS" in ''|*[!0-9]*) MAX_JOBS=2 ;; esac
# Rootless podman can only apply --cpus/--memory when the user slice has
# the cpu and memory controllers delegated. Probe once and cache the
# answer; without them the gate below and BUILD_SLOTS still bound the load.
cgroup_caps_ok() {
  local marker="$UNIT_RESULTS/.cgroup-caps"
  case "$CONTAINER_CAPS" in
    off) return 1 ;;
    on) return 0 ;;
  esac
  if [ -r "$marker" ]; then
    [ "$(cat "$marker")" = 1 ]
    return
  fi
  if podman run --rm --cpus 1 --memory 64m --memory-swap 64m \
       --entrypoint /bin/true localhost/test-enabler:latest >/dev/null 2>&1; then
    echo 1 >"$marker"; return 0
  fi
  echo 0 >"$marker"; return 1
}
LIMIT_ARGS=()
if [ -n "$CONTAINER_CPUS$CONTAINER_MEMORY" ]; then
  if cgroup_caps_ok; then
    if [ -n "$CONTAINER_CPUS" ]; then LIMIT_ARGS+=(--cpus "$CONTAINER_CPUS"); fi
    if [ -n "$CONTAINER_MEMORY" ]; then
      LIMIT_ARGS+=(--memory "$CONTAINER_MEMORY" \
        --memory-swap "${CONTAINER_MEMORY_SWAP:-$CONTAINER_MEMORY}")
    fi
  else
    echo "run.sh: cgroup cpu/memory caps not available here (controllers not delegated to the user slice); relying on MAX_JOBS and BUILD_SLOTS. See README; after delegating controllers delete $UNIT_RESULTS/.cgroup-caps and rerun. CONTAINER_CAPS=off silences this." >&2
  fi
fi
# The slot files live in the unit results directory so both modes share
# one cap (like the build slots).
JOB_DIR="$UNIT_RESULTS/.job-slots"
mkdir -p "$JOB_DIR"
# The integration mode has its own cap (MAX_PRS, default 5): its containers
# mostly wait for reviewers, so they do not take a build job slot.
if [ "$ENABLER_MODE" = integration ]; then
  MAX_JOBS=${MAX_PRS:-5}
  JOB_RE='^ti-'
  WALL_HOURS=${WALL_HOURS:-720}
else
  JOB_RE='^(te|tf)-'
fi
running_jobs() {
  podman ps --filter "label=test-enabler=1" --format '{{.Names}}' 2>/dev/null \
    | grep -cE "$JOB_RE" || true
}
for pkg in "$@"; do
  name=$(cname "$pkg")
  vol=$(vname "$pkg")
  other=$(other_cname "$pkg")
  if [ "${ALLOW_CROSS_MODE:-0}" != 1 ] &&
     [ "$(podman inspect -f '{{.State.Running}}' "$other" 2>/dev/null)" = true ]; then
    echo "$name: not started, $other (the other mode) is running on $pkg" >&2
    continue
  fi
  # Record who will review this package before the job starts. Best effort:
  # the OBS API can be slow, so bound it and never block the run on it.
  mkdir -p "$RESULTS/$pkg"
  if [ "$ENABLER_MODE" != integration ]; then
    timeout 30 "$here/host/reviewers.py" "$pkg" \
      >"$RESULTS/$pkg/reviewers.txt" 2>/dev/null || true
  fi
  mode_mounts "$pkg"
  # Host-wide job gate: wait until fewer than MAX_JOBS enabler containers
  # run, then start under the deploy lock so two run.sh invocations cannot
  # overshoot. The new container counts on the very next check.
  exec {deploy_fd}>"$JOB_DIR/.deploy.lock"
  flock "$deploy_fd"
  if [ "$MAX_JOBS" -gt 0 ]; then
    while [ "$(running_jobs)" -ge "$MAX_JOBS" ]; do
      echo "$name: waiting for a job slot ($(running_jobs)/$MAX_JOBS running)" >&2
      flock -u "$deploy_fd"
      sleep "$JOB_SLOT_POLL"
      flock "$deploy_fd"
    done
  fi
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
    -e PHASES="${PHASES:-$DEFAULT_PHASES}" -e TEMPLATE="${TEMPLATE:-0}" \
    -e LOCAL_BUILD_LIMIT="${LOCAL_BUILD_LIMIT:-12}" -e REVIEW_ROUNDS="${REVIEW_ROUNDS:-4}" \
    -e OBS_ROUNDS="${OBS_ROUNDS:-2}" -e WALL_HOURS="${WALL_HOURS:-24}" \
    -e BUILD_MEMORY="${BUILD_MEMORY:-6144}" -e BUILD_JOBS="${BUILD_JOBS:-3}" \
    -e BUILD_DISK_MB="${BUILD_DISK_MB:-20000}" -e KEEP_BUILD_ROOT="${KEEP_BUILD_ROOT:-0}" \
    -e COST_LIMIT_USD="${COST_LIMIT_USD:-0}" \
    -e RUNTIME_TEST_LIMIT="${RUNTIME_TEST_LIMIT:-8}" -e RUNTIME_GATE_ROUNDS="${RUNTIME_GATE_ROUNDS:-2}" \
    -e XDG_DATA_HOME=/work/.local/share \
    localhost/test-enabler:latest run "$pkg" >/dev/null; then
    flock -u "$deploy_fd"; exec {deploy_fd}>&-
    echo "$name: not started (already exists? podman rm $name to redeploy)" >&2
    continue
  fi
  flock -u "$deploy_fd"; exec {deploy_fd}>&-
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
