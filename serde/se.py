"""
This module provides `serialize`, `is_serializable` `to_dict`, `to_tuple` and classes
and functions associated with serialization.
"""

from __future__ import annotations
import abc
import copy
import dataclasses
import enum
import functools
import typing
import itertools
import re
import jinja2
from dataclasses import dataclass, is_dataclass
from typing import Any, Generic, Literal, TypeVar
from collections import deque, Counter
from collections.abc import (
    Callable,
    Iterable,
    Iterator,
    Mapping,
    Set,
)

from beartype import beartype, BeartypeConf
from beartype.door import is_bearable
from typing import dataclass_transform

from .compat import (
    SerdeError,
    SerdeSkip,
    T,
    get_dataclass_type,
    get_origin,
    is_any,
    is_bare_counter,
    is_bare_deque,
    is_bare_dict,
    is_bare_list,
    is_bare_opt,
    is_bare_set,
    is_frozen_set,
    is_bare_tuple,
    is_class_var,
    is_counter,
    is_datetime,
    is_datetime_instance,
    is_deque,
    is_dict,
    is_enum,
    is_flatten_dict,
    is_generic,
    is_list,
    is_literal,
    is_none,
    is_opt,
    is_primitive,
    is_set,
    is_str_serializable,
    is_str_serializable_instance,
    is_tuple,
    is_union,
    is_variable_tuple,
    is_pep695_type_alias,
    get_pep695_type_alias_value,
    is_new_type_container,
    unwrap_type_alias,
    iter_types,
    iter_unions,
    type_args,
    typename,
)
from .core import (
    ClassSerializer,
    CACHE,
    SERDE_SCOPE,
    TO_DICT,
    TO_ITER,
    UNION_SE_PREFIX,
    DefaultTagging,
    Field,
    Scope,
    Tagging,
    TypeCheck,
    add_func,
    coerce_object,
    disabled,
    get_transparent_field,
    has_default,
    strict,
    fields,
    is_default_value,
    is_instance,
    is_plain_class,
    logger,
    skip_if_default,
    union_func_name,
    GLOBAL_CLASS_SERIALIZER,
    JSON_PASSTHROUGH_CHECKS,
)

# Lazy numpy imports to improve startup time

__all__ = ["serialize", "is_serializable", "to_dict", "to_tuple"]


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


def _is_numpy_datetime(typ: Any) -> bool:
    from .numpy import is_numpy_datetime

    return is_numpy_datetime(typ)


SerializeFunc = Callable[[type[Any], Any], Any]
""" Interface of Custom serialize function. """


def default_serializer(_cls: type[Any], obj: Any) -> Any:
    """
    Marker function to tell serde to use the default serializer. It's used when custom serializer
    is specified at the class but you want to override a field with the default serializer.
    """


def serde_legacy_custom_class_serializer(
    cls: type[Any], obj: Any, custom: SerializeFunc, default: Callable[[], Any]
) -> Any:
    try:
        return custom(cls, obj)
    except SerdeSkip:
        return default()


class Serializer(Generic[T], metaclass=abc.ABCMeta):
    """
    `Serializer` base class. Subclass this to customize serialize behaviour.

    See `serde.json.JsonSerializer` and `serde.msgpack.MsgPackSerializer` for example usage.
    """

    @classmethod
    @abc.abstractmethod
    def serialize(cls, obj: Any, **opts: Any) -> T:
        raise NotImplementedError


def _make_serialize(
    cls_name: str,
    fields: Iterable[str | tuple[str, type[Any]] | tuple[str, type[Any], Any]],
    *args: Any,
    rename_all: str | None = None,
    reuse_instances_default: bool = False,
    convert_sets_default: bool = False,
    skip_if_default: bool = False,
    skip_if_none: bool = False,
    serializer: SerializeFunc | None = None,
    tagging: Tagging = DefaultTagging,
    type_check: TypeCheck = disabled,
    serialize_class_var: bool = False,
    transparent: bool = False,
    class_serializer: ClassSerializer | None = None,
    **kwargs: Any,
) -> type[Any]:
    """
    Create a serializable class programatically.
    """
    C = dataclasses.make_dataclass(cls_name, fields, *args, **kwargs)
    C = serialize(
        C,
        rename_all=rename_all,
        reuse_instances_default=reuse_instances_default,
        convert_sets_default=convert_sets_default,
        skip_if_default=skip_if_default,
        skip_if_none=skip_if_none,
        serializer=serializer,
        tagging=tagging,
        type_check=type_check,
        serialize_class_var=serialize_class_var,
        transparent=transparent,
        **kwargs,
    )
    return C


# The `serialize` function can call itself recursively when it needs to generate code for
# unmarked dataclasses. To avoid infinite recursion, this array remembers types for which code is
# currently being generated.
GENERATION_STACK: list[type[Any]] = []


@dataclass_transform()
def serialize(
    _cls: type[T] | None = None,
    rename_all: str | None = None,
    reuse_instances_default: bool = False,
    convert_sets_default: bool = False,
    skip_if_default: bool = False,
    skip_if_none: bool = False,
    serializer: SerializeFunc | None = None,
    tagging: Tagging = DefaultTagging,
    type_check: TypeCheck = strict,
    serialize_class_var: bool = False,
    transparent: bool = False,
    class_serializer: ClassSerializer | None = None,
    **kwargs: Any,
) -> type[T]:
    """
    A dataclass with this decorator is serializable into any of the data formats
    supported by pyserde.

    >>> from datetime import datetime
    >>> from serde import serialize
    >>> from serde.json import to_json
    >>>
    >>> @serialize
    ... class Foo:
    ...     i: int
    ...     s: str
    ...     f: float
    ...     b: bool
    >>>
    >>> to_json(Foo(i=10, s='foo', f=100.0, b=True))
    '{"i":10,"s":"foo","f":100.0,"b":true}'
    """

    def wrap(cls: type[T]) -> type[T]:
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
        scope.se_rename_all = rename_all
        scope.se_plain = (
            rename_all is None
            and serializer is None
            and class_serializer is None
            and not type_check.is_coerce()
            and not serialize_class_var
            and not transparent
        )
        JSON_PASSTHROUGH_CHECKS.clear()

        class_serializers: list[ClassSerializer] = list(
            itertools.chain(GLOBAL_CLASS_SERIALIZER, [class_serializer] if class_serializer else [])
        )

        # Set some globals for all generated functions
        g["cls"] = cls
        g["copy"] = copy
        g["serde_scope"] = scope
        g["SerdeError"] = SerdeError
        g["enum_value"] = enum_value
        g["is_dataclass"] = is_dataclass
        g["typename"] = typename  # used in union functions
        g["is_instance"] = is_instance  # used in union functions
        g["NoneType"] = type(None)  # used in unions of plain types
        g["to_obj"] = to_obj
        g["typing"] = typing
        g["Literal"] = Literal
        g["TypeCheck"] = TypeCheck
        g["disabled"] = disabled
        g["coerce_object"] = (
            functools.partial(coerce_object, coercer=type_check.coercer)
            if type_check.coercer
            else coerce_object
        )
        g["class_serializers"] = class_serializers
        if serializer:
            g["serde_legacy_custom_class_serializer"] = functools.partial(
                serde_legacy_custom_class_serializer, custom=serializer
            )

        # Collect types used in the generated code.
        for typ in iter_types(cls, skip_metadata_key="serde_serializer"):
            # When we encounter a dataclass not marked with serialize, then also generate serialize
            # functions for it.
            if is_dataclass_without_se(typ) and typ is not cls:
                # We call serialize and not wrap to make sure that we will use the default serde
                # configuration for generating the serialization function.
                serialize(typ)

            if is_primitive(typ) and not is_enum(typ):
                continue
            if is_generic(typ):
                # Store the origin class (not the generic alias) so generated code referencing
                # typename(typ) resolves to the class itself rather than a subscripted alias.
                g[typename(typ)] = get_origin(typ)
            else:
                g[typename(typ)] = typ

        # render all union functions
        for union in iter_unions(cls, skip_metadata_key="serde_serializer"):
            union_args = list(type_args(union))
            union_key = union_func_name(UNION_SE_PREFIX, union_args)
            add_func(scope, union_key, render_union_func(cls, union_args, tagging), g)
            scope.union_se_args[union_key] = union_args

        add_field_serializers_to_scope(sefields(cls, serialize_class_var), g, serialize_class_var)

        add_func(
            scope,
            TO_ITER,
            render_to_tuple(cls, serializer, type_check, serialize_class_var, class_serializer),
            g,
        )
        add_func(
            scope,
            TO_DICT,
            render_to_dict(
                cls, rename_all, serializer, type_check, serialize_class_var, class_serializer
            ),
            g,
        )

        logger.debug(f"{typename(cls)}: {SERDE_SCOPE} {scope}")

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


def is_serializable(instance_or_class: Any) -> bool:
    """
    Test if an instance or class is serializable.

    >>> @serialize
    ... class Foo:
    ...     pass

    Testing `Foo` class object returns `True`.
    >>> is_serializable(Foo)
    True

    Testing `Foo` object also returns `True`.
    >>> is_serializable(Foo())
    True
    """
    return hasattr(instance_or_class, SERDE_SCOPE)


def is_dataclass_without_se(cls: type[Any]) -> bool:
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
    return TO_DICT not in scope.funcs


def find_global_class_serializer(typ: type[Any]) -> ClassSerializer | None:
    """Return a globally registered class serializer that handles ``typ``, if any.

    This mirrors the lookup used when rendering dataclass fields, so a serializer
    registered with ``serde.add_serializer`` also applies when an instance of
    ``typ`` is passed directly to ``to_dict``/``to_tuple`` instead of nested in a
    dataclass (https://github.com/yukinarit/pyserde/issues/514).
    """
    for class_serializer in GLOBAL_CLASS_SERIALIZER:
        for method in class_serializer.__class__.serialize.methods:  # type: ignore[attr-defined]
            # signature.types[1] is the value type; index 0 is ``self``.
            if method.signature.types[1] is typ:
                return class_serializer
    return None


def _generated_func(o: Any, func_name: str) -> Callable[..., Any] | None:
    """
    The generated `func_name` function of `o` if `o` is an object of a pyserde class
    and no global class serializer is registered for its class, else None. Calling it
    gives the same result as the full path of `to_obj`, without its checks.
    """
    scope: Scope | None = getattr(o, SERDE_SCOPE, None)
    if scope is None:
        return None
    if GLOBAL_CLASS_SERIALIZER and find_global_class_serializer(type(o)) is not None:
        return None
    return scope.funcs.get(func_name)


def _serializable_to_obj(
    o: Any, named: bool, reuse_instances: bool | None, convert_sets: bool | None, skip_none: bool
) -> Any:
    serde_scope: Scope = getattr(o, SERDE_SCOPE)
    func_name = TO_DICT if named else TO_ITER
    return serde_scope.funcs[func_name](
        o,
        reuse_instances=reuse_instances,
        convert_sets=convert_sets,
        skip_none=skip_none,
    )


def to_obj(
    o: Any,
    named: bool,
    reuse_instances: bool | None = None,
    convert_sets: bool | None = None,
    skip_none: bool = False,
    c: Any | None = None,
) -> Any:
    try:
        # Fast path for an object of a pyserde class: call its generated function
        # directly. A type in `c` (e.g. a Union) takes the full path.
        if c is None:
            func = _generated_func(o, TO_DICT if named else TO_ITER)
            if func is not None:
                return func(o, reuse_instances, convert_sets, skip_none)

        thisfunc = functools.partial(
            to_obj,
            named=named,
            reuse_instances=reuse_instances,
            convert_sets=convert_sets,
            skip_none=skip_none,
        )

        # A PEP 695 type alias (``type T = Foo | Bar``) is a TypeAliasType, not
        # the aliased type itself, so unwrap it to recognize e.g. a union.
        if c is not None and is_pep695_type_alias(c):
            c = get_pep695_type_alias_value(c)

        # If a class in the argument is a non-dataclass class e.g. Union[Foo, Bar],
        # pyserde generates a wrapper (de)serializable dataclass on the fly,
        # and use it to serialize the object.
        if c and is_union(c) and not is_opt(c):
            return CACHE.serialize_union(c, o, convert_sets, skip_none)

        if o is None:
            return None
        class_serializer = find_global_class_serializer(type(o))
        if class_serializer is not None:
            return class_serializer.serialize(o)
        if is_enum(type(o)):
            return enum_value(type(o), o)
        if is_dataclass_without_se(o):
            # Do not automatically implement beartype if dataclass without serde decorator
            # is passed, because it is surprising for users
            # See https://github.com/yukinarit/pyserde/issues/480
            serialize(type(o), type_check=disabled)
            return _serializable_to_obj(o, named, reuse_instances, convert_sets, skip_none)
        elif is_serializable(o):
            return _serializable_to_obj(o, named, reuse_instances, convert_sets, skip_none)
        elif is_bearable(o, list):  # type: ignore[arg-type]  # pyright: ignore[reportArgumentType]
            return [thisfunc(e) for e in o]
        elif is_bearable(o, tuple):  # type: ignore[arg-type]  # pyright: ignore[reportArgumentType]
            return tuple(thisfunc(e) for e in o)
        elif isinstance(o, Mapping):
            return {thisfunc(k): thisfunc(v) for k, v in o.items()}
        elif isinstance(o, Set):
            return [thisfunc(e) for e in o]
        elif isinstance(o, deque):
            return [thisfunc(e) for e in o]
        elif isinstance(o, Counter):
            return dict(o)
        elif is_str_serializable_instance(o) or is_datetime_instance(o):
            se_cls = o.__class__ if not c or c is Any else c
            return CACHE.serialize(
                se_cls,
                o,
                reuse_instances=reuse_instances,
                convert_sets=convert_sets,
                skip_none=skip_none,
            )

        return o

    except Exception as e:
        raise SerdeError(e) from None


def astuple(v: Any) -> tuple[Any, ...]:
    """
    Serialize object into tuple.
    """
    return to_tuple(v, reuse_instances=False, convert_sets=False)


def to_tuple(
    o: Any,
    c: type[Any] | None = None,
    reuse_instances: bool | None = None,
    convert_sets: bool | None = None,
    skip_none: bool = False,
) -> tuple[Any, ...]:
    """
    Serialize object into tuple.

    >>> @serialize
    ... class Foo:
    ...     i: int
    ...     s: str = 'foo'
    ...     f: float = 100.0
    ...     b: bool = True
    >>>
    >>> to_tuple(Foo(i=10))
    (10, 'foo', 100.0, True)

    You can pass any type supported by pyserde. For example,

    >>> lst = [Foo(i=10), Foo(i=20)]
    >>> to_tuple(lst)
    [(10, 'foo', 100.0, True), (20, 'foo', 100.0, True)]
    """
    if c is None:
        # The fast path of to_obj, without the extra call.
        func = _generated_func(o, TO_ITER)
        if func is not None:
            try:
                return func(o, reuse_instances, convert_sets, skip_none)  # type: ignore[no-any-return]
            except Exception as e:
                raise SerdeError(e) from None
    return to_obj(  # type: ignore
        o,
        named=False,
        c=c,
        reuse_instances=reuse_instances,
        convert_sets=convert_sets,
        skip_none=skip_none,
    )


def asdict(v: Any) -> dict[Any, Any]:
    """
    Serialize object into dictionary.
    """
    return to_dict(v, reuse_instances=False, convert_sets=False)


def to_dict(
    o: Any,
    c: type[Any] | None = None,
    reuse_instances: bool | None = None,
    convert_sets: bool | None = None,
    skip_none: bool = False,
) -> dict[Any, Any]:
    """
    Serialize object into python dictionary. This function ensures that the dataclass's fields are
    accurately represented as key-value pairs in the resulting dictionary.

    * `o`: Any pyserde object that you want to convert to `dict`
    * `c`: Optional class argument
    * `reuse_instances`: pyserde will pass instances (e.g. Path, datetime) directly to serializer
    instead of converting them to serializable representation e.g. string. This behaviour allows
    to delegate serializtation to underlying data format packages e.g. `pyyaml` and potentially
    improve performance.
    * `convert_sets`: This option controls how sets are handled during serialization and
    deserialization. When `convert_sets` is set to True, pyserde will convert sets to lists during
    serialization and back to sets during deserialization. This is useful for data formats that
    do not natively support sets.
    * `skip_none`: When set to True, any field in the class with a None value is excluded from the
    serialized output. Defaults to False.

    >>> from serde import serde
    >>> @serde
    ... class Foo:
    ...     i: int
    ...     s: str = 'foo'
    ...     f: float = 100.0
    ...     b: bool = True
    >>>
    >>> to_dict(Foo(i=10))
    {'i': 10, 's': 'foo', 'f': 100.0, 'b': True}

    You can serialize not only pyserde objects but also objects of any supported types. For example,
    the following example serializes list of pyserde objects into dict.

    >>> lst = [Foo(i=10), Foo(i=20)]
    >>> to_dict(lst)
    [{'i': 10, 's': 'foo', 'f': 100.0, 'b': True}, {'i': 20, 's': 'foo', 'f': 100.0, 'b': True}]
    """
    if c is None:
        # The fast path of to_obj, without the extra call.
        func = _generated_func(o, TO_DICT)
        if func is not None:
            try:
                return func(o, reuse_instances, convert_sets, skip_none)  # type: ignore[no-any-return]
            except Exception as e:
                raise SerdeError(e) from None
    return to_obj(  # type: ignore
        o,
        named=True,
        c=c,
        reuse_instances=reuse_instances,
        convert_sets=convert_sets,
        skip_none=skip_none,
    )


@dataclass
class SeField(Field[T]):
    """
    Field class for serialization.
    """

    @property
    def varname(self) -> str:
        """
        Get variable name in the generated code e.g. obj.a.b
        """
        var = getattr(self.parent, "varname", None) if self.parent else None
        if var:
            return f"{var}.{self.name}"
        else:
            if self.name is None:
                raise SerdeError("Field name is None.")
            return self.name

    def __getitem__(self, n: int) -> SeField[Any]:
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
        }
        return SeField(typ, name=None, **opts)


def sefields(cls: type[Any], serialize_class_var: bool = False) -> Iterator[SeField[Any]]:
    """
    Iterate fields for serialization.
    """
    serde_scope: Scope = getattr(cls, SERDE_SCOPE)
    for f in fields(
        SeField,
        cls,
        serialize_class_var=serialize_class_var,
        skip_if_default_default=serde_scope.skip_if_default_default,
        skip_if_none_default=serde_scope.skip_if_none_default,
    ):
        f.parent = SeField(None, "obj")  # type: ignore
        yield f


def add_field_serializers_to_scope(
    sfields: Iterator[SeField[Any]],
    g: dict[str, Any],
    serialize_class_var: bool = False,
    path: str = "",
) -> None:
    """
    Register custom field serializers and skip_if predicates in the generated globals.

    A flattened dataclass field is rendered inline in the enclosing class's serialize
    function, so the custom serializers and skip_if predicates of its inner fields must
    be available in this scope too, not only those of the top-level fields (#453).

    * `path`: The path of the flattened field that has `sfields`, e.g. "obj.a"
    """
    for f in sfields:
        if f.skip_if:
            name = _flattened_skip_if_name(path, f) if path else f.skip_if.name
            g[name] = f.skip_if
            if _is_skip_if_default(f):
                default = typing.cast(Any, f.skip_if.inner).keywords["default"]
                g[f"{name}_value"] = functools.partial(is_default_value, default=default)
        if f.serializer:
            g[f.serializer.name] = f.serializer
        if f.flatten:
            inner = f[0] if is_opt(f.type) else f
            inner_cls = get_dataclass_type(inner.type)
            if inner_cls is not None:
                add_field_serializers_to_scope(
                    sefields(inner_cls, serialize_class_var),
                    g,
                    serialize_class_var,
                    f"{path or 'obj'}.{f.name}",
                )


def _flattened_skip_if_name(path: str, f: SeField[Any]) -> str:
    """
    Name of the skip_if predicate of a field in a flattened dataclass. It has the path,
    because the enclosing class can have a field with the same name.
    """
    assert f.skip_if
    return f"{path.replace('.', '__')}__{f.skip_if.name}"


jinja2_env = jinja2.Environment(
    loader=jinja2.DictLoader(
        {
            "dict": """
def {{func}}(obj, reuse_instances = None, convert_sets = None, skip_none = False):
  if reuse_instances is None:
    reuse_instances = {{serde_scope.reuse_instances_default}}
  if convert_sets is None:
    convert_sets = {{serde_scope.convert_sets_default}}
  if obj.__class__ is not cls and not is_dataclass(obj):
    return copy.deepcopy(obj)

  {% if literal_fields is not none -%}
  if not skip_none:
    return {
    {% for key, f in literal_fields -%}
      "{{key}}": {{rvalue(f)}},
    {% endfor -%}
    }

  {% endif -%}
  res = {}
  {% for f in fields -%}
  {% if lvalue(f) and not (f.skip or f.skip_serializing) -%}
  subres = {{rvalue(f)}}
  {% if lvalue(f) == '__FLATTEN_DICT__' -%}
  # Merge flattened dict into result (declared fields take precedence)
  if subres:
    for __k, __v in subres.items():
      if __k not in res:
        res[__k] = __v
  {% elif f.skip_if -%}
  if {{not_skipped(f, f.skip_if.name)}}:
    {{lvalue(f)}} = subres
    {% for line in flattened_skip_if(f) -%}
    {{line}}
    {% endfor %}
  {% elif is_flatten_opt(f) -%}
  # A flattened field that is None adds no keys, and missing keys deserialize to None
  if {{f.varname}} is not None:
    {{lvalue(f)}} = subres
  {% else -%}
  if skip_none:
    if subres is not None:
      {{lvalue(f)}} = subres
  else:
    {{lvalue(f)}} = subres
  {% endif -%}
  {% endif %}
  {% if not (f.skip or f.skip_serializing) and not (f.skip_if and lvalue(f)) -%}
  {% for line in flattened_skip_if(f) -%}
  {{line}}
  {% endfor -%}
  {% endif %}

  {% endfor -%}
  return res
""",
            "transparent_dict": """
def {{func}}(obj, reuse_instances = None, convert_sets = None, skip_none = False):
  if reuse_instances is None:
    reuse_instances = {{serde_scope.reuse_instances_default}}
  if convert_sets is None:
    convert_sets = {{serde_scope.convert_sets_default}}
  if obj.__class__ is not cls and not is_dataclass(obj):
    return copy.deepcopy(obj)

  res = {{rvalue(field)}}
  if skip_none and res is None:
    return None
  return res
""",
            "iter": """
def {{func}}(obj, reuse_instances=None, convert_sets=None, skip_none=False):
  if reuse_instances is None:
    reuse_instances = {{serde_scope.reuse_instances_default}}
  if convert_sets is None:
    convert_sets = {{serde_scope.convert_sets_default}}
  if obj.__class__ is not cls and not is_dataclass(obj):
    return copy.deepcopy(obj)

  return (
  {% for f in fields -%}
  {% if not (f.skip|default(False) or f.skip_serializing|default(False)) %}
  {{rvalue(f)}},
  {% endif -%}
  {% endfor -%}
  )
""",
            "transparent_iter": """
def {{func}}(obj, reuse_instances=None, convert_sets=None, skip_none=False):
  if reuse_instances is None:
    reuse_instances = {{serde_scope.reuse_instances_default}}
  if convert_sets is None:
    convert_sets = {{serde_scope.convert_sets_default}}
  if obj.__class__ is not cls and not is_dataclass(obj):
    return copy.deepcopy(obj)

  res = {{rvalue(field)}}
  if skip_none and res is None:
    return None
  return res
""",
            "union": """
def {{func}}(obj, reuse_instances, convert_sets, skip_none=False):
  union_args = serde_scope.union_se_args['{{func}}']

  {% for t in union_args %}
  {% if is_plain_class(t) -%}
  if isinstance(obj, union_args[{{loop.index0}}]):
  {%- else -%}
  if is_instance(obj, union_args[{{loop.index0}}]):
  {%- endif %}
    {% if tagging.is_external() and is_taggable(t) %}
    return {"{{typename(t)}}": {{rvalue(arg(t))}}}

    {% elif tagging.is_internal() and is_taggable(t) %}
    res = {{rvalue(arg(t))}}
    res["{{tagging.tag}}"] = "{{typename(t)}}"
    return res

    {% elif tagging.is_adjacent() and is_taggable(t) %}
    res = {"{{tagging.content}}": {{rvalue(arg(t))}}}
    res["{{tagging.tag}}"] = "{{typename(t)}}"
    return res

    {% else %}
    return {{rvalue(arg(t))}}
    {% endif %}
  {% endfor %}
  raise SerdeError("Can not serialize " + \
                   repr(obj) + \
                   " of type " + \
                   typename(type(obj)) + \
                   {{repr(" for " + union_name)}})
""",
        }
    )
)


def render_to_tuple(
    cls: type[Any],
    legacy_class_serializer: SerializeFunc | None = None,
    type_check: TypeCheck = strict,
    serialize_class_var: bool = False,
    class_serializer: ClassSerializer | None = None,
) -> str:
    renderer = Renderer(
        TO_ITER,
        legacy_class_serializer,
        suppress_coerce=(not type_check.is_coerce()),
        serialize_class_var=serialize_class_var,
        class_serializer=class_serializer,
        class_name=typename(cls),
    )
    serde_scope = getattr(cls, SERDE_SCOPE)
    if serde_scope.transparent:
        transparent = [
            f for f in sefields(cls, serialize_class_var) if not (f.skip or f.skip_serializing)
        ]
        return jinja2_env.get_template("transparent_iter").render(
            func=TO_ITER,
            serde_scope=serde_scope,
            field=transparent[0],
            type_check=type_check,
            rvalue=renderer.render,
        )
    else:
        return jinja2_env.get_template("iter").render(
            func=TO_ITER,
            serde_scope=serde_scope,
            fields=sefields(cls, serialize_class_var),
            type_check=type_check,
            rvalue=renderer.render,
        )


def render_to_dict(
    cls: type[Any],
    case: str | None = None,
    legacy_class_serializer: SerializeFunc | None = None,
    type_check: TypeCheck = strict,
    serialize_class_var: bool = False,
    class_serializer: ClassSerializer | None = None,
) -> str:
    renderer = Renderer(
        TO_DICT,
        legacy_class_serializer,
        suppress_coerce=(not type_check.is_coerce()),
        class_serializer=class_serializer,
        class_name=typename(cls),
    )
    lrenderer = LRenderer(case, serialize_class_var)
    serde_scope = getattr(cls, SERDE_SCOPE)
    if serde_scope.transparent:
        transparent = [
            f for f in sefields(cls, serialize_class_var) if not (f.skip or f.skip_serializing)
        ]
        return jinja2_env.get_template("transparent_dict").render(
            func=TO_DICT,
            serde_scope=serde_scope,
            field=transparent[0],
            type_check=type_check,
            lvalue=lrenderer.render,
            rvalue=renderer.render,
        )
    else:
        fields = list(sefields(cls, serialize_class_var))
        return jinja2_env.get_template("dict").render(
            func=TO_DICT,
            serde_scope=serde_scope,
            fields=fields,
            literal_fields=_literal_fields(fields, lrenderer, case),
            type_check=type_check,
            lvalue=lrenderer.render,
            rvalue=renderer.render,
            is_flatten_opt=_is_flatten_opt,
            not_skipped=functools.partial(_render_not_skipped, renderer=renderer),
            flattened_skip_if=functools.partial(
                _render_flattened_skip_if, lrenderer=lrenderer, renderer=renderer
            ),
        )


def _literal_fields(
    fields: Iterable[SeField[Any]], lrenderer: LRenderer, case: str | None
) -> list[tuple[str, SeField[Any]]] | None:
    """
    The (key, field) pairs to build the dict as one literal when `skip_none` is False,
    or None if a field needs more than `res["key"] = value`: `flatten` or `skip_if`.
    """
    pairs = []
    for f in fields:
        if f.skip or f.skip_serializing:
            continue
        key = f.conv_name(case)
        if f.skip_if or f.flatten or lrenderer.render(f) != f'res["{key}"]':
            return None
        pairs.append((key, f))
    return pairs


def _is_skip_if_default(arg: SeField[Any]) -> bool:
    """
    Test if `skip_if_default` can compare the value of the field itself with the default.

    A factory may return another value when the data is read, like `date.today`. So its value is
    used only if it is a container, which needs a factory to have a default.
    """
    if (
        arg.skip_if is None
        or getattr(arg.skip_if.inner, "func", None) is not skip_if_default
        or not arg.supports_default()
    ):
        return False
    default = typing.cast(Any, arg.skip_if.inner).keywords["default"]
    return has_default(arg) or isinstance(default, (list, tuple, set, frozenset, deque, dict))


def _render_not_skipped(arg: SeField[Any], predicate: str, renderer: Renderer) -> str:
    """
    Render the condition to write a field with `skip_if`, whose serialized value is `subres`.

    The default of a field is not serialized, e.g. it is an Enum member or a datetime. So
    `skip_if_default` also checks the value itself, if serializing can change it. A field with
    a custom `serializer` only compares what the serializer returns.
    """
    cond = f"not {predicate}(subres)"
    if _is_skip_if_default(arg) and not arg.serializer and renderer.render(arg) != arg.varname:
        cond += f" and not {predicate}_value({arg.varname})"
    return cond


def _render_flattened_skip_if(
    arg: SeField[Any], lrenderer: LRenderer, renderer: Renderer
) -> list[str]:
    """
    Render the lines that write the fields with `skip_if` of a flattened dataclass.

    The other fields are written with one assignment, see `LRenderer.flatten` and
    `Renderer.dataclass`. A field with `skip_if` needs its own check.
    """
    if not arg.flatten or arg.serializer:
        return []
    inner = arg
    if is_opt(arg.type):
        inner = arg[0]
        inner.name = arg.varname
    cls = get_dataclass_type(inner.type)
    if cls is None:
        return []

    # Each flattened class owns its rename_all setting. The regular flatten renderer
    # creates a renderer for the class it is entering, so conditional assignments must
    # do the same at every nesting level.
    child_lrenderer = LRenderer(
        getattr(cls, SERDE_SCOPE).se_rename_all, lrenderer.serialize_class_var
    )
    lines: list[str] = []
    for f in sefields(cls, lrenderer.serialize_class_var):
        f.parent = inner
        if f.skip or f.skip_serializing:
            continue
        lvalue = child_lrenderer.render(f)
        nested = _render_flattened_skip_if(f, child_lrenderer, renderer)
        if f.skip_if and lvalue and lvalue != "__FLATTEN_DICT__":
            lines.append(f"subres = {renderer.render(f)}")
            predicate = _flattened_skip_if_name(inner.varname, f)
            lines.append(f"if {_render_not_skipped(f, predicate, renderer)}:")
            lines.extend(f"  {line}" for line in [f"{lvalue} = subres", *nested])
        else:
            lines.extend(nested)
    if lines and inner is not arg:
        return [f"if {arg.varname} is not None:", *(f"  {line}" for line in lines)]
    return lines


def _is_flatten_opt(arg: SeField[Any]) -> bool:
    """
    Test if the field is a flattened Optional[dataclass] of the class being serialized.
    """
    return (
        # The parent of a field of the class itself is "obj", which has no parent
        arg.parent is not None
        and getattr(arg.parent, "parent", None) is None
        and bool(arg.flatten)
        and is_opt(arg.type)
        and not is_bare_opt(arg.type)
        and get_dataclass_type(arg[0].type) is not None
    )


def render_union_func(
    cls: type[Any], union_args: list[type[Any]], tagging: Tagging = DefaultTagging
) -> str:
    """
    Render function that serializes a field with union type.
    """
    union_name = f"Union[{', '.join([typename(a) for a in union_args])}]"
    renderer = Renderer(TO_DICT, suppress_coerce=True, class_name=typename(cls))
    return jinja2_env.get_template("union").render(
        func=union_func_name(UNION_SE_PREFIX, union_args),
        serde_scope=getattr(cls, SERDE_SCOPE),
        union_args=union_args,
        union_name=union_name,
        tagging=tagging,
        is_taggable=Tagging.is_taggable,
        is_plain_class=is_plain_class,
        arg=lambda x: SeField(x, "obj"),
        rvalue=renderer.render,
        typename=typename,
        repr=repr,
    )


@dataclass
class LRenderer:
    """
    Render lvalue for various types.
    """

    case: str | None
    serialize_class_var: bool = False

    def render(self, arg: SeField[Any]) -> str:
        """
        Render lvalue
        """
        if arg.flatten:
            if get_dataclass_type(arg.type) is not None:
                return self.flatten(arg)
            elif is_opt(arg.type):
                inner = arg[0]
                if get_dataclass_type(inner.type) is not None:
                    return self.flatten(inner)
            elif is_flatten_dict(arg.type):
                # Special marker for flatten dict - handled by template
                return "__FLATTEN_DICT__"

        return f'res["{arg.conv_name(self.case)}"]'

    def flatten(self, arg: SeField[Any]) -> str:
        """
        Render field with flatten attribute.
        """
        cls = get_dataclass_type(arg.type)
        assert cls is not None
        # The fields are named by the rename_all of their own class, as from_dict reads them
        lrenderer = LRenderer(getattr(cls, SERDE_SCOPE).se_rename_all, self.serialize_class_var)
        flattened = []
        for f in sefields(cls, self.serialize_class_var):
            # `Renderer.dataclass` leaves out the values of these fields too. A field with
            # `skip_if` is written by `_render_flattened_skip_if`.
            if not (f.skip or f.skip_serializing or f.skip_if):
                flattened.append(lrenderer.render(f))
        return ", ".join(filter(None, flattened))


@dataclass
class Renderer:
    """
    Render rvalue for code generation.
    """

    func: str
    legacy_class_serializer: SerializeFunc | None = None
    suppress_coerce: bool = False
    """ Suppress type coercing because generated union serializer has its own type checking """
    serialize_class_var: bool = False
    class_serializer: ClassSerializer | None = None
    class_name: str | None = None

    def render(self, arg: SeField[Any]) -> str:
        """
        Render rvalue
        """
        if typing.get_origin(arg.type) is typing.Annotated:
            return self.render(dataclasses.replace(arg, type=typing.get_args(arg.type)[0]))

        return self._render_unwrapped(arg)

    def _render_unwrapped(self, arg: SeField[Any]) -> str:
        implemented_methods: dict[type[Any], int] = {}
        class_serializers: Iterable[ClassSerializer] = itertools.chain(
            GLOBAL_CLASS_SERIALIZER, [self.class_serializer] if self.class_serializer else []
        )
        for n, class_serializer in enumerate(class_serializers):
            for method in class_serializer.__class__.serialize.methods:  # type: ignore
                implemented_methods[method.signature.types[1]] = n

        custom_serializer_available = arg.type in implemented_methods
        if custom_serializer_available and not arg.serializer:
            res = f"class_serializers[{implemented_methods[arg.type]}].serialize({arg.varname})"
        elif arg.serializer and arg.serializer.inner is not default_serializer:
            res = self.custom_field_serializer(arg)
        elif is_dataclass(arg.type):
            res = self.dataclass(arg)
        elif self.func == TO_DICT and _is_flatten_opt(arg):
            res = f"({self.opt(arg)}) if {arg.varname} is not None else None"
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
        elif is_dict(arg.type):
            res = self.dict(arg)
        elif is_tuple(arg.type):
            res = self.tuple(arg)
        elif is_enum(arg.type):
            res = self.enum(arg)
        elif _is_numpy_datetime(arg.type):
            from .numpy import serialize_numpy_datetime

            res = serialize_numpy_datetime(arg)
        elif _is_numpy_scalar(arg.type):
            from .numpy import serialize_numpy_scalar

            res = serialize_numpy_scalar(arg)
        elif _is_numpy_array(arg.type):
            from .numpy import serialize_numpy_array

            res = serialize_numpy_array(arg)
        elif _is_numpy_jaxtyping(arg.type):
            from .numpy import serialize_numpy_array

            res = serialize_numpy_array(arg)
        elif is_primitive(arg.type):
            res = self.primitive(arg)
        elif is_union(arg.type):
            res = self.union_func(arg)
        elif is_str_serializable(arg.type):
            res = f"{arg.varname} if reuse_instances else {self.string(arg)}"
        elif is_datetime(arg.type):
            res = f"{arg.varname} if reuse_instances else {arg.varname}.isoformat()"
        elif is_none(arg.type):
            res = "None"
        elif is_any(arg.type) or is_bearable(arg.type, TypeVar):  # type: ignore[arg-type]  # pyright: ignore
            res = f"to_obj({arg.varname}, True, False, convert_sets, skip_none, typing.Any)"
        elif is_generic(arg.type):
            origin = get_origin(arg.type)
            assert origin
            return self.render(dataclasses.replace(arg, type=origin))
        elif is_literal(arg.type):
            res = self.literal(arg)
        elif is_class_var(arg.type):
            arg.type = type_args(arg.type)[0]
            res = self.render(arg)
        elif is_pep695_type_alias(arg.type) or is_new_type_container(arg.type):
            res = self.render(dataclasses.replace(arg, type=unwrap_type_alias(arg.type)))
        else:
            raise SerdeError(f"Unsupported type: {typename(arg.type)}")

        # Custom field serializer overrides custom class serializer.
        if self.legacy_class_serializer and not arg.serializer and not custom_serializer_available:
            return (
                "serde_legacy_custom_class_serializer("
                f"{typename(arg.type)}, "
                f"{arg.varname}, "
                f"default=lambda: {res})"
            )
        else:
            return res

    def custom_field_serializer(self, arg: SeField[Any]) -> str:
        """
        Render rvalue for the field with custom serializer.
        """
        assert arg.serializer
        return f"{arg.serializer.name}({arg.varname})"

    def dataclass(self, arg: SeField[Any]) -> str:
        """
        Render rvalue for dataclass.
        """
        if arg.flatten:
            flattened = []
            for f in sefields(arg.type, self.serialize_class_var):
                f.parent = arg
                # `skip_if` has no effect in to_tuple.
                skip_if = f.skip_if and self.func == TO_DICT
                if not (f.skip or f.skip_serializing or skip_if):
                    flattened.append(self.render(f))
            # from_iter reads one item for a dataclass that has no fields left.
            empty = "()" if self.func == TO_ITER else ""
            return ", ".join(filter(None, flattened)) or empty
        else:
            return (
                f"{arg.varname}.{SERDE_SCOPE}.funcs['{self.func}']({arg.varname}, "
                "reuse_instances=reuse_instances, convert_sets=convert_sets, skip_none=skip_none)"
            )

    def opt(self, arg: SeField[Any]) -> str:
        """
        Render rvalue for optional.
        """
        if is_bare_opt(arg.type):
            return f"{arg.varname} if {arg.varname} is not None else None"

        inner = arg[0]
        inner.name = arg.varname
        if arg.flatten:
            return self.render(inner)
        else:
            return f"({self.render(inner)}) if {arg.varname} is not None else None"

    def list(self, arg: SeField[Any]) -> str:
        """
        Render rvalue for list.
        """
        if is_bare_list(arg.type):
            origin = get_origin(arg.type) or arg.type
            return arg.varname if origin is list else f"list({arg.varname})"
        else:
            earg = arg[0]
            earg.name = "v"
            rvalue = self.render(earg)
            if rvalue == "v":
                # The elements are used as is: copy the list in C, not in a Python loop.
                return f"list({arg.varname})"
            comp = f"[{rvalue} for v in {arg.varname}]"
            return self._copy_plain_union(earg, rvalue, arg.varname, f"list({arg.varname})", comp)

    def set(self, arg: SeField[Any]) -> str:
        """
        Render rvalue for set.
        """
        if is_bare_set(arg.type):
            return f"list({arg.varname}) if convert_sets else {arg.varname}"
        else:
            earg = arg[0]
            earg.name = "v"
            rvalue = self.render(earg)
            # A frozenset stays a frozenset: it may be an item of a set.
            ctor = "frozenset" if is_frozen_set(arg.type) else "set"
            if rvalue == "v":
                return f"list({arg.varname}) if convert_sets else {ctor}({arg.varname})"
            comp = (
                f"[{rvalue} for v in {arg.varname}] "
                f"if convert_sets else {ctor}({rvalue} for v in {arg.varname})"
            )
            copy = f"(list({arg.varname}) if convert_sets else {ctor}({arg.varname}))"
            return self._copy_plain_union(earg, rvalue, arg.varname, copy, f"({comp})")

    def deque(self, arg: SeField[Any]) -> str:
        """
        Render rvalue for deque.
        """
        if is_bare_deque(arg.type):
            return f"list({arg.varname})"
        else:
            earg = arg[0]
            earg.name = "v"
            rvalue = self.render(earg)
            if rvalue == "v":
                return f"list({arg.varname})"
            comp = f"[{rvalue} for v in {arg.varname}]"
            return self._copy_plain_union(earg, rvalue, arg.varname, f"list({arg.varname})", comp)

    def counter(self, arg: SeField[Any]) -> str:
        """
        Render rvalue for Counter.
        """
        if is_bare_counter(arg.type):
            return f"dict({arg.varname})"
        else:
            karg = arg[0]
            karg.name = "k"
            krvalue = self.render(karg)
            if krvalue == "k":
                return f"dict({arg.varname})"
            return f"{{{krvalue}: v for k, v in {arg.varname}.items()}}"

    def tuple(self, arg: SeField[Any]) -> str:
        """
        Render rvalue for tuple.
        """
        if is_bare_tuple(arg.type):
            return arg.varname
        elif is_variable_tuple(arg.type):
            earg = arg[0]
            earg.name = "v"
            rvalue = self.render(earg)
            if rvalue == "v":
                return f"tuple({arg.varname})"
            comp = f"tuple({rvalue} for v in {arg.varname})"
            return self._copy_plain_union(earg, rvalue, arg.varname, f"tuple({arg.varname})", comp)
        else:
            rvalues = []
            for i, _ in enumerate(type_args(arg.type)):
                r = arg[i]
                r.name = f"{arg.varname}[{i}]"
                rvalues.append(self.render(r))
            return f"({', '.join(rvalues)},)"  # trailing , is required for single element tuples

    def dict(self, arg: SeField[Any]) -> str:
        """
        Render rvalue for dict.
        """
        if is_bare_dict(arg.type):
            return arg.varname
        else:
            karg = arg[0]
            karg.name = "k"
            varg = arg[1]
            varg.name = "v"
            krvalue = self.render(karg)
            vrvalue = self.render(varg)
            comp = f"{{{krvalue}: {vrvalue} for k, v in {arg.varname}.items()}}"
            if krvalue != "k":
                return comp
            if vrvalue == "v":
                return f"dict({arg.varname})"
            return self._copy_plain_union(
                varg, vrvalue, f"{arg.varname}.values()", f"dict({arg.varname})", comp
            )

    def enum(self, arg: SeField[Any]) -> str:
        name = typename(arg.type)
        var = arg.varname
        call = f"enum_value({name}, {var})"
        # isinstance, not is_enum: is_enum is cached, and the cache finds an IntEnum
        # member equal to an int that was checked before.
        members = typing.cast(type[enum.Enum], arg.type)
        if not _SIMPLE_VAR.fullmatch(var) or any(isinstance(m.value, enum.Enum) for m in members):
            return call
        # enum_value returns the value of a member of this class: skip the call.
        return f"({var}.value if {var}.__class__ is {name} else {call})"

    def primitive(self, arg: SeField[Any]) -> str:
        """
        Render rvalue for primitives.
        """
        typ = typename(arg.type)
        var = arg.varname
        if self.suppress_coerce:
            return var
        else:
            assert arg.name
            escaped_arg_name = arg.name.replace('"', '\\"')
            return f'coerce_object("{self.class_name}", "{escaped_arg_name}", {typ}, {var})'

    def string(self, arg: SeField[Any]) -> str:
        return f"str({arg.varname})"

    def union_func(self, arg: SeField[Any]) -> str:
        func_name = union_func_name(UNION_SE_PREFIX, list(type_args(arg.type)))
        # The union function is defined in the same globals, so call it by name
        # instead of looking it up in serde_scope.funcs for every value.
        call = f"{func_name}({arg.varname}, reuse_instances, convert_sets, skip_none)"
        types = _plain_union_types(arg.type)
        if types is None:
            return call
        # The union function returns a value of one of these classes as is: skip the call.
        var = arg.varname
        return f"({var} if {var}.__class__ in ({', '.join(types)},) else {call})"

    def _copy_plain_union(
        self, earg: SeField[Any], rvalue: str, values: str, copy: str, comp: str
    ) -> str:
        """
        Render `copy` if the values of a container are a union of plain types, and each
        value is of one of these classes: the values are then used as is. Otherwise
        render `comp`.
        """
        if not is_union(earg.type):
            return comp
        types = _plain_union_types(earg.type)
        if types is None or rvalue != self.union_func(earg):
            # A custom serializer, or a legacy class serializer, is used for the values.
            return comp
        # map(type, ...) checks the classes of all values in C.
        return f"{copy} if {{{', '.join(types)}}}.issuperset(map(type, {values})) else {comp}"

    def literal(self, arg: SeField[Any]) -> str:
        return f"{arg.varname}"


# A value in the generated code that can be read more than once: a name such as `v`,
# an attribute such as `obj.a`, or an item such as `obj.a[0]`.
_SIMPLE_VAR = re.compile(r'[A-Za-z_]\w*(\.\w+|\[\d+\]|\["[^"\\]*"\])*')

_PLAIN_TYPES = {int: "int", str: "str", float: "float", bool: "bool", type(None): "NoneType"}


def _plain_union_types(typ: Any) -> list[str] | None:
    """
    The names of the member classes of the union `typ`, if every member is a plain type
    that the union function returns as is: `int`, `str`, `float`, `bool` or `None`.
    """
    args = type_args(typ)
    if not args or is_opt(typ):
        return None
    try:
        if not all(a in _PLAIN_TYPES for a in args):
            return None
    except TypeError:  # an unhashable type argument
        return None
    renderer = Renderer(TO_DICT, suppress_coerce=True)
    for a in args:
        if a is not type(None) and renderer.render(SeField(a, "obj")) != "obj":
            # A global class serializer is used for this type.
            return None
    return [_PLAIN_TYPES[a] for a in args]


def enum_value(cls: Any, e: Any) -> Any:
    """
    Helper function to get value from enum or enum compatible value.
    """
    # isinstance, not is_enum: is_enum is cached, and the cache can return the result of
    # an earlier call with an equal value, e.g. 200.0 for an IntEnum member of value 200.
    if isinstance(e, enum.Enum):
        v = e.value
        # Recursively get value of Nested enum.
        if isinstance(v, enum.Enum):
            return enum_value(v.__class__, v)
        else:
            return v
    else:
        return cls(e).value
