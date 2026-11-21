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
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtWidgets import QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QListWidget, QListWidgetItem, QMessageBox, QTextBrowser, QLineEdit
from apps.base_app import BaseApp
from core.api import APIIntegrations, Service
from core.config import load_config, CONFIG_DIR
from core.profile_manager import profile_config

try:
    import keyring
except Exception:
    keyring = None

SPOTIFY_AUTH = "https://accounts.spotify.com/authorize"
SPOTIFY_TOKEN = "https://accounts.spotify.com/api/token"
SPOTIFY_API = "https://api.spotify.com/v1"
REDIRECT_URI = "http://127.0.0.1:8765/callback"
SCOPES = "user-read-private user-read-email playlist-read-private playlist-read-collaborative user-library-read user-read-playback-state user-modify-playback-state"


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
    def __init__(self, profile_manager=None):
        super().__init__("Spotify - MiddleTV")
        self.profile_manager = profile_manager
        self.tokens = _load_tokens()
        self._oauth_server = None
        self._oauth_state = ""
        self._oauth_verifier = ""
        self._oauth_client_id = ""
        self._oauth_deadline = 0
        # Spotify Connect state. MiddleTV controls playback on a device the
        # user already has signed in to Spotify; it never decodes audio.
        self.devices = []
        self.device_id = ""
        self.volume = 50
        self._selected = None
        self._pending_device_id = ""
        self.api = APIIntegrations(self, profile_manager=profile_manager)
        self.api.register("spotify_auth", Service(SPOTIFY_TOKEN))
        self.api.register("spotify_api", Service(SPOTIFY_API))
        self._build()
        self.refresh_status()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(10)
        header = QHBoxLayout()
        title = QLabel("Spotify")
        title.setStyleSheet("font-size: 34px; font-weight: 700;")
        self.status = QLabel()
        self.status.setObjectName("muted")
        self.status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.status.setWordWrap(True)
        header.addWidget(title); header.addStretch(); header.addWidget(self.status)
        root.addLayout(header)

        controls = QHBoxLayout()
        for label, fn in [("Sign In", self.sign_in), ("Playlists", self.load_playlists), ("Saved Tracks", self.load_saved_tracks), ("Search", self.search)]:
            b = QPushButton(label); b.setMinimumHeight(48); b.clicked.connect(fn); controls.addWidget(b)
        root.addLayout(controls)

        self.query = QLineEdit(); self.query.setPlaceholderText("Search Spotify"); self.query.setMinimumHeight(48)
        self.query.returnPressed.connect(self.search)
        root.addWidget(self.query)

        self.list = QListWidget()
        self.list.itemActivated.connect(self.show_item)
        root.addWidget(self.list, 1)
        self.details = QTextBrowser()
        self.details.setMaximumHeight(160)
        root.addWidget(self.details)
        self.details.setHtml(self._notes())

        connect_title = QLabel("Playback — Spotify Connect")
        connect_title.setStyleSheet("font-size: 24px; font-weight: 700;")
        root.addWidget(connect_title)

        self.playback_status = QLabel("No Connect device selected. Choose one below.")
        self.playback_status.setObjectName("muted")
        self.playback_status.setWordWrap(True)
        root.addWidget(self.playback_status)

        self.devices_list = QListWidget()
        self.devices_list.setMaximumHeight(130)
        self.devices_list.itemActivated.connect(self.select_device)
        root.addWidget(self.devices_list)

        device_row = QHBoxLayout()
        for label, handler in (
            ("Refresh Devices", self.load_devices),
            ("Now Playing", self.refresh_playback),
        ):
            button = QPushButton(label)
            button.setMinimumHeight(48)
            button.clicked.connect(handler)
            device_row.addWidget(button)
        root.addLayout(device_row)

        transport_row = QHBoxLayout()
        for label, handler in (
            ("Play Selected", self.play_selected),
            ("Previous", self.previous_track),
            ("Play", self.resume),
            ("Pause", self.pause),
            ("Next", self.next_track),
        ):
            button = QPushButton(label)
            button.setMinimumHeight(48)
            button.clicked.connect(handler)
            transport_row.addWidget(button)
        root.addLayout(transport_row)

        volume_row = QHBoxLayout()
        for label, handler in (("Volume −", self.volume_down), ("Volume +", self.volume_up)):
            button = QPushButton(label)
            button.setMinimumHeight(48)
            button.clicked.connect(handler)
            volume_row.addWidget(button)
        root.addLayout(volume_row)

    def _notes(self):
        keyring_note = "OS credential storage is not available (keyring module missing); tokens will be stored in a local config file with restricted permissions." if keyring is None else "Tokens are stored via the OS credential store when available."
        return (
            "<p>Configure a Spotify Client ID in Settings &gt; Integrations. MiddleTV uses Spotify's supported authorization flow (PKCE). "
            "Search, playlists and saved tracks come from the Spotify Web API. "
            "Audio is played by <b>Spotify Connect</b>: choose an active device below (Spotify on a phone, speaker, desktop or web player), "
            "then use the transport buttons. MiddleTV sends play/pause/skip/volume commands to that device and does not decode or stream audio itself. "
            "A Spotify device must be online and a Premium account is normally required for on-demand playback. "
            f"{keyring_note}</p>"
        )

    def refresh_status(self):
        cfg = profile_config(manager=self.profile_manager)
        cid = cfg.get("spotify_client_id", "").strip()
        if not cid:
            self.status.setText("Client ID not configured")
        elif self.tokens.get("access_token"):
            self.status.setText("Signed in (token saved)")
        else:
            self.status.setText("Client ID configured; sign-in required")

    def sign_in(self):
        if self._oauth_server is not None:
            QMessageBox.information(self, "Spotify", "Spotify sign-in is already waiting for browser authorization.")
            return
        cfg = profile_config(manager=self.profile_manager)
        cid = cfg.get("spotify_client_id", "").strip()
        if not cid:
            QMessageBox.information(self, "Spotify", "Add a Spotify Client ID in Settings > Integrations.")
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
            QMessageBox.warning(self, "Spotify", f"Could not open the local sign-in port:\n\n{error}")
            return
        server.timeout = 0.1
        _CallbackHandler.result = {}
        self._oauth_server = server
        self._oauth_state = state
        self._oauth_verifier = verifier
        self._oauth_client_id = cid
        self._oauth_deadline = time.monotonic() + 120
        try:
            webbrowser.open(url)
        except Exception:
            QMessageBox.information(self, "Spotify", f"Open this URL to sign in:\n\n{url}")
        QMessageBox.information(
            self, "Spotify",
            "A browser window should open for Spotify authorization. MiddleTV will continue automatically once approval is complete.",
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
        self._finish_sign_in(result)

    def _finish_sign_in(self, result):
        if result.get("state") != self._oauth_state or "code" not in result:
            err = result.get("error_description") or result.get("error") or "Authorization did not complete."
            QMessageBox.warning(self, "Spotify", err)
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
        QMessageBox.warning(self, "Spotify", f"Token exchange failed.\n\n{error}")

    def _tokens_received(self, tokens):
        if not isinstance(tokens, dict) or not tokens.get("access_token"):
            self._token_exchange_failed("The token response did not include an access token.")
            return
        _save_tokens(tokens)
        self.tokens = tokens
        self.refresh_status()
        QMessageBox.information(self, "Spotify", "Spotify sign-in completed.")

    def closeEvent(self, event):
        if self._oauth_server is not None:
            try:
                self._oauth_server.server_close()
            except Exception:
                pass
            self._oauth_server = None
        super().closeEvent(event)

    def _api(self, path, params=None, *, on_success, method="GET", body=None, on_error=None):
        token = self.tokens.get("access_token")
        if not token:
            QMessageBox.information(self, "Spotify", "Sign in to Spotify first.")
            return None
        # Use the asynchronous helper so a slow or failed request never blocks
        # the Qt event loop for up to 20 seconds.
        return self.api.request_async(
            "spotify_api",
            path.lstrip("/"),
            method=method,
            body=body,
            params=params,
            headers={"Authorization": f"Bearer {token}"},
            timeout=20,
            on_success=on_success,
            on_error=on_error or self._api_error,
        )

    def _api_error(self, error):
        QMessageBox.warning(self, "Spotify", f"Spotify API request failed.\n\n{error}")

    # ---- Spotify Connect -------------------------------------------------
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
        QMessageBox.warning(
            self, "Spotify Connect",
            f"Playback command failed.\n\n{error}\n\n"
            "Make sure Spotify is open and active on a device, then choose Refresh Devices.",
        )

    def _playback_ok(self, data=None):
        # Playback endpoints answer 204; refresh state so the UI reflects the
        # device that is actually playing.
        self.refresh_playback()

    def load_devices(self):
        self._api("/me/player/devices", on_success=self._show_devices, on_error=self._player_error)

    def _show_devices(self, data):
        self.devices = [d for d in (data or {}).get("devices", []) if isinstance(d, dict)]
        self.devices_list.clear()
        for device in self.devices:
            device_id = device.get("id", "")
            name = device.get("name", "Spotify device")
            kind = device.get("type", "")
            state = "Active" if device.get("is_active") else "Available"
            label = f"{name} — {kind} ({state})"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, device_id)
            self.devices_list.addItem(item)
            if device_id == self.device_id:
                item.setSelected(True)
        if not self.devices:
            self.playback_status.setText(
                "No Spotify Connect devices found. Open Spotify on a phone, speaker or desktop, then choose Refresh Devices."
            )
        else:
            self.playback_status.setText(f"{len(self.devices)} device(s) available. Choose one to control.")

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

    def _device_selected(self, data=None):
        self.device_id = self._pending_device_id
        self._pending_device_id = ""
        self.playback_status.setText(f"Controlling {self._device_name(self.device_id)}. Choose Play or Play Selected.")
        self.refresh_playback()

    def _device_name(self, device_id):
        for device in self.devices:
            if device.get("id") == device_id:
                return device.get("name", device_id)
        return device_id or "the active device"

    def refresh_playback(self):
        self._api(
            "/me/player", on_success=self._show_playback,
            on_error=lambda error: self.playback_status.setText("No active playback. Select a Connect device first."),
        )

    def _show_playback(self, data):
        data = data or {}
        if not data.get("is_playing") and not data.get("device"):
            self.playback_status.setText("Nothing is playing on Spotify Connect right now.")
            return
        device = data.get("device") or {}
        name = device.get("name") or self._device_name(self.device_id)
        self.device_id = device.get("id") or self.device_id
        self.volume = int(device.get("volume_percent") or self.volume)
        item = data.get("item") or {}
        artists = ", ".join(a.get("name", "") for a in item.get("artists") or [])
        track = item.get("name", "")
        state = "Playing" if data.get("is_playing") else "Paused"
        parts = [f"{state} on {name}", f"volume {self.volume}%"]
        if track:
            parts.append(f"{track} — {artists}" if artists else track)
        self.playback_status.setText(" · ".join(parts))

    def play_selected(self):
        payload = self._selected or {}
        uri = payload.get("item", {}).get("uri", "")
        if not uri:
            QMessageBox.information(self, "Spotify Connect", "Choose a track, playlist or album from the list first.")
            return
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
        self._player("/me/player/volume", params={"volume_percent": self.volume})

    def volume_down(self):
        self.set_volume(self.volume - 10)

    def volume_up(self):
        self.set_volume(self.volume + 10)

    def load_playlists(self):
        self._api("/me/playlists", {"limit": 30}, on_success=self._show_playlists)

    def _show_playlists(self, data):
        self.list.clear()
        for item in data.get("items", []):
            name = item.get("name", "Playlist")
            owner = ((item.get("owner") or {}).get("display_name")) or ""
            li = QListWidgetItem(f"{name} — {owner}")
            li.setData(Qt.UserRole, {"type": "playlist", "item": item})
            self.list.addItem(li)

    def load_saved_tracks(self):
        self._api("/me/tracks", {"limit": 30}, on_success=self._show_saved_tracks)

    def _show_saved_tracks(self, data):
        self.list.clear()
        for item in data.get("items", []):
            track = item.get("track") or {}
            artists = ", ".join(a.get("name", "") for a in track.get("artists") or [])
            li = QListWidgetItem(f"{track.get('name','Track')} — {artists}")
            li.setData(Qt.UserRole, {"type": "track", "item": track})
            self.list.addItem(li)

    def search(self):
        q = self.query.text().strip()
        if not q:
            return
        self._api(
            "/search", {"q": q, "type": "track,playlist,album", "limit": 12},
            on_success=self._show_search_results,
        )

    def _show_search_results(self, data):
        self.list.clear()
        for track in ((data.get("tracks") or {}).get("items") or []):
            artists = ", ".join(a.get("name", "") for a in track.get("artists") or [])
            li = QListWidgetItem(f"Track: {track.get('name')} — {artists}")
            li.setData(Qt.UserRole, {"type": "track", "item": track})
            self.list.addItem(li)
        for playlist in ((data.get("playlists") or {}).get("items") or []):
            owner = ((playlist.get("owner") or {}).get("display_name")) or ""
            li = QListWidgetItem(f"Playlist: {playlist.get('name')} — {owner}")
            li.setData(Qt.UserRole, {"type": "playlist", "item": playlist})
            self.list.addItem(li)
        for album in ((data.get("albums") or {}).get("items") or []):
            artists = ", ".join(a.get("name", "") for a in album.get("artists") or [])
            li = QListWidgetItem(f"Album: {album.get('name')} — {artists}")
            li.setData(Qt.UserRole, {"type": "album", "item": album})
            self.list.addItem(li)

    def show_item(self, item):
        payload = item.data(Qt.UserRole) or {}
        self._selected = payload
        kind = payload.get("type")
        obj = payload.get("item") or {}
        if kind == "track":
            artists = ", ".join(a.get("name", "") for a in obj.get("artists") or [])
            self.details.setHtml(
                f"<b>{escape(str(obj.get('name', '')))}</b><br>{escape(artists)}"
                f"<br><br>URI: {escape(str(obj.get('uri', '')))}<br><br>"
                "Choose Play Selected to play this track on your active Spotify Connect device."
            )
        elif kind == "playlist":
            owner = ((obj.get("owner") or {}).get("display_name")) or ""
            self.details.setHtml(
                f"<b>{escape(str(obj.get('name', '')))}</b><br>{escape(str(owner))}"
                f"<br><br>{escape(str(obj.get('description') or ''))}"
                "<br><br>Choose Play Selected to play this playlist on your active Spotify Connect device."
            )
        else:
            self.details.setPlainText(json.dumps(obj, indent=2)[:4000])
            if obj.get("uri"):
                self.details.append("\nChoose Play Selected to play this on your active Spotify Connect device.")
