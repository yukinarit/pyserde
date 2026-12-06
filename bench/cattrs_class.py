from functools import partial
from typing import Any, Union

import data
from attrs_class import LARGE, MEDIUM, SMALL, Large, Medium, Small
from cattrs.preconf.json import make_converter
from runner import Runner, Size

# The JSON converter handles datetime, Enum and unions of primitives.
converter = make_converter()


def new(size: Size) -> Runner:
    name = "cattrs"
    if size == Size.Small:
        unp = SMALL
        pac = data.SMALL
        cls = Small
    elif size == Size.Medium:
        unp = MEDIUM
        pac = data.MEDIUM
        cls = Medium
    elif size == Size.Large:
        unp = LARGE
        pac = data.LARGE
        cls = Large
    return Runner(name, unp, partial(se, unp), partial(de, cls, pac), None, partial(asdict, unp))


def se(obj: Union[Small, Medium, Large]) -> str:
    return converter.dumps(obj)


def de(cls: type, data: str) -> Union[Small, Medium, Large]:
    return converter.loads(data, cls)  # type: ignore[no-any-return]


def asdict(obj: Union[Small, Medium, Large]) -> dict[str, Any]:
    return converter.unstructure(obj)  # type: ignore[no-any-return]
