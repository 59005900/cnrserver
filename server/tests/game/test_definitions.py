import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "server"))

from cnrserver import app, plugins, versions


class Definitions(unittest.TestCase):
    def test_default_and_cli_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "server.toml"
            cfg.write_text("[server]\n")
            default = app.load_config(cfg)
            self.assertEqual(default["server"]["version"], "8.2.0")
            self.assertEqual(default["server"]["storage"], str(ROOT / "server/data/cnr.sqlite"))
            self.assertEqual(app.kbe_config(default).entity_defs, [ROOT / "protocol/kbe/avatar.json"])
            cfg.write_text('[server]\nversion = "99.0.0"\n')
            with self.assertRaisesRegex(ValueError, "Unknown game version"):
                app.load_config(cfg)
            self.assertEqual(app.load_config(cfg, version="8.2.0"), default)

    def test_validation(self):
        for invalid in ("../8.2.0", "99.0.1", "", 820):
            with self.assertRaises(ValueError):
                versions.load_version(invalid)
        with tempfile.TemporaryDirectory() as tmp, patch.object(versions, "VERSIONS", Path(tmp)):
            path = Path(tmp) / "1.0.0/version.toml"
            path.parent.mkdir()
            path.write_text('[version]\nid="2.0.0"')
            with self.assertRaisesRegex(ValueError, "directory"):
                versions.load_version("1.0.0")

    def test_modern_module_api_stays_available_lazily(self):
        from cnrserver.game import battle, register_all
        from cnrserver.http.app import build
        self.assertIs(app.battle, battle)
        self.assertIs(app.register_all, register_all)
        self.assertIs(app.build_http, build)
        with self.assertRaises(AttributeError):
            app.not_a_server_export

class PluginVersions(unittest.IsolatedAsyncioTestCase):
    async def test_sidecar_lookup_does_not_import_parent_packages(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(sys, "path", [tmp, *sys.path]):
            parent, name = "example_plugin_parent", "example_plugin_parent.child"
            package = Path(tmp, parent)
            package.mkdir()
            (package / "__init__.py").write_text("raise RuntimeError('parent must not be imported')")
            (package / "child.py").write_text("raise RuntimeError('child must not be imported')")
            (package / "child.plugin.toml").write_text('server_versions = ["8.2.0"]')
            self.addCleanup(sys.modules.pop, name, None)
            self.addCleanup(sys.modules.pop, parent, None)
            self.assertEqual(plugins.supported_versions(name), ["8.2.0"])
            self.assertNotIn(parent, sys.modules)
            self.assertNotIn(name, sys.modules)

    async def test_undeclared_and_explicit(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(sys, "path", sys.path.copy()):
            name = "example_version_plugin"
            self.addCleanup(sys.modules.pop, name, None)
            Path(tmp, name + ".py").write_text("def setup(host): return host.version")
            raw = {"plugins": {"modules": [name], "path": [tmp]}, "server": {"version": "8.2.0"}}

            async def loaded():
                modules, _ = await plugins.load(raw, ROOT, game=None, http=None, registry=None, photon=None)
                return modules

            self.assertEqual(await loaded(), {name: "8.2.0"})
            raw["server"]["version"] = "99.0.0"
            with self.assertLogs("cnrserver.plugins", "WARNING"):
                self.assertFalse(await loaded())
            Path(tmp, name + ".plugin.toml").write_text('server_versions = ["99.0.0", "8.2.0"]')
            self.assertEqual(await loaded(), {name: "99.0.0"})
