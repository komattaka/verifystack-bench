"""Building order events from orders."""

from __future__ import annotations

import json
from typing import Any, Dict, Iterable, TextIO

SCHEMA_VERSION = 1


def build_event(order: Dict[str, Any]) -> Dict[str, Any]:
    """Turn one order (``order_id``, ``customer_id``, ``items`` with dollar prices) into an event."""
    items = [
        {"sku": item["sku"], "qty": item["qty"], "unit_price": item["unit_price"]}
        for item in order["items"]
    ]
    total = round(sum(item["qty"] * item["unit_price"] for item in items), 2)
    return {
        "schema_version": SCHEMA_VERSION,
        "event_id": f"evt-{order['order_id']}",
        "order_id": order["order_id"],
        "customer_id": order["customer_id"],
        "total": total,
        "items": items,
    }


def emit(orders: Iterable[Dict[str, Any]], out: TextIO) -> int:
    """Write one JSON line per order; returns the number of events written."""
    count = 0
    for order in orders:
        out.write(json.dumps(build_event(order), sort_keys=True) + "\n")
        count += 1
    return count
