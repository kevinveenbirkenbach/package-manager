# repo

`pkgmgr repo configure` compares the GitHub settings of a repository with
the file `.github/repository.yml` in its working copy, or writes what
differs. So settings are reviewed like code, and a change somebody made by
hand is found.

```bash
pkgmgr repo configure . --check
pkgmgr repo configure . --dry-run
pkgmgr repo configure . --apply
pkgmgr repo configure . --apply --rotate DEPLOY_TOKEN
```

`DIRECTORY` is the working copy that holds the file. Its remote `origin`
names the GitHub repository. Every call uses the `gh` CLI and its login.

One of the three modes is required. Only `--apply` writes.

| Mode | Does |
| --- | --- |
| `--check` | names every setting that differs and changes nothing |
| `--dry-run` | prints the file merged over its profiles, then one comment line per write that `--apply` would make |
| `--apply` | writes every setting that differs and every missing secret; archiving goes last |

## The file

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

The sections are `repository`, `branches`, `environments`, `labels`,
`actions`, `security`, `secrets`, `variables` and `apps`.

`extends` takes profiles that ship with pkgmgr. What the file says wins
over them, key by key.

| Profile | Sets |
| --- | --- |
| `scorecard` | protection of the default branch: checks on an up-to-date branch, one approving review, no force push, also for administrators |
| `automerge-ci` | auto-merge with protected checks, the environment `updater` with the key of your merge App, and the workflow `automerge.yml` for `pull_request_target` |

With `automerge-ci`, name your own merge App under `apps`, as in the
address `github.com/apps/NAME`. In a profile, `default: true` stands for
the default branch. It is the same branch as the one the file names.
`--dry-run` prints both entries, and `--apply` joins them and writes the
branch once.

Only what the file names changes:

- Lists such as topics, required checks, reviewers, users and teams are a
  minimum. pkgmgr adds to them and never removes.
- `null` turns a protection rule off. `{}` turns a dismissal restriction or
  a bypass list off.

## Where secrets come from

The file never holds the value of a secret, only its `source`:

| Source | Reads |
| --- | --- |
| `prompt` | a hidden prompt on the terminal |
| `stdin` | standard input; only one secret per run can |
| `file` | the file at `path`; without a `path` it asks for one |
| `pass` | the first line of the `pass` entry `entry`; all of it with `multiline: true` |

A `path` or an `entry` in the file is read only when your own pkgmgr config
allows it. So a repository that you cloned cannot upload your keys:

```yaml
repo_configure:
  secret_sources:
    OWNER/NAME:
      id: 123456789
      files: [~/keys]
      pass: [bots/]
```

`id` is the number of the repository on GitHub:
`gh api repos/OWNER/NAME --jq .id`. A repository that was created again
under the same name has another number and gets nothing.

`files` and `pass` directly below `secret_sources` count for every
repository.

## Sending secrets again

A secret that exists on GitHub is not sent again by itself, because
GitHub does not show its value. Two options send it again, read anew from
its source:

- `--rotate SECRET`, repeatable. `NAME` means the secret in every scope,
  `ENV:NAME` the one in the environment `ENV`, `:NAME` the one in the
  repository scope.
- `--rotate-all` for every declared secret.

Both need `--dry-run` or `--apply`. `--check` refuses them.

## What stays to do by hand

GitHub has no API for the access of an App or for the policies below
`actions`. `--apply` prints each of them last, unless pkgmgr can see that it
is in place, with what to set and the address of its settings page.

- `guided`: pkgmgr can see that the App has no access yet.
- `check by hand`: pkgmgr cannot see it. This holds for every policy, and
  for an App when the `gh` login may not list where Apps are installed.

`--apply` also lists as skipped what it could not write: parts your login
may not read, and missing variables that declare no value. Archiving waits
until there are none.

## Exit codes

| Exit code | Meaning |
| --- | --- |
| 0 | in sync, applied, or the directory has no `.github/repository.yml` |
| 1 | `--check` found a difference, or `--apply` knows of a declared App without access |
| 2 | the file is invalid, GitHub cannot be read or refused, `--check` could not see a declared setting, or a usage error |
