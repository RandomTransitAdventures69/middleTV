import sys
from copy import deepcopy
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QColorDialog, QComboBox, QFileDialog, QFrame,
    QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
    QVBoxLayout, QWidget,
)

from apps.base_app import BaseApp
from core.theme import THEMES, app_stylesheet
from core.ui_customization import (
    CustomizationError, default_customization, export_customization,
    factory_customization, import_customization, load_customization,
    save_customization,
)


class App(BaseApp):
    def __init__(self, desktop=False):
        super().__init__("MiddleTV UI Customizer", fullscreen=not desktop)
        self.desktop = desktop
        self.data = load_customization()
        self._build()
        self._load_controls()
        self._preview()

    def _build(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(20)
        controls = QVBoxLayout()
        title = QLabel("UI Customizer")
        title.setStyleSheet("font-size: 34px; font-weight: 700;")
        controls.addWidget(title)
        controls.addWidget(QLabel("Theme"))
        self.theme = QComboBox()
        for key, theme in THEMES.items():
            self.theme.addItem(theme["name"], key)
        controls.addWidget(self.theme)
        controls.addWidget(QLabel("Wallpaper"))
        wallpaper_row = QHBoxLayout()
        self.wallpaper = QLabel()
        self.wallpaper.setObjectName("muted")
        self.wallpaper.setWordWrap(True)
        choose_wallpaper = QPushButton("Choose…")
        choose_wallpaper.clicked.connect(self._choose_wallpaper)
        wallpaper_row.addWidget(self.wallpaper, 1)
        wallpaper_row.addWidget(choose_wallpaper)
        controls.addLayout(wallpaper_row)
        accent_row = QHBoxLayout()
        self.accent_label = QLabel()
        accent = QPushButton("Accent color…")
        accent.clicked.connect(self._choose_accent)
        accent_row.addWidget(self.accent_label, 1)
        accent_row.addWidget(accent)
        controls.addLayout(accent_row)
        controls.addWidget(QLabel("Home screen apps — reorder, hide, or resize"))
        self.tiles = QListWidget()
        self.tiles.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self.tiles.setDefaultDropAction(Qt.DropAction.MoveAction)
        controls.addWidget(self.tiles, 1)
        size_row = QHBoxLayout()
        self.size = QComboBox()
        self.size.addItems(["small", "medium", "large"])
        apply_size = QPushButton("Set selected size")
        apply_size.clicked.connect(self._set_size)
        size_row.addWidget(self.size)
        size_row.addWidget(apply_size)
        controls.addLayout(size_row)
        order_row = QHBoxLayout()
        up = QPushButton("Move up")
        down = QPushButton("Move down")
        up.clicked.connect(lambda: self._move(-1))
        down.clicked.connect(lambda: self._move(1))
        order_row.addWidget(up)
        order_row.addWidget(down)
        controls.addLayout(order_row)

        actions = QHBoxLayout()
        self.export_button = QPushButton("Export JSON")
        self.export_button.clicked.connect(self.export_json)
        self.import_button = QPushButton("Import JSON")
        self.import_button.clicked.connect(self.import_json)
        self.apply_button = QPushButton("Apply")
        self.apply_button.clicked.connect(self.apply)
        self.defaults_button = QPushButton("Restore defaults")
        self.defaults_button.clicked.connect(self.restore_defaults)
        self.back_button = QPushButton("Back" if not self.desktop else "Close")
        self.back_button.clicked.connect(self.close)
        for button in (self.export_button, self.import_button, self.apply_button, self.defaults_button, self.back_button):
            button.setMinimumHeight(48)
            actions.addWidget(button)
        controls.addLayout(actions)
        root.addLayout(controls, 3)

        preview_frame = QFrame()
        preview_frame.setObjectName("panel")
        preview_layout = QVBoxLayout(preview_frame)
        preview_title = QLabel("Live preview")
        preview_title.setStyleSheet("font-size: 26px; font-weight: 700;")
        preview_layout.addWidget(preview_title)
        self.preview = QWidget()
        self.preview.setMinimumWidth(420)
        self.preview_grid = QVBoxLayout(self.preview)
        preview_layout.addWidget(self.preview, 1)
        root.addWidget(preview_frame, 2)

        self.theme.currentIndexChanged.connect(self._preview)
        self.tiles.itemChanged.connect(self._preview)
        self.tiles.model().rowsMoved.connect(self._preview)
        self.tiles.currentItemChanged.connect(self._preview)
        if self.desktop:
            self.setMinimumSize(1180, 760)

    def _load_controls(self):
        index = self.theme.findData(self.data["theme"])
        self.theme.setCurrentIndex(max(0, index))
        self.wallpaper.setText(self.data["wallpaper"] or "No wallpaper selected")
        self.accent_label.setText(self.data["accent_color"])
        self.tiles.clear()
        for tile in self.data["home_tiles"]:
            item = QListWidgetItem(tile["module"].rsplit(".", 1)[0].split(".")[-1].replace("_", " ").title())
            item.setData(Qt.ItemDataRole.UserRole, tile["module"])
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsDragEnabled | Qt.ItemFlag.ItemIsDropEnabled)
            item.setCheckState(Qt.CheckState.Checked if tile["visible"] else Qt.CheckState.Unchecked)
            item.setData(Qt.ItemDataRole.UserRole + 1, tile["size"])
            item.setToolTip(f"{tile['module']} · {tile['size']}")
            self.tiles.addItem(item)

    def _collect(self):
        tiles = []
        for index in range(self.tiles.count()):
            item = self.tiles.item(index)
            tiles.append({
                "module": item.data(Qt.ItemDataRole.UserRole),
                "visible": item.checkState() == Qt.CheckState.Checked,
                "size": item.data(Qt.ItemDataRole.UserRole + 1) or "medium",
            })
        return {
            "schema_version": 1,
            "theme": self.theme.currentData(),
            "wallpaper": self.data.get("wallpaper", ""),
            "accent_color": self.data.get("accent_color", "#3fa9ff"),
            "home_tiles": tiles,
        }

    def _preview(self, *_):
        if not hasattr(self, "preview_grid"):
            return
        while self.preview_grid.count():
            item = self.preview_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        theme = self.theme.currentData() if hasattr(self, "theme") else self.data["theme"]
        accent = self.data.get("accent_color", "#3fa9ff")
        preview_theme = app_stylesheet(theme, accent)
        self.preview.setStyleSheet(preview_theme)
        for index in range(self.tiles.count()):
            item = self.tiles.item(index)
            if item.checkState() != Qt.CheckState.Checked:
                continue
            button = QPushButton(item.text())
            size = item.data(Qt.ItemDataRole.UserRole + 1) or "medium"
            button.setMinimumHeight({"small": 56, "medium": 84, "large": 112}[size])
            self.preview_grid.addWidget(button)
        self.preview_grid.addStretch(1)

    def _choose_wallpaper(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select wallpaper", str(Path.home()))
        if path:
            self.data["wallpaper"] = path
            self.wallpaper.setText(path)

    def _choose_accent(self):
        color = QColorDialog.getColor(QColor(self.data["accent_color"]), self, "Accent color")
        if color.isValid():
            self.data["accent_color"] = color.name()
            self.accent_label.setText(color.name())
            self._preview()

    def _set_size(self):
        item = self.tiles.currentItem()
        if item:
            item.setData(Qt.ItemDataRole.UserRole + 1, self.size.currentText())
            item.setToolTip(f"{item.data(Qt.ItemDataRole.UserRole)} · {self.size.currentText()}")
            self._preview()

    def _move(self, offset):
        row = self.tiles.currentRow()
        target = row + offset
        if 0 <= row < self.tiles.count() and 0 <= target < self.tiles.count():
            item = self.tiles.takeItem(row)
            self.tiles.insertItem(target, item)
            self.tiles.setCurrentRow(target)

    def export_json(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export configuration", "middletv-ui.json", "JSON files (*.json)")
        if not path:
            return
        try:
            export_customization(path, self._collect())
        except (OSError, CustomizationError) as error:
            QMessageBox.warning(self, "Export configuration", str(error))
            return
        QMessageBox.information(self, "Export configuration", "Validated MiddleTV configuration exported.")

    def import_json(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import configuration", str(Path.home()), "JSON files (*.json)")
        if not path:
            return
        try:
            imported = import_customization(path)
        except CustomizationError as error:
            QMessageBox.warning(self, "Import configuration", str(error))
            return
        self.data = imported
        self._load_controls()
        self._preview()

    def apply(self):
        try:
            self.data = save_customization(self._collect())
        except CustomizationError as error:
            QMessageBox.warning(self, "Apply configuration", str(error))
            return
        self._preview()
        QMessageBox.information(self, "UI Customizer", "Configuration saved. It will take effect when returning to the home screen.")

    def restore_defaults(self):
        if QMessageBox.question(
            self, "Restore defaults", "Restore the default Modern theme and show all home screen apps?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        self.data = factory_customization()
        self._load_controls()
        self._preview()
        self.apply()

    def handle_back(self):
        self.close()
        return True


def main():
    app = QApplication(sys.argv)
    window = App(desktop=True)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
