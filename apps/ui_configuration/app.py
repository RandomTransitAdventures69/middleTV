from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
    QVBoxLayout,
)

from apps.base_app import BaseApp
from core.theme import THEMES, app_stylesheet, get_theme
from core.profile_manager import ProfileManagerError
from core.wallpaper import load_wallpaper
from core.ui_customization import (
    DEFAULT_WALLPAPER, CustomizationError, export_customization,
    factory_customization, import_customization, load_customization,
    save_customization, validate_customization,
)


class App(BaseApp):
    """TV companion for importing and applying desktop customizer exports."""

    def __init__(self, profile_manager=None):
        super().__init__("UI Configurator - MiddleTV")
        self.profile_manager = profile_manager
        self.pending = load_customization()
        if self.profile_manager is not None:
            profile_wallpaper = self.profile_manager.active().get("wallpaper")
            if isinstance(profile_wallpaper, str) and profile_wallpaper:
                self.pending = dict(self.pending)
                self.pending["wallpaper"] = profile_wallpaper
        self._build()
        self._load_editor(self.pending)
        self._apply_theme_style(self.pending["theme"], self.pending["accent_color"])
        self.theme_combo.currentIndexChanged.connect(self._preview_editor)
        self.accent_edit.textChanged.connect(self._preview_editor)
        self.wallpaper_edit.textChanged.connect(self._preview_editor)

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 24, 32, 24)
        root.setSpacing(14)
        title = QLabel("UI CONFIGURATOR")
        title.setObjectName("uiConfigTitle")
        intro = QLabel(
            "Choose a system theme, wallpaper, and home screen arrangement. "
            "Save to apply the validated configuration throughout MiddleTV."
        )
        intro.setWordWrap(True)
        intro.setObjectName("uiConfigIntro")
        root.addWidget(title)
        root.addWidget(intro)

        form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(8)
        self.theme_combo = QComboBox()
        self.theme_combo.setMinimumHeight(54)
        for key, meta in THEMES.items():
            self.theme_combo.addItem(meta["name"], key)
        self.accent_edit = QLineEdit()
        self.accent_edit.setPlaceholderText("#3fa9ff")
        self.accent_edit.setMinimumHeight(54)
        wallpaper_row = QHBoxLayout()
        self.wallpaper_edit = QLineEdit()
        self.wallpaper_edit.setMinimumHeight(54)
        self.wallpaper_edit.setPlaceholderText("Bundled default wallpaper")
        choose_wallpaper = QPushButton("Choose…")
        choose_wallpaper.setMinimumSize(136, 54)
        choose_wallpaper.clicked.connect(self.choose_wallpaper)
        default_wallpaper = QPushButton("Default")
        default_wallpaper.setMinimumSize(120, 54)
        default_wallpaper.clicked.connect(self.reset_wallpaper)
        wallpaper_row.addWidget(self.wallpaper_edit, 1)
        wallpaper_row.addWidget(choose_wallpaper)
        wallpaper_row.addWidget(default_wallpaper)
        form.addRow("Theme", self.theme_combo)
        form.addRow("Accent color", self.accent_edit)
        form.addRow("Wallpaper", wallpaper_row)
        root.addLayout(form)

        layout_row = QHBoxLayout()
        self.tile_list = QListWidget()
        self.tile_list.setMinimumHeight(180)
        self.tile_list.currentRowChanged.connect(self._update_tile_buttons)
        layout_row.addWidget(self.tile_list, 1)
        tile_controls = QVBoxLayout()
        self.move_up = self._tile_button("Move up", self.move_tile_up)
        self.move_down = self._tile_button("Move down", self.move_tile_down)
        self.change_size = self._tile_button("Change size", self.cycle_tile_size)
        tile_controls.addWidget(self.move_up)
        tile_controls.addWidget(self.move_down)
        tile_controls.addWidget(self.change_size)
        tile_controls.addStretch(1)
        layout_row.addLayout(tile_controls)
        root.addLayout(layout_row, 1)

        self.status = QLabel("Editing the current MiddleTV configuration.")
        self.status.setObjectName("uiConfigStatus")
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        self.preview = QFrame()
        self.preview.setObjectName("uiConfigPreview")
        preview_layout = QVBoxLayout(self.preview)
        self.preview_title = QLabel("Preview")
        self.preview_title.setObjectName("uiConfigPreviewTitle")
        self.wallpaper_preview = QLabel("Wallpaper preview")
        self.wallpaper_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.wallpaper_preview.setMinimumHeight(160)
        self.tiles_preview = QHBoxLayout()
        preview_layout.addWidget(self.preview_title)
        preview_layout.addWidget(self.wallpaper_preview)
        preview_layout.addLayout(self.tiles_preview)
        root.addWidget(self.preview)

        controls = QHBoxLayout()
        self.control_buttons = {}
        for key, label, callback in (
            ("import", "Import JSON", self.import_json),
            ("export", "Export JSON", self.export_json),
            ("preview", "Preview", self.show_preview),
            ("apply", "Save to MiddleTV", self.apply),
            ("restore", "Restore defaults", self.restore_defaults),
            ("back", "Back", self.close),
        ):
            button = QPushButton(label)
            button.setObjectName(f"uiConfig{key.title()}")
            button.setMinimumHeight(60)
            button.setMinimumWidth(128)
            button.clicked.connect(callback)
            controls.addWidget(button)
            self.control_buttons[key] = button
        root.addLayout(controls)
        self.tile_list.itemChanged.connect(self._preview_editor)

    @staticmethod
    def _tile_button(label, callback):
        button = QPushButton(label)
        button.setMinimumSize(176, 60)
        button.clicked.connect(callback)
        return button

    @staticmethod
    def _module_label(module):
        name = module.split(".")[-2] if "." in module else module
        return name.replace("_", " ").title()

    def _load_editor(self, data):
        self.pending = {
            **data,
            "home_tiles": [dict(tile) for tile in data["home_tiles"]],
        }
        theme_index = self.theme_combo.findData(data["theme"])
        self.theme_combo.setCurrentIndex(max(0, theme_index))
        self.accent_edit.setText(data["accent_color"])
        self.wallpaper_edit.setText(data["wallpaper"])
        self.tile_list.clear()
        for tile in data["home_tiles"]:
            item = QListWidgetItem(
                f"{self._module_label(tile['module'])}  ·  {tile['size'].title()}"
            )
            item.setData(Qt.ItemDataRole.UserRole, tile["module"])
            item.setData(Qt.ItemDataRole.UserRole + 1, tile["size"])
            item.setFlags(
                item.flags()
                | Qt.ItemFlag.ItemIsUserCheckable
                | Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
            )
            item.setCheckState(
                Qt.CheckState.Checked if tile["visible"] else Qt.CheckState.Unchecked
            )
            self.tile_list.addItem(item)
        if self.tile_list.count():
            self.tile_list.setCurrentRow(0)
        self._update_tile_buttons()
        self._render_preview(self.pending)

    def _editor_data(self):
        tiles = []
        for row in range(self.tile_list.count()):
            item = self.tile_list.item(row)
            tiles.append({
                "module": item.data(Qt.ItemDataRole.UserRole),
                "visible": item.checkState() == Qt.CheckState.Checked,
                "size": item.data(Qt.ItemDataRole.UserRole + 1),
            })
        data = {
            "schema_version": self.pending["schema_version"],
            "theme": self.theme_combo.currentData(),
            "wallpaper": self.wallpaper_edit.text().strip(),
            "accent_color": self.accent_edit.text().strip(),
            "home_tiles": tiles,
        }
        return validate_customization(data)

    def _apply_theme_style(self, theme, accent):
        colors = get_theme(theme, accent)
        self.setStyleSheet(
            app_stylesheet(theme, accent)
            + f"""
            QLabel#uiConfigTitle {{ color: {colors['text']}; font-size: 38px; font-weight: 800; }}
            QLabel#uiConfigIntro {{ color: {colors['muted']}; font-size: 18px; }}
            QLabel#uiConfigStatus {{ color: {colors['accent']}; font-size: 17px; font-weight: 700; }}
            QFrame#uiConfigPreview {{ background: {colors['panel']}; border: 1px solid {colors['border']}; border-radius: {colors['radius']}px; }}
            QLabel#uiConfigPreviewTitle {{ color: {colors['text']}; font-size: 24px; font-weight: 800; }}
            """
        )

    def _update_tile_buttons(self, *_):
        row = self.tile_list.currentRow()
        self.move_up.setEnabled(row > 0)
        self.move_down.setEnabled(0 <= row < self.tile_list.count() - 1)
        self.change_size.setEnabled(row >= 0)

    def _move_tile(self, direction):
        row = self.tile_list.currentRow()
        target = row + direction
        if row < 0 or not 0 <= target < self.tile_list.count():
            return
        item = self.tile_list.takeItem(row)
        self.tile_list.insertItem(target, item)
        self.tile_list.setCurrentRow(target)
        self._preview_editor()

    def move_tile_up(self):
        self._move_tile(-1)

    def move_tile_down(self):
        self._move_tile(1)

    def cycle_tile_size(self):
        row = self.tile_list.currentRow()
        if row < 0:
            return
        item = self.tile_list.item(row)
        sizes = ("small", "medium", "large")
        current = item.data(Qt.ItemDataRole.UserRole + 1)
        size = sizes[(sizes.index(current) + 1) % len(sizes)]
        item.setData(Qt.ItemDataRole.UserRole + 1, size)
        item.setText(f"{self._module_label(item.data(Qt.ItemDataRole.UserRole))}  ·  {size.title()}")
        self._preview_editor()

    def choose_wallpaper(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose wallpaper", str(Path.home()),
            "Images (*.png *.jpg *.jpeg *.bmp *.webp *.svg)",
        )
        if path:
            self.wallpaper_edit.setText(path)

    def reset_wallpaper(self):
        self.wallpaper_edit.setText(str(DEFAULT_WALLPAPER))

    def _preview_editor(self, *_):
        try:
            data = self._editor_data()
        except (CustomizationError, AttributeError, TypeError) as error:
            self.status.setText(str(error))
            return
        self._render_preview(data)
        self._apply_theme_style(data["theme"], data["accent_color"])

    def _current_data_or_report(self):
        try:
            return self._editor_data()
        except CustomizationError as error:
            QMessageBox.warning(self, "Invalid UI configuration", str(error))
            return None

    def import_json(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Import MiddleTV UI configuration", str(Path.home()), "JSON files (*.json)",
        )
        if not path:
            return
        try:
            data = import_customization(path)
        except CustomizationError as error:
            self.status.setText("Configuration was not imported; the current edits are unchanged.")
            QMessageBox.warning(self, "Invalid configuration", str(error))
            return
        self._load_editor(data)
        self.status.setText(f"Validated configuration loaded: {Path(path).name}")
        self._apply_theme_style(data["theme"], data["accent_color"])

    def export_json(self):
        data = self._current_data_or_report()
        if data is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export MiddleTV UI configuration", "you eye.json", "JSON files (*.json)",
        )
        if not path:
            return
        try:
            export_customization(path, data)
        except (CustomizationError, OSError) as error:
            QMessageBox.warning(self, "Export configuration", str(error))
            return
        self.status.setText(f"Exported validated configuration to {Path(path).name}.")

    def _render_preview(self, data=None):
        data = data or self.pending
        if data is None:
            return
        while self.tiles_preview.count():
            item = self.tiles_preview.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        theme = data["theme"]
        color = data["accent_color"]
        colors = get_theme(theme, color)
        self.preview.setStyleSheet(
            app_stylesheet(theme, color)
            + f"QLabel#uiConfigPreviewTitle {{ color: {colors['text']}; font-size: 24px; font-weight: 800; }}"
        )
        wallpaper = data["wallpaper"]
        pixmap = load_wallpaper(
            wallpaper,
            target_size=self.wallpaper_preview.size(),
            fallback=DEFAULT_WALLPAPER,
        ) if wallpaper else QPixmap()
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
                f"Wallpaper unavailable: {wallpaper}" if wallpaper else "Bundled default wallpaper"
            )
        visible = [tile for tile in data["home_tiles"] if tile["visible"]]
        for tile in visible[:6]:
            button = QPushButton(self._module_label(tile["module"]))
            button.setMinimumHeight({"small": 54, "medium": 72, "large": 92}[tile["size"]])
            self.tiles_preview.addWidget(button)
        if not visible:
            self.tiles_preview.addWidget(QLabel("All home screen tiles are hidden."))
        self.preview_title.setText(f"Preview · {theme.title()} · {color}")

    def show_preview(self):
        data = self._current_data_or_report()
        if data is None:
            return
        self._render_preview(data)
        order = [tile["module"] for tile in data["home_tiles"]]
        self.status.setText(
            f"Previewing {data['theme'].title()} · {data['accent_color']} · "
            f"{len(order)} home apps, {sum(tile['visible'] for tile in data['home_tiles'])} visible."
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if getattr(self, "pending", None) is not None:
            self._preview_editor()

    def apply(self):
        data = self._current_data_or_report()
        if data is None:
            return
        try:
            save_customization(data)
            if self.profile_manager is not None:
                self.profile_manager.update_profile(
                    self.profile_manager.active_id(),
                    wallpaper=data["wallpaper"],
                )
        except (CustomizationError, OSError, ProfileManagerError) as error:
            QMessageBox.warning(self, "Apply configuration", str(error))
            return
        self.pending = data
        self._apply_theme_style(data["theme"], data["accent_color"])
        self.status.setText("Saved to you eye.json. The home screen and newly opened apps will use it.")

    def restore_defaults(self):
        if QMessageBox.question(
            self,
            "Restore defaults",
            "Restore the bundled wallpaper, Modern theme, and default home screen layout?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        data = factory_customization()
        try:
            save_customization(data)
            if self.profile_manager is not None:
                self.profile_manager.update_profile(
                    self.profile_manager.active_id(),
                    wallpaper=data["wallpaper"],
                )
        except (CustomizationError, OSError, ProfileManagerError) as error:
            QMessageBox.warning(self, "Restore defaults", str(error))
            return
        self._load_editor(data)
        self._apply_theme_style(data["theme"], data["accent_color"])
        self.status.setText("Default configuration restored and saved.")

    def handle_back(self):
        self.close()
        return True

    def handle_gamepad_action(self, action):
        # Returning None lets GamepadNavigation apply its standard fallback.
        return None
