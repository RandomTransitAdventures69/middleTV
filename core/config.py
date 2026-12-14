import json
import logging
import os
from copy import deepcopy
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _config_dir():
    """Return the writable configuration directory for this runtime.

    Installed Mode always uses the application's own config directory. The
    live Developer Mode child gets an explicit ``MIDDLETV_CONFIG_DIR`` inside
    its temporary data tree, so every module that imports ``CONFIG_DIR`` is
    isolated without a second implementation of the OS.
    """
    override = os.environ.get("MIDDLETV_CONFIG_DIR")
    path = Path(override).expanduser() if override else BASE_DIR / "config"
    path.mkdir(parents=True, exist_ok=True)
    return path


CONFIG_DIR = _config_dir()
logger = logging.getLogger(__name__)

DEFAULT_CONFIG = {
    "wallpaper": "",
    "theme": "dark",
    "ui_theme": "modern",
    "accent_color": "#3fa9ff",
    "fullscreen": True,
    "volume": 75,
    "language": "en-US",
    "youtube_api_key": "",
    "spotify_client_id": "",
    "primary_media_server": "",
}

DEFAULT_SETTINGS = {
    "region": "United States",
    "time_zone": "Local",
    "automatic_updates": False,
    "resolution": "Auto",
    "refresh_rate": "Auto",
    "ui_scale": "100%",
    "connection": "Automatic",
    "ip_address": "Automatic",
    "dns": "Automatic",
    "tailscale": False,
    "keyboard": True,
    "hdmi_cec": False,
    "usb_remote": True,
    "bluetooth_remote": False,
    "kiosk_escape": "Ctrl+Shift+Esc",
    "web_interface": False,
    "web_port": "3000",
    "remote_access": False,
    "random_facts": True,
    "notifications_enabled": True,
    "screensaver_enabled": False,
    "screensaver_idle_minutes": 10,
    "startup_check_installation": True,
    "remember_last_profile": True,
    "show_profile_selector_on_startup": False,
}


def _merge(default, data):
    result = deepcopy(default)
    if isinstance(data, dict):
        for key, value in data.items():
            if isinstance(value, dict) and isinstance(result.get(key), dict):
                result[key] = _merge(result[key], value)
            else:
                result[key] = value
    return result


def _load(path, default):
    if not path.exists():
        _save(path, default)
        return deepcopy(default)
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return deepcopy(default)
    return _merge(default, data)


def _save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4)
    os.replace(tmp, path)


def _load_persisted_document(filename, default, scope):
    path = CONFIG_DIR / filename
    from core.database import Database

    database = Database()
    stored, source = database.read_settings_document(scope)
    if not path.exists():
        data = _merge(default, stored if stored is not None else default)
        _save(path, data)
        database.write_settings_document(scope, data, str(path), path.stat().st_mtime_ns)
        return data
    try:
        file_data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        if stored is None:
            logger.warning("Cannot load %s and no SQLite copy exists: %s", path, error)
            return deepcopy(default)
        logger.warning("Restoring invalid configuration file %s from SQLite: %s", path, error)
        data = _merge(default, stored)
        _save(path, data)
        database.write_settings_document(scope, data, str(path), path.stat().st_mtime_ns)
        return data
    data = _merge(default, file_data)
    mtime_ns = path.stat().st_mtime_ns
    source_matches = (
        isinstance(source, dict)
        and source.get("path") == str(path)
        and source.get("mtime_ns") == mtime_ns
    )
    if stored is not None and source_matches:
        return _merge(default, stored)
    database.write_settings_document(scope, data, str(path), mtime_ns)
    return data


def _save_persisted_document(filename, data, default, scope):
    path = CONFIG_DIR / filename
    merged = _merge(default, data)
    _save(path, merged)
    from core.database import Database

    Database().write_settings_document(
        scope, merged, str(path), path.stat().st_mtime_ns,
    )


def load_config():
    data = _load_persisted_document("config.json", DEFAULT_CONFIG, "global_config")
    # The validated UI document is authoritative for appearance across every
    # app. Import it lazily to keep the persistence layer independent at module
    # load time; the document reader itself never calls load_config.
    try:
        from core.ui_customization import load_customization_document

        customization = load_customization_document()
    except Exception as error:
        logger.warning("Could not load the UI customization document: %s", error)
        customization = None
    if customization is not None:
        data.update({
            "ui_theme": customization["theme"],
            "wallpaper": customization["wallpaper"],
            "accent_color": customization["accent_color"],
            "home_tiles": customization["home_tiles"],
            "ui_customization_version": customization["schema_version"],
        })
    return data


def save_config(data):
    _save_persisted_document("config.json", data, DEFAULT_CONFIG, "global_config")


def load_settings():
    return _load_persisted_document("settings.json", DEFAULT_SETTINGS, "global_settings")


def save_settings(data):
    _save_persisted_document("settings.json", data, DEFAULT_SETTINGS, "global_settings")


def load_json(path, default):
    path = Path(path)
    if not path.exists():
        return deepcopy(default)
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return deepcopy(default)


def save_json(path, data):
    _save(Path(path), data)
