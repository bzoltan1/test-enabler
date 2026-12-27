#!/usr/bin/env python3
"""Tests of the unit / functional mode split.

  python3 -m unittest discover -s tests -v

No container, network or build service is needed: model calls, osc
and git are replaced by stand-ins.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORCH = os.path.join(HERE, "bin", "orchestrate.py")
sys.path.insert(0, os.path.join(HERE, "bin"))
import runtimelib  # noqa: E402

BASE_ENV = {"PATH": os.environ["PATH"], "OBS_USER": "tester",
            "IBS_API": "https://api.ibs.example", "IBS_GITEA": "gitea.ibs.example",
            # never read the deployment's enabler.conf from the checkout
            "ENABLER_CONF": os.devnull}


def load_orchestrator(mode, gates):
    old = dict(os.environ)
    os.environ.update(BASE_ENV, ENABLER_MODE=mode, ENABLER_GATES=gates)
    try:
        spec = importlib.util.spec_from_file_location(f"orch_{mode}_{time.time_ns()}", ORCH)
        o = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(o)
        return o
    finally:
        os.environ.clear()
        os.environ.update(old)


def fake_run(o, tmp, pkg="examplepkg"):
    r = o.Run.__new__(o.Run)
    r.pkg = pkg
    r.rdir = f"{tmp}/results/{pkg}"
    r.wdir = f"{tmp}/work/{pkg}"
    os.makedirs(r.rdir + "/agent-logs", exist_ok=True)
    r.state = {"package": pkg, "phases": {}, "agent_calls": 0}
    r.state_file = r.rdir + "/state.json"
    r.lock = threading.RLock()
    r.save = lambda: None
    r.log = lambda m: None
    return r


RUNTIME_LOG = """RUNTIME-TEST v1
date: 20261208T000000
----- osc build log -----
[   10s] + echo 'RUNTIME-TEST COMMAND-BEGIN'
[   10s] RUNTIME-TEST COMMAND-BEGIN
[   11s] ok   test-a
[   11s] skip test-b (needs a display)
[   12s] SUMMARY: pass={p} fail={f} skip=1
[   12s] RUNTIME-TEST COMMAND-RC {rc}
"""


class UnitModeIsUnchanged(unittest.TestCase):
    def test_matches_golden(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = f"{tmp}/now.json"
            subprocess.run([sys.executable, os.path.join(HERE, "tests", "snapshot.py"), ORCH, out],
                           env=dict(BASE_ENV), check=True, capture_output=True)
            now = json.load(open(out))
        golden = json.load(open(os.path.join(HERE, "tests", "golden", "unit-mode.json")))
        self.assertEqual(sorted(now), sorted(golden))
        for k in golden:
            self.assertEqual(now[k], golden[k], f"unit-mode output changed: {k}")


class RuntimeLog(unittest.TestCase):
    def test_summary_green(self):
        r = runtimelib.parse_text(RUNTIME_LOG.format(p=5, f=0, rc=0))
        self.assertTrue(r["ok"], r["problems"])
        self.assertEqual((r["pass"], r["fail"], r["skip"], r["source"]), (5, 0, 1, "summary"))

    def test_failures_and_rc(self):
        r = runtimelib.parse_text(RUNTIME_LOG.format(p=5, f=2, rc=1))
        self.assertFalse(r["ok"])
        self.assertTrue(any("exited with 1" in p for p in r["problems"]))
        self.assertTrue(any("2 test(s) failed" in p for p in r["problems"]))

    def test_zero_tests_is_a_failure(self):
        r = runtimelib.parse_text(RUNTIME_LOG.format(p=0, f=0, rc=0))
        self.assertFalse(r["ok"])

    def test_gnome_runner_summary(self):
        t = ("RUNTIME-TEST v1\nRUNTIME-TEST COMMAND-BEGIN\n"
             "SUMMARY: total=7; passed=6; skipped=1; failed=0; user=0.1s; system=0.0s; maxrss=1\n"
             "RUNTIME-TEST COMMAND-RC 0\n")
        r = runtimelib.parse_text(t)
        self.assertTrue(r["ok"], r["problems"])
        self.assertEqual((r["pass"], r["fail"], r["skip"]), (6, 0, 1))

    def test_tap_fallback(self):
        t = ("RUNTIME-TEST v1\nRUNTIME-TEST COMMAND-BEGIN\nok 1 a\nok 2 b # SKIP no x\n"
             "not ok 3 c\nRUNTIME-TEST COMMAND-RC 1\n")
        r = runtimelib.parse_text(t)
        self.assertEqual((r["pass"], r["fail"], r["skip"], r["source"]), (1, 1, 1, "tap"))
        self.assertFalse(r["ok"])

    def test_not_a_runtime_log(self):
        r = runtimelib.parse_text("Executing(%check)\nSUMMARY: pass=3 fail=0\n")
        self.assertFalse(r["ok"])
        self.assertTrue(any("RUNTIME-TEST v1" in p for p in r["problems"]))

    def test_command_never_finished(self):
        r = runtimelib.parse_text("RUNTIME-TEST v1\nRUNTIME-TEST COMMAND-BEGIN\nSUMMARY: pass=1 fail=0\n")
        self.assertFalse(r["ok"])


class FunctionalReport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.o = load_orchestrator("functional", f"{self.tmp}/gates")
        self.r = fake_run(self.o, self.tmp)
        pd = self.r.phase_dir("factory")
        self.pd = pd
        co = f"{self.tmp}/work/examplepkg/co"
        os.makedirs(f"{co}/.osc")
        open(f"{co}/examplepkg.spec", "w").write("spec")
        open(f"{co}/examplepkg.changes", "w").write("changes")
        time.sleep(0.01)
        rpms = f"{self.tmp}/work/rpms/b1"
        os.makedirs(rpms)
        open(f"{rpms}/examplepkg-tests-1-0.x86_64.rpm", "w").write("rpm")
        open(f"{pd}/logs/build.log", "w").write(
            "Wrote: /home/abuild/rpmbuild/RPMS/x86_64/examplepkg-tests-1-0.x86_64.rpm\n")
        open(f"{pd}/logs/runtime.log", "w").write(RUNTIME_LOG.format(p=5, f=0, rc=0))
        for f in ("change.diff", "tests-filelist.txt"):
            open(f"{pd}/{f}", "w").write("x")
        open(f"{pd}/payload.diff", "w").write("== examplepkg ==\n(identical file list)\n")
        self.co, self.rpms = co, rpms
        self.good = {
            "outcome": "ready", "tests_subpackage": "examplepkg-tests", "pattern": "E+D+F",
            "invocation": "/usr/libexec/examplepkg-tests/run",
            "local_builds": [{"log": f"{pd}/logs/build.log", "rpms": rpms}],
            "runtime_runs": [{"log": f"{pd}/logs/runtime.log", "tests_passed": 5}],
            "runtime_gate": {"checkout": co, "repo": "openSUSE_Tumbleweed", "arch": "x86_64",
                             "rpms": rpms, "command": ["/usr/libexec/examplepkg-tests/run"]},
            "targets": [{"branch_project": "home:tester:branches:installed-tests:graphics"}],
            "diff_file": f"{pd}/change.diff", "payload_check": f"{pd}/payload.diff",
            "tests_filelist": f"{pd}/tests-filelist.txt", "changes_entry": "x",
            "request_message": "x", "test_history": "never shipped", "pushback": [{}]}

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def problems(self, **over):
        return self.r.validate_report("factory", dict(self.good, **over))

    def test_mode_constants(self):
        self.assertTrue(self.o.FUNCTIONAL)
        self.assertTrue(self.o.PROMPT.endswith("ENABLE_INSTALLED_TESTS_PROMPT.md"))
        self.assertEqual(self.o.FIX_ORDER, "/data/tests_fix_order.csv")

    def test_good_report(self):
        self.assertEqual(self.problems(), [])

    def test_empty_payload_check_rejected(self):
        open(f"{self.pd}/payload.diff", "w").write("")
        self.assertTrue(any("shows no comparison" in x for x in self.problems()))
        open(f"{self.pd}/payload.diff", "w").write("No other subpackages\n")
        self.assertEqual(self.problems(), [])

    def test_count_must_match_the_log(self):
        p = self.problems(runtime_runs=[{"log": f"{self.pd}/logs/runtime.log", "tests_passed": 9}])
        self.assertTrue(any("does not match the log" in x for x in p), p)

    def test_red_runtime_log(self):
        open(f"{self.pd}/logs/runtime.log", "w").write(RUNTIME_LOG.format(p=5, f=1, rc=1))
        self.assertTrue(self.problems())

    def test_no_tests_rpm_in_build_log(self):
        open(f"{self.pd}/logs/build.log", "w").write("Wrote: /x/RPMS/x86_64/examplepkg-1-0.x86_64.rpm\n")
        p = self.problems()
        self.assertTrue(any("did not write a examplepkg-tests RPM" in x for x in p), p)

    def test_unit_branch_project_rejected(self):
        p = self.problems(targets=[{"branch_project": "home:tester:branches:graphics"}])
        self.assertTrue(any("not yours in this mode" in x for x in p), p)

    def test_command_must_be_argv(self):
        g = dict(self.good["runtime_gate"], command="/usr/libexec/x/run")
        self.assertTrue(any("JSON list" in x for x in self.problems(runtime_gate=g)))

    def test_needs_upstream(self):
        rep = {"outcome": "needs_upstream", "reason": "compiled-in data path"}
        self.assertTrue(self.r.validate_report("factory", rep))
        open(f"{self.pd}/needs-upstream.md", "w").write("x")
        rep["needs_upstream_file"] = f"{self.pd}/needs-upstream.md"
        self.assertEqual(self.r.validate_report("factory", rep), [])
        self.assertEqual(self.o.exit_code("needs_upstream"), 2)

    def test_ready_for_sle(self):
        rep = {"outcome": "ready_for_sle", "reason": "no bsc/jsc asks for the subpackage"}
        self.assertTrue(self.r.validate_report("factory", rep), "factory phase must refuse it")
        p = self.r.validate_report("sle", rep)
        self.assertTrue(any("tracker_needed" in x for x in p), p)
        sd = self.r.phase_dir("sle")
        open(f"{sd}/change.diff", "w").write("x")
        rep.update(tracker_needed="bsc payload", diff_file=f"{sd}/change.diff")
        self.assertEqual(self.r.validate_report("sle", rep), [])
        self.assertEqual(self.o.exit_code("ready_for_sle"), 0)
        self.assertIn("ready_for_sle", self.o.OK)
        self.r.state["phases"] = {"factory": {"outcome": "submitted"},
                                  "sle": {"outcome": "ready_for_sle"}}
        self.assertEqual(self.o.overall(self.r, ["factory", "sle"]), "ready_for_sle")
        self.assertEqual(self.o.overall(self.r, ["factory"]), "ready_for_human_review")

    def test_stale_rpms(self):
        g = self.good["runtime_gate"]
        self.assertEqual(self.r.f_runtime_stale(g), [])
        time.sleep(0.01)
        open(f"{self.co}/examplepkg.changes", "w").write("text only")
        self.assertEqual(self.r.f_runtime_stale(g), [])
        open(f"{self.co}/run.sh", "w").write("edited after the build")
        self.assertTrue(self.r.f_runtime_stale(g))

    def test_unit_texts_not_used(self):
        txt = self.r.msg_implement("factory") + self.r.msg_review("factory", 1, "ctx")
        self.assertIn("home:tester:branches:installed-tests:", txt)
        self.assertNotIn("Executing(%check) in the log", txt)


class CrossModeCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.other = f"{self.tmp}/other"
        old = os.environ.get("ENABLER_OTHER_MODE_DIR")
        os.environ["ENABLER_OTHER_MODE_DIR"] = self.other
        try:
            self.o = load_orchestrator("unit", f"{self.tmp}/gates")
        finally:
            if old is None:
                os.environ.pop("ENABLER_OTHER_MODE_DIR", None)
        self.r = fake_run(self.o, self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def write_other(self, finished=True, requests=()):
        d = f"{self.other}/examplepkg"
        os.makedirs(f"{d}/factory", exist_ok=True)
        json.dump({"finished": "x"} if finished else {}, open(f"{d}/state.json", "w"))
        json.dump({"requests": list(requests)}, open(f"{d}/factory/report.json", "w"))

    def test_no_other_mode_is_a_noop(self):
        self.r.cross_mode_check()

    def test_other_mode_still_running(self):
        self.write_other(finished=False)
        with self.assertRaises(self.o.Stop) as c:
            self.r.cross_mode_check()
        self.assertEqual(c.exception.outcome, "blocked")

    def test_open_request_blocks(self):
        self.write_other(requests=["https://build.opensuse.org/request/show/1"])
        self.r.request_state = lambda url: "review"
        with self.assertRaises(self.o.Stop) as c:
            self.r.cross_mode_check()
        self.assertNotIn("review", c.exception.reason.split("request/show/1")[1])

    def test_unknown_state_blocks(self):
        self.write_other(requests=["https://build.opensuse.org/request/show/1"])
        self.r.request_state = lambda url: None
        with self.assertRaises(self.o.Stop):
            self.r.cross_mode_check()

    def test_landed_request_passes(self):
        self.write_other(requests=["https://build.opensuse.org/request/show/1"])
        self.r.request_state = lambda url: "accepted"
        self.r.cross_mode_check()


FAKE_OSC = """#!/usr/bin/python3
import os, sys
a = sys.argv[1:]
if "api" in a and any(x.startswith("/request/") for x in a):
    rid = [x for x in a if x.startswith("/request/")][0].split("/")[2]
    prj = os.environ.get("FAKE_REQ_" + rid)
    if prj is None:
        sys.exit(1)
    print(f'<request id="{rid}"><action type="submit"><source project="{prj}" package="p"/></action></request>')
    sys.exit(0)
print("REAL osc " + " ".join(a))
"""
FAKE_GIT = """#!/usr/bin/python3
import os, sys
a = sys.argv[1:]
if "get-url" in a:
    print(os.environ.get("FAKE_URL", ""))
elif "rev-parse" in a:
    print(os.environ.get("FAKE_BRANCH", "main"))
else:
    print("REAL git " + " ".join(a))
"""


class Guard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        real = f"{cls.tmp}/real"
        os.makedirs(real)
        for name, body in (("osc", FAKE_OSC), ("git", FAKE_GIT)):
            open(f"{real}/{name}", "w").write(body)
            os.chmod(f"{real}/{name}", 0o755)
        g = open(os.path.join(HERE, "guard", "guard.py")).read()
        for n in ("osc", "git", "git-obs", "tea"):
            g = g.replace(f'"/usr/bin/{n}"', f'"{real}/{n}"')
        cls.bin = f"{cls.tmp}/guard"
        os.makedirs(cls.bin)
        open(f"{cls.bin}/guard.py", "w").write(g)
        for n in ("osc", "git", "git-obs"):
            os.symlink("guard.py", f"{cls.bin}/{n}")
        open(f"{real}/git-obs", "w").write("#!/bin/sh\necho REAL git-obs \"$@\"\n")
        os.chmod(f"{real}/git-obs", 0o755)
        os.chmod(f"{cls.bin}/guard.py", 0o755)
        cls.gates = f"{cls.tmp}/gates"
        os.makedirs(cls.gates)
        for prj in ("home:tester:branches:graphics",
                    "home:tester:branches:installed-tests:graphics"):
            os.makedirs(f"{cls.tmp}/co/{prj}/tiff/.osc")
            open(f"{cls.tmp}/co/{prj}/tiff/.osc/_project", "w").write(prj)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def run_guard(self, mode, prog, *args, cwd=None, **env):
        e = dict(BASE_ENV, ENABLER_MODE=mode, ENABLER_GATES=self.gates,
                 FAKE_REQ_1="home:tester:branches:graphics",
                 FAKE_REQ_2="home:tester:branches:installed-tests:graphics", **env)
        x = subprocess.run([f"{self.bin}/{prog}", *args], cwd=cwd or self.tmp, env=e,
                           capture_output=True, text=True)
        return x.returncode, x.stdout + x.stderr

    def ok(self, *a, **k):
        rc, out = self.run_guard(*a, **k)
        self.assertEqual(rc, 0, out)
        self.assertIn("REAL", out)

    def blocked(self, *a, **k):
        rc, out = self.run_guard(*a, **k)
        self.assertEqual(rc, 97, out)
        self.assertIn("ENABLER GUARD BLOCKED", out)

    def co(self, prj):
        return f"{self.tmp}/co/{prj}/tiff"

    # unit mode keeps working and stays out of the functional projects
    def test_unit_commit(self):
        self.ok("unit", "osc", "ci", "-m", "x", cwd=self.co("home:tester:branches:graphics"))
        self.blocked("unit", "osc", "ci", "-m", "x",
                     cwd=self.co("home:tester:branches:installed-tests:graphics"))

    def test_unit_branch(self):
        self.ok("unit", "osc", "branch", "graphics", "tiff")
        self.blocked("unit", "osc", "branch", "graphics", "tiff",
                     "home:tester:branches:installed-tests:graphics")

    def test_unit_revoke(self):
        self.ok("unit", "osc", "rq", "revoke", "-m", "x", "1")
        self.blocked("unit", "osc", "rq", "revoke", "-m", "x", "2")

    def test_unit_git_push(self):
        url = "gitea@src.opensuse.org:tester/tiff.git"
        self.ok("unit", "git", "push", "origin", "feature", FAKE_URL=url)
        self.blocked("unit", "git", "push", "origin", "installed-tests", FAKE_URL=url)

    def test_git_global_options_do_not_hide_push(self):
        self.blocked("unit", "git", "-C", "/x", "push", "origin", "main",
                     FAKE_URL="gitea@src.opensuse.org:someone/tiff.git")
        self.blocked("unit", "git", "-c", "a=b", "push", "origin", "main",
                     FAKE_URL="gitea@src.opensuse.org:someone/tiff.git")

    # functional mode writes only its own projects and branches
    def test_functional_commit(self):
        self.ok("functional", "osc", "ci", "-m", "x",
                cwd=self.co("home:tester:branches:installed-tests:graphics"))
        self.blocked("functional", "osc", "ci", "-m", "x",
                     cwd=self.co("home:tester:branches:graphics"))

    def test_functional_branch_needs_target(self):
        self.blocked("functional", "osc", "branch", "graphics", "tiff")
        self.blocked("functional", "osc", "branch", "graphics", "tiff", "home:tester")
        self.ok("functional", "osc", "branch", "graphics", "tiff",
                "home:tester:branches:installed-tests:graphics")
        self.blocked("functional", "osc", "mbranch", "tiff")
        self.ok("functional", "osc", "-A", "https://api.ibs.example", "mbranch", "tiff",
                "home:tester:branches:installed-tests:OBS_Maintained:tiff")

    def test_functional_supersede(self):
        open(f"{self.gates}/submit_factory", "w").close()
        try:
            cwd = self.co("home:tester:branches:installed-tests:graphics")
            self.blocked("functional", "osc", "sr", "-s", "1", "-m", "x", "graphics", cwd=cwd)
            self.ok("functional", "osc", "sr", "-s", "2", "-m", "x", "graphics", cwd=cwd)
            self.blocked("functional", "osc", "sr", "-s", "99", "-m", "x", "graphics", cwd=cwd)
            self.blocked("functional", "osc", "sr", "-m", "x", "graphics",
                         cwd=self.co("home:tester:branches:graphics"))
        finally:
            os.remove(f"{self.gates}/submit_factory")

    def test_functional_api_write(self):
        self.blocked("functional", "osc", "api", "-X", "PUT",
                     "/source/home:tester:branches:graphics/tiff/_meta")
        self.ok("functional", "osc", "api", "-X", "PUT",
                "/source/home:tester:branches:installed-tests:graphics/tiff/_meta")

    def test_functional_rdelete(self):
        self.ok("functional", "osc", "rdelete", "home:tester:branches:installed-tests:graphics",
                "tiff", "-m", "x")
        self.blocked("functional", "osc", "rdelete", "home:tester:branches:graphics", "tiff")

    def test_functional_git_push(self):
        url = "gitea@src.opensuse.org:tester/tiff.git"
        self.ok("functional", "git", "push", "-f", "origin", "installed-tests", FAKE_URL=url)
        self.ok("functional", "git", "push", "origin", FAKE_URL=url, FAKE_BRANCH="installed-tests")
        self.blocked("functional", "git", "push", "origin", "main", FAKE_URL=url)
        self.blocked("functional", "git", "push", "origin", FAKE_URL=url, FAKE_BRANCH="main")
        self.blocked("functional", "git", "push", "--all", "origin", FAKE_URL=url)

    def test_agents_never_post_comments(self):
        for mode in ("unit", "functional"):
            self.blocked(mode, "osc", "comment", "create", "-c", "hi", "request", "1")
            self.blocked(mode, "osc", "-A", "https://api.ibs.example", "comment", "delete", "5")
            self.ok(mode, "osc", "comment", "list", "request", "1")
            self.blocked(mode, "git-obs", "-G", "opensuse", "pr", "comment", "-m", "x", "a/b#1")
            self.blocked(mode, "git-obs", "pr", "review", "a/b#1")
            self.blocked(mode, "git-obs", "api", "-X", "POST", "/repos/a/b/issues/1/comments")
            self.ok(mode, "git-obs", "pr", "show", "a/b#1")
            self.ok(mode, "git-obs", "api", "/repos/a/b/issues/1/comments")
            self.ok(mode, "git-obs", "pr", "set", "a/b#1", "--description", "see the comment above")

    def test_api_request_state_changes_blocked(self):
        open(f"{self.gates}/submit_factory", "w").close()
        open(f"{self.gates}/submit_sle", "w").close()
        try:
            for m in ("unit", "functional"):
                self.blocked(m, "osc", "api", "-X", "POST",
                             "/request/1?cmd=changestate&newstate=accepted")
                self.blocked(m, "osc", "api", "-X", "POST", "/request?cmd=addreview")
                self.ok(m, "osc", "api", "-X", "POST", "/request?cmd=create")
        finally:
            os.remove(f"{self.gates}/submit_factory")
            os.remove(f"{self.gates}/submit_sle")

    def test_pr_close_is_maintainer_action(self):
        open(f"{self.gates}/submit_factory", "w").close()
        try:
            self.blocked("unit", "git-obs", "pr", "close", "a/b#1")
            self.blocked("functional", "git-obs", "pr", "reopen", "a/b#1")
        finally:
            os.remove(f"{self.gates}/submit_factory")

    def test_gitea_api_writes(self):
        open(f"{self.gates}/submit_factory", "w").close()
        try:
            self.blocked("unit", "git-obs", "api", "-X", "POST", "/repos/o/r/pulls")
            self.blocked("unit", "git-obs", "api", "-X", "PUT", "/repos/tester/r/pulls/1/merge")
            self.blocked("unit", "git-obs", "api", "-X", "POST", "/repos/tester/r/issues/1/comments")
            self.ok("unit", "git-obs", "api", "-X", "PATCH", "/repos/tester/r/pulls/1")
            self.ok("unit", "git-obs", "api", "/repos/o/r/pulls/1")
        finally:
            os.remove(f"{self.gates}/submit_factory")

    def test_branch_target_must_be_home(self):
        self.blocked("unit", "osc", "branch", "graphics", "tiff", "devel:tools")
        self.blocked("functional", "osc", "branch", "graphics", "tiff", "devel:tools")

    def test_ci_with_path_argument(self):
        foreign = f"{self.tmp}/co/home:tester:branches:graphics/tiff"
        path = f"{self.tmp}/co/home:tester:branches:graphics"
        self.ok("unit", "osc", "ci", "-m", "x", path)
        other = f"{self.tmp}/co/foreign"
        os.makedirs(f"{other}/.osc")
        open(f"{other}/.osc/_project", "w").write("graphics")
        self.blocked("unit", "osc", "ci", "-m", "x", other)

    def test_delete_requests(self):
        for c in ("deletereq", "dr", "changedevelrequest", "cr"):
            self.blocked("unit", "osc", c, "graphics", "tiff")

    def test_git_aliases_and_config_overrides(self):
        url = "gitea@src.opensuse.org:tester/tiff.git"
        self.blocked("unit", "git", "-c", "alias.p=push", "p", "origin", "main", FAKE_URL=url)
        self.blocked("unit", "git", "-c", "core.hooksPath=/tmp", "status")

    def test_submission_gate_still_closed(self):
        self.blocked("functional", "osc", "sr", "-m", "x", "graphics",
                     cwd=self.co("home:tester:branches:installed-tests:graphics"))
        self.blocked("unit", "osc", "rq", "accept", "1")


class DeploymentDefaults(unittest.TestCase):
    def test_build_rounds_match(self):
        for f in ("host/run.sh", "host/common.sh"):
            txt = open(os.path.join(HERE, f)).read()
            self.assertIn('OBS_ROUNDS:-2', txt, f)
        txt = open(os.path.join(HERE, "bin", "orchestrate.py")).read()
        self.assertIn('"obs_rounds": int(E.get("OBS_ROUNDS", 2))', txt)


class Approvals(unittest.TestCase):
    def test_approval_text(self):
        import importlib.util
        old = dict(os.environ)
        os.environ.update(BASE_ENV, ENABLER_MODE="unit", ENABLER_RESULTS=os.devnull)
        try:
            spec = importlib.util.spec_from_file_location("rq", os.path.join(HERE, "host", "requests.py"))
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
        finally:
            os.environ.clear()
            os.environ.update(old)
            import sys
            sys.modules.pop("enabler_mode", None)   # its MODE is fixed at import
        for t in ("merge ok", "LGTM", "approved", "ok to merge", "+1", "fine by me",
                  "looks good", "ship it", "@autobuild-review : approve\n\nLGTM", "ok"):
            self.assertTrue(m.is_approval(t), t)
        for t in ("Merge ok, but why does the test fail?", "Why prove at all?",
                  "Since the suite runs 10 minutes, is this worth it?", ""):
            self.assertFalse(m.is_approval(t), t)


class HostModeSelection(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.conf = f"{self.tmp}/enabler.conf"
        open(self.conf, "w").write(textwrap.dedent(f"""\
            OBS_USER=tester
            ENABLER_DATA={self.tmp}/unit-data
            ENABLER_DATA_FUNCTIONAL={self.tmp}/func-data
            IBS_API=https://api.ibs.example
            IBS_GITEA=gitea.ibs.example
            IBS_TEA_LOGIN=ibs
            """))

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def common(self, *args, conf=None, **env):
        script = ('source host/common.sh; echo "mode=$ENABLER_MODE data=$data '
                  'results=$(basename "$RESULTS") list=$LIST c=$(cname a+b) v=$(vname a) '
                  'args=$* env=$ENABLER_DATA"')
        e = dict(BASE_ENV, ENABLER_CONF=conf or self.conf, HOME=self.tmp, **env)
        x = subprocess.run(["bash", "-c", script, "_", *args], cwd=HERE, env=e,
                           capture_output=True, text=True)
        return x.returncode, (x.stdout + x.stderr).strip()

    def test_default_is_unit(self):
        rc, out = self.common("p1", "p2")
        self.assertEqual(rc, 0, out)
        self.assertIn(f"mode=unit data={self.tmp}/unit-data results=results "
                      "list=sle15_fix_order.csv c=te-a_b v=te-work-a args=p1 p2", out)

    def test_functional_flag_anywhere(self):
        rc, out = self.common("p1", "--mode", "functional", "p2")
        self.assertEqual(rc, 0, out)
        self.assertIn(f"mode=functional data={self.tmp}/func-data results=results-functional "
                      f"list=tests_fix_order.csv c=tf-a_b v=tf-work-a args=p1 p2 "
                      f"env={self.tmp}/func-data", out)

    def test_flag_after_double_dash_is_kept(self):
        rc, out = self.common("--", "--mode", "functional")
        self.assertIn("mode=unit", out)
        self.assertIn("args=-- --mode functional", out)

    def test_env_mode(self):
        rc, out = self.common("p", ENABLER_MODE="functional")
        self.assertIn("mode=functional", out)

    def test_functional_needs_its_data_dir(self):
        conf = f"{self.tmp}/c2"
        open(conf, "w").write(open(self.conf).read().replace("ENABLER_DATA_FUNCTIONAL=", "X="))
        rc, out = self.common("--mode=functional", conf=conf)
        self.assertNotEqual(rc, 0)
        self.assertIn("ENABLER_DATA_FUNCTIONAL", out)

    def test_same_data_dir_refused(self):
        conf = f"{self.tmp}/c3"
        open(conf, "w").write(open(self.conf).read().replace("func-data", "unit-data"))
        rc, out = self.common("--mode", "functional", conf=conf)
        self.assertNotEqual(rc, 0)

    def test_unknown_mode(self):
        rc, out = self.common("--mode", "bogus")
        self.assertEqual(rc, 2)

    def test_integration_mode_needs_its_data(self):
        rc, out = self.common("--mode", "integration")
        self.assertNotEqual(rc, 0)
        self.assertIn("ENABLER_DATA_INTEGRATION", out)

    def test_integration_mode(self):
        conf = f"{self.tmp}/conf-int"
        open(conf, "w").write(open(self.conf).read() +
                              f"ENABLER_DATA_INTEGRATION={self.tmp}/int-data\n")
        rc, out = self.common("p1", "--mode", "integration", conf=conf)
        self.assertEqual(rc, 0, out)
        self.assertIn(f"mode=integration data={self.tmp}/int-data "
                      "results=results-integration list=integration_order.csv "
                      "c=ti-a_b v=ti-work-a args=p1", out)

    def test_only_mode(self):
        rc, out = self.common("--mode", "functional", ENABLER_ONLY_MODE="unit")
        self.assertEqual(rc, 2, out)
        rc, out = self.common("p", ENABLER_ONLY_MODE="unit", ENABLER_MODE="functional")
        self.assertIn("mode=unit", out)

    def test_default_phases(self):
        script = 'source host/common.sh; echo "$DEFAULT_PHASES"'
        e = dict(BASE_ENV, ENABLER_CONF=self.conf, HOME=self.tmp)
        out = [subprocess.run(["bash", "-c", script, "_", *a], cwd=HERE, env=e,
                              capture_output=True, text=True).stdout.strip()
               for a in ((), ("--mode", "functional"))]
        self.assertEqual(out, ["factory,sle", "factory"])

    def test_python_tools_take_the_conf_mode(self):
        conf = f"{self.tmp}/conf-mode"
        open(conf, "w").write(f"ENABLER_MODE=functional\nENABLER_DATA={self.tmp}/u\n"
                              f"ENABLER_DATA_FUNCTIONAL={self.tmp}/f\n")
        code = ("import sys; sys.path.insert(0, 'host'); import enabler_mode as m; "
                "import os; print(m.MODE, m.RES.split('/')[-1], os.environ.get('ENABLER_DATA_FUNCTIONAL'))")
        x = subprocess.run([sys.executable, "-c", code], cwd=HERE,
                           env={k: v for k, v in BASE_ENV.items() if k != "ENABLER_MODE"}
                           | {"ENABLER_CONF": conf}, capture_output=True, text=True)
        self.assertEqual(x.stdout.strip(), f"functional results-functional {self.tmp}/f", x.stderr)
        x = subprocess.run([sys.executable, "-c", code, "--mode", "unit"], cwd=HERE,
                           env={k: v for k, v in BASE_ENV.items() if k != "ENABLER_MODE"}
                           | {"ENABLER_CONF": conf}, capture_output=True, text=True)
        self.assertEqual(x.stdout.split()[0], "unit")

    def test_python_tools(self):
        code = "import sys; sys.path.insert(0, 'host'); import enabler_mode as m; print(m.MODE, m.RES.split('/')[-1], sys.argv[1:])"
        x = subprocess.run([sys.executable, "-c", code, "a", "--mode", "functional", "-v"],
                           cwd=HERE, env=dict(BASE_ENV), capture_output=True, text=True)
        self.assertEqual(x.stdout.strip(), "functional results-functional ['a', '-v']", x.stderr)
        x = subprocess.run([sys.executable, "-c", code, "a"], cwd=HERE,
                           env=dict(BASE_ENV), capture_output=True, text=True)
        self.assertEqual(x.stdout.strip(), "unit results ['a']", x.stderr)

FAKE_BUILD_OSC = r"""#!/bin/bash
# Stand-in for "osc build": records its arguments, checks the generated
# spec, and runs the %build part (the command file) like the VM would.
printf '%s\n' "$@" > "$FAKE_ARGS"
grep -q '^BuildRequires:  examplepkg-tests$' enabler-runtime-check.spec || { echo "no BuildRequires"; exit 1; }
echo "[   1s] RUNTIME-TEST COMMAND-BEGIN"
rc=0
bash runtime-cmd.sh 2>&1 | sed 's/^/[   2s] /'
rc=${PIPESTATUS[0]}
echo "[   3s] RUNTIME-TEST COMMAND-RC $rc"
exit $rc
"""


class RuntimeTestTool(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.makedirs(f"{self.tmp}/fakebin")
        open(f"{self.tmp}/fakebin/osc", "w").write(FAKE_BUILD_OSC)
        os.chmod(f"{self.tmp}/fakebin/osc", 0o755)
        self.rpms = f"{self.tmp}/rpms"
        os.makedirs(self.rpms)
        for f in ("examplepkg-1-0.x86_64.rpm", "examplepkg-tests-1-0.x86_64.rpm",
                  "examplepkg-1-0.src.rpm", "examplepkg-debuginfo-1-0.x86_64.rpm"):
            open(f"{self.rpms}/{f}", "w").write(f)
        self.co = f"{self.tmp}/co"
        os.makedirs(f"{self.co}/.osc")
        open(f"{self.co}/.osc/_project", "w").write("home:tester:branches:installed-tests:graphics")
        open(f"{self.co}/.osc/_apiurl", "w").write("https://api.opensuse.org")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def run_tool(self, *cmd):
        env = dict(BASE_ENV, PATH=f"{self.tmp}/fakebin:" + os.environ["PATH"],
                   RUNTIME_WORK_ROOT=f"{self.tmp}/work", ENABLER_PHASE_DIR=f"{self.tmp}/phase",
                   BUILD_SLOTS="0", FAKE_ARGS=f"{self.tmp}/args")
        x = subprocess.run([os.path.join(HERE, "bin", "runtime-test"), "openSUSE_Tumbleweed",
                            "x86_64", self.rpms, "--install", "examplepkg-tests", "--", *cmd],
                           cwd=self.co, env=env, capture_output=True, text=True)
        return x.returncode, x.stdout + x.stderr

    def test_green_run(self):
        rc, out = self.run_tool("sh", "-c", 'echo "it\'s ok"; echo "SUMMARY: pass=3 fail=0 skip=1"')
        self.assertEqual(rc, 0, out)
        self.assertIn("RUNTIME-TEST RESULT ok=yes rc=0 pass=3 fail=0 skip=1", out)
        args = open(f"{self.tmp}/args").read().split("\n")
        self.assertIn("--alternative-project=home:tester:branches:installed-tests:graphics", args)
        self.assertIn("--local-package", args)
        self.assertIn("--nochecks", args)
        prefer = [a for a in args if a.startswith("--prefer-pkgs=")][0].split("=", 1)[1]
        log = [l for l in out.splitlines() if l.startswith("full log: ")][0][10:]
        txt = open(log).read()
        self.assertTrue(txt.startswith("RUNTIME-TEST v1\n"))
        self.assertIn("it's ok", txt)
        self.assertNotIn("src.rpm", txt.split("----- osc build log")[0])
        self.assertNotIn("debuginfo", txt.split("----- osc build log")[0])
        self.assertFalse(os.path.exists(prefer), "scratch directory not cleaned up")
        self.assertEqual(open(f"{self.tmp}/phase/runtime_count").read().strip(), "1")

    def test_failing_command(self):
        rc, out = self.run_tool("sh", "-c", 'echo "SUMMARY: pass=3 fail=1 skip=0"; exit 1')
        self.assertEqual(rc, 1, out)
        self.assertIn("ok=no", out)

    def test_zero_tests(self):
        rc, out = self.run_tool("true")
        self.assertEqual(rc, 1, out)
        self.assertIn("no SUMMARY line", out)

    def test_needs_a_checkout(self):
        shutil.rmtree(f"{self.co}/.osc")
        rc, out = self.run_tool("true")
        self.assertEqual(rc, 2, out)


if __name__ == "__main__":
    unittest.main()
