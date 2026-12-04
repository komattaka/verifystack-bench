"""Value types of the retention library."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Policy:
    """How long records are kept: ``max_age_days`` active, then ``grace_days`` of grace."""

    max_age_days: int
    grace_days: int = 0

    def __post_init__(self) -> None:
        if self.max_age_days < 0 or self.grace_days < 0:
            raise ValueError("retention periods must not be negative")


@dataclass(frozen=True)
class Item:
    """A record subject to retention."""

    id: str
    created_at: datetime
