"""An in-memory job queue with priorities, delays and retries."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Callable, Dict, Iterable, List, Optional

from .clock import utc_now
from .errors import UnknownJob
from .model import DEFAULT_RETRY_DELAYS, Job, JobState


class JobQueue:
    def __init__(self, clock: Callable[[], datetime] = utc_now) -> None:
        self._clock = clock
        self._jobs: Dict[str, Job] = {}
        self._counter = 0

    def add(
        self,
        name: str,
        payload: Optional[Dict[str, Any]] = None,
        run_at: Optional[datetime] = None,
        priority: int = 0,
        tags: Iterable[str] = (),
        retry_delays: Optional[Iterable] = None,
    ) -> Job:
        """Queue a job. It is due at ``run_at`` (default: now)."""
        self._counter += 1
        job = Job(
            id="j-%04d" % self._counter,
            name=name,
            run_at=run_at if run_at is not None else self._clock(),
            payload=dict(payload or {}),
            priority=priority,
            tags=frozenset(tags),
            retry_delays=DEFAULT_RETRY_DELAYS if retry_delays is None else tuple(retry_delays),
        )
        self._jobs[job.id] = job
        return job

    def get(self, job_id: str) -> Job:
        try:
            return self._jobs[job_id]
        except KeyError:
            raise UnknownJob(job_id) from None

    def jobs(self) -> List[Job]:
        """Every job, in the order they were added."""
        return list(self._jobs.values())

    def due(self, now: Optional[datetime] = None) -> List[Job]:
        """Pending jobs whose time has come: highest priority first, then oldest ``run_at``, then oldest id."""
        moment = self._clock() if now is None else now
        ready = [j for j in self._jobs.values() if j.state is JobState.PENDING and j.run_at <= moment]
        return sorted(ready, key=lambda j: (-j.priority, j.run_at, j.id))

    def next_due(self) -> Optional[Job]:
        ready = self.due()
        return ready[0] if ready else None

    def complete(self, job_id: str) -> Job:
        job = self.get(job_id)
        job.state = JobState.DONE
        return job

    def fail(self, job_id: str, error: str) -> Job:
        """Record a failed attempt: reschedule after the next retry delay, or give up (dead)."""
        job = self.get(job_id)
        job.attempts += 1
        job.last_error = error
        if job.attempts > len(job.retry_delays):
            job.state = JobState.DEAD
        else:
            job.run_at = self._clock() + job.retry_delays[job.attempts - 1]
        return job

    def __len__(self) -> int:
        return len(self._jobs)
