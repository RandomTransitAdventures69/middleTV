"""TV-first Weather layout and forecast navigation regressions."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TEST_DATA = tempfile.TemporaryDirectory(prefix="middletv-weather-ui-tests-")
os.environ.setdefault("MIDDLETV_DATA_DIR", _TEST_DATA.name)

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from apps.weather.app import App  # noqa: E402
from core.database import Database  # noqa: E402


FORECAST_PAYLOAD = {
    "current": {
        "temperature_2m": 21,
        "apparent_temperature": 19,
        "relative_humidity_2m": 54,
        "wind_speed_10m": 9,
        "weather_code": 0,
    },
    "current_units": {"temperature_2m": "°C", "wind_speed_10m": "km/h"},
    "daily": {
        "time": ["2026-11-23", "2026-11-24", "2026-11-25"],
        "weather_code": [0, 61, 99],
        "temperature_2m_min": [10, 9, 8],
        "temperature_2m_max": [22, 18, 15],
        "precipitation_probability_max": [0, 70, 90],
    },
}


class WeatherTVUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.database = Database(Path(self.temporary.name) / "weather.sqlite3")
        self.requests = []

        def capture_request(_api, service, path="", **kwargs):
            self.requests.append((service, path, kwargs))
            return None

        self.request_patch = mock.patch(
            "core.api.APIIntegrations.request_async", new=capture_request
        )
        self.request_patch.start()
        self.window = App(database=self.database)
        self.window.show()
        self.qapp.processEvents()

    def tearDown(self):
        self.window.close()
        self.qapp.processEvents()
        self.request_patch.stop()
        self.temporary.cleanup()

    def _load_forecast(self):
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
        self.requests[1][2]["on_success"](FORECAST_PAYLOAD)
        self.qapp.processEvents()

    def test_tv_layout_uses_large_forecast_cards(self):
        self._load_forecast()
        self.assertEqual(self.window.view.objectName(), "weatherView")
        self.assertEqual(self.window.forecast.objectName(), "weatherForecastShelf")
        self.assertEqual(len(self.window.forecast.cards), 3)
        for card in self.window.forecast.cards:
            self.assertEqual(card.objectName(), "weatherForecastCard")
            self.assertGreaterEqual(card.width(), 200)
            self.assertEqual(card.focusPolicy(), Qt.FocusPolicy.StrongFocus)
        self.assertEqual(self.window.view.glyph_label.text(), "☀")
        self.assertEqual(self.window.forecast.cards[1].glyph_label.text(), "☂")
        self.assertEqual(self.window.forecast.cards[2].glyph_label.text(), "⚡")

    def test_arrows_move_across_forecast_cards(self):
        self._load_forecast()
        shelf = self.window.forecast
        shelf.focus_card(0)
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Right)
        self.assertIs(QApplication.focusWidget(), shelf.cards[1])

        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Left)
        self.assertIs(QApplication.focusWidget(), shelf.cards[0])

        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Up)
        self.assertIs(QApplication.focusWidget(), self.window.refresh_button)

    def test_activating_a_card_shows_the_api_values(self):
        self._load_forecast()
        card = self.window.forecast.cards[1]
        QTest.keyClick(card, Qt.Key.Key_Return)
        details = self.window.details.text()
        self.assertIn("Tue 24", details)
        self.assertIn("Slight rain", details)
        self.assertIn("Low 9°C", details)
        self.assertIn("High 18°C", details)
        self.assertIn("Rain 70%", details)

    def test_failed_request_shows_explicit_empty_state(self):
        self.window.city_input.setText("No network")
        self.window.save_location()
        self.requests[0][2]["on_error"]("network unavailable")
        self.qapp.processEvents()

        self.assertEqual(self.window.status.text(), "Weather unavailable")
        self.assertEqual(self.window.forecast.cards, [])
        self.assertIn("No forecast available", self.window.forecast.empty_label.text())
        self.assertTrue(self.window.refresh_button.isEnabled())


if __name__ == "__main__":
    unittest.main()
