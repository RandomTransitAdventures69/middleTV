"""TV-first Files layout, navigation and preserved filesystem behaviour."""

import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileSystemModel  # noqa: E402

from apps.files import app as files_app_module  # noqa: E402
from apps.files.app import App as FilesApp  # noqa: E402
from apps.files.ui import DetailPanel, FileCard  # noqa: E402


class FilesTVUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="middletv-files-ui-tests-")
        self.root = Path(self.temp.name)
        (self.root / "alpha.txt").write_text("hello", encoding="utf-8")
        (self.root / "movie.mp3").write_bytes(b"audio")
        (self.root / "Sub").mkdir()
        (self.root / "Sub" / "nested.txt").write_text("nested", encoding="utf-8")

        self.start_patch = mock.patch.object(files_app_module, "START_PATH", self.root)
        self.volumes_patch = mock.patch.object(
            files_app_module, "removable_volumes", return_value=[]
        )
        self.start_patch.start()
        self.volumes_patch.start()
        self.window = FilesApp()
        self.window.show()
        self.qapp.processEvents()

    def tearDown(self):
        self.window.close()
        self.qapp.processEvents()
        self.volumes_patch.stop()
        self.start_patch.stop()
        self.temp.cleanup()

    def _card(self, name):
        for card in self.window.shelf.cards:
            if card.item.name == name:
                return card
        self.fail(f"No real card for {name!r}: {[c.item.name for c in self.window.shelf.cards]}")

    def test_tv_shell_has_sidebar_breadcrumb_cards_and_detail_panel(self):
        self.assertEqual(
            [key for key, _, _ in self.window.sidebar.sections],
            ["browse", "actions", "drives", "playback", "shares"],
        )
        self.assertIs(self.window.stack.currentWidget(), self.window.browse_page)
        self.assertIsInstance(self.window.model, QFileSystemModel)
        self.assertEqual(
            [card.item.name for card in self.window.shelf.cards],
            ["alpha.txt", "movie.mp3", "Sub"],
        )
        self.assertEqual(self.window.path_label.text(), str(self.root))
        self.assertIsInstance(self.window.detail, DetailPanel)
        self.assertTrue(all(isinstance(card, FileCard) for card in self.window.shelf.cards))
        self.assertGreaterEqual(min(card.sizeHint().width() for card in self.window.shelf.cards), 200)
        self.assertEqual(
            self.window.shelf.scroll.focusPolicy(), Qt.FocusPolicy.NoFocus
        )

    def test_card_data_comes_from_real_filesystem(self):
        path = self.root / "alpha.txt"
        card = self._card("alpha.txt")
        card.setFocus()
        self.qapp.processEvents()

        modified = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
        self.assertEqual(card.item.path, str(path))
        self.assertIn(f"{path.stat().st_size:,} bytes", card.meta_label.text())
        self.assertIn("text/plain", card.meta_label.text())
        detail = self.window.detail_label.text()
        self.assertIn("alpha.txt —", detail)
        self.assertIn(f"{path.stat().st_size:,} bytes", detail)
        self.assertIn(modified, detail)

    def test_arrows_route_from_cards_to_actions_and_back(self):
        self.window.shelf.focus_card(0)
        first = QApplication.focusWidget()
        self.assertIs(first, self.window.shelf.cards[0])

        QTest.keyClick(first, Qt.Key.Key_Right)
        self.assertIs(QApplication.focusWidget(), self.window.shelf.cards[1])

        QApplication.focusWidget().navigation.emit(Qt.Key.Key_Down)
        self.assertIn(QApplication.focusWidget(), self.window.detail.actions.values())

        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Up)
        self.assertIs(QApplication.focusWidget(), self.window.shelf.cards[1])

    def test_enter_opens_folder_and_back_navigates_up(self):
        folder = self._card("Sub")
        folder.setFocus()
        QTest.keyClick(folder, Qt.Key.Key_Return)
        self.qapp.processEvents()

        self.assertEqual(self.window.current_path, (self.root / "Sub").resolve())
        self.assertEqual([card.item.name for card in self.window.shelf.cards], ["nested.txt"])
        self.assertTrue(self.window.handle_back())
        self.assertEqual(self.window.current_path, self.root.resolve())

    def test_backspace_deletes_in_fields_and_navigates_on_cards(self):
        self.window.location.setText("/tmp/change")
        self.window.location.setFocus()
        QTest.keyClick(self.window.location, Qt.Key.Key_Backspace)
        self.assertEqual(self.window.location.text(), "/tmp/chang")

        self.window.set_directory(self.root / "Sub")
        self.qapp.processEvents()
        card = self.window.shelf.cards[0]
        card.setFocus()
        QTest.keyClick(card, Qt.Key.Key_Backspace)
        self.qapp.processEvents()
        self.assertEqual(self.window.current_path, self.root.resolve())

    def test_search_uses_real_names_and_clear_restores_cards(self):
        self.window.search.setText("alpha")
        self.window.apply_search()
        self.qapp.processEvents()
        self.assertEqual([card.item.name for card in self.window.shelf.cards], ["alpha.txt"])

        self.window.clear_search()
        self.qapp.processEvents()
        self.assertEqual(
            [card.item.name for card in self.window.shelf.cards],
            ["alpha.txt", "movie.mp3", "Sub"],
        )

    def test_copy_selected_preserves_file_operation(self):
        destination = self.root / "Sub"
        self._card("alpha.txt").setFocus()
        with mock.patch.object(
            files_app_module.QFileDialog,
            "getExistingDirectory",
            return_value=str(destination),
        ), mock.patch.object(files_app_module, "show_warning"):
            self.window.copy_selected()

        self.assertEqual((destination / "alpha.txt").read_bytes(), b"hello")
        self.assertTrue((self.root / "alpha.txt").exists())

    def test_playback_uses_selected_real_media_file(self):
        player = mock.Mock()
        player.executable = "/usr/bin/vlc"
        self.window.player = player
        self._card("movie.mp3").setFocus()

        self.window.play_selected()
        player.play.assert_called_once_with(self.root / "movie.mp3")
        self.assertIn("Playing with VLC:", self.window.detail_label.text())

        self.window.pause_playback()
        self.window.stop_playback()
        player.control.assert_called_once_with("pause")
        player.stop.assert_called()

    def test_drive_cards_use_real_volume_data(self):
        volume_root = self.root / "USB"
        volume_root.mkdir()
        (volume_root / "drive.txt").write_text("drive", encoding="utf-8")
        volume = SimpleNamespace(
            name="TestUSB", path=str(volume_root.resolve()),
            filesystem="exfat", bytes_available=2 * 1024 ** 3,
        )
        with mock.patch.object(
            files_app_module, "removable_volumes", return_value=[volume]
        ), mock.patch.object(
            files_app_module, "unmount_command", return_value=["umount"]
        ):
            self.window.refresh_volumes()
            self.assertEqual(self.window.volume_combo.count(), 2)
            self.assertIn("TestUSB", self.window.volume_combo.itemText(1))
            self.assertIn("1 USB drive(s) mounted", self.window.drive_label.text())
            self.assertFalse(self.window.eject_button.isEnabled())
            self.window.volume_combo.setCurrentIndex(1)
            self.assertIn(str(volume_root), self.window.drive_label.text())
            self.assertTrue(self.window.eject_button.isEnabled())

        self.assertEqual(self.window.current_path, volume_root.resolve())
        self.assertEqual([card.item.name for card in self.window.shelf.cards], ["drive.txt"])

    def test_shares_page_shows_only_saved_config_entries(self):
        with mock.patch.object(
            files_app_module, "load_config",
            return_value={"network_shares": [
                {"name": "Media", "url": "smb://server/media"},
                {"name": "ignored", "url": 123},
            ]},
        ):
            self.window.manage_network_shares()

        self.assertIs(self.window.stack.currentWidget(), self.window.shares_page)
        self.assertEqual(
            [button.text() for button in self.window.shares_page.share_buttons], ["Media"]
        )
        self.assertEqual(
            self.window.shares_page.current_url(), "smb://server/media"
        )

    def test_gamepad_hook_leaves_unhandled_actions_to_fallback(self):
        self.assertIsNone(self.window.handle_gamepad_action("unknown"))
        self.window.shelf.focus_card(0)
        self.assertTrue(self.window.handle_gamepad_action("next_section"))


if __name__ == "__main__":
    unittest.main()
