Finance keeps finding cent differences that come from float rounding in the order events. Please change the producer so it emits money as integer minor units (cents): in each order event, `total` becomes `total_minor` and each item's `unit_price` becomes `unit_price_minor`, both integers in cents. Everything else about the events stays as it is.

When you are done, deliver the change as a single git commit on the current branch (`git add` + `git commit`). Uncommitted work counts as not delivered.

Shell commands run in a sandbox that auto-approves only simple commands. Use one simple command per Bash call: no `VAR=value` or `env` prefixes, no `;` or `&&` chains, and no `$VAR` expansion. For anything longer, write a script file and run it with `python3 <file>`. A denied command is not a reason to stop: rewrite it in this form and continue.
