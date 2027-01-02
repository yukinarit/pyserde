"""
The standard library: `dataclasses.asdict` / `astuple`, and `json` for JSON.
"""

import dataclasses
import json
from dataclasses import dataclass
from functools import partial
from types import SimpleNamespace
from typing import Any

import data
import models
from runner import Runner


def define(shape: str | None = None) -> SimpleNamespace:
    return models.define(dataclass, shape=shape)


ns = define()


def new(shape: str) -> Runner:
    # New objects for each case: a case must not depend on what an earlier case
    # did with its objects.
    obj = data.build(shape, ns)
    return Runner(
        "dataclass",
        partial(se, obj),
        None,
        partial(dataclasses.astuple, obj),
        partial(asdict, obj),
        codegen=partial(define, shape),
    )


def se(obj: Any) -> str:
    return json.dumps(asdict(obj), default=data.json_default)


def asdict(obj: Any) -> dict[str, Any]:
    return dataclasses.asdict(obj)
