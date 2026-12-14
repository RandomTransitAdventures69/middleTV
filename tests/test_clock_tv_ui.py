"""TV-first Clock layout, remote navigation and preserved timer behaviour."""

import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TEST_DATA = tempfile.TemporaryDirectory(prefix="middletv-clock-ui-tests-")
os.environ.setdefault("MIDDLETV_DATA_DIR", _TEST_DATA.name)
os.environ.setdefault("MIDDLETV_CONFIG_DIR", _TEST_DATA.name)

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QWidget  # noqa: E402

from apps.clock.app import App  # noqa: E402
from core.alarm_sounds import DEFAULT_TONE_ID  # noqa: E402
from core.navigation import NavigationController  # noqa: E402


class _ElapsedClock:
    def __init__(self):
        self.value = 0

    def start(self):
        self.value = 0

    def elapsed(self):
        return self.value


class FakePlayer:
    def __init__(self):
        self.calls = []

    def play(self, tone_id=DEFAULT_TONE_ID, *, loop=False):
        self.calls.append((tone_id, loop))
        return True

    def stop(self):
        self.calls.append(("stop", False))


class ClockTVUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="middletv-clock-ui-case-")
        self.alarms_file = Path(self.directory.name) / "alarms.json"
        self.alarms_patch = mock.patch("apps.clock.app.ALARMS_FILE", self.alarms_file)
        self.alarms_patch.start()
        self.player_patch = mock.patch("apps.clock.app.TonePlayer", FakePlayer)
        self.player_patch.start()

        self.window = App()
        self.window.stopwatch_clock = _ElapsedClock()
        self.window.timer_clock = _ElapsedClock()
        self.window.show()
        self.qapp.processEvents()
        self.navigation = NavigationController()
        self.window.installEventFilter(self.navigation)
        for child in self.window.findChildren(QWidget):
            child.installEventFilter(self.navigation)

    def tearDown(self):
        self.window.close()
        self.qapp.processEvents()
        self.player_patch.stop()
        self.alarms_patch.stop()
        self.directory.cleanup()

    @staticmethod
    def _press(key):
        QTest.keyClick(QApplication.focusWidget(), key)

    def test_layout_has_time_hero_sidebar_and_three_large_panels(self):
        self.assertEqual(self.window.objectName(), "clockApp")
        self.assertEqual(self.window.hero.objectName(), "clockTimeHero")
        self.assertGreaterEqual(self.window.hero.minimumHeight(), 180)
        self.assertRegex(self.window.time.text(), r"^\d{2}:\d{2}:\d{2}$")
        self.assertTrue(self.window.date.text())

        self.assertEqual(
            self.window.sidebar.order(),
            ["home", "stopwatch", "countdown", "alarms"],
        )
        self.assertIs(self.window.stack.currentWidget(), self.window.dashboard)
        self.assertEqual(
            list(self.window.dashboard.cards),
            ["stopwatch", "countdown", "alarms"],
        )
        for card in self.window.dashboard.cards.values():
            self.assertEqual(card.focusPolicy(), Qt.FocusPolicy.StrongFocus)
            self.assertGreaterEqual(card.minimumWidth(), 280)
            self.assertGreaterEqual(card.minimumHeight(), 260)
            enter_hint = card.findChild(QLabel, "clockCardEnter")
            self.assertIn("ENTER TO OPEN", enter_hint.text().upper())

        for button in (
            self.window.stopwatch_toggle, self.window.stopwatch_page.lap,
            self.window.countdown_toggle, self.window.alarms_page.add,
            self.window.alarms_page.toggle, self.window.alarms_page.remove,
        ):
            self.assertEqual(button.focusPolicy(), Qt.FocusPolicy.StrongFocus)
            self.assertGreaterEqual(button.minimumHeight(), 68)
            self.assertGreaterEqual(button.minimumWidth(), 160)

        self.assertGreaterEqual(self.window.laps.minimumHeight(), 200)
        self.assertGreaterEqual(self.window.alarm_list.minimumHeight(), 200)
        self.assertIn("font-size: 21px", self.window.alarms_page.styleSheet())

    def test_arrows_enter_and_back_navigate_panels_and_actions(self):
        cards = list(self.window.dashboard.cards.values())
        cards[0].setFocus()
        self._press(Qt.Key.Key_Right)
        self.assertIs(QApplication.focusWidget(), cards[1])
        self._press(Qt.Key.Key_Left)
        self.assertIs(QApplication.focusWidget(), cards[0])
        self._press(Qt.Key.Key_Right)
        self.assertIs(QApplication.focusWidget(), cards[1])

        self._press(Qt.Key.Key_Return)
        self.assertIs(self.window.stack.currentWidget(), self.window.countdown_page)
        self.assertIs(QApplication.focusWidget(), self.window.timer_hours)

        self._press(Qt.Key.Key_Right)
        self.assertIs(QApplication.focusWidget(), self.window.countdown_page.hours_up)
        self._press(Qt.Key.Key_Return)
        self.assertEqual(self.window.timer_hours.value(), 1)

        self._press(Qt.Key.Key_Left)
        self.assertIs(QApplication.focusWidget(), self.window.timer_hours)
        self._press(Qt.Key.Key_Up)
        self.assertIs(QApplication.focusWidget(), self.window.sidebar.buttons["countdown"])
        self._press(Qt.Key.Key_Down)
        self.assertIs(QApplication.focusWidget(), self.window.sidebar.buttons["alarms"])
        self._press(Qt.Key.Key_Return)
        self.assertIs(self.window.stack.currentWidget(), self.window.alarms_page)

        self._press(Qt.Key.Key_Escape)
        self.assertIs(self.window.stack.currentWidget(), self.window.dashboard)
        self.assertTrue(self.window.handle_back() is False)

    def test_stopwatch_buttons_keep_start_lap_reset_behaviour(self):
        self.window._show_page("stopwatch")
        self.window.stopwatch_toggle.setFocus()
        self._press(Qt.Key.Key_Return)
        self.assertTrue(self.window.stopwatch_running)
        self.assertEqual(self.window.stopwatch_toggle.text(), "Pause")

        self.window.stopwatch_clock.value = 5_000
        self.window.stopwatch_page.lap.setFocus()
        self._press(Qt.Key.Key_Return)
        self.assertEqual(self.window.laps.item(0).text(), "Lap 01 - 00:00:05")
        self.assertIn("Running", self.window.dashboard.cards["stopwatch"].summary.text())

        self.window.stopwatch_page.reset.setFocus()
        self._press(Qt.Key.Key_Return)
        self.assertFalse(self.window.stopwatch_running)
        self.assertEqual(self.window.stopwatch_display.text(), "00:00:00")
        self.assertEqual(self.window.laps.count(), 0)

    def test_countdown_steppers_and_buttons_keep_timer_behaviour(self):
        self.window._show_page("countdown")
        self.window.countdown_page.seconds_up.setFocus()
        self._press(Qt.Key.Key_Return)
        self.assertEqual(self.window.timer_seconds.value(), 1)
        self.window.countdown_page.seconds_down.setFocus()
        self._press(Qt.Key.Key_Return)
        self.assertEqual(self.window.timer_seconds.value(), 0)

        self.window.timer_seconds.setValue(5)
        self.window.countdown_toggle.setFocus()
        self._press(Qt.Key.Key_Return)
        self.window.timer_clock.value = 2_000
        self._press(Qt.Key.Key_Return)
        self.assertEqual(self.window.timer_remaining_ms, 3_000)

        self._press(Qt.Key.Key_Return)
        self.window.timer_clock.value = 1_000
        self.window.refresh()
        self.assertEqual(self.window.countdown_display.text(), "00:00:02")

        self.window.countdown_page.reset.setFocus()
        self._press(Qt.Key.Key_Return)
        self.assertFalse(self.window.timer_running)
        self.assertEqual(self.window.countdown_message.text(), "Set a duration, then start.")
        self.assertEqual(self.window._player.calls, [])

    def test_alarm_buttons_keep_edit_preview_ring_and_persistence(self):
        self.window._show_page("alarms")
        self.window.alarm_hour.setValue(7)
        self.window.alarm_minute.setValue(30)
        index = self.window.alarm_tone.findData("pulse")
        self.window.alarm_tone.setCurrentIndex(index)

        self.window.alarms_page.add.setFocus()
        self._press(Qt.Key.Key_Return)
        self.assertEqual(self.window.alarm_list.count(), 1)
        self.assertIn("07:30", self.window.alarm_list.item(0).text())
        saved = json.loads(self.alarms_file.read_text(encoding="utf-8"))
        self.assertEqual(saved["alarms"][0]["tone"], "pulse")

        self.window.alarms_page.toggle.setFocus()
        self._press(Qt.Key.Key_Return)
        self.assertIn("Off", self.window.alarm_list.item(0).text())
        self._press(Qt.Key.Key_Return)
        self.assertIn("On", self.window.alarm_list.item(0).text())

        self.window.alarms_page.preview.setFocus()
        self._press(Qt.Key.Key_Return)
        self.assertEqual(self.window._player.calls, [("pulse", False)])

        now = datetime(2026, 11, 19, 7, 30)
        self.window._check_alarms(now)
        self.assertTrue(self.window.stop_alarm_button.isEnabled())
        self.assertIn("ringing", self.window.alarm_status.text())
        self.assertEqual(self.window._player.calls[-1], ("pulse", True))

        self.window.stop_alarm_button.setFocus()
        self._press(Qt.Key.Key_Return)
        self.assertFalse(self.window.stop_alarm_button.isEnabled())
        self.assertEqual(self.window._player.calls[-1], ("stop", False))

        self.window.alarm_list.setCurrentRow(0)
        self.window.alarm_list.setFocus()
        self._press(Qt.Key.Key_Right)
        self.assertIs(QApplication.focusWidget(), self.window.alarms_page.add)

    def test_backspace_edits_spinbox_and_gamepad_unknown_actions_are_unhandled(self):
        self.window._show_page("countdown")
        self.window.timer_hours.setValue(12)
        self.window.timer_hours.setFocus()
        line_edit = self.window.timer_hours.lineEdit()
        line_edit.setCursorPosition(len(line_edit.text()))
        self._press(Qt.Key.Key_Backspace)
        self.assertEqual(self.window.timer_hours.text(), "1")
        self.assertIs(self.window.stack.currentWidget(), self.window.countdown_page)

        self.assertIsNone(self.window.handle_gamepad_action("secondary"))
        self.assertIsNone(self.window.handle_gamepad_action("scroll_down"))
        self.window._show_page("home")
        self.assertTrue(self.window.handle_gamepad_action("next_section"))
        self.assertIs(self.window.stack.currentWidget(), self.window.stopwatch_page)
        self.assertTrue(self.window.handle_gamepad_action("previous_section"))
        self.assertIs(self.window.stack.currentWidget(), self.window.dashboard)


if __name__ == "__main__":
    unittest.main()
