#!/bin/bash
# Overview of all enabler containers and their recorded state.
# "blocked" is shown as needs_human when a human or maintainer decision is the
# reason, otherwise as waiting. ready_for_human_review is shown as needs_review.
# Done time comes from state.json, falling back to the container exit time.
# --mode functional shows the functional-test runs (tf-* containers).
source "$(dirname "$0")/common.sh"
"$here/host/sync-progress.sh" --mode "$ENABLER_MODE" >/dev/null
python3 - "$RESULTS" "$ENABLER_MODE" "$CPREFIX" <<'PY'
import glob
import json
import os
import subprocess
import sys
from datetime import datetime, timezone

results, mode, prefix = sys.argv[1], sys.argv[2], sys.argv[3] + "-"
now = datetime.now(timezone.utc)

HUMAN = (
    "human", "maintainer", "approval", "decision", "tracking reference",
    "bugzilla", "gate", "review",
)

SHORT = {
    "ready_for_human_review": "needs_review",
    "limit_review_rounds": "review_limit",
    "submitted_manual": "manual",
}


def parse_ts(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def label(outcome, reason):
    if outcome == "blocked":
        text = (reason or "").lower()
        return "needs_human" if any(k in text for k in HUMAN) else "waiting"
    return SHORT.get(outcome, outcome or "-")


containers = {}
try:
    raw = subprocess.run(
        ["podman", "ps", "-a", "--filter", "label=test-enabler=1",
         "--format", "json"],
        capture_output=True, text=True, timeout=30,
    ).stdout
    for c in json.loads(raw or "[]"):
        # Containers from before the modes have no enabler-mode label: unit.
        if (c.get("Labels") or {}).get("enabler-mode", "unit") != mode:
            continue
        pkg = (c.get("Labels") or {}).get("package")
        if not pkg:
            names = c.get("Names") or []
            pkg = names[0][3:] if names and names[0].startswith(prefix) else None
        if pkg:
            containers[pkg] = c
except Exception:
    pass

rows = []
for path in glob.glob(os.path.join(results, "*", "state.json")):
    if os.path.basename(os.path.dirname(path)).startswith("_"):
        continue
    try:
        s = json.load(open(path))
    except Exception:
        continue
    pkg = s.get("package") or os.path.basename(os.path.dirname(path))
    ph = s.get("phases", {})
    done = parse_ts(s.get("finished"))
    c = containers.get(pkg, {})
    if done is None and c.get("State") == "exited" and c.get("ExitedAt"):
        done = datetime.fromtimestamp(c["ExitedAt"], tz=timezone.utc)

    def p(n):
        x = ph.get(n, {})
        raw = x.get("outcome") or x.get("status", "-")
        return (f"{n}:{label(raw, x.get('reason', ''))} "
                f"steps={','.join(x.get('steps_done', []))} "
                f"rev={x.get('review_round', 0)} obs={x.get('obs_round', 0)}")

    def fmt_dur(start, end):
        if not start:
            return "-"
        secs = max(0, int((end - start).total_seconds()))
        return f"{secs // 3600:02d}:{secs % 3600 // 60:02d}"

    started = parse_ts(s.get("started"))
    dur = fmt_dur(started, done or now)
    day = (done or started).astimezone().strftime("%Y-%m-%d") if (done or started) else "-"

    outcome = label(s.get("outcome", "running"), s.get("reason", ""))
    line = (f"{pkg:18} {outcome:15} {day} - {dur} "
            f"{p('factory')} | {p('sle')} | calls={s.get('agent_calls')}")
    rows.append((0 if done else 1, done or now, pkg, line))

rows.sort(key=lambda r: (r[0], r[1], r[2]))
running = False
for is_running, _, _, line in rows:
    if is_running and not running:
        print()
        running = True
    print(line)
PY
