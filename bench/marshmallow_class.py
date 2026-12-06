import json
from functools import partial
from typing import Any, Union

import data
import marshmallow as ms
from data import Status
from dataclasses_class import LARGE, MEDIUM, SMALL, Address, Item, Large, Medium, Order, Small
from runner import Runner, Size


class SmallSchema(ms.Schema):
    class Meta:
        render_module = json

    i = ms.fields.Int()
    s = ms.fields.Str()
    f = ms.fields.Float()
    b = ms.fields.Boolean()

    @ms.post_load
    def make_small(self, data: dict[str, Any], **kwargs: Any) -> Small:
        return Small(**data)


class MediumSchema(ms.Schema):
    class Meta:
        render_module = json

    inner = ms.fields.List(ms.fields.Nested(SmallSchema))

    @ms.post_load
    def make_medium(self, data: dict[str, Any], **kwargs: Any) -> Medium:
        return Medium(list(data["inner"]))


class AddressSchema(ms.Schema):
    class Meta:
        render_module = json

    street = ms.fields.Str()
    city = ms.fields.Str()
    country = ms.fields.Str()
    postal_code = ms.fields.Str()

    @ms.post_load
    def make_address(self, data: dict[str, Any], **kwargs: Any) -> Address:
        return Address(**data)


class ItemSchema(ms.Schema):
    class Meta:
        render_module = json

    product_id = ms.fields.Int()
    name = ms.fields.Str()
    price = ms.fields.Float()
    quantity = ms.fields.Int()
    tags = ms.fields.List(ms.fields.Str())

    @ms.post_load
    def make_item(self, data: dict[str, Any], **kwargs: Any) -> Item:
        return Item(**data)


class OrderSchema(ms.Schema):
    class Meta:
        render_module = json

    order_id = ms.fields.Str()
    status = ms.fields.Enum(Status, by_value=True)
    created_at = ms.fields.DateTime()
    items = ms.fields.List(ms.fields.Nested(ItemSchema))
    shipping_address = ms.fields.Nested(AddressSchema, allow_none=True)
    note = ms.fields.Str(allow_none=True)

    @ms.post_load
    def make_order(self, data: dict[str, Any], **kwargs: Any) -> Order:
        return Order(**data)


class LargeSchema(ms.Schema):
    class Meta:
        render_module = json

    customer_id = ms.fields.Int()
    name = ms.fields.Str()
    email = ms.fields.Str()
    created_at = ms.fields.DateTime()
    address = ms.fields.Nested(AddressSchema)
    # marshmallow has no Union field, so the values are not checked.
    preferences = ms.fields.Dict(keys=ms.fields.Str(), values=ms.fields.Raw())
    orders = ms.fields.List(ms.fields.Nested(OrderSchema))
    loyalty_points = ms.fields.Int()

    @ms.post_load
    def make_large(self, data: dict[str, Any], **kwargs: Any) -> Large:
        return Large(**data)


def new(size: Size) -> Runner:
    name = "marshmallow"
    if size == Size.Small:
        unp = SMALL
        pac = data.SMALL
        schema = SmallSchema()
    elif size == Size.Medium:
        unp = MEDIUM
        pac = data.MEDIUM
        schema = MediumSchema()  # type: ignore[assignment]
    elif size == Size.Large:
        unp = LARGE
        pac = data.LARGE
        schema = LargeSchema()  # type: ignore[assignment]
    return Runner(
        name,
        unp,
        partial(se, schema, unp),
        partial(de, schema, pac),
        None,
        partial(asdict, schema, unp),
    )


def se(schema: ms.Schema, obj: Union[Small, Medium, Large]) -> str:
    return schema.dumps(obj)  # type: ignore[no-any-return]


def de(schema: ms.Schema, data: str) -> Union[Small, Medium, Large]:
    return schema.loads(data)


def asdict(schema: ms.Schema, obj: Union[Small, Medium, Large]) -> dict[str, Any]:
    return schema.dump(obj)  # type: ignore[no-any-return]
