"""Command line: ``python3 -m ledger run BATCH.json [--seed N] [--fault-rate F]``."""

from __future__ import annotations

import argparse
from typing import List, Optional

from .batchfile import load_batch
from .client import TransferClient, run_batch
from .mock import LedgerService


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="ledger")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="run a batch of transfers against the ledger service")
    run.add_argument("batch")
    run.add_argument("--seed", type=int, default=0)
    run.add_argument("--fault-rate", type=float, default=0.0)
    args = parser.parse_args(argv)

    accounts, transfers = load_batch(args.batch)
    service = LedgerService(seed=args.seed, accounts=accounts, fault_rate=args.fault_rate)
    report = run_batch(TransferClient(service), transfers)
    for ref in report.applied:
        print("applied  %s" % ref)
    for ref, reason in report.failed.items():
        print("failed   %s: %s" % (ref, reason))
    print("%d applied, %d failed" % (len(report.applied), len(report.failed)))
    return 0 if not report.failed else 1
