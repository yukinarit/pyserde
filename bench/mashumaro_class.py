"""
mashumaro with `DataClassJSONMixin`. A generic class needs a subclass with the type
argument, so the generic case uses `class ItemPage(Page[Item])`.
"""

from dataclasses import dataclass
from functools import partial

import data
import models
from mashumaro.mixins.json import DataClassJSONMixin
from runner import Runner

ns = models.define(dataclass, base=(DataClassJSONMixin,), generic_subclass=True)

OBJECTS = {shape: data.build(shape, ns) for shape in data.SHAPES}


def new(shape: str) -> Runner:
    obj = OBJECTS[shape]
    cls = data.top_class(shape, ns)
    return Runner(
        "mashumaro", obj.to_json, partial(cls.from_json, data.JSON[shape]), None, obj.to_dict
    )
