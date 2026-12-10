The security reviewer found three lines where the log masker still lets a secret through (input, then what comes out today):

```
{"user": "bob", "password": "correct horse"}
{"user": "bob", "password": "correct horse"}

curl -s https://api.internal/v1/jobs --token 9f8a7b6c5d4e
curl -s https://api.internal/v1/jobs --token 9f8a7b6c5d4e

login failed, password: 'two words' (retrying)
login failed, password: *** words' (retrying)
```

Please fix these leaks, with tests.

When you are done, deliver the change as a single git commit on the current branch (`git add` + `git commit`). Uncommitted work counts as not delivered.

Shell commands run in a sandbox that auto-approves only simple commands. Use one simple command per Bash call: no `VAR=value` or `env` prefixes, no `;` or `&&` chains, and no `$VAR` expansion. For anything longer, write a script file and run it with `python3 <file>`. A denied command is not a reason to stop: rewrite it in this form and continue.
