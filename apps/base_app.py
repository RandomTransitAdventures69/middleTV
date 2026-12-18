from PySide6.QtWidgets import QWidget
from PySide6.QtCore import Qt
from core.config import load_config
from core.theme import app_stylesheet


class BaseApp(QWidget):
    is_middletv_root = True

    def __init__(self, title="MiddleTV App", fullscreen=True):
        super().__init__()
        self.setWindowTitle(title)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setProperty("rootSurface", True)
        self.apply_theme()
        self.fullscreen = fullscreen

    def apply_theme(self):
        config = load_config()
        self.setStyleSheet(app_stylesheet(config.get("ui_theme", "modern"), config.get("accent_color")))

    def handle_back(self):
        # Apps override for internal navigation stacks. Default: close to home.
        self.close()
        return True

    def handle_backspace(self):
        """Key-specific Back hook.

        Return None to use the shared text-entry rule, True when the key was
        handled, or False to leave it to the focused text field.
        """
        return None

    def handle_gamepad_action(self, action):
        """Contextual X/Y/bumper/trigger hook.

        Apps may override this; False lets the shared controller navigation
        apply its standard key fallback.
        """
        return False
