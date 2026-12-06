"""
compare.py - Compare two benchmark results and print a Markdown report.

Usage: python compare.py base.json head.json
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import click

MARKER = "<!-- pyserde-benchmark -->"

# The runner compared between base and head.
RUNNER = "pyserde"

# A change bigger than this is marked.
THRESHOLD = 0.10

CASES = {
    "se": "Serialize an object to a JSON string (`to_json`).",
    "de": "Deserialize a JSON string to an object (`from_json`).",
    "astuple": "Convert an object to a tuple (`to_tuple`).",
    "asdict": "Convert an object to a dict (`to_dict`).",
}

SIZES = {
    "small": "One class with 4 fields: `int`, `str`, `float`, `bool`.",
    "medium": "A class with a list of 50 small objects.",
    "large": "A customer record with a dict of unions, a list of 100 strings, "
    "and a dict of 5 lists of 50 ints.",
}

RUNNERS = {
    "raw": "Code written by hand, without a library.",
    "dataclass": "`dataclasses.asdict` / `astuple` from the standard library.",
    "pyserde": "pyserde with `@serde` classes. It uses orjson for JSON.",
    "pyserde-nt": "pyserde with `@serde(type_check=disabled)`. It uses orjson for JSON.",
}

# {"se-small": {"number": 10000, "times": {"pyserde": 0.02, ...}}, ...}
Results = dict[str, dict[str, Any]]


def ops(result: dict[str, Any], runner: str) -> float | None:
    """Operations per second, from the number of calls and the best time."""
    t = result["times"].get(runner)
    return result["number"] / t if t else None


def fmt_ops(v: float | None) -> str:
    return "–" if v is None else f"{v:,.0f}"


def fmt_change(c: float) -> str:
    mark = ""
    if c < -THRESHOLD:
        mark = " ⚠️"
    elif c > THRESHOLD:
        mark = " 🚀"
    return f"{c:+.1%}{mark}"


def split(name: str) -> tuple[str, str]:
    case, _, size = name.rpartition("-")
    return case, size


def render_diff(base: Results, head: Results, base_label: str) -> tuple[list[str], list[str]]:
    """Table of pyserde base vs head, and the list of changes over the threshold."""
    rows = []
    notes = []
    for name, head_result in head.items():
        if name not in base:
            continue
        b, h = ops(base[name], RUNNER), ops(head_result, RUNNER)
        if b is None or h is None:
            continue
        c = h / b - 1
        rows.append(f"| `{name}` | {fmt_ops(b)} | {fmt_ops(h)} | {fmt_change(c)} |")
        if abs(c) > THRESHOLD:
            notes.append(f"`{name}` {c:+.0%}")

    table = [
        f"| Case | {base_label} (ops/s) | This PR (ops/s) | Change |",
        "| --- | ---: | ---: | ---: |",
        *rows,
    ]
    return table, notes


def render_libraries(head: Results) -> list[str]:
    """One table per case: ops/s of each library and each size, for the head."""
    lines = []
    for case, desc in CASES.items():
        results = {split(n)[1]: r for n, r in head.items() if split(n)[0] == case}
        if not results:
            continue
        sizes = [s for s in SIZES if s in results]
        runners: list[str] = []
        for r in results.values():
            runners += [n for n in r["times"] if n not in runners]
        lines += [
            f"#### `{case}`: {desc}",
            "",
            "| Library | " + " | ".join(f"{s} (ops/s)" for s in sizes) + " |",
            "| --- |" + " ---: |" * len(sizes),
        ]
        for runner in runners:
            cells = []
            for size in sizes:
                v = ops(results[size], runner)
                ref = ops(results[size], "pyserde")
                best = max(ops(results[size], n) or 0 for n in runners if n != "raw")
                text = fmt_ops(v)
                if v is not None and ref and runner != "pyserde":
                    text += f" ({v / ref:.2f}x)"
                if v is not None and v == best:
                    text = f"**{text}**"
                cells.append(text)
            lines.append(f"| {runner} | " + " | ".join(cells) + " |")
        lines.append("")
    return lines


def render(base: Results, head: Results, base_label: str) -> str:
    diff, notes = render_diff(base, head, base_label)
    lines = [MARKER, "## Benchmark", ""]
    if notes:
        lines.append(f"Changes of more than {THRESHOLD:.0%}: " + ", ".join(notes))
    else:
        lines.append(f"pyserde: no change of more than {THRESHOLD:.0%} from {base_label}.")
    lines += [
        "",
        f"### pyserde: this PR vs {base_label}",
        "",
        "Operations per second, from the best of 5 runs (higher is better). "
        f"⚠️ = more than {THRESHOLD:.0%} slower, 🚀 = more than {THRESHOLD:.0%} faster. "
        "CI runners are noisy, so small changes can be noise.",
        "",
        *diff,
        "",
        "<details><summary>Other libraries (this PR)</summary>",
        "",
        "Operations per second (higher is better). `(1.20x)` = 1.2 times as fast as pyserde. "
        "**Bold** = the fastest library (not counting `raw`). "
        "A library that has no API for a case is not listed in it.",
        "",
        *render_libraries(head),
        "</details>",
        "",
        "<details><summary>About the cases</summary>",
        "",
        "Cases:",
        "",
        *[f"- `{k}`: {v}" for k, v in CASES.items()],
        "",
        "Sizes:",
        "",
        *[f"- `{k}`: {v}" for k, v in SIZES.items()],
        "",
        "Runners:",
        "",
        *[f"- `{k}`: {v}" for k, v in RUNNERS.items()],
        "- Others: the library of the same name. For JSON, `raw`, `dataclass`, `attrs`, "
        "`cattrs`, `mashumaro` and `marshmallow` use the standard `json` module, "
        "and pydantic uses its own parser.",
        "",
        "Code: [`bench/`](https://github.com/yukinarit/pyserde/tree/main/bench)",
        "",
        "</details>",
    ]
    return "\n".join(lines) + "\n"


@click.command()
@click.argument("base", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.argument("head", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--base-label", default="base", help="Name of BASE in the report.")
def main(base: Path, head: Path, base_label: str) -> None:
    """
    Compare BASE and HEAD results written by `bench.py --json`.
    """
    b, h = json.loads(base.read_text()), json.loads(head.read_text())
    click.echo(render(b, h, base_label), nl=False)


if __name__ == "__main__":
    main()  # pyright: ignore[reportCallIssue]
