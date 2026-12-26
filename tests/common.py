import datetime
import decimal
import ipaddress
import itertools
import os
import pathlib
import uuid
from collections.abc import MutableSequence, MutableSet, Sequence, Set
from collections import OrderedDict, defaultdict, deque, Counter
from typing import (
    Any,
    Generic,
    NewType,
    NotRequired,
    Optional,
    TypedDict,
    TypeVar,
    Union,
    Callable,
)
from typing import TypeAlias

import more_itertools
import pytest

from serde import from_dict, from_tuple, serde, to_dict, to_tuple
from serde.json import from_json, to_json
from serde.msgpack import from_msgpack, to_msgpack
from serde.pickle import from_pickle, to_pickle
from serde.toml import from_toml, to_toml
from serde.yaml import from_yaml, to_yaml
from tests import data

FormatFuncs: TypeAlias = list[tuple[Callable[..., Any], Callable[..., Any]]]

format_dict: FormatFuncs = [(to_dict, from_dict)]

format_tuple: FormatFuncs = [(to_tuple, from_tuple)]

format_json: FormatFuncs = [(to_json, from_json)]

format_msgpack: FormatFuncs = [(to_msgpack, from_msgpack)]

format_yaml: FormatFuncs = [(to_yaml, from_yaml)]

format_toml: FormatFuncs = [(to_toml, from_toml)]

format_pickle: FormatFuncs = [(to_pickle, from_pickle)]

all_formats: FormatFuncs = (
    format_dict
    + format_tuple
    + format_json
    + format_msgpack
    + format_yaml
    + format_toml
    + format_pickle
)


def formats_except(*excluded: FormatFuncs) -> FormatFuncs:
    """
    Return `all_formats` without the given formats, e.g. `formats_except(format_toml)`.
    """
    excluded_pairs = [pair for fmt in excluded for pair in fmt]
    return [pair for pair in all_formats if pair not in excluded_pairs]


# Formats that serialize field names, so options like `rename_all` and `alias` apply.
named_formats: FormatFuncs = formats_except(format_tuple, format_msgpack)


def format_name(se: Callable[..., Any]) -> str:
    """
    Short name of a format from its serializer, e.g. `to_json` -> `json`.
    """
    return se.__name__.removeprefix("to_")


def assert_roundtrip(
    obj: Any,
    se: Callable[..., Any],
    de: Callable[..., Any],
    typ: Any = None,
    *,
    expected: Any = None,
    se_kwargs: Optional[dict[str, Any]] = None,
    de_kwargs: Optional[dict[str, Any]] = None,
) -> None:
    """
    Serialize `obj` with `se`, deserialize it as `typ` with `de` and check the result equals `obj`.

    * `typ` defaults to `type(obj)`.
    * If `expected` is given, the serialized value must also equal it.
    """
    if typ is None:
        typ = type(obj)
    fmt = format_name(se)
    serialized = se(obj, **(se_kwargs or {}))
    if expected is not None:
        assert serialized == expected, f"{fmt}: serialized {serialized!r}, expected {expected!r}"
    restored = de(typ, serialized, **(de_kwargs or {}))
    assert restored == obj, f"{fmt}: round trip gave {restored!r}, expected {obj!r}"


T = TypeVar("T")

U = TypeVar("U")

V = TypeVar("V")


@serde
class GenericClass(Generic[T, U]):
    a: T
    b: U


@serde
class Inner(Generic[T]):
    c: T


@serde
class NestedGenericClass(Generic[U, V]):
    a: U
    b: Inner[V]


Filter: TypeAlias = Callable[[Callable[..., Any]], bool]


def no_filter(se: Callable[..., Any]) -> bool:
    return False


def param(val: T, typ: U, filter: Filter = no_filter) -> tuple[T, U, Filter]:
    """
    Create a test parameter

    * `val` is the expected value
    * `typ` is the expected type
    * `filter` takes the serializer and returns True if the format does not support this case.
      `type_format_params` turns such cases into skipped tests.
    """
    return (val, typ, filter)


def toml_not_supported(se: Callable[..., Any]) -> bool:
    return se is to_toml


def yaml_not_supported(se: Callable[..., Any]) -> bool:
    return se is to_yaml


class CommonMovie(TypedDict):
    title: str
    year: int


class CommonPerson(TypedDict):
    name: str
    email: NotRequired[str]


types: list[tuple[Any, Any, Any]] = [
    param(10, int),  # Primitive
    param("foo", str),
    param(100.0, float),
    param(True, bool),
    param(10, Optional[int]),  # Optional
    param(None, Optional[int], toml_not_supported),
    param([1, 2], list[int]),  # Container
    param([1, 2], list),
    param([], list[int]),
    param([1, 2], Sequence[int]),
    param([1, 2], Sequence),
    param([1, 2], MutableSequence[int]),
    param([1, 2], MutableSequence),
    param({1, 2}, set[int], toml_not_supported),
    param({1, 2}, set, toml_not_supported),
    param(set(), set[int], toml_not_supported),
    param(frozenset({1, 2}), frozenset[int], toml_not_supported),
    param(frozenset({1, 2}), Set[int], toml_not_supported),
    param({1, 2}, Set, toml_not_supported),
    param({1, 2}, MutableSet[int], toml_not_supported),
    param({1, 2}, MutableSet, toml_not_supported),
    param((1, 1), tuple[int, int]),
    param((1, 1), tuple),
    param((1, 2, 3), tuple[int, ...]),
    param({"a": 1}, dict[str, int]),
    param({"a": 1}, dict),
    param({"a": 1}, dict),
    param({}, dict[str, int]),
    param({"a": 1}, dict[str, int]),
    param(defaultdict(int, {"a": 1}), defaultdict[str, int]),
    param(defaultdict(list, {"a": [1]}), defaultdict[str, list[int]]),
    param(OrderedDict({"a": 1}), OrderedDict[str, int]),
    param(OrderedDict({"a": [1]}), OrderedDict[str, list[int]]),
    param(deque([1, 2, 3]), deque[int]),  # deque
    param(deque(["a", "b"]), deque[str]),
    param(deque(), deque[int]),
    param(deque([1, "a", 3.0]), deque),
    param(Counter({"a": 1, "b": 2}), Counter[str]),  # Counter
    param(Counter(), Counter[str]),
    param(Counter({"a": 1}), Counter),
    param(data.Pri(10, "foo", 100.0, True), data.Pri),  # dataclass
    param(data.Pri(10, "foo", 100.0, True), Optional[data.Pri]),
    param(None, Optional[data.Pri], toml_not_supported),
    param(data.Recur(data.Recur(None, None, None), None, None), data.Recur, toml_not_supported),
    param(
        data.RecurContainer([data.RecurContainer([], {})], {"c": data.RecurContainer([], {})}),
        data.RecurContainer,
        toml_not_supported,
    ),
    param(data.Init(1), data.Init),
    param(10, NewType("Int", int)),  # NewType
    param({"a": 1}, Any),  # Any
    param(GenericClass[str, int]("foo", 10), GenericClass[str, int]),
    param(NestedGenericClass[str, int]("foo", Inner[int](10)), NestedGenericClass[str, int]),
    param(pathlib.Path("/tmp/foo"), pathlib.Path),  # Extended types
    param(pathlib.Path("/tmp/foo"), Optional[pathlib.Path]),
    param(None, Optional[pathlib.Path], toml_not_supported),
    param(pathlib.PurePath("/tmp/foo"), pathlib.PurePath),
    param(pathlib.PurePosixPath("/tmp/foo"), pathlib.PurePosixPath),
    param(pathlib.PureWindowsPath("C:\\tmp"), pathlib.PureWindowsPath),
    param(uuid.UUID("8f85b32c-a0be-466c-87eb-b7bbf7a01683"), uuid.UUID),
    param(ipaddress.IPv4Address("127.0.0.1"), ipaddress.IPv4Address),
    param(ipaddress.IPv6Address("::1"), ipaddress.IPv6Address),
    param(ipaddress.IPv4Network("127.0.0.0/8"), ipaddress.IPv4Network),
    param(ipaddress.IPv6Network("::/128"), ipaddress.IPv6Network),
    param(ipaddress.IPv4Interface("192.168.1.1/24"), ipaddress.IPv4Interface),
    param(ipaddress.IPv6Interface("::1/128"), ipaddress.IPv6Interface),
    param(decimal.Decimal(10), decimal.Decimal),
    param(datetime.datetime.strptime("Jan 1 2021 1:55PM", "%b %d %Y %I:%M%p"), datetime.datetime),
    param(
        datetime.datetime.strptime("Jan 1 2021 1:55PM", "%b %d %Y %I:%M%p").date(), datetime.date
    ),
    param(
        datetime.datetime.strptime("Jan 1 2021 1:55PM", "%b %d %Y %I:%M%p").time(), datetime.time
    ),
    param({"title": "Inception", "year": 2010}, CommonMovie),  # TypedDict
    param({"name": "Alice"}, CommonPerson),  # TypedDict with a NotRequired key omitted
    param({"name": "Bob", "email": "bob@example.com"}, CommonPerson),
]

# these types can only be instantiated on their corresponding system
if os.name == "posix":
    types.append(param(pathlib.PosixPath("/tmp/foo"), pathlib.PosixPath))
if os.name == "nt":
    types.append(param(pathlib.WindowsPath("C:\\tmp"), pathlib.WindowsPath))

types_combinations: list[Any] = [
    list(more_itertools.flatten(c)) for c in itertools.combinations(types, 2)
]

opt_case: list[dict[str, Union[bool, str]]] = [
    {"reuse_instances_default": False},
    {"reuse_instances_default": False, "rename_all": "camelcase"},
    {"reuse_instances_default": False, "rename_all": "snakecase"},
]


def make_id_from_dict(d: dict[str, Union[bool, str]]) -> str:
    if not d:
        return "none"
    else:
        key = list(d)[0]
        return f"{key}-{d[key]}"


def opt_case_ids() -> list[str]:
    """
    Create parametrize test id
    """
    return list(map(make_id_from_dict, opt_case))


def type_ids() -> list[str]:
    """
    Create parametrize test id
    """
    from serde.compat import typename

    def make_id(pair: tuple[Any, ...]) -> str:
        t, T, _ = pair
        return f"{typename(T)}({t})"

    return list(map(make_id, types))


def type_format_params(formats: FormatFuncs = all_formats) -> list[Any]:
    """
    Cartesian product of `types` and `formats`, for `parametrize("t,T,se,de", ...)`.

    Cases a format does not support are marked as skipped, so they show up in the test report.
    """
    from serde.compat import typename

    params: list[Any] = []
    for val, typ, filter in types:
        for se, de in formats:
            fmt = format_name(se)
            marks = (
                [pytest.mark.skip(reason=f"{typename(typ)} not supported by {fmt}")]
                if filter(se)
                else []
            )
            params.append(
                pytest.param(val, typ, se, de, id=f"{typename(typ)}({val})-{fmt}", marks=marks)
            )
    return params


def type_combinations_ids() -> list[str]:
    """
    Create parametrize test id
    """
    from serde.compat import typename

    def make_id(quad: tuple[Any, ...]) -> str:
        t, T, u, U = quad
        return f"{typename(T)}({t})-{typename(U)}({u})"

    return list(map(make_id, types_combinations))
