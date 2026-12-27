# 011 - pkgmgr runs after the first lines of the README

## User Story

A stranger copies the first lines of the README, waits for minutes while Nix is
set up, and needs root for it. A way that takes ten seconds and no root exists,
but no page names it. From now on the README starts with that way, and the way
through Nix says plainly what it does and what to type when something is
missing.

As somebody who found pkgmgr a minute ago, I want it to run after the first
lines I copy, so that I can judge the program and not its installation.

Requirement 009 has repaired the faults on this way: the group of Nix, the
templates of *create*, and two jobs that install pkgmgr on a fresh computer of
GitHub. This one is about what is still open after it.

## Reason: what happens today

Measured on 2026-12-24 on a fresh Ubuntu 24.04 with systemd, as a normal user
who may use *sudo*.

| Step | Result |
| --- | --- |
| *pipx install kpmx*, named on no page | done after 9.6 s, no root. pipx warns that the folder of the command is not on the *PATH* |
| *pip install pkgmgr*, a likely guess | installs [another program of somebody else](https://pypi.org/project/pkgmgr/). The package of this project has the name *kpmx* |
| *pkgmgr install* of a small Python project, with pkgmgr from *pipx* | "Successfully installed", but the project lies in the environment of pkgmgr, and its command is not linked |
| any command of the installed package (*/usr/bin/pkgmgr*) as a normal user, when Nix is missing | starts the installer of Nix for the whole system, with *sudo* |
| *sudo apt-get install* of another program, after the set-up of Nix has failed | that program is there, but *apt* ends with an error, because *package-manager* is half installed |

## Decisions

Status: confirmed. The owner confirmed 1 and 2 on 2026-12-25 and this whole
document on 2026-12-26, 20:56 UTC, in message 86519a990036d8fa. Do not
re-litigate the decisions.

1. **The README starts with *pipx***. The first block installs *pipx* with the
   package manager of the system, then *kpmx*, then puts the folder of the
   command on the *PATH*, then prints the version. It says that a new terminal
   is needed. Rejected: starting with *sudo make install* (it is the same on
   each system and brings Nix along, but it needs root and several minutes).
2. **Without Nix pkgmgr names the command to type and stops.** A normal user who
   starts the installed pkgmgr gets exit code 1. Nothing is installed, and
   nobody is asked for a password. Rejected: setting up Nix right away (then a
   command such as *pkgmgr list* would change the system).
3. **One sentence says that *pkgmgr* on PyPI is another project.** Rejected: a
   script from the web that is piped into a shell (one more thing to keep alive,
   and many people do not run it); a new name on PyPI (a public name is a
   decision of the owner alone).
4. **pkgmgr keeps other projects out of its own environment.** Only an
   environment that the user has activated counts as a place for a Python
   project, and never the one that pkgmgr runs from. In each other case
   *install* uses *~/.venvs/NAME* and links the command. Only *PKGMGR_PIP*, with
   which a user names a *pip*, goes before both, as it does today. Rejected: a
   warning (the project would still be mixed with pkgmgr and lost with the next
   *pipx reinstall*).
5. **The way through the distribution stays the second one**: *sudo make
   install*. The README says that it needs root, brings Nix along and takes
   minutes. Rejected: dropping it (it gives the same tools on each
   distribution).
6. **The package only brings files.** *scripts/installation/package.sh* installs
   it, then sets up Nix, then checks *pkgmgr --version*. When Nix fails, *make
   install* fails and says why, but the package is whole and *apt* works. The
   same command again repeats the set-up. Rejected: the set-up inside the
   package as today (*apt* reports the failure at every later use).
7. **The jobs on a fresh computer read their commands from the README**, not
   from a second copy, and a third computer shows what happens when the
   installer of Nix cannot be loaded.
8. **Not part of this**: other distributions on a real computer. GitHub lends
   none, so they stay tested in containers only. The page on installation says
   so.

## Approach

```mermaid
flowchart TD
    subgraph A["🧩 A · Repairs"]
        A1["🐍 Own environment for each project"]
        A2["❄️ Set-up of Nix after the package"]
    end
    A1 --> B1
    A2 --> B2
    subgraph B["🧪 B · Fresh Ubuntu computers"]
        B1{"🐍 pipx way runs?"}
        B2{"❄️ make way runs?"}
        B3{"🚫 No installer: whole and clear?"}
    end
    B1 -- "🔴 no" --> D1["🛠️ Fix, then again"]
    B2 -- "🔴 no" --> D1
    B3 -- "🔴 no" --> D1
    D1 --> B1
    B1 -- "🟢 yes" --> C1
    B2 -- "🟢 yes" --> C1
    B3 -- "🟢 yes" --> C1
    subgraph C["📖 C · The first page"]
        C1["✏️ README: pipx first, make second"] --> C2{"💬 Clear for a newcomer?"}
        C2 -- "✏️ no" --> C1
    end
    C2 -- "👍 yes" --> E1["🏁 Pull request"]
```

The first block of the README for Ubuntu:

```bash
sudo apt update
sudo apt install -y pipx
pipx install kpmx
pipx ensurepath
# open a new terminal
pkgmgr --version
```

## Acceptance Criteria

### The quick way

- [x] On a fresh Ubuntu 24.04 as a normal user, the first block of the README
      ends with the version of pkgmgr and exit code 0. The job takes the file it
      has just built in place of the name *kpmx*, and a new shell in place of
      the new terminal: job *computer-pipx* in
      *.github/workflows/test-virgin.yml*.
- [x] The job reads its commands from *README.md* and does not repeat them: its
      log shows the lines of the first block as they are run.
- [x] With pkgmgr from *pipx*, *pkgmgr install* of a small Python project links
      its command, and *pipx runpip kpmx list* does not name the project: the
      same job.
- [x] When the user has activated another virtual environment, the project goes
      into that one (*test_an_activated_environment_is_used*).
- [x] When the activated one is that of pkgmgr, the project goes to
      *~/.venvs/NAME* (*test_the_environment_of_pkgmgr_stays_clean*).

### The way with Nix

- [x] When the installer of Nix cannot be loaded, *sudo make install* fails and
      names the reason, and *sudo dpkg --audit* prints nothing after that: job
      *computer-no-installer*.
- [x] Then a normal user who types */usr/bin/pkgmgr list* gets exit code 1 and
      the command to type, nothing is installed, and nobody is asked for a
      password: the same job.
- [x] Then *sudo make install* with a working address exits 0, and pkgmgr runs:
      the same job.
- [x] An installer of Nix with a wrong checksum is named as that, not as a
      missing Nix, and is not run
      (*test_a_wrong_installer_is_named_and_not_run*).
- [x] In a container the installation works as before: *make test-e2e
      PKGMGR_DISTRO=ubuntu* and the jobs *test-virgin* pass.

### The first page

- [x] The README starts with the block above, says that *pkgmgr* on PyPI is
      another project, says that the second way needs root and takes minutes,
      and keeps at most 200 lines, as requirement 003 asks.
- [x] *docs/installation.md* explains how to install *pipx*, how to update, how
      to remove pkgmgr, that one of the two ways is enough, and what is tested
      where.
- [x] *docs/commands/repositories/install.md* describes the new place of a
      Python project from decision 4.

### Tests

- Unit: the place for a Python project and the wrong checksum.
- Integration: an installation of the built package into an empty virtual
  environment.
- E2E: three jobs on fresh Ubuntu computers of GitHub, and the jobs in
  containers as before.
