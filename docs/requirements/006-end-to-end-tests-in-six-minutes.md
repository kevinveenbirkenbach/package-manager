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

## Where the minutes went on 2026-12-26 and 2026-12-27

The last three green runs with end-to-end jobs. Runs 52006519420 and 52076958134
had version 2.25.0, run 52095618338 had 2.26.0.

| Seconds of the job | 52006519420 | 52076958134 | 52095618338 |
| --- | --- | --- | --- |
| *arch* | 383 | 398 | 409 |
| *centos* | 273 | 304 | 342 |
| *centos, only_centos* | 383 | 290 | 471 |
| *debian* | 311 | 298 | 447 |
| *ubuntu* | 321 | 285 | 421 |
| *fedora* | 211 | 244 | 425 |

The slowest jobs of each run, step by step:

| Seconds | arch, 52006519420 | only_centos, 52006519420 | arch, 52076958134 | only_centos, 52095618338 |
| --- | --- | --- | --- | --- |
| Start and checkout | 4 | 10 | 4 | 3 |
| Image build | 48 | 68 | 53 | 66 |
| of it the channel of nixpkgs | none | 23 | none | 24 |
| of it the export of the image | 4 | 10 | 4 | 13 |
| Package of the checkout | 56 | 25 | 57 | 25 |
| Development shell | 15 | 9 | 16 | 9 |
| The slowest test | 257 | 267 | 264 | 366 |
| End | 3 | 4 | 4 | 2 |
| **Whole job** | **383** | **383** | **398** | **471** |

- Every job waits for one test, *update --all*. On empty folders it
  clones 58 repositories, makes 18 virtual environments and runs *pip install* 22
  times, one after the other. *only_centos* does that by *nix run* (201, 151 and
  291 seconds) and updates it with the installed command (57, 44 and 68).
- The installer of Nix loads a channel of nixpkgs, 96,000 files that pkgmgr never
  reads. That took 8 to 28 seconds in each image but the one of Arch, and the
  export of the image had to carry it.
- Arch runs three suites and the first start side by side on four cores. Its
  package takes twice as long as in *only_centos*, which runs alone.
- In run 52095618338 all jobs were slow: the same *update --all* took 229 to 305
  seconds on the five distributions, against 134 to 257 in run 52006519420.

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

## Decisions of 2026-12-27 (taken without a question, open for the review)

1. **An image holds no channel of nixpkgs**: the installer of Nix gets
   *--no-channel-add* while an image is built. A real build of the image of
   CentOS took 29 seconds instead of 69 outside GitHub, and the image has 957 MB
   instead of 1.62 GB. On a computer nothing changes. Rejected: only in the
   images of the tests (they would test something else than what is published).
2. **Arch gets two jobs** like CentOS: *every_distro* and *only_arch*, each on a
   machine of its own. The job of *every_distro* keeps the name *(arch)*. Until
   the owner adds *test-e2e / test-e2e (arch, only_arch)* to the required checks,
   a red one does not stop a merge.
3. **Python 3.11 is the oldest one**, no longer 3.9. The owner decided on
   2026-12-27 to follow what Infinito.Nexus supports: it asks for 3.11, and
   CentOS Stream 10 brings 3.12. So the jobs of decision 5 are named
   *(3.11, tests/unit)*, *(3.11, tests/integration)* and *(3.x, tests/unit)*.
4. **The first criterion stays open.** In a run like 52006519420 both changes
   together should bring the slowest job below 360 seconds, which only a run on
   GitHub proves. In an hour like that of run 52095618338 they are not enough:
   the two updates of *only_centos* alone took 359 seconds there. Rejected:
   *update --all* over fewer repositories, or its two halves on two machines (the
   installed command would no longer update what *nix run* installed).

## Proposal of 2026-12-27 (taken by an agent, open for the owner)

1. **The tests need git 2.43 or newer, and all of them run from git 2.45 on.**
   With an older one the two tests about *reftable* are skipped and name that
   version, so a run under *TESTS_MUST_RUN=1* is red there. Git 2.43 is the one
   of Ubuntu 24.04. Rejected: a skip for the test about submodules, as only its
   preparation needed a newer git, and not what it proves.
2. **The integration tests run on the newest Python too**, in a job of its own
   like the others: *test-unit / test-python (3.x, tests/integration)*. The issue
   left it to the owner whether this job exists. Until the owner adds it to the
   required checks, a red one does not stop a merge.
3. ***pkgmgr update* works on several repositories at once**, by default on as many
   as there are CPUs and at most 8; *--jobs* sets the limit. What writes into a
   shared folder goes one by one: *make install*, packages of the distribution and
   of Nix, a *pip* that the user has chosen for all of them. Rejected:
   threads, as the output of the programs could not be kept apart. No run on
   GitHub has measured it yet, so the first criterion stays open.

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

With the decisions above there are seven end-to-end jobs, not five:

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
- [x] The unit tests pass on the oldest Python that *pyproject.toml* names
      (3.9 then, 3.11 since version 2.27.0) and on the newest released version,
      which was 3.15.3 when this was written: the jobs *test-python*, or
      *bash scripts/test/test-host.sh tests/unit* with each of them.
- [ ] The integration tests pass there too:
      *bash scripts/test/test-host.sh tests/integration* with each of them, or
      the jobs *test-python*, of which *(3.x, tests/integration)* has not run on
      GitHub yet. Both suites need *curl*, *git* 2.45 or newer, *gpg*, *jq*,
      *make*, *ssh-keygen* and *markdownlint-cli2*.
      On 2026-12-27 they passed by this command on 3.15.3 and on 3.9.25, with git
      2.51.2 and outside GitHub, and none was skipped.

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
