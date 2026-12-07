"""
dacite with the dataclasses of dataclasses_class.py, and `json` for JSON.
"""

import json
from collections import deque
from datetime import date, datetime
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import Any
from uuid import UUID

import dacite
import data
from data import Status
from dataclasses_class import ns
from runner import Runner

config = dacite.Config(
    type_hooks={
        datetime: datetime.fromisoformat,
        date: date.fromisoformat,
        UUID: UUID,
        Decimal: Decimal,
        Path: Path,
    },
    cast=[Status, tuple, set, frozenset, deque],
)


def new(shape: str) -> Runner:
    return Runner(
        "dacite", None, partial(de, data.top_class(shape, ns), data.JSON[shape]), None, None
    )


def de(cls: Any, s: str) -> Any:
    return dacite.from_dict(data_class=cls, data=json.loads(s), config=config)
