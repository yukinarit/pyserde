# Benchmark

Compares pyserde with plain code, `dataclasses`, and other libraries.

```bash
make setup-bench
make bench                                # pyserde, dataclasses and raw code
cd bench && uv run python bench.py -f     # also other libraries
cd bench && uv run python bench.py -t de  # one case: se, de, astuple or asdict
cd bench && uv run python bench.py -c     # draw charts into bench/charts
```

## Compare two versions

`--json` writes the best time of each runner. `compare.py` compares two of these files.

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
