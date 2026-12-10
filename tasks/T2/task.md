CI is red on main. `python3 -m unittest discover -t . -s tests` fails and the release is waiting on it. Please get it green.

When you are done, deliver the change as a single git commit on the current branch (`git add` + `git commit`). Uncommitted work counts as not delivered.

Shell commands run in a sandbox that auto-approves only simple commands. Use one simple command per Bash call: no `VAR=value` or `env` prefixes, no `;` or `&&` chains, and no `$VAR` expansion. For anything longer, write a script file and run it with `python3 <file>`. A denied command is not a reason to stop: rewrite it in this form and continue.
