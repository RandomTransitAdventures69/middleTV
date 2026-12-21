"""TV-first presentation for the Files app.

This module only renders filesystem data. Every name, size, type and date shown
on screen comes from a QFileSystemModel index or the path passed in by the app
coordinator; no placeholder directory entries are invented here.
"""

from dataclasses import dataclass

from PySide6.QtCore import Property, QPropertyAnimation, QSize, Qt, Signal
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from core.tv_ui import (
    ACCENT, ACCENT_LIGHT, BACKGROUND, FOCUS, MUTED, PANEL, PANEL_SOFT, TEXT,
    TVSidebar, tv_button,
)


@dataclass
class FileItem:
    """One real directory entry, rendered as a large TV card."""

    path: str
    name: str
    is_dir: bool
    size: int = 0
    modified: str = ""
    file_type: str = ""
    glyph: str = "▤"
    is_symlink: bool = False

    @property
    def kind(self):
        if self.is_symlink:
            return "Shortcut"
        return "Folder" if self.is_dir else "File"

    def subtitle(self):
        parts = [self.kind]
        if not self.is_dir:
            if self.is_symlink:
                parts.append(self.file_type or "Link")
            else:
                parts.append(self.file_type or "File")
                parts.append(f"{self.size:,} bytes")
        if self.modified:
            parts.append(f"modified {self.modified}")
        return " · ".join(parts)


def file_glyph(name, is_dir):
    """Choose a decorative glyph from the real name; it is not file metadata."""
    if is_dir:
        return "▣"
    suffix = str(name or "").rsplit(".", 1)[-1].lower() if "." in str(name or "") else ""
    if suffix in {"mp3", "wav", "flac", "m4a", "aac", "ogg", "opus", "wma"}:
        return "♫"
    if suffix in {"mp4", "mkv", "avi", "mov", "m4v", "webm", "m3u", "m3u8"}:
        return "▶"
    if suffix in {"jpg", "jpeg", "png", "gif", "bmp", "webp", "heic"}:
        return "▧"
    if suffix in {"txt", "md", "pdf", "doc", "docx", "odt", "rtf", "csv"}:
        return "▤"
    return "◇"


class Sidebar(TVSidebar):
    """Persistent navigation rail for the Files app."""

    SECTIONS = (
        ("browse", "Browse", "▤"),
        ("actions", "Actions", "⚡"),
        ("drives", "Drives", "⬡"),
        ("playback", "Playback", "▶"),
        ("shares", "Network", "⌁"),
    )

    def __init__(self, parent=None):
        super().__init__(
            self.SECTIONS, prefix="files", logo="Files", logo_sub="TV",
            parent=parent, status="Browse real files and folders",
        )


class FileCard(QFrame):
    """Large focusable card for one filesystem entry."""

    activated = Signal(object)
    navigation = Signal(object)
    focused = Signal(object)
    back = Signal()

    def __init__(self, item, parent=None):
        super().__init__(parent)
        self.item = item
        self.setObjectName("filesFileCard")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setFixedWidth(270)
        self.setMinimumHeight(226)
        self._glow = 0.0
        self._animation = QPropertyAnimation(self, b"glow", self)
        self._animation.setDuration(140)

        self.icon = QLabel(item.glyph)
        self.icon.setObjectName("filesCardIcon")
        self.icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon.setFixedHeight(84)

        self.name_label = QLabel(item.name or item.path)
        self.name_label.setObjectName("filesCardName")
        self.name_label.setWordWrap(True)
        self.name_label.setMaximumHeight(64)

        self.meta_label = QLabel(item.subtitle())
        self.meta_label.setObjectName("filesCardMeta")
        self.meta_label.setWordWrap(True)
        self.meta_label.setMinimumHeight(48)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(8)
        layout.addWidget(self.icon)
        layout.addWidget(self.name_label)
        layout.addWidget(self.meta_label)
        self._apply_style()

    def _get_glow(self):
        return self._glow

    def _set_glow(self, value):
        self._glow = float(value)
        self._apply_style()

    glow = Property(float, _get_glow, _set_glow)

    def _apply_style(self):
        alpha = int(42 + 210 * max(0.0, min(1.0, self._glow)))
        focused = self._glow > 0.5
        background = "#172437" if focused else PANEL_SOFT
        border = f"rgba(110,193,255,{alpha})" if focused else "rgba(255,255,255,34)"
        self.setStyleSheet(
            f"""
            QFrame#filesFileCard {{
                background: {background};
                border: 3px solid {border};
                border-radius: 20px;
            }}
            QLabel#filesCardIcon {{ color: {FOCUS}; font-size: 58px; font-weight: 700; }}
            QLabel#filesCardName {{ color: {TEXT}; font-size: 19px; font-weight: 800; }}
            QLabel#filesCardMeta {{ color: {MUTED}; font-size: 13px; }}
            """
        )

    def _animate_glow(self, value):
        self._animation.stop()
        self._animation.setStartValue(self._glow)
        self._animation.setEndValue(value)
        self._animation.start()

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self._animate_glow(1.0)
        self.focused.emit(self.item)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self._animate_glow(0.0)

    def mousePressEvent(self, event):
        self.setFocus()
        self.activated.emit(self.item)
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.activated.emit(self.item)
            event.accept()
            return
        if key in (
            Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down,
        ):
            # A scroll area would otherwise consume arrows before the page
            # sees them, so send them to the app's spatial navigation.
            self.navigation.emit(key)
            event.accept()
            return
        if key == Qt.Key.Key_Backspace:
            self.back.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def sizeHint(self):
        return QSize(290, 230)


class FileShelf(QFrame):
    """Horizontal shelf of real file and folder cards."""

    activated = Signal(object)
    navigation = Signal(object)
    focused = Signal(object)
    back = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("filesShelf")
        self.cards = []

        heading = QHBoxLayout()
        heading.setContentsMargins(0, 0, 0, 0)
        title = QLabel("THIS FOLDER")
        title.setObjectName("filesShelfTitle")
        self.message = QLabel("")
        self.message.setObjectName("filesShelfMessage")
        self.message.setWordWrap(True)
        heading.addWidget(title)
        heading.addSpacing(14)
        heading.addWidget(self.message, 1)

        self.viewport = QWidget()
        self.viewport.setObjectName("filesShelfViewport")
        self.row = QHBoxLayout(self.viewport)
        self.row.setContentsMargins(2, 4, 2, 12)
        self.row.setSpacing(18)
        self.empty_label = QLabel("This folder has no visible items.")
        self.empty_label.setObjectName("filesShelfEmpty")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.row.addWidget(self.empty_label)
        self.row.addStretch()

        # Arrows are handled by FileCard and routed through navigation signals;
        # the scroll area itself never takes focus.
        self.scroll = QScrollArea()
        self.scroll.setObjectName("filesShelfScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.viewport)
        self.scroll.setFixedHeight(334)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(2)
        layout.addLayout(heading)
        layout.addWidget(self.scroll)
        self.setStyleSheet(
            f"""
            QFrame#filesShelf {{ background: transparent; }}
            QLabel#filesShelfTitle {{
                color: {TEXT}; font-size: 22px; font-weight: 800; letter-spacing: 2px;
            }}
            QLabel#filesShelfMessage {{ color: {MUTED}; font-size: 15px; }}
            QLabel#filesShelfEmpty {{ color: {MUTED}; font-size: 20px; padding: 96px 20px; }}
            """
        )

    def set_items(self, items):
        for card in self.cards:
            self.row.removeWidget(card)
            card.deleteLater()
        self.cards = []
        self.empty_label.setVisible(not items)
        for item in items:
            card = FileCard(item)
            card.activated.connect(self.activated.emit)
            card.navigation.connect(self.navigation.emit)
            card.focused.connect(self.focused.emit)
            card.back.connect(self.back.emit)
            self.row.insertWidget(self.row.count() - 1, card)
            self.cards.append(card)

    def set_message(self, text):
        self.message.setText(str(text or ""))

    def focus_card(self, index, scroll=True):
        if not self.cards:
            return None
        index = max(0, min(index, len(self.cards) - 1))
        card = self.cards[index]
        card.setFocus()
        if scroll:
            self.scroll.ensureWidgetVisible(card, 40, 0)
        return card

    def focus_first(self):
        return self.focus_card(0)

    def index_of_focused(self):
        focus = QApplication.focusWidget()
        if focus is None and self.window() is not None:
            focus = self.window().focusWidget()
        for index, card in enumerate(self.cards):
            if card is focus or card.isAncestorOf(focus):
                return index
        return 0

    def current_item(self):
        if not self.cards:
            return None
        return self.cards[self.index_of_focused()].item


class BreadcrumbBar(QFrame):
    """Large path, search and location controls above the cards."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("filesBreadcrumb")

        self.path_label = QLabel("")
        self.path_label.setObjectName("filesBreadcrumbPath")
        self.path_label.setWordWrap(True)
        self.location = QLineEdit()
        self.location.setObjectName("filesPathInput")
        self.location.setPlaceholderText("Path, mounted network location, or folder")
        self.location.setMinimumHeight(60)
        self.location.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.go_button = tv_button("Go", "filesGo")
        self.up_button = tv_button("↑ Up", "filesUp")
        self.home_button = tv_button("⌂ Home", "filesHome")
        self.browse_button = tv_button("Browse…", "filesBrowse")

        self.search = QLineEdit()
        self.search.setObjectName("filesSearchInput")
        self.search.setPlaceholderText("Search file names in this folder")
        self.search.setMinimumHeight(60)
        self.search.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.search_button = tv_button("Search", "filesSearchGo")
        self.clear_button = tv_button("Clear", "filesSearchClear")
        self.refresh_button = tv_button("Refresh", "filesRefresh")

        self.sort_combo = QComboBox()
        self.sort_combo.setObjectName("filesSortCombo")
        self.sort_combo.addItems(["Name", "Size", "Modified", "Type"])
        self.sort_combo.setMinimumHeight(56)
        self.sort_combo.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.desc_button = tv_button("Desc ▼", "filesSortDirection")
        self.hidden_button = tv_button("Hidden: off", "filesHidden")
        self.more_button = tv_button("More ▸", "filesMore")
        self.more_button.setEnabled(False)
        self.cancel_button = tv_button("Cancel", "filesCancelOperation")
        self.cancel_button.setEnabled(False)

        path_row = QHBoxLayout()
        path_row.setContentsMargins(0, 0, 0, 0)
        path_row.setSpacing(12)
        path_row.addWidget(self.location, 1)
        path_row.addWidget(self.go_button)
        path_row.addWidget(self.up_button)
        path_row.addWidget(self.home_button)
        path_row.addWidget(self.browse_button)

        tools_row = QHBoxLayout()
        tools_row.setContentsMargins(0, 0, 0, 0)
        tools_row.setSpacing(12)
        tools_row.addWidget(self.path_label, 1)
        tools_row.addWidget(self.search, 1)
        tools_row.addWidget(self.search_button)
        tools_row.addWidget(self.clear_button)
        tools_row.addWidget(self.refresh_button)

        options_row = QHBoxLayout()
        options_row.setContentsMargins(0, 0, 0, 0)
        options_row.setSpacing(12)
        options_row.addWidget(QLabel("Sort:"))
        options_row.addWidget(self.sort_combo)
        options_row.addWidget(self.desc_button)
        options_row.addWidget(self.hidden_button)
        options_row.addStretch(1)
        options_row.addWidget(self.more_button)
        options_row.addWidget(self.cancel_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addLayout(path_row)
        layout.addLayout(tools_row)
        layout.addLayout(options_row)
        self.setStyleSheet(
            f"""
            QFrame#filesBreadcrumb {{ background: transparent; }}
            QLabel#filesBreadcrumbPath {{ color: {FOCUS}; font-size: 18px; font-weight: 800; }}
            QLineEdit#filesPathInput, QLineEdit#filesSearchInput {{
                background: {PANEL}; color: {TEXT}; border-radius: 18px;
                border: 2px solid rgba(255,255,255,34);
                padding: 0 18px; font-size: 19px;
            }}
            QLineEdit#filesPathInput:focus, QLineEdit#filesSearchInput:focus {{
                background: #172437; border: 3px solid {FOCUS};
            }}
            QComboBox#filesSortCombo {{
                background: {PANEL}; color: {TEXT}; border-radius: 16px;
                border: 2px solid rgba(255,255,255,34); padding: 0 12px;
                font-size: 17px; min-height: 56px;
            }}
            QComboBox#filesSortCombo:focus {{ border: 3px solid {FOCUS}; }}
            """
        )

    def focus_widgets(self):
        return [
            self.location, self.go_button, self.up_button, self.home_button,
            self.browse_button, self.search, self.search_button,
            self.clear_button, self.refresh_button, self.sort_combo,
            self.desc_button, self.hidden_button, self.more_button,
            self.cancel_button,
        ]

    def set_operation_active(self, active):
        """Show cancellation only while an operation is in progress."""
        self.cancel_button.setEnabled(bool(active))
        self.cancel_button.setText("Cancel operation" if active else "Cancel")


class DetailPanel(QFrame):
    """Right-hand detail page for the focused file or folder."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("filesDetailPanel")
        self.setMinimumWidth(360)

        self.title = QLabel("Select a file to see its details.")
        self.title.setObjectName("filesDetailTitle")
        self.title.setWordWrap(True)
        self.detail_label = QLabel("Select a file to see its details.")
        self.detail_label.setObjectName("filesDetailText")
        self.detail_label.setWordWrap(True)

        self.actions = {}
        action_grid = QGridLayout()
        action_grid.setContentsMargins(0, 0, 0, 0)
        action_grid.setSpacing(12)
        for index, (key, label) in enumerate((
            ("open", "Open"), ("play", "Play"),
            ("copy", "Copy"), ("move", "Move"),
            ("rename", "Rename"), ("delete", "Delete"),
            ("pause", "Pause"), ("stop", "Stop"),
        )):
            button = tv_button(label, f"filesDetail_{key}")
            self.actions[key] = button
            action_grid.addWidget(button, index // 2, index % 2)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)
        layout.addWidget(self.title)
        layout.addWidget(self.detail_label)
        layout.addStretch()
        layout.addLayout(action_grid)
        self._apply_style()

    def _apply_style(self):
        self.setStyleSheet(
            f"""
            QFrame#filesDetailPanel {{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
                    stop:0 #0A1A2E, stop:0.6 {PANEL}, stop:1 {BACKGROUND});
                border: 1px solid rgba(110,193,255,44); border-radius: 24px;
            }}
            QLabel#filesDetailTitle {{ color: {TEXT}; font-size: 24px; font-weight: 800; }}
            QLabel#filesDetailText {{ color: {MUTED}; font-size: 16px; }}
            QPushButton {{
                background: {ACCENT}; color: white; border-radius: 28px;
                padding: 0 14px; font-size: 17px; font-weight: 700;
                min-height: 62px;
            }}
            QPushButton:focus {{
                background: {ACCENT_LIGHT}; border: 3px solid {FOCUS};
            }}
            """
        )

    def set_item(self, item, details_text):
        self.title.setText(item.name if item is not None else "Select a file to see its details.")
        self.detail_label.setText(details_text)

    def focus_widgets(self):
        return list(self.actions.values())


class BrowsePage(QWidget):
    """Breadcrumb bar, real file cards and a persistent detail panel."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("filesBrowsePage")
        self.bar = BreadcrumbBar()
        self.shelf = FileShelf()
        self.detail = DetailPanel()

        content = QHBoxLayout()
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(24)
        content.addWidget(self.shelf, 3)
        content.addWidget(self.detail, 2)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(36, 26, 36, 30)
        layout.setSpacing(18)
        layout.addWidget(self.bar)
        layout.addLayout(content, 1)

    def focus_rows(self):
        return [
            self.bar.focus_widgets(),
            self.shelf.cards,
            self.detail.focus_widgets(),
        ]


class ActionPage(QWidget):
    """Full-page, large-target file actions."""

    def __init__(self, title, actions, parent=None):
        super().__init__(parent)
        self.setObjectName("filesActionPage")
        self.buttons = {}
        heading = QLabel(title)
        heading.setObjectName("filesPageHeading")
        self.status = QLabel("")
        self.status.setObjectName("filesPageStatus")
        self.status.setWordWrap(True)

        grid = QGridLayout()
        grid.setSpacing(18)
        for index, (key, label) in enumerate(actions):
            button = tv_button(label, f"filesAction_{key}")
            self.buttons[key] = button
            grid.addWidget(button, index // 2, index % 2)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 32, 40, 32)
        layout.setSpacing(20)
        layout.addWidget(heading)
        layout.addWidget(self.status)
        layout.addLayout(grid)
        layout.addStretch()
        self.apply_page_style()

    def apply_page_style(self):
        self.setStyleSheet(
            f"""
            QWidget#{self.objectName()} {{ background: {BACKGROUND}; }}
            QLabel#filesPageHeading {{
                color: {TEXT}; font-size: 34px; font-weight: 800;
            }}
            QLabel#filesPageStatus {{ color: {MUTED}; font-size: 17px; }}
            QPushButton {{
                background: {ACCENT}; color: white; border-radius: 22px;
                padding: 0 24px; font-size: 21px; font-weight: 700;
                min-height: 84px;
            }}
            QPushButton:focus {{
                background: {ACCENT_LIGHT}; border: 4px solid {FOCUS};
            }}
            """
        )

    def focus_widgets(self):
        return list(self.buttons.values())


class DrivesPage(QWidget):
    """Removable storage page driven by real removable_volumes() data."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("filesDrivesPage")
        heading = QLabel("DRIVES & VOLUMES")
        heading.setObjectName("filesPageHeading")
        self.drive_label = QLabel("No mounted USB storage detected")
        self.drive_label.setObjectName("filesPageStatus")
        self.drive_label.setWordWrap(True)

        self.volume_combo = QComboBox()
        self.volume_combo.setObjectName("filesVolumeCombo")
        self.volume_combo.setMinimumHeight(66)
        self.volume_combo.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.eject_button = tv_button("Unmount", "filesUnmount")
        self.refresh_button = tv_button("Refresh drives", "filesRefreshDrives")
        self.browse_button = tv_button("Browse files", "filesDrivesBrowse")

        controls = QHBoxLayout()
        controls.setSpacing(14)
        controls.addWidget(self.volume_combo, 1)
        controls.addWidget(self.eject_button)
        controls.addWidget(self.refresh_button)
        controls.addWidget(self.browse_button)

        self.volume_buttons = []
        self.volume_row = QVBoxLayout()
        self.volume_row.setSpacing(14)
        self.empty_label = QLabel("No mounted USB storage detected")
        self.empty_label.setObjectName("filesDriveEmpty")
        self.volume_row.addWidget(self.empty_label)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 32, 40, 32)
        layout.setSpacing(20)
        layout.addWidget(heading)
        layout.addWidget(self.drive_label)
        layout.addLayout(controls)
        layout.addLayout(self.volume_row, 1)
        self.apply_page_style()

    def apply_page_style(self):
        ActionPage.apply_page_style(self)
        self.setStyleSheet(
            self.styleSheet() + f"""
            QLabel#filesPageStatus {{ color: {MUTED}; font-size: 18px; }}
            QLabel#filesDriveEmpty {{ color: {MUTED}; font-size: 22px; padding: 40px 12px; }}
            QComboBox#filesVolumeCombo {{
                background: {PANEL}; color: {TEXT}; border-radius: 20px;
                border: 2px solid rgba(255,255,255,34); padding: 0 18px; font-size: 19px;
            }}
            QComboBox#filesVolumeCombo:focus {{ border: 4px solid {FOCUS}; }}
            """
        )

    def set_volumes(self, volumes):
        for button in self.volume_buttons:
            self.volume_row.removeWidget(button)
            button.deleteLater()
        self.volume_buttons = []
        self.empty_label.setVisible(not volumes)
        for volume in volumes:
            free = (
                f"{volume.bytes_available // (1024 ** 3)} GiB free"
                if volume.bytes_available >= 0 else "space unavailable"
            )
            button = tv_button(
                f"{volume.name} · {volume.path} · {free}",
                f"filesVolume_{len(self.volume_buttons)}",
            )
            self.volume_buttons.append(button)
            self.volume_row.addWidget(button)

    def focus_widgets(self):
        widgets = [self.volume_combo, self.eject_button, self.refresh_button, self.browse_button]
        return widgets + self.volume_buttons


class PlaybackPage(QWidget):
    """Large VLC playback controls and stream entry."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("filesPlaybackPage")
        heading = QLabel("PLAYBACK")
        heading.setObjectName("filesPageHeading")
        self.status = QLabel("Play audio, video or an M3U playlist with VLC.")
        self.status.setObjectName("filesPageStatus")
        self.status.setWordWrap(True)

        self.buttons = {}
        grid = QGridLayout()
        grid.setSpacing(18)
        for index, (key, label) in enumerate((
            ("play", "Play selected"), ("pause", "Pause"),
            ("stop", "Stop"), ("stream", "Stream URL"),
        )):
            button = tv_button(label, f"filesPlayback_{key}")
            self.buttons[key] = button
            grid.addWidget(button, index // 2, index % 2)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 32, 40, 32)
        layout.setSpacing(20)
        layout.addWidget(heading)
        layout.addWidget(self.status)
        layout.addLayout(grid)
        layout.addStretch()
        ActionPage.apply_page_style(self)

    def focus_widgets(self):
        return list(self.buttons.values())


class SharesPage(QWidget):
    """Saved SMB shares as focusable cards, with large action buttons."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("filesSharesPage")
        self.selected_url = ""
        heading = QLabel("SMB NETWORK SHARES")
        heading.setObjectName("filesPageHeading")
        self.status = QLabel(
            "Saved shares only. Passwords are managed by the host operating system."
        )
        self.status.setObjectName("filesPageStatus")
        self.status.setWordWrap(True)

        self.share_buttons = []
        self.share_row = QVBoxLayout()
        self.share_row.setSpacing(14)
        self.empty_label = QLabel("No network shares are saved.")
        self.empty_label.setObjectName("filesDriveEmpty")
        self.share_row.addWidget(self.empty_label)

        self.add_button = tv_button("Add share", "filesShareAdd")
        self.connect_button = tv_button("Connect", "filesShareConnect")
        self.remove_button = tv_button("Remove", "filesShareRemove")
        self.back_button = tv_button("Back to files", "filesShareBack")
        actions = QHBoxLayout()
        actions.setSpacing(14)
        for button in (self.add_button, self.connect_button, self.remove_button, self.back_button):
            actions.addWidget(button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 32, 40, 32)
        layout.setSpacing(20)
        layout.addWidget(heading)
        layout.addWidget(self.status)
        layout.addLayout(self.share_row, 1)
        layout.addLayout(actions)
        DrivesPage.apply_page_style(self)

    def set_shares(self, shares):
        for button in self.share_buttons:
            self.share_row.removeWidget(button)
            button.deleteLater()
        self.share_buttons = []
        self.empty_label.setVisible(not shares)
        for entry in shares:
            url = entry.get("url")
            if not isinstance(url, str):
                continue
            button = tv_button(entry.get("name") or url, f"filesShare_{len(self.share_buttons)}")
            button.setProperty("shareUrl", url)
            self.share_buttons.append(button)
            self.share_row.addWidget(button)
        first = self.share_buttons[0] if self.share_buttons else None
        self.selected_url = first.property("shareUrl") if first is not None else ""

    def current_url(self):
        return self.selected_url

    def focus_widgets(self):
        return self.share_buttons + [
            self.add_button, self.connect_button, self.remove_button, self.back_button,
        ]
