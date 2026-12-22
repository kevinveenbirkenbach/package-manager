from __future__ import annotations

from collections.abc import Callable
from importlib import import_module
from typing import Any


def lazy(module: str, name: str) -> Callable[..., Any]:
    """
    Args:
        module: full name of the module that defines the function.
        name: name of the function in that module.

    Returns:
        A function that imports the module when it is called, not before, and
        passes its arguments on.
    """

    def call(*args: Any, **kwargs: Any) -> Any:
        return getattr(import_module(module), name)(*args, **kwargs)

    return call
