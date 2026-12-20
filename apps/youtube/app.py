import urllib.parse
from html import escape

import shiboken6

from PySide6.QtCore import QPersistentModelIndex, Qt, QPropertyAnimation, QTimer, QUrl
from PySide6.QtGui import QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest
from PySide6.QtWidgets import (
    QGraphicsOpacityEffect, QHBoxLayout, QListWidget, QListWidgetItem,
    QStackedWidget, QTextBrowser, QWidget,
)

from apps.base_app import BaseApp
from apps.youtube import mock_data
from apps.youtube.ui import (
    RED, ArtworkLoader, HomePage, SearchPage, Sidebar, VideoDetailsPage,
    YouTubePlayer,
)
from core.api import APIIntegrations
from core.ui_feedback import show_info, show_warning
from core.config import load_config
from core.tv_ui import MediaItem
from core.profile_manager import profile_config
from core.theme import get_theme, qcolor

EMBED_PREFIX = "https://www.youtube-nocookie.com/embed/"


class App(BaseApp):
    """TV-first YouTube shell; API and playback logic stay in this coordinator."""

    def __init__(self, profile_manager=None):
        super().__init__("YouTube - MiddleTV")
        self.setObjectName("youtubeApp")
        self.profile_manager = profile_manager
        self.net = QNetworkAccessManager(self)
        self.api = APIIntegrations(self, profile_manager=profile_manager)
        self.results = []
        self._results_generation = 0
        self._search_generation = 0
        self._api_task = None
        self._page_history = []
        self._current_page = None
        self._card_index = {}
        self._page_fade = None
        self._selected = None
        self._build()
        self._load_preview()
        self._update_status()

    # ---- Construction -----------------------------------------------------
    def _build(self):
        self.setStyleSheet("QWidget#youtubeApp { background: #07090D; }")
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.sidebar = Sidebar()
        self.sidebar.setMinimumWidth(240)
        self.sidebar.setMaximumWidth(300)
        self.loader = ArtworkLoader(self)

        self.home_page = HomePage(self.loader)
        self.search_page = SearchPage()
        self.detail_page = VideoDetailsPage(self.loader)
        self.player = YouTubePlayer()
        self.player.renderProcessTerminated.connect(self._player_process_terminated)
        self.player.setHtml(self._player_placeholder("Select a video to play"))

        # Compatibility handles for integration tests, diagnostics and legacy
        # views. They stay hidden behind the TV interface.
        self.query = self.search_page.query
        self.search_button = self.search_page.button
        self.list = QListWidget(self)
        self.list.hide()
        self.details = QTextBrowser(self)
        self.details.hide()

        self.stack = QStackedWidget()
        self.players = QStackedWidget()
        self.pages = {
            "home": self.home_page,
            "search": self.search_page,
            "watch": self.players,
            "settings": QWidget(self),
        }
        self.players.addWidget(self.detail_page)
        self.players.addWidget(self.player)
        for page in self.pages.values():
            self.stack.addWidget(page)
        outer.addWidget(self.sidebar)
        outer.addWidget(self.stack, 1)

        self._connect_ui()
        self._show_page("home", push=False)

    def _connect_ui(self):
        self.sidebar.navigate.connect(self._open_section)
        self.home_page.cardActivated.connect(self._activate_video)
        self.home_page.heroPlay.connect(self._play_video)
        self.home_page.navigation.connect(self._move_shelf)
        self.search_page.submitted.connect(self.search)
        self.detail_page.play.connect(self._play_video)
        self.detail_page.stop.connect(self.stop_playback)
        self.player.urlChanged.connect(self._player_url_changed)

    def _open_section(self, section):
        if section == "home":
            self._load_preview()
        if section == "search":
            self._show_page(section)
            QTimer.singleShot(0, self.search_page.focus_input)
            return
        if section == "settings":
            show_info(
                self, "YouTube Settings",
                f"Status: {self._status_text()}\n\n"
                "Search and playback credentials are managed in MiddleTV Settings.",
            )
            self._go_back()
            return
        self._show_page(section)

    def _show_page(self, name, push=True):
        page = self.pages.get(name)
        if page is None:
            return
        if push and self._current_page and self._current_page != name:
            self._page_history.append(self._current_page)
        self.stack.setCurrentWidget(page)
        self._current_page = name
        is_section = name in ("home", "search", "settings")
        self.sidebar.setVisible(is_section)
        if is_section:
            self.sidebar.set_active(name)

        effect = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(effect)
        animation = QPropertyAnimation(effect, b"opacity", page)
        animation.setDuration(160)
        animation.setStartValue(0.72)
        animation.setEndValue(1.0)
        animation.start()
        self._page_fade = animation

        if name == "home":
            QTimer.singleShot(0, self.focus_home)
        elif name == "watch":
            QTimer.singleShot(0, self.detail_page.play_button.setFocus)

    def focus_home(self):
        if not shiboken6.isValid(self):
            return
        shelf = self.home_page.shelves.get("trending")
        if shelf is not None and shiboken6.isValid(shelf) and shelf.cards:
            shelf.focus_card(0)

    def _go_back(self):
        self.handle_back()

    def handle_back(self):
        if self.player.url().toString().startswith(EMBED_PREFIX):
            self.stop_playback()
            self.players.setCurrentWidget(self.detail_page)
            self._current_page = "watch"
            return True
        if self._page_history:
            previous = self._page_history.pop()
            self._show_page(previous, push=False)
            return True
        self.close()
        return True

    # ---- Home/content -----------------------------------------------------
    def _text(self, value):
        return str(value or "")

    def _video_item(self, entry):
        thumb = (
            ((entry.get("snippet") or {}).get("thumbnails") or {})
            .get("medium", {})
            .get("url", "")
        )
        snippet = entry.get("snippet") or {}
        vid = ((entry.get("id") or {}).get("videoId")) or entry.get("id", "")
        return MediaItem(
            uri=f"youtube://video/{vid}",
            type="video",
            title=self._text(snippet.get("title") or entry.get("title")) or "Video",
            subtitle=self._text(snippet.get("channelTitle") or entry.get("channel")),
            description=self._text(snippet.get("description") or entry.get("description")),
            image_url=self._text(thumb or entry.get("thumb")),
            accent=RED,
            glyph="▶",
            artist=self._text(snippet.get("channelTitle") or entry.get("channel")),
            extra={"Channel": self._text(snippet.get("channelTitle") or entry.get("channel"))},
            source="youtube",
            raw=entry,
        )

    def _load_preview(self):
        shelves = mock_data.preview_shelves()
        mapping = {shelf["key"]: shelf["items"] for shelf in shelves}
        mapping["results"] = []
        self.home_page.set_shelves(mapping)
        self.home_page.set_featured(mock_data.featured())
        self.sidebar.set_status("Preview content · Search connects to YouTube")

    # ---- Search -----------------------------------------------------------
    def _status_text(self):
        key = profile_config(manager=self.profile_manager).get("youtube_api_key", "").strip()
        return "Ready" if key else "Setup needed in Settings"

    def _update_status(self):
        status = self._status_text()
        self.sidebar.set_status(
            "Ready · YouTube connected" if status == "Ready"
            else "Preview content · Setup in Settings"
        )

    def search(self, query=None):
        key = profile_config(manager=self.profile_manager).get("youtube_api_key", "").strip()
        self._update_status()
        q = (query if query is not None else self.query.text()).strip()
        if not q:
            return
        if not key:
            show_info(
                self, "YouTube",
                "YouTube needs to be set up in Settings before you can search.",
            )
            return
        self.query.setText(q)
        params = {
            "part": "snippet", "type": "video", "maxResults": 12,
            "q": q, "safeSearch": "moderate",
        }
        self.search_page.set_busy(True)
        self.sidebar.set_status("Searching…")
        self._search_generation += 1
        generation = self._search_generation
        self._api_task = self.api.request_async(
            "youtube", "search", params=params,
            on_success=lambda data, g=generation: self._show_results(data, g),
            on_error=lambda error, g=generation: self._search_failed(error, g),
        )

    def _search_failed(self, error, generation=None):
        if generation is not None and generation != self._search_generation:
            return
        self.search_page.set_busy(False)
        self._update_status()
        show_warning(self, "YouTube Search", f"Search failed.\n\n{error}")

    def _show_results(self, data, generation=None):
        if generation is not None and generation != self._search_generation:
            return
        self.search_page.set_busy(False)
        self._update_status()
        self._results_generation += 1
        self.results = []
        self.list.clear()
        items = []
        for entry in data.get("items", []):
            video = self._video_item(entry)
            if not video.raw.get("id") and not video.uri.startswith("youtube://video/"):
                continue
            self.results.append(video.raw)
            items.append(video)
            legacy = QListWidgetItem(f"{video.title}\n{video.subtitle}")
            legacy.setData(Qt.UserRole, {
                "id": video.raw.get("id") or {},
                "title": video.title,
                "channel": video.subtitle,
                "description": video.description,
                "thumb": video.image_url,
            })
            legacy.setToolTip(video.description)
            self.list.addItem(legacy)
            if video.image_url:
                self._load_thumb(legacy, video.image_url, self._results_generation)
        self.home_page.set_shelves({"results": items})
        self.home_page.set_featured(items[0] if items else None)
        self._show_page("home")

    def _load_thumb(self, item, url, generation):
        reply = self.net.get(QNetworkRequest(QUrl(url)))
        index = QPersistentModelIndex(self.list.indexFromItem(item))

        def done():
            data = bytes(reply.readAll())
            pixmap = QPixmap()
            pixmap.loadFromData(data)
            if generation == self._results_generation and index.isValid() and not pixmap.isNull():
                current = self.list.item(index.row())
                if current is not None:
                    current.setIcon(
                        pixmap.scaled(
                            320, 180,
                            Qt.AspectRatioMode.KeepAspectRatio,
                            Qt.TransformationMode.SmoothTransformation,
                        )
                    )
            reply.deleteLater()

        reply.finished.connect(done)

    def show_details(self, item):
        entry = item.data(Qt.UserRole) or {}
        self.details.setPlainText(
            f"{entry.get('title', '')}\n\n"
            f"Channel: {entry.get('channel', '')}\n\n"
            f"{entry.get('description', '')}\n\n"
            f"Video ID: {entry.get('id', '')}"
        )

    # ---- Playback ---------------------------------------------------------
    def _activate_video(self, item):
        self._selected = item
        self.detail_page.set_item(item)
        self.detail_page.set_status("")
        self.players.setCurrentWidget(self.detail_page)
        self._show_page("watch")

    def _play_video(self, item):
        self._selected = item
        self.detail_page.set_item(item)
        self.detail_page.set_status("")
        self.players.setCurrentWidget(self.player)
        self._show_page("watch", push=False)
        # YouTube direct media extraction is not assumed; use the official
        # privacy-enhanced embed in QtWebEngine.
        vid = (item.raw.get("id") or {}).get("videoId") or item.raw.get("id", "")
        self.player.setUrl(
            QUrl(f"{EMBED_PREFIX}{urllib.parse.quote(str(vid))}?autoplay=1&rel=0")
        )

    def _player_url_changed(self, url):
        pass

    def _player_process_terminated(self, *_):
        self.sidebar.set_status("Video player stopped unexpectedly")
        self.detail_page.set_status(
            "The embedded video renderer stopped. Search results are still available; "
            "reopen a video or restart MiddleTV if playback does not recover."
        )

    def stop_playback(self):
        self.player.setHtml(self._player_placeholder("Playback stopped"))
        self.detail_page.set_status("Playback stopped.")
        self.players.setCurrentWidget(self.detail_page)
        self._current_page = "watch"

    @staticmethod
    def _player_placeholder(message):
        config = load_config()
        theme = get_theme(config.get("ui_theme", "modern"), config.get("accent_color"))
        background = qcolor(theme["panel_strong"])
        return (
            "<html><body style='margin:0;display:grid;place-items:center;"
            f"height:100vh;background:{background.name()};color:{theme['text']};"
            f"font-family:{theme['font'] or 'sans-serif'};font-size:22px'>"
            f"{escape(message)}</body></html>"
        )

    # ---- Navigation -------------------------------------------------------
    def _move_shelf(self, key):
        if isinstance(key, tuple) and len(key) == 2:
            shelf_key, direction = key
        elif isinstance(key, dict):
            shelf_key, direction = key.get("shelf"), key.get("direction")
        else:
            shelf_key, direction = None, key
        shelves = self.home_page.shelves
        if shelf_key not in shelves:
            focused = self.window().focusWidget() if self.window() else None
            shelf_key = next(
                (name for name, shelf in shelves.items()
                 if any(card is focused or card.isAncestorOf(focused) for card in shelf.cards)),
                "trending",
            )
        shelf = shelves.get(shelf_key)
        if shelf is None or not shelf.cards:
            return
        current = shelf.index_of_focused()
        if direction == Qt.Key.Key_Left:
            shelf.focus_card(current - 1, scroll=False)
            return
        if direction == Qt.Key.Key_Right:
            shelf.focus_card(current + 1)
            return
        order = [key for key in shelves if shelves[key].cards]
        index = order.index(shelf_key)
        if direction == Qt.Key.Key_Down:
            index = min(index + 1, len(order) - 1)
        elif direction == Qt.Key.Key_Up:
            index = max(index - 1, 0)
        target = order[index]
        stored = self._card_index.get(target, 0)
        self.home_page.scroll.ensureWidgetVisible(shelves[target], 0, 0)
        shelves[target].focus_card(stored if direction == Qt.Key.Key_Down else 0)
