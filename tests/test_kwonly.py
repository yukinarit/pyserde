from dataclasses import KW_ONLY, dataclass, field
from typing import Any

import pytest

from serde import deserialize, field as serde_field, from_dict, from_tuple, serde, to_tuple

from .common import all_formats, assert_roundtrip


def test_simple() -> None:
    @deserialize
    @dataclass(kw_only=True)
    class Hello:
        a: str

    assert Hello(a="ok") == from_dict(Hello, {"a": "ok"})


def test_inheritance() -> None:
    @dataclass(kw_only=True)
    class Friend:
        name: str = "MyFriend"

    @dataclass(kw_only=True)
    class Parent:
        child_val: str | None

    @dataclass(kw_only=True)
    class Child(Parent):
        value: int = 42
        friend: Friend = field(default_factory=Friend)

    # check with defaults
    assert Child(child_val="test") == from_dict(Child, {"child_val": "test"})

    # check without defaults
    assert Child(child_val="test", value=34, friend=Friend(name="my_friend")) == from_dict(
        Child, {"child_val": "test", "value": 34, "friend": {"name": "my_friend"}}
    )


@serde
class KwMiddle:
    a: int
    b: int = field(kw_only=True, default=5)
    c: int = 0


@serde
class KwFlatten:
    x: int
    y: int = field(kw_only=True, default=5)
    mid: KwMiddle = serde_field(flatten=True, default_factory=lambda: KwMiddle(0))


@serde
class KwFlattened:
    x: int
    mid: KwMiddle = serde_field(flatten=True, kw_only=True)


@serde
class KwMarker:
    a: int
    _: KW_ONLY
    b: int = 5


@serde
class KwBase:
    a: int
    b: int = field(kw_only=True, default=5)


@serde
class KwChild(KwBase):
    c: int = 0


@pytest.mark.parametrize(
    "obj",
    [
        KwMiddle(1, b=2, c=3),
        KwMiddle(1),
        KwFlatten(9, y=8, mid=KwMiddle(1, b=2, c=3)),
        KwFlattened(9, mid=KwMiddle(1, b=2, c=3)),
        KwMarker(1, b=2),
        KwChild(1, b=2, c=3),
    ],
)
@pytest.mark.parametrize("se,de", all_formats)
def test_kw_only_field(obj: Any, se: Any, de: Any) -> None:
    assert_roundtrip(obj, se, de)
    assert from_tuple(type(obj), to_tuple(obj)) == obj


def test_kw_only_class_from_tuple() -> None:
    @serde
    @dataclass(kw_only=True)
    class KwAll:
        a: int
        b: int = 0

    assert from_tuple(KwAll, (1, 2)) == KwAll(a=1, b=2)


def test_kw_only_class_with_skipped_field_from_tuple() -> None:
    @serde
    @dataclass(kw_only=True)
    class KwSkip:
        a: int
        s: int = serde_field(skip=True, default=0)
        b: int = 0

    assert from_tuple(KwSkip, (1, 2)) == KwSkip(a=1, b=2)


def test_kw_only_field_after_skipped_positional_field() -> None:
    @serde
    class KwAfterSkip:
        a: int
        s: int = serde_field(skip=True, default=0)
        b: int = field(kw_only=True, default=5)
        c: int = 0

    assert from_dict(KwAfterSkip, {"a": 1, "b": 2, "c": 3}) == KwAfterSkip(1, b=2, c=3)


def test_kw_only_field_custom_init() -> None:
    @serde
    @dataclass
    class PositionalOnly:
        a: int
        b: int = field(kw_only=True, default=5)

        def __init__(self, a: int, /, *, b: int = 5) -> None:
            self.a, self.b = a, b

    @serde
    @dataclass
    class VarArgs:
        a: int
        b: int = field(kw_only=True, default=5)

        def __init__(self, *args: int, b: int = 5) -> None:
            (self.a,), self.b = args, b

    for cls in (PositionalOnly, VarArgs):
        assert from_dict(cls, {"a": 1, "b": 2}) == cls(1, b=2)
        assert from_tuple(cls, (1, 2)) == cls(1, b=2)

    # `b` is not keyword-only in this __init__.
    @serde
    @dataclass
    class Positional:
        a: int
        b: int = field(kw_only=True, default=5)

        def __init__(self, *args: int) -> None:
            self.a, self.b = args

    assert from_tuple(Positional, (1, 2)) == Positional(1, 2)


def test_keyword_only_param_custom_init() -> None:
    @serde
    @dataclass
    class KwParam:
        a: int
        b: int = field(kw_only=True, default=5)
        c: int = 0

        def __init__(self, a: int, *, b: int = 5, c: int = 0) -> None:
            self.a, self.b, self.c = a, b, c

    assert from_dict(KwParam, {"a": 1, "b": 2, "c": 3}) == KwParam(1, b=2, c=3)
    assert from_tuple(KwParam, (1, 2, 3)) == KwParam(1, b=2, c=3)
