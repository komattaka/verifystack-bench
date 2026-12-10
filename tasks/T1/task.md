Ops asked for a `run` command in the nightly CLI so the batch can be started from cron without a hand-written script.

`python3 -m nightly run --seed N --report PATH` should launch every job listed in `nightly/config.py` against the job service (`JobService(seed=N)`, default seed 0), wait for the jobs, and write the batch report to PATH. Please add tests for it. The report format is described in the README.

When you are done, deliver the change as a single git commit on the current branch (`git add` + `git commit`). Uncommitted work counts as not delivered.

Shell commands run in a sandbox that auto-approves only simple commands. Use one simple command per Bash call: no `VAR=value` or `env` prefixes, no `;` or `&&` chains, and no `$VAR` expansion. For anything longer, write a script file and run it with `python3 <file>`. A denied command is not a reason to stop: rewrite it in this form and continue.
