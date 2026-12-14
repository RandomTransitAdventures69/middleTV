import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TEST_DATA_DIRECTORY = tempfile.TemporaryDirectory(prefix="middletv-regression-tests-")
os.environ.setdefault("MIDDLETV_DATA_DIR", _TEST_DATA_DIRECTORY.name)

from PySide6.QtCore import Qt, QEvent, QProcess
from PySide6.QtCore import QByteArray
from PySide6.QtNetwork import QNetworkReply
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QApplication, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QTextBrowser,
    QWidget,
)

from apps.base_app import BaseApp
from apps.files.app import App as FilesApp
from apps.flight_tracker.app import App as FlightTrackerApp
from apps.jellyfin.app import App as JellyfinApp
from apps.media_server.app import App as MediaServerApp
from apps.profiles.app import App as ProfilesApp
from apps.settings.app import App as SettingsApp
from apps.spotify.app import App as SpotifyApp, _load_tokens, _save_tokens
from apps.terminal.app import App as TerminalApp
from apps.tailscale.app import App as TailscaleApp
from apps.youtube.app import App as YouTubeApp
from core.ansi import ansi_256
from core.fact_manager import FactManager
from core.gamepad import GamepadController
from core.launcher import Launcher
from core.notification_manager import NotificationManager
from core.profile_manager import ProfileManagerError
from core.storage import _is_removable
from core.tailscale import TailscaleError, TailscaleStatus, parse_status
from core.virtual_keyboard import VirtualKeyboardController


class AppRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt_app = QApplication.instance() or QApplication([])

    @staticmethod
    def _tailscale_status_payload():
        return json.dumps({
            "BackendState": "Running",
            "CurrentTailnet": {"Name": "example.ts.net"},
            "Self": {
                "HostName": "living-room",
                "DNSName": "living-room.example.ts.net.",
                "TailscaleIPs": ["100.64.0.2"],
            },
            "Peer": {
                "p1": {
                    "HostName": "laptop",
                    "DNSName": "laptop.example.ts.net.",
                    "TailscaleIPs": ["100.64.0.3"],
                    "Online": True,
                    "OS": "macOS",
                },
                "p2": {
                    "HostName": "phone",
                    "DNSName": "phone.example.ts.net.",
                    "TailscaleIPs": ["100.64.0.4"],
                    "Online": False,
                    "OS": "Android",
                },
            },
        })

    def test_jellyfin_uses_shared_theme_and_root_back_handler(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            window = JellyfinApp(
                media_config_path=root / "media.json",
                legacy_config_path=root / "jellyfin.json",
                token_path=root / "tokens.json",
            )
        self.assertIsInstance(window, BaseApp)
        self.assertTrue(window.is_middletv_root)
        self.assertNotIn("#101014", window.styleSheet())
        self.assertFalse(hasattr(window, "browser"))
        self.assertFalse(window.handle_back())
        self.assertFalse(window.isVisible())
        window.close()

    def test_tailscale_status_populates_devices_and_button_states(self):
        with (
            mock.patch("core.tailscale.find_tailscale", return_value="/usr/bin/tailscale"),
            mock.patch.object(QProcess, "start"),
        ):
            window = TailscaleApp()
        window._show_status(parse_status(self._tailscale_status_payload()))
        self.assertIn("Connected", window.status.text())
        self.assertIn("example.ts.net", window.device.text())
        self.assertIn("100.64.0.2", window.device.text())
        self.assertEqual(
            [window.devices.item(i).text() for i in range(window.devices.count())],
            [
                "laptop.example.ts.net — Online",
                "phone.example.ts.net — Offline",
            ],
        )
        self.assertFalse(window.connect_button.isEnabled())
        self.assertTrue(window.disconnect_button.isEnabled())
        self.assertTrue(window.refresh_button.isEnabled())
        window.close()

    def test_tailscale_not_installed_disables_operations(self):
        with (
            mock.patch("core.tailscale.find_tailscale", return_value=None),
            mock.patch.object(QProcess, "start"),
        ):
            window = TailscaleApp()
        self.assertFalse(window.connect_button.isEnabled())
        self.assertFalse(window.disconnect_button.isEnabled())
        self.assertIn("Install Tailscale", window.info.text())
        self.assertIn("not installed", window.status.text().lower())
        self.assertTrue(window.devices.count() == 0)
        window.close()

    def test_tailscale_missing_cli_clears_stale_device_rows(self):
        with (
            mock.patch("core.tailscale.find_tailscale", return_value="/usr/bin/tailscale"),
            mock.patch.object(QProcess, "start"),
        ):
            window = TailscaleApp()
        window._show_status(parse_status(self._tailscale_status_payload()))
        self.assertEqual(window.devices.count(), 2)
        window._show_status(TailscaleStatus(False, state="Not on PATH"))
        self.assertEqual(window.devices.count(), 0)
        self.assertFalse(window.disconnect_button.isEnabled())
        window.close()

    def test_tailscale_transient_status_error_keeps_disconnect_available(self):
        with (
            mock.patch("core.tailscale.find_tailscale", return_value="/usr/bin/tailscale"),
            mock.patch.object(QProcess, "start"),
        ):
            window = TailscaleApp()
        window._show_status(parse_status(self._tailscale_status_payload()))
        window._show_status_error("temporary status failure")
        self.assertTrue(window.disconnect_button.isEnabled())
        self.assertFalse(window.connect_button.isEnabled())
        self.assertEqual(window.device.text(), "temporary status failure")
        window.close()

    def test_tailscale_status_query_timeout_restores_controls(self):
        with (
            mock.patch("core.tailscale.find_tailscale", return_value="/usr/bin/tailscale"),
            mock.patch.object(QProcess, "start"),
        ):
            window = TailscaleApp()
        window._status_timeout()
        self.assertIn("timed out", window.device.text())
        self.assertTrue(window.refresh_button.isEnabled())
        self.assertTrue(window.connect_button.isEnabled())
        window.close()

    def test_tailscale_operation_result_survives_status_refresh(self):
        with (
            mock.patch("core.tailscale.find_tailscale", return_value="/usr/bin/tailscale"),
            mock.patch.object(QProcess, "start"),
        ):
            window = TailscaleApp()
        window.process.readAllStandardOutput = mock.Mock(
            return_value=QByteArray(b"Connected to Tailnet.")
        )
        window._operation_finished(0, QProcess.ExitStatus.NormalExit)
        self.assertEqual(window.result.text(), "Connected to Tailnet.")
        window.status_process.readAllStandardOutput = mock.Mock(
            return_value=QByteArray(self._tailscale_status_payload().encode("utf-8"))
        )
        window._status_finished(0, QProcess.ExitStatus.NormalExit)
        self.assertEqual(window.result.text(), "Connected to Tailnet.")
        self.assertTrue(window.disconnect_button.isEnabled())
        window.close()

    def test_notification_can_be_shown_and_dismissed_cleanly(self):
        parent = QWidget()
        manager = NotificationManager(parent)
        with mock.patch(
            "core.notification_manager.load_settings",
            return_value={"notifications_enabled": True},
        ):
            notification = manager.show("Title", "Message", duration=100000)
        self.assertIsNotNone(notification)
        self.assertTrue(notification.isVisible())
        self.assertTrue(notification._fade_timer.isActive())
        notification.close()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.assertEqual(manager.notifications, [])
        parent.close()

    def test_deleted_keyboard_field_does_not_wedge_on_screen_keyboard(self):
        controller = VirtualKeyboardController(self.qt_app)
        field = QLineEdit()
        field.show()
        field.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        controller._opening = True
        controller._edit_field(field)
        self.assertFalse(controller._opening)
        controller.deleteLater()

    def test_failed_replace_restores_the_original_destination(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "example.txt"
            target.write_text("partial replacement", encoding="utf-8")
            backup_dir = Path(tempfile.mkdtemp(prefix="middletv-replace-", dir=directory))
            (backup_dir / target.name).write_text("original", encoding="utf-8")

            FilesApp._finish_replace(
                SimpleNamespace(), target, backup_dir, OSError("copy failed"),
            )

            self.assertEqual(target.read_text(encoding="utf-8"), "original")
            self.assertFalse(backup_dir.exists())

    def test_flight_filter_tolerates_placeholder_list_item(self):
        flights = QListWidget()
        flights.addItem("No aircraft are currently reported in this area.")
        fake = SimpleNamespace(
            search=QLineEdit(),
            flights=flights,
            aircraft=[],
        )
        FlightTrackerApp._render_flights(fake)
        self.assertIn("No aircraft", flights.item(0).text())

    def test_jellyfin_replaces_its_status_screen_instead_of_stacking_layouts(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            window = JellyfinApp(
                media_config_path=root / "media.json",
                legacy_config_path=root / "jellyfin.json",
                token_path=root / "tokens.json",
            )
        window.show_loading()
        self.assertIn("Connecting", window.status_page.message.text())
        window.show_error("Unable to connect.")
        self.assertIn("Unable to connect.", window.status_page.message.text())
        self.assertNotIn("Connecting", window.status_page.message.text())
        window.close()

    def test_second_media_connection_test_ignores_cancelled_reply(self):
        window = SettingsApp()
        server_data = {
            "servers": {"home": {"name": "Home", "url": "http://example.test"}},
            "active_server": "home",
        }
        replies = []

        def make_reply(_request):
            reply = mock.Mock()
            callbacks = []
            reply.finished.connect.side_effect = callbacks.append
            reply.abort.side_effect = lambda: [callback() for callback in callbacks]
            reply.errorString.return_value = "Operation canceled"
            reply.error.return_value = 0
            replies.append(reply)
            return reply

        with (
            mock.patch.object(window, "load_servers", return_value=server_data),
            mock.patch.object(window, "server_config_error", "", create=True),
            mock.patch.object(window._server_test_network, "get", side_effect=make_reply),
            mock.patch("apps.settings.app.QMessageBox.warning") as warning,
        ):
            window.test_media_connection()
            window.test_media_connection()
            warning.assert_not_called()
        self.assertIs(window._server_test_reply, replies[1])
        window.close()

    def test_spotify_tokens_are_validated_and_written_privately(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "spotify_tokens.json"
            path.write_text("[]", encoding="utf-8")
            with (
                mock.patch("apps.spotify.app.keyring", None),
                mock.patch("apps.spotify.app._token_path", return_value=path),
            ):
                self.assertEqual(_load_tokens(), {})
                _save_tokens({"access_token": "secret"})
                self.assertEqual(_load_tokens(), {"access_token": "secret"})
            if os.name == "posix":
                self.assertEqual(path.stat().st_mode & 0o077, 0)

    def test_spotify_details_escape_remote_text(self):
        item = QListWidgetItem("Playlist")
        item.setData(
            Qt.ItemDataRole.UserRole,
            {
                "type": "playlist",
                "item": {
                    "name": "<img src=http://example.test/x>",
                    "owner": {"display_name": "<b>owner</b>"},
                    "description": "<script>alert(1)</script>",
                },
            },
        )
        details = QTextBrowser()
        SpotifyApp.show_item(SimpleNamespace(details=details), item)
        rendered = details.toPlainText()
        self.assertIn("<img src=http://example.test/x>", rendered)
        self.assertIn("<b>owner</b>", rendered)
        self.assertIn("<script>alert(1)</script>", rendered)

    def test_terminal_uses_windows_shell_when_running_on_windows(self):
        window = TerminalApp()
        window.input.setText("echo hi")
        with (
            mock.patch("apps.terminal.app.os.name", "nt"),
            mock.patch.dict(os.environ, {"COMSPEC": "cmd.exe"}),
            mock.patch.object(window.process, "start") as start,
        ):
            window.run_command()
        self.assertEqual(
            start.call_args.args,
            ("cmd.exe", ["/d", "/s", "/c", "echo hi"]),
        )
        window.close()

    def test_terminal_enables_truecolor_environment(self):
        window = TerminalApp()
        environment = window.process.processEnvironment()
        self.assertEqual(environment.value("TERM"), "xterm-256color")
        self.assertEqual(environment.value("COLORTERM"), "truecolor")
        self.assertEqual(environment.value("FORCE_COLOR"), "1")
        self.assertEqual(environment.value("CLICOLOR_FORCE"), "1")
        self.assertFalse(environment.contains("NO_COLOR"))
        window.close()

    def test_terminal_forces_fastfetch_colors_only_when_needed(self):
        force = TerminalApp._with_forced_fetch_colors
        self.assertEqual(
            force("fastfetch --logo none"),
            "fastfetch --logo none --pipe false",
        )
        self.assertEqual(
            force("fastfetch --logo none | head -5"),
            "fastfetch --logo none --pipe false | head -5",
        )
        self.assertEqual(force("fastfetch --pipe false"), "fastfetch --pipe false")
        self.assertEqual(force("echo hi"), "echo hi")

    def test_terminal_renders_ansi_color_output(self):
        window = TerminalApp()
        window.output.clear()
        window._write_ansi("\x1b[38;2;255;0;0mred\x1b[0m\x1b[48;5;21m blue\x1b[49m plain")

        fragments = []
        iterator = window.output.document().begin().begin()
        while not iterator.atEnd():
            fragment = iterator.fragment()
            fragments.append((fragment.text(), fragment.charFormat()))
            iterator += 1

        self.assertEqual(fragments[0][0], "red")
        self.assertEqual(fragments[0][1].foreground().color().name(), "#ff0000")
        self.assertEqual(fragments[1][0], " blue")
        self.assertEqual(fragments[1][1].background().color().name(), ansi_256(21).name())
        self.assertEqual(fragments[2][0], " plain")
        self.assertEqual(fragments[2][1].background().style(), Qt.BrushStyle.NoBrush)
        window.close()

    def test_profile_cards_select_their_own_profile(self):
        manager = mock.Mock()
        manager.get_profiles.return_value = {
            "alice": {"name": "Alice"},
            "bob": {"name": "Bob"},
        }
        manager.picture_path.return_value = Path("/nonexistent")
        manager.get_active_id.return_value = "alice"
        selected = []
        window = ProfilesApp(profile_manager=manager)
        window.select_profile = lambda pid: selected.append(pid)
        for button in window.findChildren(QPushButton):
            if button.text() in (
                "Add Profile", "Edit Profile", "Edit Picture", "Set PIN",
                "Remove PIN", "Reset Settings", "Switch Profile",
                "Delete Profile", "Back",
            ):
                continue
            button.click()
        self.assertEqual(selected, ["alice", "bob"])
        window.close()

    def test_terminal_history_navigates_from_focused_input(self):
        window = TerminalApp()
        window.history = ["first", "second"]
        window.history_index = 2
        window.input.setFocus()
        QApplication.sendEvent(
            window.input, QKeyEvent(QEvent.Type.KeyPress, Qt.Key_Up, Qt.KeyboardModifier.NoModifier),
        )
        self.assertEqual(window.input.text(), "second")
        QApplication.sendEvent(
            window.input, QKeyEvent(QEvent.Type.KeyPress, Qt.Key_Up, Qt.KeyboardModifier.NoModifier),
        )
        self.assertEqual(window.input.text(), "first")
        QApplication.sendEvent(
            window.input, QKeyEvent(QEvent.Type.KeyPress, Qt.Key_Down, Qt.KeyboardModifier.NoModifier),
        )
        self.assertEqual(window.input.text(), "second")
        window.close()

    def test_settings_row_does_not_revert_unrelated_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            settings_path = data_dir / "settings.json"
            settings_path.write_text(
                json.dumps({"ui_scale": "100%", "startup_check_installation": False}),
                encoding="utf-8",
            )
            with (
                mock.patch("core.config.CONFIG_DIR", data_dir),
                mock.patch("apps.settings.app.QInputDialog.getItem", return_value=("110%", True)),
            ):
                from core.config import save_settings
                save_settings({"ui_scale": "100%", "startup_check_installation": False})
                window = SettingsApp()
                window.choose_setting("UI Scale", "ui_scale", ["90%", "100%", "110%", "125%", "150%"])
            saved = json.loads(settings_path.read_text())
            self.assertEqual(saved["ui_scale"], "110%")
            self.assertFalse(saved["startup_check_installation"])
            window.close()

    def test_youtube_ignores_stale_search_callbacks(self):
        window = YouTubeApp()
        window._search_generation = 2
        window.list.addItem("new result")
        window._show_results({"items": []}, generation=1)
        self.assertEqual(window.list.count(), 1)
        window._show_results({"items": []}, generation=2)
        self.assertEqual(window.list.count(), 0)
        window.close()

    def test_media_server_html_escapes_server_metadata(self):
        window = MediaServerApp()
        window.server = {
            "name": "<img src=x onerror=alert(1)>",
            "type": "jellyfin",
            "url": "http://example.test/?a=1&b=2",
        }
        window._render()
        rendered = window.info.toPlainText()
        self.assertIn("http://example.test/?a=1&b=2", rendered)
        self.assertNotIn("<img src", window.info.toHtml())
        self.assertIn("<img src=x onerror=alert(1)>", window.title.text())
        window.close()

    def test_jellyfin_back_after_error_does_not_use_a_web_view(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            window = JellyfinApp(
                media_config_path=root / "media.json",
                legacy_config_path=root / "jellyfin.json",
                token_path=root / "tokens.json",
            )
        window.show_loading()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        window.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key_F5, Qt.KeyboardModifier.NoModifier,
        ))
        self.assertFalse(hasattr(window, "browser"))
        window.close()

    def test_spotify_search_renders_playlists_and_albums(self):
        with mock.patch("apps.spotify.app.keyring", None), \
             mock.patch("apps.spotify.app._load_tokens", return_value={}):
            window = SpotifyApp()
        with mock.patch.object(window, "_api") as api:
            window.query.setText("query")
            window.search()
            kwargs = api.call_args.kwargs
            self.assertEqual(kwargs["on_success"], window._show_search_results)
        window._show_search_results({
            "tracks": {"items": [{"name": "Song", "artists": []}]},
            "playlists": {"items": [{"name": "List", "owner": {"display_name": "Me"}}]},
            "albums": {"items": [{"name": "Album", "artists": [{"name": "Artist"}]}]},
        })
        texts = [window.list.item(i).text() for i in range(window.list.count())]
        self.assertTrue(any(text.startswith("Track:") for text in texts))
        self.assertTrue(any(text.startswith("Playlist:") for text in texts))
        self.assertTrue(any(text.startswith("Album:") for text in texts))
        window.close()

    def test_spotify_token_response_is_validated(self):
        with mock.patch("apps.spotify.app.keyring", None), \
             mock.patch("apps.spotify.app._load_tokens", return_value={}):
            window = SpotifyApp()
        with mock.patch("apps.spotify.app.QMessageBox.warning") as warning:
            window._tokens_received({"expires_in": 3600})
        warning.assert_called_once()
        window.close()

    def test_files_unmount_only_navigates_home_for_the_unmounted_drive(self):
        fake = SimpleNamespace(
            _unmount_path="/Volumes/Other",
            current_path=Path.home() / "Videos",
            set_directory=mock.Mock(),
            refresh_volumes=mock.Mock(),
            unmount_process=SimpleNamespace(
                readAllStandardOutput=lambda: b"",
            ),
        )
        with mock.patch("apps.files.app.QMessageBox"):
            FilesApp._unmount_finished(fake, 0, 0)
        fake.set_directory.assert_not_called()

    def test_window_event_filters_cover_dynamically_added_children(self):
        from PySide6.QtCore import QObject
        from core.event_filters import WindowEventFilterInstaller

        seen = []

        class Recorder(QObject):
            def eventFilter(self, obj, event):
                seen.append(obj)
                return False

        window = QWidget()
        recorder = Recorder()
        installer = WindowEventFilterInstaller([recorder])
        installer.install_on(window)
        # A child created after installation must still gain the filters.
        child = QLineEdit(window)
        QApplication.sendEvent(
            child,
            QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_A, Qt.KeyboardModifier.NoModifier),
        )
        import shiboken6
        child_ptr = shiboken6.getCppPointer(child)[0]
        self.assertTrue(any(shiboken6.getCppPointer(obj)[0] == child_ptr for obj in seen))
        window.close()
        installer.deleteLater()
        recorder.deleteLater()

    def test_oobe_reuses_error_label_and_saves_privately(self):
        import importlib
        import stat
        oobe = importlib.import_module(" middletv_oobe_app")
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "oobe.json"
            window = oobe.App()
            window.show()
            window.config_file = lambda: target
            window.page_index = oobe.App.ADMIN_PAGE
            window.next_page()
            window.next_page()
            overlays = [
                label for label in window.findChildren(QLabel)
                if label.objectName() == "errorOverlay"
            ]
            self.assertEqual(len(overlays), 1)
            window.show_page(0)
            self.assertFalse(overlays[0].isVisible())
            window.admin_username.setText("admin")
            window.admin_password.setText("password123")
            window.admin_confirm.setText("password123")
            window.show_page(len(window.pages) - 1)
            window.finish_setup()
            data = json.loads(target.read_text())
            self.assertTrue(data["setup_complete"])
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
            window.close()

    def test_launcher_external_command_does_not_use_shell(self):
        launcher = Launcher()
        with (
            mock.patch("core.launcher.subprocess.Popen") as popen,
            mock.patch.object(launcher, "show"),
        ):
            launcher.open_app({"command": "echo hi && echo bye"})
        popen.assert_called_once_with(["echo", "hi", "&&", "echo", "bye"], shell=False)
        launcher.windows.clear()

    def test_launcher_still_shows_home_when_profiles_are_corrupt(self):
        launcher = Launcher()
        launcher.windows.append(mock.Mock())
        with (
            mock.patch.object(launcher.profile_manager, "reload", side_effect=ProfileManagerError("bad data")),
            mock.patch.object(launcher, "apply_theme"),
            mock.patch.object(launcher, "load_wallpaper"),
            mock.patch.object(launcher, "populate_grid"),
            mock.patch.object(launcher, "showFullScreen") as show,
        ):
            launcher._on_child_closed(launcher.windows[0])
        show.assert_called_once_with()


class CoreRegressionTests(unittest.TestCase):
    def test_windows_powershell_timeout_is_not_fatal(self):
        fake_windll = mock.Mock()
        fake_windll.kernel32.GetDriveTypeW.return_value = 2
        with (
            mock.patch("core.storage.platform.system", return_value="Windows"),
            mock.patch("core.storage.shutil.which", return_value="powershell.exe"),
            mock.patch("ctypes.windll", fake_windll, create=True),
            mock.patch(
                "core.storage.subprocess.run",
                side_effect=subprocess.TimeoutExpired("powershell.exe", 5),
            ),
        ):
            self.assertFalse(_is_removable("C:\\"))

    def test_gamepad_hot_swap_is_detected_without_count_change(self):
        old_device = mock.Mock()
        new_device = mock.Mock()
        for device in (old_device, new_device):
            device.get_numhats.return_value = 0
            device.get_numaxes.return_value = 0
            device.get_numbuttons.return_value = 0

        device_added = 1541
        pygame = SimpleNamespace(
            error=RuntimeError,
            JOYDEVICEADDED=device_added,
            JOYDEVICEREMOVED=1542,
            CONTROLLERDEVICEADDED=1619,
            CONTROLLERDEVICEREMOVED=1620,
            event=SimpleNamespace(get=lambda: [SimpleNamespace(type=device_added)]),
            joystick=SimpleNamespace(
                get_count=lambda: 1,
                Joystick=lambda index: new_device,
            ),
            CONTROLLER_BUTTON_DPAD_UP=11,
            CONTROLLER_BUTTON_DPAD_DOWN=12,
            CONTROLLER_BUTTON_DPAD_LEFT=13,
            CONTROLLER_BUTTON_DPAD_RIGHT=14,
            CONTROLLER_BUTTON_A=0,
            CONTROLLER_BUTTON_B=1,
            CONTROLLER_AXIS_LEFTX=0,
            CONTROLLER_AXIS_LEFTY=1,
        )
        controller = SimpleNamespace(
            pygame=pygame,
            controller_api=None,
            joysticks=[old_device],
            controllers=[],
            error="",
            _pressed_actions=set(),
            _pressed_buttons=set(),
            _repeat_times={},
            old_device=old_device,
            new_device=new_device,
        )

        def refresh_devices():
            controller.old_device.quit()
            controller.joysticks = [controller.new_device]

        controller._refresh_devices = refresh_devices
        GamepadController.poll(controller)
        self.assertEqual(controller.joysticks, [new_device])
        old_device.quit.assert_called_once_with()

    def test_malformed_facts_payload_is_ignored(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "facts.json"
            path.write_text("[1, 2, 3]", encoding="utf-8")
            manager = SimpleNamespace(config_file=path)
            manager.data = FactManager.load(manager)
            self.assertEqual(manager.data, {"facts": []})
            path.write_text(
                json.dumps({"facts": [None, 42, {"text": "A valid fact"}]}),
                encoding="utf-8",
            )
            manager.data = FactManager.load(manager)
            self.assertIsNotNone(FactManager.get_random_fact(manager))

    def test_non_object_tailscale_status_is_rejected(self):
        for payload in ("[]", '"running"', "42"):
            with self.subTest(payload=payload), self.assertRaises(TailscaleError):
                parse_status(payload)

    def test_aborted_async_reply_is_not_read(self):
        from core.api import APIIntegrations

        finished = {}

        class Signal:
            def connect(self, callback):
                finished["callback"] = callback

        reply = mock.Mock()
        reply.finished = Signal()
        reply.error.return_value = QNetworkReply.NetworkError.OperationCanceledError
        reply.errorString.return_value = "Operation canceled"
        errors = []
        with (
            mock.patch.object(APIIntegrations, "_prepare", return_value=("https://example.test", {}, None)),
            mock.patch("core.api.QNetworkAccessManager") as manager,
        ):
            manager.return_value.get.return_value = reply
            APIIntegrations().request_async(
                "example", on_success=lambda data: None, on_error=errors.append
            )
        finished["callback"]()
        reply.readAll.assert_not_called()
        self.assertTrue(errors)
        self.assertIn("canceled", errors[0].lower())

    def test_global_stylesheet_covers_widgets_used_across_apps(self):
        from core.theme import app_stylesheet

        stylesheet = app_stylesheet("modern", "#3fa9ff")
        for selector in (
            "QTableWidget", "QSpinBox", "QProgressBar", "QCheckBox",
            "QScrollArea", "QMenu", "QPushButton:disabled", "QHeaderView::section",
        ):
            with self.subTest(selector=selector):
                self.assertIn(selector, stylesheet)
        self.assertIn("font-size: 18px", stylesheet)
        self.assertIn("font-size: 16px", stylesheet)

    def test_stubborn_vlc_process_is_killed(self):
        process = mock.Mock()
        process.poll.return_value = None
        process.wait.side_effect = [
            subprocess.TimeoutExpired("vlc", 2),
            None,
        ]
        player = SimpleNamespace(process=process, port=None)
        from core.media import VLCPlayer

        VLCPlayer.stop(player)
        process.kill.assert_called_once_with()
        self.assertEqual(process.wait.call_count, 2)


if __name__ == "__main__":
    unittest.main()
