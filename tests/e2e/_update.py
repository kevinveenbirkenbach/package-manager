import os
import tempfile
from pathlib import Path

from tests.e2e._nix_profile import (
    nix_profile_list_debug,
    pkgmgr_help_debug,
    remove_pkgmgr_from_nix_profile,
)
from tests.e2e._util import run

SAFE_DIRECTORIES = (
    "[safe]\n\tdirectory = /src\n\tdirectory = /src/.git\n\tdirectory = *\n"
)


NIX_RUN = ("nix", "run", ".#pkgmgr", "--")
INSTALLED = ("pkgmgr",)


def run_update(programs: list[tuple[str, ...]], *args: str) -> None:
    """
    Args:
        programs: the pkgmgr commands to update with, one after the other. The
            first one runs in an empty HOME, so that every repository is cloned
            and installed from scratch; the next ones find what it left there.
        args: arguments of `update` beside the shallow clone.

    Raises:
        AssertionError: an update failed, or `version` does not read the
            installed pkgmgr from the Nix profile after it.
    """
    nix_profile_list_debug("BEFORE CLEANUP")
    remove_pkgmgr_from_nix_profile()
    nix_profile_list_debug("AFTER CLEANUP")

    with tempfile.TemporaryDirectory(prefix="pkgmgr-update-") as home:
        gitconfig = Path(home) / ".gitconfig"
        gitconfig.write_text(SAFE_DIRECTORIES)
        env = os.environ | {
            "HOME": home,
            "GIT_CONFIG_GLOBAL": str(gitconfig),
            "PATH": f"/nix/var/nix/profiles/default/bin:{os.environ.get('PATH', '')}",
        }
        options = ["--clone-mode", "shallow", "--no-verification"]
        try:
            for program in programs:
                run([*program, "update", *args, *options], env=env)
                version = run([*program, "version", "pkgmgr"], env=env)
                if "(match: package-manager)" not in version:
                    raise AssertionError("pkgmgr is not in the Nix profile")
        except AssertionError:
            nix_profile_list_debug("ON FAILURE")
            raise
        pkgmgr_help_debug()
