import hashlib
import os
import re


def generate_alias(repo, bin_dir, existing_aliases):
    """
    Generate an alias for a repository based on its repository name.

    Steps:
      1. Keep only consonants from the repository name (letters from BCDFGHJKLMNPQRSTVWXYZ).
      2. Collapse consecutive identical consonants.
      3. Truncate to at most 12 characters.
      4. If that alias conflicts (already in existing_aliases or a file exists in bin_dir),
         then prefix with the first letter of provider and account.
      5. If still conflicting, end it with a three-character hash of provider, account
         and repository, then with a number counted up until the alias is unique.
    """
    repo_name = repo.get("repository")
    # Keep only consonants.
    consonants = re.sub(r"[^bcdfghjklmnpqrstvwxyzBCDFGHJKLMNPQRSTVWXYZ]", "", repo_name)
    # Collapse consecutive identical consonants.
    collapsed = re.sub(r"(.)\1+", r"\1", consonants)
    base_alias = collapsed[:12] if len(collapsed) > 12 else collapsed
    candidate = base_alias.lower()

    def conflict(alias):
        alias_path = os.path.join(bin_dir, alias)
        return alias in existing_aliases or os.path.exists(alias_path)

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
