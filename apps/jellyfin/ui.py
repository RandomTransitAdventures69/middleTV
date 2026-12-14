"""Native, TV-first Jellyfin screens for MiddleTV.

The widgets in this module present data and emit high-level signals.  They do
not call the Jellyfin API, open a remote web page, or fabricate library data.
The coordinator in :mod:`apps.jellyfin.app` owns requests and playback.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from core.config import load_config
from core.tv_ui import (
    ACCENT, BACKGROUND, FOCUS, MUTED, PANEL, PANEL_SOFT, TEXT,
    ArtworkLoader, ContentShelf as BaseContentShelf, MediaItem,
    TVSidebar, format_duration, tv_button,
)
from apps.jellyfin.api import JELLYFIN_ACCENT, resume_position_ms

try:  # QtMultimedia is part of the packaged application.
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    from PySide6.QtMultimediaWidgets import QVideoWidget
except Exception:  # pragma: no cover - a stripped Qt build can still browse
    QAudioOutput = QMediaPlayer = QVideoWidget = None


JELLYFIN_BLUE = JELLYFIN_ACCENT
JELLYFIN_DARK = "#003D7C"
JELLYFIN_PURPLE = "#AA5CC3"


class Sidebar(TVSidebar):
    SECTIONS = (
        ("home", "Home", "⌂"),
        ("libraries", "Libraries", "▤"),
        ("search", "Search", "⌕"),
        ("settings", "Settings", "⚙"),
    )

    def __init__(self, parent=None):
        super().__init__(
            self.SECTIONS, prefix="jellyfin", logo="Jellyfin", logo_sub="TV",
            parent=parent,
        )


class Shelf(BaseContentShelf):
    def __init__(self, key, title, loader, subtitle="", card_size=210,
                 art_size=(210, 315), parent=None):
        super().__init__(
            key, title, loader, subtitle, card_size,
            prefix="jellyfin", art_size=art_size, parent=parent,
        )


class HeroBanner(QFrame):
    play = Signal(object)
    details = Signal(object)

    def __init__(self, loader, parent=None):
        super().__init__(parent)
        self.item = None
        self.setObjectName("jellyfinHero")
        self.setMinimumHeight(390)
        self.loader = loader

        self.art = QLabel()
        self.art.setFixedSize(270, 405)
        self.art.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.kicker = QLabel("FROM YOUR JELLYFIN LIBRARY")
        self.kicker.setObjectName("jellyfinHeroKicker")
        self.title = QLabel("Connect to Jellyfin")
        self.title.setObjectName("jellyfinHeroTitle")
        self.title.setWordWrap(True)
        self.subtitle = QLabel("")
        self.subtitle.setObjectName("jellyfinHeroSubtitle")
        self.subtitle.setWordWrap(True)
        self.description = QLabel(
            "Your own movies, shows and music will appear here after the server responds."
        )
        self.description.setObjectName("jellyfinHeroDescription")
        self.description.setWordWrap(True)

        self.play_button = tv_button("Resume", "jellyfinHeroPlay", self._play)
        self.details_button = tv_button("Details", "jellyfinHeroDetails", self._details)
        self.play_button.setEnabled(False)
        self.details_button.setEnabled(False)
        actions = QHBoxLayout()
        actions.addWidget(self.play_button)
        actions.addWidget(self.details_button)
        actions.addStretch()

        details = QVBoxLayout()
        details.setContentsMargins(0, 0, 0, 0)
        details.setSpacing(12)
        details.addWidget(self.kicker)
        details.addWidget(self.title)
        details.addWidget(self.subtitle)
        details.addWidget(self.description)
        details.addStretch()
        details.addLayout(actions)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(28, 26, 28, 26)
        layout.setSpacing(34)
        layout.addWidget(self.art)
        layout.addLayout(details, 1)
        self._apply_style()

    def _apply_style(self):
        self.setStyleSheet(
            f"""
            QFrame#jellyfinHero {{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
                    stop:0 #06263A, stop:0.55 #0A1824, stop:1 {BACKGROUND});
                border: 1px solid rgba(0,164,220,80);
                border-radius: 24px;
            }}
            QLabel#jellyfinHeroKicker {{
                color: {JELLYFIN_BLUE}; font-size: 15px; font-weight: 800;
                letter-spacing: 2px;
            }}
            QLabel#jellyfinHeroTitle {{
                color: {TEXT}; font-size: 40px; font-weight: 800;
            }}
            QLabel#jellyfinHeroSubtitle {{
                color: {TEXT}; font-size: 18px; font-weight: 600;
            }}
            QLabel#jellyfinHeroDescription {{
                color: {MUTED}; font-size: 17px;
            }}
            QPushButton#jellyfinHeroPlay, QPushButton#jellyfinHeroDetails {{
                background: {JELLYFIN_DARK}; color: white; border-radius: 28px;
                padding: 0 36px; font-size: 18px; font-weight: 800;
            }}
            QPushButton#jellyfinHeroPlay:focus, QPushButton#jellyfinHeroDetails:focus {{
                background: {JELLYFIN_BLUE}; border: 3px solid {FOCUS};
            }}
            """
        )

    def set_item(self, item, *, resume=True):
        self.item = item
        if item is None:
            self.set_empty(
                "Nothing to feature yet",
                "Jellyfin returned no recent or in-progress items for this account.",
            )
            return
        self.kicker.setText("CONTINUE WATCHING" if resume else "RECENTLY ADDED")
        self.title.setText(item.title or "Unknown")
        self.subtitle.setText(item.metadata_text("   ") or item.subtitle or "Unknown")
        self.description.setText(item.description or "Jellyfin did not provide a description.")
        self.play_button.setText("Resume" if resume else "Play")
        self.play_button.setEnabled(True)
        self.details_button.setEnabled(True)
        self.loader.load(item.image_url, self.art, 270, item.title, item.accent, height=405)

    def set_empty(self, title, description):
        self.item = None
        self.kicker.setText("FROM YOUR JELLYFIN LIBRARY")
        self.title.setText(title)
        self.subtitle.setText("")
        self.description.setText(description)
        self.art.clear()
        self.play_button.setText("Play")
        self.play_button.setEnabled(False)
        self.details_button.setEnabled(False)

    def _play(self):
        if self.item is not None:
            self.play.emit(self.item)

    def _details(self):
        if self.item is not None:
            self.details.emit(self.item)


class HomePage(QWidget):
    cardActivated = Signal(object)
    heroPlay = Signal(object)
    heroDetails = Signal(object)
    navigation = Signal(object)
    SHELF_ORDER = ("resume", "latest", "libraries")
    SHELF_TITLES = {
        "resume": ("Continue Watching", "Pick up where you left off"),
        "latest": ("Recently Added", "New in your libraries"),
        "libraries": ("Your Libraries", "Movies, shows and music"),
    }

    def __init__(self, loader, parent=None):
        super().__init__(parent)
        self.setObjectName("jellyfinHome")
        self.shelves = {}
        self.hero = HeroBanner(loader)
        self.hero.play.connect(self.heroPlay.emit)
        self.hero.details.connect(self.heroDetails.emit)

        content = QWidget()
        content.setObjectName("jellyfinHomeContent")
        column = QVBoxLayout(content)
        column.setContentsMargins(36, 18, 36, 36)
        column.setSpacing(12)
        self.data_status = QLabel("Connect to a Jellyfin server to load your library.")
        self.data_status.setObjectName("jellyfinDataStatus")
        self.data_status.setWordWrap(True)
        column.addWidget(self.data_status)
        column.addWidget(self.hero)
        for key in self.SHELF_ORDER:
            title, subtitle = self.SHELF_TITLES[key]
            shelf = Shelf(key, title, loader, subtitle)
            shelf.activated.connect(self.cardActivated.emit)
            shelf.navigation.connect(self.navigation.emit)
            self.shelves[key] = shelf
            column.addWidget(shelf)
        column.addStretch()

        scroll = QScrollArea()
        scroll.setObjectName("jellyfinHomeScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(content)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(scroll)
        self.scroll = scroll
        self.setStyleSheet(
            f"QLabel#jellyfinDataStatus {{ color: {MUTED}; font-size: 16px; font-weight: 700; }}"
        )

    def set_data_status(self, text):
        self.data_status.setText(text)

    def set_featured(self, item, *, resume=True):
        self.hero.set_item(item, resume=resume)

    def set_shelf(self, key, items, status=None):
        shelf = self.shelves.get(key)
        if shelf is None:
            return
        shelf.set_items(items)
        shelf.setVisible(bool(items))
        if status is not None:
            shelf.subtitle_label.setText(status)

    def first_card(self):
        for key in self.SHELF_ORDER:
            shelf = self.shelves[key]
            if shelf.cards:
                return shelf.focus_card(0)
        if self.hero.play_button.isEnabled():
            self.hero.play_button.setFocus()
            return self.hero.play_button
        return None


class LibrariesPage(QWidget):
    """One shelf per Jellyfin library, loaded from the server's user views."""

    cardActivated = Signal(object)
    navigation = Signal(object)

    def __init__(self, loader, parent=None):
        super().__init__(parent)
        self.loader = loader
        self.shelves = {}
        self.setObjectName("jellyfinLibraries")
        self.data_status = QLabel("Libraries appear after Jellyfin responds.")
        self.data_status.setObjectName("jellyfinDataStatus")
        self.data_status.setWordWrap(True)
        self.content = QWidget()
        self.column = QVBoxLayout(self.content)
        self.column.setContentsMargins(36, 24, 36, 36)
        self.column.setSpacing(12)
        self.column.addWidget(self.data_status)
        self.column.addStretch()
        scroll = QScrollArea()
        scroll.setObjectName("jellyfinLibrariesScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(self.content)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(scroll)
        self.scroll = scroll

    def set_data_status(self, text):
        self.data_status.setText(text)

    def _shelf_for(self, key, title):
        shelf = self.shelves.get(key)
        if shelf is not None:
            shelf.title_label.setText(title)
            return shelf
        shelf = Shelf(key, title, self.loader, "Loading…")
        shelf.activated.connect(self.cardActivated.emit)
        shelf.navigation.connect(self.navigation.emit)
        self.shelves[key] = shelf
        # Keep the trailing stretch at the bottom.
        self.column.insertWidget(self.column.count() - 1, shelf)
        return shelf

    def set_libraries(self, libraries):
        valid = {str(value.get("Id") or value.get("id") or "") for value in libraries}
        for key in list(self.shelves):
            if key not in valid:
                shelf = self.shelves.pop(key)
                self.column.removeWidget(shelf)
                shelf.deleteLater()
        for library in libraries:
            key = str(library.get("Id") or library.get("id") or "")
            if key:
                self._shelf_for(key, str(library.get("Name") or library.get("name") or "Library"))

    def set_library_items(self, key, items, status=None):
        shelf = self.shelves.get(key)
        if shelf is None:
            return
        shelf.set_items(items)
        shelf.setVisible(bool(items))
        if status is not None:
            shelf.subtitle_label.setText(status)

    def first_card(self):
        for key in self.shelves:
            shelf = self.shelves[key]
            if shelf.cards:
                return shelf.focus_card(0)
        return None

    def focus_shelf(self, key, index=0):
        shelf = self.shelves.get(key)
        if shelf is None or not shelf.cards:
            return None
        return shelf.focus_card(index)


class SearchPage(QWidget):
    cardActivated = Signal(object)
    searchRequested = Signal(str)
    navigation = Signal(object)

    def __init__(self, loader, parent=None):
        super().__init__(parent)
        self.setObjectName("jellyfinSearch")
        self.query = QLineEdit()
        self.query.setObjectName("jellyfinSearchInput")
        self.query.setPlaceholderText("Search movies, shows, episodes or music")
        self.query.setMinimumHeight(64)
        self.query.returnPressed.connect(self._request)
        self.button = tv_button("Search", "jellyfinSearchButton", self._request)
        row = QHBoxLayout()
        row.setContentsMargins(36, 28, 36, 10)
        row.setSpacing(16)
        row.addWidget(self.query, 1)
        row.addWidget(self.button)

        self.results = Shelf("search", "Search Results", loader, "Choose a result")
        self.results.activated.connect(self.cardActivated.emit)
        self.results.navigation.connect(self.navigation.emit)
        self.hint = QLabel("Search your own Jellyfin server. No catalog is substituted.")
        self.hint.setObjectName("jellyfinSearchHint")
        self.hint.setWordWrap(True)

        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 24)
        column.setSpacing(10)
        column.addLayout(row)
        column.addWidget(self.hint)
        column.addWidget(self.results)
        column.addStretch()
        self.setStyleSheet(
            f"""
            QLineEdit#jellyfinSearchInput {{
                background: {PANEL_SOFT}; color: {TEXT};
                border: 2px solid rgba(255,255,255,42); border-radius: 16px;
                padding: 0 22px; font-size: 22px;
            }}
            QLineEdit#jellyfinSearchInput:focus {{
                border: 3px solid {FOCUS}; background: #172437;
            }}
            QPushButton#jellyfinSearchButton {{
                background: {JELLYFIN_DARK}; color: white; border-radius: 28px;
                padding: 0 34px; font-size: 18px; font-weight: 700;
            }}
            QPushButton#jellyfinSearchButton:focus {{
                border: 3px solid {FOCUS}; background: {JELLYFIN_BLUE};
            }}
            QLabel#jellyfinSearchHint {{ color: {MUTED}; font-size: 17px; margin-left: 38px; }}
            """
        )

    def _request(self):
        text = self.query.text().strip()
        if text:
            self.searchRequested.emit(text)

    def set_results(self, items):
        self.results.set_items(items)
        self.results.setVisible(bool(items))
        self.hint.setText(
            f"{len(items)} result(s). Use left and right to browse, Enter to open."
            if items else "Jellyfin returned no results for this search."
        )

    def set_busy(self, busy):
        self.button.setEnabled(not busy)
        self.button.setText("Searching…" if busy else "Search")

    def focus_input(self):
        self.query.setFocus()


class DetailPage(QWidget):
    back = Signal()
    play = Signal(object)
    playFromStart = Signal(object)
    relatedActivated = Signal(object)
    rowActivated = Signal(object)
    navigation = Signal(object)

    def __init__(self, loader, parent=None):
        super().__init__(parent)
        self.setObjectName("jellyfinDetail")
        self.item = None
        self.loader = loader
        self.art = QLabel()
        self.art.setFixedSize(280, 420)
        self.art.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.kicker = QLabel("MOVIE")
        self.kicker.setObjectName("jellyfinDetailKicker")
        self.title = QLabel("")
        self.title.setObjectName("jellyfinDetailTitle")
        self.title.setWordWrap(True)
        self.meta = QLabel("")
        self.meta.setObjectName("jellyfinDetailMeta")
        self.meta.setWordWrap(True)
        self.description = QLabel("")
        self.description.setObjectName("jellyfinDetailDescription")
        self.description.setWordWrap(True)
        self.status = QLabel("")
        self.status.setObjectName("jellyfinDetailStatus")
        self.status.setWordWrap(True)

        self.back_button = tv_button("‹ Back", "jellyfinDetailBack", self.back.emit)
        self.play_button = tv_button("Play", "jellyfinDetailPlay", self._play)
        self.start_button = tv_button(
            "Play from Start", "jellyfinDetailStart", self._play_start,
        )
        self.start_button.hide()
        actions = QHBoxLayout()
        actions.addWidget(self.back_button)
        actions.addWidget(self.play_button)
        actions.addWidget(self.start_button)
        actions.addStretch()

        info = QVBoxLayout()
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(10)
        info.addWidget(self.kicker)
        info.addWidget(self.title)
        info.addWidget(self.meta)
        info.addWidget(self.description)
        info.addWidget(self.status)
        info.addStretch()
        info.addLayout(actions)

        header = QHBoxLayout()
        header.setContentsMargins(36, 26, 36, 18)
        header.setSpacing(32)
        header.addWidget(self.art)
        header.addLayout(info, 1)

        self.related = Shelf("related", "Related", loader, "", card_size=200)
        self.related.setVisible(False)
        self.related.activated.connect(self.relatedActivated.emit)
        self.related.navigation.connect(self.navigation.emit)

        self.row_title = QLabel("")
        self.row_title.setObjectName("jellyfinRowTitle")
        self.row_title.setVisible(False)
        self.rows = QListWidget()
        self.rows.setObjectName("jellyfinDetailRows")
        self.rows.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.rows.itemActivated.connect(self._row_activated)
        self.rows.setVisible(False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 24)
        layout.setSpacing(8)
        layout.addLayout(header)
        layout.addWidget(self.related)
        layout.addWidget(self.row_title)
        layout.addWidget(self.rows, 1)
        self._apply_style()

    def _apply_style(self):
        self.setStyleSheet(
            f"""
            QWidget#jellyfinDetail {{ background: {BACKGROUND}; }}
            QLabel#jellyfinDetailKicker {{
                color: {JELLYFIN_BLUE}; font-size: 15px; font-weight: 800;
                letter-spacing: 2px;
            }}
            QLabel#jellyfinDetailTitle {{ color: {TEXT}; font-size: 38px; font-weight: 800; }}
            QLabel#jellyfinDetailMeta {{ color: {TEXT}; font-size: 18px; }}
            QLabel#jellyfinDetailDescription {{ color: {MUTED}; font-size: 17px; }}
            QLabel#jellyfinDetailStatus {{ color: {FOCUS}; font-size: 15px; }}
            QLabel#jellyfinRowTitle {{ color: {TEXT}; font-size: 24px; font-weight: 800; padding: 0 36px; }}
            QPushButton#jellyfinDetailBack, QPushButton#jellyfinDetailPlay,
            QPushButton#jellyfinDetailStart {{
                background: {JELLYFIN_DARK}; color: white; border-radius: 26px;
                padding: 0 30px; font-size: 17px; font-weight: 700;
            }}
            QPushButton#jellyfinDetailBack:focus, QPushButton#jellyfinDetailPlay:focus,
            QPushButton#jellyfinDetailStart:focus {{
                background: {JELLYFIN_BLUE}; border: 3px solid {FOCUS};
            }}
            QListWidget#jellyfinDetailRows {{
                background: transparent; color: {TEXT}; border: 0;
                font-size: 17px; padding: 0 36px;
            }}
            QListWidget#jellyfinDetailRows::item {{
                padding: 12px 16px; border-radius: 12px;
            }}
            QListWidget#jellyfinDetailRows::item:selected {{
                background: #172437; border: 2px solid {FOCUS};
            }}
            """
        )

    def set_item(self, item, *, related=(), rows=(), row_title="", status=""):
        self.item = item
        self.status.setText(status)
        self.kicker.setText((item.type or "item").upper())
        self.title.setText(item.title or "Unknown")
        self.meta.setText(item.metadata_text("   ") or item.subtitle or "Unknown")
        self.description.setText(item.description or "Jellyfin did not provide a description.")
        self.loader.load(item.image_url, self.art, 280, item.title, item.accent, height=420)

        related = list(related or [])
        self.related.setVisible(bool(related))
        if related:
            self.related.set_items(related)

        rows = list(rows or [])
        self.row_title.setText(row_title)
        self.row_title.setVisible(bool(rows))
        self.rows.clear()
        for row in rows:
            text = row.subtitle or row.title
            if row.type == "episode":
                text = f"{row.subtitle}   {row.title}" if row.subtitle else row.title
            elif row.type == "track":
                number = row.track_number or (self.rows.count() + 1)
                text = f"{number:>2}.   {row.title}"
                if row.artist:
                    text += f"   {row.artist}"
                if row.duration:
                    text += f"   {row.duration}"
            entry = QListWidgetItem(text)
            entry.setData(Qt.ItemDataRole.UserRole, row)
            self.rows.addItem(entry)
        self.rows.setVisible(bool(rows))
        if self.rows.count():
            self.rows.setCurrentRow(0)

        resume = resume_position_ms(item.raw) > 0
        playable = item.type in {
            "movie", "episode", "track", "video", "program", "channel",
        }
        self.play_button.setVisible(playable)
        self.play_button.setText("Resume" if resume else "Play")
        self.start_button.setVisible(playable and resume)
        if not playable:
            self.status.setText(
                status or "Choose a season or track to continue."
            )

    def set_status(self, text):
        self.status.setText(text)

    def focus_primary(self):
        if self.play_button.isVisible() and self.play_button.isEnabled():
            self.play_button.setFocus()
        elif self.related.isVisible() and self.related.cards:
            self.related.focus_card(0)
        elif self.rows.isVisible() and self.rows.count():
            self.rows.setFocus()
        else:
            self.back_button.setFocus()

    def _play(self):
        if self.item is not None:
            self.play.emit(self.item)

    def _play_start(self):
        if self.item is not None:
            self.playFromStart.emit(self.item)

    def _row_activated(self, entry):
        item = entry.data(Qt.ItemDataRole.UserRole)
        if item is not None:
            self.rowActivated.emit(item)


class PlayerPage(QWidget):
    back = Signal()
    positionChanged = Signal(str, int, int)
    started = Signal(str)
    stopped = Signal(str, int, int)
    error = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("jellyfinPlayer")
        self.item = None
        self._start_ms = 0
        self._position_applied = False
        self._stopping = False
        self.player = None
        self.audio = None
        self.video = None

        self.title = QLabel("Playback")
        self.title.setObjectName("jellyfinPlayerTitle")
        self.title.setWordWrap(True)
        self.status = QLabel("Select something to play.")
        self.status.setObjectName("jellyfinPlayerStatus")
        self.status.setWordWrap(True)
        self.elapsed = QLabel("0:00")
        self.duration = QLabel("0:00")
        for label in (self.elapsed, self.duration):
            label.setObjectName("jellyfinPlayerTime")

        self.seek_back = tv_button("↺ 10s", "jellyfinSeekBack", lambda: self.seek_by(-10_000))
        self.toggle_button = tv_button("Pause", "jellyfinPlayPause", self.toggle)
        self.seek_forward = tv_button("10s ↻", "jellyfinSeekForward", lambda: self.seek_by(10_000))
        self.back_button = tv_button("‹ Back", "jellyfinPlayerBack", self.stop)

        times = QHBoxLayout()
        times.addWidget(self.elapsed)
        times.addStretch()
        times.addWidget(self.duration)
        controls = QHBoxLayout()
        controls.setSpacing(16)
        controls.addWidget(self.back_button)
        controls.addStretch()
        controls.addWidget(self.seek_back)
        controls.addWidget(self.toggle_button)
        controls.addWidget(self.seek_forward)
        controls.addStretch()

        self.video_host = QFrame()
        self.video_host.setObjectName("jellyfinVideoHost")
        video_layout = QVBoxLayout(self.video_host)
        video_layout.setContentsMargins(0, 0, 0, 0)
        video_layout.setSpacing(0)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 20, 28, 24)
        layout.setSpacing(10)
        layout.addWidget(self.title)
        layout.addWidget(self.video_host, 1)
        layout.addWidget(self.status)
        layout.addLayout(times)
        layout.addLayout(controls)
        self._apply_style()
        self._build_player()

    def _apply_style(self):
        self.setStyleSheet(
            f"""
            QWidget#jellyfinPlayer {{ background: #030507; }}
            QLabel#jellyfinPlayerTitle {{ color: {TEXT}; font-size: 26px; font-weight: 800; }}
            QLabel#jellyfinPlayerStatus {{ color: {MUTED}; font-size: 16px; }}
            QLabel#jellyfinPlayerTime {{ color: {TEXT}; font-size: 16px; font-weight: 700; }}
            QFrame#jellyfinVideoHost {{ background: #000000; border-radius: 16px; }}
            QPushButton#jellyfinSeekBack, QPushButton#jellyfinSeekForward,
            QPushButton#jellyfinPlayPause, QPushButton#jellyfinPlayerBack {{
                background: {PANEL}; color: {TEXT}; border-radius: 26px;
                padding: 0 26px; font-size: 17px; font-weight: 800;
            }}
            QPushButton#jellyfinSeekBack:focus, QPushButton#jellyfinSeekForward:focus,
            QPushButton#jellyfinPlayPause:focus, QPushButton#jellyfinPlayerBack:focus {{
                background: {JELLYFIN_DARK}; border: 3px solid {FOCUS};
            }}
            """
        )

    def _build_player(self):
        if QMediaPlayer is None or QVideoWidget is None:
            self.status.setText(
                "Qt Multimedia is unavailable in this build. Browse and search still work, "
                "but native playback cannot start."
            )
            return
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        try:
            volume = int(load_config().get("volume", 75))
        except (TypeError, ValueError):
            volume = 75
        self.audio.setVolume(max(0.0, min(1.0, volume / 100.0)))
        self.player.setAudioOutput(self.audio)
        self.video = QVideoWidget(self)
        self.video.setMinimumHeight(300)
        policy = self.video.sizePolicy()
        policy.setVerticalPolicy(QSizePolicy.Policy.Expanding)
        self.video.setSizePolicy(policy)
        self.player.setVideoOutput(self.video)
        self.video_host.layout().addWidget(self.video)
        self.player.mediaStatusChanged.connect(self._media_status)
        self.player.playbackStateChanged.connect(self._playback_state)
        self.player.positionChanged.connect(self._position_changed)
        self.player.durationChanged.connect(self._duration_changed)
        self.player.errorOccurred.connect(self._error)

    def play(self, url, item, start_ms=0):
        self.item = item
        self._start_ms = max(0, int(start_ms or 0))
        self._position_applied = False
        self._stopping = False
        self.title.setText(item.title or "Playback")
        self.status.setText("Preparing playback…")
        self.elapsed.setText(format_duration(self._start_ms))
        self.duration.setText(format_duration(item.duration_ms))
        self.toggle_button.setText("Pause")
        if self.player is None:
            self.status.setText(
                "Qt Multimedia is unavailable in this build, so this item cannot play here."
            )
            self.error.emit("Qt Multimedia is unavailable.")
            return False
        self.player.setSource(QUrl(url))
        self.player.play()
        return True

    def set_status(self, text):
        self.status.setText(text)

    def toggle(self):
        if self.player is None:
            return
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def seek_by(self, milliseconds):
        if self.player is None:
            return
        self.player.setPosition(max(0, self.player.position() + int(milliseconds)))

    def stop(self):
        if self.player is None:
            self.back.emit()
            return
        self._stopping = True
        position = self.player.position()
        duration = self.player.duration() or (self.item.duration_ms if self.item else 0)
        self.player.stop()
        self.player.setSource(QUrl())
        self.status.setText("Playback stopped.")
        self.stopped.emit(
            self.item.raw.get("Id") if self.item is not None else "", position, duration,
        )
        self.back.emit()
        self._stopping = False

    def _media_status(self, status):
        if self.player is None:
            return
        if status in (
            QMediaPlayer.MediaStatus.LoadedMedia,
            QMediaPlayer.MediaStatus.BufferedMedia,
        ):
            if not self._position_applied:
                self._position_applied = True
                if self._start_ms:
                    self.player.setPosition(self._start_ms)
                self.status.setText("Playing from Jellyfin.")
                if self.item is not None:
                    self.started.emit(str(self.item.raw.get("Id") or ""))

    def _playback_state(self, state):
        if self.player is None:
            return
        self.toggle_button.setText(
            "Pause" if state == QMediaPlayer.PlaybackState.PlayingState else "Play"
        )

    def _position_changed(self, position):
        self.elapsed.setText(format_duration(position))
        if self.item is not None:
            self.positionChanged.emit(
                str(self.item.raw.get("Id") or ""), int(position), int(self.player.duration()),
            )

    def _duration_changed(self, duration):
        self.duration.setText(format_duration(duration))

    def _error(self, *_):
        message = self.player.errorString() if self.player is not None else "Unknown error"
        self.status.setText(f"Playback failed: {message}")
        self.error.emit(str(message))

    def focus_primary(self):
        self.toggle_button.setFocus()

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key.Key_Space:
            self.toggle()
            event.accept()
            return
        if key == Qt.Key.Key_Left:
            self.seek_by(-10_000)
            event.accept()
            return
        if key == Qt.Key.Key_Right:
            self.seek_by(10_000)
            event.accept()
            return
        super().keyPressEvent(event)


class SettingsPage(QWidget):
    back = Signal()
    signIn = Signal()
    signOut = Signal()
    changeServer = Signal()
    addServer = Signal()
    removeServer = Signal()
    refresh = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("jellyfinSettings")
        title = QLabel("Jellyfin Settings")
        title.setObjectName("jellyfinPageTitle")
        subtitle = QLabel(
            "Manage the server and account used by MiddleTV. Tokens stay private "
            "and are never shown on screen."
        )
        subtitle.setObjectName("jellyfinPageHint")
        subtitle.setWordWrap(True)

        self.server = QLabel("No server selected")
        self.server.setObjectName("jellyfinSettingValue")
        self.server.setWordWrap(True)
        self.account = QLabel("Not signed in")
        self.account.setObjectName("jellyfinSettingValue")
        self.account.setWordWrap(True)
        self.status = QLabel("")
        self.status.setObjectName("jellyfinSettingStatus")
        self.status.setWordWrap(True)

        self.change_button = tv_button(
            "Change Server", "jellyfinChangeServer", self.changeServer.emit,
        )
        self.add_button = tv_button("Add Server", "jellyfinAddServer", self.addServer.emit)
        self.signin_button = tv_button("Sign In", "jellyfinSignIn", self.signIn.emit)
        self.signout_button = tv_button("Sign Out", "jellyfinSignOut", self.signOut.emit)
        self.refresh_button = tv_button("Refresh Library", "jellyfinRefresh", self.refresh.emit)
        self.remove_button = tv_button(
            "Remove Server", "jellyfinRemoveServer", self.removeServer.emit,
        )
        self.back_button = tv_button("‹ Back", "jellyfinSettingsBack", self.back.emit)

        actions = QHBoxLayout()
        actions.setSpacing(14)
        for button in (
            self.change_button, self.add_button, self.signin_button,
            self.signout_button, self.refresh_button, self.remove_button,
            self.back_button,
        ):
            actions.addWidget(button)
        actions.addStretch()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(48, 40, 48, 40)
        layout.setSpacing(18)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addSpacing(12)
        layout.addWidget(self.server)
        layout.addWidget(self.account)
        layout.addWidget(self.status)
        layout.addStretch()
        layout.addLayout(actions)
        self.setStyleSheet(
            f"""
            QLabel#jellyfinPageTitle {{ color: {TEXT}; font-size: 38px; font-weight: 800; }}
            QLabel#jellyfinPageHint {{ color: {MUTED}; font-size: 17px; }}
            QLabel#jellyfinSettingValue {{ color: {TEXT}; font-size: 20px; font-weight: 600; }}
            QLabel#jellyfinSettingStatus {{ color: {FOCUS}; font-size: 16px; }}
            QPushButton#jellyfinChangeServer, QPushButton#jellyfinAddServer,
            QPushButton#jellyfinSignIn, QPushButton#jellyfinSignOut,
            QPushButton#jellyfinRefresh, QPushButton#jellyfinRemoveServer,
            QPushButton#jellyfinSettingsBack {{
                background: {PANEL}; color: {TEXT}; border-radius: 26px;
                padding: 0 22px; font-size: 16px; font-weight: 700;
            }}
            QPushButton:focus {{ background: {JELLYFIN_DARK}; border: 3px solid {FOCUS}; }}
            """
        )

    def set_state(self, server_name, server_url, account, status="", signed_in=False):
        self.server.setText(
            f"{server_name}\n{server_url}" if server_name else "No server selected"
        )
        self.account.setText(f"Account: {account}" if account else "Not signed in")
        self.status.setText(status)
        self.signin_button.setVisible(not signed_in)
        self.signout_button.setVisible(signed_in)
        self.refresh_button.setEnabled(bool(signed_in))
        self.remove_button.setEnabled(bool(server_name))
        self.change_button.setEnabled(bool(server_name))

    def focus_primary(self):
        self.change_button.setFocus()


class ServersPage(QWidget):
    connectRequested = Signal(str)
    addRequested = Signal()
    removeRequested = Signal(str)
    backRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("jellyfinServers")
        title = QLabel("Choose a Jellyfin Server")
        title.setObjectName("jellyfinPageTitle")
        hint = QLabel(
            "Saved Jellyfin servers are shared with Settings → Media Servers. "
            "Plex entries stay in the Media app."
        )
        hint.setObjectName("jellyfinPageHint")
        hint.setWordWrap(True)
        self.list = QListWidget()
        self.list.setObjectName("jellyfinServerList")
        self.list.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.list.itemActivated.connect(self._connect)
        self.status = QLabel("")
        self.status.setObjectName("jellyfinServerStatus")
        self.status.setWordWrap(True)
        self.connect_button = tv_button("Connect", "jellyfinServerConnect", self._connect)
        self.add_button = tv_button("Add Server", "jellyfinServerAdd", self.addRequested.emit)
        self.remove_button = tv_button("Remove", "jellyfinServerRemove", self._remove)
        self.back_button = tv_button("Back to Home", "jellyfinServerBack", self.backRequested.emit)
        actions = QHBoxLayout()
        for button in (
            self.connect_button, self.add_button, self.remove_button, self.back_button,
        ):
            actions.addWidget(button)
        actions.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(48, 40, 48, 40)
        layout.setSpacing(16)
        layout.addWidget(title)
        layout.addWidget(hint)
        layout.addWidget(self.list, 1)
        layout.addWidget(self.status)
        layout.addLayout(actions)
        self.setStyleSheet(
            f"""
            QLabel#jellyfinPageTitle {{ color: {TEXT}; font-size: 38px; font-weight: 800; }}
            QLabel#jellyfinPageHint {{ color: {MUTED}; font-size: 17px; }}
            QLabel#jellyfinServerStatus {{ color: {FOCUS}; font-size: 16px; }}
            QListWidget#jellyfinServerList {{
                background: {PANEL}; color: {TEXT}; border-radius: 18px;
                font-size: 20px; padding: 10px;
            }}
            QListWidget#jellyfinServerList::item {{
                padding: 16px; border-radius: 12px;
            }}
            QListWidget#jellyfinServerList::item:selected {{
                background: #172437; border: 2px solid {FOCUS};
            }}
            QPushButton#jellyfinServerConnect, QPushButton#jellyfinServerAdd,
            QPushButton#jellyfinServerRemove, QPushButton#jellyfinServerBack {{
                background: {JELLYFIN_DARK}; color: white; border-radius: 26px;
                padding: 0 26px; font-size: 17px; font-weight: 700;
            }}
            QPushButton:focus {{ background: {JELLYFIN_BLUE}; border: 3px solid {FOCUS}; }}
            """
        )

    def set_servers(self, servers, active_id=""):
        self.list.clear()
        for server in servers:
            name = str(server.get("name") or "Jellyfin Server")
            url = str(server.get("url") or "")
            entry = QListWidgetItem(f"{name}\n{url}")
            entry.setData(Qt.ItemDataRole.UserRole, str(server.get("id") or ""))
            self.list.addItem(entry)
            if str(server.get("id") or "") == active_id:
                self.list.setCurrentItem(entry)
        if self.list.count() and self.list.currentRow() < 0:
            self.list.setCurrentRow(0)
        self.status.setText("" if servers else "No Jellyfin server is configured yet.")
        self.connect_button.setEnabled(bool(servers))
        self.remove_button.setEnabled(bool(servers))

    def set_status(self, text):
        self.status.setText(text)

    def focus_list(self):
        if self.list.count():
            self.list.setFocus()
        else:
            self.add_button.setFocus()

    def _selected_id(self):
        entry = self.list.currentItem()
        return str(entry.data(Qt.ItemDataRole.UserRole) or "") if entry else ""

    def _connect(self, *_):
        server_id = self._selected_id()
        if server_id:
            self.connectRequested.emit(server_id)

    def _remove(self):
        server_id = self._selected_id()
        if server_id:
            self.removeRequested.emit(server_id)


class ServerFormPage(QWidget):
    saveRequested = Signal(str, str)
    backRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("jellyfinServerForm")
        title = QLabel("Add Jellyfin Server")
        title.setObjectName("jellyfinPageTitle")
        hint = QLabel("Enter the address of your own Jellyfin server.")
        hint.setObjectName("jellyfinPageHint")
        self.name = QLineEdit()
        self.name.setPlaceholderText("Living Room Jellyfin")
        self.name.setMinimumHeight(60)
        self.url = QLineEdit()
        self.url.setPlaceholderText("http://192.168.1.20:8096")
        self.url.setMinimumHeight(60)
        self.status = QLabel("")
        self.status.setObjectName("jellyfinFormStatus")
        self.status.setWordWrap(True)
        save = tv_button("Save Server", "jellyfinServerSave", self._save)
        back = tv_button("‹ Back", "jellyfinServerFormBack", self.backRequested.emit)
        actions = QHBoxLayout()
        actions.addWidget(back)
        actions.addWidget(save)
        actions.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(48, 40, 48, 40)
        layout.setSpacing(16)
        layout.addWidget(title)
        layout.addWidget(hint)
        layout.addWidget(QLabel("Server name"))
        layout.addWidget(self.name)
        layout.addWidget(QLabel("Server address"))
        layout.addWidget(self.url)
        layout.addWidget(self.status)
        layout.addStretch()
        layout.addLayout(actions)
        self.setStyleSheet(
            f"""
            QLabel {{ color: {TEXT}; font-size: 18px; }}
            QLabel#jellyfinPageTitle {{ font-size: 38px; font-weight: 800; }}
            QLabel#jellyfinPageHint {{ color: {MUTED}; font-size: 17px; }}
            QLabel#jellyfinFormStatus {{ color: #FF9B9B; font-size: 16px; }}
            QLineEdit {{
                background: {PANEL_SOFT}; color: {TEXT}; border: 2px solid rgba(255,255,255,42);
                border-radius: 14px; padding: 0 18px; font-size: 20px;
            }}
            QLineEdit:focus {{ border: 3px solid {FOCUS}; }}
            QPushButton#jellyfinServerSave, QPushButton#jellyfinServerFormBack {{
                background: {JELLYFIN_DARK}; color: white; border-radius: 26px;
                padding: 0 30px; font-size: 17px; font-weight: 700;
            }}
            QPushButton:focus {{ background: {JELLYFIN_BLUE}; border: 3px solid {FOCUS}; }}
            """
        )

    def reset(self):
        self.name.clear()
        self.url.clear()
        self.status.clear()
        self.name.setFocus()

    def set_status(self, text):
        self.status.setText(text)

    def focus_name(self):
        self.name.setFocus()

    def _save(self):
        self.saveRequested.emit(self.name.text().strip(), self.url.text().strip())


class LoginPage(QWidget):
    submit = Signal(str, str)
    backRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("jellyfinLogin")
        title = QLabel("Sign in to Jellyfin")
        title.setObjectName("jellyfinPageTitle")
        self.server = QLabel("")
        self.server.setObjectName("jellyfinLoginServer")
        self.server.setWordWrap(True)
        self.username = QLineEdit()
        self.username.setPlaceholderText("Jellyfin username")
        self.username.setMinimumHeight(60)
        self.password = QLineEdit()
        self.password.setPlaceholderText("Password")
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setMinimumHeight(60)
        self.password.returnPressed.connect(self._submit)
        self.status = QLabel("")
        self.status.setObjectName("jellyfinLoginStatus")
        self.status.setWordWrap(True)
        submit = tv_button("Sign In", "jellyfinLoginSubmit", self._submit)
        back = tv_button("‹ Back", "jellyfinLoginBack", self.backRequested.emit)
        actions = QHBoxLayout()
        actions.addWidget(back)
        actions.addWidget(submit)
        actions.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(48, 40, 48, 40)
        layout.setSpacing(16)
        layout.addWidget(title)
        layout.addWidget(self.server)
        layout.addWidget(QLabel("Username"))
        layout.addWidget(self.username)
        layout.addWidget(QLabel("Password"))
        layout.addWidget(self.password)
        layout.addWidget(self.status)
        layout.addStretch()
        layout.addLayout(actions)
        self.setStyleSheet(
            f"""
            QLabel {{ color: {TEXT}; font-size: 18px; }}
            QLabel#jellyfinPageTitle {{ font-size: 38px; font-weight: 800; }}
            QLabel#jellyfinLoginServer {{ color: {MUTED}; font-size: 17px; }}
            QLabel#jellyfinLoginStatus {{ color: #FF9B9B; font-size: 16px; }}
            QLineEdit {{
                background: {PANEL_SOFT}; color: {TEXT}; border: 2px solid rgba(255,255,255,42);
                border-radius: 14px; padding: 0 18px; font-size: 20px;
            }}
            QLineEdit:focus {{ border: 3px solid {FOCUS}; }}
            QPushButton#jellyfinLoginSubmit, QPushButton#jellyfinLoginBack {{
                background: {JELLYFIN_DARK}; color: white; border-radius: 26px;
                padding: 0 30px; font-size: 17px; font-weight: 700;
            }}
            QPushButton:focus {{ background: {JELLYFIN_BLUE}; border: 3px solid {FOCUS}; }}
            """
        )

    def set_server(self, name, url):
        self.server.setText(f"{name}\n{url}" if name else "")

    def set_status(self, text, error=True):
        self.status.setText(text)
        self.status.setStyleSheet(f"color: {'#FF9B9B' if error else FOCUS}; font-size: 16px;")

    def set_busy(self, busy):
        self.username.setEnabled(not busy)
        self.password.setEnabled(not busy)
        self.set_status("Signing in…" if busy else "", error=False)

    def focus_username(self):
        self.username.setFocus()

    def _submit(self):
        username = self.username.text().strip()
        password = self.password.text()
        if not username:
            self.set_status("Enter your Jellyfin username.")
            self.username.setFocus()
            return
        self.submit.emit(username, password)


class StatusPage(QWidget):
    retryRequested = Signal()
    serversRequested = Signal()
    backRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("jellyfinStatus")
        self.title = QLabel("Jellyfin")
        self.title.setObjectName("jellyfinStatusTitle")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message = QLabel("")
        self.message.setObjectName("jellyfinStatusMessage")
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setWordWrap(True)
        self.retry_button = tv_button("Retry", "jellyfinStatusRetry", self.retryRequested.emit)
        self.servers_button = tv_button(
            "Servers", "jellyfinStatusServers", self.serversRequested.emit,
        )
        self.back_button = tv_button("Back to Home", "jellyfinStatusBack", self.backRequested.emit)
        actions = QHBoxLayout()
        actions.addStretch()
        actions.addWidget(self.retry_button)
        actions.addWidget(self.servers_button)
        actions.addWidget(self.back_button)
        actions.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(48, 40, 48, 40)
        layout.addStretch()
        layout.addWidget(self.title)
        layout.addWidget(self.message)
        layout.addSpacing(24)
        layout.addLayout(actions)
        layout.addStretch()
        self.setStyleSheet(
            f"""
            QLabel#jellyfinStatusTitle {{ color: {TEXT}; font-size: 42px; font-weight: 800; }}
            QLabel#jellyfinStatusMessage {{ color: {MUTED}; font-size: 19px; padding: 0 90px; }}
            QPushButton#jellyfinStatusRetry, QPushButton#jellyfinStatusServers,
            QPushButton#jellyfinStatusBack {{
                background: {JELLYFIN_DARK}; color: white; border-radius: 28px;
                padding: 0 30px; font-size: 18px; font-weight: 700;
            }}
            QPushButton:focus {{ background: {JELLYFIN_BLUE}; border: 3px solid {FOCUS}; }}
            """
        )

    def set_state(self, title, message, *, show_retry=True, show_servers=False):
        self.title.setText(title)
        self.message.setText(message)
        self.retry_button.setVisible(show_retry)
        self.servers_button.setVisible(show_servers)

    def focus_primary(self):
        if self.retry_button.isVisible():
            self.retry_button.setFocus()
        else:
            self.back_button.setFocus()
