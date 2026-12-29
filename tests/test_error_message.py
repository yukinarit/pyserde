"""
Tests for the messages of `SerdeError` raised by deserialization.
"""

import collections
import datetime
import enum
import pickle
from collections.abc import Callable
from typing import Any, Generic, Optional, TypeVar, Union

import pytest

from serde import SerdeError, coerce, field, from_dict, from_tuple, serde
from tests.common import (
    FormatFuncs,
    all_formats,
    format_name,
    named_formats,
)

T = TypeVar("T")


def error_text(func: Callable[[], Any]) -> str:
    """
    Message of the exception raised by `func`. The text of an error from Python
    can differ by version, so the tests take it from Python.
    """
    with pytest.raises(Exception) as e:
        func()
    return str(e.value)


class Color(enum.Enum):
    RED = 1


BAD_DATETIME = error_text(lambda: datetime.datetime.fromisoformat("bad"))
BAD_ENUM = error_text(lambda: Color(9))


@serde
class Inner:
    v: int


@serde
class Outer:
    i: Inner


@serde
class Root:
    out: Outer


@serde
class Time:
    t: datetime.datetime


@serde
class TimeOuter:
    inner: Time


@serde
class TimeDefault:
    t: datetime.datetime = datetime.datetime(2020, 1, 1)


@serde
class Paint:
    color: Color


@serde
class Opt:
    o: Optional[Inner]


@serde
class OptTime:
    o: Optional[datetime.datetime] = None


@serde
class ListOf:
    xs: list[Time]


@serde
class SetOf:
    xs: set[datetime.datetime]


@serde
class FrozenSetOf:
    xs: frozenset[datetime.datetime]


@serde
class DequeOf:
    xs: collections.deque[Time]


@serde
class TupleOf:
    xs: tuple[Time, int]


@serde
class VariableTupleOf:
    xs: tuple[Time, ...]


@serde
class DictOf:
    xs: dict[str, Time]


@serde
class DefaultDictOf:
    xs: collections.defaultdict[str, list[Time]]


@serde
class CounterOf:
    xs: collections.Counter[Color]


@serde
class UnionOf:
    u: Union[int, datetime.datetime]


@serde
class UnionOuter:
    inner: UnionOf


@serde
class Box(Generic[T]):
    item: T


@serde
class BoxOuter:
    box: Box[Time]


@serde(rename_all="camelcase")
class Camel:
    start_time: datetime.datetime


@serde
class Renamed:
    t: datetime.datetime = field(rename="time")


@serde
class Alias:
    t: datetime.datetime = field(alias=["time", "at"])


@serde
class Flat:
    a: int
    time: Time = field(flatten=True)


@serde(deny_unknown_fields=True)
class Deny:
    b: int
    a: int


@serde
class DenyOuter:
    d: Deny


MISSING_V = "missing required field 'v' while deserializing Inner"
UNKNOWN = "unknown fields: ['y', 'z'] while deserializing Deny, expected one of ['a', 'b']"
BAD_UNION = (
    "Can not deserialize 'bad' of type str into Union[int, datetime], at {path}\n"
    "Reasons:\n"
    " Failed to deserialize into int: Not a type of int\n"
    f" Failed to deserialize into datetime: {BAD_DATETIME}"
)

# (type, input, message)
MESSAGES: list[tuple[Any, Any, str]] = [
    # The errors of a field
    (Inner, {}, MISSING_V),
    (Time, {"t": "bad"}, f"{BAD_DATETIME}, at Time.t"),
    (TimeDefault, {"t": "bad"}, f"{BAD_DATETIME}, at TimeDefault.t"),
    (Paint, {"color": 9}, f"{BAD_ENUM}, at Paint.color"),
    (Deny, {"a": 1, "b": 2, "z": 3, "y": 4}, UNKNOWN),
    # Nested classes
    (Outer, {"i": {}}, f"{MISSING_V}, at Outer.i"),
    (Outer, {"i": 3}, "Can not deserialize int into Inner, expected a mapping, at Outer.i"),
    (Root, {"out": {"i": {}}}, f"{MISSING_V}, at Root.out.i"),
    (TimeOuter, {"inner": {"t": "bad"}}, f"{BAD_DATETIME}, at TimeOuter.inner.t"),
    (DenyOuter, {"d": {"a": 1, "b": 2, "z": 3, "y": 4}}, f"{UNKNOWN}, at DenyOuter.d"),
    (Opt, {"o": {}}, f"{MISSING_V}, at Opt.o"),
    (OptTime, {"o": "bad"}, f"{BAD_DATETIME}, at OptTime.o"),
    # Containers
    (ListOf, {"xs": [{"t": "bad"}]}, f"{BAD_DATETIME}, at ListOf.xs.t"),
    (SetOf, {"xs": ["bad"]}, f"{BAD_DATETIME}, at SetOf.xs"),
    (FrozenSetOf, {"xs": ["bad"]}, f"{BAD_DATETIME}, at FrozenSetOf.xs"),
    (DequeOf, {"xs": [{"t": "bad"}]}, f"{BAD_DATETIME}, at DequeOf.xs.t"),
    (TupleOf, {"xs": [{"t": "bad"}, 1]}, f"{BAD_DATETIME}, at TupleOf.xs.t"),
    (VariableTupleOf, {"xs": [{"t": "bad"}]}, f"{BAD_DATETIME}, at VariableTupleOf.xs.t"),
    (DictOf, {"xs": {"k": {"t": "bad"}}}, f"{BAD_DATETIME}, at DictOf.xs.t"),
    (DefaultDictOf, {"xs": {"k": [{"t": "bad"}]}}, f"{BAD_DATETIME}, at DefaultDictOf.xs.t"),
    (CounterOf, {"xs": {9: 1}}, f"{BAD_ENUM}, at CounterOf.xs"),
    # Unions. The path is in the first line, because the reasons follow it.
    (UnionOf, {"u": "bad"}, BAD_UNION.format(path="UnionOf.u")),
    (UnionOuter, {"inner": {"u": "bad"}}, BAD_UNION.format(path="UnionOuter.inner.u")),
    # Generic classes
    (Box[Time], {"item": {"t": "bad"}}, f"{BAD_DATETIME}, at Box.item.t"),
    (
        BoxOuter,
        {"box": {}},
        "missing required field 'item' while deserializing Box, at BoxOuter.box",
    ),
    # The path has the names of the fields in Python, "missing" has the name in the data
    (Camel, {"startTime": "bad"}, f"{BAD_DATETIME}, at Camel.start_time"),
    (Camel, {}, "missing required field 'startTime' while deserializing Camel"),
    (Renamed, {"time": "bad"}, f"{BAD_DATETIME}, at Renamed.t"),
    (Renamed, {}, "missing required field 'time' while deserializing Renamed"),
    (Alias, {"at": "bad"}, f"{BAD_DATETIME}, at Alias.t"),
    (Alias, {}, "missing required field 't' while deserializing Alias"),
    (Flat, {"a": 1, "t": "bad"}, f"{BAD_DATETIME}, at Flat.time.t"),
    (Flat, {"a": 1}, "missing required field 't' while deserializing Time, at Flat.time"),
    # Top level types
    (Inner, None, "Can not deserialize NoneType into Inner, expected a mapping"),
    (list[Inner], [{"v": 1}, {}], MISSING_V),
    (list[Outer], [{"i": {}}], f"{MISSING_V}, at Outer.i"),
    (dict[str, Time], {"k": {"t": "bad"}}, f"{BAD_DATETIME}, at Time.t"),
    (Optional[Time], {"t": "bad"}, f"{BAD_DATETIME}, at Time.t"),
    (
        Union[int, datetime.datetime],
        "bad",
        BAD_UNION.format(path="").replace(", at \n", ".\n"),
    ),
]


@pytest.mark.parametrize("typ,data,message", MESSAGES)
def test_from_dict_message(typ: Any, data: Any, message: str) -> None:
    with pytest.raises(SerdeError) as e:
        from_dict(typ, data)
    assert str(e.value) == message


@pytest.mark.parametrize(
    "typ,data,message",
    [
        (Time, ("bad",), f"{BAD_DATETIME}, at Time.t"),
        (Paint, (9,), f"{BAD_ENUM}, at Paint.color"),
        (TimeOuter, (("bad",),), f"{BAD_DATETIME}, at TimeOuter.inner.t"),
        (ListOf, ([("bad",)],), f"{BAD_DATETIME}, at ListOf.xs.t"),
        (UnionOf, ("bad",), BAD_UNION.format(path="UnionOf.u")),
        (Inner, (), f"{error_text(lambda: ()[0])}, at Inner.v"),  # type: ignore[misc]
        (list[Time], [("bad",)], f"{BAD_DATETIME}, at Time.t"),
    ],
)
def test_from_tuple_message(typ: Any, data: Any, message: str) -> None:
    with pytest.raises(SerdeError) as e:
        from_tuple(typ, data)
    assert str(e.value) == message


@serde
class RawTime:
    t: str


@serde
class RawTimeOuter:
    inner: RawTime


@serde
class Empty:
    pass


@serde
class EmptyOuter:
    i: Empty


def format_ids(formats: FormatFuncs) -> list[str]:
    return [format_name(se) for se, _ in formats]


@pytest.mark.parametrize("se,de", all_formats, ids=format_ids(all_formats))
def test_message_all_formats(se: Callable[..., Any], de: Callable[..., Any]) -> None:
    with pytest.raises(SerdeError) as e:
        de(TimeOuter, se(RawTimeOuter(RawTime("bad"))))
    assert str(e.value) == f"{BAD_DATETIME}, at TimeOuter.inner.t"


@pytest.mark.parametrize("se,de", named_formats, ids=format_ids(named_formats))
def test_missing_field_message_named_formats(
    se: Callable[..., Any], de: Callable[..., Any]
) -> None:
    with pytest.raises(SerdeError) as e:
        de(Outer, se(EmptyOuter(Empty())))
    assert str(e.value) == f"{MISSING_V}, at Outer.i"


def test_beartype_message() -> None:
    # The error of beartype has the names of the class and the field already.
    direct = error_text(lambda: Inner("x"))  # type: ignore[arg-type]
    assert error_text(lambda: from_dict(Inner, {"v": "x"})) == direct
    assert (
        error_text(lambda: from_dict(Outer, {"i": {"v": "x"}}))
        == f"{direct.removesuffix('.')}, at Outer.i"
    )


def test_coerce_message() -> None:
    @serde(type_check=coerce)
    class Foo:
        n: int

    @serde
    class Bar:
        foo: Foo

    # The error of coerce has the names of the class and the field already.
    message = error_text(lambda: from_dict(Foo, {"n": "x"}))
    assert message.startswith("failed to coerce the field Foo.n value x into int: ")
    assert ", at " not in message
    assert error_text(lambda: from_dict(Bar, {"foo": {"n": "x"}})) == f"{message}, at Bar.foo"


def test_key_error_is_not_missing_field() -> None:
    def lookup(value: str) -> int:
        return {"one": 1}[value]

    @serde
    class Foo:
        n: int = field(deserializer=lookup)

    @serde
    class Aliased:
        n: int = field(deserializer=lookup, alias=["m"])

    assert from_dict(Foo, {"n": "one"}) == Foo(1)
    for cls, data in [(Foo, {"n": "two"}), (Aliased, {"n": "two"}), (Aliased, {"m": "two"})]:
        with pytest.raises(SerdeError) as e:
            from_dict(cls, data)
        assert str(e.value) == f"KeyError: 'two', at {cls.__name__}.n"

    with pytest.raises(SerdeError) as e:
        from_dict(Foo, {})
    assert str(e.value) == "missing required field 'n' while deserializing Foo"


class MyError(Exception):
    pass


@serde
class Checked:
    v: int

    def __post_init__(self) -> None:
        raise MyError("invalid value")


@serde
class CheckedOuter:
    c: Checked
    cs: list[Checked] = field(default_factory=list)


def test_user_error_is_unchanged() -> None:
    for func in (
        lambda: from_dict(Checked, {"v": 1}),
        lambda: from_dict(CheckedOuter, {"c": {"v": 1}}),
        lambda: from_tuple(CheckedOuter, ((1,), [])),
    ):
        with pytest.raises(MyError) as e:
            func()
        assert str(e.value) == "invalid value"


def test_shared_error_does_not_collect_paths() -> None:
    error = SerdeError("not allowed")

    def reject(value: Any) -> int:
        raise error

    @serde
    class Foo:
        n: int = field(deserializer=reject)

    for _ in range(2):
        assert error_text(lambda: from_dict(Foo, {"n": 1})) == "not allowed, at Foo.n"
    assert str(error) == "not allowed"


def test_serde_error_pickle() -> None:
    assert str(SerdeError("text")) == "text"
    assert str(SerdeError()) == ""

    with pytest.raises(SerdeError) as e:
        from_dict(TimeOuter, {"inner": {"t": "bad"}})
    restored = pickle.loads(pickle.dumps(e.value))
    assert str(restored) == f"{BAD_DATETIME}, at TimeOuter.inner.t"
