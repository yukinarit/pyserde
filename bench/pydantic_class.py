"""
pydantic with `BaseModel` classes.
"""

from functools import partial

import data
import models
from pydantic import BaseModel
from runner import Runner

ns = models.define(base=(BaseModel,))

OBJECTS = {shape: data.build(shape, ns) for shape in data.SHAPES}


def new(shape: str) -> Runner:
    obj = OBJECTS[shape]
    cls = data.top_class(shape, ns)
    return Runner(
        "pydantic",
        obj.model_dump_json,
        partial(cls.model_validate_json, data.JSON[shape]),
        None,
        obj.model_dump,
    )
