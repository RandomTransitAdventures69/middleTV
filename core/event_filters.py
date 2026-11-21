"""Install MiddleTV's global-behaviour event filters on individual widgets.

PySide6 6.11 on macOS crashes inside ``PySide::typeName()`` when a Python-level
event filter is installed on ``QApplication`` and WebEngine posts events for
its internal QObjects.  The same filters are safe when installed on ordinary
QWidgets, so this module attaches them to each window and its descendants
instead of to the application object.

All of the controllers' behaviour is preserved: they still see key presses,
focus changes and show events on every MiddleTV widget.
"""

import logging
import weakref

from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtWidgets import QApplication, QWidget

logger = logging.getLogger(__name__)


class WindowEventFilterInstaller(QObject):
    """Attach a set of event filters to every MiddleTV window and child widget."""

    def __init__(self, filters, parent=None):
        super().__init__(parent)
        self._filters = list(filters)
        self._seen = weakref.WeakSet()
        self._scan_timer = QTimer(self)
        self._scan_timer.timeout.connect(self._scan_top_levels)
        # Safety net for top-level widgets created without a parent.
        self._scan_timer.start(500)

    def install_on(self, window):
        """Install all managed filters on ``window`` and its current children."""
        if window is None:
            return
        try:
            if window in self._seen:
                return
            self._seen.add(window)
            window.installEventFilter(self)
            self._install_filters(window)
            for child in window.findChildren(QWidget):
                self._install_filters(child)
        except (RuntimeError, TypeError) as error:
            logger.debug("Could not install event filters on %r: %s", window, error)

    def _install_filters(self, widget):
        try:
            for event_filter in self._filters:
                widget.installEventFilter(event_filter)
        except (RuntimeError, TypeError) as error:
            logger.debug("Could not install event filter on %r: %s", widget, error)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.ChildAdded:
            child = event.child()
            if isinstance(child, QWidget):
                self._install_filters(child)
                # Track its own children as they are created later.
                try:
                    child.installEventFilter(self)
                except (RuntimeError, TypeError):
                    pass
        return False

    def _scan_top_levels(self):
        app = QApplication.instance()
        if app is None:
            return
        for window in app.topLevelWidgets():
            self.install_on(window)
