#!/bin/bash
# Curate what finished runs learned into the automatic lessons of a mode:
#   host/learn.sh [--mode M] [pkg...]    (no package: every run not curated yet,
#                                         LEARN_BATCH runs per curator call)
#   host/learned.py --mode M baseline    skip the backlog: start learning from now
# run.sh and the task scripts call it when a container exits. A curator
# model proposes lessons from results/<pkg>/learnings*.md, the review
# findings and the maintainer analyses; host/learned.py checks and merges
# the proposal into $ENABLER_DATA/LESSONS_AUTO.json and renders
# LESSONS_AUTO.md, which every later model call of the mode reads.
# AUTO_LEARN=0 turns it off. The cost goes to results/_curator/.
set -euo pipefail
source "$(dirname "$0")/common.sh"
[ "${AUTO_LEARN:-1}" = 1 ] || { echo "learn: AUTO_LEARN=0, skipped"; exit 0; }
TASK_MODELS=$CURATOR_MODEL
case "$TASK_MODELS" in amazon-bedrock/*)
  USES_BEDROCK=1; SECRET_ARGS+=(-v "$AWS_CREDS_DIR:/run/aws-bedrock:ro"); require_aws_creds ;;
esac
export UNIT_DATA FUNCTIONAL_DATA ENABLER_DATA_FUNCTIONAL=$FUNCTIONAL_DATA
mkdir -p "$RESULTS/_curator"
# One curation at a time per mode: the store is read, merged and written.
exec {lk}>"$RESULTS/_curator/.lock"
flock "$lk"
all=$(python3 "$here/host/learned.py" --mode "$ENABLER_MODE" pending "$@")
if [ -z "$all" ]; then
  echo "learn ($ENABLER_MODE): nothing new to curate"
  exit 0
fi
# A few runs per curator call, so one prompt holds all their material.
IFS=, read -ra queue <<<"$all"
batch=${LEARN_BATCH:-6}
for ((i = 0; i < ${#queue[@]}; i += batch)); do
pkgs=$(IFS=,; echo "${queue[*]:i:batch}")
echo "learn ($ENABLER_MODE): curating $pkgs"
out=$(podman run --rm --name "${CPREFIX}c-curate" --label test-enabler=1 --label enabler-task=c \
  --userns=keep-id:uid=1000,gid=1000 "${SECRET_ARGS[@]}" \
  -v "$RESULTS:/results" -v "$data:/data:ro" "${ENV_ARGS[@]}" \
  -e XDG_DATA_HOME=/tmp/xdg -e TASK_WALL_HOURS=1 \
  localhost/test-enabler:latest run --task curate --packages "$pkgs" 2>&1 | tee /dev/stderr | tail -n 5)
prop=$(printf '%s\n' "$out" | sed -n 's/^CURATE \(\/results\/[^ ]*proposal\.json\).*/\1/p' | tail -1)
[ -n "$prop" ] && [ -s "$RESULTS${prop#/results}" ] || { echo "learn: no proposal written" >&2; exit 1; }
python3 "$here/host/learned.py" --mode "$ENABLER_MODE" apply "$RESULTS${prop#/results}"
done
