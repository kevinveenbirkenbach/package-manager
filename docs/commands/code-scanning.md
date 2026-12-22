# code-scanning

`pkgmgr code-scanning` downloads the code scanning alerts of a GitHub
repository into a directory.

```bash
pkgmgr code-scanning
pkgmgr code-scanning --repo alice/mytool --state open
```

It fetches every alert with its analysis metadata through the `gh` CLI and
writes them, with a readable summary, into a directory with a timestamp.
It needs `gh` with a login that may read the alerts. On GitHub it only
reads.

| Option | Meaning |
| --- | --- |
| `--repo OWNER/REPO` | the repository to read; default: the GitHub repository of the current directory, as `gh` resolves it |
| `--output DIR`, `-o DIR` | where to write; default `/tmp/<repo>/code-scanner/<YYYYMMDDHHMMSS>` |
| `--state STATE` | only alerts in the state `open`, `closed`, `dismissed` or `fixed`; default: every state |

Alerts can describe open security holes. Keep the output directory out of
any repository.
