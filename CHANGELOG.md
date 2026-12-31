# Changelog

## [2.28.0] - 2026-12-31

Updates run on several repositories at once, and their output never mixes.

✨ Added:

- Update: works on several repositories at once; *--jobs* says on how many
- Release: *docs/changelog/* takes each release beyond the newest seven
- Release: with that folder a text needs a form, and what differs is named
- Release, Publish: *--release TAG* takes another version tag of HEAD
- Skills: one explains why an install was refused, one pins an owner's key

🔧 Changed:

- Pull, Push: one repository at a time asks for a password and is named
- Release: *--finish* builds the package from the tag, not the checkout
- Release: *--retry* takes the version that the changelog names first
- Release: refuses when *MIRRORS* and *pyproject.toml* name two projects
- Release: *--close* keeps the branch when GitHub gives no clear answer
- Branch: *close* stops when GitHub does not say if you may push the base
- Branch: *close*, *drop* name open pull requests that go into the branch
- Branch, Worktree: *cleanup* keeps what an open pull request goes into

🐛 Fixed:

- Branch: *cleanup* asks GitHub with the token of each owner
- Branch: *cleanup* deletes nothing while GitHub does not answer
- Branch: an ssh alias for GitHub counts as GitHub
- Release: *--finish* counts versions that only the server has a tag for
- Mirror: *merge* takes an unclear address that your config has already
- Nix: a download that breaks off is tried again, up to three times
- Worktree: Ctrl-C stops a hook with every program it started
- Code scanning: a report that cannot be written is named

⬆️ Upgrade notes:

- *update --jobs 1* is for a *make install* that starts pkgmgr itself
- *branch close* on a private GitHub repository needs a token now
- *branch cleanup*: take out a remote whose GitHub repository is gone
- A *docs/changelog/* you have already turns on the form for releases

👥 Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): all changes

## [2.27.0] - 2026-12-29

A release is tested on a branch of its own, and main stays open meanwhile.

⚠️ Breaking:

- Python: 3.11 is the oldest one now; 3.9 and 3.10 keep version 2.26.0

✨ Added:

- Release: *--finish --expect-tree* tags the tested tip of a merged branch

🔧 Changed:

- Release: stops before its first change when GitHub wants a pull request
- Install: a higher signed version from a merged branch is taken now
- Mirrors: an address that does not show where it leads is refused
- Images: all but Arch lose their nixpkgs channel and about 600 MB
- Code scanning: each download goes into a new folder of its own

🐛 Fixed:

- Help: *clone* says that it removes a clone you do not accept

🔒 Security:

- Code scanning: only you can read the alerts you download

⬆️ Upgrade notes:

- Python: take 3.11 or newer, an older one gets no updates any more
- Code scanning: delete the old folders */tmp/REPOSITORY/code-scanner*

👥 Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): all changes

## [2.26.0] - 2026-12-27

Changed:

- Install: a folder that belongs to another user is refused and named
- Install: on Arch, *yay* is not installed any more; *update* uses yours
- Clone: a repository that fails its check does not stay on the disk
- Mirror: an address that names no clear server is refused with the reason
- Publish: *--all* takes only projects that your config names for PyPI
- Publish: refuses a package whose version is not the one of the tag
- Package: the Linux packages hold only files that git tracks
- Release: more is checked before the first change, so it stops earlier
- Release: a tag on files that main never had needs *--expect-tree*
- Branch: *cleanup* keeps more and points to *branch purge* for the rest
- Branch, Release: *close* refuses while your local base is ahead
- Delete: refuses a repository whose objects another one borrows
- Config: *config add --replacement* refuses an address with a password

Fixed:

- Install: a signed state never lies behind a version the branch contains
- Create: no push after you refused the mirrors, and the author is you
- Nix: root starts no program out of the home of another user
- Images: Arch and Fedora start from their newest base

Upgrade notes:

- A missing signed state stops *install*, also with *--no-verification*
- Your own pinned keys follow the newest signed state as well
- Write a server name with other letters than a to z in its *xn--* form
- *publish --all*: *mirror merge file config* takes a project into it

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): all changes

## [2.25.0] - 2026-12-26

Added:

- Clone: *clone ADDRESS* clones a repository and adds it to your config
- Config: *config add* takes addresses and folders, one or many at once

Changed:

- Install: default repositories come in the newest state their owner signed
- Update, Pull: take that state too and name the newer commits left out
- Clone: an https address is cloned over https, *install* remembers it
- Config: *config init* writes no pin and no alias any more
- README: starts with *pipx install kpmx*, which needs no Nix
- Launcher: without Nix it names the command to type and changes nothing

Fixed:

- Install: Python projects never land in the environment of pkgmgr
- Package: a failed set-up of Nix leaves no half installed package
- List: no colour codes in a pipe or a file, and *NO_COLOR* counts
- Branch: *close* and *drop* never delete a commit made in the meantime

Upgrade notes:

- Run *pkgmgr config update* once if you did before: it renews the pins
- A fresh merge arrives with the next release of its repository
- *--no-verification* still takes the newest commit as it is
- To install into the environment of pkgmgr as before, set *PKGMGR_PIP*

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): all changes

## [2.24.1] - 2026-12-26

Fixed:

- Create: a resumed *create --remote* never renames another branch to *main*
- Version: finds a package with a dot or an underscore on Python 3.9 too
- Tests: a test that did not run turns the checks red and is named
- Images: Arch and Ubuntu start from their newest base

Contributors:

- [Oussama El Mir](https://github.com/osamaPY): Create
- [Kevin Veen-Birkenbach](https://veen.world): Version, Tests, Images

## [2.24.0] - 2026-12-24

Added:

- Unsaved: *pkgmgr unsaved* names all work that is only on this computer
- Unsaved: *--json* and exit code 3 tell a script the same

Changed:

- Delete: refuses a repository with a damaged branch, note or stash as well
- Delete: refuses one with a second repository in one of its folders
- Delete: refuses one with content of Git LFS or git-annex
- Delete: finds commits on any ref, and names that differ only in case
- Install: a file at the place of a link or an alias stays and is named
- Install: a made-up alias never takes the name of a program on the PATH
- Install: a failure no longer suggests to skip the verification
- Config: *config init* exits 1 when its folder is missing
- Create: refuses a host, an owner or a port that is none
- Create: the first commit holds every file, *MIRRORS* too

Fixed:

- Install: *sudo make install* works on a fresh Ubuntu with systemd
- Install: names the setting that a Python project with many folders lacks
- Create: finds its templates however pkgmgr was installed
- Update: names a package whose checkout is gone, and what to do next
- Branch: a deletion counts as done when no server has the branch any more
- Release: a printed command leaves no commit without a branch
- Release: a refusal in another character set ends as a normal message
- Release: the check of the changelog starts no program of the repository
- Publish: only a tag named exactly like a version counts as one
- Install: a *venv.py* in the current folder is not started any more
- Config: *config init* starts no program that a found folder names
- Uninstall: *make uninstall* works and says that the system package stays

Upgrade notes:

- An old group *nixbld* can stop *make install*, which names the way out

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): Unsaved, Install, Create

## [2.23.0] - 2026-12-24

Added:

- Release: *--retry --close* closes the branch, after the same question
- Publish: ends with one command for the repositories that are missing

Changed:

- Release: a stop before the push takes back what only the release made
- Release: a stop ends with the command that goes on, with your text in it
- Release: the commit holds only what the release writes and hooks add
- Release: a link that leads a version file out of the repository stops it
- Release: a branch name that reads like an option stops it at the start
- Release: Ctrl-C ends with exit code 130 and says what is left

Fixed:

- Release: an edit made while it runs stays out of the commit
- Release: after a failed signature the next release skips no version
- Release: when others pushed the branch, no *--retry* is named that fails
- Release: *latest* follows the versions of the server, also with *--retry*
- Release: a branch you switch to meanwhile is not pushed or closed
- Release: *--close* merges the released commit and no later one
- Release: a branch without an upstream knows the versions of the server
- Release: *--retry* names the command for a version below newer commits
- Release: a full disk no longer cuts off a changelog
- Publish: a full disk stops only its own repository

Upgrade notes:

- *release --retry --close* asks before it closes; *--force* says yes

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): Release, Publish

## [2.22.0] - 2026-12-23

Changed:

- Branch: *branch cleanup* and *branch tree* are 4 to 5 times as fast
- Install: a Makefile without *install* no longer hides the Python package
- Install: a *pyproject.toml* with only tool settings is not given to pip
- Release: the hint for a closed *main* names a branch *chore/release-TAG*

Fixed:

- Branch: *cleanup* works again where a GitHub rule locks all branches
- Release: a file named like a pattern no longer hides unsaved changes

Upgrade notes:

- *install* and *update* now set up Python packages they passed over before

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): Branch, Install, Release

## [2.21.0] - 2026-12-23

Added:

- Help: every page says what the command changes and shows examples
- Docs: one page per command in *docs/commands*, the README is a front page
- Config: *doli* and *infinito-presentation* are known without own config

Changed:

- CLI: short commands answer in about a third of the time
- Status: *status --all* reads up to eight repositories at the same time
- Version: *version --all* reads the Nix profile and packages only once
- Errors: a command that stops names the reason on the error output
- Release: a call without a type fails with exit code 2 before any change
- Navigation: *explore*, *terminal*, *code* without a repository fail with 1
- Worktree: a command stops in a worktree whose registration is gone
- Publish: builds the tagged commit, never the files of the working copy
- Tokens: *github-readonly gh* runs only commands that work on repositories
- Tokens: *github-readonly gh* checks more options that name another owner
- Verify: a *verified* entry that pins nothing fails instead of passing
- Images: the base images are pinned by digest and renewed by pull request

Fixed:

- Install: an update through Nix installs the new build and says if it fails
- Install: Nix packages of other projects stay in the profile
- Install: a failed Nix update brings the old profile back
- Install: a Debian build installs only the packages it has just built
- Install: *--preview* changes no file and starts no build
- Install: the Nix setup loads one fixed release and checks its checksum
- Release: *flake.nix* gets the new version only for the own package
- Release: a tag named *main* no longer hides that you are on main
- Release: the server comes first, also when a mirror stands before it
- Release: a changelog that is no UTF-8 text keeps its old entries
- Release: a write-protected version file stops it before any change
- Release: files with Windows line ends keep them
- Release: the layout of *pyproject.toml* stays as it was
- Release: *--prepare* stops while the newest version has no tag
- Release: *--prepare* stops when a version file is deleted but not staged
- Release: *latest* stays on a newer version that came out meanwhile
- Version, Changelog: names in a repository no longer steer the terminal
- Status: starts no hook and no file monitor of a repository
- Branch: a *--base* that does not exist is refused, not replaced by *master*
- Cleanup: the disk report and the lists show control characters as text
- Version, Changelog: *--all* goes on after a folder without git
- Config: a broken file ends with its name and the reason, not a traceback
- Config: *delete --preview* and *ignore --preview* no longer write
- Verify: a single key written as text in *gpg_keys* is read as one key
- Tokens: *github-readonly gh* sees the remotes of a partial clone
- Install: an RPM name that is no plain file name is not used as a folder
- Packages: the first start waits for a rate limit and shows what Nix does
- Stable: the tag moves in one step and is never missing for a moment

Upgrade notes:

- Scripts that read error messages from the normal output must read stderr
- Give *pkgmgr release* its type: *patch*, *minor* or *major*
- *github-readonly gh* refuses *auth*, *config*, *gist*, aliases, extensions
- Give *gpg_keys* a list of key ids, or remove an empty *verified* entry

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): CLI, Docs, Install, Release

## [2.20.0] - 2026-12-23

Added:

- Release: *--prepare* writes the next version into your pull request
- Release: *--finish* tags and publishes it after the merge
- Docs: requirement 005 explains a release through a pull request

Changed:

- Release: a main that *.github/repository.yml* closes stops the one-step way
- Release: *--close* and *branch close* stop there too, before any change
- Release: lines that start with *#* stay in the text of the tag

Fixed:

- Cleanup: a worktree with a folder that git cannot open is kept
- Cleanup: a secret that the *worktree-fini* hook writes keeps the worktree
- Release: a refused text or version file leaves nothing half written
- CLI: a preview shows control characters as text
- Release: a refused push to main prints commands that lose no commit

Upgrade notes:

- A changelog needs a tag for its newest version before *--prepare* works

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): Release, Cleanup

## [2.19.0] - 2026-12-23

Added:

- Cleanup: *worktree-disposable* pins ignored paths that a cleanup may remove
- Verify: the public keys of the default repositories ship with pkgmgr
- Publish: *pkgmgr publish* repeats an upload that failed after a release
- Docs: requirement 002 lists what a cleanup keeps and why

Changed:

- Cleanup: a running stack, an ignored secret or a mount keeps its worktree
- Cleanup: volumes go only with a merged branch that alone can own them
- Cleanup: *archive/* and *--merged-into* branches are never removed
- Cleanup: *branch purge* names every commit and volume that would be lost
- Cleanup: *--apply* exits 1 when it could not read something
- Delete: a working copy with unsaved work, git notes included, is refused
- Deinstall: one question names every link and *make deinstall*
- Archive: works only in the current repository and through no link
- Push: tags stay local; only your own unpublished commits get signed
- Push: an unsigned commit of somebody else stops it, except with *--no-sign*
- Push: commits that exist only on the remote stop it
- Verify: only a good signature by a pinned key or its subkey counts
- Verify: *--silent* skips an unverified repository and asks nothing
- Mirror: *MIRRORS* adds or replaces an address only after your yes
- Mirror: *setup* removes a push address that no mirror declares
- Mirror: *check* and *provision* exit 1 when a mirror does not answer
- Mirror: new repositories are private unless *private: false* is set
- Release: *--close* merges the branch after publishing and asks once
- Tokens: a variable without a host counts for github.com and pypi.org only
- CLI: unknown or ambiguous repository names exit 2 before anything happens
- CLI: a no or a closed input at a question exits 1, also in *release*
- CLI: *pull*, *make* and *release* fail when a clone you named is missing
- CLI: *release* without a type and *publish* without a match exit 1
- CLI: *config delete* and *config ignore* without a name exit 2
- CLI: *list* without a name shows every repository, wherever you are
- CLI: text behind *-a* and *shell -c* reaches the program as typed
- Configure: *--check* exits 2 when a declared setting cannot be read

Fixed:

- Cleanup: *branch close* and *drop* lose no commit that only origin has
- Cleanup: the history of a removed submodule is kept and named
- Pull: exactly the checked commit is merged
- Tokens: a redirect to another server gets no token
- Rotation: a replaced start keeps its repositories and folders
- Rotation: a linked *.env* is checked and rewritten where it leads
- Install: a file name of a repository is never read as a command
- Install: an RPM build installs only the packages it wrote itself
- Release: a server that refuses the branch gets no version tag either
- Publish: a package of another PyPI project is not uploaded
- Config: saving keeps the order of the mirrors
- Config: *show* hides the password of an address
- CLI: *--list* and *--preview* change nothing and start nothing
- CLI: expected failures end with one message, no traceback
- Review: invisible characters, file modes and shallow history are marked

Upgrade notes:

- Gitea tokens: name the host, such as *PKGMGR_GITEA_TOKEN_GIT_EXAMPLE_ORG*
- There a dash is two underscores, a port follows after three
- An owner in the name of a variable counts for github.com only
- An https mirror with its own port asks once more for its token
- *PKGMGR_TOKEN* counts for github.com only, no longer for PyPI
- TestPyPI needs *PKGMGR_PYPI_TOKEN_TEST_PYPI_ORG*
- Import the public key of every pin of your own: *gpg --import KEY.asc*
- Pin a generated *.env* as *worktree-disposable*, or its worktree stays
- List data folders of other users in *.gitignore*; a cleanup misses them else
- Run *pkgmgr mirror merge file config NAME* once to answer for *MIRRORS*
- *pkgmgr make* takes names and options behind *install* or *deinstall*
- Configure: *automerge-ci* names no App; add your own under *apps*

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): CLI, Cleanup, Mirror, Release

## [2.18.0] - 2026-12-22

Added:

- Repository: *secret_sources* takes *owner/name* scopes pinned to a repo *id*

Fixed:

- Repository: an override with another source replaces the profile secret
- Repository: the archived-repository hold names the held secret
- Repository: the allow-list and secret writes share one *origin* read
- Repository: malformed allow-list keys and paths exit 2, no traceback
- Repository: the pinned *id* is checked in planning and before secret writes

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): Repository

## [2.17.0] - 2026-12-22

Added:

- CLI: *pkgmgr credentials rotate* walks a guided rotation per secret kind
- CLI: *pkgmgr credentials github-readonly* sets up a read-only agent token
- CLI: the agent gh wrapper refuses write commands and foreign owners
- CLI: *pkgmgr actions pending* lists workflow runs waiting for approval
- CLI: *pkgmgr actions approve* approves one *action_required* run
- CLI: *pkgmgr repo configure* prints guided steps for settings without API
- GC: *--risk* plans compose projects, git stores, nix generations and more
- GC: *--pick* removes single planned items; cleanup skills ship inside
- Tests: property tests and an atheris fuzz target for version parsing

Fixed:

- Repository: environments, labels and variables differing in case refused
- Repository: *pass* gets *GPG_TTY*, so pinentry can ask for the passphrase
- Repository: declared secret file paths must be absolute
- Repository: a date in the policy YAML no longer crashes a guided step
- Repository: an installation the token cannot list marks the app unverified

Upgrade notes:

- Declared relative secret file paths now fail; make them absolute

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): CLI, GC, Repository, Tests

## [2.16.0] - 2026-12-20

Added:

- CLI: *--apply* sends missing secrets to GitHub through stdin, never argv
- CLI: *--rotate NAME*, *ENV:NAME*, *:NAME* and *--rotate-all* re-send secrets
- CLI: secret sources *prompt*, *stdin*, *file* and *pass*; one stdin per run
- CLI: a *pass* secret sends its first line unless it sets *multiline: true*
- Config: *repo_configure.secret_sources* allow-lists pass prefixes and dirs
- CLI: *--apply* reads every secret before its first write

Fixed:

- Repository: secret names must be ASCII identifiers without *GITHUB_*
- Repository: names that differ only in case are refused per scope
- Repository: a repository that stays archived gets no secret writes
- Repository: a declared file is read only when the opened file is allowed

Upgrade notes:

- Declared *pass* entries and file paths need *repo_configure.secret_sources*

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): CLI, Repository

## [2.15.0] - 2026-12-20

Added:

- CLI: *pkgmgr repo configure DIR --apply* writes every drifted setting
- CLI: *--dry-run* lists the planned writes as YAML comments, writes nothing
- CLI: *--apply* lists unreadable parts, missing secrets and apps as skipped
- CLI: *--apply* archives last and unarchives first
- CLI: archiving waits while a managed part is unresolved

Fixed:

- Repository: label names match without case, as on GitHub
- Repository: *--apply* keeps branch protections the file does not declare
- Repository: *repository.archived* must be a bool; *protection* may be null
- Repository: empty lists in the declaration trigger no GitHub read

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): CLI, Repository

## [2.14.0] - 2026-12-18

Added:

- CLI: *pkgmgr repo configure DIR --check* compares the declaration with GitHub
- CLI: *--check* is read-only, exits 1 on drift and 2 on a non-GitHub origin
- CLI: *--check* lists settings this token cannot read as unverified
- CLI: *--check* compares secret and variable names only, never their values

Fixed:

- Repository: *actions.permissions* must be a mapping; else exit 2 with its path
- CI: GitHub Actions in Docker lint, Scorecard and CodeQL workflows updated

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): CLI, Repository

## [2.13.0] - 2026-12-18

Added:

- Repository: *.github/repository.yml* declares a repository's settings
- Repository: profiles *automerge-ci* and *scorecard*, merged via *extends*
- CLI: *pkgmgr repo configure DIR --dry-run* prints the merged declaration
- CLI: an invalid declaration exits 2 and names the key path, no values
- CLI: *--check* and *--apply* are reserved and exit 2 for now

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): CLI, Repository

## [2.12.5] - 2026-12-17

Fixed:

- Create: a rerun resumes an interrupted *create* instead of refusing it
- Create: the create counts as done only after a real commit and the push
- Create: outputs appear only once fully written; no truncated files remain
- Create: a resume keeps the outputs and the *MIRRORS* file a user edited

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): Create

## [2.12.4] - 2026-12-17

Fixed:

- Branch: sweeps read worktree status without running a filter driver
- GC: a filter driver configured after the safety check never runs

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): Branch, GC

## [2.12.3] - 2026-12-17

Fixed:

- Tests: push and publish tests ignore the host git config, such as tag signing

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): Tests

## [2.12.2] - 2026-12-17

Fixed:

- Docker: the image runs as the fixed numeric user 30000:30000
- Docker: an existing *nixbld* group or *nix* user moves to the fixed IDs
- Nix: host installs pick the *nixbld* and *nix* IDs themselves again

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): Docker, Nix

## [2.12.1] - 2026-12-17

Fixed:

- Git: carriage returns in git output stay; they no longer turn into newlines
- GC: *gc --report* checks file names with a carriage return by their own name

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): Git, GC

## [2.12.0] - 2026-12-17

Added:

- Config: *config add --no-command* declares a repository without a command

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): Config

## [2.11.4] - 2026-12-17

Fixed:

- Config: the user config is written atomically, so a crash keeps it whole
- Config: concurrent pkgmgr runs no longer drop each other's config entries
- Config: a dangling config dir link is refused, never created as a folder

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): Config

## [2.11.3] - 2026-12-17

Fixed:

- Workspace: *code* warns when a reused workspace file lacks the repository

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): Workspace

## [2.11.2] - 2026-12-17

Fixed:

- Branch cleanup: a failed fetch before the plan now skips every delete
- GC: *gc --risk low --apply* keeps a worktree when the fetch failed
- Branch purge: after a failed fetch it defers every delete and says so
- Docker: image builds no longer pull the Dockerfile frontend from Docker Hub

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): Branch, GC, Docker

## [2.11.1] - 2026-12-16

Fixed:

- Locks: a *.NAME.lock* sidecar is never locked or replaced as a file
- Branch tree: *--output* or *PKGMGR_TREE_FILE* on a sidecar exits 1

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): Locks, Branch tree

## [2.11.0] - 2026-12-16

Added:

- GC: *gc --risk* lists code graphs whose repository is gone as items
- GC: *gc --risk low --apply* deletes them after re-checking the root
- GC: *gc --report* shows the same items in a code graphs section
- Worktree: *worktree cleanup --apply* drops the removed checkout's graph

Fixed:

- Config: a config dir without search permission is an error, not empty
- Config: unrelated entries beside the config are no longer stat'ed

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): GC, Worktree, Config

## [2.10.4] - 2026-12-16

Fixed:

- Config: an unreadable or invalid user config is refused, never overwritten
- CLI: *config add*, *mirror merge*, *repository create* stop with an error

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): Config

## [2.10.3] - 2026-12-15

Fixed:

- Tests: e2e runs give pip 10 retries and a 60 s timeout against PyPI

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): Tests

## [2.10.2] - 2026-12-15

Fixed:

- Release: a concurrent fetch no longer breaks the sync before a release
- Release: a branch that tracks a remote other than origin syncs from it
- Release: a tag named like the branch no longer breaks the sync

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): Release

## [2.10.1] - 2026-12-15

Fixed:

- Branch GC: a branch whose merge check fails is kept and the scan goes on
- Branch GC: such a branch keeps its worktree facts in the output

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): Branch GC

## [2.10.0] - 2026-12-15

Added:

- Branch tree: *--json* lists every remote of a repository with its URL
- Branch tree: *--json* reports per branch whether upstream already merged it

Fixed:

- Branch tree: remote URLs no longer show embedded credentials
- Branch tree: a failing upstream or ancestry check no longer aborts it

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): Branch tree

## [2.9.3] - 2026-12-15

Fixed:

- Workspace: a create error other than an existing file now fails loudly
- Workspace: a failed write, flush or close removes the half-written file
- Workspace: an existing workspace file is never overwritten or removed
- Tests: the cli/tools, core/config and code scanning unit tests now run

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): Workspace, Tests

## [2.9.2] - 2026-12-14

Fixed:

- CI: a branch push no longer starts a full run beside its pull request run
- CI: a newer push to a pull request cancels the run it supersedes

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): CI

## [2.9.1] - 2026-12-14

Fixed:

- GC: merges count against the remote default, never a checked-out branch
- GC: a local branch shadowing the remote default stays protected
- GC: branches held by a worktree or in a refused repository are kept
- GC: every hold is checked before teardown and again after the fini hook
- GC: a swept branch is deleted only at the commit the plan saw
- GC: a failing preflight read or tree scan no longer stops the run
- GC: the host-wide docker prune is skipped when a repository was refused
- GC: an undecodable hold fails its own item, not the whole sweep
- Worktree: *worktree orphans* exits 2 when a repository is refused

Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): branch GC, worktree orphans

## [2.9.0] - 2026-12-13

Added:

- Workspace: *pkgmgr workspace open|add|check|locate* for VS Code workspaces
- Workspace: concurrent adds wait on a per-file lock; new files are exclusive

Fixed:

- Lock: a symlink, FIFO or other non-regular lock file is refused
- Lock: the lock file is never truncated or written

## [2.8.5] - 2026-12-13

Fixed:

- Create: an occupied target is refused; existing files are never replaced
- Create: every identifier is attempted; one refusal does not stop the rest
- Create: a port identifier without a config entry is refused before writing
- Create: a target removed during the check counts as absent
- Create: a template output that appears late refuses only that identifier

## [2.8.4] - 2026-12-13

Fixed:

- Config: *config add* takes *--provider*, *--account*, *--repository* flags
- Config: *config add* without a terminal and without flags exits 2
- Config: missing required flags exit 2 and name them; nothing is written
- Config: an existing entry for the same repository exits 1, untouched
- Config: flag values are trimmed like answers; explicit empty extras stay

## [2.8.3] - 2026-12-13

Fixed:

- Config: loading never creates *~/.config/pkgmgr*; read-only homes work
- Config: a dangling or non-directory config dir or ancestor is an error
- Config: access errors on the config dir surface instead of defaults
- Config: delete, ignore and init never save an empty config over yours
- Config: *config edit* opens a bare file name

## [2.8.2] - 2026-12-13

Fixed:

- Release: a selection matching no repository exits 1 and says so on stderr

## [2.8.1] - 2026-12-13

Fixed:

- CLI: code, explore, terminal and workspace use one checkout rule
- CLI: a repository's checkout is *directory*, else the generated path

Upgrade notes:

- *path*, *workspace* and *workspace_dir* keys no longer set a checkout
- A repository configured with only such a key needs *directory*

## [2.8.0] - 2026-12-13

Added:

- CLI: *pkgmgr --version* prints the running pkgmgr version, config-free
- CLI: *pkgmgr --version --json* adds the features callers can check

## [2.7.1] - 2026-12-12

Fixed:

- GC report: worktree changes are read without running a clone's filters
- GC report: a staged blob behind an assume-unchanged flag counts as work
- GC report: core.fileMode and core.symlinks are honoured like git does
- GC report: a path staged during the scan is never reported preserved
- GC report: names starting with a quote are hashed correctly
- Review: unstaged changes are diffed without gitattributes or filters
- Review: an unreadable or non-regular info/attributes skips Unstaged
- Review: unstaged files shown as binary by an attribute get the warning
- Review: the caller's git config overrides survive the attribute guard
- CI: Nix HTTP/2 is disabled to stop the Arch substitution hang

## [2.7.0] - 2026-12-10

Added:

- Version: *pkgmgr version --json* prints its own version and features

Changed:

- Image: the container runs as the non-root *nix* user, no longer as root
- Nix init: on Arch, the *nixbld* users of the nix package are reused

Fixed:

- Version: outside a repository it reports the running pkgmgr version
- Version: Nix versions match the exact package name, from store paths only
- Version: hyphenated and *0-unstable-DATE* Nix versions are kept whole
- Version: a package installed only as named outputs reports its version
- CLI: *did not match any repository* goes to stderr, keeping JSON clean
- Image: a platform publish re-pushes an image whose default user changed
- Image: a platform publish checks its own arch tag, not only the index
- Image: a failing Nix store ownership probe aborts the build
- Tests: the e2e run fails on a stale root image instead of passing

Upgrade notes:

- A container that must run as root needs *--user root*

## [2.6.2] - 2026-12-08

Fixed:

- Lint: pydocstyle uses the Google convention of the repository's docstrings

## [2.6.1] - 2026-12-07

Fixed:

- CI: the Quality gate and Python lint workflows run Quality v1.5.0

## [2.6.0] - 2026-12-02

Added:

- GC: *gc --risk low* plans and applies cleanups by risk level and owner
- Release: *--expect-tree* refuses a release whose HEAD tree changed
- Security: *.github/SECURITY.md* with private vulnerability reporting

Changed:

- Push: signs and pushes from a private bare repository, not the checkout
- Push: URL credentials are redacted in every error and preview line
- Release: untracked release inputs abort an *--expect-tree* release
- CI: GitHub actions pinned by SHA; workflow tokens default to read-only

Fixed:

- Release: a nested clone releases itself, never the main checkout
- Release: tracked changes are refused before any version bump
- Release: a setuptools dynamic attr version is bumped in its module
- Publish: builds with the pkgmgr interpreter in a private directory
- GC: owner status, mounts and docker state are rechecked before deletes
- GC: worktree holds win over a missing forge token
- Branch: held branches are read once per cleanup plan
- Security: the 32 open CodeQL alerts are closed

Upgrade notes:

- Push refuses an origin whose URL is a local path or plain http
- Push ignores http and credential settings in the repository git config

## [2.5.0] - 2026-11-13

Added:

- Branch: *cleanup --local* deletes merged branches only where git would
- Review: expand and collapse are icon buttons with labels

Fixed:

- GC: merged local-only branches are removed without a forge token

## [2.4.0] - 2026-11-07

Added:

- Worktree: *worktree up* and *down* give each branch its own slot
- Worktree: *worktree flow* keeps pull sources and push targets per worktree
- Worktree: *up --pull* and *--push* record the flow; default is the base
- Branch: *branch tree* writes a hardened meta-tree of all repositories
- Branch: the tree carries each worktree's merge flow
- GC: *gc --report* prints a read-only disk inventory
- Review: a branch review renders as a local HTML page
- Publish: releases rebuild nightly; stable follows the tested build

Changed:

- Push: signs only an unsigned HEAD instead of re-signing the whole range

Fixed:

- Push, release, gc: refuse a repository config that would run a program
- Git: hooks named in the config no longer run in hardened git calls
- Tests: the trusted PATH fixture comes from os.defpath, not the host

Upgrade notes:

- Push: move repo-local sshCommand, credential helpers, hooks to global config

## [2.3.0] - 2026-11-01

Added:

- Branch: *gc --merged-into REF* treats items merged into REF as merged
- Branch: *--merged-into* is repeatable, protects REF and works for *purge*
- Branch: *--sizes* adds each worktree's disk usage to the plan
- Branch: *--min-age HOURS* skips items with a commit or index that recent

## [2.2.0] - 2026-11-01

Added:

- Push: *--no-sign* pushes unsigned commits as they are; leases still apply
- Push: *--rewrite* replaces commits a remote already has (amend, squash)

Changed:

- Push: *pkgmgr push* signs every unpushed unsigned commit before pushing
- Push: each pushurl gets its own lease; mirrors no longer fail as stale
- Push: a commit that exists only on a mirror stops the push, nothing lost
- Push: without a selection it pushes the current checkout or worktree
- Release: signs before tagging and pushes branch and tag like *pkgmgr push*

Fixed:

- Container: images build on native amd64 and arm64 runners, not QEMU

Upgrade notes:

- Push: needs a working signing key; pass *--no-sign* to push unsigned
- Container: no 2.1.0 or 2.1.1 image reached GHCR; notes below carry over
- Release: a version file ahead of the newest tag now raises the next version
- Branch: *gc --apply* and *purge* refuse to run inside a PID sandbox

## [2.1.1] - 2026-10-31

Fixed:

- Release: tool-only or dynamic-version pyproject.toml is skipped, no crash

Upgrade notes:

- Container: no 2.1.0 image reached GHCR; the two notes below carry over
- Release: a version file ahead of the newest tag now raises the next version
- Branch: *gc --apply* and *purge* refuse to run inside a PID sandbox

## [2.1.0] - 2026-10-31

Added:

- Branch: *pkgmgr branch gc* removes merged clean branches, worktrees, stacks
- Branch: *gc* only prints its plan; *--apply* acts, *--json* for scripts
- Branch: *pkgmgr branch purge* deletes unmerged or dirty items after y/N
- Release: Cargo.toml version and its Cargo.lock entry follow the release

Changed:

- Release: starts from the highest version in the tag and all version files

Upgrade notes:

- Release: a version file ahead of the newest tag now raises the next version
- Branch: *gc --apply* and *purge* refuse to run inside a PID sandbox

## [2.0.5] - 2026-10-29

Fixed:

- Config: *pkgmgr config edit* opens nano instead of aborting without a TTY
- Config: *pkgmgr config edit* exits with the editor's code when it fails

## [2.0.4] - 2026-10-19

Fixed:

- CI: Python lint passes again on ruff 0.17 and still on 0.16
- CI: actions bumped: *actions/checkout* v7, *hadolint-action* 3.5.0

Upgrade notes:

- 2.0.3 was never marked *stable* nor published to GHCR: its CI failed
- Release: write list items with dash bullets when markdownlint-cli2 is absent

## [2.0.3] - 2026-10-18

Fixed:

- Release: the entry is linted inside the CHANGELOG.md it lands in
- Release: a list marker that breaks the file's consistency is caught (MD004)
- Release: findings the file already has are not blamed on the entry
- Release: *--no-globs* keeps the target repo's other files out of the lint
- Release: without markdownlint-cli2, list items must use dash bullets

Upgrade notes:

- Release: write list items with dash bullets when markdownlint-cli2 is absent

## [2.0.2] - 2026-10-01

Fixes a release flow that could reject every entry written for it.

### Fixed

- A heading in a changelog message became bold, which markdown-lint reads
  back as a heading and refuses with MD036
- Since the editor reopens on failure, no structured entry could ever pass
- Headings now move below the release heading they are filed under
- The lint findings reached nobody: the editor took over the terminal in the
  same breath they were printed
- They are held until Enter and repeated inside the editor, above the text
- The Makefile installer accepted install-* as proof of an install target but
  always ran plain make install
- A repository with install-python and no install died on "No rule to make
  target" instead of being skipped

### Tests

- transform and lint were covered separately, so a transform producing lint
  errors went unseen; one test now runs the first through the second
- Three tests were checking behaviour the code had already left behind

### Dependencies

- docker/login-action 3.7.0 to 4.6.0, setup-buildx-action 3.12.0 to 4.4.0
- actions/setup-python 5 to 7
- DeterminateSystems nix-installer-action 16 to 23, update-flake-lock 24 to 29

### Upgrading

- Nothing to do; a changelog entry written with headings now keeps them

## [2.0.1] - 2026-09-18

* A release no longer ends *CHANGELOG.md* on a blank line, which is MD012.
* The entry's separator only belongs there when another entry follows it.
* Affects the first entry a file receives, so it shows on an opening release.
* Four tests cover the placements in *_insert_after_h1*, one per branch.

## [2.0.0] - 2026-09-18

Breaking

* The *virgin* and *slim* image variants are gone; both tag suffixes with them.
* Building an image now requires the base images to exist in the registry.
* *make build-missing-virgin* is removed; *build* targets build the one image.
* The five *BASE_IMAGE_** overrides are gone; *BASE_IMAGES_TAG* replaces them.
* *scripts/build/image.sh* loses its *--target* axis.
* A repository is installed by one hook, no longer by pip and *make* both.

Changed

* *INSTALLERS* is a preference order led by *make install*, first success wins.
* A failed hook falls back to the next; all failing exits with what was tried.
* The *Dockerfile* builds *FROM ${BASE_IMAGE}*, resolved by *base.sh*.
* Publishing pushes *--platform* manifest lists for amd64 and arm64.
* *manjaro* can be built; *os_resolver.sh* already maps it onto arch.
* The virgin workflows pull the base image instead of building it.
* The Nix dev shell moves to Python 3.12 for *portfolio*'s *>=3.12* floor.
* It gains *pkg-config*, *openldap* and *cyrus_sasl* for *python-ldap*.
* *requires-python* for pkgmgr itself is unchanged at *>=3.9*.
* The e2e sweep drops *--silent*, which hid the non-zero exit, not the output.
* The README drops the *Virgin* type and the Nix claim the image never met.
* It now lists the tags *compute_publish_tags()* pushes, alias included.
* Dependabot covers pip and github-actions weekly on Monday.
* A new *update-flake-lock* workflow opens a PR for *flake.lock* the same day.
* *test_distro_dependency_scripts_install_gpg_tools* moves to base-images.
* *scripts/docker/slim.sh* is deleted with the stage that ran it.

## [1.16.1] - 2026-07-29

* *pkgmgr repos create* now creates *main*-based repositories: *git init* is run with an explicit *-b main* instead of inheriting the host's *init.defaultBranch*, and a failed initial push no longer renames the branch back to *master*. *resolve_base_branch()* keeps its main → master fallback for existing repositories.
* Failures are no longer swallowed: 46 blind *except Exception* handlers were narrowed to the exception types the guarded code can actually raise (*OSError*, *UnicodeDecodeError*, TOML/YAML decode errors, *ValueError*, *ImportError*, *subprocess.SubprocessError*, *GitRunError*, *PackageNotFoundError*). Three handlers stay open by design — the per-repository loops in *install* and *update* are batch boundaries where one failing repository must not abort the run.
* Keyring backend errors now surface as the concrete *KeyringOperationError*, raised at the boundary in *KeyringTokenProvider.get/set* with the original exception preserved as *__cause__*, and kept distinct from *KeyringUnavailableError* ("no usable backend" vs. "backend present, call failed"). Both degradation paths are unchanged.
* The *code-scanning* report stamps *generated_at* and its fallback output directory in UTC instead of a naive local timestamp.
* New *make lint* target runs *ruff* on *src* and *tests* with the same invocation as the *lint-python* workflow, and *make test* now depends on it. Repository-wide formatting and typing modernisation (PEP 604 unions with *from __future__ import annotations*, builtin generics, shebangs stripped from 72 importable modules) — *ruff check src tests* passes.
* New *tests/integration/test_error_path_degradation.py* drives 44 of the narrowed handlers into their except branch with real injected faults and asserts the documented degradation.

## [1.16.0] - 2026-06-28

* New *code-scanning* command: *pkgmgr code-scanning* downloads a repository's GitHub code scanning alerts and analysis metadata via the *gh* CLI into a timestamped directory (default */tmp/<repo>/code-scanner/<timestamp>*), together with a readable summary, for offline analysis.
* The release flow now lints and normalises the changelog message before writing it: a leading heading becomes bold, inline code becomes italic, and the entry is validated against the repository's markdown rules, re-prompting interactively until it is clean.
* The Debian changelog and the RPM *%changelog* now mirror the full multi-line message correctly — every change line is indented or dash-prefixed — fixing a package build failure where un-indented bodies broke *dpkg-buildpackage* and *rpmspec*; the changelog entry no longer gains an auto-inserted leading bullet.

## [1.15.2] - 2026-05-28

* Restore `infinito` as an alias for the infinito-nexus/core repository so `pkgmgr install infinito` (and friends) resolves again.

## [1.15.1] - 2026-05-28

* Insert pkgmgr release changelog entry under the H1 instead of above it. Fixes the markdownlint MD041 (first-line-h1) and MD012 (no-multiple-blanks) regressions that previously trashed every CHANGELOG.md after a release.

## [1.15.0] - 2026-05-28

* Add pkgmgr archive subcommand: promote fully-checked NNN-topic.md spec files into the directorys README Archive section and delete the source files. Lookup pattern, README path, and template handling are configurable. Extracted from infinito-nexus-core so every kpmx-managed repo gets the same archival flow.


## [1.14.0] - 2026-05-27

* Added

* New release --retry mode re-deploys the HEAD release without
  re-tagging or modifying any files. It re-pushes the existing version
  tag, re-aligns the floating latest tag, and (unless --no-publish)
  re-runs publish. Use this to recover from a release whose post-tag
  push or PyPI upload failed mid-flight. The release_type argument
  becomes optional under --retry.
* New module pkgmgr.actions.release.retry hosts the retry_release
  helper so the workflow orchestrator stays focused on the forward
  path.
* RepoPaths now exposes a debian_control slot, discovered alongside
  debian_changelog under both packaging/debian and the legacy debian
  layout.
* pkgmgr.actions.release.package_name.resolve_package_name centralises
  the distro-name lookup chain and is unit-tested under
  tests/unit/pkgmgr/actions/release/test_package_name.py.
* tests/unit/pkgmgr/actions/release/test_retry.py covers routing,
  idempotent push, latest-tag re-alignment, missing-tag error path,
  and branch-detection fallback.

Changed

* pkgmgr release now derives the distro-package name from existing
  packaging metadata instead of the repository folder name. The lookup
  order is packaging/debian/control Package field, then
  packaging/arch/PKGBUILD pkgname value, then RPM spec Name field,
  then folder basename as legacy fallback. Renaming a repository
  folder no longer silently flips the debian/changelog top entry and
  the RPM changelog stanza to a new identifier. Those keep matching
  the authoritative value in the packaging files, which is what apt,
  pacman, and dnf index against.

Fixed

* dpkg-source --before-build no longer fails with the message about
  source package having two conflicting values after a repo-folder
  rename, because the changelog and control file stay in agreement
  on the next release.


## [1.13.4] - 2026-05-27

* Changed

* pkgmgr release now derives the distro-package name from existing
  packaging metadata instead of the repository folder name. The lookup
  order is packaging/debian/control Package field, then
  packaging/arch/PKGBUILD pkgname value, then RPM spec Name field, then
  folder basename as legacy fallback. Renaming a repository folder (for
  example infinito-nexus to infinito-nexus-core) no longer silently
  flips the debian/changelog top entry and the RPM changelog stanza to
  a new identifier. Those keep matching the authoritative Package,
  pkgname, or Name value in the packaging files, which is what apt,
  pacman, and dnf index against.

Added

* RepoPaths gains a debian_control slot that is discovered alongside
  debian_changelog under both packaging/debian (new layout) and debian
  (legacy layout).
* pkgmgr.actions.release.package_name.resolve_package_name centralises
  the priority chain and is unit-tested under
  tests/unit/pkgmgr/actions/release/test_package_name.py.

Fixed

* dpkg-source --before-build no longer fails with the message about
  source package having two conflicting values after a repo-folder
  rename, because the changelog and control file stay in agreement.


## [1.13.3] - 2026-03-26

* CI pipelines now include automated security scanning (CodeQL, Docker lint), increasing detection of vulnerabilities and misconfigurations
* Workflow permissions were tightened and fixed, ensuring secure and reliable execution of reusable workflows
* Publishing and “stable” tagging are now restricted to the `main` branch, preventing accidental releases from other branches
* Stale CI runs are automatically cancelled, reducing wasted resources and speeding up feedback cycles
* Overall CI reliability and security posture improved, with fewer false positives and more consistent pipeline results


## [1.13.2] - 2026-03-26

* Fail fast with a clear error when the Nix bootstrap or nix binary is unavailable instead of continuing with a broken startup path.


## [1.13.1] - 2026-03-20

* Fixed misleading GPG verification failures by adding explicit git and gnupg runtime dependencies and surfacing signing-key lookup errors accurately.


## [1.13.0] - 2026-03-20

* Set CentOS docker image to latest


## [1.12.5] - 2026-02-24

* The stable-tag workflow now waits up to two hours for a successful main-branch CI run on the same commit before updating stable.


## [1.12.4] - 2026-02-24

* The release pipeline now updates the stable tag only for v* tags after a successful CI run on main for the same commit, while avoiding duplicate test executions.


## [1.12.3] - 2026-02-24

* Stabilized Nix-based builds by switching to nixos-25.11 and committing flake.lock, ensuring reproducible pkgmgr test/runtime environments (with pip) and avoiding transient sphinx/Python 3.11 breakage.


## [1.12.2] - 2026-02-24

* Removed infinito-sphinx package


## [1.12.1] - 2026-02-14

* pkgmgr now prefers distro-managed nix binaries on Arch before profile/PATH resolution, preventing libllhttp mismatch failures after pacman system upgrades.


## [1.12.0] - 2026-02-08

* Adds explicit concurrency groups to the CI and mark-stable workflows to prevent overlapping runs on the same branch and make pipeline execution more predictable.


## [1.11.2] - 2026-02-08

* Removes the v* tag trigger from the mark-stable workflow so it runs only on branch pushes and avoids duplicate executions during releases.


## [1.11.1] - 2026-02-08

* Implements pushing the branch and the version tag together in a single command so the CI release workflow can reliably detect the version tag on HEAD.


## [1.11.0] - 2026-01-21

* Adds a dedicated slim Docker image for pkgmgr and publishes slim variants for all supported distros.


## [1.10.0] - 2026-01-20

* Introduce safe verbose image cleanup to reduce Docker image size and build artifacts

## [1.9.5] - 2026-01-16

* Release patch: improve git pull error diagnostics


## [1.9.4] - 2026-01-13

* fix(ci): replace sudo with su for user switching to avoid PAM failures in minimal container images


## [1.9.3] - 2026-01-07

* Made the Nix dependency optional on non-x86_64 architectures to avoid broken Arch Linux ARM repository packages.


## [1.9.2] - 2025-12-21

* Default configuration files are now packaged and loaded correctly when no user config exists, while fully preserving custom user configurations.


## [1.9.1] - 2025-12-21

* Fixed installation issues and improved loading of default configuration files.


## [1.9.0] - 2025-12-20

* * New ***mirror visibility*** command to set remote Git repositories to ***public*** or ***private***.
* New ***--public*** flag for ***mirror provision*** to create repositories and immediately make them public.
* All configured git mirrors are now provisioned.


## [1.8.7] - 2025-12-19

* * **Release version updates now correctly modify ***pyproject.toml*** files that follow PEP 621**, ensuring the ***[project].version*** field is updated as expected.
* **Invalid or incomplete ***pyproject.toml*** files are now handled gracefully** with clear error messages instead of abrupt process termination.
* **RPM spec files remain compatible during releases**: existing macros such as ***%{?dist}*** are preserved and no longer accidentally modified.


## [1.8.6] - 2025-12-17

* Prevent Rate Limits during GitHub Nix Setups


## [1.8.5] - 2025-12-17

* * Clearer Git error handling, especially when a directory is not a Git repository.
* More reliable repository verification with improved commit and GPG signature checks.
* Better error messages and overall robustness when working with Git-based workflows.


## [1.9.0] - 2025-12-17

* Automated release.


## [1.8.4] - 2025-12-17

* * Made pkgmgr’s base-layer role explicit by standardizing the Docker/CI mount path to *`/opt/src/pkgmgr`*.


## [1.8.3] - 2025-12-16

* MIRRORS now supports plain URL entries, ensuring metadata-only sources like PyPI are recorded without ever being added to the Git configuration.


## [1.8.2] - 2025-12-16

* * ***pkgmgr tools code*** is more robust and predictable: it now fails early with clear errors if VS Code is not installed or a repository is not yet identified.


## [1.8.1] - 2025-12-16

* * Improved stability and consistency of all Git operations (clone, pull, push, release, branch handling) with clearer error messages and predictable preview behavior.
* Mirrors are now handled cleanly: only valid Git remotes are used for Git operations, while non-Git URLs (e.g. PyPI) are excluded, preventing broken or confusing repository configs.
* GitHub authentication is more robust: tokens are automatically resolved via the GitHub CLI (`gh`), invalid stored tokens are replaced, and interactive prompts occur only when necessary.
* Repository creation and release workflows are more reliable, producing cleaner Git configurations and more predictable version handling.


## [1.8.0] - 2025-12-15

* *** New Features: ***
- **Silent Updates**: You can now use the `--silent` flag during installs and updates to suppress error messages for individual repositories and get a single summary at the end. This ensures the process continues even if some repositories fail, while still preserving interactive checks when not in silent mode.
- **Repository Scaffolding**: The process for creating new repositories has been improved. You can now use templates to scaffold repositories with a preview and automatic mirror setup.

*** Bug Fixes: ***
- **Pip Installation**: Pip is now installed automatically on all supported systems. This includes `python-pip` for Arch and `python3-pip` for CentOS, Debian, Fedora, and Ubuntu, ensuring that pip is available for Python package installations.
- **Pacman Keyring**: Fixed an issue on Arch Linux where package installation would fail due to missing keys. The pacman keyring is now properly initialized before installing packages.


## [1.7.2] - 2025-12-15

* * Git mirrors are now resolved consistently (origin → MIRRORS file → config → default).
* The `origin` remote is always enforced to use the primary URL for both fetch and push.
* Additional mirrors are added as extra push targets without duplication.
* Local and remote mirror setup behaves more predictably and consistently.
* Improved test coverage ensures stable origin and push URL handling.


## [1.7.1] - 2025-12-14

* Patched package-manager to kpmx to publish on pypi


## [1.7.0] - 2025-12-14

* * New *pkgmgr publish* command to publish repository artifacts to PyPI based on the *MIRRORS* file.
* Automatically selects the current repository when no explicit selection is given.
* Publishes only when a semantic version tag is present on *HEAD*; otherwise skips with a clear info message.
* Supports non-interactive mode for CI environments via *--non-interactive*.


## [1.6.4] - 2025-12-14

* * Improved reliability of Nix installs and updates, including automatic resolution of profile conflicts and better handling of GitHub 403 rate limits.
* More stable launcher behavior in packaged and virtual-env setups.
* Enhanced mirror and remote handling: repository owner/name are derived from URLs, with smoother provisioning and clearer credential handling.
* More reliable releases and artifacts due to safer CI behavior when no version tag is present.


## [1.6.3] - 2025-12-14

* ***Fixed:*** Corrected repository path resolution so release and version logic consistently use the canonical packaging/* layout, preventing changelog and packaging files from being read or updated from incorrect locations.


## [1.6.2] - 2025-12-14

* **pkgmgr version** now also shows the installed pkgmgr version when run outside a repository.


## [1.6.1] - 2025-12-14

* * Added automatic retry handling for GitHub 403 / rate-limit errors during Nix flake installs (Fibonacci backoff with jitter).


## [1.6.0] - 2025-12-14

* *** Changed ***
- Unified update handling via a single top-level `pkgmgr update` command, removing ambiguous update paths.
- Improved update reliability by routing all update logic through a central UpdateManager.
- Renamed system update flag from `--system-update` to `--system` for clarity and consistency.
- Made mirror handling explicit and safer by separating setup, check, and provision responsibilities.
- Improved credential resolution for remote providers (environment → keyring → interactive).

*** Added ***
- Optional system updates via `pkgmgr update --system` (Arch, Debian/Ubuntu, Fedora/RHEL).
- `pkgmgr install --update` to force re-running installers and refresh existing installations.
- Remote repository provisioning for mirrors on supported providers.
- Extended end-to-end test coverage for update and mirror workflows.

*** Fixed ***
- Resolved “Unknown repos command: update” errors after CLI refactoring.
- Improved Nix update stability and reduced CI failures caused by transient rate limits.


## [1.5.0] - 2025-12-13

* - Commands now show live output while running, making long operations easier to follow
- Error messages include full command output, making failures easier to understand and debug
- Deinstallation is more complete and predictable, removing CLI links and properly cleaning up repositories
- Preview mode is more trustworthy, clearly showing what would happen without making changes
- Repository configuration problems are detected earlier with clear, user-friendly explanations
- More consistent behavior across different Linux distributions
- More reliable execution in Docker containers and CI environments
- Nix-based execution works more smoothly, especially when running as root or inside containers
- Existing commands, scripts, and workflows continue to work without any breaking changes


## [1.4.1] - 2025-12-12

* Fixed stable release container publishing


## [1.4.0] - 2025-12-12

**Docker Container Building**

* New official container images are automatically published on each release.
* Images are available per distribution and as a default Arch-based image.
* Stable releases now provide an additional `stable` container tag.


## [1.3.1] - 2025-12-12

* Updated documentation with better run and installation instructions


## [1.3.0] - 2025-12-12

**Stability & CI hardening**

* Stabilized Nix resolution and global symlink handling across Arch, CentOS, Debian, and Ubuntu
* Ensured Nix works reliably in CI, sudo, login, and non-login shells without overriding distro-managed paths
* Improved error handling and deterministic behavior for non-root environments
* Refactored Docker and CI workflows for reproducible multi-distro virgin tests
* Made E2E tests more realistic by executing real CLI commands
* Fixed Python compatibility and missing dependencies on affected distros


## [1.2.1] - 2025-12-12

**Changed**

* Split container tests into *virtualenv* and *Nix flake* environments to clearly separate Python and Nix responsibilities.

**Fixed**

* Fixed Nix installer permission issues when running under a different user in containers.
* Improved reliability of post-install Nix initialization across all distro packages.

**CI**

* Replaced generic container tests with explicit environment checks.
* Validate Nix availability via *nix flake* tests instead of Docker build-time side effects.


## [1.2.0] - 2025-12-12

**Release workflow overhaul**

* Introduced a fully structured release workflow with clear phases and safeguards
* Added preview-first releases with explicit confirmation before execution
* Automatic handling of *latest* tag when a release is the newest version
* Optional branch closing after successful releases with interactive confirmation
* Improved safety by syncing with remote before any changes
* Clear separation of concerns (workflow, git handling, prompts, versioning)


## [1.1.0] - 2025-12-12

* Added *branch drop* for destructive branch deletion and introduced *--force/-f* flags for branch close and branch drop to skip confirmation prompts.


## [1.0.0] - 2025-12-11

**Official Stable Release 🎉**

*First stable release of PKGMGR, the multi-distro development and package workflow manager.*

---

**Key Features**

**Core Functionality**

* Manage many repositories with one CLI: `clone`, `update`, `install`, `list`, `path`, `config`
* Proxy wrappers for Git, Docker/Compose and Make
* Multi-repo execution with safe *preview mode*
* Mirror management: `mirror list/diff/merge/setup`

**Releases & Versioning**

* Automated SemVer bumps, tagging and changelog generation
* Supports PKGBUILD, Debian, RPM, pyproject.toml, flake.nix

**Developer Tools**

* Open repositories in VS Code, file manager or terminal
* Unified workflows across all major Linux distros

**Nix Integration**

* Cross-distro reproducible builds via Nix flakes
* CI-tested across all supported environments

---

**Summary**
PKGMGR 1.0.0 unifies repository management, build tooling, release automation and reproducible multi-distro workflows into one cohesive CLI tool.

*This is the first official stable release.*


## [0.10.2] - 2025-12-11

* * Stable tag now updates only when a new highest version is released.
* Debian package now includes sudo to ensure privilege escalation works reliably.
* Nix setup is significantly more resilient with retries, correct permissions, and better environment handling.
* AUR builder setup uses retries so yay installs succeed even under network instability.
* Nix flake installation now fails only on mandatory parts; optional outputs no longer block installation.


## [0.10.1] - 2025-12-11

* Fixed Debian\Ubuntu to pass container e2e tests


## [0.10.0] - 2025-12-11

**Mirror System**

* Added SSH mirror support including multi-push and remote probing
* Introduced mirror management commands and refactored the CLI parser into modules

**CI/CD**

* Migrated to reusable workflows with improved debugging instrumentation
* Made stable-tag automation reliable for workflow_run events and permissions
* Ensured deterministic test results by rebuilding all test containers with no-cache

**E2E and Container Tests**

* Fixed Git safe.directory handling across all containers
* Restored Dockerfile ENTRYPOINT to resolve Nix TLS issues
* Fixed missing volume errors and hardened the E2E runner
* Added full Nix flake E2E test matrix across all distro containers
* Disabled Nix sandboxing for cross-distro builds where required

**Nix and Python Environment**

* Unified Nix Python environment and introduced lazy CLI imports
* Ensured PyYAML availability and improved Python 3.13 compatibility
* Refactored flake.nix to remove side effects and rely on generic python3

**Packaging**

* Removed Debian’s hard dependency on Nix
* Restructured packaging layout and refined build paths
* Excluded assets from Arch PKGBUILD rsync
* Cleaned up obsolete ignore files

**Repository Layout**

* Restructured repository to align local, Nix-based, and distro-based build workflows
* Added Arch support and refined build/purge scripts


## [0.9.1] - 2025-12-10

* Refactored installer: new `venv-create.sh`, cleaner root/user setup flow, updated README with architecture map.
* Split virgin tests into root/user workflows; stabilized Nix installer across distros; improved test scripts with dynamic distro selection and isolated Nix stores.
* Fixed repository directory resolution; improved `pkgmgr path` and `pkgmgr shell`; added full unit/E2E coverage.
* Removed deprecated files and updated `.gitignore`.


## [0.9.0] - 2025-12-10

* Introduce a virgin Arch-based Nix flake E2E workflow that validates pkgmgr’s full flake installation path using shared caches for faster and reproducible CI runs.


## [0.8.0] - 2025-12-10

* **v0.7.15 — Installer & Command Resolution Improvements**

* Introduced a unified **layer-based installer pipeline** with clear precedence (OS-packages, Nix, Python, Makefile).
* Reworked installer structure and improved Python/Nix/Makefile installers, including isolated Python venvs and refined flake-output handling.
* Fully rewrote **command resolution** with stronger typing, safer fallbacks, and explicit support for `command: null` to mark library-only repositories.
* Added extensive **unit and integration tests** for installer capability ordering, command resolution, and Nix/Python installer behavior.
* Expanded documentation with capability hierarchy diagrams and scenario matrices.
* Removed deprecated repository entries and obsolete configuration files.


## [0.7.14] - 2025-12-10

* Fixed the clone-all integration test so that `SystemExit(0)` from the proxy is treated as a successful command instead of a failure.


## [0.7.13] - 2025-12-10

### Fix tools path resolution and add tests

- Fixed a crash in `pkgmgr code` caused by missing `directory` metadata by introducing `_resolve_repository_path()` with proper fallbacks to `repositories_base_dir` / `repositories_dir`.
- Updated `explore`, `terminal` and `code` tool commands to use the new resolver.
- Improved VS Code workspace generation and path handling.
- Added unit & E2E tests for tool commands.


## [0.7.12] - 2025-12-09

* Fixed self refering alias during setup


## [0.7.11] - 2025-12-09

* test: fix installer unit tests for OS packages and Nix dev shell


## [0.7.10] - 2025-12-09

* Fixed test_install_pkgmgr_shallow.py


## [0.7.9] - 2025-12-09

* 'main' and 'master' are now both accepted as branches for branch close merge


## [0.7.8] - 2025-12-09

* Missing pyproject.toml doesn't lead to an error during release


## [0.7.7] - 2025-12-09

* Added TEST_PATTERN parameter to execute dedicated tests


## [0.7.6] - 2025-12-09

* Fixed pull --preview bug in e2e test


## [0.7.5] - 2025-12-09

* Fixed wrong directory permissions for nix


## [0.7.4] - 2025-12-09

* Fixed missing build in test workflow -> Tests pass now


## [0.7.3] - 2025-12-09

* Fixed bug: Ignored packages are now ignored


## [0.7.2] - 2025-12-09

* Implemented Changelog Support for Fedora and Debian


## [0.7.1] - 2025-12-09

* Fix floating 'latest' tag logic
* dereference annotated target (vX.Y.Z^{})
* add tag message to avoid Git errors
* ensure best-effort update without blocking releases

## [0.7.0] - 2025-12-09

* Add Git helpers for branch sync and floating 'latest' tag in the release workflow
* ensure main/master are updated from origin before tagging

## [0.6.0] - 2025-12-09

* Consistent view of the supported distributions and their base container images. 

## [0.5.1] - 2025-12-09

* Refine pkgmgr release CLI close wiring and integration tests for --close flag


## [0.5.0] - 2025-12-09

* Add pkgmgr branch close subcommand, extend CLI parser wiring

## [0.4.3] - 2025-12-09

* Implement current-directory repository selection for release and proxy commands, unify selection semantics across CLI layers, extend release workflow with --close, integrate branch closing logic, fix wiring for get_repo_identifier/get_repo_dir, update packaging files (PKGBUILD, spec, flake.nix, pyproject)

## [0.4.2] - 2025-12-09

* Wire pkgmgr release CLI to new helpe


## [0.4.1] - 2025-12-08

* Add branch close subcommand and integrate release close/editor flow

## [0.4.0] - 2025-12-08

* Add branch closing helper and --close flag to release command

## [0.3.0] - 2025-12-08

* Massive refactor and feature expansion:
- Complete rewrite of config loading system (layered defaults + user config)
- New selection engine (--string, --category, --tag)
- Overhauled list output (colored statuses, alias highlight)
- New config update logic + default YAML sync
- Improved proxy command handling
- Full CLI routing refactor

## [0.2.0] - 2025-12-08

* Add preview-first release workflow and extended packaging support

## [0.1.0] - 2025-12-08

* Updated to correct version


## [0.1.0] - 2025-12-08

* Implement unified release helper with preview mode, multi-packaging version bumps