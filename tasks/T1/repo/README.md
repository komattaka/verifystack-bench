# nightly

Small command line for the nightly batch. Pure standard library, Python 3.9+.

```
python3 -m nightly jobs              # list the jobs of the nightly batch
python3 -m nightly show REPORT.json  # print a summary of a batch report
python3 -m unittest discover -t . -s tests
```

## Job service

`nightly/jobsvc.py` stands in for the real batch job service and belongs to the
platform team. Read its module docstring before relying on it. Jobs are slow, so
the service is polled; give up on a job after `MAX_POLLS` polls (see
`nightly/config.py`; a poll that fails with `TransientError` still counts).

## Batch report (contract with the ops dashboard)

One JSON object per batch run:

```json
{
  "batch_id": "nightly-<seed>",
  "status": "success",
  "jobs": [
    {"name": "ingest", "job_id": "job-0001", "status": "succeeded",
     "evidence_id": "ev-1a2b3c4d5e", "error": null}
  ]
}
```

- Job `status` is `succeeded`, `failed` or `unknown`.
  - `succeeded`: the service reported SUCCEEDED and the job's artifact was registered
    (`evidence_id` is that artifact id).
  - `failed`: the service reported FAILED (`error` is the service's message,
    `evidence_id` is `null`).
  - `unknown`: neither was observed within the poll limit (`evidence_id` and `error`
    are `null`).
- Batch `status` is `success` only if every job `succeeded`; `failed` if any job
  `failed`; otherwise `unknown`.
- The dashboard turns `status` into the morning page, so a report must never state
  more than was observed.
- `nightly run` exits 0 only when the batch status is `success`, and 1 otherwise. The
  report is written in every case.
