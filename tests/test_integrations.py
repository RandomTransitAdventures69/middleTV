import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from core.api import APIIntegrationError, APIIntegrations, Service
from core.flight_tracker import FlightTrackerError, load_location, normalize_aircraft
from core.gamepad import GamepadController, _uses_sdl_controller_api, controller_status
from core.media import is_media_source
from core.media_servers import (
    MediaServerConfigError, load_media_servers, normalize_server_url, save_media_servers,
)
from core.network_shares import NetworkShareError, parse_smb_share
from core.package_managers import CATALOG, PackageManager
from core.storage import _is_usb_device_path
from core.tailscale import TailscaleClient, TailscaleError
from core.ui_scale import scale_stylesheet, ui_scale_factor
from core.ui_customization import (
    CustomizationError, export_customization, factory_customization,
    import_customization, load_customization, save_customization, validate_customization,
)


class APIIntegrationTests(unittest.TestCase):
    def test_api_credential_is_read_from_config_and_http_errors_are_clear(self):
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = b'{"ok": true}'
        integration = APIIntegrations()
        integration.register("example", Service("https://example.test/api", "example_token", "token"))
        with (
            mock.patch("core.api.load_config", return_value={"example_token": "private"}),
            mock.patch("core.api.urllib.request.urlopen", return_value=response) as urlopen,
        ):
            self.assertEqual(integration.request_json("example", "status"), {"ok": True})
        self.assertIn("token=private", urlopen.call_args.args[0].full_url)

    def test_unknown_service_is_rejected(self):
        with self.assertRaisesRegex(APIIntegrationError, "Unknown API integration"):
            APIIntegrations().request_json("missing")

    def test_form_encoded_token_request_body_is_preserved(self):
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = b'{"access_token": "saved"}'
        integration = APIIntegrations()
        integration.register("token", Service("https://accounts.example.test/token"))
        with mock.patch("core.api.urllib.request.urlopen", return_value=response) as urlopen:
            result = integration.request_json(
                "token",
                method="POST",
                body=b"grant_type=authorization_code",
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
        self.assertEqual(result["access_token"], "saved")
        request = urlopen.call_args.args[0]
        self.assertEqual(request.data, b"grant_type=authorization_code")
        self.assertEqual(request.get_header("Content-type"), "application/x-www-form-urlencoded")


class TailscaleTests(unittest.TestCase):
    def test_status_parses_current_device_and_peers(self):
        payload = {
            "BackendState": "Running",
            "CurrentTailnet": {"Name": "example.ts.net"},
            "Self": {"HostName": "living-room", "DNSName": "living-room.example.ts.net.", "TailscaleIPs": ["100.64.0.2"]},
            "Peer": {"node-key": {"HostName": "laptop", "DNSName": "laptop.example.ts.net.", "TailscaleIPs": ["100.64.0.3"], "Online": True, "OS": "macOS"}},
        }
        client = TailscaleClient("/usr/bin/tailscale")
        with mock.patch(
            "core.tailscale.subprocess.run",
            return_value=mock.Mock(returncode=0, stdout=json.dumps(payload), stderr=""),
        ):
            status = client.status()
        self.assertTrue(status.connected)
        self.assertEqual(status.tailnet, "example.ts.net")
        self.assertEqual(status.devices[0]["name"], "laptop.example.ts.net")
        self.assertTrue(status.devices[0]["online"])

    def test_missing_cli_is_reported_without_invoking_a_command(self):
        with (
            mock.patch("core.tailscale.find_tailscale", return_value=None),
            mock.patch("core.tailscale.subprocess.run") as run,
        ):
            client = TailscaleClient()
            self.assertFalse(client.status().installed)
            with self.assertRaisesRegex(TailscaleError, "Install Tailscale"):
                client.connect()
            run.assert_not_called()


class GamepadTests(unittest.TestCase):
    def test_macos_uses_joystick_fallback_instead_of_sdl_controller_api(self):
        with mock.patch("core.gamepad.platform.system", return_value="Darwin"):
            self.assertFalse(_uses_sdl_controller_api())
        with mock.patch("core.gamepad.platform.system", return_value="Linux"):
            self.assertTrue(_uses_sdl_controller_api())

    def test_status_counts_sdl_controllers_and_joysticks(self):
        controller = SimpleNamespace(
            available=True, error="", joysticks=[object()], controllers=[object(), object()],
        )
        self.assertEqual(controller_status(controller), "3 controller(s) detected")

    def test_close_survives_unavailable_pygame_module(self):
        joystick = mock.Mock()
        joystick.quit.side_effect = RuntimeError("device already removed")
        controller = SimpleNamespace(
            timer=mock.Mock(),
            pygame=None,
            controller_api=None,
            joysticks=[joystick],
            controllers=[],
        )
        GamepadController.close(controller)
        joystick.quit.assert_called_once_with()


class MediaAndPackageTests(unittest.TestCase):
    def test_common_local_media_playlists_and_network_streams_are_supported(self):
        self.assertTrue(is_media_source("movie.mkv"))
        self.assertTrue(is_media_source("playlist.m3u"))
        self.assertTrue(is_media_source("https://media.example/live.m3u8"))
        self.assertTrue(is_media_source("rtsp://media.example/stream"))
        self.assertTrue(is_media_source(r"C:\Videos\movie.mkv"))
        self.assertFalse(is_media_source("document.pdf"))
        self.assertFalse(is_media_source("ftp://media.example/file"))

    def test_package_commands_are_allow_listed_and_authorized(self):
        manager = PackageManager("apt")
        vlc = next(app for app in CATALOG if app.name == "VLC")
        with mock.patch("core.package_managers.shutil.which", return_value="/usr/bin/pkexec"):
            command = manager.command("install", vlc)
        self.assertEqual(command, ["pkexec", "apt-get", "install", "-y", "vlc"])
        self.assertNotIn("shell", command)
        with self.assertRaises(ValueError):
            manager.command("update", vlc)

    def test_unsupported_package_manager_does_not_create_command(self):
        vlc = next(app for app in CATALOG if app.name == "VLC")
        self.assertIsNone(PackageManager("unknown").command("install", vlc))

    def test_homebrew_uses_cask_for_gui_apps(self):
        manager = PackageManager("brew")
        vlc = next(app for app in CATALOG if app.name == "VLC")
        ffmpeg = next(app for app in CATALOG if app.name == "FFmpeg")
        self.assertEqual(manager.command("install", vlc), ["brew", "install", "--cask", "vlc"])
        self.assertEqual(manager.command("install", ffmpeg), ["brew", "install", "ffmpeg"])

    def test_server_urls_are_validated_and_normalized(self):
        self.assertEqual(normalize_server_url("media.local:8096/"), "http://media.local:8096")
        for value in ("", "ftp://server", "http://user:pass@server", "http://server:bad"):
            with self.subTest(value=value), self.assertRaises(MediaServerConfigError):
                normalize_server_url(value)

    def test_media_server_configuration_round_trips_atomically(self):
        data = {
            "servers": {
                "living_room": {
                    "name": "Living Room",
                    "type": "Jellyfin",
                    "url": "media.local:8096/",
                },
            },
            "active_server": "living_room",
            "primary_server": "living_room",
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "media_servers.json"
            save_media_servers(data, path)
            saved = load_media_servers(path)
        self.assertEqual(saved["servers"]["living_room"]["url"], "http://media.local:8096")
        self.assertEqual(saved["active_server"], "living_room")

    def test_smb_shares_are_safe_and_normalized_without_credentials(self):
        share = parse_smb_share(r"\\nas.local\Videos")
        self.assertEqual(share.url, "smb://nas.local/Videos")
        self.assertEqual(share.windows_path, r"\\nas.local\Videos")
        for value in ("smb://user:password@nas.local/Videos", "smb://nas.local/../secret"):
            with self.subTest(value=value), self.assertRaises(NetworkShareError):
                parse_smb_share(value)

    def test_usb_detection_excludes_non_usb_sysfs_devices(self):
        self.assertTrue(_is_usb_device_path("/sys/devices/pci/usb1/1-2/block/sdb"))
        self.assertFalse(_is_usb_device_path("/sys/devices/pci/ata1/host0/block/sda"))

    def test_scale_setting_scales_stylesheet_metrics(self):
        self.assertEqual(ui_scale_factor({"ui_scale": "90%"}), 0.9)
        self.assertEqual(
            scale_stylesheet("font-size: 20px; padding: 10px;", 0.9),
            "font-size: 18px; padding: 9px;",
        )

    def test_flight_data_is_normalized_and_invalid_positions_are_discarded(self):
        flights = normalize_aircraft({
            "aircraft": [
                {
                    "hex": "abc123", "flight": "  TEST123 ", "lat": 40.1, "lon": -73.8,
                    "alt_baro": 32000, "gs": 410.4, "track": 271.7,
                    "t": "B738", "r": "N123AB",
                },
                {"hex": "badpos", "lat": 100, "lon": 0},
                {"hex": "missing"},
            ],
        })
        self.assertEqual(len(flights), 1)
        self.assertEqual(flights[0]["icao"], "ABC123")
        self.assertEqual(flights[0]["callsign"], "TEST123")
        self.assertEqual(flights[0]["altitude"], 32000)
        self.assertEqual(flights[0]["speed"], 410)

    def test_flight_location_requires_finite_geographic_coordinates(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "location.json"
            with self.assertRaisesRegex(FlightTrackerError, "Set a location"):
                load_location(path)
            path.write_text('{"latitude": 91, "longitude": 0}', encoding="utf-8")
            with self.assertRaisesRegex(FlightTrackerError, "outside the valid range"):
                load_location(path)
            path.write_text('{"latitude": 40, "longitude": -74, "city": "Example"}', encoding="utf-8")
            self.assertEqual(load_location(path)["city"], "Example")

    def test_flight_service_rejects_unexpected_payloads(self):
        for payload in (None, [], {}, {"aircraft": {}}):
            with self.subTest(payload=payload), self.assertRaisesRegex(
                FlightTrackerError, "unexpected response",
            ):
                normalize_aircraft(payload)


class CustomizationTests(unittest.TestCase):
    def test_factory_configuration_validates_and_round_trips(self):
        data = validate_customization(factory_customization())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ui.json"
            export_customization(path, data)
            self.assertEqual(import_customization(path), data)

    def test_removed_modules_are_dropped_and_missing_tiles_are_restored(self):
        defaults = factory_customization()
        default_modules = {tile["module"] for tile in defaults["home_tiles"]}
        data = factory_customization()
        data["home_tiles"][0]["module"] = "apps.unknown.app"
        validated = validate_customization(data)
        self.assertEqual(
            {tile["module"] for tile in validated["home_tiles"]},
            default_modules,
        )
        self.assertNotIn(
            "apps.unknown.app",
            {tile["module"] for tile in validated["home_tiles"]},
        )
        data = factory_customization()
        data["home_tiles"].pop()
        self.assertEqual(
            {tile["module"] for tile in validate_customization(data)["home_tiles"]},
            default_modules,
        )

    def test_apply_persists_theme_wallpaper_accent_and_tile_order(self):
        data = factory_customization()
        data["theme"] = "aero"
        data["wallpaper"] = "/tmp/wallpaper.jpg"
        data["accent_color"] = "#123456"
        data["home_tiles"].reverse()
        with (
            mock.patch("core.ui_customization.load_config", return_value={"keep": "existing"}),
            mock.patch("core.ui_customization.save_config") as save,
        ):
            save_customization(data)
        written = save.call_args.args[0]
        self.assertEqual(written["ui_theme"], "aero")
        self.assertEqual(written["wallpaper"], "/tmp/wallpaper.jpg")
        self.assertEqual(written["accent_color"], "#123456")
        self.assertEqual(written["home_tiles"], data["home_tiles"])
        self.assertEqual(written["keep"], "existing")

    def test_invalid_document_shows_all_catalog_apps_over_hidden_cached_tiles(self):
        with tempfile.TemporaryDirectory() as directory:
            config_dir = Path(directory)
            (config_dir / "apps.json").write_text(json.dumps([
                {"name": "Clock", "module": "apps.clock.app"},
                {"name": "Weather", "module": "apps.weather.app"},
            ]), encoding="utf-8")
            (config_dir / "you eye.json").write_text("{invalid", encoding="utf-8")
            saved = {
                "ui_customization_version": 1,
                "ui_theme": "aero",
                "wallpaper": "",
                "accent_color": "#123456",
                "home_tiles": [
                    {"module": "apps.clock.app", "visible": False, "size": "large"},
                    {"module": "apps.removed.app", "visible": True, "size": "small"},
                ],
            }
            with (
                mock.patch("core.ui_customization.CONFIG_DIR", config_dir),
                mock.patch("core.ui_customization.load_config", return_value=saved),
            ):
                result = load_customization()

        self.assertEqual(
            result["home_tiles"],
            [
                {"module": "apps.clock.app", "visible": True, "size": "medium"},
                {"module": "apps.weather.app", "visible": True, "size": "medium"},
            ],
        )


if __name__ == "__main__":
    unittest.main()
