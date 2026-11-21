"""Regressions for built-in alarm tones and clock alarm behaviour."""

import json
import os
import tempfile
import unittest
import wave
from datetime import datetime
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TEST_DATA_DIRECTORY = tempfile.TemporaryDirectory(prefix="middletv-alarm-tests-")
os.environ.setdefault("MIDDLETV_DATA_DIR", _TEST_DATA_DIRECTORY.name)

from PySide6.QtWidgets import QApplication  # noqa: E402

from apps.clock.app import App as ClockApp  # noqa: E402
from core.alarm_sounds import (  # noqa: E402
    DEFAULT_TONE_ID, DEFAULT_TONES, SAMPLE_RATE, TONE_IDS, ensure_tone_files,
)
import core.alarm_sounds as alarm_sounds  # noqa: E402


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


def _clock(alarms_file, *, reset=True):
    with mock.patch("apps.clock.app.ALARMS_FILE", Path(alarms_file)):
        clock = ClockApp()
    clock._alarms_file = Path(alarms_file)
    if reset:
        clock.alarms = []
        clock._fired = {}
        clock._selected_alarm_id = ""
    clock._refresh_alarm_list()
    return clock


class BuiltInToneTests(unittest.TestCase):
    def test_all_default_tones_are_generated_as_valid_wav_files(self):
        with tempfile.TemporaryDirectory(prefix="middletv-tones-") as directory:
            with mock.patch.object(alarm_sounds, "TONE_DIRECTORY", Path(directory)):
                paths = ensure_tone_files()
                self.assertEqual(set(paths), set(TONE_IDS))
                for tone_id, path in paths.items():
                    self.assertTrue(path.exists(), tone_id)
                    with wave.open(str(path), "rb") as audio:
                        self.assertEqual(audio.getnchannels(), 1)
                        self.assertEqual(audio.getsampwidth(), 2)
                        self.assertEqual(audio.getframerate(), SAMPLE_RATE)
                        self.assertGreater(audio.getnframes(), SAMPLE_RATE)
                self.assertEqual(len(DEFAULT_TONES), 4)


class AlarmTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="middletv-alarms-")
        self.alarms_file = Path(self.directory.name) / "alarms.json"
        patcher = mock.patch("apps.clock.app.TonePlayer", FakePlayer)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.clock = _clock(self.alarms_file)

    def tearDown(self):
        self.clock.close()
        self.directory.cleanup()

    def test_add_alarm_persists_and_reloads(self):
        self.clock.alarm_hour.setValue(7)
        self.clock.alarm_minute.setValue(30)
        index = self.clock.alarm_tone.findData("pulse")
        self.clock.alarm_tone.setCurrentIndex(index)
        self.clock.add_alarm()

        self.assertEqual(self.clock.alarm_list.count(), 1)
        self.assertIn("07:30", self.clock.alarm_list.item(0).text())
        saved = json.loads(self.alarms_file.read_text(encoding="utf-8"))
        self.assertEqual(saved["alarms"][0]["tone"], "pulse")

        reloaded = _clock(self.alarms_file, reset=False)
        self.assertEqual(len(reloaded.alarms), 1)
        self.assertEqual(reloaded.alarms[0]["hour"], 7)
        self.assertEqual(reloaded.alarms[0]["tone"], "pulse")
        reloaded.close()

    def test_toggle_and_remove_alarm(self):
        self.clock.add_alarm()
        self.assertTrue(self.clock.alarms[0]["enabled"])
        self.clock.toggle_alarm()
        self.assertFalse(self.clock.alarms[0]["enabled"])
        self.assertIn("Off", self.clock.alarm_list.item(0).text())
        self.clock.remove_alarm()
        self.assertEqual(self.clock.alarms, [])
        self.assertEqual(self.clock.alarm_list.count(), 0)

    def test_preview_uses_selected_tone(self):
        self.clock.alarm_tone.setCurrentIndex(self.clock.alarm_tone.findData("beep"))
        self.clock.preview_tone()
        self.assertEqual(self.clock._player.calls, [("beep", False)])

    def test_alarm_fires_once_per_day_and_can_be_stopped(self):
        alarm = {
            "id": "test-alarm", "hour": 7, "minute": 30,
            "tone": "chime", "enabled": True,
        }
        self.clock.alarms = [alarm]
        now = datetime(2026, 11, 19, 7, 30, 0)
        self.clock._check_alarms(now)
        self.clock._check_alarms(now)
        self.assertEqual(self.clock._player.calls, [("chime", True)])
        self.assertTrue(self.clock.stop_alarm_button.isEnabled())
        self.assertIn("ringing", self.clock.alarm_status.text())
        self.assertEqual(self.clock._fired["test-alarm"], "2026-11-19")

        self.clock.stop_alarm()
        self.assertFalse(self.clock.stop_alarm_button.isEnabled())
        self.assertEqual(self.clock._player.calls[-1], ("stop", False))
        self.clock._check_alarms(now)
        self.assertEqual(len([c for c in self.clock._player.calls if c[0] == "chime"]), 1)

    def test_disabled_alarm_does_not_ring(self):
        self.clock.alarms = [{
            "id": "off", "hour": 7, "minute": 30,
            "tone": "chime", "enabled": False,
        }]
        self.clock._check_alarms(datetime(2026, 11, 19, 7, 30, 0))
        self.assertEqual(self.clock._player.calls, [])

    def test_timer_completion_plays_default_tone(self):
        self.clock.timer_clock = _ElapsedClock()
        self.clock.timer_seconds.setValue(1)
        self.clock.toggle_countdown()
        self.clock.timer_clock.value = 1_000
        self.clock.refresh()
        self.assertEqual(self.clock.countdown_message.text(), "Timer complete.")
        self.assertEqual(self.clock._player.calls, [(DEFAULT_TONE_ID, False)])

    def test_corrupt_alarm_file_is_ignored(self):
        self.alarms_file.write_text("not json", encoding="utf-8")
        reloaded = _clock(self.alarms_file, reset=False)
        self.assertEqual(reloaded.alarms, [])
        reloaded.close()


if __name__ == "__main__":
    unittest.main()
