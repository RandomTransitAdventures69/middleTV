"""TV-first Application Store layout and operation regressions."""

import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from apps.store.app import App  # noqa: E402
from core.package_managers import PackageManager  # noqa: E402


class StoreTVUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def setUp(self):
        self.manager = PackageManager("brew")
        self.patches = [
            mock.patch(
                "apps.store.app.PackageManager.detect",
                return_value=self.manager,
            ),
            mock.patch(
                "apps.store.app.PackageManager.installed",
                side_effect=lambda app: app.name in {"VLC", "Tailscale"},
            ),
            mock.patch(
                "apps.store.app.PackageManager.command",
                side_effect=self._command,
            ),
        ]
        for patch in self.patches:
            patch.start()
        self.window = App()
        self.window.show()
        self.qapp.processEvents()

    def tearDown(self):
        self.window.close()
        self.qapp.processEvents()
        for patch in reversed(self.patches):
            patch.stop()

    def _command(self, action, app):
        return [
            "brew", action, app.name.lower(),
        ]

    def test_tv_layout_uses_large_catalog_cards(self):
        self.assertEqual(self.window.view.objectName(), "storeView")
        self.assertEqual(self.window.catalog.objectName(), "storeCatalogShelf")
        self.assertEqual(len(self.window.catalog.cards), 4)
        self.assertIn("Package manager: brew", self.window.backend_status.text())
        for card in self.window.catalog.cards:
            self.assertEqual(card.objectName(), "storeCard")
            self.assertGreaterEqual(card.width(), 300)
            self.assertEqual(card.focusPolicy(), Qt.FocusPolicy.StrongFocus)
            self.assertGreaterEqual(card.action.minimumHeight(), 56)
        states = [card.entry.state for card in self.window.catalog.cards]
        self.assertEqual(states, ["Installed", "Available", "Available", "Installed"])

    def test_arrows_move_across_cards_and_up_returns_to_refresh(self):
        shelf = self.window.catalog
        shelf.focus_card(0)
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Right)
        self.assertIs(QApplication.focusWidget(), shelf.cards[1])

        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Left)
        self.assertIs(QApplication.focusWidget(), shelf.cards[0])

        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Up)
        self.assertIs(QApplication.focusWidget(), self.window.refresh_button)

    def test_install_uses_in_app_confirmation(self):
        card = self.window.catalog.cards[1]
        card.setFocus()
        QTest.keyClick(card, Qt.Key.Key_Return)
        self.assertTrue(self.window.view.confirmation_visible())
        self.assertIn("Install FFmpeg", self.window.view.operations.confirm_label.text())

        with mock.patch.object(self.window.process, "start") as start:
            QTest.mouseClick(
                self.window.view.operations.confirm_button,
                Qt.MouseButton.LeftButton,
            )
        self.assertFalse(self.window.view.confirmation_visible())
        start.assert_called_once_with("brew", ["install", "ffmpeg"])

    def test_back_dismisses_confirmation_before_closing(self):
        card = self.window.catalog.cards[1]
        card.setFocus()
        QTest.keyClick(card, Qt.Key.Key_Return)
        self.assertTrue(self.window.handle_back())
        self.assertFalse(self.window.view.confirmation_visible())
        self.assertTrue(self.window.isVisible())

    def test_failed_operation_restores_controls_and_reports_status(self):
        self.window.view.operations.status.setText("Installing…")
        self.window.view.set_actions_enabled(False)
        self.window._finished(2, 0)
        self.qapp.processEvents()
        self.assertEqual(
            self.window.view.operations.status.text(),
            "Operation failed (exit code 2).",
        )
        self.assertTrue(self.window.refresh_button.isEnabled())
        self.assertTrue(self.window.back_button.isEnabled())

    def test_no_manager_shows_explicit_empty_state(self):
        self.window.close()
        with mock.patch("apps.store.app.PackageManager.detect", return_value=None):
            window = App()
            window.show()
            self.qapp.processEvents()
            try:
                self.assertIn(
                    "no supported package manager detected",
                    window.backend_status.text(),
                )
                self.assertTrue(all(
                    not card.action.isEnabled()
                    for card in window.catalog.cards
                ))
                card = window.catalog.cards[1]
                card.setFocus()
                QTest.keyClick(card, Qt.Key.Key_Return)
                self.assertFalse(window.view.confirmation_visible())
                self.assertIn(
                    "No supported package manager",
                    window.view.operations.status.text(),
                )
            finally:
                window.close()
                self.qapp.processEvents()


if __name__ == "__main__":
    unittest.main()
