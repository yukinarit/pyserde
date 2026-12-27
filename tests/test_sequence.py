import json
from collections import Counter, UserDict, deque
from collections.abc import Callable, MutableSequence, Sequence
from typing import Any, Generic, Optional, TypeVar

import msgpack
import pytest

from serde import SerdeError, disabled, field, serde, strict, to_dict
from serde.de import from_dict, from_tuple
from serde.json import from_json, to_json
from serde.msgpack import from_msgpack
from tests.common import (
    assert_roundtrip,
    format_pickle,
    formats_except,
)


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
    for value in (UserDict({"a": 1}), "a"):
        with pytest.raises(SerdeError):
            from_dict(typ, value)
    assert list(from_json(typ, '["a"]')) == ["a"]


def test_bytes_sequence_still_works() -> None:
    """bytes is a Sequence[int], e.g. msgpack bin data, and must keep working."""

    @serde
    class B:
        v: Sequence[int]
        w: list[int]

    assert from_dict(B, {"v": b"\x01\x02", "w": b"\x03"}) == B([1, 2], [3])
    assert from_msgpack(B, msgpack.packb({"v": b"\x01\x02", "w": b"\x03"}, use_bin_type=True)) == B(
        [1, 2], [3]
    )
    for typ in (list[int], Sequence[int], set[int], frozenset[int], deque[int], tuple[int, ...]):
        assert from_dict(typ, b"\x01\x02") is not None


@pytest.mark.parametrize("options", [{}, {"type_check": strict}, {"type_check": disabled}])
def test_inner_sequence_error_names_inner_field(options: dict[str, Any]) -> None:
    @serde(**options)
    class Nested:
        items: list[list[str]]
        lookup: dict[str, list[str]]
        outer: set[frozenset[str]]
        pair: tuple[str, list[str]]

    valid = {
        "items": [["a"]],
        "lookup": {"k": ["a"]},
        "outer": [frozenset({"a"})],
        "pair": ["a", ["b"]],
    }
    assert from_dict(Nested, valid) == Nested(
        [["a"]], {"k": ["a"]}, {frozenset({"a"})}, ("a", ["b"])
    )

    for name, value in [
        ("items", [["a"], "b"]),
        ("items", {"a": ["b"]}),
        ("lookup", {"k": "b"}),
        ("outer", [{frozenset({"a"})}, "b"]),
        ("pair", ["a", "b"]),
    ]:
        data = {**valid, name: value}
        with pytest.raises(SerdeError, match=rf"Nested\.{name}"):
            from_dict(Nested, data)

    with pytest.raises(SerdeError, match=r"Nested\.lookup"):
        from_json(
            Nested,
            '{"items": [["a"]], "lookup": {"k": "b"}, "outer": [], "pair": ["a", []]}',
        )


@pytest.mark.parametrize("options", [{}, {"type_check": strict}, {"type_check": disabled}])
def test_sequence_wrappers_reject_str_and_mapping(options: dict[str, Any]) -> None:
    @serde(**options)
    class Foo:
        opt: list[str] | None

    assert from_dict(Foo, {"opt": None}) == Foo(None)
    assert from_dict(Foo, {"opt": ["a"]}) == Foo(["a"])
    for value in ("ab", {"a": 1}):
        with pytest.raises(SerdeError, match=r"Foo\.opt"):
            from_dict(Foo, {"opt": value})
    # Top-level Optional input.
    with pytest.raises(SerdeError):
        from_dict(list[str] | None, "ab")

    @serde(**options)
    class Bar:
        u: list[str] | str

    assert from_dict(Bar, {"u": "ab"}) == Bar("ab")
    assert from_dict(Bar, {"u": ["a"]}) == Bar(["a"])


@pytest.mark.parametrize("options", [{}, {"type_check": strict}, {"type_check": disabled}])
def test_generic_sequence_rejects_str(options: dict[str, Any]) -> None:
    T = TypeVar("T")

    @serde(**options)
    class G(Generic[T]):
        v: set[T]
        w: list[T]

    assert from_json(G[str], '{"v": ["a"], "w": ["b"]}') == G({"a"}, ["b"])
    for value in ('{"v": "ab", "w": ["b"]}', '{"v": ["a"], "w": "ab"}'):
        with pytest.raises(SerdeError, match=r"G\.[vw]"):
            from_json(G[str], value)


@pytest.mark.parametrize("se,de", formats_except(format_pickle))
def test_sequence_all_formats(se: Callable[..., Any], de: Callable[..., Any]) -> None:
    @serde
    class Foo:
        xs: list[str]
        st: set[int]
        fs: frozenset[str]
        dq: deque[str]
        tp: tuple[str, ...]

    foo = Foo(["a"], {1}, frozenset({"b"}), deque(["c"]), ("d",))
    assert_roundtrip(foo, se, de)


def test_counter_field_still_takes_mapping() -> None:
    """Counter is a mapping container: the sequence guard must not reject its input."""

    @serde
    class Foo:
        counts: Counter[str]
        nested: list[Counter[str]]

    foo = Foo(Counter({"a": 2}), [Counter({"b": 1})])
    assert from_dict(Foo, {"counts": {"a": 2}, "nested": [{"b": 1}]}) == foo
    assert from_json(Foo, '{"counts": {"a": 2}, "nested": [{"b": 1}]}') == foo


def test_from_tuple_sequence_rejects_str_and_mapping() -> None:
    @serde
    class Foo:
        xs: list[str]
        st: set[str]
        dq: deque[str]
        tp: tuple[str, ...]

    values = (["a"], ["b"], deque(["c"]), ["d"])
    assert from_tuple(Foo, values) == Foo(["a"], {"b"}, deque(["c"]), ("d",))
    for bad in ("ab", {"a": 1}):
        for i, name in enumerate(("xs", "st", "dq", "tp")):
            data: list[Any] = list(values)
            data[i] = bad
            with pytest.raises(SerdeError, match=rf"Foo\.{name}"):
                from_tuple(Foo, tuple(data))


def test_flatten_sequence_error_names_inner_field() -> None:
    @serde
    class Inner:
        xs: list[str]

    @serde
    class Outer:
        inner: Inner = field(flatten=True)

    assert from_dict(Outer, {"xs": ["a"]}) == Outer(Inner(["a"]))
    with pytest.raises(SerdeError, match=r"Inner\.xs"):
        from_dict(Outer, {"xs": "ab"})
    with pytest.raises(SerdeError, match=r"Inner\.xs"):
        from_json(Outer, '{"xs": "ab"}')


def test_sequence_error_uses_field_name_with_naming_case() -> None:
    @serde(rename_all="camelcase")
    class R:
        my_items: list[list[str]]

    assert from_dict(R, {"myItems": [["a"]]}) == R([["a"]])
    # The outer field and its inner elements report the Python field name.
    with pytest.raises(SerdeError, match=r"R\.my_items"):
        from_dict(R, {"myItems": "ab"})
    with pytest.raises(SerdeError, match=r"R\.my_items"):
        from_dict(R, {"myItems": ["ab"]})
    with pytest.raises(SerdeError, match=r"R\.my_items"):
        from_json(R, '{"myItems": ["ab"]}')


def test_sequence_error_uses_field_name_not_alias() -> None:
    @serde
    class R:
        xs: list[str] = field(alias=["xs_alias"])  # type: ignore

    assert from_dict(R, {"xs_alias": ["a"]}) == R(["a"])
    with pytest.raises(SerdeError, match=r"R\.xs"):
        from_dict(R, {"xs": "ab"})


def test_nested_optional_sequence_rejects_str() -> None:
    @serde
    class Foo:
        opt_in: list[Optional[list[str]]]

    assert from_dict(Foo, {"opt_in": [["a"], None]}) == Foo([["a"], None])
    with pytest.raises(SerdeError, match=r"Foo\.opt_in"):
        from_dict(Foo, {"opt_in": ["ab"]})
