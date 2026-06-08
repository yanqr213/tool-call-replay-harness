"""Configuration loading and validation."""

import json
from pathlib import Path
from typing import Any, Dict, Optional

from .errors import ConfigError


DEFAULT_CONFIG: Dict[str, Any] = {
    "name": "tool-call-replay",
    "transcript": None,
    "fixtures": None,
    "assertions": {},
    "reports": {},
}


def load_config(path: Optional[str]) -> Dict[str, Any]:
    if not path:
        return dict(DEFAULT_CONFIG)
    p = Path(path)
    if not p.exists():
        raise ConfigError(f"config file not found: {path}")
    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ConfigError("config file must be a JSON object")
    config = dict(DEFAULT_CONFIG)
    config.update(data)
    validate_config(config)
    base = p.parent
    for key in ("transcript", "fixtures"):
        if config.get(key) and not Path(config[key]).is_absolute():
            config[key] = str((base / config[key]).resolve())
    reports = config.get("reports", {})
    if isinstance(reports, dict):
        for key, value in list(reports.items()):
            if value and not Path(value).is_absolute():
                reports[key] = str((base / value).resolve())
    return config


def validate_config(config: Dict[str, Any]) -> None:
    if not isinstance(config.get("name"), str):
        raise ConfigError("name must be a string")
    if config.get("transcript") is not None and not isinstance(config.get("transcript"), str):
        raise ConfigError("transcript must be a string path")
    if config.get("fixtures") is not None and not isinstance(config.get("fixtures"), str):
        raise ConfigError("fixtures must be a string path")
    assertions = config.get("assertions", {})
    if not isinstance(assertions, dict):
        raise ConfigError("assertions must be an object")
    _validate_list(assertions, "required_tools")
    _validate_list(assertions, "forbidden_tools")
    _validate_order(assertions.get("order"))
    if "counts" in assertions and not isinstance(assertions["counts"], dict):
        raise ConfigError("assertions.counts must be an object")
    if "retries" in assertions and not isinstance(assertions["retries"], dict):
        raise ConfigError("assertions.retries must be an object")
    if "errors" in assertions and not isinstance(assertions["errors"], dict):
        raise ConfigError("assertions.errors must be an object")
    if "budget" in assertions and not isinstance(assertions["budget"], dict):
        raise ConfigError("assertions.budget must be an object")
    if "contracts" in assertions:
        if not isinstance(assertions["contracts"], list):
            raise ConfigError("assertions.contracts must be an array")
        for i, contract in enumerate(assertions["contracts"]):
            if not isinstance(contract, dict):
                raise ConfigError(f"assertions.contracts[{i}] must be an object")
    reports = config.get("reports", {})
    if reports is not None and not isinstance(reports, dict):
        raise ConfigError("reports must be an object")


def _validate_list(parent: Dict[str, Any], key: str) -> None:
    if key in parent and not isinstance(parent[key], list):
        raise ConfigError(f"assertions.{key} must be an array")


def _validate_order(order: Any) -> None:
    if order is None:
        return
    if isinstance(order, list):
        return
    if isinstance(order, dict) and isinstance(order.get("sequence", []), list):
        return
    raise ConfigError("assertions.order must be an array or object with sequence")
