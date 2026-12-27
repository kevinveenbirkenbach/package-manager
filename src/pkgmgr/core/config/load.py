# src/pkgmgr/core/config/load.py

"""
Load and merge pkgmgr configuration.

Layering rules:

1. Defaults / category files:
   - First load all *.yml/*.yaml (except config.yaml) from the user directory:
         ~/.config/pkgmgr/

   - If no matching files exist there, fall back to defaults shipped with pkgmgr:

         <pkg_root>/config

     During development (src-layout), we optionally also check:
         <repo_root>/config

     All *.yml/*.yaml files are loaded as layers.

   - The filename stem is used as category name and stored in repo["category_files"].

2. User config:
   - ~/.config/pkgmgr/config.yaml (or the provided path)
     is loaded and merged over defaults:
       - directories: dict deep-merge
       - repositories: per _merge_repo_lists (no deletions!)

3. Result:
   - A dict with at least:
       config["directories"]  (dict)
       config["repositories"] (list[dict])
"""

from __future__ import annotations

import os
import stat
from pathlib import Path
from typing import Any

import yaml

Repo = dict[str, Any]
SHIPPED_LOADER = yaml.CSafeLoader if yaml.__with_libyaml__ else yaml.SafeLoader


class UserConfigError(RuntimeError):
    """The user config is YAML, but not in the shape pkgmgr can change."""


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """
    Recursively merge two dictionaries.

    Values from `override` win over values in `base`.
    """
    for key, value in override.items():
        if key in base and isinstance(base[key], dict) and isinstance(value, dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value
    return base


def _spelled_key(repo: Repo) -> tuple[str, str, str]:
    """
    Args:
      repo: A config entry.

    Returns:
      What names it, with capital and small letters as they are written.
    """
    provider, account, repository = (
        str(repo.get(name, "")) for name in ("provider", "account", "repository")
    )
    return provider, account, repository


def _repo_key(repo: Repo) -> tuple[str, str, str]:
    """
    Args:
      repo: A config entry.

    Returns:
      What tells it from other repositories in every config file. Capital and
      small letters are the same, as they are for the servers, so another
      spelling never becomes an entry without the pins of the first.
    """
    provider, account, repository = map(str.casefold, _spelled_key(repo))
    return provider, account, repository


def _found_in(
    base_list: list[Repo], new_list: list[Repo]
) -> dict[tuple[str, str, str], Repo]:
    """
    Args:
      base_list: The entries of the config so far.
      new_list: The entries of the next file.

    Returns:
      The entry of base_list that one of new_list changes, by _spelled_key of the
      latter: the one spelled the same, else the first in another spelling. The
      latter only when new_list spells it in one way.
    """
    spellings: dict[tuple[str, str, str], set[tuple[str, str, str]]] = {}
    for repo in new_list:
        spellings.setdefault(_repo_key(repo), set()).add(_spelled_key(repo))
    found = {}
    for repo in reversed(base_list):
        ways = spellings.get(_repo_key(repo), set())
        if len(ways) == 1:
            found[next(iter(ways))] = repo
    return found | {_spelled_key(repo): repo for repo in base_list}


def _pins_of(base_list: list[Repo]) -> dict[tuple[str, str, str], Repo]:
    """
    Args:
      base_list: The entries of the config so far.

    Returns:
      What a new entry in another spelling gets from them, by _repo_key.
    """
    return {
        _repo_key(repo): {"verified": repo["verified"]}
        for repo in reversed(base_list)
        if "verified" in repo
    }


def _merge_repo_lists(
    base_list: list[Repo],
    new_list: list[Repo],
    category_name: str | None = None,
) -> list[Repo]:
    """
    Merge two repository lists, matching by (provider, account, repository).

    - If a repo from new_list does not exist, it is added.
    - If it exists, its fields are deep-merged (override wins). Another spelling
      finds the entry of base_list. Two entries of new_list that differ in it stay
      two, because some servers tell them apart, and get the pins of that entry.
    - If category_name is set, it is appended to repo["category_files"].
    """
    index = _found_in(base_list, new_list)
    pins = _pins_of(base_list)

    for src in new_list:
        key = _spelled_key(src)
        if key == ("", "", ""):
            # Incomplete key -> append as-is
            dst = dict(src)
            if category_name:
                dst.setdefault("category_files", [])
                if category_name not in dst["category_files"]:
                    dst["category_files"].append(category_name)
            base_list.append(dst)
            continue

        existing = index.get(key)
        if existing is None:
            dst = {**pins.get(_repo_key(src), {}), **src}
            if category_name:
                dst.setdefault("category_files", [])
                if category_name not in dst["category_files"]:
                    dst["category_files"].append(category_name)
            base_list.append(dst)
            index[key] = dst
        else:
            _deep_merge(existing, src)
            if category_name:
                existing.setdefault("category_files", [])
                if category_name not in existing["category_files"]:
                    existing["category_files"].append(category_name)

    return base_list


def _resolved_mode(path: Path) -> int | None:
    """
    Args:
      path: A config directory or a file inside one.

    Returns:
      The mode of what path resolves to, or None when nothing exists there.

    Raises:
      OSError: Any other stat error, such as PermissionError, unchanged.
    """
    try:
        return path.stat().st_mode
    except (FileNotFoundError, NotADirectoryError):
        return None


def _is_regular_file(path: Path) -> bool:
    mode = _resolved_mode(path)
    return mode is not None and stat.S_ISREG(mode)


def _is_directory(path: Path) -> bool:
    mode = _resolved_mode(path)
    return mode is not None and stat.S_ISDIR(mode)


def _without_empty_sections(config: dict[str, Any]) -> dict[str, Any]:
    """
    Args:
      config: A parsed user config.

    Returns:
      It without the sections "directories" and "repositories" that hold nothing.
    """
    return {
        key: value
        for key, value in config.items()
        if value is not None or key not in ("directories", "repositories")
    }


def _load_yaml_file(path: Path, shipped: bool = False) -> dict[str, Any]:
    """
    Args:
      path: The YAML file.
      shipped: The file belongs to the package; libyaml parses it.

    Returns:
      The parsed mapping; {} for a missing file or anything but a mapping.
    """
    if not _is_regular_file(path):
        return {}
    with path.open("r", encoding="utf-8") as f:
        loader = SHIPPED_LOADER if shipped else yaml.SafeLoader
        data = yaml.load(f, Loader=loader) or {}
    if not isinstance(data, dict):
        return {}
    return data


def _existing_mode(path: Path, config_dir: Path) -> int | None:
    """
    Args:
      path: config_dir or one of its ancestors.
      config_dir: The user config directory, named in the error.

    Returns:
      The mode of what path resolves to, or None when nothing exists there.

    Raises:
      FileNotFoundError: If path is a symlink whose target is missing.
      OSError: Any other stat error, such as PermissionError, unchanged.
    """
    try:
        mode = path.lstat().st_mode
    except (FileNotFoundError, NotADirectoryError):
        return None
    if not stat.S_ISLNK(mode):
        return mode
    try:
        return path.stat().st_mode
    except (FileNotFoundError, NotADirectoryError):
        raise FileNotFoundError(
            f"Config directory {config_dir} is unavailable: {path} is a "
            f"symlink to a missing target ({os.readlink(path)})."
        ) from None


def reject_unusable_config_dir(config_dir: Path) -> None:
    """
    Args:
      config_dir: The user config directory.

    Raises:
      FileNotFoundError: If config_dir or one of its ancestors is a symlink
        whose target is missing.
      NotADirectoryError: If config_dir or its nearest existing ancestor is
        not a directory.
      PermissionError: If config_dir or an ancestor cannot be inspected.
    """
    for path in (config_dir, *config_dir.parents):
        mode = _existing_mode(path, config_dir)
        if mode is None:
            continue
        if not stat.S_ISDIR(mode):
            raise NotADirectoryError(
                f"Config directory {config_dir} is unavailable: {path} "
                "is not a directory."
            )
        return


def load_user_config(user_config_path: str) -> dict[str, Any]:
    """
    Args:
      user_config_path: Path of the user config file, ~ is expanded.

    Returns:
      The parsed user config; {} when the file is absent or empty under a
      usable config dir.

    Raises:
      FileNotFoundError: If the config dir or an ancestor is a dangling symlink.
      NotADirectoryError: If the config dir is not a directory.
      PermissionError: If the config dir or file cannot be accessed.
      UnicodeDecodeError: If the file is not UTF-8.
      yaml.YAMLError: If the file is not valid YAML.
      UserConfigError: If the file holds YAML that is not a mapping.
    """
    path = os.path.expanduser(user_config_path)
    reject_unusable_config_dir(Path(path).parent)
    try:
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except FileNotFoundError:
        return {}
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise UserConfigError(
            f"The user config {path} holds no mapping with the key `repositories`. "
            "Nothing was changed. Fix it, for example with `pkgmgr config edit`."
        )
    return _without_empty_sections(data)


def _load_layer_dir(
    config_dir: Path,
    skip_filename: str | None = None,
    shipped: bool = False,
) -> dict[str, Any]:
    """
    Load all *.yml/*.yaml from a directory as layered defaults.

    Args:
      config_dir: directory to read; a missing one gives empty defaults.
      skip_filename: filename (e.g. "config.yaml") to ignore.
      shipped: the directory belongs to the package, so SHIPPED_LOADER reads
        it. libyaml accepts some invalid YAML, such as a trailing tab, that
        yaml.SafeLoader refuses in a file a user wrote.

    Returns:
      {
        "directories": {...},
        "repositories": [...],
        <other key>: dicts deep-merged, other values from the last file,
      }
    """
    defaults: dict[str, Any] = {"directories": {}, "repositories": []}

    if not _is_directory(config_dir):
        return defaults

    yaml_files = [
        p
        for p in config_dir.iterdir()
        if p.suffix.lower() in (".yml", ".yaml")
        and (skip_filename is None or p.name != skip_filename)
        and _is_regular_file(p)
    ]
    if not yaml_files:
        return defaults

    yaml_files.sort(key=lambda p: p.name)

    for path in yaml_files:
        data = _load_yaml_file(path, shipped)
        repos = data.pop("repositories", None)
        if isinstance(repos, list):
            _merge_repo_lists(
                defaults["repositories"],
                repos,
                category_name=path.stem,
            )
        if not isinstance(data.get("directories", {}), dict):
            del data["directories"]
        _deep_merge(defaults, data)

    return defaults


def _load_defaults_from_package_or_project() -> dict[str, Any]:
    """
    Fallback: load default configs from possible install or dev layouts.

    Supported locations:
      - <pkg_root>/config                (installed wheel / editable)
      - <repo_root>/config               (optional dev fallback when pkg_root is src/pkgmgr)
    """
    try:
        import pkgmgr  # type: ignore
    except ImportError:
        return {"directories": {}, "repositories": []}

    pkg_root = Path(pkgmgr.__file__).resolve().parent
    candidates: list[Path] = []

    # Always prefer package-internal config dir
    candidates.append(pkg_root / "config")

    # Dev fallback: repo_root/src/pkgmgr -> repo_root/config
    parent = pkg_root.parent
    if parent.name == "src":
        repo_root = parent.parent
        candidates.append(repo_root / "config")

    for cand in candidates:
        defaults = _load_layer_dir(cand, shipped=True)
        if defaults["directories"] or defaults["repositories"]:
            return defaults

    return {"directories": {}, "repositories": []}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def load_config(user_config_path: str) -> dict[str, Any]:
    """
    Load and merge configuration for pkgmgr.

    Steps:
      1. Determine ~/.config/pkgmgr/ (or dir of user_config_path).
         A symlink to a missing target there or in an ancestor raises
         FileNotFoundError, a non-directory raises NotADirectoryError; a
         directory that is simply absent yields the package defaults.
      2. Load all *.yml/*.yaml in that dir (except the user config file) as defaults.
      3. If nothing found, fall back to package defaults. Package keys other
         than directories and repositories always lie under the layers.
      4. Load the user config file (if present).
      5. Merge:
         - directories: deep-merge (defaults <- user)
         - repositories: _merge_repo_lists (defaults <- user)
    """
    user_config_path_expanded = os.path.expanduser(user_config_path)
    user_cfg_path = Path(user_config_path_expanded)

    config_dir = user_cfg_path.parent
    if not str(config_dir):
        config_dir = Path(os.path.expanduser("~/.config/pkgmgr"))

    reject_unusable_config_dir(config_dir)

    user_cfg_name = user_cfg_path.name

    # 1+2) Defaults from user directory
    defaults = _load_layer_dir(config_dir, skip_filename=user_cfg_name)
    package = _load_defaults_from_package_or_project()

    # 3) Fallback to package defaults
    if not defaults["directories"] and not defaults["repositories"]:
        defaults["directories"] = package["directories"]
        defaults["repositories"] = package["repositories"]
    del package["directories"], package["repositories"]
    defaults = _deep_merge(package, defaults)

    # 4) User config
    user_cfg = _without_empty_sections(_load_yaml_file(user_cfg_path))
    user_cfg.setdefault("directories", {})
    user_cfg.setdefault("repositories", [])

    # 5) Merge
    merged: dict[str, Any] = {}

    merged["directories"] = {}
    _deep_merge(merged["directories"], defaults["directories"])
    _deep_merge(merged["directories"], user_cfg["directories"])

    merged["repositories"] = []
    _merge_repo_lists(
        merged["repositories"], defaults["repositories"], category_name=None
    )
    _merge_repo_lists(
        merged["repositories"], user_cfg["repositories"], category_name=None
    )

    # Merge other top-level keys
    other_keys = (set(defaults.keys()) | set(user_cfg.keys())) - {
        "directories",
        "repositories",
    }
    for key in other_keys:
        base_val = defaults.get(key)
        override_val = user_cfg.get(key)
        if isinstance(base_val, dict) and isinstance(override_val, dict):
            merged[key] = _deep_merge(dict(base_val), override_val)
        elif override_val is not None:
            merged[key] = override_val
        else:
            merged[key] = base_val

    return merged
