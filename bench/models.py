"""
The classes of the benchmark, defined once for all libraries.

`define` makes a new set of the classes with a library's decorator or base class,
for example `define(serde)` for pyserde or `define(base=(BaseModel,))` for pydantic.
"""

# No `from __future__ import annotations`: the libraries must see real types here,
# because the classes are local to `define`.

# With `shape`, `define` defines only the classes of that shape, so pyright sees a
# class that is possibly not defined. `SHAPE_CLASSES` lists every class a shape uses,
# and bench.py checks that `define` makes exactly those classes.
# pyright: reportPossiblyUnboundVariable=false

# mypy does not support `class C(*base)` and reports each one as an invalid base class.
# mypy: disable-error-code="misc"

from collections import deque
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Generic, Literal, Optional, TypeVar, Union
from uuid import UUID

from data import Status

T = TypeVar("T")

Level = Literal["debug", "info", "warning", "error"]
Code = Literal[200, 404, 500]

# The classes of each shape: its top-level class and the classes in it.
SHAPE_CLASSES: dict[str, tuple[str, ...]] = {
    "primitive": ("Primitive",),
    "container": ("Container",),
    "optional": ("Primitive", "Optionals"),
    "union": ("Unions",),
    "enum": ("Enums",),
    "datetime": ("Times",),
    "nested": ("Leaf", "Branch", "Root"),
    "list-of-classes": ("Primitive", "PrimitiveList"),
    "generic": ("Item", "Page", "ItemPage"),
    "realworld": ("Address", "Item", "Order", "Customer"),
    "class-union": ("Cat", "Dog", "Pets"),
    "set-deque": ("SetDeque",),
    "stdlib-types": ("StdlibTypes",),
    "literal": ("Literals",),
}

CLASSES: tuple[str, ...] = tuple(dict.fromkeys(c for cs in SHAPE_CLASSES.values() for c in cs))


def define(
    deco: Callable[[Any], Any] = lambda c: c,
    base: tuple[type, ...] = (),
    generic_subclass: bool = False,
    untagged_deco: Optional[Callable[[Any], Any]] = None,
    shape: str | None = None,
) -> SimpleNamespace:
    """
    Define the classes with `deco` and `base`. Each call makes new classes.

    `generic_subclass`: use `class ItemPage(Page[Item])` for the generic case, for
    libraries that need a subclass. Otherwise `ItemPage` is `Page[Item]`.

    `untagged_deco`: the decorator for `Pets`, which has a `Union` of classes. Its
    JSON has no tag around a `Cat` or a `Dog`: the `kind` field tells them apart.
    pyserde needs `serde(tagging=Untagged)` for this. Default: `deco`.

    `shape`: define only the classes of this shape, see `SHAPE_CLASSES`. Default: all.
    """
    needed = None if shape is None else SHAPE_CLASSES[shape]

    def want(name: str) -> bool:
        return needed is None or name in needed

    if want("Primitive"):

        @deco
        class Primitive(*base):
            i: int
            s: str
            f: float
            b: bool

    if want("Container"):

        @deco
        class Container(*base):
            ints: list[int]
            strs: list[str]
            scores: dict[str, float]
            matrix: dict[str, list[int]]
            point: tuple[int, int, int]

    if want("Optionals"):

        @deco
        class Optionals(*base):
            i: Optional[int]
            s: Optional[str]
            f: Optional[float]
            b: Optional[bool]
            primitive: Optional[Primitive]
            other: Optional[Primitive]
            ints: Optional[list[int]]
            strs: Optional[list[str]]

    if want("Unions"):

        @deco
        class Unions(*base):
            ids: list[Union[int, str]]
            settings: dict[str, Union[str, bool, int]]
            value: Union[int, str]

    if want("Enums"):

        @deco
        class Enums(*base):
            status: Status
            statuses: list[Status]
            by_name: dict[str, Status]

    if want("Times"):

        @deco
        class Times(*base):
            created_at: datetime
            day: date
            timestamps: list[datetime]
            days: list[date]

    if want("Leaf"):

        @deco
        class Leaf(*base):
            x: int
            y: str

    if want("Branch"):

        @deco
        class Branch(*base):
            name: str
            leaf: Leaf
            leaves: list[Leaf]

    if want("Root"):

        @deco
        class Root(*base):
            id: int
            left: Branch
            right: Branch

    if want("PrimitiveList"):

        @deco
        class PrimitiveList(*base):
            items: list[Primitive]

    if want("Address"):

        @deco
        class Address(*base):
            street: str
            city: str
            country: str
            postal_code: str

    if want("Item"):

        @deco
        class Item(*base):
            product_id: int
            name: str
            price: float
            quantity: int
            tags: list[str]

    if want("Page"):

        @deco
        class Page(*base, Generic[T]):
            items: list[T]
            total: int
            next_cursor: Optional[str]

    if want("Order"):

        @deco
        class Order(*base):
            order_id: str
            status: Status
            created_at: datetime
            items: list[Item]
            shipping_address: Optional[Address]
            note: Optional[str]

    if want("Customer"):

        @deco
        class Customer(*base):
            customer_id: int
            name: str
            email: str
            created_at: datetime
            address: Address
            preferences: dict[str, Union[str, bool, int]]
            orders: list[Order]
            loyalty_points: int

    if want("Cat"):

        @deco
        class Cat(*base):
            kind: Literal["cat"]
            name: str
            lives: int

    if want("Dog"):

        @deco
        class Dog(*base):
            kind: Literal["dog"]
            name: str
            good: bool

    if want("Pets"):

        @(untagged_deco or deco)
        class Pets(*base):
            pets: list[Union[Cat, Dog]]
            favorite: Union[Cat, Dog]

    if want("SetDeque"):

        @deco
        class SetDeque(*base):
            ids: set[int]
            tags: frozenset[int]
            queue: deque[str]

    if want("StdlibTypes"):

        @deco
        class StdlibTypes(*base):
            id: UUID
            price: Decimal
            path: Path
            ids: list[UUID]
            prices: list[Decimal]

    if want("Literals"):

        @deco
        class Literals(*base):
            level: Level
            code: Code
            levels: list[Level]
            codes: list[Code]
            by_name: dict[str, Level]

    if want("ItemPage"):
        ItemPage: Any = Page[Item]
        if generic_subclass:

            @deco
            class ItemPage(Page[Item]):  # type: ignore[no-redef]
                pass

    defined = locals()
    return SimpleNamespace(**{n: defined[n] for n in CLASSES if want(n)})
