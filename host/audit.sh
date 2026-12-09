#!/bin/bash
# External audit of submitted changes. The auditor model (AUDIT_MODEL,
# default Claude Opus 5.5 on Amazon Bedrock) runs on the host, read only,
# on a snapshot of the change record and of the live request
# (host/extreview.py). Serious findings are fixed in a container by the
# worker on the container models.
#   host/audit.sh [--mode M] --open        every open request or PR of the mode
#   host/audit.sh [--mode M] pkg...        the open requests of these packages
#   --force                                audit again although this request was audited
#   host/audit.sh [--mode M] --confirm PKG PHASE   (run on container exit)
# A blocker or major finding starts <te|tf>a-<pkg>: the worker revises the
# change, the reviewer and the gates check it, the request is superseded
# (OBS) or the PR branch updated (git); then the auditor confirms the fix.
# AUDIT_FIX=0: report only; AUDIT_CONFIRM=0: no confirmation round.
# Results in results[-functional]/<pkg>/auditN/; the external review cost is
# in the package's agent-logs (role auditor), see host/costs.py.
set -euo pipefail
force=0 all=0 confirm="" args=()
while [ $# -gt 0 ]; do
  case $1 in
    --force) force=1; shift ;;
    --open) all=1; shift ;;
    --confirm) confirm="$2 $3"; shift 3 ;;
    *) args+=("$1"); shift ;;
  esac
done
set -- "${args[@]}"
source "$(dirname "$0")/common.sh"
if [ -n "$confirm" ]; then
  set -- $confirm
  [ "${AUDIT_CONFIRM:-1}" = 1 ] || exit 0
  exec python3 "$here/host/extreview.py" --mode "$ENABLER_MODE" confirm "$1" --phase "$2"
fi
[ "$all" = 1 ] || [ $# -ge 1 ] || { echo "usage: $0 [--mode M] --open | pkg..." >&2; exit 2; }
[ "$all" = 1 ] && set --
items=$(python3 "$here/host/threads.py" --mode "$ENABLER_MODE" open "$@")
while IFS= read -r line; do
  [ -n "$line" ] || continue
  pkg=$(jq -r .package <<<"$line"); phase=$(jq -r .phase <<<"$line"); url=$(jq -r .url <<<"$line")
  seen=$RESULTS/$pkg/audited.txt
  if [ "$force" = 0 ] && [ -e "$seen" ] && grep -qxF "$url" "$seen"; then
    echo "$pkg: $url audited already (--force to repeat)"
    continue
  fi
  res=$(python3 "$here/host/extreview.py" --mode "$ENABLER_MODE" audit "$pkg" \
        --target "$phase" --url "$url" | tail -n 1)
  echo "$url" >> "$seen"
  echo "$pkg: $(jq -r '"\(.phase) verdict=\(.verdict) serious=\(.serious) outcome=\(.outcome) $\(.usd)"' <<<"$res")"
  serious=$(jq -r .serious <<<"$res"); aph=$(jq -r .phase <<<"$res")
  if [ "$serious" -gt 0 ] && [ "${AUDIT_FIX:-1}" = 1 ]; then
    TASK_AFTER="'$here/host/audit.sh' --mode '$ENABLER_MODE' --confirm '$pkg' '$aph' || true" \
      start_task a "$pkg" --task revise --phase "$aph" --target "$phase" --request "$url" \
      --findings "/results/$pkg/$aph/audit-1.json" || true
  fi
done <<<"$items"
