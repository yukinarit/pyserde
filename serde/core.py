"""
pyserde core module.
"""

from __future__ import annotations
import dataclasses
import enum
import functools
import itertools
import logging
import re
import types
import weakref
import casefy
from dataclasses import dataclass

from beartype.door import is_bearable
from collections import defaultdict, deque, Counter
from collections.abc import (
    Mapping,
    Sequence,
    MutableSequence,
    Set,
    Callable,
    Hashable,
    Iterator,
)
from typing import (
    overload,
    TypeVar,
    Generic,
    Any,
    Protocol,
    get_args,
    get_type_hints,
    cast,
)

from .compat import (
    T,
    SerdeError,
    dataclass_fields,
    get_dataclass_type,
    get_origin,
    is_bare_counter,
    is_bare_deque,
    is_bare_dict,
    is_bare_list,
    is_bare_set,
    is_bare_tuple,
    is_class_var,
    is_counter,
    is_deque,
    is_dict,
    is_flatten_dict,
    is_generic,
    is_list,
    is_literal,
    is_new_type_primitive,
    is_any,
    is_opt,
    is_opt_dataclass,
    is_set,
    is_tuple,
    is_union,
    is_variable_tuple,
    type_args,
    typename,
    _WithTagging,
)

__all__ = [
    "Scope",
    "gen",
    "add_func",
    "Func",
    "Field",
    "fields",
    "FlattenOpts",
    "conv",
    "union_func_name",
]

logger = logging.getLogger("serde")


# name of the serde context key
SERDE_SCOPE = "__serde__"

# main function keys
FROM_ITER = "from_iter"
FROM_DICT = "from_dict"
TO_ITER = "to_iter"
TO_DICT = "to_dict"
TYPE_CHECK = "typecheck"

# prefixes used to distinguish the direction of a union function
UNION_SE_PREFIX = "union_se"
UNION_DE_PREFIX = "union_de"

LITERAL_DE_PREFIX = "literal_de"

SETTINGS = {"debug": False}


@dataclass(frozen=True)
class UnionCacheKey:
    union: Hashable
    tagging: Tagging
    # Union[int, str] == Union[str, int], but the generated code depends on the order.
    order: str


def init(debug: bool = False) -> None:
    SETTINGS["debug"] = debug


@dataclass
class Cache:
    """
    Cache the generated code for non-dataclass classes.

    for example, a type not bound in a dataclass is passed in from_json

    ```
    from_json(Union[Foo, Bar], ...)
    ```

    It creates the following wrapper dataclass on the fly,

    ```
    @serde
    @dataclass
    class Union_Foo_bar:
        v: Union[Foo, Bar]
    ```

    Then store this class in this cache. Whenever the same type is passed,
    the class is retrieved from this cache. So the overhead of the codegen
    should be only once.
    """

    classes: dict[Hashable, type[Any]] = dataclasses.field(default_factory=dict)

    def _get_class(self, cls: type[Any]) -> type[Any]:
        """
        Get a wrapper class from the the cache. If not found, it will generate
        the class and store it in the cache.
        """
        wrapper = self.classes.get(cls)  # type: ignore[call-overload] # mypy doesn't recognize type[Any] as Hashable
        return wrapper or self._generate_class(cls)

    def _generate_class(self, cls: type[Any]) -> type[Any]:
        """
        Generate a wrapper dataclass then make the it (de)serializable using
        @serde decorator.
        """
        from . import serde

        class_name = f"Wrapper{typename(cls)}"
        logger.debug(f"Generating a wrapper class code for {class_name}")

        wrapper = dataclasses.make_dataclass(class_name, [("v", cls)])

        serde(wrapper)
        self.classes[cls] = wrapper  # type: ignore[index] # mypy doesn't recognize type[Any] as Hashable

        logger.debug(f"(de)serializing code for {class_name} was generated")
        return wrapper

    def serialize(self, cls: type[Any], obj: Any, **kwargs: Any) -> Any:
        """
        Serialize the specified type of object into dict or tuple.
        """
        wrapper = self._get_class(cls)
        scope: Scope = getattr(wrapper, SERDE_SCOPE)
        data = scope.funcs[TO_DICT](wrapper(obj), **kwargs)

        logging.debug(f"Intermediate value: {data}")

        return data["v"]

    def deserialize(self, cls: type[T], obj: Any) -> T:
        """
        Deserialize from dict or tuple into the specified type.
        """
        wrapper = self._get_class(cls)
        scope: Scope = getattr(wrapper, SERDE_SCOPE)
        return scope.funcs[FROM_DICT](data={"v": obj}).v  # type: ignore

    def _get_union_class(self, cls: type[Any]) -> type[Any] | None:
        """
        Get a wrapper class from the the cache. If not found, it will generate
        the class and store it in the cache.
        """
        union_cls, tagging = _extract_from_with_tagging(cls)
        cache_key = UnionCacheKey(union=union_cls, tagging=tagging, order=repr(union_cls))
        wrapper = self.classes.get(cache_key)
        return wrapper or self._generate_union_class(cls)

    def _generate_union_class(self, cls: type[Any]) -> type[Any]:
        """
        Generate a wrapper dataclass then make the it (de)serializable using
        @serde decorator.
        """
        import serde

        union_cls, tagging = _extract_from_with_tagging(cls)
        cache_key = UnionCacheKey(union=union_cls, tagging=tagging, order=repr(union_cls))
        class_name = union_func_name(
            f"{tagging.produce_unique_class_name()}Union", list(type_args(union_cls))
        )
        wrapper = dataclasses.make_dataclass(class_name, [("v", union_cls)])
        serde.serde(wrapper, tagging=tagging)
        self.classes[cache_key] = wrapper
        return wrapper

    def serialize_union(
        self, cls: type[Any], obj: Any, convert_sets: bool | None, skip_none: bool
    ) -> Any:
        """
        Serialize the specified Union into dict or tuple.
        """
        union_cls, _ = _extract_from_with_tagging(cls)
        wrapper = self._get_union_class(cls)
        scope: Scope = getattr(wrapper, SERDE_SCOPE)
        func_name = union_func_name(UNION_SE_PREFIX, list(type_args(union_cls)))
        return scope.funcs[func_name](obj, False, convert_sets, skip_none)

    def deserialize_union(
        self,
        cls: type[T],
        data: Any,
        deserialize_numbers: Callable[[str | int], float] | None = None,
    ) -> T:
        """
        Deserialize from dict or tuple into the specified Union.
        """
        union_cls, _ = _extract_from_with_tagging(cls)
        wrapper = self._get_union_class(cls)
        scope: Scope = getattr(wrapper, SERDE_SCOPE)
        func_name = union_func_name(UNION_DE_PREFIX, list(type_args(union_cls)))
        return cast(
            T,
            scope.funcs[func_name](
                cls=union_cls, data=data, deserialize_numbers=deserialize_numbers
            ),
        )


def _extract_from_with_tagging(maybe_with_tagging: Any) -> tuple[Any, Tagging]:
    if isinstance(maybe_with_tagging, _WithTagging):
        return maybe_with_tagging.inner, maybe_with_tagging.tagging
    else:
        return maybe_with_tagging, ExternalTagging


CACHE = Cache()
""" Global cache variable for non-dataclass classes """


@dataclass
class Scope:
    """
    Container to store types and functions used in code generation context.
    """

    cls: type[Any]
    """ The exact class this scope is for
    (needed to distinguish scopes between inherited classes) """

    funcs: dict[str, Callable[..., Any]] = dataclasses.field(default_factory=dict)
    """ Generated serialize and deserialize functions """

    defaults: dict[str, Callable[..., Any] | Any] = dataclasses.field(default_factory=dict)
    """ Default values of the dataclass fields (factories & normal values) """

    de_known_fields: set[str] = dataclasses.field(default_factory=set)
    """ Field names accepted by the generated from_dict function """

    de_has_flatten_dict: bool = False
    """ True when generated from_dict or a flattened child captures unknown fields """

    code: dict[str, str] = dataclasses.field(default_factory=dict)
    """ Generated source code (only filled when debug is True) """

    union_se_args: dict[str, list[type[Any]]] = dataclasses.field(default_factory=dict)
    """ The union serializing functions need references to their types """

    reuse_instances_default: bool = True
    """ Default values for to_dict & from_dict arguments """

    convert_sets_default: bool = False

    # Skip fields whose value equals the default when set at the class level.
    skip_if_default_default: bool = False
    # Skip fields whose value is None when set at the class level.
    skip_if_none_default: bool = False

    transparent: bool = False
    """If True, serialize/deserialize as the single inner field (serde-rs `transparent`)."""

    se_rename_all: str | None = None
    """ rename_all of serialize, also used when the class is flattened into another class """

    de_rename_all: str | None = None
    """ rename_all of deserialize, also used when the class is flattened into another class """

    de_item_count: int = 1
    """ Number of tuple items the generated from_iter function reads """

    se_plain: bool = False
    """ True when no class-level option of serialize changes the output of to_dict, so
    the output depends only on the fields (see serde.passthrough) """

    def __repr__(self) -> str:
        res: list[str] = []

        res.append("==================================================")
        res.append(self._justify(self.cls.__name__))
        res.append("==================================================")
        res.append("")

        if self.code:
            res.append("--------------------------------------------------")
            res.append(self._justify("Functions generated by pyserde"))
            res.append("--------------------------------------------------")
            res.extend(list(self.code.values()))
            res.append("")

        if self.funcs:
            res.append("--------------------------------------------------")
            res.append(self._justify("Function references in scope"))
            res.append("--------------------------------------------------")
            for k, v in self.funcs.items():
                res.append(f"{k}: {self._describe(v)}")
            res.append("")

        if self.defaults:
            res.append("--------------------------------------------------")
            res.append(self._justify("Default values for the dataclass fields"))
            res.append("--------------------------------------------------")
            for k, v in self.defaults.items():
                res.append(f"{k}: {self._describe(v)}")
            res.append("")

        if self.union_se_args:
            res.append("--------------------------------------------------")
            res.append(self._justify("Type list by used for union serialize functions"))
            res.append("--------------------------------------------------")
            for k, lst in self.union_se_args.items():
                res.append(f"{k}: {list(lst)}")
            res.append("")

        return "\n".join(res)

    @staticmethod
    def _describe(v: Any) -> str:
        """
        Describe a value without its memory address, so that the output is the same in
        every run, e.g. `<function to_dict>` instead of `<function to_dict at 0x10...>`.
        """
        if isinstance(v, (types.FunctionType, types.BuiltinFunctionType, types.MethodType)):
            return f"<function {v.__qualname__}>"
        if isinstance(v, functools.partial):
            return f"functools.partial({Scope._describe(v.func)}, ...)"
        return re.sub(r" at 0x[0-9a-fA-F]+", "", repr(v))

    def _justify(self, s: str, length: int = 50) -> str:
        white_spaces = int((50 - len(s)) / 2)
        return " " * (white_spaces if white_spaces > 0 else 0) + s


def raise_unsupported_type(obj: Any) -> None:
    # needed because we can not render a raise statement everywhere, e.g. as argument
    raise SerdeError(f"Unsupported type: {typename(type(obj))}")


def gen(
    code: str, globals: dict[str, Any] | None = None, locals: dict[str, Any] | None = None
) -> str:
    """
    A wrapper of builtin `exec` function.
    """
    if SETTINGS["debug"]:
        # black formatting is only important when debugging
        try:
            from black import FileMode, format_str

            code = format_str(code, mode=FileMode(line_length=100))
        except Exception:
            pass
    exec(code, globals, locals)
    return code


def add_func(serde_scope: Scope, func_name: str, func_code: str, globals: dict[str, Any]) -> None:
    """
    Generate a function and add it to a Scope's `funcs` dictionary.

    * `serde_scope`: the Scope instance to modify
    * `func_name`: the name of the function
    * `func_code`: the source code of the function
    * `globals`: global variables that should be accessible to the generated function
    """

    code = gen(func_code, globals)
    serde_scope.funcs[func_name] = globals[func_name]

    if SETTINGS["debug"]:
        serde_scope.code[func_name] = code


def is_plain_class(typ: Any) -> bool:
    """
    Test if `is_instance(obj, typ)` is the same as `isinstance(obj, typ)`: `typ` is a
    dataclass, or a class that none of the special cases in `is_instance` handle, e.g.
    `int`, `str` or an `Enum`. Generated code can then use the faster `isinstance`.
    """
    if not isinstance(typ, type):
        return False
    if dataclasses.is_dataclass(typ):
        return True
    return not (
        is_opt(typ)
        or is_union(typ)
        or is_list(typ)
        or is_set(typ)
        or is_tuple(typ)
        or is_counter(typ)
        or is_dict(typ)
        or is_deque(typ)
        or is_generic(typ)
        or is_literal(typ)
        or is_new_type_primitive(typ)
        or is_any(typ)
    )


def is_instance(obj: Any, typ: Any) -> bool:
    """
    pyserde's own `isinstance` helper. It accepts subscripted generics e.g. `list[int]` and
    deeply check object against declared type.
    """
    if dataclasses.is_dataclass(typ):
        if not isinstance(typ, type):
            raise SerdeError("expect dataclass class but dataclass instance received")
        return isinstance(obj, typ)
    elif is_opt(typ):
        return is_opt_instance(obj, typ)
    elif is_union(typ):
        return is_union_instance(obj, typ)
    elif is_list(typ):
        return is_list_instance(obj, typ)
    elif is_set(typ):
        return is_set_instance(obj, typ)
    elif is_tuple(typ):
        return is_tuple_instance(obj, typ)
    elif is_counter(typ):
        # Counter must be checked before dict since Counter is a subclass of dict
        return is_counter_instance(obj, typ)
    elif is_dict(typ):
        return is_dict_instance(obj, typ)
    elif is_deque(typ):
        return is_deque_instance(obj, typ)
    elif is_generic(typ):
        return is_generic_instance(obj, typ)
    elif is_literal(typ):
        return True
    elif is_new_type_primitive(typ):
        inner = getattr(typ, "__supertype__", None)
        if type(inner) is type:
            return isinstance(obj, inner)
        else:
            return False
    elif is_any(typ):
        return True
    elif typ is Ellipsis:
        return True
    else:
        return is_bearable(obj, typ)


def is_opt_instance(obj: Any, typ: type[Any]) -> bool:
    if obj is None:
        return True
    opt_arg = type_args(typ)[0]
    return is_instance(obj, opt_arg)


def is_union_instance(obj: Any, typ: type[Any]) -> bool:
    for arg in type_args(typ):
        if is_instance(obj, arg):
            return True
    return False


def is_list_instance(obj: Any, typ: type[Any]) -> bool:
    origin = get_origin(typ) or typ
    if origin is list:
        if not isinstance(obj, list):
            return False
    elif origin is MutableSequence:
        if isinstance(obj, (str, bytes, bytearray)):
            return False
        if not isinstance(obj, MutableSequence):
            return False
    else:
        if isinstance(obj, (str, bytes, bytearray)):
            return False
        if not isinstance(obj, Sequence):
            return False
    if len(obj) == 0 or is_bare_list(typ):
        return True
    list_arg = type_args(typ)[0]
    # for speed reasons we just check the type of the 1st element
    return is_instance(obj[0], list_arg)


def is_set_instance(obj: Any, typ: type[Any]) -> bool:
    if not isinstance(obj, Set):
        return False
    if len(obj) == 0 or is_bare_set(typ):
        return True
    set_arg = type_args(typ)[0]
    # for speed reasons we just check the type of the 1st element
    return is_instance(next(iter(obj)), set_arg)


def is_tuple_instance(obj: Any, typ: type[Any]) -> bool:
    args = type_args(typ)

    if not isinstance(obj, tuple):
        return False

    # empty tuple
    if len(args) == 0 and len(obj) == 0:
        return True

    # In the form of tuple[T, ...]
    elif is_variable_tuple(typ):
        # Get the first type arg. Since tuple[T, ...] is homogeneous tuple,
        # all the elements should be of this type.
        arg = type_args(typ)[0]
        for v in obj:
            if not is_instance(v, arg):
                return False
        return True

    # bare tuple "tuple" is equivalent to tuple[Any, ...]
    if is_bare_tuple(typ) and isinstance(obj, tuple):
        return True

    # All the other tuples e.g. tuple[int, str]
    if len(obj) == len(args):
        for element, arg in zip(obj, args, strict=False):
            if not is_instance(element, arg):
                return False
    else:
        return False

    return True


def is_dict_instance(obj: Any, typ: type[Any]) -> bool:
    if not isinstance(obj, Mapping):
        return False
    if len(obj) == 0 or is_bare_dict(typ):
        return True
    ktyp = type_args(typ)[0]
    vtyp = type_args(typ)[1]
    for k, v in obj.items():
        # for speed reasons we just check the type of the 1st element
        return is_instance(k, ktyp) and is_instance(v, vtyp)
    return False


def is_deque_instance(obj: Any, typ: type[Any]) -> bool:
    if not isinstance(obj, deque):
        return False
    if len(obj) == 0 or is_bare_deque(typ):
        return True
    deque_arg = type_args(typ)[0]
    # for speed reasons we just check the type of the 1st element
    return is_instance(obj[0], deque_arg)


def is_counter_instance(obj: Any, typ: type[Any]) -> bool:
    if not isinstance(obj, Counter):
        return False
    if len(obj) == 0 or is_bare_counter(typ):
        return True
    counter_arg = type_args(typ)[0]
    # for speed reasons we just check the type of the 1st key
    return is_instance(next(iter(obj.keys())), counter_arg)


def is_generic_instance(obj: Any, typ: type[Any]) -> bool:
    return is_instance(obj, get_origin(typ))


@dataclass
class Func:
    """
    Function wrapper that provides `mangled` optional field.

    pyserde copies every function reference into global scope
    for code generation. Mangling function names is needed in
    order to avoid name conflict in the global scope when
    multiple fields receives `skip_if` attribute.
    """

    inner: Callable[..., Any]
    """ Function to wrap in """

    mangeld: str = ""
    """ Mangled function name """

    def __call__(self, v: Any) -> None:
        return self.inner(v)  # type: ignore

    @property
    def name(self) -> str:
        """
        Mangled function name
        """
        return self.mangeld


def skip_if_false(v: Any) -> Any:
    return not bool(v)


def skip_if_none(v: Any) -> Any:
    return v is None


def skip_if_default(v: Any, default: Any | None = None) -> Any:
    if default is dataclasses.MISSING:
        return False

    serialized_default = default

    # Align the comparison with how serde serializes defaults so nested dataclasses
    # with class-level skip_if_default are handled correctly.
    if dataclasses.is_dataclass(default) and not isinstance(default, type):
        try:
            from .se import to_dict as serde_to_dict

            serialized_default = serde_to_dict(default)
        except Exception:
            serialized_default = dataclasses.asdict(default)

    return v == serialized_default  # Why return type is deduced to be Any?


@dataclass
class FlattenOpts:
    """
    Flatten options. Currently not used.
    """


def field(
    *args: Any,
    rename: str | None = None,
    alias: list[str] | None = None,
    skip: bool | None = None,
    skip_serializing: bool | None = None,
    skip_deserializing: bool | None = None,
    skip_if: Callable[[Any], Any] | None = None,
    skip_if_false: bool | None = None,
    skip_if_none: bool | None = None,
    skip_if_default: bool | None = None,
    serializer: Callable[..., Any] | None = None,
    deserializer: Callable[..., Any] | None = None,
    flatten: FlattenOpts | bool | None = None,
    metadata: dict[str, Any] | None = None,
    **kwargs: Any,
) -> Any:
    """
    Declare a field with parameters.
    """
    if not metadata:
        metadata = {}

    if rename is not None:
        metadata["serde_rename"] = rename
    if alias is not None:
        metadata["serde_alias"] = alias
    if skip is not None:
        metadata["serde_skip"] = skip
    if skip_serializing is not None:
        metadata["serde_skip_serializing"] = skip_serializing
    if skip_deserializing is not None:
        metadata["serde_skip_deserializing"] = skip_deserializing
    if skip_if is not None:
        metadata["serde_skip_if"] = skip_if
    if skip_if_false is not None:
        metadata["serde_skip_if_false"] = skip_if_false
    if skip_if_none is not None:
        metadata["serde_skip_if_none"] = skip_if_none
    if skip_if_default is not None:
        metadata["serde_skip_if_default"] = skip_if_default
    if serializer:
        metadata["serde_serializer"] = serializer
    if deserializer:
        metadata["serde_deserializer"] = deserializer
    if flatten is True:
        metadata["serde_flatten"] = FlattenOpts()
    elif flatten:
        metadata["serde_flatten"] = flatten

    return dataclasses.field(*args, metadata=metadata, **kwargs)


@dataclass
class Field(Generic[T]):
    """
    Field class is similar to `dataclasses.Field`. It provides pyserde specific options.

    `type`, `name`, `default` and `default_factory` are the same members as `dataclasses.Field`.
    """

    type: type[T]
    """ Type of Field """
    name: str | None
    """ Name of Field """
    default: Any = field(default_factory=lambda: dataclasses.MISSING)
    """ Default value of Field """
    default_factory: Any = field(default_factory=lambda: dataclasses.MISSING)
    """ Default factory method of Field """
    init: bool = field(default_factory=lambda: dataclasses.MISSING)
    repr: Any = field(default_factory=lambda: dataclasses.MISSING)
    hash: Any = field(default_factory=lambda: dataclasses.MISSING)
    compare: Any = field(default_factory=lambda: dataclasses.MISSING)
    metadata: Mapping[str, Any] = field(default_factory=dict)
    kw_only: bool = False
    case: str | None = None
    alias: list[str] = field(default_factory=list)
    rename: str | None = None
    skip: bool | None = None
    skip_serializing: bool | None = None
    skip_deserializing: bool | None = None
    skip_if: Func | None = None
    skip_if_false: bool | None = None
    skip_if_none: bool | None = None
    skip_if_default: bool | None = None
    serializer: Func | None = None  # Custom field serializer.
    deserializer: Func | None = None  # Custom field deserializer.
    flatten: FlattenOpts | None = None
    parent: Any | None = None
    type_args: list[str] | None = None

    @classmethod
    def from_dataclass(
        cls,
        f: dataclasses.Field[T],
        parent: Any | None = None,
        skip_if_default_default: bool = False,
        skip_if_none_default: bool = False,
    ) -> Field[T]:
        """
        Create `Field` object from `dataclasses.Field`.
        """
        skip_if_false_func: Func | None = None
        if f.metadata.get("serde_skip_if_false"):
            skip_if_false_func = Func(skip_if_false, cls.mangle(f, "skip_if_false"))

        skip_if_none_func: Func | None = None
        skip_if_none_flag = f.metadata.get("serde_skip_if_none")
        if skip_if_none_flag is None:
            skip_if_none_flag = skip_if_none_default

        if skip_if_none_flag:
            skip_if_none_func = Func(skip_if_none, cls.mangle(f, "skip_if_none"))

        skip_if_default_func: Func | None = None
        skip_if_default_flag = f.metadata.get("serde_skip_if_default")
        if skip_if_default_flag is None:
            skip_if_default_flag = skip_if_default_default

        if skip_if_default_flag:
            default_value: Any
            if f.default is not dataclasses.MISSING:
                default_value = f.default
            elif f.default_factory is not dataclasses.MISSING:
                default_value = f.default_factory()
            else:
                default_value = dataclasses.MISSING

            skip_if_def = functools.partial(skip_if_default, default=default_value)
            skip_if_default_func = Func(skip_if_def, cls.mangle(f, "skip_if_default"))

        skip_if: Func | None = None
        if f.metadata.get("serde_skip_if"):
            func = f.metadata.get("serde_skip_if")
            if callable(func):
                skip_if = Func(func, cls.mangle(f, "skip_if"))

        serializer: Func | None = None
        func = f.metadata.get("serde_serializer")
        if func:
            serializer = Func(func, cls.mangle(f, "serializer"))

        deserializer: Func | None = None
        func = f.metadata.get("serde_deserializer")
        if func:
            deserializer = Func(func, cls.mangle(f, "deserializer"))

        flatten = f.metadata.get("serde_flatten")
        if flatten is True:
            flatten = FlattenOpts()
        if flatten:
            is_valid_flatten_type = (
                get_dataclass_type(f.type) is not None
                or is_opt_dataclass(f.type)
                or is_flatten_dict(f.type)
            )
            if not is_valid_flatten_type:
                raise SerdeError(
                    f"pyserde does not support flatten attribute for {typename(f.type)}. "
                    "Supported types: dataclass, Optional[dataclass], dict[str, Any], dict"
                )

        kw_only = bool(f.kw_only)

        skip_deserializing = f.metadata.get("serde_skip_deserializing")
        if skip_deserializing and f.init:
            has_def = f.default is not dataclasses.MISSING
            has_def_factory = f.default_factory is not dataclasses.MISSING
            if not (has_def or has_def_factory or f.metadata.get("serde_skip")):
                raise SerdeError(
                    f"Field {f.name!r} sets skip_deserializing=True but lacks default or "
                    "default_factory. Add a default or default_factory so deserialization can "
                    "construct the object."
                )

        return cls(
            f.type,  # type: ignore
            f.name,
            default=f.default,
            default_factory=f.default_factory,
            init=f.init,
            repr=f.repr,
            hash=f.hash,
            compare=f.compare,
            metadata=f.metadata,
            rename=f.metadata.get("serde_rename"),
            alias=f.metadata.get("serde_alias", []),
            skip=f.metadata.get("serde_skip"),
            skip_serializing=f.metadata.get("serde_skip_serializing"),
            skip_deserializing=skip_deserializing,
            skip_if_default=skip_if_default_flag,
            skip_if_none=skip_if_none_flag,
            skip_if=skip_if or skip_if_false_func or skip_if_default_func or skip_if_none_func,
            serializer=serializer,
            deserializer=deserializer,
            flatten=flatten,
            parent=parent,
            kw_only=kw_only,
        )

    def to_dataclass(self) -> dataclasses.Field[T]:
        base_kwargs = {
            "init": self.init,
            "repr": self.repr,
            "hash": self.hash,
            "compare": self.compare,
            "metadata": self.metadata,
            "kw_only": self.kw_only,
            "default": self.default,
            "default_factory": self.default_factory,
        }

        f = cast(dataclasses.Field[T], dataclasses.field(**base_kwargs))
        assert self.name
        f.name = self.name
        f.type = self.type
        return f

    def is_self_referencing(self) -> bool:
        if self.type is None:
            return False
        if self.parent is None:
            return False
        return self.type == self.parent  # type: ignore

    @staticmethod
    def mangle(field: dataclasses.Field[Any], name: str) -> str:
        """
        Get mangled name based on field name.
        """
        return f"{field.name}_{name}"

    def conv_name(self, case: str | None = None) -> str:
        """
        Get an actual field name which `rename` and `rename_all` conversions
        are made. Use `name` property to get a field name before conversion.
        """
        return conv(self, case or self.case)

    def supports_default(self) -> bool:
        return not getattr(self, "iterbased", False) and (
            has_default(self) or has_default_factory(self)
        )


F = TypeVar("F", bound=Field[Any])


def fields(
    field_cls: type[F],
    cls: type[Any],
    serialize_class_var: bool = False,
    skip_if_default_default: bool = False,
    skip_if_none_default: bool = False,
) -> list[F]:
    """
    Iterate fields of the dataclass and returns `serde.core.Field`.
    """
    fields = [
        field_cls.from_dataclass(
            f,
            parent=cls,
            skip_if_default_default=skip_if_default_default,
            skip_if_none_default=skip_if_none_default,
        )
        for f in dataclass_fields(cls)
    ]

    if serialize_class_var:
        for name, typ in get_type_hints(cls).items():
            if is_class_var(typ):
                fields.append(field_cls(typ, name, default=getattr(cls, name)))

    return fields  # type: ignore


def get_transparent_field(cls: type[Any]) -> Field[Any]:
    """
    Return the single "transparent" field for `cls`.

    A transparent class must have exactly one init=True field that is not skipped.
    Any other dataclass fields must be both init=False and skipped.
    """
    all_fields: list[Field[Any]] = fields(Field, cls)

    def fully_skipped(f: Field[Any]) -> bool:
        return bool(f.skip or (f.skip_serializing and f.skip_deserializing))

    candidates = [f for f in all_fields if f.init and not fully_skipped(f)]
    if len(candidates) != 1:
        raise SerdeError(
            f"{typename(cls)} with `transparent=True` must have exactly one init=True, "
            "non-skipped field"
        )

    chosen = candidates[0]
    for f in all_fields:
        if f.name == chosen.name:
            continue
        if f.init:
            raise SerdeError(
                f"{typename(cls)} with `transparent=True` can not have additional init=True fields "
                f"(found {f.name!r})"
            )
        if not fully_skipped(f):
            raise SerdeError(
                f"{typename(cls)} with `transparent=True` requires non-transparent fields to be "
                f"skipped (set `serde.field(skip=True)`) (found {f.name!r})"
            )

    return chosen


def conv(f: Field[Any], case: str | None = None) -> str:
    """
    Convert field name.
    """
    name = f.name
    if case:
        casef = getattr(casefy, case, None)
        if not casef:
            raise SerdeError(
                f"Unkown case type: {f.case}. Pass the name of case supported by 'casefy' package."
            )
        name = casef(name)
    if f.rename:
        name = f.rename
    if name is None:
        raise SerdeError("Field name is None.")
    return name


def union_func_name(prefix: str, union_args: Sequence[Any]) -> str:
    """
    Generate a function name that contains all union types

    * `prefix` prefix to distinguish between serializing and deserializing
    * `union_args`: type arguments of a Union

    >>> from ipaddress import IPv4Address
    >>> union_func_name("union_se", [int, list[str], IPv4Address])
    'union_se_int_list_str__IPv4Address'
    """

    def arg_name(typ: Any) -> str:
        # Different enums can have the same name, so tell them apart, as in a Literal.
        return "_".join([typename(typ), *(enum_key(e) for e in literal_enums(typ))])

    return re.sub(r"[^A-Za-z0-9]", "_", f"{prefix}_{'_'.join(arg_name(e) for e in union_args)}")


_ENUM_NUMBERS: weakref.WeakKeyDictionary[type[enum.Enum], int] = weakref.WeakKeyDictionary()
_ENUM_COUNTERS: defaultdict[str, Iterator[int]] = defaultdict(functools.partial(itertools.count, 1))


def enum_key(typ: type[enum.Enum]) -> str:
    """
    Get a key that is different for each enum, even if they have the same name. Enums with the same
    name are numbered in the order they are first used, so the generated code is the same in every
    run, unlike with `id`.

    >>> def make() -> type[enum.Enum]:
    ...     class EnumKeyExample(enum.Enum):
    ...         A = 1
    ...     return EnumKeyExample
    >>> first, second = make(), make()
    >>> enum_key(first), enum_key(second), enum_key(first)
    ('EnumKeyExample_1', 'EnumKeyExample_2', 'EnumKeyExample_1')
    """
    name = typename(typ)
    number = _ENUM_NUMBERS.get(typ)
    if number is None:
        number = _ENUM_NUMBERS.setdefault(typ, next(_ENUM_COUNTERS[name]))
    return f"{name}_{number}"


def literal_enums(typ: Any) -> list[type[enum.Enum]]:
    """
    Get the enums that have members in a `Literal`, at any depth of the type.

    >>> from typing import Literal
    >>> class Kind(enum.Enum):
    ...     TEXT = "text"
    >>> literal_enums(dict[str, Literal[Kind.TEXT, "other"]])
    [<enum 'Kind'>]
    >>> literal_enums(list[Kind])
    []
    """
    if is_literal(typ):
        return list(dict.fromkeys(type(a) for a in get_args(typ) if isinstance(a, enum.Enum)))
    return list(dict.fromkeys(e for a in get_args(typ) for e in literal_enums(a)))


def literal_func_name(literal_args: Sequence[Any]) -> str:
    """
    Generate a function name with all literals and corresponding types specified with Literal[...]


    * `literal_args`: arguments of a Literal

    >>> literal_func_name(["r", "w", "a", "x", "r+", "w+", "a+", "x+"])
    'literal_de_r_str_w_str_a_str_x_str_r__str_w__str_a__str_x__str'
    """

    def arg_name(a: Any) -> str:
        if isinstance(a, enum.Enum):
            # Different enums can have the same name, so tell them apart.
            return f"{a.name}_{enum_key(type(a))}"
        return f"{a}_{typename(type(a))}"

    return re.sub(
        r"[^A-Za-z0-9]", "_", f"{LITERAL_DE_PREFIX}_{'_'.join(arg_name(a) for a in literal_args)}"
    )


@dataclass(frozen=True)
class Tagging:
    """
    Controls how union is (de)serialized. This is the same concept as in
    https://serde.rs/enum-representations.html
    """

    class Kind(enum.Enum):
        External = enum.auto()
        Internal = enum.auto()
        Adjacent = enum.auto()
        Untagged = enum.auto()

    tag: str | None = None
    content: str | None = None
    kind: Kind = Kind.External

    def is_external(self) -> bool:
        return self.kind == self.Kind.External

    def is_internal(self) -> bool:
        return self.kind == self.Kind.Internal

    def is_adjacent(self) -> bool:
        return self.kind == self.Kind.Adjacent

    def is_untagged(self) -> bool:
        return self.kind == self.Kind.Untagged

    @classmethod
    def is_taggable(cls, typ: type[Any]) -> bool:
        return dataclasses.is_dataclass(typ)

    def check(self) -> None:
        if self.is_internal() and self.tag is None:
            raise SerdeError('"tag" must be specified in InternalTagging')
        if self.is_adjacent() and (self.tag is None or self.content is None):
            raise SerdeError('"tag" and "content" must be specified in AdjacentTagging')

    def produce_unique_class_name(self) -> str:
        """
        Produce a unique class name for this tagging. The name is used for generated
        wrapper dataclass and stored in `Cache`.
        """
        if self.is_internal():
            tag = casefy.pascalcase(self.tag)  # type: ignore
            if not tag:
                raise SerdeError('"tag" must be specified in InternalTagging')
            return f"Internal{tag}"
        elif self.is_adjacent():
            tag = casefy.pascalcase(self.tag)  # type: ignore
            content = casefy.pascalcase(self.content)  # type: ignore
            if not tag:
                raise SerdeError('"tag" must be specified in AdjacentTagging')
            if not content:
                raise SerdeError('"content" must be specified in AdjacentTagging')
            return f"Adjacent{tag}{content}"
        else:
            return self.kind.name

    def __call__(self, cls: T) -> _WithTagging[T]:
        return _WithTagging(cls, self)


@overload
def InternalTagging(tag: str) -> Tagging: ...


@overload
def InternalTagging(tag: str, cls: T) -> _WithTagging[T]: ...


def InternalTagging(tag: str, cls: T | None = None) -> Tagging | _WithTagging[T]:
    tagging = Tagging(tag, kind=Tagging.Kind.Internal)
    if cls:
        return tagging(cls)
    else:
        return tagging


@overload
def AdjacentTagging(tag: str, content: str) -> Tagging: ...


@overload
def AdjacentTagging(tag: str, content: str, cls: T) -> _WithTagging[T]: ...


def AdjacentTagging(tag: str, content: str, cls: T | None = None) -> Tagging | _WithTagging[T]:
    tagging = Tagging(tag, content, kind=Tagging.Kind.Adjacent)
    if cls:
        return tagging(cls)
    else:
        return tagging


ExternalTagging = Tagging()

Untagged = Tagging(kind=Tagging.Kind.Untagged)


DefaultTagging = ExternalTagging


def ensure(expr: Any, description: str) -> None:
    if not expr:
        raise Exception(description)


def should_impl_dataclass(cls: type[Any]) -> bool:
    """
    Test if class doesn't have @dataclass.

    `dataclasses.is_dataclass` returns True even Derived class doesn't actually @dataclass.
    >>> @dataclasses.dataclass
    ... class Base:
    ...     a: int
    >>> class Derived(Base):
    ...     b: int
    >>> dataclasses.is_dataclass(Derived)
    True

    This function tells the class actually have @dataclass or not.
    >>> should_impl_dataclass(Base)
    False
    >>> should_impl_dataclass(Derived)
    True
    """
    if not dataclasses.is_dataclass(cls):
        return True

    # Checking is_dataclass is not enough in such a case that the class is inherited
    # from another dataclass. To do it correctly, check if all fields in __annotations__
    # are present as dataclass fields.
    raw_annotations = getattr(cls, "__annotations__", {})
    if not raw_annotations:
        return False

    resolved_annotations = get_type_hints(cls)
    field_names = [field.name for field in dataclass_fields(cls)]
    for field_name, raw_annotation in raw_annotations.items():
        annotation = resolved_annotations.get(field_name, raw_annotation)
        # Omit InitVar and ClassVar fields because they don't appear in dataclass fields.
        if is_instance(annotation, dataclasses.InitVar) or is_class_var(annotation):
            continue
        # This field in __annotations__ is not a part of dataclass fields.
        # This means this class does not implement dataclass directly.
        if field_name not in field_names:
            return True

    # If all of the fields in __annotation__ are present as dataclass fields,
    # the class already implemented dataclass, thus returns False.
    return False


Coercer = Callable[[str | None, str, type[Any], Any], Any]
"""Convert a field value into its declared primitive type."""


@dataclass
class TypeCheck:
    """
    Specify type check flavors.
    """

    class Kind(enum.Enum):
        Disabled = enum.auto()
        """ No check performed """

        Coerce = enum.auto()
        """ Value is coerced into the declared type """
        Strict = enum.auto()
        """ Value are strictly checked against the declared type """

    kind: Kind
    coercer: Coercer | None = None

    def is_strict(self) -> bool:
        return self.kind == self.Kind.Strict

    def is_coerce(self) -> bool:
        return self.kind == self.Kind.Coerce

    def __call__(self, *, coercer: Coercer | None = None) -> TypeCheck:
        """
        Return a type-check configuration with an optional custom coercer.

        Only ``coerce`` accepts a custom coercer. Calling ``coerce()`` without
        one preserves the shared default configuration.
        """
        if coercer is None:
            return self
        if not self.is_coerce():
            raise TypeError("A custom coercer is only supported by serde.coerce.")
        if not callable(coercer):
            raise TypeError("coercer must be callable.")
        return dataclasses.replace(self, coercer=coercer)


disabled = TypeCheck(kind=TypeCheck.Kind.Disabled)

coerce = TypeCheck(kind=TypeCheck.Kind.Coerce)

strict = TypeCheck(kind=TypeCheck.Kind.Strict)


def deserialize_enum(typ: type[enum.Enum], value: Any) -> enum.Enum:
    """
    Construct an enum member from a deserialized value.

    Formats such as JSON force object keys to ``str``, so an ``IntEnum``/
    ``IntFlag`` used as a dict key arrives as e.g. ``"1"`` instead of ``1``.
    A plain ``typ(value)`` lookup then fails even though the value is valid.
    When the direct lookup fails for a ``str`` value, retry after coercing it
    to the type of the enum's member values (e.g. ``int``).
    """
    try:
        return typ(value)
    except (ValueError, KeyError):
        # JSON/YAML coerce enum values used as object keys to ``str`` and turn
        # tuple values into ``list``. Retry after undoing that coercion. The enum
        # may be heterogeneous, so derive the conversion from ``value`` itself
        # rather than assuming every member shares the first member's value type.
        if isinstance(value, list):
            # A ``list`` can only originate from a tuple-valued member: list
            # values are unhashable and are never valid enum values.
            try:
                return typ(tuple(value))
            except (ValueError, KeyError):
                pass
        elif isinstance(value, str):
            for member_value_type in {type(member.value) for member in typ}:
                if member_value_type is str:
                    continue
                try:
                    return typ(member_value_type(value))
                except (ValueError, KeyError, TypeError):
                    continue
        raise


def deserialize_literal(literal_args: Sequence[Any], value: Any) -> Any:
    """
    Get the value of a `Literal` from a deserialized value.

    * `literal_args`: arguments of the Literal. Enum members are read from their values.
    """
    if value in [a for a in literal_args if not isinstance(a, enum.Enum)]:
        return value
    members = [a for a in literal_args if isinstance(a, enum.Enum)]
    for typ in dict.fromkeys(type(m) for m in members):
        try:
            member = deserialize_enum(typ, value)
        except Exception:
            continue
        if any(member is m for m in members):
            return member
    names = ", ".join(repr(a) for a in literal_args)
    raise SerdeError(f"Can not deserialize {value!r} as Literal[{names}].")


def coerce_object(
    cls: str | None, field: str, typ: type[Any], obj: Any, *, coercer: Coercer | None = None
) -> Any:
    if obj is None:
        error = SerdeError(
            f"failed to coerce the field {cls}.{field} value {obj} into {typename(typ)}: "
            "None is not allowed for non-optional fields"
        )
        error._named_field = f"{cls}.{field}"
        raise error
    try:
        return coercer(cls, field, typ, obj) if coercer else typ(obj)
    except Exception as e:
        error = SerdeError(
            f"failed to coerce the field {cls}.{field} value {obj} into {typename(typ)}: {e}"
        )
        error._named_field = f"{cls}.{field}"
        raise error


def has_default(field: Field[Any]) -> bool:
    """
    Test if the field has default value.

    >>> @dataclasses.dataclass
    ... class C:
    ...     a: int
    ...     d: int = 10
    >>> has_default(dataclasses.fields(C)[0])
    False
    >>> has_default(dataclasses.fields(C)[1])
    True
    """
    return field.default is not dataclasses.MISSING


def has_default_factory(field: Field[Any]) -> bool:
    """
    Test if the field has default factory.

    >>> @dataclasses.dataclass
    ... class C:
    ...     a: int
    ...     d: dict = dataclasses.field(default_factory=dict)
    >>> has_default_factory(dataclasses.fields(C)[0])
    False
    >>> has_default_factory(dataclasses.fields(C)[1])
    True
    """
    return field.default_factory is not dataclasses.MISSING


class ClassSerializer(Protocol):
    """
    Interface for custom class serializer.

    This protocol is intended to be used for custom class serializer.

    >>> from datetime import datetime
    >>> from serde import serde
    >>> from plum import dispatch
    >>> class MySerializer(ClassSerializer):
    ...     @dispatch
    ...     def serialize(self, value: datetime) -> str:
    ...         return value.strftime("%d/%m/%y")
    """

    def serialize(self, value: Any) -> Any:
        pass


class ClassDeserializer(Protocol):
    """
    Interface for custom class deserializer.

    This protocol is intended to be used for custom class deserializer.

    >>> from datetime import datetime
    >>> from serde import serde
    >>> from plum import dispatch
    >>> class MyDeserializer(ClassDeserializer):
    ...     @dispatch
    ...     def deserialize(self, cls: type[datetime], value: Any) -> datetime:
    ...         return datetime.strptime(value, "%d/%m/%y")
    """

    def deserialize(self, cls: Any, value: Any) -> Any:
        pass


GLOBAL_CLASS_SERIALIZER: list[ClassSerializer] = []

JSON_PASSTHROUGH_CHECKS: dict[type[Any], Callable[[Any], bool] | None] = {}
""" Cache of serde.passthrough. serialize clears it, since a class it decorates can change
the result for any class that has a field of that class. """

GLOBAL_CLASS_DESERIALIZER: list[ClassDeserializer] = []


def add_serializer(serializer: ClassSerializer) -> None:
    """
    Register custom global serializer.
    """
    GLOBAL_CLASS_SERIALIZER.append(serializer)


def add_deserializer(deserializer: ClassDeserializer) -> None:
    """
    Register custom global deserializer.
    """
    GLOBAL_CLASS_DESERIALIZER.append(deserializer)
