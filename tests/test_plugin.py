"""Run the UI-facing Decky methods without systemd or a real Decky process."""
import os
import sys
import unittest
from importlib.util import spec_from_file_location, module_from_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, MagicMock, patch


class PluginTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        spec = spec_from_file_location("plugin_test", Path(__file__).resolve().parents[1] / "main.py")
        self.backend = module_from_spec(spec)
        with patch.dict(sys.modules, {"decky": MagicMock(), "pwd": MagicMock()}), \
                patch.dict(os.environ, {"DECKY_PLUGIN_SETTINGS_DIR": temp.name}):
            spec.loader.exec_module(self.backend)
        self.backend.ROOT = self.root
        self.backend.TARGETS = self.root / "runtime.json"
        self.backend.start = AsyncMock(return_value=True)
        self.backend.run = AsyncMock(return_value=True)
        self.backend.stop = AsyncMock()
        self.plugin = self.backend.Plugin()

    async def test_default_enable_reload_disable(self):
        await self.plugin._main()
        self.backend.start.assert_not_called()
        self.assertEqual((await self.plugin.status())["state"], "off")
        self.assertEqual(await self.plugin.set_enabled(True), "idle")
        (self.root / "status").write_text('{"state":"paused","apps":["XStreaming"]}')
        self.assertEqual((await self.plugin.status())["state"], "paused")
        await self.plugin._unload()
        self.backend.stop.assert_awaited_once()
        await self.plugin._main()
        self.assertEqual(self.backend.start.await_count, 2)
        self.assertEqual(await self.plugin.set_enabled(False), "off")
        self.assertFalse(self.backend.ENABLED.exists())
        self.assertEqual(self.backend.stop.await_count, 2)

    async def test_failed_start_and_invalid_input(self):
        await self.plugin._main()
        with self.assertRaises(ValueError):
            await self.plugin.set_enabled("yes")
        self.backend.start.assert_not_called()
        self.backend.start.return_value = False
        self.assertEqual(await self.plugin.set_enabled(True), "error")
        self.assertFalse(self.backend.ENABLED.exists())

    async def test_app_selection_persists_and_updates_live(self):
        self.backend.ENABLED.touch()
        await self.plugin._main()
        self.assertEqual(await self.plugin.get_apps(),
                         {"xstreaming": True, "moonlight": False, "custom": []})
        choices = {"xstreaming": False, "moonlight": True, "custom": ["Test Game", "Test Game"]}
        result = await self.plugin.set_apps(choices)
        self.assertEqual(result["custom"], ["Test Game"])
        self.assertEqual(self.backend.SETTINGS.read_bytes(), self.backend.TARGETS.read_bytes())
        self.backend.start.assert_awaited_once()
        self.backend.stop.assert_not_awaited()
        await self.plugin._unload()
        await self.plugin._main()
        self.assertEqual(await self.plugin.get_apps(), result)

    async def test_invalid_and_empty_app_selection(self):
        await self.plugin._main()
        empty = {"xstreaming": False, "moonlight": False, "custom": []}
        await self.plugin.set_apps(empty)
        for bad in [None, {}, {**empty, "moonlight": 1}, {**empty, "unknown": True},
                    *({**empty, "custom": names} for names in (
                        "program", [12], ["../app"], ["Moonlight"], ["xstreaming"],
                        ["hello\nworld"], ["a" * 129], ["a"] * 33))]:
            with self.assertRaises(ValueError):
                await self.plugin.set_apps(bad)
        self.assertEqual(await self.plugin.get_apps(), empty)
        self.assertFalse(self.backend.TARGETS.exists())
