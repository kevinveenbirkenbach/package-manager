# code-scanning

`pkgmgr code-scanning` downloads the code scanning alerts of a GitHub
repository into a directory.

```bash
pkgmgr code-scanning
pkgmgr code-scanning --repo alice/mytool --state open
```

It needs the `gh` CLI with a login that may read the alerts. On GitHub it
only reads. It writes three files:

| File | Holds |
| --- | --- |
| `alerts.json` | every alert as GitHub returns it |
| `summary.md` | the alerts to read, counted by severity, state and rule |
| `analyses.json` | the metadata of the analyses that found them |

| Option | Meaning |
| --- | --- |
| `--repo OWNER/REPO` | the repository to read; default: the GitHub repository of the current directory, as `gh` resolves it |
| `--output DIR`, `-o DIR` | where to write; default a new `/tmp/<repo>-code-scanner-<YYYYMMDDHHMMSS>-<random>`, in the directory that `TMPDIR` names if it is set |
| `--state STATE` | only alerts in the state `open`, `closed`, `dismissed` or `fixed`; default: every state |

It exits 1 when the alerts or the analyses cannot be read. When only the
analyses fail, the alerts stay in the directory and the error names it.

Alerts can describe open security holes. Each file it writes can be read only by
you, and so can the default directory, even when `--output` names a directory
others can write to. Keep the output directory out of any repository.
