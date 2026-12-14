"""Embedded TV-first Spotify web experience for MiddleTV.

The HTML/CSS/JS assets live in ``apps/spotify/web``. Python remains the source
of truth: this bridge delegates every token read, data request and playback
command to the existing Spotify coordinator. The web layer therefore cannot
fabricate metadata or bypass Spotify Connect, and the native TV screens remain
available as the fallback path.

Playback on this TV is offered through Spotify's Web Playback SDK, but it is
strictly capability-checked. Many QtWebEngine builds do not provide the
EME/Widevine support the SDK needs; when initialization fails the UI reports
that plainly and keeps using Spotify Connect.
"""

from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QColor
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QVBoxLayout, QWidget

from core.profile_manager import profile_config
from core.tv_ui import BACKGROUND, MediaItem, format_duration

WEB_DIR = Path(__file__).resolve().parent / "web"
INDEX_FILE = WEB_DIR / "index.html"

# Spotify's /search endpoint caps this value at 10. The native coordinator uses
# the same limit, but keep a local copy so importing this module cannot loop
# through the coordinator's module.
SPOTIFY_SEARCH_LIMIT = 10

TYPE_LABELS = {
    "track": "Track",
    "album": "Album",
    "playlist": "Playlist",
    "artist": "Artist",
}


def _json(value):
    return json.dumps(value, ensure_ascii=False)


def _parse_object(value):
    try:
        parsed = json.loads(value or "{}")
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def item_to_dict(item):
    """Serialize a real MediaItem for the web UI without losing metadata."""
    if item is None:
        return None
    duration = item.duration or format_duration(item.duration_ms)
    metadata = [
        {"label": str(label), "value": str(value)}
        for label, value in item.metadata_pairs()
    ]
    return {
        "uri": item.uri or "",
        "type": item.type or "playlist",
        "type_label": TYPE_LABELS.get(item.type, "Item"),
        "title": item.title or "Unknown",
        "subtitle": item.subtitle or "",
        "description": item.description or "",
        "image_url": item.image_url or "",
        "accent": item.accent or "",
        "glyph": item.glyph or "",
        "duration": duration,
        "duration_ms": int(item.duration_ms or 0),
        "track_number": int(item.track_number or 0),
        "artist": item.artist or "",
        "album": item.album or "",
        "release_date": item.release_date or "",
        "owner": item.owner or "",
        "total_items": int(item.total_items or 0),
        "explicit": bool(item.explicit),
        "popularity": int(item.popularity or 0),
        "external_url": item.external_url or "",
        "source": item.source or "",
        "metadata": metadata,
    }


def _shelf_to_dict(key, shelf):
    return {
        "key": key,
        "title": shelf.title_label.text(),
        "subtitle": shelf.subtitle_label.text(),
        "items": [item_to_dict(card.item) for card in shelf.cards],
    }


def _device_name(app):
    device_id = getattr(app, "device_id", "") or ""
    for device in getattr(app, "devices", []) or []:
        if isinstance(device, dict) and device.get("id") == device_id:
            return device.get("name") or device_id
    return device_id


def build_now(app):
    now_page = getattr(app, "now_page", None)
    track = getattr(app, "current_track", None)
    page_title = now_page.title.text() if now_page is not None else ""
    page_subtitle = now_page.subtitle.text() if now_page is not None else ""
    device_text = now_page.device.text() if now_page is not None else ""
    return {
        "title": (track.title if track is not None else "") or page_title,
        "subtitle": (
            track.metadata_text() if track is not None else ""
        ) or page_subtitle,
        "image_url": track.image_url if track is not None else "",
        "uri": track.uri if track is not None else "",
        "type": track.type if track is not None else "",
        "is_playing": bool(getattr(app, "is_playing", False)),
        "device": _device_name(app),
        "device_text": device_text,
        "position_ms": int(getattr(app, "position_ms", 0) or 0),
        "duration_ms": int(getattr(app, "duration_ms", 0) or 0),
        "volume": int(getattr(app, "volume", 0) or 0),
        "shuffle": bool(getattr(app, "shuffle", False)),
        "repeat": bool(getattr(app, "repeat", False)),
    }


def build_snapshot(app):
    """Build the JSON-ready state the embedded page renders."""
    home = getattr(app, "home_page", None)
    library = getattr(app, "library_page", None)
    sidebar = getattr(app, "sidebar", None)
    settings = getattr(app, "settings_page", None)
    try:
        configured = bool(
            profile_config(manager=getattr(app, "profile_manager", None)).get(
                "spotify_client_id", ""
            )
        )
    except Exception:
        configured = False

    hero = None
    shelves = []
    if home is not None:
        hero_banner = home.hero
        hero = {
            "item": item_to_dict(hero_banner.item),
            "kicker": hero_banner.kicker.text(),
            "title": hero_banner.title.text(),
            "description": hero_banner.description.text(),
            "playable": hero_banner.item is not None
            and hero_banner.play_button.isEnabled(),
        }
        for key in home.SHELF_ORDER:
            shelf = home.shelves.get(key)
            if shelf is not None:
                shelves.append(_shelf_to_dict(key, shelf))

    library_shelves = []
    if library is not None:
        for key, shelf in library.shelves.items():
            library_shelves.append(_shelf_to_dict(key, shelf))

    return {
        "connected": bool(getattr(app, "tokens", {}).get("access_token")),
        "client_id_configured": configured,
        "status": sidebar.status.text() if sidebar is not None else "",
        "settings_status": settings.status.text() if settings is not None else "",
        "data_status": getattr(app, "data_status_text", ""),
        "hero": hero,
        "shelves": shelves,
        "library": library_shelves,
        "now": build_now(app),
        "devices": [
            device
            for device in getattr(app, "devices", []) or []
            if isinstance(device, dict)
        ],
    }


class SpotifyWebBridge(QObject):
    """Narrow QWebChannel contract for the local Spotify web page."""

    dataChanged = Signal(str)
    searchResults = Signal(str)
    searchFailed = Signal(str)
    detailLoading = Signal()
    detailReady = Signal(str)
    detailFailed = Signal(str)
    playbackChanged = Signal(str)
    playbackFailed = Signal(str)
    requestFailed = Signal(str)
    webPlayerStatus = Signal(str)
    requestBack = Signal()

    def __init__(self, coordinator, parent=None):
        super().__init__(parent)
        self.coordinator = coordinator

    # ---- State -----------------------------------------------------------
    def push_snapshot(self):
        self.dataChanged.emit(_json(build_snapshot(self.coordinator)))

    @Slot(result=str)
    def snapshot(self):
        return _json(build_snapshot(self.coordinator))

    @Slot(result=str)
    def playbackState(self):
        return _json(build_now(self.coordinator))

    @Slot(result=str)
    def accessToken(self):
        # The Web Playback SDK needs the short-lived access token in memory.
        # Refresh tokens never leave the Python process.
        return str(self.coordinator.tokens.get("access_token") or "")

    @Slot(str)
    def reportWebPlayerStatus(self, message):
        self.webPlayerStatus.emit(str(message or ""))

    # ---- Search and detail ----------------------------------------------
    @Slot(str)
    def search(self, query):
        query = str(query or "").strip()
        if not query:
            self.searchFailed.emit("Type something to search real Spotify music.")
            return
        if not self.coordinator.tokens.get("access_token"):
            self.searchFailed.emit("Sign in to Spotify to search real music.")
            return
        self.coordinator.last_search_query = query
        self.coordinator._api_silent(
            "/search",
            {
                "q": query,
                "type": "track,playlist,album",
                "limit": SPOTIFY_SEARCH_LIMIT,
            },
            on_success=self._search_received,
            on_error=self._search_failed,
        )

    def _search_received(self, data):
        items = self.coordinator._search_items(data)
        self.searchResults.emit(_json([item_to_dict(item) for item in items]))

    def _search_failed(self, error):
        self.coordinator.last_search_error = {
            "message": str(error),
            "status": self.coordinator.api.last_status,
            "body": self.coordinator.api.last_response_body,
            "url": self.coordinator.api.last_url,
        }
        self.searchFailed.emit(
            "Spotify search failed; no substitute results are shown."
        )

    @Slot(str)
    def openDetail(self, payload):
        item = _parse_object(payload)
        if not item:
            self.detailFailed.emit("That item is unavailable.")
            return
        kind = item.get("type") or "playlist"
        uri = item.get("uri") or ""
        if kind == "track":
            self.detailReady.emit(_json({"item": item, "tracks": [item]}))
            return
        if not self.coordinator.tokens.get("access_token"):
            self.detailFailed.emit("Sign in to Spotify for the real track list.")
            return
        item_id = uri.split(":")[-1] if uri else ""
        if not item_id:
            self.detailFailed.emit("Spotify did not provide an item ID for this card.")
            return
        self.coordinator._selected = {
            "type": kind,
            "item": {"name": item.get("title", ""), "uri": uri},
        }
        self.detailLoading.emit()
        if kind == "playlist":
            self.coordinator._api_silent(
                f"/playlists/{item_id}",
                {"limit": 50},
                on_success=lambda data: self._detail_received(data, item, kind),
                on_error=lambda error: self._detail_failed(error, item),
            )
        elif kind == "album":
            self.coordinator._api_silent(
                f"/albums/{item_id}",
                on_success=lambda data: self._detail_received(data, item, kind),
                on_error=lambda error: self._detail_failed(error, item),
            )
        else:
            self.detailReady.emit(_json({"item": item, "tracks": []}))

    def _detail_received(self, data, item, kind):
        data = data if isinstance(data, dict) else {}
        if kind == "playlist":
            entries = self.coordinator._objects(
                (data.get("tracks") or {}).get("items")
            )
            tracks = [
                self.coordinator._track_item(entry.get("track") or {})
                for entry in entries
            ]
            updated = self.coordinator._playlist_item(data)
        else:
            entries = self.coordinator._objects(
                (data.get("tracks") or {}).get("items")
            )
            tracks = [self.coordinator._track_item(entry) for entry in entries]
            updated = self.coordinator._album_item(data)
        status = (
            "Track list from Spotify."
            if tracks
            else "Spotify returned no tracks for this item."
        )
        self.detailReady.emit(
            _json(
                {
                    "item": item_to_dict(updated),
                    "tracks": [item_to_dict(track) for track in tracks],
                    "status": status,
                }
            )
        )

    def _detail_failed(self, error, item):
        self.coordinator.last_home_error = {
            "section": "web_detail",
            "message": str(error),
            "status": self.coordinator.api.last_status,
            "body": self.coordinator.api.last_response_body,
            "uri": item.get("uri", ""),
        }
        self.detailFailed.emit(
            "Spotify request failed; no substitute track list is shown."
        )

    # ---- Playback --------------------------------------------------------
    def _require_token(self):
        if not self.coordinator.tokens.get("access_token"):
            self.playbackFailed.emit(
                "Sign in to Spotify to control playback."
            )
            return False
        return True

    def _media_item(self, payload):
        kind = payload.get("type") or "playlist"
        return MediaItem(
            uri=payload.get("uri") or "",
            type=kind,
            title=payload.get("title") or "",
            subtitle=payload.get("subtitle") or "",
            description=payload.get("description") or "",
            image_url=payload.get("image_url") or "",
            artist=payload.get("artist") or "",
            album=payload.get("album") or "",
            duration_ms=int(payload.get("duration_ms") or 0),
            duration=payload.get("duration") or "",
            release_date=payload.get("release_date") or "",
            owner=payload.get("owner") or "",
            total_items=int(payload.get("total_items") or 0),
            explicit=bool(payload.get("explicit")),
            source="spotify",
            raw={
                "name": payload.get("title") or "",
                "uri": payload.get("uri") or "",
            },
        )

    @Slot(str)
    def playItem(self, payload):
        item = _parse_object(payload)
        uri = str(item.get("uri") or "")
        if not uri.startswith("spotify:"):
            self.playbackFailed.emit("That item does not contain a Spotify URI.")
            return
        if not self._require_token():
            return
        kind = item.get("type") or "playlist"
        self.coordinator._selected = {
            "type": kind,
            "item": {"name": item.get("title", ""), "uri": uri},
        }
        self.coordinator.current_track = (
            self._media_item(item) if kind == "track" else None
        )
        if bool(item.get("shuffle")):
            self.coordinator.shuffle = True
            self.coordinator._player(
                "/me/player/shuffle",
                params={"state": "true"},
                on_success=lambda data: self.coordinator.play_selected(),
                on_error=self.coordinator._player_error,
            )
        else:
            self.coordinator.play_selected()
        self.playbackChanged.emit(_json(build_now(self.coordinator)))

    @Slot(str)
    def transport(self, action):
        if not self._require_token():
            return
        action = str(action or "")
        if action == "toggle":
            self.coordinator._toggle_playback()
        elif action == "play":
            self.coordinator.resume()
        elif action == "pause":
            self.coordinator.pause()
        elif action == "next":
            self.coordinator.next_track()
        elif action == "previous":
            self.coordinator.previous_track()
        elif action == "refresh":
            self.coordinator.refresh_playback()
        self.playbackChanged.emit(_json(build_now(self.coordinator)))

    @Slot(int)
    def seek(self, position_ms):
        if not self._require_token():
            return
        self.coordinator._player(
            "/me/player/seek",
            params={"position_ms": max(0, int(position_ms or 0))},
        )

    @Slot()
    def refreshData(self):
        """Reload real account data and playback state for the web screen."""
        if not self._require_token():
            return
        self.coordinator._remote_home_loaded = False
        self.coordinator._remote_library_loaded = False
        self.coordinator._saved_albums_loaded = False
        self.coordinator._saved_tracks_loaded = False
        self.coordinator._refresh_remote_home()
        self.coordinator._refresh_remote_library()
        self.coordinator.load_devices()
        self.coordinator.refresh_playback()
        self.push_snapshot()

    @Slot(int)
    def setVolume(self, percent):
        if not self._require_token():
            return
        self.coordinator.set_volume(percent)

    @Slot(bool)
    def setShuffle(self, enabled):
        if not self._require_token():
            return
        self.coordinator._set_shuffle(bool(enabled))

    @Slot(bool)
    def setRepeat(self, enabled):
        if not self._require_token():
            return
        self.coordinator._set_repeat(bool(enabled))

    @Slot(str)
    def selectDevice(self, device_id):
        if not self._require_token():
            return
        self.coordinator.select_device_by_id(str(device_id or ""))

    @Slot()
    def refreshDevices(self):
        if not self._require_token():
            return
        self.coordinator.load_devices()

    @Slot()
    def signIn(self):
        self.coordinator.sign_in()

    # ---- Optional in-TV Web Playback SDK --------------------------------
    @Slot(str)
    def transferToWebPlayer(self, device_id):
        if not self._require_token() or not device_id:
            return
        self.coordinator.device_id = str(device_id)
        self.coordinator._api(
            "/me/player",
            method="PUT",
            body={"device_ids": [str(device_id)], "play": False},
            on_success=lambda data: self._web_player_ready(str(device_id)),
            on_error=self.coordinator._player_error,
        )

    def _web_player_ready(self, device_id):
        self.coordinator.device_id = device_id
        self.webPlayerStatus.emit("Connected to this TV as a Spotify player.")
        self.coordinator.refresh_playback()

    @Slot(str, str)
    def playOnWebPlayer(self, device_id, payload):
        if not self._require_token() or not device_id:
            return
        item = _parse_object(payload)
        uri = str(item.get("uri") or "")
        if not uri.startswith("spotify:"):
            self.playbackFailed.emit("That item does not contain a Spotify URI.")
            return
        kind = item.get("type") or "playlist"
        body = {"uris": [uri]} if kind == "track" else {"context_uri": uri}
        self.coordinator._selected = {
            "type": kind,
            "item": {"name": item.get("title", ""), "uri": uri},
        }
        self.coordinator.current_track = (
            self._media_item(item) if kind == "track" else None
        )
        self.coordinator.device_id = str(device_id)
        self.coordinator._api(
            "/me/player/play",
            {"device_id": str(device_id)},
            method="PUT",
            body=body,
            on_success=self.coordinator._playback_ok,
            on_error=self.coordinator._player_error,
        )
        self.playbackChanged.emit(_json(build_now(self.coordinator)))

    # ---- Navigation ------------------------------------------------------
    @Slot()
    def nativeView(self):
        self.requestBack.emit()

    @Slot()
    def close(self):
        self.requestBack.emit()


class _LocalSpotifyPage(QWebEnginePage):
    """Block top-level navigation away from the bundled local experience."""

    def acceptNavigationRequest(self, url, navigation_type, is_main_frame):
        if not is_main_frame:
            return True
        return url.scheme() in ("file", "qrc", "about", "data")


class SpotifyWebExperience(QWidget):
    """Qt host for the bundled Spotify web application."""

    closed = Signal()

    def __init__(self, coordinator, parent=None):
        super().__init__(parent)
        self.setObjectName("spotifyWebExperience")
        self.coordinator = coordinator
        self.bridge = SpotifyWebBridge(coordinator, self)
        self.bridge.requestBack.connect(self.closed.emit)

        self.view = QWebEngineView(self)
        page = _LocalSpotifyPage(self.view)
        page.setBackgroundColor(QColor(BACKGROUND))
        self.view.setPage(page)

        settings = self.view.settings()
        settings.setAttribute(
            QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True
        )
        settings.setAttribute(
            QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True
        )
        settings.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, False)
        settings.setAttribute(
            QWebEngineSettings.WebAttribute.Accelerated2dCanvasEnabled, False
        )
        gesture_attribute = getattr(
            QWebEngineSettings.WebAttribute, "PlaybackRequiresUserGesture", None
        )
        if gesture_attribute is not None:
            # The TV remote supplies the gesture; do not block Connect or SDK
            # playback just because it did not arrive through a mouse click.
            settings.setAttribute(gesture_attribute, False)

        self.channel = QWebChannel(page)
        self.channel.registerObject("middleSpotify", self.bridge)
        page.setWebChannel(self.channel)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.view)
        self.view.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.view.setUrl(QUrl.fromLocalFile(str(INDEX_FILE)))

    def focus_view(self):
        self.view.setFocus()

    def run_back(self):
        # The page returns "handled" after closing an internal layer or asking
        # Python to leave; "close" means there is nothing left to close.
        self.view.page().runJavaScript(
            "window.middleSpotifyBack ? window.middleSpotifyBack() : 'close';",
            lambda result: self.closed.emit() if result == "close" else None,
        )

    def push_snapshot(self):
        self.bridge.push_snapshot()
