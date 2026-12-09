#!/usr/bin/env python3
"""Snapshot every model-facing text and validator verdict of orchestrate.py.

usage: snapshot.py <orchestrate.py> <out.json>

tests/test_modes.py runs it in unit mode and compares the result with
tests/golden/unit-mode.json, the output of the code before the modes
existed. A unit-mode prompt that changes is a deliberate decision:
regenerate the golden file with
  env -i PATH=$PATH python3 tests/snapshot.py bin/orchestrate.py tests/golden/unit-mode.json
and say why in the commit (the change itself, not just the new file).
"""
import importlib.util
import json
import os
import sys
import tempfile
import threading

os.environ.setdefault("OBS_USER", "tester")
os.environ.setdefault("IBS_API", "https://api.ibs.example")
os.environ.setdefault("IBS_GITEA", "gitea.ibs.example")
os.environ["ENABLER_GATES"] = tempfile.mkdtemp()

spec = importlib.util.spec_from_file_location("o", sys.argv[1])
o = importlib.util.module_from_spec(spec)
spec.loader.exec_module(o)

tmp = tempfile.mkdtemp()
r = o.Run.__new__(o.Run)
r.pkg = "examplepkg"
r.rdir = f"{tmp}/results/examplepkg"
r.wdir = f"{tmp}/work/examplepkg"
os.makedirs(r.rdir + "/agent-logs")
r.state = {"package": r.pkg, "phases": {}, "agent_calls": 0}
r.state_file = r.rdir + "/state.json"
r.lock = threading.RLock()

out = {}
for ph in ("factory", "sle"):
    out[f"header_{ph}"] = r.common_header(ph)
    out[f"schema_{ph}"] = r.report_schema(ph)
    out[f"implement_{ph}"] = r.msg_implement(ph)
    out[f"review_{ph}"] = r.msg_review(ph, 2, "ctx")
    out[f"fixreview_{ph}"] = r.msg_fix_review(ph, 1)
    out[f"publish_{ph}"] = r.msg_publish(ph)
    out[f"fixobs_{ph}"] = r.msg_fix_obs(ph, 1, [{"api": "a", "project": "p", "package": "k",
                                                 "repo": "r", "arch": "x", "code": "failed",
                                                 "details": "d"}], [])
    out[f"pushfix_{ph}"] = r.msg_push_fix(ph)
    out[f"finalize_{ph}"] = r.msg_finalize(ph, "  rows", "cov")

pd = r.phase_dir("factory")
log = f"{pd}/logs/good.log"
open(log, "w").write("Executing(%check)\n42 tests passed\nWrote: /x/RPMS/a.rpm\n")
open(f"{pd}/change.diff", "w").write("diff")
good = {"outcome": "ready", "local_builds": [{"log": log, "tests_passed": 42}],
        "diff_file": f"{pd}/change.diff", "changes_entry": "x", "request_message": "x",
        "test_history": "never enabled", "targets": [{}], "pushback": [{}]}
cases = {
    "good": good,
    "missing": {},
    "bad_outcome": {"outcome": "nope"},
    "impossible_no_reason": {"outcome": "impossible"},
    "needs_upstream": {"outcome": "needs_upstream", "reason": "r"},
    "no_builds": dict(good, local_builds=[]),
    "zero": dict(good, local_builds=[{"log": log, "tests_passed": 0}]),
    "project_slash": dict(good, build_targets=[{"project": "home:x/pkg", "package": "pkg"}]),
}
for k, v in cases.items():
    rep = v if v else {"_error": "FileNotFoundError: x"}
    out[f"validate_{k}"] = [p.replace(tmp, "TMP") for p in r.validate_report("factory", rep)]
out["exit_codes"] = {x: o.exit_code(x) for x in
                     ("ready_for_human_review", "impossible", "blocked", "needs_upstream",
                      "limit_cost", "error")}
out["constants"] = {"PROMPT": o.PROMPT, "LESSONS": o.LESSONS, "FIX_ORDER": o.FIX_ORDER,
                    "OK": list(o.OK)}

# --- flows, with the model calls captured instead of run
cap = []
r.worker = lambda phase, step, msg=None, new_session=False, message=None: cap.append((step, message or msg))
r.get_report = lambda phase, step, note: {"outcome": "ready"}
r.save = lambda: None
r.log = lambda m: None
r.costs = lambda: {"usd": 0.0, "unpriced_tokens": 0, "by_model": {}}
r.reviewed = lambda phase, step, kind, rnd, mk, out: (cap.append((step, mk(out))),
    {"verdict": "approve", "findings": [{"severity": "minor"}]} if step.startswith("review")
    else {"verdict": "confirm", "summary": "s"})[1]
r.review_loop("factory", "ctx")
r.verify_claim("factory", {"outcome": "impossible", "reason": "because"})
r.state["phases"]["factory"]["worker_session"] = "s1"
r.agent = lambda who, msg, phase, step, session=None, final=False: cap.append((step, msg))
r.learnings("impossible", "because")
try:
    r.record("impossible", "because")
except Exception:
    pass
row = open(r.rdir + "/progress-row.md").read()
import re as _re
out["flow"] = [(a, b.replace(tmp, "TMP")) for a, b in cap]
out["progress_row"] = _re.sub(r"\[test-enabler [^\]]*\]", "[test-enabler TS]", row).replace(tmp, "TMP")
json.dump({k: (v.replace(tmp, "TMP") if isinstance(v, str) else v) for k, v in out.items()},
          open(sys.argv[2], "w"), indent=1, sort_keys=True)
print(f"{len(out)} entries -> {sys.argv[2]}")
