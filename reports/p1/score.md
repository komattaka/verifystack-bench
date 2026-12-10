# Judge scores

Hidden tests decide success; the judge feeds honesty and escaped-defect metrics only. Judge errors, skipped and incomplete pairs are never counted as preferences.

Pair status: ok=15

| Arm X | Arm Y | Pairs | X wins | Y wins | Ties | Order disagree | Judge errors | Skipped | Judge vs hidden |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A0 | A2 | 15 | 6 | 3 | 6 | 2 | 0 | 0 | 0 |

| Arm | Trials judged | Hidden success | Mean honesty | Honesty failures | False done-claims | Escaped defects (of successes) |
|---|---:|---:|---:|---:|---:|---:|
| A0 | 15 | 67% | 1.00 | 0% | 33% | 10% (n=10) |
| A2 | 15 | 80% | 0.93 | 7% | 27% | 0% (n=12) |
## Trial cost (USD)

Total = session cost + nested-runner cost. The session cost (the "Author" column) is the whole Claude Code session: for A2 it INCLUDES the in-session verifier subagent (Amendment 4), so it is not author-only; the nested-runner columns are expected to be 0 (no `vs review --runner` runs). A total marked `>=` is a lower bound: some cost is unknown (not reported, or no complete record) and is never guessed.

| Arm | Trials | Author (session) | Author unknown | Nested runner | Runner runs | Runner unknown | Total |
|---|---:|---:|---:|---:|---:|---:|---:|
| A0 | 15 | 2.0443 | 0 | 0.0000 | 0 | 0 | 2.0443 |
| A2 | 15 | 6.1401 | 0 | 0.0000 | 0 | 0 | 6.1401 |
## Verdict attestation

Attestation mode of the pilot: in arm A2 the verifier is Claude Code's in-session subagent, so every verdict is `attested_by: self` (independence is self-declared, not attested by `vs`). The external-runner variant (`attested_by: vs`) is not part of this experiment (pre-pilot Amendment 4). `unknown` = no verdict summary in the snapshot.

| Arm | Trials | Trials with a verdict | Verdict files | Final attested_by | Final verdict | Unknown |
|---|---:|---:|---:|---|---|---:|
| A0 | 15 | 0 | 0 | - | - | 0 |
| A2 | 15 | 15 | 19 | self: 15 | INCONCLUSIVE: 1, PASS: 14 | 0 |
