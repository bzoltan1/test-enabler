#!/usr/bin/python3
"""Keep a standalone <name>-tests package in sync with its upstream package.

The tests package is pinned to the upstream version: its Version, its Source
and its runtime Requires use %{version}. When upstream moves, the tests
package must be bumped to the same version or it stops building, loudly. This
tool performs that bump.

    host/sync-tests-version.sh <project>/<tests-pkg> [--upstream PRJ/PKG]
                               [--to VERSION] [--apply] [--submit]

The upstream package defaults to the same project with the trailing -tests
removed from the package name. The default is a dry run: it prints the plan.
--apply copies the matching upstream tarball into the package, updates Version
and .changes, and commits. --submit also creates a submit request from the
devel project to openSUSE:Factory.

Only the mechanical bump is automated. If the upstream tarball is not in the
upstream package, or the spec needs a change this tool does not know about, it
stops and says so rather than guessing.
"""
import argparse
import datetime
import os
import re
import shutil
import subprocess
import tempfile

API = os.environ.get("OBS_API", "https://api.opensuse.org")


def osc(*args, check=True):
    r = subprocess.run(["osc", "-A", API, *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        raise SystemExit(f"osc {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout


def split_ref(ref):
    if "/" not in ref:
        raise SystemExit(f"expected <project>/<package>, got {ref!r}")
    return ref.split("/", 1)


def spec_of(prj, pkg):
    return osc("cat", prj, pkg, f"{pkg}.spec")


def version(spec, where):
    m = re.search(r"^Version:\s+(\S+)", spec, re.M)
    if not m:
        raise SystemExit(f"no Version: line in {where}")
    return m.group(1)


def source_basename(spec, oldv, newv):
    for line in spec.splitlines():
        if re.match(r"^Source\d*:\s", line):
            url = line.split(":", 1)[1].strip().split()[0]
            base = url.rstrip("/").split("/")[-1]
            base = base.replace("%{version}", newv).replace(oldv, newv)
            if base:
                return base
    return None


def git_author():
    def get(k):
        r = subprocess.run(["git", "config", "--get", k],
                           capture_output=True, text=True)
        return r.stdout.strip()
    name, email = get("user.name"), get("user.email")
    if not (name and email):
        raise SystemExit("set git user.name and user.email for the .changes author")
    return name, email


def entry(pkg, upstream, newv):
    name, email = git_author()
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%a %b %e %H:%M:%S UTC %Y")
    return (f"-------------------------------------------------------------------\n"
            f"{now} - {name} <{email}>\n\n"
            f"- Update the test suite to {upstream} {newv} to stay in sync with\n"
            f"  the package.\n\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tests")
    ap.add_argument("--upstream")
    ap.add_argument("--to")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--submit", action="store_true")
    ap.add_argument("--factory", default="openSUSE:Factory")
    a = ap.parse_args()

    tprj, tpkg = split_ref(a.tests)
    uprj, upkg = split_ref(a.upstream) if a.upstream else (tprj, re.sub(r"-tests$", "", tpkg))
    if upkg == tpkg:
        raise SystemExit("the tests package and the upstream package are the same")

    up_spec = spec_of(uprj, upkg)
    t_spec = spec_of(tprj, tpkg)
    upv = version(up_spec, f"{uprj}/{upkg}")
    tv = version(t_spec, f"{tprj}/{tpkg}")
    newv = a.to or upv

    if tv == newv:
        print(f"{tprj}/{tpkg} is in sync with {uprj}/{upkg} ({tv})")
        return

    tar = source_basename(t_spec, tv, newv)
    print(f"{tprj}/{tpkg} {tv} -> {newv} (upstream {uprj}/{upkg} {upv})")
    print(f"  new upstream tarball: {tar or '<unknown>'}")
    ch = entry(tpkg, upkg, newv)
    print("  .changes entry:")
    for line in ch.rstrip().splitlines():
        print("    " + line)
    if not tar:
        raise SystemExit("cannot derive the new tarball name from the spec Source lines")
    if not a.apply:
        print("dry run; pass --apply to commit, --submit to also file a Factory request")
        return

    work = tempfile.mkdtemp(prefix="sync-tests-", dir="/tmp")
    os.chdir(work)
    try:
        osc("co", tprj, tpkg)
        co = os.path.join(work, tprj, tpkg)
        if not os.path.isdir(co):
            co = os.path.join(work, tpkg)
        if not os.path.isdir(co):
            raise SystemExit(f"checkout of {tprj}/{tpkg} not found under {work}")
        os.chdir(co)

        # The matching tarball, taken from the upstream package.
        data = osc("cat", uprj, upkg, tar)
        with open(tar, "w") as f:
            f.write(data)
        for fn in os.listdir("."):
            if fn != tar and tv in fn and re.search(r"\.(tar\.(gz|xz|bz2)|tgz)$", fn):
                osc("rm", fn)
        osc("add", tar)

        spec = open(f"{tpkg}.spec").read()
        spec = re.sub(r"^Version:\s+\S+.*$", f"Version:        {newv}", spec, count=1, flags=re.M)
        spec = re.sub(r"(?m)^(Source\d*:\s+.*?)$",
                      lambda m: m.group(1).replace(tv, newv), spec)
        open(f"{tpkg}.spec", "w").write(spec)

        open(f"{tpkg}.changes", "w").write(entry(tpkg, upkg, newv) + open(f"{tpkg}.changes").read())

        osc("ci", "-m", f"{tpkg}: update to {upkg} {newv}")
        print(f"committed {tprj}/{tpkg} at {newv}")

        if a.submit:
            out = osc("sr", "-m",
                      f"Update {tpkg} to {upkg} {newv} to stay in sync.", tprj, tpkg, a.factory)
            print(out.strip() or f"submit request created for {tprj}/{tpkg} -> {a.factory}")
    finally:
        os.chdir("/tmp")
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
