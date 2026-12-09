# Lessons from the container runs

Field notes from the 16 package runs reviewed in November 2026. They are
rules for the next run, not a replacement for the package facts in
`results/<pkg>/learnings.md`. Each rule names the run that proved it.

## Resolve the package before reading the spec

- The priority row can be a wrapper. Find the real source first:
  `openssl` -> `openssl-3` / `openssl-1_1`, `dovecot` -> `dovecot24` /
  `dovecot23`, `gcc` -> `gcc7` and the `gcc7-testresults` flavor.
  Evidence: openssl, dovecot, gcc.
- Check `_multibuild`; use `pkg:flavor` in `osc results` and
  `osc buildlog` (`gcc7:gcc7-testresults`).
- Check the request and `.changes` history for an earlier enable or
  disable before claiming "never enabled". frr was enabled in 2019 and
  the ZMQ test disabled in 2020.
- For maintenance packages, read the link target. `osc results` on the
  Update project often shows `disabled`; the build log lives in the
  linked package or the devel project (`frr`, `openssl`).

## Classify the suite by resources

- If most tests need a VM, root, loop devices, network or an appliance,
  stop as `impossible` or `blocked`; do not submit the small host-only
  subset. Evidence: dracut (24 of 26 need QEMU), libguestfs (appliance).
- An upstream tree with no `check`/`test` target is impossible, full
  stop. Prove it with `make -n check` and `make -n test`; do not invent
  a target or port Debian autopkgtests that need root/network
  (`dnsmasq`).
- "Fedora/Debian run tests" is not enough. Read `debian/rules` for
  `override_dh_auto_test`; `debian/tests` autopkgtests are not
  build-time tests (`dnsmasq`).
- A `%check` that only builds tests is not enabled. Read the log to see
  whether the harness actually ran (`frr`'s `make -C tests` did).
- `already_enabled` requires a gating `%check` in a build log. A
  `make -k check || true` in `%build` or a `-testresults` flavor is
  `blocked`, not enabled (`gcc`).
- Do not skip a real user-visible failure. It needs a bug or a blocked
  outcome, not an untracked skip (`libguestfs` xfs/swapon).

## Java bootstrap packages are out of scope in this exercise

- Do not add maven-built test dependencies to a Java package that is
  itself in the maven or maven-local build root. The test deps then need
  maven, maven needs the package, and OBS has a cycle.
- jackson-databind is the concrete case. maven BuildRequires
  jackson-databind, jackson-core and jackson-annotations. The PR test
  deps junit5, assertj-core, mockito and byte-buddy are built with
  maven-local or maven-lib. Adding them to jackson-databind recreates
  the cycle that SR 888459 fixed by rewriting the package to ant.
  PR java-packages/jackson-databind#1 was closed for this reason.
- The ant-built test deps are safe by themselves, for example junit,
  guava, guava-testlib, jspecify, picocli, opentest4j, apiguardian and
  objenesis, but they are not enough for the JUnit 5 suite.
- The existing cycle-free patterns use a dedicated bootstrap flavor.
  google-errorprone builds google-errorprone-annotations with ant and
  the main package with maven. junit5 has junit5:bootstrap. The earlier
  note that google-errorprone-annotations is maven-built is wrong. The
  annotations flavor is ant-built, which is why maven can use it.
- Future work, not this exercise. Enable these suites only in a test-only
  multibuild flavor or a separate test project that builds after maven,
  so the main ant-built jackson-databind stays bootstrap-clean. Keep
  that option open for a follow-up when the maintainers agree.
- In this exercise, mark the package blocked or out of scope with the
  cycle evidence. Do not spend a local build on it and do not add the
  test BuildRequires to the main package.

## Read the logs, not the spec

- Count per target and per architecture from the log. Automake's
  `# TOTAL: 0` can follow a real pytest summary; do not read it as zero
  tests (`frr`).
- Compare all architectures. Enabling tests exposes latent 32-bit,
  big-endian and emulation failures (`freerdp2`, `poppler`, `grub2`
  i586).
- The local host builds only x86_64 and i586. aarch64, ppc64le, s390x
  and riscv64 are verified by the branch build after the commit; never
  report them as locally green (`freerdp2`, `libguestfs`).
- Save every local log; OBS keeps only the latest per repository.
- On a failed `%check`, preserve or copy the test logs
  (`tests/test-suite.log`, `testsuite/*.log`, `TEST:*`); the console may
  show only the first abort (`systemtap`, `libguestfs`).
- A build that never ran `%prep`/`%build` is not a build attempt. Do not
  spend the budget or claim evidence for a VM/boot/dependency failure.

## Build budget

- The attempt limit is a loop guard, not a target. If a review round
  needs a rebuild after the limit, raise `LOCAL_BUILD_LIMIT`, report the
  real count, and never reset `local_build_count` (poppler accepted
  this; a reset was flagged).
- Keep the build root when the failure is in `%check`: use `--noclean`
  so the test logs survive (`libguestfs`).
- Do not delete every other build root on each call; re-downloading
  hundreds of packages consumes the budget (`crmsh` SLFO).
- One final spec per build. Text-only edits need a rebuild only if they
  change the spec or the selected tests (`libguestfs`).

## Spec and changelog

- `spec-cleaner`: compare the cleaned base with the cleaned change; the
  rule is no new findings, not an empty diff. Legacy maintenance specs
  have a large pre-existing diff; record it and do not apply unrelated
  cleanup (`dracut`, `freerdp2`, `libserf`, `poppler`).
- One `.changes` entry per change. Amend while uncommitted; if the
  committed top entry cannot be reworded, add a new same-day entry
  (`distribution`, `poppler`).
- `source_validator` rejects a malformed historical date and an
  untracked patch. Fix or `osc add` before spending a build (`crmsh`,
  `libserf`).
- `osc ci` runs services and can rewrite lines. Use `--noservice` when
  you must publish exactly the reviewed diff (`libserf`).
- A test switch can expose a product bug. File it or report `blocked`;
  do not hide it with a skip (`libguestfs`).
- For a maintenance update a bsc#/jsc# is normally expected. Flag a
  test-only change for the human gate (`gvfs`).

## Repositories and tooling

- Before superseding a request, re-read it. It may already be accepted
  and its branch cleaned; then the maintainer's fix wins. grub2 1400470
  was accepted with "I'll fix the build error in i586" before the
  branch i586 build failed; the maintainer added a tpcm patch in
  Base:System r609. Recreating the deleted branch to push a redundant
  workaround would have raced that fix.
- `osc mbranch` can create a build-disabled project. Check and mirror
  the devel package/project disables, or OBS reports failures on repos
  the devel does not build (`distribution`, `dovecot`).
- SLFO/scmsync: `osc co --output-dir` can succeed even when it prints
  "not an osc working copy". If the git tree cannot be built directly,
  build from a scratch dir with `osc build --local-package
  --alternative-project` (`crmsh`, `poppler`). LFS needs
  `git lfs fetch --all` before a push.
- `osc buildlog` argument order is `PROJECT PACKAGE REPOSITORY ARCH`.
- `local-build` infers the API from `.osc/_apiurl`; a bare `osc` in an
  IBS checkout may not. Pass `-A ibs` when needed.
- `osc meta` uses boolean `-e/-c/-R/-f/--delete` and value `-m/-F/-a/
  -r/-s/--add`; the guard parses `meta` separately for this reason.
- Shadow review files (`*shadow-*`) are intentionally inaccessible.
  Do not read them in the learnings step; they are comparison-only.
- There is no interactive approval inside the container. Write the
  planned payload to the report or plan file and stop.

## Verification details that paid off

- Check that a test is registered, not only compiled (`gvfs`: one meson
  `test()`; the other binary never ran).
- Prove `%ifarch` logic with `rpmspec -P --target <arch>` instead of
  guessing (`poppler` s390x exclusion).
- Search upstream issues before treating an arch failure as
  environment (`poppler` issue 1791).
- For Go, `-skip` removes tests without printing `--- SKIP:`; count
  filtered tests separately from upstream self-skips (`distribution`).
- For old pytest, check the option list before using `--deselect`; use
  `-k` with `and not` to avoid substring overmatches (`crmsh`).
- Use the shipped payload diff for a test-only change, not the RPM
  digest; jars and timestamps are rebuilt (`bouncycastle` lesson).

## Lessons from the latest batch, 2026-11-28

- A Debian `dh_auto_test` default is not test evidence. It is a no-op when the packaged upstream tree has no test target. Check `Makefile.am`, `meson.build` or the exact makefile from `%build` before treating the row as workable. This batch spent full runs on 7zip, cifs-utils, freeipmi, libXi, libpcap and libraw this way.
- Prove "no test target" with a configured tree. `make -n test` must fail and `make -n check` must contain no `TESTS`, `PASS:` or `FAIL:` markers. Automake always creates `check-am`, and `check-am` depends on `all-am`, so a successful `make -n check` alone proves nothing.
- The packaged source is authoritative. Check newer upstream releases only to say whether enabling would need a version update. libpcap 1.10.7 has no harness while 1.11.0 does. Do not call it workable for the packaged version.
- Test-only SLE maintenance needs a bsc/jsc or explicit maintainer approval. Bugzilla is read-only in this environment. If no tracker exists, report `blocked` and write the proposed bug payload into the report. Do not invent a reference.
- Use per-codestream `osc branch` projects for SLE when versions or repository names differ. One `osc mbranch` project can hide the real source and break the orchestrator baseline. Check the incident link and release targets, not only the update project name.
- `osc maintained` is not the full list. Check the project link chain, the maintenance incident, `supported_codestreams.txt` and, for SLFO, the project `_scmsync.obsinfo`. The branch named in `osc maintained` may not be the branch the product builds.
- `local-build` now maps `--noclean` to `osc build --buildtool-opt=--noclean`. It also puts the project and package in the log and build-root names and passes an explicit `--root`. Do not run two builds for the same project, repository and architecture in parallel.
- The local build limit is a loop guard. Raise `LOCAL_BUILD_LIMIT` for a justified review rebuild and report the real count. Do not reset `local_build_count`. Failed attempts belong in notes, not in `local_builds`. `local_builds` lists only builds that produced an RPM.
- After any spec edit, including a comment or reorder, the green log is older than the final spec. Rebuild or record sha256 equality with the built file. Do not present an older log as proof for a newer diff.
- `osc ci` and `local-build` can run source services and rewrite the spec. Use `--noservice` when the reviewed diff must stay exact, then re-read `osc diff` before committing.
- Request history is not reliable from `osc rq list` alone. Known request IDs can be missing, and old pages hide new requests. Use `osc request show` and the API. For Gitea, `git-obs pr list` and the API work where `tea` returns empty output.
- A shadow reviewer approval is not coverage of the primary review. Read the primary findings, especially the tracker, incident, final-spec and skip findings.
- Treat a maintainer workload rejection as real. Offer ownership, a one-release-cycle trial, a Tumbleweed-only scope where the logs are visible, and a revert on a false alarm. For Java bootstrap packages, keep the main package cycle-free and put the tests in a separate test-only flavor or project.
- The review loop is not one shot. The worker writes, a separate reviewer reads, the worker fixes and rebuilds. The mean was 1.5 rounds to first approval in the first six phases, and every changes-requested round ended in approval. Build time is mostly OBS wait, not model time.
- Write plan files with the file tool. A heredoc that contains a live `osc maintenancerequest` or `git-obs pr create` line can trip the guard and leave a broken shell command. proftpd hit this.
- Use package names, not file paths, for BuildRequires. A path such as `/usr/bin/perl` can be unresolvable on IBS; `perl-base` is the package. libX11 hit this.
- A test-only change does not guarantee a byte-identical RPM. Build-ids and document timestamps change. Compare the file list and the extracted content, and say that no file or code path is added, not that the payload is byte-identical. transfig review-2 caught this.
- Run `%check` after `%install` and after `%fdupes`. fdupes under `Executing(%check)` was a review major in transfig.
- A review loop can hit the round limit without a usable result. If the same finding repeats or the reviewer contradicts itself, report the conflict and the evidence instead of spending more rounds. rsyslog hit `limit_review_rounds` after five review rounds with no worker learnings.


## Lessons from the 72-run batch, 2026-11-30

Outcomes were 42 blocked, 24 impossible, 2 ready, 3 error and 1 review-round limit. Most of the blocked runs finished the work and only missed the test-only SLE tracker or a staging project. Most of the impossible runs were Debian-default false positives that the candidate list still marked easy.

- Check the test-only SLE tracker at the start of Phase B, before the build matrix. A missing bsc/jsc is the most common blocked outcome, and several runs spent 8 to 16 local builds before reaching the rule. Report blocked with the prepared diff, one diagnostic build and a proposed bug payload.
- `supported_codestreams.txt` is a hint, not a support list. It was confirmed for gvfs yet used as global, it omits SP7 and some SLFO branches, and it disagrees with `osc maintained` for many packages. Validate each Update project with `osc ls <project> <pkg>` and `osc meta pkg`; a plain `osc ls` hides link packages named `<pkg>.<incident>`.
- When several SP Update packages link to one incident source, branch that source once and build the other SP repositories with `--alternative-project`. A per-codestream `osc branch` can silently resolve to the container, and a custom target project cannot be redirected.
- One rule works: do not commit or push before the review. The publish step after reviewer approval does the `osc ci` or push, then the branch matrix builds; never open the submit request, maintenance request or PR yourself.
- A staging project name must come from the staging bot's comment on the PR and be checked for existence. Guessed names caused the two error_report runs among accountsservice, kea, gtk2 and the older ones. The bot may not build draft PRs, and the project can appear minutes late.
- Prove "no test target" with the native build system. Automake is only one case: meson (`meson test --list`), cmake (`ctest -N`), custom makefiles (`make -n -f`), b2 and ninja all need their own probe. Run probes with `timeout 20`.
- The host lacked gcc-c++, make, cmake, meson, ninja and common development headers. Several impossible proofs paid a local build or a failed configure because of it. The image now carries the common C/C++ build toolchain.
- The image only permits `sudo zypper`, and a bare `sudo` needs a password. Downloading devel RPMs with `osc getbinaries` and extracting them is the fallback when zypper cannot install.
- Each target has its own build root; a green root is removed after the build, a failed one is kept for `debugfs`. It caps the root tag with a hash to stay under the 108 byte UNIX socket limit, locks the attempt counter, and does not count disk-full or no-RPM-section failures.
- `local-build` must be run in the background and polled from its log. Workers that piped it hid the slot-wait message, wrapped it in `timeout`, or polled with `pgrep -f` (which matches its own shell) lost 20 to 60 minutes per build.
- Failed `%check` logs live inside the VM image. Recover `test-suite.log` or `Testing/Temporary/LastTest.log` with `debugfs`, or add a temporary `make check || { rc=$?; cat tests/test-suite.log; exit $rc; }`. Do not spend another build guessing.
- The test summary in `local-build` must cover automake, meson (`Ok:`/`Fail:`/`Skipped:`), ctest (`N% tests passed`), pytest and TAP. Reading only "tests passed" hid real counts in many runs.
- `.changes` lines are 67 columns, not the 72 used for SR messages. `osc vc -m` adds its own bullet, so a text starting with `- ` produced `- - ...`.
- Use `osc service run source_validator`, not `runall`. In a scmsync tree use `/usr/lib/obs/service/source_validator --outdir DIR` and create `.osc/_osclib_version` with `1.0` if needed.
- `curl -o FILE` can fail with error 23 under `/work` or `/results`; use `curl URL > FILE` or download to `/tmp` and copy. `/tmp/opencode` is not writable inside the container; use `/work/<pkg>`.
- The Gitea clone URL is `gitea@src.opensuse.org:...`, not `git@`. `osc repos` needs `-A ibs`. `osc log -r HEAD` is invalid. `git-obs pr get` can return no entries for an existing PR; use the API.
- Do not create a custom branch project. `osc rdelete` is now allowed only inside your own `home:<user>:branches:*`, so a stray branch can be cleaned up instead of disclosed.
- A `--help` smoke `%check` or a non-fatal `-testresults` run is not `already_enabled`. Only the upstream unit tests in a gating `%check` count.
- A test-only change is not always byte-identical; build-ids and timestamps change. Compare the file list and extracted content.
- A maintainer can reject a suite because it does not discriminate, not because it costs time. Agree with the technical assessment, argue practice or defer to the maintainer's planned framework, and do not oversell a parser accept/reject test as behavioural coverage.
- Project policy belongs in prjconf, not in a `%if 0%{?suse_version}` guard in the spec. Before adding a guard, read the devel project's prjconf for an existing `%_with_/%_without_<pkg>_testsuite` opt-out and check whether the SLE codestreams even share this spec. ocaml had both, so the guard duplicated policy and protected nothing; the maintainer asked for a plain default flip instead.
- A `trap 'exit 0' EXIT` or other non-fatal wrapper in an existing `%check` can be deliberate. Do not remove it unless asked, but it is not proof that the suite gates a build: report `blocked`, never `already_enabled`, for the tests it hides.
- Check a Java build cycle on the source level. `osc buildinfo` shows the installed build root, so junit5 appears to need only `maven-lib` and the chain through the source package `maven` to jackson stays invisible. Use `_builddepinfo` for the repository, map `<subpkg>` binaries back to source packages, resolve `<pkgdep>` through that map, and test whether the candidate is reachable from the test dependency. The control is `junit5 -> maven-doxia -> jackson-databind`, the cycle a maintainer closed a PR over.
- When a cycle-free result is used to justify a Java test PR or SR, state in the description that it is only an experiment and will be withdrawn if a reviewer finds a cycle. Do not present it as a policy override. Name the source-level check and the jackson-databind control path, and keep the proposal explicitly non-pushy.
- A cleared build cycle is not a green light by itself. Of the 34 Java
  candidates, 21 have no cycle with junit, hamcrest, junit5, assertj-core,
  mockito, byte-buddy or testng, but 20 of those rest on a Debian
  `dh_auto_test` default and none had a `%check` before this batch. On
  2026-12-03 the blanket hold was lifted for those 21 when tests can be
  enabled, the build is green and no cycle is added; the 13 cycle
  packages remain held. See `JAVA_PACKAGES_ON_HOLD.md`.
- `HOLD.txt` in the data directory keeps a package out of `next-packages.sh`. Use it for a class of packages that is parked pending a human decision, instead of deleting rows from the candidate list.
- A `home:<user>:branches:<devel>` project is shared by every package branched from that devel project. Deleting the project, or `osc rdelete -r`, revokes every pending request from it at once. Five requests (ibus, ibus-hangul, ibus-m17n, libXau, xkeyboard-config) were lost this way. Delete only your own package (`osc rdelete PROJECT PACKAGE`), never the project. The guard now blocks project and recursive deletes, and the prompt says so.
- When recreating a branch, mirror the devel project's build matrix in the branch project. A fresh `osc branch` project builds repositories the devel project disables, so older SLE and Leap repositories fail on patches that were never meant for them. Copy the `<build>` disables from `osc meta prj <devel>` before trusting the branch results.

## Maintainer review patterns, 2026-12-03

Collected from the 17 follow-up SRs and PRs that needed a corrective submission.

- Dead `suse_version` guards are the most common objection. Check `osc meta prj <devel>` first. If the project builds only 15.7, 16 or Factory, `%if 0%{?suse_version} > 1500` is always true and must not be added. This hit libserf, desktop-file-utils, QR-Code-generator, dump and qrencode. Project policy belongs in prjconf; if the test works on a codestream the project builds, run it there.
- Build test binaries in `%build`; `%check` only runs them. a maintainer asked for this on QR-Code-generator and dump. Do not compile inside `%check` unless the upstream test target itself does so.
- Do not reimplement upstream `make check`. mythes had a custom `check_example` shell function and output matching; the maintainer called it AI slop and pointed at the Fedora spec, which is `make check` plus the two example invocations. Use the upstream test target and the simplest Fedora-style invocation.
- Do not duplicate a suite that already exists behind a flavor or bcond. coccinelle already had a `testsuite` flavor with `spatch --ctestall`; adding a second `make check` was wrong. Enable the existing flavor with `%bcond_without` instead.
- Use `%autosetup` rather than `%patch`. fping was asked to switch. Do not carry a patch just to skip tests; use the test runner's own excludes or select the test files that work. One sentence saying the build has no network is enough; do not list every missing component.
- Keep changelog entries short. libvirt-glib was told the extra commentary was unnecessary and "Run the upstream meson test suite in %check" was enough. When a change adds a patch, name the patch file in the changelog; libserf was asked for `* libserf-tests-const-buffer.patch`.
- Remove tests that cannot work in the build environment instead of faking the environment. grub2 was asked to drop the two BootNext tests that need a real EFI host, and to drop the unnecessary `check_PROGRAMS="$unit_tests"` override.
- Do not add a BuildRequires for a symbol another required package already provides. DirectX-Headers had both `pkgconfig(gtest)` and `pkgconfig(gtest_main)` even though the `gtest` package ships both `.pc` files and upstream uses `find_library`; one is enough.
- Treat an existing non-fatal test wrapper as intentional until proven otherwise; do not remove it. ocaml kept `trap 'exit 0' EXIT` because the result is logged, not gating. A non-fatal run is `blocked`, not `already_enabled`.
- A branch project is shared. See the earlier note: delete only your package, never the project, or every pending request from that project is revoked.

## Session learnings merged from 2026-12-03

- A submit request is pinned to the source revision it was created from. A later commit does not update it. Create a new request with `osc sr -s OLD --yes TARGET PACKAGE`; the old one becomes superseded.
- `osc request` has no edit-message subcommand, and `PUT /request/{id}` is admin-only. For a wording change, edit the spec or `.changes`, commit, create a superseding request with the corrected message, and write the reply draft file the orchestrator names (it posts it after review; agents never post comments).
- `osc buildlog --lastsucceeded` can return the previous revision. Use `osc buildhistory` and `osc results` to confirm the new revision actually built. `succeeded*` can mean the last build is older than the current source.
- After a commit, re-read `osc diff`; source services can rewrite files.
- The orchestrator records the new request URL after a supersede; do not edit `progress.md`.
- Keep changelog entries minimal. Approved examples are `Run the upstream meson test suite in %check`, and name a new patch explicitly, for example `* libserf-tests-const-buffer.patch`.
- One line such as "The OBS build environment has no networking" is enough. Do not list every missing component.
- Prefer `%autosetup` over `%setup` plus `%patch`. Do not carry a patch whose only job is to skip environment-dependent tests; run the files that work, use upstream skip mechanisms, and state the excluded files and tradeoff.
- When moving commands between `%build`, `%install` and `%check`, re-check the working directory. `%cmake` leaves the shell in `build/`; `%install` and `%check` start in the source root. `pushd c` is correct in `%check`, `pushd ../c` is required in `%build` after `%cmake`. QR-Code-generator r3 failed on OBS for exactly this.
- A green local build and a review approval are valid only for the exact revision built and reviewed. Any later spec edit, including a section move or a comment, invalidates both. Rebuild and re-review the final revision.
- For a test-enablement proposal that might hit a build cycle or a maintainer policy, say in the description that it is an experiment and will be withdrawn if the concern is confirmed.
- Local verification can run in the test-enabler container with `--userns=keep-id:uid=1000,gid=1000 --device /dev/kvm`; mount `~/.oscrc` read-only at `/home/agent/.oscrc`. Never print or cat `.oscrc`; it contains credentials. Persist logs by mounting a host directory and using `tee`.
- If a build fails with infrastructure errors such as "unsupported package type" or a download failure, retry; do not count it as a test failure. `osc cat -r N PROJECT PACKAGE FILE` helps when only one revision fails.
- Check the build log for both `Executing(%check)` and the test summary. A build can succeed without running tests.
- Java cycle checks use the source-level `_builddepinfo` graph. `osc buildinfo` shows the installed build root and hides source-level cycles. Check the actual toolchain dependencies too: jzlib looked cycle-free under the common Java test frameworks but would cycle with Factory `scala`: `jzlib -> scala -> java-diff-utils -> jgit -> jzlib`. jackson-databind has `junit5 -> maven-doxia-sitetools -> jackson-databind` and `assertj-core -> xmvn-tools -> jackson-databind`. Qualify "no cycle" claims by the frameworks and toolchains checked.
- `git-obs pr set owner/repo#1 --description ...` works for Gitea PRs, including closed ones. Use it to record a withdrawal instead of reopening.
- Keep `progress.md`, `results/REQUESTS.md` and the actual OBS/Gitea state aligned. Counts drift: one report had 158 impossible while `progress.md` had 161 rows because dracut, iptables and jsch had been re-run to ready. Recompute from `report.json` before quoting a total.
- When a reviewer asks for a changelog wording change, update `.changes`, commit, supersede and reply. Do not only comment on the old request. Preserve the reviewer's wording when it is clear.
