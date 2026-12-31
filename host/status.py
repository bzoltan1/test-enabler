#!/usr/bin/python3
"""Overview of the enabler containers of this mode and their recorded state.

host/status.sh parses --mode, merges progress.md, then runs this. A run
counts as done when state.json has "finished", or the container exited.
A run whose state.json still says "running" but whose container is gone
or exited is shown as stopped/interrupted, not running: the recorded
phase is not the same as a live container. Task directories (_curator,
_self-review) are not packages and are skipped; host/costs.py still
prices them.
"""
import glob
import json
import os
import subprocess
from datetime import datetime, timezone

import enabler_mode  # noqa: E402  (strips --mode, picks the mode's results)

RESULTS = os.environ.get("ENABLER_RESULTS") or enabler_mode.RES
MODE = enabler_mode.MODE
PREFIX = {"unit": "te-", "functional": "tf-", "integration": "ti-"}[MODE]
HUMAN = ("human", "maintainer", "approval", "decision", "tracking reference",
         "bugzilla", "gate", "review")
SHORT = {"ready_for_human_review": "needs_review",
         "limit_review_rounds": "review_limit", "submitted_manual": "manual"}
ILABEL = {"prepare": "setup", "implement": "write test", "publish": "publish PR",
          "vr_initial": "verify VR", "review": "internal review",
          "vr_final": "final VR", "external_review": "external review",
          "ready": "mark ready"}


def integration_stage(x):
    """The step the integration run is in, or the one it died in."""
    st = x.get("stage")
    if not st:
        steps = x.get("steps_done") or []
        st = steps[-1] if steps else "prepare"
    if st == "await":
        return "awaiting review"
    lab = ILABEL.get(st, st)
    rnd = x.get("review_round") or 0
    if st in ("review", "vr_final", "external_review") and rnd:
        lab += f" r{rnd}"
    return lab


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
        if "run_installed_tests" in text or "osado_base" in text:
            return "needs_osado_base"   # relaunch stacked on the template PR
        return "needs_human" if any(k in text for k in HUMAN) else "blocked"
    return SHORT.get(outcome, outcome or "-")


def containers():
    try:
        raw = subprocess.run(
            ["podman", "ps", "-a", "--filter", "label=test-enabler=1",
             "--format", "json"], capture_output=True, text=True, timeout=30).stdout
        out = {}
        for c in json.loads(raw or "[]"):
            # Containers from before the modes have no enabler-mode label: unit.
            if (c.get("Labels") or {}).get("enabler-mode", "unit") != MODE:
                continue
            pkg = (c.get("Labels") or {}).get("package")
            if not pkg:
                names = c.get("Names") or []
                if names and names[0].startswith(PREFIX):
                    pkg = names[0][len(PREFIX):]
            if pkg:
                out[pkg] = c
        return out
    except Exception:
        return {}


REPO = os.environ.get("OSADO_REPO", "os-autoinst/os-autoinst-distri-opensuse")
BOT = os.environ.get("OSADO_BOT", "os-autoinst-review")
ME = os.environ.get("GH_USER") or os.environ.get("OBS_USER", "")
WANTED = int(os.environ.get("HUMAN_APPROVALS", 2))


def _gh_api(path):
    r = subprocess.run(["gh", "api", "-H", "Accept: application/vnd.github+json", path],
                       capture_output=True, text=True, timeout=60)
    return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else None


def _gh_list(path):
    out, page = [], 1
    sep = "&" if "?" in path else "?"
    while True:
        chunk = _gh_api(f"{path}{sep}per_page=100&page={page}")
        if not isinstance(chunk, list):
            return None
        out += chunk
        if len(chunk) < 100:
            return out
        page += 1


def compute_discussion(pr, reviews, inline, comments, handled, me=ME, bot=BOT,
                       wanted=WANTED):
    """(human comments, unhandled, approvals on the head) for one PR."""
    def human(login):
        return bool(login) and login != me and login != bot and not login.endswith("[bot]")

    items = [{"user": c.get("user"), "id": c.get("id")} for c in comments or []]
    items += [{"user": c.get("user"), "id": c.get("id")} for c in inline or []]
    items += [{"user": r.get("user"), "id": r.get("id")} for r in reviews or []
              if (r.get("body") or "").strip()]
    human_items = [i for i in items if human(((i.get("user") or {}).get("login") or ""))]
    lat = {}
    for r in sorted(reviews or [], key=lambda r: r.get("submitted_at") or ""):
        login = ((r.get("user") or {}).get("login") or "")
        if r.get("state") in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            lat[login] = {"state": r.get("state"),
                          "commit": r.get("commit_id") if "commit_id" in r else r.get("commit")}
    head = ((pr.get("head") or {}).get("sha") or "")
    approvals = len([a for a, v in lat.items()
                     if human(a) and v["state"] == "APPROVED" and v["commit"] == head])
    unhandled = 0
    for i in human_items:
        if f"comment-{i['id']}" in handled or f"inline-{i['id']}" in handled or \
                f"review-{i['id']}" in handled:
            continue
        unhandled += 1
    return len(human_items), unhandled, approvals


def discussion(pr_num, handled):
    try:
        pr = _gh_api(f"repos/{REPO}/pulls/{pr_num}") or {}
        reviews = _gh_list(f"repos/{REPO}/pulls/{pr_num}/reviews") or []
        inline = _gh_list(f"repos/{REPO}/pulls/{pr_num}/comments") or []
        comments = _gh_list(f"repos/{REPO}/issues/{pr_num}/comments") or []
        return compute_discussion(pr, reviews, inline, comments, set(handled or []))
    except Exception:
        return None


def rows_for(now, cs):
    rows = []
    for path in glob.glob(os.path.join(RESULTS, "*", "state.json")):
        if os.path.basename(os.path.dirname(path)).startswith("_"):
            continue
        try:
            s = json.load(open(path))
        except Exception:
            continue
        pkg = s.get("package") or os.path.basename(os.path.dirname(path))
        ph = s.get("phases", {})
        c = cs.get(pkg, {})
        # A live container is the only proof a run is actually running; a
        # stale "finished" from an earlier run must not hide a live rerun,
        # and a recorded "running" must not hide a dead container.
        alive = c.get("State") in ("running", "created", "paused")
        done = None if alive else parse_ts(s.get("finished"))
        if done is None and not alive and c.get("State") == "exited" and c.get("ExitedAt"):
            done = datetime.fromtimestamp(c["ExitedAt"], tz=timezone.utc)

        def phase(n):
            x = ph.get(n, {})
            status = x.get('outcome') or x.get('status', '-')
            if not alive and status == 'running':
                status = 'stopped'
            return (f"{n}:{label(status, x.get('reason', ''))} "
                    f"steps={','.join(x.get('steps_done', []))} "
                    f"rev={x.get('review_round', 0)} obs={x.get('obs_round', 0)}")

        def dur(start, end):
            if not start:
                return "-"
            secs = max(0, int((end - start).total_seconds()))
            return f"{secs // 3600:02d}:{secs % 3600 // 60:02d}"

        started = parse_ts(s.get("started"))
        rows.append({"running": 0 if done else 1, "alive": alive, "sort": done or now, "pkg": pkg,
                     "outcome": label("running" if alive else
                                      (s.get("outcome") or "stopped"), s.get("reason", "")),
                     "day": (done or started).astimezone().strftime("%Y-%m-%d")
                            if (done or started) else "-",
                     "dur": dur(started, done or now),
                     "factory": phase("factory"), "sle": phase("sle"),
                     "stage": integration_stage(ph.get("osado", {})),
                     "pr": (ph.get("osado", {}).get("pr") or {}).get("url") or "-",
                     "prno": (ph.get("osado", {}).get("pr") or {}).get("number"),
                     "handled": ph.get("osado", {}).get("handled") or [],
                     "calls": s.get("agent_calls")})
    return rows


def main():
    now = datetime.now(timezone.utc)
    rows = rows_for(now, containers())
    if not rows:
        return
    # done first, then stopped/interrupted, then actually running.
    rows.sort(key=lambda r: (0 if not r["running"] else (1 if not r["alive"] else 2),
                             r["sort"], r["pkg"]))
    pw = max(len(r["pkg"]) for r in rows)
    ow = max(len(r["outcome"]) for r in rows)
    dw = max(len("age"), *(len(r["dur"]) for r in rows))
    integration = MODE == "integration"
    if integration:
        cache = {}
        for r in rows:
            n = r.get("prno")
            if not n:
                continue
            if n not in cache:
                cache[n] = discussion(n, r["handled"])
            d = cache[n]
            r["talk"] = "-" if not d else (f"{d[0]}" if not d[1] else f"{d[0]} ({d[1]} new)")
            r["appr"] = "-" if not d else f"{d[2]}/{WANTED}"
            r["pr"] = f"#{n}"
    if integration:
        sw = max(len("stage"), *(len(r["stage"]) for r in rows))
        prw = max(len("pr"), *(len(r["pr"]) for r in rows))
        tw = max(len("comments"), *(len(r.get("talk", "-")) for r in rows))
        aw = max(len("approvals"), *(len(r.get("appr", "-")) for r in rows))
        cw = max(len("calls"), *(len(f'calls={r["calls"]}') for r in rows))
        print(f'{"package":<{pw}}  {"outcome":<{ow}}  {"done":<10}  {"age":<{dw}}  '
              f'{"stage":<{sw}}  {"pr":<{prw}}  {"comments":<{tw}}  {"approvals":<{aw}}  '
              f'{"calls":<{cw}}')
        print(f'{"-" * pw}  {"-" * ow}  {"-" * 10}  {"-" * dw}  '
              f'{"-" * sw}  {"-" * prw}  {"-" * tw}  {"-" * aw}  {"-" * cw}')
    else:
        print(f'{"package":<{pw}}  {"outcome":<{ow}}  {"done":<10}  {"age":<{dw}}  '
              "factory phase | sle phase  calls")
        print(f'{"-" * pw}  {"-" * ow}  {"-" * 10}  {"-" * dw}  {"-" * 13}   {"-" * 9}  {"-" * 5}')
    last = None
    for r in rows:
        grp = "done" if not r["running"] else ("running" if r["alive"] else "stopped")
        if grp != last and grp != "done":
            print()
            print("running" if grp == "running"
                  else "stopped / interrupted (no running container)")
        last = grp
        if integration:
            print(f'{r["pkg"]:<{pw}}  {r["outcome"]:<{ow}}  {r["day"]:<10}  {r["dur"]:<{dw}}  '
                  f'{r["stage"]:<{sw}}  {r["pr"]:<{prw}}  {r.get("talk", "-"):<{tw}}  '
                  f'{r.get("appr", "-"):<{aw}}  {f"calls={r["calls"]}":<{cw}}')
        else:
            print(f'{r["pkg"]:<{pw}}  {r["outcome"]:<{ow}}  {r["day"]:<10}  {r["dur"]:<{dw}}  '
                  f'{r["factory"]} | {r["sle"]}  calls={r["calls"]}')


if __name__ == "__main__":
    try:
        main()
    except BrokenPipeError:      # `host/status.sh | head`
        pass
