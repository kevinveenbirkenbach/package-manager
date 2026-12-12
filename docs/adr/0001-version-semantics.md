# 0001 - Version semantics

- Status: accepted
- Date: 2026-12-10
- Deciders: Kevin Veen-Birkenbach

## Context

*pkgmgr version* answered two questions at once:

1. Which version does this repository have? Inside a repository, or with an
   identifier, it prints the repository report: latest SemVer tag, the
   versions in the packaging files and the installed Python and Nix versions.
2. Which pkgmgr runs here, and what can it do? Outside a repository, 2.7.0
   prints the running pkgmgr's bare version, and *version --json* prints
   `{"version": ..., "features": [...]}`.

Release tooling read the second meaning from the text of the first: the
release cut parsed the *Installed (Python env)* and *Installed (Nix
profile)* lines that *pkgmgr version* printed outside a repository. When
2.7.0 changed that output, every release cut refused to run.

## Decision

1. *pkgmgr version* is about a repository only: the one the current
   directory lies in, or the ones named by identifier. Outside a repository
   and without an identifier it exits 2 with a hint to *pkgmgr --version*.
2. The running pkgmgr's own version is the global flag *pkgmgr --version*.
   It reads no configuration, so it works where the configuration cannot be
   read.
3. *pkgmgr --version --json* prints `{"version": ..., "features": [...]}`.
   That is the only interface for scripts. A feature names a capability a
   caller relies on, such as *release-cwd* or *expect-tree*.
4. Callers check features, not version numbers, and they probe the exact
   binary they are about to run.

The change ships as expand and contract:

1. **Expand, 2.8.0 (minor)**: add *--version* and *--version --json*;
   nothing else changes.
2. **Migrate, no release**: callers such as the release cut switch to
   *--version --json*.
3. **Contract, 3.0.0 (major)**: *pkgmgr version* outside a repository
   exits 2, and *version --json* is removed.

## Alternatives

- **Restore the old block outside a repository**: rejected. It keeps a
  report's text as an interface, which is what broke.
- **Parse the bare version line**: rejected. The line names one install
  only, and it is still report text, not a contract.
- **A *pkgmgr self* command group** (*self version*, *self installs*, *self
  features*): rejected for now. It separates the questions as well, but with
  more surface than one flag; it stays open if more self-inspection arrives.

## Consequences

- Scripts get one stable, machine-readable probe that also works with an
  unreadable configuration.
- A new capability that callers rely on adds a feature name in the same
  change.
- 3.0.0 breaks anyone who runs *pkgmgr version* outside a repository to see
  pkgmgr's own version; its upgrade note points to *pkgmgr --version*.
