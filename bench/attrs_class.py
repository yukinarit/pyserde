"""
attrs: `attr.asdict` / `astuple`, and `json` for JSON.
"""

import json
from functools import partial
from types import SimpleNamespace
from typing import Any

import attr
import data
import models
from runner import Runner


def define(shape: str | None = None) -> SimpleNamespace:
    return models.define(attr.s(auto_attribs=True), shape=shape)


ns = define()


def new(shape: str) -> Runner:
    # New objects for each case: a case must not depend on what an earlier case
    # did with its objects.
    obj = data.build(shape, ns)
    return Runner(
        "attrs",
        partial(se, obj),
        None,
        partial(attr.astuple, obj),
        partial(attr.asdict, obj),
        codegen=partial(define, shape),
    )


def se(obj: Any) -> str:
    return json.dumps(attr.asdict(obj), default=data.json_default)
