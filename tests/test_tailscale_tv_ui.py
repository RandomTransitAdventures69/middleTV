"""TV-first Tailscale layout, navigation and CLI-status fidelity regressions."""

import json
import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TEST_DATA = tempfile.TemporaryDirectory(prefix="middletv-tailscale-ui-tests-")
os.environ.setdefault("MIDDLETV_DATA_DIR", _TEST_DATA.name)

from PySide6.QtCore import QByteArray, QProcess, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication, QMessageBox,
)

from apps.tailscale.app import App  # noqa: E402
from apps.tailscale.ui import DeviceCard, TailscaleView  # noqa: E402
from core.tailscale import TailscaleStatus  # noqa: E402
from core.tv_ui import TVSidebar  # noqa: E402


def _status_json():
    """An API/CLI-shaped fixture; production never creates device data."""
    return json.dumps({
        "BackendState": "Running",
        "CurrentTailnet": {"Name": "example.ts.net"},
        "Self": {
            "HostName": "living-room",
            "DNSName": "living-room.example.ts.net.",
            "TailscaleIPs": ["100.64.0.2"],
        },
        "Peer": {
            "p1": {
                "HostName": "laptop",
                "DNSName": "laptop.example.ts.net.",
                "TailscaleIPs": ["100.64.0.3"],
                "Online": True,
                "OS": "macOS",
            },
            "p2": {
                "HostName": "phone",
                "DNSName": "phone.example.ts.net.",
                "TailscaleIPs": ["100.64.0.4"],
                "Online": False,
                "OS": "Android",
            },
        },
    })


class TailscaleTVUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def setUp(self):
        find_patch = mock.patch(
            "core.tailscale.find_tailscale", return_value="/usr/bin/tailscale"
        )
        find_patch.start()
        self.addCleanup(find_patch.stop)
        start_patch = mock.patch.object(QProcess, "start")
        start_patch.start()
        self.addCleanup(start_patch.stop)

        self.window = App()
        self.window.show()
        self.qapp.processEvents()
        self.window.status_process.readAllStandardOutput = mock.Mock(
            return_value=QByteArray(_status_json().encode("utf-8"))
        )
        self.window._status_finished(0, QProcess.ExitStatus.NormalExit)
        self.qapp.processEvents()

    def tearDown(self):
        self.window.close()
        self.qapp.processEvents()

    def test_tv_layout_uses_large_device_cards_and_persistent_sidebar(self):
        view = self.window.view
        self.assertEqual(view.objectName(), "tailscaleView")
        self.assertIsInstance(view.sidebar, TVSidebar)
        self.assertEqual(
            list(view.sidebar.buttons), ["devices", "actions"]
        )
        self.assertEqual(view.detail_panel.objectName(), "tsDetailPanel")
        self.assertTrue(view.detail_panel.isVisible())

        self.assertEqual(len(view.cards), 2)
        for card in view.cards:
            self.assertIsInstance(card, DeviceCard)
            self.assertEqual(card.objectName(), "tsDeviceCard")
            self.assertEqual(card.focusPolicy(), Qt.FocusPolicy.StrongFocus)
            self.assertGreaterEqual(card.minimumHeight(), 100)

        for button in (
            self.window.connect_button, self.window.disconnect_button,
            self.window.refresh_button, self.window.back_button,
        ):
            self.assertGreaterEqual(button.minimumHeight(), 56)
            self.assertEqual(button.focusPolicy(), Qt.FocusPolicy.StrongFocus)

    def test_arrow_keys_move_between_cards_controls_and_sidebar(self):
        view = self.window.view
        view.focus_card(0)
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Right)
        self.assertIs(QApplication.focusWidget(), view.cards[1])

        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Left)
        self.assertIs(QApplication.focusWidget(), view.cards[0])

        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Down)
        self.assertIs(QApplication.focusWidget(), view.cards[1])

        # Connect is disabled while connected, so Down skips it to Disconnect.
        self.assertFalse(self.window.connect_button.isEnabled())
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Down)
        self.assertIs(QApplication.focusWidget(), self.window.disconnect_button)

        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Up)
        self.assertIs(QApplication.focusWidget(), view.cards[1])

        view.sidebar.buttons["devices"].setFocus()
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Down)
        self.assertIs(QApplication.focusWidget(), view.sidebar.buttons["actions"])
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Down)
        self.assertIs(QApplication.focusWidget(), view.cards[0])

    def test_enter_shows_only_cli_supplied_device_details(self):
        view = self.window.view
        card = view.cards[1]
        QTest.keyClick(card, Qt.Key.Key_Return)

        self.assertEqual(view.detail_name.text(), "phone.example.ts.net")
        self.assertEqual(view.detail_state.text(), "Status: Offline")
        self.assertIn("Android", view.detail_meta.text())
        self.assertIn("100.64.0.4", view.detail_meta.text())
        self.assertNotIn("laptop", view.detail_name.text())

        card = view.cards[0]
        card.setFocus()
        self.assertEqual(view.detail_name.text(), "laptop.example.ts.net")
        self.assertIn("Status: Online", view.detail_state.text())
        self.assertIn("100.64.0.3", view.detail_meta.text())

    def test_escape_and_back_close_the_app(self):
        self.window.view.focus_card(0)
        with mock.patch.object(self.window, "close") as close:
            QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Escape)
            close.assert_called_once_with()
        self.assertTrue(self.window.handle_back())

    def test_status_fidelity_buttons_and_timeout_are_preserved(self):
        view = self.window.view
        self.assertIn("Connected", self.window.status.text())
        self.assertIn("example.ts.net", self.window.device.text())
        self.assertIn("100.64.0.2", self.window.device.text())
        self.assertEqual(
            [card.name_label.text() for card in view.cards],
            ["laptop.example.ts.net", "phone.example.ts.net"],
        )
        self.assertEqual(
            [card.state_label.text() for card in view.cards],
            ["Online", "Offline"],
        )
        self.assertEqual(
            [view.devices.item(index).text() for index in range(view.devices.count())],
            [
                "laptop.example.ts.net — Online",
                "phone.example.ts.net — Offline",
            ],
        )
        self.assertFalse(self.window.connect_button.isEnabled())
        self.assertTrue(self.window.disconnect_button.isEnabled())
        self.assertTrue(self.window.refresh_button.isEnabled())
        self.assertEqual(self.window._status_timer.interval(), 15000)

        self.window._status_timeout()
        self.assertEqual(self.window.device.text(), "Tailscale status query timed out.")
        self.assertIn("timed out", view.detail_name.text())
        self.assertEqual(view.cards, [])
        self.assertEqual(view.devices.count(), 0)
        self.assertTrue(self.window.refresh_button.isEnabled())
        self.assertTrue(self.window.disconnect_button.isEnabled())
        self.assertFalse(self.window.connect_button.isEnabled())

    def test_not_installed_and_transient_errors_show_explicit_states(self):
        view = self.window.view
        self.window._show_status(
            TailscaleStatus(False, state="Tailscale CLI is not installed or not on PATH")
        )
        self.assertEqual(view.cards, [])
        self.assertIn("not installed", self.window.status.text().lower())
        self.assertIn("Install Tailscale", self.window.info.text())
        self.assertFalse(self.window.connect_button.isEnabled())
        self.assertFalse(self.window.disconnect_button.isEnabled())

        self.window._show_status_error("temporary status failure")
        self.assertEqual(self.window.device.text(), "temporary status failure")
        self.assertEqual(view.cards, [])
        self.assertEqual(view.detail_name.text(), "temporary status failure")

    def test_operation_output_survives_status_refresh(self):
        self.window.process.readAllStandardOutput = mock.Mock(
            return_value=QByteArray(b"Connected to Tailnet.")
        )
        self.window._operation_finished(0, QProcess.ExitStatus.NormalExit)
        self.assertEqual(self.window.result.text(), "Connected to Tailnet.")
        self.window._status_finished(0, QProcess.ExitStatus.NormalExit)
        self.assertEqual(self.window.result.text(), "Connected to Tailnet.")

    def test_up_confirmation_and_down_command_are_unchanged(self):
        with (
            mock.patch.object(
                QMessageBox, "question",
                return_value=QMessageBox.StandardButton.Yes,
            ) as question,
            mock.patch.object(self.window.process, "start") as start,
        ):
            self.window._run("up")
            question.assert_called_once()
            start.assert_called_once_with("/usr/bin/tailscale", ["up"])

        with (
            mock.patch.object(
                QMessageBox, "question",
                return_value=QMessageBox.StandardButton.No,
            ) as question,
            mock.patch.object(self.window.process, "start") as start,
        ):
            self.window._run("up")
            question.assert_called_once()
            start.assert_not_called()

        with (
            mock.patch.object(QMessageBox, "question") as question,
            mock.patch.object(self.window.process, "start") as start,
        ):
            self.window._run("down")
            question.assert_not_called()
            start.assert_called_once_with("/usr/bin/tailscale", ["down"])

    def test_gamepad_section_moves_focus_and_unhandled_actions_fall_back(self):
        view = self.window.view
        view.focus_card(0)
        self.assertTrue(self.window.handle_gamepad_action("next_section"))
        self.assertIs(QApplication.focusWidget(), view.cards[1])
        self.assertTrue(self.window.handle_gamepad_action("previous_section"))
        self.assertIs(QApplication.focusWidget(), view.cards[0])
        self.assertIsNone(self.window.handle_gamepad_action("secondary"))
        self.assertIsNone(self.window.handle_gamepad_action("tertiary"))
        self.assertIsNone(self.window.handle_gamepad_action("select"))


if __name__ == "__main__":
    unittest.main()
