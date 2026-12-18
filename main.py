"""Decky backend. No network identifiers or shell arguments come from the UI."""
import asyncio
import os
from pathlib import Path
import pwd
import shutil

import decky

ROOT = Path("/run/decky-wifi-guard")
UNIT = "decky-wifi-guard.service"
ENABLED = Path(os.environ["DECKY_PLUGIN_SETTINGS_DIR"]) / "enabled"
HELPER = ROOT / "guard.py"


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
    uid = pwd.getpwnam(os.environ["DECKY_USER"]).pw_uid
    if uid == 0:
        raise ValueError("Expected an unprivileged Steam user")
    await stop()
    ROOT.mkdir(mode=0o700, exist_ok=True)
    if ROOT.is_symlink() or ROOT.stat().st_uid or ROOT.stat().st_mode & 0o077:
        raise PermissionError("Unsafe runtime directory")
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
        await stop()
        HELPER.unlink(missing_ok=True)

    async def status(self):
        if not ENABLED.exists():
            return "off"
        try:
            state = (ROOT / "status").read_text().strip()
            if state and await run("/usr/bin/systemctl", "is-active", "--quiet", UNIT):
                return state
        except FileNotFoundError:
            pass
        return "error"

    async def set_enabled(self, value: bool):
        if type(value) is not bool:
            raise ValueError("Expected a boolean")
        async with self.lock:
            if value:
                if not await start():
                    return "error"
                ENABLED.touch(exist_ok=True)
                return "idle"
            await stop()
            ENABLED.unlink(missing_ok=True)
            return "off"
