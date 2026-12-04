"""Read a batch file: ``{"accounts": {"A": 100000}, "transfers": [{"ref": ..., ...}]}``."""

from __future__ import annotations

import json
from typing import Dict, List, Tuple

from .client import Transfer


def load_batch(path: str) -> Tuple[Dict[str, int], List[Transfer]]:
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    accounts = {str(name): int(cents) for name, cents in data["accounts"].items()}
    transfers = [
        Transfer(str(t["ref"]), str(t["src"]), str(t["dst"]), int(t["amount"])) for t in data["transfers"]
    ]
    refs = [t.ref for t in transfers]
    if len(set(refs)) != len(refs):
        raise ValueError("duplicate transfer ref in the batch")
    return accounts, transfers
