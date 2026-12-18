"""Deterministic clock-schedule and alarm-reliability regressions.

These tests cover the scheduling layer that sits underneath the TV Clock UI:
timezone-aware wall-clock times, DST transitions, missed events after sleep or
restart, recurrence, snooze, editing, persistence and corrupt configuration.
"""

import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TEST_DATA = tempfile.TemporaryDirectory(prefix="middletv-clock-schedule-tests-")
os.environ.setdefault("MIDDLETV_DATA_DIR", _TEST_DATA.name)
os.environ.setdefault("MIDDLETV_CONFIG_DIR", _TEST_DATA.name)

from PySide6.QtWidgets import QApplication  # noqa: E402

from apps.clock.app import App as ClockApp  # noqa: E402
from core.alarm_schedule import (  # noqa: E402
    DEFAULT_LOOKBACK_HOURS, REPEAT_DAILY, REPEAT_ONCE, REPEAT_WEEKDAYS,
    REPEAT_WEEKENDS, TIME_FORMAT_12H, TIME_FORMAT_24H, due_alarms,
    format_clock_time, next_occurrence, normalize_alarm, normalize_repeat,
    normalize_time_format, occurrence_key, occurrences_for_day,
)
from core.alarm_sounds import DEFAULT_TONE_ID  # noqa: E402


NEW_YORK = ZoneInfo("America/New_York")
UTC = timezone.utc


class FakePlayer:
    def __init__(self):
        self.calls = []

    def play(self, tone_id=DEFAULT_TONE_ID, *, loop=False):
        self.calls.append((tone_id, loop))
        return True

    def stop(self):
        self.calls.append(("stop", False))


def _alarm(identifier="alarm", **changes):
    data = {
        "id": identifier,
        "hour": 7,
        "minute": 30,
        "tone": DEFAULT_TONE_ID,
        "repeat": REPEAT_DAILY,
        "enabled": True,
    }
    data.update(changes)
    return data


class AlarmScheduleTests(unittest.TestCase):
    def test_invalid_records_are_rejected_and_unknown_values_fall_back(self):
        self.assertIsNone(normalize_alarm(
            {"hour": 24, "minute": 0}, tone_ids=[DEFAULT_TONE_ID],
            default_tone=DEFAULT_TONE_ID,
        ))
        self.assertIsNone(normalize_alarm(
            {"hour": "oops", "minute": 5}, tone_ids=[DEFAULT_TONE_ID],
            default_tone=DEFAULT_TONE_ID,
        ))
        self.assertIsNone(normalize_alarm(
            [], tone_ids=[DEFAULT_TONE_ID], default_tone=DEFAULT_TONE_ID,
        ))

        alarm = normalize_alarm(
            {"id": "x", "hour": 6, "minute": 5, "tone": "gone",
             "repeat": "yearly", "enabled": "yes"},
            tone_ids=[DEFAULT_TONE_ID], default_tone=DEFAULT_TONE_ID,
        )
        self.assertEqual(alarm["tone"], DEFAULT_TONE_ID)
        self.assertEqual(alarm["repeat"], REPEAT_DAILY)
        self.assertTrue(alarm["enabled"])
        self.assertEqual(normalize_repeat(None), REPEAT_DAILY)
        self.assertEqual(normalize_time_format("12-hour"), TIME_FORMAT_12H)
        self.assertEqual(normalize_time_format("garbage"), TIME_FORMAT_24H)

    def test_missed_alarm_is_due_after_restart_or_sleep(self):
        now = datetime(2026, 11, 19, 9, 15, tzinfo=UTC)
        alarm = _alarm(hour=8, minute=50)
        due = due_alarms(
            [alarm], {}, now, lookback_hours=DEFAULT_LOOKBACK_HOURS, tzinfo=UTC
        )
        self.assertEqual(len(due), 1)
        self.assertEqual(due[0][1].strftime("%Y-%m-%d %H:%M"), "2026-11-19 08:50")

        # One occurrence is marked fired; a second evaluation cannot re-ring.
        key = occurrence_key("alarm", due[0][1])
        again = due_alarms(
            [alarm], {}, now, fired_keys=[key],
            lookback_hours=DEFAULT_LOOKBACK_HOURS, tzinfo=UTC,
        )
        self.assertEqual(again, [])

        # Events older than the bounded lookback are not resurrected.
        stale = due_alarms(
            [_alarm("stale", hour=6, minute=50)], {}, now,
            lookback_hours=1, tzinfo=UTC,
        )
        self.assertEqual(stale, [])

    def test_recurring_modes_only_emit_matching_days(self):
        # Wednesday 2026-11-18 is a weekday; Sunday 2026-11-22 is weekend.
        weekday_now = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
        weekend_now = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)
        weekdays = due_alarms(
            [_alarm("weekdays", hour=7, minute=30, repeat=REPEAT_WEEKDAYS)],
            {}, weekday_now, lookback_hours=12, tzinfo=UTC,
        )
        weekends_on_weekday = due_alarms(
            [_alarm("weekends", hour=7, minute=30, repeat=REPEAT_WEEKENDS)],
            {}, weekday_now, lookback_hours=12, tzinfo=UTC,
        )
        weekends_on_weekend = due_alarms(
            [_alarm("weekends", hour=7, minute=30, repeat=REPEAT_WEEKENDS)],
            {}, weekend_now, lookback_hours=12, tzinfo=UTC,
        )
        self.assertEqual(len(weekdays), 1)
        self.assertEqual(weekends_on_weekday, [])
        self.assertEqual(len(weekends_on_weekend), 1)

    def test_dst_fallback_rings_both_wall_clock_hours(self):
        # 2026-11-01 01:30 happens twice in America/New_York.
        candidates = occurrences_for_day(
            _alarm(hour=1, minute=30), datetime(2026, 11, 1).date(),
            tzinfo=NEW_YORK,
        )
        self.assertEqual(len(candidates), 2)
        self.assertEqual(
            [value.utcoffset() for value in candidates],
            [timedelta(hours=-4), timedelta(hours=-5)],
        )
        end = datetime(2026, 11, 1, 6, 30, tzinfo=NEW_YORK)
        due = due_alarms(
            [_alarm(hour=1, minute=30)], {}, end,
            lookback_hours=6, tzinfo=NEW_YORK,
        )
        self.assertEqual(len(due), 2)
        fired = [occurrence_key("alarm", when) for _, when in due[:1]]
        remaining = due_alarms(
            [_alarm(hour=1, minute=30)], {}, end,
            fired_keys=fired, lookback_hours=6, tzinfo=NEW_YORK,
        )
        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining[0][1].utcoffset(), timedelta(hours=-5))

    def test_dst_spring_gap_does_not_lose_the_alarm(self):
        # 02:30 does not exist on 2026-03-08 in New York; it must resolve to
        # the first real instant after the transition.
        candidates = occurrences_for_day(
            _alarm(hour=2, minute=30), datetime(2026, 3, 8).date(),
            tzinfo=NEW_YORK,
        )
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0].strftime("%H:%M"), "03:30")

    def test_once_alarm_uses_its_stored_date_and_next_occurrence(self):
        alarm = _alarm(repeat=REPEAT_ONCE, date="2026-11-19")
        before = datetime(2026, 11, 19, 7, 0, tzinfo=UTC)
        after = datetime(2026, 11, 19, 8, 0, tzinfo=UTC)
        self.assertEqual(
            next_occurrence(alarm, before, tzinfo=UTC).strftime("%H:%M"), "07:30"
        )
        self.assertIsNone(next_occurrence(alarm, after, tzinfo=UTC))
        due = due_alarms([alarm], {}, after, lookback_hours=1, tzinfo=UTC)
        self.assertEqual(len(due), 1)

    def test_time_formatting_uses_system_time_representation(self):
        value = datetime(2026, 11, 19, 7, 5, 9, tzinfo=UTC)
        self.assertEqual(
            format_clock_time(value, TIME_FORMAT_24H), "07:05:09"
        )
        self.assertEqual(
            format_clock_time(value, TIME_FORMAT_12H), "07:05:09 AM"
        )


class ClockReliabilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="middletv-clock-schedule-case-")
        self.alarms_file = Path(self.directory.name) / "alarms.json"
        self.file_patch = mock.patch("apps.clock.app.ALARMS_FILE", self.alarms_file)
        self.file_patch.start()
        self.player_patch = mock.patch("apps.clock.app.TonePlayer", FakePlayer)
        self.player_patch.start()
        self.addCleanup(self.file_patch.stop)
        self.addCleanup(self.player_patch.stop)
        self.addCleanup(self.directory.cleanup)

    def _write(self, data):
        self.alarms_file.write_text(json.dumps(data), encoding="utf-8")

    def _clock(self):
        window = ClockApp()
        self.addCleanup(window.close)
        return window

    def test_alarm_missed_while_app_was_closed_rings_on_startup(self):
        missed = datetime.now().astimezone() - timedelta(minutes=1)
        self._write({"alarms": [_alarm(
            "missed", hour=missed.hour, minute=missed.minute,
        )]})
        clock = self._clock()
        self.assertEqual(clock._ringing_alarm_id, "missed")
        self.assertTrue(clock.stop_alarm_button.isEnabled())
        self.assertIn((DEFAULT_TONE_ID, True), clock._player.calls)

    def test_snooze_silences_then_repeats_from_the_scheduler_loop(self):
        clock = self._clock()
        alarm = _alarm("snooze")
        clock.alarms = [alarm]
        clock._start_alarm(alarm)
        clock.snooze_alarm()
        self.assertEqual(clock._player.calls[-1], ("stop", False))
        self.assertFalse(clock.stop_alarm_button.isEnabled())
        self.assertIn("snoozed", clock.alarm_status.text().lower())

        clock._check_alarms(datetime.now().astimezone() + timedelta(minutes=6))
        self.assertEqual(clock._ringing_alarm_id, "snooze")
        self.assertEqual(clock._player.calls[-1], (DEFAULT_TONE_ID, True))

    def test_editing_repeat_and_format_survives_restart(self):
        clock = self._clock()
        clock.alarm_hour.setValue(6)
        clock.alarm_minute.setValue(45)
        repeat_index = clock.alarm_repeat.findData(REPEAT_WEEKDAYS)
        clock.alarm_repeat.setCurrentIndex(repeat_index)
        clock.add_alarm()
        clock.toggle_time_format()

        self.assertEqual(clock.time_format, TIME_FORMAT_12H)
        self.assertRegex(clock.time.text(), r"^\d{2}:\d{2}:\d{2} [AP]M$")

        reloaded = self._clock()
        self.assertEqual(len(reloaded.alarms), 1)
        self.assertEqual(reloaded.alarms[0]["repeat"], REPEAT_WEEKDAYS)
        self.assertEqual(reloaded.time_format, TIME_FORMAT_12H)

        reloaded.alarm_list.setCurrentRow(0)
        reloaded.select_alarm(reloaded.alarm_list.item(0))
        reloaded.alarm_hour.setValue(9)
        reloaded.add_or_update_alarm()
        self.assertEqual(reloaded.alarms[0]["hour"], 9)
        self.assertEqual(len(reloaded.alarms), 1)

    def test_invalid_and_corrupt_configurations_are_ignored(self):
        self.alarms_file.write_text("{broken", encoding="utf-8")
        clock = self._clock()
        self.assertEqual(clock.alarms, [])

        clock.close()
        self._write({
            "alarms": [
                {"hour": 99, "minute": 0},
                {"hour": 7, "minute": 30, "repeat": "nonsense"},
                "not an object",
            ]
        })
        reloaded = self._clock()
        self.assertEqual(len(reloaded.alarms), 1)
        self.assertEqual(reloaded.alarms[0]["repeat"], REPEAT_DAILY)


if __name__ == "__main__":
    unittest.main()
