from __future__ import annotations

from pkgmgr.core.version.installed import _extract_version_from_store_path
from pkgmgr.core.version.semver import SemVer


def check_semver(text: str) -> None:
    """
    Args:
        text: Any string, parsed as a semantic version.

    Raises:
        AssertionError: When a parsed version has a negative component or does
            not survive a round trip through both of its tag forms.
    """
    try:
        version = SemVer.parse(text)
    except ValueError:
        return
    assert min(version.major, version.minor, version.patch) >= 0
    assert SemVer.parse(str(version)) == version
    assert SemVer.parse(version.to_tag()) == version


def check_store_path(text: str) -> None:
    """
    Args:
        text: Any string, read as a Nix store path.

    Raises:
        AssertionError: When the extracted version is not a digit-led,
            dash-separated suffix of the path's last segment.
    """
    version = _extract_version_from_store_path(text)
    if version is None:
        return
    segment = text.rstrip("/").split("/")[-1]
    assert version[0].isdigit()
    assert "-" not in version
    assert "/" not in version
    assert segment.endswith(f"-{version}")


def fuzz_one_input(data: bytes) -> None:
    """
    Args:
        data: Raw fuzzer bytes, decoded as UTF-8 with replacement and checked
            against every version parser property.
    """
    text = data.decode("utf-8", errors="replace")
    check_semver(text)
    check_store_path(text)
