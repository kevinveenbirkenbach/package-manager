from __future__ import annotations

from ..errors import GitRunError
from ..run import run


def get_config_values(key: str, *, cwd: str) -> list[str]:
    """
    Args:
        key: a config key, such as `remote.origin.pushurl`.
        cwd: any directory inside the repository.

    Returns:
        Each of its values as written, in config order, without the rewriting
        of `url.<base>.insteadOf`; empty when the key is not set.
    """
    try:
        values = run(["config", "-z", "--get-all", key], cwd=cwd, scan=True)
    except GitRunError:
        return []
    return values.split("\0")[:-1]
