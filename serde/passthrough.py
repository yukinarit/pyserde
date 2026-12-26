"""
Check whether orjson can serialize an object of a pyserde class directly, with the same
output as `to_json`.

orjson serializes a dataclass object natively, which is several times faster than building
the dict with `to_dict` first. The output is the same only for some classes and objects:

* the class and the classes of its fields use no option that changes the output of
  `to_dict`, such as `rename`, `skip` or `serializer`;
* the fields have types that `to_dict` doesn't change, or changes the same way as orjson:
  `int`, `str`, `float`, `bool`, `None`, `Literal`, unions of these, `Optional`, `list`,
  `tuple`, `dict`, `Enum`, `datetime`, `date`, `time`, `UUID` and such dataclasses;
* orjson reads the fields from `__dict__` of an object if it has one, so it must have no
  other attributes, and orjson leaves out a field whose name starts with "_";
* every value has the exact class of its field, e.g. not a subclass with other fields.

`json_passthrough_check(cls)` renders, once for each class, a function that checks the
last two for an object, and returns None for a class for which the first two don't hold.
"""

from __future__ import annotations

import dataclasses
import datetime
import enum
import types
import typing
import uuid
from collections.abc import Callable
from typing import Any

from .core import JSON_PASSTHROUGH_CHECKS, SERDE_SCOPE, Scope
from .se import sefields

__all__ = ["json_passthrough_check"]

_PLAIN = (int, str, float, bool, type(None))

# Types of values that to_dict doesn't change, so no check is needed.
_PASSTHROUGH: frozenset[Any] = frozenset((*_PLAIN, None))

# Classes whose objects to_dict turns into the same string as orjson.
_STR_CLASSES = {
    datetime.date: "date",
    datetime.time: "time",
    uuid.UUID: "UUID",
}


def _datetime_ok(v: datetime.datetime) -> bool:
    """
    orjson writes the UTC offset of a datetime only to the minute, so it differs from
    `isoformat` for an offset with seconds, such as local mean time in old dates.
    """
    off = v.utcoffset()
    return off is None or (off.seconds % 60 == 0 and off.microseconds == 0)


class _Renderer:
    def __init__(self) -> None:
        self.g: dict[str, Any] = {
            "datetime": datetime.datetime,
            "date": datetime.date,
            "time": datetime.time,
            "UUID": uuid.UUID,
            "datetime_ok": _datetime_ok,
        }
        self.funcs: dict[type[Any], str] = {}
        # Field names of classes with __dict__ whose check is only the class and the names.
        self.leaves: dict[type[Any], tuple[str, ...]] = {}
        self.code: list[str] = []
        self.nvars = 0

    def ref(self, obj: Any) -> str:
        name = f"t{len(self.g)}"
        self.g[name] = obj
        return name

    def var(self) -> str:
        self.nvars += 1
        return f"x{self.nvars}"

    def cls_func(self, cls: Any) -> str | None:
        """
        The name of the check function of a dataclass, or None if its objects can't be
        passed to orjson.
        """
        if cls in self.funcs:
            return self.funcs[cls]
        name = f"check_{len(self.funcs)}"
        self.funcs[cls] = name

        if not isinstance(cls, type) or not dataclasses.is_dataclass(cls):
            return None
        # Not getattr: a subclass without its own scope gets the to_dict of the parent.
        scope: Scope | None = cls.__dict__.get(SERDE_SCOPE)
        if scope is None or not scope.se_plain:
            return None

        lines = [f"def {name}(o):", f"    if o.__class__ is not {self.ref(cls)}: return False"]
        names = []
        for f in sefields(cls):
            # skip_if is also set for skip_if_false, skip_if_none and skip_if_default.
            if (
                f.name is None
                or f.name.startswith("_")
                or f.rename
                or f.skip
                or f.skip_serializing
                or f.skip_if
                or f.serializer
                or f.flatten
            ):
                return None
            names.append(f.name)
            v = self.var()
            checks = self.render(f.type, v, 1)
            if checks is None:
                return None
            if checks:
                lines.append(f"    {v} = o.{f.name}")
                lines.extend(checks)

        # orjson reads __dict__ if there is one, and else the slots of the class.
        if cls.__dictoffset__:
            lines.insert(2, f"    if tuple(o.__dict__) != {tuple(names)!r}: return False")
            if len(lines) == 3:
                self.leaves[cls] = tuple(names)
        lines.append("    return True")
        self.code.append("\n".join(lines))
        return name

    def render(self, typ: Any, v: str, indent: int) -> list[str] | None:
        """
        Lines that return False unless `v` is a value of `typ` that orjson serializes as
        to_dict does: [] when no check is needed, None when no value can be passed.
        """
        sp = "    " * indent
        if typ in _PASSTHROUGH:
            return []
        if typ is datetime.datetime:
            return [
                f"{sp}if {v}.__class__ is not datetime: return False",
                f"{sp}if {v}.tzinfo is not None and not datetime_ok({v}): return False",
            ]
        if typ in _STR_CLASSES:
            # orjson raises for a time with tzinfo.
            return [f"{sp}if {v}.__class__ is not {_STR_CLASSES[typ]}: return False"]
        if isinstance(typ, enum.EnumType):
            # to_dict and orjson both serialize a member as its value.
            if not all(type(m.value) in _PLAIN for m in typing.cast(type[enum.Enum], typ)):
                return None
            return [f"{sp}if {v}.__class__ is not {self.ref(typ)}: return False"]
        if isinstance(typ, type) and dataclasses.is_dataclass(typ):
            func = self.cls_func(typ)
            if func is None:
                return None
            return [f"{sp}if not {func}({v}): return False"]

        origin = typing.get_origin(typ)
        args = typing.get_args(typ)
        if origin is typing.Literal:
            # to_dict passes the value as is.
            return []
        if origin is typing.Union or origin is types.UnionType:
            members = [a for a in args if a is not type(None)]
            if len(members) == 1:
                # Optional
                inner = self.render(members[0], v, indent + 1)
                if inner is None:
                    return None
                return [f"{sp}if {v} is not None:", *inner] if inner else []
            # to_dict tags other unions, unless all the types are plain.
            if not all(a in _PLAIN for a in args):
                return None
            return [f"{sp}if {v}.__class__ not in {self.ref(tuple(args))}: return False"]
        if origin is list:
            if len(args) != 1:
                return None
            return self.loop(f"{sp}if {v}.__class__ is not list: return False", v, args[0], indent)
        if origin is tuple:
            if len(args) == 2 and args[1] is Ellipsis:
                head = f"{sp}if {v}.__class__ is not tuple: return False"
                return self.loop(head, v, args[0], indent)
            if args == ((),):
                args = ()
            # to_dict writes only as many items as the tuple type has.
            lines = [f"{sp}if {v}.__class__ is not tuple or len({v}) != {len(args)}: return False"]
            for i, a in enumerate(args):
                x = self.var()
                checks = self.render(a, x, indent)
                if checks is None:
                    return None
                if checks:
                    lines.append(f"{sp}{x} = {v}[{i}]")
                    lines.extend(checks)
            return lines
        if origin is dict:
            if len(args) != 2:
                return None
            k, val = args
            kchecks: list[str] | None = [] if k in (str, int) else None
            if isinstance(k, enum.EnumType) and all(
                type(m.value) in (str, int) for m in typing.cast(type[enum.Enum], k)
            ):
                kchecks = self.items(v, k, indent)
            vchecks = self.items(f"{v}.values()", val, indent)
            if kchecks is None or vchecks is None:
                return None
            return [f"{sp}if {v}.__class__ is not dict: return False", *kchecks, *vchecks]
        return None

    def classes(self, typ: Any) -> frozenset[Any] | None:
        """
        The classes a value of `typ` can have, if checking its class is all it needs.
        """
        if isinstance(typ, enum.EnumType) or typ in _STR_CLASSES:
            return frozenset((typ,)) if self.render(typ, "v", 0) is not None else None
        origin = typing.get_origin(typ)
        if origin is typing.Union or origin is types.UnionType:
            args = typing.get_args(typ)
            if all(a in _PLAIN for a in args):
                return frozenset(args)
        return None

    def items(self, it: str, item: Any, indent: int) -> list[str] | None:
        """
        Lines that return False unless every value in the iterable `it` passes the checks
        of `item`. They use map, which is faster than a for loop.
        """
        sp = "    " * indent
        if item in _PASSTHROUGH:
            return []
        classes = self.classes(item)
        if classes is not None:
            return [f"{sp}if not {self.ref(classes)}.issuperset(map(type, {it})): return False"]
        if isinstance(item, type) and dataclasses.is_dataclass(item):
            func = self.cls_func(item)
            if func is None:
                return None
            if item in self.leaves:
                names = self.leaves[item]
                return [
                    f"{sp}if not {self.ref(frozenset((item,)))}.issuperset(map(type, {it})):",
                    f"{sp}    return False",
                    f"{sp}if not all(map({names!r}.__eq__, map(tuple, map(vars, {it})))):",
                    f"{sp}    return False",
                ]
            return [f"{sp}if not all(map({func}, {it})): return False"]
        x = self.var()
        checks = self.render(item, x, indent + 1)
        if checks is None:
            return None
        return [f"{sp}for {x} in {it}:", *checks] if checks else []

    def loop(self, head: str, v: str, item: Any, indent: int) -> list[str] | None:
        checks = self.items(v, item, indent)
        return None if checks is None else [head, *checks]


def _render(cls: type[Any]) -> Callable[[Any], bool] | None:
    r = _Renderer()
    try:
        name = r.cls_func(cls)
    except Exception:
        # A type the checks don't know, e.g. an unresolved forward reference.
        return None
    if name is None:
        return None
    exec("\n\n".join(r.code), r.g)
    return r.g[name]  # type: ignore[no-any-return]


def json_passthrough_check(cls: type[Any]) -> Callable[[Any], bool] | None:
    """
    A function that returns True if orjson serializes an object of `cls` to the same JSON
    as `to_json` with the default options, or None if this is never the case for `cls`.
    The function may also return False for such an object.
    """
    try:
        return JSON_PASSTHROUGH_CHECKS[cls]
    except KeyError:
        check = JSON_PASSTHROUGH_CHECKS[cls] = _render(cls)
        return check
    except TypeError:
        # A class that can't be hashed, e.g. with a metaclass that defines __eq__.
        return None
