#!/bin/bash
# Self-review of the system by the auditor model (AUDIT_MODEL, default
# Claude Opus 5.5 on Amazon Bedrock): the master prompts, the container
# rules, the human and automatic lessons, and the code.
#   host/self-review.sh [--scope prompt,lessons,infra] [--modes unit,functional]
# Read only. Writes results/_self-review/selfreview/<ts>/{report.md,findings.json,
# summary.json} and prints the cost, which host/costs.py also lists
# (package "_self-review").
set -euo pipefail
scope=prompt,lessons,infra modes=""
args=()
while [ $# -gt 0 ]; do
  case $1 in
    --scope) scope=$2; shift 2 ;;
    --modes) modes=$2; shift 2 ;;
    *) args+=("$1"); shift ;;
  esac
done
set -- "${args[@]}"
source "$(dirname "$0")/common.sh"
TASK_MODELS=$AUDIT_MODEL
case "$TASK_MODELS" in amazon-bedrock/*)
  USES_BEDROCK=1; SECRET_ARGS+=(-v "$AWS_CREDS_DIR:/run/aws-bedrock:ro"); require_aws_creds ;;
esac
[ -n "$modes" ] || { modes=unit; [ -n "$FUNCTIONAL_DATA" ] && modes=unit,functional; }
ts=$(date -u +%Y%m%dT%H%M%SZ)
R=$UNIT_RESULTS/_self-review/selfreview/$ts
snap=$R/snapshot
mkdir -p "$snap/repo" "$snap/stats"
# Tracked and new files only: no enabler.conf, results, skills or caches.
(cd "$here" && git ls-files -z --cached --others --exclude-standard | tar --null -T - -cf -) |
  tar -xf - -C "$snap/repo"
for m in ${modes//,/ }; do
  case $m in unit) d=$UNIT_DATA res=$UNIT_RESULTS list=sle15_fix_order.csv ;;
             functional) d=$FUNCTIONAL_DATA res=$FUNCTIONAL_RESULTS list=tests_fix_order.csv ;;
             *) echo "unknown mode $m" >&2; exit 2 ;; esac
  [ -n "$d" ] && [ -d "$d" ] || continue
  o=$snap/data-$m
  mkdir -p "$o"
  for f in "$d"/*_PROMPT.md "$d"/LESSONS*.md "$d"/*_learnings.md "$d"/LESSONS_AUTO.json \
           "$d"/LESSONS_AUTO_VETO.txt "$d"/RESPONDER_STANCE.md "$d"/HOLD.txt "$d"/README.md; do
    [ -e "$f" ] && cp "$f" "$o/"
  done
  [ -e "$d/$list" ] && head -n 40 "$d/$list" > "$o/$list.head"
  [ -e "$res/index.jsonl" ] && tail -n 300 "$res/index.jsonl" > "$snap/stats/index-$m.jsonl"
  [ -e "$res/index.jsonl" ] && python3 - "$res/index.jsonl" > "$snap/stats/outcomes-$m.txt" <<'PY'
import collections, json, sys
last = {}
for line in open(sys.argv[1]):
    try:
        r = json.loads(line)
    except ValueError:
        continue
    last[r.get("package")] = r.get("outcome")
for k, v in collections.Counter(last.values()).most_common():
    print(f"{v:5} {k}")
PY
  for f in REVIEW_REPORT.md REQUESTS.md LEARNINGS_INBOX.md _curator/PROMPT_ISSUES.md; do
    [ -e "$res/$f" ] && cp "$res/$f" "$snap/stats/$m-$(basename "$f")"
  done
done
name="tsr-$ts"
echo "self-review $ts: scope=$scope modes=$modes model=$AUDIT_MODEL"
podman run --rm --name "$name" --label test-enabler=1 --label enabler-task=selfreview \
  --userns=keep-id:uid=1000,gid=1000 "${SECRET_ARGS[@]}" \
  -v "$UNIT_RESULTS:/results" "${ENV_ARGS[@]}" -e ENABLER_MODE=unit \
  -e XDG_DATA_HOME=/tmp/xdg -e TASK_WALL_HOURS=3 \
  localhost/test-enabler:latest run --task self-review --ts "$ts" --scope "$scope" 2>&1 |
  tail -n 3
echo "report:   $R/report.md"
echo "findings: $R/findings.json"
