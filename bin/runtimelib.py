#!/usr/bin/python3
"""Parse the logs that bin/runtime-test writes.

Shared by runtime-test (to print its result line) and the orchestrator
(to check a worker's runtime claims and its own gate run), so both read
a log the same way.

A runtime-test log is the osc build log of a throwaway package whose
%build runs the installed test command as the unprivileged build user,
without network, after the build root installed the -tests package and
its Requires. The command output sits between two markers:

    RUNTIME-TEST COMMAND-BEGIN
    ...
    RUNTIME-TEST COMMAND-RC <n>

Counts come from the last "SUMMARY" line of that output
(`SUMMARY: pass=N fail=N skip=N`, or gnome-desktop-testing-runner's
`SUMMARY: total=N; passed=N; skipped=N; failed=N; ...`). Without one,
TAP lines (`ok` / `not ok`, `# SKIP`) are counted instead.
"""
import json
import re
import sys

MAGIC = "RUNTIME-TEST v1"
BEGIN = "RUNTIME-TEST COMMAND-BEGIN"
RC = re.compile(r"^RUNTIME-TEST COMMAND-RC (\d+)\s*$")
# osc build prefixes VM output with the elapsed time, e.g. "[  42s] ".
STAMP = re.compile(r"^\[\s*\d+s\]\s?")
SUMMARY = re.compile(r"^SUMMARY:?\s+(.*)$")
KEYS = {"pass": r"\bpass(?:ed)?=(\d+)", "fail": r"\bfail(?:ed)?=(\d+)",
        "skip": r"\bskip(?:ped)?=(\d+)"}


def clean(line):
    return STAMP.sub("", line.rstrip("\r\n"))


def parse_text(text):
    lines = [clean(x) for x in text.splitlines()]
    res = {"magic": MAGIC in lines[:5], "command_ran": False, "command_rc": None,
           "pass": None, "fail": None, "skip": None, "source": "none",
           "summary_line": None, "problems": []}
    out, inside = [], False
    for line in lines:
        if line == BEGIN:
            inside, res["command_ran"], out = True, True, []
            continue
        m = RC.match(line)
        if inside and m:
            res["command_rc"] = int(m.group(1))
            inside = False
            continue
        if inside:
            out.append(line)
    summ = [x for x in out if SUMMARY.match(x)]
    if summ:
        body = SUMMARY.match(summ[-1]).group(1)
        res["summary_line"] = summ[-1]
        res["source"] = "summary"
        for k, rx in KEYS.items():
            m = re.search(rx, body)
            res[k] = int(m.group(1)) if m else (0 if k == "skip" else None)
    else:
        ok = [x for x in out if re.match(r"^ok\b", x)]
        nok = [x for x in out if re.match(r"^not ok\b", x)]
        if ok or nok:
            res["source"] = "tap"
            skip = [x for x in ok if re.search(r"#\s*SKIP", x, re.I)]
            res.update({"pass": len(ok) - len(skip), "fail": len(nok), "skip": len(skip)})
    if not res["magic"]:
        res["problems"].append("not a runtime-test log (no RUNTIME-TEST v1 header)")
    if not res["command_ran"]:
        res["problems"].append("the test command never started (build root setup failed?)")
    elif res["command_rc"] is None:
        res["problems"].append("the test command did not finish (no COMMAND-RC marker)")
    elif res["command_rc"] != 0:
        res["problems"].append(f"the test command exited with {res['command_rc']}")
    if res["source"] == "none":
        res["problems"].append("no SUMMARY line and no TAP output: the counts are unknown")
    else:
        if not res["pass"]:
            res["problems"].append("no test passed (pass=0 or missing): an empty run is a failure")
        if res["fail"] is None:
            res["problems"].append("the SUMMARY line has no fail= count")
        elif res["fail"] > 0:
            res["problems"].append(f"{res['fail']} test(s) failed")
        if res["pass"] and res["skip"] and res["skip"] > res["pass"]:
            res["problems"].append(f"{res['skip']} test(s) skipped, more than the "
                                   f"{res['pass']} that passed: the suite is gutted")
    res["ok"] = not res["problems"]
    return res


def parse(path):
    with open(path, errors="replace") as f:
        return parse_text(f.read())


def result_line(res):
    return (f"RUNTIME-TEST RESULT ok={'yes' if res['ok'] else 'no'} "
            f"rc={res['command_rc']} pass={res['pass']} fail={res['fail']} "
            f"skip={res['skip']} source={res['source']}")


if __name__ == "__main__":
    r = parse(sys.argv[1])
    if "--json" in sys.argv:
        print(json.dumps(r, indent=1))
    else:
        print(result_line(r))
        for p in r["problems"]:
            print(f"  problem: {p}")
    sys.exit(0 if r["ok"] else 1)
