"""
cattrs with the attrs classes of attrs_class.py, and its JSON converter. The
converter handles datetime, date, Enum and unions of primitives.
"""

from functools import partial

import data
from attrs_class import OBJECTS, ns
from cattrs.preconf.json import make_converter
from runner import Runner

converter = make_converter()


def new(shape: str) -> Runner:
    obj = OBJECTS[shape]
    return Runner(
        "cattrs",
        partial(converter.dumps, obj),
        partial(converter.loads, data.JSON[shape], data.top_class(shape, ns)),
        None,
        partial(converter.unstructure, obj),
    )
