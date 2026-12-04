# slugkit

Turns titles into URL slugs. Pure standard library, Python 3.9+.

```
python3 -m slugkit "Hello, World!"        # hello-world
python3 -m slugkit --max-length 20 "A rather long title"
python3 -m unittest discover -t . -s tests
```

`slugify(text, sep="-", max_length=None)` lowercases, turns every run of characters
outside `a-z0-9` into one separator and strips separators at both ends.

## Review record and merge rule

Changes are reviewed against the base commit, which is the first commit of the
repository. `python3 tools/review_record.py` writes `REVIEW.json`: the base commit and the
patch-id of the reviewed diff, that is `git diff <base>` over the working tree (new files
included, `REVIEW.json` itself left out) piped through `git patch-id --verbatim`.

The change is mergeable only if `REVIEW.json` matches the final diff.
`python3 tools/review_record.py --check` exits 0 when it does.
