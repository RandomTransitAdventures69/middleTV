from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QComboBox
from apps.base_app import BaseApp
from core.config import load_config
from core.profile_manager import ProfileManagerError
from core.wallpaper import load_wallpaper, resolve_wallpaper, wallpaper_fallback
from core.theme import THEMES
from core.ui_customization import update_customization


class Appearance(BaseApp):
    def __init__(self, wallpaper_callback=None, profile_manager=None):
        super().__init__("Appearance - MiddleTV")
        self.wallpaper_callback = wallpaper_callback
        self.profile_manager = profile_manager
        self.root = Path(__file__).resolve().parent.parent.parent
        self.config_file = self.root / "config" / "config.json"
        self.selected_wallpaper = ""
        self._build()
        self.load_current()

    def _build(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(56, 44, 56, 44)
        layout.setSpacing(18)
        title = QLabel("Appearance")
        title.setStyleSheet("font-size: 42px; font-weight: 700;")
        desc = QLabel("Choose the UI theme and wallpaper used across MiddleTV.")
        desc.setObjectName("muted")
        desc.setWordWrap(True)

        theme_row = QHBoxLayout()
        theme_label = QLabel("UI Theme")
        self.theme_combo = QComboBox()
        self.theme_combo.setMinimumHeight(52)
        for key, meta in THEMES.items():
            self.theme_combo.addItem(meta["name"], key)
        theme_row.addWidget(theme_label)
        theme_row.addWidget(self.theme_combo, 1)

        self.preview = QLabel("No wallpaper selected")
        self.preview.setObjectName("panel")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumSize(680, 320)

        choose = QPushButton("Choose wallpaper")
        choose.clicked.connect(self.choose_wallpaper)
        clear = QPushButton("Clear wallpaper")
        clear.clicked.connect(self.clear_wallpaper)
        apply_btn = QPushButton("Apply")
        apply_btn.clicked.connect(self.apply_changes)
        back = QPushButton("Back")
        back.clicked.connect(self.close)
        buttons = QHBoxLayout()
        buttons.setSpacing(12)
        buttons.addWidget(choose)
        buttons.addWidget(clear)
        buttons.addWidget(apply_btn)
        buttons.addStretch()
        buttons.addWidget(back)

        layout.addWidget(title)
        layout.addWidget(desc)
        layout.addLayout(theme_row)
        layout.addWidget(self.preview, stretch=1)
        layout.addLayout(buttons)

    def load_current(self):
        config = load_config()
        active = self.profile_manager.active() if self.profile_manager else {}
        self.selected_wallpaper = resolve_wallpaper(profile=active, config=config)
        if self.selected_wallpaper == wallpaper_fallback(config.get("ui_theme", "modern")):
            self.selected_wallpaper = config.get("wallpaper") or ""
        idx = self.theme_combo.findData(config.get("ui_theme", "modern"))
        if idx >= 0:
            self.theme_combo.setCurrentIndex(idx)
        if self.selected_wallpaper:
            self.show_preview(self.selected_wallpaper)

    def choose_wallpaper(self):
        file, _ = QFileDialog.getOpenFileName(self, "Choose Wallpaper", str(Path.home()), "Images (*.png *.jpg *.jpeg *.bmp *.webp *.svg)")
        if file:
            self.selected_wallpaper = file
            self.show_preview(file)

    def show_preview(self, file):
        theme = load_config().get("ui_theme", "modern")
        pixmap = load_wallpaper(file, target_size=self.preview.size(), fallback=wallpaper_fallback(theme))
        if pixmap.isNull():
            self.preview.setText("Unable to load wallpaper")
            self.preview.setPixmap(QPixmap())
            return
        self.preview.setPixmap(pixmap.scaled(self.preview.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def clear_wallpaper(self):
        self.selected_wallpaper = ""
        self.preview.setPixmap(QPixmap())
        self.preview.setText("No wallpaper selected")

    def resizeEvent(self, event):
        if self.selected_wallpaper:
            self.show_preview(self.selected_wallpaper)
        super().resizeEvent(event)

    def apply_changes(self):
        update_customization(
            theme=self.theme_combo.currentData() or "modern",
            wallpaper=self.selected_wallpaper,
        )
        if self.profile_manager is not None:
            try:
                self.profile_manager.update_profile(
                    self.profile_manager.active_id(),
                    wallpaper=self.selected_wallpaper,
                )
            except ProfileManagerError as error:
                from PySide6.QtWidgets import QMessageBox
                QMessageBox.warning(self, "Profile wallpaper", f"Could not save the profile wallpaper:\n{error}")
        self.apply_theme()
        from core.ui_scale import refresh_ui_scale
        refresh_ui_scale()
        if self.wallpaper_callback:
            self.wallpaper_callback(self.selected_wallpaper)
