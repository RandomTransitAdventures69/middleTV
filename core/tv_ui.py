"""Reusable TV-first building blocks for MiddleTV applications.

These widgets handle presentation only: artwork decorating, large focusable
cards, horizontal shelves and a persistent navigation rail. Apps supply the
data and connect the high-level ``activated``/``navigation`` signals to their
own API and playback coordinators.
"""

import sys
import weakref
from dataclasses import dataclass, field

from PySide6.QtCore import (
    Property, QObject, QPropertyAnimation, QSize, Qt, QUrl, Signal,
)
from PySide6.QtGui import (
    QBrush, QColor, QFont, QImage, QLinearGradient, QPainter, QPen, QPixmap,
)
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy,
    QVBoxLayout, QWidget,
)


ACCENT = "#003D7C"
ACCENT_LIGHT = "#2F7FD1"
FOCUS = "#6EC1FF"
BACKGROUND = "#07090D"
PANEL = "#121720"
PANEL_SOFT = "#171D28"
TEXT = "#F5F7FA"
MUTED = "#9AA5B4"
BORDER = "rgba(255,255,255,48)"


def refresh_theme():
    """Refresh shared TV component color tokens from the active system theme."""
    global ACCENT, ACCENT_LIGHT, FOCUS, BACKGROUND, PANEL, PANEL_SOFT, TEXT, MUTED, BORDER
    from core.config import load_config
    from core.theme import get_theme

    config = load_config()
    theme = get_theme(config.get("ui_theme", "modern"), config.get("accent_color"))
    previous = {
        "ACCENT": ACCENT, "ACCENT_LIGHT": ACCENT_LIGHT, "FOCUS": FOCUS,
        "BACKGROUND": BACKGROUND, "PANEL": PANEL, "PANEL_SOFT": PANEL_SOFT,
        "TEXT": TEXT, "MUTED": MUTED, "BORDER": BORDER,
    }
    updated = {
        "ACCENT": theme["accent"],
        "ACCENT_LIGHT": theme["tile_hover"],
        "FOCUS": theme["focus"],
        "BACKGROUND": theme["overlay"],
        "PANEL": theme["panel"],
        "PANEL_SOFT": theme["tile"],
        "TEXT": theme["text"],
        "MUTED": theme["muted"],
        "BORDER": theme["border"],
    }
    globals().update(updated)
    # TV app UI modules commonly import tokens by value. Update those module
    # globals too, so screens built after a theme change use the new palette.
    for module_name, module in tuple(sys.modules.items()):
        if not module_name.startswith("apps.") or module is None:
            continue
        namespace = vars(module)
        for token, old_value in previous.items():
            if namespace.get(token) == old_value:
                namespace[token] = updated[token]


def _load_initial_theme():
    try:
        refresh_theme()
    except Exception:
        # Theme token defaults keep TV widgets usable before config is available.
        return


_load_initial_theme()


@dataclass
class TVMediaItem:
    """A UI-ready representation of any browsable media item."""

    uri: str = ""
    type: str = "playlist"
    title: str = ""
    subtitle: str = ""
    description: str = ""
    image_url: str = ""
    accent: str = ACCENT
    glyph: str = "♪"
    duration_ms: int = 0
    track_number: int = 0
    # Rich, app-neutral metadata. Spotify fills these from its API; other apps
    # can populate the fields they have without changing the widgets.
    artist: str = ""
    album: str = ""
    duration: str = ""
    release_date: str = ""
    owner: str = ""
    total_items: int = 0
    explicit: bool = False
    popularity: int = 0
    external_url: str = ""
    source: str = ""
    extra: dict = field(default_factory=dict)
    raw: dict = field(default_factory=dict)

    @property
    def key(self):
        return self.uri or f"{self.type}:{self.title}"

    def metadata_pairs(self):
        """Return ordered label/value pairs suitable for a detail panel."""
        pairs = []
        if self.artist:
            pairs.append(("Artist", self.artist))
        if self.album:
            pairs.append(("Album", self.album))
        if self.duration:
            pairs.append(("Duration", self.duration))
        if self.release_date:
            pairs.append(("Released", self.release_date))
        if self.owner:
            pairs.append(("By", self.owner))
        if self.total_items:
            label = "Tracks" if self.type in ("playlist", "album") else "Items"
            pairs.append((label, str(self.total_items)))
        if self.explicit:
            pairs.append(("Explicit", "Yes"))
        if self.popularity:
            pairs.append(("Popularity", str(self.popularity)))
        for label, value in self.extra.items():
            if value:
                pairs.append((label, str(value)))
        return pairs

    def metadata_text(self, separator="  •  "):
        return separator.join(f"{label}: {value}" for label, value in self.metadata_pairs())


# Short alias used by app UI modules.
MediaItem = TVMediaItem


def format_duration(milliseconds):
    """Render a Spotify-style duration as m:ss or h:mm:ss."""
    seconds = max(0, int(milliseconds or 0) // 1000)
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"


def _initials(text):
    words = [word for word in (text or "").split() if word[:1].isalnum()]
    return "".join(word[0].upper() for word in words[:2]) or "♪"


def placeholder_pixmap(title, color=ACCENT, size=320, height=None):
    """Create local artwork so preview and offline content still looks finished."""
    width = int(size)
    height = int(height or width)
    pixmap = QPixmap(width, height)
    pixmap.fill(Qt.GlobalColor.transparent)
    base = QColor(color)
    if not base.isValid():
        base = QColor(ACCENT)

    painter = QPainter(pixmap)
    gradient = QLinearGradient(0, 0, width, height)
    gradient.setColorAt(0.0, base.lighter(150))
    gradient.setColorAt(0.55, base)
    gradient.setColorAt(1.0, QColor("#05070A"))
    painter.setBrush(QBrush(gradient))
    painter.setPen(Qt.PenStyle.NoPen)
    radius = max(8, min(width, height) // 10)
    painter.drawRoundedRect(0, 0, width, height, radius, radius)

    painter.setOpacity(0.13)
    painter.setBrush(QBrush(Qt.GlobalColor.white))
    painter.drawEllipse(
        int(width * 0.52), -int(height * 0.16),
        int(width * 0.72), int(height * 0.72),
    )
    painter.drawEllipse(
        -int(width * 0.28), int(height * 0.62),
        int(width * 0.58), int(height * 0.58),
    )
    painter.setOpacity(1.0)

    font = QFont()
    font.setBold(True)
    font.setPointSize(max(20, min(width, height) // 5))
    painter.setFont(font)
    painter.setPen(QPen(Qt.GlobalColor.white))
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, _initials(title))
    painter.end()
    return pixmap


class ArtworkLoader(QObject):
    """Asynchronously decorate labels with artwork, with a local fallback."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.network = QNetworkAccessManager(self)
        self._cache = {}
        self._inflight = {}
        self._waiting = {}

    def load(self, url, label, size=320, title="", accent=ACCENT, height=None):
        width = int(size)
        height = int(height or width)
        fallback = placeholder_pixmap(title or "Media", accent, width, height)
        key = (url, width, height)
        cached = self._cache.get(key)
        if cached is not None:
            label.setPixmap(cached)
            return
        label.setPixmap(fallback)
        if not url:
            return

        reference = weakref.ref(label)
        if key in self._inflight:
            self._waiting.setdefault(key, []).append((reference, title, accent))
            return

        request = QNetworkRequest(QUrl(url))
        reply = self.network.get(request)
        self._inflight[key] = reply
        self._waiting[key] = [(reference, title, accent)]
        reply.finished.connect(lambda reply=reply, key=key: self._finished(reply, key))

    def _finished(self, reply, key):
        pixmap = None
        if reply.error() == QNetworkReply.NetworkError.NoError:
            image = QImage.fromData(reply.readAll())
            if not image.isNull():
                pixmap = QPixmap.fromImage(image)

        width, height = key[1], key[2]
        for reference, title, accent in self._waiting.pop(key, []):
            label = reference()
            if label is None:
                continue
            if pixmap is None:
                label.setPixmap(placeholder_pixmap(title or "Media", accent, width, height))
            else:
                scaled = pixmap.scaled(
                    QSize(width, height),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                label.setPixmap(scaled)
                self._cache[key] = pixmap

        self._inflight.pop(key, None)
        reply.deleteLater()


def tv_button(text, object_name="", callback=None):
    button = QPushButton(text)
    button.setMinimumHeight(56)
    button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    button.setObjectName(object_name)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    if callback is not None:
        button.clicked.connect(callback)
    return button


class TVSidebar(QFrame):
    """Persistent TV navigation rail."""

    navigate = Signal(str)

    def __init__(self, sections, prefix="tv", logo="MiddleTV", logo_sub="",
                 parent=None, status=""):
        super().__init__(parent)
        self.sections = tuple(sections)
        self.prefix = prefix
        self.setObjectName(f"{prefix}Sidebar")
        self.buttons = {}

        logo_label = QLabel(logo)
        logo_label.setObjectName(f"{prefix}Logo")
        sub = QLabel(logo_sub)
        sub.setObjectName(f"{prefix}LogoSub")

        logo_row = QHBoxLayout()
        logo_row.setContentsMargins(0, 0, 0, 0)
        logo_row.setSpacing(8)
        logo_row.addWidget(logo_label)
        logo_row.addWidget(sub)
        logo_row.addStretch()

        nav = QVBoxLayout()
        nav.setSpacing(12)
        for key, label, glyph in self.sections:
            button = tv_button(
                f"{glyph}   {label}", f"{prefix}Nav_{key}",
            )
            button.clicked.connect(
                lambda checked=False, section=key: self.navigate.emit(section)
            )
            self.buttons[key] = button
            nav.addWidget(button)
        nav.addStretch()

        self.status = QLabel(status)
        self.status.setObjectName(f"{prefix}SidebarStatus")
        self.status.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 30, 18, 26)
        layout.setSpacing(26)
        layout.addLayout(logo_row)
        layout.addLayout(nav, 1)
        layout.addWidget(self.status)
        self._apply_style()

    def _apply_style(self):
        self.setStyleSheet(
            f"""
            QFrame#{self.objectName()} {{
                background: #05070A;
                border-right: 1px solid rgba(255,255,255,26);
            }}
            QLabel#{self.prefix}Logo {{
                color: {TEXT}; font-size: 30px; font-weight: 800;
            }}
            QLabel#{self.prefix}LogoSub {{
                color: {FOCUS}; font-size: 14px; font-weight: 800;
            }}
            QPushButton {{
                background: transparent; color: {MUTED}; border-radius: 16px;
                padding: 0 18px; font-size: 19px; font-weight: 700; text-align: left;
            }}
            QPushButton:focus, QPushButton[active="true"] {{
                background: #172437; color: {TEXT};
                border: 3px solid {FOCUS};
            }}
            QLabel#{self.prefix}SidebarStatus {{
                color: {MUTED}; font-size: 14px;
            }}
            """
        )

    def set_active(self, key):
        for name, button in self.buttons.items():
            button.setProperty("active", name == key)
            button.style().unpolish(button)
            button.style().polish(button)

    def set_status(self, text):
        self.status.setText(text)

    def order(self):
        return [key for key, _, _ in self.sections]


class MediaCard(QFrame):
    """Large artwork card with an animated focus treatment."""

    activated = Signal(object)
    navigation = Signal(object)

    def __init__(self, item, loader, size=220, prefix="tv", art_size=None,
                 parent=None):
        super().__init__(parent)
        self.item = item
        self.size_px = size
        self.art_width, self.art_height = art_size or (size, size)
        self.prefix = prefix
        self.setObjectName(f"{prefix}Card_{item.type}")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._glow = 0.0
        self._animation = QPropertyAnimation(self, b"glow", self)
        self._animation.setDuration(140)

        self.art = QLabel()
        self.art.setFixedSize(self.art_width, self.art_height)
        self.art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.art.setObjectName(f"{prefix}Artwork")
        loader.load(
            item.image_url, self.art, self.art_width,
            item.title, item.accent, height=self.art_height,
        )

        self.title = QLabel(item.title or "Untitled")
        self.title.setObjectName(f"{prefix}CardTitle")
        self.title.setWordWrap(True)
        self.title.setMaximumHeight(52)

        self.subtitle = QLabel(item.subtitle or "")
        self.subtitle.setObjectName(f"{prefix}CardSubtitle")
        self.subtitle.setWordWrap(True)
        self.subtitle.setMaximumHeight(42)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 12)
        layout.setSpacing(7)
        layout.addWidget(self.art, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(self.title)
        layout.addWidget(self.subtitle)

        self._apply_style()

    def _get_glow(self):
        return self._glow

    def _set_glow(self, value):
        self._glow = float(value)
        self._apply_style()

    glow = Property(float, _get_glow, _set_glow)

    def _apply_style(self):
        alpha = int(42 + 210 * max(0.0, min(1.0, self._glow)))
        focused = self._glow > 0.5
        background = "#172437" if focused else PANEL_SOFT
        border = f"rgba(110,193,255,{alpha})" if focused else "rgba(255,255,255,34)"
        self.setStyleSheet(
            f"""
            QFrame#{self.objectName()} {{
                background: {background};
                border: 3px solid {border};
                border-radius: 18px;
            }}
            QLabel#{self.prefix}Artwork {{ border-radius: 12px; }}
            QLabel#{self.prefix}CardTitle {{
                color: {TEXT};
                font-size: 17px;
                font-weight: 700;
            }}
            QLabel#{self.prefix}CardSubtitle {{
                color: {MUTED};
                font-size: 13px;
            }}
            """
        )

    def _animate_glow(self, value):
        self._animation.stop()
        self._animation.setStartValue(self._glow)
        self._animation.setEndValue(value)
        self._animation.start()

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self._animate_glow(1.0)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self._animate_glow(0.0)

    def mousePressEvent(self, event):
        self.setFocus()
        self.activate()
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.activate()
            event.accept()
            return
        if event.key() in (
            Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down,
        ):
            # QScrollArea would otherwise consume arrows before the app sees
            # them, breaking remote navigation between and across shelves.
            self.navigation.emit(event.key())
            event.accept()
            return
        super().keyPressEvent(event)

    def set_card_object_name(self, name):
        self.setObjectName(name)
        self._apply_style()

    def activate(self):
        self.activated.emit(self.item)

    def sizeHint(self):
        return QSize(max(self.size_px, self.art_width) + 20, self.art_height + 112)


class ContentShelf(QFrame):
    """A titled horizontal row of large cards."""

    activated = Signal(object)
    navigation = Signal(object)

    def __init__(self, key, title, loader, subtitle="", card_size=210,
                 prefix="tv", art_size=None, parent=None):
        super().__init__(parent)
        self.key = key
        self.cards = []
        self._focused_index = 0
        self.loader = loader
        self.card_size = card_size
        self.art_size = art_size
        self.prefix = prefix
        self.setObjectName(f"{prefix}Shelf_{key}")

        heading = QHBoxLayout()
        heading.setContentsMargins(0, 0, 0, 0)
        self.title_label = QLabel(title)
        self.title_label.setObjectName(f"{prefix}ShelfTitle")
        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setObjectName(f"{prefix}ShelfSubtitle")
        heading.addWidget(self.title_label)
        heading.addSpacing(14)
        heading.addWidget(self.subtitle_label)
        heading.addStretch()

        self.viewport = QWidget()
        self.viewport.setObjectName(f"{prefix}ShelfViewport_{key}")
        self.row = QHBoxLayout(self.viewport)
        self.row.setContentsMargins(2, 4, 2, 12)
        self.row.setSpacing(18)
        self.row.addStretch()

        self.scroll = QScrollArea()
        self.scroll.setObjectName(f"{prefix}ShelfScroll_{key}")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.viewport)
        self.scroll.setFixedHeight((art_size[1] if art_size else card_size) + 148)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 10, 0, 6)
        layout.setSpacing(2)
        layout.addLayout(heading)
        layout.addWidget(self.scroll)

        self.setStyleSheet(
            f"""
            QFrame#{self.objectName()} {{ background: transparent; }}
            QLabel#{self.prefix}ShelfTitle {{
                color: {TEXT}; font-size: 26px; font-weight: 800;
            }}
            QLabel#{self.prefix}ShelfSubtitle {{
                color: {MUTED}; font-size: 14px;
            }}
            """
        )

    def set_items(self, items):
        for card in self.cards:
            self.row.removeWidget(card)
            card.deleteLater()
        self.cards = []
        for index, item in enumerate(items):
            card = MediaCard(
                item, self.loader, self.card_size,
                prefix=self.prefix, art_size=self.art_size,
            )
            card.set_card_object_name(
                f"{self.prefix}Card_{self.key}_{index}"
            )
            card.activated.connect(self.activated.emit)
            card.navigation.connect(self.navigation.emit)
            self.row.insertWidget(self.row.count() - 1, card)
            self.cards.append(card)

    def focus_card(self, index, scroll=True):
        if not self.cards:
            return None
        index = max(0, min(index, len(self.cards) - 1))
        card = self.cards[index]
        self._focused_index = index
        try:
            card.setFocus()
        except RuntimeError:
            # A deferred focus callback may run after the window was closed.
            return None
        if scroll:
            self.scroll.ensureWidgetVisible(card, 40, 0)
        return card

    def index_of_focused(self):
        focused = self.window().focusWidget() if self.window() else None
        for index, card in enumerate(self.cards):
            if card is focused or card.isAncestorOf(focused):
                self._focused_index = index
                return index
        return getattr(self, "_focused_index", 0)
