"""No system bus, privileges, or live Wi-Fi required."""
import json
import os
import shutil
import socket
import subprocess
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
        files = patch.multiple(guard, STATE=self.base / "saved", STATUS=self.base / "status",
                               TARGETS=self.base / "apps.json")
        files.start()
        guard.TARGETS.write_text('{"moonlight":true,"xstreaming":true,"custom":[]}')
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
            data.append(f"1: {addr}:{port:04X} 00000000:0000 {state} 0 0 0 {uid} 0 {i}")
        (folder / "udp").write_text("\n".join(data))
        web, moon = guard.stream_sockets(42, self.base)
        self.assertEqual(web, {"socket:[5]"})
        self.assertEqual(moon, {"socket:[1]", "socket:[3]", "socket:[5]"})

    def test_connect_disconnect_reconnect(self):
        states = []
        def sample(_):
            states.append(json.loads(guard.STATUS.read_text())["state"])
            if len(states) == 5:
                raise InterruptedError
        with patch.object(guard, "matching_apps", side_effect=[["X"]] * 2 + [[]] + [["M"]] * 2), \
                patch.object(guard, "Connection", return_value=self.link), \
                patch.object(guard.Path, "exists", autospec=True,
                             side_effect=lambda path: path.is_file() or path.name == "42"), \
                patch.object(guard.time, "sleep", side_effect=sample):
            with self.assertRaises(InterruptedError):
                guard.watch(42, 42)
        self.assertEqual(states, ["idle", "paused", "idle", "idle", "paused"])

    def test_overlapping_and_deselect(self):
        states = []
        choices = [["A"], ["A"], ["A", "B"], ["B"], []]

        def sample(_):
            states.append(json.loads(guard.STATUS.read_text()))
            if len(states) == len(choices):
                raise InterruptedError

        with patch.object(guard, "matching_apps", side_effect=choices), \
                patch.object(guard, "Connection", return_value=self.link), \
                patch.object(guard.Path, "exists", autospec=True,
                             side_effect=lambda path: path.is_file() or path.name == "42"), \
                patch.object(guard.time, "sleep", side_effect=sample), \
                patch.object(self.link, "write", wraps=self.link.write) as write:
            with self.assertRaises(InterruptedError):
                guard.watch(42, 42)
        self.assertEqual([s["state"] for s in states], ["idle", "paused", "paused", "paused", "idle"])
        self.assertEqual(states[2]["apps"], ["A", "B"])
        self.assertEqual(write.call_count, 2)
        self.assertEqual(self.link.value, Link.value)

    def test_moonlight_needs_two_distinct_sockets_in_one_process(self):
        fds = self.base / "fd"
        fds.mkdir()
        for name in ("1", "2"):
            (fds / name).touch()
        candidates = {"socket:[1]", "socket:[2]"}
        with patch.object(os, "readlink", return_value="socket:[1]"):
            self.assertFalse(guard.socket_match(self.base, candidates, 2))
        with patch.object(os, "readlink", side_effect=sorted(candidates)):
            self.assertTrue(guard.socket_match(self.base, candidates, 2))

    @unittest.skipUnless(sys.platform.startswith("linux"), "uses real Linux /proc")
    def test_local_process_and_udp_lifecycle(self):
        # Local test clients, no game server or external traffic required.
        clients = {}
        for name in ["Moonlight", "XStreaming", "Example Game 123456789"]:
            path = self.base / name
            shutil.copy2(sys.executable, path)
            proc = subprocess.Popen([path, "-u", "-c", """
import sys, socket
sockets = []
for line in sys.stdin:
    if line.strip() == "close":
        for sock in sockets:
            sock.close()
        sockets.clear()
    else:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind((line.strip(), 0))
        sockets.append(sock)
    print("ready")
"""], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            clients[name] = proc
            self.addCleanup(proc.__exit__, None, None, None)

        def send(name, cmd):
            client = clients[name]
            client.stdin.write(cmd + "\n")
            client.stdin.flush()
            self.assertEqual(client.stdout.readline().strip(), "ready")

        targets = {"moonlight": True, "xstreaming": True, "custom": []}
        matches = lambda: guard.matching_apps(os.getuid(), targets)
        send("Moonlight", "0.0.0.0")
        send("Moonlight", "127.0.0.1")
        self.assertEqual(matches(), [])
        send("Moonlight", "0.0.0.0")
        self.assertEqual(matches(), ["Moonlight"])
        targets["moonlight"] = False
        self.assertEqual(matches(), [])
        targets["moonlight"] = True
        send("Moonlight", "close")
        self.assertEqual(matches(), [])
        send("XStreaming", "0.0.0.0")
        self.assertEqual(matches(), [])
        address = socket.gethostbyname(socket.gethostname())
        if address.startswith("127."):
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
                route.connect(("192.0.2.1", 9))
                address = route.getsockname()[0]
        send("XStreaming", address)
        self.assertEqual(matches(), ["XStreaming"])
        custom = "Example Game 123456789"
        targets["custom"] = [custom]
        self.assertEqual(matches(), [custom, "XStreaming"])
        send("XStreaming", "close")
        self.assertEqual(matches(), [custom])
        self.assertEqual(guard.matching_apps(os.getuid() + 1, targets), [])
        clients[custom].terminate()
        clients[custom].wait(timeout=5)
        self.assertEqual(matches(), [])


if __name__ == "__main__":
    unittest.main()
