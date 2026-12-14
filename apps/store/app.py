"""Host package operations presented as a TV-first application catalog."""

import platform

from PySide6.QtCore import QProcess, Qt
from PySide6.QtWidgets import QVBoxLayout

from apps.base_app import BaseApp
from apps.store.ui import StoreAppEntry, StoreView
from core.package_managers import CATALOG, PackageManager


class App(BaseApp):
    def __init__(self):
        super().__init__("Application Store - MiddleTV")
        self.manager = None
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self._read_output)
        self.process.finished.connect(self._finished)
        self.process.errorOccurred.connect(self._process_error)
        self._build()
        self.refresh()

    def _build(self):
        self.view = StoreView()
        self.backend_status = self.view.backend_status
        self.catalog = self.view.catalog
        self.output = self.view.operations.output
        self.progress = self.view.operations.progress
        self.refresh_button = self.view.refresh_button
        self.back_button = self.view.back_button

        self.view.catalog.activated.connect(self._operate)
        self.view.catalog.navigation.connect(self._move_catalog)
        self.view.sidebar.navigate.connect(self.view.focus_section)
        self.refresh_button.clicked.connect(self.refresh)
        self.back_button.clicked.connect(self.close)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self.view, 1)

    def _move_catalog(self, key):
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self.refresh_button.setFocus()
            return True
        return self.catalog.move(key)

    def refresh(self):
        self.manager = PackageManager.detect()
        if self.manager is None:
            status = f"{platform.system()}: no supported package manager detected"
        else:
            status = f"Package manager: {self.manager.name}"
        self.view.set_status(status)

        entries = []
        for application in CATALOG:
            installed = PackageManager.installed(application)
            supported = bool(self.manager and self.manager.supports(application))
            action = "uninstall" if installed else "install"
            command = None
            if supported and self.manager is not None:
                command = self.manager.command(action, application)
            if installed:
                state = "Installed"
            elif supported:
                state = "Available"
            else:
                state = "Unsupported"
            if not supported:
                tooltip = "This package is not supported by the host package manager."
            elif command is None:
                tooltip = "Required package-manager authorization is unavailable."
            else:
                tooltip = f"Package: {application.packages[self.manager.name]}"
            package = (
                application.packages.get(self.manager.name, "Not mapped")
                if self.manager is not None else "No package manager"
            )
            entries.append(StoreAppEntry(
                name=application.name,
                description=application.description,
                state=state,
                action_label="Remove" if installed else "Install",
                action_enabled=supported and command is not None,
                tooltip=tooltip,
                package=package,
            ))

        self.view.set_entries(entries)
        self.view.set_actions_enabled(
            self.process.state() == QProcess.ProcessState.NotRunning
        )
        if entries:
            self.catalog.focus_first()

    def _operate(self, entry):
        application = next((item for item in CATALOG if item.name == entry.name), None)
        if application is None:
            return
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.view.show_notice("A package operation is already running.")
            return
        if self.manager is None:
            self.view.show_notice("No supported package manager is available.")
            return

        action = "uninstall" if entry.state == "Installed" else "install"
        command = self.manager.command(action, application)
        if command is None:
            self.view.show_notice(
                "This action is unavailable on this system. Linux privileged "
                "operations require a configured graphical authorization agent "
                "(pkexec/polkit)."
            )
            return

        prompt = "Install" if action == "install" else "Uninstall"
        detail = f"{prompt} {application.name} using {self.manager.name}?"
        if self.manager.name in {"apt", "dnf", "pacman"}:
            detail += "\nThe operating system will request authorization if required."
        self.view.request_confirmation(detail, lambda: self._start_operation(
            action, application, command, prompt,
        ))

    def _start_operation(self, action, application, command, prompt):
        self.view.clear_output()
        self.view.operations.status.setText(f"{prompt}ing {application.name}…")
        self.progress.setRange(0, 0)
        self.progress.show()
        self.view.set_actions_enabled(False)
        self.process.start(command[0], command[1:])

    def _read_output(self):
        text = bytes(self.process.readAllStandardOutput()).decode("utf-8", errors="replace")
        if text:
            self.output.appendPlainText(text.rstrip())

    def _finished(self, code, _status):
        self.progress.hide()
        self.view.set_actions_enabled(True)
        self.view.operations.status.setText(
            "Operation complete." if code == 0 else f"Operation failed (exit code {code})."
        )
        self.refresh()

    def _process_error(self, _error):
        if self.process.state() != QProcess.ProcessState.NotRunning:
            return
        self.progress.hide()
        self.view.set_actions_enabled(True)
        message = "Package operation could not start: " + self.process.errorString()
        self.refresh()
        self.view.operations.status.setText(message)

    def handle_back(self):
        if self.view.confirmation_visible():
            self.view.hide_confirmation()
            self.catalog.focus_first()
            return True
        self.close()
        return True

    def handle_gamepad_action(self, action):
        # Returning None lets GamepadNavigation apply its standard fallback.
        return None
