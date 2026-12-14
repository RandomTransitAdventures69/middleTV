"""TV-first Settings shell regressions."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from apps.settings.app import App  # noqa: E402


class SettingsTVUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = App()
        self.window.show()
        self.qapp.processEvents()

    def tearDown(self):
        self.window.close()
        self.qapp.processEvents()

    def test_tv_sidebar_and_large_rows(self):
        self.assertEqual(self.window.sidebar.objectName(), "settingsSidebar")
        self.assertEqual(len(self.window.cat_buttons), 8)
        self.assertEqual(self.window.sidebar.order()[0], "Appearance")
        rows = self.window.stack.currentWidget().findChildren(type(self.window.rows["UI Theme"]))
        self.assertGreaterEqual(len(rows), 5)
        for row in rows:
            self.assertGreaterEqual(row.minimumHeight(), 84)
            self.assertEqual(row.focusPolicy(), Qt.FocusPolicy.StrongFocus)
        self.assertEqual(
            self.window.cat_buttons[0].property("active"),
            True,
        )

    def test_arrows_move_between_sidebar_and_rows(self):
        QTest.keyClick(self.window.cat_buttons[0], Qt.Key.Key_Right)
        first_row = self.window.rows["UI Theme"]
        self.assertIs(QApplication.focusWidget(), first_row)

        QTest.keyClick(first_row, Qt.Key.Key_Down)
        self.assertIs(QApplication.focusWidget(), self.window.rows["Wallpaper"])

        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Up)
        self.assertIs(QApplication.focusWidget(), first_row)

        QTest.keyClick(first_row, Qt.Key.Key_Left)
        self.assertIs(QApplication.focusWidget(), self.window.cat_buttons[0])

        QTest.keyClick(self.window.cat_buttons[0], Qt.Key.Key_Down)
        self.assertIs(QApplication.focusWidget(), self.window.cat_buttons[1])

    def test_gamepad_section_switch_and_fallback(self):
        self.assertTrue(self.window.handle_gamepad_action("next_section"))
        self.assertEqual(self.window.category_index, 1)
        self.assertIs(QApplication.focusWidget(), self.window.cat_buttons[1])
        self.assertIsNone(self.window.handle_gamepad_action("secondary"))


if __name__ == "__main__":
    unittest.main()
