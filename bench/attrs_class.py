"""
attrs: `attr.asdict` / `astuple`, and `json` for JSON.
"""

import json
from functools import partial
from typing import Any

import attr
import data
import models
from runner import Runner

ns = models.define(attr.s(auto_attribs=True))

OBJECTS = {shape: data.build(shape, ns) for shape in data.SHAPES}


def new(shape: str) -> Runner:
    obj = OBJECTS[shape]
    return Runner(
        "attrs", partial(se, obj), None, partial(attr.astuple, obj), partial(attr.asdict, obj)
    )


def se(obj: Any) -> str:
    return json.dumps(attr.asdict(obj), default=data.json_default)
