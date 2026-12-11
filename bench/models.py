"""
The classes of the benchmark, defined once for all libraries.

`define` makes a new set of the classes with a library's decorator or base class,
for example `define(serde)` for pyserde or `define(base=(BaseModel,))` for pydantic.
"""

# No `from __future__ import annotations`: the libraries must see real types here,
# because the classes are local to `define`.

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


def define(
    deco: Callable[[Any], Any] = lambda c: c,
    base: tuple[type, ...] = (),
    generic_subclass: bool = False,
    untagged_deco: Optional[Callable[[Any], Any]] = None,
) -> SimpleNamespace:
    """
    Define the classes with `deco` and `base`. Each call makes new classes.

    `generic_subclass`: use `class ItemPage(Page[Item])` for the generic case, for
    libraries that need a subclass. Otherwise `ItemPage` is `Page[Item]`.

    `untagged_deco`: the decorator for `Pets`, which has a `Union` of classes. Its
    JSON has no tag around a `Cat` or a `Dog`: the `kind` field tells them apart.
    pyserde needs `serde(tagging=Untagged)` for this. Default: `deco`.
    """

    @deco
    class Primitive(*base):
        i: int
        s: str
        f: float
        b: bool

    @deco
    class Container(*base):
        ints: list[int]
        strs: list[str]
        scores: dict[str, float]
        matrix: dict[str, list[int]]
        point: tuple[int, int, int]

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

    @deco
    class Unions(*base):
        ids: list[Union[int, str]]
        settings: dict[str, Union[str, bool, int]]
        value: Union[int, str]

    @deco
    class Enums(*base):
        status: Status
        statuses: list[Status]
        by_name: dict[str, Status]

    @deco
    class Times(*base):
        created_at: datetime
        day: date
        timestamps: list[datetime]
        days: list[date]

    @deco
    class Leaf(*base):
        x: int
        y: str

    @deco
    class Branch(*base):
        name: str
        leaf: Leaf
        leaves: list[Leaf]

    @deco
    class Root(*base):
        id: int
        left: Branch
        right: Branch

    @deco
    class PrimitiveList(*base):
        items: list[Primitive]

    @deco
    class Address(*base):
        street: str
        city: str
        country: str
        postal_code: str

    @deco
    class Item(*base):
        product_id: int
        name: str
        price: float
        quantity: int
        tags: list[str]

    @deco
    class Page(*base, Generic[T]):
        items: list[T]
        total: int
        next_cursor: Optional[str]

    @deco
    class Order(*base):
        order_id: str
        status: Status
        created_at: datetime
        items: list[Item]
        shipping_address: Optional[Address]
        note: Optional[str]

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

    @deco
    class Cat(*base):
        kind: Literal["cat"]
        name: str
        lives: int

    @deco
    class Dog(*base):
        kind: Literal["dog"]
        name: str
        good: bool

    @(untagged_deco or deco)
    class Pets(*base):
        pets: list[Union[Cat, Dog]]
        favorite: Union[Cat, Dog]

    @deco
    class SetDeque(*base):
        ids: set[int]
        tags: frozenset[int]
        queue: deque[str]

    @deco
    class StdlibTypes(*base):
        id: UUID
        price: Decimal
        path: Path
        ids: list[UUID]
        prices: list[Decimal]

    @deco
    class Literals(*base):
        level: Level
        code: Code
        levels: list[Level]
        codes: list[Code]
        by_name: dict[str, Level]

    item_page: Any = Page[Item]
    if generic_subclass:

        @deco
        class ItemPage(Page[Item]):  # type: ignore[valid-type,misc]
            pass

        item_page = ItemPage

    return SimpleNamespace(
        Primitive=Primitive,
        Container=Container,
        Optionals=Optionals,
        Unions=Unions,
        Enums=Enums,
        Times=Times,
        Leaf=Leaf,
        Branch=Branch,
        Root=Root,
        PrimitiveList=PrimitiveList,
        Address=Address,
        Item=Item,
        Page=Page,
        ItemPage=item_page,
        Order=Order,
        Customer=Customer,
        Cat=Cat,
        Dog=Dog,
        Pets=Pets,
        SetDeque=SetDeque,
        StdlibTypes=StdlibTypes,
        Literals=Literals,
    )
