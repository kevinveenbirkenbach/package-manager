# 008 - pkgmgr does what it says at seven known places

## User Story

Two releases left a list of small places where pkgmgr does less than it says.
It replaces a file of the user with a link, ends with success after an error,
or calls a branch deletion failed although the branch is gone. None of them is
large, but each one costs somebody a file or a search for a cause that does
not exist. From now on pkgmgr keeps what is not its own, ends an error as an
error, and says what is there and what can be done.

As a user of pkgmgr, I want it to keep my files and to report what really
happened, so that I can trust its output without checking each step by hand.

## Decisions (proposal, 2026-12-24)

Every decision below is a proposal of the agent that wrote this change. The
owner has confirmed none of them.

1. **Only a link is replaced**: a file or folder at the place of a link or of an
   alias stays, a message on stderr names it and says how to get the link, and
   the dry run says the same. A program of that name on the PATH stays too, but
   counts as the command of the repository, as before. When the place of the
   link is taken, the alias is left out as well, because it would lead to the
   file of the user. The exit code stays 0, because the repository itself is
   installed. Once the place of the alias is free, the next *install* adds the
   alias. Rejected: renaming the file (a program that looks for it would miss
   it).
2. **config init fails without its folder**: exit code 1, the message goes to
   stderr and names the setting to change. Rejected: creating the folder (a
   typing error in the config would then look like an empty folder).
3. **A package without a checkout is named, not removed**: *update* and
   *deinstall* print what the Nix profile holds of this repository, where it
   came from, how to get the checkout back and how to remove the package.
   *update* still exits 1 when the clone fails, unless *--silent* is given;
   *deinstall* still exits 0. Rejected: *nix profile remove* by *deinstall* (it
   would delete more than before).
4. **A branch deletion is judged by its result**: when the push fails, pkgmgr
   asks every push address of the remote whether it still has the branch. None
   has it: done. One still has it, has other commits of it or cannot be checked:
   a failure that names this server and the way to finish by hand. Rejected:
   reading the reason out of the text of git (it says *stale info* both for a
   branch that was never there and for one that moved). A server that hides the
   branch from readers counts as one that does not have it.
5. **A branch that only another push address has stays**: pkgmgr looks for the
   branch where it fetches, as before, so no cleanup deletes more than today.
6. **pip still speaks first**: its output stays as it is, and one line after it
   says what is wrong and what the owner of the project can add. Rejected: a
   check before pip runs (it would repeat the rules of setuptools and age).
7. **The install routine is split without a change in behaviour**: it prints the
   same words, apart from the hint of requirement 009, decision 7, and tries the
   same installers in the same order.

## Acceptance Criteria

The test commands need *PYTHONPATH=src* when pkgmgr is not installed.

- [x] **Links**: a file or folder at the place of a link or an alias is still
      there after *pkgmgr install*, and stderr names it: *python3 -m unittest
      tests/unit/pkgmgr/core/command/test_ink_keeps_files.py*.
- [x] **config init**: without the folder of the repositories it exits 1:
      *python3 -m unittest
      tests/unit/pkgmgr/cli/commands/config/test_config.py*.
- [x] **Nix profile**: with the checkout gone, *update* and *deinstall* name the
      package and both next steps: *python3 -m unittest
      tests/integration/install/test_nix_without_checkout.py*.
- [x] **Servers**: with two push addresses, *branch cleanup --apply*, *close*
      and *drop* succeed when one server never had the branch, and fail and name
      the server when it refuses: *python3 -m unittest
      tests/integration/branch/test_branch_two_servers.py*.
- [x] **Python project**: when setuptools cannot tell the folders apart, one
      line names them and the setting to add: *python3 -m unittest
      tests/unit/pkgmgr/actions/install/installers/test_python_installer.py*.
- [x] **Leftovers**: *grep -rn provider_hint src tests* finds nothing, and the
      state of the credential rotation is written by the shared helper: *python3
      -m unittest
      tests/unit/pkgmgr/core/credentials/rotation/test_state_and_envfiles.py*.
- [x] **Install routine**: no function of
      *src/pkgmgr/actions/install/pipeline.py* has more than 50 statements or a
      complexity above 8, and its tests pass unchanged: *ruff check --select
      C901,PLR0915 --config lint.mccabe.max-complexity=8
      src/pkgmgr/actions/install/pipeline.py*.

### Tests

- Unit: the kept files, the exit code of *config init*, the line about the
  folders of a Python project, the state file.
- Integration: the two servers as local bare repositories, the package without
  a checkout with a *nix* that answers from a file.
- E2E: *make test-e2e*, unchanged, as proof that install, update and clone
  still work.
