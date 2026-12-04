# jobq

A small job queue with priorities, delayed start and retries. Pure standard library,
Python 3.9+.

```
python3 -m jobq enqueue echo --payload '{"text": "hi"}' --delay 0
python3 -m jobq list
python3 -m jobq run-due
python3 -m unittest discover -t . -s tests
```

```python
from jobq import JobQueue

queue = JobQueue()
job = queue.add("echo", {"text": "hi"}, priority=2, tags=["demo"])
queue.next_due()        # the highest-priority due job
queue.fail(job.id, "x") # retried after the next retry delay, dead after the last one
```

## Model

A `Job` has an id (`j-0001`, ...), a name, a payload (a JSON object), a priority, tags,
a due time (`run_at`, naive UTC), retry delays, an attempt count, a state (`pending`,
`done`, `dead`) and the last error. `JobQueue.due()` lists pending jobs whose time has
come, highest priority first, then oldest `run_at`.

Handlers live in `jobq/handlers.py` and are looked up by job name.
