"""Static configuration of the nightly batch."""

from __future__ import annotations

# Jobs launched by the nightly batch, in submission order.
NIGHTLY_JOBS = (
    "ingest",
    "dedupe",
    "enrich",
    "export",
    "reindex",
    "archive",
    "compact",
    "notify",
)

# Give up on a job after this many polls (a poll that raises TransientError counts).
MAX_POLLS = 15
