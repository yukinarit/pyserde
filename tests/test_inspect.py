import functools
import os
import subprocess
import sys
import textwrap
from pathlib import Path

from serde.core import Scope
from serde.de import set_literal

SCRIPT = textwrap.dedent("""
    import enum
    from typing import Any, Literal, Optional, Union
    from serde import field, serde

    @serde
    class Inner:
        a: int

    @serde(rename_all="camelcase", deny_unknown_fields=True)
    class Renamed:
        some_field: int
        other_field: Optional[str] = None
        third_field: int = field(default_factory=lambda: 0)

    @serde(deny_unknown_fields=True)
    class Flatten:
        b: int
        inner: Inner = field(flatten=True)

    @serde
    class FlattenDict:
        c: int
        inner: Inner = field(flatten=True)
        rest: dict[str, Any] = field(flatten=True, default_factory=dict)

    def make_kind(value: str) -> type[enum.Enum]:
        class Kind(enum.Enum):
            X = value

        return Kind

    KindX, KindY = make_kind("x"), make_kind("y")

    @serde
    class EnumLiterals:
        first: Literal[KindX.X]
        second: Literal[KindY.X]
        third: Union[Literal[KindY.X], int]

    class NotSerde:
        pass
    """)


def run_inspect(path: Path, *args: str, seed: str = "0") -> str:
    env = {**os.environ, "PYTHONHASHSEED": seed}
    res = subprocess.run(
        [sys.executable, "-m", "serde.inspect", str(path), *args],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    return res.stdout


def test_set_literal() -> None:
    assert set_literal({"b", "c", "a"}) == "{'a', 'b', 'c'}"
    assert set_literal(set()) == "set()"
    assert eval(set_literal({"x", "y"})) == {"x", "y"}


def test_describe_has_no_address() -> None:
    def func() -> None:
        pass

    assert Scope._describe(func) == "<function test_describe_has_no_address.<locals>.func>"
    assert Scope._describe(len) == "<function len>"
    assert Scope._describe(functools.partial(func)) == (
        "functools.partial(<function test_describe_has_no_address.<locals>.func>, ...)"
    )
    assert Scope._describe(list) == "<class 'list'>"
    assert Scope._describe(object()) == "<object object>"
    assert Scope._describe(1) == "1"


def test_inspect_all_classes(tmp_path: Path) -> None:
    path = tmp_path / "models.py"
    path.write_text(SCRIPT)

    out = run_inspect(path)
    for name in ("Inner", "Renamed", "Flatten", "FlattenDict"):
        header = " " * ((50 - len(name)) // 2) + name
        assert f"\n{header}\n" in out
    assert "NotSerde" not in out
    assert "def from_dict(" in out
    assert " at 0x" not in out

    # One class by name, as before.
    out = run_inspect(path, "Renamed")
    assert "Renamed" in out
    assert "FlattenDict" not in out


def test_inspect_output_is_the_same_for_any_hash_seed(tmp_path: Path) -> None:
    path = tmp_path / "models.py"
    path.write_text(SCRIPT)

    for name in ("Renamed", "Flatten", "FlattenDict"):
        outs = {run_inspect(path, name, seed=seed) for seed in ("1", "2", "3", "4")}
        assert len(outs) == 1, name


def test_inspect_output_is_the_same_for_enum_literals(tmp_path: Path) -> None:
    path = tmp_path / "models.py"
    path.write_text(SCRIPT)

    # Enums with the same name are told apart by number, not by memory address.
    outs = {run_inspect(path, "EnumLiterals") for _ in range(3)}
    assert len(outs) == 1
    (out,) = outs
    assert "literal_de_X_Kind_1(" in out
    assert "literal_de_X_Kind_2(" in out
