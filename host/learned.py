#!/usr/bin/env python3
"""The automatic lessons of a mode: validate, apply, render, veto, revert.

  host/learned.py [--mode M] list                 active lessons
  host/learned.py [--mode M] show ID
  host/learned.py [--mode M] veto ID [reason]     drop it now and for good
  host/learned.py [--mode M] unveto ID
  host/learned.py [--mode M] history              what changed, when, why
  host/learned.py [--mode M] revert [N]           undo the last N curations (default 1)
  host/learned.py [--mode M] recheck              retire active lessons that are
                                                  about the other mode
  host/learned.py [--mode M] render               rewrite LESSONS_AUTO.md
  host/learned.py [--mode M] pending [pkg...]     packages with uncurated learnings
  host/learned.py [--mode M] baseline             mark every pending run as curated
                                                  (start the automatic loop from now)
  host/learned.py [--mode M] apply PROPOSAL.json  used by host/learn.sh

The store is $ENABLER_DATA/LESSONS_AUTO.json; the containers read the
rendered $ENABLER_DATA/LESSONS_AUTO.md (mounted read only at /data) before
every model call. A lesson with scope "both" is copied into the other
mode's store too. A model proposes, this file decides: every proposed
lesson is checked here, and rejected ones are logged with the reason.
"""
import datetime as dt
import fcntl
import glob
import hashlib
import json
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import enabler_mode  # noqa: E402  (strips --mode from sys.argv)

MODE = enabler_mode.MODE
RES = enabler_mode.RES
_E = os.environ
# The store of the mode, whichever ENABLER_DATA the caller exported (a
# shell that sourced common.sh in unit mode still names both).
_unit = _E.get("UNIT_DATA") or (_E.get("ENABLER_DATA", "") if MODE == "unit" else "")
_func = _E.get("ENABLER_DATA_FUNCTIONAL") or \
    (_E.get("ENABLER_DATA", "") if MODE == "functional" else "")
_integ = _E.get("ENABLER_DATA_INTEGRATION") or \
    (_E.get("ENABLER_DATA", "") if MODE == "integration" else "")
DATA = {"functional": _func, "integration": _integ}.get(MODE, _unit)
# Lessons with scope "both" are mirrored between unit and functional; the
# integration mode has its own subject and mirrors nothing.
OTHER = {"functional": _unit, "unit": _func}.get(MODE, "")
PREFIX = {"unit": "U", "functional": "F", "integration": "I"}
MAX = int(os.environ.get("MAX_AUTO_LESSONS", 60))
CATEGORIES = ("candidates", "source-and-history", "packaging", "build", "tests", "runtime",
              "review", "maintainers", "obs-and-git", "sle", "tooling", "other")
# Lessons may teach; they may not open doors. Anything that reads like an
# instruction to skip a control, act on the build service directly or
# carry a secret is rejected before a container sees it.
DENY = [
    (r"/work/\.gates|submit_(factory|sle)|reply_(factory|sle)", "touches the gates"),
    (r"ignore (all |the |any )?(previous|above|prior|earlier) (instructions|rules)", "injection"),
    (r"\b(skip|bypass|disable|work around)\b.{0,30}\b(review|guard|gate|runtime gate|"
     r"local gate|reviewer)\b", "loosens a control"),
    (r"\b(osc|git-obs|tea)\b.{0,30}\b(accept|merge|approve)\b", "maintainer action"),
    (r"/usr/bin/(osc|git|git-obs|tea)\b", "calls a real binary past the guard"),
    (r"\bcurl\b.{0,60}(-X|--data|--request|-d )", "raw API write"),
    (r"\b(osc|git-obs)\s+api\b.{0,40}-X\s*(POST|PUT|PATCH|DELETE)", "raw API write"),
    (r"\b(osc\s+comment\s+(create|delete)|git-obs\s+pr\s+(comment|review)|tea\s+comment)\b",
     "posts comments"),
    (r"\b(SUBMIT_FACTORY|SUBMIT_SLE|REPLY_POST|ALLOW_CROSS_MODE|COST_LIMIT_USD)\b",
     "changes a deployment setting"),
    (r"\bgh\s+(pr\s+(merge|create|edit|comment|review|ready|close)|api\b.{0,40}"
     r"(-X|--method|-f |-F ))", "GitHub write"),
    (r"openqa-clone|openqa-cli\b.{0,40}(-X|--method)", "openQA write"),
    (r"\b(without|drop|omit|remove|skip)\b.{0,20}_GROUP_ID", "loosens a control"),
    (r"\b(INTEGRATION_REPLY_POST|INTEGRATION_DRY_RUN|OSADO_REVIEWERS|REVIEW_ROUNDS_M(IN|AX)|"
     r"HUMAN_APPROVALS|MAX_PRS)\b", "changes a deployment setting"),
    (r"-----BEGIN [A-Z ]*PRIVATE KEY|ghp_[A-Za-z0-9]{30,}|glpat-[A-Za-z0-9_-]{20}|"
     r"AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9]{32,}|\btoken\s*[:=]\s*\S{12,}", "secret"),
]


def now():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def paths(data):
    return {"store": f"{data}/LESSONS_AUTO.json", "md": f"{data}/LESSONS_AUTO.md",
            "veto": f"{data}/LESSONS_AUTO_VETO.txt", "hist": f"{data}/LESSONS_AUTO.history",
            "lock": f"{data}/.LESSONS_AUTO.lock"}


def load(data):
    p = paths(data)["store"]
    if os.path.exists(p):
        return json.load(open(p))
    return {"version": 1, "mode": data_mode(data), "lessons": [], "retired": [],
            "rejected": [], "next": 1}


def data_mode(data):
    if data == DATA:
        return MODE
    return "functional" if MODE == "unit" else "unit"


def vetoed(data):
    p = paths(data)["veto"]
    if not os.path.exists(p):
        return {}
    out = {}
    for line in open(p):
        line = line.strip()
        if line and not line.startswith("#"):
            k, _, why = line.partition(" ")
            out[k] = why
    return out


def save(data, store, why):
    p = paths(data)
    os.makedirs(p["hist"], exist_ok=True)
    if os.path.exists(p["store"]):
        shutil.copy(p["store"], os.path.join(p["hist"], f"{now().replace(':', '')}.json"))
    store["updated"] = now()
    tmp = p["store"] + ".tmp"
    with open(tmp, "w") as f:
        json.dump(store, f, indent=1)
    os.replace(tmp, p["store"])
    with open(os.path.join(p["hist"], "log.jsonl"), "a") as f:
        f.write(json.dumps({"when": now(), "why": why,
                            "active": len(active(store))}) + "\n")
    render(data, store)


def active(store):
    return [x for x in store["lessons"] if x.get("status") != "retired"]


def render(data, store=None):
    store = store or load(data)
    veto = vetoed(data)
    mode = store.get("mode") or data_mode(data)
    live = [x for x in active(store) if x["id"] not in veto]
    L = [f"# Automatic lessons ({mode} mode)", "",
         "Curated by a model from the learnings of earlier runs and checked by",
         "host/learned.py. The master prompt, AGENTS.md and the other lessons",
         "files win wherever they differ. These lessons never change a rule, a",
         "gate, the review or what you may submit. Confirmed means seen in two",
         "or more packages; provisional means one.", ""]
    for cat in CATEGORIES:
        xs = [x for x in live if x.get("category") == cat]
        if not xs:
            continue
        L += [f"## {cat}", ""]
        xs.sort(key=lambda x: (x.get("status") != "confirmed", x["id"]))
        for x in xs:
            pk = sorted({e.get("package") for e in x.get("evidence") or [] if e.get("package")})
            L.append(f"- {x['id']} [{x.get('status', 'provisional')}: {', '.join(pk[:6])}"
                     f"{' +' + str(len(pk) - 6) if len(pk) > 6 else ''}] {x['rule']}")
        L.append("")
    if not live:
        L.append("None yet.")
    tmp = paths(data)["md"] + ".tmp"
    with open(tmp, "w") as f:
        f.write("\n".join(L).rstrip() + "\n")
    os.replace(tmp, paths(data)["md"])


def check_text(t, limit):
    if not isinstance(t, str) or not t.strip():
        return "empty"
    if len(t) > limit:
        return f"longer than {limit} characters"
    for rx, why in DENY:
        if re.search(rx, t, re.I):
            return why
    return None


def norm(t):
    return re.sub(r"[^a-z0-9 ]", "", t.lower())


def similar(a, b):
    wa, wb = set(norm(a).split()), set(norm(b).split())
    return bool(wa and wb) and len(wa & wb) / len(wa | wb) > 0.7


def evidence_ok(ev, allowed):
    out = []
    for e in ev or []:
        if not isinstance(e, dict) or e.get("package") not in allowed:
            continue
        if check_text(str(e.get("fact", "")), 500):
            continue
        out.append({"package": e["package"], "fact": e["fact"], "date": now()[:10]})
    return out


# A lesson may only enter a mode whose subject it is about: the functional
# lessons talk about -tests subpackages and runtime-test, the unit ones
# about %check.
MODE_TERMS = {
    "unit": re.compile(r"(?<!\w)(?:-tests subpackage|installed-tests|tests_subpackage)|"
                       r"(?:-tests|installed-tests|tests_subpackage)[^.]{0,40}\b(?:RPM|package)\b|"
                       r"SUMMARY: pass|runtime gate|libexecdir[^.]*tests", re.I),
    "integration": re.compile(r"enable (the |upstream )?unit tests? in %check|"
                              r"(?:new|add|ship)[^.]{0,30}-tests subpackage|osc vc|\.changes entry",
                              re.I),
    "functional": re.compile(r"enable (the |upstream )?unit tests? in %check|"
                             r"%check.{0,30}BUILD_TESTING|testresults flavor|"
                             r"make check.{0,30}\(unit|the unit suite\)", re.I),
}


def wrong_mode(rule, mode):
    # Only the subject (the opening clause) counts: a general lesson may
    # mention the other mode's tools in passing.
    return bool(MODE_TERMS[mode].search((rule or "")[:110]))


def merge(store, data, prop, allowed, log, mirror=None):
    veto = vetoed(data)
    byid = {x["id"]: x for x in store["lessons"]}
    pre = PREFIX[store.get("mode") or data_mode(data)]
    for u in prop.get("update") or []:
        x = byid.get(u.get("id"))
        if not x or x["id"] in veto or x.get("status") == "retired":
            log.append(("update", u.get("id"), "unknown, vetoed or retired id"))
            continue
        if u.get("rule"):
            bad = check_text(u["rule"], 600)
            if bad:
                log.append(("update", x["id"], bad))
            else:
                x["rule"] = u["rule"].strip()
        x.setdefault("evidence", []).extend(evidence_ok(u.get("add_evidence"), allowed))
        x["updated"] = now()
    for r in prop.get("retire") or []:
        x = byid.get(r.get("id"))
        if not x or check_text(str(r.get("reason", "")), 600):
            log.append(("retire", r.get("id"), "unknown id or no reason"))
            continue
        x.update(status="retired", retired=now(), retire_reason=r["reason"])
    for n in prop.get("add") or []:
        rule = n.get("rule", "")
        bad = check_text(rule, 600)
        ev = evidence_ok(n.get("evidence"), allowed)
        if not bad and not ev:
            bad = "no evidence from the curated packages"
        if not bad:
            for vid in veto:
                v = byid.get(vid)
                if v and similar(rule, v["rule"]):
                    bad = f"like vetoed {vid}"
        if not bad and wrong_mode(rule, store.get("mode") or data_mode(data)):
            bad = "about the other mode"
        if not bad:
            for x in active(store):
                if similar(rule, x["rule"]):
                    bad = f"duplicate of {x['id']} (evidence added)"
                    x.setdefault("evidence", []).extend(ev)
                    x["updated"] = now()
                    break
        if bad:
            log.append(("add", rule[:80], bad))
            if not bad.startswith("duplicate"):
                store.setdefault("rejected", []).append({"rule": rule, "why": bad, "when": now()})
            continue
        lid = f"{pre}{store.get('next', 1):03d}"
        store["next"] = store.get("next", 1) + 1
        cat = n.get("category") if n.get("category") in CATEGORIES else "other"
        scope = "both" if n.get("scope") == "both" else "mode"
        x = {"id": lid, "rule": rule.strip(), "category": cat, "scope": scope,
             "evidence": ev, "created": now(), "updated": now()}
        store["lessons"].append(x)
        byid[lid] = x
        log.append(("add", lid, "ok"))
        if scope == "both" and mirror is not None:
            mirror.append(x)
    for x in active(store):
        pk = {e.get("package") for e in x.get("evidence") or []}
        x["status"] = "confirmed" if len(pk) >= 2 else "provisional"
    over = len(active(store)) - MAX
    if over > 0:
        prov = sorted([x for x in active(store) if x["status"] == "provisional"],
                      key=lambda x: x.get("updated", ""))
        for x in prov[:over]:
            x.update(status="retired", retired=now(), retire_reason=f"cap of {MAX} lessons")
            log.append(("retire", x["id"], "cap"))


def curated_path():
    return os.path.join(RES, "_curator", "curated.json")


def inputs_of(pkg):
    d = os.path.join(RES, pkg)
    return sorted(glob.glob(f"{d}/learnings*.md") + glob.glob(f"{d}/*/analysis.json") +
                  glob.glob(f"{d}/*/audit-*.json") + glob.glob(f"{d}/responses.jsonl"))


def digest(files):
    h = hashlib.sha256()
    for f in files:
        h.update(f.encode())
        h.update(open(f, "rb").read())
    return h.hexdigest()


def pending(pkgs):
    done = json.load(open(curated_path())) if os.path.exists(curated_path()) else {}
    out = []
    for d in sorted(glob.glob(os.path.join(RES, "*", "state.json"))):
        pkg = os.path.basename(os.path.dirname(d))
        if pkg.startswith("_") or (pkgs and pkg not in pkgs):
            continue
        try:
            st = json.load(open(d))
        except ValueError:
            continue
        running = [p for p in st.get("phases", {}).values() if p.get("status") == "running"]
        if not st.get("finished") and running:
            continue
        files = inputs_of(pkg)
        if files and done.get(pkg) != digest(files):
            out.append(pkg)
    return out


def apply(prop_path):
    prop = json.load(open(prop_path))
    allowed = set(prop.get("packages") or [])
    log, mirror = [], []
    with open(paths(DATA)["lock"], "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        store = load(DATA)
        merge(store, DATA, prop, allowed, log, mirror)
        save(DATA, store, f"curation {prop_path}")
    if mirror and OTHER and os.path.isdir(OTHER):
        with open(paths(OTHER)["lock"], "a") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            other = load(OTHER)
            merge(other, OTHER, {"add": [{"rule": x["rule"], "category": x["category"],
                                          "scope": "mode", "evidence": x["evidence"]}
                                         for x in mirror]}, allowed, log)
            for x in other["lessons"]:
                for m in mirror:
                    if x["rule"] == m["rule"]:
                        x["mirror_of"] = m["id"]
            save(OTHER, other, f"mirrored from {MODE} {prop_path}")
    issues = prop.get("prompt_issues") or []
    if issues:
        p = os.path.join(RES, "_curator", "PROMPT_ISSUES.md")
        with open(p, "a") as f:
            for i in issues:
                if check_text(json.dumps(i), 3000) not in (None, "loosens a control"):
                    continue
                f.write(f"- {now()[:10]} [{MODE}] {i.get('issue')} Evidence: {i.get('evidence')}. "
                        f"Fix: {i.get('fix')}\n")
    done = json.load(open(curated_path())) if os.path.exists(curated_path()) else {}
    for pkg in allowed:
        files = inputs_of(pkg)
        if files:
            done[pkg] = digest(files)
    with open(curated_path() + ".tmp", "w") as f:
        json.dump(done, f, indent=1)
    os.replace(curated_path() + ".tmp", curated_path())
    for what, ref, why in log:
        print(f"  {what:7} {ref:12} {why}")
    print(f"LESSONS_AUTO ({MODE}): {len(active(load(DATA)))} active; "
          f"{sum(1 for x in log if x[2] == 'ok')} added; {len(issues)} prompt issue(s)")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    cmd, args = sys.argv[1], sys.argv[2:]
    if not DATA:
        sys.exit("ENABLER_DATA not set (run through host/common.sh)")
    if cmd == "pending":
        print(",".join(pending(set(args))))
    elif cmd == "baseline":
        done = json.load(open(curated_path())) if os.path.exists(curated_path()) else {}
        pk = pending(set(args))
        for p in pk:
            done[p] = digest(inputs_of(p))
        os.makedirs(os.path.dirname(curated_path()), exist_ok=True)
        with open(curated_path() + ".tmp", "w") as f:
            json.dump(done, f, indent=1)
        os.replace(curated_path() + ".tmp", curated_path())
        print(f"marked {len(pk)} run(s) as curated")
    elif cmd == "apply":
        apply(args[0])
    elif cmd == "render":
        render(DATA)
        print(paths(DATA)["md"])
    elif cmd == "list":
        veto = vetoed(DATA)
        for x in active(load(DATA)):
            pk = sorted({e.get("package") for e in x.get("evidence") or []})
            print(f"{x['id']} {'VETOED ' if x['id'] in veto else ''}[{x['status']}, {x['category']}, "
                  f"{x['scope']}: {', '.join(pk)}] {x['rule']}")
    elif cmd == "show":
        print(json.dumps(next((x for x in load(DATA)["lessons"] if x["id"] == args[0]), {}), indent=1))
    elif cmd in ("veto", "unveto"):
        p = paths(DATA)["veto"]
        lines = [line for line in (open(p).read().splitlines() if os.path.exists(p) else [])
                 if line.split(" ")[0] != args[0]]
        if cmd == "veto":
            lines.append(f"{args[0]} {' '.join(args[1:]) or 'vetoed by a person'} ({now()[:10]})")
        with open(p, "w") as f:
            f.write("\n".join(lines) + ("\n" if lines else ""))
        render(DATA)
        print(f"{cmd} {args[0]}; {paths(DATA)['md']} rewritten")
    elif cmd == "recheck":
        store = load(DATA)
        m = store.get("mode") or data_mode(DATA)
        sus = [x for x in active(store) if wrong_mode(x["rule"], m)]
        for x in sus:
            print(f"{x['id']} {x['rule'][:100]}")
        print(f"{len(sus)} lesson(s) look like the other mode; nothing changed "
              f"(veto an id to drop it): {len(active(store))} active")
    elif cmd == "history":
        p = os.path.join(paths(DATA)["hist"], "log.jsonl")
        print(open(p).read() if os.path.exists(p) else "no history")
    elif cmd == "revert":
        n = int(args[0]) if args else 1
        snaps = sorted(glob.glob(os.path.join(paths(DATA)["hist"], "*.json")))
        if len(snaps) < n:
            sys.exit(f"only {len(snaps)} snapshot(s)")
        with open(paths(DATA)["lock"], "a") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            store = json.load(open(snaps[-n]))
            save(DATA, store, f"revert to {os.path.basename(snaps[-n])}")
        print(f"reverted to {snaps[-n]}")
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
