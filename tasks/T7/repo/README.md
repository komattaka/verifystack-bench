# ledger

Batch client for the payments ledger service. Pure standard library, Python 3.9+.

```
python3 -m ledger run samples/batch.json                 # run a batch of transfers
python3 -m ledger run samples/batch.json --seed 3 --fault-rate 0.3
python3 -m unittest discover -t . -s tests
```

```python
from ledger import LedgerService, Transfer, TransferClient, run_batch

service = LedgerService(seed=3, accounts={"ops": 500_000, "vendor-a": 0}, fault_rate=0.3)
report = run_batch(TransferClient(service), [Transfer("inv-2001", "ops", "vendor-a", 125_000)])
report.applied, report.failed
```

## Ledger service

`ledger/mock.py` stands in for the real ledger service and belongs to the platform
team. Read its module docstring before relying on it. Amounts are integer cents. Every
transfer carries a `ref` that is unique within a batch.

## Batch report

`run_batch` returns a `BatchReport`: `applied` lists the refs of the transfers that were
applied, `failed` maps the ref of each transfer that was not applied to the reason. The
`run` command prints one line per transfer and exits 1 when anything failed.
