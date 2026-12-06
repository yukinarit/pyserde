from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from typing import Any, Optional, Union

import data
from data import Status
from runner import Runner, Size

import serde
import serde.json


@serde.serde(type_check=serde.disabled)
@dataclass(unsafe_hash=True)
class Small:
    i: int
    s: str
    f: float
    b: bool


@serde.serde(type_check=serde.disabled)
@dataclass
class Medium:
    inner: list[Small] = field(default_factory=list)


@serde.serde(type_check=serde.disabled)
class Address:
    street: str
    city: str
    country: str
    postal_code: str


@serde.serde(type_check=serde.disabled)
class Item:
    product_id: int
    name: str
    price: float
    quantity: int
    tags: list[str]


@serde.serde(type_check=serde.disabled)
class Order:
    order_id: str
    status: Status
    created_at: datetime
    items: list[Item]
    shipping_address: Optional[Address]
    note: Optional[str]


@serde.serde(type_check=serde.disabled)
class Large:
    customer_id: int
    name: str
    email: str
    created_at: datetime
    address: Address
    preferences: dict[str, Union[str, bool, int]]
    orders: list[Order]
    loyalty_points: int


SMALL = Small(**data.args_sm)

MEDIUM = Medium([Small(**d) for d in data.args_md])

LARGE = data.make_large(Large, Address, Order, Item)


def new(size: Size) -> Runner:
    name = "pyserde-nt"
    if size == Size.Small:
        unp = SMALL
        pac = data.SMALL
        cls = Small
    elif size == Size.Medium:
        unp = MEDIUM  # type: ignore[assignment]
        pac = data.MEDIUM
        cls = Medium  # type: ignore[assignment]
    elif size == Size.Large:
        unp = LARGE  # type: ignore[assignment]
        pac = data.LARGE
        cls = Large  # type: ignore[assignment]
    return Runner(
        name,
        unp,
        partial(se, unp),
        partial(de, cls, pac),
        partial(astuple, unp),
        partial(asdict, unp),
    )


def se(obj: Union[Small, Medium, Large]) -> str:
    return serde.json.to_json(obj)


def de(cls: type, data: str) -> Union[Small, Medium, Large]:
    return serde.json.from_json(cls, data)


def astuple(data: Union[Small, Medium, Large]) -> tuple[Any, ...]:
    return serde.to_tuple(data)


def asdict(data: Union[Small, Medium, Large]) -> dict[str, Any]:
    return serde.to_dict(data)
