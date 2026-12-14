"""Native Jellyfin data mapping, configuration and TV navigation tests."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TEST_DATA = tempfile.TemporaryDirectory(prefix="middletv-jellyfin-tests-")
os.environ.setdefault("MIDDLETV_DATA_DIR", _TEST_DATA.name)

from PySide6.QtWidgets import QApplication  # noqa: E402

from apps.jellyfin import auth  # noqa: E402
from apps.jellyfin.api import (  # noqa: E402
    JellyfinError,
    api_url,
    image_url,
    items_from_response,
    library_item,
    normalize_base_url,
    playback_url_from_info,
    primary_image_url,
    to_media_item,
)
from apps.jellyfin.app import SHARED_PREFIX, App as JellyfinApp  # noqa: E402
from core.media_servers import save_media_servers  # noqa: E402

APP_SOURCE = Path(__file__).resolve().parents[1] / "apps" / "jellyfin" / "app.py"


def _movie(**overrides):
    raw = {
        "Id": "movie-1",
        "Name": "A Real Movie",
        "Type": "Movie",
        "ProductionYear": 2021,
        "RunTimeTicks": 72_000_000_000,
        "Overview": "From the server.",
        "Genres": ["Drama"],
        "OfficialRating": "PG-13",
        "CommunityRating": 7.5,
        "ImageTags": {"Primary": "tag-1"},
        "UserData": {"PlaybackPositionTicks": 600_000_000},
    }
    raw.update(overrides)
    return raw


class ApiMappingTests(unittest.TestCase):
    def test_server_urls_are_normalized_and_credentials_rejected(self):
        self.assertEqual(normalize_base_url("media.local:8096/"), "http://media.local:8096")
        for value in (
            "", "ftp://server", "http://user:pass@server", "http://server:bad",
            "http://server/with space",
        ):
            with self.subTest(value=value), self.assertRaises(JellyfinError):
                normalize_base_url(value)

    def test_api_urls_encode_query_and_reject_whitespace(self):
        url = api_url("http://media.local:8096", "Items", {"searchTerm": "a b"})
        self.assertEqual(url, "http://media.local:8096/Items?searchTerm=a+b")
        with self.assertRaises(JellyfinError):
            api_url("http://media.local:8096", "Items/ bad")

    def test_images_use_the_account_token_only_when_present(self):
        self.assertNotIn("api_key", image_url("http://media.local:8096", "id"))
        self.assertIn(
            "api_key=secret-token",
            image_url("http://media.local:8096", "id", token="secret-token"),
        )
        self.assertIn(
            "api_key=secret-token",
            primary_image_url(
                "http://media.local:8096", _movie(), token="secret-token",
            ),
        )

    def test_movie_maps_real_metadata_and_resume_position(self):
        item = to_media_item("http://media.local:8096", _movie(), token="t")
        self.assertEqual(item.type, "movie")
        self.assertEqual(item.title, "A Real Movie")
        self.assertEqual(item.source, "jellyfin")
        self.assertEqual(item.duration, "2:00:00")
        self.assertIn("2021", item.subtitle)
        self.assertEqual(item.raw["Id"], "movie-1")
        self.assertIn("api_key=t", item.image_url)
        self.assertEqual(item.extra["Rating"], "PG-13")
        self.assertEqual(item.extra["Genres"], "Drama")
        self.assertEqual(item.extra["Resume"], "1:00")

    def test_episode_uses_series_label_and_series_art(self):
        raw = {
            "Id": "episode-1",
            "Name": "Pilot",
            "Type": "Episode",
            "SeriesId": "series-1",
            "SeriesName": "A Show",
            "SeriesPrimaryImageTag": "series-tag",
            "ParentIndexNumber": 1,
            "IndexNumber": 2,
        }
        item = to_media_item("http://media.local:8096", raw, token="t")
        self.assertEqual(item.type, "episode")
        self.assertEqual(item.subtitle, "A Show · S01E02")
        self.assertIn("Items/series-1/Images/Primary", item.image_url)
        self.assertIn("api_key=t", item.image_url)

    def test_library_and_item_list_mapping(self):
        library = library_item(
            "http://media.local:8096",
            {"Id": "lib-1", "Name": "Movies", "CollectionType": "movies"},
        )
        self.assertEqual(library.type, "library")
        self.assertEqual(library.title, "Movies")
        self.assertEqual(library.uri, "jellyfin://library/lib-1")
        items = items_from_response(
            "http://media.local:8096",
            {"Items": [_movie()]},
            token="t",
        )
        self.assertEqual([item.title for item in items], ["A Real Movie"])

    def test_playback_url_comes_from_playback_info(self):
        info = {"MediaSources": [{
            "Id": "source-1",
            "TranscodingUrl": "/videos/movie-1/stream?static=true&MediaSourceId=source-1",
        }]}
        url = playback_url_from_info(
            "http://media.local:8096", _movie(), info, token="t",
        )
        self.assertTrue(url.startswith("http://media.local:8096/videos/movie-1/stream?"))
        self.assertIn("api_key=t", url)
        with self.assertRaises(JellyfinError):
            playback_url_from_info(
                "http://media.local:8096", _movie(), {"MediaSources": []},
            )


class TokenStoreTests(unittest.TestCase):
    def test_sessions_round_trip_in_a_private_document(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tokens.json"
            auth.store_session(
                "server-1", "secret-token", "user-1", "Alice", "jf-1", path=path,
            )
            session = auth.session_for("server-1", path=path)
            self.assertEqual(session["access_token"], "secret-token")
            self.assertEqual(session["user_id"], "user-1")
            self.assertEqual(session["user_name"], "Alice")
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            auth.clear_session("server-1", path=path)
            self.assertEqual(auth.session_for("server-1", path=path), {})

    def test_invalid_token_documents_are_ignored(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tokens.json"
            path.write_text(
                json.dumps({"servers": {"bad": {"access_token": "", "user_id": "u"}}}),
                encoding="utf-8",
            )
            self.assertEqual(auth.load_tokens(path)["servers"], {})


class AppConfigurationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="middletv-jellyfin-app-")
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.media_path = self.root / "media.json"
        self.legacy_path = self.root / "jellyfin.json"
        self.token_path = self.root / "tokens.json"

    def window(self):
        window = JellyfinApp(
            media_config_path=self.media_path,
            legacy_config_path=self.legacy_path,
            token_path=self.token_path,
        )
        self.addCleanup(window.close)
        return window

    def write_legacy(self, data):
        self.legacy_path.write_text(json.dumps(data), encoding="utf-8")

    def test_legacy_and_shared_jellyfin_servers_are_merged(self):
        self.write_legacy({
            "active_server": "home",
            "servers": {"home": {"name": "Home", "url": "http://home.local:8096"}},
        })
        save_media_servers({
            "servers": {
                "living": {
                    "name": "Living Room", "type": "jellyfin",
                    "url": "http://living.local:8096",
                },
                "plex": {
                    "name": "Plex", "type": "plex", "url": "http://plex.local:32400",
                },
            },
            "active_server": "living",
            "primary_server": "living",
        }, self.media_path)
        window = self.window()
        servers = window._all_servers()
        self.assertIn("home", servers)
        self.assertIn(SHARED_PREFIX + "living", servers)
        self.assertNotIn(SHARED_PREFIX + "plex", servers)
        self.assertEqual(window._preferred_server_id(servers), "home")

    def test_start_without_servers_opens_the_server_picker(self):
        window = self.window()
        window._start()
        self.assertEqual(window._current_page, "servers")
        self.assertIn("No Jellyfin server", window.servers_page.status.text())

    def test_start_with_saved_session_goes_directly_home(self):
        self.write_legacy({
            "active_server": "home",
            "servers": {"home": {"name": "Home", "url": "http://home.local:8096"}},
        })
        auth.store_session("home", "token", "user", "Alice", path=self.token_path)
        window = self.window()
        with mock.patch.object(window, "_load_home") as load_home:
            window._start()
        self.assertEqual(window._current_page, "home")
        self.assertEqual(window.server_id, "home")
        load_home.assert_called_once_with()

    def test_start_without_session_opens_native_login(self):
        self.write_legacy({
            "active_server": "home",
            "servers": {"home": {"name": "Home", "url": "http://home.local:8096"}},
        })
        window = self.window()
        window._start()
        self.assertEqual(window._current_page, "login")
        self.assertIn("Home", window.login_page.server.text())

    def test_adding_a_server_writes_shared_configuration(self):
        window = self.window()
        window._show_server_form()
        self.assertEqual(window._current_page, "server_form")
        self.assertTrue(callable(window.server_form_page.focus_name))
        window._add_server("Living Room", "living.local:8096/")
        document = json.loads(self.media_path.read_text(encoding="utf-8"))
        self.assertIn("living-room", document["servers"])
        self.assertEqual(
            document["servers"]["living-room"]["url"], "http://living.local:8096",
        )
        self.assertEqual(window.server_id, SHARED_PREFIX + "living-room")
        self.assertEqual(window._current_page, "login")

    def test_home_loads_only_real_server_data(self):
        window = self.window()
        window.server = {
            "id": "home", "name": "Home", "url": "http://home.local:8096",
        }
        window.server_id = "home"
        window.session = {
            "access_token": "token", "user_id": "user", "user_name": "Alice",
        }
        requests = {}

        def send(path, **kwargs):
            requests[path] = kwargs
            return None

        window._send = send
        window._load_home()
        self.assertEqual(len(requests), 3)
        requests["Users/user/Items/Resume"]["on_success"]({
            "Items": [_movie()],
        })
        requests["Users/user/Items/Latest"]["on_success"]([_movie(Id="movie-2", Name="New")])
        requests["Users/user/Views"]["on_success"]({
            "Items": [{"Id": "lib-1", "Name": "Movies", "CollectionType": "movies"}],
        })
        self.assertEqual(
            [card.item.title for card in window.home_page.shelves["resume"].cards],
            ["A Real Movie"],
        )
        self.assertEqual(
            [card.item.title for card in window.home_page.shelves["latest"].cards],
            ["New"],
        )
        self.assertEqual(
            [card.item.title for card in window.home_page.shelves["libraries"].cards],
            ["Movies"],
        )
        self.assertIn("Connected to Home", window.home_page.data_status.text())

    def test_home_reports_explicit_failure_instead_of_substituting_data(self):
        window = self.window()
        window.server = {
            "id": "home", "name": "Home", "url": "http://home.local:8096",
        }
        window.server_id = "home"
        window.session = {"access_token": "token", "user_id": "user"}
        requests = {}

        def send(path, **kwargs):
            requests[path] = kwargs

        window._send = send
        window._load_home()
        for request in requests.values():
            request["on_error"]("Jellyfin returned HTTP 503.")
        self.assertIn("could not load", window.home_page.data_status.text())
        self.assertEqual(window.home_page.shelves["resume"].cards, [])
        self.assertEqual(window.home_page.shelves["latest"].cards, [])

    def test_sign_out_clears_the_private_session_and_opens_login(self):
        self.write_legacy({
            "active_server": "home",
            "servers": {"home": {"name": "Home", "url": "http://home.local:8096"}},
        })
        auth.store_session("home", "token", "user", "Alice", path=self.token_path)
        window = self.window()
        window._start()
        window._sign_out()
        self.assertEqual(window._current_page, "login")
        self.assertEqual(auth.session_for("home", path=self.token_path), {})

    def test_detail_load_clears_the_loading_message(self):
        window = self.window()
        window.server = {
            "id": "home", "name": "Home", "url": "http://home.local:8096",
        }
        window.server_id = "home"
        window.session = {"access_token": "token", "user_id": "user"}
        sent = {}

        def send(path, **kwargs):
            sent[path] = kwargs

        window._send = send
        from apps.jellyfin.api import to_media_item

        window._open_detail(to_media_item(
            "http://home.local:8096", _movie(), token="token",
        ))
        self.assertIn("Loading", window.detail_page.status.text())
        sent["Users/user/Items/movie-1"]["on_success"](_movie())
        self.assertEqual(window.detail_page.status.text(), "")
        sent["Items/movie-1/Similar"]["on_success"]({"Items": []})
        self.assertEqual(window.detail_page.status.text(), "")

    def test_detail_back_uses_native_page_history(self):
        window = self.window()
        window._show_page("home", push=False)
        window._show_page("detail", push=False)
        window._page_history = ["home"]
        self.assertTrue(window.handle_back())
        self.assertEqual(window._current_page, "home")

    def test_back_key_returns_from_detail(self):
        window = self.window()
        window._show_page("home", push=False)
        window._show_page("detail", push=False)
        window._page_history = ["home"]
        self.assertTrue(window.handle_back())
        self.assertEqual(window._current_page, "home")

    def test_app_no_longer_imports_or_uses_a_web_view(self):
        source = APP_SOURCE.read_text(encoding="utf-8")
        self.assertNotIn("QWebEngine", source)
        self.assertNotIn("QWebEngineView", source)
        window = self.window()
        self.assertFalse(hasattr(window, "browser"))


if __name__ == "__main__":
    unittest.main()
