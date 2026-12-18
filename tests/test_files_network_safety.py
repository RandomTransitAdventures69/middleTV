"""Network-storage and app-level safeguards for the Files application."""

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QProcess  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from apps.files import app as files_app_module  # noqa: E402
from apps.files.app import App as FilesApp  # noqa: E402
from core.network_shares import (  # noqa: E402
    NetworkShareError,
    parse_network_share,
    parse_nfs_share,
)


class NetworkShareValidationTests(unittest.TestCase):
    def test_smb_nfs_and_invalid_addresses(self):
        smb = parse_network_share(r"\\nas.local\Videos")
        self.assertEqual(smb.scheme, "smb")
        self.assertEqual(smb.url, "smb://nas.local/Videos")
        self.assertEqual(smb.windows_path, r"\\nas.local\Videos")

        nfs = parse_network_share("nfs://nas.local/export/media")
        self.assertEqual(nfs.scheme, "nfs")
        self.assertEqual(nfs.url, "nfs://nas.local/export/media")
        self.assertEqual(parse_network_share("nas.local:/export").scheme, "nfs")
        self.assertEqual(parse_nfs_share("nfs://nas.local/media").share, "media")

        for value in (
            "smb://user:password@nas.local/Videos",
            "nfs://nas.local/../secret",
            "http://nas.local/share",
            "ftp://nas.local/share",
            "smb://nas.local/share?cmd=delete",
        ):
            with self.subTest(value=value), self.assertRaises(NetworkShareError):
                parse_network_share(value)


class FilesNetworkSafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="middletv-files-net-tests-")
        self.root = Path(self.temp.name)
        (self.root / "alpha.txt").write_text("a" * 5, encoding="utf-8")
        (self.root / "large.txt").write_text("b" * 5000, encoding="utf-8")
        (self.root / ".hidden.txt").write_text("hidden", encoding="utf-8")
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

    def _card_named(self, name):
        for card in self.window.shelf.cards:
            if card.item.name == name:
                return card
        self.fail(f"No card named {name!r}")

    def test_invalid_share_never_starts_a_mount(self):
        with mock.patch.object(files_app_module, "QMessageBox") as dialog, mock.patch.object(
            self.window.share_process, "start"
        ) as start:
            self.window._connect_network_share("http://server/share")
        start.assert_not_called()
        self.assertIsNone(self.window.pending_share)
        dialog.warning.assert_called()

    def test_nfs_share_browses_mounted_folder(self):
        with mock.patch.object(files_app_module.platform, "system", return_value="Darwin"), \
             mock.patch.object(
                 files_app_module.QDesktopServices, "openUrl", return_value=True
             ), \
             mock.patch.object(files_app_module, "QMessageBox"), \
             mock.patch.object(
                 self.window, "_network_mount_candidates", return_value=[self.root]
             ):
            self.window._connect_network_share("nfs://server/export")
        self.assertEqual(self.window.current_path, self.root.resolve())
        self.assertEqual(self.window._network_path, str(self.root))
        self.assertIsNone(self.window.pending_share)

    def test_mount_helper_failure_and_timeout_are_reported(self):
        with mock.patch.object(files_app_module.platform, "system", return_value="Linux"), \
             mock.patch.object(files_app_module.shutil, "which", return_value="/usr/bin/gio"), \
             mock.patch.object(self.window.share_process, "start"), \
             mock.patch.object(files_app_module, "QMessageBox") as dialog:
            self.window._connect_network_share("smb://server/share")
            self.assertTrue(self.window._mount_watchdog.isActive())
            self.window._share_mount_timeout()
        self.assertIsNone(self.window.pending_share)
        self.assertFalse(self.window._mount_watchdog.isActive())
        dialog.warning.assert_called()

        self.window.pending_share = SimpleNamespace(scheme="smb", url="smb://server/share")
        with mock.patch.object(
            self.window.share_process, "readAllStandardOutput", return_value=b"permission denied"
        ), mock.patch.object(files_app_module, "QMessageBox") as dialog:
            self.window._share_mount_finished(1, 0)
        dialog.warning.assert_called()
        self.assertIn("denied", str(dialog.warning.call_args))

    def test_disconnected_network_share_returns_home_with_warning(self):
        mount = self.root / "Mount"
        mount.mkdir()
        self.window._network_path = str(mount)
        self.window.current_path = mount.resolve()
        mount.rmdir()  # the share disappears while Files is browsing it
        with mock.patch.object(files_app_module, "QMessageBox") as dialog:
            self.window._check_network_disconnect()
        self.assertEqual(self.window.current_path, Path.home().resolve())
        dialog.warning.assert_called()

        # Reappearing shares reset the warning latch and keep the user's folder.
        mount.mkdir()
        self.window._network_path = str(mount)
        self.window.current_path = mount.resolve()
        with mock.patch.object(files_app_module, "QMessageBox") as dialog:
            self.window._check_network_disconnect()
        dialog.warning.assert_not_called()
        self.assertEqual(self.window.current_path, mount.resolve())

    def test_delete_confirmation_is_explicit_and_honest(self):
        self._card_named("alpha.txt").setFocus()
        with mock.patch.object(
            files_app_module.QMessageBox, "question",
            return_value=files_app_module.QMessageBox.StandardButton.No,
        ):
            self.window.delete_selected()
        self.assertTrue((self.root / "alpha.txt").exists())

        with mock.patch.object(
            files_app_module.QMessageBox, "question",
            return_value=files_app_module.QMessageBox.StandardButton.Yes,
        ) as question:
            self.window.delete_selected()
        self.assertFalse((self.root / "alpha.txt").exists())
        text = str(question.call_args)
        self.assertIn("Permanently delete", text)
        self.assertIn("cannot be undone", text)

    def test_sort_hidden_and_pagination_controls_work(self):
        self.window.bar.sort_combo.setCurrentIndex(1)  # size
        self.qapp.processEvents()
        names = [card.item.name for card in self.window.shelf.cards]
        self.assertLess(names.index("alpha.txt"), names.index("large.txt"))

        self.window.bar.desc_button.click()
        self.qapp.processEvents()
        names = [card.item.name for card in self.window.shelf.cards]
        self.assertGreater(names.index("alpha.txt"), names.index("large.txt"))

        self.window.bar.hidden_button.click()
        self.qapp.processEvents()
        self.assertIn(".hidden.txt", [card.item.name for card in self.window.shelf.cards])

        self.window.bar.sort_combo.setCurrentIndex(0)
        self.window._listing_limit = 2
        self.window._populate_cards()
        self.assertTrue(self.window.bar.more_button.isEnabled())
        first_page = [card.item.name for card in self.window.shelf.cards]
        self.window.bar.more_button.click()
        self.qapp.processEvents()
        second_page = [card.item.name for card in self.window.shelf.cards]
        self.assertEqual(len(first_page), 2)
        self.assertFalse(set(first_page) & set(second_page))

    def test_failed_transfer_reports_error_and_restores_controls(self):
        self._card_named("alpha.txt").setFocus()
        destination = self.root / "Destination"
        destination.mkdir()
        with mock.patch.object(
            files_app_module.QFileDialog, "getExistingDirectory", return_value=str(destination)
        ), mock.patch.object(
            files_app_module, "copy_entry", side_effect=files_app_module.FileOperationError("denied")
        ), mock.patch.object(files_app_module, "QMessageBox") as dialog:
            self.window.copy_selected()
        dialog.warning.assert_called()
        self.assertIn("denied", self.window.shelf.message.text())
        self.assertFalse(self.window.bar.cancel_button.isEnabled())

    def test_cancel_during_operation_is_forwarded(self):
        self._card_named("large.txt").setFocus()
        destination = self.root / "Destination"
        destination.mkdir()
        cancelled = []

        def fake_copy(source, folder, **kwargs):
            self.window.bar.cancel_button.click()  # user cancels mid-transfer
            cancelled.append(kwargs["should_cancel"]())
            raise files_app_module.TransferCancelled()

        with mock.patch.object(
            files_app_module.QFileDialog, "getExistingDirectory", return_value=str(destination)
        ), mock.patch.object(files_app_module, "QMessageBox"), mock.patch.object(
            files_app_module, "copy_entry", side_effect=fake_copy,
        ):
            self.window.copy_selected()
        self.assertEqual(cancelled, [True])
        self.assertFalse(self.window.bar.cancel_button.isEnabled())


if __name__ == "__main__":
    unittest.main()
