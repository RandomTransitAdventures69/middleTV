"""Remember and restore the focused control of every MiddleTV screen."""

from PySide6.QtCore import QEvent, QObject, QTimer, Qt
from PySide6.QtWidgets import QWidget


class FocusMemoryController(QObject):
    """Restore the last focused widget when a screen is shown again.

    Widget identity is stored as a path of stable descriptors (class, object
    name and label text) rather than a Python object reference, so dynamically
    rebuilt screens can still regain their place.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._memory = {}

    def eventFilter(self, obj, event):
        if isinstance(obj, QWidget):
            if event.type() == QEvent.Type.FocusIn:
                self._remember(obj)
            elif event.type() == QEvent.Type.Show and obj.isWindow():
                QTimer.singleShot(0, lambda window=obj: self._restore(window))
        return False

    def _key(self, window):
        return (
            window.metaObject().className(),
            window.objectName(),
            window.windowTitle(),
        )

    def _descriptor(self, widget):
        text = ""
        if hasattr(widget, "placeholderText"):
            text = widget.placeholderText()
        elif hasattr(widget, "text"):
            try:
                text = widget.text()
            except (TypeError, RuntimeError):
                text = ""
        return (widget.metaObject().className(), widget.objectName(), str(text)[:60])

    def _path(self, widget, window):
        parts = []
        current = widget
        seen = set()
        while current is not None and current is not window and id(current) not in seen:
            seen.add(id(current))
            parts.append(self._descriptor(current))
            current = current.parentWidget()
        parts.reverse()
        return tuple(parts)

    def _find(self, window, path):
        current = window
        for descriptor in path:
            candidates = [
                child for child in current.findChildren(QWidget)
                if self._descriptor(child) == descriptor
                and child.isEnabled()
                and not child.isHidden()
            ]
            if not candidates:
                return None
            current = candidates[0]
        return current

    @staticmethod
    def _focusable(widget):
        return (
            widget.isEnabled()
            and not widget.isHidden()
            and widget.focusPolicy() != Qt.FocusPolicy.NoFocus
        )

    def _first_focusable(self, window):
        current = window.focusWidget()
        if current is not None and self._focusable(current):
            return current
        for candidate in window.findChildren(QWidget):
            if self._focusable(candidate):
                return candidate
        return None

    def _remember(self, widget):
        window = widget.window()
        if window is None or window is widget:
            return
        self._memory[self._key(window)] = self._path(widget, window)

    def _restore(self, window):
        try:
            path = self._memory.get(self._key(window))
            if not path:
                return
            target = self._find(window, path)
            if target is None or not self._focusable(target):
                target = self._first_focusable(window)
            if target is not None:
                target.setFocus()
        except RuntimeError:  # the window was destroyed before the timer fired
            return
