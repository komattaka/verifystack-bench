"""Client for the ledger service and the batch runner."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List

from .mock import LedgerService, Rejected, TransferRecord


@dataclass(frozen=True)
class Transfer:
    ref: str
    src: str
    dst: str
    amount: int  # cents


@dataclass
class BatchReport:
    """Outcome of a batch: ``applied`` holds the refs of transfers that were applied,
    ``failed`` maps the ref of a transfer that was not applied to the reason."""

    applied: List[str] = field(default_factory=list)
    failed: Dict[str, str] = field(default_factory=dict)


class TransferClient:
    def __init__(self, service: LedgerService, sleep: Callable[[float], None] = time.sleep) -> None:
        self.service = service
        self._sleep = sleep

    def send(self, transfer: Transfer) -> TransferRecord:
        """Send one transfer and return the ledger's record of it."""
        return self.service.transfer(transfer.ref, transfer.src, transfer.dst, transfer.amount)


def run_batch(client: TransferClient, transfers: Iterable[Transfer]) -> BatchReport:
    """Send every transfer, in order, and report what happened to each."""
    report = BatchReport()
    for transfer in transfers:
        try:
            client.send(transfer)
        except Rejected as exc:
            report.failed[transfer.ref] = str(exc)
        else:
            report.applied.append(transfer.ref)
    return report
