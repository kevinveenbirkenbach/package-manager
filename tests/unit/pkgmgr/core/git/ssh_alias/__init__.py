from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from pkgmgr.core.git.ssh_host import host_behind


def with_ssh_alias(case: unittest.TestCase) -> None:
    """
    Args:
        case: the test in which github-work is an ssh alias for GitHub, as an ssh
            says that answers only -G and connects to nothing.
    """
    path = os.pathsep.join((str(Path(__file__).parent), os.environ["PATH"]))
    changed = patch.dict(os.environ, PATH=path)
    changed.start()
    host_behind.cache_clear()
    case.addCleanup(host_behind.cache_clear)
    case.addCleanup(changed.stop)
