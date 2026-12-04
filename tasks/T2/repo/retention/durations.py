"""Parsing of the policy notation used in configuration files, e.g. ``30d+3d``."""

from __future__ import annotations

import re

from .model import Policy

_POLICY = re.compile(r"^\s*(\d+)d\s*(?:\+\s*(\d+)d\s*)?$")


def parse_policy(text: str) -> Policy:
    """``"30d"`` is 30 days with no grace period; ``"30d+3d"`` adds 3 days of grace."""
    match = _POLICY.match(text)
    if match is None:
        raise ValueError(f"invalid retention policy: {text!r}")
    max_age = int(match.group(1))
    grace = int(match.group(2)) if match.group(2) is not None else 0
    return Policy(max_age_days=max_age, grace_days=grace)
