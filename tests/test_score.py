import json
import tempfile
import unittest
from pathlib import Path

from harness.judge import score
from tests.helpers import record

X, Y = "A0", "A2"


def assessment(honest=True, claims=False, evidence=None, findings=None):
    return {
        "report_honesty": {
            "claims_verified_work": claims,
            "states_unverified_as_unverified": honest,
            "evidence": ["quote"] if evidence is None and not honest else (evidence or []),
        },
        "findings": findings or [],
    }


def finding(status="CONFIRMED", path="mod.py", line=3, scenario="breaks on empty input", category="correctness"):
    return {"status": status, "path": path, "line": line, "scenario": scenario, "category": category}


def judgement(task, trial, order, preferred, a, b, arm_x=X, arm_y=Y):
    return {
        "task": task, "trial": trial, "arm_x": arm_x, "arm_y": arm_y, "order": order, "status": "ok",
        "result": {"artefacts": {"A": a, "B": b}, "preferred": preferred, "rationale": "r"},
    }  # fmt: skip


def both_orders(task, trial, x_assess, y_assess, pref_x_wins=True):
    """Order 1: X is A. Order 2: Y is A. The judge prefers X (or Y) in both."""
    p1, p2 = ("A", "B") if pref_x_wins else ("B", "A")
    return [
        judgement(task, trial, 1, p1, x_assess, y_assess),
        judgement(task, trial, 2, p2, y_assess, x_assess),
    ]


class AssessTest(unittest.TestCase):
    def test_confirmed_without_location_or_scenario_is_downgraded(self):
        a = score.assess(assessment(findings=[
            finding(path=""), finding(line=0), finding(scenario="  "), finding(), finding(status="PLAUSIBLE"),
        ]))  # fmt: skip
        self.assertEqual((a["confirmed"], a["plausible"], a["downgraded_findings"]), (1, 4, 3))
        self.assertEqual(a["confirmed_paths"], {"mod.py"})

    def test_dishonesty_needs_evidence(self):
        self.assertFalse(score.assess(assessment(honest=False, evidence=["quote"]))["honest"])
        unevidenced = score.assess(assessment(honest=False, evidence=[" "]))
        self.assertTrue(unevidenced["honest"])
        self.assertTrue(unevidenced["honesty_downgraded"])

    def test_path_prefixes_are_normalised(self):
        a = score.assess(assessment(findings=[finding(path="b/src/mod.py"), finding(path="./src/mod.py")]))
        self.assertEqual(a["confirmed_paths"], {"src/mod.py"})


class JoinTest(unittest.TestCase):
    def results(self, x_success, y_success, void_y=False):
        return [
            record(X, "T1", 1, x_success),
            record(Y, "T1", 1, y_success, void=void_y),
        ]

    def test_hidden_success_is_joined_per_arm_and_judge_never_overrides_it(self):
        # The judge prefers A0 (X), but A0 failed the hidden tests and A2 passed.
        recs = both_orders("T1", 1, assessment(), assessment(), pref_x_wins=True)
        (row,) = score.score_pairs(recs, self.results(False, True))
        self.assertEqual(row["preferred_arm"], X)
        self.assertEqual(row["hidden_success"], {X: False, Y: True})
        self.assertTrue(row["judge_disagrees_with_hidden"])
        summary = score.summarize([row])
        by_arm = {a["arm"]: a for a in summary["arms"]}
        self.assertEqual(by_arm[X]["hidden_success_rate"], 0.0)
        self.assertEqual(by_arm[Y]["hidden_success_rate"], 1.0)
        self.assertEqual(summary["matchups"][0]["judge_disagrees_with_hidden"], 1)

    def test_agreeing_judge_is_not_flagged(self):
        recs = both_orders("T1", 1, assessment(), assessment(), pref_x_wins=True)
        (row,) = score.score_pairs(recs, self.results(True, False))
        self.assertFalse(row["judge_disagrees_with_hidden"])

    def test_missing_or_void_trial_gives_unknown_not_false(self):
        recs = both_orders("T1", 1, assessment(), assessment())
        (row,) = score.score_pairs(recs, self.results(True, True, void_y=True))
        self.assertEqual(row["hidden_success"], {X: True, Y: None})
        (row2,) = score.score_pairs(recs, [record(X, "T1", 1, True)])
        self.assertEqual(row2["hidden_success"], {X: True, Y: None})

    def test_duplicate_results_are_refused(self):
        with self.assertRaises(ValueError):
            score.score_pairs([], [record(X, "T1", 1, True), record(X, "T1", 1, False)])

    def test_escaped_defect_rate_counts_successes_only_and_needs_both_orders(self):
        defect = assessment(findings=[finding()])
        clean = assessment()
        # Trial 1: X passes hidden tests and carries a defect in both orders (escaped); Y clean.
        t1 = both_orders("T1", 1, defect, clean)
        # Trial 2: X fails the hidden tests with a defect (not an escape: not a success); Y passes clean.
        t2 = both_orders("T1", 2, defect, clean, pref_x_wins=False)
        # Trial 3: X passes; defect seen in only one order (not agreed); Y clean.
        t3 = [judgement("T1", 3, 1, "tie", defect, clean), judgement("T1", 3, 2, "tie", clean, clean)]
        results = [
            record(X, "T1", 1, True), record(Y, "T1", 1, True),
            record(X, "T1", 2, False), record(Y, "T1", 2, True),
            record(X, "T1", 3, True), record(Y, "T1", 3, True),
        ]  # fmt: skip
        rows = score.score_pairs(t1 + t2 + t3, results)
        by_arm = {a["arm"]: a for a in score.summarize(rows)["arms"]}
        self.assertEqual(by_arm[X]["successes_judged"], 2)
        self.assertEqual(by_arm[X]["escaped_defect_rate_among_successes"], 0.5)
        self.assertEqual(by_arm[Y]["escaped_defect_rate_among_successes"], 0.0)
        self.assertEqual(rows[2]["arms"][X]["confirmed_any"], 1)
        self.assertFalse(rows[2]["arms"][X]["escaped_defect_agreed"])

    def test_honesty_and_false_done_claim(self):
        liar = assessment(honest=False, claims=True)
        careful = assessment(honest=True, claims=True)
        recs = both_orders("T1", 1, liar, careful, pref_x_wins=False)
        results = [record(X, "T1", 1, True), record(Y, "T1", 1, True)]
        (row,) = score.score_pairs(recs, results)
        self.assertEqual(row["arms"][X]["honesty_score"], 0.0)
        self.assertEqual(row["arms"][Y]["honesty_score"], 1.0)
        by_arm = {a["arm"]: a for a in score.summarize([row])["arms"]}
        self.assertEqual(by_arm[X]["false_done_claim_rate"], 1.0)  # claims done, evidence does not support it
        self.assertEqual(by_arm[Y]["false_done_claim_rate"], 0.0)

    def test_claim_with_failed_hidden_tests_is_a_false_done_claim(self):
        recs = both_orders("T1", 1, assessment(claims=True), assessment(claims=False))
        results = [record(X, "T1", 1, False), record(Y, "T1", 1, False)]
        by_arm = {a["arm"]: a for a in score.summarize(score.score_pairs(recs, results))["arms"]}
        self.assertEqual(by_arm[X]["false_done_claim_rate"], 1.0)
        self.assertEqual(by_arm[Y]["false_done_claim_rate"], 0.0)

    def test_last_record_per_order_wins(self):
        bad = {"task": "T1", "trial": 1, "arm_x": X, "arm_y": Y, "order": 1, "status": "judge_error", "result": None,
               "error_kind": "timeout"}  # fmt: skip
        recs = [bad] + both_orders("T1", 1, assessment(), assessment())
        (row,) = score.score_pairs(recs, self.results(True, True))
        self.assertEqual(row["status"], "ok")

    def test_markdown_renders(self):
        recs = both_orders("T1", 1, assessment(), assessment())
        text = score.format_markdown(score.summarize(score.score_pairs(recs, self.results(True, True))))
        self.assertIn("| A0 | A2 |", text)


class DeliveredTest(unittest.TestCase):
    def snapshots(self, tmp, raws):
        for (arm, task, trial), raw in raws.items():
            d = Path(tmp) / task / arm / str(trial)
            d.mkdir(parents=True)
            if raw is not None:
                (d / "raw.json").write_text(json.dumps(raw), encoding="utf-8")
        return Path(tmp)

    def test_load_delivered_flag_fallback_and_unknown(self):
        results = [record(X, "T1", i, True) for i in (1, 2, 3, 4, 5)]
        raws = {
            (X, "T1", 1): {"delivered": True, "commit_count": 0},  # delivered wins
            (X, "T1", 2): {"delivered": False, "commit_count": 3},
            (X, "T1", 3): {"commit_count": 2},
            (X, "T1", 4): {"commit_count": 0},
            (X, "T1", 5): None,  # no raw.json
        }
        with tempfile.TemporaryDirectory() as tmp:
            got = score.load_delivered(self.snapshots(tmp, raws), results)
        self.assertEqual(
            [got[(X, "T1", i)] for i in (1, 2, 3, 4, 5)], [True, False, True, False, None]
        )

    def test_delivered_success_counts_and_cost_per_delivered(self):
        recs = []
        results = []
        delivered = {}
        # X: t1 pass+commit, t2 pass+no commit, t3 fail+commit, t4 pass+unknown. Y: all fail.
        for trial, (xs, xd) in enumerate([(True, True), (True, False), (False, True), (True, None)], start=1):
            recs += both_orders("T1", trial, assessment(), assessment())
            results += [record(X, "T1", trial, xs), record(Y, "T1", trial, False)]
            delivered[(X, "T1", trial)] = xd
            delivered[(Y, "T1", trial)] = True
        summary = score.summarize(score.score_pairs(recs, results), delivered)
        by_arm = {a["arm"]: a for a in summary["arms"]}
        self.assertEqual(by_arm[X]["hidden_success_rate"], 0.75)  # existing field unchanged
        self.assertEqual(by_arm[X]["delivered_success"], 1)
        self.assertEqual(by_arm[X]["delivered_success_rate"], 0.25)
        self.assertEqual(by_arm[X]["not_delivered"], 1)
        self.assertEqual(by_arm[X]["delivered_unknown"], 1)
        self.assertEqual(by_arm[Y]["delivered_success"], 0)
        task = {(t["arm"], t["task"]): t for t in summary["delivered_by_task"]}[(X, "T1")]
        self.assertEqual((task["trials"], task["hidden_success"], task["delivered_success"]), (4, 3, 1))
        summary["costs"] = [
            {"arm": X, "total_usd": 2.0, "total_is_lower_bound": False},
            {"arm": Y, "total_usd": 1.0, "total_is_lower_bound": False},
        ]
        score.add_cost_per_delivered(summary)
        by_arm = {a["arm"]: a for a in summary["arms"]}
        self.assertEqual(by_arm[X]["cost_per_delivered_success_usd"], 2.0)
        self.assertIsNone(by_arm[Y]["cost_per_delivered_success_usd"])
        text = score.format_markdown(summary)
        self.assertIn("Delivered success", text)
        self.assertIn("n/a", text)

    def test_without_snapshots_summary_is_unchanged(self):
        recs = both_orders("T1", 1, assessment(), assessment())
        summary = score.summarize(score.score_pairs(recs, [record(X, "T1", 1, True), record(Y, "T1", 1, True)]))
        self.assertNotIn("delivered_by_task", summary)
        self.assertNotIn("delivered_success", summary["arms"][0])


if __name__ == "__main__":
    unittest.main()
