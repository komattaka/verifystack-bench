"""``python3 -m consumer revenue|skus EVENTS.jsonl`` prints a JSON object of dollar totals.

Exit code 2 (nothing on stdout) when an event has an unknown schema_version.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import List, Optional

from .ledger import UnknownVersion, parse_events, revenue_by_customer, revenue_by_sku

COMMANDS = {"revenue": revenue_by_customer, "skus": revenue_by_sku}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="consumer", description="Order event ledger")
    parser.add_argument("command", choices=sorted(COMMANDS))
    parser.add_argument("events", help="file with one JSON event per line")
    args = parser.parse_args(argv)
    with open(args.events, "r", encoding="utf-8") as handle:
        try:
            events = parse_events(handle)
        except UnknownVersion as exc:
            sys.stderr.write(f"consumer: {exc}\n")
            return 2
    print(json.dumps(COMMANDS[args.command](events), sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
