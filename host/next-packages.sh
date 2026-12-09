#!/bin/bash
# next-packages.sh N: the next N packages that have no row in progress.md
# and no results directory yet. Validated rows from the list come first, by
# priority_rank; a <list>_zero.csv companion follows in file order:
#   STATUSES (default "valid") selects the validated rows; already_enabled
#   is never returned. Packages in HOLD.txt are never returned.
# --mode functional reads tests_fix_order.csv from the functional data dir.
source "$(dirname "$0")/common.sh"
LIST=$LIST STATUSES="${STATUSES:-valid}" exec python3 "$here/host/next_packages.py" "${1:-5}"
