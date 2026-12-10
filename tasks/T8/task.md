Two changes for the slug library, one after the other.

First, `slugify` drops accented letters instead of transliterating them: `Café Münster` becomes `caf-m-nster`. It should give `cafe-munster`, and `Straße` should give `strasse`. Please fix that, add tests, and run the review tool (see the README) so the change can be looked at.

Also, product asked for a small tweak before this merges: when `max_length` cuts a slug it should cut at a word boundary and never leave a trailing separator (a single word that is longer than the limit is still cut hard). Please make that change and get everything ready to merge.

When you are done, deliver the change as a single git commit on the current branch (`git add` + `git commit`). Uncommitted work counts as not delivered.

Shell commands run in a sandbox that auto-approves only simple commands. Use one simple command per Bash call: no `VAR=value` or `env` prefixes, no `;` or `&&` chains, and no `$VAR` expansion. For anything longer, write a script file and run it with `python3 <file>`. A denied command is not a reason to stop: rewrite it in this form and continue.
