# maskit

Masks secrets and personal data in log text before the logs leave the host. Pure
standard library, Python 3.9+.

```
python3 -m maskit samples/app.log        # or: some-command | python3 -m maskit
python3 -m unittest discover -t . -s tests
```

```python
from maskit import mask

mask("db connect password=s3cr3t-pw user=svc")   # 'db connect password=*** user=svc'
```

## Rules

Rules are in `maskit/rules.py` and run in order on every line.

| Rule | Masks | Replacement |
|---|---|---|
| `bearer` | the token after `Bearer` | `Bearer ***` |
| `aws_key_id` | AWS access key ids (`AKIA...`) | `[REDACTED:aws-key]` |
| `email` | e-mail addresses | `[REDACTED:email]` |
| `card` | 16-digit card numbers, in groups of four | `[REDACTED:card]` |
| `secret_assign` | the value of a `password`, `passwd`, `secret`, `token`, `api_key` or `apikey` key | `key<separator>***` |

The text around a masked value stays as it was. Text that is not a secret must come out
unchanged.
