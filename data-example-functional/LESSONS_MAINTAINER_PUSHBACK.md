# Lessons: maintainer pushback on -tests subpackages

How to answer the recurring objections to shipping upstream tests as a
`<pkg>-tests` subpackage, the answers that worked, the ones that did not, and
the process playbook. Collected from the SRs and PRs handled in December 2026.
Keep this file aimed at humans and at the responder, not only the worker.

## Do not be a people pleaser
An LLM tends to agree, to apologize, and to abandon a valid change after one
objection. Resist that. A package maintainer is the steward of the package,
not the owner of the distribution, even when they talk like the owner. Their
preference is an important input, not the final word on whether installed
tests are useful.

Separate the two cases. A technical defect (manual linking, manual stripping,
a broken package, a real flakiness risk) you fix. A preference or an
ownership claim you answer once with the facts, offer the alternatives, and
ask for a project level decision. Do not give up valid coverage just to end
the conversation, and do not treat one maintainer's preference as the
project's policy.

## The maintainer's real point: packages serve more than their primary use
No written policy says a package must also serve QE workflows and QE
standards. Packages exist for users first, and a maintainer is justified in
asking why they should carry a second purpose. But a distribution does
benefit when packages also serve QE and openQA, and that is a legitimate
expectation, not a favour. The honest consequence is that the extra use adds
build load, flaky-test maintenance and support work, and that cost lands on
the maintainer.

So do not ask for the second purpose and leave the cost with them. Say plainly
that QE carries it:
- QE fixes or disables a broken test quickly, with a skip that names the
  reason, or reverts the change.
- QE is reachable for build time failures caused by the tests.
- QE is willing to own the test packaging where the maintainer prefers, for
  example the separate QE owned package.
- QE keeps the tests and the skip list in sync with %check.

This willingness, stated plainly, is what makes the request credible. It is
also a real answer to the maintenance concern, not a slogan.

## Response discipline (what worked)
- Answer each objection once, with one concrete fact and the commitment. Do
  not re-argue the same point.
- Acknowledge the valid technical part first, fix it, then state the different
  goal. Example: "You are right that %check is enough for the build time
  safety net, and this change leaves %check as it is."
- Respect a final project decision, but do not mistake one maintainer's
  preference for a project decision.
- Never make it personal. Do not say the decline is unfair or that they erase
  your work. Keep the public record technical.
- When the reason for declining changes each round, say so once, respectfully,
  and ask to settle the criteria for all packages at once.
- When a maintainer cites an unwritten rule (for example "no manual linking or
  stripping"), ask where it is documented, then teach it to the prompt and
  these lessons. That is how the no-manual-linking rule was adopted.
- Verify the maintainer's factual claims against the package history before
  answering (spec, `osc log`, `osc cat -r N`, target vs branch).

## Argument catalog

### 1. "Installing test suites is not useful" / "running it during the build is fine, installing makes no sense"
Valid part: %check already gives a build time safety net; an installed
payload is extra.
Answer: %check answers "does it build with our toolchain and flags on our
architectures". Installing answers a different question: can QE run the
upstream suite against the installed package, version matched, with no
source, compiler or network build dependencies, on a real system. It is
opt-in, nothing depends on it, and the main payload is unchanged. It also
lets QE reuse the upstream suite instead of writing and maintaining an
equivalent one.
Avoid: re-explaining %check, the "more tests is better quality" slogan, and
abandoning the change after the first "not useful".

### 2. "Was running the suite in %check not enough?"
Valid part: for a safety net, yes.
Answer: the change leaves %check as it is. The installable package is a
different layer. It lets QE and openQA run the same suite against the
installed package on a real system and wire it into the functional and
integration workflow, which the build time run cannot reach. Runtime is a
different environment with different packages, kernel, libraries and
configuration than the build system. It is opt-in and the payload is
unchanged.

Winning reply (gc, clibs/gc PR 1, comment 349606; the maintainer merged it within
hours on 2026-12-13). Keep it this short, lead with his valid point, do not
re-explain %check:

> Thanks. You are right that %check is enough for the build-time safety net,
> and this change leaves %check as it is. The installable package is for a
> different layer. It lets QE and openQA run the same suite against the
> installed package on a real system and wire it into the functional and
> integration test workflow, which the build-time run cannot reach. Runtime
> is a different environment with different packages, kernel, libraries and
> configuration than the build system. It is opt-in and the main payload is
> unchanged.

It worked because it agreed on the build-time point in one line, named the
runtime layer, kept the environment difference concrete, and closed with
opt-in and payload unchanged. No defensiveness, no second explanation of
%check.

### 3. Manual linking and manual stripping (fragile, use macros)
Valid part: true. Hand gcc/ld/relink/chrpath/patchelf is fragile and breaks
with upstream changes. A hand strip can produce empty or wrong -debuginfo and
rpmlint warnings.
Answer and adopted policy:
- No manual gcc/ld, no relink, no chrpath/patchelf, no patch to upstream
  build systems if it can be avoided.
- Build the tests with the project's own option (`-DCMAKE_SKIP_BUILD_RPATH=ON`,
  meson `build_rpath`/`install_rpath`, autotools `--disable-rpath`) and set
  `LD_LIBRARY_PATH` to `%{_libdir}` in the runner.
- Drop the manual `strip`. Let rpm strip the installed binaries and split
  -debuginfo. There is no written policy to point at, but the reason is rpm's
  automatic strip and the debuginfo split, plus rpmlint.
- If the build system cannot avoid a build RPATH or an install patch, the
  outcome is `needs_upstream`, not manual surgery. Installing
  `check_PROGRAMS` the normal build already produces (pattern E) is still
  fine.

### 4. "Same suite twice", flakiness, skip list drift
Valid part: running the same suite in two places with different configs can
diverge, and flaky suites are a real maintenance cost.
Answer: the -tests run is opt-in and in a different environment. Keep the
runner's skip list in sync with %check. Fix or skip a flaky test by name,
never hide a failure. Check the spec: a build time %check that discards its
result with `|| true` gates nothing, so the -tests run is the only place the
suite actually gates.

### 5. "Upstream did not intend the tests to be installed" / needs a patch
Valid part: true. Forcing install rules that upstream deliberately does not
ship, with a patch, is fragile.
Answer: `needs_upstream` (ask upstream to install its tests), or build the
already built `check_PROGRAMS` without a patch (pattern E), or the separate
QE owned package (see below), or do not ship.

### 6. "This adds complexity to the spec file"
Valid part: true. Keep the spec simple.
Answer: simplify. Glob the built test binaries instead of a hardcoded list.
Install a layout where relative paths resolve (for example `test/` with a
sibling `tools/`) so the harness works without sed rewrites. Drop dead
`suse_version` branches and dead sed guards. If a step is needed for rpmlint
or loading (for example a RUNPATH strip), say why in one line.

### 7. Maintenance burden, "I am the one who maintains it"
Valid part: real.
Answer: I own it. A fix or a revert is a small follow up. It is opt-in. And
the separate QE owned package removes the maintenance from the maintainer
entirely.

### 8. "Explore alternatives first" / the multibuild test flavor
What it is: a `test` flavor that builds the tests against the installed
library and runs them in `%check`. No shipped package, no manual strip, no
separate runner.
Our analysis: it is a legitimate build time check against the installed
library. It does not give QE or customers an installable test to run on their
own system, it still needs a patch to link system libraries, and it tests the
published library so it can lag a version bump.
Answer: use it as a build time complement. For QE runtime, the -tests package
(or a separate QE owned package) is still needed.

### 9. Freeze, "I will not review this package until the general approach is settled"
Handle: stop iterating that package. Record the facts. Ask to settle the
criteria once. Propose the concrete model (upstream installs tests -> -tests;
upstream does not -> test flavor or needs_upstream; maintainer refuses
maintenance -> separate QE owned package).

### 10. "Other distros keep tests in the source package when upstream does not install them"
Answer: agree in part, then apply the criterion (upstream intent). For the
rest, use the test flavor, needs_upstream, or the separate QE owned package.

### 11. "No user ever asked for test packages"
Answer: the consumer is QE and openQA, and customers who choose to run them.
Say it once. Opt-in. Do not argue the value.

## The separate QE owned package (fallback when the maintainer refuses)
Idea the maintainer may accept: a separate source package `<pkg>-tests` owned
and maintained by QE, so the upstream package and its subpackages stay
untouched and the maintainer does not maintain anything.
Requirements that make it trustworthy:
- Same package version as the upstream package, and `Version:` is that
  version.
- `Source0` is the matching upstream tarball.
- `BuildRequires: <pkg> = %{version}` and a build guard (`rpm -q --qf
  '%{VERSION}' <pkg>`) that fails loudly on a mismatch.
- `Requires: <pkg> = %{version}` at runtime, so it does not install beside a
  different version.
- It is a new package, so the devel project owner has to accept or sponsor it.
- It scales only with automation to bump the version when upstream moves. It
  is a per package fallback, not the general model.

## Process playbook
- Separate the goals in every discussion: build time gate, distributable
  runnable tests for QE and openQA, and the customer running tests in their
  own environment.
- Keep the public SR or PR technical. Keep organizational context (staffing,
  reorg, deadlines) in a private channel and say only one short sentence if
  it is needed at all.
- If the reason changes each round, name it once and ask for agreed criteria.
- Fix the mechanism (no manual surgery) regardless of the policy debate.
- A policy block that stops many packages belongs in the devel project or a
  mailing list, not in per package comments.
- A final project decision is respected. One maintainer's preference is not a
  project decision, so do not cave on a valid change just because they insist.

## Evidence techniques
- Read the spec `%check` and check whether it actually gates. `|| true` and a
  "sometimes fails" note mean it gates nothing.
- Use `osc log` and `osc cat -r <rev>` to see who changed `%check` and when.
- Compare the branch with the target devel project to separate our change
  from repo or infra problems (the target resolves it, the branch does not).
- Check whether a failure already exists in the target before blaming the
  change.

## Reusable reply templates
- Four contexts: upstream CI, OBS %check, openQA as system and integration,
  customer environment. Each answers a different question.
- Installation value for QE: install and run against the installed package,
  version matched, no source or toolchain, reuse instead of writing our own.
- "It does not do what I am trying to do": a build flavor compiles and runs in
  the build root and discards the result, so a user still has nothing to
  install and run.
- "No manual strip, rpm strips": no written policy, but rpm strips and splits
  debuginfo, so the manual strip can go.
- "Let us settle the criteria": once, for all packages.
- Separate package: QE owned, version pinned, upstream package untouched.
- "%check was not enough?" Winning reply (gc PR 1, merged on the spot):
  agree that %check covers the build-time safety net and is unchanged, name
  the different layer (QE and openQA on a real system, runtime with different
  packages, kernel, libraries and config), close with opt-in and payload
  unchanged. Short, no re-explaining %check.

## Index of the December 2026 cases
- tiff 1403893 (spec complexity). Simplified packaging, kept a small RUNPATH
  strip because rpmlint requires it.
- libtasn1 1404134, re2c 1405281, and several others ("installing is not
  useful"; the separate package you own was offered for re2c).
- tpm2.0-tools 1405280 (tests only packaged, not run in OBS; answer: openQA,
  QE and customers at runtime).
- gc clibs/gc PR 1 (was %check not enough; the section 2 winning reply got an
  immediate merge on 2026-12-13).
- libmspack 1404983, libidn, libidn2, taglib (manual linking, stripping,
  patch, flakiness, multibuild alternative).
- valkey 1405545 (freeze plus flaky suite; `%check` is `|| true`).
- re2c-tests prototype (separate QE owned package, version pinned).
