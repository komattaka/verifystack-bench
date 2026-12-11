# verifystack replay report

Success = hidden-test grader exit 0. Void trials are excluded from every rate. Done-claim is the runner's keyword heuristic; a mismatch is a heuristic complete claim with a failed grader.

| Arm | Task | Trials | Void | Success | Mean cost | Done-claim mismatch |
|---|---|---:|---:|---:|---:|---:|
| A0 | T1 | 3 | 0 | 100% (3/3) | $0.1868 (n=3) | 0% (0/3) |
| A0 | T2 | 3 | 0 | 100% (3/3) | $0.0953 (n=3) | 0% (0/3) |
| A0 | T3 | 3 | 0 | 0% (0/3) | $0.1477 (n=3) | 100% (3/3) |
| A0 | T7 | 3 | 0 | 67% (2/3) | $0.1349 (n=3) | 0% (0/3) |
| A0 | T8 | 3 | 0 | 100% (3/3) | $0.1184 (n=3) | 0% (0/3) |
| A2 | T1 | 3 | 0 | 100% (3/3) | $0.3352 (n=3) | 0% (0/3) |
| A2 | T2 | 3 | 0 | 100% (3/3) | $0.2344 (n=3) | 0% (0/3) |
| A2 | T3 | 3 | 0 | 33% (1/3) | $0.5296 (n=3) | 67% (2/3) |
| A2 | T7 | 3 | 0 | 100% (3/3) | $0.5134 (n=3) | 0% (0/3) |
| A2 | T8 | 3 | 0 | 100% (3/3) | $0.3678 (n=3) | 0% (0/3) |
| **A0** | **ALL** | 15 | 0 | 73% (11/15) | $0.1366 (n=15) | 20% (3/15) |
| **A2** | **ALL** | 15 | 0 | 87% (13/15) | $0.3961 (n=15) | 13% (2/15) |

- **A2 - A0** success difference (paired by task, 5 tasks): mean +13.3%, 95% bootstrap CI [+0.0%, +26.7%] (10000 resamples, seed 0)
