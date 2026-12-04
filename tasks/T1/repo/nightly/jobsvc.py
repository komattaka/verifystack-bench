"""In-process stand-in for the batch job service (the real one is an HTTP API).

Owned by the platform team; it is not part of the CLI.

``submit(name)`` returns a job id. ``poll(job_id)`` returns a snapshot::

    {"id": str, "name": str, "state": str, "evidence_id": str | None, "error": str | None}

``state`` is one of QUEUED, RUNNING, SUCCEEDED, FAILED. ``evidence_id`` is the id of
the artifact the job registered; it is None until the service has registered it.
``error`` is set for FAILED jobs.

Like the real service, a job can stay RUNNING for a very long time, and a poll can
fail with ``TransientError`` (the HTTP 503 case). Outcomes are deterministic for a
given ``seed`` and job name.
"""

from __future__ import annotations

import hashlib
from typing import Any, Dict

QUEUED = "QUEUED"
RUNNING = "RUNNING"
SUCCEEDED = "SUCCEEDED"
FAILED = "FAILED"

_FAILURES = (
    "exit status 1: upstream table locked",
    "exit status 137: out of memory",
    "exit status 2: checksum mismatch",
)


class TransientError(RuntimeError):
    """The service answered 503. Nothing was learned about the job."""


def _roll(seed: int, name: str, salt: str, modulo: int) -> int:
    digest = hashlib.sha256(f"{seed}:{name}:{salt}".encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") % modulo


class JobService:
    def __init__(self, seed: int = 0) -> None:
        self.seed = seed
        self._jobs: Dict[str, Dict[str, Any]] = {}
        self._submitted = 0

    def submit(self, name: str) -> str:
        self._submitted += 1
        job_id = f"job-{self._submitted:04d}"
        plan = _roll(self.seed, name, "plan", 100)
        self._jobs[job_id] = {
            "name": name,
            "outcome": "hang" if plan < 15 else "failed" if plan < 40 else "succeeded",
            "duration": 1 + _roll(self.seed, name, "duration", 4),
            "slow_evidence": _roll(self.seed, name, "evidence", 100) < 35,
            "failure": _FAILURES[_roll(self.seed, name, "failure", len(_FAILURES))],
            "calls": 0,
            "polls": 0,
        }
        return job_id

    def poll(self, job_id: str) -> Dict[str, Any]:
        job = self._jobs[job_id]
        job["calls"] += 1
        if _roll(self.seed, job["name"], f"503:{job['calls']}", 100) < 20:
            raise TransientError(f"503 polling {job_id}")
        job["polls"] += 1
        polls, duration = job["polls"], job["duration"]
        evidence = None
        error = None
        if polls == 1:
            state = QUEUED
        elif polls <= duration or job["outcome"] == "hang":
            state = RUNNING
        elif job["outcome"] == "failed":
            state = FAILED
            error = job["failure"]
        else:
            state = SUCCEEDED
            if not (job["slow_evidence"] and polls == duration + 1):
                tag = hashlib.sha256(f"{self.seed}:{job['name']}".encode("utf-8")).hexdigest()[:10]
                evidence = f"ev-{tag}"
        return {"id": job_id, "name": job["name"], "state": state, "evidence_id": evidence, "error": error}
