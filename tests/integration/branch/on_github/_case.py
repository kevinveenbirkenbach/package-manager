from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

from tests.integration.release._case import ReleaseCase, git

SOURCES = Path(__file__).parents[2] / "release" / "sources"
SSH_TO_GITHUB = SOURCES / "ssh_to_github.sh"


class GithubCase(ReleaseCase):
    """
    Attributes:
        release: a release of `feat`, whose origin is me/canonical on GitHub.
    """

    def setUp(self) -> None:
        super().setUp()
        Path(self.root, "me").symlink_to(self.root)
        servers = patch.dict(os.environ, {"SERVERS": self.root})
        servers.start()
        self.addCleanup(servers.stop)
        git(self.repo, "config", "--global", "core.sshCommand", str(SSH_TO_GITHUB))
        git(self.repo, "config", "--unset-all", "remote.origin.pushurl")
        url = "git@github.com:me/canonical.git"
        git(self.repo, "config", "remote.origin.url", url)
        self.release = ("release", "patch", "-m", "Fix", "--force")
