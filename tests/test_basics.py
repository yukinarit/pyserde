# pyright: reportInvalidTypeForm=false, reportGeneralTypeIssues=false

import dataclasses
import enum
import logging
import pathlib
import typing
import uuid
import datetime
from beartype.roar import BeartypeCallHintViolation
from typing import (
    Annotated,
    ClassVar,
    Generic,
    NewType,
    Optional,
    TypeVar,
    Any,
    Union,
)
from collections import Counter, OrderedDict, defaultdict
from collections.abc import Mapping, Sequence
from types import MappingProxyType

import pytest

import serde
import serde.json
import serde.toml
import serde.yaml

from . import data
from .common import (
    all_formats,
    format_dict,
    format_json,
    format_msgpack,
    format_pickle,
    format_toml,
    format_tuple,
    format_yaml,
    formats_except,
    opt_case,
    opt_case_ids,
    type_format_params,
    type_ids,
    types,
)

log = logging.getLogger("test")

serde.init(True)


@pytest.mark.parametrize("t,T,se,de", type_format_params())
@pytest.mark.parametrize("opt", opt_case, ids=opt_case_ids())
def test_simple(se: Any, de: Any, opt: Any, t: Any, T: Any) -> None:
    log.info(f"Running test with se={se.__name__} de={de.__name__} opts={opt}")

    @serde.serde(**opt)
    class C:
        i: int
        t: T

    c = C(10, t)
    assert c == de(C, se(c))


@pytest.mark.parametrize("t,T,se,de", type_format_params())
@pytest.mark.parametrize("opt", opt_case, ids=opt_case_ids())
def test_nested(se: Any, de: Any, opt: Any, t: Any, T: Any) -> None:
    @serde.serde(**opt)
    class Nested:
        t: T

    @serde.serde(**opt)
    class C:
        n: Nested

    c = C(Nested(t))
    assert c == de(C, se(c))


@pytest.mark.parametrize("t,T,se,de", type_format_params(formats_except(format_toml)))
@pytest.mark.parametrize("opt", opt_case, ids=opt_case_ids())
def test_without_dataclass(se: Any, de: Any, opt: Any, t: Any, T: Any) -> None:
    assert t == de(T, se(t))


# @pytest.mark.parametrize("opt", opt_case, ids=opt_case_ids())
# @pytest.mark.parametrize("se,de", all_formats)
# def test_primitive_subclass(se: Any, de: Any, opt: Any) -> None:
#     @serde.serde(**opt)
#     class PrimitiveSubclass:
#         v: data.StrSubclass
#
#     obj = PrimitiveSubclass(data.StrSubclass("a"))
#     assert obj == de(PrimitiveSubclass, se(obj))


@pytest.mark.parametrize("t,T,f", types, ids=type_ids())
@pytest.mark.parametrize("named", (True, False))
@pytest.mark.parametrize("reuse", (True, False))
def test_from_to_obj(t: Any, T: Any, f: Any, named: bool, reuse: bool) -> None:
    obj = serde.se.to_obj(t, named, reuse, False)
    assert t == serde.de.from_obj(T, obj, named, reuse)


@pytest.mark.parametrize("t,T,filter", types, ids=type_ids())
@pytest.mark.parametrize("opt", opt_case, ids=opt_case_ids())
@pytest.mark.parametrize("se,de", (format_dict + format_tuple))
def test_simple_with_reuse_instances(
    se: Any, de: Any, opt: Any, t: Any, T: Any, filter: Any
) -> None:
    log.info(
        f"Running test with se={se.__name__} de={de.__name__} opts={opt} while reusing instances"
    )

    @serde.serde(**opt)
    class C:
        i: int
        t: T

    c = C(10, t)
    assert c == de(C, se(c, reuse_instances=True), reuse_instances=True)

    @serde.serde(**opt)
    class Nested:
        t: T

    @serde.serde(**opt)
    class C2:
        n: Nested

    c2 = C2(Nested(t))
    assert c2 == de(C2, se(c2, reuse_instances=True), reuse_instances=True)


def test_non_dataclass_reuse_instances() -> None:
    dt = datetime.datetime.fromisoformat("2020-01-01 00:00:00+00:00")
    assert "2020-01-01T00:00:00+00:00" == serde.to_dict(dt, reuse_instances=False)  # type: ignore
    assert dt == serde.to_dict(dt, reuse_instances=True)
    assert dt is serde.to_dict(dt, reuse_instances=True)
    assert "2020-01-01T00:00:00+00:00" == serde.to_tuple(dt, reuse_instances=False)  # type: ignore
    assert dt == serde.to_dict(dt, reuse_instances=True)
    assert dt is serde.to_dict(dt, reuse_instances=True)


def test_non_dataclass() -> None:
    @serde.serde
    class Foo:
        i: int

    @serde.serialize
    class Bar:
        i: int

    @serde.deserialize
    class Baz:
        i: int


# test_string_forward_reference_works currently only works with global visible classes
# and can not be mixed with PEP 563 "from __future__ import annotations"
@dataclasses.dataclass
class ForwardReferenceFoo:
    bar: "ForwardReferenceBar"


@serde.serde
class ForwardReferenceBar:
    i: int


# assert type is str
assert "ForwardReferenceBar" == dataclasses.fields(ForwardReferenceFoo)[0].type

# setup pyserde for Foo after Bar becomes visible to global scope
serde.serde(ForwardReferenceFoo)

# now the type really is of type Bar
assert ForwardReferenceBar == dataclasses.fields(ForwardReferenceFoo)[0].type
assert ForwardReferenceBar == next(serde.compat.dataclass_fields(ForwardReferenceFoo)).type


# verify usage works
def test_string_forward_reference_works() -> None:
    h = ForwardReferenceFoo(bar=ForwardReferenceBar(i=10))
    h_dict = {"bar": {"i": 10}}

    assert serde.to_dict(h) == h_dict
    assert serde.from_dict(ForwardReferenceFoo, h_dict) == h


# trying to use string forward reference normally will throw
def test_unresolved_forward_reference_throws() -> None:
    with pytest.raises(serde.SerdeError) as e:

        @serde.serde
        class UnresolvedForwardFoo:
            bar: "UnresolvedForwardBar"

        @serde.serde
        class UnresolvedForwardBar:
            i: int

    assert "Failed to resolve type hints for UnresolvedForwardFoo" in str(e)


@pytest.mark.parametrize("opt", opt_case, ids=opt_case_ids())
@pytest.mark.parametrize("se,de", all_formats)
def test_list(se: Any, de: Any, opt: Any) -> None:
    @serde.serde(**opt)
    class Variant:
        d: list[Any]

    # List can contain different types (except Toml).
    if se is not serde.toml.to_toml:
        p = Variant([10, "foo", 10.0, True])
        assert p == de(Variant, se(p))


@pytest.mark.parametrize("opt", opt_case, ids=opt_case_ids())
@pytest.mark.parametrize("se,de", all_formats)
def test_dict_with_non_str_keys(se: Any, de: Any, opt: Any) -> None:
    @serde.serde(**opt)
    class Foo:
        i: dict[int, int]
        s: dict[str, str]
        f: dict[float, float]
        b: dict[bool, bool]

    # JSON, Msgpack, Toml don't allow non string key.
    if se not in (serde.json.to_json, serde.msgpack.to_msgpack, serde.toml.to_toml):
        p = Foo({10: 10}, {"foo": "bar"}, {100.0: 100.0}, {True: False})
        assert p == de(Foo, se(p))


@pytest.mark.parametrize("opt", opt_case, ids=opt_case_ids())
@pytest.mark.parametrize("se,de", all_formats)
def test_dict_with_int_enum_keys(se: Any, de: Any, opt: Any) -> None:
    class IE(enum.IntEnum):
        V0 = 0
        V1 = 1
        V2 = 2

    class IF(enum.IntFlag):
        R = 1
        W = 2
        X = 4

    @serde.serde(**opt)
    class Foo:
        i: dict[IE, str]
        f: dict[IF, str]

    # Msgpack and Toml can not represent non string keys.
    if se not in (serde.msgpack.to_msgpack, serde.toml.to_toml):
        # Formats such as JSON stringify object keys, so an IntEnum/IntFlag key
        # arrives as e.g. "1" on deserialization. It must still round-trip back
        # to the enum member (including combined IntFlag values).
        p = Foo({IE.V1: "a", IE.V2: "b"}, {IF.R: "x", IF.R | IF.X: "y"})
        assert p == de(Foo, se(p))


@pytest.mark.parametrize("opt", opt_case, ids=opt_case_ids())
@pytest.mark.parametrize("se,de", all_formats)
def test_dict_with_numeric_keys(se: Any, de: Any, opt: Any) -> None:
    @serde.serde(**opt)
    class Foo:
        i: dict[int, str]
        f: dict[float, str]

    # Msgpack and Toml can not represent non string keys.
    if se not in (serde.msgpack.to_msgpack, serde.toml.to_toml):
        # Formats such as JSON stringify object keys, so an int/float key arrives
        # as e.g. "1"/"1.5" on deserialization. It must still round-trip back to
        # the numeric key.
        p = Foo({1: "a", 2: "b"}, {1.5: "x", 2.0: "y"})
        assert p == de(Foo, se(p))


@pytest.mark.parametrize("se,de", all_formats)
@pytest.mark.parametrize(
    "typ,value",
    [
        (dict[float, str], {1.5: "x", 2.0: "y"}),
        (dict[str, dict[float, int]], {"a": {1.5: 1}}),
        (list[dict[float, int]], [{1.5: 1}, {2.5: 2}]),
        (Optional[dict[float, int]], {1.5: 1}),
        (OrderedDict[float, int], OrderedDict({1.5: 1, 2.5: 2})),
        (defaultdict[float, int], defaultdict(int, {1.5: 1})),
        (Counter[float], Counter({1.5: 2})),
    ],
    ids=["dict", "nested", "list", "optional", "ordered_dict", "defaultdict", "counter"],
)
def test_top_level_dict_with_float_keys(se: Any, de: Any, typ: Any, value: Any) -> None:
    # Msgpack and Toml can not represent non string keys.
    if se not in (serde.msgpack.to_msgpack, serde.toml.to_toml):
        # JSON stringifies the key 1.5 as "1.5". There is no dataclass field here, so
        # the key is read by from_obj, which must not give the text to deserialize_numbers.
        result = de(typ, se(value))
        assert result == value
        assert type(result) is type(value)


def test_top_level_dict_with_a_key_that_is_not_a_float() -> None:
    from serde.json import from_json

    with pytest.raises(serde.SerdeError):
        from_json(dict[float, int], '{"x":1}')


def test_dict_with_newtype_keys() -> None:
    from serde import from_dict
    from serde.json import from_json, to_json

    UserId = NewType("UserId", int)
    Ratio = NewType("Ratio", float)

    @serde.serde
    class Foo:
        users: dict[UserId, str]
        ratios: dict[Ratio, int]

    # JSON stringifies the keys, which are read back as numbers
    foo = Foo({UserId(1): "a"}, {Ratio(1.5): 2})
    assert from_json(Foo, to_json(foo)) == foo
    assert from_json(dict[UserId, str], '{"1":"a"}') == {1: "a"}
    assert from_json(dict[Ratio, int], '{"1.5":2}') == {1.5: 2}

    assert from_dict(Foo, {"users": {"1": "a"}, "ratios": {}}) == Foo({UserId(1): "a"}, {})

    # a NewType of a NewType is followed to the end
    AdminId = NewType("AdminId", UserId)
    assert from_json(dict[AdminId, str], '{"1":"a"}') == {1: "a"}

    @serde.serde
    class Bar:
        opt: Optional[dict[UserId, str]]
        many: list[dict[UserId, str]]

    bar = Bar({UserId(1): "a"}, [{UserId(2): "b"}])
    assert from_json(Bar, to_json(bar)) == bar

    # a NewType of bool is not coerced, as bool("false") is True
    Flag = NewType("Flag", bool)
    assert from_json(dict[Flag, int], '{"false":1}') != {True: 1}

    with pytest.raises(serde.SerdeError):
        from_json(Foo, '{"users":{"x":"a"},"ratios":{}}')
    with pytest.raises(serde.SerdeError):
        from_json(dict[UserId, str], '{"x":"a"}')


def test_deserialize_enum_helper() -> None:
    from serde.core import deserialize_enum

    class IE(enum.IntEnum):
        V0 = 0
        V1 = 1

    class SE(enum.Enum):
        A = "a"

    class TE(enum.Enum):
        X = ("one", "info one")

    # Direct lookup and the str->int coercion both yield the member.
    assert deserialize_enum(IE, 1) is IE.V1
    assert deserialize_enum(IE, "1") is IE.V1
    # A str-valued enum is resolved by the normal lookup (no coercion).
    assert deserialize_enum(SE, "a") is SE.A
    # A tuple value is serialized as a list
    assert deserialize_enum(TE, ["one", "info one"]) is TE.X
    # Invalid values re-raise rather than returning None, for every branch:
    with pytest.raises((ValueError, KeyError)):
        deserialize_enum(IE, 99)  # non-str, not a member
    with pytest.raises((ValueError, KeyError)):
        deserialize_enum(IE, "99")  # stringified non-member
    with pytest.raises((ValueError, KeyError)):
        deserialize_enum(SE, "z")  # str-valued enum, invalid
    with pytest.raises((ValueError, KeyError)):
        deserialize_enum(TE, ["two", "info two"])  # tuple enum, not a member


@pytest.mark.parametrize("se,de", (format_dict + format_json + format_yaml))
def test_enum_with_tuple_value(se: Any, de: Any) -> None:
    class TE(enum.Enum):
        X = ("one", "info one")
        Y = ("two", "info two")

    @serde.serde
    class C:
        m: TE

    @serde.serde
    class CDict:
        m: dict[str, TE]

    @serde.serde
    class CList:
        m: list[TE]

    @serde.serde
    class COpt:
        m: TE | None

    assert de(C, se(C(TE.X))) == C(TE.X)
    assert de(CDict, se(CDict({"a": TE.X}))) == CDict({"a": TE.X})
    assert de(CList, se(CList([TE.X, TE.Y]))) == CList([TE.X, TE.Y])
    assert de(COpt, se(COpt(TE.X))) == COpt(TE.X)
    assert de(COpt, se(COpt(None))) == COpt(None)


def test_deserialize_enum_helper_heterogeneous() -> None:
    from serde.core import deserialize_enum

    # An enum may mix value types. The conversion must be derived from the
    # incoming value, not from the first member's value type.
    class Mixed(enum.Enum):
        NUM = 1  # first member: value type is int
        TXT = "b"
        PAIR = ("x", "y")  # tuple-valued member, not first

    # list->tuple must fire even though the first member is not a tuple.
    assert deserialize_enum(Mixed, ["x", "y"]) is Mixed.PAIR

    # str->numeric must fire even though the first member's value is not numeric.
    class Mixed2(enum.Enum):
        NAME = "alice"  # first member: value type is str
        AGE = 30  # numeric member, not first

    assert deserialize_enum(Mixed2, "30") is Mixed2.AGE
    # Invalid values still re-raise for every branch.
    with pytest.raises((ValueError, KeyError)):
        deserialize_enum(Mixed, ["p", "q"])
    with pytest.raises((ValueError, KeyError)):
        deserialize_enum(Mixed2, "99")


@pytest.mark.parametrize("se,de", (format_dict + format_json + format_yaml))
def test_enum_heterogeneous_tuple_member(se: Any, de: Any) -> None:
    # Regression: a tuple-valued member that is not the first member serializes
    # to a list and previously failed to deserialize (the member value type was
    # sampled from the first member only).
    class Mixed(enum.Enum):
        NUM = 1
        TXT = "b"
        PAIR = ("x", "y")

    @serde.serde
    class C:
        m: Mixed

    for member in Mixed:
        assert de(C, se(C(member))) == C(member)


@pytest.mark.parametrize("se,de", (format_dict + format_json + format_yaml))
def test_enum_heterogeneous_numeric_key(se: Any, de: Any) -> None:
    # Regression: a numeric member that is not the first member arrives as a
    # stringified dict key and previously failed to coerce back (the member
    # value type was sampled from the first member only).
    class Mixed(enum.Enum):
        NAME = "alice"
        AGE = 30

    @serde.serde
    class C:
        d: dict[Mixed, int]

    assert de(C, se(C({Mixed.AGE: 1}))) == C({Mixed.AGE: 1})


@pytest.mark.parametrize("se,de", (format_dict + format_json + format_yaml))
def test_aliased_enum_field(se: Any, de: Any) -> None:
    class IE(enum.IntEnum):
        V0 = 0
        V1 = 1

    @serde.serde
    class Foo:
        a: IE = serde.field(alias=["b", "c"])  # type: ignore[literal-required]

    f = Foo(a=IE.V1)
    assert f == de(Foo, se(f))
    # Deserializing via an alias name must also resolve the enum member.
    assert serde.from_dict(Foo, {"b": 1}) == f
    assert serde.from_dict(Foo, {"c": 1}) == f


@pytest.mark.parametrize("opt", opt_case, ids=opt_case_ids())
@pytest.mark.parametrize("se,de", all_formats)
def test_enum(se: Any, de: Any, opt: Any) -> None:
    from serde.compat import is_enum

    from .data import IE, E

    class Inner(enum.IntEnum):
        V0 = enum.auto()
        V1 = enum.auto()
        V2 = enum.auto()

    class NestedEnum(enum.Enum):
        V = Inner.V0

    @serde.serde(**opt)
    class Foo:
        a: E
        b: IE
        c: NestedEnum
        d: E = E.S
        e: IE = IE.V1
        f: NestedEnum = NestedEnum.V

    f = Foo(E.S, IE.V0, NestedEnum.V)
    ff = de(Foo, se(f))
    assert f == ff
    assert is_enum(ff.a) and isinstance(ff.a, E)
    assert is_enum(ff.b) and isinstance(ff.b, IE)
    assert is_enum(ff.c) and isinstance(ff.c, NestedEnum)
    assert is_enum(ff.d) and isinstance(ff.d, E)
    assert is_enum(ff.e) and isinstance(ff.e, IE)
    assert is_enum(ff.f) and isinstance(ff.f, NestedEnum)

    f = Foo(E("foo"), IE(2), NestedEnum(Inner.V0), E(True), IE(10), NestedEnum(Inner.V0))
    try:
        data = se(f)
    except Exception:
        pass
    else:
        ff = de(Foo, data)
        assert is_enum(ff.a) and isinstance(ff.a, E) and ff.a == E.S
        assert is_enum(ff.b) and isinstance(ff.b, IE) and ff.b == IE.V1
        assert is_enum(ff.c) and isinstance(ff.c, NestedEnum) and ff.c == NestedEnum.V
        assert is_enum(ff.d) and isinstance(ff.d, E) and ff.d == E.B
        assert is_enum(ff.e) and isinstance(ff.e, IE) and ff.e == IE.V2
        assert is_enum(ff.f) and isinstance(ff.f, NestedEnum) and ff.f == NestedEnum.V


# TODO
# @pytest.mark.parametrize("se,de", all_formats)
# def test_enum_imported(se, de):
#     from .data import EnumInClass
#
#     c = EnumInClass()
#     cc = de(EnumInClass, se(c))
#     assert c == cc


@pytest.mark.parametrize("opt", opt_case, ids=opt_case_ids())
@pytest.mark.parametrize("se,de", all_formats)
def test_tuple(se: Any, de: Any, opt: Any) -> None:
    @serde.serde(**opt)
    class Homogeneous:
        i: tuple[int, int]
        s: tuple[str, str]
        f: tuple[float, float]
        b: tuple[bool, bool]

    def uncheck_new(i: list[Any], s: list[Any], f: list[Any], b: list[Any]) -> Homogeneous:
        """
        Bypass runtime type checker by mutating inner value.
        """
        obj = Homogeneous((0, 0), ("", ""), (0.0, 0.0), (True, True))
        obj.i = i  # type: ignore
        obj.s = s  # type: ignore
        obj.f = f  # type: ignore
        obj.b = b  # type: ignore
        return obj

    a = Homogeneous((10, 20), ("a", "b"), (10.0, 20.0), (True, False))
    assert a == de(Homogeneous, se(a))

    # List will be type mismatch if type_check=True.
    tuple_but_actually_list = uncheck_new([10, 20], ["a", "b"], [10.0, 20.0], [True, False])
    assert tuple_but_actually_list != de(Homogeneous, se(tuple_but_actually_list))

    @serde.serde(**opt)
    class Variant:
        t: tuple[int, str, float, bool]

    # Toml doesn't support variant type of array.
    if se is not serde.toml.to_toml:
        b = Variant((10, "a", 10.0, True))
        assert b == de(Variant, se(b))

    @serde.serde(**opt)
    class Baretuple:
        t: tuple  # type: ignore

    c = Baretuple((10, 20))
    assert c == de(Baretuple, se(c))

    c = Baretuple(())
    assert c == de(Baretuple, se(c))

    @serde.serde(**opt)
    class Nested:
        i: tuple[data.Int, data.Int]
        s: tuple[data.Str, data.Str]
        f: tuple[data.Float, data.Float]
        b: tuple[data.Bool, data.Bool]

    d = Nested(
        (data.Int(10), data.Int(20)),
        (data.Str("a"), data.Str("b")),
        (data.Float(10.0), data.Float(20.0)),
        (data.Bool(True), data.Bool(False)),
    )
    assert d == de(Nested, se(d))

    @serde.serde(**opt)
    class Variabletuple:
        t: tuple[int, int, int]
        i: tuple[data.Inner, data.Inner]

    e = Variabletuple((1, 2, 3), (data.Inner(0), data.Inner(1)))
    assert e == de(Variabletuple, se(e))

    with pytest.raises((serde.SerdeError, BeartypeCallHintViolation)):
        e = Variabletuple((), ())  # type: ignore[arg-type]
        assert e == de(Variabletuple, se(e))

    with pytest.raises((serde.SerdeError, SyntaxError)):

        @serde.serde(**opt)
        class Emptytuple:
            t: tuple[()]


@pytest.mark.parametrize("se,de", all_formats)
def test_single_element_tuples(se: Any, de: Any) -> None:
    @serde.serde
    class Foo:
        a: tuple[int]
        b: tuple[uuid.UUID]

    foo = Foo(a=(1,), b=(uuid.UUID("855f07da-c3cd-46f2-9557-b8dbeb99ff42"),))
    assert serde.to_dict(foo) == {"a": foo.a, "b": foo.b}

    assert foo == de(Foo, se(foo))


@pytest.mark.parametrize("se,de", all_formats)
def test_dataclass_default_factory(se: Any, de: Any) -> None:
    @serde.serde
    class Foo:
        foo: str
        items: dict[str, int] = serde.field(default_factory=dict)

    f = Foo("bar")
    assert f == de(Foo, se(f))

    assert {"foo": "bar", "items": {}} == serde.to_dict(f)
    assert f == serde.from_dict(Foo, {"foo": "bar"})


@pytest.mark.parametrize("se,de", all_formats)
def test_default(se: Any, de: Any) -> None:
    from serde import from_dict, from_tuple

    from .data import OptDefault, PriDefault

    p = PriDefault()
    assert p == de(PriDefault, se(p))

    p = PriDefault()
    assert p == from_dict(PriDefault, {})
    assert p == from_dict(PriDefault, {"i": 10})
    assert p == from_dict(PriDefault, {"i": 10, "s": "foo"})
    assert p == from_dict(PriDefault, {"i": 10, "s": "foo", "f": 100.0})
    assert p == from_dict(PriDefault, {"i": 10, "s": "foo", "f": 100.0, "b": True})
    assert p == from_tuple(PriDefault, (10, "foo", 100.0, True))

    if se is not serde.toml.to_toml:  # Toml doesn't support None.
        o = OptDefault()
        assert o == de(OptDefault, se(o))
        o = OptDefault()
        assert o == from_dict(OptDefault, {})
        assert o == from_dict(OptDefault, {"n": None})
        assert o == from_dict(OptDefault, {"n": None, "i": 10})
        assert o == from_tuple(OptDefault, (None, 10))

    if se is not serde.toml.to_toml:
        o = OptDefault(n=None, i=None)
        assert o == from_dict(OptDefault, {"n": None, "i": None})
        assert o == from_tuple(OptDefault, (None, None))

    assert 10 == dataclasses.fields(PriDefault)[0].default
    assert "foo" == dataclasses.fields(PriDefault)[1].default
    assert 100.0 == dataclasses.fields(PriDefault)[2].default
    assert True is dataclasses.fields(PriDefault)[3].default


@pytest.mark.parametrize(
    "se,de",
    formats_except(format_toml),
)
def test_list_pri(se: Any, de: Any) -> None:
    p = [data.PRI, data.PRI]
    assert p == de(data.ListPri, se(p))

    p = []
    assert p == de(data.ListPri, se(p))


@pytest.mark.parametrize(
    "se,de",
    formats_except(format_toml),
)
def test_dict_pri(se: Any, de: Any) -> None:
    p = {"1": data.PRI, "2": data.PRI}
    assert p == de(data.DictPri, se(p))

    p = {}
    assert p == de(data.DictPri, se(p))


def test_json() -> None:
    p = data.Pri(10, "foo", 100.0, True)
    s = '{"i":10,"s":"foo","f":100.0,"b":true}'
    assert s == serde.json.to_json(p)
    assert '"😊"' == serde.json.to_json("😊")
    assert "10" == serde.json.to_json(10)
    assert "[10,20,30]" == serde.json.to_json([10, 20, 30])
    assert '{"foo":10,"fuga":10}' == serde.json.to_json({"foo": 10, "fuga": 10})


def test_msgpack() -> None:
    p = data.Pri(10, "foo", 100.0, True)
    d = b"\x84\xa1i\n\xa1s\xa3foo\xa1f\xcb@Y\x00\x00\x00\x00\x00\x00\xa1b\xc3"
    assert d == serde.msgpack.to_msgpack(p)
    assert p == serde.msgpack.from_msgpack(data.Pri, d)


def test_msgpack_unnamed() -> None:
    p = data.Pri(10, "foo", 100.0, True)
    d = b"\x94\n\xa3foo\xcb@Y\x00\x00\x00\x00\x00\x00\xc3"
    assert d == serde.msgpack.to_msgpack(p, named=False)
    assert p == serde.msgpack.from_msgpack(data.Pri, d, named=False)


@pytest.mark.parametrize("se,de", all_formats)
def test_rename(se: Any, de: Any) -> None:
    @serde.serde
    class Foo:
        class_name: str = serde.field(rename="class")

    f = Foo(class_name="foo")
    assert f == de(Foo, se(f))


@pytest.mark.parametrize("se,de", format_msgpack)
def test_rename_msgpack(se: Any, de: Any) -> None:
    @serde.serde(rename_all="camelcase")
    class Foo:
        class_name: str

    f = Foo(class_name="foo")
    assert f == de(Foo, se(f, named=True), named=True)
    assert f == de(Foo, se(f, named=False), named=False)


def test_rename_formats(named_fmt: Any) -> None:
    se, de = named_fmt

    @serde.serde(rename_all="camelcase")
    class Foo:
        class_name: str

    f = Foo(class_name="foo")
    assert f == de(Foo, se(f))


def test_alias(named_fmt: Any) -> None:
    se, de = named_fmt

    @serde.serde
    class Foo:
        a: str = serde.field(alias=["b", "c", "d"])  # type: ignore[literal-required]

    f = Foo(a="foo")
    assert f == de(Foo, se(f))


def test_conflicting_alias() -> None:
    @serde.serde
    class Foo:
        a: int = serde.field(alias=["b", "c", "d"])  # type: ignore[literal-required]
        b: int
        c: int
        d: int

    f = Foo(a=1, b=2, c=3, d=4)
    assert '{"a":1,"b":2,"c":3,"d":4}' == serde.json.to_json(f)
    ff = serde.json.from_json(Foo, '{"a":1,"b":2,"c":3,"d":4}')
    assert ff.a == 1
    assert ff.b == 2
    assert ff.c == 3
    assert ff.d == 4

    ff = serde.json.from_json(Foo, '{"b":2,"c":3,"d":4}')
    assert ff.a == 2
    assert ff.b == 2
    assert ff.c == 3
    assert ff.d == 4


def test_rename_and_alias() -> None:
    @serde.serde
    class Foo:
        a: int = serde.field(rename="z", alias=["b", "c", "d"])  # type: ignore[literal-required]

    f = Foo(a=1)
    assert '{"z":1}' == serde.json.to_json(f)
    assert f == serde.json.from_json(Foo, serde.json.to_json(f))
    assert f == serde.json.from_json(Foo, '{"z":1,"b":10}')
    ff = serde.json.from_json(Foo, '{"b":10}')
    assert ff.a == 10


def test_rename_all_and_alias() -> None:
    @serde.serde(rename_all="pascalcase")
    class Foo:
        a_field: int = serde.field(alias=["b_field"])  # type: ignore[literal-required]

    f = Foo(1)
    assert '{"AField":1}' == serde.json.to_json(f)
    assert f == serde.json.from_json(Foo, serde.json.to_json(f))
    ff = serde.json.from_json(Foo, '{"b_field":1}')  # alias is not renamed
    assert f == ff


def test_default_and_alias() -> None:
    @serde.serde
    class Foo:
        a: int = serde.field(default=2, alias=["b", "c", "d"])  # type: ignore[literal-required]

    f = Foo(a=1)
    assert '{"a":1}' == serde.json.to_json(f)
    ff = serde.json.from_json(Foo, '{"b":10}')
    assert ff.a == 10
    ff = serde.json.from_json(Foo, '{"e":10}')
    assert ff.a == 2


def test_optional_and_alias() -> None:
    @serde.serde
    class Foo:
        a: Optional[int] = serde.field(alias=["b"])  # type: ignore[literal-required]

    assert Foo(1) == serde.json.from_json(Foo, '{"b":1}')
    assert Foo(None) == serde.json.from_json(Foo, '{"c":1}')


@pytest.mark.parametrize("se,de", all_formats)
def test_rename_and_alias_all_formats(se: Any, de: Any) -> None:
    @serde.serde
    class Foo:
        a: int = serde.field(rename="z", alias=["b"])  # type: ignore[literal-required]
        o: Optional[int] = serde.field(rename="y", alias=["c"])  # type: ignore[literal-required]

    f = Foo(a=1, o=2)
    assert f == de(Foo, se(f))


def test_optional_rename_and_alias() -> None:
    @serde.serde
    class Foo:
        a: Optional[int] = serde.field(rename="z", alias=["b"])  # type: ignore[literal-required]

    assert {"z": 1} == serde.to_dict(Foo(1))
    assert Foo(1) == serde.from_dict(Foo, serde.to_dict(Foo(1)))
    assert Foo(1) == serde.from_dict(Foo, {"b": 1})
    assert Foo(1) == serde.from_dict(Foo, {"z": 1, "b": 10})
    assert Foo(None) == serde.from_dict(Foo, {})
    assert Foo(None) == serde.json.from_json(Foo, '{"z":null}')
    assert Foo(1) == serde.json.from_json(Foo, '{"b":1}')


def test_default_and_rename() -> None:
    @serde.serde
    class Foo:
        a: int = serde.field(default=2, rename="z")

    f = Foo(a=1)
    assert '{"z":1}' == serde.json.to_json(f)
    ff = serde.json.from_json(Foo, '{"z":10}')
    assert ff.a == 10
    fff = serde.json.from_json(Foo, '{"a":10}')
    assert fff.a == 2


def test_default_rename_and_alias() -> None:
    @serde.serde
    class Foo:
        a: int = serde.field(default=2, rename="z", alias=["b", "c", "d"])  # type: ignore[literal-required]

    f = Foo(a=1)
    assert '{"z":1}' == serde.json.to_json(f)
    assert f == serde.json.from_json(Foo, serde.json.to_json(f))
    ff = serde.json.from_json(Foo, '{"b":10}')
    assert ff.a == 10
    ff = serde.json.from_json(Foo, '{"e":10}')
    assert ff.a == 2


def test_alias_with_list() -> None:
    @serde.serde
    class Foo:
        a: list[int] = serde.field(alias=["b"])  # type: ignore[literal-required]

    assert Foo([1, 2]) == serde.json.from_json(Foo, '{"a":[1,2]}')
    assert Foo([1, 2]) == serde.json.from_json(Foo, '{"b":[1,2]}')


def test_alias_with_optional_list_default() -> None:
    @serde.serde
    class Foo:
        a: Optional[list[int]] = serde.field(alias=["b"], default=None)  # type: ignore[literal-required]

    assert Foo([1]) == serde.json.from_json(Foo, '{"b":[1]}')
    assert Foo(None) == serde.json.from_json(Foo, "{}")


def test_alias_with_list_default_factory() -> None:
    @serde.serde
    class Foo:
        a: list[int] = serde.field(alias=["b"], default_factory=list)  # type: ignore[literal-required]

    assert Foo([1]) == serde.json.from_json(Foo, '{"b":[1]}')
    assert Foo([]) == serde.json.from_json(Foo, "{}")


def test_alias_with_dict() -> None:
    @serde.serde
    class Foo:
        a: dict[str, int] = serde.field(alias=["b"])  # type: ignore[literal-required]

    assert Foo({"x": 1}) == serde.json.from_json(Foo, '{"b":{"x":1}}')


def test_alias_with_set() -> None:
    @serde.serde
    class Foo:
        a: set[int] = serde.field(alias=["b"])  # type: ignore[literal-required]

    assert Foo({1, 2}) == serde.json.from_json(Foo, '{"b":[1,2]}')


def test_alias_with_tuple() -> None:
    @serde.serde
    class Foo:
        a: tuple[int, str] = serde.field(alias=["b"])  # type: ignore[literal-required]

    assert Foo((1, "x")) == serde.json.from_json(Foo, '{"b":[1,"x"]}')


def test_alias_with_datetime() -> None:
    @serde.serde
    class Foo:
        a: datetime.datetime = serde.field(alias=["b"])  # type: ignore[literal-required]

    dt = datetime.datetime(2021, 1, 1, 0, 0, 0)
    assert Foo(dt) == serde.json.from_json(Foo, '{"b":"2021-01-01T00:00:00"}')


def test_alias_with_nested_dataclass() -> None:
    @serde.serde
    class Bar:
        e: int
        f: str

    @serde.serde
    class Foo:
        a: Bar = serde.field(alias=["b"])  # type: ignore[literal-required]

    assert Foo(Bar(1, "x")) == serde.json.from_json(Foo, '{"b":{"e":1,"f":"x"}}')


def test_skip() -> None:
    # Note that skipped field is not the last one
    @serde.serde
    class Foo:
        comments: list[str] = serde.field(default_factory=list, skip=True)
        name: str = ""

    f = Foo(["foo"], "bar")

    # Serialization should work
    assert serde.to_dict(f) == {"name": "bar"}

    # Deserialization should work, using default for skipped field
    restored = serde.from_dict(Foo, {"name": "bar"})
    assert restored.name == "bar"
    assert restored.comments == []


@pytest.mark.parametrize(
    "se,de",
    formats_except(format_tuple),
)
def test_skip_if(se: Any, de: Any) -> None:
    @serde.serde
    class Foo:
        comments: Optional[list[str]] = serde.field(
            default_factory=list, skip_if=lambda v: len(v) == 0
        )
        attrs: Optional[dict[str, str]] = serde.field(
            default_factory=dict, skip_if=lambda v: v is None or len(v) == 0
        )

    f = Foo(["foo"], {"bar": "baz"})
    assert f == de(Foo, se(f))

    f = Foo([])
    ff = de(Foo, se(f))
    assert ff.comments == []
    assert ff.attrs == {}


@pytest.mark.parametrize("se,de", all_formats)
def test_skip_if_false(se: Any, de: Any) -> None:
    @serde.serde
    class Foo:
        comments: Optional[list[str]] = serde.field(default_factory=list, skip_if_false=True)

    f = Foo(["foo"])
    assert f == de(Foo, se(f))


@pytest.mark.parametrize(
    "se,de",
    formats_except(format_tuple),
)
def test_skip_if_overrides_skip_if_false(se: Any, de: Any) -> None:
    @serde.serde
    class Foo:
        comments: Optional[list[str]] = serde.field(
            default_factory=list, skip_if_false=True, skip_if=lambda v: len(v) == 1
        )

    f = Foo(["foo"])
    ff = de(Foo, se(f))
    assert ff.comments == []


@pytest.mark.parametrize("se,de", all_formats)
def test_skip_if_default(se: Any, de: Any) -> None:
    @serde.serde
    class Foo:
        a: str = serde.field(default="foo", skip_if_default=True)

    f = Foo()
    assert f == de(Foo, se(f))

    assert serde.to_dict(Foo()) == {}
    assert serde.to_dict(Foo("bar")) == {"a": "bar"}
    assert serde.from_dict(Foo, {}) == Foo()
    assert serde.from_dict(Foo, {"a": "bar"}) == Foo("bar")


@pytest.mark.parametrize("se,de", all_formats)
def test_skip_if_none(se: Any, de: Any) -> None:
    @serde.serde
    class Foo:
        a: str | None = serde.field(default=None, skip_if_none=True)

    assert serde.to_dict(Foo()) == {}
    assert serde.to_dict(Foo("x")) == {"a": "x"}
    assert serde.from_dict(Foo, {}) == Foo()
    assert serde.from_dict(Foo, {"a": "x"}) == Foo("x")


@pytest.mark.parametrize("se,de", all_formats)
def test_class_skip_if_default(se: Any, de: Any) -> None:
    @serde.serde(skip_if_default=True)
    class Foo:
        a: str = "foo"
        b: int = 10
        c: str = serde.field(default="keep", skip_if_default=False)

    f = Foo()
    assert f == de(Foo, se(f))

    # defaults skipped
    assert serde.to_dict(Foo()) == {"c": "keep"}
    # non-default included
    assert serde.to_dict(Foo("bar", 10)) == {"a": "bar", "c": "keep"}
    # field-level override preserved even under class default
    assert serde.from_dict(Foo, {"a": "bar"}) == Foo("bar")
    assert serde.from_dict(Foo, {"c": "override"}) == Foo(c="override")

    @serde.serde(skip_if_default=True)
    class Bar:
        inner: Foo = serde.field(default_factory=Foo)
        flag: bool = True

    # Nested dataclass with defaults should also be skipped
    assert serde.to_dict(Bar()) == {}
    assert de(Bar, se(Bar())) == Bar()

    # Changing inner breaks the default comparison
    assert serde.to_dict(Bar(Foo("bar"))) == {"inner": {"a": "bar", "c": "keep"}}

    # default_factory paths respect skip_if_default
    @serde.serde(skip_if_default=True)
    class Baz:
        mapping: dict[str, int] = serde.field(default_factory=dict)

    assert serde.to_dict(Baz()) == {}
    assert serde.to_dict(Baz({"k": 1})) == {"mapping": {"k": 1}}


@pytest.mark.parametrize("se,de", all_formats)
def test_class_skip_if_none(se: Any, de: Any) -> None:
    @serde.serde(skip_if_none=True)
    class Foo:
        a: str | None = None
        b: int | None = None
        c: str | None = serde.field(default=None, skip_if_none=False)

    assert serde.to_dict(Foo()) == {"c": None}
    assert serde.to_dict(Foo("x")) == {"a": "x", "c": None}
    assert de(Foo, se(Foo())) == Foo()
    assert serde.from_dict(Foo, {}) == Foo()

    @serde.serde(skip_if_none=True)
    class Bar:
        inner: Foo | None = None
        tags: list[str] | None = None

    assert serde.to_dict(Bar()) == {}
    assert serde.to_dict(Bar(Foo("x"))) == {"inner": {"a": "x", "c": None}}
    assert de(Bar, se(Bar())) == Bar()


@pytest.mark.parametrize("se,de", format_msgpack)
def test_inheritance(se: Any, de: Any) -> None:
    @serde.serde
    class Base:
        a: int
        b: str

    @serde.serde
    class Derived(Base):
        c: float

    base = Base(10, "foo")
    assert base == de(Base, se(base))

    derived = Derived(10, "foo", 100.0)
    assert derived == de(Derived, se(derived))


@pytest.mark.parametrize("se,de", all_formats)
def test_plain_dataclass_subclass_of_serde_class(se: Any, de: Any) -> None:
    from dataclasses import dataclass

    @serde.serde
    class Base:
        a: int

    @dataclass
    class Derived(Base):
        b: int = 2

    @serde.serde
    class Holder:
        d: Derived
        ds: list[Derived]
        od: Derived | None = None

    derived = Derived(1, 3)
    assert serde.to_dict(derived) == {"a": 1, "b": 3}
    assert derived == de(Derived, se(derived))
    assert [derived] == serde.from_dict(list[Derived], serde.to_dict([derived]))

    holder = Holder(derived, [derived], derived)
    assert holder == de(Holder, se(holder))

    # The base class still uses its own generated code.
    base = Base(1)
    assert serde.to_dict(base) == {"a": 1}
    assert base == de(Base, se(base))


@pytest.mark.parametrize("se,de", format_msgpack)
def test_duplicate_decorators(se: Any, de: Any) -> None:
    from dataclasses import dataclass

    @serde.serde
    @serde.serde
    @dataclass
    @dataclass
    class Foo:
        a: int
        b: str

    foo = Foo(10, "foo")
    assert foo == de(Foo, se(foo))


@pytest.mark.parametrize("se,de", format_msgpack)
def test_ext(se: Any, de: Any) -> None:
    @serde.serde
    class Base:
        i: int
        s: str

    @serde.serde
    class DerivedA(Base):
        j: int

    @serde.serde
    class DerivedB(Base):
        k: float

    a = DerivedA(i=7, s="A", j=13)
    aa = de(Base, se(a))
    assert aa != a

    EXT_TYPE_DICT = {0: DerivedA, 1: DerivedB}
    # reverse the external type dict for faster serialization
    EXT_TYPE_DICT_REVERSED = {v: k for k, v in EXT_TYPE_DICT.items()}

    a = DerivedA(i=7, s="A", j=13)
    aa = de(None, se(a, ext_dict=EXT_TYPE_DICT_REVERSED), ext_dict=EXT_TYPE_DICT)
    assert aa == a

    b = DerivedB(i=3, s="B", k=11.0)
    bb = de(None, se(b, ext_dict=EXT_TYPE_DICT_REVERSED), ext_dict=EXT_TYPE_DICT)
    assert b == bb

    with pytest.raises(serde.SerdeError) as se_ex:
        se(a, ext_dict={})
    assert str(se_ex.value) == "Could not find type code for DerivedA in ext_dict"

    with pytest.raises(serde.SerdeError) as de_ex:
        de(None, se(a, ext_dict=EXT_TYPE_DICT_REVERSED), ext_dict={})
    assert str(de_ex.value) == "Could not find type for code 0 in ext_dict"


def test_exception_on_not_supported_types() -> None:
    """Test that unsupported types raise SerdeError at decoration time, not runtime."""

    class UnsupportedClass:
        def __init__(self) -> None:
            pass

    # Error should be raised when the class is decorated, not at runtime
    with pytest.raises(serde.SerdeError) as ex:

        @serde.serde
        class Foo:
            b: UnsupportedClass

    assert str(ex.value).startswith("Unsupported type: UnsupportedClass")


def test_skip_with_unsupported_types() -> None:
    class UnsupportedClass:
        """A class that is NOT decorated with @serde."""

        def __init__(self, value: int = 42) -> None:
            self.value = value

    # Decoration should succeed
    @serde.serde
    class Foo:
        name: str
        internal: UnsupportedClass = serde.field(default_factory=UnsupportedClass, skip=True)
        internal_union: UnsupportedClass | None = serde.field(default=None, skip=True)

    # Serialization should work
    f = Foo(name="test")
    assert serde.to_dict(f) == {"name": "test"}

    # Deserialization should work, using default for skipped field
    restored = serde.from_dict(Foo, {"name": "test"})
    assert restored.name == "test"
    assert isinstance(restored.internal, UnsupportedClass)
    assert restored.internal_union is None

    # Also test with List of unsupported types
    @serde.serde
    class Bar:
        name: str
        items: list[UnsupportedClass] = serde.field(default_factory=list, skip=True)

    b = Bar(name="test")
    b.items.append(UnsupportedClass(1))
    b.items.append(UnsupportedClass(2))

    # Serialization should work even with non-empty list
    assert serde.to_dict(b) == {"name": "test"}

    # Deserialization should work
    restored_bar = serde.from_dict(Bar, {"name": "test"})
    assert restored_bar.name == "test"
    assert restored_bar.items == []


def test_custom_field_serializer_with_unsupported_union_types() -> None:
    """https://github.com/yukinarit/pyserde/issues/824"""

    class UnsupportedClass:
        def __init__(self, value: str) -> None:
            self.value = value

    def se_unsupported(v: UnsupportedClass | None) -> str | None:
        return v.value if v else None

    def de_unsupported(v: str | None) -> UnsupportedClass | None:
        return UnsupportedClass(v) if v else None

    @serde.serde
    @dataclasses.dataclass(frozen=True)
    class Foo:
        a: UnsupportedClass | None = serde.field(
            default=None, serializer=se_unsupported, deserializer=de_unsupported
        )
        b: list[UnsupportedClass | int] = serde.field(
            default_factory=list,
            serializer=lambda xs: [x.value if isinstance(x, UnsupportedClass) else x for x in xs],
            deserializer=lambda xs: [UnsupportedClass(x) if isinstance(x, str) else x for x in xs],
        )

    d = serde.to_dict(Foo(UnsupportedClass("foo"), [UnsupportedClass("bar"), 10]))
    assert d == {"a": "foo", "b": ["bar", 10]}
    restored = serde.from_dict(Foo, d)
    assert isinstance(restored.a, UnsupportedClass)
    assert restored.a.value == "foo"
    assert isinstance(restored.b[0], UnsupportedClass)
    assert restored.b[0].value == "bar"
    assert restored.b[1] == 10

    assert serde.to_dict(Foo()) == {"a": None, "b": []}
    assert serde.from_dict(Foo, {"a": None}).a is None

    # Only a custom serializer is given, so deserialization still can't be generated.
    with pytest.raises(serde.SerdeError) as ex:

        @serde.serde
        class Bar:
            a: UnsupportedClass | None = serde.field(serializer=se_unsupported)

    assert str(ex.value).startswith("Unsupported type: UnsupportedClass")


def test_dataclass_inheritance() -> None:
    @serde.serde
    class Base:
        i: int
        s: str

    @serde.serde
    class DerivedA(Base):
        j: int

    @serde.serde
    class DerivedB(Base):
        k: float

    # each class should have own scope
    # ensure the generated code of DerivedB does not overwrite the earlier generated code
    # from DerivedA
    assert getattr(Base, serde.core.SERDE_SCOPE) is not getattr(DerivedA, serde.core.SERDE_SCOPE)
    assert getattr(DerivedA, serde.core.SERDE_SCOPE) is not getattr(
        DerivedB, serde.core.SERDE_SCOPE
    )

    base = Base(i=0, s="foo")
    assert base == serde.from_dict(Base, serde.to_dict(base))

    a = DerivedA(i=0, s="foo", j=42)
    assert a == serde.from_dict(DerivedA, serde.to_dict(a))

    b = DerivedB(i=0, s="foo", k=42.0)
    assert b == serde.from_dict(DerivedB, serde.to_dict(b))


def make_serde(class_name: str, se: bool, fields: Any, *args: Any, **kwargs: Any) -> Any:
    if se:
        return serde.de.deserialize(
            serde.se._make_serialize(class_name, fields, *args, **kwargs), **kwargs
        )
    else:
        return serde.se.serialize(
            serde.de._make_deserialize(class_name, fields, *args, **kwargs), **kwargs
        )


@pytest.mark.parametrize("se", (True, False))
def test_make_serialize_deserialize(se: Any) -> None:
    fields = [("i", int, dataclasses.field())]
    Foo = make_serde("Foo", se, fields)

    f = Foo(10)
    assert serde.to_dict(f) == {"i": 10}
    assert str(f) == "Foo(i=10)"
    assert serde.from_dict(Foo, {"i": 10}) == f

    # Test class attribute
    fields = [("int_field", int, dataclasses.field())]
    Foo = make_serde("Foo", se, fields, rename_all="pascalcase")
    f = Foo(10)
    assert serde.to_dict(f) == {"IntField": 10}

    # Test field attribute
    fields = [
        ("i", int, dataclasses.field(metadata={"serde_skip": True})),
        ("j", float, dataclasses.field()),  # type: ignore[list-item]
    ]
    Foo = make_serde("Foo", se, fields)
    f = Foo(10, 100.0)
    assert serde.to_dict(f) == {"j": 100.0}

    # Test class/field attributes at the same time
    fields = [
        ("int_field", int, dataclasses.field(metadata={"serde_rename": "renamed_field"})),
        ("float_field", float, dataclasses.field()),  # type: ignore[list-item]
    ]
    Foo = make_serde("Foo", se, fields, rename_all="pascalcase")
    f = Foo(10, 100.0)
    assert serde.to_dict(f) == {"renamed_field": 10, "FloatField": 100.0}

    # Nested
    fields = [("v", int, dataclasses.field())]
    Bar = make_serde("Bar", se, fields)

    fields = [("bar", Bar, dataclasses.field())]
    Foo = make_serde("Foo", se, fields)
    f = Foo(Bar(10))
    assert serde.to_dict(f) == {"bar": {"v": 10}}
    assert serde.from_dict(Foo, {"bar": {"v": 10}}) == f


def test_exception_to_from_obj() -> None:
    @serde.serde
    class Foo:
        a: int

    class Bar:
        pass

    with pytest.raises(serde.SerdeError) as exc_info:
        serde.from_dict(Foo, {})

    assert str(exc_info.value) == "missing required field 'a' while deserializing Foo"


def test_from_dict_rejects_non_mapping() -> None:
    @serde.serde
    class Foo:
        a: str = "none"

    @serde.serde
    class Bar:
        foo: Foo

    for value in ([], ["a"], "", "a", ()):
        with pytest.raises(serde.SerdeError, match="expected a mapping"):
            serde.from_dict(Foo, value)
        with pytest.raises(serde.SerdeError, match="expected a mapping"):
            serde.from_dict(Bar, {"foo": value})

    assert serde.from_dict(Foo, {}) == Foo()
    assert serde.from_dict(Foo, {"a": "b"}) == Foo("b")
    assert serde.from_dict(Bar, {"foo": {}}) == Bar(Foo())
    assert serde.from_dict(Foo, OrderedDict(a="b")) == Foo("b")
    assert serde.from_dict(Foo, MappingProxyType({"a": "b"})) == Foo("b")


def test_user_error() -> None:
    class MyException(Exception):
        pass

    @serde.serde
    class Foo:
        v: int

        def __post_init__(self) -> None:
            if self.v == 10:
                raise MyException("Invalid value")

    with pytest.raises(MyException):
        serde.from_dict(Foo, {"v": 10})

    with pytest.raises(serde.SerdeError):
        serde.from_dict(Foo, {})


def test_frozenset() -> None:
    @serde.serde
    class Foo:
        d: frozenset[int]

    f = Foo(frozenset({1, 2}))
    assert '{"d":[1,2]}' == serde.json.to_json(f)
    ff = serde.json.from_json(Foo, '{"d":[1,2]}')
    assert f == ff
    assert isinstance(f.d, frozenset)
    assert isinstance(ff.d, frozenset)

    fs = serde.json.from_json(frozenset[int], "[1,2]")
    assert fs == frozenset([1, 2])


def test_bare_frozenset_top_level() -> None:
    values = serde.json.from_json(frozenset, "[1,2]")
    assert type(values) is frozenset
    assert values == frozenset({1, 2})


@pytest.mark.parametrize("se,de", all_formats)
def test_bare_frozenset_field(se: Any, de: Any) -> None:
    @serde.serde
    class Foo:
        groups: set[frozenset]

    foo = Foo({frozenset({1, 2})})
    assert de(Foo, se(foo)) == foo


@pytest.mark.parametrize("se,de", all_formats)
def test_bare_frozenset_fields(se: Any, de: Any) -> None:
    @serde.serde
    class Foo:
        a: frozenset
        b: Optional[frozenset]
        c: typing.FrozenSet

    foo = Foo(frozenset({1}), frozenset({2}), frozenset({3}))
    ff = de(Foo, se(foo))
    assert ff == foo
    assert all(type(v) is frozenset for v in (ff.a, ff.b, ff.c))


def test_defaultdict() -> None:
    from collections import defaultdict

    @serde.serde
    class Foo:
        v: defaultdict[str, list[int]]

    f = Foo(defaultdict(list, {"k": [1, 2]}))
    assert '{"v":{"k":[1,2]}}' == serde.json.to_json(f)
    ff = serde.json.from_json(Foo, '{"v":{"k":[1,2]}}')
    assert f == ff
    assert isinstance(f.v, defaultdict)
    assert isinstance(ff.v, defaultdict)

    dd = serde.json.from_json(defaultdict[str, list[int]], '{"k":[1,2]}')
    assert isinstance(dd, defaultdict)
    assert dd == defaultdict(list, {"k": [1, 2]})


DefaultDictId = NewType("DefaultDictId", int)
DefaultDictUserId = NewType("DefaultDictUserId", DefaultDictId)


@pytest.mark.parametrize(
    "typ,value,factory",
    [
        (int, 1, int),
        (list[int], [1], list),
        (Optional[int], 1, type(None)),
        (int | None, 1, type(None)),
        (Annotated[int, "meta"], 1, int),
        (Union[int, str, None], "a", type(None)),
        (Union[int, str], "a", None),
        (Any, 1, None),
        (defaultdict[str, int], defaultdict(int, {"a": 1}), defaultdict),
        (OrderedDict[str, int], OrderedDict({"a": 1}), OrderedDict),
        (Counter[str], Counter({"a": 1}), Counter),
        (Sequence[int], [1], list),
        (Mapping[str, int], {"a": 1}, dict),
        (DefaultDictId, 1, int),
        (DefaultDictUserId, 1, int),
    ],
    ids=str,
)
@pytest.mark.parametrize("se,de", all_formats)
def test_defaultdict_value_types(se: Any, de: Any, typ: Any, value: Any, factory: Any) -> None:
    @serde.serde
    class Foo:
        v: defaultdict[str, typ]

    foo = de(Foo, se(Foo(defaultdict(factory, {"k": value}))))
    assert foo.v == {"k": value}
    assert type(foo.v["k"]) is type(value)
    assert foo.v.default_factory is factory

    # Top level, without a dataclass field.
    dd = de(defaultdict[str, typ], se({"k": value}))
    assert dd == {"k": value}
    assert type(dd["k"]) is type(value)
    assert dd.default_factory is factory


def test_defaultdict_invalid_value_type() -> None:
    with pytest.raises(serde.SerdeError):
        serde.json.from_json(defaultdict[str, ...], '{"k":[1,2]}')  # type: ignore[misc]

    with pytest.raises(serde.SerdeError):
        serde.json.from_json(defaultdict, '{"k":[1,2]}')


def test_ordereddict() -> None:
    @serde.serde
    class Foo:
        v: OrderedDict[str, list[int]]

    f = Foo(OrderedDict([("z", [1]), ("a", [2, 3])]))
    assert '{"v":{"z":[1],"a":[2,3]}}' == serde.json.to_json(f)
    ff = serde.json.from_json(Foo, '{"v":{"z":[1],"a":[2,3]}}')
    assert f == ff
    assert isinstance(ff.v, OrderedDict)
    assert list(ff.v) == ["z", "a"]
    assert isinstance(serde.from_dict(Foo, serde.to_dict(f)).v, OrderedDict)
    assert isinstance(serde.from_tuple(Foo, serde.to_tuple(f)).v, OrderedDict)

    od = serde.json.from_json(OrderedDict[str, list[int]], '{"z":[1],"a":[2,3]}')
    assert isinstance(od, OrderedDict)
    assert list(od) == ["z", "a"]


def test_ordereddict_in_container() -> None:
    @serde.serde
    class Foo:
        v: Optional[OrderedDict[int, str]]
        w: list[OrderedDict[str, int]]

    f = Foo(OrderedDict([(2, "b"), (1, "a")]), [OrderedDict(x=1)])
    ff = serde.json.from_json(Foo, serde.json.to_json(f))
    assert f == ff
    assert isinstance(ff.v, OrderedDict)
    assert list(ff.v) == [2, 1]
    assert isinstance(ff.w[0], OrderedDict)


@pytest.mark.parametrize(
    "se,de",
    (format_dict + format_tuple + format_json + format_msgpack + format_yaml + format_pickle),
)
def test_ordereddict_top_level(se: Any, de: Any) -> None:
    od = OrderedDict([("z", 1), ("a", 2), ("m", 3)])
    restored = de(OrderedDict[str, int], se(od))
    assert isinstance(restored, OrderedDict)
    assert dict(restored) == dict(od)
    if se is not serde.yaml.to_yaml:
        # to_yaml sorts the keys (a known limit, see #843), so only the other formats
        # keep the order.
        assert list(restored) == ["z", "a", "m"]


@pytest.mark.parametrize("se,de", all_formats)
def test_ordereddict_in_union(se: Any, de: Any) -> None:
    @serde.serde
    class Foo:
        v: Union[OrderedDict[str, int], int]

    f = Foo(OrderedDict([("z", 1), ("a", 2)]))
    ff = de(Foo, se(f))
    assert isinstance(ff.v, OrderedDict)
    assert dict(ff.v) == {"z": 1, "a": 2}
    if se is not serde.yaml.to_yaml:
        # to_yaml sorts the keys (a known limit, see #843).
        assert list(ff.v) == ["z", "a"]

    f = Foo(3)
    assert de(Foo, se(f)) == f

    assert isinstance(serde.from_dict(Foo, {"v": {"z": 1}}).v, OrderedDict)
    assert serde.from_dict(Foo, {"v": 3}) == Foo(3)


def test_ordereddict_wrong_value_type() -> None:
    @serde.serde
    class Foo:
        v: OrderedDict[str, int]

    with pytest.raises(serde.SerdeError):
        serde.from_dict(Foo, {"v": {"z": "x"}})

    with pytest.raises(serde.SerdeError):
        serde.json.from_json(Foo, '{"v":{"z":"x"}}')


def test_class_var() -> None:
    @serde.serde
    class Disabled:
        v: ClassVar[int] = 10

    a = Disabled()
    assert {} == serde.to_dict(a)
    assert a == serde.from_dict(Disabled, {})

    @serde.serde(serialize_class_var=True)
    class Enabled:
        v: ClassVar[int] = 10

    b = Enabled()
    assert {"v": 10} == serde.to_dict(b)
    assert b == serde.from_dict(Enabled, {})

    @serde.serde
    class Foo:
        v: int

    @serde.serde(serialize_class_var=True)
    class Dataclass:
        v: ClassVar[Foo] = Foo(10)

    c = Dataclass()
    assert {"v": {"v": 10}} == serde.to_dict(c)
    assert c == serde.from_dict(Dataclass, {})

    @serde.serde(serialize_class_var=True)
    class ClassList:
        v: ClassVar[list[Foo]] = [Foo(10), Foo(20)]

    d = ClassList()
    assert {"v": [{"v": 10}, {"v": 20}]} == serde.to_dict(d)
    assert d == serde.from_dict(ClassList, {})

    # Mutate class variable
    Enabled.v = 100
    e = Enabled()
    assert {"v": 100} == serde.to_dict(e)
    assert e == serde.from_dict(Enabled, {})

    @serde.serde(serialize_class_var=True)
    class Bar:
        v: ClassVar[int] = 100

    @serde.serde(serialize_class_var=True)
    class Nested:
        v: ClassVar[Bar] = Bar()

    f = Nested()
    assert {"v": {"v": 100}} == serde.to_dict(f)
    assert f == serde.from_dict(Nested, {})


def test_dataclass_without_serde() -> None:
    @serde.serde(rename_all="kebabcase")
    class Foo:
        myLongName: int

    @dataclasses.dataclass
    class Wrapper:
        foo: Foo

    a = Wrapper(foo=Foo(myLongName=1))
    serialized = serde.to_dict(a)
    assert {"foo": {"my-long-name": 1}} == serialized
    assert a == serde.from_dict(Wrapper, serialized)


def test_dataclass_add_serialize() -> None:
    @serde.serde(rename_all="kebabcase")
    class Foo:
        myLongName: int

    @serde.deserialize
    class Wrapper:
        foo: Foo

    a = Wrapper(foo=Foo(myLongName=1))
    serialized = serde.to_dict(a)
    assert {"foo": {"my-long-name": 1}} == serialized
    assert a == serde.from_dict(Wrapper, serialized)


def test_dataclass_add_deserialize() -> None:
    @serde.serde(rename_all="kebabcase")
    class Foo:
        myLongName: int

    @serde.serialize
    class Wrapper:
        foo: Foo

    a = Wrapper(foo=Foo(myLongName=1))
    serialized = serde.to_dict(a)
    assert {"foo": {"my-long-name": 1}} == serialized
    assert a == serde.from_dict(Wrapper, serialized)


def test_nested_dataclass_without_serde() -> None:
    @dataclasses.dataclass
    class Foo:
        v: int

    @serde.serde
    class Wrapper:
        foo: Foo

    a = Wrapper(foo=Foo(v=1))
    serialized = serde.to_dict(a)
    assert {"foo": {"v": 1}} == serialized
    assert a == serde.from_dict(Wrapper, serialized)


def test_nested_dataclass_add_deserialize() -> None:
    @serde.serialize
    class Foo:
        v: int

    @serde.serde
    class Wrapper:
        foo: Foo

    a = Wrapper(foo=Foo(v=1))
    serialized = serde.to_dict(a)
    assert {"foo": {"v": 1}} == serialized
    assert a == serde.from_dict(Wrapper, serialized)


def test_nested_dataclass_add_serialize() -> None:
    @serde.deserialize
    class Foo:
        v: int

    @serde.serde
    class Wrapper:
        foo: Foo

    a = Wrapper(foo=Foo(v=1))
    serialized = serde.to_dict(a)
    assert {"foo": {"v": 1}} == serialized
    assert a == serde.from_dict(Wrapper, serialized)


def test_nested_dataclass_ignore_wrapper_options() -> None:
    @dataclasses.dataclass
    class Foo:
        myLongName: int

    @serde.serde(rename_all="kebabcase")
    class Wrapper:
        foo: Foo

    a = Wrapper(foo=Foo(myLongName=1))
    serialized = serde.to_dict(a)
    assert {"foo": {"myLongName": 1}} == serialized
    assert a == serde.from_dict(Wrapper, serialized)


def test_deserialize_from_incompatible_value() -> None:
    @serde.deserialize
    class Foo:
        v: int

    with pytest.raises(serde.SerdeError):
        assert serde.from_dict(Foo, None)  # type: ignore[call-overload]
    with pytest.raises(serde.SerdeError):
        assert serde.from_dict(Foo, "")  # type: ignore[call-overload]
    with pytest.raises(serde.SerdeError):
        assert serde.from_dict(Foo, 10)  # type: ignore[call-overload]


def test_frozen_dataclass() -> None:
    @serde.serde
    @dataclasses.dataclass(frozen=True)
    class Foo:
        a: int

    @serde.serde
    @dataclasses.dataclass(frozen=True)
    class Bar(Foo):  # type: ignore[misc]
        b: int

    bar = Bar(a=10, b=20)
    assert bar == serde.from_dict(Bar, serde.to_dict(bar))


def test_init_var_with_field_attribute() -> None:
    @serde.serde
    @dataclasses.dataclass
    class Foo:
        a: int = serde.field(skip=True)

    assert serde.to_dict(Foo(10)) == {}


def test_dict_str_any() -> None:
    @serde.serde
    class Foo:
        a: dict[str, Any]

    # Because the dict values are typed as Any, all values will be serialized as strings
    date = datetime.datetime(2024, 12, 3, 16, 55, 20, 220662)
    date_str = date.isoformat()

    uuid_val = uuid.UUID("efb71d76-4337-4b27-a612-5b6f95b01d42")
    uuid_str = str(uuid_val)

    foo = Foo(a={"a": uuid_val, "b": date})
    foo_se = {"a": {"a": uuid_str, "b": date_str}}
    foo_de = Foo(a={"a": uuid_str, "b": date_str})

    assert serde.to_dict(foo) == foo_se
    assert serde.from_dict(Foo, foo_se) == foo_de


def test_generic_with_generic_dataclass_arg() -> None:
    # https://github.com/yukinarit/pyserde/issues/464
    # Deserializing into a generic whose type argument is itself a generic
    # dataclass (e.g. ``Foo[Bar[int]]``) used to leave the inner dataclass as a
    # raw dict instead of reconstructing it.
    T = TypeVar("T")

    @serde.serde
    class Bar(Generic[T]):
        inner: T

    @serde.serde
    class Foo(Generic[T]):
        inner: T

    # A plain type argument keeps working.
    f1 = Foo(10)
    assert f1 == serde.json.from_json(Foo[int], serde.json.to_json(f1))

    # A generic dataclass as the type argument is now reconstructed.
    f2 = Foo(Bar(10))
    json = serde.json.to_json(f2)
    assert json == '{"inner":{"inner":10}}'
    assert f2 == serde.json.from_json(Foo[Bar[int]], json)

    # Nested more than one level deep also works.
    f3 = Foo(Bar(Bar(10)))
    assert f3 == serde.json.from_json(Foo[Bar[Bar[int]]], serde.json.to_json(f3))


@pytest.mark.parametrize("se,de", all_formats)
def test_new_type_container(se: Any, de: Any) -> None:
    Bare = NewType("Bare", dict)  # type: ignore[type-arg]
    Mapping = NewType("Mapping", dict[str, int])
    Ids = NewType("Ids", list[int])

    @serde.serde
    class Foo:
        bare: Bare
        mapping: Mapping
        ids: Ids

    f = Foo(Bare({"a": "b"}), Mapping({"x": 1}), Ids([1, 2]))
    assert f == de(Foo, se(f))


def test_new_type_container_nested_dataclass() -> None:
    @dataclasses.dataclass
    class Item:
        v: int

    Items = NewType("Items", list[Item])
    Named = NewType("Named", dict[str, Item | None])

    @serde.serde
    class Foo:
        items: Items
        named: Named

    f = Foo(Items([Item(1)]), Named({"a": Item(2), "b": None}))
    assert {"items": [{"v": 1}], "named": {"a": {"v": 2}, "b": None}} == serde.to_dict(f)
    assert f == serde.from_dict(Foo, serde.to_dict(f))


@pytest.mark.parametrize("se,de", all_formats)
def test_new_type_container_optional_and_union(se: Any, de: Any) -> None:
    Ids = NewType("Ids", list[int])
    Mapping = NewType("Mapping", dict[str, int])

    @serde.serde
    class Foo:
        opt: Optional[Ids]
        union: Ids | str
        union_rev: str | Mapping
        nested: list[Ids]

    for f in [
        Foo(Ids([1]), Ids([2]), Mapping({"x": 1}), [Ids([3])]),
        Foo(None, "s", "t", []),
    ]:
        assert f == de(Foo, se(f))


@pytest.mark.parametrize("se,de", all_formats)
def test_new_type_dataclass(se: Any, de: Any) -> None:
    @serde.serde
    class Item:
        v: int

    NItem = NewType("NItem", Item)
    NIds = NewType("NIds", NewType("Ids", list[int]))  # type: ignore[valid-newtype]

    @serde.serde
    class Foo:
        item: NItem
        ids: NIds

    f = Foo(NItem(Item(1)), NIds([1, 2]))  # type: ignore[arg-type]
    assert f == de(Foo, se(f))


def test_new_type_container_type_check() -> None:
    Ids = NewType("Ids", list[int])

    @serde.serde
    class Foo:
        ids: Ids

    with pytest.raises(serde.SerdeError):
        serde.from_dict(Foo, {"ids": ["x"]})

    @serde.serde(type_check=serde.coerce)
    class Bar:
        ids: Ids

    assert serde.from_dict(Bar, {"ids": ["1"]}) == Bar(Ids([1]))


def test_new_type_container_top_level() -> None:
    @serde.serde
    class Item:
        v: int

    Items = NewType("Items", list[Item])
    NItem = NewType("NItem", Item)
    Named = NewType("Named", dict[str, Optional[Item]])

    assert serde.from_dict(Items, [{"v": 1}]) == [Item(1)]
    assert serde.from_dict(NItem, {"v": 1}) == Item(1)
    assert serde.from_dict(Named, {"a": {"v": 1}, "b": None}) == {"a": Item(1), "b": None}
    assert serde.json.from_json(Items, '[{"v": 1}]') == [Item(1)]
    assert serde.json.to_json(Items([Item(1)])) == '[{"v":1}]'
    assert serde.toml.from_toml(NItem, "v = 1") == Item(1)


@serde.serde
class NtItem:
    v: int


NtItems = NewType("NtItems", list[NtItem])
NtNItem = NewType("NtNItem", NtItem)


@pytest.mark.parametrize("se,de", all_formats)
def test_new_type_top_level_round_trip(se: Any, de: Any) -> None:
    # A NewType of a class, and of a list of classes, given as the top-level type.
    assert de(NtNItem, se(NtNItem(NtItem(1)))) == NtItem(1)
    if (se, de) not in format_toml:  # TOML has no top-level list.
        assert de(NtItems, se(NtItems([NtItem(1), NtItem(2)]))) == [NtItem(1), NtItem(2)]


def test_new_type_inside_top_level_type() -> None:
    # A NewType inside a container or an Optional at the top level.
    assert serde.from_dict(list[NtNItem], [{"v": 1}]) == [NtItem(1)]
    assert serde.from_dict(dict[str, NtNItem], {"a": {"v": 1}}) == {"a": NtItem(1)}
    assert serde.from_dict(Optional[NtNItem], {"v": 1}) == NtItem(1)
    assert serde.from_dict(Optional[NtNItem], None) is None
    assert serde.from_dict(Optional[NtItems], [{"v": 1}]) == [NtItem(1)]
    assert serde.from_dict(Optional[NtItems], None) is None

    assert serde.from_tuple(NtNItem, (1,)) == NtItem(1)
    assert serde.from_tuple(NtItems, [(1,)]) == [NtItem(1)]
    assert serde.from_tuple(list[NtNItem], [(1,)]) == [NtItem(1)]


def test_new_type_top_level_wrong_value() -> None:
    with pytest.raises(serde.SerdeError):
        serde.from_dict(NtNItem, {"v": "x"})
    with pytest.raises(serde.SerdeError):
        serde.from_dict(NtItems, [{"v": "x"}])
    with pytest.raises(serde.SerdeError):
        serde.from_dict(list[NtNItem], [{"v": "x"}])
    with pytest.raises(serde.SerdeError, match="Expected a sequence"):
        serde.json.from_json(NtItems, '{"v": 1}')


def test_to_dict_literal_and_field_paths() -> None:
    # to_dict builds the dict as one literal when skip_none is False and every field
    # is a plain key. Other classes, and skip_none=True, use the per-field code.
    # Both must give the same keys, values and order.
    @serde.serde(rename_all="camelcase")
    class Inner:
        inner_value: int
        maybe: Optional[str]

    @serde.serde
    class Plain:
        a: int
        b: Optional[str]
        renamed: int = serde.field(rename="Renamed")
        hidden: int = serde.field(default=0, skip=True)
        inner: Optional[Inner] = None

    p = Plain(1, None, 2, 3, Inner(4, None))
    assert serde.to_dict(p) == {
        "a": 1,
        "b": None,
        "Renamed": 2,
        "inner": {"innerValue": 4, "maybe": None},
    }
    assert list(serde.to_dict(p)) == ["a", "b", "Renamed", "inner"]
    assert serde.to_dict(p, skip_none=True) == {"a": 1, "Renamed": 2, "inner": {"innerValue": 4}}
    assert serde.from_dict(Plain, serde.to_dict(p)) == Plain(1, None, 2, 0, Inner(4, None))

    # skip_if and flatten need the per-field code.
    @serde.serde
    class WithSkipIf:
        a: int
        b: list[int] = serde.field(default_factory=list, skip_if_false=True)

    assert serde.to_dict(WithSkipIf(1)) == {"a": 1}
    assert serde.to_dict(WithSkipIf(1, [2])) == {"a": 1, "b": [2]}

    @serde.serde
    class Point:
        x: int
        y: Optional[int]

    @serde.serde
    class Flattened:
        a: int
        point: Point = serde.field(flatten=True)

    assert serde.to_dict(Flattened(1, Point(2, None))) == {"a": 1, "x": 2, "y": None}

    T = TypeVar("T")

    @serde.serde
    class Box(Generic[T]):
        value: T
        rest: Optional[T] = None

    assert serde.to_dict(Box[Inner](Inner(1, None))) == {
        "value": {"innerValue": 1, "maybe": None},
        "rest": None,
    }
    assert serde.to_dict(Box[Inner](Inner(1, None)), skip_none=True) == {"value": {"innerValue": 1}}


def test_toml_and_yaml_native_datetime() -> None:
    # TOML and YAML parse unquoted dates and times into datetime objects.
    @serde.serde
    class Event:
        day: datetime.date
        at: datetime.datetime
        time: datetime.time
        until: Optional[datetime.date] = None
        days: list[datetime.date] = serde.field(default_factory=list)

    expected = Event(
        datetime.date(2024, 1, 2),
        datetime.datetime(2024, 1, 2, 3, 4, 5),
        datetime.time(3, 4, 5),
        datetime.date(2024, 1, 3),
        [datetime.date(2024, 1, 4)],
    )
    toml = """
day = 2024-01-02
at = 2024-01-02T03:04:05
time = 03:04:05
until = 2024-01-03
days = [2024-01-04]
"""
    assert serde.toml.from_toml(Event, toml) == expected

    yaml = """
day: 2024-01-02
at: 2024-01-02 03:04:05
time: "03:04:05"
until: 2024-01-03
days: [2024-01-04]
"""
    assert serde.yaml.from_yaml(Event, yaml) == expected


@pytest.mark.parametrize("se,de", formats_except(format_tuple))
def test_set_in_class_in_generic_field(se: Any, de: Any) -> None:
    # The type of `v` is not known when the code is generated, so its value is serialized
    # by to_obj. It has to convert sets to lists like the rest of the object.
    V = TypeVar("V")

    @serde.serde
    class Foo:
        s: set[int]
        o: Optional[int] = None

    @serde.serde
    class Box(Generic[V]):
        v: V

    @serde.serde
    class AnyBox:
        v: Any

    s = se(Box[Foo](Foo({1, 2}, 3)))
    assert de(Box[Foo], s) == Box(Foo({1, 2}, 3))
    v = de(AnyBox, se(AnyBox(Foo({1}, 3)), convert_sets=True)).v
    assert isinstance(v["s"], (list, tuple))  # from_msgpack returns tuples
    assert list(v["s"]) == [1]
    assert serde.to_dict(AnyBox(Foo({1}, 3)), convert_sets=False) == {"v": {"s": {1}, "o": 3}}


@pytest.mark.parametrize("se,de", formats_except(format_toml))
def test_stacked_decorator_options_both_orders(se: Any, de: Any) -> None:
    @serde.serialize(
        skip_if_none=True,
        skip_if_default=True,
        convert_sets_default=True,
        reuse_instances_default=False,
    )
    @serde.deserialize
    class SerializeOuter:
        a: Optional[int] = None
        b: int = 1
        c: set[int] = dataclasses.field(default_factory=set)
        d: datetime.date = datetime.date(2025, 1, 1)

    @serde.deserialize
    @serde.serialize(
        skip_if_none=True,
        skip_if_default=True,
        convert_sets_default=True,
        reuse_instances_default=False,
    )
    class DeserializeOuter:
        a: Optional[int] = None
        b: int = 1
        c: set[int] = dataclasses.field(default_factory=set)
        d: datetime.date = datetime.date(2025, 1, 1)

    for cls in (SerializeOuter, DeserializeOuter):
        obj = cls()
        assert serde.to_dict(obj) == {"c": [], "d": "2025-01-01"}
        assert serde.to_tuple(obj) == (None, 1, [], "2025-01-01")
        assert serde.json.to_json(obj) == '{"c":[],"d":"2025-01-01"}'

        # Explicit call-time arguments still override class defaults.
        filled = cls(a=42, b=2, c={3}, d=datetime.date(2026, 2, 3))
        assert serde.to_dict(filled) == {"a": 42, "b": 2, "c": [3], "d": "2026-02-03"}
        assert serde.to_dict(filled, convert_sets=False, reuse_instances=True) == {
            "a": 42,
            "b": 2,
            "c": {3},
            "d": datetime.date(2026, 2, 3),
        }
        assert serde.to_tuple(filled, convert_sets=False, reuse_instances=True) == (
            42,
            2,
            {3},
            datetime.date(2026, 2, 3),
        )

        # Round-trip both default and non-default instances.
        assert de(cls, se(obj)) == obj
        assert de(cls, se(filled)) == filled


def test_stacked_decorator_skip_options_with_json_passthrough() -> None:
    # Plain field types that would be eligible for orjson passthrough if
    # @deserialize clobbered skip_if_none_default or skip_if_default_default.
    # Test each option independently as well as together in both stacking orders.
    @serde.serialize(skip_if_none=True)
    @serde.deserialize
    class SkipNoneSeOuter:
        a: Optional[int] = None
        b: int = 1

    @serde.deserialize
    @serde.serialize(skip_if_none=True)
    class SkipNoneDeOuter:
        a: Optional[int] = None
        b: int = 1

    skip_none_classes: list[Any] = [SkipNoneSeOuter, SkipNoneDeOuter]
    for cls in skip_none_classes:
        assert serde.to_dict(cls()) == {"b": 1}
        assert serde.json.to_json(cls()) == '{"b":1}'
        assert serde.to_dict(cls(a=5, b=1)) == {"a": 5, "b": 1}
        assert serde.json.to_json(cls(a=5, b=1)) == '{"a":5,"b":1}'

    @serde.serialize(skip_if_default=True)
    @serde.deserialize
    class SkipDefaultSeOuter:
        a: Optional[int] = None
        b: int = 1

    @serde.deserialize
    @serde.serialize(skip_if_default=True)
    class SkipDefaultDeOuter:
        a: Optional[int] = None
        b: int = 1

    skip_default_classes: list[Any] = [SkipDefaultSeOuter, SkipDefaultDeOuter]
    for cls in skip_default_classes:
        assert serde.to_dict(cls()) == {}
        assert serde.json.to_json(cls()) == "{}"
        assert serde.to_dict(cls(a=None, b=2)) == {"b": 2}
        assert serde.json.to_json(cls(a=None, b=2)) == '{"b":2}'

    @serde.serialize(skip_if_none=True, skip_if_default=True)
    @serde.deserialize
    class BothSeOuter:
        a: Optional[int] = None
        b: int = 1

    @serde.deserialize
    @serde.serialize(skip_if_none=True, skip_if_default=True)
    class BothDeOuter:
        a: Optional[int] = None
        b: int = 1

    both_classes: list[Any] = [BothSeOuter, BothDeOuter]
    for cls in both_classes:
        assert serde.to_dict(cls()) == {}
        assert serde.json.to_json(cls()) == "{}"
        assert serde.to_dict(cls(a=5, b=2)) == {"a": 5, "b": 2}
        assert serde.json.to_json(cls(a=5, b=2)) == '{"a":5,"b":2}'


def test_stacked_bare_and_per_direction_reuse_instances_default() -> None:
    # @serialize defaults reuse_instances_default=False, while @deserialize
    # defaults reuse_instances_default=True. Stacking order must not flip either.
    @serde.serialize
    @serde.deserialize
    class BareSeOuter:
        p: pathlib.Path

    @serde.deserialize
    @serde.serialize
    class BareDeOuter:
        p: pathlib.Path

    path = pathlib.Path("/tmp/pyserde-stacked")
    for cls in (BareSeOuter, BareDeOuter):
        assert serde.to_dict(cls(path)) == {"p": str(path)}
        assert serde.to_tuple(cls(path)) == (str(path),)
        assert serde.to_dict(cls(path), reuse_instances=True) == {"p": path}

        restored = serde.from_dict(cls, {"p": path})
        assert restored.p is path
        rebuilt = serde.from_dict(cls, {"p": path}, reuse_instances=False)
        assert rebuilt.p == path and rebuilt.p is not path
        assert serde.from_tuple(cls, (path,)).p is path
        assert serde.from_tuple(cls, (path,), reuse_instances=False).p is not path

    # Explicit opposite reuse_instances_default on each direction.
    @serde.serialize(reuse_instances_default=True)
    @serde.deserialize(reuse_instances_default=False)
    class OppositeSeOuter:
        p: pathlib.Path

    @serde.deserialize(reuse_instances_default=False)
    @serde.serialize(reuse_instances_default=True)
    class OppositeDeOuter:
        p: pathlib.Path

    classes: list[Any] = [OppositeSeOuter, OppositeDeOuter]
    for cls in classes:
        assert serde.to_dict(cls(path)) == {"p": path}
        assert serde.to_dict(cls(path))["p"] is path
        assert serde.to_dict(cls(path), reuse_instances=False) == {"p": str(path)}

        rebuilt = serde.from_dict(cls, {"p": path})
        assert rebuilt.p == path and rebuilt.p is not path
        reused = serde.from_dict(cls, {"p": path}, reuse_instances=True)
        assert reused.p is path

    # Union deserialization also respects @deserialize's reuse_instances_default.
    @serde.serialize(reuse_instances_default=True)
    @serde.deserialize(reuse_instances_default=False)
    class UnionOppositeSeOuter:
        v: Union[pathlib.Path, int]

    @serde.deserialize(reuse_instances_default=False)
    @serde.serialize(reuse_instances_default=True)
    class UnionOppositeDeOuter:
        v: Union[pathlib.Path, int]

    for cls in (UnionOppositeSeOuter, UnionOppositeDeOuter):
        rebuilt_union = serde.from_dict(cls, {"v": path})
        assert rebuilt_union.v == path and rebuilt_union.v is not path
        reused_union = serde.from_dict(cls, {"v": path}, reuse_instances=True)
        assert reused_union.v is path


def test_repeated_serialize_and_deserialize_decorators() -> None:
    @serde.serialize(
        skip_if_none=False,
        skip_if_default=False,
        convert_sets_default=False,
        reuse_instances_default=True,
    )
    @serde.serialize(
        skip_if_none=True,
        skip_if_default=True,
        convert_sets_default=True,
        reuse_instances_default=False,
    )
    class ResetToPlain:
        a: Optional[int] = None
        b: int = 1
        c: set[int] = dataclasses.field(default_factory=set)
        d: datetime.date = datetime.date(2025, 1, 1)

    assert serde.to_dict(ResetToPlain()) == {
        "a": None,
        "b": 1,
        "c": set(),
        "d": datetime.date(2025, 1, 1),
    }

    @serde.serialize(
        skip_if_none=True,
        skip_if_default=True,
        convert_sets_default=True,
        reuse_instances_default=False,
    )
    @serde.serialize
    class OverrideDefaults:
        a: Optional[int] = None
        b: int = 1
        c: set[int] = dataclasses.field(default_factory=set)
        d: datetime.date = datetime.date(2025, 1, 1)

    assert serde.to_dict(OverrideDefaults()) == {"c": [], "d": "2025-01-01"}

    path = pathlib.Path("/tmp/pyserde-repeat")

    @serde.deserialize(reuse_instances_default=False)
    @serde.deserialize(reuse_instances_default=True)
    class DeFalseOuter:
        p: pathlib.Path

    @serde.deserialize(reuse_instances_default=True)
    @serde.deserialize(reuse_instances_default=False)
    class DeTrueOuter:
        p: pathlib.Path

    assert serde.from_dict(DeFalseOuter, {"p": path}).p is not path
    assert serde.from_dict(DeTrueOuter, {"p": path}).p is path


@pytest.mark.parametrize("se,de", formats_except(format_tuple, format_toml))
def test_stacked_decorators_with_flatten_rename_deny_nested_generic(se: Any, de: Any) -> None:
    @serde.serialize(skip_if_none=True)
    @serde.deserialize
    class InnerNoneSeOuter:
        y: Optional[str] = None

    @serde.deserialize
    @serde.serialize(skip_if_none=True)
    class InnerNoneDeOuter:
        y: Optional[str] = None

    @serde.serde
    class FlatNoneSe:
        inner: InnerNoneSeOuter = serde.field(default_factory=InnerNoneSeOuter, flatten=True)

    @serde.serde
    class FlatNoneDe:
        inner: InnerNoneDeOuter = serde.field(default_factory=InnerNoneDeOuter, flatten=True)

    flat_none_pairs: list[tuple[Any, Any]] = [
        (FlatNoneSe, InnerNoneSeOuter),
        (FlatNoneDe, InnerNoneDeOuter),
    ]
    for flat_cls, inner_cls in flat_none_pairs:
        assert serde.to_dict(flat_cls()) == {}
        assert serde.to_dict(flat_cls(inner_cls("hi"))) == {"y": "hi"}
        for obj in (flat_cls(), flat_cls(inner_cls("hi"))):
            assert de(flat_cls, se(obj)) == obj

    @serde.serialize(skip_if_default=True)
    @serde.deserialize
    class InnerSeOuter:
        x: int = 0
        y: Optional[str] = None

    @serde.deserialize
    @serde.serialize(skip_if_default=True)
    class InnerDeOuter:
        x: int = 0
        y: Optional[str] = None

    @serde.serde
    class FlatSe:
        inner: InnerSeOuter = serde.field(default_factory=InnerSeOuter, flatten=True)

    @serde.serde
    class FlatDe:
        inner: InnerDeOuter = serde.field(default_factory=InnerDeOuter, flatten=True)

    flat_pairs: list[tuple[Any, Any]] = [(FlatSe, InnerSeOuter), (FlatDe, InnerDeOuter)]
    for flat_cls, inner_cls in flat_pairs:
        assert serde.to_dict(flat_cls()) == {}
        assert serde.to_dict(flat_cls(inner_cls(x=3))) == {"x": 3}
        for obj in (flat_cls(), flat_cls(inner_cls(x=3)), flat_cls(inner_cls(x=0, y="hi"))):
            assert de(flat_cls, se(obj)) == obj

    @serde.serialize(rename_all="camelcase", skip_if_none=True)
    @serde.deserialize(rename_all="camelcase", deny_unknown_fields=True)
    class NamedSeOuter:
        first_name: str
        nick_name: Optional[str] = None

    @serde.deserialize(rename_all="camelcase", deny_unknown_fields=True)
    @serde.serialize(rename_all="camelcase", skip_if_none=True)
    class NamedDeOuter:
        first_name: str
        nick_name: Optional[str] = None

    named_classes: list[Any] = [NamedSeOuter, NamedDeOuter]
    for cls in named_classes:
        assert serde.to_dict(cls("Ada")) == {"firstName": "Ada"}
        assert de(cls, se(cls("Ada"))) == cls("Ada")
        assert de(cls, se(cls("Ada", "Lovelace"))) == cls("Ada", "Lovelace")
        with pytest.raises(serde.SerdeError):
            serde.from_dict(cls, {"firstName": "Ada", "extra": 1})

    U = TypeVar("U")

    @serde.serialize(skip_if_none=True, skip_if_default=True)
    @serde.deserialize
    class BoxSeOuter(Generic[U]):
        value: Optional[U] = None
        count: int = 0

    @serde.deserialize
    @serde.serialize(skip_if_none=True, skip_if_default=True)
    class BoxDeOuter(Generic[U]):
        value: Optional[U] = None
        count: int = 0

    box_pairs: list[tuple[Any, Any]] = [(BoxSeOuter, InnerSeOuter), (BoxDeOuter, InnerDeOuter)]
    for box_cls, inner_cls in box_pairs:
        empty = box_cls[inner_cls]()
        assert serde.to_dict(empty) == {}
        assert de(box_cls[inner_cls], se(empty)) == empty
        filled = box_cls[inner_cls](inner_cls(x=7), count=2)
        assert serde.to_dict(filled) == {"value": {"x": 7}, "count": 2}
        assert de(box_cls[inner_cls], se(filled)) == filled


def test_stacked_decorators_subclass_and_plain_dataclass_call_order() -> None:
    @serde.serialize(
        skip_if_none=True,
        skip_if_default=True,
        convert_sets_default=True,
        reuse_instances_default=False,
    )
    @serde.deserialize
    class Base:
        a: Optional[int] = None
        b: int = 1

    @serde.serialize
    @serde.deserialize
    @dataclasses.dataclass
    class Child(Base):
        c: Optional[int] = None

    assert serde.to_dict(Base()) == {}
    assert serde.to_dict(Child()) == {"a": None, "b": 1, "c": None}

    @dataclasses.dataclass
    class PlainDeFirst:
        p: pathlib.Path = pathlib.Path("/tmp/pyserde-plain-de")

    @dataclasses.dataclass
    class PlainSeFirst:
        p: pathlib.Path = pathlib.Path("/tmp/pyserde-plain-se")

    p_de = pathlib.Path("/tmp/pyserde-plain-de")
    assert serde.from_dict(PlainDeFirst, {"p": p_de}).p is p_de
    assert serde.to_dict(PlainDeFirst()) == {"p": str(p_de)}

    p_se = pathlib.Path("/tmp/pyserde-plain-se")
    assert serde.to_dict(PlainSeFirst()) == {"p": str(p_se)}
    assert serde.from_dict(PlainSeFirst, {"p": p_se}).p is p_se


def test_stacked_decorators_transparent_and_tagging() -> None:
    @serde.serialize(transparent=True, reuse_instances_default=False)
    @serde.deserialize(transparent=True, reuse_instances_default=True)
    class TransparentSeOuter:
        p: pathlib.Path

    @serde.deserialize(transparent=True, reuse_instances_default=True)
    @serde.serialize(transparent=True, reuse_instances_default=False)
    class TransparentDeOuter:
        p: pathlib.Path

    path = pathlib.Path("/tmp/pyserde-transparent")
    transparent_classes: list[Any] = [TransparentSeOuter, TransparentDeOuter]
    for cls in transparent_classes:
        assert serde.to_dict(cls(path)) == str(path)
        assert serde.from_dict(cls, path).p is path
        assert serde.from_dict(cls, str(path)) == cls(path)

    @serde.serialize(transparent=True)
    @serde.deserialize
    class AsymmetricSeOuter:
        v: int

    @serde.deserialize
    @serde.serialize(transparent=True)
    class AsymmetricDeOuter:
        v: int

    asymmetric_classes: list[Any] = [AsymmetricSeOuter, AsymmetricDeOuter]
    for cls in asymmetric_classes:
        assert serde.to_dict(cls(5)) == 5
        assert serde.from_dict(cls, {"v": 5}) == cls(5)

    @serde.serde
    class TagA:
        x: int

    @serde.serde
    class TagB:
        y: str

    @serde.serialize(tagging=serde.InternalTagging("kind"), skip_if_none=True)
    @serde.deserialize(tagging=serde.InternalTagging("kind"), reuse_instances_default=False)
    class TaggedSeOuter:
        item: Union[TagA, TagB]
        note: Optional[str] = None
        p: pathlib.Path = pathlib.Path("/tmp/pyserde-tag")

    @serde.deserialize(tagging=serde.InternalTagging("kind"), reuse_instances_default=False)
    @serde.serialize(tagging=serde.InternalTagging("kind"), skip_if_none=True)
    class TaggedDeOuter:
        item: Union[TagA, TagB]
        note: Optional[str] = None
        p: pathlib.Path = pathlib.Path("/tmp/pyserde-tag")

    tag_path = pathlib.Path("/tmp/pyserde-tag")
    tagged_classes: list[Any] = [TaggedSeOuter, TaggedDeOuter]
    for cls in tagged_classes:
        obj = cls(TagA(1))
        assert serde.to_dict(obj) == {"item": {"x": 1, "kind": "TagA"}, "p": str(tag_path)}
        restored = serde.from_dict(cls, {"item": {"x": 1, "kind": "TagA"}, "p": tag_path})
        assert restored == obj and restored.p is not tag_path


@dataclasses.dataclass
class _MutRecB1:
    a: Optional["_MutRecA1"] = None


@dataclasses.dataclass
class _MutRecA1:
    b: Optional[_MutRecB1] = None
    x: Optional[int] = None
    d: datetime.date = datetime.date(2025, 1, 1)


@dataclasses.dataclass
class _MutRecB2:
    a: Optional["_MutRecA2"] = None


@dataclasses.dataclass
class _MutRecA2:
    b: Optional[_MutRecB2] = None
    p: pathlib.Path = pathlib.Path("/tmp/pyserde-mutrec")


def test_mutually_recursive_decorator_factory_preserves_options() -> None:
    serde.serialize(skip_if_none=True, reuse_instances_default=True)(_MutRecA1)
    assert serde.to_dict(_MutRecA1()) == {"d": datetime.date(2025, 1, 1)}

    serde.deserialize(reuse_instances_default=False)(_MutRecA2)
    path = pathlib.Path("/tmp/pyserde-mutrec")
    restored = serde.from_dict(_MutRecA2, {"b": None, "p": path})
    assert restored.p == path and restored.p is not path


@pytest.mark.parametrize("se,de", all_formats)
def test_stacked_decorator_roundtrip_all_formats(se: Any, de: Any) -> None:
    @serde.serialize(skip_if_default=True, reuse_instances_default=False)
    @serde.deserialize
    class SeOuter:
        a: int = 1
        d: datetime.date = datetime.date(2025, 1, 1)

    @serde.deserialize
    @serde.serialize(skip_if_default=True, reuse_instances_default=False)
    class DeOuter:
        a: int = 1
        d: datetime.date = datetime.date(2025, 1, 1)

    for cls in (SeOuter, DeOuter):
        assert serde.to_dict(cls()) == {"d": "2025-01-01"}
        assert de(cls, se(cls())) == cls()
        custom = cls(a=9, d=datetime.date(2026, 5, 6))
        assert de(cls, se(custom)) == custom
