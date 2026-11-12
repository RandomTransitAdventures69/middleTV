import urllib.parse
from html import escape
from PySide6.QtCore import QPersistentModelIndex, Qt, QUrl, QSize
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWidgets import (
    QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QListWidget, QListWidgetItem,
    QWidget, QTextBrowser, QMessageBox, QSplitter
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from apps.base_app import BaseApp
from core.api import APIIntegrations
from core.config import load_config
from core.theme import get_theme


class App(BaseApp):
    def __init__(self):
        super().__init__("YouTube - MiddleTV")
        self.net = QNetworkAccessManager(self)
        self.api = APIIntegrations(self)
        self.results = []
        self._results_generation = 0
        self._build()
        self._update_status()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(10)
        header = QHBoxLayout()
        title = QLabel("YouTube")
        title.setStyleSheet("font-size: 34px; font-weight: 700;")
        self.status = QLabel()
        self.status.setObjectName("muted")
        header.addWidget(title); header.addStretch(); header.addWidget(self.status)
        root.addLayout(header)

        search = QHBoxLayout()
        self.query = QLineEdit(); self.query.setPlaceholderText("Search YouTube"); self.query.setMinimumHeight(52)
        self.query.returnPressed.connect(self.search)
        self.search_button = QPushButton("Search"); self.search_button.setMinimumHeight(52); self.search_button.clicked.connect(self.search)
        search.addWidget(self.query, 1); search.addWidget(self.search_button)
        root.addLayout(search)

        split = QSplitter(Qt.Horizontal)
        self.list = QListWidget()
        self.list.setIconSize(QSize(320, 180))
        self.list.setSpacing(8)
        self.list.itemActivated.connect(self.open_selected)
        self.list.itemClicked.connect(self.show_details)
        split.addWidget(self.list)

        right = QWidget(); r = QVBoxLayout(right); r.setContentsMargins(8, 0, 0, 0)
        self.details = QTextBrowser(); self.details.setOpenExternalLinks(False)
        self.player = QWebEngineView(); self.player.setMinimumHeight(260)
        self.player.settings().setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, False)
        self.player.settings().setAttribute(QWebEngineSettings.WebAttribute.Accelerated2dCanvasEnabled, False)
        self.player.renderProcessTerminated.connect(self._player_process_terminated)
        self.player.setHtml(self._player_placeholder("Select a video to play"))
        controls = QHBoxLayout()
        play = QPushButton("Play"); play.clicked.connect(self.open_selected)
        stop = QPushButton("Stop"); stop.clicked.connect(self.stop_playback)
        for b in (play, stop): b.setMinimumHeight(48); controls.addWidget(b)
        r.addWidget(self.player, 2); r.addLayout(controls); r.addWidget(self.details, 1)
        split.addWidget(right)
        split.setSizes([520, 680])
        root.addWidget(split, 1)

        self.details.setHtml("<p>Configure a YouTube Data API key in Settings &gt; Integrations, then search for videos.</p>")
        self.query.setFocus()

    def _update_status(self):
        key = load_config().get("youtube_api_key", "").strip()
        self.status.setText("API configured" if key else "API key not configured (Settings > Integrations)")

    def search(self):
        key = load_config().get("youtube_api_key", "").strip()
        self._update_status()
        if not key:
            QMessageBox.information(self, "YouTube", "Add a YouTube Data API key in Settings > Integrations.")
            return
        q = self.query.text().strip()
        if not q:
            return
        params = {
            "part": "snippet",
            "type": "video",
            "maxResults": 12,
            "q": q,
            "safeSearch": "moderate",
        }
        self.search_button.setEnabled(False)
        self.status.setText("Searching…")
        self._api_task = self.api.request_async(
            "youtube",
            "search",
            params=params,
            on_success=self._show_results,
            on_error=self._search_failed,
        )

    def _search_failed(self, error):
        self.search_button.setEnabled(True)
        self._update_status()
        QMessageBox.warning(self, "YouTube Search", f"Search failed.\n\n{error}")

    def _show_results(self, data):
        self.search_button.setEnabled(True)
        self._update_status()
        self._results_generation += 1
        self.list.clear(); self.results = []
        for item in data.get("items", []):
            vid = (((item.get("id") or {}).get("videoId")) or "")
            sn = item.get("snippet") or {}
            if not vid:
                continue
            title = sn.get("title", "Video")
            channel = sn.get("channelTitle", "")
            desc = sn.get("description", "")
            thumb = (((sn.get("thumbnails") or {}).get("medium") or {}).get("url")) or ""
            entry = {"id": vid, "title": title, "channel": channel, "description": desc, "thumb": thumb}
            self.results.append(entry)
            li = QListWidgetItem(f"{title}\n{channel}")
            li.setData(Qt.UserRole, entry)
            li.setToolTip(desc)
            self.list.addItem(li)
            if thumb:
                self._load_thumb(li, thumb, self._results_generation)
        if not self.results:
            self.details.setHtml("<p>No results.</p>")

    def _load_thumb(self, item, url, generation):
        req = QNetworkRequest(QUrl(url))
        reply = self.net.get(req)
        index = QPersistentModelIndex(self.list.indexFromItem(item))

        def done():
            data = bytes(reply.readAll())
            px = QPixmap(); px.loadFromData(data)
            if generation == self._results_generation and index.isValid() and not px.isNull():
                current = self.list.item(index.row())
                if current is not None:
                    current.setIcon(px.scaled(320, 180, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            reply.deleteLater()

        reply.finished.connect(done)

    def _player_process_terminated(self, *_):
        self.status.setText("Video player stopped unexpectedly")
        self.details.setPlainText(
            "The embedded video renderer stopped. Search results are still available; "
            "reopen a video or restart MiddleTV if playback does not recover."
        )

    def stop_playback(self):
        self.player.setHtml(self._player_placeholder("Playback stopped"))
        self.details.setPlainText("Playback stopped.")

    @staticmethod
    def _player_placeholder(message):
        config = load_config()
        theme = get_theme(config.get("ui_theme", "modern"), config.get("accent_color"))
        background = QColor(theme["panel_strong"])
        return (
            "<html><body style='margin:0;display:grid;place-items:center;"
            f"height:100vh;background:{background.name()};color:{theme['text']};"
            f"font-family:{theme['font'] or 'sans-serif'};font-size:22px'>"
            f"{escape(message)}</body></html>"
        )

    def show_details(self, item):
        entry = item.data(Qt.UserRole) or {}
        self.details.setPlainText(
            f"{entry.get('title', '')}\n\n"
            f"Channel: {entry.get('channel', '')}\n\n"
            f"{entry.get('description', '')}\n\n"
            f"Video ID: {entry.get('id', '')}"
        )

    def open_selected(self):
        item = self.list.currentItem()
        if not item:
            return
        entry = item.data(Qt.UserRole) or {}
        vid = entry.get("id")
        if not vid:
            return
        self.show_details(item)
        # YouTube direct media extraction is not assumed; use the official embed player in QtWebEngine.
        embed = QUrl(f"https://www.youtube-nocookie.com/embed/{urllib.parse.quote(vid)}?autoplay=1&rel=0")
        self.player.setUrl(embed)

    def handle_back(self):
        if self.player.url().toString().startswith("https://www.youtube-nocookie.com/embed/"):
            self.stop_playback()
            self.list.setFocus()
            return True
        self.close(); return True
