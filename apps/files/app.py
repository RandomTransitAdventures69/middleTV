import fnmatch
import mimetypes
import os
import platform
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QDir, QEvent, QProcess, QTimer, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFileSystemModel, QInputDialog, QLineEdit,
    QMessageBox, QPushButton, QStackedWidget, QVBoxLayout, QHBoxLayout,
)

from apps.base_app import BaseApp
from apps.files.ui import (
    ActionPage, BrowsePage, DetailPanel, DrivesPage, FileItem, PlaybackPage,
    SharesPage, Sidebar, file_glyph,
)
from core.config import load_config, save_config
from core.media import VLCPlayer, is_media_source, probe_media_output
from core.network_shares import NetworkShareError, parse_smb_share
from core.storage import removable_volumes, unmount_command


START_PATH = Path.home()


class App(BaseApp):
    """TV-first Files shell; filesystem, VLC and share flows stay here."""

    def __init__(self, wallpaper_callback=None):
        super().__init__("Files - MiddleTV")
        self.setObjectName("filesApp")
        self.wallpaper_callback = wallpaper_callback
        self.current_path = START_PATH
        self.player = VLCPlayer()
        self.unmount_process = QProcess(self)
        self.unmount_process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.unmount_process.finished.connect(self._unmount_finished)
        self.unmount_process.errorOccurred.connect(self._unmount_error)
        self._unmount_path = ""
        self.share_process = QProcess(self)
        self.share_process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.share_process.finished.connect(self._share_mount_finished)
        self.share_process.errorOccurred.connect(self._share_mount_error)
        self.pending_share = None
        self._share_locate_generation = 0
        self._share_locate_timer = None
        self.volumes = []
        self._probe_path = ""
        self._pending_probe = ""
        self.probe_process = QProcess(self)
        self.probe_process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.probe_process.finished.connect(self._media_probe_finished)
        self.probe_process.errorOccurred.connect(self._media_probe_error)
        self.model = QFileSystemModel(self)
        self.model.setFilter(QDir.Filter.AllEntries | QDir.Filter.NoDotAndDotDot)
        self.model.setRootPath(str(self.current_path))
        self.model.sort(0, Qt.SortOrder.AscendingOrder)
        self._selected_path = None
        self._current_page = None
        self._build()
        self.apply_theme()
        self._apply_app_style()
        self.refresh()
        self._show_page("browse", push=False)
        self.volume_refresh_timer = QTimer(self)
        self.volume_refresh_timer.timeout.connect(self.refresh_volumes)
        self.volume_refresh_timer.start(15000)

    # ---- Construction -----------------------------------------------------
    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.sidebar = Sidebar()
        self.sidebar.setMinimumWidth(240)
        self.sidebar.setMaximumWidth(300)

        self.browse_page = BrowsePage()
        self.actions_page = ActionPage("FILE ACTIONS", [
            ("up", "Up one folder"), ("home", "Home"),
            ("open", "Open selected"), ("refresh", "Refresh"),
            ("search", "Search"), ("clear_search", "Clear search"),
            ("details", "Show details"), ("copy", "Copy"),
            ("move", "Move"), ("rename", "Rename"),
            ("delete", "Delete"), ("browse", "Browse folder"),
        ])
        self.drives_page = DrivesPage()
        self.playback_page = PlaybackPage()
        self.shares_page = SharesPage()

        self.stack = QStackedWidget()
        self.pages = {
            "browse": self.browse_page,
            "actions": self.actions_page,
            "drives": self.drives_page,
            "playback": self.playback_page,
            "shares": self.shares_page,
        }
        for page in self.pages.values():
            self.stack.addWidget(page)

        content = QHBoxLayout()
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(0)
        content.addWidget(self.sidebar)
        content.addWidget(self.stack, 1)
        outer.addLayout(content)

        # Compatibility handles for integrations that still refer to the
        # original widget names. They now point at the TV equivalents.
        self.bar = self.browse_page.bar
        self.location = self.bar.location
        self.path_label = self.bar.path_label
        self.search = self.bar.search
        self.shelf = self.browse_page.shelf
        self.view = self.shelf
        self.detail = self.browse_page.detail
        self.detail_label = self.detail.detail_label
        self.drive_label = self.drives_page.drive_label
        self.volume_combo = self.drives_page.volume_combo
        self.eject_button = self.drives_page.eject_button

        self._connect_ui()
        self._install_button_filters()

    def _install_button_filters(self):
        buttons = list(self.sidebar.buttons.values())
        buttons += list(self.detail.actions.values())
        buttons += list(self.actions_page.buttons.values())
        buttons += [
            self.drives_page.eject_button, self.drives_page.refresh_button,
            self.drives_page.browse_button,
        ]
        buttons += list(self.playback_page.buttons.values())
        buttons += [
            self.shares_page.add_button, self.shares_page.connect_button,
            self.shares_page.remove_button, self.shares_page.back_button,
        ]
        buttons += self.drives_page.volume_buttons + self.shares_page.share_buttons
        for button in buttons:
            button.installEventFilter(self)

    def _apply_app_style(self):
        self.setStyleSheet(
            self.styleSheet() + """
            QWidget#filesApp { background: #07090D; }
            """
        )

    def _connect_ui(self):
        self.sidebar.navigate.connect(self._open_section)
        self.bar.location.returnPressed.connect(self.navigate_to_path)
        self.bar.go_button.clicked.connect(self.navigate_to_path)
        self.bar.up_button.clicked.connect(self.go_up)
        self.bar.home_button.clicked.connect(self.go_home)
        self.bar.browse_button.clicked.connect(self.browse_folder)
        self.bar.search.returnPressed.connect(self.apply_search)
        self.bar.search_button.clicked.connect(self.apply_search)
        self.bar.clear_button.clicked.connect(self.clear_search)
        self.bar.refresh_button.clicked.connect(self.refresh)

        self.shelf.activated.connect(self.open_card)
        self.shelf.navigation.connect(self._move_card)
        self.shelf.focused.connect(self._on_card_focused)
        self.shelf.back.connect(self.handle_back)

        for key, callback in (
            ("open", self.open_selected), ("play", self.play_selected),
            ("copy", self.copy_selected), ("move", self.move_selected),
            ("rename", self.rename_selected), ("delete", self.delete_selected),
            ("pause", self.pause_playback), ("stop", self.stop_playback),
        ):
            self.detail.actions[key].clicked.connect(callback)

        for key, callback in (
            ("up", self.go_up), ("home", self.go_home),
            ("open", self.open_selected), ("refresh", self.refresh),
            ("search", self._focus_search), ("clear_search", self.clear_search),
            ("details", self._show_details_page), ("copy", self.copy_selected),
            ("move", self.move_selected), ("rename", self.rename_selected),
            ("delete", self.delete_selected), ("browse", self.browse_folder),
        ):
            self.actions_page.buttons[key].clicked.connect(callback)

        self.volume_combo.currentIndexChanged.connect(self._select_volume)
        self.eject_button.clicked.connect(self.unmount_selected)
        self.drives_page.refresh_button.clicked.connect(self.refresh_volumes)
        self.drives_page.browse_button.clicked.connect(self._show_browse_page)
        for button, volume in zip(self.drives_page.volume_buttons, self.volumes):
            button.clicked.connect(
                lambda checked=False, path=volume.path: self.set_directory(path)
            )

        self.playback_page.buttons["play"].clicked.connect(self.play_selected)
        self.playback_page.buttons["pause"].clicked.connect(self.pause_playback)
        self.playback_page.buttons["stop"].clicked.connect(self.stop_playback)
        self.playback_page.buttons["stream"].clicked.connect(self.open_stream)

        self.shares_page.add_button.clicked.connect(self.add_share)
        self.shares_page.connect_button.clicked.connect(
            lambda: self._connect_network_share(self.shares_page.current_url())
        )
        self.shares_page.remove_button.clicked.connect(self.remove_share)
        self.shares_page.back_button.clicked.connect(self._show_browse_page)

    def _show_page(self, name, push=True):
        page = self.pages.get(name)
        if page is None:
            return
        self._current_page = name
        self.stack.setCurrentWidget(page)
        self.sidebar.set_active(name)
        self._focus_current_page()
        QTimer.singleShot(0, self._focus_current_page)

    def _open_section(self, section):
        if section == "browse":
            self._show_page(section)
        elif section == "drives":
            self.refresh_volumes()
            self._show_page(section)
        elif section == "shares":
            self.manage_network_shares()
        else:
            self._show_page(section)

    # ---- TV navigation ----------------------------------------------------
    def _page_rows(self, page=None):
        page = page or self.stack.currentWidget()
        rows = getattr(page, "focus_rows", None)
        if callable(rows):
            return [row for row in rows() if row]
        widgets = getattr(page, "focus_widgets", None)
        if callable(widgets):
            row = [widget for widget in widgets() if widget.isVisible()]
            return [row] if row else []
        return []

    def _focus_group(self, group_index, item_index):
        rows = self._page_rows()
        if not rows:
            return False
        group_index = max(0, min(group_index, len(rows) - 1))
        group = rows[group_index]
        if not group:
            return False
        item_index = max(0, min(item_index, len(group) - 1))
        if group is self.shelf.cards:
            self.shelf.focus_card(item_index)
            return True
        widget = group[item_index]
        if widget.isVisible():
            widget.setFocus()
            return True
        return False

    def _focus_current_page(self):
        if not self.isVisible():
            return False
        return self._focus_group(0, 0)

    def _focus_location(self):
        focus = QApplication.focusWidget()
        if focus is None:
            return None, 0
        for group_index, group in enumerate(self._page_rows()):
            for item_index, widget in enumerate(group):
                if widget is focus or widget.isAncestorOf(focus):
                    return group_index, item_index
        return None, 0

    def _sidebar_focused(self):
        focus = QApplication.focusWidget()
        return any(
            button is focus or button.isAncestorOf(focus)
            for button in self.sidebar.buttons.values()
        )

    def _move_sidebar(self, key):
        order = self.sidebar.order()
        if not order:
            return False
        focus = QApplication.focusWidget()
        current = 0
        for index, name in enumerate(order):
            button = self.sidebar.buttons[name]
            if button is focus or button.isAncestorOf(focus):
                current = index
                break
        step = -1 if key in (Qt.Key.Key_Left, Qt.Key.Key_Up) else 1
        self.sidebar.buttons[order[(current + step) % len(order)]].setFocus()
        return True

    def _move_card(self, key, _card=None):
        """Navigation emitted by file cards (scroll areas eat arrow keys)."""
        if self._sidebar_focused():
            return self._move_sidebar(key)
        return self._move_focus(key)

    def _move_focus(self, key):
        if self._sidebar_focused():
            if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
                if key == Qt.Key.Key_Right:
                    self._focus_current_page()
                return True
            return self._move_sidebar(key)
        rows = self._page_rows()
        if not rows:
            return False
        group_index, item_index = self._focus_location()
        if group_index is None:
            return self._focus_group(0, 0)
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            group = rows[group_index]
            if not group:
                return False
            step = -1 if key == Qt.Key.Key_Left else 1
            return self._focus_group(group_index, (item_index + step) % len(group))
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            step = -1 if key == Qt.Key.Key_Up else 1
            target = group_index + step
            if target < 0 or target >= len(rows):
                return False
            return self._focus_group(target, min(item_index, len(rows[target]) - 1))
        return False

    def _focus_search(self):
        self._show_page("browse")
        self.search.setFocus()

    def _show_browse_page(self):
        self._show_page("browse")

    def _show_details_page(self):
        self._show_page("actions")
        self.actions_page.status.setText(self.detail_label.text())

    def eventFilter(self, obj, event):
        # QPushButton consumes arrow keys before a parent widget sees them.
        # Filtering every remote-facing button keeps D-pad navigation reliable.
        if isinstance(obj, QPushButton) and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
                if self._move_focus(key):
                    event.accept()
                    return True
            elif key == Qt.Key.Key_Backspace:
                if self.handle_back():
                    event.accept()
                    return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event):
        key = event.key()
        focus = QApplication.focusWidget()
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
            if isinstance(focus, QLineEdit):
                super().keyPressEvent(event)
                return
            if self._move_focus(key):
                event.accept()
                return
        elif key == Qt.Key.Key_Backspace and not isinstance(focus, QLineEdit):
            if self.handle_back():
                event.accept()
                return
        super().keyPressEvent(event)

    def handle_gamepad_action(self, action):
        if action in ("previous_section", "next_section"):
            key = Qt.Key.Key_Up if action == "previous_section" else Qt.Key.Key_Down
            if self._move_focus(key):
                return True
        # None lets GamepadNavigation apply its standard key fallback.
        return None

    # ---- Directory browsing -----------------------------------------------
    def _file_item_from_path(self, path):
        """Build a card from a real path (name, size, type and date included)."""
        path = Path(path)
        name = path.name or str(path)
        is_dir = path.is_dir()
        if is_dir:
            file_type = "Folder"
        else:
            file_type = mimetypes.guess_type(name)[0] or (
                path.suffix.lower().lstrip(".").upper() or "File"
            )
        try:
            stat = path.stat()
            size = max(0, int(stat.st_size))
            modified = datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M")
        except OSError:
            # Never invent a size or date for an entry that cannot be read.
            size = 0
            modified = ""
        return FileItem(
            path=str(path), name=name, is_dir=is_dir, size=size,
            modified=modified, file_type=file_type,
            glyph=file_glyph(name, is_dir),
        )

    def _file_item(self, index):
        if not index.isValid():
            return None
        path_text = self.model.filePath(index)
        if not path_text:
            return None
        return self._file_item_from_path(path_text)

    def _populate_cards(self, focus_first=False):
        keep_path = str(self._selected_path) if self._selected_path is not None else None
        patterns = list(self.model.nameFilters())
        items = []
        try:
            entries = sorted(
                self.current_path.iterdir(),
                key=lambda path: path.name.lower(),
            )
        except OSError as error:
            self.shelf.set_items([])
            self.shelf.set_message(f"Could not read folder: {error}")
            return
        for path in entries:
            if patterns and not any(fnmatch.fnmatch(path.name, pattern) for pattern in patterns):
                continue
            item = self._file_item_from_path(path)
            if item is not None:
                items.append(item)
        self.shelf.set_items(items)
        self.shelf.set_message(f"{len(items)} item(s)")
        if focus_first and items:
            self.shelf.focus_card(0)
        elif keep_path:
            for index, card in enumerate(self.shelf.cards):
                if card.item.path == keep_path:
                    self.shelf.focus_card(index)
                    break

    def set_directory(self, path):
        candidate = Path(path).expanduser()
        if not candidate.exists() or not candidate.is_dir():
            QMessageBox.warning(self, "Files", f"Folder is unavailable or inaccessible:\n{candidate}")
            return
        self.current_path = candidate.resolve()
        self.model.setRootPath(str(self.current_path))
        self.location.setText(str(self.current_path))
        self.path_label.setText(str(self.current_path))
        self.sidebar.set_status(str(self.current_path))
        self._selected_path = None
        self._populate_cards(focus_first=True)
        self.show_drive_details()

    def navigate_to_path(self):
        self.set_directory(self.location.text())

    def browse_folder(self):
        path = QFileDialog.getExistingDirectory(self, "Open folder", str(self.current_path))
        if path:
            self.set_directory(path)

    def open_item(self, index):
        if not index.isValid():
            return
        path = Path(self.model.filePath(index))
        if path.is_dir():
            self.set_directory(path)
        else:
            self.open_file(path)

    def open_card(self, item):
        path = Path(item.path)
        if path.is_dir():
            self.set_directory(path)
        else:
            self.open_file(path)

    def _on_card_focused(self, item):
        self._selected_path = Path(item.path)
        self.show_details(item)

    def selected_path(self):
        if self._selected_path is not None:
            return self._selected_path
        item = self.shelf.current_item()
        if item is None:
            return None
        self._selected_path = Path(item.path)
        return self._selected_path

    def go_up(self):
        parent = self.current_path.parent
        if parent != self.current_path:
            self.set_directory(parent)

    def go_home(self):
        self.set_directory(Path.home())

    # ---- Search and details -----------------------------------------------
    def apply_search(self):
        query = self.search.text().strip()
        if query:
            self.model.setNameFilters([f"*{query}*"])
            self.model.setNameFilterDisables(False)
        else:
            self.clear_search()
        self._populate_cards(focus_first=True)

    def clear_search(self):
        self.search.clear()
        self.model.setNameFilters([])
        self._populate_cards(focus_first=True)

    def show_details(self, current, _previous=None):
        item = current if isinstance(current, FileItem) else self._file_item(current)
        if item is None:
            return
        self._selected_path = Path(item.path)
        self._show_item_details(item)

    def _show_item_details(self, item):
        path = Path(item.path)
        try:
            self._pending_probe = ""
            stat = path.stat()
            if path.is_dir():
                details = f"Folder · modified {datetime.fromtimestamp(stat.st_mtime).strftime('%Y-%m-%d %H:%M')}"
            else:
                file_type = mimetypes.guess_type(path.name)[0] or path.suffix.lower().lstrip(".").upper() or "Unknown file"
                details = f"{file_type} · {stat.st_size:,} bytes · modified {datetime.fromtimestamp(stat.st_mtime).strftime('%Y-%m-%d %H:%M')}"
                if is_media_source(path):
                    self._pending_probe = str(path)
                    self._start_media_probe()
            self.detail.set_item(item, f"{path.name or str(path)} — {details}")
        except OSError as error:
            self.detail.set_item(item, f"Could not read file details: {error}")

    def _start_media_probe(self):
        if not self._pending_probe or self.probe_process.state() != QProcess.ProcessState.NotRunning:
            return
        executable = shutil.which("ffprobe")
        if not executable:
            self._pending_probe = ""
            return
        self._probe_path = self._pending_probe
        self._pending_probe = ""
        self.probe_process.start(executable, [
            "-v", "error", "-show_format", "-show_streams", "-of", "json", self._probe_path,
        ])

    def _media_probe_finished(self, _code, _status):
        details = probe_media_output(bytes(self.probe_process.readAllStandardOutput()).decode("utf-8", errors="replace"))
        if details and self.selected_path() == Path(self._probe_path):
            self.detail_label.setText(self.detail_label.text() + " · " + details)
        self._probe_path = ""
        self._start_media_probe()

    def _media_probe_error(self, _error):
        self._probe_path = ""
        self._pending_probe = ""

    # ---- Network shares ----------------------------------------------------
    def manage_network_shares(self):
        self.refresh_shares()
        self._show_page("shares")

    def refresh_shares(self):
        entries = load_config().get("network_shares", [])
        if not isinstance(entries, list):
            entries = []
        entries = [
            entry for entry in entries
            if isinstance(entry, dict) and isinstance(entry.get("url"), str)
        ]
        self.shares_page.set_shares(entries)
        for button in self.shares_page.share_buttons:
            button.installEventFilter(self)
        for button, entry in zip(self.shares_page.share_buttons, entries):
            button.clicked.connect(
                lambda checked=False, url=entry["url"]: self._select_share(url)
            )

    def _select_share(self, url):
        self.shares_page.selected_url = url
        self.shares_page.status.setText(url)

    def add_share(self):
        address, ok = QInputDialog.getText(
            self, "Add SMB share", "Address (smb://server/share):"
        )
        if not ok:
            return
        try:
            share = parse_smb_share(address)
        except NetworkShareError as error:
            QMessageBox.warning(self, "Invalid SMB share", str(error))
            return
        config = load_config()
        entries = config.get("network_shares", [])
        if not isinstance(entries, list):
            entries = []
        if any(isinstance(item, dict) and item.get("url") == share.url for item in entries):
            QMessageBox.information(self, "SMB Network Shares", "This share is already saved.")
            return
        entries.append({"name": share.share, "url": share.url})
        config["network_shares"] = entries
        try:
            save_config(config)
        except OSError as error:
            QMessageBox.warning(self, "SMB Network Shares", f"Could not save this share:\n\n{error}")
            return
        self.refresh_shares()

    def remove_share(self):
        url = self.shares_page.current_url()
        if not url:
            return
        config = load_config()
        config["network_shares"] = [
            entry for entry in config.get("network_shares", [])
            if not isinstance(entry, dict) or entry.get("url") != url
        ]
        try:
            save_config(config)
        except OSError as error:
            QMessageBox.warning(self, "SMB Network Shares", f"Could not remove this share:\n\n{error}")
            return
        self.refresh_shares()

    def _connect_network_share(self, address):
        if not address:
            QMessageBox.information(self, "SMB Network Shares", "Save a network share first.")
            return
        try:
            self.pending_share = parse_smb_share(address)
        except NetworkShareError as error:
            QMessageBox.warning(self, "Invalid SMB share", str(error))
            return
        # Invalidate retries from any previous share search.
        self._share_locate_generation += 1
        if self._share_locate_timer is not None:
            self._share_locate_timer.stop()
            self._share_locate_timer = None
        system = platform.system()
        if system == "Windows":
            self.set_directory(self.pending_share.windows_path)
            return
        if system == "Linux":
            gio = shutil.which("gio")
            if gio:
                self.share_process.start(gio, ["mount", self.pending_share.url])
                return
        if not QDesktopServices.openUrl(QUrl(self.pending_share.url)):
            QMessageBox.warning(
                self, "SMB Network Shares",
                "The host could not open this SMB share. Install or configure its network-share handler.",
            )
            return
        self._locate_network_share(0, self._share_locate_generation)

    def _share_mount_finished(self, code, _status):
        if code:
            output = bytes(self.share_process.readAllStandardOutput()).decode("utf-8", errors="replace").strip()
            QMessageBox.warning(
                self, "SMB Network Shares",
                output or "The operating system could not mount this share. Check the address and credentials.",
            )
            return
        self._locate_network_share(0, self._share_locate_generation)

    def _share_mount_error(self, _error):
        QMessageBox.warning(
            self, "SMB Network Shares",
            "The host could not start its SMB mount helper. Check that the OS network-share tools are installed.",
        )

    def _locate_network_share(self, attempt, generation=None):
        if self.pending_share is None:
            return
        if generation is not None and generation != self._share_locate_generation:
            return
        system = platform.system()
        if system == "Windows":
            path = Path(self.pending_share.windows_path)
        elif system == "Darwin":
            path = Path("/Volumes") / self.pending_share.share.split("/")[0]
        else:
            path = Path(f"/run/user/{os.getuid()}/gvfs")
            if path.is_dir():
                match = next(
                    (
                        item for item in path.iterdir()
                        if item.name.lower().startswith(
                            f"smb-share:server={self.pending_share.host.lower()},share={self.pending_share.share.split('/')[0].lower()}"
                        )
                    ),
                    None,
                )
                if match is not None:
                    path = match
        if path.is_dir():
            self.set_directory(path)
            self.pending_share = None
            return
        if attempt < 5:
            self._share_locate_timer = QTimer(self)
            self._share_locate_timer.setSingleShot(True)
            self._share_locate_timer.timeout.connect(
                lambda: self._locate_network_share(attempt + 1, generation)
            )
            self._share_locate_timer.start(500)
            return
        QMessageBox.information(
            self, "SMB Network Shares",
            "The share was opened through the host OS, but its mounted folder was not found. "
            "Use the path field to browse the mounted share. MiddleTV does not store SMB passwords.",
        )
        self.pending_share = None

    # ---- Files and VLC playback -------------------------------------------
    def open_file(self, path):
        if is_media_source(path) and self.player.executable:
            self.play_source(path)
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            explanation = "VLC is not installed and the host could not open this file." if is_media_source(path) else "No application could open this file."
            QMessageBox.warning(self, "Files", f"{explanation}\n\n{path}")

    def open_selected(self):
        path = self.selected_path()
        if not path:
            return
        if path.is_dir():
            self.set_directory(path)
        else:
            self.open_file(path)

    def play_selected(self):
        path = self.selected_path()
        if path and not path.is_dir():
            self.play_source(path)
        elif not path:
            QMessageBox.information(self, "Files", "Select an audio, video, or M3U playlist first.")

    def open_stream(self):
        source, ok = QInputDialog.getText(self, "Play network stream", "Stream URL (HTTP, RTSP, RTMP, UDP):")
        if ok and source.strip():
            self.play_source(source.strip())

    def play_source(self, source):
        if not self.player.executable:
            QMessageBox.warning(self, "VLC playback", "VLC is not installed or was not found. Install VLC using the Application Store or open the file with a host application.")
            return
        try:
            self.player.play(source)
        except (OSError, RuntimeError, ValueError) as error:
            QMessageBox.warning(self, "VLC playback", str(error))
        else:
            self.detail_label.setText(f"Playing with VLC: {source}")

    def pause_playback(self):
        try:
            self.player.control("pause")
        except RuntimeError as error:
            QMessageBox.information(self, "VLC playback", str(error))

    def stop_playback(self):
        self.player.stop()

    # ---- File operations ---------------------------------------------------
    def _destination(self, source, action):
        destination = QFileDialog.getExistingDirectory(self, f"{action} to folder", str(self.current_path))
        if not destination:
            return None, None
        target = Path(destination) / source.name
        if target == source or (source.is_dir() and not source.is_symlink() and source in target.parents):
            QMessageBox.information(self, "Files", "Choose a destination outside the selected item.")
            return None, None
        if not target.exists():
            return target, None
        answer = QMessageBox.question(
            self, f"Replace {target.name}?",
            f"The destination already exists:\n{target}\n\nReplace it?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return None, None
        backup_dir = None
        try:
            backup_dir = Path(tempfile.mkdtemp(prefix=".middletv-replace-", dir=target.parent))
            target.rename(backup_dir / target.name)
        except OSError as error:
            if backup_dir is not None:
                shutil.rmtree(backup_dir, ignore_errors=True)
            QMessageBox.warning(self, "Files", f"Could not replace the destination:\n{error}")
            return None, None
        return target, backup_dir

    def _finish_replace(self, target, backup_dir, error=None):
        if backup_dir is None:
            return
        backup = backup_dir / target.name
        if error is None:
            shutil.rmtree(backup_dir, ignore_errors=True)
            return
        try:
            if target.exists() or target.is_symlink():
                if target.is_dir() and not target.is_symlink():
                    shutil.rmtree(target)
                else:
                    target.unlink()
            backup.rename(target)
        except OSError:
            QMessageBox.warning(
                self, "Files",
                f"Could not restore the previous {target.name} from {backup_dir}.",
            )
        else:
            shutil.rmtree(backup_dir, ignore_errors=True)

    def copy_selected(self):
        source = self.selected_path()
        if not source:
            return
        target, backup_dir = self._destination(source, "Copy")
        if target is None:
            return
        error = None
        try:
            if source.is_dir() and not source.is_symlink():
                shutil.copytree(source, target)
            else:
                shutil.copy2(source, target)
        except OSError as caught:
            error = caught
            QMessageBox.warning(self, "Copy file", f"Could not copy {source}:\n\n{caught}")
        self._finish_replace(target, backup_dir, error)
        self.refresh()

    def move_selected(self):
        source = self.selected_path()
        if not source:
            return
        target, backup_dir = self._destination(source, "Move")
        if target is None:
            return
        error = None
        try:
            shutil.move(str(source), str(target))
        except OSError as caught:
            error = caught
            QMessageBox.warning(self, "Move file", f"Could not move {source}:\n\n{caught}")
        self._finish_replace(target, backup_dir, error)
        self.refresh()

    def rename_selected(self):
        source = self.selected_path()
        if not source:
            return
        name, ok = QInputDialog.getText(self, "Rename", "New name:", text=source.name)
        if not ok or not name.strip():
            return
        try:
            target = source.with_name(name.strip())
        except ValueError as error:
            QMessageBox.warning(self, "Rename", f"Invalid file name:\n\n{error}")
            return
        if target.exists():
            QMessageBox.warning(self, "Rename", f"A file or folder named {target.name} already exists.")
            return
        try:
            source.rename(target)
        except OSError as error:
            QMessageBox.warning(self, "Rename", f"Could not rename {source}:\n\n{error}")
        self.refresh()

    def delete_selected(self):
        source = self.selected_path()
        if not source:
            return
        if QMessageBox.question(
            self, "Delete", f"Move this item to permanent deletion?\n\n{source}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            if source.is_dir() and not source.is_symlink():
                shutil.rmtree(source)
            else:
                source.unlink()
        except OSError as error:
            QMessageBox.warning(self, "Delete", f"Could not delete {source}:\n\n{error}")
        self.refresh()

    # ---- Removable storage -------------------------------------------------
    def refresh_volumes(self):
        previous = self.volumes
        volumes = removable_volumes()
        disconnected = next(
            (
                volume for volume in previous
                if self.current_path.is_relative_to(Path(volume.path))
                and not any(Path(item.path) == Path(volume.path) for item in volumes)
            ),
            None,
        )
        self.volumes = volumes
        self.drives_page.set_volumes(volumes)
        for button, volume in zip(self.drives_page.volume_buttons, volumes):
            button.installEventFilter(self)
            button.clicked.connect(
                lambda checked=False, path=volume.path: self.set_directory(path)
            )
        if disconnected:
            self.current_path = Path.home()
            self.model.setRootPath(str(self.current_path))
            self.location.setText(str(self.current_path))
            self.path_label.setText(str(self.current_path))
            self._populate_cards(focus_first=True)
            QMessageBox.warning(
                self, "Removable storage disconnected",
                f"The drive mounted at {disconnected.path} is no longer available.",
            )
        self.volume_combo.blockSignals(True)
        self.volume_combo.clear()
        self.volume_combo.addItem("USB storage…", "")
        for volume in self.volumes:
            free = f"{volume.bytes_available // (1024 ** 3)} GiB free" if volume.bytes_available >= 0 else "space unavailable"
            self.volume_combo.addItem(
                f"{volume.name} · {volume.filesystem or 'unknown filesystem'} · {free}",
                volume.path,
            )
        current_volume = next(
            (volume for volume in self.volumes if self.current_path == Path(volume.path) or self.current_path.is_relative_to(Path(volume.path))),
            None,
        )
        if current_volume:
            self.volume_combo.setCurrentIndex(self.volume_combo.findData(current_volume.path))
        else:
            self.volume_combo.setCurrentIndex(0)
        self.volume_combo.blockSignals(False)
        if not self.volumes:
            self.drive_label.setText("No mounted USB storage detected")
            self.eject_button.setEnabled(False)
            self.eject_button.setProperty("volumePath", "")
            return
        volume = self.volumes[self.volume_combo.currentIndex() - 1] if self.volume_combo.currentIndex() > 0 else None
        if volume:
            self.drive_label.setText(f"Mounted at {volume.path}")
            self.eject_button.setEnabled(unmount_command(volume.path) is not None)
            self.eject_button.setProperty("volumePath", volume.path)
        else:
            self.drive_label.setText(f"{len(self.volumes)} USB drive(s) mounted")
            self.eject_button.setEnabled(False)
            self.eject_button.setProperty("volumePath", "")

    def _select_volume(self, index):
        if index <= 0:
            return
        path = self.volume_combo.itemData(index)
        if path:
            self.set_directory(path)

    def show_drive_details(self):
        self.refresh_volumes()

    def unmount_selected(self):
        path = self.eject_button.property("volumePath")
        if not path:
            QMessageBox.information(self, "Removable storage", "Select a mounted removable drive to unmount.")
            return
        if QMessageBox.question(
            self, "Unmount drive", f"Unmount {path}? Files in use may prevent this operation.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        command = unmount_command(path)
        if not command:
            QMessageBox.information(self, "Removable storage", "Unmounting is not supported on this platform or requires unavailable system tools.")
            return
        self._unmount_path = path
        self.unmount_process.start(command[0], command[1:])

    def _unmount_error(self, _error):
        QMessageBox.warning(
            self, "Unmount drive",
            f"Could not start the unmount command: {self.unmount_process.errorString()}",
        )
        self.refresh_volumes()

    def _unmount_finished(self, code, _status):
        output = bytes(self.unmount_process.readAllStandardOutput()).decode("utf-8", errors="replace").strip()
        if code:
            QMessageBox.warning(self, "Unmount drive", output or "The operating system could not unmount the drive.")
        else:
            unmounted = Path(self._unmount_path)
            if self.current_path == unmounted or unmounted in self.current_path.parents:
                self.set_directory(Path.home())
            QMessageBox.information(self, "Unmount drive", output or "Drive unmounted.")
        self._unmount_path = ""
        self.refresh_volumes()

    def refresh(self):
        self.model.setRootPath(str(self.current_path))
        self.path_label.setText(str(self.current_path))
        self.sidebar.set_status(str(self.current_path))
        self._populate_cards()
        self.refresh_volumes()
        selected = self.selected_path()
        if selected is not None:
            item = self._file_item(self.model.index(str(selected)))
            self.show_details(item or self._file_item_from_path(selected))

    def handle_back(self):
        if self.stack.currentWidget() is not self.browse_page:
            self._show_browse_page()
            return True
        if self.current_path != Path.home():
            self.go_up()
            return True
        self.close()
        return True

    def closeEvent(self, event):
        self.player.stop()
        if self.probe_process.state() != QProcess.ProcessState.NotRunning:
            self.probe_process.kill()
        self.pending_share = None
        self._share_locate_generation += 1
        if self._share_locate_timer is not None:
            self._share_locate_timer.stop()
            self._share_locate_timer = None
        super().closeEvent(event)
