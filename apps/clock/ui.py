"""TV-first presentation for the Clock app.

The coordinator in ``apps/clock/app.py`` owns every timer/alarm value. This
module only renders those values as large, remote-friendly panels: a persistent
sidebar, a time hero, three dashboard cards and three detailed tool pages.
"""

from PySide6.QtCore import Property, QPropertyAnimation, Qt, QSize, Signal
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QListWidget, QPushButton, QSizePolicy, QSpinBox, QVBoxLayout, QWidget,
)

from core.alarm_sounds import DEFAULT_TONE_ID, DEFAULT_TONES
from core.alarm_schedule import REPEAT_CHOICES, REPEAT_LABELS, REPEAT_DAILY
from core.tv_ui import (
    ACCENT, ACCENT_LIGHT, BACKGROUND, FOCUS, MUTED, PANEL, PANEL_SOFT, TEXT,
    TVSidebar, tv_button,
)

ARROWS = (
    Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down,
)


def clock_button(text, object_name, callback=None, *, wide=True):
    """TV-sized button with a large D-pad hit target."""
    button = tv_button(text, object_name, callback)
    button.setMinimumHeight(72)
    button.setMinimumWidth(168 if wide else 74)
    if not wide:
        button.setProperty("role", "step")
    return button


class TVSpinBox(QSpinBox):
    """Editable spin box whose D-pad keys move focus instead of changing value."""

    navigation = Signal(object)

    def keyPressEvent(self, event):
        if event.key() in ARROWS:
            self.navigation.emit(event.key())
            event.accept()
            return
        super().keyPressEvent(event)


class TVComboBox(QComboBox):
    """Tone picker that keeps arrows for remote navigation."""

    navigation = Signal(object)

    def keyPressEvent(self, event):
        if event.key() in ARROWS:
            self.navigation.emit(event.key())
            event.accept()
            return
        super().keyPressEvent(event)


def _duration_input(object_name, maximum):
    field = TVSpinBox()
    field.setObjectName(object_name)
    field.setRange(0, maximum)
    field.setAlignment(Qt.AlignmentFlag.AlignCenter)
    field.setMinimumHeight(76)
    field.setMinimumWidth(100)
    field.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    return field


def _page_style():
    """Shared styling: every interactive target shows a strong focus border."""
    return f"""
    QLabel {{ color: {TEXT}; background: transparent; }}
    QPushButton {{
        background: {PANEL_SOFT}; color: {TEXT};
        border: 2px solid rgba(255,255,255,42); border-radius: 18px;
        padding: 0 20px; font-size: 20px; font-weight: 700;
    }}
    QPushButton[role="step"] {{ padding: 0; font-size: 28px; min-width: 68px; }}
    QPushButton:focus {{
        background: #172437; color: {TEXT}; border: 4px solid {FOCUS};
    }}
    QPushButton:disabled {{ color: {MUTED}; border-color: rgba(255,255,255,24); }}
    QSpinBox, QComboBox {{
        background: {PANEL}; color: {TEXT};
        border: 2px solid rgba(255,255,255,42); border-radius: 16px;
        padding: 0 10px; font-size: 25px; font-weight: 700;
    }}
    QSpinBox:focus, QComboBox:focus {{
        background: #172437; border: 4px solid {FOCUS};
    }}
    QListWidget {{
        background: {PANEL}; color: {TEXT};
        border: 2px solid rgba(255,255,255,42); border-radius: 18px;
        padding: 8px; font-size: 21px;
    }}
    QListWidget:focus {{ background: #101724; border: 4px solid {FOCUS}; }}
    QListWidget::item {{ padding: 12px; border-radius: 10px; }}
    QListWidget::item:selected {{
        background: #172437; color: {TEXT}; border: 1px solid {FOCUS};
    }}
    """


class Sidebar(TVSidebar):
    """Clock navigation rail: dashboard plus the three timer tools."""

    SECTIONS = (
        ("home", "Clock", "◷"),
        ("stopwatch", "Stopwatch", "⏱"),
        ("countdown", "Countdown", "⏳"),
        ("alarms", "Alarms", "⏰"),
    )

    def __init__(self, parent=None):
        super().__init__(
            self.SECTIONS, prefix="clock", logo="CLOCK", logo_sub="TV",
            parent=parent, status="Use ◀ ▶ ▲ ▼ to browse · Enter to select",
        )


class TimeHero(QFrame):
    """Always-visible large local-time readout."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("clockTimeHero")
        self.setMinimumHeight(196)

        kicker = QLabel("LOCAL TIME")
        kicker.setObjectName("clockHeroKicker")
        self.time = QLabel("--:--:--")
        self.time.setObjectName("clockHeroTime")
        self.date = QLabel("")
        self.date.setObjectName("clockHeroDate")
        self.summary = QLabel("")
        self.summary.setObjectName("clockHeroSummary")
        self.summary.setWordWrap(True)
        self.format_toggle = QPushButton("24H")
        self.format_toggle.setObjectName("clockTimeFormat")
        self.format_toggle.setToolTip("Switch between 24-hour and 12-hour time")
        self.format_toggle.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.format_toggle.setMinimumHeight(56)
        self.format_toggle.setMinimumWidth(110)

        details = QVBoxLayout()
        details.setContentsMargins(0, 0, 0, 0)
        details.setSpacing(4)
        details.addWidget(kicker)
        details.addWidget(self.time)
        details.addWidget(self.date)
        details.addWidget(self.format_toggle, 0, Qt.AlignmentFlag.AlignLeft)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(36, 20, 36, 20)
        layout.setSpacing(28)
        layout.addLayout(details, 1)
        layout.addWidget(self.summary, 0, Qt.AlignmentFlag.AlignRight)
        self._apply_style()

    def _apply_style(self):
        self.setStyleSheet(
            f"""
            QFrame#clockTimeHero {{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
                    stop:0 #0A1A2E, stop:0.55 #0D1422, stop:1 {BACKGROUND});
                border: 1px solid rgba(110,193,255,44); border-radius: 24px;
            }}
            QLabel#clockHeroKicker {{
                color: {FOCUS}; font-size: 15px; font-weight: 800;
                letter-spacing: 3px;
            }}
            QLabel#clockHeroTime {{
                color: {TEXT}; font-size: 92px; font-weight: 800;
                font-family: Menlo, Consolas, monospace; letter-spacing: 3px;
            }}
            QLabel#clockHeroDate {{ color: {MUTED}; font-size: 24px; font-weight: 600; }}
            QLabel#clockHeroSummary {{
                color: {TEXT}; font-size: 19px; font-weight: 700;
                max-width: 460px;
            }}
            QPushButton#clockTimeFormat {{
                background: {PANEL_SOFT}; color: {TEXT}; border: 2px solid rgba(255,255,255,42);
                border-radius: 14px; font-size: 17px; font-weight: 800;
            }}
            QPushButton#clockTimeFormat:focus {{ border: 4px solid {FOCUS}; background: #172437; }}
            """
        )

    def set_summary(self, text):
        self.summary.setText(text)


class TVList(QListWidget):
    """Readable list that sends D-pad moves to the page instead of swallowing them."""

    navigation = Signal(object)

    def __init__(self, object_name, parent=None):
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSelectionMode(QListWidget.SelectionMode.SingleSelection)

    def keyPressEvent(self, event):
        if event.key() in ARROWS:
            self.navigation.emit(event.key())
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            item = self.currentItem()
            if item is not None:
                self.itemActivated.emit(item)
            event.accept()
            return
        super().keyPressEvent(event)

    def move_selection(self, key):
        count = self.count()
        if count < 1:
            return True
        row = self.currentRow()
        row = 0 if row < 0 else row
        step = -1 if key == Qt.Key.Key_Up else 1
        self.setCurrentRow((row + step) % count)
        return True


class TVPage(QWidget):
    """Base page with row-based spatial navigation for remote controls."""

    def focus_rows(self):
        return []

    def default_focus(self):
        rows = self._rows()
        return rows[0][0] if rows else None

    def _rows(self):
        rows = []
        for row in self.focus_rows():
            visible = [widget for widget in row if widget.isVisible() and widget.isEnabled()]
            if visible:
                rows.append(visible)
        return rows

    @staticmethod
    def _position(rows, focus):
        for row_index, row in enumerate(rows):
            for column, widget in enumerate(row):
                if widget is focus or (focus is not None and widget.isAncestorOf(focus)):
                    return row_index, column
        return None

    def move_focus(self, key, on_up=None):
        """Move focus through this page's rows; return True when handled."""
        rows = self._rows()
        if not rows:
            return False
        focus = QApplication.focusWidget()
        position = self._position(rows, focus)
        if position is None:
            rows[0][0].setFocus()
            return True
        row, column = position
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            step = -1 if key == Qt.Key.Key_Left else 1
            if len(rows[row]) > 1:
                column = (column + step) % len(rows[row])
            else:
                row = (row + step) % len(rows)
                column = len(rows[row]) - 1 if step < 0 else 0
        else:
            step = -1 if key == Qt.Key.Key_Up else 1
            if row == 0 and step < 0:
                if on_up is not None:
                    on_up()
                    return True
                return False
            row = (row + step) % len(rows)
            column = min(column, len(rows[row]) - 1)
        rows[row][column].setFocus()
        return True


class DashboardCard(QFrame):
    """Large focusable card that opens one of the three clock tools."""

    activated = Signal(str)
    navigation = Signal(object)

    def __init__(self, key, title, glyph, hint, parent=None):
        super().__init__(parent)
        self.key = key
        self.setObjectName(f"clockCard_{key}")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumSize(300, 290)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._glow = 0.0
        self._animation = QPropertyAnimation(self, b"glow", self)
        self._animation.setDuration(140)

        glyph_label = QLabel(glyph)
        glyph_label.setObjectName("clockCardGlyph")
        glyph_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_label = QLabel(title)
        title_label.setObjectName("clockCardTitle")
        self.summary = QLabel(hint)
        self.summary.setObjectName("clockCardSummary")
        self.summary.setWordWrap(True)
        enter = QLabel("ENTER TO OPEN  ›")
        enter.setObjectName("clockCardEnter")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 22)
        layout.setSpacing(10)
        layout.addWidget(glyph_label)
        layout.addWidget(title_label)
        layout.addWidget(self.summary, 1)
        layout.addWidget(enter)
        self._apply_style()

    def _get_glow(self):
        return self._glow

    def _set_glow(self, value):
        self._glow = float(value)
        self._apply_style()

    glow = Property(float, _get_glow, _set_glow)

    def _apply_style(self):
        focused = self._glow > 0.5
        alpha = int(42 + 210 * max(0.0, min(1.0, self._glow)))
        background = "#172437" if focused else PANEL_SOFT
        border = f"rgba(110,193,255,{alpha})" if focused else "rgba(255,255,255,34)"
        self.setStyleSheet(
            f"""
            QFrame#{self.objectName()} {{
                background: {background}; border: 3px solid {border};
                border-radius: 22px;
            }}
            QLabel#clockCardGlyph {{ color: {FOCUS}; font-size: 56px; font-weight: 800; }}
            QLabel#clockCardTitle {{ color: {TEXT}; font-size: 26px; font-weight: 800; }}
            QLabel#clockCardSummary {{ color: {TEXT}; font-size: 18px; font-weight: 600; }}
            QLabel#clockCardEnter {{
                color: {MUTED}; font-size: 14px; font-weight: 800; letter-spacing: 2px;
            }}
            """
        )

    def _animate_glow(self, value):
        self._animation.stop()
        self._animation.setStartValue(self._glow)
        self._animation.setEndValue(value)
        self._animation.start()

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self._animate_glow(1.0)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self._animate_glow(0.0)

    def mousePressEvent(self, event):
        self.setFocus()
        self.activate()
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.activate()
            event.accept()
            return
        if event.key() in ARROWS:
            # An outer scroll area would otherwise consume arrows before the
            # app sees them, so send them up to the page explicitly.
            self.navigation.emit(event.key())
            event.accept()
            return
        super().keyPressEvent(event)

    def set_summary(self, text):
        self.summary.setText(text)

    def sizeHint(self):
        return QSize(320, 300)

    def activate(self):
        self.activated.emit(self.key)


class DashboardPage(TVPage):
    """Home dashboard: three large cards for Stopwatch, Countdown and Alarms."""

    activated = Signal(str)
    navigation = Signal(object)

    CARDS = (
        ("stopwatch", "STOPWATCH", "⏱", "Start, pause and record laps."),
        ("countdown", "COUNTDOWN", "⏳", "Set a duration and count down."),
        ("alarms", "ALARMS", "⏰", "Add, edit and preview alarms."),
    )

    def __init__(self, format_toggle=None, parent=None):
        super().__init__(parent)
        self.setObjectName("clockDashboard")
        self.cards = {}
        self.format_toggle = format_toggle

        heading = QLabel("CHOOSE A TIMER")
        heading.setObjectName("clockDashboardTitle")
        hint = QLabel("Use ◀ ▶ to browse, Enter to open, Back to return here.")
        hint.setObjectName("clockDashboardHint")

        row = QHBoxLayout()
        row.setSpacing(22)
        for key, title, glyph, summary in self.CARDS:
            card = DashboardCard(key, title, glyph, summary)
            card.activated.connect(self.activated.emit)
            card.navigation.connect(self.navigation.emit)
            self.cards[key] = card
            row.addWidget(card)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(36, 26, 36, 36)
        layout.setSpacing(14)
        layout.addWidget(heading)
        layout.addWidget(hint)
        layout.addLayout(row, 1)
        self.setStyleSheet(
            f"""
            QWidget#clockDashboard {{ background: transparent; }}
            QLabel#clockDashboardTitle {{
                color: {TEXT}; font-size: 30px; font-weight: 800; letter-spacing: 3px;
            }}
            QLabel#clockDashboardHint {{ color: {MUTED}; font-size: 17px; }}
            """
        )

    def focus_rows(self):
        rows = []
        if self.format_toggle is not None:
            rows.append([self.format_toggle])
        rows.append(list(self.cards.values()))
        return rows

    def first_card(self):
        return next(iter(self.cards.values()), None)

    def set_summary(self, key, text):
        card = self.cards.get(key)
        if card is not None:
            card.set_summary(text)


class StopwatchPage(TVPage):
    """Big stopwatch readout, large controls and a readable lap list."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("clockStopwatchPage")

        title = QLabel("STOPWATCH")
        title.setObjectName("clockPageTitle")
        self.display = QLabel("00:00:00")
        self.display.setObjectName("clockStopwatchDisplay")
        self.display.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.toggle = clock_button("Start", "clockStopwatchToggle")
        self.lap = clock_button("Lap", "clockStopwatchLap")
        self.reset = clock_button("Reset", "clockStopwatchReset")
        controls = QHBoxLayout()
        controls.setSpacing(16)
        controls.addWidget(self.toggle)
        controls.addWidget(self.lap)
        controls.addWidget(self.reset)
        controls.addStretch()

        self.laps = TVList("clockLaps")
        self.laps.setMinimumHeight(240)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(36, 26, 36, 30)
        layout.setSpacing(16)
        layout.addWidget(title)
        layout.addWidget(self.display)
        layout.addLayout(controls)
        layout.addWidget(self.laps, 1)
        self.setStyleSheet(
            _page_style()
            + f"""
            QWidget#clockStopwatchPage {{ background: transparent; }}
            QLabel#clockPageTitle {{
                color: {FOCUS}; font-size: 26px; font-weight: 800; letter-spacing: 3px;
            }}
            QLabel#clockStopwatchDisplay {{
                color: {TEXT}; font-size: 76px; font-weight: 800;
                font-family: Menlo, Consolas, monospace; min-height: 116px;
            }}
            """
        )

    def focus_rows(self):
        return [[self.toggle, self.lap, self.reset], [self.laps]]

    def default_focus(self):
        return self.toggle


class CountdownPage(TVPage):
    """Countdown setup with D-pad steppers beside each editable field."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("clockCountdownPage")

        title = QLabel("COUNTDOWN TIMER")
        title.setObjectName("clockPageTitle")
        self.display = QLabel("00:00:00")
        self.display.setObjectName("clockCountdownDisplay")
        self.display.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message = QLabel("Set a duration, then start.")
        self.message.setObjectName("clockCountdownMessage")
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setWordWrap(True)

        self.hours = _duration_input("clockTimerHours", 99)
        self.minutes = _duration_input("clockTimerMinutes", 59)
        self.seconds = _duration_input("clockTimerSeconds", 59)
        self.hours_down = clock_button("−", "clockTimerHoursDown", wide=False)
        self.hours_up = clock_button("+", "clockTimerHoursUp", wide=False)
        self.minutes_down = clock_button("−", "clockTimerMinutesDown", wide=False)
        self.minutes_up = clock_button("+", "clockTimerMinutesUp", wide=False)
        self.seconds_down = clock_button("−", "clockTimerSecondsDown", wide=False)
        self.seconds_up = clock_button("+", "clockTimerSecondsUp", wide=False)

        grid = QGridLayout()
        grid.setSpacing(12)
        for column, caption in enumerate(("HOURS", "MINUTES", "SECONDS")):
            label = QLabel(caption)
            label.setObjectName("clockDurationCaption")
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            grid.addWidget(label, 0, column * 3, 1, 3)
        for column, (down, field, up) in enumerate((
            (self.hours_down, self.hours, self.hours_up),
            (self.minutes_down, self.minutes, self.minutes_up),
            (self.seconds_down, self.seconds, self.seconds_up),
        )):
            grid.addWidget(down, 1, column * 3)
            grid.addWidget(field, 1, column * 3 + 1)
            grid.addWidget(up, 1, column * 3 + 2)

        self.toggle = clock_button("Start", "clockCountdownToggle")
        self.reset = clock_button("Reset", "clockCountdownReset")
        controls = QHBoxLayout()
        controls.setSpacing(16)
        controls.addWidget(self.toggle)
        controls.addWidget(self.reset)
        controls.addStretch()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(36, 26, 36, 30)
        layout.setSpacing(14)
        layout.addWidget(title)
        layout.addWidget(self.display)
        layout.addWidget(self.message)
        layout.addLayout(grid)
        layout.addStretch()
        layout.addLayout(controls)
        self.setStyleSheet(
            _page_style()
            + f"""
            QWidget#clockCountdownPage {{ background: transparent; }}
            QLabel#clockPageTitle {{
                color: {FOCUS}; font-size: 26px; font-weight: 800; letter-spacing: 3px;
            }}
            QLabel#clockCountdownDisplay {{
                color: {TEXT}; font-size: 70px; font-weight: 800;
                font-family: Menlo, Consolas, monospace; min-height: 108px;
            }}
            QLabel#clockCountdownMessage {{ color: {MUTED}; font-size: 19px; }}
            QLabel#clockDurationCaption {{
                color: {MUTED}; font-size: 15px; font-weight: 800; letter-spacing: 2px;
            }}
            """
        )

    def focus_rows(self):
        return [
            [self.hours_down, self.hours, self.hours_up],
            [self.minutes_down, self.minutes, self.minutes_up],
            [self.seconds_down, self.seconds, self.seconds_up],
            [self.toggle, self.reset],
        ]

    def default_focus(self):
        return self.hours


class AlarmsPage(TVPage):
    """Alarm editor with big steppers, tone preview and a readable list."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("clockAlarmsPage")

        title = QLabel("ALARMS")
        title.setObjectName("clockPageTitle")
        self.status = QLabel("No alarms set.")
        self.status.setObjectName("clockAlarmStatus")
        self.status.setWordWrap(True)

        self.hour = _duration_input("clockAlarmHour", 23)
        self.minute = _duration_input("clockAlarmMinute", 59)
        self.hour_down = clock_button("−", "clockAlarmHourDown", wide=False)
        self.hour_up = clock_button("+", "clockAlarmHourUp", wide=False)
        self.minute_down = clock_button("−", "clockAlarmMinuteDown", wide=False)
        self.minute_up = clock_button("+", "clockAlarmMinuteUp", wide=False)
        time_grid = QGridLayout()
        time_grid.setSpacing(10)
        for column, caption in enumerate(("HOUR", "MINUTE")):
            label = QLabel(caption)
            label.setObjectName("clockDurationCaption")
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            time_grid.addWidget(label, 0, column * 3, 1, 3)
        for column, (down, field, up) in enumerate((
            (self.hour_down, self.hour, self.hour_up),
            (self.minute_down, self.minute, self.minute_up),
        )):
            time_grid.addWidget(down, 1, column * 3)
            time_grid.addWidget(field, 1, column * 3 + 1)
            time_grid.addWidget(up, 1, column * 3 + 2)

        self.tone_prev = clock_button("◀", "clockTonePrevious", wide=False)
        self.tone = TVComboBox()
        self.tone.setObjectName("clockAlarmTone")
        self.tone.setMinimumHeight(76)
        self.tone.setMinimumWidth(260)
        self.tone.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        for item in DEFAULT_TONES:
            self.tone.addItem(item.label, item.id)
        index = self.tone.findData(DEFAULT_TONE_ID)
        if index >= 0:
            self.tone.setCurrentIndex(index)
        self.tone_next = clock_button("▶", "clockToneNext", wide=False)
        self.preview = clock_button("Preview Tone", "clockPreviewTone")
        self.stop_alarm = clock_button("Stop Alarm", "clockStopAlarm")
        self.stop_alarm.setEnabled(False)
        self.snooze = clock_button("Snooze", "clockSnoozeAlarm")
        self.snooze.setEnabled(False)
        self.repeat = TVComboBox()
        self.repeat.setObjectName("clockAlarmRepeat")
        self.repeat.setMinimumHeight(76)
        self.repeat.setMinimumWidth(210)
        self.repeat.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        for value, label in REPEAT_CHOICES:
            self.repeat.addItem(label, value)
        default_repeat = self.repeat.findData(REPEAT_DAILY)
        if default_repeat >= 0:
            self.repeat.setCurrentIndex(default_repeat)
        tone_row = QHBoxLayout()
        tone_row.setSpacing(12)
        tone_row.addWidget(self.tone_prev)
        tone_row.addWidget(self.tone)
        tone_row.addWidget(self.tone_next)
        tone_row.addWidget(self.preview)
        tone_row.addWidget(self.stop_alarm)
        tone_row.addWidget(self.snooze)
        tone_row.addWidget(self.repeat)
        tone_row.addStretch()

        self.alarm_list = TVList("clockAlarmList")
        self.alarm_list.setMinimumHeight(210)

        self.add = clock_button("Add Alarm", "clockAddAlarm")
        self.toggle = clock_button("On / Off", "clockToggleAlarm")
        self.remove = clock_button("Remove", "clockRemoveAlarm")
        actions = QHBoxLayout()
        actions.setSpacing(16)
        actions.addWidget(self.add)
        actions.addWidget(self.toggle)
        actions.addWidget(self.remove)
        actions.addStretch()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(36, 26, 36, 30)
        layout.setSpacing(12)
        layout.addWidget(title)
        layout.addWidget(self.status)
        layout.addLayout(time_grid)
        layout.addLayout(tone_row)
        layout.addWidget(self.alarm_list, 1)
        layout.addLayout(actions)
        self.setStyleSheet(
            _page_style()
            + f"""
            QWidget#clockAlarmsPage {{ background: transparent; }}
            QLabel#clockPageTitle {{
                color: {FOCUS}; font-size: 26px; font-weight: 800; letter-spacing: 3px;
            }}
            QLabel#clockAlarmStatus {{ color: {MUTED}; font-size: 18px; }}
            """
        )

    def focus_rows(self):
        return [
            [
                self.hour_down, self.hour, self.hour_up,
                self.minute_down, self.minute, self.minute_up,
            ],
            [
                self.tone_prev, self.tone, self.tone_next, self.preview,
                self.stop_alarm, self.snooze, self.repeat,
            ],
            [self.alarm_list],
            [self.add, self.toggle, self.remove],
        ]

    def default_focus(self):
        return self.hour
