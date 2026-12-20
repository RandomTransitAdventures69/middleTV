"""Versioned JSON schema shared by MiddleTV and its desktop customizer."""

import json
import logging
import re
from pathlib import Path

from core.config import BASE_DIR, CONFIG_DIR, load_config, save_config, save_json

SCHEMA_VERSION = 1
THEMES = {"modern", "aero", "terminal"}
TILE_SIZES = {"small", "medium", "large"}
# This is deliberately a data document, rather than executable customization.
# Keeping it in the writable configuration directory also makes developer-mode
# runtimes self-contained.
CUSTOMIZATION_FILENAME = "you eye.json"
DEFAULT_WALLPAPER = BASE_DIR / "wallpapers" / "default-modern.svg"


class CustomizationError(ValueError):
    pass


def _app_modules():
    try:
        data = json.loads((CONFIG_DIR / "apps.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CustomizationError(f"Could not read the MiddleTV application catalog: {error}") from error
    return [app["module"] for app in data if isinstance(app, dict) and isinstance(app.get("module"), str)]


def default_customization():
    config = load_config()
    accent = config.get("accent_color", "#3fa9ff")
    if not isinstance(accent, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", accent):
        accent = "#3fa9ff"
    return {
        "schema_version": SCHEMA_VERSION,
        "theme": config.get("ui_theme", "modern") if config.get("ui_theme") in THEMES else "modern",
        "wallpaper": config.get("wallpaper") or str(DEFAULT_WALLPAPER),
        "accent_color": accent,
        "home_tiles": [
            {"module": module, "visible": True, "size": "medium"}
            for module in _app_modules()
        ],
    }


def factory_customization():
    return {
        "schema_version": SCHEMA_VERSION,
        "theme": "modern",
        "wallpaper": str(DEFAULT_WALLPAPER),
        "accent_color": "#3fa9ff",
        "home_tiles": [
            {"module": module, "visible": True, "size": "medium"}
            for module in _app_modules()
        ],
    }


def _reconcile_saved_tiles(tiles, default_tiles):
    if not isinstance(tiles, list):
        raise CustomizationError("home_tiles must be an array.")
    modules = {tile["module"] for tile in default_tiles}
    reconciled = []
    seen = set()
    for index, tile in enumerate(tiles):
        if not isinstance(tile, dict) or set(tile) != {"module", "visible", "size"}:
            raise CustomizationError(
                f"Tile {index + 1} must contain exactly module, visible, and size."
            )
        module = tile["module"]
        if not isinstance(module, str):
            raise CustomizationError(f"Tile {index + 1} has an invalid app module.")
        if module not in modules:
            continue
        if module in seen:
            raise CustomizationError(f"App tile is listed more than once: {module}.")
        seen.add(module)
        reconciled.append(tile)
    reconciled.extend(
        tile for tile in default_tiles if tile["module"] not in seen
    )
    return reconciled


def validate_customization(data):
    if not isinstance(data, dict):
        raise CustomizationError("Configuration must be a JSON object.")
    if type(data.get("schema_version")) is not int or data["schema_version"] != SCHEMA_VERSION:
        raise CustomizationError(
            f"Unsupported configuration schema version: {data.get('schema_version')!r}; expected {SCHEMA_VERSION}."
        )
    expected = {"schema_version", "theme", "wallpaper", "accent_color", "home_tiles"}
    extra = set(data) - expected
    missing = expected - set(data)
    if missing or extra:
        parts = []
        if missing:
            parts.append("missing fields: " + ", ".join(sorted(missing)))
        if extra:
            parts.append("unknown fields: " + ", ".join(sorted(extra)))
        raise CustomizationError("Invalid configuration (" + "; ".join(parts) + ").")
    if not isinstance(data["theme"], str) or data["theme"] not in THEMES:
        raise CustomizationError(f"Unknown theme: {data['theme']!r}.")
    if not isinstance(data["wallpaper"], str) or len(data["wallpaper"]) > 4096:
        raise CustomizationError("Wallpaper must be a path string of at most 4096 characters.")
    if not isinstance(data["accent_color"], str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", data["accent_color"]):
        raise CustomizationError("Accent color must be a six-digit hexadecimal color such as #3fa9ff.")
    tiles = data["home_tiles"]
    if not isinstance(tiles, list):
        raise CustomizationError("home_tiles must be an array.")
    default_tiles = [{"module": module, "visible": True, "size": "medium"} for module in _app_modules()]
    modules = {tile["module"] for tile in default_tiles}
    seen = set()
    reconciled = []
    for index, tile in enumerate(tiles):
        if not isinstance(tile, dict) or set(tile) != {"module", "visible", "size"}:
            raise CustomizationError(f"Tile {index + 1} must contain exactly module, visible, and size.")
        module = tile["module"]
        if not isinstance(module, str):
            raise CustomizationError(f"Tile {index + 1} has an invalid app module.")
        if module not in modules:
            # Removed/unknown app entries are dropped so old configs still load.
            continue
        if module in seen:
            raise CustomizationError(f"App tile is listed more than once: {module}.")
        seen.add(module)
        if not isinstance(tile["visible"], bool):
            raise CustomizationError(f"Tile {module} visible must be true or false.")
        if not isinstance(tile["size"], str) or tile["size"] not in TILE_SIZES:
            raise CustomizationError(f"Tile {module} size must be small, medium, or large.")
        reconciled.append(tile)
    for tile in default_tiles:
        if tile["module"] not in seen:
            reconciled.append(tile)
    data["home_tiles"] = reconciled
    return data


def load_customization():
    """Load the user-authored UI document, safely falling back to settings.

    ``you eye.json`` is the portable, user-visible source of truth.  The
    regular configuration keys remain as a compatibility cache for older
    installs and for services which only need one setting (for example the
    profile and wallpaper services).  Invalid or missing JSON never prevents
    MiddleTV from starting.
    """
    data = default_customization()
    document_data = load_customization_document()
    if document_data is not None:
        return document_data
    document = CONFIG_DIR / CUSTOMIZATION_FILENAME
    if not document.exists():
        # No customization document means "stock" MiddleTV: show the default UI
        # with every installed app visible on the home screen.
        return data
    # A present but invalid/unreadable document is treated as not detected for
    # layout: keep the stock home screen (all installed apps) so users never
    # lose access to apps because of a broken/empty customization file.
    return data


def load_customization_document():
    """Return a valid on-disk customization document, or ``None``.

    Kept independent of ``load_config`` so the config loader can use this
    function to expose JSON appearance settings application-wide.
    """
    document = CONFIG_DIR / CUSTOMIZATION_FILENAME
    if not document.exists():
        return None
    try:
        return import_customization(document)
    except CustomizationError as error:
        logging.getLogger(__name__).warning(
            "Ignoring invalid %s: %s", CUSTOMIZATION_FILENAME, error
        )
        return None


def save_customization(data):
    validated = validate_customization(data)
    config = load_config()
    config.update({
        "ui_customization_version": SCHEMA_VERSION,
        "ui_theme": validated["theme"],
        "wallpaper": validated["wallpaper"],
        "accent_color": validated["accent_color"],
        "home_tiles": validated["home_tiles"],
    })
    save_config(config)
    # Write a complete document only after validation.  ``Path.replace`` via
    # the config helper prevents a half-written file on interruption.
    save_json(CONFIG_DIR / CUSTOMIZATION_FILENAME, validated)
    # Refresh shared application styling immediately. The launcher and each
    # newly opened app also read the persisted document through load_config().
    from PySide6.QtWidgets import QApplication
    from core.theme import app_stylesheet

    application = QApplication.instance()
    if application is not None:
        application.setStyleSheet(app_stylesheet(validated["theme"], validated["accent_color"]))
    try:
        from core.tv_ui import refresh_theme

        refresh_theme()
    except ImportError:
        pass
    return validated


def update_customization(**changes):
    data = load_customization()
    data.update(changes)
    return save_customization(data)


def export_customization(path, data):
    validated = validate_customization(data)
    Path(path).write_text(json.dumps(validated, indent=2) + "\n", encoding="utf-8")


def import_customization(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CustomizationError(f"Could not read valid JSON: {error}") from error
    return validate_customization(data)
