import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.config import CONFIG_DIR as PROJECT_CONFIG_DIR
from core.ui_customization import (
    CUSTOMIZATION_FILENAME,
    factory_customization,
    load_customization,
    save_customization,
    update_customization,
)


class CustomizationDocumentTests(unittest.TestCase):
    def test_missing_document_shows_every_catalog_app_even_with_hidden_cached_tiles(self):
        catalog = [
            {"name": "Clock", "module": "apps.clock.app"},
            {"name": "Spotify", "module": "apps.spotify.app"},
            {"name": "Installed App", "module": "apps.installed.app"},
        ]
        cached_config = {
            "ui_customization_version": 1,
            "home_tiles": [
                {"module": "apps.clock.app", "visible": False, "size": "small"},
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            config_dir = Path(directory)
            (config_dir / "apps.json").write_text(
                json.dumps(catalog), encoding="utf-8",
            )
            with (
                mock.patch("core.ui_customization.CONFIG_DIR", config_dir),
                mock.patch("core.ui_customization.load_config", return_value=cached_config),
            ):
                result = load_customization()

        self.assertEqual(
            result["home_tiles"],
            [
                {"module": app["module"], "visible": True, "size": "medium"}
                for app in catalog
            ],
        )

    def test_apply_writes_the_runtime_document_and_loads_it_first(self):
        data = factory_customization()
        data["theme"] = "terminal"
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            (directory / "apps.json").write_text(
                (PROJECT_CONFIG_DIR / "apps.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            with (
                mock.patch("core.ui_customization.CONFIG_DIR", directory),
                mock.patch("core.ui_customization.load_config", return_value={}),
                mock.patch("core.ui_customization.save_config"),
            ):
                save_customization(data)
                self.assertTrue((directory / CUSTOMIZATION_FILENAME).exists())
                self.assertEqual(load_customization()["theme"], "terminal")

    def test_theme_update_persists_without_resetting_other_customization(self):
        data = factory_customization()
        data.update({"theme": "aero", "accent_color": "#123456"})
        data["home_tiles"][0]["size"] = "large"
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            (directory / "apps.json").write_text(
                (PROJECT_CONFIG_DIR / "apps.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            with (
                mock.patch("core.ui_customization.CONFIG_DIR", directory),
                mock.patch("core.ui_customization.load_config", return_value={}),
                mock.patch("core.ui_customization.save_config"),
            ):
                save_customization(data)
                update_customization(theme="terminal")
                loaded = load_customization()

        self.assertEqual(loaded["theme"], "terminal")
        self.assertEqual(loaded["accent_color"], "#123456")
        self.assertEqual(loaded["wallpaper"], data["wallpaper"])
        self.assertEqual(loaded["home_tiles"], data["home_tiles"])

    def test_invalid_runtime_document_falls_back_without_crashing(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            (directory / "apps.json").write_text(
                (PROJECT_CONFIG_DIR / "apps.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            (directory / CUSTOMIZATION_FILENAME).write_text("{invalid", encoding="utf-8")
            with (
                mock.patch("core.ui_customization.CONFIG_DIR", directory),
                mock.patch("core.ui_customization.load_config", return_value={}),
            ):
                self.assertEqual(load_customization()["theme"], "modern")


if __name__ == "__main__":
    unittest.main()
