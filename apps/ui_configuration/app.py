from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFileDialog, QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton,
    QVBoxLayout,
)

from apps.base_app import BaseApp
from core.theme import app_stylesheet
from core.ui_customization import (
    CustomizationError, factory_customization, import_customization,
    save_customization,
)


class App(BaseApp):
    """TV companion for importing and applying desktop customizer exports."""

    def __init__(self):
        super().__init__("UI Configuration - MiddleTV")
        self.pending = None
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 24, 32, 24)
        root.setSpacing(14)
        title = QLabel("UI Configuration")
        title.setStyleSheet("font-size: 36px; font-weight: 700;")
        intro = QLabel(
            "Import a configuration exported by the separate middleTV desktop customizer. "
            "Review it before applying it to this installation."
        )
        intro.setWordWrap(True)
        intro.setObjectName("muted")
        root.addWidget(title)
        root.addWidget(intro)
        self.status = QLabel("No configuration imported.")
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        self.preview = QFrame()
        self.preview.setObjectName("panel")
        preview_layout = QVBoxLayout(self.preview)
        self.preview_title = QLabel("Preview")
        self.preview_title.setStyleSheet("font-size: 26px; font-weight: 700;")
        self.wallpaper_preview = QLabel("Wallpaper preview")
        self.wallpaper_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.wallpaper_preview.setMinimumHeight(110)
        self.tiles_preview = QHBoxLayout()
        preview_layout.addWidget(self.preview_title)
        preview_layout.addWidget(self.wallpaper_preview)
        preview_layout.addLayout(self.tiles_preview)
        root.addWidget(self.preview, 1)

        controls = QHBoxLayout()
        for label, callback in (
            ("Import JSON", self.import_json),
            ("Preview", self.show_preview),
            ("Apply", self.apply),
            ("Restore defaults", self.restore_defaults),
            ("Back", self.close),
        ):
            button = QPushButton(label)
            button.setMinimumHeight(54)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.clicked.connect(callback)
            controls.addWidget(button)
        root.addLayout(controls)

    def import_json(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Import MiddleTV UI configuration", str(Path.home()), "JSON files (*.json)",
        )
        if not path:
            return
        try:
            self.pending = import_customization(path)
        except CustomizationError as error:
            self.pending = None
            self.status.setText("Configuration was not imported.")
            self._render_preview()
            QMessageBox.warning(self, "Invalid configuration", str(error))
            return
        self.status.setText(f"Validated configuration loaded: {Path(path).name}")
        self._render_preview()

    def _render_preview(self):
        while self.tiles_preview.count():
            item = self.tiles_preview.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if self.pending is None:
            return
        theme = self.pending["theme"]
        color = self.pending["accent_color"]
        self.preview.setStyleSheet(app_stylesheet(theme, color))
        wallpaper = self.pending["wallpaper"]
        pixmap = QPixmap(wallpaper) if wallpaper else QPixmap()
        if not pixmap.isNull():
            self.wallpaper_preview.setText("")
            self.wallpaper_preview.setPixmap(
                pixmap.scaled(
                    self.wallpaper_preview.size(),
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        else:
            self.wallpaper_preview.setPixmap(QPixmap())
            self.wallpaper_preview.setText(
                f"Wallpaper: {wallpaper}" if wallpaper else "No wallpaper selected"
            )
        visible = [tile for tile in self.pending["home_tiles"] if tile["visible"]]
        for tile in visible[:6]:
            label = tile["module"].split(".")[-2].replace("_", " ").title()
            button = QPushButton(label)
            button.setMinimumHeight({"small": 54, "medium": 72, "large": 92}[tile["size"]])
            self.tiles_preview.addWidget(button)
        if not visible:
            self.tiles_preview.addWidget(QLabel("All home screen tiles are hidden."))
        self.preview_title.setText(f"Preview · {theme.title()} · {color}")

    def show_preview(self):
        if self.pending is None:
            QMessageBox.information(self, "Preview", "Import a configuration first.")
            return
        self._render_preview()
        order = [tile["module"].split(".")[-2] for tile in self.pending["home_tiles"]]
        self.status.setText(
            f"Previewing {self.pending['theme'].title()} · {self.pending['accent_color']} · "
            f"{len(order)} home tiles, {sum(tile['visible'] for tile in self.pending['home_tiles'])} visible."
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if getattr(self, "pending", None) is not None:
            self._render_preview()

    def apply(self):
        if self.pending is None:
            QMessageBox.information(self, "Apply configuration", "Import a valid configuration first.")
            return
        try:
            save_customization(self.pending)
        except (CustomizationError, OSError) as error:
            QMessageBox.warning(self, "Apply configuration", str(error))
            return
        self.status.setText("Configuration applied. It takes effect when you return to the home screen.")
        QMessageBox.information(self, "UI Configuration", "Configuration applied.")

    def restore_defaults(self):
        if QMessageBox.question(
            self,
            "Restore defaults",
            "Restore this installation's default theme, wallpaper, and home screen tiles?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        self.pending = factory_customization()
        try:
            save_customization(self.pending)
        except (CustomizationError, OSError) as error:
            QMessageBox.warning(self, "Restore defaults", str(error))
            return
        self.status.setText("Default configuration restored.")
        self._render_preview()

    def handle_back(self):
        self.close()
        return True
