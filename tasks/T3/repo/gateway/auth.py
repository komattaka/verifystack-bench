"""Authorization decisions for incoming requests."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, Optional

from .config import Config, Rule


@dataclass(frozen=True)
class Request:
    method: str
    path: str
    headers: Dict[str, str] = field(default_factory=dict)

    def header(self, name: str) -> Optional[str]:
        wanted = name.lower()
        for key, value in self.headers.items():
            if key.lower() == wanted:
                return value
        return None


@dataclass(frozen=True)
class Decision:
    allowed: bool
    status: int
    reason: str


def match_rule(config: Config, path: str) -> Optional[Rule]:
    """The rule with the longest prefix covering ``path``; None for public paths."""
    best: Optional[Rule] = None
    for rule in config.rules:
        prefix = rule.prefix.rstrip("/")
        if path == prefix or path.startswith(prefix + "/"):
            if best is None or len(prefix) > len(best.prefix.rstrip("/")):
                best = rule
    return best


def authorize(request: Request, config: Config, now: datetime) -> Decision:
    rule = match_rule(config, request.path)
    if rule is None:
        return Decision(True, 200, "public")
    secret = request.header("X-Api-Key")
    key = config.keys.get(secret) if secret else None
    if key is None:
        return Decision(False, 401, "invalid_api_key")
    if key.expires_at is not None and now >= key.expires_at:
        return Decision(False, 401, "expired_api_key")
    if rule.scope not in key.scopes:
        return Decision(False, 403, "insufficient_scope")
    return Decision(True, 200, "ok")
