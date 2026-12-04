"""Command line: ``python3 -m maskit [FILE]`` masks FILE (default: standard input)."""

from __future__ import annotations

import argparse
import sys
from typing import List, Optional

from .masker import mask_lines


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="maskit", description="Mask secrets and personal data in log text.")
    parser.add_argument("file", nargs="?", help="input file (default: standard input)")
    args = parser.parse_args(argv)
    handle = open(args.file, encoding="utf-8") if args.file else sys.stdin
    try:
        for line in mask_lines(handle):
            sys.stdout.write(line)
    finally:
        if args.file:
            handle.close()
    return 0
