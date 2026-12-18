"""Safe, bounded wallpaper loading and fallback selection."""

from pathlib import Path
from typing import Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QImageReader, QPixmap

SUPPORTED_SUFFIXES = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".svg"}
MAX_DECODE_SIZE = 4096


def wallpaper_fallback(theme: str) -> str:
    from core.config import BASE_DIR

    name = "default-terminal.svg" if theme == "terminal" else "default-modern.svg"
    return str(BASE_DIR / "wallpapers" / name)


def resolve_wallpaper(
    *,
    profile: dict[str, Any] | None = None,
    config: dict[str, Any] | None = None,
) -> str:
    profile = profile or {}
    config = config or {}
    theme = config.get("ui_theme", "modern")
    candidates = (
        profile.get("wallpaper"),
        config.get("wallpaper"),
        (config.get("theme_wallpapers") or {}).get(theme),
        wallpaper_fallback(theme),
    )
    for candidate in candidates:
        if isinstance(candidate, str) and candidate.strip():
            candidate = candidate.strip()
            path = Path(candidate)
            if path.exists() and path.is_file():
                return str(path)
    return wallpaper_fallback(theme)


def load_wallpaper(
    path: str | Path,
    *,
    target_size: QSize | None = None,
    fallback: str | Path | None = None,
) -> QPixmap:
    """Load a valid image without decoding dimensions larger than the display cap."""
    candidate = Path(path)
    if candidate.exists() and candidate.is_file() and candidate.suffix.lower() in SUPPORTED_SUFFIXES:
        reader = QImageReader(str(candidate))
        size = reader.size()
        if size.isValid():
            scale = min(1.0, MAX_DECODE_SIZE / max(size.width(), size.height()))
            if scale < 1.0:
                reader.setScaledSize(
                    QSize(max(1, round(size.width() * scale)), max(1, round(size.height() * scale)))
                )
        image = reader.read()
        if not image.isNull():
            pixmap = QPixmap.fromImage(image)
            if target_size is not None and target_size.isValid():
                pixmap = pixmap.scaled(
                    target_size,
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
            return pixmap

    if fallback:
        fallback_pixmap = QPixmap(str(fallback))
        if not fallback_pixmap.isNull():
            if target_size is not None and target_size.isValid():
                fallback_pixmap = fallback_pixmap.scaled(
                    target_size,
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
            return fallback_pixmap
    return QPixmap()
