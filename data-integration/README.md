# Integration mode: live data directory

`ENABLER_DATA_INTEGRATION` points here. The directory lives inside the
repository so the prompts and the curated lessons survive a reboot and
travel with a clone.

Versioned here

| file | content |
|---|---|
| `INTEGRATION_PROMPT.md` | the worker's master prompt |
| `RESPONDER_STANCE.md` | how to answer the human reviewers, with the style rules the code lints |
| `LESSONS_OPENQA_AGNOSTIC.md` | curated lessons from the review rounds of the template PR and from the first runs |
| `integration_order.csv` | the prioritized candidate list |
| `HOLD.txt` | packages that are not picked |
| `WATCH.txt` | packages whose PR must stay attended by `host/integration.sh watch`, one per line; add `template` after a package to allow shared code and more than one commit (the base PR) |
| `README.md` | this file |

Local only, ignored by git

| file | why |
|---|---|
| `progress.md` | one row per run; it names reviewers and jobs |
| `LESSONS_AUTO.md`, `LESSONS_AUTO.json`, `LESSONS_AUTO.history/` | written by `host/learn.sh`; they quote reviewer comments |
| `*.lock` | lock files |

Those local files stay on disk, so a reboot does not lose them. Promote
what holds up from the automatic lessons into
`LESSONS_OPENQA_AGNOSTIC.md`, which is versioned.

The same prompts are mirrored in `data-example-integration/` as the
sanitized starting point for another deployment; keep the two in sync
when a rule changes.
