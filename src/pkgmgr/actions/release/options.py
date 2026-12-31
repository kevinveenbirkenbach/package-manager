from __future__ import annotations

import shlex
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class ReleaseOptions:
    """
    Args:
      expect_tree: full tree sha HEAD must match after the pull, with finish
        the tagged commit, or None.
      pyproject_path: pyproject.toml of the repository to release.
      changelog_path: Markdown changelog to extend.
      release_type: semver part to bump (major, minor, patch).
      message: release message for the changelogs and the tag.
      preview: only print what would change.
      force: skip the interactive preview and the question before closing.
      close: merge the current branch into the main branch and delete it after
        the release.
      retry: re-deploy the existing HEAD release instead of bumping.
      version_tag: with retry the version tag on HEAD that goes out, empty for the
        one of its changelog.
      prepare: only write the version into the files and stage them.
      finish: only tag the version that a pull request brought to the main
        branch.
      no_publish: nothing is published afterwards; a command that goes on has to
        say it again.
      confirmed: the version tag that somebody said yes to after a preview, or
        None.
      pinned: the key ids that the config pins for the repository, with finish
        a version may not lack a state that one of them signed.
    """

    expect_tree: str | None
    pyproject_path: str = "pyproject.toml"
    changelog_path: str = "CHANGELOG.md"
    release_type: str = "patch"
    message: str | None = None
    preview: bool = False
    force: bool = False
    close: bool = False
    retry: bool = False
    version_tag: str = ""
    prepare: bool = False
    finish: bool = False
    no_publish: bool = False
    confirmed: str | None = None
    pinned: tuple[str, ...] = ()

    def command(self, stage: str) -> str:
        """
        Args:
          stage: the option that goes on with this release, or the kind of version
            for a new one.

        Returns:
          The command with it and with what was asked for after the push.
        """
        anew = stage not in ("--retry", "--finish")
        audited = self.retry or stage != "--retry"
        named = self.version_tag and stage == "--retry"
        given = {
            f"--release {self.version_tag}": named,
            "--close": self.close,
            "--force": self.force and (self.close or anew),
            "--no-publish": self.no_publish,
            f"--expect-tree {self.expect_tree}": self.expect_tree and audited,
        }
        wanted = (option for option, asked in given.items() if asked)
        return " ".join(["pkgmgr release", stage, *wanted])

    def again(self) -> str:
        """
        Returns:
          The command that does the same once more.
        """
        text = [f"--message={shlex.quote(self.message)}"] if self.message else []
        if self.message and not self.message.startswith("-"):
            text = ["-m", shlex.quote(self.message)]
        prepare = ["--prepare"] if self.prepare else []
        return self.command(" ".join([self.release_type, *text, *prepare]))

    def in_two_steps(self) -> str:
        """
        Returns:
          How the same kind of version goes out through a pull request.
        """
        plain = replace(self, close=False, force=False, expect_tree=None)
        return (
            f"Run '{plain.command(f'{self.release_type} --prepare')}' on the branch of "
            f"the pull request and '{plain.command('--finish')}' after its merge."
        )
