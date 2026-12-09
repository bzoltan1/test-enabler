# Data directory example: functional-test mode

The functional-test mode (`--mode functional`) ships upstream
functional tests as installable `<name>-tests` subpackages. It has its
own data directory, separate from the unit mode's. Copy this directory,
point `ENABLER_DATA_FUNCTIONAL` in `enabler.conf` at the copy, and
replace the example list with your own.

| file | used by | content |
|---|---|---|
| `tests_fix_order.csv` | `host/next-packages.sh --mode functional`, the orchestrator | the packages to work on (format below); the full starting list is `lists/tests_fix_order.csv` at the repo root |
| `ENABLE_INSTALLED_TESTS_PROMPT.md` | every worker and reviewer of this mode | the master prompt |
| `LESSONS*.md`, `*_learnings.md` | every worker and reviewer of this mode | lessons from earlier packages |
| `supported_codestreams.txt` | the SLE phase (optional) | a hint of the supported SLE codestreams, as in the unit mode |
| `HOLD.txt` | `host/next-packages.sh` (optional) | packages never picked, one per line |
| `progress.md` | `host/sync-progress.sh --mode functional` | one row per package, merged from `results-functional/` |

`host/build-image.sh` copies the prompt and lessons of both modes into
the image (`agent/` for the unit mode, `agent/functional/` for this
one), so rebuild after editing them. A container sees only the files
of its own mode. Lessons that apply to both modes (osc, Gitea, build
tooling) go into both data directories.

The files may use the placeholders `@OBS_USER@`, `@IBS_API@`,
`@IBS_GITEA@`, `@IBS_TEA_LOGIN@` and `@OBS_TEA_LOGIN@`.

## tests_fix_order.csv

| column | meaning |
|---|---|
| `package` | source package name (the key: container `tf-<package>`, `results-functional/<package>/`) |
| `priority_rank` | integer; `next-packages.sh` picks the lowest ranks first |
| `list_status` | optional; rows without it count as `valid` |

Every other column goes to the worker unchanged as a hint, for example
the scan's `how`, `effort`, `proposed_invocation` and `needs`. The
worker re-derives every claim from the real source.
