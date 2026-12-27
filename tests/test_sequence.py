import json
from collections import UserDict, deque
from collections.abc import MutableSequence, Sequence
from typing import Any

import pytest

from serde import SerdeError, serde, strict, to_dict
from serde.de import from_dict
from serde.json import from_json, to_json


def test_sequence_field_roundtrip() -> None:
    @serde
    class Foo:
        xs: Sequence[int]

    foo = Foo(xs=(1, 2, 3))
    assert to_dict(foo) == {"xs": [1, 2, 3]}

    foo2 = from_dict(Foo, {"xs": [1, 2, 3]})
    assert foo2.xs == [1, 2, 3]


def test_sequence_field_json_roundtrip() -> None:
    @serde
    class Foo:
        xs: Sequence[int]

    foo = Foo(xs=(1, 2, 3))
    assert to_json(foo) == '{"xs":[1,2,3]}'
    foo2 = from_json(Foo, '{"xs":[1,2,3]}')
    assert foo2.xs == [1, 2, 3]


def test_mutablesequence_field_roundtrip() -> None:
    @serde
    class Foo:
        xs: MutableSequence[int]

    foo = Foo(xs=[1, 2, 3])
    assert to_dict(foo) == {"xs": [1, 2, 3]}

    foo2 = from_dict(Foo, {"xs": [1, 2, 3]})
    assert foo2.xs == [1, 2, 3]

    assert to_json(foo) == '{"xs":[1,2,3]}'
    foo3 = from_json(Foo, '{"xs":[1,2,3]}')
    assert foo3.xs == [1, 2, 3]


@pytest.mark.parametrize("field", ["seq", "tup", "items"])
@pytest.mark.parametrize("options", [{}, {"type_check": strict}])
def test_invalid_sequence_field(field: str, options: dict[str, Any]) -> None:
    @serde(**options)
    class Foo:
        seq: Sequence[str]
        tup: tuple[str, ...]
        items: list[str]

    valid = {"seq": ("a",), "tup": ["a"], "items": ("a",)}
    assert from_dict(Foo, valid) == Foo(["a"], ("a",), ["a"])
    for value in ({"a": 1}, "abc"):
        data = {**valid, field: value}
        with pytest.raises(SerdeError, match=rf"Foo\.{field}"):
            from_dict(Foo, data)
        with pytest.raises(SerdeError, match=rf"Foo\.{field}"):
            from_json(Foo, json.dumps(data))


@pytest.mark.parametrize(
    "typ",
    [Sequence[str], list[str], tuple[str, ...], tuple[str], set[str], frozenset[str], deque[str]],
)
def test_sequence_input(typ: Any) -> None:
    for value in (UserDict({"a": 1}), "a", b"a"):
        with pytest.raises(SerdeError):
            from_dict(typ, value)
    assert list(from_json(typ, '["a"]')) == ["a"]
