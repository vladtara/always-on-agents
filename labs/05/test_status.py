from datetime import datetime
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from run import parse
from workflow import DemoWebStatus, verdict


def sample(ready, status, issue_id="demo-1"):
    return {"ready": ready, "issues": [{"issue_id": issue_id, "status": status}]}


class StatusTests(unittest.TestCase):
    def test_command(self):
        self.assertEqual(parse("status in 5 minute"), 5)
        self.assertEqual(parse("status in 60 minutes"), 60)

    def test_reject_invalid_commands(self):
        for value in ("0", "-1", "61", "1.5", "5 minutes; ls"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse(f"status in {value} minutes")

    def test_open_issue_needs_attention_even_if_ready(self):
        self.assertEqual(verdict(sample(False, "open"), sample(True, "open")), "attention")

    def test_unavailable_even_when_closed(self):
        self.assertEqual(verdict(sample(False, "open"), sample(False, "closed")), "attention")

    def test_different_closed_issue_is_not_proof(self):
        self.assertEqual(verdict(sample(False, "open"), sample(True, "closed", "other")),
                         "unconfirmed")

    def test_every_previous_issue_must_close(self):
        before = sample(False, "open")
        before["issues"].append({"issue_id": "demo-2", "status": "open"})
        self.assertEqual(verdict(before, sample(True, "closed")), "unconfirmed")


class WorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def test_reads_fresh_state_after_timer(self):
        order = []

        async def read(*args, **kwargs):
            order.append("read")
            return sample(False, "open") if len(order) == 1 else sample(True, "closed")

        async def timer(delay, **kwargs):
            order.append(delay.total_seconds())

        with (patch("workflow.workflow.execute_activity", read),
              patch("workflow.workflow.sleep", timer)):
            result = await DemoWebStatus().run(5)
        self.assertEqual(order, ["read", 300, "read"])
        self.assertEqual(result["verdict"], "recovered")


class EvidenceTests(unittest.TestCase):
    """Cross-check the captured five-minute run without a live cluster."""

    def load(self, name):
        path = Path(__file__).parent / "evidence" / f"{name}.json"
        return json.loads(path.read_text())

    def test_duplicate_warning_is_not_a_new_pull_failure(self):
        evidence = self.load("events")
        warnings = evidence["warnings"]
        expected = {w["event"] for w in warnings}
        self.assertEqual(len(expected), 3)
        self.assertEqual(len(evidence["issues"]), 2)
        for issue in evidence["issues"]:
            self.assertEqual(set(issue["events"]), expected)
        report = self.load("report")
        closed = next(i for i in report["after"]["issues"] if i["status"] == "closed")
        self.assertLess(max(w["lastTimestamp"] for w in warnings), closed["closed_at"])
        self.assertEqual(verdict(report["before"], report["after"]), "attention")

    def test_timer_and_xray_match_completed_run(self):
        report = self.load("report")
        scheduled, result = self.load("scheduled"), self.load("result")
        for note in (scheduled, result):
            self.assertIn(report["run_id"], note["title"])
            self.assertTrue(note["recalled"])
        self.assertEqual(result["status"], report["after"])
        self.assertEqual(result["verdict"], report["verdict"])
        self.assertEqual(scheduled["delay_seconds"], 300)
        due = datetime.fromisoformat(scheduled["due"])
        self.assertGreaterEqual(datetime.fromisoformat(report["after"]["observed"]), due)
