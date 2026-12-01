from contextlib import redirect_stdout
from io import StringIO
import unittest

from standardize import _FailureTally, _report_progress


class StandardizeProgressTest(unittest.TestCase):
    def test_progress_reports_success_failure_and_remaining_counts(self):
        failures = _FailureTally()
        failures.add("frame.0002", ValueError("bad geometry"))
        output = StringIO()
        with redirect_stdout(output):
            _report_progress("Hypersim", 7, 10, failures)
        self.assertEqual(
            output.getvalue(),
            "Hypersim: successful=6, failed=1, remaining=3 (7/10 scanned)\n",
        )

    def test_failure_report_bounds_examples_and_keeps_total(self):
        failures = _FailureTally()
        for index in range(5):
            failures.add(f"frame.{index:04d}", ValueError("bad geometry"))
        output = StringIO()
        with redirect_stdout(output):
            failures.report("Hypersim")
        self.assertEqual(failures.total, 5)
        self.assertEqual(
            output.getvalue(),
            "Hypersim failure summary: 5 ValueError: bad geometry; "
            "examples: frame.0000, frame.0001, frame.0002\n",
        )


if __name__ == "__main__":
    unittest.main()
