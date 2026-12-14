"""TV-first presentation for the Application Store.

The coordinator owns package-manager detection and QProcess command execution.
This module only renders the catalog as large, focusable cards and keeps
operation output/confirmation inside the app instead of desktop modal dialogs.
"""

from dataclasses import dataclass

from PySide6.QtCore import Property, QPropertyAnimation, Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QProgressBar, QPushButton,
    QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from core.tv_ui import (
    ACCENT, ACCENT_LIGHT, BACKGROUND, FOCUS, MUTED, PANEL, PANEL_SOFT, TEXT,
    TVSidebar, tv_button,
)


_CATEGORY_GLYPHS = {
    "VLC": "▶",
    "FFmpeg": "⚙",
    "Firefox": "◎",
    "Tailscale": "⌘",
}


@dataclass
class StoreAppEntry:
    """Presentation-safe view of one catalog application."""

    name: str
    description: str
    state: str
    action_label: str
    action_enabled: bool
    tooltip: str = ""
    package: str = ""

    @property
    def glyph(self):
        return _CATEGORY_GLYPHS.get(self.name, self.name[:1].upper() or "◫")


class StoreCard(QFrame):
    """Large catalog card with a focused action button."""

    activated = Signal(object)
    navigation = Signal(object)

    def __init__(self, entry, parent=None):
        super().__init__(parent)
        self.entry = entry
        self.action_enabled = bool(entry.action_enabled)
        self.setObjectName("storeCard")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setFixedWidth(316)
        self._glow = 0.0
        self._animation = QPropertyAnimation(self, b"glow", self)
        self._animation.setDuration(140)

        self.glyph = QLabel(entry.glyph)
        self.glyph.setObjectName("storeCardGlyph")
        self.glyph.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.glyph.setFixedHeight(92)

        self.name = QLabel(entry.name)
        self.name.setObjectName("storeCardName")
        self.name.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.description = QLabel(entry.description)
        self.description.setObjectName("storeCardDescription")
        self.description.setWordWrap(True)
        self.description.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.description.setMinimumHeight(78)
        self.description.setMaximumHeight(78)

        self.state = QLabel(entry.state)
        self.state.setObjectName("storeCardState")
        self.state.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.package = QLabel(entry.package or "No package mapping")
        self.package.setObjectName("storeCardPackage")
        self.package.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.package.setWordWrap(True)

        self.action = tv_button(entry.action_label, "storeCardAction")
        self.action.setEnabled(self.action_enabled)
        self.action.setToolTip(entry.tooltip)
        self.action.clicked.connect(
            lambda _checked=False: self.activated.emit(self.entry)
            if self.action_enabled else None
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 20)
        layout.setSpacing(8)
        layout.addWidget(self.glyph)
        layout.addWidget(self.name)
        layout.addWidget(self.description)
        layout.addWidget(self.state)
        layout.addWidget(self.package)
        layout.addStretch()
        layout.addWidget(self.action)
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
        state_color = FOCUS if self.entry.state == "Installed" else TEXT
        self.setStyleSheet(
            f"""
            QFrame#storeCard {{
                background: {background}; border: 3px solid {border};
                border-radius: 22px;
            }}
            QLabel#storeCardGlyph {{
                color: {FOCUS}; font-size: 58px; font-weight: 800;
            }}
            QLabel#storeCardName {{
                color: {TEXT}; font-size: 25px; font-weight: 800;
            }}
            QLabel#storeCardDescription {{
                color: {MUTED}; font-size: 16px;
            }}
            QLabel#storeCardState {{
                color: {state_color}; font-size: 17px; font-weight: 800;
                letter-spacing: 1px;
            }}
            QLabel#storeCardPackage {{
                color: {MUTED}; font-size: 14px;
            }}
            QPushButton#storeCardAction {{
                background: {ACCENT}; color: white; border-radius: 28px;
                padding: 0 28px; font-size: 18px; font-weight: 800;
            }}
            QPushButton#storeCardAction:focus, QPushButton#storeCardAction:hover {{
                background: {ACCENT_LIGHT}; border: 3px solid {FOCUS};
            }}
            QPushButton#storeCardAction:disabled {{
                background: #26303D; color: #748093;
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
        self.activated.emit(self.entry)
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.activated.emit(self.entry)
            event.accept()
            return
        if event.key() in (
            Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down,
        ):
            self.navigation.emit(event.key())
            event.accept()
            return
        super().keyPressEvent(event)


class CatalogShelf(QFrame):
    """Horizontal row of application cards with spatial navigation."""

    activated = Signal(object)
    navigation = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("storeCatalogShelf")
        self.cards = []
        self.message = QLabel("Reading the host package manager…")
        self.message.setObjectName("storeCatalogMessage")

        heading = QHBoxLayout()
        heading.setContentsMargins(0, 0, 0, 0)
        title = QLabel("APPLICATION CATALOG")
        title.setObjectName("storeCatalogTitle")
        heading.addWidget(title)
        heading.addSpacing(18)
        heading.addWidget(self.message, 1)

        self.viewport = QWidget()
        self.viewport.setObjectName("storeCatalogViewport")
        self.row = QHBoxLayout(self.viewport)
        self.row.setContentsMargins(2, 2, 2, 12)
        self.row.setSpacing(18)
        self.empty = QLabel("No applications are available for this system.")
        self.empty.setObjectName("storeCatalogEmpty")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.row.addWidget(self.empty)
        self.row.addStretch()

        self.scroll = QScrollArea()
        self.scroll.setObjectName("storeCatalogScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.viewport)
        self.scroll.setFixedHeight(430)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addLayout(heading)
        layout.addWidget(self.scroll)
        self.setStyleSheet(
            f"""
            QFrame#storeCatalogShelf {{ background: transparent; }}
            QLabel#storeCatalogTitle {{
                color: {TEXT}; font-size: 22px; font-weight: 800;
                letter-spacing: 2px;
            }}
            QLabel#storeCatalogMessage {{ color: {MUTED}; font-size: 16px; }}
            QLabel#storeCatalogEmpty {{
                color: {MUTED}; font-size: 22px; padding: 130px 24px;
            }}
            """
        )

    def set_entries(self, entries):
        for card in self.cards:
            self.row.removeWidget(card)
            card.deleteLater()
        self.cards = []
        self.empty.hide()
        for entry in entries or []:
            card = StoreCard(entry)
            card.activated.connect(self.activated.emit)
            card.navigation.connect(self.navigation.emit)
            self.row.insertWidget(self.row.count() - 1, card)
            self.cards.append(card)
        if not self.cards:
            self.empty.show()

    def set_actions_enabled(self, enabled):
        enabled = bool(enabled)
        for card in self.cards:
            card.action_enabled = enabled and card.entry.action_enabled
            card.action.setEnabled(card.action_enabled)

    def focus_card(self, index):
        if not self.cards:
            return None
        index = max(0, min(index, len(self.cards) - 1))
        card = self.cards[index]
        card.setFocus()
        self.scroll.ensureWidgetVisible(card, 40, 0)
        return card

    def focus_first(self):
        return self.focus_card(0)

    def index_of_focused(self):
        focus = self.window().focusWidget() if self.window() else None
        for index, card in enumerate(self.cards):
            if card is focus or card.isAncestorOf(focus):
                return index
        return 0

    def move(self, key):
        if not self.cards:
            return False
        index = self.index_of_focused()
        if key == Qt.Key.Key_Right:
            index = (index + 1) % len(self.cards)
        elif key == Qt.Key.Key_Left:
            index = (index - 1) % len(self.cards)
        self.focus_card(index)
        return True


class OperationPanel(QFrame):
    """Activity, progress and an in-app confirmation panel."""

    confirm_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("storeOperationPanel")
        self._on_confirm = None

        self.status = QLabel("Ready")
        self.status.setObjectName("storeOperationStatus")
        self.output = QPlainTextEdit()
        self.output.setObjectName("storeOutput")
        self.output.setReadOnly(True)
        self.output.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.output.setPlaceholderText("Installation output and progress appear here.")
        self.output.setMaximumHeight(140)
        self.progress = QProgressBar()
        self.progress.setObjectName("storeProgress")
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.hide()

        self.confirmation = QFrame()
        self.confirmation.setObjectName("storeConfirmation")
        self.confirmation.hide()
        self.confirm_label = QLabel("")
        self.confirm_label.setObjectName("storeConfirmLabel")
        self.confirm_label.setWordWrap(True)
        self.confirm_button = tv_button("Confirm", "storeConfirm")
        self.confirm_button.clicked.connect(self._confirm)
        self.cancel_button = tv_button("Cancel", "storeCancel")
        self.cancel_button.clicked.connect(self.hide_confirmation)
        confirm_row = QHBoxLayout()
        confirm_row.setContentsMargins(0, 0, 0, 0)
        confirm_row.setSpacing(14)
        confirm_row.addWidget(self.confirm_button)
        confirm_row.addWidget(self.cancel_button)
        confirm_row.addStretch()
        confirm_layout = QVBoxLayout(self.confirmation)
        confirm_layout.setContentsMargins(20, 14, 20, 16)
        confirm_layout.setSpacing(10)
        confirm_layout.addWidget(self.confirm_label)
        confirm_layout.addLayout(confirm_row)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(10)
        layout.addWidget(self.status)
        layout.addWidget(self.output, 1)
        layout.addWidget(self.progress)
        layout.addWidget(self.confirmation)
        self.setStyleSheet(
            f"""
            QFrame#storeOperationPanel {{
                background: {PANEL}; border: 1px solid rgba(110,193,255,34);
                border-radius: 24px;
            }}
            QLabel#storeOperationStatus {{
                color: {FOCUS}; font-size: 17px; font-weight: 800;
            }}
            QPlainTextEdit#storeOutput {{
                background: #080B11; color: {TEXT}; border-radius: 14px;
                font-family: 'SFMono-Regular', Consolas, monospace; font-size: 15px;
                padding: 10px;
            }}
            QProgressBar#storeProgress {{
                background: #202A38; border: none; border-radius: 8px;
                min-height: 14px; max-height: 14px;
            }}
            QProgressBar#storeProgress::chunk {{ background: {ACCENT_LIGHT}; }}
            QFrame#storeConfirmation {{
                background: #1A2638; border: 3px solid {FOCUS};
                border-radius: 18px;
            }}
            QLabel#storeConfirmLabel {{ color: {TEXT}; font-size: 18px; }}
            QPushButton#storeConfirm, QPushButton#storeCancel {{
                background: {ACCENT}; color: white; border-radius: 26px;
                padding: 0 28px; font-size: 17px; font-weight: 800;
            }}
            QPushButton#storeConfirm:focus, QPushButton#storeCancel:focus {{
                background: {ACCENT_LIGHT}; border: 3px solid {FOCUS};
            }}
            QPushButton#storeCancel {{ background: #303B4C; }}
            """
        )

    def show_notice(self, message):
        self.status.setText(message)
        self.output.appendPlainText(message)

    def request_confirmation(self, message, on_confirm):
        self._on_confirm = on_confirm
        self.confirm_label.setText(message)
        self.confirmation.show()
        self.confirm_button.setFocus()

    def hide_confirmation(self):
        self._on_confirm = None
        self.confirmation.hide()

    def confirmation_visible(self):
        return self.confirmation.isVisible()

    def _confirm(self):
        callback = self._on_confirm
        self.hide_confirmation()
        if callback is not None:
            callback()

    def clear_output(self):
        self.output.clear()


class StoreView(QWidget):
    """Full-screen TV layout for the application catalog and activity panel."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("storeView")

        self.sidebar = TVSidebar(
            (
                ("catalog", "Catalog", "◫"),
                ("activity", "Activity", "▤"),
            ),
            prefix="store",
            logo="MiddleTV",
            logo_sub="APPLICATION STORE",
            status="Checking package manager…",
        )

        title = QLabel("APPLICATION STORE")
        title.setObjectName("storeTitle")
        self.backend_status = QLabel("Checking package manager…")
        self.backend_status.setObjectName("storeBackendStatus")
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.addWidget(title)
        header.addStretch()
        header.addWidget(self.backend_status)

        self.catalog = CatalogShelf()
        self.operations = OperationPanel()

        self.refresh_button = tv_button("Refresh", "storeRefresh")
        self.back_button = tv_button("Back", "storeBack")
        controls = QHBoxLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(16)
        controls.addWidget(self.refresh_button)
        controls.addWidget(self.back_button)
        controls.addStretch()

        main = QFrame()
        main.setObjectName("storeMain")
        main_layout = QVBoxLayout(main)
        main_layout.setContentsMargins(44, 34, 44, 34)
        main_layout.setSpacing(18)
        main_layout.addLayout(header)
        main_layout.addWidget(self.catalog)
        main_layout.addWidget(self.operations, 1)
        main_layout.addLayout(controls)
        main.setStyleSheet(
            f"""
            QFrame#storeMain {{ background: {BACKGROUND}; }}
            QLabel#storeTitle {{
                color: {TEXT}; font-size: 36px; font-weight: 800;
                letter-spacing: 4px;
            }}
            QLabel#storeBackendStatus {{ color: {MUTED}; font-size: 17px; }}
            """
        )

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self.sidebar)
        root.addWidget(main, 1)
        self.setStyleSheet(f"QWidget#storeView {{ background: {BACKGROUND}; }}")

    def set_status(self, text):
        self.backend_status.setText(text)
        self.sidebar.set_status(text)

    def set_entries(self, entries):
        self.catalog.set_entries(entries)

    def set_actions_enabled(self, enabled):
        self.catalog.set_actions_enabled(enabled)
        self.refresh_button.setEnabled(enabled)
        self.back_button.setEnabled(enabled)

    def focus_section(self, section):
        if section == "activity":
            if self.operations.confirmation_visible():
                self.operations.confirm_button.setFocus()
            else:
                self.refresh_button.setFocus()
            return
        self.catalog.focus_first()

    def show_notice(self, message):
        self.operations.show_notice(message)

    def clear_output(self):
        self.operations.clear_output()

    def request_confirmation(self, message, on_confirm):
        self.operations.request_confirmation(message, on_confirm)

    def confirmation_visible(self):
        return self.operations.confirmation_visible()

    def hide_confirmation(self):
        self.operations.hide_confirmation()
