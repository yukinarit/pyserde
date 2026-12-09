"""
Tests of serde.passthrough: to_json passes an object to orjson directly when the JSON is the
same as from to_dict, and takes the full path otherwise.
"""

import datetime
import decimal
import re
import enum
import uuid
from dataclasses import dataclass
from typing import Any, Generic, Literal, Optional, TypeVar, Union

import pytest
from plum import dispatch

from serde import (
    ClassSerializer,
    Untagged,
    add_serializer,
    coerce,
    disabled,
    field,
    serde,
    to_dict,
)
from serde.core import GLOBAL_CLASS_SERIALIZER
from serde.json import _passthrough, json_dumps, to_json

from .data import RecurContainer

pytest.importorskip("orjson")


def full(o: Any) -> str:
    """JSON from to_dict, as before serde.passthrough."""
    return json_dumps(to_dict(o, reuse_instances=False, convert_sets=True))


def check(o: Any, passthrough: bool) -> None:
    assert (_passthrough(o) is not None) is passthrough
    try:
        expected = full(o)
    except Exception as e:
        with pytest.raises(type(e), match=re.escape(str(e))):
            to_json(o)
        return
    assert to_json(o) == expected


class Color(enum.Enum):
    RED = "red"
    BLUE = "blue"


class Code(enum.IntEnum):
    OK = 200


class Mode(enum.StrEnum):
    A = "a"


class Perm(enum.Flag):
    R = 1
    W = 2


class Point(enum.Enum):
    ORIGIN = (0, 0)


@serde
class Leaf:
    x: int
    y: str


@serde
class Plain:
    i: int
    s: str
    f: float
    b: bool
    n: None
    o: Optional[int]
    u: Union[int, str]
    ou: Union[int, str, None]
    ol: Optional[list[Leaf]]
    lit: Literal["a", 1, True]
    li: list[int]
    lu: list[Union[int, str]]
    t: tuple[int, str]
    vt: tuple[int, ...]
    d: dict[str, Union[int, bool]]
    di: dict[int, str]


def plain(**kw: Any) -> Plain:
    args: dict[str, Any] = {
        "i": 1,
        "s": "s",
        "f": 1.5,
        "b": True,
        "n": None,
        "o": None,
        "u": "u",
        "ou": None,
        "ol": None,
        "lit": True,
        "li": [1, 2],
        "lu": [1, "a"],
        "t": (1, "a"),
        "vt": (1, 2, 3),
        "d": {"a": 1, "b": False},
        "di": {1: "a"},
    }
    args.update(kw)
    return Plain(**args)


@serde
class Stdlib:
    color: Color
    code: Code
    mode: Mode
    perm: Perm
    colors: list[Color]
    by_color: dict[Color, int]
    by_code: dict[Code, Color]
    dt: datetime.datetime
    dts: list[datetime.datetime]
    date: datetime.date
    time: datetime.time
    uid: uuid.UUID


def stdlib(**kw: Any) -> Stdlib:
    args: dict[str, Any] = {
        "color": Color.RED,
        "code": Code.OK,
        "mode": Mode.A,
        "perm": Perm.R | Perm.W,
        "colors": [Color.RED, Color.BLUE],
        "by_color": {Color.BLUE: 1},
        "by_code": {Code.OK: Color.RED},
        "dt": datetime.datetime(2020, 1, 2, 3, 4, 5, 6),
        "dts": [
            datetime.datetime(2020, 1, 1, tzinfo=datetime.UTC),
            datetime.datetime(1, 1, 1, tzinfo=datetime.timezone(datetime.timedelta(hours=-5))),
        ],
        "date": datetime.date(2020, 1, 2),
        "time": datetime.time(1, 2, 3, 4),
        "uid": uuid.UUID(int=1),
    }
    args.update(kw)
    return Stdlib(**args)


@serde
class Nested:
    leaf: Leaf
    leaves: list[Leaf]
    opt: Optional[Leaf]
    by_name: dict[str, Leaf]
    pair: tuple[Leaf, int]


@serde
@dataclass(slots=True)
class SlotsBase:
    a: int


@serde
@dataclass(slots=True)
class SlotsChild(SlotsBase):
    b: int


@serde
@dataclass(kw_only=True)
class KwOnly:
    b: int
    a: int


@serde
class Base:
    a: int


@serde
class Child(Base):
    b: int


@serde
class HasBase:
    base: Base


# @dataclass, since orjson serializes only a class with its own __dataclass_fields__.
@serde(rename_all="pascalcase")
@dataclass
class PascalChild(Base):
    pass


@serde(rename_all="pascalcase")
@dataclass
class PascalLeaf(Leaf):
    pass


@dataclass
class PlainChild(Base):
    c: int


def test_passthrough() -> None:
    check(plain(), True)
    check(plain(o=1, u=2, ou="a", ol=[Leaf(1, "a")], lit="a", vt=()), True)
    check(stdlib(), True)
    leaf = Leaf(1, "a")
    check(Nested(leaf, [leaf, Leaf(2, "b")], None, {"a": leaf}, (leaf, 1)), True)
    check(Nested(leaf, [], leaf, {}, (leaf, 1)), True)
    check(RecurContainer([RecurContainer([], {})], {"c": RecurContainer([], {})}), True)
    check(SlotsChild(1, 2), True)
    check(KwOnly(b=1, a=2), True)
    check(Child(1, 2), True)
    check(HasBase(Base(1)), True)
    # A str subclass, which to_dict passes as is too.
    check(plain(s=Mode.A), True)


def test_wrong_value_falls_back() -> None:
    """
    A value that orjson may serialize differently than to_dict takes the full path.
    """
    # A subclass with other fields in a field of the base class.
    check(HasBase(Child(1, 2)), False)
    # The same fields, but other options.
    check(HasBase(PascalChild(1)), False)
    # A plain dataclass subclass, which has the to_dict of Base.
    check(HasBase(PlainChild(1, 2)), False)
    check(PlainChild(1, 2), False)
    leaf = Leaf(1, "a")
    for leaves in ([leaf, Base(1)], [leaf, PascalLeaf(1, "a")], (leaf,)):
        n = Nested(leaf, [], None, {}, (leaf, 1))
        n.leaves = leaves  # type: ignore[assignment]
        check(n, False)
    n = Nested(leaf, [], None, {}, (leaf, 1))
    n.by_name = {"a": Base(1)}  # type: ignore[dict-item]
    check(n, False)

    # Attributes in __dict__ other than the fields, in the object or in a nested one.
    p = plain()
    p.extra = 1  # type: ignore[attr-defined]
    check(p, False)
    p = plain()
    del p.s
    p.s = "s"
    check(p, False)
    other = Leaf(2, "b")
    other._cache = 1  # type: ignore[attr-defined]
    check(Nested(leaf, [leaf, other], None, {}, (leaf, 1)), False)
    check(Nested(leaf, [], None, {}, (other, 1)), False)
    # Initialized in __post_init__, in the order of the fields.
    check(InitFalseLast(1), True)
    i = InitFalseLast(1)
    del i.a
    i.a = 1
    check(i, False)
    recur = RecurContainer([], {})
    recur.extra = 1  # type: ignore[attr-defined]
    check(RecurContainer([RecurContainer([], {})], {"c": recur}), False)

    # Values of other types than the field, which strict type check doesn't see after
    # __init__.
    p = plain()
    p.li = (1, 2)  # type: ignore[assignment]
    check(p, False)
    p = plain()
    p.t = (1, "a", "extra")  # type: ignore[assignment]
    check(p, False)
    p = plain()
    p.lu = [1, 1.5]
    check(p, False)
    p = plain()
    p.u = 1.5  # type: ignore[assignment]
    check(p, False)
    p = plain()
    p.d = {"a": None}  # type: ignore[dict-item]
    check(p, False)
    s = stdlib()
    s.color = "red"  # type: ignore[assignment]
    check(s, False)
    s = stdlib()
    s.colors = [Color.RED, "blue"]  # type: ignore[list-item]
    check(s, False)
    s = stdlib()
    s.by_color = {"blue": 1}  # type: ignore[dict-item]
    check(s, False)
    s = stdlib()
    s.date = datetime.datetime(2020, 1, 1)
    check(s, False)

    # orjson writes the UTC offset only to the minute.
    lmt = datetime.timezone(datetime.timedelta(minutes=19, seconds=32))
    check(stdlib(dt=datetime.datetime(1900, 1, 1, tzinfo=lmt)), False)
    check(stdlib(dts=[datetime.datetime(1900, 1, 1, tzinfo=lmt)]), False)
    check(stdlib(time=datetime.time(1, tzinfo=datetime.UTC)), False)


def test_slots_base_with_dict_subclass() -> None:
    # orjson reads only __dict__ of the subclass.
    @serde
    class DictChild(SlotsBase):
        c: int

    check(DictChild(1, 2), False)


def test_too_large_int() -> None:
    @serde
    class Big:
        i: int

    # orjson can't serialize the int, so to_json takes the full path, which raises.
    assert _passthrough(Big(1)) is not None
    with pytest.raises(TypeError, match="Integer exceeds 64-bit range"):
        to_json(Big(2**64))


T = TypeVar("T")


@serde
class Gen(Generic[T]):
    v: T


@serde
class AnyField:
    v: Any


@serde
class Sets:
    s: set[int]


@serde
class Dec:
    d: decimal.Decimal


@serde
class EnumOfTuple:
    p: Point


@serde
class Private:
    _a: int
    b: int


@serde
class InitFalse:
    a: int
    b: int = field(init=False, default=3)


@serde
class DatetimeKeys:
    d: dict[datetime.datetime, int]


@serde
class InitFalseLast:
    a: int
    b: int = field(init=False)

    def __post_init__(self) -> None:
        self.b = self.a + 1


@serde(skip_if_none=True)
class SkipIfNone:
    a: Optional[int] = None


@serde
class Renamed:
    a: int = field(rename="A")


@serde(rename_all="camelcase")
class RenameAll:
    foo_bar: int


@serde
class SkipSerializing:
    a: int
    b: int = field(skip_serializing=True, default=0)


@serde
class Skipped:
    a: int
    b: int = field(skip=True, default=0)


@serde
class SkipIf:
    a: Optional[int] = field(skip_if_none=True, default=None)


@serde
class FieldSerializer:
    a: int = field(serializer=lambda v: v + 1)


@serde(skip_if_default=True)
class SkipIfDefault:
    a: int = 1


@serde(type_check=coerce)
class Coerce:
    a: int


@serde(transparent=True)
class Transparent:
    a: int


@serde
class Flatten:
    leaf: Leaf = field(flatten=True)


@serde
class ClassUnion:
    u: Union[Leaf, Base]


@serde(tagging=Untagged)
class UntaggedUnion:
    u: Union[Leaf, Base]


class LeafSerializer(ClassSerializer):
    @dispatch
    def serialize(self, value: Leaf) -> str:
        return "leaf"


@serde(class_serializer=LeafSerializer())
class WithClassSerializer:
    leaf: Leaf


@serde
class HasRenamed:
    r: Renamed


@pytest.mark.parametrize(
    "o",
    [
        Gen[int](1),
        AnyField(Leaf(1, "a")),
        Sets({1}),
        Dec(decimal.Decimal("1.5")),
        EnumOfTuple(Point.ORIGIN),
        Private(1, 2),
        InitFalse(1),
        Renamed(1),
        RenameAll(1),
        Skipped(1, 2),
        SkipSerializing(1, 2),
        SkipIf(None),
        FieldSerializer(1),
        SkipIfDefault(1),
        SkipIfNone(None),
        Coerce(1),
        Transparent(1),
        Flatten(Leaf(1, "a")),
        ClassUnion(Base(1)),
        UntaggedUnion(Base(1)),
        WithClassSerializer(Leaf(1, "a")),
        HasRenamed(Renamed(1)),
        # to_dict writes the key with isoformat, which has the seconds of the UTC offset.
        DatetimeKeys(
            {
                datetime.datetime(
                    1900, 1, 1, tzinfo=datetime.timezone(datetime.timedelta(seconds=1172))
                ): 1
            }
        ),
    ],
    ids=lambda o: type(o).__name__,
)
def test_class_falls_back(o: Any) -> None:
    check(o, False)


def test_options_fall_back() -> None:
    import orjson

    leaf = Leaf(1, "a")
    assert '"n"' not in to_json(plain(), skip_none=True)
    assert to_json(leaf, cls=Union[Leaf, Base]) == '{"Leaf":{"x":1,"y":"a"}}'
    assert to_json(leaf, option=orjson.OPT_INDENT_2) == '{\n  "x": 1,\n  "y": "a"\n}'
    # Objects that aren't of a pyserde class.
    check([leaf], False)
    check({"a": 1}, False)
    check(1, False)
    check(None, False)


def test_plain_dataclass() -> None:
    @dataclass
    class D:
        a: int

    # Not serialized yet: to_json takes the full path, which generates its to_dict.
    check(D(1), False)
    check(D(1), True)

    @serde(type_check=disabled)
    class Disabled:
        a: int

    check(Disabled(1), True)


def test_unhashable_class() -> None:
    class Meta(type):
        def __eq__(cls, other: object) -> bool:
            return cls is other

    class Unhashable(metaclass=Meta):
        pass

    with pytest.raises(TypeError):
        hash(Unhashable)
    # to_dict raises for it too.
    check(Unhashable(), False)


def test_global_serializer() -> None:
    class Serializer(ClassSerializer):
        @dispatch
        def serialize(self, value: decimal.Decimal) -> str:
            return str(value)

    check(Leaf(1, "a"), True)
    add_serializer(Serializer())
    try:
        check(Leaf(1, "a"), False)
    finally:
        GLOBAL_CLASS_SERIALIZER.pop()
    check(Leaf(1, "a"), True)


def test_redecorate() -> None:
    @serde
    class Inner:
        a: int

    @serde
    class Outer:
        inner: Inner

    check(Outer(Inner(1)), True)
    # Decorating a class again clears the cache, since the class of a field can change.
    serde(Inner, rename_all="pascalcase")
    check(Outer(Inner(1)), False)
    assert to_json(Outer(Inner(1))) == '{"inner":{"A":1}}'
