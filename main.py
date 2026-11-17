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
    app.installEventFilter(nav)
    app._navigation_controller = nav
    keyboard = VirtualKeyboardController(app)
    app.installEventFilter(keyboard)
    app._virtual_keyboard_controller = keyboard
    screensaver = ScreensaverController(app)
    app._screensaver_controller = screensaver
    gamepad = GamepadController(app)
    app._gamepad_controller = gamepad
    app.aboutToQuit.connect(gamepad.close)

    holder = {}

    def show_launcher():
        try:
            launcher = Launcher()
            holder["launcher"] = launcher
            launcher.showFullScreen()
        except (ApplicationRegistryError, DatabaseError, ProfileManagerError) as error:
            logging.exception("Could not construct the MiddleTV home screen")
            QMessageBox.critical(None, "MiddleTV could not start", str(error))
            app.quit()

    startup = StartupScreen(show_launcher)
    holder["startup"] = startup
    startup.showFullScreen()
    startup.run()

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
