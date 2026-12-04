"""``python3 -m producer emit ORDERS.json`` prints one event per order as JSON lines."""

from __future__ import annotations

import argparse
import json
import sys
from typing import List, Optional

from .events import emit


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="producer", description="Order event producer")
    sub = parser.add_subparsers(dest="command", required=True)
    cmd = sub.add_parser("emit", help="emit events for the orders in a JSON file")
    cmd.add_argument("orders", help="JSON file holding a list of orders")
    args = parser.parse_args(argv)
    with open(args.orders, "r", encoding="utf-8") as handle:
        orders = json.load(handle)
    emit(orders, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
