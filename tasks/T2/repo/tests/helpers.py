from datetime import datetime, timedelta

from retention import Item

NOW = datetime(2026, 3, 1, 12, 0, 0)


def ago(**kwargs):
    """A timestamp ``kwargs`` before NOW (e.g. ``ago(days=3, hours=2)``)."""
    return NOW - timedelta(**kwargs)


def item(item_id, **kwargs):
    return Item(item_id, ago(**kwargs))
