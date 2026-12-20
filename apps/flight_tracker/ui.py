"""TV-first presentation for the Flight Tracker app.

The coordinator in ``apps/flight_tracker/app.py`` owns location storage, ADS-B
requests, filtering and the Leaflet map bridge. This module only renders the
data that coordinator supplies as large, remote-friendly cards and panels. It
never invents aircraft or positions.
"""

from dataclasses import dataclass

from PySide6.QtCore import Property, QPropertyAnimation, Qt, Signal
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from core.tv_ui import (
    ACCENT, ACCENT_LIGHT, BACKGROUND, FOCUS, MUTED, PANEL, PANEL_SOFT, TEXT,
    tv_button,
)


@dataclass
class FlightEntry:
    """Display-ready view of one aircraft returned by the data source."""

    aircraft: dict
    callsign: str
    icao: str
    aircraft_type: str = ""
    registration: str = ""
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
            QFrame#flightCard {{
                background: {background};
                border: 3px solid {border};
                border-radius: 20px;
            }}
            QLabel#flightCardGlyph {{ color: {FOCUS}; font-size: 44px; font-weight: 800; }}
            QLabel#flightCardTitle {{ color: {TEXT}; font-size: 25px; font-weight: 800; }}
            QLabel#flightCardCode {{ color: {MUTED}; font-size: 15px; font-weight: 700; }}
            QLabel#flightCardState {{
                color: {TEXT}; background: rgba(110,193,255,32);
                border-radius: 12px; font-size: 14px; font-weight: 700; padding: 3px 0;
            }}
            QLabel#flightCardMetric {{ color: {TEXT}; font-size: 16px; font-weight: 700; }}
            QLabel#flightCardTrack {{ color: {MUTED}; font-size: 14px; font-weight: 600; }}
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

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("flightShelf")
        self.cards = []
        self.columns = self.COLUMNS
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
        self.grid.setSpacing(18)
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
        self.setStyleSheet(
            f"""
            QFrame#flightShelf {{ background: transparent; }}
            QLabel#flightShelfTitle {{
                color: {TEXT}; font-size: 22px; font-weight: 800; letter-spacing: 2px;
            }}
            QLabel#flightShelfMessage {{ color: {MUTED}; font-size: 15px; }}
            QLabel#flightShelfEmpty {{ color: {MUTED}; font-size: 22px; padding: 90px 24px; }}
            """
        )
        self.set_entries([], "No aircraft are currently reported in this area.")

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
                    stop:0 #0A1A2E, stop:0.6 {PANEL}, stop:1 {BACKGROUND});
                border: 1px solid rgba(110,193,255,44); border-radius: 24px;
            }}
            QLabel#flightDetailHeading {{
                color: {FOCUS}; font-size: 16px; font-weight: 800; letter-spacing: 2px;
            }}
            QLabel#flightDetailCallsign {{ color: {TEXT}; font-size: 30px; font-weight: 800; }}
            QLabel#flightDetailCode {{ color: {MUTED}; font-size: 16px; font-weight: 700; }}
            QLabel#flightDetailBody {{ color: {TEXT}; font-size: 17px; line-height: 150%; }}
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
        self.setStyleSheet(
            f"""
            QWidget#flightBrowsePage {{ background: {BACKGROUND}; }}
            QLabel#flightTitle {{
                color: {TEXT}; font-size: 34px; font-weight: 800; letter-spacing: 3px;
            }}
            QLabel#flightLocation {{ color: {FOCUS}; font-size: 17px; font-weight: 700; }}
            QLabel#flightStatus {{ color: {MUTED}; font-size: 17px; font-weight: 700; }}
            QLabel#flightMessage {{ color: {MUTED}; font-size: 16px; }}
            QLabel#flightCount, QLabel#flightHint {{ color: {MUTED}; font-size: 14px; }}
            QLineEdit#flightSearch {{
                background: {PANEL}; color: {TEXT}; border-radius: 18px;
                border: 2px solid rgba(255,255,255,34); padding: 0 20px; font-size: 20px;
            }}
            QLineEdit#flightSearch:focus {{
                background: #172437; border: 3px solid {FOCUS};
            }}
            QComboBox#flightRadius {{
                background: {PANEL}; color: {TEXT}; border-radius: 18px;
                border: 2px solid rgba(255,255,255,34); padding: 0 18px;
                font-size: 19px; font-weight: 700; min-width: 150px;
            }}
            QComboBox#flightRadius:focus {{
                background: #172437; border: 3px solid {FOCUS};
            }}
            QPushButton#flightRefresh, QPushButton#flightLocationButton {{
                background: {ACCENT}; color: white; border-radius: 30px;
                padding: 0 30px; font-size: 19px; font-weight: 700;
            }}
            QPushButton#flightRefresh:focus, QPushButton#flightLocationButton:focus {{
                background: {ACCENT_LIGHT}; border: 3px solid {FOCUS};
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
            QLabel#flightDetailPageCode {{ color: {FOCUS}; font-size: 24px; font-weight: 700; }}
            QLabel#flightDetailPageBody {{ color: {TEXT}; font-size: 23px; line-height: 160%; }}
            QPushButton#flightDetailBack, QPushButton#flightDetailMap {{
                background: {ACCENT}; color: white; border-radius: 28px;
                padding: 0 28px; font-size: 19px; font-weight: 700;
            }}
            QPushButton#flightDetailBack:focus, QPushButton#flightDetailMap:focus {{
                background: {ACCENT_LIGHT}; border: 3px solid {FOCUS};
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


class FlightMapPage(QWidget):
    """Dedicated page that hosts the unchanged Leaflet map bridge."""

    back = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("flightMapPage")
        title = QLabel("LIVE MAP")
        title.setObjectName("flightMapTitle")
        hint = QLabel("Aircraft markers come from the same live ADS-B report as the cards.")
        hint.setObjectName("flightMapHint")
        self.back_button = tv_button("‹ Back", "flightMapBack", self.back.emit)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.addWidget(title)
        header.addSpacing(16)
        header.addWidget(hint, 1)
        header.addWidget(self.back_button)

        self.map_holder = QFrame()
        self.map_holder.setObjectName("flightMapHolder")
        holder_layout = QVBoxLayout(self.map_holder)
        holder_layout.setContentsMargins(0, 0, 0, 0)

        root = QVBoxLayout(self)
        root.setContentsMargins(42, 28, 42, 30)
        root.setSpacing(16)
        root.addLayout(header)
        root.addWidget(self.map_holder, 1)
        self.setStyleSheet(
            f"""
            QWidget#flightMapPage {{ background: {BACKGROUND}; }}
            QLabel#flightMapTitle {{
                color: {TEXT}; font-size: 30px; font-weight: 800; letter-spacing: 3px;
            }}
            QLabel#flightMapHint {{ color: {MUTED}; font-size: 16px; }}
            QFrame#flightMapHolder {{
                background: {PANEL}; border: 2px solid rgba(110,193,255,44);
                border-radius: 24px;
            }}
            QPushButton#flightMapBack {{
                background: {ACCENT}; color: white; border-radius: 28px;
                padding: 0 28px; font-size: 19px; font-weight: 700;
            }}
            QPushButton#flightMapBack:focus {{
                background: {ACCENT_LIGHT}; border: 3px solid {FOCUS};
            }}
            """
        )

    def focus_first(self):
        return self.back_button

    def move_focus(self, key):
        self.back_button.setFocus()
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
        self.setStyleSheet(
            f"""
            QWidget#flightSettingsPage {{ background: {BACKGROUND}; }}
            QLabel#flightSettingsTitle {{
                color: {TEXT}; font-size: 34px; font-weight: 800; letter-spacing: 3px;
            }}
            QLabel#flightSettingsMessage {{ color: {MUTED}; font-size: 20px; }}
            QPushButton#flightSettingsLocation, QPushButton#flightSettingsRefresh,
            QPushButton#flightSettingsBack {{
                background: {ACCENT}; color: white; border-radius: 28px;
                padding: 0 28px; font-size: 19px; font-weight: 700;
            }}
            QPushButton#flightSettingsLocation:focus,
            QPushButton#flightSettingsRefresh:focus,
            QPushButton#flightSettingsBack:focus {{
                background: {ACCENT_LIGHT}; border: 3px solid {FOCUS};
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
