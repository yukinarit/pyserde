"""
Benchmark data shared by all libraries.

Each library module defines its own classes for the same shapes:

- Small: one class with 4 primitive fields.
- Medium: a class with a list of 50 Small objects.
- Large: a customer with an address and 20 orders of 3 items each. It has nested
  classes, lists of classes, `Optional`, `Enum`, `datetime`, `float`, and a dict
  with a `Union` value type.
"""

import enum
import json
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

SMALL = '{"i": 10, "s": "foo", "f": 100.0, "b": true}'

SMALL_TUPLE = (10, "foo", 100.0, True)

SMALL_DICT = json.loads(SMALL)

MEDIUM = f'{{"inner": [{",".join([SMALL] * 50)}]}}'

MEDIUM_TUPLE = ([SMALL_TUPLE] * 50,)

args_sm = {"i": 10, "s": "foo", "f": 100.0, "b": True}

args_md = [args_sm] * 50


class Status(enum.Enum):
    PENDING = "pending"
    SHIPPED = "shipped"
    DELIVERED = "delivered"


def make_large(
    large: Callable[..., Any],
    address: Callable[..., Any],
    order: Callable[..., Any],
    item: Callable[..., Any],
) -> Any:
    """
    Build the Large object with the given classes. The keyword order is the field order.
    """
    home = address(street="123 Main St", city="New York", country="USA", postal_code="10001")
    statuses = list(Status)
    orders = [
        order(
            order_id=f"ORD-{i:03}",
            status=statuses[i % len(statuses)],
            created_at=datetime(2024, 1, 1, 10, 30) + timedelta(days=i),
            items=[
                item(
                    product_id=i * 10 + j,
                    name=f"Product {i}-{j}",
                    price=9.99 + j * 10.5,
                    quantity=j + 1,
                    tags=["electronics", f"tag-{j}"],
                )
                for j in range(3)
            ],
            shipping_address=home if i % 2 == 0 else None,
            note=f"Note for order {i}" if i % 3 == 0 else None,
        )
        for i in range(20)
    ]
    return large(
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


def json_default(o: Any) -> Any:
    """`default` for `json.dumps`: how JSON writes `datetime` and `Enum`."""
    if isinstance(o, datetime):
        return o.isoformat()
    if isinstance(o, enum.Enum):
        return o.value
    raise TypeError(f"{type(o).__name__} is not JSON serializable")


def plain(o: Any) -> Any:
    """
    Convert a value to the JSON shape (dicts, lists and primitives), to compare the
    results of different libraries. Objects become dicts of their attributes.
    """
    if isinstance(o, (datetime, enum.Enum)):
        return json_default(o)
    if isinstance(o, dict):
        return {k: plain(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [plain(v) for v in o]
    if hasattr(o, "__dict__"):
        return {k: plain(v) for k, v in vars(o).items()}
    return o


LARGE_DICT = plain(make_large(dict, dict, dict, dict))

LARGE = json.dumps(LARGE_DICT)
