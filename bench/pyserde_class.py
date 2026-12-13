"""
pyserde with `@serde` classes. `Pets` uses `@serde(tagging=Untagged)`, for the
untagged JSON of the "class-union" shape.
"""

from functools import partial
from types import SimpleNamespace

import data
import models
from runner import Runner

from serde import Untagged, serde, to_dict, to_tuple
from serde.json import from_json, to_json


def define(shape: str | None = None) -> SimpleNamespace:
    return models.define(serde, untagged_deco=serde(tagging=Untagged), shape=shape)


ns = define()


def new(shape: str) -> Runner:
    # New objects for each case: a case must not depend on what an earlier case
    # did with its objects.
    obj = data.build(shape, ns)
    return Runner(
        "pyserde",
        partial(to_json, obj),
        partial(from_json, data.top_class(shape, ns), data.JSON[shape]),
        partial(to_tuple, obj),
        partial(to_dict, obj),
        codegen=partial(define, shape),
    )
