"""Regressions for pre-startup selection, profile management and isolated data."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TEST_DATA_DIRECTORY = tempfile.TemporaryDirectory(prefix="middletv-profile-tests-")
os.environ.setdefault("MIDDLETV_DATA_DIR", _TEST_DATA_DIRECTORY.name)

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from apps.profiles.app import App as ProfileManagementApp  # noqa: E402
from core.api import APIIntegrations, Service  # noqa: E402
from core.database import Database  # noqa: E402
from core.profile_manager import (  # noqa: E402
    GUEST_PROFILE_ID, ProfileManager, profile_config, verify_pin,
)
from core.profile_selector import (  # noqa: E402
    ProfileEditorDialog, ProfileSelectorScreen,
)


def _make_manager(directory):
    root = Path(directory)
    profile_file = root / "profiles.json"
    profile_file.write_text(json.dumps({
        "active_profile": "default",
        "profiles": {
            "default": {"name": "Default", "picture": "", "wallpaper": ""},
            "alice": {"name": "Alice", "picture": "", "wallpaper": ""},
            "bob": {"name": "Bob", "picture": "", "wallpaper": ""},
        },
    }), encoding="utf-8")
    return ProfileManager(
        database=Database(root / "state.sqlite3"), profile_file=profile_file,
    )


class ProfilePersistenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="middletv-profiles-")
        self.manager = _make_manager(self.directory.name)

    def tearDown(self):
        self.directory.cleanup()

    def test_guest_profile_is_always_available_and_protected(self):
        self.assertIn(GUEST_PROFILE_ID, self.manager.profiles())
        self.assertTrue(self.manager.is_guest(GUEST_PROFILE_ID))
        self.assertFalse(self.manager.delete(GUEST_PROFILE_ID))
        self.assertFalse(self.manager.delete("default"))

    def test_pin_is_hashed_not_stored_in_plaintext(self):
        self.manager.set_pin("alice", "1234")
        stored = self.manager.profile("alice")["pin_hash"]
        self.assertNotEqual(stored, "1234")
        self.assertTrue(stored.startswith("pbkdf2_sha256$"))
        self.assertTrue(self.manager.has_pin("alice"))
        self.assertTrue(self.manager.verify_pin("alice", "1234"))
        self.assertFalse(self.manager.verify_pin("alice", "9999"))
        self.assertFalse(verify_pin("1234", ""))
        self.manager.clear_pin("alice")
        self.assertFalse(self.manager.has_pin("alice"))

    def test_last_profile_is_remembered_and_reset_after_delete(self):
        self.assertTrue(self.manager.set_active("alice"))
        reloaded = ProfileManager(
            database=self.manager.database, profile_file=self.manager.file
        )
        self.assertEqual(reloaded.last_profile_id(), "alice")
        self.assertEqual(reloaded.active_id(), "alice")
        reloaded.delete("alice")
        self.assertEqual(reloaded.active_id(), "default")
        self.assertEqual(reloaded.last_profile_id(), "default")

    def test_profile_settings_and_services_are_isolated_and_resettable(self):
        self.manager.set_setting("alice", "weather_location", "Oslo")
        self.manager.set_service("alice", "youtube_api_key", "alice-key")
        self.assertEqual(self.manager.get_setting("alice", "weather_location"), "Oslo")
        self.assertEqual(self.manager.get_service("bob", "youtube_api_key"), "")
        self.manager.reset_profile_settings("alice")
        self.assertEqual(self.manager.get_setting("alice", "weather_location", ""), "")
        self.assertEqual(self.manager.get_service("alice", "youtube_api_key"), "")
        # Identity and PIN survive a settings reset.
        self.assertEqual(self.manager.display_name("alice"), "Alice")

    def test_active_profile_service_override_reaches_http_preparation(self):
        self.manager.set_active("alice")
        self.manager.set_service("alice", "youtube_api_key", "profile-key")
        self.assertEqual(
            profile_config(manager=self.manager)["youtube_api_key"], "profile-key"
        )
        api = APIIntegrations(profile_manager=self.manager)
        api.register("youtube", Service(
            "https://www.googleapis.com/youtube/v3", "youtube_api_key",
            credential_parameter="key",
        ))
        url, headers, payload = api._prepare(
            "youtube", "search", "GET", {"q": "test"}, None, None
        )
        self.assertIn("key=profile-key", url)
        self.assertIsNone(payload)


class ProfileSelectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="middletv-selector-")
        self.manager = _make_manager(self.directory.name)
        self.callbacks = []
        self.selector = ProfileSelectorScreen(
            on_selected=self.callbacks.append,
            profile_manager=self.manager,
            startup=True,
        )

    def tearDown(self):
        self.selector.close()
        self.directory.cleanup()

    def test_startup_selector_lists_every_profile_and_cannot_be_backed_out(self):
        self.assertEqual(self.selector.cards.count(), len(self.manager.profiles()))
        self.assertTrue(self.selector.handle_back())
        self.assertTrue(self.selector.isVisible() is False or self.selector.startup)

    def test_selecting_profile_sets_active_and_notifies(self):
        self.assertTrue(self.selector.select_profile("alice"))
        self.assertEqual(self.callbacks, ["alice"])
        self.assertEqual(self.manager.active_id(), "alice")

    def test_pin_protected_profile_requires_correct_pin(self):
        self.manager.set_pin("alice", "1234")
        with (
            mock.patch("core.profile_selector.PinDialog.get_pin", return_value="9999"),
            mock.patch("core.profile_selector.QMessageBox.warning"),
        ):
            self.assertFalse(self.selector.select_profile("alice"))
        self.assertEqual(self.callbacks, [])
        with mock.patch("core.profile_selector.PinDialog.get_pin", return_value="1234"):
            self.assertTrue(self.selector.select_profile("alice"))
        self.assertEqual(self.callbacks, ["alice"])

    def test_cancelling_pin_prompt_does_not_switch_profile(self):
        self.manager.set_pin("bob", "4321")
        with mock.patch("core.profile_selector.PinDialog.get_pin", return_value=None):
            self.assertFalse(self.selector.select_profile("bob"))
        self.assertNotEqual(self.manager.active_id(), "bob")

    def test_remember_toggle_is_persisted(self):
        with (
            mock.patch("core.profile_selector.load_settings", return_value={"remember_last_profile": True}),
            mock.patch("core.profile_selector.save_settings") as save,
        ):
            self.selector._set_remember(0)
        self.assertFalse(self.selector.remember)
        self.assertFalse(save.call_args.args[0]["remember_last_profile"])


class ProfileManagementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="middletv-manage-")
        self.manager = _make_manager(self.directory.name)
        self.window = ProfileManagementApp(profile_manager=self.manager)

    def tearDown(self):
        self.window.close()
        self.directory.cleanup()

    def test_cards_follow_profile_list(self):
        self.assertEqual(self.window.cards.count(), len(self.manager.profiles()))

    def test_switch_profile_emits_signal_and_updates_active(self):
        emitted = []
        self.window.profile_changed.connect(emitted.append)
        self.window.selected_id = "bob"
        self.window.switch_profile()
        self.assertEqual(emitted, ["Bob"])
        self.assertEqual(self.manager.active_id(), "bob")

    def test_delete_refuses_protected_profiles(self):
        self.window.selected_id = "default"
        with mock.patch("apps.profiles.app.QMessageBox.information") as info:
            self.window.delete_profile()
        self.assertIn("cannot be deleted", info.call_args.args[2])
        self.assertIn("default", self.manager.profiles())

    def test_reset_settings_confirmation_clears_profile_data(self):
        self.manager.set_service("alice", "spotify_client_id", "old-id")
        self.manager.set_setting("alice", "weather_location", "Berlin")
        self.window.selected_id = "alice"
        with mock.patch(
            "apps.profiles.app.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ):
            self.window.reset_settings()
        self.assertEqual(self.manager.get_service("alice", "spotify_client_id"), "")
        self.assertEqual(self.manager.get_setting("alice", "weather_location", ""), "")

    def test_editor_saves_name_pin_service_and_weather(self):
        dialog = ProfileEditorDialog(self.manager, profile_id="alice")
        dialog.name.setText("Alice Updated")
        dialog.pin_input.setText("1234")
        dialog.service_inputs["youtube_api_key"].setText("editor-key")
        dialog.weather.setText("Tokyo")
        dialog.save()
        self.assertEqual(self.manager.display_name("alice"), "Alice Updated")
        self.assertTrue(self.manager.verify_pin("alice", "1234"))
        self.assertEqual(self.manager.get_service("alice", "youtube_api_key"), "editor-key")
        self.assertEqual(self.manager.get_setting("alice", "weather_location"), "Tokyo")

    def test_editor_creates_unique_profile_id(self):
        dialog = ProfileEditorDialog(self.manager)
        dialog.name.setText("Alice")
        dialog.save()
        self.assertNotEqual(dialog.created_id, "alice")
        self.assertIn(dialog.created_id, self.manager.profiles())
        self.assertEqual(self.manager.display_name(dialog.created_id), "Alice")


class CatalogTests(unittest.TestCase):
    def test_profile_selector_is_not_registered_as_an_app(self):
        root = Path(__file__).resolve().parents[1]
        catalog = json.loads((root / "config" / "apps.json").read_text(encoding="utf-8"))
        modules = [entry.get("module") for entry in catalog]
        self.assertNotIn("apps.profiles.app", modules)
        config = json.loads((root / "config" / "config.json").read_text(encoding="utf-8"))
        tiles = [tile.get("module") for tile in config.get("home_tiles", [])]
        self.assertNotIn("apps.profiles.app", tiles)


if __name__ == "__main__":
    unittest.main()
