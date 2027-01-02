"""
Tests for flatten attribute.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Any, Generic, Literal, Optional, TypeVar, Union

from plum import dispatch
import pytest

from serde import (
    ClassSerializer,
    SerdeError,
    deserialize,
    field,
    from_dict,
    from_tuple,
    serde,
    serialize,
    to_dict,
    to_tuple,
)
from serde.json import from_json, to_json
from serde.msgpack import from_msgpack, to_msgpack
from serde.toml import from_toml, to_toml
from serde.yaml import from_yaml, to_yaml

from .common import all_formats, format_toml, format_tuple, formats_except


def test_flatten_simple() -> None:
    @serde
    class Bar:
        c: float
        d: bool

    @serde
    class Foo:
        a: int
        b: str
        bar: Bar = field(flatten=True)

    f = Foo(a=10, b="foo", bar=Bar(c=100.0, d=True))
    s = '{"a":10,"b":"foo","c":100.0,"d":true}'
    assert to_json(f) == s
    assert from_json(Foo, s) == f


def test_flatten_custom_field_serializer() -> None:
    # A custom field serializer on a flattened dataclass's field must be in
    # scope of the enclosing class's generated serializer (#453).
    @serde
    class Child:
        value: int = field(serializer=str)

    @serde
    class Parent:
        child: Child = field(flatten=True)

    assert to_json(Parent(child=Child(value=3))) == '{"value":"3"}'

    # also works through a nested flatten
    @serde
    class GrandParent:
        parent: Parent = field(flatten=True)

    assert to_json(GrandParent(parent=Parent(child=Child(value=7)))) == '{"value":"7"}'


@pytest.mark.parametrize("se,de", all_formats)
def test_flatten(se: Any, de: Any) -> None:
    @serde
    class Baz:
        e: list[int]
        f: dict[str, str]

    @serde
    class Bar:
        c: float
        d: bool
        baz: Baz = field(flatten=True)

    @serde
    class Foo:
        a: int
        b: str
        bar: Bar = field(flatten=True)

    f = Foo(a=10, b="foo", bar=Bar(c=100.0, d=True, baz=Baz([1, 2], {"a": "10"})))
    assert de(Foo, se(f)) == f


@pytest.mark.parametrize("se,de", all_formats)
def test_flatten_optional(se: Any, de: Any) -> None:
    @serde
    class Bar:
        c: float
        d: bool

    @serde
    class Foo:
        a: int
        b: str
        bar: Optional[Bar] = field(flatten=True)

    f = Foo(a=10, b="foo", bar=Bar(c=100.0, d=True))
    assert de(Foo, se(f)) == f


@pytest.mark.parametrize("se,de", all_formats)
def test_flatten_optional_with_default(se: Any, de: Any) -> None:
    @serde
    class Bar:
        c: float
        d: bool

    @serde
    class Foo:
        a: int
        b: str
        bar: Optional[Bar] = field(default=None, flatten=True)

    f = Foo(a=10, b="foo", bar=Bar(c=100.0, d=True))
    assert de(Foo, se(f)) == f

    assert from_dict(Foo, {"a": 10, "b": "foo"}) == Foo(a=10, b="foo", bar=None)


@pytest.mark.parametrize(
    "se,de",
    [(to_dict, from_dict), (to_json, from_json), (to_msgpack, from_msgpack), (to_yaml, from_yaml)],
)
def test_flatten_optional_none(se: Any, de: Any) -> None:
    @serde
    class Bar:
        c: float
        d: bool

    @serde
    class Single:
        e: Optional[int]

    @serde
    class Foo:
        a: int
        bar: Optional[Bar] = field(default=None, flatten=True)
        single: Optional[Single] = field(default=None, flatten=True)

    f = Foo(a=10)
    assert de(Foo, se(f)) == f
    assert to_dict(f) == {"a": 10}
    assert to_dict(Foo(a=1, single=Single(None))) == {"a": 1, "e": None}
    f = Foo(a=10, bar=Bar(c=1.0, d=False), single=Single(2))
    assert de(Foo, se(f)) == f


# Tuples do not support flatten, and TOML cannot write None.
flatten_none_formats = formats_except(format_tuple, format_toml)


@pytest.mark.parametrize("se,de", flatten_none_formats)
def test_flatten_optional_with_none_field(se: Any, de: Any) -> None:
    @serde
    class Bar:
        c: Optional[int]
        d: int

    @serde
    class Foo:
        a: int
        bar: Optional[Bar] = field(default=None, flatten=True)

    # A None field of the flattened dataclass must not turn the whole dataclass into None
    f = Foo(a=1, bar=Bar(c=None, d=2))
    assert de(Foo, se(f)) == f
    f = Foo(a=1, bar=Bar(c=3, d=2))
    assert de(Foo, se(f)) == f
    f = Foo(a=1)
    assert de(Foo, se(f)) == f


@pytest.mark.parametrize("se,de", flatten_none_formats)
def test_flatten_optional_with_rename_all_and_none_field(se: Any, de: Any) -> None:
    @serde(rename_all="pascalcase")
    class Inner:
        x_y: Optional[int]
        p_q: int

    @serde(rename_all="camelcase")
    class Outer:
        inner: Optional[Inner] = field(flatten=True, default=None)

    outer = Outer(Inner(None, 2))
    assert to_dict(outer) == {"XY": None, "PQ": 2}
    assert de(Outer, se(outer)) == outer


@pytest.mark.parametrize("se,de", flatten_none_formats)
def test_flatten_optional_with_renamed_field(se: Any, de: Any) -> None:
    @serde
    class Bar:
        c: Optional[int]
        d: int = field(rename="dd")

    @serde
    class Foo:
        a: int
        bar: Optional[Bar] = field(default=None, flatten=True)

    # The keys are the renamed ones, so a None field must not hide the dataclass
    f = Foo(a=1, bar=Bar(c=None, d=2))
    assert de(Foo, se(f)) == f


def test_flatten_optional_nested_rename_all() -> None:
    @serde
    class Leaf:
        value: int = field(alias=["v"])  # type: ignore

    @serde(rename_all="pascalcase")
    class Mid:
        value: Leaf = field(flatten=True)

    @serde
    class Top:
        mid: Optional[Mid] = field(flatten=True, default=None)

    top = Top(Mid(Leaf(2)))
    assert to_dict(top) == {"value": 2}
    assert from_dict(Top, {"value": 2}) == top
    assert from_dict(Top, {"v": 2}) == top


def test_flatten_optional_rename_all_skipped_key() -> None:
    @serde(rename_all="pascalcase")
    class Child:
        x: int
        hidden: int = field(skip=True, default=0)

    @serde(rename_all="pascalcase")
    class Parent:
        hidden: int
        child: Optional[Child] = field(flatten=True, default=None)

    # The parent's key alone must not cause a child to be constructed.
    assert from_dict(Parent, {"Hidden": 1}) == Parent(1)
    assert from_dict(Parent, {"Hidden": 1, "X": 2}) == Parent(1, Child(2))


def test_flatten_optional_key_skipped_only_on_input() -> None:
    @serde
    class Child:
        marker: int = field(default=1, skip_deserializing=True)

    @serde
    class Parent:
        child: Optional[Child] = field(flatten=True, default=None)

    parent = Parent(Child())
    assert to_dict(parent) == {"marker": 1}
    assert from_dict(Parent, {"marker": 1}) == parent


def test_flatten_default_with_partial_nested_input() -> None:
    @serde(rename_all="camelcase")
    class Leaf:
        x_y: int = 0
        z: int = 0

    @serde
    class Mid:
        leaf: Optional[Leaf] = field(flatten=True, default=None)

    @serde
    class Top:
        mid: Mid = field(flatten=True, default_factory=Mid)

    assert from_dict(Top, {"xY": 3}) == Top(Mid(Leaf(3, 0)))
    assert from_dict(Top, {}) == Top(Mid(None))


def test_flatten_optional_with_default_and_missing_key() -> None:
    @serde
    class Bar:
        c: Optional[int] = None
        d: int = 0

    @serde
    class Foo:
        a: int
        bar: Optional[Bar] = field(default=None, flatten=True)

    # One key of the flattened dataclass is enough to build it, the other one has its default
    assert from_dict(Foo, {"a": 1, "d": 2}) == Foo(a=1, bar=Bar(c=None, d=2))
    assert from_dict(Foo, {"a": 1, "c": 5}) == Foo(a=1, bar=Bar(c=5, d=0))
    # No key at all: the default of the field
    assert from_dict(Foo, {"a": 1}) == Foo(a=1, bar=None)


def test_flatten_optional_with_alias() -> None:
    @serde
    class Bar:
        c: Optional[int] = field(default=None, alias=["cc"])
        d: int = field(default=0, alias=["dd"])

    @serde
    class Foo:
        a: int
        bar: Optional[Bar] = field(default=None, flatten=True)

    assert from_dict(Foo, {"a": 1, "dd": 2}) == Foo(a=1, bar=Bar(c=None, d=2))
    assert from_dict(Foo, {"a": 1, "cc": 5}) == Foo(a=1, bar=Bar(c=5, d=0))


def test_flatten_optional_with_a_missing_required_key() -> None:
    @serde
    class Bar:
        c: Optional[int]
        d: int

    @serde
    class Foo:
        a: int
        bar: Optional[Bar] = field(default=None, flatten=True)

    # Some keys are there but a required one is not: an error, not a silent None
    with pytest.raises(SerdeError):
        from_dict(Foo, {"a": 1, "c": 5})


@pytest.mark.parametrize("se,de", all_formats)
def test_flatten_not_supported(se: Any, de: Any) -> None:
    @serde
    class Bar:
        pass

    with pytest.raises(SerdeError):

        @serde
        class Foo:
            bar: list[Bar] = field(flatten=True)


def test_flatten_default() -> None:
    @serde
    class Bar:
        c: float = field(default=0.0)
        d: bool = field(default=False)

    @serde
    class Foo:
        a: int
        b: str = field(default="foo")
        bar: Bar = field(flatten=True, default_factory=Bar)

    f = Foo(a=10, b="b", bar=Bar(c=100.0, d=True))
    assert from_json(Foo, to_json(f)) == f

    assert from_json(Foo, '{"a": 20}') == Foo(20, "foo", Bar())


def test_flatten_default_with_empty_input() -> None:
    @serde
    class Bar:
        c: float = field(default=0.0)
        d: bool = field(default=False)

    @serde
    class Foo:
        bar: Bar = field(flatten=True, default_factory=Bar)

    assert from_dict(Foo, {}) == Foo(bar=Bar())


def test_flatten_default_alias() -> None:
    @serde
    class Bar:
        a: float = field(default=0.0, alias=["aa"])  # type: ignore
        b: bool = field(default=False, alias=["bb"])  # type: ignore

    @serde
    class Foo:
        bar: Bar = field(flatten=True, default_factory=Bar)

    f = Foo(bar=Bar(100.0, True))
    assert from_json(Foo, to_json(f)) == f

    assert from_json(Foo, '{"aa": 20.0, "bb": false}') == Foo(Bar(20.0, False))


@pytest.mark.parametrize("se,de", all_formats)
def test_flatten_rename_alias_default(se: Any, de: Any) -> None:
    @serde
    class Inner:
        x: int = field(rename="xx", alias=["y"], default=0)  # type: ignore

    @serde
    class Outer:
        inner: Inner = field(flatten=True, default_factory=Inner)

    f = Outer(Inner(3))
    assert de(Outer, se(f)) == f
    assert to_dict(f) == {"xx": 3}
    assert from_dict(Outer, {"y": 4}) == Outer(Inner(4))
    assert from_dict(Outer, {"xx": 5, "y": 4}) == Outer(Inner(5))
    assert from_dict(Outer, {}) == Outer(Inner(0))


@pytest.mark.parametrize("se,de", all_formats)
def test_flatten_rename_alias(se: Any, de: Any) -> None:
    @serde
    class Inner:
        x: int = field(rename="xx", alias=["y"])  # type: ignore

    @serde
    class Outer:
        a: str
        inner: Inner = field(flatten=True)

    f = Outer("a", Inner(3))
    assert de(Outer, se(f)) == f
    assert from_dict(Outer, {"a": "a", "y": 4}) == Outer("a", Inner(4))
    with pytest.raises(SerdeError):
        from_dict(Outer, {"a": "a"})


def test_flatten_dict_simple() -> None:
    """Test basic flattened dict captures extra fields."""

    @serde
    class Foo:
        a: int
        b: str
        extra: dict[str, Any] = field(flatten=True, default_factory=dict)

    # Deserialization - extra fields captured
    s = '{"a": 10, "b": "foo", "c": 100.0, "d": true}'
    f = from_json(Foo, s)
    assert f.a == 10
    assert f.b == "foo"
    assert f.extra == {"c": 100.0, "d": True}

    # Serialization - extra fields merged back
    f2 = Foo(a=20, b="bar", extra={"x": 1, "y": "z"})
    s2 = to_json(f2)
    assert '"a":20' in s2
    assert '"b":"bar"' in s2
    assert '"x":1' in s2
    assert '"y":"z"' in s2


def test_flatten_dict_empty() -> None:
    """Test flattened dict when no extra fields."""

    @serde
    class Foo:
        a: int
        extra: dict[str, Any] = field(flatten=True, default_factory=dict)

    s = '{"a": 10}'
    f = from_json(Foo, s)
    assert f.a == 10
    assert f.extra == {}

    # Round-trip
    assert from_json(Foo, to_json(f)) == f


def test_flatten_dict_roundtrip() -> None:
    """Test serialization/deserialization roundtrip."""

    @serde
    class Foo:
        a: int
        extra: dict[str, Any] = field(flatten=True, default_factory=dict)

    original = Foo(a=10, extra={"x": 1, "y": [1, 2, 3], "z": {"nested": True}})
    s = to_json(original)
    restored = from_json(Foo, s)
    assert restored == original


def test_flatten_dict_with_dataclass() -> None:
    """Test flattened dict alongside flattened dataclass."""

    @serde
    class Inner:
        c: float
        d: bool

    @serde
    class Outer:
        a: int
        inner: Inner = field(flatten=True)
        extra: dict[str, Any] = field(flatten=True, default_factory=dict)

    s = '{"a": 10, "c": 1.5, "d": true, "unknown": "value"}'
    f = from_json(Outer, s)
    assert f.a == 10
    assert f.inner.c == 1.5
    assert f.inner.d is True
    assert f.extra == {"unknown": "value"}

    # Round-trip
    assert from_json(Outer, to_json(f)) == f


def test_flatten_dict_conflict_declared_wins() -> None:
    """Test that declared fields take precedence over flattened dict during serialization."""
    import json

    @serde
    class Foo:
        a: int
        extra: dict[str, Any] = field(flatten=True, default_factory=dict)

    # If extra contains 'a', the declared field 'a' should win
    f = Foo(a=10, extra={"a": 999, "b": 20})
    s = to_json(f)
    d = json.loads(s)
    assert d["a"] == 10  # Declared field wins
    assert d["b"] == 20


def test_flatten_dict_invalid_type_rejected() -> None:
    """Test that non dict[str, Any] is rejected."""
    # dict[int, str] should be rejected (key must be str)
    with pytest.raises(SerdeError):

        @serde
        class Foo1:
            extra: dict[int, str] = field(flatten=True)

    # dict[str, int] should be rejected (value must be Any)
    with pytest.raises(SerdeError):

        @serde
        class Foo2:
            extra: dict[str, int] = field(flatten=True)

    # list[str] should be rejected
    with pytest.raises(SerdeError):

        @serde
        class Foo3:
            extra: list[str] = field(flatten=True)


@pytest.mark.parametrize("se,de", all_formats)
def test_flatten_dict_all_formats(se: Any, de: Any) -> None:
    """Test flattened dict with all serialization formats."""

    @serde
    class Foo:
        a: int
        extra: dict[str, Any] = field(flatten=True, default_factory=dict)

    f = Foo(a=10, extra={"b": 20, "c": "hello"})
    assert de(Foo, se(f)) == f


def test_flatten_bare_dict() -> None:
    """Test that bare dict (without type parameters) also works for flatten."""

    @serde
    class Foo:
        a: int
        extra: dict = field(flatten=True, default_factory=dict)

    # Deserialization - extra fields captured
    s = '{"a": 10, "b": "foo", "c": 100.0, "d": true}'
    f = from_json(Foo, s)
    assert f.a == 10
    assert f.extra == {"b": "foo", "c": 100.0, "d": True}

    # Serialization - extra fields merged back
    f2 = Foo(a=20, extra={"x": 1, "y": "z"})
    s2 = to_json(f2)
    assert '"a":20' in s2
    assert '"x":1' in s2
    assert '"y":"z"' in s2


def test_flatten_deny_unknown_fields_excludes_parent_fields() -> None:
    @serde(deny_unknown_fields=True)
    class Inner:
        a: int

    @serde
    class Outer:
        b: int
        inner: Inner = field(flatten=True)

    assert from_dict(Outer, {"a": 1, "b": 2}) == Outer(b=2, inner=Inner(a=1))

    with pytest.raises(SerdeError):
        from_dict(Outer, {"a": 1, "b": 2, "unknown": 3})


def test_flatten_deny_unknown_child_with_parent_extra() -> None:
    @serde(deny_unknown_fields=True)
    class Inner:
        a: int

    @serde
    class Outer:
        b: int
        inner: Inner = field(flatten=True)
        extra: dict[str, Any] = field(flatten=True, default_factory=dict)

    assert from_dict(Outer, {"a": 1, "b": 2, "unknown": 3}) == Outer(
        b=2, inner=Inner(a=1), extra={"unknown": 3}
    )


def test_flatten_parent_and_child_extra_both_capture_unknowns() -> None:
    @serde
    class Inner:
        a: int
        child_extra: dict[str, Any] = field(flatten=True, default_factory=dict)

    @serde
    class Outer:
        b: int
        inner: Inner = field(flatten=True)
        parent_extra: dict[str, Any] = field(flatten=True, default_factory=dict)

    assert from_dict(Outer, {"a": 1, "b": 2, "unknown": 3}) == Outer(
        b=2,
        inner=Inner(a=1, child_extra={"unknown": 3}),
        parent_extra={"unknown": 3},
    )


def test_flatten_parent_and_grandchild_extra_both_capture_unknowns() -> None:
    @serde
    class Grand:
        a: int
        grand_extra: dict[str, Any] = field(flatten=True, default_factory=dict)

    @serde
    class Inner:
        grand: Grand = field(flatten=True)

    @serde
    class Outer:
        inner: Inner = field(flatten=True)
        parent_extra: dict[str, Any] = field(flatten=True, default_factory=dict)

    assert from_dict(Outer, {"a": 1, "unknown": 2}) == Outer(
        inner=Inner(grand=Grand(a=1, grand_extra={"unknown": 2})),
        parent_extra={"unknown": 2},
    )


def test_flatten_sibling_fields_do_not_leak_between_children() -> None:
    @serde(deny_unknown_fields=True)
    class Left:
        a: int

    @serde(deny_unknown_fields=True)
    class Right:
        b: int

    @serde
    class Outer:
        left: Left = field(flatten=True)
        right: Right = field(flatten=True)

    assert from_dict(Outer, {"a": 1, "b": 2}) == Outer(left=Left(a=1), right=Right(b=2))


@pytest.mark.parametrize("se,de", all_formats)
def test_flatten_generic(se: Any, de: Any) -> None:
    T = TypeVar("T")

    @serde
    @dataclass
    class Foo(Generic[T]):
        v: T

    @serde
    @dataclass
    class Bar(Generic[T]):
        foo: Foo[T] = field(flatten=True)

    bar = Bar[int](Foo[int](10))
    assert de(Bar[int], se(bar)) == bar


@pytest.mark.parametrize("se,de", all_formats)
def test_flatten_generic_dict_and_type_resolution(se: Any, de: Any) -> None:
    T = TypeVar("T")
    U = TypeVar("U")
    V = TypeVar("V")

    @serde
    @dataclass
    class Item:
        x: int

    @serde
    @dataclass
    class Foo(Generic[T]):
        v: T

    @serde
    @dataclass
    class Bar(Generic[T]):
        foo: Foo[T] = field(flatten=True)

    bar_int = Bar[int](Foo[int](10))
    assert to_dict(bar_int) == {"v": 10}
    assert de(Bar[int], se(bar_int)) == bar_int

    bar_item = Bar[Item](Foo[Item](Item(x=42)))
    assert to_dict(bar_item) == {"v": {"x": 42}}
    if se is not to_tuple:
        assert de(Bar[Item], se(bar_item)) == bar_item

    @serde
    @dataclass
    class Inner(Generic[T, U]):
        first: T
        second: U

    @serde
    @dataclass
    class Outer(Generic[U, V]):
        tag: U
        inner: Inner[V, U] = field(flatten=True)

    outer_pri = Outer[str, int](tag="ok", inner=Inner[int, str](first=7, second="s"))
    assert to_dict(outer_pri) == {"tag": "ok", "first": 7, "second": "s"}
    assert de(Outer[str, int], se(outer_pri)) == outer_pri

    outer_item = Outer[str, Item](tag="ok", inner=Inner[Item, str](first=Item(x=7), second="s"))
    assert to_dict(outer_item) == {"tag": "ok", "first": {"x": 7}, "second": "s"}
    if se is not to_tuple:
        assert de(Outer[str, Item], se(outer_item)) == outer_item

    @serde
    @dataclass
    class NonGeneric:
        a: int
        foo: Foo[str] = field(flatten=True)

    non_generic = NonGeneric(a=1, foo=Foo[str]("hi"))
    assert to_dict(non_generic) == {"a": 1, "v": "hi"}
    assert de(NonGeneric, se(non_generic)) == non_generic


def test_flatten_generic_nested_and_inner_types() -> None:
    T = TypeVar("T")

    class Color(Enum):
        RED = "red"

    @dataclass
    class Leaf(Generic[T]):
        v: T
        color: Color
        choice: Union[int, str]
        formatted: int = field(serializer=str)

    @serde
    @dataclass
    class Mid(Generic[T]):
        leaf: Leaf[T] = field(flatten=True)

    @serde
    @dataclass
    class Root(Generic[T]):
        name: str
        mid: Mid[T] = field(flatten=True)

    root = Root[int](
        name="r",
        mid=Mid[int](leaf=Leaf[int](v=5, color=Color.RED, choice="a", formatted=3)),
    )
    assert to_dict(root) == {
        "name": "r",
        "v": 5,
        "color": "red",
        "choice": "a",
        "formatted": "3",
    }
    assert (
        from_dict(
            Root[int],
            {"name": "r", "v": 5, "color": "red", "choice": "a", "formatted": 3},
        )
        == root
    )


@pytest.mark.parametrize("se,de", all_formats)
def test_flatten_generic_optional_and_default(se: Any, de: Any) -> None:
    T = TypeVar("T")
    U = TypeVar("U")

    @serde
    @dataclass
    class Item:
        x: int

    @serde
    @dataclass
    class Foo(Generic[T]):
        v: T

    @serde
    @dataclass
    class Pair(Generic[T, U]):
        first: T
        second: U

    @serde
    @dataclass
    class OptBar(Generic[T]):
        a: int
        foo: Optional[Foo[T]] = field(default=None, flatten=True)

    present_int = OptBar[int](a=1, foo=Foo[int](9))
    assert to_dict(present_int) == {"a": 1, "v": 9}
    assert de(OptBar[int], se(present_int)) == present_int

    absent_int = OptBar[int](a=1, foo=None)
    assert to_dict(absent_int) == {"a": 1}
    assert from_dict(OptBar[int], {"a": 1}) == absent_int
    if se is not to_tuple:
        assert de(OptBar[int], se(absent_int)) == absent_int

    present_item = OptBar[Item](a=1, foo=Foo[Item](Item(x=9)))
    assert to_dict(present_item) == {"a": 1, "v": {"x": 9}}
    if se is not to_tuple:
        assert de(OptBar[Item], se(present_item)) == present_item

    absent_item = OptBar[Item](a=1, foo=None)
    assert to_dict(absent_item) == {"a": 1}
    assert from_dict(OptBar[Item], {"a": 1}) == absent_item
    if se is not to_tuple:
        assert de(OptBar[Item], se(absent_item)) == absent_item

    assert to_dict(OptBar[Optional[int]](a=1, foo=Foo[Optional[int]](None))) == {"a": 1, "v": None}

    @serde
    @dataclass
    class MultiOptBar(Generic[T]):
        a: int
        foo: Optional[Foo[T]] = field(default=None, flatten=True)
        pair: Optional[Pair[T, str]] = field(default=None, flatten=True)

    multi_absent = MultiOptBar[int](a=1)
    assert to_dict(multi_absent) == {"a": 1}
    if se is not to_tuple:
        assert de(MultiOptBar[int], se(multi_absent)) == multi_absent

    multi_present = MultiOptBar[int](a=1, foo=Foo[int](2), pair=Pair[int, str](3, "ok"))
    assert de(MultiOptBar[int], se(multi_present)) == multi_present

    @serde
    @dataclass
    class DefaultFoo(Generic[T]):
        v: Optional[T] = None

    @serde
    @dataclass
    class DefaultBar(Generic[T]):
        a: int
        foo: DefaultFoo[T] = field(flatten=True, default_factory=DefaultFoo)

    assert from_dict(DefaultBar[int], {"a": 1}) == DefaultBar[int](a=1, foo=DefaultFoo(v=None))
    default_present = DefaultBar[int](a=1, foo=DefaultFoo(v=2))
    assert de(DefaultBar[int], se(default_present)) == default_present


@pytest.mark.parametrize("se,de", all_formats)
def test_flatten_generic_rename_all(se: Any, de: Any) -> None:
    T = TypeVar("T")

    @serde(rename_all="camelcase")
    @dataclass
    class Inner(Generic[T]):
        my_v: T

    @serde(rename_all="camelcase")
    @dataclass
    class Outer(Generic[T]):
        a_b: int
        inner: Inner[T] = field(flatten=True)

    outer = Outer[int](a_b=1, inner=Inner[int](my_v=2))
    assert to_dict(outer) == {"aB": 1, "myV": 2}
    assert de(Outer[int], se(outer)) == outer


@pytest.mark.parametrize("se,de", all_formats)
def test_flatten_inner_rename_all(se: Any, de: Any) -> None:
    # Flattened fields are named by the rename_all of their own class, as from_dict reads them
    @serde(rename_all="pascalcase")
    class Inner:
        x_y: int

    @serde
    class Plain:
        z_w: int

    @serde(rename_all="pascalcase")
    class Aliased:
        v_u: int = field(alias=["vu"])  # type: ignore
        skipped: int = field(skip=True, default=0)

    @serde(rename_all="camelcase", deny_unknown_fields=True)
    class Outer:
        a_b: int
        inner: Inner = field(flatten=True)
        plain: Optional[Plain] = field(flatten=True, default=None)

    outer = Outer(1, Inner(2), Plain(3))
    assert to_dict(outer) == {"aB": 1, "XY": 2, "z_w": 3}
    assert de(Outer, se(outer)) == outer

    @serde
    class Defaulted:
        inner: Inner = field(flatten=True, default_factory=lambda: Inner(0))

    assert to_dict(Defaulted(Inner(5))) == {"XY": 5}
    assert de(Defaulted, se(Defaulted(Inner(5)))) == Defaulted(Inner(5))
    assert from_dict(Defaulted, {}) == Defaulted(Inner(0))

    @serde
    class OptionalOuter:
        inner: Optional[Inner] = field(flatten=True, default=None)

    assert to_dict(OptionalOuter(Inner(5))) == {"XY": 5}
    assert de(OptionalOuter, se(OptionalOuter(Inner(5)))) == OptionalOuter(Inner(5))
    assert from_dict(OptionalOuter, {}) == OptionalOuter(None)

    @serde
    class AliasedOuter:
        aliased: Aliased = field(flatten=True, default_factory=lambda: Aliased(0))

    assert to_dict(AliasedOuter(Aliased(6))) == {"VU": 6}
    assert de(AliasedOuter, se(AliasedOuter(Aliased(6)))) == AliasedOuter(Aliased(6))
    assert from_dict(AliasedOuter, {"vu": 7}) == AliasedOuter(Aliased(7))
    assert from_dict(AliasedOuter, {}) == AliasedOuter(Aliased(0))

    @serde(rename_all="camelcase", deny_unknown_fields=True)
    class OuterWithPlain:
        a_b: int
        plain: Plain = field(flatten=True)

    outer_plain = OuterWithPlain(1, Plain(3))
    assert to_dict(outer_plain) == {"aB": 1, "z_w": 3}
    assert de(OuterWithPlain, se(outer_plain)) == outer_plain

    @serde(rename_all="pascalcase")
    class Deep:
        d_e: int

    @serde(rename_all="camelcase")
    class Mid:
        m_n: int
        deep: Deep = field(flatten=True)

    @serde(deny_unknown_fields=True)
    class Top:
        t_u: int
        mid: Mid = field(flatten=True)

    top = Top(1, Mid(2, Deep(3)))
    assert to_dict(top) == {"t_u": 1, "mN": 2, "DE": 3}
    assert de(Top, se(top)) == top


def test_flatten_skip_if_uses_inner_rename_all_at_each_level() -> None:
    @serde(rename_all="pascalcase")
    class Leaf:
        value_id: int = field(default=0, skip_if_default=True)
        enabled_flag: bool = field(default=False, skip_if_false=True)
        custom_value: int = field(default=0, skip_if=lambda value: value == 0)

    @serde(rename_all="camelcase")
    class Mid:
        leaf: Leaf = field(flatten=True, default_factory=Leaf)

    @serde(rename_all="snakecase", deny_unknown_fields=True)
    class Outer:
        mid: Mid = field(flatten=True, default_factory=Mid)

    # Every conditional field is omitted at its default value, while the empty
    # flattened object still round-trips through the outer default factory.
    empty = Outer()
    assert to_dict(empty) == {}
    assert from_dict(Outer, {}) == empty

    # Non-default values must use the Leaf class's PascalCase keys at both
    # flattening levels, then deserialize back to the same nested object.
    value = Outer(Mid(Leaf(value_id=7, enabled_flag=True, custom_value=9)))
    encoded = to_dict(value)
    assert encoded == {"ValueId": 7, "EnabledFlag": True, "CustomValue": 9}
    assert from_dict(Outer, encoded) == value

    # The outer deny_unknown_fields check must know the keys contributed by the
    # nested Leaf, and must reject an unrelated key.
    with pytest.raises(SerdeError):
        from_dict(Outer, {"ValueId": 7, "Unexpected": 1})


@pytest.mark.parametrize("se,de", all_formats)
def test_flatten_rename_all_more_inner_classes(se: Any, de: Any) -> None:
    # A plain dataclass has no rename_all, so its flattened fields keep their names
    @dataclass
    class PlainDataclass:
        some_value: int

    @serde(rename_all="camelcase", deny_unknown_fields=True)
    class WithPlain:
        outer_value: int
        plain: PlainDataclass = field(flatten=True)

    with_plain = WithPlain(1, PlainDataclass(2))
    assert to_dict(with_plain) == {"outerValue": 1, "some_value": 2}
    assert de(WithPlain, se(with_plain)) == with_plain

    @serde(rename_all="camelcase")
    class WithOptionalPlain:
        plain: Optional[PlainDataclass] = field(flatten=True, default=None)

    with_optional = WithOptionalPlain(PlainDataclass(3))
    assert to_dict(with_optional) == {"some_value": 3}
    assert de(WithOptionalPlain, se(with_optional)) == with_optional

    # rename of a field wins over the rename_all of both classes
    @serde(rename_all="pascalcase")
    class Renamed:
        some_value: int = field(rename="sv")
        other_value: int = 0

    @serde(rename_all="camelcase", deny_unknown_fields=True)
    class WithRenamed:
        renamed: Renamed = field(flatten=True)

    with_renamed = WithRenamed(Renamed(4, 5))
    assert to_dict(with_renamed) == {"sv": 4, "OtherValue": 5}
    assert de(WithRenamed, se(with_renamed)) == with_renamed

    # The same rename_all given to @serialize and @deserialize one by one
    @serialize(rename_all="camelcase")
    @deserialize(rename_all="camelcase")
    @dataclass
    class Split:
        some_value: int

    @serde(rename_all="pascalcase")
    class WithSplit:
        split: Split = field(flatten=True)

    with_split = WithSplit(Split(6))
    assert to_dict(with_split) == {"someValue": 6}
    assert de(WithSplit, se(with_split)) == with_split

    # A class with a flattened field, used in a list and an Optional of a third class
    @serde(rename_all="pascalcase")
    class Leaf:
        leaf_value: int

    @serde(rename_all="camelcase")
    class Branch:
        branch_value: int
        leaf: Leaf = field(flatten=True)

    @serde(rename_all="kebabcase")
    class Tree:
        tree_value: int
        branches: list[Branch]
        extra_branch: Optional[Branch] = None

    tree = Tree(7, [Branch(8, Leaf(9))], Branch(10, Leaf(11)))
    assert to_dict(tree) == {
        "tree-value": 7,
        "branches": [{"branchValue": 8, "LeafValue": 9}],
        "extra-branch": {"branchValue": 10, "LeafValue": 11},
    }
    assert de(Tree, se(tree)) == tree


@pytest.mark.parametrize("se,de", all_formats)
def test_flatten_generic_undecorated_literal(se: Any, de: Any) -> None:
    T = TypeVar("T")

    @dataclass
    class LitNested(Generic[T]):
        v: T
        kind: Literal["a", "b"]

    @serde
    @dataclass
    class NestedWrapper:
        lit: LitNested[int]

    nested = NestedWrapper(lit=LitNested(v=1, kind="a"))
    assert to_dict(nested) == {"lit": {"v": 1, "kind": "a"}}
    assert de(NestedWrapper, se(nested)) == nested
    with pytest.raises(SerdeError):
        from_dict(NestedWrapper, {"lit": {"v": 1, "kind": "c"}})

    @dataclass
    class LitFlat(Generic[T]):
        v: T
        kind: Literal["a", "b"]

    @serde
    @dataclass
    class FlattenedWrapper(Generic[T]):
        lit: LitFlat[T] = field(flatten=True)

    flat = FlattenedWrapper[int](lit=LitFlat(v=1, kind="b"))
    assert to_dict(flat) == {"v": 1, "kind": "b"}
    assert de(FlattenedWrapper[int], se(flat)) == flat
    with pytest.raises(SerdeError):
        from_dict(FlattenedWrapper[int], {"v": 1, "kind": "c"})


def test_flatten_generic_deny_unknown_fields_and_extra() -> None:
    T = TypeVar("T")

    @serde(deny_unknown_fields=True)
    @dataclass
    class Inner(Generic[T]):
        v: T

    @serde(deny_unknown_fields=True)
    @dataclass
    class StrictOuter(Generic[T]):
        a: int
        inner: Inner[T] = field(flatten=True)

    assert from_dict(StrictOuter[int], {"a": 1, "v": 2}) == StrictOuter[int](
        a=1, inner=Inner[int](v=2)
    )
    with pytest.raises(SerdeError):
        from_dict(StrictOuter[int], {"a": 1, "v": 2, "unknown": 3})

    @serde
    @dataclass
    class ExtraOuter(Generic[T]):
        a: int
        inner: Inner[T] = field(flatten=True)
        extra: dict[str, Any] = field(flatten=True, default_factory=dict)

    assert from_dict(ExtraOuter[int], {"a": 1, "v": 2, "unknown": 3}) == ExtraOuter[int](
        a=1, inner=Inner[int](v=2), extra={"unknown": 3}
    )


def test_flatten_non_dataclass_generic_rejected() -> None:
    T = TypeVar("T")

    class NotDataclass(Generic[T]):
        pass

    with pytest.raises(SerdeError):

        @serde
        class Bad(Generic[T]):
            x: NotDataclass[T] = field(flatten=True)


@serde
class FlatTupleInner:
    p: int
    q: Optional[int] = None


@serde
class FlatTupleOpt:
    v: Optional[FlatTupleInner] = field(default=None, flatten=True)
    z: str = "z"


@serde
class FlatTupleFirstOpt:
    c: Optional[int] = None
    d: int = 0


@serde
class FlatTupleOptFirst:
    v: Optional[FlatTupleFirstOpt] = field(default=None, flatten=True)
    z: str = "z"


@serde
class FlatTupleMid:
    m: int
    inner: Optional[FlatTupleInner] = field(default=None, flatten=True)


@serde
class FlatTupleOuter:
    mid: FlatTupleMid = field(flatten=True)
    tail: int = 9


@serde
class FlatTupleMulti:
    a: Optional[FlatTupleInner] = field(default=None, flatten=True)
    b: Optional[FlatTupleInner] = field(default=None, flatten=True)
    z: str = "z"


@serde(transparent=True)
class FlatTupleTransparent:
    v: Optional[FlatTupleInner] = field(default=None, flatten=True)


@serde
class FlatTupleSkipInner:
    a: int = field(default=1, skip=True)


@serde
class FlatTupleSkip:
    v: FlatTupleSkipInner = field(flatten=True)
    z: str = "z"


@serde
class FlatTupleOptSkip:
    v: Optional[FlatTupleSkipInner] = field(default=None, flatten=True)
    z: str = "z"


T = TypeVar("T")


@serde
class FlatTupleGenericInner(Generic[T]):
    p: T
    q: int


@serde
class FlatTupleGeneric:
    v: FlatTupleGenericInner[int] = field(flatten=True)
    z: str = "z"


@dataclass
class FlatTuplePlainInner:
    p: int
    q: int


@serde
class FlatTuplePlain:
    v: FlatTuplePlainInner = field(flatten=True)
    z: str = "z"


@serde
class FlatTupleKwOnly:
    v: FlatTupleInner = field(flatten=True, kw_only=True)
    y: int = field(kw_only=True, default=5)
    z: str = "z"


@pytest.mark.parametrize(
    "obj,expected",
    [
        (FlatTupleOpt(FlatTupleInner(2, 3), "a"), (2, 3, "a")),
        (FlatTupleOpt(FlatTupleInner(2, None), "a"), (2, None, "a")),
        (FlatTupleMulti(FlatTupleInner(1, 2), FlatTupleInner(3, 4), "z"), (1, 2, 3, 4, "z")),
        (FlatTupleOuter(FlatTupleMid(1, FlatTupleInner(2, 3)), tail=1), (1, 2, 3, 1)),
        (FlatTupleTransparent(FlatTupleInner(1, 2)), (1, 2)),
        (FlatTupleSkip(FlatTupleSkipInner(), "a"), ((), "a")),
        (FlatTupleOptSkip(FlatTupleSkipInner(), "a"), ((), "a")),
        (FlatTupleGeneric(FlatTupleGenericInner[int](1, 2), "a"), (1, 2, "a")),
        (FlatTuplePlain(FlatTuplePlainInner(1, 2), "a"), (1, 2, "a")),
        (FlatTupleKwOnly("a", v=FlatTupleInner(1, 2), y=3), (1, 2, 3, "a")),
    ],
)
def test_flatten_tuple_offsets_round_trip(obj: Any, expected: tuple[Any, ...]) -> None:
    assert to_tuple(obj) == expected
    assert from_tuple(type(obj), expected) == obj
    assert from_msgpack(type(obj), to_msgpack(obj, named=False), named=False) == obj


@pytest.mark.parametrize(
    "tup,expected",
    [
        ((None, "a"), FlatTupleOpt(None, "a")),
        ((None, "a"), FlatTupleOptFirst(None, "a")),
        ((None, None, "a"), FlatTupleMulti(None, None, "a")),
        ((None, "a"), FlatTupleOptSkip(None, "a")),
        (None, FlatTupleTransparent(None)),
    ],
)
def test_flatten_tuple_one_item_per_field(tup: Any, expected: Any) -> None:
    assert from_tuple(type(expected), tup) == expected


@pytest.mark.parametrize("se,de", formats_except(format_tuple))
def test_flatten_skip_none(se: Any, de: Any) -> None:
    @serde
    class Inner:
        c: Optional[int] = None
        d: int = 1

    @serde
    class Single:
        e: Optional[int] = None

    @serde
    class Outer:
        a: int
        inner: Inner = field(flatten=True)

    @serde
    class OuterOpt:
        a: int
        inner: Optional[Inner] = field(default=None, flatten=True)
        single: Optional[Single] = field(default=None, flatten=True)

    outer = Outer(1, Inner(None, 2))
    assert to_dict(outer, skip_none=True) == {"a": 1, "d": 2}
    assert de(Outer, se(outer, skip_none=True)) == outer

    opt = OuterOpt(1, Inner(None, 2), Single(None))
    assert to_dict(opt, skip_none=True) == {"a": 1, "d": 2}
    assert to_dict(OuterOpt(1, None, Single(None)), skip_none=True) == {"a": 1}
    assert de(OuterOpt, se(OuterOpt(1, Inner(None, 2), None), skip_none=True)) == OuterOpt(
        1, Inner(None, 2), None
    )


def test_flatten_skip_none_rename_all_and_generic() -> None:
    @serde(rename_all="pascalcase")
    class Inner:
        x_y: Optional[int] = None
        p_q: int = 2

    @serde(rename_all="camelcase", skip_if_none=True)
    class Outer:
        a_b: Optional[int] = None
        inner: Optional[Inner] = field(default=None, flatten=True)

    outer = Outer(a_b=None, inner=Inner(x_y=None, p_q=5))
    assert to_dict(outer, skip_none=True) == {"PQ": 5}
    assert to_toml(outer) == "PQ = 5\n"
    assert from_toml(Outer, to_toml(outer)) == outer

    G = TypeVar("G")

    @serde
    @dataclass
    class Box(Generic[G]):
        v: G

    @serde
    @dataclass
    class OptBox(Generic[G]):
        a: int
        box: Optional[Box[G]] = field(default=None, flatten=True)

    assert to_dict(OptBox[Optional[int]](1, Box[Optional[int]](None)), skip_none=True) == {"a": 1}


def test_flatten_nested_optional_and_nested_dict() -> None:
    @serde
    class Deep:
        x: Optional[int] = None
        y: int = 3

    @serde
    class Mid:
        c: int
        deep: Optional[Deep] = field(default=None, flatten=True)
        extra: dict[str, Any] = field(default_factory=dict, flatten=True)

    @serde
    class Top:
        a: int
        mid: Mid = field(flatten=True)

    top_none = Top(1, Mid(2, None))
    assert to_dict(top_none) == {"a": 1, "c": 2}
    assert to_dict(top_none, skip_none=True) == {"a": 1, "c": 2}
    assert from_dict(Top, to_dict(top_none)) == top_none

    top_full = Top(1, Mid(2, Deep(None, 4), {"k": "v"}))
    assert to_dict(top_full) == {"a": 1, "c": 2, "x": None, "y": 4, "k": "v"}
    assert to_dict(top_full, skip_none=True) == {"a": 1, "c": 2, "y": 4, "k": "v"}
    assert from_json(Top, to_json(top_full, skip_none=True)) == top_full


def test_flatten_custom_serializer_fallback() -> None:
    @serde
    class Inner:
        c: int
        d: int

    @serde
    class WithFieldSerializer:
        a: int
        inner: Inner = field(flatten=True, serializer=lambda v: (v.c * 10, v.d * 10))

    class InnerSerializer(ClassSerializer):
        @dispatch
        def serialize(self, value: Inner) -> tuple[int, int]:
            return (value.c * 10, value.d * 10)

    @serde(class_serializer=InnerSerializer())
    class WithClassSerializer:
        a: int
        inner: Inner = field(flatten=True)

    assert to_dict(WithFieldSerializer(1, Inner(2, 3))) == {"a": 1, "c": 20, "d": 30}
    assert to_dict(WithClassSerializer(1, Inner(2, 3))) == {"a": 1, "c": 20, "d": 30}


def test_flatten_field_skip_if() -> None:
    @serde
    class Inner:
        c: Optional[int] = None
        d: int = 1

    @serde
    class Outer:
        a: int
        inner: Inner = field(flatten=True, skip_if=lambda v: v.d == 0)

    assert to_dict(Outer(1, Inner(2, 0))) == {"a": 1}
    assert to_dict(Outer(1, Inner(2, 3))) == {"a": 1, "c": 2, "d": 3}
    assert to_dict(Outer(1, Inner(None, 3)), skip_none=True) == {"a": 1, "d": 3}
