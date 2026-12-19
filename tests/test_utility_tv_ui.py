"""Large-format checks for the static utility/meta screens."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

from apps.about.app import App as AboutApp  # noqa: E402


class UtilityTVUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def test_about_is_a_large_single_action_screen(self):
        window = AboutApp()
        window.show()
        self.qapp.processEvents()
        try:
            labels = window.findChildren(QLabel)
            self.assertTrue(any(label.text() in ("MiddleTV", "MIDDLETV OS") for label in labels))
            buttons = window.findChildren(QPushButton)
            self.assertEqual(len(buttons), 1)
            self.assertGreaterEqual(buttons[0].minimumHeight(), 64)
            self.assertEqual(buttons[0].focusPolicy(), Qt.FocusPolicy.StrongFocus)
            self.assertIsNone(window.handle_gamepad_action("select"))
        finally:
            window.close()
            self.qapp.processEvents()

if __name__ == "__main__":
    unittest.main()
