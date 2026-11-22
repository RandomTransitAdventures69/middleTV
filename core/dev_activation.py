"""Shared hidden activation gestures for the live OS testing runtime.

The gestures are deliberately invisible during normal use: a plain Shift key
or the remote numeric sequence ``1234`` on an activation screen. Controller A
is handled by :mod:`main` because only the running screen knows whether A is
currently a normal selection.
"""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication, QDialog, QLineEdit, QPlainTextEdit, QTextEdit,
)


# Qt exposes numeric keypad keys as this private range in PySide6.
KEYPAD_DIGIT_BASE = 0x01000050
ACTIVATION_CODE = "1234"
CODE_TIMEOUT_MS = 3000


def digit_from_event(event):
    """Return a keypad or top-row digit for ``event``, otherwise ""."""
    if event.isAutoRepeat():
        return ""
    key = int(event.key())
    if KEYPAD_DIGIT_BASE <= key <= KEYPAD_DIGIT_BASE + 9:
        return str(key - KEYPAD_DIGIT_BASE)
    if int(Qt.Key.Key_0) <= key <= int(Qt.Key.Key_9):
        return chr(key)
    return ""


def is_plain_shift(event):
    """True for Shift alone, without modifiers and without auto-repeat."""
    return (
        not event.isAutoRepeat()
        and int(event.key()) == int(Qt.Key.Key_Shift)
        and not event.modifiers() & (
            Qt.KeyboardModifier.ControlModifier
            | Qt.KeyboardModifier.AltModifier
            | Qt.KeyboardModifier.MetaModifier
        )
    )


def activation_input_is_blocked(obj=None):
    """True while a text field or modal dialog owns keyboard input.

    The hidden code must never consume digits being typed into a setup field,
    PIN pad or other dialog. Activation screens pass their key events through
    this guard before feeding the shared tracker.
    """
    candidates = [obj, QApplication.focusWidget(), QApplication.activeWindow()]
    for widget in candidates:
        while widget is not None:
            if isinstance(widget, (QLineEdit, QTextEdit, QPlainTextEdit, QDialog)):
                return True
            widget = widget.parentWidget()
    for window in QApplication.topLevelWidgets():
        if (
            isinstance(window, QDialog)
            and window.isVisible()
            and window.isActiveWindow()
        ):
            return True
    return False


class ActivationCodeTracker:
    """Recognise Shift or a timed four-digit sequence from a key event."""

    def __init__(
        self, on_activate, *, parent=None, timeout_ms=CODE_TIMEOUT_MS,
        detect_shift=True,
    ):
        self.on_activate = on_activate
        self.detect_shift = detect_shift
        self.value = ""
        self._timer = QTimer(parent)
        self._timer.setSingleShot(True)
        self._timer.setInterval(timeout_ms)
        self._timer.timeout.connect(self.reset)

    def reset(self):
        self._timer.stop()
        self.value = ""

    def feed(self, event):
        """Feed a key event; return True when the event was consumed."""
        if self.detect_shift and is_plain_shift(event):
            self.reset()
            self.on_activate()
            return True
        digit = digit_from_event(event)
        if not digit:
            return False
        self.value = (self.value + digit)[-len(ACTIVATION_CODE):]
        self._timer.start()
        if self.value == ACTIVATION_CODE:
            self.reset()
            self.on_activate()
        return True
