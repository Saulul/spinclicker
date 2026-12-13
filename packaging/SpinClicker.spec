# PyInstaller spec: one-file, windowed SpinClicker.exe without the Qt parts the app never loads.
# Built by build.ps1 (needs build\spinclicker.ico, which build.ps1 writes first).
from pathlib import Path, PurePath

ROOT = Path(SPECPATH).parent

# Pieces a widgets-only, offline app never loads.
DROP = (
    "opengl32sw.dll",  # software OpenGL fallback
    "qt6network", "qtnetwork", "libssl", "libcrypto",  # no networking
    "qt6pdf", "qt6svg",  # only needed by the image plugins below
    "/plugins/imageformats/", "/plugins/iconengines/",  # the icon is drawn in code
    "/plugins/tls/", "/plugins/networkinformation/", "/plugins/generic/", "/plugins/styles/",
    "qdirect2d", "qminimal", "qoffscreen",  # only the qwindows platform plugin is used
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
