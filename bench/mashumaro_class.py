from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from typing import Optional, Union

import data
from data import Status
from mashumaro.mixins.json import DataClassJSONMixin
from runner import Runner, Size


@dataclass
class Small(DataClassJSONMixin):
    i: int
    s: str
    f: float
    b: bool


@dataclass
class Medium(DataClassJSONMixin):
    inner: list[Small] = field(default_factory=list)


@dataclass
class Address(DataClassJSONMixin):
    street: str
    city: str
    country: str
    postal_code: str


@dataclass
class Item(DataClassJSONMixin):
    product_id: int
    name: str
    price: float
    quantity: int
    tags: list[str]


@dataclass
class Order(DataClassJSONMixin):
    order_id: str
    status: Status
    created_at: datetime
    items: list[Item]
    shipping_address: Optional[Address]
    note: Optional[str]


@dataclass
class Large(DataClassJSONMixin):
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
    name = "mashumaro"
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
    return Runner(name, unp, partial(se, unp), partial(de, cls, pac), None, None)


def se(obj: Union[Small, Medium, Large]) -> str:
    return obj.to_json()  # type: ignore[return-value]


def de(
    cls: Union[type[Small], type[Medium], type[Large]], data: str
) -> Union[Small, Medium, Large]:
    return cls.from_json(data)
