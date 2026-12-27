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

## Where the minutes of CentOS go

Job *test-e2e (centos)*, read from the timestamps of its logs: run 51483932328
with version 2.22.0, then runs 51564300606, 51621178101 and 51663972855 with
version 2.23.0. Version 2.24.0 had no run on GitHub when this was written. The
three suites and the first start as user *nix* share four cores.

| Seconds | 2.22.0 | 2.23.0 | 2.23.0 | 2.23.0 |
| --- | --- | --- | --- | --- |
| Start and checkout | 3 | 3 | 2 | 3 |
| Image build | 90 | 64 | 76 | 63 |
| Start of the containers | 7 | 4 | 4 | 5 |
| Package of the checkout, three times | 21 | 18 | 20 | 16 |
| Development shell, three times | 60 | 41 | 45 | 38 |
| *only_centos*: *update --all* by *nix run* | 220 | 198 | 225 | 183 |
| *only_centos*: *update --all*, installed | 55 | 50 | 52 | 44 |
| *only_centos*: *version* and *help* | 9 | 7 | 9 | 13 |
| End | 4 | 4 | 3 | 3 |
| **Whole job** | **469** | **389** | **436** | **368** |

The end of each *update* is the time at which its output reached the log. The
job waits for one test. In run 51319915732, with no suite beside it, the same
first update took 114 seconds on CentOS and the development shell 15.

In run 51663972855 the two slowest end-to-end jobs were CentOS with 368 seconds
and Arch with 358. The first criterion below is therefore not met yet.

## What the unit and integration tests skipped

Both suites in the Arch container, tests that ran and tests that were skipped.
2.22.0 and 2.23.0 are read from the logs of runs 51483932328 and 51663972855,
2.24.0 was measured with *make test-unit* and *make test-integration* outside
GitHub.

| Suite | 2.22.0 | 2.23.0 | 2.24.0 | 2.24.0 with this change |
| --- | --- | --- | --- | --- |
| Unit | 1561, 14 | 1555, 14 | 1602, 14 | 1619, 0 |
| Integration | 634, 7 | 712, 7 | 792, 7 | 791, 0 |

The missing integration test starts containers and runs on the runner itself.
In run 51663972855 *test-integration* took 424 seconds and was the slowest job
of all.

## Decisions of 2026-12-24 (operator-confirmed 2026-12-27)

1. **CentOS gets two jobs**: *every_distro* and *only_centos*, each on a
   machine of its own. This changes decision 4 for this one folder: the image
   is built once more, as only a machine of its own shortens the one test that
   the job waits for. The first start as user *nix* stays with *every_distro*.
   *E2E_FOLDER* names the folder; without it *make test-e2e* runs all folders as
   before.
   Main requires its checks by name, so the job of *every_distro* keeps the name
   *(centos)*. Until the owner adds *test-e2e / test-e2e (centos, only_centos)*,
   a red one does not stop a merge. The same is true of the jobs of decision 5:
   *test-unit / test-python (3.9, tests/unit)*, *(3.9, tests/integration)* and
   *(3.x, tests/unit)*.
2. **Unit and integration tests run as a normal user**, *nix*: root still
   packages the checkout and builds the development shell, as it fills the Nix
   volumes, and only the tests drop to *nix*, without the program folders of
   root. A test about an unreadable file proves nothing as root, who may read
   every file. Rejected: a suite of its own for the tests about unreadable files
   (a new test in the wrong suite would be skipped again); the whole container
   as *nix* (it cannot write to the volumes that root filled).
3. **A missing tool fails the test that needs it, and in every job a skipped
   test fails the run**, after it was named. So does a test file that unittest
   passes over, as in a folder without *\_\_init\_\_.py*. A developer who starts
   *scripts/test/test-host.sh* gets a skip named, and the run stays green. The
   test shell of *flake.nix* holds all tools but Docker. This shell is not the
   one of the end-to-end tests, so these download nothing more.
4. **The one test that starts containers runs on the runner itself**, by
   *bash scripts/test/test-host.sh tests/docker*. Rejected: the Docker socket
   inside the test container (it would hand the machine to every test).
5. **The unit tests also run on the oldest and the newest Python, and the
   integration tests on the oldest one**, without a container, in the workflow
   of the unit tests, each on a machine of its own. *scripts/test/test-host.sh*
   installs a copy of the package into a new environment, so that the installed
   pkgmgr of the caller and the checkout stay as they are.

## Acceptance Criteria

- [ ] The slowest end-to-end job takes at most six minutes:
      *gh run view \<run> --json jobs*.
- [x] Every distribution runs all folders of *tests/e2e/every_distro*, and
      only Arch and CentOS run one more:
      *make test-e2e PKGMGR_DISTRO=\<distribution>*.
- [x] A failing suite is named and fails the job, also when the others pass:
      the same command with a broken test, or
      *python3 -m unittest tests.unit.scripts.test_e2e_script* without Docker.
- [x] No end-to-end test is skipped: the logs of the five jobs hold no
      *skipped=*.
- [x] A pattern that matches no test of the distribution fails:
      *make test-e2e PKGMGR_DISTRO=debian TEST_PATTERN='test_clone_\*.py'*, or
      *python3 -m unittest tests.unit.scripts.test_e2e_script* without Docker.
- [x] A test outside these folders fails the job and is named, and so does a
      folder without *\_\_init\_\_.py*: the same command with a new
      *tests/e2e/test_new.py*, then with *tests/e2e/only_arch/new/test_new.py*,
      or *python3 -m unittest tests.unit.scripts.test_e2e_script* without Docker.

With the decisions above there are six end-to-end jobs, not five:

- [x] The log of each test run ends with *Skipped tests:* and names every
      skipped test with its reason: *make test-unit* and
      *make test-integration*.
- [x] The unit, integration and end-to-end tests of the pull request skip
      nothing: their logs hold *Skipped tests: 0*, and a skip turns them red.
- [x] A missing tool turns the run red, and so does a run without a test or one
      that passes over a test file:
      *python3 -m unittest tests.unit.scripts.test_honest_runs*.
- [x] A job runs every folder of *tests* that holds tests, the jobs of a
      distribution run each of its end-to-end suites once, and
      *remember-tree* waits for every test job:
      *python3 -m unittest tests.unit.scripts.test_ci_runs_every_test*.
- [x] The unit tests pass on Python 3.9 and on the newest released version,
      which was 3.15.3 when this was written: the jobs *test-python*, or
      *bash scripts/test/test-host.sh tests/unit* with each of them.
- [ ] The integration tests pass there too:
      *bash scripts/test/test-host.sh tests/integration* with each of them. A
      job runs this on 3.9 only. Both suites need *curl*, *git*, *gpg*, *jq*,
      *make*, *ssh-keygen* and *markdownlint-cli2*.

## Decisions of 2026-12-26 (operator-confirmed 2026-12-27)

1. **A guard of the test jobs reads the jobs and their steps**: a test job of
   *ci.yml* or of a test workflow is reported with *continue-on-error*, with an
   *exclude* in its matrix, or with an *if* other than the skip of a tree that
   was tested before.
2. **Every run finds every test file**: a Python file of *tests* with *test* in
   its name that does not match *test\_\*.py* is named as not run, and so is a
   test file without a collected test, such as one below a folder without
   *\_\_init\_\_.py*, even when it was imported. A module that skips itself
   while it is imported counts as skipped. When *-k* picks single tests, an
   imported file counts as read.
3. **A run on this machine reads no git settings of the developer**:
   *scripts/test/test-host.sh* gives the tests an empty *HOME*, leaves out the
   settings of the system and drops the variables of git that name more of them.
   Docker keeps its settings.
4. **make test starts every folder of tests**, *tests/docker* too.

Criteria of these decisions:

- [x] A switched off test job and a fake program without the execute bit turn
      the run red:
      *python3 -m unittest tests.unit.scripts.test_ci_runs_every_test*.
- [x] A misnamed test file and one without a package are named, and a module
      that skips itself is counted:
      *python3 -m unittest tests.unit.scripts.test_honest_runs*.
- [x] The git settings of the developer change nothing, *make test* starts the
      tests with containers and a red suite in the container keeps its exit
      code: *python3 -m unittest tests.unit.scripts.test_host_suites
      tests.unit.scripts.test_container_user*.

### Tests

- Unit: *tests/unit/scripts* holds the tests of the runner, of the user in the
  container and of the jobs.
- Integration: n/a: the change is the way the tests run.
- E2E: the tests themselves, on all five distributions.
