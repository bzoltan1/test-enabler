#!/bin/bash
# Owner tools of the integration mode: status, attention, merge, release,
# extreview and watch.
# See host/integration.py. Runs with your own gh login, never in a container.
set -euo pipefail
source "$(dirname "$0")/common.sh" --mode integration
export ENABLER_RESULTS GH_USER="${GH_USER:-$OBS_USER}" OSADO_REPO="${OSADO_REPO:-os-autoinst/os-autoinst-distri-opensuse}"
# extreview runs AUDIT_MODEL (Opus) through the host's opencode and the
# host AWS profile (EXTERNAL_AWS_PROFILE, default bedrock), like host/audit.sh.
exec python3 "$here/host/integration.py" "$@"
