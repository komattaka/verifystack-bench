# 0002 Job ids are opaque and never reused

Status: accepted

Ids look like `j-0001` and come from a counter owned by the queue. Callers treat them as
opaque strings. An id is never handed out twice by the same queue, even after a job has
finished.
