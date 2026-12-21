import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import shiboken6

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TEST_DATA_DIRECTORY = tempfile.TemporaryDirectory(prefix="middletv-ui-tests-")
os.environ.setdefault("MIDDLETV_DATA_DIR", _TEST_DATA_DIRECTORY.name)

from PySide6.QtCore import QEvent, QTimer, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QVBoxLayout, QWidget

from apps.flight_tracker.ui import FlightMapCanvas
from apps.media_server.app import App as MediaServerApp
from apps.profiles.app import App as ProfilesApp
from apps.settings.appearance import Appearance
from apps.settings.app import App as SettingsApp
from apps.youtube.app import App as YouTubeApp
from core.app_manager import AppManager
from core.database import Database
from core.launcher import Launcher
from core.navigation import NavigationController
from core.notification_manager import NotificationManager
from core.profile_manager import ProfileManager
from core.screensaver import ScreensaverController
from core.startup import StartupScreen
from core.ui_scale import UIScaleController, scale_stylesheet
from core.virtual_keyboard import VirtualKeyboardDialog


class _ProfileStore:
    def get_profiles(self):
        return {"default": {"name": "Default", "picture": ""}}

    def get_active_id(self):
        return "default"

    def picture_path(self, _picture):
        from pathlib import Path
        return Path("/does-not-exist")

    def set_active_profile(self, _profile_id):
        return True


class SystemUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_profile_screen_constructs_with_existing_shared_store(self):
        window = ProfilesApp(profile_manager=_ProfileStore())
        self.assertEqual(window.cards.count(), 1)
        window.close()

    def test_dialog_receives_visible_back_action(self):
        dialog = QDialog()
        layout = QVBoxLayout(dialog)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        layout.addWidget(buttons)
        NavigationController._ensure_back_button(dialog)
        self.assertIn("Back", [button.text() for button in buttons.buttons()])
        dialog.close()

    def test_startup_screen_closes_after_handoff(self):
        completed = []
        startup = StartupScreen(lambda: completed.append(True))
        startup.show()
        startup.steps = [("done", lambda: None)]
        startup.index = len(startup.steps)
        startup._next()
        self.assertEqual(completed, [True])
        self.assertFalse(startup.isVisible())
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_virtual_keyboard_rebuild_does_not_keep_deleted_buttons(self):
        keyboard = VirtualKeyboardDialog()
        keyboard.toggle_shift()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        current_buttons = [
            keyboard.keys.itemAt(index).widget()
            for index in range(keyboard.keys.count())
        ]
        self.assertEqual(len(keyboard.key_buttons), len(current_buttons))
        self.assertTrue(all(button in keyboard.key_buttons for button in current_buttons))
        self.assertTrue(all(shiboken6.isValid(button) for button in keyboard.key_buttons))
        keyboard.close()

    def test_web_placeholders_use_theme_color_and_flight_map_is_native(self):
        config = {"ui_theme": "modern"}
        with mock.patch("apps.youtube.app.load_config", return_value=config):
            youtube_html = YouTubeApp._player_placeholder("Stopped")
        with mock.patch("apps.media_server.app.load_config", return_value=config):
            media_html = MediaServerApp._placeholder_html(None, "Choose a server")

        for html in (youtube_html, media_html):
            self.assertIn("background:#0e1221", html)
            self.assertNotIn("background:#000000", html)
        radar = FlightMapCanvas()
        radar.set_map_data(
            {"latitude": 40.0, "longitude": -73.0}, [], 50,
        )
        self.assertIsInstance(radar, QWidget)
        self.assertFalse(hasattr(radar, "setHtml"))
        radar.close()

    def test_screensaver_is_dismissed_by_remote_key_event(self):
        with mock.patch(
            "core.screensaver.load_settings",
            return_value={"screensaver_enabled": True, "screensaver_idle_minutes": 1},
        ):
            controller = ScreensaverController(self.app)
            # The real app attaches filters to windows via WindowEventFilterInstaller.
            from core.event_filters import WindowEventFilterInstaller
            installer = WindowEventFilterInstaller([controller], self.app)
            installer.install_on(controller.overlay)
            controller.activate()
            self.app.processEvents()
            self.assertTrue(controller.overlay.isVisible())
            event = QKeyEvent(
                QEvent.Type.KeyPress,
                Qt.Key.Key_Return,
                Qt.KeyboardModifier.NoModifier,
            )
            QApplication.sendEvent(controller.overlay, event)
            self.assertFalse(controller.overlay.isVisible())
            controller.overlay.close()
            controller.deleteLater()

    def test_notifications_respect_the_persistent_disabled_setting(self):
        parent = QWidget()
        manager = NotificationManager(parent)
        with mock.patch("core.notification_manager.load_settings", return_value={"notifications_enabled": False}):
            self.assertIsNone(manager.show("Title", "Message"))
        self.assertEqual(manager.notifications, [])
        parent.close()

    def test_runtime_scale_updates_global_stylesheet(self):
        with (
            mock.patch("core.ui_scale.load_settings", return_value={"ui_scale": "90%"}),
            mock.patch(
                "core.ui_scale.load_config",
                return_value={"ui_theme": "terminal", "accent_color": "#78ff78"},
            ),
        ):
            controller = UIScaleController(self.app)
            self.assertAlmostEqual(controller.factor, 0.9)
            self.assertIn("Menlo", self.app.styleSheet())
            self.assertEqual(
                scale_stylesheet("font-size: 20px; padding: 10px;", controller.factor),
                "font-size: 18px; padding: 9px;",
            )
            controller.deleteLater()

    def test_scaling_handles_widgets_that_shadow_the_layout_method(self):
        widget = QWidget()
        widget.layout = QVBoxLayout(widget)
        with (
            mock.patch("core.ui_scale.load_settings", return_value={"ui_scale": "100%"}),
            mock.patch("core.ui_scale.load_config", return_value={"ui_theme": "modern"}),
        ):
            controller = UIScaleController(self.app)
            controller._apply_tree(widget)
            controller.deleteLater()
        widget.close()

    def test_theme_change_scales_the_settings_widget_hierarchy(self):
        settings = SettingsApp()
        config = {"ui_theme": "modern", "accent_color": "#3fa9ff"}
        with (
            mock.patch("apps.settings.app.load_config", return_value=config),
            mock.patch(
                "apps.settings.app.update_customization",
                side_effect=lambda **changes: config.update(ui_theme=changes["theme"]),
            ) as update_customization,
            mock.patch("PySide6.QtWidgets.QInputDialog.getItem", return_value=("Aero", True)),
            mock.patch("core.ui_scale.load_config", return_value={"ui_theme": "aero"}),
            mock.patch("core.ui_scale.load_settings", return_value={"ui_scale": "100%"}),
        ):
            controller = UIScaleController(self.app)
            self.app._ui_scale_controller = controller
            settings.choose_theme()
            self.assertEqual(config["ui_theme"], "aero")
            update_customization.assert_called_once_with(theme="aero")
            del self.app._ui_scale_controller
            controller.deleteLater()
        settings.close()

    def test_appearance_saves_selected_theme_to_customization_document(self):
        appearance = Appearance()
        appearance.theme_combo.setCurrentIndex(
            appearance.theme_combo.findData("terminal")
        )
        appearance.selected_wallpaper = "/tmp/wallpaper.jpg"
        with (
            mock.patch("apps.settings.appearance.update_customization") as update,
            mock.patch.object(Appearance, "apply_theme"),
            mock.patch("core.ui_scale.refresh_ui_scale"),
        ):
            appearance.apply_changes()
        update.assert_called_once_with(
            theme="terminal",
            wallpaper="/tmp/wallpaper.jpg",
        )
        appearance.close()

    def test_launcher_ignores_duplicate_child_close_notifications(self):
        launcher = Launcher()
        child = QWidget()
        launcher.windows.append(child)
        with (
            mock.patch.object(launcher.profile_manager, "reload") as reload_profile,
            mock.patch.object(launcher, "apply_theme") as apply_theme,
            mock.patch.object(launcher, "load_wallpaper"),
            mock.patch.object(launcher, "update_profile_button"),
            mock.patch.object(launcher, "populate_grid"),
            mock.patch.object(launcher, "showFullScreen"),
            mock.patch.object(launcher, "raise_"),
            mock.patch.object(launcher, "activateWindow"),
        ):
            launcher._on_child_closed(child)
            launcher._on_child_closed(child)
        reload_profile.assert_called_once_with()
        apply_theme.assert_called_once_with()
        self.assertNotIn(child, launcher.windows)
        child.close()
        launcher.close()

    def test_launcher_now_playing_opens_spotify_page(self):
        launcher = Launcher()
        spotify = mock.Mock()
        with mock.patch.object(launcher, "open_app", return_value=spotify) as open_app:
            launcher.open_now_playing()
        open_app.assert_called_once_with({
            "module": "apps.spotify.app",
            "name": "Spotify",
        })
        spotify._open_now_playing.assert_called_once_with()
        launcher.close()

    def test_destroyed_child_callback_ignores_deleted_launcher(self):
        launcher = Launcher()
        child = QWidget()
        launcher.windows.append(child)
        child.destroyed.connect(lambda *_: launcher._on_child_closed(child))
        launcher.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.assertFalse(shiboken6.isValid(launcher))
        child.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_home_tiles_dispatch_to_their_own_application_modules(self):
        repository_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            manager = AppManager(
                config_path=repository_root / "config" / "apps.json",
                database=Database(Path(directory) / "state.sqlite3"),
            )
            apps = [
                {"id": "clock", "name": "Clock", "module": "apps.clock.app"},
                {"id": "files", "name": "Files", "module": "apps.files.app"},
            ]
            with (
                mock.patch.object(manager, "get_apps", return_value=apps),
                mock.patch("core.launcher.AppManager", return_value=manager),
            ):
                launcher = Launcher()
                with mock.patch(
                    "core.launcher.get_system_info",
                    return_value={
                        "operating_system": {"name": "Test OS"},
                        "hardware": {"architecture": "test64"},
                        "memory": {
                            "available_human": "4 GiB",
                            "total_human": "8 GiB",
                        },
                        "storage": [{
                            "free_human": "100 GiB",
                            "total_human": "256 GiB",
                        }],
                        "network": {
                            "interfaces": [{"name": "en0"}],
                        },
                    },
                ):
                    launcher.update_status()
                self.assertEqual(launcher.status_device.text(), "Test OS · test64")
                self.assertEqual(launcher.status_memory.text(), "4 GiB available")
                self.assertEqual(launcher.status_storage.text(), "100 GiB free")
                self.assertEqual(launcher.status_network.text(), "en0")
            opened = []

            def open_module(module, **_kwargs):
                opened.append(module)
                return QWidget()

            with mock.patch.object(manager, "launch", side_effect=open_module):
                with mock.patch.object(manager, "get_apps", return_value=apps):
                    launcher.show()
                    self.app.processEvents()
                buttons = [
                    launcher.grid.itemAt(index).widget()
                    for index in range(launcher.grid.count())
                ]
                self.assertEqual(
                    {button.text() for button in buttons}, {"Clock", "Files"},
                )
                self.assertTrue(all(not button.icon().isNull() for button in buttons))
                self.assertEqual(
                    [launcher.grid.getItemPosition(index)[0] for index in range(len(buttons))],
                    [0, 0],
                )
                self.assertIs(launcher.app_scroll.widget(), launcher.grid_container)
                buttons[0].setFocus()
                self.app.processEvents()
                right = QKeyEvent(
                    QEvent.Type.KeyPress,
                    Qt.Key.Key_Right,
                    Qt.KeyboardModifier.NoModifier,
                )
                self.assertTrue(QApplication.sendEvent(buttons[0], right))
                self.assertTrue(buttons[1].hasFocus())
                self.assertEqual(launcher.dock_selection.text(), buttons[1].text())
                up = QKeyEvent(
                    QEvent.Type.KeyPress,
                    Qt.Key.Key_Up,
                    Qt.KeyboardModifier.NoModifier,
                )
                self.assertTrue(QApplication.sendEvent(buttons[1], up))
                self.assertTrue(launcher.profile_button.hasFocus())
                down = QKeyEvent(
                    QEvent.Type.KeyPress,
                    Qt.Key.Key_Down,
                    Qt.KeyboardModifier.NoModifier,
                )
                self.assertTrue(QApplication.sendEvent(launcher.profile_button, down))
                self.assertTrue(buttons[1].hasFocus())
                for button in buttons:
                    button.click()
            self.assertEqual(set(opened), {"apps.clock.app", "apps.files.app"})
            self.assertEqual(len(opened), 2)
            for window in launcher.windows:
                window.close()
            launcher.close()
            self.app.processEvents()

    def test_every_builtin_app_constructs_its_own_window(self):
        repository_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / "apps.sqlite3")
            profiles = ProfileManager(
                database=database,
                profile_file=Path(directory) / "profiles.json",
            )
            manager = AppManager(
                config_path=repository_root / "config" / "apps.json",
                database=database,
                profile_manager=profiles,
            )
            opened = []
            window_types = []
            window_titles = []
            with (
                mock.patch("core.api.APIIntegrations.request_async", return_value=None),
                mock.patch("core.tailscale.find_tailscale", return_value=None),
                mock.patch(
                    "core.app_manager.load_media_servers",
                    return_value={"servers": {}, "active_server": "", "primary_server": ""},
                ),
                mock.patch(
                    "apps.media_server.app.load_media_servers",
                    return_value={"servers": {}, "active_server": "", "primary_server": ""},
                ),
                # Construction-only test: queued focus/network callbacks belong to
                # the real event loop and must not run against these short-lived
                # windows while they are being torn down.
                mock.patch.object(QTimer, "singleShot"),
            ):
                try:
                    for entry in manager.get_apps():
                        window = manager.launch(entry["module"])
                        opened.append(window)
                        self.assertEqual(type(window).__module__, entry["module"])
                        self.assertTrue(window.windowTitle())
                        window_types.append(type(window))
                        window_titles.append(window.windowTitle())
                finally:
                    for window in opened:
                        window.close()
                    # Let queued focus/data callbacks run while their windows are
                    # still alive; then delete the widgets and flush DeferredDelete.
                    self.app.processEvents()
                    for window in opened:
                        window.deleteLater()
                    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                    self.app.processEvents()

            self.assertEqual(len(opened), len(manager.get_apps()))
            self.assertEqual(len(set(window_types)), len(window_types))
            self.assertEqual(len(set(window_titles)), len(window_titles))


if __name__ == "__main__":
    unittest.main()
