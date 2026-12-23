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

It warns when the tag and `pyproject.toml` differ. For a repository that is
not cloned it prints only the installed versions. A directory whose tags git
cannot read does not stop the others; pkgmgr then exits 1.

Without a selection and outside every managed repository, it prints only
the version of pkgmgr itself, as `pkgmgr --version` does. A name that is not
one repository of the config exits 2, a filter that matches nothing exits 1.

`--json` prints the version of pkgmgr itself as
`{"version": ..., "features": [...]}`, whatever is selected. See
[ADR 0001](../../adr/0001-version-semantics.md) for the difference between
`pkgmgr --version` and `pkgmgr version`.
