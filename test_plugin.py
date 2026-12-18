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
        spec = spec_from_file_location("plugin_test", Path(__file__).with_name("main.py"))
        self.backend = module_from_spec(spec)
        with patch.dict(sys.modules, {"decky": MagicMock(), "pwd": MagicMock()}), \
                patch.dict(os.environ, {"DECKY_PLUGIN_SETTINGS_DIR": temp.name}):
            spec.loader.exec_module(self.backend)
        self.backend.ROOT = self.root
        self.backend.start = AsyncMock(return_value=True)
        self.backend.run = AsyncMock(return_value=True)
        self.backend.stop = AsyncMock()
        self.plugin = self.backend.Plugin()

    async def test_default_enable_reload_disable(self):
        await self.plugin._main()
        self.backend.start.assert_not_called()
        self.assertEqual(await self.plugin.status(), "off")
        self.assertEqual(await self.plugin.set_enabled(True), "idle")
        (self.root / "status").write_text("paused")
        self.assertEqual(await self.plugin.status(), "paused")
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
