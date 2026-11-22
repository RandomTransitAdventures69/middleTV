"""Shared location/status helpers for the first-run setup wizard."""

import json
import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)

OOBE_FILENAME = "oobe.json"


def oobe_config_path():
    """Return the writable path used for the OOBE completion marker."""
    override = os.environ.get("MIDDLETV_OOBE_CONFIG")
    if override:
        return Path(override)
    data_dir = os.environ.get("MIDDLETV_DATA_DIR")
    if data_dir:
        return Path(data_dir) / "config" / OOBE_FILENAME
    return Path(__file__).resolve().parent.parent / "config" / OOBE_FILENAME


def is_setup_complete(path=None):
    """True only when the saved OOBE document says setup finished."""
    target = Path(path) if path is not None else oobe_config_path()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return bool(data.get("setup_complete")) if isinstance(data, dict) else False
