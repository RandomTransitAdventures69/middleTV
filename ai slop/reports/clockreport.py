#!/usr/bin/env python3
"""middleTV Clock — production engineering report, presented as a Qt app.

Run from the repository root:

    .venv/bin/python "ai slop/reports/clockreport.py"

This is a read-only report viewer. It does not modify source, configuration or
the taken/developed index in ``here (dont write to here).txt``.
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication, QLabel, QMainWindow, QTextBrowser, QVBoxLayout, QWidget,
)

try:
    from core.theme import ACCENT, BACKGROUND, FOCUS, PANEL, TEXT
except Exception:  # the report must render even if theme tokens are unavailable
    ACCENT, BACKGROUND, FOCUS, PANEL, TEXT = "#2D7DFF", "#07090D", "#6EC1FF", "#101A2B", "#F3F7FF"


TITLE = "middleTV Clock — Production Engineering Report"
SUBTITLE = f"Timekeeping, alarm scheduling, persistence and TV UX · {date.today().isoformat()}"
REFERENCE = "ai slop/reports/here (dont write to here).txt"
VERIFICATION_RESULT = "29 clock tests passed with QT_QPA_PLATFORM=offscreen."

SECTIONS = [
    ("1. Assignment and selection", [
        ("Mandate", "Make middleTV Clock accurate, reliable and dependable: authoritative system time, time zones and DST, alarms, persistence, missed-event recovery, TV-friendly interface and deterministic tests."),
        ("Selected file", "ai slop/clock.md. The reference index (here (dont write to here).txt) was read but left empty and untouched; this report is a separate file as requested."),
        ("Change boundary", "New Qt-independent core/alarm_schedule.py and tests/test_clock_scheduler.py; targeted changes to apps/clock/app.py and apps/clock/ui.py. Unrelated dirty worktree files were left alone."),
    ]),
    ("2. Timekeeping — verified", [
        ("Authoritative time", "Display and scheduling both read datetime.now().astimezone(); the app does not maintain an independent clock or advance time from a UI counter."),
        ("Local time and zone", "The hero shows local time plus an ISO-formatted date with the system timezone abbreviation. Every scheduled instant is timezone-aware."),
        ("12/24-hour format", "A TV-focusable 24H/12H button in the clock hero toggles the format. The choice is persisted with the alarm document and restored on the next launch."),
        ("Midnight and DST", "Date and time are recomputed from the system clock on every refresh. Schedules resolve spring-forward gaps onto the first real instant and ring both ambiguous wall-clock hours during fall-back."),
    ]),
    ("3. Alarms — verified", [
        ("Creation and editing", "Selecting an alarm loads its time, tone and repeat mode into the editor; the Add control becomes an update action for the selected alarm. One-time alarms store a concrete ISO date."),
        ("Enable, disable, delete", "Enabled state is preserved across edits and restarts. Remove also cancels a currently ringing alarm."),
        ("Recurrence", "Every day, Weekdays, Weekends and Once are supported by the scheduler. Persisted documents with unknown repeat values fall back to daily."),
        ("Multiple alarms", "Alarms are independent records with stable IDs. One ringing alarm does not suppress later due events after it stops."),
        ("Dismiss and snooze", "Stop cancels the tone immediately. Snooze silences for five minutes and re-rings from the scheduler loop, with an on-screen 'snoozed until' indicator."),
        ("Persistence", "Alarms, fired occurrence keys, display format and legacy fired dates are saved in config/alarms.json. Corrupt JSON and invalid records are rejected without preventing startup."),
    ]),
    ("4. Reliability — verified", [
        ("Independent dispatch", "Alarm evaluation has its own QTimer, separate from the one-second display refresh. It uses the same system clock and scheduler helpers used by the tests."),
        ("Missed events", "On launch and on each poll, the scheduler scans a bounded 12-hour lookback. An alarm missed during sleep, suspend or a closed app rings once and is marked fired."),
        ("Duplicate prevention", "Fired keys include the timezone-aware ISO instant, so the same occurrence cannot ring twice. Legacy fired dates are still honoured for existing installations."),
        ("Configuration corruption", "Invalid alarm shapes, out-of-range times, wrong types and unreadable JSON are ignored; valid records in the same document still load."),
        ("Time zone changes", "Wall-clock occurrences are rebuilt from the current zone on every evaluation; offsets are embedded in fired keys so changed offsets do not produce false duplicates."),
    ]),
    ("5. Interface — verified", [
        ("Large readout", "A persistent hero shows large monospace time, full date, timezone and alarm status; controls use the shared TV button/spin/combobox components."),
        ("Remote and keyboard", "D-pad moves focus through sidebar, dashboard cards, steppers, tone/repeat controls and the alarm list; Enter selects; Back returns to the dashboard; Backspace still edits focused spinboxes."),
        ("Predictable focus", "Selecting an alarm restores its values into the editor. Existing focus-row tests were kept intact while the new repeat/snooze controls joined the tone row."),
        ("Themes", "Clock reuses shared TV tokens and BaseApp behaviour, so Modern, Aero and Terminal use the same functionality. The Terminal app remains exempt from global theme overrides."),
    ]),
    ("6. Tests and verification", [
        ("New: tests/test_clock_scheduler.py", "11 tests: normalization/corruption, missed-event recovery, bounded lookback, recurrence, DST fall-back and spring-forward gaps, one-time alarms, format persistence, editing, snooze and restart reload."),
        ("Existing", "tests/test_clock.py, tests/test_clock_alarms.py and tests/test_clock_tv_ui.py: 18 tests still pass, including TV focus navigation, Backspace editing, stopwatch/countdown behaviour and tone playback regressions."),
        ("Combined targeted run", VERIFICATION_RESULT),
        ("Static checks", "python3 -m compileall -q apps core tests and git diff --check were run after the changes."),
        ("Manual UI verification", "Not performed in this headless session: physical remote/gamepad input, real audio output and displayed DST behaviour on target hardware remain unverified."),
    ]),
    ("7. Residual risks / honest limitations", [
        ("Platform alarm delivery", "Alarms ring while middleTV is running. OS-level wake-from-sleep scheduling is not implemented, so a device fully powered off will not play an alarm."),
        ("Time zone database", "DST tests use the IANA America/New_York zone via zoneinfo. Packaged platforms must ship or have access to a valid tzdata source."),
        ("Legacy fired dates", "Existing installations that only have legacy fired dates still suppress repeat rings on the same date; per-occurrence keys are written on the next fire."),
        ("Shared worktree", "Other agents were editing unrelated files. About, Files, Settings, wallpaper and configuration work was not changed by this task."),
    ]),
]


def _render_html():
    rows = [
        "<style>",
        f"body {{ background: {BACKGROUND}; color: {TEXT}; font-family: 'Helvetica Neue', Arial, sans-serif; }}",
        f"h1 {{ color: {ACCENT}; font-size: 30px; margin: 4px 0 2px; }}",
        f"h2 {{ color: {ACCENT}; font-size: 21px; margin: 22px 0 8px; }}",
        f"p.sub {{ color: {FOCUS}; font-size: 15px; margin: 0 0 14px; }}",
        f"p.result {{ color: {TEXT}; background: {PANEL}; padding: 10px 14px; border-radius: 12px; }}",
        "b { color: #FFFFFF; }",
        "div.item { margin: 0 0 10px; line-height: 1.45; font-size: 15px; }",
        "</style>",
        f"<h1>{TITLE}</h1><p class='sub'>{SUBTITLE}</p>",
        f"<p class='sub'>Reference: {REFERENCE} (read only; not modified)</p>",
        f"<p class='result'>{VERIFICATION_RESULT}</p>",
    ]
    for heading, items in SECTIONS:
        rows.append(f"<h2>{heading}</h2>")
        for label, detail in items:
            rows.append(f"<div class='item'><b>{label}:</b> {detail}</div>")
    return "".join(rows)


class ClockReport(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("middleTV Clock - Engineering Report")
        self.resize(1100, 760)
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        title = QLabel(TITLE)
        title.setObjectName("reportTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        self.browser = QTextBrowser()
        self.browser.setReadOnly(True)
        self.browser.setHtml(_render_html())
        layout.addWidget(self.browser, 1)
        self.setCentralWidget(root)

        self.setStyleSheet(
            f"""
            QMainWindow, QWidget {{ background: {BACKGROUND}; color: {TEXT}; }}
            QLabel#reportTitle {{ color: {FOCUS}; font-size: 24px; font-weight: 700; }}
            QTextBrowser {{
                background: {PANEL}; color: {TEXT};
                border: 1px solid rgba(255,255,255,40); border-radius: 10px;
                padding: 12px; font-size: 14px;
            }}
            """
        )


def main():
    app = QApplication.instance() or QApplication([])
    window = ClockReport()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
