import json
import logging
import shlex
import subprocess
from datetime import datetime
from pathlib import Path

import shiboken6
from PySide6.QtCore import QEvent, Qt, QSize, QPoint, QTimer
from PySide6.QtGui import QPixmap, QPainter, QPainterPath, QColor, QIcon
from PySide6.QtWidgets import (
    QApplication, QWidget, QPushButton, QGridLayout, QVBoxLayout, QHBoxLayout,
    QLabel, QFrame,
)

from core.app_manager import AppManager
from core.config import BASE_DIR, CONFIG_DIR, load_config, save_config
from core.dev_activation import ActivationCodeTracker, activation_input_is_blocked
from core.notification_manager import NotificationManager
from core.profile_manager import ProfileManager, ProfileManagerError
from core.theme import get_theme, app_stylesheet, qcolor


logger = logging.getLogger(__name__)
from core.ui_customization import load_customization


class Launcher(QWidget):
    is_middletv_root = True

    def __init__(self):
        super().__init__()
        self.windows = []
        self.profile_manager = ProfileManager()
        self.config = load_config()
        self.wallpaper = None
        self.setWindowTitle("MiddleTV")
        self.setAttribute(Qt.WA_StyledBackground, True)

        # Hidden activation target. A/Enter on this focused point, Shift, or
        # remote code 1234 all use the same live-OS entry point.
        self.dev_activation_point = QPushButton(self)
        self.dev_activation_point.setObjectName("developerActivationPoint")
        self.dev_activation_point.developer_activation_screen = True
        self.dev_activation_point.setFixedSize(24, 24)
        self.dev_activation_point.move(4, 4)
        self.dev_activation_point.setFocusPolicy(Qt.StrongFocus)
        self.dev_activation_point.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.dev_activation_point.clicked.connect(self._request_live_os)
        self.dev_activation_point.setStyleSheet(
            "QPushButton#developerActivationPoint { background: transparent; border: none; }"
        )
        self._activation = ActivationCodeTracker(self._request_live_os, parent=self)
        self.installEventFilter(self)
        for child in self.findChildren(QWidget):
            child.installEventFilter(self)

        self.notifications = NotificationManager(self)
        app = QApplication.instance()
        if app is not None:
            app._notification_manager = self.notifications
        self.manager = AppManager(
            wallpaper_callback=self.reload_wallpaper,
            profile_manager=self.profile_manager,
        )
        self.grid = QGridLayout()
        self.clock_label = QLabel()
        self.profile_button = QPushButton()
        self._build_ui()
        self.apply_theme()
        self.load_wallpaper()
        self.update_profile_button()
        self.clock_timer = QTimer(self)
        self.clock_timer.timeout.connect(self.update_clock)
        self.clock_timer.start(1000)
        self.update_clock()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(44, 34, 44, 40)
        root.setSpacing(22)

        header = QHBoxLayout()
        header.setSpacing(16)
        title = QLabel("middleTV OS")
        title.setObjectName("osLabel")
        title.setStyleSheet("font-size: 44px; font-weight: 700; letter-spacing: 0.5px;")
        header.addWidget(title)
        header.addStretch()
        self.clock_label.setObjectName("muted")
        self.clock_label.setStyleSheet("font-size: 20px; font-weight: 600;")
        header.addWidget(self.clock_label)
        self.profile_button.setMinimumHeight(72)
        self.profile_button.setMinimumWidth(220)
        self.profile_button.setFocusPolicy(Qt.StrongFocus)
        self.profile_button.setToolTip("Switch profile")
        self.profile_button.clicked.connect(self.open_profile_selector)
        header.addWidget(self.profile_button)
        root.addLayout(header)

        self.grid.setHorizontalSpacing(18)
        self.grid.setVerticalSpacing(18)
        self.grid_container = QWidget()
        self.grid_container.setLayout(self.grid)
        root.addWidget(self.grid_container, 1)
        self.populate_grid()

    def populate_grid(self):
        while self.grid.count():
            item = self.grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        customization = load_customization()
        preferences = {tile["module"]: tile for tile in customization["home_tiles"]}
        apps = [app for app in self.manager.get_apps() if preferences.get(app.get("module"), {}).get("visible", True)]
        apps.sort(key=lambda app: next(
            (i for i, tile in enumerate(customization["home_tiles"]) if tile["module"] == app.get("module")),
            len(customization["home_tiles"]),
        ))
        cols = self._grid_columns(len(apps))
        rows = (len(apps) + cols - 1) // cols
        available_height = max(88, (self.height() or 1080) - 250)
        available_width = max(180, (self.width() or 1920) - 88 - 18 * (cols - 1))
        tile_height_limit = max(88, available_height // max(rows, 1))
        tile_width_limit = max(180, available_width // cols)
        for i, app in enumerate(apps):
            btn = QPushButton(app["name"])
            btn.setProperty("tile", True)
            tile_size = preferences.get(app.get("module"), {}).get("size", "medium")
            preferred = {"small": QSize(180, 96), "medium": QSize(220, 138), "large": QSize(280, 180)}[tile_size]
            reduction = min(1.0, tile_height_limit / preferred.height(), tile_width_limit / preferred.width())
            btn.setMinimumSize(
                QSize(
                    max(150, round(preferred.width() * reduction)),
                    max(80, round(preferred.height() * reduction)),
                )
            )
            btn.setFocusPolicy(Qt.StrongFocus)
            btn.clicked.connect(lambda checked=False, a=app: self.open_app(a))
            self.grid.addWidget(btn, i // cols, i % cols)
        for c in range(cols):
            self.grid.setColumnStretch(c, 1)

    def _grid_columns(self, count):
        w = max(self.width(), 1280)
        if w >= 2200:
            cols = 6
        elif w >= 1700:
            cols = 5
        elif w >= 1280:
            cols = 4
        else:
            cols = 3
        # avoid awkward single-item last rows when reasonable
        if count == 10 and cols > 5:
            cols = 5
        return max(2, cols)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.populate_grid()

    def apply_theme(self):
        self.config = load_config()
        theme_name = self.config.get("ui_theme", "modern")
        self.setStyleSheet(app_stylesheet(theme_name, self.config.get("accent_color")) + self._launcher_qss(theme_name))
        from core.ui_scale import refresh_ui_scale
        refresh_ui_scale()

    def _launcher_qss(self, theme_name):
        t = get_theme(theme_name, self.config.get("accent_color"))
        scanlines = ""
        if theme_name == "terminal":
            scanlines = "background-image: repeating-linear-gradient(to bottom, rgba(120,255,120,14), rgba(120,255,120,14) 1px, rgba(0,0,0,0) 1px, rgba(0,0,0,0) 4px);"
        return f"""
        QLabel#osLabel {{ color: {t['text']}; }}
        QPushButton[tile=\"true\"] {{
            text-align: left;
            padding: 22px;
            font-size: 24px;
            font-weight: 700;
            background: {t['tile']};
            border: 2px solid {t['border']};
            border-radius: {t['radius']}px;
            {scanlines}
        }}
        QPushButton[tile=\"true\"]:hover {{ background: {t['tile_hover']}; border: 2px solid {t['focus']}; }}
        QPushButton[tile=\"true\"]:focus {{ background: {t['tile_focus']}; border: 4px solid {t['focus']}; }}
        QPushButton#profileButton {{
            border-radius: 36px;
            padding-left: 10px;
            padding-right: 18px;
            font-size: 18px;
            background: {t['panel']};
        }}
        """

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        if self.wallpaper and not self.wallpaper.isNull():
            scaled = self.wallpaper.scaled(self.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            x = (self.width() - scaled.width()) // 2
            y = (self.height() - scaled.height()) // 2
            painter.drawPixmap(x, y, scaled)
        else:
            t = get_theme(self.config.get("ui_theme", "modern"), self.config.get("accent_color"))
            painter.fillRect(
                self.rect(),
                qcolor(t["panel_strong"]) if t["name"] != "Terminal" else QColor(0, 8, 0),
            )
        overlay = qcolor(get_theme(self.config.get("ui_theme", "modern"), self.config.get("accent_color"))["overlay"])
        painter.fillRect(self.rect(), overlay)
        if self.config.get("ui_theme") == "terminal":
            painter.fillRect(self.rect(), QColor(0, 255, 120, 8))
        painter.end()

    def get_config_file(self):
        return CONFIG_DIR / "config.json"

    def load_wallpaper(self):
        self.config = load_config()
        active = self.profile_manager.active()
        theme = self.config.get("ui_theme", "modern")
        theme_defaults = self.config.get("theme_wallpapers", {}) or {}
        default_wallpaper = BASE_DIR / "wallpapers" / "default-modern.svg"
        wallpaper = (
            active.get("wallpaper")
            or self.config.get("wallpaper")
            or theme_defaults.get(theme)
            or str(default_wallpaper)
        )
        if wallpaper and Path(wallpaper).exists():
            pm = QPixmap(wallpaper)
            self.wallpaper = pm if not pm.isNull() else None
        else:
            fallback = QPixmap(str(default_wallpaper))
            self.wallpaper = fallback if not fallback.isNull() else None
        self.update()

    def reload_wallpaper(self, wallpaper_path):
        if not wallpaper_path:
            self.load_wallpaper()
            return
        path = Path(wallpaper_path)
        if not path.exists():
            return
        pm = QPixmap(str(path))
        if pm.isNull():
            return
        self.wallpaper = pm
        self.update()
        self.notifications.show("Wallpaper updated", "Your new wallpaper is now active.")

    def update_clock(self):
        self.clock_label.setText(datetime.now().strftime("%a %H:%M"))

    def update_profile_button(self):
        active = self.profile_manager.active()
        name = active.get("name", "Default")
        self.profile_button.setObjectName("profileButton")
        self.profile_button.setText(f"  {name}")
        self.profile_button.setIcon(self._profile_icon(active.get("picture", ""), name))
        self.profile_button.setIconSize(QSize(52, 52))

    def _profile_icon(self, picture, name):
        size = 52
        result = QPixmap(size, size)
        result.fill(Qt.transparent)
        painter = QPainter(result)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        path = QPainterPath()
        path.addEllipse(0, 0, size, size)
        painter.setClipPath(path)
        pic_path = self.profile_manager.picture_path(picture)
        src = QPixmap(str(pic_path)) if pic_path.exists() else QPixmap()
        if not src.isNull():
            side = min(src.width(), src.height())
            src = src.copy((src.width() - side) // 2, (src.height() - side) // 2, side, side)
            painter.drawPixmap(0, 0, src.scaled(size, size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
        else:
            t = get_theme(self.config.get("ui_theme", "modern"), self.config.get("accent_color"))
            painter.fillRect(result.rect(), qcolor(t["tile_hover"]))
            painter.setPen(qcolor(t["text"]))
            painter.drawText(result.rect(), Qt.AlignCenter, (name[:1] or "?").upper())
        painter.end()
        return QIcon(result)

    def open_profiles(self):
        """Compatibility alias for the profile selector entry point."""
        self.open_profile_selector()

    def open_profile_selector(self):
        """Return to profile selection without restarting MiddleTV."""
        from core.profile_selector import ProfileSelectorScreen

        self.hide()
        selector = ProfileSelectorScreen(
            profile_manager=self.profile_manager,
            on_selected=self._profile_switch_done,
            on_cancel=self._show_home,
            on_manage=self.open_profile_manager,
        )
        self._selector = selector
        app = QApplication.instance()
        installer = getattr(app, "_event_filter_installer", None) if app else None
        if installer is not None:
            installer.install_on(selector)
        selector.showFullScreen()

    def open_profile_manager(self):
        """Open the Settings-accessible management window from the selector."""
        from apps.profiles.app import App as ProfilesApp

        window = ProfilesApp(profile_manager=self.profile_manager)
        self.windows.append(window)
        app = QApplication.instance()
        installer = getattr(app, "_event_filter_installer", None) if app else None
        if installer is not None:
            installer.install_on(window)
        window.destroyed.connect(lambda *_: self._on_child_closed(window))
        original = getattr(window, "closeEvent", None)

        def _close(event, w=window, o=original):
            try:
                o(event) if o else event.accept()
            finally:
                QTimer.singleShot(0, lambda: self._on_child_closed(w))

        window.closeEvent = _close
        window.showFullScreen()

    def _show_home(self):
        if not self.isVisible():
            self.showFullScreen()
        self.raise_()
        self.activateWindow()

    def _profile_switch_done(self, profile_id):
        try:
            self.profile_manager.reload()
        except ProfileManagerError as error:
            logger.warning("Could not reload profiles after switching: %s", error)
            self.notifications.error(f"Could not reload profiles: {error}")
        self.apply_theme()
        self.load_wallpaper()
        self.update_profile_button()
        self.populate_grid()
        self._show_home()

    def open_app(self, app):
        self.hide()
        try:
            if "module" in app:
                window = self.manager.launch(app["module"], launcher=self)
                if window is None:
                    raise RuntimeError("launch returned None")
                self.windows.append(window)
                app_instance = QApplication.instance()
                installer = getattr(app_instance, "_event_filter_installer", None) if app_instance else None
                if installer is not None:
                    installer.install_on(window)
                window.destroyed.connect(lambda *_: self._on_child_closed(window))
                # also hook closeEvent for QWidget windows
                orig = getattr(window, "closeEvent", None)
                def _close(event, w=window, o=orig):
                    try:
                        if o:
                            o(event)
                        else:
                            event.accept()
                    finally:
                        QTimer.singleShot(0, lambda: self._on_child_closed(w))
                window.closeEvent = _close
                return
            if "command" in app:
                command = app["command"]
                if isinstance(command, str):
                    command = shlex.split(command)
                if not isinstance(command, (list, tuple)) or not command:
                    raise ValueError("External app command is empty or invalid.")
                proc = subprocess.Popen(list(command), shell=False)
                self.windows.append(proc)
                self.show()
                return
        except Exception as e:
            self.show()
            self.notifications.error(f"Could not launch {app.get('name', 'app')}: {e}")
            return
        self.show()

    def _on_child_closed(self, window):
        if not shiboken6.isValid(self) or window not in self.windows:
            return
        self.windows.remove(window)
        try:
            self.profile_manager.reload()
        except ProfileManagerError as error:
            logger.warning("Could not reload profiles after closing an app: %s", error)
            self.notifications.error(f"Could not reload profiles: {error}")
        self.apply_theme()
        self.load_wallpaper()
        self.update_profile_button()
        self.populate_grid()
        selector = getattr(self, "_selector", None)
        if (
            selector is not None
            and shiboken6.isValid(selector)
            and selector.isVisible()
        ):
            # Management was opened from the profile selector; return there
            # instead of popping the launcher back to the front.
            selector.raise_()
            selector.activateWindow()
            return
        if not self.isVisible():
            self.showFullScreen()
        self.raise_()
        self.activateWindow()

    def _request_live_os(self):
        """Enter the shared live OS using the application's entry callback."""
        app = QApplication.instance()
        handler = getattr(app, "_request_developer_mode", None) if app else None
        if callable(handler):
            handler()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.ChildAdded:
            child = event.child()
            if isinstance(child, QWidget):
                child.installEventFilter(self)
        elif event.type() == QEvent.KeyPress:
            if activation_input_is_blocked(obj):
                return False
            if self._activation.feed(event):
                return True
        return False

    def keyPressEvent(self, event):
        # Fallback for key events that bypass the window-scoped filter.
        if not activation_input_is_blocked():
            if self._activation.feed(event):
                return
        super().keyPressEvent(event)

    def handle_back(self):
        # On home screen, Escape/Back should not quit MiddleTV.
        return True

    def handle_gamepad_action(self, action):
        # X is intentionally inert on the home screen so it never duplicates A;
        # Y is the home-screen shortcut for switching profiles.
        if action == "secondary":
            return True
        if action == "tertiary":
            self.open_profile_selector()
            return True
        return False
