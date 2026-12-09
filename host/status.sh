#!/bin/bash
# Overview of all enabler containers and their recorded state.
# --mode functional shows the functional-test runs (tf-* containers);
# ENABLER_MODE in the environment or enabler.conf does the same.
source "$(dirname "$0")/common.sh"
"$here/host/sync-progress.sh" --mode "$ENABLER_MODE" >/dev/null
exec python3 "$here/host/status.py"
