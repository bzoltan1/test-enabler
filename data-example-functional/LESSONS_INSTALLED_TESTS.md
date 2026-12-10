# Lessons: packaging installable upstream tests (`-tests`)

Source: the 24 packages in
the "Enabling upstream functional tests" blog post (all in
`home:@OBS_USER@`), plus the scan's 380-package shortlist. What worked, what
broke, and what the runtime gate must prove.

## The five patterns (verified on the 24)
- **A option flip** (most common): the build can install tests behind a switch.
  Names vary: `-Dinstalled_tests=true`, `-Dinstalled_tests=enabled`,
  `-Dinstall-tests=true`, `-Denable-installed-tests=true`, `-Dtests=true`.
  Check `meson_options.txt`/`CMakeLists.txt` upstream.
- **B move installed files**: binaries were built and installed but in `%files
  devel` (graphene, json-glib, libxmlb) or in `%{_bindir}` (davix, libppd) or in
  the runtime package (pipewire). Only a `%files` split; the payload must be
  identical apart from the move.
- **C display skip wrapper**: GTK tests. Add a wrapper per `.test` that emits
  `1..0 # SKIP no display available` and exits 0 when `$DISPLAY` and
  `$WAYLAND_DISPLAY` are unset (gspell, gtksourceview4/5). openQA has a display,
  so they run there.
- **D fix build paths**: `.test` metadata bakes in `G_TEST_SRCDIR`/
  `G_TEST_BUILDDIR`; `libfprint` had this, `libxmlb` needed `G_TEST_SRCDIR`
  added. Rewrite in `%install` with a fail-loud sed. The same class covers
  `SOURCE_DIR` compile definitions (`${CMAKE_CURRENT_SOURCE_DIR}`), `srcdir`,
  `TOOLS=../tools`, and absolute build-tree paths.
- **E autotools `check_PROGRAMS`**: binaries built only by `make check`, never
  installed (libcupsfilters, libppd). `%install` runs before `%check`, so build
  them at the end of `%build` without running the suite (`%make_build check
  TESTS=`), then install the real ELF from `.libs/` (the top-level file is a
  libtool wrapper that only works in-tree). The hand-made packages used
  `make check || :`, which also runs the suite and hides its result; do not
  copy that.
- **F custom harness**: ship the test directory plus a runner (samtools
  `test.pl`, asciidoc doctest, a shell/ctest harness). Rewrite tool and data
  paths to the installed locations.

## Layout
- GNOME installed-tests: `%{_libexecdir}/installed-tests/<name>` (binaries +
  `.test`) and `%{_datadir}/installed-tests/<name>` (data). Requires
  `gnome-desktop-testing`; run with `gnome-desktop-testing-runner --tap <name>`.
  `%dir` for both parent directories, or "directories not owned by a package".
- Everything else: `%{_libexecdir}/<name>-tests/` with binaries, scripts, data
  and a `run` wrapper; one documented invocation.
- Never require `-devel` at runtime. Test binaries link the runtime lib.

## Pitfalls that cost real time
- **Option name is not proof.** `gcab` has `installed_tests` in
  `meson_options.txt` but upstream has no installable suite; the build-time
  `%check` is all there is. Verify the option installs files (and another distro
  ships a test package) before planning.
- **%.install before %check** breaks pattern E silently: the binaries you want
  to install do not exist yet. Pre-build in `%build`.
- **Libtool wrappers** at the top level of `.libs`-less trees are shell wrappers,
  not ELF. Install from `.libs/`.
- **`%prep` runs before the build**; a sed that matches nothing is a silent
  no-op. Use the fail-loud helper and match the real call form.
- **Multibuild/man flavors**: a `-tests` subpackage in a flavor that deletes
  `%{_bindir}`/`%{_libdir}` in `%install` will be empty or break. Guard with
  `%if "%{build_flavor}" == ""`.
- **Shared spec**: guard additions with `%if 0%{?suse_version} > 1500` only when
  Leap 15 or SLE 15 build from this spec (check the devel project's repositories
  first; otherwise the guard is dead code).
- **Same tarball, same version.** Tests from git master vs the shipped release
  differ in error messages and behaviour; distribution patches change output.
- **Test data must ship.** Fixtures, images, references that live in a separate
  repo or are git LFS are a blocker; quantify how many tests use them first.
- **RPATH/LD_LIBRARY_PATH, no manual linking.** Build-tree test binaries may
  resolve the build libtiff/libfoo. Do not chrpath, patchelf or relink them by
  hand. Build with the project option that skips the build RPATH
  (`-DCMAKE_SKIP_BUILD_RPATH=ON`, meson `build_rpath`/`install_rpath`,
  autotools `--disable-rpath`) and set `LD_LIBRARY_PATH` to `%{_libdir}` in the
  runner; verify with `readelf -d` that no build path remains and the runtime
  test loads the installed lib. If the build system cannot avoid a build
  RPATH, classify as needs_upstream or carry a small test-only patch.
- **`%{_libdir}` is not expanded in `Source` files.** Use a placeholder and sed
  it in `%install` (doubled `%%` in the sed pattern).

## Runtime gate (the point of `-tests`)
Building is not enough. The package is done only when, in a clean Tumbleweed
environment:

1. `zypper install <name> <name>-tests` (plus `gnome-desktop-testing` if used)
   succeeds with only the declared runtime deps.
2. The documented command runs and the tests actually run (not "0 tests").
3. The pass/fail/skip counts are read from the log; every skip is graceful
   (exit 0) and named, and hardware/display skips are expected.
4. Nothing is read from the build tree (no `buildroot`, no source dir).
5. With `xvfb-run`, display tests run; without it, they skip cleanly.

In the container the harness is `runtime-test`: a clean KVM build root with
only `<name>-tests`, its Requires and the base system, run as an unprivileged
user without network. Its base system is larger than a minimal install, so a
missing Requires for a common tool can still pass there; derive the Requires
from the commands the runner and tests call.

## Numbers from the 24 (for expectations)
- 18 pass outright; 3 skip without display but run with one; pipewire 22/25
  (hardware/benchmark skips); libfprint 34/60 with a virtual device; gcab is
  build-time only (not a `-tests` candidate).
- Average spec change ~29 lines added, ~2 removed.

## Runner robustness (from the tiff review)
- The runner's last line is `SUMMARY: pass=N fail=N skip=N`. runtime-test and
  openQA read the counts from it. tiff printed `SUMMARY: pass=104 fail=0`;
  ImageMagick printed `groups=9 fail=0`, which is a count of prove groups,
  not tests. New runners use the pass/fail/skip form.
- A runner that runs zero tests must fail. If the glob or bin/ is empty the
  script prints pass=0 fail=0 and exits 0. End with `[ "$pass" -gt 0 ]`.
- Print the failing test's log, indented, not only its name. Redirecting the
  whole run to /dev/null hides the diagnosis.
- Do not count helper scripts as tests. common.sh is sourced by the others.
- Refiling after review, `osc sr -s <old-id>` links the new request to the old.

## Category "Needs upstream fix"

Some upstream test suites cannot run against installed files without a source
change, for example a data or helper directory compiled in from the source tree
with no runtime override. A small distro patch is possible, but in the
unattended container mode we do not spend time and tokens upstreaming it.

When the design step finds this:
- classify the package as "Needs upstream fix" instead of packaging it;
- write `<phase dir>/needs-upstream.md` (template in the master prompt) with the
  evidence, the proposed upstream change and how to verify it;
- if a test-only distro patch is small and reviewable, record it in the same
  file as the interim option and say it must be dropped once upstream ships it;
- set outcome `needs_upstream` and `needs_upstream_file` in the report; the
  orchestrator records it, do not edit `progress.md`.
Do not mark it "cannot be done": it is a candidate once upstream takes the
change, or once someone carries the patch.

Detection signals at design time: a compile-time data or helper path macro
(`...IMAGEDIR`, `G_TEST_SRCDIR`, `SOURCE_DIR`) with no `getenv` fallback; tests
that read from `${CMAKE_CURRENT_SOURCE_DIR}` or the build tree; helpers that
exist only in the build tree.

Case openexr: the tests compiled `ILM_IMF_TEST_IMAGEDIR` from the source tree,
71 call sites in 10 files. The upstream fix adds `testImageDir()` and
`testImagePath()` with `OPENEXR_TEST_IMAGEDIR`, per-file checks, and two ctest
entries. Upstream PR 2926. See `needs-upstream/openexr.md`.

## ImageMagick learnings (PerlMagick, pattern F custom harness)
- A `-tests` subpackage can be `BuildArch: noarch` while installing to
  `%{_libexecdir}` (an arch-neutral path). Guard it to the main flavor and to
  non-debug/non-asan builds with `%if !%{debug_build} && !%{asan_build}`, and
  exclude 32-bit with `%ifnarch i586` when it is not supported.
- When pruning an unused coder test directory, prune its reference data in the
  same loop. Removing only `t/<coder>` left `t/reference/ttf` (1.6M) and
  `t/reference/cgm` (60K) as dead payload. Add
  `rm -rf .../t/reference/$d`. Verify with
  `rpm -qlp <tests.rpm> | grep 'reference/'`.
- The SUSE secure policy denies paths containing `..`. PerlMagick reads
  `../reference`, so rewrite those reads to the absolute path inside the
  writable temp copy: `sed -i "s|\.\./reference|$refdir|g"`. This avoids
  shipping a second `config/policy.xml` and overriding `MAGICK_CONFIGURE_PATH`
  (the earlier draft planned both; the final change does neither).
- Use `prove -I. t/*.t`: Perl 5.26 and newer do not put `.` in `@INC`.
- Fail on zero tests. Accept a group only when `prove` exits 0 and the log
  matches `Tests=[1-9][0-9]*`; end the runner with `[ "$groups" -gt 0 ]`.
- Gate delegate directories with `magick -list format`. bzlib and zlib are MIFF
  compression tests with no format name, so run them unconditionally.
- Do not ship the separate `tests/` TAP CLI suite without a shim. It needs the
  automake test environment (`${MAGICK}`, `${srcdir}`, `common.shi`). Defer it.
- rpmlint: filter the log by subpackage name. The 14 warnings on the
  ImageMagick base package (`non-conffile-in-etc`) are pre-existing and not
  ours; `ImageMagick-tests` had 0 errors and 0 warnings.
- Container verification: `rpm -U` only the runtime RPMs (ImageMagick,
  ImageMagick-config-7-SUSE, ImageMagick-extra, ImageMagick-tests,
  libMagickCore, libMagickWand, perl-PerlMagick). Upgrading the `-devel` RPMs
  fails in a minimal container on missing `pkg-config`/`glibc-devel`.
- A devel-project submit request does not create a Factory staging build. The
  change builds in the devel project only after acceptance. Monitor the home
  project builds and `osc request show -v` for reviews.
- To refile onto a new revision with the same message:
  `osc sr -s <old-id> -r <new-md5> -F message.txt srcproj srcpkg destprj`.
  The old request becomes `superseded by <new-id>`. Get the md5 from `osc log`.
- Run one independent review pass before calling it done. It caught the dead
  `reference/` payload that both the build and the runtime test missed.

## When the suite already runs in %check

The ImageMagick request shipped the PerlMagick suite as an `ImageMagick-tests`
subpackage. That suite already runs in the package `%check`, so the subpackage
replayed the same unit level assertions and the maintainer declined it for
that reason. The decline is valid. Packaging a smoke or unit level suite that
already runs at build time is often not worth a new subpackage and its
maintenance.

Before packaging, read the spec `%check` and prove the proposed suite adds
coverage the build does not already run. For ImageMagick the valuable part is
the CLI harness under `tests/`, which drives the installed `magick` tool. It
was deferred because it needs a `common.shi` shim and the `check_PROGRAMS`
helpers. Shipping only the PerlMagick copy was the weak half.

The source tree is still the right input for osado work. When a maintainer
refuses a subpackage, the useful alternative is a QE owned openQA test that
installs the package and runs the upstream suite in the real environment. Do
not argue that the environment differs. Show the test and own it.

Response rules for a decline like this. The maintainer sees one SR and has no
knowledge of our queue or campaign. Never mention a list or a queue in a
reply. Concede the factual point, thank the maintainer, and either stop or
offer a different shape that removes the maintenance burden from the package.
