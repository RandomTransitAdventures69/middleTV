import sys
import json
import re
import importlib
from pathlib import Path
from PySide6.QtWidgets import (
    QApplication, QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QFrame,
    QStackedWidget, QDialog, QInputDialog, QLineEdit, QComboBox, QMessageBox, QScrollArea,
    QCheckBox, QDialogButtonBox, QColorDialog, QFileDialog,
)
from PySide6.QtGui import QColor
from PySide6.QtCore import QEvent, Qt, QTimer, QUrl
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from core.config import load_config, save_config, load_settings, save_settings, CONFIG_DIR, BASE_DIR
from core.tv_ui import TVSidebar
from core.media_servers import (
    MediaServerConfigError, load_media_servers, save_media_servers,
    normalize_server_url,
)
from core.theme import app_stylesheet, get_theme, THEMES
from core.ui_customization import update_customization


class SettingsRow(QPushButton):
    """Large focusable row; Up/Down move through the current page."""

    def __init__(self, title, value="", parent=None):
        super().__init__(parent)
        self.setObjectName("settingsRow")
        self.setMinimumHeight(84)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(24, 0, 20, 0)
        layout.setSpacing(14)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("settingTitle")
        self.title_label.setWordWrap(True)
        self.value_label = QLabel(value)
        self.value_label.setObjectName("settingValue")
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.value_label.setWordWrap(True)
        chevron = QLabel("›")
        chevron.setObjectName("settingChevron")
        chevron.setFixedWidth(22)
        layout.addWidget(self.title_label)
        layout.addStretch(1)
        layout.addWidget(self.value_label)
        layout.addWidget(chevron)

    def set_value(self, value):
        self.value_label.setText(value)

    def _page_rows(self):
        parent = self.parentWidget()
        if parent is None:
            return []
        return [
            row for row in parent.findChildren(SettingsRow)
            if row.isVisible()
        ]

    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            rows = self._page_rows()
            if rows and self in rows:
                step = -1 if key == Qt.Key.Key_Up else 1
                rows[(rows.index(self) + step) % len(rows)].setFocus()
                event.accept()
                return
        if key == Qt.Key.Key_Left:
            window = self.window()
            buttons = getattr(window, "cat_buttons", []) if window else []
            index = getattr(window, "category_index", 0) if window else 0
            if buttons:
                buttons[index % len(buttons)].setFocus()
                event.accept()
                return
        super().keyPressEvent(event)


class SettingsSidebar(TVSidebar):
    """TV navigation rail with Right-to-page and Up/Down category focus."""

    def __init__(self, sections, **kwargs):
        super().__init__(sections, **kwargs)
        for button in self.buttons.values():
            button.installEventFilter(self)

    def eventFilter(self, watched, event):
        if (
            watched in self.buttons.values()
            and event.type() == QEvent.Type.KeyPress
        ):
            keys = list(self.buttons.values())
            key = event.key()
            if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
                step = -1 if key == Qt.Key.Key_Up else 1
                keys[(keys.index(watched) + step) % len(keys)].setFocus()
                return True
            if key == Qt.Key.Key_Right:
                window = self.window()
                stack = getattr(window, "stack", None) if window else None
                page = stack.currentWidget() if stack is not None else None
                row = page.findChild(SettingsRow) if page is not None else None
                if row is not None:
                    row.setFocus()
                    return True
        return super().eventFilter(watched, event)


class Page(QWidget):
    def __init__(self, title):
        super().__init__()
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(28, 18, 28, 18)
        self.outer.setSpacing(12)
        h = QLabel(title)
        h.setObjectName("pageTitle")
        self.outer.addWidget(h)
        scroll = QScrollArea()
        scroll.setObjectName("settingsPageScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        self.layout = QVBoxLayout(body)
        self.layout.setContentsMargins(0, 0, 8, 0)
        self.layout.setSpacing(12)
        self.layout.addStretch(1)
        scroll.setWidget(body)
        self.outer.addWidget(scroll, 1)

    def add_row(self, row):
        self.layout.insertWidget(self.layout.count() - 1, row)


class App(QWidget):
    is_middletv_root = True

    def __init__(self, wallpaper_callback=None, profile_manager=None):
        super().__init__()
        self.setProperty("rootSurface", True)
        self.wallpaper_callback = wallpaper_callback
        self.profile_manager = profile_manager
        self.setWindowTitle("Settings - MiddleTV")
        self.rows = {}
        self._server_test_network = QNetworkAccessManager(self)
        self._server_test_reply = None
        self._build()
        self.apply_style()

    def servers_file(self):
        return CONFIG_DIR / "media_servers.json"

    def load_servers(self):
        try:
            self.server_config_error = None
            return load_media_servers(self.servers_file())
        except MediaServerConfigError as error:
            self.server_config_error = str(error)
            return {"active_server": "", "primary_server": "", "servers": {}}

    def save_servers(self, data):
        data = save_media_servers(data, self.servers_file())
        cfg = load_config()
        cfg["primary_media_server"] = data.get("primary_server") or data.get("active_server") or ""
        save_config(cfg)

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        cats = [
            "Appearance", "Profiles", "Media Servers", "Applications",
            "System", "Integrations", "Notifications", "Developer",
        ]
        glyphs = {
            "Appearance": "◐", "Profiles": "◎", "Media Servers": "▣",
            "Applications": "◫", "System": "⚙", "Integrations": "⌁",
            "Notifications": "◌", "Developer": "⌘",
        }
        self.sidebar = SettingsSidebar(
            tuple((name, name, glyphs[name]) for name in cats),
            prefix="settings",
            logo="MiddleTV",
            logo_sub="SETTINGS",
            status="Settings and app controls",
        )
        self.stack = QStackedWidget()
        self.stack.setObjectName("settingsContent")
        self.cat_buttons = [self.sidebar.buttons[name] for name in cats]
        self.sidebar.navigate.connect(
            lambda key: self.show_category(cats.index(key))
        )

        main = QHBoxLayout()
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(0)
        main.addWidget(self.sidebar)
        main.addWidget(self.stack, 1)
        root.addLayout(main, 1)

        bottom = QHBoxLayout()
        bottom.setContentsMargins(28, 0, 28, 22)
        bottom.addStretch(1)
        back = QPushButton("Back")
        back.setObjectName("secondaryButton")
        back.setMinimumHeight(64)
        back.clicked.connect(self.close)
        bottom.addWidget(back)
        root.addLayout(bottom)

        self._build_pages()
        self.show_category(0)
        self.cat_buttons[0].setFocus()

    def row(self, page, title, value="", fn=None):
        r = SettingsRow(title, value)
        if fn:
            r.clicked.connect(fn)
        page.add_row(r)
        self.rows[title] = r
        return r

    def _build_pages(self):
        cfg = load_config()
        settings = load_settings()
        # Appearance
        p = Page("Appearance")
        self.row(p, "UI Theme", THEMES.get(cfg.get("ui_theme", "modern"), THEMES["modern"])["name"], self.choose_theme)
        self.row(p, "Wallpaper", Path(cfg.get("wallpaper") or "Not set").name or "Not set", self.open_appearance)
        self.row(p, "Accent Color", cfg.get("accent_color", "#3fa9ff"), self.choose_accent_color)
        self.row(p, "UI Scale", settings.get("ui_scale", "100%"), lambda: self.choose_setting("UI Scale", "ui_scale", ["90%", "100%", "110%", "125%", "150%"], settings))
        self.row(p, "Focus Appearance", "Theme default", lambda: QMessageBox.information(self, "Focus Appearance", "Focus styling follows the selected UI theme."))
        saver_status = (
            f"On · {settings.get('screensaver_idle_minutes', 10)} minutes"
            if settings.get("screensaver_enabled", False) else "Off"
        )
        self.row(p, "Screensaver", saver_status, self.configure_screensaver)
        self.row(p, "Startup Behavior", "Check installation files" if settings.get("startup_check_installation", True) else "Skip installation check", self.toggle_startup_check)
        self.stack.addWidget(p)
        # Profiles
        p = Page("Profiles")
        self.row(p, "Manage Profiles", "Create, edit, delete and configure profiles", self.open_profiles)
        self.row(p, "Active Profile", self.active_profile_name(), self.choose_active_profile)
        self.row(p, "Switch Profile", "Return to the profile picker without restarting", self.switch_profile)
        self.row(p, "Profile-specific Settings", "Wallpaper, weather city and isolated settings", self.open_profiles)
        self.row(p, "Service Connections", "Per-profile YouTube/Spotify/media credentials", self.open_profiles)
        self.row(p, "Remember Last Profile", "On" if settings.get("remember_last_profile", True) else "Off", self.toggle_remember_last_profile)
        self.row(p, "Profile Picker At Startup", "On" if settings.get("show_profile_selector_on_startup", False) else "Off", self.toggle_startup_profile_picker)
        self.stack.addWidget(p)
        # Media Servers
        p = Page("Media Servers")
        self.row(p, "Jellyfin / Plex Status", self.media_status(), self.open_media_app)
        self.row(p, "Add or Edit Server", "Manage saved servers", self.manage_servers)
        self.row(p, "Primary Media Tile", cfg.get("primary_media_server") or "Automatic", self.choose_primary_server)
        self.row(p, "Test Connection", "Run a basic URL check", self.test_media_connection)
        self.stack.addWidget(p)
        # Applications
        p = Page("Applications")
        self.row(p, "Installed MiddleTV Apps", "About, Settings, Files, Clock, Media, Flight Tracker, YouTube, Spotify, Terminal, Tailscale, Store", None)
        self.row(p, "App Tutorials", "Replay introductions for any application", self.open_tutorial_manager)
        self.row(p, "Application Store", "Install allow-listed host packages", self.open_store)
        self.row(p, "Application Installation", "Open installer", self.open_app_installer)
        self.row(p, "Application Settings", "YouTube/Spotify/Media are in Integrations and Media Servers", None)
        self.stack.addWidget(p)
        # System
        p = Page("System")
        self.row(p, "System Information", self.system_summary(), self.show_system_info)
        self.row(p, "Setup Wizard", "Optional first-run configuration", self.open_setup_wizard)
        self.row(p, "System Updates", "Check and apply OS updates", self.open_system_updates)
        self.row(p, "Package Management", "Use System Updates / App Installer", None)
        self.row(p, "Network Status", settings.get("connection", "Automatic"), lambda: self.choose_setting("Connection", "connection", ["Automatic", "Ethernet", "Wi-Fi", "Offline"], settings))
        self.row(p, "Controller Support", self.controller_status(), None)
        self.row(p, "Storage Information", "Available in System Information", self.show_system_info)
        self.stack.addWidget(p)
        # Integrations
        p = Page("Integrations")
        self.row(p, "Tailscale", "Use the existing Tailscale installation", self.open_tailscale)
        self.row(p, "YouTube API Key", "Configured" if cfg.get("youtube_api_key") else "Not configured", self.set_youtube_key)
        self.row(p, "Spotify Client ID", "Configured" if cfg.get("spotify_client_id") else "Not configured", self.set_spotify_client_id)
        self.row(p, "Spotify Sign In", "Open Spotify app to authenticate", self.open_spotify)
        self.stack.addWidget(p)
        # Notifications
        p = Page("Notifications")
        enabled = settings.get("notifications_enabled", True)
        self.row(p, "In-App Notifications", "On" if enabled else "Off", self.toggle_notifications)
        self.row(p, "System Notifications", "Depends on operating system support", None)
        self.stack.addWidget(p)
        # Developer
        p = Page("Developer")
        self.row(p, "Integration Details", "Spotify and YouTube connection information", self.show_integration_details)
        self.row(p, "System Diagnostics", "OS, storage and configuration paths", self.show_system_info)
        self.row(p, "Tutorial Records", "View saved tutorial status", self.show_tutorial_records)
        self.row(p, "Set Testing Wallpaper", Path(load_config().get("wallpaper") or "Bundled default").name or "Bundled default", self.set_testing_wallpaper)
        self.stack.addWidget(p)

    def show_category(self, index):
        self.category_index = index
        self.stack.setCurrentIndex(index)
        key = self.sidebar.order()[index]
        self.sidebar.set_active(key)
        for b in self.cat_buttons:
            b.style().unpolish(b)
            b.style().polish(b)

    def choose_theme(self):
        cfg = load_config()
        names = [THEMES[k]["name"] for k in THEMES]
        keys = list(THEMES.keys())
        cur = cfg.get("ui_theme", "modern")
        idx = keys.index(cur) if cur in keys else 0
        choice, ok = QInputDialog.getItem(self, "UI Theme", "Theme:", names, idx, False)
        if ok:
            update_customization(theme=keys[names.index(choice)])
            self.rows["UI Theme"].set_value(choice)
            self.apply_style()
            from core.ui_scale import refresh_ui_scale
            refresh_ui_scale()

    def choose_accent_color(self):
        config = load_config()
        color = QColorDialog.getColor(
            QColor(config.get("accent_color", "#3fa9ff")),
            self,
            "System accent color",
        )
        if not color.isValid():
            return
        update_customization(accent_color=color.name())
        self.rows["Accent Color"].set_value(color.name())
        self.apply_style()
        from core.ui_scale import refresh_ui_scale
        refresh_ui_scale()

    def open_appearance(self):
        from apps.settings.appearance import Appearance
        self._child = Appearance(self.wallpaper_callback, self.profile_manager)
        self._child.showFullScreen()

    def toggle_startup_check(self):
        s = load_settings()
        s["startup_check_installation"] = not s.get("startup_check_installation", True)
        save_settings(s)
        self.rows["Startup Behavior"].set_value("Check installation files" if s["startup_check_installation"] else "Skip installation check")

    def configure_screensaver(self):
        settings = load_settings()
        dialog = QDialog(self)
        dialog.setWindowTitle("Screensaver")
        layout = QVBoxLayout(dialog)
        enabled = QCheckBox("Enable idle screensaver")
        enabled.setChecked(settings.get("screensaver_enabled", False))
        interval = QComboBox()
        interval.addItems(["1", "5", "10", "15", "30", "60"])
        current = str(settings.get("screensaver_idle_minutes", 10))
        interval.setCurrentText(current if interval.findText(current) >= 0 else "10")
        layout.addWidget(enabled)
        layout.addWidget(QLabel("Activate after (minutes):"))
        layout.addWidget(interval)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.setStyleSheet(self.dialog_style())
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        settings["screensaver_enabled"] = enabled.isChecked()
        settings["screensaver_idle_minutes"] = int(interval.currentText())
        save_settings(settings)
        status = f"On · {interval.currentText()} minutes" if enabled.isChecked() else "Off"
        self.rows["Screensaver"].set_value(status)
        from core.screensaver import refresh_screensaver
        refresh_screensaver()

    def choose_setting(self, title, key, choices, settings=None):
        # Always work from the current on-disk settings. A dict captured when
        # the page was built can be stale and would revert other changes.
        s = load_settings()
        cur = s.get(key, choices[0])
        idx = choices.index(cur) if cur in choices else 0
        choice, ok = QInputDialog.getItem(self, title, title + ":", choices, idx, False)
        if ok:
            s[key] = choice
            save_settings(s)
            if title in self.rows:
                self.rows[title].set_value(choice)
            if key == "ui_scale":
                from core.ui_scale import refresh_ui_scale
                refresh_ui_scale()

    def active_profile_name(self):
        try:
            from core.profile_manager import ProfileManager
            return ProfileManager().active().get("name", "Default")
        except Exception:
            return "Default"

    def open_profiles(self):
        from apps.profiles.app import App as ProfilesApp
        self._profiles = ProfilesApp()
        self._profiles.profile_changed.connect(
            lambda name: self.rows["Active Profile"].set_value(name)
        )
        app = QApplication.instance()
        installer = getattr(app, "_event_filter_installer", None) if app else None
        if installer is not None:
            installer.install_on(self._profiles)
        self._profiles.showFullScreen()

    def switch_profile(self):
        from core.profile_selector import ProfileSelectorScreen

        self._selector = ProfileSelectorScreen(
            on_selected=self._profile_switched,
            on_manage=self.open_profiles,
        )
        app = QApplication.instance()
        installer = getattr(app, "_event_filter_installer", None) if app else None
        if installer is not None:
            installer.install_on(self._selector)
        self._selector.showFullScreen()

    def _profile_switched(self, profile_id):
        self.rows["Active Profile"].set_value(self.active_profile_name())

    def toggle_remember_last_profile(self):
        s = load_settings()
        s["remember_last_profile"] = not s.get("remember_last_profile", True)
        save_settings(s)
        self.rows["Remember Last Profile"].set_value("On" if s["remember_last_profile"] else "Off")

    def toggle_startup_profile_picker(self):
        s = load_settings()
        enabled = not s.get("show_profile_selector_on_startup", False)
        s["show_profile_selector_on_startup"] = enabled
        save_settings(s)
        self.rows["Profile Picker At Startup"].set_value("On" if enabled else "Off")

    def open_setup_wizard(self):
        """Run the optional setup wizard without replacing the OS at boot."""
        module = importlib.import_module(" middletv_oobe_app")
        self.hide()

        def finished():
            self._setup_wizard = None
            QTimer.singleShot(0, self._show_home)

        window = module.App(on_complete=finished, on_cancel=finished)
        self._setup_wizard = window
        app = QApplication.instance()
        installer = getattr(app, "_event_filter_installer", None) if app else None
        if installer is not None:
            installer.install_on(window)
        window.showFullScreen()

    def _show_home(self):
        if not self.isVisible():
            self.showFullScreen()
        self.raise_()
        self.activateWindow()

    def choose_active_profile(self):
        from core.profile_manager import ProfileManager
        pm = ProfileManager()
        profiles = pm.profiles()
        ids = list(profiles.keys())
        if not ids:
            return
        # Display names are not guaranteed unique; include the ID when a name
        # repeats so the selection always maps back to the right profile.
        names = [profiles[i].get("name", i) for i in ids]
        seen = {}
        labels = []
        for pid, name in zip(ids, names):
            label = name
            suffix = 1
            while label in seen:
                label = f"{name} [{pid}]" if suffix == 1 else f"{name} [{pid} #{suffix}]"
                suffix += 1
            seen[label] = pid
            labels.append(label)
        idx = ids.index(pm.active_id()) if pm.active_id() in ids else 0
        choice, ok = QInputDialog.getItem(self, "Active Profile", "Profile:", labels, idx, False)
        if ok:
            pid = seen[choice]
            pm.set_active(pid)
            self.rows["Active Profile"].set_value(profiles[pid].get("name", pid))

    def media_status(self):
        data = self.load_servers()
        if self.server_config_error:
            return "Invalid configuration"
        servers = data.get("servers", {})
        if not servers:
            return "No servers configured"
        active = data.get("active_server") or next(iter(servers))
        s = servers.get(active, {})
        return f"{s.get('name','Server')} ({s.get('type','media')})"

    def open_media_app(self):
        from apps.media_server.app import App as MediaApp
        self._media = MediaApp()
        self._media.showFullScreen()

    def manage_servers(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Media Servers")
        dialog.setMinimumWidth(620)
        layout = QVBoxLayout(dialog)
        combo = QComboBox(); combo.setMinimumHeight(50)
        ids = []
        def reload_combo():
            combo.clear(); ids.clear()
            d = self.load_servers()
            for sid, s in d.get("servers", {}).items():
                combo.addItem(f"{s.get('name', sid)} - {s.get('type', 'server')} ({s.get('url','')})", sid)
                ids.append(sid)
        reload_combo()
        layout.addWidget(QLabel("Saved servers"))
        layout.addWidget(combo)
        buttons = QHBoxLayout()
        for label, fn in [("Add", None), ("Use", None), ("Remove", None), ("Back", dialog.reject)]:
            b = QPushButton(label); b.setMinimumHeight(48); buttons.addWidget(b)
            if label == "Back": b.clicked.connect(fn)
            if label == "Add": b.clicked.connect(lambda: self._add_server(dialog, reload_combo))
            if label == "Use": b.clicked.connect(lambda: self._use_server(combo.currentData(), dialog, reload_combo))
            if label == "Remove": b.clicked.connect(lambda: self._remove_server(combo.currentData(), reload_combo))
        layout.addLayout(buttons)
        dialog.setStyleSheet(self.dialog_style())
        dialog.exec()
        self.rows["Jellyfin / Plex Status"].set_value(self.media_status())

    def _add_server(self, parent, reload_cb):
        data = self.load_servers()
        if self.server_config_error:
            QMessageBox.warning(parent, "Media Servers", self.server_config_error)
            return
        name, ok = QInputDialog.getText(parent, "Server Name", "Name:")
        if not ok or not name.strip(): return
        url, ok = QInputDialog.getText(parent, "Server URL", "URL (http://...):")
        if not ok or not url.strip(): return
        types = ["Jellyfin", "Plex"]
        kind, ok = QInputDialog.getItem(parent, "Server Type", "Type:", types, 0, False)
        if not ok: return
        try:
            url = normalize_server_url(url)
        except MediaServerConfigError as error:
            QMessageBox.warning(parent, "Invalid server URL", str(error))
            return
        d = data
        sid = re.sub(r"[^a-z0-9._-]+", "_", name.strip().lower()).strip("._-") or "server"
        base = sid; n = 2
        while sid in d['servers']:
            sid = f"{base}_{n}"; n += 1
        d['servers'][sid] = {"name": name.strip(), "url": url, "type": kind.lower()}
        d['active_server'] = d.get('active_server') or sid
        d['primary_server'] = d.get('primary_server') or sid
        try:
            self.save_servers(d)
        except (MediaServerConfigError, OSError) as error:
            QMessageBox.warning(parent, "Media Servers", f"Could not save this server:\n\n{error}")
            return
        reload_cb()

    def _use_server(self, sid, parent, reload_cb):
        if not sid: return
        d = self.load_servers(); d['active_server'] = sid; d['primary_server'] = sid
        try:
            self.save_servers(d)
        except (MediaServerConfigError, OSError) as error:
            QMessageBox.warning(parent, "Media Servers", f"Could not select this server:\n\n{error}")
            return
        reload_cb()
        QMessageBox.information(parent, "Media Servers", "Active server updated.")

    def _remove_server(self, sid, reload_cb):
        if not sid: return
        d = self.load_servers(); d['servers'].pop(sid, None)
        if d.get('active_server') == sid: d['active_server'] = next(iter(d['servers']), '')
        if d.get('primary_server') == sid: d['primary_server'] = d.get('active_server', '')
        try:
            self.save_servers(d)
        except (MediaServerConfigError, OSError) as error:
            QMessageBox.warning(self, "Media Servers", f"Could not remove this server:\n\n{error}")
            return
        reload_cb()

    def choose_primary_server(self):
        d = self.load_servers(); servers = d.get('servers', {})
        if not servers:
            QMessageBox.information(self, "Media Servers", "Configure a Jellyfin or Plex server first."); return
        ids = list(servers.keys()); names = [servers[i].get('name', i) for i in ids]
        # Server names can repeat; disambiguate with the ID so the selected
        # label always identifies the exact server.
        seen = {}
        labels = []
        for sid, name in zip(ids, names):
            label = name
            suffix = 1
            while label in seen:
                label = f"{name} [{sid}]" if suffix == 1 else f"{name} [{sid} #{suffix}]"
                suffix += 1
            seen[label] = sid
            labels.append(label)
        idx = ids.index(d.get('primary_server','')) if d.get('primary_server','') in ids else 0
        choice, ok = QInputDialog.getItem(self, "Primary Media Tile", "Server:", labels, idx, False)
        if ok:
            d['primary_server'] = seen[choice]
            d['active_server'] = d['primary_server']
            try:
                self.save_servers(d)
            except (MediaServerConfigError, OSError) as error:
                QMessageBox.warning(self, "Media Servers", f"Could not select this server:\n\n{error}")
                return
            selected_id = seen[choice]
            self.rows["Primary Media Tile"].set_value(
                servers[selected_id].get("name", selected_id)
            )

    def test_media_connection(self):
        d = self.load_servers(); servers = d.get('servers', {})
        if self.server_config_error:
            QMessageBox.warning(self, "Test Connection", self.server_config_error)
            return
        sid = d.get('active_server') or (next(iter(servers)) if servers else '')
        if not sid or sid not in servers:
            QMessageBox.information(self, "Test Connection", "No media server is configured."); return
        s = servers[sid]; url = s.get('url','')
        if self._server_test_reply is not None:
            stale_reply = self._server_test_reply
            self._server_test_reply = None
            stale_reply.abort()
            stale_reply.deleteLater()
        request = QNetworkRequest(QUrl(url))
        request.setRawHeader(b"User-Agent", b"MiddleTV")
        request.setRawHeader(b"Range", b"bytes=0-0")
        request.setTransferTimeout(5000)
        reply = self._server_test_network.get(request)
        self._server_test_reply = reply
        self.rows["Test Connection"].set_value("Testing…")
        reply.metaDataChanged.connect(
            lambda current=reply: current.abort()
            if current.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) is not None
            else None
        )
        reply.finished.connect(lambda current=reply, name=s.get("name", "server"): self._media_test_finished(current, name))

    def _media_test_finished(self, reply, server_name):
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        error = reply.errorString()
        network_error = reply.error()
        reply.deleteLater()
        if reply is not self._server_test_reply:
            return
        self._server_test_reply = None
        self.rows["Test Connection"].set_value("Run a basic URL check")
        if status is not None:
            QMessageBox.information(
                self, "Test Connection",
                f"Reached {server_name}.\nHTTP status: {status}"
                + ("\nThe server requested authentication." if status in (401, 403) else ""),
            )
        elif network_error != QNetworkReply.NetworkError.NoError:
            QMessageBox.warning(self, "Test Connection", f"Could not reach {server_name}.\n\n{error}")
        else:
            QMessageBox.warning(self, "Test Connection", f"No HTTP response was received from {server_name}.")

    def open_app_installer(self):
        from apps.settings.system_tools import AppInstaller
        self._installer = AppInstaller(); self._installer.showFullScreen()

    def open_store(self):
        from apps.store.app import App as StoreApp
        self._store = StoreApp()
        self._store.showFullScreen()

    def open_tailscale(self):
        from apps.tailscale.app import App as TailscaleApp
        self._tailscale = TailscaleApp()
        self._tailscale.showFullScreen()

    def open_system_updates(self):
        from apps.settings.system_tools import SystemUpdates
        self._updates = SystemUpdates(); self._updates.showFullScreen()

    def system_summary(self):
        import platform
        return f"{platform.system()} {platform.release()}"

    def controller_status(self):
        controller = getattr(QApplication.instance(), "_gamepad_controller", None)
        if controller is None:
            return "Keyboard navigation active"
        from core.gamepad import controller_status
        return controller_status(controller)

    def show_system_info(self):
        import platform, shutil
        total, used, free = shutil.disk_usage(Path.home())
        msg = (
            f"OS: {platform.system()} {platform.release()}\n"
            f"Machine: {platform.machine()}\n"
            f"Python: {platform.python_version()}\n"
            f"Home storage free: {free // (1024**3)} GiB / {total // (1024**3)} GiB\n"
            f"Config: {CONFIG_DIR}"
        )
        QMessageBox.information(self, "System Information", msg)

    def show_integration_details(self):
        try:
            import keyring
        except ImportError:
            keyring = None
        storage = (
            "OS credential store when available"
            if keyring is not None
            else "Restricted local configuration file (OS keyring unavailable)"
        )
        details = (
            "Spotify\n"
            "• Search, playlists and saved tracks use Spotify's Web API.\n"
            "• Sign-in uses Spotify's supported authorization flow (PKCE).\n"
            "• Playback is sent to a Spotify Connect device; MiddleTV does not "
            "decode or stream audio.\n"
            "• A device must be online; a Premium account is normally needed "
            "for on-demand playback.\n"
            f"• Tokens: {storage}.\n\n"
            "YouTube\n"
            "• Search and playback require a YouTube Data API key.\n"
            "• Configure it in Settings > Integrations or in a profile's "
            "Service Connections.\n\n"
            "Raw connection errors are shown by each app when a request fails."
        )
        box = QMessageBox(self)
        box.setWindowTitle("Integration Details")
        box.setText(details)
        box.setStyleSheet(self.dialog_style())
        box.exec()

    def set_testing_wallpaper(self):
        """Developer/testing helper: pick a wallpaper file and persist it as the default."""
        file, _ = QFileDialog.getOpenFileName(
            self,
            "Choose Testing Wallpaper",
            str((BASE_DIR / "wallpapers").resolve()),
            "Images (*.png *.jpg *.jpeg *.bmp *.webp *.svg);;All files (*)",
        )
        if not file:
            return
        update_customization(wallpaper=file)
        cfg = load_config()
        if self.profile_manager is not None:
            try:
                self.profile_manager.update_profile(self.profile_manager.active_id(), wallpaper=file)
            except Exception:
                pass
        if self.wallpaper_callback:
            self.wallpaper_callback(cfg)
        self.rows["Set Testing Wallpaper"].set_value(Path(file).name or file)
        QMessageBox.information(self, "Testing Wallpaper", f"Default/testing wallpaper set to:\n{file}")

    def show_tutorial_records(self):
        from core.tutorial import has_seen_tutorial
        from core.app_tutorials import TUTORIALS

        lines = []
        for content in TUTORIALS.values():
            state = "Seen" if has_seen_tutorial(content.app_id) else "Not seen yet"
            lines.append(f"{content.app_name}: {state}")
        box = QMessageBox(self)
        box.setWindowTitle("Tutorial Records")
        box.setText("\n".join(lines) or "No tutorials are installed.")
        box.setStyleSheet(self.dialog_style())
        box.exec()

    def open_tutorial_manager(self):
        from core.app_tutorials import TUTORIALS
        from core.tutorial import TutorialDialog, has_seen_tutorial, reset_tutorial

        dialog = QDialog(self)
        dialog.setWindowTitle("App Tutorials")
        dialog.setMinimumSize(920, 720)
        dialog.setStyleSheet(self.dialog_style())
        layout = QVBoxLayout(dialog)
        title = QLabel("App Tutorials")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        subtitle = QLabel("Watch an introduction again, or replay every app guide.")
        subtitle.setObjectName("muted")
        layout.addWidget(subtitle)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        panel = QWidget()
        rows = QVBoxLayout(panel)
        for content in TUTORIALS.values():
            row = QFrame()
            row.setObjectName("settingsRow")
            row_layout = QHBoxLayout(row)
            label = QLabel(
                f"{content.app_name}\n{content.tagline}\n"
                f"Status: {'Seen' if has_seen_tutorial(content.app_id) else 'Not seen yet'}"
            )
            label.setWordWrap(True)
            label.setMinimumHeight(78)
            row_layout.addWidget(label, 1)
            replay = QPushButton("Replay")
            replay.setMinimumSize(160, 56)
            replay.clicked.connect(
                lambda checked=False, app_id=content.app_id: self._play_tutorials(
                    [app_id], source=dialog,
                )
            )
            row_layout.addWidget(replay)
            rows.addWidget(row)
        scroll.setWidget(panel)
        layout.addWidget(scroll, 1)

        actions = QHBoxLayout()
        replay_all = QPushButton("Replay All Tutorials")
        replay_all.setMinimumSize(260, 64)
        replay_all.clicked.connect(lambda: self._replay_all_tutorials(dialog))
        close = QPushButton("Close")
        close.setMinimumSize(160, 64)
        close.clicked.connect(dialog.close)
        actions.addStretch()
        actions.addWidget(replay_all)
        actions.addWidget(close)
        layout.addLayout(actions)
        dialog.exec()

    def _replay_all_tutorials(self, source=None):
        from core.app_tutorials import TUTORIALS
        from core.tutorial import reset_tutorial

        reset_tutorial()
        if source is not None:
            source.close()
        self._play_tutorials(list(TUTORIALS.keys()), source=self)

    def _play_tutorials(self, app_ids, source=None):
        from core.tutorial import tutorial_dialog

        queue = list(app_ids)

        def play_next():
            if not queue:
                if source is not None:
                    try:
                        source.raise_()
                        source.activateWindow()
                    except RuntimeError:
                        pass
                return
            app_id = queue.pop(0)
            dialog = tutorial_dialog(app_id, parent=source, on_finish=lambda *_: play_next())
            if dialog is None:
                play_next()
                return
            installer = getattr(QApplication.instance(), "_event_filter_installer", None)
            if installer is not None:
                installer.install_on(dialog)
            dialog.showFullScreen()
            dialog.raise_()
            dialog.activateWindow()

        play_next()

    def set_youtube_key(self):
        cfg = load_config()
        val, ok = QInputDialog.getText(self, "YouTube API Key", "API key:", QLineEdit.Normal, cfg.get("youtube_api_key", ""))
        if ok:
            cfg["youtube_api_key"] = val.strip(); save_config(cfg)
            self.rows["YouTube API Key"].set_value("Configured" if cfg["youtube_api_key"] else "Not configured")

    def set_spotify_client_id(self):
        cfg = load_config()
        val, ok = QInputDialog.getText(self, "Spotify Client ID", "Client ID:", QLineEdit.Normal, cfg.get("spotify_client_id", ""))
        if ok:
            cfg["spotify_client_id"] = val.strip(); save_config(cfg)
            self.rows["Spotify Client ID"].set_value("Configured" if cfg["spotify_client_id"] else "Not configured")
            QMessageBox.information(self, "Spotify", "Client ID saved. Open the Spotify app to complete sign-in when OAuth is configured.")

    def open_spotify(self):
        from apps.spotify.app import App as SpotifyApp
        self._spotify = SpotifyApp(); self._spotify.showFullScreen()

    def toggle_notifications(self):
        s = load_settings(); s["notifications_enabled"] = not s.get("notifications_enabled", True); save_settings(s)
        self.rows["In-App Notifications"].set_value("On" if s["notifications_enabled"] else "Off")

    def handle_back(self):
        self.close(); return True

    def handle_gamepad_action(self, action):
        if action in ("previous_section", "next_section") and self.cat_buttons:
            step = -1 if action == "previous_section" else 1
            index = (getattr(self, "category_index", 0) + step) % len(self.cat_buttons)
            self.show_category(index)
            self.cat_buttons[index].setFocus()
            return True
        # Returning None lets GamepadNavigation apply its standard fallback.
        return None

    def dialog_style(self):
        config = load_config()
        return app_stylesheet(config.get("ui_theme", "modern"), config.get("accent_color"))

    def apply_style(self):
        self.setAttribute(Qt.WA_StyledBackground, True)
        theme = load_config().get("ui_theme", "modern")
        config = load_config()
        t = get_theme(theme, config.get("accent_color"))
        self.setStyleSheet(app_stylesheet(theme, config.get("accent_color")) + f"""
            QLabel#appTitle {{ font-size: 42px; font-weight: 700; }}
            QLabel#pageTitle {{ font-size: 28px; font-weight: 700; padding-bottom: 8px; }}
            QFrame#settingsSidebar {{ background: {t['panel']}; border: 1px solid {t['border']}; border-radius: 18px; }}
            QStackedWidget#settingsContent {{ background: {t['panel_strong']}; border: 1px solid {t['border']}; border-radius: 18px; }}
            QPushButton#categoryButton {{ color: {t['muted']}; background: transparent; border: 1px solid transparent; border-radius: 10px; text-align: left; padding: 0 14px; }}
            QPushButton#categoryButton[active=\"true\"] {{ color: {t['text']}; background: {t['tile_focus']}; border-color: {t['focus']}; }}
            QPushButton#settingsRow {{ text-align: left; padding: 0; border-radius: 16px; border: 2px solid transparent; }}
            QPushButton#settingsRow:focus {{ background: {t['tile_focus']}; border: 3px solid {t['focus']}; }}
            QLabel#settingTitle {{ color: {t['text']}; font-size: 22px; font-weight: 700; background: transparent; }}
            QLabel#settingValue {{ color: {t['muted']}; font-size: 18px; background: transparent; }}
            QLabel#settingChevron {{ color: {t['accent']}; font-size: 30px; background: transparent; }}
            QScrollArea#settingsPageScroll {{ background: transparent; border: none; }}
            QPushButton#secondaryButton {{ color: {t['muted']}; background: {t['tile']}; border: 2px solid {t['border']}; }}
            QPushButton#secondaryButton:focus {{ color: {t['text']}; background: {t['tile_focus']}; border: 3px solid {t['focus']}; }}
        """)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = App(); window.show(); sys.exit(app.exec())
