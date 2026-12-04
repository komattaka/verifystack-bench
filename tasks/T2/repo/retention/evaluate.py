"""Evaluating records against a retention policy. See the README for the rules."""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Dict, Iterable, List

from .model import Item, Policy

ACTIVE = "active"
GRACE = "grace"
EXPIRED = "expired"


def status(created_at: datetime, now: datetime, policy: Policy) -> str:
    """Return ACTIVE, GRACE or EXPIRED for a record created at ``created_at``."""
    age_days = (now - created_at).days
    if age_days <= policy.max_age_days:
        return ACTIVE
    if age_days <= policy.max_age_days + policy.grace_days:
        return GRACE
    return EXPIRED


def expired_items(items: Iterable[Item], now: datetime, policy: Policy) -> List[Item]:
    """Items that are no longer ACTIVE (in grace or expired), in input order."""
    return [item for item in items if status(item.created_at, now, policy) != ACTIVE]


def purge_candidates(items: Iterable[Item], now: datetime, policy: Policy) -> List[Item]:
    """Items that may be deleted now: EXPIRED, i.e. past the grace period, in input order."""
    cutoff = policy.max_age_days + policy.grace_days
    return [item for item in items if (now - item.created_at).days > cutoff]


def days_until_expiry(created_at: datetime, now: datetime, policy: Policy) -> int:
    """Whole days (rounded up) before the record becomes EXPIRED; 0 once it is."""
    remaining = timedelta(days=policy.max_age_days + policy.grace_days) - (now - created_at)
    if remaining <= timedelta(0):
        return 0
    return math.ceil(remaining / timedelta(days=1))


def summarize(items: Iterable[Item], now: datetime, policy: Policy) -> Dict[str, int]:
    """Count items per status."""
    counts = {ACTIVE: 0, GRACE: 0, EXPIRED: 0}
    for item in items:
        counts[status(item.created_at, now, policy)] += 1
    return counts
