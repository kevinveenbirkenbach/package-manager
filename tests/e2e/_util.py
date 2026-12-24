import subprocess
from pathlib import Path

PROJECT_ROOT = str(Path(__file__).resolve().parents[2])
INSTALL = [
    "install",
    "pkgmgr",
    "--update",
    "--clone-mode",
    "shallow",
    "--no-verification",
]


def run(cmd, *, cwd=None, env=None) -> str:
    proc = subprocess.run(
        cmd,
        cwd=cwd,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )

    print("----- BEGIN COMMAND -----")
    print(cmd if isinstance(cmd, str) else " ".join(cmd))
    print("----- OUTPUT -----")
    print(proc.stdout.rstrip())
    print("----- END COMMAND -----")

    if proc.returncode != 0:
        raise AssertionError(proc.stdout)

    return proc.stdout
