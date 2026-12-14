"""Embedded Spotify web bridge and real-data regressions."""

import json
import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TEST_DATA = tempfile.TemporaryDirectory(prefix="middletv-spotify-web-tests-")
os.environ.setdefault("MIDDLETV_DATA_DIR", _TEST_DATA.name)

from PySide6.QtWidgets import QApplication  # noqa: E402

from apps.spotify.app import App as SpotifyApp  # noqa: E402
from apps.spotify.webview import (  # noqa: E402
    INDEX_FILE,
    WEB_DIR,
    SpotifyWebBridge,
    build_now,
    build_snapshot,
    item_to_dict,
)


def _playlist(index=1):
    return {
        "id": f"web-playlist-{index}",
        "uri": f"spotify:playlist:web-{index}",
        "name": f"Real Web Playlist {index}",
        "owner": {"display_name": "Web Owner"},
        "tracks": {"total": 2},
        "description": "Real API description.",
        "images": [{"url": "https://example.invalid/cover.jpg"}],
        "external_urls": {"spotify": "https://open.spotify.com/playlist/web"},
    }


def _track(index=1):
    return {
        "id": f"web-track-{index}",
        "uri": f"spotify:track:web-{index}",
        "name": f"Real Web Track {index}",
        "artists": [{"name": "Web Artist"}],
        "album": {"name": "Web Album", "release_date": "2026-02-01"},
        "duration_ms": 201000,
        "track_number": index,
        "external_urls": {"spotify": "https://open.spotify.com/track/web"},
    }


class SpotifyWebUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def setUp(self):
        patcher = mock.patch("apps.spotify.app._load_tokens", return_value={})
        patcher.start()
        self.addCleanup(patcher.stop)
        with mock.patch("apps.spotify.app.keyring", None):
            self.window = SpotifyApp()
        self.window.tokens = {
            "access_token": "web-access-token",
            "refresh_token": "web-refresh-token",
        }

    def tearDown(self):
        self.window.close()
        self.qapp.processEvents()

    def test_serialized_item_keeps_real_metadata_and_explicit_unknown(self):
        track = self.window._track_item(_track(2))
        payload = item_to_dict(track)
        self.assertEqual(payload["title"], "Real Web Track 2")
        self.assertEqual(payload["artist"], "Web Artist")
        self.assertEqual(payload["album"], "Web Album")
        self.assertEqual(payload["duration"], "3:21")
        self.assertEqual(payload["source"], "spotify")
        self.assertTrue(payload["uri"].startswith("spotify:track:"))
        self.assertIn({"label": "Artist", "value": "Web Artist"}, payload["metadata"])

        empty = item_to_dict(self.window._track_item({}))
        self.assertEqual(empty["title"], "Unknown")
        self.assertEqual(empty["source"], "spotify")

    def test_snapshot_uses_only_populated_spotify_shelves(self):
        self.window._home_playlists({"items": [_playlist(1)]})
        self.window._home_recent({"items": [{"track": _track(1)}]})
        self.window._saved_albums_received({
            "items": [{
                "album": {
                    "name": "Real Saved Album",
                    "uri": "spotify:album:web",
                    "artists": [{"name": "Web Artist"}],
                }
            }]
        })

        snapshot = build_snapshot(self.window)
        self.assertTrue(snapshot["connected"])
        self.assertEqual(snapshot["status"], "Connected · Spotify API data")
        self.assertEqual(snapshot["hero"]["item"]["title"], "Real Web Playlist 1")
        self.assertEqual(snapshot["hero"]["kicker"], "FROM YOUR LIBRARY")

        home_shelves = {shelf["key"]: shelf for shelf in snapshot["shelves"]}
        self.assertEqual(
            [item["title"] for item in home_shelves["playlists"]["items"]],
            ["Real Web Playlist 1"],
        )
        self.assertEqual(
            [item["title"] for item in home_shelves["recent"]["items"]],
            ["Real Web Track 1"],
        )
        library_shelves = {shelf["key"]: shelf for shelf in snapshot["library"]}
        self.assertEqual(
            [item["title"] for item in library_shelves["albums"]["items"]],
            ["Real Saved Album"],
        )
        for shelf in snapshot["shelves"] + snapshot["library"]:
            for item in shelf["items"]:
                self.assertFalse(str(item["uri"]).startswith("mock:"))
                self.assertEqual(item["source"], "spotify")

    def test_bridge_never_returns_refresh_token_to_the_page(self):
        bridge = SpotifyWebBridge(self.window)
        self.assertEqual(bridge.accessToken(), "web-access-token")
        self.assertNotEqual(bridge.accessToken(), "web-refresh-token")
        self.assertNotIn("refresh_token", bridge.snapshot())

    def test_bridge_search_maps_real_search_payload(self):
        bridge = SpotifyWebBridge(self.window)
        received = []
        failed = []
        bridge.searchResults.connect(received.append)
        bridge.searchFailed.connect(failed.append)

        def fake_api(path, params=None, *, on_success, on_error=None, **kwargs):
            self.assertEqual(path, "/search")
            self.assertEqual(params["limit"], 10)
            on_success({
                "tracks": {"items": [_track(1)]},
                "playlists": {"items": [_playlist(2)]},
                "albums": {"items": []},
            })

        with mock.patch.object(self.window, "_api_silent", side_effect=fake_api):
            bridge.search("web artist")

        self.assertEqual(failed, [])
        results = json.loads(received[0])
        self.assertEqual(
            [item["title"] for item in results],
            ["Real Web Track 1", "Real Web Playlist 2"],
        )
        self.assertTrue(all(item["source"] == "spotify" for item in results))

    def test_bridge_detail_uses_real_track_list(self):
        bridge = SpotifyWebBridge(self.window)
        received = []
        failed = []
        bridge.detailReady.connect(received.append)
        bridge.detailFailed.connect(failed.append)

        def fake_api(path, params=None, *, on_success, on_error=None, **kwargs):
            self.assertEqual(path, "/playlists/web-1")
            on_success({
                "name": "Real Web Playlist 1",
                "uri": "spotify:playlist:web-1",
                "tracks": {"items": [{"track": _track(1)}, {"track": _track(2)}]},
            })

        with mock.patch.object(self.window, "_api_silent", side_effect=fake_api):
            bridge.openDetail(json.dumps({
                "type": "playlist",
                "uri": "spotify:playlist:web-1",
                "title": "Real Web Playlist 1",
            }))

        self.assertEqual(failed, [])
        payload = json.loads(received[0])
        self.assertEqual(
            [track["title"] for track in payload["tracks"]],
            ["Real Web Track 1", "Real Web Track 2"],
        )
        self.assertEqual(payload["status"], "Track list from Spotify.")

    def test_bridge_play_item_uses_connect_without_fabricating_content(self):
        bridge = SpotifyWebBridge(self.window)
        with mock.patch.object(self.window, "play_selected") as play_selected:
            bridge.playItem(json.dumps(item_to_dict(self.window._track_item(_track(3)))))
            play_selected.assert_called_once_with()

        self.assertEqual(self.window._selected["type"], "track")
        self.assertEqual(self.window._selected["item"]["uri"], "spotify:track:web-3")
        self.assertIsNotNone(self.window.current_track)
        self.assertEqual(self.window.current_track.title, "Real Web Track 3")

    def test_embedded_assets_are_local_and_remote_navigation_is_blocked(self):
        self.assertTrue(INDEX_FILE.exists())
        self.assertTrue((WEB_DIR / "styles.css").exists())
        self.assertTrue((WEB_DIR / "app.js").exists())
        html = INDEX_FILE.read_text(encoding="utf-8")
        script = (WEB_DIR / "app.js").read_text(encoding="utf-8")
        self.assertIn("qrc:///qtwebchannel/qwebchannel.js", html)
        self.assertIn("middleSpotify", script)
        self.assertNotIn("access_token\":", script)
        self.assertNotIn("refresh_token", script)
        self.assertNotIn("mock:", script.lower())

    def test_now_payload_reports_real_playback_fields(self):
        self.window.current_track = self.window._track_item(_track(4))
        self.window.is_playing = True
        self.window.position_ms = 61000
        self.window.duration_ms = 201000
        self.window.volume = 42
        self.window.device_id = "web-device"
        self.window.devices = [{"id": "web-device", "name": "Living Room"}]

        now = build_now(self.window)
        self.assertTrue(now["is_playing"])
        self.assertEqual(now["device"], "Living Room")
        self.assertEqual(now["position_ms"], 61000)
        self.assertEqual(now["duration_ms"], 201000)
        self.assertEqual(now["volume"], 42)
        self.assertEqual(now["title"], "Real Web Track 4")
        self.assertIn("Artist: Web Artist", now["subtitle"])


if __name__ == "__main__":
    unittest.main()
