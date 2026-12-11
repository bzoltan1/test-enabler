# Tooling lessons shared with the unit test enabler

Trimmed from the unit mode's `LESSONS_CONTAINERS.md` (runs of
2026-11-23 to 2026-12-03): only the lessons about osc, OBS/IBS, Gitea,
the container tools and maintainer review that hold for both modes.
`%check`-specific lessons are left out. Where a lesson names a branch
project, this mode's projects are
`home:@OBS_USER@:branches:installed-tests:<project>`.

## Resolve the package first
- The list row can be a wrapper. Find the real source (`openssl` ->
  `openssl-3`, `dovecot` -> `dovecot24`, `gcc` -> `gcc7`) and check
  `_multibuild`; use `pkg:flavor` in `osc results` and `osc buildlog`.
- For maintenance packages read the link target. `osc results` on the
  Update project often shows `disabled`; the build lives in the linked
  package or the devel project.
- A new BuildRequires can create a build cycle. Check it on the source
  level (`_builddepinfo`, map `<subpkg>` back to sources, resolve
  `<pkgdep>`); `osc buildinfo` shows only the installed build root and
  hides cycles (jackson-databind: `junit5 -> maven-doxia-sitetools ->
  jackson-databind`).

## Logs and builds
- Save every local log; OBS keeps only the latest per repository.
- The local host builds x86_64 and i586 only. aarch64, ppc64le, s390x
  and riscv64 are verified by the branch build after the commit; never
  report them as locally green.
- Compare all architectures: new packaging can expose 32-bit,
  big-endian and emulation failures (freerdp2, poppler, grub2 i586).
- A build that never ran `%prep`/`%build` is not an attempt; it is a VM,
  repository or dependency failure. Retry infrastructure errors
  ("unsupported package type", download failures).
- The attempt limit is a loop guard, not a target. Raise
  `LOCAL_BUILD_LIMIT` for a justified rebuild, report the real count,
  never reset `local_build_count`.
- Run `local-build` in the background and poll its log. Piping it hides
  the slot-wait message; `timeout` and `pgrep -f` cost 20 to 60 minutes
  per build.
- A green build and a review approval are valid only for the exact
  revision. Any later spec edit, including a comment or a section move,
  needs a rebuild (and here a new runtime-test run).
- `osc ci` and `local-build` can run source services and rewrite files.
  Use `--noservice` when the reviewed diff must stay exact, and re-read
  `osc diff` after a commit.
- `osc buildlog --lastsucceeded` can return the previous revision; use
  `osc buildhistory` and `osc results` to confirm the new revision
  built. `succeeded*` can mean the last build is older than the source.
- When moving commands between sections, re-check the working
  directory: `%cmake` leaves the shell in `build/`; `%install` starts
  in the source root (QR-Code-generator r3).
- A test-only change is not byte-identical: build-ids and timestamps
  change. Compare file lists and extracted content, and say that no
  file or code path is added to the other subpackages.

## Spec and changelog
- spec-cleaner: compare the cleaned base with the cleaned change; the
  rule is no new findings, not an empty diff. Do not apply unrelated
  cleanup.
- One `.changes` entry per change. Amend it while uncommitted; for the
  unaccepted top entry that is already committed, `changes-guard.sh`
  refuses a plain edit, so amend the top entry with `--amend-top` and the
  entry author. `.changes` lines are 67 columns; `osc vc -m` adds its own
  bullet.
- A rework of an unaccepted change amends the existing top entry;
  the request must add exactly one entry, never a second one.
- `source_validator` rejects an untracked source and a malformed date.
  `osc add` new files before spending a build. Use `osc service run
  source_validator`, never `runall`; in a scmsync tree run
  `/usr/lib/obs/service/source_validator --outdir DIR` and create
  `.osc/_osclib_version` with `1.0` if needed.
- Use package names, not file paths, in BuildRequires and Requires
  (`/usr/bin/perl` was unresolvable on IBS; `perl-base` is the package).
- Dead `suse_version` guards are the most common maintainer objection.
  Check `osc meta prj <devel>` first; if the project builds only 15.7,
  16 or Factory, `%if 0%{?suse_version} > 1500` is always true. Project
  policy belongs in prjconf.
- Prefer `%autosetup`. Keep changelog entries minimal and name a new
  patch or source file explicitly.

## Repositories, branches and requests
- A branch project is shared by every package branched into it.
  Deleting the project, or `osc rdelete -r`, revokes every pending
  request from it; five requests were lost this way. Delete only your
  own package (`osc rdelete PROJECT PACKAGE`).
- A fresh branch project builds repositories the devel project
  disables. Mirror the `<build>` disables from `osc meta prj <devel>`
  before trusting the branch results.
- A submit request is pinned to the source revision it was created
  from; a later commit does not update it. Create a superseding request
  (`osc sr -s OLD`), only for your own earlier request. Re-read the old
  request first: if it was accepted meanwhile, the maintainer's state
  wins.
- `osc request` cannot edit a message. For a wording change, commit,
  supersede with the corrected message, and reply to the review comment.
- Request history from `osc rq list` alone is unreliable; use `osc
  request show` and the API for known IDs. For Gitea, `git-obs pr list`
  and the API work where `tea` returns nothing; `git-obs pr get` can
  return no entries for an existing PR.
- A git staging project name comes from the staging bot's comment on
  the PR (`br.opensuse.org/status/<project>`); never guess it. The bot
  may not build draft PRs and the project can appear minutes late.
- The Gitea clone URL is `gitea@src.opensuse.org:...`, not `git@`.
  `osc repos` needs `-A ibs` for IBS. `osc log -r HEAD` is invalid.
  `osc buildlog` takes `PROJECT PACKAGE REPOSITORY ARCH`.
- SLFO/scmsync: if the git tree cannot be built directly, build from a
  scratch dir with `osc build --local-package --alternative-project`.
  LFS needs `git lfs fetch --all` before a push.

## SLE codestreams
- `osc maintained` also lists out-of-support lines, and
  `supported_codestreams.txt` is only a hint (it omits SP7 and some
  SLFO branches). Validate each Update project with `osc ls <project>
  <pkg>` and `osc meta pkg`; a plain `osc ls` hides link packages named
  `<pkg>.<incident>`.
- When several SP Update packages link to one incident source, branch
  it once and build the other SP repositories with
  `--alternative-project`.
- Check for the tracker before the build matrix. A missing bsc/jsc was
  the most common stop in the unit runs, and several runs spent 8 to 16
  builds before reaching the rule.

## Container environment
- Only `sudo zypper in <pkg>` works; bare `sudo` needs a password. If
  zypper cannot install, `osc getbinaries` and extract with
  `rpm2cpio | cpio -idm`.
- `curl -o FILE` can fail with error 23 under `/work` or `/results`;
  use `curl URL > FILE`. `/tmp/opencode` is not writable in the
  container; use `/work/<pkg>`.
- Write plan files with the file tool. A heredoc containing a live
  `osc maintenancerequest` or `git-obs pr create` line can trip the
  guard and leave a broken shell command (proftpd).
- There is no interactive approval. Write the payload into the report
  and stop.

## Maintainer review
- Treat a workload rejection as real. Offer ownership, a trial for one
  release cycle, a Tumbleweed-only scope, and a quick revert on a false
  alarm.
- Do not reimplement an upstream harness with custom output matching
  (mythes was called "AI slop"); use the upstream harness and the
  simplest invocation other distributions use.
- Do not oversell coverage: say what the tests exercise, not more.
- Remove what cannot run instead of faking the environment (grub2 EFI
  tests). One sentence like "the tests need no network" is enough.

### Maintainer pushback: recurring concerns and the answers (2026-12-10)
The same objections return on -tests packages (libidn, libmspack, taglib).
Have the answer in the request, not after a rejection.
- Same suite twice (in %check and again at runtime) causes flaky-test,
  skip-list and config drift. A real risk. The -tests subpackage is opt-in,
  nothing depends on it, and it runs in a different environment than the OBS
  build and upstream CI. Keep the runner's skip list in sync with %check, and
  fix or skip by name; never hide a failure.
- More maintenance. Real. I own it; a fix or revert is a small follow-up SR;
  it is opt-in.
- Upstream did not intend the tests installed. Then `needs_upstream`. Do not
  force it with a patch that only adds install rules or removes build paths
  (taglib). Building `check_PROGRAMS` the normal build already produces
  (pattern E) is still fine.
- Do not hand-link or relink. Adopted: build-system RPATH options plus
  `LD_LIBRARY_PATH` in the runner; never chrpath/patchelf/relink/gcc (libidn,
  libmspack).
- Do not hand-strip symbols. Valid: a hand strip can leave empty or incorrect
  -debuginfo and unstripped-symbol rpmlint warnings. Stripping is still
  allowed for now; prefer letting RPM auto-strip and check the
  -debuginfo/rpmlint result.
- "Same tests, just more times." Say once what is different: opt-in install
  for users and QE, a non-OBS environment, and other distributions ship more
  -tests. Then accept it is the maintainer's call.

Response discipline that worked: acknowledge the concern, give one concrete
fact, state the commitment, and do not argue the same point twice. When a
maintainer cites an unwritten guideline, ask where it is documented and add it
to these lessons and the packaging skill; that is how the no-manual-linking
rule was adopted. Maintainers reject on content, not on the LLM, so fix the
content. A maintainer who still declines is within their rights; thank them
and stop.
