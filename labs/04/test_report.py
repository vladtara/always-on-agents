import subprocess
import unittest
from unittest.mock import patch

import report


class ReportTests(unittest.TestCase):
    def test_minutes(self):
        for n in (1, 5, 60):
            self.assertEqual(report.delay(f"cluster report in {n} min"), n * 60)

    def test_reject_before_ax(self):
        with patch.object(report, "ax") as ax:
            for n in ("0", "-1", "61", "1.5", "5 min; ls", "01"):
                with self.assertRaises(ValueError):
                    report.run(f"cluster report in {n} min")
            ax.assert_not_called()

    def test_counts(self):
        with patch.object(report, "call", side_effect=["True False", "Running Failed Succeeded"]):
            self.assertEqual(report.snapshot(), [2, 1, 3, 1, 0, 1, 1])

    def test_suspend_after_failure(self):
        with (patch.object(report, "ax") as ax, patch.object(report, "wait_for"),
              patch.object(report.time, "sleep"), patch.object(report, "snapshot",
              side_effect=subprocess.TimeoutExpired("kubectl", 60))):
            with self.assertRaises(subprocess.TimeoutExpired):
                report.run("cluster report in 5 min")
            self.assertEqual(ax.call_args.args[:2], ("suspend", "task"))


if __name__ == "__main__":
    unittest.main()
