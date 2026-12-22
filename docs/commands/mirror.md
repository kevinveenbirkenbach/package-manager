# mirror

A repository has mirrors: named URLs it is pushed to or published at.

The mirrors come from two places: the `mirrors` key of the config entry
of the repository, and the `MIRRORS` file in its directory. A git URL
becomes the remote `origin` and its push URLs. Another URL, such as a PyPI
project page, tells [publish](publish.md) where to upload.

| Subcommand | Does | Dry run |
| --- | --- | --- |
| `list` | prints the mirrors | reads only |
| `diff` | prints how the config and the `MIRRORS` file differ | reads only |
| `check` | tests with `git ls-remote` whether each git mirror answers | reads only |
| `merge` | copies the mirrors of the config into the file, or the other way | `--preview` |
| `setup` | sets `origin` and its push URLs in each working copy | `--preview` |
| `provision` | creates missing repositories at the git mirrors | `--preview` |
| `visibility` | makes every git mirror private or public | `--preview` |

## list, diff, check

```bash
pkgmgr mirror list
pkgmgr mirror list --all --source file
pkgmgr mirror check mytool
```

`list --source` is `config`, `file`, or `all` (default), which prints both
and the resolved result.

`check` needs network access and, for private mirrors, your git
credentials. It prints OK or WARN with the reason for each mirror.

## merge

```bash
pkgmgr mirror merge config file --all --preview
pkgmgr mirror merge file config mytool
```

`merge SOURCE TARGET` writes the mirrors of the source into the target.
Mirrors that only the target has are kept. For a name both have, the
source wins.

With the target `file`, the `MIRRORS` file of each repository is
rewritten. With the target `config`, the user config is rewritten, or the
file given with `--config-path`.

## setup

```bash
pkgmgr mirror setup --preview
pkgmgr mirror setup --all
```

`setup` changes the git config of each selected working copy. `origin`
gets the primary git mirror as URL and every git mirror as push URL, so
one push reaches all of them. It contacts no remote.

## provision

```bash
pkgmgr mirror provision mytool --preview
pkgmgr mirror provision mytool --public
```

For every git mirror, `provision` creates the remote repository when it
does not exist, and then tests that it answers. A new repository is
private unless its config entry sets `private: false`.

`--public` creates missing repositories as public and makes every git
mirror public, also one that exists and is private.

## visibility

```bash
pkgmgr mirror visibility private mytool --preview
pkgmgr mirror visibility public mytool
```

`visibility` sets the visibility of the remote repository behind every git
mirror. Making a repository public publishes its whole history.

## API tokens

`provision` and `visibility` need an API token for the provider. pkgmgr
reads it from a `PKGMGR_*_TOKEN` environment variable, from the `gh` CLI
or from the keyring. Otherwise it asks for it.

With `--preview` both commands list the mirrors and change nothing at the
provider. They do not print the API calls. They look up the token in the
same way as a real run, so a dry run in a terminal can ask for the token
and store it in the keyring.
