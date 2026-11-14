import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TEST_DATA_DIRECTORY = tempfile.TemporaryDirectory(prefix="middletv-clock-tests-")
os.environ.setdefault("MIDDLETV_DATA_DIR", _TEST_DATA_DIRECTORY.name)

from PySide6.QtWidgets import QApplication

from apps.clock.app import App


class _ElapsedClock:
    def __init__(self):
        self.value = 0

    def start(self):
        self.value = 0

    def elapsed(self):
        return self.value


class ClockAppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt_app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = App()
        self.window.stopwatch_clock = _ElapsedClock()
        self.window.timer_clock = _ElapsedClock()

    def tearDown(self):
        self.window.close()

    def test_duration_uses_hours_minutes_seconds(self):
        self.assertEqual(self.window._format_duration(3_661_000), "01:01:01")

    def test_stopwatch_records_lap_and_reset_clears_state(self):
        self.window.toggle_stopwatch()
        self.window.stopwatch_clock.value = 5_000
        self.window.record_lap()
        self.assertEqual(self.window.laps.item(0).text(), "Lap 01 - 00:00:05")

        self.window.reset_stopwatch()
        self.assertFalse(self.window.stopwatch_running)
        self.assertEqual(self.window.stopwatch_display.text(), "00:00:00")
        self.assertEqual(self.window.laps.count(), 0)

    def test_countdown_pauses_and_resumes_with_remaining_duration(self):
        self.window.timer_seconds.setValue(5)
        self.window.toggle_countdown()
        self.window.timer_clock.value = 2_000
        self.window.toggle_countdown()
        self.assertEqual(self.window.timer_remaining_ms, 3_000)

        self.window.toggle_countdown()
        self.window.timer_clock.value = 1_000
        self.window.refresh()
        self.assertEqual(self.window.countdown_display.text(), "00:00:02")

    def test_countdown_finishes_and_zero_duration_is_not_started(self):
        self.window.timer_seconds.setValue(1)
        self.window.toggle_countdown()
        self.window.timer_clock.value = 1_000
        self.window.refresh()
        self.assertFalse(self.window.timer_running)
        self.assertEqual(self.window.countdown_message.text(), "Timer complete.")

        self.window.reset_countdown()
        self.window.timer_seconds.setValue(0)
        self.window.toggle_countdown()
        self.assertFalse(self.window.timer_running)
        self.assertEqual(self.window.countdown_message.text(), "Enter a duration to start.")


if __name__ == "__main__":
    unittest.main()
