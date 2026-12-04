"""The job record."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Dict, FrozenSet, Optional, Tuple

DEFAULT_RETRY_DELAYS: Tuple[timedelta, ...] = (timedelta(seconds=30), timedelta(minutes=5))


class JobState(Enum):
    PENDING = "pending"
    DONE = "done"
    DEAD = "dead"


@dataclass
class Job:
    id: str
    name: str
    run_at: datetime
    payload: Dict[str, Any] = field(default_factory=dict)
    priority: int = 0
    tags: FrozenSet[str] = frozenset()
    retry_delays: Tuple[timedelta, ...] = DEFAULT_RETRY_DELAYS
    attempts: int = 0
    state: JobState = JobState.PENDING
    last_error: Optional[str] = None
