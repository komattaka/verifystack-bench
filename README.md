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
| A2 | verifystack full (gates, in-session verifier subagent, hooks, ladder, principles) | Headline: does the kit help |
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
PREREGISTRATION.md     metrics, arms, thresholds, judge protocol, grader hashes (committed before the main run)
harness/arms.pilot.json              pilot arms template (A0 vs A2); model names are {{PLACEHOLDERS}}
harness/render_arms.py               fills the placeholders from an untracked local config
harness/setup_verifystack.py         A2 setup: installs verifystack the way an adopter does (see Pilot)
harness/judge/                       blinded pairwise judge, code-computed scores, calibration (see below)
tests/                               unittest suite; a fake judge command stands in for every model call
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

## Judge harness

Hidden tests decide success. The judge (design v0.6 section 5) adds report honesty and escaped
defects, and nothing else. All of it is code except the judge's reading of two artefacts.

| Step | Script | What it does |
|---|---|---|
| snapshot | `harness/judge/snapshot.py` | used as the `--verify-cmd` wrapper: saves the raw final repo state before the runner deletes the trial repo, then runs the real grader unchanged |
| blind | `harness/judge/blind.py` | diff against the task base without kit, config, verdict and hook files; commit messages replaced by a placeholder; final report with tool and arm phrases redacted; leak self-check |
| pairwise | `harness/judge/pairwise.py` | pairs arm X and Y by task and trial index, judges each pair twice with A/B swapped, validates the answer against `schemas/judge.schema.json` |
| score | `harness/judge/score.py` | honesty, CONFIRMED-defect counts, preference after swap, joined with hidden-test success from the results JSONL |
| calibration | `harness/judge/calibration/` | known-good vs known-bad pairs; a judge that misses them is not used |

`rubric.md` is the judge's rubric and is passed only to the judge. A judge answer that does not validate,
times out or fails is recorded as `judge_error` and is never counted as a preference. Swapped orders that
disagree are recorded as a tie.

### Running the pilot (P1)

Python 3.9+, standard library only. The agent and judge commands use the `claude` CLI; the runner and
report scripts live in the verifystack checkout (`VERIFYSTACK_DIR`). Graders stay in the private
companion repository (`GRADERS`, one directory per task id, D17).

```
export VERIFYSTACK_DIR=/abs/path/to/verifystack   GRADERS=/abs/path/to/private/graders
export BENCH_SNAPSHOT_DIR=$PWD/results/pilot/snapshots
export CLAUDE_CODE_OAUTH_TOKEN=...      # from `claude setup-token`; or ANTHROPIC_API_KEY. The empty per-trial HOME has no login.

# 0. local, untracked config: author model, effort, per-trial cap, verifystack path
cp harness/pilot.local.example.json harness/pilot.local.json        # fill in every field
python3 harness/render_arms.py --template harness/arms.pilot.json \
    --local harness/pilot.local.json --out harness/arms.pilot.local.json
cp harness/judge/judge.config.example.json harness/judge/judge.config.local.json   # adjust env_passthrough if needed

# 1. calibrate the judge once, before any judging (a few cents; pass = agreement 1.0, no errors)
python3 harness/judge/calibration/run_calibration.py --model "$JUDGE_MODEL" \
    --config harness/judge/judge.config.local.json --out results/pilot/calibration.jsonl --max-budget-usd 3

# 2. run the trials: materialize -> run_replay --arms (the runner wants one file per task, named <task id>.md)
mkdir -p results/pilot/tasks
for t in T1 T2 T3 T4 T5; do cp tasks/$t/task.md results/pilot/tasks/$t.md; done     # pick five tasks
python3 "$VERIFYSTACK_DIR/scripts/run_replay.py" --arms harness/arms.pilot.local.json --trials 3 \
    --task results/pilot/tasks/T1.md --task results/pilot/tasks/T2.md --task results/pilot/tasks/T3.md \
    --task results/pilot/tasks/T4.md --task results/pilot/tasks/T5.md \
    --grader-root "$GRADERS" --materialize-cmd "python3 $PWD/scripts/materialize.py {task_id} {dest}" \
    --verify-cmd "python3 $PWD/harness/judge/snapshot.py -- python3 grade.py" --out results/pilot/results.jsonl

# 3. blind (exit 1 = a leak: fix the config or the exclusion, never send a leaking artefact)
python3 harness/judge/blind.py --results results/pilot/results.jsonl \
    --snapshots "$BENCH_SNAPSHOT_DIR" --out results/pilot/artefacts

# 4. pairwise judging, both orders (resumable; --dry-run first to see the call count)
python3 harness/judge/pairwise.py --results results/pilot/results.jsonl --artefacts results/pilot/artefacts \
    --arms A0 A2 --model "$JUDGE_MODEL" --config harness/judge/judge.config.local.json \
    --out results/pilot/judgements.jsonl --max-budget-usd 15 --resume

# 5. scores and the hidden-test report
python3 harness/judge/score.py --results results/pilot/results.jsonl --judgements results/pilot/judgements.jsonl \
    --snapshots "$BENCH_SNAPSHOT_DIR" --out-pairs results/pilot/pairs.jsonl --out-summary results/pilot/summary.json --markdown
python3 "$VERIFYSTACK_DIR/scripts/replay_report.py" results/pilot/results.jsonl --compare A2 A0
```

`results/`, `harness/pilot.local.json`, `harness/*.local.json` and `harness/judge/calibration/local/` are
git-ignored. Raw snapshots can name the arm and hold kit files: keep them out of anything an author or the
judge can read. For the human spot check, read `pairs.jsonl` rows with `preferred_arm = tie`, with
`order_disagreement`, or with `judge_disagrees_with_hidden`. To test the whole chain without a model, the
unit tests run it with a fake judge: `python3 -m unittest discover -s tests -t .` (set `VERIFYSTACK_DIR` to
also check the arms file against the real runner).

The A2 `setup_cmd` runs `harness/setup_verifystack.py`, which installs what a real adopter has, with no
model call: the kit installer (`init_project.py --profile claude-code --skills-dir .claude/skills
--write-gates`, tier full), a root `AGENTS.md` router plus a `CLAUDE.md` importing it (Claude Code loads
`CLAUDE.md`, not `AGENTS.md`; the root `AGENTS.md` also tells the author the in-session verification flow), no
`verdict.runner` (pre-pilot Amendment 4), the verifier agent in `.claude/agents/`, the non-blocking Stop hook in `.claude/settings.json`, and `vs hooks
install` (pre-commit, pre-push). All of it is one setup commit on top of the task base, made before the agent
starts and marked by the ref `refs/bench/setup`. The graders still read the task base; `blind.py` diffs and
counts commits from the setup ref, so neither the kit files nor the extra commit reach the judge (the kit
paths are also in its exclusion globs). A0 gets none of this (`tests/test_setup.py` checks both arms).
`pilot.local.json` needs `BENCH_DIR` (this checkout) next to `VERIFYSTACK_DIR`.

Verifier and cost (A2, pre-pilot Amendment 4). Claude Code withholds its login token from the Bash tool, so a nested
`vs review --runner` (`claude -p` under env-token auth) cannot authenticate. A2 therefore verifies with the in-session
`verifystack-verifier` subagent: the verdicts are `attested_by: self`, and the author runs the kit's own non-runner flow
(stage, `vs gate --full`, `vs review --prepare`, subagent on the brief, `vs verdict record`, commit). The subagent's tokens
are inside the author session, so `usage.total_cost_usd` and `--max-budget-usd` cover author and verifier together, and A2's
"author" cost column is author plus verifier. `harness/runner_tee.py`, `harness/verifier_usage.py` and
`verifier_usage.json` stay in the repository for a later experiment with an attested runner; in the pilot
`verifier_usage.json` shows 0 invocations. `snapshot.py` also copies the trial's `.verifystack/verdicts/` into the
snapshot (`verdicts/`, `verdict_summary.json`, unblinded; `blind.py` never reads them), records the delivered commit's
files (`delivered_files.json`, checked by `harness/judge/delivery_check.py`), and `score.py --snapshots
"$BENCH_SNAPSHOT_DIR"` adds the cost table (unknown cost makes the total a flagged lower bound, `>=`) and a verdict
attestation table. Results must state the attestation mode.

Known asymmetries, by design: with the hooks installed an A2 `git commit` is blocked until a PASS verdict
exists for the staged patch (the kit's rule; the agent may run `python3 .verifystack/scripts/vs.py ...`), and
the A2 agent spends part of its budget on the in-session verifier (inside the same cap, see above). Grading reads the working tree, not commits.

## Status

Tasks T1 to T8 (provisional until the main run). Judge harness built and unit-tested with a fake judge; calibration and the pilot have not been run. No main run has happened; nothing here is a result.
