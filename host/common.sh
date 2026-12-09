# Sourced by host scripts: loads enabler.conf and defines SECRET_ARGS.
here=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
conf=${ENABLER_CONF:-$here/enabler.conf}
if [ ! -r "$conf" ]; then
  echo "missing $conf (copy enabler.conf.example and edit it)" >&2
  exit 64
fi
# Variables set in the environment win over enabler.conf for these.
_override=(SHADOW_REVIEWERS WORKER_MODEL REVIEWER_MODEL MODEL_LIMITS SHADOW_MAX_STEPS BUILD_WAIT_HOURS TARGET_GRACE_HOURS BUILD_CHURN_LIMIT BUILD_SLOTS KEEP_BUILD_ROOT)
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
          -e BUILD_CHURN_LIMIT="${BUILD_CHURN_LIMIT:-3}" -e BUILD_SLOTS="${BUILD_SLOTS:-2}"
          -e SHADOW_MAX_STEPS="${SHADOW_MAX_STEPS:-120}" -e REVIEWER_MAX_STEPS="${REVIEWER_MAX_STEPS:-200}"
          -e AWS_REGION="${AWS_REGION:-eu-central-1}")
data=$ENABLER_DATA

SECRETS=(te_oscrc te_ssh_ibs te_ssh_ibs_gitea te_ssh_obs_gitea te_tea_config
         te_opencode_providers te_vertex_adc te_ibs_gitea_token te_bugzilla_key)
SECRET_ARGS=()
for s in "${SECRETS[@]}"; do
  SECRET_ARGS+=(--secret "$s,mode=0400,uid=1000")
done

# Bedrock models read short-lived role credentials that host/aws-refresh.sh
# keeps current; a secret would be frozen at creation and expire in 1 h.
USES_BEDROCK=0
case "$WORKER_MODEL $REVIEWER_MODEL ${SHADOW_REVIEWERS:-}" in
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
