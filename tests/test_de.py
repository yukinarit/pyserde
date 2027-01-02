import datetime

import pytest
from collections.abc import Sequence, MutableSequence
from decimal import Decimal
from typing import Annotated, Any, Union, Optional
from typing_extensions import TypeAliasType
from serde import serde, SerdeError, field
from serde.json import from_json
from serde.de import deserialize, from_obj, from_dict, Renderer, DeField
from .common import all_formats, format_toml, format_tuple


def test_from_obj() -> None:
    # Primitive
    assert 10 == from_obj(int, 10, False, False)

    # Union
    assert "a" == from_obj(Union[int, str], "a", False, False)  # type: ignore

    # tuple
    assert ("a", "b") == from_obj(tuple[str, str], ("a", "b"), False, False)

    # pyserde converts to the specified type
    assert 10 == from_obj(int, "10", False, False)

    # pyserde can converts for container types e.g. tuple, List etc.
    assert (1, 2) == from_obj(tuple[int, int], ("1", "2"), False, False)

    # Decimal
    dec = from_obj(list[Decimal], ("0.1", 0.1), False, False)
    assert isinstance(dec[0], Decimal) and dec[0] == Decimal("0.1")
    assert isinstance(dec[1], Decimal) and dec[1] == Decimal(0.1)


def test_from_obj_dict() -> None:
    import collections
    from typing import Dict, DefaultDict

    # Bare dict is returned as-is. Use ``typing.Dict`` so ``from_obj`` does not
    # short-circuit on the ``type(o) is c`` early return and actually reaches the
    # dict handling.
    assert {"a": 1, "b": 2} == from_obj(Dict, {"a": 1, "b": 2}, False, False)

    # Regular dict coerces both keys and values to the declared types.
    assert {1: "a", 2: "b"} == from_obj(dict[int, str], {"1": "a", "2": "b"}, False, False)
    assert {"a": 1} == from_obj(dict[str, int], {"a": "1"}, False, False)

    # DefaultDict yields a collections.defaultdict with coerced keys/values.
    dd = from_obj(DefaultDict[int, str], {"1": "a"}, False, False)
    assert isinstance(dd, collections.defaultdict)
    assert dd == {1: "a"}


kwargs = (
    "maybe_generic=maybe_generic, maybe_generic_type_vars=maybe_generic_type_vars, "
    "variable_type_args=None, reuse_instances=reuse_instances, "
    "deserialize_numbers=deserialize_numbers"
)


def seq_guard(data: str, target: str) -> str:
    """The sequence guard rendered for a container: a plain list is used as is,
    any other input goes through _sequence()."""
    return f"({data} if {data}.__class__ is list else _sequence({data}, {target!r}))"


def test_deserialize_numbers_option() -> None:
    def coerce_numbers(val: Union[str, int]) -> float:
        if isinstance(val, bool):
            raise SerdeError("bool not allowed")
        return float(val)

    @serde
    class Foo:
        value: float
        values: list[float]

    foo = from_dict(
        Foo,
        {"value": "1.0", "values": ["1", 2]},
        deserialize_numbers=coerce_numbers,
    )
    assert foo.value == 1.0
    assert foo.values == [1.0, 2.0]

    with pytest.raises(SerdeError):
        from_dict(
            Foo,
            {"value": True, "values": []},
            deserialize_numbers=coerce_numbers,
        )


def test_render_primitives() -> None:

    rendered = Renderer("foo").render(DeField(int, "i", datavar="data"))
    assert rendered == 'coerce_object("None", "i", int, data["i"])'

    rendered = Renderer("foo").render(DeField(int, "int_field", datavar="data", case="camelcase"))
    assert rendered == 'coerce_object("None", "int_field", int, data["intField"])'

    rendered = Renderer("foo").render(DeField(int, "i", datavar="data", index=1, iterbased=True))
    assert rendered == 'coerce_object("None", "i", int, data[1])'


@pytest.mark.parametrize("typ", [int, list[int], dict[str, int]])
@pytest.mark.parametrize("metadata", ["metadata", {"description": "value"}])
def test_render_annotated_backport_alias(typ: Any, metadata: Any) -> None:
    # Test code generation directly: Beartype 0.22 cannot validate the distinct
    # typing_extensions.TypeAliasType implementation on Python 3.12 and 3.13.
    alias_type: Any = TypeAliasType
    annotated_type: Any = Annotated
    annotated = alias_type("AnnotatedValue", annotated_type[typ, metadata])
    alias = alias_type("Alias", annotated)
    field = DeField(alias, "value", datavar="data")
    renderer = Renderer("foo")

    assert renderer.render(field) == renderer.render(DeField(typ, "value", datavar="data"))
    assert field.type is alias
    assert annotated.__value__.__metadata__[0] is metadata


def test_render_list() -> None:
    rendered = Renderer("foo").render(DeField(list[int], "l", datavar="data"))
    assert (
        rendered
        == '[coerce_object("None", "v", int, v) for v in ' + seq_guard('data["l"]', "l") + "]"
    )

    rendered = Renderer("foo").render(DeField(list[list[int]], "l", datavar="data"))
    assert (
        rendered
        == '[[coerce_object("None", "v", int, v) for v in '
        + seq_guard("v", "l")
        + "] for v in "
        + seq_guard('data["l"]', "l")
        + "]"
    )

    rendered = Renderer("foo").render(DeField(Sequence[int], "l", datavar="data"))
    assert (
        rendered
        == '[coerce_object("None", "v", int, v) for v in ' + seq_guard('data["l"]', "l") + "]"
    )

    rendered = Renderer("foo").render(DeField(Sequence, "l", datavar="data"))
    assert rendered == "list(" + seq_guard('data["l"]', "l") + ")"

    rendered = Renderer("foo").render(DeField(MutableSequence[int], "l", datavar="data"))
    assert (
        rendered
        == '[coerce_object("None", "v", int, v) for v in ' + seq_guard('data["l"]', "l") + "]"
    )

    rendered = Renderer("foo").render(DeField(MutableSequence, "l", datavar="data"))
    assert rendered == "list(" + seq_guard('data["l"]', "l") + ")"


def test_render_sequence_target_uses_field_name_with_naming_case() -> None:
    # naming_case renames the data key, but the sequence error keeps naming the
    # Python field.
    rendered = Renderer("foo").render(
        DeField(list[int], "my_items", datavar="data", case="camelcase")
    )
    assert (
        rendered
        == '[coerce_object("None", "v", int, v) for v in '
        + seq_guard('data["myItems"]', "my_items")
        + "]"
    )


def test_render_tuple() -> None:
    @deserialize
    class Foo:
        pass

    rendered = Renderer("foo").render(DeField(tuple[str, int, list[int], Foo], "d", datavar="data"))
    rendered_str = 'coerce_object("None", "data[\\"d\\"][0]", str, data["d"][0])'
    rendered_int = 'coerce_object("None", "data[\\"d\\"][1]", int, data["d"][1])'
    rendered_lst = (
        '[coerce_object("None", "v", int, v) for v in ' + seq_guard('data["d"][2]', "d") + "]"
    )
    rendered_foo = f"Foo.__serde__.funcs['foo'](data=data[\"d\"][3], {kwargs})"
    assert (
        rendered
        == "("
        + seq_guard('data["d"]', "d")
        + f", ({rendered_str}, {rendered_int}, {rendered_lst}, {rendered_foo},))[1]"
    )

    field = DeField(tuple[str, int, list[int], Foo], "d", datavar="data", index=0, iterbased=True)
    rendered = Renderer("foo").render(field)
    rendered_str = 'coerce_object("None", "data[0][0]", str, data[0][0])'
    rendered_int = 'coerce_object("None", "data[0][1]", int, data[0][1])'
    rendered_lst = (
        '[coerce_object("None", "v", int, v) for v in ' + seq_guard("data[0][2]", "d") + "]"
    )
    rendered_foo = f"Foo.__serde__.funcs['foo'](data=data[0][3], {kwargs})"
    assert (
        rendered == f"({seq_guard('data[0]', 'd')}, "
        f"({rendered_str}, {rendered_int}, {rendered_lst}, {rendered_foo},))[1]"
    )


def test_render_dict() -> None:
    rendered = Renderer("foo").render(DeField(dict[str, int], "d", datavar="data"))
    rendered_key = 'coerce_object("None", "k", str, k)'
    rendered_val = 'coerce_object("None", "v", int, v)'
    rendered_dct = f'{{{rendered_key}: {rendered_val} for k, v in data["d"].items()}}'
    assert rendered == rendered_dct

    @deserialize
    class Foo:
        pass

    rendered = Renderer("foo").render(DeField(dict[Foo, list[Foo]], "f", datavar="data"))
    rendered_key = f"Foo.__serde__.funcs['foo'](data=k, {kwargs})"
    rendered_val = (
        f"[Foo.__serde__.funcs['foo'](data=v, {kwargs}) for v in " + seq_guard("v", "f") + "]"
    )

    assert rendered == f'{{{rendered_key}: {rendered_val} for k, v in data["f"].items()}}'


def test_render_set() -> None:
    from typing import Set

    rendered = Renderer("foo").render(DeField(Set[int], "l", datavar="data"))
    assert (
        rendered
        == 'set(coerce_object("None", "v", int, v) for v in ' + seq_guard('data["l"]', "l") + ")"
    )

    rendered = Renderer("foo").render(DeField(Set[Set[int]], "l", datavar="data"))
    assert (
        rendered
        == 'set(set(coerce_object("None", "v", int, v) for v in '
        + seq_guard("v", "l")
        + ") for v in "
        + seq_guard('data["l"]', "l")
        + ")"
    )


def test_render_opt() -> None:
    rendered = Renderer("foo").render(DeField(Optional[int], "o", datavar="data"))  # type: ignore
    rendered_opt = (
        '(coerce_object("None", "o", int, data["o"])) if data.get("o") is not None else None'
    )
    assert rendered == rendered_opt

    rendered = Renderer("foo").render(DeField(Optional[list[int]], "o", datavar="data"))  # type: ignore
    rendered_lst = (
        '[coerce_object("None", "v", int, v) for v in ' + seq_guard('data["o"]', "o") + "]"
    )
    rendered_opt = f'({rendered_lst}) if data.get("o") is not None else None'
    assert rendered == rendered_opt

    rendered = Renderer("foo").render(DeField(Optional[list[int]], "o", datavar="data"))  # type: ignore
    rendered_lst = (
        '[coerce_object("None", "v", int, v) for v in ' + seq_guard('data["o"]', "o") + "]"
    )
    rendered_opt = f'({rendered_lst}) if data.get("o") is not None else None'
    assert rendered == rendered_opt

    @deserialize
    class Foo:
        a: Optional[list[int]]

    rendered = Renderer("foo").render(DeField(Optional[Foo], "f", datavar="data"))  # type: ignore
    rendered_foo = f"Foo.__serde__.funcs['foo'](data=data[\"f\"], {kwargs})"
    rendered_opt = f'({rendered_foo}) if data.get("f") is not None else None'
    assert rendered == rendered_opt


def test_deny_unknown_fields() -> None:
    @serde(deny_unknown_fields=True)
    class Foo:
        a: int
        b: str

    with pytest.raises(SerdeError):
        from_json(Foo, '{"a": 10, "b": "foo", "c": 100.0, "d": true}')

    f = from_json(Foo, '{"a": 10, "b": "foo"}')
    assert f.a == 10
    assert f.b == "foo"


def test_deny_renamed_unknown_fields() -> None:
    @serde(deny_unknown_fields=True)
    class Foo:
        a: int
        b: str = field(rename="B")

    with pytest.raises(SerdeError):
        from_json(Foo, '{"a": 10, "b": "foo"}')

    f = from_json(Foo, '{"a": 10, "B": "foo"}')
    assert f.a == 10
    assert f.b == "foo"

    @serde(rename_all="constcase", deny_unknown_fields=True)
    class Bar:
        a: int
        b: str

    with pytest.raises(SerdeError):
        from_json(Bar, '{"a": 10, "b": "foo"}')

    b = from_json(Bar, '{"A": 10, "B": "foo"}')
    assert b.a == 10
    assert b.b == "foo"


def test_deny_aliased_unknown_fields() -> None:
    @serde(deny_unknown_fields=True)
    class Foo:
        a: int
        b: str = field(alias=["B"])  # type: ignore

    with pytest.raises(SerdeError):
        from_json(Foo, '{"a": 10, "b": "foo", "c": 100.0, "d": true}')

    f = from_json(Foo, '{"a": 10, "b": "foo"}')
    assert f.a == 10
    assert f.b == "foo"

    f = from_json(Foo, '{"a": 10, "B": "foo"}')
    assert f.a == 10
    assert f.b == "foo"


def test_from_dict_fast_path() -> None:
    # from_dict, from_tuple and from_obj call the generated function of a pyserde class
    # directly. The result must be the same as on the full path.
    from typing import Generic, TypeVar

    from serde import from_tuple
    from serde.json import from_json

    T = TypeVar("T")

    @serde
    class Foo:
        a: int
        f: float

    @serde
    class Page(Generic[T]):
        items: list[T]

    class Sub(Foo):
        pass

    # Options are passed through: an int for a float field is coerced from JSON only.
    assert from_json(Foo, '{"a": 1, "f": 2}') == Foo(1, 2.0)
    assert type(from_json(Foo, '{"a": 1, "f": 2}').f) is float
    assert from_dict(Foo, {"a": 1, "f": 2}, deserialize_numbers=float).f == 2.0
    assert from_tuple(Foo, (1, 2.5)) == Foo(1, 2.5)
    assert from_obj(Foo, {"a": 1, "f": 2.5}, named=True, reuse_instances=None) == Foo(1, 2.5)

    # An object of the class is returned as is.
    foo = Foo(1, 2.5)
    assert from_dict(Foo, foo) is foo

    # A subclass without its own decorator uses the generated function of its parent,
    # with the subclass as cls.
    assert type(from_dict(Sub, {"a": 1, "f": 2.5})) is Sub

    # A generic alias and a list of classes take the full path.
    assert from_dict(Page[Foo], {"items": [{"a": 1, "f": 2.5}]}) == Page([Foo(1, 2.5)])
    assert from_dict(list[Foo], [{"a": 1, "f": 2.5}]) == [Foo(1, 2.5)]

    # Errors are raised as SerdeError.
    for f in (
        lambda: from_dict(Foo, {"a": 1}),
        lambda: from_tuple(Foo, (1,)),
        lambda: from_dict(Foo, [1, 2.5]),
        lambda: from_obj(Foo, {"a": 1}, named=True, reuse_instances=None),
    ):
        with pytest.raises(SerdeError):
            f()


def test_enum_inline() -> None:
    # A str or int value in _value2member_map_ of the field's Enum class is looked up
    # inline. Other values go through deserialize_enum, as before.
    import enum

    from serde import disabled, from_tuple
    from serde.json import from_json, to_json

    class Status(enum.Enum):
        PENDING = "pending"
        SHIPPED = "shipped"

    class Code(enum.IntEnum):
        OK = 200
        NOT_FOUND = 404

    class Perm(enum.Flag):
        R = 1
        W = 2

    class Point(enum.Enum):
        ORIGIN = (0, 0)

    class Fallback(enum.Enum):
        A = "a"

        @classmethod
        def _missing_(cls, value: object) -> "Fallback":
            return cls.A

    @serde(type_check=disabled)
    class Foo:
        status: Status
        statuses: list[Status]
        by_code: dict[Code, str]
        code: Code
        perm: Perm
        point: Point
        fallback: Fallback

    d = {
        "status": "shipped",
        "statuses": ["pending", "shipped"],
        "by_code": {200: "ok"},
        "code": 404,
        "perm": 3,
        "point": [0, 0],
        "fallback": "x",
    }
    foo = Foo(
        Status.SHIPPED,
        [Status.PENDING, Status.SHIPPED],
        {Code.OK: "ok"},
        Code.NOT_FOUND,
        Perm.R | Perm.W,
        Point.ORIGIN,
        Fallback.A,
    )
    assert from_dict(Foo, d) == foo
    assert from_tuple(Foo, tuple(d.values())) == foo
    # JSON makes an IntEnum dict key a str.
    assert from_json(Foo, to_json(foo)) == foo
    # True is 1, a member value of Perm.
    assert from_dict(Foo, {**d, "perm": True}).perm is Perm.R

    with pytest.raises(SerdeError):
        from_dict(Foo, {**d, "status": "bad"})
    with pytest.raises(SerdeError):
        from_dict(Foo, {**d, "statuses": [["unhashable"]]})


def test_render_container_of_plain_values() -> None:
    # A container whose values are used as is is copied with list(), set(), tuple() or
    # dict(), not with a comprehension.
    from collections import deque

    renderer = Renderer("foo", suppress_coerce=True)

    def render(typ: Any) -> str:
        return renderer.render(DeField(typ, "x", datavar="data"))

    guard_x = seq_guard('data["x"]', "x")
    assert render(list[int]) == "list(" + guard_x + ")"
    assert render(set[str]) == "set(" + guard_x + ")"
    assert render(frozenset[int]) == "frozenset(" + guard_x + ")"
    assert render(deque[int]) == "collections.deque(" + guard_x + ")"
    assert render(tuple[int, ...]) == "tuple(" + guard_x + ")"
    assert render(dict[str, int]) == 'dict(data["x"].items())'
    assert render(dict[str, list[int]]) == (
        "{k: list(" + seq_guard("v", "x") + ') for k, v in data["x"].items()}'
    )
    guard = seq_guard('data["x"]', "x")
    assert render(list[float]) == (
        "([deserialize_numbers(v) if deserialize_numbers else v for v in "
        + guard
        + "] if deserialize_numbers else list("
        + guard
        + "))"
    )

    # The coerce type check converts each value.
    rendered = Renderer("foo").render(DeField(list[int], "x", datavar="data"))
    assert (
        rendered
        == '[coerce_object("None", "v", int, v) for v in ' + seq_guard('data["x"]', "x") + "]"
    )


def test_container_of_plain_values() -> None:
    from collections import deque

    from serde import from_tuple
    from serde.json import from_json

    @serde
    class Foo:
        a: list[int]
        b: set[str]
        c: frozenset[int]
        d: deque[int]
        e: tuple[int, ...]
        f: dict[str, int]
        g: list[float]
        h: dict[str, float]

    d = {
        "a": [1],
        "b": ["x"],
        "c": [2],
        "d": [3],
        "e": [4, 5],
        "f": {"k": 6},
        "g": [1.5],
        "h": {"k": 2.5},
    }
    foo = from_dict(Foo, d)
    assert foo == Foo([1], {"x"}, frozenset({2}), deque([3]), (4, 5), {"k": 6}, [1.5], {"k": 2.5})
    assert type(foo.c) is frozenset and type(foo.d) is deque and type(foo.e) is tuple
    assert foo.a is not d["a"] and foo.f is not d["f"]
    assert from_tuple(Foo, tuple(d.values())) == foo

    # From JSON, an int for a float value is converted.
    foo = from_json(Foo, '{"a":[],"b":[],"c":[],"d":[],"e":[],"f":{},"g":[1],"h":{"k":2}}')
    assert foo.g == [1.0] and type(foo.g[0]) is float
    assert foo.h == {"k": 2.0} and type(foo.h["k"]) is float

    # A list of pairs for a dict is still an error.
    with pytest.raises(SerdeError):
        from_dict(Foo, {**d, "f": [["k", 6]]})


def test_container_of_comprehensions() -> None:
    # The code for the items of these containers has braces: a dict comprehension.
    # A set can't have dicts.
    import collections
    import enum

    from serde import coerce, to_dict

    class K(enum.Enum):
        A = "a"

    @serde
    class Inner:
        i: int

    @serde
    class Foo:
        a: list[dict[str, Inner]]
        c: collections.deque[dict[K, int]]
        d: tuple[dict[str, Inner], ...]
        e: dict[str, dict[K, int]]

    foo = Foo(
        [{"x": Inner(1)}],
        collections.deque([{K.A: 1}]),
        ({"y": Inner(2)},),
        {"z": {K.A: 3}},
    )
    assert from_dict(Foo, to_dict(foo)) == foo

    @serde(type_check=coerce)
    class Coerced:
        a: list[dict[str, int]]

    assert from_dict(Coerced, {"a": [{"x": "1"}]}) == Coerced([{"x": 1}])


def test_from_dict_native_datetime() -> None:
    @serde
    class Foo:
        d: datetime.date
        dt: datetime.datetime
        t: datetime.time

    foo = Foo(
        datetime.date(2024, 1, 2), datetime.datetime(2024, 1, 2, 3, 4, 5), datetime.time(3, 4, 5)
    )
    data = {"d": foo.d, "dt": foo.dt, "t": foo.t}
    assert from_dict(Foo, data, reuse_instances=False) == foo
    assert from_dict(Foo, data, reuse_instances=True) == foo


def test_require_optional_fields() -> None:
    from dataclasses import dataclass

    @deserialize(require_optional_fields=True)
    @dataclass
    class Required:
        value: Optional[int]
        other: Optional[int] = None
        items: list[int] | None = field(default_factory=list)

    assert from_dict(Required, {"value": None}) == Required(None, None, [])
    assert from_dict(Required, {"value": 0, "items": None}) == Required(0, None, None)
    message = "missing required field 'value' while deserializing Required"
    with pytest.raises(SerdeError, match=message):
        from_dict(Required, {})

    @serde
    class Default:
        value: Optional[int]

    assert from_dict(Default, {}) == Default(None)


def test_require_optional_fields_aliases() -> None:
    @serde(require_optional_fields=True, rename_all="camelcase", deny_unknown_fields=True)
    class Record:
        some_value: int | None = field(alias=["old"])
        other_value: int | str | None = field(rename="other", alias=["previous"])

    assert from_dict(Record, {"old": None, "previous": "x"}) == Record(None, "x")
    assert from_dict(Record, {"someValue": None, "old": 1, "other": None}) == Record(None, None)
    with pytest.raises(SerdeError, match="missing required field 'someValue'"):
        from_dict(Record, {"other": 1})
    with pytest.raises(SerdeError, match="missing required field 'other'"):
        from_dict(Record, {"old": 1})
    with pytest.raises(SerdeError, match="unknown fields"):
        from_dict(Record, {"old": 1, "previous": None, "extra": 2})


def test_require_optional_fields_nested() -> None:
    from typing import Generic, TypeVar

    T = TypeVar("T")

    @serde(require_optional_fields=True)
    class Item:
        value: Optional[int]

    @serde
    class Outer:
        item: Item = field(flatten=True)

    assert from_dict(Outer, {"value": None}) == Outer(Item(None))
    with pytest.raises(SerdeError, match="missing required field 'value'"):
        from_dict(Outer, {})

    @serde(require_optional_fields=True)
    class Box(Generic[T]):
        value: Optional[T]

    assert from_json(list[Box[int]], '[{"value": 2}]') == [Box(2)]
    with pytest.raises(SerdeError, match="missing required field 'value'"):
        from_json(list[Box[int]], "[{}]")


def test_require_optional_fields_custom_deserializer() -> None:
    @serde(require_optional_fields=True)
    class Foo:
        value: Optional[int] = field(deserializer=lambda v: 1 if v is None else v)

    assert from_dict(Foo, {"value": None}) == Foo(1)
    with pytest.raises(SerdeError, match="missing required field 'value'"):
        from_dict(Foo, {})


def test_require_optional_fields_none() -> None:
    @serde(require_optional_fields=True)
    class Foo:
        value: None

    assert from_dict(Foo, {"value": None}) == Foo(None)
    with pytest.raises(SerdeError, match="missing required field 'value'"):
        from_dict(Foo, {})


def test_require_optional_fields_flattened_optional_class() -> None:
    @serde
    class Child:
        value: int

    @serde(require_optional_fields=True)
    class Parent:
        child: Optional[Child] = field(flatten=True)

    # A flattened class has no key of its own.
    assert from_dict(Parent, {}) == Parent(None)
    assert from_dict(Parent, {"value": 1}) == Parent(Child(1))


@pytest.mark.parametrize("se,de", all_formats)
def test_require_optional_fields_formats(se: Any, de: Any) -> None:
    @serde(require_optional_fields=True)
    class Foo:
        value: Optional[int]

    assert de(Foo, se(Foo(1))) == Foo(1)
    if (se, de) not in format_toml:
        assert de(Foo, se(Foo(None))) == Foo(None)
    if (se, de) not in format_tuple:
        with pytest.raises(SerdeError, match="missing required field 'value'"):
            de(Foo, se({}))


def test_require_optional_fields_skip_none() -> None:
    from serde import to_dict

    @serde(require_optional_fields=True)
    class Foo:
        value: Optional[int]

    # skip_none leaves the key out, so the class cannot read its own output back.
    with pytest.raises(SerdeError, match="missing required field 'value'"):
        from_dict(Foo, to_dict(Foo(None), skip_none=True))


def test_require_optional_fields_class_scope() -> None:
    @serde
    class Child:
        value: Optional[int]

    @serde(require_optional_fields=True)
    class Parent:
        child: Optional[Child]
        ignored: Optional[int] = field(skip_deserializing=True, default=None)

    assert from_dict(Parent, {"child": {}}) == Parent(Child(None))
    with pytest.raises(SerdeError, match="missing required field 'child'"):
        from_dict(Parent, {})
    deserialize(Parent, require_optional_fields=False)
    assert from_dict(Parent, {}) == Parent(None)
