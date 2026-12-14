"""TV-first presentation for the Weather app.

The coordinator in ``apps/weather/app.py`` owns geocoding, Open-Meteo requests
and location storage. This module only renders the response as large,
remote-friendly cards and panels.
"""

from dataclasses import dataclass

from PySide6.QtCore import Property, QPropertyAnimation, Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QScrollArea, QSizePolicy,
    QVBoxLayout, QWidget,
)

from core.tv_ui import (
    ACCENT, ACCENT_LIGHT, BACKGROUND, FOCUS, MUTED, PANEL, PANEL_SOFT, TEXT,
    tv_button,
)


@dataclass
class ForecastDay:
    """One day of API-supplied forecast data."""

    day: str = ""
    condition: str = "Unknown"
    low: str = "N/A"
    high: str = "N/A"
    rain: str = "N/A"
    glyph: str = "◌"


def forecast_glyph(code):
    """Choose a small visual glyph for an Open-Meteo weather code."""
    try:
        value = int(code)
    except (TypeError, ValueError):
        return "◌"
    if value in (0, 1):
        return "☀"
    if value in (2, 3):
        return "☁"
    if value in (45, 48):
        return "≋"
    if 51 <= value <= 67 or 80 <= value <= 82:
        return "☂"
    if 71 <= value <= 77 or 85 <= value <= 86:
        return "❄"
    if 95 <= value <= 99:
        return "⚡"
    return "◌"


class ForecastCard(QFrame):
    """Large focusable card for a single forecast day."""

    activated = Signal(object)
    navigation = Signal(object)

    def __init__(self, item, parent=None):
        super().__init__(parent)
        self.item = item
        self.setObjectName("weatherForecastCard")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setFixedWidth(224)
        self._glow = 0.0
        self._animation = QPropertyAnimation(self, b"glow", self)
        self._animation.setDuration(140)

        self.day_label = QLabel(item.day or "Unknown")
        self.day_label.setObjectName("weatherForecastDay")
        self.day_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.glyph_label = QLabel(item.glyph)
        self.glyph_label.setObjectName("weatherForecastGlyph")
        self.glyph_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.glyph_label.setFixedHeight(92)

        self.condition_label = QLabel(item.condition or "Unknown")
        self.condition_label.setObjectName("weatherForecastCondition")
        self.condition_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.condition_label.setWordWrap(True)
        self.condition_label.setMinimumHeight(56)

        self.temps_label = QLabel(f"{item.low}  /  {item.high}")
        self.temps_label.setObjectName("weatherForecastTemps")
        self.temps_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.rain_label = QLabel(f"{item.rain} rain")
        self.rain_label.setObjectName("weatherForecastRain")
        self.rain_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 18, 14, 20)
        layout.setSpacing(8)
        layout.addWidget(self.day_label)
        layout.addWidget(self.glyph_label)
        layout.addWidget(self.condition_label)
        layout.addWidget(self.temps_label)
        layout.addWidget(self.rain_label)
        self._apply_style()

    def _get_glow(self):
        return self._glow

    def _set_glow(self, value):
        self._glow = float(value)
        self._apply_style()

    glow = Property(float, _get_glow, _set_glow)

    def _apply_style(self):
        alpha = int(42 + 210 * max(0.0, min(1.0, self._glow)))
        focused = self._glow > 0.5
        background = "#172437" if focused else PANEL_SOFT
        border = f"rgba(110,193,255,{alpha})" if focused else "rgba(255,255,255,34)"
        self.setStyleSheet(
            f"""
            QFrame#weatherForecastCard {{
                background: {background};
                border: 3px solid {border};
                border-radius: 20px;
            }}
            QLabel#weatherForecastDay {{
                color: {FOCUS}; font-size: 16px; font-weight: 800;
                letter-spacing: 2px;
            }}
            QLabel#weatherForecastGlyph {{
                color: {TEXT}; font-size: 58px; font-weight: 700;
            }}
            QLabel#weatherForecastCondition {{
                color: {TEXT}; font-size: 17px; font-weight: 700;
            }}
            QLabel#weatherForecastTemps {{
                color: {TEXT}; font-size: 23px; font-weight: 800;
            }}
            QLabel#weatherForecastRain {{
                color: {MUTED}; font-size: 15px; font-weight: 600;
            }}
            """
        )

    def _animate_glow(self, value):
        self._animation.stop()
        self._animation.setStartValue(self._glow)
        self._animation.setEndValue(value)
        self._animation.start()

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self._animate_glow(1.0)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self._animate_glow(0.0)

    def mousePressEvent(self, event):
        self.setFocus()
        self.activated.emit(self.item)
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.activated.emit(self.item)
            event.accept()
            return
        if event.key() in (
            Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down,
        ):
            self.navigation.emit(event.key())
            event.accept()
            return
        super().keyPressEvent(event)


class ForecastShelf(QFrame):
    """Horizontal row of forecast cards with spatial navigation."""

    activated = Signal(object)
    navigation = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("weatherForecastShelf")
        self.cards = []
        self.message = QLabel("Waiting for forecast data…")
        self.message.setObjectName("weatherShelfMessage")
        self.message.setWordWrap(True)

        heading = QHBoxLayout()
        heading.setContentsMargins(0, 0, 0, 0)
        title = QLabel("7-DAY FORECAST")
        title.setObjectName("weatherShelfTitle")
        heading.addWidget(title)
        heading.addSpacing(16)
        heading.addWidget(self.message, 1)

        self.viewport = QWidget()
        self.viewport.setObjectName("weatherForecastViewport")
        self.row = QHBoxLayout(self.viewport)
        self.row.setContentsMargins(2, 2, 2, 12)
        self.row.setSpacing(18)
        self.empty_label = QLabel("No forecast available.")
        self.empty_label.setObjectName("weatherForecastEmpty")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.row.addWidget(self.empty_label)
        self.row.addStretch()

        self.scroll = QScrollArea()
        self.scroll.setObjectName("weatherForecastScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.viewport)
        self.scroll.setFixedHeight(350)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addLayout(heading)
        layout.addWidget(self.scroll)
        self.setStyleSheet(
            f"""
            QFrame#weatherForecastShelf {{ background: transparent; }}
            QLabel#weatherShelfTitle {{
                color: {TEXT}; font-size: 22px; font-weight: 800;
                letter-spacing: 2px;
            }}
            QLabel#weatherShelfMessage {{
                color: {MUTED}; font-size: 15px;
            }}
            QLabel#weatherForecastEmpty {{
                color: {MUTED}; font-size: 22px; padding: 90px 24px;
            }}
            """
        )

    def set_days(self, days):
        for card in self.cards:
            self.row.removeWidget(card)
            card.deleteLater()
        self.cards = []
        self.empty_label.hide()
        for item in days or []:
            card = ForecastCard(item)
            card.activated.connect(self.activated.emit)
            card.navigation.connect(self.navigation.emit)
            self.row.insertWidget(self.row.count() - 1, card)
            self.cards.append(card)
        if not self.cards:
            self.empty_label.show()

    def clear(self, message="Waiting for a forecast…"):
        self.message.setText(message)
        self.set_days([])

    def set_error(self, message):
        self.message.setText("Forecast unavailable")
        self.empty_label.setText(message)
        self.set_days([])

    def focus_card(self, index):
        if not self.cards:
            return None
        index = max(0, min(index, len(self.cards) - 1))
        card = self.cards[index]
        card.setFocus()
        self.scroll.ensureWidgetVisible(card, 40, 0)
        return card

    def focus_first(self):
        return self.focus_card(0)

    def index_of_focused(self):
        focus = self.window().focusWidget() if self.window() else None
        for index, card in enumerate(self.cards):
            if card is focus or card.isAncestorOf(focus):
                return index
        return 0

    def move(self, key):
        """Move focus across the row; return True when a card was focused."""
        if not self.cards:
            return False
        index = self.index_of_focused()
        if key == Qt.Key.Key_Right:
            index = (index + 1) % len(self.cards)
        elif key == Qt.Key.Key_Left:
            index = (index - 1) % len(self.cards)
        self.focus_card(index)
        return True


class WeatherView(QWidget):
    """Full-screen TV layout for current conditions and the forecast shelf."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("weatherView")

        title = QLabel("WEATHER")
        title.setObjectName("weatherTitle")
        self.status = QLabel("Ready")
        self.status.setObjectName("weatherStatus")
        self.status.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.addWidget(title)
        header.addStretch()
        header.addWidget(self.status)

        self.city_input = QLineEdit()
        self.city_input.setObjectName("weatherCityInput")
        self.city_input.setPlaceholderText("City name")
        self.city_input.setMinimumHeight(64)
        self.city_input.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        save_button = tv_button("Set location", "weatherSetLocation")
        self.refresh_button = tv_button("Refresh", "weatherRefresh")
        search_row = QHBoxLayout()
        search_row.setContentsMargins(0, 0, 0, 0)
        search_row.setSpacing(16)
        search_row.addWidget(self.city_input, 1)
        search_row.addWidget(save_button)
        search_row.addWidget(self.refresh_button)
        self.save_button = save_button

        self.message = QLabel("")
        self.message.setObjectName("weatherMessage")
        self.message.setWordWrap(True)

        current = QFrame()
        current.setObjectName("weatherCurrentPanel")
        self.location_label = QLabel("No location selected")
        self.location_label.setObjectName("weatherLocation")
        self.glyph_label = QLabel("◌")
        self.glyph_label.setObjectName("weatherCurrentGlyph")
        self.glyph_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.temperature = QLabel("--")
        self.temperature.setObjectName("weatherTemperature")
        self.temperature.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.condition = QLabel("Weather data has not been loaded.")
        self.condition.setObjectName("weatherCondition")
        self.condition.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.condition.setWordWrap(True)
        self.details = QLabel("")
        self.details.setObjectName("weatherDetails")
        self.details.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.details.setWordWrap(True)

        reading = QHBoxLayout()
        reading.setContentsMargins(0, 0, 0, 0)
        reading.setSpacing(18)
        reading.addStretch()
        reading.addWidget(self.glyph_label)
        reading.addWidget(self.temperature)
        reading.addStretch()

        current_layout = QVBoxLayout(current)
        current_layout.setContentsMargins(28, 26, 28, 26)
        current_layout.setSpacing(12)
        current_layout.addWidget(self.location_label)
        current_layout.addStretch()
        current_layout.addLayout(reading)
        current_layout.addWidget(self.condition)
        current_layout.addWidget(self.details)
        current_layout.addStretch()

        self.forecast = ForecastShelf()

        content = QHBoxLayout()
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(24)
        content.addWidget(current, 2)
        content.addWidget(self.forecast, 3)

        root = QVBoxLayout(self)
        root.setContentsMargins(48, 34, 48, 40)
        root.setSpacing(18)
        root.addLayout(header)
        root.addLayout(search_row)
        root.addWidget(self.message)
        root.addLayout(content, 1)
        self._apply_style()

    def _apply_style(self):
        self.setStyleSheet(
            f"""
            QWidget#weatherView {{ background: {BACKGROUND}; }}
            QLabel#weatherTitle {{
                color: {TEXT}; font-size: 36px; font-weight: 800;
                letter-spacing: 4px;
            }}
            QLabel#weatherStatus {{
                color: {MUTED}; font-size: 17px; font-weight: 700;
            }}
            QLabel#weatherMessage {{
                color: {MUTED}; font-size: 17px; padding: 0 2px;
            }}
            QLineEdit#weatherCityInput {{
                background: {PANEL}; color: {TEXT};
                border: 2px solid rgba(255,255,255,34); border-radius: 18px;
                padding: 0 20px; font-size: 22px;
            }}
            QLineEdit#weatherCityInput:focus {{
                border: 3px solid {FOCUS}; background: #172437;
            }}
            QPushButton#weatherSetLocation, QPushButton#weatherRefresh {{
                background: {ACCENT}; color: white; border-radius: 30px;
                padding: 0 30px; font-size: 19px; font-weight: 700;
            }}
            QPushButton#weatherSetLocation:focus, QPushButton#weatherRefresh:focus {{
                background: {ACCENT_LIGHT}; border: 3px solid {FOCUS};
            }}
            QFrame#weatherCurrentPanel {{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
                    stop:0 #0A1A2E, stop:0.6 {PANEL}, stop:1 {BACKGROUND});
                border: 1px solid rgba(110,193,255,44); border-radius: 24px;
            }}
            QLabel#weatherLocation {{
                color: {FOCUS}; font-size: 18px; font-weight: 800;
                letter-spacing: 2px;
            }}
            QLabel#weatherCurrentGlyph {{
                color: {TEXT}; font-size: 90px; font-weight: 700;
            }}
            QLabel#weatherTemperature {{
                color: {TEXT}; font-size: 84px; font-weight: 800;
            }}
            QLabel#weatherCondition {{
                color: {TEXT}; font-size: 25px; font-weight: 700;
            }}
            QLabel#weatherDetails {{
                color: {MUTED}; font-size: 17px;
            }}
            """
        )

    def set_current_glyph(self, code):
        self.glyph_label.setText(forecast_glyph(code))
