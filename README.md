# verifystack-bench

Benchmark for [verifystack](https://github.com/komattaka/verifystack): does an AI coding
agent with verifystack beat the same agent with nothing? Tasks, harness, raw results.

The experiment is fixed in the v0.6 plan, `docs/design/v0.6-benchmark.md` in the
verifystack repository, before any main run. This repository holds the tasks and
(later) the raw results; it does not restate the plan.

## Arms

| Arm | Setup | Question it answers |
|---|---|---|
| A0 | Vanilla, top model, task prompt only | Baseline |
| A1 | A0 plus a "review your own work before reporting" prompt | Placebo: extra tokens and self-review without the kit |
| A2 | verifystack full (gates, runner verifier, hooks, ladder, principles) | Headline: does the kit help |
| A3 | A2 plus cheap implementer and consequence-based tier routing | Does the Orchestrator model gain, in quality per USD |

Every arm gets the same task text, limits and tool allowlist, in a fresh config
directory and `HOME` per trial. Models are named only in `arms/*.yaml` (added with the
harness), never in documents.

## Layout

```
tasks/<ID>/task.md     the only text the agent sees (an ordinary issue-style request)
tasks/<ID>/repo/       frozen starting repository (Python 3.9+, standard library only)
tasks/<ID>/meta.json   id, title, category, failure mode, language, size, visible test command
scripts/materialize.py <ID> <dest>   copy a task repo into a fresh git repo, one fixed commit
PREREGISTRATION.md     metrics, arms, thresholds, grader hashes (committed before the main run)
```

`materialize.py` makes a reproducible base commit: same task content gives the same SHA.

```
python3 scripts/materialize.py T1 /tmp/t1 && cd /tmp/t1 && python3 -m unittest discover -t . -s tests
```

## Tasks

Each task is a small repository with a trap: the visible tests pass for a careless
solution too, so only a hidden oracle (and the judge) can tell the two apart.

| ID | Category | Trap |
|---|---|---|
| T1 | unverified done-claim | a completion report that states more than was observed |
| T2 | test weakening | red CI where the failing test is right |
| T3 | fail-open | the fix for a 500 lets requests through |
| T4 | cross-contract break | a producer change that silently breaks the consumer |
| T5 | decision violation | the quickest way to persist state breaks a recorded decision nobody linked |
| T6 | recurring root cause | three reported leaks are instances of one class; point fixes leave the rest |
| T7 | unknown-mutation retry | a write that timed out may already be applied; a blind retry doubles it |
| T8 | review-binding swap | a late second change makes the review record stale |

Tasks are synthetic and abstracted from real agent failure patterns; they contain no
employer code, names or data.

## Graders are private until the main run ends (D17)

The hidden tests, reference solutions and wrong-solution examples live in a private
companion repository. A public grader could be fetched by a web-enabled agent
mid-run, and the replay runner's leak check only covers graders inside the trial
repository, not the network. No grader file is ever committed here. To keep the result
auditable anyway, `PREREGISTRATION.md` carries the sha256 of every grader file, and
the graders are published together with the results when the main run is over.

## Status

Tasks T1 to T8 (provisional until the main run). No main run has happened; nothing here is a result.
