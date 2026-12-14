import unittest
from unittest import mock

from PySide6.QtCore import Qt

from apps.youtube.app import App as YouTubeApp
from apps.youtube import mock_data


class YouTubeTVUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = YouTubeApp()

    def tearDown(self):
        self.window.close()

    def test_tv_shell_has_sidebar_shelves_and_preview_content(self):
        self.assertEqual(
            [key for key, _, _ in self.window.sidebar.sections],
            ["home", "search", "library", "settings"],
        )
        self.assertEqual(
            self.window.home_page.SHELF_ORDER,
            ("trending", "music", "explore", "results"),
        )
        self.assertGreater(len(self.window.home_page.shelves["trending"].cards), 3)
        self.assertEqual(self.window.home_page.shelves["results"].cards, [])

    def test_search_creates_results_shelf_and_legacy_list(self):
        payload = {"items": [{
            "id": {"videoId": "abc123"},
            "snippet": {
                "title": "A TV Friendly Video",
                "channelTitle": "Channel",
                "description": "Description",
                "thumbnails": {},
            },
        }]}
        with mock.patch("apps.youtube.app.profile_config", return_value={"youtube_api_key": "key"}):
            self.window._show_results(payload, generation=self.window._search_generation)
        cards = self.window.home_page.shelves["results"].cards
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0].item.title, "A TV Friendly Video")
        self.assertEqual(self.window.list.count(), 1)

    def test_shelf_arrow_navigation_moves_and_switches_shelves(self):
        trending = self.window.home_page.shelves["trending"]
        trending.focus_card(0)
        first = trending.index_of_focused()
        cards = trending.cards
        cards[first].navigation.emit(Qt.Key.Key_Right)
        self.assertEqual(trending.index_of_focused(), min(first + 1, len(cards) - 1))
        cards[trending.index_of_focused()].navigation.emit(Qt.Key.Key_Down)
        self.assertGreater(trending.index_of_focused(), 0)
        self.assertEqual(self.window._current_page, "home")

    def test_video_activation_and_back_returns_home(self):
        item = mock_data.featured()
        self.window._activate_video(item)
        self.assertEqual(self.window._current_page, "watch")
        self.assertIs(self.window.players.currentWidget(), self.window.detail_page)
        self.assertTrue(self.window.handle_back())

    def test_stop_playback_uses_placeholder_and_returns_to_details(self):
        self.window.stop_playback()
        self.assertIs(self.window.players.currentWidget(), self.window.detail_page)
        self.assertIn("Playback stopped", self.window.detail_page.status.text())

    def test_contextual_escape_closes_from_home(self):
        self.window._show_page("home", push=False)
        self.assertTrue(self.window.handle_back())


if __name__ == "__main__":
    unittest.main()
