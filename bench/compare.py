"""
compare.py - Compare two benchmark results and print a Markdown report.

Usage: python compare.py base.json head.json
"""

from __future__ import annotations

import json
from pathlib import Path

import click
from data import SHAPES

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
    "codegen": "Define all the classes of the benchmark (the code a library makes per class).",
}

RUNNERS = {
    "raw": "Code written by hand, without a library.",
    "dataclass": "`dataclasses.asdict` / `astuple` from the standard library.",
    "pyserde": "pyserde with `@serde` classes. It uses orjson for JSON.",
    "pyserde-nt": "pyserde with `@serde(type_check=disabled)`. It uses orjson for JSON.",
    "pyserde-dataclass": (
        "pyserde with plain `@dataclass` classes, without `@serde`. It uses orjson for JSON."
    ),
}

# Operations per second: {"se-primitive": {"pyserde": 480000.0, ...}, ...}
Results = dict[str, dict[str, float]]


def ops(result: dict[str, float], runner: str) -> float | None:
    return result.get(runner)


def fmt_ops(v: float | None) -> str:
    return "–" if v is None else f"{v:,.0f}"


def fmt_short(v: float) -> str:
    """1234567 -> 1.23M, 81734 -> 81.7k, 1000000 -> 1.00M: 3 significant digits."""
    unit = ""
    for u, n in (("M", 1e6), ("k", 1e3)):
        if v >= n:
            v, unit = v / n, u
            break
    digits = 0 if v >= 100 else 1 if v >= 10 else 2
    return f"{v:.{digits}f}{unit}"


def fmt_change(c: float) -> str:
    mark = ""
    if c < -THRESHOLD:
        mark = " ⚠️"
    elif c > THRESHOLD:
        mark = " 🚀"
    return f"{c:+.1%}{mark}"


def split(name: str) -> tuple[str, str]:
    case, _, shape = name.partition("-")
    return case, shape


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
    """One table per case: ops/s of each library (columns) for each shape (rows)."""
    lines = []
    for case, desc in CASES.items():
        results = {split(n)[1]: r for n, r in head.items() if split(n)[0] == case}
        if not results:
            continue
        runners: list[str] = []
        for r in results.values():
            runners += [n for n in r if n not in runners]
        lines += [
            f"#### `{case}`: {desc}",
            "",
            "| Shape | " + " | ".join(runners) + " |",
            "| --- |" + " ---: |" * len(runners),
        ]
        # codegen has one row, "all-classes", which is not a shape.
        for shape in [s for s in SHAPES if s in results] + [s for s in results if s not in SHAPES]:
            result = results[shape]
            ref = result.get("pyserde")
            best = max(v for n, v in result.items() if n != "raw")
            cells = []
            for runner in runners:
                v = result.get(runner)
                if v is None:
                    cells.append("–")
                    continue
                text = fmt_short(v)
                if ref and runner != "pyserde":
                    text += f" ({v / ref:.2f}x)"
                if v == best:
                    text = f"**{text}**"
                cells.append(text)
            lines.append(f"| `{shape}` | " + " | ".join(cells) + " |")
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
        "`–` or a missing column = the library has no API for it. "
        "`astuple` has no `generic` row: pyserde's `to_tuple` gives a wrong result for it.",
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
        "Shapes:",
        "",
        *[f"- `{k}`: {v}" for k, (v, _) in SHAPES.items()],
        "",
        "Runners:",
        "",
        *[f"- `{k}`: {v}" for k, v in RUNNERS.items()],
        "- Others: the library of the same name. For JSON, `raw`, `dataclass`, `attrs`, "
        "`cattrs`, `mashumaro` and `marshmallow` use the standard `json` module, "
        "and pydantic uses its own parser.",
        "- marshmallow has no `Union` field, so it does not check `Union` values.",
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
