"""
pyserde with plain `@dataclass` classes, without `@serde`. pyserde adds its code to
a class the first time the class is (de)serialized.
"""

from dataclasses import dataclass
from functools import partial

import data
import models
from runner import Runner

from serde import to_dict, to_tuple
from serde.json import from_json, to_json

# New classes, not the ones of dataclasses_class.py: pyserde changes the classes it
# (de)serializes, and the "dataclass" runner must time unchanged classes.
ns = models.define(dataclass)


def new(shape: str) -> Runner:
    if shape == "class-union":
        # Without a decorator, a union of classes uses the default tagging, so the
        # JSON is not the untagged JSON of this shape.
        return Runner("pyserde-dataclass", None, None, None, None)
    # New objects for each case: a case must not depend on what an earlier case
    # did with its objects.
    obj = data.build(shape, ns)
    return Runner(
        "pyserde-dataclass",
        partial(to_json, obj),
        partial(from_json, data.top_class(shape, ns), data.JSON[shape]),
        partial(to_tuple, obj),
        partial(to_dict, obj),
    )
