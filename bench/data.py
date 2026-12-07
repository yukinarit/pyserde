"""
Benchmark data shared by all libraries.

Each shape tests one kind of type. `build(shape, ns)` makes the object of a shape
with the classes in `ns` (see models.py), so every library gets the same data.
"""

import enum
import json
from collections import deque
from collections.abc import Callable
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path, PurePath
from typing import Any
from uuid import UUID

LEVELS = ("debug", "info", "warning", "error")
CODES = (200, 404, 500)


class Status(enum.Enum):
    PENDING = "pending"
    SHIPPED = "shipped"
    DELIVERED = "delivered"


# Shape name: (description, top-level class in models.py).
SHAPES: dict[str, tuple[str, str]] = {
    "primitive": ("One class with `int`, `str`, `float` and `bool` fields.", "Primitive"),
    "container": (
        "`list[int]` (100), `list[str]` (50), `dict[str, float]` (20), "
        "`dict[str, list[int]]` (5 x 20) and `tuple[int, int, int]`.",
        "Container",
    ),
    "optional": (
        "8 `Optional` fields: primitives, a class and lists. Half of them are `None`.",
        "Optionals",
    ),
    "union": (
        "`list[Union[int, str]]` (50), `dict[str, Union[str, bool, int]]` (6) "
        "and a `Union[int, str]` field.",
        "Unions",
    ),
    "enum": ("An `Enum` field, `list[Enum]` (10) and `dict[str, Enum]` (5).", "Enums"),
    "datetime": (
        "`datetime` and `date` fields, `list[datetime]` (10) and `list[date]` (10).",
        "Times",
    ),
    "nested": (
        "Classes in classes, 3 levels: a root with 2 branches, each with 6 leaves.",
        "Root",
    ),
    "list-of-classes": ("A class with a list of 50 `primitive` objects.", "PrimitiveList"),
    "generic": ("`Page[Item]`: a `Generic[T]` class with a list of 20 items.", "ItemPage"),
    "realworld": (
        "A customer with an address and 20 orders of 3 items each. It mixes nested "
        "classes, lists of classes, `Optional`, `Enum`, `datetime`, `float` and a "
        "`Union`.",
        "Customer",
    ),
    "class-union": (
        "`list[Union[Cat, Dog]]` (20) and a `Union[Cat, Dog]` field. A `Literal` "
        "`kind` field tells the classes apart. The JSON is untagged.",
        "Pets",
    ),
    "set-deque": ("`set[int]` (50), `frozenset[int]` (10) and `deque[str]` (20).", "SetDeque"),
    "stdlib-types": (
        "`UUID`, `Decimal` and `Path` fields, `list[UUID]` (10) and `list[Decimal]` "
        "(10). JSON has them as strings.",
        "StdlibTypes",
    ),
    "literal": (
        "`Literal` of `str` and of `int` fields, `list[Literal]` (20 each) and "
        "`dict[str, Literal]` (5).",
        "Literals",
    ),
}


def _primitive(ns: Any, i: int = 10) -> Any:
    return ns.Primitive(i=i, s="foo", f=100.0, b=True)


def _item(ns: Any, i: int, j: int) -> Any:
    return ns.Item(
        product_id=i * 10 + j,
        name=f"Product {i}-{j}",
        price=9.99 + j * 10.5,
        quantity=j + 1,
        tags=["electronics", f"tag-{j}"],
    )


def _leaf(ns: Any, i: int) -> Any:
    return ns.Leaf(x=i, y=f"leaf-{i}")


def _branch(ns: Any, name: str) -> Any:
    return ns.Branch(name=name, leaf=_leaf(ns, 0), leaves=[_leaf(ns, i) for i in range(1, 6)])


def _pet(ns: Any, i: int) -> Any:
    if i % 2:
        return ns.Dog(kind="dog", name=f"dog-{i}", good=i % 3 == 0)
    return ns.Cat(kind="cat", name=f"cat-{i}", lives=i % 9)


def _customer(ns: Any) -> Any:
    home = ns.Address(street="123 Main St", city="New York", country="USA", postal_code="10001")
    statuses = list(Status)
    orders = [
        ns.Order(
            order_id=f"ORD-{i:03}",
            status=statuses[i % len(statuses)],
            created_at=datetime(2024, 1, 1, 10, 30) + timedelta(days=i),
            items=[_item(ns, i, j) for j in range(3)],
            shipping_address=home if i % 2 == 0 else None,
            note=f"Note for order {i}" if i % 3 == 0 else None,
        )
        for i in range(20)
    ]
    return ns.Customer(
        customer_id=12345,
        name="John Smith",
        email="john@example.com",
        created_at=datetime(2024, 1, 15, 10, 30),
        address=home,
        preferences={
            "theme": "dark",
            "notifications": True,
            "language": "en",
            "max_budget": 5000,
            "auto_renew": False,
            "privacy_level": 3,
        },
        orders=orders,
        loyalty_points=1250,
    )


# The keyword order is the field order.
_BUILDERS: dict[str, Callable[[Any], Any]] = {
    "primitive": _primitive,
    "container": lambda ns: ns.Container(
        ints=list(range(100)),
        strs=[f"str-{i}" for i in range(50)],
        scores={f"key-{i}": i * 1.5 for i in range(20)},
        matrix={f"row-{i}": list(range(i * 20, (i + 1) * 20)) for i in range(5)},
        point=(1, 2, 3),
    ),
    "optional": lambda ns: ns.Optionals(
        i=10,
        s=None,
        f=1.5,
        b=None,
        primitive=_primitive(ns),
        other=None,
        ints=[1, 2, 3],
        strs=None,
    ),
    "union": lambda ns: ns.Unions(
        ids=[i if i % 2 else f"id-{i}" for i in range(50)],
        settings={
            "theme": "dark",
            "notifications": True,
            "language": "en",
            "max_budget": 5000,
            "auto_renew": False,
            "privacy_level": 3,
        },
        value="text",
    ),
    "enum": lambda ns: ns.Enums(
        status=Status.SHIPPED,
        statuses=[list(Status)[i % 3] for i in range(10)],
        by_name={f"order-{i}": list(Status)[i % 3] for i in range(5)},
    ),
    "datetime": lambda ns: ns.Times(
        created_at=datetime(2024, 1, 15, 10, 30, 15),
        day=date(2024, 1, 15),
        timestamps=[datetime(2024, 1, 1, 10, 30) + timedelta(hours=i) for i in range(10)],
        days=[date(2024, 1, 1) + timedelta(days=i) for i in range(10)],
    ),
    "nested": lambda ns: ns.Root(id=1, left=_branch(ns, "left"), right=_branch(ns, "right")),
    "list-of-classes": lambda ns: ns.PrimitiveList(items=[_primitive(ns) for _ in range(50)]),
    "generic": lambda ns: ns.ItemPage(
        items=[_item(ns, 0, j) for j in range(20)], total=20, next_cursor="cursor-1"
    ),
    "realworld": _customer,
    "class-union": lambda ns: ns.Pets(pets=[_pet(ns, i) for i in range(20)], favorite=_pet(ns, 1)),
    # Small ints, so a set keeps them in order and the JSON order is always the same.
    "set-deque": lambda ns: ns.SetDeque(
        ids=set(range(50)),
        tags=frozenset(range(100, 110)),
        queue=deque(f"task-{i}" for i in range(20)),
    ),
    "stdlib-types": lambda ns: ns.StdlibTypes(
        id=UUID(int=1),
        price=Decimal("19.99"),
        path=Path("/var/data/report.csv"),
        ids=[UUID(int=i) for i in range(10)],
        prices=[Decimal(f"{i}.25") for i in range(10)],
    ),
    "literal": lambda ns: ns.Literals(
        level="warning",
        code=404,
        levels=[LEVELS[i % 4] for i in range(20)],
        codes=[CODES[i % 3] for i in range(20)],
        by_name={f"service-{i}": LEVELS[i % 4] for i in range(5)},
    ),
}


def build(shape: str, ns: Any) -> Any:
    """The object of `shape`, made with the classes in `ns`."""
    return _BUILDERS[shape](ns)


def top_class(shape: str, ns: Any) -> Any:
    """The class of the object of `shape` in `ns`."""
    return getattr(ns, SHAPES[shape][1])


class _Dicts:
    """A namespace where every class is `dict`, to build the data as plain dicts."""

    def __getattr__(self, name: str) -> Any:
        return dict


def json_default(o: Any) -> Any:
    """
    `default` for `json.dumps`: how JSON writes `datetime`, `date`, `Enum`, `UUID`,
    `Decimal` and `Path` (strings), and `set`, `frozenset` and `deque` (lists).
    """
    if isinstance(o, (datetime, date)):
        return o.isoformat()
    if isinstance(o, enum.Enum):
        return o.value
    if isinstance(o, (UUID, Decimal, PurePath)):
        return str(o)
    if isinstance(o, (set, frozenset, deque)):
        return list(o)
    raise TypeError(f"{type(o).__name__} is not JSON serializable")


def plain(o: Any) -> Any:
    """
    Convert a value to the JSON shape (dicts, lists and primitives), to compare the
    results of different libraries. Objects become dicts of their attributes.
    """
    if isinstance(o, (datetime, date, enum.Enum, UUID, Decimal, PurePath)):
        return json_default(o)
    if isinstance(o, dict):
        return {k: plain(v) for k, v in o.items()}
    if isinstance(o, (list, tuple, set, frozenset, deque)):
        return [plain(v) for v in o]
    if hasattr(o, "__dict__"):
        return {k: plain(v) for k, v in vars(o).items() if not k.startswith("_")}
    return o


# The JSON of each shape.
JSON: dict[str, str] = {s: json.dumps(plain(build(s, _Dicts()))) for s in SHAPES}
