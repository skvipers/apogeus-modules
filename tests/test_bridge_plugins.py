import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from module_support import plugin_home

try:
    from aiohttp.test_utils import TestClient, TestServer
    from bridge.core import ChannelApp
    from bridge.server import application
    from bridge.store import Fault
    HAS_BRIDGE = True
except ImportError:
    HAS_BRIDGE = False


@unittest.skipUnless(HAS_BRIDGE, "owner channel dependencies unavailable")
class BridgePluginTests(unittest.IsolatedAsyncioTestCase):
    def test_leisure_settings_without_a_file_and_with_saved_preferences(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            core = ChannelApp(plugin_home(d, "leisure"), provider_kind="echo")
            self.assertEqual(core.registry.errors, [])
            path = core.cfg.data_dir / "modules" / "leisure" / "config.json"
            def leisure_settings():
                return next(row for row in core._module_details() if row["id"] == "leisure")

            row = leisure_settings()
            self.assertFalse(path.exists())
            config = row["config"]
            self.assertEqual(set(config), set(row["config_descriptions"]))
            self.assertEqual(config["ride"]["hours"], [10, 21])
            self.assertEqual(config["city"], "")
            core.module_save_config("leisure", {**config, "vehicles": ["bike"]})
            run = core.registry.commands
            self.assertIn("bike", run["ride"].handler(""))
            core.registry.gateway.request = lambda *a, **k: (200, json.dumps({"results": [
                {"name": "Example", "latitude": 0.0, "longitude": 5.0}]}).encode())
            run["city"].handler("Example")
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["vehicles"], ["bike"])
            path.write_text(json.dumps({"city": "Example", "lat": 0.0, "lon": 5.0,
                                        "ride": {"min_temp": 8}, "legacy_key": 42}), encoding="utf-8")
            config = leisure_settings()["config"]
            self.assertEqual((config["city"], config["lat"], config["ride"]["min_temp"]), ("Example", "0.0", 8))
            self.assertEqual(config["ride"]["max_wind"], 8)
            self.assertEqual(config["legacy_key"], 42)
            for changes in ({"lat": ""}, {"ride": {"hours": [22, 6]}}, {"vehicles": "bike"}):
                with self.subTest(changes=changes), self.assertRaises(Fault):
                    core.module_save_config("leisure", {**config, **changes})
            self.assertEqual(config, leisure_settings()["config"])

    def test_experiments_and_cinema_work_from_plugins_without_release_imports(self):
        import json
        import sys
        with tempfile.TemporaryDirectory() as d:
            core = ChannelApp(plugin_home(d, "experiments", "cinema"), provider_kind="echo")
            self.assertEqual(core.registry.errors, [])
            self.assertEqual(core.registry.manifests["experiments"].origin, "plugins")
            self.assertEqual(core.registry.manifests["cinema"].origin, "plugins")

            # Block direct imports of release packages modules.installed.* — bridge must go through the registry
            blocked = {
                "modules.installed.experiments": None,
                "modules.installed.experiments.module": None,
                "modules.installed.cinema": None,
                "modules.installed.cinema.module": None,
            }
            with patch.dict(sys.modules, blocked):
                saved = core.module_save_config(
                    "experiments",
                    {"timeout_s": 120, "max_timeout_s": 600, "allow_paid": False, "max_usd": 5},
                )
                self.assertEqual(saved["config"]["timeout_s"], 120)
                with self.assertRaises(Fault) as bad_cfg:
                    core.module_save_config("experiments", {"timeout_s": 99999})
                self.assertEqual(bad_cfg.exception.status, 422)

                watched = core.cinema_mark_watched(
                    {"title": "Матрица", "year": "1999", "tmdb_id": 603, "media_type": "movie"}
                )
                self.assertEqual(watched["item"]["title"], "Матрица")
                self.assertEqual(watched["item"]["tmdb_id"], 603)
                stored = json.loads((core.cfg.data_dir / "modules/cinema/watched.json").read_text(encoding="utf-8"))
                self.assertEqual(len(stored["items"]), 1)
                self.assertEqual(stored["items"][0]["title"], "Матрица")

                with self.assertRaises(Fault) as bool_id:
                    core.cinema_mark_watched({"title": "Матрица", "tmdb_id": True})
                self.assertEqual(bool_id.exception.status, 422)

    async def test_music_settings_with_module_allowlist(self):
        with tempfile.TemporaryDirectory() as home:
            plugin_home(home, "music", "cinema")
            config = Path(home) / "config/apogeus.toml"
            config.parent.mkdir()
            config.write_text('[modules]\nenabled = ["system"]\n', encoding="utf-8")
            core = ChannelApp(home, provider_kind="echo")
            try:
                details = {row["id"]: row for row in core._module_details()}
                self.assertFalse(details["music"]["enabled"])
                self.assertFalse(details["music"]["pending_restart"])
                rows = core.module_set_enabled("music", True)["modules"]
                music = next(row for row in rows if row["id"] == "music")
                self.assertTrue(music["enabled"])
                if details["music"].get("live_switch"):
                    self.assertTrue(music["loaded"])
                    self.assertFalse(music["pending_restart"])
                    self.assertIn("folders", music["config"])
                    self.assertIn("config:music", core.registry.providers)
                else:
                    self.assertFalse(music["loaded"])
                    self.assertTrue(music["pending_restart"])
                restarted = ChannelApp(home, provider_kind="echo")
                try:
                    details = {row["id"]: row for row in restarted._module_details()}
                    self.assertIn("folders", details["music"]["config"])
                    self.assertFalse(details["music"]["pending_restart"])
                    self.assertFalse(details["cinema"]["enabled"])
                finally:
                    if restarted.memory._db:
                        restarted.memory._db.close()
            finally:
                if core.memory._db:
                    core.memory._db.close()

    async def test_server_path_validation_append_and_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = plugin_home(tmp, "music")
            core = ChannelApp(home, provider_kind="echo")
            directory = home / "albums"
            directory.mkdir()
            existing = dict(core.registry.providers["config:music"]())
            existing.update(folders=[str(home)], player="legacy")
            core.module_save_config("music", existing)
            token = "x" * 32
            async with TestClient(TestServer(application(core, token))) as client:
                async def add(key, path):
                    task = asyncio.create_task(client.post(
                        "/api/v1/modules/music/folders", json={"path": str(path)},
                        headers={"Authorization": "Bearer " + token, "Idempotency-Key": key}))
                    async with asyncio.timeout(5):
                        while not task.done():
                            core.pump_calls()
                            await asyncio.sleep(.005)
                    return await task

                settings = await (await client.get("/api/v1/settings",
                    headers={"Authorization": "Bearer " + token})).json()
                music = next(row for row in settings["modules"] if row["id"] == "music")
                self.assertTrue(music["loaded"] and music["enabled"])
                self.assertEqual(music["config"]["folders"], [str(home)])
                self.assertEqual((await add("relative", "relative/path")).status, 422)
                self.assertEqual((await add("missing", home / "missing")).status, 422)
                first = await add("accept", directory)
                self.assertEqual(first.status, 200)
                self.assertEqual((await first.json())["folder"], str(directory))
                self.assertEqual((await add("again", directory)).status, 200)
                config = core.registry.providers["config:music"]()
                self.assertEqual(config["folders"], [str(home), str(directory)])
                self.assertEqual(config["player"], "legacy")
                directory.rmdir()
                self.assertEqual((await add("accept", directory)).status, 200)
                core.module_set_enabled("music", False)
                self.assertEqual((await add("disabled", home)).status, 409)


if __name__ == "__main__":
    unittest.main()
