from typing import TYPE_CHECKING, Any

from serde.compat import get_args, get_origin

if TYPE_CHECKING:
    from serde.de import DeField
    from serde.se import SeField


def fullname(klass: type) -> str:
    module = klass.__module__
    if module == "builtins":
        return klass.__qualname__  # avoid outputs like 'builtins.str'
    return module + "." + klass.__qualname__


def is_numpy_type(typ: Any) -> bool:
    return is_bare_numpy_array(typ) or is_numpy_scalar(typ) or is_numpy_array(typ)


def is_numpy_available() -> bool:
    return encode_numpy is not None


try:
    import numpy as np
    import numpy.typing as npt

    def encode_numpy(obj: Any) -> Any:
        if isinstance(obj, np.ndarray):
            return obj.tolist()
        if isinstance(obj, np.datetime64):
            return obj.item().isoformat()
        if isinstance(obj, np.generic):
            return obj.item()
        raise TypeError(f"Object of type {fullname(type(obj))} is not serializable")

    def is_bare_numpy_array(typ: Any) -> bool:
        """
        Test if the type is `np.ndarray` or `npt.NDArray` without type args.

        >>> import numpy as np
        >>> import numpy.typing as npt
        >>> is_bare_numpy_array(npt.NDArray[np.int64])
        False
        >>> is_bare_numpy_array(npt.NDArray)
        True
        >>> is_bare_numpy_array(np.ndarray)
        True
        """
        return typ in (np.ndarray, npt.NDArray)

    def is_numpy_scalar(typ: Any) -> bool:
        try:
            return issubclass(typ, np.generic)
        except TypeError:
            return False

    def is_numpy_datetime(typ: Any) -> bool:
        try:
            return issubclass(typ, np.datetime64)
        except TypeError:
            return False

    def serialize_numpy_scalar(arg: "SeField[Any]") -> str:
        return f"{arg.varname}.item()"

    def deserialize_numpy_scalar(arg: "DeField[Any]") -> str:
        return f"{fullname(arg.type)}({arg.data})"

    def is_numpy_array(typ: Any) -> bool:
        origin = get_origin(typ)
        if origin is not None:
            typ = origin
        return typ is np.ndarray

    def is_numpy_jaxtyping(typ: Any) -> bool:
        try:
            import jaxtyping

            typ = get_origin(typ) or typ
            return issubclass(typ, jaxtyping.AbstractArray) and (
                getattr(typ, "array_type", None) is np.ndarray
            )
        except (ImportError, TypeError):
            return False

    def serialize_numpy_array(arg: "SeField[Any]") -> str:
        return f"{arg.varname}.tolist()"

    def serialize_numpy_datetime(arg: "SeField[Any]") -> str:
        return f"{arg.varname}.item().isoformat()"

    def deserialize_numpy_array(arg: "DeField[Any]") -> str:
        if is_bare_numpy_array(arg.type):
            return f"numpy.array({arg.data})"

        dtype = fullname(arg[1][0].type)
        return f"numpy.array({arg.data}, dtype={dtype})"

    def deserialize_numpy_jaxtyping_array(arg: "DeField[Any]") -> str:
        dtype = f"numpy.{arg.type.dtypes[-1]}"
        return f"numpy.array({arg.data}, dtype={dtype})"

    def deserialize_numpy_array_direct(typ: Any, arg: Any) -> Any:
        if is_bare_numpy_array(typ):
            return np.array(arg)

        dtype = get_args(get_args(typ)[1])[0]
        return np.array(arg, dtype=dtype)

except ImportError:
    # Marks numpy as unavailable; checked by `is_numpy_available`.
    encode_numpy = None  # type: ignore[assignment]  # pyright: ignore[reportAssignmentType]

    def is_numpy_scalar(typ: Any) -> bool:
        return False

    def is_numpy_datetime(typ: Any) -> bool:
        return False

    def serialize_numpy_scalar(arg: "SeField[Any]") -> str:
        return ""

    def deserialize_numpy_scalar(arg: "DeField[Any]") -> str:
        return ""

    def is_numpy_array(typ: Any) -> bool:
        return False

    def is_numpy_jaxtyping(typ: Any) -> bool:
        return False

    def serialize_numpy_array(arg: "SeField[Any]") -> str:
        return ""

    def serialize_numpy_datetime(arg: "SeField[Any]") -> str:
        return ""

    def deserialize_numpy_array(arg: "DeField[Any]") -> str:
        return ""

    def deserialize_numpy_jaxtyping_array(arg: "DeField[Any]") -> str:
        return ""

    def deserialize_numpy_array_direct(typ: Any, arg: Any) -> Any:
        return arg
