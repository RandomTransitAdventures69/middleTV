import json
from html import escape

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QPushButton, QSplitter, QStackedWidget, QVBoxLayout,
)
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView

from apps.base_app import BaseApp
from core.api import APIIntegrations, Service
from core.config import CONFIG_DIR, load_config, save_json
from core.flight_tracker import FlightTrackerError, load_location, normalize_aircraft
from core.theme import get_theme, qcolor


ADS_B_SERVICE = "adsb_lol"
SEARCH_RADIUS_NM = (10, 25, 50, 100, 150, 250)


class App(BaseApp):
    def __init__(self):
        super().__init__("Flight Tracker - MiddleTV")
        self.api = APIIntegrations(self)
        self.api.register(ADS_B_SERVICE, Service("https://api.adsb.lol/v2"))
        self.location = None
        self.aircraft = []
        self.map_ready = False
        self._flight_reply = None
        self._request_id = 0
        self._build()
        self.refresh_timer = QTimer(self)
        self.refresh_timer.setInterval(60_000)
        self.refresh_timer.timeout.connect(self.refresh)
        self._load_location()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(12)

        header = QHBoxLayout()
        title_block = QVBoxLayout()
        title = QLabel("Flight Tracker")
        title.setStyleSheet("font-size: 36px; font-weight: 700;")
        self.location_label = QLabel("Loading saved location…")
        self.location_label.setObjectName("muted")
        title_block.addWidget(title)
        title_block.addWidget(self.location_label)
        header.addLayout(title_block)
        header.addStretch()
        self.status = QLabel("Ready")
        self.status.setObjectName("muted")
        self.status.setMinimumWidth(150)
        self.status.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(self.status)
        root.addLayout(header)

        controls = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter callsign, registration, aircraft type, or ICAO")
        self.search.setMinimumHeight(48)
        self.search.textChanged.connect(self._render_flights)
        self.radius = QComboBox()
        self.radius.setMinimumHeight(48)
        for value in SEARCH_RADIUS_NM:
            self.radius.addItem(f"{value} NM", value)
        self.radius.setCurrentIndex(2)
        self.radius.currentIndexChanged.connect(self.refresh)
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(self.refresh)
        self.location_button = QPushButton("Location")
        self.location_button.clicked.connect(self.change_location)
        controls.addWidget(self.search, 1)
        controls.addWidget(QLabel("Radius"))
        controls.addWidget(self.radius)
        controls.addWidget(self.refresh_button)
        controls.addWidget(self.location_button)
        root.addLayout(controls)

        split = QSplitter(Qt.Orientation.Horizontal)
        self.map = QWebEngineView()
        self.map.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.map.settings().setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, False)
        self.map.settings().setAttribute(
            QWebEngineSettings.WebAttribute.Accelerated2dCanvasEnabled, False,
        )
        self.map.loadFinished.connect(self._map_loaded)
        self.map_container = QStackedWidget()
        self.map_empty_state = QLabel()
        self.map_empty_state.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.map_empty_state.setWordWrap(True)
        self.map_empty_state.setObjectName("muted")
        self.map_container.addWidget(self.map)
        self.map_container.addWidget(self.map_empty_state)
        self.map_container.setCurrentWidget(self.map_empty_state)
        self.flights = QListWidget()
        self.flights.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.flights.itemActivated.connect(self._select_flight)
        self.flights.itemClicked.connect(self._select_flight)
        self.flights.setMinimumWidth(330)
        split.addWidget(self.map_container)

        side = QVBoxLayout()
        self.summary = QLabel("No flight selected")
        self.summary.setWordWrap(True)
        self.summary.setObjectName("panel")
        self.summary.setMinimumHeight(104)
        self.summary.setContentsMargins(16, 12, 16, 12)
        side.addWidget(self.summary)
        side.addWidget(self.flights, 1)
        side_widget = self._layout_widget(side)
        side_widget.setMinimumWidth(340)
        split.addWidget(side_widget)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        root.addWidget(split, 1)

        footer = QHBoxLayout()
        self.count_label = QLabel("Live data from ADS-B.lol; coverage varies by region.")
        self.count_label.setObjectName("muted")
        back = QPushButton("Back")
        back.clicked.connect(self.close)
        back.setMinimumHeight(48)
        footer.addWidget(self.count_label, 1)
        footer.addWidget(back)
        root.addLayout(footer)

    @staticmethod
    def _layout_widget(layout):
        from PySide6.QtWidgets import QWidget
        widget = QWidget()
        widget.setLayout(layout)
        return widget

    def _load_location(self):
        try:
            self.location = load_location()
        except FlightTrackerError as error:
            self.location = None
            self.location_label.setText("Location unavailable")
            self.status.setText("Location required")
            self.count_label.setText(str(error))
            self._show_map_message("Configure a valid location to see nearby aircraft.")
            return
        parts = [part for part in (self.location["city"], self.location["state"]) if part]
        self.location_label.setText(
            " · ".join(parts) if parts else
            f"{self.location['latitude']:.4f}, {self.location['longitude']:.4f}"
        )
        self._show_map()
        self.refresh()
        self.refresh_timer.start()

    def _show_map(self):
        self.map_container.setCurrentWidget(self.map)
        config = load_config()
        theme = get_theme(config.get("ui_theme", "modern"), config.get("accent_color"))
        background = qcolor(theme["panel_strong"]).name()
        page = f"""<!doctype html>
<html><head><meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<style>
html,body,#map{{height:100%;margin:0;background:{background};color:{theme['text']};font-family:{theme['font'] or 'sans-serif'}}}
.leaflet-popup-content-wrapper,.leaflet-popup-tip{{background:{background};color:{theme['text']}}}
.aircraft-marker{{background:{theme['accent']};border:2px solid {theme['text']};border-radius:50%;box-shadow:0 1px 5px #000}}
</style></head>
<body><div id="map"></div>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script>
if(!window.L){{
  const message=document.createElement('div');
  message.textContent='Map tiles need an internet connection; flight list remains available.';
  message.style.cssText='padding:24px;font:18px sans-serif';
  document.body.appendChild(message);
  window.updateFlights=()=>{{}};
}}else{{
window.flightMap=L.map('map').setView([{self.location['latitude']},{self.location['longitude']}],8);
L.tileLayer('https://tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png',{{maxZoom:19,attribution:'&copy; OpenStreetMap contributors'}}).addTo(window.flightMap);
L.circleMarker([{self.location['latitude']},{self.location['longitude']}],{{radius:7,color:'{theme['accent']}',fillOpacity:1}}).addTo(window.flightMap).bindPopup('Search center');
const markers=L.layerGroup().addTo(window.flightMap);
window.updateFlights=function(items){{
  markers.clearLayers();
  for(const aircraft of items){{
    const marker=L.circleMarker([aircraft.latitude,aircraft.longitude],{{radius:6,className:'aircraft-marker',weight:1,fillOpacity:.9}});
    const popup=document.createElement('div');
    const heading=document.createElement('strong');
    heading.textContent=String(aircraft.callsign)+' · '+String(aircraft.aircraft_type||aircraft.icao);
    popup.appendChild(heading);
    for(const detail of ['Altitude: '+String(aircraft.altitude_label),'Speed: '+String(aircraft.speed_label),'Track: '+String(aircraft.track_label)]){{
      const line=document.createElement('div'); line.textContent=detail; popup.appendChild(line);
    }};
    marker.bindPopup(popup);
    marker.addTo(markers);
  }}
}}
}}
</script></body></html>"""
        self.map.setHtml(page, QUrl("https://map.middletv.invalid/"))

    def _show_map_message(self, message):
        self.map_ready = False
        self.map_empty_state.setText(message)
        self.map_container.setCurrentWidget(self.map_empty_state)
        config = load_config()
        theme = get_theme(config.get("ui_theme", "modern"), config.get("accent_color"))
        background = qcolor(theme["panel_strong"]).name()
        self.map.setHtml(
            "<html><body style='display:grid;place-items:center;height:100vh;"
            f"background:{background};color:{theme['text']};font:18px {theme['font'] or 'sans-serif'}'>"
            f"{escape(message)}</body></html>"
        )

    def _map_loaded(self, ok):
        if self.map_container.currentWidget() is not self.map or not self.location:
            return
        self.map_ready = ok
        if not ok:
            self.status.setText("Map resources unavailable; flight list remains usable.")
            self.map_container.setCurrentWidget(self.map_empty_state)
            self.map_empty_state.setText(
                "Map resources are unavailable. Flight data and the aircraft list remain usable."
            )
            return
        self._update_map()

    def refresh(self):
        if not self.location:
            return
        self._request_id += 1
        request_id = self._request_id
        if self._flight_reply is not None:
            self._flight_reply.abort()
            self._flight_reply = None
        radius = self.radius.currentData()
        path = (
            f"lat/{self.location['latitude']}/lon/{self.location['longitude']}/dist/{radius}"
        )
        self.refresh_button.setEnabled(False)
        self.status.setText("Fetching live aircraft…")
        self._flight_reply = self.api.request_async(
            ADS_B_SERVICE,
            path,
            on_success=lambda data: self._flights_received(data, request_id),
            on_error=lambda error: self._flight_error(error, request_id),
            timeout=15,
        )

    def _flights_received(self, payload, request_id):
        if request_id != self._request_id:
            return
        self._flight_reply = None
        self.refresh_button.setEnabled(True)
        try:
            self.aircraft = normalize_aircraft(payload)
        except FlightTrackerError as error:
            self._flight_error(str(error), request_id)
            return
        self.status.setText("Live data updated")
        self.count_label.setText(
            f"{len(self.aircraft)} aircraft · {self.radius.currentData()} NM · "
            "ADS-B community data; coverage varies by region."
        )
        self._render_flights()
        self._update_map()

    def _flight_error(self, error, request_id):
        if request_id != self._request_id:
            return
        self._flight_reply = None
        self.refresh_button.setEnabled(True)
        self.status.setText("Flight data unavailable")
        self.count_label.setText(str(error))
        if not self.aircraft:
            self.flights.clear()
            self.flights.addItem("No live aircraft data is available. Check the network and refresh.")

    def _render_flights(self):
        query = self.search.text().strip().casefold()
        selected = self.flights.currentItem()
        selected_data = selected.data(Qt.ItemDataRole.UserRole) if selected else None
        selected_icao = selected_data.get("icao") if isinstance(selected_data, dict) else None
        self.flights.clear()
        for aircraft in self.aircraft:
            searchable = " ".join(
                str(aircraft[key]) for key in ("callsign", "icao", "registration", "aircraft_type")
            ).casefold()
            if query and query not in searchable:
                continue
            altitude = self._altitude_label(aircraft["altitude"])
            speed = f"{aircraft['speed']} kt" if aircraft["speed"] is not None else "Speed unavailable"
            state = "On ground" if aircraft["on_ground"] else "Airborne"
            title = aircraft["callsign"]
            detail = " · ".join(
                part for part in (
                    aircraft["aircraft_type"] or aircraft["icao"],
                    state,
                    altitude,
                    speed,
                ) if part
            )
            item = QListWidgetItem(f"{title}\n{detail}")
            item.setData(Qt.ItemDataRole.UserRole, aircraft)
            self.flights.addItem(item)
            if aircraft["icao"] == selected_icao:
                self.flights.setCurrentItem(item)
        if self.flights.count() == 0:
            message = "No aircraft match this filter." if query else "No aircraft are currently reported in this area."
            self.flights.addItem(message)

    @staticmethod
    def _altitude_label(altitude):
        if isinstance(altitude, int):
            return f"{altitude:,} ft"
        return altitude.title() if altitude else "Altitude unavailable"

    def _select_flight(self, item):
        aircraft = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(aircraft, dict):
            return
        details = [
            f"{aircraft['callsign']} · {aircraft['icao']}",
            f"Status: {'On ground' if aircraft['on_ground'] else 'Airborne'}",
            f"Position: {aircraft['latitude']:.4f}, {aircraft['longitude']:.4f}",
            f"Altitude: {self._altitude_label(aircraft['altitude'])}",
            f"Speed: {aircraft['speed']} kt" if aircraft["speed"] is not None else "Speed unavailable",
            f"Track: {aircraft['track']}°" if aircraft["track"] is not None else "Track unavailable",
        ]
        if aircraft["aircraft_type"]:
            details.append(f"Aircraft: {aircraft['aircraft_type']}")
        if aircraft["registration"]:
            details.append(f"Registration: {aircraft['registration']}")
        self.summary.setText("\n".join(details))
        self._update_map(aircraft["icao"])

    def _update_map(self, selected_icao=None):
        if not self.map_ready:
            return
        features = []
        for aircraft in self.aircraft:
            features.append({
                "icao": aircraft["icao"],
                "callsign": aircraft["callsign"],
                "aircraft_type": aircraft["aircraft_type"],
                "latitude": aircraft["latitude"],
                "longitude": aircraft["longitude"],
                "altitude_label": self._altitude_label(aircraft["altitude"]),
                "speed_label": f"{aircraft['speed']} kt" if aircraft["speed"] is not None else "N/A",
                "track_label": f"{aircraft['track']}°" if aircraft["track"] is not None else "N/A",
            })
        data = json.dumps(features, separators=(",", ":"))
        self.map.page().runJavaScript(f"updateFlights({data});")
        if selected_icao:
            match = next((item for item in features if item["icao"] == selected_icao), None)
            if match:
                self.map.page().runJavaScript(
                    f"window.flightMap.setView([{match['latitude']},{match['longitude']}],10);"
                )

    def change_location(self):
        latitude, ok = QInputDialog.getDouble(
            self, "Search location", "Latitude:", self.location["latitude"] if self.location else 0,
            -90, 90, 5,
        )
        if not ok:
            return
        longitude, ok = QInputDialog.getDouble(
            self, "Search location", "Longitude:", self.location["longitude"] if self.location else 0,
            -180, 180, 5,
        )
        if not ok:
            return
        city, ok = QInputDialog.getText(self, "Search location", "Location label (optional):")
        if not ok:
            return
        location = {"latitude": latitude, "longitude": longitude, "city": city.strip(), "state": ""}
        try:
            save_json(CONFIG_DIR / "location.json", location)
        except OSError as error:
            QMessageBox.warning(self, "Search location", f"Could not save this location:\n\n{error}")
            return
        self.location = location
        self.location_label.setText(city.strip() or f"{latitude:.4f}, {longitude:.4f}")
        self.map_ready = False
        self._show_map()
        self.refresh()
        # A location set after the initial failed load must also enable
        # periodic updates.
        if not self.refresh_timer.isActive():
            self.refresh_timer.start()

    def handle_back(self):
        self.close()
        return True

    def closeEvent(self, event):
        self.refresh_timer.stop()
        self._request_id += 1
        if self._flight_reply is not None:
            self._flight_reply.abort()
            self._flight_reply = None
        super().closeEvent(event)
