"""Native, TV-first Jellyfin application for MiddleTV.

MiddleTV talks to Jellyfin's own REST API and renders the result with the
shared TV widgets.  The Jellyfin web client is never embedded: browsing,
searching, item details and playback all live in this native interface.  The
coordinator in this module owns configuration, authentication, networking and
playback reporting; :mod:`apps.jellyfin.ui` owns only presentation.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from PySide6.QtCore import QByteArray, Qt, QTimer, QUrl
from PySide6.QtNetwork import (
    QNetworkAccessManager, QNetworkReply, QNetworkRequest,
)
from PySide6.QtWidgets import (
    QApplication, QLineEdit, QListWidget, QMessageBox, QStackedWidget,
)

from apps.base_app import BaseApp
from apps.jellyfin import auth
from apps.jellyfin.api import (
    JellyfinError,
    api_url,
    authorization_header,
    include_types_for_library,
    items_from_response,
    library_item,
    ms_to_ticks,
    normalize_base_url,
    playback_info_body,
    playback_url_from_info,
    resume_position_ms,
    search_filter,
    session_body,
    to_media_item,
)
from apps.jellyfin.ui import (
    DetailPage, HomePage, LibrariesPage, LoginPage, PlayerPage, SearchPage,
    ServerFormPage, ServersPage, SettingsPage, Sidebar, StatusPage,
)
from core.config import CONFIG_DIR, save_json
from core.media_servers import (
    MediaServerConfigError, load_media_servers, save_media_servers,
)
from core.tv_ui import ArtworkLoader
from apps.jellyfin.api import PLAYABLE_TYPES

logger = logging.getLogger(__name__)

SHARED_PREFIX = "shared:"
DEFAULT_LEGACY_PATH = CONFIG_DIR / "jellyfin.json"
FIELDS = (
    "Overview,Genres,Studios,ProductionYear,PremiereDate,CommunityRating,"
    "OfficialRating,RunTimeTicks,MediaSources,ImageTags,BackdropImageTags,"
    "SeriesId,SeriesName,SeriesPrimaryImageTag,ParentBackdropItemId,"
    "ParentBackdropImageTags,ChildCount,RecursiveItemCount,Status,Album,"
    "AlbumArtist,Artists,IndexNumber,ParentIndexNumber,UserData,DateCreated"
)
IMAGE_TYPES = "Primary,Backdrop"


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _server_slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", str(value or "").lower()).strip("-")
    return slug or "jellyfin"


def _error_detail(body: str) -> str:
    """Pull a short, human-readable message out of a Jellyfin error body."""
    text = str(body or "").strip()
    if not text:
        return ""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        data = None
    if isinstance(data, dict):
        for key in ("Message", "message", "title", "detail"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()[:300]
    return text[:300]


class App(BaseApp):
    """TV-first Jellyfin shell; API and playback logic stay in this coordinator."""

    def __init__(
        self, profile_manager=None, launcher=None, *,
        media_config_path=None, legacy_config_path=None, token_path=None,
    ):
        super().__init__("Jellyfin - MiddleTV")
        self.setObjectName("jellyfinApp")
        self.profile_manager = profile_manager
        self.launcher = launcher
        self.media_config_path = (
            Path(media_config_path) if media_config_path else None
        )
        self.legacy_config_path = Path(legacy_config_path or DEFAULT_LEGACY_PATH)
        self.token_path = Path(token_path) if token_path else None

        self.server_id = ""
        self.server = {}
        self.session = {}
        self._config_error = ""
        self._data_generation = 0
        self._home_pending = 0
        self._home_errors = []
        self._home_resume = []
        self._home_latest = []
        self._views = []
        self._library_loaded = set()
        self._card_index = {}
        self._page_history = []
        self._current_page = None
        self._detail_item = None
        self._detail_serial = 0
        self._detail_related_items = []
        self._detail_row_items = []
        self._detail_row_title = ""
        self._detail_status_text = ""
        self._playback = {}
        self._last_progress_report = 0
        self._auth_expired = False
        self._network = QNetworkAccessManager(self)
        self._replies = set()

        self._build()
        self._connect_ui()
        self._show_page("home", push=False)
        self.settings_page.set_state("", "", "", "Open a server to sign in.")
        # Construction stays network-free; the real boot happens on the next
        # event-loop turn so tests and the launcher can wire signals first.
        QTimer.singleShot(0, self._start)

    # ---- Construction ----------------------------------------------------
    def _build(self):
        self.setStyleSheet(
            "QWidget#jellyfinApp { background: #07090D; }"
        )
        from PySide6.QtWidgets import QHBoxLayout

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.sidebar = Sidebar()
        self.sidebar.setMinimumWidth(250)
        self.sidebar.setMaximumWidth(310)
        self.loader = ArtworkLoader(self)

        self.home_page = HomePage(self.loader)
        self.libraries_page = LibrariesPage(self.loader)
        self.search_page = SearchPage(self.loader)
        self.detail_page = DetailPage(self.loader)
        self.player_page = PlayerPage()
        self.settings_page = SettingsPage()
        self.servers_page = ServersPage()
        self.server_form_page = ServerFormPage()
        self.login_page = LoginPage()
        self.status_page = StatusPage()

        self.stack = QStackedWidget()
        self.pages = {
            "home": self.home_page,
            "libraries": self.libraries_page,
            "search": self.search_page,
            "detail": self.detail_page,
            "player": self.player_page,
            "settings": self.settings_page,
            "servers": self.servers_page,
            "server_form": self.server_form_page,
            "login": self.login_page,
            "status": self.status_page,
        }
        for page in self.pages.values():
            self.stack.addWidget(page)
        outer.addWidget(self.sidebar)
        outer.addWidget(self.stack, 1)

    def _connect_ui(self):
        self.sidebar.navigate.connect(self._open_section)
        self.home_page.cardActivated.connect(self._activate_media)
        self.home_page.heroPlay.connect(self._play_media)
        self.home_page.heroDetails.connect(self._open_detail_from_media)
        self.home_page.navigation.connect(self._move_shelf)
        self.libraries_page.cardActivated.connect(self._activate_media)
        self.libraries_page.navigation.connect(self._move_shelf)
        self.search_page.cardActivated.connect(self._activate_media)
        self.search_page.searchRequested.connect(self._search)
        self.search_page.navigation.connect(self._move_shelf)

        self.detail_page.back.connect(self._go_back)
        self.detail_page.play.connect(self._play_media)
        self.detail_page.playFromStart.connect(
            lambda item: self._play_media(item, 0)
        )
        self.detail_page.relatedActivated.connect(self._open_detail_from_media)
        self.detail_page.rowActivated.connect(self._activate_media)
        self.detail_page.navigation.connect(self._move_shelf)

        self.player_page.back.connect(self._leave_player)
        self.player_page.started.connect(self._playback_started)
        self.player_page.positionChanged.connect(self._playback_progress)
        self.player_page.stopped.connect(self._playback_stopped)
        self.player_page.error.connect(self._playback_error)

        self.settings_page.signIn.connect(self._show_login)
        self.settings_page.signOut.connect(self._sign_out)
        self.settings_page.changeServer.connect(self.show_server_picker)
        self.settings_page.addServer.connect(self._show_server_form)
        self.settings_page.removeServer.connect(self._remove_current_server)
        self.settings_page.refresh.connect(self._refresh_current)

        self.servers_page.connectRequested.connect(self._select_server)
        self.servers_page.addRequested.connect(self._show_server_form)
        self.servers_page.removeRequested.connect(self._remove_server)
        self.servers_page.backRequested.connect(self._go_back)
        self.server_form_page.saveRequested.connect(self._add_server)
        self.server_form_page.backRequested.connect(self._leave_server_form)
        self.login_page.submit.connect(self._login)
        self.login_page.backRequested.connect(self._go_back)
        self.status_page.retryRequested.connect(self._retry)
        self.status_page.serversRequested.connect(self.show_server_picker)
        self.status_page.backRequested.connect(self._go_back)

    # ---- Configuration ---------------------------------------------------
    def load_config(self):
        """Compatibility hook returning the Jellyfin-specific document."""
        return _read_json(self.legacy_config_path)

    def _shared_document(self):
        try:
            self._config_error = ""
            return load_media_servers(self.media_config_path)
        except MediaServerConfigError as error:
            self._config_error = str(error)
            return {"servers": {}, "active_server": "", "primary_server": ""}

    def _all_servers(self):
        """Merge Settings' Jellyfin entries with the legacy Jellyfin list."""
        servers = {}
        shared = self._shared_document()
        for server_id, entry in (shared.get("servers") or {}).items():
            if not isinstance(entry, dict) or str(entry.get("type", "")).lower() != "jellyfin":
                continue
            merged_id = SHARED_PREFIX + str(server_id)
            servers[merged_id] = {
                "id": merged_id,
                "raw_id": str(server_id),
                "name": str(entry.get("name") or server_id),
                "url": str(entry.get("url") or ""),
                "source": "shared",
            }

        legacy = self.load_config()
        legacy_servers = legacy.get("servers") if isinstance(legacy.get("servers"), dict) else {}
        for server_id, entry in legacy_servers.items():
            if not isinstance(entry, dict) or str(server_id).startswith(SHARED_PREFIX):
                continue
            url = str(entry.get("url") or "").strip()
            servers[str(server_id)] = {
                "id": str(server_id),
                "raw_id": str(server_id),
                "name": str(entry.get("name") or server_id),
                "url": url,
                "source": "legacy",
            }
        return servers

    def _preferred_server_id(self, servers):
        legacy = self.load_config()
        active = legacy.get("active_server")
        if isinstance(active, str) and active in servers:
            return active
        shared = self._shared_document()
        active = shared.get("active_server")
        if isinstance(active, str) and active:
            candidate = SHARED_PREFIX + active
            if candidate in servers:
                return candidate
        return next(iter(servers), "")

    def _remember_active(self, server_id):
        document = self.load_config()
        document["active_server"] = str(server_id or "")
        document.setdefault("servers", {})
        try:
            save_json(self.legacy_config_path, document)
        except OSError as error:
            logger.warning("Could not remember the Jellyfin server: %s", error)

    def _server_entry(self, server_id):
        return self._all_servers().get(str(server_id or ""))

    # ---- Boot / server selection ----------------------------------------
    def _start(self):
        servers = self._all_servers()
        if not servers:
            self.show_server_picker()
            return
        server_id = self._preferred_server_id(servers)
        if not server_id:
            self.show_server_picker()
            return
        self._select_server(server_id, remember=False)

    def _select_server(self, server_id, *, remember=True):
        entry = self._server_entry(server_id)
        if entry is None:
            self.show_server_picker()
            return
        self.server_id = entry["id"]
        self.server = entry
        self.session = auth.session_for(self.server_id, self.token_path)
        self._data_generation += 1
        self._auth_expired = False
        if remember:
            self._remember_active(self.server_id)
        self._update_settings_state()

        if self._token() and self._user_id():
            self._show_page("home")
            self._load_home()
        else:
            self._show_login()

    def show_server_picker(self):
        servers = list(self._all_servers().values())
        self.servers_page.set_servers(servers, self.server_id)
        if self._config_error:
            self.servers_page.set_status(self._config_error)
        self._show_page("servers")
        self.servers_page.focus_list()

    def _show_server_form(self):
        self.server_form_page.reset()
        self._show_page("server_form")
        self.server_form_page.focus_name()

    def _leave_server_form(self):
        if self._page_history:
            self._go_back()
        else:
            self.show_server_picker()

    def _add_server(self, name, url):
        try:
            clean_url = normalize_base_url(url)
        except JellyfinError as error:
            self.server_form_page.set_status(str(error))
            return
        server_name = str(name or "").strip()
        if not server_name:
            server_name = QUrl(clean_url).host() or "Jellyfin Server"

        document = self._shared_document()
        if self._config_error:
            self.server_form_page.set_status(self._config_error)
            return
        servers = document.setdefault("servers", {})
        base_id = _server_slug(server_name)
        server_id = base_id
        suffix = 2
        while server_id in servers:
            server_id = f"{base_id}-{suffix}"
            suffix += 1
        servers[server_id] = {
            "name": server_name,
            "type": "jellyfin",
            "url": clean_url,
            "credential_ref": "",
        }
        if not document.get("active_server"):
            document["active_server"] = server_id
        document.setdefault("primary_server", document["active_server"])
        try:
            save_media_servers(document, self.media_config_path)
        except MediaServerConfigError as error:
            self.server_form_page.set_status(str(error))
            return
        self._show_page("servers")
        self._select_server(SHARED_PREFIX + server_id)

    def _remove_server(self, server_id):
        entry = self._server_entry(server_id)
        if entry is None:
            return
        answer = QMessageBox.question(
            self, "Remove Server",
            f"Remove '{entry['name']}' from MiddleTV?\n\nThe Jellyfin server itself is not changed.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        if entry["source"] == "shared":
            document = self._shared_document()
            raw_id = entry["raw_id"]
            document.get("servers", {}).pop(raw_id, None)
            if document.get("active_server") == raw_id:
                document["active_server"] = next(iter(document.get("servers", {})), "")
            if document.get("primary_server") == raw_id:
                document["primary_server"] = document["active_server"]
            try:
                save_media_servers(document, self.media_config_path)
            except MediaServerConfigError as error:
                self.servers_page.set_status(str(error))
                return
        else:
            document = self.load_config()
            document.get("servers", {}).pop(entry["raw_id"], None)
            if document.get("active_server") == entry["raw_id"]:
                document["active_server"] = next(iter(document.get("servers", {})), "")
            try:
                save_json(self.legacy_config_path, document)
            except OSError as error:
                self.servers_page.set_status(f"Could not save the server list: {error}")
                return

        auth.clear_session(server_id, self.token_path)
        if self.server_id == server_id:
            self.server_id = ""
            self.server = {}
            self.session = {}
        self._update_settings_state()
        self.show_server_picker()

    def _remove_current_server(self):
        if self.server_id:
            self._remove_server(self.server_id)

    def _retry(self):
        if self.server_id:
            self._select_server(self.server_id, remember=False)
        elif self._all_servers():
            self.show_server_picker()
        else:
            self._show_server_form()

    def _refresh_current(self):
        if not self.server_id:
            self.show_server_picker()
            return
        self._data_generation += 1
        self._library_loaded.clear()
        self._show_page("home")
        self._load_home()

    # ---- Authentication --------------------------------------------------
    def _token(self):
        return str(self.session.get("access_token") or "")

    def _user_id(self):
        return str(self.session.get("user_id") or "")

    def _user_name(self):
        return str(self.session.get("user_name") or "")

    def _update_settings_state(self, status=""):
        name = str(self.server.get("name") or "")
        url = str(self.server.get("url") or "")
        account = self._user_name()
        signed_in = bool(self._token() and self._user_id())
        if not status and signed_in:
            status = f"Signed in to {name}." if name else "Signed in."
        self.settings_page.set_state(
            name, url, account, status, signed_in=signed_in,
        )
        self.sidebar.set_status(
            f"{name}\n{account}" if name and account else name
        )

    def _show_login(self):
        if not self.server:
            self.show_server_picker()
            return
        self.login_page.set_server(
            str(self.server.get("name") or ""),
            str(self.server.get("url") or ""),
        )
        self.login_page.set_status(
            "" if self._token() else "Sign in with your Jellyfin account.",
            error=False,
        )
        self.login_page.set_busy(False)
        self._show_page("login")
        self.login_page.focus_username()

    def _login(self, username, password):
        if not self.server:
            self.show_server_picker()
            return
        self.login_page.set_busy(True)
        body = {"Username": str(username or ""), "Pw": str(password or "")}

        def success(data):
            data = data if isinstance(data, dict) else {}
            token = str(data.get("AccessToken") or "")
            user = data.get("User") if isinstance(data.get("User"), dict) else {}
            user_id = str(user.get("Id") or "")
            if not token or not user_id:
                self.login_page.set_busy(False)
                self.login_page.set_status(
                    "Jellyfin accepted the request but returned no access token."
                )
                return
            try:
                auth.store_session(
                    self.server_id, token, user_id,
                    str(user.get("Name") or username or ""),
                    str(data.get("ServerId") or ""),
                    path=self.token_path,
                )
            except (OSError, ValueError) as error:
                self.login_page.set_busy(False)
                self.login_page.set_status(f"Could not store the sign-in: {error}")
                return
            self.session = auth.session_for(self.server_id, self.token_path)
            self._auth_expired = False
            self._data_generation += 1
            self._update_settings_state()
            self._show_page("home")
            self._load_home()

        def failure(message):
            self.login_page.set_busy(False)
            text = str(message or "Sign in failed.")
            if "HTTP 401" in text or "HTTP 403" in text:
                text = "Jellyfin rejected that username or password."
            self.login_page.set_status(text)

        self._send(
            "Users/AuthenticateByName", method="POST", body=body,
            token="", user_id="", on_success=success, on_error=failure,
        )

    def _sign_out(self):
        if self.server_id:
            try:
                auth.clear_session(self.server_id, self.token_path)
            except OSError as error:
                self.settings_page.set_state(
                    str(self.server.get("name") or ""),
                    str(self.server.get("url") or ""), "",
                    f"Could not clear the sign-in: {error}",
                )
                return
        self.session = {}
        self._data_generation += 1
        self._view_local_state()
        self._update_settings_state("Signed out.")
        self._show_login()

    def _expire_session(self):
        if self._auth_expired:
            return
        self._auth_expired = True
        if self.server_id:
            try:
                auth.clear_session(self.server_id, self.token_path)
            except OSError:
                pass
        self.session = {}
        self._data_generation += 1
        self.login_page.set_status(
            "Your Jellyfin session expired. Sign in again.", error=False,
        )
        self._update_settings_state("Session expired.")
        self._show_login()

    def _view_local_state(self):
        self.home_page.set_shelf("resume", [])
        self.home_page.set_shelf("latest", [])
        self.home_page.set_shelf("libraries", [])
        self.home_page.set_featured(None)
        self.home_page.set_data_status(
            "Connect to a Jellyfin server to load your library."
        )
        self.search_page.set_results([])
        self._library_loaded.clear()

    # ---- Networking ------------------------------------------------------
    def _send(
        self, path, *, method="GET", params=None, body=None,
        on_success, on_error, token=None, user_id=None, timeout=15,
    ):
        if not self.server.get("url"):
            on_error("No Jellyfin server is selected.")
            return None
        try:
            url = api_url(self.server["url"], path, params)
        except JellyfinError as error:
            on_error(str(error))
            return None
        request = QNetworkRequest(QUrl(url))
        request.setTransferTimeout(max(1, int(timeout * 1000)))
        request.setRawHeader(b"Accept", b"application/json")
        request.setRawHeader(
            b"X-Emby-Authorization",
            authorization_header(
                auth.device_id(),
                self._token() if token is None else str(token),
                self._user_id() if user_id is None else str(user_id),
            ).encode("utf-8"),
        )
        active_token = self._token() if token is None else str(token)
        if active_token:
            request.setRawHeader(b"X-Emby-Token", active_token.encode("utf-8"))

        payload = None
        if body is not None:
            payload = QByteArray(json.dumps(body).encode("utf-8"))
            request.setHeader(
                QNetworkRequest.KnownHeaders.ContentTypeHeader,
                "application/json",
            )

        method = str(method or "GET").upper()
        if method == "GET":
            reply = self._network.get(request)
        elif method == "POST":
            reply = self._network.post(request, payload or QByteArray(b""))
        elif method == "DELETE":
            reply = self._network.deleteResource(request)
        else:
            reply = self._network.sendCustomRequest(
                request, method.encode("ascii"), payload or QByteArray(b""),
            )
        self._replies.add(reply)

        def finish():
            self._replies.discard(reply)
            try:
                status = reply.attribute(
                    QNetworkRequest.Attribute.HttpStatusCodeAttribute
                )
                status_code = status if isinstance(status, int) else None
                network_error = reply.error()
                raw = bytes(reply.readAll()).decode("utf-8", errors="replace")
                if network_error != QNetworkReply.NetworkError.NoError and (
                    status_code is None or status_code < 400
                ):
                    on_error(
                        f"Could not reach {self.server.get('name') or 'Jellyfin'}: "
                        f"{reply.errorString()}"
                    )
                    return
                if status_code is not None and status_code >= 400:
                    if status_code in (401, 403) and active_token:
                        QTimer.singleShot(0, self._expire_session)
                    detail = _error_detail(raw)
                    message = f"Jellyfin returned HTTP {status_code}."
                    if detail:
                        message += f" {detail}"
                    on_error(message)
                    return
                try:
                    data = json.loads(raw) if raw.strip() else {}
                except json.JSONDecodeError:
                    on_error("Jellyfin returned a response MiddleTV could not read.")
                    return
                on_success(data)
            finally:
                try:
                    reply.deleteLater()
                except RuntimeError:
                    pass

        reply.finished.connect(finish)
        return reply

    # ---- Home data -------------------------------------------------------
    def _load_home(self):
        if not self._token() or not self._user_id():
            self._show_login()
            return
        generation = self._data_generation
        self._home_errors = []
        self._home_resume = []
        self._home_latest = []
        self._home_pending = 3
        self.home_page.set_data_status(
            f"Loading your Jellyfin library from {self.server.get('name') or 'Jellyfin'}…"
        )
        self._load_resume(generation)
        self._load_latest(generation)
        self._load_views(generation)

    def _home_step(self, generation, error=None):
        if generation != self._data_generation:
            return
        if error:
            self._home_errors.append(str(error))
        self._home_pending = max(0, self._home_pending - 1)
        if self._home_pending:
            return
        if self._home_errors:
            self.home_page.set_data_status(
                "Some Jellyfin sections could not load: "
                + " · ".join(dict.fromkeys(self._home_errors))
            )
        elif not self._home_resume and not self._home_latest and not self._views:
            self.home_page.set_data_status(
                "Jellyfin returned no libraries or items for this account."
            )
        else:
            name = self.server.get("name") or "Jellyfin"
            user = self._user_name()
            suffix = f" as {user}" if user else ""
            self.home_page.set_data_status(f"Connected to {name}{suffix}.")

        feature = (
            self._home_resume[0] if self._home_resume
            else (self._home_latest[0] if self._home_latest else None)
        )
        self.home_page.set_featured(feature, resume=bool(self._home_resume))

    def _load_resume(self, generation):
        def success(data):
            if generation != self._data_generation:
                return
            items = items_from_response(
                self.server["url"], data, token=self._token(),
            )
            self._home_resume = items
            self.home_page.set_shelf(
                "resume", items,
                "Pick up where you left off" if items else "Nothing in progress",
            )
            self._home_step(generation)

        def failure(message):
            self._home_step(generation, f"Continue Watching: {message}")

        self._send(
            f"Users/{self._user_id()}/Items/Resume",
            params={
                "Limit": 24, "MediaTypes": "Video,Audio",
                "Fields": FIELDS, "ImageTypeLimit": 1,
                "EnableImageTypes": IMAGE_TYPES,
            },
            on_success=success, on_error=failure,
        )

    def _load_latest(self, generation):
        def success(data):
            if generation != self._data_generation:
                return
            rows = data if isinstance(data, list) else []
            items = [
                to_media_item(self.server["url"], row, token=self._token())
                for row in rows if isinstance(row, dict)
            ]
            self._home_latest = items
            self.home_page.set_shelf(
                "latest", items,
                "New in your libraries" if items else "No recent additions",
            )
            self._home_step(generation)

        def failure(message):
            self._home_step(generation, f"Recently Added: {message}")

        self._send(
            f"Users/{self._user_id()}/Items/Latest",
            params={
                "Limit": 24, "Fields": FIELDS, "ImageTypeLimit": 1,
                "EnableImageTypes": IMAGE_TYPES,
            },
            on_success=success, on_error=failure,
        )

    def _load_views(self, generation):
        def success(data):
            if generation != self._data_generation:
                return
            rows = data.get("Items") if isinstance(data, dict) else []
            rows = rows if isinstance(rows, list) else []
            self._views = [row for row in rows if isinstance(row, dict)]
            libraries = [
                library_item(self.server["url"], row, token=self._token())
                for row in self._views
            ]
            self.home_page.set_shelf(
                "libraries", libraries,
                "Movies, shows and music" if libraries else "No libraries",
            )
            self._home_step(generation)

        def failure(message):
            self._home_step(generation, f"Libraries: {message}")

        self._send(
            f"Users/{self._user_id()}/Views",
            params={"Fields": "ChildCount,RecursiveItemCount,ImageTags"},
            on_success=success, on_error=failure,
        )

    # ---- Libraries -------------------------------------------------------
    def _open_section(self, section):
        if section == "home":
            self._show_page("home")
            if self._token() and self._user_id():
                self._load_home()
        elif section == "libraries":
            self._show_page("libraries")
            self._load_libraries_page()
        elif section == "search":
            self._show_page("search")
            QTimer.singleShot(0, self.search_page.focus_input)
        elif section == "settings":
            self._update_settings_state()
            self._show_page("settings")

    def _load_libraries_page(self):
        if not self._token() or not self._user_id():
            self._show_login()
            return
        if not self._views:
            self.libraries_page.set_data_status(
                "Loading your Jellyfin libraries…"
            )

            def success(data):
                rows = data.get("Items") if isinstance(data, dict) else []
                self._views = [
                    row for row in (rows or []) if isinstance(row, dict)
                ]
                self._populate_library_shelves()

            def failure(message):
                self.libraries_page.set_data_status(
                    f"Could not load libraries: {message}"
                )

            self._send(
                f"Users/{self._user_id()}/Views",
                on_success=success, on_error=failure,
            )
            return
        self._populate_library_shelves()

    def _populate_library_shelves(self):
        if not self._views:
            self.libraries_page.set_data_status(
                "Jellyfin returned no libraries for this account."
            )
            return
        self.libraries_page.set_libraries(self._views)
        self.libraries_page.set_data_status(
            f"{len(self._views)} libraries on {self.server.get('name') or 'Jellyfin'}."
        )
        for row in self._views:
            self._load_library_shelf(row)

    def _load_library_shelf(self, library):
        library_id = str(library.get("Id") or "")
        if not library_id:
            return
        collection = str(library.get("CollectionType") or "").lower()
        include = include_types_for_library(collection)
        generation = self._data_generation

        def success(data):
            if generation != self._data_generation:
                return
            items = items_from_response(
                self.server["url"], data, token=self._token(),
            )
            self._library_loaded.add(library_id)
            self.libraries_page.set_library_items(
                library_id, items,
                "Loaded from Jellyfin" if items else "This library is empty.",
            )
            self.libraries_page.data_status.setText(
                f"Libraries on {self.server.get('name') or 'Jellyfin'}. "
                "Use up and down to move between rows."
            )

        def failure(message):
            if generation != self._data_generation:
                return
            self.libraries_page.set_library_items(
                library_id, [], f"Could not load: {message}",
            )

        self._send(
            f"Users/{self._user_id()}/Items",
            params={
                "ParentId": library_id, "Recursive": "true",
                "IncludeItemTypes": include, "SortBy": "SortName",
                "SortOrder": "Ascending", "Limit": 24,
                "Fields": FIELDS, "ImageTypeLimit": 1,
                "EnableImageTypes": IMAGE_TYPES,
            },
            on_success=success, on_error=failure,
        )

    def _open_library(self, item):
        library_id = str(item.raw.get("Id") or "")
        if not library_id:
            return
        self._show_page("libraries")
        libraries = self._views or [item.raw]
        self.libraries_page.set_libraries(libraries)
        if library_id not in self._library_loaded:
            self._load_library_shelf(item.raw)
        QTimer.singleShot(
            0, lambda: self.libraries_page.focus_shelf(library_id, 0)
        )

    # ---- Search ----------------------------------------------------------
    def _search(self, query):
        text = str(query or "").strip()
        if not text:
            return
        if not self._token() or not self._user_id():
            self._show_login()
            return
        self.search_page.set_busy(True)
        generation = self._data_generation

        def success(data):
            if generation != self._data_generation:
                return
            self.search_page.set_busy(False)
            items = items_from_response(
                self.server["url"], data, key="Items", token=self._token(),
            )
            self.search_page.set_results(items)
            if items:
                QTimer.singleShot(0, lambda: self.search_page.results.focus_card(0))

        def failure(message):
            if generation != self._data_generation:
                return
            self.search_page.set_busy(False)
            self.search_page.set_results([])
            self.search_page.hint.setText(f"Search failed: {message}")

        self._send(
            f"Users/{self._user_id()}/Items",
            params={
                "searchTerm": text, "Recursive": "true",
                "IncludeItemTypes": search_filter(), "Limit": 40,
                "SortBy": "SortName", "Fields": FIELDS,
                "ImageTypeLimit": 1, "EnableImageTypes": IMAGE_TYPES,
            },
            on_success=success, on_error=failure,
        )

    # ---- Item details ----------------------------------------------------
    def _open_detail_from_media(self, item):
        self._open_detail(item)

    def _open_detail(self, item):
        if item is None:
            return
        if item.type == "library":
            self._open_library(item)
            return
        self._show_page("detail")
        self._detail_serial += 1
        serial = self._detail_serial
        self._detail_item = item
        self._detail_related_items = []
        self._detail_row_items = []
        self._detail_row_title = ""
        self._detail_status_text = ""
        self._apply_detail(item, status="Loading details from Jellyfin…")
        self.detail_page.focus_primary()

        def success(data):
            if serial != self._detail_serial:
                return
            full = to_media_item(
                self.server["url"], data, token=self._token(),
            )
            self._detail_item = full
            self._apply_detail(full, status="")
            self._load_detail_children(full, serial)

        def failure(message):
            if serial != self._detail_serial:
                return
            self._apply_detail(
                item, status=f"Could not load item details: {message}",
            )

        self._send(
            f"Users/{self._user_id()}/Items/{item.raw.get('Id')}",
            params={"Fields": FIELDS},
            on_success=success, on_error=failure,
        )

    def _load_detail_children(self, item, serial):
        kind = item.type
        raw_id = str(item.raw.get("Id") or "")
        if not raw_id:
            return

        if kind == "series":
            self._send(
                f"Shows/{raw_id}/Seasons",
                params={"UserId": self._user_id(), "Fields": FIELDS},
                on_success=lambda data: self._detail_rows(
                    item, serial, data, "Seasons",
                ),
                on_error=lambda message: self._detail_status(
                    serial, f"Could not load seasons: {message}",
                ),
            )
        elif kind == "season":
            series_id = str(item.raw.get("SeriesId") or "")
            if series_id:
                self._send(
                    f"Shows/{series_id}/Episodes",
                    params={
                        "UserId": self._user_id(), "SeasonId": raw_id,
                        "Fields": FIELDS,
                    },
                    on_success=lambda data: self._detail_rows(
                        item, serial, data, "Episodes",
                    ),
                    on_error=lambda message: self._detail_status(
                        serial, f"Could not load episodes: {message}",
                    ),
                )
        elif kind == "album":
            self._send(
                f"Users/{self._user_id()}/Items",
                params={
                    "ParentId": raw_id, "IncludeItemTypes": "Audio",
                    "SortBy": "ParentIndexNumber,IndexNumber",
                    "Fields": FIELDS,
                },
                on_success=lambda data: self._detail_rows(
                    item, serial, data, "Tracks",
                ),
                on_error=lambda message: self._detail_status(
                    serial, f"Could not load tracks: {message}",
                ),
            )
        elif kind in {"collection", "folder"}:
            self._send(
                f"Users/{self._user_id()}/Items",
                params={
                    "ParentId": raw_id,
                    "IncludeItemTypes": "Movie,Series,Episode,Video,MusicVideo,Audio",
                    "SortBy": "SortName", "Fields": FIELDS,
                },
                on_success=lambda data: self._detail_rows(
                    item, serial, data, "Items",
                ),
                on_error=lambda message: self._detail_status(
                    serial, f"Could not load items: {message}",
                ),
            )

        if kind in {"movie", "series", "episode", "video"}:
            self._send(
                f"Items/{raw_id}/Similar",
                params={
                    "UserId": self._user_id(), "Limit": 12,
                    "Fields": FIELDS,
                },
                on_success=lambda data: self._detail_related(
                    item, serial, data,
                ),
                on_error=lambda message: self._detail_status(
                    serial, f"Related items unavailable: {message}", quiet=True,
                ),
            )

    def _detail_rows(self, item, serial, data, title):
        if serial != self._detail_serial:
            return
        items = items_from_response(
            self.server["url"], data, token=self._token(),
        )
        self._detail_row_items = items
        self._detail_row_title = title
        self._apply_detail(
            item,
            status="" if items else f"Jellyfin returned no {title.lower()}.",
        )
        self.detail_page.focus_primary()

    def _detail_related(self, item, serial, data):
        if serial != self._detail_serial:
            return
        self._detail_related_items = items_from_response(
            self.server["url"], data, token=self._token(),
        )
        self._apply_detail(item)
        self.detail_page.focus_primary()

    def _apply_detail(self, item=None, *, status=None):
        if status is not None:
            self._detail_status_text = status
        self.detail_page.set_item(
            item or self._detail_item,
            related=self._detail_related_items,
            rows=self._detail_row_items,
            row_title=self._detail_row_title,
            status=self._detail_status_text,
        )

    def _detail_status(self, serial, message, quiet=False):
        if serial != self._detail_serial:
            return
        if quiet:
            return
        self._detail_status_text = message
        self.detail_page.set_status(message)

    def _activate_media(self, item):
        if item is None:
            return
        if item.type in PLAYABLE_TYPES:
            self._play_media(item)
        else:
            self._open_detail(item)

    # ---- Playback --------------------------------------------------------
    def _play_media(self, item, start_ms=None):
        if item is None:
            return
        if item.type not in PLAYABLE_TYPES:
            self._open_detail(item)
            return
        if not self._token() or not self._user_id():
            self._show_login()
            return
        raw_id = str(item.raw.get("Id") or "")
        if not raw_id:
            self.detail_page.set_status("This item has no Jellyfin identifier.")
            return
        start = (
            resume_position_ms(item.raw)
            if start_ms is None else max(0, int(start_ms or 0))
        )
        body = playback_info_body(
            self._user_id(), item.raw, ms_to_ticks(start),
        )

        def success(data):
            try:
                url = playback_url_from_info(
                    self.server["url"], item.raw, data, self._token(),
                )
            except JellyfinError as error:
                self._playback_error(str(error), item)
                return
            sources = data.get("MediaSources") if isinstance(data, dict) else []
            source = sources[0] if isinstance(sources, list) and sources else {}
            self._playback = {
                "item": item,
                "play_session_id": str(
                    data.get("PlaySessionId")
                    or (source.get("PlaySessionId") if isinstance(source, dict) else "")
                    or ""
                ),
                "media_source_id": str(
                    (source.get("Id") if isinstance(source, dict) else "")
                    or raw_id
                ),
                "last_position": start,
            }
            self._show_page("player")
            if not self.player_page.play(url, item, start):
                self._playback_error(
                    "Native playback is unavailable in this build.", item,
                )

        def failure(message):
            self._playback_error(message, item)

        self._send(
            f"Items/{raw_id}/PlaybackInfo",
            method="POST", params={"UserId": self._user_id()}, body=body,
            on_success=success, on_error=failure,
        )

    def _playback_error(self, message, item=None):
        text = f"Playback failed: {message}"
        self.player_page.set_status(text)
        if self._current_page == "player":
            return
        if self._current_page == "detail":
            self.detail_page.set_status(text)
        else:
            self.status_page.set_state(
                "Jellyfin playback", text, show_retry=False, show_servers=False,
            )
            self._show_page("status")

    def _playback_body(self, position_ms, paused=False):
        entry = self._playback or {}
        item = entry.get("item")
        if item is None:
            return {}
        return session_body(
            item.raw,
            position_ticks=ms_to_ticks(position_ms),
            paused=paused,
            play_session_id=entry.get("play_session_id", ""),
            media_source_id=entry.get("media_source_id", ""),
        )

    def _playback_started(self, item_id):
        if not self._playback:
            return
        self._playback["last_position"] = 0
        self._send(
            "Sessions/Playing", method="POST",
            body=self._playback_body(0),
            on_success=lambda data: None,
            on_error=lambda message: logger.debug(
                "Jellyfin play report failed: %s", message,
            ),
        )

    def _playback_progress(self, item_id, position, duration):
        if not self._playback:
            return
        self._playback["last_position"] = int(position or 0)
        self._record_local_progress(position, duration)
        # Jellyfin only needs a periodic keep-alive; sending every media tick
        # would flood the server.
        if abs(int(position or 0) - self._last_progress_report) < 10_000:
            return
        self._last_progress_report = int(position or 0)
        self._send(
            "Sessions/Playing/Progress", method="POST",
            body=self._playback_body(position),
            on_success=lambda data: None,
            on_error=lambda message: logger.debug(
                "Jellyfin progress report failed: %s", message,
            ),
        )

    def _playback_stopped(self, item_id, position, duration):
        self._record_local_progress(position, duration)
        if self._playback:
            self._send(
                "Sessions/Playing/Stopped", method="POST",
                body=self._playback_body(position),
                on_success=lambda data: None,
                on_error=lambda message: logger.debug(
                    "Jellyfin stop report failed: %s", message,
                ),
            )
        self._playback = {}
        self._last_progress_report = 0

    def _record_local_progress(self, position, duration):
        """Mirror progress locally for the launcher's Continue Watching."""
        entry = self._playback or {}
        item = entry.get("item")
        if item is None:
            return
        seconds = max(0, int(position or 0)) / 1000.0
        total = max(0, int(duration or 0)) / 1000.0 or (
            max(0, int(item.duration_ms or 0)) / 1000.0
        )
        if not total:
            return
        profile_id = "default"
        if self.profile_manager is not None:
            try:
                profile_id = self.profile_manager.active_id()
            except Exception:
                profile_id = "default"
        try:
            from core.database import Database
            Database().record_watch_progress(
                profile_id, self.server_id,
                str(item.raw.get("Id") or ""),
                item.title, item.type, seconds, total,
            )
        except Exception as error:  # local mirroring must never break playback
            logger.debug("Could not record local watch progress: %s", error)

    def _leave_player(self):
        if self._current_page != "player":
            return
        self._playback = {}
        if self._page_history:
            previous = self._page_history.pop()
            self._show_page(previous, push=False)
        else:
            self._show_page("home", push=False)

    # ---- Page navigation -------------------------------------------------
    def _show_page(self, name, push=True):
        page = self.pages.get(name)
        if page is None:
            return
        if push and self._current_page and self._current_page != name:
            self._page_history.append(self._current_page)
        self.stack.setCurrentWidget(page)
        self._current_page = name
        is_section = name in ("home", "libraries", "search", "settings")
        self.sidebar.setVisible(is_section)
        if is_section:
            self.sidebar.set_active(name)

        if name == "home":
            QTimer.singleShot(0, self.home_page.first_card)
        elif name == "libraries":
            QTimer.singleShot(0, self.libraries_page.first_card)
        elif name == "search":
            QTimer.singleShot(0, self.search_page.focus_input)
        elif name == "settings":
            QTimer.singleShot(0, self.settings_page.focus_primary)
        elif name == "detail":
            QTimer.singleShot(0, self.detail_page.focus_primary)
        elif name == "player":
            QTimer.singleShot(0, self.player_page.focus_primary)
        elif name == "servers":
            QTimer.singleShot(0, self.servers_page.focus_list)
        elif name == "server_form":
            QTimer.singleShot(0, self.server_form_page.focus_name)
        elif name == "login":
            QTimer.singleShot(0, self.login_page.focus_username)
        elif name == "status":
            QTimer.singleShot(0, self.status_page.focus_primary)

    def _go_back(self):
        if not self._page_history:
            if self._current_page in ("detail", "settings", "search", "libraries"):
                self._show_page("home", push=False)
                return True
            if self._current_page == "server_form":
                self.show_server_picker()
                return True
            if self._current_page == "login" and self._all_servers():
                self.show_server_picker()
                return True
            if self._current_page == "status" and self.server_id:
                self._show_page("home", push=False)
                return True
            return False
        previous = self._page_history.pop()
        self._show_page(previous, push=False)
        return True

    def handle_back(self):
        page = self._current_page
        if page == "player":
            self.player_page.stop()
            return True
        if page in ("detail", "settings", "search", "libraries", "server_form",
                    "login", "servers", "status"):
            return self._go_back()
        # The launcher closes a root app whose Back handler returns False.
        return False

    def handle_backspace(self):
        return super().handle_backspace()

    # ---- Status compatibility -------------------------------------------
    def show_loading(self, message="Connecting to your Jellyfin server…"):
        self.status_page.set_state(
            "Jellyfin", message, show_retry=False, show_servers=False,
        )
        self._show_page("status", push=False)
        self.status_page.focus_primary()

    def show_error(self, message):
        server = str(self.server.get("url") or "")
        text = str(message or "Jellyfin could not be reached.")
        if server:
            text += f"\n\n{server}"
        self.status_page.set_state(
            "Jellyfin isn't available", text,
            show_retry=bool(self.server_id), show_servers=True,
        )
        self._show_page("status", push=False)
        self.status_page.focus_primary()

    # ---- TV navigation ---------------------------------------------------
    def _active_shelves(self):
        if self._current_page == "home":
            return [
                self.home_page.shelves[key]
                for key in self.home_page.SHELF_ORDER
            ]
        if self._current_page == "libraries":
            return list(self.libraries_page.shelves.values())
        if self._current_page == "search":
            return [self.search_page.results]
        if self._current_page == "detail":
            return [self.detail_page.related]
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
            if button is focus or button.isAncestorOf(focus):
                current = index
                break
        step = -1 if key in (Qt.Key.Key_Left, Qt.Key.Key_Up) else 1
        self.sidebar.buttons[order[(current + step) % len(order)]].setFocus()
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

    def _page_focus_order(self):
        if self._current_page == "settings":
            return [
                self.settings_page.change_button,
                self.settings_page.add_button,
                self.settings_page.signin_button,
                self.settings_page.signout_button,
                self.settings_page.refresh_button,
                self.settings_page.remove_button,
                self.settings_page.back_button,
            ]
        if self._current_page == "player":
            return [
                self.player_page.back_button,
                self.player_page.seek_back,
                self.player_page.toggle_button,
                self.player_page.seek_forward,
            ]
        if self._current_page == "detail":
            return [
                self.detail_page.back_button,
                self.detail_page.play_button,
                self.detail_page.start_button,
            ]
        if self._current_page == "status":
            return [
                self.status_page.retry_button,
                self.status_page.servers_button,
                self.status_page.back_button,
            ]
        if self._current_page == "servers":
            return [
                self.servers_page.connect_button,
                self.servers_page.add_button,
                self.servers_page.remove_button,
                self.servers_page.back_button,
            ]
        if self._current_page == "login":
            return [
                self.login_page.username,
                self.login_page.password,
            ]
        return []

    def keyPressEvent(self, event):
        key = event.key()
        if key in (
            Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down,
        ):
            focus = QApplication.focusWidget()
            if isinstance(focus, (QLineEdit, QListWidget)):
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
            elif self._page_focus_order() and self._move_focus_list(
                self._page_focus_order(), key,
            ):
                return
        super().keyPressEvent(event)

    def handle_gamepad_action(self, action):
        if action == "previous_section":
            if self._move_shelf(Qt.Key.Key_Up) or self._move_sidebar(Qt.Key.Key_Up):
                return True
            if self._move_focus_list(self._page_focus_order(), Qt.Key.Key_Up):
                return True
        elif action == "next_section":
            if self._move_shelf(Qt.Key.Key_Down) or self._move_sidebar(Qt.Key.Key_Down):
                return True
            if self._move_focus_list(self._page_focus_order(), Qt.Key.Key_Down):
                return True
        # None lets GamepadNavigation apply its standard key fallback.
        return None
