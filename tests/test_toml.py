import datetime
from typing import Union

from serde import serde
from serde.toml import to_toml, from_toml
import pytest


def test_toml_basics() -> None:
    @serde
    class Foo:
        v: int | None

    f = Foo(10)
    assert "v = 10\n" == to_toml(f)
    assert f == from_toml(Foo, "v = 10\n")

    @serde
    class Bar:
        v: set[int]

    toml_literal = """\
v = [
    1,
    2,
    3,
]
"""
    b = Bar({1, 2, 3})
    assert toml_literal == to_toml(b)
    assert b == from_toml(Bar, toml_literal)


def test_skip_none() -> None:
    @serde
    class Foo:
        a: int
        b: int | None

    f = Foo(10, 100)
    assert to_toml(f) == """\
a = 10
b = 100
"""

    f = Foo(10, None)
    assert to_toml(f) == """\
a = 10
"""


def test_skip_none_container_not_supported_yet() -> None:
    @serde
    class Foo:
        a: int
        b: list[int | None]

    f = Foo(10, [100, None])
    with pytest.raises(TypeError):
        to_toml(f)


def test_native_date_in_union() -> None:
    @serde
    class Foo:
        v: Union[datetime.date, str]

    assert from_toml(Foo, "v = 2024-01-02") == Foo(datetime.date(2024, 1, 2))
    assert from_toml(Foo, 'v = "hello"') == Foo("hello")


def test_flatten_skip_none() -> None:
    from serde import field

    @serde
    class Inner:
        c: int | None = None
        d: int = 1

    @serde
    class OptInner:
        e: int | None = None
        f: int = 2

    @serde
    class Outer:
        a: int
        inner: Inner = field(flatten=True)
        opt: OptInner | None = field(default=None, flatten=True)

    obj = Outer(10, Inner(None, 20), None)
    assert to_toml(obj) == "a = 10\nd = 20\n"
    assert from_toml(Outer, to_toml(obj)) == obj

    obj_with_opt = Outer(10, Inner(None, 20), OptInner(None, 30))
    assert to_toml(obj_with_opt) == "a = 10\nd = 20\nf = 30\n"
    assert from_toml(Outer, to_toml(obj_with_opt)) == obj_with_opt
