# Package Manager 🤖📦

![PKGMGR Banner](assets/banner.jpg)

[![GitHub Sponsors](https://img.shields.io/badge/Sponsor-GitHub%20Sponsors-blue?logo=github)](https://github.com/sponsors/kevinveenbirkenbach)
[![Patreon](https://img.shields.io/badge/Support-Patreon-orange?logo=patreon)](https://www.patreon.com/c/kevinveenbirkenbach)
[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20me%20a%20Coffee-Funding-yellow?logo=buymeacoffee)](https://buymeacoffee.com/kevinveenbirkenbach)
[![PayPal](https://img.shields.io/badge/Donate-PayPal-blue?logo=paypal)](https://s.veen.world/paypaldonate)
[![GitHub license](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![GitHub repo size](https://img.shields.io/github/repo-size/kevinveenbirkenbach/package-manager)](https://github.com/kevinveenbirkenbach/package-manager)
[![Mark stable commit](https://github.com/kevinveenbirkenbach/package-manager/actions/workflows/mark-stable.yml/badge.svg)](https://github.com/kevinveenbirkenbach/package-manager/actions/workflows/mark-stable.yml)

[**Kevin's Package Manager (PKGMGR)**](https://s.veen.world/pkgmgr) is a *multi-distro* package manager and workflow orchestrator.
It helps you **develop, package, release and manage projects across multiple Linux-based
operating systems** (Arch, Debian, Ubuntu, Fedora, CentOS, …).

PKGMGR is implemented in **Python** and uses **Nix (flakes)** as a foundation for
distribution-independent builds and tooling. On top of that it provides a rich
CLI that proxies common developer tools (Git, Docker, Make, …) and glues them
together into repeatable development workflows.

---

## Why PKGMGR? 🧠

Traditional distro package managers like `apt`, `pacman` or `dnf` focus on a
single operating system. PKGMGR instead focuses on **your repositories and
development lifecycle**. It provides one configuration for all repositories,
one unified CLI to interact with them, and a Nix-based foundation that keeps
tooling reproducible across distributions.

Native package managers are still used where they make sense. PKGMGR coordinates
the surrounding development, build and release workflows in a consistent way.

In addition, PKGMGR provides Docker images that can serve as a **reproducible
system baseline**. These images bundle the complete PKGMGR toolchain and are
designed to be reused as a stable execution environment across machines,
pipelines and teams. This approach is specifically used within
[**Infinito.Nexus**](https://s.infinito.nexus/code) to make complex systems
distribution-independent while remaining fully reproducible.

---

## Features 🚀

PKGMGR enables multi-distro development and packaging by managing multiple
repositories from a single configuration file. It drives complete release
pipelines across Linux distributions using Nix flakes, Python build metadata,
native OS packages such as Arch, Debian and RPM formats, and additional ecosystem
integrations like Ansible.

All functionality is exposed through a unified `pkgmgr` command-line interface
that works identically on every supported distribution. It combines repository
management, Git operations, Docker and Compose orchestration, as well as
versioning, release and changelog workflows. Many commands support a preview
mode, allowing you to inspect the underlying actions before they are executed.

---

### Full development workflows

PKGMGR is not just a helper around Git commands. Combined with its release and
versioning features it can drive **end-to-end workflows**:

1. Clone and mirror repositories.
2. Run tests and builds through `make` or Nix.
3. Bump versions, update changelogs and tags.
4. Build distro-specific packages.
5. Keep all mirrors and working copies in sync.

---

### Worktrees and garbage collection

| Command | Does |
| --- | --- |
| `pkgmgr worktree up <branch> [--base REF] [--path DIR] [--pull REF ...] [--push BRANCH ...]` | Checks the branch out under `<directories.worktrees>/<host>/<owner>/<repo>/<branch>` or at `--path`, assigns a free slot, records the merge flow and runs the pinned `worktree-init` hook |
| `pkgmgr worktree flow [PATH] [--json]` | Shows the merge flow of the worktree at `PATH` (default: `.`) |
| `pkgmgr worktree flow set [PATH] (--pull REF ... \| --no-pull) (--push BRANCH ... \| --no-push) [--json]` | Replaces both lists of the merge flow |
| `pkgmgr worktree flow clear [PATH] [--json]` | Removes the merge flow |
| `pkgmgr worktree cleanup [--apply]` | Removes clean worktrees whose commits are merged or pushed: pinned `worktree-fini` hook, stopped compose stack, checkout; the branch stays; see [what a cleanup keeps](#what-a-cleanup-keeps) |
| `pkgmgr branch cleanup [--apply]` | Removes merged branches that no worktree holds, locally and on the remotes; a branch below `archive/` or named with `--merged-into` stays |
| `pkgmgr branch purge [--branch NAME]...` | Deletes unmerged or dirty branches with their worktrees, after a question per item that names what is lost |
| `pkgmgr branch cleanup --local [--apply] [--json] [--merged-into REF]...` | Deletes only local branches whose tip is an ancestor of the remote-tracking default or of a `--merged-into` REF, each with `git update-ref --no-deref -d` against the planned sha and then its `branch.<name>` section in the repository's own config file (`git config --file <git common dir>/config`; a section it cannot remove is noted on the done item), also when the branch has an upstream or remote copy. Every git call of `--local` runs without any inherited `GIT_*` variable but `GIT_CEILING_DIRECTORIES`, which only narrows repository discovery, so a directory below a ceiling is never resolved to the repository above it; only the config reads of `deleteMerged` and of the upstreams run twice, both with the system config: once with the caller's `GIT_CONFIG_GLOBAL`, `GIT_CONFIG_SYSTEM`, `GIT_CONFIG_PARAMETERS` and `GIT_CONFIG_COUNT` with its `GIT_CONFIG_KEY_<n>` and `GIT_CONFIG_VALUE_<n>`, once without any of them, without `XDG_CONFIG_HOME` and with `HOME` set to the passwd home, and a branch either read keeps stays, so the environment can add keeps but never remove one. A `--merged-into` REF must name exactly one branch or remote-tracking ref, as `git rev-parse --symbolic-full-name` resolves it, in every scanned repository git can read; `X~0`, `X^0`, `X@{0}`, a sha, a range or an unknown ref stops the run. The default comes from `origin`, or from the only remote when there is no `origin`: the ref `refs/remotes/<remote>/HEAD`, else `main`, else `master` resolves to, every symref step inside `refs/remotes/<remote>/`, so never a local branch or `HEAD`; without one, for example with several remotes and no `origin`, the repository is refused, also under `--merged-into`; so is one whose `refs`, `packed-refs`, `reftable`, `logs` or `logs/refs` is a symlink (git-new-workdir), one with a symlink anywhere below `refs/`, `reftable/` or `logs/refs/` (for example `refs/heads/team` linked to another clone's heads), one whose git dir is neither its git common dir nor directly under `<common>/worktrees/` (a registration moved elsewhere), or one whose git output is not UTF-8. The repository is the one the current directory belongs to, also in a submodule or with a separate git dir; one whose main worktree belongs to another repository (`core.worktree`), whose git dir is neither its git common dir nor directly under `<common>/worktrees/`, or whose path is not UTF-8 is refused with exit 2. Skips a symbolic branch, every branch a symbolic ref anywhere under `refs/` (also a tag or remote-tracking one) or under the main worktree's or any registration's `refs/worktree/` points to, a branch that is itself a `--merged-into` target, a branch a worktree holds or that the HEAD of the main repository or of any `worktrees/<id>` registration names (also one `git worktree list` omits or whose id is no valid ref name, read through `git --git-dir=<dir> symbolic-ref HEAD`, so also under reftable), one a rebase or bisect in any worktree works on, one merged only by patch or PR, and, as `git branch --delete-merged` keeps them, one whose `branch.<name>.deleteMerged` is false in the config of any worktree (also its `config.worktree` or an `includeIf "onbranch:..."` file) or in the system config file, and the local upstream, as git's `%(upstream)` resolves it in any worktree, of any branch that stays, also of one that `--branch` or `--exclude` leaves out, each shown as kept with its reason; these holds are read through the git common dir, whichever worktree is scanned, and a registration, symbolic ref, HEAD or state file they cannot read refuses the repository; when a repository vanishes, moves or stops being readable, or its default or a `--merged-into` target stops resolving mid-run, its later items are skipped with that reason and the plan is still printed. A repository git or the filesystem fails on while planning (for example a dangling `.git` file under `--all`) is refused with that reason and the run goes on. The plan, refused repositories included, is printed (as JSON with `--json`), and the run exits 1 when an item failed, else 2 when a repository was refused, else 0. It stops with a message on stderr, no plan and exit 2 in exactly these cases: without `--all`, the current directory is not inside a git repository, its git dir is neither its git common dir nor directly under `<common>/worktrees/`, its main worktree belongs to another repository (`core.worktree`), or its path or git output is not UTF-8; `--apply` outside the host PID namespace; a `--merged-into` REF refused as above; a `--branch` that matches no item (also one that exists only on a remote). Meant for working clones and their worktrees, not for a bare server repository. Not mirrored from `git branch --delete-merged`: git also keeps a branch whose push would update its own upstream; `--local` does not. A branch is deleted before its planned local upstream; right before each delete its holds and then its `deleteMerged` and the local upstreams of every branch still present are read again, and a branch one of them now keeps is skipped as changed since the plan (so is each branch of a local upstream cycle). Known residuals: a worktree, rebase or symbolic ref that starts holding a branch while its config is re-read, or a config change between that read and its `update-ref -d`, is not seen; an entry under `<git common dir>/worktrees/` that is no git dir (for example an empty leftover) refuses the repository. Reads no forge token and never fetches, pushes, deletes a remote branch, runs docker or repository hooks, touches a worktree, compose stack, volume or image, or refreshes the branch tree file (rerun `pkgmgr branch tree` for that) |
| `pkgmgr branch tree [--format json\|yaml] [--output FILE]` | Writes every managed repository's branches and worktrees with their cleanup state, without fetching |
| `pkgmgr gc [--all] [--apply]` | Both cleanups in one pass, for the current repository or every managed one |
| `pkgmgr gc --risk LEVEL [--apply] [--pick KIND:NAME]... [--owners FILE]` | Plans every other cleanup too, each item with a risk class; `--risk low --apply` removes the low items, `--pick` removes exactly the named item, also without `--apply` |
| `pkgmgr gc --report [--all] [--root DIR] [--threshold-mb MB] [--docker] [--json]` | Read-only disk inventory: worktree sizes, changes a cleanup would keep, `--root` children, core dumps, docker usage, free space per filesystem |
| `pkgmgr worktree orphans --stale-days N --top N` | Lists merged and abandoned branches and worktrees with a proposal each |

A hook runs only when the `worktree_hooks` config pins its command under the
`<provider>/<account>/<repository>` of a repository managed in the pkgmgr
config, and only for that repository's directory; origin's URL, which the
repository's own config sets, never selects a pin. `{path}` and `{slot}` are
replaced; a
`worktree-init` or `worktree-fini` target in the repository's Makefile is
reported, never run, because an agent may have written it. The pinned program
must be an absolute path or a root-owned command on a `PATH` entry that root
owns and no group or other user can write, up to `/`, so a binary planted in a
user-writable directory such as a virtualenv never runs. The Nix store never
counts: it is group-writable, and any user can have the daemon build
root-owned content there, so pin an absolute path on Nix. A bare name runs as
the resolved file that was checked. Inside a user namespace other than the
initial one, root means the overflow uid, under which the real root's files
show there, as do those of every other unmapped owner. Outside such a
namespace a directory on a nosuid mount, where udisks2 and FUSE put user
mounts, never counts as root's. The hook runs with
stdin closed, only those `PATH` entries and a 30 minute timeout. Removal walks to
the worktree without following a symbolic link and skips a worktree path that
is not its own realpath. A pinned command that reads repository files, such as `make` or a
script in the repository, trusts the worktree's content, tracked or ignored.

#### What a cleanup keeps

`worktree cleanup` and `gc` keep a worktree, and the plan says why, while

- it has a commit that is neither merged nor on a remote, an untracked file or
  an edit, also one hidden behind `skip-worktree` or `assume-unchanged`;
- it has a submodule, or still the git history of one that was removed from it,
  because nothing checks those commits;
- a rebase, merge, cherry-pick, revert or bisect stopped half way in it;
- its compose stack is not stopped, or has containers outside the worktree;
- it holds an ignored file nothing brings back: one with the name of a secret
  (`.env`, `*.key`, `*token*` and more), another checkout, or a directory that
  cannot be read. `node_modules`, `__pycache__`, a virtualenv and every
  directory with a `CACHEDIR.TAG` do not count;
- a file system is mounted at or below it.

A project that generates its `.env` would keep every worktree that way. Pin
such a path in the pkgmgr config; exactly the named paths, relative to the
worktree, may then go with it:

```yaml
worktree_hooks:
  github.com/owner/repository:
    worktree-disposable: [.env]
```

The volumes of a stopped stack go only together with a merged branch, and only
when no other checkout can own them, because Docker finds them by the project
name alone. So the project must have the name Compose gives the worktree's
folder, all its containers must have been started there, and no other checkout
of the repository may have a folder of that name. Otherwise the containers go
and the plan says that the volumes stay. `branch purge` also takes the volumes of
an unmerged branch, by the same rule of ownership, and names them in its
question.

A pull request counts as merged when it went into the default branch of a
configured remote or into a `--merged-into` line. A run that removed a stack
ends with `docker image prune` and `docker builder prune` for the whole host.

A cleanup only prints its plan until `--apply`; `gc --risk` also acts on a
`--pick`, which removes the named item at once. A run with `--apply` exits 1
when it left something out because a fetch failed, docker did not answer or git
could not read it. `--json` prints the plan for other tools. The [agent skills](https://github.com/kevinveenbirkenbach/skills)
wrap these commands; see [AGENTS.md](AGENTS.md) for the split.

#### Merge flow

Every worktree can carry a merge flow that scripts and skills read: `pull`
lists the refs merged into the branch, in order, before a gate, deploy or
merge; `push` lists the branches the branch is merged into, in order, when it
is finished, each then pushed by the operator. It lives in
`pkgmgr/flow.yml` inside the worktree's own git directory (`.git` of the main
worktree, `<common>/worktrees/<id>` of a linked one), so it is never committed
and goes with the worktree:

```yaml
version: 1
branch: feature/x
pull:
  - origin/main
  - store-i18n
push:
  - feature/iam-profile-rbac
  - production
```

`branch` is the branch the flow was set on; another current branch shows as a
warning. `worktree up` records `--pull` and `--push`; without them pull is
the base the worktree came from and push that base's local branch
(`origin/main` gives `main`). `flow set` needs each list or
its `--no-pull`/`--no-push`, and writes atomically into a `pkgmgr/` of mode
0700. Every entry must pass `git check-ref-format --branch` and must not start
with `-`; a remote-tracking name such as `origin/main` passes. An invalid name
exits 2 and writes nothing. A flow file that is a symbolic link, no regular
file, larger than 64 KiB or malformed reads as `invalid`, with empty lists and
a warning, and is never followed.

`flow --json` prints `worktree` and `git_dir` (absolute paths), `branch` (the
current branch, `null` when detached), `flow_branch` (the file's `branch`),
`pull`, `push`, `source` (`file`, `none` or `invalid`) and `warnings`; it
exits 0 also without a flow, 2 when `PATH` is not a git worktree. In
`pkgmgr branch tree` every item carries `flow`: `{"pull", "push", "source"}`,
or `null` without a worktree or a flow; flow warnings join the repository's
`warnings`.

### Read-only GitHub tokens: `pkgmgr credentials github-readonly`

`pkgmgr credentials github-readonly` keeps one GitHub token per owner (user or
organization), stored only once it is proven to lack the probed write
permissions listed below, each in its own gh config dir
`$XDG_CONFIG_HOME/pkgmgr/credentials/github-readonly/<owner>/`
(`$XDG_CONFIG_HOME` defaults to `~/.config`; dir 0700, files 0600, logged in with
`gh auth login --with-token --insecure-storage`). Owners are GitHub logins
(letters, digits and inner hyphens, 1 to 39 characters), matched
case-insensitively and stored lower-cased.

```bash
pkgmgr credentials github-readonly setup --owner OWNER [< token]
pkgmgr credentials github-readonly check [--owner OWNER ...] [--repos OWNER/REPO ...] [--warn-days N]
pkgmgr credentials github-readonly path --owner OWNER
pkgmgr credentials github-readonly gh [--repo OWNER/REPO] -- GH_ARGS ...
```

| Action | Does |
| --- | --- |
| `setup --owner OWNER` | On a terminal a guided flow: it explains the token, opens `https://github.com/settings/personal-access-tokens/new` (and prints it), lists what to pick (resource owner OWNER, 90 days, all repositories, read-only Actions, Commit statuses, Contents, Issues, Metadata, Pull requests, no organization permission, naming the probed ones, and no account permission), reads the paste hidden, explains a malformed paste or a key that can write and asks again (3 tries), stores the token and runs `check` for OWNER. Without a terminal it reads the token from stdin. Either way it refuses the operator's own token (sha256 against `~/.config/gh`) before any request, refuses any token but a classic one with only `read:` scopes or a fine-grained one proven to lack every write permission probed below, prints what was proven, logs gh in under a temporary 0700 probe dir, then under the owner dir, and refuses unless gh in each answers with exactly the pasted token |
| `check` | For every stored owner, or the given ones and the owners of `--repos`: modes, token variables in `environment.d`, shell files and this shell, that gh in the owner dir answers with the token its `hosts.yml` holds and that it differs from the operator's (sha256 compared), keyring shadowing, the read-only proof, the expiry (WARN within `--warn-days`, default 14), and per repository (the given ones, else one the token lists) read access, the job-log download of the newest finished job and the download of the newest artifact (WARN when there is none). Downloads count as readable on 200 or an unfollowed 302 |
| `path --owner OWNER` | Prints the owner dir; exit 1 when it holds no well-formed token |
| `gh [--repo OWNER/REPO] -- GH_ARGS` | Runs gh with `GH_CONFIG_DIR` of the owner taken from `--repo`, else from a `-R`/`--repo` in `GH_ARGS` that gh surely reads as one (`-R X`, `-RX`, `-R=X`, `--repo X`, `--repo=X`, also bundled as `-wR X`, not the value of another flag such as `--search -Rx/y`), else from `GH_REPO`, else from the current clone's github.com `origin` (https or ssh, any `*.github.com` host such as `ssh.github.com`), but only when `origin` is its only github.com remote and no gh default repository (`remote.*.gh-resolved`, set by `gh repo set-default`) is set, since gh would otherwise pick its base repository elsewhere. `--repo` only picks the owner and is not handed to gh. The arguments are read with the arity of the gh flags pkgmgr knows; a flag it does not know is read both as boolean and as taking a value, and every argument either reading names is checked. Without an owner, without a token stored for it, or when any of these names another owner, it exits 1 and gh never runs; no other token stands in: `-R`/`--repo`, `-o`/`--org`/`--owner`, `GH_REPO`, a github.com URL anywhere in the arguments (issue and pull request URLs included), a `repos/OWNER`, `orgs/OWNER` or `users/OWNER` path of `gh api` (with or without a leading `/` or the API host, also after `--`), the positional arguments of `gh repo SUBCOMMAND` (the owner of `gh repo list OWNER`) or, without a sure `-R`/`--repo` and without `GH_REPO`, a github.com remote or gh default repository of the current clone. It also exits 1 for what no owner can be proven for: `gh search`, `gh status`, `gh api graphql`, a `gh api` path other than those and `user`, `user/...`, `rate_limit` and `meta`, a `gh repo` repository argument without an owner, and a flag in front of the gh command, except a lone `--help` or `--version`. It passes gh's exit code through. It checks only that a token is stored and does not run the read-only proof again. SSH host aliases from `~/.ssh/config` are not resolved, so a remote such as `git@work:OWNER/REPO` counts as no github.com remote |

The read-only proof runs by direct HTTPS against `https://api.github.com`
(no gh; a redirect is followed only for a GET and only within that host).
Only classic (`ghp_`) and fine-grained
(`github_pat_`) personal access tokens are supported; any other kind (`ghu_`,
`ghs_`, `gho_`, unknown) is refused by `setup` and fails `check` unprobed. A
classic token passes only with an `X-OAuth-Scopes` header listing no write
scope. A fine-grained token sends no scopes, so it is probed on a repository
of the owner where a denied write says something about the token:
`GET /repos/OWNER/REPO` must succeed and show it under that same name (a
renamed one is refused with its new name), private, neither archived
nor disabled, with admin permission for the user. It must be private
because a fine-grained token reads every public repository, also one outside
its resource owner or repository selection, where a write is denied with the
same answer; reading a private repository proves it lies inside the token's
grant. It must be administered by the user because the Administration,
Secrets, Webhooks, Environments and alert probes need the admin role, so on a
repository the user can only push to a denial there could stem from the role
instead of the token. The first given repository must meet that, or the token
is refused; without one, the first listed (`GET /user/repos`) repository that
meets it is taken, and when none does the token is refused, since its write
permissions cannot be proven missing, so the owner needs a private repository
you administer. `GET /users/OWNER` must then name the owner a `User` or an
`Organization`, or the token is refused; for an organization the
organization probes below run as well. Each
write request below has an invalid body or target, so it changes nothing even
where the write is permitted, and must answer 403 with GitHub's message
`Resource not accessible by personal access token`. When the answer carries
`X-Accepted-GitHub-Permissions` (alternatives separated by `;`, each a `,`
separated set of permissions required together), one alternative must require
the probed permission with `write` and nothing else but `metadata=read`, which
reading the probe repository proved; for a permission whose key GitHub does
not document, any single write permission. An alternative that also requires
another permission proves nothing, since the token may hold the probed write
and lack only the other one. Any other answer, a 403 for an archived
repository or a rate limit included, refuses the token with the permission
named. A token that passes is proven to lack exactly these write permissions,
which is what `setup` and `check` report; it is not proven read-only beyond
them.

Not probed, since no write request for them was found whose body or target
is documented as invalid, so do not grant them: the repository permissions
Discussions (no REST write), Dependabot secrets (`{}` is a valid body there),
Merge queues, Code quality, Artifact metadata and every Codespaces permission;
the account permissions Followers, Starring, Watching, Profile, Block another
user, Interaction limits, Codespaces user secrets and every Copilot
permission; and the organization permissions Blocking users (GitHub documents
a 404 for a missing permission there, which proves nothing), Custom
organization roles (no REST write), Custom repository roles (no fine-grained
permission documented), Agent secrets, Agent variables, Campaigns, Hosted
runner custom images, Issue fields, Issue types, Network configurations,
Organization announcement banners, Organization codespaces, Organization
codespaces secrets, Organization codespaces settings, Organization private
registries, Personal access tokens, Personal access token requests and every
Copilot permission. Workflows is not probed on its own: every REST write it
allows (contents, git refs, releases) also needs Contents write, which is
probed.

The proof runs in `setup` and `check` only. The owner of a fine-grained token
can change its permissions and repository selection later without changing
the token, and `gh` does not notice that, so run `check` regularly (for
example from a daily timer); it fails as soon as a write is no longer denied.

| Permission | Probe | Why it cannot change anything |
| --- | --- | --- |
| Issues | `POST /repos/OWNER/REPO/issues` | `{}` lacks the required `title` |
| Pull requests | `POST /repos/OWNER/REPO/pulls` | `{}` lacks the required `head` and `base` |
| Contents | `POST /repos/OWNER/REPO/git/refs` | `{}` lacks the required `ref` and `sha` |
| Commit statuses | `POST /repos/OWNER/REPO/statuses/<40 zeros>` | `{}` lacks the required `state` |
| Actions | `POST /repos/OWNER/REPO/actions/workflows/<missing workflow>/dispatches` | missing workflow, `{}` lacks the required `ref` |
| Administration | `PUT /repos/OWNER/REPO/topics` | `{}` lacks the required `names` |
| Secrets | `PUT /repos/OWNER/REPO/actions/secrets/PKGMGR_GITHUB_READONLY_PROBE` | `{}` lacks the required `encrypted_value` and `key_id` |
| Variables | `POST /repos/OWNER/REPO/actions/variables` | `{}` lacks the required `name` and `value` |
| Webhooks | `PATCH /repos/OWNER/REPO/hooks/0` | no hook has the id 0 (`POST .../hooks` with `{}` is not documented as invalid) |
| Deployments | `POST /repos/OWNER/REPO/deployments` | `{}` lacks the required `ref` |
| Environments | `PUT /repos/OWNER/REPO/environments/<missing environment>/secrets/PKGMGR_GITHUB_READONLY_PROBE` | missing environment, `{}` lacks the required `encrypted_value` and `key_id` |
| Dependabot alerts | `PATCH /repos/OWNER/REPO/dependabot/alerts/0` | alert numbers start at 1, so no alert 0 exists |
| Code scanning alerts | `PATCH /repos/OWNER/REPO/code-scanning/alerts/0` | alert numbers start at 1, so no alert 0 exists |
| Secret scanning alerts | `PATCH /repos/OWNER/REPO/secret-scanning/alerts/0` | alert numbers start at 1, so no alert 0 exists |
| Repository security advisories | `POST /repos/OWNER/REPO/security-advisories` | `{}` lacks the required `summary`, `description` and `vulnerabilities` |
| Attestations | `POST /repos/OWNER/REPO/attestations` | `{}` lacks the required `bundle` |
| Pages | `POST /repos/OWNER/REPO/pages/deployments` | `{}` lacks the required `pages_build_version` and `oidc_token` |
| Custom properties | `PATCH /repos/OWNER/REPO/properties/values` | `{}` lacks the required `properties` |
| Git SSH keys | `POST /user/keys` | `{}` lacks the required `key` |
| GPG keys | `POST /user/gpg_keys` | `{}` lacks the required `armored_public_key` |
| SSH signing keys | `POST /user/ssh_signing_keys` | `{}` lacks the required `key` |
| Email addresses | `POST /user/emails` | `{}` lacks the required `emails` |
| Gists | `POST /gists` | `{}` lacks the required `files` |
| Organization administration (organizations only) | `PUT /orgs/OWNER/actions/permissions` | `{}` lacks the required `enabled_repositories` |
| Members (organizations only) | `POST /orgs/OWNER/teams` | `{}` lacks the required `name` |
| Organization secrets (organizations only) | `PUT /orgs/OWNER/actions/secrets/PKGMGR_GITHUB_READONLY_PROBE` | `{}` lacks the required `encrypted_value`, `key_id` and `visibility` |
| Organization variables (organizations only) | `POST /orgs/OWNER/actions/variables` | `{}` lacks the required `name`, `value` and `visibility` |
| Organization webhooks (organizations only) | `POST /orgs/OWNER/hooks` | `{}` lacks the required `name` and `config` |
| Organization projects (organizations only) | `POST /orgs/OWNER/projectsV2/0/drafts` | project numbers start at 1, and `{}` lacks the required `title` |
| Self-hosted runners (organizations only) | `POST /orgs/OWNER/actions/runner-groups` | `{}` lacks the required `name` |
| Organization dependabot secrets (organizations only) | `PUT /orgs/OWNER/dependabot/secrets/PKGMGR_GITHUB_READONLY_PROBE` | `{}` lacks the required `visibility` |
| Organization custom property values (organizations only) | `PATCH /orgs/OWNER/properties/values` | `{}` lacks the required `repository_names` and `properties` |

Exit codes: 0 OK (WARN lines allowed), 1 FAIL, 2 usage error. No action
prints a token: lines show lengths and sha256 comparisons only, and every
line passes a redaction. `GH_TOKEN`, `GITHUB_TOKEN`, `GH_ENTERPRISE_TOKEN` and
`GITHUB_ENTERPRISE_TOKEN` are stripped from every gh child.

gh may answer from the system keyring (Secret Service over the D-Bus session
bus) before a config dir's `hosts.yml`. When the stored token belongs to the
same GitHub user as the operator's keyring login, a gh started with only
`GH_CONFIG_DIR` set can then hand out the operator's write token. pkgmgr's own
gh children therefore get an unreachable `DBUS_SESSION_BUS_ADDRESS` and no
`DBUS_SESSION_BUS_PID`, while `check` also runs gh in its own environment with
only `GH_CONFIG_DIR` set and fails when the answer differs from `hosts.yml`.
The remedy is to set
`DBUS_SESSION_BUS_ADDRESS=unix:path=/nonexistent/pkgmgr-github-readonly-no-keyring`
for every gh that uses an owner dir, or to log the operator's gh in again with
`--insecure-storage` so the keyring holds no github.com entry.

---

### Which repositories a command acts on

Name them (`pkgmgr pull tool other`), select them with `--all`, `--category` or
`--string`, or name none: then the command acts on the repository around the
current directory, and `list` shows all of them. In a worktree or a clone that
lies inside a repository's own directory, the git, docker, `make`, `shell`,
`version`, `changelog`, `release` and `publish` commands act on that inner
checkout.

`--list` only prints what the command would act on. A command that works in the
checkout, such as `pull`, `make` or `release`, fails when a repository you named
is not cloned; `delete`, `deinstall` and `version` do not need the checkout. A
no at a question ends with exit code 1. A relative `directory` in the config
counts from the current directory.

What follows `-a` goes to the program as you type it, for example
`pkgmgr pull tool -a --rebase`. `make` takes names and options behind `install`
or `deinstall`, as in `pkgmgr make install tool --preview`. `pkgmgr shell -c`
runs one quoted word as a line for the shell (`"git log | head"`), and several
words as one program with its arguments.

---

### Mirrors and releases

A repository can name its mirrors in the config (`mirrors:`) and in a `MIRRORS`
file with one `NAME URL` or `URL` per line. Every name may appear once.

Everybody who can change a repository can change that file. `mirror setup`,
`check`, `provision` and `visibility` therefore ask before they use an address
that only the file names or that replaces a mirror of your config. Without a yes
they do not use it and exit 1. A line that is no git address never replaces one.
`pkgmgr mirror merge file config NAME` takes the addresses into your own config.

`mirror setup` lets `origin` push to these mirrors and to nothing else: a push
address you added by hand goes, and the output names it. `mirror check` and
`mirror provision` exit 1 when a mirror does not answer. `mirror provision`
creates private repositories unless `--public` is given or the config entry says
`private: false`. With `--preview` these commands connect to nothing and need
no token.

`pkgmgr release --close` publishes the release first and then asks once whether
to merge the branch into the main branch and delete it here and on origin.
`--force` answers with yes. Without a yes, or when closing fails, the release
stays done and the exit code is 1. When the upload to PyPI fails, the release
stays done too, and `pkgmgr publish` repeats only the upload.

Where the main branch changes only through pull requests, release in two steps.
`pkgmgr release minor --prepare` writes the version and its changelog entry into
your branch, so they are reviewed and tested with the change. After the merge,
`pkgmgr release --finish` on the main branch sets the version tag and publishes,
without a push to main. The [release documentation](src/pkgmgr/actions/release/README.md)
says what happens when main has moved on or the server refuses something.

---

### Verified repositories

The config can pin what a repository has to be: a commit, the GPG keys that may
sign it, or both.

```yaml
repositories:
  - provider: github.com
    account: kevinveenbirkenbach
    repository: package-manager
    verified:
      gpg_keys: [44D8F11FD62F878E]
```

`clone`, `install`, `update` and `pull` check the commit they are about to use.
Only a good signature by a pinned key counts. A signature by a subkey counts for
its pinned primary key. When the check fails they ask, and no, also a closed
input, ends with exit 1. `install` and `update` with `--silent` ask nothing:
they skip such a repository and name it, and never switch a failed SSH clone to
HTTPS. `--no-verification` skips the check.

When a pull of a pinned repository rebases and the server dropped commits that
your branch still has, it stops and prints the `git rebase --onto` command that
keeps only your own commits.

pkgmgr brings the public keys of its default repositories along. The public key
of every other pin has to be in your own keyring: `gpg --import KEY.asc`.

---

### Workspaces

`TARGET` is an absolute directory or a repository identifier; without it, the
repository of the current directory.

| Command | Does |
| --- | --- |
| `pkgmgr workspace open [IDENTIFIER ...]` | Creates (if missing) `<directories.workspaces>/<identifiers>.code-workspace` (default `~/Workspaces`) with the repositories as folders and opens it with VS Code; `pkgmgr code` is an alias |
| `pkgmgr workspace add [TARGET] --workspace FILE [--agent claude] [--settings FILE] [--dry-run]` | Adds the directory to the workspace file's folders, relative to the file as its other folders are, and with `--agent claude` to `permissions.additionalDirectories` of `~/.claude/settings.json` (or `--settings`); prints `workspace:`/`settings: added\|present FILE` |
| `pkgmgr workspace check [TARGET] [--workspace FILE] [--agent claude] [--settings FILE]` | Prints `workspace:` and with `--agent` `settings:` (`yes`, `no`, `-` when skipped) and `writable:`; exits 1 when the directory is not writable |
| `pkgmgr workspace locate [--folder TARGET] [--root DIR]` | Prints every `.code-workspace` file under `--root` (default `directories.workspaces`) whose folders include the directory, skipping the editor's `History` copies |

Folder entries are joined to the workspace file's directory lexically, as the
editor does, before symlinks are resolved, so `../Repositories/x` keeps its
meaning when `~/Workspaces` is a symlink. Both files are read as JSON with
comments and trailing commas, as the editor writes them. `add` is idempotent,
rewrites a changed file with a fixed indent (workspace 4 spaces, settings 2),
keeps its trailing newline and mode, writes atomically, and refuses before any
write a relative or missing directory or a file with comments (rewriting would
drop them). A `folders`, `permissions` or `additionalDirectories` value of the
wrong type is a usage error.
With `--agent claude`, `check` ends a not writable result with `restart:
needed` when the settings file lists the directory (a running Claude session
reloads it at once, so only a restart helps) or `restart: not enough, add it
first`, since the workspace file alone grants nothing until a restart. Exit
codes: 0 done, 1 `check` found the directory not writable, 2 usage error.

---

### Access tokens

pkgmgr takes the token for a host from the first of these sources that has one:

1. an environment variable from the table below
2. for GitHub, `gh auth token`
3. the keyring entry of the repository owner
4. the keyring entry without an owner, which `rotate pkgmgr-token` renews
5. a hidden prompt, which stores the token under the owner

| Host | Variables, the first one set counts |
| --- | --- |
| `github.com` | `PKGMGR_GITHUB_TOKEN_GITHUB_COM_<OWNER>`, `PKGMGR_GITHUB_TOKEN_GITHUB_COM`, `PKGMGR_GITHUB_TOKEN`, `PKGMGR_TOKEN` |
| `pypi.org` | `PKGMGR_PYPI_TOKEN_PYPI_ORG`, `PKGMGR_PYPI_TOKEN` |
| `test.pypi.org` | `PKGMGR_PYPI_TOKEN_TEST_PYPI_ORG` |
| a Gitea server | `PKGMGR_GITEA_TOKEN_<HOST>` |

`<HOST>` is the host in upper case with `.` as `_`, `-` as `__` and `:` as
`___`: `git.my-site.org:3000` reads `PKGMGR_GITEA_TOKEN_GIT_MY__SITE_ORG___3000`.
The port of an `https://` mirror belongs to `<HOST>`, unless it is the default
one; the port of an `ssh://` mirror does not. A Gitea server gets no token from
a variable that does not name it. In `<OWNER>` every other character than a
letter or digit is `_`. Each name also works with `TOKEN` before the provider,
for example `PKGMGR_TOKEN_GITHUB`.

A token from gh or the keyring is skipped when github.com rejects it with a
401; when github.com gives no clear answer, for example without a network, it
is used. A token with whitespace or control characters is refused, and the
error names its source.

---

### Credential rotation

`pkgmgr credentials rotate` walks the operator through replacing a
credential, one step at a time: it says what happens, prints the exact URL of
every browser step (and offers to open it with `xdg-open`), waits for a
confirmation, verifies the result and ends with done or how to undo.

| Command | Does |
| --- | --- |
| `pkgmgr credentials rotate list [--json]` | Every credential with its last rotation and pending state |
| `pkgmgr credentials rotate start <name> [target] [options]` | Issues the new credential, keeps the old one usable, verifies |
| `pkgmgr credentials rotate verify <name> [target]` | Tries the new credential; for `pypi`, `github-secret` and `llm openrouter` it only checks that the value is stored, and says that nothing tried it |
| `pkgmgr credentials rotate complete <name> [target] [--force]` | After the grace window (`--grace-hours` at start, default 24): revokes the old credential and stamps `<NAME>_LAST_ROTATED` |

| Name | Target | Rotation |
| --- | --- | --- |
| `gh-cli` | | Revoke the GitHub CLI app (ends every gh token), `gh auth login --web`, sweep `.env`/`custom.env` under `--root` for `gho_` tokens and rewrite them on confirmation |
| `github-secret` | `NAME` | New value from a hidden prompt, `gh secret set` through stdin in every `--repo`, checked by its updated time; `BOT_APP_CLIENT_ID`/`BOT_APP_PRIVATE_KEY` rotate a GitHub App key (`--app-url`) |
| `pypi` | | Project-scoped token into the keyring entry `pkgmgr publish` reads |
| `llm` | `openai`, `anthropic`, `openrouter` | Keyring, `API_<PROVIDER>_KEY` secret in every `--repo`, env files under `--root` by key name; `openai` and `anthropic` keys are tried on the provider's list of models |
| `ssh` | | `ssh-keygen` to `--key-path`, `gh ssh-key add`, `ssh -T git@github.com`; complete deletes the GitHub key matching `--old-key` and ends only when GitHub no longer has it |
| `gpg` | | `gpg --quick-gen-key`, `gh gpg-key add`, `user.signingkey`, a signed throwaway commit; complete revokes the old key and deletes it from GitHub if it is there |
| `docker` | `docker.io`, `ghcr.io` | `docker login --password-stdin` |
| `claude` | | Logout and login of Claude Code; complete ends old sessions |
| `pkgmgr-token` | | GitHub token in pkgmgr's keyring, checked with `gh api user` |
| `provider-token` | `TELEGRAM_BOT_TOKEN`, `HETZNER_ROBOT_USER`, `HETZNER_ROBOT_PASSWORD` | BotFather `/revoke` or a Robot webservice password change, the new value replaced in place under `--key` (default: the name) in the YAML `--inventory-file`, checked with Telegram `getMe` or a Robot webservice call |

A value never travels in an argument, a log line or the state file: it comes
from a hidden prompt or from the tool that creates it, reaches other tools
through stdin or a child's environment (the Telegram `getMe` URL, which
carries the token by design, is requested in-process and never printed), and
shows only as an `hmac-sha256:` digest prefix keyed with a random per-install
key (`digest.key` beside the state file, mode 0600), so a digest gives no
dictionary attack on an operator-chosen password. Keyring credentials keep the
old value in a `_previous` entry until complete, and start refuses a pasted
value that is stored already; a `start --force` over a
pending rotation keeps the original old value and old key ids, for `gpg`
first deletes the new key of the abandoned start from GitHub (its local secret
key stays in the keyring for the operator to remove), and for `ssh` prints how
to remove that key. Env sweeps skip symlinks,
rewrite only lines that carry the old value and leave other values and line
endings alone; complete stops while a line still carries the old value or a
file or directory under `--root` cannot be read, unless `--force`.
complete refuses a rotation that never passed `verify` unless `--force`. The
state lives in `$XDG_STATE_HOME/pkgmgr/credentials.json`
(default `~/.local/state`, mode 0600) and holds names, timestamps, digests and
non-secret references such as key ids. Steps that need a terminal (`gh auth
login`, `ssh-keygen`, `gpg`) refuse to run without one.

---

### GitHub workflow approvals

Workflow runs from fork PRs or bot PRs can stop in `action_required` until a
maintainer approves them. `pkgmgr actions` finds and approves them through
the `gh` CLI with your own `gh` login.

| Command | Does |
| --- | --- |
| `pkgmgr actions pending [--owner OWNER ...] [--repos OWNER/REPO ...] [--json]` | Lists every run in `action_required` across the given repositories, or all non-archived repositories of the given owners that your `gh` login can see; without either, the owners of the `github.com` repositories in the pkgmgr config. Each run shows repository, run id, workflow, event, branch, PRs, actor, creation time, URL and the approve command; characters of a name that could act on the terminal show as escapes. Exits 1 when an API call failed, for example because an organization does not let your login list its repositories |
| `pkgmgr actions approve OWNER/REPO RUN_ID [--yes]` | Fetches the run, refuses unless it is in `action_required`, shows what gets approved and asks `y/N` on a TTY; without a TTY it needs `--yes`. Then calls `POST /repos/{owner}/{repo}/actions/runs/{run_id}/approve`; a 403, 404 or 422 prints GitHub's message and exits 1 |

`OWNER/REPO` and `RUN_ID` (digits only) are checked before any API call.
Approving needs write access to the repository (`repo` scope or
`actions:write`). A run in `waiting` waits on an environment protection
rule instead; review that deployment on the run page.

---

### GitHub settings from a file

`pkgmgr repo configure DIRECTORY` compares the GitHub settings of a repository
with the file `.github/repository.yml` in its clone and writes what differs. So
settings are reviewed like code, and a change somebody made by hand is found.

| Command | Does |
| --- | --- |
| `pkgmgr repo configure DIRECTORY --check` | Names every setting that differs and changes nothing. Exits 0 when none differs, 1 when one does, 2 when the file is invalid, GitHub cannot be read or your login may not see a declared setting |
| `pkgmgr repo configure DIRECTORY --dry-run` | Prints the file merged over its profiles, then one line per change `--apply` would make |
| `pkgmgr repo configure DIRECTORY --apply` | Writes every difference and every missing secret, archiving last. Then prints each setting GitHub has no API for, with its page. Exits 1 while a declared App is known to have no access |
| `pkgmgr repo configure DIRECTORY --apply (--rotate NAME ... \| --rotate-all)` | Also sends secrets again that GitHub already has |

```yaml
extends: [scorecard]
repository:
  topics: [cli, git]
branches:
  - name: main
    protection:
      required_status_checks: {strict: true, contexts: [test]}
environments:
  - name: release
    reviewers: [kim]
secrets:
  - name: PYPI_TOKEN
    source: prompt
```

- **Sections**: `repository`, `branches`, `environments`, `labels`, `actions`,
  `security`, `secrets`, `variables` and `apps`.
- **Profiles**: `extends` takes the shipped `scorecard` and `automerge-ci`; what
  the file says wins key by key. `default: true` in a profile and the default
  branch by its name are the same branch. With `automerge-ci`, name your own
  merge App under `apps`, as in `github.com/apps/NAME`.
- **Only what the file names changes.** Lists such as topics, required checks,
  reviewers, users and teams are a minimum: pkgmgr adds to them and never
  removes. `null` turns a protection rule off, `{}` a dismissal restriction or
  a bypass list.
- **Secrets**: the file never holds a value, only where it comes from:
  `prompt`, `stdin`, `file` or `pass`. A file or pass entry it names is read
  only when your own config allows it, so a repository you cloned cannot upload
  your keys. `id` is the repository's number on GitHub
  (`gh api repos/OWNER/NAME --jq .id`); a repository recreated under the same
  name gets nothing:

  ```yaml
  repo_configure:
    secret_sources:
      OWNER/NAME:
        id: 123456789
        files: [~/keys]
        pass: [bots/]
  ```

- **Login**: every call uses your `gh` login. GitHub does not tell that login
  which Apps are installed, so a declared App is listed as "check by hand".

---

## Architecture & Setup Map 🗺️

The following diagram gives a full overview of:

* PKGMGR’s package structure,
* the layered installers (OS, foundation, Python, Makefile),
* and the setup controller that decides which layer to use on a given system.

![PKGMGR Architecture](assets/map.png)


**Diagram status:** 12 December 2025

**Always-up-to-date version:** [https://s.veen.world/pkgmgrmp](https://s.veen.world/pkgmgrmp)

---

## Installation ⚙️

PKGMGR can be installed using `make`.
The setup mode defines **which runtime layers are prepared**.
---

### Download

```bash
git clone https://github.com/kevinveenbirkenbach/package-manager.git
cd package-manager
```

### Dependency installation (optional)

System dependencies required **before running any *make* commands** are installed via:

```
scripts/installation/dependencies.sh
```

The script detects and normalizes the OS and installs the required **system-level dependencies** accordingly.

### Install

```bash
git clone https://github.com/kevinveenbirkenbach/package-manager.git
cd package-manager
make install
```

### Setup modes

| Command             | Prepares                | Use case              |
| ------------------- | ----------------------- | --------------------- |
| **make setup**      | Python venv **and** Nix | Full development & CI |
| **make setup-venv** | Python venv only        | Local user setup      |


##### Full setup (venv + Nix)

```bash
make setup
```

Use this for CI, servers, containers and full development workflows.

##### Venv-only setup

```bash
make setup-venv
source ~/.venvs/pkgmgr/bin/activate
```

Use this if you want PKGMGR isolated without Nix integration.

---

## Run PKGMGR 🧰

PKGMGR can be executed in different environments.
All modes expose the same CLI and commands.

`pkgmgr --version` prints the running pkgmgr's own version without reading
the configuration; `pkgmgr --version --json` prints
`{"version": ..., "features": [...]}` for scripts, which check a feature
rather than a version number. `pkgmgr version` reports a repository's
versions; see [ADR 0001](docs/adr/0001-version-semantics.md).

---

### Run via Nix (no installation)

```bash
nix run github:kevinveenbirkenbach/package-manager#pkgmgr -- --help
```

---

### Run via Docker 🐳

PKGMGR can be executed **inside Docker containers** for CI, testing and isolated
workflows.

---

#### Container images

One image per distribution, each installing PKGMGR as a distro-native package
on top of the matching base image from
[base-images](https://github.com/kevinveenbirkenbach/base-images). Every image
is a manifest list covering `linux/amd64` and `linux/arm64`.

All images live under `ghcr.io/kevinveenbirkenbach/`:

| Tag                                   | Contains                                                  |
| ------------------------------------- | --------------------------------------------------------- |
| `pkgmgr-<distro>:latest`              | newest build of the newest release on `main`              |
| `pkgmgr-<distro>:stable`              | newest build of the release the git tag `stable` marks    |
| `pkgmgr-<distro>:<major>`             | newest build of the newest release of that major          |
| `pkgmgr-<distro>:<major>.<minor>`     | newest build of the newest release of that minor          |
| `pkgmgr-<distro>:<version>`           | newest build of that release                              |
| `pkgmgr-<distro>:<version>.<unix-ts>` | one build, never moves                                    |

`<distro>` is one of `arch`, `debian`, `ubuntu`, `fedora`, `centos`. The Arch
image is published without the suffix as well, so `pkgmgr:stable` and
`pkgmgr-arch:stable` are the same image.

`<version>` is the PKGMGR release and `<unix-ts>` the build time, so
`2.3.0.1767225600` is a full version an updater can order and pin. Every tag of
one build points at the same image.

`stable` moves only once "Mark stable commit" has moved the git tag `stable`,
which it does after every test of that release passed. Every day at 03:00 UTC,
after the daily 00:00 UTC build of base-images, and on demand through the
workflow's manual trigger, two releases are rebuilt on the newest base image:

- the newest `vX.Y.Z` release on `main`, moving `latest`, its prefixes and
  `<version>`, and adding `<version>.<unix-ts>`;
- the release the git tag `stable` marks, when that is an older one, moving
  `stable` and `<version>`, adding its own `<version>.<unix-ts>`, and moving a
  prefix only while it is still the newest release of that prefix.

With newest `2.4.0` and stable `2.3.0`, `2.4.0` takes `latest`, `2` and `2.4`,
and `2.3.0` takes `stable` and `2.3`. A security update in base-images thereby
reaches whoever pinned a major, a minor, a release or follows `stable`.

Each release is compared with its own published `<version>`. A rebuild whose
installed packages equal it pushes nothing, since a new timestamp tag would make
every pin bump for no change; a tag of that release that does not show the
published build yet, such as `stable` right after "Mark stable commit", is moved
without a new timestamp.

A rebuild runs the build scripts of the release it rebuilds, not those of
`main`, so the skip and the tag rules above only hold for releases tagged after
this scheme landed. The scripts of an earlier release know no aliases: its merge
step fails and leaves its tags where they are, until a newer release replaces
it as the newest and the stable one.

For a clean environment that carries the system dependencies but no PKGMGR,
pull `base-<distro>` from
[base-images](https://github.com/kevinveenbirkenbach/base-images) directly.

---

#### Run examples

```bash
docker run --rm -it \
  -v "$PWD":/src \
  -w /src \
  ghcr.io/kevinveenbirkenbach/pkgmgr:stable \
  pkgmgr --help
```

The images run as the unprivileged user `nix`, which owns the Nix store under
`/nix`. Its UID differs from yours, so it cannot write into a bind-mounted host
directory such as `"$PWD"` above. Pass `--user root` for commands that write
there and for steps that install distribution packages, such as
`REINSTALL_PKGMGR=1` or `make install`.

---

### Run via virtual environment (venv)

After activating the venv:

```bash
pkgmgr --help
```

---

This allows you to choose between zero install execution using Nix, fully prebuilt
Docker environments or local isolated venv setups with identical command behavior.

---

## License 📄

This project is licensed under the MIT License.
See the [LICENSE](LICENSE) file for details.

---

## Author 👤

Kevin Veen-Birkenbach
[https://www.veen.world](https://www.veen.world)
