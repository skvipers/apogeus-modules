import datetime as dt
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from module_support import load_module, plugin_home

from apogeus.app import App
from apogeus.llm.providers import EchoProvider
from apogeus.media.attachments import svg_size


def hourly(day, temps, precip=None, prob=None, wind=None):
    n = len(temps)
    return {"time": [f"{day}T{h:02d}:00" for h in range(n)], "temperature_2m": temps,
            "precipitation": precip or [0.0] * n, "precipitation_probability": prob or [0] * n,
            "wind_speed_10m": wind or [2.0] * n}


class LeisureTests(unittest.TestCase):
    m = load_module("leisure")

    def test_ride_window_dry_warm(self):
        h = hourly("2026-11-05", [10.0] * 24)
        self.assertEqual(self.m.ride_windows(h), [("2026-11-05", 10, 21, 10.0)])

    def test_rain_blocks_and_road_dries_two_hours(self):
        precip = [0.0] * 24
        precip[14] = 1.0
        w = self.m.ride_windows(hourly("2026-11-05", [10.0] * 24, precip=precip))
        self.assertEqual([(a, b) for _, a, b, _ in w], [(10, 14), (17, 21)])

    def test_cold_windy(self):
        self.assertEqual(self.m.ride_windows(hourly("2026-11-05", [2.0] * 24)), [])
        self.assertEqual(self.m.ride_windows(hourly("2026-11-05", [10.0] * 24, wind=[12.0] * 24)), [])

    def test_wind_chill_blocks_window(self):
        # +5C and 7 m/s: feels below 1C -> no window; calm wind -> window
        self.assertLess(self.m.feels_like(6.0, 7.0), 5.0)
        self.assertEqual(self.m.feels_like(15.0, 7.0), 15.0)
        self.assertEqual(self.m.feels_like(6.0, 1.0), 6.0)
        self.assertEqual(self.m.ride_windows(hourly("2026-11-05", [5.0] * 24, wind=[7.0] * 24)), [])

    def test_real_ride_conditions_make_a_window(self):
        # Nov 4 ride at +5.7C and 3.8 m/s (feels ~+3C) counts as a ride window, not a rejection
        w = self.m.ride_windows(hourly("2026-11-05", [5.7] * 24, wind=[3.8] * 24))
        self.assertEqual([(d, a, b) for d, a, b, _t in w], [("2026-11-05", 10, 21)])
        strict = {**self.m.RIDE, "min_feels": 5.0}
        self.assertEqual(self.m.ride_windows(hourly("2026-11-05", [5.7] * 24, wind=[3.8] * 24), strict), [])
        w = self.m.ride_windows(hourly("2026-11-05", [6.0] * 24, wind=[1.0] * 24))
        self.assertEqual(w, [("2026-11-05", 10, 21, 6.0)])

    def test_gusts_block_window(self):
        h = hourly("2026-11-05", [12.0] * 24)
        h["wind_gusts_10m"] = [20.0] * 24
        self.assertEqual(self.m.ride_windows(h), [])
        h["wind_gusts_10m"] = [9.0] * 24
        self.assertEqual(len(self.m.ride_windows(h)), 1)

    def test_day_label(self):
        today = dt.date(2026, 11, 4)
        self.assertEqual(self.m.day_label("2026-11-04", today), "сегодня")
        self.assertEqual(self.m.day_label("2026-11-05", today), "завтра")
        self.assertEqual(self.m.day_label("2026-11-07", today), "сб 07.11")


class BriefingTests(unittest.TestCase):
    m = load_module("leisure")
    today = dt.date(2026, 11, 4)

    def test_silent_when_nothing_to_say(self):
        self.assertIsNone(self.m.build([], self.today))

    def test_windows_today_tomorrow_only(self):
        wins = [("2026-11-04", 8, 12, 9.0), ("2026-11-04", 15, 19, 10.0),
                ("2026-11-05", 10, 21, 12.0), ("2026-11-07", 10, 21, 12.0)]
        text = self.m.build(wins, self.today, now_hour=16)
        self.assertNotIn("Правки", text)
        self.assertIn("сегодня 17–19", text)   # Morning window passed; start shifted past current hour
        self.assertIn("завтра 10–21", text)
        self.assertNotIn("08–12", text)
        self.assertNotIn("сб", text)

    def test_command_reads_sibling_data_and_reports_stale_sources(self):
        import time
        with tempfile.TemporaryDirectory() as t:
            app = App(plugin_home(t, "leisure"), provider=EchoProvider("ok"), send=lambda x: None)
            run = app.registry.commands["briefing"].handler
            self.assertIn("нет прогноза", run(""))  # Do not misreport a silent source as 'nothing to say'
            since = (dt.date.today() - dt.timedelta(days=20)).isoformat()
            d = Path(t) / "data" / "modules" / "projects"
            d.mkdir(parents=True, exist_ok=True)
            (d / "repos.json").write_text(json.dumps({"ts": time.time(), "repos": [
                {"name": "strange", "dirty": 4, "dirty_since": since}]}), encoding="utf-8")
            out = run("")
            self.assertNotIn("strange", out)  # Projects with dirty edits are excluded from the summary
            self.assertNotIn("Правки без коммита", out)

    def test_briefing_uses_ride_snapshot_provider(self):
        import time
        with tempfile.TemporaryDirectory() as t:
            app = App(plugin_home(t, "leisure"), provider=EchoProvider("ok"), send=lambda x: None)
            tomorrow = (dt.date.today() + dt.timedelta(days=1)).isoformat()
            ldir = Path(t) / "data" / "modules" / "leisure"
            (ldir / "forecast.json").write_text(
                json.dumps({"ts": time.time(), "hourly": hourly(tomorrow, [10.0] * 24)}), encoding="utf-8")
            out = app.registry.commands["briefing"].handler("")
            self.assertIn("завтра 10–21", out)
            # Custom /ride thresholds are picked up via ride_snapshot without reading leisure files
            (ldir / "config.json").write_text(json.dumps({"ride": {"min_temp": 15.0}}), encoding="utf-8")
            out_strict = app.registry.commands["briefing"].handler("")
            self.assertEqual(out_strict, "Сказать нечего.")

    def test_briefing_tolerates_disabled_leisure(self):
        with tempfile.TemporaryDirectory() as t:
            home = Path(plugin_home(t, "leisure"))
            cfg = home / "config" / "apogeus.toml"
            cfg.parent.mkdir(parents=True, exist_ok=True)
            cfg.write_text('[modules]\ndisabled = ["leisure"]\n', encoding="utf-8")
            app = App(home, provider=EchoProvider("ok"), send=lambda x: None)
            self.assertNotIn("leisure", app.registry.manifests)
            self.assertIsNone(app.registry.providers.get("ride_snapshot"))
            self.assertIn("нет прогноза", app.registry.commands["briefing"].handler(""))


class ContextTests(unittest.TestCase):
    def test_games_context_reaches_model(self):
        with tempfile.TemporaryDirectory() as t:
            p = EchoProvider("ok")
            app = App(plugin_home(t, "leisure"), provider=p, send=lambda x: None)
            app.assistant.handle("/games add Каркассон 2-5 45")
            app.assistant.handle("во что сыграть вечером втроём?")
            system, _ = p.calls[-1]
            self.assertIn("Каркассон", system)
            self.assertIn("/games", system)  # Module commands are visible to the model
            app.assistant.handle("привет")
            system, _ = p.calls[-1]
            self.assertNotIn("Настолки владельца", system)  # Off-topic — omit context


class WeatherCardTests(unittest.TestCase):
    m = load_module("leisure")
    today = dt.date(2026, 11, 4)

    def daily(self, n=4):
        days = [(self.today + dt.timedelta(days=i)).isoformat() for i in range(n)]
        return {"time": days, "temperature_2m_max": [12.0, 3.0, None, 9.0][:n], "temperature_2m_min": [5.0, -1.0, 2.0, 4.0][:n],
                "precipitation_sum": [0.0, 2.5, None, 0.1][:n], "precipitation_probability_max": [10, 80, None, 20][:n]}

    def test_card_is_valid_svg_with_four_days_and_windows(self):
        wins = self.m.ride_windows(hourly("2026-11-04", [10.0] * 24))
        svg = self.m.weather_card("Тбилиси <&>", self.daily(), wins, self.today)
        root = ET.fromstring(svg)  # Valid XML with city name escaped
        self.assertTrue(root.tag.endswith("svg"))
        text = "".join(root.itertext())
        for s in ("Сегодня", "Завтра", "Тбилиси <&>", "12°", "катаем 10–21", "Сегодня 10–21 — катаем", "окон нет"):
            self.assertIn(s, text)
        self.assertNotIn("катим", text)
        self.assertNotIn("—°", text)  # Day without temperature omits the element rather than rendering a dash
        self.assertNotIn("http", svg.replace("http://www.w3.org/2000/svg", ""))

    def test_card_headline_without_windows(self):
        text = "".join(ET.fromstring(self.m.weather_card("x", self.daily(), [], self.today)).itertext())
        self.assertIn("Окон нет", text)
        self.assertNotIn("катаем", text)

    def test_card_true_minus_and_no_tilde(self):
        text = "".join(ET.fromstring(self.m.weather_card("x", self.daily(), [], self.today)).itertext())
        self.assertIn("ночью −1°", text)
        self.assertNotIn("-", text.replace("–", ""))  # Only a real minus sign
        self.assertNotIn("~", text)
        self.assertEqual(self.m._t(-0.4), "0°")

    def test_card_min_font_28(self):
        import re
        svg = self.m.weather_card("Санкт-Петербург", self.daily(), [], self.today)
        sizes = [int(s) for s in re.findall(r'font-size="(\d+)"', svg)]
        self.assertTrue(sizes and min(sizes) >= 28)

    def test_card_shows_wind_gusts_and_feels_like(self):
        d = self.daily()
        d["wind_speed_10m_max"] = [8.0, 2.0, None, 3.0]
        d["wind_gusts_10m_max"] = [12.0, 4.0, None, 6.0]
        text = "".join(ET.fromstring(self.m.weather_card("x", d, [], self.today)).itertext())
        self.assertIn("ветер 8 м/с, порывы 12", text)
        self.assertNotIn("днём как", text)  # 12C is above the wind-chill threshold so wind does not chill
        d["temperature_2m_max"][0] = 8.0
        text = "".join(ET.fromstring(self.m.weather_card("x", d, [], self.today)).itertext())
        self.assertIn("днём как ", text)  # 8C at 8 m/s feels noticeably colder
        self.assertEqual(text.count("порывы"), 3)  # Day without gust data is skipped

    def test_card_without_wind_data_still_renders(self):
        text = "".join(ET.fromstring(self.m.weather_card("x", self.daily(), [], self.today)).itertext())
        self.assertNotIn("порывы", text)
        self.assertNotIn("днём как", text)

    def test_card_icons_follow_data(self):
        d = self.daily()
        d["wind_speed_10m_max"] = [3.0, 2.0, None, 12.0]
        svg = self.m.weather_card("x", d, [], self.today)
        self.assertIn("#38BDF8", svg)  # Day 2: 80% precip probability -> rain
        self.assertIn("#5EEAD4", svg)  # Day 4: wind above threshold
        self.assertIn("#FBBF24", svg)  # Day 1: sunny

    def test_svg_size(self):
        self.assertEqual(svg_size(self.m.weather_card("x", self.daily(), [], self.today).encode()),
                         (self.m.CARD_W, self.m.CARD_H))
        self.assertEqual(svg_size(b"<svg/>"), (512, 512))

    def test_weather_follows_city_edits_from_module_settings(self):
        with tempfile.TemporaryDirectory() as t:
            app = App(plugin_home(t, "leisure"), provider=EchoProvider("ok"), send=lambda x: None)
            path = Path(t) / "data" / "modules" / "leisure" / "config.json"
            config = app.registry.providers["config:leisure"]()
            urls = []
            def weather_service(_caller, _method, url, **kwargs):
                urls.append(url)
                if "geocoding-api" in url:
                    return 200, json.dumps({"results": [{"latitude": 3, "longitude": 4}]}).encode()
                return 200, json.dumps({"hourly": hourly(dt.date.today().isoformat(), [12.] * 24),
                                        "daily": self.daily()}).encode()
            app.gateway.request = weather_service
            weather = app.registry.commands["weather"].handler
            for name in ("First", "Second"):
                path.write_text(json.dumps({**config, "city": name}), encoding="utf-8")
                self.assertIsNone(app.registry.providers["ride_snapshot"]())
                self.assertIn(name, weather(""))
                self.assertIn("name=" + name, urls[-2])
                self.assertIn("latitude=3", urls[-1])
            self.assertEqual(len(urls), 4)

    def test_weather_command_returns_text_and_card(self):
        with tempfile.TemporaryDirectory() as t:
            home = plugin_home(t, "leisure")
            d = Path(home) / "data" / "modules" / "leisure"
            d.mkdir(parents=True, exist_ok=True)
            (d / "config.json").write_text(json.dumps({"city": "Тест", "lat": 1, "lon": 2}), encoding="utf-8")
            import time
            hrs = hourly(dt.date.today().isoformat(), [10.0] * 24)
            (d / "forecast.json").write_text(json.dumps({"ts": time.time(), "fields": [self.m.HOURLY, self.m.DAILY], "hourly": hrs, "daily": self.daily()}),
                                             encoding="utf-8")
            app = App(home, provider=EchoProvider("ok"), send=lambda x: None)
            app.assistant.render = False
            reply = app.assistant.handle_full("/weather")
            self.assertIn("Погода, Тест", reply.text)
            # Cache with old schema is stale: module fetches fresh data instead of showing it without wind
            (d / "forecast.json").write_text(json.dumps({"ts": time.time(), "hourly": hrs, "daily": self.daily()}),
                                             encoding="utf-8")
            calls = []
            app.gateway.request = lambda *a, **k: calls.append(a) or (500, b"")
            app.assistant.handle_full("/weather")
            self.assertTrue(calls)
            self.assertEqual([f.name for f in reply.files], ["weather.svg"])
            ET.fromstring(reply.files[0].data)


class WindowEventsTests(unittest.TestCase):
    def test_window_events(self):
        m = load_module("leisure")
        today = dt.date(2026, 11, 11)
        windows = [("2026-11-11", 9, 11, 5.0),    # Today, already ended by 10:00
                   ("2026-11-11", 14, 16, 7.6),
                   ("2026-11-12", 13, 15, 8.0),
                   ("2026-11-14", 12, 14, 9.0)]   # Too far ahead
        ev = m.window_events(windows, today, 10)
        self.assertEqual([k for k, _ in ev], ["2026-11-11:14-16", "2026-11-12:13-15"])
        self.assertIn("сегодня 14–16", ev[0][1])
        self.assertIn("завтра 13–15", ev[1][1])


if __name__ == "__main__":
    unittest.main()
