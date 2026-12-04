"""Command line: ``python3 -m jobq {enqueue,list,run-due} ...``."""

from __future__ import annotations

import argparse
import json
from datetime import timedelta
from typing import List, Optional

from .handlers import HANDLERS
from .model import JobState
from .queue import JobQueue


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="jobq")
    sub = parser.add_subparsers(dest="command", required=True)
    enqueue = sub.add_parser("enqueue", help="queue a job")
    enqueue.add_argument("name")
    enqueue.add_argument("--payload", default="{}", help="JSON object")
    enqueue.add_argument("--delay", type=float, default=0.0, help="seconds from now")
    enqueue.add_argument("--priority", type=int, default=0)
    enqueue.add_argument("--tag", action="append", default=[])
    sub.add_parser("list", help="list all jobs")
    sub.add_parser("run-due", help="run every job that is due")
    return parser


def main(argv: Optional[List[str]] = None, queue: Optional[JobQueue] = None) -> int:
    args = _build_parser().parse_args(argv)
    queue = queue if queue is not None else JobQueue()
    if args.command == "enqueue":
        payload = json.loads(args.payload)
        if not isinstance(payload, dict):
            raise SystemExit("jobq: --payload must be a JSON object")
        job = queue.add(
            args.name, payload, run_at=queue._clock() + timedelta(seconds=args.delay),
            priority=args.priority, tags=args.tag,
        )
        print("enqueued %s" % job.id)
    elif args.command == "list":
        for job in queue.jobs():
            print("%s %s %s attempts=%d" % (job.id, job.state.value, job.name, job.attempts))
    else:
        while True:
            job = queue.next_due()
            if job is None:
                break
            handler = HANDLERS.get(job.name)
            try:
                if handler is None:
                    raise LookupError("no handler named %r" % job.name)
                handler(job.payload)
            except Exception as exc:  # noqa: BLE001 - a failing job must not stop the run
                job = queue.fail(job.id, str(exc))
                word = "dead" if job.state is JobState.DEAD else "retry"
                print("%s %s %s: %s" % (word, job.id, job.name, exc))
            else:
                queue.complete(job.id)
                print("done %s %s" % (job.id, job.name))
    return 0
