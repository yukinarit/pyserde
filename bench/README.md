# Benchmark

Compares pyserde with plain code, `dataclasses`, and other libraries.

```bash
make setup-bench
make bench                                # pyserde, dataclasses and raw code
cd bench && uv run python bench.py -f     # also other libraries
cd bench && uv run python bench.py -t de  # one case: se, de, astuple, asdict or codegen
cd bench && uv run python bench.py -c     # draw charts into bench/charts
```

## Cases

Each case (`se`, `de`, `astuple`, `asdict`, `codegen`) runs with each shape of data.
`codegen` defines the classes of the shape (its class and the classes in it, see
`SHAPE_CLASSES` in `models.py`) with the library's decorator or base class, so it
times the code that pyserde, mashumaro or pydantic make for each class. A shape tests
one kind of type:

| Shape | Data |
| --- | --- |
| `primitive` | `int`, `str`, `float` and `bool` fields |
| `container` | `list`, `dict` and `tuple` of primitives |
| `optional` | `Optional` fields, half of them `None` |
| `union` | `Union[int, str]` and `Union[str, bool, int]` |
| `enum` | `Enum` fields, in a list and a dict too |
| `datetime` | `datetime` and `date` fields, and lists of them |
| `nested` | classes in classes, 3 levels |
| `list-of-classes` | a list of 50 objects |
| `generic` | `Page[Item]`, a `Generic[T]` class |
| `realworld` | a customer with 20 orders: all of the above together |
| `class-union` | `Union[Cat, Dog]` of classes, untagged, told apart by a `Literal` field |
| `set-deque` | `set`, `frozenset` and `deque` |
| `stdlib-types` | `UUID`, `Decimal` and `Path` |
| `literal` | `Literal` of `str` and of `int`, in a list and a dict too |

The classes are in `models.py`, defined once for all libraries: each `*_class.py`
file makes them with its library's decorator or base class. The data is in `data.py`,
and `raw.py` has code written by hand.

```bash
cd bench && uv run python bench.py -s nested -s generic  # only some shapes
cd bench && uv run python bench.py -r pyserde            # only some runners
```

Before timing, the benchmark checks that each library returns the right data, with
the same types (`True` is not accepted for `1`). Each library is timed 5 times, and
each time calls the function for at least 0.1 seconds. The best time gives the
operations per second.

## Compare two versions

`--json` writes the operations per second of each runner. `compare.py` compares two of these files.

```bash
cd bench
PYTHONPATH=/path/to/old/pyserde uv run python bench.py --json base.json
uv run python bench.py --json head.json
uv run python compare.py base.json head.json
```

pyserde is pure Python, so `PYTHONPATH` makes the benchmark load another copy of pyserde.

The benchmark installs pyserde with the `orjson` extra, so pyserde uses orjson for JSON.

## CI

For each PR that changes pyserde, `.github/workflows/bench.yml` runs this comparison
between the base branch and the PR, and runs all other libraries for the PR. It posts
the result as a PR comment, and updates the same comment on each new commit.
For PRs from forks and Dependabot, `.github/workflows/bench-comment.yml` posts it,
because their run has only read access.
CI runners are noisy, so small changes can be noise.
