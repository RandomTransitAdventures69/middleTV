import base64
import hashlib
import json
import os
import secrets
import time
import urllib.parse
import webbrowser
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer

import shiboken6
from PySide6.QtCore import Qt, QPropertyAnimation, QTimer
from PySide6.QtWidgets import (
    QApplication, QGraphicsOpacityEffect, QHBoxLayout, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QSlider, QStackedWidget, QTextBrowser,
)
from apps.base_app import BaseApp
from apps.spotify.ui import (
    ACCENT, BACKGROUND, ArtworkLoader, DetailPage, HomePage, LibraryPage,
    MediaItem, NowPlayingPage, QueuePage, SearchPage, SpotifySettingsPage, Sidebar,
)
from core.api import APIIntegrations, Service
from core.config import CONFIG_DIR
from core.profile_manager import profile_config
from core.tv_ui import format_duration

try:
    import keyring
except Exception:
    keyring = None

SPOTIFY_AUTH = "https://accounts.spotify.com/authorize"
SPOTIFY_TOKEN = "https://accounts.spotify.com/api/token"
SPOTIFY_API = "https://api.spotify.com/v1"
REDIRECT_URI = "http://127.0.0.1:8765/callback"
# Spotify's /search endpoint caps `limit` at 10. Higher values return
# HTTP 400 "Invalid limit" even though other Web API endpoints allow more.
SPOTIFY_SEARCH_LIMIT = 10
SCOPES = (
    "user-read-private user-read-email playlist-read-private "
    "playlist-read-collaborative user-library-read user-read-playback-state "
    "user-read-recently-played user-modify-playback-state"
)


def _token_path():
    return CONFIG_DIR / "spotify_tokens.json"


def _valid_tokens(value):
    return value if isinstance(value, dict) else {}


def _save_tokens(tokens):
    if keyring is not None:
        try:
            keyring.set_password("MiddleTV", "spotify_tokens", json.dumps(tokens))
            if _token_path().exists():
                _token_path().unlink()
            return
        except Exception:
            pass
    path = _token_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as f:
        json.dump(tokens, f, indent=2)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _load_tokens():
    if keyring is not None:
        try:
            raw = keyring.get_password("MiddleTV", "spotify_tokens")
            if raw:
                return _valid_tokens(json.loads(raw))
        except Exception:
            pass
    try:
        with open(_token_path(), "r", encoding="utf-8") as f:
            return _valid_tokens(json.load(f))
    except Exception:
        return {}


class _CallbackHandler(BaseHTTPRequestHandler):
    result = {}

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/callback":
            self.send_response(404); self.end_headers(); return
        params = urllib.parse.parse_qs(parsed.query)
        _CallbackHandler.result = {k: v[0] for k, v in params.items()}
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<h2>MiddleTV Spotify sign-in complete.</h2><p>You can close this window and return to MiddleTV.</p>")

    def log_message(self, format, *args):
        return


class App(BaseApp):
    """TV-first Spotify shell; API and playback logic stay in this coordinator."""

    def __init__(self, profile_manager=None):
        super().__init__("Spotify - MiddleTV")
        self.setObjectName("spotifyApp")
        self.profile_manager = profile_manager
        self.tokens = _load_tokens()
        self._oauth_server = None
        self._oauth_state = ""
        self._oauth_verifier = ""
        self._oauth_client_id = ""
        self._oauth_deadline = 0
        self._token_refresh_in_progress = False
        self._token_refresh_waiters = []
        # Spotify Connect state. MiddleTV controls playback on a device the
        # user already has signed in to Spotify; it never decodes audio.
        self.devices = []
        self.device_id = ""
        self.volume = 50
        self._selected = None
        self._pending_device_id = ""
        self.current_track = None
        self.is_playing = False
        self.shuffle = False
        self.repeat = False
        self.position_ms = 0
        self.duration_ms = 0
        self._playback_timer = QTimer(self)
        self._playback_timer.setInterval(15000)
        self._playback_timer.timeout.connect(self.refresh_playback)
        self._progress_timer = QTimer(self)
        self._progress_timer.setInterval(1000)
        self._progress_timer.timeout.connect(self._tick_playback_progress)
        self._page_history = []
        self._current_page = None
        self._card_index = {}
        self._page_fade = None
        # The embedded web experience is created on demand so the native TV UI
        # and its tests never pay for QtWebEngine unless the user opens it.
        self._web_page = None
        self._web_bridge = None
        self._remote_home_loaded = False
        self._remote_library_loaded = False
        self._saved_albums_loaded = False
        self._saved_tracks_loaded = False
        self._saved_albums_payload = None
        self._saved_tracks_payload = None
        self._home_successes = set()
        self._home_failures = set()
        self.data_status_text = ""
        self.last_home_error = {}
        self.last_search_query = ""
        self.last_search_error = {}
        self.last_token_refresh_error = {}
        self.last_playback_error = {}
        self.last_queue_error = {}
        self.last_auth_error = {}

        self.api = APIIntegrations(self, profile_manager=profile_manager)
        self.api.register("spotify_auth", Service(SPOTIFY_TOKEN))
        self.api.register("spotify_api", Service(SPOTIFY_API))
        self._build()
        self._load_home()
        self.refresh_status()
        # Fetch real data on the next event-loop turn. Construction itself still
        # performs no network requests, but a signed-in user never has to wait
        # for a manual navigation before real Spotify data is requested.
        QTimer.singleShot(0, self._prepare_remote_data)

    # ---- Construction ----------------------------------------------------
    def _build(self):
        self.setStyleSheet(f"QWidget#spotifyApp {{ background: {BACKGROUND}; }}")
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.sidebar = Sidebar()
        self.sidebar.setMinimumWidth(240)
        self.sidebar.setMaximumWidth(300)
        self.loader = ArtworkLoader(self)

        self.home_page = HomePage(self.loader)
        self.search_page = SearchPage(self.loader)
        self.library_page = LibraryPage(self.loader)
        self.detail_page = DetailPage(self.loader)
        self.now_page = NowPlayingPage(self.loader)
        self.queue_page = QueuePage()
        self.settings_page = SpotifySettingsPage()

        # Compatibility handles for existing integrations and diagnostics.
        self.query = self.search_page.query
        self.devices_list = self.settings_page.devices_list
        self.playback_status = self.settings_page.playback_status
        self.list = QListWidget(self)
        self.list.hide()
        self.details = QTextBrowser(self)
        self.details.hide()

        self.stack = QStackedWidget()
        self.pages = {
            "home": self.home_page,
            "search": self.search_page,
            "library": self.library_page,
            "settings": self.settings_page,
            "detail": self.detail_page,
            "now_playing": self.now_page,
            "queue": self.queue_page,
        }
        for page in self.pages.values():
            self.stack.addWidget(page)

        outer.addWidget(self.sidebar)
        outer.addWidget(self.stack, 1)
        self._connect_ui()
        self._show_page("home", push=False)

    def _connect_ui(self):
        self.sidebar.navigate.connect(self._open_section)
        self.home_page.cardActivated.connect(self._activate_media)
        self.home_page.heroPlay.connect(self._play_media)
        self.home_page.navigation.connect(self._move_shelf)
        self.search_page.cardActivated.connect(self._activate_media)
        self.search_page.searchRequested.connect(self.search)
        self.search_page.navigation.connect(self._move_shelf)
        self.library_page.cardActivated.connect(self._activate_media)
        self.library_page.navigation.connect(self._move_shelf)

        self.detail_page.back.connect(self._go_back)
        self.detail_page.play.connect(lambda item: self._play_media(item, False))
        self.detail_page.shuffle.connect(lambda item: self._play_media(item, True))
        self.detail_page.trackActivated.connect(self._play_media)

        self.now_page.back.connect(self._go_back)
        self.now_page.toggle.connect(self._toggle_playback)
        self.now_page.previous.connect(self.previous_track)
        self.now_page.next.connect(self.next_track)
        self.now_page.queueRequested.connect(self._open_queue)
        self.now_page.seekRequested.connect(self.seek_to)
        self.now_page.volumeRequested.connect(self.set_volume)
        self.now_page.shuffleToggled.connect(self._set_shuffle)
        self.now_page.repeatToggled.connect(self._set_repeat)

        self.queue_page.back.connect(self._go_back)
        self.queue_page.refresh.connect(self.refresh_queue)
        self.queue_page.trackActivated.connect(self._play_queue_track)

        self.settings_page.signIn.connect(self.sign_in)
        self.settings_page.signOut.connect(self.sign_out)
        self.settings_page.refreshDevices.connect(self.load_devices)
        self.settings_page.nowPlaying.connect(self._open_now_playing)
        self.settings_page.webView.connect(self._open_web_view)
        self.settings_page.deviceSelected.connect(self.select_device_by_id)
        self.settings_page.back.connect(self._go_back)

    def _open_section(self, section):
        if section == "settings":
            self.refresh_status()
            if self.tokens.get("access_token"):
                self.load_devices()
            else:
                self.playback_status.setText(
                    "Sign in to load real Spotify data and control Spotify Connect."
                )
        if section == "home":
            self._refresh_remote_home()
        elif section == "library":
            self._refresh_remote_library()
        self._show_page(section)
        if section == "search":
            QTimer.singleShot(0, self.query.setFocus)

    def _show_page(self, name, push=True):
        page = self.pages.get(name)
        if page is None:
            return
        if push and self._current_page and self._current_page != name:
            self._page_history.append(self._current_page)
        self.stack.setCurrentWidget(page)
        self._current_page = name
        if name == "now_playing" and self.tokens.get("access_token"):
            self._playback_timer.start()
        else:
            self._playback_timer.stop()
        is_section = name in ("home", "search", "library", "settings")
        self.sidebar.setVisible(is_section)
        if is_section:
            self.sidebar.set_active(name)

        if name != "web":
            # QWebEngineView does not compose reliably under a Qt graphics
            # effect. Keep the fade on native pages and let the bundled page
            # perform its own CSS transition.
            effect = QGraphicsOpacityEffect(page)
            page.setGraphicsEffect(effect)
            animation = QPropertyAnimation(effect, b"opacity", page)
            animation.setDuration(160)
            animation.setStartValue(0.72)
            animation.setEndValue(1.0)
            animation.start()
            self._page_fade = animation

        if name == "home":
            QTimer.singleShot(0, self.home_page.first_card)
        elif name == "library":
            QTimer.singleShot(0, self.library_page.first_card)
        elif name == "detail":
            QTimer.singleShot(0, self.detail_page.tracks.setFocus)
        elif name == "now_playing":
            QTimer.singleShot(0, self.now_page.play_button.setFocus)
        elif name == "queue":
            QTimer.singleShot(0, self.queue_page.tracks.setFocus)

    def _go_back(self):
        self.handle_back()

    def handle_back(self):
        if self._current_page == "web" and self._web_page is not None:
            # Let the embedded experience close its own detail/search/now
            # page first. At its root it asks Python to return to Settings.
            self._web_page.run_back()
            return True
        if self._page_history:
            previous = self._page_history.pop()
            self._show_page(previous, push=False)
            return True
        return False

    def handle_backspace(self):
        if self._current_page == "web":
            # The focused web page owns text editing and its own Back edge.
            return False
        return super().handle_backspace()

    # ---- Embedded web experience ----------------------------------------
    def _web_active(self):
        return self._web_page is not None and self._current_page == "web"

    def _open_web_view(self):
        if self._web_page is None:
            from apps.spotify.webview import SpotifyWebExperience
            self._web_page = SpotifyWebExperience(self)
            self._web_page.closed.connect(self._close_web_view)
            self.stack.addWidget(self._web_page)
            self.pages["web"] = self._web_page
        self._web_bridge = getattr(self._web_page, "bridge", None)
        self._show_page("web")
        if not self._remote_home_loaded:
            self._refresh_remote_home()
        if self.tokens.get("access_token"):
            self.load_devices()
        self._notify_web()
        QTimer.singleShot(0, self._web_page.focus_view)

    def _close_web_view(self):
        self._show_page("settings", push=False)
        QTimer.singleShot(0, self.settings_page.setFocus)
        return True

    def _notify_web(self):
        bridge = self._web_bridge
        if bridge is None:
            return
        try:
            bridge.push_snapshot()
        except RuntimeError:
            # The web view was deleted between a network callback and this
            # notification; stop using the stale bridge.
            self._web_bridge = None

    # ---- Home data -------------------------------------------------------
    @staticmethod
    def _text(value):
        # Qt labels render plain text safely; escaping belongs only in the
        # legacy HTML detail renderer used by integrations and diagnostics.
        return str(value or "")

    @staticmethod
    def _objects(values):
        """Spotify search results may contain null entries; keep only objects."""
        return [value for value in (values or []) if isinstance(value, dict)]

    @classmethod
    def _artist_names(cls, obj):
        obj = obj if isinstance(obj, dict) else {}
        return ", ".join(
            cls._text(artist.get("name"))
            for artist in cls._objects(obj.get("artists"))
        )

    def _artist_item(self, obj):
        obj = obj if isinstance(obj, dict) else {}
        followers_obj = obj.get("followers")
        followers_obj = followers_obj if isinstance(followers_obj, dict) else {}
        followers = int(followers_obj.get("total") or 0)
        raw_genres = obj.get("genres")
        genres = [
            self._text(genre) for genre in raw_genres
            if genre
        ] if isinstance(raw_genres, list) else []
        description = " · ".join(genres)
        if followers:
            description = f"{description} · " if description else ""
            description += f"{followers:,} followers"
        return MediaItem(
            uri=self._text(obj.get("uri")),
            type="artist",
            title=self._text(obj.get("name")) or "Unknown",
            subtitle="Artist",
            description=description,
            image_url=self._image_url(obj),
            accent=ACCENT,
            artist=self._text(obj.get("name")),
            popularity=int(obj.get("popularity") or 0),
            external_url=self._external_url(obj),
            source="spotify",
            raw=obj,
        )

    def _image_url(self, obj):
        obj = obj if isinstance(obj, dict) else {}
        images = self._objects(obj.get("images"))
        if not images and isinstance(obj.get("album"), dict):
            images = self._objects(obj["album"].get("images"))
        for image in images:
            if image.get("url"):
                return image["url"]
        return ""

    @staticmethod
    def _external_url(obj):
        obj = obj if isinstance(obj, dict) else {}
        external_urls = obj.get("external_urls")
        if not isinstance(external_urls, dict):
            return ""
        return str(external_urls.get("spotify") or "")

    def _playlist_item(self, obj):
        """Map Spotify playlist JSON into a metadata-rich TV card."""
        obj = obj if isinstance(obj, dict) else {}
        owner_obj = obj.get("owner")
        owner_obj = owner_obj if isinstance(owner_obj, dict) else {}
        owner = self._text(owner_obj.get("display_name"))
        tracks_obj = obj.get("tracks")
        tracks_obj = tracks_obj if isinstance(tracks_obj, dict) else {}
        total = int(tracks_obj.get("total") or 0)
        subtitle = owner or "Unknown"
        if total:
            subtitle += f" · {total} songs"
        extra = {}
        if obj.get("public"):
            extra["Visibility"] = "Public"
        if obj.get("collaborative"):
            extra["Collaborative"] = "Yes"
        return MediaItem(
            uri=self._text(obj.get("uri")),
            type="playlist",
            title=self._text(obj.get("name")) or "Unknown",
            subtitle=self._text(subtitle),
            description=self._text(obj.get("description") or ""),
            image_url=self._image_url(obj),
            accent=ACCENT,
            owner=owner,
            total_items=total,
            external_url=self._external_url(obj),
            source="spotify",
            extra=extra,
            raw=obj,
        )

    def _album_item(self, obj):
        """Map Spotify album JSON, including artist, date and track count."""
        obj = obj if isinstance(obj, dict) else {}
        artists = self._artist_names(obj)
        release = self._text(obj.get("release_date"))
        total = int(obj.get("total_tracks") or 0)
        album_type = self._text(obj.get("album_type"))
        description_parts = []
        if release:
            description_parts.append(release)
        if total:
            description_parts.append(f"{total} tracks")
        if album_type:
            description_parts.append(album_type.title())
        extra = {}
        if obj.get("label"):
            extra["Label"] = self._text(obj["label"])
        popularity = int(obj.get("popularity") or 0)
        return MediaItem(
            uri=self._text(obj.get("uri")),
            type="album",
            title=self._text(obj.get("name")) or "Unknown",
            subtitle=self._text(artists or "Unknown"),
            description=self._text(" · ".join(description_parts)),
            image_url=self._image_url(obj),
            accent=ACCENT,
            artist=artists,
            album=self._text(obj.get("name")) or "Unknown",
            release_date=release,
            total_items=total,
            popularity=popularity,
            external_url=self._external_url(obj),
            source="spotify",
            extra=extra,
            raw=obj,
        )

    def _track_item(self, obj):
        """Map Spotify track JSON, including track, artist, album and duration."""
        obj = obj if isinstance(obj, dict) else {}
        artists = self._artist_names(obj)
        album_obj = obj.get("album")
        album_obj = album_obj if isinstance(album_obj, dict) else {}
        album = self._text(album_obj.get("name"))
        release = self._text(album_obj.get("release_date"))
        duration_ms = int(obj.get("duration_ms") or 0)
        duration = format_duration(duration_ms)
        explicit = bool(obj.get("explicit"))
        subtitle = artists or "Unknown"
        if album:
            subtitle += f" · {album}"
        description_parts = [part for part in (album, duration, "Explicit" if explicit else "") if part]
        return MediaItem(
            uri=self._text(obj.get("uri")),
            type="track",
            title=self._text(obj.get("name")) or "Unknown",
            subtitle=self._text(subtitle),
            description=self._text(" · ".join(description_parts)),
            image_url=self._image_url(obj),
            accent=ACCENT,
            duration_ms=duration_ms,
            duration=duration,
            track_number=int(obj.get("track_number") or 0),
            artist=artists,
            album=album,
            release_date=release,
            explicit=explicit,
            popularity=int(obj.get("popularity") or 0),
            external_url=self._external_url(obj),
            source="spotify",
            raw=obj,
        )

    def _api_silent(self, path, params=None, **kwargs):
        """Fetch real data without throwing sign-in dialogs at boot."""
        if not self.tokens.get("access_token"):
            return None
        return self._api(path, params, **kwargs)

    def _set_data_status(self, text):
        self.data_status_text = text
        self.home_page.set_data_status(text)
        self.library_page.set_data_status(text)
        self._update_sidebar_status()
        self._notify_web()

    def _update_sidebar_status(self):
        if not self.tokens.get("access_token"):
            self.sidebar.set_status("Not connected · no Spotify data")
        elif self._home_failures:
            self.sidebar.set_status("Connected · some Spotify data unavailable")
        elif self._home_successes or self._remote_library_loaded:
            self.sidebar.set_status("Connected · Spotify API data")
        else:
            self.sidebar.set_status("Connected · loading Spotify data")

    def _load_home(self):
        """Show explicit empty states until the Spotify API supplies data."""
        signed_in = bool(self.tokens.get("access_token"))
        message = (
            "Waiting for Spotify API data…"
            if signed_in else "Sign in to load real Spotify data."
        )
        self._set_data_status(message)
        self.home_page.hero.set_empty(
            "Waiting for Spotify" if signed_in else "Sign in to load Spotify",
            "Real playlists and artwork appear here only after Spotify responds.",
        )
        for key in self.home_page.SHELF_ORDER:
            self.home_page.set_shelf(key, [], status=message)
        for key in self.library_page.shelves:
            self.library_page.set_shelf(key, [], status=message)

    def _prepare_remote_data(self):
        """Refresh an expired access token before requesting real data."""
        # The startup timer is queued before the event loop runs. A window can
        # be closed before it fires, so never touch deleted Qt widgets.
        if not shiboken6.isValid(self):
            return
        if not self.tokens.get("access_token"):
            self._refresh_remote_home()
            return
        expires_at = float(self.tokens.get("expires_at") or 0)
        if expires_at > time.time() + 60:
            self._load_startup_data()
            return
        self._refresh_access_token(on_complete=self._load_startup_data)

    def _load_startup_data(self):
        self._refresh_remote_home()
        if self.tokens.get("access_token"):
            self.load_devices()
            self.refresh_playback()

    def _refresh_access_token(self, on_complete=None):
        if on_complete:
            self._token_refresh_waiters.append(on_complete)
        if self._token_refresh_in_progress:
            return None
        self._token_refresh_in_progress = True
        refresh_token = self.tokens.get("refresh_token")
        cfg = profile_config(manager=self.profile_manager)
        client_id = cfg.get("spotify_client_id", "").strip()
        if not refresh_token or not client_id:
            self._token_refresh_failed(
                "A Spotify refresh token and client ID are required to renew the session."
            )
            return None
        body = urllib.parse.urlencode({
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": client_id,
        }).encode()
        return self.api.request_async(
            "spotify_auth",
            method="POST",
            body=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=20,
            on_success=self._token_refreshed,
            on_error=self._token_refresh_failed,
        )

    def _token_refreshed(self, tokens, on_complete=None):
        if not isinstance(tokens, dict) or not tokens.get("access_token"):
            self._token_refresh_failed("The refresh response did not include an access token.")
            return
        merged = dict(self.tokens)
        merged.update(tokens)
        merged.setdefault("refresh_token", self.tokens.get("refresh_token", ""))
        merged["expires_at"] = time.time() + int(tokens.get("expires_in") or 3600)
        _save_tokens(merged)
        self.tokens = merged
        self.last_token_refresh_error = {}
        self.refresh_status()
        self._finish_token_refresh(on_complete)

    def _token_refresh_failed(self, error, on_complete=None):
        self.last_token_refresh_error = {
            "message": str(error),
            "status": self.api.last_status,
            "body": self.api.last_response_body,
        }
        self._finish_token_refresh(on_complete)

    def _finish_token_refresh(self, on_complete=None):
        if on_complete:
            self._token_refresh_waiters.append(on_complete)
        self._token_refresh_in_progress = False
        callbacks, self._token_refresh_waiters = self._token_refresh_waiters, []
        for callback in callbacks:
            callback()

    def _sync_data_status(self):
        """Recompute status after success/error fallbacks have updated state."""
        if self._home_failures:
            self._set_data_status("Some Spotify data unavailable — check connection.")
        elif self._home_successes or self._remote_library_loaded:
            self._set_data_status("Showing real Spotify data.")
        else:
            self._set_data_status("Loading real Spotify data…")

    def _mark_home_success(self, key):
        self._home_successes.add(key)
        self._home_failures.discard(key)
        self._sync_data_status()

    def _home_error(self, key, error):
        self._home_failures.add(key)
        self._home_successes.discard(key)
        self.last_home_error = {
            "section": key,
            "message": str(error),
            "status": self.api.last_status,
            "body": self.api.last_response_body,
        }
        message = "Spotify request failed; no substitute content is shown."
        if key == "featured":
            # A real saved playlist may already have become the hero. Never
            # replace real Spotify data with an error card.
            if self.home_page.hero.item is None:
                self.home_page.hero.set_empty("Featured playlist unavailable", message)
        else:
            self.home_page.set_shelf(key, [], status=message)
            if key == "playlists":
                self.home_page.set_shelf("made", [], status=message)
            elif key == "albums":
                self._load_saved_albums()
            elif key == "recommended":
                self._load_saved_tracks()
        self._sync_data_status()

    def _load_saved_albums(self):
        """Use the user's real saved albums when new releases are unavailable."""
        if self._saved_albums_loaded:
            if self._saved_albums_payload is not None:
                self._saved_albums_received(self._saved_albums_payload)
            return
        if not self.tokens.get("access_token"):
            return
        self._saved_albums_loaded = True
        self._api_silent(
            "/me/albums", {"limit": 50},
            on_success=self._saved_albums_received,
            on_error=self._saved_albums_error,
        )

    def _saved_albums_received(self, data):
        self._saved_albums_loaded = True
        self._saved_albums_payload = data
        items = [
            self._album_item(entry.get("album") or {})
            for entry in self._objects((data or {}).get("items"))
            if isinstance(entry.get("album") or {}, dict)
        ]
        status = (
            "Saved albums from Spotify."
            if items else "Spotify returned no saved albums."
        )
        self.library_page.set_shelf("albums", items, status=status)
        if "albums" in self._home_failures:
            self.home_page.rename_shelf("albums", "Saved Albums", status=status)
            self.home_page.set_shelf("albums", items, status=status)
            self._mark_home_success("albums")

    def _saved_albums_error(self, error):
        self.last_home_error = {
            "section": "albums.fallback",
            "message": str(error),
            "status": self.api.last_status,
            "body": self.api.last_response_body,
        }
        message = "Spotify request failed; no substitute content is shown."
        self.library_page.set_shelf("albums", [], status=message)
        if "albums" in self._home_failures:
            self.home_page.set_shelf("albums", [], status=message)

    def _load_saved_tracks(self):
        """Use the user's real saved tracks when recommendations are unavailable."""
        if self._saved_tracks_loaded:
            if self._saved_tracks_payload is not None:
                self._saved_tracks_received(self._saved_tracks_payload)
            return
        if not self.tokens.get("access_token"):
            return
        self._saved_tracks_loaded = True
        self._api_silent(
            "/me/tracks", {"limit": 50},
            on_success=self._saved_tracks_received,
            on_error=self._saved_tracks_error,
        )

    def _saved_tracks_received(self, data):
        self._saved_tracks_loaded = True
        self._saved_tracks_payload = data
        items = [
            self._track_item(entry.get("track") or {})
            for entry in self._objects((data or {}).get("items"))
            if isinstance(entry.get("track") or {}, dict)
        ]
        status = (
            "Saved tracks from Spotify."
            if items else "Spotify returned no saved tracks."
        )
        self.library_page.set_shelf("tracks", items, status=status)
        if "recommended" in self._home_failures:
            self.home_page.rename_shelf("recommended", "Saved Tracks", status=status)
            self.home_page.set_shelf("recommended", items, status=status)
            self._mark_home_success("recommended")

    def _saved_tracks_error(self, error):
        self.last_home_error = {
            "section": "recommended.fallback",
            "message": str(error),
            "status": self.api.last_status,
            "body": self.api.last_response_body,
        }
        message = "Spotify request failed; no substitute content is shown."
        self.library_page.set_shelf("tracks", [], status=message)
        if "recommended" in self._home_failures:
            self.home_page.set_shelf("recommended", [], status=message)

    def _refresh_remote_home(self):
        """Replace empty shelves with signed-in Spotify API data on first use."""
        if not self.tokens.get("access_token"):
            self._set_data_status("Sign in to load real Spotify data.")
            return
        if self._remote_home_loaded:
            return
        self._remote_home_loaded = True
        self._set_data_status("Loading real Spotify data…")
        self._api_silent(
            "/browse/featured-playlists", {"limit": 1},
            on_success=self._home_featured,
            on_error=lambda error: self._home_error("featured", error),
        )
        self._api_silent(
            "/me/player/recently-played", {"limit": 12},
            on_success=self._home_recent,
            on_error=lambda error: self._home_error("recent", error),
        )
        self._api_silent(
            "/me/playlists", {"limit": 40},
            on_success=self._home_playlists,
            on_error=lambda error: self._home_error("playlists", error),
        )
        self._api_silent(
            "/browse/new-releases", {"limit": 16, "country": "US"},
            on_success=self._home_albums,
            on_error=lambda error: self._home_error("albums", error),
        )
        self._api_silent(
            "/recommendations",
            {"limit": 16, "seed_genres": "pop,rock,hip-hop,electronic"},
            on_success=self._home_recommended,
            on_error=lambda error: self._home_error("recommended", error),
        )

    def _home_featured(self, data):
        playlists = self._objects(((data or {}).get("playlists") or {}).get("items"))
        if playlists:
            self.home_page.set_featured(self._playlist_item(playlists[0]))
        else:
            self.home_page.hero.set_empty(
                "No featured playlist returned",
                "Spotify returned no featured playlists.",
            )
        self._mark_home_success("featured")

    def _home_recent(self, data):
        entries = self._objects((data or {}).get("items"))
        items = [
            self._track_item(entry.get("track") or {})
            for entry in entries if isinstance(entry.get("track") or {}, dict)
        ]
        self.home_page.set_shelf(
            "recent", items,
            status="Recently played from Spotify."
            if items else "Spotify returned no recently played tracks.",
        )
        self._mark_home_success("recent")

    def _home_playlists(self, data):
        items = [
            self._playlist_item(obj)
            for obj in self._objects((data or {}).get("items"))
        ]
        self.home_page.set_shelf(
            "playlists", items[:12],
            status="Playlists from Spotify."
            if items else "Spotify returned no playlists.",
        )
        self.library_page.set_shelf("playlists", items)
        if self.home_page.hero.item is None:
            # Spotify's featured-playlists endpoint is unavailable to some
            # accounts. A real saved playlist is an accurate hero fallback.
            if items:
                self.home_page.hero.set_item(items[0], kicker="FROM YOUR LIBRARY")
            else:
                self.home_page.hero.set_empty(
                    "No playlist available",
                    "Spotify returned no playlists for this account.",
                )
            self._mark_home_success("featured")
        keywords = (
            "daily mix", "discover weekly", "release radar",
            "on repeat", "time capsule", "mix",
        )
        made = [
            item for item in items
            if any(word in item.title.lower() for word in keywords)
        ]
        self.home_page.set_shelf(
            "made", made,
            status="Made For You playlists from Spotify."
            if made else "Spotify returned no Made For You playlists.",
        )
        self._mark_home_success("playlists")

    def _home_albums(self, data):
        albums = self._objects(((data or {}).get("albums") or {}).get("items"))
        items = [self._album_item(obj) for obj in albums]
        status = (
            "New releases from Spotify." if items
            else "Spotify returned no new releases."
        )
        self.home_page.rename_shelf("albums", "Popular Albums", status=status)
        self.home_page.set_shelf("albums", items, status=status)
        self.library_page.set_shelf("albums", items)
        self._mark_home_success("albums")

    def _home_recommended(self, data):
        items = [
            self._track_item(obj)
            for obj in self._objects((data or {}).get("tracks"))
        ]
        status = (
            "Recommendations from Spotify."
            if items else "Spotify returned no recommendations."
        )
        self.home_page.rename_shelf("recommended", "Recommended Music", status=status)
        self.home_page.set_shelf("recommended", items, status=status)
        self._mark_home_success("recommended")

    def _refresh_remote_library(self):
        """Populate saved shelves once, reusing home-page fallback requests."""
        if not self.tokens.get("access_token") or self._remote_library_loaded:
            return
        self._remote_library_loaded = True
        self._load_saved_albums()
        self._load_saved_tracks()

    # ---- Status and OAuth ------------------------------------------------
    def refresh_status(self):
        cfg = profile_config(manager=self.profile_manager)
        cid = cfg.get("spotify_client_id", "").strip()
        has_token = bool(self.tokens.get("access_token"))
        expired = bool(has_token and float(self.tokens.get("expires_at") or 0) and float(self.tokens.get("expires_at") or 0) < time.time())
        if not cid:
            status = "Spotify setup is needed in Settings before sign-in."
        elif has_token and expired and self.tokens.get("refresh_token"):
            status = "Session expired — MiddleTV will refresh it automatically."
        elif has_token:
            status = "Connected to Spotify."
        else:
            status = "Ready to sign in to Spotify."
        if hasattr(self, "settings_page"):
            self.settings_page.status.setText(status)
            if hasattr(self.settings_page, "set_signed_in"):
                self.settings_page.set_signed_in(has_token)
        # Connection details stay in Settings; the rail reports the actual data
        # source so users can tell real Spotify data from an empty state.
        self._update_sidebar_status()
        self._notify_web()

    def sign_out(self):
        """Clear local Spotify session without touching app/client configuration."""
        if self._oauth_server is not None:
            try:
                self._oauth_server.server_close()
            except Exception:
                pass
            self._oauth_server = None
        try:
            self._playback_timer.stop()
            self._progress_timer.stop()
        except Exception:
            pass
        self.tokens = {}
        try:
            _save_tokens({})
        except Exception:
            pass
        self._remote_home_loaded = False
        self._remote_library_loaded = False
        self._saved_albums_loaded = False
        self._saved_tracks_loaded = False
        self._saved_albums_payload = None
        self._saved_tracks_payload = None
        self._home_successes.clear()
        self._home_failures.clear()
        self.devices = []
        self.device_id = ""
        self._selected = None
        self.current_track = None
        self.is_playing = False
        self.shuffle = False
        self.repeat = False
        self.position_ms = 0
        self.duration_ms = 0
        self.last_auth_error = {}
        self.last_playback_error = {}
        self.last_queue_error = {}
        self._load_home()
        if hasattr(self, "now_page"):
            self.now_page.set_track(None, False)
            self.now_page.set_progress(0, 0)
            self.now_page.set_device("")
            self.now_page.set_volume(self.volume, supported=False)
            self.now_page.set_indicators(False, False)
        if hasattr(self, "queue_page"):
            self.queue_page.set_error("Sign in to Spotify to view your queue.")
        if hasattr(self, "settings_page"):
            self.settings_page.set_devices([], "")
            self.settings_page.playback_status.setText(
                "Signed out. Sign in to load real Spotify data and control Spotify Connect."
            )
        self.refresh_status()
        self._notify_web()

    def sign_in(self):
        if self._oauth_server is not None:
            QMessageBox.information(
                self, "Spotify",
                "Spotify sign-in is already waiting in your browser. "
                "Finish it there, or wait for it to time out before trying again.",
            )
            return
        cfg = profile_config(manager=self.profile_manager)
        cid = cfg.get("spotify_client_id", "").strip()
        if not cid:
            QMessageBox.information(
                self, "Spotify",
                "Add your Spotify app Client ID in Settings first, then try Sign In again.",
            )
            return
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        state = secrets.token_urlsafe(16)
        params = urllib.parse.urlencode({
            "client_id": cid,
            "response_type": "code",
            "redirect_uri": REDIRECT_URI,
            "code_challenge_method": "S256",
            "code_challenge": challenge,
            "scope": SCOPES,
            "state": state,
        })
        url = SPOTIFY_AUTH + "?" + params
        try:
            server = HTTPServer(("127.0.0.1", 8765), _CallbackHandler)
        except OSError as error:
            QMessageBox.warning(
                self, "Spotify",
                "Could not start the local Spotify sign-in listener on 127.0.0.1:8765.\n\n"
                f"{error}\n\nClose the app using that port and try again.",
            )
            return
        server.timeout = 0.1
        _CallbackHandler.result = {}
        self._oauth_server = server
        self._oauth_state = state
        self._oauth_verifier = verifier
        self._oauth_client_id = cid
        self._oauth_deadline = time.monotonic() + 120
        self.settings_page.status.setText("Waiting for Spotify authorization in your browser…")
        try:
            opened = webbrowser.open(url)
        except Exception:
            opened = False
        if not opened:
            QMessageBox.information(
                self, "Spotify",
                "MiddleTV couldn't open a browser automatically. "
                "Open this URL on this device to finish sign-in:\n\n" + url,
            )
        QTimer.singleShot(100, self._poll_sign_in)

    def _poll_sign_in(self):
        server = self._oauth_server
        if server is None:
            return
        result = _CallbackHandler.result
        if not result and time.monotonic() < self._oauth_deadline:
            try:
                server.handle_request()
            except OSError:
                pass
            QTimer.singleShot(100, self._poll_sign_in)
            return
        try:
            server.server_close()
        except Exception:
            pass
        self._oauth_server = None
        if not result:
            self.refresh_status()
            QMessageBox.warning(
                self, "Spotify",
                "Spotify sign-in timed out before authorization completed. Try Sign In again.",
            )
            return
        self._finish_sign_in(result)

    def _finish_sign_in(self, result):
        if result.get("state") != self._oauth_state or "code" not in result:
            err = result.get("error_description") or result.get("error") or "Authorization did not complete."
            QMessageBox.warning(self, "Spotify", err)
            self.refresh_status()
            return
        body = urllib.parse.urlencode({
            "client_id": self._oauth_client_id,
            "grant_type": "authorization_code",
            "code": result["code"],
            "redirect_uri": REDIRECT_URI,
            "code_verifier": self._oauth_verifier,
        }).encode()
        self.api.request_async(
            "spotify_auth",
            method="POST",
            body=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=20,
            on_success=self._tokens_received,
            on_error=self._token_exchange_failed,
        )

    def _token_exchange_failed(self, error):
        self.refresh_status()
        QMessageBox.warning(self, "Spotify", f"Spotify sign-in could not be completed.\n\n{error}")

    def _tokens_received(self, tokens):
        if not isinstance(tokens, dict) or not tokens.get("access_token"):
            self._token_exchange_failed("The token response did not include an access token.")
            return
        stored = dict(tokens)
        if not stored.get("refresh_token"):
            stored["refresh_token"] = self.tokens.get("refresh_token", "")
        stored["expires_at"] = time.time() + int(tokens.get("expires_in") or 3600)
        _save_tokens(stored)
        self.tokens = stored
        self._remote_home_loaded = False
        self._remote_library_loaded = False
        self._saved_albums_loaded = False
        self._saved_tracks_loaded = False
        self._saved_albums_payload = None
        self._saved_tracks_payload = None
        self._home_successes.clear()
        self._home_failures.clear()
        self.last_auth_error = {}
        self.refresh_status()
        self._refresh_remote_home()
        self.load_devices()
        self.refresh_playback()
        self._notify_web()
        self.settings_page.playback_status.setText(
            "Signed in to Spotify. Choose a device, then play something from Home, Search, or Your Library."
        )

    def closeEvent(self, event):
        if self._oauth_server is not None:
            try:
                self._oauth_server.server_close()
            except Exception:
                pass
            self._oauth_server = None
        try:
            self._playback_timer.stop()
            self._progress_timer.stop()
        except Exception:
            pass
        super().closeEvent(event)

    # ---- API and playback ------------------------------------------------
    def _api(
        self, path, params=None, *, on_success, method="GET", body=None,
        on_error=None, _retry_auth=True,
    ):
        token = self.tokens.get("access_token")
        if not token:
            QMessageBox.information(self, "Spotify", "Sign in to Spotify first.")
            return None
        # Normalize here as well as in APIIntegrations: a search path must never
        # carry leading/trailing whitespace into URL assembly.
        segment = str(path or "").strip().lstrip("/")
        error_callback = on_error or self._api_error

        def handle_error(error):
            if _retry_auth and str(error).startswith("API request failed with HTTP 401"):
                if not self.tokens.get("refresh_token"):
                    self._auth_recovery_failed(error)
                    return

                def retry_after_refresh():
                    if self.last_token_refresh_error:
                        self._auth_recovery_failed(error)
                        return
                    self._api(
                        path, params, on_success=on_success, method=method, body=body,
                        on_error=error_callback, _retry_auth=False,
                    )

                self._refresh_access_token(on_complete=retry_after_refresh)
                return
            error_callback(error)

        return self.api.request_async(
            "spotify_api",
            segment,
            method=method,
            body=body,
            params=params,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
            },
            timeout=20,
            on_success=on_success,
            on_error=handle_error,
        )

    def _auth_recovery_failed(self, error):
        self.last_auth_error = {
            "message": str(error),
            "status": self.api.last_status,
            "body": self.api.last_response_body,
            "url": self.api.last_url,
        }
        self._playback_timer.stop()
        self._progress_timer.stop()
        self.tokens = {}
        try:
            _save_tokens({})
        except Exception:
            pass
        self._remote_home_loaded = False
        self._remote_library_loaded = False
        self._saved_albums_loaded = False
        self._saved_tracks_loaded = False
        self._saved_albums_payload = None
        self._saved_tracks_payload = None
        self._home_successes.clear()
        self._home_failures.clear()
        self.devices = []
        self.device_id = ""
        self.current_track = None
        self.is_playing = False
        self.position_ms = 0
        self.duration_ms = 0
        self._load_home()
        self.now_page.set_track(None, False)
        self.now_page.set_progress(0, 0)
        self.now_page.set_device("")
        self.now_page.set_volume(self.volume, supported=False)
        self.settings_page.set_devices([], "")
        self.refresh_status()
        self.sidebar.set_status("Session expired · sign in again")
        message = "Spotify session expired or could not be renewed. Sign in again to continue."
        self.settings_page.playback_status.setText(message)
        self.data_status_text = "Sign in to load real Spotify data."
        if self._current_page == "queue":
            self.queue_page.set_error(message)
        if self._web_active() and self._web_bridge is not None:
            self._web_bridge.requestFailed.emit(message)

    def _api_error(self, error):
        detail = str(error or "")
        if self.api.last_status is not None:
            detail = (
                f"HTTP {self.api.last_status}\n"
                f"URL: {self.api.last_url}\n"
                f"Response: {self.api.last_response_body[:1000]}\n\n{detail}"
            )
        if self._web_active() and self._web_bridge is not None:
            self._web_bridge.requestFailed.emit(
                "Spotify request failed; no substitute content is shown."
            )
            return
        QMessageBox.warning(self, "Spotify", f"Spotify API request failed.\n\n{detail}")

    def _player(self, path, *, method="PUT", params=None, body=None, on_success=None):
        """Send a playback command to the selected Connect device."""
        query = {"device_id": self.device_id} if self.device_id else {}
        query.update(params or {})
        return self._api(
            path, query or None, method=method, body=body,
            on_success=on_success or self._playback_ok,
            on_error=self._player_error,
        )

    def _player_error(self, error):
        status = self.api.last_status
        if status == 401:
            message = "Spotify session expired. Sign in again, then retry playback."
        elif status == 403:
            message = (
                "Spotify refused that playback command. Premium may be required, or the selected device may not allow it."
            )
        elif status == 404:
            message = "No active Spotify device was found. Open Spotify on a device, refresh devices, and try again."
        elif status == 429:
            message = "Spotify rate-limited this request. Wait a moment and try again."
        else:
            message = "Playback command failed. Make sure Spotify is open and active on a device, then refresh devices."
        self.playback_status.setText(message)
        if self._web_active() and self._web_bridge is not None:
            self._web_bridge.playbackFailed.emit(message)
            return
        QMessageBox.warning(self, "Spotify Connect", f"{message}\n\n{error}")

    def _playback_ok(self, data=None):
        self.refresh_playback()

    def load_devices(self):
        self._api("/me/player/devices", on_success=self._show_devices, on_error=self._player_error)

    def _show_devices(self, data):
        self.devices = [d for d in (data or {}).get("devices", []) if isinstance(d, dict)]
        self.settings_page.set_devices(self.devices, self.device_id)
        if not self.devices:
            self.playback_status.setText(
                "No Spotify Connect devices found. Open Spotify on a phone, speaker or desktop, then choose Refresh Devices."
            )
        else:
            self.playback_status.setText(f"{len(self.devices)} device(s) available. Choose one to control.")
        self._notify_web()

    def select_device(self, item):
        device_id = item.data(Qt.ItemDataRole.UserRole) or ""
        if not device_id:
            return
        self._pending_device_id = device_id
        self._api(
            "/me/player", method="PUT",
            body={"device_ids": [device_id], "play": False},
            on_success=self._device_selected,
            on_error=self._player_error,
        )

    def select_device_by_id(self, device_id):
        item = QListWidgetItem()
        item.setData(Qt.ItemDataRole.UserRole, device_id)
        self.select_device(item)

    def _device_selected(self, data=None):
        self.device_id = self._pending_device_id
        self._pending_device_id = ""
        name = self._device_name(self.device_id)
        self.playback_status.setText(f"Controlling {name}.")
        self.now_page.set_device(name)
        self.refresh_playback()
        self._notify_web()

    def _device_name(self, device_id):
        for device in self.devices:
            if device.get("id") == device_id:
                return device.get("name", device_id)
        return device_id or "the active device"

    def refresh_playback(self):
        self._api(
            "/me/player", on_success=self._show_playback,
            on_error=self._playback_refresh_error,
        )

    def _open_queue(self):
        self._show_page("queue")
        self.refresh_queue()

    def refresh_queue(self):
        if not self.tokens.get("access_token"):
            self.queue_page.set_error("Sign in to Spotify to view your queue.")
            return
        self._api(
            "/me/player/queue",
            on_success=self._show_queue,
            on_error=self._queue_error,
        )

    def _show_queue(self, data):
        self.last_queue_error = {}
        data = data if isinstance(data, dict) else {}
        current_data = data.get("currently_playing")
        current = self._track_item(current_data) if isinstance(current_data, dict) else None
        upcoming = [
            self._track_item(track)
            for track in self._objects(data.get("queue"))
        ]
        self.queue_page.set_queue(current, upcoming)

    def _queue_error(self, error):
        self.last_queue_error = {
            "message": str(error),
            "status": self.api.last_status,
            "body": self.api.last_response_body,
            "url": self.api.last_url,
        }
        status = self.api.last_status
        if status == 401:
            message = "Spotify session expired. Sign in again, then refresh the queue."
        elif status == 403:
            message = "Spotify refused queue access. Check the account/app permissions and try again."
        elif status == 404:
            message = "No active Spotify playback was found. Start playback on a device, then refresh the queue."
        else:
            message = "Spotify queue unavailable. Start playback on a Connect device and refresh."
        self.queue_page.set_error(message)

    def _play_queue_track(self, item):
        self._play_media(item)

    def _playback_refresh_error(self, error):
        self.last_playback_error = {
            "message": str(error),
            "status": self.api.last_status,
            "body": self.api.last_response_body,
            "url": self.api.last_url,
        }
        self.playback_status.setText(
            "Playback status unavailable — check your Spotify connection."
        )
        if self._web_active() and self._web_bridge is not None:
            self._web_bridge.requestFailed.emit(
                "Spotify playback status is temporarily unavailable."
            )

    def _show_playback(self, data):
        self.last_playback_error = {}
        data = data or {}
        if not data.get("is_playing") and not data.get("device"):
            self.is_playing = False
            self.current_track = None
            self.position_ms = 0
            self.duration_ms = 0
            self._progress_timer.stop()
            self.now_page.set_track(None, False)
            self.now_page.set_progress(0, 0)
            self.now_page.set_indicators(False, False)
            self.now_page.set_device("")
            self.now_page.set_volume(self.volume, supported=False)
            self.playback_status.setText("Nothing is playing (no active Spotify Connect device).")
            self._notify_web()
            return
        device = data.get("device") or {}
        name = device.get("name") or self._device_name(self.device_id)
        self.device_id = device.get("id") or self.device_id
        volume = device.get("volume_percent")
        if volume is not None:
            self.volume = int(volume)
        self.now_page.set_volume(self.volume, supported=volume is not None)
        item = data.get("item") or {}
        if item:
            self.current_track = self._track_item(item)
        track = self.current_track
        artists = track.artist if track else ""
        label = f"{track.title} — {artists}" if artists else (track.title if track else "")
        state = "Playing" if data.get("is_playing") else "Paused"
        self.is_playing = bool(data.get("is_playing"))
        self.shuffle = bool(data.get("shuffle_state", self.shuffle))
        self.repeat = data.get("repeat_state") in ("track", "context")
        self.position_ms = int(data.get("progress_ms") or 0)
        self.duration_ms = int((item or {}).get("duration_ms") or (track.duration_ms if track else 0))
        if self.is_playing and self.duration_ms > 0:
            if not self._progress_timer.isActive():
                self._progress_timer.start()
        else:
            self._progress_timer.stop()

        self.playback_status.setText(
            f"{state} on {name} · volume {self.volume}%"
            + (f" · {label}" if label else "")
        )
        self.now_page.set_track(track, self.is_playing)
        self.now_page.set_progress(self.position_ms, self.duration_ms)
        self.now_page.set_indicators(self.shuffle, self.repeat)
        self.now_page.set_device(name)
        self._notify_web()

    def _tick_playback_progress(self):
        if not self.is_playing or self.duration_ms <= 0:
            self._progress_timer.stop()
            return
        self.position_ms = min(self.duration_ms, self.position_ms + 1000)
        self.now_page.set_progress(self.position_ms, self.duration_ms)
        if self._web_active():
            self._notify_web()
        if self.position_ms >= self.duration_ms:
            self._progress_timer.stop()

    def _payload_for_media(self, item):
        raw = dict(item.raw or {})
        raw.setdefault("name", item.title)
        raw.setdefault("uri", item.uri)
        return {"type": item.type, "item": raw}

    def play_selected(self):
        payload = self._selected or {}
        uri = payload.get("item", {}).get("uri", "")
        if not uri:
            QMessageBox.information(self, "Spotify Connect", "Choose a track, playlist or album first.")
            return
        if not self.tokens.get("access_token"):
            QMessageBox.information(self, "Spotify", "Sign in to Spotify before playing music.")
            return
        if not self.device_id and not self.devices:
            # Try to discover devices once; playback still needs an active Connect device.
            self.load_devices()
        kind = payload.get("type")
        body = {"uris": [uri]} if kind == "track" else {"context_uri": uri}
        self._player("/me/player/play", body=body)

    def resume(self):
        self._player("/me/player/play", body={})

    def pause(self):
        self._player("/me/player/pause")

    def next_track(self):
        self._player("/me/player/next")

    def previous_track(self):
        self._player("/me/player/previous")

    def set_volume(self, percent):
        self.volume = max(0, min(100, int(percent)))
        self.now_page.set_volume(self.volume)
        self._player("/me/player/volume", params={"volume_percent": self.volume})

    def seek_to(self, position_ms):
        if self.duration_ms <= 0:
            return
        position = max(0, min(self.duration_ms, int(position_ms)))
        self._player("/me/player/seek", params={"position_ms": position})

    def volume_down(self):
        self.set_volume(self.volume - 10)

    def volume_up(self):
        self.set_volume(self.volume + 10)

    def _set_shuffle(self, enabled):
        self.shuffle = bool(enabled)
        if self.tokens.get("access_token"):
            self._player("/me/player/shuffle", params={"state": str(self.shuffle).lower()})

    def _set_repeat(self, enabled):
        self.repeat = bool(enabled)
        if self.tokens.get("access_token"):
            self._player("/me/player/repeat", params={"state": "track" if self.repeat else "off"})

    def _toggle_playback(self):
        if self.is_playing:
            self.pause()
        elif self.current_track is not None:
            # A known, paused track should resume in place. Restarting the
            # saved selection here would replay from the beginning instead.
            self.resume()
        elif self._selected:
            self.play_selected()
        else:
            self.resume()

    # ---- Catalog and details ---------------------------------------------
    def load_playlists(self):
        self._api("/me/playlists", {"limit": 30}, on_success=self._show_playlists)

    def _show_playlists(self, data):
        items = [self._playlist_item(obj) for obj in (data or {}).get("items") or []]
        self.home_page.set_shelf("playlists", items[:12])
        self.library_page.set_shelf("playlists", items)
        self._notify_web()

    def load_saved_tracks(self):
        self._api("/me/tracks", {"limit": 30}, on_success=self._show_saved_tracks)

    def _show_saved_tracks(self, data):
        items = [
            self._track_item(entry.get("track") or {})
            for entry in (data or {}).get("items") or []
        ]
        self.library_page.set_shelf("tracks", items)
        self._notify_web()

    def search(self, query=None):
        if query is not None:
            self.query.setText(str(query))
        q = self.query.text().strip()
        if not q:
            return
        self.last_search_query = q
        self._show_page("search")
        params = {
            "q": q,
            "type": "track,playlist,album,artist",
            "limit": SPOTIFY_SEARCH_LIMIT,
        }
        self._api(
            "/search", params,
            on_success=self._show_search_results,
            on_error=self._search_error,
        )

    def _search_error(self, error):
        self.last_search_error = {
            "message": str(error),
            "status": self.api.last_status,
            "body": self.api.last_response_body,
            "url": self.api.last_url,
        }
        self._api_error(error)

    def _search_items(self, data):
        """Map a Spotify search payload into real, metadata-rich TV cards."""
        data = data if isinstance(data, dict) else {}
        tracks = self._objects((data.get("tracks") or {}).get("items"))
        playlists = self._objects((data.get("playlists") or {}).get("items"))
        albums = self._objects((data.get("albums") or {}).get("items"))
        artists = self._objects((data.get("artists") or {}).get("items"))
        items = [self._track_item(obj) for obj in tracks]
        items += [self._playlist_item(obj) for obj in playlists]
        items += [self._album_item(obj) for obj in albums]
        items += [self._artist_item(obj) for obj in artists]
        return items

    def _show_search_results(self, data):
        data = data if isinstance(data, dict) else {}
        tracks = self._objects((data.get("tracks") or {}).get("items"))
        playlists = self._objects((data.get("playlists") or {}).get("items"))
        albums = self._objects((data.get("albums") or {}).get("items"))
        artists = self._objects((data.get("artists") or {}).get("items"))
        items = self._search_items(data)
        self.search_page.set_results(items)

        # Keep the legacy selection model available for Settings diagnostics
        # and integrations without exposing it in the TV layout.
        if hasattr(self, "list"):
            self.list.clear()
            for track in tracks:
                artist_names = self._artist_names(track)
                item = QListWidgetItem(f"Track: {track.get('name', '')} — {artist_names}")
                item.setData(Qt.ItemDataRole.UserRole, {"type": "track", "item": track})
                self.list.addItem(item)
            for playlist in playlists:
                owner_obj = playlist.get("owner")
                owner_obj = owner_obj if isinstance(owner_obj, dict) else {}
                owner = self._text(owner_obj.get("display_name"))
                item = QListWidgetItem(f"Playlist: {playlist.get('name', '')} — {owner}")
                item.setData(Qt.ItemDataRole.UserRole, {"type": "playlist", "item": playlist})
                self.list.addItem(item)
            for album in albums:
                artist_names = self._artist_names(album)
                item = QListWidgetItem(f"Album: {album.get('name', '')} — {artist_names}")
                item.setData(Qt.ItemDataRole.UserRole, {"type": "album", "item": album})
                self.list.addItem(item)
            for artist in artists:
                name = artist.get("name", "") if isinstance(artist, dict) else ""
                item = QListWidgetItem(f"Artist: {name}")
                item.setData(Qt.ItemDataRole.UserRole, {"type": "artist", "item": artist})
                self.list.addItem(item)

    def _tracks_from_item(self, item):
        obj = item.raw or {}
        raw_tracks = obj.get("tracks") or {}
        entries = raw_tracks.get("items") or []
        if item.type == "track" and not entries:
            return [item]
        return [
            self._track_item(entry.get("track") or entry)
            for entry in entries
            if isinstance(entry, dict)
        ]

    def _item_id(self, item):
        raw = item.raw or {}
        if raw.get("id"):
            return raw["id"]
        uri = item.uri or ""
        return uri.split(":")[-1] if uri and not uri.startswith("mock:") else ""

    def _open_detail(self, item, fetch=True):
        self._selected = self._payload_for_media(item)
        tracks = self._tracks_from_item(item)
        if tracks:
            track_status = "Track list from Spotify."
        elif not self.tokens.get("access_token"):
            track_status = "Track list unavailable — sign in to Spotify."
        else:
            track_status = "Waiting for Spotify track list…"
        self.detail_page.set_item(item, tracks, track_status=track_status)
        self._show_page("detail")

        if not fetch or not self.tokens.get("access_token"):
            return
        item_id = self._item_id(item)
        if not item_id:
            self.detail_page.track_status.setText(
                "Track list unavailable for this item."
            )
            return
        error = lambda message, current=item: self._detail_error(message, current)
        if item.type == "playlist":
            self._api_silent(
                f"/playlists/{item_id}/tracks", {"limit": 50},
                on_success=lambda data, current=item: self._detail_tracks(data, current),
                on_error=error,
            )
        elif item.type == "album":
            self._api_silent(
                f"/albums/{item_id}",
                on_success=lambda data, current=item: self._detail_album(data, current),
                on_error=error,
            )
        elif item.type == "artist":
            self._api_silent(
                f"/artists/{item_id}/albums",
                {"include_groups": "album,single", "limit": 20},
                on_success=lambda data, current=item: self._detail_artist_albums(data, current),
                on_error=error,
            )

    def _detail_artist_albums(self, data, item):
        albums = [
            self._album_item(album)
            for album in self._objects((data or {}).get("items"))
        ]
        self.detail_page.set_item(
            item, albums,
            track_status="Albums and singles from Spotify."
            if albums else "Spotify returned no albums or singles for this artist.",
        )

    def _detail_error(self, error, item):
        self.last_home_error = {
            "section": "detail",
            "message": str(error),
            "status": self.api.last_status,
            "body": self.api.last_response_body,
        }
        self.detail_page.track_status.setText(
            "Spotify request failed; no substitute track list is shown."
        )

    def _detail_tracks(self, data, item):
        tracks = [
            self._track_item(entry.get("track") or {})
            for entry in self._objects((data or {}).get("items"))
        ]
        self.detail_page.set_item(
            item, tracks,
            track_status="Track list from Spotify."
            if tracks else "Spotify returned no tracks for this playlist.",
        )

    def _detail_album(self, data, item):
        obj = data or {}
        raw_tracks = obj.get("tracks")
        raw_tracks = raw_tracks if isinstance(raw_tracks, dict) else {}
        tracks = [
            self._track_item(track)
            for track in self._objects(raw_tracks.get("items"))
        ]
        updated = self._album_item(obj)
        self.detail_page.set_item(
            updated, tracks,
            track_status="Track list from Spotify."
            if tracks else "Spotify returned no tracks for this album.",
        )

    def _activate_media(self, item):
        if item.type == "track":
            self._play_media(item, False)
        else:
            self._open_detail(item)

    def _play_media(self, item, shuffle=False):
        self._selected = self._payload_for_media(item)
        self.current_track = item if item.type == "track" else None
        self.now_page.set_track(self.current_track or item, False)
        self.now_page.set_progress(0, self.duration_ms if self.current_track else 0)
        self.now_page.set_device(self._device_name(self.device_id) if self.device_id else "")
        self._show_page("now_playing")

        if not self.tokens.get("access_token") or item.source != "spotify":
            self.playback_status.setText(
                "Sign in to load real Spotify data and control Spotify Connect."
            )
            self.now_page.set_preview()
            return
        if shuffle:
            self._player(
                "/me/player/shuffle", params={"state": "true"},
                on_success=lambda data: self.play_selected(),
            )
        else:
            self.play_selected()

    def _open_now_playing(self):
        self._show_page("now_playing")
        if self.tokens.get("access_token"):
            self.refresh_playback()

    def show_item(self, item):
        """Compatibility entry point: open a selected API object as a detail page."""
        payload = App._payload_from(item)
        details = getattr(self, "details", None)
        if details is not None:
            App._render_legacy_details(details, payload)
        if not hasattr(self, "_open_detail"):
            # Settings diagnostics call this with a lightweight namespace that
            # only needs the escaped, readable details view.
            return
        self._selected = payload
        media = self._media_from_payload(payload)
        self._open_detail(media)

    @staticmethod
    def _render_legacy_details(details, payload):
        payload = payload or {}
        kind = payload.get("type")
        obj = payload.get("item") or {}
        if kind == "track":
            artists = ", ".join(a.get("name", "") for a in obj.get("artists") or [])
            details.setHtml(
                f"<b>{escape(str(obj.get('name', '')))}</b><br>{escape(artists)}"
                f"<br><br>URI: {escape(str(obj.get('uri', '')))}<br><br>"
                "Choose Play Selected to play this track on your active Spotify Connect device."
            )
        elif kind == "playlist":
            owner = (obj.get("owner") or {}).get("display_name") or ""
            details.setHtml(
                f"<b>{escape(str(obj.get('name', '')))}</b><br>{escape(str(owner))}"
                f"<br><br>{escape(str(obj.get('description') or ''))}"
                "<br><br>Choose Play Selected to play this playlist on your active Spotify Connect device."
            )
        else:
            details.setPlainText(json.dumps(obj, indent=2)[:4000])
            if obj.get("uri"):
                details.append(
                    "\nChoose Play Selected to play this on your active Spotify Connect device."
                )

    @staticmethod
    def _payload_from(item):
        if isinstance(item, QListWidgetItem):
            return item.data(Qt.ItemDataRole.UserRole) or {}
        if isinstance(item, MediaItem):
            return self._payload_for_media(item)
        if isinstance(item, dict):
            return item
        return {}

    def _media_from_payload(self, payload):
        payload = payload or {}
        obj = payload.get("item") or {}
        kind = payload.get("type", "playlist")
        if kind == "track":
            return self._track_item(obj)
        if kind == "album":
            return self._album_item(obj)
        return self._playlist_item(obj)

    # ---- TV navigation ---------------------------------------------------
    def _active_shelves(self):
        if self._current_page == "home":
            return [self.home_page.shelves[key] for key in self.home_page.SHELF_ORDER]
        if self._current_page == "library":
            return list(self.library_page.shelves.values())
        if self._current_page == "search":
            return [self.search_page.results]
        return []

    def _focused_shelf(self):
        focus = QApplication.focusWidget()
        for shelf in self._active_shelves():
            for index, card in enumerate(shelf.cards):
                if card is focus or card.isAncestorOf(focus):
                    return shelf, index
        return None, 0

    def _move_shelf(self, key):
        shelves = [shelf for shelf in self._active_shelves() if shelf.cards]
        if not shelves:
            return False
        shelf, index = self._focused_shelf()
        if shelf is None:
            shelves[0].focus_card(0)
            return True

        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            step = -1 if key == Qt.Key.Key_Left else 1
            index = (index + step) % len(shelf.cards)
            self._card_index[shelf.key] = index
            shelf.focus_card(index)
            return True

        if shelf not in shelves:
            shelves[0].focus_card(0)
            return True
        self._card_index[shelf.key] = index
        position = shelves.index(shelf)
        step = -1 if key == Qt.Key.Key_Up else 1
        target = shelves[(position + step) % len(shelves)]
        target.focus_card(self._card_index.get(target.key, 0))
        return True

    def _move_sidebar(self, key):
        order = self.sidebar.order()
        focus = QApplication.focusWidget()
        current = 0
        for index, button in enumerate(self.sidebar.buttons.values()):
            if button is focus:
                current = index
                break
        step = -1 if key in (Qt.Key.Key_Left, Qt.Key.Key_Up) else 1
        target = self.sidebar.buttons[order[(current + step) % len(order)]]
        target.setFocus()
        return True

    @staticmethod
    def _move_focus_list(widgets, key):
        widgets = [widget for widget in widgets if widget.isVisible()]
        if not widgets:
            return False
        focus = QApplication.focusWidget()
        current = widgets.index(focus) if focus in widgets else 0
        step = -1 if key in (Qt.Key.Key_Left, Qt.Key.Key_Up) else 1
        widgets[(current + step) % len(widgets)].setFocus()
        return True

    def keyPressEvent(self, event):
        if self._current_page == "web":
            # Arrows, Enter and Backspace belong to the focused web page.
            super().keyPressEvent(event)
            return
        key = event.key()
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
            focus = QApplication.focusWidget()
            if isinstance(focus, (QLineEdit, QSlider)):
                super().keyPressEvent(event)
                return
            focus = focus or QApplication.activeWindow()
            sidebar_focused = any(
                button is focus or button.isAncestorOf(focus)
                for button in self.sidebar.buttons.values()
            )
            if sidebar_focused:
                if self._move_sidebar(key):
                    return
            elif self._move_shelf(key):
                return
            elif self._current_page == "now_playing":
                if self._move_focus_list(self.now_page.focus_order(), key):
                    return
        super().keyPressEvent(event)

    def handle_gamepad_action(self, action):
        if self._current_page == "web":
            # Returning None lets GamepadNavigation send its standard key
            # fallbacks (Escape, Return, Space, PageUp/PageDown) to the web view.
            return None
        if action == "previous_section":
            if self._move_shelf(Qt.Key.Key_Up) or self._move_sidebar(Qt.Key.Key_Up):
                return True
        elif action == "next_section":
            if self._move_shelf(Qt.Key.Key_Down) or self._move_sidebar(Qt.Key.Key_Down):
                return True
        elif action == "secondary" and self._current_page == "now_playing":
            self._toggle_playback()
            return True
        # None lets GamepadNavigation apply its standard key fallback.
        return None
