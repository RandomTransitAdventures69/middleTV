"""Real HTTP-level regressions for Spotify search URL, headers and UI results."""

import json
import os
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock
from urllib.parse import parse_qs, urlsplit

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")
_TEST_DATA = tempfile.TemporaryDirectory(prefix="middletv-spotify-search-tests-")
os.environ.setdefault("MIDDLETV_DATA_DIR", _TEST_DATA.name)

from PySide6.QtWidgets import QApplication  # noqa: E402

from apps.spotify.app import SPOTIFY_SEARCH_LIMIT, App as SpotifyApp  # noqa: E402
from core.api import APIIntegrationError, APIIntegrations, Service  # noqa: E402


SEARCH_PAYLOAD = {
    "tracks": {"items": [{
        "uri": "spotify:track:1", "name": "Neon Skyline",
        "artists": [{"name": "Night Drive"}],
        "album": {"name": "After Dark", "images": [{"url": "http://127.0.0.1/art.jpg"}]},
        "duration_ms": 225000,
    }]},
    "playlists": {"items": [{
        "uri": "spotify:playlist:1", "name": "Late Night Drive",
        "owner": {"display_name": "MiddleTV"}, "tracks": {"total": 12},
    }]},
    "albums": {"items": [{
        "uri": "spotify:album:1", "name": "After Dark",
        "artists": [{"name": "Night Drive"}], "total_tracks": 9,
    }]},
    "artists": {"items": [{
        "id": "artist-1", "uri": "spotify:artist:1", "name": "Night Drive",
        "followers": {"total": 1200}, "genres": ["synthpop"],
    }]},
}


class RecordingHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.requests.append({
            "path": self.path,
            "headers": {key.lower(): value for key, value in self.headers.items()},
        })
        body = getattr(self.server, "body", json.dumps(SEARCH_PAYLOAD))
        status = getattr(self.server, "status", 200)
        encoded = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def log_message(self, *_):
        return


class SpotifySearchHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), RecordingHandler)
        self.server.requests = []
        self.server.status = 200
        self.server.body = json.dumps(SEARCH_PAYLOAD)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

        base_url = f"http://127.0.0.1:{self.server.server_port}/v1"
        self.token_patcher = mock.patch(
            "apps.spotify.app._load_tokens",
            return_value={"access_token": "test-token"},
        )
        self.token_patcher.start()
        self.addCleanup(self.token_patcher.stop)
        warning_patcher = mock.patch("apps.spotify.app.QMessageBox.warning")
        info_patcher = mock.patch("apps.spotify.app.QMessageBox.information")
        warning_patcher.start()
        info_patcher.start()
        self.addCleanup(warning_patcher.stop)
        self.addCleanup(info_patcher.stop)
        with mock.patch("apps.spotify.app.SPOTIFY_API", base_url), mock.patch(
            "apps.spotify.app.keyring", None
        ), mock.patch("apps.spotify.app.QTimer.singleShot"):
            # Suppress the deferred real-data fetch: these tests inspect search
            # requests only and the local server is not a Spotify home API.
            self.window = SpotifyApp()
        self.addCleanup(self.window.close)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def _pump(self, predicate, timeout=3.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.qapp.processEvents()
            if predicate():
                return True
            time.sleep(0.01)
        self.qapp.processEvents()
        return bool(predicate())

    def _last_request(self):
        self.assertTrue(self.server.requests, "No HTTP request reached the test server")
        return self.server.requests[-1]

    def test_build_url_rejects_and_normalizes_whitespace(self):
        # Leading/trailing whitespace is normalized away; internal whitespace
        # is rejected before a malformed URL can reach Spotify.
        with self.assertRaises(APIIntegrationError) as bad_path:
            APIIntegrations.build_url(
                "https://api.spotify.com/v1", "sea rch", {"q": "e"}
            )
        self.assertIn("whitespace", str(bad_path.exception))

        with self.assertRaises(APIIntegrationError) as bad_base:
            APIIntegrations.build_url(
                "https://api.spotify.com/v1 /", "/search", {"q": "e"}
            )
        self.assertIn("whitespace", str(bad_base.exception))

        clean = APIIntegrations.build_url(
            " https://api.spotify.com/v1/ ", " /search ", {"q": "rock & roll"}
        )
        self.assertEqual(
            clean,
            "https://api.spotify.com/v1/search?q=rock+%26+roll",
        )
        self.assertFalse(any(character.isspace() for character in clean))

    def test_search_passes_query_params_separately(self):
        self.assertEqual(
            SPOTIFY_SEARCH_LIMIT, 10,
            "Spotify /search rejects limit values above 10 with HTTP 400",
        )
        with mock.patch.object(self.window.api, "request_async", return_value=None) as request:
            self.window.search("  a b  ")
        args, kwargs = request.call_args
        self.assertEqual(args[0], "spotify_api")
        self.assertEqual(args[1], "search")
        self.assertEqual(kwargs["method"], "GET")
        self.assertEqual(
            kwargs["params"],
            {"q": "a b", "type": "track,playlist,album,artist", "limit": 10},
        )
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test-token")
        self.assertEqual(kwargs["headers"]["Accept"], "application/json")
        self.assertEqual(self.window.last_search_query, "a b")

    def test_search_requests_and_ui_for_word_char_space_and_special_queries(self):
        cases = [
            "e",                 # single character from the bug report
            "midnight city",     # ordinary words with a space
            "  spaced out  ",    # surrounding whitespace must be stripped
            "rock & roll",       # reserved special characters
            "café+crime",        # non-ASCII and plus sign
        ]
        for query in cases:
            with self.subTest(query=query):
                self.server.requests.clear()
                self.window.api.last_status = None
                self.window.search(query)
                expected_query = query.strip()
                self.assertEqual(self.window.last_search_query, expected_query)
                self.assertTrue(
                    self._pump(lambda: self.window.api.last_status is not None),
                    "No HTTP response was captured",
                )

                request = self._last_request()
                parsed = urlsplit(request["path"])
                self.assertEqual(parsed.path, "/v1/search")
                self.assertNotIn(" ", request["path"])
                self.assertNotIn("%20", request["path"])
                params = parse_qs(parsed.query)
                self.assertEqual(params["q"], [expected_query])
                self.assertEqual(params["type"], ["track,playlist,album,artist"])
                self.assertEqual(params["limit"], ["10"])

                headers = request["headers"]
                self.assertEqual(headers["authorization"], "Bearer test-token")
                self.assertEqual(headers["accept"], "application/json")
                self.assertEqual(headers["user-agent"], "MiddleTV")

                self.assertEqual(self.window.api.last_status, 200)
                self.assertIs(
                    self.window.stack.currentWidget(), self.window.search_page
                )
                self.assertEqual(len(self.window.search_page.results.cards), 4)
                for card in self.window.search_page.results.cards:
                    self.assertEqual(card.item.source, "spotify")
                    self.assertFalse(card.item.uri.startswith("mock:"))
                self.assertIn("4 result(s)", self.window.search_page.hint.text())

    def test_whitespace_only_query_makes_no_request(self):
        self.server.requests.clear()
        self.window.search("   ")
        self.qapp.processEvents()
        self.assertEqual(self.server.requests, [])
        self.assertEqual(self.window.last_search_query, "")

    def test_search_path_whitespace_is_stripped_before_request(self):
        self.server.requests.clear()
        self.window.api.last_status = None
        self.window._api(
            " /search ", {"q": "e", "type": "track", "limit": 1},
            on_success=lambda data: None,
            on_error=lambda error: None,
        )
        self.assertTrue(self._pump(lambda: self.window.api.last_status is not None))
        request = self._last_request()
        self.assertEqual(urlsplit(request["path"]).path, "/v1/search")
        self.assertNotIn(" ", request["path"])

    def test_null_result_entries_do_not_crash_legacy_list(self):
        payload = {
            "tracks": {"items": [None, {
                "uri": "spotify:track:2", "name": "Still Works",
                "artists": [None, {"name": "Artist"}], "album": {},
            }]},
            "playlists": {"items": [None]},
            "albums": {"items": [None]},
        }
        self.window._show_search_results(payload)
        self.assertEqual(len(self.window.search_page.results.cards), 1)
        self.assertEqual(self.window.list.count(), 1)
        self.assertEqual(
            self.window.search_page.results.cards[0].item.title, "Still Works"
        )

    def test_http_400_status_and_body_are_captured(self):
        self.server.status = 400
        self.server.body = (
            '{"error":{"status":400,"message":"No search query has been provided"}}'
        )
        self.window.search("bad")
        self.assertTrue(self._pump(lambda: self.window.api.last_status == 400))

        request = self._last_request()
        parsed = urlsplit(request["path"])
        self.assertEqual(parsed.path, "/v1/search")
        self.assertFalse(any(character.isspace() for character in request["path"]))
        self.assertEqual(parse_qs(parsed.query)["q"], ["bad"])

        self.assertEqual(self.window.api.last_status, 400)
        self.assertIn(
            "No search query has been provided",
            self.window.api.last_response_body,
        )
        self.assertEqual(self.window.last_search_error["status"], 400)
        self.assertIn(
            "No search query has been provided",
            self.window.last_search_error["body"],
        )
        self.assertTrue(self.window.last_search_error["url"].startswith(
            f"http://127.0.0.1:{self.server.server_port}/v1/search?"
        ))

    def test_registered_base_url_has_no_hidden_space(self):
        service = self.window.api.services["spotify_api"]
        self.assertEqual(service, Service(f"http://127.0.0.1:{self.server.server_port}/v1"))
        self.assertFalse(any(character.isspace() for character in service.base_url))


if __name__ == "__main__":
    unittest.main()
