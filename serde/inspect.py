"""
pyserde inspection tool.

#### Usage

```
$ python -m serde.inspect <PATH> [NAME]

 PATH  Python script path.
 NAME  Pyserde class name. If omitted, all pyserde classes defined in the script.
```

The output is the same in every run of the same code, so two outputs can be diffed,
e.g. to see how a change in pyserde changes the generated code.

"""

import argparse
import importlib
import logging
import os
import sys
import types

from typing import Any

from .core import SERDE_SCOPE, init, logger

init(True)


def inspect(cls: type[Any]) -> None:
    """
    Inspect a pyserde class.
    """
    scope = getattr(cls, SERDE_SCOPE, {})
    print(scope)


def pyserde_classes(mod: types.ModuleType) -> list[type[Any]]:
    """
    pyserde classes defined in a module, in the order they are defined.
    """
    return [
        v
        for v in vars(mod).values()
        if isinstance(v, type) and v.__module__ == mod.__name__ and SERDE_SCOPE in v.__dict__
    ]


def main(arg: Any) -> None:
    """
    Main entrypoint of `serde.inspect`.
    """
    if arg.verbose:
        logging.basicConfig(level=logging.DEBUG)

    try:
        import black

        assert black
    except ImportError:
        logger.warning(
            'Tips: Installing "black" makes the output prettier! Try this command:\n'
            "pip install black"
        )

    dir = os.path.dirname(arg.path)
    mod = os.path.basename(arg.path)[:-3]
    sys.path.append(dir)
    if arg.name:
        print(f"Loading {mod}.{arg.name} from {dir}/{mod}.py")
        pkg = importlib.import_module(mod)
        inspect(getattr(pkg, arg.name))
    else:
        print(f"Loading {mod} from {dir}/{mod}.py")
        pkg = importlib.import_module(mod)
        for cls in pyserde_classes(pkg):
            inspect(cls)


parser = argparse.ArgumentParser(description="pyserde-inspect")
parser.add_argument("path", type=str, help="Python script path.")
parser.add_argument(
    "name",
    type=str,
    nargs="?",
    help="Pyserde class name. If omitted, all pyserde classes defined in the script.",
)
parser.add_argument("-v", dest="verbose", action="store_true", help="Enable debug logging.")


if __name__ == "__main__":
    args = parser.parse_args()
    main(args)
