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
  exec python3 - "$plan" "$ENABLER_MODE" <<'PY'
import json, os, re, subprocess, sys, datetime as dt
plan_path = sys.argv[1]
plan = json.load(open(plan_path))
if plan.get("posted"):
    sys.exit(f"already posted: {plan_path}")
if not plan.get("approved"):
    print("WARNING: the reply review did not approve this draft.")
text = open(plan["file"]).read().strip()
print(f"--- reply to {plan['url']}" + (f" (in reply to comment {plan['parent']})" if plan.get("parent") else ""))
print(text)
print("---")
url = plan["url"]
m = re.search(r"https?://([^/\s]+)/request/show/(\d+)", url)
if m:
    api = "https://api.opensuse.org" if "opensuse.org" in m.group(1) else os.environ["IBS_API"]
    cmd = ["osc", "-A", api, "comment", "create", "-c", text]
    if plan.get("parent"):
        cmd += ["-p", str(plan["parent"])]
    cmd += ["request", m.group(2)]
else:
    host, owner, repo, n = re.search(r"https?://([^/\s]+)/([^/\s]+)/([^/\s]+)/pulls/(\d+)", url).groups()
    login = os.environ.get("OBS_TEA_LOGIN", "opensuse") if host == "src.opensuse.org" \
        else os.environ["IBS_TEA_LOGIN"]
    cmd = ["git-obs", "-G", login, "pr", "comment", "-m", text, f"{owner}/{repo}#{n}"]
x = subprocess.run(cmd, capture_output=True, text=True)
print((x.stdout + x.stderr).strip()[-400:])
if x.returncode == 0:
    plan.update(posted=True, posted_by="person", posted_at=dt.datetime.now(dt.timezone.utc).isoformat())
    json.dump(plan, open(plan_path, "w"), indent=1)
    json.dump({"url": url, "when": plan["posted_at"], "text": text},
              open(os.path.join(os.path.dirname(plan_path), "posted.json"), "w"), indent=1)
    print("posted")
sys.exit(x.returncode)
PY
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
  python3 - "$here" "$ENABLER_MODE" "$@" <<'PY'
import json, subprocess, sys
here, mode, pkgs = sys.argv[1], sys.argv[2], sys.argv[3:]
# "open" only: listing must not write inbox files.
out = subprocess.run([sys.executable, f"{here}/host/threads.py", "--mode", mode, "open", *pkgs],
                     capture_output=True, text=True).stdout
for line in out.splitlines():
    r = json.loads(line)
    if r.get("verdict") == "ACTION":
        kind = "comment" if r["why"].startswith(("comment by", "changes requested", "declined")) \
            and "_bot" not in r["why"] and "autogits" not in r["why"] else "build  "
        print(f"  {kind} {r['package']:22} {r['url']}  {r['why'][:90]}")
PY
  exit 0
fi

require_aws_creds
python3 "$here/host/threads.py" --mode "$ENABLER_MODE" inbox "$@" |
while IFS= read -r line; do
  pkg=$(jq -r .package <<<"$line"); thread=$(jq -r .thread <<<"$line")
  echo "$pkg: $(jq -r '"\(.new) new from \(.who | join(", ")) on \(.url)"' <<<"$line")"
  start_task r "$pkg" --task respond --thread "/results${thread#"$RESULTS"}" || true
done
