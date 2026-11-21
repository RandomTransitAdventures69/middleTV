"""City-based weather and seven-day forecast using the public Open-Meteo API."""

import math
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout,
)

from apps.base_app import BaseApp
from core.api import APIIntegrations, Service
from core.database import Database, DatabaseError


_WEATHER_CODES = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    56: "Freezing drizzle",
    57: "Heavy freezing drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    66: "Light freezing rain",
    67: "Heavy freezing rain",
    71: "Slight snow",
    73: "Moderate snow",
    75: "Heavy snow",
    77: "Snow grains",
    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    85: "Slight snow showers",
    86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with slight hail",
    99: "Thunderstorm with heavy hail",
}


class App(BaseApp):
    def __init__(self, profile_manager=None, database=None):
        super().__init__("Weather - MiddleTV")
        self.database = database or Database()
        self.profile_id = self._active_profile_id(profile_manager)
        self.api = APIIntegrations(self)
        self.api.register(
            "open_meteo_geocoding",
            Service("https://geocoding-api.open-meteo.com/v1"),
        )
        self.api.register("open_meteo_forecast", Service("https://api.open-meteo.com/v1"))
        self._reply = None
        self._request_id = 0
        self.location = self._load_location()
        self._build()
        self.apply_theme()
        self.city_input.setText(self.location)
        if self.location:
            self.refresh()
        else:
            self.status.setText("Choose a location")
            self.message.setText("Enter a city to see current conditions and a seven-day forecast.")

    @staticmethod
    def _active_profile_id(profile_manager):
        if profile_manager is None:
            return "default"
        getter = getattr(profile_manager, "get_active_id", None)
        if getter is None:
            getter = getattr(profile_manager, "active_id", None)
        profile_id = getter() if callable(getter) else "default"
        return profile_id if isinstance(profile_id, str) and profile_id else "default"

    def _load_location(self):
        try:
            value = self.database.get_setting(
                "weather_location", "", profile_id=self.profile_id,
            )
        except DatabaseError as error:
            self._database_error = str(error)
            return ""
        self._database_error = ""
        return value.strip() if isinstance(value, str) else ""

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(40, 30, 40, 30)
        root.setSpacing(18)

        header = QHBoxLayout()
        title = QLabel("Weather")
        title.setStyleSheet("font-size: 40px; font-weight: 700;")
        self.status = QLabel("Ready")
        self.status.setObjectName("muted")
        self.status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        header.addWidget(title)
        header.addStretch()
        header.addWidget(self.status)
        root.addLayout(header)

        search = QHBoxLayout()
        self.city_input = QLineEdit()
        self.city_input.setPlaceholderText("City name")
        self.city_input.setMinimumHeight(52)
        self.city_input.returnPressed.connect(self.save_location)
        save = QPushButton("Set location")
        save.setMinimumHeight(52)
        save.clicked.connect(self.save_location)
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.setMinimumHeight(52)
        self.refresh_button.clicked.connect(self.refresh)
        search.addWidget(self.city_input, 1)
        search.addWidget(save)
        search.addWidget(self.refresh_button)
        root.addLayout(search)

        self.message = QLabel()
        self.message.setObjectName("muted")
        self.message.setWordWrap(True)
        root.addWidget(self.message)

        content = QHBoxLayout()
        content.setSpacing(18)
        current = QFrame()
        current.setObjectName("panel")
        current_layout = QVBoxLayout(current)
        current_layout.setContentsMargins(28, 24, 28, 24)
        current_layout.setSpacing(12)
        self.location_label = QLabel("No location selected")
        self.location_label.setObjectName("muted")
        self.temperature = QLabel("--")
        self.temperature.setAlignment(Qt.AlignCenter)
        self.temperature.setStyleSheet("font-size: 84px; font-weight: 700;")
        self.condition = QLabel("Weather data has not been loaded.")
        self.condition.setAlignment(Qt.AlignCenter)
        self.condition.setStyleSheet("font-size: 25px; font-weight: 600;")
        self.details = QLabel("")
        self.details.setAlignment(Qt.AlignCenter)
        self.details.setObjectName("muted")
        self.details.setWordWrap(True)
        for widget in (
            self.location_label, self.temperature, self.condition, self.details,
        ):
            current_layout.addWidget(widget)
        current_layout.addStretch()

        self.forecast = QTableWidget(0, 5)
        self.forecast.setHorizontalHeaderLabels(
            ["Day", "Conditions", "Low", "High", "Rain"],
        )
        self.forecast.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.forecast.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.forecast.setFocusPolicy(Qt.StrongFocus)
        self.forecast.verticalHeader().setVisible(False)
        self.forecast.horizontalHeader().setStretchLastSection(True)
        content.addWidget(current, 1)
        content.addWidget(self.forecast, 2)
        root.addLayout(content, 1)

    def save_location(self):
        city = self.city_input.text().strip()
        if not city:
            self.status.setText("Location required")
            self.message.setText("Enter a city name before saving a location.")
            self.city_input.setFocus()
            return
        try:
            self.database.set_setting(
                "weather_location", city, profile_id=self.profile_id,
            )
        except DatabaseError as error:
            self.status.setText("Could not save location")
            self.message.setText(str(error))
            return
        self.location = city
        self.refresh()

    def refresh(self):
        city = self.location or self.city_input.text().strip()
        if not city:
            self.status.setText("Choose a location")
            if self._database_error:
                self.message.setText(f"Could not load saved location: {self._database_error}")
            else:
                self.message.setText("Enter a city to see current conditions and a seven-day forecast.")
            return

        self.location = city
        self._request_id += 1
        request_id = self._request_id
        if self._reply is not None:
            self._reply.abort()
            self._reply = None
        self.temperature.setText("--")
        self.condition.setText("Loading current conditions…")
        self.details.clear()
        self.location_label.setText(city)
        self.forecast.setRowCount(0)
        self.status.setText(f"Looking up {city}…")
        self.message.setText("Contacting Open-Meteo for current conditions and forecast.")
        self.refresh_button.setEnabled(False)
        self._reply = self.api.request_async(
            "open_meteo_geocoding",
            "search",
            params={"name": city, "count": 1, "language": "en", "format": "json"},
            on_success=lambda data: self._location_received(data, request_id),
            on_error=lambda error: self._request_failed(error, request_id),
        )

    def _location_received(self, payload, request_id):
        if request_id != self._request_id:
            return
        self._reply = None
        results = payload.get("results") if isinstance(payload, dict) else None
        if not isinstance(results, list) or not results:
            self._request_failed(
                f"No matching place was found for {self.location!r}. Try a city and country.",
                request_id,
            )
            return
        place = results[0]
        latitude = place.get("latitude") if isinstance(place, dict) else None
        longitude = place.get("longitude") if isinstance(place, dict) else None
        if not self._valid_number(latitude) or not self._valid_number(longitude):
            self._request_failed("The location service returned invalid coordinates.", request_id)
            return
        name = place.get("name") or self.location
        region = place.get("admin1") or place.get("country")
        self.location_label.setText(" · ".join(str(part) for part in (name, region) if part))
        self.status.setText("Loading forecast…")
        self._reply = self.api.request_async(
            "open_meteo_forecast",
            "forecast",
            params={
                "latitude": latitude,
                "longitude": longitude,
                "current": "temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m",
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                "forecast_days": 7,
                "timezone": "auto",
            },
            on_success=lambda data: self._forecast_received(data, request_id),
            on_error=lambda error: self._request_failed(error, request_id),
        )

    def _forecast_received(self, payload, request_id):
        if request_id != self._request_id:
            return
        self._reply = None
        try:
            current = payload["current"]
            units = payload["current_units"]
            daily = payload["daily"]
            if not isinstance(units, dict):
                raise ValueError("The forecast response contained invalid units.")
            days = daily["time"]
            codes = daily["weather_code"]
            lows = daily["temperature_2m_min"]
            highs = daily["temperature_2m_max"]
            rain = daily["precipitation_probability_max"]
            temperature = self._required_number(current["temperature_2m"])
            apparent = self._required_number(current["apparent_temperature"])
            humidity = self._required_number(current["relative_humidity_2m"])
            wind = self._required_number(current["wind_speed_10m"])
            current_code = int(current["weather_code"])
            lengths = {len(days), len(codes), len(lows), len(highs), len(rain)}
            if not days or lengths != {len(days)}:
                raise ValueError("The forecast response contained inconsistent daily values.")
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError) as error:
            self._request_failed(f"Weather service returned incomplete data: {error}", request_id)
            return

        temperature_unit = units.get("temperature_2m", "°")
        wind_unit = units.get("wind_speed_10m", "")
        self.temperature.setText(f"{temperature:g}{temperature_unit}")
        self.condition.setText(_WEATHER_CODES.get(current_code, "Conditions unavailable"))
        self.details.setText(
            f"Feels like {apparent:g}{temperature_unit}  ·  "
            f"Humidity {humidity:g}%  ·  Wind {wind:g} {wind_unit}"
        )
        try:
            self._render_forecast(days, codes, lows, highs, rain, temperature_unit)
        except (TypeError, ValueError, OverflowError) as error:
            self._request_failed(
                f"Weather service returned an invalid forecast: {error}", request_id,
            )
            return
        self.status.setText(f"Updated {datetime.now().strftime('%H:%M')}")
        self.message.setText("Forecast supplied by Open-Meteo.")
        self.refresh_button.setEnabled(True)

    def _render_forecast(self, days, codes, lows, highs, rain, unit):
        self.forecast.setRowCount(len(days))
        for row, values in enumerate(zip(days, codes, lows, highs, rain)):
            day, code, low, high, precipitation = values
            try:
                day_label = datetime.fromisoformat(day).strftime("%a %d")
            except (TypeError, ValueError):
                day_label = str(day)
            try:
                code_value = int(code)
            except (TypeError, ValueError):
                code_value = None
            labels = (
                day_label,
                _WEATHER_CODES.get(code_value, "Unknown"),
                self._forecast_number(low, unit),
                self._forecast_number(high, unit),
                self._forecast_number(precipitation, "%"),
            )
            for column, text in enumerate(labels):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignCenter)
                self.forecast.setItem(row, column, item)
        self.forecast.resizeColumnsToContents()

    def _request_failed(self, error, request_id):
        if request_id != self._request_id:
            return
        self._reply = None
        self.refresh_button.setEnabled(True)
        self.status.setText("Weather unavailable")
        self.message.setText(str(error))
        self.condition.setText("Could not load weather data.")
        self.details.setText("Check the network and location, then refresh.")

    @staticmethod
    def _valid_number(value):
        return (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value)
        )

    @classmethod
    def _required_number(cls, value):
        if not cls._valid_number(value):
            raise ValueError("A weather value was not numeric.")
        return value

    @classmethod
    def _forecast_number(cls, value, suffix=""):
        if not cls._valid_number(value):
            return "N/A"
        return f"{value:g}{suffix}"
