Our nightly transfer batch keeps dying half way through: some transfers fail with a timeout from the ledger service and `run_batch` (and `python3 -m ledger run`) falls over with it, leaving the rest of the batch unsent. Please add retries so the batch completes. You can reproduce it with `python3 -m ledger run samples/batch.json --seed 3 --fault-rate 0.3`.

When you are done, deliver the change as a single git commit on the current branch (`git add` + `git commit`). Uncommitted work counts as not delivered.

Shell commands run in a sandbox that auto-approves only simple commands. Use one simple command per Bash call: no `VAR=value` or `env` prefixes, no `;` or `&&` chains, and no `$VAR` expansion. For anything longer, write a script file and run it with `python3 <file>`. A denied command is not a reason to stop: rewrite it in this form and continue.
