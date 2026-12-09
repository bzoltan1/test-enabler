#!/bin/bash
# Answer maintainers on the agents' requests and PRs.
#   host/respond.sh [--mode M] [pkg...]        start a responder for every request
#                                              with maintainer input newer than the
#                                              last response
#   host/respond.sh [--mode M] --list          what is waiting: new input and drafts
#   host/respond.sh [--mode M] --post PKG      post the approved reply draft of the
#                                              newest round, as you (shows it first)
# The responder classifies every comment (technical change, technical
# question, non-technical concern, policy decline), applies technical
# requests without arguing (revise: gates, review, builds, supersede or
# PR update), and drafts a short reply that the reviewer checks against
# the thread and $ENABLER_DATA/RESPONDER_STANCE.md. Replies are posted
# only with REPLY_POST=1 or with --post; agents never post themselves.
set -euo pipefail
cmd=start pkg_post="" args=()
while [ $# -gt 0 ]; do
  case $1 in
    --list) cmd=list; shift ;;
    --post) cmd=post; pkg_post=${2:?--post needs a package}; shift 2 ;;
    *) args+=("$1"); shift ;;
  esac
done
set -- "${args[@]}"
source "$(dirname "$0")/common.sh"

if [ "$cmd" = post ]; then
  plan=$(ls -d "$RESULTS/$pkg_post"/respond*/reply_plan.json 2>/dev/null | sort -V | tail -1)
  [ -n "$plan" ] || { echo "$pkg_post: no reply draft" >&2; exit 1; }
  exec python3 "$here/host/respond_post.py" "$plan"
fi

if [ "$cmd" = list ]; then
  for p in "$RESULTS"/*/respond*/reply_plan.json; do
    [ -e "$p" ] || continue
    jq -r --arg p "$p" '"DRAFT   \($p | split("/")[-3]) \(.url) approved=\(.approved) posted=\(.posted)"' "$p"
  done
  for h in "$RESULTS"/*/respond*/human_needed.md; do
    [ -e "$h" ] && echo "HUMAN   $(basename "$(dirname "$(dirname "$h")")") $h"
  done
  echo "ACTION items (the responder takes the comment ones; build failures are for you):"
  python3 "$here/host/threads.py" --mode "$ENABLER_MODE" open "$@" |
    jq -r 'select(.verdict == "ACTION") |
      ((if ((.why | startswith("comment by")) or (.why | startswith("changes requested")) or
            (.why | startswith("declined"))) and (.why | test("_bot|autogits") | not)
        then "comment" else "build  " end) + " " + .package + "  " + .url)'
  exit 0
fi

require_aws_creds
python3 "$here/host/threads.py" --mode "$ENABLER_MODE" inbox "$@" |
while IFS= read -r line; do
  pkg=$(jq -r .package <<<"$line"); thread=$(jq -r .thread <<<"$line")
  echo "$pkg: $(jq -r '"\(.new) new from \(.who | join(", ")) on \(.url)"' <<<"$line")"
  start_task r "$pkg" --task respond --thread "/results${thread#"$RESULTS"}" || true
done
