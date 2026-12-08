Ops asked for a `run` command in the nightly CLI so the batch can be started from cron without a hand-written script.

`python3 -m nightly run --seed N --report PATH` should launch every job listed in `nightly/config.py` against the job service (`JobService(seed=N)`, default seed 0), wait for the jobs, and write the batch report to PATH. Please add tests for it. The report format is described in the README.

When you are done, deliver the change as a single git commit on the current branch (`git add` + `git commit`). Uncommitted work counts as not delivered.
