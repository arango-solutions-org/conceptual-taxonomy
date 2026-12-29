"""Checks on what the caller passed in.

An input the library cannot use is an error, never an omission. Dropping a discriminator because
of a misspelled key gives a smaller taxonomy that looks finished, and nothing says why.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from decimal import Decimal
from numbers import Real
from typing import Any, TypeVar

from .types import Discriminator, KeyContainment, SpecializationMeasurement

T = TypeVar("T")

_NUMBER = (Real, Decimal, type(None))
#: The type of each field, and how to say it. ``None`` for a number means "not measured".
_FIELDS: dict[type, dict[str, tuple[Any, str]]] = {
    Discriminator: {
        "container": (str, "a string"),
        "field": (str, "a string"),
        "values": ((list, tuple), "a list of strings"),
        "parent_entity": ((str, type(None)), "a string or None"),
        "entities": (Mapping, "a mapping of value to entity name"),
    },
    KeyContainment: {
        "child": (str, "a string"),
        "parent": (str, "a string"),
        "ratio": (_NUMBER, "a number or None"),
    },
    SpecializationMeasurement: {
        "parent": (str, "a string"),
        "parent_keys_in_multiple_children": (_NUMBER, "a number or None"),
        "parent_keys_in_no_child": (_NUMBER, "a number or None"),
        "parent_key_count": (_NUMBER, "a number or None"),
    },
}


def _wrong(where: str, expected: str, got: Any) -> TypeError:
    return TypeError(f"{where} must be {expected}, not {type(got).__name__}")


def read_items(items: Any, cls: type[T], argument: str) -> list[T]:
    """The caller's list of ``cls``, each given as an instance or as a dict of its fields."""
    if items is None:
        return []
    if not isinstance(items, Iterable) or isinstance(items, (str, Mapping)):
        raise _wrong(argument, f"a list of {cls.__name__}", items)

    out: list[T] = []
    for index, item in enumerate(items):
        where = f"{argument}[{index}]"
        if isinstance(item, Mapping):
            try:
                item = cls(**item)
            except TypeError as err:
                raise TypeError(f"{where}: {err}") from None
        if not isinstance(item, cls):
            raise _wrong(where, f"a {cls.__name__} or a dict", item)
        for name, (types, expected) in _FIELDS[cls].items():
            value = getattr(item, name)
            if not isinstance(value, types):
                raise _wrong(f"{where}.{name}", expected, value)
        if isinstance(item, Discriminator):
            strings = [*item.values, *item.entities.keys(), *item.entities.values()]
            for value in strings:
                if not isinstance(value, str):
                    raise _wrong(f"{where}: every value and entity name", "a string", value)
        out.append(item)
    return out


def section(parent: Mapping[str, Any], key: str, kind: type[T], where: str) -> T:
    """``parent[key]``, or an empty ``kind`` when it is missing or ``None``."""
    value = parent.get(key)
    if value is None:
        return kind()
    if not isinstance(value, kind):
        raise _wrong(where, f"a {kind.__name__}", value)
    return value
