# review

`pkgmgr review` writes one HTML page that shows the changes of the current
working copy, for reading in a browser.

```bash
pkgmgr review --out /tmp/review.html --max-file-lines 400
pkgmgr review --out /tmp/review.html --max-file-lines 400 --base origin/main
```

The page shows the staged, unstaged and untracked changes. It is
self-contained, and pkgmgr prints its `file://` URL. The working copy is
only read.

Run it inside the working copy. It takes no identifier.

| Option | Meaning |
| --- | --- |
| `--out FILE` | where the page is written; parent directories are created. Required |
| `--max-file-lines N` | show at most N diff lines per file and summarise the rest. Required |
| `--base REF` | add a section with the commits of `REF..HEAD`; REF is a local or remote-tracking branch, no tag and no commit |
| `--note FILE` | show the file as it is in a panel at the top; repeatable |
