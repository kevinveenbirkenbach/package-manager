# version

`pkgmgr version` prints the versions of each selected repository. It only
reads.

```bash
pkgmgr version
pkgmgr version mytool
pkgmgr version --all
```

For each repository it prints:

- the latest version tag in git
- the version installed in the Python environment and in the Nix profile
- the version in `pyproject.toml`, `flake.nix`, `PKGBUILD`,
  `debian/changelog`, the RPM spec and the Ansible Galaxy metadata

It warns when the tag and `pyproject.toml` differ.

Without a selection and outside every managed repository, it prints only
the version of pkgmgr itself, as `pkgmgr --version` does. An identifier or
filter that matches nothing is an error with exit code 1.

`--json` prints the version of pkgmgr itself as
`{"version": ..., "features": [...]}` and ignores the selection. See
[ADR 0001](../adr/0001-version-semantics.md) for the difference between
`pkgmgr --version` and `pkgmgr version`.
