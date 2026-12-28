"""Kernel command line budget: 999/1000 accepted, 1001 rejected with the offending argument."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from unixnu import payload
from unixnu.util import Error


class CommandLineBudgetTests(unittest.TestCase):
    def test_limit_is_shared_with_pipeline(self):
        from unixnu import pipeline
        self.assertEqual(payload.MAX_COMMAND_LINE, 1000)
        self.assertEqual(pipeline.MAX_COMMAND_LINE, payload.MAX_COMMAND_LINE)

    def test_999_and_1000_accepted(self):
        for length in (999, 1000):
            line = 'a' * length
            self.assertEqual(payload.check_args([line]), line)

    def test_1001_rejected_with_offending_argument(self):
        line = 'a' * 1001
        with self.assertRaises(Error) as raised:
            payload.check_args([line])
        message = str(raised.exception)
        self.assertIn('1001 bytes', message)
        self.assertIn('limit is 1000', message)
        self.assertIn('bytes 1..1001', message)


if __name__ == '__main__':
    unittest.main()