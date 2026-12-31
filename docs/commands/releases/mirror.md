# mirror

A repository has mirrors: named URLs it is pushed to or published at.

The mirrors come from two places: the `mirrors` key of the config entry
of the repository, and the `MIRRORS` file in its directory. A git URL
becomes the remote `origin` and its push URLs. Another URL, such as a PyPI
project page, tells [publish](publish.md) where to upload.

The `MIRRORS` file holds one mirror per line, as `NAME URL` or only `URL`. A
line that starts with `#` is a comment. Every name may appear once.

| Subcommand | Does | Dry run |
| --- | --- | --- |
| `list` | prints the mirrors | reads only |
| `diff` | prints how the config and the `MIRRORS` file differ | reads only |
| `check` | tests with `git ls-remote` whether each git mirror answers | `--preview` connects to none |
| `merge` | copies the mirrors of the config into the file, or the other way | `--preview` |
| `setup` | sets `origin` and its push URLs in each working copy | `--preview` |
| `provision` | creates missing repositories at the git mirrors | `--preview` |
| `visibility` | makes every git mirror private or public | `--preview` |

A failure does not stop the other mirrors and repositories. pkgmgr then exits
1.

## Addresses that only the file names

Everybody who can change a repository can change its `MIRRORS` file. So
`check`, `setup`, `provision` and `visibility` ask before they use an address
that only the file names, or that replaces a mirror of your config. Without a
yes they do not use it and exit 1.

pkgmgr hides the login in an address it prints. Of one with `?` or `#` before the
`@` it shows only `https://***`. Git takes the part before that character as the
server, so the rest would name a wrong one.

`pkgmgr mirror merge file config mytool` takes the addresses of the file into
your own config. After that the question is gone. Neither the question nor the
merge accepts an address that does not show where it leads, unless your config
has it already, under this or another name.

## list, diff, check

```bash
pkgmgr mirror list
pkgmgr mirror list --all --source file
pkgmgr mirror check mytool
```

`list --source` is `config`, `file`, or `all` (default), which prints both
and the resolved result.

`check` needs network access and, for private mirrors, your git
credentials. It prints OK or WARN with the reason for each mirror, and exits 1
when one does not answer.

## merge

```bash
pkgmgr mirror merge config file --all --preview
pkgmgr mirror merge file config mytool
```

`merge SOURCE TARGET` writes the mirrors of the source into the target.
Mirrors that only the target has are kept. For a name both have, the
source wins. One exception: a line of the file that is no git address never
replaces a git mirror of the config.

With the target `file`, the `MIRRORS` file of each repository is
rewritten as `NAME URL` lines. Its comments are lost, and a line without a
name gets the host as its name. A repository that is not cloned gets none.
With the target `config`, the user config is rewritten, or the file given
with `--config-path`. A target that already has every mirror is not written.

## setup

```bash
pkgmgr mirror setup --preview
pkgmgr mirror setup --all
```

`setup` changes the git config of each selected working copy. `origin`
gets the primary git mirror as URL and every git mirror as push URL, so
one push reaches all of them. It contacts no remote.

The primary mirror is the one named `origin`, else the first of the file, else
the first of the config. Without any git mirror it is the SSH address
`git@<provider>:<account>/<repository>.git` of the config entry. `setup` then
sets `origin` to that address, and `check`, `provision` and `visibility` use
it too.

`origin` then pushes to these mirrors and to nothing else. A push address you
added by hand goes. The output names every address that comes and goes.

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

`provision` and `visibility` take only an address of one owner and one
repository, such as `https://git.example.org/me/tool.git`, and name host, owner
and repository in what they print. A host with other letters than a to z needs
its `xn--` form.

## API tokens

`provision` and `visibility` need an API token for the provider. pkgmgr
reads it from a `PKGMGR_*_TOKEN` environment variable, from the `gh` CLI
or from the keyring. Otherwise it asks for it. See
[access tokens](../github/credentials.md#access-tokens).

With `--preview` both commands name the mirrors and connect to nothing. They
need no token.
