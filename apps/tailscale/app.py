from PySide6.QtCore import QProcess, Qt
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QListWidget, QMessageBox, QPushButton, QVBoxLayout,
)

from apps.base_app import BaseApp
from core.tailscale import TailscaleClient, TailscaleError, TailscaleStatus, parse_status


class App(BaseApp):
    def __init__(self):
        super().__init__("Tailscale - MiddleTV")
        self.client = TailscaleClient()
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.finished.connect(self._operation_finished)
        self.process.errorOccurred.connect(self._operation_error)
        self.status_process = QProcess(self)
        self.status_process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.status_process.finished.connect(self._status_finished)
        self.status_process.errorOccurred.connect(self._status_process_error)
        self._build()
        self.refresh()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 24, 32, 24)
        root.setSpacing(14)
        header = QHBoxLayout()
        title = QLabel("Tailscale")
        title.setStyleSheet("font-size: 36px; font-weight: 700;")
        self.status = QLabel("Checking Tailscale…")
        self.status.setObjectName("muted")
        header.addWidget(title)
        header.addStretch()
        header.addWidget(self.status)
        root.addLayout(header)

        self.device = QLabel()
        self.device.setWordWrap(True)
        self.device.setStyleSheet("font-size: 18px;")
        root.addWidget(self.device)

        label = QLabel("Tailnet devices")
        label.setStyleSheet("font-size: 22px; font-weight: 600;")
        root.addWidget(label)
        self.devices = QListWidget()
        self.devices.setFocusPolicy(Qt.StrongFocus)
        root.addWidget(self.devices, 1)

        self.message = QLabel("Uses your existing Tailscale installation and account; MiddleTV does not store Tailnet credentials.")
        self.message.setWordWrap(True)
        self.message.setObjectName("muted")
        root.addWidget(self.message)

        controls = QHBoxLayout()
        self.connect_button = QPushButton("Connect")
        self.disconnect_button = QPushButton("Disconnect")
        refresh = QPushButton("Refresh")
        back = QPushButton("Back")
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
        self.status.setText("Checking Tailscale…")
        self.connect_button.setEnabled(False)
        self.disconnect_button.setEnabled(False)
        self.refresh_button.setEnabled(False)
        if not self.client.executable:
            self._show_status(TailscaleStatus(False, state="Tailscale CLI is not installed or not on PATH"))
            return
        self.status_process.start(self.client.executable, ["status", "--json"])

    def _show_status_error(self, error):
        self.status.setText("Status unavailable")
        self.device.setText(error)
        self.devices.clear()
        self.refresh_button.setEnabled(True)
        self.connect_button.setEnabled(bool(self.client.executable))
        self.disconnect_button.setEnabled(False)

    def _status_finished(self, code, _status):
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

    def _show_status(self, status):
        self.refresh_button.setEnabled(True)
        if not status.installed:
            self.status.setText("Not installed")
            self.device.setText(status.state)
            self.message.setText("Install Tailscale from its official source, then restart MiddleTV. No port forwarding is required.")
            self.connect_button.setEnabled(False)
            self.disconnect_button.setEnabled(False)
            return
        self.status.setText(f"{'Connected' if status.connected else 'Disconnected'} · {status.state}")
        details = [f"Device: {status.device_name or 'Unknown'}"]
        if status.tailnet:
            details.append(f"Tailnet: {status.tailnet}")
        if status.addresses:
            details.append("Addresses: " + ", ".join(status.addresses))
        self.device.setText("\n".join(details))
        self.devices.clear()
        for device in status.devices:
            addresses = ", ".join(device["addresses"]) or "No Tailscale IP"
            online = "Online" if device["online"] else "Offline"
            detail = " · ".join(part for part in (online, device["os"], addresses) if part)
            self.devices.addItem(f"{device['name']}\n{detail}")
        self.connect_button.setEnabled(not status.connected)
        self.disconnect_button.setEnabled(status.connected)
        self.message.setText(f"{len(status.devices)} Tailnet device(s) · Existing Tailscale account; no MiddleTV credentials.")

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
            self.message.setText("Tailscale CLI is unavailable.")
            return
        self.connect_button.setEnabled(False)
        self.disconnect_button.setEnabled(False)
        self.message.setText(f"Running tailscale {action}…")
        self.process.start(self.client.executable, [action])

    def _operation_finished(self, code, _status):
        self.refresh_button.setEnabled(True)
        output = bytes(self.process.readAllStandardOutput()).decode("utf-8", errors="replace").strip()
        if code:
            self.message.setText(output or f"Tailscale operation failed (exit code {code}).")
        else:
            self.message.setText(output or "Tailscale operation completed.")
        self.refresh()

    def _operation_error(self, _error):
        self.refresh_button.setEnabled(True)
        self.message.setText("Tailscale command could not start: " + self.process.errorString())
        self.refresh()

    def handle_back(self):
        self.close()
        return True
