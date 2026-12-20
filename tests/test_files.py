"""Regression tests for Files behaviour kept intact by the TV layout."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from PySide6.QtWidgets import QApplication

from apps.files.app import App as FilesApp


class FilesBehaviourTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def test_failed_replace_restores_original_destination(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "example.txt"
            target.write_text("partial replacement", encoding="utf-8")
            backup_dir = Path(tempfile.mkdtemp(prefix="middletv-replace-", dir=directory))
            (backup_dir / target.name).write_text("original", encoding="utf-8")

            FilesApp._finish_replace(
                SimpleNamespace(), target, backup_dir, OSError("copy failed")
            )

            self.assertEqual(target.read_text(encoding="utf-8"), "original")
            self.assertFalse(backup_dir.exists())

    def test_unmount_only_navigates_home_for_the_unmounted_drive(self):
        fake = SimpleNamespace(
            _unmount_path="/Volumes/Other",
            current_path=Path.home() / "Videos",
            set_directory=mock.Mock(),
            refresh_volumes=mock.Mock(),
            unmount_process=SimpleNamespace(readAllStandardOutput=lambda: b""),
        )
        with mock.patch("apps.files.app.show_warning"), mock.patch("apps.files.app.show_info"), mock.patch("apps.files.app.ask_yes_no", return_value=False):
            FilesApp._unmount_finished(fake, 0, 0)
        fake.set_directory.assert_not_called()


if __name__ == "__main__":
    unittest.main()
