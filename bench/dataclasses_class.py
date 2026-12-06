"""
The standard library: `dataclasses.asdict` / `astuple`, and `json` for JSON.
"""

import dataclasses
import json
from dataclasses import dataclass
from functools import partial
from typing import Any

import data
import models
from runner import Runner

ns = models.define(dataclass)

OBJECTS = {shape: data.build(shape, ns) for shape in data.SHAPES}


def new(shape: str) -> Runner:
    obj = OBJECTS[shape]
    return Runner(
        "dataclass", partial(se, obj), None, partial(dataclasses.astuple, obj), partial(asdict, obj)
    )


def se(obj: Any) -> str:
    return json.dumps(asdict(obj), default=data.json_default)


def asdict(obj: Any) -> dict[str, Any]:
    return dataclasses.asdict(obj)
