from datetime import datetime
from PySide6.QtCore import Qt, QElapsedTimer, QTimer
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QListWidget, QPushButton, QSpinBox, QVBoxLayout,
)
from apps.base_app import BaseApp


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

    def refresh(self):
        now = datetime.now()
        self.time.setText(now.strftime("%H:%M:%S"))
        self.date.setText(now.strftime("%A, %B %d, %Y"))
        self._refresh_stopwatch()
        self._refresh_countdown()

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
            return
        self.countdown_display.setText(self._format_duration(remaining))

    def reset_countdown(self):
        self.timer_running = False
        self.timer_remaining_ms = 0
        self.countdown_toggle.setText("Start")
        self.countdown_message.setText("Set a duration, then start.")
        self.countdown_display.setText("00:00:00")
