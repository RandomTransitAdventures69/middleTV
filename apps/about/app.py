from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QVBoxLayout
from apps.base_app import BaseApp
from core.tv_ui import BACKGROUND, FOCUS, TEXT, tv_button


class App(BaseApp):
    def __init__(self):
        super().__init__("About - MiddleTV")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(80, 64, 80, 64)
        layout.setSpacing(18)
        layout.addStretch()
        title = QLabel("MIDDLETV OS")
        title.setObjectName("aboutTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        version = QLabel("Version 1.0")
        version.setObjectName("aboutVersion")
        version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        desc = QLabel(
            "A fullscreen television experience for apps, media, games and everyday tools.\n"
            "Navigate with arrow keys, your remote, or a controller."
        )
        desc.setObjectName("aboutDescription")
        desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        desc.setWordWrap(True)
        back = tv_button("Back to Home", "aboutBack")
        back.setFixedWidth(320)
        back.setMinimumHeight(64)
        back.clicked.connect(self.close)
        for w in (title, version, desc):
            layout.addWidget(w)
        layout.addSpacing(24)
        layout.addWidget(back, alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addStretch()
        self.setStyleSheet(
            f"""
            QWidget {{ background: {BACKGROUND}; }}
            QLabel#aboutTitle {{
                color: {TEXT}; font-size: 64px; font-weight: 800;
                letter-spacing: 6px;
            }}
            QLabel#aboutVersion {{ color: {FOCUS}; font-size: 22px; font-weight: 700; }}
            QLabel#aboutDescription {{ color: #9AA5B4; font-size: 24px; }}
            QPushButton#aboutBack {{
                background: #003D7C; color: white; border-radius: 32px;
                font-size: 20px; font-weight: 800;
            }}
            QPushButton#aboutBack:focus {{ border: 3px solid {FOCUS}; }}
            """
        )

    def handle_gamepad_action(self, action):
        # Returning None lets GamepadNavigation apply its standard fallback.
        return None
