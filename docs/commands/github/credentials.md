# credentials

`pkgmgr credentials` has two commands:

- [`github-readonly`](#github-readonly) keeps read-only GitHub tokens,
  one per owner.
- [`rotate`](#rotate) replaces a credential step by step.

[Access tokens](#access-tokens) says where `release`, `publish` and the
`mirror` commands find the token for a host.

## Access tokens

pkgmgr takes the token for a host from the first of these sources that has
one:

1. an environment variable from the table below
2. for GitHub, `gh auth token`
3. the keyring entry of the repository owner
4. the keyring entry without an owner, which
   [`rotate pkgmgr-token`](#credentials-1) renews
5. a hidden prompt, which stores the token under the owner

| Host | Variables, the first one set counts |
| --- | --- |
| `github.com` | `PKGMGR_GITHUB_TOKEN_GITHUB_COM_<OWNER>`, `PKGMGR_GITHUB_TOKEN_GITHUB_COM`, `PKGMGR_GITHUB_TOKEN`, `PKGMGR_TOKEN` |
| `pypi.org` | `PKGMGR_PYPI_TOKEN_PYPI_ORG`, `PKGMGR_PYPI_TOKEN` |
| `test.pypi.org` | `PKGMGR_PYPI_TOKEN_TEST_PYPI_ORG` |
| a Gitea server | `PKGMGR_GITEA_TOKEN_<HOST>` |

`<HOST>` is the host in upper case with `.` as `_`, `-` as `__` and `:` as
`___`. For example, `git.my-site.org:3000` reads
`PKGMGR_GITEA_TOKEN_GIT_MY__SITE_ORG___3000`. In `<OWNER>` every character
that is no letter or digit is `_`. Each name also works with `TOKEN` before
the provider, for example `PKGMGR_TOKEN_GITHUB`.

A token goes only to the host that its variable or keyring entry names. A
Gitea server gets no token from a variable that does not name it. The port
of an `https://` mirror belongs to `<HOST>` unless it is the default one,
the port of an `ssh://` mirror does not.

A token from gh or the keyring is skipped when github.com rejects it with a
401. When github.com gives no clear answer, for example without a network,
it is used. A token with whitespace or control characters is refused, and
the error names its source.

## github-readonly

`pkgmgr credentials github-readonly` keeps one GitHub token per owner
(user or organization). A token is stored only once it is proven to lack
the write permissions that are probed, as listed
[below](#the-probes).

Each token lives in its own gh config dir
`$XDG_CONFIG_HOME/pkgmgr/credentials/github-readonly/<owner>/`.
`$XDG_CONFIG_HOME` defaults to `~/.config`. The dir has mode 0700 and its
files 0600. gh is logged in there with
`gh auth login --with-token --insecure-storage`.

Owners are GitHub logins: letters, digits and inner hyphens, 1 to 39
characters. They are matched without regard to case and stored in lower
case.

```bash
pkgmgr credentials github-readonly setup --owner OWNER [< token]
pkgmgr credentials github-readonly check [--owner OWNER ...] \
  [--repos OWNER/REPO ...] [--warn-days N]
pkgmgr credentials github-readonly path --owner OWNER
pkgmgr credentials github-readonly gh [--repo OWNER/REPO] -- GH_ARGS ...
```

### setup

On a terminal `setup --owner OWNER` is a guided flow:

1. It explains the token.
2. It opens `https://github.com/settings/personal-access-tokens/new` and
   prints the address.
3. It lists what to pick: resource owner OWNER, 90 days, all
   repositories, read-only Actions, Commit statuses, Contents, Issues,
   Metadata and Pull requests, no organization permission (it names the
   probed ones) and no account permission.
4. It reads the paste hidden. It explains a malformed paste or a key that
   can write, and asks again, up to 3 tries.
5. It stores the token and runs `check` for OWNER.

Without a terminal it reads the token from stdin.

Either way `setup`:

- refuses the operator's own token before any request. It compares the
  sha256 with the token of the gh login in `$XDG_CONFIG_HOME/gh`.
- refuses any token but a classic one with only `read:` scopes, or a
  fine-grained one proven to lack every write permission probed below
- logs gh in under a temporary probe dir of mode 0700, then under the
  owner dir, and refuses unless gh in each answers with exactly the pasted
  token

Without a terminal `setup` prints what was proven. The guided flow shows
it through the `check` it runs at the end.

### check

`check` runs for every stored owner. With `--owner` it runs for the given
owners only. The owners of `--repos` are always added.

For each owner it checks:

- the modes of the dir and its files
- token variables in `environment.d`, in shell files and in this shell
- that gh in the owner dir answers with the token its `hosts.yml` holds,
  and that it differs from the operator's token (sha256 compared)
- whether the keyring shadows the stored token
- the read-only proof
- the expiry: a WARN within `--warn-days`, default 14

For each repository, the given ones or else one the token lists, it
checks:

- read access
- the download of the job log of a finished job. It looks at the 5 newest
  completed runs and passes over skipped jobs.
- the download of an artifact that has not expired, among the first 30.
  It prints a WARN when there is none.

A download counts as readable on a 200 or on a 302 that is not followed.

### path

`path --owner OWNER` prints the owner dir. It exits 1 when the dir holds
no well-formed token.

### gh

`gh [--repo OWNER/REPO] -- GH_ARGS` runs gh with `GH_CONFIG_DIR` of one
owner. The owner is taken from the first of these that is present:

1. `--repo`. It only picks the owner and is not handed to gh.
2. The last `-R` or `--repo` in `GH_ARGS` that gh surely reads as one:
   `-R X`, `-RX`, `-R=X`, `--repo X`, `--repo=X`, for `gh issue`, `gh pr`
   and `gh repo` also bundled as `-wR X`. The value of another flag, such
   as `--search -Rx/y`, does not count.
3. `GH_REPO`, except for `gh repo`, which does not read it.
4. The github.com `origin` of the current working copy, https or ssh, on any
   `*.github.com` host such as `ssh.github.com`. This counts only when
   `origin` is the only github.com remote and no gh default repository
   (`remote.*.gh-resolved`, set by `gh repo set-default`) is set, since gh
   would otherwise pick its base repository elsewhere.

The arguments are read with the arity of the gh flags pkgmgr knows. A
flag it does not know, or one that takes a value only in some subcommands,
is read both as boolean and as taking a value, and every argument that
either reading names is checked.

gh never runs, and pkgmgr exits 1, in these cases. No other token stands
in.

- There is no owner, or no token is stored for it.
- One of these names another owner:
  - `-R`, `--repo`, `--branch-repo` or `--source`
  - `-o`, `--org`, `--owner`, `--source-owner` or `--target-owner`
  - `GH_REPO`
  - a github.com URL anywhere in the arguments, issue and pull request
    URLs included
  - a `repos/OWNER`, `orgs/OWNER` or `users/OWNER` path of `gh api`, with
    or without a leading `/` or the API host, also after `--`
  - the positional arguments of `gh repo SUBCOMMAND`, such as the owner of
    `gh repo list OWNER`, and `-s`, `-p` and `--template` there when they
    name a repository
  - the source of `gh label clone` and the target of `gh issue transfer`
  - a repository in `--repos` or `-r` of `gh secret` and `gh variable`
  - `repo:`, `user:` or `org:` in the text of `--search` or `-S`
- Without a sure `-R` or `--repo` and without `GH_REPO`: a github.com
  remote or a gh default repository of the current working copy names another
  owner.
- No owner can be proven for the call:
  - `gh search`, `gh status` and `gh api graphql`
  - a `gh api` path other than the ones above and `user`, `user/...` (but
    not `user/ID`), `rate_limit` and `meta` with the paths below them
  - a `gh api` path with a `.` or `..` part
  - a repository argument without an owner
- A flag stands in front of the gh command, or of the subcommand of
  `gh repo`. A lone help or `--version` flag is fine.
- The gh command is none of those that a refusal lists. This holds for
  `gh auth`, `gh config`, `gh gist`, aliases, extensions and every command
  pkgmgr does not know. pkgmgr cannot tell which owner they read, or whether
  they show or change the stored token or start another program.

The positional arguments under `gh repo autolink`, `deploy-key`,
`gitignore` and `license` are no repositories and are not checked.

All this stops mistakes and output by accident. It is no wall against a
caller who wants the token, so do not exempt pkgmgr from a sandbox because
of it.

`gh` passes the exit code of gh through. It checks only that a token is
stored and does not run the read-only proof again.

SSH host aliases from `~/.ssh/config` are not resolved. A remote such as
`git@work:OWNER/REPO` therefore counts as no github.com remote.

### The read-only proof

The proof runs by direct HTTPS against `https://api.github.com`, without
gh. A redirect is followed only for a GET and only within that host.

Only classic (`ghp_`) and fine-grained (`github_pat_`) personal access
tokens are supported. Any other kind (`ghu_`, `ghs_`, `gho_`, unknown) is
refused by `setup` and fails `check` without a probe.

A classic token passes only with an `X-OAuth-Scopes` header that lists no
write scope.

A fine-grained token sends no scopes. It is therefore probed on a
repository of the owner where a denied write says something about the
token. `GET /repos/OWNER/REPO` must succeed and show the repository under
that same name, private, neither archived nor disabled, with admin
permission for the user. A renamed repository is refused with its new name.

- It must be private, because a fine-grained token reads every public
  repository, also one outside its resource owner or repository
  selection, where a write is denied with the same answer. Reading a
  private repository proves that it lies inside the grant of the token.
- It must be administered by the user, because the Administration,
  Secrets, Webhooks, Environments and alert probes need the admin role.
  On a repository the user can only push to, a denial there could stem
  from the role instead of the token.

The first given repository must meet that, or the token is refused.
Without a given one, the first listed repository (`GET /user/repos`) that
meets it is taken. When none does, the token is refused, since its write
permissions cannot be proven missing. So the owner needs a private
repository you administer.

`GET /users/OWNER` must then name the owner a `User` or an `Organization`,
or the token is refused. For an organization the organization probes
below run as well.

Each write request below has an invalid body or target, so it changes
nothing even where the write is permitted. It must answer 403 with the
message of GitHub `Resource not accessible by personal access token`.

When the answer carries `X-Accepted-GitHub-Permissions`, it lists
alternatives separated by `;`, each a set of permissions, separated by
`,`, that are required together. One alternative must require the probed
permission with `write` and nothing else. On the repository probes
`metadata=read` may stand beside it, since reading the probe repository
proved that permission. On the account and organization probes it may
not. For a permission whose key GitHub does not document, any single
write permission counts.

An alternative that also requires another permission proves nothing,
since the token may hold the probed write and lack only the other one.

Any other answer, a 403 for an archived repository or a rate limit
included, refuses the token and names the permission.

A token that passes is proven to lack exactly these write permissions.
That is what `setup` and `check` report. It is not proven read-only
beyond them.

The proof runs in `setup` and `check` only. The owner of a fine-grained
token can change its permissions and repository selection later without
changing the token, and `gh` does not notice that. So run `check`
regularly, for example from a daily timer. It fails as soon as a write is
no longer denied.

### What is not probed

These permissions are not probed, since no write request was found for
them whose body or target is documented as invalid. Do not grant them.

Repository permissions:

- Discussions (no REST write)
- Dependabot secrets (`{}` is a valid body there)
- Merge queues, Code quality, Artifact metadata
- every Codespaces permission

Account permissions:

- Followers, Starring, Watching, Profile, Block another user
- Interaction limits, Codespaces user secrets
- every Copilot permission

Organization permissions:

- Blocking users (GitHub documents a 404 for a missing permission there,
  which proves nothing)
- Custom organization roles (no REST write)
- Custom repository roles (no fine-grained permission documented)
- Agent secrets, Agent variables, Campaigns, Hosted runner custom images
- Issue fields, Issue types, Network configurations
- Organization announcement banners, Organization codespaces,
  Organization codespaces secrets, Organization codespaces settings
- Organization private registries, Personal access tokens, Personal
  access token requests
- every Copilot permission

Workflows is not probed on its own: every REST write it allows (contents,
git refs, releases) also needs Contents write, which is probed.

### The probes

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

### Exit codes and output

`setup`, `check` and `path` exit with 0 for OK (WARN lines allowed), 1
for FAIL and 2 for a usage error. `gh` exits with the exit code of gh,
or with 1 when it refuses to run gh.

The report lines of `setup` and `check` print no token: they show
lengths and sha256 comparisons only, and each passes a redaction. When
gh answers from the keyring with another token, `check` prints the first
12 hex digits of the sha256 of each token. The `gh` action passes on
what gh prints.

`GH_TOKEN`, `GITHUB_TOKEN`, `GH_ENTERPRISE_TOKEN` and
`GITHUB_ENTERPRISE_TOKEN` are stripped from every gh child.

### The keyring

gh may answer from the system keyring (Secret Service over the D-Bus
session bus) before the `hosts.yml` of a config dir. When the stored
token belongs to the same GitHub user as the keyring login of the
operator, a gh started with only `GH_CONFIG_DIR` set can then hand out
the write token of the operator.

The gh children that pkgmgr starts on an owner dir therefore get an
unreachable `DBUS_SESSION_BUS_ADDRESS` and no `DBUS_SESSION_BUS_PID`. The
gh children that read the operator's own login keep the real values.
`check` also runs gh in its own environment with only `GH_CONFIG_DIR` set,
and fails when the answer differs from `hosts.yml`.

There are two remedies. One is to set this variable for every gh that
uses an owner dir:

```bash
DBUS_SESSION_BUS_ADDRESS=unix:path=/nonexistent/pkgmgr-github-readonly-no-keyring
```

The other is to log the gh of the operator in again with
`--insecure-storage`, so that the keyring holds no github.com entry.

## rotate

`pkgmgr credentials rotate` walks the operator through replacing a
credential, one step at a time. It says what happens, prints the exact
URL of every browser step and offers to open it with `xdg-open`, waits
for a confirmation, verifies the result, and ends with done or with how
to undo.

```bash
pkgmgr credentials rotate list
pkgmgr credentials rotate start ssh
pkgmgr credentials rotate verify ssh
pkgmgr credentials rotate complete ssh
```

| Command | Does |
| --- | --- |
| `rotate list [--json]` | every credential with its last rotation and pending state |
| `rotate start <name> [target] [options]` | issues the new credential and verifies it |
| `rotate verify <name> [target]` | checks the new credential |
| `rotate complete <name> [target] [--force]` | after the grace window, revokes the old credential and records the rotation |

The grace window is set with `--grace-hours` at `start`; the default is
24 hours.

For most credentials `start` keeps the old one usable until `complete`
revokes it. Two are different: `gh-cli` and `provider-token` end the old
value already at `start`, and their `complete` only checks or asks for a
confirmation.

`verify` checks as far as the provider allows. For `pypi` it checks only
that the keyring holds the new value, because PyPI offers no token check.
For `llm` it checks the keyring value and the update time of the GitHub
secret, and it tries an `openai` or `anthropic` key on the provider's list
of models. For `github-secret` it checks the update time. For `pypi`,
`github-secret` and `llm openrouter` the output says that the value is
stored, but that nothing tried it.

`verify` changes no credential, but it saves its result in the rotation
state. `complete` needs a passed check, and a failed check withdraws an
earlier pass.

`complete` prints the name `<NAME>_LAST_ROTATED` with the date, with the
target in the name where one exists, such as `LLM_OPENAI_LAST_ROTATED`.
The state file stores the date as `last_rotated`.

### Credentials

| Name | Target | Rotation |
| --- | --- | --- |
| `gh-cli` | | Revoke the GitHub CLI app (ends every gh token), `gh auth login --web`, sweep `.env` and `custom.env` under `--root` for `gho_` tokens and rewrite them on confirmation |
| `github-secret` | `NAME` | New value from a hidden prompt, `gh secret set` through stdin in every `--repo`, checked by its updated time; `BOT_APP_CLIENT_ID` and `BOT_APP_PRIVATE_KEY` rotate a GitHub App key (`--app-url`) |
| `pypi` | | Project-scoped token into the keyring entry `pkgmgr publish` reads |
| `llm` | `openai`, `anthropic`, `openrouter` | Keyring, `API_<PROVIDER>_KEY` secret in every `--repo`, env files under `--root` by key name; `openai` and `anthropic` keys are tried on the provider's list of models |
| `ssh` | | `ssh-keygen` to `--key-path`, `gh ssh-key add`, `ssh -T git@github.com`; complete deletes the GitHub key matching `--old-key` and ends only when GitHub no longer has it |
| `gpg` | | `gpg --quick-gen-key`, `gh gpg-key add`, `user.signingkey`, a signed throwaway commit; complete revokes the old key and deletes it from GitHub if it is there |
| `docker` | `docker.io`, `ghcr.io` | `docker login --password-stdin` |
| `claude` | | Logout and login of Claude Code; complete ends old sessions |
| `pkgmgr-token` | | GitHub token in pkgmgr's keyring, checked with `gh api user` |
| `provider-token` | `TELEGRAM_BOT_TOKEN`, `HETZNER_ROBOT_USER`, `HETZNER_ROBOT_PASSWORD` | BotFather `/revoke` or a Robot webservice password change, the new value replaced in place under `--key` (default: the name) in the YAML `--inventory-file`, checked with Telegram `getMe` or a Robot webservice call |

### How values are handled

A value never travels in an argument, a log line or the state file. It
comes from a hidden prompt or from the tool that creates it. It reaches
other tools through stdin or the environment of a child. The Telegram
`getMe` URL, which carries the token by design, is requested in-process
and never printed.

A value shows only as an `hmac-sha256:` digest prefix, keyed with a
random key per installation (`digest.key` beside the state file, mode
0600). So a digest gives no dictionary attack on a password the operator
chose.

Keyring credentials keep the old value in a `_previous` entry until
`complete`. `start` refuses a pasted value that is stored already.

A `start --force` over a pending rotation keeps the original old value
and the old key ids. For `gpg` it first deletes the new key of the
abandoned start from GitHub. The local secret key of that start stays in
the keyring for the operator to remove. For `ssh` it prints how to remove
the key of the abandoned start.

Env sweeps read every `.env` and `custom.env` below `--root`, a link to
such a file as the file it leads to. They do not look into `.git`,
`node_modules`, `.venv` and `__pycache__`, so check those yourself. They
rewrite only lines that carry the old value and leave other values and the
line endings alone.

`complete` refuses a rotation that never passed `verify`. It also stops
while a line still carries the old value, or while a file or directory
under `--root` cannot be read. `--force` skips these checks and the grace
window.

The state lives in `$XDG_STATE_HOME/pkgmgr/credentials.json` (default
`~/.local/state`, mode 0600). It holds names, timestamps, digests and
references that are no secrets, such as key ids.

Steps that need a terminal (`gh auth login`, `ssh-keygen`, `gpg`) refuse
to run without one.
