"""
Code written by hand for the dataclasses of dataclasses_class.py, without a library.
`asdict` keeps `datetime`, `date` and `Enum` values, like `dataclasses.asdict`.
"""

import json
from datetime import date, datetime
from functools import partial
from typing import Any

import data
from data import Status
from dataclasses_class import OBJECTS, ns
from runner import Runner

# Primitive


def primitive_dict(o: Any) -> dict[str, Any]:
    return {"i": o.i, "s": o.s, "f": o.f, "b": o.b}


def primitive_tuple(o: Any) -> tuple[Any, ...]:
    return (o.i, o.s, o.f, o.b)


def primitive_from(d: dict[str, Any]) -> Any:
    return ns.Primitive(d["i"], d["s"], d["f"], d["b"])


# Container


def container_dict(o: Any) -> dict[str, Any]:
    return {
        "ints": list(o.ints),
        "strs": list(o.strs),
        "scores": dict(o.scores),
        "matrix": {k: list(v) for k, v in o.matrix.items()},
        "point": tuple(o.point),
    }


def container_tuple(o: Any) -> tuple[Any, ...]:
    return (
        list(o.ints),
        list(o.strs),
        dict(o.scores),
        {k: list(v) for k, v in o.matrix.items()},
        tuple(o.point),
    )


def container_from(d: dict[str, Any]) -> Any:
    return ns.Container(
        list(d["ints"]),
        list(d["strs"]),
        dict(d["scores"]),
        {k: list(v) for k, v in d["matrix"].items()},
        tuple(d["point"]),
    )


# Optional


def optionals_dict(o: Any) -> dict[str, Any]:
    return {
        "i": o.i,
        "s": o.s,
        "f": o.f,
        "b": o.b,
        "primitive": None if o.primitive is None else primitive_dict(o.primitive),
        "other": None if o.other is None else primitive_dict(o.other),
        "ints": None if o.ints is None else list(o.ints),
        "strs": None if o.strs is None else list(o.strs),
    }


def optionals_tuple(o: Any) -> tuple[Any, ...]:
    return (
        o.i,
        o.s,
        o.f,
        o.b,
        None if o.primitive is None else primitive_tuple(o.primitive),
        None if o.other is None else primitive_tuple(o.other),
        None if o.ints is None else list(o.ints),
        None if o.strs is None else list(o.strs),
    )


def optionals_from(d: dict[str, Any]) -> Any:
    return ns.Optionals(
        d["i"],
        d["s"],
        d["f"],
        d["b"],
        None if d["primitive"] is None else primitive_from(d["primitive"]),
        None if d["other"] is None else primitive_from(d["other"]),
        None if d["ints"] is None else list(d["ints"]),
        None if d["strs"] is None else list(d["strs"]),
    )


# Union


def unions_dict(o: Any) -> dict[str, Any]:
    return {"ids": list(o.ids), "settings": dict(o.settings), "value": o.value}


def unions_tuple(o: Any) -> tuple[Any, ...]:
    return (list(o.ids), dict(o.settings), o.value)


def unions_from(d: dict[str, Any]) -> Any:
    return ns.Unions(list(d["ids"]), dict(d["settings"]), d["value"])


# Enum


def enums_dict(o: Any) -> dict[str, Any]:
    return {"status": o.status, "statuses": list(o.statuses), "by_name": dict(o.by_name)}


def enums_tuple(o: Any) -> tuple[Any, ...]:
    return (o.status, list(o.statuses), dict(o.by_name))


def enums_from(d: dict[str, Any]) -> Any:
    return ns.Enums(
        Status(d["status"]),
        [Status(v) for v in d["statuses"]],
        {k: Status(v) for k, v in d["by_name"].items()},
    )


# Datetime


def times_dict(o: Any) -> dict[str, Any]:
    return {
        "created_at": o.created_at,
        "day": o.day,
        "timestamps": list(o.timestamps),
        "days": list(o.days),
    }


def times_tuple(o: Any) -> tuple[Any, ...]:
    return (o.created_at, o.day, list(o.timestamps), list(o.days))


def times_from(d: dict[str, Any]) -> Any:
    return ns.Times(
        datetime.fromisoformat(d["created_at"]),
        date.fromisoformat(d["day"]),
        [datetime.fromisoformat(v) for v in d["timestamps"]],
        [date.fromisoformat(v) for v in d["days"]],
    )


# Nested


def leaf_dict(o: Any) -> dict[str, Any]:
    return {"x": o.x, "y": o.y}


def branch_dict(o: Any) -> dict[str, Any]:
    return {"name": o.name, "leaf": leaf_dict(o.leaf), "leaves": [leaf_dict(v) for v in o.leaves]}


def root_dict(o: Any) -> dict[str, Any]:
    return {"id": o.id, "left": branch_dict(o.left), "right": branch_dict(o.right)}


def branch_tuple(o: Any) -> tuple[Any, ...]:
    return (o.name, (o.leaf.x, o.leaf.y), [(v.x, v.y) for v in o.leaves])


def root_tuple(o: Any) -> tuple[Any, ...]:
    return (o.id, branch_tuple(o.left), branch_tuple(o.right))


def leaf_from(d: dict[str, Any]) -> Any:
    return ns.Leaf(d["x"], d["y"])


def branch_from(d: dict[str, Any]) -> Any:
    return ns.Branch(d["name"], leaf_from(d["leaf"]), [leaf_from(v) for v in d["leaves"]])


def root_from(d: dict[str, Any]) -> Any:
    return ns.Root(d["id"], branch_from(d["left"]), branch_from(d["right"]))


# List of classes


def primitive_list_dict(o: Any) -> dict[str, Any]:
    return {"items": [primitive_dict(v) for v in o.items]}


def primitive_list_tuple(o: Any) -> tuple[Any, ...]:
    return ([primitive_tuple(v) for v in o.items],)


def primitive_list_from(d: dict[str, Any]) -> Any:
    return ns.PrimitiveList([primitive_from(v) for v in d["items"]])


# Generic and real world


def item_dict(o: Any) -> dict[str, Any]:
    return {
        "product_id": o.product_id,
        "name": o.name,
        "price": o.price,
        "quantity": o.quantity,
        "tags": list(o.tags),
    }


def item_tuple(o: Any) -> tuple[Any, ...]:
    return (o.product_id, o.name, o.price, o.quantity, list(o.tags))


def item_from(d: dict[str, Any]) -> Any:
    return ns.Item(d["product_id"], d["name"], d["price"], d["quantity"], list(d["tags"]))


def page_dict(o: Any) -> dict[str, Any]:
    return {
        "items": [item_dict(v) for v in o.items],
        "total": o.total,
        "next_cursor": o.next_cursor,
    }


def page_tuple(o: Any) -> tuple[Any, ...]:
    return ([item_tuple(v) for v in o.items], o.total, o.next_cursor)


def page_from(d: dict[str, Any]) -> Any:
    return ns.ItemPage([item_from(v) for v in d["items"]], d["total"], d["next_cursor"])


def address_dict(o: Any) -> dict[str, Any]:
    return {"street": o.street, "city": o.city, "country": o.country, "postal_code": o.postal_code}


def address_tuple(o: Any) -> tuple[Any, ...]:
    return (o.street, o.city, o.country, o.postal_code)


def address_from(d: dict[str, Any]) -> Any:
    return ns.Address(d["street"], d["city"], d["country"], d["postal_code"])


def order_dict(o: Any) -> dict[str, Any]:
    return {
        "order_id": o.order_id,
        "status": o.status,
        "created_at": o.created_at,
        "items": [item_dict(v) for v in o.items],
        "shipping_address": (
            None if o.shipping_address is None else address_dict(o.shipping_address)
        ),
        "note": o.note,
    }


def order_tuple(o: Any) -> tuple[Any, ...]:
    return (
        o.order_id,
        o.status,
        o.created_at,
        [item_tuple(v) for v in o.items],
        None if o.shipping_address is None else address_tuple(o.shipping_address),
        o.note,
    )


def order_from(d: dict[str, Any]) -> Any:
    return ns.Order(
        d["order_id"],
        Status(d["status"]),
        datetime.fromisoformat(d["created_at"]),
        [item_from(v) for v in d["items"]],
        None if d["shipping_address"] is None else address_from(d["shipping_address"]),
        d["note"],
    )


def customer_dict(o: Any) -> dict[str, Any]:
    return {
        "customer_id": o.customer_id,
        "name": o.name,
        "email": o.email,
        "created_at": o.created_at,
        "address": address_dict(o.address),
        "preferences": dict(o.preferences),
        "orders": [order_dict(v) for v in o.orders],
        "loyalty_points": o.loyalty_points,
    }


def customer_tuple(o: Any) -> tuple[Any, ...]:
    return (
        o.customer_id,
        o.name,
        o.email,
        o.created_at,
        address_tuple(o.address),
        dict(o.preferences),
        [order_tuple(v) for v in o.orders],
        o.loyalty_points,
    )


def customer_from(d: dict[str, Any]) -> Any:
    return ns.Customer(
        d["customer_id"],
        d["name"],
        d["email"],
        datetime.fromisoformat(d["created_at"]),
        address_from(d["address"]),
        dict(d["preferences"]),
        [order_from(v) for v in d["orders"]],
        d["loyalty_points"],
    )


# Shape: (to dict, to tuple, from dict)
FUNCS = {
    "primitive": (primitive_dict, primitive_tuple, primitive_from),
    "container": (container_dict, container_tuple, container_from),
    "optional": (optionals_dict, optionals_tuple, optionals_from),
    "union": (unions_dict, unions_tuple, unions_from),
    "enum": (enums_dict, enums_tuple, enums_from),
    "datetime": (times_dict, times_tuple, times_from),
    "nested": (root_dict, root_tuple, root_from),
    "list_of_classes": (primitive_list_dict, primitive_list_tuple, primitive_list_from),
    "generic": (page_dict, page_tuple, page_from),
    "realworld": (customer_dict, customer_tuple, customer_from),
}


def se(to_dict: Any, obj: Any) -> str:
    return json.dumps(to_dict(obj), default=data.json_default)


def de(from_dict: Any, s: str) -> Any:
    return from_dict(json.loads(s))


def new(shape: str) -> Runner:
    obj = OBJECTS[shape]
    to_dict, to_tuple, from_dict = FUNCS[shape]
    return Runner(
        "raw",
        partial(se, to_dict, obj),
        partial(de, from_dict, data.JSON[shape]),
        partial(to_tuple, obj),
        partial(to_dict, obj),
    )
