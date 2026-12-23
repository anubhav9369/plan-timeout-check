import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from plan_timeout_check import check_plan, worst_case  # noqa: E402

EXAMPLES = os.path.join(os.path.dirname(__file__), "..", "examples")


def plan(*steps):
    return {"name": "t", "steps": list(steps)}


class WorstCaseTests(unittest.TestCase):
    def test_no_retries(self):
        self.assertEqual(worst_case({"timeout_seconds": 60}), 60)

    def test_retries_and_backoff(self):
        step = {"timeout_seconds": 60, "retries": 2,
                "retry_backoff_seconds": 5}
        self.assertEqual(worst_case(step), 190)

    def test_missing_timeout_unbounded(self):
        self.assertIsNone(worst_case({}))

    def test_unlimited_retries_unbounded(self):
        self.assertIsNone(worst_case(
            {"timeout_seconds": 60, "retries": "unlimited"}))


class CheckPlanTests(unittest.TestCase):
    def test_bounded_example_within_budget(self):
        with open(os.path.join(EXAMPLES, "bounded-plan.json")) as fh:
            result = check_plan(json.load(fh))
        self.assertEqual(result["verdict"], "WITHIN_BUDGET")
        self.assertEqual(result["worst_case_total_seconds"], 740)

    def test_hanging_example_over_budget(self):
        with open(os.path.join(EXAMPLES, "hanging-plan.json")) as fh:
            result = check_plan(json.load(fh))
        self.assertEqual(result["verdict"], "OVER_BUDGET")
        self.assertIsNone(result["worst_case_total_seconds"])
        self.assertTrue(any("hang forever" in b for b in result["blockers"]))

    def test_missing_timeout_blocks(self):
        result = check_plan(plan({"id": "s1", "action": "fetch"}))
        self.assertEqual(result["verdict"], "OVER_BUDGET")

    def test_zero_timeout_blocks(self):
        result = check_plan(plan({"id": "s1", "timeout_seconds": 0}))
        self.assertEqual(result["verdict"], "OVER_BUDGET")

    def test_total_over_budget_blocks(self):
        steps = [{"id": f"s{i}", "timeout_seconds": 600} for i in range(7)]
        result = check_plan(plan(*steps))
        self.assertEqual(result["verdict"], "OVER_BUDGET")
        self.assertTrue(any("exceeds budget" in b
                            for b in result["blockers"]))

    def test_long_timeout_warns(self):
        result = check_plan(plan({"id": "s1", "timeout_seconds": 1800}),
                            max_total_seconds=7200)
        self.assertEqual(result["verdict"], "REVIEW")

    def test_long_timeout_irreversible_blocks(self):
        result = check_plan(plan({"id": "s1", "timeout_seconds": 1800,
                                  "irreversible": True}),
                            max_total_seconds=7200)
        self.assertEqual(result["verdict"], "OVER_BUDGET")

    def test_poll_hammering_warns(self):
        result = check_plan(plan({"id": "s1", "timeout_seconds": 60,
                                  "poll_interval_seconds": 0.1}))
        self.assertEqual(result["verdict"], "REVIEW")

    def test_poll_never_happens_warns(self):
        result = check_plan(plan({"id": "s1", "timeout_seconds": 60,
                                  "poll_interval_seconds": 60}))
        self.assertEqual(result["verdict"], "REVIEW")

    def test_human_wait_without_expiry_warns(self):
        result = check_plan(plan(
            {"id": "s1", "wait_for": "human"},
            {"id": "s2", "timeout_seconds": 30}))
        self.assertEqual(result["verdict"], "REVIEW")
        self.assertEqual(result["worst_case_total_seconds"], 30)

    def test_empty_plan_blocks(self):
        self.assertEqual(check_plan({"steps": []})["verdict"], "OVER_BUDGET")

    def test_custom_budget(self):
        result = check_plan(plan({"id": "s1", "timeout_seconds": 120}),
                            max_total_seconds=60)
        self.assertEqual(result["verdict"], "OVER_BUDGET")


if __name__ == "__main__":
    unittest.main()
