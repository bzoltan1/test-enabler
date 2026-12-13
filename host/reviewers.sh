#!/bin/bash
# host/reviewers.sh <package>... : who will review a submit request for a package.
exec python3 "$(dirname "$0")/reviewers.py" "$@"
