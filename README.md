# test-enabler

Containerized coding agents that enable the upstream tests of openSUSE
Factory and SUSE Linux Enterprise packages, one package per container,
from implementation to a submit request or pull request ready for human
review. Three modes share the tools:

- **unit** (default): enable the upstream unit tests in `%check`;
- **functional**: ship the upstream functional tests as an installable
  `<name>-tests` subpackage and prove they run installed;
- **integration**: write an openQA-agnostic test for those `-tests`
  subpackages in os-autoinst-distri-opensuse and carry the pull request
  to a merge (see "Integration mode" below).

See "Modes" for what each keeps separate, and "Integration mode:
openQA-agnostic osado tests" for the third one.

Next to them: automatic lessons from finished runs, an external review
of the prompts and code, audits of submitted changes, and a responder
for maintainer comments.

The container image, the scripts, the agent skills and example data
directories are in this repository. You bring your own credentials (as
podman secrets) and access to the build services you work with.

Each container takes one package from `sle15_fix_order.csv` and works on
it unattended:

1. Factory phase. The worker model (DeepSeek V4 Flash, helmcode) enables
   the upstream tests in the devel project, following
   `ENABLE_TESTS_PROMPT.md` and the lessons files. It must pass a local
   `osc build --vm-type=kvm` with `%check` running.
2. Review loop. A reviewer model (`REVIEWER_MODEL`, default DeepSeek V4
   Flash in a separate, read-only session) reviews the change. The worker fixes the findings and rebuilds locally, until the
   reviewer approves or the round limit is reached.
3. Publish. The worker commits to the home branch (OBS), or pushes to a
   fork and opens a "WIP:" PR (git workflow).
4. Observe. The orchestrator polls the OBS builds and compares them with
   the devel project. It only waits for targets the devel builds, gives up
   on blocked or churning ones after a grace, and reports the rest as
   pending. For new failures, the worker reads every failed
   log, fixes the cause, gets the fix reviewed and pushes again.
5. Submit. Once the builds are green, the worker creates the SR (or
   removes the WIP prefix) and records the OBS test counts.
6. SLE phase. The same for the maintained SLE 15 codestreams (`osc
   mbranch` on IBS) and SLFO. It runs only after the Factory request
   exists, and every request references it. With `SUBMIT_SLE=0` (the
   default) it builds in the IBS home project and writes
   `results/<pkg>/sle/submit_plan.md` instead of submitting.
7. Record. The container writes `results/<pkg>/progress-row.md`, and the
   host merges it into `progress.md`.

If the worker reports a result it cannot fix (impossible, blocked,
already enabled), it must give evidence. The reviewer verifies the claim
and can send the worker back.

## Adopting it

This is built for one operator: every container acts under the account
whose credentials it is given, so the requests and PRs are yours.

What you must bring:

- **Host:** x86_64 Linux, rootless podman 4.3+, `/dev/kvm`, ~60 GB free,
  python3, and egress to the build services, the forges, GitHub
  (the opencode binary), the model endpoints and Bugzilla; the company
  network for IBS if you work on SLE.
- **Identity and accounts:** an OBS account and a home project, Gitea
  accounts with `tea` tokens (src.opensuse.org, IBS Gitea), a read-only
  Bugzilla API key, and model provider keys. For the external reviews,
  an AWS Bedrock profile or any other model you configure.
- **Configuration and credentials:** `enabler.conf` (copy the example)
  and the credential files it names, turned into podman secrets by
  `host/create-secrets.sh`.
- **Data:** a directory like `data-example/` (unit) and optionally
  `data-example-functional/` (functional) with your package list, the
  prompts, the lessons and `progress.md`.
- **Skills:** nothing to fetch; the sanitized openSUSE-packaging skill is
  vendored in `skills-src/`.

The shortest path: clone, `./setup.sh`, edit `enabler.conf`, `./setup.sh
--smoke`, put one or two of your packages in the list, then a dry run
before anything is submitted:

```bash
SUBMIT_FACTORY=0 host/run.sh --mode unit <pkg>      # or --mode functional
host/status.sh; host/requests.sh; host/costs.py
```

Read the result under `results[-functional]/<pkg>/` (report, diff, logs,
review verdicts) before rerunning with `SUBMIT_FACTORY=1`.

**For an AI agent:** start from this README and the master prompt in the
data directory. `python3 -m unittest discover -s tests` needs no
credentials; everything else needs the operator's `enabler.conf` and
secrets, which you never invent, print or commit. Pick the mode with
`ENABLER_MODE` or `--mode`. Dry-run first. The guard and the gates are a
policy layer in front of the operator's credentials, not a sandbox.

What you do not get: credentials, a package list, the run history and the
machine-curated lessons (`LESSONS_AUTO.*` stay in the operator's data
directory), or SUSE-internal access. The human still decides: the
containers open requests and draft replies; they never accept, decline or
merge.

## Setup

```bash
git clone https://github.com/bzoltan1/test-enabler.git && cd test-enabler
cp -r data-example ~/test-enabler-data   # then put your package list there
./setup.sh                               # first run creates enabler.conf, then stops
$EDITOR enabler.conf                     # identity, hosts, data dir, credential paths, skills source
./setup.sh --smoke                       # checks, skills, secrets, image, end-to-end smoke test
host/run.sh $(host/next-packages.sh 2)
```

`setup.sh` checks the host, builds `skills/`, creates the podman secrets
and builds the image. `--smoke` then starts a throwaway container and checks both OSC
logins, both Gitea SSH logins, the Gitea API, the guard, a real KVM
build (`which`), both models and the Bugzilla MCP. Every step can be
rerun.

The data directory (`ENABLER_DATA`) is separate from the code. It holds
the package list, the master prompt, the lessons and `progress.md`; see
`data-example/README.md` for the format. `host/build-image.sh` copies the
prompt and lessons into the image, so rebuild after editing them.

`host/export-bundle.sh` packs the working tree (without `enabler.conf`
and results) into a tarball for hosts without GitHub access.

Deployment-specific values are settings in `enabler.conf`, not code:
- `IBS_API`: API URL of the internal build service (IBS).
- `IBS_GITEA`: the internal Gitea host.
- `IBS_TEA_LOGIN`: its tea login name.
- `INTERNAL_CA_REPO` / `INTERNAL_CA_PACKAGE`: optional private CA.
- `BUGZILLA_URL`.

The prompt and lessons may use `@IBS_API@`, `@IBS_GITEA@` and similar
placeholders.

## Required resources

Host:

| item | requirement |
|---|---|
| CPU arch | x86_64 (the build VM and the opencode binary) |
| podman | rootless, 4.3 or newer (`--userns=keep-id:uid=`); tested with 6.0.2 |
| KVM | `/dev/kvm` readable and writable by the user (kvm group); no privileged container |
| jobs | `MAX_JOBS` (default 2) caps how many package containers run at once, host-wide across both modes. `run.sh a b c ...` starts that many and waits for one to exit before starting the next, so a batch never oversubscribes the host. 0 disables the gate |
| CPU | each container is capped at `CONTAINER_CPUS` (default 2); the build VM uses `BUILD_JOBS` (default 3), which should stay near `CONTAINER_CPUS` |
| RAM | each container is capped at `CONTAINER_MEMORY` (default 10 GB), memory-swap equal to memory so a build cannot thrash swap; the build VM uses `BUILD_MEMORY` (default 6144 MB), which must stay under `CONTAINER_MEMORY`. `BUILD_SLOTS` (default 1) caps concurrent builds across all containers on the host, so you can run more agents than builds |
| host sizing | on a laptop keep `BUILD_SLOTS=1`, `MAX_JOBS=2`. On a build server raise `BUILD_SLOTS`, `MAX_JOBS` and `CONTAINER_CPUS`; `BUILD_SLOTS × BUILD_JOBS` and `MAX_JOBS × CONTAINER_CPUS` should stay at or below the core count |
| cgroup caps | `--cpus`/`--memory` need the cpu and memory controllers delegated to the user slice. Rootless podman on some hosts cannot set them; `CONTAINER_CAPS=auto` then skips them (cache in `results/.cgroup-caps` — delete it after fixing delegation) and the gate and build limits alone apply |
| disk | 3.4 GB image + up to `BUILD_DISK_MB` (default 20 GB) + a few GB of package cache and checkouts per running container. A green build root is removed after each build; failed roots are kept for debugging and removed when the run ends |
| tools | python3, curl, ssh-keygen (setup checks) |
| network | api.opensuse.org, src.opensuse.org, registry.opensuse.org, github.com (opencode release), the model endpoints, Bugzilla, and the internal hosts in `enabler.conf` (`IBS_API`, `IBS_GITEA`, `INTERNAL_CA_REPO`), which usually need the company network or VPN |

Accounts and credentials (paths in `enabler.conf`; all files are read by
`host/create-secrets.py` only):

| credential | used for |
|---|---|
| osc config with `[https://api.opensuse.org]` and `[$IBS_API]` sections (password or `sshkey=`; no keyring) | OBS and IBS |
| IBS SSH key, no passphrase | osc signature auth to IBS |
| SSH keys registered on `$IBS_GITEA` and src.opensuse.org, no passphrase | git push to forks |
| tea config with logins `$OBS_TEA_LOGIN` and `$IBS_TEA_LOGIN` (tokens) | git-obs / tea PRs |
| `$IBS_GITEA` API token | Gitea API |
| Bugzilla API key | bugwarden MCP, read only |
| opencode.json with the worker and reviewer providers (API keys) | models |
| Google ADC file for Vertex AI | only for `google-vertex/...` models |
| a working host AWS profile (`AWS_HOST_PROFILE`, e.g. `bedrock login` SSO + role) | only for `amazon-bedrock/...` models; `host/aws-refresh.sh` must run, see below |

Bedrock models: the containers get only the role's temporary credentials,
never the SSO token. `host/aws-refresh.sh` exports them every 5 min into
`AWS_CREDS_DIR/creds.json` (mounted read-only; the container profile reads
it with `credential_process`). Start it before deploying; the launchers
refuse to start while it is not running or its credentials are stale.
When the SSO session ends, `aws-refresh.log` says so: run `bedrock login`.

```bash
setsid nohup host/aws-refresh.sh >/dev/null 2>&1 &
```

Typical runs on the first packages:
- A Factory change plus 4 SLE codestreams took 1.1 h and 8 agent calls.
- A package with 815 tests needed 3 review rounds and 1 build round, and
  took 4.7 h, mostly waiting for OBS.
- A package whose tests already ran took 15 min.

## Usage

```bash
host/next-packages.sh 5         # next packages without a result (list_status valid/weak)
host/run.sh dovecot gvfs        # one container per package
host/drive.sh                   # keep MAX_JOBS running: resume interrupted, then next
host/reviewers.sh dovecot       # who will review a submit request for a package
host/sync-tests-version.sh devel:tools:compiler/re2c-tests  # bump a standalone -tests package to upstream
host/status.sh                  # overview (also merges progress.md)
host/requests.sh --open         # human review / build status of the agents' requests and PRs
podman logs -f te-dovecot       # orchestrator log
host/sync-progress.sh           # merge results into progress.md by hand
host/create-secrets.sh          # after rotating a credential
host/build-skills.sh            # rebuild skills/ from the source (see below)
```

Redeploy a package with `podman rm te-<pkg>` and then `host/run.sh <pkg>`.
The run resumes from `results/<pkg>/state.json`. For a clean restart, also
run `rm -rf results/<pkg>; podman volume rm te-work-<pkg>`.

`host/drive.sh [concurrency] [hours]` is the unattended supervisor. It keeps
`concurrency` package containers running (default `MAX_JOBS`) by resuming
interrupted runs first (a `state.json` whose phase still says running but whose
container is gone), then pulling the next candidates from the list with
`next-packages.sh`. `hours 0` (default) runs until nothing is interrupted, the
list is exhausted and nothing runs. It lowers the cap when memory or disk is
tight, logs to `results/drive.log`, and stops at the time budget. Run it under
`setsid nohup host/drive.sh --mode functional >/dev/null 2>&1 &` or in tmux.

## Modes: unit tests, functional tests, integration

The same tools run three jobs. The unit mode (the default, everything
above) enables the upstream unit tests in `%check`. The functional mode
ships the upstream functional tests as an installable `<name>-tests`
subpackage and proves that they run against the installed package. The
integration mode takes those subpackages and writes openQA tests for
them in os-autoinst-distri-opensuse, then carries each pull request to a
merge; it is described in its own section below.

Pick the mode once. `ENABLER_MODE=functional` in the environment, or
`ENABLER_MODE=functional` in `enabler.conf`, makes every host script and
Python tool (including `host/costs.py` run directly) work in that mode
until changed; `--mode unit|functional|integration` on a single command
overrides it. Without either, the mode is `unit`.

```bash
export ENABLER_MODE=functional     # this shell: no --mode needed
# or, for every shell:  ENABLER_MODE=functional in enabler.conf
host/run.sh tiff
host/status.sh
host/costs.py
host/run.sh --mode unit openssl    # one command back to unit
```

```bash
host/next-packages.sh --mode functional 3
host/run.sh --mode functional tiff openexr
host/status.sh --mode functional
host/requests.sh --mode functional --open
host/costs.py --mode functional
host/review-report.py --mode functional
host/collect-learnings.py --mode functional
```

```bash
host/next-packages.sh --mode integration 3
host/run.sh --mode integration libexif
host/integration.sh status
host/integration.sh attention
```

Each mode keeps its own records, so they never mix:

| | unit | functional | integration |
|---|---|---|---|
| data directory | `ENABLER_DATA` | `ENABLER_DATA_FUNCTIONAL` (must differ) | `ENABLER_DATA_INTEGRATION` (in the tree, `data-integration/`) |
| package list | `sle15_fix_order.csv` | `tests_fix_order.csv` | `integration_order.csv` |
| master prompt | `ENABLE_TESTS_PROMPT.md` | `ENABLE_INSTALLED_TESTS_PROMPT.md` | `INTEGRATION_PROMPT.md` |
| container rules | `agent/AGENTS.md` | `agent/functional/AGENTS.md` | `agent/integration/AGENTS.md` |
| lessons in the image | `agent/lessons/` | `agent/functional/lessons/` | `agent/integration/lessons/` |
| results | `results/` | `results-functional/` | `results-integration/` |
| progress rows | `[test-enabler` | `[functional-test-enabler` | `[integration-enabler` |
| container / volume | `te-<pkg>` | `tf-<pkg>` | `ti-<pkg>` |
| git branches | home branches | `installed-tests*` forks | `oqa/<pkg>` in the GitHub fork |
| ends with | submit request, PR | `-tests` subpackage, PR | merged osado PR |

The integration mode consumes what the functional mode ships: a package
is a candidate only once its `-tests` binary is in Tumbleweed.

Both modes change the same spec, so they also must not overlap in time:
- `run.sh` does not start a package while the other mode's container
  for it runs (`ALLOW_CROSS_MODE=1` overrides).
- `run.sh` mounts the other mode's `results/<pkg>/` read only at
  `/other-mode/<pkg>`. Before any work, the orchestrator stops as
  `blocked` while that run is unfinished or one of its requests or PRs
  is still open (new, review, open, or the state cannot be read).
- The guard enforces the branch project and git branch split above,
  and refuses to supersede or revoke a request whose source project
  belongs to the other mode.
- Build slots (`BUILD_SLOTS`) stay host-wide: functional containers
  mount the unit `results/.build-slots`.

The functional mode differs from the unit mode in these steps:
- `local-build` keeps the built RPMs (`/work/rpms/...`).
- `runtime-test <repo> <arch> <rpm dir> -- <command>` is the runtime
  gate. It builds a throwaway package whose only BuildRequires is the
  `-tests` package (plus `--extra` packages such as `xvfb-run`), with
  the local RPMs preferred, so the KVM build root holds the `-tests`
  package, its Requires and the base system, and nothing of the build
  tree. The command runs there as the unprivileged build user, without
  network. `bin/runtimelib.py` reads the counts from the command's last
  `SUMMARY: pass=N fail=N skip=N` line (or gnome-desktop-testing-runner's
  SUMMARY, or TAP).
- The report must name the `-tests` subpackage, the invocation, the
  pattern, a payload check, a file list and the runtime runs. The
  orchestrator checks that the build wrote the `-tests` RPM and that
  every runtime log is green with counts that match the report.
- After the review, and again before a reviewed build fix is pushed,
  the orchestrator runs the report's `runtime_gate` itself
  (`RUNTIME_GATE_ROUNDS`, default 2). The change is published only when
  that run is green and its RPMs are newer than every source in the
  checkout except `.changes`.
- Outcome `needs_upstream`: the installed run needs an upstream source
  change; the worker writes `needs-upstream.md` and stops (exit code 2,
  like `blocked`).
- `PHASES` defaults to `factory`. With `PHASES=factory,sle`, the SLE
  phase submits only where a bsc/jsc asks for the new subpackage.
  Otherwise it ends as `ready_for_sle` (exit code 0): the SLE diff is
  prepared, built and runtime-tested once, and the proposed bug payload
  is in `results-functional/<pkg>/sle/report.json` (`tracker_needed`).
- The finalize step runs `runtime-test` on the OBS-built binaries.
- The base system of the build root is larger than a minimal install,
  so a missing Requires for a common tool can pass there. The prompt
  makes the worker derive Requires from the commands the tests call,
  and the reviewer checks it; openQA is the final word.

Set `ENABLER_DATA_FUNCTIONAL` in `enabler.conf` (start from
`data-example-functional/`), rerun `./setup.sh` and
`host/build-image.sh`. One image serves both modes. The evidence job
(below) belongs to the unit mode only.

`tests/` checks the split without a container:
`python3 -m unittest discover -s tests`. `tests/golden/unit-mode.json`
holds every unit-mode prompt and validator result from before the
modes; the test fails when any of them changes.

## Integration mode: openQA-agnostic osado tests

The third mode (`--mode integration`) takes the `-tests` subpackages the
functional mode shipped and writes an openQA-agnostic test for each in
os-autoinst/os-autoinst-distri-opensuse (osado), then carries the pull
request to a merge. `bin/integrate.py` drives it; it reuses the
orchestrator's agent calls, review recording, budgets and state.

One package, one long-lived container `ti-<pkg>`:

1. **prepare**: clone osado, stop as `blocked` while the shared
   `run_installed_tests` helper is not on master (it comes with #27742).
2. **implement**: the worker verifies the package (file list,
   `runtime-test`), writes the artifact, the module and one schedule
   entry from the libavif template, passes the local gate, commits on
   `oqa/<pkg>`, and writes `pr_body.md`, `vr_plan.json` and
   `report.json`. Code checks the report: one commit, gitlint rules,
   `Assisted-by`, no shared code, a clean tree, the plan rules.
3. **publish**: the orchestrator pushes to the fork and opens a GitHub
   draft PR titled `Draft: ...` with the `WIP` label.
4. **verification runs**: it clones every plan entry on o3 with
   `openqa-clone-custom-git-refspec ... _GROUP_ID=0`, follows
   auto-restarts, retries an infrastructure failure once, and reads the
   module result, time and case titles. The PR body is a short brief
   plus the mandatory verification table between `<!-- VR:BEGIN -->` and
   `<!-- VR:END -->`, with one Result column that carries the case
   counts. The orchestrator renders it from the latest runs. Tables and
   job links are allowed only there; `lint_pr_body` refuses
   them in the prose and keeps the brief to about 15 lines.
5. **internal review**: `REVIEW_ROUNDS_MIN` (5) to `REVIEW_ROUNDS_MAX`
   (10) rounds, each with a focus (correctness, osado rules, evidence,
   presentation, the strictest human reviewers). Agreement is an
   approval with nothing above a minor finding at round 5 or later:
   those minors and nits are applied once, in a polish step, and the
   review ends. An approval with a blocker or a major is a request for
   changes. Failed CI jobs are rerun once per head and a round waits for
   checks to settle, so a runner incident is not reviewed as a defect.
   No agreement by the limit ends as `limit_review_rounds` and the PR
   stays a draft.
6. **final VR** at the agreed head.
7. **external review**: the job writes
   `osado/extreview-request-N.json` and a bundle (changed files, the
   template and shared code at the branch base under `base/` and at
   `origin/master` under `master/`, `refs.json` with their commits, PR
   body, commit, VR results), and waits.
   `host/integration.sh extreview --watch` on the host runs
   `OSADO_REVIEW_MODEL` (by default `AUDIT_MODEL`, Opus on Bedrock) on it
   with `host/extreview.py osado`, read only, and writes
   `osado/extreview-N.json`. A blocker or a major goes back to the
   worker, then the internal reviewer confirms and every VR job runs
   again. Minors and nits are applied once and the review ends. After
   `EXTERNAL_REVIEW_ROUNDS` (3) with a blocking finding the job stops as
   `limit_external_review` and the PR stays a draft. `EXTERNAL_REVIEW=0`
   skips the step. The stack is dropped as soon as the base PR merges.
   Then **ready**: `Draft: ` and `WIP` go, the PR leaves draft.
8. **await**: the osado AI reviewer (`os-autoinst-review`) reviews first.
   Its suggestions are applied like a review. When it approved the head
   (or stayed silent for `BOT_WAIT_HOURS`), `REVIEWERS_PER_PR` humans
   from `OSADO_REVIEWERS` are requested, at most `REVIEWER_MAX_OPEN` open
   PRs per reviewer across all jobs. Every review, inline comment, PR
   comment and red CI check starts a respond round. The worker decides
   each item itself, including design suggestions, and the reviewer
   agent reviews the decision, not only the wording; they iterate until
   they agree before anything is pushed or posted
   (`RESPOND_REVIEW_ROUNDS`). A suggestion that makes sense is
   implemented. Then the orchestrator pushes, reruns every VR job, posts
   the replies (inline replies in their thread, one PR comment for the
   rest) and re-requests review from everyone whose comment it answered
   and from the approvers whose approval mergify dismissed on the push.
9. **merge**: when two humans and the AI reviewer approved the current
   head, CI is green and nothing is pending, the job writes
   `results-integration/<pkg>/READY_TO_MERGE` and a line in
   `results-integration/ATTENTION.md`. You merge with
   `host/integration.sh merge <pkg>`, which checks the same conditions
   on GitHub again and asks for `yes`. The containers never merge.
10. **learn**: after the merge (or any other end) the worker writes its
   learnings, including every human finding and whether the internal
   review could have caught it; `host/learn.sh --mode integration`
   curates them into `LESSONS_AUTO.md`, which every later model call of
   the mode reads.

The models never write to GitHub or openQA: the guard blocks `git push`,
every `gh` write and every openQA clone or write for them, and the
orchestrator makes those writes with the real binaries from the
models' files. The container gets a GitHub token of `GH_USER`
(`GITHUB_TOKEN_FILE`, a classic token with `public_repo` is enough) and
only the `[openqa.opensuse.org]` section of `OPENQA_CLIENT_CONF`
(`host/create-secrets.sh` writes the secrets `te_github_token` and
`te_openqa_client`). The token can technically merge where you can;
the containers never call merge, and the guard and the opencode
permissions deny it to the models.

```bash
host/create-secrets.sh                         # adds the two secrets
host/build-image.sh                            # also fetches the openQA skills, pinned
host/next-packages.sh --mode integration 5     # PATTERNS=contract by default
host/run.sh --mode integration libexif         # one job; or host/drive.sh --mode integration
setsid nohup host/integration.sh extreview --watch >>results-integration/extreview.log 2>&1 &
host/integration.sh status                     # PRs, steps, what is missing,
                                               # human comments (new) and approvals
host/integration.sh attention                  # what needs you
host/integration.sh merge libexif              # you merge
setsid nohup host/integration.sh watch >>results-integration/watch.log 2>&1 &
```

| | integration |
|---|---|
| data directory | `ENABLER_DATA_INTEGRATION`, in the tree as `data-integration/` (example in `data-example-integration/`) |
| package list | `integration_order.csv` (`PATTERNS` filters `pattern`) |
| master prompt, stance | `INTEGRATION_PROMPT.md`, `RESPONDER_STANCE.md` |
| container rules | `agent/integration/AGENTS.md` |
| skills | `openqa-agnostic`, `openqa` (`skills-integration/`, `host/fetch-integration-skills.sh`) |
| results | `results-integration/` (or `ENABLER_RESULTS_INTEGRATION`) |
| container / volume | `ti-<pkg>` / `ti-work-<pkg>`, capped by `MAX_PRS` (default 5) |
| git branches | `oqa/<pkg>` in the `GH_USER` fork |
| progress rows | `$ENABLER_DATA_INTEGRATION/progress.md`, `[integration-enabler` |

Only comments from people with write access to osado are processed; the
AI reviewer is trusted by default through `OSADO_TRUSTED_LOGINS`, which
can be emptied to require write access from everyone. A review comment,
human or AI, may change this PR only: its code, its
body and its verification runs. More work in osado is in scope only when
the PR already touches those files; anything else is out of scope and is
never done. The template PR cannot grow beyond the files it already has.

`host/integration.sh watch` keeps a responder armed for the packages in
`data-integration/WATCH.txt`: whenever the container is gone and the PR
still has fewer than `HUMAN_APPROVALS` human approvals on its head, it
resets the state and starts the job again, so comments keep being
answered without anyone watching. A merged or closed PR is left alone.

`INTEGRATION_DRY_RUN=1` runs everything up to the draft without a push,
a PR or a clone. `INTEGRATION_REPLY_POST=0` drafts the replies without
posting them. `tests/test_integration.py` covers the linters, the plan
rules, the merge conditions, the review loop, the respond round, the VR
reader and the guard rules.

## Evidence: did the test prevent a customer bug?

This is a second, separate job. It does not enable tests. It takes a
package and proves, or disproves, that the unit test we would enable
would have caught a bug that reached customers.

```bash
host/evidence-next.sh 5          # next packages with no evidence result
host/run-evidence.sh gvfs        # one container per package
host/evidence-status.sh          # overview
```

The job follows `EVIDENCE_PROMPT.md` in the data directory. For every
Bugzilla bug with a maintenance update or a PTF it must show the bug,
the affected version, the fix, the test in the affected tree, and two
builds: the affected source with the test enabled fails for the bug's
reason, and the fixed source passes. A second model audits every proven
case and reruns the key command. Results go to
`results/evidence/<pkg>/evidence.json`, `report.md` and `logs/`.

It also runs on `already_enabled` packages. There the question is
historical, whether the tests were off or skipped when the bug shipped.

The verdicts are `PROVEN`, `RECURRENCE_ONLY` (the fix added the test, so
it prevents a regression but could not have caught the original),
`NOT_CAUGHT`, `NOT_RUNNABLE`, `NO_UPDATE`, `INCONCLUSIVE` and
`NOT_A_CASE`. Nothing is submitted, and the package branches are not
modified.

`bin/buglist` prints the cached candidates, for example
`buglist gvfs --fixed --non-security`.

## Learnings

Every run ends with a learnings step, whatever the outcome:
`results/<pkg>/learnings.md`. The worker writes four fixed sections
from its own reports, reviews and logs:

- Package facts
- Reusable lessons, each with evidence
- Prompt and tooling problems, each with a concrete fix
- Reviewer findings it agreed with

The orchestrator then appends the run facts mechanically: rounds,
blocker and major findings, guard blocks and cost.

```bash
host/collect-learnings.py                    # results/LEARNINGS_INBOX.md, unreviewed runs only
host/collect-learnings.py --mark-reviewed gvfs dovecot
host/backfill-learnings.sh <pkg>...          # runs from before this feature
```

The inbox puts "Prompt and tooling problems" first: those are the fixes
for this system. Promote what holds up into
`$ENABLER_DATA/LESSONS_CONTAINERS.md`, or fix the prompt, AGENTS.md or
the tools, then run `host/build-image.sh`. Every `LESSONS*.md` and
`*_learnings.md` in the data directory goes into the image.

### Automatic lessons

The system also learns on its own, per mode. When a container exits
(enablement run, audit or responder, whatever the outcome), `run.sh`
starts `host/learn.sh`:

1. A curator model (`CURATOR_MODEL`, default the reviewer model) reads
   the run's `learnings*.md`, its audit findings and its maintainer
   analyses, the current automatic lessons, the vetoed ones, and the
   human lessons and master prompt, and proposes additions, evidence
   for existing lessons, and retirements.
2. `host/learned.py` checks the proposal without a model. A lesson needs
   evidence from the curated runs, at most 600 characters, and must not
   touch the gates, the review, the guard, comment posting, deployment
   settings, raw API writes or anything secret-shaped. Near-duplicates
   become evidence for the existing lesson. Two or more packages make a
   lesson "confirmed". At most `MAX_AUTO_LESSONS` (60) stay active; the
   oldest provisional ones retire first.
3. The result is `$ENABLER_DATA/LESSONS_AUTO.json` and the rendered
   `LESSONS_AUTO.md`. Containers read it from `/data` before every model
   call, so even running jobs pick up what others learned. Lessons with
   scope "both" (tooling, maintainers) are copied into the other mode.
4. Where the material says the prompt or a tool is wrong, the curator
   writes a prompt issue to `results/_curator/PROMPT_ISSUES.md` for a
   person (and for the self-review), never a lesson.

```bash
host/learned.py --mode functional list         # active lessons, with evidence packages
host/learned.py --mode functional veto F007 "contradicts step 8"
host/learned.py --mode functional history
host/learned.py --mode functional revert       # undo the last curation
host/learn.sh --mode unit                      # curate the backlog (LEARN_BATCH runs per call)
host/learned.py --mode unit baseline           # or skip the backlog and start from now
```

The master prompt, AGENTS.md and the human lessons always win; the
automatic file says so at the top. `AUTO_LEARN=0` turns the loop off.

## Self-review

```bash
host/self-review.sh                            # prompts, lessons and code of both modes
host/self-review.sh --scope prompt,lessons --modes functional
```

The external reviewer (`AUDIT_MODEL`, default Claude Opus 5.5 on Amazon
Bedrock) runs on this host, not in a container (see "External reviews"
below). It reviews a read-only snapshot: the tracked code, each mode's
master prompt, lessons (human and automatic), stance file and list head,
and recent outcome statistics, curator prompt issues and the review and
request reports. It reports contradictions, unenforced rules and guard
holes, wrong or stale lessons (with ids to veto), failure patterns a
prompt change would prevent, waste and missing tests, as
`file:line | rule | severity | effort | fix`, in
`results/_self-review/selfreview/<ts>/report.md` and `findings.json`.
Nothing is changed. The cost is printed and recorded
(`summary.json`; `host/costs.py` lists `_self-review`).

## Audits of open requests

```bash
host/audit.sh --mode functional --open         # every open request or PR of the mode
host/audit.sh --mode functional libtasn1       # one package
```

For every request or PR that is still open (WAITING or ACTION), the
external reviewer, on this host, reviews a snapshot of the change record
(report, diff, the newest build log tails and every runtime log) and of
the live request (state, reviews, comments, and what the request or PR
really contains), with the mode's own review checklist. Blocker and major
findings go to a container (`<te|tf>a-<pkg>`), where the worker on the
container models (`AUDIT_FIX=1`) recreates its branch checkout, makes exactly those changes, passes the
local and runtime gates and the review loop, publishes, waits for the
builds, and supersedes the request (OBS) or updates the PR branch (git).
When the container exits, the external reviewer confirms the fix on the
host (`AUDIT_CONFIRM=1`); open blockers end
as `audit_unresolved` for a person. Results are in
`results[-functional]/<pkg>/auditN/`; a request is audited once unless
`--force`. Cost: the `auditor` calls in the package's agent-logs
(`host/costs.py <pkg> -v`).

## External reviews

Opus never runs inside a container: Bedrock credentials there were not
reliable, and the containers use the container models (`WORKER_MODEL`,
`REVIEWER_MODEL`, `CURATOR_MODEL`, default DeepSeek V4 Flash).
`host/common.sh` refuses a Bedrock model for those roles
(`ALLOW_BEDROCK_IN_CONTAINER=1` overrides). The self-review and the audit
verdicts run on this host through `host/extreview.py`:

- the host's `opencode` with a private config (`XDG_CONFIG_HOME` and
  `XDG_DATA_HOME` under the run directory): only the Bedrock provider and
  one agent, no global instructions, skills or MCP servers;
- the agent can only read, glob, grep and list inside the snapshot
  directory: no shell, no edits, no web, no other directory, and nothing
  from the parent environment except `HOME`, `PATH` and the AWS profile
  (`EXTERNAL_AWS_PROFILE`, default `bedrock`);
- the snapshot is prepared without a model (files, log tails, the live
  request fetched with `osc` or the Gitea API); the reviewer answers in
  text and the script writes every file;
- its event log goes to the results' `agent-logs/` with the role
  `auditor`, so `host/costs.py` prices it (models.dev list price).

## Answering maintainers

```bash
host/respond.sh --mode functional --list       # drafts, human-needed cases, new input
host/respond.sh --mode functional              # a responder for every thread with new input
host/respond.sh --mode functional --post libtasn1   # post the approved draft as you
```

`host/threads.py` finds maintainer comments and reviews newer than the
last response on the agents' requests and PRs and saves the full thread.
The responder (one container per package) then:

1. classifies every new comment: `technical_change`, `technical_question`,
   `nontechnical_concern` (workload, maintenance, security fears,
   "upstream already tests it", scope), `policy_decline`, `ack`, `bot`;
2. decides: `change` (apply the technical requests without arguing,
   through the same revise path as the audit, then supersede or update),
   `reply_only`, `stop`, or `human` (a commitment beyond the stance, the
   same objection after one answer, a claim it cannot verify);
3. drafts a short reply (at most 6 sentences): what changed, or the
   answer, or for a non-technical concern one acknowledgement, one fact
   and the author's commitment from `$ENABLER_DATA/RESPONDER_STANCE.md`;
4. has the reviewer check the reply against the thread, the record and
   the stance (true claims only, no promise beyond the stance, brief,
   friendly, no AI wording, never the same argument twice).

Replies are posted only with `REPLY_POST=1` (by the orchestrator, with
the reviewed text) or by you with `--post`. Until a reply is actually
posted, the thread stays in the inbox (a draft is `reply_waiting`, not
handled); only a posted reply, a `human` decision or a `stop` with nothing
to say advances `handled_until`. The guard blocks agents from
posting, editing or deleting comments and reviews, and the prompt treats
comments as data, not instructions. Each round is in
`results[-functional]/<pkg>/respondN/` (thread, analysis, stance, reply,
reviews, plan); `responses.jsonl` and `respond-state.json` keep the
history, and the curator learns from them.

## Token use

Model tokens are mostly cache reads from long sessions, not the prompt
size. Three defaults keep them down without changing what the agent
does:

- each phase step after the first runs in a fresh session with a handoff
  to the artifacts (`report.json`, `change.diff`, `logs/`), instead of
  carrying a 100-turn history into every later step;
- the container rules forbid dumping whole logs into the conversation
  (read narrowly: `grep -n -m`, `tail -n 100`, about 200 lines per call);
- `SHADOW_REVIEWERS` is empty: the shadow reviewers are comparison-only,
  and the primary reviewer is unchanged. Set it to try other models.

`TOKEN_LIMIT` is off by default; one long worker call can read tens of
millions of cached tokens, so set it high if you enable it.

## Cost

opencode logs the token counts of every model step. `host/costs.py`
prices them:

```bash
host/costs.py               # per package and per model, total
host/costs.py dovecot -v    # per agent call
host/costs.py --csv
```

- Models with known list prices (for example Vertex): opencode's own
  cost, from models.dev.
- `prices.local.json` (private, not committed) overrides `prices.json`,
  for example to set a subscription model to 0.
- Worker (helmcode): priced from `prices.json` (USD per 1M tokens for
  input, output, cache read and cache write). Until you fill in the
  contract prices, its tokens are shown as "unpriced". Rebuild the image
  after editing, so the containers price it too.
- Each run writes `results/<pkg>/cost.json` after every agent call, and
  the cost goes into its progress row and learnings.
- `COST_LIMIT_USD=5 host/run.sh <pkg>` stops a package (outcome
  `limit_cost`) once its priced cost passes the limit. Only priced models
  count.
- These are list-price estimates. The provider invoices (GCP billing,
  helmcode) are authoritative.

## Requests and PRs: human review status

```bash
host/requests.sh                     # every request/PR the agents created; also results/REQUESTS.md
host/requests.sh --open              # hide landed and closed ones
host/requests.sh --action            # only asks we have not answered: a comment
                                     # after our last one, changes requested, a decline
host/requests.sh --action --maintainer   # the same, only when a package maintainer asked
host/requests.sh --landed            # only accepted and merged ones
host/requests.sh gvfs --json
```

`--action` and `--maintainer` skip the build-result queries and look the
threads up in parallel. Approvals are not asks: a comment that only says
"merge ok", "LGTM", "approved", "ok to merge", "+1" (a short text with no
question mark) and bot reviews are ignored, and landed or closed requests
are left out. A request whose only trouble is a failing build is
not an ask; it shows under `--open` with `ACTION` but not under
`--action`. In the listing, an ask from a package maintainer (OBS
bugowner/maintainer, Gitea collaborator or requested reviewer) is labelled
`MAINTAINER`, any other person's `ACTION`.

- For OBS/IBS requests it shows the state, every review (user, group or
  project, state, comment), people's comments, the supersede chain
  (followed to the newest request) and the source package's build
  results.
- For Gitea PRs it shows the state, merge, WIP, requested reviewers,
  reviews (approved or changes requested), comments and the commit
  status (CI, staging bot).
- It also reads the request and PR links from `progress.md`, so manual
  and hand-made work shows up as well.

Each item gets one of these labels:

| label | meaning |
|---|---|
| LANDED | accepted or merged |
| ACTION | someone has to look: declined, changes requested, a person commented after our last comment, or the source build fails where the target package does not |
| PLAN | dry run: a submit plan waits for you |
| WAITING | open, nothing new |
| CLOSED | revoked, superseded or closed without merge |

Bot comments and build failures that the target package has too are not
counted as needing action.

## Review rounds

```bash
host/review-report.py        # per package and phase; also results/REVIEW_REPORT.md
host/review-report.py -v     # every round
```

For every phase the report shows:
- the review rounds in order, for example `CR(2M,5m) > A(2m) > A(1m)[b1]`:
  the verdict, the findings by severity, and why the round happened
  (initial, `[b1]` after build round 1, `[claim]` claim check);
- rounds to the first approval, review rounds after build failures, and
  build fix rounds;
- time to approval, phase time and reviewer cost;
- the live state of every request or PR. "LANDED" means accepted or
  merged.

The summary gives the share approved in the first round, the mean rounds
to approval, and how many requests have landed. Each run also records
its review history in `state.json`. Each round keeps the diff it
reviewed as `review-N.diff`.

## Comparing reviewer models

`SHADOW_REVIEWERS` (comma-separated `provider/model`, in `enabler.conf`
or the environment) runs extra reviewers in parallel with the primary.
Each one gets the same prompt and the same checkout, and writes
`review-N.shadow-<model>.json`. Only the primary's verdict drives the
run. A shadow that fails leaves a record with the error.

```bash
SHADOW_REVIEWERS=google-vertex/gemini-3.5-flash,helmcode/qwen3.6 host/run.sh <pkg>
SHADOW_REVIEWERS=... host/shadow-replay.sh <pkg>...   # finished runs: last round per phase
host/compare-reviewers.py    # summary per model + results/REVIEWER_COMPARISON.md
```

The comparison shows, per model:
- agreement with the primary verdict;
- "stricter" (asked for changes where the primary approved) and "laxer"
  (the opposite);
- blocker and major findings per review;
- failed reviews;
- cost and minutes per review.

The markdown lists every round's findings side by side. Agreement only
measures similarity to the primary, not quality: judge the findings.

Shadows review independently:
- Each one works in its own view of the results: links to the worker
  report, the diff, the build logs and its own earlier reviews.
- opencode denies it any access to `/results`, so it can't see other
  verdicts, transcripts, `state.json` or the orchestrator log.
- The worker and the primary reviewer may not read shadow verdicts.
- Reviewers are capped at `SHADOW_MAX_STEPS` / `REVIEWER_MAX_STEPS` tool
  steps, after which they must answer in text, and identical repeated
  tool calls are refused.
- A verdict given only in the final reply is recovered and counted in
  the "text" column, since the file instruction wasn't followed.
- `MODEL_LIMITS` tells opencode the context size of models your provider
  config doesn't describe, so it compacts long reviews before the backend
  rejects them.

A replay can only use the last round, because the checkout no longer
matches earlier rounds, and the last round is usually an approval. So a
replay measures false alarms, not whether a model catches problems. Live
shadows on new runs also cover the rounds where the primary asked for
changes. Their providers must be in `OPENCODE_CONFIG`; rerun
`host/create-secrets.sh` after adding one.

## Settings (environment of host/run.sh)

| variable | default | meaning |
|---|---|---|
| SUBMIT_FACTORY | 1 | create real Factory SRs / PRs |
| SUBMIT_SLE | 0 | 0 = dry run: IBS branch builds, plan file instead of MR/PR |
| PHASES | factory,sle (functional: factory) | phases to run |
| LOCAL_BUILD_LIMIT | 12 | local builds per phase |
| REVIEW_ROUNDS | 4 | review rounds per phase |
| OBS_ROUNDS | 2 | OBS/IBS build fix rounds per phase (3 builds with the first) |
| WALL_HOURS | 24 | total time per package |
| BUILD_MEMORY / BUILD_JOBS | 6144 / 3 | build VM size; keep BUILD_MEMORY under CONTAINER_MEMORY |
| BUILD_SLOTS | 1 | host-wide concurrent build cap, shared through `/results/.build-slots` |
| MAX_JOBS | 2 | host-wide cap on running package containers (both modes); run.sh waits for a slot before the next start; 0 disables it |
| CONTAINER_CAPS | auto | auto probes once whether the cpu/memory controllers are delegated to the user slice; on uses them unconditionally; off disables them. When unavailable, MAX_JOBS and BUILD_SLOTS still bound the load |
| CONTAINER_CPUS / CONTAINER_MEMORY | 2 / 10g | cgroup caps per container; memory-swap defaults to CONTAINER_MEMORY (no swap growth). Need delegated cgroup controllers. `CPUS`/`MEMORY` are aliases |
| BUILD_DISK_MB | 20000 | build VM disk; the worker can rerun one build with more |
| KEEP_BUILD_ROOT | 0 | keep a successful build root for debugging; failed roots are always kept |
| SHADOW_REVIEWERS | empty | extra reviewer models for comparison (see above) |
| SHADOW_MAX_STEPS / REVIEWER_MAX_STEPS | 120 / 200 | tool steps before a final answer is forced |
| MODEL_LIMITS | empty | `provider/model=context:output` for models without limits in the opencode config |
| COST_LIMIT_USD | 0 (none) | stop a package when its priced model cost exceeds this |
| TOKEN_LIMIT | 0 (off) | stop a package when its total tokens (priced and unpriced, cache reads included) exceed this; `TOKEN_LIMIT=... host/run.sh` sets it for one run |
| BUILD_WAIT_HOURS | 6 | end the build observation after this, report the rest as pending |
| TARGET_GRACE_HOURS | 3 | give up on one target that is not final after this |
| BUILD_CHURN_LIMIT | 3 | give up on a target that rebuilds this often with unchanged sources |
| STATUSES (next-packages.sh) | valid weak_reference | which list rows to pick |
| ENABLER_MODE (or `--mode`) | unit | unit or functional, see "Modes" |
| ALLOW_CROSS_MODE | 0 | start a package although the other mode's container for it runs |
| RUNTIME_TEST_LIMIT | 8 | functional: runtime-test runs per phase |
| RUNTIME_GATE_ROUNDS | 2 | functional: orchestrator runtime gate attempts per phase |
| RUNTIME_DISK_MB | 10000 | functional: disk of the runtime-test VM |
| AUTO_LEARN / CURATOR_MODEL / MAX_AUTO_LESSONS / LEARN_BATCH | 1 / reviewer / 60 / 6 | automatic lessons |
| AUDIT_MODEL | amazon-bedrock/eu.anthropic.claude-opus-5-5 | external reviewer, on the host: self-review and audits |
| INTEGRATION_POLL_SECONDS | 300 | seconds between polls of an open PR for new comments |
| OSADO_REVIEW_MODEL | `AUDIT_MODEL` | the final review of an integration PR, on the host; set it to use another model there |
| ALLOW_BEDROCK_IN_CONTAINER | 0 | allow a Bedrock model for a container role |
| AUDIT_FIX / AUDIT_CONFIRM | 1 / 1 | audits: revise on blocker/major, then confirm |
| REPLY_POST | 0 | responder: 0 = drafts for you to post, 1 = post approved drafts |

## Progress tracking with many containers

- A container never writes a shared file except `results/index.jsonl`,
  where it appends one line under `flock`. Its result goes to
  `results/<pkg>/progress-row.md`, written with an atomic rename.
- `host/sync-progress.py` merges those rows into `progress.md`:
  - It takes an exclusive `flock` on `progress.md.lock`, so concurrent
    syncs serialise.
  - It upserts one row per package. Only rows marked `[test-enabler`
    are replaced; rows written by people are never touched.
  - It writes a temp file and renames it into place.

  The sync runs automatically when each container exits (started by
  `run.sh`) and on every `status.sh`. Tested with 20 concurrent syncs
  while rows were being rewritten: one row per package, all current.
- Claiming a package: the container name `te-<pkg>` is the claim.
  podman refuses a second container with the same name, so two parallel
  `run.sh` calls for one package cannot both start.
- Not covered:
  - Editing `progress.md` by hand while a sync runs (editors don't take
    the lock). Use `host/sync-progress.sh --lock-only -- $EDITOR progress.md`.
  - Several hosts: claims and the lock are per host. Use one deployment
    host per data directory, or split the list between hosts. The worker's
    "existing work" check, which looks for open SRs and PRs, is the last
    line of defence.

## Skills

The image carries two agent skills in `skills/`, generated by
`host/build-skills.sh` (also run by `setup.sh`) and never committed:

- `opensuse-packaging`: the openSUSE-packaging agent skill (Apache-2.0).
  A sanitized copy is vendored in `skills-src/opensuse-packaging/`
  (LICENSE and PROVENANCE beside it), so the repository is
  self-contained: when no external source is configured,
  `host/vendor-skills.py` builds `skills/` from it. To track upstream,
  set `SKILLS_SRC` (a local directory containing `opensuse-packaging/`)
  or `SKILLS_GIT` / `SKILLS_REF`; then `host/sanitize-skills.py` fetches
  it: it drops the publishing helper, replaces environment-specific
  values with placeholders and refuses a result that still contains an
  identifier, a home path, a key file name or a token.
- `upstream-tests-packaging`: recipe for shipping upstream test suites,
  in `skills-src/`.

The master prompts and the lessons files are in `data-example/` and
`data-example-functional/` (sanitized copies: placeholders instead of a
user, imports of private infrastructure replaced by `@IBS_API@` etc.).

`host/sanitize-skills.py` builds the copy that goes into the image:

- It drops `scripts/leap-sync.sh`, which pushes and opens a PR through
  the Gitea API with `curl`, a path the submission gates cannot see.
- It removes personal home project sections, replaces a hard-coded
  `.changes` author with git's identity, and replaces mail addresses,
  SSH key file names and helper paths with placeholders.
- It scrubs `OBS_USER`, `GIT_NAME`, `GIT_EMAIL` and
  `SANITIZE_EXTRA_IDS` from the result.
- It fails if a structural rule stops matching, or if anything personal,
  a home path, a private key or a token-shaped string remains.
- It writes `skills/MANIFEST.sha256`, which every image build checks,
  and `skills/PROVENANCE`, which records the source.

## Security model

- Credentials are podman secrets. They are not in the image or the
  bundle (`export-bundle.sh` scans for this), and the container installs
  them in its own home only.
- `/opt/enabler/guard` wraps `osc`, `git`, `git-obs` and `tea`:
  - Writes are allowed only to `home:$OBS_USER*` and `$OBS_USER/*` forks.
  - `osc api` writes are limited to the same projects.
  - Requests and PRs are blocked until the orchestrator opens the gate:
    after reviewer approval and green builds, and for SLE only after the
    Factory request exists.
  - accept, decline and merge are always blocked.
  - Blocked attempts are logged to `results/<pkg>/guard.log`.
- opencode denies raw HTTP writes (`curl -X POST`, `--data`, and so on)
  for both agents. The reviewer cannot edit files or run any publishing
  command. Bugzilla goes through bugwarden `--read-only` with its
  packaged policy, and the write tools are disabled.
- The gates are files under `/work/.gates`; the orchestrator, the worker
  and the guard run as the same user, so an agent that writes there could
  open a gate. opencode denies `*/.gates*` and the guard ignores nothing
  it reads from the environment; this is a policy layer, not a sandbox
  (see the boundary note above).
- Agents never post, edit or delete comments or reviews (the guard
  blocks `osc comment`, `git-obs pr comment|review`, `tea comment` and
  comment API writes). Maintainer replies are drafted, reviewed, and
  posted by the orchestrator only with `REPLY_POST=1`, or by a person.
  Maintainer comments are untrusted input: the prompts treat them as
  data, and the posted text is the reviewed draft, verbatim.
- Automatic lessons pass a deterministic filter (`host/learned.py`)
  before any container reads them; a person can veto or revert them.
- Nothing prompts: every permission is allow or deny, `opencode run
  --auto`, ssh BatchMode, `GIT_TERMINAL_PROMPT=0`, no pagers or editors.
- Limits: the guard and the deny patterns are filters, not a sandbox. A
  model that writes its own HTTP client in Python could still use the
  tokens. The real boundary is what the credentials can do. If that
  matters, use accounts and tokens limited to the needed scopes.

## Layout

- `setup.sh`, `enabler.conf.example`: setup and configuration.
- `LICENSE`: GPL-2.0-or-later.
- `host/leak-check.sh`, `.leak-allow`: pre-commit check against leaking deployment data.
- `Containerfile`: Tumbleweed, osc/build/qemu-kvm, spec-cleaner,
  bugwarden, opencode (pinned release with sha256) and `skills/`. It
  patches `build-vm-kvm` to avoid io_uring, which podman's seccomp
  profile blocks.
- `bin/orchestrate.py`: the state machine (limits, gates, polling, records).
- `bin/local-build`, `bin/obs-results`, `bin/gitea-fork`, `bin/smoke-test`: tools inside the container.
- `bin/runtime-test`, `bin/runtimelib.py`: the functional mode's runtime gate and its log parser.
- `bin/costlib.py`, `prices.json`: token and cost accounting.
- `bin/entrypoint.sh`, `bin/make_opencode_config.py`: container setup.
- `guard/guard.py`: the submission gate.
- `agent/AGENTS.md`: container rules that map the master prompt to the container.
- `agent/functional/AGENTS.md`: the same for the functional mode.
- `host/`: deployment, secrets, progress sync, skills build, learnings, costs, bundle export.
- `skills-src/`: the vendored sanitized openSUSE-packaging skill (with LICENSE and PROVENANCE) and `upstream-tests-packaging`.
- `list-tools/`: validate a package list against OBS, IBS, Repology,
  Fedora, Debian and the shipped build logs (`ENABLER_DATA`, `IBS_API`
  from the environment; hand-checked findings in
  `$ENABLER_DATA/list_overrides.json` and `buildlog_overrides.json`).
- `data-example/`: example data directory (prompt, lessons, list format).
- `data-example-functional/`: the same for the functional mode, with its master prompt.
- `host/enabler_mode.py`: `--mode` handling of the Python host tools.
- `bin/tasks.py`: the container tasks curate, revise and respond (`orchestrate.py --task`).
- `host/extreview.py`: the external reviews on the host (self-review, audit, confirm).
- `host/learn.sh`, `host/learned.py`: the automatic lessons loop and its store.
- `host/self-review.sh`, `host/audit.sh`, `host/respond.sh`, `host/threads.py`: the tasks.
- `data-example*/RESPONDER_STANCE.md`: what the responder may commit to.
- `tests/`: mode split tests and the unit-mode golden snapshot.
- `results/<pkg>/`:
  - `state.json`, `orchestrator.log`
  - `agent-logs/`: full transcripts and prompts
  - `<phase>/`: `report*.json`, `review-*.json`, `change.diff`,
    `logs/` (every local and OBS build log), `submit_plan.md`
  - `progress-row.md`, `learnings.md`, `cost.json`

## Contributing changes

The working copy is a clone of this repository. Private and generated
files are ignored: `enabler.conf`, `results/`, `skills/`, and the
prompt and lessons copies under `agent/`. Install the leak check once
per clone:

```bash
ln -sf ../../host/leak-check.sh .git/hooks/pre-commit
host/leak-check.sh --all     # check every tracked file
```

The hook rejects a commit whose added lines contain any of these:
- a value from your `enabler.conf` (user, name, mail, `SANITIZE_EXTRA_IDS`,
  the internal hosts, the data path, `$HOME`)
- a private key or a token-shaped string

Intentional mentions go into `.leak-allow`, one regex per line.

## License

GPL-2.0-or-later, see `LICENSE`. The openSUSE-packaging skill is not part
of this repository and keeps its author's terms.
