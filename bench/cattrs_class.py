"""
cattrs with the attrs classes of attrs_class.py, and its JSON converter. The
converter handles datetime, date, Enum and unions of primitives. `UUID`, `Decimal`
and `Path` need hooks.
"""

from decimal import Decimal
from functools import partial
from pathlib import Path
from uuid import UUID

import data
from attrs_class import ns
from cattrs.preconf.json import make_converter
from runner import Runner

converter = make_converter()
for _cls in (UUID, Decimal, Path):
    converter.register_unstructure_hook(_cls, str)
    converter.register_structure_hook(_cls, lambda v, t: t(v))


def new(shape: str) -> Runner:
    # New objects for each case: a case must not depend on what an earlier case
    # did with its objects.
    obj = data.build(shape, ns)
    return Runner(
        "cattrs",
        partial(converter.dumps, obj),
        partial(converter.loads, data.JSON[shape], data.top_class(shape, ns)),
        None,
        partial(converter.unstructure, obj),
    )
