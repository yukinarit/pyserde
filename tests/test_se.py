import enum
import pickle
from collections import Counter, deque
from collections.abc import Callable, Sequence, MutableSequence
from datetime import datetime
from typing import Annotated, Any, Literal, Optional
from typing_extensions import TypeAliasType

import msgpack
import pytest

from serde import asdict, astuple, serde, serialize, to_dict, to_tuple
from serde.json import to_json
from serde.msgpack import from_msgpack, to_msgpack
from serde.pickle import from_pickle, to_pickle
from serde.se import SeField, Renderer
from serde.core import TO_ITER

from . import data
from .data import (
    Bool,
    Float,
    Int,
    NestedInt,
    NestedPri,
    NestedPriDict,
    NestedPriList,
    NestedPriTuple,
    Pri,
    PriDict,
    PriList,
    PriOpt,
    PriTuple,
    Str,
)


def test_asdict() -> None:
    p = Pri(10, "foo", 100.0, True)
    assert {"b": True, "f": 100.0, "i": 10, "s": "foo"} == to_dict(p)
    assert {"b": True, "f": 100.0, "i": 10, "s": "foo"} == asdict(p)


def test_astuple() -> None:
    assert data.PRI_TUPLE == to_tuple(data.PRI)
    assert data.PRI_TUPLE == astuple(data.PRI)
    assert data.PRILIST == to_tuple(PriList(*data.PRILIST))
    assert data.PRILIST == astuple(PriList(*data.PRILIST))
    assert data.NESTED_PRILIST_TUPLE == to_tuple(NestedPriList(*data.NESTED_PRILIST))
    assert data.NESTED_PRILIST_TUPLE == astuple(NestedPriList(*data.NESTED_PRILIST))


def test_se_func_iter() -> None:
    # Primitives
    assert (10,) == to_tuple(Int(10))
    assert (10.0,) == to_tuple(Float(10.0))
    assert ("10",) == to_tuple(Str("10"))
    assert (False,) == to_tuple(Bool(False))

    assert (10, "10", 10.0, False) == to_tuple(Pri(10, "10", 10.0, False))
    assert ((10,),) == to_tuple(NestedInt(Int(10)))
    assert ((10,), ("10",), (10.0,), (True,)) == to_tuple(
        NestedPri(Int(10), Str("10"), Float(10.0), Bool(True))
    )

    # List
    assert ([10], ["10"], [10.0], [False]) == to_tuple(PriList([10], ["10"], [10.0], [False]))
    assert ([(10,)], [("10",)], [(10.0,)], [(False,)]) == to_tuple(
        NestedPriList([Int(10)], [Str("10")], [Float(10.0)], [Bool(False)])
    )

    # Dict
    assert ({"i": 10}, {"s": "10"}, {"f": 10.0}, {"b": False}) == to_tuple(
        PriDict({"i": 10}, {"s": "10"}, {"f": 10.0}, {"b": False})
    )
    assert ({"i": 10}, {"s": "10"}, {"f": 10.0}, {"b": False}) == to_tuple(
        PriDict({"i": 10}, {"s": "10"}, {"f": 10.0}, {"b": False})
    )
    assert ({("i",): (10,)}, {("i",): ("10",)}, {("i",): (10.0,)}, {("i",): (True,)}) == to_tuple(
        NestedPriDict(
            {Str("i"): Int(10)},  # pyright: ignore[reportUnhashable]
            {Str("i"): Str("10")},  # pyright: ignore[reportUnhashable]
            {Str("i"): Float(10.0)},  # pyright: ignore[reportUnhashable]
            {Str("i"): Bool(True)},  # pyright: ignore[reportUnhashable]
        )
    )

    # tuple
    exp = (
        (10, 10, 10),
        ("10", "10", "10", "10"),
        (10.0, 10.0, 10.0, 10.0, 10.0),
        (False, False, False, False, False, False),
    )
    act = to_tuple(
        PriTuple(
            (10, 10, 10),
            ("10", "10", "10", "10"),
            (10.0, 10.0, 10.0, 10.0, 10.0),
            (False, False, False, False, False, False),
        )
    )
    assert exp == act

    exp = (
        ((10,), (10,), (10,)),
        (("10",), ("10",), ("10",), ("10",)),
        ((10.0,), (10.0,), (10.0,), (10.0,), (10.0,)),
        ((False,), (False,), (False,), (False,), (False,), (False,)),
    )  # type: ignore
    act = to_tuple(
        NestedPriTuple(
            (Int(10), Int(10), Int(10)),
            (Str("10"), Str("10"), Str("10"), Str("10")),
            (Float(10.0), Float(10.0), Float(10.0), Float(10.0), Float(10.0)),
            (Bool(False), Bool(False), Bool(False), Bool(False), Bool(False), Bool(False)),
        )
    )
    assert exp == act

    # Optional
    assert (10, "10", 10.0, False) == to_tuple(PriOpt(10, "10", 10.0, False))


def test_convert_sets_option() -> None:
    @serialize
    class A:
        v: set[str]

    a = A({"a", "b"})

    a_json = to_json(a)
    # sets are unordered so the list order is not stable
    assert a_json == '{"v":["a","b"]}' or a_json == '{"v":["b","a"]}'

    a_msgpack = to_msgpack(a)
    # sets are unordered so the list order is not stable
    assert a_msgpack == b"\x81\xa1v\x92\xa1a\xa1b" or a_msgpack == b"\x81\xa1v\x92\xa1b\xa1a"

    a_dict = to_dict(a, convert_sets=True)
    # sets are unordered so the list order is not stable
    assert a_dict == {"v": ["a", "b"]} or a_dict == {"v": ["b", "a"]}

    assert {"v": {"a", "b"}} == to_dict(a, convert_sets=False)


@serde
class FastPath:
    s: set[int]
    o: Optional[int] = None
    dt: datetime = datetime(2020, 1, 1)


@serde
class FastPathSub(FastPath):
    x: int = 5


DT = datetime(2020, 1, 1)
DT_STR = "2020-01-01T00:00:00"


# to_dict and to_tuple call the generated function of a pyserde object directly, with
# reuse_instances, convert_sets and skip_none as positional arguments. Each option and
# each mix of them must reach the generated code in the right place.
@pytest.mark.parametrize(
    "kwargs,expected",
    [
        ({}, {"s": {1}, "o": None, "dt": DT}),
        ({"convert_sets": True}, {"s": [1], "o": None, "dt": DT}),
        ({"convert_sets": False}, {"s": {1}, "o": None, "dt": DT}),
        ({"skip_none": True}, {"s": {1}, "dt": DT}),
        ({"reuse_instances": False}, {"s": {1}, "o": None, "dt": DT_STR}),
        ({"reuse_instances": True}, {"s": {1}, "o": None, "dt": DT}),
        ({"convert_sets": True, "skip_none": True}, {"s": [1], "dt": DT}),
        ({"convert_sets": True, "reuse_instances": False}, {"s": [1], "o": None, "dt": DT_STR}),
        ({"skip_none": True, "reuse_instances": False}, {"s": {1}, "dt": DT_STR}),
        (
            {"convert_sets": True, "skip_none": True, "reuse_instances": False},
            {"s": [1], "dt": DT_STR},
        ),
    ],
)
def test_to_dict_fast_path_options(kwargs: dict[str, Any], expected: dict[str, Any]) -> None:
    assert to_dict(FastPath({1}), **kwargs) == expected
    assert to_dict(FastPathSub({1}), **kwargs) == {**expected, "x": 5}
    # A nested pyserde object gets the same options.
    assert to_dict([FastPath({1})], **kwargs) == [expected]


# skip_none does not change a tuple: every field keeps its position.
@pytest.mark.parametrize(
    "kwargs,expected",
    [
        ({}, ({1}, None, DT)),
        ({"convert_sets": True}, ([1], None, DT)),
        ({"skip_none": True}, ({1}, None, DT)),
        ({"reuse_instances": False}, ({1}, None, DT_STR)),
        ({"convert_sets": True, "reuse_instances": False}, ([1], None, DT_STR)),
        ({"convert_sets": True, "skip_none": True, "reuse_instances": False}, ([1], None, DT_STR)),
    ],
)
def test_to_tuple_fast_path_options(kwargs: dict[str, Any], expected: tuple[Any, ...]) -> None:
    assert to_tuple(FastPath({1}), **kwargs) == expected
    assert to_tuple(FastPathSub({1}), **kwargs) == (*expected, 5)
    assert to_tuple([FastPath({1})], **kwargs) == [expected]


@serialize
class Foo:
    val: int


kwargs = "reuse_instances=reuse_instances, convert_sets=convert_sets, skip_none=skip_none"


def test_render_primitives() -> None:
    rendered = Renderer(TO_ITER).render(SeField(int, "i"))
    assert rendered == 'coerce_object("None", "i", int, i)'


@pytest.mark.parametrize("typ", [int, list[int], dict[str, int]])
@pytest.mark.parametrize("metadata", ["metadata", {"description": "value"}])
def test_render_annotated_backport_alias(typ: Any, metadata: Any) -> None:
    # Test code generation directly: Beartype 0.22 cannot validate the distinct
    # typing_extensions.TypeAliasType implementation on Python 3.12 and 3.13.
    alias_type: Any = TypeAliasType
    annotated_type: Any = Annotated
    annotated = alias_type("AnnotatedValue", annotated_type[typ, metadata])
    alias = alias_type("Alias", annotated)
    field = SeField(alias, "value")
    renderer = Renderer(TO_ITER)

    assert renderer.render(field) == renderer.render(SeField(typ, "value"))
    assert field.type is alias
    assert annotated.__value__.__metadata__[0] is metadata


def test_render_list() -> None:

    rendered = Renderer(TO_ITER).render(SeField(list[int], "l"))
    assert rendered == '[coerce_object("None", "v", int, v) for v in l]'

    rendered = Renderer(TO_ITER).render(SeField(list[Foo], "foo"))
    assert rendered == f"[v.__serde__.funcs['to_iter'](v, {kwargs}) for v in foo]"

    rendered = Renderer(TO_ITER).render(SeField(Sequence[int], "l"))
    assert rendered == '[coerce_object("None", "v", int, v) for v in l]'

    rendered = Renderer(TO_ITER).render(SeField(Sequence, "l"))
    assert rendered == "list(l)"

    rendered = Renderer(TO_ITER).render(SeField(MutableSequence[int], "l"))
    assert rendered == '[coerce_object("None", "v", int, v) for v in l]'

    rendered = Renderer(TO_ITER).render(SeField(MutableSequence, "l"))
    assert rendered == "list(l)"


def test_render_dict() -> None:
    rendered = Renderer(TO_ITER).render(SeField(dict[str, Foo], "foo"))
    rendered_key = 'coerce_object("None", "k", str, k)'
    rendered_val = f"v.__serde__.funcs['to_iter'](v, {kwargs})"
    assert rendered == f"{{{rendered_key}: {rendered_val} for k, v in foo.items()}}"

    rendered = Renderer(TO_ITER).render(SeField(dict[Foo, Foo], "foo"))
    rendered_key = f"k.__serde__.funcs['to_iter'](k, {kwargs})"
    rendered_val = f"v.__serde__.funcs['to_iter'](v, {kwargs})"
    assert rendered == f"{{{rendered_key}: {rendered_val} for k, v in foo.items()}}"


def test_render_tuple() -> None:
    rendered = Renderer(TO_ITER).render(SeField(tuple[str, Foo, int], "foo"))
    rendered_str = 'coerce_object("None", "foo[0]", str, foo[0])'
    rendered_foo = f"foo[1].__serde__.funcs['to_iter'](foo[1], {kwargs})"
    rendered_int = 'coerce_object("None", "foo[2]", int, foo[2])'
    assert rendered == f"({rendered_str}, {rendered_foo}, {rendered_int},)"


def test_render_dataclass() -> None:
    rendered = Renderer(TO_ITER).render(SeField(Foo, "foo"))
    rendered_foo = f"foo.__serde__.funcs['to_iter'](foo, {kwargs})"
    assert rendered_foo == rendered


def test_to_json_bare_enum_and_enum_dict_key() -> None:
    class E(enum.Enum):
        FOO = "foo"

    assert to_json(E.FOO) == '"foo"'
    assert to_json([E.FOO]) == '["foo"]'
    assert to_json({E.FOO: "x"}) == '{"foo":"x"}'


def test_to_dict_error_in_generated_function() -> None:
    # An error in the generated function of a pyserde object is raised as SerdeError
    # by to_dict, to_tuple and to_obj, also when it is called on the fast path.
    from serde import SerdeError, field
    from serde.se import to_obj

    def fail(v: Any) -> Any:
        raise ValueError("bad value")

    @serde
    class Foo:
        a: int = field(serializer=fail)

    for f in (
        lambda: to_dict(Foo(1)),
        lambda: to_tuple(Foo(1)),
        lambda: to_obj(Foo(1), named=True),
        lambda: to_dict([Foo(1)]),
    ):
        with pytest.raises(SerdeError, match="bad value"):
            f()


def test_render_container_of_plain_values() -> None:
    # A container whose values are used as is is copied with list(), set(), tuple() or
    # dict(), not with a comprehension.
    renderer = Renderer(TO_ITER, suppress_coerce=True)

    def render(typ: Any) -> str:
        return renderer.render(SeField(typ, "x"))

    assert render(list[int]) == "list(x)"
    assert render(Sequence[str]) == "list(x)"
    assert render(set[int]) == "list(x) if convert_sets else set(x)"
    assert render(deque[str]) == "list(x)"
    assert render(tuple[int, ...]) == "tuple(x)"
    assert render(dict[str, int]) == "dict(x)"
    assert render(Counter[str]) == "dict(x)"
    assert render(list[Literal["a", "b"]]) == "list(x)"

    # Values that need code keep the comprehension.
    assert render(list[Foo]) == f"[v.__serde__.funcs['to_iter'](v, {kwargs}) for v in x]"
    assert render(dict[str, list[int]]) == "{k: list(v) for k, v in x.items()}"

    # The coerce type check converts each value.
    rendered = Renderer(TO_ITER).render(SeField(list[int], "x"))
    assert rendered == '[coerce_object("None", "v", int, v) for v in x]'


def test_container_of_plain_values_is_copied() -> None:
    @serde
    class Foo:
        a: list[int]
        b: set[int]
        c: frozenset[int]
        d: deque[str]
        e: tuple[int, ...]
        f: dict[str, int]
        g: Counter[str]

    foo = Foo([1, 2], {3}, frozenset({4}), deque(["x"]), (5, 6), {"k": 7}, Counter("aab"))
    d = to_dict(foo)
    assert d == {
        "a": [1, 2],
        "b": {3},
        "c": {4},
        "d": ["x"],
        "e": (5, 6),
        "f": {"k": 7},
        "g": {"a": 2, "b": 1},
    }
    assert type(d["c"]) is frozenset
    assert type(d["d"]) is list
    assert type(d["g"]) is dict
    # Not "c": frozenset(x) is x for a frozenset, which can't change.
    for name in ("a", "b", "d", "f", "g"):
        assert d[name] is not getattr(foo, name)

    d = to_dict(foo, convert_sets=True)
    assert d["b"] == [3] and d["c"] == [4]

    assert to_tuple(foo) == ([1, 2], {3}, {4}, ["x"], (5, 6), {"k": 7}, {"a": 2, "b": 1})


@pytest.mark.parametrize(
    "to_bytes,from_bytes,loads",
    [(to_pickle, from_pickle, pickle.loads), (to_msgpack, from_msgpack, msgpack.unpackb)],
)
def test_skip_none_in_binary_formats(
    to_bytes: Callable[..., bytes],
    from_bytes: Callable[..., Any],
    loads: Callable[[bytes], Any],
) -> None:
    @serde
    class Foo:
        a: int
        b: Optional[int] = None

    assert loads(to_bytes(Foo(1), skip_none=True)) == {"a": 1}
    assert loads(to_bytes([Foo(1)], skip_none=True)) == [{"a": 1}]
    assert loads(to_bytes(Foo(1))) == {"a": 1, "b": None}
    # the default fills in the field that was left out
    assert from_bytes(Foo, to_bytes(Foo(1), skip_none=True)) == Foo(1)


def test_skip_none_keeps_tuple_positions() -> None:
    @serde
    class Foo:
        a: int
        b: Optional[int] = None

    data = to_msgpack(Foo(1), named=False, skip_none=True)
    assert msgpack.unpackb(data) == [1, None]


def test_set_of_frozensets() -> None:
    # A frozenset in a set stays a frozenset when sets aren't converted to lists.
    import enum

    from serde import from_dict

    class K(enum.Enum):
        A = "a"
        B = "b"

    @serde
    class Foo:
        ints: set[frozenset[int]]
        enums: set[frozenset[K]]
        nested: frozenset[frozenset[str]]

    foo = Foo(
        {frozenset({1, 2}), frozenset()},
        {frozenset({K.A, K.B})},
        frozenset({frozenset({"x"})}),
    )
    d = to_dict(foo)
    assert d == {
        "ints": {frozenset({1, 2}), frozenset()},
        "enums": {frozenset({"a", "b"})},
        "nested": frozenset({frozenset({"x"})}),
    }
    assert type(d["nested"]) is frozenset
    assert to_tuple(foo) == tuple(d.values())
    assert from_dict(Foo, d) == foo

    d = to_dict(foo, convert_sets=True)
    assert sorted(map(sorted, d["ints"])) == [[], [1, 2]]
    assert [sorted(e) for e in d["enums"]] == [["a", "b"]]
    assert d["nested"] == [["x"]]
    assert from_dict(Foo, d) == foo

    # A frozenset key of a dict, which convert_sets can't make a list.
    @serde
    class Keys:
        d: dict[frozenset[int], int]

    keys = Keys({frozenset({1}): 1})
    assert to_dict(keys) == {"d": {frozenset({1}): 1}}
    assert from_dict(Keys, to_dict(keys)) == keys


def test_enum_value_inline() -> None:
    # The value of a member of the field's Enum class is read inline. Other values go
    # through enum_value, as before.
    from serde import SerdeError, disabled
    from serde.compat import is_enum

    class Status(enum.Enum):
        PENDING = "pending"
        SHIPPED = "shipped"

    class Nested(enum.Enum):
        A = Status.PENDING

    class Code(enum.IntEnum):
        OK = 200

    class NestedInt(enum.Enum):
        A = Code.OK

    class Perm(enum.Flag):
        R = 1
        W = 2

    # is_enum is cached, and the cache finds an earlier call with an equal value that
    # is not an int: after this call, is_enum(Code.OK) returns False. The nested
    # IntEnum value must still be found.
    assert not is_enum(200.0)  # type: ignore[arg-type]  # pyright: ignore[reportArgumentType]
    assert not is_enum(Code.OK)  # type: ignore[arg-type]  # pyright: ignore[reportArgumentType]

    @serde(type_check=disabled)
    class Foo:
        status: Status
        statuses: list[Status]
        by_status: dict[Status, int]
        nested: Nested
        nested_int: NestedInt
        code: Code
        perm: Perm

    foo = Foo(
        Status.SHIPPED,
        [Status.PENDING],
        {Status.SHIPPED: 1},
        Nested.A,
        NestedInt.A,
        Code.OK,
        Perm.R | Perm.W,
    )
    expected = {
        "status": "shipped",
        "statuses": ["pending"],
        "by_status": {"shipped": 1},
        "nested": "pending",
        "nested_int": 200,
        "code": 200,
        "perm": 3,
    }
    assert to_dict(foo) == expected
    assert to_tuple(foo) == tuple(expected.values())
    # Code.OK == 200, so check the type too.
    assert type(to_dict(foo)["nested_int"]) is int
    assert type(to_dict(foo)["code"]) is int

    # A value that is not a member is converted by the Enum class, as before.
    foo = Foo("pending", ["shipped"], {}, Nested.A, NestedInt.A, 200, 1)  # type: ignore[arg-type]
    d = to_dict(foo)
    assert d["status"] == "pending" and d["statuses"] == ["shipped"]
    assert d["code"] == 200 and d["perm"] == 1
    with pytest.raises(SerdeError):
        to_dict(Foo("bad", [], {}, Nested.A, NestedInt.A, Code.OK, Perm.R))  # type: ignore[arg-type]
