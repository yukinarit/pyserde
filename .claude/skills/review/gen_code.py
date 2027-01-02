"""
Print the code that pyserde generates for a fixed set of sample classes.

Run it once with the `serde/` code from `main` and once with the code from the PR,
then diff the two outputs:

    PYTHONPATH=<dir with serde/> uv run --no-sync python .claude/skills/review/gen_code.py \
        [extra.py ...] > out.py

Each extra file is imported, and the code of every pyserde class defined in it is
printed too. Use it for classes that the PR's change needs.

Each sample is made in its own function, so a sample that fails (e.g. an option that
the PR adds and main doesn't have) prints an error line and the rest still run.
"""

# The samples use Optional and Union on purpose: pyserde handles them apart from X | Y.
# ruff: noqa: UP007, UP045

import os
import sys

# The generated code has set literals, whose order depends on the hash seed of str.
# Fix the seed so that two runs give the same output.
if os.environ.get("PYTHONHASHSEED") != "0":
    os.execve(sys.executable, [sys.executable, *sys.argv], {**os.environ, "PYTHONHASHSEED": "0"})

import dataclasses
import datetime
import decimal
import enum
import importlib.util
import pathlib
import traceback
import uuid
from typing import Any, ClassVar, Generic, Literal, Optional, TypeVar, Union

from serde import (
    AdjacentTagging,
    InternalTagging,
    Untagged,
    coerce,
    field,
    serde,
)
from serde.core import SERDE_SCOPE, init

init(True)

T = TypeVar("T")


class Color(enum.Enum):
    RED = "red"
    BLUE = "blue"


class Level(enum.IntEnum):
    LOW = 1
    HIGH = 2


@serde
class Inner:
    a: int


@serde
class Other:
    b: str


def plain() -> list[type[Any]]:
    @serde
    class Plain:
        i: int
        f: float
        s: str
        b: bool
        n: None

    return [Plain]


def optional_and_union() -> list[type[Any]]:
    @serde
    class OptionalUnion:
        o: Optional[int]
        p: int | None
        u: Union[int, str]
        uc: Union[Inner, Other]
        ou: Optional[Union[Inner, Other]]
        lit: Literal["a", "b"]

    return [OptionalUnion]


def containers() -> list[type[Any]]:
    @serde
    class Containers:
        li: list[int]
        lc: list[Inner]
        di: dict[str, int]
        dc: dict[str, Inner]
        dk: dict[Color, int]
        si: set[int]
        fs: frozenset[str]
        t: tuple[int, str]
        tv: tuple[int, ...]
        nested: list[dict[str, Optional[Inner]]]

    return [Containers]


def builtin_types() -> list[type[Any]]:
    @serde
    class Builtins:
        e: Color
        ie: Level
        dt: datetime.datetime
        d: datetime.date
        tm: datetime.time
        u: uuid.UUID
        dec: decimal.Decimal
        p: pathlib.Path

    return [Builtins]


def field_options() -> list[type[Any]]:
    @serde
    class FieldOptions:
        r: int = field(rename="R")
        al: int = field(alias=["al2"])
        sk: int = field(default=0, skip=True)
        sif: Optional[int] = field(default=None, skip_if_none=True)
        siff: str = field(default="", skip_if_false=True)
        sid: int = field(default=1, skip_if_default=True)
        cust: int = field(default=0, serializer=lambda x: x * 2, deserializer=lambda x: x // 2)
        df: list[int] = field(default_factory=list)

    return [FieldOptions]


def class_options() -> list[type[Any]]:
    @serde(rename_all="camelcase", deny_unknown_fields=True)
    class Renamed:
        some_field: int
        other_field: Optional[str] = None

    @serde(type_check=coerce)
    class Coerce:
        i: int
        s: str

    @serde(serialize_class_var=True)
    class WithClassVar:
        a: int
        cv: ClassVar[int] = 1

    @serde(transparent=True)
    class Transparent:
        value: int

    @serde
    class Flatten:
        a: int
        inner: Inner = field(flatten=True)

    @serde
    class Dataclass:
        a: int = 0
        b: str = dataclasses.field(default="x")

    return [Renamed, Coerce, WithClassVar, Transparent, Flatten, Dataclass]


def tagging() -> list[type[Any]]:
    @serde(tagging=InternalTagging("type"))
    class Internal:
        u: Union[Inner, Other]

    @serde(tagging=AdjacentTagging("type", "content"))
    class Adjacent:
        u: Union[Inner, Other]

    @serde(tagging=Untagged)
    class UntaggedUnion:
        u: Union[Inner, Other]

    return [Internal, Adjacent, UntaggedUnion]


def generic() -> list[type[Any]]:
    @serde
    class Box(Generic[T]):
        item: T
        items: list[T]

    @serde
    class UsesBox:
        bi: Box[int]
        bc: Box[Inner]

    return [Box, UsesBox]


SAMPLES = [
    plain,
    optional_and_union,
    containers,
    builtin_types,
    field_options,
    class_options,
    tagging,
    generic,
]


def dump(cls: type[Any]) -> None:
    scope = cls.__dict__.get(SERDE_SCOPE)
    if scope is None:
        return
    for name in sorted(scope.code):
        print(f"# --- {cls.__name__}.{name}")
        print(scope.code[name].strip())
        print()


def extra_classes(path: str) -> list[type[Any]]:
    spec = importlib.util.spec_from_file_location(pathlib.Path(path).stem, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return [
        v
        for v in vars(mod).values()
        if isinstance(v, type) and v.__module__ == mod.__name__ and SERDE_SCOPE in v.__dict__
    ]


def main() -> None:
    makers = [(f.__name__, f) for f in SAMPLES]
    makers += [(p, lambda p=p: extra_classes(p)) for p in sys.argv[1:]]
    for cls in (Inner, Other):
        dump(cls)
    for name, make in makers:
        try:
            classes = make()
        except Exception as e:
            err = traceback.format_exception_only(type(e), e)[-1].strip()
            print(f"# !!! {name}: {err}\n")
            continue
        for cls in classes:
            dump(cls)


if __name__ == "__main__":
    main()
