"""
This module provides `deserialize`, `is_deserializable` `from_dict`, `from_tuple` and classes
and functions associated with deserialization.
"""

from __future__ import annotations
import abc
import itertools
import collections
import dataclasses
import enum
import re
import functools
import inspect
import typing
import jinja2
from collections.abc import Callable, Sequence, Iterable, Mapping

from beartype import beartype, BeartypeConf
from beartype.door import is_bearable
from beartype.roar import BeartypeCallHintParamViolation
from dataclasses import dataclass, is_dataclass
from collections.abc import Iterator
from typing import Any, Generic, Literal, TypeVar, cast, dataclass_transform, overload

from typing_extensions import TypeForm

from .compat import (
    SerdeError,
    SerdeSkip,
    T,
    UserError,
    find_generic_arg,
    get_args,
    get_dataclass_type,
    get_generic_arg,
    get_origin,
    get_type_var_names,
    is_any,
    is_bare_counter,
    is_bare_deque,
    is_bare_dict,
    is_bare_list,
    is_bare_set,
    is_bare_tuple,
    is_counter,
    is_datetime,
    is_default_dict,
    is_deque,
    is_dict,
    is_ellipsis,
    is_enum,
    is_flatten_dict,
    is_frozen_set,
    is_generic,
    is_list,
    is_literal,
    is_none,
    is_bare_opt,
    is_opt,
    is_ordered_dict,
    is_primitive,
    is_primitive_subclass,
    is_set,
    is_str_serializable,
    is_tuple,
    is_typeddict,
    is_union,
    is_variable_tuple,
    is_pep695_type_alias,
    is_new_type_container,
    unwrap_type_alias,
    iter_literals,
    iter_types,
    iter_unions,
    type_args,
    typeddict_extra_items,
    typeddict_items,
    typename,
)
from .core import (
    GLOBAL_CLASS_DESERIALIZER,
    ClassDeserializer,
    FROM_DICT,
    FROM_ITER,
    SERDE_SCOPE,
    CACHE,
    UNION_DE_PREFIX,
    DefaultTagging,
    Field,
    disabled,
    Scope,
    Tagging,
    TypeCheck,
    add_func,
    coerce_object,
    deserialize_enum,
    strict,
    get_transparent_field,
    has_default,
    has_default_factory,
    ensure,
    fields,
    is_instance,
    is_plain_class,
    literal_func_name,
    logger,
    raise_if_typeddict,
    union_func_name,
)

# Lazy numpy imports to improve startup time

__all__ = ["deserialize", "is_deserializable", "from_dict", "from_tuple"]


# Lazy numpy import wrappers to improve startup time
def _is_numpy_array(typ: Any) -> bool:
    from .numpy import is_numpy_array

    return is_numpy_array(typ)


def _is_numpy_scalar(typ: Any) -> bool:
    from .numpy import is_numpy_scalar

    return is_numpy_scalar(typ)


def _is_numpy_jaxtyping(typ: Any) -> bool:
    from .numpy import is_numpy_jaxtyping

    return is_numpy_jaxtyping(typ)


DeserializeFunc = Callable[[type[Any], Any], Any]
""" Interface of Custom deserialize function. """


def serde_legacy_custom_class_deserializer(
    cls: type[Any], datavar: Any, value: Any, custom: DeserializeFunc, default: Callable[[], Any]
) -> Any:
    """
    Handle custom deserialization. Use default deserialization logic if it receives `SerdeSkip`
    exception.

    :param cls: Type of the field.
    :param datavar: The whole variable to deserialize from. e.g. "data"
    :param value: The value for the field. e.g. "data['i']"
    :param custom: Custom deserialize function.
    :param default: Default deserialize function.
    """
    try:
        return custom(cls, value)
    except SerdeSkip:
        return default()


def default_deserializer(_cls: type[Any], obj: Any) -> Any:
    """
    Marker function to tell serde to use the default deserializer. It's used when custom
    deserializer is specified at the class but you want to override a field with the default
    deserializer.
    """


def _get_by_aliases(d: dict[str, str], aliases: list[str], raise_error: bool = True) -> str | None:
    if not aliases:
        if raise_error:
            raise KeyError("Tried all aliases, but key not found")
        else:
            return None
    if aliases[0] in d:
        return d[aliases[0]]
    else:
        return _get_by_aliases(d, aliases[1:], raise_error=raise_error)


def _exists_by_aliases(d: dict[str, str], aliases: list[str]) -> bool:
    for alias in aliases:
        if alias in d:
            return True
    return False


def _typeddict_check_keys(
    data: dict[str, Any],
    required_fields: frozenset[str],
    known_fields: frozenset[str] | None,
    class_name: str,
) -> dict[str, Any]:
    """
    Check which keys a TypedDict payload carries, before any value is deserialized.

    Every required key must be present (PEP 655), and a TypedDict declares the full set of
    its keys (PEP 589), so undeclared keys are an error unless the type opts in with PEP 728
    `extra_items=`/`closed=False` - signalled here by `known_fields` being None.

    Returns an empty dict so that the call can be merged into the rendered dict literal,
    which has to be a single expression. It is merged first, so that it reports a missing
    key rather than letting a bare KeyError escape from a value expression.
    """
    missing_fields = required_fields - data.keys()
    if missing_fields:
        raise SerdeError(
            f"missing required fields: {sorted(missing_fields)} while deserializing {class_name}"
        )
    if known_fields is not None:
        unknown_fields = data.keys() - known_fields
        if unknown_fields:
            raise SerdeError(
                f"unknown fields: {sorted(unknown_fields)}, "
                f"expected one of {sorted(known_fields)} while deserializing {class_name}"
            )
    return {}


def _typeddict_check_types(value: dict[str, Any], typ: type[Any], class_name: str) -> Any:
    """
    Deep-check a deserialized TypedDict value under `type_check=strict`.

    A TypedDict has no constructor to hang beartype off the way a dataclass does, and
    beartype reduces a TypedDict to Mapping[str, object] anyway, so strict mode has to
    check the value explicitly.
    """
    if not is_instance(value, typ):
        raise SerdeError(f"{value} is not an instance of {class_name}")
    return value


def _project_flattened_data(
    data: dict[str, Any] | None,
    child_known_fields: set[str],
    parent_known_fields: set[str],
    child_has_flatten_dict: bool,
    parent_has_flatten_dict: bool,
) -> dict[str, Any]:
    """
    Select the portion of a flattened input map that should be visible to a child dataclass.

    Parent fields must not be reported as unknown fields by a flattened child. Unknown fields
    still need to pass through when no parent flatten dict captures them, or when the child has
    its own flatten dict somewhere below it.
    """
    if not data:
        return {}

    keep_unknowns = child_has_flatten_dict or not parent_has_flatten_dict
    if keep_unknowns:
        return {
            k: v for k, v in data.items() if k in child_known_fields or k not in parent_known_fields
        }
    return {k: v for k, v in data.items() if k in child_known_fields}


def _make_deserialize(
    cls_name: str,
    fields: list[Any],
    *args: Any,
    rename_all: str | None = None,
    reuse_instances_default: bool = True,
    convert_sets_default: bool = False,
    skip_if_default: bool = False,
    skip_if_none: bool = False,
    deserializer: DeserializeFunc | None = None,
    type_check: TypeCheck = strict,
    transparent: bool = False,
    class_deserializer: ClassDeserializer | None = None,
    **kwargs: Any,
) -> type[Any]:
    """
    Create a deserializable class programatically.
    """
    C: type[Any] = dataclasses.make_dataclass(cls_name, fields, *args, **kwargs)
    C = deserialize(
        C,
        rename_all=rename_all,
        reuse_instances_default=reuse_instances_default,
        convert_sets_default=convert_sets_default,
        skip_if_default=skip_if_default,
        skip_if_none=skip_if_none,
        transparent=transparent,
        **kwargs,
    )
    return C


# The `deserialize` function can call itself recursively when it needs to generate code for
# unmarked dataclasses. To avoid infinite recursion, this array remembers types for which code is
# currently being generated.
GENERATION_STACK: list[type[Any]] = []


@dataclass_transform()
def deserialize(
    _cls: type[T] | None = None,
    rename_all: str | None = None,
    reuse_instances_default: bool = True,
    convert_sets_default: bool = False,
    skip_if_default: bool = False,
    skip_if_none: bool = False,
    deserializer: DeserializeFunc | None = None,
    tagging: Tagging = DefaultTagging,
    type_check: TypeCheck = strict,
    class_deserializer: ClassDeserializer | None = None,
    deny_unknown_fields: bool = False,
    transparent: bool = False,
    **kwargs: Any,
) -> type[T]:
    """
    A dataclass with this decorator is deserializable from any of the data formats supported
    by pyserde.

    >>> from serde import deserialize
    >>> from serde.json import from_json
    >>>
    >>> @deserialize
    ... class Foo:
    ...     i: int
    ...     s: str
    ...     f: float
    ...     b: bool
    >>>
    >>> from_json(Foo, '{"i": 10, "s": "foo", "f": 100.0, "b": true}')
    Foo(i=10, s='foo', f=100.0, b=True)
    """

    stack = []

    def wrap(cls: type[T]) -> type[T]:
        if cls in stack:
            return cls
        stack.append(cls)

        raise_if_typeddict(cls)

        tagging.check()

        # If no `dataclass` found in the class, dataclassify it automatically.
        if not is_dataclass(cls):
            dataclass(cls)

        if transparent:
            get_transparent_field(cls)

        if type_check.is_strict():
            serde_beartype = beartype(conf=BeartypeConf(violation_type=SerdeError))
            serde_beartype(cls)

        g: dict[str, Any] = {}

        # Create a scope storage used by serde.
        # Each class should get own scope. Child classes can not share scope with parent class.
        # That's why we need the "scope.cls is not cls" check.
        scope: Scope | None = getattr(cls, SERDE_SCOPE, None)
        if scope is None or scope.cls is not cls:
            scope = Scope(
                cls,
                reuse_instances_default=reuse_instances_default,
                convert_sets_default=convert_sets_default,
                skip_if_default_default=skip_if_default,
                skip_if_none_default=skip_if_none,
            )
            setattr(cls, SERDE_SCOPE, scope)
        scope.transparent = transparent

        class_deserializers: list[ClassDeserializer] = list(
            itertools.chain(
                GLOBAL_CLASS_DESERIALIZER, [class_deserializer] if class_deserializer else []
            )
        )

        # Set some globals for all generated functions
        g["cls"] = cls
        g["serde_scope"] = scope
        g["SerdeError"] = SerdeError
        g["UserError"] = UserError
        g["typename"] = typename
        g["ensure"] = ensure
        g["typing"] = typing
        g["collections"] = collections
        g["Literal"] = Literal
        g["from_obj"] = from_obj
        g["get_generic_arg"] = get_generic_arg
        g["is_instance"] = is_instance
        g["TypeCheck"] = TypeCheck
        g["disabled"] = disabled
        g["coerce_object"] = (
            functools.partial(coerce_object, coercer=type_check.coercer)
            if type_check.coercer
            else coerce_object
        )
        g["deserialize_enum"] = deserialize_enum
        g["_exists_by_aliases"] = _exists_by_aliases
        g["_get_by_aliases"] = _get_by_aliases
        g["_project_flattened_data"] = _project_flattened_data
        g["_typeddict_check_keys"] = _typeddict_check_keys
        g["_typeddict_check_types"] = _typeddict_check_types
        g["class_deserializers"] = class_deserializers
        g["BeartypeCallHintParamViolation"] = BeartypeCallHintParamViolation
        g["is_bearable"] = is_bearable
        g["_Mapping"] = Mapping
        init_check = _init_check(cls) if type_check.is_strict() else None
        if init_check is not None:
            g["serde_init_cls"] = cls
            g["serde_checked_init"], g["serde_raw_init"], g["serde_init_types"] = init_check
        if deserializer:
            g["serde_legacy_custom_class_deserializer"] = functools.partial(
                serde_legacy_custom_class_deserializer, custom=deserializer
            )

        # Collect types used in the generated code.
        for typ in iter_types(cls, skip_metadata_key="serde_deserializer"):
            # When we encounter a dataclass not marked with deserialize, then also generate
            # deserialize functions for it.
            if is_dataclass_without_de(typ) and typ is not cls:
                # We call deserialize and not wrap to make sure that we will use the default serde
                # configuration for generating the deserialization function.
                deserialize(typ)

            # We don't want to add primitive class e.g "str" into the scope, but primitive
            # compatible types such as IntEnum and a subclass of primitives are added,
            # so that generated code can use those types.
            if is_primitive(typ) and not is_enum(typ) and not is_primitive_subclass(typ):
                continue

            if is_generic(typ):
                g[typename(typ)] = get_origin(typ)
            else:
                g[typename(typ)] = typ

        # render all union functions
        for union in iter_unions(cls, skip_metadata_key="serde_deserializer"):
            union_args = type_args(union)
            add_func(
                scope,
                union_func_name(UNION_DE_PREFIX, union_args),
                render_union_func(cls, union_args, tagging),
                g,
            )

        # render literal functions
        for literal in iter_literals(cls, skip_metadata_key="serde_deserializer"):
            literal_args = type_args(literal)
            add_func(
                scope, literal_func_name(literal_args), render_literal_func(cls, literal_args), g
            )

        # Collect default values and default factories used in the generated code.
        for f in defields(cls):
            assert f.name
            if has_default(f):
                scope.defaults[f.name] = f.default
            elif has_default_factory(f):
                scope.defaults[f.name] = f.default_factory
            if f.deserializer:
                g[f.deserializer.name] = f.deserializer

        add_func(
            scope,
            FROM_ITER,
            render_from_iter(
                cls,
                deserializer,
                type_check,
                class_deserializer=class_deserializer,
                init_check=init_check is not None,
            ),
            g,
        )
        add_func(
            scope,
            FROM_DICT,
            render_from_dict(
                cls,
                rename_all,
                deserializer,
                type_check,
                class_deserializer=class_deserializer,
                deny_unknown_fields=deny_unknown_fields,
                init_check=init_check is not None,
            ),
            g,
        )

        logger.debug(f"{typename(cls)}: {SERDE_SCOPE} {scope}")

        stack.pop()
        return cls

    if _cls is None:
        return wrap  # type: ignore

    if _cls in GENERATION_STACK:
        return _cls

    GENERATION_STACK.append(_cls)
    try:
        return wrap(_cls)
    finally:
        GENERATION_STACK.pop()


def is_deserializable(instance_or_class: Any) -> bool:
    """
    Test if an instance or class is deserializable.

    >>> @deserialize
    ... class Foo:
    ...     pass
    >>>
    >>> is_deserializable(Foo)
    True
    """
    return hasattr(instance_or_class, SERDE_SCOPE)


def is_dataclass_without_de(cls: type[Any]) -> bool:
    if not dataclasses.is_dataclass(cls):
        return False
    if not hasattr(cls, SERDE_SCOPE):
        return True
    scope: Scope | None = getattr(cls, SERDE_SCOPE)
    if not scope:
        return True
    # A plain dataclass that subclasses a pyserde class inherits the parent's scope.
    # The parent's generated code doesn't know the subclass fields, so the subclass
    # needs its own code.
    if scope.cls is not (cls if isinstance(cls, type) else type(cls)):
        return True
    return FROM_DICT not in scope.funcs


# The data of a value in the generated code that can be read more than once: a name
# such as `v`, or an item such as `data["a"]` or `data[0]`.
_SIMPLE_DATA = re.compile(r'[A-Za-z_]\w*(\["[^"\\]*"\]|\[\d+\])*')


def _is_plain_enum(typ: Any) -> bool:
    """
    True if `typ(value)` returns `typ._value2member_map_[value]` for a value that is in
    it: the Enum class uses the `__call__` and `__new__` of `enum`, which look there
    first.
    """
    return (
        isinstance(typ, enum.EnumType)
        and type(typ).__call__ is enum.EnumType.__call__
        and typ.__new__ is enum.Enum.__new__  # type: ignore[comparison-overlap]
        and isinstance(getattr(typ, "_value2member_map_", None), dict)
    )


_INIT_CHECK_TYPES = (int, str, float, bool)


def _isinstance_hint(typ: Any) -> Any:
    """
    The class (or tuple of classes) for `isinstance` that beartype checks a value of the
    type hint `typ` against, if its check is only `isinstance`. Otherwise None.
    """
    try:
        if typ in _INIT_CHECK_TYPES:
            return typ
    except TypeError:  # an unhashable type hint
        return None
    if is_opt(typ) and not is_bare_opt(typ):
        inner = _isinstance_hint(type_args(typ)[0])
        return (inner, type(None)) if isinstance(inner, type) else None
    if isinstance(typ, type) and (is_enum(typ) or dataclasses.is_dataclass(typ)):
        return typ
    return None


def _init_check(cls: type[Any]) -> tuple[Any, Any, tuple[Any, ...]] | None:
    """
    For the inline type check in the generated from_dict and from_iter: the __init__ of
    `cls` that beartype checks, the __init__ it wraps, and the `isinstance` classes of its
    parameters in the order of the fields. None if beartype checks a parameter with more
    than `isinstance`, or if `cls` is not built with `object.__new__` and `__init__`.
    """
    checked_init = cls.__dict__.get("__init__")
    raw_init = getattr(checked_init, "__wrapped__", None)
    if raw_init is None or hasattr(raw_init, "__wrapped__"):
        return None
    if (
        type(cls).__call__ is not type.__call__
        or cls.__new__ is not object.__new__  # type: ignore[comparison-overlap]
    ):
        return None
    params = list(inspect.signature(raw_init).parameters.values())[1:]
    fields = list(filter(renderable, defields(cls)))
    if [p.name for p in params] != [f.name for f in fields]:
        return None
    types = []
    for param, f in zip(params, fields, strict=True):
        if param.kind not in (param.POSITIONAL_OR_KEYWORD, param.KEYWORD_ONLY):
            return None
        hint = _isinstance_hint(f.type)
        if hint is None:
            return None
        types.append(hint)
    return checked_init, raw_init, tuple(types)


class Deserializer(Generic[T], metaclass=abc.ABCMeta):
    """
    `Deserializer` base class. Subclass this to customize deserialize behaviour.

    See `serde.json.JsonDeserializer` and `serde.msgpack.MsgPackDeserializer` for example usage.
    """

    @classmethod
    @abc.abstractmethod
    def deserialize(cls, data: T, **opts: Any) -> Any:
        """
        deserialize `data` into an object typically `dict`, `list` or `tuple`.

        For example, `serde.json.JsonDeserializer` takes json string and deserialize
        into an object. `serde.msgpack.MsgPackDeserializer` takes msgpack bytes and
        deserialize into an object.
        """
        raise NotImplementedError


def find_global_class_deserializer(typ: type[Any]) -> ClassDeserializer | None:
    """Return a globally registered class deserializer that handles ``typ``, if any.

    This mirrors the lookup used when rendering dataclass fields, so a deserializer
    registered with ``serde.add_deserializer`` also applies when ``typ`` is passed
    directly to ``from_dict``/``from_tuple`` instead of nested in a dataclass
    (https://github.com/yukinarit/pyserde/issues/514).
    """
    for class_deserializer in GLOBAL_CLASS_DESERIALIZER:
        for method in class_deserializer.__class__.deserialize.methods:  # type: ignore[attr-defined]
            # signature.types[1] is ``type[X]``; unwrap it to the value type ``X``.
            if get_args(method.signature.types[1])[0] is typ:
                return class_deserializer
    return None


def _deserialize_optional(
    c: type[Any],
    o: Any,
    deserializer: Callable[[type[Any], Any], Any],
) -> Any:
    if o is None:
        return None
    return deserializer(type_args(c)[0], o)


_UNHANDLED = object()


def _key_func(key_type: Any, thisfunc: Callable[[Any, Any], Any]) -> Callable[[Any], Any]:
    """
    The function that deserializes a key of a dict.

    JSON and YAML write the key `1.5` as "1.5", so a float key is built from its
    text with the type, like the generated code does. `thisfunc` would give the
    text to `deserialize_numbers`, which only accepts numbers.
    """
    if isinstance(key_type, type) and issubclass(key_type, float):
        return key_type
    return functools.partial(thisfunc, key_type)


def _from_obj_collection(
    c: Any,
    o: Any,
    thisfunc: Callable[[Any, Any], Any],
) -> Any:
    if is_list(c):
        if is_bare_list(c):
            return list(o)
        return [thisfunc(type_args(c)[0], e) for e in o]
    if is_set(c):
        if is_bare_set(c):
            return set(o)
        if is_frozen_set(c):
            return frozenset(thisfunc(type_args(c)[0], e) for e in o)
        return {thisfunc(type_args(c)[0], e) for e in o}
    if is_deque(c):
        if is_bare_deque(c):
            return collections.deque(o)
        return collections.deque(thisfunc(type_args(c)[0], e) for e in o)
    if is_counter(c):
        if is_bare_counter(c):
            return collections.Counter(o)
        key = _key_func(type_args(c)[0], thisfunc)
        return collections.Counter({key(k): v for k, v in o.items()})
    if is_tuple(c):
        if is_bare_tuple(c) or is_variable_tuple(c):
            return tuple(e for e in o)
        return tuple(thisfunc(type_args(c)[i], e) for i, e in enumerate(o))
    if is_dict(c):
        if is_bare_dict(c):
            return o
        key = _key_func(type_args(c)[0], thisfunc)
        if is_ordered_dict(c):
            return collections.OrderedDict(
                (key(k), thisfunc(type_args(c)[1], v)) for k, v in o.items()
            )
        if is_default_dict(c):
            f = DeField(c, "")
            v = f.value_field()
            origin = get_origin(v.type)
            return collections.defaultdict(
                origin if origin else v.type,
                {key(k): thisfunc(type_args(c)[1], v) for k, v in o.items()},
            )
        return {key(k): thisfunc(type_args(c)[1], v) for k, v in o.items()}
    return _UNHANDLED


def _generated_func(c: Any, o: Any, func_name: str) -> Callable[..., Any] | None:
    """
    The generated `func_name` function of `c` if `c` is a pyserde class, `o` is not
    already an object of `c` and no global class deserializer is registered for `c`,
    else None. Calling it with `c` as `cls` and `maybe_generic` gives the same result
    as the full path of `from_obj`, without its checks.
    """
    if type(o) is c or not isinstance(c, type):
        return None
    scope: Scope | None = getattr(c, SERDE_SCOPE, None)
    if scope is None:
        return None
    if GLOBAL_CLASS_DESERIALIZER and find_global_class_deserializer(c) is not None:
        return None
    return scope.funcs.get(func_name)


def _call_generated_func(
    func: Callable[..., Any],
    c: Any,
    o: Any,
    reuse_instances: bool | None,
    deserialize_numbers: Callable[[str | int], float] | None,
) -> Any:
    """
    Call a generated function from `_generated_func`, and raise errors like `from_obj`.
    """
    try:
        # cls, maybe_generic, maybe_generic_type_vars, data, variable_type_args,
        # reuse_instances, deserialize_numbers
        return func(c, c, None, o, None, reuse_instances, deserialize_numbers)
    except UserError as e:
        raise e.inner from None
    except Exception as e:
        raise SerdeError(e) from None


def from_obj(
    c: type[T],
    o: Any,
    named: bool,
    reuse_instances: bool | None,
    deserialize_numbers: Callable[[str | int], float] | None = None,
) -> T:
    """
    Deserialize from an object into an instance of the type specified as arg `c`.
    `c` can be either primitive type, `list`, `tuple`, `dict` or `deserialize` class.

    * `deserialize_numbers`: Optional callable to coerce numeric input into float (and subclasses)
      when a float target is encountered. Useful for callers that want to treat ints or strings as
      floats.
    """

    res: Any

    # Fast path for a pyserde class: call its generated function directly.
    func = _generated_func(c, o, FROM_DICT if named else FROM_ITER)
    if func is not None:
        return _call_generated_func(func, c, o, reuse_instances, deserialize_numbers)  # type: ignore[no-any-return]

    # A PEP 695 type alias (``type T = Foo | Bar``) is a TypeAliasType, not the
    # aliased type itself, so unwrap it to recognize e.g. a union. A NewType over a
    # non-primitive type (``NewType("Items", list[Item])``) is unwrapped to its supertype
    # in the same way. Loop, because an alias or a NewType can wrap another one.
    while is_pep695_type_alias(c) or is_new_type_container(c):
        c = unwrap_type_alias(c)

    # It is possible that the parser already generates the correct data type requested
    # by the caller. Hence, it should be checked early to avoid doing anymore work.
    if type(o) is c:
        return o

    def deserializable_to_obj(cls: type[T]) -> T:
        serde_scope: Scope = getattr(cls, SERDE_SCOPE)
        func_name = FROM_DICT if named else FROM_ITER
        res = serde_scope.funcs[func_name](
            cls,
            maybe_generic=maybe_generic,
            data=o,
            reuse_instances=reuse_instances,
            deserialize_numbers=deserialize_numbers,
        )
        return res  # type: ignore

    if is_union(c) and not is_opt(c):
        # If a class in the argument is a non-dataclass class e.g. Union[Foo, Bar],
        # pyserde generates a wrapper (de)serializable dataclass on the fly,
        # and use it to deserialize into the object.
        return CACHE.deserialize_union(c, o, deserialize_numbers=deserialize_numbers)

    if is_generic(c):
        # Store subscripted generic type such as Foo[Bar] in "maybe_generic",
        # and store origin type such as Foo in "c". Since subscripted generics
        # are not a subclass of "type", use "c" for type inspection, and pass
        # "maybe_generic" in deserialize functions.
        maybe_generic = c
        c = get_origin(c)  # type: ignore
    else:
        maybe_generic = c
    try:
        thisfunc = functools.partial(
            from_obj,
            named=named,
            reuse_instances=reuse_instances,
            deserialize_numbers=deserialize_numbers,
        )
        class_deserializer = find_global_class_deserializer(c)
        if class_deserializer is not None:
            res = class_deserializer.deserialize(c, o)
        elif is_dataclass_without_de(c):
            # Do not automatically implement beartype if dataclass without serde decorator
            # is passed, because it is surprising for users
            # See https://github.com/yukinarit/pyserde/issues/480
            deserialize(c, type_check=disabled)
            res = deserializable_to_obj(c)
        elif is_deserializable(c):
            res = deserializable_to_obj(c)
        elif is_opt(c):
            res = _deserialize_optional(c, o, thisfunc)
        elif is_typeddict(c):
            # Reuse the codegen path via a wrapper dataclass, the same way a bare Union
            # is handled. Must precede the collection walker, which would treat the
            # TypedDict as a plain dict.
            res = CACHE.deserialize(c, o)
        elif (collection_res := _from_obj_collection(c, o, thisfunc)) is not _UNHANDLED:
            res = collection_res
        elif _is_numpy_array(c):
            from .numpy import deserialize_numpy_array_direct

            res = deserialize_numpy_array_direct(c, o)
        elif is_datetime(c):
            res = c.fromisoformat(o)
        elif isinstance(c, type) and issubclass(c, float):
            res = deserialize_numbers(o) if deserialize_numbers else c(o)
        elif is_any(c) or is_ellipsis(c):
            res = o
        else:
            res = cast(Any, c)(o)

        return cast(T, res)

    except UserError as e:
        raise e.inner from None

    except Exception as e:
        raise SerdeError(e) from None


@overload
def from_dict(
    cls: type[T],
    o: dict[str, Any],
    reuse_instances: bool | None = None,
    deserialize_numbers: Callable[[str | int], float] | None = None,
) -> T: ...


# For Union, Optional, list[Foo] and other type expressions (PEP 747).
@overload
def from_dict(
    cls: TypeForm[T],
    # Not necessarily a dict: e.g. `from_dict(list[Foo], [...])` takes a list.
    o: Any,
    reuse_instances: bool | None = None,
    deserialize_numbers: Callable[[str | int], float] | None = None,
) -> T: ...


# For tagging instances such as Untagged, InternalTagging and AdjacentTagging.
@overload
def from_dict(
    cls: Any,
    o: Any,
    reuse_instances: bool | None = None,
    deserialize_numbers: Callable[[str | int], float] | None = None,
) -> Any: ...


def from_dict(
    cls: Any,
    o: Any,
    reuse_instances: bool | None = None,
    deserialize_numbers: Callable[[str | int], float] | None = None,
) -> Any:
    """
    Deserialize dictionary into object.

    >>> @deserialize
    ... class Foo:
    ...     i: int
    ...     s: str = 'foo'
    ...     f: float = 100.0
    ...     b: bool = True
    >>>
    >>> from_dict(Foo, {'i': 10, 's': 'foo', 'f': 100.0, 'b': True})
    Foo(i=10, s='foo', f=100.0, b=True)

    You can pass any type supported by pyserde. For example,

    * `deserialize_numbers`: Optional callable to coerce numeric input to floats when the target
      type is float (e.g. accept ints or numeric strings supplied by a parser).

    >>> lst = [{'i': 10, 's': 'foo', 'f': 100.0, 'b': True},
    ...        {'i': 20, 's': 'foo', 'f': 100.0, 'b': True}]
    >>> from_dict(list[Foo], lst)
    [Foo(i=10, s='foo', f=100.0, b=True), Foo(i=20, s='foo', f=100.0, b=True)]
    """
    # The fast path of from_obj, without the extra call.
    func = _generated_func(cls, o, FROM_DICT)
    if func is not None:
        return _call_generated_func(func, cls, o, reuse_instances, deserialize_numbers)
    return from_obj(
        cls,
        o,
        named=True,
        reuse_instances=reuse_instances,
        deserialize_numbers=deserialize_numbers,
    )


@overload
def from_tuple(
    cls: type[T],
    o: Any,
    reuse_instances: bool | None = None,
    deserialize_numbers: Callable[[str | int], float] | None = None,
) -> T: ...


# For Union, Optional, list[Foo] and other type expressions (PEP 747).
@overload
def from_tuple(
    cls: TypeForm[T],
    o: Any,
    reuse_instances: bool | None = None,
    deserialize_numbers: Callable[[str | int], float] | None = None,
) -> T: ...


# For tagging instances such as Untagged, InternalTagging and AdjacentTagging.
@overload
def from_tuple(
    cls: Any,
    o: Any,
    reuse_instances: bool | None = None,
    deserialize_numbers: Callable[[str | int], float] | None = None,
) -> Any: ...


def from_tuple(
    cls: Any,
    o: Any,
    reuse_instances: bool | None = None,
    deserialize_numbers: Callable[[str | int], float] | None = None,
) -> Any:
    """
    Deserialize tuple into object.

    >>> @deserialize
    ... class Foo:
    ...     i: int
    ...     s: str = 'foo'
    ...     f: float = 100.0
    ...     b: bool = True
    >>>
    >>> from_tuple(Foo, (10, 'foo', 100.0, True))
    Foo(i=10, s='foo', f=100.0, b=True)

    You can pass any type supported by pyserde. For example,

    * `deserialize_numbers`: Optional callable to coerce numeric input to floats when the target
      type is float (e.g. accept ints or numeric strings supplied by a parser).

    >>> lst = [(10, 'foo', 100.0, True), (20, 'foo', 100.0, True)]
    >>> from_tuple(list[Foo], lst)
    [Foo(i=10, s='foo', f=100.0, b=True), Foo(i=20, s='foo', f=100.0, b=True)]
    """
    # The fast path of from_obj, without the extra call.
    func = _generated_func(cls, o, FROM_ITER)
    if func is not None:
        return _call_generated_func(func, cls, o, reuse_instances, deserialize_numbers)
    return from_obj(
        cls,
        o,
        named=False,
        reuse_instances=reuse_instances,
        deserialize_numbers=deserialize_numbers,
    )


@dataclass
class DeField(Field[T]):
    """
    Represents a field of dataclass.
    """

    datavar: str | None = None
    """ Name of variable which is passed in the deserialize API """

    index: int = 0
    """ Field index """

    iterbased: bool = False
    """ Iterater based deserializer or not """

    def __getitem__(self, n: int) -> DeField[Any] | InnerField[Any]:
        """
        Get inner `Field` from current `Field`.

        `InnerField` is returned if self is of any standard collection e.g. list.
        `DeField` is returned if self is Optional.
        """
        typ = type_args(self.type)[n]
        opts: dict[str, Any] = {
            "kw_only": self.kw_only,
            "case": self.case,
            "alias": self.alias,
            "rename": self.rename,
            "skip": self.skip,
            "skip_serializing": self.skip_serializing,
            "skip_deserializing": self.skip_deserializing,
            "skip_if": self.skip_if,
            "skip_if_false": self.skip_if_false,
            "skip_if_default": self.skip_if_default,
            "serializer": self.serializer,
            "deserializer": self.deserializer,
            "flatten": self.flatten,
            "parent": self.parent,
        }
        if (
            is_list(self.type)
            or is_set(self.type)
            or is_dict(self.type)
            or is_deque(self.type)
            or is_counter(self.type)
        ):
            return InnerField(typ, "v", datavar="v", **opts)
        elif is_tuple(self.type):
            return InnerField(typ, f"{self.data}[{n}]", datavar=f"{self.data}[{n}]", **opts)
        else:
            # For Optional etc.
            # Preserve InnerField when unwrapping Optional inside a collection,
            # so that data access uses the loop variable directly (e.g. "v")
            # instead of indexing into it (e.g. v["v"]).
            field_cls = type(self)
            return field_cls(
                typ,
                self.name,
                datavar=self.datavar,
                index=self.index,
                iterbased=self.iterbased,
                **opts,
            )

    def key_field(self) -> DeField[Any]:
        """
        Get inner key field for dict like class.
        """
        k = self[0]
        k.name = "k"
        k.datavar = "k"
        return k

    def value_field(self) -> DeField[Any]:
        """
        Get inner value field for dict like class.
        """
        return self[1]

    @property
    def data(self) -> str:
        """
        Renders the variable name that possesses the data.

        e.g. tuple
            * datavar property returns "data"
            * data property returns "data[0]".
        e.g. Optional
            * datavar property returns "data"
            * data property returns "data.get("field_name")".
        e.g. a field with an alias
            * datavar property returns "data"
            * data property returns "_get_by_aliases(data, ["field_name", ...])".
        For other types
            * datavar property returns "data"
            * data property returns "data["field_name"]".
        """

        if self.iterbased:
            return f"{self.datavar}[{self.index}]"
        optional = is_union(self.type) and type(None) in get_args(self.type)
        if self.alias:
            # A field may be populated from any of its aliases (or its converted name),
            # so read it through ``_get_by_aliases`` regardless of the field type.
            # This keeps ``alias`` working for containers, datetimes, nested
            # dataclasses etc. - not just the leaf renderers (primitive/enum/
            # Optional) that used to special-case it.
            names = ", ".join(f'"{name}"' for name in [self.conv_name(), *self.alias])
            raise_error = "False" if optional else "True"
            return f"_get_by_aliases({self.datavar}, [{names}], raise_error={raise_error})"
        elif optional:
            return f'{self.datavar}.get("{self.conv_name()}")'
        else:
            return f'{self.datavar}["{self.conv_name()}"]'

    @data.setter
    def data(self, d: str) -> None:
        self.datavar = d

    def data_or(self) -> str:
        if self.iterbased:
            return self.data
        else:
            return f'{self.datavar}.get("{self.conv_name()}")'


@dataclass
class InnerField(DeField[T]):
    """
    Field of Inner type. The purpose of this class is to override "data" method
    for inner type codegen.

    e.g.
      T of list[T]
      V of dict[K, V]
      T of Optional[T]
    """

    @property
    def data(self) -> str:
        return self.datavar or ""

    @data.setter
    def data(self, d: str) -> None:
        self.datavar = d


def defields(cls: type[Any]) -> list[DeField[Any]]:
    serde_scope: Scope = getattr(cls, SERDE_SCOPE)
    return fields(
        DeField,
        cls,
        skip_if_default_default=serde_scope.skip_if_default_default,
        skip_if_none_default=serde_scope.skip_if_none_default,
    )


@dataclass
class Renderer:
    """
    Render rvalue for code generation.
    """

    func: str
    cls: type[Any] | None = None
    legacy_class_deserializer: DeserializeFunc | None = None
    import_numpy: bool = False
    suppress_coerce: bool = False
    """ Disable type coercing in codegen """
    strict: bool = False
    """ Emit a deep type check for values that beartype cannot check, i.e. TypedDict """
    class_deserializer: ClassDeserializer | None = None
    class_name: str | None = None
    typeddict_stack: list[Any] = dataclasses.field(default_factory=list)
    """ TypedDicts currently being rendered, used to detect recursive ones """

    def render(self, arg: DeField[Any]) -> str:
        """
        Render rvalue
        """
        if typing.get_origin(arg.type) is typing.Annotated:
            return self.render(dataclasses.replace(arg, type=typing.get_args(arg.type)[0]))

        return self._render_unwrapped(arg)

    def _render_unwrapped(self, arg: DeField[Any]) -> str:
        implemented_methods: dict[type[Any], int] = {}
        class_deserializers: Iterable[ClassDeserializer] = itertools.chain(
            GLOBAL_CLASS_DESERIALIZER, [self.class_deserializer] if self.class_deserializer else []
        )
        for n, class_deserializer in enumerate(class_deserializers):
            for method in class_deserializer.__class__.deserialize.methods:  # type: ignore
                implemented_methods[get_args(method.signature.types[1])[0]] = n

        custom_deserializer_available = arg.type in implemented_methods
        if custom_deserializer_available and not arg.deserializer:
            res = (
                f"class_deserializers[{implemented_methods[arg.type]}].deserialize("
                f"{typename(arg.type)}, {arg.data})"
            )
        elif arg.deserializer and arg.deserializer.inner is not default_deserializer:
            res = self.custom_field_deserializer(arg)
        elif is_generic(arg.type):
            origin = get_origin(arg.type)
            assert origin
            return self.render(
                dataclasses.replace(arg, type=origin, type_args=list(get_args(arg.type)))
            )
        elif is_dataclass(arg.type):
            res = self.dataclass(arg)
        elif is_opt(arg.type):
            res = self.opt(arg)
        elif is_list(arg.type):
            res = self.list(arg)
        elif is_set(arg.type):
            res = self.set(arg)
        elif is_deque(arg.type):
            res = self.deque(arg)
        elif is_counter(arg.type):
            res = self.counter(arg)
        elif is_typeddict(arg.type):
            # Must precede is_dict, since a TypedDict is a subclass of dict.
            res = self.typeddict(arg)
        elif is_dict(arg.type):
            res = self.dict(arg)
        elif is_tuple(arg.type):
            res = self.tuple(arg)
        elif is_enum(arg.type):
            res = self.enum(arg)
        elif (numpy_res := self.numpy(arg)) is not None:
            res = numpy_res
        elif is_union(arg.type):
            res = self.union_func(arg)
        elif is_str_serializable(arg.type):
            res = f"({self.c_tor_with_check(arg)}) if reuse_instances else {self.c_tor(arg)}"
        elif is_datetime(arg.type):
            # TOML and YAML parsers already return datetime objects, also with
            # reuse_instances=False.
            from_iso = f"{typename(arg.type)}.fromisoformat({arg.data})"
            res = f"({arg.data} if isinstance({arg.data}, {typename(arg.type)}) else {from_iso})"
        elif is_none(arg.type):
            res = "None"
        elif is_any(arg.type) or is_ellipsis(arg.type):
            res = arg.data
        elif is_pep695_type_alias(arg.type) or is_new_type_container(arg.type):
            res = self.render(dataclasses.replace(arg, type=unwrap_type_alias(arg.type)))
        elif is_primitive(arg.type):
            # For subclasses for primitives e.g. class FooStr(str), coercing is always enabled
            res = self.primitive(arg, not is_primitive_subclass(arg.type))
        elif isinstance(arg.type, TypeVar):
            if not self.cls:
                raise SerdeError("Missing cls")
            index = find_generic_arg(self.cls, arg.type)
            res = (
                f"from_obj(get_generic_arg(maybe_generic, maybe_generic_type_vars, "
                f"variable_type_args, {index}), {arg.data}, named={not arg.iterbased}, "
                "reuse_instances=reuse_instances, deserialize_numbers=deserialize_numbers)"
            )
        elif is_literal(arg.type):
            res = self.literal(arg)
        else:
            raise SerdeError(f"Unsupported type: {typename(arg.type)}")

        if arg.supports_default():
            res = self.default(arg, res)

        if (
            self.legacy_class_deserializer
            and not arg.deserializer
            and not custom_deserializer_available
        ):
            # Rerender the code for default deserializer.
            default = Renderer(
                self.func, self.cls, None, suppress_coerce=self.suppress_coerce
            ).render(arg)
            return self.custom_class_deserializer(arg, default)
        else:
            return res

    def custom_field_deserializer(self, arg: DeField[Any]) -> str:
        """
        Render rvalue for the field with custom deserializer.
        """
        if not arg.deserializer:
            raise SerdeError("Missing custom field deserializer")
        return f"{arg.deserializer.name}({arg.data})"

    def custom_class_deserializer(self, arg: DeField[Any], code: str) -> str:
        """
        Render custom class deserializer.
        """
        # The function takes a closure in order to execute the default value lazily.
        return (
            "serde_legacy_custom_class_deserializer("
            f"{typename(arg.type)}, "
            f"{arg.datavar}, "
            f"{arg.data_or()}, "
            f"default=lambda: {code})"
        )

    def numpy(self, arg: DeField[Any]) -> str | None:
        """
        Render rvalue for the numpy types, or None if the type is not one of them.

        Grouped into one method so that `render` stays within the complexity budget.
        """
        if _is_numpy_scalar(arg.type):
            from .numpy import deserialize_numpy_scalar

            self.import_numpy = True
            return deserialize_numpy_scalar(arg)
        elif _is_numpy_array(arg.type):
            from .numpy import deserialize_numpy_array

            self.import_numpy = True
            return deserialize_numpy_array(arg)
        elif _is_numpy_jaxtyping(arg.type):
            from .numpy import deserialize_numpy_jaxtyping_array

            self.import_numpy = True
            return deserialize_numpy_jaxtyping_array(arg)
        return None

    def dataclass(self, arg: DeField[Any]) -> str:
        if not arg.flatten:
            # e.g. "data['field']" will be used as variable name.
            var = arg.data
        else:
            # Because the field is flattened
            # e.g. "data" will be used as variable name.
            assert arg.datavar
            if arg.iterbased:
                var = f"{arg.datavar}[{arg.index}:]"
            else:
                var = arg.datavar

        type_args_str = [str(t).lstrip("~") for t in arg.type_args] if arg.type_args else None

        opts = (
            "maybe_generic=maybe_generic, maybe_generic_type_vars=maybe_generic_type_vars, "
            f"variable_type_args={type_args_str}, reuse_instances=reuse_instances, "
            "deserialize_numbers=deserialize_numbers"
        )

        if arg.is_self_referencing():
            class_name = "cls"
        else:
            class_name = typename(arg.type)

        return f"{class_name}.{SERDE_SCOPE}.funcs['{self.func}'](data={var}, {opts})"

    def opt(self, arg: DeField[Any]) -> str:
        """
        Render rvalue for Optional.
        """
        inner = arg[0]
        if arg.iterbased or isinstance(arg, InnerField):
            exists = f"{arg.data} is not None"
        elif arg.flatten:
            # The nested dataclass exists when any of its fields has a value: a field that is None
            # (e.g. Optional[int]) must not turn the whole dataclass into None.
            inner_cls = get_dataclass_type(inner.type)
            assert inner_cls is not None
            checks = []
            for subarg in defields(inner_cls):
                # The key of a field is its renamed name, and it may have aliases.
                keys = ",".join(f'"{s}"' for s in [subarg.conv_name(), *subarg.alias])
                checks.append(
                    f"_get_by_aliases({arg.datavar}, [{keys}], raise_error=False) is not None"
                )
            exists = " or ".join(checks)
        else:
            name = arg.conv_name()
            if arg.alias:
                aliases = (f'"{s}"' for s in [name, *arg.alias])
                get = f"_get_by_aliases(data, [{','.join(aliases)}], raise_error=False)"
            else:
                get = f'{arg.datavar}.get("{name}")'
            exists = f"{get} is not None"
        return f"({self.render(inner)}) if {exists} else None"

    def list(self, arg: DeField[Any]) -> str:
        """
        Render rvalue for list.
        """
        if is_bare_list(arg.type):
            return f"list({arg.data})"
        else:
            rvalue = self.render(arg[0])
            return self._copy_plain(rvalue, f"list({arg.data})", f"[{rvalue} for v in {arg.data}]")

    def set(self, arg: DeField[Any]) -> str:
        """
        Render rvalue for set.
        """
        if is_bare_set(arg.type):
            return f"set({arg.data})"
        else:
            rvalue = self.render(arg[0])
            ctor = "frozenset" if is_frozen_set(arg.type) else "set"
            return self._copy_plain(
                rvalue, f"{ctor}({arg.data})", f"{ctor}({rvalue} for v in {arg.data})"
            )

    def deque(self, arg: DeField[Any]) -> str:
        """
        Render rvalue for deque.
        """
        if is_bare_deque(arg.type):
            return f"collections.deque({arg.data})"
        else:
            rvalue = self.render(arg[0])
            return self._copy_plain(
                rvalue,
                f"collections.deque({arg.data})",
                f"collections.deque({rvalue} for v in {arg.data})",
            )

    def counter(self, arg: DeField[Any]) -> str:
        """
        Render rvalue for Counter.
        """
        if is_bare_counter(arg.type):
            return f"collections.Counter({arg.data})"
        else:
            k = arg[0]
            k.name = "k"
            k.datavar = "k"
            return f"collections.Counter({{{self.render(k)}: v for k, v in {arg.data}.items()}})"

    def tuple(self, arg: DeField[Any]) -> str:
        """
        Render rvalue for tuple.
        """
        if is_bare_tuple(arg.type):
            return f"tuple({arg.data})"
        elif is_variable_tuple(arg.type):
            earg = arg[0]
            earg.datavar = "v"
            rvalue = self.render(earg)
            return self._copy_plain(
                rvalue, f"tuple({arg.data})", f"tuple({rvalue} for v in {arg.data})"
            )
        else:
            values = []
            for i, _typ in enumerate(type_args(arg.type)):
                inner = arg[i]
                values.append(self.render(inner))
            return f"({', '.join(values)},)"  # trailing , is required for single element tuples

    def dict(self, arg: DeField[Any]) -> str:
        """
        Render rvalue for dict.
        """
        if is_bare_dict(arg.type):
            return arg.data
        elif is_ordered_dict(arg.type):
            k = arg.key_field()
            v = arg.value_field()
            return (
                f"collections.OrderedDict(({self.dict_key(k)}, {self.render(v)}) "
                f"for k, v in {arg.data}.items())"
            )
        elif is_default_dict(arg.type):
            k = arg.key_field()
            v = arg.value_field()
            origin = get_origin(v.type)
            if origin:
                # When the callable type is of generic type e.g list.
                # Get origin type "list" from "list[X]".
                callable = origin.__name__
            else:
                # When the callable type is non generic type e.g int, Foo.
                callable = v.type.__name__
            return f"collections.defaultdict({callable}, \
                    {{{self.dict_key(k)}: {self.render(v)} for k, v in {arg.data}.items()}})"
        else:
            k = arg.key_field()
            v = arg.value_field()
            krvalue = self.dict_key(k)
            vrvalue = self.render(v)
            comp = f"{{{krvalue}: {vrvalue} for k, v in {arg.data}.items()}}"
            if krvalue != "k":
                return comp
            # dict(x.items()), not dict(x): a value that is not a mapping is still an error.
            return self._copy_plain(vrvalue, f"dict({arg.data}.items())", comp)

    def _copy_plain(self, rvalue: str, copy: str, comp: str) -> str:
        """
        Render the copy of a container from the code `rvalue` for its values.

        If the values are used as is, `copy` copies the container in C. If they are
        floats, which `deserialize_numbers` may convert, `comp` is used only when it is
        given. Otherwise `comp`, which converts each value.
        """
        if rvalue == "v":
            return copy
        if rvalue == "deserialize_numbers(v) if deserialize_numbers else v":
            return f"({comp} if deserialize_numbers else {copy})"
        return comp

    def typeddict(self, arg: DeField[Any]) -> str:
        """
        Render rvalue for TypedDict.

        Rendered inline as a dict literal, mirroring `Renderer.typeddict` in se.py. A key
        that is not required is emitted through a `**{...} if ... else {}` merge, so that
        an absent key stays absent instead of materializing as None.
        """
        if arg.type in self.typeddict_stack:
            raise SerdeError(
                f"Recursive TypedDict is not supported yet: {typename(arg.type)}. "
                "Use a dataclass instead, which pyserde renders through its own scope "
                "function and so can recurse."
            )
        self.typeddict_stack.append(arg.type)
        try:
            items = typeddict_items(arg.type)
            class_name = typename(arg.type)
            extra_items = typeddict_extra_items(arg.type)

            required = self._frozenset_literal(
                name for name, item in items.items() if item.required
            )
            known = None if extra_items is not None else self._frozenset_literal(items)
            # Merged first, so that a missing key is reported properly rather than escaping
            # as a bare KeyError from one of the value expressions below.
            parts = [f'**_typeddict_check_keys({arg.data}, {required}, {known}, "{class_name}")']

            for name, item in items.items():
                # Keys are the wire contract of the TypedDict itself, so they are never
                # subject to the enclosing dataclass's rename_all. Pass no `case`.
                inner = DeField(item.type, name, datavar=arg.data)
                rendered = self.render(inner)
                if item.required:
                    parts.append(f'"{name}": {rendered}')
                else:
                    parts.append(
                        f'**({{"{name}": {rendered}}} if "{name}" in {arg.data} else {{}})'
                    )

            if extra_items is not None:
                extra = InnerField(extra_items, "v", datavar="v")
                known_literal = self._frozenset_literal(items)
                parts.append(
                    f"**{{k: {self.render(extra)} for k, v in {arg.data}.items() "
                    f"if k not in {known_literal}}}"
                )
        finally:
            self.typeddict_stack.pop()

        rendered_dict = "{" + ", ".join(parts) + "}"
        if not self.strict:
            return rendered_dict
        return f'_typeddict_check_types({rendered_dict}, {class_name}, "{class_name}")'

    @staticmethod
    def _frozenset_literal(names: Iterable[str]) -> str:
        return "frozenset((" + "".join(f'"{name}", ' for name in names) + "))"

    def dict_key(self, arg: DeField[Any]) -> str:
        """
        Render rvalue for a dict key.

        Formats such as JSON/YAML stringify object keys, so an ``int``/``float`` key
        arrives as e.g. ``"1"``/``"1.5"`` on deserialization. Coerce such keys back to
        their declared numeric type even when coercion is otherwise suppressed (i.e.
        ``strict``), mirroring how stringified ``IntEnum``/``IntFlag`` keys are handled.
        ``bool`` is intentionally excluded because ``bool("false")`` is ``True``.
        """
        typ = arg.type
        if (
            isinstance(typ, type)
            and issubclass(typ, (int, float))
            and not issubclass(typ, bool)
            and not is_enum(typ)
        ):
            return f'coerce_object("{self.class_name}", "k", {typename(typ)}, {arg.data})'
        return self.render(arg)

    def enum(self, arg: DeField[Any]) -> str:
        # Pass the raw data to ``deserialize_enum``, which constructs the enum
        # member itself. Coercing the value beforehand (e.g. via ``coerce_object``)
        # would eagerly call ``EnumType(value)`` and fail for stringified keys of
        # ``IntEnum``/``IntFlag`` produced by JSON (e.g. ``"1"``).
        name = typename(arg.type)
        d = arg.data
        call = f"deserialize_enum({name}, {d})"
        if not _SIMPLE_DATA.fullmatch(d) or not _is_plain_enum(arg.type):
            return call
        # The Enum class returns the member in _value2member_map_ for a value that is
        # there: skip the call. Only str and int values, which are hashable.
        m = f"{name}._value2member_map_"
        return f"({m}[{d}] if {d}.__class__ in (str, int) and {d} in {m} else {call})"

    def primitive(self, arg: DeField[Any], suppress_coerce: bool = False) -> str:
        """
        Render rvalue for primitives.

        * `suppress_coerce`: Overrides "suppress_coerce" in the Renderer's field
        """
        typ = typename(arg.type)
        dat = arg.data
        if isinstance(arg.type, type) and issubclass(arg.type, float):
            if self.suppress_coerce and suppress_coerce:
                return f"deserialize_numbers({dat}) if deserialize_numbers else {dat}"
            else:
                assert arg.name
                escaped_arg_name = arg.name.replace('"', '\\"')
                return (
                    f"deserialize_numbers({dat}) if deserialize_numbers else "
                    f'coerce_object("{self.class_name}", "{escaped_arg_name}", {typ}, {dat})'
                )
        if self.suppress_coerce and suppress_coerce:
            return dat
        else:
            assert arg.name
            escaped_arg_name = arg.name.replace('"', '\\"')
            return f'coerce_object("{self.class_name}", "{escaped_arg_name}", {typ}, {dat})'

    def c_tor(self, arg: DeField[Any]) -> str:
        return f"{typename(arg.type)}({arg.data})"

    def c_tor_with_check(self, arg: DeField[Any], ctor: str | None = None) -> str:
        if ctor is None:
            ctor = self.c_tor(arg)
        return f"{arg.data} if isinstance({arg.data}, {typename(arg.type)}) else {ctor}"

    def union_func(self, arg: DeField[Any]) -> str:
        func_name = union_func_name(UNION_DE_PREFIX, type_args(arg.type))
        # The union function is defined in the same globals, so call it by name
        # instead of looking it up in serde_scope.funcs for every value.
        call = (
            f"{func_name}("
            "cls=cls, "
            f"data={arg.data}, "
            "reuse_instances=reuse_instances, "
            "deserialize_numbers=deserialize_numbers)"
        )
        types = _plain_union_types(self.cls, type_args(arg.type))
        if types is None or not _SIMPLE_DATA.fullmatch(arg.data):
            return call
        # The union function returns a value of one of these classes as is: skip the call.
        d = arg.data
        return f"({d} if {d}.__class__ in ({', '.join(types)},) else {call})"

    def literal(self, arg: DeField[Any]) -> str:
        literal_args: Sequence[Any] = type_args(arg.type)
        func_name = literal_func_name(literal_args)
        # The literal function is defined in the same globals, so call it by name
        # instead of looking it up in serde_scope.funcs for every value.
        call = (
            f"{func_name}("
            "cls=cls, "
            f"data={arg.data}, "
            "reuse_instances=reuse_instances, "
            "deserialize_numbers=deserialize_numbers)"
        )
        if not _SIMPLE_DATA.fullmatch(arg.data) or not all(
            type(a) in _PLAIN_LITERAL_TYPES for a in literal_args
        ):
            return call
        # The literal function returns the value if it is `in` these values, else raises.
        d = arg.data
        values = ", ".join(repr(a) for a in literal_args)
        return f"({d} if {d} in ({values},) else {call})"

    def default(self, arg: DeField[Any], code: str) -> str:
        """
        Renders supplying default value during deserialization.
        """

        def get_aliased_fields(arg: Field[Any]) -> Iterator[str]:
            return (f'"{s}"' for s in [arg.conv_name(), *arg.alias])

        if arg.flatten:
            # When a field has the `flatten` attribute, iterate over its dataclass fields.
            # This ensures that the code checks keys in the data while considering aliases.
            # An optional flattened field holds the dataclass in its type argument.
            inner = arg[0] if is_opt(arg.type) else arg
            inner_cls = get_dataclass_type(inner.type)
            assert inner_cls is not None
            flattened = []
            required = []
            for subarg in defields(inner_cls):
                aliases = get_aliased_fields(subarg)
                check = f"_exists_by_aliases({arg.datavar}, [{','.join(aliases)}])"
                flattened.append(check)
                # to_dict does not write a skipped field, and its default fills it in.
                if not (subarg.skip and subarg.supports_default()):
                    required.append(check)
            # The default is used only if no key of an optional flattened dataclass is there:
            # a missing key of the others is then reported or filled in by the dataclass.
            if is_opt(arg.type):
                exists = " or ".join(flattened)
            else:
                exists = " and ".join(required or flattened)
        else:
            if arg.alias:
                aliases = get_aliased_fields(arg)
                exists = f"_exists_by_aliases({arg.datavar}, [{','.join(aliases)}])"
            else:
                exists = f'"{arg.conv_name()}" in {arg.datavar}'

        if has_default(arg):
            return f'({code}) if {exists} else serde_scope.defaults["{arg.name}"]'
        elif has_default_factory(arg):
            return f'({code}) if {exists} else serde_scope.defaults["{arg.name}"]()'
        else:
            return code


def to_arg(
    f: DeField[T],
    index: int,
    rename_all: str | None = None,
    datavar: str = "data",
) -> DeField[T]:
    f.index = index
    f.data = datavar
    f.case = f.case or rename_all
    return f


def to_iter_arg(f: DeField[T], *args: Any, **kwargs: Any) -> DeField[T]:
    f = to_arg(f, *args, **kwargs)
    f.iterbased = True
    return f


def renderable(f: DeField[Any]) -> bool:
    return f.init and not (f.skip or f.skip_deserializing)


def keyword_only_params(cls: type[Any]) -> set[str]:
    """Names of the keyword-only parameters of `__init__`."""
    code = getattr(inspect.unwrap(cls.__init__), "__code__", None)
    if code is None:
        return set()
    return set(code.co_varnames[code.co_argcount :][: code.co_kwonlyargcount])


jinja2_env = jinja2.Environment(
    loader=jinja2.DictLoader(
        {
            "init_args": """
      {% for f in fields if not f.kw_only %}
      __{{f.name}},
      {% endfor %}
      {% for f in fields if f.kw_only %}
      {{f.name}}=__{{f.name}},
      {% endfor %}
""",
            "iter": """
def {{func}}(cls=cls, maybe_generic=None, maybe_generic_type_vars=None, data=None,
             variable_type_args=None, reuse_instances=None, deserialize_numbers=None):
  if reuse_instances is None:
    reuse_instances = {{serde_scope.reuse_instances_default}}

  maybe_generic_type_vars = maybe_generic_type_vars or {{cls_type_vars}}

  {% for f in fields %}
  __{{f.name}} = {{rvalue(arg(f,loop.index-1))}}
  {% endfor %}

  try:
  {% if init_check %}
    # The checks of beartype on __init__, inline: build the object with the __init__
    # that beartype wraps. A value that fails a check goes through cls() below, so
    # beartype raises its error as before.
    if (cls is serde_init_cls and cls.__init__ is serde_checked_init
        {% for f in fields %}
        and isinstance(__{{f.name}}, serde_init_types[{{loop.index0}}])
        {% endfor %}
    ):
      obj = object.__new__(cls)
      serde_raw_init(obj,
      {% for f in fields %}
      {%- if false %}
      {{f.name}}=__{{f.name}},
      {% else %}
      __{{f.name}},
      {% endif -%}
      {% endfor %}
      )
      return obj
  {% endif %}
    return cls(
      {% include "init_args" %}
    )
  except BeartypeCallHintParamViolation as e:
    raise SerdeError(e)
  except Exception as e:
    raise UserError(e)
""",
            "transparent_iter": """
def {{func}}(cls=cls, maybe_generic=None, maybe_generic_type_vars=None, data=None,
             variable_type_args=None, reuse_instances=None, deserialize_numbers=None):
  if reuse_instances is None:
    reuse_instances = {{serde_scope.reuse_instances_default}}

  maybe_generic_type_vars = maybe_generic_type_vars or {{cls_type_vars}}

  fake_data = (data,)
  __{{field.name}} = {{rvalue(field)}}

  try:
    return cls(
      {% if field.kw_only %}
      {{field.name}}=__{{field.name}},
      {% else %}
      __{{field.name}},
      {% endif %}
    )
  except BeartypeCallHintParamViolation as e:
    raise SerdeError(e)
  except Exception as e:
    raise UserError(e)
""",
            "dict": """
def {{func}}(cls=cls, maybe_generic=None, maybe_generic_type_vars=None, data=None,
             variable_type_args=None, reuse_instances=None, deserialize_numbers=None):
  if reuse_instances is None:
    reuse_instances = {{serde_scope.reuse_instances_default}}

  if data.__class__ is not dict and not isinstance(data, _Mapping):
    raise SerdeError(
      "Can not deserialize " + typename(type(data)) + " into {{class_name}}, expected a mapping"
    )

  {% if deny_unknown_fields and not has_flatten_dict %}
  known_fields = {{ known_fields }}
  unknown_fields = set((data or {}).keys()) - known_fields
  if unknown_fields:
    raise SerdeError(f'unknown fields: {unknown_fields}, expected one of {known_fields}')
  {% endif %}

  maybe_generic_type_vars = maybe_generic_type_vars or {{cls_type_vars}}

  {% if has_flatten_dict %}
  __flatten_known_fields = {{ known_fields }}
  __flatten_extra = {k: v for k, v in (data or {}).items() if k not in __flatten_known_fields}
  {% endif %}

  {% for f in fields %}
  {% if f.flatten and is_flatten_dict(f.type) %}
  __{{f.name}} = __flatten_extra
  {% else %}
  {% set child_scope = flattened_dataclass_child_scopes.get(f.name) %}
  {% if child_scope %}
  __{{f.name}}_flatten_data = _project_flattened_data(
    data,
    {{ child_scope.de_known_fields }},
    {{ known_fields }},
    {{ child_scope.de_has_flatten_dict }},
    {{ has_flatten_dict }},
  )
  {% set field_arg = arg(f,loop.index-1, datavar="__" ~ f.name ~ "_flatten_data") %}
  {% else %}
  {% set field_arg = arg(f,loop.index-1) %}
  {% endif %}
  {% if field_arg.supports_default() %}
  __{{f.name}} = {{rvalue(field_arg)}}
  {% else %}
  try:
    __{{f.name}} = {{rvalue(field_arg)}}
  except KeyError:
    raise SerdeError(
      "missing required field '{{field_arg.conv_name()}}' while deserializing {{class_name}}"
    )
  {% endif %}
  {% endif %}
  {% endfor %}

  try:
  {% if init_check %}
    # The checks of beartype on __init__, inline: build the object with the __init__
    # that beartype wraps. A value that fails a check goes through cls() below, so
    # beartype raises its error as before.
    if (cls is serde_init_cls and cls.__init__ is serde_checked_init
        {% for f in fields %}
        and isinstance(__{{f.name}}, serde_init_types[{{loop.index0}}])
        {% endfor %}
    ):
      obj = object.__new__(cls)
      serde_raw_init(obj,
      {% include "init_args" %}
      )
      return obj
  {% endif %}
    return cls(
      {% include "init_args" %}
    )
  except BeartypeCallHintParamViolation as e:
    raise SerdeError(e)
  except Exception as e:
    raise UserError(e)
""",
            "transparent_dict": """
def {{func}}(cls=cls, maybe_generic=None, maybe_generic_type_vars=None, data=None,
             variable_type_args=None, reuse_instances=None, deserialize_numbers=None):
  if reuse_instances is None:
    reuse_instances = {{serde_scope.reuse_instances_default}}

  maybe_generic_type_vars = maybe_generic_type_vars or {{cls_type_vars}}

  fake_dict = {"__serde_transparent__": data}
  __{{field.name}} = {{rvalue(field)}}

  try:
    return cls(
    {% if field.kw_only %}
    {{field.name}}=__{{field.name}},
    {% else %}
    __{{field.name}},
    {% endif %}
    )
  except BeartypeCallHintParamViolation as e:
    raise SerdeError(e)
  except Exception as e:
    raise UserError(e)
""",
            "union": """
def {{func}}(cls=cls, maybe_generic=None, maybe_generic_type_vars=None, data=None,
             variable_type_args=None, reuse_instances = {{serde_scope.reuse_instances_default}},
             deserialize_numbers=None):
  errors = []
  {% for t in union_args %}
  {% if is_passthrough(t) -%}
  # A plain primitive that is used as is: no need for the general code below.
  if isinstance(data, {{typename(t)}}):
    return data
  errors.append(" Failed to deserialize into {{typename(t)}}: Not a type of {{typename(t)}}")
  {% else -%}
  try:
    # create fake dict so we can reuse the normal render function
    {% if tagging.is_external() and is_taggable(t)  %}
    ensure("{{typename(t)}}" in data , "'{{typename(t)}}' key is not present")
    fake_dict = {"fake_key": data["{{typename(t)}}"]}

    {% elif tagging.is_internal() and is_taggable(t) %}
    ensure("{{tagging.tag}}" in data , "'{{tagging.tag}}' key is not present")
    ensure("{{typename(t)}}" == data["{{tagging.tag}}"], "tag '{{typename(t)}}' isn't found")
    # Drop the injected tag key so member classes with deny_unknown_fields
    # do not treat it as an unknown field.
    fake_dict = {"fake_key": {k: v for k, v in data.items() if k != "{{tagging.tag}}"}}

    {% elif tagging.is_adjacent() and is_taggable(t) %}
    ensure("{{tagging.tag}}" in data , "'{{tagging.tag}}' key is not present")
    ensure("{{tagging.content}}" in data , "'{{tagging.content}}' key is not present")
    ensure("{{typename(t)}}" == data["{{tagging.tag}}"], "tag '{{typename(t)}}' isn't found")
    fake_dict = {"fake_key": data["{{tagging.content}}"]}

    {% else %}
    fake_dict = {"fake_key": data}
    {% endif %}

    {% if is_primitive(t) or is_none(t) %}
    if not isinstance(fake_dict["fake_key"], {{typename(t)}}):
        raise Exception("Not a type of {{typename(t)}}")
    {% endif %}
    res = {{rvalue(arg(t))}}
    {% if is_typeddict(t) -%}
    ensure(is_instance(res, {{typename(t)}}), "object is not of type '{{typename(t)}}'")
    {% elif is_plain_class(t) -%}
    ensure(isinstance(res, {{typename(t)}}), "object is not of type '{{typename(t)}}'")
    {% else -%}
    ensure(is_bearable(res, {{typename(t)}}), "object is not of type '{{typename(t)}}'")
    {% endif -%}
    return res
  except Exception as e:
    errors.append(f" Failed to deserialize into {{typename(t)}}: {e}")
  {% endif -%}
  {% endfor %}
  raise SerdeError("Can not deserialize " + repr(data) + " of type " + \
          typename(type(data)) + " into {{union_name}}.\\nReasons:\\n" + "\\n".join(errors))
""",
            "literal": """
def {{func}}(cls=cls, maybe_generic=None, maybe_generic_type_vars=None, data=None,
             variable_type_args=None, reuse_instances = {{serde_scope.reuse_instances_default}},
             deserialize_numbers=None):
  if data in ({%- for v in literal_args -%}{{repr(v)}},{%- endfor -%}):
    return data
  raise SerdeError("Can not deserialize " + repr(data) + " as {{literal_name}}.")
  """,
        }
    )
)


def render_from_iter(
    cls: type[Any],
    legacy_class_deserializer: DeserializeFunc | None = None,
    type_check: TypeCheck = strict,
    class_deserializer: ClassDeserializer | None = None,
    init_check: bool = False,
) -> str:
    renderer = Renderer(
        FROM_ITER,
        cls=cls,
        legacy_class_deserializer=legacy_class_deserializer,
        suppress_coerce=(not type_check.is_coerce()),
        strict=type_check.is_strict(),
        class_deserializer=class_deserializer,
        class_name=typename(cls),
    )
    serde_scope = getattr(cls, SERDE_SCOPE)
    all_fields = defields(cls)
    fields = list(filter(renderable, all_fields))
    if serde_scope.transparent:
        field = dataclasses.replace(fields[0], alias=[], rename=None, case=None)
        field.iterbased = True
        field.index = 0
        field.data = "fake_data"
        res = jinja2_env.get_template("transparent_iter").render(
            func=FROM_ITER,
            serde_scope=serde_scope,
            field=field,
            cls_type_vars=get_type_var_names(cls),
            rvalue=renderer.render,
        )
    else:
        kw_params = keyword_only_params(cls)
        if any(f.init and not renderable(f) and f.name not in kw_params for f in all_fields):
            # A skipped positional field shifts the arguments after it. Keep them all positional.
            kw_params = set()
        for f in fields:
            f.kw_only = f.name in kw_params
        res = jinja2_env.get_template("iter").render(
            func=FROM_ITER,
            serde_scope=serde_scope,
            fields=fields,
            cls_type_vars=get_type_var_names(cls),
            rvalue=renderer.render,
            arg=to_iter_arg,
            init_check=init_check and not any(f.kw_only for f in fields),
        )

    if renderer.import_numpy:
        res = "import numpy\n" + res

    return res


def get_known_fields(f: DeField[Any], rename_all: str | None) -> list[str]:
    names: list[str] = [f.conv_name(rename_all)]
    return names + f.alias


def _collect_flattened_dataclass_child_scopes(fields: list[DeField[Any]]) -> dict[str, Scope]:
    flattened_children: dict[str, Scope] = {}
    for f in fields:
        if not f.flatten or is_flatten_dict(f.type) or f.name is None:
            continue

        child_cls = get_dataclass_type(f.type)
        if child_cls is None and is_opt(f.type):
            child_cls = next(
                (cls for arg in get_args(f.type) if (cls := get_dataclass_type(arg)) is not None),
                None,
            )

        if child_cls is not None:
            flattened_children[f.name] = cast(Scope, getattr(child_cls, SERDE_SCOPE))
    return flattened_children


def _collect_known_fields(
    fields: list[DeField[Any]], rename_all: str | None, exclude_flatten_dict: bool = False
) -> set[str]:
    """
    Collect all known field names including aliases.
    When exclude_flatten_dict is True, skips flatten dict fields from the known fields set.
    For flattened dataclass fields, includes their nested field names.
    """
    flattened_children = _collect_flattened_dataclass_child_scopes(fields)
    known: set[str] = set()
    for f in fields:
        # Skip flatten dict field itself - it captures "unknown" fields
        if exclude_flatten_dict and f.flatten and is_flatten_dict(f.type):
            continue
        # For flattened dataclass, include nested field names
        child_scope = flattened_children.get(f.name) if f.name is not None else None
        if child_scope is not None:
            known.update(child_scope.de_known_fields)
        else:
            known.update(get_known_fields(f, rename_all))
    return known


def render_from_dict(
    cls: type[Any],
    rename_all: str | None = None,
    legacy_class_deserializer: DeserializeFunc | None = None,
    type_check: TypeCheck = strict,
    class_deserializer: ClassDeserializer | None = None,
    deny_unknown_fields: bool = False,
    init_check: bool = False,
) -> str:
    renderer = Renderer(
        FROM_DICT,
        cls=cls,
        legacy_class_deserializer=legacy_class_deserializer,
        suppress_coerce=(not type_check.is_coerce()),
        strict=type_check.is_strict(),
        class_deserializer=class_deserializer,
        class_name=typename(cls),
    )
    serde_scope = getattr(cls, SERDE_SCOPE)
    all_fields = defields(cls)
    kw_params = keyword_only_params(cls)
    force_kw = False
    for field in all_fields:
        if not renderable(field):
            force_kw = True
        if force_kw or field.name in kw_params:
            field.kw_only = True
    fields = list(filter(renderable, all_fields))
    if serde_scope.transparent:
        field = dataclasses.replace(fields[0], alias=[], rename="__serde_transparent__", case=None)
        field.iterbased = False
        field.index = 0
        field.data = "fake_dict"
        serde_scope.de_known_fields = {field.conv_name()}
        serde_scope.de_has_flatten_dict = False
        res = jinja2_env.get_template("transparent_dict").render(
            func=FROM_DICT,
            serde_scope=serde_scope,
            field=field,
            type_check=type_check,
            cls_type_vars=get_type_var_names(cls),
            rvalue=renderer.render,
        )
    else:
        # Detect flatten dict field
        has_flatten_dict = any(f.flatten and is_flatten_dict(f.type) for f in fields)
        flattened_dataclass_child_scopes = _collect_flattened_dataclass_child_scopes(fields)
        has_flatten_dict_transitively = has_flatten_dict or any(
            child_scope.de_has_flatten_dict
            for child_scope in flattened_dataclass_child_scopes.values()
        )

        # Compute known fields - exclude flatten dict field itself since it captures unknown fields
        known_fields = _collect_known_fields(all_fields, rename_all, exclude_flatten_dict=True)
        serde_scope.de_known_fields = known_fields
        serde_scope.de_has_flatten_dict = has_flatten_dict_transitively

        res = jinja2_env.get_template("dict").render(
            func=FROM_DICT,
            serde_scope=serde_scope,
            fields=fields,
            type_check=type_check,
            cls_type_vars=get_type_var_names(cls),
            class_name=typename(cls),
            rvalue=renderer.render,
            arg=functools.partial(to_arg, rename_all=rename_all),
            deny_unknown_fields=deny_unknown_fields,
            known_fields=known_fields,
            has_flatten_dict=has_flatten_dict,
            is_flatten_dict=is_flatten_dict,
            flattened_dataclass_child_scopes=flattened_dataclass_child_scopes,
            init_check=init_check,
        )

    if renderer.import_numpy:
        res = "import numpy\n" + res

    return res


# Literal values whose `repr` is the code for the same value.
_PLAIN_LITERAL_TYPES = (str, int, bool, type(None))


def _union_member_arg(t: Any) -> DeField[Any]:
    return DeField(t, datavar="fake_dict", name="fake_key")


def _is_passthrough(cls: Any, t: Any) -> bool:
    """
    A primitive member of a Union, like `int` or `str`, whose value is used as is. Then
    `isinstance(data, t)` is the whole check, the same as the general code gives.
    """
    renderer = Renderer(FROM_DICT, cls=cls, suppress_coerce=True)
    return (
        not Tagging.is_taggable(t)
        and is_primitive(t)
        and is_plain_class(t)
        and renderer.render(_union_member_arg(t)) == 'fake_dict["fake_key"]'
    )


def _plain_union_types(cls: Any, union_args: Sequence[Any]) -> list[str] | None:
    """
    The names of the members of a Union if every member is `int`, `str` or `bool`
    and passthrough: the union function then returns a value of one of these classes
    as is.
    """
    if not union_args or not all(
        t in (int, str, bool) and _is_passthrough(cls, t) for t in union_args
    ):
        return None
    return [typename(t) for t in union_args]


def render_union_func(
    cls: type[Any], union_args: Sequence[type[Any]], tagging: Tagging = DefaultTagging
) -> str:
    union_name = f"Union[{', '.join([typename(a) for a in union_args])}]"

    renderer = Renderer(FROM_DICT, cls=cls, suppress_coerce=True)
    arg = _union_member_arg

    def is_passthrough(t: Any) -> bool:
        return _is_passthrough(cls, t)

    return jinja2_env.get_template("union").render(
        func=union_func_name(UNION_DE_PREFIX, union_args),
        serde_scope=getattr(cls, SERDE_SCOPE),
        union_args=union_args,
        union_name=union_name,
        tagging=tagging,
        is_taggable=Tagging.is_taggable,
        arg=arg,
        rvalue=renderer.render,
        is_passthrough=is_passthrough,
        is_plain_class=is_plain_class,
        is_primitive=is_primitive,
        is_none=is_none,
        # beartype reduces a TypedDict to Mapping[str, object], so it would accept any
        # dict at all and the first TypedDict arm would always win. Use pyserde's own
        # deep check for those arms instead.
        is_typeddict=is_typeddict,
        typename=typename,
    )


def render_literal_func(
    cls: type[Any], literal_args: Sequence[Any], tagging: Tagging = DefaultTagging
) -> str:
    literal_name = f"Literal[{', '.join([repr(a) for a in literal_args])}]"
    return jinja2_env.get_template("literal").render(
        func=literal_func_name(literal_args),
        serde_scope=getattr(cls, SERDE_SCOPE),
        literal_args=literal_args,
        literal_name=literal_name,
        tagging=tagging,
        is_taggable=Tagging.is_taggable,
        repr=repr,
        type=type,
    )
