"""TV-first Spotify layout, navigation and real-data-only regressions."""

import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TEST_DATA = tempfile.TemporaryDirectory(prefix="middletv-spotify-ui-tests-")
os.environ.setdefault("MIDDLETV_DATA_DIR", _TEST_DATA.name)

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from apps.spotify import app as spotify_app_module  # noqa: E402
from apps.spotify.app import App as SpotifyApp  # noqa: E402


# These are API-shaped fixtures used only by tests. Production UI never creates
# playlist, track or album content itself.
def _playlist_payload(index):
    return {
        "id": f"fixture-playlist-{index}",
        "uri": f"spotify:playlist:fixture-{index}",
        "name": f"API Fixture Playlist {index}",
        "owner": {"display_name": "Fixture Owner"},
        "tracks": {"total": 10},
        "description": "Test-only API fixture.",
        "external_urls": {"spotify": f"https://open.spotify.com/playlist/{index}"},
    }


def _track_payload(index):
    return {
        "id": f"fixture-track-{index}",
        "uri": f"spotify:track:fixture-{index}",
        "name": f"API Fixture Track {index}",
        "artists": [{"name": "Fixture Artist"}],
        "album": {"name": "API Fixture Album", "release_date": "2026-01-01"},
        "duration_ms": 200000,
        "track_number": index,
    }


def _playlists_response(count=3):
    return {"items": [_playlist_payload(index) for index in range(1, count + 1)]}


class SpotifyTVUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def setUp(self):
        patcher = mock.patch("apps.spotify.app._load_tokens", return_value={})
        patcher.start()
        self.addCleanup(patcher.stop)
        with mock.patch("apps.spotify.app.keyring", None):
            self.window = SpotifyApp()
        self.window.show()
        self.qapp.processEvents()

    def tearDown(self):
        self.window.close()
        self.qapp.processEvents()

    def _all_cards(self):
        for shelf in list(self.window.home_page.shelves.values()) + list(
            self.window.library_page.shelves.values()
        ):
            yield from shelf.cards

    def test_home_has_expected_sidebar_and_shelves(self):
        self.assertEqual(
            list(self.window.sidebar.buttons),
            ["home", "search", "library", "settings"],
        )
        self.assertEqual(
            list(self.window.home_page.shelves),
            ["recent", "made", "playlists", "albums", "recommended"],
        )
        self.assertIn("Sign in", self.window.home_page.data_status.text())
        self.assertEqual(self.window.sidebar.status.text(), "Not connected · no Spotify data")
        for shelf in self.window.home_page.shelves.values():
            self.assertEqual(shelf.cards, [])
        self.assertIs(self.window.stack.currentWidget(), self.window.home_page)

    def test_no_fabricated_spotify_module_or_content_is_loaded(self):
        self.assertFalse(hasattr(spotify_app_module, "mock_data"))
        self.assertEqual(list(self._all_cards()), [])
        self.assertIn("Sign in", self.window.home_page.hero.title.text())

    def test_arrows_move_across_cards_and_between_shelves(self):
        self.window._home_playlists(_playlists_response(3))
        self.qapp.processEvents()
        shelf = self.window.home_page.shelves["playlists"]
        shelf.focus_card(1)
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Right)
        self.assertIs(QApplication.focusWidget(), shelf.cards[2])

        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Down)
        albums = self.window.home_page.shelves["albums"]
        # No albums were returned by this fixture, so focus stays on the row.
        self.assertIsNotNone(QApplication.focusWidget())
        self.assertEqual(albums.cards, [])

        shelf.focus_card(2)
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Left)
        self.assertIs(QApplication.focusWidget(), shelf.cards[1])

    def test_enter_opens_detail_without_inventing_a_track_list(self):
        self.window._home_playlists(_playlists_response(1))
        self.qapp.processEvents()
        card = self.window.home_page.shelves["playlists"].cards[0]
        QTest.keyClick(card, Qt.Key.Key_Return)
        self.assertIs(self.window.stack.currentWidget(), self.window.detail_page)
        self.assertEqual(self.window.detail_page.title.text(), card.item.title)
        self.assertEqual(self.window.detail_page.tracks.count(), 0)
        self.assertIn(
            "sign in to spotify",
            self.window.detail_page.track_status.text().lower(),
        )

        self.assertTrue(self.window.handle_back())
        self.assertIs(self.window.stack.currentWidget(), self.window.home_page)

    def test_now_playing_reports_missing_playback_data_without_network(self):
        self.window._home_featured({"playlists": {"items": [_playlist_payload(1)]}})
        with mock.patch.object(self.window, "_api") as api:
            self.window.home_page.hero.play_button.click()
            api.assert_not_called()

        self.assertIs(self.window.stack.currentWidget(), self.window.now_page)
        self.assertEqual(
            self.window.now_page.title.text(),
            self.window.home_page.hero.item.title,
        )
        self.assertEqual(
            self.window.now_page.device.text(),
            "Sign in to Spotify for playback information",
        )

    def test_sidebar_sections_use_dedicated_tv_pages(self):
        self.window.sidebar.buttons["search"].click()
        self.assertIs(self.window.stack.currentWidget(), self.window.search_page)
        self.window.sidebar.buttons["library"].click()
        self.assertIs(self.window.stack.currentWidget(), self.window.library_page)
        self.assertEqual(
            list(self.window.library_page.shelves),
            ["playlists", "albums", "tracks"],
        )
        with mock.patch.object(self.window, "load_devices") as load_devices:
            self.window.sidebar.buttons["settings"].click()
            load_devices.assert_not_called()
        self.assertIs(self.window.stack.currentWidget(), self.window.settings_page)
        self.assertIn(
            "Sign in to load real Spotify data",
            self.window.playback_status.text(),
        )

    def test_failed_home_requests_show_errors_and_no_substitute_content(self):
        self.window.tokens = {"access_token": "test-token"}
        self.window.last_home_error = {}
        with mock.patch.object(
            self.window,
            "_api",
            side_effect=lambda *args, **kwargs: kwargs["on_error"]("boom"),
        ):
            self.window._refresh_remote_home()

        self.assertEqual(self.window.home_page.hero.title.text(), "Featured playlist unavailable")
        for shelf in self.window.home_page.shelves.values():
            self.assertEqual(shelf.cards, [])
            self.assertIn("no substitute content", shelf.subtitle_label.text())
        self.assertIn("unavailable", self.window.data_status_text)
        self.assertEqual(self.window.last_home_error["section"], "recommended.fallback")
        self.assertEqual(self.window.last_home_error["message"], "boom")

    def test_unavailable_endpoints_fall_back_to_real_saved_data(self):
        self.window.tokens = {"access_token": "test-token"}
        responses = {
            "browse/featured-playlists": {
                "playlists": {"items": [_playlist_payload(1)]}
            },
            "me/player/recently-played": {
                "items": [{"track": _track_payload(1)}]
            },
            "me/playlists": _playlists_response(2),
            "me/albums": {"items": [{
                "album": {
                    "name": "API Fixture Album", "uri": "spotify:album:1",
                    "artists": [{"name": "Fixture Artist"}],
                }
            }]},
            "me/tracks": {"items": [{"track": _track_payload(2)}]},
        }

        def fake_api(path, params=None, *, on_success, on_error=None, **kwargs):
            path = str(path).lstrip("/")
            if path == "browse/new-releases":
                on_error("new releases unavailable")
            elif path == "recommendations":
                on_error("recommendations unavailable")
            elif path in responses:
                on_success(responses[path])
            else:
                on_error(f"unexpected request: {path}")

        with mock.patch.object(self.window, "_api", side_effect=fake_api):
            self.window._refresh_remote_home()

        albums = self.window.home_page.shelves["albums"]
        self.assertEqual(albums.title_label.text(), "Saved Albums")
        self.assertEqual(albums.subtitle_label.text(), "Saved albums from Spotify.")
        self.assertEqual([card.item.title for card in albums.cards], ["API Fixture Album"])

        recommended = self.window.home_page.shelves["recommended"]
        self.assertEqual(recommended.title_label.text(), "Saved Tracks")
        self.assertEqual(recommended.subtitle_label.text(), "Saved tracks from Spotify.")
        self.assertEqual([card.item.title for card in recommended.cards], ["API Fixture Track 2"])

        self.assertEqual(
            len(self.window.library_page.shelves["albums"].cards), 1
        )
        self.assertEqual(
            len(self.window.library_page.shelves["tracks"].cards), 1
        )
        self.assertEqual(self.window._home_failures, set())
        self.assertEqual(self.window.data_status_text, "Showing real Spotify data.")

    def test_cached_saved_albums_reapply_after_a_later_home_failure(self):
        self.window.tokens = {"access_token": "test-token"}
        payload = {"items": [{
            "album": {
                "name": "API Fixture Album", "uri": "spotify:album:1",
                "artists": [{"name": "Fixture Artist"}],
            }
        }]}
        self.window._saved_albums_received(payload)
        self.window._home_error("albums", "HTTP 403")

        shelf = self.window.home_page.shelves["albums"]
        self.assertEqual(shelf.title_label.text(), "Saved Albums")
        self.assertEqual([card.item.title for card in shelf.cards], ["API Fixture Album"])
        self.assertNotIn("albums", self.window._home_failures)

    def test_featured_failure_does_not_clear_a_real_playlist_hero(self):
        self.window._home_playlists(_playlists_response(1))
        hero_item = self.window.home_page.hero.item
        self.window._home_error("featured", "HTTP 403")

        self.assertIs(self.window.home_page.hero.item, hero_item)
        self.assertEqual(self.window.home_page.hero.title.text(), "API Fixture Playlist 1")
        self.assertEqual(self.window.home_page.hero.kicker.text(), "FROM YOUR LIBRARY")

    def test_api_payloads_populate_rich_metadata(self):
        playlist = self.window._playlist_item({
            "name": "Deep Focus", "uri": "spotify:playlist:1",
            "description": "Keep calm and focus", "owner": {"display_name": "Alex"},
            "tracks": {"total": 42}, "public": True,
            "external_urls": {"spotify": "https://open.spotify.com/playlist/1"},
        })
        self.assertEqual(playlist.owner, "Alex")
        self.assertEqual(playlist.total_items, 42)
        self.assertEqual(playlist.source, "spotify")
        self.assertIn("By: Alex", playlist.metadata_text())
        self.assertIn("Tracks: 42", playlist.metadata_text())

        track = self.window._track_item({
            "name": "Neon Skyline", "uri": "spotify:track:1",
            "artists": [{"name": "Night Drive"}],
            "album": {"name": "After Dark", "release_date": "2024-03-01"},
            "duration_ms": 225000, "track_number": 7, "explicit": True,
            "popularity": 64,
            "external_urls": {"spotify": "https://open.spotify.com/track/1"},
        })
        self.assertEqual(track.title, "Neon Skyline")
        self.assertEqual(track.artist, "Night Drive")
        self.assertEqual(track.album, "After Dark")
        self.assertEqual(track.duration, "3:45")
        self.assertEqual(track.track_number, 7)
        self.assertTrue(track.explicit)
        self.assertEqual(track.popularity, 64)
        self.assertEqual(track.source, "spotify")
        metadata = track.metadata_text()
        self.assertIn("Artist: Night Drive", metadata)
        self.assertIn("Album: After Dark", metadata)
        self.assertIn("Duration: 3:45", metadata)

        self.window.detail_page.set_item(track, [track], track_status="Track list from Spotify.")
        self.assertIn("Duration: 3:45", self.window.detail_page.subtitle.text())
        row_text = self.window.detail_page.tracks.item(0).text()
        self.assertIn("Neon Skyline", row_text)
        self.assertIn("After Dark", row_text)
        self.assertIn("3:45", row_text)

    def test_api_responses_render_only_spotify_sourced_cards(self):
        self.window._home_recent({
            "items": [{"track": _track_payload(1)}, {"track": _track_payload(2)}]
        })
        self.window._saved_albums_received({"items": [
            {"album": {"name": "API Fixture Album", "uri": "spotify:album:1",
                       "artists": [{"name": "Fixture Artist"}]}}
        ]})
        cards = list(self._all_cards())
        self.assertEqual(len(cards), 3)
        for card in cards:
            self.assertEqual(card.item.source, "spotify")
            self.assertFalse(card.item.uri.startswith("mock:"))

    def test_unhandled_gamepad_actions_keep_shared_fallback(self):
        self.assertIsNone(self.window.handle_gamepad_action("secondary"))
        self.assertIsNone(self.window.handle_gamepad_action("tertiary"))


if __name__ == "__main__":
    unittest.main()
