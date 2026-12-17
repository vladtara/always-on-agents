import os
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

import gh
import k8s
from agent import diagnose


EXPECTED = gh.IMAGE + ":v1.0.1"
BROKEN = gh.IMAGE + ":1.0.1"
FOUND = {"http": 200, "digest": "sha256:test"}
MISSING = {"http": 404, "error": "MANIFEST_UNKNOWN"}


class DiagnosisTests(IsolatedAsyncioTestCase):
    async def test_missing_tag(self):
        github = AsyncMock(side_effect=[{"image": EXPECTED}, FOUND, MISSING])
        report = await diagnose({"image": BROKEN}, github)
        self.assertEqual(report["verdict"], "manifest_unknown")
        self.assertEqual(report["ghcr"][EXPECTED], FOUND)
        self.assertEqual(report["ghcr"][BROKEN], MISSING)

    async def test_missing_target_is_not_a_fix(self):
        github = AsyncMock(side_effect=[{"image": EXPECTED}, MISSING, FOUND])
        result = await diagnose({"image": BROKEN}, github)
        self.assertEqual(result["verdict"], "expected_image_unverified")

    async def test_match_checks_registry_once(self):
        github = AsyncMock(side_effect=[{"image": EXPECTED}, FOUND])
        result = await diagnose({"image": EXPECTED}, github)
        self.assertEqual(result["verdict"], "matches_course_image")
        self.assertEqual(github.await_count, 2)

    async def test_valid_other_version(self):
        github = AsyncMock(side_effect=[{"image": EXPECTED}, FOUND,
                                        {"http": 200, "digest": "sha256:other"}])
        result = await diagnose({"image": BROKEN}, github)
        self.assertEqual(result["verdict"], "different_existing_image")


class ToolTests(TestCase):
    def test_reject_other_repository(self):
        with self.assertRaises(ValueError):
            gh.check_manifest("example.org/other:v1")

    def test_reject_inconsistent_digest(self):
        with self.assertRaises(ValueError):
            gh.manifest_info(b"{}", "sha256:incorrect")

    def test_auth_failure_is_not_a_missing_tag(self):
        with patch("gh.urlopen", side_effect=gh.HTTPError("url", 403, "forbidden", {}, None)):
            with self.assertRaises(gh.HTTPError):
                gh.check_manifest(EXPECTED)

    @patch.dict(os.environ, LAB_CONTEXT="kind-aoa-lab02")
    @patch("k8s.get")
    def test_skip_unrelated_pod(self, get):
        spec = {"containers": [{"name": k8s.NAME, "image": BROKEN}]}
        deployment = {"metadata": {"uid": "deploy"}, "spec": {"template": {"spec": spec}}}
        other = {"metadata": {"uid": "other", "name": "other"}, "spec": spec}
        get.side_effect = [deployment, {"items": []}, {"items": [other]}]
        self.assertEqual(k8s.inspect_controller()["pods"], [])
        self.assertEqual(get.call_count, 3)
