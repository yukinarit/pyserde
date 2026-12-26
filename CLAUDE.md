# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/claude-code) when working with code in this repository.

## Project Overview

pyserde is a Python serialization/deserialization library that provides simple yet powerful ways to convert between Python objects and various data formats (JSON, YAML, TOML, MessagePack, etc.) using dataclasses.

## Common Commands

```bash
# Setup and install dependencies
make setup

# Run tests
make test

# Run examples
make examples

# Format code (black)
make fmt

# Run all checks (pre-commit: black, pyright, ruff, mypy)
make check

# Build documentation
make docs

# Run benchmarks
make bench
```

## Development Workflow

1. **Before committing**: Always run `make fmt` and `make check` to ensure code quality
2. **Testing**: Run `make test` to execute the test suite
3. **Examples**: When adding, removing, or renaming examples under `examples/`, update `examples/runner.py` accordingly

## Project Structure

- `serde/` - Main library source code
- `tests/` - Test files
- `examples/` - Example usage files
- `docs/` - Documentation source
- `bench/` - Benchmark code

## Coding Rules

These rules come from past PR reviews.

### Generated code
- pyserde generates `to_dict`/`from_dict` code for each class. To see it, run `uv run python -m serde.inspect <file> <class>`.
- The generated code is a hot path. Don't put checks in a `Renderer` `data` expression, because they run again for every element and multiply with nesting. Do one check in the runtime helper (for example `_from_obj_collection`).
- Generated code is cached per class. Its behavior must not depend on call order, or on which call registered the class first. Pass options through instead of baking them into the class at registration. Also check what happens when `@serialize`/`@deserialize` run twice.
- In deserialization, look up a field with `conv_name()` (after `rename`/`rename_all`), not `name`. Aliases are added to `conv_name()`.
- Watch for infinite recursion with `Any` and with recursive types.

### Types
- A fix must work for top-level types too, like `from_json(list[str], ...)`. `from_dict`, `from_json` and `from_tuple` call `from_obj` directly, without a dataclass field.
- A fix for one container must cover all of them: `list`, `Sequence`, `tuple`, `set`, `frozenset`, `deque`, `Counter`, `dict`. `frozenset` is not a subclass of `set`.
- Unions try each type in order. If a check rejects a value for one type, the union tries the next type, and that type may accept it in a wrong way.
- Don't reject input that worked before. For example, `bytes` is a valid `Sequence[int]`, and msgpack `bin` data uses it.
- `Optional[Foo]` and `Union[None, Foo]` are equal and have the same hash, but union order matters. Don't use a cache (`lru_cache`) on a function that depends on union order unless the order is in the key.
- Use the helpers in `serde.compat` (`get_args`, `get_origin`, `is_opt`, and others) instead of `typing` or `typing_extensions` directly.

### API and errors
- Error messages must say which class and which field is wrong.
- New function arguments for options should be required. A default like `strict=True` makes callers that forget it silently strict.
- Import optional dependencies (orjson, sqlalchemy, numpy, beartype) lazily. Code and tests must work with and without each extra.

## Testing Rules

- Test round trips (`de(T, se(obj)) == obj`) over the format lists in `tests/common.py`, not only JSON or `to_dict`.
- For a fix, also test the related paths: `Optional`, `flatten`, `rename_all`, `deny_unknown_fields`, nested and generic classes.
- A test must not lock in a regression as expected behavior.
- Tests run with the default dependencies, `--extra orjson`, and `--extra sqlalchemy`. CI runs Python 3.11 to 3.15.
- `uv run` can change `uv.lock`. Don't commit `uv.lock` changes that the task doesn't need.

## Reviewing PRs

Use the `/review` skill (`.claude/skills/review/SKILL.md`). Write review comments in simple English: short sentences and common words. For a bug fix, explain the bug with a short example and its real output on `main` and on the PR. Reproduce bugs before you report them.

## Key Technologies

- **Package manager**: uv
- **Testing**: pytest with doctest
- **Linting**: ruff, pyright, mypy
- **Formatting**: black
- **Pre-commit hooks**: Configured via `.pre-commit-config.yaml`
