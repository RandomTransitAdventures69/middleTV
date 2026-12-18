import fnmatch
import os
import platform
import shutil
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QDir, QEvent, QProcess, QTimer, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFileSystemModel, QInputDialog, QLineEdit,
    QMessageBox, QPushButton, QStackedWidget, QVBoxLayout, QHBoxLayout,
)

from apps.base_app import BaseApp
from apps.files.operations import (
    DEFAULT_PAGE_SIZE, FileOperationError, PathError, TransferCancelled,
    copy_entry, delete_entry, discard_backup, entry_info,
    format_listing_summary, list_directory, move_entry, rename_entry,
    restore_backup, safe_open_path, validate_path,
)
from apps.files.ui import (
    ActionPage, BrowsePage, DetailPanel, DrivesPage, FileItem, PlaybackPage,
    SharesPage, Sidebar, file_glyph,
)
from core.config import load_config, save_config
from core.media import VLCPlayer, is_media_source, probe_media_output
from core.network_shares import NetworkShareError, parse_network_share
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
        self._mount_watchdog = QTimer(self)
        self._mount_watchdog.setSingleShot(True)
        self._mount_watchdog.timeout.connect(self._share_mount_timeout)
        self._network_path = None
        self._network_disconnect_notified = False
        self.volumes = []
        self._sort_by = "name"
        self._sort_descending = False
        self._show_hidden = False
        self._search_pattern = None
        self._listing_offset = 0
        self._listing_total = 0
        self._listing_limit = DEFAULT_PAGE_SIZE
        self._cancel_operation = False
        self._last_progress_update = 0.0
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
        self.apply_theme()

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

        self.bar.sort_combo.currentIndexChanged.connect(self._change_sort)
        self.bar.desc_button.clicked.connect(self._toggle_sort_direction)
        self.bar.hidden_button.clicked.connect(self._toggle_hidden)
        self.bar.more_button.clicked.connect(self._load_more)
        self.bar.cancel_button.clicked.connect(self._cancel_current_operation)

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
    def _item_from_info(self, info):
        """Translate safe metadata into a TV card without inventing values."""
        file_type = f"Shortcut · {info.file_type}" if info.is_symlink else info.file_type
        return FileItem(
            path=info.path, name=info.name, is_dir=info.is_dir, size=info.size,
            modified=info.modified, file_type=file_type,
            glyph=file_glyph(info.name, info.is_dir), is_symlink=info.is_symlink,
        )

    def _file_item_from_path(self, path):
        """Build a card from a real path; metadata never follows a symlink."""
        try:
            return self._item_from_info(entry_info(path))
        except OSError:
            candidate = Path(path)
            return FileItem(
                path=str(candidate), name=candidate.name or str(candidate),
                is_dir=False, glyph="◇",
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
        try:
            listing = list_directory(
                self.current_path,
                show_hidden=self._show_hidden,
                pattern=self._search_pattern,
                sort_by=self._sort_by,
                descending=self._sort_descending,
                offset=self._listing_offset,
                limit=self._listing_limit,
            )
        except (PathError, OSError, ValueError) as error:
            self.shelf.set_items([])
            self.shelf.set_message(f"Could not read folder: {error}")
            self.bar.more_button.setEnabled(False)
            return
        self._listing_total = listing.total
        items = [self._item_from_info(info) for info in listing.entries]
        self.shelf.set_items(items)
        self.shelf.set_message(format_listing_summary(listing))
        self.bar.more_button.setEnabled(listing.has_more)
        if focus_first and items:
            self.shelf.focus_card(0)
        elif keep_path:
            for index, card in enumerate(self.shelf.cards):
                if card.item.path == keep_path:
                    self.shelf.focus_card(index)
                    break

    # ---- Listing controls --------------------------------------------------
    def _change_sort(self, index):
        keys = ("name", "size", "modified", "type")
        self._sort_by = keys[max(0, min(index, len(keys) - 1))]
        self._listing_offset = 0
        self._populate_cards(focus_first=True)

    def _toggle_sort_direction(self):
        self._sort_descending = not self._sort_descending
        self.bar.desc_button.setText("Asc ▲" if self._sort_descending else "Desc ▼")
        self._listing_offset = 0
        self._populate_cards(focus_first=True)

    def _toggle_hidden(self):
        self._show_hidden = not self._show_hidden
        self.bar.hidden_button.setText(
            f"Hidden: {'on' if self._show_hidden else 'off'}"
        )
        self._listing_offset = 0
        self._populate_cards(focus_first=True)

    def _load_more(self):
        self._listing_offset += self._listing_limit
        self._populate_cards()

    def set_directory(self, path):
        try:
            candidate = validate_path(path)
        except (PathError, OSError) as error:
            QMessageBox.warning(self, "Files", f"Invalid folder path:\n\n{error}")
            return
        if not candidate.is_dir():
            QMessageBox.warning(self, "Files", f"Folder is unavailable or inaccessible:\n{candidate}")
            return
        self.current_path = candidate
        self.model.setRootPath(str(self.current_path))
        self.location.setText(str(self.current_path))
        self.path_label.setText(str(self.current_path))
        self.sidebar.set_status(str(self.current_path))
        self._selected_path = None
        self._listing_offset = 0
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
            self._search_pattern = f"*{query}*"
            self.model.setNameFilters([self._search_pattern])
            self.model.setNameFilterDisables(False)
        else:
            self.clear_search()
            return
        self._listing_offset = 0
        self._populate_cards(focus_first=True)

    def clear_search(self):
        self.search.clear()
        self._search_pattern = None
        self.model.setNameFilters([])
        self._listing_offset = 0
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
            info = entry_info(path)
            modified = f" · modified {info.modified}" if info.modified else ""
            if info.is_dir:
                details = f"{info.kind}{modified}"
            else:
                details = f"{info.file_type} · {info.size:,} bytes{modified}"
                if not info.is_symlink and is_media_source(path):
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
            self, "Add network share",
            "Address (smb://server/share or nfs://server/export):",
        )
        if not ok:
            return
        try:
            share = parse_network_share(address)
        except NetworkShareError as error:
            QMessageBox.warning(self, "Invalid network share", str(error))
            return
        try:
            config = load_config()
        except OSError as error:
            QMessageBox.warning(self, "Network Shares", f"Could not read saved shares:\n\n{error}")
            return
        entries = config.get("network_shares", [])
        if not isinstance(entries, list):
            entries = []
        if any(isinstance(item, dict) and item.get("url") == share.url for item in entries):
            QMessageBox.information(self, "Network Shares", "This share is already saved.")
            return
        entries.append({"name": share.share, "url": share.url})
        config["network_shares"] = entries
        try:
            save_config(config)
        except OSError as error:
            QMessageBox.warning(self, "Network Shares", f"Could not save this share:\n\n{error}")
            return
        self.refresh_shares()
        self.shares_page.status.setText(f"Saved {share.scheme.upper()} share: {share.url}")

    def remove_share(self):
        url = self.shares_page.current_url()
        if not url:
            return
        try:
            config = load_config()
        except OSError as error:
            QMessageBox.warning(self, "Network Shares", f"Could not read saved shares:\n\n{error}")
            return
        config["network_shares"] = [
            entry for entry in config.get("network_shares", [])
            if not isinstance(entry, dict) or entry.get("url") != url
        ]
        try:
            save_config(config)
        except OSError as error:
            QMessageBox.warning(self, "Network Shares", f"Could not remove this share:\n\n{error}")
            return
        self.refresh_shares()

    def _connect_network_share(self, address):
        if not address:
            QMessageBox.information(self, "Network Shares", "Save a network share first.")
            return
        try:
            self.pending_share = parse_network_share(address)
        except NetworkShareError as error:
            QMessageBox.warning(self, "Invalid network share", str(error))
            return
        # Invalidate retries and watchdogs from any previous share attempt.
        self._share_locate_generation += 1
        if self._share_locate_timer is not None:
            self._share_locate_timer.stop()
            self._share_locate_timer = None
        self._mount_watchdog.stop()
        system = platform.system()
        if system == "Windows":
            self._locate_network_share(0, self._share_locate_generation)
            return
        if system == "Linux":
            gio = shutil.which("gio")
            if gio and self.pending_share.scheme == "smb":
                self.share_process.start(gio, ["mount", self.pending_share.url])
                self._mount_watchdog.start(15000)
                return
        if not QDesktopServices.openUrl(QUrl(self.pending_share.url)):
            QMessageBox.warning(
                self, "Network Shares",
                "The host could not open this share. Install or configure its network-share "
                "handler, or mount the share in the OS and enter its folder in the path field.",
            )
            self.pending_share = None
            return
        self._locate_network_share(0, self._share_locate_generation)

    def _share_mount_finished(self, code, _status):
        self._mount_watchdog.stop()
        if code:
            output = bytes(self.share_process.readAllStandardOutput()).decode("utf-8", errors="replace").strip()
            QMessageBox.warning(
                self, "Network Shares",
                output or "The operating system could not mount this share. Check the address "
                "and the credentials saved by your operating system.",
            )
            self.pending_share = None
            return
        self._locate_network_share(0, self._share_locate_generation)

    def _share_mount_error(self, _error):
        self._mount_watchdog.stop()
        QMessageBox.warning(
            self, "Network Shares",
            "The host could not start its network mount helper. Check that the OS mount tools are installed.",
        )
        self.pending_share = None

    def _share_mount_timeout(self):
        self._mount_watchdog.stop()
        if self.pending_share is None:
            return
        if self.share_process.state() != QProcess.ProcessState.NotRunning:
            self.share_process.kill()
        QMessageBox.warning(
            self, "Network Shares",
            "The mount helper did not respond in time. Check the network connection and try again.",
        )
        self.pending_share = None

    def _network_mount_candidates(self, share):
        """Return plausible mount folders for a validated share, in priority order."""
        system = platform.system()
        first = share.share.split("/")[0]
        candidates = []
        if system == "Windows":
            return [Path(share.windows_path)]
        if system == "Darwin":
            candidates.append(Path("/Volumes") / first)
            candidates.append(Path("/Volumes") / Path(share.share).name)
            candidates.append(Path("/net") / share.host / share.share)
        else:
            gvfs = Path(f"/run/user/{os.getuid()}/gvfs")
            if gvfs.is_dir():
                try:
                    for item in gvfs.iterdir():
                        name = item.name.lower()
                        if share.scheme == "smb":
                            prefix = f"smb-share:server={share.host.lower()},share={first.lower()}"
                            if name.startswith(prefix):
                                candidates.append(item)
                        elif name.startswith("nfs") and share.host.lower() in name:
                            candidates.append(item)
                except OSError:
                    pass
            candidates.append(Path("/net") / share.host / share.share)
            candidates.append(Path("/mnt") / first)
        return candidates

    def _locate_network_share(self, attempt, generation=None):
        if self.pending_share is None:
            return
        if generation is not None and generation != self._share_locate_generation:
            return
        share = self.pending_share
        for candidate in self._network_mount_candidates(share):
            try:
                is_ready = candidate.is_dir()
            except OSError:
                is_ready = False
            if is_ready:
                self._network_path = str(candidate)
                self._network_disconnect_notified = False
                self.set_directory(candidate)
                self.pending_share = None
                return
        if attempt < 10:
            self._share_locate_timer = QTimer(self)
            self._share_locate_timer.setSingleShot(True)
            self._share_locate_timer.timeout.connect(
                lambda: self._locate_network_share(attempt + 1, generation)
            )
            self._share_locate_timer.start(750)
            return
        QMessageBox.information(
            self, "Network Shares",
            f"The {share.scheme.upper()} share was opened through the host OS, but its mounted "
            "folder was not found. Mount it in the OS and use the path field to browse it. "
            "MiddleTV does not store network passwords.",
        )
        self.pending_share = None

    def _check_network_disconnect(self):
        path = self._network_path
        if not path:
            return
        mounted = Path(path)
        # The current path is resolved; compare resolved forms so macOS
        # /var vs /private/var does not hide a disconnected share.
        resolved_mount = mounted.resolve(strict=False)
        if (
            self.current_path != resolved_mount
            and resolved_mount not in self.current_path.parents
        ):
            return
        try:
            if mounted.is_dir():
                self._network_disconnect_notified = False
                return
        except OSError:
            pass
        self._network_path = None
        self.pending_share = None
        if self._network_disconnect_notified:
            return
        self._network_disconnect_notified = True
        self.current_path = Path.home()
        self.model.setRootPath(str(self.current_path))
        self.location.setText(str(self.current_path))
        self.path_label.setText(str(self.current_path))
        self._populate_cards(focus_first=True)
        QMessageBox.warning(
            self, "Network share disconnected",
            f"The network share at {path} is no longer available. Returned to your home folder.",
        )

    # ---- Files and VLC playback -------------------------------------------
    def open_file(self, path):
        try:
            candidate = safe_open_path(path)
        except (PathError, OSError) as error:
            QMessageBox.warning(self, "Files", f"Cannot open this file:\n\n{error}")
            return
        if is_media_source(candidate) and self.player.executable:
            self.play_source(candidate)
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(candidate))):
            explanation = (
                "VLC is not installed and the host could not open this file."
                if is_media_source(candidate) else "No application could open this file."
            )
            QMessageBox.warning(self, "Files", f"{explanation}\n\n{candidate}")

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
    def _choose_destination(self, source, action):
        """Ask for a folder and explicit permission to replace an existing item."""
        destination = QFileDialog.getExistingDirectory(
            self, f"{action} to folder", str(self.current_path)
        )
        if not destination:
            return None
        target = Path(destination) / source.name
        resolved_source = source.resolve(strict=False)
        if (
            target == source
            or target.resolve(strict=False) == resolved_source
            or (source.is_dir() and not source.is_symlink()
                and resolved_source in target.resolve(strict=False).parents)
        ):
            QMessageBox.information(self, "Files", "Choose a destination outside the selected item.")
            return None
        replace = False
        if os.path.lexists(target):
            answer = QMessageBox.question(
                self, f"Replace {target.name}?",
                f"The destination already exists:\n{target}\n\n"
                "Replace it? The previous item is restored if the operation fails.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return None
            replace = True
        return Path(destination), replace

    def _finish_replace(self, target, backup_dir, error=None):
        """Compatibility wrapper used by existing integrations and tests."""
        if backup_dir is None:
            return
        if error is None:
            discard_backup(backup_dir)
            return
        try:
            restore_backup(target, backup_dir)
        except OSError:
            QMessageBox.warning(
                self, "Files",
                f"Could not restore the previous {Path(target).name} from {backup_dir}.",
            )

    def _begin_operation(self, label):
        self._cancel_operation = False
        self._last_progress_update = 0.0
        self.bar.set_operation_active(True)
        self.shelf.set_message(label)
        self.actions_page.status.setText(label)

    def _end_operation(self):
        self._cancel_operation = False
        self.bar.set_operation_active(False)

    def _operation_progress(self, copied, total):
        now = time.monotonic()
        if now - self._last_progress_update < 0.15 and copied != total:
            return
        self._last_progress_update = now
        if total:
            percent = min(100, int(copied * 100 / total))
            message = f"Copying… {percent}% ({copied:,} / {total:,} bytes)"
        else:
            message = f"Copying… {copied:,} bytes"
        self.shelf.set_message(message)
        self.actions_page.status.setText(message)
        QApplication.processEvents()

    def _cancel_current_operation(self):
        if self.bar.cancel_button.isEnabled():
            self._cancel_operation = True
            self.shelf.set_message("Cancelling… the previous destination will be restored.")

    def _run_transfer(self, source, action, function):
        destination = self._choose_destination(source, action)
        if destination is None:
            return
        folder, replace = destination
        self._begin_operation(f"{action}ing {source.name}…")
        feedback = ""
        try:
            result = function(
                source, folder, replace=replace,
                progress=self._operation_progress,
                should_cancel=lambda: self._cancel_operation,
            )
        except TransferCancelled:
            feedback = f"{action} cancelled; the destination was left unchanged."
            QMessageBox.information(self, f"{action} cancelled", feedback)
        except (FileOperationError, OSError, ValueError) as error:
            feedback = f"{action} failed: {error}"
            QMessageBox.warning(self, f"{action} file", str(error))
        else:
            feedback = result.message
        finally:
            self._end_operation()
            self.refresh()
        # Refresh repopulates the shelf count; keep the operation outcome visible.
        self.shelf.set_message(feedback)
        self.actions_page.status.setText(feedback)

    def copy_selected(self):
        source = self.selected_path()
        if source:
            self._run_transfer(source, "Copy", copy_entry)

    def move_selected(self):
        source = self.selected_path()
        if source:
            self._run_transfer(source, "Move", move_entry)

    def rename_selected(self):
        source = self.selected_path()
        if not source:
            return
        name, ok = QInputDialog.getText(self, "Rename", "New name:", text=source.name)
        if not ok or not name.strip():
            return
        try:
            result = rename_entry(source, name)
        except (FileOperationError, OSError, ValueError) as error:
            QMessageBox.warning(self, "Rename", str(error))
            self.shelf.set_message(f"Rename failed: {error}")
            return
        self.shelf.set_message(result.message)
        self.actions_page.status.setText(result.message)
        self.refresh()

    def delete_selected(self):
        source = self.selected_path()
        if not source:
            return
        answer = QMessageBox.question(
            self, "Permanently delete",
            f"Permanently delete this item?\n\n{source}\n\nThis cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            result = delete_entry(source)
        except (FileOperationError, OSError, ValueError) as error:
            QMessageBox.warning(self, "Delete", str(error))
            self.shelf.set_message(f"Delete failed: {error}")
            return
        self.shelf.set_message(result.message)
        self.actions_page.status.setText(result.message)
        self._selected_path = None
        self.refresh()

    # ---- Removable storage -------------------------------------------------
    def refresh_volumes(self):
        self._check_network_disconnect()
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
        self._mount_watchdog.stop()
        if self.share_process.state() != QProcess.ProcessState.NotRunning:
            self.share_process.kill()
        if self._share_locate_timer is not None:
            self._share_locate_timer.stop()
            self._share_locate_timer = None
        super().closeEvent(event)
