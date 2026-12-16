import sys
import logging
import importlib

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox
from core.app_manager import ApplicationRegistryError
from core.config import load_config, load_settings
from core.database import Database, DatabaseError
from core.dev_mode import (
    configure_developer_window,
    DevModeExitFilter,
    is_dev_runtime,
    launch_live_runtime,
    LiveRuntimeSession,
    restore_developer_cursor,
)
from core.focus_memory import FocusMemoryController
from core.gamepad import GamepadController
from core.gamepad_navigation import GamepadNavigation
from core.launcher import Launcher
from core.navigation import NavigationController
from core.oobe import is_setup_complete
from core.profile_manager import ProfileManagerError
from core.startup import StartupScreen
from core.theme import app_stylesheet
from core.virtual_keyboard import VirtualKeyboardController
from core.ui_scale import UIScaleController
from core.screensaver import ScreensaverController


def is_developer_activation_target(widget):
    """True when a widget is the hidden live-OS activation point."""
    return bool(getattr(widget, "developer_activation_screen", False))


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    app = QApplication(sys.argv)
    try:
        Database().initialize()
    except DatabaseError as error:
        logging.exception("Could not initialize the MiddleTV database")
        QMessageBox.critical(
            None,
            "MiddleTV could not start",
            f"The application database could not be initialized:\n\n{error}",
        )
        return 1
    config = load_config()
    app.setStyleSheet(app_stylesheet(config.get("ui_theme", "modern"), config.get("accent_color")))
    scale = UIScaleController(app)
    app._ui_scale_controller = scale

    nav = NavigationController()
    app._navigation_controller = nav
    keyboard = VirtualKeyboardController(app)
    app._virtual_keyboard_controller = keyboard
    screensaver = ScreensaverController(app)
    app._screensaver_controller = screensaver
    gamepad = GamepadController(app)
    app._gamepad_controller = gamepad

    focus_memory = FocusMemoryController()
    app._focus_memory_controller = focus_memory
    gamepad_nav = GamepadNavigation()
    app._gamepad_navigation = gamepad_nav
    dev_exit_filter = DevModeExitFilter()
    app._developer_mode = False

    app.aboutToQuit.connect(gamepad.close)
    app.aboutToQuit.connect(restore_developer_cursor)

    # PySide6 6.11 on macOS segfaults when a Python event filter is installed
    # on QApplication while WebEngine posts events for its internal QObjects.
    # Attach the same filters to each window instead.
    from core.event_filters import WindowEventFilterInstaller
    installer = WindowEventFilterInstaller(
        [nav, keyboard, scale, screensaver, focus_memory, gamepad_nav, dev_exit_filter],
        app,
    )
    app._event_filter_installer = installer

    holder = {}

    def request_dev_mode():
        """Launch a full-screen live instance of this same application."""
        if getattr(app, "_live_runtime_session", None) is not None:
            return
        try:
            process, data_dir = launch_live_runtime()
        except OSError as error:
            logging.exception("Could not launch the live OS testing runtime")
            QMessageBox.critical(
                None, "Live OS Testing", f"Could not start the test OS:\n\n{error}"
            )
            return
        holder["live_runtime"] = process

        def runtime_finished(_returncode):
            holder.pop("live_runtime", None)
            app._live_runtime_session = None

        app._live_runtime_session = LiveRuntimeSession(
            process, data_dir, on_exit=runtime_finished, parent=app,
        )

    def exit_dev_mode():
        if not getattr(app, "_developer_mode", False):
            return False
        restore_developer_cursor()
        app.quit()
        return True

    app._exit_developer_mode = exit_dev_mode
    app._request_developer_mode = request_dev_mode

    def handle_gamepad_action(action, source=None):
        if action == "exit_dev":
            return exit_dev_mode()
        focus = QApplication.focusWidget()
        active = QApplication.activeWindow() or (focus.window() if focus else None)
        if action == "select" and (
            is_developer_activation_target(active)
            or is_developer_activation_target(focus)
        ):
            request_dev_mode()
            return True
        if action in ("up", "down", "left", "right", "select", "back"):
            return False
        return gamepad_nav.dispatch(action)

    gamepad.action_handler = handle_gamepad_action

    def show_launcher(developer=False):
        try:
            launcher = Launcher()
            holder["launcher"] = launcher
            if developer:
                configure_developer_window(launcher)
            installer.install_on(launcher)
            launcher.showFullScreen()
        except (ApplicationRegistryError, DatabaseError, ProfileManagerError) as error:
            logging.exception("Could not construct the MiddleTV home screen")
            QMessageBox.critical(None, "MiddleTV could not start", str(error))
            app.quit()

    def show_profile_manager(manager=None):
        from apps.profiles.app import App as ProfilesApp

        try:
            window = ProfilesApp(profile_manager=manager) if manager else ProfilesApp()
            holder["profile_manager"] = window
            installer.install_on(window)
            window.showFullScreen()
        except (DatabaseError, ProfileManagerError) as error:
            logging.exception("Could not open profile management!")
            QMessageBox.critical(None, "Profiles", str(error))

    def show_oobe():
        """Run first-time setup, then continue to the profile selector."""
        try:
            # The proof-of-concept wizard keeps its historical leading-space
            # filename, so import it explicitly rather than as a normal module.
            module = importlib.import_module(" middletv_oobe_app")

            def completed():
                holder.pop("oobe", None)
                QTimer.singleShot(0, show_selector)

            def cancelled():
                holder.pop("oobe", None)
                QTimer.singleShot(0, app.quit)

            window = module.App(
                on_complete=completed,
                on_cancel=cancelled,
                on_developer_requested=request_dev_mode,
            )
            holder["oobe"] = window
            installer.install_on(window)
            window.showFullScreen()
        except Exception as error:
            logging.exception("Could not show first-run setup")
            QMessageBox.critical(
                None, "MiddleTV Setup", f"Setup could not be started:\n\n{error}"
            )
            app.quit()

    def show_selector():
        from core.profile_selector import ProfileSelectorScreen

        try:
            selector = ProfileSelectorScreen(
                on_selected=lambda profile_id: show_launcher(),
                startup=True,
                on_manage=lambda: show_profile_manager(selector.manager),
                on_developer_requested=request_dev_mode,
            )
            holder["selector"] = selector
            installer.install_on(selector)
            selector.showFullScreen()
        except (DatabaseError, ProfileManagerError) as error:
            logging.exception("Could not show the profile selector")
            QMessageBox.critical(None, "MiddleTV could not start", str(error))
            app.quit()

    def boot(first_screen, developer=False):
        """Show the TV boot animation, then enter the real OS runtime."""
        startup = StartupScreen(
            first_screen,
            on_developer_requested=None if developer else request_dev_mode,
        )
        holder["startup"] = startup
        installer.install_on(startup)
        startup.showFullScreen()
        startup.run()

    # The live child runs the same startup animation and launcher as the
    # installed OS. Setup is optional and never part of the default boot path.
    if is_dev_runtime():
        boot(lambda: show_launcher(developer=True), developer=True)
    else:
        settings = load_settings()
        first_screen = (
            show_selector
            if settings.get("show_profile_selector_on_startup", False)
            else lambda: show_launcher()
        )
        boot(first_screen)

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
