#!/bin/bash
# Keep the Bedrock role credentials for the containers current.
#   setsid nohup host/aws-refresh.sh >/dev/null 2>&1 &   (loop, one instance)
#   host/aws-refresh.sh --once                          (single refresh)
# Exports AWS_HOST_PROFILE's temporary credentials (1 h with role chaining)
# into $AWS_CREDS_DIR/creds.json, mounted read-only into the containers.
# The SSO token stays on the host. When the SSO session expires the
# export fails, the log says so, and `bedrock login` fixes it.
set -euo pipefail
source "$(dirname "$0")/common.sh"
profile=${AWS_HOST_PROFILE:-bedrock}
dir=$AWS_CREDS_DIR
log=$dir/aws-refresh.log
mkdir -p "$dir"
chmod 700 "$dir"

refresh() {
  local tmp err
  tmp=$(mktemp "$dir/.creds.XXXXXX")
  if err=$(aws configure export-credentials --profile "$profile" --format process 2>&1 >"$tmp"); then
    chmod 600 "$tmp"
    mv -f "$tmp" "$dir/creds.json"
    echo "$(date '+%F %T') refreshed, expires $(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["Expiration"])' "$dir/creds.json")"
  else
    rm -f "$tmp"
    echo "$(date '+%F %T') refresh failed (run: bedrock login): ${err:0:300}"
    return 1
  fi
}

if [ "${1:-}" = --once ]; then
  refresh
  exit
fi

exec 9>"$dir/refresh.lock"
flock -n 9 || { echo "aws-refresh already running" >&2; exit 0; }
# The CLI hands out cached credentials until shortly before they expire,
# so refresh often enough that the file never holds nearly expired ones.
while :; do
  refresh >>"$log" 2>&1 || true
  sleep "${AWS_REFRESH_SECONDS:-300}"
done
