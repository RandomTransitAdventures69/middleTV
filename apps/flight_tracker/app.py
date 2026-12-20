"""Flight Tracker coordinator: ADS-B data, location and the Leaflet map bridge."""

import json
from html import escape

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidgetItem, QStackedWidget, QVBoxLayout,
)
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView

from apps.base_app import BaseApp
from apps.flight_tracker.ui import (
    FlightBrowsePage, FlightDetailPage, FlightEntry, FlightGrid,
    FlightMapPage, FlightSettingsPage,
)
from core.api import APIIntegrations, Service
from core.ui_feedback import show_info, show_warning
from core.config import CONFIG_DIR, load_config, save_json
from core.flight_tracker import FlightTrackerError, load_location, normalize_aircraft
from core.theme import get_theme, qcolor
from core.tv_ui import TVSidebar


ADS_B_SERVICE = "adsb_lol"
SEARCH_RADIUS_NM = (10, 25, 50, 100, 150, 250)

SECTIONS = (
    ("nearby", "Nearby Flights", "✈"),
    ("map", "Live Map", "◎"),
    ("settings", "Search & Location", "⚙"),
)


class App(BaseApp):
    """TV-first Flight Tracker shell.

    Network, location and normalization logic stay here; the widgets in
    ``apps/flight_tracker/ui.py`` only present the data this coordinator
    receives from the ADS-B service.
    """

    def __init__(self):
        super().__init__("Flight Tracker - MiddleTV")
        self.setObjectName("flightApp")
        self.api = APIIntegrations(self)
        self.api.register(ADS_B_SERVICE, Service("https://api.adsb.lol/v2"))
        self.location = None
        self.aircraft = []
        self.map_ready = False
        self._flight_reply = None
        self._request_id = 0
        self._selected_icao = None
        self._page_history = []
        self._current_page = None
        self._build()
        self.refresh_timer = QTimer(self)
        self.refresh_timer.setInterval(60_000)
        self.refresh_timer.timeout.connect(self.refresh)
        self._load_location()

    def _build(self):
        self.setStyleSheet("QWidget#flightApp { background: #07090D; }")
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.sidebar = TVSidebar(
            SECTIONS, prefix="flight", logo="MiddleTV", logo_sub="FLIGHT TRACKER",
            status="Waiting for aircraft data",
        )
        self.sidebar.setMinimumWidth(240)
        self.sidebar.setMaximumWidth(300)

        self.browse_page = FlightBrowsePage()
        self.detail_page = FlightDetailPage()
        self.map_page = FlightMapPage()
        self.settings_page = FlightSettingsPage()

        # The Leaflet integration is intentionally unchanged: the same map
        # view, empty state and stacked container are used by _show_map,
        # _show_map_message, _map_loaded and _update_map.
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
        self.map_page.map_holder.layout().addWidget(self.map_container)

        self.stack = QStackedWidget()
        self.pages = {
            "nearby": self.browse_page,
            "map": self.map_page,
            "detail": self.detail_page,
            "settings": self.settings_page,
        }
        for page in self.pages.values():
            self.stack.addWidget(page)
        outer.addWidget(self.sidebar)
        outer.addWidget(self.stack, 1)

        # Compatibility handles used by integrations and legacy diagnostics.
        self.search = self.browse_page.search
        self.radius = self.browse_page.radius
        self.refresh_button = self.browse_page.refresh_button
        self.location_button = self.browse_page.location_button
        self.location_label = self.browse_page.location_label
        self.status = self.browse_page.status
        self.message = self.browse_page.message
        self.count_label = self.browse_page.count_label
        self.flights = self.browse_page.shelf
        self.shelf = self.flights
        self.summary = self.browse_page.detail_pane.details
        for value in SEARCH_RADIUS_NM:
            self.radius.addItem(f"{value} NM", value)
        self.radius.setCurrentIndex(2)

        self._connect_ui()
        self._show_page("nearby", push=False)

    def _connect_ui(self):
        self.sidebar.navigate.connect(self._open_section)
        self.search.textChanged.connect(self._render_flights)
        self.radius.currentIndexChanged.connect(self.refresh)
        self.refresh_button.clicked.connect(self.refresh)
        self.location_button.clicked.connect(self.change_location)
        self.flights.activated.connect(self._activate_flight)
        self.flights.navigation.connect(self._handle_card_navigation)
        self.detail_page.back.connect(self._go_back)
        self.detail_page.show_map.connect(self._show_flight_on_map)
        self.map_page.back.connect(self._go_back)
        self.settings_page.back.connect(self._go_back)
        self.settings_page.change_location.connect(self.change_location)
        self.settings_page.refresh.connect(self.refresh)

    def _open_section(self, section):
        self._show_page(section)

    def _show_page(self, name, push=True):
        page = self.pages.get(name)
        if page is None:
            return
        if push and self._current_page and self._current_page != name:
            self._page_history.append(self._current_page)
        self.stack.setCurrentWidget(page)
        self._current_page = name
        self.sidebar.set_active("nearby" if name == "detail" else name)
        if name == "nearby":
            QTimer.singleShot(0, self.browse_page.focus_first)
        elif name == "detail":
            QTimer.singleShot(0, self.detail_page.focus_first)
        elif name == "map":
            QTimer.singleShot(0, self.map_page.focus_first)
        elif name == "settings":
            QTimer.singleShot(0, self.settings_page.focus_first)

    def _go_back(self):
        self.handle_back()

    def _activate_flight(self, entry):
        self._select_flight(entry)
        self._show_page("detail")

    def _show_flight_on_map(self, entry):
        self._select_flight(entry)
        self._show_page("map")

    def _focus_in_sidebar(self, focus):
        return any(
            button is focus or button.isAncestorOf(focus)
            for button in self.sidebar.buttons.values()
        )

    def _move_sidebar(self, key):
        order = self.sidebar.order()
        focus = QApplication.focusWidget()
        current = 0
        for index, button in enumerate(self.sidebar.buttons.values()):
            if button is focus:
                current = index
                break
        step = -1 if key in (Qt.Key.Key_Left, Qt.Key.Key_Up) else 1
        target = self.sidebar.buttons[order[(current + step) % len(order)]]
        target.setFocus()
        return True

    def _move_focus(self, key):
        page = self.pages.get(self._current_page)
        if page is not None and hasattr(page, "move_focus"):
            return bool(page.move_focus(key))
        return False

    def _handle_card_navigation(self, key):
        self._move_focus(key)

    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
            focus = QApplication.focusWidget()
            if isinstance(focus, QLineEdit) and key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
                # Let the search field keep normal text-editing keys.
                super().keyPressEvent(event)
                return
            if self._focus_in_sidebar(focus):
                if self._move_sidebar(key):
                    event.accept()
                    return
            elif self._move_focus(key):
                event.accept()
                return
        super().keyPressEvent(event)

    def handle_gamepad_action(self, action):
        if action in ("previous_section", "next_section"):
            key = Qt.Key.Key_Up if action == "previous_section" else Qt.Key.Key_Down
            if self._move_focus(key) or self._move_sidebar(key):
                return True
        # None lets GamepadNavigation apply its standard key fallback.
        return None

    def _load_location(self):
        try:
            self.location = load_location()
        except FlightTrackerError as error:
            self.location = None
            self.location_label.setText("Location unavailable")
            self.status.setText("Location required")
            self.count_label.setText(str(error))
            self.sidebar.set_status("Location required")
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
        stale_count = sum(
            1 for aircraft in self.aircraft
            if aircraft["seen_age"] is not None and aircraft["seen_age"] > 120
        )
        unknown_count = sum(1 for aircraft in self.aircraft if aircraft["seen_age"] is None)
        freshness = (
            f"{stale_count} stale" if stale_count
            else ("freshness unavailable" if unknown_count == len(self.aircraft) and unknown_count else "provider freshness available")
        )
        self.status.setText("Live data updated")
        self.count_label.setText(
            f"{len(self.aircraft)} aircraft · {self.radius.currentData()} NM · "
            f"ADS-B community data · {freshness}; coverage varies by region."
        )
        self.sidebar.set_status(f"{len(self.aircraft)} aircraft in range")
        self._render_flights()
        self._update_map()

    def _flight_error(self, error, request_id):
        if request_id != self._request_id:
            return
        self._flight_reply = None
        self.refresh_button.setEnabled(True)
        self.status.setText("Flight data unavailable")
        self.count_label.setText(str(error))
        self.sidebar.set_status("Flight data unavailable")
        if not self.aircraft:
            message = "No live aircraft data is available. Check the network and refresh."
            if isinstance(self.flights, FlightGrid):
                self.flights.set_error(message)
            else:
                self.flights.clear()
                self.flights.addItem(message)

    def _entry_for(self, aircraft):
        altitude = self._altitude_label(aircraft["altitude"])
        speed = f"{aircraft['speed']} kt" if aircraft["speed"] is not None else "Speed unavailable"
        track = f"{aircraft['track']}°" if aircraft["track"] is not None else "Track unavailable"
        state = "On ground" if aircraft["on_ground"] else "Airborne"
        seen_age = aircraft["seen_age"]
        if seen_age is None:
            freshness = "Freshness unavailable"
        elif seen_age > 120:
            freshness = f"Stale report · {seen_age:,} s old"
        else:
            freshness = f"Reported {seen_age:,} s ago"
        type_label = aircraft["aircraft_type"] or aircraft["icao"]
        subtitle = " · ".join(
            part for part in (type_label, state, altitude, speed) if part
        )
        return FlightEntry(
            aircraft=aircraft,
            callsign=aircraft["callsign"],
            icao=aircraft["icao"],
            aircraft_type=aircraft["aircraft_type"],
            registration=aircraft["registration"],
            state=state,
            altitude=altitude,
            speed=speed,
            track=track,
            freshness=freshness,
            position=f"{aircraft['latitude']:.4f}, {aircraft['longitude']:.4f}",
            subtitle=subtitle,
        )

    def _render_flights(self):
        query = self.search.text().strip().casefold()
        selected_icao = getattr(self, "_selected_icao", None)
        if hasattr(self.flights, "currentItem"):
            selected = self.flights.currentItem()
            selected_data = selected.data(Qt.ItemDataRole.UserRole) if selected else None
            if isinstance(selected_data, dict):
                selected_icao = selected_data.get("icao") or selected_icao

        entries = []
        for aircraft in self.aircraft:
            searchable = " ".join(
                str(aircraft[key]) for key in ("callsign", "icao", "registration", "aircraft_type")
            ).casefold()
            if query and query not in searchable:
                continue
            entries.append(self._entry_for(aircraft))

        message = (
            "No aircraft match this filter." if query
            else "No aircraft are currently reported in this area."
        )
        if isinstance(self.flights, FlightGrid):
            self.flights.set_entries(entries, message)
            self.flights.restore_selection(selected_icao)
            return

        # Legacy QListWidget compatibility for integrations and diagnostics.
        self.flights.clear()
        for entry in entries:
            item = QListWidgetItem(f"{entry.callsign}\n{entry.subtitle}")
            item.setData(Qt.ItemDataRole.UserRole, entry.aircraft)
            self.flights.addItem(item)
            if entry.icao == selected_icao:
                self.flights.setCurrentItem(item)
        if not entries:
            self.flights.addItem(message)

    @staticmethod
    def _altitude_label(altitude):
        if isinstance(altitude, int):
            return f"{altitude:,} ft"
        return altitude.title() if altitude else "Altitude unavailable"

    def _select_flight(self, item):
        if isinstance(item, FlightEntry):
            entry = item
        elif isinstance(item, dict):
            entry = self._entry_for(item)
        elif hasattr(item, "data"):
            aircraft = item.data(Qt.ItemDataRole.UserRole)
            if not isinstance(aircraft, dict):
                return
            entry = self._entry_for(aircraft)
        else:
            return
        self._selected_icao = entry.icao
        self.browse_page.detail_pane.set_entry(entry)
        self.detail_page.set_entry(entry)
        self.summary.setText("\n".join(entry.detail_lines()))
        self._update_map(entry.icao)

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
            show_warning(self, "Search location", f"Could not save this location:\n\n{error}")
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
        if self._page_history:
            previous = self._page_history.pop()
            self._show_page(previous, push=False)
            return True
        if self._current_page and self._current_page != "nearby":
            self._show_page("nearby", push=False)
            return True
        self.close()
        return True

    def closeEvent(self, event):
        self.refresh_timer.stop()
        self._request_id += 1
        if self._flight_reply is not None:
            self._flight_reply.abort()
            self._flight_reply = None
        super().closeEvent(event)
