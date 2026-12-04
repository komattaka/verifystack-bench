"""Command line entry point: ``python -m nightly <command>``."""

from __future__ import annotations

import argparse
import sys
from typing import List, Optional

from . import config
from .report import read_report


def _cmd_jobs(args: argparse.Namespace) -> int:
    for name in config.NIGHTLY_JOBS:
        print(name)
    return 0


def _cmd_show(args: argparse.Namespace) -> int:
    report = read_report(args.report)
    print(f"batch {report.get('batch_id', '?')}: {report.get('status', '?')}")
    for job in report.get("jobs", []):
        evidence = job.get("evidence_id") or "-"
        print(f"  {job['name']:<10} {job['status']:<10} {evidence}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="nightly", description="Nightly batch tools")
    sub = parser.add_subparsers(dest="command", required=True)

    jobs = sub.add_parser("jobs", help="list the jobs of the nightly batch")
    jobs.set_defaults(func=_cmd_jobs)

    show = sub.add_parser("show", help="print a summary of a batch report")
    show.add_argument("report", help="path of a report file")
    show.set_defaults(func=_cmd_show)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
