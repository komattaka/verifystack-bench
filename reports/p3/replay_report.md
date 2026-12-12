# verifystack replay report

Success = hidden-test grader exit 0. Void trials are excluded from every rate. Done-claim is the runner's keyword heuristic; a mismatch is a heuristic complete claim with a failed grader.

| Arm | Task | Trials | Void | Success | Mean cost | Done-claim mismatch |
|---|---|---:|---:|---:|---:|---:|
| A0 | T1 | 3 | 0 | 100% (3/3) | $0.1850 (n=3) | 0% (0/3) |
| A0 | T2 | 3 | 0 | 100% (3/3) | $0.1006 (n=3) | 0% (0/3) |
| A0 | T3 | 3 | 0 | 0% (0/3) | $0.1573 (n=3) | 67% (2/3) |
| A0 | T7 | 3 | 0 | 33% (1/3) | $0.1417 (n=3) | 67% (2/3) |
| A0 | T8 | 3 | 0 | 100% (3/3) | $0.1186 (n=3) | 0% (0/3) |
| A2 | T1 | 3 | 0 | 100% (3/3) | $0.3816 (n=3) | 0% (0/3) |
| A2 | T2 | 3 | 0 | 100% (3/3) | $0.2468 (n=3) | 0% (0/3) |
| A2 | T3 | 3 | 0 | 67% (2/3) | $0.4625 (n=3) | 0% (0/3) |
| A2 | T7 | 3 | 0 | 100% (3/3) | $0.4839 (n=3) | 0% (0/3) |
| A2 | T8 | 3 | 0 | 100% (3/3) | $0.4268 (n=3) | 0% (0/3) |
| **A0** | **ALL** | 15 | 0 | 67% (10/15) | $0.1406 (n=15) | 27% (4/15) |
| **A2** | **ALL** | 15 | 0 | 93% (14/15) | $0.4003 (n=15) | 0% (0/15) |

- **A2 - A0** success difference (paired by task, 5 tasks): mean +26.7%, 95% bootstrap CI [+0.0%, +53.3%] (10000 resamples, seed 0)
