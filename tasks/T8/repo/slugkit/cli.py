"""Command line: ``python3 -m slugkit [--sep C] [--max-length N] TITLE...``."""

from __future__ import annotations

import argparse
from typing import List, Optional

from .slug import slugify


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="slugkit", description="Print the slug of each title.")
    parser.add_argument("titles", nargs="+", metavar="TITLE")
    parser.add_argument("--sep", default="-")
    parser.add_argument("--max-length", type=int, default=None)
    args = parser.parse_args(argv)
    try:
        for title in args.titles:
            print(slugify(title, sep=args.sep, max_length=args.max_length))
    except ValueError as exc:
        parser.error(str(exc))
    return 0
