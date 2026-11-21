import platform

from PySide6.QtCore import QProcess
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
    QVBoxLayout,
)

from apps.base_app import BaseApp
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
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 24, 32, 24)
        root.setSpacing(12)
        header = QHBoxLayout()
        title = QLabel("Application Store")
        title.setStyleSheet("font-size: 36px; font-weight: 700;")
        self.backend_status = QLabel()
        self.backend_status.setObjectName("muted")
        header.addWidget(title)
        header.addStretch()
        header.addWidget(self.backend_status)
        root.addLayout(header)

        self.cards = QVBoxLayout()
        self.cards.setSpacing(10)
        root.addLayout(self.cards)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setMaximumHeight(150)
        self.output.setPlaceholderText("Installation output and progress appear here.")
        root.addWidget(self.output)
        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.hide()
        root.addWidget(self.progress)
        controls = QHBoxLayout()
        refresh = QPushButton("Refresh")
        back = QPushButton("Back")
        for button in (refresh, back):
            button.setMinimumHeight(50)
            controls.addWidget(button)
        refresh.clicked.connect(self.refresh)
        back.clicked.connect(self.close)
        self.refresh_button = refresh
        self.back_button = back
        root.addLayout(controls)

    def refresh(self):
        while self.cards.count():
            item = self.cards.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.manager = PackageManager.detect()
        if self.manager is None:
            self.backend_status.setText(f"{platform.system()}: no supported package manager detected")
        else:
            self.backend_status.setText(f"Package manager: {self.manager.name}")
        for application in CATALOG:
            card = QFrame()
            card.setObjectName("panel")
            row = QHBoxLayout(card)
            text = QVBoxLayout()
            name = QLabel(application.name)
            name.setStyleSheet("font-size: 21px; font-weight: 700;")
            description = QLabel(application.description)
            description.setWordWrap(True)
            description.setObjectName("muted")
            text.addWidget(name)
            text.addWidget(description)
            row.addLayout(text, 1)
            installed = PackageManager.installed(application)
            supported = bool(self.manager and self.manager.supports(application))
            state = QLabel("Installed" if installed else ("Available" if supported else "Unsupported"))
            state.setMinimumWidth(120)
            row.addWidget(state)
            action = "uninstall" if installed else "install"
            button = QPushButton("Remove" if installed else "Install")
            button.setMinimumSize(120, 48)
            button.setEnabled(supported and self.manager.command(action, application) is not None)
            if not supported:
                button.setToolTip("This package is not supported by the host package manager.")
            elif button.isEnabled():
                button.setToolTip(f"Package: {application.packages[self.manager.name]}")
            elif supported and not button.isEnabled():
                button.setToolTip("Required package-manager authorization is unavailable.")
            button.clicked.connect(
                lambda _checked=False, app=application, operation=action:
                self._operate(operation, app)
            )
            row.addWidget(button)
            self.cards.addWidget(card)
        self.cards.addStretch(1)

    def _operate(self, action, application):
        if self.process.state() != QProcess.ProcessState.NotRunning:
            QMessageBox.information(self, "Application Store", "A package operation is already running.")
            return
        if self.manager is None:
            QMessageBox.warning(self, "Application Store", "No supported package manager is available.")
            return
        command = self.manager.command(action, application)
        if command is None:
            QMessageBox.information(
                self, "Application Store",
                "This action is unavailable on this system. Linux privileged operations require a configured graphical authorization agent (pkexec/polkit).",
            )
            return
        prompt = "Install" if action == "install" else "Uninstall"
        detail = f"{prompt} {application.name} using {self.manager.name}?"
        if self.manager.name in {"apt", "dnf", "pacman"}:
            detail += "\nThe operating system will request authorization if required."
        if QMessageBox.question(
            self, "Confirm package operation", detail,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        self.output.clear()
        self.backend_status.setText(f"{prompt}ing {application.name}…")
        self.progress.setRange(0, 0)
        self.progress.show()
        self.refresh_button.setEnabled(False)
        self.back_button.setEnabled(False)
        self.process.start(command[0], command[1:])

    def _read_output(self):
        text = bytes(self.process.readAllStandardOutput()).decode("utf-8", errors="replace")
        if text:
            self.output.appendPlainText(text.rstrip())

    def _finished(self, code, _status):
        self.progress.hide()
        self.refresh_button.setEnabled(True)
        self.back_button.setEnabled(True)
        self.backend_status.setText("Operation complete." if code == 0 else f"Operation failed (exit code {code}).")
        self.refresh()

    def _process_error(self, _error):
        if self.process.state() != QProcess.ProcessState.NotRunning:
            return
        self.progress.hide()
        self.refresh_button.setEnabled(True)
        self.back_button.setEnabled(True)
        message = "Package operation could not start: " + self.process.errorString()
        self.refresh()
        self.backend_status.setText(message)

    def handle_back(self):
        self.close()
        return True
