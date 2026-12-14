"""TV-first Flight Tracker layout, navigation and data fidelity regressions."""

import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TEST_DATA = tempfile.TemporaryDirectory(prefix="middletv-flight-tv-tests-")
os.environ.setdefault("MIDDLETV_DATA_DIR", _TEST_DATA.name)
os.environ.setdefault("MIDDLETV_CONFIG_DIR", _TEST_DATA.name)

from PySide6.QtCore import Qt, Signal  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from apps.flight_tracker.app import App  # noqa: E402
from apps.flight_tracker.ui import FlightGrid  # noqa: E402
from core.flight_tracker import normalize_aircraft  # noqa: E402


LOCATION = {"latitude": 40.0, "longitude": -73.0, "city": "Testville", "state": ""}

PAYLOAD = {"aircraft": [
    {
        "hex": "abc123", "flight": "  TEST123 ", "lat": 40.1, "lon": -73.8,
        "alt_baro": 32000, "gs": 410, "track": 275, "t": "A320",
        "r": "N123AB", "category": "A3",
    },
    {
        "hex": "def456", "flight": "SAMPLE2", "lat": 40.2, "lon": -73.9,
        "alt_baro": "ground", "gs": 12, "track": 90,
    },
]}


class _FakeMapPage:
    def __init__(self):
        self.scripts = []

    def runJavaScript(self, script):
        self.scripts.append(script)


class _FakeMapSettings:
    def setAttribute(self, *_args):
        return None


class FakeMapView(QWidget):
    """Stand-in for QWebEngineView so tests never need a renderer."""

    loadFinished = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.html = []
        self._page = _FakeMapPage()

    def settings(self):
        return _FakeMapSettings()

    def page(self):
        return self._page

    def setHtml(self, html, base_url=None):
        self.html.append((html, base_url))


class FlightTrackerTVUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def setUp(self):
        self.requests = []

        def capture_request(_api, service, path="", **kwargs):
            self.requests.append((service, path, kwargs))
            return mock.Mock()

        self.patches = [
            mock.patch("apps.flight_tracker.app.QWebEngineView", new=FakeMapView),
            mock.patch("apps.flight_tracker.app.load_location", return_value=dict(LOCATION)),
            mock.patch(
                "core.api.APIIntegrations.request_async", new=capture_request,
            ),
        ]
        for patcher in self.patches:
            patcher.start()
        self.window = App()
        self.window.show()
        self.qapp.processEvents()

    def tearDown(self):
        self.window.close()
        self.qapp.processEvents()
        for patcher in reversed(self.patches):
            patcher.stop()

    def _load_payload(self, payload=PAYLOAD):
        self.requests[-1][2]["on_success"](payload)
        self.qapp.processEvents()

    def test_tv_shell_has_sidebar_pages_and_large_controls(self):
        window = self.window
        self.assertEqual(
            [key for key, _, _ in window.sidebar.sections],
            ["nearby", "map", "settings"],
        )
        self.assertIs(window.stack.currentWidget(), window.browse_page)
        self.assertEqual(window.shelf.objectName(), "flightShelf")
        self.assertIsInstance(window.flights, FlightGrid)
        self.assertIs(window.map_container.parent(), window.map_page.map_holder)
        for widget in (
            window.search, window.radius, window.refresh_button,
            window.location_button, window.sidebar.buttons["nearby"],
        ):
            self.assertGreaterEqual(widget.minimumHeight(), 56)
            self.assertEqual(widget.focusPolicy(), Qt.FocusPolicy.StrongFocus)
        self.assertEqual(window.search.objectName(), "flightSearch")
        self.assertEqual(window.radius.objectName(), "flightRadius")

    def test_cards_show_only_api_supplied_values(self):
        self._load_payload()
        cards = self.window.shelf.cards
        expected = normalize_aircraft(PAYLOAD)
        self.assertEqual(len(cards), len(expected))
        self.assertEqual(cards[0].entry.aircraft, expected[0])
        self.assertEqual(cards[1].entry.aircraft, expected[1])

        self.assertEqual(cards[0].title.text(), "TEST123")
        self.assertEqual(cards[0].code.text(), "ABC123 · A320")
        self.assertEqual(cards[0].altitude.text(), "32,000 ft")
        self.assertEqual(cards[0].speed.text(), "410 kt")
        self.assertEqual(cards[0].track.text(), "Track 275°")
        self.assertEqual(cards[0].state.text(), "Airborne")
        self.assertEqual(cards[1].state.text(), "On ground")
        self.assertEqual(cards[1].altitude.text(), "Ground")
        for card in cards:
            self.assertEqual(card.focusPolicy(), Qt.FocusPolicy.StrongFocus)
            self.assertGreaterEqual(card.minimumHeight(), 200)
            self.assertNotIn("INVENTED", " ".join([
                card.title.text(), card.code.text(), card.state.text(),
                card.altitude.text(), card.speed.text(), card.track.text(),
            ]))

    def test_filter_and_empty_error_states_use_explicit_messages(self):
        self._load_payload()
        window = self.window
        window.search.setText("n123ab")
        self.assertEqual(len(window.shelf.cards), 1)
        self.assertEqual(window.shelf.cards[0].entry.callsign, "TEST123")

        window.search.setText("not-a-real-flight")
        self.assertEqual(window.shelf.cards, [])
        self.assertEqual(
            window.shelf.empty_label.text(), "No aircraft match this filter."
        )
        window.search.clear()
        self.assertEqual(len(window.shelf.cards), 2)

        window.aircraft = []
        window._flight_error("network unavailable", window._request_id)
        self.assertEqual(window.status.text(), "Flight data unavailable")
        self.assertEqual(
            window.shelf.empty_label.text(),
            "No live aircraft data is available. Check the network and refresh.",
        )
        self.assertTrue(window.refresh_button.isEnabled())

    def test_card_arrows_move_focus_and_enter_opens_detail(self):
        self._load_payload()
        shelf = self.window.shelf
        shelf.focus_card(0)
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Right)
        self.assertIs(QApplication.focusWidget(), shelf.cards[1])
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Left)
        self.assertIs(QApplication.focusWidget(), shelf.cards[0])
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Up)
        self.assertIs(QApplication.focusWidget(), self.window.search)
        QTest.keyClick(self.window.search, Qt.Key.Key_Down)
        self.assertIs(QApplication.focusWidget(), shelf.cards[0])

        QTest.keyClick(shelf.cards[0], Qt.Key.Key_Return)
        self.assertIs(self.window.stack.currentWidget(), self.window.detail_page)
        self.assertTrue(self.window.handle_back())
        self.assertIs(self.window.stack.currentWidget(), self.window.browse_page)

    def test_detail_and_map_bridge_keep_source_values(self):
        self._load_payload()
        card = self.window.shelf.cards[0]
        card.activated.emit(card.entry)
        detail = self.window.detail_page.details.text()
        self.assertIn("TEST123 · ABC123", detail)
        self.assertIn("Position: 40.1000, -73.8000", detail)
        self.assertIn("Altitude: 32,000 ft", detail)
        self.assertIn("Speed: 410 kt", detail)
        self.assertIn("Track: 275°", detail)
        self.assertIn("Aircraft: A320", detail)
        self.assertIn("Registration: N123AB", detail)

        self.window.map_ready = True
        QTest.mouseClick(self.window.detail_page.map_button, Qt.MouseButton.LeftButton)
        self.assertIs(self.window.stack.currentWidget(), self.window.map_page)
        scripts = self.window.map.page().scripts
        self.assertTrue(any(script.startswith("updateFlights(") for script in scripts))
        bridge = " ".join(scripts)
        self.assertIn("TEST123", bridge)
        self.assertIn("ABC123", bridge)
        self.assertIn("40.1,-73.8", bridge)
        self.assertNotIn("INVENTED", bridge)
        self.assertTrue(self.window.handle_back())

    def test_radius_and_refresh_keep_live_request_behavior(self):
        window = self.window
        service, path, _ = self.requests[-1]
        self.assertEqual(service, "adsb_lol")
        self.assertTrue(path.endswith("lat/40.0/lon/-73.0/dist/50"))

        window.radius.setCurrentIndex(window.radius.findData(100))
        self.assertTrue(self.requests[-1][1].endswith("/dist/100"))
        self.assertFalse(window.refresh_button.isEnabled())
        self.assertEqual(window.status.text(), "Fetching live aircraft…")

        stale_request = self.requests[-1][2]
        window._request_id += 1
        stale_request["on_success"](PAYLOAD)
        self.assertEqual(window.shelf.cards, [])

        fresh_request = self.requests[-1][2]
        window._request_id -= 1
        fresh_request["on_success"](PAYLOAD)
        self.assertTrue(window.refresh_button.isEnabled())
        self.assertEqual(window.status.text(), "Live data updated")
        self.assertIn("2 aircraft · 100 NM", window.count_label.text())

    def test_gamepad_hook_returns_none_when_unhandled(self):
        self._load_payload()
        window = self.window
        window.shelf.focus_card(0)
        self.assertTrue(window.handle_gamepad_action("next_section"))
        self.assertIs(QApplication.focusWidget(), window.shelf.cards[1])
        self.assertIsNone(window.handle_gamepad_action("secondary"))
        self.assertIsNone(window.handle_gamepad_action("unknown"))


if __name__ == "__main__":
    unittest.main()
