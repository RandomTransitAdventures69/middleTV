"""Wallpaper reliability and profile/persistence tests."""

import tempfile
import unittest
from pathlib import Path

os_qpa = "offscreen"
import os
os.environ.setdefault("QT_QPA_PLATFORM", os_qpa)

from PySide6.QtWidgets import QApplication

from core.wallpaper import (
    SUPPORTED_SUFFIXES,
    load_wallpaper,
    resolve_wallpaper,
    wallpaper_fallback,
)


class WallpaperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_supported_format_set_and_theme_fallback(self):
        self.assertIn(".png", SUPPORTED_SUFFIXES)
        self.assertIn(".svg", SUPPORTED_SUFFIXES)
        self.assertTrue(wallpaper_fallback("terminal").endswith("default-terminal.svg"))
        self.assertTrue(wallpaper_fallback("modern").endswith("default-modern.svg"))

    def test_missing_and_corrupt_selection_falls_back(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            corrupt = root / "corrupt.png"
            corrupt.write_bytes(b"not an image")
            config = {"wallpaper": str(corrupt), "ui_theme": "modern"}
            resolved = resolve_wallpaper(profile={"wallpaper": str(root / "missing.jpg")}, config=config)
            self.assertEqual(resolved, str(corrupt))

            pixmap = load_wallpaper(corrupt, fallback=wallpaper_fallback("modern"))
            self.assertFalse(pixmap.isNull())
            self.assertGreater(pixmap.width(), 0)
            self.assertGreater(pixmap.height(), 0)

    def test_profile_wallpaper_precedence_and_profile_switch(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = root / "first.jpg"
            second = root / "second.jpg"
            first.write_bytes(b"")
            second.write_bytes(b"")
            config = {"wallpaper": str(first), "ui_theme": "modern"}
            self.assertEqual(
                resolve_wallpaper(profile={"wallpaper": str(second)}, config=config),
                str(second),
            )
            self.assertEqual(
                resolve_wallpaper(profile={"wallpaper": ""}, config=config),
                str(first),
            )

    def test_missing_profile_and_config_use_theme_fallback(self):
        config = {"wallpaper": "/missing/wallpaper.png", "ui_theme": "terminal"}
        resolved = resolve_wallpaper(profile={"wallpaper": "/missing/profile.png"}, config=config)
        self.assertTrue(resolved.endswith("default-terminal.svg"))


if __name__ == "__main__":
    unittest.main()
