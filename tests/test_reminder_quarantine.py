"""Битое состояние модуля reminders не затирается молча: копия .bad + строка в load_errors.log."""
import tempfile
import unittest
from pathlib import Path

from module_support import load_module


class LoadStateQuarantineTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.module = load_module("reminders")

    def test_missing_file_is_normal(self):
        self.assertEqual(self.module.load_state(self.directory / "s.json"), {"next": 1, "items": []})
        self.assertFalse((self.directory / "load_errors.log").exists())

    def test_corrupt_file_kept_and_logged(self):
        p = self.directory / "s.json"
        p.write_text("{битый", encoding="utf-8")
        self.assertEqual(self.module.load_state(p), {"next": 1, "items": []})
        self.assertEqual((self.directory / "s.json.bad").read_text(encoding="utf-8"), "{битый")
        self.assertIn("s.json", (self.directory / "load_errors.log").read_text(encoding="utf-8"))

    def test_wrong_shape_kept_and_first_copy_not_overwritten(self):
        p = self.directory / "s.json"
        p.write_text('{"items": 5}', encoding="utf-8")
        self.module.load_state(p)
        p.write_text("[]", encoding="utf-8")
        self.module.load_state(p)
        self.assertEqual((self.directory / "s.json.bad").read_text(encoding="utf-8"), '{"items": 5}')


if __name__ == "__main__":
    unittest.main()
