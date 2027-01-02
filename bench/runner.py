from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass
class Runner:
    """
    The functions of one library for one shape. Each takes no arguments.
    None if the library has no API for that case.
    """

    name: str
    se: Callable[[], Any] | None
    de: Callable[[], Any] | None
    astuple: Callable[[], Any] | None
    asdict: Callable[[], Any] | None
    # Define the classes of the shape, so it times the code the library makes for
    # each class.
    codegen: Callable[[], Any] | None = None
