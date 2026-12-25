import hashlib
import os
import re
import shutil


def generate_alias(repo, bin_dir, existing_aliases):
    """
    Args:
        repo: config entry of the repository.
        bin_dir: the directory of the links.
        existing_aliases: the aliases that are taken.

    Returns:
        The consonants of its name, at most 12 characters. When that is taken, is a
        file in bin_dir or would hide a program on the PATH, it starts with the first
        letters of provider and account, then ends with a hash of all three, then
        with a number.
    """
    repo_name = repo.get("repository")
    consonants = re.sub(r"[^bcdfghjklmnpqrstvwxyzBCDFGHJKLMNPQRSTVWXYZ]", "", repo_name)
    collapsed = re.sub(r"(.)\1+", r"\1", consonants)
    base_alias = collapsed[:12] if len(collapsed) > 12 else collapsed
    candidate = base_alias.lower()

    def conflict(alias):
        alias_path = os.path.join(bin_dir, alias)
        return (
            alias in existing_aliases
            or os.path.exists(alias_path)
            or shutil.which(alias) is not None
        )

    if not conflict(candidate):
        return candidate

    provider, account = repo.get("provider", ""), repo.get("account", "")
    candidate2 = ((provider[:1] + account[:1]).lower() + candidate)[:12]
    if not conflict(candidate2):
        return candidate2

    identity = f"{provider}/{account}/{repo_name}"
    h = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:3]
    hashed = candidate2[:9] + h
    candidate3 = hashed
    number = 2
    while conflict(candidate3):
        candidate3 = f"{hashed[: 12 - len(str(number))]}{number}"
        number += 1
    return candidate3
