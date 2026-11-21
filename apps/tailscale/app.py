from PySide6.QtCore import QProcess, Qt, QTimer
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMessageBox,
    QPushButton, QVBoxLayout, QWidget,
)

from apps.base_app import BaseApp
from core.config import load_config
from core.tailscale import TailscaleClient, TailscaleError, TailscaleStatus, parse_status
from core.theme import get_theme


class App(BaseApp):
    def __init__(self):
        super().__init__("Tailscale - MiddleTV")
        self._was_connected = False
        self.client = TailscaleClient()
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.finished.connect(self._operation_finished)
        self.process.errorOccurred.connect(self._operation_error)
        self.status_process = QProcess(self)
        self.status_process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.status_process.finished.connect(self._status_finished)
        self.status_process.errorOccurred.connect(self._status_process_error)
        self._status_timer = QTimer(self)
        self._status_timer.setSingleShot(True)
        self._status_timer.timeout.connect(self._status_timeout)
        self._build()
        self.refresh()

    def _theme(self):
        config = load_config()
        return get_theme(config.get("ui_theme", "modern"), config.get("accent_color"))

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(40, 30, 40, 30)
        root.setSpacing(18)

        header = QHBoxLayout()
        title = QLabel("Tailscale")
        title.setStyleSheet("font-size: 40px; font-weight: 700;")
        self.status = QLabel("Checking Tailscale…")
        self.status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.status.setObjectName("muted")
        header.addWidget(title)
        header.addStretch()
        header.addWidget(self.status)
        root.addLayout(header)

        summary = QFrame()
        summary.setObjectName("panel")
        summary_layout = QVBoxLayout(summary)
        summary_layout.setContentsMargins(26, 22, 26, 22)
        summary_layout.setSpacing(8)
        self.device = QLabel()
        self.device.setWordWrap(True)
        summary_layout.addWidget(self.device)
        root.addWidget(summary)

        section = QLabel("Tailnet devices")
        section.setStyleSheet("font-size: 22px; font-weight: 600;")
        root.addWidget(section)
        self.devices = QListWidget()
        self.devices.setFocusPolicy(Qt.StrongFocus)
        self.devices.setSelectionBehavior(QListWidget.SelectionBehavior.SelectRows)
        self.devices.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.devices.setSpacing(4)
        root.addWidget(self.devices, 1)

        footer = QFrame()
        footer.setObjectName("panel")
        footer_layout = QVBoxLayout(footer)
        footer_layout.setContentsMargins(22, 16, 22, 16)
        footer_layout.setSpacing(6)
        self.result = QLabel("")
        self.result.setWordWrap(True)
        self.result.setObjectName("muted")
        self.info = QLabel(
            "Uses your existing Tailscale installation and account; "
            "MiddleTV does not store Tailnet credentials."
        )
        self.info.setWordWrap(True)
        self.info.setObjectName("muted")
        footer_layout.addWidget(self.result)
        footer_layout.addWidget(self.info)
        root.addWidget(footer)

        controls = QHBoxLayout()
        controls.setSpacing(12)
        self.connect_button = QPushButton("Connect")
        self.disconnect_button = QPushButton("Disconnect")
        refresh = QPushButton("Refresh")
        back = QPushButton("Back to Home")
        for button in (self.connect_button, self.disconnect_button, refresh, back):
            button.setMinimumHeight(52)
            controls.addWidget(button)
        self.refresh_button = refresh
        self.connect_button.clicked.connect(lambda: self._run("up"))
        self.disconnect_button.clicked.connect(lambda: self._run("down"))
        refresh.clicked.connect(self.refresh)
        back.clicked.connect(self.close)
        root.addLayout(controls)

    def refresh(self):
        # Don't race a status query against an in-flight connect/disconnect.
        if self.process.state() != QProcess.ProcessState.NotRunning:
            return
        self._set_status("Checking Tailscale…", False)
        self.connect_button.setEnabled(False)
        self.disconnect_button.setEnabled(False)
        self.refresh_button.setEnabled(False)
        if not self.client.executable:
            self._show_status(TailscaleStatus(False, state="Tailscale CLI is not installed or not on PATH"))
            return
        if self.status_process.state() == QProcess.ProcessState.NotRunning:
            self.status_process.start(self.client.executable, ["status", "--json"])
            self._status_timer.start(15000)

    def _show_status_error(self, error):
        self._status_timer.stop()
        self._set_status("Status unavailable", False)
        self.device.setText(self._shorten(error))
        self.devices.clear()
        self.refresh_button.setEnabled(True)
        available = bool(self.client.executable)
        self.connect_button.setEnabled(available and not self._was_connected)
        self.disconnect_button.setEnabled(available and self._was_connected)
        if not available:
            self.info.setText("Check that Tailscale is installed and its CLI is available on PATH.")

    @staticmethod
    def _shorten(text, lines=3, chars=300):
        text = str(text).strip()
        if len(text) > chars:
            text = text[:chars].rstrip() + "…"
        parts = text.splitlines()
        return "\n".join(parts[:lines]) + ("…" if len(parts) > lines else "")

    def _status_finished(self, code, _status):
        self._status_timer.stop()
        output = bytes(self.status_process.readAllStandardOutput()).decode("utf-8", errors="replace")
        if code:
            self._show_status_error(output.strip() or f"Tailscale exited with status {code}.")
            return
        try:
            status = parse_status(output)
        except TailscaleError as error:
            self._show_status_error(str(error))
            return
        self._show_status(status)

    def _status_process_error(self, _error):
        self._show_status_error("Could not run Tailscale status: " + self.status_process.errorString())

    def _status_timeout(self):
        if self.status_process.state() != QProcess.ProcessState.NotRunning:
            self.status_process.kill()
        self._show_status_error("Tailscale status query timed out.")

    def _set_status(self, text, connected):
        self.status.setText(text)
        if connected:
            self.status.setObjectName("")
            self.status.setStyleSheet(
                f"color: {self._theme()['accent']}; font-size: 20px; font-weight: 700;"
            )
        else:
            self.status.setObjectName("muted")
            self.status.setStyleSheet("")
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)

    def _show_status(self, status):
        self._status_timer.stop()
        self.refresh_button.setEnabled(True)
        if not status.installed:
            self._set_status("Not installed", False)
            self.device.setText(status.state)
            self.devices.clear()
            self.info.setText(
                "Install Tailscale from its official source, then restart MiddleTV. "
                "No port forwarding is required."
            )
            self.connect_button.setEnabled(False)
            self.disconnect_button.setEnabled(False)
            self._was_connected = False
            return
        self._was_connected = status.connected
        state = "Connected" if status.connected else "Disconnected"
        heading = state if status.connected and status.state == "Running" else f"{state} · {status.state}"
        self._set_status(heading, status.connected)
        details = [f"Device: {status.device_name or 'Unknown'}"]
        if status.tailnet:
            details.append(f"Tailnet: {status.tailnet}")
        if status.addresses:
            details.append("Addresses: " + ", ".join(status.addresses))
        self.device.setText("\n".join(details))
        self.devices.clear()
        for device in status.devices:
            self._add_device(device)
        self.connect_button.setEnabled(not status.connected)
        self.disconnect_button.setEnabled(status.connected)
        self.info.setText(
            f"{len(status.devices)} Tailnet device(s) · Existing Tailscale account; "
            "no MiddleTV credentials."
        )

    def _add_device(self, device):
        name = device.get("name") or "Unknown device"
        online = device.get("online", False)
        theme = self._theme()
        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(14, 10, 14, 10)
        row_layout.setSpacing(16)

        name_label = QLabel(name)
        name_label.setStyleSheet("font-size: 18px; font-weight: 600;")
        name_label.setWordWrap(True)
        name_label.setToolTip(name)
        detail = " · ".join(
            part for part in (
                device.get("os", ""),
                ", ".join(device.get("addresses") or []) or "No Tailscale IP",
            ) if part
        )
        detail_label = QLabel(detail)
        detail_label.setObjectName("muted")
        detail_label.setWordWrap(True)
        state_label = QLabel("Online" if online else "Offline")
        state_label.setAlignment(Qt.AlignCenter)
        state_label.setMinimumWidth(90)
        state_label.setStyleSheet(
            f"color: {theme['accent'] if online else theme['muted']}; "
            f"font-size: 16px; font-weight: 700;"
        )
        row_layout.addWidget(name_label, 1)
        row_layout.addWidget(state_label)
        row_layout.addWidget(detail_label, 2)

        item = QListWidgetItem(f"{name} — {'Online' if online else 'Offline'}")
        self.devices.addItem(item)
        self.devices.setItemWidget(item, row)
        # The row's final width depends on the viewport, so recompute after
        # insertion to avoid clipped words on narrow screens.
        row.layout().activate()
        item.setSizeHint(row.sizeHint())

    def _run(self, action):
        if self.process.state() != QProcess.ProcessState.NotRunning:
            return
        if action == "up" and QMessageBox.question(
            self, "Connect to Tailscale",
            "Use the existing Tailscale installation to connect this device to its configured Tailnet?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        if not self.client.executable:
            self.result.setText("Tailscale CLI is unavailable.")
            return
        self.connect_button.setEnabled(False)
        self.disconnect_button.setEnabled(False)
        self.result.setText(f"Running tailscale {action}…")
        self.process.start(self.client.executable, [action])

    def _operation_finished(self, code, _status):
        output = bytes(self.process.readAllStandardOutput()).decode("utf-8", errors="replace").strip()
        self.result.setText(
            self._shorten(output) or f"Tailscale operation {'failed' if code else 'completed'} (exit {code})."
        )
        self.refresh()

    def _operation_error(self, _error):
        self.result.setText("Tailscale command could not start: " + self.process.errorString())
        self.refresh()

    def handle_back(self):
        self.close()
        return True
