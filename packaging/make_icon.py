"""Write the app icon as a .ico file: python packaging/make_icon.py <out.ico>"""

import sys

from PySide6.QtGui import QGuiApplication

from spinclicker.ui.theme import write_ico

app = QGuiApplication(sys.argv[:1])
write_ico(sys.argv[1])
