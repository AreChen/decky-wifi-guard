"""No system bus, privileges, or live Wi-Fi required."""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

with patch.dict(sys.modules, {"dbus": MagicMock()}):
    import guard


class Link:
    owner = ":1.23"
    value = '"simple:30:-65:300"'
    path = "/active"

    def current(self):
        return self.path

    def read(self, path):
        return self.value

    def write(self, path, value):
        self.value = '"' + value + '"'


class GuardTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.link = Link()
        files = patch.multiple(guard, STATE=self.base / "saved", STATUS=self.base / "status")
        files.start()
        self.addCleanup(files.stop)

    def test_pause_and_restore(self):
        self.assertTrue(guard.pause(self.link, self.link.path))
        self.assertEqual(self.link.value, '""')
        guard.restore(self.link)
        self.assertEqual(self.link.value, Link.value)
        self.assertFalse(guard.STATE.exists())

    def test_external_change(self):
        guard.pause(self.link, self.link.path)
        self.link.value = '"other"'
        guard.restore(self.link)
        self.assertEqual(self.link.value, '"other"')

    def test_replaced_owner(self):
        guard.pause(self.link, self.link.path)
        self.link.owner = ":1.24"
        guard.restore(self.link)
        self.assertEqual(self.link.value, '""')

    def test_unknown_and_already_disabled(self):
        for self.link.value in ('', '""', '"learn:example"', '"simple:bad"'):
            self.assertFalse(guard.pause(self.link, self.link.path))
            self.assertFalse(guard.STATE.exists())

    def test_ignores_other_sockets(self):
        folder = self.base / "net"
        folder.mkdir()
        data = ["header"]
        for i, (addr, port, state, uid) in enumerate([
            ("0100007F", 2200, "07", 42), ("00000000", 2200, "07", 42),
            ("FB0000E0", 5353, "07", 42), ("0101A8C0", 2300, "01", 42),
            ("0101A8C0", 2200, "07", 43), ("0101A8C0", 25000, "07", 42)
        ]):
            data.append(f"1: {addr}:{port:04X} 0:0 {state} 0 0 0 {uid} 0 {i}")
        (folder / "udp").write_text("\n".join(data))
        self.assertEqual(guard.stream_sockets(42, self.base), {"socket:[5]"})

    def test_connect_disconnect_reconnect(self):
        states = []
        def sample(_):
            states.append(guard.STATUS.read_text())
            if len(states) == 5:
                raise InterruptedError
        with patch.object(guard, "streaming", side_effect=[True, True, False, True, True]), \
                patch.object(guard, "Connection", return_value=self.link), \
                patch.object(guard.Path, "exists", autospec=True,
                             side_effect=lambda path: path.is_file() or path.name == "42"), \
                patch.object(guard.time, "sleep", side_effect=sample):
            with self.assertRaises(InterruptedError):
                guard.watch(42, 42)
        self.assertEqual(states, ["idle", "paused", "idle", "idle", "paused"])


if __name__ == "__main__":
    unittest.main()
