# pyright: reportInvalidTypeForm=false

import dataclasses
import datetime
import decimal
import enum
import pathlib
import uuid
from collections import OrderedDict, deque
from typing import Any, Optional, Union

import pytest

import serde

from .common import format_dict, format_tuple, formats_except


def test_skip_serializing_only() -> None:
    @serde.serde
    class Foo:
        a: int
        secret: str = serde.field(skip_serializing=True)

    f = Foo(1, "top")
    assert serde.to_dict(f) == {"a": 1}

    restored = serde.from_dict(Foo, {"a": 1, "secret": "reveal"})
    assert restored.a == 1
    assert restored.secret == "reveal"


def test_skip_deserializing_only_defaults_used() -> None:
    @serde.serde
    class Foo:
        a: int
        cached: int = serde.field(default=10, skip_deserializing=True)

    restored = serde.from_dict(Foo, {"a": 1, "cached": 99})
    assert dataclasses.asdict(restored) == {"a": 1, "cached": 10}
    assert serde.to_dict(restored) == {"a": 1, "cached": 10}


def test_skip_both_behaves_like_skip() -> None:
    @serde.serde
    class Foo:
        a: int
        temp: int = serde.field(default=5, skip_serializing=True, skip_deserializing=True)

    f = Foo(1, 7)
    assert serde.to_dict(f) == {"a": 1}

    restored = serde.from_dict(Foo, {"a": 1, "temp": 999})
    assert restored.temp == 5


def test_deny_unknown_fields_allows_skip_deserializing() -> None:
    @serde.serde(deny_unknown_fields=True)
    class Foo:
        a: int
        shadow: int = serde.field(default=0, skip_deserializing=True)

    restored = serde.from_dict(Foo, {"a": 10, "shadow": 123})
    assert restored.a == 10
    assert restored.shadow == 0


def test_tuple_serialization_and_deserialization() -> None:
    @serde.serde
    class Foo:
        a: int
        b: int = serde.field(default=2, skip_serializing=True)

    assert serde.to_tuple(Foo(1, 3)) == (1,)

    @serde.serde
    class Bar:
        a: int
        b: int = serde.field(default=5, skip_deserializing=True)

    assert serde.to_tuple(Bar(1, 7)) == (1, 7)
    assert serde.from_tuple(Bar, (1,)) == Bar(1, 5)


def test_skip_deserializing_requires_default() -> None:
    with pytest.raises(serde.SerdeError):

        @serde.serde
        class Foo:
            a: int = serde.field(skip_deserializing=True)


@serde.serde
class Leaf:
    x: int
    hidden: int = serde.field(default=7, skip=True)


@serde.serde
class Creds:
    user: str
    password: str = serde.field(default="", skip=True)
    leaf: Leaf = serde.field(default_factory=lambda: Leaf(0), flatten=True)


@serde.serde
class Login:
    ok: bool
    creds: Creds = serde.field(flatten=True)


@serde.serde
class OptionalLogin:
    ok: bool
    creds: Optional[Creds] = serde.field(default=None, flatten=True)


@pytest.mark.parametrize("cls", [Login, OptionalLogin])
def test_skip_in_flattened_dataclass(cls: Any) -> None:
    login = cls(True, Creds("bob", "hunter2", Leaf(1, 2)))
    assert serde.to_dict(login) == {"ok": True, "user": "bob", "x": 1}


@pytest.mark.parametrize("se,de", formats_except(format_tuple))
@pytest.mark.parametrize("cls", [Login, OptionalLogin])
def test_skip_in_flattened_dataclass_round_trip(cls: Any, se: Any, de: Any) -> None:
    login = cls(True, Creds("bob", "hunter2", Leaf(1, 2)))
    assert de(cls, se(login)) == cls(True, Creds("bob", leaf=Leaf(1)))


def test_skip_flattened_dataclass_in_flattened_dataclass() -> None:
    @serde.serde
    class Mid:
        a: int
        leaf: Leaf = serde.field(default_factory=lambda: Leaf(0), flatten=True, skip=True)

    @serde.serde
    class Top:
        mid: Mid = serde.field(flatten=True)

    assert serde.to_dict(Top(Mid(1, Leaf(2)))) == {"a": 1}


def test_skipped_key_of_flattened_dataclass_with_default() -> None:
    @serde.serde
    class Child:
        a: int = 1
        s: int = serde.field(default=2, skip=True)

    @serde.serde
    class Parent:
        child: Child = serde.field(default_factory=Child, flatten=True)

    assert serde.to_dict(Parent(Child(5, 6))) == {"a": 5}
    assert serde.from_dict(Parent, {"a": 5}) == Parent(Child(5, 2))
    assert serde.from_dict(Parent, {"a": 5, "s": 6}) == Parent(Child(5, 2))
    assert serde.from_dict(Parent, {}) == Parent()


def test_skipped_key_of_flattened_dataclass_does_not_overwrite() -> None:
    @serde.serde
    class Parent:
        hidden: int
        leaf: Leaf = serde.field(flatten=True)

    assert serde.to_dict(Parent(1, Leaf(2, 3))) == {"hidden": 1, "x": 2}


def test_skipped_field_of_flattened_dataclass_is_not_converted() -> None:
    class Unsupported:
        pass

    @serde.serde
    class Child:
        name: str
        value: Optional[Unsupported] = serde.field(default=None, skip=True)

    @serde.serde
    class Parent:
        id: int
        child: Child = serde.field(flatten=True)

    assert serde.to_dict(Parent(1, Child("x", Unsupported()))) == {"id": 1, "name": "x"}
    assert serde.to_tuple(Parent(1, Child("x", Unsupported()))) == (1, "x")


def test_all_fields_of_flattened_dataclass_skipped() -> None:
    @serde.serde
    class Leaf:
        a: int = serde.field(default=1, skip=True)

    @serde.serde
    class Mid:
        leaf: Leaf = serde.field(default_factory=Leaf, flatten=True)
        b: int = 2

    @serde.serde
    class Top:
        leaf: Leaf = serde.field(default_factory=Leaf, flatten=True)
        mid: Mid = serde.field(default_factory=Mid, flatten=True)

    assert serde.to_dict(Top()) == {"b": 2}
    top = Top(mid=Mid(b=3))
    assert serde.to_tuple(top) == ((), (), 3)
    assert serde.from_tuple(Top, serde.to_tuple(top)) == top


@serde.serde
class Account:
    user: str
    password: str = serde.field(default="", skip_serializing=True)
    note: str = serde.field(default="", skip_if_false=True)
    level: int = serde.field(default=1, skip_if_default=True)


@serde.serde
class Session:
    # The same names as in Account, with other predicates.
    level: int = serde.field(default=7, skip_if_default=True)
    account: Account = serde.field(default_factory=lambda: Account("nobody"), flatten=True)


@serde.serde
class OptionalSession:
    id: int
    account: Optional[Account] = serde.field(default=None, flatten=True)


@serde.serde
class OuterSession:
    session: OptionalSession = serde.field(flatten=True)


def test_skip_serializing_and_skip_if_in_flattened_dataclass() -> None:
    hidden = Account("bob", "hunter2")
    shown = Account("bob", "hunter2", "hi", 2)
    assert serde.to_dict(OptionalSession(1, hidden)) == {"id": 1, "user": "bob"}
    assert serde.to_dict(OptionalSession(1, None)) == {"id": 1}
    expected = {"id": 1, "user": "bob", "note": "hi", "level": 2}
    assert serde.to_dict(OptionalSession(1, shown)) == expected
    assert serde.to_dict(OuterSession(OptionalSession(1, shown))) == expected
    assert serde.to_dict(OuterSession(OptionalSession(1, hidden))) == {"id": 1, "user": "bob"}
    assert "hunter2" not in serde.to_tuple(OptionalSession(1, shown))


def test_skip_if_of_flattened_dataclass_uses_its_own_predicate() -> None:
    @serde.serde
    class Inner:
        level: int = serde.field(default=1, skip_if_default=True)

    @serde.serde
    class Outer:
        inner: Inner = serde.field(flatten=True)
        other: int = 0

    @serde.serde
    class SameName:
        level: Inner = serde.field(flatten=True)

    assert serde.to_dict(Outer(Inner(1))) == {"other": 0}
    assert serde.to_dict(Outer(Inner(7))) == {"level": 7, "other": 0}
    assert serde.to_dict(SameName(Inner(1))) == {}
    assert serde.to_dict(SameName(Inner(7))) == {"level": 7}
    # The predicate of Session.level is `== 7`, the one of Account.level is `== 1`.
    assert serde.to_dict(Session(7, Account("bob", level=1))) == {"user": "bob"}
    assert serde.to_dict(Session(7, Account("bob", level=7))) == {"user": "bob", "level": 7}


@pytest.mark.parametrize("se,de", formats_except(format_tuple))
def test_skip_serializing_and_skip_if_in_flattened_dataclass_round_trip(se: Any, de: Any) -> None:
    for account in [Account("bob"), Account("bob", note="hi"), Account("bob", level=2)]:
        assert de(OptionalSession, se(OptionalSession(1, account))) == OptionalSession(1, account)
    # The other values must not be replaced by the default of `account`.
    session = Session(7, Account("bob", note="hi"))
    assert de(Session, se(session)) == session


@serde.serde
class Scaled:
    b: int
    # `skip_if` gets the value from `serializer`, as for a field that is not flattened.
    a: int = serde.field(
        default=0,
        serializer=lambda v: v * 10,
        deserializer=lambda v: v // 10,
        skip_if=lambda v: v == 0 or v == 70,
    )


@serde.serde
class ScaledHolder:
    inner: Scaled = serde.field(flatten=True)
    c: int = 5


@serde.serde
class OptionalScaledHolder:
    inner: Optional[Scaled] = serde.field(default=None, flatten=True)


@serde.serde
class OuterScaledHolder:
    holder: ScaledHolder = serde.field(flatten=True)


def test_serializer_and_skip_if_in_flattened_dataclass() -> None:
    assert serde.to_dict(Scaled(2, 3)) == {"b": 2, "a": 30}
    assert serde.to_dict(Scaled(2, 0)) == {"b": 2}
    assert serde.to_dict(Scaled(2, 7)) == {"b": 2}

    assert serde.to_dict(ScaledHolder(Scaled(2, 3))) == {"b": 2, "a": 30, "c": 5}
    assert serde.to_dict(ScaledHolder(Scaled(2, 0))) == {"b": 2, "c": 5}
    assert serde.to_dict(ScaledHolder(Scaled(2, 7))) == {"b": 2, "c": 5}

    assert serde.to_dict(OptionalScaledHolder(Scaled(2, 3))) == {"b": 2, "a": 30}
    assert serde.to_dict(OptionalScaledHolder(Scaled(2, 7))) == {"b": 2}
    assert serde.to_dict(OptionalScaledHolder(None)) == {}

    assert serde.to_dict(OuterScaledHolder(ScaledHolder(Scaled(2, 3)))) == {
        "b": 2,
        "c": 5,
        "a": 30,
    }
    assert serde.to_dict(OuterScaledHolder(ScaledHolder(Scaled(2, 7)))) == {"b": 2, "c": 5}

    # A tuple has one item for each field, so `skip_if` doesn't apply.
    assert serde.to_tuple(ScaledHolder(Scaled(2, 3))) == (2, 30, 5)
    assert serde.to_tuple(ScaledHolder(Scaled(2, 7))) == (2, 70, 5)


@pytest.mark.parametrize("se,de", formats_except(format_tuple))
def test_serializer_and_skip_if_in_flattened_dataclass_round_trip(se: Any, de: Any) -> None:
    for a in [0, 3]:
        holder = ScaledHolder(Scaled(2, a))
        assert de(ScaledHolder, se(holder)) == holder
        optional = OptionalScaledHolder(Scaled(2, a))
        assert de(OptionalScaledHolder, se(optional)) == optional
        outer = OuterScaledHolder(holder)
        assert de(OuterScaledHolder, se(outer)) == outer
    # A skipped value comes back as the default.
    holder = ScaledHolder(Scaled(2, 7))
    assert de(ScaledHolder, se(holder)) == ScaledHolder(Scaled(2, 0))
    assert de(OptionalScaledHolder, se(OptionalScaledHolder(None))) == OptionalScaledHolder(None)


def test_flattened_dataclass_with_only_omittable_fields() -> None:
    @serde.serde
    class Inner:
        a: int = serde.field(default=0, skip_if_default=True)
        b: int = serde.field(default=0, skip_if_default=True)

    @serde.serde
    class Outer:
        inner: Inner = serde.field(default_factory=Inner, flatten=True)

    for obj in [Outer(), Outer(Inner(1, 0)), Outer(Inner(0, 2))]:
        assert serde.from_dict(Outer, serde.to_dict(obj)) == obj


@serde.serde
class Member:
    name: str
    role: str = serde.field(default="user", skip_deserializing=True)
    title: str = ""


@serde.serde
class Group:
    member: Member = serde.field(flatten=True)
    size: int


def test_from_tuple_does_not_fill_skipped_field() -> None:
    # The item of `role` is ignored.
    assert serde.from_tuple(Member, ("bob", "admin", "Dr")) == Member("bob", "user", "Dr")
    # A tuple without the item of `role`.
    assert serde.from_tuple(Member, ("bob", "admin")) == Member("bob", "user", "admin")
    group = Group(Member("bob", "admin", "Dr"), 3)
    assert serde.from_tuple(Group, serde.to_tuple(group)) == Group(Member("bob", "user", "Dr"), 3)


def test_from_msgpack_unnamed_does_not_fill_skipped_field() -> None:
    from serde.msgpack import from_msgpack, to_msgpack

    data = to_msgpack(Member("bob", "admin", "Dr"), named=False)
    assert from_msgpack(Member, data, named=False) == Member("bob", "user", "Dr")


def test_from_tuple_skip_and_init_false() -> None:
    @serde.serde
    class Skip:
        a: int
        b: int = serde.field(default=5, skip=True)
        c: int = 9

    @serde.serde
    class InitFalse:
        a: int
        b: int = serde.field(default=5, init=False)
        c: int = 9

    assert serde.to_tuple(Skip(1, 2, 3)) == (1, 3)
    assert serde.from_tuple(Skip, (1, 3)) == Skip(1, 5, 3)
    assert serde.from_tuple(InitFalse, serde.to_tuple(InitFalse(1, 3))) == InitFalse(1, 3)
    assert serde.from_tuple(InitFalse, (1, 3)) == InitFalse(1, 3)


class Color(enum.Enum):
    RED = "red"
    BLUE = "blue"


def default_of(value: Any) -> dict[str, Any]:
    if type(value).__hash__ is None:
        return {"default_factory": lambda: value}
    return {"default": value}


@pytest.mark.parametrize("se,de", formats_except(format_tuple))
@pytest.mark.parametrize(
    "typ,default,other",
    [
        (Color, Color.RED, Color.BLUE),
        (datetime.datetime, datetime.datetime(2024, 1, 2), datetime.datetime(2025, 1, 2)),
        (datetime.date, datetime.date(2024, 1, 2), datetime.date(2025, 1, 2)),
        (decimal.Decimal, decimal.Decimal("1.5"), decimal.Decimal("2")),
        (pathlib.Path, pathlib.Path("a"), pathlib.Path("b")),
        (uuid.UUID, uuid.UUID(int=1), uuid.UUID(int=2)),
        (set[int], {1, 2}, {3}),
        (frozenset[str], frozenset({"a"}), frozenset({"b"})),
        (deque[int], deque([1]), deque([2])),
        (list[Color], [Color.RED], [Color.BLUE]),
        (tuple[Color, int], (Color.RED, 1), (Color.BLUE, 1)),
        (dict[str, Color], {"a": Color.RED}, {"a": Color.BLUE}),
        (Optional[Color], Color.RED, Color.BLUE),
        (Union[Color, int], Color.RED, 1),
    ],
)
def test_skip_if_default_of_converted_value(
    se: Any, de: Any, typ: Any, default: Any, other: Any
) -> None:
    @serde.serde
    class OnlyId:
        id: int

    @serde.serde
    class Field:
        id: int
        some_value: typ = serde.field(**default_of(default), skip_if_default=True)

    @serde.serde(skip_if_default=True, rename_all="camelcase", deny_unknown_fields=True)
    class Class:
        id: int
        some_value: typ = serde.field(**default_of(default))

    @serde.serde
    class Flattened:
        inner: Field = serde.field(flatten=True)

    @serde.serde
    class OptionalFlattened:
        inner: Optional[Field] = serde.field(default=None, flatten=True)

    only_id = se(OnlyId(1))
    for skipped in [
        Field(1),  # pyright: ignore[reportCallIssue]
        Class(1),  # pyright: ignore[reportCallIssue]
        Flattened(Field(1)),  # pyright: ignore[reportCallIssue]
        OptionalFlattened(Field(1)),  # pyright: ignore[reportCallIssue]
    ]:
        assert se(skipped) == only_id
        assert de(type(skipped), only_id) == skipped

    for written in [
        Field(1, other),
        Class(1, other),
        Flattened(Field(1, other)),
        OptionalFlattened(Field(1, other)),
    ]:
        assert se(written) != only_id
        assert de(type(written), se(written)) == written


KST = datetime.timezone(datetime.timedelta(hours=9))


@serde.serde
class Note:
    x: int
    text: str = dataclasses.field(default="", compare=False)


@pytest.mark.parametrize("se,de", formats_except(format_tuple))
@pytest.mark.parametrize(
    "typ,default,other",
    [
        (list[Union[Color, bool, int]], [Color.RED, 1], [Color.RED, True]),
        (set[Union[Color, bool, int]], {Color.RED, 1}, {Color.RED, True}),
        (
            list[Union[Color, decimal.Decimal]],
            [Color.RED, decimal.Decimal("1")],
            [Color.RED, decimal.Decimal("1.0")],
        ),
        (
            tuple[Color, datetime.datetime],
            (Color.RED, datetime.datetime(2024, 1, 1, tzinfo=datetime.UTC)),
            (Color.RED, datetime.datetime(2024, 1, 1, 9, tzinfo=KST)),
        ),
        (Note, Note(1, "a"), Note(1, "b")),
    ],
)
def test_skip_if_default_keeps_equal_value_that_differs(
    se: Any, de: Any, typ: Any, default: Any, other: Any
) -> None:
    @serde.serde
    class Foo:
        v: typ = serde.field(**default_of(default), skip_if_default=True)

    def show(value: Any) -> str:
        # The order of the items of a set changes from run to run.
        return repr(sorted(value, key=repr) if isinstance(value, set) else value)

    assert other == default
    assert show(de(Foo, se(Foo(other))).v) == show(other)
    assert serde.to_dict(Foo()) == {}  # pyright: ignore[reportCallIssue]


@pytest.mark.parametrize("se,de", formats_except(format_tuple))
@pytest.mark.parametrize(
    "typ,default,other",
    [
        (list[Note], [Note(1, "a")], [Note(1, "b")]),
        (dict[str, Note], {"k": Note(1, "a")}, {"k": Note(1, "b")}),
        (tuple[Note, ...], (Note(1, "a"),), (Note(1, "b"),)),
    ],
)
def test_skip_if_default_writes_containers_of_dataclasses(
    se: Any, de: Any, typ: Any, default: Any, other: Any
) -> None:
    @serde.serde
    class Foo:
        v: typ = serde.field(**default_of(default), skip_if_default=True)

    for value in [default, other]:
        assert "v" in serde.to_dict(Foo(value))
        assert repr(de(Foo, se(Foo(value)))) == repr(Foo(value))


@pytest.mark.parametrize("se,de", formats_except(format_dict, format_tuple))
def test_skip_if_default_with_a_factory_of_another_value(se: Any, de: Any) -> None:
    today = datetime.date(2024, 1, 1)

    @serde.serde(skip_if_default=True)
    class Log:
        day: datetime.date = serde.field(default_factory=lambda: today)

    s = se(Log())
    today = datetime.date(2024, 1, 2)
    assert de(Log, s) == Log(datetime.date(2024, 1, 1))


def test_skip_if_default_keeps_order_of_ordered_dict() -> None:
    @serde.serde(skip_if_default=True)
    class Foo:
        v: OrderedDict[str, Color] = serde.field(
            default_factory=lambda: OrderedDict(a=Color.RED, b=Color.BLUE)
        )

    foo = Foo(OrderedDict(b=Color.BLUE, a=Color.RED))
    assert serde.from_dict(Foo, serde.to_dict(foo)) == foo
    assert serde.to_dict(Foo()) == {}


def test_skip_if_default_of_values_with_numpy_arrays() -> None:
    np = pytest.importorskip("numpy")

    @serde.serde(skip_if_default=True)
    class Foo:
        # `==` of two such tuples raises an error, because `==` of two arrays is an array.
        pair: tuple[Color, np.ndarray] = (Color.RED, np.array([1, 2]))

    for array in [[1, 2], [1, 3]]:
        assert serde.to_dict(Foo((Color.RED, np.array(array)))) == {"pair": ("red", array)}


def test_skip_if_default_with_serializer() -> None:
    @serde.serde
    class Foo:
        # The default is compared with what `serializer` returns.
        a: int = serde.field(default=1, serializer=lambda v: v * 10, skip_if_default=True)

    assert serde.to_dict(Foo(1)) == {"a": 10}


def test_skip_if_default_does_not_use_the_value_for_other_predicates() -> None:
    @serde.serde(skip_if_default=True)
    class Foo:
        # A field-level predicate replaces the one of the class, and gets the serialized value.
        a: Color = serde.field(default=Color.RED, skip_if=lambda v: v == "blue")

    assert serde.to_dict(Foo(Color.RED)) == {"a": "red"}
    assert serde.to_dict(Foo(Color.BLUE)) == {}
