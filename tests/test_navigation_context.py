"""Backspace handling must follow the open app, not a single global rule."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TEST_DATA_DIRECTORY = tempfile.TemporaryDirectory(prefix="middletv-nav-tests-")
os.environ.setdefault("MIDDLETV_DATA_DIR", _TEST_DATA_DIRECTORY.name)

from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtGui import QKeyEvent  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication, QComboBox, QDialog, QLineEdit, QPlainTextEdit, QPushButton,
    QSpinBox, QWidget,
)

from core.event_filters import WindowEventFilterInstaller  # noqa: E402
from core.navigation import NavigationController  # noqa: E402
from core.virtual_keyboard import VirtualKeyboardDialog  # noqa: E402


def _backspace_event():
    return QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key_Backspace, Qt.KeyboardModifier.NoModifier,
    )


class BackRoot(QWidget):
    is_middletv_root = True

    def __init__(self):
        super().__init__()
        self.back_calls = 0

    def handle_back(self):
        self.back_calls += 1
        return True


class NavigationContextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def setUp(self):
        self.installers = []

    def tearDown(self):
        for installer in reversed(self.installers):
            installer.deleteLater()
        self.qapp.processEvents()

    def _filter(self, focus, root):
        controller = NavigationController()
        event = _backspace_event()
        with (
            mock.patch.object(QApplication, "focusWidget", return_value=focus),
            mock.patch.object(QApplication, "activeWindow", return_value=root),
            mock.patch.object(QApplication, "activePopupWidget", return_value=None),
            mock.patch.object(QApplication, "activeModalWidget", return_value=None),
        ):
            return controller.eventFilter(focus, event)

    def _install(self, window, *, show=True):
        controller = NavigationController()
        installer = WindowEventFilterInstaller([controller], self.qapp)
        installer.install_on(window)
        self.installers.append(installer)
        self.addCleanup(window.close)
        if show:
            window.show()
            window.raise_()
            window.activateWindow()
            self.qapp.processEvents()
        return controller

    def _send_backspace(self, target=None):
        widget = target or QApplication.focusWidget()
        self.assertIsNotNone(widget)
        QApplication.sendEvent(widget, _backspace_event())

    def test_backspace_in_free_text_field_remains_a_text_edit(self):
        root = BackRoot()
        field = QLineEdit(root)
        self.assertFalse(self._filter(field, root))
        self.assertEqual(root.back_calls, 0)
        root.close()

    def test_backspace_in_read_only_text_view_triggers_back_navigation(self):
        root = BackRoot()
        view = QPlainTextEdit(root)
        view.setPlainText("Details")
        view.setReadOnly(True)
        self.assertTrue(self._filter(view, root))
        self.assertEqual(root.back_calls, 1)
        root.close()

    def test_backspace_in_spinbox_field_remains_a_text_edit(self):
        root = BackRoot()
        spin = QSpinBox(root)
        spin.setValue(12)
        field = spin.lineEdit()
        self.assertIs(field.parentWidget(), spin)
        self.assertFalse(self._filter(field, root))
        self.assertEqual(root.back_calls, 0)
        root.close()

    def test_backspace_in_read_only_spinbox_triggers_back_navigation(self):
        root = BackRoot()
        spin = QSpinBox(root)
        spin.setReadOnly(True)
        self.assertTrue(self._filter(spin.lineEdit(), root))
        self.assertEqual(root.back_calls, 1)
        root.close()

    def test_clock_countdown_backspace_edits_the_field(self):
        with (
            mock.patch("apps.clock.app.TonePlayer"),
            mock.patch("apps.clock.app.ALARMS_FILE", Path(self._temp_path())),
        ):
            from apps.clock.app import App as ClockApp
            clock = ClockApp()
        field = clock.timer_seconds.lineEdit()
        with mock.patch.object(clock, "close") as close:
            self.assertFalse(self._filter(field, clock))
        close.assert_not_called()
        clock.deleteLater()

    def test_real_clock_event_delivery_deletes_a_digit(self):
        with (
            mock.patch("apps.clock.app.TonePlayer"),
            mock.patch("apps.clock.app.ALARMS_FILE", Path(self._temp_path())),
        ):
            from apps.clock.app import App as ClockApp
            clock = ClockApp()
        self._install(clock)
        field = clock.timer_seconds.lineEdit()
        clock.timer_seconds.setValue(12)
        field.setFocus()
        self.qapp.processEvents()
        self.assertTrue(field.hasFocus())
        field.setCursorPosition(len(field.text()))
        with mock.patch.object(clock, "close") as close:
            self._send_backspace()
        close.assert_not_called()
        self.assertEqual(field.text(), "1")

    def test_pin_dialog_backspace_edits_pin_instead_of_rejecting(self):
        from core.profile_selector import PinDialog

        dialog = PinDialog("Alice")
        self._install(dialog)
        dialog._append("1")
        dialog._append("2")
        backspace = next(
            button for button in dialog.findChildren(QPushButton)
            if button.text() == "Backspace"
        )
        backspace.setFocus()
        self.qapp.processEvents()
        with mock.patch.object(dialog, "reject") as reject:
            self._send_backspace()
        self.assertEqual(dialog.pin, "1")
        reject.assert_not_called()

    def test_virtual_keyboard_backspace_edits_text_with_button_focus(self):
        dialog = VirtualKeyboardDialog("abc")
        self._install(dialog)
        dialog.edit.setCursorPosition(len(dialog.edit.text()))
        backspace = next(
            button for button in dialog.findChildren(QPushButton)
            if button.text() == "Backspace"
        )
        backspace.setFocus()
        self.qapp.processEvents()
        with mock.patch.object(dialog, "reject") as reject:
            self._send_backspace()
        self.assertEqual(dialog.edit.text(), "ab")
        reject.assert_not_called()

    def test_editable_combo_backspace_is_left_to_the_combo(self):
        root = BackRoot()
        combo = QComboBox(root)
        combo.setEditable(True)
        combo.setEditText("abc")
        combo.lineEdit().setCursorPosition(3)
        self.assertFalse(self._filter(combo, root))
        self.assertFalse(self._filter(combo.lineEdit(), root))
        self.assertEqual(root.back_calls, 0)
        root.close()

    def test_jellyfin_backspace_steps_back_through_browser_history(self):
        from apps.jellyfin.app import App as JellyfinApp

        with mock.patch(
            "apps.jellyfin.app.load_config",
            return_value={"servers": {}, "active_server": ""},
        ):
            window = JellyfinApp()
        self._install(window)
        browser = mock.Mock()
        browser.history.return_value.canGoBack.return_value = True
        window.browser = browser
        window.setFocus()
        self.qapp.processEvents()
        with mock.patch.object(window, "close") as close:
            self._send_backspace()
        browser.back.assert_called_once_with()
        close.assert_not_called()

    def test_jellyfin_text_field_backspace_still_edits_text(self):
        from apps.jellyfin.app import App as JellyfinApp

        with mock.patch(
            "apps.jellyfin.app.load_config",
            return_value={"servers": {}, "active_server": ""},
        ):
            window = JellyfinApp()
        self._install(window)
        field = QLineEdit(window)
        field.show()
        field.setText("server")
        field.setCursorPosition(len(field.text()))
        field.setFocus()
        self.qapp.processEvents()
        browser = mock.Mock()
        browser.history.return_value.canGoBack.return_value = True
        window.browser = browser
        with mock.patch.object(window, "close") as close:
            self._send_backspace()
        self.assertEqual(field.text(), "serve")
        browser.back.assert_not_called()
        close.assert_not_called()

    def test_modal_dialog_without_hook_still_closes_on_backspace(self):
        dialog = QDialog()
        button = QPushButton(dialog)
        button.setFocus()
        self._install(dialog)
        with mock.patch.object(dialog, "reject") as reject:
            self._send_backspace()
        reject.assert_called_once_with()

    def test_free_text_backspace_still_deletes_a_character(self):
        host = QWidget()
        field = QLineEdit(host)
        field.setText("abc")
        field.setCursorPosition(3)
        self._install(host)
        field.setFocus()
        self.qapp.processEvents()
        self._send_backspace()
        self.assertEqual(field.text(), "ab")

    @staticmethod
    def _temp_path():
        return os.path.join(_TEST_DATA_DIRECTORY.name, "alarms.json")


if __name__ == "__main__":
    unittest.main()
