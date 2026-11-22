"""Live Developer Mode, hidden activation and Xbox controller contracts."""

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TEST_DATA_DIRECTORY = tempfile.TemporaryDirectory(prefix="middletv-devmode-tests-")
os.environ.setdefault("MIDDLETV_DATA_DIR", _TEST_DATA_DIRECTORY.name)

from PySide6.QtCore import QEvent, QRect, Qt  # noqa: E402
from PySide6.QtGui import QKeyEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication, QPushButton, QScrollArea, QTabWidget, QWidget,
)

import main  # noqa: E402
from core import dev_mode, gamepad  # noqa: E402
from core.dev_activation import KEYPAD_DIGIT_BASE  # noqa: E402
from core.focus_memory import FocusMemoryController  # noqa: E402
from core.gamepad_navigation import GamepadNavigation  # noqa: E402
from core.launcher import Launcher  # noqa: E402
from core.profile_selector import ProfileSelectorScreen  # noqa: E402
from core.startup import StartupScreen  # noqa: E402


def _key_event(key, modifiers=Qt.KeyboardModifier.NoModifier):
    return QKeyEvent(QEvent.Type.KeyPress, key, modifiers)


def _keypad_event(digit):
    return _key_event(KEYPAD_DIGIT_BASE + digit)


class DevRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def test_dev_runtime_accepts_argument_or_environment_flag(self):
        with mock.patch.object(dev_mode.sys, "argv", ["main.py"]):
            with mock.patch.dict(os.environ, {}, clear=True):
                self.assertFalse(dev_mode.is_dev_runtime())
            with mock.patch.dict(os.environ, {}, clear=True):
                self.assertTrue(dev_mode.is_dev_runtime(["main.py", dev_mode.DEV_ARG]))
            with mock.patch.dict(os.environ, {dev_mode.DEV_ENV_FLAG: "1"}, clear=True):
                self.assertTrue(dev_mode.is_dev_runtime())

    def test_isolated_tree_copies_state_and_skips_setup(self):
        with tempfile.TemporaryDirectory() as source_name:
            source = Path(source_name)
            (source / "config").mkdir()
            (source / "profiles" / "default").mkdir(parents=True)
            marker = source / "config" / "oobe.json"
            marker.write_text(
                '{"setup_complete": false, "theme": "terminal"}', encoding="utf-8",
            )
            (source / "config" / "apps.json").write_text("[]", encoding="utf-8")
            (source / "middletv.sqlite3").write_bytes(b"database-copy")
            database = SimpleNamespace(path=source / "middletv.sqlite3")

            with (
                mock.patch.object(dev_mode, "BASE_DIR", source),
                mock.patch("core.database.Database", return_value=database),
            ):
                data_dir = dev_mode.create_isolated_data_dir()

            self.addCleanup(shutil.rmtree, data_dir, ignore_errors=True)
            self.assertTrue((data_dir / "config" / "apps.json").exists())
            self.assertTrue((data_dir / "profiles" / "default").is_dir())
            self.assertEqual((data_dir / "middletv.sqlite3").read_bytes(), b"database-copy")
            live_marker = data_dir / "config" / "oobe.json"
            self.assertTrue(dev_mode._read_oobe_marker(live_marker)["setup_complete"])
            self.assertFalse(dev_mode._read_oobe_marker(marker)["setup_complete"])

    def test_live_runtime_is_launched_with_isolated_environment(self):
        with tempfile.TemporaryDirectory() as data_name:
            data_dir = Path(data_name)
            with (
                mock.patch.object(dev_mode, "create_isolated_data_dir", return_value=data_dir),
                mock.patch.object(dev_mode.subprocess, "Popen") as popen,
                mock.patch.object(dev_mode.sys, "executable", "/usr/bin/python3"),
                mock.patch.object(dev_mode.sys, "argv", ["main.py"]),
            ):
                process, returned = dev_mode.launch_live_runtime()

            self.assertIs(process, popen.return_value)
            self.assertEqual(returned, data_dir)
            args, kwargs = popen.call_args
            self.assertEqual(args[0], ["/usr/bin/python3", "main.py", dev_mode.DEV_ARG])
            environment = kwargs["env"]
            self.assertEqual(environment[dev_mode.DEV_ENV_FLAG], "1")
            self.assertEqual(environment["MIDDLETV_DATA_DIR"], str(data_dir))
            self.assertEqual(environment["MIDDLETV_CONFIG_DIR"], str(data_dir / "config"))

    def test_bundled_launch_does_not_pass_the_executable_twice(self):
        with tempfile.TemporaryDirectory() as data_name:
            data_dir = Path(data_name)
            with (
                mock.patch.object(dev_mode, "create_isolated_data_dir", return_value=data_dir),
                mock.patch.object(dev_mode.subprocess, "Popen") as popen,
                mock.patch.object(dev_mode.sys, "executable", "/Applications/MiddleTV.app/Contents/MacOS/MiddleTV"),
                mock.patch.object(dev_mode.sys, "frozen", True, create=True),
            ):
                dev_mode.launch_live_runtime()
            self.assertEqual(
                popen.call_args.args[0],
                ["/Applications/MiddleTV.app/Contents/MacOS/MiddleTV", dev_mode.DEV_ARG],
            )

    def test_developer_window_has_no_chrome_and_hides_the_cursor(self):
        previous_mode = getattr(self.qapp, "_developer_mode", None)
        previous_override = getattr(self.qapp, "_developer_cursor_override", False)
        self.addCleanup(
            setattr, self.qapp, "_developer_mode", previous_mode,
        )
        self.addCleanup(
            setattr, self.qapp, "_developer_cursor_override", previous_override,
        )
        self.addCleanup(dev_mode.restore_developer_cursor)

        screen = SimpleNamespace(geometry=lambda: QRect(0, 0, 1280, 720))
        with mock.patch.object(dev_mode.QApplication, "primaryScreen", return_value=screen):
            window = QWidget()
            dev_mode.configure_developer_window(window)

        self.assertTrue(window.windowFlags() & Qt.WindowType.FramelessWindowHint)
        self.assertTrue(window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
        self.assertTrue(self.qapp._developer_mode)
        self.assertTrue(self.qapp._developer_cursor_override)
        window.close()

    def test_exit_filter_only_acts_in_the_live_runtime(self):
        handler = mock.Mock(return_value=True)
        previous = getattr(self.qapp, "_exit_developer_mode", None)
        self.qapp._exit_developer_mode = handler
        self.addCleanup(setattr, self.qapp, "_exit_developer_mode", previous)

        exit_filter = dev_mode.DevModeExitFilter()
        window = QWidget()
        self.addCleanup(window.close)

        self.assertFalse(exit_filter.eventFilter(
            window, _key_event(Qt.Key_D, Qt.KeyboardModifier.ControlModifier),
        ))
        handler.assert_not_called()

        combo = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
        self.assertTrue(exit_filter.eventFilter(window, _key_event(Qt.Key_D, combo)))
        self.assertTrue(exit_filter.eventFilter(window, _key_event(Qt.Key_Escape, combo)))
        self.assertEqual(handler.call_count, 2)

    def test_live_session_cleans_up_its_temporary_tree(self):
        with tempfile.TemporaryDirectory() as data_name:
            data_dir = Path(data_name)
            process = mock.Mock()
            process.poll.return_value = 3
            callback = mock.Mock()
            session = dev_mode.LiveRuntimeSession(process, data_dir, on_exit=callback)
            session._poll()
            self.assertFalse(data_dir.exists())
            callback.assert_called_once_with(3)
            session.deleteLater()


class HiddenActivationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def test_startup_accepts_shift_and_remote_code(self):
        requests = []
        screen = StartupScreen(
            lambda: None, on_developer_requested=lambda: requests.append("dev"),
        )
        self.addCleanup(screen.close)

        screen.keyPressEvent(_key_event(Qt.Key_Shift))
        for digit in (1, 2, 3, 4):
            screen.keyPressEvent(_keypad_event(digit))
        self.assertEqual(requests, ["dev", "dev"])

    def test_shift_with_control_is_not_an_activation(self):
        requests = []
        screen = StartupScreen(
            lambda: None, on_developer_requested=lambda: requests.append("dev"),
        )
        self.addCleanup(screen.close)
        combo = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
        screen.keyPressEvent(_key_event(Qt.Key_Shift, combo))
        self.assertEqual(requests, [])

    def test_profile_selector_keeps_shift_and_code_hidden_but_functional(self):
        requests = []
        manager = SimpleNamespace(
            get_profiles=lambda: {
                "default": {"name": "Default"},
                "guest": {"name": "Guest", "is_guest": True},
            },
            last_profile_id=lambda: "default",
            get_active_id=lambda: "default",
            has_pin=lambda _profile_id: False,
            display_name=lambda profile_id: profile_id.title(),
            picture_path=lambda _picture: None,
        )
        with (
            mock.patch("core.profile_selector.ProfileManager", return_value=manager),
            mock.patch("core.profile_selector.load_settings", return_value={}),
            mock.patch(
                "core.profile_selector.load_config",
                return_value={"ui_theme": "modern", "accent_color": None},
            ),
        ):
            selector = ProfileSelectorScreen(
                startup=True, on_developer_requested=lambda: requests.append("dev"),
            )
        self.addCleanup(selector.close)

        selector.keyPressEvent(_key_event(Qt.Key_Shift))
        for digit in (1, 2, 3, 4):
            selector.keyPressEvent(_key_event(ord(str(digit))))
        self.assertEqual(requests, ["dev", "dev"])
        self.assertFalse(getattr(selector, "developer_activation_screen", False))

        # Focus sits on a profile card in normal use; the activation tracker
        # must still see the controller/keyboard gestures on that child.
        selector.show()
        self.qapp.processEvents()
        card = next(iter(selector._card_buttons.values()))
        card.setFocus()
        QTest.keyClick(card, Qt.Key_Shift)
        self.assertEqual(requests, ["dev", "dev", "dev"])


class HomeScreenActivationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def test_home_screen_exposes_an_invisible_controller_activation_point(self):
        launcher = Launcher()
        self.addCleanup(launcher.close)
        point = launcher.dev_activation_point
        self.assertEqual(point.objectName(), "developerActivationPoint")
        self.assertTrue(main.is_developer_activation_target(point))
        self.assertTrue(point.focusPolicy() & Qt.FocusPolicy.StrongFocus)

    def test_shift_and_remote_code_from_home_use_the_same_live_os_entry(self):
        callback = mock.Mock()
        previous = getattr(self.qapp, "_request_developer_mode", None)
        self.qapp._request_developer_mode = callback
        self.addCleanup(setattr, self.qapp, "_request_developer_mode", previous)

        launcher = Launcher()
        self.addCleanup(launcher.close)
        launcher.show()
        self.qapp.processEvents()

        QTest.keyClick(launcher, Qt.Key_Shift)
        for digit in (Qt.Key_1, Qt.Key_2, Qt.Key_3, Qt.Key_4):
            QTest.keyClick(launcher, digit)
        self.qapp.processEvents()
        self.assertEqual(callback.call_count, 2)

    def test_controller_select_on_activation_point_uses_the_same_entry(self):
        callback = mock.Mock()
        previous = getattr(self.qapp, "_request_developer_mode", None)
        self.qapp._request_developer_mode = callback
        self.addCleanup(setattr, self.qapp, "_request_developer_mode", previous)

        launcher = Launcher()
        self.addCleanup(launcher.close)
        launcher.dev_activation_point.click()
        callback.assert_called_once_with()


class GamepadMappingTests(unittest.TestCase):
    def _fake_controller(self, buttons=(), axes=None):
        return SimpleNamespace(
            id="xbox-one",
            get_button=lambda button: button in buttons,
            get_axis=lambda axis: (axes or {}).get(axis, 0),
        )

    def _fake_pygame(self):
        button_ids = {
            "CONTROLLER_BUTTON_A": 0,
            "CONTROLLER_BUTTON_B": 1,
            "CONTROLLER_BUTTON_X": 2,
            "CONTROLLER_BUTTON_Y": 3,
            "CONTROLLER_BUTTON_LEFTSHOULDER": 4,
            "CONTROLLER_BUTTON_RIGHTSHOULDER": 5,
            "CONTROLLER_BUTTON_GUIDE": 10,
            "CONTROLLER_BUTTON_DPAD_UP": 11,
            "CONTROLLER_BUTTON_DPAD_DOWN": 12,
            "CONTROLLER_BUTTON_DPAD_LEFT": 13,
            "CONTROLLER_BUTTON_DPAD_RIGHT": 14,
            "CONTROLLER_AXIS_LEFTX": 0,
            "CONTROLLER_AXIS_LEFTY": 1,
            "CONTROLLER_AXIS_TRIGGERLEFT": 2,
            "CONTROLLER_AXIS_TRIGGERRIGHT": 3,
        }
        values = SimpleNamespace(
            error=RuntimeError,
            JOYDEVICEADDED=1541,
            JOYDEVICEREMOVED=1542,
            CONTROLLERDEVICEADDED=1619,
            CONTROLLERDEVICEREMOVED=1620,
            event=SimpleNamespace(get=lambda: []),
            joystick=SimpleNamespace(get_count=lambda: 1),
        )
        for name, value in button_ids.items():
            setattr(values, name, value)
        return values, button_ids

    def _polling_controller(self, fake_controller):
        pygame, ids = self._fake_pygame()
        controller = SimpleNamespace(
            pygame=pygame,
            controller_api=object(),
            joysticks=[],
            controllers=[fake_controller],
            _pressed_actions=set(),
            _pressed_buttons=set(),
            _pressed_specials=set(),
            _repeat_times={},
            error="",
        )
        controller._send = mock.Mock()
        return controller, ids

    def test_full_xbox_mapping_exists_and_guide_button_is_never_consumed(self):
        actions = {action for _, action in gamepad._SDL_BUTTON_ACTIONS}
        actions.update(action for _, action in gamepad._JOYSTICK_BUTTON_ACTIONS)
        actions.update(action for _, action in gamepad._TRIGGER_AXES)
        self.assertTrue({
            "select", "back", "secondary", "tertiary",
            "previous_section", "next_section", "scroll_up", "scroll_down",
        } <= actions)
        self.assertTrue(all(
            "GUIDE" not in name for name, _ in gamepad._SDL_BUTTON_ACTIONS
        ))

        guide = self._fake_controller(buttons=[10])
        controller, _ids = self._polling_controller(guide)
        gamepad.GamepadController.poll(controller)
        controller._send.assert_not_called()

    def test_x_y_shoulders_and_triggers_dispatch_contextual_actions(self):
        pygame, ids = self._fake_pygame()
        axes = {
            ids["CONTROLLER_AXIS_TRIGGERLEFT"]: 32767,
            ids["CONTROLLER_AXIS_TRIGGERRIGHT"]: 32767,
        }
        fake = self._fake_controller(
            buttons=[
                ids["CONTROLLER_BUTTON_X"], ids["CONTROLLER_BUTTON_Y"],
                ids["CONTROLLER_BUTTON_LEFTSHOULDER"],
                ids["CONTROLLER_BUTTON_RIGHTSHOULDER"],
            ],
            axes=axes,
        )
        controller, _ = self._polling_controller(fake)
        gamepad.GamepadController.poll(controller)
        sent = {call.args[0] for call in controller._send.call_args_list}
        self.assertTrue({
            "secondary", "tertiary", "previous_section", "next_section",
            "scroll_up", "scroll_down",
        } <= sent)

    def test_buttons_are_edge_triggered_and_exit_chord_is_reserved(self):
        pygame, ids = self._fake_pygame()
        fake = self._fake_controller(buttons=[ids["CONTROLLER_BUTTON_A"]])
        controller, _ = self._polling_controller(fake)

        gamepad.GamepadController.poll(controller)
        gamepad.GamepadController.poll(controller)
        self.assertEqual(controller._send.call_count, 1)

        fake.get_button = lambda button: False
        gamepad.GamepadController.poll(controller)
        fake.get_button = lambda button: button in [
            ids["CONTROLLER_BUTTON_A"],
        ]
        gamepad.GamepadController.poll(controller)
        self.assertEqual(controller._send.call_count, 2)

        fake.get_button = lambda button: button in [
            ids["CONTROLLER_BUTTON_B"],
            ids["CONTROLLER_BUTTON_LEFTSHOULDER"],
            ids["CONTROLLER_BUTTON_RIGHTSHOULDER"],
        ]
        controller._send.reset_mock()
        gamepad.GamepadController.poll(controller)
        sent = [call.args[0] for call in controller._send.call_args_list]
        self.assertIn("exit_dev", sent)
        self.assertNotIn("back", sent)


class GamepadNavigationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def test_screen_hook_receives_contextual_actions(self):
        class Screen(QWidget):
            def __init__(self):
                super().__init__()
                self.actions = []

            def handle_gamepad_action(self, action):
                self.actions.append(action)
                return True

        screen = Screen()
        button = QPushButton(screen)
        self.addCleanup(screen.close)
        with (
            mock.patch.object(QApplication, "focusWidget", return_value=button),
            mock.patch.object(QApplication, "activeWindow", return_value=screen),
        ):
            self.assertTrue(GamepadNavigation().dispatch("secondary"))
        self.assertEqual(screen.actions, ["secondary"])

    def test_bumper_switches_the_visible_tab_widget(self):
        tabs = QTabWidget()
        tabs.addTab(QWidget(), "One")
        tabs.addTab(QWidget(), "Two")
        self.addCleanup(tabs.close)
        with mock.patch.object(QApplication, "focusWidget", return_value=tabs):
            self.assertTrue(GamepadNavigation().dispatch("next_section"))
        self.assertEqual(tabs.currentIndex(), 1)

    def test_trigger_scrolls_the_nearest_scroll_area(self):
        scroll = QScrollArea()
        body = QWidget()
        body.setMinimumHeight(2000)
        scroll.setWidget(body)
        scroll.show()
        self.addCleanup(scroll.close)
        self.qapp.processEvents()
        bar = scroll.verticalScrollBar()
        bar.setValue(0)
        with mock.patch.object(QApplication, "focusWidget", return_value=body):
            self.assertTrue(GamepadNavigation().dispatch("scroll_down"))
        self.assertGreater(bar.value(), 0)


class FocusMemoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def test_focus_is_restored_only_after_a_screen_was_remembered(self):
        window = QWidget()
        window.setObjectName("FocusMemoryTestWindow")
        first = QPushButton("First", window)
        second = QPushButton("Second", window)
        self.addCleanup(window.close)
        window.show()
        self.qapp.processEvents()
        memory = FocusMemoryController()

        memory._restore(window)
        self.assertIsNot(QApplication.focusWidget(), second)

        second.setFocus()
        memory.eventFilter(second, QEvent(QEvent.Type.FocusIn))
        first.setFocus()
        memory._restore(window)
        self.qapp.processEvents()
        self.assertIs(QApplication.focusWidget(), second)


if __name__ == "__main__":
    unittest.main()
