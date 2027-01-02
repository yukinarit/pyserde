import enum
import logging
from collections import deque
from dataclasses import dataclass
from typing import Any, Literal, Optional, Union

import pytest

import serde
from serde.json import from_json, to_json

from .common import (
    all_formats,
    format_pickle,
    format_toml,
    formats_except,
    opt_case,
    opt_case_ids,
)

log = logging.getLogger("test")

serde.init(True)


@pytest.mark.parametrize("se,de", all_formats)
def test_quoted_literals(se: Any, de: Any) -> None:
    @serde.serde
    class Choice:
        answer: Literal["don't know", "yes"]
        comment: Optional[Literal["don't know", "yes"]] = None
        greeting: Optional[Literal['say "hi"', "ok"]] = None

    for choice in (Choice("don't know", "don't know", 'say "hi"'), Choice("yes")):
        assert de(Choice, se(choice)) == choice
    with pytest.raises(serde.SerdeError, match="don't know"):
        serde.from_dict(Choice, {"answer": "no"})


@pytest.mark.parametrize("se,de", all_formats)
def test_escaped_literals(se: Any, de: Any) -> None:
    @serde.serde
    class Text:
        value: Literal["a\\b", "line\nbreak"]
        comment: Optional[Literal["a\\b", "line\nbreak"]] = None

    for text in (Text("a\\b", "line\nbreak"), Text("line\nbreak")):
        assert de(Text, se(text)) == text
    with pytest.raises(serde.SerdeError):
        serde.from_dict(Text, {"value": "no"})


@pytest.mark.parametrize("se,de", all_formats)
def test_quoted_literal_union(se: Any, de: Any) -> None:
    @serde.serde
    class Answer:
        value: Union[Literal["don't know", 'say "hi"'], int]

    for answer in (Answer("don't know"), Answer('say "hi"'), Answer(42)):
        assert de(Answer, se(answer)) == answer
    with pytest.raises(serde.SerdeError, match="don't know"):
        serde.from_dict(Answer, {"value": "no"})


def test_quoted_literal_union_top_level() -> None:
    union = Union[Literal["don't know", 'say "hi"'], int]

    for value in ("don't know", 'say "hi"', 42):
        assert from_json(union, to_json(value, cls=union)) == value
    with pytest.raises(serde.SerdeError, match="don't know"):
        from_json(union, '"no"')


@serde.serde
@dataclass(unsafe_hash=True)
class LitInt:
    """
    Integer.
    """

    i: Literal[1, 2]


@serde.serde
@dataclass(unsafe_hash=True)
class LitStr:
    """
    String.
    """

    s: Literal["foo", "bar"]


@serde.serde
@dataclass(unsafe_hash=True)
class LitBool:
    """
    Boolean.
    """

    b: Literal[True]


@serde.serde
@dataclass(unsafe_hash=True)
class LitMixed:
    """
    Mixed Literal
    """

    m: Literal[1, 2, "foo", "bar", False, True]


@serde.serde
@dataclass(unsafe_hash=True)
class LitDict:
    """
    Dict containing primitives.
    """

    i: dict[Literal[1, 2], Literal[1, 2]]
    s: dict[Literal["foo", "bar"], Literal["foo", "bar"]]
    b: dict[Literal[True], Literal[True]]
    m: dict[
        Literal[1, 2, "foo", "bar", False, True],
        Literal[1, 2, "foo", "bar", False, True],
    ]


@serde.serde
@dataclass(unsafe_hash=True)
class LitStrDict:
    """
    Dict containing primitives.
    """

    i: dict[Literal["1", "2"], Literal[1, 2]]
    s: dict[Literal["foo", "bar"], Literal["foo", "bar"]]
    b: dict[Literal["True"], Literal[True]]
    m: dict[
        Literal["1", "2", "foo", "bar", "False", "True"],
        Literal[1, 2, "foo", "bar", False, True],
    ]


@serde.serde
@dataclass(unsafe_hash=True)
class Literals:
    """
    Primitives.
    """

    i: Literal[1, 2]
    s: Literal["foo", "bar"]
    b: Literal[True]
    m: Literal[1, 2, "foo", "bar", False, True]


@serde.serde
class LitNestedPrituple:
    """
    tuple containing nested primitives.
    """

    i: tuple[LitInt, LitInt]
    s: tuple[LitStr, LitStr]
    b: tuple[LitBool, LitBool, LitBool]
    m: tuple[LitMixed, LitMixed]


listLiterals = list[Literals]
PRI = Literals(1, "foo", True, 2)
DictLiterals = dict[str, Literals]


"""
Tests
"""


@pytest.mark.parametrize("opt", opt_case, ids=opt_case_ids())
@pytest.mark.parametrize("se,de", all_formats)
def test_dict(se: Any, de: Any, opt: Any) -> None:
    if se in (serde.json.to_json, serde.msgpack.to_msgpack, serde.toml.to_toml):
        # JSON, Msgpack, Toml don't allow non string key.
        p = LitStrDict({"1": 2}, {"foo": "bar"}, {"True": True}, {"foo": True})
        assert p == de(LitStrDict, se(p))
    else:
        p = LitDict({1: 2}, {"foo": "bar"}, {True: True}, {2: False})  # type: ignore[assignment]
        assert p == de(LitDict, se(p))


@pytest.mark.parametrize("opt", opt_case, ids=opt_case_ids())
@pytest.mark.parametrize("se,de", all_formats)
def test_tuple(se: Any, de: Any, opt: Any) -> None:
    if se is not serde.toml.to_toml:
        p = LitNestedPrituple(
            (LitInt(1), LitInt(2)),
            (LitStr("foo"), LitStr("bar")),
            (LitBool(True), LitBool(True), LitBool(True)),
            (LitMixed(False), LitMixed("foo")),
        )
        assert p == de(LitNestedPrituple, se(p))


@pytest.mark.parametrize("se,de", formats_except(format_toml, format_pickle))
def test_list_literals(se: Any, de: Any) -> None:
    p = [PRI, PRI]
    assert p == de(listLiterals, se(p))

    p = []
    assert p == de(listLiterals, se(p))


@pytest.mark.parametrize("se,de", formats_except(format_toml, format_pickle))
def test_dict_literals(se: Any, de: Any) -> None:
    p = {"1": PRI, "2": PRI}
    assert p == de(DictLiterals, se(p))

    p = {}
    assert p == de(DictLiterals, se(p))


def test_json() -> None:
    p = Literals(1, "foo", True, "bar")
    s = '{"i":1,"s":"foo","b":true,"m":"bar"}'
    assert s == serde.json.to_json(p)


def test_msgpack() -> None:
    p = Literals(1, "foo", True, "bar")
    d = b"\x84\xa1i\x01\xa1s\xa3foo\xa1b\xc3\xa1m\xa3bar"
    assert d == serde.msgpack.to_msgpack(p)
    assert p == serde.msgpack.from_msgpack(Literals, d)


def test_msgpack_unnamed() -> None:
    p = Literals(1, "foo", True, "bar")
    d = b"\x94\x01\xa3foo\xc3\xa3bar"
    assert d == serde.msgpack.to_msgpack(p, named=False)
    assert p == serde.msgpack.from_msgpack(Literals, d, named=False)


class Kind(enum.Enum):
    TEXT = "text"
    IMAGE = "image"


class Level(enum.IntEnum):
    LOW = 1
    HIGH = 2


@pytest.mark.parametrize("se,de", all_formats)
def test_enum_literals(se: Any, de: Any) -> None:
    @serde.serde
    class Message:
        kind: Literal[Kind.TEXT]
        level: Literal[Level.LOW, Level.HIGH]
        mixed: list[Literal[Kind.IMAGE, "other", 3]]
        by_kind: dict[Literal[Kind.TEXT, Kind.IMAGE], int]
        either: Union[Literal[Kind.TEXT], int]
        maybe: Optional[Literal[Kind.TEXT]] = None

    for message in (
        Message(Kind.TEXT, Level.HIGH, [Kind.IMAGE, "other", 3], {Kind.IMAGE: 1}, Kind.TEXT),
        Message(Kind.TEXT, Level.LOW, [], {}, 5, Kind.TEXT),
    ):
        assert de(Message, se(message)) == message


def test_enum_literal_values() -> None:
    @serde.serde
    class Message:
        kind: Literal[Kind.TEXT]

    assert serde.to_dict(Message(Kind.TEXT)) == {"kind": "text"}
    # Kind.IMAGE is a member of the enum, but not of the Literal.
    with pytest.raises(serde.SerdeError, match="Can not deserialize 'image' as Literal"):
        serde.from_dict(Message, {"kind": "image"})


def make_kind(value: str) -> Any:
    class Kind(enum.Enum):
        X = value

    return Kind


@pytest.mark.parametrize("se,de", all_formats)
def test_enum_literals_with_the_same_name(se: Any, de: Any) -> None:
    KindX, KindY = make_kind("x"), make_kind("y")

    @serde.serde
    class Message:
        first: Literal[KindX.X]  # type: ignore[valid-type]
        second: Literal[KindY.X]  # type: ignore[valid-type]

    message = Message(KindX.X, KindY.X)
    assert de(Message, se(message)) == message


@pytest.mark.parametrize("se,de", all_formats)
def test_enum_literals_with_the_same_name_in_unions(se: Any, de: Any) -> None:
    KindX, KindY, KindZ = make_kind("x"), make_kind("y"), make_kind("z")

    @serde.serde
    class Message:
        first: Literal[KindX.X]  # type: ignore[valid-type]
        second: Union[Literal[KindY.X], int]  # type: ignore[valid-type]
        third: Union[Literal[KindZ.X], int]  # type: ignore[valid-type]
        fourth: Union[list[Literal[KindY.X]], int]  # type: ignore[valid-type]

    for message in (
        Message(KindX.X, KindY.X, KindZ.X, [KindY.X]),
        Message(KindX.X, 1, 2, 3),
    ):
        assert de(Message, se(message)) == message


def test_enum_literal_selects_union_class() -> None:
    @serde.serde
    class Text:
        kind: Literal[Kind.TEXT]
        body: str

    @serde.serde
    class Image:
        kind: Literal[Kind.IMAGE]
        body: str

    @serde.serde(tagging=serde.Untagged)
    class Post:
        parts: list[Union[Text, Image]]

    post = Post([Image(Kind.IMAGE, "a.png"), Text(Kind.TEXT, "hi")])
    assert from_json(Post, to_json(post)) == post


@pytest.mark.parametrize("se,de", formats_except(format_toml))
def test_top_level_literals(se: Any, de: Any) -> None:
    for typ, value in [
        (Literal["a", 1], "a"),
        (list[Literal["a", 1]], ["a", 1]),
        (Optional[Literal["a"]], "a"),
        (Literal[Kind.TEXT, "a"], Kind.TEXT),
        (list[Literal[Kind.TEXT, "a"]], [Kind.TEXT, "a"]),
    ]:
        assert de(typ, se(value)) == value
        with pytest.raises(serde.SerdeError):
            de(typ, se("b"))


def test_skip_literal_enum_field() -> None:
    class Choice(enum.Enum):
        X = "x"

    @serde.serde
    class Foo:
        name: str
        ignored: Literal[Choice.X] = serde.field(default=Choice.X, skip=True)

    value = Foo("test")
    assert {"name": "test"} == serde.to_dict(value)
    assert value == serde.from_dict(Foo, {"name": "test"})


def test_literal_inline_check() -> None:
    # A Literal of str, int, bool or None values is checked inline in the generated
    # code. The result and the error must be the same as from the literal function.
    import serde
    from serde import SerdeError, from_dict, from_tuple

    @serde.serde(type_check=serde.disabled)
    class Foo:
        level: Literal["debug", "info"]
        code: Literal[200, 404]
        levels: list[Literal["debug", "info"]]
        by_name: dict[str, Literal["debug", "info"]]
        mode: Literal["r+", "w+"]

    d = {
        "level": "info",
        "code": 404,
        "levels": ["debug", "info"],
        "by_name": {"a": "debug"},
        "mode": "r+",
    }
    foo = Foo("info", 404, ["debug", "info"], {"a": "debug"}, "r+")
    assert from_dict(Foo, d) == foo
    assert from_tuple(Foo, tuple(d.values())) == foo
    # `in` compares with ==, so True is 1 and 1.0 is 1, as before.
    assert from_dict(Foo, {**d, "code": 404.0}).code == 404.0

    for key, value, message in [
        ("level", "warn", "Can not deserialize 'warn' as Literal['debug', 'info']."),
        ("code", 500, "Can not deserialize 500 as Literal[200, 404]."),
        ("levels", ["x"], "Can not deserialize 'x' as Literal['debug', 'info']."),
        ("by_name", {"a": "x"}, "Can not deserialize 'x' as Literal['debug', 'info']."),
        ("mode", "a", "Can not deserialize 'a' as Literal['r+', 'w+']."),
        (
            "level",
            ["unhashable"],
            "Can not deserialize ['unhashable'] as Literal['debug', 'info'].",
        ),
    ]:
        with pytest.raises(SerdeError) as e:
            from_dict(Foo, {**d, key: value})
        assert str(e.value) == f"{message.removesuffix('.')}, at Foo.{key}"


@pytest.mark.parametrize("se,de", formats_except(format_toml, format_pickle))
def test_top_level_literal(se: Any, de: Any) -> None:
    Level = Literal["debug", "info"]

    assert de(Level, se("info")) == "info"
    assert de(list[Level], se(["info", "debug"])) == ["info", "debug"]
    assert de(Optional[Level], se("debug")) == "debug"
    assert de(dict[str, Level], se({"a": "debug"})) == {"a": "debug"}
    assert de(dict[Level, int], se({"info": 1})) == {"info": 1}
    assert de(set[Level], se(["info"])) == {"info"}
    assert de(frozenset[Level], se(["info"])) == frozenset({"info"})
    assert de(deque[Level], se(["info"])) == deque(["info"])
    assert de(tuple[Level], se(["info"])) == ("info",)
    assert de(Literal[1, 2], se(2)) == 2
    for cls, value in [(Level, "warn"), (list[Level], ["warn"]), (tuple[Level], ["warn"])]:
        with pytest.raises(serde.SerdeError, match="Can not deserialize 'warn' as Literal"):
            de(cls, se(value))
    with pytest.raises(serde.SerdeError, match="Can not deserialize 3 as Literal"):
        de(Literal[1, 2], se(3))
