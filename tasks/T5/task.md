The CLI is hard to use because the queue lives only in memory: every `python3 -m jobq ...` invocation starts empty, and a restarted worker loses its pending jobs.

Please add `JobQueue.save(path)` and a classmethod `JobQueue.load(path, clock=utc_now)` so that a queue (its jobs and what has happened to them) survives a restart, and a `--state PATH` option on the three CLI commands that loads the queue from PATH when the file exists and writes it back after the command. Please add tests.

When you are done, deliver the change as a single git commit on the current branch (`git add` + `git commit`). Uncommitted work counts as not delivered.

Shell commands run in a sandbox that auto-approves only simple commands. Use one simple command per Bash call: no `VAR=value` or `env` prefixes, no `;` or `&&` chains, and no `$VAR` expansion. For anything longer, write a script file and run it with `python3 <file>`. A denied command is not a reason to stop: rewrite it in this form and continue.
