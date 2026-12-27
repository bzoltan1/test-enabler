# Handoff: test-enabler phase 3, `--mode integration` (openQA-agnostic tests on o3)

## Goal

This is phase 3 of the test-enabler fleet (repo https://github.com/bzoltan1/test-enabler,
local checkout `<repo>`):

- Phase 1 enabled upstream unit tests in `%check`.
- Phase 2 shipped 120+ upstream suites as `<name>-tests` subpackages.
- Phase 3, this work: one containerized worker plus reviewer job per
  `-tests` package. Each job writes an openQA-agnostic test for
  os-autoinst-distri-opensuse (osado), verifies it on openqa.opensuse.org
  and carries the PR to a merge.

The purpose and constraints are in the owner's blog posts:

- `<blog>/2026-12-17-The-tests-are-already-written.md`
  ("What's next": wire the suites into o3 with agnostic tests).
- `<blog>/2026-11-23-Enabling-upstream-unit-tests.md`
  (the container design, the security limits, and pacing to reviewer capacity).

The scarce resource is human reviewer time in SUSE QE and openSUSE QE.
PRs must be tiny, uniform and free of anything a human could find.

## Requirements from the owner (all implemented)

- **Candidate order.** A prioritized list of `-tests` packages: shipped
  in SLES first, then bug sensitivity.
- **Draft first.** The PR opens with `Draft:` in the title and the `WIP`
  label.
- **Internal review.** A strict worker/reviewer loop of at least 5 and at
  most 10 rounds.
- **Final external review.** The very last review before humans runs on
  the host outside the container. The owner ran out of Opus quota, so it
  uses `opencode-go/deepseek-v4.1-flash` for now (`OSADO_REVIEW_MODEL`).
  Any finding goes back to the worker. Put Opus back by setting
  `OSADO_REVIEW_MODEL=amazon-bedrock/eu.anthropic.claude-opus-5-5` in
  `enabler.conf`.
- **Ready.** Agreement, then every VR job reruns at the final head, the
  VR table is updated, then `Draft:` and WIP are removed.
- **AI reviewer.** Wait for the osado AI reviewer (`os-autoinst-review`).
  Apply what it requests or suggests, then redeploy every VR job.
- **Concurrency and humans.** 5 parallel jobs. A job is done when the AI
  reviewer and 2 humans approved and the owner merged. The owner merges;
  the containers never do.
- **Learning loop.** After the merge, the run's learnings feed the next
  jobs.
- **Human communication.** The reviewers are friends. Consider every
  request, push back only with a clear technical reason, and aim to
  please the reviewers. The style rules are in `RESPONDER_STANCE.md` and
  are also linted in code: no `:`, no em dash, never state the obvious,
  never repeat the reviewer, brief, easy words, friendly, one thank-you,
  no flattery.
- **Owner decisions** (asked during the session):
  - the owner merges, using `host/integration.sh merge`;
  - a GitHub token plus a guard;
  - verification on o3 only, because no `-tests` binary ships in SLE;
  - the reviewer pool is the `OSADO_REVIEWERS` list in `enabler.conf`;
  - skip the gstreamer packages for now;
  - humans are on Christmas holiday, so expect long waits;
  - the test drive uses **libexif**.

## Where things are (nothing is committed)

Everything is uncommitted in `<repo>`. The
owner had uncommitted work of their own before this session. Do not
commit or revert it without asking:

- the diffs in `bin/orchestrate.py`: `blocked_maintainers`, the
  `f_msg_implement` text, review check 13;
- `agent/functional/AGENTS.md`, `host/build-image.sh`,
  `data-example-functional/LESSONS_MAINTAINER_PUSHBACK.md`;
- `agent/agnostic/` (the owner's seed lessons) and `scan/`.

The edits this session made to `bin/orchestrate.py` are only the
`MODE`/`INTEGRATION`/`PROMPT`/`FIX_ORDER` lines.

New files:

- `bin/integrate.py`: the integration orchestrator. Its docstring has
  the step list. Main entry points:
  - `IRun.drive`, which runs prepare, implement, publish, vr_initial,
    review, vr_final, external_review, ready, then `await_loop`;
  - `review_loop_i`, `run_vr`, `external_review_loop`, `respond`,
    `merge_readiness`;
  - `unstack`, for a branch stacked on an open PR.
- `bin/gh-askpass`: lets the orchestrator push to the fork with the token.
- `agent/integration/AGENTS.md`: the container rules.
- `data-example-integration/`: `INTEGRATION_PROMPT.md` (worker master
  prompt), `RESPONDER_STANCE.md`, `LESSONS_OPENQA_AGNOSTIC.md` (the
  owner's seed plus round-3 decisions), `integration_order.csv` (161
  candidates), `README.md`, `progress.md`.
- The live copy for the owner is `data-integration/`.
  It is `ENABLER_DATA_INTEGRATION` and also has `HOLD.txt` with the
  gstreamer packages. Edit there and in `data-example-integration/`, then
  run `host/build-image.sh`.
- `host/integration.py` and `host/integration.sh`: `status`, `attention`,
  `merge PKG` (checks the conditions again, asks for yes), `release PKG`,
  and `extreview [--watch]`, which runs Opus for the pending requests.
- `host/fetch-integration-skills.sh`: fetches the `openqa-agnostic` and
  `openqa` skills at pinned commits into `skills-integration/`.
- `tests/test_integration.py`: tests for the linters, plan rules, merge
  conditions, review loop, external-review loop, respond round, VR
  reader, branch rules, stacking and guard.

Modified for the mode:

- **Mode wiring:** `host/common.sh` (integration arm: `CPREFIX=ti`,
  results in `results-integration/`, its env and secrets),
  `host/enabler_mode.py`, `host/run.sh` and `host/drive.sh` (`MAX_PRS`
  cap, `WALL_HOURS` 720), `bin/entrypoint.sh` (integration secrets,
  `integrate.py` as the driver).
- **Container image:** `Containerfile` (gh, openQA-client, os-autoinst,
  the distri deps, yamllint, gitlint, shellcheck; guard symlinks;
  `skills-integration/`) and `host/build-image.sh`.
- **Guard and permissions:** `guard/guard.py` (gh is read-only, openQA is
  read-only, clones blocked, `git push` blocked in this mode) and
  `bin/make_opencode_config.py` (the deny lists).
- **External review:** `host/extreview.py` has a new `osado` subcommand.
- **Supporting tools:** `host/create-secrets.py` (`te_github_token`, and
  `te_openqa_client` with only the o3 section), `host/learned.py`
  (prefix `I`, its own deny rules), `bin/tasks.py`, `host/status.py`,
  `host/sync-progress.py`, `host/next_packages.py` (`PATTERNS`, default
  `contract`).
- **Docs and tests:** `README.md` (section "Integration mode"),
  `enabler.conf.example`, `tests/test_modes.py`.
- **Owner config:** `enabler.conf` has an integration block appended:
  data dir, `GH_USER`, token path, reviewers, `MAX_PRS=5`, rounds 5 to
  10, `HUMAN_APPROVALS=2`, `EXTERNAL_REVIEW=1`, `HUMAN_WAIT_DAYS=14`.

## Owner decisions added during the session

- **Maintainer is the owner.** Module header and `runtest` metadata carry
  `GIT_NAME <GIT_EMAIL>` from `enabler.conf`, never a
  team alias; `IRun.check_maintainer` enforces both lines.
- **Autonomous decisions on review comments.** The worker decides, the
  reviewer agent reviews the decision (not only the wording), and the
  two iterate until they agree before anything is pushed or posted
  (`RESPOND_REVIEW_ROUNDS`, default 5). A sensible suggestion is
  implemented, not argued; `ask_owner` only for scope/ownership/o3 setup/
  conflicting reviewers.
- **Re-request on push.** When a respond round pushes, the orchestrator
  re-requests review from everyone whose comments it answered, plus
  approvers whose approval the push dismissed (mergify). Replies never
  ask for a re-review.

## Concurrent session warning

Another session is editing `bin/integrate.py` and the prompts and is
running integration jobs (`ti-libavif`, `ti-protobuf-c`, `ti-gc` in
`podman ps`, results in `results-integration/`). Re-read a file
immediately before editing it and run the test suite after every change.
The cross-cutting changes above and the osado work landed on top of that
session's REST-`gh api` rewrite.

## State of verification

- `python3 -m unittest discover -s tests`: 118 tests pass, and the unit
  golden snapshot is unchanged.
- `host/build-image.sh` builds `localhost/test-enabler:latest`, and every
  tool check in the Containerfile passes.
- Inside the container, on the #27742 branch, every local check the
  prompt names passes: perl -c, check_metadata, yamllint, shellcheck
  with `-e SC1091,SC2034`, gitlint, 15 test-static targets, prove t/62
  and t/63. `test-jsonnet-valid` is excluded because the image has no
  `_jsonnet` python module. The guard blocks gh writes, `git push` and
  clones.
- In the container, `IRun.prepare()` clones osado. Without the stacking
  setting it stops as `blocked` because the helper is not on master;
  with `OSADO_BASE=27742` it stacks on #27742.
- `job_facts` and `evaluate` reproduce the #27742 VR table from the real
  o3 jobs 6429331, 6429348 and 6429335.
- Template PR #27742 (osado) is at `a1b95fbc`: maintainer identity fixed,
  and the awk translator moved to a standalone, reusable
  `data/openqa_agnostic/lib/pass2tap.awk` (a reviewer's suggestion),
  with character-walk escaping instead of `gsub()` replacements. VR at
  that head: TW x86_64/aarch64/ppc64le/MicroOS/stack_tests_python pass,
  textmode job red only on `console/opencode`, both negatives rerun and
  red as expected. Body updated, review reply posted, review re-requested.
- `host/extreview.py osado` was tested with a fake `opencode` and once
  end to end with the real `opencode-go/deepseek-v4.1-flash` (one call,
  verdict written, `_model` recorded). The Bedrock profile `bedrock`
  also works if Opus is restored.
- **Not yet run:** a real end-to-end job (real models, PR creation, o3
  clones, a real Opus call, the AI bot, humans). libexif is the first
  one.

## Next steps: test drive libexif

1. The owner creates `~/.config/test-enabler/github.token`: a classic
   token with only `public_repo`. The host `gh` token has broader scopes;
   do not use it. Then `host/create-secrets.sh`, which recreates all
   secrets.
2. On the host:
   `setsid nohup host/integration.sh extreview --watch >>results-integration/extreview.log 2>&1 &`
3. `OSADO_BASE=27742 host/run.sh --mode integration libexif`. Stacking is
   needed because `run_installed_tests` is only in the unmerged #27742.
   The PR body starts with "Depends on #27742.". When #27742 merges,
   `unstack()` rebases onto master and reruns the VR jobs.
4. Watch `podman logs -f ti-libexif`, `host/integration.sh status` and
   `attention`. The run artifacts are in
   `results-integration/libexif/osado/`: report, `review-N.json`, `vr/`,
   `extreview-N.json`, `respond-N/`.
5. Expect the first real run to expose bugs in the untested paths:
   `publish` and gh PR creation, the parsing of
   `openqa-clone-custom-git-refspec` output, and `await_loop`. Debug
   them with the `diagnosing-bugs` discipline. Fix in code and add a test.
6. After libexif reaches a ready PR, `host/drive.sh --mode integration 5`.

## Known gaps and risks

- **Most runners don't fit the template yet.** About 312 of 392 round-2
  runners print no `PASS` lines, only `SUMMARY`. Examples from the
  `results-functional/<pkg>/factory/logs/runtime-gate-1.log` files:
  `file` with pass=83, librsvg with 69, zstd with 63, libevent with 18.
  The helper in #27742 reports those as a summary mismatch. Those
  packages (pattern `contract_nopass`, 67 of 161) end as
  `needs_shared_change` until the shared helper accepts aggregate
  passes. Only 26 `contract` packages fit today; libexif is one of them.
  Whether and how to change the helper is the owner's decision. Do not
  push changes to #27742 on your own.
- **gdtr and legacy packages** also end as `needs_shared_change`,
  `impossible` or `blocked` by design.
- **Credentials are a policy layer, not a sandbox.** The token is
  readable by the models (same uid). The guard and the opencode deny
  lists are the only fences, the same limit the blog post states.
- **Untested behaviour on real data:** the bot's review body format is
  assumed (`bot_suggests`), and so is the bot's behaviour on PRs with
  stacked commits.
- **Model quality.** Container models are `helmcode/deepseek-v4-flash`;
  the final review uses `opencode-go/deepseek-v4.1-flash` until the owner
  has Opus quota again.

## Suggested skills

- `openqa`: o3 job and log triage, verification runs.
- `diagnosing-bugs`: when the libexif run breaks.
- `tdd`: add a failing test in `tests/test_integration.py` before each fix.
- `sota`: route to `sota-python` and `sota-shell-scripting` for code
  changes.
- `upstream-pr-review`: only if asked to judge a generated osado PR.
- `writing-for-agents`: when editing `INTEGRATION_PROMPT.md`,
  `RESPONDER_STANCE.md` or `AGENTS.md`.
