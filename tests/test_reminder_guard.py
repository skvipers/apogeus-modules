import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

from module_support import load_module, plugin_home

from apogeus.app import App
from apogeus.llm.providers import EchoProvider


TZ = dt.timezone(dt.timedelta(hours=3))
NOW = dt.datetime(2026, 11, 11, 18, 10, tzinfo=TZ)


class GuardTest(unittest.TestCase):
    def setUp(self):
        self.m = load_module("reminders")

    def blank(self):
        return {"pending": {}, "alerted": [], "sent": []}

    def test_unconfirmed_send_reported_once(self):
        w = self.blank()
        w["pending"]["7:x"] = {"id": 7, "title": "Трекер", "due": "18:00", "at": "2026-11-11T18:00:05+03:00"}
        out = self.m.guard_check(w, {"items": []}, NOW, 30)
        self.assertEqual(len(out), 1)
        self.assertIn("№7", out[0])
        self.assertIn("18:00", out[0])
        self.assertEqual(self.m.guard_check(w, {"items": []}, NOW, 30), [])

    def test_fresh_pending_is_not_a_miss(self):
        w = self.blank()
        w["pending"]["7:x"] = {"id": 7, "title": "Трекер", "due": "18:00", "at": "2026-11-11T18:08:00+03:00"}
        self.assertEqual(self.m.guard_check(w, {"items": []}, NOW, 30), [])
        self.assertIn("7:x", w["pending"])

    def test_stalled_pass_reports_overdue_once(self):
        st = {"items": [{"id": 3, "date": "2026-11-11", "time": "18:00", "title": "Зарядка", "repeat": None},
                        {"id": 4, "date": "2026-11-11", "time": "18:08", "title": "Свежее", "repeat": None},
                        {"id": 5, "date": "2026-11-11", "time": "17:00", "title": "Сделано", "repeat": None, "done": "2026-11-11"}]}
        w = self.blank()
        self.assertEqual(self.m.guard_check(w, st, NOW, 60), [])  # Last pass was a minute ago — watchdog stays silent
        out = self.m.guard_check(w, st, NOW, 900)
        self.assertEqual(len(out), 1)
        self.assertIn("№3", out[0])
        self.assertNotIn("№4", out[0])   # Within grace period
        self.assertNotIn("№5", out[0])   # Already closed
        self.assertEqual(self.m.guard_check(w, st, NOW, 900), [])

    def test_why_due(self):
        self.assertEqual(self.m.why_due("fire #1 срок 2026-11-11T18:00 сейчас x", NOW), "18:00")
        self.assertEqual(self.m.why_due("snooze #1 отложенное", NOW), "18:10")

    def run_job(self, a, name):
        [j for j in a.registry.jobs if j.module_id == "reminders" and j.name == name][0].fn()

    def home_item(self, a, hhmm="00:00"):
        p = a.cfg.data_dir / "modules" / "reminders" / "reminders.json"
        st = self.m.load_state(p)
        today = dt.datetime.now(self.m.owner_tz()).date().isoformat()
        st["items"].append({"id": 1, "date": today, "time": hhmm, "title": "Зарядка", "repeat": None})
        st["next"] = 2
        self.m.save_state(p, st)

    def test_job_confirms_send_and_leaves_no_pending(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = App(Path(plugin_home(tmp, "reminders")), provider=EchoProvider("ok"), send=lambda t: None)
            sent, notes = [], []
            a.registry.report = lambda text, name, svg, buttons: sent.append(text)
            a.registry.notify = lambda text, urgent=False: notes.append(text)
            self.home_item(a)
            self.run_job(a, "due")
            self.assertEqual(len(sent), 1)
            w = json.loads((a.cfg.data_dir / "modules" / "reminders" / "watch.json").read_text(encoding="utf-8"))
            self.assertEqual(w["pending"], {})
            self.assertEqual(len(w["sent"]), 1)
            self.run_job(a, "guard")
            self.assertEqual([n for n in notes if "Напоминание №" in n], [])

    def test_failed_send_stays_pending_and_guard_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = App(Path(plugin_home(tmp, "reminders")), provider=EchoProvider("ok"), send=lambda t: None)
            notes = []

            def boom(*_a):
                raise RuntimeError("очередь недоступна")
            a.registry.report = boom
            a.registry.notify = lambda text, urgent=False: notes.append(text)
            self.home_item(a)
            self.run_job(a, "due")  # Does not raise
            p = a.cfg.data_dir / "modules" / "reminders" / "watch.json"
            w = json.loads(p.read_text(encoding="utf-8"))
            self.assertEqual(len(w["pending"]), 1)
            for v in w["pending"].values():  # Time elapsed
                v["at"] = (dt.datetime.now(self.m.owner_tz()) - dt.timedelta(minutes=10)).isoformat(timespec="seconds")
            p.write_text(json.dumps(w), encoding="utf-8")
            self.run_job(a, "guard")
            self.assertEqual(len([n for n in notes if "отправка не подтверждена" in n]), 1)
            self.run_job(a, "guard")
            self.assertEqual(len([n for n in notes if "отправка не подтверждена" in n]), 1)

    def test_guard_runs_in_pause(self):
        from apogeus.runtime.pause import ALLOWED_JOBS
        self.assertIn("reminders", ALLOWED_JOBS)  # Watchdog belongs to the same module


if __name__ == "__main__":
    unittest.main()
