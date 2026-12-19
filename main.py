"""Decky backend. No network identifiers or shell arguments come from the UI."""
import asyncio
import json
import os
from pathlib import Path
import pwd
import shutil
import stat
import tempfile

import decky

ROOT = Path("/run/decky-wifi-guard")
UNIT = "decky-wifi-guard.service"
ENABLED = Path(os.environ["DECKY_PLUGIN_SETTINGS_DIR"]) / "enabled"
HELPER = ROOT / "guard.py"
SETTINGS = ENABLED.with_name("apps.json")
TARGETS = ROOT / "apps.json"
MAX_CUSTOM = 32


def valid_name(name):
    return (isinstance(name, str) and name and len(name) <= 128 and name.isprintable()
            and name == name.strip() and "/" not in name and name not in (".", "..")
            and name.lower() not in ("xstreaming", "moonlight", "moonlight-qt"))


def validate(value):
    if (not isinstance(value, dict) or set(value) != {"xstreaming", "moonlight", "custom"}
            or type(value["xstreaming"]) is not bool or type(value["moonlight"]) is not bool
            or not isinstance(value["custom"], list) or len(value["custom"]) > MAX_CUSTOM
            or not all(valid_name(name) for name in value["custom"])):
        raise ValueError("Invalid app selection")
    return {**value, "custom": sorted(set(value["custom"]), key=str.casefold)}


def load_targets():
    flags = os.O_RDONLY
    if os.name == "posix":
        flags |= os.O_NOFOLLOW | os.O_NONBLOCK
    try:
        fd = os.open(SETTINGS, flags)
    except FileNotFoundError:
        # Upgrading an enabled v0.1 installation must not protect new apps.
        return {"xstreaming": True, "moonlight": False, "custom": []}
    with os.fdopen(fd, encoding="utf-8") as source:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("Expected an app settings file")
        return validate(json.loads(source.read(65536)))


def write_json(path, value):
    tmp = tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False)
    try:
        with tmp:
            json.dump(value, tmp)
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def steam_uid():
    uid = pwd.getpwnam(os.environ["DECKY_USER"]).pw_uid
    if uid == 0:
        raise ValueError("Expected an unprivileged Steam user")
    return uid


def executables(uid, proc=Path("/proc")):
    # Only return basenames, never command lines, paths or environment variables.
    names = set()
    for pid in proc.iterdir():
        if not pid.name.isdecimal():
            continue
        try:
            if pid.stat().st_uid == uid:
                name = Path(os.readlink(pid / "exe")).name
                if valid_name(name) and not name.endswith(" (deleted)"):
                    names.add(name)
        except OSError:
            continue
    return sorted(names, key=str.casefold)


async def run(*args):
    process = await asyncio.create_subprocess_exec(
        *args, env={"PATH": "/usr/bin:/usr/sbin", "LANG": "C"},
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
    _, errors = await process.communicate()
    if process.returncode:
        decky.logger.warning("%s: %s", args[0], errors.decode(errors="replace")[:240])
    return process.returncode == 0


async def stop():
    if ROOT.exists():
        await run("/usr/bin/systemctl", "stop", UNIT)
        if (ROOT / "previous.json").exists():
            if not await run("/usr/bin/python3", "-I", str(HELPER), "restore"):
                raise RuntimeError("Could not restore Wi-Fi scans")
        (ROOT / "status").unlink(missing_ok=True)


async def start():
    uid = steam_uid()
    await stop()
    ROOT.mkdir(mode=0o700, exist_ok=True)
    if ROOT.is_symlink() or ROOT.stat().st_uid or ROOT.stat().st_mode & 0o077:
        raise PermissionError("Unsafe runtime directory")
    write_json(TARGETS, load_targets())
    shutil.copyfile(Path(__file__).with_name("guard.py"), HELPER)
    return await run(
        "/usr/bin/systemd-run", "--collect", "--unit=" + UNIT,
        "-p", "Type=exec", "-p", "UMask=0077", "-p", "PrivateTmp=yes",
        "-p", "NoNewPrivileges=yes", "-p", "ProtectSystem=strict",
        "-p", "ProtectHome=yes", "-p", "ReadWritePaths=" + str(ROOT),
        "-p", "RestrictAddressFamilies=AF_UNIX", "-p", "PrivateDevices=yes",
        "-p", "CapabilityBoundingSet=CAP_SYS_PTRACE CAP_DAC_READ_SEARCH",
        "-p", "TimeoutStopSec=20s",
        "-p", "ExecStopPost=/usr/bin/python3 -I " + str(HELPER) + " restore",
        "/usr/bin/python3", "-I", str(HELPER), "watch", str(uid), str(os.getpid()))


class Plugin:
    async def _main(self):
        self.lock = asyncio.Lock()
        async with self.lock:
            if ENABLED.exists():
                await start()

    async def _unload(self):
        async with self.lock:
            await stop()

    async def _uninstall(self):
        ENABLED.unlink(missing_ok=True)
        SETTINGS.unlink(missing_ok=True)
        await stop()
        TARGETS.unlink(missing_ok=True)
        HELPER.unlink(missing_ok=True)

    async def get_apps(self):
        return load_targets()

    async def running_apps(self):
        return await asyncio.to_thread(executables, steam_uid())

    async def set_apps(self, value):
        choices = validate(value)
        async with self.lock:
            write_json(SETTINGS, choices)
            if ENABLED.exists() and ROOT.is_dir():
                # Atomic live reload. Do not interrupt another protected session.
                write_json(TARGETS, choices)
        return choices

    async def status(self):
        if not ENABLED.exists():
            return {"state": "off", "apps": []}
        try:
            if await run("/usr/bin/systemctl", "is-active", "--quiet", UNIT):
                if not (ROOT / "status").exists():
                    return {"state": "idle", "apps": []}
                return json.loads((ROOT / "status").read_text())
        except (OSError, ValueError):
            pass
        return {"state": "error", "apps": []}

    async def set_enabled(self, value: bool):
        if type(value) is not bool:
            raise ValueError("Expected a boolean")
        async with self.lock:
            if value:
                if not await start():
                    return "error"
                write_json(ENABLED, True)
                return "idle"
            await stop()
            ENABLED.unlink(missing_ok=True)
            return "off"
