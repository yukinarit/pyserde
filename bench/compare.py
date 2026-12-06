"""
compare.py - Compare two benchmark results and print a Markdown report.

Usage: python compare.py base.json head.json
"""

from __future__ import annotations

import json
from pathlib import Path

import click

MARKER = "<!-- pyserde-benchmark -->"

# Runners shown in the report. "raw" does not use pyserde, so its change shows
# how noisy the machine was.
RUNNERS = ("pyserde", "pyserde-nt", "raw")

# A change bigger than this is marked.
THRESHOLD = 0.10

Results = dict[str, dict[str, float]]


def change(base: float, head: float) -> float:
    return (head - base) / base


def fmt_change(c: float, marked: bool) -> str:
    mark = ""
    if marked and c > THRESHOLD:
        mark = " ⚠️"
    elif marked and c < -THRESHOLD:
        mark = " 🚀"
    return f"{c:+.1%}{mark}"


def fmt_time(sec: float) -> str:
    return f"{sec * 1000:.3f}"


def render(base: Results, head: Results) -> str:
    rows = []
    slower = []
    faster = []
    for case, head_times in head.items():
        base_times = base.get(case, {})
        for runner in RUNNERS:
            if runner not in head_times or runner not in base_times:
                continue
            b, h = base_times[runner], head_times[runner]
            c = change(b, h)
            is_pyserde = runner != "raw"
            rows.append(
                f"| {case} | {runner} | {fmt_time(b)} | {fmt_time(h)} | {fmt_change(c, is_pyserde)} |"
            )
            if is_pyserde:
                if c > THRESHOLD:
                    slower.append(f"`{case}` ({runner})")
                elif c < -THRESHOLD:
                    faster.append(f"`{case}` ({runner})")

    lines = [MARKER, "## Benchmark", ""]
    if slower:
        lines.append(f"⚠️ More than {THRESHOLD:.0%} slower: {', '.join(slower)}")
    if faster:
        lines.append(f"🚀 More than {THRESHOLD:.0%} faster: {', '.join(faster)}")
    if not slower and not faster:
        lines.append(f"No change of more than {THRESHOLD:.0%}.")
    lines += [
        "",
        "<details><summary>Results</summary>",
        "",
        "Best of 5 timeit runs, total ms for each run (lower is better). "
        "`raw` does not use pyserde, so its change shows the noise of the CI runner.",
        "",
        "| Case | Runner | Base | PR | Change |",
        "| --- | --- | ---: | ---: | ---: |",
        *rows,
        "",
        "</details>",
    ]
    return "\n".join(lines) + "\n"


@click.command()
@click.argument("base", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.argument("head", type=click.Path(exists=True, dir_okay=False, path_type=Path))
def main(base: Path, head: Path) -> None:
    """
    Compare BASE and HEAD results written by `bench.py --json`.
    """
    click.echo(render(json.loads(base.read_text()), json.loads(head.read_text())), nl=False)


if __name__ == "__main__":
    main()  # pyright: ignore[reportCallIssue]
