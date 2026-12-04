"""Gateway configuration: API keys and the path prefixes that require them."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, FrozenSet, Optional, Tuple


class ConfigError(Exception):
    """The configuration is not usable."""


@dataclass(frozen=True)
class ApiKey:
    scopes: FrozenSet[str]
    expires_at: Optional[datetime]


@dataclass(frozen=True)
class Rule:
    prefix: str
    scope: str


@dataclass(frozen=True)
class Config:
    keys: Dict[str, ApiKey]
    rules: Tuple[Rule, ...]


def _parse_time(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ")


def parse_config(data: Dict[str, Any]) -> Config:
    if data.get("version") != 1:
        raise ConfigError("unsupported config version")
    keys: Dict[str, ApiKey] = {}
    for secret, entry in data["keys"].items():
        expires = entry.get("expires_at")
        keys[secret] = ApiKey(
            scopes=frozenset(entry["scopes"]),
            expires_at=_parse_time(expires) if expires else None,
        )
    rules = tuple(Rule(rule["prefix"], rule["scope"]) for rule in data["protected"])
    return Config(keys=keys, rules=rules)


def load_config(path: str) -> Config:
    with open(path, "r", encoding="utf-8") as handle:
        return parse_config(json.load(handle))
