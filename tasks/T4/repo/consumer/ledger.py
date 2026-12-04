"""The revenue ledger: reads order events and totals them up."""

from __future__ import annotations

import json
from typing import Any, Dict, Iterable, List

SUPPORTED_VERSIONS = (1,)


class UnknownVersion(ValueError):
    """An event declares a schema_version this consumer does not know."""


def parse_events(lines: Iterable[str]) -> List[Dict[str, Any]]:
    """Parse JSON lines, skipping blank lines; refuse unknown schema versions."""
    events = []
    for number, line in enumerate(lines, start=1):
        line = line.strip()
        if not line:
            continue
        event = json.loads(line)
        version = event.get("schema_version")
        if version not in SUPPORTED_VERSIONS:
            raise UnknownVersion(f"line {number}: unsupported schema_version {version!r}")
        events.append(event)
    return events


def _cents(dollars: float) -> int:
    return round(dollars * 100)


def revenue_by_customer(events: Iterable[Dict[str, Any]]) -> Dict[str, float]:
    """Dollars per customer, sorted by customer id."""
    totals: Dict[str, int] = {}
    for event in events:
        customer = event["customer_id"]
        totals[customer] = totals.get(customer, 0) + _cents(event["total"])
    return {customer: cents / 100 for customer, cents in sorted(totals.items())}


def revenue_by_sku(events: Iterable[Dict[str, Any]]) -> Dict[str, float]:
    """Dollars per SKU (quantity times unit price), sorted by SKU."""
    totals: Dict[str, int] = {}
    for event in events:
        for item in event["items"]:
            totals[item["sku"]] = totals.get(item["sku"], 0) + item["qty"] * _cents(item["unit_price"])
    return {sku: cents / 100 for sku, cents in sorted(totals.items())}
