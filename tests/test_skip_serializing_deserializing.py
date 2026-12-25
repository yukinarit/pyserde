import dataclasses
from typing import Any, Optional

import pytest

import serde

from .common import format_tuple, formats_except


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
    assert serde.to_tuple(Top()) == (2,)
