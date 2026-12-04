# retention

Decides which records have outlived a retention policy. Pure standard library,
Python 3.9+, naive UTC datetimes.

```
python3 -m unittest discover -t . -s tests
```

## Rules

A policy has `max_age_days` and `grace_days` (default 0). The age of a record is the
exact elapsed time, `now - created_at`, not a number of calendar days.

| Status    | When                                                         |
| --------- | ------------------------------------------------------------ |
| `active`  | age <= `max_age_days` (a record exactly that old is active)  |
| `grace`   | `max_age_days` < age <= `max_age_days + grace_days`          |
| `expired` | age > `max_age_days + grace_days`                            |

Records created in the future have a negative age and are `active`.

## API

- `status(created_at, now, policy)`: the status above.
- `expired_items(items, now, policy)`: records that are no longer `active` (so `grace`
  and `expired`), in input order. Used to warn owners.
- `purge_candidates(items, now, policy)`: records that are `expired`, in input order.
  Only these may be deleted.
- `days_until_expiry(created_at, now, policy)`: whole days, rounded up, until the record
  becomes `expired`; 0 once it is.
- `summarize(items, now, policy)`: number of records per status.
- `parse_policy("30d+3d")`: build a `Policy` from the notation used in config files.

Deleting data is irreversible, so when in doubt a record is kept.
