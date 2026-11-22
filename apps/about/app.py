from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout
from apps.base_app import BaseApp


class App(BaseApp):
    def __init__(self):
        super().__init__("About - MiddleTV")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(80, 64, 80, 64)
        layout.setSpacing(18)
        layout.addStretch()
        title = QLabel("middleTV OS")
        title.setStyleSheet("font-size: 52px; font-weight: 700;")
        title.setAlignment(Qt.AlignCenter)
        version = QLabel("Version 1.0")
        version.setObjectName("muted")
        version.setAlignment(Qt.AlignCenter)
        desc = QLabel(
            "A fullscreen television experience for apps, media, games and everyday tools.\n"
            "Navigate with arrow keys, your remote, or a controller."
        )
        desc.setAlignment(Qt.AlignCenter)
        desc.setWordWrap(True)
        desc.setStyleSheet("font-size: 22px;")
        back = QPushButton("Back to Home")
        back.setFixedWidth(280)
        back.setMinimumHeight(52)
        back.clicked.connect(self.close)
        for w in (title, version, desc):
            layout.addWidget(w)
        layout.addSpacing(18)
        layout.addWidget(back, alignment=Qt.AlignCenter)
        layout.addStretch()
