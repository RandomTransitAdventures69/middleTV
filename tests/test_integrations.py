import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.api import APIIntegrationError, APIIntegrations, Service
from core.media import is_media_source
from core.package_managers import CATALOG, PackageManager
from core.tailscale import TailscaleClient, TailscaleError
from core.ui_customization import (
    CustomizationError, export_customization, factory_customization,
    import_customization, save_customization, validate_customization,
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
        with mock.patch("core.tailscale.shutil.which", return_value=None):
            client = TailscaleClient()
            self.assertFalse(client.status().installed)
            with self.assertRaisesRegex(TailscaleError, "Install Tailscale"):
                client.connect()


class MediaAndPackageTests(unittest.TestCase):
    def test_common_local_media_playlists_and_network_streams_are_supported(self):
        self.assertTrue(is_media_source("movie.mkv"))
        self.assertTrue(is_media_source("playlist.m3u"))
        self.assertTrue(is_media_source("https://media.example/live.m3u8"))
        self.assertTrue(is_media_source("rtsp://media.example/stream"))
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


class CustomizationTests(unittest.TestCase):
    def test_factory_configuration_validates_and_round_trips(self):
        data = validate_customization(factory_customization())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ui.json"
            export_customization(path, data)
            self.assertEqual(import_customization(path), data)

    def test_unknown_modules_and_incomplete_tile_lists_are_rejected(self):
        data = factory_customization()
        data["home_tiles"][0]["module"] = "apps.unknown.app"
        with self.assertRaisesRegex(CustomizationError, "unknown app"):
            validate_customization(data)
        data = factory_customization()
        data["home_tiles"].pop()
        with self.assertRaisesRegex(CustomizationError, "each installed"):
            validate_customization(data)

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


if __name__ == "__main__":
    unittest.main()
