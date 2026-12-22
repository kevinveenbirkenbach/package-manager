# repo

`pkgmgr repo configure` compares the declared GitHub settings of a
repository with GitHub, or writes them.

```bash
pkgmgr repo configure . --check
pkgmgr repo configure . --dry-run
pkgmgr repo configure . --apply
pkgmgr repo configure . --apply --rotate DEPLOY_TOKEN
```

A repository can declare its GitHub settings, secrets and variables in
`.github/repository.yml`. `DIRECTORY` is the working copy that holds the
file. Its remote `origin` names the GitHub repository. The command uses
the `gh` CLI and its login.

One of the three modes is required. Only `--apply` writes.

| Mode | Does |
| --- | --- |
| `--check` | compares the declaration with GitHub; exits 1 on drift |
| `--dry-run` | prints the declaration merged over its profiles, then one comment line per write that `--apply` would make |
| `--apply` | writes every drifted setting and every missing secret to GitHub; archiving goes last |

`--apply` lists as skipped: parts the token cannot read, missing
variables that declare no value, actions policies and apps. Archiving
waits for all of them except actions policies and apps.

## Sending secrets again

A secret that exists on GitHub is not sent again by itself, because
GitHub does not show its value. Two options send it again, read anew from
its source:

- `--rotate SECRET`, repeatable. `NAME` means the secret in every scope,
  `ENV:NAME` the one in the environment `ENV`, `:NAME` the one in the
  repository scope.
- `--rotate-all` for every declared secret.

Both need `--dry-run` or `--apply`. `--check` refuses them.

## Exit codes

| Exit code | Meaning |
| --- | --- |
| 0 | in sync, applied, or the directory has no `.github/repository.yml` |
| 1 | `--check` found drift, or `--apply` left steps that must be set by hand |
| 2 | the declaration or GitHub refused, or a usage error |
