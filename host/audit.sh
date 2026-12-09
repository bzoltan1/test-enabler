#!/bin/bash
# Second-opinion audit of submitted changes by the auditor model
# (AUDIT_MODEL, default Claude Opus 5.5 on Amazon Bedrock).
#   host/audit.sh [--mode M] --open        every open request or PR of the mode
#   host/audit.sh [--mode M] pkg...        the open requests of these packages
#   --force                                audit again although this request was audited
# A blocker or major finding goes back to the worker: it revises the
# change, the reviewer and the gates check it, the request is superseded
# (OBS) or the PR branch updated (git), and the auditor confirms the fix
# (AUDIT_FIX=0: report only; AUDIT_CONFIRM=0: no confirmation round).
# One container per package (<te|tf>a-<pkg>); results in
# results[-functional]/<pkg>/auditN/, cost in the package's cost.json.
set -euo pipefail
force=0 all=0 args=()
for a in "$@"; do
  case $a in --force) force=1 ;; --open) all=1 ;; *) args+=("$a") ;; esac
done
set -- "${args[@]}"
source "$(dirname "$0")/common.sh"
TASK_MODELS=$AUDIT_MODEL
case "$TASK_MODELS" in amazon-bedrock/*)
  USES_BEDROCK=1; SECRET_ARGS+=(-v "$AWS_CREDS_DIR:/run/aws-bedrock:ro"); require_aws_creds ;;
esac
[ "$all" = 1 ] || [ $# -ge 1 ] || { echo "usage: $0 [--mode M] --open | pkg..." >&2; exit 2; }
[ "$all" = 1 ] && set --
python3 "$here/host/threads.py" --mode "$ENABLER_MODE" open "$@" |
while IFS= read -r line; do
  pkg=$(jq -r .package <<<"$line"); phase=$(jq -r .phase <<<"$line"); url=$(jq -r .url <<<"$line")
  seen=$RESULTS/$pkg/audited.txt
  if [ "$force" = 0 ] && [ -e "$seen" ] && grep -qxF "$url" "$seen"; then
    echo "$pkg: $url audited already (--force to repeat)"
    continue
  fi
  if start_task a "$pkg" --task audit --target "$phase" --request "$url"; then
    echo "$url" >> "$seen"
  fi
done
