"""
bench.py - Benchmarking pyserde.
"""

from __future__ import annotations
import dataclasses
import json
import timeit
from dataclasses import dataclass, field
from pathlib import Path
from platform import python_implementation
from types import SimpleNamespace
from collections.abc import Callable
from typing import Any

import click
import data
import dataclasses_class as dc
import pyserde_class as ps  # noqa: F401
import pyserde_dc_class as pdc  # noqa: F401
import pyserde_nt_class as pn  # noqa: F401
import raw  # noqa: F401

try:
    if python_implementation() != "PyPy":
        import attrs_class as at  # noqa: F401
        import cattrs_class as ca  # noqa: F401
        import dacite_class as da  # noqa: F401
        import marshmallow_class as ms  # noqa: F401
        import mashumaro_class as mc  # noqa: F401
        import pydantic_class as pd  # noqa: F401
except ImportError:
    pass

# How many times each runner is timed. The best one is used.
REPEAT = 5

# Each timed run calls the function as many times as it takes for this many seconds.
MIN_TIME = 0.1


@dataclass
class Opt:
    """
    Benchmark options.
    """

    full: bool
    chart: bool
    output: Path
    # Run only these runners, e.g. "pyserde". Empty: all of them.
    runners: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.output.exists():
            self.output.mkdir()


@dataclass
class Bencher:
    name: str
    opt: Opt
    # Operations per second of each runner, from the best run.
    ops: dict[str, float] = field(default_factory=dict)

    def run(self, name: str, func: Callable[[], Any] | None, check: Callable[[Any], None]) -> None:
        """
        Check the result of `func`, then time it.
        """
        if not func:
            return

        try:
            check(func())
        except AssertionError as e:
            raise AssertionError(f"{self.name}: {name} returned a wrong result: {e}") from e

        timer = timeit.Timer(func)
        number = autorange(timer)
        times = timer.repeat(repeat=REPEAT, number=number)
        # timeit docs recommend the min: higher values come from noise, not the code.
        self.ops[name] = number / min(times)
        click.echo(f"{name:20s}\t{self.ops[name]:>14,.0f} ops/s\t({REPEAT} runs of {number} calls)")
        self.draw_chart()

    def draw_chart(self) -> None:
        if self.opt.chart:
            try:
                import matplotlib.pyplot as plt
                import numpy as np
                import seaborn as sns  # type: ignore[import]

                x = np.array(list(self.ops))
                y = np.array(list(self.ops.values()))
                chart = sns.barplot(x=x, y=y, palette="rocket")
                chart.set(ylabel="Operations per second (higher is better)")
                for p in chart.patches:
                    chart.annotate(
                        format(p.get_height(), ",.0f"),
                        (p.get_x() + p.get_width() / 2.0, p.get_height()),
                        ha="center",
                        va="center",
                        xytext=(0, 10),
                        textcoords="offset points",
                    )
                plt.xticks(rotation=20)
                plt.savefig(str(self.opt.output / f"{self.name}.png"))
                plt.close()
            except ImportError:
                pass


def autorange(timer: timeit.Timer) -> int:
    """
    The number of calls that takes at least MIN_TIME seconds.
    Like `timeit.Timer.autorange`, which stops at 0.2 seconds.
    """
    number = 1
    while True:
        for n in (number, number * 2, number * 5):
            if timer.timeit(n) >= MIN_TIME:
                return n
        number *= 10


runners_base = ("raw", "dc", "ps", "pn", "pdc")

runners_extra = ("da", "mc", "ms", "at", "ca", "pd")


def run(opt: Opt, name: str, shape: str, check: Callable[[Any], None]) -> Bencher:
    """
    Run benchmark.
    """
    bench = Bencher(f"{name}-{shape}", opt)
    click.echo(f"--- {bench.name} ---")
    runners = runners_base + runners_extra if opt.full else runners_base
    for runner_name in runners:
        module = globals().get(runner_name)
        if module is None:  # Library not installed, e.g. on PyPy.
            continue
        # codegen is the same for every shape, so any shape gives its Runner.
        runner = module.new(next(iter(data.SHAPES)) if name == "codegen" else shape)
        if opt.runners and runner.name not in opt.runners:
            continue
        bench.run(runner.name, getattr(runner, name), check)
    return bench


def assert_same(actual: Any, expected: Any, path: str = "$") -> None:
    """
    Check that `actual` equals `expected`, with the same types. So `True` is not
    accepted for `1`, and `1` is not accepted for `1.0`.
    """
    if isinstance(expected, dict):
        assert isinstance(actual, dict), f"{path}: expected a dict, got {actual!r}"
        assert actual.keys() == expected.keys(), f"{path}: keys {list(actual)} != {list(expected)}"
        for k, v in expected.items():
            assert_same(actual[k], v, f"{path}.{k}")
    elif isinstance(expected, list):
        assert isinstance(actual, list), f"{path}: expected a list, got {actual!r}"
        assert len(actual) == len(expected), f"{path}: length {len(actual)} != {len(expected)}"
        for i, (a, e) in enumerate(zip(actual, expected, strict=True)):
            assert_same(a, e, f"{path}[{i}]")
    else:
        assert (
            type(actual) is type(expected) and actual == expected
        ), f"{path}: expected {expected!r}, got {actual!r}"


def same_json(expected: str) -> Callable[[Any], None]:
    """For `se`: the result is a JSON string with the same data."""
    return lambda actual: assert_same(json.loads(actual), json.loads(expected))


def same_data(expected: Any) -> Callable[[Any], None]:
    """
    For `de`, `astuple` and `asdict`: the result has the same data. Libraries return
    different types (a dataclass or a pydantic model, `datetime` or `str`), so both
    sides are converted to the JSON shape first.
    """
    return lambda actual: assert_same(data.plain(actual), data.plain(expected))


def defined_all(actual: Any) -> None:
    """For `codegen`: the result has all the classes of models.py."""
    assert isinstance(actual, SimpleNamespace), f"expected a SimpleNamespace, got {actual!r}"
    for shape, (_, cls) in data.SHAPES.items():
        assert hasattr(actual, cls), f"no class {cls} for {shape}"


# What each case must return, for each shape. The tuple from the standard library is
# the expected tuple.
TESTCASES: dict[str, dict[str, Callable[[Any], None]]] = {
    "se": {s: same_json(data.JSON[s]) for s in data.SHAPES},
    "de": {s: same_data(json.loads(data.JSON[s])) for s in data.SHAPES},
    # Not "generic" and "class-union": pyserde's to_tuple returns dicts, not tuples,
    # for objects in TypeVar fields and in a Union, so it would time a wrong result.
    "astuple": {
        s: same_data(dataclasses.astuple(data.build(s, dc.ns)))
        for s in data.SHAPES
        if s not in ("generic", "class-union")
    },
    "asdict": {s: same_data(json.loads(data.JSON[s])) for s in data.SHAPES},
    # Not a shape: it defines all the classes of models.py at once.
    "codegen": {"all-classes": defined_all},
}


@click.command()
@click.option(
    "-f", "--full", type=bool, is_flag=True, default=False, help="Run full benchmark tests."
)
@click.option("-t", "--test", default="", help="Run specified test case only.")
@click.option(
    "-s",
    "--shape",
    "shapes",
    multiple=True,
    help="Run only this shape. Can be given more than once.",
)
@click.option(
    "-r",
    "--runner",
    "runners",
    multiple=True,
    help="Run only this runner, e.g. pyserde. Can be given more than once.",
)
@click.option(
    "-c",
    "--chart",
    type=bool,
    is_flag=True,
    default=False,
    help="Draw barcharts of benchmark results.",
)
@click.option(
    "-o",
    "--output",
    default="charts",
    callback=lambda _, __, p: Path(p),
    help="Output directory for charts.",
)
@click.option(
    "--json",
    "json_path",
    default=None,
    type=click.Path(dir_okay=False, path_type=Path),
    help="Write the operations per second of each runner to this JSON file.",
)
def main(
    full: bool,
    test: str,
    shapes: tuple[str, ...],
    runners: tuple[str, ...],
    chart: bool,
    output: Path,
    json_path: Path | None,
) -> None:
    """
    bench.py - Benchmarking pyserde and other libraries.
    """
    opt = Opt(full, chart, output, runners)
    if test and test not in TESTCASES:
        raise click.BadParameter(f"choose from {', '.join(TESTCASES)}", param_hint="--test")
    for s in shapes:
        if s not in data.SHAPES:
            raise click.BadParameter(f"choose from {', '.join(data.SHAPES)}", param_hint="--shape")
    tests = (test,) if test else TESTCASES
    results: dict[str, dict[str, float]] = {}
    for test in tests:
        for shape, check in TESTCASES[test].items():
            if shapes and shape not in shapes:
                continue
            bench = run(opt, test, shape, check)
            results[bench.name] = bench.ops
    if json_path:
        json_path.write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()  # pyright: ignore[reportCallIssue]
