#!/usr/bin/python3
"""Build skills/ from the sanitized copies committed in skills-src/.

Used by host/build-skills.sh when no external source is configured:
opensuse-packaging is vendored, already sanitized (see its PROVENANCE and
LICENSE), and upstream-tests-packaging ships in this repository.
"""
import hashlib
import os
import shutil
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, "skills")
NAMES = ("opensuse-packaging", "upstream-tests-packaging")


def files(root):
    for d, _, fs in os.walk(root):
        for f in sorted(fs):
            p = os.path.join(d, f)
            yield p, os.path.relpath(p, OUT)


def main():
    for n in NAMES:
        src = os.path.join(HERE, "skills-src", n)
        if not os.path.isdir(src):
            sys.exit(f"missing vendored skill {src}")
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT)
    for n in NAMES:
        shutil.copytree(os.path.join(HERE, "skills-src", n), os.path.join(OUT, n),
                        ignore=shutil.ignore_patterns("PROVENANCE"))
    lines = []
    for p, rel in files(OUT):
        with open(p, "rb") as f:
            lines.append((rel, hashlib.sha256(f.read()).hexdigest()))
    with open(os.path.join(OUT, "MANIFEST.sha256"), "w") as f:
        for rel, h in sorted(lines):
            f.write(f"{h}  {rel}\n")
    prov = ["vendored from skills-src/ in this repository; sanitized"]
    for n in NAMES:
        p = os.path.join(HERE, "skills-src", n, "PROVENANCE")
        if os.path.exists(p):
            prov += [open(p).read().strip()]
        else:
            prov += [f"{n}: skills-src/ in this repository"]
    with open(os.path.join(OUT, "PROVENANCE"), "w") as f:
        f.write("\n".join(prov) + "\n")
    print(f"vendored skills/ from skills-src ({len(lines)} files)")


if __name__ == "__main__":
    main()
