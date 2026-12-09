#!/usr/bin/env python3
"""Open requests and PRs of a mode, with their full threads.

Used by host/audit.sh and host/respond.sh (not meant to be run by hand):

  host/threads.py --mode M open [pkg...]       JSON lines: open agent requests
  host/threads.py --mode M inbox [pkg...]      JSON lines: requests with maintainer
                                               input newer than the last response,
                                               the thread written to
                                               results/<pkg>/respond-inbox/<ts>.json

Only requests recorded in results/<pkg>/<phase>/report.json count: those
are the ones a task can revise. Hand-made requests listed only in
progress.md are left to a person.
"""
import datetime as dt
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import enabler_mode  # noqa: E402,F401  (strips --mode from sys.argv)
import importlib.util  # noqa: E402

spec = importlib.util.spec_from_file_location(
    "requests_tool", os.path.join(os.path.dirname(os.path.abspath(__file__)), "requests.py"))
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)
R.MAXTEXT = 20000
ME = R.ME
E = os.environ


def lookup(url):
    if "/request/show/" in url:
        return R.obs_request(url)
    if "/pulls/" in url:
        return R.gitea_pr(url)
    return None


OWNERS = {}


def obs_maintainers(target):
    """bugowner and maintainer userids of target 'project/package'."""
    prj, _, pkg = (target or "").partition("/")
    if not (prj and pkg):
        return set()
    if target in OWNERS:
        return OWNERS[target]
    out = set()
    for api in filter(None, ("https://api.opensuse.org", E.get("IBS_API"))):
        x = subprocess.run(["osc", "-A", api, "meta", "pkg", prj, pkg],
                           capture_output=True, text=True)
        if x.returncode == 0 and "<" in x.stdout:
            out |= set(re.findall(r'<person userid="([^"]+)" role="maintainer"', x.stdout))
            out |= set(re.findall(r'<bugowner[^>]*userid="([^"]+)"', x.stdout))
            break
    OWNERS[target] = out
    return out


def gitea_maintainers(url):
    m = re.search(r"https?://([^/\s]+)/([^/\s]+)/([^/\s]+)/pulls/", url)
    if not m:
        return set()
    host, owner, repo = m.groups()
    out = set()
    try:
        out |= {c["login"] for c in R.gitea(host, f"/repos/{owner}/{repo}/collaborators")}
    except Exception:
        pass
    try:
        pr = R.gitea(host, f"/repos/{owner}/{repo}/pulls/{m.group(4)}")
        out |= {u["login"] for u in pr.get("requested_reviewers") or []}
    except Exception:
        pass
    return out


def mark_maintainers(r):
    m = re.search(r"/request/show/", r.get("url") or "")
    who = obs_maintainers(r.get("target")) if m else gitea_maintainers(r.get("url"))
    r["maintainers"] = sorted(who)
    for it in r.get("new_input") or []:
        it["maintainer"] = (it.get("who") or it.get("by") or "") in who
    return r


def open_items(pkgs):
    for pkg, phase, url in R.collect(set(pkgs)):
        if phase not in ("factory", "sle"):
            continue
        try:
            r = lookup(url)
        except Exception as e:
            print(json.dumps({"package": pkg, "phase": phase, "url": url, "error": str(e)[:200]}),
                  file=sys.stderr)
            continue
        if not r or r.get("verdict") in ("LANDED", "CLOSED", "UNKNOWN"):
            continue
        # Follow a supersede chain to the newest request.
        if r.get("chain") and len(r["chain"]) > 1:
            url = url.rsplit("/", 1)[0] + "/" + r["chain"][-1]
        r.update(package=pkg, phase=phase, url=url)
        yield r


def human_input(r, since):
    """Maintainer comments and reviews newer than `since` (ISO text)."""
    new = []
    for c in r.get("comments") or []:
        if c.get("who") != ME and not R.BOTS.search(c.get("who") or "") and \
                (c.get("when") or "") > since:
            new.append({"source": "comment", **c})
    for v in r.get("reviews") or []:
        who = v.get("who") or v.get("by") or ""
        if who == ME or R.BOTS.search(who) or not (v.get("when") or "") > since:
            continue
        if v.get("state") in ("declined", "REQUEST_CHANGES", "COMMENT") or v.get("comment"):
            new.append({"source": "review", **v})
    if r.get("state") == "declined" and not any(x["source"] == "decline" for x in new):
        new.append({"source": "decline", "who": "?", "when": "", "text": r.get("why", "")})
    return new


def main():
    cmd, pkgs = sys.argv[1], sys.argv[2:]
    for r in open_items(pkgs):
        if cmd == "open":
            print(json.dumps({k: r.get(k) for k in ("package", "phase", "url", "verdict", "why")}))
            continue
        st_path = os.path.join(R.RES, r["package"], "respond-state.json")
        since = ""
        if os.path.exists(st_path):
            since = json.load(open(st_path)).get("handled_until") or ""
        # Our own last comment counts as handled too.
        mine = [c.get("when") or "" for c in r.get("comments") or [] if c.get("who") == ME]
        since = max([since] + mine)
        new = human_input(r, since)
        if not new:
            continue
        ts = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        d = os.path.join(R.RES, r["package"], "respond-inbox")
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, f"{ts}.json")
        thread = mark_maintainers(dict(r, handled_until=since, new_input=new, fetched=ts))
        with open(path, "w") as f:
            json.dump(thread, f, indent=1)
        print(json.dumps({"package": r["package"], "phase": r["phase"], "url": r["url"],
                          "new": len(new), "thread": path,
                          "who": sorted({x.get("who") or x.get("by") or "?" for x in new})}))


if __name__ == "__main__":
    main()
