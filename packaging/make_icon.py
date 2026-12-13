"""Write the app icon: python packaging/make_icon.py build/spinclicker.ico (Windows) or .icns (macOS)."""

import subprocess
import sys
import tempfile
from pathlib import Path

from PySide6.QtGui import QGuiApplication

from spinclicker.ui.theme import icon_pixmap, write_ico

app = QGuiApplication(sys.argv[:1])
out = Path(sys.argv[1])
out.parent.mkdir(parents=True, exist_ok=True)
if out.suffix == ".icns":
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "spinclicker.iconset"
        iconset.mkdir()
        for size in (16, 32, 128, 256, 512):
            icon_pixmap(size).save(str(iconset / f"icon_{size}x{size}.png"))
            icon_pixmap(size * 2).save(str(iconset / f"icon_{size}x{size}@2x.png"))
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(out)], check=True)
else:
    write_ico(out)
