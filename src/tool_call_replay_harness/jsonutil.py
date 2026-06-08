"""JSON helpers for matching and extracting nested values."""

from typing import Any, Iterable, List


MISSING = object()


def get_path(data: Any, path: str, default: Any = MISSING) -> Any:
    """Return a dotted path from dict/list data."""

    current = data
    if path == "":
        return current
    for part in path.split("."):
        if isinstance(current, dict):
            if part not in current:
                return default
            current = current[part]
        elif isinstance(current, list):
            try:
                current = current[int(part)]
            except (ValueError, IndexError):
                return default
        else:
            return default
    return current


def contains_value(actual: Any, expected: Any) -> bool:
    """Return True when actual structurally contains expected."""

    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return False
        for key, expected_value in expected.items():
            if key not in actual:
                return False
            if not contains_value(actual[key], expected_value):
                return False
        return True
    if isinstance(expected, list):
        if not isinstance(actual, list):
            return False
        if len(expected) > len(actual):
            return False
        return all(
            any(contains_value(actual_item, expected_item) for actual_item in actual)
            for expected_item in expected
        )
    if isinstance(actual, str) and isinstance(expected, str):
        return expected in actual
    return actual == expected


def ensure_object(value: Any, name: str) -> dict:
    if not isinstance(value, dict):
        raise TypeError(f"{name} must be an object")
    return value


def as_list(value: Any) -> List[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def flatten(items: Iterable[Iterable[Any]]) -> List[Any]:
    return [item for group in items for item in group]
