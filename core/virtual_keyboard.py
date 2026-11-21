"""Directional, on-screen text entry for systems without a detected keyboard."""

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QInputDevice
from PySide6.QtWidgets import (
    QApplication, QDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QVBoxLayout,
)

from core.config import load_config, load_settings
from core.theme import app_stylesheet


def physical_keyboard_available():
    try:
        for device in QInputDevice.devices():
            if device.type() != QInputDevice.DeviceType.Keyboard:
                continue
            name = getattr(device, "name", lambda: "")() or ""
            description = getattr(device, "description", lambda: "")() or ""
            identity = f"{name} {description}".casefold()
            if "virtual core keyboard" in identity:
                continue
            return True
    except (AttributeError, RuntimeError):
        return False
    return False


class VirtualKeyboardDialog(QDialog):
    def __init__(self, text="", parent=None, echo_mode=QLineEdit.EchoMode.Normal):
        super().__init__(parent)
        self.setWindowTitle("On-screen keyboard")
        self.setMinimumSize(680, 460)
        self.shifted = False
        self.symbols = False
        root = QVBoxLayout(self)
        root.addWidget(QLabel("Enter text using the directional controls"))
        self.edit = QLineEdit(text)
        self.edit.setEchoMode(echo_mode)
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
        back = QPushButton("Back")
        back.clicked.connect(self.reject)
        for button in (self.shift_button, self.symbol_button, backspace, space, enter, back):
            button.setMinimumHeight(48)
            controls.addWidget(button)
        root.addLayout(controls)
        config = load_config()
        self.setStyleSheet(app_stylesheet(config.get("ui_theme", "modern"), config.get("accent_color")))

    def handle_backspace(self):
        # Backspace edits the on-screen keyboard's text field even when a
        # letter/number button currently has focus.
        self.edit.backspace()
        return True

    def _populate_keys(self):
        self.key_buttons.clear()
        while self.keys.count():
            item = self.keys.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        language = load_config().get("language", "en-US").lower()
        alpha = "qwertyuiopasdfghjklzxcvbnm"
        accents = ""
        if language.startswith("fr"):
            alpha = "azertyuiopqsdfghjklmwxcvbn"
            accents = "éèàçùâêîôûëïü"
        elif language.startswith("de"):
            alpha = "qwertzuiopasdfghjklyxcvbnm"
            accents = "äöüß"
        elif language.startswith("es"):
            accents = "ñáéíóúü"
        layout = "1234567890" if self.symbols else alpha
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
            extra = ".,!?-_'@#$%&*()+/:;" + accents
            for index, char in enumerate(extra):
                button = QPushButton(char)
                button.setMinimumSize(42, 48)
                value = char.upper() if self.shifted and char.isalpha() else char
                button.setText(value)
                button.clicked.connect(lambda _checked=False, key=value: self.edit.insert(key))
                self.keys.addWidget(button, 3 + index // 10, index % 10)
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
        self._keyboard_seen = False
        self._skip_field = None

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.KeyPress:
            if isinstance(QApplication.focusWidget(), QLineEdit) and event.key() not in {
                Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Left, Qt.Key.Key_Right,
                Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Escape,
            }:
                self._keyboard_seen = True
            return False
        if event.type() == QEvent.Type.FocusIn and obj is self._skip_field:
            self._skip_field = None
            return False
        if (
            event.type() == QEvent.Type.FocusIn
            and isinstance(obj, QLineEdit)
            and not self._opening
            and not self._keyboard_seen
            and not physical_keyboard_available()
            and load_settings().get("keyboard", True)
        ):
            self._opening = True
            QTimer.singleShot(900, lambda field=obj: self._edit_field(field))
        return False

    @staticmethod
    def _field_alive(field):
        try:
            return bool(field) and field.isVisible()
        except RuntimeError:
            return False

    def _edit_field(self, field):
        if (
            not self._field_alive(field)
            or self._keyboard_seen
            or physical_keyboard_available()
        ):
            self._opening = False
            return
        dialog = VirtualKeyboardDialog(
            field.text(),
            QApplication.activeWindow(),
            field.echoMode(),
        )
        result = dialog.exec()
        # The originating field can be deleted while the modal dialog is open.
        if not self._field_alive(field):
            self._opening = False
            return
        if result == QDialog.DialogCode.Accepted:
            field.setText(dialog.edit.text())
        self._skip_field = field
        field.setFocus()
        self._opening = False
