from typing import Any, Callable

import pytest

from .common import all_formats, format_name, named_formats

FormatPair = tuple[Callable[..., Any], Callable[..., Any]]


def _format_id(pair: FormatPair) -> str:
    return format_name(pair[0])


@pytest.fixture(params=all_formats, ids=_format_id)
def fmt(request: pytest.FixtureRequest) -> FormatPair:
    """
    A `(serializer, deserializer)` pair, parametrized over every format.

    `def test_x(fmt): se, de = fmt` runs the test once per format.
    """
    return request.param  # type: ignore[no-any-return]


@pytest.fixture(params=named_formats, ids=_format_id)
def named_fmt(request: pytest.FixtureRequest) -> FormatPair:
    """
    Like `fmt`, but only formats that serialize field names (no tuple or msgpack).
    """
    return request.param  # type: ignore[no-any-return]
