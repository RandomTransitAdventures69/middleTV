import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TEST_DATA_DIRECTORY = tempfile.TemporaryDirectory(prefix="middletv-about-tests-")
os.environ.setdefault("MIDDLETV_DATA_DIR", _TEST_DATA_DIRECTORY.name)

from PySide6.QtWidgets import QApplication

from core.licenses import get_third_party_licenses
from core.system_info import format_bytes, get_system_info
from core.version import (
    DEFAULT_BUILD,
    DEFAULT_CHANNEL,
    DEFAULT_COMMIT,
    DEFAULT_VERSION,
    get_full_version_string,
    get_version_info,
)

from apps.about.app import App


class VersionTests(unittest.TestCase):
    def test_version_info_has_required_keys(self):
        info = get_version_info()
        for key in (
            "version", "build", "channel", "commit", "dirty",
            "is_release", "is_dev", "source",
        ):
            self.assertIn(key, key and info, f"missing version key: {key}")

    def test_version_info_types(self):
        info = get_version_info()
        self.assertIsInstance(info["version"], str)
        self.assertIsInstance(info["build"], str)
        self.assertIsInstance(info["channel"], str)
        self.assertIsInstance(info["commit"], str)
        self.assertIsInstance(info["dirty"], bool)
        self.assertIsInstance(info["is_release"], bool)
        self.assertIsInstance(info["is_dev"], bool)

    def test_version_not_hardcoded_stale(self):
        info = get_version_info()
        # The old About screen hardcoded "Version 1.0". The reported version
        # must come from the actual build, never that stale literal.
        self.assertNotEqual(info["version"], "1.0")
        self.assertNotEqual(info["version"], DEFAULT_VERSION)
        self.assertNotEqual(info["version"], "unknown")

    def test_full_version_string(self):
        string = get_full_version_string()
        self.assertIsInstance(string, str)
        self.assertTrue(string)

    def test_release_and_dev_are_mutually_exclusive(self):
        info = get_version_info()
        self.assertEqual(info["is_release"], not info["is_dev"])

    def test_unknown_when_no_build_metadata(self):
        with mock.patch("core.version._read_release_meta", return_value=None), \
                mock.patch("core.version._git_describe", return_value=None):
            info = get_version_info()
        self.assertEqual(info["version"], DEFAULT_VERSION)
        self.assertEqual(info["build"], DEFAULT_BUILD)
        self.assertEqual(info["channel"], DEFAULT_CHANNEL)
        self.assertEqual(info["commit"], DEFAULT_COMMIT)
        self.assertEqual(info["source"], "unknown")
        self.assertTrue(info["is_dev"])

    def test_malformed_release_meta_falls_back_to_git(self):
        with mock.patch("core.version._read_release_meta", return_value="not-a-dict"), \
                mock.patch("core.version._git_describe", return_value="v1.2.3"):
            info = get_version_info()
        self.assertEqual(info["source"], "git")
        self.assertEqual(info["version"], "v1.2.3")

    def test_release_meta_takes_precedence(self):
        meta = {
            "version": "9.9.9", "build": "0", "channel": "release",
            "commit": "abc1234", "dirty": False,
        }
        with mock.patch("core.version._read_release_meta", return_value=meta):
            info = get_version_info()
        self.assertEqual(info["version"], "9.9.9")
        self.assertEqual(info["source"], "release_meta")
        self.assertTrue(info["is_release"])


class SystemInfoRobustnessTests(unittest.TestCase):
    def test_system_info_degrades_without_psutil(self):
        with mock.patch("core.system_info.psutil", None):
            system = get_system_info()
        # Must still return a complete, well-formed snapshot (no crash).
        self.assertIn("operating_system", system)
        self.assertIn("hardware", system)
        self.assertIn("storage", system)
        self.assertIn("network", system)
        self.assertIn("runtime", system)

    def test_format_bytes_negative_is_unknown(self):
        self.assertEqual(format_bytes(-1), "unknown")
        self.assertEqual(format_bytes("garbage"), "unknown")


class SystemInfoTests(unittest.TestCase):
    def test_system_info_sections(self):
        system = get_system_info()
        for section in (
            "operating_system", "hardware", "memory", "storage",
            "network", "runtime",
        ):
            self.assertIn(section, system)

    def test_operating_system_is_real(self):
        os_info = get_system_info()["operating_system"]
        self.assertIsInstance(os_info["name"], str)
        self.assertIsInstance(os_info["release"], str)
        self.assertIsInstance(os_info["kernel"], str)
        self.assertIsInstance(os_info["version"], str)
        # Values must come from the platform, not placeholders.
        self.assertNotEqual(os_info["name"], "unknown")
        self.assertNotEqual(os_info["release"], "unknown")

    def test_hardware_not_hardcoded(self):
        hw = get_system_info()["hardware"]
        self.assertIsInstance(hw["model"], str)
        self.assertIsInstance(hw["processor"], str)
        self.assertIsInstance(hw["architecture"], str)
        self.assertNotEqual(hw["model"], "unknown")

    def test_memory_human_readable(self):
        mem = get_system_info()["memory"]
        self.assertIsInstance(mem["total_human"], str)
        self.assertTrue(mem["total_human"])
        self.assertNotEqual(mem["total_human"], "unknown")
        # The byte value is an int; the human string is what we format-check.
        self.assertIsInstance(mem["total"], (int, float))

    def test_format_bytes(self):
        self.assertEqual(format_bytes(0), "0 B")
        self.assertEqual(format_bytes(1024), "1.00 KiB")
        self.assertEqual(format_bytes(1024 ** 3), "1.00 GiB")
        self.assertEqual(format_bytes(None), "unknown")

    def test_storage_structure(self):
        drives = get_system_info()["storage"]
        self.assertIsInstance(drives, list)
        self.assertGreaterEqual(len(drives), 1)
        for drive in drives:
            for key in ("mount", "total", "used", "free", "total_human", "used_human", "free_human"):
                self.assertIn(key, drive)
            self.assertGreater(drive["total"], 0)

    def test_network_structure(self):
        net = get_system_info()["network"]
        self.assertIsInstance(net["hostname"], str)
        self.assertIsInstance(net["fqdn"], str)
        self.assertIsInstance(net["interfaces"], list)
        self.assertNotEqual(net["hostname"], "unknown")

    def test_runtime_structure(self):
        rt = get_system_info()["runtime"]
        self.assertIsInstance(rt["python"], str)
        self.assertIsInstance(rt["implementation"], str)
        self.assertIsInstance(rt["executable"], str)
        self.assertNotEqual(rt["python"], "unknown")


class LicenseTests(unittest.TestCase):
    def test_licenses_structure(self):
        licenses = get_third_party_licenses()
        self.assertIsInstance(licenses, list)
        # PySide6 is a hard dependency and should be present.
        self.assertGreaterEqual(len(licenses), 1)
        for entry in licenses:
            self.assertIn("name", entry)
            self.assertIn("version", entry)
            self.assertIn("license", entry)
            self.assertIsInstance(entry["name"], str)
            self.assertIsInstance(entry["license"], str)
            # Never overclaim compliance: missing licenses are reported as-is,
            # never as a claimed approved license.
            self.assertNotEqual(entry["license"], "Approved")

    def test_pyside6_present(self):
        names = {entry["name"].lower() for entry in get_third_party_licenses()}
        self.assertIn("pyside6", names)


class AboutAppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt_app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = App()

    def tearDown(self):
        self.window.close()

    def test_app_instantiates(self):
        self.assertIsInstance(self.window, App)
        self.assertEqual(self.window.windowTitle(), "About - MiddleTV")

    def test_version_label_is_real(self):
        from PySide6.QtWidgets import QLabel
        label = self.window.findChild(QLabel, "aboutVersion")
        self.assertIsNotNone(label)
        text = label.text()
        self.assertTrue(text)
        self.assertNotEqual(text, "Version 1.0")
        self.assertNotEqual(text, "1.0")

    def test_back_button_present(self):
        from PySide6.QtWidgets import QPushButton
        button = self.window.findChild(QPushButton, "aboutBack")
        self.assertIsNotNone(button)

    def test_handle_back_closes(self):
        self.assertTrue(self.window.handle_back())
