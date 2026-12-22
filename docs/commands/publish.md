# publish

`pkgmgr publish` uploads the version tagged on HEAD to PyPI.

```bash
pkgmgr publish --preview
pkgmgr publish mytool
PKGMGR_PYPI_TOKEN=... pkgmgr publish mytool --non-interactive
```

A repository is published when both hold:

- its `MIRRORS` file names a project page on `pypi.org` or
  `test.pypi.org`. A mirror in the config alone does not count.
- HEAD carries a version tag such as `v1.2.3`

Otherwise the repository is skipped with a note.

pkgmgr builds with `python -m build` and uploads with `twine`. Both must
be installed. PyPI never lets a version be uploaded twice, so an upload
cannot be undone. `--preview` prints what would be built and uploaded.

## The token

The API token comes from the environment variable `PKGMGR_PYPI_TOKEN` or
from the keyring. Without one pkgmgr asks for it and stores the answer in
the keyring.

`--non-interactive` never asks. It fails when the environment and the
keyring hold no token. Use it in CI.

[`pkgmgr release`](release.md) runs `publish` as its last step.
