# Sourced by host scripts: loads enabler.conf and defines SECRET_ARGS.
#
# Every host script runs in one of two modes, chosen with --mode MODE
# anywhere before a "--" in its arguments (the option is removed from
# "$@"), or with ENABLER_MODE in the environment or enabler.conf:
#   unit        enable upstream unit tests in %check (default)
#   functional  ship upstream functional tests as <name>-tests subpackages
#   integration openQA-agnostic osado tests that run those subpackages
# Each mode has its own data directory, results directory, container and
# volume names, so the two never share records. See the README, "Modes".
here=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
_mode_flag=""
_args=()
while [ $# -gt 0 ]; do
  case $1 in
    --mode) _mode_flag=${2:-}; [ -n "$_mode_flag" ] || { echo "--mode needs unit, functional or integration" >&2; exit 2; }; shift 2 ;;
    --mode=*) _mode_flag=${1#--mode=}; shift ;;
    --) _args+=("$@"); break ;;
    *) _args+=("$1"); shift ;;
  esac
done
set -- "${_args[@]}"
unset _args
conf=${ENABLER_CONF:-$here/enabler.conf}
if [ ! -r "$conf" ]; then
  echo "missing $conf (copy enabler.conf.example and edit it)" >&2
  exit 64
fi
# Variables set in the environment win over enabler.conf for these.
_override=(SHADOW_REVIEWERS WORKER_MODEL REVIEWER_MODEL MODEL_LIMITS SHADOW_MAX_STEPS BUILD_WAIT_HOURS TARGET_GRACE_HOURS BUILD_CHURN_LIMIT BUILD_SLOTS KEEP_BUILD_ROOT ENABLER_MODE
           MAX_JOBS CONTAINER_CPUS CONTAINER_MEMORY CONTAINER_MEMORY_SWAP JOB_SLOT_POLL
           BUILD_MEMORY BUILD_JOBS CPUS MEMORY
           AUDIT_MODEL CURATOR_MODEL REPLY_POST AUTO_LEARN MAX_AUTO_LESSONS AUDIT_FIX AUDIT_CONFIRM
           ALLOW_BEDROCK_IN_CONTAINER
           GH_USER OSADO_REVIEWERS REVIEWERS_PER_PR REVIEWER_MAX_OPEN REVIEW_ROUNDS_MIN
           REVIEW_ROUNDS_MAX MAX_PRS INTEGRATION_DRY_RUN INTEGRATION_REPLY_POST HUMAN_APPROVALS
           EXTERNAL_REVIEW EXTERNAL_REVIEW_ROUNDS EXTERNAL_REVIEW_WAIT_HOURS OSADO_BASE
           OSADO_REVIEW_MODEL INTEGRATION_POLL_SECONDS OSADO_TRUSTED_LOGINS)
declare -A _env
for v in "${_override[@]}"; do [ -n "${!v+x}" ] && _env[$v]=${!v}; done
set -a
# shellcheck disable=SC1090
source "$conf"
for v in "${!_env[@]}"; do printf -v "$v" '%s' "${_env[$v]}"; done
set +a
: "${OBS_USER:?OBS_USER not set in $conf}" "${ENABLER_DATA:?ENABLER_DATA not set in $conf}"
: "${IBS_API:?IBS_API not set in $conf}" "${IBS_GITEA:?IBS_GITEA not set in $conf}"
: "${IBS_TEA_LOGIN:?IBS_TEA_LOGIN not set in $conf}"
OBS_TEA_LOGIN=${OBS_TEA_LOGIN:-opensuse}
# Deployment values every container gets.
ENV_ARGS=(-e OBS_USER="$OBS_USER" -e GIT_NAME="$GIT_NAME" -e GIT_EMAIL="$GIT_EMAIL"
          -e IBS_API="$IBS_API" -e IBS_GITEA="$IBS_GITEA" -e IBS_TEA_LOGIN="$IBS_TEA_LOGIN"
          -e OBS_TEA_LOGIN="$OBS_TEA_LOGIN" -e WORKER_MODEL="$WORKER_MODEL"
          -e REVIEWER_MODEL="$REVIEWER_MODEL" -e BUGZILLA_URL="${BUGZILLA_URL:-https://bugzilla.suse.com}"
          -e SHADOW_REVIEWERS="${SHADOW_REVIEWERS:-}" -e MODEL_LIMITS="${MODEL_LIMITS:-}"
          -e BUILD_WAIT_HOURS="${BUILD_WAIT_HOURS:-6}" -e TARGET_GRACE_HOURS="${TARGET_GRACE_HOURS:-3}"
          -e BUILD_CHURN_LIMIT="${BUILD_CHURN_LIMIT:-3}" -e BUILD_SLOTS="${BUILD_SLOTS:-1}"
          -e SHADOW_MAX_STEPS="${SHADOW_MAX_STEPS:-120}" -e REVIEWER_MAX_STEPS="${REVIEWER_MAX_STEPS:-200}"
          -e AWS_REGION="${AWS_REGION:-eu-central-1}"
          -e INTEGRATION_ADOPT="${INTEGRATION_ADOPT:-}"
          -e INTEGRATION_ADOPT_JOBS="${INTEGRATION_ADOPT_JOBS:-}"
          -e INTEGRATION_ADOPT_DRY="${INTEGRATION_ADOPT_DRY:-}"
          -e INTEGRATION_ADOPT_HANDLE_EXISTING="${INTEGRATION_ADOPT_HANDLE_EXISTING:-}")
# Models and switches of the tasks. AUDIT_MODEL is the external reviewer
# (self-review, audits): it runs on the host (host/extreview.py), never in
# a container. The container roles run on the container models.
AUDIT_MODEL=${AUDIT_MODEL:-amazon-bedrock/eu.anthropic.claude-opus-5-5}
CURATOR_MODEL=${CURATOR_MODEL:-$REVIEWER_MODEL}
export AUDIT_MODEL
ENV_ARGS+=(-e CURATOR_MODEL="$CURATOR_MODEL"
           -e REPLY_POST="${REPLY_POST:-0}" -e MAX_AUTO_LESSONS="${MAX_AUTO_LESSONS:-60}"
           -e TOKEN_LIMIT="${TOKEN_LIMIT:-0}")
# Bedrock credentials do not work reliably inside the containers; the
# container roles must use another provider (ALLOW_BEDROCK_IN_CONTAINER=1
# overrides).
WORKER_MODEL=${WORKER_MODEL:-helmcode/deepseek-v4-flash}
REVIEWER_MODEL=${REVIEWER_MODEL:-helmcode/deepseek-v4-flash}
SHADOW_REVIEWERS=${SHADOW_REVIEWERS:-}
for _m in "$WORKER_MODEL" "$REVIEWER_MODEL" "$CURATOR_MODEL" ${SHADOW_REVIEWERS//,/ }; do
  case $_m in amazon-bedrock/*)
    if [ "${ALLOW_BEDROCK_IN_CONTAINER:-0}" != 1 ]; then
      echo "container model $_m is a Bedrock model; use e.g. helmcode/deepseek-v4-flash" >&2
      echo "(Opus runs only in the external reviews on the host: AUDIT_MODEL)" >&2
      exit 2
    fi ;;
  esac
done
unset _m

# --- mode ---------------------------------------------------------------
ENABLER_MODE=${_mode_flag:-${ENABLER_MODE:-unit}}
# Tools of one mode only (the evidence job) set ENABLER_ONLY_MODE.
if [ -n "${ENABLER_ONLY_MODE:-}" ]; then
  if [ -n "$_mode_flag" ] && [ "$_mode_flag" != "$ENABLER_ONLY_MODE" ]; then
    echo "$(basename "$0") works in $ENABLER_ONLY_MODE mode only (got --mode $_mode_flag)" >&2
    exit 2
  fi
  ENABLER_MODE=$ENABLER_ONLY_MODE
fi
UNIT_DATA=$ENABLER_DATA
UNIT_RESULTS=$here/results
FUNCTIONAL_DATA=${ENABLER_DATA_FUNCTIONAL:-}
FUNCTIONAL_RESULTS=${ENABLER_RESULTS_FUNCTIONAL:-$here/results-functional}
INTEGRATION_DATA=${ENABLER_DATA_INTEGRATION:-}
INTEGRATION_RESULTS=${ENABLER_RESULTS_INTEGRATION:-$here/results-integration}
case $ENABLER_MODE in
  unit)
    data=$UNIT_DATA RESULTS=$UNIT_RESULTS OTHER_RESULTS=$FUNCTIONAL_RESULTS
    CPREFIX=te OTHER_CPREFIX=tf LIST=sle15_fix_order.csv
    MASTER_PROMPT=ENABLE_TESTS_PROMPT.md DEFAULT_PHASES=factory,sle ;;
  functional)
    : "${FUNCTIONAL_DATA:?ENABLER_DATA_FUNCTIONAL not set in $conf (the functional-test data directory)}"
    [ "$FUNCTIONAL_DATA" != "$UNIT_DATA" ] || { echo "ENABLER_DATA_FUNCTIONAL must differ from ENABLER_DATA" >&2; exit 2; }
    data=$FUNCTIONAL_DATA RESULTS=$FUNCTIONAL_RESULTS OTHER_RESULTS=$UNIT_RESULTS
    CPREFIX=tf OTHER_CPREFIX=te LIST=tests_fix_order.csv
    MASTER_PROMPT=ENABLE_INSTALLED_TESTS_PROMPT.md
    # Factory first; the SLE phase runs on request (PHASES=factory,sle).
    DEFAULT_PHASES=factory ;;
  integration)
    : "${INTEGRATION_DATA:?ENABLER_DATA_INTEGRATION not set in $conf (the integration data directory)}"
    for _d in "$UNIT_DATA" "$FUNCTIONAL_DATA"; do
      [ "$INTEGRATION_DATA" != "$_d" ] || { echo "ENABLER_DATA_INTEGRATION must differ from the other data directories" >&2; exit 2; }
    done
    data=$INTEGRATION_DATA RESULTS=$INTEGRATION_RESULTS OTHER_RESULTS=$FUNCTIONAL_RESULTS
    CPREFIX=ti OTHER_CPREFIX=tf LIST=integration_order.csv
    MASTER_PROMPT=INTEGRATION_PROMPT.md DEFAULT_PHASES=osado
    GH_USER=${GH_USER:-$OBS_USER}
    # Long-lived jobs: a PR waits for reviewers for days.
    ENV_ARGS+=(-e GH_USER="$GH_USER" -e OSADO_REVIEWERS="${OSADO_REVIEWERS:-}"
               -e REVIEWERS_PER_PR="${REVIEWERS_PER_PR:-3}" -e REVIEWER_MAX_OPEN="${REVIEWER_MAX_OPEN:-2}"
               -e REVIEW_ROUNDS_MIN="${REVIEW_ROUNDS_MIN:-5}" -e REVIEW_ROUNDS_MAX="${REVIEW_ROUNDS_MAX:-10}"
               -e HUMAN_APPROVALS="${HUMAN_APPROVALS:-2}" -e INTEGRATION_DRY_RUN="${INTEGRATION_DRY_RUN:-0}"
               -e VR_MAX_JOBS="${VR_MAX_JOBS:-10}" -e BOT_WAIT_HOURS="${BOT_WAIT_HOURS:-24}"
               -e HUMAN_WAIT_DAYS="${HUMAN_WAIT_DAYS:-4}"
               -e INTEGRATION_REPLY_POST="${INTEGRATION_REPLY_POST:-1}"
               -e EXTERNAL_REVIEW="${EXTERNAL_REVIEW:-1}" -e EXTERNAL_REVIEW_ROUNDS="${EXTERNAL_REVIEW_ROUNDS:-3}"
               -e EXTERNAL_REVIEW_WAIT_HOURS="${EXTERNAL_REVIEW_WAIT_HOURS:-24}"
               -e OSADO_BASE="${OSADO_BASE:-}"
               -e INTEGRATION_POLL_SECONDS="${INTEGRATION_POLL_SECONDS:-300}"
               -e OSADO_TRUSTED_LOGINS="${OSADO_TRUSTED_LOGINS-os-autoinst-review}") ;;
  *) echo "unknown mode '$ENABLER_MODE' (unit, functional or integration)" >&2; exit 2 ;;
esac
# Python helpers and sync-progress read these.
ENABLER_DATA=$data ENABLER_RESULTS=$RESULTS
export ENABLER_MODE ENABLER_DATA ENABLER_RESULTS
ENV_ARGS+=(-e ENABLER_MODE="$ENABLER_MODE")
# Container and work volume of a package in this mode (te-<pkg> is the
# unit name every earlier run used).
cname() { echo "$CPREFIX-${1//[^A-Za-z0-9_.-]/_}"; }
vname() { echo "$CPREFIX-work-${1//[^A-Za-z0-9_.-]/_}"; }
other_cname() { echo "$OTHER_CPREFIX-${1//[^A-Za-z0-9_.-]/_}"; }
# Mounts every package container of this mode gets: the host-wide build
# slots live in the unit results directory, so both modes share one cap;
# the other mode's record of the package is visible read only, so the
# orchestrator can wait for its open requests.
mode_mounts() {
  local pkg=$1
  MODE_ARGS=()
  if [ "$RESULTS" != "$UNIT_RESULTS" ]; then
    mkdir -p "$UNIT_RESULTS/.build-slots"
    MODE_ARGS+=(-v "$UNIT_RESULTS/.build-slots:/results/.build-slots")
  fi
  if [ -d "$OTHER_RESULTS/$pkg" ]; then
    MODE_ARGS+=(-v "$OTHER_RESULTS/$pkg:/other-mode/$pkg:ro")
  fi
}

SECRETS=(te_oscrc te_ssh_ibs te_ssh_ibs_gitea te_ssh_obs_gitea te_tea_config
         te_opencode_providers te_vertex_adc te_ibs_gitea_token te_bugzilla_key)
if [ "$ENABLER_MODE" = integration ]; then
  SECRETS+=(te_github_token te_openqa_client)
fi
SECRET_ARGS=()
for s in "${SECRETS[@]}"; do
  SECRET_ARGS+=(--secret "$s,mode=0400,uid=1000")
done

# Bedrock models read short-lived role credentials that host/aws-refresh.sh
# keeps current; a secret would be frozen at creation and expire in 1 h.
USES_BEDROCK=0
# TASK_MODELS: models a task script uses besides the worker and reviewer.
case "$WORKER_MODEL $REVIEWER_MODEL ${SHADOW_REVIEWERS:-} ${TASK_MODELS:-}" in
  *amazon-bedrock/*) USES_BEDROCK=1 ;;
esac
AWS_CREDS_DIR=${AWS_CREDS_DIR:-$HOME/.cache/test-enabler/aws}
if [ "$USES_BEDROCK" = 1 ]; then
  SECRET_ARGS+=(-v "$AWS_CREDS_DIR:/run/aws-bedrock:ro")
fi

# Launchers call this: a job outlives the 1 h credentials, so the refresher
# must be running, not just have run once.
require_aws_creds() {
  [ "$USES_BEDROCK" = 1 ] || return 0
  local f=$AWS_CREDS_DIR/creds.json lock=$AWS_CREDS_DIR/refresh.lock
  if [ ! -e "$lock" ] || flock -n "$lock" true 2>/dev/null; then
    echo "Bedrock model configured but host/aws-refresh.sh is not running." >&2
    echo "Start it: setsid nohup $here/host/aws-refresh.sh >/dev/null 2>&1 &" >&2
    return 1
  fi
  python3 - "$f" <<'PY' || return 1
import json, sys, datetime as dt
try:
    exp = dt.datetime.fromisoformat(json.load(open(sys.argv[1]))["Expiration"])
except Exception as e:
    sys.exit(f"{sys.argv[1]}: no usable credentials ({type(e).__name__}); see aws-refresh.log")
left = (exp - dt.datetime.now(dt.timezone.utc)).total_seconds()
if left < 300:
    sys.exit(f"Bedrock credentials expire in {int(left)} s; the refresher is failing "
             "(see aws-refresh.log; usually: bedrock login)")
PY
}

# A detached task container for one package (audit, respond): the claim is
# the container name; on exit its log is kept, the container and its work
# volume are removed and the learnings are curated.
#   start_task KIND PKG ARGS...   (KIND: a=audit revise, r=respond)
# TASK_AFTER: a command run on the host after the container exited.
start_task() {
  local kind=$1 pkg=$2; shift 2
  local name="$CPREFIX$kind-${pkg//[^A-Za-z0-9_.-]/_}" vol="$CPREFIX$kind-work-${pkg//[^A-Za-z0-9_.-]/_}"
  local main other
  main=$(cname "$pkg"); other=$(other_cname "$pkg")
  for c in "$main" "$other" "${CPREFIX}a-${pkg//[^A-Za-z0-9_.-]/_}" "${CPREFIX}r-${pkg//[^A-Za-z0-9_.-]/_}"; do
    if [ "$(podman inspect -f '{{.State.Running}}' "$c" 2>/dev/null)" = true ]; then
      echo "$name: not started, $c is running on $pkg" >&2
      return 1
    fi
  done
  podman rm "$name" >/dev/null 2>&1 || true
  mode_mounts "$pkg"
  podman run -d --name "$name" --label test-enabler=1 --label package="$pkg" \
    --label enabler-mode="$ENABLER_MODE" --label enabler-task="$kind" \
    --userns=keep-id:uid=1000,gid=1000 --device /dev/kvm \
    "${SECRET_ARGS[@]}" -v "$vol:/work" -v "$RESULTS:/results" -v "$data:/data:ro" \
    "${MODE_ARGS[@]}" "${ENV_ARGS[@]}" \
    -e SUBMIT_FACTORY="${SUBMIT_FACTORY:-1}" -e SUBMIT_SLE="${SUBMIT_SLE:-0}" \
    -e LOCAL_BUILD_LIMIT="${LOCAL_BUILD_LIMIT:-12}" -e REVIEW_ROUNDS="${REVIEW_ROUNDS:-4}" \
    -e OBS_ROUNDS="${OBS_ROUNDS:-2}" -e BUILD_MEMORY="${BUILD_MEMORY:-8192}" \
    -e BUILD_JOBS="${BUILD_JOBS:-4}" -e BUILD_DISK_MB="${BUILD_DISK_MB:-20000}" \
    -e RUNTIME_TEST_LIMIT="${RUNTIME_TEST_LIMIT:-8}" -e RUNTIME_GATE_ROUNDS="${RUNTIME_GATE_ROUNDS:-2}" \
    -e COST_LIMIT_USD="${COST_LIMIT_USD:-0}" -e XDG_DATA_HOME=/work/.local/share \
    localhost/test-enabler:latest run "$@" "$pkg" >/dev/null || return 1
  nohup bash -c "podman wait '$name' >/dev/null 2>&1
    podman logs '$name' > '$RESULTS/$pkg/task-$kind-\$(date +%Y%m%dT%H%M%S).log' 2>&1 || true
    podman rm '$name' >/dev/null 2>&1 || true
    podman volume rm '$vol' >/dev/null 2>&1 || true
    ${TASK_AFTER:-true}
    '$here/host/learn.sh' --mode '$ENABLER_MODE' '$pkg' || true" >> "$RESULTS/sync.log" 2>&1 &
  echo "started $name  (podman logs -f $name)"
}
