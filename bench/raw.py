"""
Code written by hand for the dataclasses in dataclasses_class.py, without a library.
"""

import json
from datetime import datetime
from functools import partial
from typing import Any, Optional

import data
from data import Status
from dataclasses_class import LARGE, MEDIUM, SMALL, Address, Item, Large, Medium, Order, Small
from runner import Runner, Size


def new(size: Size) -> Runner:
    name = "raw"
    if size == Size.Small:
        unp = SMALL
        pac = data.SMALL
        se = se_small
        de = de_small
        astuple = astuple_small
        asdict = asdict_small
    elif size == Size.Medium:
        unp = MEDIUM
        pac = data.MEDIUM
        se = se_medium  # type: ignore[assignment]
        de = de_medium
        astuple = astuple_medium  # type: ignore[assignment]
        asdict = asdict_medium  # type: ignore[assignment]
    elif size == Size.Large:
        unp = LARGE
        pac = data.LARGE
        se = se_large  # type: ignore[assignment]
        de = de_large
        astuple = astuple_large  # type: ignore[assignment]
        asdict = asdict_large  # type: ignore[assignment]
    return Runner(
        name, unp, partial(se, unp), partial(de, pac), partial(astuple, unp), partial(asdict, unp)
    )


# Small


def se_small(s: Small) -> str:
    return json.dumps(asdict_small(s))


def de_small(data: str) -> Small:
    return _de_small(json.loads(data))


def _de_small(dct: dict[str, Any]) -> Small:
    return Small(dct["i"], dct["s"], dct["f"], dct["b"])


def astuple_small(sm: Small) -> tuple[int, str, float, bool]:
    return (sm.i, sm.s, sm.f, sm.b)


def asdict_small(s: Small) -> dict[str, Any]:
    return {"i": s.i, "s": s.s, "f": s.f, "b": s.b}


# Medium


def se_medium(m: Medium) -> str:
    return json.dumps(asdict_medium(m))


def de_medium(data: str) -> Medium:
    lst = json.loads(data)
    return Medium([_de_small(v) for v in lst["inner"]])


def astuple_medium(md: Medium) -> tuple[list[tuple[int, str, float, bool]]]:
    return ([astuple_small(sm) for sm in md.inner],)


def asdict_medium(m: Medium) -> dict[str, Any]:
    return {"inner": [asdict_small(s) for s in m.inner]}


# Large


def se_large(large: Large) -> str:
    dct = asdict_large(large)
    dct["created_at"] = large.created_at.isoformat()
    for o, src in zip(dct["orders"], large.orders, strict=True):
        o["status"] = src.status.value
        o["created_at"] = src.created_at.isoformat()
    return json.dumps(dct)


def de_large(data: str) -> Large:
    dct = json.loads(data)
    return Large(
        customer_id=dct["customer_id"],
        name=dct["name"],
        email=dct["email"],
        created_at=datetime.fromisoformat(dct["created_at"]),
        address=_de_address(dct["address"]),
        preferences=dict(dct["preferences"]),
        orders=[_de_order(o) for o in dct["orders"]],
        loyalty_points=dct["loyalty_points"],
    )


def _de_address(dct: dict[str, Any]) -> Address:
    return Address(dct["street"], dct["city"], dct["country"], dct["postal_code"])


def _de_opt_address(dct: Optional[dict[str, Any]]) -> Optional[Address]:
    return None if dct is None else _de_address(dct)


def _de_order(dct: dict[str, Any]) -> Order:
    return Order(
        order_id=dct["order_id"],
        status=Status(dct["status"]),
        created_at=datetime.fromisoformat(dct["created_at"]),
        items=[
            Item(i["product_id"], i["name"], i["price"], i["quantity"], list(i["tags"]))
            for i in dct["items"]
        ],
        shipping_address=_de_opt_address(dct["shipping_address"]),
        note=dct["note"],
    )


def _address_tuple(a: Address) -> tuple[str, str, str, str]:
    return (a.street, a.city, a.country, a.postal_code)


def astuple_large(large: Large) -> tuple[Any, ...]:
    return (
        large.customer_id,
        large.name,
        large.email,
        large.created_at,
        _address_tuple(large.address),
        dict(large.preferences),
        [
            (
                o.order_id,
                o.status,
                o.created_at,
                [(i.product_id, i.name, i.price, i.quantity, list(i.tags)) for i in o.items],
                None if o.shipping_address is None else _address_tuple(o.shipping_address),
                o.note,
            )
            for o in large.orders
        ],
        large.loyalty_points,
    )


def _address_dict(a: Address) -> dict[str, Any]:
    return {"street": a.street, "city": a.city, "country": a.country, "postal_code": a.postal_code}


def asdict_large(large: Large) -> dict[str, Any]:
    return {
        "customer_id": large.customer_id,
        "name": large.name,
        "email": large.email,
        "created_at": large.created_at,
        "address": _address_dict(large.address),
        "preferences": dict(large.preferences),
        "orders": [
            {
                "order_id": o.order_id,
                "status": o.status,
                "created_at": o.created_at,
                "items": [
                    {
                        "product_id": i.product_id,
                        "name": i.name,
                        "price": i.price,
                        "quantity": i.quantity,
                        "tags": list(i.tags),
                    }
                    for i in o.items
                ],
                "shipping_address": (
                    None if o.shipping_address is None else _address_dict(o.shipping_address)
                ),
                "note": o.note,
            }
            for o in large.orders
        ],
        "loyalty_points": large.loyalty_points,
    }
