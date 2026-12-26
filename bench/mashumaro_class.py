"""
mashumaro with `DataClassJSONMixin`. A generic class needs a subclass with the type
argument, so the generic case uses `class ItemPage(Page[Item])`.
"""

from dataclasses import dataclass
from functools import partial
from types import SimpleNamespace

import data
import models
from mashumaro.mixins.json import DataClassJSONMixin
from runner import Runner


def define(shape: str | None = None) -> SimpleNamespace:
    return models.define(dataclass, base=(DataClassJSONMixin,), generic_subclass=True, shape=shape)


ns = define()


def new(shape: str) -> Runner:
    # New objects for each case: a case must not depend on what an earlier case
    # did with its objects.
    obj = data.build(shape, ns)
    cls = data.top_class(shape, ns)
    return Runner(
        "mashumaro",
        obj.to_json,
        partial(cls.from_json, data.JSON[shape]),
        None,
        obj.to_dict,
        codegen=partial(define, shape),
    )
