# Benchmark

Compares pyserde with plain code, `dataclasses`, and other libraries.

```bash
make setup-bench
make bench                                # pyserde, dataclasses and raw code
cd bench && uv run python bench.py -f     # also other libraries
cd bench && uv run python bench.py -t de  # one case: se, de, astuple or asdict
cd bench && uv run python bench.py -c     # draw charts into bench/charts
```

## Cases

Each case (`se`, `de`, `astuple`, `asdict`) runs with three sizes of data:

- small: one class with 4 primitive fields.
- medium: a class with a list of 50 small objects.
- large: a customer with an address and 20 orders of 3 items each. It has nested
  classes, lists of classes, `Optional`, `Enum`, `datetime`, `float`, and a dict
  with `Union[str, bool, int]` values.

The data is in `data.py`. Each `*_class.py` file defines the same classes for one
library, and `raw.py` has code written by hand.

Before timing, the benchmark checks that each library returns the right data, with
the same types (`True` is not accepted for `1`). Each library is timed 5 times, and
each time calls the function for at least 0.2 seconds. The best time gives the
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
