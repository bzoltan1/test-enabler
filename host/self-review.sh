#!/bin/bash
# Self-review of the system by the external reviewer (AUDIT_MODEL, default
# Claude Opus 5.5 on Amazon Bedrock), on this host and read only: the
# master prompts, the container rules, the human and automatic lessons,
# and the code.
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
export UNIT_RESULTS
[ -n "$modes" ] || { modes=unit; [ -n "$FUNCTIONAL_DATA" ] && modes=unit,functional; }
ts=$(date -u +%Y%m%dT%H%M%SZ)
R=$UNIT_RESULTS/_self-review/selfreview/$ts
snap=$R/snapshot
mkdir -p "$snap/repo" "$snap/stats"
# The code only: tracked files, plus new files that are not committed yet
# in the code directories. Not enabler.conf, results, skills, caches or
# other work kept in the checkout. Tracked files deleted in the working
# tree are skipped.
code_dirs=(bin host guard agent data-example data-example-functional tests skills-src list-tools)
(cd "$here" && { git ls-files -z --cached
                 git ls-files -z --others --exclude-standard -- "${code_dirs[@]}"; } |
  while IFS= read -r -d '' f; do [ -f "$f" ] && printf '%s\0' "$f"; done |
  tar --null -T - -cf -) | tar -xf - -C "$snap/repo"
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
echo "self-review $ts: scope=$scope modes=$modes model=$AUDIT_MODEL (on this host)"
python3 "$here/host/extreview.py" selfreview --ts "$ts" --scope "$scope" | tail -n 1
echo "report:   $R/report.md"
echo "findings: $R/findings.json"
