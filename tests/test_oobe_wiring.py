"""First-run setup must gate the profile selector and be packaged."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TEST_DATA_DIRECTORY = tempfile.TemporaryDirectory(prefix="middletv-oobe-tests-")
os.environ.setdefault("MIDDLETV_DATA_DIR", _TEST_DATA_DIRECTORY.name)

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLineEdit  # noqa: E402
from apps.settings.app import App as SettingsApp  # noqa: E402

import main  # noqa: E402
from core.oobe import is_setup_complete, oobe_config_path  # noqa: E402


class QtTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])


class OobeStatusTests(QtTestCase):
    def test_missing_and_invalid_documents_are_incomplete(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "oobe.json"
            self.assertFalse(is_setup_complete(path))
            path.write_text("{not json", encoding="utf-8")
            self.assertFalse(is_setup_complete(path))
            path.write_text('{"setup_complete": false}', encoding="utf-8")
            self.assertFalse(is_setup_complete(path))
            path.write_text('{"setup_complete": true}', encoding="utf-8")
            self.assertTrue(is_setup_complete(path))

    def test_config_path_honours_data_directory_and_override(self):
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch.dict(
                os.environ, {"MIDDLETV_DATA_DIR": directory}, clear=False
            ):
                self.assertEqual(
                    oobe_config_path(), Path(directory) / "config" / "oobe.json"
                )
            override = Path(directory) / "custom.json"
            with mock.patch.dict(
                os.environ, {"MIDDLETV_OOBE_CONFIG": str(override)}, clear=False
            ):
                self.assertEqual(oobe_config_path(), override)

    def test_finish_writes_marker_and_calls_completion_callback(self):
        oobe = __import__(" middletv_oobe_app")
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "oobe.json"
            completed = mock.Mock()
            cancelled = mock.Mock()
            window = oobe.App(on_complete=completed, on_cancel=cancelled)
            window.show()
            window.config_file = lambda: target
            window.page_index = oobe.App.ADMIN_PAGE
            window.next_page()
            window.next_page()
            window.show_page(len(window.pages) - 1)
            window.admin_username.setText("admin")
            window.admin_password.setText("password123")
            window.admin_confirm.setText("password123")
            window.finish_setup()

            data = json.loads(target.read_text(encoding="utf-8"))
            self.assertTrue(data["setup_complete"])
            completed.assert_called_once_with()
            cancelled.assert_not_called()
            window.close()

    def test_shift_boots_live_os_instead_of_dev_panel(self):
        oobe = __import__(" middletv_oobe_app")
        callback = mock.Mock()
        window = oobe.App(on_developer_requested=callback)
        window.show()
        self.assertTrue(window.dev_panel.isHidden())

        QTest.keyClick(window, Qt.Key_Shift)
        callback.assert_called_once_with()
        self.assertTrue(window.dev_panel.isHidden())
        window.close()

    def test_ctrl_shift_does_not_activate_live_os(self):
        oobe = __import__(" middletv_oobe_app")
        callback = mock.Mock()
        window = oobe.App(on_developer_requested=callback)
        window.show()
        QTest.keyClick(window, Qt.Key_Shift, Qt.ControlModifier)
        callback.assert_not_called()
        window.close()

    def test_remote_code_launches_the_live_os(self):
        oobe = __import__(" middletv_oobe_app")
        callback = mock.Mock()
        window = oobe.App(on_developer_requested=callback)
        window.show()
        for digit in (Qt.Key_1, Qt.Key_2, Qt.Key_3, Qt.Key_4):
            QTest.keyClick(window, digit)
        callback.assert_called_once_with()
        window.close()

    def test_remote_code_is_ignored_while_editing_a_field(self):
        oobe = __import__(" middletv_oobe_app")
        callback = mock.Mock()
        window = oobe.App(on_developer_requested=callback)
        window.show()
        editor = QLineEdit(window)
        editor.show()
        editor.setFocus()
        for digit in (Qt.Key_1, Qt.Key_2, Qt.Key_3, Qt.Key_4):
            QTest.keyClick(editor, digit)
        callback.assert_not_called()
        self.assertEqual(editor.text(), "1234")
        window.close()

    def test_setup_wizard_is_available_from_settings(self):
        settings = mock.Mock(spec=SettingsApp)
        with mock.patch("apps.settings.app.importlib.import_module") as import_module:
            SettingsApp.open_setup_wizard(settings)
        import_module.assert_called_once_with(" middletv_oobe_app")
        kwargs = import_module.return_value.App.call_args.kwargs
        self.assertTrue(callable(kwargs["on_complete"]))
        self.assertTrue(callable(kwargs["on_cancel"]))
        import_module.return_value.App.return_value.showFullScreen.assert_called_once_with()

    def test_dev_skip_writes_marker_without_admin_validation(self):
        oobe = __import__(" middletv_oobe_app")
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "oobe.json"
            completed = mock.Mock()
            cancelled = mock.Mock()
            window = oobe.App(on_complete=completed, on_cancel=cancelled)
            window.show()
            window.config_file = lambda: target

            window.skip_setup()

            data = json.loads(target.read_text(encoding="utf-8"))
            self.assertTrue(data["setup_complete"])
            self.assertTrue(data["setup_skipped"])
            self.assertEqual(data["admin"]["username"], "")
            completed.assert_called_once_with()
            cancelled.assert_not_called()
            window.close()

    def test_progress_and_error_banner_track_wizard_state(self):
        oobe = __import__(" middletv_oobe_app")
        window = oobe.App()
        window.show()

        self.assertEqual(window.step_label.text(), f"Step 1 of {len(window.pages)}")
        self.assertEqual(window.progress.value(), 1)
        self.assertTrue(window.error_label.isHidden())

        window.summary_message("Need a username")
        self.assertFalse(window.error_label.isHidden())
        self.assertEqual(window.error_label.text(), "Need a username")

        window.show_page(1)
        self.assertTrue(window.error_label.isHidden())
        self.assertEqual(window.step_label.text(), f"Step 2 of {len(window.pages)}")
        self.assertEqual(window.progress.value(), 2)
        window.close()


class MainStartupTests(QtTestCase):
    def _run_main(self, *, show_selector=False, developer=False):
        fake_app = mock.Mock()
        with (
            mock.patch("main.QApplication", return_value=fake_app),
            mock.patch("main.Database"),
            mock.patch("main.load_config", return_value={}),
            mock.patch(
                "main.load_settings",
                return_value={"show_profile_selector_on_startup": show_selector},
            ),
            mock.patch("main.app_stylesheet", return_value=""),
            mock.patch("main.UIScaleController"),
            mock.patch("main.NavigationController"),
            mock.patch("main.VirtualKeyboardController"),
            mock.patch("main.ScreensaverController"),
            mock.patch("main.GamepadController"),
            mock.patch("core.event_filters.WindowEventFilterInstaller"),
            mock.patch("main.is_dev_runtime", return_value=developer),
            mock.patch("main.StartupScreen") as startup,
            mock.patch("main.Launcher") as launcher,
            mock.patch("core.profile_selector.ProfileSelectorScreen") as selector,
            mock.patch("main.importlib") as fake_importlib,
            mock.patch("main.QMessageBox.critical"),
        ):
            main.main()
            self.assertEqual(startup.call_count, 1)
            startup.call_args.args[0]()
        return {
            "app": fake_app,
            "startup": startup,
            "launcher": launcher,
            "selector": selector,
            "import_module": fake_importlib.import_module,
        }

    def test_setup_wizard_is_never_the_default_screen(self):
        result = self._run_main()
        result["import_module"].assert_not_called()
        result["launcher"].assert_called_once_with()
        result["selector"].assert_not_called()
        result["launcher"].return_value.showFullScreen.assert_called_once_with()
        self.assertTrue(callable(result["app"]._request_developer_mode))

    def test_profile_picker_is_an_opt_in_setting(self):
        result = self._run_main(show_selector=True)
        result["import_module"].assert_not_called()
        result["selector"].assert_called_once()
        result["launcher"].assert_not_called()
        result["selector"].return_value.showFullScreen.assert_called_once_with()

    def test_live_runtime_boots_the_same_startup_and_launcher(self):
        result = self._run_main(developer=True)
        result["import_module"].assert_not_called()
        result["launcher"].assert_called_once_with()
        result["launcher"].return_value.showFullScreen.assert_called_once_with()
        self.assertIsNone(result["startup"].call_args.kwargs["on_developer_requested"])


if __name__ == "__main__":
    unittest.main()
