"""
pyserde with `@serde(type_check=disabled)` classes. `Pets` is untagged too, like in
pyserde_class.py.
"""

from functools import partial

import data
import models
from runner import Runner

from serde import Untagged, disabled, serde, to_dict, to_tuple
from serde.json import from_json, to_json

ns = models.define(
    serde(type_check=disabled), untagged_deco=serde(type_check=disabled, tagging=Untagged)
)

OBJECTS = {shape: data.build(shape, ns) for shape in data.SHAPES}


def new(shape: str) -> Runner:
    obj = OBJECTS[shape]
    return Runner(
        "pyserde-nt",
        partial(to_json, obj),
        partial(from_json, data.top_class(shape, ns), data.JSON[shape]),
        partial(to_tuple, obj),
        partial(to_dict, obj),
    )
