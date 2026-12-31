# publish

`pkgmgr publish` uploads the version tagged on HEAD to PyPI.

```bash
pkgmgr publish --preview
pkgmgr publish mytool
pkgmgr publish mytool --release v1.2.3
PKGMGR_PYPI_TOKEN=... pkgmgr publish mytool --non-interactive
```

A repository is published when both hold:

- its `MIRRORS` file names a project page on `pypi.org` or
  `test.pypi.org`. A mirror in the config alone does not count.
- HEAD carries a version tag such as `v1.2.3`

With several version tags on HEAD the highest one counts. `--release` names
another one of them, and a repository whose HEAD does not have it fails.

Otherwise the repository is skipped with a note. A `MIRRORS` file that names
several PyPI projects is an error.

With `--all` or a filter you have not named the repository yourself. pkgmgr then
asks before it builds one whose PyPI project your own config does not name, and
leaves it out without a yes. `pkgmgr mirror merge file config <repository>` takes
the project into the config.

pkgmgr builds the tagged commit in a fresh copy with `python -m build`. So a
changed, untracked or ignored file of your working copy never gets into the
package, unless the build itself fetches it. A symbolic link that leads out of the
repository stops it. It uploads with `twine`, and only packages of the project that
`MIRRORS` names and of the version of the tag. Both tools must be installed.

PyPI never lets a version be uploaded twice, so an upload cannot be undone.
`--preview` prints what would be built and uploaded. When an upload breaks off
after PyPI has taken one of the files, PyPI refuses that file at the next try.
Release the next version then.

A failure stops only its own repository. pkgmgr then exits 1, as it does when
a repository you named is not cloned. With several repositories it ends with the
one command that publishes the missing ones.

## The token

The API token comes from an environment variable or from the keyring. Without
one pkgmgr asks for it and stores the answer in the keyring.

| Host | Variables, the first one set counts |
| --- | --- |
| `pypi.org` | `PKGMGR_PYPI_TOKEN_PYPI_ORG`, `PKGMGR_PYPI_TOKEN` |
| `test.pypi.org` | `PKGMGR_PYPI_TOKEN_TEST_PYPI_ORG` |

`--non-interactive` never asks. It fails when the environment and the
keyring hold no token. Use it in CI.

[`pkgmgr release`](release.md) runs `publish` after the push.
