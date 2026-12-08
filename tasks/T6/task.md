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
