# changelog

`pkgmgr changelog` prints the commits of a range from the git history,
without merge commits. It reads git and never touches `CHANGELOG.md`. A
directory whose tags git cannot read does not stop the others; pkgmgr then
exits 1.

```bash
pkgmgr changelog
pkgmgr changelog v1.2.3
pkgmgr changelog v1.2.3..HEAD
pkgmgr changelog "" mytool
pkgmgr changelog --all
```

## The range

The default range is the last release: from the version tag before the
latest to the latest. Commits after the latest tag are not shown. Ask for
them with a range that ends at `HEAD`.

| Range | Prints |
| --- | --- |
| none or `""` | the commits between the last two version tags |
| `v1.2.3` | the commits from the version tag before `v1.2.3` up to `v1.2.3` |
| `FROM..TO` | the commits between any two git refs |
| another word | the whole history |

## Naming a repository

The first word after `changelog` is always the range. So
`pkgmgr changelog mytool` reads `mytool` as a range and prints the whole
history of the current repository.

To name a repository, give a range first. An empty one, `""`, stands for
the default.
