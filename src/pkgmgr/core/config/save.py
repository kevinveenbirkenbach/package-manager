import os
from contextlib import AbstractContextManager
from pathlib import Path

import yaml

from pkgmgr.core.config.load import reject_unusable_config_dir
from pkgmgr.core.lock import locked, write_atomic


def _target(path: str) -> str:
    """
    Args:
        path: the user config path, ~ is expanded.

    Returns:
        Its real path, whose missing folders lock and save may create.

    Raises:
        FileNotFoundError, NotADirectoryError, PermissionError: As
            reject_unusable_config_dir raises them, before realpath would
            follow a dangling config dir link to a folder that then gets
            created.
    """
    expanded = os.path.expanduser(path)
    reject_unusable_config_dir(Path(expanded).parent)
    return os.path.realpath(expanded)


def user_config_lock(USER_CONFIG_PATH: str) -> AbstractContextManager[None]:
    """
    Args:
        USER_CONFIG_PATH: the user config, also through a symlink.

    Returns:
        The exclusive lock to hold from loading the config to saving it, so
        concurrent pkgmgr runs never drop each other's changes.
    """
    return locked(_target(USER_CONFIG_PATH))


def save_user_config(user_config, USER_CONFIG_PATH: str):
    """
    Args:
        user_config: the complete user configuration, written in its own order,
            because the first mirror of a repository is its primary one.
        USER_CONFIG_PATH: the file replaced atomically; a symlink keeps
            pointing at its replaced target.
    """
    write_atomic(_target(USER_CONFIG_PATH), yaml.dump(user_config, sort_keys=False))
    print(f"User configuration updated in {USER_CONFIG_PATH}.")
