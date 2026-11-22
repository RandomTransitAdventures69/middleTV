"""Contextual Xbox button actions shared by every MiddleTV screen."""

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QApplication, QListWidget, QScrollArea, QTabWidget, QWidget,
)


_FALLBACK_KEYS = {
    "select": (Qt.Key_Return, Qt.KeyboardModifier.NoModifier),
    "back": (Qt.Key_Escape, Qt.KeyboardModifier.NoModifier),
    "secondary": (Qt.Key_Space, Qt.KeyboardModifier.NoModifier),
    "tertiary": (Qt.Key_F2, Qt.KeyboardModifier.NoModifier),
    "previous_section": (
        Qt.Key_PageUp, Qt.KeyboardModifier.ControlModifier,
    ),
    "next_section": (
        Qt.Key_PageDown, Qt.KeyboardModifier.ControlModifier,
    ),
    "scroll_up": (Qt.Key_PageUp, Qt.KeyboardModifier.NoModifier),
    "scroll_down": (Qt.Key_PageDown, Qt.KeyboardModifier.NoModifier),
}


class GamepadNavigation(QObject):
    """Dispatch X/Y/bumper/trigger actions without duplicating UI code."""

    def dispatch(self, action):
        if self._call_screen_hook(action):
            return True
        if action in ("previous_section", "next_section"):
            direction = -1 if action == "previous_section" else 1
            if self._switch_section(direction):
                return True
        elif action in ("scroll_up", "scroll_down"):
            if self._scroll(action == "scroll_down"):
                return True
        return self._send_fallback(action)

    def _call_screen_hook(self, action):
        focus = QApplication.focusWidget()
        boundary = QApplication.activeWindow() or focus
        current = focus or boundary
        seen = set()
        while current is not None and id(current) not in seen:
            seen.add(id(current))
            handler = getattr(current, "handle_gamepad_action", None)
            if callable(handler):
                result = handler(action)
                if result is not None:
                    return bool(result)
            if current is boundary:
                break
            current = current.parentWidget() if isinstance(current, QWidget) else None
        return False

    def _switch_section(self, direction):
        focus = QApplication.focusWidget()
        current = focus
        while current is not None:
            if isinstance(current, QTabWidget) and current.count():
                current.setCurrentIndex(
                    (current.currentIndex() + direction) % current.count()
                )
                return True
            if isinstance(current, QListWidget) and current.count() > 1:
                row = max(0, current.currentRow())
                current.setCurrentRow((row + direction) % current.count())
                return True
            current = current.parentWidget()

        window = QApplication.activeWindow()
        if window is None:
            return False
        for tabs in window.findChildren(QTabWidget):
            if tabs.isVisible() and tabs.count():
                tabs.setCurrentIndex(
                    (tabs.currentIndex() + direction) % tabs.count()
                )
                return True
        return False

    def _scroll(self, down):
        focus = QApplication.focusWidget()
        current = focus
        while current is not None:
            if isinstance(current, QScrollArea):
                bar = current.verticalScrollBar()
                bar.setValue(bar.value() + (120 if down else -120))
                return True
            current = current.parentWidget()
        return False

    @staticmethod
    def _send_fallback(action):
        if action not in _FALLBACK_KEYS:
            return False
        widget = QApplication.focusWidget() or QApplication.activeWindow()
        if widget is None:
            return False
        key, modifiers = _FALLBACK_KEYS[action]
        QApplication.sendEvent(
            widget, QKeyEvent(QEvent.Type.KeyPress, key, modifiers)
        )
        QApplication.sendEvent(
            widget, QKeyEvent(QEvent.Type.KeyRelease, key, modifiers)
        )
        return True
