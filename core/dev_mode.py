"""Shared helpers for the hidden full-screen live-OS testing runtime.

Developer Mode is not a second UI.  The parent application launches this same
entry point again with ``--dev-runtime`` and an isolated data directory; the
child therefore constructs the same Launcher, themes, navigation and apps as
the installed OS.  Exiting the child returns to the parent instance.
"""

import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import QApplication

from core.config import BASE_DIR

logger = logging.getLogger(__name__)

DEV_ENV_FLAG = "MIDDLETV_DEV_RUNTIME"
DEV_ARG = "--dev-runtime"


def is_dev_runtime(argv=None):
    """True when this process is the isolated live-OS child runtime."""
    arguments = list(sys.argv if argv is None else argv)
    return DEV_ARG in arguments[1:] or os.environ.get(DEV_ENV_FLAG) == "1"


def _read_oobe_marker(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def create_isolated_data_dir():
    """Seed a temporary data tree that mirrors the installed installation."""
    root = Path(tempfile.mkdtemp(prefix="middletv-live-os-"))
    config_dir = root / "config"
    config_dir.mkdir(parents=True, exist_ok=True)

    source_config = BASE_DIR / "config"
    if source_config.exists():
        shutil.copytree(source_config, config_dir, dirs_exist_ok=True)

    source_profiles = BASE_DIR / "profiles"
    if source_profiles.exists():
        shutil.copytree(source_profiles, root / "profiles", dirs_exist_ok=True)

    # The live runtime must open the home screen, never first-run setup.
    marker = config_dir / "oobe.json"
    document = _read_oobe_marker(marker)
    document["setup_complete"] = True
    document["setup_skipped"] = True
    marker.write_text(json.dumps(document, indent=4), encoding="utf-8")

    try:
        from core.database import Database
        source_database = Database().path
    except Exception as error:  # a missing DB still yields a usable fresh profile
        logger.debug("Could not copy the production database: %s", error)
    else:
        if source_database.exists():
            shutil.copy2(source_database, root / source_database.name)

    return root


def launch_live_runtime():
    """Start the shared OS in an isolated full-screen child process."""
    data_dir = create_isolated_data_dir()
    environment = os.environ.copy()
    environment[DEV_ENV_FLAG] = "1"
    environment["MIDDLETV_DATA_DIR"] = str(data_dir)
    environment["MIDDLETV_CONFIG_DIR"] = str(data_dir / "config")

    if getattr(sys, "frozen", False):
        # In a bundled build sys.executable already starts MiddleTV.
        command = [sys.executable, DEV_ARG]
    else:
        entry = Path(sys.argv[0])
        if not entry.is_file():
            entry = BASE_DIR / "main.py"
        command = [sys.executable, str(entry), DEV_ARG]
    process = subprocess.Popen(command, env=environment, cwd=str(BASE_DIR))
    return process, data_dir


def configure_developer_window(window):
    """Remove all window chrome and cover the entire display."""
    window.setWindowFlags(
        Qt.FramelessWindowHint | Qt.Window | Qt.WindowStaysOnTopHint
    )
    window.setAttribute(Qt.WA_StyledBackground, True)

    screen = QApplication.primaryScreen()
    if screen is not None:
        window.setGeometry(screen.geometry())

    app = QApplication.instance()
    if app is not None:
        app._developer_mode = True
        if not getattr(app, "_developer_cursor_override", False):
            QApplication.setOverrideCursor(Qt.BlankCursor)
            app._developer_cursor_override = True
    return window


def restore_developer_cursor():
    """Undo the hidden-cursor override when leaving the live runtime."""
    app = QApplication.instance()
    if app is None or not getattr(app, "_developer_cursor_override", False):
        return
    QApplication.restoreOverrideCursor()
    app._developer_cursor_override = False


class DevModeExitFilter(QObject):
    """Keyboard shortcut that exits an active live-OS child runtime."""

    def eventFilter(self, obj, event):
        if (
            event.type() == QEvent.Type.KeyPress
            and event.key() in (Qt.Key_D, Qt.Key_Escape)
            and event.modifiers() == (Qt.ControlModifier | Qt.ShiftModifier)
        ):
            app = QApplication.instance()
            handler = getattr(app, "_exit_developer_mode", None)
            if callable(handler):
                return bool(handler())
        return False


class LiveRuntimeSession(QObject):
    """Track the child process and clean up its temporary data on exit."""

    def __init__(self, process, data_dir, on_exit=None, parent=None):
        super().__init__(parent)
        self.process = process
        self.data_dir = Path(data_dir)
        self.on_exit = on_exit
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._poll)
        self.timer.start(250)

    def _poll(self):
        returncode = self.process.poll()
        if returncode is None:
            return
        self.timer.stop()
        shutil.rmtree(self.data_dir, ignore_errors=True)
        if self.on_exit is not None:
            self.on_exit(returncode)
        self.deleteLater()
