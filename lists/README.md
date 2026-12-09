# Package lists

`tests_fix_order.csv` is the starting list of the functional-test mode: the
packages whose upstream tarball ships functional or integration tests that
can be shipped as an installable `<name>-tests` subpackage, ranked by the
scan's priority.

Columns: `package, priority_rank, sles, sles_versions, bug_suse, bug_fixed,
bug_sec, oqa_class, how, effort, confidence, proposed_invocation, needs`.
`how` is the test harness the scan saw (`custom-script`, `cmake-option`,
`autotools-check_PROGRAMS`, `meson-option`, `python-tests`, `move-files`,
`perl-tests`, ...), `needs` the resources the tests want (network, display,
root, extra build deps). `sles_versions` is empty when the package is not
maintained in the SLES 15/16 codestreams that were checked.

It is a hypothesis from reading package sources and digests, not a verdict:
the worker re-verifies every row against the real tarball before changing a
spec (see `data-example-functional/ENABLE_INSTALLED_TESTS_PROMPT.md`,
step 2). Rows whose suite turns out to be build-only, unit-only or not
relocatable end as `impossible` with evidence.

To use it, copy it into your functional data directory as
`tests_fix_order.csv`, or point `ENABLER_DATA_FUNCTIONAL` at a directory
that already has it.
