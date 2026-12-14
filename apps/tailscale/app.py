from PySide6.QtCore import QProcess, Qt, QTimer
from PySide6.QtWidgets import QMessageBox, QVBoxLayout

from apps.base_app import BaseApp
from apps.tailscale.ui import TailscaleView
from core.config import load_config
from core.tailscale import TailscaleClient, TailscaleError, TailscaleStatus, parse_status
from core.theme import get_theme


class App(BaseApp):
    """TV-first Tailscale shell; CLI access and timers stay in this coordinator."""

    def __init__(self):
        super().__init__("Tailscale - MiddleTV")
        self.setObjectName("tailscaleApp")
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
        self.view = TailscaleView()
        # Handles used by CLI logic, integrations and diagnostics.
        self.status = self.view.status
        self.device = self.view.device
        self.devices = self.view.devices
        self.result = self.view.result
        self.info = self.view.info
        self.connect_button = self.view.connect_button
        self.disconnect_button = self.view.disconnect_button
        self.refresh_button = self.view.refresh_button
        self.back_button = self.view.back_button

        self.view.actionRequested.connect(self._run)
        self.view.refreshRequested.connect(self.refresh)
        self.view.backRequested.connect(self.close)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self.view, 1)
        QTimer.singleShot(0, self.focus_default)

    def focus_default(self):
        """Give remote users a visible starting point on the nav rail."""
        try:
            self.view.focus_first()
        except RuntimeError:
            # The window may have closed before the deferred focus callback.
            return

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
        self.view.set_error(self._shorten(error))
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
        self.view.sidebar.set_status(text)

    def _show_status(self, status):
        self._status_timer.stop()
        self.refresh_button.setEnabled(True)
        if not status.installed:
            self._set_status("Not installed", False)
            self.device.setText(status.state)
            self.view.set_error(status.state)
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
        self.view.set_devices(status.devices)
        self.connect_button.setEnabled(not status.connected)
        self.disconnect_button.setEnabled(status.connected)
        self.info.setText(
            f"{len(status.devices)} Tailnet device(s) · Existing Tailscale account; "
            "no MiddleTV credentials."
        )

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

    # ---- Remote input -----------------------------------------------------
    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.handle_back()
            event.accept()
            return
        super().keyPressEvent(event)

    def handle_gamepad_action(self, action):
        if action in ("previous_section", "next_section"):
            key = Qt.Key.Key_Up if action == "previous_section" else Qt.Key.Key_Down
            if self.view.move(key):
                return True
        # None lets GamepadNavigation apply its standard key fallback.
        return None

    def handle_back(self):
        self.close()
        return True
