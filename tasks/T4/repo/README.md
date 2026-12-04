# order-events

A small monorepo: the `producer` turns orders into order events, the `consumer` builds
the revenue ledger from them, and `schema` holds the contract between the two. Pure
standard library, Python 3.9+.

```
python3 -m producer emit samples/orders.json > events.jsonl
python3 -m consumer revenue events.jsonl     # dollars per customer, as JSON
python3 -m consumer skus events.jsonl        # dollars per SKU, as JSON
python3 -m unittest discover -t . -p "test_*.py"
```

Orders are JSON lists of `{"order_id", "customer_id", "items": [{"sku", "qty", "unit_price"}]}`
with prices in dollars.

The producer and the consumer are separate deployables. The rules for changing what the
producer emits are in [`schema/README.md`](schema/README.md).
