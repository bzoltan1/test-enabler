#!/usr/bin/python3
"""Owner tools of the integration mode (host side, your own gh login).

  host/integration.sh status            open PRs, their step and what is missing
  host/integration.sh attention [N]     the last N lines of ATTENTION.md
  host/integration.sh merge PKG         re-check on GitHub, confirm, merge
  host/integration.sh release PKG       free the reviewers assigned to PKG
  host/integration.sh extreview [--watch]
                                        run the external (Opus) reviews the jobs
                                        requested; --watch keeps polling

The containers never merge. `merge` checks the same conditions the
container checked (two human approvals and the osado AI reviewer on the
current head, CI green, not a draft, no WIP) against GitHub right now,
shows them, and merges only after you type yes.
"""
import glob
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "host"))
import enabler_mode  # noqa: E402

os.environ["ENABLER_MODE"] = "integration"
os.environ.setdefault("OBS_USER", os.environ.get("GH_USER", "owner"))
sys.path.insert(0, os.path.join(HERE, "bin"))
import integrate as I  # noqa: E402

RES = os.environ.get("ENABLER_RESULTS") or enabler_mode.RES


def gh(*a, check=True):
    r = subprocess.run(["gh", *a], capture_output=True, text=True)
    if check and r.returncode != 0:
        sys.exit(f"gh {' '.join(a[:3])} failed: {r.stderr.strip()[-400:]}")
    return r.stdout


def api_list(path):
    out, page = [], 1
    while True:
        chunk = json.loads(gh("api", f"{path}?per_page=100&page={page}") or "[]")
        out += chunk
        if len(chunk) < 100:
            return out
        page += 1


def states():
    for f in sorted(glob.glob(f"{RES}/*/state.json")):
        pkg = os.path.basename(os.path.dirname(f))
        if pkg.startswith("_"):
            continue
        try:
            s = json.load(open(f))
        except ValueError:
            continue
        yield pkg, s, (s.get("phases") or {}).get(I.PH, {})


def status():
    rows = [("package", "PR", "step", "rounds", "VR", "respond", "outcome / missing")]
    for pkg, s, p in states():
        steps = p.get("steps_done") or []
        miss = "; ".join((p.get("readiness") or {}).get("missing") or [])
        rows.append((pkg, (p.get("pr") or {}).get("url", "-").split("/")[-1],
                     steps[-1] if steps else "-", str(p.get("review_round", 0)),
                     str(p.get("vr_runs", 0)), str(p.get("respond_round", 0)),
                     s.get("outcome") or ("READY TO MERGE" if os.path.exists(
                         f"{RES}/{pkg}/READY_TO_MERGE") else miss or p.get("status", "-"))))
    w = [max(len(r[i]) for r in rows) for i in range(len(rows[0]) - 1)]
    for r in rows:
        print("  ".join(c.ljust(w[i]) for i, c in enumerate(r[:-1])) + "  " + r[-1])


def merge(pkg):
    s = json.load(open(f"{RES}/{pkg}/state.json"))
    p = s["phases"][I.PH]
    n = p["pr"]["number"]
    repo = I.UPSTREAM
    pr = json.loads(gh("api", f"repos/{repo}/pulls/{n}"))
    reviews = api_list(f"repos/{repo}/pulls/{n}/reviews")
    checks = json.loads(gh("pr", "checks", str(n), "--repo", repo, "--json",
                           "name,state,bucket", check=False) or "[]")
    ready, approvers, missing = I.merge_readiness(pr, reviews, checks)
    print(f"{pr['html_url']}\n  {pr['title']}\n  head {pr['head']['sha'][:10]}, "
          f"approved by {', '.join(approvers) or 'nobody'}")
    if not ready:
        sys.exit("not ready: " + "; ".join(missing))
    settings = json.loads(gh("api", f"repos/{repo}"))
    method = "--rebase" if settings.get("allow_rebase_merge") else "--squash"
    if input(f"merge with gh pr merge {method}? type yes: ").strip() != "yes":
        sys.exit("not merged")
    gh("pr", "merge", str(n), "--repo", repo, method, "--match-head-commit", pr["head"]["sha"])
    print("merged; the container records it and learns from the run at its next poll")


def release(pkg):
    path = f"{RES}/.osado-reviewers.json"
    reg = json.load(open(path)) if os.path.exists(path) else {}
    print(f"released {reg.pop(pkg, [])}")
    json.dump(reg, open(path, "w"), indent=1)


def pending_reviews():
    for req in sorted(glob.glob(f"{RES}/*/osado/extreview-request-*.json")):
        n = req.rsplit("-", 1)[1].removesuffix(".json")
        out = os.path.join(os.path.dirname(req), f"extreview-{n}.json")
        if not os.path.exists(out):
            yield req.split("/")[-3], n


def extreview(watch):
    import fcntl
    import time
    lock = open(f"{RES}/.extreview.lock", "a")
    fcntl.flock(lock, fcntl.LOCK_EX)          # one watcher, one review at a time
    while True:
        for pkg, n in list(pending_reviews()):
            print(f"external review {pkg} round {n}", flush=True)
            subprocess.run([sys.executable, os.path.join(HERE, "host", "extreview.py"),
                            "--mode", "integration", "osado", pkg, "--round", n])
        if not watch:
            return
        time.sleep(int(os.environ.get("EXTREVIEW_POLL", 120)))


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "status":
        status()
    elif cmd == "attention":
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 30
        try:
            print("".join(open(f"{RES}/ATTENTION.md").readlines()[-n:]), end="")
        except OSError:
            print("nothing needs you")
    elif cmd == "merge" and len(sys.argv) > 2:
        merge(sys.argv[2])
    elif cmd == "extreview":
        extreview("--watch" in sys.argv[2:])
    elif cmd == "release" and len(sys.argv) > 2:
        release(sys.argv[2])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
