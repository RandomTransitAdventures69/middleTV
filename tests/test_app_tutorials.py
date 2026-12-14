"""Onboarding framework, per-app tutorials and consumer-facing copy checks."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TEST_DATA = tempfile.TemporaryDirectory(prefix="middletv-tutorial-tests-")
os.environ.setdefault("MIDDLETV_DATA_DIR", _TEST_DATA.name)

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from core import app_tutorials, tutorial  # noqa: E402
from core.app_manager import AppManager  # noqa: E402
from core.database import Database  # noqa: E402


ROOT = Path(__file__).resolve().parent.parent

KEEP_TUTORIAL_APPS = {
    "apps.files.app",
    "apps.tailscale.app",
    "apps.clock.app",
    "apps.weather.app",
    "apps.media_server.app",
    "apps.flight_tracker.app",
    "apps.youtube.app",
    "apps.spotify.app",
    "apps.terminal.app",
    "apps.jellyfin.app",
}
REMOVE_TUTORIAL_APPS = {
    "apps.about.app",
    "apps.settings.app",
    "apps.store.app",
    "apps.ui_configuration.app",
    "apps.profiles.app",
}


class TutorialContentTests(unittest.TestCase):
    def test_installed_apps_have_tutorials_only_when_interactive(self):
        catalog = json.loads((ROOT / "config" / "apps.json").read_text(encoding="utf-8"))
        installed = {entry["module"] for entry in catalog}
        self.assertTrue(
            installed <= KEEP_TUTORIAL_APPS | REMOVE_TUTORIAL_APPS,
            f"Unclassified catalog apps: {sorted(installed - KEEP_TUTORIAL_APPS - REMOVE_TUTORIAL_APPS)}",
        )
        for app_id in sorted(KEEP_TUTORIAL_APPS & installed):
            self.assertIn(app_id, app_tutorials.TUTORIALS, app_id)
        for app_id in sorted(REMOVE_TUTORIAL_APPS & installed):
            self.assertNotIn(app_id, app_tutorials.TUTORIALS, app_id)

    def test_tutorials_have_real_slides_and_unique_stories(self):
        self.assertGreaterEqual(len(app_tutorials.all_tutorials()), 10)
        seen = set()
        for content in app_tutorials.all_tutorials():
            self.assertGreaterEqual(len(content.slides), 3, content.app_id)
            self.assertTrue(content.app_name)
            self.assertTrue(content.tagline)
            story = {
                (slide.title, slide.body)
                for slide in content.slides
            }
            self.assertFalse(story & seen, f"Duplicate tutorial slides in {content.app_id}")
            seen |= story
            for slide in content.slides:
                self.assertTrue(slide.title)
                self.assertTrue(slide.body)
                self.assertTrue(slide.hint)

    def test_spotify_and_youtube_tutorials_are_app_specific(self):
        spotify = app_tutorials.get_tutorial("apps.spotify.app")
        youtube = app_tutorials.get_tutorial("apps.youtube.app")
        spotify_text = " ".join(slide.body.lower() for slide in spotify.slides)
        youtube_text = " ".join(slide.body.lower() for slide in youtube.slides)
        self.assertIn("spotify connect", spotify_text)
        self.assertIn("saved tracks", spotify_text)
        self.assertIn("search", youtube_text)
        self.assertIn("player", youtube_text)
        self.assertNotIn("api key", spotify_text + youtube_text)
        self.assertNotIn("pkce", spotify_text + youtube_text)


class TutorialPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="middletv-tutorial-state-")
        self.addCleanup(self.directory.cleanup)
        patcher = mock.patch.object(tutorial, "CONFIG_DIR", Path(self.directory.name))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_completion_is_persistent_and_remembered(self):
        self.assertFalse(tutorial.has_seen_tutorial("apps.clock.app"))
        tutorial.mark_tutorial_seen("apps.clock.app")
        self.assertTrue(tutorial.has_seen_tutorial("apps.clock.app"))
        document = json.loads(tutorial.tutorial_state_path().read_text(encoding="utf-8"))
        self.assertTrue(document["apps"]["apps.clock.app"]["seen"])

    def test_skipped_tutorials_are_not_shown_again(self):
        tutorial.mark_tutorial_seen("apps.files.app", skipped=True)
        self.assertTrue(tutorial.has_seen_tutorial("apps.files.app"))
        with mock.patch.object(tutorial, "show_tutorial") as show:
            self.assertFalse(tutorial.maybe_show_tutorial("apps.files.app"))
        show.assert_not_called()

    def test_force_replays_a_seen_tutorial(self):
        tutorial.mark_tutorial_seen("apps.files.app")
        with mock.patch.object(tutorial, "show_tutorial", return_value=True) as show:
            self.assertTrue(tutorial.maybe_show_tutorial("apps.files.app", force=True))
        show.assert_called_once_with("apps.files.app", parent=None)

    def test_reset_clears_one_or_all_records(self):
        tutorial.mark_tutorial_seen("apps.clock.app")
        tutorial.mark_tutorial_seen("apps.files.app")
        tutorial.reset_tutorial("apps.clock.app")
        self.assertFalse(tutorial.has_seen_tutorial("apps.clock.app"))
        self.assertTrue(tutorial.has_seen_tutorial("apps.files.app"))
        tutorial.reset_tutorial()
        self.assertFalse(tutorial.has_seen_tutorial("apps.files.app"))


class TutorialDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="middletv-tutorial-dialog-")
        self.addCleanup(self.directory.cleanup)
        patcher = mock.patch.object(tutorial, "CONFIG_DIR", Path(self.directory.name))
        patcher.start()
        self.addCleanup(patcher.stop)

    def _dialog(self, app_id="apps.spotify.app"):
        content = app_tutorials.get_tutorial(app_id)
        dialog = tutorial.TutorialDialog(content)
        self.addCleanup(dialog.close)
        dialog.show()
        self.qapp.processEvents()
        return dialog

    def test_remote_left_right_and_start_control_the_slides(self):
        dialog = self._dialog()
        self.assertEqual(dialog.index, 0)
        QTest.keyClick(dialog, Qt.Key_Right)
        self.assertEqual(dialog.index, 1)
        QTest.keyClick(dialog, Qt.Key_Left)
        self.assertEqual(dialog.index, 0)
        for _ in range(dialog.content.count - 1):
            dialog.next()
        self.assertEqual(dialog.next_button.text(), "Start")
        dialog.next()
        self.assertTrue(tutorial.has_seen_tutorial("apps.spotify.app"))

    def test_back_and_escape_skip_without_repeating(self):
        callback = mock.Mock()
        content = app_tutorials.get_tutorial("apps.clock.app")
        dialog = tutorial.TutorialDialog(content, on_finish=callback)
        self.addCleanup(dialog.close)
        dialog.show()
        QTest.keyClick(dialog, Qt.Key_Escape)
        self.assertTrue(tutorial.has_seen_tutorial("apps.clock.app"))
        callback.assert_called_once_with("apps.clock.app", True)

        callback.reset_mock()
        replay = tutorial.TutorialDialog(content, on_finish=callback)
        self.addCleanup(replay.close)
        replay.show()
        self.assertTrue(replay.handle_back())
        callback.assert_called_once_with("apps.clock.app", True)

    def test_dialog_exposes_large_focusable_controls_and_progress(self):
        dialog = self._dialog()
        self.assertTrue(dialog.isVisible())
        self.assertGreaterEqual(dialog.progress.maximum(), 3)
        for button in (dialog.skip_button, dialog.previous_button, dialog.next_button):
            self.assertTrue(button.focusPolicy() & Qt.FocusPolicy.StrongFocus)
            self.assertGreaterEqual(button.minimumHeight(), 60)


class FirstOpenIntegrationTests(unittest.TestCase):
    def test_app_manager_runs_tutorial_before_showing_the_real_app(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            catalog = root / "apps.json"
            catalog.write_text(
                json.dumps([{"name": "Clock", "module": "apps.clock.app"}]),
                encoding="utf-8",
            )
            manager = AppManager(
                config_path=catalog,
                database=Database(root / "state.sqlite3"),
            )
            window = SimpleNamespace(showFullScreen=mock.Mock())
            calls = []
            import_module = mock.Mock(
                return_value=SimpleNamespace(App=lambda: window),
            )

            with (
                mock.patch(
                    "core.app_manager.importlib",
                    SimpleNamespace(import_module=import_module),
                ),
                mock.patch.object(
                    manager.database, "list_applications",
                    return_value=[{"module": "apps.clock.app"}],
                ),
                mock.patch(
                    "core.app_manager.maybe_show_tutorial",
                    side_effect=lambda module: calls.append(module),
                ),
                mock.patch.object(window, "showFullScreen") as show,
            ):
                result = manager.launch("apps.clock.app")

            self.assertIs(result, window)
            import_module.assert_called_once_with("apps.clock.app")
            self.assertEqual(calls, ["apps.clock.app"])
            show.assert_called_once_with()


class TechnicalCopyTests(unittest.TestCase):
    def test_explanation_paragraphs_are_not_in_the_app_ui(self):
        spotify = (ROOT / "apps" / "spotify" / "app.py").read_text(encoding="utf-8")
        youtube = (ROOT / "apps" / "youtube" / "app.py").read_text(encoding="utf-8")
        self.assertNotIn("Configure a Spotify Client ID in Settings", spotify)
        self.assertNotIn("authorization flow (PKCE)", spotify)
        self.assertNotIn("does not decode or stream audio itself", spotify)
        self.assertNotIn("keyring module missing", spotify)
        self.assertNotIn("Configure a YouTube Data API key in Settings", youtube)

    def test_diagnostics_are_available_in_settings_developer(self):
        source = (ROOT / "apps" / "settings" / "app.py").read_text(encoding="utf-8")
        self.assertIn('Page("Developer")', source)
        self.assertIn("Integration Details", source)
        self.assertIn("App Tutorials", source)


if __name__ == "__main__":
    unittest.main()
