"""
Tests for recursive types where several members of a Union read the same nested value.
"""

from dataclasses import dataclass
from typing import Any, Generic, Literal, TypeVar, Union

import pytest

from serde import (
    AdjacentTagging,
    ExternalTagging,
    InternalTagging,
    SerdeError,
    Untagged,
    from_dict,
    serde,
    to_dict,
)

from . import common

T = TypeVar("T")

CALLS = 0


@dataclass
class Left:
    x: "Union[Left, Right, int]"

    def __post_init__(self) -> None:
        global CALLS
        CALLS += 1


@dataclass
class Right:
    x: "Union[Left, Right, int]"
    # Declared after `x`, so `x` is read before this field is missing.
    right: bool


@dataclass
class Branch:
    child: "Union[Branch, dict[str, Branch], int]"


@dataclass
class And:
    conditions: "list[Union[And, Or]]"
    op: Literal["and"]


@dataclass
class Or:
    conditions: "list[Union[And, Or]]"
    op: Literal["or"]


serde(Left, tagging=Untagged)
serde(Right, tagging=Untagged)
serde(Branch)
serde(And, tagging=Untagged)
serde(Or, tagging=Untagged)

# Deep enough that a test never ends if each level doubles the work.
DEPTH = 40


def nest(depth: int, value: Any, wrap: Any) -> Any:
    for _ in range(depth):
        value = wrap(value)
    return value


@pytest.mark.parametrize(
    "cls,data",
    [
        (Left, nest(DEPTH, "bad", lambda v: {"x": v})),
        (Branch, {"child": nest(DEPTH, "bad", lambda v: {"Branch": {"child": v}})}),
        (And, nest(DEPTH, "bad", lambda v: {"conditions": [v]})),
        (list[Union[Left, Right]], [nest(DEPTH, "bad", lambda v: {"x": v})]),
    ],
)
def test_invalid_nested_value_is_not_exponential(cls: Any, data: Any) -> None:
    with pytest.raises(SerdeError) as e:
        from_dict(cls, data)
    assert len(str(e.value)) < 50_000


@pytest.mark.parametrize("se,de", common.format_dict + common.format_json + common.format_msgpack)
def test_valid_nested_value_is_not_exponential(se: Any, de: Any) -> None:
    # `And` reads all the conditions before it finds the wrong `op`.
    obj = nest(DEPTH, Or([], "or"), lambda v: Or([v], "or"))
    assert de(Or, se(obj)) == obj


def test_result_is_reused() -> None:
    global CALLS
    CALLS = 0
    data = nest(10, {"x": 1}, lambda v: {"x": v, "right": True})
    obj = from_dict(Right, data)
    assert to_dict(obj)["x"]["x"] == {"x": to_dict(obj)["x"]["x"]["x"]}  # Left is tried first
    assert CALLS <= 11


@pytest.mark.parametrize(
    "tagging", [ExternalTagging, InternalTagging("t"), AdjacentTagging("t", "c"), Untagged]
)
def test_shared_input_gives_separate_objects(tagging: Any) -> None:
    @serde
    class Leaf:
        v: int

    @serde
    class Other:
        v: int
        w: int

    @serde(tagging=tagging)
    class Pair:
        a: Union[Leaf, Other, list[int]]
        b: Union[Leaf, Other, list[int]]
        c: list[Union[Leaf, Other, list[int]]]

    @serde(tagging=tagging)
    class WrongPair:
        a: Union[Leaf, Other, list[int]]
        b: Union[Leaf, Other, list[int]]
        c: list[Union[Leaf, Other, list[int]]]
        missing: int

    @serde(tagging=Untagged)
    class Root:
        pair: Union[WrongPair, Pair]

    leaf = to_dict(Pair(Leaf(1), Leaf(1), []))["a"]
    root = from_dict(Root, {"pair": {"a": leaf, "b": leaf, "c": [leaf, leaf]}})
    pair = root.pair
    assert pair == Pair(Leaf(1), Leaf(1), [Leaf(1), Leaf(1)])
    assert isinstance(pair, Pair)
    assert len({id(o) for o in [pair.a, pair.b, *pair.c]}) == 4


def test_long_reason_is_shortened() -> None:
    @serde(tagging=Untagged)
    class Inner:
        v: Union[int, bool]

    @serde(tagging=Untagged)
    class Outer:
        inner: Union[Inner, list[int]]

    with pytest.raises(SerdeError) as e:
        from_dict(Outer, {"inner": {"v": "a" * 100_000}})
    # The value is there once, but not again in the error of each member.
    assert len(str(e.value)) < 110_000
    assert "Failed to deserialize into bool: Not a type of bool" in str(e.value)


def test_only_unions_that_can_grow_are_memoized() -> None:
    from serde.de import _reads_value_twice

    @dataclass
    class Plain:
        v: list[int]

    @dataclass
    class Box(Generic[T]):
        v: T

    @dataclass
    class Boxed:
        box: Box[Left]

    assert _reads_value_twice([Left, Right, int], Untagged)
    assert not _reads_value_twice([Left, Right, int], ExternalTagging)
    assert _reads_value_twice([Branch, dict[str, Branch]], ExternalTagging)
    assert _reads_value_twice([Boxed, dict[str, int]], Untagged)
    assert not _reads_value_twice([Plain, Box[int], dict[str, int], str], Untagged)
