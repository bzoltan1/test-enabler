#!/usr/bin/python3
"""Post a reviewed reply draft as the person: host/respond.sh --post PKG.

Prints the draft, then posts it with osc or git-obs. The guards do not
apply here: this is a person's action, on the reviewed text.
"""
import datetime as dt
import json
import os
import re
import subprocess
import sys


def main():
    plan = json.load(open(sys.argv[1]))
    if plan.get("posted"):
        sys.exit(f"already posted: {sys.argv[1]}")
    if not plan.get("approved"):
        print("WARNING: the reply review did not approve this draft.")
    text = open(plan["file"]).read().strip()
    print(f"--- reply to {plan['url']}" + (f" (in reply to comment {plan['parent']})"
                                           if plan.get("parent") else ""))
    print(text)
    print("---")
    url = plan["url"]
    m = re.search(r"https?://([^/\s]+)/request/show/(\d+)", url)
    if m:
        api = "https://api.opensuse.org" if "opensuse.org" in m.group(1) else os.environ["IBS_API"]
        cmd = ["osc", "-A", api, "comment", "create", "-c", text]
        if plan.get("parent"):
            cmd += ["-p", str(plan["parent"])]
        cmd += ["request", m.group(2)]
    else:
        host, owner, repo, n = re.search(
            r"https?://([^/\s]+)/([^/\s]+)/([^/\s]+)/pulls/(\d+)", url).groups()
        login = os.environ.get("OBS_TEA_LOGIN", "opensuse") if host == "src.opensuse.org" \
            else os.environ["IBS_TEA_LOGIN"]
        cmd = ["git-obs", "-G", login, "pr", "comment", "-m", text, f"{owner}/{repo}#{n}"]
    x = subprocess.run(cmd, capture_output=True, text=True)
    print((x.stdout + x.stderr).strip()[-400:])
    if x.returncode == 0:
        plan.update(posted=True, posted_by="person",
                    posted_at=dt.datetime.now(dt.timezone.utc).isoformat())
        json.dump(plan, open(sys.argv[1], "w"), indent=1)
        json.dump({"url": url, "when": plan["posted_at"], "text": text},
                  open(os.path.join(os.path.dirname(sys.argv[1]), "posted.json"), "w"), indent=1)
        print("posted")
    return x.returncode


if __name__ == "__main__":
    sys.exit(main())
