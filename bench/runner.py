from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Optional


@dataclass
class Runner:
    """
    The functions of one library for one shape. Each takes no arguments.
    None if the library has no API for that case.
    """

    name: str
    se: Optional[Callable[[], Any]]
    de: Optional[Callable[[], Any]]
    astuple: Optional[Callable[[], Any]]
    asdict: Optional[Callable[[], Any]]
    # Define all the classes of models.py, so it times the code the library makes
    # for each class. The same for every shape.
    codegen: Optional[Callable[[], Any]] = None
