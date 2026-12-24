# 006 - End-to-end tests in six minutes

## User Story

Every change of pkgmgr waits for five end-to-end jobs, one for each Linux
distribution, and the slowest of them needs almost eleven minutes while every
other job is done after four and a half. Most of that time goes into work that
is the same on every distribution, or that one job does several times. From now
on each distribution proves only what can differ there, the rest runs once, and
nothing that was proven before is lost.

As the maintainer of pkgmgr, I want the slowest end-to-end job to take at most
six minutes, so that a change does not wait for proofs that repeat each other.

## Reason: where the minutes went

Run 51319915732, read from the timestamps of its logs. The log marks the start
of six tests exactly; files between two marks have one common time.

| Minutes | arch | debian | ubuntu | fedora | centos |
| --- | --- | --- | --- | --- | --- |
| Image build | 0.7 | 1.2 | 1.8 | 2.0 | 1.2 |
| First start as user *nix* | 0.7 | 0.8 | 0.7 | 0.7 | 0.8 |
| Test container until the first test | 0.4 | 0.4 | 0.5 | 0.4 | 0.3 |
| *branch_commands*, *branch_help*, *changelog_commands* | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| *clone_all*, *config_commands*, *install_makefile_three_times* | 1.4 | 1.6 | 1.8 | 1.6 | 1.2 |
| *install_pkgmgr_\** (3 files) and *list_commands* to *tools_help* (10 files) | 0.7 | 0.7 | 0.9 | 0.8 | 0.5 |
| *update_all_no_system*, by *nix run* | 2.3 | 2.2 | 2.6 | 2.3 | 1.9 |
| *update_all_no_system*, installed command | 1.7 | 1.6 | 1.9 | 1.8 | 1.4 |
| *update_pkgmgr_system*, by *nix run* | 0.1 | 0.1 | 0.1 | 0.2 | 0.1 |
| *update_pkgmgr_system*, installed command, and *version_commands* | 0.2 | 0.2 | 0.2 | 0.2 | 0.1 |
| Checkout and end | 0.2 | 0.2 | 0.2 | 0.1 | 0.2 |
| **Whole job** | **8.4** | **9.0** | **10.7** | **10.0** | **7.8** |

## Decisions (2026-12-23, confirmed with the approval of this file)

1. **The folder says where a test runs**: *tests/e2e/every_distro* on all five,
   *tests/e2e/only_\<distribution>* on that one. *scripts/test/test-e2e.sh*
   reads the folders and stops when a test lies in none of them, when a folder
   names no known distribution, or when a folder holds no *\_\_init\_\_.py*, as
   unittest passes over it then. Rejected: a list of test names in the script
   (a new test that nobody enters there would never run).
2. **Every distribution keeps what can differ there**: the package of the
   distribution, the installation by Nix and by venv, the Nix build, the start
   of the installed command and of *nix run*, *update --system*, and
   *update --all* with the installed command. After each update *version* has to
   read the installed pkgmgr from the Nix profile.
3. **The rest runs once**: Arch has the shortest image build and takes the
   command line and everything that reads the clones; CentOS has the shortest
   tests and takes *update --all* by *nix run*, followed by the installed command
   over everything that is there already. The program of *nix run* has the same
   store path on all five distributions, so four of its five runs repeated the
   first.
4. **Suites run side by side**, each in its own container that starts from the
   image under test, beside the first start as user *nix*. Rejected: one more
   job for each suite (it would build the image again); one common Nix volume
   (two containers would write the same profile).
5. **The repositories are cloned once** for all tests that read them. Two tests
   of *changelog* were skipped in every run because they came before the
   clones; now they run.
6. **A test that never ran is removed**: *test_tools_commands.py* was skipped
   everywhere. *tests/unit/pkgmgr/cli/commands/test_tools.py* fails when one of
   the three commands starts a wrong program, opens a wrong directory or is not
   known.
7. **The time of each test and of the clones is in the log**, so that the next
   slow one is seen without a calculation.

## Acceptance Criteria

- [ ] The slowest end-to-end job takes at most six minutes:
      *gh run view \<run> --json jobs*.
- [ ] Every distribution runs all folders of *tests/e2e/every_distro*, and
      only Arch and CentOS run one more:
      *make test-e2e PKGMGR_DISTRO=\<distribution>*.
- [ ] A failing suite is named and fails the job, also when the others pass:
      the same command with a broken test.
- [ ] No end-to-end test is skipped: the logs of the five jobs hold no
      *skipped=*.
- [ ] A pattern that matches no test of the distribution fails:
      *make test-e2e PKGMGR_DISTRO=debian TEST_PATTERN='test_clone_\*.py'*.
- [ ] A test outside these folders fails the job and is named, and so does a
      folder without *\_\_init\_\_.py*: the same command with a new
      *tests/e2e/test_new.py*, then with *tests/e2e/only_arch/new/test_new.py*.

### Tests

- Unit and integration: n/a: the change is the way the end-to-end tests run.
- E2E: the tests themselves, on all five distributions.
