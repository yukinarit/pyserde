"""
Tests for custom serializer/deserializer.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, Optional, Union

import pytest

from serde import (
    SerdeSkip,
    default_deserializer,
    default_serializer,
    field,
    from_dict,
    from_tuple,
    serde,
    to_dict,
    to_tuple,
    SerdeError,
)
from serde.json import from_json, to_json
from .common import all_formats


def test_legacy_custom_class_serializer() -> None:
    def serializer(cls: Any, o: Any) -> Any:
        if cls is datetime:
            return o.strftime("%d/%m/%y")
        else:
            raise SerdeSkip()

    def deserializer(cls: Any, o: Any) -> Any:
        if cls is datetime:
            return datetime.strptime(o, "%d/%m/%y")
        else:
            raise SerdeSkip()

    @serde(serializer=serializer, deserializer=deserializer)
    class Foo:
        a: int
        b: datetime
        c: datetime
        d: Optional[str] = None
        e: Union[str, int] = 10
        f: list[int] = field(default_factory=list)
        g: set[int] = field(default_factory=set)

    dt = datetime(2021, 1, 1, 0, 0, 0)
    f = Foo(10, dt, dt, f=[1, 2, 3], g={4, 5, 6})

    assert (
        to_json(f)
        == '{"a":10,"b":"01/01/21","c":"01/01/21","d":null,"e":10,"f":[1,2,3],"g":[4,5,6]}'
    )
    assert f == from_json(Foo, to_json(f))

    assert to_tuple(f) == (10, "01/01/21", "01/01/21", None, 10, [1, 2, 3], {4, 5, 6})
    assert f == from_tuple(Foo, to_tuple(f))

    def fallback(_: Any, __: Any) -> Any:
        raise SerdeSkip()

    @serde(serializer=fallback, deserializer=fallback)
    class Foo2:
        a: Optional[str]
        b: str

    f2 = Foo2("foo", "bar")
    assert to_json(f2) == '{"a":"foo","b":"bar"}'
    assert f2 == from_json(Foo2, '{"a":"foo","b":"bar"}')
    assert Foo2(None, "bar") == from_json(Foo2, '{"b":"bar"}')
    with pytest.raises(SerdeError):
        assert Foo2(None, "bar") == from_json(Foo2, "{}")
    with pytest.raises(SerdeError):
        assert Foo2("foo", "bar") == from_json(Foo2, '{"a": "foo"}')


def test_field_serialize_override_legacy_class_serializer() -> None:
    def serializer(cls: Any, o: Any) -> Any:
        if cls is datetime:
            return o.strftime("%d/%m/%y")
        else:
            raise SerdeSkip()

    def deserializer(cls: Any, o: Any) -> Any:
        if cls is datetime:
            return datetime.strptime(o, "%d/%m/%y")
        else:
            raise SerdeSkip()

    @serde(serializer=serializer, deserializer=deserializer)
    class Foo:
        a: int
        b: datetime
        c: datetime = field(
            serializer=lambda x: x.strftime("%y.%m.%d"),
            deserializer=lambda x: datetime.strptime(x, "%y.%m.%d"),
        )

    dt = datetime(2021, 1, 1, 0, 0, 0)
    f = Foo(10, dt, dt)

    assert to_json(f) == '{"a":10,"b":"01/01/21","c":"21.01.01"}'
    assert f == from_json(Foo, to_json(f))

    assert to_tuple(f) == (10, "01/01/21", "21.01.01")
    assert f == from_tuple(Foo, to_tuple(f))


def test_override_by_default_serializer() -> None:
    def serializer(cls: Any, o: Any) -> Any:
        if cls is datetime:
            return o.strftime("%d/%m/%y")
        else:
            raise SerdeSkip()

    def deserializer(cls: Any, o: Any) -> Any:
        if cls is datetime:
            return datetime.strptime(o, "%d/%m/%y")
        else:
            raise SerdeSkip()

    @serde(serializer=serializer, deserializer=deserializer)
    class Foo:
        a: int
        b: datetime
        c: datetime = field(serializer=default_serializer, deserializer=default_deserializer)

    dt = datetime(2021, 1, 1, 0, 0, 0)
    f = Foo(10, dt, dt)

    assert to_json(f) == '{"a":10,"b":"01/01/21","c":"2021-01-01T00:00:00"}'
    assert f == from_json(Foo, to_json(f))

    assert to_tuple(f) == (10, "01/01/21", datetime(2021, 1, 1, 0, 0))
    assert f == from_tuple(Foo, to_tuple(f))


@pytest.mark.parametrize("se,de", all_formats)
def test_default_markers_keep_type_walk(se: Any, de: Any) -> None:
    """`default_*` markers opt back into codegen, so inner dataclasses, unions,
    and literals on those fields must still be walked."""

    def skip(_cls: Any, _o: Any) -> Any:
        raise SerdeSkip()

    @dataclass
    class Inner:
        x: Union[int, str]

    @dataclass
    class FlatInner:
        y: int

    @serde(serializer=skip, deserializer=skip)
    class Foo:
        u: Union[int, str] = field(serializer=default_serializer, deserializer=default_deserializer)
        k: Literal["a", "b"] = field(
            serializer=default_serializer, deserializer=default_deserializer
        )
        inner: Optional[Inner] = field(
            serializer=default_serializer, deserializer=default_deserializer
        )
        flat: FlatInner = field(
            flatten=True, serializer=default_serializer, deserializer=default_deserializer
        )

    f = Foo("x", "a", Inner(1), FlatInner(2))
    assert de(Foo, se(f)) == f

    # None is not representable in every format (e.g. Toml), so check the dict path.
    f_none = Foo(2, "b", None, FlatInner(3))
    assert from_dict(Foo, to_dict(f_none)) == f_none
