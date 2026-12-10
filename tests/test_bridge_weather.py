import tempfile
import unittest

from module_support import load_module, plugin_home

try:
    from aiohttp.test_utils import TestClient, TestServer
    from bridge.core import ChannelApp
    from bridge.server import application
    HAS_BRIDGE = True
except ImportError:
    HAS_BRIDGE = False


@unittest.skipUnless(HAS_BRIDGE, "aiohttp not installed")
class BridgeWeatherTests(unittest.IsolatedAsyncioTestCase):
    async def test_weather_uses_the_configured_city_for_english_chat_and_cards(self):
        import datetime as dt
        import json
        import time
        from apogeus.modsystem.api import module_ui_language
        leisure = load_module("leisure")

        with tempfile.TemporaryDirectory() as home:
            core = ChannelApp(plugin_home(home, "leisure"), provider_kind="echo")
            core.assistant.render = False
            data = core.cfg.data_dir / "modules" / "leisure"
            day = dt.date.today().isoformat()
            city = "New York"
            (data / "config.json").write_text(json.dumps({"city": city}), encoding="utf-8")
            hourly = dict(time=[day + "T12:00"], temperature_2m=[7], precipitation=[0],
                          precipitation_probability=[0], wind_speed_10m=[3])
            daily = dict(time=[day], temperature_2m_min=[2], temperature_2m_max=[7],
                         precipitation_sum=[0], precipitation_probability_max=[0])
            (data / "forecast.json").write_text(json.dumps(dict(location=[city, "", ""],
                fields=[leisure.HOURLY, leisure.DAILY], ts=time.time(), hourly=hourly, daily=daily)), encoding="utf-8")
            for question in ("Good morning, Omi. What's the weather like today?", "Какая сегодня погода?"):
                system, _ = core.assistant.build_prompt(question)
                self.assertIn(city, system)
                self.assertIn("2°…7°", system)
            self.assertNotIn(city, core.registry.context_for("Please explain how a train works."))
            core.assistant._append_history("owner", "What's the weather like today?")
            core.assistant._append_history("assistant", "In Tbilisi it was drizzling.")
            for other in ("What's the weather in Paris?", "Translate 'weather' into French.",
                          "Will it rain in London tomorrow?", "Погода в Париже?"):
                self.assertIsNone(core.registry.call_service("leisure.default_forecast", other, "Omi"))
            token = "x" * 32
            async with TestClient(TestServer(application(core, token))) as client:
                cases = [("en-US", "/weather", "Weather for New York"), ("ru", "/weather", "Погода, New York"),
                         ("en", "Good morning, Omi. What's the weather like today?", "New York today"),
                         ("ru", "Какая сегодня погода?", "New York, сегодня")]
                for idx, (lang, text, expected) in enumerate(cases):
                    accepted = await client.post("/api/v1/messages", json={"text": text},
                        headers={"Authorization": "Bearer " + token, "Accept-Language": lang, "Idempotency-Key": str(idx)})
                    self.assertEqual(accepted.status, 201)
                    core.process_one()
                    with core.store.tx() as db:
                        reply = core.store.page(db, 100)["messages"][-1]
                        svg_id = reply["attachments"][0]["id"]
                        svg = db.execute("SELECT body FROM files WHERE id=?", (svg_id,)).fetchone()[0].decode()
                    self.assertIn(expected, reply["text"])
                    self.assertNotIn("Tbilisi", reply["text"])
                    self.assertIn("Weather · New York" if lang.startswith("en") else "Погода · New York", svg)
                    card, = reply["cards"]
                    self.assertEqual(card["city"], city)
                    self.assertIn("ride", card["headline_en"])
                    self.assertEqual(card["days"][0]["label_en"], "today")
            self.assertEqual(module_ui_language.get(), "ru")


if __name__ == "__main__":
    unittest.main()
