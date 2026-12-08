---
name: kvb-pkgmgr-workspace
description: >
  Give Claude in Code OSS write access to a repository via pkgmgr workspace:
  workspace folder, additionalDirectories, restart check.
---

Claude Code in Code OSS writes only to the folders of the open workspace,
read once when a session starts, and to the
`permissions.additionalDirectories` of `~/.claude/settings.json`, which a
running session reloads at once. `pkgmgr workspace` adds a directory to both
and checks the result deterministically. `<target>` is an absolute directory
or a repository identifier; without one, the repository of the current
directory:

```bash
pkgmgr workspace locate [--folder <target>] [--root <dir>]
pkgmgr workspace add [<target>] --workspace <file> [--agent claude] [--settings <file>] [--dry-run]
pkgmgr workspace check [<target>] [--workspace <file>] [--agent claude] [--settings <file>]
pkgmgr workspace open [<identifier> ...]
```

## Step 1: the workspace file

`pkgmgr workspace locate --folder <current project root>` lists the
workspace files under `directories.workspaces` (default `~/Workspaces`) that
already hold the current project. Pass the path as the editor opened it:
through a linked folder, `../` entries mean what the editor reads. More than
one: `AskUserQuestion` which one is open; none: ask for the file.

## Step 2: add

`pkgmgr workspace add <target> --workspace <file> --agent claude --dry-run`
shows what changes. Both files lie outside the sandbox and stay the
operator's, so the add itself goes to the `kvb-org-operator` skill as an
operator row with the same command without `--dry-run`. A repository not
cloned yet gets its clone row first; `add` refuses a directory that does not
exist.

## Step 3: restart check

After the row ran, `pkgmgr workspace check <target> --workspace <file> --agent claude`:

| Last line | Meaning | Next |
| --- | --- | --- |
| `writable: yes` | the session writes there | done |
| `restart: needed` | in the settings file, yet the session did not reload it | the operator restarts the session (`claude --resume <session id>` or reload the Code OSS window) |
| `restart: not enough, add it first` | not in the settings file; the workspace file alone takes a restart | back to step 2 |
