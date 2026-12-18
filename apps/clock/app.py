"""Clock coordinator for the TV-first dashboard.

Timer and alarm values live here; ``apps/clock/ui.py`` only renders them.
Every control emits the same high-level actions as the old clock layout, so
keyboard, remote and gamepad input all reach the original behaviour.
"""

import uuid
from datetime import datetime, timedelta

from PySide6.QtCore import Qt, QElapsedTimer, QTimer
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QListWidgetItem, QPushButton, QStackedWidget,
    QVBoxLayout,
)

from apps.base_app import BaseApp
from apps.clock.ui import (
    AlarmsPage, CountdownPage, DashboardPage, Sidebar, StopwatchPage, TVPage,
    TimeHero, TVList,
)
from core.alarm_sounds import (
    DEFAULT_TONE_ID, DEFAULT_TONES, TONE_IDS, TonePlayer, tone_label,
)
from core.alarm_schedule import (
    REPEAT_DAILY, REPEAT_LABELS, REPEAT_ONCE, TIME_FORMAT_24H,
    TIME_FORMAT_12H, due_alarms, format_clock_date, format_clock_time,
    local_now, next_occurrence, normalize_alarm, normalize_repeat,
    normalize_time_format, occurrence_key,
)
from core.config import CONFIG_DIR, load_json, save_json

ALARMS_FILE = CONFIG_DIR / "alarms.json"
RING_SECONDS = 60
SNOOZE_MINUTES = 5
ARROWS = (
    Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down,
)


class App(BaseApp):
    def __init__(self):
        super().__init__("Clock - MiddleTV")
        self.stopwatch_elapsed_ms = 0
        self.stopwatch_clock = QElapsedTimer()
        self.stopwatch_running = False
        self.stopwatch_laps = 0
        self.timer_remaining_ms = 0
        self.timer_clock = QElapsedTimer()
        self.timer_running = False
        self._player = TonePlayer()
        self._alarms_file = ALARMS_FILE
        self._load_alarms()
        self._ringing_alarm_id = ""
        self._ringing_label = ""
        self._ring_started = None
        self._snooze_until = None
        self._selected_alarm_id = ""

        self._build()

        # Display refresh and alarm dispatch are separate loops: an alarm is
        # still evaluated if the visible clock refresh is slowed or skipped.
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(1000)

        self.alarm_timer = QTimer(self)
        self.alarm_timer.timeout.connect(self._poll_alarms)
        self.alarm_timer.start(1000)
        self.refresh()
        self._poll_alarms()

    # ---- TV shell --------------------------------------------------------
    def _build(self):
        self.setObjectName("clockApp")
        self.apply_theme()

        self.hero = TimeHero()
        self.time = self.hero.time
        self.date = self.hero.date

        self.sidebar = Sidebar()
        self.sidebar.setMinimumWidth(240)
        self.sidebar.setMaximumWidth(300)

        self.dashboard = DashboardPage(format_toggle=self.hero.format_toggle)
        self.stopwatch_page = StopwatchPage()
        self.countdown_page = CountdownPage()
        self.alarms_page = AlarmsPage()
        self.pages = {
            "home": self.dashboard,
            "stopwatch": self.stopwatch_page,
            "countdown": self.countdown_page,
            "alarms": self.alarms_page,
        }
        self.stack = QStackedWidget()
        for page in self.pages.values():
            self.stack.addWidget(page)

        content = QHBoxLayout()
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(0)
        content.addWidget(self.sidebar)
        content.addWidget(self.stack, 1)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self.hero)
        root.addLayout(content, 1)

        # Compatibility handles used by existing clock integrations/tests.
        self.stopwatch_display = self.stopwatch_page.display
        self.stopwatch_toggle = self.stopwatch_page.toggle
        self.laps = self.stopwatch_page.laps
        self.countdown_display = self.countdown_page.display
        self.countdown_message = self.countdown_page.message
        self.countdown_toggle = self.countdown_page.toggle
        self.timer_hours = self.countdown_page.hours
        self.timer_minutes = self.countdown_page.minutes
        self.timer_seconds = self.countdown_page.seconds
        self.alarm_status = self.alarms_page.status
        self.alarm_repeat = self.alarms_page.repeat
        self.snooze_alarm_button = self.alarms_page.snooze
        self.time_format_button = self.hero.format_toggle
        self.alarm_hour = self.alarms_page.hour
        self.alarm_minute = self.alarms_page.minute
        self.alarm_tone = self.alarms_page.tone
        self.alarm_list = self.alarms_page.alarm_list
        self.stop_alarm_button = self.alarms_page.stop_alarm

        self._connect_ui()
        self._refresh_alarm_list()
        self._show_page("home")

    def _connect_ui(self):
        self.sidebar.navigate.connect(self._open_section)
        self.dashboard.activated.connect(self._open_section)
        self.dashboard.navigation.connect(self._move_dashboard)

        self.stopwatch_page.toggle.clicked.connect(self.toggle_stopwatch)
        self.stopwatch_page.lap.clicked.connect(self.record_lap)
        self.stopwatch_page.reset.clicked.connect(self.reset_stopwatch)
        self.laps.navigation.connect(
            lambda key: self._navigate_list(self.laps, key)
        )

        self._bind_stepper(self.countdown_page.hours_down, self.timer_hours, -1)
        self._bind_stepper(self.countdown_page.hours_up, self.timer_hours, 1)
        self._bind_stepper(self.countdown_page.minutes_down, self.timer_minutes, -1)
        self._bind_stepper(self.countdown_page.minutes_up, self.timer_minutes, 1)
        self._bind_stepper(self.countdown_page.seconds_down, self.timer_seconds, -1)
        self._bind_stepper(self.countdown_page.seconds_up, self.timer_seconds, 1)
        self.countdown_page.toggle.clicked.connect(self.toggle_countdown)
        self.countdown_page.reset.clicked.connect(self.reset_countdown)

        self._bind_stepper(self.alarms_page.hour_down, self.alarm_hour, -1)
        self._bind_stepper(self.alarms_page.hour_up, self.alarm_hour, 1)
        self._bind_stepper(self.alarms_page.minute_down, self.alarm_minute, -1)
        self._bind_stepper(self.alarms_page.minute_up, self.alarm_minute, 1)
        self.alarms_page.tone_prev.clicked.connect(lambda checked=False: self._step_tone(-1))
        self.alarms_page.tone_next.clicked.connect(lambda checked=False: self._step_tone(1))
        self.alarms_page.preview.clicked.connect(self.preview_tone)
        self.stop_alarm_button.clicked.connect(self.stop_alarm)
        self.snooze_alarm_button.clicked.connect(self.snooze_alarm)
        self.alarms_page.add.clicked.connect(self.add_or_update_alarm)
        self.alarms_page.toggle.clicked.connect(self.toggle_alarm)
        self.alarms_page.remove.clicked.connect(self.remove_alarm)
        self.time_format_button.clicked.connect(self.toggle_time_format)
        self.alarm_list.navigation.connect(
            lambda key: self._navigate_list(self.alarm_list, key)
        )
        self.alarm_list.itemActivated.connect(self.select_alarm)
        self.alarm_list.itemClicked.connect(self.select_alarm)

        for field in (
            self.timer_hours, self.timer_minutes, self.timer_seconds,
            self.alarm_hour, self.alarm_minute, self.alarm_tone,
            self.alarm_repeat,
        ):
            field.navigation.connect(lambda key: self._navigate_page(key))

    def _bind_stepper(self, button, field, delta):
        button.clicked.connect(
            lambda checked=False, field=field, delta=delta: self._step_spin(field, delta)
        )

    @staticmethod
    def _step_spin(field, delta):
        field.setValue(field.value() + delta)

    def _step_tone(self, delta):
        count = self.alarm_tone.count()
        if count:
            index = (self.alarm_tone.currentIndex() + delta) % count
            self.alarm_tone.setCurrentIndex(index)

    def _open_section(self, section):
        if section in self.pages:
            self._show_page(section)

    def _show_page(self, name):
        page = self.pages.get(name)
        if page is None:
            return
        self.stack.setCurrentWidget(page)
        self._current_page = name
        self.sidebar.set_active(name)
        target = page.first_card() if name == "home" else page.default_focus()
        if target is not None:
            target.setFocus()
        self._update_dashboard_summaries()

    def handle_back(self):
        if self._current_page != "home" and self._current_page in self.pages:
            self._show_page("home")
            return True
        return False

    def handle_gamepad_action(self, action):
        if action in ("previous_section", "next_section"):
            order = [key for key in self.pages if key in self.sidebar.order()]
            if self._current_page in order and order:
                step = -1 if action == "previous_section" else 1
                index = (order.index(self._current_page) + step) % len(order)
                self._show_page(order[index])
                return True
        # None leaves all other gamepad actions to the shared fallback.
        return None

    def keyPressEvent(self, event):
        key = event.key()
        if key in ARROWS and self._navigate(key):
            event.accept()
            return
        focus = QApplication.focusWidget()
        if (
            key in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
            and isinstance(focus, QPushButton)
            and focus.isEnabled()
        ):
            # TV remotes use Enter as Select; QPushButton only does that for
            # default buttons, so activate the focused button explicitly.
            focus.click()
            event.accept()
            return
        super().keyPressEvent(event)

    def _navigate(self, key):
        focus = QApplication.focusWidget()
        sidebar_focused = any(
            button is focus or (focus is not None and button.isAncestorOf(focus))
            for button in self.sidebar.buttons.values()
        )
        if sidebar_focused:
            return self._move_sidebar(key)
        if self._current_page == "home":
            cards = list(self.dashboard.cards.values())
            card_focused = any(
                card is focus or (focus is not None and card.isAncestorOf(focus))
                for card in cards
            )
            if card_focused:
                return self._move_dashboard(key)
        return self._navigate_page(key)

    def _move_sidebar(self, key):
        order = self.sidebar.order()
        if not order:
            return False
        focus = QApplication.focusWidget()
        current = 0
        for index, button in enumerate(self.sidebar.buttons.values()):
            if button is focus:
                current = index
                break
        step = -1 if key in (Qt.Key.Key_Left, Qt.Key.Key_Up) else 1
        target = self.sidebar.buttons[order[(current + step) % len(order)]]
        target.setFocus()
        return True

    def _move_dashboard(self, key):
        cards = list(self.dashboard.cards.values())
        if not cards:
            return False
        if key == Qt.Key.Key_Up:
            self.sidebar.buttons["home"].setFocus()
            return True
        if key == Qt.Key.Key_Down:
            cards[0].setFocus()
            return True
        focus = QApplication.focusWidget()
        index = 0
        for position, card in enumerate(cards):
            if card is focus or (focus is not None and card.isAncestorOf(focus)):
                index = position
                break
        step = -1 if key == Qt.Key.Key_Left else 1
        cards[(index + step) % len(cards)].setFocus()
        return True

    def _navigate_list(self, list_widget, key):
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down) and isinstance(list_widget, TVList):
            return list_widget.move_selection(key)
        return self._navigate_page(key)

    def _navigate_page(self, key):
        page = self.pages.get(self._current_page)
        if isinstance(page, TVPage):
            sidebar_button = self.sidebar.buttons.get(
                self._current_page, self.sidebar.buttons["home"]
            )
            return page.move_focus(key, on_up=sidebar_button.setFocus)
        return False

    # ---- alarms ----------------------------------------------------------
    def _load_alarms(self):
        try:
            data = load_json(self._alarms_file, {})
        except Exception:
            data = {}
        if not isinstance(data, dict):
            data = {}
        alarms = []
        for item in data.get("alarms", []) if isinstance(data.get("alarms"), list) else []:
            alarm = normalize_alarm(
                item, tone_ids=TONE_IDS, default_tone=DEFAULT_TONE_ID
            )
            if alarm is not None:
                alarms.append(alarm)
        self.alarms = alarms
        fired = data.get("fired", {})
        self._fired = dict(fired) if isinstance(fired, dict) else {}
        fired_keys = data.get("fired_keys", [])
        self._fired_keys = (
            {str(key) for key in fired_keys}
            if isinstance(fired_keys, list) else set()
        )
        self.time_format = normalize_time_format(data.get("time_format"))

    def _save_alarms(self):
        save_json(self._alarms_file, {
            "alarms": self.alarms,
            "fired": self._fired,
            "fired_keys": sorted(self._fired_keys),
            "time_format": self.time_format,
        })

    def _refresh_alarm_list(self):
        self.alarm_list.clear()
        for alarm in self.alarms:
            repeat = REPEAT_LABELS.get(
                normalize_repeat(alarm.get("repeat")), "Every day"
            )
            label = (
                f"{alarm['hour']:02d}:{alarm['minute']:02d} — "
                f"{tone_label(alarm['tone'])} — {repeat} — "
                f"{'On' if alarm['enabled'] else 'Off'}"
            )
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, alarm["id"])
            self.alarm_list.addItem(item)
            if alarm["id"] == self._selected_alarm_id:
                item.setSelected(True)
        self._update_alarm_status()
        self._update_dashboard_summaries()

    def _update_alarm_status(self):
        if self._ringing_alarm_id:
            self.alarm_status.setText(
                f"Alarm ringing ({self._ringing_label}) — press Stop Alarm."
            )
            return
        if self._snooze_until is not None:
            self.alarm_status.setText(
                f"Alarm snoozed until {self._snooze_until.strftime('%H:%M')} "
                "— press Stop Alarm to cancel."
            )
            return
        enabled = [alarm for alarm in self.alarms if alarm["enabled"]]
        if not enabled:
            self.alarm_status.setText("No alarms enabled. Add one or switch one on.")
            return
        times = ", ".join(
            f"{alarm['hour']:02d}:{alarm['minute']:02d}" for alarm in enabled[:3]
        )
        more = " …" if len(enabled) > 3 else ""
        self.alarm_status.setText(f"{len(enabled)} alarm(s) set: {times}{more}")

    def _selected_alarm(self):
        for alarm in self.alarms:
            if alarm["id"] == self._selected_alarm_id:
                return alarm
        return None

    def select_alarm(self, item):
        self._selected_alarm_id = item.data(Qt.ItemDataRole.UserRole) or ""
        alarm = self._selected_alarm()
        if alarm is not None:
            self.alarm_hour.setValue(alarm["hour"])
            self.alarm_minute.setValue(alarm["minute"])
            tone = self.alarm_tone.findData(alarm["tone"])
            if tone >= 0:
                self.alarm_tone.setCurrentIndex(tone)
            repeat = self.alarm_repeat.findData(
                normalize_repeat(alarm.get("repeat"))
            )
            if repeat >= 0:
                self.alarm_repeat.setCurrentIndex(repeat)
        self._refresh_alarm_list()

    def _editor_alarm(self, *, alarm_id=None):
        repeat = normalize_repeat(self.alarm_repeat.currentData())
        alarm = {
            "id": alarm_id or uuid.uuid4().hex,
            "hour": self.alarm_hour.value(),
            "minute": self.alarm_minute.value(),
            "tone": self.alarm_tone.currentData() or DEFAULT_TONE_ID,
            "repeat": repeat,
            "enabled": True,
        }
        if repeat == REPEAT_ONCE:
            occurrence = next_occurrence(alarm, local_now())
            alarm["date"] = (
                occurrence.date().isoformat() if occurrence is not None
                else local_now().date().isoformat()
            )
        return alarm

    def add_alarm(self):
        alarm = self._editor_alarm()
        self.alarms.append(alarm)
        self._selected_alarm_id = alarm["id"]
        self._save_alarms()
        self._refresh_alarm_list()
        self._update_sidebar_status()
        return alarm

    def add_or_update_alarm(self):
        selected = self._selected_alarm()
        if selected is None:
            return self.add_alarm()
        replacement = self._editor_alarm(alarm_id=selected["id"])
        replacement["enabled"] = selected["enabled"]
        self.alarms = [
            replacement if alarm["id"] == selected["id"] else alarm
            for alarm in self.alarms
        ]
        if self._ringing_alarm_id == selected["id"]:
            self.stop_alarm()
        self._save_alarms()
        self._refresh_alarm_list()
        self._update_sidebar_status()
        return replacement

    def toggle_time_format(self):
        self.time_format = (
            TIME_FORMAT_12H if self.time_format == TIME_FORMAT_24H
            else TIME_FORMAT_24H
        )
        self._save_alarms()
        self.refresh()

    def toggle_alarm(self):
        alarm = self._selected_alarm()
        if alarm is None:
            return
        alarm["enabled"] = not alarm["enabled"]
        self._save_alarms()
        self._refresh_alarm_list()
        self._update_sidebar_status()

    def remove_alarm(self):
        alarm = self._selected_alarm()
        if alarm is None:
            return
        if self._ringing_alarm_id == alarm["id"]:
            self.stop_alarm()
        self.alarms = [other for other in self.alarms if other["id"] != alarm["id"]]
        self._selected_alarm_id = ""
        self._save_alarms()
        self._refresh_alarm_list()
        self._update_sidebar_status()

    def preview_tone(self):
        self.play_tone(self.alarm_tone.currentData() or DEFAULT_TONE_ID)

    def play_tone(self, tone_id=DEFAULT_TONE_ID, *, loop=False):
        return self._player.play(tone_id, loop=loop)

    def _start_alarm(self, alarm, when=None):
        self._ringing_alarm_id = alarm["id"]
        self._ringing_label = f"{alarm['hour']:02d}:{alarm['minute']:02d}"
        self._ring_started = datetime.now().astimezone()
        self._snooze_until = None
        if when is not None:
            key = occurrence_key(alarm["id"], when)
            self._fired_keys.add(key)
            self._fired[alarm["id"]] = when.strftime("%Y-%m-%d")
            self._save_alarms()
        self.stop_alarm_button.setEnabled(True)
        self.snooze_alarm_button.setEnabled(True)
        self.play_tone(alarm["tone"], loop=True)
        self._update_alarm_status()
        self._update_dashboard_summaries()

    def stop_alarm(self):
        self._player.stop()
        self._ringing_alarm_id = ""
        self._ring_started = None
        self._snooze_until = None
        self.stop_alarm_button.setEnabled(False)
        self.snooze_alarm_button.setEnabled(False)
        self._update_alarm_status()
        self._update_dashboard_summaries()

    def snooze_alarm(self):
        if not self._ringing_alarm_id:
            return
        alarm = self._selected_alarm()
        if alarm is None or alarm["id"] != self._ringing_alarm_id:
            alarm = next(
                (item for item in self.alarms if item["id"] == self._ringing_alarm_id),
                None,
            )
        self._player.stop()
        self._ringing_alarm_id = ""
        self._ring_started = None
        self._snooze_until = local_now() + timedelta(minutes=SNOOZE_MINUTES)
        self.stop_alarm_button.setEnabled(False)
        self.snooze_alarm_button.setEnabled(False)
        if alarm is not None:
            self._snooze_alarm = alarm
        self._update_alarm_status()
        self._update_dashboard_summaries()

    def _poll_alarms(self):
        """Dedicated alarm loop, independent of the display refresh timer."""
        self._check_alarms(local_now())

    def _check_alarms(self, now):
        now = now if now.tzinfo is not None else now.astimezone()
        if self._ringing_alarm_id:
            if (now - self._ring_started).total_seconds() >= RING_SECONDS:
                self.stop_alarm()
            return
        if self._snooze_until is not None:
            if now < self._snooze_until:
                return
            alarm = getattr(self, "_snooze_alarm", None)
            self._snooze_until = None
            if alarm is not None:
                self._start_alarm(alarm)
            return
        due = due_alarms(
            self.alarms,
            self._fired,
            now,
            fired_keys=self._fired_keys,
        )
        if due:
            alarm, when = due[0]
            self._start_alarm(alarm, when)

    def closeEvent(self, event):
        self._player.stop()
        super().closeEvent(event)

    def refresh(self):
        now = local_now()
        self.time.setText(format_clock_time(now, self.time_format))
        self.date.setText(format_clock_date(now))
        self.time_format_button.setText(
            "12H" if self.time_format == TIME_FORMAT_12H else "24H"
        )
        self._refresh_stopwatch()
        self._refresh_countdown()
        self._check_alarms(now)
        self._update_dashboard_summaries()
        self._update_sidebar_status()

    # ---- stopwatch -------------------------------------------------------
    def _stopwatch_value(self):
        elapsed = self.stopwatch_clock.elapsed() if self.stopwatch_running else 0
        return self.stopwatch_elapsed_ms + elapsed

    def _refresh_stopwatch(self):
        self.stopwatch_display.setText(self._format_duration(self._stopwatch_value()))
        self._update_dashboard_summaries()
        self._update_sidebar_status()

    def toggle_stopwatch(self):
        if self.stopwatch_running:
            self.stopwatch_elapsed_ms = self._stopwatch_value()
            self.stopwatch_running = False
            self.stopwatch_toggle.setText("Start")
        else:
            self.stopwatch_clock.start()
            self.stopwatch_running = True
            self.stopwatch_toggle.setText("Pause")
        self._refresh_stopwatch()

    def record_lap(self):
        elapsed = self._stopwatch_value()
        if elapsed <= 0:
            return
        self.stopwatch_laps += 1
        self.laps.insertItem(
            0, f"Lap {self.stopwatch_laps:02d} - {self._format_duration(elapsed)}",
        )
        self._update_dashboard_summaries()

    def reset_stopwatch(self):
        self.stopwatch_running = False
        self.stopwatch_elapsed_ms = 0
        self.stopwatch_laps = 0
        self.stopwatch_toggle.setText("Start")
        self.stopwatch_display.setText("00:00:00")
        self.laps.clear()
        self._update_dashboard_summaries()
        self._update_sidebar_status()

    # ---- countdown -------------------------------------------------------
    def _selected_countdown_ms(self):
        seconds = (
            self.timer_hours.value() * 3600
            + self.timer_minutes.value() * 60
            + self.timer_seconds.value()
        )
        return seconds * 1000

    def _countdown_value(self):
        elapsed = self.timer_clock.elapsed() if self.timer_running else 0
        return max(0, self.timer_remaining_ms - elapsed)

    def toggle_countdown(self):
        if self.timer_running:
            self.timer_remaining_ms = self._countdown_value()
            self.timer_running = False
            self.countdown_toggle.setText("Start")
            self._refresh_countdown()
            return
        if self.timer_remaining_ms <= 0:
            self.timer_remaining_ms = self._selected_countdown_ms()
        if self.timer_remaining_ms <= 0:
            self.countdown_message.setText("Enter a duration to start.")
            self._update_dashboard_summaries()
            return
        self.countdown_message.setText("")
        self.timer_clock.start()
        self.timer_running = True
        self.countdown_toggle.setText("Pause")
        self._refresh_countdown()

    def _refresh_countdown(self):
        remaining = self._countdown_value()
        if self.timer_running and remaining == 0:
            self.timer_running = False
            self.timer_remaining_ms = 0
            self.countdown_toggle.setText("Start")
            self.countdown_message.setText("Timer complete.")
            self.play_tone(DEFAULT_TONE_ID)
            self._update_dashboard_summaries()
            return
        self.countdown_display.setText(self._format_duration(remaining))
        self._update_dashboard_summaries()

    def reset_countdown(self):
        self.timer_running = False
        self.timer_remaining_ms = 0
        self.countdown_toggle.setText("Start")
        self.countdown_message.setText("Set a duration, then start.")
        self.countdown_display.setText("00:00:00")
        self._update_dashboard_summaries()

    @staticmethod
    def _format_duration(milliseconds):
        seconds = max(0, milliseconds) // 1000
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"

    # ---- dashboard summaries --------------------------------------------
    def _update_dashboard_summaries(self):
        if self.stopwatch_running:
            state = "Running"
        elif self.stopwatch_elapsed_ms > 0:
            state = "Paused"
        else:
            state = "Ready"
        self.dashboard.set_summary(
            "stopwatch", f"{self._format_duration(self._stopwatch_value())} · {state}"
        )
        if self.timer_running:
            timer_summary = f"{self._format_duration(self._countdown_value())} · Running"
        elif self.timer_remaining_ms > 0:
            timer_summary = f"{self._format_duration(self._countdown_value())} · Paused"
        else:
            timer_summary = "Set a duration, then start."
        self.dashboard.set_summary("countdown", timer_summary)
        self._update_alarm_status()
        self.hero.set_summary(self.alarm_status.text())

    def _update_sidebar_status(self):
        if self.stopwatch_running:
            stopwatch_state = "running"
        elif self.stopwatch_elapsed_ms > 0:
            stopwatch_state = "paused"
        else:
            stopwatch_state = "ready"
        enabled = sum(1 for alarm in self.alarms if alarm["enabled"])
        self.sidebar.set_status(
            f"Stopwatch {stopwatch_state} · {enabled} alarm(s) enabled"
        )
