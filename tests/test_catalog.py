import tempfile
import unittest

from module_support import MODULES, plugin_home

from apogeus.app import App
from apogeus.modsystem.modcheck import check_module_boundaries


class CatalogTests(unittest.TestCase):
    def test_public_modules_load_as_installed_plugins(self):
        module_ids = {manifest.parent.name for manifest in MODULES.glob("*/module.toml")}
        self.assertEqual(module_ids, {
            "atmosphere", "cinema", "experiments", "leisure", "music", "newspaper", "reminders",
        })
        with tempfile.TemporaryDirectory() as tmp:
            app = App(plugin_home(tmp, *module_ids), provider_kind="echo")
            self.assertEqual(app.registry.errors, [])
            for mid in sorted(module_ids):
                with self.subTest(mid=mid):
                    manifest = app.registry.manifests[mid]
                    self.assertEqual((manifest.tier, manifest.origin), ("installed", "plugins"))
                    self.assertTrue(manifest.forkable)
                    self.assertFalse(manifest.modifiable)
                    self.assertEqual(check_module_boundaries(MODULES / mid, manifest.tier), [])
            self.assertEqual(app.registry.manifests["reminders"].status, "active")
