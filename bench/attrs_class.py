import json
from datetime import datetime
from functools import partial
from typing import Any, Optional, Union

import attr
import data
from data import Status
from runner import Runner, Size


@attr.s(auto_attribs=True)
class Small:
    i: int
    s: str
    f: float
    b: bool


@attr.s(auto_attribs=True)
class Medium:
    inner: list[Small] = attr.Factory(list)


@attr.s(auto_attribs=True)
class Address:
    street: str
    city: str
    country: str
    postal_code: str


@attr.s(auto_attribs=True)
class Item:
    product_id: int
    name: str
    price: float
    quantity: int
    tags: list[str]


@attr.s(auto_attribs=True)
class Order:
    order_id: str
    status: Status
    created_at: datetime
    items: list[Item]
    shipping_address: Optional[Address]
    note: Optional[str]


@attr.s(auto_attribs=True)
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
    name = "attrs"
    if size == Size.Small:
        unp = SMALL
    elif size == Size.Medium:
        unp = MEDIUM  # type: ignore[assignment]
    elif size == Size.Large:
        unp = LARGE
    return Runner(name, unp, partial(se, unp), None, partial(astuple, unp), partial(asdict, unp))


def se(obj: Union[Small, Medium, Large]) -> str:
    return json.dumps(attr.asdict(obj), default=data.json_default)


def astuple(obj: Union[Small, Medium, Large]) -> tuple[Any, ...]:
    return attr.astuple(obj)


def asdict(obj: Union[Small, Medium, Large]) -> dict[str, Any]:
    return attr.asdict(obj)
