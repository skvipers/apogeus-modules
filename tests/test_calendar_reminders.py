import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from module_support import load_module, plugin_home

from apogeus.app import App
from apogeus.llm.providers import EchoProvider

try:
    from aiohttp.test_utils import TestClient, TestServer
    from bridge.server import application
    HAS_BRIDGE = True
except ImportError:
    HAS_BRIDGE = False


@unittest.skipUnless(HAS_BRIDGE, "aiohttp not installed")
class CalendarReminderTests(unittest.IsolatedAsyncioTestCase):
    async def test_range_combines_calendar_occurrences_and_reminders(self):
        with tempfile.TemporaryDirectory() as home:
            app = App(plugin_home(home, "reminders"), provider=EchoProvider("ok"), send=lambda _: None)
            app.registry.call_service(
                "calendar.add", "personal", "Trip", "2026-11-25",
                end="2026-11-27", all_day=True,
            )
            state = Path(home) / "data" / "modules" / "reminders" / "reminders.json"
            load_module("reminders").save_state(state, {"next": 2, "items": [
                {"id": 1, "date": "2026-11-25", "time": "09:30",
                 "title": "Check email", "repeat": list(range(5))},
            ]})
            core = SimpleNamespace(store=object(), registry=app.registry)
            token = "t" * 32
            async with TestClient(TestServer(application(core, token))) as client:
                url = "/api/v1/calendar?from=2026-11-27&to=2026-11-29"
                self.assertEqual((await client.get(url)).status, 401)
                headers = {"Authorization": f"Bearer {token}"}
                response = await client.get(url, headers=headers)
                self.assertEqual(response.status, 200)
                view = await response.json()
                self.assertEqual({source["id"] for source in view["calendars"]}, {
                    "aethon:calendar:personal", "aethon:calendar:system", "aethon:reminders",
                })
                self.assertEqual([(event["title"], event["start"]) for event in view["events"]], [
                    ("Trip", "2026-11-25"), ("Check email", "2026-11-27T09:30"),
                ])
                self.assertEqual(view["events"][0]["end"], "2026-11-27")
                response = await client.get(
                    "/api/v1/calendar?from=2026-01-01&to=2026-12-31", headers=headers,
                )
                self.assertEqual(response.status, 422)


if __name__ == "__main__":
    unittest.main()
