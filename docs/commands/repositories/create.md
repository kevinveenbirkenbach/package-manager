# create

`pkgmgr create` makes a new repository from the template and adds it to
the user config.

```bash
pkgmgr create github.com/alice/mytool --preview
pkgmgr create github.com/alice/mytool
pkgmgr create git@github.com:alice/mytool.git --remote
```

The identifier names the new repository as
`provider/account/repository`, `provider:port/account/repository` or a git
URL. The repository name takes lowercase letters, digits, `_` and `-`. One with
a port needs its config entry first, because the directory leaves the port
out.

`create` works under
`<directories.repositories>/<provider>/<account>/<repository>` and does
these steps:

1. Add the entry to the user config.
2. Render the default template into the directory.
3. Run `git init` with the branch `main` and make the first commit.
4. Write a `MIRRORS` file and set the remote `origin`.

A target directory that already holds files is refused, and so is one that
belongs to another user of the computer. An interrupted create is resumed when
the same command runs again. With `--remote` nothing is pushed when you refuse
the question about the server or the repository cannot be made there.

The author in `pyproject.toml` and `README.md` is the `user.name` and
`user.email` of your own git config, not that of the folder you are in.

The `MIRRORS` file holds two lines: the URL of the repository and
`https://pypi.org/project/<repository>/`. Because of the second line,
`pkgmgr release` later tries to upload the project to PyPI. Remove that
line when the project does not belong on PyPI, or release with
`--no-publish`.

| Option | Meaning |
| --- | --- |
| `--remote` | also create the repository at the provider through its API, private unless the config entry says otherwise, and push `main` to origin |
| `--preview` | dry run: print every step, write no file, connect to nothing and need no token |

An identifier in the wrong form is reported on stderr with exit code 1.
Other identifiers on the same command line are still created.
