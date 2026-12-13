#!/bin/bash
# host/sync-tests-version.sh <project>/<tests-pkg> [--upstream PRJ/PKG] [--to V] [--apply] [--submit]
# Bump a standalone <name>-tests package to its upstream version. Dry run by default.
exec python3 "$(dirname "$0")/sync-tests-version.py" "$@"
