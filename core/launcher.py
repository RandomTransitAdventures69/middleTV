import json
import logging
import shlex
import subprocess
from datetime import datetime
from pathlib import Path

import shiboken6
from PySide6.QtCore import QEvent, Qt, QSize, QPoint, QTimer, Signal
from PySide6.QtGui import (
    QPixmap, QPainter, QPainterPath, QColor, QIcon, QFont, QLinearGradient,
)
from PySide6.QtWidgets import (
    QApplication, QWidget, QPushButton, QGridLayout, QVBoxLayout, QHBoxLayout,
    QLabel, QFrame, QScrollArea, QGraphicsDropShadowEffect,
)

from core.app_manager import AppManager
from core.config import BASE_DIR, CONFIG_DIR, load_config, save_config
from core.dev_activation import ActivationCodeTracker, activation_input_is_blocked
from core.notification_manager import NotificationManager
from core.profile_manager import ProfileManager, ProfileManagerError
from core.theme import get_theme, app_stylesheet, qcolor
from core.system_info import get_system_info
from core.ui_customization import load_customization
from core.wallpaper import load_wallpaper, resolve_wallpaper, wallpaper_fallback


logger = logging.getLogger(__name__)


class LauncherTile(QPushButton):
    """A single app tile in the Android TV home dock.

    Focused tiles grow a strong glow so the remote cursor is unmistakable.
    """

    focused = Signal(str)

    def __init__(self, title, app_id, scroll_area, glow_color, parent=None):
        super().__init__(title, parent)
        self.app_id = app_id
        self.scroll_area = scroll_area
        self.glow = QGraphicsDropShadowEffect(self)
        self.glow.setOffset(0, 0)
        self.glow.setColor(glow_color)
        self.glow.setBlurRadius(10)
        self.setGraphicsEffect(self.glow)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.glow.setBlurRadius(40)
        self.focused.emit(self.app_id)
        QTimer.singleShot(0, self._ensure_visible)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.glow.setBlurRadius(10)

    def _ensure_visible(self):
        if shiboken6.isValid(self) and shiboken6.isValid(self.scroll_area):
            self.scroll_area.ensureWidgetVisible(self, 54, 16)


class Launcher(QWidget):
    is_middletv_root = True

    def __init__(self):
        super().__init__()
        self.windows = []
        self.profile_manager = ProfileManager()
        self.config = load_config()
        self.wallpaper = None
        self._selected_app_id = None
        self.setProperty("rootSurface", True)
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
        self.status_memory = QLabel("Memory")
        self.status_storage = QLabel("Storage")
        self.status_network = QLabel("Network")
        self.status_device = QLabel("Device")
        self._build_ui()
        self.apply_theme()
        self.load_wallpaper()
        self.update_profile_button()
        self.clock_timer = QTimer(self)
        self.clock_timer.timeout.connect(self.update_clock)
        self.clock_timer.start(1000)
        self.update_clock()
        self.status_timer = QTimer(self)
        self.status_timer.timeout.connect(self.update_status)
        self.status_timer.start(30000)
        self.update_status()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Header bar (clock + profile)
        header = QFrame()
        header.setObjectName("launcherHeader")
        header.setFixedHeight(96)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(56, 24, 56, 24)
        header_layout.setSpacing(24)
        title = QLabel("MiddleTV")
        title.setObjectName("osLabel")
        title.setStyleSheet("font-size: 34px; font-weight: 800; letter-spacing: 0.5px;")
        header_layout.addWidget(title)
        header_layout.addStretch()
        self.clock_label.setObjectName("clockLabel")
        self.clock_label.setStyleSheet("font-size: 20px; font-weight: 700;")
        header_layout.addWidget(self.clock_label)
        self.profile_button.setMinimumHeight(56)
        self.profile_button.setMinimumWidth(180)
        self.profile_button.setFocusPolicy(Qt.StrongFocus)
        self.profile_button.installEventFilter(self)
        self.profile_button.setToolTip("Switch profile (Up from apps; Down to return)")
        self.profile_button.clicked.connect(self.open_profile_selector)
        header_layout.addWidget(self.profile_button)
        root.addWidget(header)

        # Scrollable content area: recommendation rows.
        self.content_scroll = QScrollArea()
        self.content_scroll.setObjectName("launcherContentScroll")
        self.content_scroll.setWidgetResizable(False)
        self.content_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.content_scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.content_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.content_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.content_container = QWidget()
        self.content_container.setObjectName("launcherContentContainer")
        self.content_layout = QVBoxLayout(self.content_container)
        self.content_layout.setContentsMargins(56, 24, 56, 24)
        self.content_layout.setSpacing(32)

        overview_title = QLabel("SYSTEM OVERVIEW")
        overview_title.setObjectName("launcherSectionTitle")
        self.content_layout.addWidget(overview_title)

        status_row = QHBoxLayout()
        status_row.setSpacing(16)
        self.status_device_card = self._status_card(
            "Device", self.status_device, "Ready"
        )
        self.status_memory_card = self._status_card(
            "Memory", self.status_memory, "Reading..."
        )
        self.status_storage_card = self._status_card(
            "Storage", self.status_storage, "Reading..."
        )
        self.status_network_card = self._status_card(
            "Network", self.status_network, "Reading..."
        )
        status_row.addWidget(self.status_device_card)
        status_row.addWidget(self.status_memory_card)
        status_row.addWidget(self.status_storage_card)
        status_row.addWidget(self.status_network_card)
        status_row.addStretch()
        self.content_layout.addLayout(status_row)
        self.content_layout.addStretch()

        self.app_scroll = QScrollArea()
        self.app_scroll.setObjectName("launcherAppScroll")
        self.app_scroll.setWidgetResizable(False)
        self.app_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.app_scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.app_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.app_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.grid.setContentsMargins(10, 8, 10, 12)
        self.grid.setHorizontalSpacing(16)
        self.grid.setVerticalSpacing(0)
        self.grid_container = QWidget()
        self.grid_container.setLayout(self.grid)
        self.grid_container.setMinimumHeight(158)
        self.app_scroll.setWidget(self.grid_container)

        # Bottom app dock (Android TV home bar).
        self.dock = QFrame()
        self.dock.setObjectName("launcherDock")
        dock_layout = QVBoxLayout(self.dock)
        dock_layout.setContentsMargins(0, 0, 0, 0)
        dock_layout.setSpacing(0)
        dock_title_row = QHBoxLayout()
        dock_title_row.setContentsMargins(56, 14, 56, 8)
        self.dock_title = QLabel("YOUR APPS")
        self.dock_title.setObjectName("launcherDockTitle")
        dock_title_row.addWidget(self.dock_title)
        dock_title_row.addStretch()
        self.dock_selection = QLabel("")
        self.dock_selection.setObjectName("launcherDockSelection")
        dock_title_row.addWidget(self.dock_selection)
        self.dock_hint = QLabel("← → Browse    ↑ Profiles    OK Open")
        self.dock_hint.setObjectName("launcherDockHint")
        dock_title_row.addWidget(self.dock_hint)
        dock_layout.addLayout(dock_title_row)
        dock_layout.addWidget(self.app_scroll)
        self.app_scroll.setParent(self.dock)
        shadow = QGraphicsDropShadowEffect(self.dock)
        shadow.setBlurRadius(32)
        shadow.setOffset(0, -10)
        shadow.setColor(QColor(0, 0, 0, 115))
        self.dock.setGraphicsEffect(shadow)

        self.content_scroll.setWidget(self.content_container)
        root.addWidget(self.content_scroll, 1)
        root.addWidget(self.dock, 0)

        self.populate_grid()

    def populate_grid(self):
        focus_was_app = isinstance(QApplication.focusWidget(), LauncherTile)
        while self.grid.count():
            item = self.grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        customization = load_customization()
        theme_name = self.config.get("ui_theme", "modern")
        preferences = {tile["module"]: tile for tile in customization["home_tiles"]}
        apps = [app for app in self.manager.get_apps() if preferences.get(app.get("module"), {}).get("visible", True)]
        apps.sort(key=lambda app: next(
            (i for i, tile in enumerate(customization["home_tiles"]) if tile["module"] == app.get("module")),
            len(customization["home_tiles"]),
        ))
        if not apps:
            self.dock_selection.setText("")
            self.dock_hint.setText("")
            return
        self.dock_selection.setText(f"YOUR APPS  ·  {len(apps)}")
        dock_height = max(120, min(196, (self.height() or 900) // 5))
        self.dock.setMaximumHeight(dock_height + 76)
        tile_height_limit = max(92, dock_height - 42)
        total_width = 20
        theme = get_theme(theme_name, self.config.get("accent_color"))
        glow_color = qcolor(theme["focus_glow"])
        available_ids = {app.get("id") or app.get("module") for app in apps}
        if self._selected_app_id not in available_ids:
            self._selected_app_id = next(
                (app.get("id") or app.get("module") for app in apps), None
            )
        selected_tile = None
        for i, app in enumerate(apps):
            app_id = app.get("id") or app.get("module")
            btn = LauncherTile(
                app["name"], app_id, self.app_scroll, glow_color,
            )
            btn.setProperty("appId", app_id)
            btn.setProperty("tile", True)
            btn.setIcon(self._launcher_app_icon(app, theme_name))
            btn.setIconSize(QSize(64, 64))
            tile_size = preferences.get(app.get("module"), {}).get("size", "medium")
            preferred = {"small": QSize(164, 120), "medium": QSize(196, 140), "large": QSize(228, 158)}[tile_size]
            scale = min(1.0, tile_height_limit / preferred.height())
            width = max(140, round(preferred.width() * scale))
            height = max(96, round(preferred.height() * scale))
            btn.setFixedSize(width, height)
            btn.setFocusPolicy(Qt.StrongFocus)
            btn.installEventFilter(self)
            btn.focused.connect(self._select_app)
            btn.clicked.connect(lambda checked=False, a=app: self.open_app(a))
            self.grid.addWidget(btn, 0, i)
            if app_id == self._selected_app_id:
                selected_tile = btn
            total_width += width + self.grid.horizontalSpacing()
        total_width = max(total_width, self.app_scroll.viewport().width())
        self.grid_container.setFixedSize(total_width, tile_height_limit + 28)
        selected_app = next(
            (app for app in apps if (app.get("id") or app.get("module")) == self._selected_app_id),
            None,
        )
        self.dock_selection.setText(selected_app.get("name", "") if selected_app else "")
        if self.grid.count() and self.app_scroll.widget() is not None:
            self.app_scroll.ensureWidgetVisible(selected_tile or self.grid.itemAt(0).widget(), 24, 8)
        if selected_tile is not None and (focus_was_app or QApplication.focusWidget() is None):
            QTimer.singleShot(
                0,
                lambda tile=selected_tile: tile.setFocus()
                if shiboken6.isValid(tile)
                else None,
            )

    def _select_app(self, app_id):
        self._selected_app_id = app_id
        selected = next(
            (
                self.grid.itemAt(index).widget()
                for index in range(self.grid.count())
                if self.grid.itemAt(index).widget().property("appId") == app_id
            ),
            None,
        )
        self.dock_selection.setText(selected.text() if selected is not None else "")

    def _focus_selected_app(self):
        if not shiboken6.isValid(self):
            return False
        for index in range(self.grid.count()):
            tile = self.grid.itemAt(index).widget()
            if shiboken6.isValid(tile) and tile.property("appId") == self._selected_app_id:
                tile.setFocus()
                self.app_scroll.ensureWidgetVisible(tile, 54, 16)
                return True
        return False

    def _schedule_focus_selected_app(self):
        QTimer.singleShot(
            0,
            lambda launcher=self: launcher._focus_selected_app()
            if shiboken6.isValid(launcher)
            else None,
        )

    def _move_app_focus(self, tile, step):
        for index in range(self.grid.count()):
            if self.grid.itemAt(index).widget() is tile:
                target = max(0, min(index + step, self.grid.count() - 1))
                if target != index:
                    self.grid.itemAt(target).widget().setFocus()
                return True
        return False

    def _launcher_app_icon(self, app, theme_name):
        size = 112
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        module = str(app.get("module") or app.get("id") or app.get("name") or "")
        hue_seed = sum((index + 1) * ord(char) for index, char in enumerate(module))
        accent = QColor.fromHsv(hue_seed % 360, 160, 238)
        gradient = QLinearGradient(0, 0, size, size)
        gradient.setColorAt(0, accent.lighter(150))
        gradient.setColorAt(1, accent.darker(150))
        icon_path = QPainterPath()
        icon_path.addRoundedRect(4, 4, size - 8, size - 8, 28, 28)
        painter.setPen(QColor(255, 255, 255, 70))
        painter.setBrush(gradient)
        painter.drawPath(icon_path)
        painter.setPen(QColor(255, 255, 255, 24))
        painter.drawLine(22, 10, 90, 10)
        name = str(app.get("name") or "?").strip()
        initials = "".join(part[0] for part in name.split()[:2]).upper() or "?"
        font = QFont()
        font.setPointSize(40)
        font.setWeight(QFont.Weight.Bold)
        painter.setFont(font)
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, initials)
        painter.end()
        return QIcon(pixmap)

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
        if count == 10 and cols > 5:
            cols = 5
        return max(2, cols)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.populate_grid()

    def showEvent(self, event):
        super().showEvent(event)
        self._schedule_focus_selected_app()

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
        QFrame#launcherHeader {{
            background: {t['panel']};
            border-bottom: 1px solid {t['border']};
        }}
        QLabel#osLabel {{ color: {t['text']}; }}
        QLabel#clockLabel {{ color: {t['muted']}; }}
        QFrame#launcherContentContainer {{ background: transparent; }}
        QLabel#launcherSectionTitle {{
            color: {t['muted']};
            font-size: 13px;
            font-weight: 800;
            letter-spacing: 2px;
        }}
        QFrame#launcherStatusCard {{
            background: {t['panel']};
            border: 1px solid {t['border']};
            border-radius: 18px;
        }}
        QLabel#launcherStatusTitle {{
            color: {t['muted']};
            font-size: 12px;
            font-weight: 800;
            letter-spacing: 1.5px;
        }}
        QLabel#launcherStatusValue {{
            color: {t['text']};
            font-size: 18px;
            font-weight: 700;
        }}
        QScrollArea#launcherAppScroll {{ background: transparent; }}
        QPushButton[tile=\"true\"] {{
            text-align: center;
            padding: 12px 14px;
            font-size: 19px;
            font-weight: 700;
            background: {t['tile']};
            border: 2px solid {t['border']};
            border-radius: 30px;
            {scanlines}
        }}
        QPushButton[tile=\"true\"]:hover {{ background: {t['tile_hover']}; border: 2px solid {t['focus']}; }}
        QPushButton[tile=\"true\"]:focus {{
            background: {t['tile_focus']}; border: 5px solid {t['focus']};
            padding: 10px 12px;
        }}
        QPushButton#profileButton {{
            border-radius: 28px;
            padding-left: 14px;
            padding-right: 20px;
            font-size: 18px;
            background: {t['tile']};
            border: 1px solid {t['border']};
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
        fallback = wallpaper_fallback(theme)
        wallpaper = resolve_wallpaper(profile=active, config=self.config)
        pm = load_wallpaper(wallpaper, fallback=fallback)
        self.wallpaper = pm if not pm.isNull() else None
        self.update()

    def reload_wallpaper(self, wallpaper_path):
        if not wallpaper_path:
            self.load_wallpaper()
            return
        fallback = wallpaper_fallback(self.config.get("ui_theme", "modern"))
        pm = load_wallpaper(wallpaper_path, fallback=fallback)
        if pm.isNull():
            self.notifications.show("Wallpaper unavailable", "The selected image could not be loaded.")
            return
        self.wallpaper = pm
        self.update()
        self.notifications.show("Wallpaper updated", "Your new wallpaper is now active.")

    def update_clock(self):
        self.clock_label.setText(
            datetime.now().strftime("%a, %b %d  ·  %I:%M %p").replace(" 0", " ")
        )

    def _status_card(self, title, value_label, initial):
        card = QFrame()
        card.setObjectName("launcherStatusCard")
        card.setFixedSize(220, 112)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(8)
        title_label = QLabel(title.upper())
        title_label.setObjectName("launcherStatusTitle")
        value_label.setText(initial)
        value_label.setObjectName("launcherStatusValue")
        value_label.setWordWrap(True)
        layout.addWidget(title_label)
        layout.addWidget(value_label)
        layout.addStretch()
        return card

    def update_status(self):
        try:
            system = get_system_info()
        except Exception:
            self.status_device.setText("Unavailable")
            self.status_memory.setText("Unavailable")
            self.status_storage.setText("Unavailable")
            self.status_network.setText("Unavailable")
            return

        operating = system.get("operating_system", {})
        hardware = system.get("hardware", {})
        device_parts = [
            operating.get("name", ""),
            hardware.get("architecture", ""),
        ]
        self.status_device.setText(" · ".join(part for part in device_parts if part and part != "unknown") or "Ready")

        memory = system.get("memory", {})
        available = memory.get("available_human", "unknown")
        total = memory.get("total_human", "unknown")
        self.status_memory.setText(
            f"{available} available" if available != "unknown"
            else f"{total} total"
        )

        storage = system.get("storage", [])
        if storage:
            drive = storage[0]
            free = drive.get("free_human", "unknown")
            total = drive.get("total_human", "unknown")
            self.status_storage.setText(
                f"{free} free" if free != "unknown"
                else f"{total} total"
            )
        else:
            self.status_storage.setText("Unavailable")

        network = system.get("network", {})
        interfaces = network.get("interfaces", [])
        if interfaces:
            names = [item.get("name", "") for item in interfaces if item.get("name")]
            self.status_network.setText(names[0] if names else "Connected")
        else:
            self.status_network.setText("No address")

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
                self.manager.close_all_except(app["module"])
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
                self.manager.track_external_process(app.get("id", "external"), proc)
                self.windows.append(proc)
                self.show()
                return
        except Exception as e:
            self.show()
            self._schedule_focus_selected_app()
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
        self._schedule_focus_selected_app()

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
            if isinstance(obj, LauncherTile):
                if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
                    step = -1 if event.key() == Qt.Key.Key_Left else 1
                    if self._move_app_focus(obj, step):
                        event.accept()
                        return True
                elif event.key() == Qt.Key.Key_Up:
                    self.profile_button.setFocus()
                    event.accept()
                    return True
            elif obj is self.profile_button and event.key() == Qt.Key.Key_Down:
                self._focus_selected_app()
                event.accept()
                return True
        return False

    def closeEvent(self, event):
        try:
            self.manager.shutdown()
        finally:
            super().closeEvent(event)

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
