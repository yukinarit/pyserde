"""
marshmallow with schemas for the dataclasses of dataclasses_class.py, and `json`
for JSON. marshmallow has no `Union` or generic field, so `Union` values use `Raw`
(not checked), and `Page[Item]` is a plain schema with a nested `Item`. A `Union` of
classes needs a field that marshmallow does not have, so "class-union" is not run.
`set`, `frozenset`, `deque` and `Path` use the small fields below. `Literal` is a
`Str` or `Int` with a `OneOf` validator.
"""

# marshmallow is not installed when the type checkers run, so its classes are `Any`.
# mypy: allow-subclassing-any

import json
from collections import deque
from functools import partial
from pathlib import Path
from typing import Any

import data
import marshmallow as ms
from data import Status
from dataclasses_class import ns
from marshmallow import fields, validate
from runner import Runner


def schema(cls: Any, **fields_: Any) -> ms.Schema:
    """A schema with `fields_` that loads into `cls`."""

    def make(self: ms.Schema, d: dict[str, Any], **kwargs: Any) -> Any:
        return cls(**d)

    attrs = {
        **fields_,
        "Meta": type("Meta", (), {"render_module": json}),
        "make": ms.post_load(make),
    }
    return type(f"{cls.__name__}Schema", (ms.Schema,), attrs)()


def nested(s: ms.Schema, **kwargs: Any) -> fields.Nested:
    return fields.Nested(type(s), **kwargs)


def raw_list(**kwargs: Any) -> fields.List:
    return fields.List(fields.Raw(), **kwargs)


class Collection(fields.List):
    """A JSON list that loads as `cls`, e.g. `set` or `deque`."""

    def __init__(self, cls: Any, inner: fields.Field, **kwargs: Any) -> None:
        super().__init__(inner, **kwargs)
        self.cls = cls

    def _deserialize(self, value: Any, attr: Any, data: Any, **kwargs: Any) -> Any:
        return self.cls(super()._deserialize(value, attr, data, **kwargs))


class PathField(fields.Field):
    def _serialize(self, value: Any, attr: Any, obj: Any, **kwargs: Any) -> Any:
        return str(value)

    def _deserialize(self, value: Any, attr: Any, data: Any, **kwargs: Any) -> Any:
        return Path(value)


primitive = schema(ns.Primitive, i=fields.Int(), s=fields.Str(), f=fields.Float(), b=fields.Bool())
leaf = schema(ns.Leaf, x=fields.Int(), y=fields.Str())
branch = schema(ns.Branch, name=fields.Str(), leaf=nested(leaf), leaves=fields.List(nested(leaf)))
address = schema(
    ns.Address,
    street=fields.Str(),
    city=fields.Str(),
    country=fields.Str(),
    postal_code=fields.Str(),
)
item = schema(
    ns.Item,
    product_id=fields.Int(),
    name=fields.Str(),
    price=fields.Float(),
    quantity=fields.Int(),
    tags=fields.List(fields.Str()),
)
order = schema(
    ns.Order,
    order_id=fields.Str(),
    status=fields.Enum(Status, by_value=True),
    created_at=fields.DateTime(),
    items=fields.List(nested(item)),
    shipping_address=nested(address, allow_none=True),
    note=fields.Str(allow_none=True),
)

SCHEMAS: dict[str, ms.Schema] = {
    "primitive": primitive,
    "container": schema(
        ns.Container,
        ints=fields.List(fields.Int()),
        strs=fields.List(fields.Str()),
        scores=fields.Dict(keys=fields.Str(), values=fields.Float()),
        matrix=fields.Dict(keys=fields.Str(), values=fields.List(fields.Int())),
        point=fields.Tuple((fields.Int(), fields.Int(), fields.Int())),
    ),
    "optional": schema(
        ns.Optionals,
        i=fields.Int(allow_none=True),
        s=fields.Str(allow_none=True),
        f=fields.Float(allow_none=True),
        b=fields.Bool(allow_none=True),
        primitive=nested(primitive, allow_none=True),
        other=nested(primitive, allow_none=True),
        ints=fields.List(fields.Int(), allow_none=True),
        strs=fields.List(fields.Str(), allow_none=True),
    ),
    "union": schema(
        ns.Unions,
        ids=raw_list(),
        settings=fields.Dict(keys=fields.Str(), values=fields.Raw()),
        value=fields.Raw(),
    ),
    "enum": schema(
        ns.Enums,
        status=fields.Enum(Status, by_value=True),
        statuses=fields.List(fields.Enum(Status, by_value=True)),
        by_name=fields.Dict(keys=fields.Str(), values=fields.Enum(Status, by_value=True)),
    ),
    "datetime": schema(
        ns.Times,
        created_at=fields.DateTime(),
        day=fields.Date(),
        timestamps=fields.List(fields.DateTime()),
        days=fields.List(fields.Date()),
    ),
    "nested": schema(ns.Root, id=fields.Int(), left=nested(branch), right=nested(branch)),
    "list-of-classes": schema(ns.PrimitiveList, items=fields.List(nested(primitive))),
    "generic": schema(
        ns.ItemPage,
        items=fields.List(nested(item)),
        total=fields.Int(),
        next_cursor=fields.Str(allow_none=True),
    ),
    "realworld": schema(
        ns.Customer,
        customer_id=fields.Int(),
        name=fields.Str(),
        email=fields.Str(),
        created_at=fields.DateTime(),
        address=nested(address),
        preferences=fields.Dict(keys=fields.Str(), values=fields.Raw()),
        orders=fields.List(nested(order)),
        loyalty_points=fields.Int(),
    ),
    "set-deque": schema(
        ns.SetDeque,
        ids=Collection(set, fields.Int()),
        tags=Collection(frozenset, fields.Int()),
        queue=Collection(deque, fields.Str()),
    ),
    "stdlib-types": schema(
        ns.StdlibTypes,
        id=fields.UUID(),
        price=fields.Decimal(as_string=True),
        path=PathField(),
        ids=fields.List(fields.UUID()),
        prices=fields.List(fields.Decimal(as_string=True)),
    ),
    "literal": schema(
        ns.Literals,
        level=fields.Str(validate=validate.OneOf(data.LEVELS)),
        code=fields.Int(validate=validate.OneOf(data.CODES)),
        levels=fields.List(fields.Str(validate=validate.OneOf(data.LEVELS))),
        codes=fields.List(fields.Int(validate=validate.OneOf(data.CODES))),
        by_name=fields.Dict(
            keys=fields.Str(), values=fields.Str(validate=validate.OneOf(data.LEVELS))
        ),
    ),
}


def new(shape: str) -> Runner:
    if shape not in SCHEMAS:
        return Runner("marshmallow", None, None, None, None)
    # New objects for each case: a case must not depend on what an earlier case
    # did with its objects.
    obj = data.build(shape, ns)
    s = SCHEMAS[shape]
    return Runner(
        "marshmallow",
        partial(s.dumps, obj),
        partial(s.loads, data.JSON[shape]),
        None,
        partial(s.dump, obj),
    )
