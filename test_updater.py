import unittest
from unittest.mock import patch
import updater


class UpdateSafety(unittest.TestCase):
    @patch.object(updater, "run")
    def test_bad_revision(self, run):
        with self.assertRaises(ValueError):
            updater.install("main", "a"*40)
        run.assert_not_called()

    @patch.object(updater, "MAC", False)
    @patch.object(updater.subprocess, "check_output", return_value="c"*40)
    @patch.object(updater, "run")
    def test_changed_tip(self, run, output):
        with self.assertRaises(ValueError):
            updater.install("b"*40, "a"*40)
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args.args[1], "fetch")
