# Data directory example: integration mode

The integration mode (`--mode integration`) writes openQA-agnostic tests
for os-autoinst-distri-opensuse that run the `-tests` subpackages the
functional mode shipped, and carries each pull request to a merge. Copy
this directory, point `ENABLER_DATA_INTEGRATION` in `enabler.conf` at
the copy, and refresh the list.

| file | used by | content |
|---|---|---|
| `integration_order.csv` | `host/next-packages.sh --mode integration`, the orchestrator | the packages, by priority (format below) |
| `INTEGRATION_PROMPT.md` | every worker and reviewer of this mode | the master prompt |
| `RESPONDER_STANCE.md` | the respond steps (read from `/data`) | how to talk with the human reviewers; its style rules are also linted in code |
| `LESSONS*.md` | every worker and reviewer of this mode | lessons, starting with the review rounds of #27742 |
| `HOLD.txt` | `host/next-packages.sh` (optional) | packages never picked, one per line |
| `WATCH.txt` | `host/integration.sh watch` (optional) | packages whose PR stays attended until it has the required human approvals; `template` allows shared code and two commits |
| `progress.md` | `host/sync-progress.sh --mode integration` | one row per package, merged from `results-integration/` |

`LESSONS_AUTO.md` is written by `host/learn.sh --mode integration` after
every finished run and read by every later model call of the mode.

The files may use the placeholders `@GH_USER@`, `@GIT_NAME@`,
`@GIT_EMAIL@` and those of the other modes.

## integration_order.csv

| column | meaning |
|---|---|
| `priority_rank` | order; SLE presence first, then bug sensitivity, then coverage |
| `package` | source package (the results directory name) |
| `tests_binary` | the `-tests`/`-test`/`-testsuite` binary in Tumbleweed |
| `sle` | where the source package ships (`15-SP7`, `16.0/16.1`); the test binary itself is not in SLE |
| `bug_sensitivity` | `max(weighted Bugzilla score, bugs_5y + 2 * CVEs_5y)` |
| `coverage_pct` | function coverage of the main package by the `-tests` suite (funkoverage), when measured |
| `round2` | `yes` when the functional mode created the subpackage |
| `pattern` | `contract`, `contract_nopass`, `gdtr` or `legacy` (see the master prompt) |
| `runner_prints_pass` | whether the round-2 runner prints `PASS <case>` lines |
| `runner` | runner path or invocation |
| `notes` | free text |

`host/next-packages.sh --mode integration` returns only rows whose
`pattern` is in `PATTERNS` (default `contract`). Widen it when the
shared helper supports more runners, for example
`PATTERNS="contract contract_nopass"`.
