import json
import unittest
from unittest.mock import patch

from agent import analyze
from demo import denied, incident_notes, provision
from memory import connect


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.notes = incident_notes()

    def verdict(self):
        return analyze([{"text": text} for text in self.notes.values()])["verdict"]

    def test_diagnosis_with_unrelated_note(self):
        self.assertEqual(self.verdict(), "missing_v_prefix")

    def test_deleted_evidence(self):
        del self.notes["pull-failure"]
        self.assertEqual(self.verdict(), "insufficient_evidence")

    def test_duplicate_evidence(self):
        self.notes["old"] = self.notes["image-probe"]
        self.assertEqual(self.verdict(), "insufficient_evidence")

    def test_broken_record(self):
        self.notes["pull-failure"] = json.dumps({"incident": "lab02-atecontroller", "kind": "failure"})
        self.assertEqual(self.verdict(), "inconclusive")

    def test_failed_probe(self):
        fact = json.loads(self.notes["image-probe"])
        self.notes["image-probe"] = json.dumps({**fact, "exit_code": 1})
        self.assertEqual(self.verdict(), "inconclusive")

    @patch("demo.httpx.post")
    def test_transport_error_is_not_isolation(self, post):
        post.return_value.status_code = 500
        with self.assertRaises(RuntimeError):
            denied("http://localhost/mcp")


class AuthTests(unittest.IsolatedAsyncioTestCase):
    async def test_remote_plaintext_rejected(self):
        with self.assertRaises(ValueError):
            async with connect("http://example.org/mcp/t/lab", "dummy"):
                self.fail("Remote HTTP accepted")

    async def test_two_calls_per_tenant(self):
        from contextlib import asynccontextmanager
        from unittest.mock import AsyncMock, call
        tool = AsyncMock(side_effect=[{}, {"token": "dummy"}])

        @asynccontextmanager
        async def fake_session(*args):
            yield tool

        with patch("demo.connect", fake_session):
            identities = await provision("https://example.org", "admin", ["ops"])
        self.assertEqual(identities, [("https://example.org/mcp/t/ops", "dummy")])
        self.assertEqual(tool.await_args_list, [
            call("tenant_create", tenant="ops"),
            call("agent_create", agent="agent-ops", tenants="ops", ttl="1h"),
        ])
