"""Точка входа Power On After Power Loss.

Локальный запуск:
    ..\\.venv\\Scripts\\python.exe main.py
"""

from __future__ import annotations

import sys


def main() -> int:
    from PySide6.QtWidgets import QApplication
    from ui.app_view import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("Power On After Power Loss")
    app.setOrganizationName("Aleks")
    w = MainWindow()
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
