from typing import Optional

import pytest

import serde as serde_pkg
from serde import serde
from serde.yaml import to_yaml, from_yaml


def test_yaml_basics() -> None:
    @serde
    class Foo:
        v: int | None

    f = Foo(10)
    assert "v: 10\n" == to_yaml(f)
    assert f == from_yaml(Foo, "v: 10\n")

    @serde
    class Bar:
        v: set[int]

    b = Bar({1, 2, 3})
    assert "v:\n- 1\n- 2\n- 3\n" == to_yaml(b)
    assert b == from_yaml(Bar, "v:\n- 1\n- 2\n- 3\n")


def test_skip_none() -> None:
    @serde
    class Foo:
        a: int
        b: int | None

    f = Foo(10, 100)
    assert to_yaml(f, skip_none=True) == """\
a: 10
b: 100
"""

    f = Foo(10, None)
    assert to_yaml(f, skip_none=True) == """\
a: 10
"""


def test_coerce_numbers_yaml() -> None:
    @serde
    class Foo:
        value: float

    foo = from_yaml(Foo, "value: 1\n")
    assert foo.value == 1.0

    @serde
    class Bar:
        values: list[float]

    bar = from_yaml(Bar, 'values:\n- 1\n- "2"\n')
    assert bar.values == [1.0, 2.0]

    baz = from_yaml(Foo, "value: 1e-3\n")
    assert baz.value == 0.001

    with pytest.raises(serde_pkg.SerdeError):
        from_yaml(Foo, "value: 1\n", coerce_numbers=False)


@pytest.mark.parametrize(
    "text,message",
    [
        ("value: true\n", "Expected YAML number but got boolean True, at Foo.value"),
        ("value: false\n", "Expected YAML number but got boolean False, at Foo.value"),
        ("value: abc\n", "Could not convert YAML number string 'abc' to float, at Foo.value"),
        ("value: [1]\n", "Expected YAML number but got list, at Foo.value"),
        ("value: {a: 1}\n", "Expected YAML number but got dict, at Foo.value"),
        ("value: null\n", "Expected YAML number but got NoneType, at Foo.value"),
    ],
    ids=["true", "false", "text", "list", "dict", "null"],
)
def test_coerce_numbers_yaml_errors(text: str, message: str) -> None:
    @serde
    class Foo:
        value: float

    with pytest.raises(serde_pkg.SerdeError) as e:
        from_yaml(Foo, text)
    assert str(e.value) == message


def test_coerce_numbers_yaml_in_containers() -> None:
    @serde
    class Foo:
        o: Optional[float]
        d: dict[str, float]
        t: tuple[float, float]

    text = "o: 1\nd: {a: 2, b: '3e2'}\nt: [4, '5.5']\n"
    assert from_yaml(Foo, text) == Foo(1.0, {"a": 2.0, "b": 300.0}, (4.0, 5.5))
    assert from_yaml(Foo, "o: null\nd: {}\nt: [1, 2]\n") == Foo(None, {}, (1.0, 2.0))

    for text, field in [
        ("o: true\nd: {}\nt: [1, 2]\n", "o"),
        ("o: null\nd: {a: x}\nt: [1, 2]\n", "d"),
        ("o: null\nd: {}\nt: [1, false]\n", "t"),
    ]:
        with pytest.raises(serde_pkg.SerdeError, match=f"at Foo.{field}$"):
            from_yaml(Foo, text)


def test_coerce_numbers_yaml_top_level() -> None:
    assert from_yaml(float, "1\n") == 1.0
    assert from_yaml(float, "'2.5'\n") == 2.5
    assert from_yaml(Optional[float], "1\n") == 1.0
    assert from_yaml(Optional[float], "null\n") is None
    assert from_yaml(list[float], "[1, '2', 3.5]\n") == [1.0, 2.0, 3.5]
    assert from_yaml(dict[str, float], "a: 1\nb: '1e-3'\n") == {"a": 1.0, "b": 0.001}

    with pytest.raises(serde_pkg.SerdeError, match="Expected YAML number but got boolean True"):
        from_yaml(float, "true\n")
    with pytest.raises(serde_pkg.SerdeError, match="Could not convert YAML number string 'abc'"):
        from_yaml(list[float], "[1, abc]\n")


def test_yaml_numbers_with_union() -> None:
    @serde
    class Foo:
        value: float | int

    assert from_yaml(Foo, "value: 1\n").value == 1.0

    with pytest.raises(serde_pkg.SerdeError):
        from_yaml(Foo, 'value: "1"\n')

    @serde
    class Bar:
        value: int | float

    assert from_yaml(Bar, "value: 1\n").value == 1

    with pytest.raises(serde_pkg.SerdeError):
        from_yaml(Bar, 'value: "1"\n')
