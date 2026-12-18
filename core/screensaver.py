"""Configurable, system-wide idle screensaver with remote dismissal."""

from datetime import datetime

from PySide6.QtCore import QEvent, QObject, QTimer, Qt
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

from core.config import load_config, load_settings
from core.theme import app_stylesheet, get_theme


class ScreensaverOverlay(QWidget):
    def __init__(self):
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setProperty("rootSurface", True)
        layout = QVBoxLayout(self)
        layout.addStretch()
        self.clock = QLabel()
        self.clock.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.clock.setStyleSheet("font-size: 72px; font-weight: 700;")
        self.date = QLabel()
        self.date.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.date.setObjectName("muted")
        self.date.setStyleSheet("font-size: 24px;")
        layout.addWidget(self.clock)
        layout.addWidget(self.date)
        layout.addStretch()
        self.apply_theme()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(1000)
        self.refresh()

    def refresh(self):
        now = datetime.now()
        self.clock.setText(now.strftime("%H:%M"))
        self.date.setText(now.strftime("%A, %B %d"))

    def apply_theme(self):
        config = load_config()
        theme = get_theme(config.get("ui_theme", "modern"), config.get("accent_color"))
        self.setStyleSheet(
            app_stylesheet(config.get("ui_theme", "modern"), config.get("accent_color"))
            + f"QWidget {{ background: {theme['panel_strong']}; }}"
        )


class ScreensaverController(QObject):
    ACTIVITY_EVENTS = {
        QEvent.Type.KeyPress,
        QEvent.Type.MouseButtonPress,
        QEvent.Type.MouseMove,
        QEvent.Type.Wheel,
        QEvent.Type.TouchBegin,
    }

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.overlay = ScreensaverOverlay()
        self.idle_timer = QTimer(self)
        self.idle_timer.setSingleShot(True)
        self.idle_timer.timeout.connect(self.activate)
        # Filters are attached to individual windows by WindowEventFilterInstaller;
        # installing on QApplication crashes with WebEngine on macOS/PySide6 6.11.
        self.reset_timer()

    def reset_timer(self):
        settings = load_settings()
        if not settings.get("screensaver_enabled", False):
            self.idle_timer.stop()
            return
        try:
            minutes = max(1, min(240, int(settings.get("screensaver_idle_minutes", 10))))
        except (TypeError, ValueError):
            minutes = 10
        self.idle_timer.start(minutes * 60 * 1000)

    def activate(self):
        if not load_settings().get("screensaver_enabled", False):
            return
        self.overlay.apply_theme()
        self.overlay.refresh()
        self.overlay.showFullScreen()
        self.overlay.raise_()
        self.overlay.activateWindow()

    def eventFilter(self, obj, event):
        if event.type() in self.ACTIVITY_EVENTS:
            if self.overlay.isVisible():
                self.overlay.hide()
                self.reset_timer()
                return True
            self.reset_timer()
        return False


def refresh_screensaver():
    app = QApplication.instance()
    controller = getattr(app, "_screensaver_controller", None) if app else None
    if controller is not None:
        controller.reset_timer()
