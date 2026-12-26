"""
Compatibility layer which handles mostly differences of `typing` module between python versions.
"""

import dataclasses
import datetime
import decimal
import enum
import functools
import ipaddress
import itertools
import pathlib
import types
import uuid
import typing
import typing_extensions
from collections import defaultdict, deque, Counter, OrderedDict
from collections.abc import Callable, Hashable, Iterator, Sequence, MutableSequence
from collections.abc import Mapping, MutableMapping, Set, MutableSet
from dataclasses import is_dataclass
from typing import TypeVar, Generic, Any, ClassVar, Optional, NewType, Union, TypeGuard, ParamSpec

# `typing_extensions.TypeAliasType` isn't always an alias to `typing.TypeAliasType`
# depending on certain versions of `typing_extensions` and python.
_PEP695_TYPES: tuple[type, ...]
if hasattr(typing, "TypeAliasType"):
    _PEP695_TYPES = (typing_extensions.TypeAliasType, typing.TypeAliasType)
else:
    _PEP695_TYPES = (typing_extensions.TypeAliasType,)


def _typeddict_qualifiers(*names: str) -> tuple[Any, ...]:
    """
    Collect the named TypedDict item qualifiers from both `typing` and `typing_extensions`.

    As with the PEP695 types above, the two spellings aren't always the same object, and
    `typing.ReadOnly` only exists from python 3.13.
    """
    return tuple(
        {
            qualifier
            for module in (typing, typing_extensions)
            for name in names
            if (qualifier := getattr(module, name, None)) is not None
        }
    )


# PEP 655 `Required`/`NotRequired` and PEP 705 `ReadOnly` qualifiers for TypedDict items.
_TYPEDDICT_QUALIFIERS: tuple[Any, ...] = _typeddict_qualifiers(
    "Required", "NotRequired", "ReadOnly"
)
_READONLY_QUALIFIERS: tuple[Any, ...] = _typeddict_qualifiers("ReadOnly")
_REQUIRED_QUALIFIERS: tuple[Any, ...] = _typeddict_qualifiers("Required")
_NOTREQUIRED_QUALIFIERS: tuple[Any, ...] = _typeddict_qualifiers("NotRequired")


# Lazy SQLAlchemy imports to improve startup time


# Lazy SQLAlchemy import wrapper to improve startup time
def _is_sqlalchemy_inspectable(subject: Any) -> bool:
    from .sqlalchemy import is_sqlalchemy_inspectable

    return is_sqlalchemy_inspectable(subject)


def get_np_origin(tp: type[Any]) -> Any | None:
    return None


def get_np_args(tp: type[Any]) -> tuple[Any, ...]:
    return ()


__all__: list[str] = []

T = TypeVar("T")


StrSerializableTypes = (
    decimal.Decimal,
    pathlib.Path,
    pathlib.PosixPath,
    pathlib.WindowsPath,
    pathlib.PurePath,
    pathlib.PurePosixPath,
    pathlib.PureWindowsPath,
    uuid.UUID,
    ipaddress.IPv4Address,
    ipaddress.IPv6Address,
    ipaddress.IPv4Network,
    ipaddress.IPv6Network,
    ipaddress.IPv4Interface,
    ipaddress.IPv6Interface,
)
""" List of standard types (de)serializable to str """

DateTimeTypes = (datetime.date, datetime.time, datetime.datetime)
""" List of datetime types """


@dataclasses.dataclass(unsafe_hash=True)
class _WithTagging(Generic[T]):
    """
    Intermediate data structure for (de)serializaing Union without dataclass.
    """

    inner: T
    """ Union type .e.g Union[Foo,Bar] passed in from_obj. """
    tagging: Any
    """ Union Tagging """


class SerdeError(Exception):
    """
    Serde error class.
    """


@dataclasses.dataclass
class UserError(Exception):
    """
    Error from user code e.g. __post_init__.
    """

    inner: Exception


class SerdeSkip(Exception):
    """
    Skip a field in custom (de)serializer.
    """


def is_hashable(typ: Any) -> TypeGuard[Hashable]:
    """
    Test is an object hashable
    """
    try:
        hash(typ)
    except TypeError:
        return False
    return True


P = ParamSpec("P")


def cache(f: Callable[P, T]) -> Callable[P, T]:
    """
    Wrapper for `functools.cache` to avoid `Hashable` related type errors.
    """

    def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
        return f(*args, **kwargs)

    return functools.cache(wrapper)  # type: ignore


@cache
def get_origin(typ: Any) -> Any | None:
    """
    Provide `get_origin` that works in all python versions.
    """
    return typing.get_origin(typ) or get_np_origin(typ)


@cache
def get_args(typ: type[Any]) -> tuple[Any, ...]:
    """
    Provide `get_args` that works in all python versions.
    """
    return typing.get_args(typ) or get_np_args(typ)


@cache
def typename(typ: Any, with_typing_module: bool = False) -> str:
    """
    >>> from typing import Any
    >>> typename(int)
    'int'
    >>> class Foo: pass
    >>> typename(Foo)
    'Foo'
    >>> typename(list[Foo])
    'list[Foo]'
    >>> typename(dict[str, Foo])
    'dict[str, Foo]'
    >>> typename(tuple[int, str, Foo, list[int], dict[str, Foo]])
    'tuple[int, str, Foo, list[int], dict[str, Foo]]'
    >>> typename(Optional[list[Foo]])
    'Optional[list[Foo]]'
    >>> typename(Union[Optional[Foo], list[Foo], Union[str, int]])
    'Union[Optional[Foo], list[Foo], str, int]'
    >>> typename(set[Foo])
    'set[Foo]'
    >>> typename(Any)
    'Any'
    """
    mod = "typing." if with_typing_module else ""
    thisfunc = functools.partial(typename, with_typing_module=with_typing_module)
    if is_opt(typ):
        args = type_args(typ)
        if args:
            return f"{mod}Optional[{thisfunc(type_args(typ)[0])}]"
        else:
            return f"{mod}Optional"
    elif is_union(typ):
        args = union_args(typ)
        if args:
            return f'{mod}Union[{", ".join([thisfunc(e) for e in args])}]'
        else:
            return f"{mod}Union"
    elif is_list(typ):
        args = type_args(typ)
        if args:
            et = thisfunc(args[0])
            return f"{mod}list[{et}]"
        else:
            return f"{mod}list"
    elif is_set(typ):
        args = type_args(typ)
        if args:
            et = thisfunc(args[0])
            return f"{mod}set[{et}]"
        else:
            return f"{mod}set"
    elif is_dict(typ):
        args = type_args(typ)
        if args and len(args) == 2:
            kt = thisfunc(args[0])
            vt = thisfunc(args[1])
            return f"{mod}dict[{kt}, {vt}]"
        else:
            return f"{mod}dict"
    elif is_deque(typ):
        args = type_args(typ)
        if args:
            et = thisfunc(args[0])
            return f"deque[{et}]"
        else:
            return "deque"
    elif is_counter(typ):
        args = type_args(typ)
        if args:
            et = thisfunc(args[0])
            return f"Counter[{et}]"
        else:
            return "Counter"
    elif is_tuple(typ):
        args = type_args(typ)
        if args:
            return f'{mod}tuple[{", ".join([thisfunc(e) for e in args])}]'
        else:
            return f"{mod}tuple"
    elif is_generic(typ):
        origin = get_origin(typ)
        if origin is None:
            raise SerdeError("Could not extract origin class from generic class")

        if not isinstance(origin.__name__, str):
            raise SerdeError("Name of generic class is not string")

        return origin.__name__

    elif is_literal(typ):
        args = type_args(typ)
        if not args:
            raise TypeError("Literal type requires at least one literal argument")
        return f'Literal[{", ".join(stringify_literal(e) for e in args)}]'
    elif typ is Any:
        return f"{mod}Any"
    elif is_ellipsis(typ):
        return "..."
    else:
        # Get super type for NewType
        inner = getattr(typ, "__supertype__", None)
        if inner:
            return typename(inner)

        name: str | None = getattr(typ, "_name", None)
        if name:
            return name
        else:
            name = getattr(typ, "__name__", None)
            if isinstance(name, str):
                return name
            else:
                raise SerdeError(f"Could not get a type name from: {typ}")


def stringify_literal(v: Any) -> str:
    if isinstance(v, str):
        return f"'{v}'"
    else:
        return str(v)


def type_args(typ: Any) -> tuple[type[Any], ...]:
    """
    Wrapper to suppress type error for accessing private members.
    """
    try:
        args: tuple[type[Any, ...]] | None = typ.__args__  # type: ignore
    except AttributeError:
        return get_args(typ)

    # Some typing objects expose __args__ as a member_descriptor (e.g. typing.Union),
    # which isn't iterable. Fall back to typing.get_args in that case.
    if isinstance(args, tuple):
        return args
    return get_args(typ)


def union_args(typ: Any) -> tuple[type[Any], ...]:
    if not is_union(typ):
        raise TypeError(f"{typ} is not Union")
    args = type_args(typ)
    if len(args) == 1:
        return (args[0],)
    it = iter(args)
    types = []
    for i1, i2 in itertools.zip_longest(it, it):
        if not i2:
            types.append(i1)
        elif is_none(i2):
            types.append(Optional[i1])  # noqa: UP045
        else:
            types.extend((i1, i2))
    return tuple(types)


def dataclass_fields(cls: type[Any]) -> Iterator[dataclasses.Field]:  # type: ignore
    raw_fields = dataclasses.fields(cls)

    try:
        # this resolves types when string forward reference
        # or PEP 563: "from __future__ import annotations" are used
        resolved_hints = typing.get_type_hints(cls)
    except Exception as e:
        raise SerdeError(
            f"Failed to resolve type hints for {typename(cls)}:\n"
            f"{e.__class__.__name__}: {e}\n\n"
            f"If you are using forward references make sure you are calling deserialize & "
            "serialize after all classes are globally visible."
        ) from e

    for f in raw_fields:
        real_type = resolved_hints.get(f.name)
        if real_type is not None:
            f.type = real_type
            if is_generic(real_type) and _is_sqlalchemy_inspectable(cls):
                f.type = get_args(real_type)[0]

    return iter(raw_fields)


TypeLike = type[Any] | typing.Any


def iter_types(cls: type[Any], skip_metadata_key: str | None = None) -> list[type[Any]]:
    """
    Iterate field types recursively.

    Dataclass fields that have `skip_metadata_key` in their metadata are not traversed.
    """
    lst: set[type[Any] | Any] = set()

    def recursive(cls: type[Any] | Any) -> None:
        if typing.get_origin(cls) is typing.Annotated:
            recursive(typing.get_args(cls)[0])
            return

        if cls in lst:
            return

        if is_dataclass(cls):
            lst.add(cls)
            if isinstance(cls, type):
                for f in dataclass_fields(cls):
                    if f.metadata.get("serde_skip"):
                        continue
                    if skip_metadata_key and f.metadata.get(skip_metadata_key):
                        continue
                    recursive(f.type)
        elif isinstance(cls, str):
            lst.add(cls)
        elif is_opt(cls):
            lst.add(Optional)
            args = type_args(cls)
            if args:
                recursive(args[0])
        elif is_union(cls):
            lst.add(Union)
            for arg in type_args(cls):
                recursive(arg)
        elif is_list(cls):
            lst.add(list)
            args = type_args(cls)
            if args:
                recursive(args[0])
        elif is_set(cls):
            lst.add(set)
            args = type_args(cls)
            if args:
                recursive(args[0])
        elif is_deque(cls) or is_counter(cls):
            lst.add(deque if is_deque(cls) else Counter)
            args = type_args(cls)
            if args:
                recursive(args[0])
        elif is_tuple(cls):
            lst.add(tuple)
            for arg in type_args(cls):
                recursive(arg)
        elif is_typeddict(cls):
            # Must precede is_dict, since a TypedDict is a subclass of dict.
            lst.add(cls)
            for value_type in typeddict_value_types(cls):
                recursive(value_type)
        elif is_dict(cls):
            lst.add(dict)
            args = type_args(cls)
            if args and len(args) >= 2:
                recursive(args[0])
                recursive(args[1])
        elif is_pep695_type_alias(cls):
            recursive(get_pep695_type_alias_value(cls))
        elif is_new_type_container(cls):
            recursive(cls.__supertype__)
        elif is_generic(cls):
            lst.add(cls)
            origin = get_dataclass_type(cls)
            if origin is not None:
                recursive(origin)
        else:
            lst.add(cls)

    recursive(cls)
    return list(lst)


def iter_unions(cls: TypeLike, skip_metadata_key: str | None = None) -> list[TypeLike]:
    """
    Iterate over all unions that are used in the dataclass

    Dataclass fields that have `skip_metadata_key` in their metadata are not traversed.
    This is used to skip fields that have a custom field (de)serializer, because the
    generated code never uses union functions for them.
    """
    lst: list[TypeLike] = []
    stack: list[TypeLike] = []  # To prevent infinite recursion

    def recursive(cls: TypeLike) -> None:
        if typing.get_origin(cls) is typing.Annotated:
            recursive(typing.get_args(cls)[0])
            return

        if cls in stack:
            return

        if is_union(cls):
            lst.append(cls)
            for arg in type_args(cls):
                recursive(arg)
        elif is_pep695_type_alias(cls):
            recursive(get_pep695_type_alias_value(cls))
        elif is_new_type_container(cls):
            recursive(cls.__supertype__)
        elif is_dataclass(cls):
            stack.append(cls)
            if isinstance(cls, type):
                for f in dataclass_fields(cls):
                    if f.metadata.get("serde_skip"):
                        continue
                    if skip_metadata_key and f.metadata.get(skip_metadata_key):
                        continue
                    recursive(f.type)
            stack.pop()
        elif is_opt(cls):
            args = type_args(cls)
            if args:
                recursive(args[0])
        elif is_list(cls) or is_set(cls) or is_deque(cls) or is_counter(cls):
            args = type_args(cls)
            if args:
                recursive(args[0])
        elif is_tuple(cls):
            for arg in type_args(cls):
                recursive(arg)
        elif is_typeddict(cls):
            # Must precede is_dict, since a TypedDict is a subclass of dict.
            stack.append(cls)
            for value_type in typeddict_value_types(cls):
                recursive(value_type)
            stack.pop()
        elif is_dict(cls):
            args = type_args(cls)
            if args and len(args) >= 2:
                recursive(args[0])
                recursive(args[1])
        elif is_generic(cls):
            origin = get_dataclass_type(cls)
            if origin is not None:
                recursive(origin)

    recursive(cls)
    return lst


def iter_literals(cls: type[Any], skip_metadata_key: str | None = None) -> list[TypeLike]:
    """
    Iterate over all literals that are used in the dataclass.

    Dataclass fields that have `skip_metadata_key` in their metadata are not traversed.
    """
    lst: set[type[Any] | Any] = set()
    stack: list[TypeLike] = []  # To prevent infinite recursion

    def recursive(cls: type[Any] | Any) -> None:
        if typing.get_origin(cls) is typing.Annotated:
            recursive(typing.get_args(cls)[0])
            return

        if cls in stack:
            return

        if is_literal(cls):
            lst.add(cls)
        elif is_union(cls):
            for arg in type_args(cls):
                recursive(arg)
        elif is_pep695_type_alias(cls):
            recursive(get_pep695_type_alias_value(cls))
        elif is_new_type_container(cls):
            recursive(cls.__supertype__)
        elif is_dataclass(cls):
            stack.append(cls)
            if isinstance(cls, type):
                for f in dataclass_fields(cls):
                    if f.metadata.get("serde_skip"):
                        continue
                    if skip_metadata_key and f.metadata.get(skip_metadata_key):
                        continue
                    recursive(f.type)
            stack.pop()
        elif is_opt(cls):
            args = type_args(cls)
            if args:
                recursive(args[0])
        elif is_list(cls) or is_set(cls) or is_deque(cls) or is_counter(cls):
            args = type_args(cls)
            if args:
                recursive(args[0])
        elif is_tuple(cls):
            for arg in type_args(cls):
                recursive(arg)
        elif is_typeddict(cls):
            # Must precede is_dict, since a TypedDict is a subclass of dict.
            stack.append(cls)
            for value_type in typeddict_value_types(cls):
                recursive(value_type)
            stack.pop()
        elif is_dict(cls):
            args = type_args(cls)
            if args and len(args) >= 2:
                recursive(args[0])
                recursive(args[1])
        elif is_generic(cls):
            origin = get_dataclass_type(cls)
            if origin is not None:
                recursive(origin)

    recursive(cls)
    return list(lst)


@cache
def is_union(typ: Any) -> bool:
    """
    Test if the type is `typing.Union`.

    >>> is_union(Union[int, str])
    True
    """

    try:
        # When `_WithTagging` is received, it will check inner type.
        if isinstance(typ, _WithTagging):
            return is_union(typ.inner)
    except Exception:
        pass

    return _is_union_type(typ)


def _is_union_type(typ: Any) -> bool:
    """
    Test if the type is `typing.Union` (bare or subscripted) or a PEP 604 union e.g. `str | int`.
    """
    return typ is Union or typing.get_origin(typ) is Union or isinstance(typ, types.UnionType)


# Not memoized: the result depends on the order of the union arguments
# (``args[0]`` must be non-None and ``args[1]`` must be None), but ``Union``
# hashes and compares equal regardless of that order, so a cache would return
# the first-seen answer for both ``Optional[int]`` and ``Union[None, int]``.
def is_opt(typ: Any) -> bool:
    """
    Test if the type is `typing.Optional`.

    >>> is_opt(Optional[int])
    True
    >>> is_opt(Optional)
    True
    >>> is_opt(None.__class__)
    False
    """

    args = type_args(typ)
    if args:
        return _is_union_type(typ) and len(args) == 2 and not is_none(args[0]) and is_none(args[1])
    else:
        return typ is Optional


@cache
def is_bare_opt(typ: Any) -> bool:
    """
    Test if the type is `typing.Optional` without type args.
    >>> is_bare_opt(Optional[int])
    False
    >>> is_bare_opt(Optional)
    True
    >>> is_bare_opt(None.__class__)
    False
    """
    return not type_args(typ) and typ is Optional


def get_dataclass_type(typ: Any) -> type[Any] | None:
    """
    Return the underlying dataclass type for ``typ`` if it is a dataclass
    class or a subscripted generic dataclass (e.g. ``Foo[T]``), else ``None``.
    """
    if isinstance(typ, type) and is_dataclass(typ):
        return typ
    if is_generic(typ):
        origin = get_origin(typ)
        if isinstance(origin, type) and is_dataclass(origin):
            return origin
    return None


# Not memoized: like ``is_opt``, the result depends on the order of union
# arguments even though ``Optional[T]`` and ``Union[None, T]`` compare equal.
def is_opt_dataclass(typ: Any) -> bool:
    """
    Test if the type is optional dataclass.

    >>> is_opt_dataclass(Optional[int])
    False
    >>> @dataclasses.dataclass
    ... class Foo:
    ...     pass
    >>> is_opt_dataclass(Foo)
    False
    >>> is_opt_dataclass(Optional[Foo])
    True
    """
    args = get_args(typ)
    return is_opt(typ) and len(args) > 0 and get_dataclass_type(args[0]) is not None


@cache
def is_list(typ: type[Any]) -> bool:
    """
    Test if the type is `list`, `collections.abc.Sequence`, or `collections.abc.MutableSequence`.

    >>> is_list(list[int])
    True
    >>> is_list(list)
    True
    >>> is_list(Sequence[int])
    True
    >>> is_list(Sequence)
    True
    >>> is_list(MutableSequence[int])
    True
    >>> is_list(MutableSequence)
    True
    """
    origin = get_origin(typ)
    if origin is None:
        return typ in (list, Sequence, MutableSequence)
    return origin in (list, Sequence, MutableSequence)


@cache
def is_bare_list(typ: type[Any]) -> bool:
    """
    Test if the type is `list`/`collections.abc.Sequence`/`collections.abc.MutableSequence`
    without type args.

    >>> is_bare_list(list[int])
    False
    >>> is_bare_list(list)
    True
    >>> is_bare_list(Sequence[int])
    False
    >>> is_bare_list(Sequence)
    True
    >>> is_bare_list(MutableSequence[int])
    False
    >>> is_bare_list(MutableSequence)
    True
    """
    origin = get_origin(typ)
    if origin in (list, Sequence, MutableSequence):
        return not type_args(typ)
    return typ in (list, Sequence, MutableSequence)


@cache
def is_tuple(typ: Any) -> bool:
    """
    Test if the type is tuple.
    """
    try:
        return issubclass(get_origin(typ), tuple)  # type: ignore
    except TypeError:
        return typ is tuple


@cache
def is_bare_tuple(typ: type[Any]) -> bool:
    """
    Test if the type is tuple without type args.

    >>> is_bare_tuple(tuple[int, str])
    False
    >>> is_bare_tuple(tuple)
    True
    """
    return typ is tuple


@cache
def is_variable_tuple(typ: type[Any]) -> bool:
    """
    Test if the type is a variable length of tuple tuple[T, ...]`.

    >>> is_variable_tuple(tuple[int, ...])
    True
    >>> is_variable_tuple(tuple[int, bool])
    False
    >>> is_variable_tuple(tuple[()])
    False
    """
    istuple = is_tuple(typ) and not is_bare_tuple(typ)
    args = get_args(typ)
    return istuple and len(args) == 2 and is_ellipsis(args[1])


@cache
def is_set(typ: type[Any]) -> bool:
    """
    Test if the type is set-like.

    >>> is_set(set[int])
    True
    >>> is_set(set)
    True
    >>> is_set(frozenset[int])
    True
    >>> from collections.abc import Set, MutableSet
    >>> is_set(Set[int])
    True
    >>> is_set(Set)
    True
    >>> is_set(MutableSet[int])
    True
    >>> is_set(MutableSet)
    True
    """
    try:
        return issubclass(get_origin(typ), (set, frozenset, Set, MutableSet))  # type: ignore[arg-type]
    except TypeError:
        return typ in (set, frozenset, Set, MutableSet)


@cache
def is_bare_set(typ: type[Any]) -> bool:
    """
    Test if the type is `set`/`frozenset`/`Set`/`MutableSet` without type args.

    >>> is_bare_set(set[int])
    False
    >>> is_bare_set(set)
    True
    >>> from collections.abc import Set, MutableSet
    >>> is_bare_set(Set)
    True
    >>> is_bare_set(MutableSet)
    True
    """
    origin = get_origin(typ)
    if origin in (set, frozenset, Set, MutableSet):
        return not type_args(typ)
    return typ in (set, frozenset, Set, MutableSet)


@cache
def is_frozen_set(typ: type[Any]) -> bool:
    """
    Test if the type is `frozenset`.

    >>> is_frozen_set(frozenset[int])
    True
    >>> is_frozen_set(set)
    False
    """
    try:
        return issubclass(get_origin(typ), frozenset)  # type: ignore
    except TypeError:
        return typ is frozenset


@cache
def is_dict(typ: type[Any]) -> bool:
    """
    Test if the type is dict-like.

    >>> is_dict(dict[int, int])
    True
    >>> is_dict(dict)
    True
    >>> is_dict(defaultdict[int, int])
    True
    >>> from collections.abc import Mapping, MutableMapping
    >>> is_dict(Mapping[str, int])
    True
    >>> is_dict(Mapping)
    True
    >>> is_dict(MutableMapping[str, int])
    True
    >>> is_dict(MutableMapping)
    True
    """
    try:
        return issubclass(
            get_origin(typ), (dict, defaultdict, Mapping, MutableMapping)  # type: ignore[arg-type]
        )
    except TypeError:
        return typ in (dict, defaultdict, Mapping, MutableMapping)


def is_flatten_dict(typ: Any) -> bool:
    """
    Test if the type is dict[str, Any] or bare dict suitable for flatten.

    >>> is_flatten_dict(dict[str, Any])
    True
    >>> is_flatten_dict(dict)
    True
    >>> is_flatten_dict(dict[str, int])
    False
    >>> is_flatten_dict(dict[int, str])
    False
    >>> is_flatten_dict(list[str])
    False
    """
    if not is_dict(typ):
        return False
    # Allow bare dict
    if is_bare_dict(typ):
        return True
    args = type_args(typ)
    if not args or len(args) != 2:
        return False
    # Key must be str, value must be Any
    return args[0] is str and is_any(args[1])


@cache
@cache
def is_bare_dict(typ: type[Any]) -> bool:
    """
    Test if the type is `dict`/`Mapping`/`MutableMapping` without type args.

    >>> is_bare_dict(dict[int, str])
    False
    >>> is_bare_dict(dict)
    True
    >>> from collections.abc import Mapping, MutableMapping
    >>> is_bare_dict(Mapping)
    True
    >>> is_bare_dict(MutableMapping)
    True
    """
    origin = get_origin(typ)
    if origin in (dict, Mapping, MutableMapping):
        return not type_args(typ)
    return typ in (dict, Mapping, MutableMapping)


@cache
def is_default_dict(typ: type[Any]) -> bool:
    """
    Test if the type is `defaultdict`.

    >>> is_default_dict(defaultdict[int, int])
    True
    >>> is_default_dict(dict[int, int])
    False
    """
    try:
        return issubclass(get_origin(typ), defaultdict)  # type: ignore
    except TypeError:
        return typ is defaultdict


@cache
def is_ordered_dict(typ: type[Any]) -> bool:
    """
    Test if the type is `collections.OrderedDict`.

    >>> is_ordered_dict(OrderedDict[int, int])
    True
    >>> is_ordered_dict(OrderedDict)
    True
    >>> is_ordered_dict(dict[int, int])
    False
    """
    try:
        return issubclass(get_origin(typ), OrderedDict)  # type: ignore
    except TypeError:
        return typ is OrderedDict


@cache
def is_deque(typ: type[Any]) -> bool:
    """
    Test if the type is `collections.deque`.

    >>> is_deque(deque[int])
    True
    >>> is_deque(deque)
    True
    >>> is_deque(list[int])
    False
    """
    try:
        return issubclass(get_origin(typ), deque)  # type: ignore
    except TypeError:
        return typ is deque


@cache
def is_bare_deque(typ: type[Any]) -> bool:
    """
    Test if the type is `collections.deque` without type args.

    >>> is_bare_deque(deque[int])
    False
    >>> is_bare_deque(deque)
    True
    """
    origin = get_origin(typ)
    if origin is deque:
        return not type_args(typ)
    return typ is deque


@cache
def is_counter(typ: type[Any]) -> bool:
    """
    Test if the type is `collections.Counter`.

    >>> is_counter(Counter[str])
    True
    >>> is_counter(Counter)
    True
    >>> is_counter(dict[str, int])
    False
    """
    try:
        return issubclass(get_origin(typ), Counter)  # type: ignore
    except TypeError:
        return typ is Counter


@cache
def is_bare_counter(typ: type[Any]) -> bool:
    """
    Test if the type is `collections.Counter` without type args.

    >>> is_bare_counter(Counter[str])
    False
    >>> is_bare_counter(Counter)
    True
    """
    origin = get_origin(typ)
    if origin is Counter:
        return not type_args(typ)
    return typ is Counter


@cache
def is_none(typ: type[Any]) -> bool:
    """
    >>> is_none(int)
    False
    >>> is_none(type(None))
    True
    >>> is_none(None)
    False
    """
    return typ is type(None)  # noqa


PRIMITIVES = [int, float, bool, str]


@cache
def is_enum(typ: type[Any]) -> TypeGuard[enum.Enum]:
    """
    Test if the type is `enum.Enum`.
    """
    try:
        return issubclass(typ, enum.Enum)
    except TypeError:
        return isinstance(typ, enum.Enum)


@cache
def is_primitive_subclass(typ: type[Any]) -> bool:
    """
    Test if the type is a subclass of primitive type.

    >>> is_primitive_subclass(str)
    False
    >>> class Str(str):
    ...     pass
    >>> is_primitive_subclass(Str)
    True
    """
    return is_primitive(typ) and typ not in PRIMITIVES and not is_new_type_primitive(typ)


@cache
def is_primitive(typ: type[Any] | NewType) -> bool:
    """
    Test if the type is primitive.

    >>> is_primitive(int)
    True
    >>> class CustomInt(int):
    ...     pass
    >>> is_primitive(CustomInt)
    True
    """
    try:
        return any(issubclass(typ, ty) for ty in PRIMITIVES)  # type: ignore
    except TypeError:
        return is_new_type_primitive(typ)


@cache
def is_new_type_primitive(typ: type[Any] | NewType) -> bool:
    """
    Test if the type is a NewType of primitives.
    """
    inner = getattr(typ, "__supertype__", None)
    if inner:
        return is_primitive(inner)
    else:
        return any(isinstance(typ, ty) for ty in PRIMITIVES)


@cache
def has_generic_base(typ: Any) -> bool:
    return Generic in getattr(typ, "__mro__", ()) or Generic in getattr(typ, "__bases__", ())


@cache
def is_generic(typ: Any) -> bool:
    """
    Test if the type is derived from `typing.Generic`.

    >>> T = typing.TypeVar('T')
    >>> class GenericFoo(typing.Generic[T]):
    ...     pass
    >>> is_generic(GenericFoo[int])
    True
    >>> is_generic(GenericFoo)
    False
    """
    origin = get_origin(typ)
    return origin is not None and has_generic_base(origin)


@cache
def is_class_var(typ: type[Any]) -> bool:
    """
    Test if the type is `typing.ClassVar`.

    >>> is_class_var(ClassVar[int])
    True
    >>> is_class_var(ClassVar)
    True
    """
    return get_origin(typ) is ClassVar or typ is ClassVar  # type: ignore


@cache
def is_literal(typ: type[Any]) -> bool:
    """
    Test if the type is derived from `typing.Literal`.

    >>> T = typing.TypeVar('T')
    >>> class GenericFoo(typing.Generic[T]):
    ...     pass
    >>> is_generic(GenericFoo[int])
    True
    >>> is_generic(GenericFoo)
    False
    """
    origin = get_origin(typ)
    return origin is not None and origin is typing.Literal


@cache
def is_any(typ: Any) -> bool:
    """
    Test if the type is `typing.Any`.
    """
    return typ is Any


@cache
def is_str_serializable(typ: type[Any]) -> bool:
    """
    Test if the type is serializable to `str`.
    """
    return typ in StrSerializableTypes or (
        type(typ) is type and issubclass(typ, StrSerializableTypes)
    )


def is_datetime(
    typ: type[Any],
) -> TypeGuard[datetime.date | datetime.time | datetime.datetime]:
    """
    Test if the type is any of the datetime types..
    """
    return typ in DateTimeTypes or (type(typ) is type and issubclass(typ, DateTimeTypes))


def is_str_serializable_instance(obj: Any) -> bool:
    return isinstance(obj, StrSerializableTypes)


def is_datetime_instance(obj: Any) -> bool:
    return isinstance(obj, DateTimeTypes)


def is_ellipsis(typ: Any) -> bool:
    return typ is Ellipsis


def is_pep695_type_alias(typ: Any) -> bool:
    """
    Test if the type is of PEP695 type alias.
    """
    return isinstance(typ, _PEP695_TYPES) or isinstance(get_origin(typ), _PEP695_TYPES)


def is_new_type_container(typ: Any) -> bool:
    """
    Test if the type is a NewType of a non-primitive type e.g. ``NewType("Ids", list[int])``.

    >>> is_new_type_container(typing.NewType("Ids", list[int]))
    True
    >>> is_new_type_container(typing.NewType("Id", int))
    False
    """
    return isinstance(typ, NewType) and not is_new_type_primitive(typ)


def get_pep695_type_alias_value(typ: Any) -> Any:
    """
    Get the aliased type of PEP695 type alias, with type arguments applied for a generic alias.
    """
    origin = get_origin(typ)
    if origin is None:
        return typ.__value__
    value = origin.__value__
    params = getattr(value, "__parameters__", ())
    if not params:
        return value
    args = dict(zip(origin.__type_params__, get_args(typ), strict=True))
    return value[tuple(args[p] for p in params)]


def unwrap_type_alias(typ: Any) -> Any:
    """
    Get the aliased type of a PEP695 type alias, or the supertype of a NewType of a container.
    """
    if is_new_type_container(typ):
        return typ.__supertype__
    return get_pep695_type_alias_value(typ)


def is_typeddict(typ: Any) -> bool:
    """
    Test if the type is a TypedDict.

    >>> from typing import TypedDict
    >>> class Movie(TypedDict):
    ...     title: str
    ...     year: int
    >>> is_typeddict(Movie)
    True
    >>> is_typeddict(dict)
    False

    `typing_extensions.is_typeddict` is used rather than `typing.is_typeddict`, because the
    latter returns False for a `typing_extensions.TypedDict`, which PEP 728 requires.

    >>> import typing_extensions
    >>> class Closed(typing_extensions.TypedDict, closed=True):
    ...     a: int
    >>> is_typeddict(Closed)
    True
    """
    return typing_extensions.is_typeddict(typ)


@dataclasses.dataclass(frozen=True)
class TypedDictItem:
    """
    An item (key) of a TypedDict, with its PEP 655 / PEP 705 qualifiers resolved.
    """

    type: Any
    """ Declared type with Required/NotRequired/ReadOnly qualifiers stripped """

    required: bool
    """ Whether the key must be present. See PEP 655 """

    readonly: bool
    """ Whether the key is declared ReadOnly. See PEP 705. Informational only """


def strip_typeddict_qualifiers(typ: Any) -> Any:
    """
    Strip PEP 655 `Required`/`NotRequired` and PEP 705 `ReadOnly` qualifiers from a
    TypedDict item annotation. The qualifiers nest in either order, so unwrap repeatedly.

    >>> from typing import NotRequired
    >>> from typing_extensions import ReadOnly
    >>> strip_typeddict_qualifiers(NotRequired[int])
    <class 'int'>
    >>> strip_typeddict_qualifiers(ReadOnly[NotRequired[str]])
    <class 'str'>
    >>> strip_typeddict_qualifiers(int)
    <class 'int'>
    """
    return _strip_typeddict_qualifiers(typ)[0]


def _strip_typeddict_qualifiers(typ: Any) -> tuple[Any, bool, bool | None]:
    """
    As `strip_typeddict_qualifiers`, but also report what the qualifiers said: whether the
    item is ReadOnly, and whether Required/NotRequired stated its requiredness explicitly
    (None when neither appears, so that `total=` decides).

    The dunders are unreliable on older pythons. A stdlib TypedDict does not populate
    `__readonly_keys__` before python 3.13, and before then its `__required_keys__` does
    not see through a `typing_extensions.ReadOnly[NotRequired[T]]` wrapper either, so
    both are read off the annotation here.
    """
    readonly = False
    required: bool | None = None
    while (origin := get_origin(typ)) in _TYPEDDICT_QUALIFIERS:
        readonly = readonly or origin in _READONLY_QUALIFIERS
        if required is None:
            if origin in _REQUIRED_QUALIFIERS:
                required = True
            elif origin in _NOTREQUIRED_QUALIFIERS:
                required = False
        typ = type_args(typ)[0]
    return typ, readonly, required


def _contains_type_var(typ: Any) -> bool:
    if isinstance(typ, TypeVar):
        return True
    return any(_contains_type_var(arg) for arg in type_args(typ))


def typeddict_items(typ: type[Any]) -> dict[str, TypedDictItem]:
    """
    Get the items of a TypedDict, keyed by name.

    >>> from typing import TypedDict, NotRequired
    >>> class Movie(TypedDict):
    ...     title: str
    ...     year: NotRequired[int]
    >>> typeddict_items(Movie)['title']
    TypedDictItem(type=<class 'str'>, required=True, readonly=False)
    >>> typeddict_items(Movie)['year']
    TypedDictItem(type=<class 'int'>, required=False, readonly=False)

    `total=False` and `ReadOnly` are reflected as well.

    >>> from typing_extensions import ReadOnly
    >>> class Config(TypedDict, total=False):
    ...     debug: ReadOnly[bool]
    >>> typeddict_items(Config)['debug']
    TypedDictItem(type=<class 'bool'>, required=False, readonly=True)
    """
    try:
        hints = typing_extensions.get_type_hints(typ, include_extras=True)
    except Exception as e:
        raise SerdeError(
            f"Failed to resolve type hints for {typename(typ)}:\n"
            f"{e.__class__.__name__}: {e}\n\n"
            f"If you are using forward references make sure you are calling deserialize & "
            "serialize after all classes are globally visible."
        ) from e
    # __required_keys__/__optional_keys__ are authoritative: they already account for
    # `total=`, inheritance and ReadOnly[NotRequired[X]] nesting in either order.
    required_keys: frozenset[str] = getattr(typ, "__required_keys__", frozenset(hints))
    # __readonly_keys__ is absent on a stdlib TypedDict before Python 3.13.
    readonly_keys: frozenset[str] = getattr(typ, "__readonly_keys__", frozenset())

    items: dict[str, TypedDictItem] = {}
    for name, hint in hints.items():
        item_type, readonly, required = _strip_typeddict_qualifiers(hint)
        if _contains_type_var(item_type):
            raise SerdeError(
                f"Generic TypedDict is not supported yet: {typename(typ)} has a type "
                f"variable in item '{name}'"
            )
        items[name] = TypedDictItem(
            type=item_type,
            # An explicit Required/NotRequired wins; otherwise `total=` and inheritance
            # decide, which is what the dunder correctly reports.
            required=required if required is not None else name in required_keys,
            readonly=readonly or name in readonly_keys,
        )
    return items


def typeddict_extra_items(typ: type[Any]) -> Any | None:
    """
    Resolve PEP 728 `closed=`/`extra_items=` into the type that undeclared keys carry,
    or None if undeclared keys are rejected.

    Note that a plain `typing_extensions.TypedDict` also reports
    `__extra_items__ is NoExtraItems`, so `__closed__` is the real discriminator.
    pyserde rejects undeclared keys unless the TypedDict opts in, so an unspecified
    `__closed__` is treated the same as `closed=True`.

    >>> import typing_extensions
    >>> from typing import TypedDict
    >>> class Plain(TypedDict):
    ...     a: int
    >>> typeddict_extra_items(Plain) is None
    True
    >>> class Extra(typing_extensions.TypedDict, extra_items=int):
    ...     a: str
    >>> typeddict_extra_items(Extra)
    <class 'int'>

    `closed=False` opts into undeclared keys without typing them, which is reported as
    `Any` so that undeclared values pass through untouched. `extra_items=object` means the
    same thing and is normalized to `Any` too.

    >>> class Open(typing_extensions.TypedDict, closed=False):
    ...     a: int
    >>> typeddict_extra_items(Open)
    typing.Any
    """
    extra_items = getattr(typ, "__extra_items__", typing_extensions.NoExtraItems)
    if extra_items is not typing_extensions.NoExtraItems:
        extra_items = strip_typeddict_qualifiers(extra_items)
        # `extra_items=Never` is the spelling PEP 728 gives for "same as closed=True".
        if extra_items is typing_extensions.Never:
            return None
        return Any if extra_items is object else extra_items
    # No extra_items declared. Only an explicit closed=False opens the TypedDict up.
    if getattr(typ, "__closed__", None) is False:
        return Any
    return None


def typeddict_value_types(typ: type[Any]) -> Iterator[Any]:
    """
    Iterate the item types of a TypedDict, plus its PEP 728 extra items type if it has one.
    Used by the `iter_*` walkers to reach types nested inside a TypedDict.
    """
    for item in typeddict_items(typ).values():
        yield item.type
    extra_items = typeddict_extra_items(typ)
    if extra_items is not None:
        yield extra_items


@cache
def get_type_var_names(cls: type[Any]) -> list[str] | None:
    """
    Get type argument names of a generic class.

    >>> T = typing.TypeVar('T')
    >>> class GenericFoo(typing.Generic[T]):
    ...     pass
    >>> get_type_var_names(GenericFoo)
    ['T']
    >>> get_type_var_names(int)
    """
    bases = getattr(cls, "__orig_bases__", ())
    if not bases:
        return None

    type_arg_names: list[str] = []
    for base in bases:
        type_arg_names.extend(arg.__name__ for arg in get_args(base) if hasattr(arg, "__name__"))

    return type_arg_names


def find_generic_arg(cls: type[Any], field: TypeVar) -> int:
    """
    Find a type in generic parameters.

    >>> T = typing.TypeVar('T')
    >>> U = typing.TypeVar('U')
    >>> V = typing.TypeVar('V')
    >>> class GenericFoo(typing.Generic[T, U]):
    ...     pass
    >>> find_generic_arg(GenericFoo, T)
    0
    >>> find_generic_arg(GenericFoo, U)
    1
    >>> find_generic_arg(GenericFoo, V)
    -1
    """
    bases = getattr(cls, "__orig_bases__", ())
    if not bases:
        raise Exception(f'"__orig_bases__" property was not found: {cls}')

    for base in bases:
        for n, arg in enumerate(get_args(base)):
            if arg.__name__ == field.__name__:
                return n

    if not bases:
        raise Exception(f"Generic field not found in class: {bases}")

    return -1


def get_generic_arg(
    typ: Any,
    maybe_generic_type_vars: list[str] | None,
    variable_type_args: list[str] | None,
    index: int,
) -> Any:
    """
    Get generic type argument.

    >>> T = typing.TypeVar('T')
    >>> U = typing.TypeVar('U')
    >>> class GenericFoo(typing.Generic[T, U]):
    ...     pass
    >>> get_generic_arg(GenericFoo[int, str], ['T', 'U'], ['T', 'U'], 0).__name__
    'int'
    >>> get_generic_arg(GenericFoo[int, str], ['T', 'U'], ['T', 'U'], 1).__name__
    'str'
    >>> get_generic_arg(GenericFoo[int, str], ['T', 'U'], ['U'], 0).__name__
    'str'
    >>> get_generic_arg(GenericFoo[int, str], ['T', 'U'], None, 0).__name__
    'int'
    """
    if not is_generic(typ) or maybe_generic_type_vars is None:
        return typing.Any

    if variable_type_args is None:
        # No remapping was supplied by the caller (e.g. when deserializing directly
        # into a subscripted generic such as ``Foo[Bar[int]]``). In that case the
        # field's type var maps straight onto the class's own type vars, so fall back
        # to the identity mapping instead of losing the argument. See issue #464.
        variable_type_args = maybe_generic_type_vars

    args = get_args(typ)

    if len(args) != len(maybe_generic_type_vars):
        raise SerdeError(
            f"Number of type args for {typ} does not match number of generic type vars: "
            f"\n  type args: {args}\n  type_vars: {maybe_generic_type_vars}"
        )

    # Get the name of the type var used for this field in the parent class definition
    type_var_name = variable_type_args[index]

    try:
        # Find the slot of that type var in the original generic class definition
        orig_index = maybe_generic_type_vars.index(type_var_name)
    except ValueError:
        return typing.Any

    return args[orig_index]
