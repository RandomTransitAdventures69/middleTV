"""TV-first YouTube screens for MiddleTV.

Presentation only: this module never calls the YouTube API and never embeds a
player. The coordinator supplies items and handles all high-level actions.
"""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
    QSizePolicy, QVBoxLayout, QWidget,
)

from core.tv_ui import (
    ACCENT, BACKGROUND, FOCUS, MUTED, PANEL, PANEL_SOFT, TEXT,
    ArtworkLoader, ContentShelf as BaseContentShelf, MediaItem,
    TVSidebar, tv_button,
)

RED = "#FF3B30"


class Sidebar(TVSidebar):
    SECTIONS = (
        ("home", "Home", "⌂"),
        ("search", "Search", "⌕"),
        ("library", "Watch Later", "▤"),
        ("settings", "Settings", "⚙"),
    )

    def __init__(self, parent=None):
        super().__init__(
            self.SECTIONS, prefix="youtube", logo="YouTube", logo_sub="TV",
            parent=parent,
        )
        self.setStyleSheet(self.styleSheet().replace("color: #6EC1FF;", f"color: {RED};"))


class Shelf(BaseContentShelf):
    def __init__(self, key, title, loader, subtitle="", card_size=220, art_size=(320, 180), parent=None):
        super().__init__(
            key, title, loader, subtitle, card_size,
            prefix="youtube", art_size=art_size, parent=parent,
        )


class FeaturedBanner(QFrame):
    play = Signal(object)

    def __init__(self, loader, parent=None):
        super().__init__(parent)
        self.item = None
        self.setObjectName("youtubeHero")
        self.setMinimumHeight(350)
        self.loader = loader
        self.art = QLabel()
        self.art.setFixedSize(400, 225)
        self.art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.kicker = QLabel("FEATURED VIDEO")
        self.kicker.setObjectName("youtubeHeroKicker")
        self.title = QLabel("Featured for you")
        self.title.setObjectName("youtubeHeroTitle")
        self.title.setWordWrap(True)
        self.description = QLabel("")
        self.description.setObjectName("youtubeHeroDescription")
        self.description.setWordWrap(True)
        self.play_button = tv_button("▶  Play", "youtubeHeroPlay", self._emit)
        actions = QHBoxLayout()
        actions.addWidget(self.play_button)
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
        self.setStyleSheet(
            f"""
            QFrame#youtubeHero {{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
                    stop:0 #2A0B0D, stop:0.55 #12090B, stop:1 {BACKGROUND});
                border: 1px solid rgba(255,59,48,48); border-radius: 24px;
            }}
            QLabel#youtubeHeroKicker {{ color: {RED}; font-size: 15px; font-weight: 800;
                letter-spacing: 2px; }}
            QLabel#youtubeHeroTitle {{ color: {TEXT}; font-size: 38px; font-weight: 800; }}
            QLabel#youtubeHeroDescription {{ color: {MUTED}; font-size: 18px; }}
            QPushButton#youtubeHeroPlay {{ background: {RED}; color: white; border-radius: 28px;
                padding: 0 38px; font-size: 19px; font-weight: 800; }}
            QPushButton#youtubeHeroPlay:focus {{ border: 3px solid {FOCUS}; }}
            """
        )

    def set_item(self, item):
        self.item = item
        self.title.setText(item.title or "Featured for you")
        self.description.setText(item.description or item.subtitle)
        self.loader.load(item.image_url, self.art, 400, item.title, item.accent, height=225)

    def _emit(self):
        if self.item is not None:
            self.play.emit(self.item)


class HomePage(QWidget):
    cardActivated = Signal(object)
    heroPlay = Signal(object)
    navigation = Signal(object)
    SHELF_ORDER = ("trending", "music", "explore", "results")
    SHELF_TITLES = {
        "trending": ("Trending Now", "Popular with TV viewers"),
        "music": ("Music Mixes", "Songs and live sessions"),
        "explore": ("Explore", "Ideas, clips and moments"),
        "results": ("Search Results", "Choose a video to watch"),
    }

    def __init__(self, loader, parent=None):
        super().__init__(parent)
        self.setObjectName("youtubeHome")
        self.hero = FeaturedBanner(loader)
        self.hero.play.connect(self.heroPlay.emit)
        self.shelves = {}
        for key in self.SHELF_ORDER:
            title, subtitle = self.SHELF_TITLES[key]
            shelf = Shelf(key, title, loader, subtitle)
            shelf.activated.connect(self.cardActivated.emit)
            shelf.navigation.connect(self.navigation.emit)
            self.shelves[key] = shelf
        self.viewport = QWidget()
        layout = QVBoxLayout(self.viewport)
        layout.setContentsMargins(30, 22, 30, 30)
        layout.setSpacing(12)
        layout.addWidget(self.hero)
        for key in self.SHELF_ORDER:
            layout.addWidget(self.shelves[key])
        layout.addStretch()
        self.scroll = QScrollArea()
        self.scroll.setObjectName("youtubeScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.viewport)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.scroll)
        self.setStyleSheet("QWidget#youtubeHome { background: transparent; }")

    def set_shelves(self, mapping):
        for key, items in mapping.items():
            if key in self.shelves:
                self.shelves[key].set_items(items)
                self.shelves[key].setVisible(bool(items))

    def set_featured(self, item):
        self.hero.setVisible(item is not None)
        if item is not None:
            self.hero.set_item(item)


class SearchPage(QWidget):
    submitted = Signal(str)
    navigation = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("youtubeSearchPage")
        title = QLabel("Find something to watch")
        title.setObjectName("youtubePageTitle")
        hint = QLabel("Search by video, channel, topic or moment.")
        hint.setObjectName("youtubePageHint")
        self.query = QLineEdit()
        self.query.setObjectName("youtubeSearchInput")
        self.query.setPlaceholderText("Search YouTube")
        self.query.setMinimumHeight(64)
        self.query.returnPressed.connect(self._submit)
        self.button = tv_button("Search", "youtubeSearchButton", self._submit)
        button = self.button
        row = QHBoxLayout()
        row.addWidget(self.query, 1)
        row.addWidget(button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(48, 44, 48, 44)
        layout.setSpacing(18)
        layout.addWidget(title)
        layout.addWidget(hint)
        layout.addLayout(row)
        layout.addStretch()
        self.setStyleSheet(
            f"""
            QLabel#youtubePageTitle {{ color: {TEXT}; font-size: 38px; font-weight: 800; }}
            QLabel#youtubePageHint {{ color: {MUTED}; font-size: 18px; }}
            QLineEdit#youtubeSearchInput {{ background: {PANEL_SOFT}; color: {TEXT};
                border: 2px solid rgba(255,255,255,36); border-radius: 16px;
                padding: 0 20px; font-size: 20px; }}
            QLineEdit#youtubeSearchInput:focus {{ border: 3px solid {FOCUS}; }}
            """
        )

    def set_busy(self, busy):
        self.button.setEnabled(not busy)
        self.button.setText("Searching…" if busy else "Search")

    def _submit(self):
        text = self.query.text().strip()
        if text:
            self.submitted.emit(text)

    def focus_input(self):
        self.query.setFocus()


class VideoDetailsPage(QWidget):
    play = Signal(object)
    stop = Signal()
    navigation = Signal(object)

    def __init__(self, loader, parent=None):
        super().__init__(parent)
        self.setObjectName("youtubeVideoPage")
        self.item = None
        self.art = QLabel()
        self.art.setFixedSize(560, 315)
        self.art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.loader = loader
        self.title = QLabel("Select a video")
        self.title.setObjectName("youtubeVideoTitle")
        self.title.setWordWrap(True)
        self.channel = QLabel("")
        self.channel.setObjectName("youtubeVideoChannel")
        self.description = QLabel("")
        self.description.setObjectName("youtubeVideoDescription")
        self.description.setWordWrap(True)
        self.status = QLabel("")
        self.status.setObjectName("youtubeVideoStatus")
        self.play_button = tv_button("▶  Play", "youtubePlayButton", self._play)
        self.stop_button = tv_button("■  Stop", "youtubeStopButton", self.stop.emit)
        actions = QHBoxLayout()
        actions.addWidget(self.play_button)
        actions.addWidget(self.stop_button)
        actions.addStretch()
        info = QVBoxLayout()
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(14)
        info.addWidget(self.title)
        info.addWidget(self.channel)
        info.addWidget(self.description)
        info.addWidget(self.status)
        info.addStretch()
        info.addLayout(actions)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(32, 30, 32, 30)
        layout.setSpacing(30)
        layout.addWidget(self.art)
        layout.addLayout(info, 1)
        self.setStyleSheet(
            f"""
            QLabel#youtubeVideoTitle {{ color: {TEXT}; font-size: 32px; font-weight: 800; }}
            QLabel#youtubeVideoChannel {{ color: {RED}; font-size: 20px; font-weight: 700; }}
            QLabel#youtubeVideoDescription {{ color: {MUTED}; font-size: 16px; }}
            QLabel#youtubeVideoStatus {{ color: {FOCUS}; font-size: 15px; }}
            QPushButton#youtubePlayButton {{ background: {RED}; color: white; border-radius: 28px;
                padding: 0 34px; font-size: 18px; font-weight: 800; }}
            QPushButton#youtubeStopButton {{ background: {PANEL_SOFT}; color: {TEXT}; border-radius: 28px;
                padding: 0 34px; font-size: 18px; font-weight: 800; }}
            QPushButton:focus {{ border: 3px solid {FOCUS}; }}
            """
        )

    def set_item(self, item):
        self.item = item
        if item is None:
            self.title.setText("Select a video")
            self.channel.setText("")
            self.description.setText("Choose a video from the home shelves or search results.")
            self.art.clear()
            return
        self.title.setText(item.title or "Video")
        self.channel.setText(item.subtitle or "")
        self.description.setText(item.description or "")
        self.loader.load(item.image_url, self.art, 560, item.title, item.accent, height=315)

    def set_status(self, text):
        self.status.setText(text)

    def _play(self):
        if self.item is not None:
            self.play.emit(self.item)


class YouTubePlayer(QWebEngineView):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("youtubePlayer")
        settings = self.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.Accelerated2dCanvasEnabled, False)
        self.setMinimumHeight(260)
        policy = self.sizePolicy()
        policy.setVerticalPolicy(QSizePolicy.Policy.Expanding)
        self.setSizePolicy(policy)
