#!/usr/bin/python3
"""Who will review a submit request for a package.

For each package, find the devel package, then print the reviewers OBS will
route the request to: the package bugowner and maintainers, and the devel
project maintainers. Maintainer groups are expanded to their members, except
the broad factory-maintainers group, which is kept as a name.

    host/reviewers.sh <package>...
"""
import os
import re
import subprocess
import sys

API = os.environ.get("OBS_API", "https://api.opensuse.org")
KEEP_GROUP = {"factory-maintainers"}


def osc(*args):
    r = subprocess.run(["osc", "-A", API, *args], capture_output=True, text=True)
    return r.stdout


def sections(text):
    """Split osc maintainer output into {bugowner: [...], maintainer: [...]}."""
    out = {}
    cur = None
    for line in text.splitlines():
        m = re.match(r"^(bugowner|maintainer) of .* :\s*$", line)
        if m:
            cur = m.group(1)
            out.setdefault(cur, [])
            continue
        if not line.strip():
            cur = None
            continue
        if cur:
            out[cur].append(line.strip())
    return out


def tokens(lines):
    names, groups = [], []
    for line in lines:
        for t in re.split(r"[\s,]+", line):
            if not t or t == "-":
                continue
            if t.startswith("group:"):
                groups.append(t[len("group:"):])
            elif re.match(r"^[A-Za-z0-9_.+-]+$", t):
                names.append(t)
    return names, groups


def group_members(group):
    if group in KEEP_GROUP:
        return [f"group:{group}"]
    xml = osc("meta", "group", group)
    return re.findall(r'userid="([^"]+)"', xml) or [f"group:{group}"]


def reviewers(prj, pkg=None):
    s = sections(osc("maintainer", prj, *([pkg] if pkg else [])))
    names, groups = [], []
    for k in ("bugowner", "maintainer"):
        n, g = tokens(s.get(k, []))
        names += n
        groups += g
    out = list(dict.fromkeys(names))
    for g in dict.fromkeys(groups):
        out += group_members(g)
    return list(dict.fromkeys(out))


def main():
    if len(sys.argv) < 2:
        sys.exit("usage: host/reviewers.sh <package>...")
    for pkg in sys.argv[1:]:
        dp = osc("develproject", "openSUSE:Factory", pkg).strip().splitlines()
        if not dp:
            print(f"{pkg}: no devel project (git workflow or unknown)")
            continue
        prj, p = dp[0].split("/", 1)
        pkg_rev = reviewers(prj, p)
        prj_rev = [x for x in reviewers(prj) if x not in pkg_rev]
        print(f"{pkg} ({prj}/{p})")
        print(f"  package: {', '.join(pkg_rev) or '-'}")
        print(f"  project: {', '.join(prj_rev) or '-'}")


if __name__ == "__main__":
    main()
