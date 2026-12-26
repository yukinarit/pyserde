"""
pydantic with `BaseModel` classes.
"""

from functools import partial
from types import SimpleNamespace

import data
import models
from pydantic import BaseModel
from runner import Runner


def define(shape: str | None = None) -> SimpleNamespace:
    return models.define(base=(BaseModel,), shape=shape)


ns = define()


def new(shape: str) -> Runner:
    # New objects for each case: a case must not depend on what an earlier case
    # did with its objects.
    obj = data.build(shape, ns)
    cls = data.top_class(shape, ns)
    return Runner(
        "pydantic",
        obj.model_dump_json,
        partial(cls.model_validate_json, data.JSON[shape]),
        None,
        obj.model_dump,
        codegen=partial(define, shape),
    )
