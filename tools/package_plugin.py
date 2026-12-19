"""Run after npm run build to create a ZIP for Decky Developer mode."""
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

base = Path(__file__).resolve().parents[1]
with ZipFile(base / "decky-wifi-guard.zip", "w", ZIP_DEFLATED) as archive:
    for name in ("plugin.json", "package.json", "main.py", "guard.py", "dist/index.js", "LICENSE"):
        info = ZipInfo("DeckyWifiGuard/" + name)
        info.create_system = 3
        info.external_attr = 0o100644 << 16
        archive.writestr(info, (base / name).read_bytes(), compress_type=ZIP_DEFLATED)
