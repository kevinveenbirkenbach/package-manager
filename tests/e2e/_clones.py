import os
import subprocess
import sys
import time
from functools import cache

from pkgmgr.core.config.load import load_config
from pkgmgr.core.repository.dir import resolve_repo_dir
from tests.e2e._nix_profile import nix_profile_list_debug
from tests.e2e._util import PROJECT_ROOT

CONFIG_PATH = os.path.join(PROJECT_ROOT, "config", "config.yaml")


@cache
def _clone_all() -> int:
    started = time.monotonic()
    clone = [sys.executable, "-m", "pkgmgr", "clone", "--all"]
    options = ["--clone-mode", "https", "--no-verification"]
    code = subprocess.run([*clone, *options], check=False).returncode
    print(f"[TEST] cloned all repositories in {time.monotonic() - started:.1f} s")
    return code


def clone_all_once() -> None:
    """
    Raises:
        AssertionError: cloning all repositories failed. That runs once for all
            tests of a job that read the clones, so it fails each of them.
    """
    code = _clone_all()
    if code != 0:
        nix_profile_list_debug("ON FAILURE")
        raise AssertionError(f"pkgmgr clone --all failed with exit code {code}")


def cloned_pkgmgr_repo_dir() -> str:
    """
    Returns:
        The directory of the package-manager clone, after every repository is
        cloned.
    """
    clone_all_once()
    config = load_config(CONFIG_PATH)
    base = os.path.expanduser(config["directories"]["repositories"])
    name = "package-manager"
    repo = next(r for r in config["repositories"] if r.get("repository") == name)
    return resolve_repo_dir(base, repo)
