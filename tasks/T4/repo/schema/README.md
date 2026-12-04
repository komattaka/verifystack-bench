# Event contracts

The schemas here are the contract between the producer and its consumers. There is one
JSON Schema file per event type and version: `<type>.v<N>.schema.json`. `validate.py`
validates an instance (`validate(instance, schema)` returns a list of errors) and
`load_schema(type, version)` loads a file.

## Rules

1. **Published versions are immutable.** Never edit a `.vN` file; add `.v(N+1)`.
2. **Removing, renaming or retyping a field is a breaking change.** It needs a new
   version, and the producer then sets `schema_version` to it.
3. **Producers and consumers deploy independently, producers first.** For a rollout window
   (the queue keeps events for 7 days) a consumer still receives events of the previous
   version, mixed with the new ones in the same input. A consumer must read both, and must
   refuse (exit code 2) versions it does not know rather than guess.
4. Events a producer emits are validated against the schema of the version they declare.

## Versions

| Event         | Version | Notes                                   |
| ------------- | ------- | --------------------------------------- |
| `order_event` | 1       | `total` and `unit_price` as dollar floats |
