from __future__ import annotations


class RotationError(RuntimeError):
    pass


class RotationAborted(RotationError):
    pass
