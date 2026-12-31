# Packages of the tests without a container

[test-host.sh](../test-host.sh) and the jobs *test-python* install only what these
files name. Each package is fixed by its hash, with all that it pulls in.
Dependabot renews both files every week.

| File | Holds | Written by |
| --- | --- | --- |
| *requirements.in* | the Python packages that the tests need | hand |
| *requirements.txt* | their versions and hashes | the command below |
| *package.json* | the Markdown linter that the tests start | hand |
| *package-lock.json* | its version, its packages and their hashes | the command below |

The hashes fit Python 3.11 to 3.15 on Linux, x86_64 and arm64. Run these in this
folder after you changed a file that is written by hand, or for a newer Python:

```bash
uv pip compile --universal --python-version 3.11 --generate-hashes \
  requirements.in --output-file requirements.txt
npm install --package-lock-only --ignore-scripts
```

Add `--upgrade` to the first one to get newer versions.

The *overrides* in *package.json* give two packages newer ones than they ask for.
They name the versions of these two, so each ends when its package gets a new
version; look then whether it still needs one.

A package that `pyproject.toml` needs belongs into *requirements.in* too. The run
stops when one is missing.
