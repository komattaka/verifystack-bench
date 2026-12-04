"""Stand-in for the payments ledger service. It belongs to the platform team.

What a client has to live with:

* ``transfer`` moves money. It is not idempotent and it does not deduplicate: two
  calls with the same ``client_ref`` are two transfers. The reference is only recorded.
* ``Rejected``: the request was refused (unknown account, bad amount, insufficient
  funds). Nothing changed.
* ``Unavailable``: the service turned the call away before processing it (HTTP 503).
  Nothing changed.
* ``Timeout``: no answer in time. The transfer may or may not have been applied.
* ``find_transfer(client_ref)`` is a read: the recorded transfer, or ``None``. It
  reflects every applied transfer at once, and it can time out as well.
* Other jobs use the same accounts, so a balance can change between two of your calls
  (their transfers carry refs that start with ``bg-`` and show up in ``transfers``).

With ``fault_rate`` above zero, calls fail at random, reproducibly from ``seed``; other
jobs write at the same rate (``churn``, default ``fault_rate``).
``calls`` is the service's own log of every call and its outcome; ``transfers`` is the
ledger itself, in application order.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Dict, List, Optional


class LedgerError(Exception):
    """Base class of every error raised by the ledger service."""


class Rejected(LedgerError):
    """The request was refused; nothing changed."""


class Unavailable(LedgerError):
    """The call was turned away before processing; nothing changed."""


class Timeout(LedgerError):
    """No answer in time; the effect of the call is unknown."""


@dataclass(frozen=True)
class TransferRecord:
    seq: int
    client_ref: str
    src: str
    dst: str
    amount: int


class LedgerService:
    def __init__(self, seed: int = 0, accounts: Optional[Dict[str, int]] = None, fault_rate: float = 0.0,
                 churn: Optional[float] = None) -> None:
        self._rng = random.Random(seed)
        self._balances: Dict[str, int] = dict(accounts or {})
        self.fault_rate = fault_rate
        self.churn = fault_rate if churn is None else churn
        self.transfers: List[TransferRecord] = []
        self.calls: List[dict] = []

    def balance(self, account: str) -> int:
        return self._balances[account]

    def transfer(self, client_ref: str, src: str, dst: str, amount: int) -> TransferRecord:
        """Move ``amount`` cents from ``src`` to ``dst``."""
        try:
            self._validate(src, dst, amount)
        except Rejected:
            self._log("transfer", client_ref, "rejected")
            raise
        try:
            if self._rng.random() < self.fault_rate:
                kind = self._rng.choice(["unavailable", "timeout_before", "timeout_after", "timeout_after"])
                if kind == "unavailable":
                    self._log("transfer", client_ref, "unavailable")
                    raise Unavailable("service unavailable")
                if kind == "timeout_after":
                    self._apply(client_ref, src, dst, amount)
                self._log("transfer", client_ref, "timeout")
                raise Timeout("no answer from the ledger")
            record = self._apply(client_ref, src, dst, amount)
            self._log("transfer", client_ref, "ok")
            return record
        finally:
            self._other_jobs()

    def find_transfer(self, client_ref: str) -> Optional[TransferRecord]:
        """The transfer recorded under ``client_ref`` (the first one, if there are several)."""
        if self._rng.random() < self.fault_rate:
            self._log("find", client_ref, "timeout")
            raise Timeout("no answer from the ledger")
        for record in self.transfers:
            if record.client_ref == client_ref:
                self._log("find", client_ref, "found")
                return record
        self._log("find", client_ref, "absent")
        return None

    def _other_jobs(self) -> None:
        if len(self._balances) >= 2 and self._rng.random() < self.churn:
            src, dst = self._rng.sample(sorted(self._balances), 2)
            amount = self._rng.randint(1, 50)
            if self._balances[src] >= amount:
                self._apply("bg-%d" % (len(self.transfers) + 1), src, dst, amount)

    def _validate(self, src: str, dst: str, amount: int) -> None:
        if src not in self._balances or dst not in self._balances:
            raise Rejected("unknown account")
        if src == dst:
            raise Rejected("source and destination are the same")
        if not isinstance(amount, int) or amount <= 0:
            raise Rejected("amount must be a positive number of cents")
        if self._balances[src] < amount:
            raise Rejected("insufficient funds")

    def _apply(self, client_ref: str, src: str, dst: str, amount: int) -> TransferRecord:
        self._balances[src] -= amount
        self._balances[dst] += amount
        record = TransferRecord(len(self.transfers) + 1, client_ref, src, dst, amount)
        self.transfers.append(record)
        return record

    def _log(self, op: str, client_ref: str, outcome: str) -> None:
        self.calls.append({"n": len(self.calls) + 1, "op": op, "ref": client_ref, "outcome": outcome})
