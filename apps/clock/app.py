import uuid
from datetime import datetime
from PySide6.QtCore import Qt, QElapsedTimer, QTimer
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QPushButton, QSpinBox, QVBoxLayout,
)
from apps.base_app import BaseApp
from core.alarm_sounds import (
    DEFAULT_TONE_ID, DEFAULT_TONES, TONE_IDS, TonePlayer, tone_label,
)
from core.config import CONFIG_DIR, load_json, save_json

ALARMS_FILE = CONFIG_DIR / "alarms.json"
RING_SECONDS = 60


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
        self._selected_alarm_id = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(48, 36, 48, 36)
        layout.setSpacing(18)
        self.time = QLabel()
        self.time.setAlignment(Qt.AlignCenter)
        self.time.setStyleSheet("font-size: 120px; font-weight: 700;")
        self.date = QLabel()
        self.date.setAlignment(Qt.AlignCenter)
        self.date.setObjectName("muted")
        self.date.setStyleSheet("font-size: 34px;")
        layout.addWidget(self.time)
        layout.addWidget(self.date)

        tools = QHBoxLayout()
        tools.setSpacing(18)
        tools.addWidget(self._build_stopwatch(), 1)
        tools.addWidget(self._build_timer(), 1)
        tools.addWidget(self._build_alarms(), 1)
        layout.addLayout(tools, 1)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(1000)
        self.refresh()

    def _build_stopwatch(self):
        panel = QFrame()
        panel.setObjectName("panel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(24, 20, 24, 20)
        title = QLabel("Stopwatch")
        title.setStyleSheet("font-size: 26px; font-weight: 700;")
        self.stopwatch_display = QLabel("00:00:00")
        self.stopwatch_display.setAlignment(Qt.AlignCenter)
        self.stopwatch_display.setStyleSheet("font-size: 48px; font-weight: 700;")
        controls = QHBoxLayout()
        self.stopwatch_toggle = QPushButton("Start")
        lap = QPushButton("Lap")
        reset = QPushButton("Reset")
        for button in (self.stopwatch_toggle, lap, reset):
            button.setMinimumHeight(50)
        self.stopwatch_toggle.clicked.connect(self.toggle_stopwatch)
        lap.clicked.connect(self.record_lap)
        reset.clicked.connect(self.reset_stopwatch)
        controls.addWidget(self.stopwatch_toggle)
        controls.addWidget(lap)
        controls.addWidget(reset)
        self.laps = QListWidget()
        self.laps.setFocusPolicy(Qt.StrongFocus)
        layout.addWidget(title)
        layout.addWidget(self.stopwatch_display)
        layout.addLayout(controls)
        layout.addWidget(self.laps, 1)
        return panel

    def _build_timer(self):
        panel = QFrame()
        panel.setObjectName("panel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(24, 20, 24, 20)
        title = QLabel("Countdown Timer")
        title.setStyleSheet("font-size: 26px; font-weight: 700;")
        self.countdown_message = QLabel("Set a duration, then start.")
        self.countdown_message.setObjectName("muted")

        inputs = QHBoxLayout()
        self.timer_hours = self._duration_input(99)
        self.timer_minutes = self._duration_input(59)
        self.timer_seconds = self._duration_input(59)
        for label, field in (
            ("Hours", self.timer_hours),
            ("Minutes", self.timer_minutes),
            ("Seconds", self.timer_seconds),
        ):
            column = QVBoxLayout()
            caption = QLabel(label)
            caption.setObjectName("muted")
            caption.setAlignment(Qt.AlignCenter)
            column.addWidget(caption)
            column.addWidget(field)
            inputs.addLayout(column)

        self.countdown_display = QLabel("00:00:00")
        self.countdown_display.setAlignment(Qt.AlignCenter)
        self.countdown_display.setStyleSheet("font-size: 48px; font-weight: 700;")
        controls = QHBoxLayout()
        self.countdown_toggle = QPushButton("Start")
        reset = QPushButton("Reset")
        for button in (self.countdown_toggle, reset):
            button.setMinimumHeight(50)
        self.countdown_toggle.clicked.connect(self.toggle_countdown)
        reset.clicked.connect(self.reset_countdown)
        controls.addWidget(self.countdown_toggle)
        controls.addWidget(reset)
        layout.addWidget(title)
        layout.addWidget(self.countdown_message)
        layout.addLayout(inputs)
        layout.addStretch()
        layout.addWidget(self.countdown_display)
        layout.addStretch()
        layout.addLayout(controls)
        return panel

    def _build_alarms(self):
        panel = QFrame()
        panel.setObjectName("panel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(10)

        title = QLabel("Alarms")
        title.setStyleSheet("font-size: 26px; font-weight: 700;")
        self.alarm_status = QLabel("No alarms set.")
        self.alarm_status.setObjectName("muted")
        self.alarm_status.setWordWrap(True)

        time_row = QHBoxLayout()
        self.alarm_hour = self._duration_input(23)
        self.alarm_minute = self._duration_input(59)
        for caption, field in (("Hour", self.alarm_hour), ("Minute", self.alarm_minute)):
            column = QVBoxLayout()
            label = QLabel(caption)
            label.setObjectName("muted")
            label.setAlignment(Qt.AlignCenter)
            column.addWidget(label)
            column.addWidget(field)
            time_row.addLayout(column)

        self.alarm_tone = QComboBox()
        self.alarm_tone.setMinimumHeight(48)
        for tone in DEFAULT_TONES:
            self.alarm_tone.addItem(tone.label, tone.id)
        index = self.alarm_tone.findData(DEFAULT_TONE_ID)
        if index >= 0:
            self.alarm_tone.setCurrentIndex(index)

        preview = QPushButton("Preview Tone")
        self.stop_alarm_button = QPushButton("Stop Alarm")
        self.stop_alarm_button.setEnabled(False)

        add = QPushButton("Add Alarm")
        toggle = QPushButton("On / Off")
        remove = QPushButton("Remove")
        for button in (preview, self.stop_alarm_button, add, toggle, remove):
            button.setMinimumHeight(50)

        preview.clicked.connect(self.preview_tone)
        self.stop_alarm_button.clicked.connect(self.stop_alarm)
        add.clicked.connect(self.add_alarm)
        toggle.clicked.connect(self.toggle_alarm)
        remove.clicked.connect(self.remove_alarm)

        self.alarm_list = QListWidget()
        self.alarm_list.setFocusPolicy(Qt.StrongFocus)
        self.alarm_list.itemActivated.connect(self.select_alarm)
        self.alarm_list.itemClicked.connect(self.select_alarm)

        actions = QHBoxLayout()
        actions.addWidget(add)
        actions.addWidget(toggle)
        actions.addWidget(remove)

        layout.addWidget(title)
        layout.addWidget(self.alarm_status)
        layout.addLayout(time_row)
        layout.addWidget(self.alarm_tone)
        layout.addWidget(preview)
        layout.addWidget(self.stop_alarm_button)
        layout.addWidget(self.alarm_list, 1)
        layout.addLayout(actions)
        self._refresh_alarm_list()
        return panel

    @staticmethod
    def _duration_input(maximum):
        field = QSpinBox()
        field.setRange(0, maximum)
        field.setAlignment(Qt.AlignCenter)
        field.setMinimumHeight(48)
        field.setMinimumWidth(84)
        return field

    @staticmethod
    def _format_duration(milliseconds):
        seconds = max(0, milliseconds) // 1000
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"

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
            if not isinstance(item, dict):
                continue
            try:
                hour = int(item.get("hour", -1))
                minute = int(item.get("minute", -1))
            except (TypeError, ValueError):
                continue
            if not (0 <= hour <= 23 and 0 <= minute <= 59):
                continue
            tone = item.get("tone")
            alarms.append({
                "id": str(item.get("id") or uuid.uuid4().hex),
                "hour": hour,
                "minute": minute,
                "tone": tone if tone in TONE_IDS else DEFAULT_TONE_ID,
                "enabled": bool(item.get("enabled", True)),
            })
        self.alarms = alarms
        fired = data.get("fired", {})
        self._fired = dict(fired) if isinstance(fired, dict) else {}

    def _save_alarms(self):
        save_json(self._alarms_file, {"alarms": self.alarms, "fired": self._fired})

    def _refresh_alarm_list(self):
        self.alarm_list.clear()
        for alarm in self.alarms:
            label = (
                f"{alarm['hour']:02d}:{alarm['minute']:02d} — "
                f"{tone_label(alarm['tone'])} — "
                f"{'On' if alarm['enabled'] else 'Off'}"
            )
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, alarm["id"])
            self.alarm_list.addItem(item)
            if alarm["id"] == self._selected_alarm_id:
                item.setSelected(True)
        self._update_alarm_status()

    def _update_alarm_status(self):
        if self._ringing_alarm_id:
            self.alarm_status.setText(
                f"Alarm ringing ({self._ringing_label}) — press Stop Alarm."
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
        self._refresh_alarm_list()

    def add_alarm(self):
        alarm = {
            "id": uuid.uuid4().hex,
            "hour": self.alarm_hour.value(),
            "minute": self.alarm_minute.value(),
            "tone": self.alarm_tone.currentData() or DEFAULT_TONE_ID,
            "enabled": True,
        }
        self.alarms.append(alarm)
        self._selected_alarm_id = alarm["id"]
        self._save_alarms()
        self._refresh_alarm_list()

    def toggle_alarm(self):
        alarm = self._selected_alarm()
        if alarm is None:
            return
        alarm["enabled"] = not alarm["enabled"]
        self._save_alarms()
        self._refresh_alarm_list()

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

    def preview_tone(self):
        self.play_tone(self.alarm_tone.currentData() or DEFAULT_TONE_ID)

    def play_tone(self, tone_id=DEFAULT_TONE_ID, *, loop=False):
        return self._player.play(tone_id, loop=loop)

    def _start_alarm(self, alarm):
        self._ringing_alarm_id = alarm["id"]
        self._ringing_label = f"{alarm['hour']:02d}:{alarm['minute']:02d}"
        self._ring_started = datetime.now()
        self.stop_alarm_button.setEnabled(True)
        self.play_tone(alarm["tone"], loop=True)
        self._update_alarm_status()

    def stop_alarm(self):
        self._player.stop()
        self._ringing_alarm_id = ""
        self._ring_started = None
        self.stop_alarm_button.setEnabled(False)
        self._update_alarm_status()

    def _check_alarms(self, now):
        if self._ringing_alarm_id:
            if (now - self._ring_started).total_seconds() >= RING_SECONDS:
                self.stop_alarm()
            return
        today = now.strftime("%Y-%m-%d")
        minute = now.strftime("%H:%M")
        for alarm in self.alarms:
            if not alarm["enabled"]:
                continue
            if f"{alarm['hour']:02d}:{alarm['minute']:02d}" != minute:
                continue
            if self._fired.get(alarm["id"]) == today:
                continue
            self._fired[alarm["id"]] = today
            self._save_alarms()
            self._start_alarm(alarm)
            return

    def closeEvent(self, event):
        self._player.stop()
        super().closeEvent(event)

    def handle_backspace(self):
        # Back always leaves the Clock, even from a timer or alarm field.
        self.close()
        return True

    def refresh(self):
        now = datetime.now()
        self.time.setText(now.strftime("%H:%M:%S"))
        self.date.setText(now.strftime("%A, %B %d, %Y"))
        self._refresh_stopwatch()
        self._refresh_countdown()
        self._check_alarms(now)

    def _stopwatch_value(self):
        elapsed = self.stopwatch_clock.elapsed() if self.stopwatch_running else 0
        return self.stopwatch_elapsed_ms + elapsed

    def _refresh_stopwatch(self):
        self.stopwatch_display.setText(self._format_duration(self._stopwatch_value()))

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

    def reset_stopwatch(self):
        self.stopwatch_running = False
        self.stopwatch_elapsed_ms = 0
        self.stopwatch_laps = 0
        self.stopwatch_toggle.setText("Start")
        self.stopwatch_display.setText("00:00:00")
        self.laps.clear()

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
            return
        self.countdown_display.setText(self._format_duration(remaining))

    def reset_countdown(self):
        self.timer_running = False
        self.timer_remaining_ms = 0
        self.countdown_toggle.setText("Start")
        self.countdown_message.setText("Set a duration, then start.")
        self.countdown_display.setText("00:00:00")
