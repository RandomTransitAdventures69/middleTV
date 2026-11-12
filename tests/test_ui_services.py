import os
import unittest
from unittest import mock

import shiboken6

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QVBoxLayout, QWidget

from core.launcher import Launcher
from apps.profiles.app import App as ProfilesApp
from apps.settings.app import App as SettingsApp
from core.navigation import NavigationController
from core.notification_manager import NotificationManager
from core.screensaver import ScreensaverController
from core.ui_scale import UIScaleController, scale_stylesheet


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

    def test_screensaver_is_dismissed_by_remote_key_event(self):
        with mock.patch(
            "core.screensaver.load_settings",
            return_value={"screensaver_enabled": True, "screensaver_idle_minutes": 1},
        ):
            controller = ScreensaverController(self.app)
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
            mock.patch("apps.settings.app.save_config"),
            mock.patch("PySide6.QtWidgets.QInputDialog.getItem", return_value=("Aero", True)),
            mock.patch("core.ui_scale.load_config", return_value={"ui_theme": "aero"}),
            mock.patch("core.ui_scale.load_settings", return_value={"ui_scale": "100%"}),
        ):
            controller = UIScaleController(self.app)
            self.app._ui_scale_controller = controller
            settings.choose_theme()
            self.assertEqual(config["ui_theme"], "aero")
            del self.app._ui_scale_controller
            controller.deleteLater()
        settings.close()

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


if __name__ == "__main__":
    unittest.main()
