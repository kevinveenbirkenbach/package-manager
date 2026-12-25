from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

_VERSION = re.compile(r"v?(\d{1,18})\.(\d{1,18})\.(\d{1,18})", re.ASCII)


@dataclass(frozen=True, order=True)
class SemVer:
    major: int
    minor: int
    patch: int

    @classmethod
    def parse(cls, value: str) -> SemVer:
        """
        Args:
            value: a version such as `1.2.3` or `v1.2.3`.

        Returns:
            That version.

        Raises:
            ValueError: it has another form. A space around it counts as well:
                a tag with one more character is another tag.
        """
        found = _VERSION.fullmatch(value)
        if found is None:
            raise ValueError(f"Not a valid semantic version: {value!r}")
        return cls(*map(int, found.groups()))

    def to_tag(self, with_prefix: bool = True) -> str:
        """
        Args:
            with_prefix: whether a `v` stands in front.

        Returns:
            The version as text.
        """
        core = f"{self.major}.{self.minor}.{self.patch}"
        return f"v{core}" if with_prefix else core

    def __str__(self) -> str:
        return self.to_tag(with_prefix=False)


def is_semver_tag(tag: str) -> bool:
    return _VERSION.fullmatch(tag) is not None


def extract_semver_from_tags(
    tags: Iterable[str],
    major: int | None = None,
    minor: int | None = None,
) -> list[tuple[str, SemVer]]:
    """
    Args:
        tags: names of tags.
        major: the only major version to look at, None for all.
        minor: the only minor version to look at, None for all.

    Returns:
        Each tag that is a version, with that version.
    """
    versions = [(tag, SemVer.parse(tag)) for tag in tags if is_semver_tag(tag)]
    return [
        (tag, version)
        for tag, version in versions
        if major in (None, version.major) and minor in (None, version.minor)
    ]


def find_latest_version(
    tags: Iterable[str],
    major: int | None = None,
    minor: int | None = None,
) -> tuple[str, SemVer] | None:
    """
    Args:
        tags: names of tags.
        major: the only major version to look at, None for all.
        minor: the only minor version to look at, None for all.

    Returns:
        The tag with the highest version and that version, None when no tag is
        a version.
    """
    candidates = extract_semver_from_tags(tags, major=major, minor=minor)
    return max(candidates, key=lambda item: item[1], default=None)


def bump_major(version: SemVer) -> SemVer:
    return SemVer(major=version.major + 1, minor=0, patch=0)


def bump_minor(version: SemVer) -> SemVer:
    return SemVer(major=version.major, minor=version.minor + 1, patch=0)


def bump_patch(version: SemVer) -> SemVer:
    return SemVer(major=version.major, minor=version.minor, patch=version.patch + 1)
