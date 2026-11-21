"""System-wide scaling of Qt styles, layout spacing, and control dimensions."""

import re
import weakref

from PySide6.QtCore import QEvent, QObject, QSize
from PySide6.QtWidgets import QApplication, QWidget

from core.config import load_config, load_settings


_SCALE_PROPERTIES = re.compile(
    r"(?P<property>font-size|border-radius|padding(?:-[a-z]+)?|margin(?:-[a-z]+)?)"
    r"(?P<separator>\s*:\s*)(?P<value>-?\d+(?:\.\d+)?)px"
)


def ui_scale_factor(settings=None):
    value = (settings or load_settings()).get("ui_scale", "100%")
    try:
        factor = float(str(value).rstrip("%")) / 100
    except (TypeError, ValueError):
        return 1.0
    return min(1.5, max(0.75, factor))


def scale_stylesheet(stylesheet, factor):
    def replace(match):
        value = float(match.group("value")) * factor
        value = int(value) if value.is_integer() else round(value, 2)
        return f"{match.group('property')}{match.group('separator')}{value:g}px"

    return _SCALE_PROPERTIES.sub(replace, stylesheet)


class UIScaleController(QObject):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.factor = 1.0
        self._states = weakref.WeakKeyDictionary()
        self._applying = False
        # Filters are attached to individual windows by WindowEventFilterInstaller;
        # installing on QApplication crashes with WebEngine on macOS/PySide6 6.11.
        self.refresh()

    def refresh(self):
        self.factor = ui_scale_factor()
        from core.theme import app_stylesheet

        config = load_config()
        self.app.setStyleSheet(
            scale_stylesheet(
                app_stylesheet(config.get("ui_theme", "modern"), config.get("accent_color")),
                self.factor,
            )
        )
        self._apply_tree()

    def eventFilter(self, obj, event):
        if not self._applying and event.type() == QEvent.Type.Show and isinstance(obj, QWidget):
            self._apply_tree(obj)
        return False

    def _apply_tree(self, root=None):
        if self._applying:
            return
        self._applying = True
        try:
            for widget in [root] if root is not None else self.app.topLevelWidgets():
                if widget is not None:
                    self._apply_widget(widget)
        finally:
            self._applying = False

    def _apply_widget(self, widget):
        state = self._states.setdefault(widget, {})
        current_style = widget.styleSheet()
        if "base_style" not in state or current_style != state.get("scaled_style"):
            state["base_style"] = current_style
        scaled_style = scale_stylesheet(state["base_style"], self.factor)
        if current_style != scaled_style:
            state["scaled_style"] = scaled_style
            widget.setStyleSheet(scaled_style)

        minimum = widget.minimumSize()
        maximum = widget.maximumSize()
        if "base_minimum" not in state or minimum != state.get("scaled_minimum"):
            state["base_minimum"] = QSize(minimum)
        if "base_maximum" not in state or maximum != state.get("scaled_maximum"):
            state["base_maximum"] = QSize(maximum)
        base_minimum = state["base_minimum"]
        base_maximum = state["base_maximum"]
        scaled_minimum = QSize(
            round(base_minimum.width() * self.factor) if base_minimum.width() else 0,
            round(base_minimum.height() * self.factor) if base_minimum.height() else 0,
        )
        scaled_maximum = QSize(
            round(base_maximum.width() * self.factor) if base_maximum.width() < 16777215 else 16777215,
            round(base_maximum.height() * self.factor) if base_maximum.height() < 16777215 else 16777215,
        )
        if scaled_minimum != minimum or scaled_maximum != maximum:
            widget.setMinimumSize(scaled_minimum)
            widget.setMaximumSize(scaled_maximum)
        state["scaled_minimum"] = scaled_minimum
        state["scaled_maximum"] = scaled_maximum

        layout = QWidget.layout(widget)
        if layout is not None:
            self._apply_layout(layout)
        for child in widget.children():
            if isinstance(child, QWidget):
                self._apply_widget(child)

    def _apply_layout(self, layout):
        state = self._states.setdefault(layout, {})
        margins = layout.contentsMargins()
        current_margins = (margins.left(), margins.top(), margins.right(), margins.bottom())
        if "base_margins" not in state or current_margins != state.get("scaled_margins"):
            state["base_margins"] = current_margins
        scaled_margins = tuple(round(value * self.factor) for value in state["base_margins"])
        if current_margins != scaled_margins:
            layout.setContentsMargins(*scaled_margins)
        state["scaled_margins"] = scaled_margins

        spacing = layout.spacing()
        if spacing >= 0:
            if "base_spacing" not in state or spacing != state.get("scaled_spacing"):
                state["base_spacing"] = spacing
            scaled_spacing = round(state["base_spacing"] * self.factor)
            if spacing != scaled_spacing:
                layout.setSpacing(scaled_spacing)
            state["scaled_spacing"] = scaled_spacing
        for index in range(layout.count()):
            child_layout = layout.itemAt(index).layout()
            if child_layout is not None:
                self._apply_layout(child_layout)


def refresh_ui_scale():
    app = QApplication.instance()
    controller = getattr(app, "_ui_scale_controller", None) if app else None
    if controller is not None:
        controller.refresh()
