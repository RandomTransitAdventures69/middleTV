"""Directional, on-screen text entry for systems without a detected keyboard."""

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QInputDevice
from PySide6.QtWidgets import (
    QApplication, QDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QVBoxLayout,
)

from core.config import load_settings
from core.theme import app_stylesheet


def physical_keyboard_available():
    try:
        return any(device.type() == QInputDevice.DeviceType.Keyboard for device in QInputDevice.devices())
    except (AttributeError, RuntimeError):
        return False


class VirtualKeyboardDialog(QDialog):
    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self.setWindowTitle("On-screen keyboard")
        self.setMinimumSize(680, 460)
        self.shifted = False
        self.symbols = False
        root = QVBoxLayout(self)
        root.addWidget(QLabel("Enter text using the directional controls"))
        self.edit = QLineEdit(text)
        self.edit.setMinimumHeight(52)
        root.addWidget(self.edit)
        self.keys = QGridLayout()
        self.key_buttons = []
        self._populate_keys()
        root.addLayout(self.keys)
        controls = QHBoxLayout()
        self.shift_button = QPushButton("Shift")
        self.shift_button.clicked.connect(self.toggle_shift)
        self.symbol_button = QPushButton("123 / ABC")
        self.symbol_button.clicked.connect(self.toggle_symbols)
        backspace = QPushButton("Backspace")
        backspace.clicked.connect(self.edit.backspace)
        space = QPushButton("Space")
        space.clicked.connect(lambda: self.edit.insert(" "))
        enter = QPushButton("Enter")
        enter.clicked.connect(self.accept)
        for button in (self.shift_button, self.symbol_button, backspace, space, enter):
            button.setMinimumHeight(48)
            controls.addWidget(button)
        root.addLayout(controls)
        self.setStyleSheet(app_stylesheet(load_settings().get("ui_theme", "modern")))

    def _populate_keys(self):
        while self.keys.count():
            item = self.keys.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        layout = "1234567890" if self.symbols else "qwertyuiopasdfghjklzxcvbnm"
        rows = [layout[:10], layout[10:19], layout[19:]]
        for row_index, row in enumerate(rows):
            for column, char in enumerate(row):
                value = char.upper() if self.shifted else char
                button = QPushButton(value)
                button.setMinimumSize(48, 50)
                button.clicked.connect(lambda _checked=False, key=value: self.edit.insert(key))
                self.keys.addWidget(button, row_index, column)
                self.key_buttons.append(button)
        if self.symbols:
            extra = ".,!?-_'@#$%&*()+/:;"
            for column, char in enumerate(extra):
                button = QPushButton(char)
                button.setMinimumSize(42, 48)
                button.clicked.connect(lambda _checked=False, key=char: self.edit.insert(key))
                self.keys.addWidget(button, 3, column % 10)
                self.key_buttons.append(button)
        if self.key_buttons:
            self.key_buttons[0].setFocus()

    def toggle_shift(self):
        self.shifted = not self.shifted
        self._populate_keys()

    def toggle_symbols(self):
        self.symbols = not self.symbols
        self._populate_keys()


class VirtualKeyboardController(QObject):
    """Opens the on-screen editor on focus only when no physical keyboard exists."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._opening = False

    def eventFilter(self, obj, event):
        if (
            event.type() == QEvent.Type.FocusIn
            and isinstance(obj, QLineEdit)
            and not self._opening
            and not physical_keyboard_available()
            and load_settings().get("keyboard", True)
        ):
            self._opening = True
            QTimer.singleShot(0, lambda field=obj: self._edit_field(field))
        return False

    def _edit_field(self, field):
        if not field or not field.isVisible():
            self._opening = False
            return
        dialog = VirtualKeyboardDialog(field.text(), QApplication.activeWindow())
        if dialog.exec() == QDialog.DialogCode.Accepted:
            field.setText(dialog.edit.text())
        field.setFocus()
        self._opening = False
