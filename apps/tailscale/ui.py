"""TV-first presentation for the Tailscale app.

The coordinator in ``apps/tailscale/app.py`` owns every CLI interaction. This
module only renders CLI/status data as large, remote-friendly cards, a detail
panel and a control bar. It never invents device names, states or addresses;
empty and error states are explicit.
"""

from PySide6.QtCore import (
    Property, QEvent, QPropertyAnimation, QSize, Qt, Signal,
)
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from core.tv_ui import (
    BACKGROUND, FOCUS, MUTED, PANEL, PANEL_SOFT, TEXT, TVSidebar, tv_button,
)


SECTIONS = (
    ("devices", "Tailnet devices", "▤"),
    ("actions", "Actions", "⚙"),
)


class DeviceCard(QFrame):
    """Large focusable card for one device reported by ``tailscale status``."""

    activated = Signal(object)
    selected = Signal(object)
    navigation = Signal(object)

    def __init__(self, device, index, parent=None):
        super().__init__(parent)
        self.device = dict(device or {})
        self.index = index
        self.setObjectName("tsDeviceCard")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(128)

        self._glow = 0.0
        self._animation = QPropertyAnimation(self, b"glow", self)
        self._animation.setDuration(140)

        online = bool(self.device.get("online"))
        self.state_text = "Online" if online else "Offline"
        name = self.device.get("name") or "Name not reported"
        self.name_label = QLabel(name)
        self.name_label.setObjectName("tsCardName")
        self.name_label.setWordWrap(True)
        self.name_label.setToolTip(name)

        self.state_label = QLabel(self.state_text)
        self.state_label.setObjectName("tsCardState")
        self.state_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.state_label.setProperty("online", online)
        self.state_label.setMinimumWidth(130)

        os_name = self.device.get("os") or ""
        addresses = ", ".join(self.device.get("addresses") or [])
        detail = "  ·  ".join(part for part in (os_name, addresses) if part)
        self.detail_label = QLabel(detail or "No device metadata reported")
        self.detail_label.setObjectName("tsCardDetail")
        self.detail_label.setWordWrap(True)

        hint = QLabel("Enter / OK: view details")
        hint.setObjectName("tsCardHint")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(18)
        body = QVBoxLayout()
        body.setSpacing(7)
        body.addWidget(self.name_label)
        body.addWidget(self.detail_label)
        body.addWidget(hint)
        layout.addLayout(body, 1)
        layout.addWidget(self.state_label)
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
        state_color = FOCUS if self.state_label.property("online") else MUTED
        self.setStyleSheet(
            f"""
            QFrame#tsDeviceCard {{
                background: {background};
                border: 3px solid {border};
                border-radius: 18px;
            }}
            QLabel#tsCardName {{
                color: {TEXT}; font-size: 24px; font-weight: 800;
            }}
            QLabel#tsCardState {{
                color: {state_color}; font-size: 19px; font-weight: 800;
                letter-spacing: 1px;
            }}
            QLabel#tsCardDetail {{
                color: {MUTED}; font-size: 16px;
            }}
            QLabel#tsCardHint {{
                color: {FOCUS}; font-size: 13px; font-weight: 700;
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
        self.selected.emit(self.device)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self._animate_glow(0.0)

    def mousePressEvent(self, event):
        self.setFocus()
        self.activate()
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.activate()
            event.accept()
            return
        if key in (
            Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down,
        ):
            # QScrollArea consumes arrow keys before the page sees them, so
            # route them explicitly to the page's navigation coordinator.
            self.navigation.emit(key)
            event.accept()
            return
        super().keyPressEvent(event)

    def activate(self):
        self.selected.emit(self.device)
        self.activated.emit(self.device)

    def sizeHint(self):
        return QSize(520, 128)


class TailscaleView(QWidget):
    """Fullscreen TV layout for Tailnet status, cards and actions."""

    backRequested = Signal()
    actionRequested = Signal(str)
    refreshRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("tailscaleView")
        self.cards = []

        self.sidebar = TVSidebar(
            SECTIONS, prefix="ts", logo="MIDDLET V", logo_sub="TAILSCALE",
            status="Checking Tailscale…",
        )
        self.sidebar.setMinimumWidth(240)
        self.sidebar.setMaximumWidth(320)
        self.sidebar.set_active("devices")

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        self.title = QLabel("TAILNET")
        self.title.setObjectName("tsTitle")
        self.status = QLabel("Checking Tailscale…")
        self.status.setObjectName("tsStatus")
        self.status.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        header.addWidget(self.title)
        header.addStretch()
        header.addWidget(self.status)

        summary = QFrame()
        summary.setObjectName("tsSummary")
        summary_layout = QVBoxLayout(summary)
        summary_layout.setContentsMargins(24, 18, 24, 18)
        summary_layout.setSpacing(6)
        self.device = QLabel("")
        self.device.setObjectName("tsSummaryText")
        self.device.setWordWrap(True)
        summary_layout.addWidget(self.device)

        self.empty_label = QLabel("No Tailnet devices reported.")
        self.empty_label.setObjectName("tsEmpty")
        self.empty_label.setWordWrap(True)
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.viewport = QWidget()
        self.viewport.setObjectName("tsCardViewport")
        self.card_layout = QVBoxLayout(self.viewport)
        self.card_layout.setContentsMargins(2, 2, 10, 2)
        self.card_layout.setSpacing(14)
        self.card_layout.addWidget(self.empty_label)
        self.card_layout.addStretch()

        self.scroll = QScrollArea()
        self.scroll.setObjectName("tsDeviceScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.scroll.setWidget(self.viewport)

        devices_area = QVBoxLayout()
        devices_area.setContentsMargins(0, 0, 0, 0)
        devices_area.setSpacing(10)
        devices_heading = QLabel("DEVICES")
        devices_heading.setObjectName("tsSectionTitle")
        devices_area.addWidget(devices_heading)
        devices_area.addWidget(self.scroll, 1)

        detail = QFrame()
        detail.setObjectName("tsDetailPanel")
        detail_layout = QVBoxLayout(detail)
        detail_layout.setContentsMargins(24, 22, 24, 22)
        detail_layout.setSpacing(12)
        detail_heading = QLabel("DEVICE DETAILS")
        detail_heading.setObjectName("tsSectionTitle")
        self.detail_name = QLabel("Select a device card to see its details.")
        self.detail_name.setObjectName("tsDetailName")
        self.detail_name.setWordWrap(True)
        self.detail_state = QLabel("")
        self.detail_state.setObjectName("tsDetailState")
        self.detail_state.setWordWrap(True)
        self.detail_meta = QLabel("")
        self.detail_meta.setObjectName("tsDetailMeta")
        self.detail_meta.setWordWrap(True)
        detail_layout.addWidget(detail_heading)
        detail_layout.addWidget(self.detail_name)
        detail_layout.addWidget(self.detail_state)
        detail_layout.addWidget(self.detail_meta)
        detail_layout.addStretch()
        self.detail_panel = detail

        content = QHBoxLayout()
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(22)
        content.addLayout(devices_area, 2)
        content.addWidget(detail, 1)

        self.result = QLabel("")
        self.result.setObjectName("tsResult")
        self.result.setWordWrap(True)
        self.info = QLabel(
            "Uses your existing Tailscale installation and account; "
            "MiddleTV does not store Tailnet credentials."
        )
        self.info.setObjectName("tsInfo")
        self.info.setWordWrap(True)

        self.connect_button = tv_button("Connect", "tsConnect")
        self.disconnect_button = tv_button("Disconnect", "tsDisconnect")
        self.refresh_button = tv_button("Refresh", "tsRefresh")
        self.back_button = tv_button("Back to Home", "tsBack")
        control_row = QHBoxLayout()
        control_row.setContentsMargins(0, 0, 0, 0)
        control_row.setSpacing(14)
        for button in self.control_buttons():
            control_row.addWidget(button)
        control_row.addStretch()

        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(14)
        right.addLayout(header)
        right.addWidget(summary)
        right.addLayout(content, 1)
        right.addWidget(self.result)
        right.addWidget(self.info)
        right.addLayout(control_row)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self.sidebar)
        root.addLayout(right, 1)

        # Non-visual compatibility handle for diagnostics and older views.
        # It is filled only from device data supplied by the coordinator.
        self.devices = QListWidget(self)
        self.devices.hide()

        for button in list(self.sidebar.buttons.values()) + self.control_buttons():
            # QPushButton's default arrow handling and QScrollArea can steal
            # D-pad input before it reaches the page.
            button.installEventFilter(self)

        self.connect_button.clicked.connect(lambda: self.actionRequested.emit("up"))
        self.disconnect_button.clicked.connect(
            lambda: self.actionRequested.emit("down")
        )
        self.refresh_button.clicked.connect(self.refreshRequested.emit)
        self.back_button.clicked.connect(self.backRequested.emit)
        self.sidebar.navigate.connect(self.focus_section)
        self._apply_style()

    def _apply_style(self):
        self.setStyleSheet(
            f"""
            QWidget#tailscaleView {{ background: {BACKGROUND}; }}
            QLabel#tsTitle {{
                color: {TEXT}; font-size: 34px; font-weight: 800;
                letter-spacing: 4px;
            }}
            QLabel#tsStatus {{
                color: {MUTED}; font-size: 19px; font-weight: 700;
            }}
            QFrame#tsSummary {{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
                    stop:0 #0A1A2E, stop:0.6 {PANEL}, stop:1 {BACKGROUND});
                border: 1px solid rgba(110,193,255,44);
                border-radius: 20px;
            }}
            QLabel#tsSummaryText {{ color: {TEXT}; font-size: 18px; }}
            QLabel#tsSectionTitle {{
                color: {FOCUS}; font-size: 16px; font-weight: 800;
                letter-spacing: 3px;
            }}
            QLabel#tsEmpty {{
                color: {MUTED}; font-size: 22px; padding: 70px 20px;
            }}
            QFrame#tsDetailPanel {{
                background: {PANEL};
                border: 2px solid rgba(110,193,255,34);
                border-radius: 20px;
            }}
            QLabel#tsDetailName {{
                color: {TEXT}; font-size: 23px; font-weight: 800;
            }}
            QLabel#tsDetailState {{
                color: {FOCUS}; font-size: 18px; font-weight: 700;
            }}
            QLabel#tsDetailMeta {{ color: {MUTED}; font-size: 17px; }}
            QLabel#tsResult {{ color: {TEXT}; font-size: 16px; }}
            QLabel#tsInfo {{ color: {MUTED}; font-size: 15px; }}
            QPushButton#tsConnect, QPushButton#tsDisconnect,
            QPushButton#tsRefresh, QPushButton#tsBack {{
                background: {PANEL_SOFT}; color: {TEXT};
                border: 2px solid rgba(255,255,255,44);
                border-radius: 18px;
                padding: 0 26px;
                font-size: 19px; font-weight: 700;
                min-height: 58px;
            }}
            QPushButton#tsConnect:focus, QPushButton#tsDisconnect:focus,
            QPushButton#tsRefresh:focus, QPushButton#tsBack:focus {{
                background: #172437; border: 3px solid {FOCUS};
            }}
            QPushButton#tsConnect:disabled, QPushButton#tsDisconnect:disabled,
            QPushButton#tsRefresh:disabled {{
                color: {MUTED}; border-color: rgba(255,255,255,18);
            }}
            """
        )

    # ---- Data supplied by the coordinator ---------------------------------
    def set_devices(self, devices):
        """Rebuild cards from coordinator-provided CLI status data only."""
        for card in self.cards:
            self.card_layout.removeWidget(card)
            card.deleteLater()
        self.cards = []
        self.devices.clear()
        for index, device in enumerate(devices or []):
            card = DeviceCard(device, index)
            card.installEventFilter(self)
            card.selected.connect(self.set_device)
            card.activated.connect(self.set_device)
            card.navigation.connect(self.move)
            self.card_layout.insertWidget(self.card_layout.count() - 1, card)
            self.cards.append(card)
            name = device.get("name") or "Unknown device"
            state = "Online" if device.get("online") else "Offline"
            self.devices.addItem(QListWidgetItem(f"{name} — {state}"))
        if self.cards:
            self.empty_label.hide()
        else:
            self.empty_label.setText("No Tailnet devices reported.")
            self.empty_label.show()
            self.set_device(None)

    def set_empty(self, message):
        self.set_devices([])
        self.empty_label.setText(message)
        self.detail_name.setText(message)
        self.detail_state.clear()
        self.detail_meta.clear()

    def set_error(self, message):
        self.set_empty(message)

    def set_device(self, device):
        """Show only the fields present in a CLI status device record."""
        if not device:
            return
        name = device.get("name") or "Name not reported"
        state = "Online" if device.get("online") else "Offline"
        os_name = device.get("os") or "Not reported"
        addresses = ", ".join(device.get("addresses") or []) or "Not reported"
        self.detail_name.setText(name)
        self.detail_state.setText(f"Status: {state}")
        self.detail_meta.setText(
            f"OS: {os_name}\nTailscale addresses: {addresses}"
        )

    # ---- Remote navigation -------------------------------------------------
    def control_buttons(self):
        return [
            self.connect_button, self.disconnect_button,
            self.refresh_button, self.back_button,
        ]

    def _regions(self):
        return (
            [button for button in self.sidebar.buttons.values()
             if button.isVisible() and button.isEnabled()],
            [card for card in self.cards if card.isVisible()],
            [button for button in self.control_buttons()
             if button.isVisible() and button.isEnabled()],
        )

    def focus_order(self):
        order = []
        for region in self._regions():
            order.extend(region)
        return order

    def focus_first(self):
        order = self.focus_order()
        if order:
            order[0].setFocus()
            return order[0]
        return None

    def focus_section(self, key):
        regions = self._regions()
        if key == "actions":
            targets = regions[2]
            self.sidebar.set_active("actions")
        else:
            targets = regions[1]
            self.sidebar.set_active("devices")
        if targets:
            targets[0].setFocus()
            return True
        return False

    def focus_card(self, index):
        if not self.cards:
            return None
        index = max(0, min(index, len(self.cards) - 1))
        card = self.cards[index]
        card.setFocus()
        self.scroll.ensureWidgetVisible(card, 20, 20)
        self.sidebar.set_active("devices")
        return card

    def index_of_focused(self):
        focus = QApplication.focusWidget()
        for index, card in enumerate(self.cards):
            if card is focus or card.isAncestorOf(focus):
                return index
        return 0

    def move(self, key):
        """Move focus with arrow keys / D-pad. Return True when handled."""
        regions = self._regions()
        order = [widget for region in regions for widget in region]
        if not order:
            return False
        focus = QApplication.focusWidget()
        if focus not in order:
            order[0].setFocus()
            return True
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            region = next((part for part in regions if focus in part), None)
            if region is None or region is regions[0]:
                return False
            step = -1 if key == Qt.Key.Key_Left else 1
            index = (region.index(focus) + step) % len(region)
            target = region[index]
        else:
            step = -1 if key == Qt.Key.Key_Up else 1
            index = order.index(focus) + step
            if index < 0 or index >= len(order):
                return False
            target = order[index]
        target.setFocus()
        if target in self.cards:
            self.scroll.ensureWidgetVisible(target, 20, 20)
            self.sidebar.set_active("devices")
        elif target in regions[2]:
            self.sidebar.set_active("actions")
        return True

    def eventFilter(self, watched, event):
        if (
            event.type() == QEvent.Type.KeyPress
            and event.key() in (
                Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down,
            )
            and watched in self.focus_order()
            and self.move(event.key())
        ):
            return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event):
        if event.key() in (
            Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down,
        ) and self.move(event.key()):
            event.accept()
            return
        super().keyPressEvent(event)
