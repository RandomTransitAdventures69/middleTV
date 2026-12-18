import sys
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QProgressBar, QFrame
from core.config import BASE_DIR, load_config, load_settings
from core.dev_activation import ActivationCodeTracker
from core.theme import app_stylesheet


class StartupScreen(QWidget):
    """Boot screen and hidden activation point for the live OS runtime."""

    developer_requested = Signal()

    developer_activation_screen = True

    def __init__(self, on_done, on_developer_requested=None):
        super().__init__()
        self.on_done = on_done
        self.setWindowTitle("MiddleTV")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setProperty("rootSurface", True)
        self.setFocusPolicy(Qt.StrongFocus)
        if on_developer_requested is not None:
            self.developer_requested.connect(on_developer_requested)
        self._activation = ActivationCodeTracker(
            self.developer_requested.emit, parent=self,
        )
        self.steps = []
        self.index = 0
        self.status = QLabel("Initializing MiddleTV.")
        self.status.setObjectName("muted")
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(14)
        self._build_ui()

    def _build_ui(self):
        config = load_config()
        self.setStyleSheet(app_stylesheet(config.get("ui_theme", "modern"), config.get("accent_color")) + """
            QProgressBar { background: rgba(255,255,255,30); border: none; border-radius: 7px; }
            QProgressBar::chunk { background: rgba(90,190,255,230); border-radius: 7px; }
        """)
        root = QVBoxLayout(self)
        root.setContentsMargins(80, 80, 80, 80)
        root.addStretch()
        card = QFrame()
        card.setObjectName("panel")
        card.setMaximumWidth(760)
        inner = QVBoxLayout(card)
        inner.setContentsMargins(36, 34, 36, 34)
        inner.setSpacing(14)
        title = QLabel("middleTV OS")
        title.setStyleSheet("font-size: 42px; font-weight: 700;")
        subtitle = QLabel("Starting your TV experience")
        subtitle.setObjectName("muted")
        subtitle.setStyleSheet("font-size: 20px;")
        inner.addWidget(title)
        inner.addWidget(subtitle)
        inner.addSpacing(10)
        inner.addWidget(self.status)
        inner.addWidget(self.progress)
        root.addWidget(card, alignment=Qt.AlignCenter)
        root.addStretch()

    def showEvent(self, event):
        super().showEvent(event)
        self.setFocus()

    def keyPressEvent(self, event):
        """Alternative hidden activations: Shift or remote code 1234."""
        if self._activation.feed(event):
            return
        super().keyPressEvent(event)

    def run(self):
        settings = load_settings()
        self.steps = [
            ("Checking required files.", lambda: self._check_installation(settings)),
            ("Loading configuration.", lambda: (load_config(), load_settings())),
            ("Loading profiles.", self._load_profiles),
            ("Initializing integrations.", self._check_integrations),
            ("Starting MiddleTV.", lambda: None),
        ]
        self.progress.setRange(0, len(self.steps))
        self.index = 0
        QTimer.singleShot(120, self._next)

    def _next(self):
        if self.index >= len(self.steps):
            self.progress.setValue(len(self.steps))
            try:
                self.on_done()
            finally:
                self.close()
                self.deleteLater()
            return
        message, fn = self.steps[self.index]
        self.status.setText(message)
        try:
            result = fn()
            if isinstance(result, tuple) and len(result) == 2:
                ok, detail = result
                if not ok and detail:
                    self.status.setText(detail)
        except Exception as e:
            self.status.setText(f"{message} ({e})")
        self.index += 1
        self.progress.setValue(self.index)
        QTimer.singleShot(140, self._next)

    def _check_installation(self, settings):
        if not settings.get("startup_check_installation", True):
            return True, None
        if getattr(sys, "frozen", False):
            # Bundled builds carry data files, not the .py sources, so only
            # the packaged data directory is a meaningful presence check.
            required = [BASE_DIR / "config"]
        else:
            required = [BASE_DIR / "main.py", BASE_DIR / "core" / "launcher.py", BASE_DIR / "config"]
        missing = [p.name for p in required if not p.exists()]
        if missing:
            return False, "Installation check found missing files: " + ", ".join(missing)
        return True, None

    def _load_profiles(self):
        from core.profile_manager import ProfileManager
        ProfileManager()

    def _check_integrations(self):
        config = load_config()
        _ = config.get("youtube_api_key", "")
        _ = config.get("spotify_client_id", "")
