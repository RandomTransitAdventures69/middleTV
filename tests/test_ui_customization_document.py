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
)


class CustomizationDocumentTests(unittest.TestCase):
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
