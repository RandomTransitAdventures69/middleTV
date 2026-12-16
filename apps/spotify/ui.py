"""TV-first Spotify screens for MiddleTV.

This module contains presentation only. It never calls the Spotify API and
never starts playback; the app supplies data and receives high-level signals.
Generic TV widgets live in ``core.tv_ui`` so other apps can use the same
navigation and focus model.
"""

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPushButton, QScrollArea, QSlider, QVBoxLayout, QWidget,
)
from core.tv_ui import (
    ACCENT, ACCENT_LIGHT, BACKGROUND, BORDER, FOCUS, MUTED, PANEL, PANEL_SOFT, TEXT,
    ArtworkLoader, ContentShelf as BaseContentShelf, MediaCard as BaseMediaCard,
    MediaItem, TVSidebar, tv_button,
)

# Spotify's own product identity inside MiddleTV: true black surfaces, dark
# gray cards, white text/focus, and green only for primary playback actions
# and active states. These module-level tokens intentionally differ from the
# shared MiddleTV palette values imported above, so core.tv_ui.refresh_theme()
# does not overwrite them (it only replaces values still equal to its own).
SPOTIFY_GREEN = "#1DB954"
SPOTIFY_GREEN_LIGHT = "#1ED760"
SPOTIFY_BLACK = "#000000"
SPOTIFY_SURFACE = "#121212"
SPOTIFY_CARD = "#181818"
SPOTIFY_CARD_HOVER = "#232323"
SPOTIFY_TEXT = "#FFFFFF"
SPOTIFY_MUTED = "#B3B3B3"
SPOTIFY_BORDER = "rgba(255,255,255,18)"

ACCENT = SPOTIFY_GREEN
ACCENT_LIGHT = SPOTIFY_GREEN_LIGHT
FOCUS = "#FFFFFF"
BACKGROUND = SPOTIFY_BLACK
PANEL = SPOTIFY_SURFACE
PANEL_SOFT = SPOTIFY_CARD
TEXT = SPOTIFY_TEXT
MUTED = SPOTIFY_MUTED
BORDER = SPOTIFY_BORDER


class Sidebar(TVSidebar):
    """Spotify navigation rail."""

    SECTIONS = (
        ("home", "Home", "⌂"),
        ("search", "Search", "⌕"),
        ("library", "Your Library", "▤"),
        ("settings", "Settings", "⚙"),
    )

    def __init__(self, parent=None):
        super().__init__(
            self.SECTIONS, prefix="spotify", logo="Spotify", logo_sub="TV",
            parent=parent,
        )
        self._apply_spotify_style()

    def _apply_spotify_style(self):
        self.setStyleSheet(
            f"""
            QFrame#{self.objectName()} {{
                background: {SPOTIFY_BLACK};
                border-right: 1px solid {SPOTIFY_BORDER};
            }}
            QLabel#{self.prefix}Logo {{
                color: {SPOTIFY_TEXT}; font-size: 30px; font-weight: 900;
                letter-spacing: -1px;
            }}
            QLabel#{self.prefix}LogoSub {{
                color: {SPOTIFY_GREEN}; font-size: 14px; font-weight: 900;
                letter-spacing: 2px;
            }}
            QPushButton {{
                background: transparent; color: {SPOTIFY_MUTED};
                border: 2px solid transparent; border-radius: 12px;
                padding: 0 18px; font-size: 19px; font-weight: 700; text-align: left;
            }}
            QPushButton:hover {{ color: {SPOTIFY_TEXT}; }}
            QPushButton:focus, QPushButton[active="true"] {{
                background: {SPOTIFY_CARD_HOVER}; color: {SPOTIFY_TEXT};
                border: 3px solid {FOCUS};
            }}
            QLabel#{self.prefix}SidebarStatus {{
                color: {SPOTIFY_MUTED}; font-size: 14px;
            }}
            """
        )


class SpotifyMediaCard(BaseMediaCard):
    """MediaCard with Spotify's flatter black/green card treatment."""

    def _apply_style(self):
        focused = self._glow > 0.5
        alpha = int(70 + 185 * max(0.0, min(1.0, self._glow)))
        background = SPOTIFY_CARD_HOVER if focused else SPOTIFY_CARD
        border = f"rgba(29,185,84,{alpha})" if focused else SPOTIFY_BORDER
        self.setStyleSheet(
            f"""
            QFrame#{self.objectName()} {{
                background: {background};
                border: 3px solid {border};
                border-radius: 8px;
            }}
            QLabel#{self.prefix}Artwork {{ border-radius: 6px; }}
            QLabel#{self.prefix}CardTitle {{
                color: {SPOTIFY_TEXT}; font-size: 17px; font-weight: 700;
            }}
            QLabel#{self.prefix}CardSubtitle {{
                color: {SPOTIFY_MUTED}; font-size: 13px;
            }}
            """
        )


class ContentShelf(BaseContentShelf):
    """Spotify shelf using Spotify-branded cards and headings."""

    def __init__(self, key, title, loader, subtitle="", card_size=210,
                 parent=None):
        super().__init__(
            key, title, loader, subtitle, card_size,
            prefix="spotify", parent=parent,
        )
        self.setStyleSheet(
            f"""
            QFrame#{self.objectName()} {{ background: transparent; }}
            QLabel#{self.prefix}ShelfTitle {{
                color: {SPOTIFY_TEXT}; font-size: 26px; font-weight: 800;
                letter-spacing: -0.5px;
            }}
            QLabel#{self.prefix}ShelfSubtitle {{
                color: {SPOTIFY_MUTED}; font-size: 14px;
            }}
            """
        )

    def set_items(self, items):
        for card in self.cards:
            self.row.removeWidget(card)
            card.deleteLater()
        self.cards = []
        for index, item in enumerate(items):
            card = SpotifyMediaCard(
                item, self.loader, self.card_size,
                prefix=self.prefix, art_size=self.art_size,
            )
            card.set_card_object_name(f"{self.prefix}Card_{self.key}_{index}")
            card.activated.connect(self.activated.emit)
            card.navigation.connect(self.navigation.emit)
            self.row.insertWidget(self.row.count() - 1, card)
            self.cards.append(card)


class HeroBanner(QFrame):
    """Large featured playlist section with direct playback actions."""

    play = Signal(object, bool)

    def __init__(self, loader, parent=None):
        super().__init__(parent)
        self.item = None
        self.setObjectName("spotifyHero")
        self.setMinimumHeight(350)
        self.art = QLabel()
        self.art.setFixedSize(300, 300)
        self.art.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.kicker = QLabel("FEATURED PLAYLIST")
        self.kicker.setObjectName("spotifyHeroKicker")
        self.title = QLabel("Sign in to load Spotify")
        self.title.setObjectName("spotifyHeroTitle")
        self.title.setWordWrap(True)
        self.description = QLabel(
            "Real playlists and artwork appear here after Spotify responds."
        )
        self.description.setObjectName("spotifyHeroDescription")
        self.description.setWordWrap(True)

        self.play_button = tv_button("▶  Play", "spotifyHeroPlay")
        self.shuffle_button = tv_button("Shuffle", "spotifyHeroShuffle")
        self.play_button.setMinimumSize(190, 64)
        self.shuffle_button.setMinimumSize(150, 64)
        self.play_button.setEnabled(False)
        self.shuffle_button.setEnabled(False)
        self.play_button.clicked.connect(lambda: self._emit(False))
        self.shuffle_button.clicked.connect(lambda: self._emit(True))
        actions = QHBoxLayout()
        actions.addWidget(self.play_button)
        actions.addWidget(self.shuffle_button)
        actions.addStretch()

        details = QVBoxLayout()
        details.setContentsMargins(0, 0, 0, 0)
        details.setSpacing(12)
        details.addWidget(self.kicker)
        details.addWidget(self.title)
        details.addWidget(self.description)
        details.addStretch()
        details.addLayout(actions)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(28, 26, 28, 26)
        layout.setSpacing(34)
        layout.addWidget(self.art)
        layout.addLayout(details, 1)
        self.loader = loader
        self._apply_style()

    def _apply_style(self):
        self.setStyleSheet(
            f"""
            QFrame#spotifyHero {{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
                    stop:0 {SPOTIFY_CARD}, stop:0.55 {SPOTIFY_SURFACE}, stop:1 {SPOTIFY_BLACK});
                border: 1px solid {SPOTIFY_BORDER};
                border-radius: 16px;
            }}
            QLabel#spotifyHeroKicker {{
                color: {ACCENT}; font-size: 15px; font-weight: 800; letter-spacing: 2px;
            }}
            QLabel#spotifyHeroTitle {{
                color: {TEXT}; font-size: 44px; font-weight: 900; letter-spacing: -1px;
            }}
            QLabel#spotifyHeroDescription {{
                color: {MUTED}; font-size: 18px;
            }}
            QPushButton#spotifyHeroPlay {{
                background: {ACCENT}; color: {SPOTIFY_BLACK};
                border: 3px solid transparent; border-radius: 32px;
                padding: 0 34px; font-size: 19px; font-weight: 900;
            }}
            QPushButton#spotifyHeroPlay:hover {{ background: {ACCENT_LIGHT}; }}
            QPushButton#spotifyHeroPlay:focus {{
                background: {ACCENT_LIGHT}; border: 3px solid {FOCUS};
            }}
            QPushButton#spotifyHeroPlay:disabled {{
                background: #2A2A2A; color: #777777; border-color: transparent;
            }}
            QPushButton#spotifyHeroShuffle {{
                background: rgba(0,0,0,90); color: {TEXT};
                border: 3px solid rgba(255,255,255,60); border-radius: 32px;
                padding: 0 34px; font-size: 18px; font-weight: 800;
            }}
            QPushButton#spotifyHeroShuffle:focus {{
                background: {SPOTIFY_CARD_HOVER}; border: 3px solid {FOCUS};
            }}
            QPushButton#spotifyHeroShuffle:disabled {{
                background: transparent; color: #777777;
                border-color: rgba(255,255,255,25);
            }}
            """
        )

    def set_item(self, item, kicker="FEATURED PLAYLIST"):
        self.item = item
        self.kicker.setText(kicker)
        self.title.setText(item.title or "Unknown")
        self.description.setText(
            item.description or item.subtitle or "Spotify did not provide a description."
        )
        self.play_button.setEnabled(True)
        self.shuffle_button.setEnabled(True)
        self.loader.load(item.image_url, self.art, 300, item.title, item.accent)

    def set_empty(self, title, description):
        """Show an explicit missing-data state instead of fabricated content."""
        self.item = None
        self.kicker.setText("FEATURED PLAYLIST")
        self.title.setText(title)
        self.description.setText(description)
        self.art.clear()
        self.play_button.setEnabled(False)
        self.shuffle_button.setEnabled(False)

    def _emit(self, shuffle):
        if self.item is not None:
            self.play.emit(self.item, shuffle)


class HomePage(QWidget):
    """Hero plus distinct content shelves."""

    cardActivated = Signal(object)
    heroPlay = Signal(object, bool)
    navigation = Signal(object)

    SHELF_ORDER = (
        "recent", "made", "playlists", "albums", "recommended",
    )
    SHELF_TITLES = {
        "recent": ("Recently Played", "Jump back in"),
        "made": ("Made For You", "Your daily mixes"),
        "playlists": ("Your Playlists", "Saved by you"),
        "albums": ("Popular Albums", "Fresh releases"),
        "recommended": ("Recommended Music", "Picked for you"),
    }

    def __init__(self, loader, parent=None):
        super().__init__(parent)
        self.shelves = {}
        self.hero = HeroBanner(loader)
        self.hero.play.connect(self.heroPlay.emit)

        content = QWidget()
        content.setObjectName("spotifyHomeContent")
        column = QVBoxLayout(content)
        column.setContentsMargins(36, 18, 36, 36)
        column.setSpacing(12)
        self.data_status = QLabel("Sign in to load real Spotify data.")
        self.data_status.setObjectName("spotifyDataStatus")
        self.data_status.setWordWrap(True)
        column.addWidget(self.data_status)
        column.addWidget(self.hero)
        for key in self.SHELF_ORDER:
            title, subtitle = self.SHELF_TITLES[key]
            shelf = ContentShelf(key, title, loader, subtitle, card_size=196)
            shelf.activated.connect(self.cardActivated.emit)
            shelf.navigation.connect(self.navigation.emit)
            self.shelves[key] = shelf
            column.addWidget(shelf)
        column.addStretch()

        scroll = QScrollArea()
        scroll.setObjectName("spotifyHomeScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(content)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(scroll)
        self.scroll = scroll
        self.setStyleSheet(
            f"""
            QLabel#spotifyDataStatus {{
                color: {MUTED}; font-size: 16px; font-weight: 700;
                padding: 0 2px;
            }}
            """
        )

    def set_data_status(self, text):
        self.data_status.setText(text)

    def set_featured(self, item):
        self.hero.set_item(item)

    def set_shelf(self, key, items, status=None):
        shelf = self.shelves.get(key)
        if shelf is None:
            return
        shelf.set_items(items)
        if status is not None:
            shelf.subtitle_label.setText(status)

    def rename_shelf(self, key, title, status=None):
        shelf = self.shelves.get(key)
        if shelf is None:
            return
        shelf.title_label.setText(title)
        if status is not None:
            shelf.subtitle_label.setText(status)

    def first_card(self):
        for key in self.SHELF_ORDER:
            shelf = self.shelves[key]
            if shelf.cards:
                return shelf.focus_card(0)
        return None


class SearchPage(QWidget):
    """TV-friendly search screen with a results shelf."""

    cardActivated = Signal(object)
    searchRequested = Signal(str)
    navigation = Signal(object)

    def __init__(self, loader, parent=None):
        super().__init__(parent)
        self.query = QLineEdit()
        self.query.setObjectName("spotifySearchInput")
        self.query.setPlaceholderText("What do you want to play?")
        self.query.setMinimumHeight(64)
        self.query.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.query.returnPressed.connect(self._request)

        search_button = tv_button("Search", "spotifySearchButton", self._request)
        search_row = QHBoxLayout()
        search_row.setContentsMargins(36, 28, 36, 10)
        search_row.setSpacing(16)
        search_row.addWidget(self.query, 1)
        search_row.addWidget(search_button)

        self.results = ContentShelf(
            "search", "Results", loader, "Choose a result to open", card_size=196,
        )
        self.results.activated.connect(self.cardActivated.emit)
        self.results.navigation.connect(self.navigation.emit)

        self.hint = QLabel("Try an artist, song, album or playlist.")
        self.hint.setObjectName("spotifySearchHint")
        self.hint.setWordWrap(True)

        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 24)
        column.setSpacing(10)
        column.addLayout(search_row)
        column.addWidget(self.hint)
        column.addWidget(self.results)
        column.addStretch()
        self.setStyleSheet(
            f"""
            QLineEdit#spotifySearchInput {{
                background: {SPOTIFY_CARD_HOVER}; color: {TEXT};
                border: 3px solid transparent; border-radius: 32px;
                padding: 0 24px; font-size: 22px; font-weight: 600;
            }}
            QLineEdit#spotifySearchInput:focus {{
                border: 3px solid {FOCUS}; background: #2A2A2A;
            }}
            QPushButton#spotifySearchButton {{
                background: {ACCENT}; color: {SPOTIFY_BLACK};
                border: 3px solid transparent; border-radius: 32px;
                padding: 0 34px; font-size: 18px; font-weight: 900;
            }}
            QPushButton#spotifySearchButton:hover {{ background: {ACCENT_LIGHT}; }}
            QPushButton#spotifySearchButton:focus {{
                background: {ACCENT_LIGHT}; border: 3px solid {FOCUS};
            }}
            QLabel#spotifySearchHint {{ color: {MUTED}; font-size: 18px; margin-left: 38px; }}
            """
        )

    def _request(self):
        text = self.query.text().strip()
        if text:
            self.searchRequested.emit(text)

    def set_results(self, items):
        self.results.set_items(items)
        self.hint.setText(
            f"{len(items)} result(s). Use left and right to browse, Enter to open."
            if items else "Spotify returned no results. Try a different search."
        )


class LibraryPage(QWidget):
    """Saved playlists, albums and tracks in shelf form."""

    cardActivated = Signal(object)
    navigation = Signal(object)

    def __init__(self, loader, parent=None):
        super().__init__(parent)
        self.shelves = {}
        content = QWidget()
        column = QVBoxLayout(content)
        column.setContentsMargins(36, 24, 36, 36)
        column.setSpacing(14)
        self.data_status = QLabel("Sign in to load real Spotify data.")
        self.data_status.setObjectName("spotifyDataStatus")
        self.data_status.setWordWrap(True)
        column.addWidget(self.data_status)
        for key, title, subtitle in (
            ("playlists", "Your Playlists", "Everything you saved"),
            ("albums", "Saved Albums", "Full albums in your library"),
            ("tracks", "Saved Tracks", "Songs you liked"),
        ):
            shelf = ContentShelf(key, title, loader, subtitle, card_size=196)
            shelf.activated.connect(self.cardActivated.emit)
            shelf.navigation.connect(self.navigation.emit)
            self.shelves[key] = shelf
            column.addWidget(shelf)
        column.addStretch()

        scroll = QScrollArea()
        scroll.setObjectName("spotifyLibraryScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(content)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(scroll)
        self.scroll = scroll
        self.setStyleSheet(
            f"""
            QLabel#spotifyDataStatus {{
                color: {MUTED}; font-size: 16px; font-weight: 700;
                padding: 0 2px;
            }}
            """
        )

    def set_data_status(self, text):
        self.data_status.setText(text)

    def set_shelf(self, key, items, status=None):
        shelf = self.shelves.get(key)
        if shelf is None:
            return
        shelf.set_items(items)
        if status is not None:
            shelf.subtitle_label.setText(status)

    def first_card(self):
        for shelf in self.shelves.values():
            if shelf.cards:
                return shelf.focus_card(0)
        return None


class DetailPage(QWidget):
    """Album or playlist detail with artwork, metadata and tracks."""

    back = Signal()
    play = Signal(object)
    shuffle = Signal(object)
    trackActivated = Signal(object)

    def __init__(self, loader, parent=None):
        super().__init__(parent)
        self.setObjectName("spotifyDetail")
        self.item = None
        self.art = QLabel()
        self.art.setFixedSize(320, 320)
        self.art.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.kicker = QLabel("PLAYLIST")
        self.kicker.setObjectName("spotifyDetailKicker")
        self.title = QLabel("")
        self.title.setObjectName("spotifyDetailTitle")
        self.title.setWordWrap(True)
        self.subtitle = QLabel("")
        self.subtitle.setObjectName("spotifyDetailSubtitle")
        self.subtitle.setWordWrap(True)
        self.description = QLabel("")
        self.description.setObjectName("spotifyDetailDescription")
        self.description.setWordWrap(True)

        back_button = tv_button("‹ Back", "spotifyDetailBack", self.back.emit)
        play_button = tv_button("▶  Play", "spotifyDetailPlay", self._play)
        shuffle_button = tv_button("Shuffle", "spotifyDetailShuffle", self._shuffle)
        actions = QHBoxLayout()
        actions.addWidget(back_button)
        actions.addWidget(play_button)
        actions.addWidget(shuffle_button)
        actions.addStretch()

        meta = QVBoxLayout()
        meta.setContentsMargins(0, 0, 0, 0)
        meta.setSpacing(10)
        meta.addWidget(self.kicker)
        meta.addWidget(self.title)
        meta.addWidget(self.subtitle)
        meta.addWidget(self.description)
        meta.addStretch()
        meta.addLayout(actions)

        header = QHBoxLayout()
        header.setContentsMargins(36, 26, 36, 20)
        header.setSpacing(32)
        header.addWidget(self.art)
        header.addLayout(meta, 1)

        self.track_status = QLabel("")
        self.track_status.setObjectName("spotifyTrackStatus")
        self.track_status.setWordWrap(True)

        self.tracks = QListWidget()
        self.tracks.setObjectName("spotifyDetailTracks")
        self.tracks.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.tracks.itemActivated.connect(self._track_activated)
        self.tracks.setAlternatingRowColors(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 24)
        layout.setSpacing(10)
        layout.addLayout(header)
        layout.addWidget(self.track_status)
        layout.addWidget(self.tracks, 1)
        self.loader = loader
        self._apply_style()

    def _apply_style(self):
        self.setStyleSheet(
            f"""
            QWidget#spotifyDetail {{ background: {BACKGROUND}; }}
            QLabel#spotifyDetailKicker {{
                color: {ACCENT}; font-size: 15px; font-weight: 800; letter-spacing: 2px;
            }}
            QLabel#spotifyDetailTitle {{
                color: {TEXT}; font-size: 44px; font-weight: 900; letter-spacing: -1px;
            }}
            QLabel#spotifyDetailSubtitle {{
                color: {TEXT}; font-size: 18px;
            }}
            QLabel#spotifyDetailDescription {{
                color: {MUTED}; font-size: 16px;
            }}
            QPushButton#spotifyDetailBack, QPushButton#spotifyDetailShuffle {{
                background: rgba(0,0,0,90); color: {TEXT};
                border: 3px solid rgba(255,255,255,60); border-radius: 32px;
                padding: 0 30px; font-size: 17px; font-weight: 800;
            }}
            QPushButton#spotifyDetailBack:focus, QPushButton#spotifyDetailShuffle:focus {{
                background: {SPOTIFY_CARD_HOVER}; border: 3px solid {FOCUS};
            }}
            QPushButton#spotifyDetailPlay {{
                background: {ACCENT}; color: {SPOTIFY_BLACK};
                border: 3px solid transparent; border-radius: 32px;
                padding: 0 32px; font-size: 18px; font-weight: 900;
            }}
            QPushButton#spotifyDetailPlay:hover {{ background: {ACCENT_LIGHT}; }}
            QPushButton#spotifyDetailPlay:focus {{
                background: {ACCENT_LIGHT}; border: 3px solid {FOCUS};
            }}
            QLabel#spotifyTrackStatus {{
                color: {MUTED}; font-size: 16px; padding: 0 36px;
            }}
            QListWidget#spotifyDetailTracks {{
                background: transparent; color: {TEXT}; border: 0;
                font-size: 17px; padding: 0 36px;
            }}
            QListWidget#spotifyDetailTracks::item {{
                padding: 12px 16px; border-radius: 8px;
            }}
            QListWidget#spotifyDetailTracks::item:selected {{
                background: {SPOTIFY_CARD_HOVER}; border: 2px solid {ACCENT};
            }}
            """
        )

    def set_item(self, item, tracks, track_status=""):
        self.item = item
        self.kicker.setText(item.type.upper())
        self.title.setText(item.title or "Unknown")
        self.subtitle.setText(item.metadata_text() or item.subtitle or "Unknown")
        self.description.setText(item.description or "")
        self.track_status.setText(track_status)
        self.loader.load(item.image_url, self.art, 320, item.title, item.accent)
        self.tracks.clear()
        for index, track in enumerate(tracks):
            number = track.track_number or index + 1
            row = [f"{number:>2}.", track.title]
            if track.artist:
                row.append(track.artist)
            if track.album:
                row.append(track.album)
            if track.duration:
                row.append(track.duration)
            if track.explicit:
                row.append("Explicit")
            label = QListWidgetItem("  •  ".join(row))
            label.setData(Qt.ItemDataRole.UserRole, track)
            self.tracks.addItem(label)
        if self.tracks.count():
            self.tracks.setCurrentRow(0)

    def _play(self):
        if self.item is not None:
            self.play.emit(self.item)

    def _shuffle(self):
        if self.item is not None:
            self.shuffle.emit(self.item)

    def _track_activated(self, list_item):
        track = list_item.data(Qt.ItemDataRole.UserRole)
        if track is not None:
            self.trackActivated.emit(track)


class NowPlayingPage(QWidget):
    """Dedicated full-screen Now Playing view."""

    back = Signal()
    toggle = Signal()
    previous = Signal()
    next = Signal()
    queueRequested = Signal()
    seekRequested = Signal(int)
    volumeRequested = Signal(int)
    shuffleToggled = Signal(bool)
    repeatToggled = Signal(bool)

    def __init__(self, loader, parent=None):
        super().__init__(parent)
        self.setObjectName("spotifyNowPlaying")
        self.art = QLabel()
        self.art.setFixedSize(380, 380)
        self.art.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.title = QLabel("Nothing playing")
        self.title.setObjectName("spotifyNowTitle")
        self.subtitle = QLabel("Choose something from your library")
        self.subtitle.setObjectName("spotifyNowArtist")
        self.device = QLabel("No playback device selected")
        self.device.setObjectName("spotifyNowDevice")

        self.progress = QSlider(Qt.Orientation.Horizontal)
        self.progress.setObjectName("spotifyNowProgress")
        self.progress.setRange(0, 1000)
        self.progress.setValue(0)
        self.progress.setFixedHeight(12)
        self.progress.setEnabled(False)
        self._duration_ms = 0
        self._setting_progress = False
        self._seek_timer = QTimer(self)
        self._seek_timer.setSingleShot(True)
        self._seek_timer.setInterval(400)
        self._seek_timer.timeout.connect(self._commit_seek)
        self.progress.valueChanged.connect(self._progress_changed)
        self.progress.sliderReleased.connect(self._commit_seek)

        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setObjectName("spotifyNowVolume")
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(50)
        self.volume_slider.setFixedWidth(220)
        self.volume_label = QLabel("Volume 50%")
        self.volume_label.setObjectName("spotifyNowTime")
        self._setting_volume = False
        self._volume_timer = QTimer(self)
        self._volume_timer.setSingleShot(True)
        self._volume_timer.setInterval(400)
        self._volume_timer.timeout.connect(self._commit_volume)
        self.volume_slider.valueChanged.connect(self._volume_changed)
        self.volume_slider.sliderReleased.connect(self._commit_volume)

        self.elapsed = QLabel("0:00")
        self.duration = QLabel("0:00")
        for label in (self.elapsed, self.duration):
            label.setObjectName("spotifyNowTime")
        times = QHBoxLayout()
        times.addWidget(self.elapsed)
        times.addStretch()
        times.addWidget(self.duration)
        volume = QHBoxLayout()
        volume.addWidget(self.volume_label)
        volume.addWidget(self.volume_slider)
        volume.addStretch()

        self.shuffle_button = tv_button("Shuffle", "spotifyNowShuffle")
        self.shuffle_button.setCheckable(True)
        self.previous_button = tv_button("‹‹ Previous", "spotifyNowPrevious")
        self.play_button = tv_button("▶  Play", "spotifyNowPlay")
        self.play_button.setMinimumSize(210, 72)
        self.next_button = tv_button("Next ››", "spotifyNowNext")
        self.queue_button = tv_button("Queue", "spotifyNowQueue")
        self.repeat_button = tv_button("Repeat", "spotifyNowRepeat")
        self.repeat_button.setCheckable(True)
        self.back_button = tv_button("‹ Back", "spotifyNowBack")

        self.shuffle_button.toggled.connect(self.shuffleToggled.emit)
        self.repeat_button.toggled.connect(self.repeatToggled.emit)
        self.previous_button.clicked.connect(self.previous.emit)
        self.play_button.clicked.connect(self.toggle.emit)
        self.next_button.clicked.connect(self.next.emit)
        self.queue_button.clicked.connect(self.queueRequested.emit)
        self.back_button.clicked.connect(self.back.emit)

        controls = QHBoxLayout()
        controls.setSpacing(18)
        controls.addStretch()
        for button in (
            self.shuffle_button, self.previous_button, self.play_button,
            self.next_button, self.queue_button, self.repeat_button,
        ):
            controls.addWidget(button)
        controls.addStretch()

        info = QVBoxLayout()
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(14)
        info.addWidget(self.title)
        info.addWidget(self.subtitle)
        info.addStretch()
        info.addWidget(self.progress)
        info.addLayout(times)
        info.addLayout(volume)
        info.addStretch()
        info.addWidget(self.device)
        info.addLayout(controls)
        info.addWidget(self.back_button, 0, Qt.AlignmentFlag.AlignLeft)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(48, 36, 48, 36)
        layout.setSpacing(54)
        layout.addWidget(self.art)
        layout.addLayout(info, 1)
        self.loader = loader
        self._apply_style()

    def _apply_style(self):
        self.setStyleSheet(
            f"""
            QWidget#spotifyNowPlaying {{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
                    stop:0 {SPOTIFY_SURFACE}, stop:0.6 {SPOTIFY_BLACK}, stop:1 {SPOTIFY_CARD});
            }}
            QLabel#spotifyNowTitle {{
                color: {TEXT}; font-size: 48px; font-weight: 900; letter-spacing: -1px;
            }}
            QLabel#spotifyNowArtist {{
                color: {MUTED}; font-size: 24px;
            }}
            QLabel#spotifyNowDevice, QLabel#spotifyNowTime {{
                color: {MUTED}; font-size: 16px;
            }}
            QSlider#spotifyNowProgress::groove:horizontal {{
                height: 6px; background: #4D4D4D; border-radius: 3px;
            }}
            QSlider#spotifyNowProgress::sub-page:horizontal {{
                background: {TEXT}; border-radius: 3px;
            }}
            QSlider#spotifyNowProgress::handle:horizontal {{
                width: 14px; margin: -5px 0; border-radius: 7px;
                background: {TEXT};
            }}
            QSlider#spotifyNowProgress:focus::handle:horizontal {{
                background: {ACCENT};
            }}
            QSlider#spotifyNowVolume::groove:horizontal {{
                height: 6px; background: #4D4D4D; border-radius: 3px;
            }}
            QSlider#spotifyNowVolume::handle:horizontal {{
                width: 16px; margin: -6px 0; border-radius: 8px;
                background: {TEXT};
            }}
            QSlider#spotifyNowVolume:focus::handle:horizontal {{
                background: {ACCENT};
            }}
            QPushButton#spotifyNowShuffle, QPushButton#spotifyNowRepeat {{
                background: transparent; color: {MUTED};
                border: 3px solid rgba(255,255,255,35); border-radius: 32px;
                padding: 0 26px; font-size: 17px; font-weight: 800;
            }}
            QPushButton#spotifyNowShuffle:checked,
            QPushButton#spotifyNowRepeat:checked {{
                background: rgba(29,185,84,28); color: {ACCENT};
                border: 3px solid {ACCENT};
            }}
            QPushButton#spotifyNowPrevious, QPushButton#spotifyNowNext,
            QPushButton#spotifyNowQueue, QPushButton#spotifyNowBack {{
                background: {SPOTIFY_CARD}; color: {TEXT};
                border: 3px solid rgba(255,255,255,35); border-radius: 32px;
                padding: 0 26px; font-size: 17px; font-weight: 800;
            }}
            QPushButton#spotifyNowPlay {{
                background: {ACCENT}; color: {SPOTIFY_BLACK};
                border: 3px solid transparent; border-radius: 36px;
                padding: 0 34px; font-size: 20px; font-weight: 900;
            }}
            QPushButton#spotifyNowPlay:hover {{ background: {ACCENT_LIGHT}; }}
            QPushButton#spotifyNowShuffle:focus, QPushButton#spotifyNowPrevious:focus,
            QPushButton#spotifyNowNext:focus, QPushButton#spotifyNowRepeat:focus,
            QPushButton#spotifyNowBack:focus {{
                background: {SPOTIFY_CARD_HOVER}; color: {TEXT};
                border: 3px solid {FOCUS};
            }}
            QPushButton#spotifyNowPlay:focus {{
                background: {ACCENT_LIGHT}; border: 3px solid {FOCUS}; color: {SPOTIFY_BLACK};
            }}
            """
        )

    def set_track(self, item, is_playing=False):
        self.title.setText(item.title if item else "Nothing playing")
        self.subtitle.setText(
            item.metadata_text() if item else "Choose something from your library"
        )
        self.play_button.setText("❚❚  Pause" if is_playing else "▶  Play")
        image_url = item.image_url if item else ""
        self.loader.load(
            image_url, self.art, 380,
            item.title if item else "Spotify", item.accent if item else ACCENT,
        )

    def set_progress(self, position_ms, duration_ms):
        duration = max(1, int(duration_ms or 0))
        position = max(0, min(duration, int(position_ms or 0)))
        self._duration_ms = int(duration_ms or 0)
        self._setting_progress = True
        self.progress.setEnabled(self._duration_ms > 0)
        self.progress.setValue(int(position * 1000 / duration))
        self._setting_progress = False
        self.elapsed.setText(_format_time(position))
        self.duration.setText(_format_time(duration))

    def _progress_changed(self, value):
        if self._setting_progress:
            return
        preview = int(self._duration_ms * value / self.progress.maximum())
        self.elapsed.setText(_format_time(preview))
        self._seek_timer.start()

    def _commit_seek(self):
        if self._duration_ms > 0 and not self.progress.isSliderDown():
            position = int(
                self._duration_ms * self.progress.value() / self.progress.maximum()
            )
            self.seekRequested.emit(position)

    def set_volume(self, percent, supported=True):
        percent = max(0, min(100, int(percent)))
        self._setting_volume = True
        self.volume_slider.setValue(percent)
        self._setting_volume = False
        self.volume_slider.setEnabled(supported)
        self.volume_label.setText(
            f"Volume {percent}%" if supported else "Volume unavailable"
        )

    def _volume_changed(self, percent):
        if self._setting_volume:
            return
        self.volume_label.setText(f"Volume {percent}%")
        self._volume_timer.start()

    def _commit_volume(self):
        if not self._setting_volume and not self.volume_slider.isSliderDown():
            self.volumeRequested.emit(self.volume_slider.value())

    def set_device(self, name):
        self.device.setText(f"Playing on {name}" if name else "No playback device selected")

    def set_preview(self):
        """Compatibility name for the explicit no-playback-data state."""
        self.device.setText("Sign in to Spotify for playback information")

    def set_indicators(self, shuffle=None, repeat=None):
        if shuffle is not None:
            self.shuffle_button.setChecked(bool(shuffle))
        if repeat is not None:
            self.repeat_button.setChecked(bool(repeat))

    def focus_order(self):
        return [
            self.progress, self.shuffle_button, self.previous_button, self.play_button,
            self.next_button, self.queue_button, self.repeat_button,
            self.volume_slider, self.back_button,
        ]


class QueuePage(QWidget):
    """Current and upcoming tracks returned by Spotify's playback queue API."""

    back = Signal()
    refresh = Signal()
    trackActivated = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("spotifyQueue")
        self.title = QLabel("Your queue")
        self.title.setObjectName("spotifyQueueTitle")
        self.status = QLabel("Sign in to view your Spotify queue.")
        self.status.setObjectName("spotifyQueueStatus")
        self.status.setWordWrap(True)
        self.tracks = QListWidget()
        self.tracks.setObjectName("spotifyQueueTracks")
        self.tracks.itemActivated.connect(self._activate)
        self.back_button = tv_button("‹ Back", "spotifyQueueBack")
        self.refresh_button = tv_button("Refresh Queue", "spotifyQueueRefresh")
        self.back_button.clicked.connect(self.back.emit)
        self.refresh_button.clicked.connect(self.refresh.emit)

        actions = QHBoxLayout()
        actions.addWidget(self.back_button)
        actions.addWidget(self.refresh_button)
        actions.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(44, 32, 44, 40)
        layout.setSpacing(18)
        layout.addWidget(self.title)
        layout.addWidget(self.status)
        layout.addWidget(self.tracks, 1)
        layout.addLayout(actions)
        self.setStyleSheet(
            f"""
            QWidget#spotifyQueue {{ background: {SPOTIFY_BLACK}; }}
            QLabel#spotifyQueueTitle {{
                color: {TEXT}; font-size: 40px; font-weight: 900;
            }}
            QLabel#spotifyQueueStatus {{
                color: {MUTED}; font-size: 18px;
            }}
            QListWidget#spotifyQueueTracks {{
                background: {SPOTIFY_SURFACE}; color: {TEXT};
                border: 0; border-radius: 12px; padding: 12px;
                font-size: 20px;
            }}
            QListWidget#spotifyQueueTracks::item {{
                padding: 14px; border-radius: 8px;
            }}
            QListWidget#spotifyQueueTracks::item:selected {{
                background: {SPOTIFY_CARD_HOVER}; border: 2px solid {FOCUS};
            }}
            """
        )

    def set_queue(self, current, upcoming):
        self.tracks.clear()
        if current is not None:
            row = QListWidgetItem(f"NOW PLAYING  ·  {current.title} — {current.artist}")
            row.setFlags(row.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self.tracks.addItem(row)
        for index, track in enumerate(upcoming, 1):
            row = QListWidgetItem(
                f"{index:>2}.  {track.title} — {track.artist or 'Unknown artist'}"
            )
            row.setData(Qt.ItemDataRole.UserRole, track)
            self.tracks.addItem(row)
        self.status.setText(
            f"{len(upcoming)} upcoming track(s) from Spotify."
            if upcoming else "Spotify's queue is empty."
        )
        if upcoming:
            self.tracks.setCurrentRow(1 if current is not None else 0)

    def set_error(self, message):
        self.tracks.clear()
        self.status.setText(message)

    def _activate(self, row):
        track = row.data(Qt.ItemDataRole.UserRole)
        if track is not None:
            self.trackActivated.emit(track)


class SpotifySettingsPage(QWidget):
    """Consumer-facing in-app connection screen."""

    signIn = Signal()
    signOut = Signal()
    refreshDevices = Signal()
    nowPlaying = Signal()
    webView = Signal()
    deviceSelected = Signal(str)
    back = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("spotifySettings")
        self.status = QLabel("Checking Spotify connection…")
        self.status.setObjectName("spotifySettingsStatus")
        self.status.setWordWrap(True)
        self.playback_status = QLabel("")
        self.playback_status.setObjectName("spotifySettingsPlayback")
        self.playback_status.setWordWrap(True)

        self.sign_in_button = tv_button("Sign In", "spotifySettingsSignIn", self.signIn.emit)
        self.sign_out_button = tv_button("Sign Out", "spotifySettingsSignOut", self.signOut.emit)
        self.refresh_button = tv_button("Refresh Devices", "spotifySettingsRefresh", self.refreshDevices.emit)
        self.now_button = tv_button("Now Playing", "spotifySettingsNow", self.nowPlaying.emit)
        self.web_button = tv_button("TV Web View", "spotifySettingsWeb", self.webView.emit)
        self.back_button = tv_button("‹ Back", "spotifySettingsBack", self.back.emit)
        buttons = QHBoxLayout()
        for button in (
            self.sign_in_button, self.sign_out_button, self.refresh_button,
            self.now_button, self.web_button, self.back_button,
        ):
            buttons.addWidget(button)
        buttons.addStretch()
        self.web_hint = QLabel(
            "The TV Web View uses the same real Spotify data and Connect controls "
            "in a couch-friendly web layout. Remote navigation stays available."
        )
        self.web_hint.setObjectName("spotifySettingsWebHint")
        self.web_hint.setWordWrap(True)

        self.devices_list = QListWidget()
        self.devices_list.setObjectName("spotifyDevices")
        self.devices_list.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.devices_list.itemActivated.connect(self._device_activated)

        column = QVBoxLayout(self)
        column.setContentsMargins(48, 40, 48, 40)
        column.setSpacing(18)
        column.addWidget(self.status)
        column.addLayout(buttons)
        column.addWidget(self.web_hint)
        column.addWidget(self.playback_status)
        column.addWidget(self.devices_list, 1)
        self._apply_style()
        self.set_signed_in(False)

    def _apply_style(self):
        self.setStyleSheet(
            f"""
            QWidget#spotifySettings {{ background: {BACKGROUND}; }}
            QLabel#spotifySettingsStatus {{
                color: {TEXT}; font-size: 30px; font-weight: 800;
            }}
            QLabel#spotifySettingsPlayback {{
                color: {MUTED}; font-size: 18px;
            }}
            QLabel#spotifySettingsWebHint {{
                color: {MUTED}; font-size: 16px;
            }}
            QPushButton#spotifySettingsRefresh, QPushButton#spotifySettingsNow,
            QPushButton#spotifySettingsWeb, QPushButton#spotifySettingsBack,
            QPushButton#spotifySettingsSignOut {{
                background: {SPOTIFY_CARD}; color: {TEXT};
                border: 3px solid rgba(255,255,255,35); border-radius: 32px;
                padding: 0 28px; font-size: 17px; font-weight: 800;
            }}
            QPushButton#spotifySettingsSignIn {{
                background: {ACCENT}; color: {SPOTIFY_BLACK};
                border: 3px solid transparent; border-radius: 32px;
                padding: 0 32px; font-size: 18px; font-weight: 900;
            }}
            QPushButton#spotifySettingsSignIn:hover {{ background: {ACCENT_LIGHT}; }}
            QPushButton#spotifySettingsSignIn:focus {{
                background: {ACCENT_LIGHT}; border: 3px solid {FOCUS}; color: {SPOTIFY_BLACK};
            }}
            QPushButton#spotifySettingsRefresh:focus, QPushButton#spotifySettingsNow:focus,
            QPushButton#spotifySettingsWeb:focus, QPushButton#spotifySettingsBack:focus,
            QPushButton#spotifySettingsSignOut:focus {{
                background: {SPOTIFY_CARD_HOVER}; border: 3px solid {FOCUS};
            }}
            QListWidget#spotifyDevices {{
                background: {SPOTIFY_SURFACE}; color: {TEXT}; border: 1px solid {SPOTIFY_BORDER};
                border-radius: 16px; font-size: 18px; padding: 8px;
            }}
            QListWidget#spotifyDevices::item {{ padding: 16px; border-radius: 12px; }}
            QListWidget#spotifyDevices::item:selected {{
                background: {SPOTIFY_CARD_HOVER}; border: 2px solid {ACCENT};
            }}
            """
        )

    def _device_activated(self, item):
        device_id = item.data(Qt.ItemDataRole.UserRole) or ""
        if device_id:
            self.deviceSelected.emit(device_id)

    def set_devices(self, devices, current_id=""):
        self.devices_list.clear()
        for device in devices:
            device_id = device.get("id", "")
            name = device.get("name", "Spotify device")
            kind = device.get("type", "")
            state = "Active" if device.get("is_active") else "Available"
            item = QListWidgetItem(f"{name} — {kind} ({state})")
            item.setData(Qt.ItemDataRole.UserRole, device_id)
            item.setSizeHint(QSize(10, 64))
            self.devices_list.addItem(item)
            if device_id == current_id:
                item.setSelected(True)

    def set_signed_in(self, signed_in):
        signed_in = bool(signed_in)
        self.sign_in_button.setVisible(not signed_in)
        self.sign_out_button.setVisible(signed_in)
        self.refresh_button.setEnabled(signed_in)
        self.now_button.setEnabled(signed_in)
        self.web_button.setEnabled(signed_in)


def _format_time(milliseconds):
    seconds = max(0, int(milliseconds or 0)) // 1000
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"
