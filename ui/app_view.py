"""Главное окно «Power On After Power Loss» (PySide6/Qt).

Утилита для Windows Server 2016: включает параметр BIOS/UEFI
«включать сервер после пропадания питания» (AC Power Loss / Restore on
AC Power Loss).

Структура окна:
  ┌ Шапка: иконка · Power On After Power Loss · v1.0.0                ┐
  ├ Сервер: производитель/модель/BIOS                                 ┤
  ├ БОЛЬШОЙ СТАТУС: «Включено» / «Выключено» / «Недоступно»          ┤
  ├ ДЕТАЛИ: источник, значение, как читалось                          ┤
  ├ ПРИЧИНА / РЕКОМЕНДАЦИИ (если выключено или не удалось прочитать) │
  └ Кнопки: [⟳ Проверить] [✓ Включить] [Копировать отчёт]            ┘
"""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import Qt, Signal, QObject
from PySide6.QtGui import QIcon, QClipboard
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QTextEdit, QFrame, QMessageBox,
)

from core import power

APP_TITLE = "Power On After Power Loss"
APP_VERSION = "1.1.0"


class Bridge(QObject):
    done = Signal(object)          # Diagnosis
    fix_done = Signal(bool, str)   # ok, message


class MainWindow(QMainWindow):
    CTRL_H = 34

    def __init__(self) -> None:
        super().__init__()
        self.bridge = Bridge()
        self.bridge.done.connect(self._on_diag)
        self.bridge.fix_done.connect(self._on_fix_done)
        self._diag: power.Diagnosis | None = None
        self._build_ui()
        self.check_now()

    # ------------------------------------------------------------------ #
    def _btn(self, text: str, primary: bool = False) -> QPushButton:
        b = QPushButton(text)
        b.setFixedHeight(self.CTRL_H)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        if primary:
            b.setStyleSheet(
                "QPushButton { background: #1e88e5; color: white; border: none;"
                " border-radius: 6px; padding: 0 14px; font-size: 13px; font-weight: 600; }"
                "QPushButton:hover { background: #1976d2; }"
                "QPushButton:disabled { background: #b0bec5; }"
            )
        else:
            b.setStyleSheet(
                "QPushButton { background: transparent;"
                " border: 1px solid rgba(0,0,0,0.2); border-radius: 6px;"
                " padding: 0 14px; font-size: 13px; }"
                "QPushButton:hover { background: rgba(0,0,0,0.05); }"
                "QPushButton:disabled { color: #aaa; }"
            )
        return b

    def _card(self, widget: QWidget) -> QFrame:
        fr = QFrame()
        fr.setStyleSheet(
            "QFrame { background: rgba(0,0,0,0.035);"
            " border: 1px solid rgba(0,0,0,0.08); border-radius: 10px; }"
        )
        v = QVBoxLayout(fr)
        v.setContentsMargins(14, 10, 14, 10)
        v.setSpacing(8)
        v.addWidget(widget)
        return fr

    def _build_ui(self) -> None:
        self.setWindowTitle(f"{APP_TITLE} {APP_VERSION}")
        self.resize(900, 720)
        self.setMinimumSize(720, 560)
        ico = Path(__file__).resolve().parent.parent / "assets" / "icon.ico"
        if not ico.is_file():
            ico = Path(__file__).resolve().parent.parent / "assets" / "icon.png"
        if ico.is_file():
            self.setWindowIcon(QIcon(str(ico)))

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # шапка
        header = QWidget()
        hlay = QHBoxLayout(header)
        hlay.setContentsMargins(16, 10, 16, 10)
        hlay.setSpacing(10)
        ic = QLabel("⚡")
        ic.setStyleSheet("font-size: 20px;")
        title = QLabel(APP_TITLE)
        title.setStyleSheet("font-size: 17px; font-weight: 600;")
        ver = QLabel(f"v{APP_VERSION}")
        ver.setStyleSheet("font-size: 12px; color: #999;")
        hlay.addWidget(ic)
        hlay.addWidget(title)
        hlay.addWidget(ver)
        hlay.addStretch(1)
        root.addWidget(header)

        body = QVBoxLayout()
        body.setContentsMargins(16, 8, 16, 12)
        body.setSpacing(10)
        root.addLayout(body, 1)

        # информация о сервере
        self.vendor_label = QLabel("Определяю производителя…")
        self.vendor_label.setStyleSheet("font-size: 13px; color: #555;")
        body.addWidget(self._card(self.vendor_label))

        # большой статус
        self.status_label = QLabel("Проверяю параметр…")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setStyleSheet(
            "font-size: 20px; font-weight: 700; padding: 14px;"
            " background: rgba(0,0,0,0.03); border-radius: 10px;"
        )
        body.addWidget(self.status_label)

        self.status_sub = QLabel("")
        self.status_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_sub.setStyleSheet("font-size: 13px; color: #777;")
        body.addWidget(self.status_sub)

        # причины/рекомендации
        self.detail_view = QTextEdit()
        self.detail_view.setReadOnly(True)
        self.detail_view.setStyleSheet("font-size: 13px; background: transparent;")
        self.detail_view.setMinimumHeight(220)
        body.addWidget(self._card(self.detail_view), 1)

        # кнопки
        btns = QHBoxLayout()
        btns.setSpacing(8)
        self.check_btn = self._btn("⟳ Проверить")
        self.check_btn.clicked.connect(self.check_now)
        self.fix_btn = self._btn("✓ Включить", primary=True)
        self.fix_btn.clicked.connect(self.on_fix)
        self.copy_btn = self._btn("Копировать отчёт")
        self.copy_btn.clicked.connect(self.on_copy_report)
        btns.addWidget(self.check_btn)
        btns.addWidget(self.fix_btn)
        btns.addStretch(1)
        btns.addWidget(self.copy_btn)
        body.addLayout(btns)

    # ------------------------------------------------------------------ #
    def check_now(self) -> None:
        self.check_btn.setEnabled(False)
        self.fix_btn.setEnabled(False)
        self.status_label.setText("Проверяю параметр…")
        self.status_sub.setText("")

        def work():
            try:
                d = power.diagnose()
            except Exception as exc:  # noqa: BLE001
                d = power.Diagnosis(
                    vendor=power.Vendor(),
                    state=power.SettingState(error=str(exc)),
                    reasons=[f"Ошибка проверки: {exc}"],
                    recommendations=[],
                    admin=power.is_admin(),
                )
            self.bridge.done.emit(d)

        threading.Thread(target=work, daemon=True).start()

    def _on_diag(self, d: power.Diagnosis) -> None:
        self._diag = d
        self.check_btn.setEnabled(True)

        v = d.vendor
        vtxt = f"{v.manufacturer or '—'}  {v.model or ''}".strip()
        if v.bios_version:
            vtxt += f"  ·  BIOS {v.bios_version}"
        vtxt += f"  ·  семейство: {v.family}"
        if v.is_server:
            vtxt += "  (сервер)"
        self.vendor_label.setText(vtxt)

        st = d.state
        if st.found and st.enabled is True:
            self.status_label.setText("🟢 Включено — сервер поднимется после пропадания питания")
            self.status_label.setStyleSheet(
                "font-size: 18px; font-weight: 700; padding: 14px;"
                " color: #1b5e20; background: rgba(76,175,80,0.12);"
                " border-radius: 10px;"
            )
            self.status_sub.setText(f"Источник: {st.source} · значение: {st.value}")
            self.fix_btn.setEnabled(False)
        elif st.found and st.enabled is False:
            self.status_label.setText("🔴 Выключено — сервер НЕ включится после потери питания")
            self.status_label.setStyleSheet(
                "font-size: 18px; font-weight: 700; padding: 14px;"
                " color: #b71c1c; background: rgba(244,67,54,0.12);"
                " border-radius: 10px;"
            )
            self.status_sub.setText(f"Источник: {st.source} · значение: {st.value}")
            self.fix_btn.setEnabled(bool(st.can_change))
        else:
            self.status_label.setText("⚠ Не удалось прочитать параметр")
            self.status_label.setStyleSheet(
                "font-size: 18px; font-weight: 700; padding: 14px;"
                " color: #e65100; background: rgba(255,152,0,0.12);"
                " border-radius: 10px;"
            )
            self.status_sub.setText(st.error or "")
            self.fix_btn.setEnabled(bool(st.can_change))

        text = ""
        if st.how:
            text += f"Как проверялось: {st.how}\n"
        if st.source:
            text += f"Источник: {st.source}\n"
        if d.reasons:
            text += "\nПРИЧИНЫ:\n"
            for i, r in enumerate(d.reasons, 1):
                text += f"  {i}. {r}\n"
        if d.recommendations:
            text += "\nРЕКОМЕНДАЦИИ:\n"
            for i, r in enumerate(d.recommendations, 1):
                text += f"  {i}. {r}\n"
        if not text.strip():
            text = "Параметр включён — сервер поднимется сам."
        self.detail_view.setPlainText(text)

    # ------------------------------------------------------------------ #
    def on_fix(self) -> None:
        d = self._diag
        if not d or not d.state.can_change:
            QMessageBox.information(
                self, APP_TITLE,
                "Автоматически изменить параметр на этом оборудовании нельзя.\n"
                "Смотрите рекомендации в окне (BIOS Setup / iDRAC / iLO / ipmitool).",
            )
            return
        if not d.admin:
            QMessageBox.warning(
                self, "Нужны права администратора",
                "Запустите утилиту правой кнопкой → «Запуск от имени "
                "администратора», затем нажмите «Включить».",
            )
            return
        self.fix_btn.setEnabled(False)
        self.status_label.setText("Применяю настройку…")

        def work():
            ok, msg = power.write_state(d.vendor, "On")
            self.bridge.fix_done.emit(ok, msg)

        threading.Thread(target=work, daemon=True).start()

    def _on_fix_done(self, ok: bool, msg: str) -> None:
        self.fix_btn.setEnabled(True)
        QMessageBox.information(
            self, APP_TITLE,
            ("Настройка применена: Power On после потери питания.\n\n"
             if ok else "Не удалось применить:\n\n") + msg,
        )
        self.check_now()

    # ------------------------------------------------------------------ #
    def on_copy_report(self) -> None:
        lines = [f"{APP_TITLE} {APP_VERSION}", ""]
        d = self._diag
        if d:
            v, st = d.vendor, d.state
            lines += [
                f"Производитель: {v.manufacturer} / {v.model} / BIOS {v.bios_version}",
                f"Семейство: {v.family} (сервер: {v.is_server})",
                f"Найдено: {st.found} | Включено: {st.enabled} | "
                f"Значение: {st.value} | Источник: {st.source}",
                f"Можно изменить: {st.can_change}",
                "",
                "Причины:",
                *[f"  - {r}" for r in d.reasons],
                "",
                "Рекомендации:",
                *[f"  - {r}" for r in d.recommendations],
            ]
        QApplication.clipboard().setText("\n".join(lines))
        QMessageBox.information(self, APP_TITLE, "Отчёт скопирован в буфер.")


def main() -> int:
    import sys
    app = QApplication(sys.argv)
    app.setApplicationName(APP_TITLE)
    app.setOrganizationName("Aleks")
    w = MainWindow()
    w.show()
    return app.exec()
