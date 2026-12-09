#!/bin/bash
# next-packages.sh N: the next N packages that have no row in progress.md
# and no results directory yet. Validated rows from sle15_fix_order.csv
# come first, ordered by priority_rank; rows with no matched bug from
# sle15_fix_order_zero.csv follow in their difficulty order:
#   STATUSES (default "valid") selects which validated rows count;
#   "weak_reference" rows (a Debian dh_auto_test default only) are not
#   picked unless asked for; already_enabled rows are never returned.
# Packages listed in $ENABLER_DATA/HOLD.txt are never returned (one name
# per line, # comments allowed).
# --mode functional reads tests_fix_order.csv (and tests_fix_order_zero.csv)
# from the functional data directory and skips its own results; rows
# without a list_status count as valid.
source "$(dirname "$0")/common.sh"
python3 - "${1:-5}" "$data" "$RESULTS" "${STATUSES:-valid}" "$LIST" <<'PY'
import csv, os, re, sys
n, data, res, statuses = int(sys.argv[1]), sys.argv[2], sys.argv[3], set(sys.argv[4].split())
LIST = sys.argv[5]
statuses.discard("already_enabled")
done = set(re.findall(r"^\|\s*([^|\s]+)\s*\|", open(f"{data}/progress.md").read(), re.M))
done |= set(os.listdir(res)) if os.path.isdir(res) else set()
hold_file = f"{data}/HOLD.txt"
if os.path.exists(hold_file):
    done |= {l.split("#")[0].strip() for l in open(hold_file)
             if l.split("#")[0].strip()}

primary = sorted(csv.DictReader(open(f"{data}/{LIST}")),
                 key=lambda r: int(r["priority_rank"]))
rows = [r for r in primary
        if r["package"] not in done and r.get("list_status", "valid") in statuses]

zero_file = f"{data}/{LIST[:-4]}_zero.csv"
if os.path.exists(zero_file):
    rows.extend(csv.DictReader(open(zero_file)))

seen = set()
out = []
for r in rows:
    p = r["package"]
    if p in done or p in seen:
        continue
    seen.add(p)
    out.append(p)
    if len(out) >= n:
        break
print(" ".join(out))
PY
