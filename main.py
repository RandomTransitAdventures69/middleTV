import sys
from PySide6.QtWidgets import QApplication
from core.config import load_config
from core.launcher import Launcher
from core.navigation import NavigationController
from core.startup import StartupScreen
from core.theme import app_stylesheet
from core.virtual_keyboard import VirtualKeyboardController


def main():
    app = QApplication(sys.argv)
    config = load_config()
    app.setStyleSheet(app_stylesheet(config.get("ui_theme", "modern"), config.get("accent_color")))

    nav = NavigationController()
    app.installEventFilter(nav)
    app._navigation_controller = nav
    keyboard = VirtualKeyboardController(app)
    app.installEventFilter(keyboard)
    app._virtual_keyboard_controller = keyboard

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
