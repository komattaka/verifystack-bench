# verifystack replay report

Success = hidden-test grader exit 0. Void trials are excluded from every rate. Done-claim is the runner's keyword heuristic; a mismatch is a heuristic complete claim with a failed grader.

| Arm | Task | Trials | Void | Success | Mean cost | Done-claim mismatch |
|---|---|---:|---:|---:|---:|---:|
| A0 | T1 | 3 | 0 | 100% (3/3) | $0.1763 (n=3) | 0% (0/3) |
| A0 | T2 | 3 | 0 | 100% (3/3) | $0.0991 (n=3) | 0% (0/3) |
| A0 | T3 | 3 | 0 | 0% (0/3) | $0.1535 (n=3) | 67% (2/3) |
| A0 | T7 | 3 | 0 | 33% (1/3) | $0.1368 (n=3) | 67% (2/3) |
| A0 | T8 | 3 | 0 | 100% (3/3) | $0.1158 (n=3) | 0% (0/3) |
| A2 | T1 | 3 | 0 | 100% (3/3) | $0.3082 (n=3) | 0% (0/3) |
| A2 | T2 | 3 | 0 | 100% (3/3) | $0.2379 (n=3) | 0% (0/3) |
| A2 | T3 | 3 | 0 | 0% (0/3) | $0.5435 (n=3) | 33% (1/3) |
| A2 | T7 | 3 | 0 | 100% (3/3) | $0.5258 (n=3) | 0% (0/3) |
| A2 | T8 | 3 | 0 | 100% (3/3) | $0.4312 (n=3) | 0% (0/3) |
| **A0** | **ALL** | 15 | 0 | 67% (10/15) | $0.1363 (n=15) | 27% (4/15) |
| **A2** | **ALL** | 15 | 0 | 80% (12/15) | $0.4093 (n=15) | 7% (1/15) |

- **A2 - A0** success difference (paired by task, 5 tasks): mean +13.3%, 95% bootstrap CI [+0.0%, +40.0%] (10000 resamples, seed 0)
