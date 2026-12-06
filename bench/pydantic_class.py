from datetime import datetime
from functools import partial
from typing import Any, Optional, Union

import data
from data import Status
from pydantic import BaseModel
from runner import Runner, Size


class Small(BaseModel):
    i: int
    s: str
    f: float
    b: bool


class Medium(BaseModel):
    inner: list[Small] = []


class Address(BaseModel):
    street: str
    city: str
    country: str
    postal_code: str


class Item(BaseModel):
    product_id: int
    name: str
    price: float
    quantity: int
    tags: list[str]


class Order(BaseModel):
    order_id: str
    status: Status
    created_at: datetime
    items: list[Item]
    shipping_address: Optional[Address]
    note: Optional[str]


class Large(BaseModel):
    customer_id: int
    name: str
    email: str
    created_at: datetime
    address: Address
    preferences: dict[str, Union[str, bool, int]]
    orders: list[Order]
    loyalty_points: int


SMALL = Small(**data.args_sm)

MEDIUM = Medium(inner=[Small(**d) for d in data.args_md])

LARGE = data.make_large(Large, Address, Order, Item)


def new(size: Size) -> Runner:
    name = "pydantic"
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
    return Runner(name, unp, partial(se, unp), partial(de, cls, pac), None, partial(asdict, unp))


def se(obj: Union[Small, Medium, Large]) -> str:
    return obj.model_dump_json()


def de(
    cls: Union[type[Small], type[Medium], type[Large]], data: str
) -> Union[Small, Medium, Large]:
    return cls.model_validate_json(data)


def asdict(obj: Union[Small, Medium, Large]) -> dict[str, Any]:
    return obj.model_dump()
