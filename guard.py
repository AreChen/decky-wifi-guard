"""Host-side lease for the current NetworkManager Wi-Fi connection only."""
import json
import os
from pathlib import Path
import re
import sys
import time

import dbus

NM = "org.freedesktop.NetworkManager"
WPA = "fi.w1.wpa_supplicant1"
STATE = Path("/run/decky-wifi-guard/previous.json")
STATUS = STATE.with_name("status")


def get(bus, owner, path, interface, prop):
    return bus.get_object(owner, path, introspect=False).Get(
        interface, prop, dbus_interface="org.freedesktop.DBus.Properties",
        signature="ss", timeout=3)


class Connection:
    def __init__(self, bus):
        self.bus = bus
        self.owner = str(bus.get_name_owner(WPA))

    def current(self):
        # Follow only the active Wi-Fi uplink.
        nm = str(self.bus.get_name_owner(NM))
        primary = get(self.bus, nm, "/org/freedesktop/NetworkManager", NM, "PrimaryConnection")
        if primary == "/":
            return None
        devices = get(self.bus, nm, primary, NM + ".Connection.Active", "Devices")
        if len(devices) != 1 or get(self.bus, nm, devices[0], NM + ".Device", "DeviceType") != 2:
            return None
        name = get(self.bus, nm, devices[0], NM + ".Device", "Interface")
        interface = self.bus.get_object(self.owner, "/fi/w1/wpa_supplicant1",
                                        introspect=False).GetInterface(
                                            name, dbus_interface=WPA, signature="s", timeout=3)
        if get(self.bus, self.owner, interface, WPA + ".Interface", "State") != "completed":
            return None
        path = get(self.bus, self.owner, interface, WPA + ".Interface", "CurrentNetwork")
        return str(path) if path != "/" else None

    def read(self, path):
        props = get(self.bus, self.owner, path, WPA + ".Network", "Properties")
        return str(props.get("bgscan", ""))

    def write(self, path, value):
        self.bus.get_object(self.owner, path, introspect=False).Set(
            WPA + ".Network", "Properties",
            dbus.Dictionary({"bgscan": dbus.String(value)}, signature="sv", variant_level=1),
            dbus_interface="org.freedesktop.DBus.Properties", signature="ssv", timeout=3)


def restore(link):
    if not STATE.exists():
        return
    saved = json.loads(STATE.read_text())
    path = saved["path"]
    # A replacement supplicant may reuse the same object path. Never write to it.
    if link.owner == saved["owner"]:
        try:
            if link.read(path) in ('""', ''):
                link.write(path, saved["value"])
                if link.read(path) != '"' + saved["value"] + '"':
                    raise RuntimeError("Failed to restore bgscan")
                print("Restored Wi-Fi background scans", flush=True)
        except dbus.DBusException as exc:
            if exc.get_dbus_name() not in ("org.freedesktop.DBus.Error.UnknownObject",
                                           "org.freedesktop.DBus.Error.UnknownMethod"):
                raise
    STATE.unlink()


def stream_sockets(uid, proc):
    """Only WebRTC-like UDP binds. Ignore mDNS, wildcard listeners and QUIC."""
    sockets = set()
    for table in ("udp", "udp6"):
        try:
            rows = (proc / "net" / table).read_text().splitlines()[1:]
        except FileNotFoundError:
            continue
        for row in rows:
            fields = row.split()
            if len(fields) < 10 or fields[7] != str(uid) or fields[3] != "07":
                continue
            address, port = fields[1].split(":")
            if int(port, 16) < 1024 or int(port, 16) == 5353 or not int(address, 16):
                continue
            if address.endswith("00007F") or address == "00000000000000000000000001000000":
                continue
            sockets.add("socket:[" + fields[9] + "]")
    return sockets


def streaming(uid, proc=Path("/proc")):
    sockets = stream_sockets(uid, proc)
    if not sockets:
        return False
    for pid in proc.iterdir():
        if not pid.name.isdecimal():
            continue
        try:
            if pid.stat().st_uid != uid or (pid / "comm").read_text().strip().lower() != "xstreaming":
                continue
            if Path(os.readlink(pid / "exe")).name.lower() != "xstreaming":
                continue
            for fd in (pid / "fd").iterdir():
                try:
                    if os.readlink(fd) in sockets:
                        return True
                except OSError:
                    continue
        except OSError:
            continue
    return False


def pause(link, path):
    original = link.read(path)
    if not re.fullmatch(r'"simple:\d+:-?\d+:\d+"', original):
        return False
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"owner": link.owner, "path": path, "value": original[1:-1]}))
    tmp.replace(STATE)
    if link.current() != path or link.read(path) != original:
        STATE.unlink()
        return False
    link.write(path, "")
    if link.read(path) not in ('""', ''):
        raise RuntimeError("Failed to pause bgscan")
    print("Paused Wi-Fi background scans", flush=True)
    return True


def watch(uid, parent):
    link = None
    active = None
    status = None
    hits = 0
    while Path("/proc", str(parent)).exists():
        hits = min(2, hits + 1) if streaming(uid) else 0
        if active:
            if not hits or link.current() != active:
                restore(link)
                active = None
            elif link.read(active) not in ('""', ''):
                # Respect an external policy change for the rest of this stream.
                restore(link)
                active = None
        if hits == 2 and status == "idle":
            link = Connection(dbus.SystemBus())
            path = link.current()
            if path and pause(link, path):
                active = path
        result = "paused" if active else ("idle" if hits < 2 else "unavailable")
        if result != status:
            STATUS.write_text(result)
            status = result
        time.sleep(2)


def recover():
    if STATE.exists():
        restore(Connection(dbus.SystemBus()))


if __name__ == "__main__":
    try:
        recover()
        if sys.argv[1] == "watch":
            try:
                watch(int(sys.argv[2]), int(sys.argv[3]))
            finally:
                recover()
    except dbus.DBusException as error:
        sys.exit("Wi-Fi control unavailable: " + error.get_dbus_name())
