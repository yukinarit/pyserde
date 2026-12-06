import dataclasses
import json
from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from typing import Any, Optional, Union

import data
from data import Status
from runner import Runner, Size


@dataclass
class Small:
    i: int
    s: str
    f: float
    b: bool


@dataclass
class Medium:
    inner: list[Small] = field(default_factory=list)


@dataclass
class Address:
    street: str
    city: str
    country: str
    postal_code: str


@dataclass
class Item:
    product_id: int
    name: str
    price: float
    quantity: int
    tags: list[str]


@dataclass
class Order:
    order_id: str
    status: Status
    created_at: datetime
    items: list[Item]
    shipping_address: Optional[Address]
    note: Optional[str]


@dataclass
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
    name = "dataclass"
    if size == Size.Small:
        unp = SMALL
    elif size == Size.Medium:
        unp = MEDIUM  # type: ignore[assignment]
    elif size == Size.Large:
        unp = LARGE
    return Runner(name, unp, partial(se, unp), None, partial(astuple, unp), partial(asdict, unp))


def se(obj: Union[Small, Medium, Large]) -> str:
    return json.dumps(asdict(obj), default=data.json_default)


def astuple(d: Union[Small, Medium, Large]) -> tuple[Any, ...]:
    return dataclasses.astuple(d)


def asdict(d: Union[Small, Medium, Large]) -> dict[str, Any]:
    return dataclasses.asdict(d)
