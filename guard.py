"""Host-side lease for the current NetworkManager Wi-Fi connection only."""
import ipaddress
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
TARGETS = STATE.with_name("apps.json")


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


def address_of(raw):
    # /proc/net/udp6 stores four native-endian 32-bit words.
    packed = b"".join(int(raw[i:i+8], 16).to_bytes(4, sys.byteorder)
                      for i in range(0, len(raw), 8))
    address = ipaddress.ip_address(packed)
    return getattr(address, "ipv4_mapped", None) or address


def stream_sockets(uid, proc):
    """Return candidate socket inodes for WebRTC and Moonlight respectively."""
    webrtc, moonlight = set(), set()
    for table in ("udp", "udp6"):
        try:
            rows = (proc / "net" / table).read_text().splitlines()[1:]
        except FileNotFoundError:
            continue
        for row in rows:
            fields = row.split()
            if len(fields) < 10 or fields[7] != str(uid) or fields[3] not in ("01", "07"):
                continue
            local, port = fields[1].split(":")
            remote, peer = fields[2].split(":")
            if int(port, 16) < 1024 or int(port, 16) in (1900, 5353) or int(peer, 16) in (53, 1900, 5353):
                continue
            addr, dest = address_of(local), address_of(remote)
            if any(a.is_loopback or a.is_multicast for a in (addr, dest)):
                continue
            inode = "socket:[" + fields[9] + "]"
            moonlight.add(inode)
            if fields[3] == "07" and not addr.is_unspecified:
                webrtc.add(inode)
    return webrtc, moonlight


def socket_match(pid, candidates, minimum):
    if len(candidates) < minimum:
        return False
    found = set()
    for fd in (pid / "fd").iterdir():
        try:
            inode = os.readlink(fd)
        except OSError:
            continue
        if inode in candidates:
            found.add(inode)
            if len(found) >= minimum:
                return True
    return False


def matching_apps(uid, targets, proc=Path("/proc")):
    custom = set(targets["custom"])
    if not (custom or targets["xstreaming"] or targets["moonlight"]):
        return []
    sockets = None
    matches = set()
    for pid in proc.iterdir():
        if not pid.name.isdecimal():
            continue
        try:
            if pid.stat().st_uid != uid:
                continue
            exe = Path(os.readlink(pid / "exe")).name
            if exe in custom:
                matches.add(exe)
            if targets["xstreaming"] and exe.lower() == "xstreaming":
                if (pid / "comm").read_text().strip().lower() != "xstreaming":
                    continue
                sockets = sockets or stream_sockets(uid, proc)
                if socket_match(pid, sockets[0], 1):
                    matches.add("XStreaming")
            elif targets["moonlight"] and exe.lower() in ("moonlight", "moonlight-qt"):
                # Moonlight binds separate audio and video sockets. A discovery
                # listener or a single STUN probe on the host list is insufficient.
                sockets = sockets or stream_sockets(uid, proc)
                if socket_match(pid, sockets[1], 2):
                    matches.add("Moonlight")
        except (OSError, UnicodeError):
            continue  # A process or descriptor can disappear during inspection.
    return sorted(matches)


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
    status = {"state": "idle"}
    previous = set()
    while Path("/proc", str(parent)).exists():
        targets = json.loads(TARGETS.read_text())
        apps = matching_apps(uid, targets)
        confirmed = bool(previous.intersection(apps))
        previous = set(apps)
        if active:
            if not apps or link.current() != active:
                restore(link)
                active = None
            elif link.read(active) not in ('""', ''):
                # Respect an external policy change for the rest of this stream.
                restore(link)
                active = None
        if confirmed and status["state"] == "idle":
            link = Connection(dbus.SystemBus())
            path = link.current()
            if path and pause(link, path):
                active = path
        state = "paused" if active else ("unavailable" if confirmed else "idle")
        result = {"state": state, "apps": apps if state != "idle" else []}
        if result != status:
            tmp = STATUS.with_suffix(".tmp")
            tmp.write_text(json.dumps(result))
            tmp.replace(STATUS)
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
