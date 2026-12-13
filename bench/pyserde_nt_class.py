"""
pyserde with `@serde(type_check=disabled)` classes. `Pets` is untagged too, like in
pyserde_class.py.
"""

from functools import partial
from types import SimpleNamespace

import data
import models
from runner import Runner

from serde import Untagged, disabled, serde, to_dict, to_tuple
from serde.json import from_json, to_json


def define(shape: str | None = None) -> SimpleNamespace:
    return models.define(
        serde(type_check=disabled),
        untagged_deco=serde(type_check=disabled, tagging=Untagged),
        shape=shape,
    )


ns = define()


def new(shape: str) -> Runner:
    # New objects for each case: a case must not depend on what an earlier case
    # did with its objects.
    obj = data.build(shape, ns)
    return Runner(
        "pyserde-nt",
        partial(to_json, obj),
        partial(from_json, data.top_class(shape, ns), data.JSON[shape]),
        partial(to_tuple, obj),
        partial(to_dict, obj),
        codegen=partial(define, shape),
    )
