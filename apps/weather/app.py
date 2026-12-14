"""City-based weather and seven-day forecast using the public Open-Meteo API."""

import math
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QVBoxLayout

from apps.base_app import BaseApp
from apps.weather.ui import ForecastDay, WeatherView, forecast_glyph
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
        self.view = WeatherView()
        self.status = self.view.status
        self.message = self.view.message
        self.city_input = self.view.city_input
        self.save_button = self.view.save_button
        self.refresh_button = self.view.refresh_button
        self.location_label = self.view.location_label
        self.temperature = self.view.temperature
        self.condition = self.view.condition
        self.details = self.view.details
        self.forecast = self.view.forecast

        self.city_input.returnPressed.connect(self.save_location)
        self.save_button.clicked.connect(self.save_location)
        self.refresh_button.clicked.connect(self.refresh)
        self.forecast.activated.connect(self._show_forecast_detail)
        self.forecast.navigation.connect(self._move_forecast)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self.view, 1)

    def _move_forecast(self, key):
        """Move across forecast cards; Up returns to the refresh button."""
        if key == Qt.Key.Key_Up:
            self.refresh_button.setFocus()
            return True
        if self.forecast.move(key):
            return True
        return False

    def _show_forecast_detail(self, day):
        self.details.setText(
            f"{day.day}: {day.condition}  ·  Low {day.low}  ·  "
            f"High {day.high}  ·  Rain {day.rain}"
        )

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
        self.forecast.clear()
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
        self.view.set_current_glyph(current_code)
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
        cards = []
        for values in zip(days, codes, lows, highs, rain):
            day, code, low, high, precipitation = values
            try:
                day_label = datetime.fromisoformat(day).strftime("%a %d")
            except (TypeError, ValueError):
                day_label = str(day)
            try:
                code_value = int(code)
            except (TypeError, ValueError):
                code_value = None
            cards.append(ForecastDay(
                day=day_label,
                condition=_WEATHER_CODES.get(code_value, "Unknown"),
                low=self._forecast_number(low, unit),
                high=self._forecast_number(high, unit),
                rain=self._forecast_number(precipitation, "%"),
                glyph=forecast_glyph(code_value),
            ))
        self.forecast.set_days(cards)
        self.forecast.message.setText("Forecast supplied by Open-Meteo.")

    def _request_failed(self, error, request_id):
        if request_id != self._request_id:
            return
        self._reply = None
        self.refresh_button.setEnabled(True)
        self.status.setText("Weather unavailable")
        self.message.setText(str(error))
        self.condition.setText("Could not load weather data.")
        self.details.setText("Check the network and location, then refresh.")
        self.forecast.set_error("No forecast available. Check the connection, then refresh.")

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
