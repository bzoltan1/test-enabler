#!/usr/bin/python3
"""Owner tools of the integration mode (host side, your own gh login).

  host/integration.sh status            open PRs, their step and what is missing
  host/integration.sh attention [N]     the last N lines of ATTENTION.md
  host/integration.sh merge PKG         re-check on GitHub, confirm, merge
  host/integration.sh release PKG       free the reviewers assigned to PKG
  host/integration.sh extreview [--watch]
                                        run the external review model on the
                                        reviews the jobs requested
  host/integration.sh watch [--once]
                                        keep a responder armed for the PRs in
                                        data-integration/WATCH.txt until each
                                        has the required human approvals

The containers never merge. `merge` checks the same conditions the
container checked (two human approvals and the osado AI reviewer on the
current head, CI green, not a draft, no WIP) against GitHub right now,
shows them, and merges only after you type yes.
"""
import fcntl
import glob
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "host"))
import enabler_mode  # noqa: E402

os.environ["ENABLER_MODE"] = "integration"
os.environ.setdefault("OBS_USER", os.environ.get("GH_USER", "owner"))
sys.path.insert(0, os.path.join(HERE, "bin"))
import integrate as I  # noqa: E402

RES = os.environ.get("ENABLER_RESULTS") or enabler_mode.RES
DATA = os.environ.get("ENABLER_DATA") or ""
WATCH = os.path.join(DATA, "WATCH.txt")
WATCH_POLL = int(os.environ.get("WATCH_POLL", 300))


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


def human_approvals(pr_num):
    """The PR, and the humans whose latest decisive review approved its head."""
    pr = json.loads(gh("api", f"repos/{I.UPSTREAM}/pulls/{pr_num}") or "{}")
    reviews = api_list(f"repos/{I.UPSTREAM}/pulls/{pr_num}/reviews")
    head = ((pr.get("head") or {}).get("sha") or "")
    lat = I.latest_reviews(reviews)
    approvers = sorted(a for a, v in lat.items()
                       if a not in (I.GH_USER, I.BOT) and not I.is_bot(a)
                       and v["state"] == "APPROVED" and v["commit"] == head)
    return pr, approvers


def container_running(pkg):
    out = subprocess.run(["podman", "inspect", "-f", "{{.State.Running}}", f"ti-{pkg}"],
                         capture_output=True, text=True).stdout.strip()
    return out == "true"


def rearm(pkg, template=False):
    """Clear a finished state so the container resumes in the await step."""
    f = f"{RES}/{pkg}/state.json"
    s = json.load(open(f))
    ph = (s.get("phases") or {}).get("osado") or {}
    for k in ("finished", "outcome", "reason"):
        s.pop(k, None)
    ph["status"] = "pending"
    json.dump(s, open(f, "w"), indent=2)
    subprocess.run(["podman", "rm", "-f", f"ti-{pkg}"], capture_output=True)
    env = dict(os.environ, TEMPLATE="1" if template else "0")
    subprocess.Popen(["bash", os.path.join(HERE, "host", "run.sh"), "--mode", "integration", pkg],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True, env=env)


def watch(once):
    """Keep a responder armed for every PR in WATCH.txt.

    Armed means a container that polls the PR and answers new comments. It
    is started again whenever it exits while the PR is open and has fewer
    than HUMAN_APPROVALS human approvals on the head.
    """
    if not DATA:
        sys.exit("ENABLER_DATA_INTEGRATION is not set")
    try:
        lines = [l.split("#")[0].strip() for l in open(WATCH)]
    except OSError:
        sys.exit(f"no {WATCH}; one package per line")
    pkgs = [l.split() for l in lines if l]
    pkgs = [{"pkg": x[0], "template": "template" in x[1:]} for x in pkgs]
    if not pkgs:
        sys.exit(f"{WATCH} is empty")
    os.makedirs(RES, exist_ok=True)
    lock = open(f"{RES}/.watch.lock", "a")
    fcntl.flock(lock, fcntl.LOCK_EX)                 # one watcher only
    while True:
        for ent in pkgs:
            pkg, template = ent["pkg"], ent["template"]
            f = f"{RES}/{pkg}/state.json"
            if not os.path.exists(f):
                print(f"{pkg}: no state yet, skipped")
                continue
            pr_num = ((json.load(open(f)).get("phases") or {}).get("osado", {})
                      .get("pr") or {}).get("number")
            if not pr_num:
                print(f"{pkg}: no PR recorded, skipped")
                continue
            try:
                pr, approvers = human_approvals(pr_num)
            except SystemExit as e:                  # gh failed: try next poll
                print(f"{pkg}: cannot read PR {pr_num}: {e}")
                continue
            if pr.get("merged") or pr.get("state") == "closed":
                print(f"{pkg}: PR {pr_num} is {('merged' if pr.get('merged') else 'closed')}, "
                      "not re-arming")
                continue
            if container_running(pkg):
                continue
            if len(approvers) >= I.HUMAN_APPROVALS:
                print(f"{pkg}: PR {pr_num} has {len(approvers)} human approvals, not re-arming")
                continue
            # Do not loop on the same failure: a job that dies as error_report
            # or at a limit three times on the same head needs a person.
            st = json.load(open(f))
            tracker = f"{RES}/{pkg}/.watch.json"
            try:
                tr = json.load(open(tracker))
            except (OSError, ValueError):
                tr = {}
            key = f"{st.get('outcome')}:{(st.get('phases') or {}).get('osado', {}).get('head')}"
            if st.get("outcome") and tr.get("key") == key and tr.get("count", 0) >= 3:
                if not tr.get("reported"):
                    tr["reported"] = True
                    json.dump(tr, open(tracker, "w"), indent=1)
                    with open(f"{RES}/ATTENTION.md", "a") as fh:
                        fh.write(f"- {pkg}: PR {pr_num} stopped as {st.get('outcome')} three "
                                 "times on the same head; the watcher will not re-arm it. "
                                 "Fix the cause, then delete "
                                 f"{tracker}\n")
                print(f"{pkg}: {st.get('outcome')} three times on this head, needs a person")
                continue
            tr = {"key": key, "count": (tr.get("count", 0) + 1 if tr.get("key") == key else 1)}
            json.dump(tr, open(tracker, "w"), indent=1)
            print(f"{pkg}: PR {pr_num} open with {len(approvers)} human approvals, arming")
            rearm(pkg, template)
        if once:
            return
        time.sleep(WATCH_POLL)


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
    elif cmd == "watch":
        watch("--once" in sys.argv[2:])
    elif cmd == "release" and len(sys.argv) > 2:
        release(sys.argv[2])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
