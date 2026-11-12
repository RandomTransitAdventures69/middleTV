import sys
from PySide6.QtWidgets import QApplication
from core.config import load_config
from core.launcher import Launcher
from core.navigation import NavigationController
from core.startup import StartupScreen
from core.theme import app_stylesheet
from core.virtual_keyboard import VirtualKeyboardController
from core.ui_scale import UIScaleController
from core.screensaver import ScreensaverController
from core.gamepad import GamepadController


def main():
    app = QApplication(sys.argv)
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

    holder = {}

    def show_launcher():
        launcher = Launcher()
        holder["launcher"] = launcher
        launcher.showFullScreen()

    startup = StartupScreen(show_launcher)
    holder["startup"] = startup
    startup.showFullScreen()
    startup.run()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
