# PyInstaller spec: SpinClicker.exe (one file) on Windows, SpinClicker.app on macOS,
# without the Qt parts the app never loads. Needs build/spinclicker.ico or .icns
# (packaging/make_icon.py writes them).
import re
import sys
from pathlib import Path, PurePath

ROOT = Path(SPECPATH).parent
VERSION = re.search(r'__version__ = "(.+?)"', (ROOT / "spinclicker" / "__init__.py").read_text()).group(1)
MACOS = sys.platform == "darwin"

# Pieces a widgets-only, offline app never loads (Windows and macOS file names).
DROP = (
    "opengl32sw.dll",  # software OpenGL fallback
    "qt6network", "qtnetwork", "libssl", "libcrypto",  # no networking
    "qt6pdf", "qt6svg", "qtpdf", "qtsvg",  # only needed by the image plugins below
    "/plugins/imageformats/", "/plugins/iconengines/",  # the icon is drawn in code
    "/plugins/tls/", "/plugins/networkinformation/", "/plugins/generic/", "/plugins/styles/",
    "qdirect2d", "qminimal", "qoffscreen",  # only the qwindows / qcocoa platform plugin is used
    "/translations/",
)


def keep(toc):
    return [entry for entry in toc if not any(d in PurePath(entry[0]).as_posix().lower() for d in DROP)]


a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT)],
    excludes=["tkinter", "unittest", "pydoc", "ssl", "_ssl", "_hashlib", "PySide6.QtNetwork"],
)
a.binaries = keep(a.binaries)
a.datas = keep(a.datas)
pyz = PYZ(a.pure)

if MACOS:
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="SpinClicker", console=False, upx=False)
    coll = COLLECT(exe, a.binaries, a.datas, name="SpinClicker", upx=False)
    app = BUNDLE(
        coll,
        name="SpinClicker.app",
        icon=str(ROOT / "build" / "spinclicker.icns"),
        bundle_identifier="io.github.saulul.spinclicker",
        version=VERSION,
        info_plist={
            "CFBundleDisplayName": "SpinClicker",
            "LSMinimumSystemVersion": "12.0",
            "LSApplicationCategoryType": "public.app-category.utilities",
            "NSHighResolutionCapable": True,
        },
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name="SpinClicker",
        icon=str(ROOT / "build" / "spinclicker.ico"),
        console=False,
        upx=False,
    )
