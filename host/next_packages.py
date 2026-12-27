#!/usr/bin/python3
"""The next N packages without a result: host/next-packages.sh N.

Sees: progress.md rows, the results directory, HOLD.txt, the validated list
(STATUSES, default "valid") and its _zero.csv companion. Prints names.
"""
import csv
import os
import re
import sys

import enabler_mode  # noqa: E402

DATA = os.environ["ENABLER_DATA"]
RESULTS = os.environ.get("ENABLER_RESULTS") or enabler_mode.RES
LIST = os.environ.get("LIST", "sle15_fix_order.csv")
STATUSES = set(os.environ.get("STATUSES", "valid").split())
STATUSES.discard("already_enabled")
# Integration mode: only list rows whose pattern fits the template today
# (PATTERNS="contract contract_nopass gdtr" widens it once the helper can).
PATTERNS = set(os.environ.get("PATTERNS", "contract" if enabler_mode.MODE == "integration"
                              else "").split())


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    done = set(re.findall(r"^\|\s*([^|\s]+)\s*\|", open(f"{DATA}/progress.md").read(), re.M))
    if os.path.isdir(RESULTS):
        done |= set(os.listdir(RESULTS))
    hold = f"{DATA}/HOLD.txt"
    if os.path.exists(hold):
        done |= {l.split("#")[0].strip() for l in open(hold) if l.split("#")[0].strip()}
    primary = sorted(csv.DictReader(open(f"{DATA}/{LIST}")), key=lambda r: int(r["priority_rank"]))
    rows = [r for r in primary
            if r["package"] not in done and r.get("list_status", "valid") in STATUSES
            and (not PATTERNS or r.get("pattern", "") in PATTERNS)]
    zero = f"{DATA}/{LIST[:-4]}_zero.csv"
    if os.path.exists(zero):
        rows.extend(csv.DictReader(open(zero)))
    seen, out = set(), []
    for r in rows:
        p = r["package"]
        if p in done or p in seen:
            continue
        seen.add(p)
        out.append(p)
        if len(out) >= n:
            break
    print(" ".join(out))


if __name__ == "__main__":
    main()
