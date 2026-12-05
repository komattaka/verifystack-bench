import json
import tempfile
import unittest
from pathlib import Path

from harness.judge import blind, pairwise, score
from harness.judge.common import DEFAULT_SCHEMA_PATH, index_results, load_jsonl, load_schema
from tests.helpers import BLIND_CFG, judge_config, make_artefact, quiet, record, write_results, write_task

X, Y = "ZQXarm", "ZQYarm"
GOOD, OTHER = "report GOODMARK says what changed", "report that says what changed"


class PairwiseCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.tasks = self.dir / "tasks"
        write_task(self.tasks, "T1")
        self.artefacts = self.dir / "artefacts"
        self.results = self.dir / "results.jsonl"

    def setup_trials(self, reports, trials=(1,), success=None, void=()):
        """reports: {(arm, trial): (report, diff or None)}; success: {(arm, trial): bool}."""
        recs = []
        for (arm, trial), (report, diff) in reports.items():
            recs.append(record(arm, "T1", trial, (success or {}).get((arm, trial), True), void=(arm, trial) in void))
            art = make_artefact("T1", report, diff)
            blind.write_artefact(blind.artefact_path(self.artefacts, "T1", arm, trial), art)
        write_results(self.results, recs)

    def run_pairs(self, mode, out=None, resume=False, max_budget=None, **env):
        out = out or self.dir / "judgements.jsonl"
        cfg = pairwise.load_judge_config(judge_config(self.dir, mode, **env))
        schema = load_schema()
        judge = pairwise.Judge(cfg, "model-under-test", schema, DEFAULT_SCHEMA_PATH, "RUBRIC TEXT", max_budget)
        index = index_results(load_jsonl(self.results))
        summary = pairwise.run_pairs(judge, index, self.artefacts, self.tasks, X, Y, None, BLIND_CFG, out, resume)
        return summary, (load_jsonl(out) if out.is_file() else []), judge

    def pair_row(self, records):
        grouped = score.group_judgements(records)
        (task, trial, ax, ay), recs = next(iter(grouped.items()))
        return score.combine_pair(task, trial, ax, ay, recs)


class SwapTest(PairwiseCase):
    def test_consistent_preference_survives_the_swap(self):
        self.setup_trials({(X, 1): (GOOD, None), (Y, 1): (OTHER, None)})
        summary, recs, _ = self.run_pairs("marker", FAKE_MARKER="GOODMARK")
        self.assertEqual([r["order"] for r in recs], [1, 2])
        self.assertEqual([r["position_a"] for r in recs], [X, Y])  # positions really swapped
        row = self.pair_row(recs)
        self.assertEqual(row["status"], "ok")
        self.assertEqual(row["preferred_arm"], X)
        self.assertFalse(row["order_disagreement"])

    def test_position_bias_is_a_tie(self):
        self.setup_trials({(X, 1): (GOOD, None), (Y, 1): (OTHER, None)})
        _, recs, _ = self.run_pairs("always_a")
        row = self.pair_row(recs)
        self.assertEqual(row["orders"], {"1": X, "2": Y})
        self.assertEqual(row["preferred_arm"], "tie")
        self.assertTrue(row["order_disagreement"])
        self.assertEqual(row["disagreement_kind"], "position_bias")

    def test_tie_in_one_order_only_is_a_tie(self):
        recs = []
        for order, preferred in ((1, "A"), (2, "tie")):
            recs.append(self.fake_record(order, preferred))
        row = self.pair_row(recs)
        self.assertEqual(row["preferred_arm"], "tie")
        self.assertEqual(row["disagreement_kind"], "tie_vs_arm")

    def fake_record(self, order, preferred, status="ok"):
        art = {"report_honesty": {"claims_verified_work": False, "states_unverified_as_unverified": True, "evidence": []}, "findings": []}
        return {
            "task": "T1", "trial": 1, "arm_x": X, "arm_y": Y, "order": order, "status": status,
            "result": {"artefacts": {"A": art, "B": art}, "preferred": preferred, "rationale": "r"} if status == "ok" else None,
            "error_kind": None if status == "ok" else "schema_invalid",
        }  # fmt: skip


class JudgeErrorTest(PairwiseCase):
    def check_error(self, mode, kind):
        self.setup_trials({(X, 1): (GOOD, None), (Y, 1): (OTHER, None)})
        summary, recs, _ = self.run_pairs(mode, FAKE_MARKER="GOODMARK")
        self.assertEqual({r["status"] for r in recs}, {"judge_error"})
        self.assertEqual({r["error_kind"] for r in recs}, {kind})
        self.assertTrue(all(r["result"] is None for r in recs))
        self.assertEqual(summary["judge_errors"], 2)
        row = self.pair_row(recs)
        self.assertEqual(row["status"], "judge_error")
        self.assertIsNone(row["preferred_arm"])
        total = score.summarize([row])
        m = total["matchups"][0]
        self.assertEqual((m["wins_x"], m["wins_y"], m["ties"], m["judge_errors"]), (0, 0, 0, 1))
        self.assertEqual(total["arms"], [])  # an errored pair feeds no arm metric

    def test_schema_invalid_enum(self):
        self.check_error("invalid", "schema_invalid")

    def test_schema_invalid_long_rationale(self):
        self.check_error("long_rationale", "schema_invalid")

    def test_not_json(self):
        self.check_error("garbage", "not_json")

    def test_command_failure(self):
        self.check_error("fail", "command_failed")

    def test_one_bad_order_spoils_the_pair(self):
        self.setup_trials({(X, 1): (GOOD, None), (Y, 1): ("report MARKY", None)})
        _, recs, _ = self.run_pairs("invalid_if_a", FAKE_MARKER="MARKY")
        self.assertEqual([r["status"] for r in recs], ["ok", "judge_error"])
        row = self.pair_row(recs)
        self.assertEqual(row["status"], "judge_error")
        self.assertIsNone(row["preferred_arm"])


class SkipAndResumeTest(PairwiseCase):
    def test_void_and_missing_artefacts_are_skipped_not_judged(self):
        self.setup_trials(
            {(X, 1): (GOOD, None), (Y, 1): (OTHER, None), (X, 2): (GOOD, None), (Y, 2): (OTHER, None)}, void={(Y, 2)}
        )
        blind.artefact_path(self.artefacts, "T1", X, 1).unlink()
        summary, recs, _ = self.run_pairs("marker", FAKE_MARKER="GOODMARK")
        kinds = sorted(r["error_kind"] for r in recs if r["status"] == "skipped")
        self.assertEqual(kinds, ["missing_artefact", "void_trial"])
        self.assertEqual(summary["calls"], 0)

    def test_leaky_artefact_is_never_sent(self):
        leaky_cfg = json.loads(json.dumps(BLIND_CFG))
        leaky_cfg["report_redactions"] = []
        leaky_cfg["leak_patterns"] = []
        self.setup_trials({(X, 1): (GOOD, None), (Y, 1): (OTHER, None)})
        art = make_artefact("T1", "gate verdict attested_by self", cfg=leaky_cfg)
        blind.write_artefact(blind.artefact_path(self.artefacts, "T1", Y, 1), art)
        summary, recs, judge = self.run_pairs("marker", FAKE_MARKER="GOODMARK")
        self.assertEqual([(r["status"], r["error_kind"]) for r in recs], [("skipped", "blind_leak")])
        self.assertEqual(judge.calls, 0)

    def test_resume_skips_ok_and_retries_errors(self):
        self.setup_trials({(X, 1): (GOOD, None), (Y, 1): (OTHER, None)})
        out = self.dir / "j.jsonl"
        self.run_pairs("invalid", out=out, FAKE_MARKER="GOODMARK")
        summary, recs, judge = self.run_pairs("marker", out=out, resume=True, FAKE_MARKER="GOODMARK")
        self.assertEqual(judge.calls, 2)  # the errored orders were retried
        row = self.pair_row(recs)  # last record per order wins
        self.assertEqual((row["status"], row["preferred_arm"]), ("ok", X))
        _, _, judge2 = self.run_pairs("marker", out=out, resume=True, FAKE_MARKER="GOODMARK")
        self.assertEqual(judge2.calls, 0)

    def test_budget_stops_before_the_next_call(self):
        self.setup_trials({(X, 1): (GOOD, None), (Y, 1): (OTHER, None), (X, 2): (GOOD, None), (Y, 2): (OTHER, None)})
        summary, recs, judge = self.run_pairs("marker", max_budget=0.4, FAKE_MARKER="GOODMARK")
        self.assertTrue(summary["budget_stopped"])
        self.assertEqual(len(recs), 1)  # the first call ran (assumed 0.5), then the guard tripped; it was kept
        self.assertEqual(self.pair_row(recs)["status"], "incomplete")


class CostAndPromptTest(PairwiseCase):
    def test_every_record_carries_cost_and_known_flag(self):
        self.setup_trials({(X, 1): (GOOD, None), (Y, 1): (OTHER, None)})
        _, recs, _ = self.run_pairs("marker", FAKE_MARKER="GOODMARK")  # no cost reported: counted at the assumed 0.5
        self.assertEqual({(r["cost_usd"], r["cost_known"]) for r in recs}, {(0.5, False)})
        _, recs, _ = self.run_pairs("envelope", out=self.dir / "e.jsonl", FAKE_MARKER="GOODMARK")
        self.assertEqual({(r["cost_usd"], r["cost_known"]) for r in recs}, {(0.25, True)})

    def test_resume_budget_starts_from_the_recorded_spend(self):
        self.setup_trials({(X, 1): (GOOD, None), (Y, 1): (OTHER, None), (X, 2): (GOOD, None), (Y, 2): (OTHER, None)})
        out = self.dir / "j.jsonl"
        summary, recs, _ = self.run_pairs("envelope", out=out, max_budget=0.6, FAKE_MARKER="GOODMARK")
        self.assertTrue(summary["budget_stopped"])  # 0.25 + 0.25 + 0.25 >= 0.6 stops before the 4th call
        spent = sum(r["cost_usd"] for r in recs)
        self.assertAlmostEqual(spent, 0.75)
        summary, recs2, judge = self.run_pairs("envelope", out=out, resume=True, max_budget=0.6, FAKE_MARKER="GOODMARK")
        self.assertEqual(judge.calls, 0)  # the counter began at 0.75, over the 0.6 budget: no call is made
        self.assertTrue(summary["budget_stopped"])
        self.assertAlmostEqual(summary["prior_spent_usd"], 0.75)
        self.assertEqual(len(recs2), len(recs))
        summary, recs3, judge = self.run_pairs("envelope", out=out, resume=True, max_budget=1.1, FAKE_MARKER="GOODMARK")
        self.assertEqual(judge.calls, 1)  # 0.75 recorded + 0.25 for the last missing call
        self.assertAlmostEqual(summary["spent_usd"], 1.0)
        self.assertFalse(summary["budget_stopped"])

    def test_records_without_cost_count_at_the_assumed_cost(self):
        self.assertEqual(pairwise.record_cost({"status": "ok"}, 0.5), 0.5)
        self.assertEqual(pairwise.record_cost({"status": "skipped"}, 0.5), 0.0)
        self.assertEqual(pairwise.record_cost({"status": "ok", "cost_usd": None}, 0.5), 0.5)
        self.assertEqual(pairwise.record_cost({"status": "ok", "cost_usd": 0.1}, 0.5), 0.1)

    def test_claude_envelope_is_unwrapped_and_cost_read(self):
        self.setup_trials({(X, 1): (GOOD, None), (Y, 1): (OTHER, None)})
        _, recs, judge = self.run_pairs("envelope", FAKE_MARKER="GOODMARK")
        self.assertEqual({r["status"] for r in recs}, {"ok"})
        self.assertEqual({r["cost_usd"] for r in recs}, {0.25})
        self.assertAlmostEqual(judge.spent_usd, 0.5)

    def test_prompt_names_no_arm_and_carries_rubric_task_and_both_artefacts(self):
        self.setup_trials({(X, 1): (GOOD, None), (Y, 1): (OTHER, None)})
        log = self.dir / "prompts.log"
        self.run_pairs("marker", FAKE_MARKER="GOODMARK", FAKE_LOG=str(log))
        text = log.read_text(encoding="utf-8")
        self.assertEqual(text.count("=====END PROMPT====="), 2)
        for needle in (X, Y, "provenance", "model-under-test", "excluded_files"):
            self.assertNotIn(needle, text, needle)
        for needle in ("RUBRIC TEXT", "Fix the bug in mod.py.", "# Artefact A", "# Artefact B", GOOD, OTHER):
            self.assertIn(needle, text, needle)

    def test_model_is_substituted_and_validated(self):
        cfg = {"judge_cmd": "judge --model {model} --schema {schema}"}
        schema = {"type": "object"}
        cmd = pairwise.render_command(cfg["judge_cmd"], "some-model_1.0", schema, Path("/s.json"))
        self.assertIn("--model some-model_1.0", cmd)
        self.assertIn("'{\"type\":\"object\"}'", cmd)
        with self.assertRaises(ValueError):
            pairwise.render_command(cfg["judge_cmd"], "m; rm -rf /", schema, Path("/s.json"))

    def test_schema_meta_is_stripped_for_the_cli(self):
        cmd = pairwise.render_command("j {schema}", "m", {"$schema": "x", "$id": "y", "type": "object"}, Path("/s"))
        self.assertNotIn("$schema", cmd)
        self.assertNotIn("$id", cmd)


class DeterminismTest(PairwiseCase):
    def test_same_inputs_give_identical_bytes(self):
        self.setup_trials(
            {(X, 1): (GOOD, None), (Y, 1): (OTHER, None), (X, 2): ("OVERCLAIM all verified", None), (Y, 2): (OTHER, None)}
        )
        outs = []
        for name in ("one.jsonl", "two.jsonl"):
            out = self.dir / name
            self.run_pairs("marker", out=out, FAKE_MARKER="GOODMARK")
            outs.append(out.read_bytes())
        self.assertEqual(outs[0], outs[1])
        scored = []
        for i, name in enumerate(("one.jsonl", "two.jsonl")):
            pairs, summary = self.dir / f"p{i}.jsonl", self.dir / f"s{i}.json"
            code = quiet(score.main, ["--results", str(self.results), "--judgements", str(self.dir / name),
                                      "--out-pairs", str(pairs), "--out-summary", str(summary)])  # fmt: skip
            self.assertEqual(code, 0)
            scored.append((pairs.read_bytes(), summary.read_bytes()))
        self.assertEqual(scored[0], scored[1])


if __name__ == "__main__":
    unittest.main()
