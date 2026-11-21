import sys
import logging

from PySide6.QtWidgets import QApplication, QMessageBox
from core.app_manager import ApplicationRegistryError
from core.config import load_config
from core.database import Database, DatabaseError
from core.launcher import Launcher
from core.navigation import NavigationController
from core.profile_manager import ProfileManagerError
from core.startup import StartupScreen
from core.theme import app_stylesheet
from core.virtual_keyboard import VirtualKeyboardController
from core.ui_scale import UIScaleController
from core.screensaver import ScreensaverController
from core.gamepad import GamepadController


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
    app.aboutToQuit.connect(gamepad.close)

    # PySide6 6.11 on macOS segfaults when a Python event filter is installed
    # on QApplication while WebEngine posts events for its internal QObjects.
    # Attach the same filters to each window instead.
    from core.event_filters import WindowEventFilterInstaller
    installer = WindowEventFilterInstaller([nav, keyboard, scale, screensaver], app)
    app._event_filter_installer = installer

    holder = {}

    def show_launcher():
        try:
            launcher = Launcher()
            holder["launcher"] = launcher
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
            logging.exception("Could not open profile management")
            QMessageBox.critical(None, "Profiles", str(error))

    def show_selector():
        from core.profile_selector import ProfileSelectorScreen

        try:
            selector = ProfileSelectorScreen(
                on_selected=lambda profile_id: show_launcher(),
                startup=True,
                on_manage=lambda: show_profile_manager(selector.manager),
            )
            holder["selector"] = selector
            installer.install_on(selector)
            selector.showFullScreen()
        except (DatabaseError, ProfileManagerError) as error:
            logging.exception("Could not show the profile selector")
            QMessageBox.critical(None, "MiddleTV could not start", str(error))
            app.quit()

    # The selector is a startup component, not a registered app: the launcher
    # is only constructed after a profile has been chosen.
    startup = StartupScreen(show_selector)
    holder["startup"] = startup
    installer.install_on(startup)
    startup.showFullScreen()
    startup.run()

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
