"""TV-first presentation and native radar plot for the Flight Tracker app.

The coordinator in ``apps/flight_tracker/app.py`` owns location storage, ADS-B
requests, filtering and aircraft normalization. This module renders only
provider-reported aircraft positions and does not invent routes or data.
"""

from dataclasses import dataclass
import math

from PySide6.QtCore import QPointF, Property, QPropertyAnimation, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF, QRadialGradient
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from core.theme import qcolor
from core.tv_ui import (
    ACCENT, ACCENT_LIGHT, BACKGROUND, FOCUS, MUTED, PANEL, PANEL_SOFT, TEXT,
    tv_button,
)


def _high_contrast(value):
    color = qcolor(value)
    color.setAlpha(255)
    return color.name()


def _contrast_text(value):
    color = qcolor(value)
    luminance = (
        0.2126 * color.redF()
        + 0.7152 * color.greenF()
        + 0.0722 * color.blueF()
    )
    return "#07111C" if luminance > 0.48 else "#FFFFFF"


@dataclass
class FlightEntry:
    """Display-ready view of one aircraft returned by the data source."""

    aircraft: dict
    callsign: str
    icao: str
    aircraft_type: str = ""
    registration: str = ""
    squawk: str = ""
    vertical_rate: int | None = None
    state: str = "Airborne"
    altitude: str = "Altitude unavailable"
    speed: str = "Speed unavailable"
    track: str = "Track unavailable"
    freshness: str = "Freshness unavailable"
    position: str = ""
    subtitle: str = ""

    @property
    def type_label(self):
        return self.aircraft_type or self.icao

    def detail_lines(self):
        """The same detail text the pre-TV summary panel displayed."""
        lines = [
            f"{self.callsign} · {self.icao}",
            f"Status: {self.state}",
            f"Position: {self.position}",
            f"Altitude: {self.altitude}",
            f"Speed: {self.speed}",
            f"Track: {self.track}",
            f"Freshness: {self.freshness}",
        ]
        if self.aircraft_type:
            lines.append(f"Aircraft: {self.aircraft_type}")
        if self.registration:
            lines.append(f"Registration: {self.registration}")
        if self.squawk:
            lines.append(f"Squawk: {self.squawk}")
        if self.vertical_rate is not None:
            lines.append(f"Vertical rate: {self.vertical_rate:+,} ft/min")
        return lines


class FlightCard(QFrame):
    """Large focusable card for one aircraft report."""

    activated = Signal(object)
    navigation = Signal(object)

    def __init__(self, entry, parent=None):
        super().__init__(parent)
        self.entry = entry
        self.setObjectName("flightCard")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setFixedWidth(320)
        self.setMinimumHeight(232)
        self._glow = 0.0
        self._animation = QPropertyAnimation(self, b"glow", self)
        self._animation.setDuration(140)

        self.glyph = QLabel("✈")
        self.glyph.setObjectName("flightCardGlyph")
        self.glyph.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.glyph.setFixedHeight(58)

        self.title = QLabel(entry.callsign)
        self.title.setObjectName("flightCardTitle")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title.setWordWrap(True)

        self.code = QLabel(f"{entry.icao} · {entry.type_label}")
        self.code.setObjectName("flightCardCode")
        self.code.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.code.setWordWrap(True)

        self.state = QLabel(entry.state)
        self.state.setObjectName("flightCardState")
        self.state.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.altitude = QLabel(entry.altitude)
        self.altitude.setObjectName("flightCardMetric")
        self.altitude.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.speed = QLabel(entry.speed)
        self.speed.setObjectName("flightCardMetric")
        self.speed.setAlignment(Qt.AlignmentFlag.AlignCenter)
        metrics = QHBoxLayout()
        metrics.setContentsMargins(0, 0, 0, 0)
        metrics.setSpacing(10)
        metrics.addWidget(self.altitude, 1)
        metrics.addWidget(self.speed, 1)

        self.track = QLabel(f"Track {entry.track}")
        self.track.setObjectName("flightCardTrack")
        self.track.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._freshness_color = (
            "#FFC66D" if entry.freshness.startswith("Stale")
            else _high_contrast(MUTED)
        )
        self.freshness = QLabel(entry.freshness)
        self.freshness.setObjectName("flightCardFreshness")
        self.freshness.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.freshness.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(6)
        layout.addWidget(self.glyph)
        layout.addWidget(self.title)
        layout.addWidget(self.code)
        layout.addWidget(self.state)
        layout.addSpacing(4)
        layout.addLayout(metrics)
        layout.addWidget(self.track)
        layout.addWidget(self.freshness)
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
        background = "#15334A" if focused else _high_contrast(PANEL_SOFT)
        border = f"rgba(110,193,255,{alpha})" if focused else "rgba(255,255,255,78)"
        muted_color = _high_contrast(MUTED)
        focus_color = _high_contrast(FOCUS)
        badge_background = _high_contrast(ACCENT_LIGHT)
        self.setStyleSheet(
            f"""
            QFrame#flightCard {{
                background: {background};
                border: 3px solid {border};
                border-radius: 20px;
            }}
            QLabel#flightCardGlyph {{ color: {focus_color}; font-size: 44px; font-weight: 800; }}
            QLabel#flightCardTitle {{ color: {TEXT}; font-size: 25px; font-weight: 800; }}
            QLabel#flightCardCode {{ color: {muted_color}; font-size: 17px; font-weight: 700; }}
            QLabel#flightCardState {{
                color: {_contrast_text(badge_background)}; background: {badge_background};
                border: 1px solid {focus_color};
                border-radius: 12px; font-size: 15px; font-weight: 800; padding: 4px 0;
            }}
            QLabel#flightCardMetric {{ color: {TEXT}; font-size: 16px; font-weight: 700; }}
            QLabel#flightCardTrack {{ color: {muted_color}; font-size: 16px; font-weight: 700; }}
            QLabel#flightCardFreshness {{
                color: {self._freshness_color}; font-size: 14px; font-weight: 700;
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
        self.activated.emit(self.entry)
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.activated.emit(self.entry)
            event.accept()
            return
        if event.key() in (
            Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down,
        ):
            # QScrollArea consumes arrows before the app sees them. Route the
            # intent to the page so focus actually moves between cards.
            self.navigation.emit(event.key())
            event.accept()
            return
        super().keyPressEvent(event)

    def sizeHint(self):
        return self.minimumSizeHint()


class FlightGrid(QFrame):
    """Scrollable grid of flight cards with spatial remote navigation."""

    activated = Signal(object)
    navigation = Signal(object)

    COLUMNS = 3
    MIN_CARD_WIDTH = 260
    MAX_CARD_WIDTH = 320
    GRID_SPACING = 18

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("flightShelf")
        self.cards = []
        self.columns = self.COLUMNS
        self.card_width = self.MAX_CARD_WIDTH
        self._selected_icao = None

        heading = QHBoxLayout()
        heading.setContentsMargins(0, 0, 0, 0)
        title = QLabel("NEARBY AIRCRAFT")
        title.setObjectName("flightShelfTitle")
        self.message = QLabel("Arrows to browse · Enter for details")
        self.message.setObjectName("flightShelfMessage")
        heading.addWidget(title)
        heading.addSpacing(16)
        heading.addWidget(self.message, 1)

        self.viewport = QWidget()
        self.viewport.setObjectName("flightShelfViewport")
        self.grid = QGridLayout(self.viewport)
        self.grid.setContentsMargins(4, 4, 4, 16)
        self.grid.setSpacing(self.GRID_SPACING)
        self.empty_label = QLabel("No aircraft are currently reported in this area.")
        self.empty_label.setObjectName("flightShelfEmpty")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("flightShelfScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.viewport)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addLayout(heading)
        layout.addWidget(self.scroll, 1)
        muted_color = _high_contrast(MUTED)
        self.setStyleSheet(
            f"""
            QFrame#flightShelf {{ background: transparent; }}
            QLabel#flightShelfTitle {{
                color: {TEXT}; font-size: 22px; font-weight: 800; letter-spacing: 2px;
            }}
            QLabel#flightShelfMessage {{ color: {muted_color}; font-size: 17px; }}
            QLabel#flightShelfEmpty {{ color: {muted_color}; font-size: 24px; padding: 90px 24px; }}
            """
        )
        self.set_entries([], "No aircraft are currently reported in this area.")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_grid_metrics()

    def _update_grid_metrics(self):
        available = self.scroll.viewport().width() - 8
        if available <= 0:
            return
        columns = max(
            1,
            min(
                self.COLUMNS,
                (available + self.GRID_SPACING)
                // (self.MIN_CARD_WIDTH + self.GRID_SPACING),
            ),
        )
        card_width = max(
            self.MIN_CARD_WIDTH,
            min(
                self.MAX_CARD_WIDTH,
                (available - self.GRID_SPACING * (columns - 1)) // columns,
            ),
        )
        if columns == self.columns and card_width == self.card_width:
            return
        self.columns = columns
        self.card_width = card_width
        for card in self.cards:
            card.setFixedWidth(card_width)
        self._layout_cards()

    def _layout_cards(self):
        for index, card in enumerate(self.cards):
            self.grid.removeWidget(card)
            self.grid.addWidget(card, *divmod(index, self.columns))
        for row in range(self.grid.rowCount()):
            self.grid.setRowStretch(row, 0)
        if self.cards:
            last_row = (len(self.cards) - 1) // self.columns
            self.grid.setRowStretch(last_row + 1, 1)

    def set_entries(self, entries, empty_message=None):
        for card in self.cards:
            self.grid.removeWidget(card)
            card.hide()
            card.deleteLater()
        self.cards = []
        self.grid.removeWidget(self.empty_label)
        self.empty_label.hide()
        for row in range(self.grid.rowCount()):
            self.grid.setRowStretch(row, 0)

        if empty_message:
            self.empty_label.setText(empty_message)
        for index, entry in enumerate(entries):
            card = FlightCard(entry)
            card.setFixedWidth(self.card_width)
            card.activated.connect(self.activated.emit)
            card.navigation.connect(self.navigation.emit)
            row, column = divmod(index, self.columns)
            self.grid.addWidget(card, row, column)
            self.cards.append(card)
        if self.cards:
            self.grid.setRowStretch((len(self.cards) - 1) // self.columns + 1, 1)
        else:
            self.grid.addWidget(self.empty_label, 0, 0, 1, self.columns)
            self.grid.setRowStretch(0, 1)
            self.empty_label.show()

    def clear(self, message="Waiting for live aircraft…"):
        self.message.setText(message)
        self.set_entries([])

    def set_error(self, message):
        self.message.setText("Flight data unavailable")
        self.set_entries([], message)

    def restore_selection(self, icao):
        """Remember the selected aircraft without stealing remote focus."""
        self._selected_icao = icao

    def focus_card(self, index, scroll=True):
        if not self.cards:
            return None
        index = max(0, min(index, len(self.cards) - 1))
        card = self.cards[index]
        card.setFocus()
        if scroll:
            self.scroll.ensureWidgetVisible(card, 40, 40)
        return card

    def focus_first(self):
        return self.focus_card(0)

    def index_of_focused(self):
        focus = QApplication.focusWidget()
        for index, card in enumerate(self.cards):
            if card is focus or card.isAncestorOf(focus):
                return index
        return 0

    def move(self, key):
        """Move focus inside the grid; return False at an exit boundary."""
        if not self.cards:
            return False
        index = self.index_of_focused()
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            step = -1 if key == Qt.Key.Key_Left else 1
            target = max(0, min(index + step, len(self.cards) - 1))
        elif key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            step = -self.columns if key == Qt.Key.Key_Up else self.columns
            target = max(0, min(index + step, len(self.cards) - 1))
            if target == index:
                return False
        else:
            return False
        self.focus_card(target)
        return True


class FlightDetailPane(QFrame):
    """Always-visible summary beside the flight grid."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("flightDetailPane")
        heading = QLabel("FLIGHT DETAILS")
        heading.setObjectName("flightDetailHeading")
        self.callsign = QLabel("No flight selected")
        self.callsign.setObjectName("flightDetailCallsign")
        self.callsign.setWordWrap(True)
        self.code = QLabel("")
        self.code.setObjectName("flightDetailCode")
        self.code.setWordWrap(True)
        self.details = QLabel("Select an aircraft to see its reported data.")
        self.details.setObjectName("flightDetailBody")
        self.details.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(10)
        layout.addWidget(heading)
        layout.addWidget(self.callsign)
        layout.addWidget(self.code)
        layout.addWidget(self.details, 1)
        self.setStyleSheet(
            f"""
            QFrame#flightDetailPane {{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
                    stop:0 #0A1A2E, stop:0.6 {_high_contrast(PANEL)}, stop:1 {_high_contrast(BACKGROUND)});
                border: 2px solid {_high_contrast(FOCUS)}; border-radius: 24px;
            }}
            QLabel#flightDetailHeading {{
                color: {_high_contrast(FOCUS)}; font-size: 18px; font-weight: 800; letter-spacing: 2px;
            }}
            QLabel#flightDetailCallsign {{ color: {TEXT}; font-size: 32px; font-weight: 800; }}
            QLabel#flightDetailCode {{ color: {_high_contrast(MUTED)}; font-size: 18px; font-weight: 700; }}
            QLabel#flightDetailBody {{ color: {TEXT}; font-size: 20px; line-height: 150%; }}
            """
        )

    def set_entry(self, entry):
        if entry is None:
            self.callsign.setText("No flight selected")
            self.code.clear()
            self.details.setText("Select an aircraft to see its reported data.")
            return
        self.callsign.setText(entry.callsign)
        self.code.setText(f"{entry.icao} · {entry.type_label}")
        self.details.setText("\n".join(entry.detail_lines()))


class FlightBrowsePage(QWidget):
    """Main remote-first page: controls, flight cards and a detail pane."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("flightBrowsePage")

        title = QLabel("FLIGHT TRACKER")
        title.setObjectName("flightTitle")
        self.location_label = QLabel("Loading saved location…")
        self.location_label.setObjectName("flightLocation")
        self.status = QLabel("Ready")
        self.status.setObjectName("flightStatus")
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.addWidget(title)
        header.addSpacing(20)
        header.addWidget(self.location_label, 1)
        header.addWidget(self.status)

        self.search = QLineEdit()
        self.search.setObjectName("flightSearch")
        self.search.setPlaceholderText("Filter callsign, registration, aircraft type, or ICAO")
        self.search.setMinimumHeight(64)
        self.search.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.radius = QComboBox()
        self.radius.setObjectName("flightRadius")
        self.radius.setMinimumHeight(64)
        self.radius.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.refresh_button = tv_button("Refresh", "flightRefresh")
        self.location_button = tv_button("Location", "flightLocationButton")
        controls = QHBoxLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(16)
        controls.addWidget(self.search, 1)
        controls.addWidget(QLabel("Radius"))
        controls.addWidget(self.radius)
        controls.addWidget(self.refresh_button)
        controls.addWidget(self.location_button)
        self.controls = [self.search, self.radius, self.refresh_button, self.location_button]

        self.message = QLabel("")
        self.message.setObjectName("flightMessage")
        self.message.setWordWrap(True)

        self.shelf = FlightGrid()
        self.detail_pane = FlightDetailPane()
        content = QHBoxLayout()
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(24)
        content.addWidget(self.shelf, 3)
        content.addWidget(self.detail_pane, 2)

        self.count_label = QLabel("Live data from ADS-B.lol; coverage varies by region.")
        self.count_label.setObjectName("flightCount")
        hint = QLabel("Arrows / D-pad: move  ·  Enter: details  ·  Esc / Back: return")
        hint.setObjectName("flightHint")
        footer = QHBoxLayout()
        footer.setContentsMargins(0, 0, 0, 0)
        footer.addWidget(self.count_label, 1)
        footer.addWidget(hint)

        root = QVBoxLayout(self)
        root.setContentsMargins(42, 28, 42, 30)
        root.setSpacing(16)
        root.addLayout(header)
        root.addLayout(controls)
        root.addWidget(self.message)
        root.addLayout(content, 1)
        root.addLayout(footer)
        self._apply_style()

    def _apply_style(self):
        muted_color = _high_contrast(MUTED)
        focus_color = _high_contrast(FOCUS)
        self.setStyleSheet(
            f"""
            QWidget#flightBrowsePage {{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
                    stop:0 {_high_contrast(PANEL)}, stop:0.55 {_high_contrast(BACKGROUND)}, stop:1 #0B1421);
            }}
            QLabel#flightTitle {{
                color: {TEXT}; font-size: 34px; font-weight: 800; letter-spacing: 3px;
            }}
            QLabel#flightLocation {{
                color: {_contrast_text(ACCENT_LIGHT)}; background: {_high_contrast(ACCENT_LIGHT)};
                border: 2px solid {focus_color}; border-radius: 14px;
                padding: 9px 16px; font-size: 18px; font-weight: 800;
            }}
            QLabel#flightStatus {{
                color: {TEXT}; background: {_high_contrast(PANEL_SOFT)};
                border: 1px solid rgba(255,255,255,105); border-radius: 14px;
                padding: 9px 16px; font-size: 16px; font-weight: 800;
            }}
            QLabel#flightMessage {{ color: {muted_color}; font-size: 18px; }}
            QLabel#flightCount, QLabel#flightHint {{ color: {muted_color}; font-size: 16px; }}
            QLineEdit#flightSearch {{
                background: {_high_contrast(PANEL)}; color: {TEXT}; border-radius: 18px;
                border: 2px solid rgba(255,255,255,145); padding: 0 20px; font-size: 20px;
            }}
            QLineEdit#flightSearch:focus {{
                background: #15334A; border: 3px solid {focus_color};
            }}
            QComboBox#flightRadius {{
                background: {_high_contrast(PANEL)}; color: {TEXT}; border-radius: 18px;
                border: 2px solid rgba(255,255,255,145); padding: 0 18px;
                font-size: 19px; font-weight: 700; min-width: 150px;
            }}
            QComboBox#flightRadius:focus {{
                background: #15334A; border: 3px solid {focus_color};
            }}
            QPushButton#flightRefresh, QPushButton#flightLocationButton {{
                background: {_high_contrast(ACCENT)}; color: {_contrast_text(ACCENT)}; border-radius: 30px;
                padding: 0 30px; font-size: 19px; font-weight: 700;
            }}
            QPushButton#flightRefresh:focus, QPushButton#flightLocationButton:focus {{
                background: {_high_contrast(ACCENT_LIGHT)}; border: 3px solid {focus_color};
            }}
            """
        )

    def move_focus(self, key):
        focus = QApplication.focusWidget()
        if focus in self.controls:
            if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
                index = self.controls.index(focus)
                step = -1 if key == Qt.Key.Key_Left else 1
                self.controls[(index + step) % len(self.controls)].setFocus()
                return True
            if key == Qt.Key.Key_Down:
                return self.shelf.focus_first() is not None
            return False
        if any(card is focus or card.isAncestorOf(focus) for card in self.shelf.cards):
            if key == Qt.Key.Key_Up and self.shelf.index_of_focused() == 0:
                self.search.setFocus()
                return True
            return self.shelf.move(key)
        if key == Qt.Key.Key_Down:
            return self.shelf.focus_first() is not None
        if key == Qt.Key.Key_Right:
            self.search.setFocus()
            return True
        return False

    def focus_first(self):
        if self.shelf.cards:
            return self.shelf.focus_first()
        self.search.setFocus()
        return self.search


class FlightDetailPage(QWidget):
    """Full detail page opened with Enter on a flight card."""

    back = Signal()
    show_map = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("flightDetailPage")
        self.entry = None

        back_button = tv_button("‹ Back", "flightDetailBack", self.back.emit)
        self.map_button = tv_button("Show on map", "flightDetailMap")
        self.map_button.clicked.connect(self._emit_show_map)
        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.addWidget(back_button)
        actions.addWidget(self.map_button)
        actions.addStretch()

        self.callsign = QLabel("No flight selected")
        self.callsign.setObjectName("flightDetailPageCallsign")
        self.code = QLabel("")
        self.code.setObjectName("flightDetailPageCode")
        self.details = QLabel("")
        self.details.setObjectName("flightDetailPageBody")
        self.details.setWordWrap(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(48, 34, 48, 40)
        root.setSpacing(18)
        root.addLayout(actions)
        root.addWidget(self.callsign)
        root.addWidget(self.code)
        root.addWidget(self.details, 1)
        self.setStyleSheet(
            f"""
            QWidget#flightDetailPage {{ background: {BACKGROUND}; }}
            QLabel#flightDetailPageCallsign {{ color: {TEXT}; font-size: 52px; font-weight: 800; }}
            QLabel#flightDetailPageCode {{ color: {_high_contrast(FOCUS)}; font-size: 26px; font-weight: 800; }}
            QLabel#flightDetailPageBody {{ color: {TEXT}; font-size: 24px; line-height: 160%; }}
            QPushButton#flightDetailBack, QPushButton#flightDetailMap {{
                background: {ACCENT}; color: white; border-radius: 28px;
                padding: 0 28px; font-size: 19px; font-weight: 700;
            }}
            QPushButton#flightDetailBack:focus, QPushButton#flightDetailMap:focus {{
                background: {ACCENT_LIGHT}; border: 3px solid {_high_contrast(FOCUS)};
            }}
            """
        )
        self.back_button = back_button

    def _emit_show_map(self):
        if self.entry is not None:
            self.show_map.emit(self.entry)

    def set_entry(self, entry):
        self.entry = entry
        if entry is None:
            self.callsign.setText("No flight selected")
            self.code.clear()
            self.details.clear()
            return
        self.callsign.setText(entry.callsign)
        self.code.setText(f"{entry.icao} · {entry.type_label}")
        self.details.setText("\n".join(entry.detail_lines()))

    def focus_order(self):
        return [self.map_button, self.back_button]

    def focus_first(self):
        return self.focus_order()[0]

    def move_focus(self, key):
        widgets = self.focus_order()
        focus = QApplication.focusWidget()
        index = widgets.index(focus) if focus in widgets else 0
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Up):
            index = (index - 1) % len(widgets)
        elif key in (Qt.Key.Key_Right, Qt.Key.Key_Down):
            index = (index + 1) % len(widgets)
        widgets[index].setFocus()
        return True


class FlightMapCanvas(QWidget):
    """Native local-range plot of provider-reported aircraft positions."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.location = None
        self.aircraft = []
        self.radius_nm = 50
        self.zoom_factor = 1.0
        self.selected_icao = None
        self.empty_message = "Set a location to plot reported aircraft positions."
        self.setMinimumSize(480, 360)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Aircraft position map")

    def set_map_data(self, location, aircraft, radius_nm, selected_icao=None):
        self.location = dict(location) if location else None
        self.aircraft = list(aircraft)
        self.radius_nm = max(1, float(radius_nm or 1))
        self.selected_icao = selected_icao
        self.update()

    def set_empty_message(self, message):
        self.location = None
        self.aircraft = []
        self.empty_message = str(message)
        self.update()

    def project_position(self, latitude, longitude):
        """Return azimuthal-equidistant east/north nautical miles from center."""
        if self.location is None:
            return None
        center_latitude = math.radians(self.location["latitude"])
        center_longitude = math.radians(self.location["longitude"])
        latitude = math.radians(latitude)
        longitude = math.radians(longitude)
        delta_longitude = longitude - center_longitude
        cos_distance = (
            math.sin(center_latitude) * math.sin(latitude)
            + math.cos(center_latitude) * math.cos(latitude)
            * math.cos(delta_longitude)
        )
        angular_distance = math.acos(max(-1.0, min(1.0, cos_distance)))
        factor = (
            1.0 if angular_distance < 1e-12
            else angular_distance / math.sin(angular_distance)
        )
        earth_radius_nm = 3440.065
        east_nm = (
            earth_radius_nm * factor * math.cos(latitude)
            * math.sin(delta_longitude)
        )
        north_nm = earth_radius_nm * factor * (
            math.cos(center_latitude) * math.sin(latitude)
            - math.sin(center_latitude) * math.cos(latitude)
            * math.cos(delta_longitude)
        )
        return east_nm, north_nm

    def zoom_in(self):
        self.zoom_factor = min(4.0, self.zoom_factor * 1.5)
        self.update()

    def zoom_out(self):
        self.zoom_factor = max(1.0, self.zoom_factor / 1.5)
        self.update()

    def recenter(self):
        self.zoom_factor = 1.0
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        background = QRadialGradient(
            self.rect().center(), max(self.width(), self.height()) * 0.8,
            self.rect().center(),
        )
        background.setColorAt(0, qcolor(_high_contrast(PANEL)))
        background.setColorAt(1, qcolor(_high_contrast(BACKGROUND)))
        painter.fillRect(self.rect(), background)
        if self.location is None:
            painter.setPen(qcolor(_high_contrast(MUTED)))
            painter.drawText(
                self.rect().adjusted(32, 32, -32, -32),
                Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                self.empty_message,
            )
            return

        margin = 52
        view_radius = self.radius_nm / self.zoom_factor
        scale = min(
            max(1, self.width() - 2 * margin) / (2 * view_radius),
            max(1, self.height() - 2 * margin) / (2 * view_radius),
        )
        center_x = self.width() / 2
        center_y = self.height() / 2
        painter.setPen(qcolor(_high_contrast(MUTED)))
        painter.drawText(
            20, 28,
            f"Coverage {self.radius_nm:g} NM · View ±{view_radius:g} NM · Zoom {self.zoom_factor:.1f}×",
        )
        for index, fraction in enumerate((1 / 3, 2 / 3, 1), start=1):
            radius = view_radius * fraction * scale
            ring = qcolor(_high_contrast(ACCENT_LIGHT))
            ring.setAlpha(205 if index < 3 else 255)
            painter.setPen(QPen(ring, 2 if index < 3 else 3, Qt.PenStyle.SolidLine))
            painter.drawEllipse(
                int(center_x - radius), int(center_y - radius),
                int(radius * 2), int(radius * 2),
            )
            painter.setPen(qcolor(_high_contrast(MUTED)))
            painter.drawText(
                int(center_x + 7), int(center_y - radius + 16),
                f"{view_radius * fraction:g} NM",
            )
        axis = qcolor(_high_contrast(ACCENT_LIGHT))
        axis.setAlpha(190)
        painter.setPen(QPen(axis, 1, Qt.PenStyle.SolidLine))
        painter.drawLine(int(center_x - view_radius * scale), int(center_y),
                         int(center_x + view_radius * scale), int(center_y))
        painter.drawLine(int(center_x), int(center_y - view_radius * scale),
                         int(center_x), int(center_y + view_radius * scale))

        painter.setPen(qcolor(_high_contrast(MUTED)))
        for label, x, y in (
            ("N", center_x, center_y - view_radius * scale - 12),
            ("E", center_x + view_radius * scale + 12, center_y),
            ("S", center_x, center_y + view_radius * scale + 24),
            ("W", center_x - view_radius * scale - 24, center_y),
        ):
            painter.drawText(int(x - 7), int(y + 5), label)

        painter.setBrush(qcolor(_high_contrast(FOCUS)))
        painter.setPen(QPen(qcolor(TEXT), 2))
        painter.drawEllipse(int(center_x - 7), int(center_y - 7), 14, 14)
        painter.setPen(qcolor(TEXT))
        painter.drawText(int(center_x + 12), int(center_y - 10), "Search center")

        for aircraft in self.aircraft:
            position = self.project_position(
                aircraft["latitude"], aircraft["longitude"],
            )
            if position is None:
                continue
            east_nm, north_nm = position
            x = center_x + east_nm * scale
            y = center_y - north_nm * scale
            if not (margin <= x <= self.width() - margin and
                    margin <= y <= self.height() - margin):
                continue
            stale = aircraft.get("seen_age") is not None and aircraft["seen_age"] > 120
            marker_color = QColor("#F6AD55") if stale else qcolor(ACCENT)
            painter.setBrush(marker_color)
            painter.setPen(QPen(qcolor(TEXT), 2))
            if aircraft["track"] is None:
                painter.drawEllipse(int(x - 6), int(y - 6), 12, 12)
            else:
                angle = math.radians(aircraft["track"])
                tip = QPointF(x + math.sin(angle) * 11, y - math.cos(angle) * 11)
                rear_x = x - math.sin(angle) * 7
                rear_y = y + math.cos(angle) * 7
                left = QPointF(
                    rear_x + math.cos(angle) * 6,
                    rear_y + math.sin(angle) * 6,
                )
                right = QPointF(
                    rear_x - math.cos(angle) * 6,
                    rear_y - math.sin(angle) * 6,
                )
                painter.drawPolygon(QPolygonF([
                    tip, left, QPointF(x, y), right,
                ]))
            if aircraft["icao"] == self.selected_icao:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(qcolor(_high_contrast(FOCUS)), 3))
                painter.drawEllipse(int(x - 12), int(y - 12), 24, 24)
            label = aircraft["callsign"]
            if stale:
                label += f" · stale {aircraft['seen_age']}s"
            label_rect = painter.fontMetrics().boundingRect(label).adjusted(-6, -3, 6, 3)
            label_rect.moveTo(int(x + 12), int(y - label_rect.height() / 2))
            panel = qcolor(PANEL)
            panel.setAlpha(225)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(panel)
            painter.drawRoundedRect(label_rect, 5, 5)
            painter.setPen(qcolor(TEXT))
            painter.drawText(label_rect, Qt.AlignmentFlag.AlignCenter, label)


class FlightMapPage(QWidget):
    """Dedicated native map page with remote-friendly view controls."""

    back = Signal()
    zoom_in = Signal()
    zoom_out = Signal()
    recenter = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("flightMapPage")
        title = QLabel("RADAR PLOT")
        title.setObjectName("flightMapTitle")
        hint = QLabel("Native view · positions and freshness come from ADS-B reports.")
        hint.setObjectName("flightMapHint")
        self.zoom_in_button = tv_button("+ Zoom", "flightMapZoomIn", self.zoom_in.emit)
        self.zoom_out_button = tv_button("− Zoom", "flightMapZoomOut", self.zoom_out.emit)
        self.recenter_button = tv_button("Reset view", "flightMapRecenter", self.recenter.emit)
        self.back_button = tv_button("‹ Back", "flightMapBack", self.back.emit)
        for button in (
            self.zoom_in_button, self.zoom_out_button,
            self.recenter_button, self.back_button,
        ):
            button.setMinimumHeight(64)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.addWidget(title)
        header.addSpacing(16)
        header.addWidget(hint, 1)

        controls = QHBoxLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(12)
        controls.addStretch()
        for button in (
            self.zoom_out_button, self.zoom_in_button,
            self.recenter_button, self.back_button,
        ):
            controls.addWidget(button)

        self.map_holder = QFrame()
        self.map_holder.setObjectName("flightMapHolder")
        holder_layout = QVBoxLayout(self.map_holder)
        holder_layout.setContentsMargins(0, 0, 0, 0)

        root = QVBoxLayout(self)
        root.setContentsMargins(42, 28, 42, 30)
        root.setSpacing(16)
        root.addLayout(header)
        root.addLayout(controls)
        root.addWidget(self.map_holder, 1)
        legend = QLabel(
            "● Search center    ▲ Reported aircraft    Amber marker = report older than 120 seconds"
        )
        legend.setObjectName("flightMapLegend")
        root.addWidget(legend)
        muted_color = _high_contrast(MUTED)
        self.setStyleSheet(
            f"""
            QWidget#flightMapPage {{ background: {BACKGROUND}; }}
            QLabel#flightMapTitle {{
                color: {TEXT}; font-size: 30px; font-weight: 800; letter-spacing: 3px;
            }}
            QLabel#flightMapHint {{ color: {muted_color}; font-size: 18px; }}
            QLabel#flightMapLegend {{ color: {muted_color}; font-size: 17px; padding-left: 8px; }}
            QFrame#flightMapHolder {{
                background: {_high_contrast(PANEL)}; border: 2px solid {_high_contrast(FOCUS)};
                border-radius: 24px;
            }}
            QPushButton#flightMapBack {{
                background: {_high_contrast(ACCENT)}; color: {_contrast_text(ACCENT)}; border-radius: 28px;
                padding: 0 28px; font-size: 19px; font-weight: 700;
            }}
            QPushButton#flightMapBack:focus, QPushButton#flightMapZoomIn:focus,
            QPushButton#flightMapZoomOut:focus, QPushButton#flightMapRecenter:focus {{
                background: {_high_contrast(ACCENT_LIGHT)}; border: 3px solid {_high_contrast(FOCUS)};
            }}
            QPushButton#flightMapZoomIn, QPushButton#flightMapZoomOut,
            QPushButton#flightMapRecenter {{
                background: {_high_contrast(ACCENT)}; color: {_contrast_text(ACCENT)}; border-radius: 24px;
                padding: 0 22px; font-size: 18px; font-weight: 700;
            }}
            """
        )

    def focus_order(self):
        return [
            self.zoom_out_button, self.zoom_in_button,
            self.recenter_button, self.back_button,
        ]

    def focus_first(self):
        return self.zoom_out_button

    def move_focus(self, key):
        widgets = self.focus_order()
        focus = QApplication.focusWidget()
        index = widgets.index(focus) if focus in widgets else 0
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Up):
            index = (index - 1) % len(widgets)
        elif key in (Qt.Key.Key_Right, Qt.Key.Key_Down):
            index = (index + 1) % len(widgets)
        widgets[index].setFocus()
        return True


class FlightSettingsPage(QWidget):
    """Small location/status page reachable from the persistent sidebar."""

    back = Signal()
    change_location = Signal()
    refresh = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("flightSettingsPage")
        title = QLabel("SEARCH & LOCATION")
        title.setObjectName("flightSettingsTitle")
        self.message = QLabel(
            "Search text, radius and location are set on the Nearby Flights page."
        )
        self.message.setObjectName("flightSettingsMessage")
        self.message.setWordWrap(True)

        self.location_button = tv_button(
            "Change location", "flightSettingsLocation", self.change_location.emit
        )
        self.refresh_button = tv_button(
            "Refresh aircraft", "flightSettingsRefresh", self.refresh.emit
        )
        back_button = tv_button("‹ Back", "flightSettingsBack", self.back.emit)
        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(16)
        actions.addWidget(self.location_button)
        actions.addWidget(self.refresh_button)
        actions.addWidget(back_button)
        actions.addStretch()

        root = QVBoxLayout(self)
        root.setContentsMargins(48, 34, 48, 40)
        root.setSpacing(18)
        root.addWidget(title)
        root.addWidget(self.message)
        root.addLayout(actions)
        root.addStretch(1)
        muted_color = _high_contrast(MUTED)
        self.setStyleSheet(
            f"""
            QWidget#flightSettingsPage {{ background: {BACKGROUND}; }}
            QLabel#flightSettingsTitle {{
                color: {TEXT}; font-size: 34px; font-weight: 800; letter-spacing: 3px;
            }}
            QLabel#flightSettingsMessage {{ color: {muted_color}; font-size: 22px; }}
            QPushButton#flightSettingsLocation, QPushButton#flightSettingsRefresh,
            QPushButton#flightSettingsBack {{
                background: {_high_contrast(ACCENT)}; color: {_contrast_text(ACCENT)}; border-radius: 28px;
                padding: 0 28px; font-size: 19px; font-weight: 700;
            }}
            QPushButton#flightSettingsLocation:focus,
            QPushButton#flightSettingsRefresh:focus,
            QPushButton#flightSettingsBack:focus {{
                background: {_high_contrast(ACCENT_LIGHT)}; border: 3px solid {_high_contrast(FOCUS)};
            }}
            """
        )
        self.back_button = back_button

    def focus_order(self):
        return [self.location_button, self.refresh_button, self.back_button]

    def focus_first(self):
        return self.focus_order()[0]

    def move_focus(self, key):
        widgets = self.focus_order()
        focus = QApplication.focusWidget()
        index = widgets.index(focus) if focus in widgets else 0
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Up):
            index = (index - 1) % len(widgets)
        elif key in (Qt.Key.Key_Right, Qt.Key.Key_Down):
            index = (index + 1) % len(widgets)
        widgets[index].setFocus()
        return True
