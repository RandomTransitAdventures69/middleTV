"""Regressions for Spotify Web API metadata plus Spotify Connect playback."""

import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TEST_DATA_DIRECTORY = tempfile.TemporaryDirectory(prefix="middletv-spotify-tests-")
os.environ.setdefault("MIDDLETV_DATA_DIR", _TEST_DATA_DIRECTORY.name)

from PySide6.QtCore import QByteArray, Qt  # noqa: E402
from PySide6.QtNetwork import QNetworkReply  # noqa: E402
from PySide6.QtWidgets import QApplication, QListWidgetItem  # noqa: E402

from apps.spotify.app import SCOPES, App as SpotifyApp  # noqa: E402
from core.api import APIIntegrations  # noqa: E402


def _app_with_token():
    with (
        mock.patch("apps.spotify.app.keyring", None),
        mock.patch("apps.spotify.app._load_tokens", return_value={"access_token": "tok"}),
        mock.patch("apps.spotify.app.QTimer.singleShot"),
    ):
        return SpotifyApp()


class ConnectHelperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def test_request_async_treats_empty_204_body_as_success(self):
        finished = {}

        class Signal:
            def connect(self, callback):
                finished["callback"] = callback

        reply = mock.Mock()
        reply.finished = Signal()
        reply.error.return_value = QNetworkReply.NetworkError.NoError
        reply.attribute.return_value = 204
        reply.readAll.return_value = QByteArray(b"")
        successes = []
        errors = []
        with (
            mock.patch.object(
                APIIntegrations, "_prepare",
                return_value=("https://example.test", {}, None),
            ),
            mock.patch("core.api.QNetworkAccessManager") as manager,
        ):
            manager.return_value.get.return_value = reply
            APIIntegrations().request_async(
                "example", on_success=successes.append, on_error=errors.append,
            )
        finished["callback"]()
        self.assertEqual(errors, [])
        self.assertEqual(successes, [{}])

    def test_scopes_include_connect_playback(self):
        self.assertIn("user-read-playback-state", SCOPES)
        self.assertIn("user-modify-playback-state", SCOPES)


class SpotifyConnectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = _app_with_token()

    def tearDown(self):
        self.window.close()

    def test_device_list_renders_ids_and_available_state(self):
        self.window._show_devices({"devices": [
            {"id": "living", "name": "Living Room", "type": "Speaker", "is_active": True},
            {"id": "phone", "name": "Phone", "type": "Phone", "is_active": False},
        ]})
        self.assertEqual(self.window.devices_list.count(), 2)
        self.assertEqual(
            self.window.devices_list.item(0).data(Qt.ItemDataRole.UserRole), "living"
        )
        self.assertIn("Active", self.window.devices_list.item(0).text())
        self.assertIn("2 device(s)", self.window.playback_status.text())

    def test_empty_device_list_gives_actionable_message(self):
        self.window._show_devices({"devices": []})
        self.assertEqual(self.window.devices_list.count(), 0)
        self.assertIn("Refresh Devices", self.window.playback_status.text())

    def test_selecting_device_transfers_playback_without_surprise_audio(self):
        self.window.devices = [{"id": "living", "name": "Living Room", "type": "Speaker"}]
        item = QListWidgetItem("Living Room")
        item.setData(Qt.ItemDataRole.UserRole, "living")
        with (
            mock.patch.object(self.window, "_api") as api,
            mock.patch.object(self.window, "refresh_playback") as refresh,
        ):
            self.window.select_device(item)
            args, kwargs = api.call_args
            self.assertEqual(args[0], "/me/player")
            self.assertEqual(kwargs["method"], "PUT")
            self.assertEqual(kwargs["body"], {"device_ids": ["living"], "play": False})
            self.window._device_selected()
        self.assertEqual(self.window.device_id, "living")
        self.assertIn("Living Room", self.window.playback_status.text())
        refresh.assert_called_once()

    def test_player_commands_target_the_selected_device(self):
        self.window.device_id = "living"
        with mock.patch.object(self.window, "_api") as api:
            self.window.pause()
            args, kwargs = api.call_args
            self.assertEqual(args[0], "/me/player/pause")
            self.assertEqual(args[1], {"device_id": "living"})
            self.assertEqual(kwargs["method"], "PUT")
            self.assertEqual(kwargs["on_error"], self.window._player_error)

    def test_play_selected_uses_uris_for_tracks_and_context_uri_for_collections(self):
        with mock.patch.object(self.window, "_player") as player:
            self.window._selected = {"type": "track", "item": {"uri": "spotify:track:1"}}
            self.window.play_selected()
            self.assertEqual(player.call_args.kwargs["body"], {"uris": ["spotify:track:1"]})

            self.window._selected = {"type": "playlist", "item": {"uri": "spotify:playlist:2"}}
            self.window.play_selected()
            self.assertEqual(
                player.call_args.kwargs["body"], {"context_uri": "spotify:playlist:2"}
            )

    def test_play_selected_requires_a_list_selection(self):
        with (
            mock.patch.object(self.window, "_player") as player,
            mock.patch("apps.spotify.app.QMessageBox.information") as info,
        ):
            self.window.play_selected()
        player.assert_not_called()
        info.assert_called_once()

    def test_transport_buttons_call_the_right_player_endpoints(self):
        with mock.patch.object(self.window, "_player") as player:
            self.window.resume()
            self.assertEqual(player.call_args.args[0], "/me/player/play")
            self.window.next_track()
            self.assertEqual(player.call_args.args[0], "/me/player/next")
            self.window.previous_track()
            self.assertEqual(player.call_args.args[0], "/me/player/previous")
            self.window.pause()
            self.assertEqual(player.call_args.args[0], "/me/player/pause")

    def test_volume_is_clamped_and_sent_as_a_query_parameter(self):
        with mock.patch.object(self.window, "_player") as player:
            self.window.set_volume(140)
            self.assertEqual(self.window.volume, 100)
            self.assertEqual(player.call_args.kwargs["params"], {"volume_percent": 100})
            self.window.set_volume(-20)
            self.assertEqual(self.window.volume, 0)
            self.assertEqual(player.call_args.kwargs["params"], {"volume_percent": 0})

    def test_playback_state_updates_status_and_active_device(self):
        self.window._show_playback({
            "is_playing": True,
            "device": {"id": "living", "name": "Living Room", "volume_percent": 42},
            "item": {"name": "Song", "artists": [{"name": "Artist"}]},
        })
        self.assertEqual(self.window.device_id, "living")
        self.assertEqual(self.window.volume, 42)
        status = self.window.playback_status.text()
        self.assertIn("Playing on Living Room", status)
        self.assertIn("42%", status)
        self.assertIn("Song — Artist", status)

    def test_show_item_remembers_selection_for_playback(self):
        item = QListWidgetItem("Track")
        item.setData(
            Qt.ItemDataRole.UserRole,
            {"type": "track", "item": {"name": "Song", "uri": "spotify:track:1"}},
        )
        self.window.show_item(item)
        self.assertEqual(self.window._selected["type"], "track")
        self.assertIn("Play Selected", self.window.details.toPlainText())

    def test_access_token_refresh_preserves_refresh_token_and_runs_callback(self):
        self.window.tokens = {"access_token": "old", "refresh_token": "refresh-token"}
        completed = []
        with (
            mock.patch(
                "apps.spotify.app.profile_config",
                return_value={"spotify_client_id": "client-id"},
            ),
            mock.patch("apps.spotify.app._save_tokens") as save,
            mock.patch.object(
                self.window.api,
                "request_async",
                side_effect=lambda *args, **kwargs: kwargs["on_success"](
                    {"access_token": "new", "expires_in": 3600}
                ),
            ) as request,
        ):
            self.window._refresh_access_token(on_complete=lambda: completed.append(True))

        request.assert_called_once()
        body = request.call_args.kwargs["body"].decode()
        self.assertIn("grant_type=refresh_token", body)
        self.assertIn("client_id=client-id", body)
        self.assertEqual(self.window.tokens["access_token"], "new")
        self.assertEqual(self.window.tokens["refresh_token"], "refresh-token")
        self.assertGreater(self.window.tokens["expires_at"], 0)
        save.assert_called_once()
        self.assertEqual(completed, [True])

    def test_failed_token_refresh_keeps_stored_token_and_runs_callback(self):
        self.window.tokens = {"access_token": "old", "refresh_token": "refresh-token"}
        completed = []
        with (
            mock.patch(
                "apps.spotify.app.profile_config",
                return_value={"spotify_client_id": "client-id"},
            ),
            mock.patch.object(
                self.window.api,
                "request_async",
                side_effect=lambda *args, **kwargs: kwargs["on_error"]("expired"),
            ),
        ):
            self.window._refresh_access_token(on_complete=lambda: completed.append(True))

        self.assertEqual(self.window.tokens["access_token"], "old")
        self.assertEqual(self.window.last_token_refresh_error["message"], "expired")
        self.assertEqual(completed, [True])


if __name__ == "__main__":
    unittest.main()
