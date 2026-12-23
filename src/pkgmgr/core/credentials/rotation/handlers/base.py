from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, ClassVar

from ..context import RotationContext
from ..errors import RotationError


@dataclass(frozen=True)
class StartResult:
    """
    Args:
        digest: digest of the new value, None when no value passes pkgmgr.
        refs: non-secret references complete needs, e.g. an old key id.
    """

    digest: str | None = None
    refs: dict[str, Any] = field(default_factory=dict)


class Handler:
    """
    Args:
        old_refs: refs describing the original old credential; a start over
            a pending rotation keeps them from that rotation instead of
            reading the current, already rotated value.
    """

    kind: ClassVar[str]
    summary: ClassVar[str]
    undo: ClassVar[str]
    target_hint: ClassVar[str | None] = None
    target_choices: ClassVar[tuple[str, ...]] = ()
    revokes_at_start: ClassVar[bool] = False
    old_refs: ClassVar[tuple[str, ...]] = ()

    def check_target(self, target: str | None) -> None:
        """
        Raises:
            RotationError: the target is missing, unexpected or unknown.
        """
        if self.target_hint is None:
            if target:
                raise RotationError(f"'{self.kind}' takes no target.")
            return
        if not target:
            raise RotationError(f"'{self.kind}' needs {self.target_hint}.")
        if self.target_choices and target not in self.target_choices:
            choices = ", ".join(self.target_choices)
            raise RotationError(
                f"Unknown {self.target_hint} '{target}'; choose {choices}."
            )

    def tries(self, target: str | None) -> bool:
        """
        Returns:
            Whether verify uses the credential, False when it only looks at
            the places the credential is stored in.
        """
        return True

    def start(self, ctx: RotationContext) -> StartResult:
        raise NotImplementedError

    def verify(self, ctx: RotationContext) -> bool:
        raise NotImplementedError

    def complete(self, ctx: RotationContext) -> None:
        raise NotImplementedError
