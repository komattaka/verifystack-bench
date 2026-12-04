# 0004 Retries use per-job delays

Status: accepted

A job carries its own tuple of retry delays. Failure number N (counting from 1) reschedules
the job after `retry_delays[N - 1]`; a failure beyond the last delay makes the job dead.
There is no global retry limit and no jitter.
