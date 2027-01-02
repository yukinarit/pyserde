import dataclasses
import datetime
import logging
import uuid
from dataclasses import dataclass
from ipaddress import IPv4Address
from typing import (
    Generic,
    NewType,
    Optional,
    TypeVar,
    Union,
    Any,
    Literal,
)
from uuid import UUID

import pytest

from serde import (
    SerdeError,
    from_dict,
    from_tuple,
    init as serde_init,
    logger,
    serde,
    to_dict,
    to_tuple,
    InternalTagging,
    AdjacentTagging,
    Untagged,
    disabled,
)
from serde.json import from_json, to_json

from .common import all_formats, format_toml, formats_except

logging.basicConfig(level=logging.WARNING)
logger.setLevel(logging.DEBUG)

serde_init(True)


@serde
@dataclass(unsafe_hash=True)
class PriUnion:
    """
    Union Primitives.
    """

    v: int | str | float | bool


@serde
@dataclass(unsafe_hash=True)
class PriOptUnion:
    """
    Union Primitives.
    """

    v: Union[Optional[int], Optional[str], Optional[float], Optional[bool]]


@serde
@dataclass(unsafe_hash=True)
class OptionalUnion:
    """
    Union Primitives.
    """

    v: Optional[Union[int, str]]


@serde
@dataclass(unsafe_hash=True)
class ContUnion:
    """
    Union Containers.
    """

    v: Union[dict[str, int], list[int], list[str]]


@serde
@dataclass(unsafe_hash=True)
class LitUnion:
    """
    Union of literals
    """

    v: Union[int, Literal["foo", "bar", "*"]]  # noqa


def test_union() -> None:
    v = PriUnion(10)
    s = '{"v":10}'
    assert s == to_json(v)
    assert v == from_json(PriUnion, s)

    v = PriUnion(10.0)
    s = '{"v":10.0}'
    assert s == to_json(v)
    assert v == from_json(PriUnion, s)

    v = PriUnion("foo")
    s = '{"v":"foo"}'
    assert s == to_json(v)
    assert v == from_json(PriUnion, s)

    v = PriUnion(True)
    s = '{"v":true}'
    assert s == to_json(v)
    assert v == from_json(PriUnion, s)


def test_union_optional() -> None:
    v = PriOptUnion(10)
    s = '{"v":10}'
    assert s == to_json(v)
    assert v == from_json(PriOptUnion, s)

    v = PriOptUnion(None)
    s = '{"v":null}'
    assert s == to_json(v)
    assert v == from_json(PriOptUnion, s)

    v = PriOptUnion("foo")
    s = '{"v":"foo"}'
    assert s == to_json(v)
    assert v == from_json(PriOptUnion, s)

    v = PriOptUnion(10.0)
    s = '{"v":10.0}'
    assert s == to_json(v)
    assert v == from_json(PriOptUnion, s)

    v = PriOptUnion(False)
    s = '{"v":false}'
    assert s == to_json(v)
    assert v == from_json(PriOptUnion, s)

    assert PriOptUnion(None) == from_json(PriOptUnion, "{}")
    assert OptionalUnion(None) == from_json(OptionalUnion, "{}")


def test_union_containers() -> None:
    v = ContUnion([1, 2, 3])
    s = '{"v":[1,2,3]}'
    assert s == to_json(v)
    assert v == from_json(ContUnion, s)

    v = ContUnion(["1", "2", "3"])
    s = '{"v":["1","2","3"]}'
    assert s == to_json(v)
    assert v == from_json(ContUnion, s)

    v = ContUnion({"a": 1, "b": 2, "c": 3})
    s = '{"v":{"a":1,"b":2,"c":3}}'
    assert s == to_json(v)
    # Note: this only works because dict[str, int] comes first in Union otherwise a list would win
    assert v == from_json(ContUnion, s)


def test_union_with_frozenset() -> None:
    for typ in (Union[int, frozenset], Union[int, frozenset[int]]):
        v = from_json(typ, "[1,2]")
        assert type(v) is frozenset
        assert v == frozenset({1, 2})
        assert from_json(typ, "10") == 10

    @serde
    class Foo:
        v: Union[int, frozenset]
        w: Union[int, frozenset[int]]

    foo = Foo(frozenset({1}), frozenset({2}))
    formats: list[tuple[Any, Any]] = [
        (to_dict, from_dict),
        (to_tuple, from_tuple),
        (to_json, from_json),
    ]
    for se, de in formats:
        ff = de(Foo, se(foo))
        assert ff == foo
        assert type(ff.v) is type(ff.w) is frozenset


def test_union_with_literal() -> None:
    v = LitUnion(10)
    s = '{"v":10}'
    assert s == to_json(v)
    assert v == from_json(LitUnion, s)

    v = LitUnion("foo")
    s = '{"v":"foo"}'
    assert s == to_json(v)
    assert v == from_json(LitUnion, s)

    v = LitUnion("bar")
    s = '{"v":"bar"}'
    assert s == to_json(v)
    assert v == from_json(LitUnion, s)

    v = LitUnion("*")
    s = '{"v":"*"}'
    assert s == to_json(v)
    assert v == from_json(LitUnion, s)

    s = '{"v":"boo"}'

    with pytest.raises(SerdeError):
        from_json(LitUnion, s)


def test_union_with_complex_types() -> None:
    @serde
    class A:
        v: Union[int, IPv4Address, UUID]

    a_int = A(1)
    a_int_json = '{"v":1}'
    assert to_json(a_int) == a_int_json
    assert from_json(A, a_int_json) == a_int
    assert a_int == from_dict(A, to_dict(a_int))

    a_ip = A(IPv4Address("127.0.0.1"))
    a_ip_json = '{"v":"127.0.0.1"}'
    assert to_json(a_ip) == a_ip_json
    assert from_json(A, a_ip_json) == a_ip
    assert a_ip == from_dict(A, to_dict(a_ip))

    a_uid = A(UUID("a317958e-4cbb-4213-9f23-eaff1563c472"))
    a_uid_json = '{"v":"a317958e-4cbb-4213-9f23-eaff1563c472"}'
    assert to_json(a_uid) == a_uid_json
    assert from_json(A, a_uid_json) == a_uid
    assert a_uid == from_dict(A, to_dict(a_uid))


def test_union_with_complex_types_and_reuse_instances() -> None:
    @serde(reuse_instances_default=True)
    class A:
        v: Union[int, IPv4Address, UUID]

    a_int = A(1)
    a_int_roundtrip = from_dict(A, to_dict(a_int))
    assert a_int == a_int_roundtrip
    assert a_int.v is a_int_roundtrip.v

    a_ip = A(IPv4Address("127.0.0.1"))
    a_ip_roundtrip = from_dict(A, to_dict(a_ip))
    assert a_ip == a_ip_roundtrip
    assert a_ip.v is a_ip_roundtrip.v

    a_uid = A(UUID("a317958e-4cbb-4213-9f23-eaff1563c472"))
    a_uid_roundtrip = from_dict(A, to_dict(a_uid))
    assert a_uid == a_uid_roundtrip
    assert a_uid.v is a_uid_roundtrip.v


def test_optional_union_with_complex_types() -> None:
    @serde
    class A:
        v: Optional[Union[int, IPv4Address, UUID]]

    a = A(123)
    assert a == from_dict(A, to_dict(a, reuse_instances=False), reuse_instances=False)
    assert a == from_dict(A, to_dict(a, reuse_instances=True), reuse_instances=True)

    a_none = A(None)
    assert a_none == from_dict(A, to_dict(a_none, reuse_instances=False), reuse_instances=False)
    assert a_none == from_dict(A, to_dict(a_none, reuse_instances=True), reuse_instances=True)


def test_optional_complex_type_with_default() -> None:
    for T, default in [
        (IPv4Address, IPv4Address("127.0.0.1")),
        (UUID, UUID("9c244009-c60d-452b-a378-b8afdc0c2d90")),
    ]:

        @serde
        class A:
            id: Optional[T] = None  # type: ignore[valid-type]

        a = A(default)
        assert a == from_dict(A, to_dict(a, reuse_instances=False), reuse_instances=False)
        assert a == from_dict(A, to_dict(a, reuse_instances=True), reuse_instances=True)

        a_none = A(None)
        assert a_none == from_dict(A, to_dict(a_none, reuse_instances=False), reuse_instances=False)
        assert a_none == from_dict(A, to_dict(a_none, reuse_instances=True), reuse_instances=True)

        a_default = A()
        assert a_default == from_dict(
            A, to_dict(a_default, reuse_instances=False), reuse_instances=False
        )
        assert a_default == from_dict(
            A, to_dict(a_default, reuse_instances=True), reuse_instances=True
        )


def test_union_with_complex_types_in_containers() -> None:
    @serde
    class A:
        v: Union[list[IPv4Address], list[UUID]]

    a_ips = A([IPv4Address("127.0.0.1"), IPv4Address("10.0.0.1")])
    assert a_ips == from_dict(A, to_dict(a_ips, reuse_instances=False), reuse_instances=False)
    assert a_ips == from_dict(A, to_dict(a_ips, reuse_instances=True), reuse_instances=True)

    a_uids = A(
        [UUID("9c244009-c60d-452b-a378-b8afdc0c2d90"), UUID("5831dc09-20fe-4433-b476-5866b7143364")]
    )
    assert a_uids == from_dict(A, to_dict(a_uids, reuse_instances=False), reuse_instances=False)
    assert a_uids == from_dict(A, to_dict(a_uids, reuse_instances=True), reuse_instances=True)

    a_empty = A([])
    assert a_empty == from_dict(A, to_dict(a_empty, reuse_instances=False), reuse_instances=False)
    assert a_empty == from_dict(A, to_dict(a_empty, reuse_instances=True), reuse_instances=True)


def test_union_exception_if_nothing_matches() -> None:
    @serde
    class A:
        v: Union[IPv4Address, UUID]

    with pytest.raises(SerdeError) as ex1:
        from_dict(A, {"v": "not-ip-or-uuid"})
    assert str(ex1.value) == (
        "Can not deserialize 'not-ip-or-uuid' of type str into Union[IPv4Address, UUID], at A.v\n"
        "Reasons:\n"
        " Failed to deserialize into IPv4Address: Expected 4 octets in 'not-ip-or-uuid'\n"
        " Failed to deserialize into UUID: badly formed hexadecimal UUID string"
    )

    with pytest.raises(SerdeError) as ex2:
        from_dict(A, {"v": "not-ip-or-uuid"}, reuse_instances=True)
    assert str(ex2.value) == (
        "Can not deserialize 'not-ip-or-uuid' of type str into Union[IPv4Address, UUID], at A.v\n"
        "Reasons:\n"
        " Failed to deserialize into IPv4Address: Expected 4 octets in 'not-ip-or-uuid'\n"
        " Failed to deserialize into UUID: badly formed hexadecimal UUID string"
    )

    with pytest.raises(SerdeError) as ex3:
        from_dict(A, {"v": None})
    # omit reason because it is not the same for all python versions & operating systems
    assert str(ex3.value).startswith(
        "Can not deserialize None of type NoneType into Union[IPv4Address, UUID], at A.v\n"
    )

    with pytest.raises(SerdeError) as ex4:
        a = A(uuid.uuid4())
        a.v = "not-ip-or-uuid"  # type: ignore
        to_dict(a)
    assert (
        str(ex4.value)
        == "Can not serialize 'not-ip-or-uuid' of type str for Union[IPv4Address, UUID]"
    )

    with pytest.raises(SerdeError) as ex5:
        a = A(uuid.uuid4())
        a.v = "not-ip-or-uuid"  # type: ignore
        to_dict(a, reuse_instances=True)
    assert (
        str(ex5.value)
        == "Can not serialize 'not-ip-or-uuid' of type str for Union[IPv4Address, UUID]"
    )

    with pytest.raises(SerdeError) as ex6:
        a = A(uuid.uuid4())
        a.v = None  # type: ignore
        to_dict(a, reuse_instances=True)
    assert str(ex6.value) == "Can not serialize None of type NoneType for Union[IPv4Address, UUID]"


def test_union_in_union() -> None:
    @serde
    class A:
        v: Union[UUID, Union[int, str]]

    a_uuid = A(UUID("00611ee9-7ca3-41d3-9607-ea7268e264ea"))
    assert a_uuid == from_dict(A, to_dict(a_uuid, reuse_instances=False), reuse_instances=False)
    assert a_uuid == from_dict(A, to_dict(a_uuid, reuse_instances=True), reuse_instances=True)

    a_int = A(1)
    assert a_int == from_dict(A, to_dict(a_int, reuse_instances=False), reuse_instances=False)
    assert a_int == from_dict(A, to_dict(a_int, reuse_instances=True), reuse_instances=True)

    a_str = A("hello")
    assert a_str == from_dict(A, to_dict(a_str, reuse_instances=False), reuse_instances=False)
    assert a_str == from_dict(A, to_dict(a_str, reuse_instances=True), reuse_instances=True)


def test_union_in_other_type() -> None:
    @serde
    class A:
        v: dict[str, Union[UUID, int]]

    a_uuid = A({"key": UUID("00611ee9-7ca3-41d3-9607-ea7268e264ea")})
    assert a_uuid == from_dict(A, to_dict(a_uuid, reuse_instances=False), reuse_instances=False)
    assert a_uuid == from_dict(A, to_dict(a_uuid, reuse_instances=True), reuse_instances=True)

    a_int = A({"key": 1})
    assert a_int == from_dict(A, to_dict(a_int, reuse_instances=False), reuse_instances=False)
    assert a_int == from_dict(A, to_dict(a_int, reuse_instances=True), reuse_instances=True)


def test_union_rename_all() -> None:
    @serde(rename_all="pascalcase")
    class Foo:
        bar_baz: Union[int, str]

    assert to_dict(Foo(10)) == {"BarBaz": 10}
    assert from_dict(Foo, {"BarBaz": "foo"}) == Foo("foo")


def test_union_with_list_of_other_class() -> None:
    @serde
    class A:
        a: int

    @serde
    class B:
        b: Union[list[A], str]

    b = B([A(1)])
    b_dict = {"b": [{"a": 1}]}
    assert to_dict(b) == b_dict
    assert from_dict(B, b_dict) == b


# relates to https://github.com/yukinarit/pyserde/issues/113
def test_union_with_union_in_nested_types() -> None:
    @serde
    class A:
        v: Union[UUID, list[Union[UUID, int]]]

    a_uuid = A([UUID("00611ee9-7ca3-41d3-9607-ea7268e264ea")])
    assert to_dict(a_uuid, reuse_instances=False) == {"v": ["00611ee9-7ca3-41d3-9607-ea7268e264ea"]}
    assert a_uuid == from_dict(A, to_dict(a_uuid, reuse_instances=False), reuse_instances=False)
    assert a_uuid == from_dict(A, to_dict(a_uuid, reuse_instances=True), reuse_instances=True)

    a_int = A([1])
    assert to_dict(a_int) == {"v": [1]}
    assert a_int == from_dict(A, to_dict(a_int, reuse_instances=False), reuse_instances=False)
    assert a_int == from_dict(A, to_dict(a_int, reuse_instances=True), reuse_instances=True)


# relates to https://github.com/yukinarit/pyserde/issues/113
def test_union_with_union_in_nested_tuple() -> None:
    @serde
    class A:
        v: Union[bool, tuple[Union[str, int]]]

    a_bool = A(False)
    a_bool_dict = {"v": False}
    assert to_dict(a_bool) == a_bool_dict
    assert from_dict(A, a_bool_dict) == a_bool

    a_str = A(("a",))
    a_str_dict = {"v": ("a",)}
    assert to_dict(a_str) == a_str_dict
    assert from_dict(A, a_str_dict) == a_str

    a_int = A((1,))
    a_int_dict = {"v": (1,)}
    assert to_dict(a_int) == a_int_dict
    assert from_dict(A, a_int_dict) == a_int


@pytest.mark.skip(reason="Known issue with generic union deserialization - TODO fix")
def test_generic_union() -> None:
    T = TypeVar("T")
    U = TypeVar("U")

    @serde
    class Foo(Generic[T]):
        v: T

    @serde
    class Bar(Generic[U]):
        v: U

    @serde
    class A:
        v: Union[Foo[int], Bar[str]]

    a = A(Foo[int](10))
    assert a == from_dict(A, to_dict(a))
    assert a == from_tuple(A, to_tuple(a))

    a = A(Bar[str]("foo"))
    assert a == from_dict(A, to_dict(a))
    assert a == from_tuple(A, to_tuple(a))

    @serde
    class B(Generic[T, U]):
        v: Union[Foo[T], Bar[U]]

    b = B[int, str](Foo[int](10))
    assert b == from_dict(B[int, str], to_dict(b))
    assert b == from_tuple(B[int, str], to_tuple(b))

    b = B[Foo[int], Bar[str]](Foo(Foo(10)))  # type: ignore[assignment]
    assert {"v": {"v": {"v": 10}}} == to_dict(b)
    # TODO Nested union generic still doesn't work
    # assert b == from_dict(B[Foo[int], Bar[str]], to_dict(b))


def test_external_tagging() -> None:
    @serde
    class Bar:
        b: int

    @serde
    class Baz:
        b: int

    @serde
    class Nested:
        v: Union[Bar, Baz]

    @serde
    class Foo:
        a: Union[Bar, Baz]
        b: Union[int, str]
        c: Union[dict[int, str], list[int]]
        d: Union[int, Nested]

    f = Foo(Bar(10), "foo", {10: "bar"}, Nested(Baz(100)))
    d = {
        "a": {
            "Bar": {"b": 10}
        },  # Union of dataclasses will be (de)serialized with external tagging
        "b": "foo",  # non dataclass will be untagged
        "c": {10: "bar"},
        "d": {"Nested": {"v": {"Baz": {"b": 100}}}},
    }
    assert to_dict(f) == d
    assert from_dict(Foo, d) == f

    @serde
    class FooMixed:
        a: Union[Bar, int]  # Mix of dataclass and non dataclass

    f_mixed = FooMixed(Bar(10))
    assert from_dict(FooMixed, to_dict(f_mixed)) == f_mixed
    f_mixed2 = FooMixed(10)
    assert from_dict(FooMixed, to_dict(f_mixed2)) == f_mixed2

    @serde
    class FooUnion:
        a: Union[Bar, Baz]

    f_union = FooUnion(Bar(10))
    assert f_union  # Use the variable

    # Tag not found
    with pytest.raises(SerdeError):
        assert from_dict(Foo, {"a": {"TagNotFound": {"b": 10}}})

    # Tag is correct, but incompatible data
    with pytest.raises(SerdeError):
        assert from_dict(Foo, {"a": {"Bar": {"c": 10}}})


def test_internal_tagging() -> None:
    from serde import InternalTagging

    @serde
    class Bar:
        v: int

    @serde
    class Baz:
        v: int

    @serde(tagging=InternalTagging("type"))
    class Nested:
        v: Union[Bar, Baz]

    @serde(tagging=InternalTagging("type"))
    class FooInternalComplete:
        a: Union[Bar, Baz]
        b: Union[int, str]
        c: Union[dict[int, str], list[int]]
        d: Union[int, Nested]

    f = FooInternalComplete(Bar(10), "foo", {10: "bar"}, Nested(Baz(100)))
    d = {
        "a": {
            "type": "Bar",
            "v": 10,
        },  # Union of dataclasses will be (de)serialized with internal tagging
        "b": "foo",  # non dataclass will be untagged
        "c": {10: "bar"},
        "d": {"type": "Nested", "v": {"type": "Baz", "v": 100}},
    }
    assert to_dict(f) == d
    assert from_dict(FooInternalComplete, d) == f

    @serde(tagging=InternalTagging("type"))
    class FooInternal:
        a: Union[Bar, Baz]

    f_internal = FooInternal(Bar(10))
    assert f_internal  # Use the variable

    # Tag not found
    with pytest.raises(SerdeError):
        assert from_dict(FooInternal, {"a": {"TagNotFound": "", "v": 10}})

    # Tag is correct, but incompatible data
    with pytest.raises(SerdeError):
        assert from_dict(FooInternal, {"a": {"type": "Bar", "c": 10}})

    with pytest.raises(TypeError):
        # Tag is not specified in attribute
        @serde(tagging=InternalTagging())  # type: ignore[call-overload]
        class FooErrorTest:
            pass


def test_internal_tagging_with_deny_unknown_fields() -> None:
    @serde(deny_unknown_fields=True)
    class Bar:
        v: int

    @serde(deny_unknown_fields=True)
    class Baz:
        v: int

    @serde(tagging=InternalTagging("type"))
    class Outer:
        a: Union[Bar, Baz]

    obj = Outer(Bar(10))
    data = {"a": {"v": 10, "type": "Bar"}}

    assert to_dict(obj) == data
    assert from_dict(Outer, data) == obj


def test_adjacent_tagging() -> None:
    from serde import AdjacentTagging

    @serde
    class Bar:
        v: int

    @serde
    class Baz:
        v: int

    @serde(tagging=AdjacentTagging("type", "content"))
    class Nested:
        v: Union[Bar, Baz]

    @serde(tagging=AdjacentTagging("type", "content"))
    class Foo:
        a: Union[Bar, Baz]
        b: Union[int, str]
        c: Union[dict[int, str], list[int]]
        d: Union[int, Nested]

    f = Foo(Bar(10), "foo", {10: "bar"}, Nested(Baz(100)))
    d = {
        "a": {
            "type": "Bar",
            "content": {"v": 10},
        },  # Union of dataclasses will be (de)serialized with adjacent tagging
        "b": "foo",  # non dataclass will be untagged
        "c": {10: "bar"},
        "d": {"type": "Nested", "content": {"v": {"type": "Baz", "content": {"v": 100}}}},
    }
    assert to_dict(f) == d
    assert from_dict(Foo, d) == f

    @serde(tagging=AdjacentTagging("type", "content"))
    class FooAdjacent:
        a: Union[Bar, Baz]

    f_adjacent = FooAdjacent(Bar(10))
    assert f_adjacent  # Use the variable

    # Tag not found
    with pytest.raises(SerdeError):
        assert from_dict(FooAdjacent, {"a": {"TagNotFound": "", "content": {"v": 10}}})

    # Content tag not found
    with pytest.raises(SerdeError):
        assert from_dict(FooAdjacent, {"a": {"type": "Bar", "TagNotFound": {"v": 10}}})

    # Tag is correct, but incompatible data
    with pytest.raises(SerdeError):
        assert from_dict(FooAdjacent, {"a": {"type": "Bar", "content": {"c": 10}}})

    with pytest.raises(TypeError):
        # Tag is not specified in attribute
        @serde(tagging=AdjacentTagging(content="content"))  # type: ignore[call-overload]
        class FooContentError:
            pass

    with pytest.raises(TypeError):
        # Content is not specified in attribute
        @serde(tagging=AdjacentTagging(tag="tag"))  # type: ignore[call-overload]
        class FooTagError:
            pass

    with pytest.raises(TypeError):
        # Tag/Content is not specified in attribute
        @serde(tagging=AdjacentTagging())  # type: ignore[call-overload]
        class FooNoArgsError:
            pass


def test_tagging_with_renamed_class() -> None:
    from serde import AdjacentTagging

    @serde(rename="A")
    class ConfigA:
        v: str

    @serde(rename="B")
    class ConfigB:
        v: int

    @serde
    class External:
        a: Union[ConfigA, ConfigB]

    f_ext = External(ConfigB(10))
    d_ext = {"a": {"B": {"v": 10}}}
    assert to_dict(f_ext) == d_ext
    assert from_dict(External, d_ext) == f_ext

    @serde(tagging=InternalTagging("type"))
    class Internal:
        a: list[Union[ConfigA, ConfigB]]

    f_int = Internal([ConfigA("foo"), ConfigB(10)])
    d_int = {"a": [{"type": "A", "v": "foo"}, {"type": "B", "v": 10}]}
    assert to_dict(f_int) == d_int
    assert from_dict(Internal, d_int) == f_int

    @serde(tagging=AdjacentTagging("type", "content"))
    class Adjacent:
        a: Union[ConfigA, ConfigB]

    f_adj = Adjacent(ConfigA("foo"))
    d_adj = {"a": {"type": "A", "content": {"v": "foo"}}}
    assert to_dict(f_adj) == d_adj
    assert from_dict(Adjacent, d_adj) == f_adj

    # The original class name is no longer accepted as a tag
    with pytest.raises(SerdeError, match="tag 'A' isn't found"):
        from_dict(Internal, {"a": [{"type": "ConfigA", "v": "foo"}]})

    # Top-level union with tagging
    union = InternalTagging("type", Union[ConfigA, ConfigB])
    assert to_json(ConfigB(1), cls=union) == '{"v":1,"type":"B"}'
    assert from_json(union, '{"v":1,"type":"B"}') == ConfigB(1)


@serde(rename="A")
class RenamedA:
    v: str


@serde(rename="B")
class RenamedB:
    v: int


@serde
class RenamedExternal:
    a: Union[RenamedA, RenamedB]
    b: Optional[Union[RenamedA, RenamedB]]
    c: list[Union[RenamedA, RenamedB]]


@serde(tagging=InternalTagging("type"))
class RenamedInternal:
    a: Union[RenamedA, RenamedB]
    b: Optional[Union[RenamedA, RenamedB]]
    c: list[Union[RenamedA, RenamedB]]


@serde(tagging=AdjacentTagging("type", "content"))
class RenamedAdjacent:
    a: Union[RenamedA, RenamedB]
    b: Optional[Union[RenamedA, RenamedB]]
    c: list[Union[RenamedA, RenamedB]]


@pytest.mark.parametrize("cls", [RenamedExternal, RenamedInternal, RenamedAdjacent])
def test_tagging_with_renamed_class_round_trip(fmt: Any, cls: Any) -> None:
    se, de = fmt
    obj = cls(RenamedB(10), RenamedA("foo"), [RenamedA("bar"), RenamedB(20)])
    assert de(cls, se(obj)) == obj


def test_tagging_with_renamed_class_optional() -> None:
    @serde(rename="A")
    class OptA:
        v: str

    @serde(rename="B")
    class OptB:
        v: int

    @serde
    class Foo:
        a: Optional[Union[OptA, OptB]]

    assert to_dict(Foo(OptB(1))) == {"a": {"B": {"v": 1}}}
    assert from_dict(Foo, {"a": {"B": {"v": 1}}}) == Foo(OptB(1))
    assert to_dict(Foo(None)) == {"a": None}
    assert from_dict(Foo, {"a": None}) == Foo(None)


def test_tagging_with_renamed_class_serialize_only() -> None:
    from serde import deserialize, serialize

    @deserialize
    @serialize(rename="SO")
    class SerOnly:
        v: int

    @serde
    class Other:
        v: str

    @serde
    class Foo:
        a: Union[SerOnly, Other]

    # `rename` from `@serialize` is also used by a plain `@deserialize`
    assert to_dict(Foo(SerOnly(1))) == {"a": {"SO": {"v": 1}}}
    assert from_dict(Foo, {"a": {"SO": {"v": 1}}}) == Foo(SerOnly(1))


def test_tagging_with_renamed_class_subclass() -> None:
    @serde(rename="P")
    class Parent:
        v: int

    @serde
    class Child(Parent):
        w: int = 0

    @serde
    class Foo:
        a: Union[Child, Parent]

    # A subclass with its own `@serde` doesn't inherit the parent's tag
    assert to_dict(Foo(Child(1, 2))) == {"a": {"Child": {"v": 1, "w": 2}}}
    assert to_dict(Foo(Parent(1))) == {"a": {"P": {"v": 1}}}
    assert from_dict(Foo, {"a": {"Child": {"v": 1, "w": 2}}}) == Foo(Child(1, 2))
    assert from_dict(Foo, {"a": {"P": {"v": 1}}}) == Foo(Parent(1))


@pytest.mark.parametrize("tag", ['a"b', "a\\b", "a'b", "a\nb"])
def test_tagging_with_renamed_class_special_characters(tag: str) -> None:
    @serde(rename=tag)
    class Special:
        v: int

    @serde
    class Other:
        v: str

    @serde
    class External:
        a: Union[Special, Other]

    @serde(tagging=InternalTagging("type"))
    class Internal:
        a: Union[Special, Other]

    @serde(tagging=AdjacentTagging("type", "content"))
    class Adjacent:
        a: Union[Special, Other]

    assert to_dict(External(Special(1))) == {"a": {tag: {"v": 1}}}
    assert from_dict(External, {"a": {tag: {"v": 1}}}) == External(Special(1))
    assert to_dict(Internal(Special(1))) == {"a": {"type": tag, "v": 1}}
    assert from_dict(Internal, {"a": {"type": tag, "v": 1}}) == Internal(Special(1))
    assert to_dict(Adjacent(Special(1))) == {"a": {"type": tag, "content": {"v": 1}}}
    assert from_dict(Adjacent, {"a": {"type": tag, "content": {"v": 1}}}) == Adjacent(Special(1))


@pytest.mark.parametrize("decorator", ["serde", "serialize", "deserialize"])
def test_rename_must_be_str(decorator: str) -> None:
    import serde as serde_module

    deco = getattr(serde_module, decorator)
    with pytest.raises(SerdeError, match="rename of Foo must be a str, got 123"):

        @deco(rename=123)
        class Foo:
            v: int


def test_untagged() -> None:
    from serde import Untagged

    @serde
    class Bar:
        v: int

    @serde
    class Baz:
        v: int

    @serde(tagging=Untagged)
    class Nested:
        v: Union[Bar, Baz]

    @serde(tagging=Untagged)
    class Foo:
        a: Union[Bar, Baz]
        b: Union[int, str]
        c: Union[dict[int, str], list[int]]
        d: Union[int, Nested]

    f = Foo(Bar(10), "foo", {10: "bar"}, Nested(Bar(100)))
    d = {"a": {"v": 10}, "b": "foo", "c": {10: "bar"}, "d": {"v": {"v": 100}}}
    assert to_dict(f) == d
    assert from_dict(Foo, d) == f

    @serde(tagging=Untagged)
    class FooUntagged:
        a: Union[Bar, Baz]

    f_untagged = FooUntagged(Baz(10))

    # Untagged can't differenciate the dataclass with similar fields
    with pytest.raises(AssertionError):
        assert to_dict(from_dict(FooUntagged, d)) == f_untagged  # type: ignore[comparison-overlap]

    # Untaggled can't differenciate dict and list.
    @serde
    class FooListDict:
        a: Union[list[int], dict[int, str]]

    f_listdict = FooListDict({10: "bar"})
    with pytest.raises(SerdeError):
        assert to_dict(from_dict(FooListDict, d)) == f_listdict  # type: ignore[comparison-overlap]


def test_newtype_and_untagged_union() -> None:
    """
    Regression test for
    https://github.com/yukinarit/pyserde/issues/292
    """
    from serde import Untagged

    OtherNewtypeThing = NewType("OtherNewtypeThing", str)

    @serde
    class SupposedlyUnrelated:
        name: OtherNewtypeThing

    @serde
    class Innerclass:
        inner_value: str = "SHOULD_NOT_APPEAR"

    @serde(tagging=Untagged)
    class MyDataclass:
        unrelateds: list[SupposedlyUnrelated]
        buggy_field: list[Union[str, Innerclass]]

    data = {"unrelateds": [], "buggy_field": [{"inner_value": "value"}, "something"]}
    actual = from_dict(MyDataclass, data)

    assert isinstance(actual.buggy_field[0], Innerclass)
    assert isinstance(actual.buggy_field[1], str)


def test_union_directly() -> None:
    @dataclass
    class Foo:
        v: int

    @dataclass
    class Bar:
        w: str

    bar = Bar("bar")

    # externally tagged
    s = to_json(bar, cls=Union[Foo, Bar])
    assert bar == from_json(Union[Foo, Bar], s)

    # internally tagged
    s = to_json(bar, cls=InternalTagging("type", Union[Foo, Bar]))
    assert bar == from_json(InternalTagging("type", Union[Foo, Bar]), s)

    # adjacently tagged
    s = to_json(bar, cls=AdjacentTagging("type", "content", Union[Foo, Bar]))
    assert bar == from_json(AdjacentTagging("type", "content", Union[Foo, Bar]), s)

    # untagged tagged
    s = to_json(bar, cls=Untagged(Union[Foo, Bar]))
    assert bar == from_json(Untagged(Union[Foo, Bar]), s)


def test_union_frozenset_with_prim() -> None:
    @serde
    @dataclass
    class Foo:
        a: Union[frozenset[int], int]

    assert to_dict(Foo(frozenset({1}))) == {"a": {1}}


def test_union_with_any() -> None:
    @dataclass
    class FooWithString:
        foo: str

    @dataclass
    class BarWithDict:
        bar: dict[str, Any]

    @serde(tagging=Untagged)
    @dataclass
    class Class:
        foobars: list[Union[FooWithString, BarWithDict]]

    c = Class([FooWithString("string"), BarWithDict({"key": "value"})])
    assert c == from_json(Class, to_json(c))


def test_union_with_different_ordering() -> None:

    @serde
    class Expr:
        expr: str

    @serde
    class Foo:
        a: Union[str, Expr]
        b: Union[Expr, str]
        c: Union[Expr, str]

    f = Foo("1", Expr("2"), "3")
    s = '{"a":"1","b":{"Expr":{"expr":"2"}},"c":"3"}'
    assert s == to_json(f)
    assert f == from_json(Foo, s)


def test_union_directly_with_different_ordering() -> None:
    @dataclass
    class Foo:
        v: int

    @dataclass
    class Bar:
        w: str

    bar = Bar("bar")
    for union in (Union[Foo, Bar], Union[Bar, Foo]):
        assert to_json(bar, cls=union) == '{"Bar":{"w":"bar"}}'
        assert from_json(union, '{"Bar":{"w":"bar"}}') == bar

    for typ in (list[Union[Foo, Bar]], list[Union[Bar, Foo]]):
        assert from_json(typ, '[{"Bar":{"w":"bar"}}]') == [bar]


def test_union_directly_with_same_named_classes() -> None:
    IntFoo = dataclasses.make_dataclass("Foo", [("v", int)])
    StrFoo = dataclasses.make_dataclass("Foo", [("v", str)])
    assert from_json(Union[IntFoo, int], '{"Foo":{"v":1}}') == IntFoo(1)
    assert type(from_json(Union[StrFoo, int], '{"Foo":{"v":"a"}}')) is StrFoo


def test_union_internal_tagging_for_non_dataclass() -> None:
    @serde
    class Bar:
        a: int

    @serde(tagging=InternalTagging("type"))
    class Foo:
        x: Union[list[int], Bar]

    f = Foo(Bar(1))
    assert f == from_json(Foo, to_json(f))

    f = Foo([10])
    assert f == from_json(Foo, to_json(f))


def test_union_internal_tagging_cache_conflict_different_case() -> None:
    @serde
    class Foo:
        v: int

    @serde
    class Bar:
        v: int

    union_upper = InternalTagging("TAG")(Union[Foo, Bar])
    deserialized_upper = Foo(1)
    serialized_upper = '{"v":1,"TAG":"Foo"}'
    assert from_json(union_upper, serialized_upper) == deserialized_upper
    assert to_json(deserialized_upper, union_upper) == serialized_upper

    union_lower = InternalTagging("tag")(Union[Foo, Bar])
    deserialized_lower = Foo(1)
    serialized_lower = '{"v":1,"tag":"Foo"}'
    assert from_json(union_lower, serialized_lower) == deserialized_lower
    assert to_json(deserialized_lower, union_lower) == serialized_lower


def test_untagged_union_with_literal() -> None:
    """
    Regression test for https://github.com/yukinarit/pyserde/issues/687

    Ensures Untagged unions containing Literal types work correctly:
    1. Valid data deserializes to the correct union variant
    2. Invalid/mismatched fields raise SerdeError (not silently match Literal)
    """

    @dataclass
    class Number:
        num: int

        def __post_init__(self) -> None:
            if self.num < 0:
                raise ValueError("num must be non-negative")

    @dataclass
    class All:
        all: Literal[True]

    @serde(tagging=Untagged)
    class Baz:
        num: Union[Number, All]

    # Valid case: positive number should deserialize to Number
    valid_json = '{"num": {"num": 10}}'
    result = from_json(Baz, valid_json)
    assert isinstance(result.num, Number)
    assert result.num.num == 10

    # Valid case: Literal[True] should deserialize to All
    all_json = '{"num": {"all": true}}'
    result_all = from_json(Baz, all_json)
    assert isinstance(result_all.num, All)
    assert result_all.num.all is True

    # Issue #687 case: mismatched field should raise SerdeError,
    # NOT silently fall through to All(all=True)
    bad_json = '{"num": {"bar": -1}}'
    with pytest.raises(SerdeError):
        from_json(Baz, bad_json)

    # __post_init__ validation error should be reported in SerdeError
    invalid_json = '{"num": {"num": -1}}'
    with pytest.raises(SerdeError) as exc_info:
        from_json(Baz, invalid_json)
    assert "num must be non-negative" in str(exc_info.value)

    # Literal[True] should not match when all is false
    all_false_json = '{"num": {"all": false}}'
    with pytest.raises(SerdeError):
        from_json(Baz, all_false_json)


def test_optional_value_in_list():
    """Test that Optional/Union with None in list values deserializes correctly."""

    @serde
    @dataclass
    class Inner:
        value: int = 10

    @serde
    @dataclass
    class Outer:
        items: list[Optional[Inner]]

    instance = Outer(items=[Inner(value=1), None, Inner(value=3)])
    assert from_dict(Outer, to_dict(instance)) == instance


def test_union_none_first_argument_order():
    """``Union[None, int]`` is the same type as ``Optional[int]`` but lists its
    arguments in the opposite order. Decorating an ``Optional`` field first used
    to poison a cache shared by both orderings, after which ``Union[None, int]``
    was mistaken for an optional and every value was serialized as ``null``."""

    @serde
    @dataclass
    class HasOptional:
        v: Optional[int]

    @serde
    @dataclass
    class NoneFirst:
        v: Union[None, int]

    assert to_dict(NoneFirst(7)) == {"v": 7}
    assert to_json(NoneFirst(7)) == '{"v":7}'
    assert from_dict(NoneFirst, {"v": 7}) == NoneFirst(7)
    assert from_json(NoneFirst, '{"v":7}') == NoneFirst(7)
    # None still round-trips, and the Optional class is unaffected.
    assert to_dict(NoneFirst(None)) == {"v": None}
    assert to_dict(HasOptional(7)) == {"v": 7}


def test_union_plain_class_members() -> None:
    # Union members that are plain classes (int, str, an Enum, a dataclass) are
    # checked with isinstance. Others (list[int], Optional) still use is_instance.
    # The order of the members must stay the same.
    import enum

    class Color(enum.Enum):
        RED = "red"

    @serde
    class Point:
        x: int

    @serde
    class Foo:
        bool_first: list[Union[bool, int]]
        int_first: list[Union[int, bool]]
        mixed: list[Union[list[int], int, str]]
        color: Union[Color, str]
        point: Union[Point, int]
        maybe: Optional[Union[int, str]]

    f = Foo([True, 1], [True, 1], [[1, 2], 3, "s"], Color.RED, Point(1), None)
    d = to_dict(f)
    assert d == {
        "bool_first": [True, 1],
        "int_first": [True, 1],
        "mixed": [[1, 2], 3, "s"],
        "color": "red",
        "point": {"Point": {"x": 1}},
        "maybe": None,
    }
    # (The Point member is left out: to_tuple serializes a dataclass in a Union as
    # a tagged dict, which is a separate issue.)
    assert to_tuple(f)[:4] == ([True, 1], [True, 1], [[1, 2], 3, "s"], "red")
    assert from_dict(Foo, d) == f
    assert from_json(Foo, to_json(f)) == f

    # A value of no member type is still an error. Set it after __init__, because
    # beartype checks the arguments of __init__ (on newer Python versions, also the
    # items of a list).
    bad = Foo([True], [], [], Color.RED, Point(1), None)
    bad.bool_first = [1.5]  # type: ignore[list-item]
    with pytest.raises(SerdeError, match=r"Can not serialize 1\.5 of type float"):
        to_dict(bad)

    # The top-level path with a Union type.
    import json

    assert to_dict([1, "a"], c=list[Union[int, str]]) == [1, "a"]
    assert json.loads(to_json(Point(2), cls=Union[Point, int])) == {"Point": {"x": 2}}


def test_union_deserialize_plain_members() -> None:
    # A primitive Union member that is used as is (int, str, bool, float) is checked
    # with isinstance only. The order of the members, the other members and the
    # error message must not change.
    import enum

    class Color(enum.Enum):
        RED = "red"

    @serde
    class Point:
        x: int

    @serde
    class Foo:
        ids: list[Union[int, str]]
        bool_first: Union[bool, int]
        int_first: Union[int, bool]
        number: Union[float, str]
        color: Union[Color, str]
        point: Union[Point, int]
        maybe: Optional[Union[int, str]]

    d = {
        "ids": [1, "a", 2],
        "bool_first": True,
        "int_first": True,
        "number": 1.5,
        "color": "red",
        "point": {"Point": {"x": 1}},
        "maybe": None,
    }
    f = Foo([1, "a", 2], True, True, 1.5, Color.RED, Point(1), None)
    assert from_dict(Foo, d) == f
    assert from_json(Foo, to_json(f)) == f
    assert from_tuple(Foo, to_tuple(Foo([1], 1, 1, "s", "blue", 2, "x"))) == Foo(
        [1], 1, 1, "s", "blue", 2, "x"
    )

    # Top-level types.
    assert from_json(list[Union[int, str]], '[1, "a"]') == [1, "a"]

    # A value of no member type: the error lists every member, as before.
    with pytest.raises(SerdeError) as e:
        from_dict(Foo, {**d, "number": [1]})
    assert str(e.value) == (
        "Can not deserialize [1] of type list into Union[float, str], at Foo.number\n"
        "Reasons:\n"
        " Failed to deserialize into float: Not a type of float\n"
        " Failed to deserialize into str: Not a type of str"
    )


def test_union_of_plain_types_serialize() -> None:
    # A value of a Union of int, str, float, bool and None is used as is when its class
    # is a member. Other values still go through the union function.
    import enum
    from collections import deque

    class IntColor(enum.IntEnum):
        RED = 1

    @serde(type_check=disabled)
    class Foo:
        ids: list[Union[int, str]]
        tags: set[Union[int, str]]
        queue: deque[Union[int, str]]
        nums: tuple[Union[int, float], ...]
        settings: dict[str, Union[str, bool, int]]
        value: Union[int, str]
        maybe: Union[int, str, None]

    f = Foo([1, "a"], {2, "b"}, deque([3, "c"]), (4, 1.5), {"x": True, "y": 5}, "v", None)
    d = to_dict(f)
    assert d == {
        "ids": [1, "a"],
        "tags": {2, "b"},
        "queue": [3, "c"],
        "nums": (4, 1.5),
        "settings": {"x": True, "y": 5},
        "value": "v",
        "maybe": None,
    }
    # New containers, of the same types as before.
    assert d["ids"] is not f.ids and d["settings"] is not f.settings
    assert type(d["tags"]) is set and type(d["queue"]) is list
    assert sorted(to_dict(f, convert_sets=True)["tags"], key=str) == [2, "b"]
    assert to_tuple(f) == ([1, "a"], {2, "b"}, [3, "c"], (4, 1.5), {"x": True, "y": 5}, "v", None)

    # A subclass of a member, such as bool for int or an IntEnum, goes through the union
    # function, as before.
    f = Foo([True, IntColor.RED], set(), deque(), (), {"x": IntColor.RED}, True, IntColor.RED)
    d = to_dict(f)
    assert d["ids"] == [True, IntColor.RED] and d["ids"][1] is IntColor.RED
    assert d["settings"]["x"] is IntColor.RED
    assert d["value"] is True and d["maybe"] is IntColor.RED

    # A value of no member type is still an error, in a container and in a field.
    for bad in (
        Foo([1.5], set(), deque(), (), {}, 1, None),  # type: ignore[list-item]
        Foo([], set(), deque(), (), {"x": 1.5}, 1, None),  # type: ignore[dict-item]
        Foo([], set(), deque(), (), {}, 1.5, None),  # type: ignore[arg-type]
    ):
        with pytest.raises(SerdeError, match=r"Can not serialize 1\.5 of type float"):
            to_dict(bad)


def test_union_of_plain_types_with_global_class_serializer() -> None:
    # A global class serializer for a member type is still used.
    from plum import dispatch

    from serde import ClassSerializer, add_serializer
    from serde.core import GLOBAL_CLASS_SERIALIZER

    class IntSerializer(ClassSerializer):
        @dispatch
        def serialize(self, value: int) -> str:
            return f"int:{value}"

    snapshot = list(GLOBAL_CLASS_SERIALIZER)
    add_serializer(IntSerializer())
    try:

        @serde
        class Foo:
            ids: list[Union[int, str]]
            settings: dict[str, Union[int, str]]
            value: Union[int, str]

        assert to_dict(Foo([1, "a"], {"x": 2}, 3)) == {
            "ids": ["int:1", "a"],
            "settings": {"x": "int:2"},
            "value": "int:3",
        }
    finally:
        GLOBAL_CLASS_SERIALIZER[:] = snapshot


def test_union_of_plain_types_deserialize() -> None:
    # A value of a Union of int, str and bool is used as is when its class is a member.
    # Other values still go through the union function.
    import enum

    class IntColor(enum.IntEnum):
        RED = 1

    @serde(type_check=disabled)
    class Foo:
        ids: list[Union[int, str]]
        settings: dict[str, Union[str, bool, int]]
        value: Union[int, str]

    d = {"ids": [1, "a"], "settings": {"x": True, "y": 5}, "value": "v"}
    assert from_dict(Foo, d) == Foo([1, "a"], {"x": True, "y": 5}, "v")
    assert from_tuple(Foo, tuple(d.values())) == Foo([1, "a"], {"x": True, "y": 5}, "v")

    # A subclass of a member goes through the union function, as before.
    foo = from_dict(Foo, {"ids": [True, IntColor.RED], "settings": {}, "value": IntColor.RED})
    assert foo.ids == [True, IntColor.RED] and foo.value is IntColor.RED

    # A value of no member type is an error with the same message, in a container and
    # in a field.
    for key, value in [("ids", [1.5]), ("value", 1.5)]:
        with pytest.raises(SerdeError) as e:
            from_dict(Foo, {**d, key: value})
        assert str(e.value) == (
            f"Can not deserialize 1.5 of type float into Union[int, str], at Foo.{key}\n"
            "Reasons:\n"
            " Failed to deserialize into int: Not a type of int\n"
            " Failed to deserialize into str: Not a type of str"
        )


def test_union_of_plain_types_deserialize_with_global_class_deserializer() -> None:
    # A global class deserializer for a member type is still used.
    from plum import dispatch

    from serde import ClassDeserializer, add_deserializer
    from serde.core import GLOBAL_CLASS_DESERIALIZER

    class IntDeserializer(ClassDeserializer):
        @dispatch
        def deserialize(self, cls: type[int], value: Any) -> int:
            return int(value) * 10

    snapshot = list(GLOBAL_CLASS_DESERIALIZER)
    add_deserializer(IntDeserializer())
    try:

        @serde(type_check=disabled)
        class Foo:
            ids: list[Union[int, str]]
            value: Union[int, str]

        assert from_dict(Foo, {"ids": [1, "a"], "value": 2}) == Foo([10, "a"], 20)
    finally:
        GLOBAL_CLASS_DESERIALIZER[:] = snapshot


@pytest.mark.parametrize("se,de", formats_except(format_toml))
def test_union_with_none_in_containers(se: Any, de: Any) -> None:
    # None inside a container of a Union of plain types and None. The union code checks
    # `NoneType` for these members, which a Union in a field doesn't need. TOML can't
    # store None, so it is left out.
    @serde
    class Foo:
        ids: list[Union[int, str, None]]
        settings: dict[str, Union[int, str, None]]
        pair: tuple[Union[int, None], ...]
        maybe: Optional[list[Union[int, str, None]]] = None

    f = Foo([1, None, "a"], {"x": None, "y": 2, "z": "s"}, (None, 3), [None])
    assert de(Foo, se(f)) == f
    assert de(Foo, se(Foo([None], {}, (), None))) == Foo([None], {}, (), None)

    assert to_dict(f) == {
        "ids": [1, None, "a"],
        "settings": {"x": None, "y": 2, "z": "s"},
        "pair": (None, 3),
        "maybe": [None],
    }
    assert from_dict(list[Union[int, str, None]], [1, None, "a"]) == [1, None, "a"]


def test_union_with_none_in_containers_wrong_value() -> None:
    # type_check=disabled, so that the constructor accepts the wrong value and the
    # error comes from to_dict.
    @serde(type_check=disabled)
    class Foo:
        ids: list[Union[int, str, None]]

    with pytest.raises(SerdeError, match=r"Can not serialize 1\.5 of type float"):
        to_dict(Foo([None, 1.5]))  # type: ignore[list-item]

    @serde
    class Bar:
        ids: list[Union[int, str, None]]

    with pytest.raises(SerdeError, match=r"Can not deserialize 1\.5 of type float"):
        from_dict(Bar, {"ids": [None, 1.5]})


@serde
class WithSet:
    s: set[int]
    o: Optional[int] = None


@serde
class WithDate:
    d: datetime.date


@pytest.mark.parametrize("se,de", formats_except(format_toml))
@pytest.mark.parametrize(
    "typ",
    [
        Union[WithSet, WithDate],
        InternalTagging("type", Union[WithSet, WithDate]),
        AdjacentTagging("type", "content", Union[WithSet, WithDate]),
        Untagged(Union[WithSet, WithDate]),
    ],
)
def test_union_directly_with_set(se: Any, de: Any, typ: Any) -> None:
    # The formats convert sets to lists. A top-level Union has to do the same.
    assert de(typ, se(WithSet({1, 2}, 3), typ)) == WithSet({1, 2}, 3)
    assert de(typ, se(WithDate(datetime.date(2020, 1, 2)), typ)) == WithDate(
        datetime.date(2020, 1, 2)
    )


@pytest.mark.parametrize("se,de", all_formats)
def test_union_directly_with_skip_none(se: Any, de: Any) -> None:
    # TOML can't store None, so to_toml fails if skip_none is lost.
    typ = Union[WithSet, WithDate]
    assert de(typ, se(WithSet({1}), typ, skip_none=True)) == WithSet({1})


def test_union_directly_options() -> None:
    typ: Any = Union[WithSet, WithDate, set[int]]

    for se in (to_dict, to_tuple):
        assert se(WithSet({1}), typ) == {"WithSet": {"s": {1}, "o": None}}
        assert se(WithSet({1}), typ, convert_sets=True) == {"WithSet": {"s": [1], "o": None}}
        assert se(WithSet({1}), typ, skip_none=True) == {"WithSet": {"s": {1}}}
        assert se({1}, typ) == {1}
        assert se({1}, typ, convert_sets=True) == [1]

    # The default of the class is used, like without a Union.
    @serde(convert_sets_default=True)
    class Converted:
        s: set[int]

    typ = Union[Converted, WithDate]
    assert to_dict(Converted({1}), typ) == {"Converted": {"s": [1]}}
    assert to_dict(Converted({1}), typ, convert_sets=False) == {"Converted": {"s": {1}}}
