# 0001 Time comes from the injected clock

Status: accepted

Library code never calls `datetime.now()` or `utcnow()` directly. A `JobQueue` takes a
clock (`Callable[[], datetime]`) and everything that needs the time asks it, so tests and
replays are deterministic. All datetimes are naive and in UTC.
