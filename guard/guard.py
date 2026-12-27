#!/usr/bin/python3
"""Submission gate in front of osc, git, git-obs, tea, gh and the openQA tools.

Installed as /opt/enabler/guard/{osc,git,git-obs,tea,gh,openqa-*}. It blocks:
- gh writes of any kind and openQA writes and clones: agents read GitHub and
  openQA; the integration orchestrator writes from their files
- git push in the integration mode (the orchestrator pushes)
- any write outside home:$OBS_USER* projects and $OBS_USER/* git forks
- request creation until the orchestrator opened the gate for that
  target (after review approval; SLE only after the Factory request)
- request accept/decline and other maintainer actions, always
- posting, editing or deleting comments: replies are drafted, reviewed and
  posted by the orchestrator (or by a person), never by an agent
- work of the other mode: the functional-test mode (ENABLER_MODE=
  functional) writes only home:$OBS_USER:branches:installed-tests:*
  projects and installed-tests* git branches; the unit mode never
  writes those. Neither may supersede or revoke the other's requests.
Everything else is passed through to the real binary.
"""
import os
import re
import sys

USER = os.environ.get("OBS_USER") or sys.exit("ENABLER GUARD: OBS_USER is not set")
GATES = os.environ.get("ENABLER_GATES", "/work/.gates")
REAL = {"osc": "/usr/bin/osc", "git": "/usr/bin/git",
        "git-obs": "/usr/bin/git-obs", "tea": "/usr/bin/tea", "gh": "/usr/bin/gh",
        "openqa-cli": "/usr/bin/openqa-cli", "openqa-clone-job": "/usr/bin/openqa-clone-job",
        "openqa-clone-custom-git-refspec": "/usr/bin/openqa-clone-custom-git-refspec",
        "openqa-client": "/usr/bin/openqa-client"}
GH_TOKEN_FILE = os.path.expanduser("~/.config/enabler/github.token")
IBS_HOST = os.environ.get("IBS_API", "").split("://")[-1].rstrip("/")
IBS = tuple(x for x in (IBS_HOST, "ibs") if x)
IBS_GITEA = os.environ.get("IBS_GITEA", "")
IBS_TEA_LOGIN = os.environ.get("IBS_TEA_LOGIN", "")
MODE = os.environ.get("ENABLER_MODE", "unit")
FT_PREFIX = f"home:{USER}:branches:installed-tests:"
FT_BRANCH = "installed-tests"


def block(msg):
    sys.stderr.write(f"ENABLER GUARD BLOCKED: {msg}\n")
    log = os.environ.get("ENABLER_GUARD_LOG")
    if log:
        with open(log, "a") as f:
            f.write(" ".join(sys.argv) + f"  # {msg}\n")
    sys.exit(97)


def own_mode_project(prj):
    """May this mode write prj? Projects outside home:USER are judged elsewhere."""
    if not prj or not prj.startswith(f"home:{USER}"):
        return True
    ft = prj.startswith(FT_PREFIX) or prj == FT_PREFIX[:-1]
    return ft if MODE == "functional" else not ft


def check_mode_project(prj, what):
    if own_mode_project(prj):
        return
    if MODE == "functional":
        block(f"{what} {prj}: the functional-test mode writes only {FT_PREFIX}* "
              "(the rest of the home project belongs to the unit test enabler or a person)")
    block(f"{what} {prj}: {FT_PREFIX}* belongs to the installed-tests enabler")


def request_sources(api, rid):
    """Source projects of request rid, or None when it cannot be read."""
    import subprocess
    import xml.etree.ElementTree as ET
    try:
        x = subprocess.run([REAL["osc"], "-A", api, "api", f"/request/{rid}"],
                           capture_output=True, text=True, timeout=120)
        if x.returncode != 0:
            return None
        return [s.get("project") or "" for s in ET.fromstring(x.stdout).iter("source")]
    except Exception:
        return None


def check_mode_request(api, rid, what):
    """Superseding or revoking is allowed only on this mode's own requests."""
    if not re.match(r"^\d+$", rid or ""):
        block(f"{what}: cannot tell which request ({rid!r})")
    srcs = request_sources(api, rid)
    if srcs is None:
        block(f"{what} {rid}: cannot read the request to check whose it is; retry later")
    for prj in srcs:
        if not own_mode_project(prj):
            block(f"{what} {rid}: it comes from {prj}, which belongs to the other "
                  "enabler mode")


def gate_open(name):
    return os.path.exists(os.path.join(GATES, name))


def find_up(fname, start="."):
    d = os.path.abspath(start)
    while True:
        p = os.path.join(d, ".osc", fname)
        if os.path.exists(p):
            return open(p).read().strip()
        if d == "/":
            return None
        d = os.path.dirname(d)


def osc(args):
    if any(a in ("-h", "--help") for a in args) or (args and args[0] == "help"):
        os.execv(REAL["osc"], ["osc"] + args)
    api = None
    rest = []
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-A", "--apiurl") and i + 1 < len(args):
            api = args[i + 1]
            i += 2
            continue
        if a.startswith("--apiurl="):
            api = a.split("=", 1)[1]
        elif a.startswith("-A") and len(a) > 2:
            api = a[2:]
        else:
            rest.append(a)
        i += 1
    if api is None:
        api = find_up("_apiurl") or "https://api.opensuse.org"
    is_ibs = any(x in api for x in IBS)
    target = "sle" if is_ibs else "factory"
    VALUE_OPTS = {"-m", "--message", "-F", "--file", "-a", "--attribute", "-r", "--repo",
                  "-p", "--project", "-P", "-s", "--state", "-t", "--type", "-d", "--data",
                  "-T", "--title", "-e", "-X", "--method", "-u", "--user", "-x", "-k", "-M",
                  "--multibuild-package", "--root", "--jobs", "--vm-type", "--vm-memory",
                  "--vm-disk-size", "-f", "--linkrev", "--add-repositories-block",
                  "--add-repositories-rebuild"}
    words, skip = [], False
    for a in rest:
        if skip:
            skip = False
            continue
        if a in VALUE_OPTS:
            skip = True
            continue
        if not a.startswith("-"):
            words.append(a)
    cmd = words[0] if words else ""
    pos = words[1:]
    if cmd == "meta":
        # meta has boolean -e/-c/-R/-f/--delete and value options that the
        # generic parser above cannot tell apart. Reparse it so the project
        # after the options is the target, not a message or file argument.
        meta_value_opts = {"-a", "--attribute", "-F", "--file", "-r", "--revision",
                          "-m", "--message", "-s", "--set", "--add"}
        words, skip = [], False
        for a in rest:
            if skip:
                skip = False
                continue
            if a in meta_value_opts:
                skip = True
                continue
            if not a.startswith("-"):
                words.append(a)
        pos = words[1:]

    if cmd == "api":
        method, data = "GET", False
        for i, a in enumerate(rest):
            if a in ("-X", "--method") and i + 1 < len(rest):
                method = rest[i + 1].upper()
            elif a.startswith("--method="):
                method = a.split("=", 1)[1].upper()
            elif a.startswith("-X") and len(a) > 2:
                method = a[2:].upper()
            elif a in ("-d", "--data", "-f", "--file") or a.startswith(("--data=", "--file=")):
                data = True
        if method not in ("GET", "HEAD") or data:
            path = next((a for a in pos if a.startswith("/")), "")
            joined = path + " " + " ".join(rest)
            if "/request" in path:
                # Creating a request is the only request write an agent may
                # do; anything that names an existing request or changes its
                # state (accept, decline, revoke, supersede, reviews) is a
                # maintainer action, on the command line and through the API.
                if re.search(r"/request/\d+", path) or re.search(
                        r"cmd=(changestate|addreview|setpriority|setincident|createincident|"
                        r"modifyreview)", joined):
                    block(f"'osc api -X {method} {path}': request state changes are maintainer "
                          "actions and are never allowed")
                if not gate_open(f"submit_{target}"):
                    block(f"{target} submission gate is closed (osc api {path})")
            elif not re.match(rf"^/(source|build|published)/home:{re.escape(USER)}(:|/|$)", path):
                block(f"'osc api -X {method} {path}': writes only to home:{USER}*")
            else:
                check_mode_project(path.split("/")[2], f"'osc api -X {method}'")
    never = {"rdelete", "undelete", "release", "setdevelproject",
             "createincident", "lock", "unlock",
             "deletereq", "deleterequest", "dr", "changedevelrequest", "changedevelreq", "cr"}
    if cmd in never:
        # A branch project is shared by every package branched from the
        # same devel project. Deleting the project revokes all pending
        # requests from it, so a worker may delete only its own package,
        # never the project and never recursively.  osc rdelete syntax is
        # PROJECT [PACKAGE]; a recursive or project-only call is blocked.
        own_pkg = (
            cmd == "rdelete"
            and len(pos) >= 2
            and re.match(rf"^home:{re.escape(USER)}:branches:", pos[0])
            and not any(a in ("-r", "--recursive") for a in rest)
        )
        if not own_pkg:
            block(f"'osc {cmd}' may only delete one package in "
                  f"home:{USER}:branches:<project>, not a project")
        check_mode_project(pos[0], "'osc rdelete'")
    if cmd == "comment" and (pos[:1] or [""])[0] in ("create", "delete", "edit"):
        block(f"'osc comment {pos[0]}': agents do not post comments. Write the reply "
              "draft file named in your instructions; the orchestrator posts it after review")
    if cmd in ("rq", "request", "review"):
        sub = pos[0] if pos else ""
        if sub in ("accept", "decline", "reopen", "approve", "setincident",
                   "prioritize", "priorize", "wipe"):
            block(f"'osc {cmd} {sub}' is a maintainer action")
        if sub in ("supersede",):
            if not gate_open(f"submit_{target}"):
                block(f"{target} submission gate is closed")
        if sub in ("supersede", "revoke"):
            check_mode_request(api, pos[1] if len(pos) > 1 else "", f"'osc {cmd} {sub}'")
    if cmd in ("sr", "submitreq", "submitrequest", "submitpac", "creq",
               "createrequest", "mr", "maintenancerequest", "aggregatepac"):
        if not gate_open(f"submit_{target}"):
            block(f"{target} submission gate is closed. Do not submit; "
                  "write the planned command and message to the plan file "
                  "named in your instructions.")
        if cmd in ("mr", "maintenancerequest"):
            src = pos[0] if pos else find_up("_project")
        else:
            src = pos[0] if len(pos) >= 3 else find_up("_project")
        check_mode_project(src or "", f"'osc {cmd}' from")
        for i, a in enumerate(rest):
            rid = None
            if a in ("-s", "--supersede"):
                rid = rest[i + 1] if i + 1 < len(rest) else ""
            elif a.startswith("--supersede="):
                rid = a.split("=", 1)[1]
            if rid is not None:
                check_mode_request(api, rid, f"'osc {cmd} --supersede'")
    if cmd in ("branch", "br", "bco", "getpac", "mbranch", "maintainbranch"):
        multi = cmd in ("mbranch", "maintainbranch")
        tgt = (pos[1] if len(pos) >= 2 else "") if multi else (pos[2] if len(pos) >= 3 else "")
        if cmd == "getpac" or not tgt:
            if MODE == "functional":
                block(f"'osc {cmd}' without a target project would use the unit test "
                      f"enabler's default branch project; give {FT_PREFIX}<source project> "
                      "as the target project")
        else:
            if not tgt.startswith(f"home:{USER}"):
                block(f"'osc {cmd}' into {tgt}: only home:{USER}* projects")
            check_mode_project(tgt, f"'osc {cmd}' into")
    if cmd in ("ci", "commit", "checkin", "addremove", "ar", "rremove"):
        projects = set()
        if cmd == "rremove":
            projects.add(pos[0] if pos else "")
        else:
            p = find_up("_project")
            if p:
                projects.add(p)
            for a in pos:
                if os.path.isdir(a):
                    projects.add(find_up("_project", a) or "")
        for prj in projects:
            if prj and not prj.startswith(f"home:{USER}"):
                block(f"commit to {prj}: only home:{USER}* is writable")
            check_mode_project(prj or "", f"'osc {cmd}' to")
    writes_meta = cmd == "meta" and any(
        a in ("-e", "--edit", "-F", "--file", "-c", "--create", "-R",
              "--remove-linking-repositories", "-s", "--set", "--add",
              "--delete", "-d", "--data")
        or a.startswith(("--file=", "--set=", "--add=")) for a in rest)
    if cmd in ("copypac", "linkpac", "setlinkrev", "detachbranch") or writes_meta:
        if cmd in ("copypac", "linkpac"):
            tgt = pos[2] if len(pos) >= 3 else ""
        elif cmd == "meta":
            tgt = pos[1] if len(pos) > 1 else (find_up("_project") or "")
        else:
            tgt = pos[0] if pos else (find_up("_project") or "")
        if not tgt.startswith(f"home:{USER}"):
            block(f"'osc {cmd}' targeting {tgt or '?'} is not allowed")
        check_mode_project(tgt, f"'osc {cmd}' targeting")
    os.execv(REAL["osc"], ["osc"] + args)


GIT_VALUE_OPTS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace",
                  "--exec-path", "--config-env"}


def git(args):
    # Global options come before the subcommand; "-C dir" and "-c k=v"
    # take a value that is not the subcommand.
    glob_opts, i = [], 0
    while i < len(args) and args[i].startswith("-"):
        glob_opts.append(args[i])
        if args[i] in GIT_VALUE_OPTS and i + 1 < len(args):
            glob_opts.append(args[i + 1])
            i += 1
        i += 1
    cmd = args[i] if i < len(args) else ""
    if any(a in ("-c", "--config-env") for a in glob_opts) or \
            any(a.startswith(("alias.", "core.hookspath")) for a in glob_opts):
        block("git -c overrides (alias.*, core.hooksPath) are not allowed")
    if cmd and cmd not in ("push",) and not cmd.startswith("-"):
        import subprocess
        r = subprocess.run([REAL["git"]] + glob_opts + ["config", "--get", f"alias.{cmd}"],
                           capture_output=True, text=True)
        if r.stdout.strip().startswith("push"):
            cmd = "push"
    if cmd == "push" and MODE == "integration":
        block("git push: in the integration mode the orchestrator pushes your committed "
              "branch; commit and finish the step")
    if cmd == "push":
        import subprocess
        real = [REAL["git"]] + glob_opts
        sub = args[i + 1:]
        pos, skip = [], False
        for a in sub:
            if skip:
                skip = False
            elif a in ("-o", "--push-option", "--repo", "--receive-pack", "--exec"):
                skip = True
            elif not a.startswith("-"):
                pos.append(a)
        remote = pos[0] if pos else "origin"
        url = remote
        if "://" not in remote and "@" not in remote:
            r = subprocess.run(real + ["remote", "get-url", "--push", remote],
                               capture_output=True, text=True)
            url = r.stdout.strip()
        hosts = "|".join(re.escape(h) for h in ("src.opensuse.org", IBS_GITEA) if h)
        m = re.search(rf"(?:{hosts})[:/]+([^/]+)/", url)
        if not m or m.group(1) != USER:
            block(f"push to {url or remote}: only {USER}/* forks are writable")
        if any(a in ("--all", "--mirror", "--branches") for a in sub) and MODE == "functional":
            block("push --all/--mirror: push only the installed-tests branch")
        dests = []
        for spec in pos[1:] or ["HEAD"]:
            spec = spec.lstrip("+")
            dst = spec.split(":", 1)[1] if ":" in spec else spec
            if dst in ("", "HEAD"):
                r = subprocess.run(real + ["rev-parse", "--abbrev-ref", "HEAD"],
                                   capture_output=True, text=True)
                dst = r.stdout.strip()
            dests.append(dst.removeprefix("refs/heads/"))
        for dst in dests:
            ft = dst.startswith(FT_BRANCH)
            if MODE == "functional" and not ft:
                block(f"push to branch {dst!r}: the functional-test mode pushes only "
                      f"{FT_BRANCH}* branches")
            if MODE != "functional" and ft:
                block(f"push to branch {dst!r}: {FT_BRANCH}* branches belong to the "
                      "installed-tests enabler")
    os.execv(REAL["git"], ["git"] + args)


def gitea_cli(prog, args):
    if any(a in ("-h", "--help") for a in args) or (args and args[0] == "help"):
        os.execv(REAL[prog], [prog] + args)
    joined = " ".join(args)
    # The subcommand words, not option values: a PR description may
    # contain the word "comment".
    words, skip = [], False
    for x in args:
        if skip:
            skip = False
        elif x in ("-G", "--gitea-login", "--gitea-config", "-m", "--message", "--title",
                   "--description", "-d", "--login", "-l", "--repo", "-r", "-o", "--output"):
            skip = True
        elif not x.startswith("-"):
            words.append(x)
    sub = words[:2]
    if (sub[:1] and sub[0] in ("comment", "comments")) or \
            (len(sub) == 2 and sub[0] in ("pr", "pull", "pulls") and
             sub[1] in ("comment", "comments", "review", "approve", "reject")):
        block(f"'{prog} {joined[:60]}': agents do not post comments or reviews. Write the "
              "reply draft file named in your instructions; the orchestrator posts it")
    if sub[:1] == ["api"]:
        method = "GET"
        m = re.search(r"(?:-X|--method)[ =]?(\w+)", joined, re.I)
        if m:
            method = m.group(1).upper()
        if re.search(r"(?:^|\s)(--data|-d|-F|--form|-T|--upload-file)\b", joined):
            method = method if method != "GET" else "POST"
        path = next((x for x in args if x.startswith("/")), "")
        if method not in ("GET", "HEAD"):
            if re.search(r"/merge\b", path):
                block(f"'{prog} api' merge is a maintainer action")
            if re.search(r"/(comments|reviews)\b", path):
                block(f"'{prog} api' comment or review writes are not allowed for agents")
            if re.search(r"/pulls$", path):
                if not gate_open("submit_factory"):
                    block("PR creation is behind the factory submission gate")
            if not re.match(rf"^/repos/{re.escape(USER)}/", path):
                block(f"'{prog} api -X {method} {path}': writes only under /repos/{USER}/")
    creating = re.search(r"\b(pr|pulls?)\s+(create|new|open)\b", joined) or \
        re.search(r"\b(pr|pulls?)\s+(merge|approve|close|reopen)\b", joined)
    if creating:
        if re.search(r"\b(merge|approve|close|reopen)\b", joined):
            block(f"'{prog} {joined}' is a maintainer action")
        host_sle = bool((IBS_TEA_LOGIN and IBS_TEA_LOGIN in args) or
                        (IBS_GITEA and IBS_GITEA in joined))
        host_obs = False
        if not host_sle:
            if os.path.exists(".git"):
                import subprocess
                r = subprocess.run([REAL["git"], "remote", "-v"], capture_output=True, text=True)
                host_sle = bool(IBS_GITEA) and IBS_GITEA in r.stdout and "src.opensuse.org" not in r.stdout
                host_obs = "src.opensuse.org" in r.stdout
            if not (host_sle or host_obs):
                block(f"'{prog} pr create' outside a checkout: pass the host login (-G) so "
                      "the right submission gate is checked")
        target = "sle" if host_sle else "factory"
        if not gate_open(f"submit_{target}"):
            block(f"{target} submission gate is closed. Do not open a PR; "
                  "write the plan file instead.")
    os.execv(REAL[prog], [prog] + args)


GH_READ = {("pr", "view"), ("pr", "list"), ("pr", "diff"), ("pr", "checks"), ("pr", "status"),
           ("issue", "view"), ("issue", "list"), ("repo", "view"), ("label", "list"),
           ("run", "view"), ("run", "list"), ("release", "view"), ("release", "list"),
           ("auth", "status"), ("search", "prs"), ("search", "issues"), ("search", "code"),
           ("search", "commits"), ("search", "repos")}
GH_VALUE_OPTS = {"-R", "--repo", "-q", "--jq", "-t", "--template", "--json", "-H", "--header",
                 "-L", "--limit", "-s", "--state", "-A", "--author", "-S", "--search",
                 "-B", "--base", "--head", "-l", "--label", "--hostname"}


def gh(args):
    """GitHub CLI for agents: read only. The orchestrator writes from files."""
    words, skip = [], False
    for a in args:
        if skip:
            skip = False
        elif a in GH_VALUE_OPTS:
            skip = True
        elif not a.startswith("-"):
            words.append(a)
    joined = " ".join(args)
    if words[:1] == ["api"]:
        m = re.search(r"(?:^|\s)(?:-X|--method)[ =]?(\w+)", joined)
        method = m.group(1).upper() if m else "GET"
        writes = re.search(r"(?:^|\s)(-f|-F|--field|--raw-field|--input)(?:[ =]|$)", joined)
        if method not in ("GET", "HEAD") or writes:
            block(f"'gh {joined[:80]}': agents only read GitHub. Write the file your step "
                  "names (PR body, reply draft, plan); the orchestrator publishes it")
        if any(w == "graphql" for w in words[1:2]):
            block("'gh api graphql' is not allowed for agents; use REST GET paths")
    elif tuple(words[:2]) not in GH_READ:
        block(f"'gh {joined[:80]}': agents only read GitHub (pr view/diff/checks/list, "
              "api GET). The orchestrator pushes, opens and edits PRs, labels, requests "
              "reviewers and posts the reviewed replies")
    env = dict(os.environ)
    try:
        env.setdefault("GH_TOKEN", open(GH_TOKEN_FILE).read().strip())
    except OSError:
        pass
    env["GH_PROMPT_DISABLED"] = "1"
    os.execve(REAL["gh"], ["gh"] + args, env)


def openqa(prog, args):
    """openQA tools for agents: API reads only; clones come from vr_plan.json."""
    if prog != "openqa-cli":
        block(f"'{prog}': agents never clone or schedule openQA jobs. Put the job in "
              "vr_plan.json; the orchestrator clones it with _GROUP_ID=0")
    words = [a for a in args if not a.startswith("-")]
    sub = words[0] if words else ""
    joined = " ".join(args)
    if sub not in ("api", "monitor", "archive", "--help", "help", ""):
        block(f"'openqa-cli {sub}': agents only read openQA (openqa-cli api GET)")
    if sub == "api":
        m = re.search(r"(?:^|\s)(?:-X|--method)[ =]?(\w+)", joined)
        method = m.group(1).upper() if m else "GET"
        if method not in ("GET", "HEAD") or re.search(
                r"(?:^|\s)(-d|--data|--data-file|-f|--form|-j|--json|--param-file)(?:[ =]|$)",
                joined):
            block(f"'openqa-cli {joined[:80]}': agents only read openQA; restart, cancel, "
                  "comment and clone are done by the orchestrator from your files")
    os.execv(REAL[prog], [prog] + args)


def main():
    prog = os.path.basename(sys.argv[0])
    args = sys.argv[1:]
    if prog == "osc":
        osc(args)
    elif prog == "git":
        git(args)
    elif prog in ("git-obs", "tea"):
        gitea_cli(prog, args)
    elif prog == "gh":
        gh(args)
    elif prog.startswith("openqa-"):
        openqa(prog, args)
    else:
        block(f"unknown wrapper {prog}")


if __name__ == "__main__":
    main()
