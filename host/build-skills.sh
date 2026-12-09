#!/bin/bash
# Build skills/ for the image. With an external source configured
# (SKILLS_GIT or a SKILLS_SRC that has opensuse-packaging/) it is fetched
# and sanitized by host/sanitize-skills.py; otherwise the sanitized copies
# committed in skills-src/ are used (host/vendor-skills.py).
set -euo pipefail
source "$(dirname "$0")/common.sh"
src=${SKILLS_SRC:-}
if [ -z "${SKILLS_GIT:-}" ] && { [ -z "$src" ] || [ ! -d "$src/opensuse-packaging" ]; }; then
  exec python3 "$here/host/vendor-skills.py"
fi
exec python3 "$here/host/sanitize-skills.py"
