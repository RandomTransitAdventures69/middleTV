import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TEST_DATA_DIRECTORY = tempfile.TemporaryDirectory(prefix="middletv-weather-tests-")
os.environ.setdefault("MIDDLETV_DATA_DIR", _TEST_DATA_DIRECTORY.name)

from PySide6.QtWidgets import QApplication

from apps.weather.app import App
from core.database import Database


class _Profile:
    def __init__(self, profile_id):
        self.profile_id = profile_id

    def get_active_id(self):
        return self.profile_id


class WeatherAppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt_app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.database = Database(Path(self.temporary.name) / "weather.sqlite3")
        self.requests = []

        def capture_request(_api, service, path="", **kwargs):
            self.requests.append((service, path, kwargs))
            return None

        self.request_patch = mock.patch(
            "core.api.APIIntegrations.request_async", new=capture_request,
        )
        self.request_patch.start()
        self.window = App(database=self.database)

    def tearDown(self):
        self.window.close()
        self.request_patch.stop()
        self.temporary.cleanup()

    def test_saved_city_is_per_profile_and_used_for_geocoding(self):
        self.database.set_setting("weather_location", "Berlin", profile_id="default")
        self.database.set_setting("weather_location", "Oslo", profile_id="child")
        self.window.close()
        self.requests.clear()
        self.window = App(profile_manager=_Profile("child"), database=self.database)

        self.assertEqual(self.window.location, "Oslo")
        self.assertEqual(len(self.requests), 1)
        service, path, request = self.requests[0]
        self.assertEqual((service, path), ("open_meteo_geocoding", "search"))
        self.assertEqual(request["params"]["name"], "Oslo")

    def test_geocoding_then_forecast_render_live_weather_values(self):
        self.window.city_input.setText("Reykjavik")
        self.window.save_location()
        self.assertEqual(
            self.database.get_setting("weather_location", profile_id="default"),
            "Reykjavik",
        )
        self.assertEqual(len(self.requests), 1)
        self.requests[0][2]["on_success"]({
            "results": [{
                "name": "Reykjavik",
                "country": "Iceland",
                "latitude": 64.1466,
                "longitude": -21.9426,
            }],
        })

        self.assertEqual(len(self.requests), 2)
        self.assertEqual(self.requests[1][0], "open_meteo_forecast")
        self.assertEqual(self.requests[1][2]["params"]["forecast_days"], 7)
        self.requests[1][2]["on_success"]({
            "current": {
                "temperature_2m": 8,
                "apparent_temperature": 5,
                "relative_humidity_2m": 72,
                "wind_speed_10m": 14,
                "weather_code": 3,
            },
            "current_units": {
                "temperature_2m": "°C",
                "wind_speed_10m": "km/h",
            },
            "daily": {
                "time": [
                    "2026-11-15", "2026-11-16", "2026-11-17", "2026-11-18",
                    "2026-11-19", "2026-11-20", "2026-11-21",
                ],
                "weather_code": [3, 0, 61, 2, 45, 1, 0],
                "temperature_2m_min": [2, 1, 3, 2, 0, 1, 2],
                "temperature_2m_max": [7, 8, 6, 9, 5, 8, 9],
                "precipitation_probability_max": [15, 0, 70, 20, 10, 5, 0],
            },
        })

        self.assertEqual(self.window.temperature.text(), "8°C")
        self.assertEqual(self.window.condition.text(), "Overcast")
        self.assertEqual(len(self.window.forecast.cards), 7)
        first = self.window.forecast.cards[0]
        self.assertEqual(first.day_label.text(), "Sun 15")
        self.assertEqual(first.condition_label.text(), "Overcast")
        self.assertEqual(first.temps_label.text(), "2°C  /  7°C")
        self.assertEqual(first.rain_label.text(), "15% rain")
        self.assertRegex(self.window.status.text(), re.compile(r"^Updated \d{2}:\d{2}$"))
        self.assertTrue(self.window.refresh_button.isEnabled())

    def test_network_failure_is_shown_and_refresh_can_be_retried(self):
        self.window.city_input.setText("No network")
        self.window.save_location()
        self.requests[0][2]["on_error"]("network unavailable")

        self.assertEqual(self.window.status.text(), "Weather unavailable")
        self.assertIn("network unavailable", self.window.message.text())
        self.assertTrue(self.window.refresh_button.isEnabled())
        self.window.refresh()
        self.assertEqual(len(self.requests), 2)

    def test_unknown_city_has_a_useful_message(self):
        self.window.city_input.setText("Not a real place")
        self.window.save_location()
        self.requests[0][2]["on_success"]({"results": []})

        self.assertEqual(self.window.status.text(), "Weather unavailable")
        self.assertIn("No matching place", self.window.message.text())
        self.assertTrue(self.window.refresh_button.isEnabled())

    def test_malformed_forecast_data_is_reported_instead_of_crashing(self):
        self.window.city_input.setText("Reykjavik")
        self.window.save_location()
        request_id = self.window._request_id
        self.window._forecast_received({"current": {}, "current_units": None}, request_id)

        self.assertEqual(self.window.status.text(), "Weather unavailable")
        self.assertIn("incomplete data", self.window.message.text())
        self.assertTrue(self.window.refresh_button.isEnabled())

    def test_null_precipitation_does_not_discard_the_forecast(self):
        self.window.city_input.setText("Reykjavik")
        self.window.save_location()
        self.requests[0][2]["on_success"]({
            "results": [{
                "name": "Reykjavik",
                "country": "Iceland",
                "latitude": 64.1466,
                "longitude": -21.9426,
            }],
        })
        request_id = self.window._request_id
        self.window._forecast_received({
            "current": {
                "temperature_2m": 8,
                "apparent_temperature": 5,
                "relative_humidity_2m": 72,
                "wind_speed_10m": 14,
                "weather_code": 3,
            },
            "current_units": {
                "temperature_2m": "°C",
                "wind_speed_10m": "km/h",
            },
            "daily": {
                "time": ["2026-11-17", "2026-11-18"],
                "weather_code": [3, 0],
                "temperature_2m_min": [2, 1],
                "temperature_2m_max": [7, 8],
                "precipitation_probability_max": [None, 10],
            },
        }, request_id)

        self.assertEqual(len(self.window.forecast.cards), 2)
        self.assertEqual(self.window.forecast.cards[0].rain_label.text(), "N/A rain")
        self.assertEqual(self.window.forecast.cards[1].rain_label.text(), "10% rain")
        self.assertRegex(self.window.status.text(), re.compile(r"^Updated \d{2}:\d{2}$"))


if __name__ == "__main__":
    unittest.main()
