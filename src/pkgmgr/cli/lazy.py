from __future__ import annotations

from collections.abc import Callable
from functools import partial
from importlib import import_module
from typing import Any


def _call(module: str, name: str, *args: Any, **kwargs: Any) -> Any:
    return getattr(import_module(module), name)(*args, **kwargs)


def lazy(module: str, name: str) -> Callable[..., Any]:
    """
    Args:
        module: full name of the module that defines the function.
        name: name of the function in that module.

    Returns:
        A function that imports the module when it is called, not before, and
        passes its arguments on.
    """
    return partial(_call, module, name)
