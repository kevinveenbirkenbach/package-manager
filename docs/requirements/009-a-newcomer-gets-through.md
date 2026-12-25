# 009 - A newcomer gets through the first steps

## User Story

Somebody walked through pkgmgr 2.22.0 as a stranger and wrote down each place
where the work stopped. The command of the README ended with an error on a fresh
Ubuntu, a new project could not be made or not be installed, and removing pkgmgr
failed as well. From now on these first steps work, and GitHub tries them on a
fresh computer for each change.

As somebody who has just found pkgmgr, I want the first commands of the README
to work, so that I can judge the program and not its installation.

## Decisions (2026-12-24, taken without a question, open for the review)

1. **On a computer with systemd the installer of Nix makes its own group**:
   pkgmgr made the group *nixbld* first, with a number that this installer
   refuses. Containers and computers without systemd stay as they are. Rejected:
   giving the group a fixed number (a computer can use the number already).
2. **A group that an older pkgmgr left behind is named, not removed**: the
   installation stops and prints the command that removes it. Rejected: removing
   it (something else on this computer can use it).
3. **The project templates are part of the package**, so *create* works however
   pkgmgr was installed, and it reads no templates from anywhere else. Rejected:
   a second copy outside of the package (the two would differ one day).
4. **A new project names no folder that it does not have**: setuptools finds
   *src/* by itself as soon as there is one. Rejected: an empty package in each
   new project (its name would be a guess).
5. **create refuses an address that is none**: host, owner and port are checked
   like the name, before anything is written.
6. **A made-up alias never takes the name of a program on the PATH**. Rejected:
   no alias at all (this is a separate question to the owner).
7. **A failed installation does not suggest to skip the verification**. The
   option stays, but nobody is led to it while something is broken.
8. **The first commit of a new project holds everything**, the file *MIRRORS*
   too, and a refused first push to an empty server names the option that
   sends it.
9. **make uninstall says that the system package stays**, and how to remove it.
   Rejected: removing it (the command runs without root).

## Acceptance Criteria

- [ ] **make**: on a fresh Ubuntu with systemd, *sudo make install* ends without
      an error, twice in a row, and a normal user can start pkgmgr: job
      *computer-make* in *.github/workflows/test-virgin.yml*.
- [ ] **pipx**: the package alone brings its templates, and a project that
      *pkgmgr create* has just made can be built: job *computer-pipx* in the same
      file.
- [ ] **Old group**: a group *nixbld* with another number stops the installation
      with the way out: *python3 -m unittest tests/unit/test_nix_fixed_ids.py*.
- [ ] **Uninstall**: the lines of pkgmgr leave the shell files, and a shell file
      that is a link stays one: *python3 -m unittest
      tests/unit/scripts/test_uninstall.py*.
- [ ] **Addresses**: *python3 -m unittest
      tests/unit/pkgmgr/actions/repository/create/test_create_parsing.py*.
- [ ] **First commit**: *git status* of a new project is clean: *python3 -m
      unittest tests/unit/pkgmgr/actions/repository/create/test_first_commit.py*.
- [ ] **Alias**: *python3 -m unittest
      tests/unit/pkgmgr/core/command/test_alias.py*.
- [ ] **Failed installation**: *python3 -m unittest
      tests/unit/pkgmgr/actions/install/test_pipeline_messages.py*.

### Tests

- Unit: the old group, the shell files, the addresses, the alias and the words
  after a failure.
- Integration: n/a: a real installation is the point, and that is the next line.
- E2E: the two jobs on a fresh Ubuntu of GitHub. GitHub lends no other
  distribution, so those stay tested in containers only.
